from alembic import context
from sqlalchemy import create_engine, pool

from ai_kuznica.access.adapters.postgres.schema import metadata as access_metadata
from ai_kuznica.agent.persistence.schema import metadata as agent_metadata
from ai_kuznica.config import Settings
from ai_kuznica.metadata.adapters.postgres.schema import metadata_candidates  # noqa: F401
from ai_kuznica.processes.adapters.postgres.schema import metadata as domain_metadata
from ai_kuznica.processes.adapters.postgres.stage_graph_schema import (  # noqa: F401
    process_graph_stages,
    process_graphs,
)
from ai_kuznica.processes.extraction.adapters.postgres.schema import (  # noqa: F401
    signatory_matrix_candidates,
)
from ai_kuznica.processes.extraction.adapters.postgres.stage_schema import (  # noqa: F401
    process_stage_candidates,
)
from ai_kuznica.quality.adapters.postgres.schema import metadata as quality_metadata

database_url = Settings.from_env().database_url
target_metadata = [access_metadata, domain_metadata, agent_metadata, quality_metadata]


def run_migrations_offline() -> None:
    context.configure(
        url=database_url, literal_binds=True, target_metadata=target_metadata
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
