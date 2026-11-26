import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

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
    owner_id: str | None = Field(default=None, min_length=1, max_length=200)
    source_system: str | None = Field(default=None, min_length=1, max_length=100)
    external_id: str | None = Field(default=None, min_length=1, max_length=300)
    title: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
        ]
        | None
    ) = None
    allowed_profiles: frozenset[Profile]
    versions: list[VersionSpec] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_source_identity(self) -> "DocumentSpec":
        if (self.source_system is None) != (self.external_id is None):
            raise ValueError("source_system and external_id must be provided together")
        if self.source_system is not None:
            self.source_system = self.source_system.strip().casefold()
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,99}", self.source_system):
                raise ValueError("source_system must be a stable lowercase identifier")
        if self.external_id is not None:
            self.external_id = self.external_id.strip()
            if not self.external_id:
                raise ValueError("external_id must not be blank")
        if self.owner_id is not None:
            self.owner_id = self.owner_id.strip()
            if not self.owner_id:
                raise ValueError("owner_id must not be blank")
        return self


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
