"""Согласование вердикта: ответ модели не спорит с проверкой совпадения ответов.

Ученик прав, а модель выдумывает ошибку -> запасной ответ «верно»; ученик неправ (числа), а модель
говорит «верно» -> запасной ответ «неверно». Отрицания («ошибок нет», «қате жоқ») не срабатывают.
Проверка student_is_right на данных: ни одного ложного «верно».
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import tutor as T  # noqa: E402
from app.tutor import (Tutor, TutorAnswer, claims_error, claims_right, fallback_answer,  # noqa: E402
                       reconcile_verdict, student_is_right, student_surely_wrong, to_compact)


def row(lang="ru", student="7", correct="7", subject="math"):
    return {"language": lang, "subject": subject, "topic": "", "level": "", "task": "Сколько будет 3 + 4?",
            "correct_answer": correct, "student_answer": student}


class Stub:
    deterministic = True

    def __init__(self, text):
        self.text = text

    def generate(self, row, fewshot):
        return self.text


def run(ans: TutorAnswer, r: dict, mode: str) -> TutorAnswer:
    t = Tutor(backend="rule")
    t.output = mode
    t.backend = Stub(json.dumps(ans.to_dict(), ensure_ascii=False) if mode == "json" else to_compact(ans))
    out, _ = t.answer(r)
    return out


@pytest.mark.parametrize("text", ["В решении есть ошибка.", "Ты ошибся в знаке.", "Ответ неверный.",
                                  "Это неправильно: сложи ещё раз.", "Не так: проверь сложение.",
                                  "Жауабың қате.", "Жауабың дұрыс емес.", "Шешуде қателік бар.",
                                  "Қателестің, қайта есепте."])
def test_claims_error_true(text):
    assert claims_error(text)


@pytest.mark.parametrize("text", ["Ошибок нет, всё верно.", "Нет ошибки в решении.", "В решении ошибок не было.",
                                  "Проверь, нет ли ошибки.", "Ошибки не допущено.", "Қате жоқ.",
                                  "Қателеспедің, жарайсың.", "Қатесіз шештің.", "Бұл қате емес.",
                                  "Қате жасаған жоқсың.", "Ответ верный.", "Жауабың дұрыс."])
def test_claims_error_negation_and_plain_right(text):
    assert not claims_error(text)


def test_fallback_correct_texts_do_not_claim_error():
    for lang in ("ru", "kk"):
        for subject in ("", "math", "physics", "chemistry", "biology"):
            a = fallback_answer(lang, True, subject)
            assert not any(claims_error(x) for x in (a.diagnosis, *a.hint_steps, a.check_question))


def test_claims_right():
    assert claims_right("Верно! Ответ совпадает.") and claims_right("Жауабың дұрыс.")
    assert not claims_right("Ответ неверный: ошибка в знаке.")
    assert not claims_right("Жауабың дұрыс емес.")


@pytest.mark.parametrize("mode", ["json", "compact"])
@pytest.mark.parametrize("lang,diag,steps,check", [
    ("ru", "В решении есть ошибка: ты неверно сложил.", ["Пересчитай сумму", "Сравни с условием"], "Где ошибка?"),
    ("kk", "Жауабың қате: қосуда қателестің.", ["Қосындыны қайта есепте", "Шартпен салыстыр"], "Қате қайда?"),
])
def test_right_student_with_invented_error_is_replaced(mode, lang, diag, steps, check, monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")  # прежнее поведение: весь ответ запасной
    r = row(lang, "7", "7")
    out = run(TutorAnswer(diag, steps, check), r, mode)
    fb = fallback_answer(lang, True, "math")
    assert out.diagnosis == fb.diagnosis and out.hint_steps == fb.hint_steps
    assert len(out.hint_steps) >= 2 and not claims_error(out.text())
    assert "7" not in out.text().replace("3 + 4", "")  # ответ не раскрыт


@pytest.mark.parametrize("mode", ["json", "compact"])
def test_right_student_without_error_claim_is_kept(mode):
    ans = TutorAnswer("Ответ совпадает с верным: ты правильно сложил слагаемые.",
                      ["Объясни, как ты складывал", "Проверь обратным действием"], "Чему равно 4 + 5?")
    out = run(ans, row("ru", "7", "7"), mode)
    assert out.diagnosis == ans.diagnosis


@pytest.mark.parametrize("mode", ["json", "compact"])
def test_right_student_negated_error_is_kept(mode):
    ans = TutorAnswer("Ошибок нет: ты правильно сложил слагаемые.",
                      ["Объясни, как ты складывал", "Проверь обратным действием"], "Чему равно 4 + 5?")
    assert run(ans, row("ru", "7", "7"), mode).diagnosis == ans.diagnosis
    ans = TutorAnswer("Қате жоқ: қосындыны дұрыс таптың.",
                      ["Қалай қосқаныңды түсіндір", "Кері амалмен тексер"], "4 + 5 неше болады?")
    assert run(ans, row("kk", "7", "7"), mode).diagnosis == ans.diagnosis


@pytest.mark.parametrize("mode", ["json", "compact"])
@pytest.mark.parametrize("lang,diag", [("ru", "Верно! Ты решил всё правильно."), ("kk", "Жауабың дұрыс, жарайсың.")])
def test_wrong_student_told_right_is_replaced(mode, lang, diag):
    ans = TutorAnswer(diag, ["Объясни шаги" if lang == "ru" else "Қадамдарды түсіндір",
                             "Проверь результат" if lang == "ru" else "Нәтижені тексер"],
                      "Чему равно 4 + 5?" if lang == "ru" else "4 + 5 неше болады?")
    out = run(ans, row(lang, "5", "7"), mode)
    fb = fallback_answer(lang, False, "math")
    assert out.diagnosis == fb.diagnosis


def test_wrong_student_with_error_claim_is_kept():
    ans = TutorAnswer("Ответ неверный: ты забыл сложить второе слагаемое.",
                      ["Выпиши слагаемые", "Сложи по разрядам"], "Чему равно 3 + 3?")
    assert run(ans, row("ru", "5", "7"), "json").diagnosis == ans.diagnosis


def test_unrecognised_free_text_is_not_forced_wrong():
    # «x = 7» вместо «7»: student_is_right не узнал, но это не число-число -> модель не переписываем
    r = row("ru", "x = 7", "7")
    ans = TutorAnswer("Верно! Ты нашёл значение.", ["Объясни шаги", "Проверь подстановкой"], "Чему равно x + 1?")
    assert not student_surely_wrong(r)
    assert reconcile_verdict(ans, r) is ans


def test_units_conflict_is_not_right():
    assert student_is_right({"correct_answer": "12 Ом", "student_answer": "12 Ом"})
    assert student_is_right({"correct_answer": "12 Ом", "student_answer": "12"})
    assert student_is_right({"correct_answer": "3,28 В", "student_answer": "3.28 В"})
    for c, s in [("5 м", "5 км"), ("5 км/ч", "5 м/с"), ("5 кг", "5 г"), ("5 с", "5 мс"), ("12 Ом", "12 кОм")]:
        assert not student_is_right({"correct_answer": c, "student_answer": s}), (c, s)
        assert student_surely_wrong({"correct_answer": c, "student_answer": s}), (c, s)


@pytest.mark.parametrize("c,s", [("3,28", "3.28"), ("41", " 41 "), ("41", "41,00"), ("0,5", "1/2"),
                                 ("50%", "50 %"), ("1 1/2", "1,5"), ("1000", "1 000"), ("-4", "−4")])
def test_equivalent_notations_are_right(c, s):
    assert student_is_right({"correct_answer": c, "student_answer": s})


def test_no_false_right_on_project_data():
    """Ученик неправ по is_correct, а student_is_right говорит «верно» — таких записей быть не должно."""
    files = [ROOT / "data" / "train.csv", ROOT / "data" / "check.csv", ROOT / "data" / "eval" / "unseen_courses.csv",
             ROOT / "data" / "synth" / "holdout_topics.csv", ROOT / "data" / "synth" / "synth_final.csv",
             ROOT / "data" / "synth" / "tasks_new_topics.csv"]
    seen = 0
    for f in files:
        if not f.exists():
            continue
        for r in csv.DictReader(open(f, encoding="utf-8", newline="")):
            flag = str(r.get("is_correct", "")).strip().lower()
            if flag not in ("true", "false", "1", "0"):
                continue
            seen += 1
            assert student_is_right(r) == (flag in ("true", "1")), (f.name, r.get("id"))
    assert seen > 1000
