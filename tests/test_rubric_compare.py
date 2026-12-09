"""scripts/rubric_compare.py: выборка, знаковый тест, слепые пары и итог с фейковым оценщиком."""

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import rubric_compare as rc  # noqa: E402
from bench import judge_local as jl  # noqa: E402

COLS = ["id", "subject", "level", "topic", "language", "task", "correct_answer", "student_answer", "is_correct",
        "error_type", "ref_diagnosis", "ref_hints", "ref_check"]


def write_rows(path: Path, rows: list[dict]) -> Path:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLS})
    return path


def row(i: int, lang: str) -> dict:
    return {"id": str(i), "subject": "физика", "level": "8", "topic": "t", "language": lang,
            "task": "Найдите сумму 17 и 25." if lang == "ru" else "17 мен 25 қосындысын табыңыз.",
            "correct_answer": "42", "student_answer": "41", "is_correct": "0"}


def answer(lang: str, steps: int) -> dict:
    if lang == "ru":
        hints = [f"Шаг {k}: сложи сначала десятки, потом единицы." for k in range(steps)]
        return {"diagnosis": "Ошибка при сложении единиц.", "hint_steps": hints,
                "check_question": "Какое число получится, если сложить единицы ещё раз?"}
    hints = [f"{k}-қадам: алдымен ондықтарды, сосын бірліктерді қос." for k in range(steps)]
    return {"diagnosis": "Бірліктерді қосқанда қате кеткен.", "hint_steps": hints,
            "check_question": "Бірліктерді қайта қоссаң, қандай сан шығады?"}


class FakeJudge:
    """Оценщик без сети: больше шагов — выше оценка и победа; запоминает, что ему показали."""

    def __init__(self):
        self.shown = []

    def absolute(self, row, ans):
        n = len(ans["hint_steps"])
        return {"leak": False, "diagnosis": 50, "path": min(100, 30 * n), "check": 60, "rationale": "x"}

    def pairwise(self, row, ans_a, ans_b):
        na, nb = len(ans_a["hint_steps"]), len(ans_b["hint_steps"])
        self.shown.append((na, nb))
        return {"winner": "A" if na > nb else "B" if nb > na else "tie", "rationale": "x"}


def run_file(rows: list[dict], steps: int) -> dict:
    return {r["id"]: {"id": r["id"], "answer": answer(r["language"], steps), "leak": False, "latency": 0.5}
            for r in rows}


def test_sign_test_known_values():
    assert rc.sign_test_p(8, 2) == pytest.approx(0.109375)
    assert rc.sign_test_p(10, 0) == pytest.approx(2 / 1024)
    assert rc.sign_test_p(5, 5) == 1.0
    assert rc.sign_test_p(0, 0) is None


def test_make_set_takes_all_unseen_and_balanced_holdout(tmp_path):
    unseen = write_rows(tmp_path / "u.csv", [row(70000 + i, "ru" if i % 2 else "kk") for i in range(10)])
    holdout = write_rows(tmp_path / "h.csv", [row(i, "ru" if i % 2 else "kk") for i in range(1, 41)])
    out = tmp_path / "set.csv"
    src = rc.make_set(unseen, holdout, 6, 0, out)
    assert list(src.values()).count("unseen") == 10
    picked = [i for i, s in src.items() if s == "holdout"]
    assert len(picked) == 6
    langs = [r["language"] for r in csv.DictReader(open(out, encoding="utf-8")) if r["id"] in picked]
    assert langs.count("ru") == 3 and langs.count("kk") == 3
    assert rc.make_set(unseen, holdout, 6, 0, tmp_path / "again.csv") == src  # детерминировано по seed
    assert rc.make_set(unseen, holdout, 6, 1, tmp_path / "other.csv") != src
    assert json.loads(rc.sources_path(out).read_text(encoding="utf-8")) == src


def test_compare_with_fake_judge_writes_report(tmp_path):
    rows_l = [row(i, "ru" if i % 2 else "kk") for i in range(1, 31)]
    csv_path = write_rows(tmp_path / "set.csv", rows_l)
    rows = jl.load_rows(csv_path)
    ids = jl.select_ids(rows, None, 0)
    fake = FakeJudge()
    res = rc.compare(rows, ids, "F1", run_file(rows_l, 1), "F2", run_file(rows_l, 3), fake,
                     jl.Cache(tmp_path / "cache.jsonl"), seed=0, workers=1, n_boot=200)
    st = res["stats"]["all"]
    assert st["pair_wins_b"] == 30 and st["pair_wins_a"] == 0
    assert st["pair_sign_p"] == pytest.approx(2 / 2 ** 30)
    assert st["diff"] > 0 and st["diff_ci95"][0] > 0
    assert st["scores_sign_p"] < 0.001
    assert res["stats"]["ru"]["n"] == 15 and res["stats"]["kk"]["n"] == 15
    # порядок A/B действительно случайный: F2 (3 шага) показывали и первым, и вторым
    assert {(1, 3), (3, 1)} <= set(fake.shown)
    assert {r["b_shown_as"] for r in res["records"]} == {"A", "B"}

    res["verdict"] = rc.verdict(st, "F1", "F2")
    assert res["verdict"].startswith("F2 лучше F1")
    res["meta"] = {"date": "2026-12-10", "csv": str(csv_path), "csv_sha256": "0" * 64, "records": len(ids),
                   "seed": 0, "judge_url": "fake", "judge_model": "fake", "strict_lang": False, "n_boot": 200,
                   "runs": {"F1": {"bench": "a.json"}, "F2": {"bench": "b.json"}}, "notes": ["проверка"]}
    jp, mp = rc.write_report(res, tmp_path / "rubric", "2026-12-10")
    assert jp.name == "2026-12-10_F1_vs_F2.json" and mp.exists()
    data = json.loads(jp.read_text(encoding="utf-8"))
    assert len(data["records"]) == 30
    text = jp.read_text(encoding="utf-8")
    assert "hint_steps" not in text and "десятки" not in text  # тексты ответов в отчёт не попадают
    md = mp.read_text(encoding="utf-8")
    assert "F2 лучше F1" in md and "| ru |" in md and "| kk |" in md


def test_equal_versions_give_no_verdict(tmp_path):
    rows_l = [row(i, "ru") for i in range(1, 11)]
    rows = jl.load_rows(write_rows(tmp_path / "s.csv", rows_l))
    res = rc.compare(rows, jl.select_ids(rows, None, 0), "A", run_file(rows_l, 2), "B", run_file(rows_l, 2),
                     FakeJudge(), jl.Cache(tmp_path / "c.jsonl"), workers=1, n_boot=100)
    st = res["stats"]["all"]
    assert st["pair_ties"] == 10 and st["pair_sign_p"] is None
    assert rc.verdict(st, "A", "B") == "нет пар для вывода" or "не доказана" in rc.verdict(st, "A", "B")


def test_script_zero_wins_without_judge(tmp_path):
    rows_l = [row(1, "ru"), row(2, "ru")]
    rows = jl.load_rows(write_rows(tmp_path / "s.csv", rows_l))
    broken = {r["id"]: {"id": r["id"], "answer": None, "leak": False, "latency": 0.1} for r in rows_l}
    fake = FakeJudge()
    res = rc.compare(rows, ["1", "2"], "A", broken, "B", run_file(rows_l, 1), fake,
                     jl.Cache(tmp_path / "c.jsonl"), workers=1, n_boot=50)
    assert fake.shown == []  # пары решены скриптом (у A сломанный JSON)
    assert res["stats"]["all"]["pair_wins_b"] == 2 and res["stats"]["all"]["zeros_a"] == 2


def test_large_report_drops_records(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "MAX_REPORT_BYTES", 500)
    res = {"a": "A", "b": "B", "verdict": "v", "stats": {}, "errors": {"pairs": 0},
           "runs": {n: {"zeros": 0, "zero_reasons": {}, "errors": 0,
                        "components_nonzero": {"diagnosis": 1, "path": 1, "check": 1}} for n in "AB"},
           "meta": {"date": "d", "csv": "c", "csv_sha256": "0" * 64, "records": 1, "seed": 0, "judge_url": "u",
                    "judge_model": "m", "strict_lang": True, "n_boot": 1, "runs": {}},
           "records": [{"id": str(i), "a": 1, "b": 2} for i in range(100)]}
    jp, _ = rc.write_report(res, tmp_path, "d")
    data = json.loads(jp.read_text(encoding="utf-8"))
    assert data["records"] == [] and data["records_dropped"] is True


def test_judge_cli_refuses_without_judge(tmp_path):
    csv_path = write_rows(tmp_path / "s.csv", [row(1, "ru")])
    run = tmp_path / "r.json"
    run.write_text(json.dumps({"answers": []}), encoding="utf-8")
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "rubric_compare.py"), "judge", "--csv", str(csv_path),
                        "--a", f"A={run}", "--b", f"B={run}", "--url", "http://127.0.0.1:9/v1/chat/completions",
                        "--reports", str(tmp_path / "rep")], capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
    assert p.returncode == 3
    assert not (tmp_path / "rep").exists()


def test_by_topic_and_items_csv(tmp_path):
    rows_l = [row(i, "ru" if i % 2 else "kk") for i in range(1, 13)]
    for r in rows_l:
        r["subject"], r["topic"] = ("physics", "закон Кулона") if int(r["id"]) <= 6 else ("math", "объём конуса")
    csv_path = write_rows(tmp_path / "set.csv", rows_l)
    rows = jl.load_rows(csv_path)
    ids = jl.select_ids(rows, None, 0)
    run_b = run_file(rows_l, 3)
    run_b.update(run_file(rows_l[6:], 1))  # по математике B не лучше A
    res = rc.compare(rows, ids, "F1", run_file(rows_l, 1), "F2", run_b, FakeJudge(),
                     jl.Cache(tmp_path / "cache.jsonl"), seed=0, workers=1, n_boot=100)
    topics = {t["topic"]: t for t in res["by_topic"]}
    assert set(topics) == {"закон Кулона", "объём конуса"}
    assert topics["закон Кулона"]["n"] == 6 and topics["закон Кулона"]["n_kk"] == 3
    assert topics["закон Кулона"]["diff"] > 0 and topics["объём конуса"]["diff"] == 0
    assert res["by_topic"][0]["topic"] == "объём конуса"  # слабая тема первой
    assert {s["subject"] for s in res["by_subject"]} == {"physics", "math"}

    res["verdict"] = "v"
    res["meta"] = {"date": "d", "csv": "c", "csv_sha256": "0" * 64, "records": 12, "seed": 0, "judge_url": "u",
                   "judge_model": "m", "strict_lang": False, "n_boot": 100, "runs": {}}
    jp, mp = rc.write_report(res, tmp_path / "rep", "2026-12-10", "main")
    ip = rc.items_path(jp)
    assert ip.name == "2026-12-10_F1_vs_F2_main_items.csv"
    items = list(csv.DictReader(open(ip, encoding="utf-8")))
    assert len(items) == 12 and list(items[0]) == rc.ITEM_COLS
    assert all(float(x["score_b"]) >= float(x["score_a"]) for x in items)
    data = json.loads(jp.read_text(encoding="utf-8"))
    assert "items" not in data and len(data["by_topic"]) == 2 and len(data["records"]) == 12
    md = mp.read_text(encoding="utf-8")
    assert "## По теме" in md and "| physics | закон Кулона |" in md and "## По предмету" in md
    assert "десятки" not in ip.read_text(encoding="utf-8")


def test_topic_falls_back_to_course_and_id():
    assert rc.topic_of({"id": "1", "topic": " t ", "course": "c"}) == "t"
    assert rc.topic_of({"id": "1", "topic": "", "course": "c"}) == "c"
    assert rc.topic_of({"id": "ohm_17"}) == "ohm"


def test_night_loop_parses():
    import shutil
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("нет bash")
    p = subprocess.run([bash, "-n", str(ROOT / "scripts" / "night_loop.sh")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
