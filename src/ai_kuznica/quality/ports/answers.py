from datetime import date
from typing import Protocol
from uuid import UUID

from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.quality.domain.issues import VerifiedAnswer, VerifiedAnswerDraft


class VerifiedAnswerStore(Protocol):
    def publish(
        self,
        connection: Connection,
        draft: VerifiedAnswerDraft,
        published_at: date,
    ) -> VerifiedAnswer: ...

    def find(
        self,
        connection: Connection,
        question_key: str,
        profile: Profile,
        as_of: date,
    ) -> tuple[VerifiedAnswer, tuple[Citation, ...]] | None: ...

    def retire(
        self, connection: Connection, answer_id: UUID, reviewer_id: str, reason: str
    ) -> VerifiedAnswer: ...

    def list_for_review(self, connection: Connection) -> tuple[VerifiedAnswer, ...]: ...

    def review(
        self, connection: Connection, answer_id: UUID, reviewer_id: str, today: date
    ) -> VerifiedAnswer: ...

    def revise(
        self, connection: Connection, answer_id: UUID, answer: str,
        reviewer_id: str, today: date,
    ) -> VerifiedAnswer: ...
