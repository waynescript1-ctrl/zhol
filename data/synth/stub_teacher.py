"""Заглушка модели-учителя: OpenAI-совместимый /v1/chat/completions на http.server.

Находит задачу из последнего сообщения в data/train.csv и отвечает по режиму,
который зависит от id строки (id % 6):
  0 good       — эталон этой строки;
  1 leak       — эталон, в последний шаг вписан верный ответ (всегда);
  2 wrong_lang — эталон другой строки на чужом языке (для kk при нечётном id // 6 —
                 русский текст с парой казахских слов);
  3 leak_once  — первый раз утечка, со второго — эталон (проверка перегенерации);
  4 flaky      — сначала битый JSON, потом HTTP 500, потом эталон (ретраи);
  5 wrong_tone — диагноз противоречит верности ответа: у верного нет «Верно:/Дұрыс:»,
                 у неверного он есть.

Запрос самопроверки (response_format с именем «solve», в сообщении только условие)
получает верный ответ задачи, кроме строк с verify_wrong(id) — им ответ с ошибкой.
Тела всех запросов сохраняются в Stub.bodies.

Запуск отдельно: python data/synth/stub_teacher.py --port 8090
"""

from __future__ import annotations

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import gen_refs as g

MODES = ["good", "leak", "wrong_lang", "leak_once", "flaky", "wrong_tone"]


def mode_of(row_id: str) -> str:
    return MODES[int(row_id) % len(MODES)]


def verify_wrong(row_id: str) -> bool:
    """Учитель «решает» задачу неверно: id % 7 == 3."""
    return int(row_id) % 7 == 3


class Stub:
    def __init__(self, train: Path = g.ROOT / "data" / "train.csv"):
        self.rows = g.read_csv(train)
        self.by_task = {r["task"]: r for r in self.rows}
        self.calls: dict[str, int] = {}
        self.verify_calls: dict[str, int] = {}
        self.bodies: list[dict] = []
        self.lock = threading.Lock()

    def _other_lang(self, row: dict) -> dict:
        lang = "ru" if row["language"] == "kk" else "kk"
        return next(r for r in self.rows if r["language"] == lang and r["subject"] == row["subject"])

    def solve(self, messages: list[dict]) -> tuple[int, str]:
        m = re.search(r"Задача: (.*?)\nРеши", messages[-1]["content"], re.S)
        row = self.by_task.get(m.group(1)) if m else None
        if row is None:
            return 200, json.dumps({"solution": "?", "answer": ""})
        with self.lock:
            self.verify_calls[row["id"]] = self.verify_calls.get(row["id"], 0) + 1
        ans = row["correct_answer"]
        if verify_wrong(row["id"]):
            ans = "9" + ans
        return 200, json.dumps({"solution": "Решаю по формуле.", "answer": ans}, ensure_ascii=False)

    def reply(self, messages: list[dict]) -> tuple[int, str]:
        m = re.search(r"Задача: (.*?)\nВерный ответ", messages[-1]["content"], re.S)
        row = self.by_task.get(m.group(1)) if m else None
        if row is None:
            return 200, json.dumps({"diagnosis": "?", "hint_steps": ["?", "?"], "check_question": "?"})
        with self.lock:
            n = self.calls[row["id"]] = self.calls.get(row["id"], 0) + 1
        good = json.loads(g.reference_json(row))
        mode = mode_of(row["id"])
        ans = row["correct_answer"]
        if mode == "leak" or (mode == "leak_once" and n == 1):
            tail = f"Жауабы {ans} болады" if row["language"] == "kk" else f"Получится {ans}"
            good["hint_steps"][-1] = tail
        elif mode == "wrong_lang":
            good = json.loads(g.reference_json(self._other_lang(row)))
            if row["language"] == "kk" and int(row["id"]) // 6 % 2:
                good["diagnosis"] += " Және сен."
        elif mode == "flaky" and n == 1:
            return 200, '{"diagnosis": "обрыв'
        elif mode == "flaky" and n == 2:
            return 500, ""
        elif mode == "wrong_tone":
            prefix = g.CORRECT_PREFIX[row["language"]]
            d = good["diagnosis"]
            good["diagnosis"] = d.split(":", 1)[1].strip() if d.startswith(prefix) \
                else f"{prefix}: {d}"
        return 200, json.dumps(good, ensure_ascii=False)


def make_server(port: int, stub: Stub) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert body["response_format"]["type"] == "json_schema"
            with stub.lock:
                stub.bodies.append(body)
            if body["response_format"]["json_schema"]["name"] == "solve":
                status, content = stub.solve(body["messages"])
            else:
                status, content = stub.reply(body["messages"])
            data = b"" if status != 200 else json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": content}}]},
                ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    a = ap.parse_args()
    print(f"заглушка учителя на http://127.0.0.1:{a.port}/v1/chat/completions")
    make_server(a.port, Stub()).serve_forever()
