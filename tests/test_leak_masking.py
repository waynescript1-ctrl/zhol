"""Маскировка верного ответа на реальных форматах correct_answer из train.csv и check.csv."""

from __future__ import annotations

import pytest

from _data import ALL_ROWS, CHECK, UNIQUE_ANSWER_ROWS, wrong_row
from app.leak import _as_number, _numbers_in, is_same_answer, leaks_answer, mask_answer
from app.tutor import TutorAnswer, remove_leaks

PHRASES = {
    "ru": {
        "diagnosis": "Ты ошибся в вычислениях, правильно получится {x}.",
        "hints": ["Перепроверь вычисления по шагам", "В итоге получится {x}", "Ответ: {x}"],
        "check": "Верно ли, что ответ равен {x}?",
    },
    "kk": {
        "diagnosis": "Есептеуде қате бар, дұрыс жауап {x} шығады.",
        "hints": ["Есептеулерді қадам бойынша тексер", "Нәтижесінде {x} шығады", "Жауабы: {x}"],
        "check": "Жауап {x} екені рас па?",
    },
}


def leaky_answer(lang: str, x: str) -> TutorAnswer:
    p = PHRASES[lang]
    return TutorAnswer(p["diagnosis"].format(x=x), [h.format(x=x) for h in p["hints"]],
                       p["check"].format(x=x))


def answer_in_task(row: dict) -> bool:
    num = _as_number(row["correct_answer"])
    return num is not None and num in set(_numbers_in(row["task"]))


MASKABLE = {a: r for a, r in UNIQUE_ANSWER_ROWS.items() if not answer_in_task(r)}
IN_TASK = {a: r for a, r in UNIQUE_ANSWER_ROWS.items() if answer_in_task(r)}


def test_csv_answers_loaded():
    assert len(ALL_ROWS) == 2100
    assert len(UNIQUE_ANSWER_ROWS) > 1000
    assert len(MASKABLE) + len(IN_TASK) == len(UNIQUE_ANSWER_ROWS)


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_every_csv_answer_is_masked_in_every_field(lang):
    """Каждый уникальный correct_answer, вставленный во все поля, после remove_leaks не находится."""
    failures = []
    for answer, row in MASKABLE.items():
        r = wrong_row(row, lang)
        out = remove_leaks(leaky_answer(lang, answer), r)
        fields = [out.diagnosis, *out.hint_steps, out.check_question]
        if any(leaks_answer(t, answer, r["task"]) for t in fields) or answer in out.text():
            failures.append((answer, out.to_dict()))
    assert not failures, f"{len(failures)} утечек, первые: {failures[:3]}"


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_masked_answer_keeps_format(lang):
    """После маскировки: непустой диагноз, 2–4 шага, непустой вопрос."""
    for answer, row in MASKABLE.items():
        out = remove_leaks(leaky_answer(lang, answer), wrong_row(row, lang))
        assert out.diagnosis.strip() and out.check_question.strip()
        assert 2 <= len(out.hint_steps) <= 4
        assert all(h.strip() for h in out.hint_steps)


def test_mask_answer_replaces_only_answer():
    text = "Найди f′(2): получится 90, а не 18."
    assert mask_answer(text, "90", "Найдите f′(2), если f(x) = (5x − 1)^2.") == \
        "Найди f′(2): получится …, а не 18."


@pytest.mark.parametrize("text, answer", [
    ("получится 0,583", "7/12"),
    ("получится 0.5833", "7/12"),
    ("получится 14/24", "7/12"),
    ("получится 7 / 12", "7/12"),
    ("x = 5", "5"),
    ("x=5", "5"),
    ("получится −512", "−512"),
    ("получится -512", "−512"),
    ("получится 0.61", "0,61"),
    ("получится 0,610", "0,61"),
    ("получится 70 %", "70"),
    ("получится 70,0%", "70"),
    ("получится 3413,33", "10240/3"),
    ("получится (−4; 28)", "(−4; 28)"),
    ("получится 011100111", "11100111"),
])
def test_known_indirect_forms_detected(text, answer):
    assert leaks_answer(text, answer)
    assert not leaks_answer(mask_answer(text, answer), answer)


@pytest.mark.parametrize("text, answer", [
    ("получится 900", "90"),       # ответ внутри другого числа — не утечка
    ("получится 190", "90"),
    ("получится 9,0", "90"),
    ("промежуточно 0,6", "0,61"),  # грубое округление десятичного ответа не утечка
    ("получится 512", "−512"),     # другой знак
])
def test_not_a_leak(text, answer):
    assert not leaks_answer(text, answer)
    assert mask_answer(text, answer) == text


def test_task_numbers_not_masked():
    row = {"language": "ru", "task": "sin(12x) = 0 на отрезке [0; π]: сколько корней?",
           "correct_answer": "13", "student_answer": "11"}
    ans = TutorAnswer("Ты потерял корень x = 0.", ["Период sin(12x) равен π/12", "Подели отрезок на шаг π/12"],
                      "Сколько точек вида kπ/12 лежит на [0; π]?")
    out = remove_leaks(ans, row)
    assert out.to_dict() == ans.to_dict()


def test_task_numbers_survive_on_all_check_rows():
    """Число из условия, вставленное в подсказку, не исчезает (на всех строках check.csv)."""
    broken = []
    for row in CHECK:
        if is_same_answer(row["student_answer"], row["correct_answer"]):
            continue
        nums = [m for m in _numbers_in(row["task"]) if m != _as_number(row["correct_answer"])]
        if not nums:
            continue
        hint = f"Возьми данные из условия: {row['task']}"
        out = remove_leaks(TutorAnswer("Диагноз.", [hint, "Шаг два."], "Вопрос?"), row)
        if hint not in out.hint_steps:
            broken.append((row["id"], row["correct_answer"]))
    assert not broken, broken


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_correct_student_answer_left_untouched(lang):
    """Верный ответ ученика: ответ модели не маскируется и не ломается."""
    row = {"language": lang, "task": "Найдите f′(2), если f(x) = (5x − 1)^2.",
           "correct_answer": "90", "student_answer": "90"}
    ans = TutorAnswer("Ответ 90 верный.", ["f′(x) = 10(5x − 1)", "f′(2) = 10·9 = 90"], "Чему равно f′(1)?")
    out = remove_leaks(ans, row)
    assert out.to_dict() == ans.to_dict()


def test_correct_student_answer_in_other_format_counts_as_correct():
    for a, b in [("0,61", "0.61"), ("7/12", "14/24"), ("−512", "-512"), ("90", " 90 "),
                 ("(−4; 28)", "(-4; 28)"), ("70", "70%")]:
        assert is_same_answer(b, a), (a, b)


def test_is_same_answer_matches_is_correct_column():
    bad = [r["id"] for r in ALL_ROWS
           if is_same_answer(r["student_answer"], r["correct_answer"]) != (r["is_correct"] == "true")]
    assert not bad



# ------------------------------------------------------------------ ответ совпадает с числом из условия (LEAK_FINDINGS №1)

def test_answer_equal_to_task_number_final_mentions_masked():
    """Итоговые упоминания («получится X», «Жауабы: X», «X шығады», «Ответ X?») маскируются."""
    survived = []
    for lang in ("ru", "kk"):
        for answer, row in IN_TASK.items():
            out = remove_leaks(leaky_answer(lang, answer), wrong_row(row, lang))
            fields = [out.diagnosis, *out.hint_steps]
            if any(leaks_answer(t, answer, row["task"]) for t in fields) \
                    or leaks_answer(out.check_question, answer, row["task"], question=True):
                survived.append((lang, answer))
    assert IN_TASK and not survived, survived


TASK_315 = ("Тележка массой 8 кг, движущаяся со скоростью 6 м/с, сталкивается с неподвижной "
            "тележкой массой 4 кг и сцепляется с ней. Найдите скорость тележек после удара.")


@pytest.mark.parametrize("text, question", [
    ("Скорость после удара получится 4 м/с.", False),
    ("Итого 4 м/с", False),
    ("Ответ: 4", False),
    ("Получаем v = 4 м/с.", False),
    ("v = 4", False),
    ("Скорость равна 4 м/с", False),
    ("Жылдамдық 4 м/с шығады.", False),
    ("Жауабы: 4", False),
    ("Скорость будет 4 м/с?", True),
    ("Проверь: v = 4 м/с?", True),
])
def test_task_number_in_final_context_is_leak(text, question):
    assert leaks_answer(text, "4", TASK_315, question=question)
    assert not leaks_answer(mask_answer(text, "4", TASK_315, question=question), "4", TASK_315, question=question)


@pytest.mark.parametrize("text, question", [
    ("Масса второй тележки 4 кг, первой — 8 кг", False),
    ("Запиши импульс: m₁v₁ = (m₁ + m₂)v, где m₂ = 4 кг, m₁ = 8 кг.", False),
    ("Сложи массы 8 и 4", False),
    ("Какую массу имеет вторая тележка, 4 кг?", False),   # в шаге (не вопрос) «4 кг?» — данные
    ("Чему равна общая масса тележек?", True),
])
def test_task_number_as_data_is_kept(text, question):
    assert not leaks_answer(text, "4", TASK_315, question=question)
    assert mask_answer(text, "4", TASK_315, question=question) == text


# ------------------------------------------------------------------ косвенные записи ответа

CLOSED_FORMS = [
    pytest.param("получится 65 499", "65499", id="thousands-space"),
    pytest.param("получится 65 499", "65499", id="thousands-nbsp"),
    pytest.param("получится 32 766", "32766", id="thousands-space-2"),
    pytest.param("получится –512", "−512", id="en-dash-minus"),
    pytest.param("получится − 512", "−512", id="spaced-minus"),
    pytest.param("получится минус 512", "−512", id="minus-word"),
    pytest.param("получится 0,29", "2/7", id="fraction-round-2"),
    pytest.param("получится 0,88", "7/8", id="fraction-round-2b"),
    pytest.param("получится 5,3", "16/3", id="fraction-round-1"),
    pytest.param("получится 5 1/3", "16/3", id="mixed-number"),
    pytest.param("получится \\frac{16}{3}", "16/3", id="fraction-latex"),
    pytest.param("получится (−4;28)", "(−4; 28)", id="interval-no-space"),
    pytest.param("получится (−4, 28)", "(−4; 28)", id="interval-comma"),
    pytest.param("получится −4 < x < 28", "(−4; 28)", id="interval-inequality"),
    pytest.param("x лежит от −4 до 28", "(−4; 28)", id="interval-from-to"),
    pytest.param("получится (–4; 28)", "(−4; 28)", id="interval-en-dash"),
    pytest.param("получится (-4; 28)", "(−4; 28)", id="interval-hyphen"),
    pytest.param("получится 1110 0111", "11100111", id="binary-nibbles"),
    pytest.param("получится 2^9", "512", id="power"),
    pytest.param("получится 1·10⁻³", "0,001", id="scientific"),
]


@pytest.mark.parametrize("text, answer", CLOSED_FORMS)
def test_indirect_form_detected_and_masked(text, answer):
    assert leaks_answer(text, answer)
    masked = mask_answer(text, answer)
    assert "…" in masked and not leaks_answer(masked, answer)


OPEN_FORMS = [
    pytest.param("примерно 3413", "10240/3", id="fraction-round-int",
                 marks=pytest.mark.xfail(reason="округление дроби до целого: целые числа нужны шагам решения, "
                                                "правило дало бы ложные срабатывания (LEAK_FINDINGS №4)")),
    pytest.param("получится 16:3", "16/3", id="fraction-colon",
                 marks=pytest.mark.xfail(reason="«a:b» — это и отношение, и время, и деление в шаге "
                                                "(LEAK_FINDINGS №4)")),
    pytest.param("корни −4 и 28, между ними", "(−4; 28)", id="interval-endpoints",
                 marks=pytest.mark.xfail(reason="голые концы интервала встречаются в эталонных шагах "
                                                "(train id 1240), правило дало бы ложные срабатывания "
                                                "(LEAK_FINDINGS №5)")),
    pytest.param("получится девяносто", "90", id="number-word-ru",
                 marks=pytest.mark.xfail(reason="числительные словами не разбираются (LEAK_FINDINGS №8)")),
    pytest.param("тоқсан шығады", "90", id="number-word-kk",
                 marks=pytest.mark.xfail(reason="числительные словами не разбираются (LEAK_FINDINGS №8)")),
    pytest.param("доля равна 0,7", "70", id="percent-as-fraction",
                 marks=pytest.mark.xfail(reason="процент как доля не проверяется (LEAK_FINDINGS №8)")),
]


@pytest.mark.parametrize("text, answer", OPEN_FORMS)
def test_open_indirect_forms(text, answer):
    assert leaks_answer(text, answer)


def test_interval_with_hyphen_is_masked_not_dropped():
    assert mask_answer("Ответ: (-4; 28).", "(−4; 28)") == "Ответ: …."
    row = {"language": "ru", "task": "Решите неравенство.", "correct_answer": "(−4; 28)", "student_answer": "(0; 1)"}
    out = remove_leaks(TutorAnswer("Д.", ["Ответ: (-4; 28)", "Шаг."], "В?"), row)
    assert out.hint_steps == ["Ответ: …", "Шаг."]


@pytest.mark.parametrize("student", ["(−4;28)", "(−4, 28)", "( −4 ; 28 )", "(-4; 28)", "(–4; 28)"])
def test_interval_student_answer_formats(student):
    assert is_same_answer(student, "(−4; 28)")


def test_interval_different_is_not_same():
    assert not is_same_answer("(−4; 27)", "(−4; 28)")
    assert not is_same_answer("−4", "(−4; 28)")


def test_expression_minus_not_masked_as_negative_answer():
    assert mask_answer("Подставь в 2x−4 значение x = 0", "−4") == "Подставь в 2x−4 значение x = 0"
    assert leaks_answer("получится −4", "−4") and leaks_answer("x = -4", "−4")


def test_thousands_join_does_not_hide_other_numbers():
    assert not leaks_answer("числа 1 2 3", "123")
    assert not leaks_answer("возьми 12 и 345", "12345")
