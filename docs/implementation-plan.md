# Search KG API — Implementation Plan (Phase-by-Phase)

> Source of truth: [PLAN.md](PLAN.md) (294 lines) and [golden_dataset/](../golden_dataset/README.md). If this file and PLAN.md disagree, PLAN.md wins; if behaviour and the golden dataset disagree, the dataset wins unless PLAN.md is updated first ([golden_dataset/README.md](../golden_dataset/README.md)).

## Purpose

This document turns PLAN.md into independently verifiable implementation slices. Each phase delivers one working, testable capability, ships with its tests in the same change (PLAN.md §10), and must pass its acceptance criteria before the next phase starts.

## How to Use This Plan

1. Work phases in order: Phase 0 → Phase 10. Do not start a phase until the previous phase's Definition of Done is met.
2. Within a phase, follow Steps in order; run the listed Tests and check every Acceptance criterion before moving on.
3. Load all expected data from `golden_dataset/` — never hard-code expected values inline in tests. Fields prefixed `_` (`_meta`, `_expected_*`, `_normalized_*`) are test-only and never appear in API requests/responses.
4. Mock Pinecone, Gemini, and Neo4j in unit tests so the suite runs offline with no keys; only the Phase 10 acceptance test uses real Pinecone/Gemini/AuraDB.
5. Enforce PLAN.md §11 in every phase: English only, highly modular single-responsibility modules, no production file over 400 lines (split by responsibility before exceeding it; test files exempt), comments and docstrings at most one line each.
6. Strict failure everywhere (PLAN.md §2): any Neo4j/Pinecone/Gemini failure returns `503` naming the unavailable service (e.g. `{"detail": "embedding service unavailable"}`); no silent partial success, no degraded mode. `GET /health` is the only unauthenticated endpoint and checks only Neo4j.

## Global Technical Decisions (from PLAN.md, binding for all phases)

| Area | Decision |
|---|---|
| Backend | Python + FastAPI; layering router → service → repository/client; routers never run Cypher or call Pinecone/Gemini directly (§10) |
| Graph DB | Neo4j AuraDB Free in production; Neo4j 5 Community via `docker-compose.yml` locally; one driver at startup, `max_connection_lifetime=3000`, `liveness_check_timeout=300`, `keep_alive=True`, one retry on transient session-expired (§2) |
| Vectors | Pinecone only — Neo4j nodes carry no `embedding` property and Neo4j has no vector index (§2, §3). Index `search-kg`, 1024 dim, cosine, model `llama-text-embed-v2` (1024 output dim set explicitly on every embed call) |
| LLM | Google Gemini (free tier), model name from `GEMINI_MODEL` env, one extraction+summary call plus at most one corrective retry (§5.3–§5.4) |
| Auth | `X-API-Key` header matching `API_KEY` env on every endpoint except `GET /health`; missing/wrong key → `401` (§2) |
| Dedup | SHA-256 exact check first, then vector dedup `> 0.95`, per client only; order SHA → vector → Gemini → validation → embedding → persistence (§5, §8) |
| Embedding | Selective: `title + content + summary` plus only semantic extracted values; technical values (ids, numbers, dates, amounts) never embedded (§5.5) |
| Consistency | No cross-store transaction: Neo4j `PENDING` → Pinecone upsert (same UUID, idempotent) → Neo4j `ACTIVE`; `PENDING` is visible on read endpoints but never in search/chat/dedup (§5.6) |
| Validation | Trim all strings; empty-after-trim required string → `422`; email lowercased before storage/uniqueness/embedding; `content` max 8000 chars, rejected never truncated → `422` (§3, §5) |
| Hosting | Render Free backend (`render.yaml`), AuraDB Free, Vercel Hobby frontend (optional), keepalive `GET /health` every 10 min + daily Aura heartbeat write (§5.6, §9) |
| Tests | `golden_dataset/` is the source of truth; fixed UUIDs/`created_at`; mocked externals offline, real-Pinecone acceptance polls up to ~30 s for eventual consistency (§5.6, §9) |

## Progress

- [x] Phase 0 — Project skeleton & config — **DONE** (2026-12-01, commits `5096430`, `4926501`, `f49bc93`; tests: 6 passed)
- [x] Phase 1 — Neo4j schema/repository + health — **DONE** (2026-12-01; implementation agent + independent QA PASS with real Neo4j integration verified; tests: 19 passed, 1 skipped offline; fix cycles: 0; commit `c21be3d`, pushed to `origin/dev`)
- [x] Phase 2 — Auth + Clients endpoint (`PENDING`→`ACTIVE`) — **DONE** (2026-12-01; independent QA PASS; tests: 36 passed, 1 skipped; fix cycles: 0; commit `e2b05c6`, pushed to `origin/dev`)
- [x] Phase 3 — Documents pipeline — **DONE** (2026-12-01; independent QA PASS; tests: 74 passed, 1 skipped; fix cycles: 0; commit `231cb61`, pushed to `origin/dev`; note: `gd-dedup-004` golden input is byte-identical to its own reference doc so it SHA-hits literally — test reaches vector stage via SHA-altering suffix, QA-verified faithful; golden fix optional, not done)
- [x] Phase 4 — Search (`GET /search`) — **DONE** (2026-12-01; independent QA PASS; tests: 97 passed, 1 skipped; fix cycles: 0; commit `70352b7`, pushed to `origin/dev`)
- [x] Phase 5 — Read endpoints — **DONE** (2026-12-01; independent QA FAIL then fix cycle 1 (stale `test_app.py` route set), retest QA PASS; tests: 105 passed, 1 skipped; commit `e38c161`, pushed to `origin/dev`)
- [x] Phase 6 — Chat (`POST /chat`) — **DONE** (2026-12-01; independent QA PASS; tests: 123 passed, 1 skipped; fix cycles: 0; commit `1ff9d2a`, pushed to `origin/dev`)
- [x] Phase 7 — Reconciler + heartbeat + background tasks — **DONE** (2026-12-01; independent QA PASS; tests: 134 passed, 1 skipped; fix cycles: 0; commit `f6e3abb`, pushed to `origin/dev`)
- [x] Phase 8 — Frontend (optional / plus) — **DONE** (2026-12-01; independent QA FAIL (503 stale data) → fix cycle 1 → retest QA PASS; frontend tests: 16 passed, tsc clean, build OK; UI visually unverified (component tests only); commit `cbac997`, pushed to `origin/dev`)
- [ ] Phase 9 — Seed + docker-compose + deploy — **OFFLINE DONE, LIVE BLOCKED** (2026-12-01; independent QA offline PASS: compose smoke `/health` 200, backend 140 passed/1 skipped, frontend 16 passed; live Render/Vercel/Aura/Pinecone/Gemini blocked — no credentials in environment, manual steps in Phase 9 section; not DONE until live deploy verified)
- [ ] Phase 10 — Final test suite + README/Swagger + acceptance — **OFFLINE DONE, LIVE BLOCKED** (2026-12-01; deferred comprehensive API-key/auth tests done here per user instruction; independent QA offline PASS: backend 149 passed/2 skipped, frontend 16 passed; live acceptance skipped without credentials; not DONE until Phase 9 live deploy + acceptance observed)

Done outside phase scope: golden dataset created as test source of truth (`golden_dataset/`, case IDs `gd-*`); plans moved under `docs/`; assignment branding removed from the codebase.

## Phase Overview

| Phase | Title | Depends on | Status |
|---|---|---|---|
| 0 | Project skeleton & config | — | ✅ Done |
| 1 | Neo4j schema/repository + health | 0 | ✅ Done |
| 2 | Auth + Clients endpoint (`PENDING`→`ACTIVE`) | 1 | ✅ Done |
| 3 | Documents pipeline (SHA → vector dedup → Gemini → validation → selective embedding → persistence) | 2 | ✅ Done |
| 4 | Search (`GET /search`) | 3 | ✅ Done |
| 5 | Read endpoints | 2 (documents from 3) | ✅ Done |
| 6 | Chat (`POST /chat`) | 4 | ✅ Done |
| 7 | Reconciler + heartbeat + background tasks | 3 | ✅ Done |
| 8 | Frontend (optional / plus) | 5, 6 | ✅ Done |
| 9 | Seed + docker-compose + deploy (Render/Vercel/keepalive) | 7 (8 for Vercel) | ⚠️ Offline done, live blocked |
| 10 | Final test suite + README/Swagger + acceptance | 9 | ⚠️ Offline done, live blocked |

---

## Phase 0 — Project Skeleton & Config

**Status: ✅ DONE** (2026-12-01) — skeleton, `settings.py`, CORS wiring, golden loader, `.gitignore`, `.env.example`, Dockerfile and placeholder compose/render shells are in place; offline suite green (6 passed, no keys). Commits: `5096430` (first commit), `4926501`, `f49bc93`.

### Purpose
Create the monorepo layout (PLAN.md §10) and configuration plumbing so later phases only add modules, never restructure.

### Scope
- Directory layout for `backend/` and placeholder `frontend/` per §10; `docs/`, `.github/workflows/`, root files.
- Environment-based settings with no keys in code; `.env.example` listing every variable with placeholders.
- FastAPI app wiring (`main.py` only wires routers/lifespan), dependency declarations, and a trivial offline test harness that can load `golden_dataset/`.

### Files
- `backend/app/main.py` — app wiring only (create app, include routers, lifespan hook placeholder).
- `backend/app/settings.py` — env config: `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `PINECONE_API_KEY`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `API_KEY`, `FRONTEND_ORIGIN`.
- `backend/app/routers/__init__.py`, `backend/app/schemas/__init__.py`, `backend/app/services/__init__.py`, `backend/app/repositories/__init__.py`, `backend/app/clients/__init__.py` — package markers.
- `backend/pyproject.toml` — FastAPI, Neo4j driver, Pinecone, Gemini client, pytest deps.
- `backend/Dockerfile` — backend image used by compose and Render.
- `backend/tests/conftest.py` — `GOLDEN` path fixture loading `golden_dataset/*.json` (pattern from golden_dataset README).
- `frontend/package.json` — placeholder Next.js (TypeScript) app shell (built out in Phase 8).
- `.env.example` — every variable above plus `BACKEND_URL`, `API_BASE_URL`, `NEXT_PUBLIC_API_BASE_URL`, placeholders only.
- `docs/` — placeholder for API notes/ADRs.

### Steps
1. Create the §10 directory tree exactly as listed; keep frontend as a minimal shell only.
2. Implement `settings.py` reading all variables from the environment with no defaults containing secrets.
3. Wire `main.py` to build the FastAPI app with CORS restricted to `FRONTEND_ORIGIN` and localhost; register no business routes yet.
4. Add the golden-dataset loader fixture in `conftest.py`.
5. Verify every production file is under 400 lines and English-only (§11).

### Tests
- `backend/tests/test_settings.py`: settings load from env; missing optional values do not crash import.
- Golden loader smoke test: `clients.json` yields 5 clients, `documents.json` yields 8 documents, `manifest.json` version `1.0.0` — asserts dataset is reachable, no case IDs asserted yet.

### Acceptance Criteria (Definition of Done)
- [x] `uvicorn app.main:app` (or project runner) starts and serves FastAPI's default docs page with zero routes beyond framework defaults.
- [x] No secret or real key anywhere in the tree; `.env.example` covers every variable in `settings.py`.
- [x] Offline test command runs green with no API keys set. (Verified 2026-12-01: 6 passed.)

### Dependencies
- None.

### Risk / Note
- Do not add routes, Cypher, or external clients here; scope creep in Phase 0 breaks the phase contract. Render/Vercel deploy files are Phase 9, not here.

---

## Phase 1 — Neo4j Schema/Repository + Health

**Status: ✅ DONE** (2026-12-01) — driver factory/retry, idempotent schema bootstrap, client/document repositories, Pinecone index-check stub, and `GET /health` delivered; independent QA PASS (19 passed, 1 skipped offline; integration test passed against real Neo4j 5 Community); fix-and-retest cycles: 0.

### Purpose
Establish the single Neo4j access layer, idempotent schema bootstrap, and the unauthenticated health check (PLAN.md §2, §3).

### Scope
- One shared Neo4j driver created at startup with the §2 connection settings; repository calls retry a transient session-expired failure once.
- Idempotent bootstrap: unique constraints on `Client.id`, `Document.id`, `Client.email`; plain (non-unique) index on `Document.sha256`; no vector index in Neo4j.
- Startup verification that Pinecone index `search-kg` exists at 1024 dim — log an error and keep serving `/health` on failure; protected endpoints later return `503 {"detail": "vector store unavailable"}` (client stub interface defined here, full client in Phase 2).
- `GET /health`: `RETURN 1` only; never calls Pinecone/Gemini.

### Files
- `backend/app/repositories/schema.py` — `CREATE CONSTRAINT/INDEX IF NOT EXISTS` bootstrap, run from lifespan before serving traffic.
- `backend/app/repositories/client_repo.py` — client Cypher only (create/get by id/get by email/list, `PENDING`/`ACTIVE` status flips).
- `backend/app/repositories/document_repo.py` — document Cypher only (create with `HAS_DOCUMENT`, get by SHA per client, list by client, status flips).
- `backend/app/routers/health.py` — `GET /health` handler.
- `backend/app/main.py` — lifespan: create driver, run bootstrap, verify Pinecone index, close driver on shutdown (edit).
- `backend/app/clients/pinecone_client.py` — interface + index-existence/dimension check only in this phase (embed/upsert/query added in Phase 2).
- `backend/tests/test_health.py`, `backend/tests/test_schema_bootstrap.py` — new tests.

### Steps
1. Build the driver factory with `max_connection_lifetime=3000`, `liveness_check_timeout=300`, `keep_alive=True`.
2. Write idempotent constraint/index statements in `schema.py`; run twice in tests to prove idempotency.
3. Implement repository functions with parameterised Cypher; no Cypher outside `repositories/`.
4. Implement `/health` returning exactly `200 {"status": "ok", "neo4j": "ok"}` or `503 {"status": "unavailable", "neo4j": "unavailable"}` — no other fields.
5. Add startup Pinecone verification that logs but does not crash the app on failure.

### Tests
- Golden dataset: none directly; use `schemas.json` `Client`/`Document` property names as the repository field contract.
- `test_health.py` (fake driver): Neo4j answers → 200 body above; Neo4j raises → 503 body above; assert Pinecone/Gemini mocks never called.
- `test_schema_bootstrap.py` (integration, real local Neo4j): bootstrap creates both unique constraints, the email constraint, and the non-unique `sha256` index; second run is a no-op; assert no Neo4j vector index exists.
- Driver-config test (fake driver/clock): factory receives `max_connection_lifetime=3000` and `liveness_check_timeout=300` (full heartbeat behaviour is Phase 7).

### Acceptance Criteria (Definition of Done)
- App starts against local Docker Neo4j and AuraDB with zero manual schema steps.
- `/health` matches the exact §2 bodies in both states and works with no `X-API-Key`.
- Re-running bootstrap never errors and never creates a unique `sha256` constraint or a vector index.

### Dependencies
- Phase 0.

### Risk / Note
- Making `Document.sha256` unique would break per-client dedup (`gd-dedup-002`); it must stay a plain index. Health must stay cheap — it is pinged every 10 minutes and must not burn Pinecone/Gemini quota.

---

## Phase 2 — Auth + Clients Endpoint (`PENDING`→`ACTIVE`)

**Status: ✅ DONE** (2026-12-01) — `POST /clients` with API-key auth, validation/normalisation, email-parts embedding, and `PENDING`→`ACTIVE` persistence delivered; independent QA PASS (36 passed, 1 skipped); fix cycles: 0; commit `e2b05c6`, pushed to `origin/dev`.

### Purpose
Deliver `POST /clients` end to end with API-key auth, Pinecone embedding, and the cross-store status machine (PLAN.md §2, §4, §5.6).

### Scope
- `X-API-Key` guard on every non-health endpoint; missing/wrong key → `401`. Swagger `ApiKeyAuth` security scheme so the Authorize button works (§9 docs groundwork).
- Client validation/normalisation (§3): trim, empty-after-trim → `422`, email lowercased, `description` default `""`, `social_links` default `[]` with blanks dropped and duplicates removed (order preserved), no URL check.
- Email-parts embedding text, Pinecone Inference embed (1024 dim explicit), and the 3-step persistence: Neo4j `PENDING` → Pinecone upsert → Neo4j `ACTIVE`.
- Duplicate handling: `ACTIVE` email → `409` naming the existing `id` before any embedding; `PENDING` email → resume persistence from stored fields, `201` on success, `503` if it still cannot complete; constraint violation maps to the same check. Never modify an existing client's fields.

### Files
- `backend/app/routers/clients.py` — `POST /clients` (and route registration for Phase 5 reads).
- `backend/app/schemas/client.py` — `ClientCreate` / `Client` models matching `golden_dataset/schemas.json`.
- `backend/app/services/client_service.py` — create/resume logic, embedding-text builder.
- `backend/app/services/indexing_service.py` — shared `PENDING`→`ACTIVE` sequence (client branch now, document/reconciler branches in Phases 3/7).
- `backend/app/clients/pinecone_client.py` — Inference `embed` (explicit 1024) + index `upsert`/`query` behind an interface for mocking (edit).
- `backend/app/main.py` — auth dependency wiring, `ApiKeyAuth` OpenAPI scheme (edit).
- `backend/tests/test_clients.py`, `backend/tests/test_auth.py` — new tests.

### Steps
1. Add the auth dependency; exempt only `GET /health`.
2. Implement schema-layer normalisation exactly as Scope above; backend generates UUID, clients never supply `id`/`created_at`.
3. Build embedding text as `first_name + " " + last_name + " " + email + " " + email_parts + " " + description`, where `email_parts` splits the email on non-alphanumerics (`john.doe@wealthplatform.com` → `john doe wealthplatform com`).
4. Check email existence first: `ACTIVE` → `409`; `PENDING` → resume; otherwise embed, then persist `PENDING` → upsert metadata `{kind: "client", client_id, email}` → `ACTIVE`. No vector in Neo4j; `embedding` never returned.
5. Map any Pinecone/Neo4j failure to `503` naming the service, leaving the node `PENDING`.

### Tests
- `golden_dataset/clients.json` (all 5 clients): create returns `201` with the `Client` shape from `schemas.json`; embedding text equals `_expected_embedding_text`; upsert uses the node UUID with `_expected_pinecone_metadata`; node ends `ACTIVE` with no `embedding` property in Neo4j.
- `golden_dataset/edge_cases.json`: `gd-edge-004` invalid email → `422`; `gd-edge-006` `JOHN.DOE@WEALTHPLATFORM.COM` → `409` with `existing_id` `11111111-1111-4111-8111-111111111111`; `gd-edge-007` whitespace-only `first_name` → `422`.
- `golden_dataset/edge_cases.json`: `gd-edge-010` missing key → `401`, `gd-edge-011` wrong key → `401` on every protected endpoint; `/health` stays open.
- Failure tests (mocked): Pinecone fails at upsert → `503`, node stays `PENDING`, second `POST` with same email resumes to `201` without a second node.

### Acceptance Criteria (Definition of Done)
- All Tests above pass offline with mocked Pinecone.
- Duplicate `ACTIVE` email performs zero embedding calls; duplicate `PENDING` email creates zero new nodes.
- No response from any endpoint contains `embedding`.

### Dependencies
- Phase 1.

### Risk / Note
- Skipping `email_parts` enrichment silently breaks the canonical `WealthPlatform` search (`gd-search-001`); it is not optional decoration. Keep the indexing sequence in `indexing_service.py` — Phases 3 and 7 reuse it.

---

## Phase 3 — Documents Pipeline (SHA → Vector Dedup → Gemini Extraction/Validation → Selective Embedding → Persistence)

**Status: ✅ DONE** (2026-12-01) — strict SHA → vector dedup → Gemini → validation → selective embedding → persistence pipeline delivered; independent QA PASS (74 passed, 1 skipped); fix cycles: 0; commit `231cb61`, pushed to `origin/dev`.

### Purpose
Deliver `POST /clients/{id}/documents` as the strict ordered pipeline of PLAN.md §5 — the core ingestion path.

### Scope
- Client existence checked (`404`) before any dedup/embedding work; validation `422` including `content` > 8000 chars (never truncated).
- §5.1 SHA dedup → §5.2 vector dedup (`> 0.95`, per client, provisional content-only embedding discarded afterwards) → §5.3 one Gemini extraction+summary call (+ at most one corrective retry) → §5.4 two-layer validation gate → §5.5 selective embedding → §5.6 `PENDING` → Pinecone upsert (retry up to 3× with backoff) → `ACTIVE`.
- Fixed `type` enum `utility_bill | identity_doc | address_proof | income_proof | other` with per-type extracted-field sets (§5.3); `extracted_fields_json` stored as a JSON string in Neo4j, returned parsed; `sha256`/`embedding` never returned.

### Files
- `backend/app/routers/documents.py` — `POST /clients/{id}/documents`.
- `backend/app/schemas/document.py` — `DocumentCreate` / `Document` / `GeminiExtraction` models matching `schemas.json`.
- `backend/app/services/document_service.py` — pipeline orchestration in §5 order.
- `backend/app/services/indexing_service.py` — document branch of the persistence sequence (edit).
- `backend/app/clients/gemini_client.py` — structured-output extraction call with response JSON schema; `GEMINI_MODEL` from config.
- `backend/app/clients/pinecone_client.py` — filtered dedup query `filter = {kind: "document", client_id}`, top-K 10 (edit).
- `backend/tests/test_documents.py`, `backend/tests/test_dedup.py`, `backend/tests/test_extraction_validation.py`, `backend/tests/test_selective_embedding.py` — new tests.

### Steps
1. Validate input and client existence; normalise `content` for SHA only (lowercase, strip, collapse whitespace) — stored `content` keeps original case with only outer whitespace trimmed.
2. SHA check per client: `ACTIVE` hit → `200` + existing document with `duplicate: true`; `PENDING` hit → resume persistence, `201` on success (`gd-dedup-005`).
3. Vector dedup: embed `content`, query Pinecone filtered by `client_id`, hydrate from Neo4j keeping only `ACTIVE`; nearest cosine `> 0.95` → `200` + `duplicate: true`.
4. Gemini extraction (one call): `{type, extracted_fields, summary}` with the §5.3 enum/fields; utility bill stays `utility_bill` even when used as address proof.
5. Validate with `GeminiExtraction`: known-type keys ⊆ allowed set, every value a non-empty string ≤ 200 chars (no numbers/booleans/nulls/nesting), `other` keys snake_case ≤ 20 entries, `summary` non-empty after trim ≤ 1000 chars. On failure, one corrective retry with errors appended; still invalid → `503 {"detail": "llm service returned an invalid response"}` with no embedding and no persistence.
6. Selective embedding: base `title + content + summary` plus labelled semantic tail only — `utility_bill`: `provider, address`; `identity_doc`: `full_name`; `address_proof`: `full_name, address, issuer`; `income_proof`: `full_name, employer`; `other`: values whose key contains none of `id, number, date, time, timestamp, expiry, amount`. Same selected values become Pinecone metadata with `{kind: "document", client_id, type}`.
7. Persist per §5.6: UUID up front, Neo4j node + `HAS_DOCUMENT` with `vector_status: "PENDING"` → Pinecone upsert under that UUID → Neo4j `ACTIVE`; return `201` + document with `duplicate: false`.

### Tests
- `golden_dataset/documents.json` (all 8 documents, all 5 types): `sha256` equals SHA-256 of `_normalized_content_for_sha`; final embed text equals `_expected_embedding_text`, contains every `_expected_embedding_includes` value, contains none of `_expected_embedding_excludes`; Pinecone metadata equals `_expected_pinecone_metadata`; response matches `schemas.json` `Document` and never contains `sha256`/`embedding`.
- `golden_dataset/dedup_cases.json`: `gd-dedup-001` exact SHA (case/whitespace variant) → `200, duplicate: true`, no new node; `gd-dedup-002` same content, different client → `201`, new node; `gd-dedup-003` fuzzy `> 0.95` → `200, duplicate: true`; `gd-dedup-004` different bill `<= 0.95` → new document; `gd-dedup-005` `PENDING` SHA hit → resumes, `201`.
- `golden_dataset/extraction_cases.json`: `gd-extract-valid-001`, `gd-extract-valid-002` pass the gate; `gd-extract-invalid-001` (unknown type), `gd-extract-invalid-002` (unexpected key), `gd-extract-invalid-003` (numeric value), `gd-extract-invalid-004` (empty summary), `gd-extract-invalid-005` (non-JSON) → after one retry still invalid → `503`, and embed/persist mocks were never called.
- `golden_dataset/edge_cases.json`: `gd-edge-003` unknown client → `404`; `gd-edge-005` 8001-char content → `422`; `gd-edge-008` whitespace-only title → `422`.
- Failure tests (mocked): Neo4j fails at persistence step 1 → `503`, no Pinecone upsert; Pinecone fails at step 2 or Neo4j at step 3 → `503` naming the service, node stays `PENDING`.

### Acceptance Criteria (Definition of Done)
- Pipeline order is provably SHA → vector → Gemini → validation → embedding → persistence (dedup hits and invalid extractions make zero Gemini/embedding calls respectively).
- Every golden case above passes offline; duplicate responses create no new node and no new Pinecone record.
- A failed create never returns success and never leaves an `ACTIVE` half-written record.

### Dependencies
- Phase 2 (auth, Pinecone client, indexing sequence).

### Risk / Note
- Threshold `0.95` is deliberately high (§5.2 note): lowering it merges different bills (`gd-dedup-004`), raising it misses real copies. The dedup embedding is provisional and discarded — do not reuse it as the final embedding, which must include summary + selected fields.

---

## Phase 4 — Search (`GET /search`)

**Status: ✅ DONE** (2026-12-01) — semantic `GET /search` (one Pinecone query, Neo4j hydration, ACTIVE only) delivered; independent QA PASS (97 passed, 1 skipped); fix cycles: 0; commit `70352b7`, pushed to `origin/dev`.

### Purpose
Deliver purely semantic mixed client+document search (PLAN.md §6) — no keyword/BM25 anywhere.

### Scope
- `GET /search?q=...`: embed `q`, one Pinecone query (top-K 20, no kind filter), hydrate from Neo4j keeping only `ACTIVE`, truncate to 10 in Pinecone score order.
- Single result-item shape: common `{kind, id, score}` plus client fields (`first_name, last_name, email, description, social_links`) or document fields (`client_id, title, type, summary, created_at`); `content`/`embedding` never returned; `duplicate` never appears here.
- Empty/whitespace `q` → `422`; no matches → `200 []`; no `limit` parameter.

### Files
- `backend/app/routers/search.py` — `GET /search`.
- `backend/app/schemas/search.py` — `SearchResult` model matching `schemas.json`.
- `backend/app/services/search_service.py` — embed → query → hydrate → truncate pipeline, shared with chat (Phase 6).
- `backend/tests/test_search.py` — new tests.

### Steps
1. Validate `q` (trimmed non-empty, else `422`) and embed it via Pinecone Inference.
2. Query `search-kg` once with top-K 20 and no kind filter.
3. Hydrate IDs from Neo4j; drop non-`ACTIVE` records and IDs with no Neo4j node (orphan vectors); take display fields only from Neo4j, never Pinecone metadata.
4. Truncate hydrated list to 10 preserving score order; return `200`.

### Tests
- `golden_dataset/search_cases.json` (mocked embeddings keyed to expectations): `gd-search-001` `WealthPlatform` → client `11111111-1111-4111-8111-111111111111` top; `gd-search-002` `address proof` → includes document `aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa`; `gd-search-003` `utility bill`, `gd-search-004` `passport identity document`, `gd-search-005` `salary payslip income`, `gd-search-006` `retirement pension planning`, `gd-search-007` `British Gas energy bill` (selectively embedded provider), `gd-search-008` `Carlos Rivera`, `gd-search-009` `driving licence`, `gd-search-010` `council tax address confirmation` — assert `expected_top`/`expected_ids` ordering, not exact scores.
- `golden_dataset/edge_cases.json`: `gd-edge-001` empty `q` → `422`; `gd-edge-002` whitespace `q` → `422`.
- Hydration tests: a `PENDING` record and an orphan Pinecone ID in the top-20 are dropped and the result still fills from the remaining candidates; empty index → `200 []`.

### Acceptance Criteria (Definition of Done)
- All 10 `gd-search-*` cases pass with mocked embeddings; canonical `gd-search-001`/`gd-search-002` are also marked for real-Pinecone proof in Phase 10.
- Search performs exactly one Pinecone query and zero Gemini calls; no BM25/keyword code path exists.

### Dependencies
- Phase 3 (needs `ACTIVE` documents/clients and the shared hydration rule).

### Risk / Note
- Pinecone reads are eventually consistent (§5.6): a search immediately after a create may briefly miss the new record. Do not "fix" this with retries in the endpoint; the acceptance flow polls instead.

---

## Phase 5 — Read Endpoints

**Status: ✅ DONE** (2026-12-01) — `GET /clients`, `GET /clients/{id}`, `GET /clients/{id}/documents` delivered; independent QA FAIL (stale `test_app.py` route set) → fix cycle 1 → retest QA PASS (105 passed, 1 skipped); pushed to `origin/dev`.

### Purpose
Deliver the read-only extension endpoints that expose stored data (including `PENDING` visibility) for the frontend (PLAN.md §7).

### Scope
- `GET /clients` → all clients sorted by `last_name, first_name`, no pagination; `GET /clients/{id}` → one client or `404`; `GET /clients/{id}/documents` → that client's documents newest first or `404` when the client does not exist.
- Read endpoints expose `vector_status` (so a `PENDING` record reads as not-yet-indexed, not silently missing); they make no embedding or LLM calls.
- Field discipline: client reads return `{id, first_name, last_name, email, description, social_links, vector_status}`; document list returns `{id, client_id, title, type, summary, extracted_fields, created_at, vector_status}` — `content` and `sha256` are not in the list response; `embedding` is never returned anywhere.

### Files
- `backend/app/routers/clients.py` — `GET /clients`, `GET /clients/{id}` (edit).
- `backend/app/routers/documents.py` — `GET /clients/{id}/documents` (edit).
- `backend/app/schemas/client.py`, `backend/app/schemas/document.py` — read-response models exposing `vector_status` (edit).
- `backend/tests/test_read_endpoints.py` — new tests.

### Steps
1. Add the list/get handlers reusing `client_repo`/`document_repo` from Phase 1; keep all Cypher in repositories.
2. Apply sorting (clients by `last_name, first_name`; documents newest first) in the repository query.
3. Return `PENDING` and `ACTIVE` records alike here — unlike search/chat/dedup, reads do not filter by status.

### Tests
- `golden_dataset/clients.json` + `documents.json`: list returns all 5 clients in `last_name, first_name` order; document list for client `11111111-1111-4111-8111-111111111111` returns its 2 documents newest first with parsed `extracted_fields`.
- `golden_dataset/edge_cases.json`: `gd-edge-009` unknown client id → `404`; document list for unknown client → `404`.
- Shape tests: list responses contain `vector_status` and contain no `embedding`; document list contains no `content`/`sha256`.

### Acceptance Criteria (Definition of Done)
- All Tests above pass; a `PENDING` record created by a Phase 3 failure test is visible here with `vector_status: "PENDING"`.
- Read endpoints make zero Pinecone/Gemini calls (asserted via mocks).

### Dependencies
- Phase 2; document list shape depends on Phase 3.

### Risk / Note
- Do not reuse the search hydration filter here: hiding `PENDING` from reads would make reconciliation failures invisible (§7 rationale).

---

## Phase 6 — Chat (`POST /chat`)

**Status: ✅ DONE** (2026-12-01) — `POST /chat` reusing the Phase 4 search pipeline, fixed no-match answer without Gemini call; independent QA PASS (123 passed, 1 skipped); fix cycles: 0; pushed to `origin/dev`.

### Purpose
Answer natural-language questions strictly on top of the Phase 4 search pipeline (PLAN.md §6 chat extension).

### Scope
- `POST /chat {question}` (API-key protected): empty/whitespace → `422`; otherwise embed + identical search pipeline (top-10 merged results).
- No results → `{"answer": "No matching clients or documents found.", "sources": []}` with no Gemini call.
- With results → Gemini answers only from that context (kind, names/titles, emails, summaries, extracted fields, scores); return `{answer, sources}` where `sources` is the §6 result shape. Per-question LLM call is allowed here — the single-call rule (§5.3) applies to ingestion only.
- Strict failure: Pinecone, Neo4j, or Gemini down → `503` naming the service.

### Files
- `backend/app/routers/chat.py` — `POST /chat`.
- `backend/app/schemas/chat.py` — `ChatRequest` / `ChatResponse` matching `schemas.json`.
- `backend/app/services/chat_service.py` — search reuse + context building + Gemini answer call.
- `backend/app/services/search_service.py` — shared top-10 pipeline (edit if extraction needed).
- `backend/app/clients/gemini_client.py` — answer-generation method, separate from extraction (edit).
- `backend/tests/test_chat.py` — new tests.

### Steps
1. Validate `question`; reuse `search_service` unchanged for retrieval.
2. Short-circuit on empty results with the fixed no-match answer; assert Gemini is not called.
3. Build the context from hydrated `ACTIVE` results only and prompt Gemini to answer only from that context.
4. Return the answer plus the untouched search result array as `sources`.

### Tests
- `golden_dataset/chat_cases.json`: `gd-chat-001` "What address proof does John Doe have?" → sources include `aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa`; `gd-chat-002` "Who works for the NHS?" → sources include `cccccccc-cccc-4ccc-8ccc-cccccccccccc`; `gd-chat-003` "What documents does Carlos Rivera have?" → sources include `eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee` and `ffffffff-ffff-4fff-8fff-ffffffffffff`; `gd-chat-004` no results → exact fixed answer, `sources: []`, `gemini_called: false`.
- `golden_dataset/edge_cases.json`: `gd-edge-012` whitespace question → `422`; `gd-edge-010`/`gd-edge-011` auth applies to `/chat`.
- Failure tests (mocked): each of Pinecone/Neo4j/Gemini failing → `503` naming that service.

### Acceptance Criteria (Definition of Done)
- All `gd-chat-*` cases pass with mocked Gemini; the no-match path makes zero Gemini calls.
- Chat never returns a `PENDING` record in `sources` and never invents context beyond search results.

### Dependencies
- Phase 4.

### Risk / Note
- Do not build a second retrieval path for chat; divergence from `GET /search` ordering/filtering would make `sources` inconsistent with search.

---

## Phase 7 — Reconciler + Heartbeat + Background Tasks

**Status: ✅ DONE** (2026-12-01) — startup + 10-minute reconciler for `PENDING` records and 24-hour Aura heartbeat in the same loop; independent QA PASS (134 passed, 1 skipped); fix cycles: 0; pushed to `origin/dev`.

### Purpose
Close the consistency loop: complete leftover `PENDING` records and keep the AuraDB instance alive without user requests (PLAN.md §5.6).

### Scope
- Background task in the app lifespan: run at startup, then every 10 minutes — scan Neo4j for `PENDING` clients/documents, rebuild each embedding text from stored fields, re-embed, upsert under the same UUID, mark `ACTIVE`. Idempotent; safe on multiple instances.
- Aura heartbeat on a separate slower cadence inside the same 10-minute loop: only when the last heartbeat is older than 24 hours, run `MERGE (h:SystemHeartbeat {id: "system"}) SET h.last_seen = datetime()` — at most one write per 24 h, retried on the next 10-minute run if it fails.
- Reuse the Phase 2/3 indexing sequence; no new persistence logic.

### Files
- `backend/app/services/indexing_service.py` — reconciler scan + per-record completion (edit).
- `backend/app/repositories/client_repo.py`, `backend/app/repositories/document_repo.py` — `PENDING` scan queries (edit).
- `backend/app/main.py` — lifespan background task start/cancel (edit).
- `backend/tests/test_reconciler.py`, `backend/tests/test_heartbeat.py` — new tests.

### Steps
1. Add repository scans returning all `PENDING` clients and documents with their stored fields.
2. For each, rebuild the embedding text exactly as Phases 2/3 build it (client email-parts text; document title+content+summary+selected fields), re-embed, upsert under the existing UUID, flip to `ACTIVE`.
3. Schedule: run once at startup, then every 10 minutes; cancel cleanly on shutdown.
4. In the same loop, check heartbeat age and write the singleton `SystemHeartbeat` node only when older than 24 hours.

### Tests
- Reconciler test (mocked, from Phase 3 failure setup): a document left `PENDING` by a Pinecone failure is completed to `ACTIVE` by one reconciler run — no second Neo4j node, Pinecone upsert called again with the same UUID; a second run is a no-op.
- Search-visibility test: the reconciled record is absent from search before reconciliation and present after.
- Heartbeat tests (fake clock): heartbeat written when last write is > 24 h old; not written on intervening 10-minute runs; failed write is retried 10 minutes later, not a day later.
- Golden link: reconciling the `gd-dedup-005` `PENDING` setup yields the same record id, not a duplicate.

### Acceptance Criteria (Definition of Done)
- All Tests above pass with a fake clock — no test sleeps 10 minutes.
- Reconciliation creates zero duplicate nodes and zero duplicate Pinecone records across repeated runs.

### Dependencies
- Phase 3 (document embedding-text builder and indexing sequence); Phase 5 read visibility is used to observe `PENDING` state.

### Risk / Note
- The 10-minute keepalive ping (§9) does not keep Aura alive — reads do not reset the 72-hour auto-pause; only this daily write does. Keep the two cadences separate and do not merge them.

---

## Phase 8 — Frontend (Optional / Plus)

**Status: ✅ DONE** (2026-12-01) — Next.js single-panel demo UI (key gate, clients, documents, search, chat) via `lib/api.ts` only; independent QA FAIL → fix cycle 1 → retest PASS (16 frontend tests, tsc clean, Next build OK); UI visually unverified; pushed to `origin/dev`.

### Purpose
Build the minimal demo UI on Vercel Hobby that exercises every backend endpoint through the typed API client (PLAN.md §2, §10). Skipping this phase does not block backend acceptance.

### Scope
- Next.js (TypeScript) single centered panel, CLI/terminal style, no dashboard chrome; palette pastel green, pastel purple, pastel white only; JetBrainsMono Nerd Font with `ui-monospace` fallback across the whole UI.
- API-key gate first: key kept only in `sessionStorage`, sent as `X-API-Key` on every call via `lib/api.ts`; `401` returns to the gate; the frontend holds no Pinecone/Gemini/Neo4j keys.
- Screens inside the one panel: key gate → client list → client detail with documents → create client form (incl. `409` state) → add document form (incl. `200` duplicate state) → search results (mixed, with scores) → chat (answer with sources listed under it). Any `503` shows a service-down banner naming the failing dependency; no offline/degraded mode.
- Contract-first: `frontend/src/lib/types.ts` mirrors the backend OpenAPI; components never call the API directly — page-level code uses `lib/api.ts`; no ad-hoc `fetch` in components.

### Files
- `frontend/src/app/` — pages/routes only (gate, clients, client detail, search, chat views).
- `frontend/src/components/` — search box, result list, client form, document form, banner.
- `frontend/src/lib/api.ts` — typed backend client sending `X-API-Key`.
- `frontend/src/lib/types.ts` — mirrors `golden_dataset/schemas.json` / OpenAPI contract.
- `frontend/tests/` — frontend tests written with the features.
- `frontend/package.json` — dependencies/scripts (edit).

### Steps
1. Implement the key gate and `api.ts` (base URL from `NEXT_PUBLIC_API_BASE_URL`).
2. Build client list/detail and create-client/add-document forms with their `409`/`200`-duplicate states.
3. Build search and chat views rendering the §6 result shape.
4. Wire the `503` banner to the backend `detail` field; wire `401` back to the gate.

### Tests
- Key-gate test: key stored only in `sessionStorage` (never `localStorage`), sent as `X-API-Key` on every request; `401` response returns the UI to the gate.
- Search-flow test (mocked API): mixed client/document results from `gd-search-001`/`gd-search-002` payloads render with kind and score.
- Error test: mocked `503 {"detail": "embedding service unavailable"}` renders the service-down banner naming the dependency.
- Golden payloads are loaded from `golden_dataset/search_cases.json` and `chat_cases.json` (`gd-chat-001`) as fixtures — no invented response shapes.

### Acceptance Criteria (Definition of Done)
- Every backend endpoint is reachable from the UI through `lib/api.ts` only.
- No service key (Pinecone/Gemini/Neo4j) appears anywhere in `frontend/`.

### Dependencies
- Phase 5 (read endpoints), Phase 6 (chat). Backend phases 0–7 do not depend on this phase.

### Risk / Note
- Optional/plus scope: never let frontend work delay Phase 9 backend deployment. Vercel's root directory must be set to `frontend/` at deploy time.

---

## Phase 9 — Seed + docker-compose + Deploy (Render/Vercel/Keepalive)

**Status: ⚠️ OFFLINE DONE, LIVE BLOCKED** (2026-12-01) — compose, seed/Pinecone scripts, `render.yaml`, and CI/keepalive workflows delivered; independent QA offline PASS (compose smoke `/health` 200 with bootstrap verified, backend 140 passed/1 skipped, frontend 16 passed); fix cycles: 0. Live deploy UNVERIFIED: no Pinecone/Gemini/Aura/Render/Vercel credentials exist in this environment. Manual unblock steps: (1) create Pinecone key + run `create_pinecone_index.py` twice, (2) create AuraDB Free instance, (3) get Gemini key/model, (4) Render service from `render.yaml` with dashboard env vars, (5) seed deployed API + poll searches, (6) external 10-min pinger + `BACKEND_URL` repo variable, (7) Vercel root `frontend/` + `NEXT_PUBLIC_API_BASE_URL`. Never mark DONE until live `/health` + seeded searches are observed.

### Purpose
Make the system reproducible locally and live at $0 on free tiers (PLAN.md §9).

### Scope
- `docker-compose.yml` (repo root): backend on port 8000 + Neo4j 5 Community (ports 7474/7687, credentials from `.env`, named volume); backend waits for Neo4j before schema bootstrap. Frontend is not in compose (`npm run dev` in `frontend/`).
- `backend/scripts/create_pinecone_index.py`: one-time idempotent creation of `search-kg` (1024, cosine); `backend/scripts/seed.py`: creates the two PDF examples through the public API using `API_BASE_URL` + `API_KEY`, safe to re-run (`409`/duplicate counts as already seeded).
- `render.yaml`: Docker runtime rooted at `backend/`, health check `/health`, every env var `sync: false`; AuraDB Free for Neo4j; Vercel Hobby for frontend (Phase 8).
- Keepalive: primary external cron pinger (cron-job.org/UptimeRobot) hitting `GET /health` every 10 minutes; `.github/workflows/keepalive.yml` (`*/10 * * * *`, `workflow_dispatch`, `BACKEND_URL` repo variable, `curl --max-time 180`) as backup only. Separate backend/frontend CI workflows.

### Files
- `docker-compose.yml`, `render.yaml`, `.env.example` (finalise, edit) — repo root.
- `backend/scripts/create_pinecone_index.py`, `backend/scripts/seed.py` — new.
- `.github/workflows/keepalive.yml`, `.github/workflows/backend-ci.yml`, `.github/workflows/frontend-ci.yml` — new.
- `backend/Dockerfile` — confirm compose and Render both build from it (edit if needed).

### Steps
1. Write compose; verify a clean `docker compose up` reaches healthy `/health` with bootstrap applied.
2. Write the idempotent Pinecone index script; run it twice against the free account.
3. Write `seed.py` (John Doe client `john.doe@wealthplatform.com` + his utility bill document) through the public API only.
4. Deploy backend via `render.yaml` to Render Free with env vars set in the dashboard; point the external pinger at the deployed `/health`; add the GitHub keepalive as backup.
5. If Phase 8 was built, deploy frontend to Vercel with root `frontend/` and `NEXT_PUBLIC_API_BASE_URL` set; share the deployment URL publicly and the `API_KEY` with reviewers out of band only.

### Tests
- Seed idempotency: run `seed.py` twice locally — second run reports already-seeded (`409` client / duplicate document), creates no second client or document.
- Compose smoke test: from empty volume, `/health` returns the exact Phase 1 `200` body and `POST /clients` succeeds with the API key.
- Keepalive check: manual `workflow_dispatch` ping succeeds; deployed `/health` answers without an API key.
- Golden link: after seeding, `GET /search?q=WealthPlatform` and `GET /search?q=address+proof` return the seeded records (poll up to ~30 s per §5.6) — full proof is Phase 10.

### Acceptance Criteria (Definition of Done)
- A reviewer can reproduce the whole stack from the README commands plus `.env.example` with only Pinecone/Gemini free-tier keys.
- Deployed backend survives 15+ minutes idle without a cold-start failure on the next request (keepalive active); ~730/750 Render hours budget noted in README (Phase 10).

### Dependencies
- Phase 7 (deployed background tasks keep Aura alive); Phase 8 only for the Vercel step.

### Risk / Note
- GitHub Actions `schedule` alone is unreliable (botcoord lesson in §9) — it is the backup, never the primary pinger. Never commit the reviewer `API_KEY` or any service key; `render.yaml` stays `sync: false`.

---

## Phase 10 — Final Test Suite + README/Swagger + Acceptance

**Status: ⚠️ OFFLINE DONE, LIVE BLOCKED** (2026-12-01) — full offline golden suite, deferred comprehensive API-key/auth matrix, Swagger polish, and README delivered; independent QA offline PASS (backend 149 passed, 2 skipped — acceptance + local-Neo4j integration; frontend 16 passed, tsc clean); fix cycles: 0. Live acceptance (`test_acceptance.py` real Pinecone/Gemini/Aura, ~30 s polling for `gd-search-001`/`gd-search-002`) is skipped without credentials and remains BLOCKED together with the Phase 9 live deploy. Phase 9 offline commit `dae30fd`, pushed to `origin/dev`.

### Purpose
Prove the whole system against the golden dataset, finish the documentation deliverables, and run the real-service acceptance check (PLAN.md §9).

### Scope
- Full offline suite green in CI (`backend-ci.yml`, `frontend-ci.yml` from Phase 9): every golden case from Phases 1–8 runs with mocked externals and no keys.
- Real-Pinecone acceptance (requires keys, not part of the offline suite): seed the two PDF examples and verify the two canonical searches, polling up to ~30 s for Pinecone eventual consistency.
- Swagger: FastAPI auto-docs with the `ApiKeyAuth` scheme working via the Authorize button; README with setup, env vars, example queries/responses, the copy-paste seed/search/chat walkthrough, dedup threshold, free-tier limits, cold-start note, and the "Why Pinecone + Neo4j" rationale (§2). Public deployment URL in README; API key never in README.

### Files
- `README.md` — repo root deliverable (new/finalise).
- `backend/app/main.py` — OpenAPI title/description and `ApiKeyAuth` polish (edit).
- `backend/tests/test_acceptance.py` — real-Pinecone acceptance, marked/skipped without keys (new).
- `docs/` — API notes/ADRs finalised (edit).
- `.github/workflows/backend-ci.yml`, `.github/workflows/frontend-ci.yml` — confirm both run their app's suite (edit if needed).

### Steps
1. Run the full offline suite; fix failures at their owning phase — never weaken a golden expectation to make a test pass (dataset wins, README rule).
2. Write the acceptance test: seed via the public API, poll `GET /search?q=WealthPlatform` and `GET /search?q=address+proof` for up to ~30 s, assert the canonical records.
3. Finish Swagger metadata and verify Authorize accepts `X-API-Key` against the deployed backend.
4. Write the README: setup, every env var, example requests/responses, dedup threshold `0.95`, free-tier limits (5M Pinecone tokens/month, Render 750 h, Aura 72 h pause + heartbeat), cold-start/keepalive note, why-Pinecone-and-Neo4j, and the walkthrough (seed → `WealthPlatform` → `address proof` → one `POST /chat`).
5. Final sweep: every production file ≤ 400 lines, English only, one-line comments/docstrings (§11); no secrets in the repo.

### Tests
- Full golden coverage — `golden_dataset/clients.json` (5 clients), `documents.json` (8 documents, 5 types), `search_cases.json` (`gd-search-001`–`gd-search-010`), `dedup_cases.json` (`gd-dedup-001`–`gd-dedup-005`), `extraction_cases.json` (`gd-extract-valid-001`–`002`, `gd-extract-invalid-001`–`005`), `edge_cases.json` (`gd-edge-001`–`gd-edge-012`), `chat_cases.json` (`gd-chat-001`–`gd-chat-004`), `schemas.json` (all 7 schemas) — every case ID is exercised by exactly the phase that owns it and re-run here.
- Acceptance (real services): `gd-search-001` returns the `john.doe@wealthplatform.com` client and `gd-search-002` returns the utility bill document after seeding; mocked embeddings cannot prove this, so this test is the semantic proof of §4 email-parts enrichment.
- Docs check: Swagger UI Authorize sends `X-API-Key`; README walkthrough commands run verbatim against the deployed URL and produce the documented responses.

### Acceptance Criteria (Definition of Done)
- Offline suite and acceptance both pass; CI is green for backend (and frontend if Phase 8 was built).
- README + Swagger satisfy the assignment deliverables (assignment PDF: source repo, docker-compose, tests, README with setup + example searches, API docs, deployed URL as plus).
- No golden case ID is unexercised; no production file exceeds 400 lines; no key is committed.

### Dependencies
- Phase 9 (and all earlier phases).

### Risk / Note
- If acceptance fails on semantic ranking, the fault is in embedding text (§4/§5.5), not in test expectations — fix the implementation; changing the dataset requires updating PLAN.md first (golden README rule).

---

## Phase Dependency Summary

| Phase | Title | Depends on | Golden files / case IDs |
|---|---|---|---|
| 0 | Project skeleton & config | — | `manifest.json` smoke load |
| 1 | Neo4j schema/repository + health | 0 | `schemas.json` field contract |
| 2 | Auth + Clients endpoint | 1 | `clients.json`; `gd-edge-004`, `gd-edge-006`, `gd-edge-007`, `gd-edge-010`, `gd-edge-011` |
| 3 | Documents pipeline | 2 | `documents.json`; `gd-dedup-001`–`005`; `gd-extract-valid-001`–`002`, `gd-extract-invalid-001`–`005`; `gd-edge-003`, `gd-edge-005`, `gd-edge-008` |
| 4 | Search | 3 | `gd-search-001`–`gd-search-010`; `gd-edge-001`, `gd-edge-002` |
| 5 | Read endpoints | 2, 3 | `clients.json`, `documents.json`; `gd-edge-009` |
| 6 | Chat | 4 | `gd-chat-001`–`gd-chat-004`; `gd-edge-012` |
| 7 | Reconciler + heartbeat + background tasks | 3, 5 | `gd-dedup-005` (reconciler link) |
| 8 | Frontend (optional/plus) | 5, 6 | `gd-search-001`, `gd-search-002`, `gd-chat-001` fixtures |
| 9 | Seed + docker-compose + deploy | 7 (8 for Vercel) | Seed records behind `gd-search-001`, `gd-search-002` |
| 10 | Final test suite + README/Swagger + acceptance | 9 | All golden files, all case IDs; real-Pinecone proof of `gd-search-001`, `gd-search-002` |

Critical path: 0 → 1 → 2 → 3 → 4 → 6 → 7 → 9 → 10. Phase 5 branches off Phase 3 and rejoins at Phase 8; Phase 8 is optional and never blocks the backend path.







