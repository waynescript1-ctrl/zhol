"""Текст модели не заменяется шаблоном, если плохое можно убрать по предложению или слову.

По умолчанию (без TUTOR_TEMPLATE_FILL=1): согласование вердикта, язык, утечка ответа, письменность,
тип ошибки и kk-вопрос без частицы оставляют поля модели, а шаблон ставится, только если от поля
ничего не осталось. Утечка ответа и чужой язык по-прежнему не допускаются. Ответ, который спорит
с проверкой ответов или после правок остался бы с шаблоном, получает не больше одного повтора генерации."""
from __future__ import annotations

import json

import pytest

from app import mistake
from app.leak import leaks_answer
from app.tutor import (CHECK_BANK, FALLBACK, FALLBACK_CORRECT, VERDICT_NOTE, Tutor, TutorAnswer,
                       answer_is_fallback, claims_error, claims_right, fallback_texts, force_language,
                       foreign_script, language_ok, mixed_script, post_quality, reconcile_verdict, remove_leaks,
                       strip_script, template_fields)


@pytest.fixture(autouse=True)
def _default(monkeypatch):
    for key in ("TUTOR_TEMPLATE_FILL", "TUTOR_CONSOLIDATE", "TUTOR_CONFIRM_REPLACE"):
        monkeypatch.delenv(key, raising=False)


def row(lang="ru", student="7", correct="7", subject="math", task="Сколько будет 3 + 4?"):
    return {"language": lang, "subject": subject, "topic": "", "level": "", "task": task,
            "correct_answer": correct, "student_answer": student}


# ------------------------------------------------------------------ вердикт

def test_right_student_error_sentence_dropped_confirmation_kept():
    ans = TutorAnswer("Ответ верный: ты правильно сложил слагаемые. Ошибка могла бы быть в переносе.",
                      ["Объясни, как ты складывал единицы", "Найди, где ты ошибся"], "Где ошибка?")
    out = reconcile_verdict(ans, row())
    assert out.diagnosis == "Ответ верный: ты правильно сложил слагаемые."
    assert out.hint_steps[0] == "Объясни, как ты складывал единицы" and len(out.hint_steps) == 2
    assert out.hint_steps[1] in FALLBACK_CORRECT["ru"]["hints"]
    assert out.check_question == FALLBACK_CORRECT["ru"]["check"]
    assert not any(claims_error(t) for t in (out.diagnosis, *out.hint_steps, out.check_question))
    assert not answer_is_fallback(True, out)


def test_right_student_error_only_in_step_keeps_diagnosis():
    ans = TutorAnswer("Ты правильно применил переместительный закон сложения.",
                      ["Объясни, как ты складывал единицы", "Найди, где ты ошибся", "Проверь сумму вычитанием"],
                      "Чему равно 4 + 5?")
    out = reconcile_verdict(ans, row())
    assert out.diagnosis == ans.diagnosis and out.check_question == ans.check_question
    assert out.hint_steps == ["Объясни, как ты складывал единицы", "Проверь сумму вычитанием"]
    assert template_fields(out) == 0


@pytest.mark.parametrize("lang,diag,steps,check", [
    ("ru", "В решении есть ошибка: ты неверно сложил.", ["Пересчитай сумму по разрядам", "Сравни с условием задачи"],
     "Чему равно 4 + 5?"),
    ("kk", "Жауабың қате: қосуда қателестің.", ["Қосындыны разрядтар бойынша қайта есепте",
                                                 "Шартпен салыстырып шық"], "4 + 5 неше болады?"),
])
def test_right_student_only_diagnosis_replaced(lang, diag, steps, check):
    out = reconcile_verdict(TutorAnswer(diag, steps, check), row(lang))
    assert out.diagnosis == fallback_texts(lang, True, "math")["diagnosis"] and claims_right(out.diagnosis)
    assert out.hint_steps == steps and out.check_question == check
    assert not answer_is_fallback(True, out)


def test_wrong_student_right_sentence_dropped():
    r = row(student="5")
    out = reconcile_verdict(TutorAnswer("Верно! Но ты ошибся в знаке при переносе слагаемого.",
                                        ["Выпиши слагаемые", "Сложи по разрядам"], "Чему равно 3 + 3?"), r)
    assert out.diagnosis == "Но ты ошибся в знаке при переносе слагаемого."
    out = reconcile_verdict(TutorAnswer("Верно! Ты всё решил.", ["Выпиши слагаемые", "Сложи по разрядам"],
                                        "Чему равно 3 + 3?"), r)
    assert out.diagnosis == fallback_texts("ru", False, "math")["diagnosis"]
    assert out.hint_steps == ["Выпиши слагаемые", "Сложи по разрядам"] and out.check_question == "Чему равно 3 + 3?"


def test_template_fill_restores_whole_fallback(monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")
    ans = TutorAnswer("В решении есть ошибка.", ["Пересчитай сумму по разрядам", "Сравни с условием"], "Где?")
    out = reconcile_verdict(ans, row())
    assert answer_is_fallback(True, out)


class Seq:
    """Бэкенд с очередью ответов; запоминает строки запроса."""
    deterministic = True

    def __init__(self, *answers):
        self.answers = [json.dumps(a.to_dict(), ensure_ascii=False) for a in answers]
        self.rows = []

    def generate(self, row, fewshot):
        self.rows.append(row)
        return self.answers[min(len(self.rows), len(self.answers)) - 1]


def tutor(backend) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend = backend
    return t


def test_verdict_conflict_gets_one_retry_with_note():
    bad = TutorAnswer("В решении есть ошибка: ты неверно сложил.", ["Пересчитай сумму", "Сравни с условием"],
                      "Где ошибка?")
    good = TutorAnswer("Ответ верный: ты правильно сложил три и четыре.",
                       ["Объясни, как ты складывал", "Проверь сумму вычитанием"], "Чему равно 4 + 5?")
    b = Seq(bad, good)
    t = tutor(b)
    out, _ = t.answer(row())
    assert out == good and len(b.rows) == 2
    assert b.rows[1]["_verdict_note"] == VERDICT_NOTE["ru", True] and "_verdict_note" not in b.rows[0]
    s = t.last_stats
    assert s["retried"] and s["retry_reason"] == "verdict" and s["used_retry"] and not s["fallback"]


def test_verdict_retry_failed_keeps_model_steps():
    bad = TutorAnswer("В решении есть ошибка: ты неверно сложил.", ["Пересчитай сумму по разрядам",
                                                                    "Сравни с условием задачи"], "Чему равно 4 + 5?")
    b = Seq(bad)
    t = tutor(b)
    out, _ = t.answer(row())
    assert len(b.rows) == 2  # ровно один повтор
    assert claims_right(out.diagnosis) and out.hint_steps == bad.hint_steps
    assert not t.last_stats["fallback"]


# ------------------------------------------------------------------ язык

def test_force_language_keeps_own_sentences():
    ans = TutorAnswer("Ты ошибся в знаке при переносе. Жауабыңды тексер.",
                      ["Check the sign now. Проверь знак у второго слагаемого", "Түбірлерді тексер"],
                      "Какой знак получится? Бұл дұрыс па?")
    out = force_language(ans, "ru")
    assert out.diagnosis == "Ты ошибся в знаке при переносе."
    assert out.hint_steps[0] == "Проверь знак у второго слагаемого" and len(out.hint_steps) == 2
    assert out.check_question == "Какой знак получится?"
    assert language_ok(out, "ru")


def test_force_language_falls_back_when_nothing_left():
    out = force_language(TutorAnswer("Жауабыңды тексер.", ["Түбірлерді тексер", "Қайта сана"], "Неше?"), "ru")
    assert out.diagnosis == FALLBACK["ru"]["diagnosis"] and language_ok(out, "ru")


# ------------------------------------------------------------------ утечка ответа

LEAK_ROW = row(student="48", correct="42", task="Найдите произведение 6 и 7.")


def test_leaking_sentence_dropped_rest_kept():
    ans = TutorAnswer("Ты сложил числа вместо умножения. Правильный ответ 42.",
                      ["Вспомни, что значит произведение. Получится 42", "Умножь 6 на 7 столбиком"],
                      "Сколько будет 6 · 8?")
    out = remove_leaks(ans, LEAK_ROW)
    assert out.diagnosis == "Ты сложил числа вместо умножения."
    assert out.hint_steps[0] == "Вспомни, что значит произведение."
    for t in (out.diagnosis, *out.hint_steps):
        assert not leaks_answer(t, "42", LEAK_ROW["task"])
    assert not leaks_answer(out.check_question, "42", LEAK_ROW["task"], question=True)


def test_single_leaking_sentence_still_replaced():
    out = remove_leaks(TutorAnswer("Ответ 42.", ["Умножь 6 на 7", "Проверь делением"], "Сколько будет 6 · 8?"),
                       LEAK_ROW)
    assert out.diagnosis == fallback_texts("ru", False, "math")["diagnosis"]


# ------------------------------------------------------------------ тип ошибки

MISTAKE_ROW = {"id": "m1", "subject": "math", "language": "ru",
               "task": "Длина прямоугольника 5 см, ширина 8 см. Найдите площадь прямоугольника.",
               "correct_answer": "40 см²", "student_answer": "26 см²"}


def test_mistake_keeps_own_diagnosis_replaces_template():
    from app.tutor import apply_mistake
    own = TutorAnswer("Ты неправильно посчитал элементы списка и перепутал индексы.",
                      ["Выпиши длину и ширину прямоугольника", "Подумай, какая формула нужна для ответа"], "Что?")
    trace: dict = {}
    assert apply_mistake(own, MISTAKE_ROW, trace) is own and trace["mistake_fields"] == 0
    fb = TutorAnswer(fallback_texts("ru", False, "math")["diagnosis"], own.hint_steps, "Что?")
    out = apply_mistake(fb, MISTAKE_ROW)
    assert out.diagnosis == mistake.TEMPLATES["area_perimeter"]["ru"]["area"]


# ------------------------------------------------------------------ письменность

KK_ROW = row("kk", "3", "7,5", "physics", "Кедергісі 150 Ом резистор арқылы 50 мА ток өтеді. Кернеуді табыңыз.")
RU_ROW = row("ru", "16400", "41", "physics", "Через резистор 820 Ом течёт ток 50 мА. Найдите напряжение.")
KK_CHECK = "Ток екі есе артса, кернеу қалай өзгереді?"
RU_CHECK = "Как изменится напряжение, если ток увеличить вдвое?"


def test_kk_mixed_word_removed_from_diagnosis():
    ans = TutorAnswer("Сен Imпликацияны қате оқыдың.", ["Ақиқат кестесін толық жаз", "Әр жолды жеке тексер"],
                      KK_CHECK)
    trace: dict = {}
    out = post_quality(ans, KK_ROW, trace)
    assert out.diagnosis == "Сен қате оқыдың." and trace["script_fields"] == 1


def test_kk_mixed_sentence_dropped():
    ans = TutorAnswer("Сен импликацияны қате оқыдың. Imпликация тек 1 → 0 жағдайында жалған.",
                      ["Ақиқат кестесін толық жаз", "Әр жолды жеке тексер"], KK_CHECK)
    assert post_quality(ans, KK_ROW).diagnosis == "Сен импликацияны қате оқыдың."


def test_foreign_script_words_stripped():
    ru = TutorAnswer("Ты ошибся в 計算 напряжения.", ["Переведи ток в амперы", "Умножь ток на 電阻"], RU_CHECK)
    out = post_quality(ru, RU_ROW)
    assert out.diagnosis == "Ты ошибся в напряжения."
    assert out.hint_steps == ["Переведи ток в амперы", "Умножь ток на"]
    assert not foreign_script(out.text()) and language_ok(out, "ru")


def test_check_with_foreign_word_kept_glued_word_replaced():
    out = post_quality(TutorAnswer("Ты ошибся в расчёте.", ["Переведи ток в амперы", "Умножь ток"],
                                   "Как изменится 电压, если ток увеличить?"), RU_ROW)
    assert out.check_question == "Как изменится, если ток увеличить?"
    trace: dict = {}
    out = post_quality(TutorAnswer("Сен кернеуді қате таптың.", ["Токты амперге айналдыр", "Кедергіге көбейт"],
                                   "Екілік іздеу 100 санын құيدан келген массивте неше салыстыру керек?"),
                       KK_ROW, trace)
    assert out.check_question in CHECK_BANK["physics"]["kk"] and trace["check_reason"] == "script"


def test_strip_script_never_glues_digits():
    assert strip_script("Ответ 4 ٣ 2 получен.", mixed=False) == "Ответ 4 2 получен."
    assert strip_script("Ответ 4٣2 получен верно.", mixed=False) == "Ответ получен верно."  # слово целиком
    assert strip_script("Ответ 4٣2 получен верно.", mixed=False, words=False) == ""
    assert strip_script("計算", mixed=False) == ""
    assert not mixed_script(strip_script("Сен Imпликацияны қате оқыдың.", mixed=True))


def test_leaking_strip_result_rejected():
    r = row("ru", "5", "42", "math", "Найдите 6 · 7.")
    out = post_quality(TutorAnswer("Получится ٤ 42 ровно столько.", ["Умножь шесть на семь", "Проверь делением"],
                                   "Чему равно 6 · 8?"), r)
    assert not leaks_answer(out.diagnosis, "42", r["task"])


# ------------------------------------------------------------------ kk-вопрос без частицы

def test_kk_statement_question_kept_by_default():
    q = "H₂SO₄ 19,5 г-нан 20,0 г-ға дейін зат мөлшері өзгереді?"
    trace: dict = {}
    out = post_quality(TutorAnswer("Сен кернеуді қате таптың.", ["Токты амперге айналдыр", "Кедергіге көбейт"], q),
                       KK_ROW, trace)
    assert out.check_question == q and trace["check_replaced"] == 0


# ------------------------------------------------------------------ шаблоны и заголовок

def test_all_template_answer_is_marked():
    diag = mistake.TEMPLATES["area_perimeter"]["ru"]["area"]
    ans = TutorAnswer(diag, list(fallback_texts("ru", False, "math")["hints"][:2]), CHECK_BANK["math"]["ru"][0])
    assert template_fields(ans) == 4 and answer_is_fallback(True, ans)
    own = TutorAnswer(diag, ["Свой шаг модели про площадь", fallback_texts("ru", False)["hints"][0]],
                      CHECK_BANK["math"]["ru"][0])
    assert not answer_is_fallback(True, own)


# ------------------------------------------------------------------ повтор при шаблоне

class Temp(Seq):
    deterministic = False

    def generate(self, row, fewshot, temperature=None):
        return super().generate(row, fewshot)


def test_template_retry_picks_own_question():
    task = "Сложите двоичные числа 1101010₂ и 110₂."
    r = row("ru", "1110001", "1110000", "informatics", task)
    repeat = TutorAnswer("Ты сложил разряды без переноса единицы.",
                         ["Сложи разряды справа налево с переносом", "Проверь каждый перенос в старший разряд"],
                         "Чему равен 1101010₂ + 110₂?")
    own = TutorAnswer(repeat.diagnosis, repeat.hint_steps, "Что изменится, если сложить 1011₂ и 1₂?")
    b = Temp(repeat, own)
    t = tutor(b)
    out, _ = t.answer(r)
    assert out.check_question == own.check_question and len(b.rows) == 2
    assert t.last_stats["retry_reason"] == "template" and t.last_stats["check_replaced"] == 0


def test_template_retry_at_most_once():
    task = "Сложите двоичные числа 1101010₂ и 110₂."
    r = row("ru", "1110001", "1110000", "informatics", task)
    repeat = TutorAnswer("Ты сложил разряды без переноса единицы.",
                         ["Сложи разряды справа налево с переносом", "Проверь каждый перенос в старший разряд"],
                         "Чему равен 1101010₂ + 110₂?")
    b = Temp(repeat)
    t = tutor(b)
    out, _ = t.answer(r)
    assert len(b.rows) == 2 and out.check_question in CHECK_BANK["informatics"]["ru"]


def test_good_answer_not_retried():
    good = TutorAnswer("Ты сложил разряды без переноса единицы.",
                       ["Сложи разряды справа налево с переносом", "Проверь каждый перенос в старший разряд"],
                       "Что изменится, если сложить 1011₂ и 1₂?")
    b = Temp(good)
    t = tutor(b)
    t.answer(row("ru", "1110001", "1110000", "informatics", "Сложите двоичные числа 1101010₂ и 110₂."))
    assert len(b.rows) == 1 and not t.last_stats["retried"]


# ------------------------------------------------------------------ сервер

def test_server_completes_short_answer_without_template_flag(monkeypatch):
    from app import server
    out, flag, source = server.complete_answer(TutorAnswer("Ты забыл второе слагаемое.", ["Выпиши слагаемые"],
                                                           "Чему равно 3 + 3?"), "ru", False, "math", "", False,
                                               "model")
    assert out.diagnosis == "Ты забыл второе слагаемое." and len(out.hint_steps) == 2
    assert out.check_question == "Чему равно 3 + 3?" and not flag and source == "model"
    out, flag, source = server.complete_answer(None, "ru", False, "math", "", False, "model")
    assert flag and source == "template"
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")
    _, flag, _ = server.complete_answer(TutorAnswer("Ты забыл.", ["Выпиши"], "Что?"), "ru", False, "math", "",
                                        False, "model")
    assert flag
