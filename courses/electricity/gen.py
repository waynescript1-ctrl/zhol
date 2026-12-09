"""Учебный пакет «Электричество и электроника»: генератор задач ru/kk.

Темы и формулы взяты из лабораторных автора (PhysLab: мост Уитстона №32, ЭДС методом
компенсации №33, RLC-контур; CircuitLab: закон Ома, делитель, светодиод с гасящим
резистором, зарядка конденсатора, мощность). Тексты задач написаны заново.

Каждая тема — функция gen(rng) -> dict: условие ru и kk (числа в одном и том же порядке),
верный ответ (вычислен кодом) и типичные ошибки ученика с меткой error_type.
Скрипт детерминирован (SEED из course.json) и пишет tasks.csv рядом с собой.

Запуск: python courses/electricity/gen.py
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
from gen_tasks import COLUMNS, fmt, num  # noqa: E402

COURSE = json.loads((HERE / "course.json").read_text(encoding="utf-8"))
SEED = COURSE["seed"]
ID_START = COURSE["id_start"]
PER_LANG = 6          # задач на тему и язык: 14 тем × 6 × 2 = 168
P_CORRECT = 0.25      # доля верных ответов ученика
SCHOOL, UNI = "старшая школа", "вуз"


def pick(rng, seq):
    return seq[rng.randrange(len(seq))]


# ---------------------------------------------------------------- темы


def ohm_section(rng):
    R = pick(rng, [47, 68, 100, 150, 220, 330, 470, 560, 680, 820, 1000])
    I = pick(rng, [2, 4, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50])
    return dict(
        ru=f"Через резистор сопротивлением {R} Ом течёт ток {I} мА. Найдите напряжение на "
           f"резисторе. Ответ округлите до сотых, в вольтах.",
        kk=f"Кедергісі {R} Ом резистор арқылы {I} мА ток өтеді. Резистордағы кернеуді табыңыз. "
           f"Жауабын вольтпен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(I * R / 1000),
        errors={
            "milliamps_not_converted": fmt(I * R),
            "ohm_law_inverted": fmt(R * 1000 / I),
        })


def series(rng):
    R1, R2, R3 = rng.randint(2, 15), rng.randint(2, 15), rng.randint(2, 15)
    U = pick(rng, [9, 12, 24, 36, 48])
    par = 1 / (1 / R1 + 1 / R2 + 1 / R3)
    return dict(
        ru=f"Три резистора сопротивлением {R1} Ом, {R2} Ом и {R3} Ом соединены последовательно и "
           f"подключены к источнику напряжением {num(U)} В. Найдите силу тока в цепи. "
           f"Ответ округлите до сотых, в амперах.",
        kk=f"Кедергілері {R1} Ом, {R2} Ом және {R3} Ом үш резистор тізбектей жалғанып, кернеуі "
           f"{num(U)} В ток көзіне қосылған. Тізбектегі ток күшін табыңыз. "
           f"Жауабын ампермен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(U / (R1 + R2 + R3)),
        errors={
            "series_as_parallel": fmt(U / par),
            "one_resistor_only": fmt(U / R1),
        })


def parallel(rng):
    R1, R2 = rng.randint(3, 60), rng.randint(3, 60)
    U = pick(rng, [3, 4.5, 6, 9, 12, 24])
    return dict(
        ru=f"Резисторы сопротивлением {R1} Ом и {R2} Ом соединены параллельно и подключены к "
           f"источнику напряжением {num(U)} В. Найдите силу тока в неразветвлённой части цепи. "
           f"Ответ округлите до сотых, в амперах.",
        kk=f"Кедергілері {R1} Ом және {R2} Ом екі резистор параллель жалғанып, кернеуі {num(U)} В "
           f"ток көзіне қосылған. Тізбектің тармақталмаған бөлігіндегі ток күшін табыңыз. "
           f"Жауабын ампермен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(U / R1 + U / R2),
        errors={
            "parallel_as_series": fmt(U / (R1 + R2)),
            "one_branch_only": fmt(U / R1),
        })


def power(rng):
    R = rng.randint(5, 120)
    I = pick(rng, [0.5, 1, 1.5, 2, 2.5, 3, 4, 5])
    return dict(
        ru=f"Через нагреватель сопротивлением {R} Ом течёт ток {num(I)} А. Найдите мощность "
           f"нагревателя. Ответ округлите до десятых, в ваттах.",
        kk=f"Кедергісі {R} Ом қыздырғыш арқылы {num(I)} А ток өтеді. Қыздырғыштың қуатын табыңыз. "
           f"Жауабын ваттпен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(I * I * R, 1),
        errors={
            "current_not_squared": fmt(I * R, 1),
            "power_divided_by_resistance": fmt(I * I / R, 1),
        })


def work(rng):
    P = pick(rng, [9, 11, 15, 40, 60, 75, 100, 150, 500, 800, 1200, 2000])
    t = pick(rng, [2, 3, 5, 10, 12, 15, 20, 30, 45])
    return dict(
        ru=f"Электроприбор мощностью {P} Вт работал {t} мин. Какую работу совершил электрический "
           f"ток? Ответ округлите до десятых, в килоджоулях.",
        kk=f"Қуаты {P} Вт электр аспабы {t} минут жұмыс істеді. Электр тогының атқарған жұмысын "
           f"табыңыз. Жауабын кДж-мен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(P * t * 60 / 1000, 1),
        errors={
            "minutes_not_seconds": fmt(P * t / 1000, 1),
            "joules_not_kilojoules": fmt(P * t * 60, 1),
        })


def divider(rng):
    R1, R2 = pick(rng, [1, 2.2, 3.3, 4.7, 6.8, 10, 15, 22]), pick(rng, [1, 2.2, 3.3, 4.7, 6.8, 10, 15, 22])
    U = pick(rng, [5, 9, 12, 15, 24])
    return dict(
        ru=f"Делитель напряжения собран из двух последовательно соединённых резисторов: "
           f"R₁ = {num(R1)} кОм и R₂ = {num(R2)} кОм. Он подключён к источнику напряжением {U} В. "
           f"Найдите напряжение на резисторе R₂ (выход делителя). Ответ округлите до сотых, в вольтах.",
        kk=f"Кернеу бөлгіш тізбектей жалғанған екі резистордан тұрады: R₁ = {num(R1)} кОм және "
           f"R₂ = {num(R2)} кОм. Ол кернеуі {U} В ток көзіне қосылған. R₂ резисторындағы кернеуді "
           f"(бөлгіштің шығыс кернеуін) табыңыз. Жауабын вольтпен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(U * R2 / (R1 + R2)),
        errors={
            "divider_wrong_resistor": fmt(U * R1 / (R1 + R2)),
            "divider_ratio_without_sum": fmt(U * R2 / R1),
        })


def rc_tau(rng):
    R = pick(rng, [1, 2, 2.2, 3.3, 4.7, 5, 10, 22, 47])
    C = pick(rng, [10, 22, 47, 100, 220, 470])
    return dict(
        ru=f"Конденсатор ёмкостью {C} мкФ заряжается через резистор сопротивлением {num(R)} кОм. "
           f"Найдите постоянную времени RC-цепи. Ответ округлите до десятых, в миллисекундах.",
        kk=f"Сыйымдылығы {C} мкФ конденсатор кедергісі {num(R)} кОм резистор арқылы зарядталады. "
           f"RC-тізбектің уақыт тұрақтысын табыңыз. Жауабын мс-пен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt(R * C, 1),  # кОм · мкФ = мс
        errors={
            "kilo_not_converted": fmt(R * C / 1000, 1),
            "micro_as_milli": fmt(R * C * 1000, 1),
        })


def rc_charge(rng):
    U0 = pick(rng, [5, 9, 12, 15, 24])
    R = pick(rng, [1, 2, 5, 10])
    C = pick(rng, [10, 47, 100, 220])
    tau = R * C / 1000  # с
    t = pick(rng, [0.5, 1, 1.5, 2, 3]) * tau
    t = float(f"{t:.3g}")
    return dict(
        ru=f"Незаряженный конденсатор ёмкостью {C} мкФ подключают через резистор {R} кОм к источнику "
           f"напряжением {U0} В. Каким будет напряжение на конденсаторе через {num(t)} с? "
           f"Ответ округлите до сотых, в вольтах.",
        kk=f"Сыйымдылығы {C} мкФ зарядталмаған конденсатор кедергісі {R} кОм резистор арқылы кернеуі "
           f"{U0} В ток көзіне қосылады. {num(t)} с өткеннен кейін конденсатордағы кернеу қандай болады? "
           f"Жауабын вольтпен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(U0 * (1 - math.exp(-t / tau))),
        errors={
            "rc_charge_vs_discharge": fmt(U0 * math.exp(-t / tau)),
            "linear_charging": fmt(U0 * t / tau) if t < tau else None,
        })


def cap_energy(rng):
    C = pick(rng, [10, 22, 47, 100, 220, 470, 1000])
    U = pick(rng, [5, 6, 9, 12, 16, 25, 50])
    return dict(
        ru=f"Конденсатор ёмкостью {C} мкФ заряжен до напряжения {U} В. Найдите энергию "
           f"конденсатора. Ответ округлите до сотых, в миллиджоулях.",
        kk=f"Сыйымдылығы {C} мкФ конденсатор {U} В кернеуге дейін зарядталған. Конденсатордың "
           f"энергиясын табыңыз. Жауабын мДж-мен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(C * U * U / 2000),  # мкФ · В² / 2 -> мДж
        errors={
            "energy_without_half": fmt(C * U * U / 1000),
            "voltage_not_squared": fmt(C * U / 2000),
        })


def terminal_voltage(rng):
    E = pick(rng, [1.5, 3, 4.5, 6, 9, 12, 24])
    r = pick(rng, [0.5, 1, 1.5, 2, 3])
    R = rng.randint(2, 30)
    return dict(
        ru=f"К источнику с ЭДС {num(E)} В и внутренним сопротивлением {num(r)} Ом подключён резистор "
           f"сопротивлением {R} Ом. Найдите напряжение на зажимах источника. "
           f"Ответ округлите до сотых, в вольтах.",
        kk=f"ЭҚК-і {num(E)} В, ішкі кедергісі {num(r)} Ом ток көзіне кедергісі {R} Ом резистор "
           f"жалғанған. Ток көзінің қысқыштарындағы кернеуді табыңыз. "
           f"Жауабын вольтпен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(E * R / (R + r)),
        errors={
            "internal_resistance_ignored": fmt(E),
            "internal_drop_instead": fmt(E * r / (R + r)),
        })


def led_resistor(rng):
    U = pick(rng, [5, 9, 12, 15, 24])
    Ul = pick(rng, [1.8, 2, 2.1, 3, 3.2])
    I = pick(rng, [5, 10, 15, 20, 25])
    return dict(
        ru=f"Светодиод с прямым напряжением {num(Ul)} В и рабочим током {I} мА подключают к "
           f"источнику напряжением {U} В через последовательный резистор. Найдите сопротивление "
           f"резистора. Ответ округлите до десятых, в омах.",
        kk=f"Тура кернеуі {num(Ul)} В, жұмыс тогы {I} мА жарықдиод тізбектей жалғанған резистор "
           f"арқылы кернеуі {U} В ток көзіне қосылады. Резистордың кедергісін табыңыз. "
           f"Жауабын оммен, ондыққа дейін дөңгелектеңіз.",
        ans=fmt((U - Ul) * 1000 / I, 1),
        errors={
            "led_drop_ignored": fmt(U * 1000 / I, 1),
            "milliamps_not_converted": fmt((U - Ul) / I, 1),
        })


def wheatstone(rng):
    while True:
        R1, R2 = pick(rng, [10, 20, 25, 40, 50, 100, 200, 400]), pick(rng, [10, 20, 25, 40, 50, 100, 200, 400])
        if R1 != R2:
            break
    R = pick(rng, [12.5, 24, 36, 48.2, 60, 73.6, 95.6, 126.8])
    return dict(
        ru=f"Мост Уитстона уравновешен (ток через гальванометр равен нулю). Плечи отношения: "
           f"R₁ = {R1} Ом и R₂ = {R2} Ом, магазин сопротивлений показывает R = {num(R)} Ом. "
           f"Условие равновесия: Rx / R = R₁ / R₂. Найдите неизвестное сопротивление Rx. "
           f"Ответ округлите до сотых, в омах.",
        kk=f"Уитстон көпірі тепе-теңдікте (гальванометр арқылы ток жүрмейді). Қатынас иықтары: "
           f"R₁ = {R1} Ом және R₂ = {R2} Ом, кедергілер магазині R = {num(R)} Ом мәнін көрсетеді. "
           f"Тепе-теңдік шарты: Rx / R = R₁ / R₂. Белгісіз Rx кедергісін табыңыз. "
           f"Жауабын оммен, жүздікке дейін дөңгелектеңіз.",
        ans=fmt(R * R1 / R2),
        errors={
            "bridge_ratio_inverted": fmt(R * R2 / R1),
            "ratio_not_applied": fmt(R),
        })


EN = 1.01836  # нормальный элемент Вестона, как в PhysLab №33


def compensation(rng):
    while True:
        lN, lx = rng.randint(30, 70), rng.randint(20, 95)
        if lN != lx:
            break
    return dict(
        ru=f"ЭДС измеряют методом компенсации. Нормальный элемент с ЭДС {num(EN)} В "
           f"уравновешивается при длине реохорда {lN} см, исследуемый элемент — при длине {lx} см. "
           f"Найдите ЭДС исследуемого элемента. Ответ округлите до тысячных, в вольтах.",
        kk=f"ЭҚК компенсация әдісімен өлшенеді. ЭҚК-і {num(EN)} В қалыпты элемент реохордтың {lN} см "
           f"ұзындығында теңгеріледі, зерттелетін элемент — {lx} см ұзындығында. Зерттелетін "
           f"элементтің ЭҚК-ін табыңыз. Жауабын вольтпен, мыңдыққа дейін дөңгелектеңіз.",
        ans=fmt(EN * lx / lN, 3),
        errors={
            "length_ratio_inverted": fmt(EN * lN / lx, 3),
            "reference_emf_ignored": fmt(lx / lN, 3),
        })


def resonance(rng):
    L = pick(rng, [1, 2, 5, 10, 20, 50, 100])
    C = pick(rng, [0.1, 0.22, 0.47, 1, 2.2, 4.7, 10])
    LC = L * C * 1e-9  # мГн · мкФ -> Гн · Ф
    return dict(
        ru=f"Колебательный контур состоит из катушки индуктивностью {L} мГн и конденсатора ёмкостью "
           f"{num(C)} мкФ. Найдите резонансную частоту контура. Ответ округлите до целого, в герцах.",
        kk=f"Тербелмелі контур индуктивтілігі {L} мГн катушкадан және сыйымдылығы {num(C)} мкФ "
           f"конденсатордан тұрады. Контурдың резонанстық жиілігін табыңыз. "
           f"Жауабын герцпен, бүтін санға дейін дөңгелектеңіз.",
        ans=fmt(1 / (2 * math.pi * math.sqrt(LC)), 0),
        errors={
            "angular_instead_of_frequency": fmt(1 / math.sqrt(LC), 0),
            "root_forgotten": fmt(1 / (2 * math.pi * LC), 0),
        })


TOPICS = [  # (уровень, тема, генератор)
    (SCHOOL, "закон Ома для участка цепи", ohm_section),
    (SCHOOL, "последовательное соединение резисторов", series),
    (SCHOOL, "параллельное соединение резисторов", parallel),
    (SCHOOL, "мощность электрического тока", power),
    (SCHOOL, "работа электрического тока", work),
    (SCHOOL, "делитель напряжения", divider),
    (SCHOOL, "постоянная времени RC-цепи", rc_tau),
    (SCHOOL, "зарядка конденсатора через резистор", rc_charge),
    (SCHOOL, "энергия заряженного конденсатора", cap_energy),
    (SCHOOL, "напряжение на зажимах источника", terminal_voltage),
    (SCHOOL, "гасящий резистор для светодиода", led_resistor),
    (UNI, "мост Уитстона", wheatstone),
    (UNI, "измерение ЭДС методом компенсации", compensation),
    (UNI, "резонансная частота колебательного контура", resonance),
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
