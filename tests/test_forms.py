from bot.cogs.applications import Applications


def test_questions_are_split_and_trimmed():
    raw = " Имя и возраст | Опыт в RP | Почему к нам "
    assert Applications.parse_questions(raw) == ["Имя и возраст", "Опыт в RP", "Почему к нам"]


def test_empty_questions_are_dropped():
    assert Applications.parse_questions("| вопрос |  | ещё |") == ["вопрос", "ещё"]


def test_no_question_at_all():
    assert Applications.parse_questions("   |   ") == []
