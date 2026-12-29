# Constituição do Projeto — Flor Linda Arranjos e Cestas

> Documento normativo de princípios, arquitetura, padrões e regras operacionais do ecossistema digital da **Flor Linda Arranjos e Cestas** (`florlindacestas.com`).

---

## 1. Identidade e Propósito
- **Negócio:** Floricultura e loja online de arranjos de flores, cestas de café, box de flores, bolos bentô e presentes personalizados em Florianópolis/SC.
- **Domínios e Canais:**
  - Site principal / Vitrine: `florlindacestas.com` (servido diretamente na raiz por `index.html`, sem redirecionamento JS/`meta refresh`; `loja/index.html` permanece sincronizado como alias legado).
  - Painel Administrativo (PWA): `painel.florlindacestas.com` (`app-pedidos.html`).
  - Atendimento e fechamento de pedidos: WhatsApp (`+55 48 99672-5990`) e Instagram (`@florlindaarranjosecestas`).
- **Missão Técnica:** Manter uma experiência rápida, confiável, mobile-first e simples de operar e manter, conectando a vitrine pública à gestão interna de pedidos, entregas e financeiro.

---

## 2. Arquitetura do Ecossistema

O projeto é dividido em três camadas principais:

### 2.1. Vitrine Pública (`index.html`, alias legado `loja/index.html`)
- Catálogo online estático servido diretamente na raiz (`https://florlindacestas.com/`) com foco em conversão via carrinho lateral e envio de pedido estruturado para o WhatsApp.
- Organização de campanhas sazonais (ex.: Réveillon, Dia dos Pais) e catálogo PDF (`Catalogo_Natal_FlorLinda.pdf`).
- SEO técnico com meta tags Open Graph, `canonical` (`https://florlindacestas.com/`), JSON-LD (`OnlineStore` e `Florist`) e mensuração via Google Analytics / Google Tag Manager.

### 2.2. Painel Administrativo PWA (`app-pedidos.html`, `manifest.json`, `sw.js`)
- Aplicação web instalável (PWA, otimizada inclusive para iOS/Safari) para operação diária da loja.
- **Módulos obrigatórios:**
  1. `home` (Início / Resumo)
  2. `orders` (Pedidos)
  3. `products` (Produtos)
  4. `clients` (Clientes)
  5. `deliveries` e `drivers` (Entregas e Entregadores)
  6. `finance` (Financeiro)
- **Autenticação:** Firebase Authentication (`firebase-auth-compat.js`), com persistência configurável (`LOCAL` / `SESSION`).

### 2.3. Backend, API e Infraestrutura (`n8n/`)
- **`n8n/store-api/app.py`:** API HTTP em Python servindo `/health` e `/api/data/*` com persistência em SQLite (`/data/florlinda.db`).
- **Coleções canônicas:** `orders`, `products`, `clients`, `finance`, `drivers`, `deliveries`.
- **Metadados e Backups:** `schemaVersion` (atualmente `2`) e `backups/latest` via tabela `store_meta`.
- **Proxy Reverso (`n8n/Caddyfile`):** Caddy servindo os arquivos estáticos em `/srv/site` e roteando `/api/*` para `store-api:8000`.
- **Orquestração (`n8n/docker-compose.yml`):** Containers para `store-api`, `caddy`, `n8n`, `postgres` e `evolution-api` (integração WhatsApp).

---

## 3. Princípios Inegociáveis

### 3.1. Simplicidade e Zero Build Step no Frontend
- O frontend (`index.html`, alias `loja/index.html`, e `app-pedidos.html`) funciona diretamente em HTML, CSS e JavaScript puros, sem dependência de bundlers ou etapas de compilação complexas.
- Novas funcionalidades devem preservar essa autonomia, evitando dependências externas pesadas sem justificativa clara.

### 3.2. Segurança e Controle de Acesso
- **Acesso administrativo:** Toda leitura e escrita em `/api/data/*` exige validação de UID autorizado (`X-Admin-UID` contra `ALLOWED_UIDS` / `STORE_ADMIN_UIDS` ou regras equivalentes no Firebase).
- **Segredos e Credenciais:** Chaves de API, tokens, senhas de banco e variáveis de ambiente não devem ser expostos em código-fonte público ou logs.
- **Integridade de Dados:** Alterações de estrutura nas coleções devem respeitar o `schemaVersion` e manter compatibilidade com `backups/latest`.

### 3.3. Identidade Visual e Experiência Mobile-First
- **Idioma:** Todo conteúdo voltado ao usuário e operador deve estar em **português brasileiro (`pt-BR`)**.
- **Paleta Oficial (Vitrine):**
  - Rosa principal: `#D9828B` (`--pink`), claro `#F3C9C8`, escuro `#B85F6B`
  - Lilás: `#D9A6B5` (`--lilac`), claro `#F8E5E1`
  - Verde: `#78977A` (`--green`), escuro `#55745B`
  - Fundo creme: `#FFF9F3` (`--cream`)
  - Texto marrom: `#5A3C43` (`--brown`), claro `#8B6C6D`
- **Tipografia:** `Playfair Display` (títulos/destaques) e `Poppins` (interface e leitura).
- **PWA (`manifest.json`):** Tema `#E8A5A0`, fundo `#FFF8F5`, orientação `portrait`.

### 3.4. Gestão de Cache e Versionamento (PWA)
- Toda alteração relevante em `app-pedidos.html`, `manifest.json` ou ícones exige atualização da constante `CACHE_NAME` em `sw.js` (ex.: `florlinda-v43` -> `florlinda-v44`) para evitar que dispositivos instalados fiquem presos em versões antigas.
- A vitrine é servida diretamente em `index.html` (raiz `/`) sem redirecionamento JS ou `meta refresh`; alterações na vitrine devem ser espelhadas em `loja/index.html` ajustando os prefixos `../` para `img/` e `privacidade.html`.

### 3.5. Organização de Mídia e Legado
- Imagens devem ser organizadas por contexto em `img/produtos/`, `img/dia-dos-pais/`, `img/colorir/` e raiz `img/` (logos e ícones PWA), sempre com nomes em `kebab-case` sem espaços ou acentos.
- Arquivos de legado ou backup (como `pedidos.html` e `loja/index.html.bak`) não devem ser confundidos com os arquivos ativos (`app-pedidos.html`, `index.html` e alias sincronizado `loja/index.html`).

---

## 4. Diretrizes para Mudanças e Evolução

Antes de publicar qualquer alteração:
1. **Vitrine (`index.html` e alias `loja/index.html`):** Verificar renderização mobile/desktop, links de imagens, cálculo do carrinho, formatação da mensagem final de pedido no WhatsApp e manter `index.html` e `loja/index.html` sincronizados.
2. **Painel (`app-pedidos.html`):** Testar autenticação, leitura/escrita nas 6 coleções, funcionamento offline/cache e incrementar `CACHE_NAME` em `sw.js` se necessário.
3. **API (`n8n/store-api/app.py`):** Garantir que rotas `/health` e `/api/data/*` continuem respondendo corretamente com validação de `X-Admin-UID` e sem quebrar o formato JSON esperado pelo painel.
4. **Caminhos Canônicos:**
   - Código-fonte do site: `C:\Users\Admin\Desktop\FlorLinda_Site_Atualizado`
   - Pasta de documentação/referência no workspace Antigravity: `c:\Users\Admin\Documents\FlorLinda`

---

*Constituição criada em 06/12/2026 como referência oficial de arquitetura e governança do projeto Flor Linda.*
