"""Надёжность POST /tutor: любые входы -> 200 и JSON формата ТЗ на нужном языке;
проверка языка с повтором; достройка обрезанного JSON; бюджет времени; entrypoint/Makefile."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from _data import CHECK, is_kazakh
from app.leak import leaks_answer
from app.tutor import SUBJECT_HINTS  # noqa: E402
from app.tutor import (ANSWER_SCHEMA, FALLBACK, LlamaCppBackend, Tutor, TutorAnswer, force_language,
                       looks_kazakh, normalize_language, parse_or_repair, repair_truncated)

ROOT = Path(__file__).resolve().parent.parent
RU = {"subject": "math", "language": "ru", "task": "Найдите f′(2), если f(x) = (5x − 1)^2.",
      "correct_answer": "90", "student_answer": "18"}
KK = {"subject": "math", "language": "kk",
      "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",
      "correct_answer": "13", "student_answer": "11"}

RU_JSON = json.dumps({"diagnosis": "Производная найдена без множителя 5.",
                      "hint_steps": ["Вспомни правило для сложной функции", "Умножь на производную скобки"],
                      "check_question": "Чему равна производная от 5x − 1?"}, ensure_ascii=False)
KK_JSON = json.dumps({"diagnosis": "Түбірлер саны дұрыс есептелмеген.",
                      "hint_steps": ["Түбірлердің жалпы формуласын жаз", "k мәндерін кесіндіде тексер"],
                      "check_question": "Кесіндінің шеттері де түбір бола ма?"}, ensure_ascii=False)


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def check_answer(r, lang: str):
    assert r.status_code == 200
    data = r.json()
    jsonschema.validate(data, ANSWER_SCHEMA)
    assert set(data) == {"diagnosis", "hint_steps", "check_question"}
    assert data["diagnosis"].strip() and data["check_question"].strip()
    assert 2 <= len(data["hint_steps"]) <= 4
    text = " ".join([data["diagnosis"], *data["hint_steps"], data["check_question"]])
    assert is_kazakh(text) == (lang == "kk"), text
    return data


# ------------------------------------------------------------------ 1. любые входы -> 200

@pytest.mark.parametrize("lang_in, expected", [
    ("KK", "kk"), ("Kk", "kk"), (" kk", "kk"), ("kz", "kk"), ("қаз", "kk"), ("Kazakh", "kk"),
    ("RU", "ru"), (" ru ", "ru"), ("rus", "ru"), ("русский", "ru"),
])
def test_language_variants(client, lang_in, expected):
    row = dict(KK if expected == "kk" else RU, language=lang_in)
    check_answer(client.post("/tutor", json=row), expected)


@pytest.mark.parametrize("lang_in", [None, "", "  ", "en", 5])
def test_language_unknown_detected_from_task(client, lang_in):
    check_answer(client.post("/tutor", json=dict(KK, language=lang_in)), "kk")
    check_answer(client.post("/tutor", json=dict(RU, language=lang_in)), "ru")


def test_language_missing_detected_from_task(client):
    row = dict(KK)
    row.pop("language")
    check_answer(client.post("/tutor", json=row), "kk")


@pytest.mark.parametrize("body", [
    {}, {"task": None}, {"subject": 1, "language": "ru", "task": 2 + 2, "correct_answer": 4,
                         "student_answer": 5.0},
    {"correct_answer": None, "student_answer": None, "task": "", "language": "ru"},
    {"subject": "", "language": "ru", "task": "", "correct_answer": "", "student_answer": ""},
    dict(RU, subject="астрофизика", extra={"a": [1, 2]}, foo=None),
    dict(RU, task=["список"], correct_answer={"x": 1}, student_answer=True),
    dict(RU, id=None), dict(RU, id=12.5), dict(RU, id=[1]),
])
def test_odd_bodies_200(client, body):
    check_answer(client.post("/tutor", json=body), body.get("language") or "ru")


@pytest.mark.parametrize("raw", [b"", b"null", b"[]", b"42", b'"text"', b"{not json",
                                 b'{"language": "kk", "task": "', b"\xff\xfe\x00",
                                 '﻿{"language":"kk","task":"x","correct_answer":"1","student_answer":"2"}'
                                 .encode("utf-8")])
def test_raw_bodies_200(client, raw):
    r = client.post("/tutor", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 200
    jsonschema.validate(r.json(), ANSWER_SCHEMA)


def test_raw_body_wrong_content_type(client):
    r = client.post("/tutor", content=json.dumps(KK, ensure_ascii=False).encode(),
                    headers={"content-type": "text/plain"})
    check_answer(r, "kk")


def test_internal_error_gives_fallback_in_language(client, monkeypatch):
    from app import server

    def boom(row):
        raise RuntimeError("boom")
    monkeypatch.setattr(server.tutor, "answer", boom)
    data = check_answer(client.post("/tutor", json=KK), "kk")
    assert data["diagnosis"] == FALLBACK["kk"]["diagnosis"]
    check_answer(client.post("/tutor", json=dict(RU, language=None)), "ru")


def test_no_leak_on_check_rows_with_odd_language(client):
    for row in CHECK[:20]:
        body = dict(row, language=row["language"].upper() + " ")
        data = check_answer(client.post("/tutor", json=body), row["language"])
        text = " ".join([data["diagnosis"], *data["hint_steps"], data["check_question"]])
        if row["student_answer"] != row["correct_answer"]:
            assert not leaks_answer(text, row["correct_answer"], row["task"]), row["id"]


def test_normalize_language_unit():
    assert normalize_language("Қазақша") == "kk"
    assert normalize_language(None, "Есепті шығар") == "kk"
    assert normalize_language(None, "Реши задачу") == "ru"
    assert normalize_language("xx") == "ru"


# ------------------------------------------------------------------ 2. язык ответа

class _Seq:
    """Отдаёт заготовленные ответы по очереди и запоминает запросы."""

    def __init__(self, *raws):
        self.raws, self.rows = list(raws), []

    def generate(self, row, fewshot):
        self.rows.append(row)
        return self.raws[min(len(self.rows), len(self.raws)) - 1]


def make(backend, budget=20.0) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend, t.budget = backend, budget
    return t


def test_looks_kazakh_same_as_bench():
    from bench.run_bench import looks_kazakh as bench_lk
    for s in ["Түбір", "Корень", "ІҢ", "abc", "", "сәлем"]:
        assert looks_kazakh(s) == bench_lk(s)


def test_wrong_language_retried_once_and_fixed():
    be = _Seq(RU_JSON, KK_JSON)
    out, raw = make(be).answer(KK)
    assert len(be.rows) == 2 and "_lang_note" in be.rows[1]
    assert out.diagnosis == json.loads(KK_JSON)["diagnosis"] and raw == KK_JSON


def test_right_language_no_retry():
    be = _Seq(KK_JSON)
    out, _ = make(be).answer(KK)
    assert len(be.rows) == 1 and is_kazakh(out.text())


def test_retry_also_wrong_gives_fallback_fields():
    be = _Seq(KK_JSON, KK_JSON)
    out, _ = make(be).answer(RU)
    assert len(be.rows) == 2
    assert not is_kazakh(out.text())
    assert out.diagnosis == FALLBACK["ru"]["diagnosis"]
    jsonschema.validate(out.to_dict(), ANSWER_SCHEMA)


def test_force_language_replaces_only_bad_fields():
    mixed = TutorAnswer("Производная найдена неверно.", ["Түбірлерді тексер", "Проверь знак"],
                        "Чему равна производная?")
    out = force_language(mixed, "ru")
    assert out.diagnosis == mixed.diagnosis and out.check_question == mixed.check_question
    assert out.hint_steps[0] == "Проверь знак" and len(out.hint_steps) == 2
    assert not is_kazakh(out.text())
    kk = force_language(TutorAnswer("Түбірлер саны қате.", ["Check the formula for the roots now",
                                                            "12x = πk"], "Неше түбір бар?"), "kk")
    assert kk.hint_steps[0] == "12x = πk" and is_kazakh(kk.text())


# ------------------------------------------------------------------ 3. обрезанный JSON

FULL = ('{"diagnosis": "Ошибка в знаке, \\"минус\\" потерян.", "hint_steps": ["Шаг один, с запятой", '
        '"Шаг два [скобки]", "Шаг три"], "check_question": "Какой знак у производной?"}')


@pytest.mark.parametrize("cut", range(1, len(FULL)))
def test_every_truncation_parses_or_none(cut):
    ans = repair_truncated(FULL[:cut])
    if ans is not None:
        full = json.loads(FULL)
        assert ans.diagnosis in ("", full["diagnosis"])
        assert all(h in full["hint_steps"] for h in ans.hint_steps)
        assert ans.check_question in ("", full["check_question"])


def test_truncated_keeps_closed_parts():
    raw = FULL[:FULL.index('"Шаг три"') + 5]
    ans = repair_truncated(raw)
    assert ans.diagnosis == 'Ошибка в знаке, "минус" потерян.'
    assert ans.hint_steps == ["Шаг один, с запятой", "Шаг два [скобки]"]
    assert ans.check_question == ""
    assert repair_truncated('{"diagnosis": "Обрыв посреди') is None  # закрытого нет: всё из запасных
    assert parse_or_repair('мусор ```json\n' + FULL[:60]).diagnosis.startswith("Ошибка")


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_truncated_through_tutor_filled_from_fallback(lang):
    row = RU if lang == "ru" else KK
    src = RU_JSON if lang == "ru" else KK_JSON
    cut = src[:src.index("check_question") + 25]
    out, _ = make(_Seq(cut)).answer(row)
    data = out.to_dict()
    jsonschema.validate(data, ANSWER_SCHEMA)
    assert data["diagnosis"] == json.loads(src)["diagnosis"]
    assert data["check_question"] in {FALLBACK[lang]["check"], *(v[lang][1] for v in SUBJECT_HINTS.values())}
    assert is_kazakh(out.text()) == (lang == "kk")


def test_max_tokens_env(monkeypatch):
    monkeypatch.delenv("MAX_NEW_TOKENS", raising=False)
    monkeypatch.delenv("LLAMA_MAX_TOKENS", raising=False)
    assert LlamaCppBackend().max_tokens == 320
    monkeypatch.setenv("LLAMA_MAX_TOKENS", "200")
    assert LlamaCppBackend().max_tokens == 200


# ------------------------------------------------------------------ 4. бюджет времени

class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class _Slow(_Seq):
    def __init__(self, clock, cost, *raws):
        super().__init__(*raws)
        self.clock, self.cost, self.timeouts = clock, cost, []

    def generate(self, row, fewshot, timeout=None):
        self.timeouts.append(timeout)
        self.clock.t += self.cost
        return super().generate(row, fewshot)


def test_slow_generation_skips_retry():
    clock = _Clock()
    be = _Slow(clock, 12.0, RU_JSON, KK_JSON)
    t = make(be)
    t.clock = clock
    out, _ = t.answer(KK)
    assert len(be.rows) == 1          # 12 + 12 > 20: повтора нет
    assert is_kazakh(out.text())      # запасной текст на нужном языке


def test_fast_generation_retries_with_remaining_timeout():
    clock = _Clock()
    be = _Slow(clock, 4.0, RU_JSON, KK_JSON)
    t = make(be)
    t.clock = clock
    out, _ = t.answer(KK)
    assert len(be.rows) == 2 and be.timeouts[1] == pytest.approx(16.0)
    assert out.diagnosis == json.loads(KK_JSON)["diagnosis"]


# ------------------------------------------------------------------ 5–6. entrypoint, Makefile, .dockerignore

def test_entrypoint_checks_health_and_env():
    sh = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    for var in ("LLAMA_THREADS:=$(llama_default_threads)", "LLAMA_CTX:=2048", "LLAMA_PARALLEL:=1",
                "LLAMA_EXTRA:="):
        assert var in sh
    assert "llama_server_args.sh" in sh and "$(llama_server_args)" in sh
    assert "kill -0" in sh and "exit 1" in sh
    assert sh.index("/health") < sh.index("uvicorn")


def _llama_args(**env) -> str:
    import os
    import shutil
    import subprocess
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("нет bash")
    full = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_")}
    full.update(env)
    out = subprocess.run([bash, "scripts/llama_server_args.sh"], cwd=ROOT, env=full,
                         capture_output=True, text=True, check=True)
    return out.stdout.split()


def test_llama_server_args_defaults_and_env():
    # по умолчанию 4 потока, но не больше доступных ядер (на 2-ядерной машине CI будет 2)
    import os
    want = str(min(4, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 4))
    got = _llama_args()
    assert got[:4] == ["--host", "127.0.0.1", "--port", "8081"] and got[4] == "-t"
    assert int(got[5]) <= 4 and (got[5] == want or os.name == "nt")
    assert got[6:] == "-c 2048 -np 1 --cache-ram 256 --log-disable".split()
    got = _llama_args(LLAMA_THREADS="3", LLAMA_CTX="4096", LLAMA_PARALLEL="2", LLAMA_EXTRA="--mlock")
    assert got == "--host 127.0.0.1 --port 8081 -t 3 -c 4096 -np 2 --cache-ram 256 --log-disable --mlock".split()


def test_makefile_official_flags():
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    line = next(ln for ln in mk.splitlines() if ln.strip().startswith("docker run") and "8000:8000" in ln)
    for flag in ("--cpus=4", "--cpuset-cpus=0-3", "--memory=8g", "--memory-swap=8g", "--read-only",
                 "--tmpfs /tmp:size=512m", "-p 8000:8000"):
        assert flag in line


def test_dockerignore_keeps_runtime_files():
    ign = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert "!models/model.gguf" in ign and ".git" in ign
    for needed in ("app", "web", "prompts", "data/train.csv", "docker"):
        assert needed not in ign
