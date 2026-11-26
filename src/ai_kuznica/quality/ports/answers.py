from datetime import date
from typing import Protocol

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
