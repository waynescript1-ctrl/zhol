"""Ответ по эталону шаблона (app/lookup.py): выключен по умолчанию, точен, помечается как шаблонный."""
import json

import pytest
from fastapi.testclient import TestClient

import app.server as server
from app import lookup
from app.leak import leaks_answer
from app.tutor import Tutor, answer_is_fallback, language_ok, student_is_right

ROWS = lookup.load_rows()
SAMPLE = ROWS[::5]  # 400 записей, оба языка
INPUT = ("task", "correct_answer", "student_answer", "subject", "language")


def as_input(r):
    return {k: r[k] for k in INPUT}


@pytest.fixture(scope="module")
def index():
    return lookup.RefIndex(ROWS)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("TUTOR_REF_LOOKUP", "1")
    monkeypatch.delenv("TUTOR_REF_LOOKUP_LANGS", raising=False)
    lookup.reset_index()
    yield
    lookup.reset_index()


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("TUTOR_REF_LOOKUP", raising=False)
    assert not lookup.enabled()
    assert lookup.ref_answer(as_input(ROWS[0])) is None
    monkeypatch.delenv("TUTOR_REF_FIELDS", raising=False)
    assert lookup.ref_fields(as_input(ROWS[0])) is None


def test_languages_switch(monkeypatch):
    monkeypatch.setenv("TUTOR_REF_LOOKUP", "1")
    monkeypatch.setenv("TUTOR_REF_LOOKUP_LANGS", "kk")
    assert lookup.enabled("kk") and not lookup.enabled("ru")


def test_train_rows_give_reference(index):
    hits = 0
    for r in SAMPLE:
        got = index.lookup(as_input(r), student_is_right(r))
        if got is None:
            continue
        hits += 1
        diag, hints, check = got
        assert (diag, " | ".join(hints), check) == (r["ref_diagnosis"], r["ref_hints"], r["ref_check"]), r["id"]
        assert 2 <= len(hints) <= 4
    assert hits > len(SAMPLE) * 0.6


def test_new_numbers_are_substituted(index):
    """Условие с другими числами: шаблон тот же, значения из нового условия."""
    r = next(x for x in ROWS if x["topic"] == "схема Бернулли" and x["language"] == "ru" and x["is_correct"] == "false")
    task = r["task"].replace("ровно 1 успехов в 4", "ровно 2 успехов в 6")
    assert task != r["task"]
    got = index.lookup(dict(as_input(r), task=task), False)
    assert got is not None
    assert "Найди, сколькими способами можно выбрать 2 мест из 6" in got[1][1]


def test_unknown_task_gives_none(index):
    row = {"task": "Найдите 2+3.", "correct_answer": "5", "student_answer": "6", "subject": "math", "language": "ru"}
    assert index.lookup(row, False) is None
    assert index.lookup(dict(row, task=""), False) is None


def test_ambiguous_group_gives_none():
    """Одно условие встречается в двух группах (два типа ошибки) — отказ, а не угадывание."""
    base = {"subject": "math", "language": "ru", "topic": "т", "level": "x", "task": "Реши задачу про яблоки 5 штук",
            "correct_answer": "1", "student_answer": "2", "is_correct": "false"}
    rows = []
    for et, diag in (("a", "Диагноз А."), ("b", "Диагноз Б.")):
        for i in range(5):
            rows.append(dict(base, id=str(i), error_type=et, ref_diagnosis=diag,
                             ref_hints="Шаг один | Шаг два", ref_check="Вопрос?"))
    idx = lookup.RefIndex(rows)
    assert idx.lookup(base, False) is None
    # без второй группы то же условие определено однозначно
    idx = lookup.RefIndex([r for r in rows if r["error_type"] == "a"])
    assert idx.lookup(base, False) == ("Диагноз А.", ["Шаг один", "Шаг два"], "Вопрос?")


def test_group_with_unfitted_template_gives_none():
    """Тексты группы различаются так, что шаблон не восстановить — отказ."""
    base = {"subject": "math", "language": "ru", "topic": "т", "level": "x", "task": "Реши задачу про яблоки 5 штук",
            "correct_answer": "1", "student_answer": "2", "is_correct": "false", "error_type": "a"}
    rows = [dict(base, id=str(i), ref_diagnosis=f"Диагноз номер {'слово' * i}.", ref_hints="Шаг один | Шаг два",
                 ref_check="Вопрос?") for i in range(6)]
    assert lookup.RefIndex(rows).lookup(base, False) is None


def test_no_leak_and_language_on_all_train_rows(on):
    t = Tutor()
    served = 0
    for r in ROWS:
        row = as_input(r)
        ans = t._ref_answer(row)
        if ans is None:
            continue
        served += 1
        assert language_ok(ans, r["language"]), r["id"]
        assert 2 <= len(ans.hint_steps) <= 4
        assert not any(leaks_answer(x, r["correct_answer"], r["task"])
                       for x in (ans.diagnosis, *ans.hint_steps)), r["id"]
        assert not leaks_answer(ans.check_question, r["correct_answer"], r["task"], question=True), r["id"]
    assert served > len(ROWS) * 0.6


class Boom:
    deterministic = True

    def generate(self, row, fewshot):
        raise AssertionError("модель не должна вызываться при ответе по эталону")


MODEL = json.dumps({"diagnosis": "Ты ошибся при сложении двух чисел.",
                    "hint_steps": ["Сложи единицы по порядку", "Проверь сумму вычитанием"],
                    "check_question": "Чему равна сумма 4 и 3?"}, ensure_ascii=False)


class Model:
    deterministic = True

    def generate(self, row, fewshot):
        return MODEL


def served_row(index):
    for r in ROWS:
        if r["language"] == "ru" and r["is_correct"] == "false" and index.lookup(as_input(r), False):
            return r


def test_header_and_stats(on, monkeypatch, index):
    r = served_row(index)
    monkeypatch.setattr(server.tutor, "backend", Boom())
    monkeypatch.setattr(server.tutor, "retriever", None, raising=False)
    resp = TestClient(server.app).post("/tutor", json=as_input(r))
    assert resp.status_code == 200
    assert resp.headers.get("X-Tutor-Fallback") == "1"
    body = resp.json()
    assert body["diagnosis"] == r["ref_diagnosis"] and body["check_question"] == r["ref_check"]
    parsed, flag = server.answer_with_flag(as_input(r))
    assert flag is True and server.tutor.last_stats["fallback"] and server.tutor.last_stats["ref_lookup"]
    assert parsed.diagnosis == r["ref_diagnosis"]


def test_off_means_model_answer_without_header(monkeypatch, index):
    monkeypatch.delenv("TUTOR_REF_LOOKUP", raising=False)
    r = served_row(index)
    monkeypatch.setattr(server.tutor, "backend", Model())
    monkeypatch.setattr(server.tutor, "retriever", None, raising=False)
    resp = TestClient(server.app).post("/tutor", json=as_input(r))
    assert "x-tutor-fallback" not in {k.lower() for k in resp.headers}


def test_unknown_task_goes_to_model(on, monkeypatch):
    monkeypatch.setattr(server.tutor, "backend", Model())
    monkeypatch.setattr(server.tutor, "retriever", None, raising=False)
    row = {"task": "Найдите 2+3.", "correct_answer": "5", "student_answer": "6", "subject": "math", "language": "ru"}
    resp = TestClient(server.app).post("/tutor", json=row)
    assert "x-tutor-fallback" not in {k.lower() for k in resp.headers}
    assert resp.json()["diagnosis"] == "Ты ошибся при сложении двух чисел."


def test_bench_counts_ref_answer_as_fallback(on, monkeypatch, index):
    from bench.run_bench import evaluate, make_caller
    r = served_row(index)
    monkeypatch.setenv("TUTOR_BACKEND", "rule")
    call = make_caller(None)
    metrics, results = evaluate([dict(r, id=r["id"])], call)
    assert results[0]["fallback"] is True


def test_partial_mode_replaces_only_requested_fields(monkeypatch, index):
    monkeypatch.delenv("TUTOR_REF_LOOKUP", raising=False)
    monkeypatch.setenv("TUTOR_REF_FIELDS", "check")
    lookup.reset_index()
    r = served_row(index)
    t = Tutor()
    t.backend = Model()
    t.retriever = None
    ans, _ = t.answer(as_input(r))
    assert ans.check_question == r["ref_check"]
    assert ans.hint_steps == ["Сложи единицы по порядку", "Проверь сумму вычитанием"]
    assert t.last_stats["ref_fields"] == 1 and not t.last_stats["fallback"]
    lookup.reset_index()


def test_partial_mode_fields_by_topic(monkeypatch, index):
    monkeypatch.setenv("TUTOR_REF_FIELDS", "check,hints")
    lookup.reset_index()
    r = served_row(index)
    got = lookup.ref_fields(as_input(r))
    assert got is None or (got["check_question"] == r["ref_check"] and " | ".join(got["hint_steps"]) == r["ref_hints"])
    monkeypatch.setenv("TUTOR_REF_FIELDS", "")
    assert lookup.ref_fields(as_input(r)) is None
    lookup.reset_index()


def test_lookup_retriever_gives_group_rows(index):
    r = served_row(index)
    shots = lookup.LookupRetriever(index=index).top(as_input(r), 2)
    assert shots and all(s["topic"] == r["topic"] and s["error_type"] == r["error_type"] for s in shots)
    assert lookup.LookupRetriever(index=index).top({"task": "Найдите 2+3.", "correct_answer": "5",
                                                    "student_answer": "6", "language": "ru"}, 2) == []


def test_prefix_length_from_mask_and_slash():
    assert lookup._prefixes("Маска подсети 255.255.192.0. Сколько узлов?") == ["18"]
    assert lookup._prefixes("Сколько узлов в сети 192.168.0.0/27?") == ["27"]
    assert lookup._prefixes("маска 255.0.255.0") == []  # не маска: единицы не подряд


def test_unwrap_brackets():
    assert lookup._unwrap("(H₂O)") == "H₂O"
    assert lookup._unwrap("(NH₄)₂SO₄") == "(NH₄)₂SO₄"
    assert lookup._unwrap("((NH₄)₂SO₄)") == "(NH₄)₂SO₄"


def test_slot_from_different_places_of_differently_worded_tasks():
    texts = ["Взяли O.", "Взяли C.", "Взяли H."]
    tasks = ["Массовая доля O в воде?", "Вычислите долю элемента C в соединении.", "Массовая доля H в воде?"]
    spec = lookup._resolve_field(texts, tasks)
    assert spec is not None
    assert lookup._fill_field(spec, "Массовая доля N в аммиаке?") == "Взяли N."
    assert lookup._fill_field(spec, "Вычислите долю элемента S в соединении.") == "Взяли S."


def test_word_by_lexicon_not_present_in_task():
    texts = ["Ион Cu.", "Ион Fe.", "Ион Cu.", "Ион Fe."]
    tasks = ["Соль меди, 3 А.", "Соль железа, 3 А.", "Соль меди, 5 А.", "Соль железа, 2 А."]
    spec = lookup._resolve_field(texts, tasks)
    assert spec is not None
    assert lookup._fill_field(spec, "Соль меди, 9 А.") == "Ион Cu."
    assert lookup._fill_field(spec, "Соль цинка, 9 А.") is None  # неизвестное слово -> отказ


def test_small_group_with_constant_text_resolves(index):
    small = [g for g in index.groups.values() if g.size < 4]
    assert small and all(any(v is not None for v in g.fields.values()) for g in small)


def test_group_coverage_floor_on_train_and_exactness(index):
    hits = ok = 0
    for r in ROWS[1::3]:
        got = index.lookup_fields(as_input(r), student_is_right(r))
        if got is not None:
            hits += 1
            ok += all(got[f] == r[f] for f in lookup.FIELDS)
    assert ok == hits and hits > len(ROWS[1::3]) * 0.9


def test_lookup_fallback_none_gives_no_example(monkeypatch):
    from app.tutor import Tutor
    monkeypatch.setenv("FEWSHOT_MODE", "lookup")
    monkeypatch.setenv("FEWSHOT_K", "1")
    monkeypatch.setenv("FEWSHOT_LOOKUP_FALLBACK", "none")
    t = Tutor("rule")
    row = {"task": "Совершенно новая задача про квантовую хромодинамику глюонов", "correct_answer": "7",
           "student_answer": "8", "subject": "physics", "language": "ru"}
    assert t._shots(row) == []
