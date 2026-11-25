import re
from decimal import Decimal, localcontext

INTENT = re.compile(
    r"\b(?:кто\s+(?:подпис\w*|ставит\s+подпис\w*|должен\s+поставить\s+подпис\w*)"
    r"|подписант\w*|чья\s+подпис\w*|чью\s+подпис\w*|кому\s+нужн\w*\s+подпис\w*)\b",
    re.IGNORECASE,
)
AGENCY = re.compile(r"\bагентск\w*\s+договор\w*\b", re.IGNORECASE)
ENTITY = re.compile(r'\bООО\s*[«"“„]([^»"“”]+)[»"“”]', re.IGNORECASE)
NUMBER = r"(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)(?:[,.][0-9]{1,2})?"
AMOUNT_IN_QUESTION = re.compile(
    r"(?<![\w.,])([+\-−]?[ \t]*[0-9][0-9 \u00a0\u202f,.]*\s*(?:млн|тыс\.?)?)"
    r"\s*(?:₽|руб(?:лей|ля|ль)?\.?(?!\w))",
    re.IGNORECASE,
)
AMOUNT_VALUE = re.compile(
    rf"({NUMBER})\s*(млн|тыс\.?)?(?:\s*(?:₽|руб(?:лей|ля|ль)?\.?))?",
    re.IGNORECASE,
)


def question_entity(text: str) -> str | None:
    if not INTENT.search(text) or not AGENCY.search(text):
        return None
    names = {match[1].strip().lower() for match in ENTITY.finditer(text)}
    if len(names) != 1 or "" in names:
        return None
    name = ENTITY.search(text)[1].strip()
    return f"ООО «{name}»" if len(name) <= 240 else None


def amount_from_question(text: str) -> Decimal | None:
    values = list(AMOUNT_IN_QUESTION.finditer(text))
    return clarification_amount(values[0][1]) if len(values) == 1 else None


def clarification_amount(value: str) -> Decimal | None:
    match = AMOUNT_VALUE.fullmatch(value.strip())
    return _parse_amount(match) if match else None


def _parse_amount(match: re.Match[str]) -> Decimal | None:
    number = re.sub(r"[ \u00a0\u202f]", "", match[1]).replace(",", ".")
    if len(number.split(".")[0]) > 22:
        return None
    unit = (match[2] or "").lower()
    multiplier = 1_000_000 if unit == "млн" else 1_000 if unit else 1
    with localcontext() as context:
        context.prec = 32
        amount = (Decimal(number) * multiplier).quantize(Decimal("0.01"))
    return amount if amount < Decimal("1e21") else None
