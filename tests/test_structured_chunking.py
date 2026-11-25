from datetime import date
from uuid import NAMESPACE_URL, uuid4, uuid5

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.api.schemas.citations import render_citation
from ai_kuznica.documents.domain.chunks import (
    PreparedDocument,
    PreparedVersion,
    Section,
    child_chunk_id,
    section_chunk_id,
)
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.ingestion.chunking.markdown import MAX_CHUNK_CHARACTERS, chunk_section
from ai_kuznica.ingestion.indexing.publication import (
    embed_publication,
    index_publication,
)
from ai_kuznica.retrieval.application.search import _ranked_citations
from ai_kuznica.retrieval.domain.models import Embedding


def test_short_section_keeps_existing_parent_chunk_shape() -> None:
    text = "Короткий пункт с условием."
    assert chunk_section(text) == ()


def test_long_paragraph_is_split_into_bounded_children() -> None:
    sentences = [
        f"Условие {index}: действие сохраняется в реестре." for index in range(70)
    ]
    children = chunk_section(" ".join(sentences))

    assert len(children) > 1
    assert all(len(child.excerpt) <= MAX_CHUNK_CHARACTERS for child in children)
    joined = "".join(child.excerpt for child in children)
    assert joined == " ".join(sentences)


def test_subsection_heading_is_preserved_as_child_context() -> None:
    body = " ".join(
        f"Требование {index} действует для подраздела." for index in range(70)
    )
    children = chunk_section("### Сроки хранения\n\n" + body)

    assert len(children) > 1
    assert {child.subsection for child in children} == {"Сроки хранения"}


def test_markdown_list_item_boundaries_are_kept() -> None:
    items = [f"- Требование {index}: согласовать условие." for index in range(80)]
    children = chunk_section("\n".join(items))

    assert len(children) > 1
    rendered = "\n".join(child.excerpt for child in children)
    assert all(item in rendered for item in items)


def test_each_table_child_repeats_column_header_and_keeps_rows() -> None:
    header = "| Этап | Ответственный | Срок |"
    separator = "| --- | --- | --- |"
    rows = [
        f"| Этап {index} | Роль {index} | {index} рабочих дней |"
        for index in range(1, 36)
    ]
    text = "В таблице приведены обязательные условия.\n\n" + "\n".join(
        (header, separator, *rows)
    )
    children = chunk_section(text, max_characters=400)
    table_children = [child for child in children if child.table_rows]

    assert len(table_children) > 1
    assert all(
        child.excerpt.startswith(f"{header}\n{separator}") for child in table_children
    )
    assert all(
        child.table_rows.startswith("Таблица 1, строки ") for child in table_children
    )
    assert all(len(child.excerpt.splitlines()[2:]) > 0 for child in table_children)
    found_rows = [
        line for child in table_children for line in child.excerpt.splitlines()[2:]
    ]
    assert found_rows == rows


def test_parent_citation_id_stays_stable_and_child_ids_are_versioned() -> None:
    parent = section_chunk_id("policy-v1", "2.1")
    assert parent == uuid5(NAMESPACE_URL, "urn:ai-kuznica:chunk:policy-v1:2.1")
    assert child_chunk_id("policy-v1", "2.1", 0) == child_chunk_id(
        "policy-v1", "2.1", 0
    )
    assert child_chunk_id("policy-v1", "2.1", 0) != child_chunk_id(
        "policy-v2", "2.1", 0
    )


def test_child_index_uses_context_prefix_and_replaces_parent_vector() -> None:
    excerpt = " ".join(
        f"Обязательное условие {index} применяется." for index in range(60)
    )
    section = Section("2.1", excerpt, children=chunk_section(excerpt))
    document = PreparedDocument(
        id="policy",
        title="Порядок согласования",
        number="Р-10",
        profiles=frozenset({Profile.EMPLOYEE}),
        versions=(
            PreparedVersion(
                id="policy-v1",
                effective_from=date(2026, 1, 1),
                effective_to=None,
                replaces=None,
                source_path="policy.md",
                source_sha256="b" * 64,
                sections=(section,),
            ),
        ),
    )

    class Encoder:
        texts: list[str] = []

        def encode(self, texts: list[str]) -> list[Embedding]:
            self.texts.extend(texts)
            return [Embedding([1.0], {}) for _ in texts]

    class Index:
        upserted: list[tuple] = []
        deleted: list = []

        def upsert(self, entries: list[tuple]) -> None:
            self.upserted.extend(entries)

        def delete(self, chunk_ids: list) -> None:
            self.deleted.extend(chunk_ids)

    encoder = Encoder()
    index = Index()
    vectors = embed_publication([document], encoder)
    index_publication([document], vectors, index)

    parent_id = section_chunk_id("policy-v1", "2.1")
    assert len(vectors) == len(section.children)
    assert parent_id not in vectors
    assert all("Документ: Порядок согласования" in text for text in encoder.texts)
    assert all("Номер: Р-10" in text and "Пункт: 2.1" in text for text in encoder.texts)
    assert len(index.upserted) == len(section.children)
    assert index.deleted == [parent_id]


def test_child_citation_exposes_exact_subsection_and_parent_text() -> None:
    citation = Citation(
        chunk_id=uuid4(),
        document_id="policy",
        document_title="Порядок согласования",
        document_number="Р-10",
        version_id="policy-v1",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        section="2.1",
        page=None,
        excerpt="Подготовьте пакет документов.",
        subsection="Сроки передачи",
        table_rows="Таблица 1, строки 2–3",
        parent_excerpt="Полный текст пункта с подпунктами и таблицей.",
    )
    result = render_citation(citation, date(2026, 11, 25))

    assert result.locator.model_dump() == {
        "kind": "section",
        "section": "2.1",
        "subsection": "Сроки передачи",
        "table_rows": "Таблица 1, строки 2–3",
    }
    assert result.parent_excerpt == "Полный текст пункта с подпунктами и таблицей."


def test_parent_citation_keeps_the_existing_wire_shape() -> None:
    citation = Citation(
        chunk_id=uuid4(),
        document_id="policy",
        document_title="Порядок согласования",
        document_number=None,
        version_id="policy-v1",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        section="2.1",
        page=None,
        excerpt="Короткий пункт.",
    )
    rendered = render_citation(citation, date(2026, 11, 25))
    payload = rendered.model_dump(mode="json", exclude_unset=True)

    assert "parent_excerpt" not in payload
    assert payload["locator"] == {"kind": "section", "section": "2.1"}


def test_search_ranking_keeps_one_child_excerpt_per_parent_section() -> None:
    first = Citation(
        uuid4(),
        "policy",
        "Порядок",
        None,
        "v1",
        date(2026, 1, 1),
        None,
        "2.1",
        None,
        "Первый дочерний фрагмент.",
        subsection="Сроки",
    )
    duplicate = Citation(
        uuid4(),
        "policy",
        "Порядок",
        None,
        "v1",
        date(2026, 1, 1),
        None,
        "2.1",
        None,
        "Второй дочерний фрагмент.",
        subsection="Исключения",
    )
    next_section = Citation(
        uuid4(),
        "policy",
        "Порядок",
        None,
        "v1",
        date(2026, 1, 1),
        None,
        "2.2",
        None,
        "Следующий пункт.",
    )
    authorized = {item.chunk_id: item for item in (first, duplicate, next_section)}

    result = _ranked_citations(
        [first.chunk_id, duplicate.chunk_id, next_section.chunk_id],
        authorized,
        date(2026, 11, 25),
        10,
    )

    assert result == [first, next_section]
