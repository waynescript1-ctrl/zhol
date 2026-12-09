"""Журналы с нескольких компьютеров: файл журнала (web/class.js, exportJournal) и его чтение и
слияние в кабинете учителя (web/teacher.js, parseJournal / mergeJournals).

Чистые функции запускаются в node (если node есть), как в tests/test_teacher_plan.py."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
CLASS_JS = (WEB / "class.js").read_text(encoding="utf-8")
TEACHER_JS = (WEB / "teacher.js").read_text(encoding="utf-8")


def _block(js: str) -> str:
    return js[js.index("/* journal:begin"):js.index("/* journal:end */")]


def run(expr: str, data) -> object:
    node = shutil.which("node")
    if not node:
        pytest.skip("нет node")
    script = _block(CLASS_JS) + "\n" + _block(TEACHER_JS) + \
        "\nconst d = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" \
        "process.stdout.write(JSON.stringify(" + expr + "));\n"
    out = subprocess.run([node, "-e", script], input=json.dumps(data, ensure_ascii=False),
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def lesson(name, started, tasks, **kw):
    return {"student": {"name": name, "group": "9А"}, "started": started, "ended": started + 60000, "tasks": tasks, **kw}


def task(status, answers, topic="расчёт по уравнению реакции", **kw):
    return {"subject": "chemistry", "topic": topic, "language": "ru", "task": "Сколько граммов Fe…",
            "status": status, "answers": answers, "takeaway": "", "unclear": "", **kw}


def export(entries, device="pc1abc", now=1765000000000):
    return run("exportJournal(d.entries, d.device, d.now)", {"entries": entries, "device": device, "now": now})


def test_export_format_and_no_correct_answer():
    entries = [lesson("Аня", 1000, [
        # «Задача учителя»: в занятии (sessionStorage) было поле correct — в файл оно не попадает
        task("solvedAfter", [{"t": "35", "ex": False, "c": "sure", "w": True}, {"t": "70", "ex": False, "c": "think"}],
             correct="70", takeaway="Ответ 70 г: молярная масса железа", unclear="почему 70,0?", log=[{"k": "res"}]),
        task("unsolved", [{"t": "12", "ex": False}]),
    ], secret="x")]
    f = export(entries)
    assert f["format"] == "zhol-journal" and f["version"] == 1 and f["device"] == "pc1abc"
    assert f["exported_at"].startswith("2025-12-")
    assert set(f) == {"format", "version", "device", "exported_at", "lessons"}
    x, y = f["lessons"][0]["tasks"]
    assert set(f["lessons"][0]) == {"student", "started", "ended", "draft", "tasks"}
    assert set(x) == {"subject", "topic", "language", "task", "status", "answers", "takeaway", "unclear"}
    # решённая задача: последний ответ (он же верный) убран, неверный остался с уверенностью
    assert x["answers"] == [{"t": "35", "ex": False, "c": "sure", "w": True}]
    assert "70" not in x["takeaway"] and "70" not in x["unclear"]
    assert x["takeaway"] == "Ответ … г: молярная масса железа"
    # не решённая — ответы ученика неверные, остаются
    assert y["answers"] == [{"t": "12", "ex": False}]
    text = json.dumps(f, ensure_ascii=False)
    assert "correct" not in text and "secret" not in text and "log" not in text


def test_export_solved_first_has_no_answers():
    f = export([lesson("Боря", 2000, [task("solvedFirst", [{"t": "70", "ex": False}])])])
    assert f["lessons"][0]["tasks"][0]["answers"] == []


def test_export_then_parse_roundtrip():
    entries = [lesson("Аня", 1000, [task("unsolved", [{"t": "35", "ex": False}])], draft=True)]
    res = run("parseJournal(JSON.stringify(exportJournal(d.entries, 'pc1abc', 5)))", {"entries": entries})
    assert res["ok"] and res["device"] == "pc1abc" and res["skipped"] == 0
    assert res["lessons"][0]["draft"] is True
    assert res["lessons"][0]["tasks"][0]["answers"] == [{"t": "35", "ex": False}]


@pytest.mark.parametrize("text,error", [
    ("{\"format\": \"zhol-journal\", \"version\": 1, \"device\": \"a\", \"lessons\": [", "json"),
    ("", "json"),
    ("not json at all", "json"),
    ("[1, 2]", "format"),
    ("{\"v\": 1, \"entries\": []}", "format"),  # сам localStorage tutor.class, не файл
    ("{\"format\": \"other\", \"version\": 1, \"device\": \"a\", \"lessons\": []}", "format"),
    ("{\"format\": \"zhol-journal\", \"version\": 1, \"lessons\": []}", "format"),
    ("{\"format\": \"zhol-journal\", \"version\": 2, \"device\": \"a\", \"lessons\": []}", "version"),
    ("{\"format\": \"zhol-journal\", \"version\": 1, \"device\": \"a\", \"lessons\": []}", "empty"),
    ("{\"format\": \"zhol-journal\", \"version\": 1, \"device\": \"a\", \"lessons\": [{\"tasks\": []}]}", "empty"),
])
def test_parse_rejects_broken_and_foreign(text, error):
    res = run("parseJournal(d.text)", {"text": text})
    assert res == {"ok": False, "error": error}


def test_parse_old_records_without_new_fields():
    """Старые записи: без уверенности (c, w), без группы, конца, выводов; неизвестный исход — «прервана»."""
    raw = {"format": "zhol-journal", "version": 1, "device": "old1", "lessons": [
        {"student": {"name": "Дана"}, "started": 500, "tasks": [
            {"subject": "math", "topic": "дроби", "status": "solvedAfter", "answers": [{"t": "1/3"}]},
            {"subject": "math", "topic": "дроби", "status": "active", "answers": "битое"},
            "мусор",
        ]},
        {"student": "мусор", "started": "вчера", "tasks": [{"status": "unsolved"}]},
    ]}
    res = run("parseJournal(d.text)", {"text": "﻿" + json.dumps(raw, ensure_ascii=False)})
    assert res["ok"] and res["skipped"] == 1
    (e,) = res["lessons"]
    assert e["student"] == {"name": "Дана", "group": ""} and e["ended"] == 500 and e["draft"] is False
    assert [x["status"] for x in e["tasks"]] == ["solvedAfter", "interrupted"]
    assert e["tasks"][0]["answers"] == [{"t": "1/3", "ex": False}]
    assert e["tasks"][1]["answers"] == [] and e["tasks"][0]["takeaway"] == ""


def test_merge_removes_duplicates_and_counts_devices():
    a = [lesson("Аня", 1000, [task("unsolved", [{"t": "35", "ex": False}])])]
    b = [lesson("Боря", 1000, [task("solvedFirst", [])]), lesson("Вика", 3000, [task("skipped", [])])]
    local = [lesson("Учитель", 500, [task("solvedFirst", [])])]
    files = [{"device": "pcA", "lessons": a}, {"device": "pcB", "lessons": b},
             {"device": "pcA", "lessons": a}]  # тот же файл ещё раз
    m = run("mergeJournals({ device: 'tch', lessons: d.local }, d.files)", {"local": local, "files": files})
    assert [e["student"]["name"] for e in m["lessons"]] == ["Учитель", "Аня", "Боря", "Вика"]
    assert m["added"] == 3 and m["devices"] == 2 and m["dups"] == 1


def test_merge_same_start_and_name_on_different_pcs_are_different_lessons():
    a = [lesson("Аня", 1000, [task("unsolved", [])])]
    m = run("mergeJournals({ device: '', lessons: [] }, d.files)",
            {"files": [{"device": "pcA", "lessons": a}, {"device": "pcB", "lessons": a}]})
    assert m["added"] == 2 and m["devices"] == 2 and m["dups"] == 0


def test_merge_prefers_finished_copy_and_keeps_local():
    draft = lesson("Аня", 1000, [task("interrupted", [])], draft=True)
    done = lesson("аня ", 1000, [task("solvedAfter", [{"t": "35", "ex": False}])])
    m = run("mergeJournals({ device: 'pcA', lessons: [] }, d.files)",
            {"files": [{"device": "pcB", "lessons": [draft]}, {"device": "pcB", "lessons": [done]}]})
    assert m["added"] == 1 and m["dups"] == 1
    assert m["lessons"][0]["tasks"][0]["status"] == "solvedAfter"
    # файл с этого же компьютера: занятие уже есть в его журнале — берём своё, не задваиваем
    own = lesson("Боря", 2000, [task("unsolved", [])])
    m = run("mergeJournals({ device: 'pcA', lessons: d.local }, d.files)",
            {"local": [own], "files": [{"device": "pcA", "lessons": [dict(own, tasks=[task("skipped", [])])]}]})
    assert m["added"] == 0 and m["dups"] == 1 and m["lessons"][0]["tasks"][0]["status"] == "unsolved"


def test_teacher_page_keeps_files_in_memory():
    """Журналы из файлов не пишутся в localStorage: в блоке слияния и на странице — только чтение."""
    block = TEACHER_JS[TEACHER_JS.index("// ---------- Журналы с других компьютеров"):TEACHER_JS.index("// ---------- Пример занятий, план")]
    assert "localStorage" not in block
    # пишет кабинет в localStorage только язык интерфейса
    assert [ln.strip() for ln in TEACHER_JS.splitlines() if "localStorage.setItem" in ln] == \
        ["localStorage.setItem(LANG_KEY, JSON.stringify(lang));"]
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    assert 'id="lessons-files"' in html and 'multiple' in html and 'accept=".json' in html


def test_file_counter_ignores_the_same_file_added_twice():
    """«Этот ПК + N файлов» считает разные файлы: тот же журнал, добавленный ещё раз, — повтор
    (как и в строке «Повторы не учтены»), а не новый файл."""
    assert "sig: JSON.stringify([res.device, res.lessons])" in TEACHER_JS
    fn = TEACHER_JS[TEACHER_JS.index("function fileCount()"):]
    fn = fn[: fn.index("\n  }\n")]
    assert "new Set(state.files.map((f) => f.sig)).size" in fn
    # все счётчики файлов на странице идут через fileCount, а не через state.files.length
    assert TEACHER_JS.count("const nf = fileCount();") == 2
    assert "{ k: fileCount() }" in TEACHER_JS
    assert "k: state.files.length" not in TEACHER_JS and "const nf = state.files.length" not in TEACHER_JS


def test_texts_in_both_languages():
    from tests.test_teacher_page import dictionaries

    d = dictionaries()
    keys = {"lessons_files_add", "lessons_files_remove", "lessons_files_src", "lessons_files_loaded", "lessons_files_note",
            "lessons_file_json", "lessons_file_format", "lessons_file_version", "lessons_file_empty", "plan_src_files"}
    assert keys <= d["ru"] & d["kk"]
    phrases = (WEB / "phrases.js").read_text(encoding="utf-8")
    for k in ("classSave:", "classSaved:", "classSaveFail:"):
        assert phrases.count(k) == 2, k
    assert "fetch(" not in _block(CLASS_JS) and "fetch(" not in _block(TEACHER_JS)
