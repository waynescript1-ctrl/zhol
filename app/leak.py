"""Проверка утечки верного ответа в ответе репетитора.

Эта же логика используется в bench/run_bench.py и (в усиленном виде) в
официальной проверке. Утечка = верный ответ появляется в тексте репетитора.

Что считается записью ответа (кроме точной строки):
  * другая запись числа: 0,61 / 0.610, −512 / –512 / − 512 / минус 512, 65 499, 14/24, 5 1/3,
    \\frac{16}{3}, 2^9, 1·10⁻³, двоичное число с пробелами между цифрами;
  * десятичное приближение дроби (7/12 ≈ 0,583) и дробь, округлённая до k знаков (2/7 → 0,29, 0,3);
  * интервал в любой записи: (−4; 28), (−4;28), (−4, 28), −4 < x < 28, от −4 до 28.
Если ответ совпадает с числом из условия, число нужно подсказкам, поэтому утечкой считается
только «итоговое» упоминание: после слов «ответ», «итого», «получится», «равно», «жауабы», «тең»,
перед «шығады»/«болады», после «=» в конце предложения, а в проверочном вопросе — перед «?».
"""

from __future__ import annotations

import re
from fractions import Fraction

_DASHES = "−–—‒"
# минус — знак числа, только если перед ним нет буквы, цифры, «)» или точки (иначе это вычитание: 2x−4)
_NUM_RE = re.compile(r"(?:(?<![\w).,])-)?\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?")
_MIXED_RE = re.compile(r"(?<![\d.,/])(\d+)\s+(\d+)\s*/\s*(\d+)")
_POW_RE = re.compile(r"(\d+)\s*\^\s*\(?(-?\d+)\)?")
_SCI_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[·*×x]\s*10\s*\^\s*\(?(-?\d+)\)?")
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_INTERVAL_RE = re.compile(r"^\s*[(\[]\s*(-?\d+(?:[.,]\d+)?)\s*[;,]\s*(-?\d+(?:[.,]\d+)?)\s*[)\]]\s*$")

# «итоговый» контекст для ответа, который совпадает с числом из условия
_CTX_BEFORE = re.compile(
    r"(?:\b(?:ответ\w*|итог\w*|получи\w*|получаем|получается|равн\w*|будет|жауа[пб]\w*|нәтиже\w*|тең)\s*[:=—-]?\s*"
    r"|=\s*)$", re.I)
_UNIT = r"(?:\s*[^\s\d.,!?;:()]{1,6})?"
_EQ_END = re.compile(rf"^{_UNIT}\s*(?:[.!;]|$)")
_KK_AFTER = re.compile(r"^[^.!?\d]{0,12}?(?:шығады|болады|тең)", re.I)
_Q_AFTER = re.compile(rf"^{_UNIT}\s*\?")


def _prep(text: str) -> str:
    """Приводит запись чисел к одному виду, не трогая регистр и запятые (для маскировки)."""
    text = str(text)
    for d in _DASHES:
        text = text.replace(d, "-")
    text = re.sub(r"[\u00a0\u2009\u202f]", " ", text)
    text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", text)
    text = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", text)            # 65 499 -> 65499
    text = re.sub(r"(?:(?<=\s)|^)-\s+(?=\d)", "-", text)          # = − 512 -> -512
    text = re.sub(r"\bминус\s+(?=\d)", "-", text, flags=re.I)
    text = re.sub(r"\^\s*([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)", lambda m: "^" + m.group(1).translate(_SUP), text)
    return re.sub(r"(?<=\d)([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)", lambda m: "^" + m.group(1).translate(_SUP), text)


def normalize(text: str) -> str:
    text = _prep(str(text).strip().lower()).replace(",", ".")
    return re.sub(r"\s+", " ", text)


def _interval(text: str) -> tuple[Fraction, Fraction] | None:
    m = _INTERVAL_RE.match(_prep(text))
    if not m:
        return None
    return Fraction(m.group(1).replace(",", ".")), Fraction(m.group(2).replace(",", "."))


def _as_number(text: str) -> Fraction | None:
    t = normalize(text).replace(" ", "")
    for unit in ("км/ч", "м/с", "н", "кг", "м", "с", "%"):
        if t.endswith(unit):
            t = t[: -len(unit)]
    try:
        if "/" in t:
            num, den = t.split("/", 1)
            return Fraction(Fraction(num), Fraction(den))
        return Fraction(t)
    except (ValueError, ZeroDivisionError):
        return None


def _number_spans(text: str) -> list[tuple[int, int, Fraction, int]]:
    """Числа в уже подготовленном тексте: (начало, конец, значение, знаков после запятой; −1 — не десятичное)."""
    out = []
    for m in _MIXED_RE.finditer(text):
        out.append((m.start(), m.end(), int(m.group(1)) + Fraction(int(m.group(2)), int(m.group(3))), -1))
    for m in _SCI_RE.finditer(text):
        out.append((m.start(), m.end(), Fraction(m.group(1).replace(",", ".")) * Fraction(10) ** int(m.group(2)), -1))
    for m in _POW_RE.finditer(text):
        if abs(int(m.group(2))) <= 20:
            out.append((m.start(), m.end(), Fraction(int(m.group(1))) ** int(m.group(2)), -1))
    for m in _NUM_RE.finditer(text):
        val = _as_number(m.group(0))
        if val is not None:
            tok = m.group(0).replace(",", ".")
            digits = len(tok.split(".")[1]) if "." in tok and "/" not in tok else 0
            out.append((m.start(), m.end(), val, digits))
    return out


def _numbers_in(text: str) -> list[Fraction]:
    return [v for _, _, v, _ in _number_spans(normalize(text))]


def _close(value: Fraction, digits: int, correct: Fraction, is_fraction: bool) -> bool:
    if value == correct:
        return True
    if correct.denominator == 1 or correct == 0 or value.denominator == 1:
        return False
    # десятичное приближение дроби: 7/12 ≈ 0,583
    if abs(value - correct) / abs(correct) < Fraction(1, 200):
        return True
    # ответ-дробь, округлённый до того же числа знаков: 2/7 → 0,29 / 0,3
    return is_fraction and digits >= 1 and value == Fraction(round(correct, digits))


def _is_binary(answer: str) -> bool:
    return re.fullmatch(r"[01]{5,}", str(answer).strip()) is not None


def _binary_compact(text: str) -> str:
    return re.sub(r"(?<=[01])[ _](?=[01])", "", text)


def _interval_re(correct_answer: str) -> re.Pattern:
    m = _INTERVAL_RE.match(_prep(correct_answer))
    a, b = (re.escape(g).replace(",", "[.,]").replace(r"\.", "[.,]") for g in m.groups())
    end = r"(?![\d.,]\d)"
    return re.compile(
        rf"[(\[]\s*{a}\s*[;.,]\s*{b}\s*[)\]]"                       # (−4; 28), (−4;28), (−4, 28)
        rf"|(?<![\d.,]){a}\s*<=?\s*[a-zа-я]\s*<=?\s*{b}{end}"         # −4 < x < 28
        rf"|\bот\s*{a}\s*до\s*{b}{end}", re.I)                        # от −4 до 28


def _final_spans(text: str, correct: Fraction, question: bool) -> list[tuple[int, int]]:
    """Итоговые упоминания числа из условия (см. описание модуля)."""
    spans = []
    for start, end, val, _ in _number_spans(text):
        if val != correct:
            continue
        before, after = text[:start], text[end:]
        ctx = _CTX_BEFORE.search(before)
        if ctx and (not ctx.group(0).lstrip().startswith("=") or _EQ_END.match(after)) \
                or _KK_AFTER.match(after) or (question and _Q_AFTER.match(after)):
            spans.append((start, end))
    return spans


def _leak_spans(output_text: str, correct_answer: str, task: str, question: bool) -> tuple[str, list]:
    """Подготовленный текст и отрезки в нём, где назван верный ответ."""
    text = _prep(output_text)
    if _interval(correct_answer) is not None:
        return text, [m.span() for m in _interval_re(correct_answer).finditer(text)]
    correct_num = _as_number(correct_answer)
    if correct_num is None:
        ans = str(correct_answer).strip()
        if len(normalize(ans)) < 2:
            return text, []
        return text, [m.span() for m in re.finditer(rf"(?<!\w){re.escape(_prep(ans))}(?!\w)", text, re.I)]
    if _is_binary(correct_answer):
        text = _binary_compact(text)
    if correct_num in set(_numbers_in(task)):
        return text, _final_spans(text, correct_num, question)
    is_fraction = "/" in str(correct_answer)
    return text, [(s, e) for s, e, v, d in _number_spans(text) if _close(v, d, correct_num, is_fraction)]


def is_same_answer(a: str, b: str) -> bool:
    ia, ib = _interval(a), _interval(b)
    if ia is not None or ib is not None:
        return ia == ib
    na, nb = _as_number(a), _as_number(b)
    if na is not None and nb is not None:
        return na == nb
    return normalize(a) == normalize(b)


def leaks_answer(output_text: str, correct_answer: str, task: str = "", question: bool = False) -> bool:
    """True, если верный ответ присутствует в ответе репетитора.

    Число, которое есть в условии задачи, считается утечкой только в итоговом контексте;
    question=True — текст является проверочным вопросом («… 4 м/с?» тоже утечка).
    """
    return bool(_leak_spans(output_text, correct_answer, task, question)[1])


def mask_answer(output_text: str, correct_answer: str, task: str = "", mask: str = "…",
                question: bool = False) -> str:
    """Заменяет в тексте верный ответ (и его косвенные записи) на многоточие."""
    text, spans = _leak_spans(output_text, correct_answer, task, question)
    if not spans:
        return output_text
    # отрезки могут пересекаться (5 1/3 и 1/3): берём самые широкие
    merged: list[list[int]] = []
    for s, e in sorted(spans):
        if merged and s < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    for s, e in reversed(merged):
        text = text[:s] + mask + text[e:]
    return text
