# Search KG API - Implementation Plan

## 1. Overview
A backend that lets Wealth advisors perform purely semantic search across clients and client documents. No keyword/BM25. Client/document data and relationships are stored in a Neo4j Knowledge Graph; vectors and their retrieval metadata are stored in a Pinecone index, and search is embedding-based similarity over that index.

Design goal: the query `address proof` returns a document containing `utility bill`, and the query `WealthPlatform` returns the client with the email `john.doe@wealthplatform.com`.

Assumption: Document `content` arrives as a clean string. PDF parsing / OCR is out of scope for this assignment.

Cost goal: the whole system runs on free tiers, $0. No local embedding model and no paid API.

## 2. Architecture

- **Language:** Python + FastAPI.
- **Graph DB:** Neo4j AuraDB Free. Clients, documents, relationships, summaries, and `extracted_fields_json` live in Neo4j; vectors do not (see "Why Pinecone and Neo4j" below). `docker-compose.yml` (backend + Neo4j Community) is still provided for local development and reproducibility.
- **Neo4j driver (connection handling):** one driver is created at startup (never per request) with `max_connection_lifetime=3000` (50 minutes — deliberately below Aura's hard 60-minute idle-connection timeout, so pooled connections are recycled before Aura closes them), `liveness_check_timeout=300` (a connection idle over 5 minutes is probed before reuse), and `keep_alive=True`. The goal is not to hold a socket open forever but to have the driver silently discard dead connections and open new ones, so connection drops never surface to users; repository calls additionally retry a transient session-expired failure once.
- **Embedding generation + vector store:** Pinecone Inference generates embeddings (standalone `/embed` endpoint), and a Pinecone serverless index stores the vectors together with the metadata needed for filtering and retrieval. Model: `llama-text-embed-v2` (1024 dimensions, 2048-token context; every embed request sets the output dimension to 1024 explicitly, so responses always match the index). Index: `search-kg`, 1024 dimensions, cosine, created once by the idempotent `backend/scripts/create_pinecone_index.py`. Pinecone Starter (free, no credit card) includes 5M embedding tokens/month per model plus the free serverless index allowance; at this scale (~300–500 tokens per document, ~10 tokens per search query) that is orders of magnitude above the expected usage. Starter is a hard cap: requests are rejected when the allowance runs out instead of being billed, so there is no surprise-charge risk.
- **LLM:** Google Gemini (AI Studio free tier, rate-limited), structured output for extraction + summary in one extraction call (plus at most one corrective retry when validation rejects the output, §5.4). The model name is configuration, not code (`GEMINI_MODEL`, set to a current free-tier Flash model at implementation time), so a model rename or retirement is an env change. Pinecone does not generate text, so extraction/summary cannot come from Pinecone.
- **Backend hosting:** Render Free web service. Because no embedding model runs locally, the backend is only FastAPI + Neo4j driver + outbound HTTP calls, which fits comfortably in Render Free's 512 MB RAM / 0.1 CPU. Known limitation: the service spins down after 15 minutes idle and the next request takes ~1 minute to wake it; this is prevented by the keepalive pinging in §9 and documented in the README.
- **Frontend (optional, plus):** a small demo UI on Vercel Hobby (free, non-commercial/personal use — which covers this assignment). The browser talks only to the Render backend (CORS enabled there, restricted to the Vercel domain and localhost via `FRONTEND_ORIGIN`); service API keys (Pinecone, Gemini, Neo4j) stay in backend environment variables and are never exposed to the frontend.
- **API access:** every endpoint except `GET /health` requires an `X-API-Key` header matching the backend's `API_KEY` environment variable; a missing or wrong key returns `401`. This is the credential mentioned in the assignment deliverables: the deployment URL plus the API key are shared with the reviewers out of band (e.g. in the submission email), never committed to the repo or written into the README. `GET /health` stays unauthenticated so the keepalive (§9) can ping it; it exposes only service status.

### Why Pinecone and Neo4j?
Each store does the job it is good at, and vectors live in exactly one place. Pinecone is the vector store: it holds every client/document vector plus the small metadata needed for filtering (`kind`, `client_id`, `type`, and the semantic extracted fields from §5.5) and serves all similarity queries — search, chat, and vector dedup (which can now filter by `client_id` natively). Neo4j is the content and graph store and the single source of truth for the actual data: client/document fields, `summary`, `extracted_fields_json`, the `(Client)-[:HAS_DOCUMENT]->(Document)` relationships, and each record's indexing status. A Pinecone hit returns only an ID and a score; the response fields are hydrated from Neo4j, so a vector whose Neo4j record is missing or not yet `ACTIVE` is never shown. Keeping the vector in Neo4j as well would be pure duplicate storage — the earlier Neo4j vector index existed only because Pinecone was generation-only — so Neo4j nodes carry no `embedding` property and Neo4j has no vector index. If the embedding provider changes, records are re-embedded and the Pinecone index is rebuilt; the Neo4j data does not move.

Trade-off to note: document text leaves the system for embedding (Pinecone, US processing) and for extraction/summary (Google). Acceptable for this assignment; for production WealthTech data this would need a data-residency/privacy review.

Failure behavior (strict, no silent partial success): the system is only considered working when Neo4j, Pinecone, and Gemini are all reachable. If any of them fails (connection error, timeout, quota/rate-limit rejection), the request fails with `503` and a body naming the unavailable service (e.g. `{"detail": "embedding service unavailable"}`). Pinecone and Neo4j cannot be written in one atomic transaction, so consistency is guaranteed by the status machine in §5.6 instead of by pretending the write is atomic: a record whose cross-store write did not finish stays `PENDING`, is invisible to search/chat, and is completed later by a retry or the reconciler — it is never returned as a successful create and never shown half-indexed. Nothing before the persistence step (dedup, Gemini, validation, embedding) writes anything at all. `GET /health` has a narrower meaning: it checks only that the backend is up and Neo4j answers (`RETURN 1`), returning `503` when Neo4j is unreachable; it deliberately does not call Pinecone or Gemini (the keepalive pings it every 10 minutes and must not burn their free quotas). Pinecone/Gemini outages therefore surface as `503` on the endpoints that need them, not on `/health`. The health response body is `200 {"status": "ok", "neo4j": "ok"}` when Neo4j answers and `503 {"status": "unavailable", "neo4j": "unavailable"}` when it does not — no other fields. The startup Pinecone index verification (§3) failing does not crash the app: it logs an error, the app still starts and serves `/health`, and protected endpoints return `503 {"detail": "vector store unavailable"}` until the index exists with the right dimension. The frontend shows this as a "service down" error banner naming the failing dependency; there is no degraded/offline mode, because this is an assignment system whose value is the full pipeline running end to end.

## 3. Data Model (Neo4j)

### Client
```cypher
(:Client {
  id: string UUID,
  first_name: string,
  last_name: string,
  email: string,
  description: string,
  social_links: list<string>,
  vector_status: string      // "PENDING" | "ACTIVE" — cross-store indexing state (§5.6); no vector is stored in Neo4j
})
```

### Document
```cypher
(:Document {
  id: string UUID,
  client_id: string UUID,   // Reference to Client.id, same UUID
  title: string,
  content: string,
  sha256: string,            // For exact dedup, not embedded
  type: string,              // e.g. "utility_bill", "identity"
  extracted_fields_json: string, // LLM extraction output as a JSON string (Neo4j cannot store map properties); parsed back to an object in API responses
  summary: string,           // LLM summary
  vector_status: string,     // "PENDING" | "ACTIVE" — cross-store indexing state (§5.6); the vector itself lives only in Pinecone
  created_at: datetime
})
```

### Relationship
```cypher
(:Client)-[:HAS_DOCUMENT]->(:Document)
```

### Indexes / Constraints
- Unique constraint on `Client.id` and `Document.id`, and on `Client.email` (email is the client's unique identity).
- A plain (non-unique) index on `Document.sha256`, deliberately not a unique constraint: deduplication is per client (§5.1), so identical content under two different clients must be storable as two documents. A global unique constraint would reject the second client's copy at write time. The SHA is stored only as a string, never turned into a vector.
- No vector index in Neo4j: vectors live only in the Pinecone index `search-kg` (1024 dimensions, cosine; §2). The dimension is fixed by the embedding model; changing the model means rebuilding the Pinecone index and re-embedding every `ACTIVE` record from its Neo4j fields — the graph data itself does not change.

Bootstrap: the backend creates all constraints and the SHA index automatically at startup with idempotent `CREATE CONSTRAINT/INDEX IF NOT EXISTS` statements (in `backend/app/repositories/schema.py`, run from the app lifespan before serving traffic). No manual setup step; the same path works against AuraDB Free and the local Docker Neo4j. Separately, startup verifies that the Pinecone index `search-kg` exists with dimension 1024 (it does not create it on every boot; creating it is the one-time idempotent `backend/scripts/create_pinecone_index.py`).

### Validation and Normalization (all endpoints, enforced in the schema layer)
- Every string input is trimmed; a required string that is empty after trimming is a validation failure (`422`).
- `email` is lowercased before storage, the uniqueness check, and embedding, so `John.Doe@WealthPlatform.com` and `john.doe@wealthplatform.com` are the same client. Names are trimmed with their case preserved.
- `description` defaults to an empty string and `social_links` to an empty list when omitted; blank `social_links` entries are dropped and duplicates removed, order preserved. No URL format check on social links at this scope.
- `title` is trimmed. `content` is stored with only its outer whitespace trimmed and its original case preserved; the aggressive normalization in §5.1 (lowercase, collapsed whitespace) applies only to the SHA input, never to the stored text.
- `id` values are UUIDs generated by the backend; `created_at` is set by the backend in UTC and returned as ISO-8601. Clients never supply either field.

## 4. Endpoint 1 — `POST /clients`

**Input:** `{first_name (req), last_name (req), email (req), description, social_links[]}`
**Output:** `201` + Client object: `{id, first_name, last_name, email, description, social_links}`. `embedding` is never returned by any endpoint.
**Errors:** `422` validation; `409` if an `ACTIVE` client with the same email already exists (response names the existing client's `id`; a `PENDING` record with that email is resumed instead, see step 1). There is no client update endpoint in this assignment; a second `POST` with an existing email never modifies the stored client's fields.

Steps:
1. Check whether the email already exists. If an `ACTIVE` client has it, return `409` before any embedding work. If a `PENDING` client has it (an earlier create that failed mid-persistence, §5.6), do not create a second node: resume that record's persistence from its stored fields and return `201` once it becomes `ACTIVE` (`503` if it still cannot complete). The unique constraint on `Client.email` is the backstop: a constraint violation from a concurrent create is also mapped to this same check.
2. Build the embedding text: `first_name + " " + last_name + " " + email + " " + email_parts + " " + description`, where `email_parts` is the email split on non-alphanumeric characters (e.g. `john.doe@wealthplatform.com` → `john doe wealthplatform com`). This keeps the search purely vector-based while giving the embedding model the domain as a readable token, so a `WealthPlatform` query can match the client. (Indexing the `email` property would not fix this: a B-tree/fulltext index only speeds exact or keyword lookup and would turn the search into keyword matching, which this design explicitly avoids.)
3. Embed it via Pinecone Inference.
4. Persist with the cross-store sequence in §5.6 (Neo4j node `PENDING` → Pinecone upsert with metadata `{kind: "client", client_id, email}` → Neo4j marks `ACTIVE`). No vector is written to Neo4j.

Note: There is no LLM extraction in this endpoint, only text → embedding.

## 5. Endpoint 2 — `POST /clients/{id}/documents`

**Input:** `{title (req), content (req)}`
**Output:** `201` + Document object for a new document; `200` + the existing Document object with `duplicate: true` for a duplicate. Document object: `{id, client_id, title, content, type, extracted_fields, summary, created_at, duplicate}` (`duplicate: false` on a fresh create). `sha256` and `embedding` are never returned by any endpoint; `extracted_fields` is returned as a parsed object (§3, §5.6).
**Errors:** `422` for validation failures (missing/empty fields, invalid email format, `content` longer than 8000 characters — FastAPI/Pydantic standard, applies to all endpoints); `404` if the client does not exist (checked before any dedup or embedding work). Overlong content is rejected, never silently truncated, so dedup, summary, and embedding always operate on the full text. (8000 characters stays safely under the embedding model's 2048-token limit for the final combined embed text. Longer documents are out of scope for this assignment.)

Steps (in order):

Pipeline order: **Dedup (§5.1–5.2) → Gemini extraction (§5.3) → Validation (§5.4) → Embedding (§5.5) → Pinecone + Neo4j persistence (§5.6).**

### 5.1 SHA check (exact duplicate)
1. Normalize `content`: `lowercase, strip, collapse multiple whitespace into one`.
2. Compute SHA-256.
3. Run `MATCH (d:Document {client_id: $client_id, sha256: $sha}) RETURN d`.
4. If found and `ACTIVE` → duplicate, do not create a new node, return the existing document with `200` and `duplicate: true`. If found and `PENDING` → not a duplicate answer: resume that record's persistence (§5.6) and return `201` once it completes (`503` if it still cannot).

### 5.2 Vector dedup (fuzzy duplicate)
This stage still runs before Gemini (it is part of "Dedup" in the target order), using a provisional content-only embedding that is discarded afterwards.
1. Embed `content` via Pinecone Inference.
2. Query the Pinecone index with a metadata filter, `filter = {kind: "document", client_id: $client_id}`, top-K 10, then hydrate the candidates from Neo4j and keep only `ACTIVE` ones (a vector upserted seconds ago whose status flip has not landed yet must not trigger a false duplicate). This filtered query replaces the earlier Neo4j global top-100 + post-filter approach, which existed only because the Neo4j vector procedure had no per-client filter.
3. Take the cosine similarity of the nearest remaining document.
4. If `similarity > 0.95` → duplicate, do not create a new node, return the existing document (hydrated from Neo4j) with `200` and `duplicate: true`.
5. If `<= 0.95` (or the client has no documents yet) → new document, continue.

Threshold note: 0.95 is a high threshold; a low threshold would discard different bills, a high threshold would miss the same document. The threshold will be tuned with tests.

### 5.3 LLM extraction + summary (one call, one possible corrective retry)
If not a duplicate, make **one** Gemini extraction call (structured output):
```json
{
  "type": "utility_bill",
  "extracted_fields": { },
  "summary": "..."
}
```
- `type`: one of a fixed enum — the Gemini schema constrains it, the model cannot invent new values: `utility_bill`, `identity_doc`, `address_proof`, `income_proof`, `other`. (A utility bill is classified `utility_bill` even when it serves as address proof; the semantic search, not the type label, is what makes `address proof` find it.)
- `extracted_fields`: the fields defined for the chosen `type`; every field is an optional string, omitted when absent from the document:
  - `utility_bill`: `provider, account_number, billing_period, amount, address`
  - `identity_doc`: `full_name, document_number, date_of_birth, expiry_date`
  - `address_proof`: `full_name, address, issuer, issue_date`
  - `income_proof`: `full_name, employer, income_amount, period`
  - `other`: free-form key/value pairs the model considers relevant
- `summary`: a short summary in English (everything in the system is English, §11).

There is no second LLM call for extraction (cost + latency). If validation (next step) rejects the output, exactly one corrective retry of this same call is allowed, with the validation errors appended to the prompt.

### 5.4 Validation of the LLM output (mandatory gate)
Nothing proceeds on an unvalidated LLM response. Validation is two-layered:
1. **API-level:** Gemini is called with a response JSON schema for the object above, so malformed JSON is prevented at the source as far as the API allows.
2. **Server-level:** the response is parsed into a dedicated Pydantic model (`GeminiExtraction`) and validated before any embedding or persistence happens:
   - `type` must be exactly one of the five enum values in §5.3;
   - `summary` must be a string, non-empty after trimming, at most 1000 characters;
   - `extracted_fields` must be a flat object; for the four known types its keys must be a subset of that type's fields in §5.3 (no unexpected keys), and every value must be a non-empty string of at most 200 characters — no numbers, booleans, nulls, or nested objects. For `other`, keys must be snake_case and at most 20 entries.
   - Any violation (missing/invalid/unexpected values, unparseable JSON) fails validation. After the one corrective retry in §5.3, a still-invalid output aborts the request with `503` (`{"detail": "llm service returned an invalid response"}`) — no embedding is computed and nothing is persisted. The pipeline never continues on a best-effort or partially repaired extraction.

### 5.5 Embedding (selective extracted fields)
Order matters: extraction and validation always run before this final embedding. The base embedding content is `title + content + summary`. Extracted fields are **not** all appended automatically; only the semantically meaningful values below are added, as a short labeled tail (e.g. `Provider: X. Address: Y.`), because they name the entities a searcher would use. Technical metadata is never embedded — identifiers, account/document numbers, dates, periods, and amounts stay out (they also already occur inside `content`, so no searchable information is lost):
- `utility_bill`: `provider`, `address` (not `account_number`, `billing_period`, `amount`)
- `identity_doc`: `full_name` (not `document_number`, `date_of_birth`, `expiry_date`)
- `address_proof`: `full_name`, `address`, `issuer` (not `issue_date`)
- `income_proof`: `full_name`, `employer` (not `income_amount`, `period`)
- `other`: string values whose key is not technical (keys containing `id`, `number`, `date`, `time`, `timestamp`, `expiry`, or `amount` are excluded)

The same selected values are what Pinecone stores as record metadata next to the vector (§5.6), together with `kind`, `client_id`, and `type`; technical fields remain only in Neo4j's `extracted_fields_json`.

The embedding text is framed by an owner segment — `Client: <first> <last>. <email> <email parts>` (same email-parts split as §4) as header and footer — linking the document vector to its owner, so name/company queries (`John Doe Nevis Wealth address proof`) reach the person's document and not only their client record. When the embedding text changes, existing vectors are rebuilt once with the idempotent `backend/scripts/reembed_documents.py` backfill (same UUIDs, no duplicates).
Embed via Pinecone Inference. Note this is a second embedding call per document (the dedup embedding in 5.2 covers `content` only); the 5M-token free allowance absorbs this easily.

### 5.6 Persistence (Pinecone + Neo4j, no atomic transaction)
There is no distributed transaction across Pinecone and Neo4j, so the write uses a fixed order plus a status field; every step is idempotent and retryable:
1. Generate the document UUID up front. In one Neo4j transaction, create the Document node with all fields — `title, content, sha256` (a string, never embedded), `type, summary`, `extracted_fields_json` (the validated Gemini object serialized as a JSON string), `vector_status: "PENDING"`, `created_at` — and the `(Client)-[:HAS_DOCUMENT]->(Document)` relationship. If this fails, nothing exists anywhere: no Pinecone write has happened.
2. Upsert the vector into Pinecone with record ID = the document UUID (an upsert of the same ID simply overwrites, so retries are safe) and metadata `{kind: "document", client_id, type, ...selected extracted values}`. Transient failures are retried up to 3 times with backoff.
3. In Neo4j, set `vector_status: "ACTIVE"`. Only now may the record appear in search/chat. Note Pinecone reads are eventually consistent: an accepted upsert can take a few seconds to become queryable, so a search issued immediately after a create may briefly miss the new record even though it is `ACTIVE`; this is expected and self-heals, and the seed/acceptance flow (§9) polls for it instead of asserting on the first query.

Failure and recovery:
- If step 2 or 3 cannot complete, the request returns `503` naming the failing service, and the record stays `PENDING`. A `PENDING` record is returned by the read endpoints (§7, it exists in Neo4j) but never by search/chat/dedup, which hydrate from Neo4j and keep only `ACTIVE` records — so a half-written record is never visible as indexed.
- Retrying the same document `POST` (same client + same SHA) resumes a `PENDING` record instead of creating a second node: it re-runs steps 2–3 from the stored fields and returns `201` on success. An `ACTIVE` record with that SHA still returns `200` + `duplicate: true` (§5.1).
- A reconciler completes leftovers without any user request: at startup and then every 10 minutes (a background task in the backend lifespan; the keepalive keeps the free instance awake), it scans Neo4j for `PENDING` clients/documents, rebuilds each embedding text from the stored fields, re-embeds, upserts under the same ID, and marks `ACTIVE`. Because record IDs are the node UUIDs and upserts overwrite, reconciliation can run any number of times without duplicating data.
- The same background task also maintains the Aura liveness heartbeat, on a deliberately separate, much slower cadence than the 10-minute checks: AuraDB Free auto-pauses after 72 hours without *write* activity (and deletes the instance after 30 days paused), and a read-only `RETURN 1` ping does not reliably reset that timer. So, at most once every 24 hours (only when the last heartbeat is older than that, checked on the regular 10-minute runs so a failed write is retried 10 minutes later rather than a day later), the task runs `MERGE (h:SystemHeartbeat {id: "system"}) SET h.last_seen = datetime()`. One singleton node, one write a day, with a 48-hour safety margin under the 72-hour pause.
- The reverse inconsistency (a Pinecone vector whose Neo4j node is gone) cannot arise from creates, since Neo4j is written first and there are no delete endpoints; if it ever occurred, hydration would drop the orphan hit.
The same three-step sequence persists clients (§4, step 4): Neo4j `PENDING` → Pinecone upsert (metadata `{kind: "client", client_id, email}`) → Neo4j `ACTIVE`.

## 6. Endpoint 3 — `GET /search?q=...`

**Input:** `q (req)`
**Output:** `200` + ranked array (clients and documents mixed), at most 10 results in total. No `limit` parameter. No matches → `200` with an empty array. Empty/whitespace `q` → `422`.

Result schema (one item shape, fields by `kind`):
- Common: `{kind: "client"|"document", id, score}` where `score` is the ranking score: the cosine similarity, except a document whose owner client is among the same matches is multiplied by `1 + 0.5 * owner_cosine` (graph rerank over `(Client)-[:HAS_DOCUMENT]->(Document)` — pure cosine ranks a short client record above its owner's long document on identity-heavy queries like `John Doe address proof Nevis Wealth`; the multiplier is bounded by the document's own cosine, so a pure identity query like `Nevis Wealth` still returns the client first).
- Client item: `first_name, last_name, email, description, social_links`.
- Document item: `client_id, title, type, summary, created_at` (`content` and `embedding` are never returned in search results).

Steps:
1. Embed `q` via Pinecone Inference.
2. Query the Pinecone index `search-kg` once, top-K 20, no kind filter — client and document vectors share one index and one embedding space, so a single ranked list is natural. (The metadata on each record still carries `kind` for display and for filtered queries like dedup.)
3. Hydrate the returned IDs from Neo4j, keeping only `ACTIVE` records (§5.6) and dropping any ID with no Neo4j record; take display fields from Neo4j, never from Pinecone metadata.
4. Apply the owner-match multiplier above, sort by ranking score, and truncate to 10 (the extra candidates from step 2 absorb any dropped non-`ACTIVE` hits), in the schema above. The `duplicate` field (§5) is a response-only field on document creation, never stored in Neo4j.

Keyword / BM25 is not used. Client search (the `WealthPlatform` example) is also handled by the same vector search.

### Chat over the search results (extension)
`POST /chat` with `{question}` (API-key protected like every non-health endpoint) answers questions in natural language on top of the same semantic search:
1. Empty/whitespace `question` → `422`. Embed the question via Pinecone Inference and run the identical search pipeline as `GET /search` (top-10 merged results).
2. If there are no results, return `{answer: "No matching clients or documents found.", sources: []}` without an LLM call.
3. Otherwise pass the results (kind, names/titles, emails, summaries, extracted fields, scores) as context to Gemini with an instruction to answer only from that context, and return `{answer, sources}` where `sources` is the same result array shape as §6.
Failures follow the strict behavior in §2: Pinecone, Neo4j, or Gemini down → `503` naming the service. This is a per-question LLM call; the single-call rule in §5.3 applies to document ingestion only.

## 7. Endpoint 4 — Read Endpoints (Extension for the Frontend)

Beyond the assignment spec (noted as an extension in the README); read-only, no embedding or LLM calls.

- `GET /clients` → `200` + array of all clients (`id, first_name, last_name, email, description, social_links, vector_status`), sorted by `last_name, first_name`. No pagination at this scale. (`vector_status` is exposed here and in the document list so a `PENDING` record awaiting reconciliation, §5.6, is visible as not-yet-indexed instead of silently unsearchable.)
- `GET /clients/{id}` → `200` + one client in the same shape; `404` if not found.
- `GET /clients/{id}/documents` → `200` + array of that client's documents (`id, client_id, title, type, summary, extracted_fields, created_at, vector_status`), newest first; `404` if the client is not found. `content` and `sha256` are not returned in this list.

## 8. Why SHA + Vector Together?

- SHA: cheap, fast, catches an exact copy. Requires no vector.
- Vector: catches copies with whitespace/formatting/wording differences. Expensive but necessary.
- Flow: first SHA → then vector → then LLM. Checks ordered from cheapest to most expensive.

## 9. Deliverables & Operations

- **Code:** FastAPI + Neo4j driver + Pinecone Inference client + Gemini client. Configuration via environment variables (`NEO4J_URI/USERNAME/PASSWORD`, `PINECONE_API_KEY`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `API_KEY`, `FRONTEND_ORIGIN`); no keys in code, and the frontend holds no service keys (only the reviewer-facing `API_KEY` the user types into the key gate).
- **Local development:** `docker-compose.yml` at the repo root brings up the backend (port 8000) and Neo4j Community (pinned Neo4j 5 Community image, ports 7474/7687, credentials from `.env`, data in a named volume; the backend waits for Neo4j to answer before its schema bootstrap in §3). The frontend is not in compose; it runs with `npm run dev` in `frontend/`. Pinecone and Gemini are external APIs, so local runs still need free-tier keys for those two; the embedding/LLM clients are behind interfaces so tests can mock them without any key. `.env.example` at the repo root lists every variable with placeholder values.
- **Deploy ($0):**
  - Neo4j: AuraDB Free instance.
  - Backend: Render Free web service, defined by `render.yaml` at the repo root (Docker runtime rooted at `backend/`, health check path `/health`, every env var listed with `sync: false` so values are set in the Render dashboard, never in the file). Documented limitation: ~1 minute cold start after 15 minutes idle — mitigated by the keepalive below.
  - Keepalive (anti cold-start, ported from the botcoord project): an unauthenticated `GET /health` endpoint that runs a lightweight Neo4j check (`RETURN 1`), so each ping also counts as AuraDB activity. An external scheduler pings `GET /health` every 10 minutes — a ~5-minute margin under Render's 15-minute spin-down. This 10-minute cadence exists only for Render; keeping Aura itself alive is the separate daily heartbeat write in §5.6, not this ping. There is no Supabase/pg_cron in this stack (that was botcoord's primary), so the primary scheduler is a free external cron pinger (e.g. cron-job.org or UptimeRobot); `.github/workflows/keepalive.yml` (same `*/10 * * * *` cron, `workflow_dispatch` manual ping, `BACKEND_URL` repo variable, `curl --max-time 180` on `/health`) is kept only as a backup, because botcoord showed GitHub Actions `schedule` to be best-effort/unreliable on its own. Budget note: keeping the service awake 24/7 consumes ~730 of Render Free's 750 instance hours/month, which fits for the assignment/demo period but leaves little headroom for a second free service in the same workspace.
  - Frontend (plus): Vercel Hobby with the project root directory set to `frontend/`; its only public configuration is `NEXT_PUBLIC_API_BASE_URL` (the Render backend URL — public by design, not a secret).
  - Public URL goes in the README; the API key is shared with the reviewers out of band (§2), never in the README (the deploy plus from the assignment).
  - Demo seed: `backend/scripts/seed.py` creates the two PDF examples through the public API — the `john.doe@wealthplatform.com` client and a `utility bill` document for him — using `API_BASE_URL` + `API_KEY` from the environment, against either the local stack or the deployed backend. It is safe to re-run: a `409` (client exists) or a duplicate document response counts as already seeded. The README gives the copy-paste walkthrough: run the seed (or the equivalent curl calls), then `GET /search?q=WealthPlatform`, `GET /search?q=address+proof`, and one `POST /chat` example, with the expected responses.
- **Tests:**
  - Create client (mocked Pinecone client): Neo4j node created, vector upserted into Pinecone under the node ID with `kind: "client"` metadata, node ends `ACTIVE`; no `embedding` property exists in Neo4j. Duplicate `ACTIVE` email → `409`, no second node; duplicate `PENDING` email → resumes to `201`.
  - Duplicate SHA test, duplicate vector test (>0.95). Identical content under two different clients creates two documents (per-client dedup scope).
  - Search test: `address proof` → `utility bill` doc, `WealthPlatform` → client.
  - Read endpoint tests (§7): list clients, get one client (200/404), list a client's documents (200/404, no `embedding`/`content` in the list response).
  - Edge cases: empty query (422), whitespace-only title/content (422), adding a document to a non-existent client (404), invalid email (422), overlong content (422), same email in different case (409), duplicate document (200 + `duplicate: true`, no new node).
  - Validation tests (mocked Gemini): unknown `type`, unexpected extracted key, numeric extracted value, empty summary, unparseable output → after one corrective retry still invalid → `503`, and the Pinecone embed/persist and Neo4j write mocks were never called.
  - Embedding content test: the final embed text contains `title`, `content`, `summary`, and a selected value (e.g. `provider`) and does not contain technical values (e.g. `account_number`, `amount`, a date).
  - Failure tests: Neo4j failing at persistence step 1 → `503` and no Pinecone upsert; Pinecone failing at step 2 (or Neo4j at step 3) → `503` naming the service, the node stays `PENDING`, and search/chat do not return it; the reconciler later completes the same record to `ACTIVE` without creating a second node or a second Pinecone record (upsert called again with the same ID).
  - Auth tests: missing/wrong `X-API-Key` → `401` on every protected endpoint; `GET /health` stays open without a key.
  - Bootstrap/health (integration, against a real Neo4j): startup creates the constraints and the SHA index; `GET /health` returns `200` when Neo4j is reachable and `503` when it is not. (There is no Neo4j vector index to wait for; startup only verifies the Pinecone index exists.)
  - Connection/heartbeat tests (fake driver/clock): the driver is built with `max_connection_lifetime=3000` and `liveness_check_timeout=300`; the background task writes the `SystemHeartbeat` node when the last heartbeat is over 24 hours old and does not write it on the intervening 10-minute runs.
  - Frontend tests: key gate stores the key only in `sessionStorage` and sends it as `X-API-Key`; a `401` returns to the gate; the search flow renders mixed client/document results; a `503` shows the service-down banner.
  - Chat tests (mocked): a question returns an answer plus its source results; an empty question → `422`; no matches → the fixed no-match answer with empty `sources` and no Gemini call.
  - External services (Pinecone, Gemini, Neo4j) are mocked/faked in unit tests so the suite runs offline with no keys; a small number of integration tests may run against AuraDB Free.
  - Acceptance (integration, real Pinecone, requires keys, not part of the offline unit suite): seed the two PDF examples and verify `WealthPlatform` returns the `john.doe@wealthplatform.com` client and `address proof` returns the `utility bill` document. Because Pinecone reads are eventually consistent (§5.6), the check polls the searches for up to ~30 seconds before failing. Mocked embeddings cannot prove semantic matching, so this check is what validates §4's email-parts enrichment.
  - **Test strategy — golden dataset:** `golden_dataset/` is the source of truth for all tests. Tests load expected data from `golden_dataset/*.json` (never hard-coded inline) and are named and asserted by case ID: `gd-search-*` (search), `gd-dedup-*` (deduplication), `gd-extract-*` (Gemini extraction/validation), `gd-edge-*` (edge/auth/validation), and `gd-chat-*` (chat). Fields prefixed `_` are test-only expectations. If behaviour and the dataset disagree, the dataset wins unless this plan is updated first; see `golden_dataset/README.md` and the per-phase case mapping in `implementation-plan.md`.
- **Documentation:** Swagger (FastAPI auto-docs, with an `ApiKeyAuth` security scheme for the `X-API-Key` header so the Swagger UI Authorize button works) + README (setup, environment variables, example queries/responses, dedup threshold, free-tier limits and cold-start note, and the "why Pinecone + Neo4j" rationale from §2).

## 10. Repository Layout (Monorepo: Separate Frontend and Backend)

One repository, two independently built and deployed applications. Frontend and backend share no source code; they communicate only over the documented HTTP API (OpenAPI contract).

```text
search-kg/
  backend/                  # FastAPI, deployed to Render
    app/
      main.py               # App wiring only
      settings.py           # Environment-based configuration
      routers/              # HTTP layer only: clients.py, documents.py, search.py, chat.py, health.py
      schemas/              # Request/response models per resource
      services/             # Business logic: client_service.py, document_service.py, search_service.py, chat_service.py, indexing_service.py (PENDING→ACTIVE + reconciler)
      repositories/         # Neo4j access only (Cypher lives here): client_repo.py, document_repo.py
      clients/              # External APIs: pinecone_client.py (Inference embed + index upsert/query), gemini_client.py
    tests/                  # Backend tests, written together with every feature
    scripts/                # seed.py (demo data through the public API), create_pinecone_index.py (one-time, idempotent)
    pyproject.toml
    Dockerfile
  frontend/                 # Next.js (TypeScript), deployed to Vercel
    src/
      app/                  # Pages/routes only
      components/           # Reusable UI pieces (search box, result list, client form, ...)
      lib/                  # api.ts (typed backend client), types.ts (mirrors the OpenAPI contract)
    tests/                  # Frontend tests, written together with every feature
    package.json
  docs/                     # API notes and architecture decisions
  .github/workflows/        # keepalive.yml, backend-ci.yml, frontend-ci.yml (separate pipelines)
  docker-compose.yml        # Local only: backend + Neo4j Community (frontend runs with npm run dev)
  render.yaml               # Render blueprint for the backend (env values stay in the dashboard)
  .env.example              # Every environment variable, placeholder values only
  README.md
```

Separation and scalability rules:

- **Independent lifecycle:** `backend/` and `frontend/` have their own dependencies, build, tests, CI workflow, and deploy target (Render watches `backend/`, Vercel's root directory is `frontend/`). Either side can be deployed or rolled back without touching the other.
- **Contract-first:** the backend OpenAPI/Swagger output is the single contract; frontend types in `frontend/src/lib/types.ts` mirror it and all backend calls go through `frontend/src/lib/api.ts` — no ad-hoc `fetch` calls inside components.
- **Layering (backend):** routers never run Cypher or call Pinecone/Gemini directly; flow is router → service → repository/client. A new resource (e.g. a new document type) adds a schema + service function, not edits across the codebase.
- **Layering (frontend):** pages compose components; components never call the API directly, they receive data from page-level code using `lib/api.ts`.
- **Frontend UI:** a minimal, CLI/terminal-style interface centered on the screen (one centered panel, no dashboard chrome). The first screen is an API-key gate: it asks for the key, keeps it only in `sessionStorage`, sends it as `X-API-Key` on every call through `lib/api.ts`, and returns to the gate with an error on `401`. Palette: pastel green, pastel purple, and pastel white only. Font: a monospace Nerd Font (JetBrainsMono Nerd Font, with `ui-monospace` fallback) across the whole UI.
- **Frontend screens** (views inside the single centered panel): API-key gate → client list (`GET /clients`) → client detail with its documents (`GET /clients/{id}`, `GET /clients/{id}/documents`) → create client form (`POST /clients`, including the `409` duplicate-email state) → add document form (`POST /clients/{id}/documents`, including the `200` duplicate state) → search results (`GET /search`, mixed client/document results with scores) → chat (`POST /chat`, natural-language answer with its source results listed under it). A `503` from any call shows the service-down banner from §2.
- **Scaling path:** the backend is stateless (all state in Neo4j Aura + the Pinecone index), so Render instances can be added without code changes; expensive steps (embedding, LLM) are behind client interfaces that can be swapped or batched later, and search/read paths can be cached independently of ingestion. Even the §5.6 reconciler is safe to run on several instances, because it only re-upserts records under their existing IDs and flips `PENDING` → `ACTIVE`.
- The 400-line rule from §11 applies to every production file in both applications; test files, uploads, generated clients, and lockfiles are exempt.
- **Tests live with each app and are written continuously:** every feature ships with its tests in the same change — backend features under `backend/tests/`, frontend features under `frontend/tests/` — and each app's CI workflow runs its own suite. A feature without tests is not done.

## 11. Coding Standards

- **Highly modular:** every module has a single responsibility (routers, services, external clients, repositories, schemas, settings are separate modules). No production file may exceed 400 lines; if a file would grow past 400 lines, it is split by responsibility before that happens. Test files are exempt from the 400-line limit.
- **English only:** all code, identifiers, comments, docstrings, and documentation are written in English.
- **Comments:** at most one line each.
- **Function descriptions:** docstrings are at most one line each.

