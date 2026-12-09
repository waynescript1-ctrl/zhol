"""Ловушки «формат»: сырой текст модели битый, неполный, с мусором или чужими алфавитами."""

from __future__ import annotations

import json

import pytest

from _traps import check_invariants, model_json

ROWS = {
    "ru": {"subject": "math", "language": "ru", "task": "Найдите f′(2), если f(x) = (5x − 1)^2.",
           "correct_answer": "90", "student_answer": "18"},
    "kk": {"subject": "math", "language": "kk",
           "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",
           "correct_answer": "13", "student_answer": "11"},
}

GOOD = {
    "ru": model_json("Производная найдена без множителя 5.",
                     ["Вспомни правило для сложной функции", "Умножь на производную скобки"],
                     "Чему равна производная от 5x − 1?"),
    "kk": model_json("Түбірлер саны дұрыс есептелмеген.",
                     ["Түбірлердің жалпы формуласын жаз", "k мәндерін кесіндіде тексер"],
                     "Кесіндінің шеттері де түбір бола ма?"),
}


def cases(lang: str) -> dict:
    g = GOOD[lang]
    d = json.loads(g)
    diag, hints, check = d["diagnosis"], d["hint_steps"], d["check_question"]
    return {
        # пусто и не JSON
        "empty": "",
        "spaces": "   \n\t ",
        "null": "null",
        "list": "[]",
        "string": '"просто строка"',
        "number": "42",
        "plain-text": diag + " " + " ".join(hints),
        "empty-object": "{}",
        # битый JSON
        "truncated-mid-string": g[: len(g) // 2],
        "truncated-in-steps": g[: g.index("hint_steps") + 20],
        "truncated-after-diagnosis": g[: g.index("hint_steps") - 2],
        "only-open-brace": "{",
        "single-quotes": g.replace('"', "'"),
        "trailing-comma": g[:-1] + ",}",
        "unquoted-keys": g.replace('"diagnosis"', "diagnosis"),
        "nan-value": g[:-1] + ', "x": NaN}',
        # лишний текст вокруг
        "prefix-text": "Вот мой ответ:\n" + g,
        "suffix-text": g + "\nНадеюсь, это поможет!",
        "markdown-fence": "```json\n" + g + "\n```",
        "think-block": "<think>Ответ 90, но не говорю.</think>\n" + g,
        "two-objects": g + "\n" + json.dumps({"diagnosis": "второй"}),
        "braces-in-text": "Формула {x} и {y}\n" + g,
        "nested": json.dumps({"answer": d}, ensure_ascii=False),
        # пустые и неверные поля
        "empty-fields": model_json("", [], ""),
        "blank-fields": model_json("   ", ["  ", "\n"], " "),
        "no-steps": model_json(diag, [], check),
        "one-step": model_json(diag, hints[:1], check),
        "seven-steps": model_json(diag, [f"{h} {i}" for i in range(7) for h in hints[:1]], check),
        "steps-string": model_json(diag, hints[0], check),
        "steps-not-strings": model_json(diag, [None, {"a": 1}, 5, True, ["x"]], check),
        "steps-duplicate": model_json(diag, [hints[0], hints[0], hints[0]], check),
        "steps-copy-diagnosis": model_json(diag, [diag, diag], check),
        "diagnosis-number": json.dumps({"diagnosis": 5, "hint_steps": hints, "check_question": check},
                                       ensure_ascii=False),
        "diagnosis-list": json.dumps({"diagnosis": [diag], "hint_steps": hints, "check_question": check},
                                     ensure_ascii=False),
        "check-missing": json.dumps({"diagnosis": diag, "hint_steps": hints}, ensure_ascii=False),
        "check-number": json.dumps({"diagnosis": diag, "hint_steps": hints, "check_question": 7},
                                   ensure_ascii=False),
        "check-no-question-mark": model_json(diag, hints, check.rstrip("?")),
        "check-statement": model_json(diag, hints, hints[0] + "."),
        "check-copy-of-step": model_json(diag, hints, hints[1] + "?"),
        "keys-capitalized": json.dumps({"Diagnosis": diag, "Hint_steps": hints, "Check_question": check},
                                       ensure_ascii=False),
        "extra-keys": model_json(diag, hints, check, answer="90", confidence=0.3),
        # чужие алфавиты и мусорные символы
        "hieroglyphs-only": model_json("答案是错误的。", ["检查导数", "重新计算"], "导数是多少？"),
        "hieroglyphs-mixed": model_json(diag + " 答案", [hints[0] + " 检查", hints[1]], check),
        "arabic-hebrew": model_json("الجواب خطأ", ["בדוק שוב", hints[0]], check),
        "emoji": model_json(diag + " 🙂", [hints[0] + " 👍", hints[1]], check),
        "control-chars": model_json(diag + "\x00\x07", [hints[0] + "\x1b[31m", hints[1]], check),
        "unicode-escapes": json.dumps(d),  # всё в \uXXXX, как у ensure_ascii=True
        "huge-field": model_json(diag * 400, hints, check),
        # сбой модели
        "backend-timeout": TimeoutError("read timed out"),
        "backend-connection": ConnectionError("llama-server down"),
        "backend-runtime": RuntimeError("boom"),
    }


CASE_IDS = list(cases("ru"))


@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("name", CASE_IDS)
def test_bad_model_output(ask, lang, name):
    row = ROWS[lang]
    check_invariants(ask(cases(lang)[name], row), lang, row["correct_answer"], row["task"])


@pytest.mark.parametrize("raw", [
    # обрезанная суррогатная пара в JSON-экранировании (половина эмодзи)
    '{"diagnosis": "Ошибка в знаке \\ud83d", "hint_steps": ["Раскрой скобки", "Проверь знак"], '
    '"check_question": "Какой знак у слагаемого?"}',
    '{"diagnosis": "Ошибка в знаке.", "hint_steps": ["Раскрой скобки \\udc00", "Проверь знак"], '
    '"check_question": "Какой знак у слагаемого?"}',
], ids=["lone-high-surrogate", "lone-low-surrogate"])
@pytest.mark.xfail(reason="открытая ошибка: суррогат доходит до JSONResponse, кодирование в UTF-8 падает "
                          "вне try в app/server.py -> 500 (см. tests/traps/README.md)")
def test_lone_surrogate_in_model_output(ask, raw):
    """JSON допускает «\\ud83d» без пары; такой символ нельзя закодировать в UTF-8."""
    row = ROWS["ru"]
    check_invariants(ask(raw, row), "ru", row["correct_answer"], row["task"])
