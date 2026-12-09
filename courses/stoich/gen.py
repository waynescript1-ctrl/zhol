"""Учебный пакет «Количество вещества и расчёты по уравнениям»: генератор задач ru/kk.

Школьная химия 8–9 класса. Каждая тема — функция gen(rng) -> dict: условие ru и kk,
верный ответ (вычислен кодом точной арифметикой Fraction, округление «половина вверх»)
и типичные ошибки ученика с меткой error_type (забыл коэффициент, взял атомную массу
вместо молярной, перепутал m и M, не умножил на 100, применил 22,4 л к жидкости…).
Атомные массы — как в школьных задачниках (Cl 35,5, остальные целые), в каждом условии
они перечислены. Скрипт детерминирован (SEED из course.json) и пишет tasks.csv рядом.

Запуск: python courses/stoich/gen.py
"""
from __future__ import annotations

import csv
import json
import math
import random
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "data" / "synth"))
from gen_tasks import COLUMNS  # noqa: E402

COURSE = json.loads((HERE / "course.json").read_text(encoding="utf-8"))
SEED = COURSE["seed"]
ID_START = COURSE["id_start"]
PER_LANG = 7          # задач на тему и язык: 10 тем × 7 × 2 = 140
P_CORRECT = 0.25      # доля верных ответов ученика
SCHOOL = "средняя школа"

AR = {"H": Fraction(1), "C": Fraction(12), "N": Fraction(14), "O": Fraction(16),
      "Na": Fraction(23), "Mg": Fraction(24), "Al": Fraction(27), "S": Fraction(32),
      "Cl": Fraction(71, 2), "K": Fraction(39), "Ca": Fraction(40), "Fe": Fraction(56),
      "Cu": Fraction(64), "Zn": Fraction(65)}
NA = Fraction(602, 100)       # N_A = 6,02·10²³ моль⁻¹
VM = Fraction(224, 10)        # 22,4 л/моль при н. у.
SUBS = "₀₁₂₃₄₅₆₇₈₉"


def pick(rng, seq):
    return seq[rng.randrange(len(seq))]


# ---------------------------------------------------------------- формулы и уравнения


def sub(n: int) -> str:
    return "" if n == 1 else "".join(SUBS[int(c)] for c in str(n))


def _num(f: str, i: int) -> tuple[int, int]:
    j = i
    while j < len(f) and f[j] in SUBS:
        j += 1
    return (int("".join(str(SUBS.index(c)) for c in f[i:j])) if j > i else 1), j


def parse(f: str) -> dict[str, int]:
    """H₂SO₄ -> {'H': 2, 'S': 1, 'O': 4}; скобки Ca(OH)₂ поддерживаются."""
    stack: list[dict[str, int]] = [{}]
    i = 0
    while i < len(f):
        ch = f[i]
        if ch == "(":
            stack.append({})
            i += 1
        elif ch == ")":
            k, i = _num(f, i + 1)
            grp = stack.pop()
            for e, c in grp.items():
                stack[-1][e] = stack[-1].get(e, 0) + c * k
        else:
            e = ch
            i += 1
            if i < len(f) and f[i].islower():
                e += f[i]
                i += 1
            k, i = _num(f, i)
            stack[-1][e] = stack[-1].get(e, 0) + k
    return stack[0]


def molar(f: str) -> Fraction:
    return sum(AR[e] * c for e, c in parse(f).items())


def first_ar(f: str) -> Fraction:
    return AR[next(iter(parse(f)))]


def rnd(x, nd: int = 1) -> str:
    """Число -> строка ответа: округление «половина вверх» от точной дроби,
    десятичная запятая, без хвостовых нулей."""
    q = Fraction(x) * 10 ** nd
    v = math.floor(q + Fraction(1, 2)) if q >= 0 else -math.floor(-q + Fraction(1, 2))
    ip, fp = divmod(abs(v), 10 ** nd)
    s = str(ip)
    if nd and fp:
        s += "," + str(fp).zfill(nd).rstrip("0")
    return ("−" if v < 0 else "") + s


def num(x) -> str:
    return rnd(x, 3)


class Eq:
    def __init__(self, text: str):
        self.text = text
        left, right = text.split(" → ")
        self.reac = [self._term(t) for t in left.split(" + ")]
        self.prod = [self._term(t) for t in right.split(" + ")]
        a = self._atoms(self.reac)
        assert a == self._atoms(self.prod), text      # уравнение уравнено

    @staticmethod
    def _term(t: str) -> tuple[int, str]:
        k = 0
        while t[k].isdigit():
            k += 1
        return (int(t[:k]) if k else 1), t[k:]

    @staticmethod
    def _atoms(side) -> dict[str, int]:
        tot: dict[str, int] = {}
        for c, f in side:
            for e, n in parse(f).items():
                tot[e] = tot.get(e, 0) + c * n
        return tot

    def elements(self) -> list[str]:
        out: list[str] = []
        for _, f in self.reac + self.prod:
            for e in parse(f):
                if e not in out:
                    out.append(e)
        return out


EQS = [Eq(s) for s in [
    "2H₂ + O₂ → 2H₂O", "2Mg + O₂ → 2MgO", "Zn + 2HCl → ZnCl₂ + H₂", "Fe + 2HCl → FeCl₂ + H₂",
    "Mg + 2HCl → MgCl₂ + H₂", "2Al + 6HCl → 2AlCl₃ + 3H₂", "2Na + 2H₂O → 2NaOH + H₂",
    "CaCO₃ → CaO + CO₂", "CH₄ + 2O₂ → CO₂ + 2H₂O", "N₂ + 3H₂ → 2NH₃", "CuO + H₂ → Cu + H₂O",
    "2Cu + O₂ → 2CuO", "CaCO₃ + 2HCl → CaCl₂ + H₂O + CO₂", "2KClO₃ → 2KCl + 3O₂",
    "4Al + 3O₂ → 2Al₂O₃", "CuSO₄ + 2NaOH → Cu(OH)₂ + Na₂SO₄", "2NaOH + H₂SO₄ → Na₂SO₄ + 2H₂O",
    "Fe₂O₃ + 3H₂ → 2Fe + 3H₂O", "S + O₂ → SO₂", "Fe + S → FeS", "2H₂O₂ → 2H₂O + O₂",
    "Zn + H₂SO₄ → ZnSO₄ + H₂", "Mg + H₂SO₄ → MgSO₄ + H₂", "2Al + 3H₂SO₄ → Al₂(SO₄)₃ + 3H₂",
    "CaO + H₂O → Ca(OH)₂", "2K + 2H₂O → 2KOH + H₂", "Ca + 2H₂O → Ca(OH)₂ + H₂",
]]
EQS2 = [e for e in EQS if len(e.reac) == 2]
GASES = {"H₂", "O₂", "CO₂", "NH₃", "SO₂", "N₂"}
EQS_GAS = [e for e in EQS if any(f in GASES for _, f in e.prod)]

FORMULAS = ["H₂O", "CO₂", "NaOH", "H₂SO₄", "HCl", "HNO₃", "CaCO₃", "Ca(OH)₂", "Al₂O₃", "Al₂(SO₄)₃",
            "Fe₂O₃", "CuSO₄", "MgCl₂", "NaCl", "KOH", "K₂SO₄", "ZnCl₂", "Mg(OH)₂", "Fe(OH)₃",
            "Cu(OH)₂", "Ca(NO₃)₂", "Na₂CO₃", "CaCl₂", "NH₃", "CH₄", "SO₂", "SO₃", "H₂S", "C₂H₅OH",
            "Na₂SO₄", "KNO₃", "CaO", "MgO", "ZnO", "FeS", "Fe(NO₃)₃", "Al(OH)₃", "Mg₃N₂"]
SALTS = ["NaCl", "KCl", "CuSO₄", "Na₂SO₄", "CaCl₂", "ZnSO₄", "MgSO₄", "KNO₃", "NaOH", "KOH"]
GAS_FORMULAS = ["H₂", "O₂", "N₂", "CO₂", "CH₄", "NH₃", "Cl₂", "SO₂", "H₂S", "CO"]
NONGAS = [("H₂O", "жидкость", "сұйықтық"), ("NaCl", "твёрдое вещество", "қатты зат"),
          ("CaCO₃", "твёрдое вещество", "қатты зат"), ("Fe", "твёрдое вещество", "қатты зат"),
          ("Cu", "твёрдое вещество", "қатты зат"), ("C₂H₅OH", "жидкость", "сұйықтық")]

ND_RU = {0: "до целых", 1: "до десятых", 2: "до сотых"}
ND_KK = {0: "бүтін санға дейін", 1: "ондыққа дейін", 2: "жүздікке дейін"}


def ar_note(formulas, lang: str) -> str:
    els: list[str] = []
    for f in formulas:
        for e in parse(f):
            if e not in els:
                els.append(e)
    body = ", ".join(f"{e} {num(AR[e])}" for e in els)
    return ("Атомные массы: " if lang == "ru" else "Атомдық массалар: ") + body + "."


def eq_note(eq: Eq, lang: str) -> str:
    head = "Уравнение реакции" if lang == "ru" else "Реакция теңдеуі"
    return f"{head}: {eq.text}. " + ar_note([f for _, f in eq.reac + eq.prod], lang)


def rmass(rng, M: Fraction) -> Fraction:
    """Масса вещества: «круглая» (n·M для красивого n) или просто целое число граммов."""
    if rng.random() < 0.5:
        n = pick(rng, [Fraction(1, 2), Fraction(1), Fraction(3, 2), Fraction(2), Fraction(5, 2),
                       Fraction(3), Fraction(4), Fraction(5)])
        m = Fraction(math.floor(n * M * 10 + Fraction(1, 2)), 10)
    else:
        m = Fraction(rng.randint(6, 150))
    return min(m, Fraction(400)) if m > 0 else Fraction(10)


# ---------------------------------------------------------------- темы


def t_molar(rng):
    f = pick(rng, FORMULAS)
    M = molar(f)
    errors = {"index_ignored": rnd(sum(AR[e] for e in parse(f))),
              "atomic_mass_instead_of_molar": rnd(first_ar(f))}
    if "(" in f:
        # индекс после скобки отнесён только к последнему атому в скобках
        body, tail = f[:f.index("(")], f[f.index("(") + 1:]
        inner, k = tail.split(")")
        kk, _ = _num(k, 0)
        last = next(reversed(parse(inner)))
        errors["parenthesis_index_ignored"] = rnd((molar(body) if body else 0) + molar(inner) + (kk - 1) * AR[last])
    return dict(
        ru=f"Вычислите молярную массу вещества {f} (г/моль). {ar_note([f], 'ru')} Ответ округлите до десятых.",
        kk=f"{f} затының молярлық массасын (г/моль) есептеңіз. {ar_note([f], 'kk')} Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=rnd(M), errors=errors)


def t_amount(rng):
    f = pick(rng, FORMULAS)
    M = molar(f)
    if rng.random() < 0.6:
        m = rmass(rng, M)
        n = m / M
        return dict(
            ru=f"Найдите количество вещества {f} (в молях), если его масса {num(m)} г. {ar_note([f], 'ru')} Ответ округлите до сотых.",
            kk=f"Массасы {num(m)} г {f} затының зат мөлшерін (моль) табыңыз. {ar_note([f], 'kk')} Жауабын жүздікке дейін дөңгелектеңіз.",
            ans=rnd(n, 2),
            errors={"swapped_m_M": rnd(M / m, 2), "m_times_M": rnd(m * M, 2),
                    "atomic_mass_instead_of_molar": rnd(m / first_ar(f), 2)})
    n = pick(rng, [Fraction(1, 10), Fraction(1, 4), Fraction(1, 2), Fraction(3, 2), Fraction(2),
                   Fraction(5, 2), Fraction(3), Fraction(4), Fraction(5)])
    return dict(
        ru=f"Какова масса {num(n)} моль {f}? {ar_note([f], 'ru')} Ответ в граммах, округлите до десятых.",
        kk=f"{num(n)} моль {f} затының массасы қандай? {ar_note([f], 'kk')} Жауабын граммен, ондыққа дейін дөңгелектеңіз.",
        ans=rnd(n * M),
        errors={"divided_instead_of_multiplied": rnd(n / M), "atomic_mass_instead_of_molar": rnd(n * first_ar(f))})


def t_particles(rng):
    note = "Ответ запишите в виде числа ·10²³, округлите множитель до сотых (N_A = 6,02·10²³ моль⁻¹)."
    note_kk = "Жауабын ·10²³ түріндегі сан ретінде жазыңыз, көбейткішті жүздікке дейін дөңгелектеңіз (N_A = 6,02·10²³ моль⁻¹)."
    if rng.random() < 0.6:
        f = pick(rng, FORMULAS)
        M = molar(f)
        m = rmass(rng, M)
        n = m / M
        return dict(
            ru=f"Сколько молекул (формульных единиц) содержится в {num(m)} г {f}? {ar_note([f], 'ru')} {note}",
            kk=f"{num(m)} г {f} затының құрамында неше молекула (формулалық бірлік) бар? {ar_note([f], 'kk')} {note_kk}",
            ans=rnd(n * NA, 2),
            errors={"forgot_avogadro": rnd(n, 2), "mass_instead_of_amount": rnd(m * NA, 2),
                    "swapped_m_M": rnd(M / m * NA, 2),
                    "atomic_mass_instead_of_molar": rnd(m / first_ar(f) * NA, 2)})
    f = pick(rng, [x for x in FORMULAS if any(c > 1 for c in parse(x).values())])
    el = pick(rng, [e for e, c in parse(f).items() if c > 1])
    k = parse(f)[el]
    M = molar(f)
    m = rmass(rng, M)
    n = m / M
    return dict(
        ru=f"Сколько атомов {el} содержится в {num(m)} г {f}? {ar_note([f], 'ru')} {note}",
        kk=f"{num(m)} г {f} затының құрамында неше {el} атомы бар? {ar_note([f], 'kk')} {note_kk}",
        ans=rnd(n * k * NA, 2),
        errors={"molecules_not_atoms": rnd(n * NA, 2), "forgot_avogadro": rnd(n * k, 2),
                "swapped_m_M": rnd(M / m * k * NA, 2)})


def t_gas_volume(rng):
    r = rng.random()
    if r < 0.4:
        f = pick(rng, GAS_FORMULAS)
        M = molar(f)
        m = rmass(rng, M)
        n = m / M
        return dict(
            ru=f"Какой объём (н. у.) занимают {num(m)} г газа {f}? {ar_note([f], 'ru')} Ответ в литрах, округлите до десятых.",
            kk=f"{num(m)} г {f} газы қалыпты жағдайда қандай көлем алады? {ar_note([f], 'kk')} Жауабын литрмен, ондыққа дейін дөңгелектеңіз.",
            ans=rnd(n * VM),
            errors={"forgot_molar_mass": rnd(m * VM), "swapped_m_M": rnd(M / m * VM),
                    "atomic_mass_instead_of_molar": rnd(m / first_ar(f) * VM)})
    if r < 0.7:
        f = pick(rng, GAS_FORMULAS)
        M = molar(f)
        n = pick(rng, [Fraction(1, 10), Fraction(1, 4), Fraction(1, 2), Fraction(3, 2), Fraction(2),
                       Fraction(5, 2), Fraction(3), Fraction(4)])
        V = n * VM
        return dict(
            ru=f"Какую массу имеют {num(V)} л газа {f} (н. у.)? {ar_note([f], 'ru')} Ответ в граммах, округлите до десятых.",
            kk=f"Қалыпты жағдайда {num(V)} л {f} газының массасы қандай? {ar_note([f], 'kk')} Жауабын граммен, ондыққа дейін дөңгелектеңіз.",
            ans=rnd(n * M),
            errors={"volume_not_divided_by_Vm": rnd(V * M), "swapped_V_Vm": rnd(VM / V * M),
                    "atomic_mass_instead_of_molar": rnd(n * first_ar(f))})
    g = pick(rng, GAS_FORMULAS)
    L, st_ru, st_kk = pick(rng, NONGAS)
    n1 = pick(rng, [Fraction(1, 2), Fraction(1), Fraction(3, 2), Fraction(2), Fraction(3)])
    n2 = pick(rng, [Fraction(1), Fraction(2), Fraction(3), Fraction(5, 2), Fraction(4)])
    return dict(
        ru=f"Сосуд содержит {num(n1)} моль {g} и {num(n2)} моль {L} ({st_ru}). Какой объём занимает газ при н. у.? Ответ в литрах, округлите до десятых.",
        kk=f"Ыдыста {num(n1)} моль {g} және {num(n2)} моль {L} ({st_kk}) бар. Қалыпты жағдайда газдың көлемі қандай? Жауабын литрмен, ондыққа дейін дөңгелектеңіз.",
        ans=rnd(n1 * VM),
        errors={"volume_for_non_gas": rnd((n1 + n2) * VM), "forgot_Vm": rnd(n1)})


def t_mass_fraction(rng):
    f = pick(rng, FORMULAS)
    c = parse(f)
    el = pick(rng, list(c))
    M = molar(f)
    part = AR[el] * c[el]
    errors = {"percent_not_multiplied": rnd(part / M, 3), "ratio_to_rest": rnd(part / (M - part) * 100)
              if M != part else None}
    if c[el] > 1:
        errors["index_ignored"] = rnd(AR[el] / M * 100)
    others = [e for e in c if e != el]
    if others:
        errors["other_element_taken"] = rnd(AR[others[0]] * c[others[0]] / M * 100)
    return dict(
        ru=f"Вычислите массовую долю элемента {el} в веществе {f} (в процентах). {ar_note([f], 'ru')} Ответ округлите до десятых.",
        kk=f"{f} затындағы {el} элементінің массалық үлесін (%) есептеңіз. {ar_note([f], 'kk')} Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=rnd(part / M * 100), errors=errors)


def t_solution(rng):
    f = pick(rng, SALTS)
    r = rng.random()
    if r < 0.4:
        s = Fraction(pick(rng, [5, 10, 15, 20, 25, 30, 40, 50]))
        w = Fraction(pick(rng, [40, 60, 80, 90, 100, 120, 150, 180, 200, 250, 300, 450]))
        return dict(
            ru=f"В {num(w)} г воды растворили {num(s)} г {f}. Вычислите массовую долю вещества в растворе (в процентах). Ответ округлите до десятых.",
            kk=f"{num(w)} г суда {num(s)} г {f} ерітілді. Ерітіндідегі заттың массалық үлесін (%) есептеңіз. Жауабын ондыққа дейін дөңгелектеңіз.",
            ans=rnd(s / (s + w) * 100),
            errors={"ratio_to_water": rnd(s / w * 100), "percent_not_multiplied": rnd(s / (s + w), 3),
                    "water_share_taken": rnd(w / (s + w) * 100)})
    if r < 0.75:
        mp = Fraction(pick(rng, [50, 80, 100, 120, 150, 200, 250, 300, 400, 500]))
        wp = Fraction(pick(rng, [3, 5, 8, 10, 12, 15, 20, 25, 30, 40]))
        ans = mp * wp / 100
        return dict(
            ru=f"Сколько граммов {f} содержится в {num(mp)} г раствора с массовой долей {num(wp)} %? Ответ округлите до десятых.",
            kk=f"Массалық үлесі {num(wp)} % болатын {num(mp)} г ерітіндіде неше грамм {f} бар? Жауабын ондыққа дейін дөңгелектеңіз.",
            ans=rnd(ans),
            errors={"percent_not_divided": rnd(mp * wp), "water_mass_taken": rnd(mp - ans),
                    "percent_as_grams": rnd(wp)})
    wp = Fraction(pick(rng, [5, 8, 10, 20, 25, 40]))
    s = Fraction(pick(rng, [4, 5, 8, 10, 12, 15, 20, 25, 30]))
    mp = s * 100 / wp
    return dict(
        ru=f"Сколько граммов воды нужно добавить к {num(s)} г {f}, чтобы получить раствор с массовой долей {num(wp)} %? Ответ округлите до десятых.",
        kk=f"{num(s)} г {f} затынан массалық үлесі {num(wp)} % болатын ерітінді дайындау үшін неше грамм су қосу керек? Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=rnd(mp - s),
        errors={"solution_mass_not_water": rnd(mp), "percent_misused": rnd(s * (100 - wp) / 100)})


def t_eq_mass(rng):
    eq = pick(rng, EQS)
    A = pick(rng, eq.reac)
    B = pick(rng, eq.prod)
    ca, fa = A
    cb, fb = B
    m = rmass(rng, molar(fa))
    nA = m / molar(fa)
    nB = nA * cb / ca
    return dict(
        ru=f"{eq_note(eq, 'ru')} Сколько граммов {fb} образуется из {num(m)} г {fa}? Ответ округлите до десятых.",
        kk=f"{eq_note(eq, 'kk')} {num(m)} г {fa} затынан неше грамм {fb} түзіледі? Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=rnd(nB * molar(fb)),
        errors={"coefficient_ignored": rnd(nA * molar(fb)),
                "coefficient_inverted": rnd(nA * Fraction(ca, cb) * molar(fb)),
                "atomic_mass_instead_of_molar": rnd(nB * first_ar(fb)),
                "moles_not_converted_to_mass": rnd(nB),
                "swapped_m_M": rnd(molar(fa) / m * cb / ca * molar(fb))})


def t_eq_volume(rng):
    eq = pick(rng, EQS_GAS)
    B = pick(rng, [t for t in eq.prod if t[1] in GASES])
    A = pick(rng, eq.reac)
    ca, fa = A
    cb, fb = B
    if rng.random() < 0.6:
        m = rmass(rng, molar(fa))
        nA = m / molar(fa)
        nB = nA * cb / ca
        return dict(
            ru=f"{eq_note(eq, 'ru')} Какой объём газа {fb} (н. у.) образуется из {num(m)} г {fa}? Ответ в литрах, округлите до десятых.",
            kk=f"{eq_note(eq, 'kk')} {num(m)} г {fa} затынан қалыпты жағдайда қанша литр {fb} газы түзіледі? Жауабын литрмен, ондыққа дейін дөңгелектеңіз.",
            ans=rnd(nB * VM),
            errors={"coefficient_ignored": rnd(nA * VM),
                    "coefficient_inverted": rnd(nA * Fraction(ca, cb) * VM),
                    "molar_mass_instead_of_molar_volume": rnd(nB * molar(fb)),
                    "swapped_m_M": rnd(molar(fa) / m * cb / ca * VM)})
    nB = pick(rng, [Fraction(1, 10), Fraction(1, 4), Fraction(1, 2), Fraction(1), Fraction(3, 2),
                    Fraction(2), Fraction(5, 2), Fraction(3)])
    V = nB * VM
    nA = nB * ca / cb
    return dict(
        ru=f"{eq_note(eq, 'ru')} Сколько граммов {fa} потребуется, чтобы получить {num(V)} л {fb} (н. у.)? Ответ округлите до десятых.",
        kk=f"{eq_note(eq, 'kk')} Қалыпты жағдайда {num(V)} л {fb} газын алу үшін неше грамм {fa} қажет? Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=rnd(nA * molar(fa)),
        errors={"coefficient_ignored": rnd(nB * molar(fa)),
                "coefficient_inverted": rnd(nB * Fraction(cb, ca) * molar(fa)),
                "volume_not_divided_by_Vm": rnd(V * ca / cb * molar(fa)),
                "gas_mass_instead_of_reactant": rnd(nB * molar(fb))})


def _two(rng):
    """Два реагента: уравнение, массы, предельный (по уравнению) и избыточный."""
    for _ in range(200):
        eq = pick(rng, EQS2)
        (ca, fa), (cb, fb) = eq.reac
        mA = rmass(rng, molar(fa))
        nA = mA / molar(fa)
        factor = pick(rng, [Fraction(2, 5), Fraction(1, 2), Fraction(3, 5), Fraction(7, 10),
                            Fraction(4, 5), Fraction(5, 4), Fraction(3, 2), Fraction(2), Fraction(5, 2)])
        mB = Fraction(math.floor(nA * cb / ca * molar(fb) * factor * 2 + Fraction(1, 2)), 2)
        if mB <= 0 or mB > 600:
            continue
        nB = mB / molar(fb)
        return eq, (ca, fa, mA, nA), (cb, fb, mB, nB)
    raise RuntimeError("не удалось подобрать два реагента")


def t_excess(rng):
    eq, A, B = _two(rng)
    (ca, fa, mA, nA), (cb, fb, mB, nB) = A, B
    limA = nA / ca < nB / cb
    lim, exc = (A, B) if limA else (B, A)
    clim, flim, mlim, nlim = lim
    cx, fx, mx, nx = exc
    if rng.random() < 0.6:
        cp, fp = pick(rng, eq.prod)
        prod = lambda n, c: n / c * cp * molar(fp)       # noqa: E731
        mass_lim = A if mA < mB else B
        mole_lim = A if nA < nB else B
        return dict(
            ru=f"{eq_note(eq, 'ru')} Для реакции взяли {num(mA)} г {fa} и {num(mB)} г {fb}. Сколько граммов {fp} образуется? Расчёт ведите по веществу, взятому в недостатке. Ответ округлите до десятых.",
            kk=f"{eq_note(eq, 'kk')} Реакцияға {num(mA)} г {fa} және {num(mB)} г {fb} алынды. Неше грамм {fp} түзіледі? Есепті жетіспейтін зат бойынша жүргізіңіз. Жауабын ондыққа дейін дөңгелектеңіз.",
            ans=rnd(prod(nlim, clim)),
            errors={"used_excess": rnd(prod(nx, cx)),
                    "limiting_by_mass": rnd(prod(mass_lim[3], mass_lim[0])),
                    "limiting_by_moles_ignoring_coefficients": rnd(prod(mole_lim[3], mole_lim[0])),
                    "coefficient_ignored": rnd(nlim * molar(fp))})
    consumed = nlim / clim * cx * molar(fx)
    return dict(
        ru=f"{eq_note(eq, 'ru')} Для реакции взяли {num(mA)} г {fa} и {num(mB)} г {fb}. Сколько граммов вещества, взятого в избытке, останется после реакции? Ответ в граммах, округлите до десятых.",
        kk=f"{eq_note(eq, 'kk')} Реакцияға {num(mA)} г {fa} және {num(mB)} г {fb} алынды. Реакциядан кейін артық алынған заттың неше граммы қалады? Жауабын граммен, ондыққа дейін дөңгелектеңіз.",
        ans=rnd(mx - consumed),
        errors={"consumed_not_left": rnd(consumed), "initial_mass_of_excess": rnd(mx),
                "coefficient_ignored": rnd(mx - nlim * molar(fx))})


def t_yield(rng):
    eq = pick(rng, EQS)
    A = pick(rng, eq.reac)
    B = pick(rng, eq.prod)
    ca, fa = A
    cb, fb = B
    m = rmass(rng, molar(fa))
    nA = m / molar(fa)
    theor = nA * cb / ca * molar(fb)
    eta = Fraction(pick(rng, [60, 65, 70, 75, 80, 85, 90, 95]))
    if rng.random() < 0.5:
        p = Fraction(math.floor(theor * eta / 100 * 10 + Fraction(1, 2)), 10)
        return dict(
            ru=f"{eq_note(eq, 'ru')} Из {num(m)} г {fa} получили {num(p)} г {fb}. Каков выход продукта {fb} (в процентах от теоретически возможного)? Ответ округлите до десятых.",
            kk=f"{eq_note(eq, 'kk')} {num(m)} г {fa} затынан {num(p)} г {fb} алынды. {fb} өнімінің шығымы теориялық мүмкін болатын массаның неше пайызын құрайды? Жауабын ондыққа дейін дөңгелектеңіз.",
            ans=rnd(p / theor * 100),
            errors={"percent_not_multiplied": rnd(p / theor, 3), "yield_inverted": rnd(theor / p * 100),
                    "coefficient_ignored": rnd(p / (nA * molar(fb)) * 100)})
    return dict(
        ru=f"{eq_note(eq, 'ru')} Выход продукта {fb} равен {num(eta)} %. Сколько граммов {fb} получится из {num(m)} г {fa}? Ответ округлите до десятых.",
        kk=f"{eq_note(eq, 'kk')} {fb} өнімінің шығымы {num(eta)} %. {num(m)} г {fa} затынан неше грамм {fb} алынады? Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=rnd(theor * eta / 100),
        errors={"yield_not_applied": rnd(theor), "divided_by_yield": rnd(theor / eta * 100),
                "percent_not_divided": rnd(theor * eta),
                "coefficient_ignored": rnd(nA * molar(fb) * eta / 100)})


TOPICS = [
    (SCHOOL, "молярная масса по формуле", t_molar),
    (SCHOOL, "количество вещества и масса", t_amount),
    (SCHOOL, "число частиц", t_particles),
    (SCHOOL, "объём газа при нормальных условиях", t_gas_volume),
    (SCHOOL, "массовая доля элемента в веществе", t_mass_fraction),
    (SCHOOL, "массовая доля вещества в растворе", t_solution),
    (SCHOOL, "масса продукта по уравнению реакции", t_eq_mass),
    (SCHOOL, "объём газа по уравнению реакции", t_eq_volume),
    (SCHOOL, "избыток и недостаток", t_excess),
    (SCHOOL, "выход продукта реакции", t_yield),
]
assert [t for _, t, _ in TOPICS] == COURSE["topics"]


def nonzero(s: str) -> bool:
    return s.replace("−", "").replace(",", "").strip("0") != ""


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
                        if v is not None and v != t["ans"] and nonzero(v)}
                if t[lang] not in seen and errs and nonzero(t["ans"]):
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
