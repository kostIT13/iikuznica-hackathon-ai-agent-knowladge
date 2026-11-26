"""CLI for extracting unapproved signing-matrix candidates."""

import argparse
import asyncio
import json

import httpx
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.config import Settings
from ai_kuznica.processes.extraction.adapters.postgres.repository import (
    PostgresSigningMatrixCandidateStore,
)
from ai_kuznica.processes.extraction.application.proposal import (
    propose_signatory_matrix,
)
from ai_kuznica.providers.llm.contracts import LlmError
from ai_kuznica.providers.llm.settings import LlmSettings


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Create source-grounded signing-matrix draft candidates for expert "
            "review. Drafts are not active rules."
        )
    )
    parser.add_argument("version_id", help="published document version ID")
    args = parser.parse_args()
    settings = Settings.from_env()
    try:
        llm_settings = LlmSettings.from_env()
    except ValueError as error:
        parser.exit(2, f"LLM configuration error: {error}\n")

    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 3})
    try:
        candidate = asyncio.run(
            propose_signatory_matrix(
                args.version_id,
                PostgresSigningMatrixCandidateStore(engine),
                settings.document_files_root,
                llm_settings,
            )
        )
    except LlmError as error:
        details = [error.kind]
        if error.status_code is not None:
            details.append(f"HTTP {error.status_code}")
        if error.failure_stage is not None:
            details.append(f"stage={error.failure_stage}")
        parser.exit(1, f"Signing matrix extraction failed: {'; '.join(details)}\n")
    except (ValueError, OSError, httpx.HTTPError) as error:
        parser.exit(1, f"Signing matrix extraction failed: {error}\n")
    except SQLAlchemyError:
        parser.exit(1, "PostgreSQL signing-matrix candidate storage failed.\n")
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
                "rule_drafts": len(candidate.draft.rules),
                "unmapped_rows": len(candidate.draft.unmapped_rows),
                "parse_issues": len(candidate.parse_issues),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
