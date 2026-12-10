"""Прогрев llama-server при старте и предел кэша промптов (--cache-ram)."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
bash = shutil.which("bash")
pytestmark = pytest.mark.skipif(not bash, reason="нет bash")


def _args(**extra) -> list[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_")}
    env.update(extra)
    return subprocess.run([bash, "scripts/llama_server_args.sh"], cwd=ROOT, env=env,
                          capture_output=True, text=True, check=True).stdout.split()


def test_args_limit_prompt_cache():
    out = _args()
    assert out[out.index("--cache-ram") + 1] == "256"
    out = _args(LLAMA_CACHE_RAM="64")
    assert out[out.index("--cache-ram") + 1] == "64"


def test_entrypoint_warms_up_before_service():
    sh = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert sh.index("/health") < sh.index("warmup") < sh.index("python3 -m uvicorn")
    assert "max_tokens" in sh and "|| echo" in sh


def test_warmup_function_survives_failing_curl(tmp_path):
    """Функция прогрева из entrypoint с curl-заглушкой, которая падает: код 0 и два запроса."""
    sh = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    start = sh.index("warmup() {")
    end = sh.index("\n}\n", start) + 3
    fake = tmp_path / "bin"
    fake.mkdir()
    log = tmp_path / "calls.txt"
    curl = fake / "curl"
    curl.write_text('#!/bin/sh\necho call >> "$CALLS_LOG"\nexit 28\n', newline="\n")
    curl.chmod(curl.stat().st_mode | stat.S_IEXEC)
    script = (f'export PATH="$(cygpath -u "{fake.as_posix()}" 2>/dev/null || echo "{fake.as_posix()}"):$PATH"; set -e; '
              'LLAMA_SERVER_HOST=127.0.0.1; LLAMA_SERVER_PORT=1; '
              f'{sh[start:end]} warmup; echo done')
    res = subprocess.run([bash, "-c", script], capture_output=True, text=True, encoding="utf-8",
                         env={**os.environ, "CALLS_LOG": log.as_posix()})
    assert res.returncode == 0 and "done" in res.stdout
    assert log.read_text().count("call") == 2
    assert "прогрев модели занял" in res.stderr
