"""Выборка задач, которых не видела ни одна версия модели: courses/electricity, numsys, stoich.

data/check.csv почти совпадает с train.csv, отложенные темы (data/synth/holdout_topics.csv)
первая версия тоже видела, поэтому версии сравниваются на задачах курсов: их нет ни в
data/train.csv, ни в синтетике учителя (data/synth/*).

Правила выборки (детерминированы по --seed):
  - из каждого пакета по --per-pack задач (по умолчанию 30), ровно половина ru и половина kk;
  - внутри пакета и языка задачи распределены по темам равномерно (разница не больше 1);
  - верных ответов ученика около --correct-share (по умолчанию 25%) от всей выборки,
    квоты разложены по ячейкам «пакет × язык» с разницей не больше 1;
  - id и тексты условий не пересекаются с data/train.csv и data/synth/* (иначе — ошибка).

Результат — CSV в формате train.csv (ref_* пустые), его читают bench.run_bench (--csv)
и bench.judge_local (--csv): оценщику эталон не нужен.

  python scripts/make_eval_set.py                 # -> data/eval/unseen_courses.csv
  python scripts/make_eval_set.py --check         # только проверить готовый файл
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ("electricity", "numsys", "stoich")
OUT = ROOT / "data" / "eval" / "unseen_courses.csv"
FIELDS = ["id", "subject", "level", "topic", "language", "task", "correct_answer", "student_answer",
          "is_correct", "error_type", "ref_diagnosis", "ref_hints", "ref_check"]
LANGS = ("ru", "kk")


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def is_true(v) -> bool:
    return str(v).strip().lower() in ("true", "1", "yes")


def seen_sources(root: Path = ROOT) -> list[Path]:
    """Всё, на чём могла учиться любая версия: train.csv и синтетика учителя (CSV и JSONL)."""
    synth = root / "data" / "synth"
    paths = [root / "data" / "train.csv"]
    if synth.exists():
        paths += sorted(p for p in synth.rglob("*") if p.suffix.lower() in (".csv", ".jsonl"))
    return [p for p in paths if p.exists()]


def _records(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        return read_csv(path)
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def norm_task(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def seen_ids_and_tasks(paths: list[Path]) -> tuple[set[str], set[str]]:
    ids, tasks = set(), set()
    for p in paths:
        for r in _records(p):
            if r.get("id") not in (None, ""):
                ids.add(str(r["id"]).strip())
            if r.get("task"):
                tasks.add(norm_task(r["task"]))
    return ids, tasks


def split_quota(total: int, cells: int) -> list[int]:
    """total по cells ячейкам с разницей не больше 1 (лишние — первым ячейкам)."""
    base, extra = divmod(total, cells)
    return [base + (i < extra) for i in range(cells)]


def pick_cell(rows: list[dict], n: int, n_correct: int, rng: random.Random) -> list[dict]:
    """n задач одного пакета и языка: темы поровну, n_correct верных ответов ученика."""
    by_topic: dict[str, dict[bool, list[dict]]] = defaultdict(lambda: {True: [], False: []})
    for r in rows:
        by_topic[r["topic"]][is_true(r["is_correct"])].append(r)
    topics = sorted(by_topic)
    rng.shuffle(topics)
    for t in topics:
        for pool in by_topic[t].values():
            pool.sort(key=lambda r: int(r["id"]))
            rng.shuffle(pool)
    # слоты по темам: разница не больше 1, лишние — первым темам в перемешанном порядке
    slots = dict(zip(topics, split_quota(n, len(topics))))
    if any(slots[t] > len(by_topic[t][True]) + len(by_topic[t][False]) for t in topics):
        raise SystemExit("в теме меньше задач, чем слотов")
    # верные ответы — по кругу по темам, где они есть и есть свободный слот
    correct = Counter()
    left = n_correct
    while left:
        moved = False
        for t in topics:
            if left and correct[t] < slots[t] and correct[t] < len(by_topic[t][True]):
                correct[t] += 1
                left -= 1
                moved = True
        if not moved:
            raise SystemExit(f"не хватает верных ответов ученика: нужно ещё {left}")
    picked = []
    for t in topics:
        k_true = correct[t]
        k_false = slots[t] - k_true
        if k_false > len(by_topic[t][False]):
            raise SystemExit(f"в теме «{t}» мало неверных ответов ученика")
        picked += by_topic[t][True][:k_true] + by_topic[t][False][:k_false]
    return picked


def build(seed: int = 20261209, per_pack: int = 30, correct_share: float = 0.25,
          root: Path = ROOT, packs: tuple[str, ...] = PACKS) -> list[dict]:
    if per_pack % 2:
        raise SystemExit("--per-pack должно быть чётным: поровну ru и kk")
    rng = random.Random(seed)
    cells = [(p, lang) for p in packs for lang in LANGS]
    quotas = split_quota(round(correct_share * per_pack * len(packs)), len(cells))
    # какие ячейки получают лишний верный ответ — тоже по seed, а не всегда первые
    rng.shuffle(quotas)
    out = []
    for (pack, lang), k in zip(cells, quotas):
        rows = [r for r in read_csv(root / "courses" / pack / "tasks.csv") if r["language"] == lang]
        for r in pick_cell(rows, per_pack // 2, k, rng):
            out.append({f: ("" if f.startswith("ref_") else r.get(f, "")) for f in FIELDS})
    return out


def validate(rows: list[dict], root: Path = ROOT, per_pack: int = 30,
             packs: tuple[str, ...] = PACKS) -> dict:
    """Проверки выборки; при нарушении — SystemExit с причиной. Возвращает сводку."""
    errors = []
    ids = [str(r["id"]) for r in rows]
    if len(set(ids)) != len(ids):
        errors.append("повтор id в выборке")
    pack_ids = {p: {str(r["id"]) for r in read_csv(root / "courses" / p / "tasks.csv")} for p in packs}
    pack_of = {i: p for p, s in pack_ids.items() for i in s}
    per = Counter((pack_of.get(str(r["id"]), "?"), r["language"]) for r in rows)
    for p in packs:
        for lang in LANGS:
            if per[(p, lang)] != per_pack // 2:
                errors.append(f"{p}/{lang}: {per[(p, lang)]} задач вместо {per_pack // 2}")
    if per[("?", "ru")] or per[("?", "kk")]:
        errors.append("есть задачи не из пакетов курсов")
    for p in packs:
        for lang in LANGS:
            topics = Counter(r["topic"] for r in rows
                             if pack_of.get(str(r["id"])) == p and r["language"] == lang)
            if topics and max(topics.values()) - min(topics.values()) > 1:
                errors.append(f"{p}/{lang}: темы неравномерно {dict(topics)}")
    seen_paths = seen_sources(root)
    seen_ids, seen_tasks = seen_ids_and_tasks(seen_paths)
    overlap_ids = sorted(set(ids) & seen_ids)
    overlap_tasks = [r["id"] for r in rows if norm_task(r["task"]) in seen_tasks]
    if overlap_ids:
        errors.append(f"id есть в обучающих данных: {overlap_ids[:10]}")
    if overlap_tasks:
        errors.append(f"условия есть в обучающих данных: {overlap_tasks[:10]}")
    if any(r.get(f) for r in rows for f in ("ref_diagnosis", "ref_hints", "ref_check")):
        errors.append("ref_* должны быть пустыми")
    if errors:
        raise SystemExit("выборка не прошла проверку:\n  " + "\n  ".join(errors))
    n_correct = sum(is_true(r["is_correct"]) for r in rows)
    return {"records": len(rows), "per_pack_lang": {f"{p}/{l}": per[(p, l)] for p in packs for l in LANGS},
            "correct": n_correct, "correct_share": n_correct / len(rows) if rows else 0.0,
            "topics": len({(pack_of[str(r['id'])], r["topic"]) for r in rows}),
            "checked_against": [str(p.relative_to(root)).replace("\\", "/") for p in seen_paths]}


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seed", type=int, default=20261209)
    ap.add_argument("--per-pack", type=int, default=30)
    ap.add_argument("--correct-share", type=float, default=0.25)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--check", action="store_true", help="только проверить готовый --out")
    args = ap.parse_args(argv)

    if args.check:
        rows = read_csv(args.out)
    else:
        rows = build(args.seed, args.per_pack, args.correct_share)
    summary = validate(rows, per_pack=args.per_pack)
    if not args.check:
        write_csv(rows, args.out)
    print(f"{args.out}: {summary['records']} задач, тем {summary['topics']}, "
          f"верных ответов ученика {summary['correct']} ({summary['correct_share']:.0%})")
    print("  " + ", ".join(f"{k}: {v}" for k, v in summary["per_pack_lang"].items()))
    print("  пересечений с обучающими данными нет: " + ", ".join(summary["checked_against"]))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
