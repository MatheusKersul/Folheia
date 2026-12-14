# Folheia

Plataforma distribuída em nuvem (AWS) baseada em microsserviços para busca bibliográfica inteligente, agregação e comparação de preços de livros em múltiplos e-commerces (Amazon Brasil e Mercado Livre), gerenciamento de biblioteca pessoal, leitura de eBooks (`.EPUB`) e telemetria de infraestrutura em tempo real.

- **Aplicação em Produção (HTTPS / AWS CloudFront):** `https://djdnlt6nozf3t.cloudfront.net`
- **Guia de Deploy na AWS:** [`acervo_data/docs/GUIA_DEPLOY_AWS.md`](acervo_data/docs/GUIA_DEPLOY_AWS.md)

---

## ☁️ Arquitetura Final em Produção (AWS)

```mermaid
flowchart TB
    USER["Usuário (Navegador)<br/>HTTPS TLS 1.3"]
    CF["AWS CloudFront<br/>HTTPS + CDN Global"]
    S3F["AWS S3 (OAC)<br/>Frontend React 19 + Vite"]
    ALB["AWS Application Load Balancer<br/>Health Check /api/live"]

    subgraph VPC["AWS VPC — us-east-1 (Norte da Virgínia)"]
        subgraph Back["Backend Escalado em 2 AZs"]
            B1["EC2 folheia-back-1 (us-east-1a)<br/>catalog-api :8000<br/>scraper-amazon :8003<br/>scraper-ml :8004"]
            B2["EC2 folheia-back-2 (us-east-1b)<br/>catalog-api :8000<br/>scraper-amazon :8003<br/>scraper-ml :8004"]
        end

        subgraph Data["Coordenação, Filas & Workers"]
            D1["EC2 folheia-data (us-east-1a)<br/>Redis Master :6379 + 2 Réplicas :6380/:6381<br/>3 Sentinels :26379-26381 (quórum 2/3)<br/>scraper-worker (x2) + catalog-worker"]
        end

        RDSP["AWS RDS PostgreSQL Primária<br/>Escritas + RYW (TLS sslmode=require)"]
        RDSR["AWS RDS PostgreSQL Réplica<br/>Leituras + Autocomplete pg_trgm/unaccent"]
    end

    CM["AWS Cloud Map (us-east-2)<br/>Namespace: Folheia"]
    S3C["AWS S3 (us-east-1)<br/>folheia-bucket (capas)"]

    USER --> CF
    CF -->|"/* (SPA + duna.epub)"| S3F
    CF -->|"/api/*"| ALB
    ALB --> B1
    ALB --> B2
    B1 & B2 -->|"Service Discovery (IPs privados)"| CM
    B1 & B2 -->|"Sentinel / Locks / Cache / RYW"| D1
    B1 & B2 -->|"Escrita + RYW"| RDSP
    B1 & B2 -->|"Leitura pública + Sugestões"| RDSR
    D1 -->|"Ingestão de catálogo"| RDSP
    D1 -->|"Upload de capas"| S3C
    RDSP -.->|"Replicação"| RDSR
```

---

## 📌 Histórico de Entregas

### Segunda Entrega: Conexão Cliente-Servidor e Deploy Inicial
* Desenvolvimento da primeira conexão entre cliente e servidor, tornando possível que o usuário pesquise obras registradas no banco de dados.
* Primeiro deploy na AWS, configurando portas para comunicação com a rede externa.
* Definição da stack inicial:
  * **Backend:** FastAPI + Uvicorn + SQLAlchemy + PostgreSQL (AWS RDS).
  * **Frontend:** Node.js + React.
* Carga inicial com acervo bibliográfico do OpenLibrary via ETL em DuckDB ([`backend/database/init_db.py`](backend/database/init_db.py)).

### Terceira Entrega: Coordenação Distribuída, Replicação e Alta Disponibilidade

Nesta etapa foram implementados os pilares de **Sistemas Distribuídos** no ecossistema de mensageria e cache (Redis) e no banco relacional (AWS RDS):

#### 1. Mecanismos de Coordenação Distribuída
* **Exclusão Mútua (Distributed Locks):**
  * Implementação em [`backend/services/queue_service.py`](backend/services/queue_service.py) utilizando o padrão atômico `SET lock:scrape:<isbn> <uuid> NX EX 120`.
  * Garante que múltiplos workers concorrentes não processem o mesmo ISBN simultaneamente, prevenindo sobrecarga em marketplaces externos e chamadas redundantes.
  * O TTL intrínseco previne *deadlocks* caso um worker sofra terminação abrupta.
* **Eleição de Líder e Consenso Distribuído (Redis Sentinel):**
  * Configuração de 3 instâncias de Sentinel ([`backend/sentinel/sentinel.conf`](backend/sentinel/sentinel.conf) e [`deploy/docker-compose.data.yaml`](deploy/docker-compose.data.yaml)) com quórum de maioria (2 de 3), eliminando riscos de *split-brain*.
  * Monitoramento constante do Master: transição automática de `SDOWN` (falha subjetiva) para `ODOWN` (falha objetiva) e promoção dinâmica de uma réplica a novo líder em caso de queda (~3–5s).
  * Inclusão de endpoint de Chaos Engineering (`POST /admin/chaos/derrubar-master`, protegido por `ENABLE_CHAOS_ENDPOINTS`) para validar a eleição em tempo real.
* **Coordenação Produtor-Consumidor e Anti-Duplicação:**
  * Enfileiramento via `LPUSH`/`RPUSH` com suporte a prioridade e consumo bloqueante eficiente via `BRPOP`.
  * Conjunto temporário `fila:itens` gerenciado com `SADD`, `SISMEMBER` e `SREM` para evitar duplicidade de tarefas enquanto aguardam atendimento.

#### 2. Esquema de Nomeação de Recursos e Serviços
* **Namespaces Hierárquicos no Redis:**
  * `queue:scrape` e `queue:catalog:ingest`: filas principais de scraping e ingestão no catálogo/S3.
  * `fila:itens`: *Set* de deduplicação temporária na fila.
  * `lock:scrape:<isbn>`: locks distribuídos de exclusão mútua por recurso.
  * `resultado:scrape:<isbn>`: cache individual por livro com ofertas em JSON (TTL 24h).
  * `sugestoes:<tipo>:<termo_norm>:<limite>`: cache curto de autocomplete (TTL 5 min).
  * `worker:heartbeat:<worker_id>`: heartbeats efêmeros dos nós consumidores (TTL 25s).
  * `metrics:worker:<worker_id>` e `metrics:worker:historico`: telemetria e histórico deslizante das últimas 50 execuções.
  * `ryw:user:<usuario_id>`: flag temporária de consistência *Read-Your-Writes* (TTL 5s).
  * `livro:<tipo>:<termo>`: cache-aside das obras consultadas (TTL 1h positivo / 60s negativo).
* **Descoberta Dinâmica de Serviços (Service Discovery):**
  * **AWS Cloud Map** (namespace `Folheia`, serviços `scraper-amazon` e `scraper-mercadolivre`) gerenciado por [`backend/services/service_discovery.py`](backend/services/service_discovery.py).
  * Resolução lógica do Redis Master (`mymaster`) via `redis.sentinel.Sentinel`, reconectando automaticamente após failovers.

#### 3. Replicação de Dados e Modelos de Consistência
* **Topologia de Replicação Redis:** 1 nó Master com persistência AOF + 2 Réplicas ativas.
* **Modelo de Consistência Semi-Síncrona (*Tunable Consistency*) via `WAIT`:** `salvar_resultado` utiliza `WAIT 2 1000` para confirmar replicação antes de concluir a tarefa.
* **Consistência "Read-Your-Writes" (RYW) no PostgreSQL RDS:**
  * Implementação em [`backend/database/replica_fallback.py`](backend/database/replica_fallback.py).
  * Leituras públicas (`/buscar-livros` e `/sugestoes-livros`) vão para a **Réplica de Leitura** (`DB_REPLICA_HOST`); mutações na biblioteca gravam `ryw:user:<id>` no Redis por 5s e direcionam leituras imediatas do autor da escrita para a **Primária**.

#### 4. Painel Exclusivo de Administração e Telemetria
* **Backend:** Endpoints em [`backend/routers/admin.py`](backend/routers/admin.py) para telemetria Redis, fontes de livros, moderação de denúncias e auditoria.
* **Frontend:** Interface React em [`frontend/src/AdminDashboard.jsx`](frontend/src/AdminDashboard.jsx), [`frontend/src/pages/AdminFontes.jsx`](frontend/src/pages/AdminFontes.jsx) e [`frontend/src/pages/AdminModeracao.jsx`](frontend/src/pages/AdminModeracao.jsx).

### Quarta Entrega: Tolerância a Falhas, Segurança e Monitoramento

#### 1. Mecanismos de Tolerância a Falhas (Detecção e Recuperação)
* **Taxonomia Formal de Falhas:** [`backend/core/errors.py`](backend/core/errors.py) (`ErroFolheia` e `classificar_erro`) classificando falhas em **Parada**, **Omissão**, **Temporização**, **Resposta** e **Arbitrária**.
* **Retry com Backoff Exponencial e Dead-Letter Queue (DLQ):** [`backend/services/queue_service.py`](backend/services/queue_service.py) com reprocessamento (`5s -> 10s -> 20s`, até 3 tentativas) em *Sorted Sets* (`<fila>:retry`) e isolamento em `<fila>:dlq`.
* **Circuit Breaker e Degradação Graciosa:** [`backend/core/redis_client.py`](backend/core/redis_client.py) (janela de 15s) com fallback automático para memória local no rate limit, leitura direta no banco no cache de catálogo e fallback seguro em RYW/revogação.
* **Failover em Múltiplas Camadas:** Nginx (`least_conn` + `proxy_next_upstream` local), AWS ALB (produção), failover de instâncias no [`backend/services/scraper_client.py`](backend/services/scraper_client.py), isolamento entre lojas com `asyncio.gather(..., return_exceptions=True)` e retry exponencial no frontend ([`frontend/src/api.js`](frontend/src/api.js)).

#### 2. Segurança: Criptografia, Autenticação e Autorização
* **Criptografia:** senhas com `bcrypt` + salt aleatório ([`backend/core/security.py`](backend/core/security.py)), JWT `HS256` com `jti` e validação obrigatória de `AUTH_SECRET` em produção, **HTTPS/TLS 1.3** na borda (CloudFront) e **TLS (`sslmode=require`)** na comunicação com o AWS RDS PostgreSQL.
* **Autenticação e MFA:** login, verificação de e-mail, **MFA via TOTP (RFC 6238)** em tempo constante (`hmac.compare_digest`) e revogação de sessão (`revoked:jti:<jti>`) no logout.
* **Autorização, Privacidade (LGPD) e Rate Limiting:** RBAC dinâmico validado no banco a cada requisição ([`backend/core/deps.py`](backend/core/deps.py)), gestão de consentimentos, exportação (JSON/CSV) e anonimização de conta ([`backend/routers/profile.py`](backend/routers/profile.py)), cabeçalhos HTTP de segurança, CORS restrito e rate limiting distribuído em [`backend/core/rate_limit_redis.py`](backend/core/rate_limit_redis.py).

#### 3. Logs e Monitoramento
* Correlação de ponta a ponta via `X-Request-ID`, identificação do nó servidor via `X-Served-By`, trilha persistente de auditoria ([`backend/core/audit.py`](backend/core/audit.py)), heartbeats de workers e healthchecks `/live`, `/health` e `/testar-conexao`.

### Quinta Entrega (Entrega Final — 14/12/2026): Deploy Distribuído em Nuvem, Escalabilidade e Experiência Completa

#### 1. Implantação Multi-EC2 com Load Balancer e CDN HTTPS na AWS (`us-east-1`)
* **Entrada HTTPS e Frontend Desacoplado:** Frontend React/Vite hospedado no **AWS S3** (acesso privado via **OAC**) e distribuído globalmente via **AWS CloudFront** (`https://djdnlt6nozf3t.cloudfront.net`) com redirecionamento automático HTTP → HTTPS (TLS 1.3), fallback SPA (`403/404 → /index.html`) e encaminhamento de `/api/*` para o ALB.
* **Escalabilidade Horizontal do Backend:** **AWS Application Load Balancer (`alb-folheia`)** distribuindo tráfego entre **2 instâncias EC2 (`folheia-back-1` em `us-east-1a` e `folheia-back-2` em `us-east-1b`)** com health check ativo em `GET /api/live` e cabeçalho `X-Served-By` comprovando alternância entre nós.
* **Camada Dedicada de Coordenação e Workers (`folheia-data`):** EC2 própria executando **Redis Master + 2 Réplicas + 3 Sentinels** anunciando o IP privado da VPC (`172.31.14.145`) para failover automático real entre máquinas, além de 2 réplicas de `scraper-worker` e `catalog-worker`.
* **Cloud Map Pronto para Multi-EC2:** [`backend/services/service_discovery.py`](backend/services/service_discovery.py) atualizado com detecção automática de IP privado e `InstanceId` via **AWS EC2 IMDSv2** / `SERVICE_ADVERTISE_IP`, acompanhado do utilitário [`scripts/cleanup_cloudmap.py`](scripts/cleanup_cloudmap.py) para auditoria e limpeza de instâncias obsoletas.
* **Compatibilidade ALB + Nginx:** middleware ASGI `StripApiPrefixMiddleware` em [`backend/server.py`](backend/server.py) unificando requisições `/api/*` (AWS ALB) e `/*` (Nginx local/testes), além de DNS dinâmico (`resolver 127.0.0.11`) em [`backend/nginx/nginx.conf`](backend/nginx/nginx.conf).
* **Infraestrutura como Código de Deploy:** stacks separadas por papel em `deploy/` ([`docker-compose.backend.yaml`](deploy/docker-compose.backend.yaml), [`docker-compose.data.yaml`](deploy/docker-compose.data.yaml), [`docker-compose.frontend.yaml`](deploy/docker-compose.frontend.yaml), [`ec2-bootstrap.sh`](deploy/ec2-bootstrap.sh) e [`.env.prod.example`](deploy/.env.prod.example)).

#### 2. Qualidade de Busca, Autocomplete `pg_trgm`, Interface Compacta e Leitor de eBook
* **Filtro de Relevância de Títulos nos Scrapers:** [`backend/scrappers/filtro_titulo.py`](backend/scrappers/filtro_titulo.py) em Python puro (normalização NFKD sem acentos, match por frase/tokens relevantes, *fuzzy matching* controlado e proteção de números), integrado à Amazon, Mercado Livre e `book_service.py` para descartar anúncios patrocinados e itens não relacionados.
* **Autocomplete Tolerante a Erros com PostgreSQL `pg_trgm` + `unaccent`:** migração idempotente [`backend/database/migrate_trgm.py`](backend/database/migrate_trgm.py) (índices parciais `GIN` com `CONCURRENTLY` sobre `public.f_unaccent`), rota pública `GET /sugestoes-livros` na RDS Réplica com cache curto no Redis e componente [`frontend/src/components/SearchSuggestions.jsx`](frontend/src/components/SearchSuggestions.jsx) com debounce, `AbortController` e navegação por teclado.
* **Interface Compacta Estilo Marketplace + Leitor de eBook (`/leitor`):** cabeçalho unificado com barra principal (busca central + autocomplete + conta) e barra superior auxiliar, cards de resultado e comparação mais densos, rodapé compacto e página oficial [`frontend/src/pages/LeitorEbook.jsx`](frontend/src/pages/LeitorEbook.jsx) com suporte a upload/*drag-and-drop* de arquivos `.EPUB`, amostra de *Duna*, 3 temas (`Claro`, `Sépia`, `Escuro`), ajuste de fonte, progresso salvo por livro e Modo Foco.

---

## 🏗️ Estrutura Atual do Repositório

```text
Folheia/
├── backend/
│   ├── core/
│   │   ├── audit.py                   # Trilha de auditoria persistente (LGPD/Admin)
│   │   ├── config.py                  # Configurações, NODE_ID, TLS RDS e pool de conexões
│   │   ├── database.py                # Engines SQLAlchemy (RDS Primária e Réplica com TLS)
│   │   ├── deps.py                    # Autenticação Bearer JWT e RBAC dinâmico
│   │   ├── errors.py                  # Taxonomia dos 5 tipos de falhas distribuídas
│   │   ├── rate_limit_redis.py        # Rate limiting distribuído no Redis com fallback local
│   │   ├── redis_client.py            # Cliente Redis Sentinel com Circuit Breaker
│   │   └── security.py                # Bcrypt, JWT HS256, MFA TOTP e denylist de tokens
│   ├── crud/                          # Operações de banco (pg_trgm/unaccent, biblioteca, usuários)
│   ├── database/
│   │   ├── init_db.py                 # ETL DuckDB (OpenLibrary) e schema inicial PostgreSQL
│   │   ├── migrate_library.py         # Migração da biblioteca pessoal
│   │   ├── migrate_security.py        # Migração de segurança, MFA, consentimentos e auditoria
│   │   ├── migrate_trgm.py            # Migração idempotente pg_trgm + unaccent + índices GIN
│   │   └── replica_fallback.py        # Roteamento dinâmico Read-Your-Writes (RYW)
│   ├── models/                        # Modelos ORM (book, user, privacy, admin)
│   ├── nginx/nginx.conf               # Proxy reverso / Load Balancer local com DNS dinâmico
│   ├── routers/                       # Endpoints REST (admin, auth, books, library, moderation, profile, scrap, system)
│   ├── schemas/                       # DTOs Pydantic (inclui SugestaoLivro / RespostaSugestoes)
│   ├── scrappers/
│   │   ├── filtro_titulo.py           # Filtro de similaridade contra anúncios patrocinados/irrelevantes
│   │   ├── scraper_amazon.py          # Scraper Amazon por ISBN/URL
│   │   ├── scraper_amazon_titulo.py   # Scraper Amazon por título (Bright Data)
│   │   └── scraper_mercadolivre.py    # Scraper Mercado Livre por título (Bright Data)
│   ├── sentinel/sentinel.conf         # Configuração base do Redis Sentinel (quórum 2/3)
│   ├── services/                      # Regras de negócio, cache, filas, S3, ScraperClient e Cloud Map
│   ├── tests/                         # Suíte automatizada (97 testes unittest)
│   │   ├── test_api.py
│   │   ├── test_autocomplete.py
│   │   ├── test_book_service.py
│   │   ├── test_deploy_readiness.py
│   │   ├── test_fault_tolerance.py
│   │   ├── test_filtro_titulo.py
│   │   ├── test_library.py
│   │   ├── test_scraper_client_unit.py
│   │   ├── test_security.py
│   │   └── manual/                    # Scripts manuais de integração ao vivo
│   ├── catalog_worker.py              # Worker de ingestão de catálogo e upload de capas no S3
│   ├── scraper_service.py             # Microsserviço HTTP do Scraper Amazon (:8003)
│   ├── scraper_service_mercadolivre.py# Microsserviço HTTP do Scraper Mercado Livre (:8004)
│   ├── server.py                      # Aplicação FastAPI + middlewares ASGI (/api, segurança, X-Served-By)
│   ├── worker.py                      # Worker consumidor de scraping assíncrono
│   ├── docker-compose.yaml            # Orquestração completa para desenvolvimento local
│   ├── Dockerfile                     # Imagem multi-stage da API / Scrapers
│   └── Dockerfile.worker              # Imagem dos Workers
│
├── frontend/                          # SPA React 19 + Vite 8
│   ├── public/                        # Assets estáticos (duna.epub, favicon.svg, icons.svg)
│   ├── src/
│   │   ├── auth/                      # Contexto JWT / sessão
│   │   ├── components/                # Header (estilo marketplace), Footer, SearchSuggestions, BookCover, Modal, etc.
│   │   ├── pages/                     # Home, ScraperAmazon, LeitorEbook, Biblioteca, Perfil, AdminFontes, AdminModeracao, Login, Cadastro
│   │   ├── ui/                        # ToastProvider
│   │   ├── AdminDashboard.jsx         # Painel administrativo e telemetria Redis/Workers
│   │   ├── api.js                     # Cliente HTTP com retry exponencial e AbortController
│   │   └── App.jsx / App.css          # Rotas e tema visual compacto (Azul #14213d + Dourado #fca311)
│   ├── Dockerfile                     # Build multi-stage + Nginx estático
│   └── nginx.conf                     # Nginx SPA + /healthz
│
├── deploy/                            # Infraestrutura de deploy multi-EC2 na AWS
│   ├── docker-compose.backend.yaml    # Stack das EC2s de Backend (API + Scrapers)
│   ├── docker-compose.data.yaml       # Stack da EC2 de Dados (Redis Sentinel + Workers)
│   ├── docker-compose.frontend.yaml   # Stack opcional de Frontend em EC2
│   ├── ec2-bootstrap.sh               # Bootstrap automático de EC2 (Docker, swap 1 GB, IMDSv2)
│   └── .env.prod.example              # Template de variáveis de produção
│
├── scripts/
│   ├── cleanup_cloudmap.py            # Auditoria e limpeza de instâncias antigas no AWS Cloud Map
│   └── purge_deleted_users.py         # Expurgo agendado de contas excluídas (LGPD)
│
├── acervo_data/                       # Dumps OpenLibrary e documentação técnica (inclui GUIA_DEPLOY_AWS.md)
└── README.md
```

---

## 📚 Biblioteca Pessoal e Edições Próprias

Cada usuário autenticado possui **uma** biblioteca pessoal (`library`), criada automaticamente no primeiro acesso. Os itens são os vínculos (`link_library`) entre a biblioteca e as edições (`editions`).

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/biblioteca?page=1&limit=20&q=` | Lista a biblioteca pessoal paginada |
| `GET` | `/biblioteca/itens/{item_id}` | Detalha um item da biblioteca |
| `POST` | `/biblioteca/livros` | Adiciona obra oficial (`{"edition_id": 1}` ou `{"isbn": "978..."}`) |
| `POST` | `/biblioteca/edicoes-proprias` | Cria edição própria (`verificada=false`, privada do criador) |
| `GET` | `/biblioteca/edicoes-proprias` | Lista edições próprias do usuário |
| `DELETE` | `/biblioteca/itens/{item_id}` | Remove item da biblioteca |

* `verificada=TRUE` identifica obras oficiais do catálogo público; `verificada=FALSE` restringe visibilidade exclusivamente ao criador (`id_usuario_criador`), nunca aparecendo em `/buscar-livros` nem em `/sugestoes-livros`.

---

## 🚀 Como Executar

### 1. Desenvolvimento Local (Docker Compose)
Sobe Nginx (Load Balancer local), 2 réplicas da API, 3 `scraper-worker`, `catalog-worker`, Scrapers Amazon/Mercado Livre, Frontend e Cluster Redis Sentinel (1 Master + 2 Réplicas + 3 Sentinels):

```bash
docker compose -f backend/docker-compose.yaml up -d --build
```

* **Aplicação Web (via Nginx):** `http://localhost`
* **Documentação da API (Swagger):** `http://localhost/api/docs`
* **Health Check:** `http://localhost/api/health` e `http://localhost/api/live`

### 2. Produção na AWS (Multi-EC2 + ALB + S3/CloudFront)
Siga o passo a passo completo em [`acervo_data/docs/GUIA_DEPLOY_AWS.md`](acervo_data/docs/GUIA_DEPLOY_AWS.md) utilizando os composes em `deploy/`.

Para ativar os índices `pg_trgm` + `unaccent` no RDS PostgreSQL:
```bash
python backend/database/migrate_trgm.py
```

Para auditar ou remover instâncias antigas no AWS Cloud Map:
```bash
python scripts/cleanup_cloudmap.py
python scripts/cleanup_cloudmap.py --keep-ip <IP_BACK_1> --keep-ip <IP_BACK_2> --apply
```

---

## 🧪 Testes Automatizados e Validação

### Backend (**97 testes** — API, Autocomplete `pg_trgm`, Filtro de Scrapers, Biblioteca, Segurança/MFA/RBAC, Tolerância a Falhas e Prontidão AWS)
```powershell
cd backend
python -m unittest discover -s tests -p "test_*.py" -v
```

### Frontend (Lint + Build de Produção)
```powershell
cd frontend
npm run lint
npm run build
```

### Validação de Tolerância a Falhas ao Vivo (AWS)
* **Balanceamento e Failover do ALB:** requisições repetidas a `https://djdnlt6nozf3t.cloudfront.net/api/live` alternam `X-Served-By: back-1` e `back-2`; ao interromper uma EC2 de backend, o ALB redireciona 100% do tráfego para o nó saudável automaticamente.
* **Eleição Automática do Redis Sentinel:** ao interromper o `redis-master` na `folheia-data`, os 3 Sentinels (quórum 2/3) elegem em ~5s uma réplica (`6380` ou `6381`) como novo Master sem queda em `/api/health`.
