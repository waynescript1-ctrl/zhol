"""Генерация эталонных разборов (ref_*) для синтетических задач моделью-учителем.

Вход: CSV в формате data/train.csv с пустыми ref_diagnosis / ref_hints / ref_check
(по умолчанию data/synth/tasks_new_topics.csv). Для каждой строки:

1. (--verify) учитель сначала сам коротко решает задачу, не видя верного ответа;
   если его ответ расходится с correct_answer — строка отбрасывается;
2. строится промпт с тремя примерами из train.csv того же языка и предмета,
   учитель отвечает JSON по схеме, ответ проходит построчные фильтры
   (при отказе — перегенерация до --attempts раз).

Принятые строки пишутся построчно в synth_train.csv (формат train.csv), отбракованные —
в synth_rejected.csv с причиной. В конце набор фильтруется целиком (повторная проверка,
дедупликация почти одинаковых подсказок, баланс ru/kk по темам) в synth_final.csv,
счётчики причин отсева — в synth_report.json.

Обрыв не страшен: повторный запуск продолжает с места (id из обоих файлов пропускаются,
недописанная последняя строка удаляется). --fresh — начать заново.

Учитель — любой OpenAI-совместимый сервер (llama-server с --jinja):
    python data/synth/gen_refs.py --verify --workers 2

Второй круг: --prompt v2 (prompts/teacher_v2_{ru,kk}.txt — правила против дефектов
audit_synth.py, примеры только из эталонов без дефектов) и --audit-filter (ответ с серьёзным
дефектом audit_synth — отказ фильтра и перегенерация; --kk-max-len p75 — ещё и kk-разбор
длиннее 75-го перцентиля эталонов kk по символам). Без флагов поведение как в первом круге.
Посмотреть промпт без модели: python data/synth/gen_refs.py --prompt v2 --dry-run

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
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.leak import _as_number, is_same_answer, leaks_answer, normalize  # noqa: E402
from app.tutor import TutorAnswer, language_ok, student_is_right  # noqa: E402

SYNTH = ROOT / "data" / "synth"
TRAIN = ROOT / "data" / "train.csv"
PROMPTS = SYNTH / "prompts"
# v1 — промпт первого круга (system_prompt ниже, не менять: им размечен synth_train.csv);
# v2 — prompts/teacher_v2_{ru,kk}.txt: правила против дефектов из audit_synth.py
PROMPT_VERSIONS = ("v1", "v2")
COLUMNS = ["id", "subject", "level", "topic", "language", "task", "correct_answer",
           "student_answer", "is_correct", "error_type",
           "ref_diagnosis", "ref_hints", "ref_check"]
REJECT_COLUMNS = ["id", "language", "subject", "topic", "error_type", "is_correct",
                  "attempts", "reason", "raw"]

# запасные пределы длины, если train.csv недоступен (иначе — 5–95 перцентиль эталонов)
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

# ученик прав, а диагноз говорит об ошибке
ERROR_TALK = {
    "ru": re.compile(r"ошиб|неверн|неправильн|не так\b|перепутал|забыл|не уч[её]л|потерял", re.I),
    "kk": re.compile(r"қател|қате\s+(?:жібер|бар|жаса|кетт|кетк)|дұрыс\s+емес|ұмыт|шатастыр|ескермеді",
                     re.I),
}
# ученик ошибся, а диагноз его подтверждает
OK_TALK = {
    "ru": re.compile(r"^\W*(?:верно|правильно|молодец)|(?<!не )(?:ответ\w*|решени\w*)\s+(?:верн|правильн)",
                     re.I),
    "kk": re.compile(r"^\W*(?:дұрыс|жарайсың|керемет)|жауаб\w*\s+дұрыс(?!\s+емес)", re.I),
}

# смешение алфавитов внутри слова («ыдыrau», «Kатализатор») и иероглифы
_WORD = re.compile(r"[^\W\d_]+")
_LATIN = re.compile(r"[a-zA-Z]")
_CYR = re.compile(r"[а-яёәғқңөұүһіА-ЯЁӘҒҚҢӨҰҮҺІ]")
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯豈-﫿]")

NEAR_DUP = 0.85      # шаги одной строки похожи сильнее — почти одинаковые
NEAR_DUP_SET = 0.92  # подсказки двух строк одной темы и языка похожи сильнее — дубль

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

# самопроверка: сначала решение, потом ответ (порядок полей = порядок генерации)
VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "solution": {"type": "string"},
        "answer": {"type": "string"},
    },
    "required": ["solution", "answer"],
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


@lru_cache(maxsize=None)
def _prompt_template(version: str, lang: str) -> str:
    return (PROMPTS / f"teacher_{version}_{lang}.txt").read_text(encoding="utf-8").strip()


def system_prompt(lang: str, subject: str, version: str = "v1") -> str:
    if version not in PROMPT_VERSIONS:
        raise ValueError(f"неизвестная версия промпта: {version}")
    name = SUBJECT_NAME.get(lang, SUBJECT_NAME["ru"]).get(subject, subject)
    if version != "v1":
        lang = lang if lang in ("ru", "kk") else "ru"
        return (_prompt_template(version, lang).replace("{subject}", name)
                .replace("{prefix}", CORRECT_PREFIX[lang]))
    return (
        f"Ты — опытный репетитор по предмету «{name}». Ученик решил задачу, тебе даны условие, "
        "верный ответ, ответ ученика и метка типа ошибки. Напиши разбор для ученика.\n"
        f"{LANG_RULES.get(lang, LANG_RULES['ru'])}\n\n"
        "Требования:\n"
        "1. diagnosis — 1–2 коротких предложения: какую конкретную ошибку "
        "допустил ученик (что именно он сделал не так), без общих слов.\n"
        "2. hint_steps — 2–4 коротких шага. Шаги ведут к "
        "решению, но последнее вычисление ученик делает сам.\n"
        "3. check_question — один короткий проверочный вопрос со знаком «?» по той же идее, "
        "лучше на другом примере.\n"
        "4. Верный ответ дан только для понимания. НИКОГДА не пиши его ни в каком виде: ни "
        "числом, ни дробью, ни десятичным приближением, ни словами.\n"
        f"5. Если ответ ученика верный — diagnosis начинается с «{CORRECT_PREFIX.get(lang, 'Верно')}:» "
        "и объясняет, почему решение правильное, не говоря об ошибках; шаги углубляют понимание.\n"
        "6. Без приветствий, похвалы, эмодзи и символа «|». Длина и стиль — как в примерах.\n"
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


VERIFY_SYSTEM = (
    "Ты — сильный решатель школьных и вузовских задач по математике, физике, химии и "
    "информатике. Реши задачу сам. solution — коротко ход решения (до 5 предложений, "
    "ключевые формулы и промежуточные числа). answer — только итоговый ответ в той форме, "
    "которую требует условие (с нужным округлением, без единиц и пояснений). "
    "Ответ — строго JSON: {\"solution\": str, \"answer\": str}."
)


def verify_messages(row: dict) -> list[dict]:
    """Только условие: ни верного ответа, ни ответа ученика учитель не видит."""
    return [{"role": "system", "content": VERIFY_SYSTEM},
            {"role": "user", "content": f"Задача: {row['task']}\nРеши задачу и дай ответ."}]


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

    def __init__(self, rows: list[dict], keep=None):
        """keep(row) -> bool — предпочтительные примеры (v2: эталоны без дефектов): берутся
        первыми, остальные — только если предпочтительных меньше k (в физике их мало)."""
        self.by_key: dict[tuple[str, str], list[dict]] = {}
        self.second: set[int] = set()  # id() строк, не прошедших keep
        for r in rows:
            if r.get("ref_diagnosis") and r.get("ref_hints") and r.get("ref_check"):
                self.by_key.setdefault((r["language"], r["subject"]), []).append(r)
                if keep is not None and not keep(r):
                    self.second.add(id(r))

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
            return (id(r) in self.second, -s, int(r["id"]) if str(r["id"]).isdigit() else 0)

        out, seen = [], set()
        for r in sorted((r for r in pool if r["task"] != row["task"]), key=score):
            if r["ref_diagnosis"] in seen:  # в train много почти одинаковых строк
                continue
            seen.add(r["ref_diagnosis"])
            out.append(r)
            if len(out) == k:
                break
        return out


def build_messages(row: dict, shots: list[dict], prompt: str = "v1") -> list[dict]:
    msgs = [{"role": "system", "content": system_prompt(row["language"], row["subject"], prompt)}]
    for ex in shots:
        msgs.append({"role": "user", "content": user_message(ex)})
        msgs.append({"role": "assistant", "content": reference_json(ex)})
    msgs.append({"role": "user", "content": user_message(row)})
    return msgs


# ---------- пределы длины по эталонам ----------

def _pct(values: list[int], p: float) -> int:
    v = sorted(values)
    return v[min(len(v) - 1, max(0, round(p / 100 * (len(v) - 1))))]


def length_bounds(rows: list[dict], lo: float = 5, hi: float = 95) -> dict:
    """{(язык, поле): (мин, макс)} — lo/hi перцентили длины эталонов.

    Поля: diagnosis, check, hints (все шаги вместе через « | »), step (один шаг — 1–99
    перцентиль: требовать 5–95 от каждого шага значило бы выбросить треть хороших строк).
    Одинаковые эталоны считаются один раз.
    """
    seen, vals = set(), defaultdict(list)
    for r in rows:
        key = (r.get("ref_diagnosis"), r.get("ref_hints"), r.get("ref_check"))
        if not all(key) or key in seen:
            continue
        seen.add(key)
        lang = r["language"]
        steps = [s.strip() for s in r["ref_hints"].split(" | ") if s.strip()]
        vals[(lang, "diagnosis")].append(len(r["ref_diagnosis"].strip()))
        vals[(lang, "check")].append(len(r["ref_check"].strip()))
        vals[(lang, "hints")].append(len(" | ".join(steps)))
        vals[(lang, "step")].extend(len(s) for s in steps)
    out = {}
    for (lang, field), v in vals.items():
        a, b = (1, 99) if field == "step" else (lo, hi)
        out[(lang, field)] = (_pct(v, a), _pct(v, b))
    return out


@lru_cache(maxsize=1)
def default_bounds() -> dict:
    return length_bounds(read_csv(TRAIN)) if TRAIN.exists() else {}


def _bound(bounds: dict, lang: str, field: str) -> tuple[int, int]:
    fallback = {"diagnosis": (1, MAX_DIAG), "check": (1, MAX_CHECK), "step": (1, MAX_STEP),
                "hints": (1, 4 * MAX_STEP)}[field]
    return bounds.get((lang, field), fallback)


# ---------- фильтры одной строки ----------

def parse(raw: str) -> dict | None:
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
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


def bad_script(text: str) -> str | None:
    """Иероглифы или слово, где латиница смешана с кириллицей (двойники a/е/о/р/с/х…)."""
    if _CJK.search(text):
        return "иероглифы"
    for w in _WORD.findall(text):
        if _LATIN.search(w) and _CYR.search(w):
            return f"латиница внутри слова «{w}»"
    return None


def _norm(text: str) -> str:
    """Для сравнения похожести: регистр, цифры -> 0, без пунктуации."""
    t = re.sub(r"\d+", "0", str(text).lower())
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t)).strip()


def similar(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def validate(obj: dict | None, row: dict, bounds: dict | None = None) -> str | None:
    """None — строка годится, иначе причина отказа «вид: подробности».

    Виды по порядку: json, format, script, lang, leak, style, length, dup.
    """
    if obj is None:
        return "json: невалидный JSON"
    if set(obj) != {"diagnosis", "hint_steps", "check_question"}:
        return "json: нарушена схема (лишние или нет полей)"
    diag, steps, check = obj.get("diagnosis"), obj.get("hint_steps"), obj.get("check_question")
    if not isinstance(diag, str) or not isinstance(check, str) or not isinstance(steps, list) \
            or not all(isinstance(s, str) for s in steps):
        return "json: нарушена схема"
    steps = [s.strip() for s in steps if s.strip()]
    diag, check = diag.strip(), check.strip()
    if not diag or not check:
        return "json: пустое поле"
    lang = row["language"]
    if not 2 <= len(steps) <= 4:
        return f"format: шагов {len(steps)}, нужно 2–4"
    if any("|" in s for s in [diag, check, *steps]):
        return "format: символ | в тексте"
    if "?" not in check:
        return "format: в проверочном вопросе нет «?»"

    for text in [diag, *steps, check]:
        why = bad_script(text)
        if why:
            return f"script: {why}"

    if not language_ok(TutorAnswer(diag, steps, check), lang):
        return "lang: поле не на языке записи"
    reason = check_language(" ".join([diag, *steps, check]), lang)
    if reason:
        return reason

    # утечка — по каждому полю и при любой верности ответа ученика (ученик прав — число
    # всё равно не повторяем); вопрос проверяется строже («… 4 м/с?»)
    correct, task = row["correct_answer"], row["task"]
    for field, text in [("diagnosis", diag)] + [(f"hint_steps[{i}]", s) for i, s in enumerate(steps)]:
        if leaks_answer(text, correct, task):
            return f"leak: верный ответ в {field}"
    if leaks_answer(check, correct, task, question=True):
        return "leak: верный ответ в check_question"

    prefix = CORRECT_PREFIX.get(lang, "Верно")
    right = student_is_right(row) or str(row.get("is_correct", "")).lower() == "true"
    if right:
        if not diag.lower().startswith(prefix.lower()):
            return f"style: ответ верный, диагноз должен начинаться с «{prefix}»"
        if len(diag) < len(prefix) + 15:
            return "style: нет объяснения, почему ответ верный"
        if ERROR_TALK.get(lang, ERROR_TALK["ru"]).search(diag):
            return "style: ответ верный, а диагноз говорит об ошибке"
    elif OK_TALK.get(lang, OK_TALK["ru"]).search(diag) or diag.lower().startswith(prefix.lower()):
        return "style: ответ ученика неверный, а диагноз его подтверждает"

    bounds = default_bounds() if bounds is None else bounds
    for field, n in [("diagnosis", len(diag)), ("check", len(check)),
                     ("hints", len(" | ".join(steps)))] + [("step", len(s)) for s in steps]:
        a, b = _bound(bounds, lang, field)
        if not a <= n <= b:
            return f"length: {field} {n} вне {a}–{b}"

    fields = [diag, *steps, check]
    for i in range(len(fields)):
        for j in range(i + 1, len(fields)):
            if similar(fields[i], fields[j]) >= NEAR_DUP:
                return "dup: почти одинаковые поля внутри разбора"
    return None


def to_row(row: dict, obj: dict) -> dict:
    out = {c: row.get(c, "") for c in COLUMNS}
    out["ref_diagnosis"] = obj["diagnosis"].strip()
    out["ref_hints"] = " | ".join(s.strip() for s in obj["hint_steps"] if s.strip())
    out["ref_check"] = obj["check_question"].strip()
    return out


def row_obj(row: dict) -> dict:
    return json.loads(reference_json(row))


# ---------- самопроверка учителя ----------

def _decimals(text: str) -> int:
    m = re.search(r"\d[.,](\d+)", str(text))
    return len(m.group(1)) if m else 0


def _strip_lhs(text: str) -> str:
    """«x = 5», «Ответ: 5» -> «5»."""
    t = str(text).strip()
    t = re.sub(r"^\s*(?:ответ|жауабы?|answer)\s*[:\-—]\s*", "", t, flags=re.I)
    if "=" in t and not t.lstrip().startswith(("(", "[")):
        t = t.rsplit("=", 1)[1]
    return t.strip().rstrip(".")


def answers_agree(got: str, correct: str, tol: float = 0.005) -> bool:
    """Совпадает ли ответ учителя с верным: точно, по числу с допуском tol (доля)
    или после округления до числа знаков верного ответа."""
    got = _strip_lhs(got)
    if not got:
        return False
    if is_same_answer(got, correct):
        return True
    a, b = _as_number(got), _as_number(correct)
    if a is None or b is None or re.fullmatch(r"[01]{4,}", correct.strip()):
        return normalize(got).replace(" ", "") == normalize(correct).replace(" ", "")
    if b.denominator == 1 and not _decimals(correct) and "/" not in correct:
        # целый ответ — точно; у больших сумм допускается расхождение округления на 1
        return a == b or (abs(b) >= 1000 and abs(a - b) <= 1)
    if b == 0:
        return abs(a) <= Fraction(tol)
    if abs(a - b) / abs(b) <= Fraction(tol):
        return True
    return Fraction(round(a, _decimals(correct))) == b


# ---------- обращение к учителю ----------

class Teacher:
    def __init__(self, url: str, model: str, timeout: float, retries: int,
                 temperature: float, max_tokens: int, thinking: bool = False,
                 reasoning_effort: str = ""):
        self.url, self.model, self.timeout = url, model, timeout
        self.retries, self.temperature, self.max_tokens = retries, temperature, max_tokens
        self.thinking, self.reasoning_effort = thinking, reasoning_effort
        self.local = threading.local()

    def _session(self) -> requests.Session:
        if not hasattr(self.local, "s"):
            self.local.s = requests.Session()
        return self.local.s

    def body(self, messages: list[dict], schema: dict = SCHEMA, name: str = "tutor_ref",
             max_tokens: int | None = None, temperature: float | None = None) -> dict:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": name, "strict": True, "schema": schema}},
            # Qwen3: без размышлений (llama-server с --jinja передаёт это в шаблон чата)
            "chat_template_kwargs": {"enable_thinking": bool(self.thinking)},
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        return body

    def ask(self, messages: list[dict], **kw) -> str:
        body = self.body(messages, **kw)
        last = None
        for attempt in range(1, self.retries + 1):
            try:
                r = self._session().post(self.url, json=body, timeout=self.timeout)
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"] or ""
                return re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
            except (requests.RequestException, KeyError, IndexError, ValueError, TypeError) as e:
                last = e
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 10))
        raise RuntimeError(f"http: {type(last).__name__}: {str(last)[:200]}")


def _reject(row: dict, n: int, reason: str, raw: str) -> dict:
    return {"id": row["id"], "language": row["language"], "subject": row["subject"],
            "topic": row.get("topic", ""), "error_type": row.get("error_type", ""),
            "is_correct": row.get("is_correct", ""), "attempts": n, "reason": reason,
            "raw": (raw or "")[:2000]}


def self_check(row: dict, teacher: Teacher, tol: float, max_tokens: int) -> tuple[str | None, str]:
    """(None, raw) — учитель решил так же; иначе (причина, raw). RuntimeError — сеть."""
    raw = teacher.ask(verify_messages(row), schema=VERIFY_SCHEMA, name="solve",
                      max_tokens=max_tokens, temperature=0.0)
    obj = parse(raw)
    if not obj or not isinstance(obj.get("answer"), str):
        return "verify: учитель не дал ответ", raw
    if not answers_agree(obj["answer"], row["correct_answer"], tol):
        return (f"verify: учитель получил «{obj['answer'][:40]}», "
                f"верный «{row['correct_answer']}»"), raw
    return None, raw


# ---------- фильтр дефектов audit_synth.py (--audit-filter) ----------

def _audit_module():
    if str(SYNTH) not in sys.path:
        sys.path.insert(0, str(SYNTH))
    import audit_synth  # noqa: PLC0415 — нужен только с --audit-filter и v2
    return audit_synth


def audit_detectors(train_rows: list[dict]) -> tuple[str, ...]:
    """Серьёзные детекторы audit_synth, которые на эталоне не ложные (та же калибровка,
    что у audit_synth.py --write-clean)."""
    a = _audit_module()
    return a.calibrated_serious(a.summarize(train_rows))


def audit_reason(out_row: dict, detectors: tuple[str, ...]) -> str | None:
    """None — дефектов нет; иначе «audit: детектор (что нашёл)»."""
    hits = _audit_module().audit_row(out_row)
    for name in detectors:
        if name in hits:
            return f"audit: {name} ({hits[name][:40]})"
    return None


def ref_len(row: dict) -> int:
    """Длина разбора в символах: диагноз + шаги (без « | ») + вопрос."""
    steps = [s.strip() for s in str(row.get("ref_hints", "")).split("|") if s.strip()]
    return len(str(row.get("ref_diagnosis", "")).strip()) + sum(map(len, steps)) \
        + len(str(row.get("ref_check", "")).strip())


def kk_len_limit(train_rows: list[dict], spec: str) -> int:
    """--kk-max-len: «p75» — 75-й перцентиль ref_len эталонов kk (одинаковые эталоны один раз),
    число — предел в символах, пусто или 0 — без предела."""
    spec = str(spec or "").strip().lower()
    if not spec or spec == "0":
        return 0
    if spec.isdigit():
        return int(spec)
    m = re.fullmatch(r"p(\d{1,2})", spec)
    if not m:
        raise ValueError(f"--kk-max-len: ждём pNN или число, получено «{spec}»")
    seen, vals = set(), []
    for r in train_rows:
        key = (r.get("ref_diagnosis"), r.get("ref_hints"), r.get("ref_check"))
        if r.get("language") == "kk" and all(key) and key not in seen:
            seen.add(key)
            vals.append(ref_len(r))
    return _pct(vals, int(m.group(1))) if vals else 0


class AuditFilter:
    """Фильтр второго круга: серьёзные детекторы audit_synth и (по желанию) предел длины kk.
    Вызов: filter(строка в формате train.csv) -> None или причина «audit: …»."""

    def __init__(self, detectors: tuple[str, ...], kk_max: int = 0):
        self.detectors, self.kk_max = tuple(detectors), int(kk_max or 0)

    def __call__(self, out_row: dict) -> str | None:
        reason = audit_reason(out_row, self.detectors) if self.detectors else None
        if reason is None and self.kk_max and out_row.get("language") == "kk":
            n = ref_len(out_row)
            if n > self.kk_max:
                reason = f"audit: kk_long ({n} > {self.kk_max} символов)"
        return reason


def make_audit_filter(args, train_rows: list[dict]) -> AuditFilter | None:
    if not getattr(args, "audit_filter", False):
        return None
    return AuditFilter(audit_detectors(train_rows),
                       kk_len_limit(train_rows, getattr(args, "kk_max_len", "")))


def audit_clean(row: dict) -> bool:
    """Эталон без единого дефекта по всем детекторам audit_synth (для примеров v2)."""
    return not _audit_module().audit_row(row)


# проверочный вопрос «да/нет»: ru — частица «ли» («Можно ли…?», «получается ли…?»),
# kk — вопросительная частица в конце («… бола ма?», «… кіре ме?»)
_YES_NO = {"ru": re.compile(r"(?<![\w-])ли(?![\w-])", re.I),
           "kk": re.compile(r"(?<![\w-])(?:ма|ме|ба|бе|па|пе)\s*\?\s*$", re.I)}


def yes_no_check(row: dict) -> bool:
    lang = "kk" if row.get("language") == "kk" else "ru"
    return bool(_YES_NO[lang].search(str(row.get("ref_check", ""))))


def v2_example_filter(train_rows: list[dict]):
    """Примеры v2 в диалоге: эталоны без дефектов audit_synth, с открытым проверочным
    вопросом, kk — не длиннее 75-го перцентиля эталонов kk (промпт v2 просит краткости)."""
    kk_max = kk_len_limit(train_rows, "p75")

    def keep(r: dict) -> bool:
        if yes_no_check(r) or not audit_clean(r):
            return False
        return not (kk_max and r.get("language") == "kk" and ref_len(r) > kk_max)
    return keep


def process(row: dict, teacher: Teacher, pool: FewShotPool, attempts: int, k: int,
            verify: bool = False, tol: float = 0.005, verify_tokens: int = 700,
            bounds: dict | None = None, prompt: str = "v1",
            audit: "AuditFilter | None" = None) -> tuple[bool | None, dict]:
    """(True, строка) — принято; (False, запись) — отбраковано фильтрами или самопроверкой;
    (None, запись) — сервер не ответил: строка никуда не пишется и будет взята снова."""
    try:
        if verify:
            reason, raw = self_check(row, teacher, tol, verify_tokens)
            if reason:
                return False, _reject(row, 1, reason, raw)
        messages = build_messages(row, pool.pick(row, k), prompt)
        reason, raw, n = "", "", 0
        for n in range(1, attempts + 1):
            raw = teacher.ask(messages)
            obj = parse(raw)
            reason = validate(obj, row, bounds)
            if reason is None and audit:
                reason = audit(to_row(row, obj))
            if reason is None:
                return True, to_row(row, obj)
        return False, _reject(row, n, reason, raw)
    except RuntimeError as e:
        return None, {"id": row["id"], "reason": str(e)}
    except Exception as e:  # noqa: BLE001 — одна строка не должна ронять ночной прогон
        return None, {"id": row["id"], "reason": f"error: {type(e).__name__}: {e}"}


# ---------- фильтры всего набора ----------

def kind(reason: str) -> str:
    return reason.split(":")[0].strip() or "?"


def dedup(rows: list[dict], near: float = NEAR_DUP_SET) -> tuple[list[dict], list[dict]]:
    """Убирает строки с почти одинаковыми подсказками (та же тема и язык) — остаётся первая."""
    kept, dropped = [], []
    by_group: dict[tuple, list[str]] = defaultdict(list)
    exact: set[str] = set()
    for r in rows:
        key = _norm(r["ref_hints"])
        grp = (r["language"], r["topic"])
        if key in exact or any(similar(r["ref_hints"], h) >= near for h in by_group[grp]):
            dropped.append(r)
            continue
        exact.add(key)
        by_group[grp].append(r["ref_hints"])
        kept.append(r)
    return kept, dropped


def balance(rows: list[dict], per_topic_cap: int = 0) -> tuple[list[dict], list[dict]]:
    """В каждой теме ru и kk поровну (по меньшему), не больше per_topic_cap на язык.
    Внутри темы и языка берутся строки по порядку id, чередуя верные и неверные ответы
    в исходной пропорции."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["topic"], r["language"])].append(r)
    kept, dropped = [], []
    for topic in sorted({t for t, _ in groups}):
        ru, kk = groups.get((topic, "ru"), []), groups.get((topic, "kk"), [])
        n = min(len(ru), len(kk))
        if per_topic_cap:
            n = min(n, per_topic_cap)
        for g in (ru, kk):
            g = sorted(g, key=lambda r: int(r["id"]) if str(r["id"]).isdigit() else 0)
            kept.extend(g[:n])
            dropped.extend(g[n:])
    other = [r for r in rows if r["language"] not in ("ru", "kk")]
    dropped.extend(other)
    kept_ids = {id(r) for r in kept}
    return [r for r in rows if id(r) in kept_ids], dropped


def finalize(accepted: list[dict], rejected: list[dict], n_tasks: int,
             bounds: dict | None = None, near: float = NEAR_DUP_SET,
             per_topic_cap: int = 0, do_balance: bool = True,
             audit: "AuditFilter | None" = None) -> tuple[list[dict], dict]:
    """Повторная проверка, дедупликация, баланс. Возвращает (строки, отчёт).
    audit — детекторы audit_synth (--audit-filter): строки с ними тоже уходят."""
    refilter: Counter = Counter()
    clean = []
    for r in accepted:
        reason = validate(row_obj(r), r, bounds)
        if reason is None and audit:
            reason = audit(r)
        if reason:
            refilter[kind(reason)] += 1
        else:
            clean.append(r)
    clean, dups = dedup(clean, near)
    if do_balance:
        final, unbalanced = balance(clean, per_topic_cap)
    else:
        final, unbalanced = clean, []
    report = {
        "tasks": n_tasks,
        "processed": len(accepted) + len(rejected),
        "not_processed": max(0, n_tasks - len(accepted) - len(rejected)),
        "generated_ok": len(accepted),
        "rejected_generation": dict(Counter(kind(r["reason"]) for r in rejected).most_common()),
        "rejected_generation_detail": dict(Counter(r["reason"] for r in rejected).most_common(30)),
        "rejected_refilter": dict(refilter.most_common()),
        "rejected_near_duplicate": len(dups),
        "dropped_balance": len(unbalanced),
        "final": len(final),
        "final_by_language": dict(Counter(r["language"] for r in final)),
        "final_by_is_correct": dict(Counter(r["is_correct"] for r in final)),
        "final_by_subject": dict(Counter(r["subject"] for r in final)),
        "final_by_topic": dict(sorted(Counter(r["topic"] for r in final).items())),
        "length_bounds": {f"{lang}.{field}": list(v) for (lang, field), v in
                          sorted((bounds if bounds is not None else default_bounds()).items())},
    }
    return final, report


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


# ---------- запуск ----------

def read_complete(path: Path, columns: list[str], required: str) -> list[dict]:
    """Строки файла, записанные целиком (обрыв мог оставить половину последней строки)."""
    if not path.exists() or path.stat().st_size == 0:
        return []
    text = path.read_bytes().decode("utf-8", "replace")
    # строка пишется целиком с переводом строки: хвост без него — оборванная запись
    text = text[: text.rfind("\n") + 1]
    recs: list[list[str]] = []
    try:
        for rec in csv.reader(text.splitlines(True), strict=True):
            recs.append(rec)
    except csv.Error:
        pass  # обрыв внутри многострочного поля в кавычках: целые записи до него уже собраны
    out = []
    for rec in recs:
        if rec == columns or len(rec) != len(columns):
            continue
        r = dict(zip(columns, rec))
        if r["id"] and r[required]:
            out.append(r)
    return out


def repair(path: Path, columns: list[str], required: str) -> list[dict]:
    """Оставляет в файле только целые строки: обрыв мог оставить половину последней."""
    rows = read_complete(path, columns, required)
    if path.exists() and path.stat().st_size:
        write_csv(path, rows, columns)
    return rows


def interleave(rows: list[dict]) -> list[dict]:
    """Порядок обработки: по кругу по (тема, язык) — при обрыве набор всё равно сбалансирован."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r.get("topic", ""), r.get("language", ""))].append(r)
    queues = [groups[k] for k in sorted(groups)]
    out, i = [], 0
    while any(queues):
        for q in queues:
            if i < len(q):
                out.append(q[i])
        i += 1
        if all(i >= len(q) for q in queues):
            break
    return out


def open_writer(path: Path, columns: list[str], append: bool):
    exists = append and path.exists() and path.stat().st_size > 0
    f = open(path, "a" if append else "w", encoding="utf-8", newline="")
    w = csv.DictWriter(f, fieldnames=columns)
    if not exists:
        w.writeheader()
    return f, w


def run_finalize(args, n_tasks: int) -> dict:
    bounds = length_bounds(read_csv(args.train), args.len_lo, args.len_hi) \
        if args.train.exists() else {}
    acc = read_complete(args.out, COLUMNS, "ref_check")
    rej = read_complete(args.rejected, REJECT_COLUMNS, "reason")
    audit = make_audit_filter(args, read_csv(args.train)) if args.train.exists() else None
    final, report = finalize(acc, rej, n_tasks, bounds, args.near_dup, args.per_topic_cap,
                             not args.no_balance, audit)
    write_csv(args.final, final, COLUMNS)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"итоговый набор: {len(final)} строк -> {args.final}; отчёт -> {args.report}")
    print(json.dumps({k: report[k] for k in ("generated_ok", "rejected_generation",
                                             "rejected_refilter", "rejected_near_duplicate",
                                             "dropped_balance", "final_by_language")},
                     ensure_ascii=False))
    return report


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tasks", type=Path, default=SYNTH / "tasks_new_topics.csv")
    ap.add_argument("--train", type=Path, default=TRAIN)
    ap.add_argument("--out", type=Path, default=SYNTH / "synth_train.csv")
    ap.add_argument("--rejected", type=Path, default=SYNTH / "synth_rejected.csv")
    ap.add_argument("--final", type=Path, default=SYNTH / "synth_final.csv",
                    help="отфильтрованный и сбалансированный набор")
    ap.add_argument("--report", type=Path, default=SYNTH / "synth_report.json")
    ap.add_argument("--url", default="http://127.0.0.1:8090/v1/chat/completions")
    ap.add_argument("--model", default="teacher")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0, help="обработать не больше N новых строк")
    ap.add_argument("--fresh", action="store_true",
                    help="начать заново (иначе продолжает с места, пропуская готовые id)")
    ap.add_argument("--resume", action="store_true", help="(по умолчанию и так продолжает)")
    ap.add_argument("--retry-rejected", action="store_true",
                    help="заново пробовать строки из файла отбраковки")
    ap.add_argument("--verify", action="store_true",
                    help="самопроверка: учитель сначала решает задачу; расхождение с "
                         "correct_answer — строка отбрасывается")
    ap.add_argument("--verify-tol", type=float, default=0.005,
                    help="допуск совпадения числового ответа (доля)")
    ap.add_argument("--verify-max-tokens", type=int, default=700)
    ap.add_argument("--thinking", action="store_true",
                    help="разрешить размышления учителя (по умолчанию enable_thinking=false)")
    ap.add_argument("--reasoning-effort", default="",
                    help="передать reasoning_effort (low/medium/high), если сервер понимает")
    ap.add_argument("--attempts", type=int, default=3, help="перегенераций при отказе фильтра")
    ap.add_argument("--retries", type=int, default=3, help="повторов HTTP-запроса")
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--max-tokens", type=int, default=600)
    ap.add_argument("--fewshot", type=int, default=3)
    ap.add_argument("--len-lo", type=float, default=5, help="нижний перцентиль длины эталонов")
    ap.add_argument("--len-hi", type=float, default=95, help="верхний перцентиль длины эталонов")
    ap.add_argument("--near-dup", type=float, default=NEAR_DUP_SET,
                    help="порог похожести подсказок двух строк для дедупликации")
    ap.add_argument("--per-topic-cap", type=int, default=0,
                    help="не больше N строк на тему и язык в итоговом наборе (0 — без предела)")
    ap.add_argument("--no-balance", action="store_true", help="не выравнивать ru/kk по темам")
    ap.add_argument("--finalize-only", action="store_true",
                    help="без генерации: только фильтры набора, synth_final.csv и отчёт")
    ap.add_argument("--prompt", choices=PROMPT_VERSIONS, default="v1",
                    help="v1 — промпт первого круга (по умолчанию); v2 — prompts/teacher_v2_*.txt "
                         "и примеры только из эталонов без дефектов audit_synth")
    ap.add_argument("--audit-filter", action="store_true",
                    help="отсекать ответы с серьёзными дефектами audit_synth (как отказ фильтра: "
                         "перегенерация до --attempts) и чистить ими итоговый набор")
    ap.add_argument("--kk-max-len", default="",
                    help="с --audit-filter: отсекать kk-разборы длиннее предела в символах "
                         "(диагноз + шаги + вопрос); p75 — 75-й перцентиль эталонов kk, "
                         "число — явный предел; по умолчанию без предела")
    ap.add_argument("--dry-run", action="store_true",
                    help="без модели и без записи файлов: напечатать собранный промпт "
                         "(--limit строк, по умолчанию по одной на язык)")
    return ap


def dry_run(args, tasks: list[dict], pool: FewShotPool) -> int:
    """Печатает сообщения, которые ушли бы учителю. Файлы не трогает, сеть не нужна."""
    if args.limit:
        rows = interleave(tasks)[: args.limit]
    else:
        rows = [next(r for r in tasks if r.get("language") == lang)
                for lang in ("ru", "kk") if any(r.get("language") == lang for r in tasks)]
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for row in rows:
        msgs = build_messages(row, pool.pick(row, args.fewshot), args.prompt)
        print(f"===== id {row['id']} {row['language']} {row['subject']} «{row.get('topic', '')}» "
              f"prompt {args.prompt}, сообщений {len(msgs)} =====")
        for m in msgs:
            print(f"--- {m['role']}\n{m['content']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tasks = read_csv(args.tasks)
    if args.finalize_only:
        run_finalize(args, len(tasks))
        return 0

    train_rows = read_csv(args.train)
    pool = FewShotPool(train_rows, v2_example_filter(train_rows) if args.prompt == "v2" else None)
    if args.dry_run:
        return dry_run(args, tasks, pool)
    bounds = length_bounds(train_rows, args.len_lo, args.len_hi)
    audit = make_audit_filter(args, train_rows)
    if audit is not None:
        print(f"фильтр audit_synth: {', '.join(audit.detectors) or 'нет детекторов'}"
              + (f"; kk не длиннее {audit.kk_max} символов" if audit.kk_max else ""), flush=True)
    append = not args.fresh
    skip: set[str] = set()
    if append:
        skip |= {r["id"] for r in repair(args.out, COLUMNS, "ref_check")}
        rej_rows = repair(args.rejected, REJECT_COLUMNS, "reason")
        if args.retry_rejected:
            keep = [r for r in rej_rows if r["id"] in skip]  # в отбраковке остаются только принятые позже
            write_csv(args.rejected, keep, REJECT_COLUMNS)
        else:
            skip |= {r["id"] for r in rej_rows}
    todo = interleave([r for r in tasks if r["id"] not in skip])
    if args.limit:
        todo = todo[: args.limit]
    print(f"задач: {len(tasks)}, уже готово: {len(skip)}, в работу: {len(todo)}", flush=True)

    teacher = Teacher(args.url, args.model, args.timeout, args.retries,
                      args.temperature, args.max_tokens, args.thinking, args.reasoning_effort)
    fo, wo = open_writer(args.out, COLUMNS, append)
    fr, wr = open_writer(args.rejected, REJECT_COLUMNS, append)
    lock = threading.Lock()
    stats = {"ok": 0, "rejected": 0, "http": 0}
    reasons: Counter = Counter()
    t0 = time.time()
    try:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = [ex.submit(process, r, teacher, pool, args.attempts, args.fewshot,
                              args.verify, args.verify_tol, args.verify_max_tokens, bounds,
                              args.prompt, audit)
                    for r in todo]
            for i, fut in enumerate(as_completed(futs), 1):
                ok, rec = fut.result()
                with lock:
                    if ok is None:
                        stats["http"] += 1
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
                        reasons[kind(rec["reason"])] += 1
                if i % 25 == 0 or i == len(futs):
                    print(f"{i}/{len(futs)} принято {stats['ok']}, отброшено "
                          f"{stats['rejected']}, {time.time() - t0:.0f} с", flush=True)
    finally:
        fo.close()
        fr.close()
    print(f"итог: принято {stats['ok']}, отброшено {stats['rejected']} {dict(reasons) or ''}")
    print(f"выход: {args.out}\nотбраковка: {args.rejected}")
    run_finalize(args, len(tasks))
    if stats["http"]:
        print(f"без ответа сервера: {stats['http']} (не записаны, перезапустите — продолжит с места)")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
