"""Пример класса без верных ответов в браузере и kk-отчёт класса (POST /class/check?format=csv)."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.classroom import DEMO_ANSWERS, LABELS, REPORT_NAME, topic_names_kk

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DEMO = WEB / "teacher.demo.csv"


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def demo_rows() -> list[dict]:
    return list(csv.DictReader(io.StringIO(DEMO.read_text(encoding="utf-8"))))


def post(client, body: bytes, **params):
    return client.post("/class/check", content=body, params=params,
                       headers={"Content-Type": "text/csv"})


def test_static_demo_has_no_correct_answer_column(client):
    r = client.get("/web/teacher.demo.csv")
    assert r.status_code == 200
    head = r.text.splitlines()[0].split(",")
    assert "correct_answer" not in head and {"source", "id"} <= set(head)


def test_demo_checked_like_with_answers(client):
    """Сервер подставляет ответ по source=check и id: итог тот же, что с колонкой correct_answer."""
    rows = demo_rows()
    with_answers = [dict(r, correct_answer=DEMO_ANSWERS[r["id"]]) for r in rows]
    a = post(client, DEMO.read_bytes()).json()
    b = client.post("/class/check", json=with_answers).json()
    assert a["summary"]["checked"] == len(rows) == b["summary"]["checked"]
    assert [x["correct"] for x in a["rows"]] == [x["correct"] for x in b["rows"]]
    assert any(x["correct"] for x in a["rows"]) and not all(x["correct"] for x in a["rows"])


def test_demo_response_has_no_correct_answer(client):
    data = post(client, DEMO.read_bytes()).json()
    for item in data["rows"]:
        assert "correct_answer" not in item


@pytest.mark.parametrize("rec", [
    {"source": "check", "id": "999999", "task": "x", "student_answer": "1"},
    {"source": "other", "id": "2", "task": "x", "student_answer": "1"},
    {"id": "2", "task": "x", "student_answer": "1"},
])
def test_unknown_source_or_id_is_skipped(client, rec):
    item = client.post("/class/check", json=[rec]).json()["rows"][0]
    assert item["status"] == "skipped" and item["reason"] == "empty"


def test_given_correct_answer_wins_over_source(client):
    rec = {"source": "check", "id": "2", "task": "x", "correct_answer": "42", "student_answer": "42"}
    assert client.post("/class/check", json=[rec]).json()["rows"][0]["correct"] is True


def test_kk_labels():
    kk = LABELS["kk"]
    assert kk["task"] == "Есеп"
    assert kk["reason_empty"] == "есеп немесе дұрыс жауап бос"
    assert not any("тапсырма" in str(v).lower() for v in kk.values())


def test_topic_names_from_cabinet_dictionary():
    """Словарь тем — тот же, что у кабинета (web/phrases.js) плюс topics_kk пакетов: все пары."""
    js = (WEB / "phrases.js").read_text(encoding="utf-8")
    block = js[js.index("window.TOPIC_KK = {"):js.index("\n};", js.index("window.TOPIC_KK = {"))]
    pairs = re.findall(r'^\s*"([^"]+)":\s*"([^"]+)"', block, re.M)
    names = topic_names_kk()
    assert pairs and all(names[ru] == kk for ru, kk in pairs if ru not in course_topics())
    assert course_topics().items() <= names.items()
    # у каждой темы примера класса есть казахское название
    assert {r["topic"] for r in demo_rows()} <= set(names)


def course_topics() -> dict:
    import json
    out = {}
    for p in sorted((ROOT / "courses").glob("*/course.json")):
        out.update(json.loads(p.read_text(encoding="utf-8")).get("topics_kk") or {})
    return out


@pytest.mark.parametrize("ui", ["ru", "kk"])
def test_report_file_name(client, ui):
    r = post(client, DEMO.read_bytes(), format="csv", sep="semicolon", ui_lang=ui)
    assert r.status_code == 200
    assert f'filename="{REPORT_NAME[ui]}"' in r.headers["content-disposition"]
    assert REPORT_NAME["kk"] == "synyp-qorytyndysy.csv"


def test_cabinet_saves_kk_report_under_same_name():
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    assert "'synyp-qorytyndysy'" in js and "synyp-esebi" not in js


def test_kk_report_topics_in_kazakh(client):
    rows = demo_rows()
    r = post(client, DEMO.read_bytes(), format="csv", sep="semicolon", ui_lang="kk")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    head = table[0]
    assert "Есеп" in head and "Тапсырма" not in head
    col = head.index("Тақырып")
    names = topic_names_kk()
    assert [line[col] for line in table[1:1 + len(rows)]] == [names[x["topic"]] for x in rows]
    # сводка по темам — тоже по-казахски
    start = next(i for i, line in enumerate(table) if line and line[0] == "Тақырыптар бойынша")
    block = []
    for line in table[start + 2:]:
        if not line or not line[0]:
            break
        block.append(line[0])
    assert block and set(block) <= {names[x["topic"]] for x in rows}
    cells = {c for line in table for c in line}
    assert not cells & {x["topic"] for x in rows}


def test_ru_report_topics_unchanged(client):
    rows = demo_rows()
    r = post(client, DEMO.read_bytes(), format="csv", ui_lang="ru")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    col = table[0].index("Тема")
    assert [line[col] for line in table[1:1 + len(rows)]] == [x["topic"] for x in rows]


def test_kk_report_unknown_topic_kept(client):
    rec = {"task": "2+2", "correct_answer": "4", "student_answer": "5", "topic": "своя тема"}
    r = client.post("/class/check?format=csv&ui_lang=kk", json=[rec])
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert table[1][table[0].index("Тақырып")] == "своя тема"


# ---------------------------------------------------------------- частые ошибки в отчёте

def _block(table: list[list[str]], title: str) -> list[list[str]]:
    start = next(i for i, line in enumerate(table) if line and line[0] == title)
    out = []
    for line in table[start + 2:]:
        if not line or not line[0]:
            break
        out.append(line)
    return out


def test_error_names_from_cabinet_dictionary():
    from app.classroom import error_type_names
    js = (WEB / "phrases.js").read_text(encoding="utf-8")
    names = error_type_names()
    for lang in ("ru", "kk"):
        assert names[lang], lang
        for code, name in names[lang].items():
            assert f'{code}: "{name}"' in js
    assert set(names["ru"]) == set(names["kk"])


@pytest.mark.parametrize("ui,title,sep", [("ru", "Частые ошибки", ","), ("kk", "Жиі кездесетін қателер", ",")])
def test_report_frequent_errors_named_with_denominator(client, ui, title, sep):
    from app.classroom import error_type_names
    names = error_type_names()[ui]
    code = sorted(names)[0]
    recs = [{"task": "2+2", "correct_answer": "4", "student_answer": "5", "error_type": code},
            {"task": "2+3", "correct_answer": "5", "student_answer": "6", "error_type": code},
            {"task": "2+4", "correct_answer": "6", "student_answer": "7", "error_type": "my_code"},
            {"task": "2+5", "correct_answer": "7", "student_answer": "7"}]
    r = client.post(f"/class/check?format=csv&ui_lang={ui}", json=recs)
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=sep))
    block = _block(table, title)
    assert block[0][0] == names[code] and code not in {c for line in table for c in line}
    assert block[1][0] == "my_code"  # код без названия остаётся как есть
    if ui == "ru":
        assert [b[1] for b in block] == ["2 из 3 ошибок", "1 из 3 ошибок"]
    else:
        assert [b[1] for b in block] == ["3 қатенің ішінен 2", "3 қатенің ішінен 1"]
    assert not any(b[1].endswith("%") for b in block)


def test_of_errors_russian_plural():
    from app.classroom import of_errors
    assert of_errors(1, 1, "ru") == "1 из 1 ошибки"
    assert of_errors(3, 21, "ru") == "3 из 21 ошибки"
    assert of_errors(3, 11, "ru") == "3 из 11 ошибок"
    assert of_errors(3, 8, "ru") == "3 из 8 ошибок"
    assert of_errors(3, 8, "kk") == "8 қатенің ішінен 3"


def test_report_errors_by_subject_when_no_error_type(client):
    recs = [{"task": "2+2", "correct_answer": "4", "student_answer": "5", "subject": "math"}]
    r = client.post("/class/check?format=csv&ui_lang=kk", json=recs)
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert _block(table, "Жиі кездесетін қателер") == [["математика", "1 қатенің ішінен 1"]]


def test_kk_messages_polite_and_natural():
    kk, ru = LABELS["kk"], LABELS["ru"]
    assert "бір жолы" not in kk["err_too_many"] and "жібермеңіз" in kk["err_too_many"]
    assert kk["err_columns"].startswith("Кестеде мына бағандар жоқ")
    assert kk["task"] == "Есеп" and kk["summary"] == "Қорытынды"
    assert "отправьте" in ru["err_too_many"]
    for text in kk.values():
        assert not re.search(r"\b(сен|саған|сенің)\b", text)


def test_kk_error_message_over_api(client):
    r = client.post("/class/check?ui_lang=kk", json=[{"task": "1", "correct_answer": "1"}] * 201)
    assert r.status_code == 413 and "жібермеңіз" in r.json()["message"]


def test_report_single_record_topics_not_first(client):
    r = post(client, DEMO.read_bytes(), format="csv", ui_lang="ru")
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    totals = [int(line[1]) for line in _block(table, "По темам")]
    first_single = totals.index(1)
    assert all(t >= 2 for t in totals[:first_single]) and all(t == 1 for t in totals[first_single:])
    shares = [line[3] for line in _block(table, "По темам")[:first_single]]
    assert re.fullmatch(r"0 из \d+", shares[0])


def test_of_total_matches_cabinet_wording():
    from app.classroom import of_total
    assert of_total(2, 3, "ru") == "2 из 3"
    assert of_total(2, 3, "kk") == "3 ішінен 2"


@pytest.mark.parametrize("ui", ["ru", "kk"])
def test_report_shares_as_counts_not_percent(client, ui):
    """Доля верных в CSV — счётом «N из M» / «M ішінен N», как в кабинете, без процентов."""
    L = LABELS[ui]
    r = post(client, DEMO.read_bytes(), format="csv", ui_lang=ui, sep="semicolon")
    assert r.status_code == 200
    table = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    summary = table[table.index([L["summary"]]):]  # в условиях задач «%» бывает, в сводке — нет
    assert not any(c.endswith("%") for line in summary for c in line)
    pat = r"(\d+) из (\d+)" if ui == "ru" else r"(\d+) ішінен (\d+)"

    def counts(cell):
        m = re.fullmatch(pat, cell)
        assert m, cell
        a, b = int(m.group(1)), int(m.group(2))
        return (a, b) if ui == "ru" else (b, a)

    total = next(line for line in table if line and line[0] == L["share"])
    correct = next(line for line in table if line and line[0] == L["correct_count"])
    checked = next(line for line in table if line and line[0] == L["checked"])
    assert counts(total[1]) == (int(correct[1]), int(checked[1]))
    for title in (L["by_subject"], L["by_topic"], L["by_language"]):
        for line in _block(table, title):
            assert counts(line[3]) == (int(line[2]), int(line[1]))
    students = _block(table, L["students"])
    assert students
    for line in students:
        assert counts(line[3]) == (int(line[2]), int(line[1]))
