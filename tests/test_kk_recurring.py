"""Повторяющиеся ошибки казахских ответов модели (замер F2/F1/F2b, по ≥3 случая на правило).

Для каждого правила: до/после на живых строках ответов, «правильный текст не меняется» и
ни одного изменения на kk-полях эталонов, синтетики и наборов проверки.
"""
import csv
import re
from pathlib import Path

import pytest

from app.kk_fix import (KK_FORMS, _UNIT_SUFFIX, fix_foreign, fix_formula_letters, fix_kk_text,
                        fix_recurring, fix_unit_suffixes)

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- окончания после единиц

@pytest.mark.parametrize("bad,good", [
    ("Сен формулаға 41 см-ты қойдың, ал формула 58 см-ға көбейтіледі.",
     "Сен формулаға 41 см-ді қойдың, ал формула 58 см-ге көбейтіледі."),
    ("58 см-ға көбейтіндіге 41 см-ды көбейт", "58 см-ге көбейтіндіге 41 см-ді көбейт"),
    ("12 Ом мен 1 А-ны қой", "12 Ом мен 1 А-ді қой"),
    ("H₂SO₄ 19,5 г-тан 20,0 г-ға дейін", "H₂SO₄ 19,5 г-нан 20,0 г-ға дейін"),
    ("Fe 280 г-дан зат мөлшерін тап", "Fe 280 г-нан зат мөлшерін тап"),
    ("кедергісі 1000 Ом-қа айналғанда", "кедергісі 1000 Ом-ға айналғанда"),
    ("Кернеуі 2 В-ден 15 В-ге дейін", "Кернеуі 2 В-тан 15 В-қа дейін"),
    ("3 кОм-ты, 60 кДж-қа", "3 кОм-ды, 60 кДж-ге"),
])
def test_unit_suffix_fixed(bad, good):
    assert fix_unit_suffixes(bad) == good
    assert fix_kk_text(bad) == good


@pytest.mark.parametrize("text", [
    # формы из kk-эталонов
    "15 Ом-нан", "8 Ом-ды", "220 мкФ-ты", "300 К-ге", "20 см-ді", "60 кДж-ге", "5 г-ды", "10 с-ты",
    "60 Вт-тан", "60 Вт-қа", "4 В-ты", "3 Ом-ның", "100 г-ға", "2 л-мен", "5 см-мен",
    # без числа, переменные, притяжательная форма — не трогаем
    "R₂-ге", "Ом-ы: R = U / I", "А-ға", "нүкте А-ны", "x = 2·В-ге", "5 мс-пен", "2 моль-ға",
])
def test_unit_suffix_leaves_correct(text):
    assert fix_unit_suffixes(text) == text


# ---------------------------------------------------------------- кириллица в формулах

@pytest.mark.parametrize("bad,good", [
    ("О₂ газының молярлық массасын тап", "O₂ газының молярлық массасын тап"),
    ("Zn → ZnO ережесімен n(О) = n(Зn)·m(О)/m(Зn)", "Zn → ZnO ережесімен n(O) = n(Zn)·m(O)/m(Zn)"),
    ("ЗnSO₄-қа тең заттар", "ZnSO₄-қа тең заттар"),
    ("Н₂О және СО₂", "H₂O және CO₂"),
    ("Зn-ді ал", "Zn-ді ал"),
])
def test_formula_letters_fixed(bad, good):
    assert fix_formula_letters(bad) == good
    assert fix_kk_text(bad) == good


@pytest.mark.parametrize("text", [
    "R₁ = 4,7 кОм және R₂ = 2,2 кОм", "O₂ газы", "Ом заңы", "ЭҚК-і 9 В", "Зат мөлшері", "Сен (А) нүктесі",
    "n(O) = m/M", "Кn", "Оның массасы", "U₁ + U₂", "А және В", "(Б)", "ВА",
])
def test_formula_letters_leave_text(text):
    assert fix_formula_letters(text) == text


# ---------------------------------------------------------------- устойчивые обороты

@pytest.mark.parametrize("bad,good", [
    ("Сен P(ауру | тест +) ықтималдығын тесттің сезімталдығы P(тест + | ауру) мәнімен шатады.",
     "Сен P(ауру | тест +) ықтималдығын тесттің сезімталдығы P(тест + | ауру) мәнімен шатастырдың."),
    ("ал қуаттың формуласында кернеуді токқа көбейтуді керек еді.",
     "ал қуаттың формуласында кернеуді токқа көбейту керек еді."),
    ("оны теориялық массаға көбейтіп, 100%-ға бөлуды керек.",
     "оны теориялық массаға көбейтіп, 100%-ға бөлу керек."),
    ("Таңдалған адресдер: 2^20 - 2", "Таңдалған адрестер: 2^20 - 2"),
    ("Адресларды жазып, салыстыр", "Адрестерді жазып, салыстыр"),
    ("кең таратын адрес қай адресқа тең?", "кең таратын адрес қай адреске тең?"),
    ("барлық адресдердің саны", "барлық адрестердің саны"),
    ("Ұшу қашықтығы формуласында екі еселен бұрыштың синусы тұр",
     "Ұшу қашықтығы формуласында екі еселенген бұрыштың синусы тұр"),
])
def test_recurring_fixed(bad, good):
    assert fix_recurring(bad) == good
    assert fix_kk_text(bad) == good


def test_kolddene_restored():
    assert fix_kk_text("Бастапқы жылдамдықты көлдене перпендикуляр жылдамдыққа жікте") == \
        "Бастапқы жылдамдықты көлденең перпендикуляр жылдамдыққа жікте"
    assert "көлдене" in KK_FORMS


@pytest.mark.parametrize("text", [
    "Сен P(ауру | тест +) ықтималдығын P(тест + | ауру) мәнімен шатастырдың.",
    "Ол жіпті шатады.",                       # без «Сен» в предложении
    "Сен дұрыс таптың. Бала жіпті шатады.",   # «Сен» в другом предложении
    "кернеуді токқа көбейту керек еді", "Бөлуді ұмытпа", "Оны білуді керек етеді",
    "бөлуді керекті жерде", "адресі", "адресін", "адрестер", "адрестерді", "адреске", "адресті",
    "IP-адрес", "адресаты", "екі еселенген бұрыш", "Еселенген бұрыштың", "екі есе бұрыш",
    "көлденең", "көлденеңінен",
])
def test_recurring_leaves_correct(text):
    assert fix_kk_text(text) == text


def test_ru_text_untouched():
    assert fix_foreign("Подставь 41 см-ты", "ru") == "Подставь 41 см-ты"
    assert fix_foreign("О₂", "ru") == "О₂"


# ---------------------------------------------------------------- эталоны и синтетика

def _kk_fields():
    files = [ROOT / "data" / "train.csv", ROOT / "data" / "check.csv",
             *sorted((ROOT / "data" / "synth").glob("*.csv")), *sorted((ROOT / "data" / "eval").glob("*.csv"))]
    for path in files:
        with open(path, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("language") != "kk":
                    continue
                for key in ("task", "ref_diagnosis", "ref_hints", "ref_check"):
                    if row.get(key):
                        yield path.name, row.get("id"), key, row[key]


def test_new_rules_change_no_reference_field():
    changed = [(name, rid, key) for name, rid, key, text in _kk_fields()
               for fn in (fix_unit_suffixes, fix_formula_letters, fix_recurring)
               if fn(text) != text]
    assert changed == []


def test_unit_rule_is_exercised_on_references():
    # правило видит десятки форм эталонов («15 Ом-нан», «220 мкФ-ты») и все они уже верные
    n = sum(len(_UNIT_SUFFIX.findall(text)) for _, _, _, text in _kk_fields())
    assert n >= 30


def test_wrong_forms_absent_and_right_forms_present_in_references():
    blob = "\n".join(text for _, _, _, text in _kk_fields())
    for bad in ("шатады", "көлдене", "адресдер", "адреслар", "адресқа"):
        assert not re.search(rf"(?<![\w-]){bad}(?![\w-])", blob, re.I), bad
    assert not re.search(r"\w+у(ды|ді)\s+керек(?!\s+ет)", blob)
    assert not re.search(r"еселен\s+бұрыш", blob)
    for good in ("шатастырдың", "көлденең", "адрестер", "еселенген бұрыш", "у керек"):
        assert good in blob, good
