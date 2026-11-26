"""Deterministic process-stage matching and response composition."""

import re
from uuid import UUID

from ai_kuznica.processes.domain.stages import ProcessStageRecord, StageResolution

_WORD = re.compile(r"[a-zа-яё0-9]{3,}", re.IGNORECASE)
_STOP = {
    "кто",
    "что",
    "где",
    "как",
    "когда",
    "какой",
    "какая",
    "какие",
    "для",
    "или",
    "это",
    "при",
    "после",
    "перед",
    "если",
    "надо",
    "нужно",
    "должен",
    "должна",
    "должны",
    "проекта",
    "проекте",
    "процесс",
    "этап",
    "этапа",
    "этапе",
    "отвечает",
    "отвечают",
    "ответственный",
    "ответственность",
    "выполняет",
    "организует",
    "проводит",
    "согласно",
    "пожалуйста",
    "мне",
    "подскажите",
    "расскажите",
    "по",
}
_SUFFIXES = (
    "иями",
    "ями",
    "ами",
    "ого",
    "его",
    "ому",
    "ему",
    "ыми",
    "ими",
    "ая",
    "яя",
    "ое",
    "ее",
    "ые",
    "ие",
    "ой",
    "ей",
    "ый",
    "ий",
    "ом",
    "ем",
    "ам",
    "ям",
    "ах",
    "ях",
    "ов",
    "ев",
    "ы",
    "и",
    "а",
    "я",
    "е",
    "у",
    "ю",
)


def _terms(text: str) -> set[str]:
    normalized = text.casefold().replace("ё", "е")
    terms = set()
    for match in _WORD.findall(normalized):
        if match in _STOP:
            continue
        stem = match
        for suffix in _SUFFIXES:
            if len(stem) - len(suffix) >= 3 and stem.endswith(suffix):
                stem = stem[: -len(suffix)]
                break
        terms.add(stem)
    return terms


def _fact_values(stage: ProcessStageRecord) -> dict[str, list[dict]]:
    return {
        name: value if isinstance(value, list) else []
        for name, value in stage.facts.items()
    }


def _score(query_terms: set[str], stage: ProcessStageRecord) -> float:
    values = _fact_values(stage)
    title_text = " ".join(
        (stage.stage_name, stage.process_scope or "", stage.document_title)
    )
    title_terms = _terms(title_text)
    fact_terms = _terms(
        " ".join(
            str(fact.get("value", ""))
            for facts in values.values()
            for fact in facts
            if isinstance(fact, dict)
        )
    )
    if not query_terms:
        return 0.0
    title_match = len(query_terms & title_terms) / len(query_terms)
    fact_match = len(query_terms & fact_terms) / len(query_terms)
    return 0.7 * title_match + 0.3 * fact_match


def resolve_process_stage(
    query: str,
    stages: list[ProcessStageRecord],
    *,
    process_scope: str | None = None,
) -> StageResolution | None:
    query_terms = _terms(query)
    if len(query_terms) < 1:
        return None
    if process_scope:
        scope_terms = _terms(process_scope)
        scoped = [
            stage
            for stage in stages
            if scope_terms
            & _terms(f"{stage.document_title} {stage.process_scope or ''}")
        ]
        if scoped:
            stages = scoped
        else:
            return None
    scored = sorted(
        ((_score(query_terms, stage), stage) for stage in stages),
        key=lambda item: (item[0], item[1].effective_from),
        reverse=True,
    )
    if not scored or scored[0][0] < 0.28:
        return None
    best_score = scored[0][0]
    matches = [
        stage for score, stage in scored if score >= max(0.28, best_score * 0.85)
    ]
    graph_ids = {stage.graph_id for stage in matches}
    if len(graph_ids) > 1 and process_scope is None:
        suggestions = tuple(dict.fromkeys(stage.document_title for stage in matches))[
            :5
        ]
        return StageResolution(
            "needs_clarification",
            clarification_question="Уточните подразделение или процесс, о котором вы спрашиваете.",
            suggested_values=suggestions,
        )
    if len(matches) > 1:
        same_sections = {(stage.graph_id, stage.section) for stage in matches}
        if len(same_sections) > 1:
            return StageResolution(
                "needs_clarification",
                clarification_question="Уточните, какой этап процесса вас интересует.",
            )
    selected = matches[0]
    fields = _fact_values(selected)
    if re.search(r"\b(?:кто|ответствен|отвеча|выполня|организ|назнач)", query, re.I):
        keys = ("responsible", "participants")
    elif re.search(r"\b(?:срок|дней|дня|час|когда)", query, re.I):
        keys = ("deadlines",)
    elif re.search(r"\b(?:вход|документ|заявк)", query, re.I):
        keys = ("inputs", "preconditions")
    elif re.search(r"\b(?:результат|выход|итог)", query, re.I):
        keys = ("outputs",)
    elif re.search(r"\b(?:решен|переход|услов|согласован)", query, re.I):
        keys = ("decision_or_transition", "preconditions")
    else:
        keys = (
            "responsible",
            "participants",
            "preconditions",
            "inputs",
            "decision_or_transition",
            "outputs",
            "deadlines",
            "exceptions",
        )
    selected_facts = [
        fact
        for key in keys
        for fact in fields.get(key, [])
        if isinstance(fact, dict) and fact.get("value")
    ]
    if not selected_facts:
        selected_facts = [
            fact
            for values in fields.values()
            for fact in values
            if isinstance(fact, dict) and fact.get("value")
        ]
    if not selected_facts:
        return None
    statements = [f"Этап: {selected.stage_name}."]
    if selected.process_scope:
        statements.insert(0, f"Процесс: {selected.process_scope}.")
    if keys == ("responsible", "participants"):
        for key, label in (
            ("responsible", "Ответственные"),
            ("participants", "Участники"),
        ):
            values = [
                fact["value"]
                for fact in fields.get(key, [])
                if isinstance(fact, dict) and fact.get("value")
            ]
            if values:
                statements.append(f"{label}: " + "; ".join(values) + ".")
    else:
        labels = {
            "deadlines": "Сроки",
            "inputs": "Входы",
            "preconditions": "Условия",
            "outputs": "Результаты",
            "decision_or_transition": "Решение или переход",
            "exceptions": "Исключения",
            "return_conditions": "Условия возврата",
        }
        for key in keys:
            values = [
                fact["value"]
                for fact in fields.get(key, [])
                if isinstance(fact, dict) and fact.get("value")
            ]
            if values:
                statements.append(f"{labels.get(key, key)}: " + "; ".join(values) + ".")
    citations = tuple(
        dict.fromkeys(
            UUID(fact["evidence_chunk_id"])
            for fact in [
                *selected_facts,
                *fields.get("stage_name", []),
                *fields.get("process_scope", []),
            ]
            if isinstance(fact, dict) and fact.get("evidence_chunk_id")
        )
    )
    if not citations:
        citations = selected.evidence_chunk_ids
    return StageResolution("answered", " ".join(statements), citations)
