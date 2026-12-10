"""Кабинет учителя: пример занятий, «План на 5 минут» и «Пары взаимопомощи» (web/teacher.*).

Пример занятий не выдуман (строки data/check.csv), без верных ответов и только в памяти страницы.
Чистые функции pairs(data) и plan(data) из teacher.js запускаются в node (если node есть)."""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from _node import run_node

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
JS = (WEB / "teacher.js").read_text(encoding="utf-8")
DEMO = json.loads((WEB / "teacher.demo.lessons.json").read_text(encoding="utf-8"))
CHECK = {r["id"]: r for r in csv.DictReader(open(ROOT / "data" / "check.csv", encoding="utf-8"))}
STATUSES = ["solvedFirst", "solvedNoHints", "solvedAfter", "solvedRepeat", "unsolved", "skipped", "interrupted"]


def test_demo_lessons_come_from_check_csv():
    entries = DEMO["entries"]
    names = {e["student"]["name"] for e in entries}
    assert 4 <= len(names) <= 5
    tasks = [x for e in entries for x in e["tasks"]]
    assert {x["language"] for x in tasks} == {"ru", "kk"}
    # разные исходы: с 1-й попытки, после подсказок, не решена, прервана
    assert {"solvedFirst", "solvedAfter", "unsolved", "interrupted"} <= {x["status"] for x in tasks}
    for e in entries:
        assert e["start_min"] < e["end_min"] <= e["start_min"] + 60
    # занятия одного ученика не пересекаются по времени
    by = {}
    for e in entries:
        by.setdefault(e["student"]["name"], []).append((e["start_min"], e["end_min"]))
    for spans in by.values():
        spans.sort()
        assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    for x in tasks:
        src = CHECK[x["check_id"]]
        for k in ("subject", "topic", "language", "task"):
            assert x[k] == src[k], (x["check_id"], k)
        assert x["status"] in STATUSES
        if src["is_correct"] == "true":
            # задача решена с первой попытки, а ответ (он же верный) в пример не кладём
            assert x["status"] == "solvedFirst" and x["answers"] == []
        else:
            assert x["status"] != "solvedFirst"
            assert [a["t"] for a in x["answers"]] in ([], [src["student_answer"]])


def test_demo_lessons_have_no_correct_answers():
    text = (WEB / "teacher.demo.lessons.json").read_text(encoding="utf-8")
    assert "correct_answer" not in text
    for e in DEMO["entries"]:
        for x in e["tasks"]:
            right = CHECK[x["check_id"]]["correct_answer"]
            assert all(a["t"] != right for a in x["answers"]), x["check_id"]


def test_demo_lessons_stay_in_memory():
    """Пример не пишется в журнал tutor.class: в блоке примера, плана и пар нет записи в localStorage."""
    block = JS[JS.index("// ---------- План на 5 минут и пары взаимопомощи"):JS.index("// ---------- События")]
    assert "localStorage" not in block
    assert "fetch('/web/teacher.demo.lessons.json')" in block
    assert "'/web/teacher.demo.lessons.json'" in (WEB / "sw.js").read_text(encoding="utf-8")


def test_new_texts_in_both_languages_without_labels():
    from tests.test_teacher_page import dictionaries

    d = dictionaries()
    keys = {"lessons_demo", "demo_off", "demo_flag", "plan_open", "plan_errors", "plan_question", "plan_discuss",
            "plan_people", "plan_topics", "pairs_title", "pairs_lead", "pairs_none"}
    assert keys <= d["ru"] & d["kk"]
    body = JS[JS.index("const I18N = {"):JS.index("const LANG_KEY")]
    for k in keys | {"pairs_col_who", "pairs_col_mate", "pairs_col_topic", "plan_title"}:
        for v in re.findall(r"^      " + k + r": '([^']*)'", body, re.M):
            assert not re.search(r"слаб|сильн|әлсіз|мықты|%", v), (k, v)
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    assert 'id="plan-open"' in html and 'id="pairs"' in html and 'id="lessons-demo"' in html


def run_pure(data: dict) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    block = JS[JS.index("/* pure:begin */"):JS.index("/* pure:end */")]
    script = block + "\nconst d = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" \
                     "process.stdout.write(JSON.stringify({ pairs: pairs(d), plan: plan(d) }));\n"
    out = run_node(node, script, stdin=json.dumps(data))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def row(student, topic, correct, **kw):
    return {"status": "checked", "student": student, "subject": "math", "topic": topic, "correct": correct, **kw}


def test_pairs_only_with_classmate_who_got_topic_right():
    data = {"rows": [
        row("Аня", "дроби", False), row("Боря", "дроби", True), row("Боря", "дроби", True),
        row("Вика", "дроби", True), row("Вика", "дроби", False),  # и верно, и ошибка — не в пару
        row("Аня", "корни", False), row("Вика", "корни", False),  # по корням верно ни у кого — пары нет
    ]}
    res = run_pure(data)["pairs"]
    assert res == [
        {"who": "Аня", "mate": "Боря", "topics": [{"topic": "дроби", "subject": "math"}]},
        {"who": "Вика", "mate": "Боря", "topics": [{"topic": "дроби", "subject": "math"}]},
    ]
    assert "%" not in json.dumps(res)


def test_pairs_spread_helpers_and_use_lessons():
    entries = [
        {"student": {"name": "Аня"}, "tasks": [{"subject": "math", "topic": "дроби", "status": "unsolved", "answers": 1}]},
        {"student": {"name": "Гена"}, "tasks": [{"subject": "math", "topic": "дроби", "status": "interrupted", "answers": 2}]},
        {"student": {"name": "Боря"}, "tasks": [{"subject": "math", "topic": "дроби", "status": "solvedFirst", "answers": 0}]},
        {"student": {"name": "Дана"}, "tasks": [{"subject": "math", "topic": "дроби", "status": "solvedFirst", "answers": []}]},
        # прервана без ответа — не ошибка; «после вопроса» — ни ошибка, ни «всё верно»
        {"student": {"name": "Ерлан"}, "tasks": [{"subject": "math", "topic": "дроби", "status": "interrupted", "answers": 0},
                                                 {"subject": "math", "topic": "дроби", "status": "solvedNoHints", "answers": 1}]},
    ]
    res = run_pure({"entries": entries})["pairs"]
    assert [(p["who"], p["mate"]) for p in res] == [("Аня", "Боря"), ("Гена", "Дана")]


def test_pairs_on_demo_lessons():
    data = {"entries": DEMO["entries"]}
    out = run_pure(data)
    people = {n.lower() for n in out["plan"]["people"]}
    mentees = {}
    for p in out["pairs"]:
        assert p["mate"].lower() not in people
        mentees.setdefault(p["mate"], set()).add(p["who"])
        for t in p["topics"]:
            tasks = lambda n: [x for e in DEMO["entries"] if e["student"]["name"] == n for x in e["tasks"] if x["topic"] == t["topic"]]
            assert all(x["status"] == "solvedFirst" for x in tasks(p["mate"]))
            assert any(x["status"] in ("solvedAfter", "unsolved", "interrupted") for x in tasks(p["who"]))
    assert all(len(v) <= 2 for v in mentees.values())
    # на примере есть хотя бы одна пара: Айгерим решила задачу по расчёту по недостатку с первой попытки
    assert out["pairs"]
    assert {"who": "Ерлан", "mate": "Айгерим", "topics": [{"topic": "расчёт по недостатку", "subject": "chemistry"}]} in out["pairs"]


def test_pairs_helper_not_in_support_or_priority_and_max_two():
    rows = [row(n, "дроби", False) for n in ("Аня", "Вика", "Гена", "Дима")]
    rows += [row("Боря", "дроби", True), row("Ерлан", "дроби", True), row("Ерлан", "корни", False),
             row("Жан", "дроби", True), row("Жан", "корни", True), row("Жан", "корни", True),
             row("Зоя", "дроби", True), row("Зоя", "дроби", True)]
    students = [{"key": "Зоя", "share": 0.5, "total": 2, "correct": 1, "needs_help": True}]
    res = run_pure({"rows": rows, "students": students})
    people = res["plan"]["people"]
    assert len(people) == 3 and "Жан" not in people and "Зоя" not in people
    mates = [p["mate"] for p in res["pairs"]]
    # Зоя — «Нужна поддержка», те, кто в «Кому уделить время», — не помощники
    assert "Зоя" not in mates and not set(mates) & set(people)
    assert all(mates.count(m) <= 2 for m in set(mates))
    # Ерлан ошибся в корнях, но по дробям у него всё верно и он не в списке — может помочь с дробями
    assert set(mates) <= {"Боря", "Ерлан", "Жан"}
    assert {"who": "Ерлан", "mate": "Жан", "topics": [{"topic": "корни", "subject": "math"}]} in res["pairs"]


def test_plan_uses_only_data():
    names = {"chain_rule": "забыта производная внутренней функции"}
    data = {
        "rows": [
            row("Аня", "производная сложной функции", False, error_type="chain_rule", language="kk",
                answer={"check_question": "Сұрақ?"}),
            row("Боря", "производная сложной функции", False, error_type="chain_rule", language="ru",
                answer={"check_question": "Вопрос?"}),
            row("Вика", "дроби", False, error_type="other", language="ru", answer={"check_question": ""}),
            row("Вика", "корни", True),
        ],
        "top_errors": {"by": "error_type", "items": [{"key": "chain_rule", "count": 2}, {"key": "other", "count": 1}]},
        "students": [
            {"key": "Аня", "share": 0, "total": 1, "correct": 0, "needs_help": True},
            {"key": "Вика", "share": 0.5, "total": 2, "correct": 1, "needs_help": True},
            {"key": "Гена", "share": 1, "total": 1, "correct": 1, "needs_help": False},
        ],
        "errorNames": names, "lang": "ru",
    }
    p = run_pure(data)["plan"]
    assert p["errors"][0] == {"name": names["chain_rule"], "topic": "производная сложной функции",
                              "subject": "math", "question": "Вопрос?"}
    # нет вопроса в данных — пустая строка (на странице: «Разберите с классом: …»), без выдумки
    assert p["errors"][1]["question"] == "" and p["errors"][1]["name"] == ""
    assert len(p["errors"]) == 2
    # кому уделить время: все, у кого есть ошибки (Боря тоже), меньше верных — выше; Гена (всё верно) — нет
    assert p["people"] == ["Аня", "Боря", "Вика"]
    assert [x["topic"] for x in p["topics"]] == ["производная сложной функции", "дроби"]


def test_plan_question_only_in_ui_language():
    names = {"chain_rule": "x"}
    rows = [row("Аня", "т1", False, error_type="chain_rule", language="kk", answer={"check_question": "Сұрақ?"})]
    data = {"rows": rows, "top_errors": {"by": "error_type", "items": [{"key": "chain_rule", "count": 1}]},
            "errorNames": names, "lang": "ru"}
    assert run_pure(data)["plan"]["errors"][0]["question"] == ""
    data["lang"] = "kk"
    assert run_pure(data)["plan"]["errors"][0]["question"] == "Сұрақ?"


def test_plan_priorities_and_shared_question():
    q = {"check_question": "На каком шаге?"}
    rows = [row("Аня", "т%d" % i, False, error_type="e%d" % i, language="ru", answer=q) for i in range(4)]
    rows += [row(n, "т0", False) for n in ("Боря", "Вика", "Гена", "Дима", "Ерлан")]
    rows += [row("Жан", "т0", True)]
    data = {"rows": rows, "lang": "ru",
            "top_errors": {"by": "error_type", "items": [{"key": "e%d" % i, "count": 1} for i in range(4)]}}
    p = run_pure(data)["plan"]
    assert len(p["errors"]) == 3 and len(p["topics"]) == 3
    assert len(p["people"]) == 3 and "Жан" not in p["people"]
    # одинаковый вопрос у всех трёх — один раз, а не в каждой ошибке
    assert p["question"] == "На каком шаге?" and all(e["question"] == "" for e in p["errors"])


def test_plan_from_demo_lessons():
    p = run_pure({"entries": DEMO["entries"]})["plan"]
    assert len(p["errors"]) == 3 and all(e["question"] == "" for e in p["errors"])
    # за неделю примера чаще всего ошибались в таблицах истинности (Айгерим, Нурлан, Дана)
    assert p["errors"][0]["topic"] == "таблица истинности с импликацией"
    names = {e["student"]["name"] for e in DEMO["entries"]}
    assert set(p["people"]) <= names and p["people"]
    assert 1 <= len(p["topics"]) <= 3 and 1 <= len(p["people"]) <= 3


def test_demo_lessons_show_dynamics():
    """«Было → стало» видно на примере: у 2–3 учеников есть прошлые занятия (раньше по дате), всего не меньше
    трёх, и итог меняется от занятия к занятию; у остальных — одно занятие."""
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    block = JS[JS.index("/* dynamics:begin */"):JS.index("/* dynamics:end */")]
    entries = [{"student": e["student"], "started": e["start_min"] * 60000, "tasks": e["tasks"]} for e in DEMO["entries"]]
    script = block + "\nconst d = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" \
                     "process.stdout.write(JSON.stringify(lessonDynamics(d)));\n"
    out = run_node(node, script, stdin=json.dumps(entries))
    assert out.returncode == 0, out.stderr
    people = json.loads(out.stdout)
    ready = [p for p in people if p["ready"]]
    assert 2 <= len(ready) <= 3
    for p in ready:
        assert 3 <= len(p["points"]) <= 4
        assert len({(x["first"], x["total"]) for x in p["points"]}) > 1, p["name"]
    assert all(len(p["points"]) == 1 for p in people if not p["ready"])
