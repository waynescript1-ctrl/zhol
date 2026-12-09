"""Пакет «Количество вещества и расчёты по уравнениям»: валидатор, независимый пересчёт каждого
ответа (свой разбор формулы -> M, свой разбор уравнения, точная арифметика Fraction), типичные
ошибки, казахская терминология, детерминизм генератора и план сборки."""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from contextlib import redirect_stdout
from decimal import ROUND_HALF_UP, Decimal, getcontext
from fractions import Fraction
from pathlib import Path

from scripts import course as C

getcontext().prec = 60
ROOT = Path(__file__).resolve().parents[1]
STOICH = ROOT / "courses" / "stoich"
OTHER = [ROOT / "courses" / "electricity", ROOT / "courses" / "numsys"]

# школьные округлённые атомные массы (своя копия таблицы из ТЗ)
TAR = {"H": 1, "C": 12, "N": 14, "O": 16, "Na": 23, "Mg": 24, "Al": 27, "S": 32, "Cl": Fraction(71, 2),
       "K": 39, "Ca": 40, "Fe": 56, "Cu": 64, "Zn": 65}
TAR = {k: Fraction(v) for k, v in TAR.items()}
NA, VM = Fraction("6.02"), Fraction("22.4")
SUBS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
KK_TERMS = ("молярлық масса", "зат мөлшер", "массалық үлес", "қалыпты жағдай", "реакция теңдеуі",
            "артық", "жетіспейтін", "шығым")
RU_TERMS = ("молярную массу", "количество вещества", "массовую долю", "н. у.", "уравнение реакции",
            "избытке", "недостатке", "выход продукта")


def rows_of(folder: Path = STOICH) -> list[dict]:
    with open(folder / "tasks.csv", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------- свой разбор формулы


def atoms(formula: str) -> list[str]:
    """Формула -> плоский список атомов (скобки раскрываются подстановкой)."""
    tokens = re.findall(r"[A-Z][a-z]?|\(|\)|[₀-₉]+", formula)
    assert "".join(tokens) == formula, formula
    out: list[list[str]] = [[]]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        nxt = tokens[i + 1].translate(SUBS) if i + 1 < len(tokens) and tokens[i + 1][0] in "₀₁₂₃₄₅₆₇₈₉" else None
        if tok == "(":
            out.append([])
        elif tok == ")":
            grp = out.pop()
            out[-1] += grp * (int(nxt) if nxt else 1)
        elif tok[0] not in "₀₁₂₃₄₅₆₇₈₉":
            out[-1] += [tok] * (int(nxt) if nxt else 1)
        i += 1
    return out[0]


def M(f: str) -> Fraction:
    return sum(TAR[a] for a in atoms(f))


def first_ar(f: str) -> Fraction:
    return TAR[re.match(r"[A-Z][a-z]?", f).group(0)]


def distinct_sum(f: str) -> Fraction:
    return sum(TAR[a] for a in dict.fromkeys(atoms(f)))


# ---------------------------------------------------------------- число, округление, уравнение


def fr(s: str) -> Fraction:
    return Fraction(s.replace(",", "."))


def R(x, nd: int) -> str:
    x = Fraction(x)
    d = (Decimal(x.numerator) / Decimal(x.denominator)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",").replace("-", "−")


ND_WORDS = {"до целых": 0, "бүтін санға дейін": 0, "до десятых": 1, "ондыққа дейін": 1,
            "до сотых": 2, "жүздікке дейін": 2}


def nd_of(task: str) -> int:
    found = {v for k, v in ND_WORDS.items() if k in task}
    assert len(found) == 1, task
    return found.pop()


def equation(task: str):
    s = re.search(r"(?:Уравнение реакции|Реакция теңдеуі): ([^.]+)\.", task).group(1)
    left, right = s.split(" → ")

    def side(part):
        out = []
        for term in part.split(" + "):
            m = re.match(r"(\d*)(\S+)$", term)
            out.append((int(m.group(1) or 1), m.group(2)))
        return out

    return side(left), side(right)


def coef(side, f):
    return next(c for c, g in side if g == f)


def listed_ar(task: str) -> dict[str, Fraction]:
    found = re.search(r"(?:Атомные массы|Атомдық массалар): ([^.]*?)\.(?: |$)", task)
    if not found:                     # условия без формул с индексами (растворы, сосуд) таблицу не приводят
        return {}
    body = found.group(1)
    return {e: fr(v) for e, v in re.findall(r"([A-Z][a-z]?) ([0-9]+(?:,[0-9]+)?)", body)}


# ---------------------------------------------------------------- решатели по темам
# каждый: (task, lang) -> (верный ответ, {error_type: ответ с этой ошибкой})


def pat(t: str, lang: str, ru: str, kk: str):
    m = re.search(ru if lang == "ru" else kk, t)
    assert m, (lang, t)
    return m.groups()


def s_molar(t, lang):
    (f,) = pat(t, lang, r"вещества (\S+) \(г/моль\)", r"^(\S+) затының")
    errs = {"index_ignored": R(distinct_sum(f), 1), "atomic_mass_instead_of_molar": R(first_ar(f), 1)}
    m = re.search(r"\(([^)]+)\)([₀-₉]+)$", f)
    if m:
        inner, k = m.group(1), int(m.group(2).translate(SUBS))
        last = TAR[atoms(inner)[-1]]
        errs["parenthesis_index_ignored"] = R(M(f) - (k - 1) * (M(inner) - last), 1)
    return R(M(f), 1), errs


def s_amount(t, lang):
    if "(в молях)" in t or "зат мөлшерін" in t:
        (m,) = pat(t, lang, r"масса ([0-9,]+) г\.", r"^Массасы ([0-9,]+) г")
        (f,) = pat(t, lang, r"вещества (\S+) \(в молях\)", r"г (\S+) затының зат мөлшерін")
        m = fr(m)
        return R(m / M(f), 2), {"swapped_m_M": R(M(f) / m, 2), "m_times_M": R(m * M(f), 2),
                                "atomic_mass_instead_of_molar": R(m / first_ar(f), 2)}
    n, f = pat(t, lang, r"Какова масса ([0-9,]+) моль (\S+)\?", r"^([0-9,]+) моль (\S+) затының массасы")
    n = fr(n)
    return R(n * M(f), 1), {"divided_instead_of_multiplied": R(n / M(f), 1),
                            "atomic_mass_instead_of_molar": R(n * first_ar(f), 1)}


def s_particles(t, lang):
    if "атомов" in t or "атомы" in t:
        if lang == "ru":
            el, m, f = pat(t, lang, r"Сколько атомов (\S+) содержится в ([0-9,]+) г (\S+)\?", "")
        else:
            m, f, el = pat(t, lang, "", r"^([0-9,]+) г (\S+) затының құрамында неше (\S+) атомы бар")
        m = fr(m)
        k = atoms(f).count(el)
        n = m / M(f)
        return R(n * k * NA, 2), {"molecules_not_atoms": R(n * NA, 2), "forgot_avogadro": R(n * k, 2),
                                  "swapped_m_M": R(M(f) / m * k * NA, 2)}
    m, f = pat(t, lang, r"содержится в ([0-9,]+) г (\S+)\?", r"^([0-9,]+) г (\S+) затының құрамында неше молекула")
    m = fr(m)
    n = m / M(f)
    return R(n * NA, 2), {"forgot_avogadro": R(n, 2), "mass_instead_of_amount": R(m * NA, 2),
                          "swapped_m_M": R(M(f) / m * NA, 2),
                          "atomic_mass_instead_of_molar": R(m / first_ar(f) * NA, 2)}


def s_gas_volume(t, lang):
    if "Сосуд" in t or "Ыдыста" in t:
        n1, g, n2, liq = pat(t, lang, r"содержит ([0-9,]+) моль (\S+) и ([0-9,]+) моль (\S+) \(",
                             r"^Ыдыста ([0-9,]+) моль (\S+) және ([0-9,]+) моль (\S+) \(")
        assert re.search(r"\((жидкость|твёрдое вещество|сұйықтық|қатты зат)\)", t)
        n1, n2 = fr(n1), fr(n2)
        return R(n1 * VM, 1), {"volume_for_non_gas": R((n1 + n2) * VM, 1), "forgot_Vm": R(n1, 1)}
    if "занимают" in t or "көлем алады" in t:
        m, f = pat(t, lang, r"занимают ([0-9,]+) г газа (\S+)\?", r"^([0-9,]+) г (\S+) газы қалыпты")
        m = fr(m)
        return R(m / M(f) * VM, 1), {"forgot_molar_mass": R(m * VM, 1), "swapped_m_M": R(M(f) / m * VM, 1),
                                     "atomic_mass_instead_of_molar": R(m / first_ar(f) * VM, 1)}
    V, f = pat(t, lang, r"Какую массу имеют ([0-9,]+) л газа (\S+) \(н\. у\.\)",
               r"Қалыпты жағдайда ([0-9,]+) л (\S+) газының")
    V = fr(V)
    return R(V / VM * M(f), 1), {"volume_not_divided_by_Vm": R(V * M(f), 1), "swapped_V_Vm": R(VM / V * M(f), 1),
                                 "atomic_mass_instead_of_molar": R(V / VM * first_ar(f), 1)}


def s_mass_fraction(t, lang):
    if lang == "ru":
        el, f = pat(t, lang, r"элемента (\S+) в веществе (\S+) \(", "")
    else:
        f, el = pat(t, lang, "", r"^(\S+) затындағы (\S+) элементінің")
    a = atoms(f)
    part = TAR[el] * a.count(el)
    mm = M(f)
    errs = {"percent_not_multiplied": R(part / mm, 3)}
    if mm != part:
        errs["ratio_to_rest"] = R(part / (mm - part) * 100, 1)
    if a.count(el) > 1:
        errs["index_ignored"] = R(TAR[el] / mm * 100, 1)
    others = [x for x in dict.fromkeys(a) if x != el]
    if others:
        errs["other_element_taken"] = R(TAR[others[0]] * a.count(others[0]) / mm * 100, 1)
    return R(part / mm * 100, 1), errs


def s_solution(t, lang):
    if "растворили" in t or "ерітілді" in t:
        w, s = [fr(x) for x in pat(t, lang, r"В ([0-9,]+) г воды растворили ([0-9,]+) г", r"^([0-9,]+) г суда ([0-9,]+) г")]
        return R(s / (s + w) * 100, 1), {"ratio_to_water": R(s / w * 100, 1), "percent_not_multiplied": R(s / (s + w), 3),
                                         "water_share_taken": R(w / (s + w) * 100, 1)}
    if "воды нужно добавить" in t or "су қосу керек" in t:
        if lang == "ru":
            s, wp = [fr(x) for x in pat(t, lang, r"добавить к ([0-9,]+) г \S+, чтобы получить раствор с массовой долей ([0-9,]+) %", "")]
        else:
            s, wp = [fr(x) for x in pat(t, lang, "", r"^([0-9,]+) г \S+ затынан массалық үлесі ([0-9,]+) %")]
        mp = s * 100 / wp
        return R(mp - s, 1), {"solution_mass_not_water": R(mp, 1), "percent_misused": R(s * (100 - wp) / 100, 1)}
    if lang == "ru":
        mp, wp = [fr(x) for x in pat(t, lang, r"содержится в ([0-9,]+) г раствора с массовой долей ([0-9,]+) %", "")]
    else:
        wp, mp = [fr(x) for x in pat(t, lang, "", r"^Массалық үлесі ([0-9,]+) % болатын ([0-9,]+) г ерітіндіде")]
    ans = mp * wp / 100
    return R(ans, 1), {"percent_not_divided": R(mp * wp, 1), "water_mass_taken": R(mp - ans, 1),
                       "percent_as_grams": R(wp, 1)}


def s_eq_mass(t, lang):
    left, right = equation(t)
    if lang == "ru":
        fb, m, fa = pat(t, lang, r"Сколько граммов (\S+) образуется из ([0-9,]+) г (\S+)\?", "")
    else:
        m, fa, fb = pat(t, lang, "", r"([0-9,]+) г (\S+) затынан неше грамм (\S+) түзіледі\?")
    m = fr(m)
    ca, cb = coef(left, fa), coef(right, fb)
    nA = m / M(fa)
    nB = nA * cb / ca
    return R(nB * M(fb), 1), {
        "coefficient_ignored": R(nA * M(fb), 1), "coefficient_inverted": R(nA * Fraction(ca, cb) * M(fb), 1),
        "atomic_mass_instead_of_molar": R(nB * first_ar(fb), 1), "moles_not_converted_to_mass": R(nB, 1),
        "swapped_m_M": R(M(fa) / m * cb / ca * M(fb), 1)}


def s_eq_volume(t, lang):
    left, right = equation(t)
    if "Сколько граммов" in t or "неше грамм" in t:
        if lang == "ru":
            fa, V, fb = pat(t, lang, r"Сколько граммов (\S+) потребуется, чтобы получить ([0-9,]+) л (\S+) \(н\. у\.\)", "")
        else:
            V, fb, fa = pat(t, lang, "", r"Қалыпты жағдайда ([0-9,]+) л (\S+) газын алу үшін неше грамм (\S+) қажет")
        V = fr(V)
        ca, cb = coef(left, fa), coef(right, fb)
        nB = V / VM
        return R(nB * ca / cb * M(fa), 1), {
            "coefficient_ignored": R(nB * M(fa), 1), "coefficient_inverted": R(nB * Fraction(cb, ca) * M(fa), 1),
            "volume_not_divided_by_Vm": R(V * ca / cb * M(fa), 1), "gas_mass_instead_of_reactant": R(nB * M(fb), 1)}
    if lang == "ru":
        fb, m, fa = pat(t, lang, r"Какой объём газа (\S+) \(н\. у\.\) образуется из ([0-9,]+) г (\S+)\?", "")
    else:
        m, fa, fb = pat(t, lang, "", r"([0-9,]+) г (\S+) затынан қалыпты жағдайда қанша литр (\S+) газы")
    m = fr(m)
    ca, cb = coef(left, fa), coef(right, fb)
    nA = m / M(fa)
    nB = nA * cb / ca
    return R(nB * VM, 1), {
        "coefficient_ignored": R(nA * VM, 1), "coefficient_inverted": R(nA * Fraction(ca, cb) * VM, 1),
        "molar_mass_instead_of_molar_volume": R(nB * M(fb), 1), "swapped_m_M": R(M(fa) / m * cb / ca * VM, 1)}


def s_excess(t, lang):
    left, right = equation(t)
    if lang == "ru":
        mA, fa, mB, fb = pat(t, lang, r"взяли ([0-9,]+) г (\S+) и ([0-9,]+) г (\S+)\.", "")
    else:
        mA, fa, mB, fb = pat(t, lang, "", r"Реакцияға ([0-9,]+) г (\S+) және ([0-9,]+) г (\S+) алынды\.")
    mA, mB = fr(mA), fr(mB)
    ca, cb = coef(left, fa), coef(left, fb)
    nA, nB = mA / M(fa), mB / M(fb)
    assert nA / ca != nB / cb                                   # избыток определён однозначно
    lim = (ca, fa, mA, nA) if nA / ca < nB / cb else (cb, fb, mB, nB)
    exc = (cb, fb, mB, nB) if lim[1] == fa else (ca, fa, mA, nA)
    if "избытке" in t or "артық алынған" in t:
        consumed = lim[3] / lim[0] * exc[0] * M(exc[1])
        return R(exc[2] - consumed, 1), {
            "consumed_not_left": R(consumed, 1), "initial_mass_of_excess": R(exc[2], 1),
            "coefficient_ignored": R(exc[2] - lim[3] * M(exc[1]), 1)}
    if lang == "ru":
        (fp,) = pat(t, lang, r"Сколько граммов (\S+) образуется\?", "")
    else:
        (fp,) = pat(t, lang, "", r"Неше грамм (\S+) түзіледі\?")
    cp = coef(right, fp)

    def prod(n, c):
        return n / c * cp * M(fp)

    by_mass = (ca, nA) if mA < mB else (cb, nB)
    by_mole = (ca, nA) if nA < nB else (cb, nB)
    return R(prod(lim[3], lim[0]), 1), {
        "used_excess": R(prod(exc[3], exc[0]), 1), "limiting_by_mass": R(prod(by_mass[1], by_mass[0]), 1),
        "limiting_by_moles_ignoring_coefficients": R(prod(by_mole[1], by_mole[0]), 1),
        "coefficient_ignored": R(lim[3] * M(fp), 1)}


def s_yield(t, lang):
    left, right = equation(t)
    if "Выход продукта" in t or re.search(r"шығымы [0-9,]+ %\.", t):     # дан выход, ищем массу
        if lang == "ru":
            fb, eta, _, m, fa = pat(t, lang, r"Выход продукта (\S+) равен ([0-9,]+) %\. Сколько граммов (\S+) получится из ([0-9,]+) г (\S+)\?", "")
        else:
            fb, eta, m, fa, _ = pat(t, lang, "", r"(\S+) өнімінің шығымы ([0-9,]+) %\. ([0-9,]+) г (\S+) затынан неше грамм (\S+) алынады")
        m, eta = fr(m), fr(eta)
        ca, cb = coef(left, fa), coef(right, fb)
        nA = m / M(fa)
        theor = nA * cb / ca * M(fb)
        return R(theor * eta / 100, 1), {
            "yield_not_applied": R(theor, 1), "divided_by_yield": R(theor / eta * 100, 1),
            "percent_not_divided": R(theor * eta, 1), "coefficient_ignored": R(nA * M(fb) * eta / 100, 1)}
    if lang == "ru":                                                         # даны массы, ищем выход
        m, fa, p, fb = pat(t, lang, r"Из ([0-9,]+) г (\S+) получили ([0-9,]+) г (\S+)\.", "")
    else:
        m, fa, p, fb = pat(t, lang, "", r"([0-9,]+) г (\S+) затынан ([0-9,]+) г (\S+) алынды\.")
    m, p = fr(m), fr(p)
    ca, cb = coef(left, fa), coef(right, fb)
    nA = m / M(fa)
    theor = nA * cb / ca * M(fb)
    return R(p / theor * 100, 1), {
        "percent_not_multiplied": R(p / theor, 3), "yield_inverted": R(theor / p * 100, 1),
        "coefficient_ignored": R(p / (nA * M(fb)) * 100, 1)}


SOLVE = {
    "молярная масса по формуле": s_molar,
    "количество вещества и масса": s_amount,
    "число частиц": s_particles,
    "объём газа при нормальных условиях": s_gas_volume,
    "массовая доля элемента в веществе": s_mass_fraction,
    "массовая доля вещества в растворе": s_solution,
    "масса продукта по уравнению реакции": s_eq_mass,
    "объём газа по уравнению реакции": s_eq_volume,
    "избыток и недостаток": s_excess,
    "выход продукта реакции": s_yield,
}


# ---------------------------------------------------------------- тесты


def test_stoich_is_valid_and_balanced():
    c = C.validate(STOICH)              # со сверкой tasks.csv с gen.py
    assert c.ok, c.errors
    assert not c.warnings, c.warnings
    s = c.stats
    assert 120 <= s["tasks"] <= 150
    assert s["ru"] == s["kk"] == s["tasks"] // 2
    course = C.load_course(STOICH)
    assert course["subject"] == "chemistry"
    assert s["topics"] == len(course["topics"])
    assert "школьной программе" in course["source"]["license"]
    assert course["id_start"] == 72001
    assert course["seed"] == 20261230


def test_ids_do_not_overlap_other_packs_and_data():
    ids = [int(r["id"]) for r in rows_of()]
    assert ids == list(range(72001, 72001 + len(ids)))
    assert not set(map(str, ids)) & C.known_ids()
    for other in OTHER:
        assert not set(map(str, ids)) & {r["id"] for r in rows_of(other)}


def test_formula_parser_known_values():
    assert M("H₂O") == 18 and M("CO₂") == 44 and M("NaCl") == Fraction(117, 2)
    assert M("Ca(OH)₂") == 74 and M("Al₂(SO₄)₃") == 342 and M("C₂H₅OH") == 46
    assert M("Fe(NO₃)₃") == 242 and M("Mg₃N₂") == 100


def test_equations_are_balanced_and_have_explicit_coefficients():
    seen = set()
    for r in rows_of():
        if r["topic"] not in ("масса продукта по уравнению реакции", "объём газа по уравнению реакции",
                              "избыток и недостаток", "выход продукта реакции"):
            continue
        left, right = equation(r["task"])
        seen.add((tuple(left), tuple(right)))
        tot = []
        for side in (left, right):
            c = Counter()
            for k, f in side:
                for a in atoms(f):
                    c[a] += k
            tot.append(c)
        assert tot[0] == tot[1], r["task"]
        elems = {a for _, f in left + right for a in atoms(f)}
        assert set(listed_ar(r["task"])) == elems, r["task"]
    assert len(seen) >= 12


def test_listed_atomic_masses_are_the_school_table():
    for r in rows_of():
        for e, v in listed_ar(r["task"]).items():
            assert TAR[e] == v, (r["id"], e)
    assert "Cl 35,5" in " ".join(r["task"] for r in rows_of())


def test_answers_recomputed_independently():
    rows = rows_of()
    assert {x["topic"] for x in rows} == set(SOLVE)
    for x in rows:
        right, errs = SOLVE[x["topic"]](x["task"], x["language"])
        assert right == x["correct_answer"], (x["id"], x["task"], right)
        if x["is_correct"] == "true":
            assert x["student_answer"] == x["correct_answer"] and not x["error_type"]
        else:
            assert errs.get(x["error_type"]) is not None, (x["id"], x["error_type"])
            assert errs[x["error_type"]] == x["student_answer"], (x["id"], x["error_type"])
            assert x["student_answer"] != x["correct_answer"]


def test_rounding_is_stated_and_obeyed():
    for x in rows_of():
        nd = nd_of(x["task"])
        frac = x["correct_answer"].split(",")[1] if "," in x["correct_answer"] else ""
        assert len(frac) <= nd, (x["id"], x["correct_answer"], nd)


def test_typical_errors_are_present():
    kinds = Counter(r["error_type"] for r in rows_of() if r["error_type"])
    for e in ("coefficient_ignored", "atomic_mass_instead_of_molar", "swapped_m_M", "percent_not_multiplied",
              "volume_for_non_gas", "used_excess", "yield_not_applied", "index_ignored"):
        assert kinds[e] >= 1, e
    assert len(kinds) >= 25
    assert sum(r["is_correct"] == "true" for r in rows_of()) >= 10
    assert all(r["error_type"] for r in rows_of() if r["is_correct"] == "false")


def test_every_topic_mixes_languages_and_has_enough_tasks():
    per = Counter((r["topic"], r["language"]) for r in rows_of())
    for topic in SOLVE:
        assert per[(topic, "ru")] == per[(topic, "kk")] >= 6, topic


def test_task_variety_inside_topics():
    """В каждой теме и в каждом языке встречаются все виды условий."""
    kinds = {
        "число частиц": [("атомов", "атомы"), ("молекул", "молекула")],
        "объём газа при нормальных условиях": [("Сосуд", "Ыдыста"), ("Какую массу", "массасы қандай"),
                                               ("занимают", "көлем алады")],
        "массовая доля вещества в растворе": [("растворили", "ерітілді"), ("воды нужно добавить", "су қосу керек"),
                                              ("раствора с массовой", "ерітіндіде")],
        "объём газа по уравнению реакции": [("Какой объём газа", "қанша литр"), ("потребуется", "қажет")],
        "избыток и недостаток": [("избытке, останется", "артық алынған"), ("образуется", "түзіледі")],
        "выход продукта реакции": [("получили", "алынды"), ("Выход продукта", "шығымы")],
        "количество вещества и масса": [("в молях", "зат мөлшерін"), ("Какова масса", "массасы қандай")],
    }
    rows = rows_of()
    for topic, pairs in kinds.items():
        for i, lang in enumerate(("ru", "kk")):
            txt = [r["task"] for r in rows if r["topic"] == topic and r["language"] == lang]
            for p in pairs:
                assert any(p[i] in t for t in txt), (topic, lang, p[i])


def test_kazakh_terms_match_school_vocabulary():
    kk = " ".join(r["task"] for r in rows_of() if r["language"] == "kk").lower()
    for term in KK_TERMS:
        assert term in kk, term
    ru = " ".join(r["task"] for r in rows_of() if r["language"] == "ru").lower()
    for term in RU_TERMS:
        assert term in ru, term
    # те же обороты, что в казахских задачах по химии в data/train.csv
    with open(ROOT / "data" / "train.csv", encoding="utf-8") as fh:
        train = " ".join(r["task"] for r in csv.DictReader(fh) if r["language"] == "kk" and r["subject"] == "chemistry")
    for phrase in ("массалық үлес", "молярлық масса", "Жауабын граммен, ондыққа дейін дөңгелектеңіз",
                   "Жауабын литрмен, ондыққа дейін дөңгелектеңіз", "түзіледі", "г/моль", "N_A = 6,02·10²³ моль⁻¹"):
        assert phrase in train and phrase in " ".join(r["task"] for r in rows_of() if r["language"] == "kk"), phrase


def test_generator_is_deterministic():
    a, b = C.run_generator(STOICH, C.load_course(STOICH)), C.run_generator(STOICH, C.load_course(STOICH))
    assert a == b and len(a) == len(rows_of())


def test_dry_run_build_plan():
    out = io.StringIO()
    with redirect_stdout(out):
        assert C.main(["build", str(STOICH), "--dry-run"]) == 0
    text = out.getvalue()
    for name in C.STEPS:
        assert re.search(rf"\d+\. {name}\b", text), name
    assert "courses/stoich" in text.replace("\\", "/")
