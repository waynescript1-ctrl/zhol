"""Пакет «Системы счисления и логика»: валидатор, независимый пересчёт каждого ответа
(int(x, base), format, itertools.product), детерминизм генератора и план сборки."""

from __future__ import annotations

import csv
import io
import itertools
import math
import re
from collections import Counter
from contextlib import redirect_stdout
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from scripts import course as C

ROOT = Path(__file__).resolve().parents[1]
NUMSYS = ROOT / "courses" / "numsys"
ELEC = ROOT / "courses" / "electricity"
BASES = {"₂": 2, "₈": 8, "₁₀": 10, "₁₆": 16}
KK_TERMS = ("санау жүйесі", "екілік", "сегіздік", "он алтылық", "бит", "байт",
            "ақпараттық көлемі", "ақиқат кестесі")


def rows_of(folder: Path = NUMSYS) -> list[dict]:
    with open(folder / "tasks.csv", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def ans(x) -> str:
    """Число -> строка ответа: десятичная запятая, минус «−», без хвостовых нулей."""
    d = Decimal(str(x)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP).normalize()
    s = format(d, "f")
    return s.replace(".", ",").replace("-", "−")


def based(task: str) -> list[tuple[str, int]]:
    return [(m.group(1), BASES[m.group(2)]) for m in re.finditer(r"([0-9A-F]+)(₁₆|₁₀|₈|₂)", task)]


def ints(task: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", task)]


# ---------------------------------------------------------------- решатели по темам
# каждый: task -> (верный ответ, {error_type: ответ с этой ошибкой})


def s_bin_to_dec(t):
    (s, b), = based(t)
    assert b == 2
    return str(int(s, 2)), {"digits_reversed": str(int(s[::-1], 2)),
                            "positions_from_one": str(int(s + "0", 2))}


def s_dec_to_bin(t):
    n = ints(t)[0]
    b = format(n, "b")
    return b, {"remainders_not_reversed": str(int(b[::-1])),
               "zero_remainders_skipped": "1" * bin(n).count("1")}


def s_hex_to_dec(t):
    (s, b), = based(t)
    assert b == 16
    return str(int(s, 16)), {"digits_reversed": str(int(s[::-1], 16)),
                             "weights_of_ten": str(sum(int(ch, 16) * 10 ** k
                                                       for k, ch in enumerate(s[::-1])))}


def s_dec_to_oct(t):
    n = ints(t)[0]
    o = format(n, "o")
    return o, {"remainders_not_reversed": str(int(o[::-1]))}


def s_oct_hex_to_bin(t):
    (s, b), = based(t)
    assert b in (8, 16)
    return format(int(s, b), "b"), {
        "group_not_padded": "".join(format(int(ch, 16), "b") for ch in s),
        "tetrads_for_octal": str(int("".join(format(int(ch, 8), "04b") for ch in s))) if b == 8 else None,
    }


def s_bin_add(t):
    (a, _), (b, _) = based(t)
    return format(int(a, 2) + int(b, 2), "b"), {
        "carry_forgotten": format(int(a, 2) ^ int(b, 2), "b"),
        "added_as_decimal": str(int(a) + int(b)),
    }


def s_ones(t):
    n = ints(t)[0]
    b = format(n, "b")
    return str(b.count("1")), {"counted_zeros": str(b.count("0")), "counted_all_digits": str(n.bit_length())}


UNIT_BITS = {"бит": 1, "байт": 8, "Кбайт": 8 * 1024, "Мбайт": 8 * 1024 * 1024}


def s_units(t):
    m = re.search(r"(\d+) (Мбайт|Кбайт|байт|бит)\b", t)
    x, src = int(m.group(1)), m.group(2)
    dst = re.search(r"(?:Сколько это|Бұл неше) (Мбайт|Кбайт|байт|бит)\?", t).group(1)
    bits = x * UNIT_BITS[src]
    right = bits / UNIT_BITS[dst]
    errs = {}
    if (src, dst) == ("Кбайт", "бит"):
        errs = {"kilo_as_1000": ans(x * 1000 * 8), "bytes_not_to_bits": ans(x * 1024)}
    elif (src, dst) == ("Мбайт", "Кбайт"):
        errs = {"kilo_as_1000": ans(x * 1000)}
    elif (src, dst) == ("бит", "Кбайт"):
        errs = {"bits_not_to_bytes": ans(x / 1024), "kilo_as_1000": ans(x / 8 / 1000)}
    return ans(right), errs


def s_alphabet(t):
    if "2^i" in t:
        N = ints(t)[0]
        return ans(math.log2(N)), {"power_as_product": ans(N / 2)}
    if "минимально" in t or "ең аз" in t:
        N, K = ints(t)[:2]
        i = (N - 1).bit_length()                 # наименьшее i, при котором 2^i ≥ N
        assert 2 ** i >= N > 2 ** (i - 1)
        return ans(K * i / 8), {"log_rounded_down": ans(K * (i - 1) / 8), "bits_not_to_bytes": ans(K * i)}
    i = ints(t)[0]
    return ans(2 ** i), {"power_as_product": ans(2 * i), "max_code_not_count": ans(2 ** i - 1)}


def truth_count(expr: str, names: list[str], imp: str) -> int:
    py = re.sub(r"¬([A-Z])", r"(not \1)", expr).replace("∧", " and ").replace("∨", " or ")
    py = py.replace("→", imp)
    return sum(bool(eval(py, {}, dict(zip(names, vals))))       # noqa: S307 — своё выражение из CSV
               for vals in itertools.product([False, True], repeat=len(names)))


def s_truth(t):
    m = re.search(r"выражения (.+) дают", t) or re.search(r"^(.+) өрнегінің", t)
    expr = m.group(1)
    names = re.search(r"\((?:переменные|айнымалылар) ([A-Z, ]+)\)", t).group(1).split(", ")
    assert set(re.findall(r"[A-Z]", expr)) == set(names)
    n = truth_count(expr, names, " <= ")       # для bool: x <= y — это x → y
    errs = {"counted_false_rows": str(2 ** len(names) - n)}
    if "→" in expr:
        errs["implication_as_conjunction"] = str(truth_count(expr, names, " and "))
    return str(n), errs


def s_divmod(t):
    m = re.search(r"(−?)(\d+) (//|%) (\d+)", t)
    a = -int(m.group(2)) if m.group(1) else int(m.group(2))
    op, b = m.group(3), int(m.group(4))
    q, r = divmod(a, b)                          # Python: деление с округлением вниз
    if op == "//" and a > 0:
        return ans(q), {"mod_div_confused": ans(r), "rounded_not_floored": ans(round(a / b))}
    if op == "%" and a > 0:
        return ans(r), {"mod_div_confused": ans(q)}
    if op == "//":
        return ans(q), {"truncated_toward_zero": ans(int(a / b))}
    return ans(r), {"negative_remainder": ans(math.fmod(a, b))}


SOLVE = {
    "перевод из двоичной системы в десятичную": s_bin_to_dec,
    "перевод из десятичной системы в двоичную": s_dec_to_bin,
    "перевод из шестнадцатеричной системы в десятичную": s_hex_to_dec,
    "перевод из десятичной системы в восьмеричную": s_dec_to_oct,
    "перевод из восьмеричной и шестнадцатеричной системы в двоичную": s_oct_hex_to_bin,
    "сложение двоичных чисел": s_bin_add,
    "количество единиц в двоичной записи числа": s_ones,
    "единицы измерения информации": s_units,
    "алфавитный подход к измерению информации": s_alphabet,
    "таблица истинности логического выражения": s_truth,
    "целочисленное деление и остаток": s_divmod,
}


# ---------------------------------------------------------------- тесты


def test_numsys_is_valid_and_balanced():
    c = C.validate(NUMSYS)              # со сверкой tasks.csv с gen.py
    assert c.ok, c.errors
    assert not c.warnings, c.warnings
    s = c.stats
    assert 120 <= s["tasks"] <= 160
    assert s["ru"] == s["kk"] == s["tasks"] // 2
    course = C.load_course(NUMSYS)
    assert course["subject"] == "informatics"
    assert s["topics"] == len(course["topics"])
    assert "школьной программе" in course["source"]["license"]
    assert course["id_start"] == 71001


def test_ids_do_not_overlap_other_packs_and_data():
    ids = [int(r["id"]) for r in rows_of()]
    assert ids == list(range(71001, 71001 + len(ids)))
    assert not set(map(str, ids)) & C.known_ids()
    assert not set(map(str, ids)) & {r["id"] for r in rows_of(ELEC)}


def test_answers_recomputed_independently():
    rows = rows_of()
    assert {x["topic"] for x in rows} == set(SOLVE)
    for x in rows:
        right, errs = SOLVE[x["topic"]](x["task"])
        assert right == x["correct_answer"], (x["id"], x["task"], right)
        if x["is_correct"] == "true":
            assert x["student_answer"] == x["correct_answer"] and not x["error_type"]
        else:
            assert errs.get(x["error_type"]) is not None, (x["id"], x["error_type"])
            assert errs[x["error_type"]] == x["student_answer"], (x["id"], x["error_type"])
            assert x["student_answer"] != x["correct_answer"]


def test_typical_errors_are_present():
    kinds = Counter(r["error_type"] for r in rows_of() if r["error_type"])
    for e in ("digits_reversed", "remainders_not_reversed", "kilo_as_1000", "carry_forgotten",
              "implication_as_conjunction"):
        assert kinds[e] >= 1, e
    assert sum(r["is_correct"] == "true" for r in rows_of()) >= 10


def test_kazakh_terms_match_school_vocabulary():
    kk = " ".join(r["task"] for r in rows_of() if r["language"] == "kk")
    for term in KK_TERMS:
        assert term in kk, term
    # те же обороты, что в казахских задачах по информатике в data/train.csv
    with open(ROOT / "data" / "train.csv", encoding="utf-8") as fh:
        train = " ".join(r["task"] for r in csv.DictReader(fh)
                         if r["language"] == "kk" and r["subject"] == "informatics")
    for phrase in ("он алтылық санын ондық санау жүйесіне аударыңыз", "ақиқат кестесіндегі неше жол",
                   "Әліпбиде", "мүмкін болатын ең аз", "символдан тұратын хабарламаның"):
        assert phrase in train and phrase in kk, phrase


def test_generator_is_deterministic():
    a, b = C.run_generator(NUMSYS, C.load_course(NUMSYS)), C.run_generator(NUMSYS, C.load_course(NUMSYS))
    assert a == b and len(a) == len(rows_of())


def test_dry_run_build_plan():
    out = io.StringIO()
    with redirect_stdout(out):
        assert C.main(["build", str(NUMSYS), "--dry-run"]) == 0
    text = out.getvalue()
    for name in C.STEPS:
        assert re.search(rf"\d+\. {name}\b", text), name
    assert "courses/numsys" in text.replace("\\", "/")
