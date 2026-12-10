"""Кабинет учителя: «Было → стало» — задачи с первой попытки по занятиям (web/teacher.js).

Строки ru/kk, порог в три занятия и подсчёт lessonDynamics(entries) — в node из временного .js файла."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
JS = (WEB / "teacher.js").read_text(encoding="utf-8")
KEYS = ["dyn_title", "dyn_lead", "dyn_wait", "dyn_wait_names", "dyn_point", "dyn_aria", "dyn_dates"]


def strings(lang: str) -> dict[str, str]:
    """Строки dyn_* из словаря языка lang ('ru' или 'kk')."""
    start = JS.index("\n    " + lang + ": {")
    end = JS.index("\n    },", start)
    block = JS[start:end]
    return dict(re.findall(r"\n\s+(dyn_\w+): '([^'\n]*)'", block))


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_strings_present(lang):
    s = strings(lang)
    assert sorted(s) == sorted(KEYS)
    for k, v in s.items():
        assert v.strip(), k
        assert not re.search(r"%|балл|оценк|ұпай|баға", v), (k, v)  # без процентов и оценок


def test_strings_wording():
    ru, kk = strings("ru"), strings("kk")
    assert ru["dyn_wait"] == "Динамика появится после трёх занятий."
    assert "көресіз" in kk["dyn_wait"]  # к учителю — на «сіз»
    for k in KEYS:  # одинаковые подстановки в обоих языках
        assert set(re.findall(r"\{\w+\}", ru[k])) == set(re.findall(r"\{\w+\}", kk[k])), k


def test_markup_accessible():
    assert 'role="img" aria-label="' in JS
    assert 'id="student-dyn"' in (WEB / "teacher.html").read_text(encoding="utf-8")
    assert "<svg" in JS and "polyline" in JS and "circle" in JS
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    for m in re.finditer(r"\.dyn-[\w-]+\s*\{[^}]*font-size:\s*(\d+)px", css):
        assert int(m.group(1)) >= 12


def run_dynamics(entries: list, tmp_path: Path) -> list:
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    block = JS[JS.index("/* dynamics:begin */"):JS.index("/* dynamics:end */")]
    script = tmp_path / "dyn.js"
    script.write_text(
        block + "\nconst d = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
        "process.stdout.write(JSON.stringify({ min: DYN_MIN, out: lessonDynamics(d) }));\n",
        encoding="utf-8",
    )
    out = subprocess.run([node, str(script)], input=json.dumps(entries), capture_output=True,
                         encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout)
    assert res["min"] == 3
    return res["out"]


def lesson(name, started, statuses, group="", draft=False):
    return {"student": {"name": name, "group": group}, "started": started, "draft": draft,
            "tasks": [{"subject": "math", "topic": "дроби", "status": s} for s in statuses]}


def test_counts_first_try_per_lesson_in_time_order(tmp_path):
    out = run_dynamics([
        lesson("Аня", 300, ["solvedFirst", "solvedFirst", "solvedFirst", "unsolved"]),
        lesson("Аня", 100, ["solvedFirst", "solvedAfter", "unsolved"]),
        lesson("аня ", 200, ["solvedNoHints", "solvedFirst", "solvedFirst"]),  # то же имя без учёта регистра
    ], tmp_path)
    assert len(out) == 1
    p = out[0]
    assert p["ready"] is True
    assert [(q["started"], q["first"], q["total"]) for q in p["points"]] == [(100, 1, 3), (200, 2, 3), (300, 3, 4)]


def test_ready_only_from_three_finished_lessons(tmp_path):
    out = run_dynamics([
        lesson("Боря", 1, ["solvedFirst"]),
        lesson("Боря", 2, ["unsolved"]),
        lesson("Боря", 3, ["solvedFirst"], draft=True),  # идущее занятие не считается
        lesson("Вика", 1, ["solvedFirst"]),
        lesson("Вика", 2, []),  # без задач — не занятие
        lesson("Вика", 3, ["skipped"]),
        lesson("Вика", 4, ["solvedFirst"], group="9Б"),  # другая группа — другой ученик
    ], tmp_path)
    by = {(p["name"], p["group"]): p for p in out}
    assert len(by[("Боря", "")]["points"]) == 2 and by[("Боря", "")]["ready"] is False
    assert len(by[("Вика", "")]["points"]) == 2 and by[("Вика", "")]["ready"] is False
    assert by[("Вика", "9Б")]["ready"] is False
    out = run_dynamics([lesson("Гуля", i, ["solvedFirst"]) for i in (1, 2, 3)], tmp_path)
    assert out[0]["ready"] is True and [q["first"] for q in out[0]["points"]] == [1, 1, 1]


def test_empty_and_broken_input(tmp_path):
    assert run_dynamics([], tmp_path) == []
    assert run_dynamics([None, {"student": None}, {"tasks": "x"}], tmp_path) == []
