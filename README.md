# CreatorPulse

Social media analytics for content creators. CreatorPulse tracks your latest **YouTube** videos and Shorts, **Instagram** Reels, posts and Stories, and **Facebook** Reels and posts. It keeps a history of their metrics, works out growth and a 0–100 **Creator Score**, generates **AI insights** with OpenAI, and sends **email alerts**.

| Layer | Technology |
|---|---|
| API | FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, APScheduler |
| Database | PostgreSQL 16 |
| Frontend | Next.js 16 (App Router), React 19, Recharts |
| Auth | JWT access tokens + rotating refresh tokens (httpOnly cookie), role-based access |
| Ops | Docker, Docker Compose, Azure Container Apps (Bicep), GitHub Actions |

---

## Architecture

```
Browser ──► web (Next.js) ──/api/* proxy──► api (FastAPI) ──► PostgreSQL
                                               ▲
                     worker (APScheduler, every 30 min) ──► YouTube / Instagram / Facebook APIs
                                               │                 OpenAI · SMTP
```

* **web**: dashboard UI. A same-origin route handler (`src/app/api/[...path]/route.ts`) forwards `/api/*` calls to the API, so the refresh-token cookie stays first-party. The backend URL is set at runtime with `BACKEND_URL`.
* **api**: REST API with Swagger docs at `/docs`. Migrations run on startup, serialised by a Postgres advisory lock.
* **worker**: runs the sync job every `SYNC_INTERVAL_MINUTES`. A Postgres advisory lock guarantees that only one sync runs at a time.

### Backend layout (`backend/app`)

```
core/          config, security (JWT/bcrypt), Fernet token encryption, logging, errors
db/            engine/session, declarative base (UTC datetimes, naming conventions)
models/        users, refresh_tokens, platform_connections, social_accounts,
               posts, metrics_snapshots, ai_insights, alert_events
repositories/  data access (repository pattern, no commits)
integrations/  YouTube, Instagram, Facebook clients, OAuth providers, retrying HTTP client
services/      auth, connections, sync workflow, analytics, creator score, AI insights,
               alerts, email, dashboard (business logic and transactions)
schemas/       Pydantic request/response models
api/           dependencies (auth, RBAC, DI) and v1 routers
scheduler/     APScheduler job registration
worker.py      standalone scheduler process
```

## Features

### Integrations
| Platform | Content | Metrics |
|---|---|---|
| YouTube (Data API v3 + Analytics API) | Latest uploads, with Shorts detected (≤ 3 min plus a `youtube.com/shorts/{id}` probe, falling back to `#shorts`) | views, likes, comments, publish date, retention (average view %) |
| Instagram (Graph API) | Latest Reel, latest feed post, active Stories | views, likes, comments, reach, impressions*, saves, shares |
| Facebook (Graph API) | Latest Reel (`video_reels`), latest Page post | views, reactions (with breakdown), comments, shares |

\*Meta keeps deprecating individual metrics (for example `impressions`, replaced by `views`). If a combined insights request fails, CreatorPulse retries one metric at a time and skips the ones that are unavailable instead of failing the whole sync.

### Sync workflow (every 30 minutes)
1. Refresh OAuth tokens that are about to expire (Google refresh token, Meta long-lived token exchange).
2. Fetch the latest content for each connected account.
3. Upsert posts and save a new `metrics_snapshot`.
4. Calculate growth: per-snapshot growth % and views/hour, plus the **24 h growth %** shown on the cards.
5. Recompute post scores and the recency-weighted account **Creator Score**.
6. Evaluate alerts and send emails. Alerts are de-duplicated per post.

A rejected token marks the connection `expired`, so the user knows to reconnect. Any other error marks it `error`. Either way, the sync carries on with the other connections.

### Creator Score (0–100)
A weighted blend of five factors, each normalised against platform benchmarks (`services/creator_score.py`):

| Factor | Weight | Signal |
|---|---|---|
| Views | 25 % | log-scaled against a benchmark |
| Retention | 20 % | average view % (YouTube Analytics) |
| Likes | 20 % | like rate vs. benchmark |
| Comments | 15 % | comment rate vs. benchmark |
| Growth velocity | 20 % | log-scaled views/hour |

If a factor isn't available (for example, retention on Meta platforms), it's left out and the remaining weights are re-normalised. Account scores are a recency-weighted average of post scores, with a 14-day half-life.

### AI analytics
`POST /api/v1/insights/generate` creates four insights per platform:
* **Performance summary**, e.g. *"This YouTube Short is outperforming your average Shorts by 34%."* The latest post is compared with your other posts of the same format **at the same age**, using their snapshot history.
* **Predictions** for 24-hour and 7-day views, from a logarithmic growth curve fitted to the snapshots.
* **Best posting day and time**, from historical performance in your timezone.
* **Content ideas** built on your top-performing content.

The OpenAI model gets only the computed statistics (JSON mode) and writes the narrative and ideas. If `OPENAI_API_KEY` isn't set, or the call fails, deterministic templates are used instead.

### Alerts (email)
* **Views threshold**: the post passes your threshold (`views_alert_threshold`, default 100k). Sent once per post.
* **Viral growth**: views/hour is at least 3× the median velocity of your other posts.
* **Engagement drop**: engagement rate is 40 % or more below your median.

### Security
* bcrypt password hashing. Short-lived JWT access tokens (15 min).
* Refresh tokens rotate on every use and are stored as hashes. Replaying an old token **revokes the whole session family**. The browser keeps the refresh token in an `httpOnly`, `SameSite=Strict` cookie.
* OAuth tokens are **encrypted at rest** with Fernet (`MultiFernet` supports key rotation).
* OAuth `state` is a signed, short-lived JWT bound to the user and platform.
* Roles: `admin` (user management, global sync), `creator` (connect accounts, sync, generate insights), `viewer` (read-only). The first registered user becomes `admin`.
* Production startup refuses weak or default secrets. Security headers are set. Containers run as non-root.

---

## Quick start (Docker Compose)

```bash
cp .env.example .env          # optionally add OAuth / OpenAI credentials
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:3000 | Dashboard (register first; the first user is admin) |
| http://localhost:8000/docs | Swagger UI (ReDoc at `/redoc`, schema at `/openapi.json`) |
| http://localhost:8025 | Mailpit: catches alert emails locally |

## Connecting platforms

Each OAuth redirect URI is `{PUBLIC_API_URL}/api/v1/connections/{platform}/callback` (locally that's `http://localhost:3000/api/v1/connections/youtube/callback`, and so on).

* **YouTube**: in Google Cloud, enable the *YouTube Data API v3* and *YouTube Analytics API*, then create an OAuth client of type "Web application" and set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
* **Instagram / Facebook**: create a Meta app with *Facebook Login for Business* and set `META_APP_ID` and `META_APP_SECRET`. Instagram needs an Instagram **Business or Creator** account linked to a Facebook Page. The requested scopes are listed in `backend/app/integrations/oauth.py`.
* **Without an OAuth app**: open Connections, choose **Use token**, and paste an access token from the Google OAuth Playground or the Meta Graph API Explorer. Meta tokens are exchanged for long-lived tokens when the app credentials are set.

## Local development (without Docker)

```bash
# Backend
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://creatorpulse:creatorpulse@localhost:5432/creatorpulse
alembic upgrade head
uvicorn app.main:app --reload                       # API on :8000
python -m app.worker                                # scheduler (separate terminal)

# Frontend (Node >= 20.9)
cd frontend
npm install
BACKEND_URL=http://localhost:8000 npm run dev       # UI on :3000
```

## Testing & quality

```bash
cd backend
ruff check .
pytest --cov                     # unit + integration tests (SQLite in-memory, fake platform clients)
pytest -m integration            # only the API end-to-end tests
alembic upgrade head && alembic check    # migrations match the models

cd frontend
npm run lint && npm run typecheck && npm run build
```

* **Unit tests** cover security, encryption and key rotation, growth, predictions, posting-time analysis, trend bucketing, the Creator Score, alert rules, AI context building with LLM fallback, and the platform clients (against mocked HTTP responses, including Shorts detection and deprecated Meta metrics).
* **Integration tests** cover register/login, refresh rotation and reuse detection, cookie refresh and logout, RBAC, manual and OAuth connect flows, the sync workflow, dashboard cards, the 24h/7d/30d trends, post isolation between users, expired tokens, growth rate, and alert de-duplication.

## API overview

| Method | Path | Role |
|---|---|---|
| POST | `/api/v1/auth/register`, `/login`, `/refresh`, `/logout` | public |
| GET/PATCH | `/api/v1/users/me` | any |
| GET / PATCH | `/api/v1/users`, `/api/v1/users/{id}` | admin |
| GET | `/api/v1/connections` | viewer+ |
| GET | `/api/v1/connections/{platform}/authorize` | creator+ |
| GET | `/api/v1/connections/{platform}/callback` | OAuth redirect |
| POST | `/api/v1/connections/{platform}/token` | creator+ |
| DELETE | `/api/v1/connections/{id}` | creator+ |
| POST | `/api/v1/connections/sync` | creator+ |
| GET | `/api/v1/dashboard/overview`, `/trends?range=24h\|7d\|30d`, `/creator-score` | viewer+ |
| GET | `/api/v1/posts`, `/api/v1/posts/{id}` | viewer+ |
| GET / POST | `/api/v1/insights`, `/api/v1/insights/generate` | viewer+ / creator+ |
| GET | `/api/v1/alerts` | viewer+ |
| POST / GET | `/api/v1/admin/sync`, `/api/v1/admin/scheduler` | admin |
| GET | `/health`, `/health/ready` | public |

Errors share one shape: `{"error": {"code", "message", "details", "request_id"}}`.

---

## Deployment: Azure Container Apps

`infra/azure/main.bicep` provisions:
* Log Analytics, Azure Container Registry, and a user-assigned managed identity with `AcrPull`
* PostgreSQL Flexible Server 16 (Burstable B1ms, TLS required)
* A Container Apps environment with:
  * `creatorpulse-web`: public ingress, autoscales 1–5 replicas
  * `creatorpulse-api`: **internal** ingress only (reachable through the web proxy), autoscales 1–5 replicas, with liveness, readiness and startup probes
  * `creatorpulse-worker`: exactly one replica, no ingress

Secrets are passed as Container Apps secrets. Optional secrets are only created when they have a value.

### Manual deployment
```bash
az group create -n creatorpulse-rg -l eastus
# 1) shared infrastructure
az deployment group create -g creatorpulse-rg -f infra/azure/main.bicep \
  -p acrName=<uniqueacr> deployApps=false postgresAdminPassword=... jwtSecretKey=... tokenEncryptionKeys=...
# 2) images
az acr login -n <uniqueacr>
docker build -t <uniqueacr>.azurecr.io/creatorpulse-api:v1 backend && docker push <uniqueacr>.azurecr.io/creatorpulse-api:v1
docker build -t <uniqueacr>.azurecr.io/creatorpulse-web:v1 frontend && docker push <uniqueacr>.azurecr.io/creatorpulse-web:v1
# 3) apps
az deployment group create -g creatorpulse-rg -f infra/azure/main.bicep \
  -p acrName=<uniqueacr> imageTag=v1 postgresAdminPassword=... jwtSecretKey=... tokenEncryptionKeys=...
```
The `webUrl` output is the public URL. Register `{webUrl}/api/v1/connections/{platform}/callback` as an OAuth redirect URI with Google and Meta.

### GitHub Actions CI/CD (`.github/workflows/ci-cd.yml`)
* **Every push and PR**:
  * Backend: ruff, migrations applied and checked against a real PostgreSQL service, pytest with coverage.
  * Frontend: lint, typecheck, build.
  * PRs also build both Docker images.
* **Push to `main`**: signs in to Azure with OIDC, provisions the infrastructure, builds and pushes images tagged with the commit SHA, deploys the apps, and smoke-tests the public URL.

Configure the `production` environment in the repository:

| Kind | Names |
|---|---|
| Secrets | `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `POSTGRES_ADMIN_PASSWORD`, `JWT_SECRET_KEY`, `TOKEN_ENCRYPTION_KEYS`, `OPENAI_API_KEY`, `GOOGLE_CLIENT_SECRET`, `META_APP_SECRET`, `SMTP_PASSWORD` |
| Variables | `AZURE_RESOURCE_GROUP`, `ACR_NAME`, `GOOGLE_CLIENT_ID`, `META_APP_ID`, `SMTP_HOST`, `SMTP_USERNAME`, `ALERT_FROM_EMAIL` |

The Azure identity needs a federated credential for this repository's `production` environment, plus *Contributor* and *User Access Administrator* (or *Role Based Access Control Administrator*) on the resource group. The second role is needed to create the `AcrPull` role assignment.

> The workflow assumes `creatorpulse/` is the repository root. If it lives inside a larger monorepo, move `.github/workflows/ci-cd.yml` to that repository's root and prefix the `working-directory`, cache paths and Docker contexts with `creatorpulse/`.

## Configuration reference

See [.env.example](./.env.example) for every setting. The key production settings are `ENVIRONMENT=production`, a 32+ character `JWT_SECRET_KEY`, `TOKEN_ENCRYPTION_KEYS`, and `REFRESH_COOKIE_SECURE=true`.

To rotate encryption keys, prepend a new key (`TOKEN_ENCRYPTION_KEYS=new,old`) and deploy. Existing tokens can still be decrypted, and anything written from then on uses the new key.
