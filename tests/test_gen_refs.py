"""Конвейер синтетических эталонов: фильтры, самопроверка учителя, продолжение с места,
итоговый набор и объединение с train.csv. Учитель — заглушка на http.server, без модели."""

from __future__ import annotations

import csv
import json
import sys
import threading
from pathlib import Path

import pytest

SYNTH = Path(__file__).resolve().parent.parent / "data" / "synth"
sys.path.insert(0, str(SYNTH))

import check_pipeline as cp  # noqa: E402
import gen_refs as g  # noqa: E402
import merge_train as m  # noqa: E402
from stub_teacher import Stub, make_server, mode_of, verify_wrong  # noqa: E402

TRAIN = g.read_csv(g.TRAIN)
BOUNDS = g.length_bounds(TRAIN)


def _good(lang: str, correct: bool) -> dict:
    flag = "true" if correct else "false"
    return next(r for r in TRAIN if r["language"] == lang and r["is_correct"] == flag
                and g.validate(g.row_obj(r), r, BOUNDS) is None
                and g.leaks_answer(f"x {r['correct_answer']} x", r["correct_answer"], r["task"]))


RU_WRONG, KK_WRONG = _good("ru", False), _good("kk", False)
RU_RIGHT, KK_RIGHT = _good("ru", True), _good("kk", True)


def check(row: dict, **change) -> str | None:
    obj = {**g.row_obj(row), **change}
    return g.validate(obj, row, BOUNDS)


# ---------- фильтры одной строки ----------

@pytest.mark.parametrize("row", [RU_WRONG, KK_WRONG, RU_RIGHT, KK_RIGHT])
def test_reference_passes(row):
    assert check(row) is None


def test_json_schema():
    assert g.validate(None, RU_WRONG, BOUNDS).startswith("json")
    assert g.validate(g.parse("не json"), RU_WRONG, BOUNDS).startswith("json")
    extra = {**g.row_obj(RU_WRONG), "answer": "5"}
    assert g.validate(extra, RU_WRONG, BOUNDS).startswith("json")
    assert check(RU_WRONG, hint_steps="один шаг").startswith("json")
    assert check(RU_WRONG, diagnosis="  ").startswith("json")


def test_parse_strips_thinking():
    raw = "<think>сначала подумаю {\"x\": 1}</think>" + g.reference_json(RU_WRONG)
    assert g.parse(raw) == g.row_obj(RU_WRONG)


def test_steps_count_and_question_mark():
    steps = g.row_obj(RU_WRONG)["hint_steps"]
    assert check(RU_WRONG, hint_steps=steps[:1]).startswith("format: шагов 1")
    five = [f"Шаг номер {i}: выпиши данные и подумай над формулой" for i in "абвгд"]
    assert check(RU_WRONG, hint_steps=five).startswith("format: шагов 5")
    q = g.row_obj(RU_WRONG)["check_question"].replace("?", ".")
    assert check(RU_WRONG, check_question=q) == "format: в проверочном вопросе нет «?»"


@pytest.mark.parametrize("row", [RU_WRONG, KK_WRONG, RU_RIGHT, KK_RIGHT])
def test_leak_every_field_also_for_right_student(row):
    ans = row["correct_answer"]
    obj = g.row_obj(row)
    steps = obj["hint_steps"][:-1] + [obj["hint_steps"][-1] + f" = {ans}"]
    assert check(row, hint_steps=steps).startswith("leak: верный ответ в hint_steps")
    assert check(row, diagnosis=obj["diagnosis"] + f" Итог {ans}.").startswith("leak")
    # вопрос строже: число ответа перед «?» — уже подсказка
    q = obj["check_question"].rstrip("?") + f", например {ans}?"
    assert check(row, check_question=q) == "leak: верный ответ в check_question"


def test_language_per_field():
    ru_steps = g.row_obj(RU_WRONG)["hint_steps"]
    # одна казахская фраза в диагнозе не спасает русские шаги
    assert check(KK_WRONG, hint_steps=ru_steps).startswith("lang")
    kk_step = g.row_obj(KK_WRONG)["hint_steps"][0]
    assert check(RU_WRONG, hint_steps=[kk_step, *ru_steps[1:]]).startswith("lang")


def test_mixed_scripts_and_cjk():
    d = g.row_obj(RU_WRONG)["diagnosis"]
    assert check(RU_WRONG, diagnosis="Kатализатор " + d).startswith("script: латиница")
    assert check(RU_WRONG, diagnosis=d + " 计算").startswith("script: иероглифы")
    # обычные формулы с латиницей — не смешение
    assert g.bad_script("Запиши F = ma и выведи a через F и m") is None


def test_right_student_diagnosis():
    d = g.row_obj(RU_RIGHT)["diagnosis"]
    body = d.split(":", 1)[1].strip()
    assert check(RU_RIGHT, diagnosis=body).startswith("style: ответ верный")
    assert check(RU_RIGHT, diagnosis="Верно: но в решении есть ошибка в знаке.") \
        == "style: ответ верный, а диагноз говорит об ошибке"
    assert check(KK_RIGHT, diagnosis="Дұрыс: бірақ сен бір жерде қателестің.") \
        == "style: ответ верный, а диагноз говорит об ошибке"


def test_wrong_student_diagnosis():
    d = g.row_obj(RU_WRONG)["diagnosis"]
    assert check(RU_WRONG, diagnosis="Верно: " + d).startswith("style: ответ ученика неверный")
    assert check(RU_WRONG, diagnosis="Твой ответ верный, но запись неаккуратная, проверь единицы.") \
        .startswith("style: ответ ученика неверный")
    kd = g.row_obj(KK_WRONG)["diagnosis"]
    assert check(KK_WRONG, diagnosis="Жауабың дұрыс. " + kd).startswith("style")
    # «не верно» и «дұрыс емес» — это не подтверждение
    assert not g.OK_TALK["kk"].search("Сенің жауабың дұрыс емес")


def test_length_bounds_from_train():
    lo, hi = BOUNDS[("ru", "diagnosis")]
    assert 0 < lo < hi < 300
    long = "Ты перепутал формулу и подставил неверные данные в выражение. " * 4
    assert check(RU_WRONG, diagnosis=long).startswith("length: diagnosis")
    assert check(RU_WRONG, check_question="Почему?").startswith("length: check")


def test_near_duplicate_steps_in_row():
    s = g.row_obj(RU_WRONG)["hint_steps"][0]
    assert check(RU_WRONG, hint_steps=[s, s + "."]).startswith("dup")


# ---------- самопроверка ----------

@pytest.mark.parametrize("got,correct,ok", [
    ("−0,19", "-0.19", True),
    ("1203,94", "1203,9", True),
    ("Ответ: 1204", "1203,9", True),
    ("1210", "1203,9", False),
    ("x = 5", "5", True),
    ("0,2778", "5/18", True),
    ("(-4;28)", "(−4; 28)", True),
    ("(−4; 30)", "(−4; 28)", False),
    ("100101", "100101", True),
    ("734665", "734664", True),
    ("6", "5", False),
    ("100100", "100101", False),
    ("", "5", False),
])
def test_answers_agree(got, correct, ok):
    assert g.answers_agree(got, correct) is ok


def test_verify_prompt_hides_answers():
    text = json.dumps(g.verify_messages(RU_WRONG), ensure_ascii=False)
    assert RU_WRONG["task"] in text
    assert "Верный ответ" not in text and "Ответ ученика" not in text


def test_teacher_body_thinking_flag():
    t = g.Teacher("http://x", "m", 1, 1, 0.3, 600)
    assert t.body([])["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_effort" not in t.body([])
    t = g.Teacher("http://x", "m", 1, 1, 0.3, 600, thinking=True, reasoning_effort="low")
    b = t.body([], schema=g.VERIFY_SCHEMA, name="solve", max_tokens=50, temperature=0.0)
    assert b["chat_template_kwargs"] == {"enable_thinking": True}
    assert b["reasoning_effort"] == "low" and b["max_tokens"] == 50 and b["temperature"] == 0.0
    assert b["response_format"]["json_schema"]["name"] == "solve"


def test_server_down_row_not_written():
    t = g.Teacher("http://127.0.0.1:9/v1/chat/completions", "m", 2, 1, 0.3, 100)
    ok, rec = g.process(RU_WRONG, t, g.FewShotPool(TRAIN), 1, 1, verify=True)
    assert ok is None and rec["reason"].startswith("http")


# ---------- фильтры набора ----------

def _row(i, lang, topic, hints, correct="false"):
    return {**{c: "" for c in g.COLUMNS}, "id": str(i), "language": lang, "topic": topic,
            "ref_hints": hints, "is_correct": correct, "subject": "math"}


def test_dedup_near_identical_hints():
    rows = [_row(1, "ru", "t", "Найди 12 процентов от суммы | Прибавь к сумме"),
            _row(2, "ru", "t", "Найди 15 процентов от суммы | Прибавь к сумме"),
            _row(3, "ru", "t", "Запиши формулу сложных процентов | Подставь число лет"),
            _row(4, "kk", "t", "Найди 12 процентов от суммы | Прибавь к сумме")]
    kept, dropped = g.dedup(rows)
    assert [r["id"] for r in kept] == ["1", "3"] and [r["id"] for r in dropped] == ["2", "4"]


def test_balance_ru_kk_per_topic():
    rows = [_row(i, "ru", "a", f"h{i}") for i in range(3)] + [_row(10, "kk", "a", "h")] \
        + [_row(20 + i, lang, "b", "h") for i, lang in enumerate(["ru", "kk", "ru", "kk"])] \
        + [_row(30, "ru", "c", "h")]
    kept, dropped = g.balance(rows)
    by = {(r["topic"], r["language"]) for r in kept}
    assert len(kept) == 6 and ("c", "ru") not in by
    assert sum(r["language"] == "ru" for r in kept) == 3
    kept, _ = g.balance(rows, per_topic_cap=1)
    assert len(kept) == 4


def test_finalize_report_counts():
    acc = [{**RU_WRONG, "id": "1"}, {**KK_WRONG, "id": "2"}, {**RU_WRONG, "id": "3"},
           {**KK_WRONG, "id": "4", "ref_check": "Без вопроса."}]
    rej = [{"id": "5", "reason": "leak: верный ответ в diagnosis"},
           {"id": "6", "reason": "verify: учитель получил «1», верный «2»"}]
    final, rep = g.finalize(acc, rej, 7, BOUNDS)
    assert rep["rejected_generation"] == {"leak": 1, "verify": 1}
    assert rep["rejected_refilter"] == {"format": 1}
    assert rep["rejected_near_duplicate"] == 1
    assert rep["not_processed"] == 1
    assert rep["final"] == len(final) and rep["final_by_language"].get("ru", 0) \
        == rep["final_by_language"].get("kk", 0)
    json.dumps(rep, ensure_ascii=False)


def test_interleave_mixes_topics_and_languages():
    rows = [_row(i, lang, t, "") for t in "ab" for lang in ("ru", "kk") for i in range(3)]
    first = g.interleave(rows)[:4]
    assert {(r["topic"], r["language"]) for r in first} == \
        {("a", "ru"), ("a", "kk"), ("b", "ru"), ("b", "kk")}


# ---------- весь путь на заглушке, с обрывом ----------

@pytest.fixture()
def stub_url():
    stub = Stub()
    server = make_server(0, stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield stub, f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
    server.shutdown()


def test_end_to_end_resume_after_crash(tmp_path, stub_url):
    stub, url = stub_url
    rows = cp.pick_rows(12)
    tasks = tmp_path / "tasks.csv"
    g.write_csv(tasks, [{**r, "ref_diagnosis": "", "ref_hints": "", "ref_check": ""} for r in rows],
                g.COLUMNS)
    out, rej = tmp_path / "out.csv", tmp_path / "rej.csv"
    common = ["--tasks", str(tasks), "--out", str(out), "--rejected", str(rej), "--url", url,
              "--timeout", "10", "--verify", "--final", str(tmp_path / "final.csv"),
              "--report", str(tmp_path / "report.json")]
    assert g.main(common + ["--limit", "10"]) == 0
    first = g.read_csv(out)
    assert first, "хоть одна строка должна быть принята"
    # обрыв посреди записи: последняя строка выхода недописана
    data = out.read_bytes()
    out.write_bytes(data[: len(data) - 40])
    cut_id = first[-1]["id"]

    assert g.main(common) == 0
    acc, bad = g.read_csv(out), g.read_csv(rej)
    ids = [r["id"] for r in acc] + [r["id"] for r in bad]
    assert sorted(ids) == sorted(r["id"] for r in rows)          # всё обработано, без дублей
    assert cut_id in ids                                          # обрезанная строка сделана заново
    for r in acc:
        assert not verify_wrong(r["id"]) and cp.EXPECT[mode_of(r["id"])][0]
        assert g.validate(g.row_obj(r), r) is None
    for r in bad:
        want = "verify" if verify_wrong(r["id"]) else cp.EXPECT[mode_of(r["id"])][1]
        assert r["reason"].startswith(want), (r["id"], r["reason"])
    with open(out, encoding="utf-8") as f:
        assert next(csv.reader(f)) == g.COLUMNS
    assert all(b["chat_template_kwargs"] == {"enable_thinking": False} for b in stub.bodies)
    rep = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert rep["processed"] == len(rows) and rep["final"] == len(g.read_csv(tmp_path / "final.csv"))

    # третий запуск ничего не делает
    n_calls = len(stub.bodies)
    assert g.main(common) == 0
    assert len(stub.bodies) == n_calls


def test_check_pipeline_script():
    assert cp.main() == 0


# ---------- объединение с train.csv ----------

def test_merge_share_and_balance(tmp_path):
    train = [{**r} for r in TRAIN[:6]]
    synth = [{**_row(50000 + i, "ru" if i % 2 else "kk", f"t{i % 3}", f"h{i}")} for i in range(20)]
    synth.append({**_row(int(train[0]["id"]), "ru", "t0", "clash")})
    rows, info = m.merge(train, synth, 0.5)
    assert info["synth_used"] == 6 and info["id_clash_skipped"] == 1
    used = rows[6:]
    assert sum(r["language"] == "ru" for r in used) == 3
    assert len({r["topic"] for r in used}) == 3
    rows, info = m.merge(train, synth, 0.9)
    assert info["synth_used"] == 20 and "note" in info
    rows, info = m.merge(train, synth, None)
    assert info["synth_used"] == 20
    with pytest.raises(ValueError):
        m.merge(train, synth, 1.0)


def test_merge_cli_writes_train_format(tmp_path):
    synth = tmp_path / "s.csv"
    g.write_csv(synth, [{**RU_WRONG, "id": "90001"}, {**KK_WRONG, "id": "90002"}], g.COLUMNS)
    out = tmp_path / "m.csv"
    assert m.main(["--synth", str(synth), "--out", str(out), "--shuffle"]) == 0
    with open(out, encoding="utf-8") as f:
        assert next(csv.reader(f)) == g.COLUMNS
    assert len(g.read_csv(out)) == len(TRAIN) + 2


def test_repair_drops_cut_multiline_record(tmp_path):
    p = tmp_path / "rej.csv"
    recs = [{**{c: "" for c in g.REJECT_COLUMNS}, "id": str(i), "reason": "leak: x",
             "raw": "{\n\"a\": 1\n}"} for i in (1, 2)]
    g.write_csv(p, recs, g.REJECT_COLUMNS)
    data = p.read_bytes()
    p.write_bytes(data[: data.rfind(b"a\"\"")])          # обрыв внутри поля raw второй записи
    assert [r["id"] for r in g.repair(p, g.REJECT_COLUMNS, "reason")] == ["1"]
    assert [r["id"] for r in g.read_csv(p)] == ["1"]     # файл переписан без обрывка
