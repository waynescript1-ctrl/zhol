"""scripts/bench_all.sh и scripts/bench_compare.py на заглушках: без модели, Docker и llama-server.

Сценарий bench_all гоняется во временной копии проекта, где все инструменты заменены
заглушками: они пишут свой вызов в calls.log и кладут файлы того же вида, что настоящие.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "bench_all.sh"

spec = importlib.util.spec_from_file_location("bench_compare", ROOT / "scripts" / "bench_compare.py")
bc = importlib.util.module_from_spec(spec)
sys.modules["bench_compare"] = bc
spec.loader.exec_module(bc)

DATE = "2030-01-02"
BENCH = {"metrics": {"records": 4, "json_ok": 1.0, "leak": 0.0, "lang_ok": 0.975, "fallback": 0.0,
                     "latency_avg_s": 1.25, "latency_p95_s": 2.5}, "answers": []}

STUB = r'''
import json, os, sys
from pathlib import Path
NAME = "%s"
argv = sys.argv[1:]
with open("calls.log", "a", encoding="utf-8") as f:
    f.write(NAME + " " + " ".join(argv) + "\n")
def opt(k):
    return argv[argv.index(k) + 1] if k in argv else None
fail = os.environ.get("STUB_FAIL", "").split(",")
if NAME in fail or (argv and NAME + ":" + argv[0] in fail):
    print("заглушка: ошибка по STUB_FAIL"); sys.exit(1)
BENCH = %s
if NAME == "score_ref":
    Path(opt("--json")).write_text(json.dumps({"summary": {"all": {"n": 4, "score": 40.0},
        "language": {"ru": {"n": 2, "score": 42.0}, "kk": {"n": 2, "score": 38.0}}}}), encoding="utf-8")
elif NAME == "rubric_compare":
    if argv[0] == "gen":
        d = Path(opt("--dir")) / opt("--name")
        (d / "reports").mkdir(parents=True, exist_ok=True)
        (d / "bench_results.json").write_text(json.dumps(BENCH), encoding="utf-8")
    elif argv[0] == "make-set":
        Path(opt("--out")).write_text("id,language\n1,ru\n", encoding="utf-8")
    elif argv[0] == "judge":
        Path(opt("--reports"), "x_vs_y.json").write_text("{}", encoding="utf-8")
elif NAME == "speed_sweep":
    d = Path(opt("--out-dir")); d.mkdir(parents=True, exist_ok=True)
    verdict = "НЕ ОК" if "--slow-cpu" in argv and os.environ.get("STUB_SLOW_BAD") else "ОК"
    (d / "sweep.md").write_text("# перебор\n- slow-cpu `p`: " + verdict + "\n", encoding="utf-8")
    (d / "sweep.json").write_text(json.dumps({"runs": [{"id": "t4 c2048 | k0 m320",
        "metrics": {"latency_avg_s": 3.5 if "--slow-cpu" in argv else 1.5}}]}), encoding="utf-8")
elif NAME == "lang_audit":
    Path(opt("--json")).write_text("{}", encoding="utf-8")
    sys.exit(1)   # как настоящий: 1 — найдено смешение языков
elif NAME == "kk_parity":
    print("| язык | n |"); Path(opt("--json")).write_text("{}", encoding="utf-8")
elif NAME == "release_check":
    print("✗ пункт"); sys.exit(1)
'''

CHECK_IMAGE = """#!/usr/bin/env bash
echo "check_image LIMIT=${LIMIT:-}" >> calls.log
mkdir -p reports
echo '%s' > bench_results.json
echo '# отчёт' > BENCH_REPORT.md
echo '{"summary": {"all": {"tok_per_s_median": 21.5}}}' > reports/speed.json
""" % json.dumps(BENCH)


def _bash() -> str:
    bash = shutil.which("bash")
    if not bash or "system32" in bash.lower():   # WSL-заглушка Windows не подходит
        pytest.skip("нет bash")
    return bash


@pytest.fixture
def proj(tmp_path):
    """Временный проект: bench_all.sh и bench_compare.py настоящие, остальное — заглушки."""
    root = tmp_path / "proj"
    for d in ("scripts", "bench", "data/synth", "data/eval", "models"):
        (root / d).mkdir(parents=True)
    shutil.copy(SCRIPT, root / "scripts" / "bench_all.sh")
    shutil.copy(ROOT / "scripts" / "bench_compare.py", root / "scripts" / "bench_compare.py")
    shutil.copy(ROOT / "data" / "competitors_public.json", root / "data" / "competitors_public.json")
    (root / "scripts" / "check_image.sh").write_text(CHECK_IMAGE, encoding="utf-8", newline="\n")
    (root / "bench" / "__init__.py").write_text("", encoding="utf-8")
    for name in ("score_ref", "speed_sweep", "lang_audit", "run_bench"):
        (root / "bench" / f"{name}.py").write_text(STUB % (name, json.dumps(BENCH)), encoding="utf-8")
    for name in ("rubric_compare", "kk_parity", "project_numbers", "release_check"):
        (root / "scripts" / f"{name}.py").write_text(STUB % (name, json.dumps(BENCH)), encoding="utf-8")
    rows = "id,language,task\n1,ru,а\n2,kk,ә\n3,ru,б\n4,kk,ғ\n"
    for p in ("data/check.csv", "data/synth/holdout_topics.csv", "data/eval/unseen_courses.csv"):
        (root / p).write_text(rows, encoding="utf-8")
    (root / "models" / "model.gguf").write_bytes(b"GGUF-final")
    return root


def run(root: Path, *args: str, **env) -> subprocess.CompletedProcess:
    full = {**os.environ, "PY": Path(sys.executable).as_posix(), "DATE": DATE,
            "JUDGE_URL": "http://127.0.0.1:9/v1/chat/completions", **env}
    for k in ("PREV", "MODEL", "OUT", "REPO", "TAG", "KAGGLE", "STUB_FAIL", "STUB_SLOW_BAD"):
        if k not in env:
            full.pop(k, None)
    return subprocess.run([_bash(), (root / "scripts" / "bench_all.sh").as_posix(), *args], cwd=root,
                          env=full, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=180)


def statuses(root: Path) -> dict:
    s = json.loads((root / "reports" / "bench_all" / DATE / "summary.json").read_text(encoding="utf-8"))
    return {k: v["status"] for k, v in s["steps"].items()}


def calls(root: Path) -> list[str]:
    return (root / "calls.log").read_text(encoding="utf-8").splitlines()


def test_syntax():
    p = subprocess.run([_bash(), "-n", SCRIPT.as_posix()], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_makefile_target():
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "\nbench-all:" in text and "scripts/bench_all.sh" in text


def test_needs_model(proj):
    p = run(proj)
    assert p.returncode == 2 and "MODEL" in p.stderr


def test_dry_run_real_repo_plans_and_checks_tools():
    p = run(ROOT, "MODEL=нет/такой.gguf", "--dry-run", "--skip-image")
    assert p.returncode == 0, p.stdout + p.stderr
    out = p.stdout
    for step in ("1. image", "2. heldout", "3. speed", "4. rubric", "5. parity", "6. numbers", "7. release",
                 "8. compare"):
        assert step in out
    assert "✓ scripts/rubric_compare.py" in out and "✗ MODEL нет/такой.gguf" in out
    assert "ПРОПУСК (--skip-image)" in out and "не задан PREV" in out
    assert "Инструменты на месте" in out
    assert not (ROOT / "reports" / "bench_all" / DATE).exists()   # dry-run ничего не пишет


def test_dry_run_reports_missing_tool(proj):
    (proj / "scripts" / "kk_parity.py").unlink()
    p = run(proj, "MODEL=models/model.gguf", "--dry-run")
    assert p.returncode == 1 and "✗ scripts/kk_parity.py" in p.stdout
    assert not (proj / "calls.log").exists()


def test_full_run_on_stubs(proj):
    p = run(proj, "MODEL=models/model.gguf")
    out = proj / "reports" / "bench_all" / DATE
    assert p.returncode == 1, p.stdout + p.stderr          # release_check-заглушка даёт ✗
    st = statuses(proj)
    assert st == {"image": "OK", "heldout": "OK", "speed": "OK", "rubric": "SKIP", "parity": "OK",
                  "numbers": "OK", "release": "FAIL", "compare": "OK"}
    log = (out / "log.txt").read_text(encoding="utf-8")
    for step in st:
        assert f"START {step}" in log
    assert "ИТОГ bench_all" in log and "FAIL: 1" in log
    # артефакты на месте, дубли отчётов удалены
    for f in ("check/bench_results.json", "check/speed.json", "check/score.json", "runs/holdout/score.json",
              "runs/unseen/score.json", "sweep/sweep.md", "sweep_slow/sweep.md", "kk_parity.md",
              "lang_audit_check.json", "release_check.txt", "summary.md", "compare.md"):
        assert (out / f).exists(), f
    assert not (out / "runs" / "holdout" / "reports").exists()
    c = calls(proj)
    assert "check_image LIMIT=" in c
    gen = [x for x in c if x.startswith("rubric_compare gen")]
    assert len(gen) == 2 and all("--gguf models/model.gguf" in x for x in gen)
    assert any(x.startswith("speed_sweep --slow-cpu") for x in c)
    parity = next(x for x in c if x.startswith("kk_parity"))
    assert "--run check data/check.csv" in parity and "--run holdout data/synth/holdout_topics.csv" in parity
    collect = next(x for x in c if x.startswith("project_numbers collect"))
    for a in ("--ours-bench", "--ours-speed", "--ours-score", "--ours-holdout-score"):
        assert a in collect
    assert "project_numbers apply" in c
    assert any(x == "release_check --offline" for x in c)
    assert "есть смешение языков" in (out / "summary.md").read_text(encoding="utf-8")
    md = (out / "compare.md").read_text(encoding="utf-8")
    assert "| **наше решение** | 2030-01-02 | 100,0 | 0,0 | 97,5 | 1,25 | 2,50 | 21,5 |" in md


def test_failed_step_does_not_stop_others(proj):
    p = run(proj, "MODEL=models/model.gguf", "--skip-image", STUB_FAIL="rubric_compare:gen", STUB_SLOW_BAD="1")
    st = statuses(proj)
    assert p.returncode == 1
    assert st["image"] == "SKIP" and st["heldout"] == "FAIL" and st["speed"] == "FAIL"
    assert st["parity"] == "SKIP"            # прогонов нет — честный пропуск, не OK
    assert st["numbers"] == "OK" and st["compare"] == "OK"
    log = (proj / "reports" / "bench_all" / DATE / "log.txt").read_text(encoding="utf-8")
    assert "slow-cpu: НЕ ОК" in log
    md = (proj / "reports" / "bench_all" / DATE / "compare.md").read_text(encoding="utf-8")
    assert "нет check/bench_results.json" in md


def test_model_must_be_image_model(proj):
    (proj / "other.gguf").write_bytes(b"GGUF-other")
    run(proj, "MODEL=other.gguf", "--skip-judge")
    assert statuses(proj)["image"] == "FAIL"
    assert "models/model.gguf" in (proj / "reports" / "bench_all" / DATE / "summary.md").read_text(encoding="utf-8")
    assert not any(x.startswith("check_image") for x in calls(proj))


def test_quick_does_not_write_numbers(proj):
    run(proj, "MODEL=models/model.gguf", "--quick", "--skip-judge")
    c = calls(proj)
    assert "check_image LIMIT=10" in c
    assert not any(x.startswith("project_numbers collect") or x == "project_numbers apply" for x in c)
    assert "project_numbers --check" in c
    assert all("--limit 5" in x for x in c if x.startswith("speed_sweep"))
    sets = proj / "reports" / "bench_all" / DATE / "sets"
    assert (sets / "holdout.csv").read_text(encoding="utf-8").count("\n") == 5   # заголовок + 4 (ru/kk поровну)
    assert "quick" in (proj / "reports" / "bench_all" / DATE / "compare.md").read_text(encoding="utf-8")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


def test_rubric_with_prev_and_judge(proj):
    (proj / "prev.gguf").write_bytes(b"GGUF-prev")
    port = _free_port()
    srv = http.server.HTTPServer(("127.0.0.1", port), _Health)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        run(proj, "MODEL=models/model.gguf", "PREV=prev.gguf", "--skip-image",
            JUDGE_URL=f"http://127.0.0.1:{port}/v1/chat/completions")
    finally:
        srv.shutdown()
    assert statuses(proj)["rubric"] == "OK"
    c = calls(proj)
    assert any(x.startswith("rubric_compare gen --gguf prev.gguf --name prev") for x in c)
    judge = next(x for x in c if x.startswith("rubric_compare judge"))
    assert f"--a prev=reports/bench_all/{DATE}/rubric/runs/prev/bench_results.json" in judge
    assert f"--b final=reports/bench_all/{DATE}/rubric/runs/final/bench_results.json" in judge
    assert f"--url http://127.0.0.1:{port}/v1/chat/completions" in judge
    parity = next(x for x in c if x.startswith("kk_parity"))
    assert f"--rubric-dir reports/bench_all/{DATE}/rubric" in parity


def test_rubric_skipped_when_judge_down(proj):
    (proj / "prev.json").write_text(json.dumps(BENCH), encoding="utf-8")
    run(proj, "MODEL=models/model.gguf", "PREV=prev.json", "--skip-image")
    assert statuses(proj)["rubric"] == "SKIP"
    assert "оценщик не отвечает" in (proj / "reports" / "bench_all" / DATE / "summary.md").read_text(encoding="utf-8")
    assert not any(x.startswith("rubric_compare make-set") for x in calls(proj))


# ---------------------------------------------------------------- bench_compare.py

def _run_dir(tmp_path) -> Path:
    d = tmp_path / "2030-01-02"
    (d / "check").mkdir(parents=True)
    (d / "check" / "bench_results.json").write_text(json.dumps(BENCH), encoding="utf-8")
    (d / "check" / "speed.json").write_text(json.dumps({"summary": {"all": {"tok_per_s_median": 20.0}}}),
                                            encoding="utf-8")
    return d


def test_to_num():
    assert bc.to_num("98,5 %") == 98.5 and bc.to_num(97) == 97.0 and bc.to_num("—") is None
    assert bc.to_num(None) is None and bc.to_num(True) is None


def test_compare_hides_names_and_marks_claims(tmp_path):
    d = _run_dir(tmp_path)
    comp = tmp_path / "c.json"
    comp.write_text(json.dumps({"competitors": [
        {"repo": "https://github.com/someone/tutor", "date": "2030-01-01",
         "source_url": "https://github.com/someone/tutor/blob/main/README.md", "json_ok": "99.5%", "leak": 0,
         "lang": 100, "mean_s": 3.2, "p95_s": None, "tps": 15, "notes": "someone: RTX 4090"},
        {"repo": "https://github.com/other/x", "json_ok": "много", "nick": "other"},
    ]}), encoding="utf-8")
    assert bc.main(["--run-dir", str(d), "--competitors", str(comp)]) == 0
    md = (d / "compare.md").read_text(encoding="utf-8")
    assert "someone" not in md and "other" not in md and "github" not in md and "RTX" not in md
    assert "| решение A | 2030-01-01 | 99,5 | 0,0 | 100,0 | 3,20 | — | 15,0 | заявлено в их README/BENCH_REPORT |" in md
    assert "| решение B |" in md
    assert "на их железе" in md and "не перепроверяли" in md
    assert "поле json_ok не число" in md and "неизвестные поля nick" in md


def test_compare_empty_template(tmp_path):
    d = _run_dir(tmp_path)
    assert bc.main(["--run-dir", str(d), "--competitors", str(ROOT / "data" / "competitors_public.json")]) == 0
    md = (d / "compare.md").read_text(encoding="utf-8")
    assert "Чужих цифр нет" in md and "| **наше решение** |" in md


def test_template_fields():
    data = json.loads((ROOT / "data" / "competitors_public.json").read_text(encoding="utf-8"))
    assert data["competitors"] == []
    assert tuple(data["fields"]) == bc.FIELDS


def test_compare_missing_competitors_file(tmp_path):
    d = _run_dir(tmp_path)
    assert bc.main(["--run-dir", str(d), "--competitors", str(tmp_path / "нет.json")]) == 0
    assert "не найден" in (d / "compare.md").read_text(encoding="utf-8")
