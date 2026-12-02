# Search KG API

Purely semantic search over wealth clients and their documents — no keyword/BM25 anywhere. Neo4j is the system of record, Pinecone holds all vectors, Gemini extracts/summarises documents in one call, and chat answers only from search results. Design: [PLAN.md](docs/PLAN.md) · Phases: [implementation-plan.md](docs/implementation-plan.md) (all phases done, live acceptance passed).

## Quick start

```bash
cp .env.example .env   # fill in values, never commit .env
docker compose up --build          # backend :8000, Neo4j Browser :7474
export API_BASE_URL=http://localhost:8000 API_KEY='<your-key>'
cd backend && uv run python scripts/seed.py   # idempotent: John Doe + British Gas bill
```

Seed prints `created` first run, `already seeded` on re-run. Then (Pinecone is eventually consistent — wait a few seconds if a fresh record misses):

```bash
curl -s "$API_BASE_URL/search?q=WealthPlatform" -H "X-API-Key: $API_KEY"
# → John Doe client on top (email-parts enrichment, see below)
curl -s "$API_BASE_URL/search?q=address+proof" -H "X-API-Key: $API_KEY"
# → "Utility Bill - March 2024" document (semantic, not keyword, match)
curl -s -X POST "$API_BASE_URL/chat" -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"question":"What address proof does John Doe have?"}'
# → {"answer":"...British Gas...12 Baker Street...","sources":[...same shape as /search...]}
```

Without Compose: `cd backend && uv run uvicorn app.main:app --reload` (Neo4j still required). Frontend: `cd frontend && npm ci && npm run dev` → http://localhost:3000, key kept only in `sessionStorage`.

## Endpoints

All except `GET /health` require `X-API-Key` (missing/wrong → `401`). Full contract in Swagger `/docs`.

| Endpoint | Does |
|---|---|
| `POST /clients` | Create client; `409` if ACTIVE email exists, resumes if PENDING |
| `POST /clients/{id}/documents` | Ingest document; `200` + `duplicate:true` if duplicate, else `201` |
| `GET /search?q=...` | Semantic search, clients+documents mixed, max 10, `422` on empty `q` |
| `POST /chat` | `{question}` → `{answer, sources}` grounded in search; no match → fixed answer, no LLM call |
| `GET /clients` · `GET /clients/{id}` | List/get clients (includes `vector_status`) |
| `GET /clients/{id}/documents` | Client's documents, newest first |
| `GET /health` | Unauthenticated; `{"status":"ok","neo4j":"ok"}` or `503` (Neo4j only) |

## Pipelines at a glance

```text
Ingest document:  SHA dedup → vector dedup (>0.95) → Gemini extract+summary
                  → validation gate → selective embedding → PENDING → upsert → ACTIVE
Search / chat:    embed query → one Pinecone query (top-20) → hydrate from Neo4j
                  (ACTIVE only) → truncate to 10 → [chat: Gemini answers from these only]
Errors:           422 validation · 404 unknown client · 409 duplicate ACTIVE email
                  401 missing/wrong key · 503 <named service> unavailable
```

Layering: `backend/app/routers` → `services` → `repositories` (Cypher only) / `clients` (Pinecone, Gemini). Frontend calls go only through `frontend/src/lib/api.ts`.

## What is done differently here (and why)

**(a) Purely semantic search + email-parts enrichment.** No BM25/fulltext fallback. So `WealthPlatform` can match `john.doe@wealthplatform.com`, the client embed text appends the email split on non-alphanumerics (`john doe wealthplatform com`) — a keyword index on `email` would defeat the point. Likewise `address proof` finds a `utility_bill` because meaning, not the type label, is searched.

**(b) Vectors live only in Pinecone.** Neo4j nodes carry no `embedding` property and there is no Neo4j vector index. Pinecone (`search-kg`, 1024-dim cosine, `llama-text-embed-v2`) does all similarity (search, chat, dedup); a hit returns only id+score and is hydrated from Neo4j, keeping only `ACTIVE` records — display fields never come from Pinecone metadata.

**(c) Two-stage dedup before any LLM cost.** Per client: SHA-256 of normalised content (exact copy) → vector cosine `> 0.95` (fuzzy copy, provisional content-only embedding, discarded). Either hit returns the existing document, nothing new is created. Order is cheapest-first; Gemini/embedding for persistence run only for genuinely new documents. Same content under a different client is *not* a duplicate.

**(d) One Gemini call, hard validation gate.** Extraction+summary in a single structured-output call. Server re-validates (fixed `type` enum, per-type field allowlist, string-only values, summary limits) via `GeminiExtraction`; on failure exactly one corrective retry with the errors appended. Still invalid → `503`, no embedding computed, nothing persisted — never best-effort.

**(e) Selective embedding.** Final embed text is `title + content + summary` plus only semantic extracted values (e.g. `provider`, `address`, `full_name`, `employer`), framed by an owner segment (`Client: <name>. <email> <email parts>` as header and footer) so name/company queries reach the person's document, not only their client record. Technical values — account/document numbers, dates, periods, amounts — are excluded from both the vector and Pinecone metadata (they stay in Neo4j `extracted_fields_json`); they are already in `content`, so nothing searchable is lost.

**(f) Cross-store consistency without pretending at a transaction.** There is no Pinecone↔Neo4j atomic write, so: Neo4j node `PENDING` → Pinecone upsert under the same UUID (idempotent, retried) → Neo4j `ACTIVE`. A failed step returns `503`, leaves the record `PENDING` — visible on read endpoints (so it is not silently missing) but never in search/chat/dedup. Retrying the same POST resumes it; a background reconciler (startup + every 10 min) re-embeds and completes leftovers without duplicates.

**(g) Strict failure, narrow health.** If Neo4j, Pinecone or Gemini is down, the endpoint that needs it fails `503` naming the service. There is no degraded/offline mode. But `GET /health` checks only Neo4j (`RETURN 1`) — deliberately: it is pinged every 10 min and must not burn Pinecone/Gemini free quota, so their outages surface on real endpoints, not on `/health`.

**(h) Two different keepalive problems, two mechanisms.** Neo4j driver: one driver at startup, `max_connection_lifetime=3000` (below Aura's 60-min idle kill), `liveness_check_timeout=300`, `keep_alive=True`, so dead pooled connections are recycled silently. Separately: a `SystemHeartbeat` *write* at most once/24h stops AuraDB Free pausing after 72h without writes, while an external `/health` ping every 5 min stops Render Free spinning down after 15 min idle. A read ping does not reset Aura's write timer — merging them would fix neither. Primary pinger is cron-job.org (every 5 min); `.github/workflows/keepalive.yml` (`*/10`) is backup only — GitHub's schedule is best-effort (it fired zero times in the 15h after the workflow reached `main`, 2026-12-01/02) and on a private repo each run bills a 1-min minimum (~4,320 min/month at `*/10` vs 2,000 free minutes), so it must never be the only mechanism.

**(i) $0 by construction.** No local embedding model (keeps the backend within Render Free 512 MB), Pinecone Inference free tier (hard cap, no surprise billing), Gemini free tier with model name in `GEMINI_MODEL` env (a retired/overloaded model is an env change, not a code change), AuraDB Free, Vercel Hobby. Deploy files: [render.yaml](render.yaml), [docker-compose.yml](docker-compose.yml); Pinecone index created once via `backend/scripts/create_pinecone_index.py`.

**(j) Golden dataset as the test source of truth.** Tests load expectations from `golden_dataset/` by case id (`gd-search-*`, `gd-dedup-*`, `gd-extract-*`, `gd-edge-*`, `gd-chat-*`) instead of hard-coding values; if behaviour and dataset disagree, the dataset wins. Offline suite fakes Pinecone/Gemini/Neo4j; a separate real-service acceptance test proves the semantic matches mocked embeddings cannot.

## Environment variables

Names only — values in `.env` / Render dashboard, never committed.

| Variable | Used by |
|---|---|
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` | backend (Aura deployed, `bolt://neo4j:7687` in Compose) |
| `PINECONE_API_KEY` | backend (Inference + `search-kg` index) |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | backend (extraction, summary, chat) |
| `API_KEY` | backend, seed, frontend user (`X-API-Key`) |
| `FRONTEND_ORIGIN` | backend (CORS) |
| `BACKEND_URL` | keepalive workflow |
| `API_BASE_URL` | seed script (local or deployed base URL) |
| `NEXT_PUBLIC_API_BASE_URL` | frontend (public backend URL, not a secret) |

## Tests

```bash
cd backend && uv run pytest                    # offline, no keys: 154 passed, 2 skipped
cd frontend && npm test && npm run typecheck   # 23 passed, tsc clean
cd backend && uv run pytest tests/test_acceptance.py -q   # live only, needs real keys + running backend
```

The offline suite is the default; `tests/test_acceptance.py` exists for real services.

## Limitations / trade-offs

- Document text leaves the system to Pinecone (embedding, US) and Google (extraction) — fine for this assignment, would need a privacy/residency review for real wealth data.
- Pinecone reads are eventually consistent: search right after a create may briefly miss the new record.
- Render Free cold start ~1 min after 15 min idle, prevented only while the cron-job.org 5-min pinger (GitHub `*/10` workflow as backup) is active; ~730/750 free instance hours/month used by staying awake.
- If Gemini returns persistent overload errors, switch `GEMINI_MODEL` to another free-tier Flash model — no code change.
- Content is capped at 8000 chars (`422`, never truncated); PDF/OCR parsing is out of scope.
