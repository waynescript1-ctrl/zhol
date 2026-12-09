"""scripts/night_queue.sh: синтаксис bash и dry-run (ничего не запускается, журнал не пишется)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = "scripts/night_queue.sh"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="нет bash")


def _run(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([BASH, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


def test_syntax():
    r = _run("-n", SCRIPT)
    assert r.returncode == 0, r.stderr


def test_dry_run_plan_and_no_log(tmp_path):
    # пути не существуют -> код 1 (проверка путей), но план печатается и журнал не создаётся
    r = _run(SCRIPT, "--dry-run", "--start-now", "--s", str(tmp_path).replace("\\", "/"))
    assert r.returncode in (0, 1), r.stderr
    out = r.stdout
    for part in ("ничего не запускается", "--seed 20261210 --id-start 60001", "weak_topics_r2.txt",
                 "--format compact", "--synth-share 0.3", "TUTOR_OUTPUT=compact", "20261211", "09:30",
                 "synth_all.csv", "Проверка путей"):
        assert part in out, part
    assert not (tmp_path / "night_queue.log").exists()


def test_unknown_option():
    assert _run(SCRIPT, "--nope").returncode == 2


def test_flags_used_by_scripts_exist():
    """Флаги, которые вызывает конвейер, есть в исходниках скриптов."""
    src = {p: (ROOT / p).read_text(encoding="utf-8") for p in
           ("data/synth/gen_tasks.py", "data/synth/gen_refs.py", "scripts/final_recipe.py", "scripts/weak_topics.py")}
    for flag in ("--topics", "--seed", "--id-start", "--out"):
        assert f'"{flag}"' in src["data/synth/gen_tasks.py"]
    for flag in ("--tasks", "--prompt", "--audit-filter", "--kk-max-len", "--verify", "--workers", "--out",
                 "--rejected", "--final", "--report"):
        assert f'"{flag}"' in src["data/synth/gen_refs.py"]
    for flag in ("--format", "--work", "--synth-csv", "--synth-share", "--require-synth"):
        assert f'"{flag}"' in src["scripts/final_recipe.py"]
    assert '"--out"' in src["scripts/weak_topics.py"]
