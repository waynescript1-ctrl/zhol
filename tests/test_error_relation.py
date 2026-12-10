from app.error_relation import relation
from app.tutor import user_message


def row(s, c, task=""):
    return {"student_answer": s, "correct_answer": c, "task": task, "language": "ru", "subject": "math"}


def test_relations():
    assert relation(row("12", "12"), True) == "Проверка: ответ ученика верный."
    assert "знаком" in relation(row("-5", "5"), False)
    assert "в 100 раз больше" in relation(row("1200", "12"), False)
    assert "обратная" in relation(row("0,25", "4"), False)
    assert "в 3 раза больше" in relation(row("24", "8"), False)
    assert "из условия" in relation(row("50", "161", "давление 50 кПа"), False)
    assert "округления" in relation(row("8,1", "8,3"), False)
    assert relation(row("x = 5", "7"), False) == "Проверка: ответ ученика неверный."


def test_line_only_when_enabled(monkeypatch):
    r = row("24", "8")
    monkeypatch.delenv("TUTOR_ANALYSIS", raising=False)
    assert "Проверка" not in user_message(r)
    monkeypatch.setenv("TUTOR_ANALYSIS", "1")
    assert user_message(r).endswith("лишний множитель.")
