"""Слепое попарное сравнение двух версий модели по рубрике ТЗ с итогом в reports/rubric/.

Оценку делает bench/judge_local.py (рубрика docs/TZ.md: утечка — порог, диагноз 45, путь 40,
проверочный вопрос 15; нули за JSON, время, язык и утечку ставит скрипт до оценщика; порядок
A/B в паре случайный по seed). Этот скрипт добавляет то, чего там нет:

  make-set  выборка: все задачи data/eval/unseen_courses.csv (90) + случайные N записей
            data/synth/holdout_topics.csv (по умолчанию 60, поровну ru/kk, по seed);
            рядом пишется <out>.sources.json (id -> источник) для разбивки итога;
  gen       ответы одной версии (GGUF) на выборку: llama-server на GPU -> bench.run_bench
            (бэкенд llamacpp, FEWSHOT_K=0, как в образе) -> сервер гасится;
            <dir>/<имя>/bench_results.json и meta.json (путь, размер и sha256 GGUF);
  judge     оценщик (OpenAI-совместимый URL, по умолчанию учитель на 8090) по рубрике;
            итог reports/rubric/<дата>_<A>_vs_<B>.json и .md: средние ru/kk/всего и по источнику,
            парная разница B−A с 95% бутстрэп-интервалом, знаковый тест (p) по оценкам записей
            и по слепым парам; тексты ответов в отчёт не попадают, JSON не больше 200 КБ;
            разбивка по теме и предмету (ключи by_topic, by_subject) и позаписные оценки
            <итог>_items.csv (id, lang, subject, topic, source, score_a, score_b) — вход для
            scripts/weak_topics.py.

    python scripts/rubric_compare.py make-set --out work/set.csv
    python scripts/rubric_compare.py gen --gguf f1.gguf --name F1 --csv work/set.csv --dir work \\
        --llama-server /path/llama-server
    python scripts/rubric_compare.py judge --csv work/set.csv --a F1=work/F1/bench_results.json \\
        --b F2=work/F2/bench_results.json --cache work/judge_cache.jsonl

Код выхода judge: 0 — готово; 3 — оценщик не отвечает (ничего не пишется);
4 — отчёт записан, но у оценщика больше --max-error-share ошибок (итогу не верить).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import random
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import judge_local as jl  # noqa: E402

UNSEEN_CSV = ROOT / "data" / "eval" / "unseen_courses.csv"
HOLDOUT_CSV = ROOT / "data" / "synth" / "holdout_topics.csv"
REPORTS = ROOT / "reports" / "rubric"
MAX_REPORT_BYTES = 200_000
DEFAULT_URL = "http://127.0.0.1:8090/v1/chat/completions"


# ---------------------------------------------------------------- статистика

def sign_test_p(wins: int, losses: int) -> float | None:
    """Двусторонний точный знаковый тест (ничьи отброшены); None, если пар без ничьих нет."""
    n = wins + losses
    if n == 0:
        return None
    k = min(wins, losses)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def bootstrap_mean_ci(xs: list[float], seed: int, n_boot: int = 2000) -> tuple[float, float] | None:
    return jl.bootstrap_diff(xs, seed, n_boot)


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


# ---------------------------------------------------------------- выборка

def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def make_set(unseen: Path | None, holdout: Path | None, holdout_n: int, seed: int, out: Path) -> dict:
    """Все записи unseen + holdout_n записей holdout (поровну ru/kk). Возвращает {id: источник}."""
    cols: list[str] | None = None
    rows: list[dict] = []
    sources: dict[str, str] = {}
    if unseen is not None:
        cols, urows = read_csv(unseen)
        rows += urows
        sources.update({str(r["id"]): "unseen" for r in urows})
    if holdout is not None and holdout_n > 0:
        hcols, hrows = read_csv(holdout)
        if cols is not None and hcols != cols:
            raise SystemExit(f"колонки {holdout} не совпадают с {unseen}")
        cols = cols or hcols
        rng = random.Random(seed)
        by_lang: dict[str, list[dict]] = {}
        for r in sorted(hrows, key=lambda r: (len(str(r["id"])), str(r["id"]))):
            by_lang.setdefault(r.get("language", ""), []).append(r)
        langs = sorted(by_lang)
        picked: list[dict] = []
        for i, lang in enumerate(langs):
            want = holdout_n // len(langs) + (1 if i < holdout_n % len(langs) else 0)
            pool = by_lang[lang]
            picked += rng.sample(pool, min(want, len(pool)))
        for r in picked:
            rid = str(r["id"])
            if rid in sources:
                raise SystemExit(f"id {rid} есть и в {unseen}, и в {holdout}")
            sources[rid] = "holdout"
        rows += picked
    if not rows or cols is None:
        raise SystemExit("пустая выборка")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    sources_path(out).write_text(json.dumps(sources, ensure_ascii=False, indent=0), encoding="utf-8")
    return sources


def sources_path(csv_path: Path) -> Path:
    return csv_path.with_name(csv_path.name + ".sources.json")


def load_sources(csv_path: Path, ids: list[str]) -> dict[str, str]:
    p = sources_path(csv_path)
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        return {i: data.get(i, "other") for i in ids}
    return {i: csv_path.stem for i in ids}


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- ответы версии

def _port_busy(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def _health(url: str, timeout: float = 2.0) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def gen_answers(gguf: Path, name: str, csv_path: Path, out_dir: Path, llama_server: Path, port: int = 8082,
                ngl: int = 99, ctx: int = 2048, wait_s: int = 180, force: bool = False,
                python: str = sys.executable) -> Path:
    """Ответы версии на выборку; при готовом bench_results.json для того же GGUF и CSV — пропуск."""
    run_dir = out_dir / name
    res = run_dir / "bench_results.json"
    meta_p = run_dir / "meta.json"
    csv_sha = file_sha256(csv_path)
    if res.exists() and meta_p.exists() and not force:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        if meta.get("gguf") == str(gguf) and meta.get("csv_sha256") == csv_sha:
            print(f"{name}: ответы уже есть ({res}), пропуск")
            return res
    run_dir.mkdir(parents=True, exist_ok=True)
    if _port_busy(port):
        raise SystemExit(f"порт {port} занят: погасите старый llama-server")
    log = open(run_dir / "llama-server.log", "w", encoding="utf-8")
    cmd = [str(llama_server), "-m", str(gguf), "--host", "127.0.0.1", "--port", str(port), "-ngl", str(ngl),
           "-c", str(ctx), "-np", "1"]
    print("$", " ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    try:
        t0 = time.time()
        while not _health(f"http://127.0.0.1:{port}/health"):
            if proc.poll() is not None:
                raise SystemExit(f"llama-server завершился при загрузке {gguf} (лог {run_dir / 'llama-server.log'})")
            if time.time() - t0 > wait_s:
                raise SystemExit(f"llama-server не ответил за {wait_s} с")
            time.sleep(1)
        env = dict(os.environ, TUTOR_BACKEND="llamacpp", LLAMA_URL=f"http://127.0.0.1:{port}", FEWSHOT_K="0",
                   PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONPATH=str(ROOT))
        code = ("import sys\nfrom pathlib import Path\nfrom bench import report, run_bench\n"
                "out = Path(sys.argv[2])\nreport.LATEST = out / 'BENCH_REPORT.md'\n"
                "report.HISTORY = out / 'reports'\n"
                "sys.argv = ['run_bench', '--csv', sys.argv[1], '--out', str(out / 'bench_results.json'),"
                " '--examples', '0']\nrun_bench.main()\n")
        subprocess.run([python, "-c", code, str(csv_path), str(run_dir)], cwd=ROOT, env=env, check=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    meta_p.write_text(json.dumps({"name": name, "gguf": str(gguf), "gguf_bytes": gguf.stat().st_size,
                                  "gguf_sha256": file_sha256(gguf), "csv": str(csv_path), "csv_sha256": csv_sha,
                                  "ngl": ngl, "ctx": ctx, "fewshot_k": 0,
                                  "finished": dt.datetime.now().isoformat(timespec="seconds")},
                                 ensure_ascii=False, indent=2), encoding="utf-8")
    return res


# ---------------------------------------------------------------- сравнение

def compare(rows: dict[str, dict], ids: list[str], name_a: str, run_a: dict, name_b: str, run_b: dict,
            judge, cache, seed: int = 0, workers: int = 2, n_boot: int = 2000, vocab=None,
            sources: dict[str, str] | None = None) -> dict:
    """Абсолютные оценки обеих версий + слепые пары (A — база). Только числа, без текстов."""
    runs = {name_a: run_a, name_b: run_b}
    abs_recs, pair_recs = jl.run_judging(rows, ids, runs, judge, cache, seed, workers, pairwise=True, vocab=vocab)
    summary = jl.summarize(rows, ids, [name_a, name_b], abs_recs, pair_recs, seed, n_boot)
    by_key = {(r["run"], r["id"]): r for r in abs_recs}
    pair_by_id = {p["id"]: p for p in pair_recs}
    sources = sources or {i: "all" for i in ids}

    records = []
    for i in ids:
        ra, rb, p = by_key[(name_a, i)], by_key[(name_b, i)], pair_by_id.get(i, {})
        winner = p.get("winner")
        records.append({"id": i, "lang": rows[i].get("language", ""), "source": sources.get(i, "other"),
                        "a": ra.get("score"), "b": rb.get("score"), "zero_a": ra.get("zero"),
                        "zero_b": rb.get("zero"),
                        "pair": None if winner is None else ("B" if winner == name_b else
                                                             "A" if winner == name_a else "tie"),
                        "pair_by": p.get("by"), "b_shown_as": (None if p.get("x_shown_as") is None else
                                                               "A" if p["x_shown_as"] == "B" else "B")})

    groups: dict[str, list[dict]] = {"all": records}
    for lang in ("ru", "kk"):
        groups[lang] = [r for r in records if r["lang"] == lang]
    for src in sorted({r["source"] for r in records}):
        if len({r["source"] for r in records}) > 1:
            groups[f"source:{src}"] = [r for r in records if r["source"] == src]
            for lang in ("ru", "kk"):
                groups[f"source:{src}:{lang}"] = [r for r in records if r["source"] == src and r["lang"] == lang]

    stats = {}
    for g, recs in groups.items():
        both = [r for r in recs if r["a"] is not None and r["b"] is not None]
        diffs = [r["b"] - r["a"] for r in both]
        up, down = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
        pairs = [r["pair"] for r in recs if r["pair"]]
        pw_b, pw_a = pairs.count("B"), pairs.count("A")
        pts = [1.0 if x == "B" else 0.0 if x == "A" else 0.5 for x in pairs]
        share_ci = bootstrap_mean_ci(pts, seed, n_boot) if pts else None
        stats[g] = {
            "n": len(recs), "n_scored": len(both),
            "mean_a": _mean([r["a"] for r in recs if r["a"] is not None]),
            "mean_b": _mean([r["b"] for r in recs if r["b"] is not None]),
            "diff": _mean(diffs), "diff_ci95": bootstrap_mean_ci(diffs, seed, n_boot),
            "scores_b_higher": up, "scores_a_higher": down, "scores_equal": len(diffs) - up - down,
            "scores_sign_p": sign_test_p(up, down),
            "pairs": len(pairs), "pair_wins_b": pw_b, "pair_wins_a": pw_a, "pair_ties": len(pairs) - pw_a - pw_b,
            "pair_share_b": _mean(pts), "pair_share_b_ci95": share_ci, "pair_sign_p": sign_test_p(pw_b, pw_a),
            "zeros_a": sum(1 for r in recs if r["zero_a"]), "zeros_b": sum(1 for r in recs if r["zero_b"]),
        }
    errors = {n: summary["runs"][n]["errors"] for n in (name_a, name_b)}
    errors["pairs"] = sum(1 for p in pair_recs if p.get("error"))
    items = [{"id": r["id"], "lang": r["lang"], "subject": rows[r["id"]].get("subject", ""),
              "topic": topic_of(rows[r["id"]]), "source": r["source"], "score_a": r["a"], "score_b": r["b"]}
             for r in records]
    return {"a": name_a, "b": name_b, "stats": stats, "runs": summary["runs"], "errors": errors,
            "records": records, "by_topic": breakdown(items, ("subject", "topic")),
            "by_subject": breakdown(items, ("subject",)), "items": items}


ITEM_COLS = ["id", "lang", "subject", "topic", "source", "score_a", "score_b"]


def topic_of(row: dict) -> str:
    """Тема записи: колонка topic, иначе course, иначе префикс id (до первого «_» или «-»)."""
    for k in ("topic", "course"):
        if (row.get(k) or "").strip():
            return row[k].strip()
    return re.split(r"[_-]", str(row.get("id", "")))[0] or "?"


def breakdown(items: list[dict], keys: tuple[str, ...]) -> list[dict]:
    """Средние A/B, n и разница B−A по группам keys; по возрастанию средней лучшей версии."""
    groups: dict[tuple, list[dict]] = {}
    for it in items:
        groups.setdefault(tuple(it[k] for k in keys), []).append(it)
    out = []
    for key, its in groups.items():
        a = [x["score_a"] for x in its if x["score_a"] is not None]
        b = [x["score_b"] for x in its if x["score_b"] is not None]
        both = [x for x in its if x["score_a"] is not None and x["score_b"] is not None]
        out.append({**dict(zip(keys, key)), "n": len(its), "n_scored": len(both),
                    "n_ru": sum(x["lang"] == "ru" for x in its), "n_kk": sum(x["lang"] == "kk" for x in its),
                    "mean_a": _mean(a), "mean_b": _mean(b),
                    "diff": _mean([x["score_b"] - x["score_a"] for x in both])})
    best = lambda s: max((v for v in (s["mean_a"], s["mean_b"]) if v is not None), default=float("inf"))  # noqa: E731
    return sorted(out, key=lambda s: (best(s), tuple(s[k] for k in keys)))


def verdict(st: dict, a: str, b: str) -> str:
    p, share, ci = st["pair_sign_p"], st["pair_share_b"], st["pair_share_b_ci95"]
    if p is None or share is None:
        return "нет пар для вывода"
    if p < 0.05 and ci and ci[0] > 0.5:
        return f"{b} лучше {a} (слепые пары: p = {p:.3g}, доля побед {b} выше 50% по 95% интервалу)"
    if p < 0.05 and ci and ci[1] < 0.5:
        return f"{a} лучше {b} (слепые пары: p = {p:.3g}, доля побед {b} ниже 50% по 95% интервалу)"
    return f"разница не доказана (слепые пары: p = {p:.3g}, интервал доли побед включает 50%)"


def _f(v, fmt="{:.1f}") -> str:
    return "—" if v is None else fmt.format(v)


def _ci(ci, fmt="{:+.1f}") -> str:
    return "—" if not ci else f"[{fmt.format(ci[0])}; {fmt.format(ci[1])}]"


GROUP_NAMES = {"all": "все", "ru": "ru", "kk": "kk"}


def group_label(g: str) -> str:
    if g in GROUP_NAMES:
        return GROUP_NAMES[g]
    parts = g.split(":")[1:]
    return " / ".join(parts)


def render_md(result: dict) -> str:
    a, b, meta = result["a"], result["b"], result["meta"]
    st = result["stats"]
    out = [f"# {b} против {a}: рубрика ТЗ, слепое сравнение", "",
           f"Дата: {meta['date']}. Выборка: `{meta['csv']}` ({meta['records']} записей, sha256 "
           f"`{meta['csv_sha256'][:12]}`), seed {meta['seed']}. Оценщик: `{meta['judge_model']}` ({meta['judge_url']}). "
           f"Строгая проверка языка: {'да' if meta['strict_lang'] else 'нет'}.", ""]
    for n in (a, b):
        g = meta["runs"].get(n, {})
        out.append(f"- `{n}`: {g.get('gguf') or g.get('bench')}"
                   + (f" (sha256 `{g['gguf_sha256'][:12]}`)" if g.get("gguf_sha256") else ""))
    out += ["", f"**Вывод:** {result['verdict']}", "",
            "Рубрика (docs/TZ.md): утечка ответа — 0 за запись; диагноз 45, путь к решению 40, проверочный "
            "вопрос 15; 0 за сломанный JSON, чужой язык, время > 30 с (ставит скрипт до оценщика). "
            "В паре оценщик видит ответы как «A» и «B» в случайном порядке и не знает, какая это версия.", "",
            "## Средняя оценка (0–100) и разница", "",
            f"| группа | n | {a} | {b} | Δ {b}−{a} [95% ДИ] | записей {b} выше / ниже / равно | p (знаковый) |",
            "|---|---:|---:|---:|---|---|---:|"]
    for g, s in st.items():
        out.append(f"| {group_label(g)} | {s['n_scored']} | {_f(s['mean_a'])} | {_f(s['mean_b'])} | "
                   f"{_f(s['diff'], '{:+.1f}')} {_ci(s['diff_ci95'])} | {s['scores_b_higher']} / "
                   f"{s['scores_a_higher']} / {s['scores_equal']} | {_f(s['scores_sign_p'], '{:.3g}')} |")
    out += ["", "## Слепые пары", "",
            f"| группа | пар | победы {b} | победы {a} | ничьи | доля {b} (ничья = ½) [95% ДИ] | p (знаковый) |",
            "|---|---:|---:|---:|---:|---|---:|"]
    for g, s in st.items():
        out.append(f"| {group_label(g)} | {s['pairs']} | {s['pair_wins_b']} | {s['pair_wins_a']} | {s['pair_ties']} | "
                   f"{_f(s['pair_share_b'], '{:.0%}')} {_ci(s['pair_share_b_ci95'], '{:.0%}')} | "
                   f"{_f(s['pair_sign_p'], '{:.3g}')} |")
    out += ["", "## Нули и составляющие", "",
            "| версия | нулей | причины | диагноз | путь | вопрос | ошибок оценщика |", "|---|---:|---|---:|---:|---:|---:|"]
    for n in (a, b):
        r = result["runs"][n]
        reasons = ", ".join(f"{k}: {v}" for k, v in sorted(r["zero_reasons"].items())) or "—"
        c = r["components_nonzero"]
        out.append(f"| {n} | {r['zeros']} | {reasons} | {_f(c['diagnosis'])} | {_f(c['path'])} | {_f(c['check'])} | "
                   f"{r['errors']} |")
    out += ["", f"Ошибок оценщика в парах: {result['errors']['pairs']}. Пара, где хотя бы у одного ответа нуль "
            "по проверке скрипта, решается без оценщика. Интервалы — перцентильный бутстрэп по записям "
            f"({meta['n_boot']} выборок), p — двусторонний точный знаковый тест, ничьи отброшены."]
    if result.get("by_subject"):
        out += ["", "## По предмету", "", f"| предмет | n | ru / kk | {a} | {b} | Δ {b}−{a} |", "|---|---:|---|---:|---:|---:|"]
        for s in result["by_subject"]:
            out.append(f"| {s['subject'] or '—'} | {s['n_scored']} | {s['n_ru']} / {s['n_kk']} | {_f(s['mean_a'])} | "
                       f"{_f(s['mean_b'])} | {_f(s['diff'], '{:+.1f}')} |")
    if result.get("by_topic"):
        out += ["", "## По теме (сначала слабые: по средней лучшей из двух версий)", "",
                f"| предмет | тема | n | ru / kk | {a} | {b} | Δ {b}−{a} |", "|---|---|---:|---|---:|---:|---:|"]
        for s in result["by_topic"]:
            out.append(f"| {s['subject'] or '—'} | {s['topic']} | {s['n_scored']} | {s['n_ru']} / {s['n_kk']} | "
                       f"{_f(s['mean_a'])} | {_f(s['mean_b'])} | {_f(s['diff'], '{:+.1f}')} |")
    if meta.get("notes"):
        out += ["", "Замечания:", *[f"- {x}" for x in meta["notes"]]]
    if result.get("records_dropped"):
        out += ["", "Позаписные оценки не вошли в JSON: файл превысил бы 200 КБ."]
    return "\n".join(out) + "\n"


def items_path(json_path: Path) -> Path:
    return json_path.with_name(json_path.stem + "_items.csv")


def write_items(items: list[dict], path: Path) -> Path:
    """Позаписные оценки без текстов: id, lang, subject, topic, source, score_a, score_b."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ITEM_COLS, extrasaction="ignore")
        w.writeheader()
        for it in items:
            w.writerow({k: "" if it.get(k) is None else it.get(k) for k in ITEM_COLS})
    return path


def write_report(result: dict, reports: Path, date: str, tag: str = "") -> tuple[Path, Path]:
    safe = lambda s: re.sub(r"[^\w.-]+", "-", s)  # noqa: E731
    stem = f"{date}_{safe(result['a'])}_vs_{safe(result['b'])}" + (f"_{safe(tag)}" if tag else "")
    reports.mkdir(parents=True, exist_ok=True)
    jp, mp = reports / f"{stem}.json", reports / f"{stem}.md"
    items = result.get("items")
    result = {k: v for k, v in result.items() if k != "items"}
    if items:
        write_items(items, items_path(jp))
    data = json.dumps(result, ensure_ascii=False, indent=1)
    if len(data.encode("utf-8")) > MAX_REPORT_BYTES:
        result = {**result, "records": [], "records_dropped": True}
        data = json.dumps(result, ensure_ascii=False, indent=1)
    jp.write_text(data, encoding="utf-8")
    mp.write_text(render_md(result), encoding="utf-8")
    return jp, mp


def shown_path(path) -> str:
    """Путь для отчёта: относительно репозитория или только имя файла (без локальных папок)."""
    if not path:
        return ""
    p = Path(path)
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return f"{p.parent.name}/{p.name}"


def run_meta(spec_path: Path) -> dict:
    meta_p = spec_path.parent / "meta.json"
    out = {"bench": shown_path(spec_path)}
    if meta_p.exists():
        m = json.loads(meta_p.read_text(encoding="utf-8"))
        out.update({"gguf": shown_path(m.get("gguf")), "gguf_bytes": m.get("gguf_bytes"),
                    "gguf_sha256": m.get("gguf_sha256")})
    return out


def cmd_judge(args, judge=None) -> int:
    csv_path = Path(args.csv)
    name_a, path_a = args.a.split("=", 1)
    name_b, path_b = args.b.split("=", 1)
    if name_a == name_b:
        raise SystemExit("имена версий совпадают")
    if judge is None:
        health = args.url.split("/v1/")[0] + "/health"
        if not _health(health, timeout=5):
            print(f"ОШИБКА: оценщик не отвечает ({health})", file=sys.stderr)
            return 3
        judge = jl.Judge(args.url, args.model, timeout=args.timeout)
    rows = jl.load_rows(csv_path)
    ids = jl.select_ids(rows, args.limit, args.seed)
    run_a, run_b = jl.load_run(path_a), jl.load_run(path_b)
    cache = jl.Cache(Path(args.cache) if args.cache else Path(args.reports) / ".judge_cache.jsonl")
    vocab = None if args.no_strict_lang else jl.strict_lang_vocab(list(rows.values()))
    res = compare(rows, ids, name_a, run_a, name_b, run_b, judge, cache, args.seed, args.workers, args.boot,
                  vocab, load_sources(csv_path, ids))
    date = args.date or dt.date.today().isoformat()
    res["verdict"] = verdict(res["stats"]["all"], name_a, name_b)
    res["meta"] = {"date": date, "csv": shown_path(csv_path), "csv_sha256": file_sha256(csv_path), "records": len(ids),
                   "seed": args.seed, "limit": args.limit, "judge_url": args.url, "judge_model": args.model,
                   "strict_lang": not args.no_strict_lang, "weights": jl.WEIGHTS, "n_boot": args.boot,
                   "runs": {name_a: run_meta(Path(path_a)), name_b: run_meta(Path(path_b))},
                   "notes": args.note or []}
    res = {k: res[k] for k in ("a", "b", "verdict", "meta", "stats", "runs", "errors", "records", "by_topic",
                               "by_subject", "items")}
    jp, mp = write_report(res, Path(args.reports), date, args.tag)
    res.pop("items")
    print(render_md(res))
    print(f"Итог: {jp}\n      {mp}\n      {items_path(jp)}")
    total = 3 * len(ids)
    n_err = sum(res["errors"].values())
    if total and n_err / total > args.max_error_share:
        print(f"ОШИБКА: у оценщика {n_err} ошибок из {total} вызовов — итогу не верить", file=sys.stderr)
        return 4
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make-set", help="выборка unseen + holdout")
    m.add_argument("--unseen", type=Path, default=UNSEEN_CSV)
    m.add_argument("--no-unseen", action="store_true")
    m.add_argument("--holdout", type=Path, default=HOLDOUT_CSV)
    m.add_argument("--holdout-n", type=int, default=60)
    m.add_argument("--seed", type=int, default=0)
    m.add_argument("--out", type=Path, required=True)

    g = sub.add_parser("gen", help="ответы одной версии на выборку")
    g.add_argument("--gguf", type=Path, required=True)
    g.add_argument("--name", required=True)
    g.add_argument("--csv", type=Path, required=True)
    g.add_argument("--dir", type=Path, required=True)
    g.add_argument("--llama-server", type=Path, default=Path(os.getenv("LLAMA_SERVER", "llama-server")))
    g.add_argument("--port", type=int, default=8082)
    g.add_argument("--ngl", type=int, default=99)
    g.add_argument("--ctx", type=int, default=2048)
    g.add_argument("--force", action="store_true")

    j = sub.add_parser("judge", help="оценка A против B и итог в reports/rubric")
    j.add_argument("--csv", required=True)
    j.add_argument("--a", required=True, help="имя=bench_results.json (база)")
    j.add_argument("--b", required=True, help="имя=bench_results.json")
    j.add_argument("--url", default=DEFAULT_URL)
    j.add_argument("--model", default="teacher")
    j.add_argument("--seed", type=int, default=0)
    j.add_argument("--limit", type=int, help="случайные N записей выборки (по seed)")
    j.add_argument("--workers", type=int, default=2)
    j.add_argument("--boot", type=int, default=2000)
    j.add_argument("--timeout", type=float, default=180.0)
    j.add_argument("--cache", help="JSONL оценок для возобновления (по умолчанию reports/rubric/.judge_cache.jsonl)")
    j.add_argument("--reports", default=str(REPORTS))
    j.add_argument("--date", help="дата в имени файла, по умолчанию сегодня")
    j.add_argument("--tag", default="", help="добавка к имени файла")
    j.add_argument("--note", action="append", help="строка в раздел «Замечания»")
    j.add_argument("--no-strict-lang", action="store_true")
    j.add_argument("--max-error-share", type=float, default=0.1)

    args = ap.parse_args(argv)
    if args.cmd == "make-set":
        src = make_set(None if args.no_unseen else args.unseen, args.holdout, args.holdout_n, args.seed, args.out)
        counts: dict[str, int] = {}
        for v in src.values():
            counts[v] = counts.get(v, 0) + 1
        print(f"{args.out}: {len(src)} записей {counts}")
        return 0
    if args.cmd == "gen":
        for p in (args.gguf, args.csv):
            if not p.exists():
                raise SystemExit(f"нет файла {p}")
        print(gen_answers(args.gguf, args.name, args.csv, args.dir, args.llama_server, args.port, args.ngl,
                          args.ctx, force=args.force))
        return 0
    return cmd_judge(args)


if __name__ == "__main__":
    raise SystemExit(main())
