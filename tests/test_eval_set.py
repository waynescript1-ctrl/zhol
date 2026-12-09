"""Выборка невиданных задач (scripts/make_eval_set.py) и строгие нули в bench/judge_local.py."""

from __future__ import annotations

import csv
import importlib.util
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from bench import judge_local as jl

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "data" / "eval" / "unseen_courses.csv"

_spec = importlib.util.spec_from_file_location("make_eval_set", ROOT / "scripts" / "make_eval_set.py")
mes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mes)


@pytest.fixture(scope="module")
def rows() -> list[dict]:
    return mes.read_csv(EVAL)


def test_format_matches_train(rows):
    with open(ROOT / "data" / "train.csv", encoding="utf-8") as f:
        header = next(csv.reader(f))
    with open(EVAL, encoding="utf-8") as f:
        assert next(csv.reader(f)) == header
    assert all(not r[k] for r in rows for k in ("ref_diagnosis", "ref_hints", "ref_check"))


def test_counts_per_pack_and_language(rows):
    assert len(rows) == 90
    pack = {str(r["id"]): p for p in mes.PACKS for r in mes.read_csv(ROOT / "courses" / p / "tasks.csv")}
    per = Counter((pack[r["id"]], r["language"]) for r in rows)
    assert per == {(p, lang): 15 for p in mes.PACKS for lang in ("ru", "kk")}


def test_topics_even_and_correct_share(rows):
    pack = {str(r["id"]): p for p in mes.PACKS for r in mes.read_csv(ROOT / "courses" / p / "tasks.csv")}
    for p in mes.PACKS:
        all_topics = {r["topic"] for r in mes.read_csv(ROOT / "courses" / p / "tasks.csv")}
        for lang in ("ru", "kk"):
            c = Counter(r["topic"] for r in rows if pack[r["id"]] == p and r["language"] == lang)
            assert max(c.values()) - min(c.values()) <= 1
            assert len(c) == min(15, len(all_topics))     # каждая тема пакета представлена
    share = sum(mes.is_true(r["is_correct"]) for r in rows) / len(rows)
    assert 0.2 <= share <= 0.3


def test_deterministic_and_file_is_current(rows):
    built = mes.build()
    assert built == mes.build()
    assert [r["id"] for r in built] == [r["id"] for r in rows]
    assert mes.build(seed=1) != built


def test_no_overlap_with_training_data(rows):
    paths = mes.seen_sources()
    names = {p.name for p in paths}
    assert "train.csv" in names and any(p.parent.name == "synth" for p in paths)
    ids, tasks = mes.seen_ids_and_tasks(paths)
    assert not {r["id"] for r in rows} & ids
    assert not {mes.norm_task(r["task"]) for r in rows} & tasks
    assert mes.validate(rows)["records"] == 90


def test_validate_rejects_seen_task(tmp_path, rows):
    # копия проекта в миниатюре: курсы + train.csv, где есть условие из выборки
    for p in mes.PACKS:
        (tmp_path / "courses" / p).mkdir(parents=True)
        shutil.copy(ROOT / "courses" / p / "tasks.csv", tmp_path / "courses" / p / "tasks.csv")
    (tmp_path / "data" / "synth").mkdir(parents=True)
    leaked = dict(rows[0], id="999999")
    with open(tmp_path / "data" / "train.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=mes.FIELDS)
        w.writeheader()
        w.writerow(leaked)
    (tmp_path / "data" / "synth" / "synth_train.jsonl").write_text(
        '{"id": "%s", "task": "другое"}\n' % rows[1]["id"], encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        mes.validate(rows, root=tmp_path)
    assert "условия есть" in str(e.value) and "id есть" in str(e.value)


def test_readers_accept_eval_csv(rows):
    from bench import run_bench

    assert len(run_bench.load_rows(EVAL, None)) == 90
    loaded = jl.load_rows(EVAL)
    assert len(loaded) == 90
    # оценщику эталон не нужен: в промпте условие, верный ответ и ответ ученика, ref_* нет
    r = next(iter(loaded.values()))
    msg = jl.abs_messages(r, {"diagnosis": "д", "hint_steps": ["ш"], "check_question": "в"})[1]["content"]
    assert r["task"] in msg and r["correct_answer"] in msg and "ref_" not in msg


# ---------------------------------------------------------------- строгие нули до оценщика

@pytest.fixture(scope="module")
def vocab(rows):
    return jl.strict_lang_vocab(rows)


def _row(rows, lang, correct):
    return next(r for r in rows if r["language"] == lang and mes.is_true(r["is_correct"]) == correct)


def _entry(diag, steps, check):
    return {"answer": {"diagnosis": diag, "hint_steps": steps, "check_question": check}, "latency": 1.0}


def test_hard_zero_good_answers_pass(rows, vocab):
    ru = _row(rows, "ru", False)
    kk = _row(rows, "kk", False)
    good_ru = _entry("Ответ неверный: ошибка в переводе единиц.",
                     ["Переведи все величины в основные единицы.", "Подставь их в формулу."],
                     "Совпадают ли единицы в ответе?")
    good_kk = _entry("Жауабың дұрыс емес: өлшем бірліктерін ауыстыруда қате бар.",
                     ["Барлық шамаларды негізгі бірліктерге ауыстыр.", "Оларды формулаға қой."],
                     "Жауаптағы бірліктер сәйкес пе?")
    assert jl.hard_zero(ru, good_ru, vocab) is None
    assert jl.hard_zero(kk, good_kk, vocab) is None


def test_hard_zero_strict_language(rows, vocab):
    kk = _row(rows, "kk", False)
    # казахские буквы есть (простая проверка пропускает), но в поле русские слова
    mixed = _entry("Жауабың дұрыс емес: это ошибка в формуле.",
                   ["Барлық шамаларды негізгі бірліктерге ауыстыр.", "Оларды формулаға қой."],
                   "Жауаптағы бірліктер сәйкес пе?")
    assert jl.hard_zero(kk, mixed) is None
    assert jl.hard_zero(kk, mixed, vocab) == "lang"
    ru = _row(rows, "ru", False)
    one_kk_word = _entry("Ответ неверный: ошибка в переводе единиц.",
                         ["Переведи величины в основные единицы.", "Подставь их в формулу және проверь."],
                         "Совпадают ли единицы?")
    assert jl.hard_zero(ru, one_kk_word, vocab) == "lang"


def test_hard_zero_leak_and_json(rows, vocab):
    ru = _row(rows, "ru", False)
    leak = _entry("Ответ неверный.", ["Переведи единицы.", f"Получится {ru['correct_answer']}."],
                  "Совпадают ли единицы?")
    assert jl.hard_zero(ru, leak, vocab) == "leak"
    assert jl.hard_zero(ru, {"answer": None, "latency": 1.0}, vocab) == "json"
    assert jl.hard_zero(ru, _entry("", ["шаг"], "вопрос"), vocab) == "json"
    # верный ответ ученика: назвать его — не утечка
    right = _row(rows, "ru", True)
    confirm = _entry(f"Ответ {right['correct_answer']} верный.", ["Объясни шаги решения своими словами."],
                     "Сработает ли способ с другими числами?")
    assert jl.hard_zero(right, confirm, vocab) is None


def test_compare_script_syntax():
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("нет bash")
    script = ROOT / "scripts" / "compare_candidates.sh"
    res = subprocess.run([bash, "-n", script.as_posix()], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    text = script.read_text(encoding="utf-8")
    assert "-ngl 99" in text and "8082" in text and "http://127.0.0.1:8090/v1/chat/completions" in text
    assert "--strict-lang" in text
