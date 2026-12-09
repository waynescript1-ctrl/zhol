"""Вычислимое выражение, значение которого — верный ответ: «Посчитай 4 - 7» при ответе −3."""

import pytest

from app.leak import _eval_expr, leaks_answer, mask_answer
from app.tutor import _hollow

TASK = "Решите x + 7 = 4"


@pytest.mark.parametrize("text", [
    "Посчитай 4 - 7",
    "x = 4-7",
    "Перенеси 7 вправо: x = 4 − 7",
    "Сколько будет 4 - 7?",
    "Посчитай 4 - 7.",
    "4 - 7 = ?",
    "Вычисли (4 - 7), это и есть x",
    "Есепте: 4 - 7",
    "x-ті тап: 4 - 7",
])
def test_expression_equal_to_answer_leaks(text):
    assert leaks_answer(text, "-3", TASK)


def test_reducible_fraction_leaks_even_when_answer_is_in_task():
    task = "Автомобиль проехал 100 м за 10 с. Найдите скорость в м/с."
    assert leaks_answer("100/10", "10 м/с", task)
    assert leaks_answer("Раздели: 100/10", "10", task)


def test_other_operators():
    assert leaks_answer("Посчитай 7 · 8", "56", "Сколько стоят 7 тетрадей?")
    assert leaks_answer("Вычисли 2^5", "32", "Сколько подмножеств у множества из пяти элементов?")
    assert leaks_answer("Найди 3/4 + 3/4", "1,5", "Сложите дроби.")


@pytest.mark.parametrize("text", [
    "Перенеси 7 в правую часть",       # нет выражения
    "Посчитай 4 + 7",                  # другое значение
    "Найди 4 + 5",                     # другое значение
    "Подставь 4 - 7 в уравнение и проверь",   # промежуточная величина в середине фразы
    "Вычисли (4 - 7) и сравни с 11",
])
def test_no_false_alarm(text):
    assert not leaks_answer(text, "-3", TASK)


def test_expression_from_task_is_not_leak():
    assert not leaks_answer("Вычисли 7*8 по таблице умножения", "56", "Вычислите 7*8")
    assert not leaks_answer("Вычисли 7 · 8 по таблице умножения", "56", "Вычислите 7*8")
    assert not leaks_answer("Посчитай 6 + 7", "13", "Вычислите 6 + 7")


def test_small_integer_answer_not_flagged():
    assert not leaks_answer("Посчитай 5 - 3", "2", "Чему равен x, если x + 3 = 5?")
    assert not leaks_answer("Посчитай 3 - 2", "1", "Решите x + 2 = 3")


def test_student_expression_not_leak():
    assert not leaks_answer("Ты записал 4-7.", "-3", TASK, student_answer="4-7")
    assert leaks_answer("Ты записал 4-7.", "-3", TASK)


def test_irreducible_fraction_is_plain_number_rule():
    # «3/4» при ответе 0,75 из условия — это само число, не выражение: прежнее правило для чисел из условия
    assert not leaks_answer("Дробь 3/4 переведи в десятичную", "0,75", "Переведите 3/4 в десятичную дробь")


def test_mask_and_hollow():
    masked = mask_answer("Посчитай 4 - 7", "-3", TASK)
    assert masked == "Посчитай …" and _hollow("Посчитай 4 - 7", masked)
    masked = mask_answer("Перенеси 7 вправо: x = 4 − 7", "-3", TASK)
    assert masked == "Перенеси 7 вправо: x = …" and _hollow("Перенеси 7 вправо: x = 4 − 7", masked)
    assert mask_answer("Вычисли (4 - 7), это и есть x", "-3", TASK) == "Вычисли …, это и есть x"


def test_safe_evaluator_limits():
    assert _eval_expr("2^10") == 1024
    assert _eval_expr("2^100") is None               # степень ограничена
    assert _eval_expr("1/0") is None
    assert _eval_expr("2+") is None
    assert _eval_expr("(1+2") is None
    assert _eval_expr("+".join(["1"] * 50)) is None  # длина ограничена
