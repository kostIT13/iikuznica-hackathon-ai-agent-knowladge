from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ai_kuznica.access.domain.models import Profile

DocumentKey = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$", max_length=100)
]


class ManifestLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError(f"Duplicate YAML key at line {node.start_mark.line + 1}")
        return mapping


class ManifestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class VersionSpec(ManifestModel):
    id: DocumentKey
    file: str = Field(min_length=1)
    effective_from: date
    effective_to: date | None = None
    replaces: DocumentKey | None = None


class DocumentSpec(ManifestModel):
    id: DocumentKey
    number: str | None = Field(default=None, min_length=1, max_length=100)
    title: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
        ]
        | None
    ) = None
    allowed_profiles: frozenset[Profile]
    versions: list[VersionSpec] = Field(min_length=1)


class EvidenceSpec(ManifestModel):
    version_id: DocumentKey
    section: str


class RuleSpec(ManifestModel):
    id: DocumentKey
    role: str = Field(min_length=1, max_length=250)
    currency: Literal["RUB"]
    min_amount_inclusive: Decimal | None = Field(
        default=None, ge=0, max_digits=24, decimal_places=2
    )
    evidence: EvidenceSpec
    overrides: DocumentKey | None = None


class ProcessSpec(ManifestModel):
    id: DocumentKey
    contract_type: str = Field(min_length=1, max_length=100)
    legal_entity: str = Field(min_length=1, max_length=250)
    complete_signatory_profiles: frozenset[Profile]
    rules: list[RuleSpec] = Field(min_length=1)


class Manifest(ManifestModel):
    format_version: Literal[1]
    default_as_of: date | None = None
    profiles: frozenset[Profile]
    documents: list[DocumentSpec] = Field(min_length=1)
    processes: list[ProcessSpec] = Field(default_factory=list)
