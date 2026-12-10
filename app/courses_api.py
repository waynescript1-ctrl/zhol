"""Учебные пакеты для тренажёра ученика: /courses/*.

  GET  /courses                          — список пакетов из courses/<имя>/
  GET  /courses/{name}/tasks?lang=&topic= — задачи пакета БЕЗ верного ответа
  POST /courses/{name}/answer            — {id, student_answer, student?}: сервер сам
                                           сравнивает с верным ответом и зовёт репетитора
  POST /courses/{name}/report            — {student, attempts: [{id, student_answer}]}:
                                           CSV для кабинета учителя (POST /class/check);
                                           тело не больше MAX_REPORT_BYTES, иначе 413 с текстом
                                           на ru/kk (?ui_lang=ru|kk, как у POST /class/check)
  POST /courses/answer-key               — {tasks: [{course, id}]}: ключ ответов к листку для печати
                                           из кабинета учителя; только с этого компьютера

Верный ответ задачи не уходит в браузер ни в списке задач, ни в разборе, ни в CSV-отчёте:
разбор проходит через ту же защиту от утечки, что и POST /tutor, плюс ещё одну проверку здесь.
Исключение одно — ключ ответов для учителя: только названные задачи (не больше KEY_MAX) и только
запросом с компьютера, где запущен сервер (127.0.0.1, ::1 или адрес localhost). С телефона ученика
по адресу школьной сети — 403.
В отчёте вместо верного ответа — колонки course и id; POST /class/check сам берёт верный ответ
из courses/<course>/tasks.csv (app/classroom.py, course_answer).
"""

from __future__ import annotations

import csv
import io
import json
import re
from fractions import Fraction
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError

from app.classroom import MAX_NAME_CHARS, MAX_ROWS, plain, safe_cell
from app.demo import _SURROGATE, clean_answer, same_answer
from app.leak import _answer_unit, _task_unit, leaks_answer
from app.tutor import TutorAnswer, fallback_answer, is_same_answer

ROOT = Path(__file__).resolve().parent.parent
COURSES_DIR = ROOT / "courses"
NAME_RE = re.compile(r"[a-z0-9_-]{1,64}")
MAX_ANSWER_CHARS = 200
# колонки отчёта ученика: как web/teacher.demo.csv, но без correct_answer — вместо него course и id,
# по которым POST /class/check сам находит верный ответ на сервере
REPORT_FIELDS = ("course", "id", "student", "subject", "topic", "language", "task",
                 "student_answer", "error_type")
# Тело POST /courses/{name}/report: MAX_ROWS попыток по MAX_ANSWER_CHARS символов — меньше 100 КБ
# даже в кириллице; 512 КБ — с запасом на экранирование \uXXXX. Больше — 413, тело дальше не читается.
MAX_REPORT_BYTES = 512 * 1024
REPORT_TOO_BIG = {
    "ru": "Слишком много данных для отчёта: не больше 512 КБ за раз.",
    "kk": "Есеп беруге деректер тым көп: бір ретте 512 КБ-тан аспауы керек.",
}


def course_dir(name: str) -> Path:
    """Папка пакета по имени. Только [a-z0-9_-]: «..», «/», «%2F» и прочее — 404."""
    if not NAME_RE.fullmatch(name or ""):
        raise HTTPException(404, "unknown course")
    folder = (COURSES_DIR / name).resolve()
    if folder.parent != COURSES_DIR.resolve() or not (folder / "tasks.csv").is_file():
        raise HTTPException(404, "unknown course")
    return folder


def load_meta(folder: Path) -> dict | None:
    js, ym = folder / "course.json", folder / "course.yaml"
    try:
        if js.is_file():
            return json.loads(js.read_text(encoding="utf-8"))
        if ym.is_file():
            import yaml  # type: ignore  # необязательная зависимость
            return yaml.safe_load(ym.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — битый пакет просто не показываем
        return None
    return None


_CACHE: dict[Path, tuple[float, list[dict]]] = {}


def load_tasks(folder: Path) -> list[dict]:
    """tasks.csv пакета; перечитывается, только если файл изменился."""
    path = folder / "tasks.csv"
    mtime = path.stat().st_mtime
    hit = _CACHE.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if (r.get("task") or "").strip()]
    _CACHE[path] = (mtime, rows)
    return rows


def topics_kk(meta: dict | None) -> dict:
    """Переводы тем пакета на казахский (course.json, topics_kk): {тема: перевод}."""
    raw = (meta or {}).get("topics_kk") or {}
    return {str(k): str(v) for k, v in raw.items() if str(v).strip()} if isinstance(raw, dict) else {}


def public_task(row: dict, kk: dict | None = None) -> dict:
    """Только то, что видит ученик: без correct_answer, примера ответа и эталонов."""
    topic = row.get("topic", "")
    return {"id": row["id"], "subject": row.get("subject", ""), "level": row.get("level", ""),
            "topic": topic, "topic_kk": (kk or {}).get(topic) or topic,
            "language": row.get("language", ""), "task": row["task"]}


_DECIMALS = re.compile(r"^-?\d+(?:[.,](\d+))?$")


def unit_equal(student: str, correct: str, task: str) -> bool:
    """Ответ ученика с единицей той же величины, что и ответ задачи, после перевода единиц:
    «2000 мВ» при верном «2» (условие «в вольтах»/«вольтпен»). Перевод — таблица единиц app/leak.py.
    Голое число без единицы сюда не попадает: его сравнивает same_answer."""
    got = _answer_unit(student)
    if got is None:
        return False
    value, unit = got
    target = _answer_unit(correct)
    if target is not None:
        want, tunit = target
        text = clean_answer(correct)
    else:
        tunit, text = _task_unit(task or ""), clean_answer(correct)
        m = _DECIMALS.match(text.strip())
        if tunit is None or not m:
            return False
        want = Fraction(text.strip().replace(",", "."))
    if tunit.qty != unit.qty or tunit.name == unit.name:
        return False
    base = value * unit.factor + unit.offsets[0]
    conv = (base - tunit.offsets[0]) / tunit.factor
    if conv == want:
        return True
    m = _DECIMALS.match(text.strip())
    digits = len(m.group(1) or "") if m else 0
    # верный ответ округлён до digits знаков: «7468 мВ» при «7,47» — тот же ответ точнее
    return digits >= 1 and abs(conv - want) <= Fraction(1, 2 * 10 ** digits)


def is_right(student: str, row: dict) -> bool:
    """Засчитывает ли тренажёр ответ: как /demo/check, плюс ответ в других единицах."""
    return (same_answer(student, row["correct_answer"])
            or unit_equal(student, row["correct_answer"], row.get("task", "")))


def course_info(name: str, folder: Path, meta: dict, rows: list[dict]) -> dict:
    topics = list(meta.get("topics") or [])
    for r in rows:  # темы из задач, которых нет в course.json, тоже показываем
        if r.get("topic") and r["topic"] not in topics:
            topics.append(r["topic"])
    langs = [lang for lang in (meta.get("languages") or ["ru", "kk"]) if lang in ("ru", "kk")]
    return {
        "name": name,
        "title": meta.get("title") or name,
        "title_kk": meta.get("title_kk") or meta.get("title") or name,
        "subject": meta.get("subject", ""),
        "languages": langs,
        "tasks": len(rows),
        "tasks_by_language": {lang: sum(r.get("language") == lang for r in rows) for lang in langs},
        "topics": topics,
        # перевод темы для казахской страницы; темы без перевода показываются как есть
        "topics_kk": {t: topics_kk(meta).get(t) or t for t in topics},
    }


def has_leak(ans: TutorAnswer, row: dict) -> bool:
    correct, task = row["correct_answer"], row["task"]
    return (leaks_answer(ans.diagnosis, correct, task)
            or any(leaks_answer(h, correct, task) for h in ans.hint_steps)
            or leaks_answer(ans.check_question, correct, task, question=True))


def typical_error(answer: str, row: dict) -> str:
    """Метка ошибки из пакета, если неверный ответ ученика совпал с типичным неверным ответом
    задачи (колонки student_answer и error_type в tasks.csv). Иначе пусто: не угадываем."""
    sample, label = (row.get("student_answer") or "").strip(), (row.get("error_type") or "").strip()
    if label and sample and same_answer(answer, sample):
        return label
    return ""


class AnswerRequest(BaseModel):
    id: str | int
    student_answer: str = Field(max_length=MAX_ANSWER_CHARS)
    student: str | None = Field(default=None, max_length=MAX_NAME_CHARS)


class Attempt(BaseModel):
    id: str | int
    student_answer: str = Field(max_length=MAX_ANSWER_CHARS)


class ReportRequest(BaseModel):
    student: str = Field(default="", max_length=MAX_NAME_CHARS)  # как maxlength поля в practice.html
    attempts: list[Attempt] = Field(max_length=MAX_ROWS)


class TooBig(Exception):
    pass


async def read_report_body(request: Request) -> bytes:
    """Тело запроса, но не больше MAX_REPORT_BYTES: чтение обрывается на превышении
    (как read_limited в app/classroom.py)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_REPORT_BYTES:
        raise TooBig
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_REPORT_BYTES:
            raise TooBig
        chunks.append(chunk)
    return b"".join(chunks)


def ui_of(request: Request) -> str:
    """Язык сообщения: ?ui_lang=ru|kk, иначе первый язык браузера (Accept-Language), иначе ru."""
    ui = request.query_params.get("ui_lang", "").strip().lower()
    if not ui:
        ui = request.headers.get("accept-language", "").split(",")[0].strip().lower()
    return "kk" if ui[:2] in ("kk", "kz") or ui.startswith("қаз") else "ru"


# ключ ответов: на листке для печати не больше 6 задач — 12 с запасом
KEY_MAX = 12
LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")


class KeyTask(BaseModel):
    course: str = Field(max_length=64)
    id: str | int


class KeyRequest(BaseModel):
    tasks: list[KeyTask] = Field(max_length=KEY_MAX)


def is_local(request: Request) -> bool:
    """Запрос с компьютера, где запущен сервер: адрес клиента 127.x/::1 или адрес страницы localhost
    (так открывает кабинет браузер учителя, в том числе при запуске в Docker с пробросом порта).
    Телефон ученика открывает сайт по адресу школьной сети — этот запрос не местный."""
    client = request.client.host if request.client else ""
    if client == "::1" or client.startswith("127."):
        return True
    host = (request.headers.get("host") or "").strip().lower()
    host = host[1:host.index("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
    return host in LOCAL_HOSTS


def install_courses(app: FastAPI, tutor) -> None:
    """Подключает /courses/* к приложению с тем же репетитором, что и POST /tutor."""
    router = APIRouter(prefix="/courses")

    def find(name: str, task_id) -> tuple[Path, dict]:
        folder = course_dir(name)
        tid = str(task_id).strip()
        for r in load_tasks(folder):
            if r["id"] == tid:
                return folder, r
        raise HTTPException(404, "unknown task")

    @router.post("/answer-key")
    def answer_key(req: KeyRequest, request: Request):
        """Верные ответы только к названным задачам листка — для учителя, с этого компьютера."""
        if not is_local(request):
            raise HTTPException(403, "answer key is available on this computer only")
        out, seen = [], set()
        for item in req.tasks:
            course, tid = item.course.strip(), str(item.id).strip()
            if (course, tid) in seen:
                continue
            seen.add((course, tid))
            try:
                rows = load_tasks(course_dir(course))
            except HTTPException:
                continue
            row = next((r for r in rows if r["id"] == tid), None)
            if row is not None and (row.get("correct_answer") or "").strip():
                out.append({"course": course, "id": tid, "correct_answer": row["correct_answer"].strip()})
        return out

    @router.get("")
    def list_courses():
        out = []
        if COURSES_DIR.is_dir():
            for folder in sorted(COURSES_DIR.iterdir()):
                if not (folder.is_dir() and NAME_RE.fullmatch(folder.name)
                        and (folder / "tasks.csv").is_file()):
                    continue
                meta = load_meta(folder)
                if meta is None:
                    continue
                out.append(course_info(folder.name, folder, meta, load_tasks(folder)))
        return out

    @router.get("/{name}/tasks")
    def tasks(name: str, lang: str | None = None, topic: str | None = None):
        rows = load_tasks(course_dir(name))
        if lang:
            lang = "kk" if lang.strip().lower() in ("kk", "kz", "қаз") else "ru"
            rows = [r for r in rows if r.get("language") == lang]
        if topic:
            rows = [r for r in rows if r.get("topic") == topic]
        kk = topics_kk(load_meta(course_dir(name)))
        return [public_task(r, kk) for r in rows]

    @router.post("/{name}/answer")
    async def answer(name: str, req: AnswerRequest):
        _, row = find(name, req.id)
        student_answer = req.student_answer.strip()
        if not student_answer:
            raise HTTPException(422, "empty answer")
        correct = is_right(student_answer, row)
        # репетитору — значение без подписи и единиц, если по нему ответ засчитан;
        # ответ в других единицах («2000 мВ» при «2») — уже переведённым, то есть верным
        sent = student_answer
        if correct and not is_same_answer(student_answer, row["correct_answer"]):
            sent = (clean_answer(student_answer) if same_answer(student_answer, row["correct_answer"])
                    else row["correct_answer"])
        tutor_row = {"id": row["id"], "subject": row.get("subject", ""),
                     "language": row.get("language", "ru"), "task": row["task"],
                     "correct_answer": row["correct_answer"], "student_answer": sent}
        lang = "kk" if tutor_row["language"] == "kk" else "ru"
        try:
            parsed, _ = await run_in_threadpool(tutor.answer, tutor_row)
        except Exception:  # noqa: BLE001 — ученик получает запасной разбор, а не 500
            parsed = None
        if (parsed is None or not parsed.diagnosis or len(parsed.hint_steps) < 2
                or has_leak(parsed, tutor_row)):
            parsed = fallback_answer(lang, correct, tutor_row["subject"])
        return {"id": row["id"], "correct": correct, **parsed.to_dict()}

    @router.post("/{name}/report")
    async def report(name: str, request: Request):
        course_dir(name)  # неизвестный пакет — 404 до чтения тела
        try:
            raw = await read_report_body(request)
        except TooBig:
            msg = REPORT_TOO_BIG[ui_of(request)]
            # detail — его показывает тренажёр (web/practice.js); error и message — как у POST /class/check
            return JSONResponse({"error": "too_big", "message": msg, "detail": msg}, status_code=413)
        # json.loads, как у FastAPI: одиночные половинки эмодзи (\ud800) в имени — не ошибка
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as e:
            raise RequestValidationError([{"type": "json_invalid", "loc": ("body", getattr(e, "pos", 0)),
                                           "msg": "JSON decode error", "input": {},
                                           "ctx": {"error": getattr(e, "msg", str(e))}}]) from None
        # проверка max_length не принимает строку с половинкой эмодзи; в отчёте их всё равно нет (plain)
        if isinstance(data, dict) and isinstance(data.get("student"), str):
            data["student"] = _SURROGATE.sub("", data["student"])
        try:
            req = ReportRequest.model_validate(data)
        except ValidationError as e:
            raise RequestValidationError(
                [{**err, "loc": ("body", *err["loc"])} for err in e.errors(include_url=False)]) from None
        return await run_in_threadpool(make_report, name, req)

    def make_report(name: str, req: ReportRequest) -> Response:
        folder = course_dir(name)
        by_id = {r["id"]: r for r in load_tasks(folder)}
        student = plain(req.student)[:MAX_NAME_CHARS]  # без половинок эмодзи: иначе 500 в UTF-8
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(REPORT_FIELDS)
        seen = set()
        for a in req.attempts:
            tid = str(a.id).strip()
            row = by_id.get(tid)
            ans = a.student_answer.strip()
            if row is None or tid in seen or not ans:
                continue
            seen.add(tid)
            # засчитанный тренажёром ответ «7,5 В» пишем как «7,5»: /class/check сравнивает строже;
            # «2000 мВ» при ответе в вольтах — переведённым в единицу задачи (ученик его уже нашёл)
            right = is_right(ans, row)
            if right and not is_same_answer(ans, row["correct_answer"]):
                ans = (clean_answer(ans) if same_answer(ans, row["correct_answer"])
                       else row["correct_answer"])
            # верного ответа в файле нет: /class/check находит его по course и id
            w.writerow([safe_cell(v) for v in (
                name, row["id"], student, row.get("subject", ""), row.get("topic", ""),
                row.get("language", ""), row["task"], ans,
                "" if right else typical_error(ans, row))])
        if not seen:
            raise HTTPException(422, "no attempts")
        filename = f"practice_{name}.csv"
        return Response(("﻿" + buf.getvalue()).encode("utf-8"),
                        media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    app.include_router(router)
