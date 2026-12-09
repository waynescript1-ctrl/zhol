"""Единый источник цифр проекта: файлы замеров -> docs/numbers.json -> метки в README и docs/*.md.

Метка в тексте: <!--n:key-->значение<!--/n-->. Цифры попадают в текст только этим скриптом.

  python scripts/project_numbers.py collect --base-bench a.json --ours-bench b.json \
      --base-speed ... --ours-speed ... --base-score ... --ours-score ...       --base-holdout-score ... --ours-holdout-score ...       [--release-url URL] [--repo-url URL] [--kaggle-url URL] [--release-quant Q4_0]
  python scripts/project_numbers.py apply
  python scripts/project_numbers.py --check
Любой вход в collect можно не указывать: соответствующие ключи не меняются.
Источники: bench_results.json (run_bench), speed.py --json, score_ref.py --json.

«Счётные» числа (не зависят от модели) collect собирает сам, без аргументов: tests_total
(pytest --collect-only -q), traps_total и traps_<группа> (tests/traps), courses, course_tasks_total,
course_tasks_<пакет>[_ru|_kk], beyond_items (пункты docs/BEYOND.md), train_rows, check_rows,
holdout_rows, unseen_eval_rows. Ключ --no-counts пропускает этот сбор.
  python scripts/project_numbers.py --check          метки в тексте = numbers.json
  python scripts/project_numbers.py --check-counts   numbers.json = то, что считается сейчас
Модельные ключи (KEYS) до финального бенча остаются null: это ожидаемо, не ошибка.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import csv
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARK = re.compile(r"<!--n:([a-z0-9_]+)-->(.*?)<!--/n-->", re.S)

KEYS = ["json_ok_base", "json_ok_ours", "leak_rate_base", "leak_rate_ours",
        "lang_ok_base", "lang_ok_ours", "latency_mean_base", "latency_mean_ours",
        "tps_base", "tps_ours", "quality_ru_base", "quality_ru_ours",
        "quality_kk_base", "quality_kk_ours", "release_url", "synthetic_data",
        "quality_holdout_base", "quality_holdout_ours", "repo_url", "kaggle_url", "release_quant"]
# сырые метрики модели из bench_results.json (metrics.raw.<язык>.<поле>, run_bench без --url)
RAW_FIELDS = {"raw_json_ok": "raw_json_ok", "raw_leak": "raw_leak", "raw_lang_fail": "raw_lang_fail",
              "retried": "retried", "replaced": "replaced", "lang_fixed": "lang_fixed"}
KEYS += [f"{k}_{lang}_{side}" for k in RAW_FIELDS for lang in ("ru", "kk") for side in ("base", "ours")]

# модельные ключи: заполняются только после финального бенча (до него null — ожидаемо)
MODEL_KEYS = frozenset(KEYS)

DATA_FILES = {"train_rows": "data/train.csv", "check_rows": "data/check.csv",
              "holdout_rows": "data/synth/holdout_topics.csv",
              "unseen_eval_rows": "data/eval/unseen_courses.csv"}
NODE = re.compile(r"^(\S+?)::")


def _comma(x: float, digits: int) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def f_pct(x: float) -> str:
    return _comma(x * 100, 1) + "%"


def f_sec(x: float) -> str:
    return _comma(x, 2)


def f_one(x: float) -> str:
    return _comma(x, 1)


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _need(d: dict, *path: str):
    cur = d
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            raise SystemExit(f"в файле нет поля {'.'.join(path)}")
        cur = cur[p]
    return cur


def _src(path: str) -> dict:
    p = Path(path)
    return {"file": p.as_posix(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "date": datetime.date.today().isoformat()}


# ---- счётные числа -------------------------------------------------------------------------

def _pytest_ids(root: Path) -> list[str]:
    """Идентификаторы тестов из `pytest --collect-only -q` (сами тесты не запускаются)."""
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                       cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                            "TUTOR_BACKEND": "rule"}, timeout=600)
    ids = [ln.strip() for ln in p.stdout.splitlines() if NODE.match(ln.strip())]
    if p.returncode != 0 or not ids:
        raise SystemExit("pytest --collect-only не отработал:\n" + (p.stdout + p.stderr)[-800:])
    return ids


def _csv_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def count_values(root: Path, ids: list[str] | None = None) -> dict:
    """{ключ: (число, описание источника)} для всего, что можно посчитать без модели."""
    out: dict = {}
    if ids is None:
        ids = _pytest_ids(root)
    out["tests_total"] = (len(ids), {"command": "pytest --collect-only -q"})
    traps = [i for i in ids if i.startswith("tests/traps/")]
    out["traps_total"] = (len(traps), {"command": "pytest --collect-only -q", "path": "tests/traps"})
    groups: dict[str, int] = {}
    for i in traps:
        stem = Path(NODE.match(i)[1]).stem
        groups[stem.removeprefix("test_trap_")] = groups.get(stem.removeprefix("test_trap_"), 0) + 1
    for g, n in sorted(groups.items()):
        out[f"traps_{g}"] = (n, {"command": "pytest --collect-only -q", "path": f"tests/traps/test_trap_{g}.py"})

    pkgs = sorted(d for d in (root / "courses").glob("*") if (d / "course.json").exists()) \
        if (root / "courses").is_dir() else []
    out["courses"] = (len(pkgs), {"path": "courses/*/course.json"})
    total = 0
    for d in pkgs:
        tf = d / "tasks.csv"
        if not tf.exists():
            continue
        rows = _csv_rows(tf)
        total += len(rows)
        rel = tf.relative_to(root).as_posix()
        out[f"course_tasks_{d.name}"] = (len(rows), {"file": rel})
        for lang in sorted({r.get("language", "") for r in rows} - {""}):
            out[f"course_tasks_{d.name}_{lang}"] = (sum(r.get("language") == lang for r in rows), {"file": rel})
    if pkgs:
        out["course_tasks_total"] = (total, {"path": "courses/*/tasks.csv"})

    beyond = root / "docs" / "BEYOND.md"
    if beyond.exists():
        n = len(re.findall(r"^\d+\. ", beyond.read_text(encoding="utf-8"), re.M))
        out["beyond_items"] = (n, {"file": "docs/BEYOND.md", "rule": "строки «N. » в начале"})
    for key, rel in DATA_FILES.items():
        if (root / rel).exists():
            out[key] = (len(_csv_rows(root / rel)), {"file": rel, "rule": "строки CSV без заголовка"})
    return out


def collect_counts(root: Path, data: dict, ids: list[str] | None = None) -> int:
    today = datetime.date.today().isoformat()
    vals = count_values(root, ids)
    for key, (n, src) in vals.items():
        f = src.get("file")
        if f:
            src = {**src, "sha256": hashlib.sha256((root / f).read_bytes()).hexdigest()}
        data[key] = {"raw": n, "text": str(n), "source": {**src, "date": today}}
    return len(vals)


def check_counts(root: Path, ids: list[str] | None = None) -> int:
    """numbers.json против текущего состояния репозитория (только счётные ключи)."""
    nums = json.loads((root / "docs" / "numbers.json").read_text(encoding="utf-8"))
    bad = []
    for key, (n, _) in count_values(root, ids).items():
        v = nums.get(key)
        if not v or v.get("raw") != n:
            bad.append(f"{key}: в numbers.json {v['raw'] if v else 'нет'}, в репозитории {n}")
    for b in bad:
        print(b)
    print("OK: счётные числа в numbers.json = репозиторий" if not bad
          else f"счётных расхождений: {len(bad)} (python scripts/project_numbers.py collect && ... apply)")
    return 1 if bad else 0


def collect(args, root: Path) -> None:
    out_path = root / "docs" / "numbers.json"
    data = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}

    def put(key, raw, text, source):
        data[key] = {"raw": raw, "text": text, "source": source}

    for side in ("base", "ours"):
        if p := getattr(args, f"{side}_bench"):
            m, s = _need(_load(p), "metrics"), _src(p)
            for key, field, fmt in (("json_ok", "json_ok", f_pct), ("leak_rate", "leak", f_pct),
                                    ("lang_ok", "lang_ok", f_pct),
                                    ("latency_mean", "latency_avg_s", f_sec)):
                v = _need(m, field)
                put(f"{key}_{side}", v, fmt(v), {**s, "field": f"metrics.{field}"})
            raw = m.get("raw") if isinstance(m, dict) else None
            for key, field in RAW_FIELDS.items():
                for lang in ("ru", "kk"):
                    v = (raw or {}).get(lang, {}).get(field) if isinstance(raw, dict) else None
                    if isinstance(v, (int, float)):
                        put(f"{key}_{lang}_{side}", v, f_pct(v),
                            {**s, "field": f"metrics.raw.{lang}.{field}"})
        if p := getattr(args, f"{side}_speed"):
            v, s = _need(_load(p), "summary", "all", "tok_per_s_median"), _src(p)
            put(f"tps_{side}", v, f_one(v), {**s, "field": "summary.all.tok_per_s_median"})
        if p := getattr(args, f"{side}_score"):
            d, s = _load(p), _src(p)
            for lang in ("ru", "kk"):
                v = _need(d, "summary", "language", lang, "score")
                put(f"quality_{lang}_{side}", v, f_one(v),
                    {**s, "field": f"summary.language.{lang}.score"})
        if p := getattr(args, f"{side}_holdout_score"):
            v, s = _need(_load(p), "summary", "all", "score"), _src(p)
            put(f"quality_holdout_{side}", v, f_one(v), {**s, "field": "summary.all.score"})
    for key in ("release_url", "repo_url", "kaggle_url", "release_quant"):
        if v := getattr(args, key):
            put(key, v, v, {"file": None, "date": datetime.date.today().isoformat()})
    if args.synthetic_file:
        t = Path(args.synthetic_file).read_text(encoding="utf-8").strip()
        put("synthetic_data", t, t, _src(args.synthetic_file))
    if not getattr(args, "no_counts", False):
        n = collect_counts(root, data)
        print(f"счётных ключей собрано: {n}")
    for k in KEYS:
        data.setdefault(k, None)
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{out_path}: заполнено {sum(1 for v in data.values() if v)} из {len(data)}")


def _files(root: Path) -> list[Path]:
    return [p for p in [root / "README.md", *sorted((root / "docs").glob("*.md")), *sorted((root / "docs" / "pitch").glob("*.md")), *sorted((root / "docs" / "pitch").glob("*.html")), root / "tests" / "traps" / "README.md"] if p.exists()]


def _texts(root: Path) -> dict:
    nums = json.loads((root / "docs" / "numbers.json").read_text(encoding="utf-8"))
    return {k: v["text"] for k, v in nums.items() if v and "text" in v}


def apply(root: Path) -> None:
    texts = _texts(root)
    for f in _files(root):
        src = f.read_bytes().decode("utf-8")
        new = MARK.sub(lambda m: f"<!--n:{m[1]}-->{texts.get(m[1], m[2])}<!--/n-->", src)
        if new != src:
            f.write_bytes(new.encode("utf-8"))
            print(f"обновлён {f.relative_to(root)}")


def check(root: Path) -> int:
    texts, bad, pending = _texts(root), [], 0
    for f in _files(root):
        src = f.read_bytes().decode("utf-8")
        for m in MARK.finditer(src):
            line = src.count("\n", 0, m.start()) + 1
            where = f"{f.relative_to(root).as_posix()}:{line} {m[1]}"
            if m[1] not in texts:
                if m[1] in MODEL_KEYS:  # модельное число ещё не замерено: ожидаемо до финального бенча
                    pending += 1
                bad.append(f"{where}: нет значения в numbers.json")
            elif m[2] != texts[m[1]]:
                bad.append(f"{where}: в тексте «{m[2][:40]}», в numbers.json «{texts[m[1]][:40]}»")
    for b in bad:
        print(b)
    print("OK: все метки совпадают с numbers.json" if not bad else f"расхождений: {len(bad)}")
    print(f"ИТОГ счётных расхождений: {len(bad) - pending}; модельных без значения: {pending}")
    return 1 if bad else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--check-counts", action="store_true",
                    help="сверить счётные ключи numbers.json с репозиторием (запускает pytest --collect-only)")
    ap.add_argument("--root", default=str(ROOT), help="корень проекта (по умолчанию — репозиторий)")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("collect")
    for n in ("bench", "speed", "score", "holdout-score"):
        for side in ("base", "ours"):
            c.add_argument(f"--{side}-{n}")
    c.add_argument("--release-url")
    c.add_argument("--repo-url", help="адрес репозитория проекта")
    c.add_argument("--kaggle-url", help="адрес Kaggle-ноутбука")
    c.add_argument("--release-quant", help="квант model.gguf в релизе, например Q4_0")
    c.add_argument("--no-counts", action="store_true", help="не собирать счётные числа (тесты, ловушки, пакеты, CSV)")
    c.add_argument("--synthetic-file", help="текст раздела про синтетические данные")
    sub.add_parser("apply")
    args = ap.parse_args()
    root = Path(args.root)
    if args.check_counts:
        sys.exit(check_counts(root))
    if args.check:
        sys.exit(check(root))
    if args.cmd == "collect":
        collect(args, root)
    elif args.cmd == "apply":
        apply(root)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
