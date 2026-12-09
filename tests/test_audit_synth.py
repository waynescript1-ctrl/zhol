"""Аудит синтетических разборов: детекторы дефектов, калибровка на эталонах, чистый набор."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

SYNTH = Path(__file__).resolve().parent.parent / "data" / "synth"
sys.path.insert(0, str(SYNTH))

import audit_synth as a  # noqa: E402


def _row(lang="ru", diag="Ты сложил заряды вместо того, чтобы перемножить их.",
         hints=("Сила пропорциональна произведению зарядов", "Запиши закон Кулона и подставь заряды"),
         check="Что будет с силой, если один заряд увеличить вдвое?", correct="false", rid="1"):
    return {"id": rid, "subject": "physics", "level": "старшая школа", "topic": "закон Кулона",
            "language": lang, "task": "t", "correct_answer": "8,4", "student_answer": "4",
            "is_correct": correct, "error_type": "x", "ref_diagnosis": diag,
            "ref_hints": " | ".join(hints), "ref_check": check}


def test_clean_row_has_no_serious_defects():
    assert not set(a.audit_row(_row())) & set(a.SERIOUS)


@pytest.mark.parametrize("name, row", [
    ("kk_foreign", _row("kk", "Сен бастапқы соманы қоспадың.",
                        ("Сложный пайыз формуласын қолдан: A = P(1 + r)^t", "Мөлшерлемені бөлшекке айналдыр"),
                        "Екі жылдан кейін сома қалай өзгереді?")),
    ("register", _row(hints=("Найдите точки пересечения", "Вычислите интеграл разности"))),
    ("register", _row("kk", "Сен коэффициентті ескермедің.",
                      ("Молярлық массасын есептеу", "Теориялық массасын табу"), "Шығым қандай болады?")),
    ("register", _row("kk", "Сен коэффициентті ескермедің.",
                      ("Атомдық массаларын қосыңыз", "Молярлық массасын еске түсір"), "Шығым қандай болады?")),
    ("step_computes", _row(hints=("Молярная масса FeS = 56 + 32 = 88 г/моль", "Найди количество вещества"))),
    ("diag_hedge", _row(diag="Ты неверно определил общее число исходов или количество благоприятных.")),
    ("diag_hedge", _row("kk", "Сен интегралды дұрыс есептемегенсің немесе шектерді шатастырдың.",
                        ("Қиылысу нүктелерін тап", "Айырманы интегралда"), "Аудан теріс бола ма?")),
    ("markup", _row(diag="Ты взял формулу $S = at^2$ без деления на 2.")),
    ("fallback", _row(hints=("Перечитай условие и выпиши, что дано и что нужно найти",
                             "Запиши закон Кулона и подставь заряды"))),
    ("check_multi", _row(check="Как изменится сила? А если расстояние вдвое больше?")),
    ("formula_only", _row(diag="Верно: F = k·q₁·q₂/r².", correct="true")),
    ("bare_step", _row(hints=("pOH = −lg[OH⁻]", "Найди pH через pOH"))),
])
def test_detector_fires(name, row):
    assert name in a.audit_row(row)


@pytest.mark.parametrize("row", [
    # варианты после «а нужно» — как надо, а не перечисление ошибок
    _row(diag="Ты умножил скорость на время, а нужно взять среднюю скорость или формулу пути."),
    # «1 немесе 2» — из условия задачи
    _row("kk", "Сен әр сатыда 2 таңдау бар деп санадың, ал шегіртке 1 немесе 2 сатыға секіреді.",
         ("f(n) деп белгіле", "Рекуррентті қатынас жаз"), "Үшінші сатыға неше тәсіл бар?"),
    # ученик прав: перечисление способов законно
    _row(diag="Верно: ты правильно применил правило Саррюса или разложение по строке.", correct="true"),
])
def test_hedge_not_fired(row):
    assert "diag_hedge" not in a.audit_row(row)


def test_substitution_is_not_computation():
    row = _row(hints=("Переведи расстояние в метры: r = 0,05 м", "80 см = 0,8 м, подставь в формулу"))
    assert "step_computes" not in a.audit_row(row)


def test_kbyte_is_not_vy_form():
    row = _row(hints=("Объём в Кбайте раздели на 8", "Переведи биты в байты"))
    assert "register" not in a.audit_row(row)


def test_serious_detectors_rare_on_reference():
    """На эталонах train.csv серьёзные детекторы почти молчат: иначе они ложные."""
    rep = a.summarize(a.read_csv(a.TRAIN))
    serious = a.calibrated_serious(rep)
    assert set(serious) == set(a.SERIOUS)
    for lang in ("ru", "kk"):
        assert rep[lang]["serious"] / rep[lang]["rows"] <= a.FALSE_RATE


def _write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_write_clean(tmp_path):
    rows = [_row(rid="1"), _row(rid="2", diag="Ты ошибся в знаке функции или производной."),
            _row("kk", "Сен формулада синустың орнына косинусты қолдандың.",
                 ("ЭҚК формуласын жаз", "Бұрыштың синусын қой"), "Бұрыш 90° болса, ЭҚК қандай?", rid="3")]
    src, out = tmp_path / "in.csv", tmp_path / "clean.csv"
    _write(src, rows)
    assert a.main(["--synth", str(src), "--write-clean", str(out), "--json", str(tmp_path / "r.json")]) == 0
    kept = a.read_csv(out)
    assert [r["id"] for r in kept] == ["1", "3"]
    assert list(kept[0]) == list(rows[0])
    assert src.read_text(encoding="utf-8").count("\n") == 4  # вход не тронут


@pytest.mark.parametrize("name", ["synth_final.csv", "synth_train.csv", "in.csv"])
def test_write_clean_refuses_protected(tmp_path, name):
    src = tmp_path / "in.csv"
    _write(src, [_row()])
    with pytest.raises(SystemExit):
        a.main(["--synth", str(src), "--write-clean", str(tmp_path / name)])
