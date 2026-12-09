"""Разбор kk-ответов модели из отчёта замера: ручная разметка дефектов, автоматические проверки,
слабые kk-темы для следующего круга генерации.

Вход — BENCH_REPORT.md (раздел «Ответы модели», пишет bench/run_bench.py) и data/check.csv
(тема и предмет записи по id). Ручная разметка MANUAL — чтение всех 55 kk-ответов замера
reports/image_f1 (модель F1, 09.12): у каждой записи список типов дефектов.

Типы дефектов:
  grammar    падеж, согласование, форма глагола, частица («шығу жұмысыға», «өзгереді бе?», «санны»)
  mixed      русское слово, латиница или чужой знак внутри казахского текста («ты», «зөlek», «，»)
  calque     калька или несуществующее слово («департмаларды», «тыңдалған ықтималдық», «кемақ»)
  fragment   обрывок: шаг без сказуемого или оборванная формула («ΔH», «x^(n+1)/(n−)»)
  question   проверочный вопрос без смысла или не по задаче («… бола ма, әлсіз?»)
  wrong      неверная по сути подсказка или формула («кинетикалық энергиясын 0-ге қой»)
  repeat     повтор: фраза по кругу или вопрос/шаг повторяет другое поле

Запуск:
  python scripts/kk_review.py                                    # частоты, примеры, охват проверок
  python scripts/kk_review.py --weak-out data/synth/weak_topics_kk.txt
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data" / "synth"))
import kk_checks as K  # noqa: E402

REPORT = ROOT / "reports" / "image_f1" / "BENCH_REPORT.md"
CHECK = ROOT / "data" / "check.csv"
TYPES = ("grammar", "mixed", "calque", "fragment", "question", "wrong", "repeat")
TYPE_RU = {"grammar": "грамматика", "mixed": "смешение с русским/латиницей", "calque": "кальки и несуществующие слова",
           "fragment": "обрывки", "question": "бессмысленный вопрос", "wrong": "неверная по сути подсказка",
           "repeat": "повтор"}

# Ручная разметка kk-ответов reports/image_f1/BENCH_REPORT.md (id записи check.csv -> дефекты).
# Пустой список — ответ без замечаний.
MANUAL: dict[int, tuple[str, ...]] = {
    3: ("fragment", "grammar", "question"),         # «τ = RC секундпен»; «секундтен үлкен … заряд қандай»
    4: ("grammar", "wrong", "question"),            # «1/d-нан айналды»; «1/F-ға көбейтіп, тап»; «әлсіз зат үшін?»
    5: ("grammar", "calque", "question"),           # «дифференциалды қой», «x-кеңілтті»; «тауып, санадың?»
    6: ("grammar", "wrong", "calque", "repeat"),    # C(n,k)·2^(−n)·1/2^k; «тыңдалған ықтималдығына» ×2; «өзгереді бе»
    7: ("question",),                               # «қанша грамы шығады, ал оның жетілуі мүмкін емес?»
    9: ("grammar", "calque", "question", "repeat", "wrong"),  # «өтінді»; «Кейін … кейін»; «екі есе азая ма, әлсіз?»
    10: ("wrong", "grammar", "question"),           # «кинетикалық энергиясын 0-ге қой»; «шығу жұмысыға»
    12: ("question",),                              # «мүмкіндік берілген зат мөлшерін … қалай таптың?»
    13: (),
    15: ("wrong",),                                 # «әр жолы 50%-ды ескер»
    16: ("wrong", "grammar", "question", "repeat", "calque"),  # «πx = 0, 2πx = 0»; «яғені», «түсетіледі»
    19: ("mixed", "fragment", "calque"),            # «Дұрыс: ты …»; «Цикл ішкі»; «Үшбаста қозғалу қажем»
    22: ("wrong", "grammar"),                       # «Пирсондің теңдеуі» (Байес); «шарт өзгереді?»
    24: ("grammar", "fragment", "wrong", "question"),  # «Жақша энергияларын кДж/моль болатын»; Kc вместо Гесса
    28: (),
    29: ("wrong", "calque", "repeat", "question", "mixed"),  # «кемадан»; «Осыған，»; шаг 4 = диагноз = вопрос
    31: ("fragment",),                              # шаг «ΔH»; «бір моль отынға келетін»
    33: ("calque", "repeat", "wrong", "question", "grammar"),  # «департмаларды», «логарифмдерленген ең аз битте» ×4
    34: ("wrong",),                                 # вопрос: 4 -> 16 цветов названо «азайтса»
    35: ("calque", "fragment", "wrong"),            # «біргеді»; «x^(n+1)/(n−)»; «√x шектеріне»
    36: ("calque", "wrong", "question", "grammar", "repeat"),  # «ашкелер», «кемақ» ×2; «Теріс жолды»
    39: ("grammar", "question"),                    # «көлемді қалай өзгереді? … тәуелдімін?»
    41: ("wrong", "calque"),                        # «Шағыннан үлкен мүшелер қосындысына қос»
    42: (),
    43: (),
    49: ("mixed", "calque", "fragment", "grammar"),  # «Пифагоров заңбын», «зөlek»; шаг «zⁿ»
    50: ("calque", "wrong", "repeat", "question"),  # «соғылымды», V = m/M; вопрос повторяет шаг
    51: (),
    52: ("calque", "wrong", "grammar", "question", "repeat"),  # «концентрацияды»; c = c₁·V/(c₁ + V/v₂)
    53: ("wrong", "question", "fragment"),          # L = d·sin α/(v·cos α); «Кедергісі ескерілмейді»
    55: (),
    58: ("wrong",),                                 # Kₐ = [H⁺][OOH]/[H₂]
    59: ("grammar", "calque", "wrong", "question"),  # «өзгетпе көрсеткішке қояды»; «… > 1 неге тең?»
    61: ("wrong", "grammar", "question"),           # «5 адамның жартысына»; «ме, әлді? Ал … ма?»
    64: ("calque", "wrong", "grammar"),             # «кері айнының инверсиясын»; ∫v·u' = v·u − ∫v·u'
    65: ("grammar",),                               # «тұзаққа қысым қандай»
    66: ("question",),                              # «неше рет шақыру қосындысы керек?»
    67: ("fragment", "question"),                   # «Ал ше?»
    71: ("question", "grammar"),                    # «қалай жазасып, шыға ма?»
    72: (),
    75: ("grammar", "wrong", "question"),           # «нөлден қатаң кіреді»; «санны … шешдің бе?»
    76: ("grammar",),                               # «пе, әлсе өзгеше пе?»
    78: ("repeat", "wrong"),                        # «тауып тұрған заттың» по кругу; «бұл күшті қышқыл»
    80: ("wrong", "question", "calque"),            # «Никель үшін O₂ заттың формуласын»; «яғой ме?»
    81: ("wrong", "grammar", "question"),           # «көлемді метрге бөлдің»; «1000-ға көбейт»
    82: (),
    83: ("question",),                              # «H₂ молярлық массасын 16 г/моль деп алса»
    87: ("wrong", "question", "grammar"),           # «10 Ом-қа тізбектей қосылған 2 Ом-ды жалға»
    88: (),
    89: ("wrong", "grammar", "question"),           # «Жылудың массасын тауып, импульстерді жояды»
    90: ("wrong",),                                 # «Түйіндер: A, B, …, F» — из другой задачи
    92: ("wrong", "grammar"),                       # «концентрация … коэффициентіне тең»; «шығармапа ма»
    93: ("calque", "wrong", "grammar"),             # «қатаңдық күйде диссиптив»; «периоді»
    95: ("grammar",),                               # «кПада», «газның»
    96: ("wrong", "grammar"),                       # H₂SO₄ в задаче про HCl; «Кышқылды»
}


def parse_report(path: Path = REPORT) -> dict[int, dict]:
    """{id: {subject, lang, diag, steps, check}} из раздела «Ответы модели»."""
    out: dict[int, dict] = {}
    cur = None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^### \[(\d+)\] (\w+), (\w+)", line)
        if m:
            cur = {"subject": m.group(2), "lang": m.group(3), "diag": "", "steps": [], "check": ""}
            out[int(m.group(1))] = cur
            continue
        if cur is None:
            continue
        if line.startswith("- Диагноз: "):
            cur["diag"] = line[len("- Диагноз: "):]
        elif re.match(r"^- Шаг \d+: ", line):
            cur["steps"].append(line.split(": ", 1)[1])
        elif line.startswith("- Проверочный вопрос: "):
            cur["check"] = line[len("- Проверочный вопрос: "):]
    return out


def fields(a: dict) -> list[str]:
    return [a["diag"], *a["steps"], a["check"]]


def load_topics(path: Path = CHECK) -> dict[int, tuple[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        return {int(r["id"]): (r["subject"], r["topic"]) for r in csv.DictReader(f)}


def frequencies(manual: dict[int, tuple[str, ...]] = MANUAL) -> Counter:
    return Counter(t for v in manual.values() for t in v)


def weak_topics(manual: dict, topics: dict[int, tuple[str, str]]) -> list[dict]:
    """Темы по убыванию доли «тяжёлых» дефектов (wrong, question, calque, repeat весят 2, прочие 1)."""
    heavy = {"wrong": 2, "question": 2, "calque": 2, "repeat": 2}
    by: dict[tuple[str, str], list[int]] = defaultdict(list)
    for rid, types in manual.items():
        by[topics[rid]].append(sum(heavy.get(t, 1) for t in types))
    rows = [{"subject": s, "topic": t, "n": len(v), "score": sum(v) / len(v), "bad": sum(x > 0 for x in v)}
            for (s, t), v in by.items()]
    return sorted(rows, key=lambda r: (-r["score"], -r["n"], r["subject"], r["topic"]))


# Тема check.csv -> тема генератора data/synth/gen_tasks.py с тем же навыком (сам генератор берёт
# только темы, которых нет в train.csv, поэтому точных совпадений нет). Сопоставление ручное:
# автоматическое по общим словам давало «закон радиоактивного распада» -> «закон Ома».
RELATED: dict[str, tuple[str, str]] = {
    "информационный объём сообщения": ("i_audio_size", "биты на символ/отсчёт и перевод в байты"),
    "объём растрового изображения": ("i_audio_size", "биты на пиксель/отсчёт и перевод в байты"),
    "разбавление растворов": ("c_molar_concentration", "c = n/V, объём раствора"),
    "pH сильной кислоты": ("c_base_ph", "pH через lg концентрации ионов"),
    "pH слабой кислоты": ("c_base_ph", "pH через lg концентрации ионов"),
    "логарифмическое уравнение и ОДЗ": ("m_exponential_equation", "показательные и логарифмические уравнения"),
    "производная сложной функции": ("m_quotient_derivative", "правила дифференцирования"),
    "сумма геометрической прогрессии": ("m_arithmetic_sum", "сумма прогрессии по формуле"),
    "схема Бернулли": ("m_dice_probability", "классическая вероятность"),
    "сочетания и размещения": ("i_grid_paths", "число сочетаний C(n, k)"),
    "определённый интеграл степенной функции": ("m_area_parabola_line", "определённый интеграл многочлена"),
    "интегрирование по частям": ("m_area_parabola_line", "определённый интеграл"),
    "закон Гесса": ("c_thermochemical", "теплота по термохимическому уравнению"),
    "расчёт по недостатку": ("c_product_mass", "масса продукта по уравнению реакции"),
    "количество вещества и число частиц": ("c_molar_mass", "n = m/M"),
    "массовая доля элемента": ("c_molar_mass", "молярная масса по формуле"),
    "период пружинного маятника": ("p_math_pendulum", "период колебаний T = 2π√…"),
    "смешанное соединение резисторов": ("p_ohm_full_circuit", "сопротивление цепи"),
    "дальность полёта тела, брошенного под углом": ("p_uniform_acceleration", "равноускоренное движение"),
}


def render_weak(ranked: list[dict], n: int) -> str:
    lines = ["# kk-темы, где модель слабее: ручная разметка 55 kk-ответов замера reports/image_f1",
             "# (scripts/kk_review.py; вес дефекта: неверная подсказка, бессмысленный вопрос, калька, повтор — 2,",
             "# грамматика, смешение, обрывок — 1; средний вес на запись темы). Тема check.csv -> тема генератора",
             "# с тем же навыком (RELATED в scripts/kk_review.py); темы без пары в генераторе — в конце файла.",
             "# для: python data/synth/gen_tasks.py --topics @data/synth/weak_topics_kk.txt"]
    picked: dict[str, list] = {}
    unmapped = []
    for r in ranked:
        if r["score"] == 0:
            break
        if r["topic"] not in RELATED:
            unmapped.append(r)
            continue
        fn, why = RELATED[r["topic"]]
        if fn not in picked and len(picked) >= n:
            continue
        picked.setdefault(fn, []).append((r, why))
    for fn, reasons in picked.items():
        lines.append("")
        for r, why in reasons:
            lines.append(f"# {r['subject']} / {r['topic']}: kk-записей {r['n']}, с дефектами {r['bad']}, "
                         f"вес {r['score']:.1f}; общий навык: {why}")
        lines.append(fn)
    if unmapped:
        lines += ["", "# слабые темы без пары в генераторе (нужна новая функция gen_tasks.py):"]
        lines += [f"#   {r['subject']} / {r['topic']}: вес {r['score']:.1f}" for r in unmapped]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", type=Path, default=REPORT)
    ap.add_argument("--check", type=Path, default=CHECK)
    ap.add_argument("--examples", type=int, default=10)
    ap.add_argument("--weak-out", type=Path, help="записать список тем для gen_tasks.py")
    ap.add_argument("-n", type=int, default=8, help="тем генератора в списке")
    args = ap.parse_args(argv)

    answers = {k: v for k, v in parse_report(args.report).items() if v["lang"] == "kk"}
    missing = sorted(set(answers) ^ set(MANUAL))
    if missing:
        print(f"разметка и отчёт расходятся по id: {missing}")
    labeled = {k: MANUAL[k] for k in answers if k in MANUAL}
    freq = frequencies(labeled)
    n = len(labeled)
    print(f"kk-ответов: {n}, без замечаний: {sum(not v for v in labeled.values())}")
    for t in TYPES:
        ids = [k for k, v in labeled.items() if t in v]
        print(f"  {TYPE_RU[t]:<32} {freq[t]:>3} ({100 * freq[t] / max(n, 1):.0f} %)  id: {ids[:args.examples]}")

    print("автоматические проверки (data/synth/kk_checks.py) на тех же ответах:")
    auto = {k: K.check_fields(fields(a)) for k, a in answers.items()}
    for name in K.CHECKS:
        hit = [k for k, h in auto.items() if name in h]
        print(f"  {name:<9} {len(hit):>3} записей: " + "; ".join(f"{k} {auto[k][name]}" for k in hit[:args.examples]))
    caught = [k for k, v in labeled.items() if v and auto.get(k)]
    print(f"записей с дефектом по разметке: {sum(bool(v) for v in labeled.values())}, из них поймано проверками: {len(caught)}")
    print(f"ложных (проверка сработала, разметка чистая): {[k for k, v in labeled.items() if not v and auto.get(k)]}")

    topics = load_topics(args.check)
    ranked = weak_topics(labeled, topics)
    print("темы по весу дефектов:")
    for r in ranked:
        print(f"  {r['score']:.1f}  {r['subject']} / {r['topic']} ({r['bad']} из {r['n']})")
    if args.weak_out:
        args.weak_out.write_text(render_weak(ranked, args.n), encoding="utf-8")
        print(f"-> {args.weak_out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
