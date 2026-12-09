"""Проверки казахского текста разбора без модели: типовые дефекты из ответов модели.

Найдены ручным чтением 55 kk-ответов замера reports/image_f1/BENCH_REPORT.md
(scripts/kk_review.py). Каждая проверка — функция (текст или поля записи) -> пустая строка
(дефекта нет) или короткое пояснение. Ложные срабатывания меряются на kk-эталонах
data/train.csv в data/synth/audit_synth.py.

  particle   вопросительная частица не того варианта: «өзгереді бе?» (после гласной — ме),
             «жоқ ма?» (после қ — па); правило: после гласной, л р й у — ма/ме; после м н ң ж з —
             ба/бе; после глухих и б в г д — па/пе; а/е по последней гласной слова
  suffix     падежное окончание не по гармонии или ассимиляции: «секундтен» (секундтан),
             «Пирсондің» (Пирсонның), «газның» (газдың), «санны» (санды), «функцияды» (функцияны)
  bad_alt    искажённое «әлде» в вопросе («бола ма, әлсіз?», «ме, әлді?», «пе, әлсе», «яғой ме»)
             и пустое «Ал ше?» без предмета сравнения
  repeat     одно и то же сочетание из 3 слов 3 раза и больше в поле («тауып тұрған заттың …»)
  fragment   поле оборвано: кончается на «:», «(», «−)», знак действия, или в нём непарные скобки
"""

from __future__ import annotations

import re
from collections import Counter

from pathlib import Path  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.kk_fix import (BACK_K as BACK, DEVOICED, FRONT_K as FRONT, KK_LETTERS, NASAL_K as NASAL,  # noqa: E402
                        SONOR_MA, VOICELESS_K as VOICELESS, ZH_Z, _W, fix_particles, harmony,
                        particle_for, wrong_particles)

__all__ = ["fix_particles", "particle_for", "harmony"]


def check_particle(text: str) -> str:
    bad = wrong_particles(text)
    return f"{bad[0][0]} {bad[0][1]} -> {bad[0][2]}" if bad else ""


# ---------------------------------------------------------------- падежные окончания

def _sound(stem: str) -> str | None:
    ch = stem[-1]
    if ch in BACK | FRONT:
        return "vowel"
    if ch in VOICELESS:
        return "voiceless"
    if ch in NASAL:
        return "nasal"
    if ch in SONOR_MA or ch in ZH_Z:
        return "voiced"
    return None  # б в г д ь ъ — в заимствованиях, не берёмся


def _expected(case: str, stem: str, suf: str) -> set[str] | None:
    """Допустимые окончания. Омонимы учтены: «-дың/-ды» — ещё и прошедшее время глагола
    (есептедің, оқыды), «-ты/-тың» после т — притяжательное (шарт+ы, шарт+ың); поэтому у
    родительного и винительного проверяется согласный только у «н»-формы после согласного."""
    s, h = _sound(stem), harmony(stem)
    if h is None:
        return None
    a = "а" if h == "back" else "е"
    y = "ы" if h == "back" else "і"
    tail = suf[1:]
    if (case in ("gen", "acc") and tail[0] in "ыі") or case == "abl":
        if (tail[0] in "ыі" and tail[0] != y) or (tail[0] in "ае" and tail[0] != a):
            return {suf[0] + (y if tail[0] in "ыі" else a) + tail[1:]}
    if s is None:
        return None
    if case == "gen":
        if suf[0] == "н" and s in ("voiced", "voiceless"):
            return {("д" if s == "voiced" else "т") + y + "ң"}
        return None
    if case == "acc":
        if s == "vowel":
            # после гласной -ны/-ні, но так же выглядит прошедшее время глагола (оқыды); берёмся только
            # за основы на -ия (реакция, функция): глаголов на -ия нет
            return {"н" + y} if stem.endswith("ия") else None
        if suf[0] == "н":
            return {("т" if s == "voiceless" else "д") + y}
        return None
    if case == "abl":
        if s == "vowel":  # «жағынан» — после притяжательного -ы/-і идёт -нан
            return {"д" + a + "н", "н" + a + "н"}
        return {{"nasal": "н", "voiced": "д", "voiceless": "т"}[s] + a + "н"}
    if case == "dat":
        g = "қ" if h == "back" else "к"
        return {(g if s == "voiceless" else ("ғ" if h == "back" else "г")) + a}
    return None


_CASES = (("gen", ("ның", "нің", "дың", "дің", "тың", "тің")),
          ("abl", ("нан", "нен", "дан", "ден", "тан", "тен")),
          ("dat", ("ға", "ге", "қа", "ке")),
          ("acc", ("ны", "ні", "ды", "ді", "ты", "ті")))
# слово целиком из казахских букв, не часть составного через дефис и не после цифры/латиницы
_TOKEN = re.compile(rf"(?<![\w-])({_W}{{4,}})(?![\w-])", re.I)
# слова, которые выглядят как основа+окончание, но окончанием не являются
SUFFIX_OK = {"бірге", "кейде", "әрине", "қазақстан", "шамасынан", "мысалы", "сонан", "одан", "бұдан",
             "мұнан", "осыдан", "ондағы", "кейін", "бірден", "төменнен", "жоғарыдан", "әуелі", "ерте"}


def wrong_suffixes(text: str) -> list[tuple[str, str]]:
    out = []
    for m in _TOKEN.finditer(str(text)):
        word = m.group(1).lower()
        if word in SUFFIX_OK:
            continue
        for case, forms in _CASES:
            suf = next((f for f in forms if word.endswith(f)), None)
            if not suf:
                continue
            stem = word[: -len(suf)]
            if len(stem) < 3 or not any(ch in BACK | FRONT for ch in stem):
                break
            exp = _expected(case, stem, suf)
            if exp and suf not in exp:
                out.append((m.group(1), stem + sorted(exp)[0]))
            break
    return out


def check_suffix(text: str) -> str:
    bad = wrong_suffixes(text)
    return f"{bad[0][0]} -> {bad[0][1]}" if bad else ""


# ---------------------------------------------------------------- вопрос без смысла

_BAD_ALT = re.compile(rf"(?<![\w-])(әлсіз|әлді|әлсе|яғой)(?=\s*[?,]|\s+{_W}+\s+(ма|ме|ба|бе|па|пе)\b)", re.I)
_EMPTY_SHE = re.compile(r"(?<![\w-])Ал\s+ше\s*\?", re.I)


def check_bad_alt(text: str) -> str:
    m = _BAD_ALT.search(str(text))
    if m:
        return m.group(1)
    m = _EMPTY_SHE.search(str(text))
    return m.group(0) if m else ""


# ---------------------------------------------------------------- повтор

def check_repeat(text: str, n: int = 3, times: int = 3) -> str:
    words = re.findall(rf"{_W}{{2,}}", str(text).lower())
    grams = Counter(tuple(words[i:i + n]) for i in range(len(words) - n + 1))
    if not grams:
        return ""
    g, c = grams.most_common(1)[0]
    return " ".join(g) if c >= times else ""


# ---------------------------------------------------------------- обрывок

_PAIRS = (("(", ")"), ("[", "]"), ("{", "}"))
# конец поля: «тең:», «(», «a −», «(n−)»; перечень знаков «+, −, +» — не обрыв
_CUT_END = re.compile(r"(?:[:(]|(?<=[\w)\]²³ⁿ])\s*[−\-+·*/=]|\(\s*\w*[−\-+]\))\s*$")


def check_fragment(text: str) -> str:
    t = str(text).strip()
    if not t:
        return ""
    if _CUT_END.search(t):
        return t[-15:]
    for a, b in _PAIRS:
        if t.count(a) != t.count(b):
            return f"непарные {a}{b}"
    return ""


CHECKS = {"particle": check_particle, "suffix": check_suffix, "bad_alt": check_bad_alt,
          "repeat": check_repeat, "fragment": check_fragment}


def check_fields(fields: list[str]) -> dict[str, str]:
    """Все проверки по списку полей: {имя: пояснение по первому полю с дефектом}."""
    hits = {}
    for name, fn in CHECKS.items():
        for t in fields:
            why = fn(t)
            if why:
                hits[name] = why
                break
    return hits
