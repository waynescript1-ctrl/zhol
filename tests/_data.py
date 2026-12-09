"""Строки из data/*.csv и мелкие помощники для тестов."""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_rows(name: str) -> list[dict]:
    with (ROOT / "data" / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


TRAIN = load_rows("train.csv")
CHECK = load_rows("check.csv")
ALL_ROWS = TRAIN + CHECK

# по одной строке на каждый уникальный correct_answer (первое вхождение)
UNIQUE_ANSWER_ROWS: dict[str, dict] = {}
for _row in ALL_ROWS:
    UNIQUE_ANSWER_ROWS.setdefault(_row["correct_answer"], _row)

KK_LETTERS = set("әіңғүұқөһӘІҢҒҮҰҚӨҺ")


def is_kazakh(text: str) -> bool:
    return any(ch in KK_LETTERS for ch in text)


def wrong_row(row: dict, language: str | None = None) -> dict:
    """Копия строки с заведомо неверным ответом ученика."""
    out = dict(row)
    out["student_answer"] = "неверно"
    if language:
        out["language"] = language
    return out
