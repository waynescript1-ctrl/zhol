"""Третий круг генераторов задач: темы, которых нет ни в обучении, ни в проверочных наборах.

Подключается из gen_tasks.py (bind + список TOPICS_R3; запуск с
  python data/synth/gen_tasks.py --topics @data/synth/topics_r3.txt --out data/synth/tasks_r3.csv \\
         --seed 20261210 --id-start 80001).
Верный ответ и ошибочные ответы ученика считает код; условия на ru и kk. В казахском тексте округление
выражено словами «… дейін жуықтап жазыңыз» (не «дөңгелектеңіз»). Утечки в проверочные наборы закрывает
leaks(): тема не должна совпадать по ключевым словам с темами data/eval/unseen_courses.csv,
data/synth/holdout_topics.csv и data/check.csv (а также data/train.csv).
"""
import csv
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

SCHOOL, UNI = "старшая школа", "вуз"
# вспомогательные функции gen_tasks.py подставляет bind() при подключении (без циклического импорта)
fmt = num = frac = pick = lin = poly2 = molar = SUB = None


def bind(h):
    global fmt, num, frac, pick, lin, poly2, molar, SUB
    fmt, num, frac, pick, lin, poly2, molar, SUB = (h.fmt, h.num, h.frac, h.pick, h.lin, h.poly2, h.molar,
                                                    h.SUB)


HERE = Path(__file__).resolve().parent
DATA = HERE.parent

RU_ND = {0: "до целых", 1: "до десятых", 2: "до сотых"}
KK_ND = {0: "бүтін санға дейін", 1: "ондыққа дейін", 2: "жүздікке дейін"}
SUBD = "₀₁₂₃₄₅₆₇₈₉"


def ask(nd, ru_unit="", kk_unit=""):
    """Фразы про округление: (ru, kk)."""
    ru = f"Ответ округлите {RU_ND[nd]}" + (f", {ru_unit}" if ru_unit else "") + "."
    kk = "Жауабын " + (kk_unit + ", " if kk_unit else "") + KK_ND[nd] + " жуықтап жазыңыз."
    return ru, kk


def sub(n):
    return "".join(SUBD[int(c)] for c in str(n))


def line2(A, B, C):
    s = ""
    for coef, v in ((A, "x"), (B, "y"), (C, "")):
        if coef == 0:
            continue
        body = v if abs(coef) == 1 and v else f"{abs(coef)}{v}"
        if not s:
            s = ("−" if coef < 0 else "") + body
        else:
            s += (" + " if coef > 0 else " − ") + body
    return s


def signed(v):
    v = int(v)
    return f"+{v}" if v > 0 else num(v)

# ================================================================= МАТЕМАТИКА


def m_quad_larger_root(rng):
    a = pick(rng, [1, 1, 2, 3])
    r1, r2 = sorted(rng.sample(range(-8, 9), 2))
    b, c = -a * (r1 + r2), a * r1 * r2
    D = b * b - 4 * a * c
    s = math.isqrt(D)
    errs = {"smaller_root_given": num(r1), "sign_of_b_lost": frac(Fraction(b + s, 2 * a))}
    if a != 1:
        errs["division_by_a_instead_of_2a"] = frac(Fraction(-b + s, a))
    eq = poly2(a, b, c)
    return dict(ru=f"Найдите больший корень уравнения {eq} = 0.",
                kk=f"{eq} = 0 теңдеуінің үлкен түбірін табыңыз.", ans=num(r2), errors=errs)


def m_vieta_squares(rng):
    r1, r2 = (rng.choice([i for i in range(-8, 9) if i]) for _ in range(2))
    p, q = -(r1 + r2), r1 * r2
    eq = poly2(1, p, q)
    return dict(
        ru=f"Корни уравнения {eq} = 0 равны x₁ и x₂. Не находя корней, вычислите x₁² + x₂².",
        kk=f"{eq} = 0 теңдеуінің түбірлері x₁ және x₂. Түбірлерін таппай-ақ, x₁² + x₂² мәнін есептеңіз.",
        ans=num(r1 * r1 + r2 * r2),
        errors={"square_of_sum_only": num(p * p), "plus_instead_of_minus": num(p * p + 2 * q),
                "sum_of_roots": num(-p), "product_not_doubled": num(p * p - q)})


def m_distance_points(rng):
    while True:
        x1, y1, x2, y2 = (rng.randint(-9, 9) for _ in range(4))
        if (x1, y1) != (x2, y2):
            break
    dx, dy = x2 - x1, y2 - y1
    r, k = ask(2)
    return dict(
        ru=f"Найдите расстояние между точками A({num(x1)}; {num(y1)}) и B({num(x2)}; {num(y2)}). {r}",
        kk=f"A({num(x1)}; {num(y1)}) және B({num(x2)}; {num(y2)}) нүктелерінің арақашықтығын табыңыз. {k}",
        ans=fmt(math.hypot(dx, dy)),
        errors={"root_not_taken": fmt(dx * dx + dy * dy), "coordinate_moduli_added": fmt(abs(dx) + abs(dy)),
                "squares_subtracted": fmt(math.sqrt(abs(dx * dx - dy * dy)))})


def m_successive_percent(rng):
    P = rng.randrange(20000, 500001, 10000)
    p, q = rng.randint(10, 40), rng.randint(5, 30)
    r, k = ask(0, "в тенге", "теңгемен")
    return dict(
        ru=f"Цена товара {P} тенге. Сначала её повысили на {p} %, а затем новую цену снизили на {q} %. "
           f"Какой стала цена после двух изменений? {r}",
        kk=f"Тауардың бағасы {P} теңге. Алдымен оның бағасы {p} %-ға көтерілді, содан кейін жаңа баға "
           f"{q} %-ға арзандады. Екі өзгерістен кейін баға қанша болды? {k}",
        ans=fmt(P * (1 + p / 100) * (1 - q / 100), 0),
        errors={"percents_combined_additively": fmt(P * (1 + (p - q) / 100), 0),
                "second_change_only": fmt(P * (1 - q / 100), 0),
                "first_change_only": fmt(P * (1 + p / 100), 0)})


def m_joint_work(rng):
    a, b = rng.sample(range(3, 25), 2)
    r, k = ask(1)
    return dict(
        ru=f"Первый рабочий выполняет задание за {a} дней, второй — за {b} дней. За сколько дней они "
           f"выполнят это задание, работая вместе? {r}",
        kk=f"Бірінші жұмысшы тапсырманы {a} күнде, екіншісі {b} күнде орындайды. Екеуі бірге жұмыс істесе, "
           f"тапсырманы неше күнде орындайды? {k}",
        ans=fmt(a * b / (a + b), 1),
        errors={"average_of_times": fmt((a + b) / 2, 1), "times_added": fmt(a + b, 1),
                "difference_in_denominator": fmt(a * b / abs(a - b), 1)})


def m_meeting_motion(rng):
    S = rng.randrange(60, 901, 10)
    r, k = ask(2)
    if rng.random() < 0.5:
        v1, v2 = rng.sample(range(40, 121, 5), 2)
        return dict(
            ru=f"Расстояние между двумя городами {S} км. Одновременно навстречу друг другу выехали два "
               f"автомобиля со скоростями {v1} км/ч и {v2} км/ч. Через сколько часов они встретятся? {r}",
            kk=f"Екі қала арасындағы қашықтық {S} км. Бір мезгілде бір-біріне қарсы екі автомобиль шықты, "
               f"олардың жылдамдықтары {v1} км/сағ және {v2} км/сағ. Автомобильдер қанша сағаттан кейін "
               f"кездеседі? {k}",
            ans=fmt(S / (v1 + v2)),
            errors={"speeds_subtracted": fmt(S / abs(v1 - v2)), "average_speed_used": fmt(S / ((v1 + v2) / 2)),
                    "one_car_only": fmt(S / v1)})
    v2 = rng.randrange(40, 100, 5)
    v1 = v2 + rng.randrange(5, 45, 5)
    return dict(
        ru=f"Расстояние между двумя автомобилями, едущими в одном направлении, равно {S} км. Задний едет "
           f"со скоростью {v1} км/ч, передний — со скоростью {v2} км/ч. Через сколько часов задний "
           f"автомобиль догонит передний? {r}",
        kk=f"Бір бағытта келе жатқан екі автомобиль арасындағы қашықтық {S} км. Артқы автомобиль {v1} км/сағ, "
           f"алдыңғысы {v2} км/сағ жылдамдықпен келеді. Артқы автомобиль алдыңғысын қанша сағаттан кейін "
           f"қуып жетеді? {k}",
        ans=fmt(S / (v1 - v2)),
        errors={"speeds_added": fmt(S / (v1 + v2)), "faster_speed_only": fmt(S / v1),
                "slower_speed_only": fmt(S / v2)})


def m_cylinder_surface(rng):
    r_, h = rng.randint(2, 12), rng.randint(3, 20)
    r, k = ask(1, "в см²", "см²-мен")
    return dict(
        ru=f"Радиус основания цилиндра равен {r_} см, высота — {h} см. Найдите площадь полной поверхности "
           f"цилиндра. {r}",
        kk=f"Цилиндр табанының радиусы {r_} см, биіктігі {h} см. Цилиндрдің толық бетінің ауданын "
           f"табыңыз. {k}",
        ans=fmt(2 * math.pi * r_ * (r_ + h), 1),
        errors={"lateral_surface_only": fmt(2 * math.pi * r_ * h, 1),
                "one_base_only": fmt(2 * math.pi * r_ * h + math.pi * r_ ** 2, 1),
                "volume_formula": fmt(math.pi * r_ ** 2 * h, 1)})


def m_sector_area(rng):
    R = rng.randint(3, 15)
    al = pick(rng, [30, 45, 60, 72, 90, 120, 135, 150, 240])
    r, k = ask(2, "в см²", "см²-мен")
    return dict(
        ru=f"Найдите площадь кругового сектора радиусом {R} см с центральным углом {al}°. {r}",
        kk=f"Радиусы {R} см, центрлік бұрышы {al}° дөңгелек секторының ауданын табыңыз. {k}",
        ans=fmt(math.pi * R * R * al / 360),
        errors={"arc_length_found": fmt(math.pi * R * al / 180), "whole_circle_area": fmt(math.pi * R * R),
                "degrees_in_radian_formula": fmt(R * R * al / 2),
                "half_missing": fmt(math.pi * R * R * al / 180)})


ANAGRAMS = ["АЛМАТЫ", "АСТАНА", "ТАРАЗ", "АТЫРАУ", "ПАВЛОДАР", "СЕМЕЙ", "ШЫМКЕНТ", "ЖАНАОЗЕН", "АКТАУ"]


def m_anagram_count(rng):
    w = pick(rng, ANAGRAMS)
    n = len(w)
    reps = [w.count(c) for c in sorted(set(w))]
    den = 1
    for c in reps:
        den *= math.factorial(c)
    rep_sum = sum(c for c in reps if c > 1)
    errs = {"repeats_ignored": str(math.factorial(n)), "divided_by_n": str(math.factorial(n) // n)}
    if rep_sum:
        errs["divided_by_repeat_count"] = str(math.factorial(n) // rep_sum)
    return dict(
        ru=f"Сколько различных слов (не обязательно осмысленных) можно получить, переставляя буквы слова «{w}»?",
        kk=f"«{w}» сөзінің әріптерін ауыстыру арқылы неше түрлі сөз (мағынасы болуы міндетті емес) жасауға болады?",
        ans=str(math.factorial(n) // den), errors=errs)


def m_recurrent_term(rng):
    a1, p = rng.randint(-3, 5), pick(rng, [2, 3, -2, 4])
    q = rng.choice([-4, -3, -2, -1, 1, 2, 3, 5])
    k = rng.randint(4, 7)
    seq = [a1]
    for _ in range(k):
        seq.append(p * seq[-1] + q)
    rec = lin(p, q, "aₙ")
    return dict(
        ru=f"Последовательность задана условиями a₁ = {num(a1)}, aₙ₊₁ = {rec}. Найдите a{sub(k)}.",
        kk=f"Тізбек a₁ = {num(a1)}, aₙ₊₁ = {rec} шарттарымен берілген. a{sub(k)} мүшесін табыңыз.",
        ans=num(seq[k - 1]),
        errors={"one_step_too_few": num(seq[k - 2]), "one_step_too_many": num(seq[k]),
                "constant_term_ignored": num(a1 * p ** (k - 1)),
                "constant_added_once": num(a1 * p ** (k - 1) + q)})


def m_abs_inequality_count(rng):
    c, a, b = rng.randint(1, 3), rng.randint(-9, 9), rng.randint(2, 12)
    strict = rng.random() < 0.5
    def cnt(cc, st):
        return sum(1 for x in range(-300, 301) if (abs(cc * x - a) < b if st else abs(cc * x - a) <= b))
    sign = "<" if strict else "≤"
    expr = f"|{lin(c, -a)}| {sign} {b}"
    return dict(
        ru=f"Сколько целых решений имеет неравенство {expr}?",
        kk=f"{expr} теңсіздігінің неше бүтін шешімі бар?",
        ans=str(cnt(c, strict)),
        errors={"strictness_swapped": str(cnt(c, not strict)), "coefficient_of_x_ignored": str(cnt(1, strict)),
                "interval_length_instead": str(2 * b + 1), "radius_only": str(b)})


def m_median(rng):
    n = pick(rng, [7, 8, 9, 10])
    xs = [rng.randint(1, 60) for _ in range(n)]
    s = sorted(xs)
    med = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    raw = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2
    lst = ", ".join(map(str, xs))
    return dict(
        ru=f"Найдите медиану ряда чисел: {lst}. Если ответ нецелый, запишите его десятичной дробью.",
        kk=f"Сандар қатарының медианасын табыңыз: {lst}. Жауап бүтін болмаса, оны ондық бөлшекпен жазыңыз.",
        ans=fmt(med, 1),
        errors={"mean_instead_of_median": fmt(sum(xs) / n, 1), "middle_of_unsorted_list": fmt(raw, 1),
                "neighbour_of_middle": fmt(s[n // 2 + 1] if n % 2 else s[n // 2], 1),
                "range_instead": fmt(s[-1] - s[0], 1)})


def m_parabola_extremum(rng):
    a = pick(rng, [1, 2, 3, -1, -2])
    h = rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5])
    c = rng.randint(-10, 10)
    b = 2 * a * h
    val = c - a * h * h
    word_ru, word_kk = ("наименьшее", "ең кіші") if a > 0 else ("наибольшее", "ең үлкен")
    eq = poly2(a, b, c)
    return dict(
        ru=f"Найдите {word_ru} значение функции y = {eq}.",
        kk=f"y = {eq} функциясының {word_kk} мәнін табыңыз.",
        ans=num(val),
        errors={"abscissa_of_vertex_given": num(-h), "value_at_wrong_sign_point": num(a * h * h + b * h + c),
                "square_term_added": num(c + a * h * h), "constant_term_only": num(c)})


TRIPLES = [(3, 4), (5, 12), (6, 8), (8, 15), (4, 3), (12, 5)]


def m_point_line_distance(rng):
    while True:
        A, B = pick(rng, TRIPLES)
        A, B = A * rng.choice([-1, 1]), B * rng.choice([-1, 1])
        C, x0, y0 = rng.randint(-12, 12), rng.randint(-6, 6), rng.randint(-6, 6)
        top = A * x0 + B * y0 + C
        if top:
            break
    d = math.hypot(A, B)
    r, k = ask(2)
    ln = line2(A, B, C)
    return dict(
        ru=f"Найдите расстояние от точки M({num(x0)}; {num(y0)}) до прямой {ln} = 0. {r}",
        kk=f"M({num(x0)}; {num(y0)}) нүктесінен {ln} = 0 түзуіне дейінгі қашықтықты табыңыз. {k}",
        ans=fmt(abs(top) / d),
        errors={"modulus_not_taken": fmt(top / d), "denominator_missing": fmt(abs(top)),
                "moduli_summed_in_denominator": fmt(abs(top) / (abs(A) + abs(B)))})

# ================================================================= ФИЗИКА


def p_free_fall(rng):
    h = pick(rng, [5, 10, 20, 45, 80, 125, 180, 245, 320, 500])
    if rng.random() < 0.5:
        r, k = ask(1, "в м/с", "м/с-пен")
        return dict(
            ru=f"Камень падает без начальной скорости с высоты {h} м (g = 10 м/с², сопротивлением воздуха "
               f"пренебречь). Найдите скорость камня при ударе о землю. {r}",
            kk=f"Тас {h} м биіктіктен бастапқы жылдамдықсыз құлайды (g = 10 м/с², ауаның кедергісін ескермеңіз). "
               f"Тастың жерге түсер кездегі жылдамдығын табыңыз. {k}",
            ans=fmt(math.sqrt(2 * 10 * h), 1),
            errors={"speed_as_g_times_height": fmt(10 * h, 1), "factor_two_lost": fmt(math.sqrt(10 * h), 1),
                    "time_found_instead": fmt(math.sqrt(2 * h / 10), 1)})
    r, k = ask(2, "в секундах", "секундпен")
    return dict(
        ru=f"Камень падает без начальной скорости с высоты {h} м (g = 10 м/с², сопротивлением воздуха "
           f"пренебречь). Сколько времени длится падение? {r}",
        kk=f"Тас {h} м биіктіктен бастапқы жылдамдықсыз құлайды (g = 10 м/с², ауаның кедергісін ескермеңіз). "
           f"Құлау қанша уақытқа созылады? {k}",
        ans=fmt(math.sqrt(2 * h / 10)),
        errors={"factor_two_lost": fmt(math.sqrt(h / 10)), "height_over_g": fmt(h / 10),
                "speed_found_instead": fmt(math.sqrt(2 * 10 * h))})


def p_friction_acceleration(rng):
    while True:
        m = pick(rng, [2, 4, 5, 8, 10, 20, 50])
        mu = pick(rng, [0.1, 0.2, 0.25, 0.3, 0.4])
        F = rng.randrange(10, 400, 5)
        if F > mu * m * 10 * 1.2:
            break
    a = (F - mu * m * 10) / m
    r, k = ask(2, "в м/с²", "м/с²-пен")
    return dict(
        ru=f"Брусок массой {m} кг тянут по горизонтальной поверхности силой {F} Н. Коэффициент трения "
           f"равен {num(mu)} (g = 10 м/с²). Найдите ускорение бруска. {r}",
        kk=f"Массасы {m} кг білеушені көлденең бетпен {F} Н күшпен тартады. Үйкеліс коэффициенті "
           f"{num(mu)} (g = 10 м/с²). Білеушенің үдеуін табыңыз. {k}",
        ans=fmt(a),
        errors={"friction_ignored": fmt(F / m), "friction_added": fmt((F + mu * m * 10) / m),
                "mass_missing_in_friction": fmt((F - mu * 10) / m),
                "net_force_not_divided": fmt(F - mu * m * 10)})


def p_incline_acceleration(rng):
    while True:
        al = pick(rng, [30, 37, 45, 53, 60])
        mu = pick(rng, [0.05, 0.1, 0.15, 0.2, 0.25, 0.3])
        a = 10 * (math.sin(math.radians(al)) - mu * math.cos(math.radians(al)))
        if a > 0.5:
            break
    r, k = ask(2, "в м/с²", "м/с²-пен")
    s, c = math.sin(math.radians(al)), math.cos(math.radians(al))
    return dict(
        ru=f"Тело соскальзывает по наклонной плоскости с углом наклона {al}°. Коэффициент трения равен "
           f"{num(mu)} (g = 10 м/с²). Найдите ускорение тела. {r}",
        kk=f"Дене еңіс бұрышы {al}° көлбеу жазықтықпен сырғиды. Үйкеліс коэффициенті {num(mu)} "
           f"(g = 10 м/с²). Дененің үдеуін табыңыз. {k}",
        ans=fmt(a),
        errors={"sin_and_cos_swapped": fmt(10 * (c - mu * s)), "friction_ignored": fmt(10 * s),
                "friction_added": fmt(10 * (s + mu * c))})


def p_braking_distance(rng):
    v = pick(rng, [36, 54, 72, 90, 108])
    mu = pick(rng, [0.4, 0.5, 0.6, 0.7, 0.8])
    vm = v / 3.6
    r, k = ask(1, "в метрах", "метрмен")
    return dict(
        ru=f"Автомобиль, движущийся со скоростью {v} км/ч, резко тормозит; колёса блокируются. Коэффициент "
           f"трения шин о дорогу равен {num(mu)} (g = 10 м/с²). Найдите тормозной путь. {r}",
        kk=f"{v} км/сағ жылдамдықпен келе жатқан автомобиль күрт тежеледі; доңғалақтар қозғалмай қалады. "
           f"Шиналардың жолмен үйкеліс коэффициенті {num(mu)} (g = 10 м/с²). Тежелу жолын табыңыз. {k}",
        ans=fmt(vm * vm / (2 * mu * 10), 1),
        errors={"speed_not_converted": fmt(v * v / (2 * mu * 10), 1), "factor_two_lost": fmt(vm * vm / (mu * 10), 1),
                "speed_not_squared": fmt(vm / (mu * 10), 1)})


def p_gun_recoil(rng):
    mb = pick(rng, [5, 8, 9, 10, 12, 20])
    v = pick(rng, [400, 500, 600, 700, 800, 900])
    M = pick(rng, [3, 3.5, 4, 4.5, 5, 6, 8])
    r, k = ask(2, "в м/с", "м/с-пен")
    return dict(
        ru=f"Из винтовки массой {num(M)} кг вылетает пуля массой {mb} г со скоростью {v} м/с. Найдите "
           f"скорость отдачи винтовки. {r}",
        kk=f"Массасы {num(M)} кг винтовкадан массасы {mb} г оқ {v} м/с жылдамдықпен ұшып шығады. "
           f"Винтовканың кері тебу жылдамдығын табыңыз. {k}",
        ans=fmt(mb / 1000 * v / M),
        errors={"grams_not_converted": fmt(mb * v / M), "total_mass_in_denominator": fmt(mb / 1000 * v / (M + mb / 1000)),
                "momentum_not_divided": fmt(mb / 1000 * v)})


def p_mixing_temperature(rng):
    m1, m2 = rng.sample([0.5, 1, 1.5, 2, 2.5, 3, 4, 5], 2)
    t1, t2 = rng.randint(10, 30), rng.randint(60, 95)
    t = (m1 * t1 + m2 * t2) / (m1 + m2)
    r, k = ask(1, "в °C", "°C-пен")
    return dict(
        ru=f"Смешали {num(m1)} кг воды при температуре {t1} °C и {num(m2)} кг воды при температуре {t2} °C. "
           f"Теплообменом с окружающей средой пренебречь. Найдите температуру смеси. {r}",
        kk=f"Температурасы {t1} °C {num(m1)} кг суды температурасы {t2} °C {num(m2)} кг сумен араластырды. "
           f"Қоршаған ортамен жылу алмасуды ескермеңіз. Қоспаның температурасын табыңыз. {k}",
        ans=fmt(t, 1),
        errors={"temperatures_averaged": fmt((t1 + t2) / 2, 1),
                "masses_swapped": fmt((m2 * t1 + m1 * t2) / (m1 + m2), 1),
                "temperatures_added": fmt(t1 + t2, 1)})


def p_wave_speed(rng):
    if rng.random() < 0.5:
        f = pick(rng, [20, 50, 85, 100, 170, 250, 340, 425, 500, 680, 1000])
        r, k = ask(2, "в метрах", "метрмен")
        return dict(
            ru=f"Звук распространяется в воздухе со скоростью 340 м/с. Найдите длину звуковой волны при "
               f"частоте {f} Гц. {r}",
            kk=f"Дыбыс ауада 340 м/с жылдамдықпен таралады. Жиілігі {f} Гц болғандағы дыбыс толқынының "
               f"ұзындығын табыңыз. {k}",
            ans=fmt(340 / f),
            errors={"frequency_over_speed": fmt(f / 340), "speed_times_frequency": fmt(340 * f),
                    "period_instead": fmt(1 / f)})
    lam = pick(rng, [0.5, 1, 1.5, 2, 3, 4, 6, 8, 12])
    T = pick(rng, [0.5, 1, 2, 2.5, 4, 5])
    r, k = ask(2, "в м/с", "м/с-пен")
    return dict(
        ru=f"Длина волны на поверхности воды равна {num(lam)} м, период колебаний частиц — {num(T)} с. "
           f"Найдите скорость распространения волны. {r}",
        kk=f"Су бетіндегі толқынның ұзындығы {num(lam)} м, бөлшектердің тербеліс периоды {num(T)} с. "
           f"Толқынның таралу жылдамдығын табыңыз. {k}",
        ans=fmt(lam / T),
        errors={"wavelength_times_period": fmt(lam * T), "period_over_wavelength": fmt(T / lam),
                "frequency_instead": fmt(1 / T)})


def p_echo_distance(rng):
    t = pick(rng, [0.4, 0.6, 1, 1.5, 2, 2.5, 3, 4, 5])
    v = pick(rng, [330, 340])
    r, k = ask(1, "в метрах", "метрмен")
    return dict(
        ru=f"Через {num(t)} с после выстрела наблюдатель услышал эхо, отражённое от скалы. Скорость звука "
           f"в воздухе {v} м/с. Каково расстояние до скалы? {r}",
        kk=f"Атқаннан кейін {num(t)} с өткенде бақылаушы жартастан шағылған жаңғырықты естіді. Дыбыстың "
           f"ауадағы жылдамдығы {v} м/с. Жартасқа дейінгі қашықтық қандай? {k}",
        ans=fmt(v * t / 2, 1),
        errors={"round_trip_not_halved": fmt(v * t, 1), "speed_over_time": fmt(v / t, 1),
                "time_halved_twice": fmt(v * t / 4, 1)})


def p_refraction_sine(rng):
    al = pick(rng, [30, 45, 60])
    n = pick(rng, [1.33, 1.4, 1.5, 1.6, 1.8, 2.0, 2.4])
    s, c = math.sin(math.radians(al)), math.cos(math.radians(al))
    r, k = ask(2)
    return dict(
        ru=f"Луч света падает из воздуха на поверхность стекла под углом {al}° к нормали. Показатель "
           f"преломления среды равен {num(n)}. Найдите синус угла преломления. {r}",
        kk=f"Жарық сәулесі ауадан шыны бетіне нормальмен {al}° бұрыш жасай түседі. Ортаның сыну көрсеткіші "
           f"{num(n)}. Сыну бұрышының синусын табыңыз. {k}",
        ans=fmt(s / n),
        errors={"index_inverted": fmt(s * n), "cosine_used": fmt(c / n), "tangent_used": fmt(math.tan(math.radians(al)) / n),
                "angle_divided_by_index": fmt(al / n)})


def p_transformer_voltage(rng):
    n1 = pick(rng, [100, 200, 250, 400, 500, 800, 1000])
    n2 = pick(rng, [20, 50, 100, 400, 600, 1000, 1500, 2000])
    if n1 == n2:
        n2 += 100
    U1 = pick(rng, [12, 24, 36, 100, 127, 220, 380])
    r, k = ask(1, "в вольтах", "вольтпен")
    return dict(
        ru=f"В первичной обмотке трансформатора {n1} витков, во вторичной — {n2} витков. К первичной обмотке "
           f"подано напряжение {U1} В. Найдите напряжение на вторичной обмотке (трансформатор идеальный). {r}",
        kk=f"Трансформатордың бастапқы орамында {n1} орам, қайталама орамында {n2} орам бар. Бастапқы орамға "
           f"{U1} В кернеу берілген. Қайталама орамдағы кернеуді табыңыз (трансформатор идеал). {k}",
        ans=fmt(U1 * n2 / n1, 1),
        errors={"ratio_inverted": fmt(U1 * n1 / n2, 1), "turns_difference_added": fmt(U1 + n2 - n1, 1),
                "primary_voltage_kept": fmt(U1, 1)})


FUELS = [("бензина", "бензин", 46), ("дизельного топлива", "дизель отыны", 42),
         ("каменного угля", "тас көмір", 27), ("природного газа", "табиғи газ", 44)]


def p_fuel_useful_heat(rng):
    ru_g, kk_n, q = pick(rng, FUELS)
    m = pick(rng, [0.5, 1, 2, 3, 5, 8, 10, 15, 20])
    eta = pick(rng, [20, 25, 30, 35, 40, 60, 75, 80])
    r, k = ask(1, "в МДж", "МДж-мен")
    return dict(
        ru=f"При полном сгорании {num(m)} кг {ru_g} (удельная теплота сгорания {q} МДж/кг) полезно "
           f"используется {eta} % выделившейся теплоты. Сколько теплоты используется полезно? {r}",
        kk=f"{num(m)} кг {kk_n} толық жанғанда (меншікті жану жылуы {q} МДж/кг) бөлінген жылудың "
           f"{eta} %-ы пайдаға асады. Қанша жылу пайдалы жұмсалады? {k}",
        ans=fmt(q * m * eta / 100, 1),
        errors={"efficiency_ignored": fmt(q * m, 1), "efficiency_as_whole_number": fmt(q * m * eta, 1),
                "heat_divided_by_efficiency": fmt(q * m * 100 / eta, 1)})


def p_spring_energy(rng):
    k_ = pick(rng, [100, 200, 400, 500, 800, 1000, 2000])
    x = pick(rng, [1, 2, 3, 4, 5, 8, 10])
    r, k = ask(2, "в джоулях", "джоульмен")
    xm = x / 100
    return dict(
        ru=f"Пружину жёсткостью {k_} Н/м растянули на {x} см. Найдите потенциальную энергию растянутой "
           f"пружины. {r}",
        kk=f"Қатаңдығы {k_} Н/м серіппені {x} см-ге созды. Созылған серіппенің потенциалдық энергиясын "
           f"табыңыз. {k}",
        ans=fmt(k_ * xm * xm / 2),
        errors={"half_missing": fmt(k_ * xm * xm), "extension_not_squared": fmt(k_ * xm / 2),
                "centimeters_not_meters": fmt(k_ * x * x / 2)})


def p_average_speed(rng):
    v1, v2 = rng.sample(range(20, 121, 10), 2)
    r, k = ask(1, "в км/ч", "км/сағ-пен")
    return dict(
        ru=f"Первую половину пути автомобиль проехал со скоростью {v1} км/ч, вторую половину — со скоростью "
           f"{v2} км/ч. Найдите среднюю скорость автомобиля на всём пути. {r}",
        kk=f"Автомобиль жолдың бірінші жартысын {v1} км/сағ, екінші жартысын {v2} км/сағ жылдамдықпен жүрді. "
           f"Автомобильдің бүкіл жолдағы орташа жылдамдығын табыңыз. {k}",
        ans=fmt(2 * v1 * v2 / (v1 + v2), 1),
        errors={"mean_of_speeds": fmt((v1 + v2) / 2, 1), "product_over_sum": fmt(v1 * v2 / (v1 + v2), 1),
                "speeds_added": fmt(v1 + v2, 1)})


def p_centripetal_acceleration(rng):
    v = pick(rng, [36, 54, 72, 90, 108])
    R = pick(rng, [20, 25, 40, 50, 80, 100, 150, 200, 250])
    vm = v / 3.6
    r, k = ask(2, "в м/с²", "м/с²-пен")
    return dict(
        ru=f"Автомобиль движется по закруглению дороги радиусом {R} м со скоростью {v} км/ч. Найдите "
           f"центростремительное ускорение автомобиля. {r}",
        kk=f"Автомобиль радиусы {R} м жол иілісімен {v} км/сағ жылдамдықпен қозғалады. Автомобильдің "
           f"центрге тартқыш үдеуін табыңыз. {k}",
        ans=fmt(vm * vm / R),
        errors={"speed_not_converted": fmt(v * v / R), "speed_not_squared": fmt(vm / R),
                "radius_squared": fmt(vm * vm / (R * R))})

def p_alloy_density(rng):
    (n1, k1, r1), (n2, k2, r2) = rng.sample([("меди", "мыс", 8900), ("алюминия", "алюминий", 2700),
                                              ("железа", "темір", 7800), ("цинка", "мырыш", 7100),
                                              ("олова", "қалайы", 7300)], 2)
    m1, m2 = pick(rng, [100, 200, 300, 400, 500, 800]), pick(rng, [100, 200, 300, 500, 600, 1000])
    rho = (m1 + m2) / (m1 / r1 + m2 / r2)
    r, k = ask(0, "в кг/м³", "кг/м³-пен")
    return dict(
        ru=f"Сплав получен сплавлением {m1} г {n1} (плотность {r1} кг/м³) и {m2} г {n2} (плотность {r2} кг/м³). "
           f"Считая, что объём сплава равен сумме объёмов компонентов, найдите плотность сплава. {r}",
        kk=f"Құйма {r1} кг/м³ тығыздықты {m1} г {k1} мен {r2} кг/м³ тығыздықты {m2} г {k2} балқытып "
           f"қосудан алынды. Құйманың көлемі құрам бөліктері көлемдерінің қосындысына тең деп алып, құйманың "
           f"тығыздығын табыңыз. {k}",
        ans=fmt(rho, 0),
        errors={"densities_averaged": fmt((r1 + r2) / 2, 0), "volumes_not_used": fmt((m1 * r1 + m2 * r2) / (m1 + m2), 0),
                "density_times_two": fmt(rho * 2, 0)})


# ================================================================= ХИМИЯ

# формула, элемент, число его атомов, остальные: (степень окисления, число атомов); ru/kk родительный
OXIDATION = [("K₂Cr₂O₇", "Cr", 2, [(1, 2), (-2, 7)], "хрома", "хромның"),
             ("KMnO₄", "Mn", 1, [(1, 1), (-2, 4)], "марганца", "марганецтің"),
             ("H₂SO₄", "S", 1, [(1, 2), (-2, 4)], "серы", "күкірттің"),
             ("HNO₃", "N", 1, [(1, 1), (-2, 3)], "азота", "азоттың"),
             ("Na₂SO₃", "S", 1, [(1, 2), (-2, 3)], "серы", "күкірттің"),
             ("K₂MnO₄", "Mn", 1, [(1, 2), (-2, 4)], "марганца", "марганецтің"),
             ("H₃PO₄", "P", 1, [(1, 3), (-2, 4)], "фосфора", "фосфордың"),
             ("Cr₂O₃", "Cr", 2, [(-2, 3)], "хрома", "хромның"),
             ("Fe₃O₄", "Fe", 3, [(-2, 4)], "железа", "темірдің"),
             ("NaClO₃", "Cl", 1, [(1, 1), (-2, 3)], "хлора", "хлордың"),
             ("Ca(NO₃)₂", "N", 2, [(2, 1), (-2, 6)], "азота", "азоттың"),
             ("Al₂(SO₄)₃", "S", 3, [(3, 2), (-2, 12)], "серы", "күкірттің")]


def c_oxidation_state(rng):
    f, el, n, rest, ru_g, kk_g = pick(rng, OXIDATION)
    tot = sum(c * k for c, k in rest)
    ans = Fraction(-tot, n)
    assert ans.denominator == 1 or f == "Fe₃O₄"
    errs = {"sign_flipped": signed(-ans), "sum_not_divided_by_atoms": signed(-tot)}
    flipped = sum((-c if c == -2 else c) * k for c, k in rest)
    errs["oxygen_taken_as_plus_two"] = signed(-flipped / n)
    a_txt = signed(ans) if ans.denominator == 1 else f"+{frac(ans)}"
    errs = {e: v for e, v in errs.items() if v != a_txt}
    return dict(ru=f"Определите степень окисления {ru_g} ({el}) в соединении {f}.",
                kk=f"{f} қосылысындағы {kk_g} ({el}) тотығу дәрежесін анықтаңыз.", ans=a_txt, errors=errs)


ISOTOPES = [("Na", 23, 11), ("Fe", 56, 26), ("Cu", 63, 29), ("Cu", 65, 29), ("Zn", 65, 30), ("Cl", 37, 17),
            ("K", 39, 19), ("U", 235, 92), ("U", 238, 92), ("C", 14, 6), ("Ca", 40, 20), ("Br", 81, 35),
            ("Ag", 107, 47), ("Sr", 88, 38), ("I", 127, 53)]


def c_neutron_count(rng):
    sym, A, Z = pick(rng, ISOTOPES)
    return dict(
        ru=f"Сколько нейтронов содержится в ядре изотопа {sym}-{A} (порядковый номер {Z})?",
        kk=f"{sym}-{A} изотопының ядросында (реттік нөмірі {Z}) неше нейтрон бар?",
        ans=str(A - Z),
        errors={"mass_number_taken": str(A), "protons_given": str(Z), "mass_and_charge_added": str(A + Z)})


def c_isotope_mean_mass(rng):
    A1 = rng.randint(10, 200)
    A2 = A1 + rng.randint(1, 4)
    x = rng.randrange(5, 96, 5)
    mean = (A1 * x + A2 * (100 - x)) / 100
    r, k = ask(2)
    return dict(
        ru=f"Элемент состоит из двух изотопов: доля изотопа с массовым числом {A1} равна {x} %, а доля "
           f"изотопа с массовым числом {A2} равна {100 - x} %. Найдите среднюю относительную атомную массу "
           f"элемента. {r}",
        kk=f"Элемент екі изотоптан тұрады: массалық саны {A1} изотоптың үлесі {x} %, ал массалық саны "
           f"{A2} изотоптың үлесі {100 - x} %. Элементтің орташа салыстырмалы атомдық массасын табыңыз. {k}",
        ans=fmt(mean),
        errors={"simple_mean": fmt((A1 + A2) / 2), "shares_swapped": fmt((A1 * (100 - x) + A2 * x) / 100),
                "shares_not_divided_by_100": fmt(A1 * x + A2 * (100 - x)),
                "main_isotope_only": fmt(A1 if x > 50 else A2)})


ACIDS = [("соляной кислоты", "тұз қышқылы", 1), ("серной кислоты", "күкірт қышқылы", 2)]
BASES_T = [("гидроксида натрия", "натрий гидроксиді"), ("гидроксида калия", "калий гидроксиді")]


def c_titration_volume(rng):
    ra, ka, h = pick(rng, ACIDS)
    rb, kb = pick(rng, BASES_T)
    Va = pick(rng, [10, 15, 20, 25, 30, 40, 50])
    Ca = pick(rng, [0.05, 0.1, 0.2, 0.25, 0.5])
    Cb = pick(rng, [0.1, 0.2, 0.25, 0.4, 0.5, 1])
    r, k = ask(1, "в мл", "мл-мен")
    return dict(
        ru=f"На нейтрализацию {Va} мл раствора {ra} с концентрацией {num(Ca)} моль/л израсходовали раствор "
           f"{rb} с концентрацией {num(Cb)} моль/л. Какой объём раствора щёлочи потребовался? {r}",
        kk=f"Концентрациясы {num(Ca)} моль/л {ka} ерітіндісінің {Va} мл-ін бейтараптауға концентрациясы "
           f"{num(Cb)} моль/л {kb} ерітіндісі жұмсалды. Сілті ерітіндісінің қандай көлемі қажет болды? {k}",
        ans=fmt(h * Ca * Va / Cb, 1),
        errors={"acid_protons_ignored": fmt(Ca * Va / Cb, 1), "concentration_ratio_inverted": fmt(h * Cb * Va / Ca, 1),
                "factor_applied_to_base": fmt(Ca * Va / (h * Cb), 1),
                "acid_volume_given": fmt(Va, 1)})


SALTS = [("нитрата калия", "калий нитратының", "KNO₃"), ("хлорида калия", "калий хлоридінің", "KCl"),
         ("сульфата меди", "мыс сульфатының", "CuSO₄"), ("хлорида натрия", "натрий хлоридінің", "NaCl")]


def c_solubility(rng):
    ru_g, kk_g, f = pick(rng, SALTS)
    S = pick(rng, [20, 25, 30, 36, 40, 60, 75])
    m = pick(rng, [50, 100, 150, 200, 250, 300, 400, 500])
    r1, k1 = ask(1, "в граммах", "граммен")
    if rng.random() < 0.5:
        return dict(
            ru=f"Растворимость {f} при 20 °C равна {S} г на 100 г воды. Какая наибольшая масса {f} "
               f"растворится в {m} г воды при этой температуре? {r1}",
            kk=f"{f} затының 20 °C температурадағы ерігіштігі 100 г суға {S} г. Осы температурада {m} г суда "
               f"{f} ең көбі қанша грамм ериді? {k1}",
            ans=fmt(S * m / 100, 1),
            errors={"per_hundred_grams_given": fmt(S, 1), "solution_mass_found": fmt(S * m / 100 + m, 1),
                    "ratio_inverted": fmt(100 * m / S, 1)})
    return dict(
        ru=f"Растворимость {f} при 20 °C равна {S} г на 100 г воды. Какая масса воды нужна, чтобы при этой "
           f"температуре растворить {m} г {f}? {r1}",
        kk=f"{f} затының 20 °C температурадағы ерігіштігі 100 г суға {S} г. Осы температурада {m} г {f} "
           f"еріту үшін судың қандай массасы қажет? {k1}",
        ans=fmt(100 * m / S, 1),
        errors={"ratio_inverted": fmt(S * m / 100, 1), "solubility_taken_as_mass": fmt(S, 1),
                "solution_mass_found": fmt(100 * m / S + m, 1)})






DISSOLVE = ["NaOH", "KOH", "CaCl₂", "MgSO₄"]


def c_heat_of_dissolution(rng):
    f = pick(rng, DISSOLVE)
    M = molar(f)
    mw = pick(rng, [100, 150, 200, 250, 300, 500])
    n = pick(rng, [0.05, 0.1, 0.15, 0.2, 0.25, 0.5])
    m = round(n * M, 1)
    dT = pick(rng, [2.0, 3.0, 4.5, 5.0, 6.0, 8.0, 10.0])
    Q = mw * 4.2 * dT        # Дж
    nn = m / M
    r, k = ask(1, "в кДж/моль", "кДж/моль-мен")
    return dict(
        ru=f"При растворении {num(m)} г {f} в {mw} г воды температура раствора повысилась на {num(dT)} °C. "
           f"Удельная теплоёмкость воды 4,2 Дж/(г·°C); теплоёмкостью калориметра пренебречь. Какое количество "
           f"теплоты выделяется при растворении 1 моль {f}? {r}",
        kk=f"{num(m)} г {f} {mw} г суда еріген кезде ерітіндінің температурасы {num(dT)} °C-қа көтерілді. "
           f"Судың меншікті жылу сыйымдылығы 4,2 Дж/(г·°C); калориметрдің жылу сыйымдылығын ескермеңіз. "
           f"1 моль {f} еріген кезде қанша жылу бөлінеді? {k}",
        ans=fmt(Q / nn / 1000, 1),
        errors={"mass_not_moles": fmt(Q / m / 1000, 1), "joules_not_kilojoules": fmt(Q / nn, 1),
                "moles_multiplied": fmt(Q * nn / 1000, 1)})

IONS = [("Fe", 26, 3, "+"), ("Al", 13, 3, "+"), ("Ca", 20, 2, "+"), ("Na", 11, 1, "+"), ("Cu", 29, 2, "+"),
        ("Mg", 12, 2, "+"), ("Zn", 30, 2, "+"), ("K", 19, 1, "+"), ("S", 16, 2, "−"), ("Cl", 17, 1, "−"),
        ("O", 8, 2, "−"), ("N", 7, 3, "−"), ("Br", 35, 1, "−"), ("P", 15, 3, "−")]
SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹"


def c_electrons_in_ion(rng):
    sym, Z, q, sg = pick(rng, IONS)
    ion = sym + (SUP[q] if q > 1 else "") + ("⁺" if sg == "+" else "⁻")
    n = Z - q if sg == "+" else Z + q
    return dict(
        ru=f"Сколько электронов содержит ион {ion} (порядковый номер элемента {Z})?",
        kk=f"{ion} ионында неше электрон бар (элементтің реттік нөмірі {Z})?",
        ans=str(n),
        errors={"atomic_number_taken": str(Z), "charge_applied_backwards": str(Z + q if sg == "+" else Z - q),
                "charge_given": str(q)})


def _atoms(formula):
    s = formula.translate(SUB)
    toks = re.findall(r"[A-Z][a-z]?|\(|\)|\d+", s)
    stack, i = [{}], 0
    while i < len(toks):
        t = toks[i]
        nxt = int(toks[i + 1]) if i + 1 < len(toks) and toks[i + 1].isdigit() else None
        k = nxt or 1
        if t == "(":
            stack.append({})
        elif t == ")":
            grp = stack.pop()
            for e, c in grp.items():
                stack[-1][e] = stack[-1].get(e, 0) + c * k
        elif not t.isdigit():
            stack[-1][t] = stack[-1].get(t, 0) + k
        i += 2 if nxt is not None else 1
    return stack[0]


def balance(left, right):
    """Целые наименьшие коэффициенты: решение A·x = 0 методом Гаусса на дробях."""
    species = left + right
    sign = [1] * len(left) + [-1] * len(right)
    atoms = [_atoms(f) for f in species]
    elems = sorted({e for a in atoms for e in a})
    rows = [[Fraction(sg * a.get(e, 0)) for a, sg in zip(atoms, sign)] for e in elems]
    n, piv, r = len(species), [], 0
    for c in range(n):
        p = next((i for i in range(r, len(rows)) if rows[i][c]), None)
        if p is None:
            continue
        rows[r], rows[p] = rows[p], rows[r]
        rows[r] = [x / rows[r][c] for x in rows[r]]
        for i in range(len(rows)):
            if i != r and rows[i][c]:
                rows[i] = [x - rows[i][c] * y for x, y in zip(rows[i], rows[r])]
        piv.append(c)
        r += 1
    free = [c for c in range(n) if c not in piv]
    assert len(free) == 1, "решение неоднозначно"
    f = free[0]
    sol = [Fraction(0)] * n
    sol[f] = Fraction(1)
    for i, c in enumerate(piv):
        sol[c] = -rows[i][f]
    den = math.lcm(*(x.denominator for x in sol))
    ints = [int(x * den) for x in sol]
    g = math.gcd(*ints)
    return [x // g for x in ints]


SKELETONS = [(["Al", "O₂"], ["Al₂O₃"]), (["Fe", "O₂"], ["Fe₂O₃"]), (["C₃H₈", "O₂"], ["CO₂", "H₂O"]),
             (["NH₃", "O₂"], ["NO", "H₂O"]), (["KMnO₄", "HCl"], ["KCl", "MnCl₂", "Cl₂", "H₂O"]),
             (["Ca(OH)₂", "H₃PO₄"], ["Ca₃(PO₄)₂", "H₂O"]), (["FeS₂", "O₂"], ["Fe₂O₃", "SO₂"]),
             (["C₂H₆", "O₂"], ["CO₂", "H₂O"]), (["Na", "H₂O"], ["NaOH", "H₂"]),
             (["Fe₂O₃", "CO"], ["Fe", "CO₂"]), (["Al(OH)₃", "H₂SO₄"], ["Al₂(SO₄)₃", "H₂O"]),
             (["NH₃", "O₂"], ["N₂", "H₂O"]), (["C₄H₁₀", "O₂"], ["CO₂", "H₂O"]),
             (["Mg", "N₂"], ["Mg₃N₂"]), (["Al", "H₂SO₄"], ["Al₂(SO₄)₃", "H₂"])]


def c_sum_of_coefficients(rng):
    L, R = pick(rng, SKELETONS)
    co = balance(L, R)
    cl, cr = co[:len(L)], co[len(L):]
    eq = " + ".join(L) + " → " + " + ".join(R)
    return dict(
        ru=f"Расставьте коэффициенты в схеме реакции {eq} и найдите сумму всех коэффициентов в уравнении.",
        kk=f"{eq} реакция сұлбасындағы коэффициенттерді қойып, теңдеудегі барлық коэффициенттердің "
           f"қосындысын табыңыз.",
        ans=str(sum(co)),
        errors={"reactant_side_only": str(sum(cl)), "product_side_only": str(sum(cr)),
                "substances_counted": str(len(co)), "unit_coefficients_assumed": str(len(co) + 1)})


def c_alkane_bonds(rng):
    n = rng.randint(2, 14)
    return dict(
        ru=f"Сколько σ-связей в молекуле алкана, содержащего {n} {'атома' if n in (2, 3, 4) else 'атомов'} углерода?",
        kk=f"Құрамында {n} көміртек атомы бар алкан молекуласында неше σ-байланыс бар?",
        ans=str(3 * n + 1),
        errors={"only_carbon_carbon": str(n - 1), "only_carbon_hydrogen": str(2 * n + 2),
                "each_bond_counted_twice": str(2 * (3 * n + 1))})


def c_molality(rng):
    f = pick(rng, ["NaOH", "NaCl", "KOH", "C₆H₁₂O₆", "CO(NH₂)₂", "KNO₃", "C₁₂H₂₂O₁₁"])
    M = molar(f)
    mw = pick(rng, [100, 200, 250, 400, 500, 800])
    m = round(pick(rng, [0.1, 0.2, 0.25, 0.5, 1, 1.5]) * M * mw / 1000, 1)
    n = m / M
    r, k = ask(2, "в моль/кг", "моль/кг-мен")
    return dict(
        ru=f"В {mw} г воды растворили {num(m)} г {f}. Найдите моляльную концентрацию раствора. {r}",
        kk=f"{mw} г суда {num(m)} г {f} ерітілді. Ерітіндінің моляльдік концентрациясын табыңыз. {k}",
        ans=fmt(n / (mw / 1000)),
        errors={"solution_mass_in_denominator": fmt(n / ((mw + m) / 1000)), "grams_not_kilograms": fmt(n / mw),
                "mass_not_moles": fmt(m / (mw / 1000))})

# ================================================================= ИНФОРМАТИКА


def i_array_range(rng):
    a = rng.randint(0, 20)
    b = a + rng.randint(3, 40)
    if rng.random() < 0.5:
        return dict(
            ru=f"Сколько элементов массива A содержится среди элементов с A[{a}] по A[{b}] включительно?",
            kk=f"A массивінің A[{a}] элементінен A[{b}] элементіне дейінгі (екеуін қоса) элементтерінің саны қанша?",
            ans=str(b - a + 1),
            errors={"endpoints_not_counted_both": str(b - a), "strictly_between": str(b - a - 1),
                    "last_index_given": str(b)})
    return dict(
        ru=f"Сколько элементов массива A находится строго между элементами A[{a}] и A[{b}]?",
        kk=f"A массивінде A[{a}] және A[{b}] элементтерінің арасында (олар кірмей) неше элемент орналасқан?",
        ans=str(b - a - 1),
        errors={"endpoints_included": str(b - a + 1), "index_difference": str(b - a), "last_index_given": str(b)})


def i_graph_edges(rng):
    n = rng.randint(5, 8)
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    e = rng.randint(n - 1, min(len(pairs), 2 * n))
    chosen = rng.sample(pairs, e)
    deg = [0] * n
    for i, j in chosen:
        deg[i] += 1
        deg[j] += 1
    ds = ", ".join(map(str, deg))
    return dict(
        ru=f"В неориентированном графе без петель и кратных рёбер {n} вершин, степени которых равны {ds}. "
           f"Сколько рёбер в этом графе?",
        kk=f"Бағытталмаған, ілмектері мен еселі қабырғалары жоқ графта {n} төбе бар, олардың дәрежелері "
           f"{ds}. Графта неше қабырға бар?",
        ans=str(e),
        errors={"degree_sum_not_halved": str(2 * e), "vertex_count_given": str(n),
                "complete_graph_edges": str(n * (n - 1) // 2)})


def _ops_text(ops, kind):
    if kind == "stack":
        return ", ".join("pop" if o is None else f"push {o}" for o in ops)
    return ", ".join("dequeue" if o is None else f"enqueue {o}" for o in ops)


def _gen_ops(rng):
    ops, size = [], 0
    for _ in range(rng.randint(7, 10)):
        if size > 1 and rng.random() < 0.4:
            ops.append(None)
            size -= 1
        else:
            ops.append(rng.randint(1, 9))
            size += 1
    return ops


def i_stack_sum(rng):
    while True:
        ops = _gen_ops(rng)
        st, st_q = [], []
        for o in ops:
            if o is None:
                st.pop()
                st_q.pop(0)
            else:
                st.append(o)
                st_q.append(o)
        if st != st_q and sum(st) != sum(st_q) and len(st) >= 2:
            break
    return dict(
        ru=f"Стек сначала пуст. Операции выполняются по порядку: {_ops_text(ops, 'stack')}. "
           f"(push x — положить x на вершину стека, pop — удалить элемент с вершины.) Найдите сумму чисел, "
           f"оставшихся в стеке.",
        kk=f"Стек алғашында бос. Операциялар ретімен орындалады: {_ops_text(ops, 'stack')}. "
           f"(push x — x санын стектің төбесіне қою, pop — төбедегі элементті алып тастау.) Стекте қалған "
           f"сандардың қосындысын табыңыз.",
        ans=str(sum(st)),
        errors={"queue_order_used": str(sum(st_q)), "pop_ignored": str(sum(o for o in ops if o is not None)),
                "top_element_only": str(st[-1])})


def i_queue_front(rng):
    while True:
        ops = _gen_ops(rng)
        q, st = [], []
        for o in ops:
            if o is None:
                q.pop(0)
                st.pop()
            else:
                q.append(o)
                st.append(o)
        if q and q[0] != q[-1] and q != st:
            break
    return dict(
        ru=f"Очередь сначала пуста. Операции выполняются по порядку: {_ops_text(ops, 'queue')}. "
           f"(enqueue x — добавить x в конец очереди, dequeue — удалить первый элемент очереди.) "
           f"Какое число стоит первым в очереди после всех операций?",
        kk=f"Кезек алғашында бос. Операциялар ретімен орындалады: {_ops_text(ops, 'queue')}. "
           f"(enqueue x — x санын кезектің соңына қосу, dequeue — кезектің бірінші элементін шығару.) "
           f"Барлық операциядан кейін кезекте бірінші тұрған сан қандай?",
        ans=str(q[0]),
        errors={"last_element_taken": str(q[-1]), "stack_order_used": str(st[-1]),
                "second_element_taken": str(q[1] if len(q) > 1 else q[0])})


def i_numbers_without_digit(rng):
    N = rng.randint(100, 999)
    d = rng.randint(1, 9)
    cnt = sum(1 for x in range(1, N + 1) if str(d) not in str(x))
    return dict(
        ru=f"Сколько натуральных чисел от 1 до {N} включительно не содержат в десятичной записи цифру {d}?",
        kk=f"1-ден {N}-ге дейінгі (екеуін қоса) натурал сандардың нешеуінің ондық жазбасында {d} цифры жоқ?",
        ans=str(cnt),
        errors={"numbers_with_digit_counted": str(N - cnt), "zero_included": str(cnt + 1),
                "formula_for_all_numbers_of_same_length": str(9 ** len(str(N)) - 1)})


def _is_prime(x):
    return x > 1 and all(x % p for p in range(2, math.isqrt(x) + 1))


def i_primes_in_range(rng):
    a = rng.randint(1, 20)
    b = a + rng.randint(25, 70)
    pr = [x for x in range(a, b + 1) if _is_prime(x)]
    errs = {"odd_numbers_counted": str(sum(1 for x in range(a, b + 1) if x % 2)),
            "composites_counted": str(sum(1 for x in range(a, b + 1) if x > 1 and not _is_prime(x)))}
    ends = sum(1 for x in (a, b) if _is_prime(x))
    if ends:
        errs["endpoints_excluded"] = str(len(pr) - ends)
    if a == 1:
        errs["one_counted_as_prime"] = str(len(pr) + 1)
    return dict(
        ru=f"Сколько простых чисел на отрезке от {a} до {b} включительно?",
        kk=f"{a}-ден {b}-ге дейінгі (екеуін қоса) аралықта неше жай сан бар?",
        ans=str(len(pr)), errors=errs)


def i_matrix_diagonal(rng):
    n = rng.randint(4, 7)
    a, b = rng.randint(1, 5), rng.randint(1, 5)
    main = sum(a * i + b * i for i in range(1, n + 1))
    anti = sum(a * i + b * (n + 1 - i) for i in range(1, n + 1))
    zero = sum(a * i + b * i for i in range(0, n))
    row = sum(a * 1 + b * j for j in range(1, n + 1))
    return dict(
        ru=f"Двумерный массив A размером {n}×{n} заполнен по правилу A[i][j] = {a}·i + {b}·j, где индексы i и j "
           f"изменяются от 1 до {n}. Найдите сумму элементов главной диагонали (A[1][1], A[2][2], …).",
        kk=f"{n}×{n} өлшемді екі өлшемді A массиві A[i][j] = {a}·i + {b}·j ережесімен толтырылған, мұндағы "
           f"i және j индекстері 1-ден {n}-ге дейін өзгереді. Басты диагональдағы (A[1][1], A[2][2], …) "
           f"элементтердің қосындысын табыңыз.",
        ans=str(main),
        errors={"anti_diagonal_summed": str(anti), "indices_from_zero": str(zero), "first_row_summed": str(row)})


def calc_programs(start, target):
    ways = [0] * (target + 1)
    ways[start] = 1
    for x in range(start + 1, target + 1):
        ways[x] = ways[x - 1] + (ways[x // 2] if x % 2 == 0 and x // 2 >= start else 0)
    return ways[target]


def calc_min_len(start, target):
    best = [10 ** 9] * (target + 1)
    best[start] = 0
    for x in range(start + 1, target + 1):
        best[x] = best[x - 1] + 1
        if x % 2 == 0 and x // 2 >= start:
            best[x] = min(best[x], best[x // 2] + 1)
    return best[target]


def i_calculator_programs(rng):
    s = rng.randint(1, 3)
    t = rng.randint(12, 40)
    errs = {"shortest_length_given": str(calc_min_len(s, t)), "target_minus_one": str(calc_programs(s, t - 1)),
            "target_plus_one": str(calc_programs(s, t + 1))}
    return dict(
        ru=f"У исполнителя Калькулятор две команды: 1) прибавь 1; 2) умножь на 2. Сколько существует программ, "
           f"которые преобразуют число {s} в число {t}?",
        kk=f"Калькулятор орындаушысының екі командасы бар: бірінші команда — 1 қосу, екінші команда — 2-ге көбейту. {s} санын {t} санына "
           f"түрлендіретін неше бағдарлама бар?",
        ans=str(calc_programs(s, t)), errors=errs)


COINS = [1, 2, 5, 10, 20, 50, 100, 200]


def i_greedy_coins(rng):
    S = rng.randint(120, 999)
    def greedy(x):
        c = 0
        for d in reversed(COINS):
            c += x // d
            x %= d
        return c
    return dict(
        ru=f"Для выплаты используются монеты номиналом 1, 2, 5, 10, 20, 50, 100 и 200 тенге. Какое наименьшее "
           f"число монет нужно, чтобы выдать {S} тенге?",
        kk=f"Төлем үшін 1, 2, 5, 10, 20, 50, 100 және 200 теңгелік монеталар қолданылады. {S} теңгені беру "
           f"үшін ең аз неше монета қажет?",
        ans=str(greedy(S)),
        errors={"remainder_paid_by_ones": str(S // 200 + S % 200), "rounded_up_by_largest_coin": str(-(-S // 200)),
                "largest_three_only": str(S // 200 + (S % 200) // 100 + (S % 100) // 50 + (S % 50))})


def lcs_len(a, b):
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, x in enumerate(a, 1):
        for j, y in enumerate(b, 1):
            dp[i][j] = dp[i - 1][j - 1] + 1 if x == y else max(dp[i - 1][j], dp[i][j - 1])
    return dp[-1][-1]


def lcsub_len(a, b):
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]:
                k += 1
            best = max(best, k)
    return best


def i_longest_common_subsequence(rng):
    a = "".join(rng.choice("ABCD") for _ in range(rng.randint(6, 8)))
    b = "".join(rng.choice("ABCD") for _ in range(rng.randint(6, 8)))
    common = sum(min(a.count(c), b.count(c)) for c in set(a))
    pref = 0
    while pref < min(len(a), len(b)) and a[pref] == b[pref]:
        pref += 1
    return dict(
        ru=f"Найдите длину наибольшей общей подпоследовательности строк {a} и {b}.",
        kk=f"{a} және {b} жолдарының ең ұзын ортақ ішкі тізбегінің ұзындығын табыңыз.",
        ans=str(lcs_len(a, b)),
        errors={"common_letters_counted": str(common), "contiguous_substring_only": str(lcsub_len(a, b)),
                "common_prefix_only": str(pref)})


def edit_distance(a, b):
    dp = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, dp[0] = dp[0], i
        for j, y in enumerate(b, 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (x != y))
            prev = cur
    return dp[-1]


WORDS = ["KITTEN", "SITTING", "SUNDAY", "SATURDAY", "FLAW", "LAWN", "GUMBO", "GAMBOL", "HORSE", "ROS", "INTENTION",
         "EXECUTION", "BOOK", "BACK", "PLANT", "PLATE", "SPRING", "STRING", "CAT", "COAT", "DESK", "DISK", "TRAIN", "RAIN"]


def i_edit_distance(rng):
    a, b = rng.sample(WORDS, 2)
    ham = sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))
    return dict(
        ru=f"Какое наименьшее число операций (вставка символа, удаление символа, замена символа) нужно, чтобы "
           f"преобразовать строку {a} в строку {b}?",
        kk=f"{a} жолын {b} жолына түрлендіру үшін ең аз неше амал (таңба қосу, таңбаны жою, таңбаны "
           f"ауыстыру) қажет?",
        ans=str(edit_distance(a, b)),
        errors={"positionwise_comparison": str(ham), "length_difference_only": str(abs(len(a) - len(b))),
                "only_insert_and_delete": str(len(a) + len(b) - 2 * lcs_len(a, b))})


def i_knapsack(rng):
    n = 5
    items = [(rng.randint(1, 8), rng.randint(2, 15)) for _ in range(n)]
    W = rng.randint(8, 16)
    dp = [0] * (W + 1)
    for w, v in items:
        for c in range(W, w - 1, -1):
            dp[c] = max(dp[c], dp[c - w] + v)
    best = dp[W]
    def greedy(key):
        left, tot = W, 0
        for w, v in sorted(items, key=key, reverse=True):
            if w <= left:
                left -= w
                tot += v
        return tot
    errs = {"greedy_by_value": str(greedy(lambda it: it[1])), "greedy_by_value_density": str(greedy(lambda it: it[1] / it[0])),
            "all_items_taken": str(sum(v for _, v in items)),
            "single_most_valuable_item": str(max(v for _, v in items))}
    lst = ", ".join(f"({w}; {v})" for w, v in items)
    return dict(
        ru=f"Вместимость рюкзака — {W} кг. Предметы заданы парами (вес в кг; ценность): {lst}. Каждый предмет "
           f"можно взять не более одного раза. Какую наибольшую суммарную ценность можно унести?",
        kk=f"Рюкзактың сыйымдылығы — {W} кг. Заттар жұптармен берілген (салмағы кг-мен; құны): {lst}. Әр затты "
           f"бір реттен артық алуға болмайды. Алып кетуге болатын ең үлкен жалпы құн қандай?",
        ans=str(best), errors=errs)

# ================================================================= реестр

TOPICS_R3 = [
    # математика
    ("math", SCHOOL, "больший корень квадратного уравнения", m_quad_larger_root),
    ("math", SCHOOL, "теорема Виета: сумма квадратов корней", m_vieta_squares),
    ("math", SCHOOL, "расстояние между точками на плоскости", m_distance_points),
    ("math", SCHOOL, "два изменения цены подряд в процентах", m_successive_percent),
    ("math", SCHOOL, "задача на совместную работу", m_joint_work),
    ("math", SCHOOL, "движение навстречу и вдогонку", m_meeting_motion),
    ("math", SCHOOL, "площадь полной поверхности цилиндра", m_cylinder_surface),
    ("math", SCHOOL, "площадь кругового сектора", m_sector_area),
    ("math", UNI, "перестановки букв слова с повторами", m_anagram_count),
    ("math", SCHOOL, "n-й член ряда, заданного рекуррентно", m_recurrent_term),
    ("math", SCHOOL, "число целых решений неравенства с модулем", m_abs_inequality_count),
    ("math", SCHOOL, "медиана ряда чисел", m_median),
    ("math", SCHOOL, "наименьшее значение квадратичной функции", m_parabola_extremum),
    ("math", SCHOOL, "расстояние от точки до прямой", m_point_line_distance),
    # физика
    ("physics", SCHOOL, "свободное падение с высоты", p_free_fall),
    ("physics", SCHOOL, "ускорение бруска с учётом трения", p_friction_acceleration),
    ("physics", SCHOOL, "скольжение по наклонной плоскости с трением", p_incline_acceleration),
    ("physics", SCHOOL, "тормозной путь автомобиля", p_braking_distance),
    ("physics", SCHOOL, "скорость отдачи при выстреле", p_gun_recoil),
    ("physics", SCHOOL, "температура смеси воды", p_mixing_temperature),
    ("physics", SCHOOL, "длина и скорость волны", p_wave_speed),
    ("physics", SCHOOL, "эхо и расстояние до преграды", p_echo_distance),
    ("physics", SCHOOL, "закон преломления света", p_refraction_sine),
    ("physics", SCHOOL, "напряжение на обмотках трансформатора", p_transformer_voltage),
    ("physics", SCHOOL, "полезная теплота при сгорании топлива", p_fuel_useful_heat),
    ("physics", SCHOOL, "энергия упругой деформации", p_spring_energy),
    ("physics", SCHOOL, "средняя скорость на двух половинах пути", p_average_speed),
    ("physics", SCHOOL, "центростремительное ускорение на повороте", p_centripetal_acceleration),
    ("physics", SCHOOL, "плотность сплава двух металлов", p_alloy_density),
    # химия
    ("chemistry", SCHOOL, "степень окисления в соединении", c_oxidation_state),
    ("chemistry", SCHOOL, "число нейтронов в ядре изотопа", c_neutron_count),
    ("chemistry", SCHOOL, "средняя атомная масса по изотопам", c_isotope_mean_mass),
    ("chemistry", SCHOOL, "объём щёлочи на нейтрализацию кислоты", c_titration_volume),
    ("chemistry", SCHOOL, "растворимость соли в воде", c_solubility),
    ("chemistry", SCHOOL, "строение катионов и анионов", c_electrons_in_ion),
    ("chemistry", UNI, "тепловой эффект растворения по калориметру", c_heat_of_dissolution),
    ("chemistry", SCHOOL, "сумма коэффициентов в уравнении реакции", c_sum_of_coefficients),
    ("chemistry", SCHOOL, "число σ-связей в молекуле алкана", c_alkane_bonds),
    ("chemistry", UNI, "моляльная концентрация раствора", c_molality),
    # информатика
    ("informatics", SCHOOL, "число ячеек массива в диапазоне индексов", i_array_range),
    ("informatics", UNI, "число рёбер графа по степеням вершин", i_graph_edges),
    ("informatics", SCHOOL, "стек: сумма оставшихся чисел", i_stack_sum),
    ("informatics", SCHOOL, "очередь: что стоит первым в конце", i_queue_front),
    ("informatics", SCHOOL, "числа без заданной цифры", i_numbers_without_digit),
    ("informatics", SCHOOL, "простые числа в промежутке", i_primes_in_range),
    ("informatics", SCHOOL, "сумма главной диагонали двумерного массива", i_matrix_diagonal),
    ("informatics", SCHOOL, "число программ исполнителя Калькулятор", i_calculator_programs),
    ("informatics", UNI, "жадный алгоритм: выдача монетами", i_greedy_coins),
    ("informatics", UNI, "наибольшая общая подпоследовательность", i_longest_common_subsequence),
    ("informatics", UNI, "расстояние Левенштейна", i_edit_distance),
    ("informatics", UNI, "задача о рюкзаке", i_knapsack),
]

# ================================================================= защита от утечки в проверочные наборы

# слова-основы (6 первых букв), которые общие для многих тем и сами по себе не означают совпадения
GENERIC_STEMS = {"нераве", "уравне", "формул", "задача", "значен", "количе", "площад", "скорос", "расчёт", "расчет",
                 "ускоре", "число ", "разных", "энерги", "массив", "напряж", "давлен", "соедин", "уровне",
                 "степен", "вещест", "раство", "функци", "кислот", "реакци", "теплот", "газовы", "темпер",
                 "алгори", "прямой", "объёмн", "двумер", "объём", "вершин"}
# ключевые корни тем проверочных наборов (дополнительно к динамической сверке по файлам)
LEAK_ROOTS = ["выход продукта", "избыток", "недостат", "количество вещества", "массовая доля", "молярная масса по",
              "объём газа", "объем газа", "число частиц", "алфавитн", "единицы измерения", "двоичн", "восьмерич",
              "шестнадцатерич", "десятичной системы", "системы счисления", "системы числения", "таблица истинности",
              "целочисленн", "остаток", "светодиод", "делитель", "закон ома", "конденсатор", "компенсаци",
              "уитстон", "мощность электрическ", "работа электрическ", "зажимах", "последовательное соединение",
              "параллельное соединение", "смешанное соединение", "постоянная времени", "rc", "резонанс",
              "колебательн", "ph ", "гесс", "фарадей", "кинетика", "константа равновесия", "разбавлени",
              "бинарн", "двоичный поиск", "дополнительный код", "информационный объём", "кратчайший путь",
              "маска", "растров", "числа операций", "пузырьк", "рекурсивн", "замечательн", "по частям",
              "логарифм", "комплексн", "производная сложной", "сочетани", "размещени", "геометрической прогрессии",
              "бернулли", "тригонометрическ", "байес", "карно", "под углом", "радиоактивн", "мёртвая петля",
              "неупругий", "пружинного маятника", "менделеев", "клапейрон", "линзы", "фотоэффект", "определённый интеграл"]

_LEAK_FILES = ["eval/unseen_courses.csv", "synth/holdout_topics.csv", "check.csv", "train.csv"]


def _words(topic):
    return [w for w in re.findall(r"[a-zа-яё]+", topic.lower())]


def protected_topics():
    out = set()
    for rel in _LEAK_FILES:
        p = DATA / rel
        if p.exists():
            with open(p, encoding="utf-8") as fh:
                out |= {r["topic"].strip().lower() for r in csv.DictReader(fh)}
    return out


def protected_task_texts():
    out = set()
    for rel in _LEAK_FILES:
        p = DATA / rel
        if p.exists():
            with open(p, encoding="utf-8") as fh:
                out |= {r["task"] for r in csv.DictReader(fh)}
    return out


def leaks(topic):
    """Причины, по которым тему нельзя брать (пусто — можно): совпадение с темой проверочных файлов,
    общее значимое слово или ключевой корень."""
    t = topic.lower()
    why = [f"корень «{r}»" for r in LEAK_ROOTS if r in t + " "]
    prot = protected_topics()
    if t in prot:
        why.append("тема есть в проверочных файлах")
    mine = {w[:6] for w in _words(t) if len(w) >= 6} - GENERIC_STEMS
    for p in prot:
        common = mine & ({w[:6] for w in _words(p) if len(w) >= 6} - GENERIC_STEMS)
        if common:
            why.append(f"общее слово «{sorted(common)[0]}…» с темой «{p}»")
            break
    return why


# темы, которые просились в набор, но совпадают с проверочными; генераторов для них нет
SKIPPED_CANDIDATES = [
    "делитель напряжения", "постоянная времени RC-цепи", "перевод из десятичной системы в двоичную",
    "число частиц", "массовая доля вещества в растворе", "маска подсети", "формула Байеса",
    "закон Ома для участка цепи", "сумма геометрической прогрессии", "двоичный поиск",
    "объём газа при нормальных условиях", "выход продукта реакции", "избыток и недостаток",
    "таблица истинности логического выражения", "единицы измерения информации",
    "последовательное соединение резисторов", "энергия заряженного конденсатора", "закон радиоактивного распада",
    "pH слабой кислоты", "логарифмическое уравнение и ОДЗ", "схема Бернулли", "уравнение Менделеева — Клапейрона",
]
