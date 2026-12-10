"""HTTP-сервис репетитора: POST /tutor.

Запуск: uvicorn app.server:app --host 0.0.0.0 --port 8000

POST /tutor всегда отвечает 200 и JSON формата ТЗ: тело запроса разбирается вручную
(числа, null, лишние и пропущенные поля не дают 422), язык нормализуется к kk/ru,
любая ошибка внутри даёт запасной ответ на языке записи.
Пустой correct_answer при source="demo" и id примера страницы живого разбора сервер
подставляет сам (LIVE_EXAMPLES): так верный ответ примера не попадает в браузер.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import time

from fastapi.responses import JSONResponse
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from app.tutor import (LlamaCppBackend, Tutor, TutorAnswer, answer_is_fallback, clip_row, fallback_answer,
                       normalize_language, row_topic, student_is_right, template_fill_on)

log = logging.getLogger("tutor")

app = FastAPI(title="AI Tutor")
tutor = Tutor()


def _warm_lookup() -> None:
    """Индексы эталонов строятся до первого запроса (иначе первый /tutor ждёт ~2–3 с)."""
    from app import lookup
    if lookup.enabled() or lookup.partial_fields() or os.getenv("FEWSHOT_MODE") == "lookup":
        for level in ("group", "topic"):
            try:
                lookup.get_index(level)
            except Exception:  # noqa: BLE001 — без индекса режим просто не срабатывает
                log.exception("lookup index %s", level)


_warm_lookup()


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


# Примеры страницы живого разбора (web/live.html): свои демо-задачи, их нет ни в data/check.csv,
# ни в data/train.csv (это проверяет тест). Верный ответ хранится только здесь: GET /demo/live-examples
# отдаёт записи без него, страница шлёт в POST /tutor пару source="demo", id=N, и сервер подставляет
# ответ сам (как course+id в app/classroom.py).
LIVE_SOURCE = "demo"
LIVE_EXAMPLES = [
    {"id": "1", "subject": "math", "language": "ru", "topic": "площадь прямоугольника",
     "task": "Найдите площадь прямоугольника со сторонами 7 см и 12 см. Ответ дайте в см².",
     "correct_answer": "84", "student_answer": "38"},
    {"id": "2", "subject": "physics", "language": "kk", "topic": "закон Ома",
     "task": "Кедергісі 20 Ом резистор арқылы 0,5 А ток өтеді. Резистордағы кернеу қандай? "
             "Жауабын вольтпен беріңіз.", "correct_answer": "10", "student_answer": "40"},
    {"id": "3", "subject": "math", "language": "ru", "topic": "проценты",
     "task": "Куртка стоила 8000 тенге, её цену снизили на 15 %. Сколько стоит куртка после "
             "скидки? Ответ в тенге.", "correct_answer": "6800", "student_answer": "1200"},
    {"id": "4", "subject": "math", "language": "kk", "topic": "производная многочлена",
     "task": "f(x) = 3x² − 4x функциясы берілген. f′(2) мәнін табыңыз.", "correct_answer": "8",
     "student_answer": "4"},
]
_LIVE_BY_ID = {r["id"]: r for r in LIVE_EXAMPLES}


def live_example(data) -> dict | None:
    """Пример живого разбора по паре source="demo", id=N; None — пары нет или id неизвестен."""
    if not isinstance(data, dict) or as_text(data.get("source")).lower() != LIVE_SOURCE:
        return None
    return _LIVE_BY_ID.get(as_text(data.get("id")))


def fill_live_answer(data):
    """Пустой correct_answer при source="demo" и известном id — верный ответ примера, на сервере.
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
        parsed, fallback, source = await run_in_threadpool(answer_with_source, row)
        if parsed is None or not parsed.diagnosis or len(parsed.hint_steps) < 2:
            parsed, fallback, source = complete_answer(parsed, lang, right, subject, topic, fallback, source)
        return tutor_response(parsed.to_dict(), fallback, source)
    except Exception:  # noqa: BLE001 — любой сбой даёт запасной ответ, а не 500
        log.exception("tutor failed, fallback answer")
        return tutor_response(fallback_answer(lang, right, subject, topic).to_dict(), True)


FALLBACK_HEADER = "X-Tutor-Fallback"
# Откуда ответ (для демо-страницы и отладки): model — написала модель; reference — эталон группы
# из train.csv; template — общий запасной разбор. Тело ответа по ТЗ не меняется.
SOURCE_HEADER = "X-Tutor-Source"


def answer_with_source(row: dict):
    """tutor.answer, признак шаблонного ответа и источник — в одном потоке (last_stats у каждого
    потока свой). Без модели (бэкенд rule) любой ответ шаблонный."""
    parsed, _ = tutor.answer(row)
    stats = tutor.last_stats or {}
    rule = type(tutor.backend).__name__ == "RuleBackend"
    fallback = bool(rule or stats.get("fallback", False))
    if stats.get("ref_lookup"):
        source = "reference"
    elif fallback:
        source = "template"
    else:
        source = "model"
    return parsed, fallback, source


def complete_answer(parsed, lang: str, right: bool, subject: str, topic: str, fallback: bool, source: str):
    """Ответ без диагноза или с одним шагом: недостающие поля дополняются запасными текстами, поля модели
    остаются (они уже прошли проверки утечки и языка в tutor.answer). Шаблонным ответ становится, только
    если модели нечего оставить. TUTOR_TEMPLATE_FILL=1 — прежнее поведение: весь ответ запасной."""
    fb = fallback_answer(lang, right, subject, topic)
    if parsed is None or template_fill_on() or not (parsed.diagnosis or parsed.hint_steps):
        return fb, True, "template"
    hints = list(parsed.hint_steps)
    for h in fb.hint_steps:
        if len(hints) >= 2:
            break
        if h not in hints:
            hints.append(h)
    out = TutorAnswer(parsed.diagnosis or fb.diagnosis, hints[:4], parsed.check_question or fb.check_question)
    flag = fallback or answer_is_fallback(True, out)
    return out, flag, "template" if flag else source


def answer_with_flag(row: dict):
    parsed, fallback, _ = answer_with_source(row)
    return parsed, fallback


def tutor_response(body: dict, fallback: bool, source: str | None = None) -> JSONResponse:
    """Шаблонный ответ помечается X-Tutor-Fallback: 1 — он оценивается по качеству, но не идёт
    в замер скорости. X-Tutor-Source — источник ответа. Тело ответа то же."""
    headers = {FALLBACK_HEADER: "1"} if fallback else {}
    headers[SOURCE_HEADER] = source or ("template" if fallback else "model")
    return JSONResponse(body, headers=headers)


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
