"""Ответ по эталону шаблона: диагноз, шаги и вопрос берутся из data/train.csv.

В train.csv тексты разбора шаблонны: для одной группы (тема, язык, верно ли решил ученик,
тип ошибки) они совпадают дословно либо отличаются только местами, взятыми из условия
(числа, формулы, знаки, названия функций). Модуль

  1. по тексту условия (n-граммы с цифрами, сведёнными к «0») находит ближайшие записи train.csv
     того же языка и того же вердикта (верно / неверно) и по ним определяет группу;
  2. из записей группы выводит шаблон каждого поля: какие слова постоянны, а какие копируются
     из условия, и из какого места условия;
  3. подставляет в шаблон значения из нового условия.

Если группа неоднозначна (два типа ошибок почти одинаково похожи), условие непохоже на train.csv
или шаблон группы не удалось восстановить без расхождений на самих записях train.csv, модуль
не отвечает (None) и работает обычный путь через модель. Ошибочный эталон хуже отказа.

Включение: TUTOR_REF_LOOKUP=1 (по умолчанию выключено); языки — TUTOR_REF_LOOKUP_LANGS=ru,kk.
Ответ шаблонный: сервис помечает его заголовком X-Tutor-Fallback: 1.
"""

from __future__ import annotations

import csv
import math
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from app.familiarity import features

ROOT = Path(__file__).resolve().parent.parent
TRAIN_CSV = ROOT / "data" / "train.csv"

# Пороги выбраны перекрёстной проверкой по train.csv (см. scripts/ref_lookup_eval.py).
MIN_SIM = 0.80      # косинус условия с ближайшей записью группы
MIN_GAP = 0.04      # запас над ближайшей записью другой группы
HINT_MIN_SIM = 0.55  # пример для промпта: порог мягче
HINT_MIN_GAP = 0.0
MIN_GROUP = 4       # записей группы, чтобы доверять выведенному шаблону

_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_ATOM = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+|[^\w\s]")
_ALPHA = re.compile(r"[^\W\d_]+")
_SYM = re.compile(r"[^\w\s]")
_TAIL = ".,;:?!"
_SEP = " | "


def enabled(lang: str | None = None) -> bool:
    """Режим выключен, пока TUTOR_REF_LOOKUP не равен 1; языки — TUTOR_REF_LOOKUP_LANGS."""
    if os.getenv("TUTOR_REF_LOOKUP", "0").strip() != "1":
        return False
    if lang is None:
        return True
    langs = {x.strip() for x in os.getenv("TUTOR_REF_LOOKUP_LANGS", "ru,kk").split(",") if x.strip()}
    return lang in langs


def _lang(value) -> str:
    return "kk" if str(value or "").strip().lower().startswith(("kk", "kz", "kaz", "қаз", "каз")) else "ru"


# ---------------------------------------------------------------- места условия, откуда копируем

def _split_tail(token: str) -> tuple[str, str]:
    core = token.rstrip(_TAIL)
    return core, token[len(core):]


def _sources(task: str) -> dict[str, list[str]]:
    """Списки значений условия, на которые ссылаются шаблоны: числа, слова целиком (без хвостовой
    пунктуации), буквенные отрезки, знаки."""
    return {"num": _NUM.findall(task),
            "tok": [_split_tail(t)[0] for t in task.split()],
            "alpha": _ALPHA.findall(task),
            "sym": _SYM.findall(task)}


def _shape(value: str) -> str:
    """Вид значения: цифры -> 0, строчные -> a, прописные -> A, повторы схлопнуты; знаки остаются как есть.
    Защита от сдвига места в условии другой формы: подставленное значение должно выглядеть так же,
    как значения этого слота в train."""
    v = re.sub(r"\d+", "0", value)
    v = re.sub(r"[^\W\d_]", lambda m: "A" if m.group().isupper() else "a", v)
    return re.sub(r"(.)\1+", r"\1", v)


def _candidates(kind: str, value: str, src: dict[str, list[str]]) -> set[int]:
    return {i for i, v in enumerate(src[kind]) if v == value}


# Спецификация слота:  ("lit", текст) | ("src", вид, номер)
# Спецификация слова:  ("lit", текст) | ("tok", номер, хвост) | ("atoms", [спецификации атомов])

def _resolve_atom(values: list[str], srcs: list[dict]) -> tuple | None:
    if len(set(values)) == 1:
        return ("lit", values[0])
    first = values[0]
    kind = "num" if _NUM.fullmatch(first) else "alpha" if _ALPHA.fullmatch(first) else "sym"
    for v in values:
        k = "num" if _NUM.fullmatch(v) else "alpha" if _ALPHA.fullmatch(v) else "sym"
        if k != kind:
            return None
    common = None
    for v, s in zip(values, srcs):
        c = _candidates(kind, v, s)
        common = c if common is None else common & c
        if not common:
            return None
    allowed = frozenset(values if kind == "sym" else (_shape(v) for v in values))
    return ("src", kind, min(common), allowed)


def _resolve_word(values: list[str], srcs: list[dict]) -> tuple | None:
    if len(set(values)) == 1:
        return ("lit", values[0])
    # слово целиком из условия
    parts = [_split_tail(v) for v in values]
    if len({p[1] for p in parts}) == 1 and all(p[0] for p in parts):
        common = None
        for (core, _), s in zip(parts, srcs):
            c = _candidates("tok", core, s)
            common = c if common is None else common & c
            if not common:
                break
        if common:
            return ("tok", min(common), parts[0][1], frozenset(_shape(p[0]) for p in parts))
    # по атомам: числа, буквенные отрезки, знаки
    atoms = [_ATOM.findall(v) for v in values]
    if len({len(a) for a in atoms}) != 1 or "".join(atoms[0]) != values[0]:
        return None
    if any("".join(a) != v for a, v in zip(atoms, values)):
        return None
    specs = []
    for pos in range(len(atoms[0])):
        sp = _resolve_atom([a[pos] for a in atoms], srcs)
        if sp is None:
            return None
        specs.append(sp)
    return ("atoms", specs)


def _fill_atom(spec: tuple, src: dict) -> str | None:
    if spec[0] == "lit":
        return spec[1]
    lst = src[spec[1]]
    if spec[2] >= len(lst):
        return None
    v = lst[spec[2]]
    return v if (v if spec[1] == "sym" else _shape(v)) in spec[3] else None


def _fill_word(spec: tuple, src: dict) -> str | None:
    if spec[0] == "lit":
        return spec[1]
    if spec[0] == "tok":
        lst = src["tok"]
        if spec[1] >= len(lst) or _shape(lst[spec[1]]) not in spec[3]:
            return None
        return lst[spec[1]] + spec[2]
    out = [_fill_atom(a, src) for a in spec[1]]
    return None if None in out else "".join(out)


def _resolve_field(texts: list[str], tasks: list[str]) -> list[tuple] | None:
    words = [t.split(" ") for t in texts]
    if len({len(w) for w in words}) != 1:
        return None
    srcs = [_sources(t) for t in tasks]
    spec = []
    for pos in range(len(words[0])):
        sp = _resolve_word([w[pos] for w in words], srcs)
        if sp is None:
            return None
        spec.append(sp)
    return spec


def _fill_field(spec: list[tuple], task: str) -> str | None:
    src = _sources(task)
    out = [_fill_word(sp, src) for sp in spec]
    return None if None in out else " ".join(out)


# ---------------------------------------------------------------- индекс

@dataclass
class Group:
    key: tuple
    size: int
    fields: dict  # имя поля -> спецификация шаблона либо None, если шаблон не восстановлен


FIELDS = ("ref_diagnosis", "ref_hints", "ref_check")


class RefIndex:
    """Индекс записей train: ближайшие условия и выведенные шаблоны групп.

    level="group" — группа (тема, язык, вердикт, тип ошибки); level="topic" — тип ошибки не
    различается: нужен частичному режиму, где определена только тема."""

    def __init__(self, rows: list[dict], level: str = "group"):
        self.level = level
        self.rows = [r for r in rows if r.get("ref_diagnosis") and r.get("ref_hints") and r.get("ref_check")]
        docs = [features(r["task"]) for r in self.rows]
        df = Counter(f for d in docs for f in d)
        n = len(docs)
        self.idf = {f: math.log((1 + n) / (1 + c)) + 1.0 for f, c in df.items()}
        self.entries: dict[tuple, dict[tuple, tuple]] = defaultdict(dict)  # (язык, верно) -> {вектор: (вектор, группа)}
        self.group_rows: dict[tuple, list[dict]] = defaultdict(list)
        for r, d in zip(self.rows, docs):
            lang, right = _lang(r["language"]), str(r["is_correct"]).strip().lower() == "true"
            et = (r.get("error_type") or "").strip() if level == "group" else ""
            gkey = (lang, right, r["topic"], et)
            self.group_rows[gkey].append(r)
            vec = self._vec(d)
            self.entries[(lang, right)].setdefault((tuple(sorted(vec.items())), gkey), (vec, gkey))
        self.groups: dict[tuple, Group] = {}
        for gkey, items in self.group_rows.items():
            fields = dict.fromkeys(FIELDS)
            if len(items) >= MIN_GROUP:
                tasks = [r["task"] for r in items]
                for f in FIELDS:
                    sp = _resolve_field([r[f] for r in items], tasks)
                    if sp is not None and all(_fill_field(sp, t) == r[f] for t, r in zip(tasks, items)):
                        fields[f] = sp
            self.groups[gkey] = Group(gkey, len(items), fields)

    def _vec(self, feats: Counter) -> dict:
        v = {f: c * self.idf.get(f, 1.0) for f, c in feats.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {f: x / norm for f, x in v.items()}

    def _cos(self, a: dict, b: dict) -> float:
        if len(b) < len(a):
            a, b = b, a
        return sum(x * b.get(f, 0.0) for f, x in a.items())

    def classify(self, task: str, lang: str, right: bool) -> tuple[tuple | None, float, float]:
        """(группа, сходство с ближайшей записью группы, сходство с ближайшей записью другой группы)."""
        vec = self._vec(features(task))
        best: dict[tuple, float] = {}
        for v, gkey in self.entries.get((lang, right), {}).values():
            s = self._cos(vec, v)
            if s > best.get(gkey, 0.0):
                best[gkey] = s
        if not best:
            return None, 0.0, 0.0
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        return ranked[0][0], ranked[0][1], second

    def lookup_fields(self, row: dict, right: bool, names=FIELDS, min_sim: float = MIN_SIM,
                      min_gap: float = MIN_GAP) -> dict | None:
        """{поле: текст} для всех запрошенных полей либо None (группа неоднозначна, шаблон поля не
        восстановлен, значение не подставилось)."""
        task = str(row.get("task") or "")
        if not task.strip():
            return None
        gkey, s1, s2 = self.classify(task, _lang(row.get("language")), right)
        if gkey is None or s1 < min_sim or s1 - s2 < min_gap:
            return None
        g = self.groups[gkey]
        out = {}
        for f in names:
            if g.fields.get(f) is None:
                return None
            text = _fill_field(g.fields[f], task)
            if text is None:
                return None
            out[f] = text
        if "ref_hints" in out and not 2 <= len([h for h in out["ref_hints"].split(_SEP) if h.strip()]) <= 4:
            return None
        return out

    def lookup(self, row: dict, right: bool, min_sim: float = MIN_SIM, min_gap: float = MIN_GAP):
        """(диагноз, шаги, вопрос) либо None."""
        out = self.lookup_fields(row, right, FIELDS, min_sim, min_gap)
        if out is None:
            return None
        return out["ref_diagnosis"], [h for h in out["ref_hints"].split(_SEP) if h.strip()], out["ref_check"]

    def nearest_rows(self, row: dict, right: bool, k: int = 2, min_sim: float = HINT_MIN_SIM,
                     min_gap: float = HINT_MIN_GAP) -> list[dict]:
        """Записи train ближайшей группы (по условию) — пример для промпта модели при средней
        уверенности. Пусто, если группа не выбралась."""
        task = str(row.get("task") or "")
        if not task.strip() or k <= 0:
            return []
        gkey, s1, s2 = self.classify(task, _lang(row.get("language")), right)
        if gkey is None or s1 < min_sim or s1 - s2 < min_gap:
            return []
        vec = self._vec(features(task))
        ranked = sorted(self.group_rows[gkey], key=lambda r: -self._cos(vec, self._vec(features(r["task"]))))
        return ranked[:k]


_INDEX: dict[str, RefIndex] = {}
_FAILED = False


def load_rows(path: Path | None = None) -> list[dict]:
    with open(path or TRAIN_CSV, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def get_index(level: str = "group") -> RefIndex | None:
    global _FAILED
    if level not in _INDEX and not _FAILED:
        try:
            _INDEX[level] = RefIndex(load_rows(), level)
        except Exception:  # noqa: BLE001 — нет train.csv: режим просто не срабатывает
            _FAILED = True
    return _INDEX.get(level)


def reset_index() -> None:
    global _FAILED
    _INDEX.clear()
    _FAILED = False


def ref_answer(row: dict):
    """TutorAnswer по эталону группы либо None. Режим включается TUTOR_REF_LOOKUP=1; проверка
    утечек и счётчики — в Tutor.answer."""
    from app.tutor import TutorAnswer, student_is_right

    if not enabled(_lang(row.get("language"))):
        return None
    index = get_index()
    if index is None:
        return None
    found = index.lookup(row, student_is_right(row))
    if found is None:
        return None
    diag, hints, check = found
    return TutorAnswer(diag, hints, check)


# ---------------------------------------------------------------- частичный режим

def partial_fields() -> tuple[str, ...]:
    """TUTOR_REF_FIELDS=check | hints | check,hints — какие поля ответа модели заменять эталоном темы."""
    names = {x.strip() for x in os.getenv("TUTOR_REF_FIELDS", "").split(",")}
    return tuple(f for key, f in (("hints", "ref_hints"), ("check", "ref_check")) if key in names)


def ref_fields(row: dict):
    """{"hint_steps": [...], "check_question": "..."} — только запрошенные TUTOR_REF_FIELDS поля,
    взятые из эталона темы (тип ошибки не нужен), либо None. Языки — TUTOR_REF_LOOKUP_LANGS."""
    names = partial_fields()
    lang = _lang(row.get("language"))
    if not names:
        return None
    langs = {x.strip() for x in os.getenv("TUTOR_REF_LOOKUP_LANGS", "ru,kk").split(",") if x.strip()}
    if lang not in langs:
        return None
    index = get_index("topic")
    if index is None:
        return None
    from app.tutor import student_is_right

    out = index.lookup_fields(row, student_is_right(row), names)
    if out is None:
        return None
    res = {}
    if "ref_hints" in out:
        res["hint_steps"] = [h for h in out["ref_hints"].split(_SEP) if h.strip()]
    if "ref_check" in out:
        res["check_question"] = out["ref_check"]
    return res


# ---------------------------------------------------------------- примеры для промпта (FEWSHOT_MODE=lookup)

class LookupRetriever:
    """Как app.tutor.Retriever, но примеры — записи группы, которую определило условие. Когда группа
    не выбралась, берёт примеры обычным поиском по похожим условиям (fallback)."""

    def __init__(self, fallback=None, index: RefIndex | None = None):
        self.fallback = fallback
        self._index = index
        self.rows = getattr(fallback, "rows", [])

    def top(self, row: dict, k: int) -> list[dict]:
        from app.tutor import student_is_right

        index = self._index or get_index()
        if index is not None and k > 0:
            try:
                got = index.nearest_rows(row, student_is_right(row), k)
            except Exception:  # noqa: BLE001
                got = []
            if got:
                return got
        return self.fallback.top(row, k) if self.fallback is not None else []
