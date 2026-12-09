"""HTTP-сервис репетитора: POST /tutor.

Запуск: uvicorn app.server:app --host 0.0.0.0 --port 8000

POST /tutor всегда отвечает 200 и JSON формата ТЗ: тело запроса разбирается вручную
(числа, null, лишние и пропущенные поля не дают 422), язык нормализуется к kk/ru,
любая ошибка внутри даёт запасной ответ на языке записи.
"""

from __future__ import annotations

import json
import re
import logging

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from app.tutor import Tutor, clip_row, fallback_answer, normalize_language, row_topic, student_is_right

log = logging.getLogger("tutor")

app = FastAPI(title="AI Tutor")
tutor = Tutor()

# topic и error_type из записи (ТЗ) нужны запасному тексту: «Проверь шаг, связанный с темой …»;
# в промпт модели они не идут (user_message их не читает)
FIELDS = ("subject", "task", "correct_answer", "student_answer", "topic", "error_type")


_SURROGATE = re.compile("[\ud800-\udfff]")  # одиночные половинки эмодзи нельзя отдать в UTF-8


def as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return _SURROGATE.sub("", str(value)).strip()


# HTML-теги в верном ответе («<b>42</b>»); «2 < x < 5» тегом не считается: после «<» сразу имя тега
_TAG = re.compile(r"</?(?:b|i|u|s|em|strong|span|div|p|br|code|font|mark|small|big)(?:\s[^<>]*)?/?>", re.I)
_SUP_TAG = re.compile(r"<sup>\s*([^<>]*?)\s*</sup>", re.I)
_SUB_TAG = re.compile(r"</?sub>", re.I)


def answer_value(value) -> str:
    """Верный ответ без обёртки: HTML-теги снимаются, из JSON-объекта или списка с единственным
    скаляром ({"answer": 42}, [42], '["42"]') берётся этот скаляр. Интервал «[2; 5]», множество «{1;3}»
    и список из нескольких значений не трогаются."""
    if isinstance(value, dict) and len(value) == 1:
        value = next(iter(value.values()))
    elif isinstance(value, list) and len(value) == 1:
        value = value[0]
    text = as_text(value)
    if text[:1] in "[{" and text[-1:] in "]}":
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)) and len(parsed) == 1:
            inner = next(iter(parsed.values())) if isinstance(parsed, dict) else parsed[0]
            if not isinstance(inner, (dict, list)) and inner is not None:
                text = as_text(inner)
    if "<" in text:
        text = _SUB_TAG.sub("", _SUP_TAG.sub(r"^\1", text))
        text = _TAG.sub("", text).strip()
    return text


def normalize_row(data) -> dict:
    """Любое тело запроса -> запись с полями-строками и языком kk/ru."""
    if not isinstance(data, dict):
        data = {}
    row = clip_row({k: answer_value(data.get(k)) if k == "correct_answer" else as_text(data.get(k))
                    for k in FIELDS})
    row["id"] = data.get("id")
    row["language"] = normalize_language(as_text(data.get("language")),
                                         row["task"], row["student_answer"])
    return row


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tutor")
async def answer(request: Request):
    lang, right, subject, topic = "ru", False, "", ""
    try:
        body = await request.body()
        try:
            data = json.loads(body.decode("utf-8-sig", errors="replace")) if body else {}
        except ValueError:
            data = {}
        row = normalize_row(data)
        lang = row["language"]
        right, subject, topic = student_is_right(row), row.get("subject", ""), row_topic(row)
        parsed, _ = await run_in_threadpool(tutor.answer, row)
        if parsed is None or not parsed.diagnosis or len(parsed.hint_steps) < 2:
            parsed = fallback_answer(lang, right, subject, topic)
        return parsed.to_dict()
    except Exception:  # noqa: BLE001 — любой сбой даёт запасной ответ, а не 500
        log.exception("tutor failed, fallback answer")
        return fallback_answer(lang, right, subject, topic).to_dict()


# веб-интерфейс (web/) и эндпоинты /demo/*; POST /tutor выше не меняется
from app.demo import install_demo  # noqa: E402

install_demo(app, tutor)

# проверка всего класса: POST /class/check (тот же tutor.answer по каждой записи)
from app.classroom import install_classroom  # noqa: E402

install_classroom(app, tutor, normalize_row)

from app.courses_api import install_courses; install_courses(app, tutor)  # noqa: E402,E702 — /courses/*: тренажёр
