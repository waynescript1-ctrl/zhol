"""Учебные пакеты: валидатор, пересчёт ответов пакета «Электричество», план сборки,
отложенная часть и прогон до обучения на заглушке учителя."""

from __future__ import annotations

import csv
import io
import math
import re
import shutil
from collections import Counter
from contextlib import redirect_stdout
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from scripts import course as C

ROOT = Path(__file__).resolve().parents[1]
ELEC = ROOT / "courses" / "electricity"


def rows_of(folder: Path = ELEC) -> list[dict]:
    with open(folder / "tasks.csv", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def copy_course(tmp_path: Path) -> Path:
    dst = tmp_path / "pack"
    dst.mkdir()
    for name in ("course.json", "tasks.csv"):
        shutil.copy(ELEC / name, dst / name)
    return dst


def write_rows(folder: Path, rows: list[dict], header: list[str] | None = None) -> None:
    with open(folder / "tasks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header or C.COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------- валидатор


def test_electricity_is_valid_and_balanced():
    c = C.validate(ELEC)            # со сверкой tasks.csv с gen.py
    assert c.ok, c.errors
    assert not c.warnings, c.warnings
    s = c.stats
    assert 120 <= s["tasks"] <= 200
    assert s["ru"] == s["kk"] == s["tasks"] // 2
    course = C.load_course(ELEC)
    assert s["topics"] == len(course["topics"])
    assert course["source"]["repos"] and course["source"]["license"]


@pytest.mark.parametrize("mutate, expect", [
    (lambda rs: rs[0].update(correct_answer=""), "пустой верный ответ"),
    (lambda rs: rs[0].update(language="en"), "язык"),
    (lambda rs: rs.append(dict(rs[0], id="79999")), "дубль условия"),
    (lambda rs: rs[1].update(id=rs[0]["id"]), "повтор id"),
    (lambda rs: rs[0].update(id="1"), "уже занят"),
    (lambda rs: rs[0].update(student_answer=rs[0]["correct_answer"] + "1", is_correct="true",
                             error_type=""), "is_correct=true"),
    (lambda rs: rs[0].update(is_correct="false", error_type="",
                             student_answer=rs[0]["correct_answer"] + "1"), "без error_type"),
    (lambda rs: rs[0].update(topic="чужая тема"), "не перечислена"),
])
def test_validator_catches_errors(tmp_path, mutate, expect):
    folder = copy_course(tmp_path)
    rs = rows_of(folder)
    mutate(rs)
    write_rows(folder, rs)
    c = C.validate(folder, regen=False)
    assert not c.ok
    assert any(expect in e for e in c.errors), c.errors


def test_validator_language_script_and_balance(tmp_path):
    folder = copy_course(tmp_path)
    rs = rows_of(folder)
    kk = next(r for r in rs if r["language"] == "kk")
    kk["task"] = "Найдите ток в цепи."                       # kk без казахских букв
    write_rows(folder, rs)
    assert any("без казахских букв" in e for e in C.validate(folder, regen=False).errors)

    rs = [r for r in rows_of(folder) if r["language"] == "ru" or int(r["id"]) % 3]
    write_rows(folder, rs)
    assert any("баланс языков" in e for e in C.validate(folder, regen=False).errors)


def test_validator_columns(tmp_path):
    folder = copy_course(tmp_path)
    rs = rows_of(folder)
    write_rows(folder, rs, [k for k in C.COLUMNS if k != "error_type"])
    assert any("нет колонок" in e for e in C.validate(folder, regen=False).errors)


def test_validator_stale_tasks(monkeypatch):
    """tasks.csv, разошедшийся с gen.py, ловится сверкой."""
    header, rs = C.read_tasks(ELEC)
    rs[0]["task"] = rs[0]["task"] + " (правка вручную)"
    monkeypatch.setattr(C, "read_tasks", lambda folder: (header, rs))
    c = C.validate(ELEC)
    assert any("не совпадает с выводом" in e for e in c.errors), c.errors


# ---------------------------------------------------------------- пересчёт ответов


def r(x: float, nd: int) -> str:
    d = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",")


def charge(C_, R, U0, t):
    tau = R * C_ / 1000
    return U0 * (1 - math.exp(-t / tau)), U0 * math.exp(-t / tau), U0 * t / tau


# тема -> (знаков, верный ответ, {error_type: неверный ответ}) от чисел условия по порядку
SOLVE = {
    "закон Ома для участка цепи": (2, lambda R, I: I * R / 1000,
        {"milliamps_not_converted": lambda R, I: I * R, "ohm_law_inverted": lambda R, I: R * 1000 / I}),
    "последовательное соединение резисторов": (2, lambda a, b, c, U: U / (a + b + c),
        {"series_as_parallel": lambda a, b, c, U: U * (1 / a + 1 / b + 1 / c),
         "one_resistor_only": lambda a, b, c, U: U / a}),
    "параллельное соединение резисторов": (2, lambda a, b, U: U * (a + b) / (a * b),
        {"parallel_as_series": lambda a, b, U: U / (a + b), "one_branch_only": lambda a, b, U: U / a}),
    "мощность электрического тока": (1, lambda R, I: I ** 2 * R,
        {"current_not_squared": lambda R, I: I * R, "power_divided_by_resistance": lambda R, I: I ** 2 / R}),
    "работа электрического тока": (1, lambda P, t: P * t * 0.06,
        {"minutes_not_seconds": lambda P, t: P * t / 1000, "joules_not_kilojoules": lambda P, t: P * t * 60}),
    "делитель напряжения": (2, lambda a, b, U: U * b / (a + b),
        {"divider_wrong_resistor": lambda a, b, U: U * a / (a + b),
         "divider_ratio_without_sum": lambda a, b, U: U * b / a}),
    "постоянная времени RC-цепи": (1, lambda C_, R: R * C_,
        {"kilo_not_converted": lambda C_, R: R * C_ / 1000, "micro_as_milli": lambda C_, R: R * C_ * 1000}),
    "зарядка конденсатора через резистор": (2, lambda *a: charge(*a)[0],
        {"rc_charge_vs_discharge": lambda *a: charge(*a)[1], "linear_charging": lambda *a: charge(*a)[2]}),
    "энергия заряженного конденсатора": (2, lambda C_, U: C_ * U * U / 2000,
        {"energy_without_half": lambda C_, U: C_ * U * U / 1000, "voltage_not_squared": lambda C_, U: C_ * U / 2000}),
    "напряжение на зажимах источника": (2, lambda E, r_, R: E - E * r_ / (R + r_),
        {"internal_resistance_ignored": lambda E, r_, R: E,
         "internal_drop_instead": lambda E, r_, R: E * r_ / (R + r_)}),
    "гасящий резистор для светодиода": (1, lambda Ul, I, U: (U - Ul) * 1000 / I,
        {"led_drop_ignored": lambda Ul, I, U: U * 1000 / I,
         "milliamps_not_converted": lambda Ul, I, U: (U - Ul) / I}),
    "мост Уитстона": (2, lambda a, b, R: R * a / b,
        {"bridge_ratio_inverted": lambda a, b, R: R * b / a, "ratio_not_applied": lambda a, b, R: R}),
    "измерение ЭДС методом компенсации": (3, lambda E, lN, lx: E * lx / lN,
        {"length_ratio_inverted": lambda E, lN, lx: E * lN / lx,
         "reference_emf_ignored": lambda E, lN, lx: lx / lN}),
    "резонансная частота колебательного контура": (0, lambda L, C_: 1 / (2 * math.pi * math.sqrt(L * C_ * 1e-9)),
        {"angular_instead_of_frequency": lambda L, C_: 1 / math.sqrt(L * C_ * 1e-9),
         "root_forgotten": lambda L, C_: 1 / (2 * math.pi * L * C_ * 1e-9)}),
}


def numbers(task: str) -> list[float]:
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:,\d+)?", task)]


def test_answers_recomputed_independently():
    rows = rows_of()
    assert {x["topic"] for x in rows} == set(SOLVE)
    for x in rows:
        nd, ok, errs = SOLVE[x["topic"]]
        nums = numbers(x["task"])
        assert r(ok(*nums), nd) == x["correct_answer"], (x["id"], x["task"])
        if x["is_correct"] == "true":
            assert x["student_answer"] == x["correct_answer"] and not x["error_type"]
        else:
            assert x["error_type"] in errs, x["error_type"]
            assert r(errs[x["error_type"]](*nums), nd) == x["student_answer"], (x["id"], x["error_type"])
            assert x["student_answer"] != x["correct_answer"]


def test_generator_is_deterministic():
    a, b = C.run_generator(ELEC, C.load_course(ELEC)), C.run_generator(ELEC, C.load_course(ELEC))
    assert a == b and len(a) == len(rows_of())


# ---------------------------------------------------------------- план и отложенная часть


def test_dry_run_prints_all_steps():
    out = io.StringIO()
    with redirect_stdout(out):
        assert C.main(["build", str(ELEC), "--dry-run"]) == 0
    text = out.getvalue()
    for name in C.STEPS:
        assert re.search(rf"\d+\. {name}\b", text), name
    for piece in ("data/synth/gen_refs.py", "--verify", "data/synth/merge_train.py",
                  "train/train_lora.py", f"--targets {C.HO1_TARGETS}", "--epochs 2",
                  "scripts/build_gguf.py", "run-bench", "--csv courses/electricity/build/holdout_refs.csv",
                  "bench.score_ref", "courses/electricity/REPORT.md"):
        assert piece in text, piece
    assert not (ELEC / "build" / "dry_marker").exists()


def test_dry_run_creates_nothing(tmp_path):
    folder = copy_course(tmp_path)
    with redirect_stdout(io.StringIO()):
        C.main(["build", str(folder), "--stop-before", "train"])
    assert not (folder / "build").exists() and not (folder / "REPORT.md").exists()


def test_holdout_disjoint_and_stratified():
    rows = rows_of()
    train, hold = C.split(rows, 0.15, 7)
    ids_t, ids_h = {x["id"] for x in train}, {x["id"] for x in hold}
    assert not ids_t & ids_h
    assert ids_t | ids_h == {x["id"] for x in rows}
    assert not {x["task"] for x in train} & {x["task"] for x in hold}
    groups = Counter((x["topic"], x["language"]) for x in hold)
    assert set(groups) == {(x["topic"], x["language"]) for x in rows}   # каждая тема и язык
    assert 0.12 <= len(hold) / len(rows) <= 0.2
    assert C.split(rows, 0.15, 7) == (train, hold)


def test_stub_pipeline_until_train(tmp_path):
    """validate -> split -> refs -> refs_holdout -> merge на заглушке учителя, без обучения."""
    folder = copy_course(tmp_path)
    with redirect_stdout(io.StringIO()):
        rc = C.main(["build", str(folder), "--run", "--teacher", "stub", "--stop-before", "train",
                     "--no-regen", "--workers", "4"])
    assert rc == 0
    p = C.paths(folder)
    hold = {x["id"] for x in C.g.read_csv(p["holdout"])}
    synth = C.g.read_csv(p["synth_final"])
    merged = C.g.read_csv(p["merged_csv"])
    assert synth and not hold & {x["id"] for x in synth}
    assert not hold & {x["id"] for x in merged}
    assert len(merged) == 2000 + len(synth)
    assert C.g.read_csv(p["ho_refs"])                    # эталоны для score_ref
    assert not (p["merged"]).exists()                    # обучение не запускалось
    assert not p["report"].exists()                      # отчёт заглушки — только в build/
    report = (p["build"] / "REPORT.stub.md").read_text(encoding="utf-8")
    assert "merge" in report and "train" not in report.split("Выполненные шаги:")[1].split("\n")[0]
