"""Объединяет data/train.csv и отфильтрованную синтетику в один CSV формата train.csv.

    python data/synth/merge_train.py                          # вся синтетика
    python data/synth/merge_train.py --synth-share 0.3        # синтетики 30 % итога
    python data/synth/merge_train.py --kk-imperative          # kk-шаги: 3-е лицо -> «сен»

--synth-share — доля синтетических строк в итоговом файле (0 < доля < 1). Если синтетики
не хватает, берётся вся, и об этом пишется. Синтетика отбирается поровну по языкам и
по кругу по темам (баланс сохраняется). Строки с id, уже занятым в train.csv, пропускаются.
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_refs as g  # noqa: E402
import kk_imperative as kki  # noqa: E402


def pick_balanced(rows: list[dict], n: int) -> list[dict]:
    """n строк: по кругу по (язык, тема), чтобы языки и темы шли поровну."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["language"], r["topic"])].append(r)
    by_lang: dict[str, list[list[dict]]] = defaultdict(list)
    for (lang, _), grp in sorted(groups.items()):
        by_lang[lang].append(grp)
    # группы чередуются по языкам: ru-тема1, kk-тема1, ru-тема2, kk-тема2, ...
    order: list[list[dict]] = []
    for j in range(max((len(v) for v in by_lang.values()), default=0)):
        for lang in sorted(by_lang):
            if j < len(by_lang[lang]):
                order.append(by_lang[lang][j])
    out: list[dict] = []
    i = 0
    while len(out) < n and any(i < len(grp) for grp in order):
        for grp in order:
            if i < len(grp) and len(out) < n:
                out.append(grp[i])
        i += 1
    return out


def merge(train: list[dict], synth: list[dict], share: float | None) -> tuple[list[dict], dict]:
    ids = {r["id"] for r in train}
    fresh = [r for r in synth if r["id"] not in ids]
    clash = len(synth) - len(fresh)
    if share is None:
        chosen = fresh
    else:
        if not 0 < share < 1:
            raise ValueError("--synth-share должен быть между 0 и 1")
        want = round(share * len(train) / (1 - share))
        chosen = pick_balanced(fresh, want) if want < len(fresh) else fresh
    info = {"train": len(train), "synth_available": len(fresh), "synth_used": len(chosen),
            "id_clash_skipped": clash,
            "synth_share": round(len(chosen) / max(1, len(train) + len(chosen)), 3)}
    if share is not None and len(chosen) < round(share * len(train) / (1 - share)):
        info["note"] = "синтетики меньше, чем нужно для заданной доли — взята вся"
    return train + chosen, info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--train", type=Path, default=g.TRAIN)
    ap.add_argument("--synth", type=Path, default=g.SYNTH / "synth_final.csv")
    ap.add_argument("--out", type=Path, default=g.SYNTH / "train_plus_synth.csv")
    ap.add_argument("--synth-share", type=float, default=None,
                    help="доля синтетики в итоге (0..1); по умолчанию вся синтетика")
    ap.add_argument("--shuffle", action="store_true", help="перемешать строки")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--kk-imperative", action="store_true",
                    help="kk-шаги ref_hints (train и синтетика): последний глагол 3-го лица -> "
                         "повелительное на «сен» (data/synth/kk_imperative.py); по умолчанию выкл")
    args = ap.parse_args(argv)

    train, synth = g.read_csv(args.train), g.read_csv(args.synth)
    for name, rows in (("train", train), ("synth", synth)):
        if rows and list(rows[0]) != g.COLUMNS:
            print(f"{name}: колонки не как в train.csv: {list(rows[0])}")
            return 1
    rows, info = merge(train, synth, args.synth_share)
    if args.shuffle:
        random.Random(args.seed).shuffle(rows)
    if args.kk_imperative:
        rows, changed = kki.apply_rows(rows)
        print(f"kk-imperative: изменено kk-шагов {changed}")
    g.write_csv(args.out, rows, g.COLUMNS)
    print(info)
    print(f"выход: {args.out} ({len(rows)} строк)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
