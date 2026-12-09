"""Счётные числа в scripts/project_numbers.py: сбор без модели, разбор check.
pytest внутри pytest не запускается: вызов `pytest --collect-only` подменён."""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("project_numbers", ROOT / "scripts" / "project_numbers.py")
pn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pn)

IDS = ["tests/test_a.py::test_1", "tests/test_a.py::test_2[x]", "tests/test_b.py::test_3",
       "tests/traps/test_trap_leaks.py::test_l[1]", "tests/traps/test_trap_leaks.py::test_l[2]",
       "tests/traps/test_trap_input.py::test_i"]


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def tree(tmp_path):
    write(tmp_path / "data" / "train.csv", 'a,b\n1,"x\ny"\n2,z\n3,w\n')
    write(tmp_path / "data" / "check.csv", "a\n1\n2\n")
    write(tmp_path / "data" / "synth" / "holdout_topics.csv", "a\n1\n")
    write(tmp_path / "data" / "eval" / "unseen_courses.csv", "a\n1\n2\n3\n4\n")
    for name, langs in (("alpha", "ru ru kk"), ("beta", "ru kk")):
        write(tmp_path / "courses" / name / "course.json", "{}")
        write(tmp_path / "courses" / name / "tasks.csv",
              "id,language\n" + "".join(f"{i},{lg}\n" for i, lg in enumerate(langs.split())))
    write(tmp_path / "courses" / "nocourse" / "tasks.csv", "id,language\n1,ru\n")  # без course.json: не пакет
    write(tmp_path / "docs" / "BEYOND.md",
          "# Заголовок\n\n1. Первый\n2. Второй\n   3. вложенный не считается\n10. Третий\n")
    write(tmp_path / "docs" / "numbers.json", json.dumps({k: None for k in pn.KEYS}))
    return tmp_path


def args(**kw):
    base = {f"{s}_{n}": None for n in ("bench", "speed", "score", "holdout_score") for s in ("base", "ours")}
    base.update(release_url=None, repo_url=None, kaggle_url=None, release_quant=None,
                synthetic_file=None, no_counts=False)
    return argparse.Namespace(**{**base, **kw})


def forbid_subprocess(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("pytest внутри pytest запускать нельзя")
    monkeypatch.setattr(pn.subprocess, "run", boom)


def test_count_values(tree):
    v = {k: n for k, (n, _) in pn.count_values(tree, IDS).items()}
    assert v["tests_total"] == 6
    assert v["traps_total"] == 3 and v["traps_leaks"] == 2 and v["traps_input"] == 1
    assert v["courses"] == 2
    assert (v["course_tasks_alpha"], v["course_tasks_alpha_ru"], v["course_tasks_alpha_kk"]) == (3, 2, 1)
    assert v["course_tasks_beta"] == 2 and v["course_tasks_total"] == 5
    assert v["beyond_items"] == 3
    assert (v["train_rows"], v["check_rows"], v["holdout_rows"], v["unseen_eval_rows"]) == (3, 2, 1, 4)


def test_count_values_skips_missing_sources(tmp_path):
    v = pn.count_values(tmp_path, ["tests/t.py::a"])
    assert set(v) == {"tests_total", "traps_total", "courses"}
    assert v["courses"][0] == 0


def test_collect_fills_counts_and_keeps_model_null(tree, monkeypatch):
    forbid_subprocess(monkeypatch)
    monkeypatch.setattr(pn, "_pytest_ids", lambda root: IDS)
    pn.collect(args(), tree)
    data = json.loads((tree / "docs" / "numbers.json").read_text(encoding="utf-8"))
    assert data["tests_total"]["raw"] == 6 and data["tests_total"]["text"] == "6"
    assert data["train_rows"]["source"]["file"] == "data/train.csv"
    assert len(data["train_rows"]["source"]["sha256"]) == 64
    for k in pn.MODEL_KEYS:
        assert data[k] is None, k


def test_collect_no_counts_does_not_call_pytest(tree, monkeypatch):
    forbid_subprocess(monkeypatch)
    pn.collect(args(no_counts=True), tree)
    data = json.loads((tree / "docs" / "numbers.json").read_text(encoding="utf-8"))
    assert "tests_total" not in data


def test_pytest_ids_parses_collect_output(tmp_path, monkeypatch):
    out = "\n".join(IDS) + "\n\n6 tests collected in 0.1s\n"
    monkeypatch.setattr(pn.subprocess, "run",
                        lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, out, ""))
    assert pn._pytest_ids(tmp_path) == IDS


def test_pytest_ids_fails_loudly(tmp_path, monkeypatch):
    monkeypatch.setattr(pn.subprocess, "run",
                        lambda cmd, **k: subprocess.CompletedProcess(cmd, 2, "ERROR collecting", ""))
    with pytest.raises(SystemExit):
        pn._pytest_ids(tmp_path)


def test_check_separates_model_pending_from_count_errors(tree, monkeypatch, capsys):
    monkeypatch.setattr(pn, "_pytest_ids", lambda root: IDS)
    pn.collect(args(), tree)
    write(tree / "README.md",
          "Тестов <!--n:tests_total-->999<!--/n-->, JSON <!--n:json_ok_ours-->[ЦИФРА]<!--/n-->, "
          "ловушек <!--n:traps_total-->3<!--/n-->\n")
    assert pn.check(tree) == 1
    out = capsys.readouterr().out
    assert "README.md:1 tests_total: в тексте «999»" in out
    assert "ИТОГ счётных расхождений: 1; модельных без значения: 1" in out
    pn.apply(tree)
    capsys.readouterr()
    assert "<!--n:tests_total-->6<!--/n-->" in (tree / "README.md").read_text(encoding="utf-8")
    assert pn.check(tree) == 1  # модельная метка всё ещё без значения
    assert "ИТОГ счётных расхождений: 0; модельных без значения: 1" in capsys.readouterr().out


def test_count_key_without_value_is_an_error(tree, capsys):
    write(tree / "README.md", "<!--n:train_rows-->1<!--/n-->\n")
    pn.check(tree)
    assert "ИТОГ счётных расхождений: 1; модельных без значения: 0" in capsys.readouterr().out


def test_check_counts_detects_drift(tree, monkeypatch, capsys):
    monkeypatch.setattr(pn, "_pytest_ids", lambda root: IDS)
    pn.collect(args(), tree)
    assert pn.check_counts(tree) == 0
    write(tree / "data" / "check.csv", "a\n1\n2\n3\n")
    assert pn.check_counts(tree) == 1
    assert "check_rows: в numbers.json 2, в репозитории 3" in capsys.readouterr().out


def test_real_repo_counts_are_sane():
    """Реальный репозиторий: файлы считаются без запуска pytest."""
    v = pn.count_values(ROOT, IDS)
    assert v["courses"][0] >= 3 and v["course_tasks_total"][0] > 0
    assert v["beyond_items"][0] > 50 and v["train_rows"][0] > 0
