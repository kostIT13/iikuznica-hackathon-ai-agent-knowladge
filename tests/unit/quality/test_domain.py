import pytest

from ai_kuznica.quality.domain.issues import question_key


@pytest.mark.unit
def test_question_key_normalizes_case_and_punctuation() -> None:
    assert question_key("Где согласовать договор?") == question_key(
        "ГДЕ, СОГЛАСОВАТЬ — ДОГОВОР!"
    )


@pytest.mark.unit
def test_question_key_keeps_different_questions_separate() -> None:
    assert question_key("Кто согласует договор?") != question_key(
        "Кто подписывает договор?"
    )
