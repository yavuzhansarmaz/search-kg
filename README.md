# search-kg — Nevis Search API

Semantic search across Nevis Wealth clients and client documents. Clients, documents, and relationships live in Neo4j; vectors live in Pinecone; Google Gemini provides extraction and summaries. See [PLAN.md](PLAN.md) for the design and [implementation-plan.md](implementation-plan.md) for the phase plan.

## Setup (skeleton)

1. Copy `.env.example` to `.env` and fill in the placeholder values.
2. Create the backend environment inside the project: `cd backend && uv venv .venv && uv pip install -e ".[dev]"`.
3. Run the backend: `cd backend && uv run uvicorn app.main:app --reload` (full stack via docker-compose arrives in Phase 9).
4. Run the offline tests: `cd backend && uv run pytest`.

## Layout

- `backend/` — FastAPI backend (Render).
- `frontend/` — Next.js placeholder shell (Phase 8).
- `golden_dataset/` — source of truth for tests; tests reference case IDs such as `gd-search-*`.
- `docs/` — API notes and architecture decisions.
