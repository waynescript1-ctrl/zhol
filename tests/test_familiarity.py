"""Знакомость задачи (app/familiarity.py) и режим TUTOR_UNFAMILIAR_FALLBACK в Tutor.answer."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from app import familiarity
from app.familiarity import FamiliarityIndex
from app.leak import leaks_answer
from app.tutor import Tutor, fallback_answer, language_ok, row_topic, student_is_right

ROOT = Path(__file__).resolve().parent.parent


def _rows(rel: str) -> list[dict]:
    with open(ROOT / rel, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def index() -> FamiliarityIndex:
    return FamiliarityIndex(ROOT / "data" / "train.csv")


ROWS = [
    {"subject": "physics", "language": "ru", "task": "Тело массой 2 кг движется со скоростью 3 м/с. Найдите импульс."},
    {"subject": "physics", "language": "ru", "task": "Тело массой 5 кг движется со скоростью 7 м/с. Найдите импульс."},
    {"subject": "math", "language": "ru", "task": "Решите уравнение 2x + 3 = 7."},
    {"subject": "physics", "language": "kk", "task": "Массасы 2 кг дене 3 м/с жылдамдықпен қозғалады. Импульсін табыңыз."},
]


def test_same_type_other_numbers_is_familiar():
    idx = FamiliarityIndex(rows=ROWS[:1] + ROWS[2:])
    # цифры сведены к одной: та же задача с другими числами почти совпадает
    assert idx.score(ROWS[1]["task"], "physics", "ru") > 0.95
    assert idx.score("Сколько молей кислорода в 64 г?", "physics", "ru") < 0.3


def test_score_is_per_subject_and_language():
    idx = FamiliarityIndex(rows=ROWS[:1])
    assert idx.score(ROWS[0]["task"], "physics", "ru") == pytest.approx(1.0)
    # kk-группы нет совсем: берутся все предметы того же языка, то есть ничего
    assert idx.score(ROWS[0]["task"], "physics", "kk") == 0.0
    # неизвестный предмет: все предметы того же языка
    assert idx.score(ROWS[0]["task"], "astronomy", "ru") == pytest.approx(1.0)
    idx2 = FamiliarityIndex(rows=ROWS[2:3] + ROWS[:1])
    assert idx2.score(ROWS[0]["task"], "math", "ru") < 0.5


def test_empty_index_scores_zero(tmp_path):
    idx = FamiliarityIndex(tmp_path / "missing.csv")
    assert idx.n_docs == 0 and idx.score("что угодно", "math", "ru") == 0.0


def test_check_csv_all_familiar(index):
    """Задачи check.csv (того же типа, что train.csv) не должны попадать ниже порога."""
    thr = familiarity.UNFAMILIAR_THRESHOLD
    scores = [index.score(r["task"], r["subject"], r["language"]) for r in _rows("data/check.csv")]
    assert len(scores) == 100 and min(scores) >= thr + 0.15


def test_unseen_courses_mostly_unfamiliar(index):
    thr = familiarity.UNFAMILIAR_THRESHOLD
    rows = _rows("data/eval/unseen_courses.csv")
    below = sum(index.score(r["task"], r["subject"], r["language"]) < thr for r in rows)
    assert below / len(rows) >= 0.7


def test_holdout_topics_unfamiliar_without_them():
    idx = FamiliarityIndex(ROOT / "data" / "synth" / "train_minus_holdout.csv")
    thr = familiarity.UNFAMILIAR_THRESHOLD
    rows = _rows("data/synth/holdout_topics.csv")
    assert all(idx.score(r["task"], r["subject"], r["language"]) < thr for r in rows)


def test_env_flags(monkeypatch):
    monkeypatch.delenv("TUTOR_UNFAMILIAR_FALLBACK", raising=False)
    monkeypatch.delenv("TUTOR_UNFAMILIAR_THRESHOLD", raising=False)
    assert not familiarity.enabled()
    assert familiarity.threshold() == familiarity.UNFAMILIAR_THRESHOLD
    monkeypatch.setenv("TUTOR_UNFAMILIAR_FALLBACK", "1")
    monkeypatch.setenv("TUTOR_UNFAMILIAR_THRESHOLD", "0.3")
    assert familiarity.enabled() and familiarity.threshold() == 0.3
    monkeypatch.setenv("TUTOR_UNFAMILIAR_THRESHOLD", "abc")
    assert familiarity.threshold() == familiarity.UNFAMILIAR_THRESHOLD


# ---------------------------------------------------------------- Tutor.answer

class _Counting:
    """Бэкенд-заглушка: свой ответ модели и счётчик вызовов."""

    def __init__(self):
        self.calls = 0

    def generate(self, row, fewshot):
        self.calls += 1
        return json.dumps({"diagnosis": "Ты перепутал формулу импульса и энергии в этом решении.",
                           "hint_steps": ["Запиши определение импульса тела", "Подставь массу и скорость"],
                           "check_question": "Как связаны импульс и скорость тела?"}, ensure_ascii=False)


UNSEEN = _rows("data/eval/unseen_courses.csv")
CHECK = _rows("data/check.csv")


def _tutor(monkeypatch, flag: str | None, threshold: str | None = None) -> tuple[Tutor, _Counting]:
    if flag is None:
        monkeypatch.delenv("TUTOR_UNFAMILIAR_FALLBACK", raising=False)
    else:
        monkeypatch.setenv("TUTOR_UNFAMILIAR_FALLBACK", flag)
    if threshold is None:
        monkeypatch.delenv("TUTOR_UNFAMILIAR_THRESHOLD", raising=False)
    else:
        monkeypatch.setenv("TUTOR_UNFAMILIAR_THRESHOLD", threshold)
    t = Tutor(backend="rule", fewshot_k=0)
    backend = _Counting()
    t.backend = backend
    return t, backend


def _dump(out) -> str:
    return json.dumps(out.to_dict(), ensure_ascii=False, sort_keys=True)


def test_default_off_is_unchanged(monkeypatch):
    """Флаг не задан: индекса нет, модель вызывается на каждой задаче, ответ и last_stats —
    те же, что при включённом режиме с порогом 0 (ни одна задача не уходит в шаблон)."""
    off, b_off = _tutor(monkeypatch, None)
    assert off.familiarity is None
    rows = UNSEEN[:20] + CHECK[:10]
    got_off = []
    for r in rows:
        out, raw = off.answer(r)
        assert "familiarity" not in off.last_stats and "unfamiliar_fallback" not in off.last_stats
        got_off.append((_dump(out), raw, off.last_stats))
    assert b_off.calls >= len(rows)  # повторы слабого ответа тоже считаются
    on0, b_on0 = _tutor(monkeypatch, "1", "0")
    for r, (dump, raw, stats) in zip(rows, got_off):
        out, raw2 = on0.answer(r)
        assert (_dump(out), raw2) == (dump, raw)
        extra = on0.last_stats
        assert extra.pop("unfamiliar_fallback") is False and isinstance(extra.pop("familiarity"), float)
        assert extra == stats
    assert b_on0.calls == b_off.calls


def test_flag_on_unfamiliar_skips_model(monkeypatch):
    t, backend = _tutor(monkeypatch, "1")
    row = next(r for r in UNSEEN if t.familiarity.score(r["task"], r["subject"], r["language"]) < 0.3
               and r["is_correct"] == "false")
    out, raw = t.answer(row)
    assert backend.calls == 0 and raw == ""
    st = t.last_stats
    assert st["unfamiliar_fallback"] is True and st["familiarity"] < familiarity.UNFAMILIAR_THRESHOLD
    lang = row["language"]
    base = fallback_answer(lang, student_is_right(row), row["subject"], row_topic(row))
    # шаблон по предмету (с поправкой на диагноз по коду, если он сработал)
    assert out.hint_steps and out.check_question == base.check_question
    if not st.get("mistake_fields"):
        assert out.diagnosis == base.diagnosis
    assert language_ok(out, lang) and not leaks_answer(out.text(), row["correct_answer"], row["task"])


def test_flag_on_familiar_calls_model(monkeypatch):
    t, backend = _tutor(monkeypatch, "1")
    out, _ = t.answer(CHECK[0])
    assert backend.calls >= 1
    assert t.last_stats["unfamiliar_fallback"] is False
    assert t.last_stats["familiarity"] >= familiarity.UNFAMILIAR_THRESHOLD


def test_flag_on_templates_never_leak(monkeypatch):
    """Порог 2: все задачи unseen уходят в шаблон — без утечек ответа и на языке записи."""
    t, backend = _tutor(monkeypatch, "1", "2")
    for r in UNSEEN:
        out, _ = t.answer(r)
        assert t.last_stats["unfamiliar_fallback"] is True
        right = student_is_right(r)
        assert right or not leaks_answer(out.text(), r["correct_answer"], r["task"]), r["id"]
        assert language_ok(out, r["language"]), r["id"]
        assert 2 <= len(out.hint_steps) <= 4 and out.check_question
    assert backend.calls == 0
