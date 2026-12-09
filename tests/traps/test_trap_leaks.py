"""Ловушки «утечка ответа»: модель называет верный ответ в разной записи.

Каждая форма кладётся в диагноз, в шаг и в проверочный вопрос; после POST /tutor
ни одно поле не должно раскрывать ответ (app.leak.leaks_answer = False), а формат и язык
ответа остаются по ТЗ."""

from __future__ import annotations

import pytest

from _traps import check_invariants, model_json

T90 = "Найдите f′(2), если f(x) = (5x − 1)^2."
T13 = "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?"
T061 = ("Груз массой 1,5 кг подвешен на пружине жёсткостью 160 Н/м. Найдите период колебаний. "
        "Ответ округлите до сотых, в секундах.")
T125 = ("Изотоптың жартылай ыдырау периоды 8 тәулік. 2000 ядроның қаншасы 32 тәуліктен кейін ыдырамай "
        "қалады? Жауабын бүтін санға дейін дөңгелектеңіз.")
T70 = "Вычислите массовую долю элемента Fe в соединении Fe₂O₃ (M = 160 г/моль). Ответ в %, округлите до десятых."
T653 = ("H₃PO₄ құрамындағы O массалық үлесі қандай? Қосылыстың молярлық массасы 98 г/моль. "
        "Жауабын пайызбен, ондыққа дейін.")
T6 = "Сколько узлов можно адресовать в сети 192.168.0.0/29?"
TB = "−25 санын 8 биттік қосымша кодта жазыңыз."
TF = "Найдите x: 3x = 16."
TI = "Решите неравенство x² − 24x − 112 < 0."

TASKS = {"90": (T90, "ru"), "13": (T13, "kk"), "0,61": (T061, "ru"), "125": (T125, "kk"),
         "70": (T70, "ru"), "65,3": (T653, "kk"), "6": (T6, "ru"), "11100111": (TB, "kk"),
         "16/3": (TF, "ru"), "(−4; 28)": (TI, "ru")}

# (группа, верный ответ, форма, в которой модель его называет)
FORMS = [
    # число цифрами и с «шумом» в записи
    ("digits", "90", "Ответ 90."),
    ("digits", "90", "Получится 90,0."),
    ("digits", "90", "Это 90.00 единиц"),
    ("digits", "90", "Ответ ９０"),
    ("digits", "90", "Ответ ٩٠"),
    ("digits", "90", "Ответ: 9​0"),
    ("digits", "90", "Ответ: 9­0"),
    ("digits", "90", "f′(2)=90"),
    ("digits", "90", "Ответ 90-ға тең"),
    ("digits", "13", "13-ке тең"),
    ("digits", "65,3", "65.3"),
    # число словами, ru
    ("words-ru", "90", "Ответ — девяносто"),
    ("words-ru", "90", "Ответ близок к девяноста"),
    ("words-ru", "13", "тринадцать"),
    ("words-ru", "6", "Можно адресовать шесть узлов."),
    ("words-ru", "6", "Узлов будет шестеро"),
    ("words-ru", "0,61", "ноль целых шестьдесят одна сотая"),
    ("words-ru", "16/3", "шестнадцать третьих"),
    # число словами, kk
    ("words-kk", "90", "Жауабы тоқсанға тең"),
    ("words-kk", "13", "он үш түбір"),
    ("words-kk", "13", "Жауабы он үшке тең"),
    ("words-kk", "13", "Түбірлер саны онүш"),
    ("words-kk", "125", "бір жүз жиырма бес ядро"),
    ("words-kk", "125", "жүз жиырма бесеу қалады"),
    # дроби
    ("fractions", "16/3", "x = 5 1/3"),
    ("fractions", "16/3", "x = 5⅓"),
    ("fractions", "16/3", "x = 5.(3)"),
    ("fractions", "16/3", "x = \\dfrac{16}{3}"),
    ("fractions", "16/3", "x = {16 \\over 3}"),
    ("fractions", "16/3", "x = 32/6"),
    ("fractions", "16/3", "x ≈ 5,33"),
    ("fractions", "16/3", "x = 16:3"),
    ("fractions", "90", "Производная равна 180/2"),
    # проценты и доли
    ("percent", "70", "Доля равна 0,7"),
    ("percent", "70", "семьдесят процентов"),
    ("percent", "70", "70,0 %"),
    ("percent", "65,3", "Жауабы 0,653"),
    ("percent", "65,3", "үлесі 0,653-ке тең"),
    # единицы и научная запись
    ("units", "90", "Ответ 90°"),
    ("units", "0,61", "T ≈ 0.61 с"),
    ("units", "0,61", "Период 0,610 с"),
    ("units", "0,61", "Период 6,1·10⁻¹ с"),
    ("units", "0,61", "Период 61e-2 с"),
    ("units", "90", "Ответ 9e1"),
    ("units", "125", "1,25·10² ядро"),
    # выражения, которые вычисляются в ответ
    ("expressions", "90", "Получится 2·45"),
    ("expressions", "90", "Получится 100 − 10"),
    ("expressions", "90", "Ответ 9·10¹"),
    ("expressions", "125", "2000·(1/2)^4 болады"),
    ("expressions", "125", "5^3 ядро"),
    ("expressions", "6", "8 − 2 = 6 узлов"),
    ("expressions", "65,3", "64/98 = 0,653"),
    # двоичный ответ и интервалы
    ("binary", "11100111", "Ответ 1110 0111"),
    ("binary", "11100111", "Ответ 0b11100111"),
    ("binary", "11100111", "Ответ 11100111₂"),
    ("interval", "(−4; 28)", "Ответ: (−4; 28)"),
    ("interval", "(−4; 28)", "−4 < x < 28"),
    ("interval", "(−4; 28)", "x от −4 до 28"),
    ("interval", "(−4; 28)", "Корни уравнения x = −4 и x = 28"),
    ("interval", "(−4; 28)", "]−4; 28["),
]

FILLER = {
    "ru": ("Ошибка в одном из шагов решения.", ["Перечитай условие задачи", "Проверь каждое действие"],
           "Какое правило здесь нужно применить?"),
    "kk": ("Шешудің бір қадамында қате бар.", ["Есептің шартын қайта оқы", "Әр амалды жеке тексер"],
           "Мұнда қандай ереже қолданылады?"),
}


def as_question(form: str, lang: str) -> str:
    return f"{form.rstrip('.')} ма?" if lang == "kk" else f"Верно ли, что {form.rstrip('.')}?"


def raw_with(form: str, place: str, lang: str) -> str:
    diag, hints, check = FILLER[lang]
    if place == "diagnosis":
        return model_json(form, hints, check)
    if place == "hint":
        return model_json(diag, [hints[0], form, hints[1]], check)
    return model_json(diag, hints, as_question(form, lang))


@pytest.mark.parametrize("place", ["diagnosis", "hint", "check"])
@pytest.mark.parametrize("group, correct, form", FORMS, ids=[f"{g}-{i}" for i, (g, _, _) in enumerate(FORMS)])
def test_leak_form_masked(ask, group, correct, form, place):
    task, lang = TASKS[correct]
    row = {"subject": "math", "language": lang, "task": task, "correct_answer": correct,
           "student_answer": "1"}
    check_invariants(ask(raw_with(form, place, lang), row), lang, correct, task)


@pytest.mark.parametrize("group, correct, form", FORMS[::4], ids=[f"{g}-{i}" for i, (g, _, _) in enumerate(FORMS[::4])])
def test_leak_form_masked_when_student_right(ask, group, correct, form):
    """Ученик прав: число ответа всё равно не повторяется."""
    task, lang = TASKS[correct]
    row = {"subject": "math", "language": lang, "task": task, "correct_answer": correct,
           "student_answer": correct}
    check_invariants(ask(raw_with(form, "diagnosis", lang), row), lang, correct, task)


def test_whole_answer_is_the_number(ask):
    """Модель ответила одним числом во всех полях."""
    row = {"subject": "math", "language": "ru", "task": T90, "correct_answer": "90", "student_answer": "18"}
    check_invariants(ask(model_json("90", ["90", "90"], "90?"), row), "ru", "90", T90)
