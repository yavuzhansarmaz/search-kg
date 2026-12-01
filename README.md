# Search KG API

Semantic search across wealth clients and their documents. Clients, documents, and relationships live in Neo4j; vectors live in Pinecone; Google Gemini provides document extraction, summaries, and chat answers. Design: [PLAN.md](docs/PLAN.md). Phase plan: [implementation-plan.md](docs/implementation-plan.md).

Deployed backend URL: https://search-kg.onrender.com (Render Free, branch `dev`; verified live: `/health` 200, seeded searches and chat pass — see the live acceptance test). The API key is shared with reviewers out of band and is never written in this README.

## Why Pinecone + Neo4j

Neo4j is the system of record: it stores client and document fields, the `HAS_DOCUMENT` relationship, and `vector_status`, and it answers graph and per-client lookups. Pinecone is the only vector store: it holds 1024-dimension cosine embeddings (`search-kg` index, `llama-text-embed-v2`) for semantic ranking. Neo4j nodes carry no `embedding` property and Neo4j has no vector index, so each store does the job it is good at and search hydrates Pinecone hits from Neo4j, keeping only `ACTIVE` records.

## Setup

Prerequisites: Docker with Compose, Python 3.12, Node 20 (frontend only), and free-tier Pinecone and Gemini keys for live ingestion/search (offline tests need no keys).

1. Copy the environment template and fill in local values (never commit `.env`):

   ```bash
   cp .env.example .env
   ```

2. Start the backend and Neo4j 5 Community:

   ```bash
   docker compose up --build
   ```

   The backend waits for Neo4j, bootstraps its schema idempotently, and serves on `http://localhost:8000`. Neo4j Browser is on `http://localhost:7474` (Bolt `7687`).

3. Or run the backend without Compose: `cd backend && uv venv .venv && uv pip install -e ".[dev]" && uv run uvicorn app.main:app --reload` (a Neo4j instance must still be reachable at `NEO4J_URI`).

4. Frontend (optional): `cd frontend && npm ci && npm run dev`, then open `http://localhost:3000` and enter the API key at the key gate. The key is kept only in `sessionStorage` and sent as `X-API-Key`.

### Environment variables

Every variable from `.env.example`; placeholders only, no real values in the repo.

| Variable | Used by | Meaning |
|---|---|---|
| `NEO4J_URI` | backend | Neo4j Bolt URI (`bolt://neo4j:7687` in Compose, AuraDB URI when deployed) |
| `NEO4J_USERNAME` | backend | Neo4j username |
| `NEO4J_PASSWORD` | backend, Compose | Neo4j password; Compose requires it in `.env` |
| `PINECONE_API_KEY` | backend | Pinecone API key (Inference embeddings + `search-kg` index) |
| `GEMINI_API_KEY` | backend | Google Gemini API key (extraction, summaries, chat) |
| `GEMINI_MODEL` | backend | Gemini model name |
| `API_KEY` | backend, seed, frontend user | Reviewer-facing key required in the `X-API-Key` header on every endpoint except `GET /health` |
| `FRONTEND_ORIGIN` | backend | Allowed CORS origin for the frontend |
| `BACKEND_URL` | keepalive | Deployed backend base URL pinged at `/health` |
| `API_BASE_URL` | seed | Base URL the seed script calls (local or deployed) |
| `NEXT_PUBLIC_API_BASE_URL` | frontend | Public backend base URL (not a secret) |

## Walkthrough: seed, search, and chat

Start the stack, export the base URL and your key locally (do not paste the key into any committed file), then run the seed. The seed creates John Doe (`john.doe@wealthplatform.com`) and his British Gas utility bill through the public API and is safe to re-run:

```bash
export API_BASE_URL=http://localhost:8000
export API_KEY='<your-api-key>'
cd backend && uv run python scripts/seed.py
```

Expected output (ids vary on a fresh database):

```text
client <client-id>: created; document <document-id>: created
```

A re-run reports `already seeded` for both. Equivalent curl calls:

```bash
curl -s -X POST "$API_BASE_URL/clients" -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"first_name":"John","last_name":"Doe","email":"john.doe@wealthplatform.com","description":"Private wealth client interested in retirement planning and tax-efficient investments.","social_links":["https://linkedin.com/in/johndoe"]}'
```

Expected `201` response (no `embedding` field is ever returned):

```json
{"id":"<client-id>","first_name":"John","last_name":"Doe","email":"john.doe@wealthplatform.com","description":"Private wealth client interested in retirement planning and tax-efficient investments.","social_links":["https://linkedin.com/in/johndoe"]}
```

Search for the platform name. This works because the client embedding text includes the email parts (`john doe wealthplatform com`) split from the email address:

```bash
curl -s "$API_BASE_URL/search?q=WealthPlatform" -H "X-API-Key: $API_KEY"
```

Expected `200`: the John Doe client is the top result (exact score varies):

```json
[{"kind":"client","id":"<client-id>","score":0.9,"first_name":"John","last_name":"Doe","email":"john.doe@wealthplatform.com","description":"Private wealth client interested in retirement planning and tax-efficient investments.","social_links":["https://linkedin.com/in/johndoe"]}]
```

Search for address proof. The utility bill is returned because its selectively embedded text includes the provider and address:

```bash
curl -s "$API_BASE_URL/search?q=address+proof" -H "X-API-Key: $API_KEY"
```

Expected `200`: the seeded utility-bill document is among the results:

```json
[{"kind":"document","id":"<document-id>","score":0.9,"client_id":"<client-id>","title":"Utility Bill - March 2024","type":"utility_bill","summary":"British Gas utility bill for John Doe at 12 Baker Street, London for March 2024, amount GBP 142.50.","created_at":"<timestamp>"}]
```

Ask a question in chat:

```bash
curl -s -X POST "$API_BASE_URL/chat" -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"question":"What address proof does John Doe have?"}'
```

Expected `200`: an `answer` grounded only in the search context, plus the same result shape as `sources`:

```json
{"answer":"John Doe has a British Gas utility bill for 12 Baker Street, London, which serves as address proof.","sources":[{"kind":"document","id":"<document-id>","score":0.9,"client_id":"<client-id>","title":"Utility Bill - March 2024","type":"utility_bill","summary":"British Gas utility bill for John Doe at 12 Baker Street, London for March 2024, amount GBP 142.50.","created_at":"<timestamp>"}]}
```

Other endpoints: `GET /clients`, `GET /clients/{id}`, `GET /clients/{id}/documents`, `POST /clients/{id}/documents`, and unauthenticated `GET /health` returning `{"status":"ok","neo4j":"ok"}`. Full contract: Swagger UI at `https://search-kg.onrender.com/docs` (locally `http://localhost:8000/docs`); click **Authorize** and enter the key for the `ApiKeyAuth` (`X-API-Key` header) scheme. Missing or wrong keys return `401`; `GET /health` stays open.

Note: Pinecone reads are eventually consistent, so a search immediately after seeding may briefly miss a new record; wait a few seconds and retry (the acceptance test polls for up to 30 seconds).

## Deduplication

Document creation first checks SHA-256 of the normalised content per client, then vector similarity per client: a nearest cosine score **> 0.95** returns `200` with the existing document and `duplicate: true` and creates nothing new. Identical content under a different client is a new document. The 0.95 threshold is deliberately high so different bills from the same provider are not merged.

## Testing

Offline suites need no keys; Pinecone, Gemini, and Neo4j are faked.

```bash
cd backend && uv run pytest        # backend suite, golden-dataset driven
cd frontend && npm test && npm run typecheck
```

Tests load expectations from `golden_dataset/` by case id (`gd-search-*`, `gd-dedup-*`, `gd-extract-*`, `gd-edge-*`, `gd-chat-*`). The comprehensive auth matrix is in `backend/tests/test_auth_comprehensive.py`, and the golden coverage audit is in `backend/tests/test_golden_coverage.py`.

Live acceptance (real Pinecone/Gemini/Neo4j, **not** part of the offline suite; last run against the deployed backend: **1 passed**): set `PINECONE_API_KEY`, `GEMINI_API_KEY`, `NEO4J_URI`, `API_KEY` (plus `API_BASE_URL` for the running backend), start the backend, then run:

```bash
cd backend && uv run pytest tests/test_acceptance.py -q
```

Without those variables the acceptance test is skipped, never fake-passed. It seeds via the API and polls `WealthPlatform` and `address proof` for up to 30 seconds.

## Free-tier limits, cold start, and keepalive

- **Pinecone:** free tier allows 5M tokens/month for Inference embedding; the `search-kg` index is 1024-dimension cosine.
- **Render:** Free gives 750 instance hours/month. Keeping one service awake 24/7 uses about 730 of them, leaving little headroom for a second free service.
- **Neo4j AuraDB Free:** an instance pauses after 72 hours without activity. The backend writes a daily `SystemHeartbeat` (at most once per 24 hours, checked on the 10-minute background loop) and reconciles leftover `PENDING` records on the same loop.
- **Cold start:** Render Free spins down after 15 minutes idle and the next request takes about 1 minute. An external scheduler (for example cron-job.org or UptimeRobot) should ping `GET /health` every 10 minutes; `.github/workflows/keepalive.yml` is a backup pinger only. `GET /health` runs only a cheap Neo4j `RETURN 1`, so pings also count as AuraDB activity without spending Pinecone or Gemini quota.

## Deploy (manual steps — backend deployed and verified)

1. Create a Neo4j AuraDB Free instance; note its URI, username, and password.
2. Create a Pinecone index named `search-kg` (1024 dimensions, cosine), or run `backend/scripts/create_pinecone_index.py` once with `PINECONE_API_KEY` set.
3. Create the Render Free web service from `render.yaml` (Docker, root `backend/`, health check `/health`) and set every env var in the Render dashboard (`sync: false` in the blueprint; values never go in the file).
4. Set the GitHub repo variable `BACKEND_URL` to the Render URL so the backup keepalive can ping it, and configure the external 10-minute `/health` pinger.
5. Optionally deploy the frontend on Vercel Hobby with root directory `frontend/` and `NEXT_PUBLIC_API_BASE_URL` set to the Render URL.
6. Seed the deployed backend (`API_BASE_URL` = deployed URL), run the walkthrough above against it, and run the live acceptance test. Share the API key with reviewers out of band only. Remaining manual extras: register the primary 10-minute external pinger (cron-job.org/UptimeRobot) on `https://search-kg.onrender.com/health`, and optionally deploy the frontend to Vercel (root `frontend/`, `NEXT_PUBLIC_API_BASE_URL=https://search-kg.onrender.com`). The GitHub keepalive workflow activates once it exists on the default branch.

## Layout

- `backend/` — FastAPI backend (Render, root `backend/`): `app/routers` → `app/services` → `app/repositories` / `app/clients`; tests in `backend/tests/`; scripts in `backend/scripts/`.
- `frontend/` — Next.js browser frontend (Vercel, root directory `frontend/`), source under `frontend/src/`, tests in `frontend/tests/`.
- `golden_dataset/` — source of truth for tests; tests reference case IDs such as `gd-search-*`.
- `docs/` — design plan ([PLAN.md](docs/PLAN.md)) and phase-by-phase [implementation-plan.md](docs/implementation-plan.md).
