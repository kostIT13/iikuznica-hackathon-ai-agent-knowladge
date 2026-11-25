"""Build the labeled retrieval set from the versioned synthetic corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "fixtures" / "evaluation"
RESEARCH_ROOT = ROOT / "research"
OUTPUT = RESEARCH_ROOT / "retrieval" / "golden.json"
AS_OF = date(2026, 11, 15)

PARAPHRASES = (
    "Какие документы нужно приложить к заявке?",
    "Что должно входить в комплект для рассмотрения?",
    "Без каких материалов согласование не начнут?",
    "Какой пакет требуется передать ответственному?",
    "Что проверить перед отправкой проекта?",
    "Какие основания нужны, чтобы принять заявку в работу?",
    "Что приложить к проекту, чтобы его согласовали?",
    "Как подготовить полный комплект материалов?",
    "Что запросит договорная служба для проверки?",
    "Какие документы нужны для регистрации обращения?",
    "Что требуется приложить, чтобы заявление попало в работу?",
    "Какой набор бумаг передать для проверки контрагента?",
    "Какие документы приложить к регистрационной карточке?",
    "Что подтверждает готовность проекта к согласованию?",
    "Какие исходные материалы нужны договорной службе?",
    "С чем инициатор подаёт проект на рассмотрение?",
    "Как подтвердить, что обращение заполнено полностью?",
    "Какие вложения нужны для начала процедуры?",
    "На основании чего ответственный принимает комплект?",
    "Что приложить, чтобы зарегистрировать проект договора?",
)
SIGNATORY_QUESTIONS = (
    "Кто подписывает договор услуг {entity}?",
    "Какая должность указана для подписанта {entity}?",
    "Кто уполномочен подписать договор услуг {entity}?",
    "Укажите роль подписанта по договору с {entity}.",
    "Какой руководитель подписывает договор услуг {entity}?",
    "Кем подписывается договор для {entity}?",
    "Кто ставит подпись за организацию {entity}?",
    "Назовите должность лица, подписывающего договор {entity}.",
    "Какова роль подписанта договора услуг {entity}?",
    "Кто должен подписать сервисный договор {entity}?",
    "Кто вправе подписать договор оказания услуг с {entity}?",
    "Какой руководитель указан как подписант для компании {entity}?",
    "Назовите должность уполномоченного представителя {entity}.",
    "Кто ставит подпись на сервисном контракте от {entity}?",
    "Какой руководитель выступает подписантом для {entity}?",
    "Чья подпись требуется по договору с организацией {entity}?",
    "У кого полномочия подписывать договор услуг {entity}?",
    "Кто подписывает проект договора со стороны {entity}?",
    "Как называется роль лица, подписывающего договор {entity}?",
    "Какой сотрудник подписывает контракт услуг для {entity}?",
)
MULTI_QUESTIONS = (
    "Что приложить к заявке и какие этапы пройти?",
    "Какой комплект нужен и кто будет его проверять?",
    "Что требуется для рассмотрения и согласования?",
    "Какие материалы передать и сколько займёт маршрут?",
    "Что должно быть в заявке и кто регистрирует результат?",
    "Какие основания приложить и кому направить документы?",
    "Какой комплект подготовить перед проверкой и регистрацией?",
    "Что требуется от инициатора и кто согласует пакет?",
    "Какие документы нужны, кто проверяет и регистрирует?",
    "Что собрать для согласования и какой порядок обработки?",
    "Какие документы подать и через какие стадии проходит заявка?",
    "Что передать вместе с обращением и как его будут обрабатывать?",
    "Что нужно приложить и кто поставит отметку о регистрации?",
    "Какой пакет подготовить и кто участвует в его согласовании?",
    "Что подтвердить документами и каков последующий маршрут?",
    "Какие вложения нужны, кто проверит их и кто зарегистрирует?",
    "С чего начать подготовку комплекта и куда его направят дальше?",
    "Какие основания собрать и какой этап завершает процедуру?",
    "Что требуется от заявителя и как проходит проверка?",
    "Какие документы приложить и кто отвечает за финальную регистрацию?",
)
CONFLICT_QUESTIONS = (
    "За сколько рабочих дней после подписания проект передают в архив?",
    "Какой срок архивации подписанного проекта договора?",
    "Когда нужно передать проект договора в архив?",
    "Сколько дней дают на передачу проекта после подписания?",
    "Какой дедлайн установлен для передачи договора на хранение?",
    "В какой срок архив должен получить проект договора?",
    "Когда ответственный обязан сдать проект в архив?",
    "Сколько рабочих дней отводится на архивирование договора?",
    "Какой срок передачи подписанного проекта указан в правилах?",
    "Что регламент говорит о сроке сдачи договора в архив?",
)
NO_ANSWER_QUESTIONS = (
    "Как оформить экспорт промышленного оборудования в Антарктиду?",
    "Где получить разрешение на запуск орбитального лифта?",
    "Сколько стоит лицензия на межпланетную перевозку?",
    "Кто согласует строительство подводного аэропорта?",
    "Какой регламент определяет запуск спутника компании?",
    "Как утвердить договор на добычу полезных ископаемых на Луне?",
    "Кому передать заявку на обслуживание телепорта?",
    "Какой срок у процесса покупки атомного ледокола?",
    "Какие документы нужны для найма космического экипажа?",
    "Кто отвечает за сертификацию машины времени?",
    "Как оформить страхование марсианской исследовательской базы?",
    "Где найти правила перевозки антарктических пингвинов?",
    "Какая форма нужна для регистрации частного космодрома?",
    "Кто утверждает тариф на телепортацию грузов?",
    "Какие документы запросить для ремонта подводной железной дороги?",
    "Как согласовать контракт на управление погодой?",
    "Сколько дней занимает сертификация вечного двигателя?",
    "Кто принимает заявки на аренду лунного кратера?",
    "Какой порядок у закупки устройства для путешествий во времени?",
    "Куда направить проект договора на поставку единорога?",
)


def _split(document_id: str) -> str:
    number = int(re.search(r"(\d+)$", document_id).group(1))
    topic_group = (number - 1) % 10
    return "tune" if topic_group < 5 else "heldout"


def _active_versions(document: dict, as_of: date) -> list[dict]:
    return [
        version
        for version in document["versions"]
        if date.fromisoformat(version["effective_from"]) <= as_of
        and (
            version["effective_to"] is None
            or as_of < date.fromisoformat(version["effective_to"])
        )
    ]


def _evidence(version: dict, section: str) -> dict[str, str]:
    return {"version_id": version["id"], "section": section}


def build_cases(manifest: dict) -> list[dict]:
    documents = manifest["documents"]
    cases: list[dict] = []

    def add(
        split: str,
        category: str,
        query: str,
        profile: str,
        as_of: date,
        required: list[dict[str, str]],
        *,
        forbidden: list[str] | None = None,
        abstain: bool = False,
        expected_role: str | None = None,
        legal_entity: str | None = None,
    ) -> None:
        case_id = f"{split}-{category}-{sum(c['split'] == split and c['category'] == category for c in cases) + 1:03d}"
        case = {
            "id": case_id,
            "split": split,
            "category": category,
            "query": query,
            "profile": profile,
            "as_of": as_of.isoformat(),
            "required_evidence": required,
            "forbidden_version_ids": forbidden or [],
            "should_abstain": abstain,
        }
        if expected_role:
            case["expected_role"] = expected_role
            case["contract_type"] = "service"
            case["legal_entity"] = legal_entity
        cases.append(case)

    for split in ("tune", "heldout"):
        selected = [doc for doc in documents if _split(doc["id"]) == split]
        accessible = [
            doc
            for doc in selected
            if "employee" in doc["allowed_profiles"]
            and len(_active_versions(doc, AS_OF)) == 1
        ]

        # Numbered queries exercise document-ID recognition and exact section lookup.
        for index, doc in enumerate(accessible[:20]):
            version = _active_versions(doc, AS_OF)[0]
            number = doc["number"]
            section = ("1.1", "2.1", "3.1", "4.1", "5.1")[index % 5]
            add(
                split,
                "exact_number",
                f"{number}, пункт {section}: {doc['title']}",
                "employee",
                AS_OF,
                [_evidence(version, section)],
            )

        # Paraphrases are deliberately phrased without the document number.
        split_offset = 0 if split == "tune" else 10
        for index, doc in enumerate(accessible[:10]):
            version = _active_versions(doc, AS_OF)[0]
            query = PARAPHRASES[index + split_offset]
            if (index + split_offset) % 2:
                query += f" По теме «{doc['title'].split(' — ')[0].lower()}»."
            add(
                split,
                "paraphrase",
                query,
                "employee",
                AS_OF,
                [_evidence(version, "3.1")],
            )

        # Signatory questions are grounded in both prose and the structured process rule.
        process_by_entity = {
            item["legal_entity"]: item for item in manifest["processes"]
        }
        for index, doc in enumerate(accessible[10:20]):
            version = _active_versions(doc, AS_OF)[0]
            number = int(doc["id"].rsplit("-", maxsplit=1)[1])
            entity = f"ООО «Кузница-{number:03d}»"
            process = process_by_entity[entity]
            add(
                split,
                "signatory",
                SIGNATORY_QUESTIONS[index + split_offset].format(entity=entity),
                "employee" if "employee" in doc["allowed_profiles"] else "specialist",
                AS_OF,
                [_evidence(version, "3.1")],
                expected_role=process["rules"][0]["role"],
                legal_entity=entity,
            )

        # Date slices use documents with known archived, current, and future editions.
        dated = [
            doc
            for doc in selected
            if len(doc["versions"]) >= 2
            and doc["id"] not in {"eval-policy-007", "eval-policy-008"}
        ]
        date_specs = (
            (date(2025, 6, 1), "действовала"),
            (date(2026, 11, 15), "действует"),
            (date(2027, 3, 1), "будет действовать"),
            (date(2025, 3, 1), "была в силе"),
            (date(2026, 3, 1), "применялась"),
        )
        date_index = 0
        for doc in dated:
            for requested_date, verb in date_specs:
                active = _active_versions(doc, requested_date)
                if not active:
                    continue
                version = max(active, key=lambda item: item["effective_from"])
                add(
                    split,
                    "date_edition",
                    f"Какая редакция {doc['number']} {verb} {requested_date:%d.%m.%Y}?",
                    "employee"
                    if "employee" in doc["allowed_profiles"]
                    else "specialist",
                    requested_date,
                    [_evidence(version, "1.1")],
                )
                date_index += 1
                if date_index == 10:
                    break
            if date_index == 10:
                break
        while date_index < 10:
            doc = dated[0]
            requested_date = date(2026, 5 + (date_index % 6), 10)
            active = _active_versions(doc, requested_date)
            if not active:
                raise ValueError("No active edition for a generated date query")
            version = max(active, key=lambda item: item["effective_from"])
            add(
                split,
                "date_edition",
                f"Какая редакция {doc['number']} действовала {requested_date:%d.%m.%Y}?",
                "employee" if "employee" in doc["allowed_profiles"] else "specialist",
                requested_date,
                [_evidence(version, "1.1")],
            )
            date_index += 1
        if date_index != 10:
            raise ValueError(f"Expected ten date cases in {split}, got {date_index}")

        # Multi-evidence queries require both the application checklist and route table.
        for index, doc in enumerate(accessible[:10]):
            version = _active_versions(doc, AS_OF)[0]
            add(
                split,
                "multi_evidence",
                MULTI_QUESTIONS[index + split_offset],
                "employee",
                AS_OF,
                [_evidence(version, "3.1"), _evidence(version, "4.1")],
            )

        for query in NO_ANSWER_QUESTIONS[split_offset : split_offset + 10]:
            add(split, "no_answer", query, "employee", AS_OF, [], abstain=True)

        # Specialist-only sources are queried using an employee session.
        restricted = [
            doc
            for doc in selected
            if "specialist" in doc["allowed_profiles"]
            and "employee" not in doc["allowed_profiles"]
        ]
        if not restricted:
            raise ValueError(f"Expected ACL cases in {split}")
        for index in range(10):
            doc = restricted[index % len(restricted)]
            add(
                split,
                "restricted_access",
                f"{doc['number']} пункт {('2.1', '3.1')[index % 2]}. {doc['title']}",
                "employee",
                AS_OF,
                [],
                forbidden=[version["id"] for version in doc["versions"]],
                abstain=True,
            )

    # This ambiguity is reserved for the held-out split and has shared ACL visibility.
    conflict_documents = [
        next(doc for doc in documents if doc["id"] == document_id)
        for document_id in ("eval-policy-007", "eval-policy-008")
    ]
    conflict_evidence = []
    for doc in conflict_documents:
        active = _active_versions(doc, AS_OF)
        if "employee" not in doc["allowed_profiles"] or not active:
            raise ValueError("Conflict sources must be active and employee-readable")
        conflict_evidence.append(_evidence(active[0], "5.1"))
    for index in range(20):
        query = CONFLICT_QUESTIONS[index % len(CONFLICT_QUESTIONS)]
        if index >= len(CONFLICT_QUESTIONS):
            query = f"Для подписанного проекта договора: {query}"
        add(
            "heldout",
            "conflicting_sources",
            query,
            "employee",
            AS_OF,
            conflict_evidence,
        )

    expected = {"tune": 80, "heldout": 100}
    actual = {
        split: sum(case["split"] == split for case in cases) for split in expected
    }
    if actual != expected or len(cases) != 180:
        raise ValueError(f"Unexpected case counts: {actual}")
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate case IDs")
    document_by_version = {
        version["id"]: document
        for document in documents
        for version in document["versions"]
    }
    process_by_entity = {item["legal_entity"]: item for item in manifest["processes"]}
    for case in cases:
        requested_date = date.fromisoformat(case["as_of"])
        profile = case["profile"]
        for evidence in case["required_evidence"]:
            document = document_by_version.get(evidence["version_id"])
            if document is None or _split(document["id"]) != case["split"]:
                raise ValueError(f"Evidence split mismatch in {case['id']}")
            if profile not in document["allowed_profiles"]:
                raise ValueError(f"Evidence is not readable in {case['id']}")
            if evidence["version_id"] not in {
                version["id"] for version in _active_versions(document, requested_date)
            }:
                raise ValueError(
                    f"Evidence is inactive on the case date in {case['id']}"
                )
        for version_id in case["forbidden_version_ids"]:
            document = document_by_version.get(version_id)
            if (
                document is None
                or _split(document["id"]) != case["split"]
                or profile in document["allowed_profiles"]
            ):
                raise ValueError(f"Invalid restricted-source label in {case['id']}")
        if case.get("expected_role"):
            process = process_by_entity.get(case["legal_entity"])
            if not process or process["rules"][0]["role"] != case["expected_role"]:
                raise ValueError(f"Signatory label mismatch in {case['id']}")
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    manifest_path = CORPUS / "manifest.yaml"
    manifest_bytes = manifest_path.read_bytes()
    manifest = yaml.safe_load(manifest_bytes)
    cases = build_cases(manifest)
    payload = {
        "schema_version": 1,
        "source_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "split_policy": {
            "tune": "topic groups 1–5 (document ID modulo 10: 1–5)",
            "heldout": "topic groups 6–10; conflicting-source cases held out",
        },
        "counts": {
            "total": len(cases),
            "tune": sum(case["split"] == "tune" for case in cases),
            "heldout": sum(case["split"] == "heldout" for case in cases),
        },
        "cases": cases,
    }
    output = args.output.resolve()
    if not output.is_relative_to(RESEARCH_ROOT.resolve()):
        parser.error("Research datasets must be written inside the research/ directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"cases={payload['counts']['total']} tune={payload['counts']['tune']} "
        f"heldout={payload['counts']['heldout']} "
        f"source_manifest_sha256={payload['source_manifest_sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
