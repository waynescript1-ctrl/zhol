"""Казахские проверки (data/synth/kk_checks.py), ремонт частиц и словоформ (app/kk_fix.py),
разбор kk-ответов замера (scripts/kk_review.py)."""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

from app.kk_fix import KK_FORMS, fix_forms, fix_kk_text, fix_particles, particle_for

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data" / "synth"))
import audit_synth as A  # noqa: E402
import kk_checks as K  # noqa: E402


def _kk_fields(path: Path) -> list[str]:
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["language"] == "kk":
                out += [r["ref_diagnosis"], *r["ref_hints"].split(" | "), r["ref_check"]]
    return [t for t in out if t]


ETALON = _kk_fields(ROOT / "data" / "train.csv") + _kk_fields(ROOT / "data" / "check.csv")


# ---------------------------------------------------------------- частица

@pytest.mark.parametrize("word, right", [
    ("өзгереді", "ме"), ("бола", "ма"), ("бар", "ма"), ("келу", "ме"),       # гласная, р, у
    ("жоқ", "па"), ("тексерсек", "пе"), ("дұрыс", "па"),                  # глухие
    ("мүмкін", "бе"), ("тең", "бе"), ("сан", "ба"), ("жаз", "ба"),          # м н ң ж з
    ("секунд", "па"),                                                       # д в заимствовании
])
def test_particle_rule(word, right):
    assert particle_for(word) == right


@pytest.mark.parametrize("word", ["кельвин", "моль", "x", "5", "a1"])
def test_particle_unknown_words_untouched(word):
    assert particle_for(word) is None


@pytest.mark.parametrize("bad, good", [
    ("Сол сынақтарда жауап өзгереді бе?", "Сол сынақтарда жауап өзгереді ме?"),
    ("Молекулалар саны артуы керек пе, әлсе өзгеше пе?", "Молекулалар саны артуы керек пе, әлсе өзгеше ме?"),
    ("Нәтиже жоқ ма?", "Нәтиже жоқ па?"),
    ("Бұл тең ме?", "Бұл тең бе?"),
])
def test_fix_particles(bad, good):
    assert fix_particles(bad) == good
    assert K.check_particle(bad)
    assert not K.check_particle(good)


def test_li_uses_particle_rule():
    assert fix_kk_text("Нәтиже жоқ ли?") == "Нәтиже жоқ па?"
    assert fix_kk_text("Оның мәні өзгереді ли?") == "Оның мәні өзгереді ме?"


# ---------------------------------------------------------------- словоформы

@pytest.mark.parametrize("bad, good", [
    ("Барлық шешімдер: 12x = πn, яғені n — бүтін сан", "Барлық шешімдер: 12x = πn, яғни n — бүтін сан"),
    ("5 моль газның көлемі қандай?", "5 моль газдың көлемі қандай?"),
    ("Осы концентрацияды екі есе бөл", "Осы концентрацияны екі есе бөл"),
    ("Жүкті алымға қойса, периоді қалай өзгереді?", "Жүкті алымға қойса, периоды қалай өзгереді?"),
    ("Теріс санны тексер", "Теріс санды тексер"),
    ("Дұрыс: ты итерациялар санын дәл есептедің.", "Дұрыс: сен итерациялар санын дәл есептедің."),
])
def test_fix_forms(bad, good):
    assert fix_forms(bad) == good
    assert fix_kk_text(bad) == good


def test_forms_are_never_in_etalon_and_norm_is():
    blob = "\n".join(ETALON)
    import re
    for bad in KK_FORMS:
        assert not re.search(rf"(?<![\w-]){bad}(?![\w-])", blob.lower()), bad
    assert any(good in t for t in ETALON for good in KK_FORMS.values())


def test_repairs_change_no_etalon_field():
    """0 порч: ни одно kk-поле эталонов train.csv и check.csv не меняется новыми правками."""
    changed = [t for t in ETALON if fix_particles(fix_forms(t)) != t]
    assert changed == []


def test_particle_rule_is_exercised_on_etalon():
    from app.kk_fix import _PARTICLE
    n = sum(1 for t in ETALON for m in _PARTICLE.finditer(t) if particle_for(m.group(1)))
    assert n >= 300  # правило проверено на сотнях частиц эталона, все верные


# ---------------------------------------------------------------- детекторы

@pytest.mark.parametrize("name, text", [
    ("suffix", "Кернеу қанша секундтен үлкен болса?"),
    ("suffix", "Пирсондің теңдеуі бойынша есепте"),
    ("suffix", "Теріс санны жазып шештің бе?"),
    ("suffix", "Тұрақты 5 моль газның көлемі қандай?"),
    ("suffix", "Осы концентрацияды екі есе бөл"),
    ("bad_alt", "Ядролар саны екі есе азая ма, әлсіз?"),
    ("bad_alt", "Бір тәсіл ме, әлді?"),
    ("bad_alt", "Сенің тәсілің бойынша неге тең? Ал ше?"),
    ("repeat", "pH мәнін тауып тұрған заттың pH мәнін тауып тұрған заттың pH мәнін тауып тұрған заттың"),
    ("fragment", "x^n функциясының алғашқы функциясы x^(n+1)/(n−)"),
    ("fragment", "Дәреженің модулі модульдің дәрежесіне тең:"),
    ("particle", "Жауап өзгереді бе?"),
])
def test_detectors_catch(name, text):
    assert K.CHECKS[name](text)


@pytest.mark.parametrize("text", [
    "Сен есептедің, бірақ коэффициентті ескермедің.",       # -дің: глагол, не родительный
    "Шарты бойынша санды тап",                             # шарт+ы: притяжательное
    "Радиусқа көбейт, диагональды тап",                    # заимствования
    "Минордың алдындағы таңбаны тексер: +, −, +",          # перечень знаков, не обрыв
    "Еріген зат диссоциацияланса, қату температурасы төмендей ме, әлде көтеріле ме?",
])
def test_detectors_quiet_on_good_text(text):
    assert K.check_fields([text]) == {}


def test_detectors_zero_on_etalon():
    hits = [(t, K.check_fields([t])) for t in ETALON]
    assert [h for h in hits if h[1]] == []


def test_audit_has_kk_detectors_and_they_are_serious():
    for name in ("kk_particle", "kk_suffix", "kk_bad_alt", "kk_repeat", "kk_fragment"):
        assert name in A.SERIOUS
    row = {"id": "1", "language": "kk", "is_correct": "false", "ref_diagnosis": "Сен формуланы шатастырдың.",
           "ref_hints": "Формуланы жаз | Мәндерді қой", "ref_check": "Нәтиже өзгереді бе?"}
    assert "kk_particle" in A.audit_row(row)
    assert "kk_particle" not in A.audit_row({**row, "language": "ru"})


def test_pipe_split_detector():
    row = {"id": "2", "language": "kk", "is_correct": "false", "ref_diagnosis": "Сен модульді ескермедің.",
           "ref_hints": "Дәреженің модулі: |zⁿ| = |z|ⁿ | Модульді тап", "ref_check": "Модуль неге тең?"}
    assert A.d_pipe_split(row, "kk")
    assert not A.d_pipe_split({**row, "ref_hints": "Модульді тап | Дәрежеге шығар"}, "kk")


# ---------------------------------------------------------------- разбор замера

def _review():
    spec = importlib.util.spec_from_file_location("kk_review", ROOT / "scripts" / "kk_review.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_review_labels_cover_report_and_types_known():
    R = _review()
    report = R.ROOT / "reports" / "image_f1" / "BENCH_REPORT.md"
    if not report.exists():
        pytest.skip("нет отчёта замера")
    kk = {k for k, v in R.parse_report(report).items() if v["lang"] == "kk"}
    assert kk == set(R.MANUAL)
    assert all(t in R.TYPES for v in R.MANUAL.values() for t in v)


def test_weak_topics_kk_file_lists_generator_functions():
    R = _review()
    spec = importlib.util.spec_from_file_location("gen_tasks_t", ROOT / "data" / "synth" / "gen_tasks.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    names = {t[3].__name__ for t in gen.TOPICS}
    path = ROOT / "data" / "synth" / "weak_topics_kk.txt"
    fns = [s.strip() for s in path.read_text(encoding="utf-8").splitlines() if s.strip() and not s.startswith("#")]
    assert fns and set(fns) <= names and len(fns) == len(set(fns))
    assert {fn for fn, _ in R.RELATED.values()} <= names
