"""Верный ответ примеров живого разбора остаётся на сервере; /class/check ловит утечку;
HF-бэкенд не ходит в сеть; make docker-run-offline без сети."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.server import LIVE_EXAMPLES, fill_live_answer

ROOT = Path(__file__).resolve().parents[1]
LIVE_JS = (ROOT / "web" / "live.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def _has_value(text: str, value: str) -> bool:
    """Значение как отдельная строка или число в JS/JSON: «"90"», «: 90», «'65,3'»."""
    v = re.escape(value)
    return bool(re.search(r"[\"'`]" + v + r"[\"'`]|[:=]\s*" + v + r"(?![\d.,])", text))


# ---------------------------------------------------------------- live.html без верных ответов

def test_live_js_has_no_example_answers():
    assert "correct_answer:" not in LIVE_JS and '"correct_answer"' not in LIVE_JS
    for ex in LIVE_EXAMPLES:
        assert not _has_value(LIVE_JS, ex["correct_answer"]), ex["id"]
        assert ex["task"] not in LIVE_JS, ex["id"]  # примеры приходят с сервера, а не из JS


def test_live_examples_endpoint_hides_answers(client):
    r = client.get("/demo/live-examples")
    assert r.status_code == 200
    data = r.json()
    assert [d["id"] for d in data] == [e["id"] for e in LIVE_EXAMPLES]
    for item, ex in zip(data, LIVE_EXAMPLES):
        assert "correct_answer" not in item and item["source"] == "demo"
        assert item["task"] == ex["task"] and item["student_answer"] == ex["student_answer"]
        assert ex["correct_answer"] not in item.values(), ex["id"]
    assert '"correct_answer"' not in r.text


@pytest.mark.parametrize("ex", LIVE_EXAMPLES, ids=lambda e: e["id"])
def test_tutor_by_id_equals_explicit_answer(client, ex):
    base = {k: ex[k] for k in ("subject", "language", "task", "student_answer", "topic")}
    by_id = client.post("/tutor", json={**base, "source": "demo", "id": int(ex["id"])})
    explicit = client.post("/tutor", json={**base, "id": int(ex["id"]),
                                           "correct_answer": ex["correct_answer"]})
    assert by_id.status_code == explicit.status_code == 200
    assert by_id.json() == explicit.json()


def test_fill_live_answer_only_for_known_pair():
    ex = LIVE_EXAMPLES[0]
    base = {k: ex[k] for k in ("subject", "language", "task", "student_answer")}
    assert fill_live_answer({**base, "source": "demo", "id": ex["id"]})["correct_answer"] == ex["correct_answer"]
    assert "correct_answer" not in fill_live_answer({**base, "id": ex["id"]})  # без source — как раньше
    assert "correct_answer" not in fill_live_answer({**base, "source": "demo", "id": "999"})
    assert "correct_answer" not in fill_live_answer({**base, "source": "course", "id": ex["id"]})
    assert "correct_answer" not in fill_live_answer({**base, "source": "check", "id": ex["id"]})
    # явно присланный ответ сервер не подменяет
    assert fill_live_answer({**base, "source": "demo", "id": ex["id"], "correct_answer": "7"})["correct_answer"] == "7"


def test_live_leak_endpoint(client):
    ex = next(e for e in LIVE_EXAMPLES if e["id"] == "4")
    clean = {"id": "4", "diagnosis": "Вместо производной посчитано значение функции.",
             "hint_steps": ["Найди производную каждого слагаемого.", "Подставь x = 2."],
             "check_question": "Что дальше?"}
    assert client.post("/demo/live-leak", json=clean).json() == {"leak": False}
    leaky = {**clean, "diagnosis": f"Верный ответ {ex['correct_answer']}."}
    assert client.post("/demo/live-leak", json=leaky).json() == {"leak": True}
    assert client.post("/demo/live-leak", json={**clean, "id": "999"}).json() == {"leak": None}
    assert client.post("/demo/live-leak", content=b"not json").json() == {"leak": None}


# ---------------------------------------------------------------- /class/check ловит утечку

class LeakyTutor:
    """Модель, которая называет верный ответ: remove_leaks тут ни при чём, ответ отдан как есть."""

    def answer(self, row):
        from app.tutor import TutorAnswer
        return TutorAnswer(f"Правильно было {row['correct_answer']}, а у тебя другое.",
                           ["Перепроверь вычисления.", f"Ответ: {row['correct_answer']}."],
                           "Сойдётся ли проверка?"), ""


def test_class_check_replaces_leaky_answer():
    from app.classroom import check_rows
    from app.server import normalize_row
    ex = LIVE_EXAMPLES[0]
    rec = {k: ex[k] for k in ("id", "subject", "language", "task", "correct_answer", "student_answer")}
    [item] = check_rows([rec], LeakyTutor(), normalize_row)
    assert item["status"] == "checked"
    text = " ".join([item["answer"]["diagnosis"], *item["answer"]["hint_steps"],
                     item["answer"]["check_question"]])
    assert "Правильно было" not in text
    assert not re.search(r"(?<!\d)" + re.escape(ex["correct_answer"]) + r"(?!\d)", text)


# ---------------------------------------------------------------- HF-бэкенд без сети

def _fake_hf(monkeypatch, calls, missing=False):
    torch = types.ModuleType("torch")
    torch.float16, torch.float32 = "f16", "f32"
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    tf = types.ModuleType("transformers")

    class Loader:
        @staticmethod
        def from_pretrained(model_id, **kw):
            calls.append(kw)
            if missing:
                raise OSError("We couldn't connect to the Hub to load this model")
            return types.SimpleNamespace(to=lambda d: types.SimpleNamespace(eval=lambda: "model"))

    tf.AutoTokenizer = tf.AutoModelForCausalLM = tf.AutoModelForImageTextToText = Loader
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)


def test_hf_backend_local_files_only_by_default(monkeypatch):
    from app.tutor import HFBackend
    monkeypatch.delenv("TUTOR_HF_DOWNLOAD", raising=False)
    calls = []
    _fake_hf(monkeypatch, calls)
    HFBackend()
    assert len(calls) == 2 and all(kw.get("local_files_only") is True for kw in calls)


def test_hf_backend_clear_error_when_model_missing(monkeypatch):
    from app.tutor import HFBackend
    monkeypatch.delenv("TUTOR_HF_DOWNLOAD", raising=False)
    monkeypatch.setenv("MODEL_ID", "no/such-model")
    _fake_hf(monkeypatch, [], missing=True)
    with pytest.raises(RuntimeError, match="нет на диске") as e:
        HFBackend()
    assert "no/such-model" in str(e.value) and "MODEL_ID" in str(e.value)


def test_hf_backend_downloads_only_when_asked(monkeypatch):
    from app.tutor import HFBackend
    monkeypatch.setenv("TUTOR_HF_DOWNLOAD", "1")
    calls = []
    _fake_hf(monkeypatch, calls)
    HFBackend()
    assert calls and all(kw.get("local_files_only") is False for kw in calls)


# ---------------------------------------------------------------- Makefile: запуск без сети

def test_makefile_offline_run_has_no_network():
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    block = mk[mk.index("docker-run-offline:"):]
    line = next(ln for ln in block.splitlines() if ln.strip().startswith("docker run"))
    for flag in ("--network none", "--cpus=4", "--cpuset-cpus=0-3", "--memory=8g", "--memory-swap=8g",
                 "--read-only", "--tmpfs /tmp:size=512m"):
        assert flag in line
    assert " -p " not in line  # при --network none проброс порта не работает
    # docker-run пробрасывает порт 8000, и его комментарий больше не обещает «без сети»
    run_line = next(ln for ln in mk.splitlines() if ln.startswith("docker-run:"))
    assert "без сети" not in run_line


@pytest.mark.skipif(shutil.which("make") is None, reason="make не установлен")
def test_make_dry_run_offline():
    out = subprocess.run(["make", "-n", "docker-run-offline"], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    assert "--network none" in out.stdout and "-p 8000" not in out.stdout
