"""Дымовая проверка сервиса без модели (CI и локально, любая ОС):
запускает app.server с RuleBackend, ждёт /health, шлёт один POST /tutor и проверяет формат ответа.

  python scripts/ci_smoke.py            # порт выбирается свободный
Код 0 — всё в порядке.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROW = {"id": "smoke-1", "subject": "math", "language": "ru", "task": "Найдите f′(2), если f(x) = (5x − 1)^2.",
       "correct_answer": "90", "student_answer": "18"}


def check_format(ans: dict) -> list[str]:
    """Формат ответа по ТЗ: diagnosis (str), hint_steps (2-4 строки), check_question (str)."""
    errs = []
    if not isinstance(ans.get("diagnosis"), str) or not ans["diagnosis"].strip():
        errs.append("diagnosis пуст или не строка")
    steps = ans.get("hint_steps")
    if not isinstance(steps, list) or not 2 <= len(steps) <= 4 or not all(isinstance(s, str) and s.strip() for s in steps):
        errs.append("hint_steps должен быть списком из 2-4 непустых строк")
    if not isinstance(ans.get("check_question"), str) or not ans["check_question"].strip():
        errs.append("check_question пуст или не строка")
    return errs


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, TUTOR_BACKEND="rule", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1",
                             "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            if proc.poll() is not None:
                print("сервис завершился при запуске", file=sys.stderr)
                return 1
            try:
                with urllib.request.urlopen(base + "/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.5)
        else:
            print("/health не ответил за 60 с", file=sys.stderr)
            return 1
        req = urllib.request.Request(base + "/tutor", data=json.dumps(ROW, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            status, body = r.status, r.read().decode("utf-8")
        ans = json.loads(body)
        errs = check_format(ans)
        if status != 200 or errs:
            print(f"status={status}; ошибки формата: {errs}; ответ: {body[:300]}", file=sys.stderr)
            return 1
        print(f"smoke ok: POST /tutor -> {status}, шагов {len(ans['hint_steps'])}")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
