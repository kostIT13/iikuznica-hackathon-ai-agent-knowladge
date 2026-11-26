import argparse
import json
from dataclasses import asdict
from pathlib import Path

import httpx
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from yaml import YAMLError

from ai_kuznica.config import Settings
from ai_kuznica.documents.adapters.postgres.publication import publish_documents
from ai_kuznica.ingestion.indexing.publication import (
    embed_publication,
    index_publication,
)
from ai_kuznica.ingestion.manifest.prepare import prepare_manifest
from ai_kuznica.processes.adapters.postgres.publication import publish_processes
from ai_kuznica.retrieval.adapters.embeddings.bge_m3 import BgeM3Encoder
from ai_kuznica.retrieval.adapters.qdrant.index import QdrantIndex
from ai_kuznica.retrieval.domain.models import EmbeddingUnavailable


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Publish a Markdown document bundle to PostgreSQL"
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--index", action="store_true", help="Publish BGE-M3 vectors to Qdrant"
    )
    args = parser.parse_args()
    settings = Settings.from_env()
    model = settings.embedding_model
    if args.index and not model:
        parser.error("--index requires BGE_M3_MODEL")

    try:
        prepared, processes = prepare_manifest(
            args.manifest, settings.document_files_root
        )
    except (OSError, ValueError, YAMLError) as error:
        parser.exit(1, f"Invalid manifest or source: {error}\n")

    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 3})
    try:
        vectors = (
            embed_publication(prepared, BgeM3Encoder(model))
            if args.index and model
            else None
        )
        with engine.begin() as connection:
            citations = publish_documents(connection, prepared)
            publish_processes(connection, processes, citations)
            if vectors is not None and model:
                index_publication(
                    prepared,
                    vectors,
                    QdrantIndex(settings.qdrant_url, model),
                )
    except (EmbeddingUnavailable, httpx.HTTPError):
        parser.exit(
            1,
            "Search indexing failed. Check BGE-M3 and Qdrant. PostgreSQL changes were rolled back.\n",
        )
    except ValueError as error:
        parser.exit(1, f"Import rejected: {error}\n")
    except SQLAlchemyError:
        parser.exit(
            1, "PostgreSQL import failed. Check the connection and apply migrations.\n"
        )
    finally:
        engine.dispose()

    print(
        json.dumps(
            {
                "documents": len(prepared),
                "versions": sum(len(document.versions) for document in prepared),
                "chunks": sum(
                    1 + len(section.children) + len(section.numbered_children)
                    for document in prepared
                    for version in document.versions
                    for section in version.sections
                ),
                "parent_sections": len(citations),
                "child_chunks": sum(
                    len(section.children) + len(section.numbered_children)
                    for document in prepared
                    for version in document.versions
                    for section in version.sections
                ),
                "indexed_chunks": len(vectors) if vectors is not None else None,
                "citations": [asdict(citation) for citation in citations],
            },
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
