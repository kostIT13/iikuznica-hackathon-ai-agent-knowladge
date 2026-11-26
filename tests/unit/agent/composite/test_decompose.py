from ai_kuznica.agent.composite.decompose import decompose_question


def test_splits_explicit_coordinated_questions():
    assert decompose_question(
        "Кто подписывает агентский договор и какие приложения нужны?"
    ) == (
        "Кто подписывает агентский договор",
        "какие приложения нужны",
    )


def test_splits_questions_separated_by_punctuation():
    assert decompose_question("Кто подписывает договор? Какие документы нужны?") == (
        "Кто подписывает договор",
        "Какие документы нужны",
    )


def test_keeps_query_together_when_part_limit_is_exceeded():
    question = "Кто подписывает? Какие приложения? Где хранить? Что приложить?"
    assert decompose_question(question) == (question,)


def test_does_not_split_non_question_conjunction():
    question = "Найди требования к договору и приложению"
    assert decompose_question(question) == (question,)
