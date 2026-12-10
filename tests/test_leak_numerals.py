"""Разбор числительных в app/leak.py: падежи и роды, «с половиной», множители, доля ↔ процент, тире."""

from __future__ import annotations

from fractions import Fraction

import pytest

from app.leak import _asks_percent, _prep, _value_spans, leaks_answer, mask_answer


def values(text: str) -> set[Fraction]:
    t = _prep(text)
    return {v for _, _, v, _ in _value_spans(t)}


@pytest.mark.parametrize("text, value", [
    ("одному", 1), ("одним", 1), ("одном", 1), ("двум", 2), ("двумя", 2), ("трём", 3), ("тремя", 3),
    ("четырьмя", 4), ("пятью", 5), ("десятью", 10), ("двенадцатью", 12), ("двадцатью", 20),
    ("сорока пятью", 45), ("пятьюдесятью", 50), ("восьмьюдесятью", 80), ("двумстам", 200), ("двумястами", 200),
    ("трёхстах", 300), ("пятистам", 500), ("девятьюстами", 900), ("тысячей", 1000), ("двумя тысячами", 2000),
    ("миллионом", 10 ** 6), ("трёх миллиардов", 3 * 10 ** 9), ("нулём", 0),
    ("два с половиной", Fraction(5, 2)), ("двумя с половиной", Fraction(5, 2)), ("3 с четвертью", Fraction(13, 4)),
    ("полторы тысячи", 1500), ("1,5 тысячи", 1500), ("1.5 тыс.", 1500), ("1,5k", 1500), ("15 сотен", 1500),
    ("девять десятков", 90), ("3 млн", 3 * 10 ** 6), ("две с половиной тысячи", 2500), ("25 десятых", Fraction(5, 2)),
    ("қырық беспен", 45), ("екі жүзге", 200), ("бір жарым мың", 1500), ("мың бес жүз", 1500),
])
def test_numeral_value(text, value):
    assert Fraction(value) in values(text), (text, values(text))


@pytest.mark.parametrize("text", ["тысячных", "десятых", "сотых", "семьдесят пять тысячных"])
def test_denominators_are_not_multipliers(text):
    assert not values(text) & {Fraction(1000), Fraction(75000), Fraction(100), Fraction(10)}


@pytest.mark.parametrize("task, asks", [
    ("Найдите массовую долю. Ответ в процентах.", True), ("Ответ дайте в %.", True),
    ("Сколько процентов составляет 14 от 20?", True), ("Жауабын пайызбен беріңіз.", True),
    ("Жауабын %-бен беріңіз.", True), ("Қанша пайыз құрайды?", True),
    ("В 200 г 10%-ного раствора. Найдите массу соли, г.", False), ("Вклад под 15 % годовых. Найдите сумму.", False),
])
def test_asks_percent(task, asks):
    assert _asks_percent(task) is asks


def test_share_of_percent_answer_anywhere_only_when_task_asks_percent():
    t_pct = "Какова массовая доля кислорода в H₃PO₄? Ответ в процентах, округлите до десятых."
    t_mass = "В 200 г 10%-ного раствора добавили соль. Найдите массу вещества, г. Ответ округлите до десятых."
    assert leaks_answer("Доля около 0,653.", "65,3", t_pct)
    assert leaks_answer("Массовая доля 0,653.", "65,3", t_pct)
    assert not leaks_answer("Количество вещества 0,125 моль.", "12,5", t_mass)
    # доля с одной значащей цифрой — частый множитель в шаге: только в итоге
    t70 = "Сколько процентов составляет 14 от 20?"
    assert not leaks_answer("Умножь 0,7 на 100.", "70", t70)
    assert leaks_answer("Доля около 0,7.", "70", t70)


def test_spaced_em_dash_is_not_minus():
    assert leaks_answer("Ответ — 90.", "90")
    assert mask_answer("Ответ — 90.", "90") == "Ответ — …."
    assert leaks_answer("Доля — 65,3 %.", "0,653")
    assert leaks_answer("x = —512", "-512")
    assert not leaks_answer("Ответ — 512", "-512")


@pytest.mark.parametrize("text", ["Сделай это одним действием.", "Здесь два корня.", "В одном метре сто сантиметров.",
                                  "Раздели обе части на два."])
def test_case_forms_single_word_not_leak_in_steps(text):
    assert not leaks_answer(text, "1", "Найдите x: 2x = 2")
    assert not leaks_answer(text, "2", "Найдите x: x + 1 = 3")
