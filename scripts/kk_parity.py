"""Казахский против русского: метрики прогона бенча по языку записи и разница kk−ru.

  python scripts/kk_parity.py --run base data/synth/holdout_topics.csv runs/base/bench_results.json \
                              --run ho1 data/synth/holdout_topics.csv runs/ho1/bench_results.json \
                              [--rubric-dir reports/rubric] [--json out.json]

Вход — bench_results.json от `python -m bench.run_bench` (поле answers: id, answer, leak, latency)
и CSV, на котором шёл прогон: язык записи и эталоны берутся из него по id (id в check.csv и
holdout_topics.csv пересекаются, поэтому CSV указывается явно).

По каждому языку:
  n          записей прогона с этим языком
  json_ok    ответ разобран, есть диагноз и шаги (как в bench.run_bench)
  leak       поле leak из прогона
  lang_ok    язык записи по казахским буквам во всём ответе (как в bench.run_bench)
  lang_fields строгая проверка сервиса app.tutor.language_ok: каждое поле на языке записи
  fallback   диагноз из запасного шаблона (app.tutor.is_fallback)
  chrf       близость к эталону (bench.score_ref, 0–100), только записи с ref_diagnosis
  length     средняя длина ответа в символах (диагноз + шаги + вопрос)
  latency    среднее время ответа, с
Сырые метрики (поле stats ответа, счётчики Tutor.last_stats; в прогоне через --url их нет — «—»):
  raw_json   первая попытка модели сама дала JSON нужной формы
  raw_leak   в первой попытке назван верный ответ (до маскировки)
  retried    сервис повторил генерацию
  replaced   хотя бы одно поле итогового ответа — запасной шаблон
  lang_fixed сервис исправил язык хотя бы одного поля (force_language, fix_kk_answer)
Строка kk−ru — разница (для долей — в процентных пунктах).

--rubric-dir: файлы scripts/rubric_compare.py (`stats.ru`/`stats.kk`, средние A и B); если файлов
нет, раздел пропускается.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tutor import TutorAnswer, is_fallback, language_ok, looks_kazakh  # noqa: E402
from bench.score_ref import score_record  # noqa: E402

LANGS = ("ru", "kk")
SHARES = ("json_ok", "leak", "lang_ok", "lang_fields", "fallback")
# сырые метрики: доля записей по служебным счётчикам ответа (stats из bench_results.json)
RAW_SHARES = {
    "raw_json": lambda s: s.get("raw_json_ok"),
    "raw_leak": lambda s: s.get("raw_leak_fields", 0) > 0,
    "retried": lambda s: s.get("retried"),
    "replaced": lambda s: s.get("replaced_fields", 0) > 0,
    "lang_fixed": lambda s: s.get("lang_fixed_fields", 0) > 0,
}
COLUMNS = [("n", "n"), ("json_ok", "JSON ok"), ("leak", "утечки"), ("lang_ok", "язык ок"),
           ("lang_fields", "язык по полям"), ("fallback", "запасные"), ("chrf", "chrF"),
           ("length", "длина, симв."), ("latency", "время, с"),
           ("raw_json", "JSON сам"), ("raw_leak", "утечка до маски"), ("retried", "повтор"),
           ("replaced", "замена шаблоном"), ("lang_fixed", "правка языка")]


def load_csv(path: str | Path) -> dict[str, dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def load_answers(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return list(data.get("answers", []))


def _to_answer(d: dict | None) -> TutorAnswer | None:
    if not isinstance(d, dict):
        return None
    steps = d.get("hint_steps") or []
    if isinstance(steps, str):
        steps = [steps]
    return TutorAnswer(diagnosis=str(d.get("diagnosis") or ""),
                       hint_steps=[str(s) for s in steps],
                       check_question=str(d.get("check_question") or ""))


def _mean(xs: list[float]) -> float | None:
    return statistics.mean(xs) if xs else None


def per_language(rows: dict[str, dict], answers: list[dict]) -> dict:
    """{'ru': {...}, 'kk': {...}, 'kk-ru': {...}, 'missing': [...]} по одному прогону."""
    recs: dict[str, list[dict]] = {lang: [] for lang in LANGS}
    missing = []
    for a in answers:
        row = rows.get(str(a.get("id")))
        if row is None:
            missing.append(str(a.get("id")))
            continue
        lang = row.get("language", "")
        if lang not in recs:
            continue
        ans = _to_answer(a.get("answer"))
        ok = ans is not None and bool(ans.diagnosis) and bool(ans.hint_steps)
        text = ans.text() if ans else ""
        chrf = None
        if row.get("ref_diagnosis"):
            chrf = score_record(row, ans.to_dict() if ans else None)["score"]
        recs[lang].append({
            "json_ok": ok,
            "leak": bool(a.get("leak")),
            "lang_ok": ok and (looks_kazakh(text) == (lang == "kk")),
            "lang_fields": ok and language_ok(ans, lang),
            "fallback": is_fallback(ans),
            "chrf": chrf,
            "length": len(text),
            "latency": a.get("latency"),
            "stats": a.get("stats") if isinstance(a.get("stats"), dict) else None,
        })

    out: dict = {}
    for lang, items in recs.items():
        n = len(items)
        block: dict = {"n": n}
        for k in SHARES:
            block[k] = sum(r[k] for r in items) / n if n else None
        block["chrf"] = _mean([r["chrf"] for r in items if r["chrf"] is not None])
        block["chrf_n"] = sum(1 for r in items if r["chrf"] is not None)
        block["length"] = _mean([r["length"] for r in items])
        block["latency"] = _mean([float(r["latency"]) for r in items if r["latency"] is not None])
        with_stats = [r["stats"] for r in items if r["stats"] is not None]
        block["stats_n"] = len(with_stats)
        for k, rule in RAW_SHARES.items():
            block[k] = sum(bool(rule(s)) for s in with_stats) / len(with_stats) if with_stats else None
        out[lang] = block
    diff = {}
    for k, _ in COLUMNS:
        a, b = out["kk"].get(k), out["ru"].get(k)
        diff[k] = (a - b) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
    out["kk-ru"] = diff
    out["missing"] = missing
    return out


def _fmt(key: str, v, signed: bool = False) -> str:
    if v is None:
        return "—"
    sign = "+" if signed else ""
    if key == "n":
        return f"{v:{sign}d}"
    if key in SHARES or key in RAW_SHARES:
        return f"{v * 100:{sign}.1f}" + (" п.п." if signed else "%")
    if key == "length":
        return f"{v:{sign}.0f}"
    if key == "latency":
        return f"{v:{sign}.2f}"
    return f"{v:{sign}.1f}"


def format_table(label: str, res: dict) -> str:
    head = "| " + " | ".join(["версия", "язык"] + [t for _, t in COLUMNS]) + " |"
    sep = "|" + "---|" * 2 + "---:|" * len(COLUMNS)
    lines = [head, sep]
    for lang in (*LANGS, "kk-ru"):
        signed = lang == "kk-ru"
        cells = [_fmt(k, res[lang].get(k), signed) for k, _ in COLUMNS]
        name = "**kk−ru**" if signed else lang
        lines.append("| " + " | ".join([label, name] + cells) + " |")
    if res.get("missing"):
        lines.append(f"\nНет в CSV: {len(res['missing'])} id (в таблицу не вошли).")
    return "\n".join(lines)


def load_rubric(rubric_dir: str | Path) -> list[dict]:
    """Средние оценки по рубрике для ru и kk из файлов rubric_compare.py; [] если файлов нет."""
    d = Path(rubric_dir)
    out = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        stats = data.get("stats") if isinstance(data, dict) else None
        if not isinstance(stats, dict) or not all(isinstance(stats.get(l), dict) for l in LANGS):
            continue
        for side, name in (("a", data.get("a", "A")), ("b", data.get("b", "B"))):
            ru, kk = stats["ru"].get(f"mean_{side}"), stats["kk"].get(f"mean_{side}")
            out.append({"file": p.name, "version": name, "n_ru": stats["ru"].get("n"),
                        "n_kk": stats["kk"].get("n"), "ru": ru, "kk": kk,
                        "kk-ru": kk - ru if ru is not None and kk is not None else None})
    return out


def format_rubric(items: list[dict]) -> str:
    lines = ["| файл | версия | n ru | n kk | рубрика ru | рубрика kk | kk−ru |",
             "|---|---|---:|---:|---:|---:|---:|"]
    f = lambda v, s="": "—" if v is None else f"{v:{s}.1f}"  # noqa: E731
    for it in items:
        lines.append(f"| {it['file']} | {it['version']} | {it['n_ru']} | {it['n_kk']} | "
                     f"{f(it['ru'])} | {f(it['kk'])} | {f(it['kk-ru'], '+')} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", nargs=3, action="append", default=[], metavar=("LABEL", "CSV", "RESULTS"),
                    help="версия, CSV прогона, bench_results.json")
    ap.add_argument("--rubric-dir", default=str(ROOT / "reports" / "rubric"))
    ap.add_argument("--json", help="сохранить все цифры в JSON")
    args = ap.parse_args(argv)

    result: dict = {"runs": {}, "rubric": []}
    for label, csv_path, res_path in args.run:
        res = per_language(load_csv(csv_path), load_answers(res_path))
        result["runs"][label] = {"csv": Path(csv_path).as_posix(), "results": Path(res_path).as_posix(), **res}
        print(f"\n{label}: {Path(res_path).as_posix()} (CSV {Path(csv_path).as_posix()})\n")
        print(format_table(label, res))

    result["rubric"] = load_rubric(args.rubric_dir)
    if result["rubric"]:
        print("\nРубрика (scripts/rubric_compare.py), средние по языку\n")
        print(format_rubric(result["rubric"]))
    else:
        print(f"\nРубрика: файлов в {args.rubric_dir} нет — раздел пропущен.")

    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
