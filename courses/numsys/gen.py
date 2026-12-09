"""Учебный пакет «Системы счисления и логика»: генератор задач ru/kk.

Составлено по школьной программе информатики. Каждая тема — функция gen(rng) -> dict:
условие ru и kk, верный ответ (вычислен кодом) и типичные ошибки ученика с меткой
error_type (читал разряды не в том порядке, 1 Кбайт = 1000 байт, забыл перенос,
импликация как конъюнкция и т. п.). Скрипт детерминирован (SEED из course.json)
и пишет tasks.csv рядом с собой.

Запуск: python courses/numsys/gen.py
"""
from __future__ import annotations

import csv
import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "data" / "synth"))
from gen_tasks import COLUMNS, fmt  # noqa: E402

COURSE = json.loads((HERE / "course.json").read_text(encoding="utf-8"))
SEED = COURSE["seed"]
ID_START = COURSE["id_start"]
PER_LANG = 6          # задач на тему и язык: 11 тем × 6 × 2 = 132
P_CORRECT = 0.25      # доля верных ответов ученика
SCHOOL = "старшая школа"
SUB = {2: "₂", 8: "₈", 10: "₁₀", 16: "₁₆"}
HEX = "0123456789ABCDEF"


def pick(rng, seq):
    return seq[rng.randrange(len(seq))]


def i_(x) -> str:
    """Целое -> строка ответа (минус «−», как в data/)."""
    return fmt(x, 0)


def to_base(n: int, base: int) -> str:
    if n == 0:
        return "0"
    out = []
    while n:
        n, r = divmod(n, base)
        out.append(HEX[r])
    return "".join(reversed(out))


def from_base(s: str, base: int) -> int:
    v = 0
    for ch in s:
        v = v * base + HEX.index(ch)
    return v


# ---------------------------------------------------------------- системы счисления


def bin_to_dec(rng):
    s = to_base(rng.randint(9, 255), 2)
    n = from_base(s, 2)
    return dict(
        ru=f"Переведите число {s}{SUB[2]} из двоичной системы счисления в десятичную.",
        kk=f"{s}{SUB[2]} екілік санын ондық санау жүйесіне аударыңыз.",
        ans=i_(n),
        errors={
            "digits_reversed": i_(from_base(s[::-1], 2)),          # разряды справа налево наоборот
            "positions_from_one": i_(2 * n),                        # младший разряд как 2¹
        })


def dec_to_bin(rng):
    n = rng.randint(10, 250)
    b = to_base(n, 2)
    return dict(
        ru=f"Переведите десятичное число {n} в двоичную систему счисления.",
        kk=f"{n} ондық санын екілік санау жүйесіне аударыңыз.",
        ans=b,
        errors={
            "remainders_not_reversed": b[::-1].lstrip("0") or "0",  # остатки выписаны сверху вниз
            "zero_remainders_skipped": "1" * b.count("1"),
        })


def hex_to_dec(rng):
    s = to_base(rng.randint(0x1A, 0xFFF), 16)
    while not any(ch in "ABCDEF" for ch in s):
        s = to_base(rng.randint(0x1A, 0xFFF), 16)
    n = from_base(s, 16)
    return dict(
        ru=f"Переведите число {s}{SUB[16]} из шестнадцатеричной системы счисления в десятичную.",
        kk=f"{s}{SUB[16]} он алтылық санын ондық санау жүйесіне аударыңыз.",
        ans=i_(n),
        errors={
            "digits_reversed": i_(from_base(s[::-1], 16)),
            "weights_of_ten": i_(sum(HEX.index(ch) * 10 ** k for k, ch in enumerate(reversed(s)))),
        })


def dec_to_oct(rng):
    n = rng.randint(20, 900)
    o = to_base(n, 8)
    return dict(
        ru=f"Переведите десятичное число {n} в восьмеричную систему счисления.",
        kk=f"{n} ондық санын сегіздік санау жүйесіне аударыңыз.",
        ans=o,
        errors={
            "remainders_not_reversed": o[::-1].lstrip("0") or "0",
        })


def oct_hex_to_bin(rng):
    base = pick(rng, [8, 16])
    hi = 0o777 if base == 8 else 0xFFF
    s = to_base(rng.randint(base + 1, hi), base)
    n = from_base(s, base)
    width = 3 if base == 8 else 4
    unpadded = "".join(to_base(HEX.index(ch), 2) for ch in s)   # каждая цифра без ведущих нулей
    errors = {"group_not_padded": unpadded}
    if base == 8:
        errors["tetrads_for_octal"] = "".join(to_base(HEX.index(ch), 2).zfill(4) for ch in s).lstrip("0")
    name_ru = "восьмеричной" if base == 8 else "шестнадцатеричной"
    name_kk = "сегіздік" if base == 8 else "он алтылық"
    return dict(
        ru=f"Переведите число {s}{SUB[base]} из {name_ru} системы счисления в двоичную "
           f"(каждую цифру заменяют группой из {width} двоичных разрядов).",
        kk=f"{s}{SUB[base]} {name_kk} санын екілік санау жүйесіне аударыңыз "
           f"(әр цифр {width} екілік разрядтан тұратын топпен ауыстырылады).",
        ans=to_base(n, 2),
        errors=errors)


def bin_add(rng):
    a, b = rng.randint(5, 120), rng.randint(3, 60)
    sa, sb = to_base(a, 2), to_base(b, 2)
    errors = {"carry_forgotten": to_base(a ^ b, 2)}                # сложили поразрядно без переноса
    dec = str(int(sa) + int(sb))                                   # сложили как десятичные
    errors["added_as_decimal"] = dec
    return dict(
        ru=f"Сложите двоичные числа {sa}{SUB[2]} и {sb}{SUB[2]}. Ответ запишите в двоичной системе счисления.",
        kk=f"{sa}{SUB[2]} және {sb}{SUB[2]} екілік сандарын қосыңыз. Жауабын екілік санау жүйесінде жазыңыз.",
        ans=to_base(a + b, 2),
        errors=errors)


def ones_count(rng):
    n = rng.randint(100, 4000)
    b = to_base(n, 2)
    return dict(
        ru=f"Сколько единиц в двоичной записи десятичного числа {n}?",
        kk=f"{n} ондық санының екілік жазуында неше бірлік бар?",
        ans=i_(b.count("1")),
        errors={
            "counted_zeros": i_(b.count("0")),
            "counted_all_digits": i_(len(b)),
        })


# ---------------------------------------------------------------- информация

UNIT_KK = {"бит": "бит", "байт": "байт", "Кбайт": "Кбайт", "Мбайт": "Мбайт"}


def info_units(rng):
    kind = pick(rng, ["kb_bit", "mb_kb", "bit_kb"])
    if kind == "kb_bit":
        x = rng.randint(2, 64)
        src, dst, ans = f"{x} Кбайт", "бит", x * 1024 * 8
        errors = {"kilo_as_1000": i_(x * 1000 * 8), "bytes_not_to_bits": i_(x * 1024)}
    elif kind == "mb_kb":
        x = rng.randint(2, 40)
        src, dst, ans = f"{x} Мбайт", "Кбайт", x * 1024
        errors = {"kilo_as_1000": i_(x * 1000)}
    else:
        x = rng.randint(1, 16)
        bits = x * 1024 * 8
        src, dst, ans = f"{bits} бит", "Кбайт", x
        errors = {"bits_not_to_bytes": i_(bits // 1024), "kilo_as_1000": fmt(bits / 8000, 3)}
    return dict(
        ru=f"Информационный объём файла равен {src}. Сколько это {dst}? "
           f"Считайте 1 Кбайт = 1024 байт, 1 Мбайт = 1024 Кбайт.",
        kk=f"Файлдың ақпараттық көлемі {src}. Бұл неше {dst}? "
           f"1 Кбайт = 1024 байт, 1 Мбайт = 1024 Кбайт деп алыңыз.",
        ans=i_(ans),
        errors=errors)


def alphabet(rng):
    kind = pick(rng, ["bits_per_symbol", "symbols_for_bits", "message"])
    if kind == "bits_per_symbol":
        i = rng.randint(3, 8)
        N = 2 ** i
        return dict(
            ru=f"Алфавит содержит {N} символов, все символы кодируются одинаковым числом бит. "
               f"Сколько бит информации несёт один символ (N = 2^i)?",
            kk=f"Әліпбиде {N} символ бар, барлық символдар бірдей бит санымен кодталады. "
               f"Бір символ неше бит ақпарат береді (N = 2^i)?",
            ans=i_(i),
            errors={"power_as_product": i_(N // 2)})               # 2^i спутали с 2·i
    if kind == "symbols_for_bits":
        i = rng.randint(3, 10)
        return dict(
            ru=f"Сколько различных символов можно закодировать, если на каждый символ отводится {i} бит?",
            kk=f"Әр символға {i} бит бөлінсе, неше түрлі символды кодтауға болады?",
            ans=i_(2 ** i),
            errors={"power_as_product": i_(2 * i), "max_code_not_count": i_(2 ** i - 1)})
    N = rng.randint(5, 200)
    while N & (N - 1) == 0:
        N = rng.randint(5, 200)
    K = 8 * rng.randint(10, 60)
    i = math.ceil(math.log2(N))
    return dict(
        ru=f"Алфавит содержит {N} символов, каждый символ кодируется минимально возможным "
           f"одинаковым числом бит. Каков информационный объём сообщения из {K} символов в байтах?",
        kk=f"Әліпбиде {N} символ бар, әр символ мүмкін болатын ең аз бірдей бит санымен кодталады. "
           f"{K} символдан тұратын хабарламаның ақпараттық көлемі неше байт?",
        ans=i_(K * i // 8),
        errors={"log_rounded_down": fmt(K * (i - 1) / 8, 3), "bits_not_to_bytes": i_(K * i)})


# ---------------------------------------------------------------- логика


def ev(e, env, imp_as_and=False):
    op = e[0]
    if op == "var":
        return env[e[1]]
    if op == "not":
        return not ev(e[1], env, imp_as_and)
    x, y = ev(e[1], env, imp_as_and), ev(e[2], env, imp_as_and)
    if op == "and":
        return x and y
    if op == "or":
        return x or y
    return (x and y) if imp_as_and else ((not x) or y)    # imp


SYM = {"and": "∧", "or": "∨", "imp": "→"}


def show(e, top=True):
    if e[0] == "var":
        return e[1]
    if e[0] == "not":
        return "¬" + show(e[1], top=False)
    s = f"{show(e[1], False)} {SYM[e[0]]} {show(e[2], False)}"
    return s if top else f"({s})"


def used(e):
    return {e[1]} if e[0] == "var" else set().union(*(used(x) for x in e[1:]))


def has_imp(e):
    return e[0] == "imp" or (e[0] != "var" and any(has_imp(x) for x in e[1:]))


def truth_table(rng):
    names = pick(rng, [["A", "B"], ["A", "B", "C"], ["A", "B", "C"]])

    def lit():
        v = ("var", pick(rng, names))
        return ("not", v) if rng.random() < 0.3 else v

    def node(depth):
        if depth == 0 or rng.random() < 0.35:
            return lit()
        return (pick(rng, ["and", "or", "imp"]), node(depth - 1), node(depth - 1))

    e = (pick(rng, ["and", "or", "imp", "imp"]), node(1), node(1))
    while used(e) != set(names):
        e = (pick(rng, ["and", "or", "imp", "imp"]), node(1), node(1))
    rows = [dict(zip(names, bits)) for bits in
            [[(k >> (len(names) - 1 - j)) & 1 == 1 for j in range(len(names))] for k in range(2 ** len(names))]]
    t = sum(ev(e, env) for env in rows)
    errors = {"counted_false_rows": i_(len(rows) - t)}
    if has_imp(e):
        errors["implication_as_conjunction"] = i_(sum(ev(e, env, True) for env in rows))
    v = ", ".join(names)
    return dict(
        ru=f"Сколько строк таблицы истинности выражения {show(e)} дают значение «истина» "
           f"(переменные {v})?",
        kk=f"{show(e)} өрнегінің ақиқат кестесіндегі неше жол «ақиқат» мәнін береді "
           f"(айнымалылар {v})?",
        ans=i_(t),
        errors=errors)


def div_mod(rng):
    kind = pick(rng, ["div", "mod", "neg_div", "neg_mod"])
    b = rng.randint(3, 9)
    a = rng.randint(2, 30) * b + rng.randint(1, b - 1)       # не делится нацело
    if kind == "div":
        expr, ans = f"{a} // {b}", a // b
        errors = {"mod_div_confused": i_(a % b), "rounded_not_floored": i_(round(a / b))}
    elif kind == "mod":
        expr, ans = f"{a} % {b}", a % b
        errors = {"mod_div_confused": i_(a // b)}
    elif kind == "neg_div":
        expr, ans = f"−{a} // {b}", (-a) // b
        errors = {"truncated_toward_zero": i_(-(a // b))}
    else:
        expr, ans = f"−{a} % {b}", (-a) % b
        errors = {"negative_remainder": i_(-(a % b))}
    return dict(
        ru=f"Вычислите значение выражения {expr} на языке Python.",
        kk=f"Python тілінде {expr} өрнегінің мәнін есептеңіз.",
        ans=i_(ans),
        errors=errors)


TOPICS = [  # (уровень, тема, генератор)
    (SCHOOL, "перевод из двоичной системы в десятичную", bin_to_dec),
    (SCHOOL, "перевод из десятичной системы в двоичную", dec_to_bin),
    (SCHOOL, "перевод из шестнадцатеричной системы в десятичную", hex_to_dec),
    (SCHOOL, "перевод из десятичной системы в восьмеричную", dec_to_oct),
    (SCHOOL, "перевод из восьмеричной и шестнадцатеричной системы в двоичную", oct_hex_to_bin),
    (SCHOOL, "сложение двоичных чисел", bin_add),
    (SCHOOL, "количество единиц в двоичной записи числа", ones_count),
    (SCHOOL, "единицы измерения информации", info_units),
    (SCHOOL, "алфавитный подход к измерению информации", alphabet),
    (SCHOOL, "таблица истинности логического выражения", truth_table),
    (SCHOOL, "целочисленное деление и остаток", div_mod),
]
GENERATORS = {topic: gen for _, topic, gen in TOPICS}


def build(seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    rows, nid = [], ID_START
    for level, topic, gen in TOPICS:
        seen = set()
        langs = ["ru", "kk"] * PER_LANG
        rng.shuffle(langs)
        for lang in langs:
            for _ in range(500):
                t = gen(rng)
                errs = {e: v for e, v in t["errors"].items()
                        if v is not None and v != t["ans"] and v not in ("0", "−0")}
                if t[lang] not in seen and errs and t["ans"] not in ("0", "−0"):
                    break
            else:
                raise RuntimeError(f"не удалось сгенерировать задачу: {topic}")
            seen.add(t[lang])
            if rng.random() < P_CORRECT:
                student, etype = t["ans"], ""
            else:
                etype = pick(rng, sorted(errs))
                student = errs[etype]
            rows.append({
                "id": nid, "subject": COURSE["subject"], "level": level, "topic": topic,
                "language": lang, "task": t[lang], "correct_answer": t["ans"],
                "student_answer": student, "is_correct": "true" if student == t["ans"] else "false",
                "error_type": etype, "ref_diagnosis": "", "ref_hints": "", "ref_check": "",
            })
            nid += 1
    return rows


def write(rows: list[dict], path: Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    rows = build()
    out = HERE / "tasks.csv"
    write(rows, out)
    n_ok = sum(r["is_correct"] == "true" for r in rows)
    print(f"{len(rows)} задач, тем {len(TOPICS)}, верных ответов ученика {n_ok} -> {out}")


if __name__ == "__main__":
    main()
