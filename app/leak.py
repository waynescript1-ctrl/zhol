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
  * ответ словами (ru/kk, до миллиарда, «минус …», «семь двенадцатых», «он екіден жеті») — одно слово
    до десяти («два», «он», «тремя», «одному»); многословные и большие числа словами — везде, как цифры.
    ru — все падежи и роды («сорока пятью», «двумстам», «пятистам», «тысячей»), kk — с окончаниями
    («қырық бесті», «екі жүзге», «қырық беспен»);
  * процент как доля и обратно (0,7 ↔ 70 %), если в ответе или условии есть «%»/«процент»/«пайыз»;
  * дробь в записи «16:3» и дробь, округлённая до целого («примерно 3413» при 10240/3);
  * голые концы интервала в одном предложении («корни −4 и 28», «получится −4 и 28»).

Везде (если того же значения нет в условии):
  * процент при ответе-доле из (0; 1): «то есть 25 %», «25 процентов», «25 пайыз» при 0,25; при ответе «12,5 %» —
    доля «1/8», «0,125», «одна восьмая»; при голом ответе, если условие просит проценты («Ответ в процентах»,
    «сколько процентов», «пайызбен», «%-бен») и в доле ≥2 значащих цифр: «0,653» при 65,3;
  * смешанное число «1 1/2», «1 целая 1/2», «бір бүтін екіден бір», «екі жарым», «два с половиной», «2 с половиной»,
    «три с четвертью»; слова-доли «половина», «треть», «четверть», «три четверти», «полтора», «жарты», «ширек»
    (и ответ такими словами ↔ число); «25 десятых»;
  * число с множителем: «полторы тысячи», «1,5 тысячи», «1,5 тыс.», «1,5k», «15 сотен», «9 десятков», «3 млн»,
    «бір жарым мың»;
  * приближение корня или длинного ответа (≥4 значащих цифр) с ≥2 значащими цифрами: «≈1,41» при √2 и 1,41421,
    «корню из двух»;
  * формула вместо названия частого вещества и обратно: водород ↔ H2, кислород ↔ O2, вода/су ↔ H2O, …;
  * эмодзи, селекторы вариантов и невидимые символы внутри числа убираются до поиска («2️⃣5», «2\\u200b5»).

Ответ в других единицах той же величины — тоже утечка («36 км/ч» при ответе 10 м/с, «500 мА» при 0,5 А).
  * Единица ответа берётся из самого ответа («10 м/с», «0,5 А», «300 K»), иначе из условия: «Ответ … в м/с»,
    «в амперах», «в километрах в час», «Сколько Кбайт», kk «Жауабын вольтпен / кДж-мен / м/с-пен», «неше Кбайт».
    Одна заглавная буква после «в» («из A в F», «из пункта А в В») единицей не считается. Нет единицы — нет и
    перевода.
  * Ответ переводится во все единицы той же величины, и ищутся числа, за которыми стоит такая единица
    (через пробел или вплотную, kk-окончание через дефис можно: «36 км/сағ-қа»). Число без единицы
    по-прежнему ловится только как само число ответа. Число словами с единицей — и в той же единице:
    «десять метров в секунду», «он метр секундына», kk «секундына он метр», «сағатына 36 км». Сравнение — с допуском _close для дроби: точно,
    десятичное приближение (отклонение < 0,5 %) или округление до показанных знаков (7,668 → 7,67 / 7,7).
  * Величины (ru и kk обозначения и слова): скорость м/с, км/ч (км/сағ), км/с, см/с; длина нм…км; масса
    мкг…т; время мкс, мс, с, мин, ч (сағ), сут (тәулік); ток мкА, мА, А, кА; напряжение мкВ…МВ;
    сопротивление мОм, Ом, кОм, МОм; мощность мкВт…ГВт; энергия мкДж…ГДж, Вт·ч, кВт·ч (3,6·10⁶ Дж), эВ, кэВ,
    МэВ; давление Па, гПа, кПа, МПа, бар, атм (101 325 Па), мм рт. ст. (101 325/760 Па); объём мм³, мл, см³,
    л, дм³, м³; температура K ↔ °C (+273,15 и школьное +273); количество вещества мкмоль, ммоль, моль, кмоль;
    частота Гц…ГГц; ёмкость пФ, нФ, мкФ, мФ, Ф; индуктивность мкГн, мГн, Гн; информация бит, байт, Кбит,
    Кбайт, Мбит, Мбайт, Гбайт, Тбайт (байт = 8 бит, приставка = 1024); угол градусы ↔ радианы, в том числе
    π-запись (90° ↔ π/2, ответ π/3 ↔ 60°).
  * Обозначения сверяются с учётом регистра (мВт ≠ МВт, «В» — вольт, «в» — предлог); после обозначения не
    должно идти буквы, цифры, «/», степени или «·» (м/с², г/моль, кВт·ч, мин⁻¹ — другие единицы).
    Одиночные латинские буквы (A, V, F…) единицами не считаются, кроме K.
  * Если то же значение в той же единице есть в условии («36 км/ч» в условии, ответ 10 м/с), это данное
    задачи: утечка только в итоговом контексте, как для чисел из условия («Ответ: 36 км/ч», «… 36 км/ч?»).
  * Маскировка (mask_answer) заменяет число, единица остаётся: «Скорость … км/ч».
"""

from __future__ import annotations

import math
import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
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
    r"(?:\b(?:ответ\w*|итог\w*|получи\w*|получаем|получается|равн\w*|равен|будет|жауа[пб]\w*|нәтиже\w*|тең)\s*[:=—-]?\s*"
    r"|=\s*)$", re.I)
_UNIT = r"(?:\s*[^\s\d.,!?;:()]{1,6})?"
_EQ_END = re.compile(rf"^{_UNIT}\s*(?:[.!;]|$)")
_KK_AFTER = re.compile(r"^[^.!?\d]{0,12}?(?:шығады|болады|тең)", re.I)
_Q_AFTER = re.compile(rf"^{_UNIT}\s*\?")


# приблизительное значение — тоже итог («примерно 3413», «≈ 3413»)
_APPROX_BEFORE = re.compile(r"(?:\b(?:примерно|приблизительно|около|шамамен|шамасы|жуық\w*)\s*|≈\s*)$", re.I)
_PERCENT_AFTER = re.compile(r"^\s*(?:%|процент\w*|пайыз\w*)", re.I)
_PERCENT_TASK = re.compile(r"%|процент|пайыз", re.I)
# условие просит ответ в процентах: «Ответ в процентах», «в %», «сколько процентов», «Жауабын пайызбен», «%-бен»
_ASKS_PCT = re.compile(r"(?<![^\W\d_])в\s+(?:процент\w*|%)|(?:сколько|каков\w*|какой|какую)\s+(?:[^\W\d_]+\s+)?"
                       r"процент|пайызбен|%\s*-\s*(?:бен|пен|мен)(?![^\W\d_])|(?:қанша|неше)\s+пайыз", re.I)


def _asks_percent(task: str) -> bool:
    return bool(_ASKS_PCT.search(task))


def _dec(v: Fraction) -> str:
    """Конечная десятичная запись дроби (0,653 → «0.653»); бесконечная — длинная строка."""
    return format((Decimal(v.numerator) / Decimal(v.denominator)).normalize(), "f")


_COLON_RE = re.compile(r"(?<![\d:.,])(\d+)\s*:\s*(\d+)(?![\d:]|[.,]\d)")
# слова, после которых пара чисел в предложении — это концы интервала
_ENDS_WORDS = re.compile(r"\b(?:корн\w*|нул\w*|границ\w*|конц\w*|промежут\w*|интервал\w*|түбір\w*|шекар\w*|"
                         r"аралы\w*)", re.I)
# «−4 и 28», «x₁ = −4, x₂ = 28», «x = −4 и x = 28»
_ENDS_JOIN = re.compile(r"^\s*(?:и|және|мен|бен|пен|,|;)\s*(?:[a-zа-я][₀-₉]?\s*=\s*)?$", re.I)
_SENT_RE = re.compile(r"[^.!?\n]+[.!?]?")

# ---------------------------------------------------------------- числительные словами (ru, kk)

# все падежи и роды: «сорока пятью», «двумстам», «тремя», «одному», «тысячей» (первая форма — именительный)
_RU_UNITS = {
    0: "ноль нуль нуля ноля нулю нолю нулём нулем нолём нолем нуле ноле",
    1: "один одна одно одного одной одну одному одним одном одною",
    2: "два две двух двум двумя", 3: "три трёх трех трём трем тремя",
    4: "четыре четырёх четырех четырём четырем четырьмя", 5: "пять пяти пятью", 6: "шесть шести шестью",
    7: "семь семи семью", 8: "восемь восьми восемью восьмью", 9: "девять девяти девятью",
    10: "десять десяти десятью", 11: "одиннадцать", 12: "двенадцать", 13: "тринадцать",
    14: "четырнадцать", 15: "пятнадцать", 16: "шестнадцать", 17: "семнадцать", 18: "восемнадцать",
    19: "девятнадцать", 20: "двадцать", 30: "тридцать", 40: "сорок сорока", 50: "пятьдесят пятидесяти пятьюдесятью",
    60: "шестьдесят шестидесяти шестьюдесятью", 70: "семьдесят семидесяти семьюдесятью",
    80: "восемьдесят восьмидесяти восемьюдесятью восьмьюдесятью", 90: "девяносто девяноста", 100: "сто ста",
    200: "двести двухсот двумстам двумястами двухстах",
    300: "триста трёхсот трехсот трёмстам тремстам тремястами трёхстах трехстах",
    400: "четыреста четырёхсот четырехсот четырёмстам четыремстам четырьмястами четырёхстах четырехстах",
    500: "пятьсот пятисот пятистам пятьюстами пятистах", 600: "шестьсот шестисот шестистам шестьюстами шестистах",
    700: "семьсот семисот семистам семьюстами семистах",
    800: "восемьсот восьмисот восьмистам восемьюстами восьмьюстами восьмистах",
    900: "девятьсот девятисот девятистам девятьюстами девятистах",
    1000: "тысяча тысячи тысяч тысячу тысяче тысячей тысячею тысячам тысячами тысячах",
    10 ** 6: "миллион миллиона миллионов миллиону миллионом миллионе миллионам миллионами миллионах",
    10 ** 9: "миллиард миллиарда миллиардов миллиарду миллиардом миллиарде миллиардам миллиардами миллиардах",
}
_KK_UNITS = {
    0: "нөл", 1: "бір", 2: "екі", 3: "үш", 4: "төрт", 5: "бес", 6: "алты", 7: "жеті", 8: "сегіз",
    9: "тоғыз", 10: "он", 20: "жиырма", 30: "отыз", 40: "қырық", 50: "елу", 60: "алпыс", 70: "жетпіс",
    80: "сексен", 90: "тоқсан", 100: "жүз", 1000: "мың", 10 ** 6: "миллион", 10 ** 9: "миллиард",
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
# счётные слова: «дюжина», «полсотни», «десяток», «сотня» («две сотни» складывается как «екі жүз»)
for _v, _forms in ((12, "дюжина дюжины дюжину дюжиной"), (50, "полсотни полсотня"),
                   (10, "десяток десятка десятком"), (100, "сотня сотни сотню сотней")):
    for _w in _forms.split():
        _WORD_NUM[_w] = _v
for _v, _w in list(_RU_UNITS.items()):
    _w = _w.split()[0]
    if 11 <= _v <= 30 and _w.endswith("ь"):
        _WORD_NUM[_w[:-1] + "и"] = _v                         # двенадцати, двадцати
        _WORD_NUM[_w[:-1] + "ью"] = _v                        # двенадцатью, двадцатью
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
_KK_STEMS = {w: v for v, w in _KK_UNITS.items() if v < 10 ** 6}
_KK_TENS = {w: v for w, v in _KK_STEMS.items() if v in (10, 20, 30, 40, 50, 60, 70, 80, 90)}
_KK_ENDINGS = sorted("ға ге қа ке ның нің дың дің тың тің нан нен дан ден тан тен да де та те "
                     "ны ні ды ді ты ті сы сі ы і мен пен бен".split(), key=len, reverse=True)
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
_MULT = {1000, 10 ** 6, 10 ** 9}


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


# слова-доли: «половина», «треть», «четверть», «полтора», kk «жарты», «ширек»; с числом впереди —
# «три четверти», «две трети», kk «екі жарым» (2½)
_FRAC_WORDS = (
    (re.compile(r"полтор[аыу]|полутора"), Fraction(3, 2), ""),
    (re.compile(r"половин\w*|жарты\w*"), Fraction(1, 2), ""),
    (re.compile(r"треть|трети|третью"), Fraction(1, 3), "mul"),
    (re.compile(r"четверть|четверти|четвертью|ширек\w*"), Fraction(1, 4), "mul"),
    (re.compile(r"жарым\w*"), Fraction(1, 2), "add"),
)
# «две целых пять десятых», «1 целая 1/2», kk «бір бүтін екіден бір»
_WHOLE_GAP = re.compile(r"\s*(?:цел\w*|бүтін\w*)\s+(?:и\s+)?", re.I)
# «… с половиной», «… с четвертью»: предлог прямо перед словом-долей
_WITH_PART = re.compile(r"\s+с\s+$", re.I)


def _int_before(atoms, pos: int, text: str):
    """Целое число (цифрами или словами), которое кончается перед pos (через пробелы)."""
    best = None
    for s, e, v, _ in atoms:
        if e <= pos and not text[e:pos].strip() and v.denominator == 1 and v > 0:
            if best is None or s < best[0]:
                best = (s, e, v)
    return best


def _frac_spans(text: str, words=None) -> list[tuple[int, int, Fraction, int]]:
    """Доли словами и смешанные числа словами: (начало, конец, значение, 2)."""
    words = _word_spans(text) if words is None else words
    nums = _number_spans(text)
    atoms = words + nums
    out = []
    for m in _WORD_RE.finditer(text):
        w = m.group(0).lower()
        for rx, base, mode in _FRAC_WORDS:
            if not rx.fullmatch(w):
                continue
            # «два с половиной», «2 с половиной», «трёх с четвертью»: целое плюс доля
            with_ = _WITH_PART.search(text, 0, m.start()) if base in (Fraction(1, 2), Fraction(1, 4)) else None
            if with_ is not None:
                prev = _int_before(atoms, with_.start(), text)
                if prev is not None:
                    out.append((prev[0], m.end(), prev[2] + base, 2))
                    break
            prev = _int_before(atoms, m.start(), text) if mode else None
            if mode == "add":
                if prev is not None:
                    out.append((prev[0], m.end(), prev[2] + base, 2))
            elif prev is not None and 2 <= prev[2] <= 9 and mode == "mul":
                out.append((prev[0], m.end(), prev[2] * base, 2))
            else:
                out.append((m.start(), m.end(), base, 2))
            break
    atoms = atoms + out
    for s, e, v, _ in list(atoms):
        if v.denominator != 1 or v < 0:
            continue
        g = _WHOLE_GAP.match(text, e)
        if not g:
            continue
        nxt = [a for a in atoms if a[0] == g.end() and 0 < a[2] < 1]
        if nxt:
            b = max(nxt, key=lambda a: a[1])
            out.append((s, b[1], v + b[2], 2))
            continue
        # без знаменателя — десятичная дробь калькой: «ноль целых пять», kk «нөл бүтін бес» = 0,5
        ints = [a for a in words if a[0] == g.end() and a[2].denominator == 1 and 0 < a[2] < 1000]
        if ints:
            b = max(ints, key=lambda a: a[1])
            out.append((s, b[1], v + b[2] / 10 ** len(str(b[2].numerator)), 2))
    return out


# множитель после числа: «1,5 тысячи», «полторы тысячи», «15 сотен», «9 десятков», «2 тыс.», «3 млн», «1,5k»,
# kk «бір жарым мың». Только формы количества: «тысячных», «сотых», «десятых» — знаменатели, не множители
_SCALE_RE = re.compile(
    r"\s*(?:(тысяч(?:а|и|у|е|ей|ею|ам|ами|ах)?|тыс\.?|мың\w*)|(миллион\w*|млн\.?)|(миллиард\w*|млрд\.?)"
    r"|(сот(?:ен|ни|ня|ню|ней|нями|нях))|(десят(?:ков|ка|ки|ок|ком|ками|ках)))(?![^\W\d_])", re.I)
_SCALE_K = re.compile(r" ?k(?![^\W\d_]|\d)")
_SCALE_VAL = (1000, 10 ** 6, 10 ** 9, 100, 10)
_DEN_AFTER = re.compile(r" ([^\W\d_]+)")


def _scaled_spans(text: str, atoms) -> list[tuple[int, int, Fraction, int]]:
    """Число (цифрами, словами, долей) и множитель после него: (начало, конец, значение, 2)."""
    out = []
    for s, e, v, _ in atoms:
        if v <= 0:
            continue
        m = _SCALE_RE.match(text, e)
        if m and m.end() > e:
            mult = next(k for k, g in zip(_SCALE_VAL, m.groups()) if g)
            out.append((s, m.end(), v * mult, 2))
        elif text[e - 1:e].isdigit():
            k = _SCALE_K.match(text, e)
            den = _DEN_AFTER.match(text, e) if v.denominator == 1 else None
            if k:
                out.append((s, k.end(), v * 1000, 2))
            elif den and den.group(1).lower() in _WORD_DEN:          # «25 десятых», «7 двенадцатых»
                out.append((s, den.end(), v / _WORD_DEN[den.group(1).lower()], 2))
    return out


@lru_cache(maxsize=1024)
def _value_spans(text: str) -> tuple[tuple[int, int, Fraction, int], ...]:
    """Числа словами, доли словами и числа с множителем — всё, что не цифры (см. _word_spans)."""
    words = _word_spans(text)
    vals = words + _frac_spans(text, words)
    return tuple(vals + _scaled_spans(text, vals + _number_spans(text)))


_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad\u180e\u200e\u200f\u202a-\u202e\u2061-\u2064"
                         "\u2066-\u2069\ufe00-\ufe0f\u20e3\U000e0000-\U000e007f\U0001f3fb-\U0001f3ff]")
# \u044d\u043c\u043e\u0434\u0437\u0438 \u0438 \u043f\u0438\u043a\u0442\u043e\u0433\u0440\u0430\u043c\u043c\u044b (\u00ab13 \ud83c\udf4e\u00bb, \u00ab2\ufe0f\u20e35\u00bb \u043f\u043e\u0441\u043b\u0435 \u0441\u043d\u044f\u0442\u0438\u044f \u0441\u0435\u043b\u0435\u043a\u0442\u043e\u0440\u0430 \u0438 \u0440\u0430\u043c\u043a\u0438) \u2014 \u0437\u0430\u043c\u0435\u043d\u044f\u0435\u043c \u043f\u0440\u043e\u0431\u0435\u043b\u043e\u043c
_EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff]")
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


# разделители разрядов «'», «’», «_», «,», «.»: один и тот же знак, ≥2 группы ровно по три цифры
_THOUSANDS_RE = re.compile(r"(?<![\d.,'’_])\d{1,3}([’'_,.])\d{3}(?:\1\d{3})+(?![\d]|[.,'’_]\d)")
# √49, √(49), \sqrt{49}
_SQRT_RE = re.compile(r"(?<![\w)])(?:√|\\sqrt)\s*(?:\(\s*(\d+)\s*\)|\{\s*(\d+)\s*\}|(\d+)(?![.,]\d))")


def _sqrt(m: re.Match) -> str:
    n = int(m.group(1) or m.group(2) or m.group(3))
    r = math.isqrt(n)
    return str(r) if r * r == n else m.group(0)


def _prep(text: str) -> str:
    """Приводит запись чисел к одному виду, не трогая регистр и запятые (для маскировки)."""
    text = _ZERO_WIDTH.sub("", str(text))
    text = _EMOJI.sub(" ", text)
    # тире «—» с пробелами с обеих сторон — знак препинания («Ответ — 90», «Доля — 65,3 %»), а не минус
    text = re.sub(r"(?<!\s)—|—(?!\s)", "-", text)
    for d in _DASHES.replace("—", ""):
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
    text = _THOUSANDS_RE.sub(lambda m: re.sub(r"\D", "", m.group(0)), text)   # 1'500'000, 1,500,000 -> 1500000
    text = _SQRT_RE.sub(_sqrt, text)                                # √49 -> 7 (только точный корень)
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
    mixed = re.fullmatch(r"\s*(-?)(\d+)\s+(\d+)\s*/\s*(\d+)\s*", t)          # смешанное число «1 1/2»
    if mixed and int(mixed.group(4)) and int(mixed.group(3)) < int(mixed.group(4)):
        val = int(mixed.group(2)) + Fraction(int(mixed.group(3)), int(mixed.group(4)))
        return -val if mixed.group(1) else val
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
    return bool(_KK_AFTER.match(after) or (question and (_Q_AFTER.match(after) or _unit_question(after))))


_Q_TAIL = re.compile(r"\s*(?:[^\W\d_]{1,3}\s*)?\?")


def _unit_question(after: str) -> bool:
    """После числа — единица любой длины («ньютонов», «километров») и сразу «?» (kk: «па?», «ма?»)."""
    pos = _UNIT_GAP.match(after).end()
    units, end = _units_at(after, pos)
    return bool(units) and end > pos and bool(_Q_TAIL.match(after, end))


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
    task_nums = set(_numbers_in(task or ""))
    if "%" in answer or _PERCENT_TASK.search(task or ""):
        # «1/8», «0,125», «одна восьмая» при ответе 12,5 %: дробная доля — везде, если её нет в условии;
        # целая доля (200 % → 2) и доля из условия — только в итоговом контексте
        share = correct / 100
        # везде — если «%» в самом ответе или условие просит ответ в процентах («Ответ в процентах», «сколько
        # процентов», «пайызбен») и в доле ≥ 2 значащих цифр (65,3 → 0,653). Голое «70» при вопросе о процентах:
        # «умножь на 0,7» — шаг, такая доля — только в итоге («Доля около 0,7»)
        asks_pct = "%" in answer or (_asks_percent(task or "") and _sig_digits(_dec(share)) >= 2)
        anywhere = asks_pct and share.denominator != 1 and share not in task_nums
        for s, e, v, _ in _number_spans(text):
            if v == share and (anywhere or _is_final(text, s, e, question, approx=True)):
                spans.append((s, e))
        if anywhere:
            words = _word_spans(text)
            spans += [(s, e) for s, e, v, _ in words + _frac_spans(text, words) if v == share]
    if correct != 0 and abs(correct) <= 1:
        # «то есть 25 %», «Доля 25 процентов», «25 пайыз» при ответе 0,25 — везде, если этого процента
        # нет в условии (и ответ не 1: «100 %» в шагах обычно значит другое)
        anywhere = abs(correct) < 1 and correct * 100 not in task_nums
        for s, e, v, _ in _number_spans(text):
            pct = _PERCENT_AFTER.match(text[e:])
            if pct and v == correct * 100 and (anywhere or _is_final(text, s, e, question)):
                spans.append((s, e + pct.end()))
        if anywhere:
            for s, e, v, _ in _word_spans(text):
                pct = _PERCENT_AFTER.match(text[e:])
                if pct and v == correct * 100:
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


@lru_cache(maxsize=1024)
def _task_word_values(task: str) -> tuple:
    return tuple(_value_spans(_prep(task)))


def _word_leak_spans(text: str, correct: Fraction, in_task: bool, question: bool,
                     task: str = "") -> list[tuple[int, int]]:
    """Ответ словами. Одно слово до десяти («два», «он») и число из условия — только в итоговом контексте
    или перед тем, что спрашивает условие («шесть узлов» при «Сколько узлов…?»)."""
    spans = []
    asked = _asked_nouns(task)
    vals = _value_spans(text)
    # числа словами («четверть», «полторы тысячи», «одна восьмая»), которые названы в самом условии, — данные
    task_vals = {v for _, _, v, _ in _task_word_values(task or "")} if vals else set()
    for s, e, v, n_words in vals:
        if v != correct:
            continue
        weak = in_task or (n_words == 1 and abs(v) <= 10 and v.denominator == 1) or v in task_vals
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


_EXPR_ANY_OP = re.compile(r"(?<=[\d)])\s*[-+·×*/^]")


def _expr_key(src: str) -> str:
    """Запись выражения без пробелов, с одним знаком умножения: «4 − 7» и «4-7», «2·3» и «2*3» совпадают."""
    return re.sub(r"[·×]", "*", re.sub(r"\s+", "", src)).replace(",", ".")


def _expr_in(key: str, src: str) -> bool:
    """Выражение key дословно (с точностью до пробелов и знака умножения) есть в тексте src."""
    flat = _expr_key(_prep(src))
    return bool(re.search(rf"(?<![\d.]){re.escape(key)}(?![\d]|\.\d)", flat))


def _expr_candidates(m: re.Match):
    """Само выражение и (если внутри «, » или «;») его части: «4 - 7, 5 + 3» — два выражения."""
    src = m.group(0)
    yield m.start() + len(src) - len(src.lstrip()), m.end()      # «-( 4» — пробел внутри, «x = 4» — нет
    if re.search(r"[,;]\s", src):
        pos = 0
        for part in re.split(r"([,;]\s+)", src):
            inner = part.strip()
            if inner and not re.fullmatch(r"[,;]\s+", part):
                s = m.start() + pos + (len(part) - len(part.lstrip()))
                yield s, s + len(inner)
            pos += len(part)


_EXPR_AFTER = re.compile(rf"^(?:{_UNIT}\s*(?:[.!;?]|$)|\s*[=?])")
_EXPR_EQ_BEFORE = re.compile(r"=\s*$")
_EXPR_VERB_BEFORE = re.compile(r"(?<![^\W\d_])(?:посчитай\w*|вычисли\w*|сосчитай\w*|есепте\w*|"
                               r"тап(?:шы|ыңыз|ыңдар)?(?![^\W\d_]))\s*:?\s*$", re.I)


def _expr_closes(text: str, start: int, end: int) -> bool:
    """Выражение — итог шага: после «=» («x = 4-7»), в конце фразы («Посчитай 4 - 7.», «100/10»),
    перед «=»/«?» («4 - 7 = ?») или сразу после «посчитай/вычисли/есепте/тап» до запятой
    («Посчитай 4 - 7, это и есть x»). В середине фразы («Подставь 10·9 в формулу», «Вычисли 2^3 − 2
    и сравни») это промежуточная величина, которую ученик ещё будет использовать, — так пишут и
    эталонные разборы."""
    before, after = text[:start], text[end:]
    if _EXPR_EQ_BEFORE.search(before) or _EXPR_AFTER.match(after):
        return True
    return bool(_EXPR_VERB_BEFORE.search(before) and re.match(r"\s*[,;]", after))


def _expr_spans(text: str, correct: Fraction, question: bool, task: str = "", answer: str = "",
                student: str = "") -> list[tuple[int, int]]:
    """Выражение из ≥2 чисел, значение которого — верный ответ.

    В итоговом контексте («Получится 10·9», «2000·(1/2)^4 болады») — всегда (знаки + − · × * ^).
    Вне итога («Посчитай 4 - 7», «x = 4-7», «100/10» при ответе 10) — тоже утечка (знаки + − · × * / ^),
    если выражение закрывает шаг (см. _expr_closes): ученику остаётся только посчитать.
    Исключения против ложных срабатываний:
      * выражение дословно есть в условии («Вычислите 7*8» → «7*8» в подсказке — повтор условия);
      * ответ — маленькое целое (|x| ≤ 2): «4 − 2», «3/3» слишком часто встречаются в шагах;
      * выражение — сама запись ответа или ответа ученика.
    """
    spans = []
    small = correct.denominator == 1 and abs(correct) <= 2
    ans_key = _expr_key(_prep(answer)) if answer else ""
    stud_key = _expr_key(_prep(student)) if student else ""
    for m in _EXPR_RE.finditer(text):
        for s, e in _expr_candidates(m):
            src = text[s:e]
            if src.count("(") != src.count(")"):
                continue
            final_op = _EXPR_OPS.search(src)
            if not final_op and not _EXPR_ANY_OP.search(src):
                continue
            if _eval_expr(src) != correct:
                continue
            if final_op and _is_final(text, s, e, question):
                spans.append((s, e))
                continue
            key = _expr_key(src)
            if small or key in (ans_key, stud_key) or (task and _expr_in(key, task)):
                continue
            if not _expr_closes(text, s, e):
                continue                                     # «Подставь 10·9 в формулу»: промежуточная величина
            frac = re.fullmatch(r"-?(\d+)/(\d+)", key)
            if frac and math.gcd(int(frac[1]), int(frac[2])) == 1:
                continue                                     # несократимая дробь — запись самого ответа, её ловят как число
            spans.append((s, e))
    return spans


# ---------------------------------------------------------------- ответ в других единицах


class _Unit:
    """Единица величины: множитель к основной единице величины и (для температуры) сдвиг."""

    __slots__ = ("qty", "name", "factor", "offsets")

    def __init__(self, qty: str, name: str, factor, offsets=(0,)):
        self.qty, self.name, self.factor, self.offsets = qty, name, Fraction(factor), tuple(map(Fraction, offsets))


_PI = Fraction(math.pi)
_EV = Fraction("1.602176634e-19")
_KIB = 1024
# (величина, имя, множитель, обозначения — регулярные выражения с учётом регистра, основы слов — нижний регистр)
_UNIT_TABLE = [
    ("speed", "м/с", 1, [r"м/с", r"m/s", r"метр\w*\s+в\s+секунду", r"метр\w*\s+секундына"], []),
    ("speed", "км/ч", Fraction(5, 18), [r"км/ч", r"км/сағ", r"км/час", r"km/h", r"километр\w*\s+в\s+час",
                                       r"километр\w*\s+сағатына", r"км\s+сағатына"], []),
    ("speed", "км/с", 1000, [r"км/с", r"km/s"], []),
    ("speed", "см/с", Fraction(1, 100), [r"см/с"], []),
    ("length", "нм", Fraction(1, 10 ** 9), [r"нм", r"nm"], ["нанометр"]),
    ("length", "мкм", Fraction(1, 10 ** 6), [r"мкм", r"µm", r"μm"], ["микрометр", "микрон"]),
    ("length", "мм", Fraction(1, 1000), [r"мм", r"mm"], ["миллиметр"]),
    ("length", "см", Fraction(1, 100), [r"см", r"cm"], ["сантиметр"]),
    ("length", "дм", Fraction(1, 10), [r"дм"], ["дециметр"]),
    ("length", "м", 1, [r"м"], ["метр"]),
    ("length", "км", 1000, [r"км", r"km"], ["километр"]),
    ("mass", "мкг", Fraction(1, 10 ** 9), [r"мкг"], ["микрограмм"]),
    ("mass", "мг", Fraction(1, 10 ** 6), [r"мг", r"mg"], ["миллиграмм", "миллиграм"]),
    ("mass", "г", Fraction(1, 1000), [r"г"], ["грамм", "грам"]),
    ("mass", "кг", 1, [r"кг", r"kg"], ["килограмм", "килограм"]),
    ("mass", "т", 1000, [r"т"], ["тонн", "тонна"]),
    ("time", "мкс", Fraction(1, 10 ** 6), [r"мкс", r"µs", r"μs"], ["микросекунд"]),
    ("time", "мс", Fraction(1, 1000), [r"мс", r"ms"], ["миллисекунд"]),
    ("time", "с", 1, [r"с", r"сек"], ["секунд", "секунда"]),
    ("time", "мин", 60, [r"мин", r"min"], ["минут", "минута"]),
    ("time", "ч", 3600, [r"ч", r"час", r"сағ"], ["час", "сағат"]),
    ("time", "сут", 86400, [r"сут"], ["сутк", "суток", "тәулік"]),
    ("current", "мкА", Fraction(1, 10 ** 6), [r"мкА", r"µA", r"μA"], ["микроампер"]),
    ("current", "мА", Fraction(1, 1000), [r"мА", r"mA"], ["миллиампер"]),
    ("current", "А", 1, [r"А"], ["ампер"]),
    ("current", "кА", 1000, [r"кА", r"kA"], ["килоампер"]),
    ("voltage", "мкВ", Fraction(1, 10 ** 6), [r"мкВ", r"µV", r"μV"], ["микровольт"]),
    ("voltage", "мВ", Fraction(1, 1000), [r"мВ", r"mV"], ["милливольт"]),
    ("voltage", "В", 1, [r"В"], ["вольт"]),
    ("voltage", "кВ", 1000, [r"кВ", r"kV"], ["киловольт"]),
    ("voltage", "МВ", 10 ** 6, [r"МВ", r"MV"], ["мегавольт"]),
    ("resistance", "мОм", Fraction(1, 1000), [r"мОм", r"mΩ"], ["миллиом"]),
    ("resistance", "Ом", 1, [r"Ом", r"Ω", r"ом"], ["ом"]),
    ("resistance", "кОм", 1000, [r"кОм", r"kΩ", r"ком"], ["килоом"]),
    ("resistance", "МОм", 10 ** 6, [r"МОм", r"MΩ"], ["мегаом"]),
    ("power", "мкВт", Fraction(1, 10 ** 6), [r"мкВт", r"µW", r"μW"], ["микроватт"]),
    ("power", "мВт", Fraction(1, 1000), [r"мВт", r"mW"], ["милливатт"]),
    ("power", "Вт", 1, [r"Вт"], ["ватт"]),
    ("power", "кВт", 1000, [r"кВт", r"kW"], ["киловатт"]),
    ("power", "МВт", 10 ** 6, [r"МВт", r"MW"], ["мегаватт"]),
    ("power", "ГВт", 10 ** 9, [r"ГВт", r"GW"], ["гигаватт"]),
    ("energy", "мкДж", Fraction(1, 10 ** 6), [r"мкДж", r"µJ", r"μJ"], ["микроджоул"]),
    ("energy", "мДж", Fraction(1, 1000), [r"мДж", r"mJ"], ["миллиджоул"]),
    ("energy", "Дж", 1, [r"Дж"], ["джоул"]),
    ("energy", "кДж", 1000, [r"кДж", r"kJ"], ["килоджоул"]),
    ("energy", "МДж", 10 ** 6, [r"МДж", r"MJ"], ["мегаджоул"]),
    ("energy", "ГДж", 10 ** 9, [r"ГДж", r"GJ"], ["гигаджоул"]),
    ("energy", "Вт·ч", 3600, [r"Вт\s*[·*⋅]\s*(?:ч|сағ)", r"Втч", r"Wh"], []),
    ("energy", "кВт·ч", 3600 * 1000, [r"кВт\s*[·*⋅]\s*(?:ч|сағ)", r"кВтч", r"kWh"], []),
    ("energy", "эВ", _EV, [r"эВ", r"eV"], ["электронвольт"]),
    ("energy", "кэВ", _EV * 1000, [r"кэВ", r"keV"], ["килоэлектронвольт"]),
    ("energy", "МэВ", _EV * 10 ** 6, [r"МэВ", r"MeV"], ["мегаэлектронвольт"]),
    ("force", "мН", Fraction(1, 1000), [r"мН", r"mN"], ["миллиньютон"]),
    ("force", "Н", 1, [r"Н"], ["ньютон"]),
    ("force", "кН", 1000, [r"кН", r"kN"], ["килоньютон"]),
    ("pressure", "Па", 1, [r"Па", r"Pa"], ["паскал"]),
    ("pressure", "гПа", 100, [r"гПа", r"hPa"], ["гектопаскал"]),
    ("pressure", "кПа", 1000, [r"кПа", r"kPa"], ["килопаскал"]),
    ("pressure", "МПа", 10 ** 6, [r"МПа", r"MPa"], ["мегапаскал"]),
    ("pressure", "бар", 10 ** 5, [r"бар", r"bar"], []),
    ("pressure", "атм", 101325, [r"атм", r"atm"], ["атмосфер"]),
    ("pressure", "мм рт. ст.", Fraction(101325, 760),
     [r"мм\s*рт\.?\s*ст\.?", r"мм\s+сынап\s+бағанасы\w*", r"mmHg"], []),
    ("volume", "мм³", Fraction(1, 10 ** 9), [r"мм³", r"мм\^3"], []),
    ("volume", "мл", Fraction(1, 10 ** 6), [r"мл", r"ml", r"mL"], ["миллилитр"]),
    ("volume", "см³", Fraction(1, 10 ** 6), [r"см³", r"см\^3"], []),
    ("volume", "л", Fraction(1, 1000), [r"л"], ["литр"]),
    ("volume", "дм³", Fraction(1, 1000), [r"дм³", r"дм\^3"], []),
    ("volume", "м³", 1, [r"м³", r"м\^3", r"m³"], []),
    ("amount", "мкмоль", Fraction(1, 10 ** 6), [r"мкмоль"], []),
    ("amount", "ммоль", Fraction(1, 1000), [r"ммоль", r"mmol"], ["миллимол"]),
    ("amount", "моль", 1, [r"моль", r"mol"], ["мол", "моль"]),
    ("amount", "кмоль", 1000, [r"кмоль", r"kmol"], ["киломол"]),
    ("frequency", "Гц", 1, [r"Гц", r"Hz"], ["герц"]),
    ("frequency", "кГц", 1000, [r"кГц", r"kHz"], ["килогерц"]),
    ("frequency", "МГц", 10 ** 6, [r"МГц", r"MHz"], ["мегагерц"]),
    ("frequency", "ГГц", 10 ** 9, [r"ГГц", r"GHz"], ["гигагерц"]),
    ("capacitance", "пФ", Fraction(1, 10 ** 12), [r"пФ", r"pF"], ["пикофарад"]),
    ("capacitance", "нФ", Fraction(1, 10 ** 9), [r"нФ", r"nF"], ["нанофарад"]),
    ("capacitance", "мкФ", Fraction(1, 10 ** 6), [r"мкФ", r"µF", r"μF"], ["микрофарад"]),
    ("capacitance", "мФ", Fraction(1, 1000), [r"мФ", r"mF"], ["миллифарад"]),
    ("capacitance", "Ф", 1, [r"Ф"], ["фарад"]),
    ("inductance", "мкГн", Fraction(1, 10 ** 6), [r"мкГн", r"µH", r"μH"], []),
    ("inductance", "мГн", Fraction(1, 1000), [r"мГн", r"mH"], []),
    ("inductance", "Гн", 1, [r"Гн"], ["генри"]),
    ("info", "бит", 1, [r"бит", r"bit"], ["бит"]),
    ("info", "байт", 8, [r"байт", r"byte"], ["байт"]),
    ("info", "Кбит", _KIB, [r"Кбит", r"кбит", r"Kbit"], ["килобит"]),
    ("info", "Кбайт", 8 * _KIB, [r"Кбайт", r"кбайт", r"КБ", r"KB", r"KiB"], ["килобайт"]),
    ("info", "Мбит", _KIB ** 2, [r"Мбит", r"Mbit"], ["мегабит"]),
    ("info", "Мбайт", 8 * _KIB ** 2, [r"Мбайт", r"мбайт", r"МБ", r"MB", r"MiB"], ["мегабайт"]),
    ("info", "Гбайт", 8 * _KIB ** 3, [r"Гбайт", r"гбайт", r"ГБ", r"GB", r"GiB"], ["гигабайт"]),
    ("info", "Тбайт", 8 * _KIB ** 4, [r"Тбайт", r"ТБ", r"TB"], ["терабайт"]),
    ("angle", "°", _PI / 180, [r"°(?![CС])", r"град"], ["градус"]),
    ("angle", "рад", 1, [r"рад", r"rad"], ["радиан"]),
]
# температура: основа — кельвин; °C = K − 273,15 (и школьное K − 273)
_TEMP_TABLE = [
    ("temperature", "K", 1, (0,), [r"К", r"K"], ["кельвин"]),
    ("temperature", "°C", 1, (Fraction("273.15"), 273),
     [r"°\s*[CС]", r"℃", r"градус\w*\s+(?:по\s+)?цельси\w*", r"°", r"град"], ["градус"]),
]
# после обозначения не должно идти букв, цифр, «/», степени, «·» (м/с², г/моль, кВт·ч, мин⁻¹, A₁₆);
# окончание через дефис можно: «кДж-мен», «К-ге», «Ом-нан»
_SYM_END = r"(?![^\W\d_]|[\d/²³⁰¹⁴-⁹⁻^·*⋅₀-₉'′])"
# окончания слов-единиц: ru (метра, метров, вольтах) и kk (вольтпен, оммен, метрмен, тәуліктен)
_UNIT_ENDINGS = set(
    "а у е ом ой ы и ов ам ами ах ях я ей ю ь ьми ям ями иях "
    "мен пен бен ен ға ге қа ке да де та те ның нің дың дің тың тің ны ні ды ді ты ті "
    "нан нен дан ден тан тен".split()) | {""}


def _build_units():
    units = []
    for qty, name, factor, syms, stems in _UNIT_TABLE:
        units.append((_Unit(qty, name, factor), syms, stems))
    for qty, name, factor, offs, syms, stems in _TEMP_TABLE:
        units.append((_Unit(qty, name, factor, offs), syms, stems))
    # обозначения по первому символу: на каждой позиции проверяем только подходящие
    by_first: dict[str, list] = {}
    for u, syms, _ in units:
        groups: dict[str, list[str]] = {}
        for sym in syms:
            groups.setdefault(sym[0], []).append(sym)
        for ch, alts in groups.items():
            by_first.setdefault(ch, []).append((u, re.compile(rf"(?:{'|'.join(alts)}){_SYM_END}")))
    stems = [(s, u) for u, _, ss in units for s in ss]
    return [u for u, _, _ in units], by_first, stems


_ALL_UNITS, _UNIT_SYMS, _UNIT_STEMS = _build_units()
_UNIT_WORD = re.compile(r"[^\W\d_]+")


def _units_at(text: str, pos: int) -> tuple[list[_Unit], int]:
    """Единицы, записанные с позиции pos (самое длинное совпадение; при равной длине — все), и их конец."""
    best: list[_Unit] = []
    best_end = pos
    if pos >= len(text):
        return best, best_end
    for u, rx in _UNIT_SYMS.get(text[pos], ()):
        m = rx.match(text, pos)
        if m and m.end() > pos:
            if m.end() > best_end:
                best, best_end = [u], m.end()
            elif m.end() == best_end and u not in best:
                best.append(u)
    w = _UNIT_WORD.match(text, pos)
    if w:
        word = w.group(0).lower()
        for stem, u in _UNIT_STEMS:
            if word.startswith(stem) and word[len(stem):] in _UNIT_ENDINGS:
                if w.end() > best_end:
                    best, best_end = [u], w.end()
                elif w.end() == best_end and u not in best:
                    best.append(u)
    return best, best_end


_UNIT_GAP = re.compile(r"[ \t]{0,2}")


def _unit_after(text: str, end: int, qty: str) -> _Unit | None:
    """Единица величины qty сразу после числа, кончающегося в end (через пробел или вплотную)."""
    pos = _UNIT_GAP.match(text, end).end()
    units, _ = _units_at(text, pos)
    for u in units:
        if u.qty == qty:
            return u
    return None


_NUM_START = re.compile(r"\s*(-?\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?)")
# где условие называет единицу ответа: «Ответ … в м/с», «Жауабын вольтпен», «Сколько Кбайт», «неше Кбайт»
_ANS_SENT = re.compile(r"ответ|жауа[пб]|выраз|өрнекте", re.I)
_ASK_SENT = re.compile(r"найд|вычисл|определ|чему\s+равн|табың|есепте|анықта|сколько|қанша|неше|какой|какова|каков",
                       re.I)
_IN_UNIT = re.compile(r"(?<![^\W\d_])в\s+")
_HOW_MANY = re.compile(r"(?<![^\W\d_])(?:сколько|қанша|неше)\s+(?:это\s+|будет\s+|же\s+)?", re.I)
_KK_WITH = re.compile(r"-\s*(?:мен|пен|бен)(?![^\W\d_])")


@lru_cache(maxsize=256)
def _task_unit(task: str) -> _Unit | None:
    """Единица ответа по условию задачи; None — условие её не называет."""
    if not task:
        return None
    text = _prep(task)
    sents = [m.group(0) for m in _SENT_RE.finditer(text)]
    for group in ([s for s in sents if _ANS_SENT.search(s)], [s for s in sents if _ASK_SENT.search(s)]):
        for sent in group:
            # «в км/ч», «сколько Кбайт», «неше Кбайт»
            for rx in (_IN_UNIT, _HOW_MANY):
                for m in rx.finditer(sent):
                    units, end = _units_at(sent, m.end())
                    # «из A в F», «из пункта А в В» — вершины и точки, а не ампер и вольт
                    if units and not (end - m.end() == 1 and sent[m.end()].isupper()):
                        return units[0]
            # «вольтпен», «кДж-мен», «м/с-пен», «граммен»
            for m in _UNIT_WORD.finditer(sent):
                word = m.group(0).lower()
                if word.endswith(("мен", "пен", "бен")) and len(word) > 3:
                    units, end = _units_at(sent, m.start())
                    if units and end == m.end():
                        return units[0]
            for m in _KK_WITH.finditer(sent):
                start = max(sent.rfind(" ", 0, m.start()), sent.rfind("\t", 0, m.start())) + 1
                units, end = _units_at(sent, start)
                if units and end == m.start():
                    return units[0]
    return None


def _answer_unit(correct_answer: str) -> tuple[Fraction, _Unit] | None:
    """«10 м/с», «0,5 А», «300 K» → (число, единица); голое число → None."""
    text = _prep(str(correct_answer).strip())
    m = _NUM_START.match(text)
    if not m:
        return None
    units, end = _units_at(text, _UNIT_GAP.match(text, m.end()).end())
    if not units or text[end:].strip(" .") or text[:m.start(1)].strip():
        return None
    num = m.group(1).replace(",", ".").replace(" ", "")
    try:
        val = Fraction(Fraction(num.split("/")[0]), Fraction(num.split("/")[1])) if "/" in num else Fraction(num)
    except (ValueError, ZeroDivisionError):
        return None
    return val, units[0]


def _equivalents(value: Fraction, unit: _Unit) -> list[tuple[_Unit, Fraction]]:
    """Тот же ответ в других единицах той же величины."""
    out = []
    for base_off in unit.offsets:
        base = value * unit.factor + base_off
        for u in _ALL_UNITS:
            if u.qty != unit.qty or u.name == unit.name:
                continue
            for off in u.offsets:
                out.append((u, (base - off) / u.factor))
    return out


# π-запись угла: π/2, 2π/3, \pi/6, 2пи
_PI_RE = re.compile(r"(?<![\w.,])(?:(\d+(?:[.,]\d+)?)\s*[·*]?\s*)?(?:π|\\pi|пи)(?![^\W\d_])(?:\s*/\s*(\d+))?")


def _pi_spans(text: str) -> list[tuple[int, int, Fraction]]:
    """Углы в π-записи: (начало, конец, коэффициент при π)."""
    out = []
    for m in _PI_RE.finditer(text):
        k = Fraction(m.group(1).replace(",", ".")) if m.group(1) else Fraction(1)
        if m.group(2):
            if int(m.group(2)) == 0:
                continue
            k /= int(m.group(2))
        out.append((m.start(), m.end(), k))
    return out


def _unit_close(value: Fraction, digits: int, target: Fraction) -> bool:
    # допуск как у _close: точное совпадение, десятичное приближение, округление до показанных знаков
    return _close(value, digits, target, True)


@lru_cache(maxsize=256)
def _task_mentions(task: str, qty: str) -> tuple[tuple[_Unit, Fraction, int], ...]:
    """Числа условия с единицей величины qty: (единица, значение, знаков после запятой)."""
    text = _prep(task)
    out = []
    for _, e, v, d in _number_spans(text):
        u = _unit_after(text, e, qty)
        if u is not None:
            out.append((u, v, d))
    return tuple(out)


# kk «секундына он метр»: «в секунду» перед числом
_KK_PER = re.compile(r"(секундына|минутына|сағатына)\s+$", re.I)
_KK_PER_SEC = {"секундына": 1, "минутына": 60, "сағатына": 3600}


def _unit_spans(text: str, correct_answer: str, correct_num: Fraction | None, task: str,
                question: bool) -> list[tuple[int, int]]:
    """Ответ, переведённый в другие единицы той же величины («36 км/ч» при 10 м/с).

    Единица ответа — из самого ответа («10 м/с»), иначе из условия («Ответ … в м/с», «вольтпен»,
    «Сколько Кбайт»). Если такое же значение в той же единице есть в условии, это данное задачи —
    утечка только в итоговом контексте (как для чисел из условия)."""
    parsed = _answer_unit(correct_answer)
    pi_answer = None
    if parsed is not None:
        value, unit = parsed
    else:
        unit = _task_unit(task)
        value = correct_num
        if value is None:
            pi = _pi_spans(_prep(str(correct_answer).strip()))
            if len(pi) == 1 and pi[0][0] == 0 and pi[0][1] == len(_prep(str(correct_answer).strip())):
                pi_answer, value = pi[0][2], pi[0][2] * _PI
                unit = next(u for u in _ALL_UNITS if u.name == "рад")
        if unit is None or value is None:
            return []
    equivs = _equivalents(value, unit)
    if pi_answer is not None:                                # π/3 → ровно 60°
        equivs = [(u, pi_answer * 180) if u.name == "°" else (u, v) for u, v in equivs]
    if not equivs:
        return []
    def given(u: _Unit, target: Fraction) -> bool:
        return any(tu is u and _unit_close(v, d, target) for tu, v, d in _task_mentions(task or "", unit.qty))

    spans = []
    # числа словами — и в той же единице: «десять метров в секунду», «он метр секундына» при 10 м/с
    # (одно слово цифрами «10 м/с» ловится как само число ответа)
    same = [(unit, value)]
    atoms = [(a, False) for a in _number_spans(text)] + [(a, True) for a in _value_spans(text)]
    for (s, e, v, d), is_word in atoms:
        u = _unit_after(text, e, unit.qty)
        if u is None or (u.name == unit.name and not is_word):
            continue
        for eu, target in (equivs + same if is_word else equivs):
            if eu is u and _unit_close(v, d, target):
                if not given(u, target) or _is_final(text, s, e, question):
                    spans.append((s, e))
                break
    # kk «секундына он метр», «сағатына 36 км»: время перед числом, длина после
    if unit.qty == "speed":
        base = value * unit.factor
        for (s, e, v, d), _ in atoms:
            per = _KK_PER.search(text, 0, s)
            ln = _unit_after(text, e, "length")
            if per and ln is not None and _unit_close(v * ln.factor / _KK_PER_SEC[per.group(1).lower()], d, base) \
                    and (not any(_unit_close(tv * tu.factor, td, base)
                                 for tu, tv, td in _task_mentions(task or "", "speed"))
                         or _is_final(text, s, e, question)):
                spans.append((s, e))
    # угол: ответ в градусах или радианах, а в тексте π/2
    if unit.qty == "angle":
        q = pi_answer if pi_answer is not None else value * unit.factor / _PI
        in_task = any(_unit_close(k, -1, q) for _, _, k in _pi_spans(_prep(task or "")))
        for s, e, k in _pi_spans(text):
            if pi_answer is None and _unit_close(k, -1, q) and (not in_task or _is_final(text, s, e, question)):
                spans.append((s, e))
    return spans


# ---------------------------------------------------------------- римские числа, число по цифрам

# кириллические двойники римских цифр: Х, І (kk), С, М, Д не бывает
_ROMAN_TWINS = str.maketrans("ХІСМ", "XICM")
_ROMAN_RE = re.compile(r"(?<![^\W\d_])[IVXLCDMХІСМ]{2,}(?![^\W\d_])")
_ROMAN_VAL = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _roman_value(token: str) -> int | None:
    """Корректная римская запись -> число («XIV» -> 14); «IIII», «VX», «IC» -> None."""
    total = 0
    vals = [_ROMAN_VAL[ch] for ch in token]
    for i, v in enumerate(vals):
        total += -v if i + 1 < len(vals) and vals[i + 1] > v else v
    out, n = "", total
    for v, sym in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                   (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + sym, n - v
    return total if out == token else None


def _roman_spans(text: str, correct: Fraction, in_task: bool, question: bool) -> list[tuple[int, int]]:
    """«XIV» при ответе 14. Запись только из I, V, X латиницей — везде (как цифры); с L, C, D, M
    или с кириллическими двойниками («ХС», «СМ», «МІ» бывают обозначениями) — только в итоговом контексте."""
    if correct.denominator != 1 or not 1 <= correct <= 3999:
        return []
    spans = []
    for m in _ROMAN_RE.finditer(text):
        tok = m.group(0)
        if _roman_value(tok.translate(_ROMAN_TWINS)) != correct:
            continue
        plain = re.fullmatch(r"[IVX]+", tok) is not None
        if (plain and not in_task) or _is_final(text, m.start(), m.end(), question):
            spans.append(m.span())
    return spans


_DIGIT_WORDS = {w: v for v, forms in ((0, "ноль нуль нөл"), (1, "один одна бір"), (2, "два две екі"),
                                      (3, "три үш"), (4, "четыре төрт"), (5, "пять бес"), (6, "шесть алты"),
                                      (7, "семь жеті"), (8, "восемь сегіз"), (9, "девять тоғыз"))
                for w in forms.split()}
_DIGIT_SEQ_RE = re.compile(rf"(?<![^\W\d_-])(?:{'|'.join(_DIGIT_WORDS)})(?:[ -](?:{'|'.join(_DIGIT_WORDS)}))+"
                           r"(?![^\W\d_-])", re.I)
_BY_DIGITS = re.compile(r"(?:цифр\w*|цифрлар\w*|санмен)\s*[:—-]?\s*$", re.I)


def _digit_seq_spans(text: str, correct: Fraction, in_task: bool, question: bool) -> list[tuple[int, int]]:
    """Число по цифрам словами: «два-ноль-два-четыре», «бір-төрт». Три и больше цифр — везде,
    две («два-три» бывает «два или три») — в итоговом контексте или после «по цифрам»."""
    if correct.denominator != 1 or correct < 10:
        return []
    spans = []
    for m in _DIGIT_SEQ_RE.finditer(text):
        words = re.split(r"[ -]", m.group(0).lower())
        if words[0] in ("ноль", "нуль", "нөл") or int("".join(str(_DIGIT_WORDS[w]) for w in words)) != correct:
            continue
        if (len(words) >= 3 and not in_task) or _BY_DIGITS.search(text[:m.start()]) \
                or _is_final(text, m.start(), m.end(), question):
            spans.append(m.span())
    return spans


# ---------------------------------------------------------------- нечисловой ответ: слово, формула, булево, вариант

_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_BOOL_STRONG = ({"истина", "истинно", "true", "ақиқат"}, {"ложь", "ложно", "false", "жалған"})
_BOOL_WEAK = ({"верно", "да", "иә", "дұрыс"}, {"неверно", "нет", "жоқ", "бұрыс"})
# варианты ответа в условии: «A) 4 B) 5 C) 6», «а) 4 б) 6 в) 5»
_OPTION_RE = re.compile(r"(?<![^\W\d_(])([A-Za-zА-Яа-яЁё])\)\s*(.+?)(?=\s+[A-Za-zА-Яа-яЁё]\)|$)", re.S)
_LETTER_TWINS = {"a": "а", "b": "в", "c": "с", "e": "е"}
_OPTION_CTX = re.compile(r"(?:вариант\w*|ответ\w*|нұсқа\w*|жауа[пб]\w*)\s*[:—-]?\s*$", re.I)


def _options(task: str) -> dict[str, str]:
    """Варианты ответа из условия: буква (нижний регистр) -> текст варианта; меньше двух — {}."""
    opts = {m.group(1).lower(): m.group(2).strip(" ;,.") for m in _OPTION_RE.finditer(task or "")}
    return opts if len(opts) >= 2 else {}


def _option_spans(text: str, letter: str, task: str, question: bool) -> list[tuple[int, int]]:
    """Буква варианта («вариант — B», «ответ в)», «B)») и значение этого варианта из условия."""
    opts = _options(task)
    letter = letter.lower()
    if letter not in opts:
        return []
    twins = {letter, _LETTER_TWINS.get(letter, letter)}
    twins |= {k for k, v in _LETTER_TWINS.items() if v in twins}
    spans = []
    for m in re.finditer(rf"(?<![^\W\d_])(?:{'|'.join(map(re.escape, twins))})(?![^\W\d_])", text, re.I):
        if text[m.end():m.end() + 1] == ")" or _OPTION_CTX.search(text[:m.start()]):
            spans.append(m.span())
    # значение варианта — как самостоятельный ответ; условие без вариантов, чтобы оно не считалось данным
    value, rest = opts[letter], _OPTION_RE.sub("", task)
    if value and len(normalize(value)) >= 1:
        spans += _leak_spans(text, value, rest, question)[1]
    return spans


def _word_answer_spans(text: str, ans: str, task: str, question: bool) -> list[tuple[int, int]]:
    """Нечисловой ответ: точная запись, химформула с нижними индексами (H₂O = H2O), слово в другом
    падеже («Пушкиным», «Абайдың»), булевы синонимы, буква варианта."""
    flat = text.translate(_SUBSCRIPTS)                       # длина та же, отрезки совпадают
    key = _prep(ans).translate(_SUBSCRIPTS)
    spans = [m.span() for m in re.finditer(rf"(?<!\w){re.escape(key)}(?!\w)", flat, re.I)]
    low = ans.lower()
    if re.fullmatch(r"[^\W\d_]{4,}", ans) and not any(low in g for g in _BOOL_STRONG + _BOOL_WEAK):
        # основа слова: первые max(4, len−2) букв и короткое окончание
        stem = low[:max(4, len(low) - 2)]
        for m in re.finditer(rf"(?<!\w){re.escape(stem)}[^\W\d_]{{0,{len(low) - len(stem) + 4}}}(?!\w)", flat, re.I):
            spans.append(m.span())
    for strong, weak in zip(_BOOL_STRONG, _BOOL_WEAK):
        if low in strong or low in weak:
            for m in re.finditer(r"[^\W\d_]+", flat):
                w = m.group(0).lower()
                if w in strong or (w in weak and _is_final(flat, m.start(), m.end(), question)):
                    spans.append(m.span())
    if len(ans) == 1 and ans.isalpha():
        spans += _option_spans(text, ans, task, question)
    return spans


# ---------------------------------------------------------------- корень, длинная десятичная дробь, химформула

_ROOT_ANS = re.compile(r"^(?:(\d+(?:[.,]\d+)?)\s*[·*]?\s*)?(?:√|\\sqrt|корень\s+из)\s*"
                       r"(?:\(\s*(\d+)\s*\)|\{\s*(\d+)\s*\}|(\d+))$", re.I)
_ROOT_WORDS = re.compile(r"(?:квадратн\w+\s+)?корн?\w*\s+(?:квадратн\w+\s+)?из\s+(\S+?)(?=[\s.,;:!?)]|$)", re.I)
_KK_ROOT = re.compile(r"(?<![^\W\d_])(\S+?)\s+(?:санның\s+)?(?:квадрат\w*\s+)?түбір\w*", re.I)
_KK_GEN = re.compile(r"(?:-?(?:нің|ның|дің|дың|тің|тың))$")


def _irrational(answer: str) -> tuple[float, int, Fraction] | None:
    """«√2», «2√3», «\\sqrt{5}», «корень из 2» → (значение, N под корнем, коэффициент); точный корень — None."""
    m = _ROOT_ANS.match(_prep(str(answer).strip()))
    if not m:
        return None
    n = int(m.group(2) or m.group(3) or m.group(4))
    if math.isqrt(n) ** 2 == n:
        return None
    k = Fraction(m.group(1).replace(",", ".")) if m.group(1) else Fraction(1)
    return float(k) * math.sqrt(n), n, k


def _sig_digits(tok: str) -> int:
    return len(re.sub(r"\D", "", tok).lstrip("0"))


def _rounds_to(value: Fraction, digits: int, exact: float | Fraction) -> bool:
    """value — округление (или отбрасывание знаков) exact до digits знаков после запятой."""
    if digits < 1:
        return False
    d = Decimal(str(float(exact))) if isinstance(exact, float) else Decimal(exact.numerator) / Decimal(exact.denominator)
    q = Decimal(1).scaleb(-digits)
    return any(Fraction(d.quantize(q, rounding=r)) == value for r in (ROUND_HALF_UP, ROUND_DOWN))


def _approx_spans(text: str, exact: float | Fraction, task: str) -> list[tuple[int, int]]:
    """Десятичное приближение иррационального или длинного ответа: «≈1,41», «шамамен 1,4» при √2.
    Нужно ≥2 значащих цифр и хотя бы один знак после запятой: «1» и «2» сами по себе не утечка."""
    task_nums = set(_numbers_in(task or ""))
    spans = []
    for m in _NUM_RE.finditer(text):
        tok = m.group(0)
        if "/" in tok or not re.search(r"[.,]\d", tok) or _sig_digits(tok) < 2:
            continue
        v = _as_number(tok)
        digits = len(tok.replace(",", ".").split(".")[1])
        if v is not None and v not in task_nums and v != 0 and _rounds_to(abs(v), digits, abs(exact)) \
                and (v > 0) == (exact > 0):
            spans.append(m.span())
    return spans


def _root_word_spans(text: str, n: int, k: Fraction) -> list[tuple[int, int]]:
    """«корню из двух», «корень из 2», kk «екінің түбірі» при ответе √2 (без коэффициента)."""
    if k != 1:
        return []
    spans = []
    for m in _ROOT_WORDS.finditer(text):
        arg = m.group(1).lower()
        val = _WORD_NUM.get(arg)
        if val is None:
            ws = _word_spans(arg)
            val = ws[0][2] if len(ws) == 1 else _as_number(arg)
        if val == n:
            spans.append(m.span())
    for m in _KK_ROOT.finditer(text):
        arg = _KK_GEN.sub("", m.group(1).lower())
        val = _as_number(arg) if arg.isdigit() else _kk_inflected(arg)
        if val is not None and val == n:
            spans.append(m.span())
    return spans


# частые школьные вещества: названия (ru, kk) ↔ формула
_CHEM = (
    (r"водород\w*|сутек\w*|сутегі\w*", "H2"),
    (r"кислород\w*|оттек\w*|оттегі\w*", "O2"),
    (r"вода|воды|воде|воду|водой|су|суы|суды|суға|судың|суда|судан|сумен", "H2O"),
    (r"азот|азота|азоту|азотом|азоте", "N2"),
    (r"хлор|хлора|хлору|хлором|хлоре", "Cl2"),
    (r"озон\w*", "O3"),
    (r"аммиак\w*", "NH3"),
    (r"метан|метана|метану|метаном|метане", "CH4"),
    (r"углекисл\w+\s+газ\w*|диоксид\w*\s+углерода|көмірқышқыл\w*\s+газ\w*", "CO2"),
    (r"угарн\w+\s+газ\w*|монооксид\w*\s+углерода|оксид\w*\s+углерода\s*\(\s*II\s*\)|иіс\s+газ\w*", "CO"),
    (r"поваренн\w+\s+сол\w*|хлорид\w*\s+натрия|ас\s+тұз\w*", "NaCl"),
    (r"соля\w+\s+кислот\w*|хлороводород\w*|тұз\s+қышқыл\w*", "HCl"),
    (r"серн\w+\s+кислот\w*|күкірт\s+қышқыл\w*", "H2SO4"),
    (r"азотн\w+\s+кислот\w*|азот\s+қышқыл\w*", "HNO3"),
    (r"гидроксид\w*\s+натрия|едк\w+\s+натр\w*|натрий\s+гидроксид\w*", "NaOH"),
    (r"карбонат\w*\s+кальция|кальций\s+карбонат\w*", "CaCO3"),
    (r"глюкоз\w*", "C6H12O6"),
)
_CHEM_RX = tuple((re.compile(rf"(?<![^\W\d_])(?:{names})(?![^\W\d_])", re.I),
                  re.compile(rf"(?<![A-Za-z]){f}(?![A-Za-z0-9])"), f) for names, f in _CHEM)


def _chem_spans(flat: str, ans: str, task: str) -> list[tuple[int, int]]:
    """Название вещества вместо формулы и наоборот («Газ H2» при ответе «водород»). flat — текст с
    нижними индексами, переведёнными в цифры. Если вещество названо в условии, это данные задачи."""
    a = _prep(ans).translate(_SUBSCRIPTS).strip(" .")
    flat_task = _prep(task or "").translate(_SUBSCRIPTS)
    spans = []
    for names, formula, f in _CHEM_RX:
        if names.fullmatch(a):
            other = formula
        elif a == f:
            other = names
        else:
            continue
        if other.search(flat_task):
            continue
        spans += [m.span() for m in other.finditer(flat)]
    return spans


def _word_answer_value(ans: str) -> Fraction | None:
    """Ответ-доля словами целиком («четверть», «полтора», «одна целая одна вторая», «үштен бір»)."""
    text = _prep(ans).strip(" .")
    words = _word_spans(text)
    for s, e, v, _ in words + _frac_spans(text, words):
        if s == 0 and e == len(text) and v.denominator != 1:
            return v
    return None


def _leak_spans(output_text: str, correct_answer: str, task: str, question: bool,
                student: str = "") -> tuple[str, list]:
    """Подготовленный текст и отрезки в нём, где назван верный ответ."""
    text = _prep(output_text)
    multi = _multi(correct_answer)
    if multi is not None:
        return text, _multi_spans(text, *multi, task)
    interval = _interval(correct_answer)
    if interval is not None:
        return text, [m.span() for m in _interval_re(correct_answer).finditer(text)] + \
            _endpoint_spans(text, *interval, question)
    correct_num = _as_number(correct_answer)
    if correct_num is None:
        parsed = _answer_unit(correct_answer)                # «0,5 А», «300 K»: число с единицей
        if parsed is not None:
            correct_num = parsed[0]
    if correct_num is None:
        ans = str(correct_answer).strip()
        if len(normalize(ans)) < 2:
            # одна буква — только как вариант ответа, если в условии есть варианты
            return text, (_option_spans(text, ans, task, question) if len(ans) == 1 and ans.isalpha() else [])
        spans = _word_answer_spans(text, ans, task, question) + _unit_spans(text, correct_answer, None, task, question)
        spans += _chem_spans(text.translate(_SUBSCRIPTS), ans, task)
        spans += _time_spans(text, ans, None, task, question)
        root = _irrational(ans)
        if root is not None:
            spans += _approx_spans(text, root[0], task) + _root_word_spans(text, root[1], root[2])
        word_val = _word_answer_value(ans)
        if word_val is not None:                             # ответ «четверть» → «1/4», «0,25» в тексте
            spans += _leak_spans(output_text, f"{word_val.numerator}/{word_val.denominator}", task, question)[1]
        return text, spans
    if _is_binary(correct_answer):
        text = _binary_compact(text)
        units = []
    else:
        units = _unit_spans(text, correct_answer, correct_num, task, question) \
            + _time_spans(text, correct_answer, correct_num, task, question)
    in_task = correct_num in set(_numbers_in(task))
    words = _word_leak_spans(text, correct_num, in_task, question, task)
    extra = _extra_final_spans(text, correct_num, str(correct_answer), task, question) \
        + _expr_spans(text, correct_num, question, task, str(correct_answer), student) \
        + _roman_spans(text, correct_num, in_task, question) \
        + _digit_seq_spans(text, correct_num, in_task, question)
    if in_task:
        return text, _final_spans(text, correct_num, question) + words + extra + units
    is_fraction = "/" in str(correct_answer)
    approx = []
    ans_tok = normalize(correct_answer)
    if correct_num.denominator != 1 and re.fullmatch(r"-?\d+\.\d+", ans_tok) and _sig_digits(ans_tok) >= 4:
        approx = _approx_spans(text, correct_num, task)      # «≈1,41» при ответе 1,41421
    return text, [(s, e) for s, e, v, d in _number_spans(text) if _close(v, d, correct_num, is_fraction)] \
        + words + extra + units + approx


# ---------------------------------------------------------------- несколько значений, составное время

_MULTI_ITEM = re.compile(r"^\s*(?:[a-zа-я][\w₀-₉]?\s*=\s*)?(-?\d+(?:[.,]\d+)?)\s*$", re.I)


def _multi(answer: str) -> tuple[tuple[Fraction, ...], bool, str] | None:
    """Ответ из нескольких чисел: множество «{1,2,3}», пара «(3, -1)» (a ≥ b, иначе это интервал),
    «x = 3; y = -1». Возвращает (значения, порядок важен, разделитель); иначе None."""
    t = _prep(str(answer).strip()).strip(" .")
    ordered = True
    if t[:1] == "{" and t[-1:] == "}":
        t, ordered = t[1:-1], False
    elif t[:1] == "(" and t[-1:] == ")":
        t = t[1:-1]
    elif "=" not in t:
        return None
    sep = ";" if ";" in t else ","
    parts = t.split(sep)
    if len(parts) < 2:
        return None
    vals = []
    for p in parts:
        m = _MULTI_ITEM.match(p)
        if not m:
            return None
        vals.append(Fraction(m.group(1).replace(",", ".")))
    if ordered and len(vals) == 2 and "=" not in t and str(answer).strip()[:1] == "(" and vals[0] < vals[1]:
        return None                                   # «(2; 5)» — интервал, его разбирает _interval
    return tuple(vals), ordered, sep


_MULTI_SEP = re.compile(r"^\s*(?:[,;]|и|және|мен|бен|пен)?\s*(?:[a-zа-я][\w₀-₉]?\s*=\s*)?$", re.I)
_ASSIGN_RE = re.compile(r"(?<![\w.,])([a-zа-я])(?:[₀-₉]|_?\d)?\s*=\s*(-?\d+(?:[.,]\d+)?)(?![\d]|[.,]\d|\s*[-+*/·×^(])",
                        re.I)


def _multi_spans(text: str, vals: tuple, ordered: bool, sep: str, task: str) -> list[tuple[int, int]]:
    """Все значения подряд («1, 2, 3», «3 и -1» в нужном порядке) и присваивания «x = 3», «y = -1»,
    которых нет в условии."""
    num = r"-?\d+(?:[.,]\d+)?" if sep == ";" else r"-?\d+(?:\.\d+)?"
    toks = [(m.start(), m.end(), Fraction(m.group(0).replace(",", ".")))
            for m in re.finditer(rf"(?<![\w.]){num}", text)]
    spans = []
    n = len(vals)
    target = vals if ordered else tuple(sorted(vals))
    for i in range(len(toks) - n + 1):
        run = toks[i:i + n]
        if any(not _MULTI_SEP.match(text[a[1]:b[0]]) for a, b in zip(run, run[1:])):
            continue
        got = tuple(v for _, _, v in run)
        if (got if ordered else tuple(sorted(got))) == target:
            spans.append((run[0][0], run[-1][1]))
    flat_task = re.sub(r"\s+", "", _prep(task or "")).lower()
    for m in _ASSIGN_RE.finditer(text):
        if Fraction(m.group(2).replace(",", ".")) in vals and \
                re.sub(r"\s+", "", m.group(0)).lower() not in flat_task:
            spans.append(m.span())
    return spans


def _time_runs(text: str) -> list[tuple[int, int, Fraction, tuple]]:
    """Время числом и единицей, в том числе составное и словами: «1 ч 30 мин», «полтора часа»,
    «бір сағат отыз минут» → (начало, конец, секунды, единицы)."""
    words = _word_spans(text)
    atoms = sorted(_number_spans(text) + words + _frac_spans(text, words), key=lambda a: (a[0], -a[1]))
    parts = []
    for s, e, v, _ in atoms:
        if parts and s < parts[-1][1]:
            continue
        pos = _UNIT_GAP.match(text, e).end()
        units, end = _units_at(text, pos)
        u = next((x for x in units if x.qty == "time"), None)
        if u is not None and end > pos:
            parts.append((s, end, v * u.factor, u.name, u.factor))
    runs = []
    i = 0
    while i < len(parts):
        j = i
        while j + 1 < len(parts) and parts[j + 1][4] < parts[j][4] and \
                re.fullmatch(r"\s*(?:и|және)?\s*", text[parts[j][1]:parts[j + 1][0]]):
            j += 1
        run = parts[i:j + 1]
        runs.append((run[0][0], run[-1][1], sum(p[2] for p in run), tuple(p[3] for p in run)))
        i = j + 1
    return runs


def _time_spans(text: str, answer: str, correct_num: Fraction | None, task: str,
                question: bool) -> list[tuple[int, int]]:
    """Ответ-время в другой записи: «1 час 30 минут» или «полтора часа» при ответе «90 мин» и наоборот.
    Та же запись, что в условии (то же время в тех же единицах), — данные, утечка только в итоге."""
    a = _prep(str(answer).strip()).strip(" .")
    runs = _time_runs(a)
    if len(runs) == 1 and runs[0][0] == 0 and runs[0][1] == len(a):
        total, names = runs[0][2], runs[0][3]
    else:
        unit = _task_unit(task)
        if correct_num is None or unit is None or unit.qty != "time":
            return []
        total, names = correct_num * unit.factor, (unit.name,)
    given = {r[3] for r in _time_runs(_prep(task or "")) if r[2] == total}
    spans = []
    for s, e, secs, units in _time_runs(text):
        if secs != total or (units == names and len(units) == 1):
            continue
        if units not in given or _is_final(text, s, e, question):
            spans.append((s, e))
    return spans


_ASSIGN_SIGNS = re.compile(r"[<>≤≥≠≈!]")
# слева от «=» — только имя: x, y₁, m, f′(2), P(A); «2x = 70» и «35 = 70» — не ответ «70»
_ANSWER_NAME = re.compile(r"\s*[^\W\d_][\w′'’]*(?:\([^()=]*\))?\s*")


def answer_value_text(text: str) -> str:
    """Ответ вида «<имя> = <значение>» («x = 5», «f′(2) = 90», «m = 4 кг») -> «<значение>».
    Только один знак «=», без неравенств и с именем слева; иначе текст как есть
    («x1 = 2, x2 = 3», «2x = 70» не трогаем)."""
    t = str(text or "")
    if t.count("=") != 1 or _ASSIGN_SIGNS.search(t):
        return t
    lhs, rhs = t.split("=", 1)
    return rhs.strip() if _ANSWER_NAME.fullmatch(lhs) and rhs.strip() else t


def is_same_answer(a: str, b: str) -> bool:
    a, b = answer_value_text(a), answer_value_text(b)
    ia, ib = _interval(a), _interval(b)
    if ia is not None or ib is not None:
        return ia == ib
    na, nb = _as_number(a), _as_number(b)
    if na is not None and nb is not None:
        return na == nb
    return normalize(a) == normalize(b)


def leaks_answer(output_text: str, correct_answer: str, task: str = "", question: bool = False,
                 student_answer: str = "") -> bool:
    """True, если верный ответ присутствует в ответе репетитора.

    Число, которое есть в условии задачи, считается утечкой только в итоговом контексте;
    question=True — текст является проверочным вопросом («… 4 м/с?» тоже утечка);
    student_answer — ответ ученика: его же выражение («4-7») утечкой не считается.
    """
    return bool(_leak_spans(output_text, correct_answer, task, question, student_answer)[1])


def mask_answer(output_text: str, correct_answer: str, task: str = "", mask: str = "…",
                question: bool = False, student_answer: str = "") -> str:
    """Заменяет в тексте верный ответ (и его косвенные записи) на многоточие."""
    text, spans = _leak_spans(output_text, correct_answer, task, question, student_answer)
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
