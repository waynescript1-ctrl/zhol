"""Английский текст в kk/ru, обрубки после маскировки, запасной диагноз с темой, «почему» у верного ответа."""

import json

import pytest
from fastapi.testclient import TestClient

from app.tutor import (CORRECT_WHY, FALLBACK, FALLBACK_CORRECT, Tutor, TutorAnswer, _foreign_in_kk,
                       _foreign_in_ru, fallback_answer, fallback_texts, force_language, is_fallback,
                       language_ok, remove_leaks, row_topic)


# ---------------------------------------------------------------- 1. английский в kk и ru

@pytest.mark.parametrize("text", ["Count again", "Add 5 and 3", "What is …?", "What is 5+3?",
                                  "Check the answer", "It is ok",
                                  "Шаг: please check the formula", "Сен қате жаздың, try it again now"])
def test_english_field_is_foreign_in_both_languages(text):
    assert _foreign_in_ru(text) and _foreign_in_kk(text)


@pytest.mark.parametrize("text", ["sin x + cos x = 1", "log 2", "len(a)", "H2SO4", "x", "F=ma",
                                  "pH = −lg[H⁺]", "for i in range(n)", "print(len(s))", "5 kg", "mol/L",
                                  "def f(x): return x*2", "Ca(OH)2 + CO2", "NaCl и HCl", "km/h"])
def test_formulas_and_code_are_not_foreign(text):
    assert not _foreign_in_ru(text)


@pytest.mark.parametrize("text", ["sin x + cos x = 1", "log 2", "len(a)", "H2SO4", "F=ma", "pH = −lg[H⁺]",
                                  "print(len(s))", "Python-да len() функциясы тізім ұзындығын береді"])
def test_formulas_and_code_are_not_foreign_in_kk(text):
    assert not _foreign_in_kk(text)


class Stub:
    deterministic = True

    def __init__(self, raw):
        self.raw = raw

    def generate(self, row, fewshot):
        return self.raw


def tutor_with(raw: dict) -> Tutor:
    t = Tutor(backend="rule")
    t.backend = Stub(json.dumps(raw, ensure_ascii=False))
    return t


@pytest.mark.parametrize("lang,task", [("kk", "5 + 3 неге тең?"), ("ru", "Сколько будет 5 + 3?")])
def test_english_model_output_replaced(lang, task):
    t = tutor_with({"diagnosis": "You added wrong.", "hint_steps": ["Count again", "Add 5 and 3"],
                    "check_question": "What is 5+3?"})
    row = {"subject": "math", "language": lang, "task": task, "correct_answer": "8", "student_answer": "7"}
    ans, _ = t.answer(row)
    assert language_ok(ans, lang)
    text = ans.text()
    for bad in ("Count", "Add 5", "What"):
        assert bad not in text
    assert len(ans.hint_steps) >= 2 and len(set(ans.hint_steps)) == len(ans.hint_steps)


# ---------------------------------------------------------------- 2. обрубки после маскировки

ROW = {"subject": "math", "language": "ru", "task": "Вычислите 7*8.", "correct_answer": "56",
       "student_answer": "54"}


@pytest.mark.parametrize("diag", ["Ответ 56.", "7*8 = 56.", "Получится 56", "Результат равен 56"])
def test_hollow_diagnosis_becomes_fallback(diag):
    out = remove_leaks(TutorAnswer(diag, ["Умножь семь на восемь столбиком", "Сравни с таблицей умножения"],
                                   "Как проверить умножение делением?"), ROW)
    assert "…" not in out.diagnosis and "56" not in out.text()
    assert is_fallback(out)


def test_hollow_step_dropped_and_filled():
    out = remove_leaks(TutorAnswer("Ты ошибся в таблице умножения.", ["Получится 56", "x=56"],
                                   "Сколько будет?"), ROW)
    assert all("…" not in h for h in out.hint_steps) and len(out.hint_steps) == 2
    assert out.diagnosis == "Ты ошибся в таблице умножения."


def test_hollow_step_dropped_keeps_own_steps():
    out = remove_leaks(TutorAnswer("Ты ошибся в таблице умножения.",
                                   ["Вспомни, сколько будет семью семь", "Прибавь ещё одну семёрку", "Получится 56"],
                                   "Чему равно семью семь?"), ROW)
    assert out.hint_steps == ["Вспомни, сколько будет семью семь", "Прибавь ещё одну семёрку"]


def test_hollow_check_question_and_kk():
    row = dict(ROW, language="kk", task="7*8 есептеңіз.")
    out = remove_leaks(TutorAnswer("Дұрыс жауап 56.", ["Жетіні сегізге көбейт", "Көбейту кестесін тексер"],
                                   "56 бола ма?"), row)
    assert "…" not in out.text() and is_fallback(out)
    assert out.check_question == fallback_texts("kk", False, "math")["check"]


def test_masked_field_with_content_kept():
    out = remove_leaks(TutorAnswer("Ты взял 56 вместо произведения и ошибся на порядок в записи.",
                                   ["Умножь семь на восемь", "Сравни с таблицей умножения"], "Чему равно 7*8?"),
                       ROW)
    assert out.diagnosis.startswith("Ты взял …")


def test_hollow_when_student_right():
    row = dict(ROW, student_answer="56")
    out = remove_leaks(TutorAnswer("Ответ 56.", ["Получится 56", "Проверь делением на восемь"],
                                   "Как ещё проверить умножение?"), row)
    assert "…" not in out.text() and out.hint_steps[0] == "Проверь делением на восемь"


# ---------------------------------------------------------------- 3. тема в запасном диагнозе

def test_topic_in_fallback_ru():
    fb = fallback_texts("ru", False, "chemistry", "закон Гесса")
    assert "«закон Гесса»" in fb["diagnosis"]
    ans = fallback_answer("ru", False, "chemistry", "закон Гесса")
    assert is_fallback(ans) and language_ok(ans, "ru")


def test_topic_russian_not_inserted_into_kk():
    assert fallback_texts("kk", False, "chemistry", "закон Гесса")["diagnosis"] == FALLBACK["kk"]["diagnosis"]
    kk = fallback_answer("kk", False, "chemistry", "Гесс заңы")
    assert "«Гесс заңы»" in kk.diagnosis and language_ok(kk, "kk") and is_fallback(kk)


def test_topic_with_answer_is_dropped():
    assert row_topic({"topic": "водород", "correct_answer": "водород", "task": "Какой газ выделяется?"}) == ""
    assert row_topic({"topic": "сумма геометрической прогрессии", "correct_answer": "378",
                      "task": "Найдите сумму"}) == "сумма геометрической прогрессии"
    assert fallback_texts("ru", False, "", "x" * 200)["diagnosis"] == FALLBACK["ru"]["diagnosis"]


def test_server_fallback_uses_topic():
    import app.server as server

    class Broken:
        def answer(self, row):
            raise RuntimeError("boom")

    old = server.tutor
    server.tutor = Broken()
    try:
        client = TestClient(server.app)
        body = {"subject": "physics", "topic": "закон Ома", "error_type": "ohm_inverted", "language": "ru",
                "task": "Найдите ток при U = 12 В и R = 4 Ом.", "correct_answer": "3 А", "student_answer": "48 А"}
        out = client.post("/tutor", json=body).json()
        assert "«закон Ома»" in out["diagnosis"] and "3" not in out["diagnosis"]
    finally:
        server.tutor = old


def test_server_row_keeps_topic_out_of_prompt():
    from app.server import normalize_row
    from app.tutor import user_message
    row = normalize_row({"subject": "math", "topic": "проценты", "error_type": "x", "task": "t",
                         "correct_answer": "1", "student_answer": "2", "language": "ru"})
    assert row["topic"] == "проценты" and row["error_type"] == "x"
    assert "проценты" not in user_message(row)


# ---------------------------------------------------------------- 4. «почему» у верного ответа

@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("subject", ["math", "physics", "chemistry", "informatics", ""])
def test_correct_fallback_explains_why(lang, subject):
    ans = fallback_answer(lang, True, subject)
    assert language_ok(ans, lang) and is_fallback(ans)
    assert not any(ch.isdigit() for ch in ans.text())
    if lang == "ru":
        assert "значит" in ans.diagnosis
    else:   # «почему» идёт после тире или двоеточия: «Дұрыс! Жауабың сәйкес келді: ереже …»
        head, sep, why = ans.diagnosis.partition("Дұрыс! Жауабың сәйкес келді")
        assert head == "" and sep and why[:2] in (" —", ": ") and len(why.split()) >= 4, ans.diagnosis
    if subject:
        assert ans.diagnosis == CORRECT_WHY[subject][lang]
    else:
        assert ans.diagnosis == FALLBACK_CORRECT[lang]["diagnosis"]


def test_force_language_passes_subject():
    ans = TutorAnswer("Count again please", ["Check the units now", "Write the formula down"], "Why so?")
    out = force_language(ans, "ru", True, "physics")
    assert out.diagnosis == CORRECT_WHY["physics"]["ru"]
    out = force_language(ans, "ru", False, "physics", "закон Ома")
    assert "«закон Ома»" in out.diagnosis
