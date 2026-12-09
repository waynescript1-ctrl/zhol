"""bench/speed.py на фейковом сервисе: последовательный режим, --parallel, --cold."""

from __future__ import annotations

import csv
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bench import speed

DELAY = 0.15
BODY = {"diagnosis": "д", "hint_steps": ["шаг"], "check": "п"}


class Handler(BaseHTTPRequestHandler):
    calls: list[str] = []

    def log_message(self, *a):  # тишина в тестах
        pass

    def _send(self, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        Handler.calls.append("GET " + self.path)
        self._send({"ok": True})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        Handler.calls.append("POST " + self.path)
        time.sleep(DELAY)
        self._send(BODY)


@pytest.fixture()
def server():
    Handler.calls = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture()
def csv_path(tmp_path):
    p = tmp_path / "c.csv"
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(speed.FIELDS))
        w.writeheader()
        for i in range(8):
            w.writerow({"id": i, "subject": "math", "language": "ru", "task": "2+2",
                        "correct_answer": "4", "student_answer": "5"})
    return p


def counter(text):
    return 10


def rows_of(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_sequential_unchanged(server, csv_path):
    recs, wall = speed.run_requests(rows_of(csv_path), server + "/tutor", 10, counter, None)
    assert len(recs) == 8 and all(r["error"] is None for r in recs)
    assert wall >= 8 * DELAY * 0.9
    assert all(abs(r["tok_per_s"] - 10 / r["latency_s"]) < 1e-9 for r in recs)


def test_parallel_faster_and_throughput(server, csv_path):
    recs, wall = speed.run_requests(rows_of(csv_path), server + "/tutor", 10, counter, None, 4)
    assert [r["id"] for r in recs] == [str(i) for i in range(8)]
    assert wall < 8 * DELAY * 0.8
    t = speed.throughput(recs, wall)
    assert t["tokens_total"] == 80
    assert t["tok_per_s_total"] == pytest.approx(80 / wall)
    # скорость на запрос — по времени самого запроса, не по длительности прогона
    assert speed.summarize(recs)["tok_per_s_median"] == pytest.approx(10 / DELAY, rel=0.5)


def test_get_ok(server):
    assert speed.get_ok(server + "/health", 5)
    assert not speed.get_ok("http://127.0.0.1:1/health", 1)


def test_main_cold_and_parallel(server, csv_path, tmp_path, monkeypatch, capsys):
    out = tmp_path / "o.json"
    monkeypatch.setattr("sys.argv", ["speed", "--csv", str(csv_path), "--url", server,
                                     "--llama-url", "", "--hf-tokenizer", "нет/такого",
                                     "--parallel", "2", "--cold", "--json", str(out)])
    speed.main()
    data = json.loads(out.read_text(encoding="utf-8"))["summary"]
    assert data["cold"]["health_ok"] is True and data["cold"]["latency_s"] >= DELAY * 0.9
    assert data["parallel"]["n"] == 2
    assert data["all"]["records"] == 8  # холодный запрос в статистику не входит
    assert Handler.calls[0] == "GET /health"
    assert Handler.calls.count("POST /tutor") == 9
    assert "Холодный старт" in capsys.readouterr().out
