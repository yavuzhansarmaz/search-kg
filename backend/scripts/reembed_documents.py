"""One-time backfill: re-embed all stored documents with the current embedding text.

Run after the document embedding text changes (e.g. the owner segment was
added) so existing ACTIVE vectors match what new documents get. Idempotent:
each document is re-embedded from its Neo4j fields and upserted under the
same UUID; safe to re-run. Uses NEO4J_* and PINECONE_API_KEY from the
environment / .env.
"""

import sys

from app.clients.pinecone_client import PineconeClient
from app.repositories.driver import create_driver
from app.services.indexing_service import reembed_documents
from app.settings import get_settings


def main() -> int:
    """Re-embed every document once, or exit non-zero with a clear error."""
    settings = get_settings()
    if not settings.neo4j_uri or not settings.pinecone_api_key:
        print("error: NEO4J_URI and PINECONE_API_KEY must both be set", file=sys.stderr)
        return 2
    driver = create_driver(settings)
    try:
        vector_store = PineconeClient(api_key=settings.pinecone_api_key)
        if not vector_store.verify_index():
            print("error: Pinecone index search-kg is not available at dimension 1024", file=sys.stderr)
            return 1
        result = reembed_documents(driver, vector_store, vector_store_available=True)
    finally:
        driver.close()
    print(f"re-embedded documents: {result['documents']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
