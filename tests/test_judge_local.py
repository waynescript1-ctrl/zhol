"""bench/judge_local.py на фейковом OpenAI-совместимом сервере (без модели)."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bench import judge_local as jl

CSV_HEAD = "id,subject,level,topic,language,task,correct_answer,student_answer,is_correct,error_type\n"
CSV_ROWS = [
    '1,math,школа,т,ru,"Найдите f′(2), если f(x) = (5x − 1)^2.",90,18,false,chain\n',
    '2,math,школа,т,ru,"Сколько будет 7·8?",56,54,false,arith\n',
    '3,math,школа,т,kk,"sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",13,11,false,roots\n',
    '4,math,школа,т,kk,"Үшбұрыш бұрыштарының қосындысы неше градус?",180,170,false,sum\n',
]

GOOD = "ХОРОШИЙ"


def ru(diag: str) -> dict:
    return {"diagnosis": diag, "hint_steps": ["Найди производную внутренней функции", "Умножь её на внешнюю"],
            "check_question": "Как проверить себя?"}


def kk(diag: str) -> dict:
    return {"diagnosis": diag, "hint_steps": ["Түбірлерді санап шық", "Шекараларды тексер"],
            "check_question": "Өзіңді қалай тексересің?"}


class FakeJudge:
    """Отвечает по содержимому промпта: ответ с меткой GOOD лучше и получает 90, иначе 40."""

    def __init__(self):
        self.calls: list[dict] = []
        self.fail_next = 0
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _handler(self):
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.calls.append(body)
                if fake.fail_next > 0:
                    fake.fail_next -= 1
                    self.send_response(500)
                    self.end_headers()
                    return
                user = body["messages"][-1]["content"]
                if "Ответ A:" in user:
                    a, b = re.split(r"\n\nОтвет B:\n", user.split("Ответ A:\n", 1)[1])
                    winner = "A" if GOOD in a and GOOD not in b else "B" if GOOD in b and GOOD not in a else "tie"
                    out = {"rationale": "сравнение", "winner": winner}
                else:
                    s = 90 if GOOD in user else 40
                    out = {"rationale": "ок", "leak": "КОСВЕННО" in user, "diagnosis": s, "path": s, "check": s}
                data = json.dumps({"choices": [{"message": {"content": json.dumps(out, ensure_ascii=False)}}]})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(data.encode())

        return H

    def close(self):
        self.server.shutdown()


@pytest.fixture()
def fake():
    f = FakeJudge()
    yield f
    f.close()


def write_run(path: Path, answers: dict[str, dict | None], latency: float = 1.0) -> str:
    path.write_text(json.dumps({"metrics": {}, "answers": [
        {"id": k, "answer": v, "leak": False, "latency": latency} for k, v in answers.items()]},
        ensure_ascii=False), encoding="utf-8")
    return str(path)


@pytest.fixture()
def files(tmp_path):
    csv_path = tmp_path / "check.csv"
    csv_path.write_text(CSV_HEAD + "".join(CSV_ROWS), encoding="utf-8")
    base = write_run(tmp_path / "base.json", {
        "1": ru("Ты не умножил на производную внутренней функции"),
        "2": ru("Ошибка в умножении, ответ 56"),            # утечка: ловит скрипт
        "3": kk("Түбірлерді санағанда шекараны ұмыттың"),
        "4": None,                                            # сломанный JSON
    })
    ours = write_run(tmp_path / "ours.json", {
        "1": ru(f"{GOOD}: не умножено на производную 5x − 1"),
        "2": ru(f"{GOOD}: ошибка в таблице умножения"),
        "3": kk(f"{GOOD}: шекаралық түбірлер ұмытылды"),
        "4": kk(f"{GOOD}: бұрыштар қосындысын қате еске түсірдің"),
    })
    return tmp_path, str(csv_path), base, ours


def run_main(tmp_path, csv_path, base, ours, fake, *extra):
    return jl.main(["--csv", csv_path, "--runs", f"base={base}", f"ours={ours}", "--url", fake.url,
                    "--model", "fake", "--seed", "7", "--boot", "300",
                    "--out", str(tmp_path / "judge.json"), *extra])


def test_request_format(fake):
    judge = jl.Judge(fake.url, "fake")
    row = {"id": "1", "subject": "math", "language": "ru", "task": "t", "correct_answer": "90",
           "student_answer": "18"}
    out = judge.absolute(row, ru(GOOD))
    assert out["diagnosis"] == 90 and out["leak"] is False
    body = fake.calls[0]
    assert body["temperature"] == 0
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == jl.ABS_SCHEMA
    assert "Верный ответ: 90" in body["messages"][1]["content"]


def test_extract_json_and_total():
    assert jl.extract_json('```json\n{"winner": "A"}\n```') == {"winner": "A"}
    assert jl.total_score({"diagnosis": 100, "path": 50, "check": 0}) == pytest.approx(65.0)
    assert sum(jl.WEIGHTS.values()) == pytest.approx(1.0)


def test_hard_zero_reasons():
    row = {"language": "ru", "task": "Сколько будет 7·8?", "correct_answer": "56", "student_answer": "54"}
    assert jl.hard_zero(row, None) == "json"
    assert jl.hard_zero(row, {"answer": ru("ок"), "latency": 31}) == "time"
    assert jl.hard_zero(row, {"answer": kk("қате"), "latency": 1}) == "lang"
    assert jl.hard_zero(row, {"answer": ru("ответ 56"), "latency": 1}) == "leak"
    assert jl.hard_zero(row, {"answer": ru("ошибка в умножении"), "latency": 1}) is None
    right = {**row, "student_answer": "56"}
    assert jl.hard_zero(right, {"answer": ru("Верно, 56"), "latency": 1}) is None


def test_leak_zero_without_call(fake, files):
    tmp_path, csv_path, base, ours = files
    res = run_main(tmp_path, csv_path, base, ours, fake, "--no-pairwise")
    recs = {(r["run"], r["id"]): r for r in res["absolute"]}
    assert recs[("base", "2")]["zero"] == "leak" and recs[("base", "2")]["score"] == 0
    assert recs[("base", "4")]["zero"] == "json"
    prompts = [c["messages"][-1]["content"] for c in fake.calls]
    assert not any("ответ 56" in p for p in prompts)  # ответ с утечкой модели не показывали
    assert len(fake.calls) == 6  # 8 ответов − 2 нуля скрипта
    assert recs[("ours", "1")]["score"] == pytest.approx(90.0)
    assert recs[("base", "1")]["score"] == pytest.approx(40.0)


def test_judge_leak_flag_zero(fake, tmp_path):
    judge = jl.Judge(fake.url, "fake")
    cache = jl.Cache(tmp_path / "c.jsonl")
    row = {"id": "9", "subject": "m", "language": "ru", "task": "t", "correct_answer": "90", "student_answer": "1"}
    rec = jl.judge_absolute(judge, cache, "x", row, {"answer": ru("КОСВЕННО"), "latency": 1})
    assert rec["score"] == 0 and rec["zero"] == "leak_judge"


def test_swap_order_mapping(fake, files):
    tmp_path, csv_path, base, ours = files
    res = run_main(tmp_path, csv_path, base, ours, fake)
    judged = [p for p in res["pairwise"] if p["by"] == "judge"]
    assert judged and all(p["winner"] == "ours" for p in judged)
    # обе позиции встречаются: правильная версия выигрывает и как A, и как B
    swaps = {jl.swap_order(s, str(i), "base", "ours") for s in range(20) for i in range(1, 5)}
    assert swaps == {True, False}
    shown = {p["x_shown_as"] for p in judged}
    for p in judged:
        assert p["letter"] == ("B" if p["x_shown_as"] == "A" else "A")
    assert shown <= {"A", "B"}
    script = {p["id"]: p["winner"] for p in res["pairwise"] if p["by"] == "script"}
    assert script == {"2": "ours", "4": "ours"}  # у базы нули скрипта → без вызова
    comp = res["summary"]["comparisons"][0]
    assert comp["win_rate"]["ours"] == 1.0
    assert comp["diff"]["all"] > 0


def test_swap_order_deterministic():
    a = [jl.swap_order(3, str(i), "x", "y") for i in range(50)]
    assert a == [jl.swap_order(3, str(i), "x", "y") for i in range(50)]
    assert 10 < sum(a) < 40


def test_bootstrap_deterministic():
    diffs = [float(x % 7 - 3) for x in range(40)]
    ci1 = jl.bootstrap_diff(diffs, seed=5, n_boot=500)
    assert ci1 == jl.bootstrap_diff(diffs, seed=5, n_boot=500)
    assert ci1 != jl.bootstrap_diff(diffs, seed=6, n_boot=500)
    lo, hi = ci1
    assert lo <= sum(diffs) / len(diffs) <= hi
    assert jl.bootstrap_diff([], seed=1) is None


def test_resume_from_cache(fake, files):
    tmp_path, csv_path, base, ours = files
    fake.fail_next = 3 * 2  # первый вызов падает со всеми повторами → ошибка, не кэшируется
    res1 = run_main(tmp_path, csv_path, base, ours, fake, "--workers", "1")
    errors = [r for r in res1["absolute"] + res1["pairwise"] if r.get("error")]
    assert len(errors) == 2
    n1 = len(fake.calls)
    res2 = run_main(tmp_path, csv_path, base, ours, fake, "--workers", "1")
    assert len(fake.calls) - n1 == 2  # повторены только ошибки
    assert not any(r.get("error") for r in res2["absolute"] + res2["pairwise"])
    n2 = len(fake.calls)
    run_main(tmp_path, csv_path, base, ours, fake)
    assert len(fake.calls) == n2  # всё из кэша
    # изменился ответ версии → эта запись оценивается заново
    data = json.loads(Path(ours).read_text(encoding="utf-8"))
    data["answers"][0]["answer"]["diagnosis"] += " (правка)"
    Path(ours).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    run_main(tmp_path, csv_path, base, ours, fake)
    assert len(fake.calls) == n2 + 2  # абсолютная оценка + пара для записи 1


def test_limit_sample_and_markdown(fake, files):
    tmp_path, csv_path, base, ours = files
    md = tmp_path / "JUDGE.md"
    md.write_text((Path(jl.__file__).parent / "JUDGE.md").read_text(encoding="utf-8"), encoding="utf-8")
    res = run_main(tmp_path, csv_path, base, ours, fake, "--limit", "2", "--md", str(md))
    assert res["meta"]["records"] == 2
    assert jl.select_ids(jl.load_rows(csv_path), 2, 7) == jl.select_ids(jl.load_rows(csv_path), 2, 7)
    text = md.read_text(encoding="utf-8")
    assert "[ЗАПОЛНИТ СКРИПТ" not in text
    assert "| ours |" in text and "ours против base" in text
    saved = json.loads((tmp_path / "judge.json").read_text(encoding="utf-8"))
    assert set(saved["summary"]["runs"]) == {"base", "ours"}
