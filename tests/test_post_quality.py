"""Правила качества итогового ответа (app.tutor.post_quality): шаги закрепления при верном ответе,
замена проверочного вопроса из банка, чужая письменность и смесь алфавитов. Каждое правило —
срабатывает и не срабатывает, на ru и kk."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from app.leak import leaks_answer
from app.tutor import (CHECK_BANK, CHECK_BANK_DEFAULT, CONSOLIDATE_DEFAULT, CONSOLIDATE_STEPS, Tutor,
                       TutorAnswer, bank_question, check_repeats_task, fallback_texts, foreign_script,
                       language_ok, mixed_script, post_quality, steps_ok)

ROOT = Path(__file__).resolve().parent.parent

RU_TASK = "Через резистор сопротивлением 820 Ом течёт ток 50 мА. Найдите напряжение на резисторе."
KK_TASK = "Кедергісі 150 Ом резистор арқылы 50 мА ток өтеді. Резистордағы кернеуді табыңыз."
RU_RIGHT = {"id": "r", "subject": "physics", "language": "ru", "task": RU_TASK,
            "correct_answer": "41", "student_answer": "41"}
KK_RIGHT = {"id": "k", "subject": "physics", "language": "kk", "task": KK_TASK,
            "correct_answer": "7,5", "student_answer": "7,5"}
RU_WRONG = dict(RU_RIGHT, student_answer="16400")
KK_WRONG = dict(KK_RIGHT, student_answer="3")

RU_CHECK = "Как изменится напряжение, если ток увеличить вдвое?"
KK_CHECK = "Ток екі есе артса, кернеу қалай өзгереді?"


def run(ans: TutorAnswer, row: dict) -> tuple[TutorAnswer, dict]:
    trace: dict = {}
    return post_quality(ans, row, trace), trace


# ------------------------------------------------------------------ 1. ученик прав: шаги

def test_right_garbage_steps_replaced_ru(monkeypatch):
    monkeypatch.setenv("TUTOR_CONSOLIDATE", "1")
    ans = TutorAnswer("Верно: напряжение равно произведению тока на сопротивление.",
                      ["Затемнённый резистор — это резистор, сопротивление которого не меняется",
                       "Найди сопротивление резистора, если его сопротивление узнать по формуле"], RU_CHECK)
    out, tr = run(ans, RU_RIGHT)
    assert out.hint_steps == CONSOLIDATE_STEPS["physics"]["ru"]
    assert tr["consolidated_steps"] == 3
    assert out.diagnosis == ans.diagnosis and out.check_question == RU_CHECK


def test_right_garbage_steps_replaced_kk(monkeypatch):
    monkeypatch.setenv("TUTOR_CONSOLIDATE", "1")
    ans = TutorAnswer("Дұрыс: кернеу ток пен кедергінің көбейтіндісіне тең.", ["I = U / R", "R₁ + R₂ = 7,1 кОм"],
                      KK_CHECK)
    out, tr = run(ans, KK_RIGHT)
    assert out.hint_steps == CONSOLIDATE_STEPS["physics"]["kk"]
    assert tr["consolidated_steps"] == 3


def test_right_good_steps_kept_ru_kk():
    ru = TutorAnswer("Верно: закон Ома применён правильно.",
                     ["Переведи ток из миллиампер в амперы, прежде чем искать напряжение",
                      "Умножь силу тока на сопротивление резистора по закону Ома"], RU_CHECK)
    out, tr = run(ru, RU_RIGHT)
    assert out is ru and tr["consolidated_steps"] == 0
    kk = TutorAnswer("Дұрыс: Ом заңы дұрыс қолданылды.",
                     ["Токты амперге айналдырып, содан кейін резистордағы кернеуді есепте",
                      "Резистордың кедергісін ток күшіне көбейтіп, кернеуді тап"], KK_CHECK)
    out, tr = run(kk, KK_RIGHT)
    assert out is kk and tr["consolidated_steps"] == 0


def test_right_rule_only_when_student_right():
    ans = TutorAnswer("Ты не перевёл миллиамперы в амперы.", ["I = U / R", "Ток мал"], RU_CHECK)
    out, tr = run(ans, RU_WRONG)
    assert out.hint_steps == ans.hint_steps and tr["consolidated_steps"] == 0


def test_right_fallback_steps_untouched():
    fb = fallback_texts("ru", True, "physics")
    ans = TutorAnswer(fb["diagnosis"], list(fb["hints"]), RU_CHECK)
    out, tr = run(ans, RU_RIGHT)
    assert out.hint_steps == fb["hints"] and tr["consolidated_steps"] == 0


def test_steps_ok_checks():
    task = RU_TASK
    good = "Умножь силу тока на сопротивление резистора"
    assert steps_ok([good, "Переведи миллиамперы в амперы перед умножением на сопротивление"], task)
    assert not steps_ok([good, good], task)                                    # повтор шага
    assert not steps_ok([good, "Ток умножь"], task)                            # меньше 4 слов
    assert not steps_ok([good, "Вспомни, как устроена таблица умножения в школе"], task)  # не про условие
    assert not steps_ok([good, "Резистор — это резистор с постоянным сопротивлением"], task)  # повтор слова
    assert not steps_ok([good, "Умножь ток на сопротивлeние резистора сразу"], task)  # латинская e в слове


# ------------------------------------------------------------------ 2. проверочный вопрос

def test_check_repeat_of_task_replaced_ru():
    row = dict(RU_WRONG, subject="informatics", task="Сложите двоичные числа 1101010₂ и 110₂.")
    ans = TutorAnswer("Ты сложил разряды без переноса.", ["Сложи разряды справа налево с переносом единицы",
                                                         "Проверь каждый перенос в старший разряд"],
                      "Чему равен 1101010₂ + 110₂?")
    out, tr = run(ans, row)
    assert out.check_question in CHECK_BANK["informatics"]["ru"]
    assert tr["check_replaced"] == 1 and tr["check_reason"] == "repeat"


def test_check_repeat_by_words_kk():
    task = "3160 ондық санының екілік жазуында неше бірлік бар?"
    assert check_repeats_task("Екілік жазуында неше бірлік бар?", task)
    row = dict(KK_WRONG, subject="informatics", task=task)
    ans = TutorAnswer("Сен санды екілік жүйеге қате аудардың.",
                      ["Санды екіге қалдықпен бөліп отыр", "Қалдықтарды төменнен жоғары қарай жаз"],
                      "Екілік жазуында неше бірлік бар?")
    out, tr = run(ans, row)
    assert out.check_question in CHECK_BANK["informatics"]["kk"] and tr["check_reason"] == "repeat"


def test_check_with_new_number_kept():
    task = "Сколько сравнений нужно двоичному поиску в массиве из 132 элементов?"
    assert not check_repeats_task("Сколько сравнений понадобится, если массив увеличить в 1000 раз?", task)
    out, tr = run(TutorAnswer("Верно.", ["a b c d", "e f g h"], RU_CHECK), RU_WRONG)
    assert out.check_question == RU_CHECK and tr["check_replaced"] == 0
    out, tr = run(TutorAnswer("Қате.", ["a b c d", "e f g h"], KK_CHECK), KK_WRONG)
    assert out.check_question == KK_CHECK and tr["check_replaced"] == 0


@pytest.mark.parametrize("row,q", [
    (RU_WRONG, "Как изменится напряжениe, если ток увеличить?"),     # латинская e в русском слове
    (RU_WRONG, "Как изменится 电压, если ток увеличить?"),
    (KK_WRONG, "Екілік іздеу 100 санын құيدан келген массивте неше салыстыру керек?"),
    (KK_WRONG, "Ток екі есе артса, кернеу қалай өзгерeді?"),
])
def test_check_script_replaced(row, q, monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")  # прежнее поведение: вопрос сразу из банка
    out, tr = run(TutorAnswer("Диагноз есть тут.", ["a b c d", "e f g h"], q), row)
    lang = row["language"]
    assert out.check_question in CHECK_BANK["physics"][lang] and tr["check_reason"] == "script"


@pytest.mark.parametrize("row", [RU_WRONG, KK_WRONG])
@pytest.mark.parametrize("q", ["", "Кернеу өзгереді", "   "])
def test_check_empty_or_no_question_mark(row, q):
    out, tr = run(TutorAnswer("Диагноз есть тут.", ["a b c d", "e f g h"], q), row)
    assert out.check_question.endswith("?") and tr["check_reason"] == "empty"


def test_bank_choice_deterministic_and_not_a_duplicate():
    q1 = bank_question("kk", "chemistry", "Есеп мәтіні")
    assert q1 == bank_question("kk", "chemistry", "Есеп мәтіні")
    from app.tutor import _norm
    q2 = bank_question("kk", "chemistry", "Есеп мәтіні", avoid={_norm(q1)})
    assert q2 != q1 and q2 in CHECK_BANK["chemistry"]["kk"]
    assert bank_question("ru", "history", "x") in CHECK_BANK_DEFAULT["ru"]


# ------------------------------------------------------------------ 3. письменность

def test_kk_mixed_step_removed_when_two_remain():
    ans = TutorAnswer("Сен импликацияны конъюнкция ретінде оқыдың.",
                      ["Imпликация F → G тек 1 → 0 жағдайында жалған", "Ақиқат кестесін толық жаз",
                       "Әр жолды жеке тексер"], KK_CHECK)
    out, tr = run(ans, KK_WRONG)
    assert out.hint_steps == ["Ақиқат кестесін толық жаз", "Әр жолды жеке тексер"]
    assert tr["script_fields"] == 1


def test_kk_mixed_step_replaced_by_fallback_when_needed():
    ans = TutorAnswer("Сен заттың мөлшерін қате таптың.", ["n(О) = n(Зn)·m(О)/m(Зn) ережесімен", "Әр қадамды тексер"],
                      KK_CHECK)
    out, tr = run(ans, KK_WRONG)
    assert len(out.hint_steps) == 2 and out.hint_steps[0] == "Әр қадамды тексер"
    assert out.hint_steps[1] in fallback_texts("kk", False, "physics")["hints"]
    assert tr["script_fields"] == 1


def test_kk_mixed_diagnosis_replaced(monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")
    ans = TutorAnswer("Сен Imпликацияны қате оқыдың.", ["Ақиқат кестесін толық жаз", "Әр жолды жеке тексер"],
                      KK_CHECK)
    out, tr = run(ans, KK_WRONG)
    assert out.diagnosis == fallback_texts("kk", False, "physics")["diagnosis"] and tr["script_fields"] == 1


def test_foreign_script_in_ru_and_kk_fields(monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")
    ru = TutorAnswer("Ты ошибся в 計算 напряжения.", ["Переведи ток в амперы", "Умножь ток на 電阻",
                                                      "Сравни с ответом"], RU_CHECK)
    out, tr = run(ru, RU_WRONG)
    assert out.diagnosis == fallback_texts("ru", False, "physics")["diagnosis"]
    assert out.hint_steps == ["Переведи ток в амперы", "Сравни с ответом"] and tr["script_fields"] == 2
    kk = TutorAnswer("Сен кернеуді қате таптың.", ["Токты амперге айналдыр", "ไฟฟ้า кедергіге көбейт"], KK_CHECK)
    out, tr = run(kk, KK_WRONG)
    assert "ไฟฟ้า" not in json.dumps(out.to_dict(), ensure_ascii=False) and tr["script_fields"] == 1


def test_ru_latin_mix_in_steps_not_touched_and_clean_kk_not_touched():
    # смесь латиницы и кириллицы в шаге — правило только для kk (в ru вопрос — правило 2)
    ru = TutorAnswer("Ты ошибся в расчёте напряжения.", ["Найди напряжениe по закону Ома", "Сравни с ответом"],
                     RU_CHECK)
    out, tr = run(ru, RU_WRONG)
    assert out is ru and tr["script_fields"] == 0
    kk = TutorAnswer("Сен CO₂ мөлшерін pH-пен шатастырдың.", ["NaCl массасын M(NaCl) арқылы тап",
                                                             "Kₐ мәнін H₂SO₄ үшін жаз"], KK_CHECK)
    out, tr = run(kk, KK_WRONG)
    assert out is kk and tr["script_fields"] == 0


def test_script_detectors():
    assert foreign_script("漢字") and foreign_script("한국어") and foreign_script("カナ")
    assert foreign_script("مرحبا") and foreign_script("हिन्दी") and foreign_script("ไทย")
    assert foreign_script("ответ ٣") and foreign_script("ответ ３")       # неASCII-цифры
    assert not foreign_script("H₂SO₄, 10⁻⁴, Kₐ, λ = 500 нм, ⌊log₂ n⌋ + 1")
    assert mixed_script("Imпликация") and mixed_script("n(Зn)") and not mixed_script("NaCl мен HCl")


# ------------------------------------------------------------------ шаблоны

def _templates():
    for d, dd in ((CONSOLIDATE_STEPS, CONSOLIDATE_DEFAULT), (CHECK_BANK, CHECK_BANK_DEFAULT)):
        for v in list(d.values()) + [dd]:
            for lang, items in v.items():
                for t in items:
                    yield lang, t


def test_templates_clean():
    for lang, t in _templates():
        assert language_ok(TutorAnswer(t, [t, t], t), lang), t
        assert not mixed_script(t) and not re.search(r"\d", t), t
    for v in list(CHECK_BANK.values()) + [CHECK_BANK_DEFAULT]:
        for items in v.values():
            assert 4 <= len(items) <= 6 and all(q.endswith("?") for q in items)
            assert len(set(items)) == len(items)


def test_no_script_hits_on_references():
    """На эталонах data/*.csv ни одного срабатывания проверок письменности."""
    hits = []
    for path in list(ROOT.glob("data/*.csv")) + list(ROOT.glob("data/*/*.csv")):
        with path.open(encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                for key in ("ref_diagnosis", "ref_hints", "ref_check"):
                    text = row.get(key) or ""
                    if foreign_script(text) or (row.get("language") == "kk" and mixed_script(text)):
                        hits.append((path.name, row.get("id"), key))
    assert hits == []


# ------------------------------------------------------------------ сервис целиком

class Fixed:
    def __init__(self, raw):
        self.raw = raw

    def generate(self, row, fewshot):
        return self.raw


def test_tutor_applies_rules_and_counts(monkeypatch):
    monkeypatch.setenv("TUTOR_CONSOLIDATE", "1")
    raw = json.dumps({"diagnosis": "Верно: напряжение равно произведению тока на сопротивление.",
                      "hint_steps": ["I = U / R", "Ток мал"],
                      "check_question": "Какое напряжение на резисторе сопротивлением 820 Ом при токе 50 мА?"},
                     ensure_ascii=False)
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend = Fixed(raw)
    ans, _ = t.answer(RU_RIGHT)
    s = t.last_stats
    assert ans.hint_steps == CONSOLIDATE_STEPS["physics"]["ru"]
    assert ans.check_question in CHECK_BANK["physics"]["ru"]
    assert s["consolidated_steps"] == 3 and s["check_replaced"] == 1 and s["check_reason"] == "repeat"
    assert s["script_fields"] == 0
    assert language_ok(ans, "ru") and not leaks_answer(ans.text(), "41", RU_TASK)


def test_right_model_steps_kept_by_default(monkeypatch):
    """По умолчанию шаги модели для верного ответа не заменяются шаблоном, повторы убираются."""
    monkeypatch.delenv("TUTOR_CONSOLIDATE", raising=False)
    ans = TutorAnswer("Дұрыс: кернеу ток пен кедергінің көбейтіндісіне тең.",
                      ["I = U / R", "R₁ + R₂ = 7,1 кОм", "I = U / R"], KK_CHECK)
    out, tr = run(ans, KK_RIGHT)
    assert out.hint_steps == ["I = U / R", "R₁ + R₂ = 7,1 кОм"] and tr["consolidated_steps"] == 0
