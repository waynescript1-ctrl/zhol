"""Аудит принятых синтетических разборов (synth_train.csv / synth_final.csv) перед обучением.

Построчные фильтры gen_refs.py (схема, язык, утечка ответа, длина, почти одинаковые поля)
строка уже прошла. Здесь — дефекты, которые нашлись при ручном чтении выборки и которые
можно измерить кодом. Каждый детектор проверен на эталонах data/train.csv: детектор,
который часто срабатывает на эталонах, считается ложным и в чистку не входит (--strict
не включает его, а отчёт показывает долю на эталоне рядом).

Детекторы (имя -> что ловит):
  kk_foreign      kk-поле с русским словом/основой или связной латиницей (app.tutor._foreign_in_kk
                  по исходному тексту, без исправлений fix_foreign), ru-поле с казахским текстом
  lang_fail       app.tutor.language_ok не проходит (текущая версия проверки)
  register        не та форма обращения: ru — «Найдите/Вычислите» (на «вы»); kk — «-ыңыз/-іңіз»,
                  все шаги отглагольным именем («табу», «есептеу»), а не на «сен»
  fallback        поле совпадает с запасным шаблоном app.tutor (FALLBACK*, SUBJECT_HINTS)
                  или похоже на него (≥ 0.8)
  step_dup        два шага (или шаг и диагноз) похожи ≥ 0.7 (gen_refs режет от 0.85); только отчёт
  step_computes   шаг сам считает: «… число … = число» — готовое промежуточное значение
  diag_hedge      ученик ошибся, а диагноз перечисляет варианты ошибки («или», «либо», «немесе»,
                  «әлде») — не про конкретную ошибку; часть «а нужно…/ал … керек» и «1 или 2» не считаются
  markup          разметка LaTeX/Markdown в тексте: «$S = at^2$», команды «frac», битое «rac{» (ученик
                  видит обычный текст)
  check_multi     в проверочном вопросе больше одного «?»
  formula_only    ученик прав, а после «Верно:/Дұрыс:» только формула, без объяснения словами
  bare_step       шаг без слов — одна формула (нечего делать ученику)
  kk_particle     kk: вопросительная частица не того варианта («өзгереді бе?» вместо «ме»)
  kk_suffix       kk: падежное окончание против гармонии/ассимиляции («секундтен», «газның», «санны»)
  kk_bad_alt      kk: искажённое «әлде» в вопросе («бола ма, әлсіз?», «ме, әлді?») или пустое «Ал ше?»
  kk_repeat       kk: сочетание из 3 слов повторено 3 раза и больше в поле
  kk_fragment     kk: поле оборвано («тең:», «(n−)», непарные скобки)
                  (kk_* — data/synth/kk_checks.py, по ручному разбору kk-ответов scripts/kk_review.py)
  pipe_split      «|» внутри шага (модуль |x|): деление по голому «|» режет шаг на обрывки
                  («zⁿ», «=», «z»); только отчёт

Запуск:
  python data/synth/audit_synth.py                      # отчёт по synth_train.csv и train.csv
  python data/synth/audit_synth.py --synth data/synth/synth_final.csv --json report.json
  python data/synth/audit_synth.py --synth data/synth/synth_final.csv \\
         --write-clean data/synth/synth_clean.csv       # набор без строк с серьёзными дефектами

Файл --synth только читается; --write-clean не может совпадать с ним или с synth_final.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app import tutor as T  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kk_checks as KC  # noqa: E402

SYNTH = ROOT / "data" / "synth"
TRAIN = ROOT / "data" / "train.csv"
PROTECTED = {"synth_final.csv", "synth_train.csv", "synth_rejected.csv", "train.csv"}

# детекторы, по которым строка уходит из чистого набора (серьёзные и редкие на эталоне);
# остальные только в отчёте
SERIOUS = ("kk_foreign", "lang_fail", "register", "fallback", "step_computes", "diag_hedge", "markup",
           "kk_particle", "kk_suffix", "kk_bad_alt", "kk_repeat", "kk_fragment")
# step_dup — только отчёт: параллельные шаги («сложи диагонали слева направо» / «справа налево»)
# похожи по буквам, но не повторяют друг друга
ALL = SERIOUS + ("step_dup", "check_multi", "formula_only", "bare_step", "pipe_split")
# детектор ложный, если на эталоне срабатывает чаще этого
FALSE_RATE = 0.03

STEP_DUP = 0.7
FALLBACK_SIM = 0.8


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def steps_of(row: dict) -> list[str]:
    return [s.strip() for s in str(row.get("ref_hints", "")).split(" | ") if s.strip()]


def fields_of(row: dict) -> list[str]:
    return [row.get("ref_diagnosis", ""), *steps_of(row), row.get("ref_check", "")]


def _sim_norm(t: str) -> str:
    t = re.sub(r"\d+", "0", str(t).lower().replace("ё", "е"))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t)).strip()


def similar(a: str, b: str) -> float:
    na, nb = _sim_norm(a), _sim_norm(b)
    if not na or not nb:
        return 0.0
    return 1.0 if na == nb else SequenceMatcher(None, na, nb).ratio()


_WORD = re.compile(r"[^\W\d_]+")


def _words(t: str) -> list[str]:
    return _WORD.findall(str(t).lower())


# ---------------------------------------------------------------- детекторы
# каждый: (row, lang) -> пустая строка (нет дефекта) или короткое пояснение

def d_kk_foreign(row: dict, lang: str) -> str:
    """Чужой язык по исходному тексту: fix_foreign на выдаче чинит часть слов, но в обучающих
    данных они остались бы как есть («Сложный пайыз формуласын қолдан»)."""
    for t in fields_of(row):
        if lang == "kk":
            words = _words(t)
            ru = [w for w in words if T._ru_word_in_kk(w) or w in T._RU_IN_KK]
            if ru or T._latin_text(t) or T._english_text(t):
                return (ru or ["латиница"])[0]
        elif T._foreign_in_ru(t):
            return t[:40]
    return ""


def d_lang_fail(row: dict, lang: str) -> str:
    ans = T.TutorAnswer(row.get("ref_diagnosis", ""), steps_of(row), row.get("ref_check", ""))
    return "" if T.language_ok(ans, lang) else "language_ok"


# ru: повелительное на «вы» (Найдите, Вычислите, Определите, Подставьте); «Обратите» и т. п.
# повелительное стоит в начале поля или предложения: «Найдите точки…», «… . Подставьте …»;
# «Кбайте» в середине фразы — не обращение
_RU_VY = re.compile(r"(?:^|[.:;!?]\s+)([А-ЯЁа-яё][а-яё]{2,}(?:ите|ьте|йте))(?![\w-])")
# слова на -ите/-йте, которые не повелительное на «вы»
_RU_VY_OK = {"событие", "развитие", "открытие", "покрытие", "сочетание", "давайте"}
# kk: вежливая форма (-ыңыз/-іңіз/-ңыз/-ңіз/-сыз/-сіз как окончание сказуемого)
_KK_SIZ = re.compile(r"(?<![\w-])([а-яёәғқңөұүһі]{3,}(?:ыңыз|іңіз|ңыз|ңіз|дыңыз|діңіз|тыңыз|тіңіз))(?![\w-])", re.I)
# kk-шаг: отглагольное имя в конце (табу, есептеу)
_KK_INF = re.compile(r"(?:[ауеыіюя]у|[бвгдзклмнпрстфхцчшщжңқғ]у)$")
_KK_INF_OK = {"бойынша", "жоқ", "бар"}


def d_register(row: dict, lang: str) -> str:
    texts = fields_of(row)
    if lang == "ru":
        for t in texts:
            for m in _RU_VY.finditer(t):
                if m.group(1).lower() not in _RU_VY_OK:
                    return m.group(1)
        return ""
    for t in texts:
        m = _KK_SIZ.search(t)
        if m:
            return m.group(1)
    # все шаги — отглагольным именем («Молярлық массасын есептеу | Шығымды табу»): это пункты
    # плана, а не обращение к ученику на «сен». Шаги в 3-м лице («жазады») есть и в эталонах.
    steps = steps_of(row)
    last = [(_words(s) or [""])[-1] for s in steps]
    inf = [w for w in last if len(w) >= 4 and _KK_INF.search(w) and w not in _KK_INF_OK]
    if steps and len(inf) == len(steps):
        return inf[0]
    return ""


def _fallback_texts() -> list[str]:
    out = []
    for d in (T.FALLBACK, T.FALLBACK_CORRECT):
        for fb in d.values():
            out += [fb["diagnosis"], fb["check"], *fb["hints"]]
    for v in T.SUBJECT_HINTS.values():
        for pair in v.values():
            out += list(pair)
    return out


_FALLBACK_NORM = [_sim_norm(f) for f in _fallback_texts()]


def _close_to_fallback(t: str) -> bool:
    n = _sim_norm(t)
    if not n:
        return False
    for f in _FALLBACK_NORM:
        m = SequenceMatcher(None, n, f)
        if m.real_quick_ratio() >= FALLBACK_SIM and m.quick_ratio() >= FALLBACK_SIM and m.ratio() >= FALLBACK_SIM:
            return True
    return False


def d_fallback(row: dict, lang: str) -> str:
    for t in fields_of(row):
        n = T._norm(t)
        if n in T._FALLBACK_HINTS_NORM or n in T._FALLBACK_CHECK_NORM or n in T._FALLBACK_DIAG_NORM:
            return t[:40]
        if _close_to_fallback(t):
            return t[:40]
    return ""


def d_step_dup(row: dict, lang: str) -> str:
    steps = steps_of(row)
    items = [row.get("ref_diagnosis", "")] + steps
    for i in range(len(items)):
        for j in range(max(i + 1, 1), len(items)):
            if similar(items[i], items[j]) >= STEP_DUP:
                return f"{items[i][:30]} ~ {items[j][:30]}"
    return ""


_NUM = r"[−-]?\d+(?:[.,]\d+)?"
# «2·12 + 6·1 = 30», «440/2 = 220», «0,8·9,8 = 7,84»: слева выражение с числами и знаком действия,
# справа число; простые подстановки «r = 0,05 м», «80 см = 0,8 м», «x = 2» не считаются
_COMPUTE = re.compile(rf"{_NUM}\s*[·*×x/:+−\-^]\s*{_NUM}[^=≈]*?[=≈]\s*{_NUM}(?!\s*[·*×/^(])")


def d_step_computes(row: dict, lang: str) -> str:
    for s in steps_of(row):
        m = _COMPUTE.search(s)
        if m:
            return m.group(0)[:40]
    return ""


_HEDGE = {"ru": re.compile(r"\b(или|либо|возможно|вероятно|скорее всего)\b", re.I),
          "kk": re.compile(r"(?<![\w-])(немесе|әлде|бәлкім|шамасы)(?![\w-])", re.I)}


# часть диагноза после «, а нужно…» / «, ал … керек» — как надо, там «или» законно
_CORRECTION = {"ru": re.compile(r",\s*(а|но)\s|\bа нужно\b|\bа не\b"),
               "kk": re.compile(r",\s*ал\s|\bкерек\b")}
# «1 или 2 ступеньки», «11 немесе 12» — условие задачи, а не варианты ошибки
_NUM_ALT = re.compile(r"\d\s*(или|немесе)\s*\d")


def d_diag_hedge(row: dict, lang: str) -> str:
    if str(row.get("is_correct", "")).lower() == "true":
        return ""
    d = _NUM_ALT.sub(" ", row.get("ref_diagnosis", ""))
    d = _CORRECTION[lang].split(d, maxsplit=1)[0]
    m = _HEDGE[lang].search(d)
    return m.group(1) if m else ""


_MARKUP = re.compile(r"\$[^$]+\$|\[a-zA-Z]{2,}|(?<![a-zA-Z])rac\{|\*\*|`")


def d_markup(row: dict, lang: str) -> str:
    for t in fields_of(row):
        m = _MARKUP.search(t)
        if m:
            return m.group(0)[:30]
    return ""


def d_check_multi(row: dict, lang: str) -> str:
    return "2+ вопроса" if str(row.get("ref_check", "")).count("?") > 1 else ""


def d_formula_only(row: dict, lang: str) -> str:
    if str(row.get("is_correct", "")).lower() != "true":
        return ""
    d = re.sub(r"^\s*(верно|дұрыс)\s*[:!.,—-]?\s*", "", row.get("ref_diagnosis", ""), flags=re.I)
    long_words = [w for w in _words(d) if len(w) >= 3 and re.search("[а-яёәғқңөұүһі]", w)]
    return d[:40] if len(long_words) < 3 else ""


def d_bare_step(row: dict, lang: str) -> str:
    for s in steps_of(row):
        if len([w for w in _words(s) if len(w) >= 3 and re.search("[а-яёәғқңөұүһі]", w)]) < 2:
            return s[:40]
    return ""


def _kk(check):
    def detector(row: dict, lang: str) -> str:
        if lang != "kk":
            return ""
        for t in fields_of(row):
            why = check(t)
            if why:
                return why
        return ""
    return detector


d_kk_particle = _kk(KC.check_particle)
d_kk_suffix = _kk(KC.check_suffix)
d_kk_bad_alt = _kk(KC.check_bad_alt)
d_kk_repeat = _kk(KC.check_repeat)
d_kk_fragment = _kk(KC.check_fragment)


def d_pipe_split(row: dict, lang: str) -> str:
    """Шаги по « | » и по голому «|» расходятся: в шаге есть модуль или иной «|»."""
    raw = str(row.get("ref_hints", ""))
    bare = [s for s in raw.split("|") if s.strip()]
    return raw[:40] if len(bare) != len(steps_of(row)) else ""


DETECTORS = {name: globals()[f"d_{name}"] for name in ALL}


_CACHE: dict[tuple, dict[str, str]] = {}


def audit_row(row: dict) -> dict[str, str]:
    key = tuple(row.get(c, "") for c in ("language", "is_correct", "ref_diagnosis", "ref_hints", "ref_check"))
    if key not in _CACHE:
        _CACHE[key] = _audit(row)
    return _CACHE[key]


def _audit(row: dict) -> dict[str, str]:
    lang = "kk" if row.get("language") == "kk" else "ru"
    hits = {}
    for name, fn in DETECTORS.items():
        why = fn(row, lang)
        if why:
            hits[name] = why
    return hits


# ---------------------------------------------------------------- отчёт

def summarize(rows: list[dict], serious: tuple[str, ...] = SERIOUS) -> dict:
    by_lang = {}
    for lang in ("ru", "kk"):
        part = [r for r in rows if r.get("language") == lang]
        hits = [audit_row(r) for r in part]
        c = Counter(k for h in hits for k in h)
        by_lang[lang] = {
            "rows": len(part),
            "any": sum(bool(h) for h in hits),
            "serious": sum(any(k in serious for k in h) for h in hits),
            "by_type": {k: c.get(k, 0) for k in ALL},
        }
    total = {"rows": len(rows), "any": by_lang["ru"]["any"] + by_lang["kk"]["any"],
             "serious": by_lang["ru"]["serious"] + by_lang["kk"]["serious"]}
    return {"total": total, **by_lang}


def calibrated_serious(train_report: dict) -> tuple[str, ...]:
    """Серьёзные детекторы, которые на эталоне срабатывают не чаще FALSE_RATE в каждом языке."""
    keep = []
    for name in SERIOUS:
        rates = [train_report[l]["by_type"][name] / max(train_report[l]["rows"], 1) for l in ("ru", "kk")]
        if max(rates) <= FALSE_RATE:
            keep.append(name)
    return tuple(keep)


def examples(rows: list[dict], per_type: int = 1) -> dict:
    out = {}
    for r in rows:
        for k, why in audit_row(r).items():
            if len(out.setdefault(k, [])) < per_type:
                out[k].append({"id": r.get("id"), "lang": r.get("language"), "hit": why})
    return out


def _pct(a: int, b: int) -> str:
    return f"{a} ({100 * a / b:.1f} %)" if b else "0"


def print_report(synth: dict, train: dict, serious: tuple[str, ...], ex: dict) -> None:
    print(f"{'детектор':<15}{'synth ru':>16}{'synth kk':>16}{'эталон ru':>16}{'эталон kk':>16}  в чистке")
    for name in ALL:
        cells = [_pct(d["by_type"][name], d["rows"]) for d in (synth["ru"], synth["kk"], train["ru"], train["kk"])]
        mark = "да" if name in serious else ("ложный" if name in SERIOUS else "нет")
        print(f"{name:<15}" + "".join(f"{c:>16}" for c in cells) + f"  {mark}")
    for lang in ("ru", "kk"):
        s = synth[lang]
        print(f"synth {lang}: строк {s['rows']}, с любым дефектом {_pct(s['any'], s['rows'])}, "
              f"уйдёт при чистке {_pct(s['serious'], s['rows'])}")
    t = synth["total"]
    print(f"synth всего: строк {t['rows']}, уйдёт при чистке {_pct(t['serious'], t['rows'])}")
    for name, items in ex.items():
        for e in items:
            print(f"  пример {name}: id={e['id']} {e['lang']}: {e['hit']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--synth", type=Path, default=SYNTH / "synth_train.csv", help="проверяемый набор (только чтение)")
    ap.add_argument("--train", type=Path, default=TRAIN, help="эталон для калибровки детекторов")
    ap.add_argument("--write-clean", type=Path, help="записать набор без строк с серьёзными дефектами")
    ap.add_argument("--json", type=Path, help="записать отчёт JSON")
    args = ap.parse_args(argv)

    rows = read_csv(args.synth)
    train_rows = read_csv(args.train)
    train_rep = summarize(train_rows)
    serious = calibrated_serious(train_rep)
    synth_rep = summarize(rows, serious)
    train_rep = summarize(train_rows, serious)
    ex = examples(rows)
    print_report(synth_rep, train_rep, serious, ex)

    if args.json:
        args.json.write_text(json.dumps({"synth": synth_rep, "train": train_rep, "serious": list(serious),
                                         "examples": ex}, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.write_clean:
        out = args.write_clean.resolve()
        if out == args.synth.resolve() or out.name in PROTECTED:
            ap.error(f"--write-clean не может перезаписывать {out.name}")
        clean = [r for r in rows if not any(k in serious for k in audit_row(r))]
        with open(out, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
            w.writeheader()
            w.writerows(clean)
        print(f"чистый набор: {len(clean)} из {len(rows)} строк -> {out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
