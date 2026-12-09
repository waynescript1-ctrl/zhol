"""Tutor.answer, разбор ответа модели, дополнение формата, схема, Retriever."""

from __future__ import annotations

import json

import jsonschema
import pytest

from _data import CHECK, TRAIN, is_kazakh
from app.leak import is_same_answer, leaks_answer
from app.tutor import ANSWER_SCHEMA, FALLBACK, Retriever, Tutor, TutorAnswer, parse_answer, remove_leaks

RU_ROW = {"subject": "math", "language": "ru", "task": "Найдите f′(2), если f(x) = (5x − 1)^2.",
          "correct_answer": "90", "student_answer": "18"}
KK_ROW = {"subject": "math", "language": "kk",
          "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",
          "correct_answer": "13", "student_answer": "11"}


class _Raising:
    def generate(self, row, fewshot):
        raise TimeoutError("llama-server timeout")


class _Fixed:
    def __init__(self, raw):
        self.raw = raw

    def generate(self, row, fewshot):
        return self.raw


def make_tutor(backend) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend = backend
    return t


def assert_valid(out: TutorAnswer, lang: str):
    data = out.to_dict()
    jsonschema.validate(data, ANSWER_SCHEMA)
    json.loads(json.dumps(data, ensure_ascii=False))
    assert data["diagnosis"].strip() and data["check_question"].strip()
    assert all(h.strip() for h in data["hint_steps"])
    if lang == "kk":
        assert is_kazakh(out.text())
    else:
        assert not is_kazakh(out.text())


# ------------------------------------------------------------------ схема

def test_answer_schema_shape():
    assert ANSWER_SCHEMA["type"] == "object"
    assert set(ANSWER_SCHEMA["required"]) == {"diagnosis", "hint_steps", "check_question"}
    hs = ANSWER_SCHEMA["properties"]["hint_steps"]
    assert hs["type"] == "array" and hs["items"]["type"] == "string"
    assert (hs["minItems"], hs["maxItems"]) == (2, 4)
    jsonschema.Draft202012Validator.check_schema(ANSWER_SCHEMA)


@pytest.mark.parametrize("bad", [
    {"diagnosis": "x", "hint_steps": ["a"], "check_question": "q"},
    {"diagnosis": "x", "hint_steps": ["a", "b", "c", "d", "e"], "check_question": "q"},
    {"diagnosis": "x", "hint_steps": ["a", "b"]},
    {"diagnosis": 1, "hint_steps": ["a", "b"], "check_question": "q"},
])
def test_answer_schema_rejects(bad):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, ANSWER_SCHEMA)


def test_fallback_texts_have_no_digits_and_right_language():
    for lang, fb in FALLBACK.items():
        text = " ".join([fb["diagnosis"], *fb["hints"], fb["check"]])
        assert not any(ch.isdigit() for ch in text)
        assert is_kazakh(text) == (lang == "kk")
        assert len(fb["hints"]) >= 2


# ------------------------------------------------------------------ дополнение формата

@pytest.mark.parametrize("row", [RU_ROW, KK_ROW], ids=["ru", "kk"])
def test_empty_answer_padded_to_format(row):
    out = remove_leaks(TutorAnswer("", [], ""), row)
    assert_valid(out, row["language"])
    assert len(out.hint_steps) == 2


def test_one_hint_padded_to_two():
    out = remove_leaks(TutorAnswer("Ошибка в цепном правиле.", ["Найди производную 5x − 1"], "Чему равно f′(0)?"),
                       RU_ROW)
    assert out.hint_steps[0] == "Найди производную 5x − 1"
    assert len(out.hint_steps) == 2


def test_too_many_hints_cut_to_four():
    hints = [f"Шаг {c}" for c in "абвгде"]
    out = remove_leaks(TutorAnswer("Д.", hints, "В?"), RU_ROW)
    assert out.hint_steps == hints[:4]


def test_correct_student_short_answer_padded():
    row = dict(RU_ROW, student_answer="90")
    out = remove_leaks(TutorAnswer("Верно.", ["Одна подсказка"], "Вопрос?"), row)
    assert len(out.hint_steps) == 2


def test_leaking_hints_dropped_and_replaced():
    ans = TutorAnswer("Получится 90.", ["90", "90 = 10·9"], "Ответ 90?")
    out = remove_leaks(ans, RU_ROW)
    assert not leaks_answer(out.text(), "90", RU_ROW["task"])
    assert_valid(out, "ru")


# ------------------------------------------------------------------ разбор ответа модели

@pytest.mark.parametrize("raw, ok", [
    ('{"diagnosis": "a", "hint_steps": ["b", "c"], "check_question": "d"}', True),
    ('Вот ответ: {"diagnosis": "a", "hint_steps": "b", "check_question": "d"} конец', True),
    ('{"diagnosis": "a", "hint_steps": ["b"]', False),
    ("[1, 2, 3]", False),
    ("", False),
    ('{"diagnosis": null, "hint_steps": []}', False),
    ('{"diagnosis": "a", "hint_steps": {"x": 1}}', False),
])
def test_parse_answer(raw, ok):
    assert (parse_answer(raw) is not None) is ok


@pytest.mark.parametrize("row", [RU_ROW, KK_ROW], ids=["ru", "kk"])
@pytest.mark.parametrize("backend", [
    _Raising(),
    _Fixed("not a json at all"),
    _Fixed('{"diagnosis": 42}'),
    _Fixed('{"diagnosis": "", "hint_steps": [], "check_question": ""}'),
    _Fixed('```json\n{"diagnosis": "Ответ 90", "hint_steps": ["90"], "check_question": "90?"}\n```'),
], ids=["exception", "garbage", "wrong-types", "empty", "all-leaks"])
def test_broken_backend_gives_valid_answer(row, backend):
    out, raw = make_tutor(backend).answer(row)
    assert out is not None
    assert_valid(out, row["language"])
    assert not leaks_answer(out.text(), row["correct_answer"], row["task"])


def test_backend_exception_reported_in_raw():
    _, raw = make_tutor(_Raising()).answer(RU_ROW)
    assert raw.startswith("backend error:")


def test_rule_backend_on_all_check_rows():
    tutor = Tutor(backend="rule", fewshot_k=0)
    for row in CHECK:
        out, _ = tutor.answer(row)
        assert_valid(out, row["language"])
        if not is_same_answer(row["student_answer"], row["correct_answer"]):
            assert not leaks_answer(out.text(), row["correct_answer"], row["task"]), row["id"]


# ------------------------------------------------------------------ Retriever

@pytest.fixture(scope="module")
def retriever():
    return Retriever()


def test_retriever_loaded(retriever):
    assert len(retriever.rows) == sum(1 for r in TRAIN if r.get("ref_diagnosis"))


def test_retriever_same_language_subject_and_correctness(retriever):
    for row in CHECK:
        shots = retriever.top(row, 3)
        assert len(shots) == 3, row["id"]
        wrong = not is_same_answer(row["student_answer"], row["correct_answer"])
        for s in shots:
            assert s["language"] == row["language"]
            assert s["subject"] == row["subject"]
            assert (s["is_correct"] == "false") == wrong


def test_retriever_zero_k(retriever):
    assert retriever.top(CHECK[0], 0) == []


def test_retriever_finds_itself(retriever):
    row = next(r for r in TRAIN if r.get("ref_diagnosis"))
    assert retriever.top(row, 1)[0]["id"] == row["id"]
