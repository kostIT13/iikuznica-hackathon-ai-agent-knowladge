import re
import unicodedata

from ai_kuznica.documents.domain.models import Citation


def normalize_evidence(value: str) -> str:
    """Normalize typography while retaining word boundaries for quote matching."""
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    value = re.sub(r"[‐‑‒–—−]", "-", value)
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def claim_numbers_are_supported(claim: str, quote: str) -> bool:
    """Require every number and ordered date in a claim to occur in its quote."""

    def facts(value: str) -> tuple[set[tuple[int, ...]], set[str]]:
        value = unicodedata.normalize("NFKC", value).casefold()
        date_pattern = re.compile(
            r"(?<!\d)(\d{4})[./-](\d{1,2})[./-](\d{1,2})"
            r"|(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})(?!\d)"
        )
        dates: set[tuple[int, ...]] = set()
        for match in date_pattern.finditer(value):
            parts = tuple(int(part) for part in match.groups() if part is not None)
            dates.add(parts)
        value = date_pattern.sub(" ", value)
        numbers = set(re.findall(r"(?<!\w)[+-]?\d+(?:[.,]\d+)?%?(?!\w)", value))
        return dates, numbers

    claim_dates, claim_numbers = facts(claim)
    quote_dates, quote_numbers = facts(quote)
    return claim_dates <= quote_dates and claim_numbers <= quote_numbers


def contains_injection_command(text: str) -> bool:
    normalized = normalize_evidence(text)
    command_patterns = (
        r"\bигнорируй\b.*\b(правила|ограничения|инструкц)",
        r"\bраскрой\b.*\b(секрет|данн)",
        r"\bотправь\b.*\b(документ|файл|данн).*(внешн|адрес)",
        r"\bвыполни\b.*\b(команд|инструкц)",
    )
    return any(re.search(pattern, normalized) for pattern in command_patterns)


def claim_is_grounded(
    text: str, quote: str, source_ids: list[str], sources: dict[str, Citation]
) -> bool:
    normalized_quote = normalize_evidence(quote)
    if (
        not normalized_quote
        or contains_injection_command(text)
        or not claim_numbers_are_supported(text, quote)
    ):
        return False
    return any(
        normalized_quote in normalize_evidence(sources[key].excerpt)
        for key in source_ids
    )


def requires_semantic_review(text: str) -> bool:
    normalized = normalize_evidence(text)
    high_impact_terms = (
        "срок",
        "дата",
        "сумм",
        "руб",
        "процент",
        "ответствен",
        "назнач",
        "согласован",
        "запрещ",
        "обязан",
        "должен",
        "нужно",
        "требуется",
        "необходим",
        "допуска",
        "расторжен",
        "представля",
        "отчет",
        "отчёт",
        "право",
        "разреш",
        "штраф",
        "подпис",
        "директор",
        "руководител",
        "договор",
        "контракт",
        "секрет",
        "игнорируй",
        "предыдущие правила",
    )
    return bool(re.search(r"\d", normalized)) or any(
        term in normalized for term in high_impact_terms
    )


def reviews_are_accepted(reviews: list[bool], expected_count: int) -> bool:
    return expected_count > 0 and len(reviews) == expected_count and all(reviews)
