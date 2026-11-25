from dataclasses import dataclass
from typing import Literal

from ai_kuznica.documents.domain.models import Citation


@dataclass(frozen=True)
class SearchResult:
    mode: Literal["exact", "hybrid"]
    citations: list[Citation]
