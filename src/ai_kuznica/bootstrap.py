from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from sqlalchemy import create_engine

from ai_kuznica.access.adapters.postgres.sessions import PostgresSessionStore
from ai_kuznica.access.application.sessions import DemoSessions
from ai_kuznica.access.domain.models import DemoCodes
from ai_kuznica.agent.application.chat import Chat
from ai_kuznica.agent.generation.answer import AnswerGenerator
from ai_kuznica.agent.graph.workflow import ChatWorkflow
from ai_kuznica.agent.routing.intent import LlmIntentRouter
from ai_kuznica.agent.runs.adapters.postgres.repository import PostgresRunRepository
from ai_kuznica.agent.runs.application.lifecycle import RunLifecycle
from ai_kuznica.api.errors import register_api_errors
from ai_kuznica.api.routers.chat import create_chat_router
from ai_kuznica.api.routers.contract_review import create_contract_review_router
from ai_kuznica.api.routers.demo import create_demo_router
from ai_kuznica.api.routers.document_duplicates import (
    create_document_duplicates_router,
)
from ai_kuznica.api.routers.documents import create_documents_router
from ai_kuznica.api.routers.feedback import create_feedback_router
from ai_kuznica.api.routers.health import create_health_router
from ai_kuznica.api.routers.metadata import create_metadata_router
from ai_kuznica.api.routers.metrics import create_metrics_router
from ai_kuznica.api.routers.process_stages import create_process_stages_router
from ai_kuznica.api.routers.process_wizard import create_process_wizard_router
from ai_kuznica.api.routers.quality import create_quality_router
from ai_kuznica.api.routers.search import create_search_router
from ai_kuznica.config import Settings
from ai_kuznica.documents.adapters.postgres.duplicates import (
    DuplicateCandidateRepository,
)
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.feedback.application.journal import FeedbackJournal
from ai_kuznica.mcp.server import create_mcp_app
from ai_kuznica.metadata.adapters.postgres.repository import (
    MetadataCandidateRepository,
)
from ai_kuznica.observability.logging import configure_logging
from ai_kuznica.observability.middleware import RequestObservabilityMiddleware
from ai_kuznica.processes.adapters.postgres.signatory import PostgresSignatoryRuleStore
from ai_kuznica.processes.adapters.postgres.stage_graph import ProcessGraphRepository
from ai_kuznica.processes.extraction.adapters.postgres.stage_repository import (
    PostgresProcessStageCandidateStore,
)
from ai_kuznica.providers.llm.settings import LlmSettings
from ai_kuznica.quality.adapters.postgres.answers import PostgresVerifiedAnswerStore
from ai_kuznica.quality.adapters.postgres.issues import PostgresQualityIssueStore
from ai_kuznica.quality.application.answers import QualityAnswers
from ai_kuznica.quality.application.capture import CaptureQualityIssue
from ai_kuznica.retrieval.adapters.embeddings.bge_m3 import BgeM3Encoder
from ai_kuznica.retrieval.adapters.embeddings.warmup import StartupEncoder
from ai_kuznica.retrieval.adapters.qdrant.index import QdrantIndex
from ai_kuznica.retrieval.application.search import DocumentSearch


def create_app(
    settings: Settings | None = None,
    *,
    answer_generator: AnswerGenerator | None = None,
    intent_router: LlmIntentRouter | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 2})
    encoder = (
        StartupEncoder(BgeM3Encoder(settings.embedding_model))
        if settings.embedding_model
        else None
    )
    mcp_http_app = None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if mcp_http_app is not None:
                await stack.enter_async_context(
                    mcp_http_app.router.lifespan_context(mcp_http_app)
                )
            if encoder is not None:
                encoder.start()
            try:
                yield
            finally:
                engine.dispose()

    app = FastAPI(title="ИИ Кузница", lifespan=lifespan)
    configure_logging()
    app.add_middleware(RequestObservabilityMiddleware)
    register_api_errors(app)
    app.include_router(create_health_router(engine, settings.qdrant_url, encoder))
    app.include_router(create_metrics_router())
    sessions = None
    if settings.demo_employee_code or settings.demo_specialist_code:
        codes = DemoCodes(settings.demo_employee_code, settings.demo_specialist_code)
        sessions = DemoSessions(codes, PostgresSessionStore(engine))
        app.include_router(create_demo_router(sessions))
    registry = DocumentRegistry(engine)
    app.include_router(
        create_document_duplicates_router(
            DuplicateCandidateRepository(engine), sessions
        )
    )
    process_graphs = ProcessGraphRepository(engine)
    timezone = ZoneInfo(settings.organization_timezone)
    app.include_router(
        create_documents_router(
            registry,
            sessions,
            settings.document_files_root,
            timezone,
        )
    )
    hybrid = None
    if encoder is not None and settings.embedding_model:
        hybrid = (
            encoder,
            QdrantIndex(settings.qdrant_url, settings.embedding_model),
        )
    search = DocumentSearch(engine, registry, hybrid)
    signatory_rules = PostgresSignatoryRuleStore()
    if sessions is not None:
        mcp_http_app = create_mcp_app(
            engine=engine,
            registry=registry,
            search=search,
            sessions=sessions,
            signatory_rules=signatory_rules,
            timezone=timezone,
        )
        app.mount("/mcp", mcp_http_app)
    llm_settings = LlmSettings.optional_from_env()
    if answer_generator is None and llm_settings is not None:
        answer_generator = AnswerGenerator(llm_settings)
    if (
        intent_router is None
        and llm_settings is not None
        and llm_settings.intent_routing_enabled
    ):
        intent_router = LlmIntentRouter(llm_settings)
    quality_issue_store = PostgresQualityIssueStore(engine)
    quality_answers = QualityAnswers(engine, PostgresVerifiedAnswerStore(registry))
    chat = Chat(
        engine,
        registry,
        ChatWorkflow(
            registry,
            search,
            answer_generator,
            intent_router,
            signatory_rules,
            process_graphs,
        ),
        CaptureQualityIssue(quality_issue_store),
        quality_answers,
        RunLifecycle(PostgresRunRepository(engine)),
    )
    app.include_router(create_chat_router(chat, sessions, timezone))
    app.include_router(create_contract_review_router(sessions, search, timezone))
    app.include_router(create_feedback_router(chat, FeedbackJournal(engine), sessions))
    app.include_router(
        create_quality_router(
            quality_issue_store, quality_answers, search, sessions, timezone
        )
    )
    app.include_router(create_search_router(search, sessions, timezone))
    app.include_router(
        create_metadata_router(
            MetadataCandidateRepository(engine), sessions, settings.document_files_root
        )
    )
    app.include_router(
        create_process_stages_router(
            PostgresProcessStageCandidateStore(engine),
            process_graphs,
            sessions,
            settings.document_files_root,
        )
    )
    app.include_router(
        create_process_wizard_router(
            engine, process_graphs, registry, sessions, timezone
        )
    )
    return app


app = create_app()
