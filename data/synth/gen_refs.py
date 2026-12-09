"""Генерация эталонных разборов (ref_*) для синтетических задач моделью-учителем.

Вход: CSV в формате data/train.csv с пустыми ref_diagnosis / ref_hints / ref_check
(по умолчанию data/synth/tasks_new_topics.csv). Для каждой строки строится промпт
с тремя примерами из train.csv того же языка и предмета, модель-учитель отвечает
JSON по схеме, ответ проходит фильтры. Принятые строки пишутся в synth_train.csv
(формат train.csv), отбракованные — в synth_rejected.csv с причиной.

Учитель — любой OpenAI-совместимый сервер (llama-server):
    python data/synth/gen_refs.py --workers 4 --resume
Проверка на заглушке: python data/synth/check_pipeline.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.leak import leaks_answer  # noqa: E402

SYNTH = ROOT / "data" / "synth"
COLUMNS = ["id", "subject", "level", "topic", "language", "task", "correct_answer",
           "student_answer", "is_correct", "error_type",
           "ref_diagnosis", "ref_hints", "ref_check"]
REJECT_COLUMNS = ["id", "language", "subject", "topic", "error_type", "is_correct",
                  "attempts", "reason", "raw"]

MAX_DIAG = 300
MAX_STEP = 200
MAX_CHECK = 200

KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
# служебные слова, которые бывают только в русском тексте
RU_MARKERS = {"и", "что", "это", "ты", "не", "на", "в", "во", "с", "со", "для", "как", "чтобы",
              "нужно", "если", "или", "то", "по", "от", "из", "к", "у", "же", "ли", "но", "при",
              "его", "её", "уже", "только", "надо", "можно", "когда", "так", "все", "всё", "был",
              "была", "было", "сколько", "чему", "равен", "равна", "найди", "запиши"}
RU_MARKER_SHARE = 0.08   # для kk: доля русских слов-маркеров не выше 8 %

CORRECT_PREFIX = {"ru": "Верно", "kk": "Дұрыс"}

SUBJECT_NAME = {
    "ru": {"math": "математика", "physics": "физика", "chemistry": "химия",
           "informatics": "информатика"},
    "kk": {"math": "математика", "physics": "физика", "chemistry": "химия",
           "informatics": "информатика"},
}

SCHEMA = {
    "type": "object",
    "properties": {
        "diagnosis": {"type": "string"},
        "hint_steps": {"type": "array", "items": {"type": "string"},
                       "minItems": 2, "maxItems": 4},
        "check_question": {"type": "string"},
    },
    "required": ["diagnosis", "hint_steps", "check_question"],
    "additionalProperties": False,
}

LANG_RULES = {
    "ru": ("Пиши по-русски, обращайся к ученику на «ты». "
           "Не используй казахские буквы и слова."),
    "kk": ("Пиши на грамотном, естественном казахском языке — так, как объясняет учитель "
           "в казахской школе. Обращайся к ученику на «сен». Используй казахскую школьную "
           "терминологию, не вставляй русские слова и не переводи дословно с русского. "
           "Формулы и обозначения оставляй как есть."),
}


def system_prompt(lang: str, subject: str) -> str:
    name = SUBJECT_NAME.get(lang, SUBJECT_NAME["ru"]).get(subject, subject)
    return (
        f"Ты — опытный репетитор по предмету «{name}». Ученик решил задачу, тебе даны условие, "
        "верный ответ, ответ ученика и метка типа ошибки. Напиши разбор для ученика.\n"
        f"{LANG_RULES.get(lang, LANG_RULES['ru'])}\n\n"
        "Требования:\n"
        f"1. diagnosis — 1–2 предложения, не длиннее {MAX_DIAG} знаков: какую конкретную ошибку "
        "допустил ученик (что именно он сделал не так), без общих слов.\n"
        f"2. hint_steps — 2–4 коротких шага, каждый не длиннее {MAX_STEP} знаков. Шаги ведут к "
        "решению, но последнее вычисление ученик делает сам.\n"
        "3. check_question — один короткий проверочный вопрос по той же идее, лучше на другом "
        "примере.\n"
        "4. Верный ответ дан только для понимания. НИКОГДА не пиши его ни в каком виде: ни "
        "числом, ни дробью, ни десятичным приближением, ни словами.\n"
        f"5. Если ответ ученика верный — diagnosis начинается с «{CORRECT_PREFIX.get(lang, 'Верно')}:» "
        "и объясняет, почему решение правильное; шаги углубляют понимание.\n"
        "6. Без приветствий, похвалы, эмодзи и символа «|». Стиль — как в примерах.\n"
        "Ответ — строго JSON: {\"diagnosis\": str, \"hint_steps\": [str, ...], "
        "\"check_question\": str}."
    )


def user_message(row: dict) -> str:
    correct = str(row.get("is_correct", "")).lower() == "true"
    error = "нет (ответ верный)" if correct else (row.get("error_type") or "не указана")
    return (
        f"Язык записи: {row['language']}\nУровень: {row.get('level', '')}\n"
        f"Тема: {row.get('topic', '')}\nЗадача: {row['task']}\n"
        f"Верный ответ (не писать!): {row['correct_answer']}\n"
        f"Ответ ученика: {row['student_answer']}\nТип ошибки: {error}"
    )


def reference_json(row: dict) -> str:
    return json.dumps({
        "diagnosis": row["ref_diagnosis"],
        "hint_steps": [s.strip() for s in row["ref_hints"].split("|") if s.strip()],
        "check_question": row["ref_check"],
    }, ensure_ascii=False)


# ---------- примеры из train.csv ----------

def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class FewShotPool:
    """Примеры того же языка и предмета; ближе — та же метка ошибки, тема, верность."""

    def __init__(self, rows: list[dict]):
        self.by_key: dict[tuple[str, str], list[dict]] = {}
        for r in rows:
            if r.get("ref_diagnosis") and r.get("ref_hints") and r.get("ref_check"):
                self.by_key.setdefault((r["language"], r["subject"]), []).append(r)

    @staticmethod
    def _words(text: str) -> set[str]:
        return set(re.findall(r"\w{4,}", text.lower()))

    def pick(self, row: dict, k: int = 3) -> list[dict]:
        pool = self.by_key.get((row["language"], row["subject"]), [])
        topic = self._words(row.get("topic", ""))
        correct = str(row.get("is_correct", "")).lower()

        def score(r: dict) -> tuple:
            s = 0.0
            if row.get("error_type") and r["error_type"] == row["error_type"]:
                s += 4
            if r["topic"] == row.get("topic"):
                s += 3
            s += len(topic & self._words(r["topic"]))
            if r["is_correct"].lower() == correct:
                s += 1
            return (-s, int(r["id"]) if str(r["id"]).isdigit() else 0)

        out, seen = [], set()
        for r in sorted((r for r in pool if r["task"] != row["task"]), key=score):
            if r["ref_diagnosis"] in seen:  # в train много почти одинаковых строк
                continue
            seen.add(r["ref_diagnosis"])
            out.append(r)
            if len(out) == k:
                break
        return out


def build_messages(row: dict, shots: list[dict]) -> list[dict]:
    msgs = [{"role": "system", "content": system_prompt(row["language"], row["subject"])}]
    for ex in shots:
        msgs.append({"role": "user", "content": user_message(ex)})
        msgs.append({"role": "assistant", "content": reference_json(ex)})
    msgs.append({"role": "user", "content": user_message(row)})
    return msgs


# ---------- фильтры ----------

def parse(raw: str) -> dict | None:
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return obj if isinstance(obj, dict) else None


def _ru_share(text: str) -> float:
    words = re.findall(r"[а-яёәғқңөұүһі]+", text.lower())
    if not words:
        return 0.0
    return sum(w in RU_MARKERS for w in words) / len(words)


def check_language(text: str, lang: str) -> str | None:
    has_kk = any(ch in KK_LETTERS for ch in text)
    if lang == "ru":
        return "lang: казахские буквы в русском тексте" if has_kk else None
    if lang == "kk":
        if not has_kk:
            return "lang: нет казахских букв"
        share = _ru_share(text)
        if share > RU_MARKER_SHARE:
            return f"lang: много русских слов ({share:.0%})"
    return None


def validate(obj: dict | None, row: dict) -> str | None:
    """None — строка годится, иначе причина отказа."""
    if obj is None:
        return "json: невалидный JSON"
    diag, steps, check = obj.get("diagnosis"), obj.get("hint_steps"), obj.get("check_question")
    if not isinstance(diag, str) or not isinstance(check, str) or not isinstance(steps, list) \
            or not all(isinstance(s, str) for s in steps):
        return "json: нарушена схема"
    steps = [s.strip() for s in steps if s.strip()]
    diag, check = diag.strip(), check.strip()
    if not diag or not check:
        return "json: пустое поле"
    if not 2 <= len(steps) <= 4:
        return f"format: шагов {len(steps)}, нужно 2–4"
    if any("|" in s for s in [diag, check, *steps]):
        return "format: символ | в тексте"
    if len(diag) > MAX_DIAG:
        return f"length: диагноз {len(diag)} > {MAX_DIAG}"
    if max(len(s) for s in steps) > MAX_STEP:
        return f"length: шаг > {MAX_STEP}"
    if len(check) > MAX_CHECK:
        return f"length: вопрос > {MAX_CHECK}"
    for field, text in [("diagnosis", diag), ("check_question", check)] + \
            [(f"hint_steps[{i}]", s) for i, s in enumerate(steps)]:
        if leaks_answer(text, row["correct_answer"], row["task"]):
            return f"leak: верный ответ в {field}"
    full = " ".join([diag, *steps, check])
    reason = check_language(full, row["language"])
    if reason:
        return reason
    prefix = CORRECT_PREFIX.get(row["language"], "Верно")
    starts_ok = diag.lower().startswith(prefix.lower())
    if str(row.get("is_correct", "")).lower() == "true":
        if not starts_ok:
            return f"style: ответ верный, диагноз должен начинаться с «{prefix}:»"
        if len(diag) < len(prefix) + 15:
            return "style: нет объяснения, почему ответ верный"
    elif starts_ok:
        return "style: ответ ученика неверный, а диагноз его подтверждает"
    return None


def to_row(row: dict, obj: dict) -> dict:
    out = {c: row.get(c, "") for c in COLUMNS}
    out["ref_diagnosis"] = obj["diagnosis"].strip()
    out["ref_hints"] = " | ".join(s.strip() for s in obj["hint_steps"] if s.strip())
    out["ref_check"] = obj["check_question"].strip()
    return out


# ---------- обращение к учителю ----------

class Teacher:
    def __init__(self, url: str, model: str, timeout: float, retries: int,
                 temperature: float, max_tokens: int):
        self.url, self.model, self.timeout = url, model, timeout
        self.retries, self.temperature, self.max_tokens = retries, temperature, max_tokens
        self.local = threading.local()

    def _session(self) -> requests.Session:
        if not hasattr(self.local, "s"):
            self.local.s = requests.Session()
        return self.local.s

    def ask(self, messages: list[dict]) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "tutor_ref", "strict": True,
                                                "schema": SCHEMA}},
        }
        last = None
        for attempt in range(1, self.retries + 1):
            try:
                r = self._session().post(self.url, json=body, timeout=self.timeout)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"] or ""
            except (requests.RequestException, KeyError, IndexError, ValueError) as e:
                last = e
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 10))
        raise RuntimeError(f"http: {type(last).__name__}: {str(last)[:200]}")


def process(row: dict, teacher: Teacher, pool: FewShotPool, attempts: int, k: int) \
        -> tuple[bool | None, dict]:
    """Генерирует до attempts раз, пока ответ не пройдёт фильтры.

    (True, строка) — принято; (False, запись) — отбраковано фильтрами;
    (None, запись) — сервер не ответил: строка никуда не пишется и при --resume
    будет взята снова.
    """
    messages = build_messages(row, pool.pick(row, k))
    reason, raw = "", ""
    for n in range(1, attempts + 1):
        try:
            raw = teacher.ask(messages)
        except RuntimeError as e:
            return None, {"id": row["id"], "reason": str(e)}
        obj = parse(raw)
        reason = validate(obj, row)
        if reason is None:
            return True, to_row(row, obj)
    rej = {"id": row["id"], "language": row["language"], "subject": row["subject"],
           "topic": row.get("topic", ""), "error_type": row.get("error_type", ""),
           "is_correct": row.get("is_correct", ""), "attempts": n, "reason": reason,
           "raw": raw[:2000]}
    return False, rej


# ---------- запуск ----------

def done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {r["id"] for r in read_csv(path)}


def open_writer(path: Path, columns: list[str], append: bool):
    exists = append and path.exists() and path.stat().st_size > 0
    f = open(path, "a" if append else "w", encoding="utf-8", newline="")
    w = csv.DictWriter(f, fieldnames=columns)
    if not exists:
        w.writeheader()
    return f, w


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tasks", type=Path, default=SYNTH / "tasks_new_topics.csv")
    ap.add_argument("--train", type=Path, default=ROOT / "data" / "train.csv")
    ap.add_argument("--out", type=Path, default=SYNTH / "synth_train.csv")
    ap.add_argument("--rejected", type=Path, default=SYNTH / "synth_rejected.csv")
    ap.add_argument("--url", default="http://127.0.0.1:8090/v1/chat/completions")
    ap.add_argument("--model", default="teacher")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="обработать не больше N новых строк")
    ap.add_argument("--resume", action="store_true",
                    help="дописывать в выходные файлы, пропуская уже обработанные id")
    ap.add_argument("--retry-rejected", action="store_true",
                    help="при --resume заново пробовать строки из файла отбраковки")
    ap.add_argument("--attempts", type=int, default=3, help="перегенераций при отказе фильтра")
    ap.add_argument("--retries", type=int, default=3, help="повторов HTTP-запроса")
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--max-tokens", type=int, default=600)
    ap.add_argument("--fewshot", type=int, default=3)
    args = ap.parse_args(argv)

    tasks = read_csv(args.tasks)
    pool = FewShotPool(read_csv(args.train))

    skip: set[str] = set()
    if args.resume:
        skip |= done_ids(args.out)
        if not args.retry_rejected:
            skip |= done_ids(args.rejected)
    todo = [r for r in tasks if r["id"] not in skip]
    if args.limit:
        todo = todo[: args.limit]
    print(f"задач: {len(tasks)}, уже готово: {len(skip)}, в работу: {len(todo)}", flush=True)

    teacher = Teacher(args.url, args.model, args.timeout, args.retries,
                      args.temperature, args.max_tokens)
    fo, wo = open_writer(args.out, COLUMNS, args.resume)
    fr, wr = open_writer(args.rejected, REJECT_COLUMNS, args.resume)
    lock = threading.Lock()
    stats = {"ok": 0, "rejected": 0}
    reasons: dict[str, int] = {}
    t0 = time.time()
    try:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = [ex.submit(process, r, teacher, pool, args.attempts, args.fewshot)
                    for r in todo]
            for i, fut in enumerate(as_completed(futs), 1):
                ok, rec = fut.result()
                with lock:
                    if ok is None:
                        stats["http"] = stats.get("http", 0) + 1
                        if stats["http"] <= 3:
                            print(f"id {rec['id']}: {rec['reason']}", flush=True)
                    elif ok:
                        wo.writerow(rec)
                        fo.flush()
                        stats["ok"] += 1
                    else:
                        wr.writerow(rec)
                        fr.flush()
                        stats["rejected"] += 1
                        key = rec["reason"].split(":")[0]
                        reasons[key] = reasons.get(key, 0) + 1
                if i % 25 == 0 or i == len(futs):
                    print(f"{i}/{len(futs)} принято {stats['ok']}, отброшено "
                          f"{stats['rejected']}, {time.time() - t0:.0f} с", flush=True)
    finally:
        fo.close()
        fr.close()
    print(f"итог: принято {stats['ok']}, отброшено {stats['rejected']} {reasons or ''}")
    if stats.get("http"):
        print(f"без ответа сервера: {stats['http']} (не записаны, повторите с --resume)")
        print(f"выход: {args.out}\nотбраковка: {args.rejected}")
        return 2
    print(f"выход: {args.out}\nотбраковка: {args.rejected}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
