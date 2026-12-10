"""Генератор задач на темы, которых нет в data/train.csv и data/check.csv.

Каждая тема — функция gen(rng) -> dict: условие на ru и kk, верный ответ
(вычислен кодом) и типичные ошибки ученика (функции, дающие неверный ответ,
с меткой error_type). Скрипт детерминирован (SEED) и пишет
data/synth/tasks_new_topics.csv в формате train.csv; поля эталонного ответа
репетитора (ref_*) остаются пустыми.

Запуск: python data/synth/gen_tasks.py

Второй круг — только выбранные темы (где модель слабее), новые задачи и id:
  python data/synth/gen_tasks.py --topics c_molar_mass,p_coulomb,i_huffman \\
         --out data/synth/tasks_round2.csv --seed 20261210 --id-start 60001
Третий круг (генераторы в gen_tasks_r3.py, список id в topics_r3.txt):
  python data/synth/gen_tasks.py --topics @data/synth/topics_r3.txt --out data/synth/tasks_r3.csv \
         --seed 20261210 --id-start 80001
Тема задаётся названием («закон Кулона») или именем функции (p_coulomb), через запятую
или списком в файле (--topics @файл, по одной на строку). Задачи, совпадающие по тексту
с tasks_new_topics.csv, пропускаются (--exclude). Без --topics поведение прежнее.
"""
import argparse
import csv
import math
import random
import re
import sys
import types
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

SEED = 20261209
PER_TOPIC = 30          # записей на тему: половина ru, половина kk
P_CORRECT = 0.25        # доля верных ответов ученика
ID_START = 50001
HERE = Path(__file__).resolve().parent
OUT = HERE / "tasks_new_topics.csv"
COLUMNS = ["id", "subject", "level", "topic", "language", "task", "correct_answer",
           "student_answer", "is_correct", "error_type", "ref_diagnosis", "ref_hints", "ref_check"]
SCHOOL, UNI = "старшая школа", "вуз"

# ---------------------------------------------------------------- форматирование

def fmt(x, nd=2):
    """Число -> строка как в CSV: округление до nd знаков (половина вверх),
    без хвостовых нулей, десятичная запятая, минус «−»."""
    if x is None or isinstance(x, complex) or not math.isfinite(x):
        return None
    d = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s.replace(".", ",").replace("-", "−")


def num(x):
    """Число в тексте условия (без округления)."""
    if isinstance(x, Fraction):
        return frac(x)
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return str(x).replace(".", ",").replace("-", "−")


def frac(q):
    q = Fraction(q)
    s = str(q.numerator) if q.denominator == 1 else f"{q.numerator}/{q.denominator}"
    return s.replace("-", "−")


def lin(a, b, var="x"):
    """a·x + b в школьной записи."""
    if a == 0:
        head = ""
    elif a == 1:
        head = var
    elif a == -1:
        head = "−" + var
    else:
        head = f"{num(a)}{var}"
    if b == 0:
        return head or "0"
    if not head:
        return num(b)
    return f"{head} + {num(b)}" if b > 0 else f"{head} − {num(-b)}"


def poly2(a, b, c):
    s = "x²" if a == 1 else ("−x²" if a == -1 else f"{num(a)}x²")
    for coef, v in ((b, "x"), (c, "")):
        if coef == 0:
            continue
        body = (v if abs(coef) == 1 and v else f"{num(abs(coef))}{v}")
        s += (" + " if coef > 0 else " − ") + body
    return s


def years_ru(n):
    if n % 10 == 1 and n % 100 != 11:
        return "год"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "года"
    return "лет"

# ---------------------------------------------------------------- химия: молярные массы

AR = {"H": 1, "C": 12, "N": 14, "O": 16, "Na": 23, "Mg": 24, "Al": 27, "P": 31, "S": 32,
      "Cl": 35.5, "K": 39, "Ca": 40, "Cr": 52, "Mn": 55, "Fe": 56, "Cu": 64, "Zn": 65, "Ba": 137}
Z = {"H": 1, "C": 6, "N": 7, "O": 8, "Na": 11, "Mg": 12, "Al": 13, "P": 15, "S": 16,
     "Cl": 17, "K": 19, "Ca": 20, "Cr": 24, "Mn": 25, "Fe": 26, "Cu": 29, "Zn": 30, "Ba": 56}
SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def molar(formula, mode="ok", table=AR):
    """Молярная масса по формуле с нижними индексами и скобками.
    mode='bracket' — индекс за скобкой умножает только последний элемент в скобках;
    mode='noindex' — все индексы игнорируются."""
    s = formula.translate(SUB)
    tokens = re.findall(r"[A-Z][a-z]?|\(|\)|\d+", s)
    stack = [[]]  # списки [элемент, кол-во]
    i = 0
    while i < len(tokens):
        t = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) and tokens[i + 1].isdigit() else None
        k = 1 if (nxt is None or mode == "noindex") else int(nxt)
        if t == "(":
            stack.append([])
        elif t == ")":
            grp = stack.pop()
            if mode == "bracket" and grp:
                grp[-1][1] *= k
            else:
                for g in grp:
                    g[1] *= k
            stack[-1].extend(grp)
        elif not t.isdigit():
            stack[-1].append([t, k])
        i += 2 if nxt is not None else 1
    return sum(table[e] * c for e, c in stack[0])


def pick(rng, seq):
    return seq[rng.randrange(len(seq))]

# ================================================================= МАТЕМАТИКА

def m_compound_interest(rng):
    P = pick(rng, [100000, 150000, 200000, 250000, 300000, 400000, 500000, 800000])
    r = rng.randint(4, 16)
    n = rng.randint(2, 6)
    ans = P * (1 + r / 100) ** n
    return dict(
        ru=f"Вкладчик положил в банк {P} тенге под {r}% годовых. Проценты начисляются раз в год "
           f"и добавляются к вкладу. Какая сумма будет на счёте через {n} {years_ru(n)}? "
           f"Ответ округлите до целых, в тенге.",
        kk=f"Салымшы банкке жылдық {r}% мөлшерлемемен {P} теңге салды. Пайыз жылына бір рет "
           f"есептеліп, салым сомасына қосылып отырады. {n} жылдан кейін шотта қанша ақша болады? "
           f"Жауабын теңгемен, бүтін санға дейін дөңгелектеңіз.",
        ans=fmt(ans, 0),
        errors={
            "simple_interest_instead": fmt(P * (1 + r * n / 100), 0),
            "compound_periods_off_by_one": fmt(P * (1 + r / 100) ** (n - 1), 0),
            "interest_without_principal": fmt(P * ((1 + r / 100) ** n - 1), 0),
        })


def m_arithmetic_sum(rng):
    a1 = rng.randint(-15, 20)
    d = pick(rng, [-4, -3, -2, 2, 3, 4, 5, 6, 7])
    n = rng.randint(6, 25)
    an = a1 + (n - 1) * d
    S = n * (a1 + an) // 2 if (n * (a1 + an)) % 2 == 0 else Fraction(n * (a1 + an), 2)
    return dict(
        ru=f"Арифметическая прогрессия задана первым членом a₁ = {num(a1)} и разностью d = {num(d)}. "
           f"Найдите сумму первых {n} членов прогрессии.",
        kk=f"Арифметикалық прогрессияның бірінші мүшесі a₁ = {num(a1)}, айырымы d = {num(d)}. "
           f"Прогрессияның алғашқы {n} мүшесінің қосындысын табыңыз.",
        ans=frac(S),
        errors={
            "ap_last_term_off_by_one": frac(Fraction(n * (a1 + a1 + n * d), 2)),
            "ap_term_instead_of_sum": frac(an),
            "ap_sum_not_halved": frac(n * (a1 + an)),
        })


def m_triangle_area(rng):
    a, b = rng.randint(3, 20), rng.randint(3, 20)
    A = pick(rng, [30, 45, 60, 120, 135, 150, 90])
    s = math.sin(math.radians(A))
    return dict(
        ru=f"Две стороны треугольника равны {a} см и {b} см, а угол между ними равен {A}°. "
           f"Найдите площадь треугольника. Ответ округлите до сотых, в см².",
        kk=f"Үшбұрыштың екі қабырғасы {a} см және {b} см, ал олардың арасындағы бұрыш {A}°. "
           f"Үшбұрыштың ауданын табыңыз. Жауабын см²-мен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(a * b * s / 2),
        errors={
            "area_not_halved": fmt(a * b * s),
            "cos_instead_of_sin": fmt(a * b * abs(math.cos(math.radians(A))) / 2),
            "angle_ignored": fmt(a * b / 2),
        })


def m_quotient_derivative(rng):
    while True:
        a, b, c, d = (rng.choice([i for i in range(-5, 6) if i != 0]) for _ in range(4))
        x0 = rng.randint(-3, 3)
        den = c * x0 + d
        if a * d - b * c != 0 and abs(den) >= 2:
            break
    f = f"({lin(a, b)})/({lin(c, d)})"
    return dict(
        ru=f"Найдите f′({num(x0)}), если f(x) = {f}. Ответ запишите несократимой дробью или целым числом.",
        kk=f"Егер f(x) = {f} болса, f′({num(x0)}) мәнін табыңыз. Жауабын қысқармайтын жай бөлшек "
           f"немесе бүтін сан түрінде жазыңыз.",
        ans=frac(Fraction(a * d - b * c, den ** 2)),
        errors={
            "quotient_rule_sign": frac(Fraction(b * c - a * d, den ** 2)),
            "denominator_not_squared": frac(Fraction(a * d - b * c, den)),
            "derivative_of_parts": frac(Fraction(a, c)),
        })


def m_dice_probability(rng):
    pairs = [(i, j) for i in range(1, 7) for j in range(1, 7)]
    upairs = [(i, j) for i in range(1, 7) for j in range(i, 7)]
    if rng.random() < 0.5:
        s = rng.randint(2, 12)
        ok = lambda p: sum(p) == s
        cond_ru, cond_kk = f"сумма выпавших очков равна {s}", f"түскен ұпайлардың қосындысы {s} болу"
        n_sums = 1
    else:
        s = rng.randint(3, 12)
        ok = lambda p: sum(p) >= s
        cond_ru, cond_kk = f"сумма выпавших очков не меньше {s}", f"түскен ұпайлардың қосындысы кемінде {s} болу"
        n_sums = 12 - s + 1
    good = sum(1 for p in pairs if ok(p))
    ugood = sum(1 for p in upairs if ok(p))
    return dict(
        ru=f"Игральный кубик бросают дважды. Найдите вероятность того, что {cond_ru}. "
           f"Ответ запишите несократимой дробью.",
        kk=f"Ойын сүйегі екі рет лақтырылады. {cond_kk[0].upper() + cond_kk[1:]} ықтималдығын табыңыз. "
           f"Жауабын қысқармайтын жай бөлшек түрінде жазыңыз.",
        ans=frac(Fraction(good, 36)),
        errors={
            "unordered_outcomes": frac(Fraction(ugood, 21)),
            "sums_equiprobable": frac(Fraction(n_sums, 11)),
            "one_die_outcomes": frac(Fraction(good, 12)),
        })


def m_exponential_equation(rng):
    b = pick(rng, [2, 3, 5])
    m = rng.randint(2, {2: 10, 3: 6, 5: 4}[b])
    p = pick(rng, [1, 2, 3])
    q = rng.choice([i for i in range(-5, 6) if i != 0])
    N = b ** m
    errs = {
        "equated_to_number": frac(Fraction(N - q, p)),
        "transfer_sign": frac(Fraction(m + q, p)),
    }
    if p != 1:
        errs["coefficient_not_divided"] = frac(m - q)
    return dict(
        ru=f"Решите уравнение: {b}^({lin(p, q)}) = {N}. Ответ запишите целым числом или несократимой дробью.",
        kk=f"Теңдеуді шешіңіз: {b}^({lin(p, q)}) = {N}. Жауабын бүтін сан немесе қысқармайтын жай бөлшек түрінде жазыңыз.",
        ans=frac(Fraction(m - q, p)),
        errors=errs)


def m_cone_volume(rng):
    r, h = rng.randint(2, 15), rng.randint(3, 25)
    V = math.pi * r * r * h / 3
    errs = {"cone_no_one_third": fmt(math.pi * r * r * h, 1)}
    if rng.random() < 0.5:
        d = 2 * r
        ru = (f"Диаметр основания конуса равен {d} см, высота — {h} см. Найдите объём конуса. "
              f"Ответ округлите до десятых, в см³.")
        kk = (f"Конус табанының диаметрі {d} см, биіктігі {h} см. Конустың көлемін табыңыз. "
              f"Жауабын см³-пен, ондыққа дейін дөңгелектеңіз.")
        errs["diameter_as_radius"] = fmt(math.pi * d * d * h / 3, 1)
    else:
        ru = (f"Радиус основания конуса равен {r} см, высота — {h} см. Найдите объём конуса. "
              f"Ответ округлите до десятых, в см³.")
        kk = (f"Конус табанының радиусы {r} см, биіктігі {h} см. Конустың көлемін табыңыз. "
              f"Жауабын см³-пен, ондыққа дейін дөңгелектеңіз.")
        errs["radius_not_squared"] = fmt(math.pi * r * h / 3, 1)
    return dict(ru=ru, kk=kk, ans=fmt(V, 1), errors=errs)


def m_determinant3(rng):
    A = [[rng.randint(-4, 6) for _ in range(3)] for _ in range(3)]
    (a, b, c), (d, e, f), (g, h, i) = A
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    rows = ", ".join("(" + ", ".join(num(x) for x in r) + ")" for r in A)
    return dict(
        ru=f"Вычислите определитель матрицы 3×3, строки которой по порядку: {rows}.",
        kk=f"Жолдары ретімен {rows} болатын 3×3 матрицаның анықтауышын есептеңіз.",
        ans=num(det),
        errors={
            "cofactor_sign": num(a * (e * i - f * h) + b * (d * i - f * g) + c * (d * h - e * g)),
            "sarrus_main_diagonals_only": num(a * e * i + b * f * g + c * d * h),
            "diagonal_product_only": num(a * e * i),
        })


def m_area_parabola_line(rng):
    while True:
        x1, x2 = sorted(rng.sample(range(-4, 6), 2))
        if x2 - x1 >= 2:
            break
    k, m = x1 + x2, -x1 * x2                      # прямая y = kx + m пересекает y = x² в x1, x2
    area = Fraction((x2 - x1) ** 3, 6)
    line_int = Fraction(k, 2) * (x2 ** 2 - x1 ** 2) + m * (x2 - x1)
    par_int = Fraction(x2 ** 3 - x1 ** 3, 3)
    return dict(
        ru=f"Найдите площадь фигуры, ограниченной параболой y = x² и прямой y = {lin(k, m)}. "
           f"Ответ запишите несократимой дробью или целым числом.",
        kk=f"y = x² параболасымен және y = {lin(k, m)} түзуімен шектелген фигураның ауданын табыңыз. "
           f"Жауабын қысқармайтын жай бөлшек немесе бүтін сан түрінде жазыңыз.",
        ans=frac(area),
        errors={
            "subtraction_order": frac(par_int - line_int),
            "only_one_function": frac(line_int),
            "antiderivative_power": frac(line_int - (x2 ** 3 - x1 ** 3)),
        })


def m_tangent_intercept(rng):
    a = rng.choice([-3, -2, -1, 1, 2, 3])
    b, c = rng.randint(-6, 6), rng.randint(-8, 8)
    x0 = rng.choice([-3, -2, -1, 1, 2, 3])
    f0 = a * x0 * x0 + b * x0 + c
    k = 2 * a * x0 + b
    return dict(
        ru=f"К графику функции f(x) = {poly2(a, b, c)} проведена касательная в точке с абсциссой "
           f"x₀ = {num(x0)}. Уравнение касательной имеет вид y = kx + b. Найдите b.",
        kk=f"f(x) = {poly2(a, b, c)} функциясының графигіне абсциссасы x₀ = {num(x0)} нүктеде жанама "
           f"жүргізілген. Жанаманың теңдеуі y = kx + b түрінде жазылады. b мәнін табыңыз.",
        ans=num(f0 - k * x0),
        errors={
            "slope_instead_of_intercept": num(k),
            "tangent_sign": num(f0 + k * x0),
            "function_value_instead": num(f0),
        })

# ================================================================= ФИЗИКА

def p_uniform_acceleration(rng):
    v0 = rng.randint(0, 20)
    a = pick(rng, [0.5, 1, 1.5, 2, 2.5, 3, 4])
    t = rng.randint(3, 15)
    s = v0 * t + a * t * t / 2
    errs = {"acceleration_not_halved": fmt(v0 * t + a * t * t, 1),
            "final_speed_times_time": fmt((v0 + a * t) * t, 1)}
    if v0:
        errs["uniform_motion_formula"] = fmt(v0 * t, 1)
    return dict(
        ru=f"Автомобиль, имея начальную скорость {num(v0)} м/с, движется с постоянным ускорением "
           f"{num(a)} м/с². Какой путь он пройдёт за {t} с? Ответ округлите до десятых, в метрах.",
        kk=f"Бастапқы жылдамдығы {num(v0)} м/с автомобиль {num(a)} м/с² тұрақты үдеумен қозғалады. "
           f"Ол {t} с ішінде қандай жол жүреді? Жауабын метрмен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(s, 1), errors=errs)


def p_ohm_full_circuit(rng):
    E = pick(rng, [1.5, 3, 4.5, 6, 9, 12, 24, 36])
    r = pick(rng, [0.2, 0.5, 1, 1.5, 2, 3])
    R = rng.randint(4, 30)
    return dict(
        ru=f"Источник тока с ЭДС {num(E)} В и внутренним сопротивлением {num(r)} Ом замкнут на "
           f"резистор сопротивлением {R} Ом. Найдите силу тока в цепи. Ответ округлите до сотых, в амперах.",
        kk=f"ЭҚК-і {num(E)} В, ішкі кедергісі {num(r)} Ом ток көзі кедергісі {R} Ом резисторға жалғанған. "
           f"Тізбектегі ток күшін табыңыз. Жауабын ампермен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(E / (R + r)),
        errors={
            "internal_resistance_ignored": fmt(E / R),
            "resistances_subtracted": fmt(E / (R - r)),
            "short_circuit_current": fmt(E / r),
        })


def p_lifting_power(rng):
    m = pick(rng, [50, 80, 120, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000])
    h = rng.randint(3, 30)
    t = rng.randint(5, 60)
    return dict(
        ru=f"Подъёмный кран равномерно поднимает груз массой {m} кг на высоту {h} м за {t} с. "
           f"Какую мощность развивает кран (g = 10 м/с²)? Ответ округлите до десятых, в ваттах.",
        kk=f"Көтергіш кран массасы {m} кг жүкті {h} м биіктікке {t} с ішінде бірқалыпты көтереді. "
           f"Кранның қуатын табыңыз (g = 10 м/с²). Жауабын ваттпен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(m * 10 * h / t, 1),
        errors={
            "mass_instead_of_weight": fmt(m * h / t, 1),
            "work_instead_of_power": fmt(m * 10 * h, 1),
            "power_times_time": fmt(m * 10 * h * t, 1),
        })


def p_heater_efficiency(rng):
    while True:
        P = pick(rng, [600, 800, 1000, 1200, 1500, 1800, 2000, 2200])
        m = pick(rng, [0.5, 1, 1.5, 2, 2.5, 3])
        t1, t2 = rng.randint(10, 25), rng.randint(60, 100)
        tau = rng.randint(3, 20)
        eta = 4200 * m * (t2 - t1) / (P * tau * 60) * 100
        if 40 <= eta <= 95:
            break
    return dict(
        ru=f"Электрочайник мощностью {P} Вт нагревает {num(m)} кг воды от {t1} °C до {t2} °C за {tau} мин. "
           f"Найдите КПД чайника (c = 4200 Дж/(кг·°C)). Ответ дайте в процентах, округлив до десятых.",
        kk=f"Қуаты {P} Вт электршәйнек массасы {num(m)} кг суды {tau} минутта қыздырады. Судың бастапқы "
           f"температурасы {t1} °C, соңғы температурасы {t2} °C. Шәйнектің ПӘК-ін табыңыз "
           f"(c = 4200 Дж/(кг·°C)). Жауабын пайызбен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(eta, 1),
        errors={
            "minutes_not_seconds": fmt(eta * 60, 1),
            "efficiency_inverted": fmt(10000 / eta, 1),
            "temperature_not_difference": fmt(4200 * m * t2 / (P * tau * 60) * 100, 1),
        })


def p_ice_melting(rng):
    m = pick(rng, [0.2, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5])
    t = -rng.randint(2, 30)
    heat, melt = 2100 * m * (-t) / 1000, 330 * m
    return dict(
        ru=f"Какое количество теплоты нужно, чтобы лёд массой {num(m)} кг, взятый при температуре "
           f"{num(t)} °C, нагреть до 0 °C и полностью расплавить? Удельная теплоёмкость льда "
           f"2100 Дж/(кг·°C), удельная теплота плавления 330 кДж/кг. Ответ дайте в кДж, округлив до десятых.",
        kk=f"Температурасы {num(t)} °C, массасы {num(m)} кг мұзды 0 °C температураға дейін қыздырып, "
           f"толық балқыту үшін қанша жылу мөлшері қажет? Мұздың меншікті жылу сыйымдылығы "
           f"2100 Дж/(кг·°C), меншікті балқу жылуы 330 кДж/кг. Жауабын кДж-мен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(heat + melt, 1),
        errors={
            "melting_only": fmt(melt, 1),
            "heating_only": fmt(heat, 1),
            "water_heat_capacity": fmt(4200 * m * (-t) / 1000 + melt, 1),
        })


def p_math_pendulum(rng):
    errs = {}
    if rng.random() < 0.5:
        Lc = pick(rng, [10, 20, 25, 40, 50, 60, 75, 80, 90, 120, 160])
        L = Lc / 100
        ru_len, kk_len = f"{Lc} см", f"{Lc} см"
        errs["length_units"] = fmt(2 * math.pi * math.sqrt(Lc / 9.8))
    else:
        L = pick(rng, [0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10])
        ru_len, kk_len = f"{num(L)} м", f"{num(L)} м"
    T = 2 * math.pi * math.sqrt(L / 9.8)
    errs.update({
        "period_inverted": fmt(2 * math.pi * math.sqrt(9.8 / L)),
        "missing_square_root": fmt(2 * math.pi * L / 9.8),
        "missing_two_pi": fmt(math.sqrt(L / 9.8)),
    })
    return dict(
        ru=f"Найдите период колебаний математического маятника длиной {ru_len} (g = 9,8 м/с²). "
           f"Ответ округлите до сотых, в секундах.",
        kk=f"Ұзындығы {kk_len} математикалық маятниктің тербеліс периодын табыңыз (g = 9,8 м/с²). "
           f"Жауабын секундпен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(T), errors=errs)


LIQUIDS = [  # ru род. п., ru предл. п., ru вин. п., kk ілік, kk барыс, kk атау, плотность
    ("воды", "воде", "воду", "судың", "суға", "су", 1000),
    ("морской воды", "морской воде", "морскую воду", "теңіз суының", "теңіз суына", "теңіз суы", 1030),
    ("керосина", "керосине", "керосин", "керосиннің", "керосинге", "керосин", 800),
    ("масла", "масле", "масло", "майдың", "майға", "май", 900),
]


def p_liquid_pressure(rng):
    gen, prep, acc, kgen, kdat, knom, rho = pick(rng, LIQUIDS)
    h = pick(rng, [0.5, 1.2, 2, 3, 4.5, 6, 8, 10, 12, 15, 20, 25, 40])
    p = rho * 10 * h / 1000
    errs = {"pascal_not_kilopascal": fmt(rho * 10 * h, 1), "g_missing": fmt(rho * h / 1000, 1)}
    if rng.random() < 0.5:
        ans = p
        ru = (f"Найдите давление, которое создаёт столб {gen} на глубине {num(h)} м "
              f"(ρ = {rho} кг/м³, g = 10 м/с²). Атмосферное давление не учитывайте. "
              f"Ответ дайте в кПа, округлив до десятых.")
        kk = (f"{num(h)} м тереңдіктегі {kgen} қысымын табыңыз (ρ = {rho} кг/м³, g = 10 м/с²). "
              f"Атмосфералық қысымды ескермеңіз. Жауабын кПа-мен, ондыққа дейін дөңгелектеңіз.")
        errs["atmospheric_added"] = fmt(p + 100, 1)
    else:
        ans = p + 100
        ru = (f"Найдите полное давление в {prep} на глубине {num(h)} м (ρ = {rho} кг/м³, g = 10 м/с², "
              f"атмосферное давление 100 кПа). Ответ дайте в кПа, округлив до десятых.")
        kk = (f"{knom[0].upper() + knom[1:]} ішіндегі {num(h)} м тереңдіктегі толық қысымды табыңыз "
              f"(ρ = {rho} кг/м³, g = 10 м/с², атмосфералық қысым 100 кПа). "
              f"Жауабын кПа-мен, ондыққа дейін дөңгелектеңіз.")
        errs["atmospheric_ignored"] = fmt(p, 1)
    return dict(ru=ru, kk=kk, ans=fmt(ans, 1), errors=errs)


def p_coulomb(rng):
    q1, q2 = rng.randint(1, 12), rng.randint(1, 12)
    r = pick(rng, [3, 5, 6, 10, 12, 15, 20, 30])
    F = 9e9 * q1 * 1e-6 * q2 * 1e-6 / (r / 100) ** 2
    return dict(
        ru=f"Два точечных заряда {q1} мкКл и {q2} мкКл находятся в вакууме на расстоянии {r} см друг "
           f"от друга. Найдите силу их взаимодействия (k = 9·10⁹ Н·м²/Кл²). Ответ дайте в ньютонах, "
           f"округлив до сотых.",
        kk=f"Вакуумда бір-бірінен {r} см қашықтықта орналасқан {q1} мкКл және {q2} мкКл нүктелік "
           f"зарядтардың өзара әсерлесу күшін табыңыз (k = 9·10⁹ Н·м²/Кл²). Жауабын ньютонмен, "
           f"жүздікке дейін дөңгелектеңіз.",
        ans=fmt(F),
        errors={
            "distance_not_squared": fmt(9e9 * q1 * 1e-6 * q2 * 1e-6 / (r / 100)),
            "centimeters_not_meters": fmt(9e9 * q1 * 1e-6 * q2 * 1e-6 / r ** 2),
            "charges_added": fmt(9e9 * (q1 + q2) * 1e-6 / (r / 100) ** 2 * 1e-6),
        })


METALS = [("Стальной", "стали", "болат", "болаттың", 7800),
          ("Алюминиевый", "алюминия", "алюминий", "алюминийдің", 2700),
          ("Медный", "меди", "мыс", "мыстың", 8900)]


def p_archimedes(rng):
    adj, mgen, kmet, kmgen, rb = pick(rng, METALS)
    gen, prep, acc, kgen, kdat, knom, rho = pick(rng, LIQUIDS)
    V = pick(rng, [50, 80, 100, 120, 150, 200, 250, 400, 500, 800, 1000])
    Vm = V * 1e-6
    return dict(
        ru=f"{adj} брусок объёмом {V} см³ полностью погружён в {acc}. "
           f"Найдите действующую на него выталкивающую силу (плотность {mgen} {rb} кг/м³, плотность "
           f"{gen} {rho} кг/м³, g = 10 м/с²). Ответ дайте в ньютонах, округлив до сотых.",
        kk=f"Көлемі {V} см³ {kmet} білеуше {kdat} толық батырылған. "
           f"Оған әсер ететін кері итеруші күшті табыңыз ({kmgen} тығыздығы {rb} кг/м³, {kgen} "
           f"тығыздығы {rho} кг/м³, g = 10 м/с²). Жауабын ньютонмен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(rho * 10 * Vm),
        errors={
            "body_density_used": fmt(rb * 10 * Vm),
            "volume_units": fmt(rho * 10 * V * 1e-3),
            "g_missing": fmt(rho * Vm),
        })


def p_motional_emf(rng):
    B = pick(rng, [0.05, 0.1, 0.2, 0.25, 0.4, 0.5, 0.8, 1, 1.2])
    l = pick(rng, [10, 20, 25, 30, 40, 50, 60, 80])
    v = rng.randint(2, 25)
    a = pick(rng, [30, 45, 60, 90])
    E = B * l / 100 * v * math.sin(math.radians(a))
    return dict(
        ru=f"Проводник длиной {l} см движется в однородном магнитном поле с индукцией {num(B)} Тл со "
           f"скоростью {v} м/с, направленной под углом {a}° к линиям индукции. Найдите ЭДС индукции "
           f"на концах проводника. Ответ дайте в вольтах, округлив до сотых.",
        kk=f"Ұзындығы {l} см өткізгіш индукциясы {num(B)} Тл біртекті магнит өрісінде {v} м/с "
           f"жылдамдықпен қозғалады, жылдамдық индукция сызықтарымен {a}° бұрыш жасайды. Өткізгіштің "
           f"ұштарындағы индукция ЭҚК-ін табыңыз. Жауабын вольтпен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(E),
        errors={
            "angle_ignored": fmt(B * l / 100 * v),
            "cos_instead_of_sin": fmt(B * l / 100 * v * math.cos(math.radians(a))),
            "centimeters_not_meters": fmt(B * l * v * math.sin(math.radians(a))),
        })

# ================================================================= ХИМИЯ

FORMULAS = ["H₂SO₄", "Ca(OH)₂", "Al₂(SO₄)₃", "Fe(NO₃)₃", "Ca₃(PO₄)₂", "Mg(OH)₂", "Na₂CO₃", "KMnO₄",
            "Ba(NO₃)₂", "(NH₄)₂SO₄", "Al(OH)₃", "Fe₂(SO₄)₃", "Zn(NO₃)₂", "CaCl₂", "AlCl₃", "Na₃PO₄",
            "K₂Cr₂O₇", "Mg₃(PO₄)₂", "NH₄Cl", "FeCl₃", "Ca(HCO₃)₂", "Cu(NO₃)₂", "Ba(OH)₂", "K₃PO₄"]


def c_molar_mass(rng):
    f = pick(rng, FORMULAS)
    errs = {"indices_ignored": fmt(molar(f, "noindex"), 1),
            "atomic_number_used": fmt(molar(f, table=Z), 1)}
    if "(" in f:
        errs["bracket_index"] = fmt(molar(f, "bracket"), 1)
    return dict(
        ru=f"Вычислите молярную массу вещества {f}. Относительные атомные массы округлите до целых, "
           f"для хлора возьмите 35,5. Ответ дайте в г/моль.",
        kk=f"{f} қосылысының молярлық массасын есептеңіз. Салыстырмалы атомдық массаларды бүтін санға "
           f"дейін дөңгелектеп алыңыз, хлор үшін 35,5. Жауабын г/моль-мен жазыңыз.",
        ans=fmt(molar(f), 1), errors=errs)


SOLUTES = ["NaOH", "NaCl", "KOH", "H₂SO₄", "C₆H₁₂O₆", "KNO₃", "HNO₃", "CuSO₄", "Na₂CO₃", "KCl"]


def c_molar_concentration(rng):
    f = pick(rng, SOLUTES)
    M = molar(f)
    V = pick(rng, [100, 200, 250, 400, 500, 800])
    m = pick(rng, [2, 4, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50])
    C = m / M / (V / 1000)
    return dict(
        ru=f"В воде растворили {m} г {f} и получили {V} мл раствора. Найдите молярную концентрацию "
           f"раствора. Ответ дайте в моль/л, округлив до сотых.",
        kk=f"{m} г {f} суда ерітіліп, {V} мл ерітінді алынды. Ерітіндінің молярлық концентрациясын "
           f"табыңыз. Жауабын моль/л-мен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(C),
        errors={
            "milliliters_not_liters": fmt(m / M / V),
            "mass_not_moles": fmt(m / (V / 1000)),
            "volume_ignored": fmt(m / M),
        })


REACTIONS = [  # уравнение, реагент, коэф., продукт, коэф.
    ("CaCO₃ → CaO + CO₂", "CaCO₃", 1, "CaO", 1),
    ("2KClO₃ → 2KCl + 3O₂", "KClO₃", 2, "O₂", 3),
    ("Fe₂O₃ + 3H₂ → 2Fe + 3H₂O", "Fe₂O₃", 1, "Fe", 2),
    ("N₂ + 3H₂ → 2NH₃", "N₂", 1, "NH₃", 2),
    ("2H₂O₂ → 2H₂O + O₂", "H₂O₂", 2, "O₂", 1),
    ("Zn + 2HCl → ZnCl₂ + H₂", "HCl", 2, "ZnCl₂", 1),
    ("4P + 5O₂ → 2P₂O₅", "P", 4, "P₂O₅", 2),
    ("2Al + 6HCl → 2AlCl₃ + 3H₂", "Al", 2, "H₂", 3),
    ("2NaOH + H₂SO₄ → Na₂SO₄ + 2H₂O", "NaOH", 2, "Na₂SO₄", 1),
    ("CuO + H₂ → Cu + H₂O", "CuO", 1, "Cu", 1),
    ("Fe + S → FeS", "Fe", 1, "FeS", 1),
    ("2Mg + O₂ → 2MgO", "Mg", 2, "MgO", 2),
    ("2KClO₃ → 2KCl + 3O₂", "KClO₃", 2, "KCl", 2),
    ("N₂ + 3H₂ → 2NH₃", "H₂", 3, "NH₃", 2),
]


def c_product_yield(rng):
    eq, R, cr, P, cp = pick(rng, REACTIONS)
    Mr, Mp = molar(R), molar(P)
    nr = pick(rng, [0.2, 0.4, 0.5, 1, 1.5, 2, 2.5, 3, 4])
    mr = round(nr * Mr, 1)
    th = mr / Mr * cp / cr * Mp
    mp = round(th * rng.uniform(0.55, 0.95), 1)
    eta = mp / th * 100
    errs = {"yield_inverted": fmt(th / mp * 100, 1), "mass_instead_of_moles": fmt(mp / mr * 100, 1)}
    if cp != cr:
        errs["coefficients_ignored"] = fmt(mp / (mr / Mr * Mp) * 100, 1)
    return dict(
        ru=f"По реакции {eq} из {num(mr)} г {R} получили {num(mp)} г {P}. Найдите практический выход "
           f"продукта. Ответ дайте в процентах, округлив до десятых.",
        kk=f"{eq} реакциясы бойынша {num(mr)} г {R} жұмсалып, {num(mp)} г {P} алынды. Өнімнің "
           f"практикалық шығымын табыңыз. Жауабын пайызбен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(eta, 1), errors=errs)


def c_product_mass(rng):
    eq, R, cr, P, cp = pick(rng, REACTIONS)
    Mr, Mp = molar(R), molar(P)
    nr = pick(rng, [0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1, 1.2, 1.5, 2, 3])
    mr = round(nr * Mr, 1)
    mp = mr / Mr * cp / cr * Mp
    errs = {"mass_conserved_per_substance": fmt(mr, 1)}
    if cp != cr:
        errs["coefficients_ignored"] = fmt(mr / Mr * Mp, 1)
        errs["coefficient_ratio_inverted"] = fmt(mr / Mr * cr / cp * Mp, 1)
    else:
        errs["molar_masses_swapped"] = fmt(mr / Mp * Mr, 1)
    return dict(
        ru=f"Какая масса {P} образуется по реакции {eq}, если в реакцию вступило {num(mr)} г {R}? "
           f"Ответ дайте в граммах, округлив до десятых.",
        kk=f"{eq} реакциясына {num(mr)} г {R} түссе, түзілетін {P} массасы қандай? "
           f"Жауабын граммен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(mp, 1), errors=errs)


def c_base_ph(rng):
    f, k = pick(rng, [("NaOH", 1), ("KOH", 1), ("Ba(OH)₂", 2)])
    c = pick(rng, [0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001, 0.0005, 0.0001])
    oh = c * k
    errs = {"poh_as_ph": fmt(-math.log10(oh)), "poh_added": fmt(14 - math.log10(oh))}
    if k == 2:
        errs["hydroxide_count_ignored"] = fmt(14 + math.log10(c))
    return dict(
        ru=f"Найдите pH раствора {f} с концентрацией {num(c)} моль/л (диссоциация полная, 25 °C). "
           f"Ответ округлите до сотых.",
        kk=f"Концентрациясы {num(c)} моль/л {f} ерітіндісінің pH мәнін табыңыз (диссоциация толық, 25 °C). "
           f"Жауабын жүздікке дейін дөңгелектеңіз.",
        ans=fmt(14 + math.log10(oh)), errors=errs)


GASES = ["CO₂", "SO₂", "NH₃", "CH₄", "Cl₂", "NO₂", "C₂H₆", "C₃H₈", "O₂", "N₂", "H₂S", "C₂H₂", "C₄H₁₀", "NO"]


def c_relative_density(rng):
    g = pick(rng, GASES)
    M = molar(g)
    if rng.random() < 0.5:
        ans = M / 2
        ru = f"Найдите относительную плотность газа {g} по водороду. Ответ округлите до сотых."
        kk = f"{g} газының сутек бойынша салыстырмалы тығыздығын табыңыз. Жауабын жүздікке дейін дөңгелектеңіз."
        errs = {"hydrogen_as_atom": fmt(M / 1), "density_inverted": fmt(2 / M)}
    else:
        ans = M / 29
        ru = (f"Найдите относительную плотность газа {g} по воздуху (средняя молярная масса воздуха "
              f"29 г/моль). Ответ округлите до сотых.")
        kk = (f"{g} газының ауа бойынша салыстырмалы тығыздығын табыңыз (ауаның орташа молярлық массасы "
              f"29 г/моль). Жауабын жүздікке дейін дөңгелектеңіз.")
        errs = {"density_inverted": fmt(29 / M), "air_as_oxygen": fmt(M / 32)}
    return dict(ru=ru, kk=kk, ans=fmt(ans), errors=errs)


THERMO = [("C + O₂ → CO₂ + 393 кДж", "C", 1, 393),
          ("2H₂ + O₂ → 2H₂O + 572 кДж", "H₂", 2, 572),
          ("CH₄ + 2O₂ → CO₂ + 2H₂O + 890 кДж", "CH₄", 1, 890),
          ("S + O₂ → SO₂ + 297 кДж", "S", 1, 297),
          ("4P + 5O₂ → 2P₂O₅ + 3010 кДж", "P", 4, 3010),
          ("2Mg + O₂ → 2MgO + 1204 кДж", "Mg", 2, 1204),
          ("4Al + 3O₂ → 2Al₂O₃ + 3352 кДж", "Al", 4, 3352),
          ("C₂H₅OH + 3O₂ → 2CO₂ + 3H₂O + 1374 кДж", "C₂H₅OH", 1, 1374)]


def c_thermochemical(rng):
    eq, X, k, Q = pick(rng, THERMO)
    M = molar(X)
    n = pick(rng, [0.25, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5])
    m = round(n * M, 1)
    ans = m / M / k * Q
    errs = {"mass_as_moles": fmt(m / k * Q, 1), "heat_per_gram_inverted": fmt(Q / m, 1)}
    if k != 1:
        errs["coefficient_ignored"] = fmt(m / M * Q, 1)
    return dict(
        ru=f"По термохимическому уравнению {eq} вычислите, сколько теплоты выделится при сгорании "
           f"{num(m)} г {X}. Ответ дайте в кДж, округлив до десятых.",
        kk=f"{eq} термохимиялық теңдеуі бойынша {num(m)} г {X} жанғанда қанша жылу бөлінетінін "
           f"есептеңіз. Жауабын кДж-мен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(ans, 1), errors=errs)


def c_vant_hoff(rng):
    g = pick(rng, [2, 3, 4, 2.5])
    T1 = pick(rng, [10, 20, 25, 30, 40, 50])
    dT = pick(rng, [20, 30, 40, 50])
    T2 = T1 + dT
    k = dT // 10
    if rng.random() < 0.5:
        ans = g ** k
        ru = (f"Температурный коэффициент скорости реакции равен {num(g)}. Во сколько раз возрастёт "
              f"скорость реакции при повышении температуры с {T1} °C до {T2} °C? Ответ округлите до десятых.")
        kk = (f"Реакция жылдамдығының температуралық коэффициенті γ = {num(g)}. {T1} °C температурамен "
              f"салыстырғанда {T2} °C температурада реакция жылдамдығы неше есе артады? "
              f"Жауабын ондыққа дейін дөңгелектеңіз.")
        errs = {"linear_instead_of_power": fmt(g * k, 1), "exponent_not_divided_by_10": fmt(g ** (dT / 5) if g ** (dT / 5) < 1e7 else None, 1),
                "power_off_by_one": fmt(g ** (k - 1), 1)}
        errs = {e: v for e, v in errs.items() if v}
        return dict(ru=ru, kk=kk, ans=fmt(ans, 1), errors=errs)
    t = pick(rng, [40, 60, 80, 90, 120, 160, 180, 240, 300])
    ans = t / g ** k
    ru = (f"При {T1} °C реакция заканчивается за {t} мин. За сколько минут она закончится при {T2} °C, "
          f"если температурный коэффициент скорости γ = {num(g)}? Ответ округлите до десятых.")
    kk = (f"{T1} °C температурада реакция {t} минутта аяқталады. Жылдамдықтың температуралық "
          f"коэффициенті γ = {num(g)} болса, {T2} °C температурада реакция неше минутта аяқталады? "
          f"Жауабын ондыққа дейін дөңгелектеңіз.")
    return dict(ru=ru, kk=kk, ans=fmt(ans, 1), errors={
        "time_multiplied": fmt(t * g ** k, 1),
        "linear_instead_of_power": fmt(t / (g * k), 1),
    })


ELECTROLYTES = [("C₆H₁₂O₆", 1), ("C₁₂H₂₂O₁₁", 1), ("NaCl", 2), ("KCl", 2), ("CaCl₂", 3), ("MgCl₂", 3)]
DISS = {1: ("вещество — неэлектролит", "зат — бейэлектролит"),
        2: ("диссоциация полная", "диссоциация толық"),
        3: ("диссоциация полная", "диссоциация толық")}


def c_osmotic_pressure(rng):
    f, i = pick(rng, ELECTROLYTES)
    M = molar(f)
    V = pick(rng, [0.5, 1, 2, 2.5, 5])
    m = round(pick(rng, [0.05, 0.1, 0.2, 0.25, 0.5]) * M * V, 1)
    t = pick(rng, [0, 17, 20, 25, 27, 37])
    C = m / M / V * 1000           # моль/м³
    ans = i * C * 8.314 * (t + 273) / 1000
    dru, dkk = DISS[i]
    errs = {"mass_not_moles": fmt(i * m / V * 1000 * 8.314 * (t + 273) / 1000, 1)}
    if t:
        errs["celsius_not_kelvin"] = fmt(i * C * 8.314 * t / 1000, 1)
    if i > 1:
        errs["vant_hoff_factor_ignored"] = fmt(C * 8.314 * (t + 273) / 1000, 1)
    return dict(
        ru=f"В {num(V)} л раствора содержится {num(m)} г {f}. Вычислите осмотическое давление раствора "
           f"при {t} °C (R = 8,314 Дж/(моль·К), {dru}). Ответ дайте в кПа, округлив до десятых.",
        kk=f"{num(V)} л ерітіндіде {num(m)} г {f} бар. {t} °C температурада ерітіндінің осмостық қысымын "
           f"есептеңіз (R = 8,314 Дж/(моль·К), {dkk}). Жауабын кПа-мен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(ans, 1), errors=errs)


FREEZE = [("CO(NH₂)₂", 1), ("C₆H₁₂O₆", 1), ("C₃H₈O₃", 1), ("NaCl", 2), ("KCl", 2), ("CaCl₂", 3)]


def c_freezing_point(rng):
    f, i = pick(rng, FREEZE)
    M = molar(f)
    mw = pick(rng, [100, 200, 250, 400, 500, 1000])
    m = round(pick(rng, [0.1, 0.2, 0.25, 0.4, 0.5, 1]) * M * mw / 1000, 1)
    dT = i * 1.86 * (m / M) / (mw / 1000)
    dru, dkk = DISS[i]
    errs = {"depression_sign": fmt(dT),
            "solution_mass_instead_of_solvent": fmt(-i * 1.86 * (m / M) / ((mw + m) / 1000))}
    if i > 1:
        errs["vant_hoff_factor_ignored"] = fmt(-dT / i)
    return dict(
        ru=f"В {mw} г воды растворили {num(m)} г {f}. Найдите температуру замерзания раствора "
           f"(криоскопическая константа воды 1,86 К·кг/моль, {dru}). Ответ дайте в °C, округлив до сотых.",
        kk=f"{mw} г суда {num(m)} г {f} ерітілді. Ерітіндінің қату температурасын табыңыз (судың "
           f"криоскопиялық тұрақтысы 1,86 К·кг/моль, {dkk}). Жауабын °C-пен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(-dT), errors=errs)

# ================================================================= ИНФОРМАТИКА

BASES = {2: ("двоичную", "екілік"), 3: ("троичную", "үштік"), 5: ("пятеричную", "бестік"),
         8: ("восьмеричную", "сегіздік")}


def to_base(n, b):
    s = ""
    while n:
        s = str(n % b) + s
        n //= b
    return s or "0"


def i_decimal_to_base(rng):
    b = pick(rng, [2, 2, 3, 5, 8])
    n = rng.randint(20, 1000 if b != 2 else 500)
    s = to_base(n, b)
    ru_b, kk_b = BASES[b]
    errs = {"remainders_not_reversed": s[::-1]}
    if "0" in s:
        errs["zeros_dropped"] = s.replace("0", "")
    if b != 2:
        errs["wrong_base_binary"] = to_base(n, 2)
    else:
        errs["digit_lost"] = s[:-1]
    return dict(
        ru=f"Переведите число {n} из десятичной системы счисления в {ru_b} систему.",
        kk=f"{n} санын ондық санау жүйесінен {kk_b} санау жүйесіне аударыңыз.",
        ans=s, errors=errs)


def i_transfer_time(rng):
    while True:
        mb = rng.random() < 0.5
        a = rng.randint(1, 6) if mb else rng.randint(4, 12)   # объём 2^a Мбайт или Кбайт
        size = 2 ** a
        bits = size * (2 ** 23 if mb else 2 ** 13)
        v = 2 ** rng.randint(13, 22)
        t = bits / v
        if t.is_integer() and 2 <= t <= 4096:
            break
    unit = "Мбайт" if mb else "Кбайт"
    errs = {"bits_vs_bytes": fmt(t / 8),
            "kilo_as_1000": fmt(size * (8e6 if mb else 8e3) / v)}
    if mb:
        errs["megabyte_as_kilobyte"] = fmt(t / 1024)
    return dict(
        ru=f"Файл размером {size} {unit} передаётся по каналу связи со скоростью {v} бит/с. "
           f"За сколько секунд будет передан файл?",
        kk=f"Көлемі {size} {unit} файл байланыс арнасы арқылы {v} бит/с жылдамдықпен жіберіледі. "
           f"Файл неше секундта жіберіледі?",
        ans=fmt(t), errors=errs)


def i_audio_size(rng):
    stereo = rng.random() < 0.5
    f = pick(rng, [8, 11, 16, 22, 32, 44, 48])
    depth = pick(rng, [8, 16, 24])
    t = pick(rng, [5, 10, 15, 20, 30, 45, 60, 90, 120])
    ch = 2 if stereo else 1
    bits = ch * f * 1000 * depth * t
    ans = bits / 8 / 1024
    errs = {"bits_vs_bytes": fmt(bits / 1024, 0), "kilobyte_as_1000": fmt(bits / 8 / 1000, 0)}
    if stereo:
        errs["channels_ignored"] = fmt(ans / 2, 0)
    ru_m, kk_m = ("Стереозапись", "Стерео дыбыс жазу") if stereo else ("Монозапись", "Моно дыбыс жазу")
    return dict(
        ru=f"{ru_m} звука ведётся с частотой дискретизации {f} кГц и глубиной кодирования {depth} бит. "
           f"Запись длится {t} с, сжатие не используется. Каков объём полученного файла в Кбайтах? "
           f"Ответ округлите до целых.",
        kk=f"{kk_m} дискреттеу жиілігі {f} кГц, кодтау тереңдігі {depth} бит болатындай жүргізіледі. "
           f"Жазба {t} с созылады, сығу қолданылмайды. Алынған файлдың көлемі неше Кбайт? "
           f"Жауабын бүтін санға дейін дөңгелектеңіз.",
        ans=fmt(ans, 0), errors=errs)


def huffman_cost(freqs):
    import heapq
    h = list(freqs)
    heapq.heapify(h)
    cost = 0
    while len(h) > 1:
        a, b = heapq.heappop(h), heapq.heappop(h)
        cost += a + b
        heapq.heappush(h, a + b)
    return cost


def i_huffman(rng):
    k = rng.randint(4, 6)
    letters = "ABCDEF"[:k]
    freqs = [rng.randint(1, 25) for _ in range(k)]
    N = sum(freqs)
    desc = sorted(freqs, reverse=True)
    rank = sum(f * min(i + 1, k - 1) for i, f in enumerate(desc))
    lst = ", ".join(f"{c} — {f}" for c, f in zip(letters, freqs))
    return dict(
        ru=f"Сообщение состоит из символов со следующими частотами: {lst}. Сколько бит займёт "
           f"сообщение, если закодировать его кодом Хаффмана?",
        kk=f"Хабарлама келесі жиіліктегі символдардан тұрады: {lst}. Хабарламаны Хаффман кодымен "
           f"кодтағанда ол неше бит алады?",
        ans=str(huffman_cost(freqs)),
        errors={
            "fixed_length_code": str(N * math.ceil(math.log2(k))),
            "lengths_by_rank": str(rank),
            "symbol_count_instead_of_bits": str(N),
        })


def i_grid_paths(rng):
    m, n = rng.randint(2, 8), rng.randint(2, 8)
    return dict(
        ru=f"Робот стоит в левой верхней клетке поля размером {m}×{n} клеток. За один ход он "
           f"перемещается на одну клетку вправо или на одну клетку вниз. Сколько существует различных "
           f"путей робота в правую нижнюю клетку?",
        kk=f"Робот өлшемі {m}×{n} торлы алаңның сол жақ жоғарғы торында тұр. Бір жүрісте ол бір торға "
           f"оңға немесе бір торға төмен жылжиды. Робот оң жақ төменгі торға неше түрлі жолмен жете алады?",
        ans=str(math.comb(m + n - 2, m - 1)),
        errors={
            "cells_count": str(m * n),
            "grid_size_off_by_one": str(math.comb(m + n, m)),
            "all_move_sequences": str(2 ** (m + n - 2)),
        })


def euclid_div_steps(a, b):
    s = 0
    while b:
        a, b = b, a % b
        s += 1
    return s


def euclid_sub_steps(a, b):
    s = 0
    while a != b:
        a, b = (a - b, b) if a > b else (a, b - a)
        s += 1
    return s


def i_euclid_steps(rng):
    while True:
        a, b = rng.randint(30, 999), rng.randint(10, 400)
        if a > b and euclid_div_steps(a, b) >= 3:
            break
    return dict(
        ru=f"Сколько операций деления с остатком выполнит алгоритм Евклида при вычислении НОД({a}, {b}), "
           f"включая последнее деление, которое даёт остаток 0?",
        kk=f"ЕҮОБ({a}, {b}) есептегенде Евклид алгоритмі қалдықпен бөлуді неше рет орындайды "
           f"(қалдығы 0 болатын соңғы бөлуді қоса)?",
        ans=str(euclid_div_steps(a, b)),
        errors={
            "subtraction_steps_counted": str(euclid_sub_steps(a, b)),
            "gcd_instead_of_steps": str(math.gcd(a, b)),
            "last_division_not_counted": str(euclid_div_steps(a, b) - 1),
        })


RPN_SHAPES = ["ab1cd23", "ab1c2d3", "abc12d3", "abcd123"]


def rpn_eval(tokens, swap=False):
    st = []
    for t in tokens:
        if t in "+-*":
            y, x = st.pop(), st.pop()
            if swap:
                x, y = y, x
            st.append(x + y if t == "+" else x - y if t == "-" else x * y)
        else:
            st.append(int(t))
    return st[0]


def i_rpn(rng):
    while True:
        shape = pick(rng, RPN_SHAPES)
        nums = [str(rng.randint(1, 9)) for _ in range(4)]
        ops = [pick(rng, "+-*") for _ in range(3)]
        if "-" not in ops:
            continue
        toks, ni = [], 0
        for ch in shape:
            if ch in "abcd":
                toks.append(nums[ni]); ni += 1
            else:
                toks.append(ops[int(ch) - 1])
        break
    v = rpn_eval(toks)
    seq = rpn_eval([nums[0], nums[1], ops[0], nums[2], ops[1], nums[3], ops[2]])
    expr = " ".join(toks)
    return dict(
        ru=f"Вычислите значение выражения, записанного в обратной польской записи: {expr}",
        kk=f"Кері поляк жазбасында берілген өрнектің мәнін есептеңіз: {expr}",
        ans=num(v),
        errors={"operand_order_swapped": num(rpn_eval(toks, swap=True)),
                "read_left_to_right": num(seq)})


def i_complexity_scaling(rng):
    k = pick(rng, [2, 3])
    n1 = pick(rng, [500, 1000, 2000, 5000, 10000])
    ratio = pick(rng, [2, 3, 4, 5, 10])
    n2 = n1 * ratio
    t1 = pick(rng, [0.2, 0.5, 1, 1.5, 2, 3, 4])
    sup = "²" if k == 2 else "³"
    return dict(
        ru=f"Программа с временной сложностью O(n{sup}) обрабатывает массив из {n1} элементов за "
           f"{num(t1)} с. За сколько секунд она обработает массив из {n2} элементов? Ответ округлите до десятых.",
        kk=f"Уақыттық күрделілігі O(n{sup}) бағдарлама {n1} элементтен тұратын массивті {num(t1)} с ішінде "
           f"өңдейді. {n2} элементтен тұратын массивті ол неше секундта өңдейді? "
           f"Жауабын ондыққа дейін дөңгелектеңіз.",
        ans=fmt(t1 * ratio ** k, 1),
        errors={
            "linear_scaling": fmt(t1 * ratio, 1),
            "wrong_exponent": fmt(t1 * ratio ** (5 - k), 1),
            "ratio_times_exponent": fmt(t1 * ratio * k, 1),
        })


def i_binary_tree(rng):
    h = rng.randint(2, 11)
    head_ru = (f"Совершенное двоичное дерево (все уровни заполнены полностью) имеет высоту {h}; высота — "
               f"число рёбер на пути от корня до самого глубокого листа.")
    head_kk = (f"Толық екілік ағаштың (барлық деңгейлері түйіндерге толы) биіктігі {h}; биіктік — "
               f"түбірден ең терең жапыраққа дейінгі жолдағы қабырғалар саны.")
    if rng.random() < 0.5:
        return dict(ru=head_ru + " Сколько всего вершин в дереве?",
                    kk=head_kk + " Ағашта барлығы неше түйін бар?",
                    ans=str(2 ** (h + 1) - 1),
                    errors={"height_off_by_one": str(2 ** h - 1),
                            "leaves_instead_of_nodes": str(2 ** h),
                            "minus_one_forgotten": str(2 ** (h + 1))})
    return dict(ru=head_ru + " Сколько в нём листьев?",
                kk=head_kk + " Ағашта неше жапырақ бар?",
                ans=str(2 ** h),
                errors={"height_off_by_one": str(2 ** (h + 1)),
                        "nodes_instead_of_leaves": str(2 ** (h + 1) - 1),
                        "linear_growth": str(2 * h)})


def stairs(n, steps):
    w = [1] + [0] * n
    for i in range(1, n + 1):
        w[i] = sum(w[i - s] for s in steps if i - s >= 0)
    return w[n]


def i_stairs_dp(rng):
    three = rng.random() < 0.4
    n = rng.randint(5, 15 if three else 22)
    steps = (1, 2, 3) if three else (1, 2)
    jr = "1, 2 или 3 ступеньки" if three else "1 или 2 ступеньки"
    jk = "1, 2 немесе 3 сатыға" if three else "1 немесе 2 сатыға"
    errs = {"recurrence_shifted": str(stairs(n - 1, steps)),
            "all_subsets": str(2 ** (n - 1))}
    if three:
        errs["step_set_ignored"] = str(stairs(n, (1, 2)))
    else:
        errs["recurrence_shifted_up"] = str(stairs(n + 1, steps))
    return dict(
        ru=f"Кузнечик прыгает вверх по ступенькам лестницы: за один прыжок он поднимается на {jr}. "
           f"Сколькими способами он может подняться с земли на {n}-ю ступеньку?",
        kk=f"Шегіртке баспалдақтың сатыларымен жоғары секіреді: бір секіргенде {jk} көтеріледі. "
           f"Ол жерден {n}-сатыға неше тәсілмен жете алады?",
        ans=str(stairs(n, steps)), errors=errs)

# ================================================================= реестр тем

TOPICS = [
    # математика
    ("math", SCHOOL, "сложные проценты", m_compound_interest),
    ("math", SCHOOL, "сумма арифметической прогрессии", m_arithmetic_sum),
    ("math", SCHOOL, "площадь треугольника по двум сторонам и углу", m_triangle_area),
    ("math", UNI, "производная частного", m_quotient_derivative),
    ("math", SCHOOL, "классическая вероятность с двумя кубиками", m_dice_probability),
    ("math", SCHOOL, "показательное уравнение", m_exponential_equation),
    ("math", SCHOOL, "объём конуса", m_cone_volume),
    ("math", UNI, "определитель матрицы 3×3", m_determinant3),
    ("math", UNI, "площадь фигуры между параболой и прямой", m_area_parabola_line),
    ("math", SCHOOL, "уравнение касательной", m_tangent_intercept),
    # физика
    ("physics", SCHOOL, "равноускоренное движение", p_uniform_acceleration),
    ("physics", SCHOOL, "закон Ома для полной цепи", p_ohm_full_circuit),
    ("physics", SCHOOL, "мощность при подъёме груза", p_lifting_power),
    ("physics", SCHOOL, "КПД электронагревателя", p_heater_efficiency),
    ("physics", SCHOOL, "нагревание и плавление льда", p_ice_melting),
    ("physics", SCHOOL, "период математического маятника", p_math_pendulum),
    ("physics", SCHOOL, "гидростатическое давление", p_liquid_pressure),
    ("physics", SCHOOL, "закон Кулона", p_coulomb),
    ("physics", SCHOOL, "сила Архимеда", p_archimedes),
    ("physics", UNI, "ЭДС индукции в движущемся проводнике", p_motional_emf),
    # химия
    ("chemistry", SCHOOL, "молярная масса вещества", c_molar_mass),
    ("chemistry", SCHOOL, "молярная концентрация раствора", c_molar_concentration),
    ("chemistry", SCHOOL, "практический выход продукта", c_product_yield),
    ("chemistry", SCHOOL, "масса продукта по уравнению реакции", c_product_mass),
    ("chemistry", SCHOOL, "pH раствора щёлочи", c_base_ph),
    ("chemistry", SCHOOL, "относительная плотность газа", c_relative_density),
    ("chemistry", SCHOOL, "расчёт по термохимическому уравнению", c_thermochemical),
    ("chemistry", SCHOOL, "правило Вант-Гоффа", c_vant_hoff),
    ("chemistry", UNI, "осмотическое давление", c_osmotic_pressure),
    ("chemistry", UNI, "понижение температуры замерзания раствора", c_freezing_point),
    # информатика
    ("informatics", SCHOOL, "перевод из десятичной системы в другую", i_decimal_to_base),
    ("informatics", SCHOOL, "время передачи файла", i_transfer_time),
    ("informatics", SCHOOL, "объём звукового файла", i_audio_size),
    ("informatics", UNI, "кодирование Хаффмана", i_huffman),
    ("informatics", SCHOOL, "число путей робота в клетчатом поле", i_grid_paths),
    ("informatics", UNI, "число шагов алгоритма Евклида", i_euclid_steps),
    ("informatics", UNI, "обратная польская запись", i_rpn),
    ("informatics", UNI, "оценка времени по сложности алгоритма", i_complexity_scaling),
    ("informatics", UNI, "совершенное двоичное дерево", i_binary_tree),
    ("informatics", UNI, "динамическое программирование: лестница", i_stairs_dp),
]


# третий круг: отдельный список, в TOPICS по умолчанию не входит (первый круг остаётся прежним байт-в-байт)
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import gen_tasks_r3  # noqa: E402

gen_tasks_r3.bind(types.SimpleNamespace(fmt=fmt, num=num, frac=frac, pick=pick, lin=lin, poly2=poly2,
                                        molar=molar, SUB=SUB))
TOPICS_R3 = gen_tasks_r3.TOPICS_R3
P_CORRECT_R3 = 0.30       # у третьего круга верных ответов ученика не меньше четверти


def known_topics():
    seen = set()
    for name in ("train.csv", "check.csv"):
        p = HERE.parent / name
        if p.exists():
            with open(p, encoding="utf-8") as fh:
                seen |= {r["topic"].strip().lower() for r in csv.DictReader(fh)}
    return seen


def select_topics(spec):
    """«a,b,c» или «@файл» -> подсписок TOPICS в исходном порядке; тема — название
    (без учёта регистра) или имя функции. Неизвестная тема — ошибка."""
    if spec.startswith("@"):
        names = Path(spec[1:]).read_text(encoding="utf-8").splitlines()
    else:
        names = spec.split(",")
    names = [n.strip() for n in names if n.strip() and not n.strip().startswith("#")]
    index = {}
    for t in TOPICS + TOPICS_R3:
        index[t[2].lower()] = t
        index[t[3].__name__.lower()] = t
    unknown = [n for n in names if n.lower() not in index]
    if unknown:
        raise SystemExit(f"неизвестные темы: {unknown}; есть: {[t[3].__name__ for t in TOPICS]}")
    chosen = {id(index[n.lower()]) for n in names}
    return [t for t in TOPICS + TOPICS_R3 if id(t) in chosen]


def read_tasks(path):
    if not path or not Path(path).exists():
        return set()
    with open(path, encoding="utf-8") as fh:
        return {r["task"] for r in csv.DictReader(fh)}


def build(topics=None, per_topic=PER_TOPIC, seed=SEED, id_start=ID_START, exclude=frozenset()):
    """По умолчанию — все темы, как в первом круге (тот же файл байт-в-байт).
    exclude — тексты задач, которые не повторять (например, из первого круга)."""
    topics = TOPICS if topics is None else topics
    rng = random.Random(seed)
    old = known_topics()
    clash = [t for _, _, t, _ in topics if t.lower() in old]
    assert not clash, f"темы уже есть в открытых данных: {clash}"
    r3 = {id(t) for t in TOPICS_R3}
    bad = {t[2]: gen_tasks_r3.leaks(t[2]) for t in topics if id(t) in r3 and gen_tasks_r3.leaks(t[2])}
    assert not bad, f"темы пересекаются с проверочными наборами: {bad}"
    rows, nid = [], id_start
    for topic_t in topics:
        subject, level, topic, gen = topic_t
        seen, short = set(), 0
        langs = ["ru", "kk"] * (per_topic // 2)
        rng.shuffle(langs)
        for lang in langs:
            for _ in range(500):
                t = gen(rng)
                errs = {e: v for e, v in t["errors"].items()
                        if v is not None and v != t["ans"] and v not in ("0", "−0")}
                if t[lang] not in seen and t[lang] not in exclude and errs:
                    break
            else:
                if not exclude:
                    raise RuntimeError(f"не удалось сгенерировать задачу: {topic}")
                # с exclude новых задач у темы может не хватить: берём сколько есть
                short += 1
                continue
            seen.add(t[lang])
            if rng.random() < (P_CORRECT_R3 if id(topic_t) in r3 else P_CORRECT):
                student, etype = t["ans"], ""
            else:
                etype = pick(rng, sorted(errs))
                student = errs[etype]
            rows.append({
                "id": nid, "subject": subject, "level": level, "topic": topic, "language": lang,
                "task": t[lang], "correct_answer": t["ans"], "student_answer": student,
                "is_correct": "true" if student == t["ans"] else "false", "error_type": etype,
                "ref_diagnosis": "", "ref_hints": "", "ref_check": "",
            })
            nid += 1
        if short:
            print(f"«{topic}»: новых (не из --exclude) задач не хватило, недобор {short} из {per_topic}")
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--topics", default="",
                    help="темы через запятую (название или имя функции) или @файл; по умолчанию все")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--per-topic", type=int, default=PER_TOPIC, help="задач на тему (ru и kk поровну)")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--id-start", type=int, default=ID_START)
    ap.add_argument("--exclude", type=Path, default=OUT,
                    help="CSV задач, которые не повторять (по тексту); при записи в него самого не действует")
    ap.add_argument("--list", action="store_true", help="показать темы и выйти")
    args = ap.parse_args(argv)
    if args.list:
        for subject, level, topic, gen in TOPICS + TOPICS_R3:
            print(f"{gen.__name__:<26}{subject:<12}{topic}")
        return
    topics = select_topics(args.topics) if args.topics else TOPICS
    same = args.out.resolve() == args.exclude.resolve()
    exclude = frozenset() if same else read_tasks(args.exclude)
    rows = build(topics, args.per_topic, args.seed, args.id_start, exclude)
    with open(args.out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    n_ok = sum(r["is_correct"] == "true" for r in rows)
    print(f"{len(rows)} записей, тем {len(topics)}, верных ответов {n_ok} -> {args.out}")


if __name__ == "__main__":
    main()
