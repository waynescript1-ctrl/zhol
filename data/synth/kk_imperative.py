"""Казахские шаги-подсказки: 3-е лицо («тексереді») -> повелительное на «сен» («тексер»).

Меняется только ПОСЛЕДНЕЕ слово шага и только если все условия выполнены:
  1. слово кончается на -ады/-еді/-йды/-йді (настоящее-будущее, 3-е лицо; отрицание
     -майды/-мейді/-байды/-бейді/-пайды/-пейді даёт -ма/-ме/-ба/-бе/-па/-пе);
  2. полученная форма (основа; конечные б/г/ғ -> п/к/қ: «табады» -> «тап») встречается
     в корпусе как последнее слово kk-шага не реже MIN_COUNT раз (словарь императивов).
     Страдательные и прочие формы («табылады» -> «табыл») в словарь не попадают;
  3. основа не из списка непереходных глаголов (шық, бол, кел, ...): у них подлежащее —
     вещь, а не ученик («Нәтиже Паскальмен шығады»); основа не на -ыл/-іл/-ын/-ін/-ал/-ел
     (страдательный залог) — даже если такая форма попала в словарь;
  4. в шаге есть прямое дополнение (винительный падеж), и перед ним нет слова, похожего
     на подлежащее: «Евклид алгоритмі ... бөлуді қолданады» не трогаем.
Иначе шаг возвращается как есть.

    python data/synth/kk_imperative.py data/train.csv data/synth/synth_final.csv   # замер
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# корпус для словаря: только файлы из git, чтобы результат не зависел от локальных выходов
CORPUS = [ROOT / "data" / "train.csv"] + [ROOT / "data" / "synth" / n for n in (
    "synth_final.csv", "holdout_topics.csv", "tasks_new_topics.csv", "tasks_r3.csv",
    "train_minus_holdout.csv")]
MIN_COUNT = 2
SEP = " | "

THIRD = re.compile(r"(ады|еді|йды|йді)$")
TRAIL = ".!…;:"
DEVOICE = {"б": "п", "г": "к", "ғ": "қ"}
# непереходные: подлежащим бывает величина или результат, а не ученик
INTRANSITIVE = {"шық", "бол", "кел", "түс", "кір", "қал", "өс", "тұр", "арт", "өзгер", "жет",
                "бар", "кет", "бат", "өт", "жат", "отыр", "бөлін", "азай", "көбей", "кіші"}
PASSIVE = re.compile(r"(ыл|іл|ын|ін|ал|ел)$")
ACC = re.compile(r"(ны|ні|ды|ді|ты|ті|ын|ін|сын|сін)$")
# слова, которые могут стоять перед дополнением: падежи (кроме именительного), послелоги,
# деепричастия с запятой, кванторы, формулы
CASE = re.compile(r"(ға|ге|қа|ке|на|не|да|де|та|те|нда|нде|дан|ден|тан|тен|нан|нен|мен|бен|пен|"
                  r"дағы|дегі|тағы|тегі|ндағы|ндегі|ның|нің|дың|дің|тың|тің|ың|ің|ып|іп|п,)$")
FREE = {"әр", "әрбір", "барлық", "әрқашан", "алдымен", "енді", "сосын", "содан", "кейін", "тағы",
        "үшін", "арқылы", "бойынша", "сияқты", "және", "не", "немесе", "бірден", "қайта"}
POSTP = {"үшін", "арқылы", "бойынша", "сияқты"}


def to_imperative(word: str) -> str | None:
    """«тексереді» -> «тексер»; не 3-е лицо — None (без проверки словарём)."""
    if not THIRD.search(word) or len(word) < 5:
        return None
    stem = word[:-3]
    if stem[-1] in DEVOICE:
        stem = stem[:-1] + DEVOICE[stem[-1]]
    return stem


def split_last(text: str) -> tuple[str, str, str]:
    """(до слова, последнее слово, хвост из точки/пробелов)."""
    body = text.rstrip()
    tail_ws = text[len(body):]
    core = body.rstrip(TRAIL)
    punct = body[len(core):]
    m = re.search(r"(\S+)$", core)
    if not m:
        return text, "", ""
    return core[:m.start()], m.group(1), punct + tail_ws


def last_words(paths: list[Path]) -> Counter:
    """Счётчик последних слов уникальных kk-шагов (повторы строк между файлами не множатся)."""
    steps: set[str] = set()
    for p in paths:
        if not Path(p).exists():
            continue
        with open(p, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("language") != "kk":
                    continue
                for s in (r.get("ref_hints") or "").split(SEP):
                    if s.strip():
                        steps.add(s.strip())
    c: Counter = Counter()
    for s in steps:
        w = split_last(s)[1]
        if w:
            c[w.lower()] += 1
    return c


@lru_cache(maxsize=1)
def default_vocab() -> frozenset[str]:
    return frozenset(w for w, n in last_words(CORPUS).items() if n >= MIN_COUNT)


def _object_ok(words: list[str]) -> bool:
    """Есть прямое дополнение, и перед ним нет слова в именительном (подлежащего)."""
    low = [w.lower().strip(",") for w in words]
    for i, w in enumerate(low):
        if ACC.search(w) and re.search(r"[а-яәғқңөұүһі]", w):
            for j in range(i - 1):  # слово прямо перед дополнением — его определение
                prev = words[j].lower()
                if (CASE.search(prev) or low[j] in FREE or low[j + 1] in POSTP
                        or not re.search(r"[а-яәғқңөұүһі]{2}", low[j])):
                    continue
                return False
            return True
    return False


def kk_imperative_step(text: str, vocab: frozenset[str] | set[str] | None = None) -> str:
    """Один шаг: последний глагол 3-го лица -> повелительное «сен», если это надёжно."""
    vocab = default_vocab() if vocab is None else vocab
    head, word, tail = split_last(text)
    if not word or text.rstrip().endswith("?"):
        return text
    imp = to_imperative(word.lower())
    if imp is None or imp not in vocab:
        return text
    base = imp[:-2] if imp.endswith(("ма", "ме", "ба", "бе", "па", "пе")) else imp
    if imp in INTRANSITIVE or base in INTRANSITIVE:
        return text
    if len(base) > 3 and PASSIVE.search(base):  # «табыл», «есептел», «бөлін» — страдательные
        return text
    if not _object_ok(head.split()):
        return text
    if word[0].isupper():
        imp = imp[0].upper() + imp[1:]
    return head + imp + tail


def kk_imperative_hints(hints: str, vocab=None) -> tuple[str, int]:
    """Поле ref_hints целиком; (новое значение, сколько шагов изменено)."""
    if not hints:
        return hints, 0
    parts = hints.split(SEP)
    out = [kk_imperative_step(p, vocab) for p in parts]
    return SEP.join(out), sum(a != b for a, b in zip(parts, out))


def apply_rows(rows: list[dict], vocab=None) -> tuple[list[dict], int]:
    """Копии строк, kk-шаги переведены; ru и прочие поля не трогаются."""
    out, changed = [], 0
    for r in rows:
        if r.get("language") == "kk" and r.get("ref_hints"):
            new, n = kk_imperative_hints(r["ref_hints"], vocab)
            if n:
                r = dict(r, ref_hints=new)
                changed += n
        out.append(r)
    return out, changed


def count_third(rows: list[dict]) -> tuple[int, int]:
    """(kk-шагов всего, из них кончаются глаголом на -ады/-еді/-йды/-йді)."""
    total = third = 0
    for r in rows:
        if r.get("language") != "kk":
            continue
        for s in (r.get("ref_hints") or "").split(SEP):
            if not s.strip():
                continue
            total += 1
            third += bool(THIRD.search(split_last(s)[1].lower()))
    return total, third


def main(argv: list[str] | None = None) -> int:
    import random
    paths = [Path(p) for p in (argv if argv is not None else sys.argv[1:])] or CORPUS[:2]
    pairs = []
    for p in paths:
        with open(p, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        new, n = apply_rows(rows)
        t0, b0 = count_third(rows)
        _, b1 = count_third(new)
        print(f"{p.name}: kk-шагов {t0}, в 3-м лице до {b0}, после {b1}, изменено {n}")
        for a, b in zip(rows, new):
            if a is not b:
                for x, y in zip(a["ref_hints"].split(SEP), b["ref_hints"].split(SEP)):
                    if x != y:
                        pairs.append((p.name, a["id"], x, y))
    sample = random.Random(1).sample(pairs, min(30, len(pairs)))
    for name, rid, x, y in sample:
        print(f"{name} id={rid}: {x}  ->  {y}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
