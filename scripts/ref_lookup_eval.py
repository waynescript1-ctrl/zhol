"""Замер app/lookup.py на data/check.csv и 5-кратной перекрёстной проверкой по train.csv.

Режимы: full — весь ответ по эталону группы; check, hints, check+hints — частичные (эталон темы,
тип ошибки не нужен); shots — примеры группы для промпта (FEWSHOT_MODE=lookup).
Запуск: python scripts/ref_lookup_eval.py [--sim 0.8 --gap 0.04] [--errors 6]"""
import argparse
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import lookup  # noqa: E402
from app.tutor import student_is_right  # noqa: E402

MODES = {"full": lookup.FIELDS, "check": ("ref_check",), "hints": ("ref_hints",),
         "check+hints": ("ref_hints", "ref_check")}


def run(group_idx, topic_idx, rows, sim, gap):
    st = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    errs = []
    for r in rows:
        lang = lookup._lang(r["language"])
        right = student_is_right(r)
        gold_right = str(r["is_correct"]).lower() == "true"
        et = (r.get("error_type") or "").strip()
        st[lang]["_"]["n"] += 1
        st[lang]["_"]["right_mismatch"] += right != gold_right
        for mode, names in MODES.items():
            idx = group_idx if mode == "full" else topic_idx
            s = st[lang][mode]
            got = idx.lookup_fields(r, right, names, sim, gap)
            if got is None:
                continue
            s["hit"] += 1
            ok = all(got[f] == r[f] for f in names)
            s["ok"] += ok
            if not ok:
                errs.append((lang, mode, r, got))
        s = st[lang]["shots"]
        rows_ = group_idx.nearest_rows(r, right, 1)
        if rows_:
            s["hit"] += 1
            s["group_ok"] += (rows_[0]["topic"] == r["topic"]
                              and (rows_[0].get("error_type") or "").strip() == et)
            s["diag_same"] += rows_[0]["ref_diagnosis"] == r["ref_diagnosis"]
    return st, errs


def merge(total, st):
    for lang in st:
        for mode in st[lang]:
            for key, v in st[lang][mode].items():
                total[lang][mode][key] += v


def show(title, st):
    print(title)
    for lang in ("ru", "kk"):
        n = st[lang]["_"]["n"]
        print(f"  {lang}: записей {n}; вердикт не совпал с is_correct: {st[lang]['_']['right_mismatch']}")
        for mode in (*MODES, "shots"):
            s = st[lang][mode]
            h = s["hit"]
            if mode == "shots":
                print(f"    {mode:12s} покрытие {h}/{n} ({h/max(n,1):.1%}); группа верна {s['group_ok']}/{h}; "
                      f"диагноз примера = эталону {s['diag_same']}/{h}")
            else:
                print(f"    {mode:12s} покрытие {h}/{n} ({h/max(n,1):.1%}); точно {s['ok']}/{h} ({s['ok']/max(h,1):.1%})")


def show_errors(errs, limit):
    for lang, mode, r, got in errs[:limit]:
        print("  ОШИБКА", lang, mode, r["id"], r["topic"], "\n   got:", got,
              "\n   ref:", r["ref_diagnosis"], "|", r["ref_hints"], "|", r["ref_check"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", type=float, default=lookup.MIN_SIM)
    ap.add_argument("--gap", type=float, default=lookup.MIN_GAP)
    ap.add_argument("--errors", type=int, default=6)
    a = ap.parse_args()
    train = lookup.load_rows()
    check = lookup.load_rows(ROOT / "data" / "check.csv")
    g, t = lookup.RefIndex(train), lookup.RefIndex(train, "topic")
    print(f"групп {len(g.groups)}, с восстановленным шаблоном {sum(all(x.fields.values()) for x in g.groups.values())}; "
          f"тем (по языку и вердикту) {len(t.groups)}, поля шаблона восстановлены: "
          + ", ".join(f"{f} {sum(x.fields[f] is not None for x in t.groups.values())}" for f in lookup.FIELDS))
    st, errs = run(g, t, check, a.sim, a.gap)
    show("check.csv (индекс по всему train)", st)
    show_errors(errs, a.errors)
    random.Random(1).shuffle(train)
    tot = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    cverrs = []
    for k in range(5):
        te = train[k::5]
        tr = [r for i, r in enumerate(train) if i % 5 != k]
        s, e = run(lookup.RefIndex(tr), lookup.RefIndex(tr, "topic"), te, a.sim, a.gap)
        cverrs += e
        merge(tot, s)
    show("CV train (5 фолдов по записям)", tot)
    show_errors(cverrs, a.errors)


if __name__ == "__main__":
    main()
