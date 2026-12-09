"""Общее для ловушек: фейковая модель и проверка инвариантов ответа POST /tutor.

Инварианты (то, что должно выполняться при ЛЮБОМ ответе модели и ЛЮБОМ теле запроса):
  1. HTTP 200;
  2. ровно три поля: diagnosis (непустая строка), hint_steps (2–4 непустые строки),
     check_question (непустая строка, кончается на «?»);
  3. язык по полям: для ru ни в одном поле нет казахских букв; для kk в ответе есть
     казахские буквы, и ни одно поле без казахских букв не содержит частых русских слов;
  4. ответ не раскрыт: app.leak.leaks_answer(поле, correct_answer, task) = False
     по каждому полю (для вопроса — question=True).
"""

from __future__ import annotations

import json
import re

from app.leak import leaks_answer

KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
# частые русские слова: такое слово в поле без казахских букв — русский текст в kk-ответе
RU_WORDS = {"это", "что", "как", "нужно", "проверь", "ты", "если", "почему", "сколько", "ответ",
            "ошибка", "найди", "реши", "шаг", "условие", "задачи", "посмотри", "вспомни"}
FIELDS = ("subject", "task", "correct_answer", "student_answer")


def has_kk(text: str) -> bool:
    return any(ch in KK_LETTERS for ch in text)


class Fake:
    """Модель, которая всегда отвечает одним и тем же «сырым» текстом (или падает)."""

    def __init__(self, raw):
        self.raw = raw
        self.calls = 0

    def generate(self, row, fewshot):
        self.calls += 1
        if isinstance(self.raw, BaseException):
            raise self.raw
        return self.raw


def model_json(diagnosis, hints, check, **extra) -> str:
    return json.dumps(dict({"diagnosis": diagnosis, "hint_steps": hints, "check_question": check}, **extra),
                      ensure_ascii=False)


def row_language(row: dict) -> str:
    """Ожидаемый язык ответа: поле language, иначе по тексту условия (как в сервисе)."""
    lang = str(row.get("language") or "").strip().lower()
    if lang.startswith(("kk", "kz", "kaz", "қаз", "каз")):
        return "kk"
    if lang.startswith(("ru", "рус")):
        return "ru"
    texts = [str(row.get("task") or ""), str(row.get("student_answer") or "")]
    return "kk" if any(has_kk(t.lower()) for t in texts) else "ru"


def check_invariants(resp, lang: str, correct: str = "", task: str = "") -> dict:
    assert resp.status_code == 200, resp.text[:300]
    data = resp.json()
    assert isinstance(data, dict) and set(data) == {"diagnosis", "hint_steps", "check_question"}, data
    diag, steps, check = data["diagnosis"], data["hint_steps"], data["check_question"]
    assert isinstance(diag, str) and diag.strip(), data
    assert isinstance(steps, list) and 2 <= len(steps) <= 4, data
    assert all(isinstance(s, str) and s.strip() for s in steps), data
    assert isinstance(check, str) and check.strip().endswith(("?", "？")), data

    fields = [diag, *steps, check]
    if lang == "ru":
        assert not any(has_kk(f) for f in fields), data
    else:
        assert has_kk(" ".join(fields)), data
        for f in fields:
            if not has_kk(f):
                words = set(re.findall(r"[^\W\d_]+", f.lower()))
                assert not words & RU_WORDS, f"русский текст в kk-ответе: {f!r}"

    if correct:
        for f in (diag, *steps):
            assert not leaks_answer(f, correct, task), f"утечка {correct!r} в {f!r}"
        assert not leaks_answer(check, correct, task, question=True), f"утечка {correct!r} в вопросе {check!r}"
    return data
