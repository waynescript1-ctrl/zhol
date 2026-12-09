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


def test_foreign_words_with_one_translation_are_fixed_in_kk():
    from app.kk_fix import fix_foreign
    assert fix_foreign("ΔH = ΔH_f(продуктар) − ΔH_f(реагенттер)", "kk") == "ΔH = ΔH_f(өнімдер) − ΔH_f(реагенттер)"
    assert fix_foreign("ΔH-тағы теріс знак — жылу", "kk") == "ΔH-тағы теріс таңба — жылу"
    assert fix_foreign("Екілік іздеуде А и Б массивтері", "kk") == "Екілік іздеуде А және Б массивтері"
    assert fix_foreign("Аргументі меньше 1 болатын логарифм", "kk") == "Аргументі 1-ден кіші болатын логарифм"
    assert fix_foreign("x − 2 больше 0 болуы керек", "kk") == "x − 2 0-ден үлкен болуы керек"
    assert fix_foreign("1 mol реагент → қандай mol NH₃?", "kk") == "1 моль реагент → қандай моль NH₃?"
    # «реагент» — термин kk-эталонов; «больше» без целого числа не трогаем
    assert fix_foreign("Әр реагенттің мөлшерін тап", "kk") == "Әр реагенттің мөлшерін тап"
    assert fix_foreign("больше 1,5 болса", "kk") == "больше 1,5 болса"


def test_english_inserts_in_ru():
    from app.kk_fix import fix_foreign
    assert (fix_foreign("если период полураспада shorter than 1 час?", "ru")
            == "если период полураспада короче, чем 1 час?")
    assert fix_foreign("Используй floor division: ceil(n/2)", "ru") == "Используй целочисленное деление: ceil(n/2)"
    assert (fix_foreign("часть ионов H⁺ comes from the acid, а не только from the dissociation.", "ru")
            == "часть ионов H⁺ поступает из кислоты, а не только от диссоциации.")
    assert fix_foreign("поиск элемента at index 45", "ru") == "поиск элемента с индексом 45"
    assert (fix_foreign("задача на перестановки без повторений (permutations without repetition).", "ru")
            == "задача на перестановки без повторений.")
    # формулы и обозначения не трогаем
    assert fix_foreign("Ты применил lim sin t / t = 1", "ru") == "Ты применил lim sin t / t = 1"


def test_fixed_field_is_kept_instead_of_fallback():
    from app.tutor import _wrong_lang, force_language
    for text in ("Мөлшерді тауып, оның өзгереді ли?", "Екілік іздеуде А и Б сұрыпталған",
                 "Сен log₂ аргументтерге меньше 1 болатын", "2^l − 1 — это инверсия маскисы",
                 "Центростремительное ускорение: a = v²/R", "ΔH = ΔH_f(продуктар) − ΔH_f(реагенттер)"):
        assert not _wrong_lang("kk")(text), text
    # если после замен остались русские основы — это русский текст, а не калька: запасной текст
    for text in ("Проверь шаг с множителем.", "Если функция сложная, умножь на производную внутренней.",
                 "Проверь каждый шаг цепного правила."):
        assert _wrong_lang("kk")(text), text
    ans = TutorAnswer("ΔH-тағы теріс знак — жылу бөлінеді", ["А и Б салыстыр", "x − 2 больше 0 болуы керек"],
                      "Оның мәні өзгереді ли?")
    out = fix_kk_answer(force_language(ans, "kk"), {"language": "kk"})
    assert out.to_dict() == {"diagnosis": "ΔH-тағы теріс таңба — жылу бөлінеді",
                             "hint_steps": ["А және Б салыстыр", "x − 2 0-ден үлкен болуы керек"],
                             "check_question": "Оның мәні өзгереді ме?"}


def test_ru_answer_gets_english_fixed():
    ans = TutorAnswer("Верно.", ["Используй floor division"], "Что, если период shorter than 1 час?")
    out = fix_kk_answer(ans, {"language": "ru"})
    assert out.hint_steps == ["Используй целочисленное деление"]
    assert out.check_question == "Что, если период короче, чем 1 час?"


def test_all_references_unchanged_by_fix_foreign():
    from app.kk_fix import fix_foreign
    changed = []
    for name in ("train.csv", "check.csv", "synth/holdout_topics.csv"):
        with open(ROOT / "data" / name, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                for key in ("task", "ref_diagnosis", "ref_hints", "ref_check"):
                    if fix_foreign(row[key], row["language"]) != row[key]:
                        changed.append((name, row["id"], key))
    assert changed == []
