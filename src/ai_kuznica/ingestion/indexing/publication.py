"""Build and publish the vector projection for prepared document editions."""

from uuid import UUID

from ai_kuznica.documents.domain.chunks import (
    PreparedDocument,
    child_chunk_id,
    chunk_index_text,
    numbered_section_chunk_id,
    page_chunk_id,
    section_chunk_id,
    section_identity,
)
from ai_kuznica.retrieval.domain.models import Embedding
from ai_kuznica.retrieval.ports.encoder import Encoder
from ai_kuznica.retrieval.ports.vector_index import VectorIndex


def embed_publication(
    documents: list[PreparedDocument], encoder: Encoder
) -> dict[UUID, tuple[str, Embedding]]:
    sections = []
    for document in documents:
        for version in document.versions:
            child_position = 0
            for section in version.sections:
                if section.numbered_children:
                    for child in section.numbered_children:
                        chunk_id = numbered_section_chunk_id(
                            version.id,
                            child.source_page or section.page or 1,
                            child.source_number or "unknown",
                            child.source_part or 1,
                        )
                        sections.append(
                            (
                                chunk_id,
                                version.id,
                                chunk_index_text(document, section, child),
                            )
                        )
                elif section.children:
                    for child in section.children:
                        sections.append(
                            (
                                child_chunk_id(
                                    version.id,
                                    section_identity(section),
                                    child_position,
                                ),
                                version.id,
                                chunk_index_text(document, section, child),
                            )
                        )
                        child_position += 1
                else:
                    sections.append(
                        (
                            page_chunk_id(version.id, section.page)
                            if section.page is not None
                            else section_chunk_id(
                                version.id, section_identity(section)
                            ),
                            version.id,
                            chunk_index_text(document, section),
                        )
                    )
    vectors = {}
    for start in range(0, len(sections), 32):
        batch = sections[start : start + 32]
        encoded = encoder.encode([text for _, _, text in batch])
        vectors.update(
            (chunk_id, (version_id, embedding))
            for (chunk_id, version_id, _), embedding in zip(batch, encoded, strict=True)
        )
    return vectors


def index_publication(
    documents: list[PreparedDocument],
    vectors: dict[UUID, tuple[str, Embedding]],
    index: VectorIndex,
) -> None:
    entries = [
        (chunk_id, version_id, embedding)
        for chunk_id, (version_id, embedding) in vectors.items()
    ]
    for start in range(0, len(entries), 32):
        index.upsert(entries[start : start + 32])

    obsolete_parent_ids = [
        (
            page_chunk_id(version.id, section.page)
            if section.page is not None
            else section_chunk_id(version.id, section_identity(section))
        )
        for document in documents
        for version in document.versions
        for section in version.sections
        if section.children or section.numbered_children
    ]
    obsolete_child_ids = []
    for document in documents:
        for version in document.versions:
            position = 0
            for section in version.sections:
                for _ in section.children:
                    obsolete_child_ids.append(
                        child_chunk_id(version.id, section_identity(section), position)
                    )
                    position += 1
                if section.numbered_children:
                    position += len(section.numbered_children)
    index.delete(obsolete_parent_ids + obsolete_child_ids)
