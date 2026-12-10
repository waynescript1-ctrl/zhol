"""Проверка всего класса: POST /class/check.

Учитель присылает таблицу ответов класса (CSV или JSON-список записей с полями /tutor
плюс необязательные student, topic, error_type, id). Колонки можно назвать и по-русски или
по-казахски: «Задача», «Верный ответ», «Ответ ученика», «Есеп», «Дұрыс жауап»… (HEADER_SYNONYMS).
Каждая запись проходит через тот же Tutor.answer, что и POST /tutor, по одной за раз. В ответе —
разбор по записям и сводка: доля верных по предметам, темам и языкам, самые частые ошибки, кому
из учеников нужна помощь.

Без сети и без библиотек сверх requirements.txt: CSV читается модулем csv, тело
multipart/form-data (загрузка файла из формы) — модулем email из стандартной библиотеки.

Параметры запроса:
  ui_lang=ru|kk   язык заголовков отчёта и сообщений об ошибках (по умолчанию ru)
  format=json|csv ответ в JSON (по умолчанию) или CSV-отчётом в UTF-8 с BOM
  sep=comma|semicolon  разделитель CSV-отчёта (Excel с русской локалью ждёт «;»)
"""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from email import policy
from email.parser import BytesParser

from fastapi import APIRouter, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from app.tutor import fallback_answer, student_is_right

log = logging.getLogger("tutor.classroom")

ROOT = Path(__file__).resolve().parent.parent
# казахские названия тем: словарь интерфейса web/phrases.js (window.TOPIC_KK) и topics_kk пакетов
PHRASES_JS = ROOT / "web" / "phrases.js"
COURSES_DIR = ROOT / "courses"

MAX_ROWS = 200
MAX_BYTES = 2 * 1024 * 1024
MAX_NAME_CHARS = 100
# ученику нужна помощь, если верных меньше этой доли
HELP_BELOW = 0.6
REQUIRED = ("task", "correct_answer", "student_answer")
# отчёт тренажёра (POST /courses/{name}/report) приходит без correct_answer, но с course и id
FROM_COURSE = ("course", "id")
# пример класса web/teacher.demo.csv тоже приходит без correct_answer: в нём source=check и id
# строки data/check.csv, верный ответ подставляет сервер из DEMO_ANSWERS. Хранится здесь, потому
# что в образ попадает только data/train.csv; совпадение с data/check.csv проверяет тест.
FROM_CHECK = ("source", "id")
DEMO_SOURCE = "check"
DEMO_ANSWERS = {
    "1": "378", "23": "1215/2", "2": "90", "13": "8", "19": "4", "28": "30", "20": "2,02",
    "14": "5", "17": "65,6", "58": "1,87", "15": "5", "7": "11", "12": "22,5", "78": "1,82",
    "22": "8,3", "65": "12,75", "48": "6,5",
}

# прежнее название колонки разбора в отчёте CSV (ru и kk): такой отчёт, загруженный обратно, тоже узнаётся
OLD_DIAGNOSIS_LABEL = "Диагноз"

LABELS = {
    "ru": {
        "n": "№", "id": "id", "student": "Ученик", "subject": "Предмет", "topic": "Тема",
        "language": "Язык", "task": "Задача", "student_answer": "Ответ ученика",
        "correct": "Верно", "yes": "да", "no": "нет", "diagnosis": "Разбор репетитора",
        "hints": "Подсказки", "check_question": "Проверочный вопрос", "status": "Статус",
        "skipped": "не проверено", "summary": "Итого", "checked": "Проверено",
        "correct_count": "Верных", "share": "Доля верных", "total": "Всего",
        "by_subject": "По предметам", "by_topic": "По темам", "by_language": "По языкам",
        "top_errors": "Частые ошибки", "error_type": "Тип ошибки", "count": "Сколько раз",
        "students": "Ученики", "needs_help": "Нужна поддержка",
        "lang_ru": "русский", "lang_kk": "казахский",
        "math": "математика", "physics": "физика", "chemistry": "химия",
        "informatics": "информатика",
        "err_empty": "Нет записей для проверки.",
        "err_too_many": f"Слишком много записей: отправьте не больше {MAX_ROWS} за раз.",
        "err_too_big": "Файл больше 2 МБ.",
        "err_columns": "В файле нет нужных колонок: {cols}.",
        "err_columns_report": "Похоже, это скачанный отчёт. Загрузите ответы класса в CSV.",
        "col_task": "задача", "col_correct_answer": "верный ответ", "col_student_answer": "ответ ученика",
        "err_unreadable": "Не удалось прочитать таблицу.",
        "reason_empty": "пустое условие или верный ответ",
        "reason_not_object": "запись не является объектом",
        "reason_not_text": "ученик, тема или тип ошибки — не текст",
    },
    "kk": {
        "n": "№", "id": "id", "student": "Оқушы", "subject": "Пән", "topic": "Тақырып",
        "language": "Тіл", "task": "Есеп", "student_answer": "Оқушының жауабы",
        "correct": "Дұрыс", "yes": "иә", "no": "жоқ", "diagnosis": "Репетитор талдауы",
        "hints": "Кеңестер", "check_question": "Тексеру сұрағы", "status": "Күйі",
        "skipped": "тексерілмеді", "summary": "Қорытынды", "checked": "Тексерілді",
        "correct_count": "Дұрыс жауаптар", "share": "Дұрыс жауап үлесі", "total": "Барлығы",
        "by_subject": "Пәндер бойынша", "by_topic": "Тақырыптар бойынша",
        "by_language": "Тілдер бойынша", "top_errors": "Жиі кездесетін қателер",
        "error_type": "Қате түрі", "count": "Саны", "students": "Оқушылар",
        "needs_help": "Қолдау керек", "lang_ru": "орыс тілі", "lang_kk": "қазақ тілі",
        "math": "математика", "physics": "физика", "chemistry": "химия",
        "informatics": "информатика",
        "err_empty": "Тексеретін жазба жоқ.",
        "err_too_many": f"Жазбалар тым көп: бір ретте {MAX_ROWS} жазбадан артық жібермеңіз.",
        "err_too_big": "Файл 2 МБ-тан үлкен.",
        "err_columns": "Кестеде мына бағандар жоқ: {cols}.",
        "err_columns_report": "Бұл жүктеп алынған нәтиже сияқты. Сыныптың жауаптарын CSV түрінде жүктеңіз.",
        "col_task": "есеп", "col_correct_answer": "дұрыс жауап", "col_student_answer": "оқушының жауабы",
        "err_unreadable": "Кестені оқу мүмкін болмады.",
        "reason_empty": "есеп немесе дұрыс жауап бос",
        "reason_not_object": "жазба объект емес",
        "reason_not_text": "оқушы, тақырып немесе қате түрі — мәтін емес",
    },
}


# имя файла отчёта, как у кнопки «Отчёт CSV» кабинета (web/teacher.js)
REPORT_NAME = {"ru": "otchet-klassa.csv", "kk": "synyp-qorytyndysy.csv"}


class InputError(Exception):
    def __init__(self, status: int, key: str, **fmt):
        super().__init__(key)
        self.status, self.key, self.fmt = status, key, fmt


# ---------------------------------------------------------------- чтение входа

async def read_limited(request: Request) -> bytes:
    """Тело запроса целиком, но не больше MAX_BYTES: чтение обрывается на превышении."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BYTES:
        raise InputError(413, "err_too_big")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BYTES:
            raise InputError(413, "err_too_big")
        chunks.append(chunk)
    return b"".join(chunks)


def decode_text(raw: bytes) -> str:
    """UTF-8 (с BOM или без); таблица из Excel на Windows бывает в cp1251."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


def file_from_multipart(raw: bytes, content_type: str) -> bytes:
    """Первая часть формы с файлом (или первая непустая часть) из multipart/form-data."""
    msg = BytesParser(policy=policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1", errors="replace") + b"\r\n\r\n" + raw)
    if not msg.is_multipart():
        raise InputError(400, "err_unreadable")
    parts = [p for p in msg.iter_parts() if p.get_content_disposition() == "form-data"]
    files = [p for p in parts if p.get_filename()] or parts
    for part in files:
        payload = part.get_payload(decode=True)
        if payload:
            return payload
    return b""


def error_message(e: InputError, ui: str) -> str:
    """Текст ошибки на языке интерфейса. Нет колонок: человеческие названия, технические — в скобках
    (так их называет подсказка у поля загрузки), для скачанного отчёта — что загрузить вместо него."""
    L = LABELS[ui]
    if e.key != "err_columns":
        return L[e.key].format(**e.fmt)
    cols = ", ".join(f'{L.get("col_" + c, c)} ({c})' for c in e.fmt["missing"])
    msg = L["err_columns"].format(cols=cols)
    return msg + " " + L["err_columns_report"] if e.fmt.get("report") else msg


# Названия колонок по-русски и по-казахски — как их пишет учитель в своей таблице («Задача; Верный ответ;
# Ответ ученика; Ученик; Тема; Предмет» / «Есеп; Дұрыс жауап; Оқушы жауабы; Оқушы; Тақырып; Пән»).
# Регистр, пробелы, «_» и «ё»/«е» не важны.
HEADER_SYNONYMS = {
    "task": ("задача", "задание", "условие", "условие задачи", "есеп", "есептің шарты", "тапсырма"),
    "correct_answer": ("верный ответ", "правильный ответ", "дұрыс жауап"),
    "student_answer": ("ответ ученика", "оқушы жауабы", "оқушының жауабы"),
    "student": ("ученик", "ученица", "имя", "имя ученика", "фио", "оқушы", "оқушының аты", "аты-жөні",
                "аты жөні"),
    "topic": ("тема", "тақырып"),
    "subject": ("предмет", "пән"),
    "language": ("язык", "язык задачи", "тіл", "есептің тілі"),
    "error_type": ("тип ошибки", "қате түрі"),
}


def _plain_header(name) -> str:
    text = str(name or "").strip().lower().replace("ё", "е")
    return re.sub(r"[\s_]+", " ", text)


_HEADER_ALIASES = {_plain_header(alias): key for key, names in HEADER_SYNONYMS.items() for alias in names}

# предмет словом («Математика», «Физика») — тем же кодом, что в примерах и пакетах (math, physics…)
SUBJECT_NAMES = {
    "математика": "math", "алгебра": "math", "геометрия": "math", "физика": "physics",
    "химия": "chemistry", "информатика": "informatics",
}


def header_key(name) -> str:
    """Ключ колонки: латинское имя как есть (task, correct_answer…) или по русскому/казахскому названию."""
    return _HEADER_ALIASES.get(_plain_header(name)) or re.sub(r"\s+", "_", str(name or "").strip().lower())


def subject_code(value):
    """«Математика» / «физика» → math / physics; код и незнакомое название — как есть."""
    if not isinstance(value, str):
        return value
    return SUBJECT_NAMES.get(_plain_header(value), value)


def unsafe_cell(value: str) -> str:
    """Обратное к safe_cell: снимает ровно тот апостроф, что он добавляет перед = + - @ tab CR."""
    if value[:1] == "'" and value[1:2] in ("=", "+", "-", "@", "\t", "\r"):
        return value[1:]
    return value


def parse_csv(text: str) -> list[dict]:
    lines = text.lstrip("﻿").splitlines()
    if not any(line.strip() for line in lines):
        return []
    head = next(line for line in lines if line.strip())
    # Excel с русской локалью сохраняет CSV через «;»
    delimiter = max((",", ";", "\t"), key=head.count)
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=delimiter)
    fields = [header_key(f) for f in (reader.fieldnames or [])]
    by_id = any(all(k in fields for k in keys) for keys in (FROM_COURSE, FROM_CHECK))
    required = [c for c in REQUIRED if not (c == "correct_answer" and by_id)]
    missing = [c for c in required if c not in fields]
    if missing:
        # отчёт кабинета (report_csv) с локализованными заголовками — частая ошибка: подсказываем прямо
        raw = {_plain_header(f) for f in (reader.fieldnames or [])}
        # колонка разбора — как в LABELS или «Диагноз», как она называлась в отчётах, скачанных раньше
        diag = {_plain_header(L["diagnosis"]) for L in LABELS.values()} | {_plain_header(OLD_DIAGNOSIS_LABEL)}
        report = any(_plain_header(L["student_answer"]) in raw for L in LABELS.values()) and bool(diag & raw)
        raise InputError(400, "err_columns", missing=tuple(missing), report=report)
    rows = []
    for rec in reader:
        row = {}
        for key, value in rec.items():
            if key is None:  # лишние ячейки в строке
                continue
            row[header_key(key)] = unsafe_cell(value) if value is not None else ""
        if any(str(v).strip() for v in row.values()):
            rows.append(row)
    return rows


def parse_json(text: str) -> list:
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("rows", data.get("records", [data]))
    if not isinstance(data, list):
        raise InputError(400, "err_unreadable")
    return data


def parse_records(raw: bytes, content_type: str) -> list:
    ctype = content_type.lower()
    if ctype.startswith("multipart/form-data"):
        raw = file_from_multipart(raw, content_type)
    text = decode_text(raw)
    stripped = text.strip()
    if not stripped:
        return []
    if "json" in ctype or stripped[0] in "[{":
        try:
            return parse_json(stripped)
        except ValueError:
            raise InputError(400, "err_unreadable") from None
    try:
        return parse_csv(text)
    except csv.Error:
        raise InputError(400, "err_unreadable") from None


# ---------------------------------------------------------------- проверка

def course_answer(course, task_id) -> str:
    """Верный ответ задачи учебного пакета courses/<course>/tasks.csv; пусто — пакета или задачи нет.
    Имя пакета проверяет та же course_dir, что и /courses/*: «..», «/» и прочее не проходят."""
    from fastapi import HTTPException

    from app.courses_api import course_dir, load_tasks  # здесь: courses_api импортирует classroom
    course, tid = str(course or "").strip(), str(task_id if task_id is not None else "").strip()
    if not course or not tid:
        return ""
    try:
        rows = load_tasks(course_dir(course))
    except (HTTPException, OSError):
        return ""
    return next((r.get("correct_answer") or "" for r in rows if r["id"] == tid), "")


def demo_answer(source, task_id) -> str:
    """Верный ответ строки примера класса (source=check и id); пусто — источник или id чужие."""
    if str(source or "").strip().lower() != DEMO_SOURCE:
        return ""
    return DEMO_ANSWERS.get(str(task_id if task_id is not None else "").strip(), "")


def fill_answer(rec: dict) -> dict:
    """Пустой correct_answer при заданных course и id (или source=check и id) — верный ответ
    из пакета или примера класса, на сервере. Явно присланный ответ не трогается."""
    if str(rec.get("correct_answer") or "").strip():
        return rec
    if rec.get("course"):
        found = course_answer(rec.get("course"), rec.get("id"))
    else:
        found = demo_answer(rec.get("source"), rec.get("id"))
    return {**rec, "correct_answer": found} if found else rec


_SURROGATE = re.compile("[\ud800-\udfff]")


def plain(value) -> str:
    """Строка для отчёта: без одиночных половинок эмодзи («\\ud800» из JSON), которые нельзя
    отдать в UTF-8 (иначе 500 при выдаче ответа)."""
    return _SURROGATE.sub("", str(value or "")).strip()


def row_id(value, n: int):
    """id записи для отчёта; нет id или он не годится для JSON (NaN, 1e309) — номер строки."""
    if value in (None, "") or (isinstance(value, float) and not math.isfinite(value)):
        return n
    return _SURROGATE.sub("", value) if isinstance(value, str) else value


def check_rows(records: list, tutor, normalize_row) -> list[dict]:
    """Каждая запись — через tutor.answer, последовательно. Битые записи не останавливают класс."""
    from app.courses_api import has_leak  # здесь: courses_api импортирует classroom

    out = []
    for n, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            out.append({"n": n, "status": "skipped", "reason": "not_object"})
            continue
        if any(isinstance(rec.get(k), (list, dict)) for k in ("student", "topic", "error_type")):
            out.append({"n": n, "status": "skipped", "reason": "not_text"})
            continue
        rec = fill_answer({header_key(k): v for k, v in rec.items()})
        rec["subject"] = subject_code(rec.get("subject"))
        row = normalize_row(rec)
        student = plain(rec.get("student"))[:MAX_NAME_CHARS]
        item = {
            "n": n,
            "id": row_id(row.get("id"), n),
            "student": student,
            "subject": row["subject"].lower(),
            "topic": plain(rec.get("topic")),
            "language": row["language"],
            "task": row["task"],
            "student_answer": row["student_answer"],
            "error_type": plain(rec.get("error_type")),
        }
        if not row["task"] or not row["correct_answer"]:
            item.update(status="skipped", reason="empty")
            out.append(item)
            continue
        right = student_is_right(row)
        try:
            parsed, _ = tutor.answer(row)
            # та же повторная проверка утечки, что в тренажёре (/courses/*/answer): отчёт класса
            # и проектор видит весь класс
            if (parsed is None or not parsed.diagnosis or len(parsed.hint_steps) < 2
                    or has_leak(parsed, row)):
                parsed = fallback_answer(row["language"], right, row.get("subject", ""))
        except Exception:  # noqa: BLE001 — сбой одной записи не роняет проверку класса
            log.exception("class check: row %s failed, fallback answer", n)
            parsed = fallback_answer(row["language"], right, row.get("subject", ""))
        item.update(status="checked", correct=right, answer=parsed.to_dict())
        out.append(item)
    return out


def share(correct: int, total: int) -> float:
    return round(correct / total, 3) if total else 0.0


def group(rows: list[dict], key: str) -> list[dict]:
    totals, rights = Counter(), Counter()
    for r in rows:
        k = r.get(key) or ""
        if not k:
            continue
        totals[k] += 1
        rights[k] += r["correct"]
    return [{"key": k, "total": totals[k], "correct": rights[k], "share": share(rights[k], totals[k])}
            for k in sorted(totals, key=lambda k: (share(rights[k], totals[k]), k))]


def summarize(items: list[dict]) -> dict:
    rows = [r for r in items if r["status"] == "checked"]
    correct = sum(r["correct"] for r in rows)
    wrong = [r for r in rows if not r["correct"]]
    by = "error_type" if any(r["error_type"] for r in wrong) else "subject"
    counts = Counter(r[by] for r in wrong if r[by])
    top = [{"key": k, "count": c} for k, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    students = group(rows, "student")
    for s in students:
        s["needs_help"] = s["share"] < HELP_BELOW
        weak = Counter(r["subject"] for r in rows if r["student"] == s["key"] and not r["correct"])
        s["weak_subjects"] = [k for k, _ in weak.most_common() if k]
    return {
        "total": len(items),
        "checked": len(rows),
        "skipped": len(items) - len(rows),
        "correct": correct,
        "share": share(correct, len(rows)),
        "by_subject": group(rows, "subject"),
        "by_topic": group(rows, "topic"),
        "by_language": group(rows, "language"),
        "top_errors": {"by": by, "items": top, "wrong": len(wrong)},
        "students": students,
        "needs_help": [s["key"] for s in students if s["needs_help"]],
    }


# ---------------------------------------------------------------- CSV-отчёт

def safe_cell(value) -> str:
    """Ячейка не должна стать формулой в Excel: «=», «@», «+»/«-» перед не-числом."""
    text = str(value)
    if text[:1] in ("=", "@", "\t", "\r") or (
            text[:1] in ("+", "-") and not re.fullmatch(r"[+-]\d+(?:[.,]\d+)?", text)):
        return "'" + text
    return text


_JS_STR = r'"((?:[^"\\\n]|\\.)*)"'
_TOPIC_PAIR = re.compile(r"^\s*" + _JS_STR + r"\s*:\s*" + _JS_STR + r"\s*,?\s*(?://.*)?$")


@lru_cache(maxsize=1)
def topic_names_kk() -> dict[str, str]:
    """{тема по-русски: по-казахски} из того же словаря, что показывает кабинет (web/phrases.js,
    window.TOPIC_KK), и topics_kk учебных пакетов courses/*/course.json. Без файлов — пусто."""
    names: dict[str, str] = {}
    try:
        text = PHRASES_JS.read_text(encoding="utf-8")
    except OSError:
        text = ""
    block = re.search(r"window\.TOPIC_KK\s*=\s*\{(.*?)\n\};", text, re.S)
    for line in (block.group(1).splitlines() if block else []):
        m = _TOPIC_PAIR.match(line)
        if m:
            try:
                names[json.loads(f'"{m.group(1)}"')] = json.loads(f'"{m.group(2)}"')
            except ValueError:
                continue
    for course in sorted(COURSES_DIR.glob("*/course.json")):
        try:
            extra = json.loads(course.read_text(encoding="utf-8")).get("topics_kk") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(extra, dict):
            names.update({str(k): str(v) for k, v in extra.items() if k and v})
    return names


_ERR_PAIR = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*" + _JS_STR + r"\s*,?\s*(?://.*)?$")


@lru_cache(maxsize=1)
def error_type_names() -> dict[str, dict[str, str]]:
    """{язык: {код ошибки: название}} из того же словаря, что показывает кабинет
    (web/phrases.js, window.ERROR_TYPE_NAME). Без файла — пусто."""
    names: dict[str, dict[str, str]] = {"ru": {}, "kk": {}}
    try:
        text = PHRASES_JS.read_text(encoding="utf-8")
    except OSError:
        return names
    block = re.search(r"window\.ERROR_TYPE_NAME\s*=\s*\{(.*?)\n\};", text, re.S)
    if not block:
        return names
    for lang in names:
        part = re.search(r"^\s*" + lang + r"\s*:\s*\{(.*?)^\s*\}", block.group(1), re.S | re.M)
        for line in (part.group(1).splitlines() if part else []):
            m = _ERR_PAIR.match(line)
            if m:
                try:
                    names[lang][m.group(1)] = json.loads(f'"{m.group(2)}"')
                except ValueError:
                    continue
    return names


def error_type_label(code: str, ui: str) -> str:
    """Название типа ошибки на языке отчёта; код без названия остаётся как есть."""
    return error_type_names().get(ui, {}).get(code, code)


def of_errors(count: int, wrong: int, ui: str) -> str:
    """«3 из 8 ошибок» / «8 қатенің ішінен 3»: доля частой ошибки со знаменателем."""
    if ui == "kk":
        return f"{wrong} қатенің ішінен {count}"
    word = "ошибки" if wrong % 10 == 1 and wrong % 100 != 11 else "ошибок"
    return f"{count} из {wrong} {word}"


def of_total(correct: int, total: int, ui: str) -> str:
    """«2 из 3» / «3 ішінен 2»: доля верных счётом, как в кабинете (web/teacher.js, ключ of)."""
    return f"{total} ішінен {correct}" if ui == "kk" else f"{correct} из {total}"


def topic_label(topic: str, ui: str) -> str:
    """Тема на языке отчёта: в kk — перевод из словаря, если он есть; иначе как пришла."""
    return topic_names_kk().get(topic, topic) if ui == "kk" and topic else topic


def report_csv(items: list[dict], summary: dict, ui: str, delimiter: str) -> bytes:
    L = LABELS[ui]

    def topic(t) -> str:
        return topic_label(str(t or ""), ui)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")

    def row(*cells):
        w.writerow([safe_cell(c) for c in cells])

    def label(key: str) -> str:
        return L.get(key, key)

    row(L["n"], L["id"], L["student"], L["subject"], L["topic"], L["language"], L["task"],
        L["student_answer"], L["correct"], L["diagnosis"], L["hints"], L["check_question"])
    for r in items:
        if r["status"] != "checked":
            row(r["n"], r.get("id", ""), r.get("student", ""), label(r.get("subject", "")),
                topic(r.get("topic", "")), label("lang_" + r["language"]) if r.get("language") else "",
                r.get("task", ""), r.get("student_answer", ""), L["skipped"],
                label("reason_" + r["reason"]), "", "")
            continue
        a = r["answer"]
        row(r["n"], r["id"], r["student"], label(r["subject"]), topic(r["topic"]), label("lang_" + r["language"]),
            r["task"], r["student_answer"], L["yes"] if r["correct"] else L["no"],
            a["diagnosis"], " | ".join(a["hint_steps"]), a["check_question"])

    row()
    row(L["summary"])
    row(L["total"], summary["total"])
    row(L["checked"], summary["checked"])
    row(L["correct_count"], summary["correct"])
    row(L["share"], of_total(summary["correct"], summary["checked"], ui))
    for key, title, fmt in (("by_subject", L["subject"], label), ("by_topic", L["topic"], topic),
                            ("by_language", L["language"], lambda k: label("lang_" + k))):
        if not summary[key]:
            continue
        row()
        row(L[key])
        row(title, L["total"], L["correct_count"], L["share"])
        groups = summary[key]
        if key == "by_topic":
            # как в кабинете: тема с одной записью не попадает в начало «самых трудных»
            groups = sorted(groups, key=lambda g: g["total"] < 2)
        for g in groups:
            row(fmt(g["key"]), g["total"], g["correct"], of_total(g["correct"], g["total"], ui))
    if summary["top_errors"]["items"]:
        row()
        row(L["top_errors"])
        by = summary["top_errors"]["by"]
        wrong = summary["top_errors"]["wrong"]
        row(L["error_type"] if by == "error_type" else L["subject"], L["count"])
        for e in summary["top_errors"]["items"]:
            row(error_type_label(e["key"], ui) if by == "error_type" else label(e["key"]),
                of_errors(e["count"], wrong, ui))
    if summary["students"]:
        row()
        row(L["students"])
        row(L["student"], L["total"], L["correct_count"], L["share"], L["needs_help"])
        for s in summary["students"]:
            row(s["key"], s["total"], s["correct"], of_total(s["correct"], s["total"], ui),
                L["yes"] if s["needs_help"] else L["no"])
    # BOM: Excel без него читает UTF-8 как cp1251 и ломает кириллицу
    return ("﻿" + buf.getvalue()).encode("utf-8")


# ---------------------------------------------------------------- эндпоинт

def install_classroom(app: FastAPI, tutor, normalize_row) -> None:
    """Подключает POST /class/check. normalize_row — та же нормализация записи, что у /tutor."""
    router = APIRouter(prefix="/class")

    @router.post("/check")
    async def class_check(request: Request, ui_lang: str = "ru", format: str = "json",  # noqa: A002
                          sep: str = "comma"):
        ui = "kk" if ui_lang.strip().lower() in ("kk", "kz", "қаз") else "ru"
        try:
            raw = await read_limited(request)
            records = parse_records(raw, request.headers.get("content-type", ""))
            if not records:
                raise InputError(400, "err_empty")
            if len(records) > MAX_ROWS:
                raise InputError(413, "err_too_many")
        except InputError as e:
            return JSONResponse({"error": e.key.removeprefix("err_"),
                                 "message": error_message(e, ui)}, status_code=e.status)
        # по одной записи: процессор занят моделью, параллельные вызовы только мешают
        items = await run_in_threadpool(check_rows, records, tutor, normalize_row)
        summary = summarize(items)
        if format.strip().lower() == "csv":
            body = report_csv(items, summary, ui, ";" if sep.strip().lower() in ("semicolon", ";") else ",")
            return Response(body, media_type="text/csv; charset=utf-8", headers={
                "Content-Disposition": f'attachment; filename="{REPORT_NAME[ui]}"'})
        for r in items:
            if r["status"] == "skipped":
                r["reason_text"] = LABELS[ui]["reason_" + r["reason"]]
        return {"ui_lang": ui, "summary": summary, "rows": items}

    app.include_router(router)
