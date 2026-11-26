import re

_PART_BOUNDARY = re.compile(
    r"\s*(?:[?;]+\s*|,?\s+и\s+(?=(?:кто|что|какой|какая|какие|какое|где|когда|как|сколько|нужно\s+ли|можно\s+ли)\b))",
    re.IGNORECASE,
)


def decompose_question(text: str, *, max_parts: int = 3) -> tuple[str, ...]:
    """Split only explicit question boundaries, avoiding broad LLM-style inference."""
    if max_parts < 2:
        return (text.strip(),)
    parts = tuple(part.strip(" ,;?.\t\n") for part in _PART_BOUNDARY.split(text))
    parts = tuple(part for part in parts if part)
    if len(parts) < 2 or len(parts) > max_parts:
        return (text.strip(),)
    return parts
