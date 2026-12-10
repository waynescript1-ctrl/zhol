"""Выбор лучшего из нескольких казахских ответов (TUTOR_KK_CANDIDATES=N, только language=kk).

kk_candidate_score(ans, row) — детерминированная оценка готового ответа (после утечек, kk-правок и
post_quality); больше — лучше. Без модели. Признаки отражают главные причины потерь в казахских
ответах: неверные числа и арифметика, диагноз не про ошибку ученика, вопрос без вопросительной формы,
бессвязный текст (повторы, обрывки), шаги-пересказ условия, шаблонный ответ.

Веса подобраны регрессией на оценках казахских ответов (591 запись, 75 задач, 8 версий ответов) и
проверены на задачах, не участвовавших в подборе (см. WEIGHTS).
"""

from __future__ import annotations

import csv
import re
import threading
from fractions import Fraction
from pathlib import Path

_DATA = Path(__file__).resolve().parent.parent / "data"

_WORD = re.compile(r"[^\W\d_]+")
_NUMBER = re.compile(r"(?<![\w.,])[-−–]?\d+(?:[.,]\d+)?")
_KK_SPECIAL = set("әғқңөұүһі")
_ELLIPSIS = re.compile(r"…|\.\.\.")
_EXPR = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*([+\-−–×*·/:÷])\s*(\d+(?:[.,]\d+)?)\s*=\s*(\d+(?:[.,]\d+)?)")

_SOURCES = ("train.csv", "synth/synth_final*.csv", "synth/train_minus_holdout.csv")
_grams_cache: dict[frozenset, frozenset] = {}
_grams_lock = threading.Lock()
EXCLUDE_TASKS: frozenset = frozenset()  # для проверки на задачах вне эталонов (тесты, подбор весов)


def _word_grams(text: str) -> set[str]:
    out: set[str] = set()
    for w in _WORD.findall(str(text or "").lower()):
        if len(w) >= 4:
            p = f"^{w}$"
            out.update(p[i:i + 4] for i in range(len(p) - 3))
    return out


def known_grams() -> frozenset:
    """Буквенные 4-граммы слов из казахских эталонов (условия и эталонные ответы); читаются один раз."""
    key = EXCLUDE_TASKS
    got = _grams_cache.get(key)
    if got is None:
        with _grams_lock:
            got = _grams_cache.get(key)
            if got is None:
                found: set[str] = set()
                for pat in _SOURCES:
                    for path in sorted(_DATA.glob(pat)):
                        try:
                            with path.open(encoding="utf-8-sig") as f:
                                for r in csv.DictReader(f):
                                    if r.get("language") != "kk" or r.get("task") in key:
                                        continue
                                    found |= _word_grams(" ".join(str(r.get(c) or "") for c in
                                                                  ("task", "ref_diagnosis", "ref_hints", "ref_check")))
                        except OSError:
                            continue
                got = _grams_cache[key] = frozenset(found)
    return got


# признак -> вес;сумма признаков × вес = оценка (чем больше, тем лучше)
#
# Подбор: ридж-регрессия по признакам внутри каждой задачи (разница между версиями ответа на одну
# задачу), затем ручная правка знаков у редких признаков (в данных почти не встречаются, но смысл
# известен: утечка, шаблон, выдуманная формула, неверная арифметика — всегда минус).
WEIGHTS: dict[str, float] = {
    "oov4": -184.0,          # выдуманные, искажённые слова (доля 4-грамм букв, которых нет в эталонах)
    "rep3": -74.0,           # повторы трёхсловных оборотов
    "fb_hints": -36.0,       # шаги из шаблона
    "diag_copy": -28.0,      # диагноз пересказывает условие
    "new_nums": -21.0,       # новые числа в диагнозе и шагах (риск неверных вычислений)
    "near_correct": -20.0,   # новое число рядом с верным ответом, но не он
    "q_form": 20.0,          # в вопросе есть вопросительное слово или частица
    "fb_check": -17.0,       # вопрос из шаблона
    "arith_bad": -15.0,      # «a + b = c» с неверным результатом
    "fake_confirm": -15.0,   # ученик прав, а после «Дұрыс:» выдуманная формула
    "right_says_error": -15.0,
    "steps_copy": -13.0,     # шаги пересказывают условие
    "mixed": -10.0,          # смесь алфавитов в слове
    "ru_words": -10.0,       # русское слово в казахском тексте
    "q_repeat": -9.0,        # вопрос повторяет условие
    "short_diag": -7.0,
    "short_steps": -7.0,
    "steps_unrelated": -4.0,
    "ellipsis": -5.0,        # «…» после маскировки или обрыв
    "fb_diag": -20.0,
    "leak": -40.0,
    "long_diag": -5.0,
    "dup_fields": -15.0,
    "wrong_says_right": -30.0,
}


def _num(s: str) -> Fraction:
    return Fraction(s.replace(",", ".").replace("−", "-").replace("–", "-"))


def _stem(w: str) -> str:
    return w.lower().replace("ё", "е")[:5]


def _words(text: str) -> list[str]:
    return _WORD.findall(str(text or ""))


def _grams(words: list[str], n: int) -> list[tuple]:
    st = [_stem(w) for w in words if len(w) >= 3]
    return [tuple(st[i:i + n]) for i in range(len(st) - n + 1)]


def _overlap(text: str, task: str, n: int = 2) -> float:
    """Доля n-грамм основ слов text, которые есть в task."""
    g = _grams(_words(text), n)
    if not g:
        return 0.0
    t = set(_grams(_words(task), n))
    return sum(x in t for x in g) / len(g)


def _numbers(text: str) -> set[Fraction]:
    out = set()
    for m in _NUMBER.findall(str(text or "")):
        try:
            out.add(_num(m))
        except (ValueError, ZeroDivisionError):
            pass
    return out


def _arith_errors(text: str) -> tuple[int, int]:
    """(неверных, всего) простых равенств «a + b = c» в тексте."""
    bad = total = 0
    for a, op, b, c in _EXPR.findall(str(text or "")):
        try:
            x, y, z = _num(a), _num(b), _num(c)
            if op == "+":
                v = x + y
            elif op in "-−–":
                v = x - y
            elif op in "×*·":
                v = x * y
            else:
                if y == 0:
                    continue
                v = x / y
        except (ValueError, ZeroDivisionError):
            continue
        total += 1
        tol = abs(v) * Fraction(1, 50) + Fraction(1, 100)
        if abs(v - z) > tol:
            bad += 1
    return bad, total


def kk_features(ans, row: dict) -> dict[str, float]:
    """Признаки казахского ответа, каждый в 0..1 (доли и флаги)."""
    from app import tutor as T

    diag, hints, check = str(ans.diagnosis or ""), [str(h) for h in ans.hint_steps], str(ans.check_question or "")
    task = str(row.get("task") or "")
    right = T.student_is_right(row)
    fields = [diag, *hints, check]
    text = " ".join(fields)
    words = _words(text)
    nw = max(len(words), 1)
    f: dict[str, float] = {}

    # шаблонный (запасной) ответ
    f["fb_diag"] = float(T.is_fallback(ans))
    f["fb_hints"] = (sum(T._norm(h) in T._FALLBACK_HINTS_NORM for h in hints) / len(hints)) if hints else 1.0
    f["fb_check"] = float(T._norm(check) in T._FALLBACK_CHECK_NORM)

    # проверочный вопрос: форма и повтор условия
    f["q_form"] = float(check.strip().endswith(("?", "？")) and T.kk_question_form(check))
    f["q_repeat"] = float(T.check_repeats_task(check, task)) if check.strip() else 1.0

    # казахский язык
    kk_words = sum(any(ch in _KK_SPECIAL for ch in w.lower()) for w in words)
    f["kk_share"] = kk_words / nw
    f["ru_words"] = float(any(T._ru_word_in_kk(w.lower()) for w in words))
    f["mixed"] = float(any(T.mixed_script(t) for t in fields))

    # пересказ условия: диагноз и шаги повторяют слова условия подряд
    f["diag_copy"] = _overlap(diag, task, 2)
    f["steps_copy"] = max((_overlap(h, task, 2) for h in hints), default=0.0)
    f["steps_unrelated"] = float(bool(hints) and not T.steps_ok(hints, task))

    # повторы и обрывки
    g3 = _grams(words, 3)
    f["rep3"] = (1 - len(set(g3)) / len(g3)) if g3 else 0.0
    keys = [T._norm(x) for x in (diag, *hints, check)]
    f["dup_fields"] = float(len(set(keys)) != len(keys))
    within = 0
    for t in fields:
        lw = [w.lower() for w in _words(t) if len(w) >= 4]
        within += len(lw) != len(set(lw))
    f["rep_word"] = within / len(fields)
    f["ellipsis"] = float(any(_ELLIPSIS.search(t) for t in fields))
    f["short_diag"] = float(len(_words(diag)) < 5)
    f["long_diag"] = float(len(_words(diag)) > 30)
    f["short_steps"] = (sum(len(_words(h)) < 4 for h in hints) / len(hints)) if hints else 1.0

    # буквосочетания, которых нет в эталонах: выдуманные и искажённые слова
    known = known_grams()
    if known:
        mine = _word_grams(" ".join([diag, *hints, check])) - _word_grams(task)
        f["oov4"] = (sum(g not in known for g in mine) / len(mine)) if mine else 0.0
    else:
        f["oov4"] = 0.0

    # числа: чужие итоги и арифметика
    allowed = _numbers(task) | _numbers(row.get("student_answer")) | _numbers(row.get("correct_answer"))
    model_text = " ".join([diag, *hints])
    new = [n for n in _numbers(model_text) if n not in allowed]
    f["new_nums"] = min(len(new), 4) / 4
    correct_nums = _numbers(row.get("correct_answer"))
    near = 0
    for n in new:
        for c in correct_nums:
            if c != 0 and abs(n - c) <= abs(c) * Fraction(15, 100):
                near += 1
                break
    f["near_correct"] = float(near > 0)
    bad, total = _arith_errors(model_text)
    f["arith_bad"] = float(bad > 0)
    f["leak"] = float(any(T.leaks_answer(t, str(row.get("correct_answer") or ""), task) for t in (diag, *hints))
                      or T.leaks_answer(check, str(row.get("correct_answer") or ""), task, question=True)) \
        if not right else 0.0

    # диагноз и вердикт
    f["fake_confirm"] = float(right and T.unverified_confirmation(diag))
    f["wrong_says_right"] = float((not right) and T.claims_right(diag))
    f["right_says_error"] = float(right and T.claims_error(diag))
    f["diag_you"] = float(bool(re.match(r"\s*сен\b", diag, re.I)))
    return f


def kk_candidate_score(ans, row: dict) -> float:
    """Оценка казахского ответа: больше — лучше. Пустой ответ — минус бесконечность."""
    if ans is None:
        return float("-inf")
    f = kk_features(ans, row)
    return sum(WEIGHTS.get(k, 0.0) * v for k, v in f.items())
