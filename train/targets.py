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
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.tutor import (OUTPUT_MODES, SYSTEM_PROMPT, SYSTEM_PROMPT_COMPACT, build_messages,  # noqa: E402
                       ref_answer, reference_compact, reference_json, user_message)


def check_format(fmt: str) -> str:
    if fmt not in OUTPUT_MODES:
        raise ValueError(f"формат {fmt!r}: нужен один из {OUTPUT_MODES}")
    return fmt


def target_text(row: dict, fmt: str = "json") -> str:
    """Ответ модели для обучения. json — reference_json без изменений (как в прежних сборках)."""
    return reference_compact(row) if check_format(fmt) == "compact" else reference_json(row)


def prompt_messages(row: dict, fmt: str = "json", ref: dict | None = None) -> list[dict]:
    """Системный промпт и сообщение пользователя — те же, что сервис строит в этом режиме.
    ref — эталон той же группы: сообщение собирается как в образе с FEWSHOT_PLACE=inline
    (app/tutor.py build_messages), то есть эталон дописан к сообщению задачи."""
    compact = check_format(fmt) == "compact"
    if ref is not None:
        return build_messages(row, [{**ref, "_group": "1"}], fmt, place="inline")
    return [{"role": "system", "content": SYSTEM_PROMPT_COMPACT if compact else SYSTEM_PROMPT},
            {"role": "user", "content": user_message(row, fmt)}]


# Доля строк data/train.csv, у которых при обучении в сообщении задачи стоит эталон другой записи
# той же группы (тема, язык, вердикт, тип ошибки), как в образе (FEWSHOT_MODE=lookup, FEWSHOT_K=1,
# FEWSHOT_PLACE=inline). Остальные строки, строки без второй записи в группе и синтетика — без эталона.
REF_SHARE = 0.7


def _row_key(r: dict) -> tuple:
    return str(r.get("id", "")), str(r.get("task", ""))


def reference_plan(rows: list[dict], ref_rows: list[dict], share: float = REF_SHARE,
                   seed: int = 42) -> list[dict | None]:
    """Для каждой строки rows — эталонная запись для сообщения задачи либо None.

    Кандидаты — строки, которые есть в ref_rows (тот же id и то же условие; синтетика туда не входит)
    и у которых в группе есть другая запись. Из них доля share (выбор по seed, отдельный генератор:
    порядок обучения от этого не меняется) получает ближайшую по условию другую запись своей группы
    (app/lookup.py RefIndex.same_group_rows)."""
    if not 0 <= share <= 1:
        raise ValueError(f"доля эталонов {share}: нужна от 0 до 1")
    if share == 0:
        return [None] * len(rows)
    from app.lookup import RefIndex

    index = RefIndex(ref_rows)
    known = {_row_key(r) for r in index.rows}
    found: dict[int, dict] = {}
    for i, r in enumerate(rows):
        if _row_key(r) not in known:
            continue
        got = index.same_group_rows(r, 1)
        if got:
            found[i] = got[0]
    eligible = sorted(found)
    chosen = set(random.Random(seed).sample(eligible, round(share * len(eligible))))
    return [found[i] if i in chosen else None for i in range(len(rows))]


def lookup_refs(rows: list[dict], ref_rows: list[dict]) -> list[dict | None]:
    """Эталон для строк, которых нет в ref_rows (проверочный набор), — тем же путём, что в образе:
    группа по условию (app/lookup.py LookupRetriever, k=1, без запасного примера)."""
    from app.lookup import LookupRetriever, RefIndex

    retr = LookupRetriever(None, RefIndex(ref_rows))
    out = []
    for r in rows:
        got = retr.top(r, 1)
        out.append(got[0] if got and got[0].get("_group") else None)
    return out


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
