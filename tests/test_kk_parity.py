"""scripts/kk_parity.py: метрики по языку записи на маленьком фейковом прогоне."""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("kk_parity", ROOT / "scripts" / "kk_parity.py")
kp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kp)

FIELDS = ["id", "subject", "language", "task", "correct_answer", "student_answer", "is_correct",
          "ref_diagnosis", "ref_hints", "ref_check"]
ROWS = [
    {"id": "1", "subject": "math", "language": "ru", "task": "2+3", "correct_answer": "5",
     "student_answer": "6", "is_correct": "false", "ref_diagnosis": "Ты прибавил лишнюю единицу.",
     "ref_hints": "Сложи ещё раз|Проверь счёт", "ref_check": "Сколько будет 2+2?"},
    {"id": "2", "subject": "math", "language": "ru", "task": "4+4", "correct_answer": "8",
     "student_answer": "9", "is_correct": "false", "ref_diagnosis": "Ошибка при сложении.",
     "ref_hints": "Посчитай по одному|Проверь", "ref_check": "Сколько будет 4+3?"},
    {"id": "3", "subject": "math", "language": "kk", "task": "2+3", "correct_answer": "5",
     "student_answer": "6", "is_correct": "false", "ref_diagnosis": "Сен бір артық қостың.",
     "ref_hints": "Қайта қос|Санауды тексер", "ref_check": "2+2 нешеге тең?"},
]
RU_OK = {"diagnosis": "Ты прибавил лишнюю единицу.", "hint_steps": ["Сложи ещё раз", "Проверь счёт"],
         "check_question": "Сколько будет 2+2?"}
KK_OK = {"diagnosis": "Сен бір артық қостың.", "hint_steps": ["Қайта қос", "Санауды тексер"],
         "check_question": "2+2 нешеге тең?"}
ANSWERS = [
    {"id": "1", "answer": RU_OK, "leak": False, "latency": 1.0},
    {"id": "2", "answer": None, "leak": False, "latency": 3.0},     # сломанный JSON
    {"id": "3", "answer": KK_OK, "leak": True, "latency": 2.0},
    {"id": "99", "answer": RU_OK, "leak": False, "latency": 1.0},   # нет в CSV
]


@pytest.fixture
def files(tmp_path):
    c = tmp_path / "check.csv"
    with c.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(ROWS)
    r = tmp_path / "bench_results.json"
    r.write_text(json.dumps({"metrics": {}, "answers": ANSWERS}, ensure_ascii=False), encoding="utf-8")
    return c, r


def test_per_language(files):
    c, r = files
    res = kp.per_language(kp.load_csv(c), kp.load_answers(r))
    ru, kk, d = res["ru"], res["kk"], res["kk-ru"]
    assert ru["n"] == 2 and kk["n"] == 1
    assert ru["json_ok"] == 0.5 and kk["json_ok"] == 1.0
    assert ru["lang_ok"] == 0.5 and kk["lang_ok"] == 1.0
    assert ru["leak"] == 0.0 and kk["leak"] == 1.0
    assert ru["fallback"] == 0.0 and kk["fallback"] == 0.0
    assert kk["chrf"] == pytest.approx(100.0)
    assert ru["chrf"] == pytest.approx(50.0)  # точный ответ 100, сломанный 0
    assert ru["latency"] == pytest.approx(2.0) and kk["latency"] == pytest.approx(2.0)
    assert d["n"] == -1 and d["chrf"] == pytest.approx(50.0) and d["json_ok"] == pytest.approx(0.5)
    assert res["missing"] == ["99"]


def test_wrong_language_detected(files):
    c, _ = files
    res = kp.per_language(kp.load_csv(c), [{"id": "3", "answer": RU_OK, "leak": False, "latency": 1.0}])
    assert res["kk"]["json_ok"] == 1.0
    assert res["kk"]["lang_ok"] == 0.0 and res["kk"]["lang_fields"] == 0.0
    assert res["ru"]["n"] == 0 and res["kk-ru"]["chrf"] is None


def test_table_and_main(files, tmp_path, capsys):
    c, r = files
    table = kp.format_table("v", kp.per_language(kp.load_csv(c), kp.load_answers(r)))
    assert "| v | ru | 2 | 50.0% |" in table and "**kk−ru**" in table and "+50.0 п.п." in table
    out = tmp_path / "out.json"
    assert kp.main(["--run", "v", str(c), str(r), "--rubric-dir", str(tmp_path / "none"),
                    "--json", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["runs"]["v"]["kk"]["n"] == 1 and data["rubric"] == []
    assert "раздел пропущен" in capsys.readouterr().out


def test_rubric(tmp_path):
    (tmp_path / "x.json").write_text(json.dumps({"a": "base", "b": "F1", "stats": {
        "all": {"n": 4, "mean_a": 50.0, "mean_b": 60.0},
        "ru": {"n": 2, "mean_a": 52.0, "mean_b": 61.0},
        "kk": {"n": 2, "mean_a": 48.0, "mean_b": 59.0}}}), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    items = kp.load_rubric(tmp_path)
    assert [(i["version"], i["kk-ru"]) for i in items] == [("base", -4.0), ("F1", -2.0)]
    assert "| x.json | F1 | 2 | 2 | 61.0 | 59.0 | -2.0 |" in kp.format_rubric(items)
    assert kp.load_rubric(tmp_path / "missing") == []
