"""Близость ответов репетитора к эталонам (ref_diagnosis, ref_hints, ref_check).

Метрика — chrF: символьные n-граммы порядков 1–4 (пробелы удаляются, как в sacrebleu),
для каждого порядка точность и полнота, F-beta с beta=2 (полнота важнее), среднее по порядкам.
Итог записи: 0.45·diagnosis + 0.40·hints + 0.15·check, шкала 0–100.
Шаги подсказки сравниваются как один текст (эталон ref_hints делится по «|»).
Если эталонного поля нет, его вес делится между остальными. Неразобранный ответ = 0.

  python -m bench.score_ref --csv data/check.csv bench_results.json
  python -m bench.score_ref --csv data/synth/holdout_topics.csv bench_results.json --json out.json

Сопоставление записей — по id. Без внешних библиотек.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

WEIGHTS = {"diagnosis": 0.45, "hints": 0.40, "check": 0.15}
MAX_N = 4
BETA = 2.0


def _ngrams(text: str, n: int) -> Counter:
    return Counter(text[i:i + n] for i in range(len(text) - n + 1))


def chrf(hyp: str, ref: str, max_n: int = MAX_N, beta: float = BETA) -> float:
    """chrF на шкале 0–100 для одной пары строк."""
    hyp = "".join(str(hyp).split())
    ref = "".join(str(ref).split())
    if not hyp or not ref:
        return 100.0 if hyp == ref else 0.0
    b2 = beta * beta
    scores = []
    for n in range(1, max_n + 1):
        h, r = _ngrams(hyp, n), _ngrams(ref, n)
        if not h or not r:
            continue
        match = sum((h & r).values())
        p, rc = match / sum(h.values()), match / sum(r.values())
        scores.append(0.0 if p + rc == 0 else (1 + b2) * p * rc / (b2 * p + rc))
    return 100.0 * sum(scores) / len(scores) if scores else 0.0


def ref_fields(row: dict) -> dict:
    hints = [h.strip() for h in (row.get("ref_hints") or "").split("|") if h.strip()]
    return {"diagnosis": (row.get("ref_diagnosis") or "").strip(),
            "hints": " ".join(hints),
            "check": (row.get("ref_check") or "").strip()}


def hyp_fields(answer: dict | None) -> dict:
    answer = answer or {}
    steps = answer.get("hint_steps") or []
    if isinstance(steps, str):
        steps = [steps]
    return {"diagnosis": str(answer.get("diagnosis") or ""),
            "hints": " ".join(str(s) for s in steps),
            "check": str(answer.get("check_question") or "")}


def score_record(row: dict, answer: dict | None) -> dict:
    ref, hyp = ref_fields(row), hyp_fields(answer)
    out, total, wsum = {}, 0.0, 0.0
    for field, w in WEIGHTS.items():
        if not ref[field]:
            out[field] = None
            continue
        out[field] = chrf(hyp[field], ref[field]) if answer else 0.0
        total += w * out[field]
        wsum += w
    out["score"] = total / wsum if wsum else None
    return out


def load_csv(path: str | Path) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def load_results(path: str | Path) -> dict[str, dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(a["id"]): a for a in data.get("answers", [])}


def score_all(rows: dict[str, dict], results: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Оценки по записям CSV с эталоном; второй элемент — id без ответа в results."""
    scored, missing = [], []
    for rid, row in rows.items():
        if not row.get("ref_diagnosis"):
            continue
        if rid not in results:
            missing.append(rid)
            continue
        rec = score_record(row, results[rid].get("answer"))
        if rec["score"] is not None:
            scored.append({"id": rid, "row": row, "answer": results[rid].get("answer"), **rec})
    return scored, missing


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def summarize(scored: list[dict]) -> dict:
    def block(items: list[dict]) -> dict:
        return {"n": len(items),
                "score": _mean([s["score"] for s in items]),
                **{f: _mean([s[f] for s in items if s[f] is not None]) for f in WEIGHTS}}

    out = {"all": block(scored)}
    for key in ("language", "subject", "is_correct"):
        groups = defaultdict(list)
        for s in scored:
            groups[s["row"].get(key, "")].append(s)
        out[key] = {k: block(v) for k, v in sorted(groups.items())}
    return out


def format_summary(summary: dict, missing: int) -> str:
    lines = ["| группа | n | итог | diagnosis | hints | check |",
             "|---|---:|---:|---:|---:|---:|"]

    def line(name: str, b: dict) -> None:
        lines.append(f"| {name} | {b['n']} | {b['score']:.1f} | {b['diagnosis']:.1f} | "
                     f"{b['hints']:.1f} | {b['check']:.1f} |")

    line("**все**", summary["all"])
    for key in ("language", "subject", "is_correct"):
        for k, b in summary[key].items():
            line(f"{key}={k}", b)
    if missing:
        lines.append(f"\nБез ответа в bench_results.json: {missing} записей (в оценку не вошли).")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/check.csv", help="CSV с эталонами")
    ap.add_argument("results", nargs="?", default="bench_results.json")
    ap.add_argument("--json", help="сохранить оценки по записям в JSON")
    args = ap.parse_args()

    scored, missing = score_all(load_csv(args.csv), load_results(args.results))
    summary = summarize(scored)
    print(f"chrF к эталонам ({args.csv}, {args.results})\n")
    print(format_summary(summary, len(missing)))
    if args.json:
        Path(args.json).write_text(json.dumps({
            "summary": summary,
            "records": [{k: s[k] for k in ("id", "score", *WEIGHTS)} for s in scored],
            "missing": missing}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
