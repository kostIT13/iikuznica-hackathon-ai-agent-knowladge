import re
from datetime import date
from decimal import Decimal
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.publication import (
    CHUNKING_VERSION,
    PreparedDocument,
    PreparedVersion,
    Section,
)
from ai_kuznica.documents.sources import markdown_fingerprint, read_markdown
from ai_kuznica.ingestion.chunking import chunk_section
from ai_kuznica.processes.publication import PreparedProcess, PreparedRule

DocumentKey = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$", max_length=100)
]
TITLE = re.compile(r"^#[ \t]+(.+)$", re.MULTILINE)
HEADING = re.compile(r"^##[ \t]+(.+)$", re.MULTILINE)
SECTION_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.[ \t]+\S")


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


def prepare_manifest(
    manifest_path: Path, source_root: Path
) -> tuple[list[PreparedDocument], list[PreparedProcess]]:
    manifest = Manifest.model_validate(
        yaml.load(manifest_path.read_text(encoding="utf-8"), Loader=ManifestLoader)
    )
    document_ids: set[str] = set()
    version_ids: set[str] = set()
    prepared: list[PreparedDocument] = []
    root = source_root.resolve()
    for document in manifest.documents:
        if document.id in document_ids:
            raise ValueError(f"Duplicate document ID: {document.id}")
        document_ids.add(document.id)
        if not document.allowed_profiles <= manifest.profiles:
            raise ValueError(f"Undeclared access profile for {document.id}")

        versions: dict[str, PreparedVersion] = {}
        titles: dict[str, str] = {}
        for version in document.versions:
            if version.id in version_ids:
                raise ValueError(f"Duplicate version ID: {version.id}")
            version_ids.add(version.id)
            title, parsed = _prepare_version(version, manifest_path.parent, root)
            versions[version.id] = parsed
            titles[version.id] = title

        dependencies: dict[str, tuple[str, ...]] = {}
        for version_id, parsed in versions.items():
            if parsed.replaces is not None and parsed.replaces not in versions:
                raise ValueError(
                    f"Version {version_id} replaces an unknown version of {document.id}"
                )
            dependencies[version_id] = (
                (parsed.replaces,) if parsed.replaces is not None else ()
            )
        try:
            order = tuple(TopologicalSorter(dependencies).static_order())
        except CycleError:
            raise ValueError(
                f"Version replacements contain a cycle for {document.id}"
            ) from None

        latest = max(
            versions.values(), key=lambda version: (version.effective_from, version.id)
        )
        prepared.append(
            PreparedDocument(
                id=document.id,
                title=document.title or titles[latest.id],
                number=document.number,
                profiles=document.allowed_profiles,
                versions=tuple(versions[key] for key in order),
            )
        )
    return prepared, _prepare_processes(manifest, prepared)


def _prepare_processes(
    manifest: Manifest, documents: list[PreparedDocument]
) -> list[PreparedProcess]:
    evidence = {
        (version.id, section.number)
        for document in documents
        for version in document.versions
        for section in version.sections
    }
    process_ids: set[str] = set()
    rule_ids: set[str] = set()
    prepared = []
    for process in manifest.processes:
        if (
            process.id in process_ids
            or not process.complete_signatory_profiles <= manifest.profiles
        ):
            raise ValueError(f"Invalid or duplicate process: {process.id}")
        process_ids.add(process.id)
        rules = {}
        dependencies = {}
        for rule in process.rules:
            if (
                rule.id in rule_ids
                or (rule.evidence.version_id, rule.evidence.section) not in evidence
            ):
                raise ValueError(f"Duplicate rule or missing evidence: {rule.id}")
            rule_ids.add(rule.id)
            rules[rule.id] = PreparedRule(
                rule.id,
                rule.role,
                rule.min_amount_inclusive,
                rule.evidence.version_id,
                rule.evidence.section,
                rule.overrides,
            )
            dependencies[rule.id] = (rule.overrides,) if rule.overrides else ()
        if any(
            rule.overrides and rule.overrides not in rules for rule in rules.values()
        ):
            raise ValueError(f"Unknown overridden rule in {process.id}")
        try:
            order = tuple(TopologicalSorter(dependencies).static_order())
        except CycleError:
            raise ValueError(
                f"Signing rules contain a cycle for {process.id}"
            ) from None
        prepared.append(
            PreparedProcess(
                process.id,
                process.contract_type,
                process.legal_entity,
                process.complete_signatory_profiles,
                tuple(rules[key] for key in order),
            )
        )
    return prepared


def _prepare_version(
    version: VersionSpec, parent: Path, root: Path
) -> tuple[str, PreparedVersion]:
    if (
        version.effective_to is not None
        and version.effective_from >= version.effective_to
    ):
        raise ValueError(f"Invalid effective dates for {version.id}")
    relative = Path(version.file)
    try:
        path = (parent / relative).resolve()
    except RuntimeError:
        raise ValueError(f"Invalid source path for {version.id}") from None
    if relative.anchor or not path.is_relative_to(root) or path.suffix.lower() != ".md":
        raise ValueError(
            f"Version {version.id} must refer to a relative Markdown source inside the document root"
        )

    raw = read_markdown(path)
    content = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    title_match = TITLE.search(content)
    if not title_match or not 1 <= len(title_match[1].strip()) <= 500:
        raise ValueError(
            f"Version {version.id} requires a Markdown title of up to 500 characters"
        )

    return title_match[1].strip(), PreparedVersion(
        id=version.id,
        effective_from=version.effective_from,
        effective_to=version.effective_to,
        replaces=version.replaces,
        source_path=path.relative_to(root).as_posix(),
        source_sha256=markdown_fingerprint(raw),
        sections=_parse_sections(content, version.id),
        chunking_version=CHUNKING_VERSION,
    )


def _parse_sections(content: str, version_id: str) -> tuple[Section, ...]:
    headings = list(HEADING.finditer(content))
    if not headings:
        raise ValueError(f"Version {version_id} requires at least one numbered section")

    sections: list[Section] = []
    used_numbers: set[str] = set()
    ends = [heading.start() for heading in headings[1:]] + [len(content)]
    for heading, end in zip(headings, ends, strict=True):
        match = SECTION_NUMBER.match(heading[1])
        if not match or len(match[1]) > 200:
            raise ValueError(
                f"Version {version_id} has an invalid numbered section heading"
            )
        number = match[1]
        if number in used_numbers:
            raise ValueError(f"Duplicate section {number} in {version_id}")
        used_numbers.add(number)
        excerpt = content[heading.end() : end].strip()
        if not 1 <= len(excerpt) <= 6000:
            raise ValueError(
                f"Section {number} in {version_id} must contain 1–6000 characters"
            )
        sections.append(
            Section(number=number, excerpt=excerpt, children=chunk_section(excerpt))
        )
    return tuple(sections)
