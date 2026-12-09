"""Качество ответа: запасной текст для верного ответа ученика, чистка полей,
повтор слабого ответа, доля запасных ответов в бенче."""

import json

import jsonschema
import pytest

from app.tutor import SUBJECT_HINTS  # noqa: E402
from app.tutor import (ANSWER_SCHEMA, FALLBACK, FALLBACK_CORRECT, Tutor, TutorAnswer, clean_answer,
                       fallback_answer, fallback_texts, fix_question, force_language, is_fallback, is_weak, looks_kazakh,
                       remove_leaks)
from bench import run_bench

RU_RIGHT = {"id": "q1", "language": "ru", "subject": "math", "task": "Сколько будет 9·10?",
            "correct_answer": "90", "student_answer": "90"}
RU_WRONG = dict(RU_RIGHT, student_answer="91")
KK_RIGHT = {"id": "q2", "language": "kk", "subject": "math", "task": "9·10 қанша болады?",
            "correct_answer": "90", "student_answer": "90"}
KK_WRONG = dict(KK_RIGHT, student_answer="91")

GOOD_RU = json.dumps({"diagnosis": "Умножение выполнено с ошибкой в разряде единиц.",
                      "hint_steps": ["Запиши множители столбиком", "Умножь единицы отдельно"],
                      "check_question": "Сколько нулей в произведении?"}, ensure_ascii=False)


# ------------------------------------------------------------------ 1. запасной текст для верного ответа

def test_fallback_correct_texts_shape():
    for lang, fb in FALLBACK_CORRECT.items():
        text = " ".join([fb["diagnosis"], *fb["hints"], fb["check"]])
        assert not any(ch.isdigit() for ch in text)
        assert looks_kazakh(text) == (lang == "kk")
        assert len(fb["hints"]) == 2 and fb["check"].endswith("?")
        assert "ошибк" not in text.lower() and "қате" not in text.lower()
    assert FALLBACK_CORRECT["ru"]["diagnosis"].startswith("Верно!")
    assert FALLBACK_CORRECT["kk"]["diagnosis"].startswith("Дұрыс!")


@pytest.mark.parametrize("row", [RU_RIGHT, KK_RIGHT], ids=["ru", "kk"])
def test_empty_answer_for_right_student_uses_correct_fallback(row):
    out = remove_leaks(TutorAnswer("", [], ""), row)
    fb = FALLBACK_CORRECT[row["language"]]
    # у верного ответа «почему» по предмету (CORRECT_WHY), шаги и вопрос общие
    assert out.diagnosis == fallback_texts(row["language"], True, row.get("subject", ""))["diagnosis"]
    assert out.diagnosis and out.check_question == fb["check"]
    assert out.hint_steps == fb["hints"]
    assert FALLBACK[row["language"]]["diagnosis"] != out.diagnosis


@pytest.mark.parametrize("row", [RU_WRONG, KK_WRONG], ids=["ru", "kk"])
def test_empty_answer_for_wrong_student_keeps_error_fallback(row):
    out = remove_leaks(TutorAnswer("", [], ""), row)
    assert out.diagnosis == FALLBACK[row["language"]]["diagnosis"]


def test_fallback_answer_and_force_language_flag():
    assert fallback_answer("kk", correct=True).diagnosis == FALLBACK_CORRECT["kk"]["diagnosis"]
    assert fallback_answer("ru").diagnosis == FALLBACK["ru"]["diagnosis"]
    out = force_language(TutorAnswer("Түбір дұрыс.", ["Түбірді тексер", "Қайта сана"], "Неше?"), "ru",
                         correct=True)
    assert out.diagnosis == FALLBACK_CORRECT["ru"]["diagnosis"]


class _Seq:
    def __init__(self, *raws):
        self.raws, self.rows, self.temps = list(raws), [], []

    def generate(self, row, fewshot, temperature=None):
        self.rows.append(row)
        self.temps.append(temperature)
        return self.raws[min(len(self.rows), len(self.raws)) - 1]


def make(backend, budget=20.0) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend, t.budget = backend, budget
    return t


def test_wrong_language_twice_right_student_gets_correct_fallback():
    kk = json.dumps({"diagnosis": "Жауабың дұрыс.", "hint_steps": ["Қадамдарды түсіндір", "Тексер"],
                     "check_question": "Неге?"}, ensure_ascii=False)
    out, _ = make(_Seq(kk, kk)).answer(RU_RIGHT)
    assert out.diagnosis == fallback_texts("ru", True, RU_RIGHT.get("subject", ""))["diagnosis"]


def test_backend_dead_right_student_never_says_error():
    class Dead:
        def generate(self, row, fewshot):
            raise ConnectionError("llama-server down")
    for row in (RU_RIGHT, KK_RIGHT):
        out, raw = make(Dead()).answer(row)
        assert "backend error" in raw
        assert out.diagnosis == fallback_texts(row["language"], True, row.get("subject", ""))["diagnosis"]
        jsonschema.validate(out.to_dict(), ANSWER_SCHEMA)


# ------------------------------------------------------------------ 2. валидатор полей

@pytest.mark.parametrize("text, lang, want", [
    ("Чему равна производная?", "ru", "Чему равна производная?"),
    ("Чему равна производная", "ru", "Чему равна производная?"),
    ("Верно ли, что корень положительный.", "ru", "Верно ли, что корень положительный?"),
    ("Сколько корней у уравнения", "ru", "Сколько корней у уравнения?"),
    ("Подходит ли этот способ", "ru", "Подходит ли этот способ?"),
    ("Проверь знак производной.", "ru", ""),
    ("Ответ: дробь", "ru", ""),
    ("", "ru", ""),
    ("Қанша түбір бар", "kk", "Қанша түбір бар?"),
    ("Неге бұл ереже қолданылады", "kk", "Неге бұл ереже қолданылады?"),
    ("Нәтиже сәйкес келе ме", "kk", "Нәтиже сәйкес келе ме?"),
    ("Бұл тәсіл басқа есепте де жұмыс істей ме.", "kk", "Бұл тәсіл басқа есепте де жұмыс істей ме?"),
    ("Таңбаны тексер.", "kk", ""),
    ("Мәнін тап", "kk", ""),
])
def test_fix_question(text, lang, want):
    assert fix_question(text, lang) == want


def test_clean_answer_dedupes_steps_and_diagnosis_copy():
    ans = TutorAnswer("Ошибка в знаке.",
                      ["Ошибка в знаке", "Проверь знак", "проверь  знак!", "Пересчитай", "Пересчитай."],
                      "Проверь знак")
    out = clean_answer(ans, "ru")
    assert out.hint_steps == ["Проверь знак", "Пересчитай"]
    assert out.check_question == ""  # не вопрос


def test_check_question_duplicating_step_dropped():
    out = clean_answer(TutorAnswer("Д.", ["Какой знак у производной?", "Шаг"], "Какой знак у производной?"),
                       "ru")
    assert out.check_question == ""


def test_remove_leaks_applies_validator_and_pads():
    ans = TutorAnswer("Ошибка в разряде.", ["Умножь единицы", "Умножь единицы."], "Посчитай заново")
    out = remove_leaks(ans, RU_WRONG)
    assert out.hint_steps[0] == "Умножь единицы" and len(out.hint_steps) == 2
    assert len({h.lower().strip(".") for h in out.hint_steps}) == 2
    assert out.check_question in {FALLBACK["ru"]["check"], *(v["ru"][1] for v in SUBJECT_HINTS.values())}
    out = remove_leaks(TutorAnswer("Верно.", ["Шаг", "Шаг"], "Почему так"), RU_RIGHT)
    assert out.check_question == "Почему так?"
    assert out.hint_steps[0] == "Шаг" and out.hint_steps[1] == FALLBACK_CORRECT["ru"]["hints"][0]


def test_is_weak_and_is_fallback():
    assert is_weak(fallback_answer("ru")) and is_fallback(fallback_answer("ru"))
    assert is_fallback(fallback_answer("kk", correct=True))
    assert is_weak(TutorAnswer("Своё.", ["Один", FALLBACK["ru"]["hints"][0]], "В?"))
    assert not is_weak(TutorAnswer("Своё.", ["Один", "Два"], "В?"))
    assert not is_fallback(None) and not is_fallback(TutorAnswer("Своё."))


# ------------------------------------------------------------------ 2. повтор слабого ответа

class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class _Slow(_Seq):
    def __init__(self, clock, cost, *raws):
        super().__init__(*raws)
        self.clock, self.cost, self.timeouts = clock, cost, []

    def generate(self, row, fewshot, timeout=None, temperature=None):
        self.timeouts.append(timeout)
        self.clock.t += self.cost
        return super().generate(row, fewshot, temperature=temperature)


def test_weak_answer_retried_with_higher_temperature():
    be = _Seq("мусор", GOOD_RU)
    t = make(be)
    out, raw = t.answer(RU_WRONG)
    assert len(be.rows) == 2 and be.temps == [None, t.retry_temperature] and t.retry_temperature > 0
    assert out.diagnosis == json.loads(GOOD_RU)["diagnosis"] and raw == GOOD_RU


def test_weak_retry_not_better_keeps_first():
    be = _Seq("мусор", "тоже мусор")
    out, _ = make(be).answer(RU_WRONG)
    assert len(be.rows) == 2 and out.diagnosis == FALLBACK["ru"]["diagnosis"]


def test_good_answer_not_retried():
    be = _Seq(GOOD_RU)
    make(be).answer(RU_WRONG)
    assert len(be.rows) == 1


def test_weak_answer_slow_generation_no_retry():
    clock = _Clock()
    be = _Slow(clock, 12.0, "мусор", GOOD_RU)
    t = make(be)
    t.clock = clock
    out, _ = t.answer(RU_WRONG)
    assert len(be.rows) == 1 and out.diagnosis == FALLBACK["ru"]["diagnosis"]


def test_weak_answer_fast_generation_retry_gets_remaining_time():
    clock = _Clock()
    be = _Slow(clock, 4.0, "мусор", GOOD_RU)
    t = make(be)
    t.clock = clock
    out, _ = t.answer(RU_WRONG)
    assert be.timeouts[1] == pytest.approx(16.0)
    assert out.diagnosis == json.loads(GOOD_RU)["diagnosis"]


def test_deterministic_rule_backend_not_retried():
    t = Tutor(backend="rule", fewshot_k=0)
    calls = []
    orig = t.backend.generate
    t.backend.generate = lambda row, shots: calls.append(1) or orig(row, shots)
    t.answer(RU_RIGHT)  # rule даёт один шаг: слабый, но повтор дал бы то же самое
    assert len(calls) == 1


def test_llamacpp_sends_temperature(monkeypatch):
    from app.tutor import LlamaCppBackend
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": GOOD_RU}}]}

    be = LlamaCppBackend()
    monkeypatch.setattr(be.requests, "post", lambda url, timeout, json: sent.update(json) or Resp())
    be.generate(RU_WRONG, [])
    assert sent["temperature"] == 0
    be.generate(RU_WRONG, [], temperature=0.4)
    assert sent["temperature"] == 0.4


# ------------------------------------------------------------------ 3. доля запасных ответов в бенче

def test_bench_fallback_metric_and_warning():
    def dead(row):
        lang = row["language"]
        return fallback_answer(lang, correct=row["student_answer"] == row["correct_answer"]), "x"
    rows = [RU_RIGHT, RU_WRONG, KK_RIGHT, KK_WRONG]
    metrics, results = run_bench.evaluate(rows, dead)
    assert metrics["fallback"] == 1.0
    assert metrics["json_ok"] == 1.0 and metrics["leak"] == 0.0  # «зелёные» за счёт шаблона
    assert "llama-server" in run_bench.fallback_warning(metrics)

    def alive(row):
        return TutorAnswer("Своё.", ["Один", "Два"], "Почему?"), "x"
    metrics, _ = run_bench.evaluate(rows, alive)
    assert metrics["fallback"] == 0.0 and run_bench.fallback_warning(metrics) == ""


def test_bench_report_gets_fallback_row():
    text = "| Метрика | Значение | В норме |\n| Время ответа, p95 | 1.00 с | да |\n\nНормы"
    out = run_bench.add_fallback_to_report(text, {"fallback": 0.95})
    lines = out.split("\n")
    assert lines[2].startswith("| Запасные ответы (шаблон) | 95.0% | **нет** |")
    assert "проверь llama-server" in out
    ok = run_bench.add_fallback_to_report(text, {"fallback": 0.0})
    assert "| 0.0% | да |" in ok and "llama-server" not in ok


def test_bench_print_report_shows_warning(capsys):
    metrics = {"records": 1, "json_ok": 1.0, "leak": 0.0, "lang_ok": 1.0, "fallback": 0.95,
               "latency_avg_s": 0.1, "latency_p95_s": 0.1}
    run_bench.print_report(metrics, [], 0)
    out = capsys.readouterr().out
    assert "Запасные ответы:" in out and "проверь llama-server" in out


def test_cjk_only_fields_are_replaced_not_left_empty():
    raw = json.dumps({"diagnosis": "Ошибка в знаке при переносе слагаемого.",
                      "hint_steps": ["主要来自水", "Перенеси слагаемое и смени знак", "错误"],
                      "check_question": "？"}, ensure_ascii=False)
    out, _ = make(_Seq(raw, raw)).answer(RU_RIGHT | {"student_answer": "1", "correct_answer": "2"})
    assert out.diagnosis.startswith("Ошибка в знаке")
    assert all(h.strip() for h in out.hint_steps) and len(out.hint_steps) >= 2
    assert out.check_question.strip().endswith("?") and len(out.check_question) > 3
