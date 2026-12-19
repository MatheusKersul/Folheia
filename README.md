<div align="center">

# 📖 Folheia

**Busca bibliográfica inteligente, comparação de preços de livros e biblioteca pessoal em uma única plataforma.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?logo=sqlalchemy&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis_Sentinel-DC382D?logo=redis&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-FFF000?logo=duckdb&logoColor=black)
![React](https://img.shields.io/badge/React_19-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Nginx](https://img.shields.io/badge/Nginx-009639?logo=nginx&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-232F3E?logo=amazonwebservices&logoColor=white)

</div>

---

## Sumário

- [Descrição](#descrição)
- [Funcionamento do sistema](#funcionamento-do-sistema)
- [Requisitos](#requisitos)
- [Instalação](#instalação)
- [Configuração](#configuração)
- [Uso](#uso)
- [Testes](#testes)
- [Estrutura de pastas](#estrutura-de-pastas)
- [Contribuição](#contribuição)

---

## Descrição

O Folheia é uma plataforma web distribuída que permite:

- **Pesquisar livros** em um catálogo bibliográfico (carga inicial do OpenLibrary) com autocomplete tolerante a erros de digitação (`pg_trgm` + `unaccent`).
- **Comparar preços** em múltiplos e-commerces (Amazon Brasil e Mercado Livre) por meio de scrapers assíncronos.
- **Gerenciar uma biblioteca pessoal**, incluindo edições próprias, visíveis apenas ao criador.
- **Ler eBooks `.EPUB`** no navegador, com temas, ajuste de fonte, progresso salvo e modo foco.
- **Administrar o sistema** com painel de telemetria, fontes de preço, moderação de denúncias e auditoria.

Segurança e privacidade: autenticação JWT, MFA (TOTP), controle de acesso por papéis (RBAC), *rate limiting*, auditoria e recursos de LGPD (consentimentos, exportação e exclusão de dados).

---

## Funcionamento do sistema

### Arquitetura

```mermaid
flowchart TB
    USER["Usuário (Navegador)"]
    CF["CloudFront (HTTPS + CDN)"]
    S3F["S3: Frontend React"]
    ALB["Application Load Balancer<br/>Health check /api/live"]

    subgraph VPC["AWS VPC"]
        subgraph Back["Backend em 2 zonas de disponibilidade"]
            B1["EC2 back-1<br/>API + scrapers"]
            B2["EC2 back-2<br/>API + scrapers"]
        end
        subgraph Data["Dados e workers"]
            D1["EC2 data<br/>Redis + 3 Sentinels<br/>scraper-workers + catalog-worker"]
        end
        RDSP["RDS PostgreSQL (primária)"]
        RDSR["RDS PostgreSQL (réplica de leitura)"]
    end

    CM["AWS Cloud Map<br/>Service Discovery"]
    S3C["S3: capas de livros"]

    USER --> CF
    CF -->|"/*"| S3F
    CF -->|"/api/*"| ALB
    ALB --> B1
    ALB --> B2
    B1 & B2 --> CM
    B1 & B2 -->|"filas, locks, cache"| D1
    B1 & B2 -->|"escrita"| RDSP
    B1 & B2 -->|"leitura e sugestões"| RDSR
    D1 --> RDSP
    D1 --> S3C
    RDSP -.->|"replicação"| RDSR
```

### Fluxo de uma busca com preços

1. O frontend consulta `/buscar-livros` e `/sugestoes-livros`. A API lê da **réplica** do PostgreSQL, usando similaridade trigrama.
2. Para obter preços, a API enfileira o ISBN em `queue:scrape` (Redis) e responde `202 Accepted`.
3. Um **scraper-worker** consome a fila com `BRPOP` e adquire um *lock* distribuído (`SET lock:scrape:<isbn> NX EX 120`). Assim, apenas um worker processa cada ISBN.
4. O worker chama os serviços de scraping (Amazon e Mercado Livre), localizados via Cloud Map ou variáveis de ambiente, e filtra os títulos irrelevantes.
5. O resultado é gravado no PostgreSQL e o frontend o consulta por `/scrap/status/{isbn}`. O **catalog-worker** ingere o catálogo e envia as capas ao S3.

### Componentes

| Componente | Responsabilidade |
|---|---|
| **API (`catalog-api`)** | FastAPI com rotas de autenticação, livros, biblioteca, perfil, moderação e administração. |
| **scraper-amazon / scraper-mercadolivre** | Serviços de coleta de preços por marketplace. |
| **scraper-worker** | Consome a fila de scraping com exclusão mútua por ISBN. |
| **catalog-worker** | Ingestão de catálogo e upload de capas no S3. |
| **Redis + Sentinel** | Filas, locks, cache e *rate limiting*. Três Sentinels (quórum 2/3) elegem uma nova réplica em segundos se o master cair. |
| **PostgreSQL** | Primária para escritas e réplica para leituras, com fallback automático. |
| **Nginx** | Balanceador local em desenvolvimento e servidor estático do SPA. |

### Alta disponibilidade e tolerância a falhas

- Múltiplas réplicas da API atrás de um balanceador, com *health checks* (`/api/live`, `/api/health`).
- Failover automático do Redis via Sentinel, sem queda da API.
- *Read-your-writes* e fallback da réplica para a primária.
- Endpoint de caos (`POST /admin/chaos/derrubar-master`), desativado por padrão, para validar o failover.

---

## Requisitos

| Ferramenta | Versão | Uso |
|---|---|---|
| Docker e Docker Compose | recente | Execução completa do ambiente (recomendado) |
| Python | 3.11+ | Backend (execução manual) |
| Node.js | 20+ | Frontend (execução manual) |
| PostgreSQL | 14+ | Banco de dados (execução manual) |
| Redis | 7+ | Filas, locks e cache (execução manual) |
| Conta AWS | opcional | Apenas para deploy em produção |

---

## Instalação

### Opção 1: Docker Compose (recomendada)

Sobe Nginx, 2 réplicas da API, workers, scrapers, frontend e o cluster Redis Sentinel (1 master, 2 réplicas e 3 sentinels).

```bash
git clone <url-do-repositorio> folheia
cd folheia
cp backend/.env.example backend/.env   # edite os valores (veja "Configuração")
docker compose -f backend/docker-compose.yaml up -d --build
```

### Opção 2: Execução manual

**Backend**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn server:app --reload --port 8000
```

**Frontend**

```bash
cd frontend
npm install
npm run dev
```

Na execução manual, tenha um PostgreSQL e um Redis acessíveis conforme o `.env`.

### Carga inicial do catálogo

O script `backend/database/init_db.py` faz a carga do acervo OpenLibrary (ETL com DuckDB) a partir dos dumps em `acervo_data/`:

```bash
python backend/database/init_db.py
python backend/database/migrate_trgm.py   # índices pg_trgm + unaccent (autocomplete)
```

---

## Configuração

A configuração é feita por variáveis de ambiente, em `backend/.env`. Use [`backend/.env.example`](backend/.env.example) como base. Para produção, use [`deploy/.env.prod.example`](deploy/.env.prod.example).

| Variável | Descrição | Padrão |
|---|---|---|
| `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME` | Conexão com o PostgreSQL (primária) | `postgres`, , , `5432`, `money` |
| `DB_REPLICA_HOST` | Host da réplica de leitura (opcional) | vazio |
| `APP_ENV` / `DEBUG` | Ambiente e modo de depuração | `development` / `true` |
| `AUTH_SECRET` | Segredo de assinatura dos tokens JWT (**obrigatório**) | vazio |
| `JWT_EXPIRACAO_MINUTOS` | Validade do token de acesso | `60` |
| `CORS_ORIGINS` | Origens permitidas (separadas por vírgula) | `http://localhost:3000,...` |
| `REQUIRE_EMAIL_VERIFICATION` | Exige verificação de e-mail no cadastro | `false` |
| `MFA_ISSUER`, `MFA_TOTP_*`, `MFA_TOKEN_MINUTOS` | Parâmetros do MFA (TOTP) | `Folheia`, `30s`, `6` dígitos |
| `RETENCAO_CONTA_EXCLUIDA_DIAS` | Retenção de contas excluídas (LGPD) | `30` |
| `RETENCAO_AUDITORIA_DIAS` | Retenção dos logs de auditoria | `365` |
| `RATE_LIMIT_ENABLED`, `RATE_LIMIT_*` | Limites de requisições por janela | habilitado |
| `ENABLE_CHAOS_ENDPOINTS` | Habilita os endpoints de caos | `false` |
| `REDIS_URL` | URL do Redis (modo simples) | `redis://localhost:6379/0` |
| `REDIS_USE_SENTINEL` | Usa Redis Sentinel | `false` |
| `REDIS_SENTINEL_HOSTS` | Lista `host:porta` dos sentinels | `sentinel-1:26379,...` |
| `REDIS_SENTINEL_MASTER_NAME` | Nome do master monitorado | `mymaster` |
| `S3_BUCKET_NAME`, `AWS_REGION`, `AWS_REGION_S3` | Armazenamento de capas e região AWS | vazio |

> [!IMPORTANT]
> Gere um `AUTH_SECRET` forte antes de subir o sistema:
> `python -c "import secrets; print(secrets.token_urlsafe(48))"`
> Nunca versione o arquivo `.env`.

---

## Uso

### Acessos locais (Docker Compose)

| Recurso | URL |
|---|---|
| Aplicação web | http://localhost |
| Documentação da API (Swagger) | http://localhost/api/docs |
| Health check | http://localhost/api/health e http://localhost/api/live |

### Exemplos de API

```bash
# Cadastro
curl -X POST http://localhost/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"nome": "Maria", "email": "maria@exemplo.com", "senha": "SenhaForte123"}'

# Login (retorna o token de acesso)
curl -X POST http://localhost/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "maria@exemplo.com", "senha": "SenhaForte123"}'

# Busca de livros e sugestões (autocomplete)
curl "http://localhost/api/buscar-livros?q=duna"
curl "http://localhost/api/sugestoes-livros?q=dun"

# Biblioteca pessoal (requer token)
curl http://localhost/api/biblioteca -H "Authorization: Bearer <TOKEN>"

curl -X POST http://localhost/api/biblioteca/livros \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"isbn": "9788576573135"}'
```

> Os campos exatos de cada payload estão no Swagger (`/api/docs`).

### Principais rotas

| Grupo | Rotas |
|---|---|
| Autenticação | `/auth/register`, `/auth/login`, `/auth/me`, `/auth/logout`, `/auth/mfa/*`, `/auth/verify-email` |
| Livros | `/buscar-livros`, `/sugestoes-livros`, `/buscar-precos` |
| Biblioteca | `/biblioteca`, `/biblioteca/livros`, `/biblioteca/edicoes-proprias`, `/biblioteca/itens/{id}` |
| Scraping | `/scrap/enfileirar`, `/scrap/status/{isbn}`, `/scrap/fila/tamanho` |
| Perfil e LGPD | `/perfil`, `/perfil/consentimentos`, `/perfil/exportar` |
| Moderação | `/denuncias`, `/denuncias/minhas` |
| Administração | `/admin/telemetria/redis`, `/admin/fontes`, `/admin/denuncias`, `/admin/auditoria` |
| Sistema | `/live`, `/health` |

### Frontend

| Página | Função |
|---|---|
| Home | Busca com autocomplete e comparação de preços |
| Biblioteca | Livros salvos e edições próprias |
| Leitor (`/leitor`) | Leitor de `.EPUB` com *drag-and-drop* e 3 temas (claro, sépia e escuro) |
| Perfil | Dados da conta, MFA e consentimentos |
| Administração | Telemetria, fontes de preço e moderação (apenas administradores) |

### Deploy em produção (AWS)

Use os arquivos de [`deploy/`](deploy/) em instâncias EC2 separadas:

| Arquivo | Destino |
|---|---|
| `docker-compose.backend.yaml` | EC2s de backend (API + scrapers) |
| `docker-compose.data.yaml` | EC2 de dados (Redis Sentinel + workers) |
| `docker-compose.frontend.yaml` | Frontend em EC2 (opcional) |
| `ec2-bootstrap.sh` | Prepara a instância (Docker, swap, IMDSv2) |

O passo a passo completo está em [`acervo_data/docs/GUIA_DEPLOY_AWS.md`](acervo_data/docs/GUIA_DEPLOY_AWS.md).

Scripts utilitários:

```bash
python scripts/cleanup_cloudmap.py                 # audita instâncias antigas no Cloud Map
python scripts/purge_deleted_users.py              # expurga contas excluídas (LGPD)
```

---

## Testes

**Backend**

```bash
cd backend
python -m unittest discover -s tests -p "test_*.py" -v
```

Cobertura: API, autocomplete, filtro de títulos, biblioteca, segurança (MFA e RBAC), tolerância a falhas e prontidão de deploy.

**Frontend**

```bash
cd frontend
npm run lint
npm run build
```

---

## Estrutura de pastas

```text
Folheia/
├── backend/
│   ├── server.py                 # Entrada da API FastAPI
│   ├── worker.py                 # Worker de scraping (consumidor da fila)
│   ├── catalog_worker.py         # Worker de ingestão de catálogo e capas
│   ├── scraper_service*.py       # Serviços HTTP de scraping (Amazon / Mercado Livre)
│   ├── core/                     # Config, segurança, deps, erros, auditoria, Redis, rate limit
│   ├── routers/                  # Rotas: auth, books, library, profile, moderation, admin, scrap, system
│   ├── services/                 # Regras de negócio, fila, S3, service discovery, scraper client
│   ├── crud/                     # Acesso a dados por domínio
│   ├── models/                   # Modelos SQLAlchemy
│   ├── schemas/                  # Schemas Pydantic
│   ├── database/                 # Conexão, ETL (init_db), migrações e fallback de réplica
│   ├── scrappers/                # Scrapers e filtro de títulos
│   ├── sentinel/                 # Configuração do Redis Sentinel
│   ├── nginx/                    # Nginx (balanceador local)
│   ├── tests/                    # Testes automatizados e manuais
│   ├── Dockerfile / Dockerfile.worker
│   ├── docker-compose.yaml       # Ambiente local completo
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── pages/                # Home, Biblioteca, LeitorEbook, Perfil, Login, Cadastro, Admin*
│   │   ├── components/           # Header, Footer, Modal, SearchSuggestions, rotas protegidas...
│   │   ├── auth/                 # Contexto e provider de autenticação
│   │   ├── ui/                   # Toasts
│   │   └── api.js                # Cliente HTTP com retry e cancelamento
│   ├── Dockerfile / nginx.conf
│   └── vite.config.js
├── deploy/                       # Composes de produção, bootstrap EC2 e .env de produção
├── scripts/                      # Utilitários operacionais (Cloud Map, expurgo LGPD)
├── acervo_data/                  # Dumps do OpenLibrary e documentação (docs/)
└── README.md
```

---

## Contribuição

1. Faça um *fork* do repositório e crie uma branch a partir da `main`:
   ```bash
   git checkout -b feat/minha-funcionalidade
   ```
2. Implemente a mudança, com testes quando houver regra de negócio.
3. Antes de abrir o PR, valide:
   ```bash
   cd backend && python -m unittest discover -s tests -p "test_*.py"
   cd ../frontend && npm run lint && npm run build
   ```
4. Use mensagens de commit no padrão [Conventional Commits](https://www.conventionalcommits.org/pt-br/), por exemplo `feat: adiciona filtro por editora` ou `fix: corrige paginação da biblioteca`.
5. Abra um *Pull Request* descrevendo o que mudou, o motivo e como testar.

Diretrizes:

- Não versione segredos (`.env`, chaves AWS). Use os arquivos `.env.example`.
- Mantenha o estilo do código existente e documente novas variáveis de ambiente neste README.
- Para bugs e sugestões, abra uma *issue* com passos para reproduzir.
