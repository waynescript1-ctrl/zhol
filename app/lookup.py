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
MIN_SIM = 0.75      # косинус условия с ближайшей записью группы
MIN_GAP = 0.04      # запас над ближайшей записью другой группы
HINT_MIN_SIM = 0.55  # пример для промпта: порог мягче
HINT_MIN_GAP = 0.0
MIN_GROUP = 2       # записей группы, чтобы доверять выведенному шаблону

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


def _unwrap(token: str) -> str:
    """Слово без охватывающих скобок: «(H₂O)» -> «H₂O»; скобки внутри слова сохраняются."""
    while len(token) > 2 and token[0] in "([" and token[-1] in ")]":
        depth = 0
        for i, ch in enumerate(token):
            depth += (ch in "([") - (ch in ")]")
            if depth == 0 and i < len(token) - 1:
                return token
        token = token[1:-1]
    return token


_MASK = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d)(?!\.\d)")
_SLASH = re.compile(r"/(\d{1,2})(?!\d)")


def _prefixes(task: str) -> list[str]:
    """Длина префикса сети из условия: «/27» или маска 255.255.192.0 (значение, которое в условии
    явно не записано)."""
    found = []
    for m in re.finditer(_MASK.pattern + "|" + _SLASH.pattern, task):
        text = m.group()
        if text.startswith("/"):
            found.append((m.start(), text[1:]))
            continue
        octs = [int(x) for x in text.split(".")]
        if any(o > 255 for o in octs):
            continue
        bits = "".join(format(o, "08b") for o in octs)
        if "01" in bits:
            continue
        found.append((m.start(), str(bits.count("1"))))
    return [v for _, v in sorted(found)]


def _sources(task: str) -> dict[str, list[str]]:
    """Списки значений условия, на которые ссылаются шаблоны: числа, слова целиком (без хвостовой
    пунктуации), буквенные отрезки, знаки."""
    toks = [_split_tail(t)[0] for t in task.split()]
    return {"num": _NUM.findall(task),
            "tok": toks,
            "tokb": [_unwrap(t) for t in toks],
            "part": [p for t in toks for p in re.split(r"[·*]", t) if p],
            "pre": _prefixes(task),
            "words": sorted({w for w in (re.sub(r"[^\w]", "", t).lower() for t in task.split())
                             if len(w) >= 3 and w.isalpha()}),
            "alpha": _ALPHA.findall(task),
            "sym": _SYM.findall(task)}


def _shape(value: str) -> str:
    """Вид значения: цифры -> 0, строчные -> a, прописные -> A, повторы схлопнуты; знаки остаются как есть.
    Защита от сдвига места в условии другой формы: подставленное значение должно выглядеть так же,
    как значения этого слота в train."""
    v = re.sub(r"[()\[\]]", "", value)  # скобки в формулах («(NH₄)₂SO₄») вида не меняют
    v = re.sub(r"\d+", "0", v)
    v = re.sub(r"[^\W\d_]", lambda m: "A" if m.group().isupper() else "a", v)
    return re.sub(r"(.)\1+", r"\1", v)


def _candidates(kind: str, value: str, src: dict[str, list[str]]) -> set[int]:
    return {i for i, v in enumerate(src[kind]) if v == value}


MAX_COVER = 6
LEX_MIN = 1


def _cover(kind: str, values: list[str], srcs: list[dict]):
    """Какие места условия объясняют значения слота во всех записях группы. Одно общее место ->
    номер (int); условия сформулированы по-разному -> ((номер, длины списка), ...) — место
    выбирается по длине списка значений нового условия. None, если слот не объясняется."""
    cands = [_candidates(kind, v, s) for v, s in zip(values, srcs)]
    if any(not c for c in cands):
        return None
    common = set.intersection(*cands)
    if common:
        return min(common)
    left, picked = set(range(len(values))), []
    while left and len(picked) < MAX_COVER:
        cnt = Counter(i for k in left for i in cands[k])
        best = max(cnt.items(), key=lambda kv: (kv[1], -kv[0]))[0]
        picked.append(best)
        left = {k for k in left if best not in cands[k]}
    if left:
        return None
    # у каждой записи — первое выбранное место из тех, что её объясняют
    lens: dict[int, set[int]] = {i: set() for i in picked}
    for k, c in enumerate(cands):
        i = next(i for i in picked if i in c)
        lens[i].add(len(srcs[k][kind]))
    seen: dict[int, int] = {}
    for i in picked:
        for n in lens[i]:
            if n in seen and seen[n] != i:
                return None  # одна и та же длина у двух мест -> выбор неоднозначен
            seen[n] = i
    return tuple((i, frozenset(lens[i])) for i in picked)


def _pick(sel, kind: str, src: dict) -> str | None:
    lst = src[kind]
    if isinstance(sel, int):
        return lst[sel] if sel < len(lst) else None
    for i, lens in sel:
        if len(lst) in lens and i < len(lst):
            return lst[i]
    return None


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
    sel = _cover(kind, values, srcs)
    if sel is None and kind == "num":
        kind = "pre"
        sel = _cover(kind, values, srcs)
    if sel is None:
        return None
    allowed = frozenset(values if kind == "sym" else (_shape(v) for v in values))
    return ("src", kind, sel, allowed)


def _lexicon(values: list[str], srcs: list[dict]) -> dict | None:
    """Слот, значение которого определяется словом условия, но не записано в нём (металл по слову
    «меди»): слово -> значение по тем словам, при которых значение всегда одно и то же и которые
    встретились не меньше двух раз. Берётся, только если на самих записях группы (по одной, без
    неё самой) таблица ни разу не даёт неверного значения."""
    def build(skip):
        seen: dict[str, list] = defaultdict(list)
        for k, (v, s_) in enumerate(zip(values, srcs)):
            if k != skip:
                for w in s_["words"]:
                    seen[w].append(v)
        return {w: vs[0] for w, vs in seen.items() if len(vs) >= LEX_MIN and len(set(vs)) == 1}

    def predict(lex, s_):
        got = {lex[w] for w in s_["words"] if w in lex}
        return got.pop() if len(got) == 1 else None

    hits = 0
    for k, (v, s_) in enumerate(zip(values, srcs)):
        got = predict(build(k), s_)
        if got is not None and got != v:
            return None
        hits += got == v
    if hits < 0.5 * len(values):
        return None
    return build(-1)


def _resolve_word(values: list[str], srcs: list[dict]) -> tuple | None:
    if len(set(values)) == 1:
        return ("lit", values[0])
    # слово целиком из условия
    parts = [_split_tail(v) for v in values]
    if len({p[1] for p in parts}) == 1 and all(p[0] for p in parts):
        for kind in ("tok", "tokb", "part"):
            sel = _cover(kind, [p[0] for p in parts], srcs)
            if sel is not None:
                return ("tok", sel, parts[0][1], frozenset(_shape(p[0]) for p in parts), kind)
    # по атомам: числа, буквенные отрезки, знаки
    atoms = [_ATOM.findall(v) for v in values]
    if len({len(a) for a in atoms}) == 1 and all("".join(a) == v for a, v in zip(atoms, values)):
        specs = [_resolve_atom([a[pos] for a in atoms], srcs) for pos in range(len(atoms[0]))]
        if None not in specs:
            return ("atoms", specs)
    # слово, значение которого задаёт слово условия (таблица по записям группы)
    if len({p[1] for p in parts}) == 1 and all(p[0] for p in parts):
        lex = _lexicon([p[0] for p in parts], srcs)
        if lex:
            return ("lex", lex, parts[0][1])
    return None


def _fill_atom(spec: tuple, src: dict) -> str | None:
    if spec[0] == "lit":
        return spec[1]
    v = _pick(spec[2], spec[1], src)
    if v is None:
        return None
    return v if (v if spec[1] == "sym" else _shape(v)) in spec[3] else None


def _fill_word(spec: tuple, src: dict) -> str | None:
    if spec[0] == "lit":
        return spec[1]
    if spec[0] == "lex":
        got = {spec[1][w] for w in src["words"] if w in spec[1]}
        return got.pop() + spec[2] if len(got) == 1 else None
    if spec[0] == "tok":
        v = _pick(spec[1], spec[4], src)
        if v is None or _shape(v) not in spec[3]:
            return None
        return v + spec[2]
    out = [_fill_atom(a, src) for a in spec[1]]
    return None if None in out else "".join(out)


def _resolve_words(texts: list[str], tasks: list[str]) -> list[tuple] | None:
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


def _resolve_field(texts: list[str], tasks: list[str]):
    """Шаблон поля: список слов-спецификаций; если у записей разное число слов (в одной формулировке
    слот пустой), — ("multi", ((число слов условия, шаблон), ...)) по частям с одинаковой длиной."""
    lens = Counter(len(t.split(" ")) for t in texts)
    if len(lens) == 1:
        return _resolve_words(texts, tasks)
    parts = []
    for n, c in lens.items():
        if c < 2:
            continue
        idx = [i for i, t in enumerate(texts) if len(t.split(" ")) == n]
        sp = _resolve_words([texts[i] for i in idx], [tasks[i] for i in idx])
        if sp is None:
            return None
        parts.append((frozenset(len(tasks[i].split()) for i in idx), sp))
    seen: set[int] = set()
    for tl, _ in parts:
        if seen & tl:
            return None
        seen |= tl
    return ("multi", tuple(parts)) if parts else None


def _fill_field(spec, task: str) -> str | None:
    src = _sources(task)
    if isinstance(spec, tuple):  # multi
        n = len(task.split())
        for tl, sp in spec[1]:
            if n in tl:
                spec = sp
                break
        else:
            return None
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
                    if sp is None:
                        continue
                    outs = [_fill_field(sp, t) for t in tasks]
                    multi = isinstance(sp, tuple)
                    if all(o == r[f] or (multi and o is None) for o, r in zip(outs, items)):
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

    def group_key(self, row: dict) -> tuple:
        """Группа записи по её собственным полям: (язык, верно ли решил ученик, тема, тип ошибки)."""
        right = str(row.get("is_correct", "")).strip().lower() == "true"
        et = (row.get("error_type") or "").strip() if self.level == "group" else ""
        return _lang(row.get("language")), right, row.get("topic"), et

    def same_group_rows(self, row: dict, k: int = 1) -> list[dict]:
        """Другие записи группы самой записи (не по сходству условия, а по её полям), ближайшие по
        условию — как в nearest_rows. Сама запись (тот же id, либо тот же объект) не берётся.
        Нужно обучению: эталон группы в сообщении задачи, как в образе (train/targets.py)."""
        if k <= 0:
            return []
        rid = row.get("id")
        others = [r for r in self.group_rows.get(self.group_key(row), [])
                  if r is not row and (rid is None or r.get("id") != rid)]
        if not others:
            return []
        vec = self._vec(features(str(row.get("task") or "")))
        ranked = sorted(others, key=lambda r: -self._cos(vec, self._vec(features(r["task"]))))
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


_EXTRA: dict[str, RefIndex | None] = {}


def get_extra_index() -> RefIndex | None:
    """Индекс групп по дополнительным разборам (FEWSHOT_LOOKUP_EXTRA — путь к CSV в формате train.csv,
    относительный — от корня проекта). Не задан или файла нет — None."""
    path = os.getenv("FEWSHOT_LOOKUP_EXTRA", "").strip()
    if not path:
        return None
    if path not in _EXTRA:
        p = Path(path)
        p = p if p.is_absolute() else ROOT / p
        try:
            _EXTRA[path] = RefIndex(load_rows(p), "group")
        except Exception:  # noqa: BLE001 — нет файла: дополнительный поиск просто не срабатывает
            _EXTRA[path] = None
    return _EXTRA[path]


def reset_index() -> None:
    global _FAILED
    _INDEX.clear()
    _EXTRA.clear()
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
            if got and not group_words_ok(index, row):
                got = []  # похожее условие другой темы: в нём слова, которых нет в задачах группы
            if got:
                # пометка: пример — эталон той же группы (тема, вердикт, тип ошибки), а не просто похожее условие
                return [{**r, "_group": "1"} for r in got]
            # темы, которых нет в train.csv: группа из дополнительных разборов (FEWSHOT_LOOKUP_EXTRA,
            # например data/synth/synth_final.csv; в образе не задан — на новых темах разборы учителя
            # оценщик ставил ниже). Пример своей темы, но не эталон train — идёт отдельным диалогом
            extra = get_extra_index()
            if extra is not None and k > 0:
                try:
                    got = extra.nearest_rows(row, student_is_right(row), k)
                except Exception:  # noqa: BLE001
                    got = []
                if got:
                    return got
        return self.fallback.top(row, k) if self.fallback is not None else []


# ---------------------------------------------------------------- числа задачи в эталоне группы (FEWSHOT_ADAPT=1)

_TOKEN = re.compile(r"\S+")
_NUMBER = re.compile(r"(?<![\d.,])\d+(?:[.,]\d+)?(?![\d])")
_PUNCT = "()[]{}.,;:!?«»\"'"


def _token_core(tok: str) -> str:
    return tok.strip(_PUNCT)


def task_substitutions(example_task: str, task: str) -> dict[str, str]:
    """Замены «как в условии примера» → «как в условии задачи». Задачи одной группы написаны по одному
    шаблону: условия выравниваются по словам (difflib), и в несовпавших словах числа сопоставляются по
    порядку (7 → 6, 0,05 → 0,1), а слова без чисел — целиком (KMnO₄ → H₃PO₄). Число, которому нашлось
    два разных соответствия, не заменяется. Пусто, если условия не похожи (доля совпадения < 0,6)."""
    import difflib
    a, b = _TOKEN.findall(example_task or ""), _TOKEN.findall(task or "")
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if not a or not b or sm.ratio() < 0.6:
        return {}
    pairs: dict[str, set[str]] = defaultdict(set)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for x in a[i1:i2]:
                for u in _NUMBER.findall(x):
                    pairs[u].add(u)  # число, которое в обоих условиях стоит на месте, менять нельзя
            continue
        if op != "replace" or i2 - i1 != j2 - j1:
            continue
        for x, y in zip(a[i1:i2], b[j1:j2]):
            nx, ny = _NUMBER.findall(x), _NUMBER.findall(y)
            cx, cy = _token_core(x), _token_core(y)
            if nx and len(nx) == len(ny):
                for u, v in zip(nx, ny):
                    pairs[u].add(v)
            elif not nx and not ny:
                if cx and cy and any(c.isupper() for c in cx) and any(c.isupper() for c in cy):
                    pairs[cx].add(cy)  # формулы и обозначения: KMnO₄ → H₃PO₄
            elif cx and cy and any(c.isupper() for c in cx + cy):
                pairs[cx].add(cy)  # запись целиком: 3A0B₁₆ → FFDB₁₆
    return {k: next(iter(v)) for k, v in pairs.items() if len(v) == 1 and k != next(iter(v))}


_GROUP_CONST: dict[tuple, frozenset[str]] | None = None


def _group_key(r: dict) -> tuple:
    return (r.get("topic", ""), r.get("language", ""), str(r.get("is_correct", "")).lower(), r.get("error_type", ""))


def group_constants(example: dict) -> frozenset[str]:
    """Числа и слова-формулы, которые есть в эталонах не меньше 80 % записей группы примера в train.csv
    (например «n−1» в правиле цепочки, «·100 %»): это часть правила, а не данные задачи, их не меняем."""
    global _GROUP_CONST
    if _GROUP_CONST is None:
        groups: dict[tuple, list[dict]] = defaultdict(list)
        try:
            for r in load_rows():
                groups[_group_key(r)].append(r)
        except OSError:
            pass
        const = {}
        for key, rows in groups.items():
            cnt: Counter = Counter()
            for r in rows:
                text = " ".join((r.get("ref_diagnosis", ""), r.get("ref_hints", ""), r.get("ref_check", "")))
                cnt.update(set(_NUMBER.findall(text)) | {_token_core(t) for t in _TOKEN.findall(text)})
            const[key] = frozenset(k for k, c in cnt.items() if len(rows) >= 3 and c >= 0.8 * len(rows))
        _GROUP_CONST = const
    return _GROUP_CONST.get(_group_key(example), frozenset())


def adapt_reference(example: dict, row: dict) -> dict:
    """Эталон примера с числами и формулами условия задачи row (task_substitutions). Текст разбора
    остаётся текстом эталона; ответ по-прежнему пишет модель — это пример в промпте, а не ответ.
    Числа и формулы, общие для эталонов группы (group_constants), не меняются."""
    subs = task_substitutions(example.get("task", ""), row.get("task", ""))
    keep = group_constants(example)
    subs = {k: v for k, v in subs.items() if k not in keep}
    if not subs:
        return example
    nums = {k: v for k, v in subs.items() if _NUMBER.fullmatch(k)}
    words = {k: v for k, v in subs.items() if k not in nums}

    word_re = (re.compile(r"(?<![\w])(?:" + "|".join(re.escape(k) for k in sorted(words, key=len, reverse=True))
                          + r")(?![\w])") if words else None)

    def sub(text: str) -> str:
        # один проход: замена не задевает уже подставленное (H₂ → N₂ и O₂ → H₂ в одном тексте)
        text = word_re.sub(lambda m: words[m.group(0)], text or "") if word_re else (text or "")
        return _NUMBER.sub(lambda m: nums.get(m.group(0), m.group(0)), text)

    out = dict(example)
    for f in ("ref_diagnosis", "ref_hints", "ref_check"):
        if f in out:
            out[f] = sub(out[f])
    return out


# ---------------------------------------------------------------- слова условия и словарь группы (FEWSHOT_GROUP_VOCAB)

_DIGITS = re.compile(r"[\d⁰-⁹₀-₉²³¹]")
_VOCAB: dict[tuple, frozenset[str]] = {}


def _word_norm(tok: str) -> str:
    return tok.lower().strip(_PUNCT + "—-")


def _content_word(tok: str) -> bool:
    """Обычное слово: без цифр (в том числе индексов ₂, ²) и без заглавных внутри (формулы вроде NaCl, H₂O)."""
    return not _DIGITS.search(tok) and not any(c.isupper() for c in tok[1:]) and len(_word_norm(tok)) > 1


def group_unknown_words(index, gkey, task: str) -> list[str]:
    """Слова условия, которых нет ни в одной задаче группы gkey в train.csv. Задачи одной группы написаны
    по одному шаблону и отличаются числами и веществами; похожее условие другой темы («из десятичной в
    двоичную» против «из шестнадцатеричной в десятичную») даёт такие слова."""
    if gkey not in _VOCAB:
        _VOCAB[gkey] = frozenset(_word_norm(t) for r in index.group_rows.get(gkey, []) for t in _TOKEN.findall(r["task"]))
    vocab = _VOCAB[gkey]
    return [t for t in _TOKEN.findall(task or "") if _content_word(t) and _word_norm(t) not in vocab]


def group_words_ok(index, row: dict) -> bool:
    """FEWSHOT_GROUP_VOCAB=доля: группа принимается, если доля слов условия вне словаря её задач не больше
    этой доли. Замер (0.15): группы check.csv сохранились у 100 из 100 задач, у train.csv по одной записи —
    у 1995 из 2000; ложных групп у задач новых тем 187 → 21. Без переменной проверка выключена."""
    raw = os.getenv("FEWSHOT_GROUP_VOCAB", "").strip()
    if not raw:
        return True
    try:
        limit = float(raw)
        from app.tutor import student_is_right
        task = str(row.get("task") or "")
        gkey, _s1, _s2 = index.classify(task, _lang(row.get("language")), student_is_right(row))
    except Exception:  # noqa: BLE001
        return True
    if gkey is None:
        return True
    words = [t for t in _TOKEN.findall(task) if _content_word(t)]
    return len(group_unknown_words(index, gkey, task)) <= limit * max(1, len(words))
