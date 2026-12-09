"""Перебор настроек скорости: какие флаги llama-server и параметры промпта дают самое
быстрое среднее время ответа без потери качества.

Для каждой точки сетки скрипт поднимает llama-server (свой порт, -t, привязка к ядрам),
гоняет записи CSV через тот же Tutor, что работает в сервисе (постобработка, повторы,
бюджет времени), считает метрики как bench.run_bench и chrF к эталонам как bench.score_ref
и пишет таблицу. Сервер перезапускается только при смене серверных флагов; FEWSHOT_K и
max_tokens меняются на клиенте без перезапуска.

Сетка (списки через запятую):
  --fewshot 0,1,2          FEWSHOT_K
  --max-tokens 320,256,200 LLAMA_MAX_TOKENS (первое значение — текущее)
  --threads 4              -t
  --ctx 2048,1024          -c
  --batch 0,512/256        -b/-ub ("0" — умолчание llama-server)
  --fa auto,on,off         -fa
  --cache-reuse 0,256      --cache-reuse (0 — флаг не передаётся)
  --mlock 0,1              1 — добавить --mlock-flag (в b13075 это "-lm mmap+mlock")
  -np всегда 1, как в образе.

Режимы перебора (--plan):
  oat   (по умолчанию) базовая точка + по одному изменённому параметру; затем точка, где
        собраны лучшие значения каждого параметра (если она отличается от уже прогнанных);
  grid  полное декартово произведение (долго: считайте точки через --dry-run).

Базовая точка — первые значения списков: так сейчас запускается образ (FEWSHOT_K=0 в
Dockerfile, max_tokens 320, -c 2048, -np 1, без -b/-ub/-fa/--cache-reuse/mlock).

Выбор: минимальное среднее время среди точек, где JSON-ошибок, утечек и ошибок языка 0,
запасных ответов не больше, чем у базы, и chrF (все записи) не ниже базового − --chrf-tol
(с --strict-lang то же для ru и kk по отдельности).

--slow-cpu: 2 потока и 2 ядра (модель эмуляции amd64 на iMac и слабого CPU). Проверяется,
что среднее < 10 с, ни один ответ не дольше 30 с и не дольше бюджета TUTOR_TIME_BUDGET + 2 с
(бюджет должен давать запасной ответ, а не превышение).

--stub: без llama-server, rule-бэкенд; проверка самого скрипта (таблица, выбор, файлы).
--dry-run: только печать плана (точки и команды запуска).
--prompt-stats: длина промпта в токенах по записям CSV (токенизатор Qwen3.5 из HF-кэша
или tokenizer.json рядом с моделью), по частям: system, few-shot, запись, шаблон чата.

Примеры:
  python -m bench.speed_sweep --dry-run --llama-bin /opt/llama/llama-server --model models/model.gguf
  python -m bench.speed_sweep --llama-bin C:/llama/llama-server.exe --model models/model.gguf --limit 30
  python -m bench.speed_sweep --slow-cpu --llama-bin ... --model ... --limit 20 --max-tokens 320,256
  python -m bench.speed_sweep --stub --limit 5
  python -m bench.speed_sweep --prompt-stats

Результаты: <out-dir>/sweep.md и sweep.json (по умолчанию reports/sweep/, не коммитить).
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import platform
import shlex
import statistics
import subprocess
import sys
import time
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_PORT = 8111          # не 8081 (образ), не 8090
SLOW_THREADS = 2
LIMIT_AVG_S = 10.0           # лимит среднего времени
LIMIT_EMPTY_S = 30.0         # ответ дольше считается пустым
BUDGET_SLACK_S = 2.0         # допуск сверх TUTOR_TIME_BUDGET (постобработка, сеть)


# ---------------------------------------------------------------- точки сетки

@dataclass(frozen=True)
class Server:
    threads: int = 4
    ctx: int = 2048
    batch: str = "0"          # "0" | "B/UB" | "B"
    fa: str = "default"       # default | auto | on | off
    cache_reuse: int = 0
    mlock: bool = False

    def args(self, port: int, mlock_flag: str = "-lm mmap+mlock") -> list[str]:
        out = ["--host", "127.0.0.1", "--port", str(port), "-t", str(self.threads),
               "-c", str(self.ctx), "-np", "1", "--log-disable"]
        if self.batch not in ("", "0"):
            b, _, ub = self.batch.partition("/")
            out += ["-b", b] + (["-ub", ub] if ub else [])
        if self.fa != "default":
            out += ["-fa", self.fa]
        if self.cache_reuse > 0:
            out += ["--cache-reuse", str(self.cache_reuse)]
        if self.mlock:
            out += shlex.split(mlock_flag)
        return out

    def label(self) -> str:
        parts = [f"t{self.threads}", f"c{self.ctx}"]
        if self.batch not in ("", "0"):
            parts.append(f"b{self.batch}")
        if self.fa != "default":
            parts.append(f"fa-{self.fa}")
        if self.cache_reuse:
            parts.append(f"reuse{self.cache_reuse}")
        if self.mlock:
            parts.append("mlock")
        return " ".join(parts)


@dataclass(frozen=True)
class Client:
    fewshot_k: int = 0
    max_tokens: int = 320

    def label(self) -> str:
        return f"k{self.fewshot_k} mt{self.max_tokens}"


Point = tuple[Server, Client]

# параметр -> (где лежит, имя поля, приведение)
FACTORS = {
    "fewshot": ("client", "fewshot_k", int),
    "max_tokens": ("client", "max_tokens", int),
    "threads": ("server", "threads", int),
    "ctx": ("server", "ctx", int),
    "batch": ("server", "batch", str),
    "fa": ("server", "fa", str),
    "cache_reuse": ("server", "cache_reuse", int),
    "mlock": ("server", "mlock", lambda v: str(v).strip().lower() in ("1", "true", "on", "yes")),
}


def parse_list(text: str, cast) -> list:
    vals = [cast(v.strip()) for v in str(text).split(",") if v.strip()]
    out = []
    for v in vals:  # порядок важен: первое значение — базовое
        if v not in out:
            out.append(v)
    return out


def grid_values(args) -> dict[str, list]:
    return {name: parse_list(getattr(args, name), cast) for name, (_, _, cast) in FACTORS.items()}


def make_point(values: dict[str, object]) -> Point:
    srv = {FACTORS[k][1]: v for k, v in values.items() if FACTORS[k][0] == "server"}
    cli = {FACTORS[k][1]: v for k, v in values.items() if FACTORS[k][0] == "client"}
    return Server(**srv), Client(**cli)


def baseline(values: dict[str, list]) -> Point:
    return make_point({k: v[0] for k, v in values.items()})


def plan_oat(values: dict[str, list]) -> list[Point]:
    """База и по одному изменённому параметру."""
    base = {k: v[0] for k, v in values.items()}
    points = [make_point(base)]
    for name, vals in values.items():
        for v in vals[1:]:
            p = make_point(dict(base, **{name: v}))
            if p not in points:
                points.append(p)
    return points


def plan_grid(values: dict[str, list]) -> list[Point]:
    names = list(values)
    points = []
    for combo in itertools.product(*(values[n] for n in names)):
        p = make_point(dict(zip(names, combo)))
        if p not in points:
            points.append(p)
    return points


def group_by_server(points: list[Point]) -> list[tuple[Server, list[Client]]]:
    """Точки с одинаковыми флагами сервера — подряд, чтобы не перезапускать llama-server."""
    groups: dict[Server, list[Client]] = {}
    for srv, cli in points:
        groups.setdefault(srv, []).append(cli)
    return list(groups.items())


def point_value(point: Point, name: str):
    where, field, _ = FACTORS[name]
    return getattr(point[0] if where == "server" else point[1], field)


def combine_best(values: dict[str, list], results: list[dict], ok_ids: set[str]) -> Point | None:
    """Для каждого параметра — значение с минимальным средним временем среди годных точек
    oat-перебора (база или изменён только этот параметр). Новая точка или None."""
    base = baseline(values)
    best_vals = {}
    for name, vals in values.items():
        cands = []
        for r in results:
            if r["id"] not in ok_ids:
                continue
            p = r["_point"]
            others_base = all(point_value(p, o) == point_value(base, o) for o in values if o != name)
            if others_base:
                cands.append((r["metrics"]["latency_avg_s"], point_value(p, name)))
        best_vals[name] = min(cands)[1] if cands else vals[0]
    p = make_point(best_vals)
    return None if any(r["_point"] == p for r in results) else p


# ---------------------------------------------------------------- привязка к ядрам

def parse_cpus(spec: str) -> list[int]:
    """'0-3' -> [0,1,2,3]; '0,2,4' -> [0,2,4]; 'none' -> []."""
    spec = str(spec or "").strip().lower()
    if spec in ("", "none", "off"):
        return []
    cpus = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        cpus += list(range(int(a), int(b) + 1)) if b else [int(a)]
    return sorted(set(cpus))


def cpus_spec(cpus: list[int]) -> str:
    return ",".join(map(str, cpus))


def affinity_prefix(cpus: list[int], system: str | None = None) -> list[str]:
    """Linux: taskset перед командой. На Windows привязка ставится после запуска (set_affinity)."""
    system = system or platform.system()
    if cpus and system == "Linux":
        return ["taskset", "-c", cpus_spec(cpus)]
    return []


def win_mask(cpus: list[int]) -> int:
    return sum(1 << c for c in cpus)


def set_affinity(pid: int, cpus: list[int]) -> str:
    """Привязка уже запущенного процесса. Возвращает, как это сделано (или почему нет)."""
    if not cpus:
        return "без привязки"
    system = platform.system()
    if system == "Linux":
        os.sched_setaffinity(pid, cpus)
        return f"sched_setaffinity {cpus_spec(cpus)}"
    if system == "Windows":
        try:
            import psutil
            psutil.Process(pid).cpu_affinity(cpus)
            return f"psutil ProcessorAffinity={win_mask(cpus)}"
        except ImportError:
            cmd = f"(Get-Process -Id {pid}).ProcessorAffinity = {win_mask(cpus)}"
            subprocess.run(["powershell", "-NoProfile", "-Command", cmd], check=True)
            return f"PowerShell ProcessorAffinity={win_mask(cpus)}"
    return f"привязка на {system} не поддерживается"


# ---------------------------------------------------------------- llama-server

def server_command(llama_bin: str, model: str, srv: Server, port: int, cpus: list[int],
                   mlock_flag: str, extra: str = "", system: str | None = None) -> list[str]:
    return (affinity_prefix(cpus, system) + [llama_bin, "-m", model] + srv.args(port, mlock_flag)
            + shlex.split(extra))


def http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:  # noqa: BLE001
        return False


def start_server(cmd: list[str], port: int, cpus: list[int], wait_s: float, log_path: Path):
    if http_ok(f"http://127.0.0.1:{port}/health"):
        raise RuntimeError(f"порт {port} уже занят другим llama-server — задайте --port")
    log = log_path.open("w", encoding="utf-8")
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    how = "taskset" if cmd and cmd[0] == "taskset" else set_affinity(proc.pid, cpus)
    while time.perf_counter() - t0 < wait_s:
        if proc.poll() is not None:
            raise RuntimeError(f"llama-server завершился с кодом {proc.returncode}, лог: {log_path}")
        if http_ok(f"http://127.0.0.1:{port}/health"):
            return proc, time.perf_counter() - t0, how
        time.sleep(0.5)
    stop_server(proc)
    raise RuntimeError(f"llama-server не ответил за {wait_s:.0f} с, лог: {log_path}")


def stop_server(proc) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=15)


# ---------------------------------------------------------------- прогон одной точки

class _Recorder:
    """Обёртка над requests в LlamaCppBackend: число вызовов и timings llama-server
    (prompt_n — токены промпта, реально прочитанные без кэша; predicted_per_second — чистая генерация)."""

    def __init__(self, real):
        self.real = real
        self.calls: list[dict] = []

    def post(self, *a, **kw):
        rec: dict = {}
        self.calls.append(rec)
        resp = self.real.post(*a, **kw)
        try:
            rec.update(resp.json().get("timings") or {})
        except Exception:  # noqa: BLE001
            pass
        return resp

    def __getattr__(self, name):
        return getattr(self.real, name)


def make_tutor(cli: Client, llama_url: str | None, budget: float | None, timeout: float | None):
    """Tutor читает настройки из окружения только при создании: ставим их на время
    конструктора и возвращаем окружение как было."""
    env = {"FEWSHOT_MODE": None, "LLAMA_MAX_TOKENS": str(cli.max_tokens)}
    if llama_url:
        env["LLAMA_URL"] = llama_url
    if budget is not None:
        env["TUTOR_TIME_BUDGET"] = str(budget)
    if timeout is not None:
        env["LLAMA_TIMEOUT"] = str(timeout)
    saved = {k: os.environ.get(k) for k in env}
    from app.tutor import Tutor
    try:
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        tutor = Tutor(backend="llamacpp" if llama_url else "rule", fewshot_k=cli.fewshot_k)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    recorder = None
    if llama_url:
        recorder = _Recorder(tutor.backend.requests)
        tutor.backend.requests = recorder
    return tutor, recorder


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(q * len(s)) - 1)] if s else 0.0


def run_point(rows: list[dict], cli: Client, llama_url: str | None, counter, budget: float,
              timeout: float | None, warmup: bool) -> dict:
    from bench.run_bench import evaluate
    from bench import score_ref

    tutor, recorder = make_tutor(cli, llama_url, budget, timeout)
    if warmup and rows:
        tutor.answer(rows[0])  # первый запрос после старта сервера в статистику не входит
    per_row_calls: list[list[dict]] = []

    def call(row):
        start = len(recorder.calls) if recorder else 0
        out = tutor.answer(row)
        per_row_calls.append(recorder.calls[start:] if recorder else [])
        return out

    metrics, results = evaluate(rows, call)
    answers = {str(r["row"]["id"]): {"answer": r["answer"].to_dict() if r["answer"] else None}
               for r in results}
    scored, _ = score_ref.score_all({str(r["id"]): r for r in rows}, answers)
    summ = score_ref.summarize(scored)
    lat = [r["latency"] for r in results]
    toks = []
    for r in results:
        text = json.dumps(r["answer"].to_dict(), ensure_ascii=False) if r["answer"] else ""
        toks.append(counter(text) if counter and text else None)
    tps = [t / r["latency"] for t, r in zip(toks, results) if t and r["latency"] > 0]
    calls = [c for cs in per_row_calls for c in cs]
    prompt_n = [c["prompt_n"] for c in calls if "prompt_n" in c]
    prompt_ms = [c["prompt_ms"] for c in calls if "prompt_ms" in c]
    pred_n = [c["predicted_n"] for c in calls if "predicted_n" in c]
    gen_tps = [c["predicted_per_second"] for c in calls if c.get("predicted_per_second")]
    m = {
        "records": len(results),
        "latency_avg_s": statistics.mean(lat) if lat else 0.0,
        "latency_p95_s": pct(lat, 0.95),
        "latency_max_s": max(lat) if lat else 0.0,
        "over_budget": sum(x > budget + BUDGET_SLACK_S for x in lat),
        "over_30s": sum(x > LIMIT_EMPTY_S for x in lat),
        "tok_per_s_median": statistics.median(tps) if tps else None,
        "answer_tokens_avg": statistics.mean(t for t in toks if t) if any(toks) else None,
        "calls_per_record": (len(calls) / len(results)) if (recorder and results) else None,
        "prompt_tokens_avg": statistics.mean(prompt_n) if prompt_n else None,
        "prompt_ms_avg": statistics.mean(prompt_ms) if prompt_ms else None,
        "gen_tokens_avg": statistics.mean(pred_n) if pred_n else None,
        "gen_tok_per_s_median": statistics.median(gen_tps) if gen_tps else None,
        "json_fail": sum(not r["json_ok"] for r in results),
        "leaks": sum(r["leak"] for r in results),
        "lang_fail": sum(not r["lang_ok"] for r in results),
        "fallback": sum(r["fallback"] for r in results),
        "chrf_all": summ["all"]["score"] if summ["all"]["n"] else None,
        "chrf_ru": summ["language"].get("ru", {}).get("score"),
        "chrf_kk": summ["language"].get("kk", {}).get("score"),
    }
    m["service_avg_s"] = metrics["latency_avg_s"]
    records = [{"id": r["row"]["id"], "language": r["row"]["language"], "latency": r["latency"],
                "answer_tokens": t, "calls": len(c), "timings": c,
                "json_ok": r["json_ok"], "leak": r["leak"], "lang_ok": r["lang_ok"],
                "fallback": r["fallback"], "answer": r["answer"].to_dict() if r["answer"] else None}
               for r, t, c in zip(results, toks, per_row_calls)]
    return {"metrics": m, "records": records}


# ---------------------------------------------------------------- выбор и таблица

def acceptable(m: dict, base: dict, tol: float, strict_lang: bool = False) -> tuple[bool, str]:
    """Годится ли точка: нули по JSON/утечкам/языку, запасных не больше базы, chrF не ниже базы − tol."""
    why = []
    if m["json_fail"]:
        why.append(f"JSON {m['json_fail']}")
    if m["leaks"]:
        why.append(f"утечки {m['leaks']}")
    if m["lang_fail"]:
        why.append(f"язык {m['lang_fail']}")
    if m["fallback"] > base["fallback"]:
        why.append(f"запасных {m['fallback']} > {base['fallback']}")
    keys = ["chrf_all"] + (["chrf_ru", "chrf_kk"] if strict_lang else [])
    for k in keys:
        if m.get(k) is not None and base.get(k) is not None and m[k] < base[k] - tol:
            why.append(f"{k} {m[k]:.1f} < {base[k]:.1f}−{tol}")
    return (not why), "; ".join(why)


def pick_best(runs: list[dict], tol: float, strict_lang: bool = False) -> dict | None:
    if not runs:
        return None
    base = runs[0]["metrics"]
    for r in runs:
        r["ok"], r["why"] = acceptable(r["metrics"], base, tol, strict_lang)
    good = [r for r in runs if r["ok"]]
    return min(good, key=lambda r: r["metrics"]["latency_avg_s"]) if good else None


def gain(best: dict, base: dict) -> float:
    """Выигрыш среднего времени относительно базы, доля (0.1 = на 10 % быстрее)."""
    b = base["metrics"]["latency_avg_s"]
    return (b - best["metrics"]["latency_avg_s"]) / b if b > 0 else 0.0


def _f(v, nd=2) -> str:
    return "—" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def format_table(runs: list[dict], best: dict | None) -> str:
    head = ("| # | сервер | клиент | среднее, с | p95, с | макс, с | ток/с (ответ) | генерация ток/с | "
            "промпт ток. | промпт мс | вызовов | JSON ✗ | утечки | язык ✗ | запасные | > бюджета | > 30 с | "
            "chrF | chrF ru | chrF kk | годна |")
    lines = [head, "|---|---|---|" + "---:|" * 17 + "---|"]
    for i, r in enumerate(runs):
        m = r["metrics"]
        mark = "**лучшая**" if best is r else ("да" if r.get("ok") else f"нет: {r.get('why', '')}")
        lines.append(
            f"| {i} | {r['server']} | {r['client']} | {_f(m['latency_avg_s'])} | {_f(m['latency_p95_s'])} | "
            f"{_f(m['latency_max_s'])} | {_f(m['tok_per_s_median'], 1)} | {_f(m['gen_tok_per_s_median'], 1)} | "
            f"{_f(m['prompt_tokens_avg'], 0)} | {_f(m['prompt_ms_avg'], 0)} | {_f(m['calls_per_record'])} | "
            f"{m['json_fail']} | {m['leaks']} | {m['lang_fail']} | {m['fallback']} | {m['over_budget']} | "
            f"{m['over_30s']} | {_f(m['chrf_all'], 1)} | {_f(m['chrf_ru'], 1)} | {_f(m['chrf_kk'], 1)} | {mark} |")
    return "\n".join(lines)


def slow_verdict(m: dict) -> tuple[bool, list[str]]:
    msgs, ok = [], True
    if m["latency_avg_s"] >= LIMIT_AVG_S:
        ok = False
        msgs.append(f"среднее {m['latency_avg_s']:.2f} с ≥ {LIMIT_AVG_S:.0f} с")
    if m["over_30s"]:
        ok = False
        msgs.append(f"{m['over_30s']} ответов дольше {LIMIT_EMPTY_S:.0f} с (считаются пустыми)")
    if m["over_budget"]:
        ok = False
        msgs.append(f"{m['over_budget']} ответов дольше бюджета + {BUDGET_SLACK_S:.0f} с")
    return ok, msgs or ["среднее < 10 с, превышений бюджета и 30 с нет"]


# ---------------------------------------------------------------- длина промпта

SHORT_SYSTEM = ("Репетитор. Не называй верный ответ. Только JSON: diagnosis, hint_steps (2–4), "
                "check_question; язык записи (ru/kk).")


def compact_user_message(row: dict) -> str:
    return (f"{row['language']}/{row['subject']}\n{row['task']}\nВерно: {row['correct_answer']}\n"
            f"Ученик: {row['student_answer']}")


def load_tokenizer(spec: str | None):
    """Токенизатор Qwen3.5 только из локальных файлов: папка, tokenizer.json рядом с моделью
    или имя в HF-кэше. Модель не загружается."""
    from transformers import AutoTokenizer
    spec = spec or "Qwen/Qwen3.5-0.8B"
    return AutoTokenizer.from_pretrained(spec, local_files_only=True)


def prompt_stats(rows: list[dict], render, count, ks=(0, 1, 2)) -> dict:
    """render(messages) -> строка промпта по шаблону чата; count(text) -> число токенов.
    Длины по частям и итог для FEWSHOT_K из ks, плюс варианты урезания."""
    from app.tutor import SYSTEM_PROMPT, build_messages, load_fewshot, user_message

    def total(msgs):
        return count(render(msgs))

    out: dict = {"records": len(rows)}
    sys_tok = count(SYSTEM_PROMPT)
    user_tok = [count(user_message(r)) for r in rows]
    base_tot = [total(build_messages(r, [])) for r in rows]
    out["system_tokens"] = sys_tok
    out["user_tokens_avg"] = statistics.mean(user_tok)
    out["user_tokens_max"] = max(user_tok)
    out["template_tokens_avg"] = statistics.mean(t - sys_tok - u for t, u in zip(base_tot, user_tok))
    for k in ks:
        shots = load_fewshot(k=k)
        tots = [total(build_messages(r, shots)) for r in rows]
        out[f"k{k}"] = {"avg": statistics.mean(tots), "p95": pct(tots, 0.95), "max": max(tots),
                        "fewshot_tokens": statistics.mean(tots) - statistics.mean(base_tot)}
    short = [total([{"role": "system", "content": SHORT_SYSTEM},
                    {"role": "user", "content": user_message(r)}]) for r in rows]
    compact = [total([{"role": "system", "content": SYSTEM_PROMPT},
                      {"role": "user", "content": compact_user_message(r)}]) for r in rows]
    both = [total([{"role": "system", "content": SHORT_SYSTEM},
                   {"role": "user", "content": compact_user_message(r)}]) for r in rows]
    out["variants_k0"] = {"current": statistics.mean(base_tot), "short_system": statistics.mean(short),
                          "compact_record": statistics.mean(compact), "short_system+compact": statistics.mean(both)}
    return out


def print_prompt_stats(s: dict) -> None:
    print(f"Записей: {s['records']}")
    print(f"system: {s['system_tokens']} ток.; запись (user_message): среднее {s['user_tokens_avg']:.1f}, "
          f"макс {s['user_tokens_max']}; разметка шаблона чата: {s['template_tokens_avg']:.1f}")
    for k in (0, 1, 2):
        if f"k{k}" in s:
            v = s[f"k{k}"]
            print(f"FEWSHOT_K={k}: промпт среднее {v['avg']:.1f}, p95 {v['p95']}, макс {v['max']} "
                  f"(few-shot добавляет {v['fewshot_tokens']:.1f})")
    v = s["variants_k0"]
    print("Варианты при FEWSHOT_K=0 (среднее): " + ", ".join(f"{k} {x:.1f}" for k, x in v.items()))


# ---------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--llama-bin", default=os.getenv("LLAMA_SERVER", "llama-server"))
    ap.add_argument("--model", default=os.getenv("MODEL_PATH", str(ROOT / "models" / "model.gguf")))
    ap.add_argument("--csv", default=str(ROOT / "data" / "check.csv"))
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--affinity", default="0-3", help="ядра: 0-3, 0,2,4,6 или none")
    ap.add_argument("--plan", choices=("oat", "grid"), default="oat")
    ap.add_argument("--fewshot", default="0,1,2")
    ap.add_argument("--max-tokens", dest="max_tokens", default="320,256,200")
    ap.add_argument("--threads", default="4")
    ap.add_argument("--ctx", default="2048,1024")
    ap.add_argument("--batch", default="0,512/512,512/256")
    ap.add_argument("--fa", default="default,on,off")
    ap.add_argument("--cache-reuse", dest="cache_reuse", default="0,256")
    ap.add_argument("--mlock", default="0,1")
    ap.add_argument("--mlock-flag", default="-lm mmap+mlock",
                    help="как включить mlock в этой сборке (в b13075 нет --mlock)")
    ap.add_argument("--extra", default="", help="дополнительные флаги llama-server для всех точек")
    ap.add_argument("--budget", type=float, default=float(os.getenv("TUTOR_TIME_BUDGET", "20")))
    ap.add_argument("--llama-timeout", type=float, default=None, help="LLAMA_TIMEOUT (по умолчанию как в сервисе)")
    ap.add_argument("--chrf-tol", type=float, default=0.3)
    ap.add_argument("--noise", type=float, default=0.07,
                    help="выигрыш меньше этой доли считается шумом (разброс прогонов ±7 %%, bench/QUANT.md)")
    ap.add_argument("--strict-lang", action="store_true", help="допуск chrF и для ru, и для kk")
    ap.add_argument("--no-combo", action="store_true", help="не прогонять точку из лучших значений (oat)")
    ap.add_argument("--no-warmup", action="store_true")
    ap.add_argument("--load-wait", type=float, default=120)
    ap.add_argument("--slow-cpu", action="store_true", help="2 потока на 2 ядрах; проверка < 10 с и бюджета")
    ap.add_argument("--stub", action="store_true", help="без llama-server, rule-бэкенд")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--prompt-stats", action="store_true")
    ap.add_argument("--tokenizer", default=None, help="папка с tokenizer.json или имя в HF-кэше")
    ap.add_argument("--out-dir", default=str(ROOT / "reports" / "sweep"))
    return ap


def apply_slow_cpu(args) -> list[int]:
    """2 потока на 2 ядрах; серверные флаги — только первые значения списков (передайте
    выбранную точку: --fa on --batch 512/256 ...), клиентские списки остаются."""
    cpus = parse_cpus(args.affinity)
    args.threads = str(SLOW_THREADS)
    for name, (where, _, _) in FACTORS.items():
        if where == "server" and name != "threads":
            setattr(args, name, str(getattr(args, name)).split(",")[0])
    return cpus[:SLOW_THREADS] if cpus else []


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from bench.run_bench import load_rows
    rows = load_rows(Path(args.csv), args.limit)

    if args.prompt_stats:
        tok = load_tokenizer(args.tokenizer)

        def render(msgs):
            return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True,
                                           enable_thinking=False)
        stats = prompt_stats(rows, render, lambda t: len(tok.encode(t, add_special_tokens=False)))
        print_prompt_stats(stats)
        return 0

    cpus = apply_slow_cpu(args) if args.slow_cpu else parse_cpus(args.affinity)
    values = grid_values(args)
    points = plan_grid(values) if args.plan == "grid" else plan_oat(values)
    groups = group_by_server(points)
    out_dir = Path(args.out_dir)

    print(f"План: {len(points)} точек, {len(groups)} запусков llama-server, по {len(rows)} записей "
          f"({'rule-заглушка' if args.stub else args.model}); ядра: {cpus_spec(cpus) or 'без привязки'}"
          f"{'; режим slow-cpu' if args.slow_cpu else ''}")
    for srv, clis in groups:
        cmd = server_command(args.llama_bin, args.model, srv, args.port, cpus, args.mlock_flag, args.extra)
        print(f"  [{srv.label()}] {' '.join(shlex.quote(c) for c in cmd)}")
        for cli in clis:
            print(f"      FEWSHOT_K={cli.fewshot_k} LLAMA_MAX_TOKENS={cli.max_tokens}")
    if args.plan == "oat" and not args.no_combo:
        print("  + точка из лучших значений каждого параметра (если она новая)")
    if args.dry_run:
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    if cpus and not args.stub:
        try:
            print("Клиент:", set_affinity(os.getpid(), cpus))  # сервис в образе делит те же ядра
        except Exception as exc:  # noqa: BLE001
            print(f"Клиент без привязки: {exc}")

    runs: list[dict] = []

    def run_group(srv: Server, clis: list[Client]) -> None:
        proc, load_s, how, url, counter = None, None, "заглушка", None, None
        try:
            if not args.stub:
                cmd = server_command(args.llama_bin, args.model, srv, args.port, cpus, args.mlock_flag, args.extra)
                log = out_dir / f"llama-{len(runs):02d}.log"
                proc, load_s, how = start_server(cmd, args.port, cpus, args.load_wait, log)
                url = f"http://127.0.0.1:{args.port}"
                from bench.speed import make_counter
                counter, _ = make_counter(url, "Qwen/Qwen3.5-0.8B")
            for cli in clis:
                print(f"\n== [{srv.label()}] [{cli.label()}] загрузка {_f(load_s)} с, {how}", flush=True)
                res = run_point(rows, cli, url, counter, args.budget, args.llama_timeout,
                                warmup=not args.no_warmup and not args.stub)
                m = res["metrics"]
                print(f"   среднее {m['latency_avg_s']:.2f} с, p95 {m['latency_p95_s']:.2f} с, "
                      f"chrF {_f(m['chrf_all'], 1)}, JSON✗ {m['json_fail']}, утечки {m['leaks']}, "
                      f"язык✗ {m['lang_fail']}, запасные {m['fallback']}", flush=True)
                runs.append({"id": f"{srv.label()} | {cli.label()}", "server": srv.label(),
                             "client": cli.label(), "server_cfg": asdict(srv), "client_cfg": asdict(cli),
                             "load_s": load_s, "affinity": how, "_point": (srv, cli), **res})
        finally:
            stop_server(proc)

    for srv, clis in groups:
        run_group(srv, clis)
    best = pick_best(runs, args.chrf_tol, args.strict_lang)
    if args.plan == "oat" and not args.no_combo and runs:
        combo = combine_best(values, runs, {r["id"] for r in runs if r["ok"]})
        if combo is not None:
            run_group(combo[0], [combo[1]])
            best = pick_best(runs, args.chrf_tol, args.strict_lang)

    table = format_table(runs, best)
    lines = [f"# Перебор настроек: {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"Модель: `{'rule-заглушка' if args.stub else args.model}`, записей: {len(rows)} из `{args.csv}`, "
             f"ядра: {cpus_spec(cpus) or 'без привязки'}, бюджет {args.budget:.0f} с"
             f"{', режим slow-cpu (2 потока)' if args.slow_cpu else ''}.", "",
             "Строка 0 — база. Годна: JSON/утечки/язык = 0, запасных не больше базы, "
             f"chrF ≥ база − {args.chrf_tol}.", "", table, ""]
    if best is not None:
        g = gain(best, runs[0])
        lines.append(f"**Лучшая:** `{best['server']}` + `{best['client']}` — среднее "
                     f"{best['metrics']['latency_avg_s']:.2f} с (база {runs[0]['metrics']['latency_avg_s']:.2f} с, "
                     f"выигрыш {g:.1%}).")
        if best is not runs[0] and g < args.noise:
            lines.append(f"Выигрыш меньше порога шума {args.noise:.0%} — это не доказанное ускорение: "
                         "повторите базу и эту точку ещё раз, прежде чем менять умолчания.")
    else:
        lines.append("**Годных точек нет** (даже база не прошла нули) — смотрите столбец «годна».")
    if args.slow_cpu:
        for r in runs:
            ok, msgs = slow_verdict(r["metrics"])
            lines.append(f"- slow-cpu `{r['id']}`: {'ОК' if ok else 'НЕ ОК'} — {'; '.join(msgs)}")
    text = "\n".join(lines) + "\n"
    (out_dir / "sweep.md").write_text(text, encoding="utf-8")
    dump = [{k: v for k, v in r.items() if k != "_point"} for r in runs]
    (out_dir / "sweep.json").write_text(json.dumps({"args": vars(args), "runs": dump,
                                                    "best": best["id"] if best else None},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + text)
    print(f"Сохранено: {out_dir / 'sweep.md'}, {out_dir / 'sweep.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
