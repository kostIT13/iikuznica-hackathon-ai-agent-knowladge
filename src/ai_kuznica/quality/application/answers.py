from datetime import date

from sqlalchemy import Connection, Engine

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.quality.domain.issues import VerifiedAnswer, VerifiedAnswerDraft
from ai_kuznica.quality.ports.answers import VerifiedAnswerStore


class QualityAnswers:
    def __init__(self, engine: Engine, store: VerifiedAnswerStore) -> None:
        self._engine = engine
        self._store = store

    def publish(self, draft: VerifiedAnswerDraft, today: date) -> VerifiedAnswer:
        with self._engine.begin() as connection:
            return self._store.publish(connection, draft, today)

    def find(
        self,
        question: str,
        profile: Profile,
        as_of: date,
        *,
        connection: Connection,
    ) -> tuple[VerifiedAnswer, tuple[Citation, ...]] | None:
        return self._store.find(connection, question, profile, as_of)
