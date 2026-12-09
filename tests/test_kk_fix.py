import csv
from pathlib import Path

import pytest

from app.kk_fix import fix_kk_answer, fix_kk_text, last_word, suffix_for
from app.tutor import TutorAnswer

ROOT = Path(__file__).resolve().parent.parent

DATIVE = {"0": "ге", "1": "ге", "2": "ге", "3": "ке", "4": "ке", "5": "ке", "6": "ға",
          "7": "ге", "8": "ге", "9": "ға", "10": "ға", "20": "ға", "30": "ға", "40": "қа",
          "50": "ге", "60": "қа", "70": "ке", "80": "ге", "90": "ға", "100": "ге", "1000": "ға"}


@pytest.mark.parametrize("number,right", DATIVE.items())
def test_dative_table(number, right):
    for wrong in ("ға", "ге", "қа", "ке"):
        assert fix_kk_text(f"{number}-{wrong} тең") == f"{number}-{right} тең"


@pytest.mark.parametrize("number,word", [("25", "бес"), ("120", "жиырма"), ("300", "жүз"),
                                         ("2000", "мың"), ("3000000", "миллион"), ("0", "нөл")])
def test_last_word(number, word):
    assert last_word(number) == word


@pytest.mark.parametrize("number,suffix,right", [
    ("10", "нің", "ның"), ("1", "нің", "дің"), ("3", "дің", "тің"), ("6", "дың", "ның"),
    ("10", "дан", "нан"), ("6", "нан", "дан"), ("4", "ден", "тен"), ("50", "ten", None),
    ("5", "де", "те"), ("10", "та", "да"), ("40", "да", "та"),
    ("2", "ді", "ні"), ("10", "ны", "ды"), ("3", "ді", "ті"),
    ("6", "ы", "сы"), ("4", "сі", "і"), ("50", "сі", "і"), ("50", "ді", "ді"),
    ("50", "ке", "ге"), ("50", "ден", "ден"), ("1000", "нің", "ның"),
])
def test_other_cases(number, suffix, right):
    assert suffix_for(number, suffix) == right


@pytest.mark.parametrize("text", [
    "8,31-ге", "2,5-ке", "1 000-ге", "x2-ге", "10^3-ке", "2-ші", "3-тегі", "5-не", "4-нде",
    "37%-ға", "1/d-ны", "007-ге", "abc4-ге",
])
def test_untouched(text):
    assert fix_kk_text(text) == text


def test_keeps_correct_and_case():
    assert fix_kk_text("3-ке тең, 16-ның, 4-ГЕ") == "3-ке тең, 16-ның, 4-КЕ"
    assert fix_kk_text("Значит, x = 4-ге тең.") == "Яғни, x = 4-ке тең."
    assert fix_kk_text("Тапсырма мен ответы") == "Тапсырма мен ответы"


def test_answer_only_for_kk():
    ans = TutorAnswer("4-ге бөл", ["3-ге көбейт", "значит"], "6-ге?")
    fixed = fix_kk_answer(ans, {"language": "kk"})
    assert fixed.to_dict() == {"diagnosis": "4-ке бөл", "hint_steps": ["3-ке көбейт", "яғни"],
                               "check_question": "6-ға?"}
    assert fix_kk_answer(ans, {"language": "ru"}) is ans


def test_references_unchanged():
    changed = []
    for name in ("train.csv", "check.csv"):
        with open(ROOT / "data" / name, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["language"] != "kk":
                    continue
                for key in ("task", "ref_diagnosis", "ref_hints", "ref_check"):
                    if fix_kk_text(row[key]) != row[key]:
                        changed.append((name, row["id"], key))
    assert changed == []


def test_russian_function_words_inside_kazakh_are_replaced():
    from app.kk_fix import fix_kk_text
    assert fix_kk_text("Күш береді — это импульс.") == "Күш береді — бұл импульс."
    assert fix_kk_text("Оның мәні өзгереді ли?") == "Оның мәні өзгереді ме?"
    assert fix_kk_text("Жауап дұрыс па ли?").endswith("ма?")
    assert fix_kk_text("Бұл ережені тексер немесе қайта шығар.") == "Бұл ережені тексер немесе қайта шығар."
