# Golden Dataset — Source of Truth for Tests

Deterministic test data for the Search KG API ([PLAN.md](../docs/PLAN.md)). Every test (unit, integration, acceptance) loads expected data from here instead of hard-coding values inline. If behaviour and this dataset disagree, the dataset wins unless PLAN.md is updated first.

## Rules

- Fixed UUIDs and `created_at` values — never regenerate randomly in tests.
- No secrets, no real personal data. All names, emails, addresses and account numbers are fictional.
- Fields prefixed `_` (`_meta`, `_expected_*`, `_normalized_*`) are test expectations only. They are never API request/response fields.
- Internal fields (`sha256`, `vector_status`, `embedding`) are never returned by any endpoint ([PLAN.md §5](../docs/PLAN.md)).
- Content is English only ([PLAN.md §11](../docs/PLAN.md)).

## Files

| File | Covers | PLAN.md |
|---|---|---|
| [clients.json](clients.json) | 5 clients, `_expected_embedding_text` (email-parts enrichment), Pinecone metadata | §3, §4 |
| [documents.json](documents.json) | 8 documents, all 5 types, `sha256`, selective-embedding includes/excludes | §3, §5.3–§5.6 |
| [search_cases.json](search_cases.json) | 10 semantic queries incl. `WealthPlatform` → John Doe and `address proof` → utility bill | §6 |
| [dedup_cases.json](dedup_cases.json) | Exact SHA, cross-client SHA, fuzzy `>0.95`, below-threshold, `PENDING` resume | §5.1, §5.2, §8 |
| [extraction_cases.json](extraction_cases.json) | 2 valid + 5 invalid Gemini outputs (unknown type, bad key, numeric value, empty summary, non-JSON) | §5.3, §5.4 |
| [edge_cases.json](edge_cases.json) | 422/404/409/401 cases: empty query, bad email, overlong content, case-variant email, missing API key | §3–§7, §9 |
| [chat_cases.json](chat_cases.json) | Chat questions, expected sources, no-match fixed answer without Gemini call | §6 chat |
| [schemas.json](schemas.json) | JSON Schema for `ClientCreate`, `Client`, `DocumentCreate`, `Document`, `SearchResult`, `ChatRequest/Response` | §3–§7 |
| [manifest.json](manifest.json) | Dataset index and counts | — |

## Key invariants encoded here

- `sha256` in documents.json equals `SHA256(lowercase + strip + collapse-whitespace(content))` (§5.1). The dedup exact-match case differs only in case/whitespace and must still hit.
- Identical content under a different client is not a duplicate (§3, §5.1) — see `gd-dedup-002`.
- Selective embedding (§5.5): `_expected_embedding_includes` holds semantic values (e.g. provider, address); `_expected_embedding_excludes` holds technical values (account/document numbers, dates, amounts) that must not appear in the final embed text.
- Email is lowercased before uniqueness: `JOHN.DOE@WEALTHPLATFORM.COM` collides with `john.doe@wealthplatform.com` → `409` (`gd-edge-006`).
- Invalid Gemini output: after one corrective retry still invalid → `503`, and embedding/persistence are never called (`extraction_cases.json`).

## Usage in tests

```python
import json, pathlib
GOLDEN = pathlib.Path(__file__).parents[2] / "golden_dataset"

clients = json.loads((GOLDEN / "clients.json").read_text())["clients"]
docs = json.loads((GOLDEN / "documents.json").read_text())["documents"]
search_cases = json.loads((GOLDEN / "search_cases.json").read_text())["cases"]
```

Mocked Pinecone/Gemini in unit tests are keyed to these expectations. The real-Pinecone acceptance test (§9) seeds clients/documents from here and polls search (§5.6 eventual consistency) for `gd-search-001` and `gd-search-002`.

## Updating

Change PLAN.md first, then update the affected JSON file and bump `version` in that file's `_meta` and in [manifest.json](manifest.json). Recompute `sha256` if any document `content` changes.
