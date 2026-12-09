"""Наш полный замер против цифр, которые другие решения опубликовали сами.

  python scripts/bench_compare.py [--run-dir reports/bench_all/<дата>] \
      [--competitors data/competitors_public.json] [--out <run-dir>/compare.md]

Наши цифры — только из папки scripts/bench_all.sh:
  check/bench_results.json   metrics: json_ok, leak, lang_ok, latency_avg_s, latency_p95_s (образ, data/check.csv)
  check/speed.json           summary.all.tok_per_s_median
  runs/<holdout|unseen>/score.json, check/score.json   chrF ru/kk (summary.language.<язык>.score)
  sweep/sweep.json, sweep_slow/sweep.json              среднее время точки перебора
Чужие — только из data/competitors_public.json (заполняет человек; поля repo, date, source_url,
json_ok, leak, lang, mean_s, p95_s, tps, notes). Имена, ссылки и заметки в отчёт не выводятся:
строки подписаны «решение A», «решение B», … в порядке файла. Ничего не скачивается.

Их цифры — заявленные в их README/BENCH_REPORT, на их железе и, возможно, на другой выборке,
поэтому таблица — ориентир, а не рейтинг: отчёт так и пишет.
"""
from __future__ import annotations

import argparse
import json
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "reports" / "bench_all"
COMPETITORS = ROOT / "data" / "competitors_public.json"
FIELDS = ("repo", "date", "source_url", "json_ok", "leak", "lang", "mean_s", "p95_s", "tps", "notes")
NUM_FIELDS = ("json_ok", "leak", "lang", "mean_s", "p95_s", "tps")
PCT_FIELDS = ("json_ok", "leak", "lang")


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _get(d, *keys):
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def to_num(v) -> float | None:
    """Число из того, что вписал человек: 98.5, "98.5", "98,5 %"; иначе None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().rstrip("%").strip().replace(",", ".")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def label(i: int) -> str:
    letters = string.ascii_uppercase
    return f"решение {letters[i]}" if i < len(letters) else f"решение {i + 1}"


def ours(run_dir: Path) -> dict:
    """Наши цифры из папки прогона; чего нет — None."""
    out: dict = {}
    m = _get(_load(run_dir / "check" / "bench_results.json"), "metrics") or {}
    for key, field, pct in (("json_ok", "json_ok", True), ("leak", "leak", True), ("lang", "lang_ok", True),
                            ("mean_s", "latency_avg_s", False), ("p95_s", "latency_p95_s", False)):
        v = m.get(field)
        out[key] = (v * 100 if pct else v) if isinstance(v, (int, float)) else None
    out["records"] = m.get("records")
    out["tps"] = _get(_load(run_dir / "check" / "speed.json"), "summary", "all", "tok_per_s_median")
    out["chrf"] = {}
    for name, path in (("check", run_dir / "check" / "score.json"),
                       ("holdout", run_dir / "runs" / "holdout" / "score.json"),
                       ("unseen", run_dir / "runs" / "unseen" / "score.json")):
        s = _get(_load(path), "summary")
        if s:
            out["chrf"][name] = {"all": _get(s, "all", "score"), "n": _get(s, "all", "n"),
                                 "ru": _get(s, "language", "ru", "score"),
                                 "kk": _get(s, "language", "kk", "score")}
    out["sweep"] = {}
    for name in ("sweep", "sweep_slow"):
        runs = _get(_load(run_dir / name / "sweep.json"), "runs")
        if runs:
            out["sweep"][name] = {"mean_s": _get(runs[0], "metrics", "latency_avg_s"),
                                  "point": runs[0].get("id")}
    summ = _load(run_dir / "summary.json") or {}
    out["quick"] = bool(summ.get("quick"))
    return out


def competitors(path: Path) -> tuple[list[dict], list[str]]:
    """Строки файла людей и предупреждения о полях, которые не прочитались."""
    data = _load(path)
    if data is None:
        return [], [f"файл {path.name} не найден или не JSON — только наши цифры"]
    items = data.get("competitors") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], [f"в {path.name} нет списка competitors"]
    rows, warns = [], []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            warns.append(f"запись {i + 1}: не объект, пропущена")
            continue
        row = {"label": label(len(rows)), "date": str(it.get("date") or "—")}
        for f in NUM_FIELDS:
            row[f] = to_num(it.get(f))
            if it.get(f) not in (None, "") and row[f] is None:
                warns.append(f"{row['label']}: поле {f} не число ({it.get(f)!r}), показано «—»")
        unknown = sorted(set(it) - set(FIELDS))
        if unknown:
            warns.append(f"{row['label']}: неизвестные поля {', '.join(unknown)} пропущены")
        rows.append(row)
    return rows, warns


def _f(v, digits: int = 1, suffix: str = "") -> str:
    return "—" if v is None else f"{v:.{digits}f}{suffix}".replace(".", ",")


def render(run_dir: Path, our: dict, rows: list[dict], warns: list[str]) -> str:
    def line(name, r, src):
        return (f"| {name} | {r.get('date', '—')} | {_f(r.get('json_ok'))} | {_f(r.get('leak'))} | "
                f"{_f(r.get('lang'))} | {_f(r.get('mean_s'), 2)} | {_f(r.get('p95_s'), 2)} | "
                f"{_f(r.get('tps'))} | {src} |")

    lines = ["# Сравнение: наш замер и опубликованные цифры других решений", ""]
    if our.get("quick"):
        lines += ["> Наш прогон шёл с `--quick` (короткие выборки): цифры не итоговые.", ""]
    lines += ["| решение | дата | JSON ok, % | утечки, % | язык ок, % | среднее, с | p95, с | ток/с | откуда цифры |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    n = our.get("records")
    src = (f"наш замер: образ 4 CPU / 8 ГБ, data/check.csv ({n} записей)" if n
           else "наш замер: нет check/bench_results.json (шаг image не прошёл или пропущен)")
    lines.append(line("**наше решение**", {**our, "date": run_dir.name}, src))
    for r in rows:
        lines.append(line(r["label"], r, "заявлено в их README/BENCH_REPORT"))
    if not rows:
        lines += ["", "Чужих цифр нет: список `competitors` в data/competitors_public.json пуст."]
    lines += ["", "**Как читать.** Цифры других решений — то, что они сами написали в README или "
              "BENCH_REPORT; мы их не перепроверяли. Их замеры сделаны на их железе, их сервисом и, "
              "возможно, на другой выборке и другим скриптом, поэтому время и ток/с напрямую не "
              "сравнимы, а доли — только ориентир. Имена и ссылки на источники лежат в "
              "data/competitors_public.json, в этом отчёте их нет.", ""]

    if our["chrf"] or our["sweep"]:
        lines += ["## Наши замеры без пары у других", ""]
    if our["chrf"]:
        lines += ["| выборка | n | chrF все | chrF ru | chrF kk |", "|---|---:|---:|---:|---:|"]
        names = {"check": "data/check.csv", "holdout": "отложенные темы", "unseen": "unseen-пакеты"}
        for k, v in our["chrf"].items():
            lines.append(f"| {names[k]} | {v['n'] if v['n'] is not None else '—'} | {_f(v['all'])} | "
                         f"{_f(v['ru'])} | {_f(v['kk'])} |")
        lines.append("")
    if our["sweep"]:
        names = {"sweep": "перебор, одна точка", "sweep_slow": "--slow-cpu (2 потока)"}
        for k, v in our["sweep"].items():
            lines.append(f"- {names[k]}: среднее {_f(v['mean_s'], 2)} с (`{v['point']}`)")
        lines.append("")
    if warns:
        lines += ["## Предупреждения", ""] + [f"- {w}" for w in warns] + [""]
    return "\n".join(lines)


def latest_run(base: Path = RUNS) -> Path | None:
    dirs = sorted(d for d in base.glob("*") if d.is_dir()) if base.is_dir() else []
    return dirs[-1] if dirs else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run-dir", type=Path, help="папка bench_all (по умолчанию последняя в reports/bench_all)")
    ap.add_argument("--competitors", type=Path, default=COMPETITORS)
    ap.add_argument("--out", type=Path, help="по умолчанию <run-dir>/compare.md")
    args = ap.parse_args(argv)
    run_dir = args.run_dir or latest_run()
    if run_dir is None or not run_dir.is_dir():
        print("нет папки прогона bench_all (--run-dir)", file=sys.stderr)
        return 2
    rows, warns = competitors(args.competitors)
    text = render(run_dir, ours(run_dir), rows, warns)
    out = args.out or run_dir / "compare.md"
    out.write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\nСохранено: {out}")
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    sys.exit(main())
