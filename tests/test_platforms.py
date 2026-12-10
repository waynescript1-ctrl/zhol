"""Запуск на разных машинах: потоки llama-server не больше доступных ядер,
образ не привязан к архитектуре, скрипты запуска без Docker."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _bash() -> str:
    bash = shutil.which("bash")
    if not bash or "system32" in bash.lower():   # WSL-заглушка Windows не подходит
        pytest.skip("нет bash")
    return bash


def _threads(tmp_path: Path, nproc: int, cpu_max: str | None, **env) -> str:
    """Умолчание потоков при заданном числе ядер (фальшивый nproc) и квоте cgroup."""
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    (fake / "nproc").write_text(f"#!/bin/sh\necho {nproc}\n", newline="\n")
    (fake / "nproc").chmod(0o755)
    cpu_file = tmp_path / "cpu.max"
    if cpu_max is not None:
        cpu_file.write_text(cpu_max + "\n", newline="\n")
    full = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_")}
    full["LLAMA_CPU_MAX_FILE"] = cpu_file.as_posix() if cpu_max is not None else "/nonexistent/cpu.max"
    full.update(env)
    script = (f'export PATH="$(cygpath -u "{fake.as_posix()}" 2>/dev/null || echo "{fake.as_posix()}"):$PATH"; '
              "source scripts/llama_server_args.sh; llama_server_args")
    out = subprocess.run([_bash(), "-c", script], cwd=ROOT, env=full,
                         capture_output=True, text=True, check=True).stdout.split()
    return out[out.index("-t") + 1]


@pytest.mark.parametrize("nproc,cpu_max,want", [
    (16, None, "4"),                 # без лимитов: 4
    (2, None, "2"),                  # хост с 2 ядрами: не 4
    (1, None, "1"),
    (16, "200000 100000", "2"),      # --cpus=2: nproc видит все ядра, квота — нет
    (16, "150000 100000", "2"),      # --cpus=1.5 -> 2
    (4, "400000 100000", "4"),       # официальный запуск --cpus=4 --cpuset-cpus=0-3
    (2, "400000 100000", "2"),       # --cpus=4 на машине с 2 ядрами
    (16, "max 100000", "4"),         # квоты нет
])
def test_default_threads_not_oversubscribed(tmp_path, nproc, cpu_max, want):
    assert _threads(tmp_path, nproc, cpu_max) == want


def test_explicit_threads_win(tmp_path):
    assert _threads(tmp_path, 2, "200000 100000", LLAMA_THREADS="6") == "6"


def test_entrypoint_uses_default_threads_after_sourcing_args():
    sh = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert sh.index('source "${ARGS_SH}"') < sh.index("LLAMA_THREADS:=$(llama_default_threads)")
    assert "LLAMA_THREADS:=4" not in sh
    # в образе потоки не зашиты: иначе умолчание entrypoint не сработает
    assert "LLAMA_THREADS=" not in (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_image_not_pinned_to_architecture():
    """Базовый образ мультиархитектурный: платформа не зафиксирована, нет бинарников под одну архитектуру."""
    df = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "--platform" not in df and "BASE_PLATFORM" not in df
    assert "FROM ${BASE_IMAGE}" in df
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "PLATFORM ?=" in mk and "linux/amd64" not in mk
    assert "docker build $(DOCKER_PLATFORM_FLAG)" in mk
    assert "docker run --rm $(DOCKER_PLATFORM_FLAG)" in mk
    for name in ("Dockerfile", "docker/entrypoint.sh"):
        text = (ROOT / name).read_text(encoding="utf-8")
        for bad in ("-march=native", "-mavx", "ubuntu-x64", "x86_64", "amd64.tar", "x64.tar"):
            assert bad not in text, (name, bad)
    # в базовом образе организатора архитектура выбирается по TARGETARCH
    base = (ROOT / "base" / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG TARGETARCH" in base and "ubuntu-${arch}" in base

def test_native_scripts_reuse_shared_args():
    sh = (ROOT / "scripts" / "run_native.sh").read_text(encoding="utf-8")
    ps = (ROOT / "scripts" / "run_native.ps1").read_text(encoding="utf-8-sig")
    assert "llama_server_args.sh" in sh and "$(llama_server_args)" in sh
    assert "llama_server_args.sh" in ps
    for text in (sh, ps):
        assert "LLAMA_SERVER" in text and "/health" in text and "app.server:app" in text
    assert "trap cleanup EXIT" in sh
    assert "finally" in ps and "taskkill" in ps


def test_run_native_sh_fails_clearly_without_llama_server(tmp_path):
    model = tmp_path / "m.gguf"
    model.write_bytes(b"GGUF")
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_")}
    env.update(MODEL_PATH=model.as_posix(), LLAMA_SERVER=(tmp_path / "nope").as_posix())
    r = subprocess.run([_bash(), "scripts/run_native.sh"], cwd=ROOT, env=env,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "llama-server" in r.stderr
