import re

from ai_kuznica.agent.routing.intent import RoutedIntent
from ai_kuznica.agent.routing.signatory_input import INTENT

EDITION = re.compile(
    r"\b(?:какая|какой|какое|действующ\w*|актуальн\w*)\b.*"
    r"\b(?:редакц\w*|регламент\w*|приказ\w*)\b"
    r"|\b(?:редакц\w*|регламент\w*|приказ\w*)\b.*\bдейству\w*\b",
    re.IGNORECASE,
)
STAGE_QUERY = re.compile(
    r"\b(?:ответствен\w*|отвеча\w*|вед[её]т)\b.*\bэтап\w*\b"
    r"|\bэтап\w*\b.*\bответствен\w*\b"
    r"|\bкто\b.*\b(?:приемк\w*|согласован\w*|провер\w*|назначен\w*)\b"
    r"|\bкто\b.*\b(?:отвеча\w*|выполня\w*|организу\w*)\b",
    re.IGNORECASE,
)


def classify_intent(text: str, *, has_legal_entity: bool) -> RoutedIntent:
    if has_legal_entity or INTENT.search(text):
        return "signatory"
    if EDITION.search(text):
        return "edition"
    if STAGE_QUERY.search(text):
        return "stage"
    return "passages"
