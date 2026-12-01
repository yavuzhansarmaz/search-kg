# search-kg — Nevis Search API

Semantic search across Nevis Wealth clients and client documents. Clients, documents, and relationships live in Neo4j; vectors live in Pinecone; Google Gemini provides extraction and summaries. See [PLAN.md](docs/PLAN.md) for the design and [implementation-plan.md](docs/implementation-plan.md) for the phase plan.

## Setup (skeleton)

1. Copy `.env.example` to `.env` and fill in the placeholder values.
2. Create the backend environment inside the project: `cd backend && uv venv .venv && uv pip install -e ".[dev]"`.
3. Run the backend: `cd backend && uv run uvicorn app.main:app --reload` (full stack via docker-compose arrives in Phase 9).
4. Run the offline tests: `cd backend && uv run pytest`.

## Layout

Naming follows the two independently deployed apps, not a single-app tree: `backend/` and `frontend/` each own their dependencies, tests, and deploy target, so a top-level `src/` would wrongly merge them. `src/` belongs inside an app (already `frontend/src/`; the backend equivalent is the Python package `backend/app/`). The frontend is a browser app on Vercel with a terminal-style visual design, not a terminal UI (TUI), so it is not named `tui/`.

- `backend/` — FastAPI backend (Render, `rootDir: backend`).
- `frontend/` — Next.js browser frontend (Vercel, root directory `frontend/`), source under `frontend/src/`.
- `golden_dataset/` — source of truth for tests; tests reference case IDs such as `gd-search-*`.
- `docs/` — design plan ([PLAN.md](docs/PLAN.md)) and phase-by-phase [implementation-plan.md](docs/implementation-plan.md).
