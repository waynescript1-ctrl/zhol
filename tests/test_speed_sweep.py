"""bench/speed_sweep.py без модели: план сетки, флаги llama-server, привязка к ядрам, выбор
лучшей точки, прогон на rule-заглушке и на фейковом llama-server с timings."""

from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bench import speed_sweep as sw

ROOT = Path(__file__).resolve().parent.parent


def values(**over):
    args = sw.build_parser().parse_args([f"--{k.replace('_', '-')}={v}" for k, v in over.items()])
    return sw.grid_values(args)


def test_oat_plan_starts_with_baseline_and_varies_one_factor():
    v = values()
    points = sw.plan_oat(v)
    base = points[0]
    assert base == (sw.Server(), sw.Client(fewshot_k=0, max_tokens=320))
    # база + (k:2) + (mt:2) + (ctx:1) + (batch:2) + (fa:2) + (reuse:1) + (mlock:1)
    assert len(points) == 12
    for p in points[1:]:
        diff = [n for n in sw.FACTORS if sw.point_value(p, n) != sw.point_value(base, n)]
        assert len(diff) == 1


def test_grid_plan_is_full_product_and_grouped_by_server():
    v = values(fewshot="0,2", max_tokens="320,200", ctx="2048,1024", batch="0", fa="default",
               cache_reuse="0", mlock="0")
    points = sw.plan_grid(v)
    assert len(points) == 8
    groups = sw.group_by_server(points)
    assert len(groups) == 2  # сервер перезапускается только при смене -c
    assert all(len(clis) == 4 for _, clis in groups)


def test_server_args_default_matches_image_flags():
    args = sw.Server().args(8111)
    assert args == ["--host", "127.0.0.1", "--port", "8111", "-t", "4", "-c", "2048", "-np", "1",
                    "--log-disable"]


def test_server_args_optional_flags():
    s = sw.Server(threads=2, ctx=1024, batch="512/256", fa="on", cache_reuse=256, mlock=True)
    a = s.args(9000)
    assert a[a.index("-t") + 1] == "2" and a[a.index("-c") + 1] == "1024"
    assert a[a.index("-b") + 1] == "512" and a[a.index("-ub") + 1] == "256"
    assert a[a.index("-fa") + 1] == "on"
    assert a[a.index("--cache-reuse") + 1] == "256"
    assert a[-2:] == ["-lm", "mmap+mlock"]
    assert s.args(9000, mlock_flag="--mlock")[-1] == "--mlock"
    assert "-ub" not in sw.Server(batch="1024").args(1)


def test_cpus_and_affinity():
    assert sw.parse_cpus("0-3") == [0, 1, 2, 3]
    assert sw.parse_cpus("0,2,4-5") == [0, 2, 4, 5]
    assert sw.parse_cpus("none") == []
    assert sw.win_mask([0, 1, 2, 3]) == 15
    assert sw.affinity_prefix([0, 1], "Linux") == ["taskset", "-c", "0,1"]
    assert sw.affinity_prefix([0, 1], "Windows") == []
    assert sw.affinity_prefix([], "Linux") == []
    cmd = sw.server_command("llama-server", "m.gguf", sw.Server(), 8111, [0, 1, 2, 3], "-lm mmap+mlock",
                            extra="--no-warmup", system="Linux")
    assert cmd[:5] == ["taskset", "-c", "0,1,2,3", "llama-server", "-m"]
    assert cmd[-1] == "--no-warmup"


def test_slow_cpu_uses_two_threads_and_first_server_values():
    args = sw.build_parser().parse_args(["--slow-cpu", "--affinity", "0-3", "--fa", "on,off"])
    cpus = sw.apply_slow_cpu(args)
    assert cpus == [0, 1]
    v = sw.grid_values(args)
    assert v["threads"] == [2] and v["fa"] == ["on"] and v["ctx"] == [2048]
    assert v["max_tokens"] == [320, 256, 200]  # клиентские списки не урезаются


def _m(avg, **kw):
    base = {"latency_avg_s": avg, "json_fail": 0, "leaks": 0, "lang_fail": 0, "fallback": 0,
            "chrf_all": 30.0, "chrf_ru": 30.0, "chrf_kk": 30.0, "over_30s": 0, "over_budget": 0}
    base.update(kw)
    return base


def _run(name, avg, point=None, **kw):
    return {"id": name, "server": name, "client": "", "metrics": _m(avg, **kw),
            "_point": point or (sw.Server(), sw.Client())}


def test_pick_best_respects_zeros_and_chrf_tolerance():
    runs = [_run("база", 5.0), _run("утечка", 3.0, leaks=1), _run("хуже chrF", 3.5, chrf_all=29.5),
            _run("в допуске", 4.0, chrf_all=29.8), _run("запасных больше", 2.0, fallback=1)]
    best = sw.pick_best(runs, tol=0.3)
    assert best["id"] == "в допуске"
    assert not runs[1]["ok"] and "утечки" in runs[1]["why"]
    assert not runs[2]["ok"] and "chrf_all" in runs[2]["why"]
    assert not runs[4]["ok"] and "запасных" in runs[4]["why"]
    assert sw.gain(best, runs[0]) == pytest.approx(0.2)


def test_strict_lang_checks_each_language():
    runs = [_run("база", 5.0), _run("kk просел", 4.0, chrf_kk=28.0)]
    assert sw.pick_best(runs, tol=0.3)["id"] == "kk просел"
    assert sw.pick_best(runs, tol=0.3, strict_lang=True)["id"] == "база"


def test_combine_best_takes_fastest_value_per_factor():
    v = values(fewshot="0,2", max_tokens="320,200", ctx="2048", batch="0", fa="default,on",
               cache_reuse="0", mlock="0")
    pts = sw.plan_oat(v)  # база, k2, mt200, fa-on
    times = {0: 5.0, 1: 6.0, 2: 4.0, 3: 4.5}
    runs = [_run(str(i), times[i], point=p) for i, p in enumerate(pts)]
    combo = sw.combine_best(v, runs, {r["id"] for r in runs})
    assert combo == (sw.Server(fa="on"), sw.Client(fewshot_k=0, max_tokens=200))
    # если точка уже прогнана — None
    runs.append(_run("combo", 3.0, point=combo))
    assert sw.combine_best(v, runs, {r["id"] for r in runs}) is None


def test_slow_verdict():
    assert sw.slow_verdict(_m(6.0))[0]
    ok, msgs = sw.slow_verdict(_m(11.0, over_30s=1, over_budget=2))
    assert not ok and len(msgs) == 3


def test_dry_run_prints_plan_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "out"
    rc = sw.main(["--dry-run", "--llama-bin", "llama-server", "--model", "m.gguf", "--out-dir", str(out)])
    assert rc == 0
    text = capsys.readouterr().out
    assert "12 точек" in text and "8 запусков llama-server" in text
    assert "-lm mmap+mlock" in text and "FEWSHOT_K=2" in text
    assert not out.exists()


def test_stub_run_writes_table(tmp_path, monkeypatch):
    import os
    monkeypatch.delenv("LLAMA_MAX_TOKENS", raising=False)
    monkeypatch.delenv("TUTOR_TIME_BUDGET", raising=False)
    out = tmp_path / "out"
    rc = sw.main(["--stub", "--limit", "4", "--fewshot", "0,1", "--max-tokens", "320", "--ctx", "2048",
                  "--batch", "0", "--fa", "default", "--cache-reuse", "0", "--mlock", "0",
                  "--out-dir", str(out)])
    assert rc == 0
    md = (out / "sweep.md").read_text(encoding="utf-8")
    assert "| 0 | t4 c2048 | k0 mt320 |" in md and "| 1 | t4 c2048 | k1 mt320 |" in md
    assert "**Лучшая:**" in md
    data = json.loads((out / "sweep.json").read_text(encoding="utf-8"))
    assert len(data["runs"]) == 2
    m = data["runs"][0]["metrics"]
    assert m["records"] == 4 and m["json_fail"] == 0 and m["leaks"] == 0
    assert m["chrf_all"] is not None
    # настройки точки не остаются в окружении процесса
    assert "LLAMA_MAX_TOKENS" not in os.environ and "TUTOR_TIME_BUDGET" not in os.environ


def test_prompt_stats_parts_add_up():
    rows = [
        {"id": "1", "language": "ru", "subject": "math", "task": "2+2", "correct_answer": "4",
         "student_answer": "5"},
        {"id": "2", "language": "kk", "subject": "math", "task": "3+3", "correct_answer": "6",
         "student_answer": "6"},
    ]

    def render(msgs):
        return "".join(f"<{m['role']}>{m['content']}</>" for m in msgs) + "<assistant>"

    s = sw.prompt_stats(rows, render, len)
    from app.tutor import SYSTEM_PROMPT
    assert s["system_tokens"] == len(SYSTEM_PROMPT)
    assert s["k0"]["avg"] == pytest.approx(s["system_tokens"] + s["user_tokens_avg"] + s["template_tokens_avg"])
    assert s["k2"]["avg"] > s["k1"]["avg"] > s["k0"]["avg"]
    v = s["variants_k0"]
    assert v["short_system+compact"] < v["current"]


# ---------------------------------------------------------------- фейковый llama-server

ANSWER = {"diagnosis": "Ошибка в сложении: проверь сумму.",
          "hint_steps": ["Сложи числа по разрядам", "Сравни с условием задачи"],
          "check_question": "Чему равна сумма двух чисел?"}


class FakeLlama(BaseHTTPRequestHandler):
    bodies: list[dict] = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n))
        FakeLlama.bodies.append(body)
        if self.path == "/tokenize":
            out = {"tokens": list(range(len(body["content"]) // 4 + 1))}
        else:
            out = {"choices": [{"message": {"content": json.dumps(ANSWER, ensure_ascii=False)}}],
                   "timings": {"prompt_n": 150, "prompt_ms": 600.0, "predicted_n": 90,
                               "predicted_per_second": 40.0}}
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def fake_llama(monkeypatch):
    for k in ("LLAMA_MAX_TOKENS", "LLAMA_URL", "TUTOR_TIME_BUDGET", "LLAMA_TIMEOUT"):
        monkeypatch.delenv(k, raising=False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    FakeLlama.bodies = []
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def test_run_point_against_fake_server_records_timings(fake_llama, monkeypatch):
    from bench.run_bench import load_rows
    from bench.speed import make_counter
    monkeypatch.setenv("TUTOR_BACKEND", "rule")
    rows = [r for r in load_rows(ROOT / "data" / "check.csv", None) if r["language"] == "ru"][:3]
    counter, how = make_counter(fake_llama, "нет")
    assert "llama-server" in how
    res = sw.run_point(rows, sw.Client(fewshot_k=1, max_tokens=200), fake_llama, counter,
                       budget=20, timeout=None, warmup=True)
    m = res["metrics"]
    assert m["records"] == 3
    assert m["prompt_tokens_avg"] == 150 and m["gen_tok_per_s_median"] == 40.0
    assert m["calls_per_record"] >= 1 and m["tok_per_s_median"] > 0
    chats = [b for b in FakeLlama.bodies if "messages" in b]
    assert len(chats) >= 4  # прогрев + 3 записи
    assert all(b["max_tokens"] == 200 for b in chats)
    assert len(chats[0]["messages"]) == 4  # system + один пример (user, assistant) + запись


def test_recorder_counts_failed_calls():
    class Boom:
        def post(self, *a, **kw):
            raise TimeoutError("таймаут")

    rec = sw._Recorder(Boom())
    with pytest.raises(TimeoutError):
        rec.post("x")
    assert rec.calls == [{}]


def test_parser_defaults_are_safe():
    a = sw.build_parser().parse_args([])
    assert a.port not in (8081, 8090)
    assert a.limit == 30 and a.chrf_tol == 0.3
    assert isinstance(a, argparse.Namespace)
