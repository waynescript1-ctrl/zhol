"""HTTP-сервис репетитора: POST /tutor.

Запуск: uvicorn app.server:app --host 0.0.0.0 --port 8000

POST /tutor всегда отвечает 200 и JSON формата ТЗ: тело запроса разбирается вручную
(числа, null, лишние и пропущенные поля не дают 422), язык нормализуется к kk/ru,
любая ошибка внутри даёт запасной ответ на языке записи.
Пустой correct_answer при source="check" и id примера страницы живого разбора сервер
подставляет сам (LIVE_EXAMPLES): так верный ответ примера не попадает в браузер.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import time

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from app.tutor import LlamaCppBackend, Tutor, clip_row, fallback_answer, normalize_language, row_topic, student_is_right

log = logging.getLogger("tutor")

app = FastAPI(title="AI Tutor")
tutor = Tutor()


# Если llama-server упал, docker/entrypoint.sh перезапускает его (несколько секунд на загрузку).
# Запрос, попавший на падение, не сразу уходит в запасной текст: ждём /health и повторяем один раз.
# Бюджет: вся генерация с ожиданием и повтором укладывается в таймаут первой попытки
# (LLAMA_TIMEOUT=25 с), то есть ответ приходит раньше 30 с из ТЗ; повтор — только если до этого
# предела осталось не меньше LLAMA_RECOVER_MIN_LEFT секунд на саму генерацию.
LLAMA_RECOVER_WAIT = float(os.getenv("LLAMA_RECOVER_WAIT", "20"))
LLAMA_RECOVER_MIN_LEFT = float(os.getenv("LLAMA_RECOVER_MIN_LEFT", "5"))


def wait_llama_ready(health_url: str, until: float, get, clock=time.monotonic,
                     sleep=time.sleep, step: float = 0.25) -> bool:
    """Опрашивает /health llama-server до момента until (по clock); True — сервер готов."""
    while True:
        try:
            if get(health_url, timeout=1).status_code == 200:
                return True
        except Exception:  # noqa: BLE001 — сервер ещё не слушает порт
            pass
        if clock() + step >= until:
            return False
        sleep(step)


def with_llama_recovery(backend, wait: float = LLAMA_RECOVER_WAIT,
                        min_left: float = LLAMA_RECOVER_MIN_LEFT, clock=time.monotonic,
                        sleep=time.sleep):
    """Оборачивает backend.generate: при обрыве соединения с llama-server или 503 (модель ещё
    грузится после перезапуска) — ожидание готовности
    (не дольше wait) и один повтор в остатке таймаута. Сигнатура generate сохраняется
    (Tutor передаёт timeout и temperature по её параметрам)."""
    import requests

    generate = backend.generate
    health_url = backend.url.rsplit("/v1/", 1)[0] + "/health"

    @functools.wraps(generate)
    def recovering(row, fewshot, timeout=None, temperature=None):
        limit = timeout or backend.timeout
        started = clock()
        try:
            return generate(row, fewshot, timeout=limit, temperature=temperature)
        except requests.exceptions.RequestException as exc:
            # обрыв или отказ соединения — процесс умер; 503 — перезапущенный ещё грузит модель
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if not (isinstance(exc, requests.exceptions.ConnectionError) or status == 503):
                raise
            deadline = started + limit
            log.warning("llama-server недоступен (%s), жду готовности и повторяю",
                        status or exc.__class__.__name__)
            until = min(clock() + wait, deadline - min_left)
            if not wait_llama_ready(health_url, until, requests.get, clock, sleep):
                log.warning("llama-server не готов за %.1f с, запасной ответ", clock() - started)
                raise
            left = deadline - clock()
            log.warning("llama-server снова готов через %.1f с, повтор (таймаут %.1f с)",
                        clock() - started, left)
            return generate(row, fewshot, timeout=left, temperature=temperature)

    backend.generate = recovering
    return backend


if isinstance(tutor.backend, LlamaCppBackend):
    with_llama_recovery(tutor.backend)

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


# Примеры страницы живого разбора (web/live.html), дословно из data/check.csv. Верный ответ хранится
# только здесь: GET /demo/live-examples отдаёт записи без него, страница шлёт в POST /tutor пару
# source="check", id=N, и сервер подставляет ответ сам (как course+id в app/classroom.py).
LIVE_SOURCE = "check"
LIVE_EXAMPLES = [
    {"id": "2", "subject": "math", "language": "ru", "topic": "производная сложной функции",
     "task": "Найдите f′(2), если f(x) = (5x − 1)^2.", "correct_answer": "90", "student_answer": "18"},
    {"id": "56", "subject": "chemistry", "language": "ru", "topic": "массовая доля элемента",
     "task": "Вычислите массовую долю элемента Fe в соединении Fe₂O₃ (M = 160 г/моль). Ответ в %, "
             "округлите до десятых.", "correct_answer": "70", "student_answer": "35"},
    {"id": "85", "subject": "informatics", "language": "ru", "topic": "маска подсети",
     "task": "Сколько узлов можно адресовать в сети 192.168.0.0/29?", "correct_answer": "6",
     "student_answer": "8"},
    {"id": "4", "subject": "physics", "language": "kk", "topic": "формула тонкой линзы",
     "task": "Зат фокус аралығы 15 см жинағыш линзадан 58 см қашықтықта тұр. Кескін линзадан қандай "
             "қашықтықта пайда болады? Жауабын см-мен, ондыққа дейін дөңгелектеңіз.",
     "correct_answer": "20,2", "student_answer": "11,9"},
    {"id": "16", "subject": "math", "language": "kk", "topic": "тригонометрическое уравнение на отрезке",
     "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?", "correct_answer": "13",
     "student_answer": "11"},
    {"id": "83", "subject": "chemistry", "language": "kk", "topic": "массовая доля элемента",
     "task": "H₃PO₄ құрамындағы O массалық үлесі қандай? Қосылыстың молярлық массасы 98 г/моль. "
             "Жауабын пайызбен, ондыққа дейін.", "correct_answer": "65,3", "student_answer": "16,3"},
]
_LIVE_BY_ID = {r["id"]: r for r in LIVE_EXAMPLES}


def live_example(data) -> dict | None:
    """Пример живого разбора по паре source="check", id=N; None — пары нет или id неизвестен."""
    if not isinstance(data, dict) or as_text(data.get("source")).lower() != LIVE_SOURCE:
        return None
    return _LIVE_BY_ID.get(as_text(data.get("id")))


def fill_live_answer(data):
    """Пустой correct_answer при source="check" и известном id — верный ответ примера, на сервере.
    Явно присланный ответ не трогается: обычный запрос POST /tutor работает как раньше."""
    ex = live_example(data)
    if ex is None or as_text(data.get("correct_answer")):
        return data
    return {**data, "correct_answer": ex["correct_answer"]}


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
        row = normalize_row(fill_live_answer(data))
        lang = row["language"]
        right, subject, topic = student_is_right(row), row.get("subject", ""), row_topic(row)
        parsed, _ = await run_in_threadpool(tutor.answer, row)
        if parsed is None or not parsed.diagnosis or len(parsed.hint_steps) < 2:
            parsed = fallback_answer(lang, right, subject, topic)
        return parsed.to_dict()
    except Exception:  # noqa: BLE001 — любой сбой даёт запасной ответ, а не 500
        log.exception("tutor failed, fallback answer")
        return fallback_answer(lang, right, subject, topic).to_dict()


@app.get("/demo/live-examples")
def live_examples():
    """Примеры страницы живого разбора без верного ответа: его подставит POST /tutor по source и id."""
    return [{k: v for k, v in r.items() if k != "correct_answer"} | {"source": LIVE_SOURCE}
            for r in LIVE_EXAMPLES]


@app.post("/demo/live-leak")
async def live_leak(request: Request):
    """Значок «утечки нет» для примера: есть ли верный ответ в разборе (та же проверка, что в
    тренажёре, app/courses_api.has_leak). Тело: {"id", "diagnosis", "hint_steps", "check_question"}."""
    from app.courses_api import has_leak
    from app.tutor import TutorAnswer

    try:
        data = json.loads((await request.body()).decode("utf-8", errors="replace") or "{}")
    except ValueError:
        data = {}
    ex = live_example({**data, "source": LIVE_SOURCE}) if isinstance(data, dict) else None
    if ex is None:
        return {"leak": None}
    steps = data.get("hint_steps")
    ans = TutorAnswer(as_text(data.get("diagnosis")),
                      [as_text(h) for h in steps] if isinstance(steps, list) else [],
                      as_text(data.get("check_question")))
    return {"leak": bool(has_leak(ans, ex))}


# веб-интерфейс (web/) и эндпоинты /demo/*
from app.demo import install_demo  # noqa: E402

install_demo(app, tutor)

# проверка всего класса: POST /class/check (тот же tutor.answer по каждой записи)
from app.classroom import install_classroom  # noqa: E402

install_classroom(app, tutor, normalize_row)

from app.courses_api import install_courses; install_courses(app, tutor)  # noqa: E402,E702 — /courses/*: тренажёр
