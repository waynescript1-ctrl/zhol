"""Учебные пакеты для тренажёра ученика: /courses/*.

  GET  /courses                          — список пакетов из courses/<имя>/
  GET  /courses/{name}/tasks?lang=&topic= — задачи пакета БЕЗ верного ответа
  POST /courses/{name}/answer            — {id, student_answer, student?}: сервер сам
                                           сравнивает с верным ответом и зовёт репетитора
  POST /courses/{name}/report            — {student, attempts: [{id, student_answer}]}:
                                           CSV для кабинета учителя (POST /class/check)

Верный ответ задачи не уходит в браузер ни в списке задач, ни в разборе: разбор проходит
через ту же защиту от утечки, что и POST /tutor, плюс ещё одну проверку здесь.
Исключение — CSV-отчёт для учителя: /class/check без колонки correct_answer не проверяет,
поэтому верный ответ подставляет сервер, и только для задач, которые ученик уже решал.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.classroom import MAX_NAME_CHARS, MAX_ROWS, safe_cell
from app.demo import clean_answer, same_answer
from app.leak import leaks_answer
from app.tutor import TutorAnswer, fallback_answer, is_same_answer

ROOT = Path(__file__).resolve().parent.parent
COURSES_DIR = ROOT / "courses"
NAME_RE = re.compile(r"[a-z0-9_-]{1,64}")
MAX_ANSWER_CHARS = 200
# колонки, которые принимает POST /class/check и кабинет учителя (как web/teacher.demo.csv)
REPORT_FIELDS = ("id", "student", "subject", "topic", "language", "task",
                 "correct_answer", "student_answer", "error_type")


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


def public_task(row: dict) -> dict:
    """Только то, что видит ученик: без correct_answer, примера ответа и эталонов."""
    return {"id": row["id"], "subject": row.get("subject", ""), "level": row.get("level", ""),
            "topic": row.get("topic", ""), "language": row.get("language", ""),
            "task": row["task"]}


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
    student: str | None = None


class Attempt(BaseModel):
    id: str | int
    student_answer: str = Field(max_length=MAX_ANSWER_CHARS)


class ReportRequest(BaseModel):
    student: str = ""
    attempts: list[Attempt] = Field(max_length=MAX_ROWS)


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
        return [public_task(r) for r in rows]

    @router.post("/{name}/answer")
    async def answer(name: str, req: AnswerRequest):
        _, row = find(name, req.id)
        student_answer = req.student_answer.strip()
        if not student_answer:
            raise HTTPException(422, "empty answer")
        correct = same_answer(student_answer, row["correct_answer"])
        # репетитору — значение без подписи и единиц, если по нему ответ засчитан
        sent = student_answer
        if correct and not is_same_answer(student_answer, row["correct_answer"]):
            sent = clean_answer(student_answer)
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
    def report(name: str, req: ReportRequest):
        folder = course_dir(name)
        by_id = {r["id"]: r for r in load_tasks(folder)}
        student = req.student.strip()[:MAX_NAME_CHARS]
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
            # засчитанный тренажёром ответ «7,5 В» пишем как «7,5»: /class/check сравнивает строже
            right = same_answer(ans, row["correct_answer"])
            if right and not is_same_answer(ans, row["correct_answer"]):
                ans = clean_answer(ans)
            w.writerow([safe_cell(v) for v in (
                row["id"], student, row.get("subject", ""), row.get("topic", ""),
                row.get("language", ""), row["task"], row["correct_answer"], ans,
                "" if right else typical_error(ans, row))])
        if not seen:
            raise HTTPException(422, "no attempts")
        filename = f"practice_{name}.csv"
        return Response(("﻿" + buf.getvalue()).encode("utf-8"),
                        media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    app.include_router(router)
