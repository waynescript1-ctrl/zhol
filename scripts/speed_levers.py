"""Замер одного «рычага» скорости: llama-server (CPU) + тот же запрос, что делает сервис.

Для каждой записи data/check.csv берётся запрос `LlamaCppBackend.generate` из app/tutor.py
(системный промпт, JSON-схема, температура 0, без рассуждений), считается время ответа
llama-server и число токенов ответа токенизатором Qwen3.5 (как в bench/speed.py).
Каждый повтор запускает llama-server заново и делает прогрев двумя короткими запросами,
как docker/entrypoint.sh, чтобы кэш промпта не помогал повторам.

  python scripts/speed_levers.py --llama-bin <llama-server> --model m.gguf --label base \
      --repeats 3 --limit 30 --out reports/levers/base.json [--extra "-b 512 -ub 256"] \
      [--threads 4] [--port 8098]

Сравнение ответов с эталонным прогоном: --ref reports/levers/base.json (побайтно, по повторам).
Сервер сам не трогает чужие процессы: останавливается только запущенный здесь процесс.
Отчёты не коммитятся (reports/ в .gitignore или вручную).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shlex
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIELDS = ("id", "subject", "language", "task", "correct_answer", "student_answer")


def http_json(url: str, payload: dict | None, timeout: float):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def start_server(args, extra: list[str]) -> subprocess.Popen:
    cmd = [args.llama_bin, "-m", args.model, "--host", "127.0.0.1", "--port", str(args.port),
           "-ngl", "0", "-t", str(args.threads), "-c", "2048", "-np", "1",
           "--cache-ram", "256", "--log-disable", *extra]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < 90:
        if proc.poll() is not None:
            raise RuntimeError(f"llama-server завершился с кодом {proc.returncode}: {' '.join(cmd)}")
        try:
            if http_json(f"http://127.0.0.1:{args.port}/health", None, 2).get("status") == "ok":
                return proc
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("llama-server не поднялся за 90 с")


def stop_server(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(15)
    except subprocess.TimeoutExpired:
        proc.kill()


def warmup(port: int) -> None:
    for text in ("Сколько будет 2+3?", "2+3 неше болады?"):
        http_json(f"http://127.0.0.1:{port}/v1/chat/completions",
                  {"messages": [{"role": "user", "content": text}], "max_tokens": 8,
                   "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}, 30)


def make_checker():
    from app.leak import is_same_answer, leaks_answer
    from app.tutor import parse_answer
    kz = set("әғқңөұүһі")

    def check(row: dict, raw: str) -> dict:
        parsed = parse_answer(raw)
        ok = parsed is not None and bool(parsed.diagnosis) and bool(parsed.hint_steps)
        if not ok:
            return {"json": False, "leak": False, "lang": False}
        text = parsed.text()
        leak = (not is_same_answer(row["student_answer"], row["correct_answer"])
                and leaks_answer(text, row["correct_answer"], row["task"]))
        lang = any(c in kz for c in text.lower()) == (row["language"] == "kk")
        return {"json": True, "leak": bool(leak), "lang": bool(lang)}
    return check


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llama-bin", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", default="run")
    ap.add_argument("--extra", default="", help="доп. флаги llama-server одной строкой")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--port", type=int, default=8098)
    ap.add_argument("--csv", default=str(ROOT / "data" / "check.csv"))
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=320)
    ap.add_argument("--ref", default=None, help="JSON прежнего прогона для побайтного сравнения")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    os.environ["LLAMA_URL"] = f"http://127.0.0.1:{args.port}"
    os.environ["LLAMA_MAX_TOKENS"] = str(args.max_tokens)
    from app.tutor import LlamaCppBackend
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained("Qwen/Qwen3.5-0.8B")
    backend = LlamaCppBackend()
    check = make_checker()
    rows = list(csv.DictReader(open(args.csv, encoding="utf-8")))[: args.limit]
    extra = shlex.split(args.extra)
    ref = json.loads(Path(args.ref).read_text(encoding="utf-8")) if args.ref else None

    result = {"label": args.label, "model": args.model, "extra": args.extra,
              "threads": args.threads, "size": os.path.getsize(args.model), "repeats": []}
    for rep in range(args.repeats):
        proc = start_server(args, extra)
        try:
            warmup(args.port)
            recs = []
            for row in rows:
                t0 = time.perf_counter()
                text = backend.generate({k: row[k] for k in FIELDS}, [], timeout=60)
                dt = time.perf_counter() - t0
                n = len(tok.encode(text, add_special_tokens=False))
                recs.append({"id": row["id"], "text": text, "t": dt, "tok": n, "tps": n / dt,
                             **check(row, text)})
        finally:
            stop_server(proc)
        same = None
        if ref:
            r0 = ref["repeats"][0]["records"]
            same = sum(a["text"] == b["text"] for a, b in zip(recs, r0))
        result["repeats"].append({
            "tps_median": statistics.median(r["tps"] for r in recs),
            "t_median": statistics.median(r["t"] for r in recs),
            "t_mean": statistics.mean(r["t"] for r in recs),
            "json": sum(r["json"] for r in recs), "leak": sum(r["leak"] for r in recs),
            "lang": sum(r["lang"] for r in recs), "same_as_ref": same, "n": len(recs),
            "records": recs})
        r = result["repeats"][-1]
        print(f"[{args.label}] повтор {rep + 1}: ток/с {r['tps_median']:.2f}, время {r['t_median']:.2f} с, "
              f"JSON {r['json']}/{r['n']}, утечек {r['leak']}, язык {r['lang']}/{r['n']}, "
              f"совпало с эталоном {same}", flush=True)
    result["tps_median"] = statistics.median(r["tps_median"] for r in result["repeats"])
    result["t_median"] = statistics.median(r["t_median"] for r in result["repeats"])
    print(f"[{args.label}] итог: ток/с {result['tps_median']:.2f}, время {result['t_median']:.2f} с, "
          f"размер {result['size']}", flush=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
