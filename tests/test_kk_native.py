"""Казахские шаблоны и правила kk_fix после разбора носителем языка.

Шаблоны: без тавтологии «дұрыс … дұрыс жауаппен … дұрыс», задачу «шығарады» (не «шешеді»),
вопросы без калек; начальное «Дұрыс!» сохранено, на нём держится claims_right/reconcile_verdict.
Правила kk_fix: исправление срабатывает, правильный текст не меняется, на kk-полях эталонов,
синтетики и наборов проверки новые правила не меняют ни одного поля.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

from app import mistake
from app.kk_fix import (_WORD, KK_FORMS, _I_STEMS, _latin_i_word, fix_forms, fix_kk_text, fix_scripts,
                        fix_terms)
from app.leak import leaks_answer
from app.tutor import (CORRECT_WHY, FALLBACK, FALLBACK_CORRECT, SUBJECT_HINTS, TOPIC_DIAGNOSIS,
                       TutorAnswer, _topic_diagnosis, apply_mistake, claims_error, claims_right,
                       fallback_answer, is_fallback, language_ok, reconcile_verdict)

ROOT = Path(__file__).resolve().parent.parent
SUBJECTS = ("math", "physics", "chemistry", "informatics", "")
KK_TOPIC = "бөлшектерді қосу"


# ---------------------------------------------------------------- шаблоны tutor.py

def _kk_template_texts():
    yield FALLBACK["kk"]["diagnosis"]
    yield from FALLBACK["kk"]["hints"]
    yield FALLBACK["kk"]["check"]
    yield FALLBACK_CORRECT["kk"]["diagnosis"]
    yield from FALLBACK_CORRECT["kk"]["hints"]
    yield FALLBACK_CORRECT["kk"]["check"]
    for v in SUBJECT_HINTS.values():
        yield from v["kk"]
    for v in CORRECT_WHY.values():
        yield v["kk"]
    for v in TOPIC_DIAGNOSIS.values():
        yield v["kk"].format(topic=KK_TOPIC)
    for kind, t in mistake.TEMPLATES.items():
        yield from (t["kk"].values() if isinstance(t["kk"], dict) else t["kk"])


BAD_PHRASES = ("дұрыс жауаппен", "шешу жол", "Шешудің", "шешу тәсіл", "кіріс деректер", "теңгерім",
               "оның ережесін", "неге екенін", "сұрап тұр", "реті басқа", "қандай ретте", "керекті бірлік",
               "бірлікпен сұрай", "Шешуді қадам", "ізделетін шамаға")


@pytest.mark.parametrize("text", list(_kk_template_texts()))
def test_kk_templates_clean(text):
    for bad in BAD_PHRASES:
        assert bad not in text, (bad, text)
    assert fix_kk_text(text) == text          # шаблоны уже грамматически верны
    assert fix_scripts(text) == text
    # «Дұрыс» не больше двух раз в одной фразе (было три)
    assert len(re.findall(r"дұрыс", text, re.I)) <= 2, text


@pytest.mark.parametrize("subject", SUBJECTS)
@pytest.mark.parametrize("correct", [True, False])
def test_kk_fallback_language_and_verdict(subject, correct):
    ans = fallback_answer("kk", correct, subject)
    assert language_ok(ans, "kk") and is_fallback(ans)
    assert not any(ch.isdigit() for ch in ans.text())
    fields = (ans.diagnosis, *ans.hint_steps, ans.check_question)
    if correct:
        assert ans.diagnosis.startswith("Дұрыс! ")
        assert claims_right(ans.diagnosis)
        assert not any(claims_error(t) for t in fields), fields
    else:
        assert claims_error(ans.diagnosis) and not claims_right(ans.diagnosis)


def test_kk_fallback_texts_exact():
    assert FALLBACK_CORRECT["kk"]["diagnosis"] == \
        "Дұрыс! Жауабың сәйкес келді — шығару жолың дұрыс нәтижеге жеткізді."
    assert FALLBACK_CORRECT["kk"]["check"] == "Неліктен бұл есепке дәл осы тәсіл қолайлы?"
    assert FALLBACK["kk"]["diagnosis"] == \
        "Есепті шығарудың бір қадамында қате кеткен: шығару жолыңды есептің шартымен салыстырып көр."
    assert SUBJECT_HINTS["informatics"]["kk"][1] == \
        "Осы тәсілді ең қарапайым мысалға қолдансаң, дұрыс нәтиже шыға ма?"
    assert SUBJECT_HINTS["chemistry"]["kk"][1] == \
        "Реакция теңдеуі теңестірілген бе, зат мөлшерлерінің қатынасы коэффициенттерге сәйкес пе?"
    for v in CORRECT_WHY.values():
        assert v["kk"].startswith("Дұрыс! Жауабың сәйкес келді")


@pytest.mark.parametrize("correct", [True, False])
def test_kk_topic_diagnosis(correct):
    text = _topic_diagnosis("kk", correct, KK_TOPIC)
    assert text and KK_TOPIC in text
    ans = fallback_answer("kk", correct, "math", KK_TOPIC)
    assert ans.diagnosis == text and is_fallback(ans) and language_ok(ans, "kk")
    assert claims_right(text) == correct and not claims_error(text)


def test_kk_templates_never_leak():
    texts = list(_kk_template_texts())
    cases = [("Табыңыз.", c) for c in ("1", "2", "10", "100", "1000", "0", "-1", "0,5", "1/2", "3")]
    with open(ROOT / "data" / "check.csv", encoding="utf-8-sig") as fh:
        cases += [(r["task"], r["correct_answer"]) for r in csv.DictReader(fh) if r.get("language") == "kk"]
    for task, correct in cases:
        for t in texts:
            assert not leaks_answer(t, correct, task), (t, correct)
            assert not leaks_answer(t, correct, task, question=True), (t, correct)


# ---------------------------------------------------------------- reconcile_verdict и apply_mistake

def _row(student, correct="7", subject="math"):
    return {"language": "kk", "subject": subject, "topic": "", "level": "", "task": "3 + 4 неге тең?",
            "correct_answer": correct, "student_answer": student}


@pytest.mark.parametrize("subject", SUBJECTS)
def test_reconcile_right_student_gets_new_correct_text(subject):
    ans = TutorAnswer("Жауабыңда қате бар.", ["Қайта есепте"], "Қай жерде қателестің?")
    out = reconcile_verdict(ans, _row("7", subject=subject))
    assert out.diagnosis.startswith("Дұрыс!") and claims_right(out.diagnosis)
    assert out.check_question == FALLBACK_CORRECT["kk"]["check"]


def test_reconcile_wrong_student_told_right_gets_new_error_text():
    ans = TutorAnswer("Дұрыс! Жауабың дұрыс.", ["Тексер"], "Неге?")
    out = reconcile_verdict(ans, _row("9", subject=""))
    assert out.diagnosis == FALLBACK["kk"]["diagnosis"]


def test_apply_mistake_area_perimeter_kk(monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")
    row = {"id": "m2", "subject": "math", "language": "kk",
           "task": "Тіктөртбұрыштың ұзындығы 5 см, ені 8 см. Оның ауданын табыңыз.",
           "correct_answer": "40 см²", "student_answer": "26 см²"}
    ans = TutorAnswer("Сен тізімнің элементтерін қате санадың.", ["Тіктөртбұрыштың ұзындығы мен енін жаз",
                                                                 "Қандай формула керек екенін ойла"], "Неге?")
    out = apply_mistake(ans, row)
    assert out.diagnosis == "Сен периметрді тапқан сияқтысың, ал есепте аудан сұралған."
    assert language_ok(out, "kk") and not leaks_answer(out.text(), row["correct_answer"], row["task"])


def test_mistake_texts_kk_new_wording():
    t = mistake.TEMPLATES
    assert t["area_perimeter"]["kk"]["perimeter"] == "Сен ауданды тапқан сияқтысың, ал есепте периметр сұралған."
    assert t["order"]["kk"][0].startswith("Жауабың тым үлкен не тым кіші шықты")
    assert "бірнеше есе үлкен не кіші" in t["unit_scale"]["kk"][0]
    for kind in ("order", "unit_scale"):
        assert mistake.mentions(mistake.Mistake(kind, 0.9, {}), t[kind]["kk"][0])
    # модель пишет так же, как новый шаблон: тип ошибки распознаётся
    assert mistake.mentions(mistake.Mistake("order", 0.9, {}), "Жауабың тым кіші шықты.")


# ---------------------------------------------------------------- правила kk_fix

FIXES = [
    # 1. «мүлні болса» / «мүлде болса» -> «мүлде кездеспесе» (F2: 177, 814, 981, 1175)
    ("Егер ауру мүлні болса, ауру болу ықтималдығы қанша?", "Егер ауру мүлде кездеспесе, ауру болу ықтималдығы қанша?"),
    ("Егер ауру мүлде болса, тест нәтижесі қандай?", "Егер ауру мүлде кездеспесе, тест нәтижесі қандай?"),
    # 2. «қышқұр» -> «қышқыл» (1461)
    ("Әлсіз қышқұрдың диссоциация дәрежесін тап", "Әлсіз қышқылдың диссоциация дәрежесін тап"),
    ("Қышқұр ерітіндісі", "Қышқыл ерітіндісі"),
    # 3. 22,4 л/моль — молярлық көлем (72049)
    ("Көлемді 22,4 л/моль молярлық массасына бөл", "Көлемді 22,4 л/моль молярлық көлемге бөл"),
    ("22,4 л/моль молярлық массасын қолдан", "22,4 л/моль молярлық көлемін қолдан"),
    ("22,4 л/моль молярлық массасы", "22,4 л/моль молярлық көлемі"),
    ("22,4 л/моль молярлық масса", "22,4 л/моль молярлық көлем"),
    # 4. Ом как величина (70129)
    ("Ом-ы есептеу үшін кернеуді токқа бөл", "кедергіні есептеу үшін кернеуді токқа бөл"),
    ("Ом-ы: R = U / I", "Кедергі: R = U / I"),
    ("Алдымен Ом-ты есептеп, сосын қуатты тап", "Алдымен кедергіні есептеп, сосын қуатты тап"),
    ("Кернеуді тап. Ом-ы: R = U / I", "Кернеуді тап. Кедергі: R = U / I"),
    # 5. «таппамадың» -> «таппадың» (72049)
    ("Сен заттың массасын таппамадың", "Сен заттың массасын таппадың"),
    # 6. «жалғастар» -> «жалғастыр» (71021)
    ("Бөлінді нөлге тең болғанша жалғастар", "Бөлінді нөлге тең болғанша жалғастыр"),
    # 7. «қосылғылар» -> «қосылғыштар» (71051)
    ("Қалған қосылғыларды қос", "Қалған қосылғыштарды қос"),
    ("Барлық қосылғылар оң", "Барлық қосылғыштар оң"),
    # 8. «Куат» -> «Қуат» (70060)
    ("Куат — энергияға тәуелді", "Қуат — энергияға тәуелді"),
    ("Тоқтың куатын тап", "Тоқтың қуатын тап"),
    # 9. «ЕҚК» -> «ЭҚК» (70150)
    ("ЕҚК қалай өзгереді?", "ЭҚК қалай өзгереді?"),
    ("ЕҚК-ні тап", "ЭҚК-ні тап"),
]


@pytest.mark.parametrize("bad,good", FIXES)
def test_rule_fixes(bad, good):
    assert fix_kk_text(bad) == good
    assert fix_kk_text(good) == good          # повторно не меняется


@pytest.mark.parametrize("text", [
    "Егер ауру мүлде кездеспесе", "Ол мүлде басқа", "қышқыл", "қышқылдың", "Қышқылы",
    "молярлық массасына бөл", "M — молярлық масса, г/моль", "22,4 л/моль молярлық көлемге бөл",
    "Ом заңы", "12 Ом-нан", "8 Ом-ды қос", "R = 4 Ом-ды", "Ом-ды кОм-ға аудар", "Ом-ы", "Тізбектің Ом-ы: R = U / I",
    "кедергіні есептеу", "таппадың", "жалғастыр", "қосылғыштарды", "қосылғышқа", "Қуат", "қуатын",
    "ЭҚК", "ЭҚК-і 9 В", "ЕҚКА", "Жеке", "Импликация", "іздеу", "Іздеу",
])
def test_rules_leave_correct_text(text):
    assert fix_kk_text(text) == text


def test_ru_untouched():
    from app.kk_fix import fix_foreign
    for text in ("Куат", "ЕҚК", "Ом-ы есептеу"):
        assert fix_foreign(text, "ru") == text


# 10. Латинская «I» в начале кириллического слова (71111)
@pytest.mark.parametrize("bad,good", [
    ("Imпликация ақиқат", "Импликация ақиқат"),
    ("Iмпликацияны тексер", "Импликацияны тексер"),
    ("Iнтегралды есепте", "Интегралды есепте"),
    ("Iндекс нөлден басталады", "Индекс нөлден басталады"),
    ("Iтерация саны", "Итерация саны"),
    ("IМПЛИКАЦИЯ", "ИМПЛИКАЦИЯ"),
])
def test_latin_i_fixed(bad, good):
    assert fix_scripts(bad) == good


@pytest.mark.parametrize("text", [
    "Iздеу аймағы",        # казахское «І»: не угадываем
    "Iшкі цикл",
    "Iс", "Iон", "IP-адрес", "I = U / R", "I₁ + I₂", "Imagine", "Iмбирь", "Iqпликация",
])
def test_latin_i_left_alone(text):
    assert fix_scripts(text) == text


# ---------------------------------------------------------------- эталоны и синтетика

def _kk_fields():
    files = [*sorted((ROOT / "data").glob("*.csv")), *sorted((ROOT / "data" / "synth").glob("*.csv")),
             *sorted((ROOT / "data" / "eval").glob("*.csv"))]
    for path in files:
        with open(path, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("language") != "kk":
                    continue
                for key in ("task", "ref_diagnosis", "ref_hints", "ref_check"):
                    if row.get(key):
                        yield row[key]


def test_new_rules_change_no_reference_field():
    fields = list(_kk_fields())
    assert len(fields) > 10_000
    changed = [t for t in fields if fix_terms(t) != t or fix_forms(t) != t
               or any(_latin_i_word(w) for w in _WORD.findall(t))]
    assert changed == []


def test_bad_forms_absent_good_forms_present_in_references():
    blob = "\n".join(_kk_fields())
    for bad in (r"мүл(?:ні|де)\s+болса", "қышқұр", r"л/моль\s+молярлық\s+масса", r"(?<!\d)(?<!\d )Ом-",
                "таппамад", r"(?<![\w-])жалғастар(?![\w-])", r"қосылғы(?!ш)", r"(?<![\w-])[Кк]уат", "ЕҚК",
                r"I[а-яәғқңөұүһі]"):
        assert not re.search(bad, blob), bad
    for good in ("мүлде кездеспесе", "қышқыл", "л/моль молярлық көлем", "кедергіні", "таппадың",
                 "жалғастыр", "қосылғыш", "қуат", "ЭҚК", "импликация"):
        assert good in blob.lower() or good in blob, good


def test_i_stems_come_from_references_and_never_clash_with_kazakh_i():
    words = {w.lower() for w in re.findall(r"[^\W\d_]+", "\n".join(_kk_fields()))}
    for stem in _I_STEMS:
        assert any(w.startswith(stem) for w in words), stem
        assert not any(w.startswith("і" + stem[1:]) for w in words), stem


def test_kk_forms_keeps_mulde_word():
    assert KK_FORMS["мүлні"] == "мүлде"
