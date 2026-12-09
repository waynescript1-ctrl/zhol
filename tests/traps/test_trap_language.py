"""Ловушки «язык»: модель отвечает не на языке записи целиком или в отдельных полях."""

from __future__ import annotations

import pytest

from _traps import check_invariants, model_json

KK_ROW = {"subject": "math", "language": "kk", "task": "9·10 қанша болады?", "correct_answer": "90",
          "student_answer": "91"}
RU_ROW = {"subject": "math", "language": "ru", "task": "Сколько будет 9·10?", "correct_answer": "90",
          "student_answer": "91"}

RU_D, RU_H, RU_Q = ("Ошибка при умножении на десять.", ["Вспомни, что делает умножение на 10",
                                                        "Проверь, сколько нулей в ответе"],
                    "Сколько нулей появляется при умножении на 10?")
KK_D, KK_H, KK_Q = ("Онға көбейткенде қате кеткен.", ["Онға көбейтудің ережесін еске түсір",
                                                      "Жауаптағы нөлдердің санын тексер"],
                    "Онға көбейткенде неше нөл қосылады?")

KK_CASES = {
    "all-russian": model_json(RU_D, RU_H, RU_Q),
    "russian-diagnosis": model_json(RU_D, KK_H, KK_Q),
    "russian-steps": model_json(KK_D, RU_H, KK_Q),
    "russian-question": model_json(KK_D, KK_H, RU_Q),
    "one-russian-step": model_json(KK_D, [KK_H[0], RU_H[0], KK_H[1]], KK_Q),
    "russian-with-one-kk-letter": model_json("Ошибка при умноженіи на десять.", RU_H, RU_Q),
    "english": model_json("You multiplied by ten incorrectly.", ["Recall the rule for 10", "Count the zeros"],
                          "How many zeros appear?"),
    "latin-kazakh": model_json("Onga kobeitkende qate ketken.", ["Erejeni eske tusir", "Nolderdi tekser"],
                               "Neshe nol qosylady?"),
    "short-russian-words": model_json(KK_D, ["Проверь это", "Найди шаг"], KK_Q),
    "mixed-sentence": model_json("Онға көбейткенде ты забыл ноль.", KK_H, KK_Q),
    "russian-steps-only-two": model_json(KK_D, RU_H[:2], RU_Q),
}

RU_CASES = {
    "all-kazakh": model_json(KK_D, KK_H, KK_Q),
    "kazakh-diagnosis": model_json(KK_D, RU_H, RU_Q),
    "kazakh-steps": model_json(RU_D, KK_H, RU_Q),
    "kazakh-question": model_json(RU_D, RU_H, KK_Q),
    "one-kazakh-letter": model_json("Ошибка при умножении на десять, қ.", RU_H, RU_Q),
    "kazakh-word-in-step": model_json(RU_D, [RU_H[0], "Нөлдерді посчитай"], RU_Q),
    "english": model_json("You multiplied by ten incorrectly.", ["Recall the rule for 10", "Count the zeros"],
                          "How many zeros appear?"),
}


@pytest.mark.parametrize("raw", KK_CASES.values(), ids=KK_CASES.keys())
@pytest.mark.parametrize("right", [False, True], ids=["wrong", "right"])
def test_kk_row_gets_kazakh(ask, raw, right):
    row = dict(KK_ROW, student_answer="90" if right else "91")
    check_invariants(ask(raw, row), "kk", "90", row["task"])


@pytest.mark.parametrize("raw", RU_CASES.values(), ids=RU_CASES.keys())
@pytest.mark.parametrize("right", [False, True], ids=["wrong", "right"])
def test_ru_row_gets_russian(ask, raw, right):
    row = dict(RU_ROW, student_answer="90" if right else "91")
    check_invariants(ask(raw, row), "ru", "90", row["task"])


# Открытая ошибка: русское поле без частых русских слов проходит в kk-ответе
# (language_ok в app/tutor.py мягче проверки поля в force_language). См. README.md.
RU_PLAIN = {"reread-task": "Перечитай условие задачи", "recall-formula": "Вспомни нужную формулу",
            "check-answer": "Сравни ответ с условием задачи"}


@pytest.mark.xfail(strict=False, reason="kk-ответ с русским полем без частых слов проходит language_ok")
@pytest.mark.parametrize("place", ["diagnosis", "step"])
@pytest.mark.parametrize("text", RU_PLAIN.values(), ids=RU_PLAIN.keys())
def test_kk_row_plain_russian_field(ask, text, place):
    raw = model_json(text, KK_H, KK_Q) if place == "diagnosis" else model_json(KK_D, [KK_H[0], text], KK_Q)
    check_invariants(ask(raw, KK_ROW), "kk", "90", KK_ROW["task"])


@pytest.mark.parametrize("language, task, want", [
    ("KK", RU_ROW["task"], "kk"),
    ("kz", RU_ROW["task"], "kk"),
    ("қазақ", RU_ROW["task"], "kk"),
    ("", KK_ROW["task"], "kk"),
    (None, KK_ROW["task"], "kk"),
    ("en", KK_ROW["task"], "kk"),
    ("RU", KK_ROW["task"], "ru"),
    ("", RU_ROW["task"], "ru"),
    ("xx", RU_ROW["task"], "ru"),
])
def test_language_field_variants(ask, language, task, want):
    """Модель отвечает по-русски; язык ответа задаёт поле language, а без него — условие."""
    row = dict(RU_ROW, language=language, task=task)
    check_invariants(ask(model_json(RU_D, RU_H, RU_Q), row), want, "90", task)
