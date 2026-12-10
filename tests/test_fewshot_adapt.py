"""Подстановка чисел и формул условия задачи в эталон группы (FEWSHOT_ADAPT=1)."""
from app import lookup


def test_numbers_aligned_by_position():
    subs = lookup.task_substitutions("Найди f′(1), если f(x) = (3x − 4)^2.", "Найди f′(2), если f(x) = (5x − 1)^2.")
    assert subs == {"1": "2", "3": "5", "4": "1"}


def test_formula_words_replaced():
    subs = lookup.task_substitutions("Найди массовую долю O в KMnO₄ (M = 158).", "Найди массовую долю O в H₃PO₄ (M = 98).")
    assert subs["KMnO₄"] == "H₃PO₄" and subs["158"] == "98"


def test_unrelated_tasks_give_nothing():
    assert lookup.task_substitutions("Сколько молей в 18 г воды?", "Найди производную sin(3x) в точке 0.") == {}


def test_adapt_reference_changes_only_reference_fields():
    ex = {"task": "Алфавит из 26 символов, текст из 200 символов.", "ref_hints": "Для алфавита из 26 символов найди i | Умножь i на 200",
          "ref_diagnosis": "Ошибка в 26", "ref_check": "Сколько бит на символ?", "topic": "zz-test", "language": "ru"}
    row = {"task": "Алфавит из 30 символов, текст из 64 символов."}
    out = lookup.adapt_reference(ex, row)
    assert out["ref_hints"] == "Для алфавита из 30 символов найди i | Умножь i на 64"
    assert out["ref_diagnosis"] == "Ошибка в 30" and out["task"] == ex["task"] and ex["ref_hints"].endswith("200")


def test_inline_message_uses_adapted_reference(monkeypatch):
    from app import tutor
    monkeypatch.setenv("FEWSHOT_PLACE", "inline")
    monkeypatch.setenv("FEWSHOT_ADAPT", "1")
    ex = {"task": "Алфавит из 26 символов, текст из 200 символов.", "correct_answer": "125", "student_answer": "130",
          "ref_diagnosis": "Для 26 символов нужно 5 бит", "ref_hints": "Найди i | Умножь на 200", "ref_check": "Сколько бит?",
          "topic": "zz-test", "language": "ru", "_group": "1"}
    row = {"task": "Алфавит из 30 символов, текст из 64 символов.", "correct_answer": "40", "student_answer": "45",
           "subject": "информатика", "topic": "zz-test", "language": "ru"}
    text = "\n".join(m["content"] for m in tutor.build_messages(row, [ex]) if isinstance(m.get("content"), str))
    assert "Умножь на 64" in text and "Умножь на 200" not in text


def test_group_rejected_for_other_topic_words(monkeypatch):
    """«Из десятичной в двоичную» похоже на «из шестнадцатеричной в десятичную», а арифметическая
    прогрессия — на геометрическую: слова условия не из словаря группы, эталон не подставляется."""
    monkeypatch.setenv("FEWSHOT_GROUP_VOCAB", "0.15")
    r = lookup.LookupRetriever()
    other = [{"language": "ru", "task": "Переведите десятичное число 198 в двоичную систему счисления.",
              "correct_answer": "11000110", "student_answer": "7777"},
             {"language": "ru", "task": "Найдите сумму первых 5 членов арифметической прогрессии 3, 7, 11, ...",
              "correct_answer": "55", "student_answer": "35"}]
    for row in other:
        assert not any(ex.get("_group") for ex in r.top(row, 1))


def test_group_kept_for_check_rows(monkeypatch):
    import csv
    from pathlib import Path
    monkeypatch.setenv("FEWSHOT_GROUP_VOCAB", "0.15")
    r = lookup.LookupRetriever()
    rows = list(csv.DictReader(open(Path(lookup.__file__).resolve().parents[1] / "data" / "check.csv", encoding="utf-8-sig")))
    kept = sum(1 for row in rows if any(ex.get("_group") for ex in r.top(row, 1)))
    assert kept == len(rows)


def test_number_kept_in_place_is_not_replaced():
    # тройка стоит на месте в e^(−3x): замена ∫₀^3 → ∫₀^2 не должна задеть показатель
    assert lookup.task_substitutions("Есептеңіз: ∫₀^3 x·e^(−3x) dx.", "Есептеңіз: ∫₀^2 x·e^(−3x) dx.") == {}


def test_whole_notation_replaced():
    subs = lookup.task_substitutions("Переведите шестнадцатеричное число 3A0B₁₆ в десятичную систему.",
                                     "Переведите шестнадцатеричное число FFDB₁₆ в десятичную систему.")
    assert subs == {"3A0B₁₆": "FFDB₁₆"}


def test_swaps_in_one_pass():
    ex = {"task": "Для реакции взяли 10 г H₂ и 96 г O₂.", "ref_diagnosis": "H₂ в недостатке, O₂ в избытке",
          "ref_hints": "Сравни H₂ и O₂ | Расчёт по H₂", "ref_check": "Сколько O₂ останется?", "topic": "zz", "language": "ru"}
    out = lookup.adapt_reference(ex, {"task": "Для реакции взяли 54 г O₂ и 32 г H₂."})
    assert out["ref_diagnosis"] == "O₂ в недостатке, H₂ в избытке"
