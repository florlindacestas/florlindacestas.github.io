import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


DB_PATH = os.environ.get("STORE_DB", "/data/florlinda.db")
ALLOWED_UIDS = {
    value.strip()
    for value in os.environ.get(
        "STORE_ADMIN_UIDS",
        "TzTFIRf1C6WPfQekQgeC1vGi8KS2,98qz01xFPoW6iyMJEaD1GBPfAeM2",
    ).split(",")
    if value.strip()
}
COLLECTIONS = {"orders", "products", "clients", "finance", "drivers", "deliveries"}


def database():
    db = sqlite3.connect(DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout = 30000")
    db.execute("PRAGMA foreign_keys = ON")
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS firebase_records (
            collection TEXT NOT NULL,
            record_key TEXT NOT NULL,
            data_json TEXT NOT NULL,
            PRIMARY KEY (collection, record_key)
        )
        """
    )
    db.execute("CREATE TABLE IF NOT EXISTS store_meta (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS firebase_root (name TEXT PRIMARY KEY, data_json TEXT NOT NULL)")
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS site_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            session_id TEXT,
            product_id TEXT,
            product_name TEXT,
            order_value REAL DEFAULT 0,
            source TEXT,
            medium TEXT,
            campaign TEXT,
            referrer TEXT,
            country TEXT,
            region TEXT,
            city TEXT,
            user_agent TEXT,
            ip_hash TEXT
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_site_events_created ON site_events(created_at)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_site_events_type ON site_events(event_type)")
    db.execute("INSERT OR IGNORE INTO store_meta (name, value) VALUES ('schemaVersion', '2')")
    return db


def payload(handler):
    length = int(handler.headers.get("Content-Length", 0))
    return json.loads(handler.rfile.read(length) or b"{}")


def record_data(db, collection):
    rows = db.execute(
        "SELECT record_key, data_json FROM firebase_records WHERE collection = ?",
        (collection,),
    ).fetchall()
    return {row["record_key"]: json.loads(row["data_json"]) for row in rows}


def build_analytics_report(days=30):
    br_tz = timezone(timedelta(hours=-3))
    where_clause = ""
    params = ()
    if days > 0:
        cutoff = (datetime.now(br_tz) - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        where_clause = "WHERE substr(created_at, 1, 10) >= ?"
        params = (cutoff,)

    with database() as db:
        summary_row = db.execute(
            f"""
            SELECT
                SUM(CASE WHEN event_type = 'pageview' THEN 1 ELSE 0 END) AS total_visits,
                COUNT(DISTINCT CASE WHEN event_type = 'pageview' THEN COALESCE(NULLIF(session_id, ''), ip_hash) END) AS unique_visitors,
                SUM(CASE WHEN event_type = 'product_view' THEN 1 ELSE 0 END) AS product_views,
                SUM(CASE WHEN event_type = 'add_to_cart' THEN 1 ELSE 0 END) AS add_to_cart,
                SUM(CASE WHEN event_type = 'whatsapp_click' THEN 1 ELSE 0 END) AS whatsapp_clicks,
                SUM(CASE WHEN event_type = 'whatsapp_checkout' THEN 1 ELSE 0 END) AS whatsapp_checkouts,
                SUM(CASE WHEN event_type = 'whatsapp_checkout' THEN COALESCE(order_value, 0) ELSE 0 END) AS estimated_checkout_value
            FROM site_events
            {where_clause}
            """,
            params,
        ).fetchone()

        sources = [
            dict(r)
            for r in db.execute(
                f"""
                SELECT
                    COALESCE(NULLIF(source, ''), 'Direto') AS source,
                    COALESCE(medium, '') AS medium,
                    COALESCE(campaign, '') AS campaign,
                    SUM(CASE WHEN event_type = 'pageview' THEN 1 ELSE 0 END) AS visits,
                    SUM(CASE WHEN event_type IN ('whatsapp_click', 'whatsapp_checkout') THEN 1 ELSE 0 END) AS whatsapp_contacts
                FROM site_events
                {where_clause}
                GROUP BY source, medium, campaign
                ORDER BY visits DESC, whatsapp_contacts DESC
                LIMIT 20
                """,
                params,
            ).fetchall()
        ]

        locations = [
            dict(r)
            for r in db.execute(
                f"""
                SELECT
                    COALESCE(NULLIF(city, ''), 'Não identificada') AS city,
                    COALESCE(region, '') AS region,
                    COALESCE(country, '') AS country,
                    SUM(CASE WHEN event_type = 'pageview' THEN 1 ELSE 0 END) AS visits,
                    SUM(CASE WHEN event_type IN ('whatsapp_click', 'whatsapp_checkout') THEN 1 ELSE 0 END) AS whatsapp_contacts
                FROM site_events
                {where_clause}
                GROUP BY city, region, country
                ORDER BY visits DESC
                LIMIT 20
                """,
                params,
            ).fetchall()
        ]

        top_products = [
            dict(r)
            for r in db.execute(
                f"""
                SELECT
                    product_name,
                    SUM(CASE WHEN event_type = 'product_view' THEN 1 ELSE 0 END) AS views,
                    SUM(CASE WHEN event_type = 'add_to_cart' THEN 1 ELSE 0 END) AS cart_adds,
                    COUNT(*) AS total_interactions
                FROM site_events
                {where_clause + (' AND ' if where_clause else 'WHERE ')}event_type IN ('product_view', 'add_to_cart')
                    AND COALESCE(product_name, '') != ''
                GROUP BY product_name
                ORDER BY total_interactions DESC, views DESC
                LIMIT 20
                """,
                params,
            ).fetchall()
        ]

        daily = [
            dict(r)
            for r in db.execute(
                f"""
                SELECT
                    substr(created_at, 1, 10) AS day,
                    SUM(CASE WHEN event_type = 'pageview' THEN 1 ELSE 0 END) AS visits,
                    SUM(CASE WHEN event_type IN ('whatsapp_click', 'whatsapp_checkout') THEN 1 ELSE 0 END) AS whatsapp_contacts
                FROM site_events
                {where_clause}
                GROUP BY day
                ORDER BY day ASC
                """,
                params,
            ).fetchall()
        ]

        recent_events = [
            dict(r)
            for r in db.execute(
                f"""
                SELECT created_at, event_type, product_name, order_value, source, city, region, country
                FROM site_events
                {where_clause}
                ORDER BY id DESC
                LIMIT 25
                """,
                params,
            ).fetchall()
        ]

    total_visits = int(summary_row["total_visits"] or 0)
    unique_visitors = int(summary_row["unique_visitors"] or 0)
    wa_clicks = int(summary_row["whatsapp_clicks"] or 0)
    wa_checkouts = int(summary_row["whatsapp_checkouts"] or 0)
    total_wa = wa_clicks + wa_checkouts
    conversion_rate = round((total_wa / total_visits) * 100, 1) if total_visits > 0 else 0.0

    return {
        "days": days,
        "summary": {
            "total_visits": total_visits,
            "unique_visitors": unique_visitors,
            "product_views": int(summary_row["product_views"] or 0),
            "add_to_cart": int(summary_row["add_to_cart"] or 0),
            "whatsapp_clicks": wa_clicks,
            "whatsapp_checkouts": wa_checkouts,
            "total_whatsapp_contacts": total_wa,
            "conversion_rate": conversion_rate,
            "estimated_checkout_value": round(float(summary_row["estimated_checkout_value"] or 0), 2),
        },
        "sources": sources,
        "locations": locations,
        "top_products": top_products,
        "daily": daily,
        "recent_events": recent_events,
    }


class Handler(BaseHTTPRequestHandler):
    def response_headers(self, content_type="application/json"):
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Admin-UID")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, OPTIONS")

    def respond(self, status, value):
        body = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.response_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.response_headers()
        self.end_headers()

    def authorized(self):
        return self.headers.get("X-Admin-UID") in ALLOWED_UIDS

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self.respond(200, {"ok": True, "database": DB_PATH})
            return
        if not self.authorized():
            self.respond(401, {"error": "Sessão administrativa necessária"})
            return
        if path == "/api/data/schemaVersion":
            with database() as db:
                value = db.execute("SELECT value FROM store_meta WHERE name = 'schemaVersion'").fetchone()[0]
            self.respond(200, int(value))
            return
        if path == "/api/data/backups/latest":
            with database() as db:
                row = db.execute("SELECT value FROM store_meta WHERE name = 'backup_latest'").fetchone()
                if not row:
                    row = db.execute("SELECT data_json FROM firebase_root WHERE name = 'backups'").fetchone()
                    value = json.loads(row[0]).get("latest") if row else None
                else:
                    value = json.loads(row[0])
            self.respond(200, value)
            return
        collection = path.removeprefix("/api/data/")
        if collection in COLLECTIONS:
            with database() as db:
                self.respond(200, record_data(db, collection))
            return
        if path == "/api/analytics":
            qs = parse_qs(urlparse(self.path).query)
            try:
                days = int(qs.get("days", ["30"])[0])
            except ValueError:
                days = 30
            self.respond(200, build_analytics_report(days))
            return
        self.respond(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/track":
            self.track_event()
            return
        self.respond(404, {"error": "not found"})

    def track_event(self):
        try:
            data = payload(self)
        except Exception:
            self.respond(400, {"error": "invalid JSON"})
            return
        if not isinstance(data, dict) or not data.get("event_type"):
            self.respond(400, {"error": "event_type required"})
            return

        br_tz = timezone(timedelta(hours=-3))
        now_iso = datetime.now(br_tz).isoformat(timespec="seconds")
        client_ip = (
            self.headers.get("CF-Connecting-IP")
            or self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or (self.client_address[0] if self.client_address else "")
        )
        ip_hash = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:16] if client_ip else ""

        country = str(data.get("country") or self.headers.get("CF-IPCountry") or self.headers.get("X-Country") or "").strip()[:64]
        region = str(data.get("region") or self.headers.get("CF-Region") or self.headers.get("X-Region") or "").strip()[:64]
        city = str(data.get("city") or self.headers.get("CF-IPCity") or self.headers.get("X-City") or "").strip()[:80]
        source = str(data.get("source") or "Direto").strip()[:80]
        medium = str(data.get("medium") or "").strip()[:80]
        campaign = str(data.get("campaign") or "").strip()[:120]
        referrer = str(data.get("referrer") or "").strip()[:300]
        event_type = str(data.get("event_type"))[:40]
        session_id = str(data.get("session_id") or "")[:64]
        product_id = str(data.get("product_id") or "")[:80]
        product_name = str(data.get("product_name") or "")[:140]
        try:
            order_value = float(data.get("order_value") or 0)
        except (TypeError, ValueError):
            order_value = 0.0
        user_agent = str(self.headers.get("User-Agent") or "")[:240]

        with database() as db:
            db.execute(
                """
                INSERT INTO site_events (
                    created_at, event_type, session_id, product_id, product_name,
                    order_value, source, medium, campaign, referrer,
                    country, region, city, user_agent, ip_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso, event_type, session_id, product_id, product_name,
                    order_value, source, medium, campaign, referrer,
                    country, region, city, user_agent, ip_hash,
                ),
            )
        self.respond(200, {"ok": True})

    def do_PATCH(self):
        self.write_state()

    def do_PUT(self):
        path = urlparse(self.path).path
        if path == "/api/data/backups/latest":
            if not self.authorized():
                self.respond(401, {"error": "Sessão administrativa necessária"})
                return
            value = payload(self)
            with database() as db:
                db.execute(
                    "INSERT OR REPLACE INTO store_meta (name, value) VALUES ('backup_latest', ?)",
                    (json.dumps(value, ensure_ascii=False),),
                )
            self.respond(200, {"ok": True})
            return
        if path == "/api/data":
            self.write_state()
            return
        self.respond(404, {"error": "not found"})

    def write_state(self):
        if not self.authorized():
            self.respond(401, {"error": "Sessão administrativa necessária"})
            return
        updates = payload(self)
        if not isinstance(updates, dict):
            self.respond(400, {"error": "invalid JSON"})
            return
        with database() as db:
            for path, value in updates.items():
                parts = path.split("/")
                if len(parts) < 2 or parts[0] not in COLLECTIONS:
                    continue
                collection, record_key = parts[0], parts[1]
                if len(parts) == 2:
                    if value is None:
                        db.execute(
                            "DELETE FROM firebase_records WHERE collection = ? AND record_key = ?",
                            (collection, record_key),
                        )
                    else:
                        db.execute(
                            "INSERT OR REPLACE INTO firebase_records (collection, record_key, data_json) VALUES (?, ?, ?)",
                            (collection, record_key, json.dumps(value, ensure_ascii=False)),
                        )
                    continue
                row = db.execute(
                    "SELECT data_json FROM firebase_records WHERE collection = ? AND record_key = ?",
                    (collection, record_key),
                ).fetchone()
                current = json.loads(row[0]) if row else {}
                field_path = parts[2:]
                target = current
                for field in field_path[:-1]:
                    target = target.setdefault(field, {})
                target[field_path[-1]] = value
                db.execute(
                    "INSERT OR REPLACE INTO firebase_records (collection, record_key, data_json) VALUES (?, ?, ?)",
                    (collection, record_key, json.dumps(current, ensure_ascii=False)),
                )
        self.respond(200, {"ok": True})

    def log_message(self, *_):
        return


if __name__ == "__main__":
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    database().close()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
