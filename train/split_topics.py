"""Разбиение train.csv по темам: проверка обобщения на темы, которых модель не видела.

Из каждого предмета детерминированно (seed) откладывается --per-subject тем целиком,
вместе с обеими языковыми версиями (ru и kk). Самые частые темы предмета
(выше медианы по числу записей) в отбор не попадают.

  python -m train.split_topics                       # 2 темы на предмет, seed 42
  python -m train.split_topics --per-subject 2 --seed 7

Результат (тот же формат колонок, что у train.csv):
  data/synth/train_minus_holdout.csv — для дообучения (--train)
  data/synth/holdout_topics.csv      — для проверки (bench --csv)
"""

from __future__ import annotations

import argparse
import csv
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def pick_topics(rows: list[dict], per_subject: int, seed: int) -> list[tuple[str, str]]:
    sizes = Counter((r["subject"], r["topic"]) for r in rows)
    by_subject: dict[str, list[str]] = defaultdict(list)
    for (subject, topic) in sizes:
        by_subject[subject].append(topic)
    rng = random.Random(seed)
    picked = []
    for subject in sorted(by_subject):
        topics = sorted(by_subject[subject])
        med = statistics.median(sizes[(subject, t)] for t in topics)
        pool = [t for t in topics if sizes[(subject, t)] <= med]
        if len(pool) < per_subject:
            pool = topics
        picked += [(subject, t) for t in sorted(rng.sample(pool, per_subject))]
    return picked


def write(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(ROOT / "data" / "train.csv"))
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "synth"))
    ap.add_argument("--per-subject", type=int, default=2)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    with open(args.csv, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    held = set(pick_topics(rows, args.per_subject, args.seed))
    holdout = [r for r in rows if (r["subject"], r["topic"]) in held]
    rest = [r for r in rows if (r["subject"], r["topic"]) not in held]

    # ни одна отложенная тема не должна остаться в обучающей части
    rest_topics = {(r["subject"], r["topic"]) for r in rest}
    assert not (held & rest_topics), "пересечение тем"

    out = Path(args.out_dir)
    write(out / "train_minus_holdout.csv", fields, rest)
    write(out / "holdout_topics.csv", fields, holdout)

    print(f"Отложено тем: {len(held)} (seed {args.seed}, по {args.per_subject} на предмет)")
    cnt = Counter((r["subject"], r["topic"], r["language"]) for r in holdout)
    for subject, topic in sorted(held):
        ru, kk = cnt[(subject, topic, "ru")], cnt[(subject, topic, "kk")]
        print(f"  {subject:12} {topic}: ru {ru}, kk {kk}")
    wrong = sum(r["is_correct"] == "false" for r in holdout)
    print(f"holdout_topics.csv:      {len(holdout)} записей (неверных ответов ученика: {wrong})")
    print(f"train_minus_holdout.csv: {len(rest)} записей, тем {len(rest_topics)}")


if __name__ == "__main__":
    main()
