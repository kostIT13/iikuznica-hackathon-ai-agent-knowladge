"""Locatable excerpts extracted from a temporary contract upload."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ContractClause(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: str = Field(min_length=1, max_length=100)
    locator: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=6000)


class ExtractedContract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    file_type: Literal["docx", "pdf"]
    has_reliable_page_numbers: bool
    clauses: list[ContractClause] = Field(min_length=1, max_length=10000)
