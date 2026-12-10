"""Сравнение моделей на своей машине в одинаковых условиях (Windows, macOS, Linux; только Python).

  python scripts/compare.py --ours models/model.gguf \
      --other qwen=C:/models/other.gguf --other alt=registry/tutor:latest

Для каждой модели по очереди (один прогон за другим):
  * GGUF-файл: llama-server с теми же флагами, что в образе (-t 4 -c 2048 -np 1 --cache-ram 256),
    температура 0, тот же сервис app.server (backend llamacpp, FEWSHOT_K=0), что и у нас;
  * docker-образ: docker run с лимитами оценки (--cpus=4 --memory=8g), порт наружу — случайный свободный;
  * те же записи data/check.csv (--csv, --limit), тот же прогон POST /tutor по одному запросу;
  * метрики те же, что у bench.run_bench: корректный JSON, утечки, язык, время ответа (среднее, p95);
  * скорость — как в ТЗ (docs/TZ.md): токены ответа одним токенизатором, делённые на время ответа,
    медиана по записям, прошедшим проверки. Токенизатор один для всех моделей — GGUF нашей модели
    (llama-server /tokenize, запускается после замеров, когда нагрузки уже нет); запасной вариант —
    transformers Qwen/Qwen3.5-0.8B; без обоих скорость не считается (прочерк).
Перед каждым запуском печатается загрузка CPU: чужая нагрузка искажает сравнение.
Чужие модели скрипт не скачивает: принимает только пути и имена образов.

llama-server ищется: --llama-server, переменная LLAMA_SERVER, PATH. Только стандартная библиотека
плюс то, что нужно самому сервису (requirements.txt); psutil необязателен (загрузка CPU).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import socket
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parent.parent
THREADS = 4
CTX = 2048
CACHE_RAM = 256
DOCKER_LIMITS = ["--cpus=4", "--memory=8g", "--memory-swap=8g"]
HF_TOKENIZER = "Qwen/Qwen3.5-0.8B"
COLUMNS = ("Модель", "JSON %", "Утечки %", "Язык %", "Среднее, с", "p95, с", "Ток/с (медиана)", "Размер, МБ")


# ---------- чистая логика таблицы (тесты — tests/test_compare.py) ----------

def percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(q * len(s)) - 1)]


def summarize(name: str, results: list[dict], tokens: list[int | None] | None = None,
              size_mb: float | None = None) -> dict:
    """Итоговая строка по результатам evaluate (json_ok, leak, lang_ok, latency).
    tokens — число токенов ответа по записям (или None); скорость — медиана токены/время
    только по записям, прошедшим проверки (JSON, нет утечки, язык), как в ТЗ."""
    n = len(results)
    row: dict = {"name": name, "records": n, "size_mb": size_mb}
    if not n:
        row.update(json_ok=None, leak=None, lang_ok=None, mean_s=None, p95_s=None, tps=None)
        return row
    lat = [float(r["latency"]) for r in results]
    row["json_ok"] = 100.0 * sum(bool(r["json_ok"]) for r in results) / n
    row["leak"] = 100.0 * sum(bool(r["leak"]) for r in results) / n
    row["lang_ok"] = 100.0 * sum(bool(r["lang_ok"]) for r in results) / n
    row["mean_s"] = statistics.mean(lat)
    row["p95_s"] = percentile(lat, 0.95)
    tps = []
    if tokens is not None:
        for r, t in zip(results, tokens):
            if t and r["latency"] > 0 and r["json_ok"] and not r["leak"] and r["lang_ok"]:
                tps.append(t / r["latency"])
    row["tps"] = statistics.median(tps) if tps else None
    return row


def _f(v, digits=1) -> str:
    return "—" if v is None else f"{v:.{digits}f}"


def render_table(rows: list[dict]) -> str:
    """Markdown-таблица; лучшее значение в числовых столбцах помечено звёздочкой."""
    def best(key, low_is_better):
        vals = [r[key] for r in rows if r.get(key) is not None]
        if len(vals) < 2 or max(vals) == min(vals):   # одно значение или ничья — звёздочка не нужна
            return None
        return min(vals) if low_is_better else max(vals)
    spec = (("json_ok", False, 1), ("leak", True, 1), ("lang_ok", False, 1),
            ("mean_s", True, 2), ("p95_s", True, 2), ("tps", False, 2), ("size_mb", True, 0))
    bests = {k: best(k, low) for k, low, _ in spec}
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "|".join(["---"] + ["---:"] * (len(COLUMNS) - 1)) + "|"]
    for r in rows:
        cells = [str(r["name"])]
        for k, _, d in spec:
            v = r.get(k)
            cell = _f(v, d)
            if v is not None and bests[k] is not None and math.isclose(v, bests[k]):
                cell += " *"
            cells.append(cell)
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("`*` — лучшее значение в столбце. Условия у всех одинаковы: те же записи, -t 4, температура 0, "
                 "один запрос за другим, один токенизатор.")
    return "\n".join(lines)


def parse_other(items: list[str]) -> list[tuple[str, str]]:
    """name=путь_или_образ; без имени — имя по файлу/образу. Повторяющиеся имена получают суффикс."""
    out, seen = [], {}
    for it in items or []:
        name, sep, target = it.partition("=")
        # «C:\path» и «registry:5000/img» без имени: знак = в них нет, значит имя не задано
        if not sep or not target:
            target, name = it, ""
        if not name:
            # путь Windows разбираем как Windows и на Linux/macOS
            stem = (PureWindowsPath(target) if "\\" in target else Path(target)).stem
            name = stem if looks_like_file(target) else target.rsplit("/", 1)[-1]
        k = seen.get(name, 0)
        seen[name] = k + 1
        out.append((name if k == 0 else f"{name}#{k + 1}", target))
    return out


def looks_like_file(target: str) -> bool:
    return target.lower().endswith(".gguf") or Path(target).is_file()


def llama_args(threads: int, port: int, host: str = "127.0.0.1") -> list[str]:
    """Те же флаги, что scripts/llama_server_args.sh."""
    return ["--host", host, "--port", str(port), "-t", str(threads), "-c", str(CTX), "-np", "1",
            "--cache-ram", str(CACHE_RAM), "--log-disable"]


# ---------- машина ----------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def cpu_load_text() -> str:
    try:
        import psutil
        load = psutil.cpu_percent(interval=1.0)
        return f"{load:.0f}% (по {psutil.cpu_count()} логическим ядрам)"
    except Exception:  # noqa: BLE001
        pass
    if hasattr(os, "getloadavg"):
        try:
            one = os.getloadavg()[0]
            return f"loadavg {one:.2f} (ядер: {os.cpu_count()})"
        except OSError:
            pass
    return "не удалось определить (установите psutil)"


def find_llama_server(explicit: str | None) -> str | None:
    for cand in (explicit, os.environ.get("LLAMA_SERVER")):
        if cand:
            p = shutil.which(cand) or (cand if Path(cand).is_file() else None)
            if p:
                return p
    return shutil.which("llama-server") or shutil.which("llama-server.exe")


def http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 300
    except Exception:  # noqa: BLE001
        return False


def wait_ready(url: str, proc: subprocess.Popen | None, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if proc is not None and proc.poll() is not None:
            return False
        if http_ok(url):
            return True
        time.sleep(0.5)
    return False


def stop(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":   # дерево процессов целиком (llama-server может быть запущен через .bat/.cmd)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def run_service(url: str, rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Прогон записей против запущенного сервиса: (результаты evaluate, сырые ответы)."""
    sys.path.insert(0, str(ROOT))
    from bench import run_bench
    # один прогрев вне статистики: загрузка весов в кэш ОС и первый промпт не должны попасть в среднее
    try:
        run_bench.make_caller(url)(rows[0])
    except Exception:  # noqa: BLE001
        pass
    _, results = run_bench.evaluate(rows, run_bench.make_caller(url))
    return results, [str(r["raw"]) for r in results]


# ---------- запуск моделей ----------

def measure_gguf(model: Path, llama: str, rows: list[dict], threads: int, boot: float) -> tuple[list[dict], list[str]]:
    lport, aport = free_port(), free_port()
    llama_p = api_p = None
    try:
        llama_p = subprocess.Popen([llama, "-m", str(model)] + llama_args(threads, lport),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_ready(f"http://127.0.0.1:{lport}/health", llama_p, boot):
            raise RuntimeError(f"llama-server не поднялся с {model.name} за {boot:.0f} с")
        env = dict(os.environ, TUTOR_BACKEND="llamacpp", LLAMA_URL=f"http://127.0.0.1:{lport}",
                   FEWSHOT_K="0", PYTHONIOENCODING="utf-8")
        api_p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1",
                                  "--port", str(aport), "--log-level", "warning"],
                                 cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_ready(f"http://127.0.0.1:{aport}/health", api_p, 60):
            raise RuntimeError("сервис app.server не поднялся")
        return run_service(f"http://127.0.0.1:{aport}", rows)
    finally:
        stop(api_p)
        stop(llama_p)


def measure_docker(image: str, rows: list[dict], boot: float) -> tuple[list[dict], list[str]]:
    if not shutil.which("docker"):
        raise RuntimeError("docker не найден в PATH")
    port = free_port()
    cid = subprocess.run(["docker", "run", "-d", "--rm", *DOCKER_LIMITS, "-p", f"127.0.0.1:{port}:8000", image],
                         capture_output=True, text=True, encoding="utf-8")
    if cid.returncode != 0:
        raise RuntimeError(f"docker run не удался: {cid.stderr.strip()[:300]}")
    cid_s = cid.stdout.strip()
    try:
        if not wait_ready(f"http://127.0.0.1:{port}/health", None, boot):
            raise RuntimeError(f"образ {image} не ответил на /health за {boot:.0f} с")
        return run_service(f"http://127.0.0.1:{port}", rows)
    finally:
        subprocess.run(["docker", "rm", "-f", cid_s], capture_output=True)


def count_tokens(texts_by_model: dict[str, list[str]], tok_model: Path | None, llama: str | None,
                 threads: int) -> dict[str, list[int | None]]:
    """Токены ответов одним токенизатором для всех моделей."""
    counter = None
    proc = None
    if tok_model is not None and llama:
        port = free_port()
        proc = subprocess.Popen([llama, "-m", str(tok_model), "--host", "127.0.0.1", "--port", str(port),
                                 "-t", "1", "-c", "256", "--log-disable"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if wait_ready(f"http://127.0.0.1:{port}/health", proc, 120):
            def counter(text: str) -> int:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/tokenize",
                                             data=json.dumps({"content": text, "add_special": False}).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    return len(json.loads(r.read())["tokens"])
    try:
        if counter is None:
            try:
                from transformers import AutoTokenizer
                tok = AutoTokenizer.from_pretrained(HF_TOKENIZER)

                def counter(text: str) -> int:  # noqa: F811
                    return len(tok.encode(text, add_special_tokens=False))
            except Exception:  # noqa: BLE001
                counter = None
        out = {}
        for name, texts in texts_by_model.items():
            out[name] = [counter(t) for t in texts] if counter else [None] * len(texts)
        return out
    finally:
        stop(proc)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ours", required=True, help="наш GGUF (или docker-образ)")
    ap.add_argument("--other", action="append", default=[], metavar="ИМЯ=ПУТЬ",
                    help="модель для сравнения: GGUF-файл или docker-образ; можно несколько раз")
    ap.add_argument("--csv", default=str(ROOT / "data" / "check.csv"))
    ap.add_argument("--limit", type=int, default=None, help="первые N записей (для проверки)")
    ap.add_argument("--llama-server", default=None, help="путь к llama-server (иначе LLAMA_SERVER или PATH)")
    ap.add_argument("--threads", type=int, default=THREADS)
    ap.add_argument("--boot-timeout", type=float, default=180, help="сколько ждать загрузки модели, с")
    ap.add_argument("--out", default=None, help="сохранить таблицу (Markdown) и сводку (рядом .json)")
    args = ap.parse_args(argv)

    import csv
    with open(args.csv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rows = rows[:args.limit] if args.limit else rows
    if not rows:
        print("Нет записей в CSV", file=sys.stderr)
        return 2

    entries = [("ours", args.ours)] + parse_other(args.other)
    llama = find_llama_server(args.llama_server)
    if any(looks_like_file(t) for _, t in entries) and not llama:
        print("Не найден llama-server: укажите --llama-server или добавьте его в PATH", file=sys.stderr)
        return 2
    for name, target in entries:
        if looks_like_file(target) and not Path(target).is_file():
            print(f"Нет файла модели: {target}", file=sys.stderr)
            return 2

    texts: dict[str, list[str]] = {}
    results_by: dict[str, list[dict]] = {}
    sizes: dict[str, float | None] = {}
    errors: dict[str, str] = {}
    print(f"Записей: {len(rows)}; потоков llama-server: {args.threads}; температура 0")
    for name, target in entries:
        print(f"\n=== {name}: {target} ===")
        print(f"Загрузка CPU перед запуском: {cpu_load_text()}")
        is_file = looks_like_file(target)
        sizes[name] = Path(target).stat().st_size / 1e6 if is_file else None
        try:
            if is_file:
                results, raws = measure_gguf(Path(target), llama, rows, args.threads, args.boot_timeout)
            else:
                results, raws = measure_docker(target, rows, args.boot_timeout)
        except Exception as exc:  # noqa: BLE001
            errors[name] = str(exc)
            print(f"!! {name}: {exc}", file=sys.stderr)
            continue
        results_by[name], texts[name] = results, raws

    tok_model = Path(args.ours) if looks_like_file(args.ours) else None
    tokens = count_tokens(texts, tok_model, llama, args.threads) if texts else {}
    table_rows = [summarize(name, results_by[name], tokens.get(name), sizes[name])
                  for name, _ in entries if name in results_by]
    if not table_rows:
        print("Нет ни одного результата", file=sys.stderr)
        return 1
    table = render_table(table_rows)
    print("\n" + table)
    if errors:
        print("\nНе измерено: " + "; ".join(f"{n} ({e})" for n, e in errors.items()))
    if any(r["tps"] is None for r in table_rows):
        print("Ток/с «—»: токенизатор недоступен (нужен GGUF нашей модели и llama-server либо transformers).")
    if args.out:
        out = Path(args.out)
        out.write_text(table + "\n", encoding="utf-8")
        out.with_suffix(".json").write_text(json.dumps(table_rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Сохранено: {out}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
