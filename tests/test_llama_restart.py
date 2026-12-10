"""Перезапуск llama-server: повтор запроса в сервисе (app/server.py) и надзор в docker/entrypoint.sh."""

from __future__ import annotations

import inspect
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import requests

from app.server import wait_llama_ready, with_llama_recovery
from app.tutor import LlamaCppBackend

ROOT = Path(__file__).resolve().parent.parent
ROW = {"subject": "math", "language": "ru", "task": "2+3?", "correct_answer": "5", "student_answer": "6"}
REPLY = {"diagnosis": "d", "hint_steps": ["a", "b"], "check_question": "q"}


class FakeLlama:
    """Поддельный llama-server: первые `drops` запросов генерации рвут соединение без ответа,
    /health первые `not_ready` раз отвечает 503 (модель грузится)."""

    def __init__(self, drops: int = 1, not_ready: int = 0, status: int = 200, loading: int = 0):
        self.drops, self.not_ready, self.status, self.loading = drops, not_ready, status, loading
        self.posts = self.health = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fake.health += 1
                code = 503 if fake.health <= fake.not_ready else 200
                self.send_response(code)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                fake.posts += 1
                if fake.posts <= fake.drops:
                    self.close_connection = True
                    self.connection.shutdown(socket.SHUT_RDWR)  # процесс «умер» посреди запроса
                    return
                body = json.dumps({"choices": [{"message": {"content": json.dumps(REPLY)}}]}).encode()
                loading = fake.posts <= fake.drops + fake.loading
                self.send_response(503 if loading else fake.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def backend_for(monkeypatch):
    made = []

    def make(fake: FakeLlama, **kw):
        monkeypatch.setenv("LLAMA_URL", fake.url)
        made.append(fake)
        return with_llama_recovery(LlamaCppBackend(), **kw)

    yield make
    for fake in made:
        fake.close()


def test_dropped_connection_is_retried_after_health(backend_for):
    fake = FakeLlama(drops=1, not_ready=3)
    backend = backend_for(fake, wait=5, min_left=1)
    t0 = time.monotonic()
    out = backend.generate(ROW, [], timeout=10)
    assert json.loads(out) == REPLY
    assert fake.posts == 2 and fake.health == 4  # 3 раза 503, потом 200
    assert time.monotonic() - t0 < 5


def test_loading_503_is_retried(backend_for):
    """Запрос пришёл, когда перезапущенный llama-server ещё грузит модель: 503, ждём /health."""
    fake = FakeLlama(drops=0, loading=1, not_ready=2)
    backend = backend_for(fake, wait=5, min_left=1)
    assert json.loads(backend.generate(ROW, [], timeout=10)) == REPLY
    assert fake.posts == 2 and fake.health == 3


def test_signature_kept_for_tutor(backend_for):
    """Tutor передаёт timeout и temperature только если они есть в сигнатуре generate."""
    backend = backend_for(FakeLlama(drops=0))
    params = inspect.signature(backend.generate).parameters
    assert "timeout" in params and "temperature" in params


def test_gives_up_within_timeout_budget(backend_for):
    """Сервер не поднялся: ошибка (запасной ответ) раньше таймаута первой попытки минус запас."""
    fake = FakeLlama(drops=1, not_ready=10**6)
    backend = backend_for(fake, wait=20, min_left=1.5)
    t0 = time.monotonic()
    with pytest.raises(requests.exceptions.ConnectionError):
        backend.generate(ROW, [], timeout=3)
    spent = time.monotonic() - t0
    assert spent < 3 - 1.5 + 0.5 and fake.posts == 1


def test_only_one_retry(backend_for):
    fake = FakeLlama(drops=2)
    backend = backend_for(fake, wait=2, min_left=0.5)
    with pytest.raises(requests.exceptions.ConnectionError):
        backend.generate(ROW, [], timeout=5)
    assert fake.posts == 2


def test_http_error_is_not_retried(backend_for):
    fake = FakeLlama(drops=0, status=500)
    backend = backend_for(fake)
    with pytest.raises(requests.exceptions.HTTPError):
        backend.generate(ROW, [], timeout=5)
    assert fake.posts == 1 and fake.health == 0


def test_retry_uses_rest_of_timeout():
    """Повтор получает остаток таймаута первой попытки: в сумме не дольше LLAMA_TIMEOUT (< 30 с ТЗ)."""
    now = [100.0]
    calls = []

    class Backend:
        url = "http://127.0.0.1:1/v1/chat/completions"
        timeout = 25.0

        def generate(self, row, fewshot, timeout=None, temperature=None):
            calls.append(timeout)
            if len(calls) == 1:
                now[0] += 4  # запрос шёл 4 с и оборвался
                raise requests.exceptions.ConnectionError("reset")
            return "ok"

    import app.server as server

    orig = server.wait_llama_ready

    def ready(url, until, get, clock, sleep):
        assert until == pytest.approx(min(104 + 20, 125 - 5))
        now[0] += 6  # перезапуск занял 6 с
        return True

    server.wait_llama_ready = ready
    try:
        b = with_llama_recovery(Backend(), wait=20, min_left=5, clock=lambda: now[0])
        assert b.generate(ROW, []) == "ok"
    finally:
        server.wait_llama_ready = orig
    assert calls == [25.0, pytest.approx(15.0)]


def test_wait_ready_stops_at_deadline():
    now = [0.0]

    def get(url, timeout):
        raise requests.exceptions.ConnectionError

    def sleep(s):
        now[0] += s

    assert wait_llama_ready("u", 2.0, get, clock=lambda: now[0], sleep=sleep) is False
    assert now[0] <= 2.0


# ---------------------------------------------------------------- надзор в entrypoint

bash = shutil.which("bash")

FAKE_LLAMA = r'''
import os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
with open(os.environ["FAKE_PIDS"], "a") as f:
    f.write(f"{os.getpid()}\n")
if os.environ.get("FAKE_LOAD"):
    time.sleep(float(os.environ["FAKE_LOAD"]))
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
srv = HTTPServer(("127.0.0.1", port), H)
srv.timeout = 0.2
end = time.time() + 60   # не оставлять процесс, если тест упал
while time.time() < end:
    srv.handle_request()
'''


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _posix(p: Path) -> str:
    if os.name != "nt":
        return str(p)
    return subprocess.run([bash, "-c", f'cygpath -u "{p.as_posix()}"'], capture_output=True,
                          text=True).stdout.strip() or p.as_posix()


def test_entrypoint_syntax():
    if not bash:
        pytest.skip("нет bash")
    sh = ROOT / "docker" / "entrypoint.sh"
    res = subprocess.run([bash, "-n", "-"], input=sh.read_text(encoding="utf-8"), capture_output=True,
                         text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr


def test_entrypoint_structure():
    sh = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "LLAMA_RESTART_MAX" in sh and "LLAMA_RESTART_WINDOW" in sh
    # перезапуск — той же функцией, что и первый старт (те же флаги llama_server_args)
    assert sh.count('"${LLAMA_BIN}" -m "${MODEL_PATH}" $(llama_server_args)') == 1
    assert sh.index("wait_llama_ready() {") < sh.index("start_llama\n")
    assert "trap stop_all TERM INT" in sh


def _bash_major() -> int:
    if not bash:
        return 0
    r = subprocess.run([bash, "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True)
    return int(r.stdout.strip() or 0)


# entrypoint работает в контейнере (Debian, bash 5); /bin/bash 3.2 на macOS его не исполняет
@pytest.mark.skipif(_bash_major() < 4, reason="нужен bash ≥ 4, как в образе")
def test_supervisor_restarts_fake_llama(tmp_path):
    """Поддельный llama-server убивается дважды: надзор перезапускает его; лимит 2 за окно —
    третий раз не перезапускается и пишет об этом."""
    work = tmp_path / "w"
    (work / "docker").mkdir(parents=True)
    (work / "scripts").mkdir()
    for rel in ("docker/entrypoint.sh", "scripts/llama_server_args.sh"):
        (work / rel).write_bytes((ROOT / rel).read_bytes())
    (work / "fake.py").write_text(FAKE_LLAMA, encoding="utf-8")
    llama = work / "llama-server"
    llama.write_text(f'#!/usr/bin/env bash\nexec "{_posix(Path(sys.executable))}" '
                     f'"{_posix(work / "fake.py")}" "$@"\n', newline="\n")
    llama.chmod(llama.stat().st_mode | stat.S_IEXEC)
    model = work / "model.gguf"
    model.write_bytes(b"x")
    pids = work / "pids.txt"
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_")}
    env.update(MODEL_PATH=_posix(model), LLAMA_BIN=_posix(llama), LLAMA_ARGS_SH=_posix(work / "scripts/llama_server_args.sh"),
               LLAMA_SERVER_PORT=str(port), LLAMA_WARMUP="0", LLAMA_WAIT="20", LLAMA_POLL="0.2",
               LLAMA_RESTART_MAX="2", LLAMA_RESTART_WINDOW="600", FAKE_PIDS=str(pids),
               FAKE_LOAD="0.5", TUTOR_SERVICE_CMD="sleep 60", LLAMA_THREADS="1")
    err = work / "stderr.txt"
    with open(err, "wb") as ferr:
        proc = subprocess.Popen([bash, _posix(work / "docker/entrypoint.sh")], env=env,
                                stdout=subprocess.DEVNULL, stderr=ferr)

    def stderr() -> str:
        return err.read_text(encoding="utf-8", errors="replace")

    def wait_for(cond, limit=20.0):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if cond():
                return True
            assert proc.poll() is None, stderr()
            time.sleep(0.1)
        return False

    def healthy() -> bool:
        try:
            return requests.get(f"http://127.0.0.1:{port}/health", timeout=0.5).ok
        except requests.RequestException:
            return False

    def pid_list() -> list[int]:
        return [int(x) for x in pids.read_text().split()] if pids.exists() else []

    try:
        assert wait_for(lambda: "llama-server готов" in stderr()), stderr()
        for n in (1, 2):
            os.kill(pid_list()[-1], signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
            assert wait_for(lambda: len(pid_list()) == n + 1), stderr()
            assert wait_for(lambda: stderr().count("снова готов") == n), stderr()
            assert wait_for(healthy)
            assert f"перезапуск {n}/2" in stderr()
        os.kill(pid_list()[-1], signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
        assert wait_for(lambda: "лимит 2 перезапусков" in stderr()), stderr()
        time.sleep(1)
        assert len(pid_list()) == 3 and proc.poll() is None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        for pid in pid_list():
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
