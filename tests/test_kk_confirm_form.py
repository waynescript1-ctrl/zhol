"""kk-правила post_quality: подтверждение верного ответа без выдуманной формулы, kk-вопрос
без вопросительной формы, русская тема в казахском шаблоне. Каждое правило срабатывает
и не срабатывает; на эталонах data/*.csv срабатываний нет."""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.leak import leaks_answer
from app.tutor import (CHECK_BANK, CONSOLIDATE_STEPS, CORRECT_WHY, FALLBACK_CORRECT, TutorAnswer, _topic_diagnosis, claims_right,
                       fallback_texts, kk_question_form, language_ok, post_quality, post_stats,
                       unverified_confirmation)

ROOT = Path(__file__).resolve().parent.parent

KK_TASK = "Кедергісі 150 Ом резистор арқылы 50 мА ток өтеді. Резистордағы кернеуді табыңыз."
KK_RIGHT = {"id": "k", "subject": "physics", "language": "kk", "task": KK_TASK,
            "correct_answer": "7,5", "student_answer": "7,5"}
KK_WRONG = dict(KK_RIGHT, student_answer="3")
RU_RIGHT = {"id": "r", "subject": "physics", "language": "ru",
            "task": "Через резистор сопротивлением 150 Ом течёт ток 50 мА. Найдите напряжение.",
            "correct_answer": "7,5", "student_answer": "7,5"}
STEPS = list(CONSOLIDATE_STEPS["physics"]["kk"])  # шаги закрепления: правило 1 их не меняет
KK_CHECK = "Ток екі есе артса, кернеу қалай өзгереді?"


def run(ans: TutorAnswer, row: dict) -> tuple[TutorAnswer, dict]:
    trace: dict = {}
    return post_quality(ans, row, trace), trace


def _kk_refs():
    for path in list(ROOT.glob("data/*.csv")) + list(ROOT.glob("data/*/*.csv")):
        with path.open(encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("language") == "kk" and row.get("ref_diagnosis"):
                    yield path.name, row


# ------------------------------------------------------------------ 4. «Дұрыс: <формула>»

@pytest.mark.parametrize("diag", ["Дұрыс: V = I·t / C.", "Дұрыс: M = 60, n = 6, m = 120.",
                                  "Дұрыс: сен 270₈ санын 2-ге бөліп, разрядтарды кері кестемен қалдырдың.",
                                  "дұрыс — N = (m/M)·k"])
def test_unverified_formula_confirmation_replaced(diag, monkeypatch):
    monkeypatch.setenv("TUTOR_CONFIRM_REPLACE", "1")
    out, tr = run(TutorAnswer(diag, STEPS, KK_CHECK), KK_RIGHT)
    assert out.diagnosis == CORRECT_WHY["physics"]["kk"] and tr["confirm_replaced"] == 1
    assert out.hint_steps == STEPS and out.check_question == KK_CHECK
    assert claims_right(out.diagnosis) and language_ok(out, "kk")
    assert post_stats(tr)["confirm_replaced"] == 1


@pytest.mark.parametrize("diag", [
    "Дұрыс: сен мүмкін мәндер облысын ескеріп, теңдеуді шештің.",   # словами, без формулы
    "Дұрыс: CH₄ жетіспейді, есеп сол бойынша жүргізіледі.",          # только название вещества
    "Дұрыс! Жауабың сәйкес келді: заңның формуласы дұрыс таңдалған.",  # шаблон
    "Сен кернеуді токқа бөлдің: U = I·R.",                            # не подтверждение
])
def test_confirmation_without_formula_kept(diag):
    ans = TutorAnswer(diag, STEPS, KK_CHECK)
    out, tr = run(ans, KK_RIGHT)
    assert out.diagnosis == diag and tr["confirm_replaced"] == 0


def test_rule_only_for_kk_and_right_student():
    ans = TutorAnswer("Дұрыс: V = I·t / C.", STEPS, KK_CHECK)
    out, tr = run(ans, KK_WRONG)
    assert out.diagnosis == ans.diagnosis and tr["confirm_replaced"] == 0
    ru = TutorAnswer("Верно: U = I·R.", ["Переведи миллиамперы в амперы перед умножением на сопротивление",
                                         "Умножь силу тока на сопротивление резистора"],
                     "Как изменится напряжение, если ток увеличить вдвое?")
    out, tr = run(ru, RU_RIGHT)
    assert out.diagnosis == ru.diagnosis and tr["confirm_replaced"] == 0


def test_reference_formula_kept():
    """Формула, которая дословно есть в эталоне верного ответа, остаётся."""
    with (ROOT / "data" / "train.csv").open(encoding="utf-8-sig") as f:
        ref = next(r for r in csv.DictReader(f) if r["language"] == "kk" and r["is_correct"] == "true"
                   and r["ref_diagnosis"].startswith("Дұрыс") and "=" in r["ref_diagnosis"])
    assert not unverified_confirmation(ref["ref_diagnosis"])
    row = dict(ref, student_answer=ref["correct_answer"])
    out, tr = run(TutorAnswer(ref["ref_diagnosis"], STEPS, KK_CHECK), row)
    assert out.diagnosis == ref["ref_diagnosis"] and tr["confirm_replaced"] == 0


def test_no_confirmation_hits_on_references():
    hits = [(name, r.get("id")) for name, r in _kk_refs()
            if r.get("is_correct") == "true" and unverified_confirmation(r["ref_diagnosis"])]
    assert hits == []


def test_confirmation_texts_clean():
    for subj in list(CORRECT_WHY) + ["history", ""]:
        text = CORRECT_WHY.get(subj, {}).get("kk") or FALLBACK_CORRECT["kk"]["diagnosis"]
        assert not unverified_confirmation(text) and claims_right(text)
        assert language_ok(TutorAnswer(text, STEPS, KK_CHECK), "kk")
        assert not leaks_answer(text, "7,5", KK_TASK)


# ------------------------------------------------------------------ 2. kk-вопрос не по форме

@pytest.mark.parametrize("q", ["H₂SO₄ 19,5 г-нан 20,0 г-ға дейін зат мөлшері өзгереді?",
                               "Ерітіндідегі заттың массасын ерітінді массасына бөл?",
                               "Егер заттың массасын тапса, O₂ газының молярлық массасын таппадың?"])
def test_kk_statement_with_question_mark_replaced(q, monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")  # прежнее поведение
    out, tr = run(TutorAnswer("Сен кернеуді қате таптың.", STEPS, q), KK_WRONG)
    assert out.check_question in CHECK_BANK["physics"]["kk"] and tr["check_reason"] == "form"
    assert kk_question_form(out.check_question)


@pytest.mark.parametrize("q", [KK_CHECK, "Теріс санның log₂ мәні бар ма?", "Ал сенің тәсілің бойынша ше?",
                               "Егер ток 2 есе аз болса, кернеу қандай болады?",
                               "0 → 0 неге тең? Ал «0 және 0» ше?", "Нәтиже 100-ден аса ма?",
                               "Неліктен есептеу зат мөлшері арқылы жүргізіледі?"])
def test_kk_real_questions_kept(q):
    assert kk_question_form(q)
    out, tr = run(TutorAnswer("Сен кернеуді қате таптың.", STEPS, q), KK_WRONG)
    assert out.check_question == q and tr["check_replaced"] == 0


def test_form_rule_not_for_ru():
    q = "Масса вещества изменится?"
    out, tr = run(TutorAnswer("Верно: U = I·R.", ["a b c d", "e f g h"], q), RU_RIGHT)
    assert tr["check_reason"] != "form"


def test_kk_reference_questions_have_question_form():
    """Все kk-эталоны проверочного вопроса со знаком «?» — вопросы по форме."""
    bad = [(name, r.get("id"), r["ref_check"]) for name, r in _kk_refs()
           if (r.get("ref_check") or "").strip().endswith("?") and not kk_question_form(r["ref_check"])]
    assert bad == []


def test_post_quality_untouched_on_kk_references():
    """Эталон как ответ: новые правила не срабатывают ни разу."""
    from app.tutor import ref_answer
    fired = []
    for name, r in _kk_refs():
        trace: dict = {}
        post_quality(ref_answer(r), r, trace)
        if trace["confirm_replaced"] or trace["check_reason"] == "form":
            fired.append((name, r.get("id")))
    assert fired == []


# ------------------------------------------------------------------ русская тема в kk-шаблоне

@pytest.mark.parametrize("correct", [True, False])
def test_russian_topic_not_inserted_in_kk(correct):
    assert _topic_diagnosis("kk", correct, "формула Байеса") == ""
    fb = fallback_texts("kk", correct, "math", "формула Байеса")
    assert "Байеса" not in fb["diagnosis"]
    assert language_ok(TutorAnswer(fb["diagnosis"], fb["hints"], fb["check"]), "kk")
    assert _topic_diagnosis("kk", correct, "бөлшектерді қосу")            # казахская тема — как раньше
    assert "формула Байеса" in _topic_diagnosis("ru", correct, "формула Байеса")


def test_confirmation_kept_by_default(monkeypatch):
    """По умолчанию подтверждение модели не заменяется шаблоном: шаблон не засчитывается как ответ модели."""
    monkeypatch.delenv("TUTOR_CONFIRM_REPLACE", raising=False)
    out, tr = run(TutorAnswer("Дұрыс: h = 2,5R.", STEPS, KK_CHECK), KK_RIGHT)
    assert out.diagnosis == "Дұрыс: h = 2,5R." and tr["confirm_replaced"] == 0
