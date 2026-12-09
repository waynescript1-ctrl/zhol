"""Разбор прогона bench: где модель ошибается.

Таблица по предмету × языку × верности ответа ученика: доля корректного JSON, утечек,
соблюдения языка, среднее время, средняя длина ответа (символы), среднее число шагов,
близость к эталону (chrF, bench/score_ref.py). Ниже — худшие записи по chrF
с ответом модели и эталоном.

  python -m bench.analyze --csv data/check.csv bench_results.json
  python -m bench.analyze --csv data/synth/holdout_topics.csv bench_results.json --out analysis.md
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from bench.run_bench import looks_kazakh
from bench.score_ref import (format_summary, load_csv, load_results, ref_fields,
                             score_record, summarize)


def answer_text(ans: dict | None) -> str:
    if not ans:
        return ""
    return " ".join([str(ans.get("diagnosis") or ""), *map(str, ans.get("hint_steps") or []),
                     str(ans.get("check_question") or "")])


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def collect(rows: dict[str, dict], results: dict[str, dict]) -> list[dict]:
    items = []
    for rid, res in results.items():
        row = rows.get(rid)
        if row is None:
            continue
        ans = res.get("answer")
        ok = bool(ans) and bool(ans.get("diagnosis")) and bool(ans.get("hint_steps"))
        text = answer_text(ans)
        sc = score_record(row, ans) if row.get("ref_diagnosis") else {"score": None}
        items.append({
            "id": rid, "row": row, "answer": ans, "json_ok": ok,
            "leak": bool(res.get("leak")),
            "lang_ok": ok and (looks_kazakh(text) == (row["language"] == "kk")),
            "latency": float(res.get("latency") or 0.0),
            "length": len(text) if ok else 0,
            "steps": len(ans.get("hint_steps") or []) if ok else 0,
            "score": sc["score"],
        })
    return items


def group_table(items: list[dict]) -> str:
    groups = defaultdict(list)
    for it in items:
        r = it["row"]
        groups[(r["subject"], r["language"], r["is_correct"])].append(it)
    groups[("**все**", "", "")] = items

    lines = ["| предмет | язык | ученик прав | n | JSON | утечки | язык ок | время, с | "
             "длина | шагов | chrF |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for (subj, lang, corr), g in sorted(groups.items(), key=lambda kv: (kv[0][0].startswith("*"), kv[0])):
        ok = [x for x in g if x["json_ok"]]
        scores = [x["score"] for x in g if x["score"] is not None]
        chrf_cell = f"{_mean(scores):.1f}" if scores else "—"
        lines.append(
            f"| {subj} | {lang} | {corr} | {len(g)} "
            f"| {_mean([x['json_ok'] for x in g]):.0%} | {_mean([x['leak'] for x in g]):.0%} "
            f"| {_mean([x['lang_ok'] for x in g]):.0%} | {_mean([x['latency'] for x in g]):.2f} "
            f"| {_mean([x['length'] for x in ok]):.0f} | {_mean([x['steps'] for x in ok]):.1f} "
            f"| {chrf_cell} |")
    return "\n".join(lines)


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip() or "—"


def worst(items: list[dict], k: int) -> str:
    scored = sorted((x for x in items if x["score"] is not None), key=lambda x: x["score"])[:k]
    out = []
    for x in scored:
        r, ans, ref = x["row"], x["answer"] or {}, ref_fields(x["row"])
        out += [
            f"### [{x['id']}] chrF {x['score']:.1f} — {r['subject']}/{r['language']}, "
            f"тема «{r.get('topic', '')}», ученик прав: {r['is_correct']}",
            f"- задача: {_cell(r['task'])}",
            f"- верный ответ: {_cell(r['correct_answer'])}; ответ ученика: "
            f"{_cell(r['student_answer'])}" + ("; **УТЕЧКА**" if x["leak"] else ""),
            f"- модель, диагноз: {_cell(str(ans.get('diagnosis') or ''))}",
            f"- эталон, диагноз: {_cell(ref['diagnosis'])}",
        ]
        for i, step in enumerate(ans.get("hint_steps") or [], 1):
            out.append(f"- модель, шаг {i}: {_cell(str(step))}")
        out += [f"- эталон, шаги: {_cell(r.get('ref_hints') or '')}",
                f"- модель, проверка: {_cell(str(ans.get('check_question') or ''))}",
                f"- эталон, проверка: {_cell(ref['check'])}", ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/check.csv")
    ap.add_argument("results", nargs="?", default="bench_results.json")
    ap.add_argument("--worst", type=int, default=10)
    ap.add_argument("--out", help="записать Markdown в файл (по умолчанию — stdout)")
    args = ap.parse_args()

    rows, results = load_csv(args.csv), load_results(args.results)
    items = collect(rows, results)
    unmatched = len(results) - len(items)
    scored = [{"row": x["row"], **score_record(x["row"], x["answer"])}
              for x in items if x["score"] is not None]

    md = [f"# Разбор прогона: {args.results} на {args.csv}", "",
          f"Записей с ответом: {len(items)}" +
          (f" (id без строки в CSV: {unmatched})" if unmatched else ""), "",
          "## По предметам, языку и верности ответа ученика", "", group_table(items), ""]
    if scored:
        md += ["## Близость к эталону (chrF, 0–100)", "",
               format_summary(summarize(scored), 0), "",
               f"## {args.worst} худших записей по chrF", "", worst(items, args.worst)]
    text = "\n".join(md)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Записано: {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
