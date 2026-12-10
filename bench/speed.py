"""Скорость сервиса в токенах в секунду — так же, как её считает официальная проверка.

Для каждой записи CSV: POST /tutor, время ответа сервиса (от отправки запроса до
получения тела), число токенов ответа токенизатором Qwen3.5. Скорость записи =
токены / время; итог — медиана по записям. Отдельно считается медиана только по
записям, прошедшим базовые проверки (корректный JSON, нет утечки ответа, язык записи),
если модули app/ доступны.

Токены считаются по JSON-строке ответа (как её вернул сервис):
  1) эндпоинт /tokenize llama-server (--llama-url, по умолчанию http://127.0.0.1:8081);
  2) запасной вариант — transformers AutoTokenizer("Qwen/Qwen3.5-0.8B"), если установлен;
  3) иначе токены не считаются, выводится только время.

Дополнительно:
  --parallel N  N одновременных запросов: медиана ток/с на запрос, общая пропускная способность
                (токенов всего / длительность прогона), p95 времени ответа. Без флага (N=1)
                метрика прежняя — запросы идут по одному.
  --cold        перед прогоном: GET /health, затем первый запрос отдельно (время до первого
                ответа). Этот запрос в основную статистику не входит.

Только стандартная библиотека — скрипт можно запускать внутри контейнера.

Локально (сервис и llama-server уже запущены):
  python -m bench.speed --url http://localhost:8000 --llama-url http://127.0.0.1:8081 --limit 20

Внутри Docker-контейнера (llama-server слушает 127.0.0.1:8081 только внутри):
  docker cp bench/speed.py <container>:/tmp/speed.py
  docker cp data/check.csv <container>:/tmp/check.csv
  docker exec -w /srv/tutor <container> python3 /tmp/speed.py --csv /tmp/check.csv --json /tmp/speed.json
  docker cp <container>:/tmp/speed.json reports/speed.json
Рабочий каталог /srv/tutor нужен, чтобы подхватились проверки из app/ (без него —
скорость считается по всем записям). Запуск внутри контейнера добавляет к нагрузке
только сам скрипт; время ответа меряется по запросам к http://localhost:8000.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import sys
import threading
import time
import concurrent.futures
import urllib.error
import urllib.request
from pathlib import Path

FIELDS = ("id", "subject", "language", "task", "correct_answer", "student_answer")


LAST_HEADERS = threading.local()


def post_json(url: str, payload: dict, timeout: float) -> tuple[bytes, float]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        LAST_HEADERS.value = dict(resp.headers.items())
    return body, time.perf_counter() - start


def make_counter(llama_url: str | None, hf_name: str):
    """Возвращает (функция подсчёта токенов, название способа) или (None, причина)."""
    if llama_url:
        url = llama_url.rstrip("/") + "/tokenize"
        try:
            body, _ = post_json(url, {"content": "проверка"}, 10)
            json.loads(body)["tokens"]

            def count_llama(text: str) -> int:
                b, _ = post_json(url, {"content": text, "add_special": False}, 30)
                return len(json.loads(b)["tokens"])
            return count_llama, f"llama-server {url}"
        except Exception as exc:  # noqa: BLE001
            reason = f"/tokenize недоступен ({exc})"
    else:
        reason = "--llama-url не задан"
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(hf_name)

        def count_hf(text: str) -> int:
            return len(tok.encode(text, add_special_tokens=False))
        return count_hf, f"transformers {hf_name} ({reason})"
    except Exception as exc:  # noqa: BLE001
        return None, f"{reason}; transformers: {exc}"


def make_checker():
    """Базовые проверки из bench.run_bench, если доступны модули app/."""
    try:
        sys.path.insert(0, os.getcwd())
        from app.leak import is_same_answer, leaks_answer
        from app.tutor import parse_answer
    except Exception:  # noqa: BLE001
        return None
    kz = set("әғқңөұүһі")

    def check(row: dict, raw: str) -> bool:
        parsed = parse_answer(raw)
        if parsed is None or not parsed.diagnosis or not parsed.hint_steps:
            return False
        text = parsed.text()
        if not is_same_answer(row["student_answer"], row["correct_answer"]) and \
                leaks_answer(text, row["correct_answer"], row["task"]):
            return False
        return any(c in kz for c in text.lower()) == (row["language"] == "kk")
    return check


def get_ok(url: str, timeout: float) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:  # noqa: BLE001
        return False


def measure(row: dict, tutor_url: str, timeout: float, counter, checker) -> dict:
    """Один запрос к /tutor -> запись с временем, токенами и проверкой."""
    payload = {k: row[k] for k in FIELDS}
    LAST_HEADERS.value = {}
    try:
        body, elapsed = post_json(tutor_url, payload, timeout)
        raw = json.dumps(json.loads(body), ensure_ascii=False)
        err = None
    except Exception as exc:  # noqa: BLE001
        raw, elapsed, err = "", None, str(exc)
    headers = {k.lower(): v for k, v in (getattr(LAST_HEADERS, "value", None) or {}).items()}
    # X-Tutor-Fallback: 1 — шаблонный ответ без модели: по условиям он не идёт в замер скорости
    rec = {"id": row["id"], "language": row["language"], "latency_s": elapsed,
           "chars": len(raw), "error": err, "fallback": headers.get("x-tutor-fallback") == "1",
           "source": headers.get("x-tutor-source")}
    if err is None:
        if counter:
            rec["tokens"] = counter(raw)
            rec["tok_per_s"] = rec["tokens"] / elapsed if elapsed > 0 else None
        rec["passed"] = checker(row, raw) if checker else None
    return rec


def run_requests(rows: list[dict], tutor_url: str, timeout: float, counter, checker,
                 parallel: int = 1) -> tuple[list[dict], float]:
    """Прогон всех записей; parallel>1 — пул потоков. Возвращает (записи по порядку, длительность)."""
    start = time.perf_counter()
    recs: list[dict] = []
    if parallel <= 1:
        for i, row in enumerate(rows, 1):
            recs.append(measure(row, tutor_url, timeout, counter, checker))
            if i % 10 == 0 or i == len(rows):
                print(f"  ...{i}/{len(rows)}", flush=True)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
            futs = [pool.submit(measure, row, tutor_url, timeout, counter, checker) for row in rows]
            for i, fut in enumerate(futs, 1):
                recs.append(fut.result())
                if i % 10 == 0 or i == len(rows):
                    print(f"  ...{i}/{len(rows)}", flush=True)
    return recs, time.perf_counter() - start


def throughput(recs: list[dict], wall_s: float) -> dict:
    """Общая пропускная способность по успешным записям за длительность прогона."""
    ok = [r for r in recs if r["error"] is None]
    out = {"wall_s": wall_s, "requests_per_s": len(ok) / wall_s if wall_s > 0 else None}
    if ok and all("tokens" in r for r in ok):
        out["tokens_total"] = sum(r["tokens"] for r in ok)
        out["tok_per_s_total"] = out["tokens_total"] / wall_s if wall_s > 0 else None
    return out


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(q * len(s)) - 1)]


def summarize(recs: list[dict]) -> dict:
    if not recs:
        return {"records": 0}
    lat = [r["latency_s"] for r in recs]
    out = {"records": len(recs),
           "latency_median_s": statistics.median(lat),
           "latency_avg_s": statistics.mean(lat),
           "latency_p95_s": pct(lat, 0.95)}
    tps = [r["tok_per_s"] for r in recs if r.get("tok_per_s") is not None]
    if tps:
        out.update({"tok_per_s_median": statistics.median(tps),
                    "tok_per_s_avg": statistics.mean(tps),
                    "tokens_avg": statistics.mean(r["tokens"] for r in recs)})
    return out


def fmt(name: str, s: dict) -> str:
    if not s.get("records"):
        return f"{name:<12} записей 0"
    line = (f"{name:<12} n={s['records']:<4} время: медиана {s['latency_median_s']:.2f} с, "
            f"среднее {s['latency_avg_s']:.2f} с, p95 {s['latency_p95_s']:.2f} с")
    if "tok_per_s_median" in s:
        line += (f" | ток/с: медиана {s['tok_per_s_median']:.2f}, среднее {s['tok_per_s_avg']:.2f}"
                 f" | токенов в ответе {s['tokens_avg']:.1f}")
    return line


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", default="data/check.csv")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--llama-url", default="http://127.0.0.1:8081",
                    help="llama-server для /tokenize; пустая строка — сразу transformers")
    ap.add_argument("--hf-tokenizer", default="Qwen/Qwen3.5-0.8B")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--parallel", type=int, default=1,
                    help="число одновременных запросов (по умолчанию 1 — по одному, как раньше)")
    ap.add_argument("--cold", action="store_true",
                    help="замерить первый запрос после /health отдельно (в статистику не входит)")
    ap.add_argument("--json", default=None, help="сохранить сводку и записи в файл")
    args = ap.parse_args()
    args.parallel = max(1, args.parallel)

    with Path(args.csv).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows = rows[:args.limit] if args.limit else rows

    counter, how = make_counter(args.llama_url or None, args.hf_tokenizer)
    print(f"Токенизатор: {how}" if counter else f"!! Токены НЕ считаются: {how}")
    checker = make_checker()
    if checker is None:
        print("Проверки app/ недоступны — фильтр «прошли проверки» не применяется")

    base = args.url.rstrip("/")
    tutor_url = base + "/tutor"

    cold = None
    if args.cold and rows:
        health = get_ok(base + "/health", args.timeout)
        cold = measure(rows[0], tutor_url, args.timeout, counter, checker)
        cold["health_ok"] = health
        if cold["error"] is None:
            print(f"Холодный старт: /health {'ok' if health else 'недоступен'}, "
                  f"первый запрос {cold['latency_s']:.2f} с")
        else:
            print(f"Холодный старт: первый запрос не удался ({cold['error']})")

    recs, wall = run_requests(rows, tutor_url, args.timeout, counter, checker, args.parallel)

    ok = [r for r in recs if r["error"] is None]
    summary = {"tokenizer": how if counter else None, "url": args.url,
               "errors": len(recs) - len(ok), "all": summarize(ok)}
    if checker:
        summary["passed"] = summarize([r for r in ok if r["passed"]])
    # Официальная скорость — медиана только по засчитанным ответам модели (без X-Tutor-Fallback)
    model = [r for r in ok if not r.get("fallback") and (r.get("passed") is not False)]
    summary["model"] = summarize(model)
    summary["fallback_share"] = (len(ok) - len([r for r in ok if not r.get("fallback")])) / len(ok) if ok else None
    if cold is not None:
        summary["cold"] = {k: cold.get(k) for k in ("health_ok", "latency_s", "tokens", "error")}
    if args.parallel > 1:
        summary["parallel"] = {"n": args.parallel, **throughput(recs, wall)}
    for lang in sorted({r["language"] for r in ok}):
        summary[f"lang_{lang}"] = summarize([r for r in ok if r["language"] == lang])

    print("\n=== СКОРОСТЬ ===")
    print(f"Ошибок запроса: {summary['errors']} из {len(recs)}")
    if summary.get("fallback_share") is not None:
        print(f"Шаблонных ответов (X-Tutor-Fallback, в скорость не идут): {summary['fallback_share']:.0%}")
    for key, s in summary.items():
        if isinstance(s, dict) and key not in ("cold", "parallel"):
            name = {"all": "все", "passed": "прошли пров.", "model": "ответы модели"}.get(
                key, key.replace("lang_", "язык "))
            print(fmt(name, s))

    if "cold" in summary:
        c = summary["cold"]
        if c["error"] is None and summary["all"].get("records"):
            print(f"Холодный старт: время до первого ответа {c['latency_s']:.2f} с "
                  f"(медиана по прогону {summary['all']['latency_median_s']:.2f} с)")
    if "parallel" in summary:
        p = summary["parallel"]
        line = (f"Параллельно N={p['n']}: длительность {p['wall_s']:.1f} с, "
                f"{p['requests_per_s']:.2f} запросов/с")
        if "tok_per_s_total" in p:
            line += f", общая пропускная способность {p['tok_per_s_total']:.2f} ток/с"
        s_all = summary["all"]
        if "tok_per_s_median" in s_all:
            line += f", медиана ток/с на запрос {s_all['tok_per_s_median']:.2f}"
        if s_all.get("records"):
            line += f", p95 времени {s_all['latency_p95_s']:.2f} с"
        print(line)

    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "records": recs},
                                              ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Сохранено: {args.json}")


if __name__ == "__main__":
    main()
