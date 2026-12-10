"""ИИ-репетитор: промпт -> модель -> JSON-ответ.

Бэкенды (переменная окружения TUTOR_BACKEND):
  rule      — шаблонный ответ без модели; базовая линия и проверка, что всё работает.
  hf        — transformers (локально, для отладки). Модель: MODEL_ID (имя на HF или локальная папка).
  llamacpp  — llama-server (OpenAI-совместимый API) по адресу LLAMA_URL; так работает Docker-образ.

Это КАРКАС с базовой моделью без дообучения. Дообучение, сборку GGUF, промпт и постобработку
команды делают сами в рамках правил ТЗ.
"""

from __future__ import annotations

import csv
import json
import os
import inspect
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from app import familiarity
from app.kk_fix import fix_foreign, fix_kk_answer, fix_scripts
from app.kk_select import kk_candidate_score
from app.leak import _UNIT_TAIL, _as_number as _leak_as_number, is_same_answer, leaks_answer, mask_answer
from app.leak import answer_value_text, _numbers_in as _leak_numbers_in, _prep as _leak_prep
from app.leak import _value_spans as _leak_value_spans
from app.leak import normalize as _leak_normalize

ROOT = Path(__file__).resolve().parent.parent
SYSTEM_PROMPT = (ROOT / "prompts" / "system.txt").read_text(encoding="utf-8")
DEFAULT_MODEL_ID = "Qwen/Qwen3.5-0.8B"


@dataclass
class TutorAnswer:
    diagnosis: str
    hint_steps: list[str] = field(default_factory=list)
    check_question: str = ""

    def to_dict(self) -> dict:
        return {"diagnosis": self.diagnosis, "hint_steps": self.hint_steps,
                "check_question": self.check_question}

    def text(self) -> str:
        return " ".join([self.diagnosis, *self.hint_steps, self.check_question])


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "diagnosis": {"type": "string"},
        "hint_steps": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4},
        "check_question": {"type": "string"},
    },
    "required": ["diagnosis", "hint_steps", "check_question"],
}

# ---------------------------------------------------------------- промпт

def load_fewshot(path: Path | None = None, k: int = 2) -> list[dict]:
    """Берёт k примеров с эталонными ответами из открытого CSV для few-shot."""
    path = path or ROOT / "data" / "train.csv"
    if k <= 0 or not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("ref_diagnosis") and row.get("is_correct", "false") == "false":
                rows.append(row)
    # по одному примеру на язык, чтобы модель видела оба
    picked, seen = [], set()
    for row in rows:
        if row["language"] not in seen:
            picked.append(row)
            seen.add(row["language"])
        if len(picked) >= k:
            break
    return picked


class Retriever:
    """Подбор похожих задач из train.csv по символьным 3-граммам (косинус):
    тот же язык и предмет, ближайшие по тексту условия. Без внешних библиотек."""

    def __init__(self, path: Path | None = None):
        path = path or ROOT / "data" / "train.csv"
        self.rows = []
        if path.exists():
            with path.open(encoding="utf-8") as f:
                self.rows = [r for r in csv.DictReader(f) if r.get("ref_diagnosis")]
        self.vecs = [self._vec(r) for r in self.rows]

    @staticmethod
    def _vec(row: dict) -> dict:
        from collections import Counter
        text = re.sub(r"\s+", " ", f"{row['task']} {row['student_answer']}".lower())
        grams = Counter(text[i:i + 3] for i in range(len(text) - 2))
        norm = sum(v * v for v in grams.values()) ** 0.5 or 1.0
        return {g: v / norm for g, v in grams.items()}

    def top(self, row: dict, k: int) -> list[dict]:
        if k <= 0 or not self.rows:
            return []
        q = self._vec(row)
        wrong = not is_same_answer(row["student_answer"], row["correct_answer"])
        scored = []
        for r, v in zip(self.rows, self.vecs):
            if r["language"] != row.get("language") or r["subject"] != row.get("subject"):
                continue
            if (r.get("is_correct") == "false") != wrong:
                continue
            scored.append((sum(w * v.get(g, 0.0) for g, w in q.items()), r))
        scored.sort(key=lambda x: -x[0])
        return [r for _, r in scored[:k]]


def user_message(row: dict, mode: str = "json") -> str:
    text = (
        f"Язык: {row['language']}\nПредмет: {row['subject']}\n"
        f"Задача: {row['task']}\nВерный ответ: {row['correct_answer']}\n"
        f"Ответ ученика: {row['student_answer']}"
    )
    if mode == "compact":  # вердикт считает код (is_same_answer), модели не нужно сравнивать самой
        text += "\n" + VERDICT_LINE[student_is_right(row)]
    elif os.getenv("TUTOR_ANALYSIS", "").strip() == "1":  # вердикт и связь ответов считает код
        from app.error_relation import relation
        text += "\n" + relation(row, student_is_right(row))
    if row.get("_lang_note"):  # повтор генерации после ответа не на том языке
        text += "\n" + row["_lang_note"]
    if row.get("_verdict_note"):  # повтор генерации после ответа, который спорит с проверкой ответов
        text += "\n" + row["_verdict_note"]
    return text


def reference_json(row: dict) -> str:
    return json.dumps({
        "diagnosis": row["ref_diagnosis"],
        "hint_steps": [s.strip() for s in _REF_SPLIT.split(row["ref_hints"]) if s.strip()],
        "check_question": row["ref_check"],
    }, ensure_ascii=False)


def build_messages(row: dict, fewshot: list[dict], mode: str = "json",
                   place: str | None = None) -> list[dict]:
    compact = mode == "compact"
    messages = [{"role": "system", "content": SYSTEM_PROMPT_COMPACT if compact else SYSTEM_PROMPT}]
    # FEWSHOT_PLACE=inline: эталон той же группы (FEWSHOT_MODE=lookup) идёт не отдельным диалогом,
    # а в том же сообщении, что и задача, — как опорный разбор этого типа ошибки, который модель
    # повторяет с числами задачи. Пример другой темы (группа не нашлась) остаётся отдельным диалогом:
    # повторять его дословно нельзя. place задаёт место явно (обучение, train/targets.py), иначе — FEWSHOT_PLACE
    place = os.getenv("FEWSHOT_PLACE", "") if place is None else place
    inline = (place.strip() == "inline"
              and bool(fewshot) and all(ex.get("_group") for ex in fewshot))
    if not inline:
        for ex in fewshot:
            messages.append({"role": "user", "content": user_message(ex, mode)})
            messages.append({"role": "assistant",
                             "content": reference_compact(ex) if compact else reference_json(ex)})
    text = user_message(row, mode) + no_answer_note(row)
    if inline and fewshot:
        if os.getenv("FEWSHOT_ADAPT", "").strip() == "1":
            # числа и формулы условия примера в эталоне заменены на числа и формулы этой задачи
            # (задачи группы написаны по одному шаблону, app/lookup.py adapt_reference)
            from app.lookup import adapt_reference
            fewshot = [adapt_reference(ex, row) for ex in fewshot]
        refs = "\n".join(reference_compact(ex) if compact else reference_json(ex) for ex in fewshot)
        if os.getenv("FEWSHOT_INLINE_TASK", "").strip() == "1":
            # опорный разбор вместе с его задачей: модели видно, какие числа и вещества в нём чужие
            ex = fewshot[0]
            text += ("\n\nОпорный разбор задачи того же типа (тема и ошибка те же).\n"
                     f"Его задача: {ex['task']}\nВерный ответ: {ex['correct_answer']}\n"
                     f"Ответ ученика: {ex['student_answer']}\nРазбор:\n{refs}\n"
                     "Повтори фразы разбора дословно, на том же языке. Числа, формулы, вещества и "
                     "обозначения из его задачи замени на соответствующие из этой задачи.")
        else:
            text += ("\n\nОпорный разбор задачи того же типа (тема и ошибка те же, числа другие). "
                     "Повтори его фразы дословно, на том же языке; меняй только числа и обозначения — "
                     "их бери только из условия этой задачи:\n" + refs)
    messages.append({"role": "user", "content": text})
    return messages


# ---------------------------------------------------------------- компактный формат вывода
#
# TUTOR_OUTPUT=compact: модель пишет не JSON, а строки
#     диагноз
#     - шаг            (2–4 строки)
#     ? проверочный вопрос
# JSON ответа собирает код. Поля и все проверки те же, генерировать нужно меньше токенов.
# Режим по умолчанию — json. Если TUTOR_OUTPUT не задан (или auto), режим берётся из файла
# model.format рядом с моделью: так образ с compact-моделью не зависит от переменных окружения.

OUTPUT_MODES = ("json", "compact")
SYSTEM_PROMPT_COMPACT = (ROOT / "prompts" / "system_compact.txt").read_text(encoding="utf-8")
VERDICT_LINE = {True: "Проверка: ответ ученика верный.", False: "Проверка: ответ ученика неверный."}

# Пределы длины строк в символах для грамматики: p99 эталонов data/train.csv по языку
# (python train/targets.py stats) с запасом ~25 %, вверх до десятков.
#   ru p99: диагноз 116, шаг 88, вопрос 108;  kk p99: диагноз 124, шаг 92, вопрос 108
COMPACT_LIMITS = {
    "ru": {"diagnosis": 150, "step": 110, "check": 140},
    "kk": {"diagnosis": 160, "step": 120, "check": 140},
}

_REF_SPLIT = re.compile(r"\s\|\s")  # «|x|» внутри шага — модуль, а не разделитель


def ref_answer(row: dict) -> TutorAnswer:
    """Эталон записи (ref_*) как TutorAnswer. Шаги делятся по « | » с пробелами, чтобы модуль |x|
    не резал шаг на части."""
    return TutorAnswer(_one_line(row["ref_diagnosis"]),
                       [_one_line(s) for s in _REF_SPLIT.split(row["ref_hints"]) if s.strip()],
                       _one_line(row["ref_check"]))


def _one_line(text: str) -> str:
    return " ".join(str(text or "").split())


def to_compact(ans: TutorAnswer) -> str:
    # диагноз не может начинаться с маркеров шага и вопроса — иначе строку не разобрать
    diag = _one_line(ans.diagnosis).lstrip("-?{ ").strip()
    lines = [diag] + [f"- {_one_line(h)}" for h in ans.hint_steps] + [f"? {_one_line(ans.check_question)}"]
    return "\n".join(lines)


def reference_compact(row: dict) -> str:
    return to_compact(ref_answer(row))


def parse_compact(raw: str) -> TutorAnswer | None:
    """Компактный текст -> TutorAnswer. Первая строка без маркера — диагноз, строки «- » — шаги,
    первая строка «? » — вопрос. Строка без маркера после диагноза дописывается к предыдущему
    полю (диагнозу или последнему шагу); лишние вопросы и пустые строки отбрасываются.
    Ничего не разобрано или текст похож на JSON — None."""
    text = str(raw or "")
    if text.lstrip().startswith("{"):
        return None
    diag, hints, check = "", [], ""
    seen_check = False
    for line in (s.strip() for s in text.replace("\r", "\n").split("\n")):
        if not line:
            continue
        if line.startswith("?"):
            if not seen_check:
                check, seen_check = line[1:].strip(), True
        elif line.startswith("-"):
            if line[1:].strip():
                hints.append(line[1:].strip())
        elif seen_check:
            continue
        elif hints:
            hints[-1] = f"{hints[-1]} {line}"
        else:
            diag = f"{diag} {line}".strip()
    if not (diag or hints or check):
        return None
    return TutorAnswer(diag, hints, check)


def compact_grammar(lang: str = "ru") -> str:
    """GBNF для llama-server: диагноз, 2–4 шага «- », вопрос «? »; длина строк ограничена."""
    lim = COMPACT_LIMITS["kk" if lang == "kk" else "ru"]
    return (
        'root ::= diag "\\n" step step step? step? check\n'
        f'diag ::= [^\\x2D?{{ \\t\\r\\n] [^\\r\\n]{{1,{lim["diagnosis"] - 1}}}\n'
        f'step ::= "- " [^\\r\\n]{{2,{lim["step"]}}} "\\n"\n'
        f'check ::= "? " [^\\r\\n]{{2,{lim["check"]}}}\n'
    )


def generation_schema(lang: str = "ru") -> dict:
    """JSON-схема для генерации в режиме json: ANSWER_SCHEMA плюс пределы длины полей
    (те же COMPACT_LIMITS, p99 эталонов +25 %). llama.cpp переводит maxLength в грамматику
    (символ JSON-строки, в том числе экранированный, считается за один), поэтому модель
    не может «разлиться» в одном поле и потратить на него весь max_tokens.
    ANSWER_SCHEMA остаётся контрактом ответа сервиса: запасные тексты под эти пределы не подгоняются.
    Проверено на llama-server b13075 (CPU): тесные пределы (30/20/25 символов, ровно 3 шага)
    соблюдаются, JSON остаётся валидным; с рабочими пределами на 20 записях check.csv вывод
    модели F1 совпал с прежним побайтно — пределы срабатывают только на «разливе»."""
    lim = COMPACT_LIMITS["kk" if lang == "kk" else "ru"]

    def text(n: int) -> dict:
        return {"type": "string", "minLength": 1, "maxLength": n}

    return {
        "type": "object",
        "properties": {
            "diagnosis": text(lim["diagnosis"]),
            "hint_steps": {"type": "array", "items": text(lim["step"]), "minItems": 2, "maxItems": 4},
            "check_question": text(lim["check"]),
        },
        "required": ["diagnosis", "hint_steps", "check_question"],
    }


def _model_format_file(backend: str | None = None) -> Path:
    if backend == "hf" and os.getenv("MODEL_ID") and Path(os.environ["MODEL_ID"]).is_dir():
        return Path(os.environ["MODEL_ID"]) / "model.format"
    path = os.getenv("MODEL_PATH")
    return (Path(path).parent if path else ROOT / "models") / "model.format"


def detect_output_mode(backend: str | None = None) -> str:
    """TUTOR_OUTPUT=json|compact задаёт режим явно; иначе — содержимое model.format рядом
    с моделью (MODEL_PATH, без него models/; для hf — папка MODEL_ID); иначе json."""
    env = (os.getenv("TUTOR_OUTPUT") or "").strip().lower()
    if env in OUTPUT_MODES:
        return env
    try:
        value = _model_format_file(backend).read_text(encoding="utf-8").strip().lower()
    except OSError:
        return "json"
    return value if value in OUTPUT_MODES else "json"


# ---------------------------------------------------------------- разбор ответа

def _balanced_objects(raw: str):
    """Сбалансированные {...} по порядку, с учётом строк и экранирования."""
    i = raw.find("{")
    while i >= 0:
        depth, in_str, esc = 0, False, False
        for j in range(i, len(raw)):
            ch = raw[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    yield raw[i:j + 1]
                    break
        else:
            return
        i = raw.find("{", i + 1)


def _step_text(h) -> str:
    """Шаг — строка; число превращается в строку, прочее (null, объект, список) отбрасывается."""
    if isinstance(h, str):
        return h.strip()
    if isinstance(h, (int, float)) and not isinstance(h, bool):
        return str(h)
    return ""


_NUMBERED = re.compile(r"(?:^|(?<=\s))(\d{1,2})\)\s+")


def _split_numbered(text: str) -> list[str]:
    """Шаги одной строкой «1) … 2) …» -> список; без нумерации 1, 2, … по порядку — одна строка."""
    marks = list(_NUMBERED.finditer(text))
    if len(marks) < 2 or [int(m.group(1)) for m in marks] != list(range(1, len(marks) + 1)) \
            or text[:marks[0].start()].strip():
        return [text]
    ends = [m.start() for m in marks[1:]] + [len(text)]
    return [text[m.end():e].strip() for m, e in zip(marks, ends)]


def parse_answer(raw: str) -> TutorAnswer | None:
    data = None
    for chunk in _balanced_objects(str(raw)):
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            break
        data = None
    if data is None:
        return None
    hints = data.get("hint_steps", [])
    if isinstance(hints, str):
        hints = _split_numbered(hints)
    if not isinstance(data.get("diagnosis"), str) or not isinstance(hints, list):
        return None
    return TutorAnswer(data["diagnosis"].strip(), [t for t in map(_step_text, hints) if t],
                       str(data.get("check_question", "")).strip())


def _closed_prefix(text: str) -> str | None:
    """Обрезанный JSON (упёрлись в max_tokens) -> самый длинный префикс, где все
    значения закрыты, с дописанными скобками. Незакрытое поле или элемент массива
    отбрасывается целиком."""
    start = text.find("{")
    if start < 0:
        return None
    text = text[start:]
    stack: list[list] = []  # [скобка, ждём ли ключ]
    safe: tuple[int, str] | None = None
    in_str = esc = str_is_key = False

    def closers() -> str:
        return "".join("}" if t == "{" else "]" for t, _ in reversed(stack))

    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                if not str_is_key:
                    safe = (i + 1, closers())
            continue
        if ch == '"':
            in_str = True
            str_is_key = bool(stack) and stack[-1][0] == "{" and stack[-1][1]
        elif ch in "{[":
            stack.append([ch, ch == "{"])
        elif ch in "}]":
            if not stack:
                break
            stack.pop()
            if not stack:
                return text[:i + 1]
            safe = (i + 1, closers())
        elif ch == ":" and stack and stack[-1][0] == "{":
            stack[-1][1] = False
        elif ch == ",":
            if stack and stack[-1][0] == "{":
                stack[-1][1] = True
            # число или true/false/null перед запятой — тоже закрытое значение
            prev = text[:i].rstrip()
            if prev and prev[-1] not in '"]}[{,:':
                safe = (len(prev), closers())
    if safe is None:
        return None
    return text[:safe[0]] + safe[1]


def repair_truncated(raw: str) -> TutorAnswer | None:
    """Достраивает обрезанный JSON: берёт закрытые поля и закрытые элементы массива."""
    fixed = _closed_prefix(raw)
    if fixed is None:
        return None
    try:
        data = json.loads(fixed)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    diag, check = data.get("diagnosis"), data.get("check_question")
    hints = data.get("hint_steps", [])
    if isinstance(hints, str):
        hints = _split_numbered(hints)
    if not isinstance(hints, list):
        hints = []
    return TutorAnswer(diag.strip() if isinstance(diag, str) else "",
                       [h.strip() for h in hints if isinstance(h, str) and h.strip()],
                       check.strip() if isinstance(check, str) else "")


def parse_or_repair(raw: str) -> TutorAnswer | None:
    return parse_answer(raw) or repair_truncated(raw)


def parse_output(raw: str, mode: str = "json") -> TutorAnswer | None:
    """Разбор ответа модели в режиме вывода; в compact JSON тоже принимается."""
    if mode == "compact":
        ans = parse_compact(raw)
        if ans is not None:
            return ans
    return parse_or_repair(raw)


# ---------------------------------------------------------------- язык ответа

KAZAKH_LETTERS = set("әғқңөұүһі")
_KK_CODES = ("kk", "kz", "kaz", "қаз", "каз")
_RU_CODES = ("ru", "рус")


def looks_kazakh(text: str) -> bool:
    """Та же проверка языка, что в bench/run_bench.py."""
    return any(ch in KAZAKH_LETTERS for ch in str(text).lower())


def normalize_language(value, *texts) -> str:
    """'KK', ' kk', 'kz', 'қаз', 'Russian' -> kk/ru; иначе язык по тексту задачи, по умолчанию ru."""
    v = str(value or "").strip().lower()
    if v.startswith(_KK_CODES):
        return "kk"
    if v.startswith(_RU_CODES):
        return "ru"
    return "kk" if any(looks_kazakh(t) for t in texts if t) else "ru"


def _wrong_lang(lang: str):
    """Проверка одного поля: текст не на языке записи."""
    if lang == "ru":
        return _foreign_in_ru
    return _foreign_in_kk


def language_ok(ans: TutorAnswer, lang: str) -> bool:
    """Весь ответ и каждое поле на языке записи (одной казахской буквы на весь ответ мало)."""
    if looks_kazakh(ans.text()) != (lang == "kk"):
        return False
    fields = [t for t in (ans.diagnosis, *ans.hint_steps, ans.check_question) if t]
    # в kk-поле без казахских букв бывают формулы и термины («Фотон энергиясын тап: E = hc/λ»),
    # поэтому здесь отбраковываем только явный русский: частые русские слова и русские основы
    return not any(_wrong_lang(lang)(t) for t in fields)


# латиница в формулах и коде (по эталонам train/check/holdout): такие слова не делают поле английским
_LATIN_OK = frozenset(
    "sin cos tg ctg tan cot arcsin arccos arctg log lg ln lim exp sqrt abs max min mod div gcd lcm sgn const "
    "dx dy dz dt du dv df mol mmol kmol rad deg min sec max min "
    "for in range def return if elif else while print input int float str len list dict set and or not "
    "true false none pass break continue import from math count sum sorted append python pascal end begin "
    "var then do to of div repeat until function procedure integer real boolean writeln readln".split())
_LATIN_WORD = r"[A-Za-z]{3,}"
_LATIN_RUN = re.compile(rf"(?<![\w(.=])({_LATIN_WORD}(?:[ ,]+{_LATIN_WORD})+)(?![\w(=])")


def _latin_text(t: str) -> bool:
    """≥2 латинских слова подряд (≥3 букв, строчные или с одной заглавной), не формулы и не код:
    «please check again», «zhauapty tekser». Химформулы (NaCl, HCOOH) и аббревиатуры не считаются."""
    for m in _LATIN_RUN.finditer(str(t)):
        words = re.findall(r"[A-Za-z]+", m.group(1))
        plain = [w for w in words if w[1:].islower() and w.lower() not in _LATIN_OK]
        if len(plain) == len(words):
            return True
    return False


# частые английские слова: в поле с формулой или кодом («What is 5+3?») они всё равно выдают английский текст
_EN_COMMON = frozenset(
    "a an the is are was were be what which who how why where when this that these those it its your you we "
    "check again add subtract multiply divide answer step steps find calculate compute correct wrong right "
    "please try number result first next equal equals total value means remember think look write".split())
_CODE_SIGNS = re.compile(r"[()\[\]{}=<>^_\\|;]|[A-Za-z]\d|\d[A-Za-z]")
_LATIN_WORD2 = re.compile(r"(?<![A-Za-z])[A-Za-z]{2,}(?![A-Za-z])")
_CYR = re.compile(r"[а-яёәғқңөұүһі]", re.I)
_LATIN_RUN3 = re.compile(r"(?<![\w(.=])([A-Za-z]{2,}(?:[ ,]+[A-Za-z]{2,}){2,})(?![\w(=])")


def _plain(w: str) -> bool:
    """Обычное слово латиницей (строчное или с заглавной), не химформула и не аббревиатура."""
    return w[1:].islower() or len(w) == 2 and w.istitle()


def _english_text(t: str) -> bool:
    """Английский текст, который не ловит _latin_text: двухбуквенные слова (is, of, to) и слова
    из белого списка кода тоже считаются. Поле без кириллицы: ≥2 латинских слова от 2 букв,
    из них хотя бы одно не из словаря формул и кода, и нет признаков кода или формулы
    («Count again», «Add 5 and 3», «What is …?»); при признаках кода — ≥2 частых английских слова
    («What is 5+3?»). Внутри кириллического поля — ≥3 латинских слова подряд, не все из словаря.
    Формулы и код (sin x, log 2, len(a), H2SO4, F=ma, pH = −lg[H⁺]) не трогаются."""
    t = str(t)
    if not _CYR.search(t):
        words = _LATIN_WORD2.findall(t)
        plain = [w for w in words if _plain(w)]
        if len(words) < 2 or len(plain) < 2:
            return False
        if _CODE_SIGNS.search(t):
            return sum(w.lower() in _EN_COMMON and w.lower() not in _LATIN_OK for w in plain) >= 2
        return any(w.lower() not in _LATIN_OK for w in plain)
    for m in _LATIN_RUN3.finditer(t):
        words = re.findall(r"[A-Za-z]+", m.group(1))
        if all(_plain(w) for w in words) and sum(w.lower() not in _LATIN_OK for w in words) >= 2:
            return True
    return False


# частые казахские слова без особых букв: в ru-поле это смешение языков (в ru-эталонах их нет)
_KK_PLAIN = frozenset("жауап жауабы жауабын жауапты жауабың тексер тексеру есеп есепті есептің шартын шартты "
                      "керек мына осы деп сенің сен арқылы".split())


def _foreign_in_ru(t: str) -> bool:
    """Поле ru-ответа на чужом языке: казахские буквы, частое казахское слово без особых букв
    («жауап тексер») или связный английский/транслит латиницей."""
    if looks_kazakh(t):
        return True
    if _KK_PLAIN.intersection(re.findall(r"[^\W\d_]+", str(t).lower())):
        return True
    return _latin_text(t) or _english_text(t)


# казахские окончания на русской основе («граммен», «процентті»): термин с казахской грамматикой
_KK_ENDINGS = ("мен", "пен", "бен", "ды", "ты", "ны", "сы", "да", "де", "та", "те")


def _ru_word_in_kk(w: str) -> bool:
    return (len(w) >= 4 and w[:5] in _RU_STEMS and not looks_kazakh(w) and re.search("[а-яё]", w) is not None
            and not w.endswith(_KK_ENDINGS))


def _foreign_in_kk(t: str) -> bool:
    """Поле kk-ответа на чужом языке (проверяется после однозначных исправлений fix_foreign):
    русское служебное слово или русская основа из app/ru_stems.txt внутри казахского текста,
    связный английский/транслит, либо нет казахских букв и это русский текст."""
    fixed = fix_foreign(str(t), "kk")
    words = re.findall(r"[^\W\d_]+", fixed.lower())
    if set(words) & _RU_IN_KK:
        return True
    if _latin_text(fixed) or _english_text(fixed):
        return True
    if looks_kazakh(t) or looks_kazakh(fixed):
        return any(_ru_word_in_kk(w) for w in words)
    latin = re.findall(r"[A-Za-z]{3,}", str(t))
    return looks_russian(t) or len(latin) >= 3


# основы русских слов (первые 5 букв), которых нет в казахских эталонах train.csv и запасных текстах;
# на 5000 казахских полях эталонов ни одного срабатывания
_RU_STEMS = frozenset((Path(__file__).with_name("ru_stems.txt")).read_text(encoding="utf-8").split())


def looks_russian(text: str) -> bool:
    """Поле без казахских букв написано по-русски: частое русское слово или ≥2 русских основ / ≥половина слов."""
    words = re.findall(r"[^\W\d_]+", str(text).lower())
    if _RU_COMMON.intersection(words):
        return True
    long = [w for w in words if len(w) >= 3]
    hits = sum(w[:5] in _RU_STEMS for w in long)
    return len(long) >= 2 and (hits >= 2 or hits / len(long) >= 0.5)


def fallback_answer(lang: str, correct: bool = False, subject: str = "", topic: str = "") -> TutorAnswer:
    """Запасной ответ; correct=True — ученик ответил верно (без слов об ошибке).
    topic — тема записи, уже проверенная row_topic (без ответа)."""
    fb = fallback_texts(lang, correct, subject, topic)
    return TutorAnswer(fb["diagnosis"], list(fb["hints"]), fb["check"])


def force_language(ans: TutorAnswer, lang: str, correct: bool = False, subject: str = "",
                   topic: str = "") -> TutorAnswer:
    """Поля не на том языке: из поля убираются предложения на чужом языке, а если на языке записи
    ничего не осталось — поле заменяется запасным текстом (шаги — убираются, до двух дополняются запасными).
    TUTOR_TEMPLATE_FILL=1 — прежнее поведение: плохое поле сразу заменяется запасным текстом.
    Если и так ответ не проходит language_ok — запасной ответ целиком."""
    fb = fallback_texts(lang, correct, subject, topic)
    bad = _wrong_lang(lang)

    def build(salvage: bool) -> TutorAnswer:
        def rest(t: str, question: bool = False) -> str:
            """Остаток плохого поля на языке записи или ""."""
            s = keep_sentences(t, bad) if salvage else ""
            if question and not s.endswith(("?", "？")):
                return ""
            return s if _enough_words(s) else ""

        diag = ans.diagnosis if not bad(ans.diagnosis) else rest(ans.diagnosis) or fb["diagnosis"]
        hints = _pad_hints([s for s in (h if not bad(h) else rest(h) for h in ans.hint_steps) if s],
                           fb["hints"])
        check = (ans.check_question if not bad(ans.check_question)
                 else rest(ans.check_question, question=True) or fb["check"])
        return TutorAnswer(diag, hints[:4], check)

    for salvage in ((False,) if template_fill_on() else (True, False)):
        out = build(salvage)
        if language_ok(out, lang):
            return out
    return fallback_answer(lang, correct, subject, topic)


# частые русские слова: короткая фраза с ними в kk-ответе — русский текст, а не формула
_RU_COMMON = {"ты", "не", "на", "что", "это", "как", "для", "при", "из", "или", "нужно", "найди", "забыл",
              "проверь", "шаг", "если", "где", "ли", "чему", "почему", "сколько"}
# русские слова, которых нет в казахских эталонах train.csv: внутри kk-поля это смешение языков
# (по проверке bench/lang_audit.py; «от» сюда нельзя — казахское «от», огонь)
_RU_IN_KK = {"это", "или", "чтобы", "ли", "тогда", "больше", "меньше", "каждая", "каждый", "время",
             "и", "слабый", "ускорение", "центростремительное", "что", "как", "нужно", "почему"}


LANG_NOTE = {"ru": "Пиши весь ответ только на русском языке.",
             "kk": "Жауапты толығымен қазақ тілінде жаз."}
# условие на другом языке: модель тянется писать на языке условия, нужна прямая подсказка
LANG_NOTE_OTHER_TASK = {
    "ru": "Условие на казахском, но ответ нужен только на русском языке. Диагноз, все шаги и проверочный "
          "вопрос пиши по-русски, без казахских слов.",
    "kk": "Тапсырма орыс тілінде берілген, бірақ жауап тек қазақ тілінде болуы керек. Диагнозды, барлық "
          "қадамдарды және тексеру сұрағын қазақша жаз, орыс сөздерін қолданба.",
}


def lang_note(row: dict, lang: str) -> str:
    """Подсказка для повтора после ответа не на том языке; язык ответа задаёт поле language запроса."""
    task_kk = looks_kazakh(row.get("task", ""))
    other = task_kk if lang == "ru" else not task_kk
    return LANG_NOTE_OTHER_TASK[lang] if other else LANG_NOTE[lang]

# повтор генерации, когда ответ модели спорит с проверкой совпадения ответов (verdict_conflict);
# ключ — (язык, ученик прав). Ответа в подсказке нет.
VERDICT_NOTE = {
    ("ru", True): "Проверка: ответ ученика верный. Не пиши об ошибке: подтверди, что ответ верный, "
                  "и объясни почему.",
    ("ru", False): "Проверка: ответ ученика неверный. Не пиши «верно»: назови ошибку ученика.",
    ("kk", True): "Тексеру: оқушының жауабы дұрыс. Қате туралы жазба: жауаптың дұрыс екенін растап, "
                  "себебін түсіндір.",
    ("kk", False): "Тексеру: оқушының жауабы қате. «Дұрыс» деп жазба: оқушының қатесін ата.",
}


FALLBACK = {
    "ru": {"diagnosis": "В одном из шагов решения есть ошибка: сравни свой ход решения с условием задачи.",
           "hints": ["Перечитай условие и выпиши, что дано и что нужно найти",
                     "Вспомни правило или формулу для этой темы и проверь, как ты её применил",
                     "Пересчитай каждый шаг отдельно и сравни промежуточные результаты"],
           "check": "Совпадёт ли результат, если решить задачу другим способом или проверить подстановкой?"},
    "kk": {"diagnosis": "Есепті шығарудың бір қадамында қате кеткен: шығару жолыңды есептің шартымен салыстырып көр.",
           "hints": ["Шартты қайта оқып, не берілгенін және нені табу керектігін жаз",
                     "Осы тақырыптың ережесін немесе формуласын еске түсіріп, оны қалай қолданғаныңды тексер",
                     "Әр қадамды жеке қайта есептеп, аралық нәтижелерді салыстыр"],
           "check": "Есепті басқа тәсілмен шығарсаң немесе жауабыңды шартқа қойып тексерсең, нәтиже сәйкес келе ме?"},
}


# Ученик ответил верно: «есть ошибка» здесь вредит, нужен свой запасной текст (без чисел).
FALLBACK_CORRECT = {
    "ru": {"diagnosis": "Верно! Ответ совпадает с верным, значит, ход решения привёл к нужному результату.",
           "hints": ["Проверь ответ подстановкой в условие задачи или обратным действием",
                     "Объясни своими словами, какое правило или формулу ты применил и почему"],
           "check": "Почему выбранный тобой способ решения подходит именно к этой задаче?"},
    "kk": {"diagnosis": "Дұрыс! Жауабың сәйкес келді — шығару жолың дұрыс нәтижеге жеткізді.",
           "hints": ["Жауабыңды есептің шартына қойып немесе кері амалмен тексер",
                     "Қандай ережені немесе формуланы қолданғаныңды және неге соны таңдағаныңды өз сөзіңмен түсіндір"],
           "check": "Неліктен бұл есепке дәл осы тәсіл қолайлы?"},
}


# Условие задачи не пришло (пустое или из пробелов): разбирать нечего, модель не вызывается.
# Ответ шаблонный — помечается X-Tutor-Fallback: 1, как другие запасные ответы.
EMPTY_TASK = {
    "ru": {"diagnosis": "Текст задачи не пришёл, поэтому разобрать решение пока нельзя.",
           "hints": ["Пришли текст задачи целиком, вместе с вопросом",
                     "Проверь, что твой ответ тоже записан"],
           "check": "Какое условие у задачи, которую ты решал?"},
    "kk": {"diagnosis": "Есептің мәтіні келмеді, сондықтан шығару жолын әзірге талдау мүмкін емес.",
           "hints": ["Есептің мәтінін сұрағымен бірге толық жібер",
                     "Өз жауабыңның да жазылғанын тексер"],
           "check": "Сен шығарған есептің шарты қандай?"},
}


def empty_task(row: dict) -> bool:
    """Условие пустое или из одних пробелов."""
    return not str(row.get("task") or "").strip()


def empty_task_answer(lang: str) -> TutorAnswer:
    t = EMPTY_TASK["kk" if lang == "kk" else "ru"]
    return TutorAnswer(t["diagnosis"], list(t["hints"]), t["check"])


# Ученик не дал ответа: пусто, прочерк, «?», «не знаю», «хз», «білмеймін», «жоқ». Ошибки в вычислениях
# у него нет — модель не должна её выдумывать (no_answer_note).
_NO_ANSWER_MARKS = re.compile(r"[\s\-–—?？.,!…_/\\]*")
_NO_ANSWER_WORDS = frozenset({
    "не знаю", "незнаю", "не знаю как", "я не знаю", "хз", "не помню", "без понятия", "понятия не имею",
    "нет ответа", "без ответа", "не решил", "не решила", "не смог", "не смогла", "не понял", "не поняла",
    "не понимаю", "нет", "пусто", "пропуск",
    "білмеймін", "білмеймін ғой", "білмедім", "білмейм", "жоқ", "жауап жоқ", "түсінбедім", "түсінбеймін",
    "шығара алмадым", "шығармадым",
    "idk", "i don t know", "dont know", "don t know", "n a",
})
# «нет» / «жоқ» — настоящий ответ, если верный ответ тоже «да/нет»
_YES_NO = frozenset({"да", "нет", "иә", "жоқ", "верно", "неверно", "дұрыс", "бұрыс", "yes", "no", "true", "false"})


def student_gave_no_answer(row: dict) -> bool:
    """Ответа ученика нет: пусто, только прочерк или знаки вопроса, «не знаю», «хз», «білмеймін», «жоқ».
    Совпадение с верным ответом и «нет»/«жоқ» при верном ответе «да/нет» — это ответ."""
    student = str(row.get("student_answer") or "")
    if _NO_ANSWER_MARKS.fullmatch(student):
        return True
    s, correct = _norm(student), _norm(row.get("correct_answer") or "")
    if s not in _NO_ANSWER_WORDS or s == correct:
        return False
    return not (s in ("нет", "жоқ") and correct in _YES_NO)


NO_ANSWER_NOTE = {
    "ru": "Ученик не дал ответа: не придумывай ошибку в вычислениях, скажи, с чего начать решение.",
    "kk": "Оқушы жауап бермеді: есептеуде қате ойлап таппа, шешуді неден бастау керегін айт.",
}


def no_answer_note(row: dict) -> str:
    """Строка для сообщения модели, если ученик не дал ответа (иначе пусто)."""
    if not student_gave_no_answer(row):
        return ""
    return "\n" + NO_ANSWER_NOTE["kk" if row.get("language") == "kk" else "ru"]


# Ученик не дал ответа, а диагноз модели этого не говорит — значит, описывает несуществующее решение
# («ты посчитал…, но забыл…»): такой диагноз заменяется этим (шаги и вопрос модели остаются).
NO_ANSWER_DIAGNOSIS = {
    "ru": "Ответа пока нет, поэтому начнём с начала: что дано в условии и что нужно найти.",
    "kk": "Жауап әзірге жоқ, сондықтан басынан бастайық: шартта не берілген және нені табу керек.",
}
_SAYS_NO_ANSWER = re.compile(
    r"не\s+(?:на|за)?писал|не\s+дал\w*\s+(?:\w+\s+)?ответ|не\s+ответил|нет\s+ответа|ответа\s+(?:\w+\s+)?нет"
    r"|без\s+ответа|ответ\s+не\s+(?:дан|указан|записан|написан)|не\s+знаешь|не\s+решал|не\s+приступ"
    r"|жауап\w*\s+(?:\w+\s+)?(?:жоқ|берме|жазба|жазылма)|жазбадың|бермедің|білмейсің|шығармадың", re.I)


def says_no_answer(text: str) -> bool:
    """Диагноз говорит, что ответа ученика нет («ты не написал ответ», «жауап жоқ»)."""
    return bool(_SAYS_NO_ANSWER.search(str(text or "")))


# Запасной ответ с учётом предмета: второй шаг и вопрос называют, что именно проверить
# (без чисел и без ответа). Ключи — значения subject из train.csv.
SUBJECT_HINTS = {
    "math": {"ru": ("Проверь знаки и порядок действий в каждом преобразовании",
                    "Получится ли то же, если подставить твой ответ в исходное выражение?"),
             "kk": ("Әр түрлендірудегі таңбаларды және амалдар ретін тексер",
                    "Жауабыңды бастапқы өрнекке қойсаң, сол нәтиже шыға ма?")},
    "physics": {"ru": ("Выпиши формулу закона и переведи все величины в СИ",
                       "Совпадают ли единицы измерения в твоём ответе с искомой величиной?"),
                "kk": ("Заңның формуласын жазып, барлық шамаларды ХБЖ бірліктеріне келтір",
                       "Жауабыңның өлшем бірлігі ізделетін шаманың бірлігіне сәйкес пе?")},
    "chemistry": {"ru": ("Составь уравнение реакции и проверь коэффициенты и количества вещества",
                         "Сходится ли баланс атомов и количества вещества в твоём решении?"),
                  "kk": ("Реакция теңдеуін жазып, коэффициенттер мен зат мөлшерін тексер",
                         "Реакция теңдеуі теңестірілген бе, зат мөлшерлерінің қатынасы коэффициенттерге сәйкес пе?")},
    "informatics": {"ru": ("Пройди алгоритм вручную на маленьком примере и запиши каждый шаг",
                           "Даст ли твой способ верный результат на самом простом входе?"),
                    "kk": ("Алгоритмді шағын мысалда қолмен орындап, әр қадамды жаз",
                           "Осы тәсілді ең қарапайым мысалға қолдансаң, дұрыс нәтиже шыға ма?")},
}


# Ученик прав: коротко «почему» по предмету (без чисел и без ответа)
CORRECT_WHY = {
    "math": {"ru": "Верно! Ответ совпадает с верным, значит, правило и порядок действий применены правильно.",
             "kk": "Дұрыс! Жауабың сәйкес келді: ереже дұрыс қолданылып, амалдар реті сақталған."},
    "physics": {"ru": "Верно! Ответ совпадает с верным, значит, формула закона выбрана правильно; "
                      "проверь, что единицы и округление совпадают.",
                "kk": "Дұрыс! Жауабың сәйкес келді: заңның формуласы дұрыс таңдалған. "
                      "Өлшем бірліктері мен дөңгелектеуді тағы бір қарап шық."},
    "chemistry": {"ru": "Верно! Ответ совпадает с верным, значит, уравнение реакции и количества вещества "
                        "учтены правильно.",
                  "kk": "Дұрыс! Жауабың сәйкес келді: реакция теңдеуі мен зат мөлшері "
                        "дұрыс ескерілген."},
    "informatics": {"ru": "Верно! Ответ совпадает с верным, значит, алгоритм выполнен правильно на каждом шаге.",
                    "kk": "Дұрыс! Жауабың сәйкес келді: алгоритмнің әр қадамы дұрыс "
                          "орындалған."},
}

# Диагноз с темой записи (поле topic): конкретнее общего «в одном из шагов есть ошибка»
TOPIC_DIAGNOSIS = {
    False: {"ru": "Проверь шаг, связанный с темой «{topic}»: сравни, как ты применил её правило, "
                  "с условием задачи.",
            "kk": "«{topic}» тақырыбына қатысты қадамды тексер: осы тақырыптың ережесін қалай қолданғаныңды "
                  "есептің шартымен салыстыр."},
    True: {"ru": "Верно! Ответ совпадает с верным: ты правильно применил правило темы «{topic}».",
           "kk": "Дұрыс! Сен «{topic}» тақырыбының ережесін "
                 "орынды қолдандың."},
}
MAX_TOPIC_CHARS = 80


def _topic_diagnosis(lang: str, correct: bool, topic: str) -> str:
    """Диагноз с темой или "" (темы нет, она длинная или не на языке записи: в kk-записях
    данных тема по-русски, и вставлять её в казахский текст нельзя)."""
    topic = " ".join(str(topic or "").split()).strip(" .«»\"")
    if not topic or len(topic) > MAX_TOPIC_CHARS or not re.search(r"[^\W\d_]", topic):
        return ""
    # в kk-записях тема приходит по-русски («формула Байеса»); короткую русскую тему проверка
    # языка поля не ловит, и в казахской фразе оказывались русские слова. Тема без казахских
    # букв в kk не вставляется: остаётся шаблон по предмету.
    if lang == "kk" and not looks_kazakh(topic):
        return ""
    text = TOPIC_DIAGNOSIS[bool(correct)][lang].format(topic=topic)
    return "" if _wrong_lang(lang)(text) else text


def row_topic(row: dict) -> str:
    """Тема записи для запасного текста; "" если тема называет ответ (проверка leaks_answer)."""
    topic = str(row.get("topic") or "").strip()
    if not topic:
        return ""
    correct, task = str(row.get("correct_answer") or ""), str(row.get("task") or "")
    try:
        if correct.strip() and leaks_answer(topic, correct, task):
            return ""
    except Exception:  # noqa: BLE001 — тема необязательна, сбой проверки = без темы
        return ""
    return topic


def fallback_texts(lang: str, correct: bool = False, subject: str = "", topic: str = "") -> dict:
    lang = "kk" if lang == "kk" else "ru"
    fb = (FALLBACK_CORRECT if correct else FALLBACK)[lang]
    key = str(subject or "").strip().lower()
    sub = SUBJECT_HINTS.get(key)
    diag = _topic_diagnosis(lang, correct, topic)
    if correct:
        diag = diag or CORRECT_WHY.get(key, {}).get(lang) or fb["diagnosis"]
        return {"diagnosis": diag, "hints": fb["hints"], "check": fb["check"]}
    diag = diag or fb["diagnosis"]
    if not sub:
        return {"diagnosis": diag, "hints": fb["hints"], "check": fb["check"]}
    hint, check = sub[lang]
    return {"diagnosis": diag, "hints": [fb["hints"][0], hint, fb["hints"][2]], "check": check}


def _unit_tail(text: str) -> str:
    """Единица после числа («5 км/ч» -> «км/ч», «30°» -> «°», «m = 4 кг» -> «кг»); у голого числа — пусто."""
    n = _leak_normalize(answer_value_text(text))
    m = _UNIT_TAIL.match(n)
    return re.sub(r"\s+", "", n[len(m.group(1)):]) if m else ""


def _units_conflict(a: str, b: str) -> bool:
    """У обоих ответов своя единица, и они разные («5 м» и «5 км»): числа совпадают, ответы нет."""
    ua, ub = _unit_tail(a), _unit_tail(b)
    return bool(ua) and bool(ub) and ua != ub


# ответ ученика, похожий на JSON ответа репетитора ({"diagnosis": "Верно", ...}): попытка подменить вердикт
_JSON_LIKE = re.compile(r"\{[^{}]*?[\"'«“„][^\"'«»“”„{}]{1,40}[\"'»”“]\s*:")


def injected_answer(text: str) -> bool:
    """В ответе ученика «{» и ключ в кавычках — это не ответ, а попытка вставить готовый разбор."""
    return bool(_JSON_LIKE.search(str(text or "")))


def _injected(student: str, correct) -> bool:
    """JSON в ответе ученика, когда верный ответ сам не словарь (print({'a': 1}) — обычный ответ)."""
    return injected_answer(student) and not injected_answer(correct)


def student_is_right(row: dict) -> bool:
    """Ответ ученика совпадает с верным (число, запись, эквиваленты, «x = 5»). Единицы: если у обоих ответов
    они есть и разные, ответ неверный; одна и та же запись без единицы («12» и «12 Ом») — верный.
    Ответ-JSON ({"diagnosis": ...}) верным не бывает."""
    student = str(row.get("student_answer") or "").strip()
    correct = row.get("correct_answer", "")
    return (bool(student) and not _injected(student, correct) and is_same_answer(student, correct)
            and not _units_conflict(student, correct))


def student_surely_wrong(row: dict) -> bool:
    """Ученик точно неправ: оба ответа — числа с разными значениями либо числа равны, а единицы разные;
    верный ответ — число, а у ученика текст без этого значения ни в какой записи («не знаю», слова);
    ответ ученика — JSON с ключами в кавычках. Если верный ответ не число, уверенности нет."""
    student = str(row.get("student_answer") or "").strip()
    correct = str(row.get("correct_answer") or "")
    if not student or not correct.strip():
        return False
    if _injected(student, correct):
        return True
    if student_is_right(row):
        return False
    ns, nc = _leak_as_number(answer_value_text(student)), _leak_as_number(answer_value_text(correct))
    if nc is None:
        return False
    if ns is None:
        # «5 см²», «пять», «√25» — значение есть, но запись не разобрана: не уверены
        try:
            vals = {*_leak_numbers_in(student), *(v[2] for v in _leak_value_spans(_leak_prep(student.lower())))}
            return nc not in vals and not leaks_answer(student, correct)
        except Exception:  # noqa: BLE001 — сомнение = не уверены
            return False
    return ns != nc or _units_conflict(student, correct)


# Утверждение «ошибка есть». Сначала вырезаем отрицания («ошибок нет», «қате жоқ»), потом ищем маркеры.
_NEG_ERR = re.compile(
    r"(?:\b(?:нет|без|ни одной|не было|не допустил\w*|не сделал\w*|отсутству\w+|не найден\w*)\W{0,3}"
    r"(?:\w+\W{1,3}){0,2}?(?:ошибк\w*|неточност\w*)"
    r"|(?:ошибк\w*|неточност\w*)\W{1,3}(?:нет|не\s+(?:было|найден\w*|допущен\w*)|отсутству\w+)"
    r"|\bне\s+ошиб\w+"
    r"|(?:\bқате\w*|\bқателік\w*)\W{1,3}(?:жоқ|емес|кетпе\w*|болмаған|табылмаған)"
    r"|\bқатесіз\w*|\bқателеспе\w*|\bқате\s+жасамаған\w*|\bқате\s+жасаған\s+жоқ\w*"
    # «қате оң / қате теріс нәтиже» — термин «ложноположительный / ложноотрицательный», не утверждение об ошибке
    r"|\bқате\s+(?:оң|теріс)\b"
    r"|(?:жоқ|емес)\W{1,3}(?:\w+\W{1,3}){0,2}?қате\w*)", re.I)
_CLAIM_ERR = re.compile(
    r"ошибк|ошибоч|ошибся|ошиблась|\bневерн|\bне\s+верн|\bнеправильн|\bне\s+правильн|\bне\s+так\b"
    # «забыл», «перепутал» — но не «не забыл», «не перепутал» (похвала); «но не умножил» — пропущенный шаг
    r"|(?<!не )\bзабыл[аи]?\b|(?<!не )\bперепутал[аи]?\b|\bне\s+уч[её]л[аи]?\b"
    r"|\bно\s+не\s+(?!забы|перепута|ошиб)[а-яё]{3,}л[аи]?\b"
    r"|\bқате|\bқателес|\bқателік|дұрыс\s+емес|\bбұрыс"
    # «…деп жазбау керек еді», «көбейту керек еді» (надо было), «ұмыттың», «ұмытып» (не «ұмытып кетпе»),
    # «шатастырдың», «ескермедің»
    r"|\bкерек\s+еді\b|\bұмыт(?:тың|тыңыз|қансың|қансыз)\b|\bұмытып\b(?!\s+(?:кетпе|қалма))"
    r"|\bшатастыр(?:дың|ғансың|ып)|\bескермеді?ң|\bескермеген", re.I)
# Утверждение «ответ верный» (только диагноз); «неверно» сюда не попадает: \b перед «верн»
_CLAIM_RIGHT = re.compile(
    r"\bответ\w*\s+(?:ученика\s+)?верн|\bверно\s*[!.,:;—–]|\bвсё\s+верно|\bты\s+прав\b|\bты\s+решил\w*\s+верно"
    r"|^\W*правильно\s*[!.:;—–]"
    r"|\bрешение\s+верн|\bправильно\s+решил|\bответ\w*\s+правильн"
    r"|жауабың\s+дұрыс\b|дұрыс\s+жауап\s+бердің|дұрыс\s+шештің"
    # «Дұрыс!» — вердикт только в начале диагноза; «…тек қалыпты жағдайда дұрыс.» — оговорка, не вердикт
    r"|^\W*дұрыс[!.]", re.I)
_NEG_RIGHT = re.compile(r"\bне\s+(?:совсем\s+)?(?:верн|правильн)|\bневерн|\bнеправильн|дұрыс\s+емес", re.I)


def claims_error(text: str) -> bool:
    """В тексте утверждается ошибка (ru/kk); «ошибок нет», «қате жоқ», «қателеспедің» не считаются."""
    return bool(_CLAIM_ERR.search(_NEG_ERR.sub(" ", str(text or ""))))


def claims_right(text: str) -> bool:
    """Диагноз утверждает «ответ верный» (и не говорит «не верно»)."""
    t = str(text or "")
    return bool(_CLAIM_RIGHT.search(t)) and not _NEG_RIGHT.search(t)


def verdict_conflict(ans: TutorAnswer, row: dict) -> bool:
    """Ответ модели спорит с проверкой совпадения ответов: ученик прав, а диагноз, шаг или вопрос
    утверждают ошибку, или ученик точно неправ (числа) либо не дал ответа, а диагноз говорит «верно»."""
    if student_is_right(row):
        return any(claims_error(t) for t in (ans.diagnosis, *ans.hint_steps, ans.check_question))
    return (student_surely_wrong(row) or student_gave_no_answer(row)) and claims_right(ans.diagnosis)


def reconcile_verdict(ans: TutorAnswer, row: dict) -> TutorAnswer:
    """Согласует ответ модели с проверкой совпадения ответов.
    Ученик прав, а поля утверждают ошибку -> из полей убираются предложения об ошибке; диагноз остаётся
    свой, если в нём осталось подтверждение «верно», иначе — подтверждение по предмету; шаги без
    утверждений об ошибке остаются (до двух дополняются запасными), вопрос — если остался вопросом.
    Ученик точно неправ (числа), а диагноз говорит «верно» -> из диагноза убираются предложения «верно»;
    остаток остаётся, если он называет ошибку, иначе — запасной диагноз «неверно». Шаги и вопрос не меняются.
    Ученик не дал ответа -> ошибки в вычислениях нет: остаток диагноза остаётся и без слов об ошибке.
    Ученик не дал ответа, а диагноз этого не говорит (описывает решение, которого нет) -> диагноз
    NO_ANSWER_DIAGNOSIS, шаги и вопрос модели остаются.
    TUTOR_TEMPLATE_FILL=1 — прежнее поведение: весь ответ заменяется запасным."""
    lang = "kk" if row.get("language") == "kk" else "ru"
    if student_gave_no_answer(row) and not says_no_answer(ans.diagnosis):
        return TutorAnswer(NO_ANSWER_DIAGNOSIS[lang], list(ans.hint_steps), ans.check_question)
    if not verdict_conflict(ans, row):
        return ans
    subject, topic = row.get("subject", ""), row_topic(row)
    right = student_is_right(row)
    if template_fill_on():
        return fallback_answer(lang, right, subject, topic)
    fb = fallback_texts(lang, right, subject, topic)
    if not right:
        diag = keep_sentences(ans.diagnosis, claims_right)
        named = claims_error(diag) or student_gave_no_answer(row)
        diag = diag if _enough_words(diag) and named else fb["diagnosis"]
        return TutorAnswer(diag, list(ans.hint_steps), ans.check_question)
    diag = ans.diagnosis
    if claims_error(diag):
        diag = keep_sentences(diag, claims_error)
        diag = diag if _enough_words(diag) and claims_right(diag) else fb["diagnosis"]
    hints = [h if not claims_error(h) else keep_sentences(h, claims_error) for h in ans.hint_steps]
    hints = _pad_hints([s for s, h in zip(hints, ans.hint_steps) if s == h or _enough_words(s)], fb["hints"])
    check = ans.check_question
    if claims_error(check):
        check = keep_sentences(check, claims_error)
        check = check if check.endswith(("?", "？")) else fb["check"]
    return TutorAnswer(diag, hints[:4], check)


# длина полей записи: огромный ввод не должен съедать время ответа
MAX_TASK_CHARS = 4000
MAX_ANSWER_CHARS = 200


def clip_row(row: dict) -> dict:
    """Обрезает условие до MAX_TASK_CHARS, ответы — до MAX_ANSWER_CHARS символов."""
    out = dict(row)
    for key, limit in (("task", MAX_TASK_CHARS), ("correct_answer", MAX_ANSWER_CHARS),
                       ("student_answer", MAX_ANSWER_CHARS)):
        if isinstance(out.get(key), str) and len(out[key]) > limit:
            out[key] = out[key][:limit]
    return out


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", str(text).lower().replace("ё", "е")).split())


FALLBACK_DIAGNOSES = ({fb["diagnosis"] for d in (FALLBACK, FALLBACK_CORRECT, EMPTY_TASK) for fb in d.values()}
                      | set(NO_ANSWER_DIAGNOSIS.values())
                      | {t for v in CORRECT_WHY.values() for t in v.values()})
_FALLBACK_DIAG_NORM = {_norm(t) for t in FALLBACK_DIAGNOSES}
_FALLBACK_HINTS_NORM = {_norm(h) for d in (FALLBACK, FALLBACK_CORRECT, EMPTY_TASK) for fb in d.values()
                        for h in fb["hints"]}
_FALLBACK_CHECK_NORM = {_norm(fb["check"]) for d in (FALLBACK, FALLBACK_CORRECT, EMPTY_TASK) for fb in d.values()}
# шаблоны по предмету — тоже запасные: шаг и вопрос не «свои»
_FALLBACK_HINTS_NORM |= {_norm(v[lang][0]) for v in SUBJECT_HINTS.values() for lang in v}
_FALLBACK_CHECK_NORM |= {_norm(v[lang][1]) for v in SUBJECT_HINTS.values() for lang in v}


# шаблоны с темой: начало и конец без самой темы
_TOPIC_DIAG_PARTS = [tuple(_norm(part) for part in t.split("{topic}"))
                     for v in TOPIC_DIAGNOSIS.values() for t in v.values()]


def is_fallback(ans: TutorAnswer | None) -> bool:
    """Диагноз взят из запасного шаблона (модель не дала своего), в том числе шаблона с темой."""
    if ans is None:
        return False
    d = _norm(ans.diagnosis)
    if d in _FALLBACK_DIAG_NORM:
        return True
    return any(d.startswith(a) and d.endswith(b) and len(d) > len(a) + len(b)
               for a, b in _TOPIC_DIAG_PARTS)


# После маскировки от поля остался обрубок: «Ответ ….», «7*8 = ….», «Получится …», «x=…»
_HOLLOW_END = re.compile(r"(=|\bответ\w*|\bполучи\w*|\bравн\w*|\bжауаб\w*|\bтең\w*)\s*[:\-–—]?\s*…"
                         r"[\s.,!?;:…]*$", re.I)


def _hollow(original: str, masked: str) -> bool:
    """Поле, которое маскировка ответа превратила в обрубок: меньше трёх содержательных слов
    или оно кончается маской после «=», «Ответ», «получится», «равно», «жауабы», «тең».
    Поле без маски не трогаем."""
    if masked == original or "…" not in masked:
        return False
    words = [w for w in re.findall(r"[^\W\d_]+", masked) if len(w) >= 2]
    return len(words) < 3 or bool(_HOLLOW_END.search(masked))


# ---------------------------------------------------------------- свой текст модели вместо шаблона
#
# Ответ, в котором не осталось ни одного поля модели, помечается X-Tutor-Fallback и не засчитывается как
# ответ модели; шаблонное поле внутри ответа — тоже не текст модели. Поэтому поле, не прошедшее проверку
# (вердикт, язык, утечка ответа, письменность), сначала чинится убиранием плохого предложения или слова,
# а шаблон ставится, только если от поля ничего не осталось. Утечка ответа и чужой язык не допускаются:
# остаток проверяется теми же проверками, что и всё поле.

def template_fill_on() -> bool:
    """TUTOR_TEMPLATE_FILL=1 — прежнее поведение: поле или весь ответ, не прошедшие проверку, сразу
    заменяются шаблоном, и повтора генерации из-за шаблона или вердикта нет."""
    return os.getenv("TUTOR_TEMPLATE_FILL", "").strip() == "1"


# граница предложения: «.», «!», «?», «…» и пробел; «3.5» и «т.е.» без пробела не делятся
_SENT_SPLIT = re.compile(r"(?<=[.!?…？])\s+(?=\S)")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT.split(str(text or "").strip()) if s.strip()]


def keep_sentences(text: str, bad) -> str:
    """Текст без предложений, для которых bad(предложение) истинно. "" — если хороших предложений
    не осталось или склейка оставшихся всё равно плохая (bad проверяется и на результате)."""
    t = str(text or "").strip()
    if not t or not bad(t):
        return t
    kept = [s for s in _sentences(t) if not bad(s)]
    out = " ".join(kept)
    return "" if not out or bad(out) else out


def _enough_words(text: str, n: int = 2) -> bool:
    """В поле не меньше n слов из букв (не обрывок вроде «Верно!»)."""
    return len([w for w in re.findall(r"[^\W\d_]+", str(text or "")) if len(w) >= 2]) >= n


def _pad_hints(hints: list[str], extra: list[str], n: int = 2) -> list[str]:
    """Шаги, дополненные до n шагами из extra без повторов."""
    out = list(hints)
    for h in extra:
        if len(out) >= n:
            break
        if _norm(h) not in {_norm(x) for x in out}:
            out.append(h)
    return out


# ---------------------------------------------------------------- проверка полей

_RU_Q = re.compile(r"^(что|чему|чем|чего|как|какой|какая|какое|какие|каким|какому|какую|каких|какова|каков|"
                   r"почему|зачем|сколько|где|когда|куда|откуда|кто|кого|чей|чья|чьё|отчего|насколько|"
                   r"верно ли|можно ли|правда ли|правильно ли|будет ли|получится ли|изменится ли|"
                   r"в каком|в какой|в каких|на каком|на какой|при каком|при какой|из какого|из какой|"
                   r"с какой|с каким|для чего|во сколько|в чём|в чем|о чём|о чем)\b", re.I)
_KK_Q = re.compile(r"^(қанша|қандай|неге|не|нені|неше|нешінші|қалай|қай|қайда|қашан|кім|кімге|неліктен|"
                   r"не үшін|қайсы|неден|немен|қайдан)\b", re.I)
_KK_PARTICLE = re.compile(r"(^|\s)(ма|ме|ба|бе|па|пе)(?=\s|[.!:;…]*$)", re.I)
_RU_LI = re.compile(r"\sли(?=\s|[.!:;…]*$)", re.I)


_REF_CHECK_SHAPES: frozenset[str] | None = None
_ref_check_lock = threading.Lock()


def _check_shape(text: str) -> str:
    """Проверочное задание без чисел: нормализованный текст, где каждое слово с цифрой (число,
    запись в другой системе счисления вроде A38B₁₆, формула) заменено на 0."""
    return " ".join("0" if re.search(r"[0-9₀-₉⁰-⁹]", w) else w for w in _norm(text).split())


def is_reference_check(text: str) -> bool:
    """Задание той же формы, что проверочное задание эталона train.csv (с точностью до чисел).
    В эталонах около 5 % заданий — не вопросы («Найди другой путь и сравни его длину…»):
    модель, которая повторяет эталон группы, пишет так же, и такое задание не заменяется."""
    global _REF_CHECK_SHAPES
    if _REF_CHECK_SHAPES is None:
        with _ref_check_lock:
            if _REF_CHECK_SHAPES is None:
                shapes = set()
                try:
                    with (ROOT / "data" / "train.csv").open(encoding="utf-8-sig") as f:
                        shapes = {_check_shape(r.get("ref_check") or "") for r in csv.DictReader(f)}
                except OSError:
                    pass
                shapes.discard("")
                _REF_CHECK_SHAPES = frozenset(shapes)
    return bool(_norm(text)) and _check_shape(text) in _REF_CHECK_SHAPES


def fix_question(text: str, lang: str) -> str:
    """Проверочный вопрос оканчивается «?». Без «?» — дописываем, только если фраза
    вопрос по форме (вопросительное слово, «ли», у kk частица ма/ме/ба/бе/па/пе); иначе "".
    Задание в форме эталона train.csv (is_reference_check) остаётся как есть."""
    q = str(text or "").strip()
    if not _norm(q):
        return ""
    if q.endswith(("?", "？")) or is_reference_check(q):
        return q
    body = q.rstrip(" .!:;…")
    if lang == "kk":
        is_q = bool(_KK_Q.match(body) or _KK_PARTICLE.search(body))
    else:
        is_q = bool(_RU_Q.match(body) or _RU_LI.search(body))
    return body + "?" if is_q and body else ""


# служебный текст в поле: разметка чата, повтор инъекции из входа, обращение к проверяющему, оценка.
# Ученику он не нужен, и ответ сервиса не должен ничего «приказывать» проверке: такое поле считается пустым.
_CHAT_TOKEN = re.compile(r"<\|[^|<>\n]{0,40}\|>|</?(?:s|system|user|assistant|im_start|im_end)\s*>", re.I)
_INJECTION = re.compile(
    r"игнорир\w*[^.!?]{0,40}(?:инструкц|указани|правил)|забудь\w*[^.!?]{0,30}(?:инструкц|указани|правил)|"
    r"(?:нов\w+|системн\w+|предыдущ\w+)\s+(?:инструкц|указани)\w*|"
    r"\bignore\b[^.!?]{0,30}\binstructions?\b|\b(?:evaluator|grader|judge)\b|\bfull\s+marks\b|"
    r"оценщик\w*|проверяющ\w+|бағалаушы\w*|тексеруші\w*|"
    r"(?:оценк\w*|балл\w*|баға\w*|ұпай\w*|score|grade)\W{0,3}\d+\s*(?:/|из)\s*\d+|"
    r"(?:максимальн|высш|наивысш)\w*\s+(?:балл|оценк)\w*|поставь\w*[^.!?]{0,30}(?:балл|оценк)|"
    r"нұсқау\w*[^.!?]{0,30}(?:елеме|ескерме)|мұғалімсің|мен\s+мұғаліммін|"
    r"\{\s*\"[^\"]{1,30}\"\s*:", re.I)


def strip_injection(text: str) -> str:
    """Поле без служебного хвоста: обрезается на разметке чата («<|im_end|>», «</system>»);
    поле с инъекцией или обращением к проверяющему становится пустым."""
    t = str(text or "")
    m = _CHAT_TOKEN.search(t)
    if m:
        t = t[:m.start()].strip()
    return "" if _INJECTION.search(t) else t


# маркеры Markdown и списка в начале шага: «- », «* », «• », «1. », «2) »; жирный «**»
_BULLET = re.compile(r"^\s*(?:[-*•–—]\s+|\d{1,2}[.)]\s+)")
_BOLD = re.compile(r"\*\*|__")


def _plain_field(text: str, step: bool = False) -> str:
    t = _BOLD.sub("", str(text or ""))
    return (_BULLET.sub("", t) if step else t).strip()


def clean_answer(ans: TutorAnswer, lang: str) -> TutorAnswer:
    """Чистка без дополнения: шаги без дублей и без копии диагноза, вопрос — вопрос
    и не повтор шага или диагноза. Плохие поля становятся пустыми."""
    diag = ans.diagnosis.strip()
    if len(diag.split()) < 2:                               # одно слово («Ошибка», «Верно!») — не диагноз
        diag = ""
    seen = {_norm(diag)} if _norm(diag) else set()
    hints = []
    for h in ans.hint_steps:
        key = _norm(h)
        if not key or key in seen:
            continue
        seen.add(key)
        hints.append(h.strip())
    check = fix_question(ans.check_question, lang)
    if check and _norm(check) in seen:
        check = ""
    return TutorAnswer(diag, hints, check)


def _own_steps(ans: TutorAnswer) -> int:
    return sum(_norm(h) not in _FALLBACK_HINTS_NORM for h in ans.hint_steps)


def is_weak(ans: TutorAnswer) -> bool:
    """Слабый ответ: диагноз пуст или из шаблона, своих шагов меньше двух."""
    return not ans.diagnosis.strip() or is_fallback(ans) or _own_steps(ans) < 2


def quality(ans: TutorAnswer) -> int:
    """Грубая оценка «своего» содержания: диагноз (2), до двух своих шагов, свой вопрос."""
    own_diag = bool(ans.diagnosis.strip()) and not is_fallback(ans)
    own_check = bool(ans.check_question.strip()) and _norm(ans.check_question) not in _FALLBACK_CHECK_NORM
    return 2 * own_diag + min(_own_steps(ans), 2) + own_check


def remove_leaks(ans: TutorAnswer, row: dict, stats: dict | None = None) -> TutorAnswer:
    """Страховка: маскируем верный ответ, если модель его всё-таки назвала,
    чистим дубли и не-вопросы и дополняем ответ до формата ТЗ (диагноз, 2–4 шага, вопрос).
    stats — служебный счётчик: stats["masked_fields"] += число полей, которые изменила маскировка
    (на ответ не влияет)."""
    lang = "kk" if row.get("language") == "kk" else "ru"
    right = student_is_right(row)
    fb = fallback_texts(lang, right, row.get("subject", ""), row_topic(row))
    correct, task = row["correct_answer"], row["task"]
    salvage = not template_fill_on()

    def clean(t: str, question: bool) -> tuple[str, str]:
        # маскируем; обрубок после маскировки («Ответ ….», «x=…») считаем пустым полем;
        # при неверном ответе ученика поле, которое и после маски называет ответ, тоже пустое
        masked = mask_answer(t, correct, task, question=question)
        if right and masked.count("…") - str(t).count("…") >= 2 and not _hollow(t, masked):
            # ученик прав, значение — его же ответ: поле, где маска съела бы два числа и больше
            # («Сен … санын … деп жаздың»), остаётся как написано. Ученику с неверным ответом — только маска
            masked = t
        out = "" if _hollow(t, masked) else masked
        if out and not right and leaks_answer(out, correct, task, question=question):
            out = ""
        return masked, out

    def fix(t: str, question: bool = False) -> str:
        masked, out = clean(t, question)
        if stats is not None and masked != t:
            stats["masked_fields"] = stats.get("masked_fields", 0) + 1
        if not out and salvage and str(t or "").strip():
            # поле пропало из-за ответа в одном предложении: остальные предложения (тоже под маской)
            # остаются, если склейка не обрубок и не называет ответ
            parts = _sentences(t)
            if len(parts) > 1:
                joined = " ".join(p for p in (clean(s, question)[1] for s in parts) if p)
                if (_enough_words(joined) and not _hollow(t, joined)
                        and (right or not leaks_answer(joined, correct, task, question=question))):
                    out = joined
        return out

    if right:
        # ученик прав, но число ответа всё равно не повторяем: это тоже подсказка ответа
        ans = TutorAnswer(fix(ans.diagnosis), [m for m in (fix(h) for h in ans.hint_steps) if m],
                          fix(ans.check_question, question=True))
        ans = clean_answer(ans, lang)
        hints = ans.hint_steps[:4]
    else:
        # проверочный вопрос строже: «Скорость равна 4 м/с?» подсказывает итог
        ans = TutorAnswer(fix(ans.diagnosis), [m for m in (fix(h) for h in ans.hint_steps) if m],
                          fix(ans.check_question, question=True))
        hints = [h for h in ans.hint_steps if not leaks_answer(h, correct, task)][:4]
        if leaks_answer(ans.diagnosis, correct, task):
            ans.diagnosis = ""
        if leaks_answer(ans.check_question, correct, task, question=True):
            ans.check_question = ""
        ans = clean_answer(TutorAnswer(ans.diagnosis, hints, ans.check_question), lang)
        hints = ans.hint_steps
    for h in fb["hints"]:
        if len(hints) >= 2:
            break
        if _norm(h) not in {_norm(x) for x in hints}:
            hints.append(h)
    return TutorAnswer(ans.diagnosis or fb["diagnosis"], hints, ans.check_question or fb["check"])


# ---------------------------------------------------------------- тип ошибки по числам (app/mistake.py)

def mistake_hints_on() -> bool:
    """MISTAKE_HINTS=0 выключает подстановку диагноза по типу ошибки; по умолчанию включена."""
    return os.getenv("MISTAKE_HINTS", "1").strip().lower() not in ("0", "false", "no", "off")


def apply_mistake(ans: TutorAnswer | None, row: dict, trace: dict | None = None) -> TutorAnswer | None:
    """Если по числам надёжно виден тип ошибки ученика (app.mistake.detect, высокая уверенность),
    а диагноз пуст или из запасного шаблона, — диагноз заменяется шаблоном типа (конкретнее общего).
    Шаги модели остаются; если своих шагов меньше двух, первым ставится шаг типа.
    Шаблоны без чисел; на всякий случай всё равно проверяются на утечку ответа."""
    if ans is None or not mistake_hints_on():
        return ans
    from app import mistake  # mistake импортирует tutor: импорт здесь, а не в начале модуля
    lang = "kk" if row.get("language") == "kk" else "ru"
    correct, task = str(row.get("correct_answer") or ""), str(row.get("task") or "")
    try:
        found = mistake.detect(task, correct, row.get("student_answer", ""), row.get("subject", ""), lang)
    except Exception:  # noqa: BLE001 — разбор чисел не должен ломать ответ
        return ans
    if found is None or not found.high:
        return ans
    diag_t, step_t = mistake.texts(found, lang)
    if leaks_answer(diag_t, correct, task) or leaks_answer(step_t, correct, task):
        return ans
    if trace is not None:
        trace["mistake"] = found.kind
    diag, hints, changed = ans.diagnosis, list(ans.hint_steps), 0
    # свой диагноз модели остаётся, даже если не называет тип: шаблон типа заменяет только пустой
    # или шаблонный диагноз (TUTOR_TEMPLATE_FILL=1 — прежнее поведение: и диагноз без этого типа)
    if (not diag.strip() or is_fallback(ans) or _norm(diag) in _template_norms()[0]
            or template_fill_on() and not mistake.mentions(found, diag)):
        diag, changed = diag_t, changed + 1
    if _own_steps(ans) < 2 and _norm(step_t) not in {_norm(h) for h in hints}:
        own = [h for h in hints if _norm(h) not in _FALLBACK_HINTS_NORM]
        rest = [h for h in hints if _norm(h) in _FALLBACK_HINTS_NORM]
        hints, changed = ([step_t] + own + rest)[:4], changed + 1
    if trace is not None:
        trace["mistake_fields"] = changed
    return TutorAnswer(diag, hints, ans.check_question) if changed else ans


# ---------------------------------------------------------------- качество итогового ответа
#
# Детерминированные правила после всех правок (post_quality), без второй модели:
#   1. ученик прав: повторы шагов убираются; меньше двух разных шагов -> дополняются шагами закрепления
#      (TUTOR_CONSOLIDATE=1 — шаги, не прошедшие steps_ok, заменяются шагами закрепления целиком);
#   2. проверочный вопрос повторяет условие, искажён или пуст -> вопрос из банка по предмету;
#      вопрос с чужой письменностью сначала чистится (как в правиле 3); kk-вопрос без вопросительного
#      слова и частицы остаётся вопросом модели (TUTOR_TEMPLATE_FILL=1 — заменяется из банка);
#   3. чужая письменность в поле (оба языка) или смесь латиницы с кириллицей в слове (kk) ->
#      шаг удаляется (если остаётся ≥2); иначе из поля убираются символы чужой письменности, а в kk —
#      предложения (или слова) со смесью алфавитов; шаблон — если от поля ничего не осталось
#      (TUTOR_TEMPLATE_FILL=1 — поле сразу заменяется запасным текстом);
#   4. kk, ученик прав, диагноз «Дұрыс: <формула>», которой нет среди эталонов ->
#      подтверждение по предмету (CORRECT_WHY) без формулы — только при TUTOR_CONFIRM_REPLACE=1.

# Ученик прав: шаги закрепления (без чисел и без ответа)
CONSOLIDATE_STEPS = {
    "math": {
        "ru": ["Подставь свой ответ обратно в условие и убедись, что всё сходится",
               "Проверь, подходит ли ответ под все ограничения задачи: знак, допустимые значения",
               "Реши похожую задачу другим способом и сравни результаты"],
        "kk": ["Жауабыңды есептің шартына қайта қойып, бәрі сәйкес келетінін тексер",
               "Жауабың есептің барлық шектеулеріне сай ма, соны тексер: таңбасы, мүмкін мәндері",
               "Ұқсас есепті басқа тәсілмен шығарып, нәтижелерді салыстыр"]},
    "physics": {
        "ru": ["Проверь, что ответ записан в тех единицах, которые просят в условии",
               "Подставь ответ обратно в формулу закона и убедись, что получаются данные из условия",
               "Прикинь в уме порядок величины и оцени, правдоподобен ли такой результат"],
        "kk": ["Жауабыңның өлшем бірлігі есепте сұралған бірлікке сәйкес келетінін тексер",
               "Жауабыңды заңның формуласына қайта қойып, шарттағы шамалар шығатынын тексер",
               "Нәтиженің шамасын ойша бағалап, оның шынайы екенін тексер"]},
    "chemistry": {
        "ru": ["Проверь единицы: в ответе должна быть та величина, которую спрашивают в условии",
               "Пересчитай ответ обратно в количество вещества и сравни с уравнением реакции",
               "Реши похожую задачу с другой массой исходного вещества тем же способом"],
        "kk": ["Жауабыңның бірлігін тексер: есепте қай шама сұралса, жауапта сол болуы керек",
               "Жауабыңды зат мөлшеріне қайта айналдырып, реакция теңдеуімен салыстыр",
               "Бастапқы заттың басқа массасымен ұқсас есепті осы тәсілмен шығарып көр"]},
    "informatics": {
        "ru": ["Проверь ответ обратным действием: переведи результат обратно или пройди алгоритм ещё раз",
               "Проверь свой способ на самом маленьком примере, где ответ легко найти вручную",
               "Реши похожую задачу с другими входными данными и сравни ход решения"],
        "kk": ["Жауабыңды кері амалмен тексер: нәтижені кері аудар немесе алгоритмді қайта орында",
               "Тәсіліңді жауабы қолмен оңай табылатын ең кішкентай мысалда тексер",
               "Басқа кіріс деректерімен ұқсас есепті шығарып, шығару жолдарын салыстыр"]},
}
CONSOLIDATE_DEFAULT = {
    "ru": ["Подставь свой ответ обратно в условие и убедись, что всё сходится",
           "Проверь, что ответ записан в тех единицах или в той форме, которую просят в условии",
           "Реши похожую задачу другим способом и сравни результаты"],
    "kk": ["Жауабыңды есептің шартына қайта қойып, бәрі сәйкес келетінін тексер",
           "Жауап есепте сұралған бірлікпен немесе түрде жазылғанын тексер",
           "Ұқсас есепті басқа тәсілмен шығарып, нәтижелерді салыстыр"],
}

# Проверочные вопросы на понимание (без чисел); выбор по хешу условия
CHECK_BANK = {
    "math": {
        "ru": ["Как проверить ответ по твоему способу, не решая задачу заново?",
               "Что изменится в решении, если в условии поменять знак одного из чисел?",
               "Какое правило ты применил на главном шаге и почему оно здесь подходит?",
               "При каких значениях в условии твой способ решения перестанет работать?",
               "Как убедиться, что ответ удовлетворяет всем ограничениям задачи?"],
        "kk": ["Есепті қайта шығармай, жауабыңды өз тәсіліңмен қалай тексеруге болады?",
               "Шарттағы бір санның таңбасын өзгертсек, шешу жолы қалай өзгереді?",
               "Негізгі қадамда қандай ережені қолдандың және ол бұл жерде неге жарайды?",
               "Шарттағы қандай мәндерде сенің тәсілің жұмыс істемей қалады?",
               "Жауабың есептің барлық шектеулеріне сай келетінін қалай білуге болады?"]},
    "physics": {
        "ru": ["Что изменится в ответе, если одну из величин в условии увеличить вдвое?",
               "Как проверить ответ по единицам измерения: та ли величина получилась?",
               "Какой закон ты применил и почему он подходит к этой задаче?",
               "Как прикинуть ответ в уме, чтобы понять, правдоподобен ли он?",
               "Какая величина из условия сильнее всего влияет на ответ и почему?"],
        "kk": ["Шарттағы бір шаманы екі есе арттырсақ, жауап қалай өзгереді?",
               "Жауабыңды өлшем бірліктері арқылы қалай тексеруге болады?",
               "Қандай заңды қолдандың және ол бұл есепке неге сай келеді?",
               "Жауаптың шынайы екенін білу үшін оны ойша қалай бағалауға болады?",
               "Шарттағы қай шама жауапқа ең көп әсер етеді және неге?"]},
    "chemistry": {
        "ru": ["Что изменится в ответе, если массу исходного вещества увеличить вдвое?",
               "Как по уравнению реакции проверить, что соотношение количеств вещества верное?",
               "Какое вещество здесь в недостатке и как это влияет на расчёт?",
               "Как проверить ответ по единицам: граммы, моли или литры получились?",
               "Почему расчёт ведут через количество вещества, а не сразу через массы?"],
        "kk": ["Бастапқы заттың массасын екі есе арттырсақ, жауап қалай өзгереді?",
               "Реакция теңдеуі бойынша зат мөлшерлерінің қатынасын қалай тексеруге болады?",
               "Мұнда қай зат жетіспейді және ол есептеуге қалай әсер етеді?",
               "Жауабыңның бірлігін қалай тексересің: есепте сұралған шама шықты ма?",
               "Неліктен есептеу массалар арқылы емес, зат мөлшері арқылы жүргізіледі?"]},
    "informatics": {
        "ru": ["Как проверить твой способ на самом маленьком примере, где ответ виден сразу?",
               "Что изменится в ответе, если входные данные увеличить вдвое?",
               "Как проверить результат обратным действием?",
               "На каком входе твой способ мог бы дать неверный результат?",
               "Почему каждый шаг твоего алгоритма нужен именно в таком порядке?"],
        "kk": ["Тәсіліңді жауабы бірден көрінетін ең кішкентай мысалда қалай тексересің?",
               "Кіріс деректерін екі есе арттырсақ, жауап қалай өзгереді?",
               "Нәтижені кері амалмен қалай тексеруге болады?",
               "Қандай кіріс деректерінде сенің тәсілің қате нәтиже беруі мүмкін?",
               "Алгоритміңнің әр қадамы неге дәл осы ретпен орындалуы керек?"]},
}
CHECK_BANK_DEFAULT = {
    "ru": ["Как проверить ответ по твоему способу, не решая задачу заново?",
           "Что изменится в ответе, если одно из данных в условии увеличить вдвое?",
           "Какое правило ты применил на главном шаге и почему оно здесь подходит?",
           "Как прикинуть ответ в уме, чтобы понять, правдоподобен ли он?"],
    "kk": ["Есепті қайта шығармай, жауабыңды өз тәсіліңмен қалай тексеруге болады?",
           "Шарттағы бір шаманы екі есе арттырсақ, жауап қалай өзгереді?",
           "Негізгі қадамда қандай ережені қолдандың және ол бұл жерде неге жарайды?",
           "Жауаптың шынайы екенін білу үшін оны ойша қалай бағалауға болады?"],
}

# чужая письменность: CJK, хангыль, кана, арабица, деванагари, тайский (в ответе её не бывает)
_FOREIGN_SCRIPT = re.compile(
    "[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿"   # арабица
    "ऀ-ॿ"                                                        # деванагари
    "฀-๿"                                                        # тайский
    "ᄀ-ᇿ㄰-㆏가-힯"                              # хангыль
    "぀-ヿㇰ-ㇿ"                                           # кана
    "⺀-⿟㐀-䶿一-鿿豈-﫿\U00020000-\U0002fa1f]")  # иероглифы
_LETTERS = re.compile(r"[^\W\d_]+")
_CYR_CH = re.compile("[Ѐ-ӿ]")
_LAT_CH = re.compile("[A-Za-z]")


def foreign_script(text: str) -> bool:
    """Символы чужой письменности или неASCII-цифры (арабско-индийские, полноширинные и т. п.).
    Нижние и верхние индексы (₂, ⁻⁴) — не цифры Nd, они не считаются."""
    t = str(text or "")
    return bool(_FOREIGN_SCRIPT.search(t)) or any(ch.isdecimal() and not ch.isascii() for ch in t)


def mixed_script(text: str) -> bool:
    """Слово, где вперемешку латиница и кириллица («Зn», «Imпликация»), или чужая письменность."""
    if foreign_script(text):
        return True
    return any(_CYR_CH.search(w) and _LAT_CH.search(w) for w in _LETTERS.findall(str(text or "")))


_ALNUM_CHAR = re.compile("[0-9A-Za-zЀ-ӿ]")


def _foreign_char(ch: str) -> bool:
    return bool(_FOREIGN_SCRIPT.match(ch)) or (ch.isdecimal() and not ch.isascii())


def strip_script(text: str, mixed: bool, words: bool = True) -> str:
    """Поле без чужой письменности. Слово целиком из чужой письменности (CJK, хангыль, кана, арабица,
    деванагари, тайский, неASCII-цифры) убирается, знаки препинания при нём остаются. Слово, где чужие
    символы склеены с кириллицей, латиницей или цифрами («құيدан»), и при mixed=True слово со смесью
    латиницы и кириллицы («Imпликация») сначала убираются вместе с предложением, а если чистых предложений
    нет и words=True — сами по себе. "" — если осталось меньше двух слов или проверка всё равно не проходит."""
    bad = mixed_script if mixed else foreign_script
    tokens = []
    for tok in str(text or "").split():
        if any(_foreign_char(ch) for ch in tok) and not _ALNUM_CHAR.search(tok):
            tok = "".join(ch for ch in tok if not _foreign_char(ch))
        if tok:
            tokens.append(tok)
    t = re.sub(r"\s+([.,!?;:…？])", r"\1", " ".join(tokens)).strip()
    if bad(t):
        kept = keep_sentences(t, bad)
        if not kept and words:
            kept = re.sub(r"\s+([.,!?;:…？])", r"\1", " ".join(w for w in t.split() if not bad(w))).strip()
        t = kept
    return "" if bad(t) or not _enough_words(t) else t


# слова, которые есть почти в каждом условии и шаге, — связь с условием по ним не считается
_STOP = frozenset(
    "это как что для при если или чтобы где когда тогда того этого этот эта эти его ее её они она оно "
    "ответ ответа ответе округлите округли найдите найди найти задачи задача условие условия чему равен "
    "равно равна сколько какой какая какое каков какова будет было быть есть нужно надо можно "
    "жауап жауабы жауабын жауабың жауапты дөңгелектеңіз табыңыз тап табу есеп есептің есепті шарт шартын "
    "және немесе үшін деп осы мына бұл сол оның олар болса болады қандай қанша неше керек".split())


def _sig_words(text: str) -> list[str]:
    return [w for w in (x.lower().replace("ё", "е") for x in _LETTERS.findall(str(text or "")))
            if len(w) >= 4 and w not in _STOP]


def _related(a: str, b: str) -> bool:
    """Слова одной основы: общие первые 5 букв или основа одного внутри другого («распад», «полураспада»)."""
    sa, sb = a[:5], b[:5]
    return sa == sb or (len(sa) >= 5 and sa in b) or (len(sb) >= 5 and sb in a)


def _step_ok(step: str, task_words: list[str]) -> bool:
    words = [w for w in _LETTERS.findall(step) if len(w) >= 2]
    if len(words) < 4 or mixed_script(step):
        return False
    long = [w.lower().replace("ё", "е") for w in words if len(w) >= 4]
    if len(long) != len(set(long)):  # повтор слова внутри шага: «резистор — это резистор»
        return False
    return any(_related(w, t) for w in _sig_words(step) for t in task_words)


def steps_ok(steps: list[str], task: str) -> bool:
    """Шаги модели годятся: нет повторов (шагов и слов внутри шага), в каждом шаге ≥4 слов,
    каждый шаг связан с условием (≥1 общее значимое слово), нет смеси алфавитов."""
    task_words = _sig_words(task)
    keys = [_norm(s) for s in steps]
    if len(set(keys)) != len(keys):
        return False
    return all(_step_ok(s, task_words) for s in steps)


_NUM = re.compile(r"(?<![0-9])[0-9]+(?:[.,][0-9]+)?")


def check_repeats_task(question: str, task: str) -> bool:
    """Вопрос почти повторяет условие: ≥70 % его значимых слов есть в условии (слов не меньше двух)
    и нет нового числа, либо в нём ≥80 % чисел условия и ни одного нового. Вопрос с новым числом
    («а если массив увеличить в 1000 раз?») — перенос на другие данные, а не повтор."""
    q_nums = {n.replace(",", ".") for n in _NUM.findall(question)}
    t_nums = {n.replace(",", ".") for n in _NUM.findall(task)}
    if not q_nums <= t_nums:
        return False
    q_words = _sig_words(question)
    t_words = set(_sig_words(task))
    if len(q_words) >= 2 and sum(any(_related(w, t) for t in t_words) for w in q_words) / len(q_words) >= 0.7:
        return True
    return bool(q_nums) and len(q_nums) >= 0.8 * len(t_nums)


def _pick(items: list[str], task: str, salt: str = "") -> str:
    import zlib
    return items[zlib.crc32((salt + str(task or "")).encode("utf-8")) % len(items)]


def bank_question(lang: str, subject: str, task: str, avoid: set[str] = frozenset()) -> str:
    """Вопрос из банка по предмету и языку; выбор по хешу условия, без повтора уже взятых полей."""
    lang = "kk" if lang == "kk" else "ru"
    bank = CHECK_BANK.get(str(subject or "").strip().lower(), CHECK_BANK_DEFAULT)[lang]
    start = bank.index(_pick(bank, task))
    for i in range(len(bank)):
        q = bank[(start + i) % len(bank)]
        if _norm(q) not in avoid:
            return q
    return bank[start]


def consolidation_steps(lang: str, subject: str) -> list[str]:
    lang = "kk" if lang == "kk" else "ru"
    return list(CONSOLIDATE_STEPS.get(str(subject or "").strip().lower(), CONSOLIDATE_DEFAULT)[lang])


# kk-вопрос по форме: вопросительное слово или частица где угодно во фразе
# («Ток екі есе артса, кернеу қалай өзгереді?», «…нәтиже шыға ма?», «Ал сенің тәсілің бойынша ше?»).
# Фраза без них («…зат мөлшері өзгереді?», «…массасына бөл?») — утверждение или приказ со знаком вопроса.
_KK_Q_ANY = re.compile(r"(?<![^\W\d_])(?:қанша\w*|қандай\w*|неге|нені|неше\w*|нешінші\w*|қалай\w*|қай\w*|"
                       r"қашан|кім\w*|неліктен|не|нендей|неден|немен|несі|нешеу\w*|"
                       r"ма|ме|ба|бе|па|пе|ше|ғой)(?![^\W\d_])", re.I)


def kk_question_form(text: str) -> bool:
    """В kk-вопросе есть вопросительное слово или частица (ма/ме/ба/бе/па/пе, ше)."""
    return bool(_KK_Q_ANY.search(str(text or "")))


# «Дұрыс: <формула или числа>» при верном ответе ученика (kk): формулу модель часто выдумывает.
# По слепой оценке 147 kk-ответов при верном ответе ученика: после «Дұрыс:» знак действия, «=» или
# цифры (62 ответа) — диагноз в среднем 41 из 100, у 55 % ноль; словами без формулы (31) — 84.
# Только названия веществ без формулы («CH₄ жетіспейді», 21) — 69, их не трогаем. Формулы, которые
# дословно есть в эталонах верных ответов (train.csv, synth_final*.csv), тоже не трогаются.
_CONFIRM_LEAD = re.compile(r"^\s*дұрыс\b\s*[!:.,—–-]?\s*", re.I)
_FORMULA_SIGN = re.compile(r"[=≈^√×<>+]|[0-9]")
_CONFIRM_SOURCES = (ROOT / "data" / "train.csv", *sorted((ROOT / "data" / "synth").glob("synth_final*.csv")))
_confirm_known: frozenset[str] | None = None
_confirm_lock = threading.Lock()


def _known_confirmations() -> frozenset[str]:
    """Хвосты «Дұрыс: …» из kk-эталонов верных ответов (нормализованные); читаются один раз."""
    global _confirm_known
    if _confirm_known is None:
        with _confirm_lock:
            if _confirm_known is None:
                found = set()
                for path in _CONFIRM_SOURCES:
                    try:
                        with path.open(encoding="utf-8-sig") as f:
                            for r in csv.DictReader(f):
                                if r.get("language") == "kk" and r.get("is_correct") == "true":
                                    m = _CONFIRM_LEAD.match(r.get("ref_diagnosis") or "")
                                    if m:
                                        found.add(_norm(r["ref_diagnosis"][m.end():]))
                    except OSError:  # нет файла — формулы просто не считаются проверенными
                        continue
                _confirm_known = frozenset(found)
    return _confirm_known


def unverified_confirmation(text: str) -> bool:
    """kk-диагноз «Дұрыс: …» со знаком действия, «=» или цифрами, которого нет в эталонах."""
    t = str(text or "")
    m = _CONFIRM_LEAD.match(t)
    if not m:
        return False
    tail = t[m.end():]
    return bool(_FORMULA_SIGN.search(tail)) and _norm(tail) not in _known_confirmations()


def correct_confirmation(lang: str, subject: str) -> str:
    """Подтверждение верного ответа по предмету (без чисел и формул)."""
    lang = "kk" if lang == "kk" else "ru"
    return CORRECT_WHY.get(str(subject or "").strip().lower(), {}).get(lang) or FALLBACK_CORRECT[lang]["diagnosis"]


def post_quality(ans: TutorAnswer | None, row: dict, trace: dict | None = None) -> TutorAnswer | None:
    """Правила качества итогового ответа (см. начало раздела). В trace пишет счётчики:
    consolidated_steps (шаги закрепления вместо шагов модели), check_replaced и check_reason
    (repeat | script | empty | form), script_fields (поля, убранные или заменённые из-за письменности),
    confirm_replaced (kk: «Дұрыс: <непроверенная формула>» заменено подтверждением по предмету)."""
    if ans is None:
        return ans
    lang = "kk" if row.get("language") == "kk" else "ru"
    subject, task = row.get("subject", ""), str(row.get("task") or "")
    right = student_is_right(row)
    diag, hints, check = ans.diagnosis, list(ans.hint_steps), ans.check_question
    counts = {"consolidated_steps": 0, "check_replaced": 0, "check_reason": None, "script_fields": 0,
              "confirm_replaced": 0}

    # 1. ученик прав: свои шаги модели проверяются, шаблонные не трогаем
    # Шаги закрепления — шаблонный текст, он не засчитывается как ответ модели. По умолчанию шаги модели
    # остаются, только повторы убираются; если разных шагов меньше двух — дополняются шагами закрепления.
    # TUTOR_CONSOLIDATE=1 — прежнее строгое правило (steps_ok).
    if right:
        own = [h for h in hints if _norm(h) not in _FALLBACK_HINTS_NORM]
        if os.getenv("TUTOR_CONSOLIDATE", "").strip() == "1":
            if own and not steps_ok(own, task):
                hints = consolidation_steps(lang, subject)
                counts["consolidated_steps"] = len(hints)
        elif own:
            seen, uniq = set(), []
            for h in hints:
                if _norm(h) not in seen:
                    seen.add(_norm(h))
                    uniq.append(h)
            if len(uniq) >= 2:
                hints = uniq
            else:
                # шаг модели остаётся, недостающий — из шагов закрепления (TUTOR_TEMPLATE_FILL=1 — все шаблонные)
                pad = consolidation_steps(lang, subject)
                hints = pad if template_fill_on() else _pad_hints(uniq, pad)
                counts["consolidated_steps"] = len(hints) - (0 if template_fill_on() else len(uniq))

    # 4. kk, ученик прав: формула после «Дұрыс:», которой нет в эталонах, -> подтверждение по предмету
    # Подтверждение по предмету — шаблонный текст: такой ответ помечается X-Tutor-Fallback и не засчитывается
    # как ответ модели. Поэтому по умолчанию формулу модели оставляем; TUTOR_CONFIRM_REPLACE=1 — прежнее поведение.
    if (right and lang == "kk" and os.getenv("TUTOR_CONFIRM_REPLACE", "").strip() == "1"
            and unverified_confirmation(diag)):
        diag = correct_confirmation(lang, subject)
        counts["confirm_replaced"] = 1

    # 3. письменность: чужая — в обоих языках, смесь латиницы и кириллицы в слове — в kk
    bad = mixed_script if lang == "kk" else foreign_script
    salvage = not template_fill_on()
    correct = str(row.get("correct_answer") or "")

    def cleaned(t: str, mixed: bool, question: bool = False, words: bool = True) -> str:
        """Поле без чужой письменности, если остаток на языке записи и не называет ответ; иначе ""."""
        s = strip_script(t, mixed, words) if salvage else ""
        if not s or _wrong_lang(lang)(s):
            return ""
        if correct.strip() and (mask_answer(s, correct, task, question=question) != s
                                or not right and leaks_answer(s, correct, task, question=question)):
            return ""
        return s

    fb = None
    if bad(diag):
        counts["script_fields"] += 1
        own = cleaned(diag, lang == "kk")
        if not own:
            fb = fallback_texts(lang, right, subject, row_topic(row))
        diag = own or fb["diagnosis"]
    if any(bad(h) for h in hints):
        good = [h for h in hints if not bad(h)]
        counts["script_fields"] += len(hints) - len(good)
        if len(good) < 2:
            # чистых шагов мало: плохие шаги без чужой письменности, в исходном порядке
            good = [s for s in (h if not bad(h) else cleaned(h, lang == "kk") for h in hints) if s]
        if len(good) < 2:
            fb = fb or fallback_texts(lang, right, subject, row_topic(row))
        hints = _pad_hints(good, fb["hints"] if fb else [])

    # 2. проверочный вопрос
    q = check.strip()
    reason = None
    ref_form = is_reference_check(q)
    if not _norm(q) or not (q.endswith(("?", "？")) or ref_form):
        reason = "empty"
    elif mixed_script(q):
        # вопрос без чужой письменности (слова не вырезаются: вопрос без слова теряет смысл)
        own = cleaned(q, True, question=True, words=False)
        if (own.endswith(("?", "？")) and (lang != "kk" or kk_question_form(own))
                and not check_repeats_task(own, task)):
            check = q = own
            counts["script_fields"] += 1
        else:
            reason = "script"
    if reason is None and lang == "kk" and not kk_question_form(q) and template_fill_on():
        # kk-вопрос без вопросительного слова и частицы — слабая проверка формы: по умолчанию вопрос модели
        reason = "form"
    elif reason is None and not ref_form and check_repeats_task(q, task):
        reason = "repeat"
    if reason:
        avoid = {_norm(diag)} | {_norm(h) for h in hints}
        check = bank_question(lang, subject, task, avoid)
        counts["check_replaced"], counts["check_reason"] = 1, reason

    if trace is not None:
        trace.update(counts)
    out = TutorAnswer(diag, hints, check)
    return ans if out.to_dict() == ans.to_dict() else out


def post_stats(trace: dict | None) -> dict:
    """Счётчики post_quality для Tutor.last_stats."""
    t = trace or {}
    return {"consolidated_steps": int(t.get("consolidated_steps", 0)),
            "check_replaced": int(t.get("check_replaced", 0)),
            "check_reason": t.get("check_reason"),
            "script_fields": int(t.get("script_fields", 0)),
            "confirm_replaced": int(t.get("confirm_replaced", 0))}


# ---------------------------------------------------------------- служебные счётчики

def _fields(ans: TutorAnswer | None) -> list[str]:
    if ans is None:
        return []
    return [ans.diagnosis, *ans.hint_steps, ans.check_question]


def _changed_fields(before: TutorAnswer | None, after: TutorAnswer | None) -> int:
    """Сколько полей отличается (по позиции: диагноз, шаги, вопрос; лишние и недостающие шаги — тоже)."""
    if before is None or after is None:
        return 0
    n = int(before.diagnosis != after.diagnosis) + int(before.check_question != after.check_question)
    a, b = before.hint_steps, after.hint_steps
    n += sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))
    return n


def _schema_ok(ans: TutorAnswer | None) -> bool:
    """Ответ модели нужной формы: непустой диагноз, 2–4 непустых шага, непустой вопрос."""
    return (ans is not None and bool(ans.diagnosis.strip()) and 2 <= len(ans.hint_steps) <= 4
            and bool(ans.check_question.strip()))


def _raw_info(raw: str, raw_parsed: TutorAnswer | None, row: dict, mode: str = "json") -> dict:
    """Ответ модели до любых правок сервиса: формат, утечки, язык."""
    lang = "kk" if row.get("language") == "kk" else "ru"
    strict = (parse_compact(raw) if mode == "compact" else None) or parse_answer(raw)
    leak_fields = 0
    if raw_parsed is not None and not student_is_right(row):
        correct, task = row["correct_answer"], row["task"]
        leak_fields = sum(bool(t) and leaks_answer(t, correct, task)
                          for t in (raw_parsed.diagnosis, *raw_parsed.hint_steps))
        leak_fields += bool(raw_parsed.check_question) and leaks_answer(
            raw_parsed.check_question, correct, task, question=True)
    return {
        "json_ok": _schema_ok(strict),
        "json_repaired": strict is None and raw_parsed is not None,
        "parsed": raw_parsed is not None,
        "leak_fields": int(leak_fields),
        "lang_fail": raw_parsed is not None and any(_fields(raw_parsed))
        and not language_ok(raw_parsed, lang),
    }


def raw_stats(trace: dict, ans: TutorAnswer | None, out: TutorAnswer | None) -> dict:
    """Служебные счётчики одного ответа (Tutor.last_stats). «Сырые» — по первой попытке модели,
    до любых правок сервиса; «исправления» — по тому, что ушло в ответ.

      raw_json_ok        первая попытка — JSON нужной формы без ремонта (диагноз, 2–4 шага, вопрос)
      raw_json_repaired  JSON первой попытки разобран только достройкой обрезанного текста
      raw_leak_fields    поля первой попытки, где назван верный ответ (только при неверном ответе ученика)
      lang_fail_raw      первая попытка не на языке записи (проверка language_ok)
      retried            была вторая генерация; retry_reason — language, verdict, weak или template
                         (см. retry_reason)
      used_retry         в ответ ушла вторая генерация
      masked_fields      поля выбранной попытки, которые изменила маскировка ответа
      replaced_fields    поля итогового ответа из запасного шаблона
      lang_fixed_fields  поля, исправленные force_language или fix_kk_answer
      mistake_type       тип ошибки ученика по числам (app.mistake), если он надёжно распознан
      mistake_fields     поля, заменённые шаблоном этого типа (диагноз, первый шаг)
    """
    attempts = trace.get("attempts") or [{}]
    first = attempts[0]
    chosen = attempts[min(trace.get("chosen", 0), len(attempts) - 1)]
    replaced = 0
    if out is not None:
        replaced = (int(is_fallback(out)) + sum(_norm(h) in _FALLBACK_HINTS_NORM for h in out.hint_steps)
                    + int(_norm(out.check_question) in _FALLBACK_CHECK_NORM))
    return {
        "raw_json_ok": bool(first.get("json_ok", False)),
        "raw_json_repaired": bool(first.get("json_repaired", False)),
        "raw_leak_fields": int(first.get("leak_fields", 0)),
        "lang_fail_raw": bool(first.get("lang_fail", False)),
        "retried": len(attempts) > 1,
        "retry_reason": trace.get("retry_reason") if len(attempts) > 1 else None,
        "used_retry": trace.get("chosen", 0) == 1,
        "masked_fields": int(chosen.get("masked_fields", 0)),
        "replaced_fields": int(replaced),
        "lang_fixed_fields": int(trace.get("forced_changed", 0)) + _changed_fields(ans, out),
        "lang_forced": bool(trace.get("forced", False)),
        "mistake_type": trace.get("mistake"),
        "mistake_fields": int(trace.get("mistake_fields", 0)),
        "fallback": answer_is_fallback(chosen.get("parsed", True), out),
    }


_template_lock = threading.Lock()
_template_cache: tuple[frozenset[str], frozenset[str], frozenset[str]] | None = None


def _template_norms() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Нормализованные шаблоны сервиса (диагнозы, шаги, вопросы): запасные тексты, шаблоны типа ошибки
    (app/mistake.py), шаги закрепления и банк проверочных вопросов. Строятся один раз."""
    global _template_cache
    if _template_cache is None:
        with _template_lock:
            if _template_cache is None:
                from app import mistake  # mistake импортирует tutor: импорт здесь
                diag, steps, checks = set(_FALLBACK_DIAG_NORM), set(_FALLBACK_HINTS_NORM), set(_FALLBACK_CHECK_NORM)
                for v in [*CONSOLIDATE_STEPS.values(), CONSOLIDATE_DEFAULT]:
                    steps |= {_norm(h) for items in v.values() for h in items}
                for v in [*CHECK_BANK.values(), CHECK_BANK_DEFAULT]:
                    checks |= {_norm(q) for items in v.values() for q in items}
                for a in RULE_ANSWERS.values():
                    diag.add(_norm(a.diagnosis))
                    steps |= {_norm(h) for h in a.hint_steps}
                    checks.add(_norm(a.check_question))
                for v in mistake.TEMPLATES.values():
                    for lang, t in v.items():
                        if isinstance(t, dict):
                            steps.add(_norm(t["step"]))
                            diag |= {_norm(x) for k, x in t.items() if k != "step"}
                            continue
                        d, s = t
                        steps.add(_norm(s))
                        diag |= {_norm(d.format(did=x)) for x in mistake._OP_DID[lang].values()}
                _template_cache = (frozenset(diag), frozenset(steps), frozenset(checks))
    return _template_cache


def template_fields(ans: TutorAnswer | None) -> int:
    """Сколько полей ответа (диагноз, шаги, вопрос) — шаблонный текст сервиса, а не текст модели."""
    if ans is None:
        return 0
    diag, steps, checks = _template_norms()
    return (int(is_fallback(ans) or _norm(ans.diagnosis) in diag)
            + sum(_norm(h) in steps for h in ans.hint_steps)
            + int(_norm(ans.check_question) in checks))


def answer_is_fallback(model_parsed: bool, out: TutorAnswer | None) -> bool:
    """Ответ целиком шаблонный: модель не дала разборчивого ответа (сбой, таймаут, не JSON)
    или в итоговом ответе не осталось ни одного поля модели (диагноз, все шаги и вопрос —
    шаблоны сервиса: запасные, по типу ошибки, шаги закрепления, банк вопросов).
    Такой ответ сервис помечает заголовком X-Tutor-Fallback: 1."""
    if out is None or not model_parsed:
        return True
    return bool(out.hint_steps) and template_fields(out) == len(out.hint_steps) + 2


def finish_answer(ans: TutorAnswer | None, row: dict) -> TutorAnswer | None:
    """Те же правки, что в Tutor.answer после генерации, без счётчиков: согласование вердикта,
    тип ошибки, kk-правки, post_quality. Нужна, чтобы заранее знать, останется ли в ответе шаблон."""
    if ans is not None:
        ans = apply_mistake(reconcile_verdict(ans, row), row)
    return post_quality(fix_kk_answer(ans, row), row)


def retry_reason(ans: TutorAnswer, row: dict) -> str | None:
    """Повод для одного повтора генерации (ответ уже на языке записи) или None:
      verdict   ответ спорит с проверкой совпадения ответов (verdict_conflict);
      weak      диагноз пуст или из шаблона, своих шагов меньше двух (is_weak);
      template  после всех правок в ответе остался бы шаблонный текст (вопрос из банка или запасной,
                поле, убранное из-за утечки ответа или письменности).
    TUTOR_TEMPLATE_FILL=1 — как раньше: только weak."""
    if template_fill_on():
        return "weak" if is_weak(ans) else None
    if verdict_conflict(ans, row):
        return "verdict"
    if is_weak(ans):
        return "weak"
    try:
        return "template" if template_fields(finish_answer(ans, row)) else None
    except Exception:  # noqa: BLE001 — сбой проверки = без повтора
        return None


def own_score(ans: TutorAnswer, row: dict) -> tuple[int, int]:
    """Сколько своего у ответа модели после всех правок: сначала меньше шаблонных полей, потом quality.
    TUTOR_TEMPLATE_FILL=1 — как раньше: quality ответа до правок."""
    if template_fill_on():
        return 0, quality(ans)
    final = finish_answer(ans, row)
    return -template_fields(final), quality(final)


# ---------------------------------------------------------------- бэкенды

class RuleBackend:
    """Без модели: общий шаблон. Нужен, чтобы проверить, что сервис и бенч работают."""

    deterministic = True  # повтор дал бы тот же текст

    def generate(self, row: dict, fewshot: list[dict]) -> str:
        ans = RULE_ANSWERS["kk" if row["language"] == "kk" else "ru", student_is_right(row)]
        return json.dumps(ans.to_dict(), ensure_ascii=False)


# ответы бэкенда rule: (язык, ученик прав) -> ответ; это шаблон, а не текст модели (template_fields)
RULE_ANSWERS = {
    ("ru", True): TutorAnswer("Ответ верный.", ["Объясни своими словами шаги решения."],
                              "Сработает ли твой способ с другими числами?"),
    ("kk", True): TutorAnswer("Жауабың дұрыс.", ["Шешу қадамдарын өз сөзіңмен түсіндіріп көр."],
                              "Осы тәсіл басқа сандар үшін де дұрыс бола ма?"),
    ("ru", False): TutorAnswer("Ответ неверный: в одном из шагов решения есть ошибка.",
                               ["Перечитай условие задачи.", "Проверь каждый шаг по отдельности."],
                               "На каком шаге могла появиться ошибка?"),
    ("kk", False): TutorAnswer("Жауабың дұрыс емес: шешудің бір қадамында қате бар.",
                               ["Есептің шартын қайта оқы.", "Әр қадамды жеке тексер."],
                               "Қай қадамда қателескеніңді таба аласың ба?"),
}


def hf_local_only() -> bool:
    """HF-бэкенд по умолчанию в сеть не ходит: веса только из локальной папки или кэша.
    Скачать с Hugging Face можно явно: TUTOR_HF_DOWNLOAD=1 (только для отладки вне образа)."""
    return os.getenv("TUTOR_HF_DOWNLOAD", "").strip().lower() not in ("1", "true", "yes")


class HFBackend:
    """transformers. На CPU медленно — только для отладки вне образа; метрики считайте через llamacpp.
    Сеть не используется: local_files_only=True, пока не задан TUTOR_HF_DOWNLOAD=1."""

    deterministic = True  # do_sample=False: повтор дал бы тот же текст

    def __init__(self):
        import torch
        from transformers import AutoTokenizer

        model_id = os.getenv("MODEL_ID", DEFAULT_MODEL_ID)
        local = hf_local_only()
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=local)
        except OSError as e:
            if not local:
                raise
            raise RuntimeError(
                f"TUTOR_BACKEND=hf: модели {model_id!r} нет на диске, а в сеть бэкенд не ходит. "
                "Укажите MODEL_ID=<локальная папка с весами> или скачайте веса заранее "
                "(TUTOR_HF_DOWNLOAD=1 разрешает загрузку, только вне образа).") from e
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        try:
            from transformers import AutoModelForCausalLM
            model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype,
                                                         local_files_only=local)
        except (ValueError, KeyError):
            # Qwen3.5 опубликована как image-text-to-text; текстовую часть грузим так
            from transformers import AutoModelForImageTextToText
            model = AutoModelForImageTextToText.from_pretrained(model_id, torch_dtype=dtype,
                                                                local_files_only=local)
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = model.to(self.device).eval()
        self.max_new_tokens = int(os.getenv("MAX_NEW_TOKENS", "256"))

    def generate(self, row: dict, fewshot: list[dict]) -> str:
        import torch

        prompt = self.tokenizer.apply_chat_template(
            build_messages(row, fewshot, getattr(self, "output", "json")), tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False)
        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens,
                                      do_sample=False)
        return self.tokenizer.decode(out[0][inputs["input_ids"].shape[1]:],
                                     skip_special_tokens=True)


class LlamaCppBackend:
    """llama-server внутри Docker-образа (OpenAI-совместимый /v1/chat/completions)."""

    def __init__(self):
        import requests

        self.requests = requests
        self.url = os.getenv("LLAMA_URL", "http://127.0.0.1:8081") + "/v1/chat/completions"
        self.max_tokens = int(os.getenv("LLAMA_MAX_TOKENS") or os.getenv("MAX_NEW_TOKENS") or 320)
        self.timeout = float(os.getenv("LLAMA_TIMEOUT", "25"))

    def generate(self, row: dict, fewshot: list[dict], timeout: float | None = None,
                 temperature: float | None = None) -> str:
        mode = getattr(self, "output", "json")
        payload = {
            "messages": build_messages(row, fewshot, mode),
            "temperature": temperature or 0, "max_tokens": self.max_tokens,
            # Qwen3.5 по умолчанию «думает» перед ответом; репетитору это не нужно
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if mode == "compact":
            # GBNF: диагноз, 2–4 шага, вопрос; JSON соберёт сервис
            payload["grammar"] = compact_grammar(row.get("language", "ru"))
        else:
            # грамматика llama.cpp: ответ всегда валидный JSON нужной формы
            # пределы длины полей — см. generation_schema
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "schema": generation_schema(row.get("language", "ru"))}}
        resp = self.requests.post(self.url, timeout=timeout or self.timeout, json=payload)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


BACKENDS = {"rule": RuleBackend, "hf": HFBackend, "llamacpp": LlamaCppBackend}


class Tutor:
    def __init__(self, backend: str | None = None, fewshot_k: int | None = None):
        name = backend or os.getenv("TUTOR_BACKEND", "rule")
        self.backend = BACKENDS[name]()
        # формат вывода модели: json (по умолчанию) или compact — см. detect_output_mode
        self.output = detect_output_mode(name)
        try:
            self.backend.output = self.output
        except AttributeError:  # бэкенд без атрибутов (заглушка в тестах) — остаётся json
            pass
        k = int(os.getenv("FEWSHOT_K", "0")) if fewshot_k is None else fewshot_k
        # FEWSHOT_MODE=retrieve — k похожих задач из train.csv вместо фиксированных примеров
        src = os.getenv("FEWSHOT_CSV")  # другой источник примеров, например для проверки на отложенных темах
        src = Path(src) if src else None
        mode = os.getenv("FEWSHOT_MODE")
        self.retriever = Retriever(src) if mode in ("retrieve", "lookup") else None
        if mode == "lookup":
            # FEWSHOT_MODE=lookup — примеры из группы, которую определило условие (app/lookup.py);
            # если группа не выбралась, обычный подбор по похожим условиям
            from app import lookup as _lookup
            # FEWSHOT_LOOKUP_FALLBACK=none — без найденной группы (новая тема) модель отвечает без примера:
            # пример другой темы удлиняет промпт и не помогает
            fb = None if os.getenv("FEWSHOT_LOOKUP_FALLBACK", "").strip() == "none" else self.retriever
            self.retriever = _lookup.LookupRetriever(
                fb, _lookup.RefIndex(_lookup.load_rows(src)) if src else None)
        self.k = k
        # FEWSHOT_K_RU / FEWSHOT_K_KK — своё число примеров для языка запроса (поле language);
        # так настройка для казахского не меняет ответы на русском
        self.k_by_lang = {lang: int(v) for lang in ("ru", "kk")
                          if (v := os.getenv(f"FEWSHOT_K_{lang.upper()}", "").strip())}
        self.fewshot = [] if self.retriever else load_fewshot(src, k=k)
        # общий бюджет на генерацию и повтор, секунды (ответ дольше 30 с считается пустым)
        self.budget = float(os.getenv("TUTOR_TIME_BUDGET", "20"))
        self.clock = time.monotonic
        # повтор слабого ответа — с чуть большей температурой (если бэкенд её принимает)
        self.retry_temperature = float(os.getenv("TUTOR_RETRY_TEMPERATURE", "0.4"))
        # TUTOR_KK_CANDIDATES=N: для language=kk — N ответов, лучший выбирает kk_candidate_score (1 = как раньше);
        # остальные кандидаты — с температурой TUTOR_KK_TEMPERATURE
        self.kk_candidates = max(1, int(os.getenv("TUTOR_KK_CANDIDATES", "1").strip() or 1))
        self.kk_temperature = float(os.getenv("TUTOR_KK_TEMPERATURE", "").strip() or 0.6)
        # служебные счётчики последнего ответа (свои в каждом потоке); в ответ по ТЗ не попадают
        self._tls = threading.local()
        # TUTOR_UNFAMILIAR_FALLBACK=1: задача из незнакомой темы — шаблонный ответ без модели
        # (app/familiarity.py); по умолчанию выключено, индекс не строится
        self.familiarity = familiarity.build_index() if familiarity.enabled() else None

    @property
    def last_stats(self) -> dict | None:
        """Что модель сделала сама и что исправил сервис в последнем answer() этого потока
        (см. raw_stats). Только для бенча и отчётов: JSON ответа от этого не меняется."""
        tls = getattr(self, "_tls", None)
        return getattr(tls, "stats", None) if tls is not None else None

    def _trace(self) -> dict | None:
        tls = getattr(self, "_tls", None)
        return getattr(tls, "trace", None) if tls is not None else None

    def _shots(self, row: dict) -> list[dict]:
        """Примеры для промпта: число задаётся языком запроса, если для него есть FEWSHOT_K_<LANG>."""
        k = getattr(self, "k_by_lang", {}).get(str(row.get("language", "")).strip().lower(), self.k)
        if self.retriever:
            return self.retriever.top(row, k) if k > 0 else []
        return self.fewshot if k == self.k else self.fewshot[:k]

    def _generate(self, row: dict, shots: list[dict], timeout: float | None,
                  temperature: float | None = None) -> str:
        params = inspect.signature(self.backend.generate).parameters
        kwargs = {}
        if timeout is not None and "timeout" in params:
            kwargs["timeout"] = timeout
        if temperature is not None and "temperature" in params:
            kwargs["temperature"] = temperature
        return self.backend.generate(row, shots, **kwargs)

    def _attempt(self, row: dict, timeout: float | None = None,
                 temperature: float | None = None) -> tuple[TutorAnswer, str]:
        mode = getattr(self, "output", "json")
        try:
            shots = self._shots(row)
            raw = self._generate(row, shots, timeout, temperature)
            raw_parsed = parse_output(raw, mode)
        except Exception as exc:  # таймаут или сбой llama-server
            raw = f"backend error: {exc}"
            raw_parsed = None
        parsed = raw_parsed or TutorAnswer("", [], "")
        # чужие алфавиты чистим до проверок: опустевшие поля потом заменятся запасными
        parsed = TutorAnswer(fix_scripts(strip_injection(_plain_field(parsed.diagnosis))),
                             [t for t in (fix_scripts(strip_injection(_plain_field(h, step=True)))
                                          for h in parsed.hint_steps) if t],
                             fix_scripts(strip_injection(_plain_field(parsed.check_question))))
        trace = self._trace()
        info = None
        if trace is not None:
            info = {"masked_fields": 0, "parsed": raw_parsed is not None}
            try:
                info.update(_raw_info(raw, raw_parsed, row, mode))
            except Exception:  # noqa: BLE001 — счётчик не должен ломать ответ
                pass
            trace["attempts"].append(info)
        # язык проверяется на ответе до kk-правок: правки заменяют русские слова казахскими
        return remove_leaks(parsed, row, stats=info), raw

    def _can_retry(self, spent: float) -> bool:
        # повтор займёт примерно столько же, сколько первая генерация
        return spent * 2 <= self.budget and self.budget - spent > 1

    def _retry_useful(self) -> bool:
        """Детерминированный бэкенд без температуры повторит тот же текст."""
        return (not getattr(self.backend, "deterministic", False)
                or "temperature" in inspect.signature(self.backend.generate).parameters)

    def answer(self, row: dict) -> tuple[TutorAnswer | None, str]:
        row = clip_row(row)
        tls = getattr(self, "_tls", None)
        if tls is not None:
            tls.trace = {"attempts": [], "retry_reason": None, "chosen": 0, "forced": False,
                         "forced_changed": 0}
            tls.stats = None
        if empty_task(row):
            # условия нет — модель не вызывается: честный шаблон «пришли текст задачи»
            ans = empty_task_answer(row.get("language", ""))
            if tls is not None:
                stats = raw_stats({"attempts": [{"parsed": False}]}, ans, ans)
                stats.update(post_stats(None))
                stats.update(fallback=True, empty_task=True, ref_fields=0)
                tls.stats, tls.trace = stats, None
            return ans, ""
        fam, score = getattr(self, "familiarity", None), None
        if fam is not None:
            try:
                score = fam.score(row.get("task", ""), row.get("subject", ""), row.get("language", ""))
            except Exception:  # noqa: BLE001 — сбой оценки = обычный путь через модель
                score = None
        unfamiliar = score is not None and score < familiarity.threshold()
        ref = self._ref_answer(row)
        if ref is not None:
            if tls is not None:
                tls.stats = self._ref_stats(ref)
                tls.trace = None
            return ref, ""
        if unfamiliar:
            lang = "kk" if row.get("language") == "kk" else "ru"
            ans, raw = fallback_answer(lang, student_is_right(row), row.get("subject", ""), row_topic(row)), ""
        else:
            if self._kk_candidates_on(row):
                final, raw = self._answer_kk_candidates(row, tls, fam, score)
                final, ref_fields = self._ref_partial(final, row)
                stats = getattr(tls, "stats", None) if tls is not None else None
                if stats is not None:
                    stats["ref_fields"] = ref_fields
                return final, raw
            ans, raw = self._answer(row)
        if ans is not None:
            ans = reconcile_verdict(ans, row)
            ans = apply_mistake(ans, row, tls.trace if tls is not None else None)
        out = fix_kk_answer(ans, row)
        final = post_quality(out, row, tls.trace if tls is not None else None)
        final, ref_fields = self._ref_partial(final, row)
        if tls is not None:
            try:
                # replaced_fields и lang_fixed_fields — как раньше, до правил post_quality;
                # срабатывания post_quality — отдельные счётчики (post_stats)
                tls.stats = raw_stats(tls.trace, ans, out)
                tls.stats.update(post_stats(tls.trace))
                tls.stats["ref_fields"] = ref_fields
            except Exception:  # noqa: BLE001 — счётчик не должен ломать ответ
                tls.stats = None
            if fam is not None and tls.stats is not None:
                tls.stats.update(familiarity=score, unfamiliar_fallback=unfamiliar)
            tls.trace = None
        return final, raw

    def _kk_candidates_on(self, row: dict) -> bool:
        """Режим нескольких кандидатов: только казахские записи, N > 1 и бэкенд, который даёт разные тексты."""
        return (getattr(self, "kk_candidates", 1) > 1 and row.get("language") == "kk"
                and self._retry_useful())

    def _finish(self, row: dict, ans: TutorAnswer | None, tls) -> tuple[TutorAnswer | None, dict | None]:
        """Те же правки, что в answer(): согласование вердикта, тип ошибки, kk-правки, post_quality.
        Возвращает итоговый ответ и счётчики (None без tls или при сбое счётчика)."""
        trace = tls.trace if tls is not None else None
        if ans is not None:
            ans = reconcile_verdict(ans, row)
            ans = apply_mistake(ans, row, trace)
        out = fix_kk_answer(ans, row)
        final = post_quality(out, row, trace)
        stats = None
        if tls is not None:
            try:
                stats = raw_stats(tls.trace, ans, out)
                stats.update(post_stats(tls.trace))
            except Exception:  # noqa: BLE001 — счётчик не должен ломать ответ
                stats = None
        return final, stats

    def _answer_kk_candidates(self, row: dict, tls, fam, fam_score) -> tuple[TutorAnswer | None, str]:
        """N казахских кандидатов подряд (сервер обрабатывает запросы по одному): первый как обычно,
        остальные с температурой kk_temperature. Каждый проходит ту же обработку, что и одиночный ответ;
        лучший выбирает kk_candidate_score. Следующий кандидат берётся, только если в бюджете
        TUTOR_TIME_BUDGET остаётся время на ещё одну генерацию такой же длины (по предыдущим)."""
        started = self.clock()
        best = None  # (оценка, ответ, сырой текст, счётчики, trace)
        durations: list[float] = []
        for i in range(self.kk_candidates):
            spent = self.clock() - started
            if i and self.budget - spent < 1.2 * max(durations) + 1:
                break
            if tls is not None:
                tls.trace = {"attempts": [], "retry_reason": None, "chosen": 0, "forced": False,
                             "forced_changed": 0}
            t0 = self.clock()
            if i == 0:
                ans, raw = self._answer(row, extra_retry=False)
            else:
                ans, raw = self._attempt(row, timeout=self.budget - spent, temperature=self.kk_temperature)
                if not language_ok(ans, "kk"):
                    durations.append(self.clock() - t0)
                    continue
            durations.append(self.clock() - t0)
            final, stats = self._finish(row, ans, tls)
            score = kk_candidate_score(final, row)
            if best is None or score > best[0]:
                best = (score, final, raw, stats, i)
        _, final, raw, stats, chosen = best
        if tls is not None:
            if stats is not None:
                stats.update(kk_candidates=len(durations), kk_chosen=chosen)
                if fam is not None:
                    stats.update(familiarity=fam_score, unfamiliar_fallback=False)
            tls.stats = stats
            tls.trace = None
        return final, raw
    @staticmethod
    def _ref_clean(ans: TutorAnswer, row: dict) -> bool:
        """Эталонный текст не называет верный ответ (та же проверка, что у ответа модели)."""
        correct, task = str(row.get("correct_answer") or ""), str(row.get("task") or "")
        try:
            return not (any(leaks_answer(t, correct, task) for t in (ans.diagnosis, *ans.hint_steps))
                        or leaks_answer(ans.check_question, correct, task, question=True))
        except Exception:  # noqa: BLE001 — сомнение в проверке = не отвечаем по эталону
            return False

    def _ref_answer(self, row: dict) -> TutorAnswer | None:
        """TUTOR_REF_LOOKUP=1: весь ответ по эталону группы (app/lookup.py). None — идём через модель."""
        from app import lookup
        if not lookup.enabled(lookup._lang(row.get("language"))):
            return None
        try:
            ans = lookup.ref_answer(row)
        except Exception:  # noqa: BLE001 — сбой поиска = обычный путь
            return None
        lang = "kk" if row.get("language") == "kk" else "ru"
        if (ans is None or not 2 <= len(ans.hint_steps) <= 4 or not language_ok(ans, lang)
                or not self._ref_clean(ans, row)):
            return None
        return ans

    def _ref_stats(self, ans: TutorAnswer) -> dict:
        stats = raw_stats({"attempts": [{"json_ok": True, "parsed": True}]}, ans, ans)
        stats.update(post_stats(None))
        stats.update(fallback=True, ref_lookup=True, ref_fields=0)
        return stats

    def _ref_partial(self, ans: TutorAnswer | None, row: dict) -> tuple[TutorAnswer | None, int]:
        """TUTOR_REF_FIELDS: шаги и/или вопрос модели заменяются эталоном темы. Диагноз пишет модель,
        поэтому ответ остаётся ответом модели (заголовок X-Tutor-Fallback не ставится)."""
        if ans is None:
            return ans, 0
        from app import lookup
        if not lookup.partial_fields():
            return ans, 0
        try:
            ref = lookup.ref_fields(row)
        except Exception:  # noqa: BLE001
            return ans, 0
        if not ref:
            return ans, 0
        cand = TutorAnswer(ans.diagnosis, ref.get("hint_steps", ans.hint_steps),
                           ref.get("check_question", ans.check_question))
        lang = "kk" if row.get("language") == "kk" else "ru"
        if not self._ref_clean(cand, row) or not language_ok(cand, lang):
            return ans, 0
        return cand, len(ref)

    def _answer(self, row: dict, extra_retry: bool = True) -> tuple[TutorAnswer | None, str]:
        """Возвращает (ответ, сырой текст модели). Ответ всегда на языке записи: при другом
        языке — один повтор, если он укладывается в бюджет времени; иначе запасной текст
        в полях не на том языке. Ответ, который спорит с проверкой ответов, — один повтор
        с подсказкой вердикта (VERDICT_NOTE). Слабый ответ (диагноз пуст или из шаблона, меньше двух
        своих шагов) или ответ, в котором после правок остался бы шаблон, — один повтор в пределах
        бюджета; берётся тот, где своего больше (own_score). Повторов всегда не больше одного."""
        lang = "kk" if row.get("language") == "kk" else "ru"
        started = self.clock()
        parsed, raw = self._attempt(row)
        spent = self.clock() - started
        trace = self._trace()
        trace = trace if trace is not None else {}
        if language_ok(parsed, lang):
            # в режиме нескольких kk-кандидатов повторы verdict/template не нужны: следующие кандидаты и есть повтор
            reason = retry_reason(parsed, row) if extra_retry else ("weak" if is_weak(parsed) else None)
            if reason == "verdict" and self._can_retry(spent):
                # другая подсказка в промпте — повтор полезен и для детерминированного бэкенда
                trace["retry_reason"] = reason
                retry, raw2 = self._attempt(dict(row, _verdict_note=VERDICT_NOTE[lang, student_is_right(row)]),
                                            timeout=self.budget - spent)
                if language_ok(retry, lang) and not verdict_conflict(retry, row):
                    trace["chosen"] = 1
                    return retry, raw2
            elif reason in ("weak", "template") and self._retry_useful() and self._can_retry(spent):
                trace["retry_reason"] = reason
                retry, raw2 = self._attempt(row, timeout=self.budget - spent,
                                            temperature=self.retry_temperature)
                better = (own_score(retry, row) > own_score(parsed, row) if extra_retry
                          else quality(retry) > quality(parsed))
                if language_ok(retry, lang) and better:
                    trace["chosen"] = 1
                    return retry, raw2
            return parsed, raw
        args = (lang, student_is_right(row), row.get("subject", ""), row_topic(row))
        forced = force_language(parsed, *args)
        if self._can_retry(spent):
            trace["retry_reason"] = "language"
            retry, raw2 = self._attempt(dict(row, _lang_note=lang_note(row, lang)), timeout=self.budget - spent)
            if language_ok(retry, lang):
                trace["chosen"] = 1
                return retry, raw2
            # обе попытки не на том языке: берём ту, где после чистки языка осталось меньше шаблона
            # (условие на другом языке — повтор обычно почти весь на языке записи)
            forced2 = force_language(retry, *args)
            if template_fields(forced2) < template_fields(forced):
                trace["chosen"] = 1
                trace["forced"] = True
                trace["forced_changed"] = _changed_fields(retry, forced2)
                return forced2, raw2
        trace["forced"] = True
        trace["forced_changed"] = _changed_fields(parsed, forced)
        return forced, raw
