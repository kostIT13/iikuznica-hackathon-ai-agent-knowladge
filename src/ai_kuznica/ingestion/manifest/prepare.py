import re
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import yaml

from ai_kuznica.documents.adapters.filesystem.sources import (
    read_markdown,
    read_source,
    source_fingerprint,
)
from ai_kuznica.documents.domain.chunks import (
    CHUNKING_VERSION,
    PreparedDocument,
    PreparedVersion,
    Section,
    SectionChunk,
)
from ai_kuznica.ingestion.chunking.markdown import chunk_section
from ai_kuznica.ingestion.manifest.models import (
    Manifest,
    ManifestLoader,
    VersionSpec,
)
from ai_kuznica.ingestion.normalization.numbered_sections import (
    extract_numbered_sections,
)
from ai_kuznica.ingestion.parsers.docling import parse_docling
from ai_kuznica.processes.domain.signatory import PreparedProcess, PreparedRule

TITLE = re.compile(r"^#[ \t]+(.+)$", re.MULTILINE)
HEADING = re.compile(r"^##[ \t]+(.+)$", re.MULTILINE)
SECTION_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.[ \t]+\S")


def prepare_manifest(
    manifest_path: Path, source_root: Path
) -> tuple[list[PreparedDocument], list[PreparedProcess]]:
    manifest = Manifest.model_validate(
        yaml.load(manifest_path.read_text(encoding="utf-8"), Loader=ManifestLoader)
    )
    document_ids: set[str] = set()
    version_ids: set[str] = set()
    source_identities: set[tuple[str, str]] = set()
    prepared: list[PreparedDocument] = []
    root = source_root.resolve()
    for document in manifest.documents:
        if document.id in document_ids:
            raise ValueError(f"Duplicate document ID: {document.id}")
        document_ids.add(document.id)
        if document.source_system and document.external_id:
            identity = (document.source_system, document.external_id)
            if identity in source_identities:
                raise ValueError(f"Duplicate external source identity: {identity[0]}")
            source_identities.add(identity)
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
                owner_id=document.owner_id,
                source_system=document.source_system,
                external_id=document.external_id,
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
    evidence.update(
        (version.id, child.source_number)
        for document in documents
        for version in document.versions
        for section in version.sections
        for child in section.numbered_children
        if child.source_number is not None
    )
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
    if (
        relative.anchor
        or not path.is_relative_to(root)
        or path.suffix.lower() not in {".md", ".docx", ".pdf"}
    ):
        raise ValueError(
            f"Version {version.id} must refer to a relative Markdown, DOCX, or PDF source inside the document root"
        )

    raw = read_markdown(path) if path.suffix.lower() == ".md" else read_source(path)
    if path.suffix.lower() == ".md":
        content = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        title_match = TITLE.search(content)
        if not title_match or not 1 <= len(title_match[1].strip()) <= 500:
            raise ValueError(
                f"Version {version.id} requires a Markdown title of up to 500 characters"
            )
        title = title_match[1].strip()
        sections = _parse_sections(content, version.id)
    else:
        title = path.stem[:500]
        sections = _prepare_pages(path, version.id)

    return title, PreparedVersion(
        id=version.id,
        effective_from=version.effective_from,
        effective_to=version.effective_to,
        replaces=version.replaces,
        source_path=path.relative_to(root).as_posix(),
        source_sha256=source_fingerprint(raw, path),
        sections=sections,
        chunking_version=CHUNKING_VERSION,
    )


def _prepare_pages(path: Path, version_id: str) -> tuple[Section, ...]:
    sections = []
    has_reliable_page_numbers = path.suffix.lower() == ".pdf"
    for page in parse_docling(path):
        if page.number < 1:
            raise ValueError(f"Invalid page number in {version_id}")
        if not 1 <= len(page.text) <= 100_000:
            raise ValueError(
                f"Page {page.number} in {version_id} has invalid text size"
            )
        excerpt = page.text[:6000]
        numbered = extract_numbered_sections(page.text)
        sections.append(
            Section(
                number=None,
                page=page.number,
                excerpt=excerpt,
                children=chunk_section(page.text),
                numbered_children=tuple(
                    SectionChunk(
                        excerpt=child.text[:6000],
                        source_number=child.number,
                        source_title=child.title,
                        source_page=page.number if has_reliable_page_numbers else None,
                        source_part=child.part,
                    )
                    for child in numbered
                    if 1 <= len(child.text) <= 6000
                ),
            )
        )
    if not sections:
        raise ValueError(f"Version {version_id} contains no readable pages")
    return tuple(sections)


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
