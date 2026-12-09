"""Проверка ответа в демо: засчитываем только «имя = ответ»."""
import pytest

from app.demo import same_answer
from app.tutor import FALLBACK_CORRECT


@pytest.mark.parametrize("student,ok", [("x = 70", True), ("y=70", True), ("70", True),
                                         ("2x=70", False), ("x=35=70", False), ("35=70", False)])
def test_equals_only_after_a_name(student, ok):
    assert same_answer(student, "70") is ok


def test_function_value_form():
    assert same_answer("f′(2) = 90", "90") and same_answer("f'(2)=90", "90")


def test_correct_fallback_is_neutral():
    """Вычитка носителя: запасной ответ для верного ученика без похвалы-оценки."""
    assert "жарайсың" not in FALLBACK_CORRECT["kk"]["diagnosis"]
    assert "хорошая работа" not in FALLBACK_CORRECT["ru"]["diagnosis"]
