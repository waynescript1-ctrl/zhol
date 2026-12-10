"""Правила kk_fix против заикания малой модели, арабской графики и латинских двойников казахских букв.

Каждое правило: до/после на живых ответах замера и «ничего не меняется» на эталонах и синтетике.
"""
import csv
from pathlib import Path

import pytest

from app.kk_fix import fix_kk_text, fix_scripts, fix_stutter, fix_verbal_noun

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("bad,good", [
    ("Желіде кемінде екеуінен атымен атымен тұрады ма?", "Желіде кемінде екеуінен атымен тұрады ма?"),
    ("оңнан солға қарай нөлден бастап нөлден бастап оқы", "оңнан солға қарай нөлден бастап оқы"),
    ("Жалпы жалпы кедергі", "Жалпы кедергі"),
    ("Токтен соңғы уақытқытқыт кернеу қандай?", "Токтен соңғы уақыт кернеу қандай?"),
    ("иықтарының қатынас иықтарының қатынас иықтарының қатынас", "иықтарының қатынас"),
    ("моль моль", "моль"),
])
def test_stutter_collapsed(bad, good):
    assert fix_stutter(bad) == good
    assert fix_kk_text(bad) == fix_kk_text(good)


@pytest.mark.parametrize("text", [
    "Бір-бір", "ха-ха-ха", "2 2", "R R", "x x x", "Ал енді ал", "бір бірден", "ең үлкен",
    "Екі сан екі есе үлкен", "кері ретпен",
])
def test_stutter_leaves_normal_text(text):
    assert fix_stutter(text) == text


@pytest.mark.parametrize("bad,good", [
    ("100%-ға бөлуды ұмытпа", "100%-ға бөлуді ұмытпа"),
    ("Массалар қатынасын бөлуды керек", "Массалар қатынасын бөлуді керек"),
    ("Түсінуды тексер", "Түсінуді тексер"),
    ("есептеуды", "есептеуді"),
    ("оқуді", "оқуды"),
])
def test_verbal_noun_accusative(bad, good):
    assert fix_verbal_noun(bad) == good


@pytest.mark.parametrize("text", [
    "бөлуді", "оқуды", "қосуды", "көбейтуді", "интегралдауды", "жауды", "ауды", "Бөлуді ұмытпа",
    "радиусты", "секундты", "ақиқатты", "көрсетуді",
])
def test_verbal_noun_leaves_correct(text):
    assert fix_verbal_noun(text) == text


def test_bayes_template_word_restored():
    # «мүлде болса» — обратный смысл; шаблон эталона: «Егер ауру мүлде кездеспесе»
    assert fix_kk_text("Егер ауру мүлні болса, ауру болу ықтималдығы") == \
        "Егер ауру мүлде кездеспесе, ауру болу ықтималдығы"
    assert fix_kk_text("Ол мүлні жоқ") == "Ол мүлде жоқ"


def test_arabic_script_removed_from_cyrillic_word():
    assert fix_scripts("Екілік іздеу 100 санын құيدан келген массивте") == \
        "Екілік іздеу 100 санын құан келген массивте"


def test_latin_lookalikes_of_kazakh_letters():
    assert fix_scripts("жолıн тап") == "жолін тап"
    assert fix_scripts("Әрıп") == "Әріп"
    assert fix_scripts("kəm") == "kəm"  # слово без кириллицы не трогаем
    assert fix_scripts("қатəр") == "қатәр"
    # турецкое слово целиком латиницей остаётся как есть
    assert fix_scripts("bağlı") == "bağlı"


def _kk_fields(files):
    for name in files:
        with open(ROOT / "data" / name, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["language"] != "kk":
                    continue
                for key in ("task", "ref_diagnosis", "ref_hints", "ref_check"):
                    yield name, row.get("id"), key, row[key]


def test_new_rules_change_nothing_in_references_and_synth():
    changed = []
    for name, rid, key, text in _kk_fields(("train.csv", "check.csv", "synth/synth_final.csv")):
        for fn in (fix_stutter, fix_verbal_noun):
            if fn(text) != text:
                changed.append((fn.__name__, name, rid, key))
        # скрипты: только казахская/латинская графика эталона, без арабской и двойников
        if any("؀" <= ch <= "ۿ" or ch in "ıİəƏ" for ch in text):
            changed.append(("script", name, rid, key))
    assert changed == []
