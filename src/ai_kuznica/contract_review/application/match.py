"""Conservative local comparison against currently visible policy excerpts."""

import re
import unicodedata
from datetime import date
from uuid import uuid4

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.contract_review.domain.findings import (
    AssessmentBasis,
    ContractEvidence,
    Finding,
    FindingStatus,
    PolicyEvidence,
    ReviewReport,
    validate_report_evidence,
)
from ai_kuznica.contract_review.domain.source import ExtractedContract
from ai_kuznica.retrieval.application.search import DocumentSearch

MAX_REVIEW_CLAUSES = 100
_NUMBER = re.compile(
    r"(?<!\w)[+-]?\d+(?:(?:[ \u00a0\u202f]\d{3})+)?(?:[.,]\d+)?%?(?!\w)"
)


def review_contract(
    contract: ExtractedContract,
    search: DocumentSearch,
    profile: Profile,
    as_of: date,
) -> ReviewReport:
    """Create source-linked findings without model calls or semantic guesswork."""
    if len(contract.clauses) > MAX_REVIEW_CLAUSES:
        raise ValueError(
            f"A review is limited to {MAX_REVIEW_CLAUSES} extracted passages"
        )

    findings = []
    policy_sources = {}
    contract_sources = {clause.source_id: clause.text for clause in contract.clauses}
    for clause in contract.clauses:
        citations = search.search(clause.text, profile, as_of, 4).citations
        contract_evidence = [
            ContractEvidence(
                source_id=clause.source_id,
                locator=clause.locator,
                quote=clause.text,
            )
        ]
        selected = None
        status = FindingStatus.NOT_VERIFIABLE
        basis = AssessmentBasis.MISSING_EVIDENCE
        if citations:
            basis = AssessmentBasis.AMBIGUOUS
            for citation in citations:
                reference_text = _remove_section_prefix(
                    citation.excerpt, citation.section
                )
                if _normalize(clause.text) == _normalize(reference_text):
                    selected = citation
                    status = FindingStatus.COMPLIANT
                    basis = AssessmentBasis.CONSISTENT
                    break
                if _same_text_different_numbers(clause.text, reference_text):
                    selected = citation
                    status = FindingStatus.DEVIATION
                    basis = AssessmentBasis.CONTRADICTS
                    break
            if selected is None:
                selected = citations[0]

        policy_evidence = []
        if selected is not None:
            policy_evidence = [
                PolicyEvidence(
                    version_id=selected.version_id,
                    chunk_id=selected.chunk_id,
                    locator=(
                        f"п. {selected.section}"
                        if selected.section
                        else f"стр. {selected.page}"
                        if selected.page
                        else "фрагмент источника"
                    ),
                    quote=selected.excerpt,
                )
            ]
            policy_sources[selected.chunk_id] = selected.excerpt

        if status == FindingStatus.COMPLIANT:
            explanation = "Текст пункта проекта совпадает с опубликованным правилом."
            limitation = None
        elif status == FindingStatus.DEVIATION:
            explanation = "Формулировки совпадают, но числовые условия различаются."
            limitation = None
        elif selected is None:
            explanation = "Для этого фрагмента не найдено доступное правило."
            limitation = "Без доступного и действующего основания нельзя подтвердить соответствие или нарушение."
        else:
            explanation = "Найдено возможное правило, но его смысловое соответствие не установлено."
            limitation = "Нужна экспертная проверка пары цитат; отсутствие точного совпадения не доказывает нарушение."

        findings.append(
            Finding(
                finding_id=uuid4(),
                requirement=clause.text,
                status=status,
                basis=basis,
                explanation=explanation,
                contract_evidence=contract_evidence,
                policy_evidence=policy_evidence,
                limitation=limitation,
            )
        )

    report = ReviewReport(
        review_id=uuid4(),
        as_of=as_of,
        contract_name=f"Загруженный проект · {contract.source_sha256[:12]}",
        findings=findings,
    )
    return validate_report_evidence(
        report,
        contract_sources=contract_sources,
        policy_sources=policy_sources,
    )


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    text = re.sub(r"[‐‑‒–—−]", "-", text)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def _remove_section_prefix(text: str, section: str | None) -> str:
    if not section:
        return text
    prefix = re.compile(r"^\s*" + re.escape(section) + r"(?:[.)]\s*|\s+-\s*|\s+)")
    return prefix.sub("", text, count=1)


def _number_signature(text: str) -> tuple[str, tuple[str, ...]]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    numbers = tuple(
        match.group().replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
        for match in _NUMBER.finditer(normalized)
    )
    skeleton = " ".join(_NUMBER.sub(" # ", normalized).split())
    skeleton = " ".join(re.sub(r"[^\w#]+", " ", skeleton).split())
    return skeleton.replace("ё", "е"), numbers


def _same_text_different_numbers(left: str, right: str) -> bool:
    left_skeleton, left_numbers = _number_signature(left)
    right_skeleton, right_numbers = _number_signature(right)
    return bool(
        left_numbers
        and right_numbers
        and left_skeleton == right_skeleton
        and left_numbers != right_numbers
    )
