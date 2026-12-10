"""Шаблонный ответ /tutor помечается заголовком X-Tutor-Fallback: 1, ответ модели — нет."""
import json

import pytest
from fastapi.testclient import TestClient

import app.server as server
from app.tutor import TutorAnswer, answer_is_fallback, fallback_answer

ROW = {"task": "Найдите 2+3.", "correct_answer": "5", "student_answer": "6",
       "subject": "math", "language": "ru"}


class FakeBackend:
    deterministic = True

    def __init__(self, text):
        self.text = text

    def generate(self, row, fewshot):
        if isinstance(self.text, Exception):
            raise self.text
        return self.text


MODEL = json.dumps({"diagnosis": "Ты ошибся при сложении двух чисел.",
                    "hint_steps": ["Сложи единицы по порядку", "Проверь сумму вычитанием"],
                    "check_question": "Чему равна сумма 4 и 3?"}, ensure_ascii=False)


@pytest.fixture
def client(monkeypatch):
    def use(text):
        monkeypatch.setattr(server.tutor, "backend", FakeBackend(text))
        monkeypatch.setattr(server.tutor, "retriever", None, raising=False)
        return TestClient(server.app)
    return use


def test_model_answer_has_no_header(client):
    r = client(MODEL).post("/tutor", json=ROW)
    assert r.status_code == 200
    assert "x-tutor-fallback" not in {k.lower() for k in r.headers}
    assert r.json()["hint_steps"]


@pytest.mark.parametrize("text", ["не json вовсе", RuntimeError("llama-server down")])
def test_broken_model_answer_is_marked(client, text):
    r = client(text).post("/tutor", json=ROW)
    assert r.status_code == 200
    assert r.headers.get("X-Tutor-Fallback") == "1"
    body = r.json()
    assert set(body) == {"diagnosis", "hint_steps", "check_question"}
    assert "5" not in json.dumps(body, ensure_ascii=False).replace("2+3", "")


def test_server_exception_is_marked(client, monkeypatch):
    c = client(MODEL)
    monkeypatch.setattr(server, "answer_with_source", lambda row: (_ for _ in ()).throw(ValueError("x")))
    r = c.post("/tutor", json=ROW)
    assert r.status_code == 200 and r.headers.get("X-Tutor-Fallback") == "1"


def test_answer_is_fallback_rules():
    fb = fallback_answer("ru", False, "math", "")
    assert answer_is_fallback(True, fb)
    assert answer_is_fallback(False, TutorAnswer("свой", ["a", "b"], "c"))
    assert not answer_is_fallback(True, TutorAnswer("Ты перепутал знаки.", ["Шаг один тут", "Шаг два тут"], "Что?"))


def test_source_header(monkeypatch):
    from fastapi.testclient import TestClient
    from app import server
    from app.tutor import TutorAnswer
    ans = TutorAnswer("Диагноз", ["Шаг 1", "Шаг 2"], "Вопрос?")
    client = TestClient(server.app)
    for flag, src in ((False, "model"), (True, "reference"), (True, "template")):
        monkeypatch.setattr(server, "answer_with_source", lambda row, f=flag, s=src: (ans, f, s))
        r = client.post("/tutor", json={"task": "2+2", "correct_answer": "4", "student_answer": "5",
                                        "subject": "math", "language": "ru"})
        assert r.headers["X-Tutor-Source"] == src
        assert (r.headers.get("X-Tutor-Fallback") == "1") == flag
        assert set(r.json()) == {"diagnosis", "hint_steps", "check_question"}


def test_kk_verdict_false_alarms_do_not_replace_answer():
    from app.tutor import claims_error, claims_right
    # оговорка «верно только при нормальных условиях» — не вердикт «ответ верный»
    assert not claims_right("Сен 22,4 л/моль молярлық көлемін қолдандың, бірақ ол тек қалыпты жағдайда дұрыс.")
    assert claims_right("Дұрыс! Жауабың сәйкес келді.")
    # «қате оң нәтиже» — термин «ложноположительный», не утверждение об ошибке
    assert not claims_error("Дұрыс: сен науқастардың үлесін және қате оң нәтижелерді ескердің.")
    assert claims_error("Сен есептеуде қате жібердің.")
