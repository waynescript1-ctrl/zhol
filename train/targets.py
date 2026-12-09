"""Цель обучения в формате вывода модели: json (как раньше) или compact.

compact — эталон ref_* (data/train.csv, синтетика в том же формате) в строках
    диагноз
    - шаг          (2–4 строки)
    ? вопрос
а в сообщение пользователя добавлен вердикт кода («Проверка: ответ ученика верный/неверный.»),
тот же, что сервис передаёт модели в режиме compact (app/tutor.py, user_message).

    python train/targets.py stats [--csv data/train.csv] [--tokenizer Qwen/Qwen3.5-0.8B]

stats печатает p99 длины строк по языкам (для пределов грамматики) и, если токенизатор есть
в локальном кэше HF, долю генерируемых токенов, которую экономит compact.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.tutor import (OUTPUT_MODES, SYSTEM_PROMPT, SYSTEM_PROMPT_COMPACT, ref_answer,  # noqa: E402
                       reference_compact, reference_json, user_message)


def check_format(fmt: str) -> str:
    if fmt not in OUTPUT_MODES:
        raise ValueError(f"формат {fmt!r}: нужен один из {OUTPUT_MODES}")
    return fmt


def target_text(row: dict, fmt: str = "json") -> str:
    """Ответ модели для обучения. json — reference_json без изменений (как в прежних сборках)."""
    return reference_compact(row) if check_format(fmt) == "compact" else reference_json(row)


def prompt_messages(row: dict, fmt: str = "json") -> list[dict]:
    """Системный промпт и сообщение пользователя — те же, что сервис строит в этом режиме."""
    compact = check_format(fmt) == "compact"
    return [{"role": "system", "content": SYSTEM_PROMPT_COMPACT if compact else SYSTEM_PROMPT},
            {"role": "user", "content": user_message(row, fmt)}]


def answer_json(row: dict) -> str:
    """JSON ответа сервиса с теми же полями, что compact-цель (для честного сравнения токенов)."""
    return json.dumps(ref_answer(row).to_dict(), ensure_ascii=False)


def read_rows(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("ref_diagnosis")]


def p99(values: list[int]) -> int:
    v = sorted(values)
    return v[min(len(v) - 1, math.ceil(0.99 * len(v)) - 1)] if v else 0


def line_stats(rows: list[dict]) -> dict:
    """p99 и максимум длины (символы) диагноза, шага и вопроса по языкам."""
    out = {}
    for lang in ("ru", "kk"):
        ans = [ref_answer(r) for r in rows if r.get("language") == lang]
        fields = {"diagnosis": [len(a.diagnosis) for a in ans],
                  "step": [len(h) for a in ans for h in a.hint_steps],
                  "check": [len(a.check_question) for a in ans]}
        out[lang] = {k: {"p99": p99(v), "max": max(v, default=0)} for k, v in fields.items()}
    return out


def token_stats(rows: list[dict], tok) -> dict:
    """Средние генерируемые токены: JSON против compact (те же поля), по языкам."""
    out = {}
    for lang in ("ru", "kk"):
        sub = [r for r in rows if r.get("language") == lang]
        if not sub:
            continue
        j = [len(tok(answer_json(r), add_special_tokens=False)["input_ids"]) for r in sub]
        c = [len(tok(reference_compact(r), add_special_tokens=False)["input_ids"]) for r in sub]
        out[lang] = {"rows": len(sub), "json_avg": sum(j) / len(j), "compact_avg": sum(c) / len(c),
                     "saved_share": 1 - sum(c) / sum(j)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["stats"])
    ap.add_argument("--csv", default=str(ROOT / "data" / "train.csv"))
    ap.add_argument("--tokenizer", default="Qwen/Qwen3.5-0.8B")
    a = ap.parse_args(argv)
    rows = read_rows(Path(a.csv))
    print(json.dumps({"line_chars": line_stats(rows)}, ensure_ascii=False, indent=1))
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(a.tokenizer, local_files_only=True)
    except Exception as exc:  # noqa: BLE001 — токенизатора может не быть офлайн
        print(f"токенизатор недоступен офлайн: {exc}")
        return 0
    print(json.dumps({"tokens": token_stats(rows, tok)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
