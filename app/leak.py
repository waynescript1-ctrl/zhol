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

Только в итоговом контексте ловятся и формы, которые в шагах решения обычно значат другое:
  * ответ словами (ru/kk, до миллиона, «минус …», «семь двенадцатых», «он екіден жеті») — одно слово
    до десяти («два», «он»); многословные и большие числа словами — везде, как цифры;
  * процент как доля и обратно (0,7 ↔ 70 %), если в ответе или условии есть «%»/«процент»/«пайыз»;
  * дробь в записи «16:3» и дробь, округлённая до целого («примерно 3413» при 10240/3);
  * голые концы интервала в одном предложении («корни −4 и 28», «получится −4 и 28»).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from functools import lru_cache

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


# приблизительное значение — тоже итог («примерно 3413», «≈ 3413»)
_APPROX_BEFORE = re.compile(r"(?:\b(?:примерно|приблизительно|около|шамамен|шамасы|жуық\w*)\s*|≈\s*)$", re.I)
_PERCENT_AFTER = re.compile(r"^\s*(?:%|процент\w*|пайыз\w*)", re.I)
_PERCENT_TASK = re.compile(r"%|процент|пайыз", re.I)
_COLON_RE = re.compile(r"(?<![\d:.,])(\d+)\s*:\s*(\d+)(?![\d:]|[.,]\d)")
# слова, после которых пара чисел в предложении — это концы интервала
_ENDS_WORDS = re.compile(r"\b(?:корн\w*|нул\w*|границ\w*|конц\w*|промежут\w*|интервал\w*|түбір\w*|шекар\w*|"
                         r"аралы\w*)", re.I)
# «−4 и 28», «x₁ = −4, x₂ = 28», «x = −4 и x = 28»
_ENDS_JOIN = re.compile(r"^\s*(?:и|және|мен|бен|пен|,|;)\s*(?:[a-zа-я][₀-₉]?\s*=\s*)?$", re.I)
_SENT_RE = re.compile(r"[^.!?\n]+[.!?]?")

# ---------------------------------------------------------------- числительные словами (ru, kk)

_RU_UNITS = {
    0: "ноль нуль нуля", 1: "один одна одно одного одной одну", 2: "два две двух", 3: "три трёх трех",
    4: "четыре четырёх четырех", 5: "пять пяти", 6: "шесть шести", 7: "семь семи", 8: "восемь восьми",
    9: "девять девяти", 10: "десять десяти", 11: "одиннадцать", 12: "двенадцать", 13: "тринадцать",
    14: "четырнадцать", 15: "пятнадцать", 16: "шестнадцать", 17: "семнадцать", 18: "восемнадцать",
    19: "девятнадцать", 20: "двадцать", 30: "тридцать", 40: "сорок сорока", 50: "пятьдесят пятидесяти",
    60: "шестьдесят шестидесяти", 70: "семьдесят семидесяти", 80: "восемьдесят восьмидесяти",
    90: "девяносто девяноста", 100: "сто ста", 200: "двести двухсот", 300: "триста трёхсот трехсот",
    400: "четыреста четырёхсот четырехсот", 500: "пятьсот пятисот", 600: "шестьсот шестисот",
    700: "семьсот семисот", 800: "восемьсот восьмисот", 900: "девятьсот девятисот",
    1000: "тысяча тысячи тысяч тысячу", 10 ** 6: "миллион миллиона миллионов",
}
_KK_UNITS = {
    0: "нөл", 1: "бір", 2: "екі", 3: "үш", 4: "төрт", 5: "бес", 6: "алты", 7: "жеті", 8: "сегіз",
    9: "тоғыз", 10: "он", 20: "жиырма", 30: "отыз", 40: "қырық", 50: "елу", 60: "алпыс", 70: "жетпіс",
    80: "сексен", 90: "тоқсан", 100: "жүз", 1000: "мың", 10 ** 6: "миллион",
}
_WORD_NUM: dict[str, int] = {}
for _table in (_RU_UNITS, _KK_UNITS):
    for _v, _forms in _table.items():
        for _w in _forms.split():
            _WORD_NUM[_w] = _v
# собирательные: «шестеро», «двое»
for _v, _w in ((2, "двое"), (3, "трое"), (4, "четверо"), (5, "пятеро"), (6, "шестеро"), (7, "семеро"),
               (8, "восьмеро"), (9, "девятеро"), (10, "десятеро")):
    _WORD_NUM[_w] = _v
for _v, _w in list(_RU_UNITS.items()):
    _w = _w.split()[0]
    if 11 <= _v <= 30 and _w.endswith("ь"):
        _WORD_NUM[_w[:-1] + "и"] = _v                         # двенадцати, двадцати
# знаменатели дробей: «семь двенадцатых», «одна третья»
_RU_DEN_STEMS = {2: "втор", 4: "четвёрт четверт", 5: "пят", 6: "шест", 7: "седьм", 8: "восьм", 9: "девят",
                 10: "десят", 100: "сот", 1000: "тысячн"}
for _v in range(11, 21):
    _RU_DEN_STEMS[_v] = _RU_UNITS[_v][:-1]
_RU_DEN_STEMS[30] = "тридцат"
_WORD_DEN: dict[str, int] = {"третьих": 3, "третья": 3, "третью": 3, "третьей": 3}
for _v, _stems in _RU_DEN_STEMS.items():
    for _s in _stems.split():
        for _end in ("ых", "ая", "ую", "ой"):
            _WORD_DEN[_s + _end] = _v
_KK_DEN_SUFFIX = re.compile(r"^(.+?)(?:ден|нен|тен|дан|нан|тан)$")
# kk-числительное с окончанием («тоқсанға», «он үшке»), собирательное («бесеу») и слитное («онүш»)
_KK_STEMS = {w: v for v, w in _KK_UNITS.items() if v != 10 ** 6}
_KK_TENS = {w: v for w, v in _KK_STEMS.items() if v in (10, 20, 30, 40, 50, 60, 70, 80, 90)}
_KK_ENDINGS = sorted("ға ге қа ке ның нің дың дің тың тің нан нен дан ден тан тен да де та те "
                     "ны ні ды ді ты ті сы сі ы і".split(), key=len, reverse=True)
_KK_COLLECTIVE = {"екеу": 2, "үшеу": 3, "төртеу": 4, "бесеу": 5, "алтау": 6, "жетеу": 7, "сегізеу": 8,
                  "тоғызау": 9, "онау": 10}
# обычные слова, которые выглядят как число с окончанием: оны (его), онда (там), бірі, бірге, бірден
_KK_NOT_NUM = {"оны", "онда", "бірі", "біреу", "бірге", "бірден", "бірде"}


def _kk_base(w: str) -> int | None:
    if w in _KK_STEMS:
        return _KK_STEMS[w]
    if w in _KK_COLLECTIVE:
        return _KK_COLLECTIVE[w]
    for end in _KK_ENDINGS:
        if w.endswith(end) and w[:-len(end)] in _KK_STEMS:
            return _KK_STEMS[w[:-len(end)]]
    return None


@lru_cache(maxsize=8192)
def _kk_inflected(w: str) -> int | None:
    """Значение kk-числительного с окончанием или слитного «онүш»; None — не число."""
    if w in _KK_NOT_NUM:
        return None
    v = _kk_base(w)
    if v is not None:
        return v
    for tens, tv in _KK_TENS.items():
        if w.startswith(tens) and len(w) > len(tens):
            u = _kk_base(w[len(tens):])
            if u is not None and 1 <= u <= 9:
                return tv + u
    return None


_WORD_RE = re.compile(r"[^\W\d_]+")
_MULT = {1000, 10 ** 6}


def _place(v: int) -> int:
    return 100 if v >= 100 else 10 if v >= 10 else 1


def _compose(vals: list[int]) -> list[tuple[int, int, int]]:
    """Значения подряд идущих числительных → [(первый индекс, последний индекс + 1, число)]."""
    out, i0, total, cur, last = [], 0, 0, 0, None
    for i, v in enumerate(vals):
        if v in _MULT:                                     # две тысячи, екі мың
            total += max(cur, 1) * v
            cur, last = 0, None
            continue
        if v == 100 and last is not None and 1 <= last <= 9:   # kk: екі жүз
            cur, last = cur - last + last * 100, 100
            continue
        # «двадцать пять», «он бес» — разряды по убыванию; иначе это уже другое число («два три»)
        if last is not None and (last < 10 or 11 <= last <= 19 or _place(v) >= _place(last)):
            out.append((i0, i, total + cur))
            i0, total, cur = i, 0, 0
        cur += v
        last = v
    if vals:
        out.append((i0, len(vals), total + cur))
    return out


def _word_spans(text: str) -> list[tuple[int, int, Fraction, int]]:
    """Числа словами в подготовленном тексте: (начало, конец, значение, число слов)."""
    toks = [(m.start(), m.end(), m.group(0).lower()) for m in _WORD_RE.finditer(text)]
    out = []
    i = 0
    while i < len(toks):
        # набираем серию слов-числительных, разделённых только пробелами
        j, run, word_val = i, [], {}
        while j < len(toks) and toks[j][2] in _WORD_NUM and \
                (j == i or not text[toks[j - 1][1]:toks[j][0]].strip()):
            run.append(j)
            word_val[j] = _WORD_NUM[toks[j][2]]
            j += 1
        # kk-знаменатель: «он екіден жеті», «үштен бір»
        kk_den = None
        if j < len(toks) and (not run or not text[toks[j - 1][1]:toks[j][0]].strip()):
            m = _KK_DEN_SUFFIX.match(toks[j][2])
            if m and m.group(1) in _WORD_NUM:
                kk_den = j
        neg = i > 0 and toks[i - 1][2] == "минус" and not text[toks[i - 1][1]:toks[i][0]].strip()
        start_tok = i - 1 if neg else i
        if kk_den is not None:
            den_vals = [word_val[k] for k in run] + [_WORD_NUM[_KK_DEN_SUFFIX.match(toks[kk_den][2]).group(1)]]
            parts = _compose(den_vals)
            k = kk_den + 1
            num_run = []
            while k < len(toks) and toks[k][2] in _WORD_NUM and not text[toks[k - 1][1]:toks[k][0]].strip():
                num_run.append(k)
                k += 1
            if len(parts) == 1 and num_run:
                nparts = _compose([_WORD_NUM[toks[t][2]] for t in num_run])
                if parts[0][2] and len(nparts) >= 1:
                    end_tok = num_run[nparts[0][1] - 1]
                    val = Fraction(nparts[0][2], parts[0][2]) * (-1 if neg else 1)
                    out.append((toks[start_tok][0], toks[end_tok][1], val, len(den_vals) + nparts[0][1]))
                    i = end_tok + 1
                    continue
        # окончание стоит на последнем слове числа: «он үшке», «тоқсаннан», «онүш»
        if j < len(toks) and (not run or not text[toks[j - 1][1]:toks[j][0]].strip()):
            v = _kk_inflected(toks[j][2])
            if v is not None:
                run.append(j)
                word_val[j] = v
                j += 1
        if not run:
            i += 1
            continue
        vals = [word_val[k] for k in run]
        parts = _compose(vals)
        for n, (a, b, v) in enumerate(parts):
            s_tok, e_tok = run[a], run[b - 1]
            sign = -1 if (neg and n == 0) else 1
            first = start_tok if (neg and n == 0) else s_tok
            # «семь двенадцатых», «одна третья»
            nxt = e_tok + 1
            if n == len(parts) - 1 and nxt < len(toks) and toks[nxt][2] in _WORD_DEN \
                    and not text[toks[e_tok][1]:toks[nxt][0]].strip():
                out.append((toks[first][0], toks[nxt][1], sign * Fraction(v, _WORD_DEN[toks[nxt][2]]), b - a + 1))
                j = nxt + 1
                continue
            out.append((toks[first][0], toks[e_tok][1], Fraction(sign * v), b - a))
        i = j
    return out


_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅕": "1/5", "⅖": "2/5", "⅗": "3/5",
           "⅘": "4/5", "⅙": "1/6", "⅚": "5/6", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
_VULGAR_RE = re.compile(rf"(\d?)([{''.join(_VULGAR)}])")
# e-нотация 9e1, 1.5e-3: только отдельное число, не часть слова или обозначения
_SCI_E_RE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)[eE]([+-]?\d{1,2})(?![\w.,]?\d|[^\W\d_])")


def _sci_e(m: re.Match) -> str:
    try:
        out = format(Decimal(f"{m.group(1).replace(',', '.')}e{m.group(2)}"), "f")
    except InvalidOperation:
        return m.group(0)
    return out.rstrip("0").rstrip(".") if "." in out else out


# периодическая дробь 5.(3), 0,1(6)
_PERIODIC_RE = re.compile(r"(?<![\d.,])(\d+)[.,](\d*)\((\d{1,6})\)")


def _periodic(m: re.Match) -> str:
    whole, pre, rep_ = m.group(1), m.group(2), m.group(3)
    den = 10 ** len(pre) * (10 ** len(rep_) - 1)
    val = int(whole) + Fraction(int(pre + rep_) - int(pre or "0"), den)
    return f"{val.numerator}/{val.denominator}" if val.denominator != 1 else str(val.numerator)


def _prep(text: str) -> str:
    """Приводит запись чисел к одному виду, не трогая регистр и запятые (для маскировки)."""
    text = _ZERO_WIDTH.sub("", str(text))
    for d in _DASHES:
        text = text.replace(d, "-")
    text = re.sub(r"[\u00a0\u2009\u202f]", " ", text)
    text = re.sub(r"\\[dt]frac(?![a-zA-Z])", r"\\frac", text)
    text = re.sub(r"\{\s*([^{}]+?)\s*\\over\s*([^{}]+?)\s*\}", r"\1/\2", text)     # {16 \over 3}
    text = _PERIODIC_RE.sub(_periodic, text)                                       # 5.(3) -> 16/3
    text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", text)
    text = text.replace("÷", "/")
    text = _VULGAR_RE.sub(lambda m: m.group(1) + (" " if m.group(1) else "") + _VULGAR[m.group(2)], text)
    text = _SCI_E_RE.sub(_sci_e, text)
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


_KK_RU = "а-яёәғқңөұүһі"
# число и единица после него: 60 км/сағ, 12 Ом, 5 моль, 30°, 70 %; однобуквенные — только м, с, н, г, т, л, ч
# (2x, 2х, 2πr — выражения, а не числа с единицей)
_UNIT_TAIL = re.compile(rf"^(-?\d[\d./ ]*?)\s*(?:%|°[^\W\d_]*|(?:[{_KK_RU}]{{2,}}|[мснгтлч])(?:/[{_KK_RU}]+)?)$")


def _as_number(text: str) -> Fraction | None:
    t = normalize(text)
    m = _UNIT_TAIL.match(t)
    if m:
        t = m.group(1)
    t = t.replace(" ", "")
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


@lru_cache(maxsize=1024)
def _numbers_in(text: str) -> tuple[Fraction, ...]:
    return tuple(v for _, _, v, _ in _number_spans(normalize(text)))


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
    return re.sub(r"(?<=[01])[ _.-](?=[01])", "", text)


def _interval_re(correct_answer: str) -> re.Pattern:
    m = _INTERVAL_RE.match(_prep(correct_answer))
    a, b = (re.escape(g).replace(",", "[.,]").replace(r"\.", "[.,]") for g in m.groups())
    end = r"(?![\d.,]\d)"
    return re.compile(
        rf"[(\[\]]\s*{a}\s*[;.,]\s*{b}\s*[)\]\[]"                 # (−4; 28), (−4;28), (−4, 28), ]−4; 28[
        rf"|\b[a-zа-я]\s*>=?\s*{a}\s*(?:и|және|,|;|∧)\s*[a-zа-я]\s*<=?\s*{b}{end}"   # x > −4 и x < 28
        rf"|(?<![\d.,]){a}\s*<=?\s*[a-zа-я]\s*<=?\s*{b}{end}"         # −4 < x < 28
        rf"|\bот\s*{a}\s*до\s*{b}{end}", re.I)                        # от −4 до 28


def _is_final(text: str, start: int, end: int, question: bool, approx: bool = False) -> bool:
    """Упоминание text[start:end] стоит в итоговом контексте (см. описание модуля)."""
    before, after = text[:start], text[end:]
    pct = _PERCENT_AFTER.match(after)
    if pct:                                     # «70 % шығады», «равно 70 %.»: знак процента — часть числа
        after = after[pct.end():]
    ctx = _CTX_BEFORE.search(before)
    if ctx and (not ctx.group(0).lstrip().startswith("=") or _EQ_END.match(after)):
        return True
    if approx and _APPROX_BEFORE.search(before):
        return True
    return bool(_KK_AFTER.match(after) or (question and _Q_AFTER.match(after)))


def _final_spans(text: str, correct: Fraction, question: bool) -> list[tuple[int, int]]:
    """Итоговые упоминания числа из условия (см. описание модуля)."""
    return [(s, e) for s, e, val, _ in _number_spans(text) if val == correct and _is_final(text, s, e, question)]


def _endpoint_spans(text: str, a: Fraction, b: Fraction, question: bool) -> list[tuple[int, int]]:
    """Голые концы интервала «−4 и 28» — только в одном предложении итогового контекста."""
    spans = []
    for sent in _SENT_RE.finditer(text):
        s_text = sent.group(0)
        nums = [(s, e, v) for s, e, v, _ in _number_spans(s_text)]
        for (s1, e1, v1), (s2, e2, v2) in zip(nums, nums[1:]):
            if (v1, v2) != (a, b) or not _ENDS_JOIN.match(s_text[e1:s2]):
                continue
            off = sent.start()
            if _ENDS_WORDS.search(s_text[:s1]) or _is_final(text, off + s1, off + e2, question):
                spans.append((off + s1, off + e2))
    return spans


def _extra_final_spans(text: str, correct: Fraction, answer: str, task: str,
                       question: bool) -> list[tuple[int, int]]:
    """Косвенные формы, которые утечкой считаются только в итоговом контексте."""
    spans = []
    if correct.denominator != 1 and "/" in answer:
        # «16:3» при ответе 16/3
        for m in _COLON_RE.finditer(text):
            if int(m.group(2)) and Fraction(int(m.group(1)), int(m.group(2))) == correct \
                    and _is_final(text, m.start(), m.end(), question):
                spans.append(m.span())
        # дробь, округлённая до целого: «примерно 3413» при 10240/3. Строже, чем для самого ответа:
        # нужно слово перед числом («получится», «примерно», «≈»), а «2x», «t = 0?» — не итог
        rounded = Fraction(round(correct))
        for s, e, v, d in _number_spans(text):
            if v == rounded and rounded != 0 and d <= 0 and not re.match(r"\s*[^\W\d_(]", text[e:]) \
                    and (_APPROX_BEFORE.search(text[:s]) or re.search(r"[^\W\d_]\s*[:—-]?\s*$", text[:s])
                         and _CTX_BEFORE.search(text[:s])):
                spans.append((s, e))
    # процент как доля и доля как процент: 70 % ↔ 0,7
    if "%" in answer or _PERCENT_TASK.search(task or ""):
        for s, e, v, _ in _number_spans(text):
            if v == correct / 100 and _is_final(text, s, e, question):
                spans.append((s, e))
    if correct != 0 and abs(correct) <= 1:
        for s, e, v, _ in _number_spans(text):
            pct = _PERCENT_AFTER.match(text[e:])
            if pct and v == correct * 100 and _is_final(text, s, e, question):
                spans.append((s, e + pct.end()))
    return spans


_ASKED_RE = re.compile(r"(?<!\w)(?:сколько|қанша|неше)\s+([^\W\d_]{3,})", re.I)
_ASKED_SKIP = {"будет", "всего", "есть", "бар", "болады", "получится"}
_NEXT_WORD = re.compile(r"^\s+([^\W\d_]{3,})")


def _same_stem(a: str, b: str) -> bool:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n >= 3 and n >= min(len(a), len(b)) - 2


@lru_cache(maxsize=1024)
def _asked_nouns(task: str) -> tuple[str, ...]:
    """Что спрашивает условие: «Сколько узлов» -> узлов, «неше түйінді» -> түйінді."""
    return tuple(w.lower() for w in _ASKED_RE.findall(task or "") if w.lower() not in _ASKED_SKIP)


def _word_leak_spans(text: str, correct: Fraction, in_task: bool, question: bool,
                     task: str = "") -> list[tuple[int, int]]:
    """Ответ словами. Одно слово до десяти («два», «он») и число из условия — только в итоговом контексте
    или перед тем, что спрашивает условие («шесть узлов» при «Сколько узлов…?»)."""
    spans = []
    asked = _asked_nouns(task)
    for s, e, v, n_words in _word_spans(text):
        if v != correct:
            continue
        weak = in_task or (n_words == 1 and abs(v) <= 10 and v.denominator == 1)
        nxt = _NEXT_WORD.match(text[e:]) if asked else None
        counted = bool(nxt) and any(_same_stem(nxt.group(1).lower(), a) for a in asked)
        if not weak or counted or _is_final(text, s, e, question):
            spans.append((s, e))
    return spans


# ---------------------------------------------------------------- арифметическое выражение в итоге

_EXPR_RE = re.compile(r"(?<![\w.,^/)])-?\(?\s*\d[\d\s.,+\-·×*/^()]*[\d)](?![^\W\d_])")
_EXPR_TOK = re.compile(r"\d+(?:[.,]\d+)?|[-+·×*/^()]")
_EXPR_OPS = re.compile(r"(?<=[\d)])\s*[-+·×*^]")


def _eval_expr(src: str) -> Fraction | None:
    """Безопасно вычисляет выражение из чисел, + − · × * / ^ и скобок; None — не выражение."""
    compact = re.sub(r"\s+", "", src)
    toks = _EXPR_TOK.findall(compact)
    if "".join(toks) != compact or len(toks) > 40:
        return None
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def atom():
        t = take() if peek() is not None else None
        if t == "(":
            v = expr()
            if take() != ")":
                raise ValueError
            return v
        if t is None or not t[0].isdigit():
            raise ValueError
        return Fraction(t.replace(",", "."))

    def unary():
        if peek() == "-":
            take()
            return -unary()
        base = atom()
        if peek() == "^":
            take()
            exp = unary()
            if exp.denominator != 1 or abs(exp) > 20 or (base == 0 and exp < 0):
                raise ValueError
            base = base ** int(exp)
        return base

    def term():
        v = unary()
        while peek() in ("*", "·", "×", "/"):
            op = take()
            r = unary()
            v = v / r if op == "/" else v * r
            if abs(v.numerator) > 10 ** 30:
                raise ValueError
        return v

    def expr():
        v = term()
        while peek() in ("+", "-"):
            v = v + term() if take() == "+" else v - term()
        return v

    try:
        v = expr()
    except (ValueError, ZeroDivisionError, IndexError):
        return None
    return v if pos == len(toks) else None


def _expr_spans(text: str, correct: Fraction, question: bool) -> list[tuple[int, int]]:
    """«Получится 10·9», «2000·(1/2)^4 болады»: выражение из цифр, равное ответу, в итоговом контексте."""
    spans = []
    for m in _EXPR_RE.finditer(text):
        src = m.group(0)
        if not _EXPR_OPS.search(src) or src.count("(") != src.count(")"):
            continue
        if _eval_expr(src) == correct and _is_final(text, m.start(), m.end(), question):
            spans.append(m.span())
    return spans


def _leak_spans(output_text: str, correct_answer: str, task: str, question: bool) -> tuple[str, list]:
    """Подготовленный текст и отрезки в нём, где назван верный ответ."""
    text = _prep(output_text)
    interval = _interval(correct_answer)
    if interval is not None:
        return text, [m.span() for m in _interval_re(correct_answer).finditer(text)] + \
            _endpoint_spans(text, *interval, question)
    correct_num = _as_number(correct_answer)
    if correct_num is None:
        ans = str(correct_answer).strip()
        if len(normalize(ans)) < 2:
            return text, []
        return text, [m.span() for m in re.finditer(rf"(?<!\w){re.escape(_prep(ans))}(?!\w)", text, re.I)]
    if _is_binary(correct_answer):
        text = _binary_compact(text)
    in_task = correct_num in set(_numbers_in(task))
    words = _word_leak_spans(text, correct_num, in_task, question, task)
    extra = _extra_final_spans(text, correct_num, str(correct_answer), task, question) \
        + _expr_spans(text, correct_num, question)
    if in_task:
        return text, _final_spans(text, correct_num, question) + words + extra
    is_fraction = "/" in str(correct_answer)
    return text, [(s, e) for s, e, v, d in _number_spans(text) if _close(v, d, correct_num, is_fraction)] \
        + words + extra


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
