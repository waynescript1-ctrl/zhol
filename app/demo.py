"""Веб-интерфейс репетитора: статика из web/ и вспомогательные эндпоинты /demo/*.

POST /tutor не меняется. Здесь только то, что нужно странице:
  GET  /demo/info     — какой бэкенд запущен (rule / hf / llamacpp)
  GET  /demo/samples  — примеры задач из data/check.csv без верного ответа
  POST /demo/tutor    — разбор примера по его id (верный ответ берётся на сервере);
                        заголовок X-Tutor-Source: model | reference | template
  POST /demo/check    — совпадает ли новый ответ ученика с верным

Верный ответ примера не уходит в браузер: страница получает только id.

Страницы и статика сайта (/, /sw.js, /web/*) отдаются сжатыми (gzip, если браузер его принимает)
и с заголовками X-Content-Type-Options, Referrer-Policy и Content-Security-Policy: frame-ancestors.
Ответы API (/tutor, /demo/*, /class/*, /courses/*, /health) этот слой не трогает.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware

from app.leak import is_same_answer

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
# Примеры из data/check.csv: по одному неверному ответу на каждый предмет и язык и два
# верных. Хранятся здесь, потому что в образ попадает только data/train.csv.
SAMPLES = [
    {'id': '2', 'subject': 'math', 'language': 'ru', 'level': 'вуз', 'topic': 'производная сложной функции', 'task': 'Найдите f′(2), если f(x) = (5x − 1)^2.', 'correct_answer': '90', 'student_answer': '18'},
    {'id': '16', 'subject': 'math', 'language': 'kk', 'level': 'старшая школа', 'topic': 'тригонометрическое уравнение на отрезке', 'task': 'sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?', 'correct_answer': '13', 'student_answer': '11'},
    {'id': '63', 'subject': 'physics', 'language': 'ru', 'level': 'старшая школа', 'topic': 'период пружинного маятника', 'task': 'Груз массой 1,5 кг подвешен на пружине жёсткостью 160 Н/м. Найдите период колебаний. Ответ округлите до сотых, в секундах.', 'correct_answer': '0,61', 'student_answer': '64,89'},
    {'id': '9', 'subject': 'physics', 'language': 'kk', 'level': 'старшая школа', 'topic': 'закон радиоактивного распада', 'task': 'Изотоптың жартылай ыдырау периоды 8 тәулік. 2000 ядроның қаншасы 32 тәуліктен кейін ыдырамай қалады? Жауабын бүтін санға дейін дөңгелектеңіз.', 'correct_answer': '125', 'student_answer': '250'},
    {'id': '56', 'subject': 'chemistry', 'language': 'ru', 'level': 'старшая школа', 'topic': 'массовая доля элемента', 'task': 'Вычислите массовую долю элемента Fe в соединении Fe₂O₃ (M = 160 г/моль). Ответ в %, округлите до десятых.', 'correct_answer': '70', 'student_answer': '35'},
    {'id': '83', 'subject': 'chemistry', 'language': 'kk', 'level': 'старшая школа', 'topic': 'массовая доля элемента', 'task': 'H₃PO₄ құрамындағы O массалық үлесі қандай? Қосылыстың молярлық массасы 98 г/моль. Жауабын пайызбен, ондыққа дейін.', 'correct_answer': '65,3', 'student_answer': '16,3'},
    {'id': '85', 'subject': 'informatics', 'language': 'ru', 'level': 'вуз', 'topic': 'маска подсети', 'task': 'Сколько узлов можно адресовать в сети 192.168.0.0/29?', 'correct_answer': '6', 'student_answer': '8'},
    {'id': '71', 'subject': 'informatics', 'language': 'kk', 'level': 'старшая школа', 'topic': 'дополнительный код', 'task': '−25 санын 8 биттік қосымша кодта жазыңыз.', 'correct_answer': '11100111', 'student_answer': '11100110'},
    {'id': '57', 'subject': 'informatics', 'language': 'ru', 'level': 'старшая школа', 'topic': 'перевод из шестнадцатеричной системы', 'task': 'Переведите шестнадцатеричное число FFDB₁₆ в десятичную систему счисления.', 'correct_answer': '65499', 'student_answer': '65499'},
    {'id': '41', 'subject': 'math', 'language': 'kk', 'level': 'старшая школа', 'topic': 'сумма геометрической прогрессии', 'task': 'Геометриялық прогрессияның бірінші мүшесі 6, еселігі 4. Алғашқы 7 мүшенің қосындысын табыңыз.', 'correct_answer': '32766', 'student_answer': '32766'},
]


# Как ученики на самом деле пишут ответ: «f'(2)=90», «Ответ: 90», «жауабы 125»,
# «125 ядро», «6 узлов», «0,61 с», «11100111₂». Перед сравнением оставляем само значение.
_ANSWER_WORD = re.compile(r"^\s*(?:ответ|жауабы|жауап)\s*[:：=\-–—]?\s*", re.IGNORECASE)
_TRAILING_BASE = re.compile(r"[₀₁₂₃₄₅₆₇₈₉]+\s*$")
# слова отделены пробелом («2x» не трогаем); вплотную к числу — только %, °, точка
_NUMBER_THEN_WORDS = re.compile(r"^([-−+]?\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?)(?:\s+[^\d\s][^\d]*|\s*[%°‰.][^\d]*)$")


def clean_answer(text: str) -> str:
    """Убирает подпись перед ответом и слова/единицы после числа; само значение не меняет."""
    t = str(text).strip()
    t = _TRAILING_BASE.sub("", t)  # основание системы счисления: 11100111₂ → 11100111
    t = t.translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789"))
    t = _ANSWER_WORD.sub("", t)
    if "=" in t:  # x = 13, f'(2)=90; «35=70» — не ответ, а два числа: не трогаем
        left, right = t.rsplit("=", 1)
        # только «имя = ответ»: x = 13, f'(2) = 90; «2x=70» и «x=35=70» не засчитываем
        if t.count("=") == 1 and re.fullmatch(r"\s*[^\W\d_][\w′'’]*(?:\([^()=]*\))?\s*", left):
            t = right
    t = t.strip().lstrip(":：").strip()
    m = _NUMBER_THEN_WORDS.match(t)
    if m:  # 125 ядро, 6 узлов, 0,61 секунд, 70 %
        t = m.group(1)
    return t.strip()


def same_answer(student: str, correct: str) -> bool:
    """Совпадает ли ответ ученика с верным: сначала как есть, потом после очистки."""
    if not student.strip():
        return False
    if is_same_answer(student, correct):
        return True
    a, b = clean_answer(student), clean_answer(correct)
    return bool(a) and is_same_answer(a, b)


class SampleTutorRequest(BaseModel):
    sample_id: str
    student_answer: str


class CheckRequest(BaseModel):
    student_answer: str
    sample_id: str | None = None
    correct_answer: str | None = None


_SURROGATE = re.compile("[\ud800-\udfff]")


async def validation_error(request: Request, exc: RequestValidationError):
    """422 на неверное тело /demo/* и /courses/*. Обычный ответ FastAPI повторяет присланное
    значение (input), а NaN, 1e309 и одиночные половинки эмодзи (\\ud800) нельзя отдать в JSON:
    тогда тот же 422 без input, а не 500."""
    try:
        return await request_validation_exception_handler(request, exc)
    except (ValueError, UnicodeError):
        detail = [{"type": str(e.get("type", "")),
                   "loc": [x if isinstance(x, int) else _SURROGATE.sub("", str(x)) for x in e.get("loc", ())],
                   "msg": _SURROGATE.sub("", str(e.get("msg", "")))} for e in exc.errors()]
        return JSONResponse({"detail": detail}, status_code=422)


# Заголовки ответов сайта. CSP — только frame-ancestors (страницу нельзя встроить в чужой сайт):
# полную политику не вводим, во всех страницах есть встроенный <script> темы.
SITE_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Content-Security-Policy", "frame-ancestors 'self'"),
)


def is_site_path(path: str) -> bool:
    """Страница или статика сайта: главная, service worker и всё под /web."""
    return path in ("/", "/sw.js") or path == "/web" or path.startswith("/web/")


class SiteMiddleware:
    """gzip и заголовки SITE_HEADERS — только для ответов сайта (is_site_path). Запрос с Range
    (кусок файла) не сжимается: Content-Range указывает на байты несжатого файла."""

    def __init__(self, app, minimum_size: int = 1024, compresslevel: int = 6) -> None:
        self.app = app
        self.gzip = GZipMiddleware(self.with_headers, minimum_size=minimum_size, compresslevel=compresslevel)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not is_site_path(scope.get("path", "")):
            await self.app(scope, receive, send)
        elif "range" in Headers(scope=scope):
            await self.with_headers(scope, receive, send)
        else:
            await self.gzip(scope, receive, send)

    async def with_headers(self, scope, receive, send):
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SITE_HEADERS:
                    if name not in headers:
                        headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_headers)


SOURCE_HEADER = "X-Tutor-Source"
FALLBACK_HEADER = "X-Tutor-Fallback"   # то же имя, что у POST /tutor (app/server.py)


def answer_source(tutor, parsed) -> str:
    """Откуда разбор: «reference» — собран по эталонным разборам train.csv (TUTOR_REF_LOOKUP=1),
    «template» — шаблон (бэкенд rule, ответ не прошёл проверки или пустой), «model» — написала модель.
    Правила те же, что в server.answer_with_flag; last_stats читается в потоке вызова tutor.answer."""
    stats = getattr(tutor, "last_stats", None) or {}
    if stats.get("ref_lookup"):
        return "reference"
    rule = type(getattr(tutor, "backend", None)).__name__ == "RuleBackend"
    if parsed is None or rule or stats.get("fallback", False):
        return "template"
    return "model"


def source_headers(source: str) -> dict:
    """X-Tutor-Source всегда; X-Tutor-Fallback: 1 — как у POST /tutor, для любого ответа не от модели."""
    headers = {SOURCE_HEADER: source}
    if source != "model":
        headers[FALLBACK_HEADER] = "1"
    return headers


def install_demo(app: FastAPI, tutor) -> None:
    """Подключает эндпоинты /demo/* и отдаёт web/ по адресу /."""
    samples = {row["id"]: row for row in SAMPLES}
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_middleware(SiteMiddleware)
    router = APIRouter(prefix="/demo")

    @router.get("/info")
    def info():
        return {"backend": os.getenv("TUTOR_BACKEND", "rule"), "samples": len(samples)}

    @router.get("/samples")
    def list_samples():
        # Если ответ ученика в наборе верный (#41, #57), он и есть верный ответ: не отдаём его,
        # поле остаётся пустым («пример ошибки» для таких задач интерфейс не показывает).
        return [
            {"id": r["id"], "subject": r["subject"], "language": r["language"],
             "level": r["level"], "topic": r["topic"], "task": r["task"],
             "student_answer": "" if same_answer(r["student_answer"], r["correct_answer"]) else r["student_answer"]}
            for r in samples.values()
        ]

    @router.post("/tutor")
    def sample_tutor(req: SampleTutorRequest):
        # обычная (не async) функция: FastAPI зовёт её в одном потоке из пула, поэтому
        # tutor.answer и tutor.last_stats ниже читаются в том же потоке (как в server.answer_with_flag)
        row = samples.get(req.sample_id)
        if row is None:
            raise HTTPException(404, "unknown sample")
        parsed, _ = tutor.answer({
            "subject": row["subject"], "language": row["language"], "task": row["task"],
            "correct_answer": row["correct_answer"], "student_answer": req.student_answer})
        source = answer_source(tutor, parsed)
        body = parsed.to_dict() if parsed is not None else {"diagnosis": "", "hint_steps": [], "check_question": ""}
        return JSONResponse(body, headers=source_headers(source))

    @router.post("/check")
    def check(req: CheckRequest):
        if req.sample_id is not None:
            row = samples.get(req.sample_id)
            if row is None:
                raise HTTPException(404, "unknown sample")
            correct = row["correct_answer"]
        elif req.correct_answer is not None:
            correct = req.correct_answer
        else:
            raise HTTPException(422, "sample_id or correct_answer required")
        return {"correct": same_answer(req.student_answer, correct)}

    app.include_router(router)

    if WEB_DIR.is_dir():
        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(WEB_DIR / "index.html")

        # Тот же service worker, но с корня сайта: его область — весь сайт, поэтому главная `/`
        # тоже открывается без сервера. Браузер проверяет обновление при каждом визите (no-cache).
        @app.get("/sw.js", include_in_schema=False)
        def service_worker():
            return FileResponse(WEB_DIR / "sw.js", media_type="text/javascript",
                                headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})

        app.mount("/web", StaticFiles(directory=WEB_DIR), name="web")
