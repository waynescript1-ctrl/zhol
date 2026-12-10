"""Механические сбои казахской морфологии в ответах модели (app.kk_fix.fix_morph)."""
import csv
import re
from pathlib import Path

import pytest

from app.kk_fix import fix_kk_answer, fix_kk_text, fix_morph
from app.tutor import TutorAnswer

ROOT = Path(__file__).resolve().parent.parent
FILES = ("train.csv", "check.csv", "synth/holdout_topics.csv")
FIELDS = ("task", "ref_diagnosis", "ref_hints", "ref_check")
WORD = re.compile(r"[^\W\d_]+")


def _kk_fields():
    for name in FILES:
        with open(ROOT / "data" / name, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["language"] == "kk":
                    for key in FIELDS:
                        yield name, row["id"], key, row[key]


@pytest.mark.parametrize("bad,good", [
    # из ответов модели на check.csv и проверочных запросах
    ("фотон энергиясысына қостың", "фотон энергиясына қостың"),
    ("500 түйін болуу үшін", "500 түйін болу үшін"),
    ("екі есе азайтарады?", "екі есе азайтады?"),
    ("120 теңгеке бөлдің", "120 теңгеге бөлдің"),
    # те же сбои в других формах
    ("Энергиясысы", "Энергиясы"), ("шамасысының", "шамасының"), ("мәселесісіне", "мәселесіне"),
    ("болууға", "болуға"), ("БОЛУУ", "БОЛУ"), ("көбейтереді", "көбейтеді"),
    ("теңгеқа", "теңгеге"), ("Теңгеке", "Теңгеге"),
])
def test_fixes(bad, good):
    assert fix_morph(bad) == good
    assert fix_kk_text(bad) == good


@pytest.mark.parametrize("word", [
    "қайсысы", "қайсысына", "әрқайсысының",   # қай + сы + сы — верно
    "кісісі", "кісісіне",                      # кісі + сі
    "туу", "жуу", "қуу", "сауу", "жауу",      # основа на «у» или гласную + у
    "қайтарады", "шығарады", "көтереді", "тексереді", "береді",  # каузатив -ар/-ер и основы на -ер
    "энергиясына", "болу", "азайтады", "теңгеге", "теңге",
])
def test_correct_words_untouched(word):
    assert fix_morph(word) == word


def test_reference_fields_unchanged():
    changed = [(n, i, k) for n, i, k, text in _kk_fields() if fix_morph(text) != text]
    assert changed == []


def test_no_reference_word_changed():
    vocab = {w for *_, text in _kk_fields() for w in WORD.findall(text)}
    assert [w for w in vocab if fix_morph(w) != w] == []


def test_answer_fields_fixed_for_kk_only():
    ans = TutorAnswer("Сен фотон энергиясысына қостың.", ["Түйін болуу үшін маска керек"],
                      "Ядролар саны екі есе азайтарады ма?")
    out = fix_kk_answer(ans, {"language": "kk"})
    assert out.to_dict() == {"diagnosis": "Сен фотон энергиясына қостың.",
                             "hint_steps": ["Түйін болу үшін маска керек"],
                             "check_question": "Ядролар саны екі есе азайтады ма?"}
    assert fix_kk_answer(ans, {"language": "ru"}) is ans
