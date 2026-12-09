"""Ошибки внешнего разбора: язык до kk-правок, kk-числительные с окончаниями, огромный ввод,
короткие русские фразы в kk, ответы с единицами, пустой ответ ученика, шаги-не-строки,
запись чисел (\\dfrac, ÷, e-нотация, ½), два JSON-объекта подряд, параллельные запросы."""

from __future__ import annotations

import json
import threading
import time

import jsonschema
import pytest
from fastapi.testclient import TestClient

from _data import ALL_ROWS, is_kazakh
from app.kk_fix import fix_kk_text
from app.leak import is_same_answer, leaks_answer, mask_answer
from app.tutor import (ANSWER_SCHEMA, FALLBACK, Tutor, TutorAnswer, force_language, parse_answer,
                       student_is_right)

KK_ROW = {"subject": "math", "language": "kk", "task": "f(x) = sin(3x) функциясының туындысын тап.",
          "correct_answer": "3cos(3x)", "student_answer": "cos(3x)"}


class _Fixed:
    def __init__(self, raw):
        self.raw = raw

    def generate(self, row, fewshot):
        return self.raw


def make_tutor(backend) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend = backend
    return t


# ------------------------------------------------------------------ 1. язык до kk-правок

def test_russian_answer_on_kk_row_not_passed_by_calque_fix():
    raw = json.dumps({"diagnosis": "Проверь каждый шаг цепного правила.",
                      "hint_steps": ["Если функция сложная, умножь на производную внутренней.",
                                     "Проверь шаг с множителем."],
                      "check_question": "Чему равна производная внутренней функции?"}, ensure_ascii=False)
    out, _ = make_tutor(_Fixed(raw)).answer(KK_ROW)
    text = out.text()
    assert "цепного" not in text and "каждый" not in text and "множителем" not in text
    assert is_kazakh(text)


def test_kk_fix_still_applied_to_final_answer():
    raw = json.dumps({"diagnosis": "Значит, туындыны табуда қате бар.",
                      "hint_steps": ["Ішкі функцияның туындысын тап.", "x = 4-ге тең болғанда тексер."],
                      "check_question": "Ішкі функцияның туындысы неге тең?"}, ensure_ascii=False)
    out, _ = make_tutor(_Fixed(raw)).answer(KK_ROW)
    assert out.diagnosis.startswith("Яғни")
    assert "4-ке" in " ".join(out.hint_steps)


# ------------------------------------------------------------------ 2. kk-числительные с окончаниями

@pytest.mark.parametrize("text, answer", [
    ("Жауабы тоқсанға тең.", "90"),
    ("Нәтиже тоқсаннан шығады.", "90"),
    ("Жауабы он үшке тең.", "13"),
    ("Барлығы жүз жиырма бесеу болады.", "125"),
    ("Жауабы онүш.", "13"),
    ("Жауабы онүшке тең.", "13"),
])
def test_kk_number_words_with_endings_leak(text, answer):
    assert leaks_answer(text, answer)
    assert answer not in mask_answer(text, answer) and "…" in mask_answer(text, answer)


@pytest.mark.parametrize("text, answer", [
    ("Оны қайта есепте.", "10"),
    ("Онда қате бар.", "10"),
    ("Бірі дұрыс емес.", "1"),
])
def test_kk_common_words_not_numbers(text, answer):
    assert not leaks_answer(text, answer)


def test_kk_fraction_words_still_work():
    assert leaks_answer("Жауабы он екіден жеті.", "7/12")


# ------------------------------------------------------------------ 3. огромный ввод

def test_normalize_row_clips_long_fields():
    from app.server import normalize_row
    row = normalize_row({"task": "а" * 10_000, "correct_answer": "1" * 1000, "student_answer": "2" * 1000,
                         "language": "ru"})
    assert len(row["task"]) == 4000
    assert len(row["correct_answer"]) == 200 and len(row["student_answer"]) == 200


def test_huge_task_fast_on_rule_backend():
    task = ("Найдите 12 + 34 и 56 · 78. " * 120_000)[:3_000_000]
    row = {"subject": "math", "language": "ru", "task": task, "correct_answer": "46",
           "student_answer": "45"}
    t0 = time.monotonic()
    out, _ = Tutor(backend="rule", fewshot_k=0).answer(row)
    assert time.monotonic() - t0 < 5
    jsonschema.validate(out.to_dict(), ANSWER_SCHEMA)


# ------------------------------------------------------------------ 4. короткие русские фразы в kk

def test_force_language_kk_catches_short_russian():
    ans = TutorAnswer("Ты забыл множитель.", ["Найди производную", "f'(x) = 3x^2 + 2x", "sin x + cos x"],
                      "Где ошибка?")
    out = force_language(ans, "kk")
    assert out.diagnosis == FALLBACK["kk"]["diagnosis"]
    assert "Найди производную" not in out.hint_steps
    assert "f'(x) = 3x^2 + 2x" in out.hint_steps and "sin x + cos x" in out.hint_steps
    assert out.check_question == FALLBACK["kk"]["check"]


# ------------------------------------------------------------------ 5. ответы с единицами

@pytest.mark.parametrize("student, correct", [
    ("60 км/сағ", "60"), ("12 Ом", "12"), ("5 моль", "5"), ("30°", "30"), ("5моль", "5"),
])
def test_answer_with_unit_is_same(student, correct):
    assert is_same_answer(student, correct)


def test_answer_with_unit_leaks_when_correct_has_unit():
    assert leaks_answer("Жауабы 60.", "60 км/сағ")


@pytest.mark.parametrize("a, b", [("2x", "2"), ("2πr", "2"), ("2х", "2")])
def test_variables_are_not_units(a, b):
    assert not is_same_answer(a, b)


# ------------------------------------------------------------------ 6. пустой ответ ученика

def test_empty_student_answer_is_not_right():
    assert not student_is_right({"student_answer": "", "correct_answer": ""})
    assert not student_is_right({"student_answer": "  ", "correct_answer": "5"})
    assert student_is_right({"student_answer": "5", "correct_answer": "5"})


def test_empty_body_not_called_correct():
    from app.server import app
    with TestClient(app) as c:
        data = c.post("/tutor", json={}).json()
    assert not data["diagnosis"].startswith(("Ответ верный", "Верно"))


# ------------------------------------------------------------------ 7. шаги-не-строки

def test_parse_answer_keeps_only_string_steps():
    raw = '{"diagnosis": "d", "hint_steps": [null, {"a": 1}, "шаг", 5, 2.5, true, ["x"]], "check_question": "q?"}'
    assert parse_answer(raw).hint_steps == ["шаг", "5", "2.5"]


# ------------------------------------------------------------------ 8. запись чисел

@pytest.mark.parametrize("text, answer", [
    (r"Ответ: \dfrac{1}{3}.", "1/3"),
    (r"Ответ: \tfrac{7}{3}.", "7/3"),
    ("Получится 7÷3.", "7/3"),
    ("Ответ 1​2​5.", "125"),
    ("Ответ 9e1.", "90"),
    ("Ответ 1.5e-3.", "0.0015"),
    ("Получится ⅓.", "1/3"),
    ("Получится ½.", "0.5"),
    ("Получится 2½.", "5/2"),
    ("Получится ¾.", "3/4"),
    ("Получится ⅔.", "2/3"),
    ("Получится ¼.", "1/4"),
])
def test_prep_number_forms(text, answer):
    assert leaks_answer(text, answer)


def test_unicode_fraction_same_answer():
    assert is_same_answer("½", "1/2") and is_same_answer("9e1", "90")


def test_e_notation_does_not_touch_words():
    assert not leaks_answer("Возьми 9 elements.", "90")


# ------------------------------------------------------------------ 9. первый сбалансированный объект

def test_parse_answer_two_objects():
    first = {"diagnosis": "Ошибка в знаке.", "hint_steps": ["Раскрой скобки {аккуратно}.", "Проверь \"знак\"."],
             "check_question": "Какой знак у второго слагаемого?"}
    raw = json.dumps(first, ensure_ascii=False) + "\n" + json.dumps({"extra": 1})
    out = parse_answer(raw)
    assert out is not None and out.diagnosis == first["diagnosis"] and out.hint_steps == first["hint_steps"]


# ------------------------------------------------------------------ параллельные запросы

def test_parallel_requests_valid():
    from app.server import app
    rows = [r for r in ALL_ROWS][:20]
    results, errors = [None] * 20, []
    with TestClient(app) as c:
        def call(i):
            try:
                row = rows[i]
                results[i] = c.post("/tutor", json={k: row[k] for k in (
                    "subject", "language", "task", "correct_answer", "student_answer")})
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=call, args=(i,)) for i in range(20)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
    assert not errors
    for row, r in zip(rows, results):
        assert r.status_code == 200
        data = r.json()
        jsonschema.validate(data, ANSWER_SCHEMA)
        assert is_kazakh(json.dumps(data, ensure_ascii=False)) == (row["language"] == "kk")


# ------------------------------------------------------------------ регресс эталонов

def test_reference_fields_not_masked_on_wrong_rows():
    changed = []
    for row in ALL_ROWS:
        if not row.get("ref_diagnosis") or student_is_right(row):
            continue
        texts = [(row["ref_diagnosis"], False), (row["ref_hints"], False), (row["ref_check"], True)]
        texts += [(h, False) for h in row["ref_hints"].split("|") if h.strip()]
        for text, q in texts:
            if mask_answer(text, row["correct_answer"], row["task"], question=q) != text:
                changed.append((row["id"], text[:40]))
    assert changed == []


def test_kk_references_unchanged_by_kk_fix():
    changed = [(r["id"], k) for r in ALL_ROWS if r["language"] == "kk"
               for k in ("ref_diagnosis", "ref_hints", "ref_check") if fix_kk_text(r[k]) != r[k]]
    assert changed == []


# ------------------------------------------------------------------ дополнительные формы утечки

T6 = "Сколько узлов можно адресовать в сети 192.168.0.0/29?"
T6_KK = "192.168.0.0/29 желісінде неше түйінді адрестеуге болады?"
TB = "−25 санын 8 биттік қосымша кодта жазыңыз."
TI = "Решите неравенство x² − 24x − 112 < 0."


@pytest.mark.parametrize("text, answer, task", [
    ("Можно адресовать шесть узлов.", "6", T6),
    ("Барлығы алты түйін.", "6", T6_KK),
    ("Узлов будет шестеро.", "6", T6),
    ("x = {16 \\over 3}", "16/3", ""),
    ("x = 5.(3)", "16/3", ""),
    ("Получится 10·9.", "90", ""),
    ("Ответ 9·10", "90", ""),
    ("Получится 100 − 10.", "90", ""),
    ("2000·(1/2)^4 болады", "125", ""),
    ("Ответ 1110.0111", "11100111", TB),
    ("Ответ 1110-0111", "11100111", TB),
    ("x > −4 и x < 28", "(−4; 28)", TI),
    ("]−4; 28[", "(−4; 28)", TI),
    ("x₁ = −4, x₂ = 28", "(−4; 28)", TI),
    ("Корни уравнения x = −4 и x = 28", "(−4; 28)", TI),
    ("Ответ: 9\xad0", "90", ""),
])
def test_more_leak_forms(text, answer, task):
    assert leaks_answer(text, answer, task)
    masked = mask_answer(text, answer, task)
    assert "…" in masked and not leaks_answer(masked, answer, task)


@pytest.mark.parametrize("text, answer, task", [
    ("Найди два корня.", "2", "Решите уравнение x² = 4."),
    ("Раздели обе части на два.", "2", "Сколько корней у уравнения x² = 4?"),
    ("Рассмотри шесть случаев.", "6", T6),
    ("Подставь 10·9 в формулу.", "90", ""),
    ("Вычисли 2^3 − 2 и сравни.", "6", T6),
    ("x > 0 и x < 28", "(−4; 28)", TI),
    ("Возьми 0,25·(1/2) от массы", "1/8", ""),
])
def test_more_forms_not_leaks(text, answer, task):
    assert not leaks_answer(text, answer, task)
