"""CLI for proposing process-stage drafts from a published source."""

import argparse
import asyncio
import json

import httpx
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.config import Settings
from ai_kuznica.processes.extraction.adapters.postgres.stage_repository import (
    PostgresProcessStageCandidateStore,
)
from ai_kuznica.processes.extraction.application.propose_stages import (
    propose_process_stages,
)
from ai_kuznica.providers.llm.contracts import LlmError
from ai_kuznica.providers.llm.settings import LlmSettings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create unapproved process-stage drafts for expert review."
    )
    parser.add_argument("version_id", help="published document version ID")
    parser.add_argument(
        "--allow-external-source",
        action="store_true",
        help="confirm that sending this source to the configured external LLM API is approved",
    )
    args = parser.parse_args()
    if not args.allow_external_source:
        parser.error(
            "source text is sent to the configured LLM API; obtain data-boundary approval "
            "and pass --allow-external-source"
        )
    settings = Settings.from_env()
    try:
        llm_settings = LlmSettings.from_env()
    except ValueError as error:
        parser.exit(2, f"LLM configuration error: {error}\n")

    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 3})
    try:
        candidate = asyncio.run(
            propose_process_stages(
                args.version_id,
                PostgresProcessStageCandidateStore(engine),
                settings.document_files_root,
                llm_settings,
            )
        )
    except LlmError as error:
        parser.exit(1, f"Process-stage extraction failed: {error.kind}\n")
    except (ValueError, OSError, httpx.HTTPError) as error:
        parser.exit(1, f"Process-stage extraction failed: {error}\n")
    except SQLAlchemyError:
        parser.exit(1, "PostgreSQL process-stage candidate storage failed.\n")
    finally:
        engine.dispose()

    print(
        json.dumps(
            {
                "candidate_id": str(candidate.id),
                "version_id": candidate.version_id,
                "source_sha256": candidate.source_sha256,
                "state": "pending",
                "model": candidate.model,
                "stage_drafts": len(candidate.drafts.stages),
                "unmapped_paragraphs": len(candidate.drafts.unmapped_paragraphs),
                "parse_issues": len(candidate.parse_issues),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
