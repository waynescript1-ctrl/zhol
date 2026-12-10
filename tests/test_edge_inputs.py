"""Крайние входы /tutor: пустое условие (шаблон без модели, X-Tutor-Fallback: 1) и ученик без ответа
(«не знаю», «білмеймін», пусто) — модель пишет разбор, но в сообщении сказано, что ответа нет."""
import json

import pytest
from fastapi.testclient import TestClient

import app.server as server
from app.tutor import (EMPTY_TASK, NO_ANSWER_DIAGNOSIS, NO_ANSWER_NOTE, Tutor, TutorAnswer, answer_is_fallback,
                       build_messages, claims_error, claims_right, is_fallback, language_ok, no_answer_note,
                       reconcile_verdict, says_no_answer, student_gave_no_answer, student_is_right, user_message,
                       verdict_conflict)


class CountingBackend:
    deterministic = True

    def __init__(self, text):
        self.text, self.calls, self.rows = text, 0, []

    def generate(self, row, fewshot):
        self.calls += 1
        self.rows.append(row)
        return self.text


NO_ANSWER_MODEL = json.dumps({
    "diagnosis": "Ты не написал ответ. Начни с того, что процент — это сотая часть числа.",
    "hint_steps": ["Переведи 15% в десятичную дробь", "Умножь число из условия на эту дробь"],
    "check_question": "Как найти 10% от числа 50?"}, ensure_ascii=False)


@pytest.fixture
def client(monkeypatch):
    def use(text):
        backend = CountingBackend(text)
        monkeypatch.setattr(server.tutor, "backend", backend)
        monkeypatch.setattr(server.tutor, "retriever", None, raising=False)
        return TestClient(server.app), backend
    return use


# ---------------------------------------------------------------- пустое условие

@pytest.mark.parametrize("lang,task", [("ru", ""), ("ru", "   "), ("kk", ""), ("kk", " \n\t ")])
def test_empty_task_is_template_without_model(client, lang, task):
    http, backend = client(NO_ANSWER_MODEL)
    r = http.post("/tutor", json={"id": 1, "subject": "math", "language": lang, "task": task,
                                  "correct_answer": "12", "student_answer": "10"})
    assert r.status_code == 200
    assert backend.calls == 0
    assert r.headers.get("X-Tutor-Fallback") == "1"
    assert r.headers.get("X-Tutor-Source") == "template"
    body = r.json()
    t = EMPTY_TASK[lang]
    assert body == {"diagnosis": t["diagnosis"], "hint_steps": t["hints"], "check_question": t["check"]}
    assert len(body["hint_steps"]) == 2 and body["check_question"].endswith("?")
    assert "12" not in json.dumps(body, ensure_ascii=False)
    assert language_ok(TutorAnswer(body["diagnosis"], body["hint_steps"], body["check_question"]), lang)


def test_empty_task_counts_as_fallback_everywhere():
    for lang in ("ru", "kk"):
        t = EMPTY_TASK[lang]
        ans = TutorAnswer(t["diagnosis"], list(t["hints"]), t["check"])
        assert is_fallback(ans) and answer_is_fallback(True, ans)


def test_empty_task_last_stats():
    tutor = Tutor("rule")
    ans, raw = tutor.answer({"id": 1, "subject": "physics", "language": "kk", "task": "  ",
                             "correct_answer": "5 м/с", "student_answer": ""})
    assert raw == "" and ans.diagnosis == EMPTY_TASK["kk"]["diagnosis"]
    assert tutor.last_stats["fallback"] is True and tutor.last_stats["empty_task"] is True


def test_task_present_goes_to_model(client):
    http, backend = client(NO_ANSWER_MODEL)
    r = http.post("/tutor", json={"id": 1, "subject": "math", "language": "ru", "task": "Найдите 15% от 80.",
                                  "correct_answer": "12", "student_answer": "10"})
    assert r.status_code == 200 and backend.calls >= 1


# ---------------------------------------------------------------- ученик не дал ответа

@pytest.mark.parametrize("student", ["", "   ", "-", "—", "?", "??", "...", "не знаю", "Не знаю.", "незнаю",
                                     "хз", "Хз", "білмеймін", "Білмеймін ғой", "жоқ", "idk"])
def test_no_answer_detected(student):
    row = {"student_answer": student, "correct_answer": "12", "language": "ru"}
    assert student_gave_no_answer(row)
    assert not student_is_right(row)


@pytest.mark.parametrize("student,correct", [("10", "12"), ("12", "12"), ("-5", "12"), ("0", "0"),
                                             ("∞", "∞"), ("жоқ", "Жоқ"), ("нет", "да"), ("x = 3", "3"),
                                             ("не знаю как, но 12", "12")])
def test_real_answers_are_not_no_answer(student, correct):
    assert not student_gave_no_answer({"student_answer": student, "correct_answer": correct})


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_no_answer_note_in_user_message(lang):
    row = {"language": lang, "subject": "math", "task": "Найдите 15% от 80.", "correct_answer": "12",
           "student_answer": "білмеймін" if lang == "kk" else "не знаю"}
    text = build_messages(row, [])[-1]["content"]
    assert text.startswith(user_message(row))
    assert text.endswith(NO_ANSWER_NOTE[lang])
    assert "12" not in NO_ANSWER_NOTE[lang]


def test_note_absent_for_real_answer():
    row = {"language": "ru", "subject": "math", "task": "Найдите 15% от 80.", "correct_answer": "12",
           "student_answer": "10"}
    assert no_answer_note(row) == ""
    assert build_messages(row, [])[-1]["content"] == user_message(row)


def test_no_answer_model_diagnosis_kept(client):
    http, backend = client(NO_ANSWER_MODEL)
    r = http.post("/tutor", json={"id": 1, "subject": "math", "language": "ru", "task": "Найдите 15% от 80.",
                                  "correct_answer": "12", "student_answer": "не знаю"})
    assert r.status_code == 200
    assert "x-tutor-fallback" not in {k.lower() for k in r.headers}
    assert r.json()["diagnosis"] == json.loads(NO_ANSWER_MODEL)["diagnosis"]


def test_no_answer_claimed_right_is_conflict_but_keeps_own_text():
    row = {"language": "ru", "subject": "math", "task": "Найдите 15% от 80.", "correct_answer": "12",
           "student_answer": ""}
    ans = TutorAnswer("Верно! Ты не записал ответ, начни с перевода процентов в дробь.",
                      ["Переведи 15% в дробь", "Умножь 80 на эту дробь"], "Сколько будет 10% от 50?")
    assert verdict_conflict(ans, row)
    out = reconcile_verdict(ans, row)
    assert out.diagnosis == "Ты не записал ответ, начни с перевода процентов в дробь."
    assert not is_fallback(out)


INVENTED = json.dumps({
    "diagnosis": "Ты посчитал 15% от 80, но забыл умножить на 100%.",
    "hint_steps": ["Переведи 15% в десятичную дробь", "Умножь число из условия на эту дробь"],
    "check_question": "Как найти 10% от числа 50?"}, ensure_ascii=False)


@pytest.mark.parametrize("student", ["не знаю", "", "?"])
def test_invented_mistake_replaced_steps_kept(client, student):
    """Ответа нет, а диагноз описывает решение («посчитал…, но забыл…»): диагноз заменяется,
    шаги и вопрос модели остаются — ответ не шаблонный, заголовка нет."""
    http, backend = client(INVENTED)
    r = http.post("/tutor", json={"id": 1, "subject": "math", "language": "ru", "task": "Найдите 15% от 80.",
                                  "correct_answer": "12", "student_answer": student})
    body, model = r.json(), json.loads(INVENTED)
    assert body["diagnosis"] == NO_ANSWER_DIAGNOSIS["ru"]
    assert body["hint_steps"] == model["hint_steps"] and body["check_question"] == model["check_question"]
    assert "x-tutor-fallback" not in {k.lower() for k in r.headers}
    assert "12" not in json.dumps(body, ensure_ascii=False)


def test_no_answer_diagnosis_texts():
    for lang, d in NO_ANSWER_DIAGNOSIS.items():
        assert says_no_answer(d) and not claims_error(d) and not claims_right(d)
        assert is_fallback(TutorAnswer(d, [], ""))  # текст сервиса, не модели


def test_real_wrong_answer_diagnosis_untouched():
    row = {"language": "ru", "subject": "math", "task": "Найдите 15% от 80.", "correct_answer": "12",
           "student_answer": "10"}
    ans = TutorAnswer(json.loads(INVENTED)["diagnosis"], ["a b", "c d"], "e?")
    assert reconcile_verdict(ans, row) is ans


def test_no_answer_without_verdict_words_untouched():
    row = {"language": "kk", "subject": "math", "task": "80 санының 15%-ын табыңыз.", "correct_answer": "12",
           "student_answer": "білмеймін"}
    ans = TutorAnswer("Сен жауап жазбадың. Алдымен пайызды бөлшекке айналдырудан баста.",
                      ["15%-ды ондық бөлшекке айналдыр", "Санды осы бөлшекке көбейт"], "50 санының 10%-ы неше?")
    assert not verdict_conflict(ans, row)
    assert reconcile_verdict(ans, row) is ans
