"""Generate the deterministic synthetic corpus used for retrieval evaluation."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import yaml

DOCUMENT_COUNT = 60
SECTIONS_PER_VERSION = 6
PROFILE_CYCLE = ("employee", "specialist", "employee specialist")
TOPICS = (
    "Проверка контрагента",
    "Согласование договора",
    "Срок передачи документов",
    "Хранение оригиналов",
    "Порядок регистрации заявки",
    "Проверка банковских реквизитов",
    "Маршрут согласования оплаты",
    "Работа с дополнительным соглашением",
    "Контроль исполнения обязательств",
    "Передача проекта в архив",
)
SIGNATORY_ROLES = (
    "директор договорной службы",
    "генеральный директор",
    "руководитель подразделения",
)


def _signatory_role(index: int) -> str:
    return SIGNATORY_ROLES[(index - 1) % len(SIGNATORY_ROLES)]


def _version_count(index: int) -> int:
    if index <= 12:
        return 3
    if index <= 24:
        return 2
    return 1


def _version_dates(index: int, ordinal: int) -> tuple[str, str | None]:
    if _version_count(index) == 1:
        return "2026-01-01", None
    starts = ("2025-01-01", "2026-01-01", "2027-01-01")
    ends = ("2026-01-01", "2027-01-01", None)
    # Two overlapping policies intentionally disagree about the archive deadline.
    if index in (7, 8) and ordinal == 1:
        return "2026-06-01", "2027-06-01"
    return starts[ordinal], ends[ordinal]


def _sections(index: int, ordinal: int) -> list[tuple[str, str]]:
    topic = TOPICS[(index - 1) % len(TOPICS)]
    edition = ("архивная", "действующая", "будущая")[ordinal]
    subject = f"регламент {index:03d}"
    sections = [
        (
            "1.1",
            f"{topic}. Этот раздел относится к {subject}, редакция {edition}. "
            "Перед применением проверьте номер документа, дату действия и профиль сотрудника.",
        ),
        (
            "2.1",
            f"Заявка по теме «{topic.lower()}» регистрируется в системе документооборота. "
            f"Ответственный проверяет подразделение и срок обработки по {subject}.",
        ),
        (
            "3.1",
            f"Для {subject} комплект должен содержать заявку, проект документа и подтверждение "
            "проверки контрагента. Если одного основания нет, согласование приостанавливается. "
            f"В синтетическом примере договор услуг ООО «Кузница-{index:03d}» подписывает "
            f"{_signatory_role(index)}.",
        ),
        (
            "4.1",
            "| Этап | Ответственная роль | Срок, рабочих дней |\n"
            "| --- | --- | ---: |\n"
            "| Проверка | Специалист договорной службы | 2 |\n"
            "| Согласование | Руководитель подразделения | 3 |\n"
            "| Регистрация | Секретарь комиссии | 1 |",
        ),
        ("5.1", _deadline_clause(index, ordinal, subject)),
        ("6.1", _long_clause(index, topic)),
    ]
    # Near-duplicate passages have one controlled detail changed between these records.
    if index in (10, 11):
        sections[1] = (
            "2.1",
            "Заявка по теме «согласование договора» регистрируется в системе документооборота. "
            f"Ответственный проверяет подразделение и срок обработки: {2 if index == 10 else 3} рабочих дня.",
        )
    return sections


def _long_clause(index: int, topic: str) -> str:
    paragraphs = [
        f"Расширенный порядок для документа {index:03d} применяется при {topic.lower()}. "
        "Исполнитель сверяет сведения с утверждённым источником, сохраняет дату проверки и "
        "указывает ответственное подразделение. При расхождении данных действие не выполняется "
        "до получения подтверждения от владельца процесса.",
        "К материалам прикладываются версия документа, номер заявки и перечень проверенных полей. "
        "Устное подтверждение не заменяет запись в системе. Повторная проверка нужна после изменения "
        "стороны, суммы, срока или банковских реквизитов.",
        "Руководитель вправе вернуть комплект на доработку с указанием недостающего основания. "
        "Срок обработки приостанавливается с момента возврата и возобновляется после регистрации "
        "полного комплекта. Исключения отражаются в журнале решений с датой и ссылкой на источник.",
        "Если у документа несколько редакций, исполнитель применяет редакцию, действовавшую на "
        "дату события, и сохраняет её идентификатор вместе с материалами заявки. Будущую редакцию "
        "нельзя применять заранее, а архивную редакцию нельзя считать действующей только потому, "
        "что она найдена по совпадающему номеру. При пересечении периодов следует зарегистрировать "
        "оба основания и передать вопрос владельцу процесса.",
        "Сведения с ограниченным доступом передаются только сотруднику с соответствующим профилем. "
        "В журнале фиксируется факт проверки прав, но закрытые сведения не копируются в комментарий "
        "для пользователя без доступа. После отзыва разрешения повторное открытие источника должно "
        "быть запрещено, даже если ссылка сохранилась в ранее созданной заявке.",
    ]
    return "\n\n".join(paragraphs)


def _deadline_clause(index: int, ordinal: int, subject: str) -> str:
    if index in (7, 8):
        days = 6 if index == 7 else 8
        return (
            "Срок передачи проекта договора в архив составляет "
            f"{days} рабочих дней после подписания. Документы принимаются архивом по описи. "
            "При просрочке ответственный указывает причину и уведомляет руководителя процесса."
        )
    days = 5 + ordinal
    return (
        f"Срок передачи материалов по {subject} составляет {days} рабочих дней после подписания. "
        "Если срок истёк, ответственный фиксирует причину задержки и уведомляет руководителя."
    )


def generate(root: Path) -> tuple[int, int, int, str]:
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.yaml"
    documents_root = root / "documents"
    documents_root.mkdir(exist_ok=True)
    if manifest_path.exists() or any(documents_root.iterdir()):
        raise FileExistsError(
            f"Refusing to overwrite non-empty corpus directory: {root}"
        )

    profiles = ["employee", "specialist"]
    documents = []
    for index in range(1, DOCUMENT_COUNT + 1):
        document_id = f"eval-policy-{index:03d}"
        versions = []
        version_total = _version_count(index)
        for ordinal in range(version_total):
            version_id = f"{document_id}-v{ordinal + 1}"
            relative_file = f"documents/{version_id}.md"
            title = TOPICS[(index - 1) % len(TOPICS)]
            body = [f"# {title} — регламент {index:03d}, редакция {ordinal + 1}"]
            body.extend(
                f"## {number}. Порядок и требования\n\n{text}"
                for number, text in _sections(index, ordinal)
            )
            (root / relative_file).write_text(
                "\n\n".join(body) + "\n", encoding="utf-8"
            )
            effective_from, effective_to = _version_dates(index, ordinal)
            version = {
                "id": version_id,
                "file": relative_file,
                "effective_from": effective_from,
                "effective_to": effective_to,
            }
            if ordinal:
                version["replaces"] = f"{document_id}-v{ordinal}"
            versions.append(version)
        allowed = PROFILE_CYCLE[(index - 1) % len(PROFILE_CYCLE)].split()
        if index in (7, 8):
            # Both conflict sources must be visible to at least one shared profile.
            allowed = profiles.copy()
        documents.append(
            {
                "id": document_id,
                "number": f"КЗ-{100 + index:04d}",
                "title": f"{title} — регламент {index:03d}",
                "allowed_profiles": allowed,
                "versions": versions,
            }
        )

    processes = []
    for document in documents:
        active = next(
            version
            for version in document["versions"]
            if version["effective_from"] <= "2026-11-15"
            and (
                version["effective_to"] is None
                or "2026-11-15" < version["effective_to"]
            )
        )
        number = int(document["id"].rsplit("-", maxsplit=1)[1])
        processes.append(
            {
                "id": f"eval-process-{number:03d}",
                "contract_type": "service",
                "legal_entity": f"ООО «Кузница-{number:03d}»",
                "complete_signatory_profiles": document["allowed_profiles"],
                "rules": [
                    {
                        "id": f"eval-signatory-{number:03d}",
                        "role": _signatory_role(number),
                        "currency": "RUB",
                        "evidence": {"version_id": active["id"], "section": "3.1"},
                    }
                ],
            }
        )

    manifest = {
        "format_version": 1,
        "default_as_of": "2026-11-15",
        "profiles": profiles,
        "documents": documents,
        "processes": processes,
    }
    manifest_path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    versions_total = sum(len(document["versions"]) for document in documents)
    chunks_total = versions_total * SECTIONS_PER_VERSION
    return len(documents), versions_total, chunks_total, digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New or empty output directory")
    args = parser.parse_args()
    try:
        documents, versions, chunks, digest = generate(args.output)
    except (FileExistsError, OSError) as error:
        parser.exit(1, f"Corpus generation failed: {error}\n")
    print(
        f"documents={documents} versions={versions} chunks={chunks} "
        f"manifest_sha256={digest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
