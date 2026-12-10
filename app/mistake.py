"""Тип ошибки ученика по числам: детерминированно, без модели.

detect(task, correct, student, subject, language) -> Mistake | None. Тип называется только тогда,
когда числа объясняют ошибку однозначно; при сомнении (ответ не число, подходят два разных
объяснения, совпадение может быть случайным) — None.

Типы (kind):
  unit_mismatch   ответ равен верному после перевода в другую единицу той же величины
                  (не те единицы или ответ не переведён в единицы, которых требует условие);
  unit_scale      ответ отличается в 10^k раз (k = 1…6), в условии или ответе есть единицы;
  order           то же без единиц: ошибка в положении запятой или степени;
  sign            противоположный знак;
  inverse         обратная величина: перепутаны числитель и знаменатель;
  area_perimeter  площадь вместо периметра или наоборот (прямоугольник, квадрат, треугольник);
  operation       ответ — сумма, разность, произведение или частное двух чисел условия,
                  а верный ответ — другое действие с теми же числами;
  rounding        ответ отличается от верного только округлением.

texts(m, lang) — диагноз и первый шаг подсказки для типа (ru/kk, на «ты», без чисел);
mentions(m, text) — диагноз уже говорит об этом типе ошибки (ключевые слова ru/kk).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

from app.leak import (
    _SENT_RE,
    _answer_unit,
    _as_number,
    _equivalents,
    _number_spans,
    _prep,
    _task_unit,
    _units_at,
    _UNIT_GAP,
    normalize,
)

# уверенность, начиная с которой тип считается надёжным (замена диагноза в Tutor.answer)
HIGH = 0.8

# Типы, отключённые по замеру на data/check.csv, train.csv, eval/*.csv (точность срабатываний
# ниже 90 % по error_type и ref_diagnosis): detect их не выдаёт.
#   rounding — 0 из 27: «0,08» при «0,082» чаще другая ошибка (линейное убывание вместо экспоненты),
#              «3,3» при «3» — pH двухосновной кислоты;
#   order    — 3 из 11: «10» при «100» в Kc — степень, «0,031» при «0,312» — пропущенный множитель C(5,3).
DISABLED: frozenset[str] = frozenset({"rounding", "order"})


@dataclass(frozen=True)
class Mistake:
    kind: str
    confidence: float
    detail: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def high(self) -> bool:
        return self.confidence >= HIGH


# ---------------------------------------------------------------- числа ответа и условия

# число в начале ответа и короткий хвост-единица без цифр: «26 см²», «7,67 км/ч», «12 %»
_LEAD_NUM = re.compile(r"^\s*(-?\d+(?:\.\d+)?(?:\s*/\s*\d+)?)\s*([^\d=<>;()\[\]]{0,14})$")


def _unit_like(tail: str) -> bool:
    """Хвост после числа похож на единицу («см²», «км/ч», «°», «%»), а не на переменную («x», «a+b»)."""
    if not tail:
        return True
    if re.search(r"[+\-*·×^=]", tail):
        return False
    return len(re.findall(r"[^\W\d_]", tail)) >= 2 or tail[0] in "°%мснгтлч"


def _value(text: str) -> tuple[Fraction, int | None] | None:
    """Число ответа и число знаков после запятой (None — обыкновенная дробь или точная запись).
    «26 см²» тоже число: хвост-единица без цифр отбрасывается. Выражение, интервал, текст — None."""
    t = normalize(text)
    if not t:
        return None
    v = _as_number(t)
    m = _LEAD_NUM.match(t)
    if v is None:
        if not m or not _unit_like(m.group(2).strip()):
            return None
        try:
            num = m.group(1).replace(" ", "")
            v = Fraction(Fraction(num.split("/")[0]), Fraction(num.split("/")[1])) if "/" in num \
                else Fraction(num)
        except (ValueError, ZeroDivisionError):
            return None
    if m is None:
        return v, None
    tok = m.group(1)
    if "/" in tok:
        return v, None
    return v, len(tok.split(".")[1]) if "." in tok else 0


def task_numbers(task: str, limit: int = 12) -> list[Fraction]:
    """Числа условия по порядку: без вложенных записей (10^3 — одно число), без индексов
    и показателей при буквах (H2SO4, м^2, x2)."""
    text = normalize(task)
    spans = _number_spans(text)
    out: list[tuple[int, Fraction]] = []
    for s, e, v, _ in spans:
        if any(s2 <= s and e <= e2 and (e2 - s2) > (e - s) for s2, e2, _, _ in spans):
            continue
        prev = text[s - 1] if s > 0 else ""
        if prev and (prev.isalpha() or prev in "^_"):
            continue
        if any(p == s for p, _ in out):
            continue
        out.append((s, v))
        if len(out) > limit:
            break
    return [v for _, v in sorted(out, key=lambda x: x[0])]


def _near(value: Fraction, target: Fraction, digits: int | None, rel: Fraction = Fraction(1, 50)) -> bool:
    """value — округлённая запись target: точно, либо в пределах половины последнего разряда
    value и не дальше rel относительно (по умолчанию 2 %)."""
    if value == target:
        return True
    if target == 0 or digits is None:
        return False
    diff = abs(value - target)
    return diff <= Fraction(1, 2) * Fraction(1, 10 ** digits) + Fraction(1, 10 ** 12) \
        and diff / abs(target) <= rel


def _sig_digits(value: Fraction, digits: int | None) -> int:
    """Значащие цифры десятичной записи (без нулей в начале и в конце)."""
    if digits is None:
        return 3
    return len(str(round(abs(value) * 10 ** digits)).strip("0")) or 1


# ---------------------------------------------------------------- единицы

def _pow10(x: Fraction) -> int | None:
    """Показатель m, если x = 10^m (m ≠ 0), иначе None."""
    for m in range(1, 13):
        if x == Fraction(10) ** m:
            return m
        if x == Fraction(1, 10 ** m):
            return -m
    return None


def _prefix_powers(task: str, correct: str) -> set[int]:
    """Порядки 10^k, на которые можно ошибиться при переводе единиц этой задачи: приставки единиц
    в условии и в ответе относительно основной единицы (кОм — 3, мА — 3, г — 3 от кг, см — 2)
    и разница между двумя единицами одной величины (км и м — 3, см и мм — 1)."""
    units = []
    au = _answer_qty_unit(task, correct)
    if au is not None:
        units.append(au[1])
    text = _prep(task)
    for _, e, _, _ in _number_spans(text):
        found, _ = _units_at(text, _UNIT_GAP.match(text, e).end())
        units.extend(found[:1])
    out = set()
    for u in units:
        m = _pow10(u.factor)
        if m:
            out.add(abs(m))
        for v in units:
            if v.qty == u.qty and v.name != u.name:
                m = _pow10(u.factor / v.factor)
                if m:
                    out.add(abs(m))
    return out


def _answer_qty_unit(task: str, correct: str):
    """(значение верного ответа, его единица): из самого ответа или из условия («Ответ … в м/с»)."""
    au = _answer_unit(correct)
    if au is not None:
        return au
    tu = _task_unit(task)
    if tu is None:
        return None
    v = _value(correct)
    return (v[0], tu) if v is not None else None


def _unit_mismatch(task: str, correct: str, student: str, sv: Fraction, sd: int | None) -> bool:
    """Ответ ученика равен верному, переведённому в другую единицу той же величины."""
    cu = _answer_qty_unit(task, correct)
    if cu is None:
        return False
    cval, unit = cu
    su = _answer_unit(student)
    for u, val in _equivalents(cval, unit):
        if su is not None and su[1].name != u.name:
            continue
        if _near(sv, val, sd, rel=Fraction(1, 100)):
            return True
    return False


# ---------------------------------------------------------------- действия с числами условия

_OPS = ("add", "sub", "mul", "div")


def _op_values(a: Fraction, b: Fraction) -> dict[str, list[Fraction]]:
    out = {"add": [a + b], "sub": [a - b, b - a], "mul": [a * b], "div": []}
    if b:
        out["div"].append(a / b)
    if a:
        out["div"].append(b / a)
    return out


def _ops_matching(value: Fraction, digits: int | None, a: Fraction, b: Fraction) -> set[str]:
    return {op for op, vals in _op_values(a, b).items() if any(_near(value, v, digits) for v in vals)}


def _operation(nums: list[Fraction], cv, cd, sv, sd) -> dict | None:
    """Ученик выполнил с двумя числами условия одно действие, а верный ответ — другое действие
    с теми же числами. Подходят разные действия — None.
    Только условие ровно с двумя числами и ответ ученика не 0/±1: при трёх и больше числах
    совпадения случайны (замер на data/train.csv и data/synth: «sin 3x / 2x» -> 1 = 3 − 2,
    массивы, обратная польская запись, ЭДС с двумя сопротивлениями)."""
    if len(nums) != 2 or sv in (0, 1, -1):
        return None
    found = set()
    for i in range(len(nums)):
        for j in range(i + 1, len(nums)):
            a, b = nums[i], nums[j]
            if a in (0, 1, -1) or b in (0, 1, -1) or a == b:
                continue
            s_ops, c_ops = _ops_matching(sv, sd, a, b), _ops_matching(cv, cd, a, b)
            if len(s_ops) == 1 and len(c_ops) == 1 and s_ops != c_ops:
                found.add((next(iter(s_ops)), next(iter(c_ops))))
    if len(found) != 1:
        return None
    s_op, c_op = found.pop()
    return {"student_op": s_op, "correct_op": c_op}


# ---------------------------------------------------------------- площадь и периметр

_AREA = re.compile(r"площад|аудан", re.I)
_PERIM = re.compile(r"периметр", re.I)
_SHAPES = {
    "rectangle": re.compile(r"прямоугольник(?!\w*\s+треугольник)|тіктөртбұрыш", re.I),
    # «квадрат» (ru и kk формы); «квадратное уравнение» не попадает, остальное отсекает проверка,
    # что верный ответ равен площади или периметру по числам условия
    "square": re.compile(r"\bквадрат(?:а|у|ом|е|тың|қа|ты|та|тан)?\b|шаршы", re.I),
    "triangle": re.compile(r"треугольник|үшбұрыш", re.I),
}
_ASK = re.compile(r"найд|вычисл|определ|чему|какова|каков|сколько|табың|тап|есепте|анықта|қанша|неше", re.I)


def _asked_measure(task: str) -> str | None:
    """Что спрашивают: area или perimeter (по предложению с вопросом, иначе по всему условию)."""
    sents = [m.group(0) for m in _SENT_RE.finditer(_prep(task))]
    for group in ([s for s in sents if _ASK.search(s)], sents):
        a = any(_AREA.search(s) for s in group)
        p = any(_PERIM.search(s) for s in group)
        if a != p:
            return "area" if a else "perimeter"
        if a and p:
            return None
    return None


def _heron(a: Fraction, b: Fraction, c: Fraction) -> Fraction | None:
    s = (a + b + c) / 2
    sq = s * (s - a) * (s - b) * (s - c)
    if sq <= 0:
        return None
    return Fraction(float(sq) ** 0.5)


def _area_perimeter(task: str, nums: list[Fraction], cv, cd, sv, sd) -> dict | None:
    asked = _asked_measure(task)
    if asked is None:
        return None
    shapes = [k for k, rx in _SHAPES.items() if rx.search(task)]
    if len(shapes) != 1:
        return None
    shape = shapes[0]
    if shape == "rectangle" and len(nums) == 2:
        a, b = nums
        area, perim = a * b, 2 * (a + b)
    elif shape == "square" and len(nums) == 1:
        a = nums[0]
        area, perim = a * a, 4 * a
    elif shape == "triangle" and len(nums) == 3:
        area, perim = _heron(*nums), sum(nums)
        if area is None:
            return None
    else:
        return None
    if area == perim or min(area, perim) <= 0:
        return None
    want, other = (area, perim) if asked == "area" else (perim, area)
    if _near(cv, want, cd, rel=Fraction(1, 200)) and _near(sv, other, sd, rel=Fraction(1, 200)):
        return {"asked": asked, "shape": shape}
    return None


# ---------------------------------------------------------------- округление

_ROUND_WORDS = re.compile(r"округл|дөңгелект", re.I)


def _rounding(task: str, cv, cd, sv, sd) -> float:
    """Уверенность, что ответ отличается только округлением (0 — нет)."""
    if cd is None or sd is None or sv == 0 or cv == 0 or (sv > 0) != (cv > 0):
        return 0.0
    diff = abs(sv - cv)
    if diff / abs(cv) > Fraction(1, 10):
        return 0.0
    eps = Fraction(1, 10 ** 12)
    if sd < cd and diff <= Fraction(1, 2) / 10 ** sd + eps:
        return 0.9          # ученик округлил грубее, чем нужно
    if sd > cd and diff <= Fraction(1, 2) / 10 ** cd + eps:
        return 0.9          # ученик не округлил до нужного разряда
    if sd == cd and diff == Fraction(1, 10 ** sd) and _ROUND_WORDS.search(task):
        return 0.6          # отличие на единицу последнего разряда: округлил не по правилу
    return 0.0


# ---------------------------------------------------------------- главное

# группы согласованных объяснений: внутри группы берётся первое по порядку,
# объяснения из разных групп — противоречие, тогда None
_GROUPS = {"unit_mismatch": "scale", "unit_scale": "scale", "order": "scale",
           "area_perimeter": "op", "operation": "op",
           "sign": "sign", "inverse": "inverse", "rounding": "rounding"}
_PRIORITY = ("unit_mismatch", "unit_scale", "order", "area_perimeter", "operation",
             "sign", "inverse", "rounding")


def _student_right(task, correct, student, subject, language) -> bool:
    from app.tutor import student_is_right  # tutor импортирует этот модуль лениво
    return student_is_right({"task": task, "correct_answer": correct, "student_answer": student,
                             "subject": subject, "language": language})


def detect(task: str, correct: str, student: str, subject: str = "", language: str = "ru") -> Mistake | None:
    """Тип ошибки ученика по числам ответа и условия; None — ученик прав, ответы не числа
    или объяснение неоднозначно."""
    task, correct, student = str(task or ""), str(correct or ""), str(student or "")
    if not student.strip() or not correct.strip():
        return None
    if _student_right(task, correct, student, subject, language):
        return None
    c, s = _value(correct), _value(student)
    if c is None or s is None:
        return None
    (cv, cd), (sv, sd) = c, s
    if cv == sv:
        return None
    found: dict[str, Mistake] = {}

    if _unit_mismatch(task, correct, student, sv, sd):
        found["unit_mismatch"] = Mistake("unit_mismatch", 0.95)

    if cv and sv and (sv > 0) == (cv > 0):
        powers = None
        for k in range(1, 7):
            for f in (Fraction(10) ** k, Fraction(1, 10 ** k)):
                if _near(sv, cv * f, sd, rel=Fraction(1, 20)):
                    powers = _prefix_powers(task, correct) if powers is None else powers
                    if k in powers:
                        # такой же порядок есть у приставки единицы в задаче: ошибка перевода единиц
                        found["unit_scale"] = Mistake("unit_scale", 0.9, {"power": k})
                    elif _near(sv, cv * f, sd, rel=Fraction(1, 100)):
                        conf = 0.85 if _sig_digits(cv, cd) >= 2 else 0.6
                        found["order"] = Mistake("order", conf, {"power": k})

    # ±1 — частый ответ, и «1 вместо −1» по замеру чаще другая ошибка (вершина параболы, свободный член)
    if cv and abs(cv) != 1 and _near(sv, -cv, sd, rel=Fraction(1, 1000)):
        found["sign"] = Mistake("sign", 0.95)

    nums = task_numbers(task)
    if cv and sv and (sv > 0) == (cv > 0) and not Fraction(2, 3) <= abs(cv) <= Fraction(3, 2):
        if _near(sv, 1 / cv, sd, rel=Fraction(1, 50)):
            # при единице в условии a·1 и 1/a неотличимы от деления «наоборот»: уверенность ниже
            found["inverse"] = Mistake("inverse", 0.6 if 1 in nums else 0.9)

    ap = _area_perimeter(task, nums, cv, cd, sv, sd)
    if ap:
        found["area_perimeter"] = Mistake("area_perimeter", 0.95, ap)
    op = _operation(nums, cv, cd, sv, sd)
    if op:
        found["operation"] = Mistake("operation", 0.85, op)

    r = _rounding(task, cv, cd, sv, sd)
    if r:
        found["rounding"] = Mistake("rounding", r)

    # противоречие считается и с отключёнными типами: два объяснения — уже сомнение
    if len({_GROUPS[k] for k in found}) > 1:
        return None
    found = {k: v for k, v in found.items() if k not in DISABLED}
    for kind in _PRIORITY:
        if kind in found:
            return found[kind]
    return None


# ---------------------------------------------------------------- тексты

_OP_DID = {
    "ru": {"add": "сложил", "sub": "вычел", "mul": "перемножил", "div": "разделил"},
    "kk": {"add": "қостың", "sub": "азайттың", "mul": "көбейттің", "div": "бөлдің"},
}

TEMPLATES = {
    "unit_mismatch": {
        "ru": ("Похоже, ошибка в единицах измерения: величины или ответ не переведены в те единицы, "
               "которые нужны по условию.",
               "Выпиши единицы каждой величины и проверь, в каких единицах условие просит ответ; "
               "переведи всё, что не совпадает"),
        "kk": ("Өлшем бірліктерінде қате бар сияқты: шамалар немесе жауап шартта талап етілген бірлікке "
               "аударылмаған.",
               "Әр шаманың бірлігін жазып, жауапты қандай бірлікпен беру керегін шарттан қара; "
               "сәйкес келмейтін шамаларды аудар"),
    },
    "unit_scale": {
        "ru": ("Похоже, ошибка в переводе единиц измерения: из-за неё ответ получился не того порядка.",
               "Выпиши все величины из условия и переведи их в одни единицы, например в СИ, "
               "до подстановки в формулу"),
        "kk": ("Өлшем бірліктерін аударғанда қате кеткен сияқты: сондықтан жауабың бірнеше есе үлкен "
               "не кіші шықты.",
               "Шарттағы барлық шамаларды жазып, формулаға қоймас бұрын оларды бір бірлікке, "
               "мысалы ХБЖ-ға келтір"),
    },
    "order": {
        "ru": ("Ответ отличается от верного на несколько порядков: проверь положение запятой "
               "и показатель степени.",
               "Оцени ответ прикидкой: округли числа условия и посчитай, какого порядка должен быть результат"),
        "kk": ("Жауабың тым үлкен не тым кіші шықты: үтірдің орнын және дәреже көрсеткішін тексер.",
               "Жауапты шамамен бағала: шарттағы сандарды дөңгелектеп, нәтиже шамамен қанша "
               "болуы керегін есептеп көр"),
    },
    "sign": {
        "ru": ("Знак ответа получился противоположным: проверь, где мог потеряться или появиться минус.",
               "Пройди решение по шагам и следи за знаком на каждом: при переносе слагаемых, "
               "раскрытии скобок и вычитании"),
        "kk": ("Жауабыңның таңбасы қарама-қарсы шықты: минус қай жерде жоғалуы немесе пайда болуы "
               "мүмкін екенін тексер.",
               "Шешіміңді қадамдап қайта қарап шық, әр қадамда таңбаны бақыла: қосылғышты теңдеудің "
               "екінші жағына көшіргенде, "
               "жақшаны ашқанда және азайтқанда"),
    },
    "inverse": {
        "ru": ("Похоже, ты перепутал числитель и знаменатель: разделил величины в обратном порядке.",
               "Запиши формулу и проверь, какая величина стоит в числителе, а какая — в знаменателе"),
        "kk": ("Алым мен бөлімді шатастырған сияқтысың: шамаларды кері ретпен бөлдің.",
               "Формуланы жазып, алымда қай шама, бөлімде қай шама тұрғанын тексер"),
    },
    "area_perimeter": {
        "ru": {"area": "Похоже, ты нашёл периметр, а в задаче спрашивают площадь.",
               "perimeter": "Похоже, ты нашёл площадь, а в задаче спрашивают периметр.",
               "step": "Вспомни, чем площадь отличается от периметра: периметр — это длина границы фигуры, "
                       "а площадь — место, которое она занимает"},
        "kk": {"area": "Сен периметрді тапқан сияқтысың, ал есепте аудан сұралған.",
               "perimeter": "Сен ауданды тапқан сияқтысың, ал есепте периметр сұралған.",
               "step": "Аудан мен периметрдің айырмасын еске түсір: периметр — фигура шекарасының ұзындығы, "
                       "ал аудан — фигураның алып жатқан орны"},
    },
    "operation": {
        "ru": ("Похоже, ты {did} числа из условия, а по смыслу задачи нужно другое действие.",
               "Перечитай вопрос задачи и реши, какое действие связывает данные величины: "
               "сложение, вычитание, умножение или деление"),
        "kk": ("Сен шарттағы сандарды {did}, бірақ есептің мағынасы бойынша басқа амал керек сияқты.",
               "Есептің сұрағын қайта оқып, берілген шамаларды қандай амал байланыстыратынын анықта: "
               "қосу, азайту, көбейту немесе бөлу"),
    },
    "rounding": {
        "ru": ("Число почти совпадает с верным: ошибка в округлении. Проверь, до какого разряда "
               "и по какому правилу нужно округлить.",
               "Найди в условии, до какого разряда округлять, и округли результат по правилу: "
               "смотри на следующую цифру после этого разряда"),
        "kk": ("Нәтижең дұрыс мәнге өте жақын: қате дөңгелектеуде кеткен. Қай разрядқа дейін және қандай "
               "ережемен дөңгелектеу керегін тексер.",
               "Шарттан қай разрядқа дейін дөңгелектеу керегін тауып, нәтижені ережемен дөңгелекте: "
               "сол разрядтан кейінгі цифрға қара"),
    },
}


def texts(m: Mistake, lang: str) -> tuple[str, str]:
    """(диагноз, первый шаг) для типа ошибки; без чисел и без ответа."""
    lang = "kk" if lang == "kk" else "ru"
    t = TEMPLATES[m.kind][lang]
    if m.kind == "area_perimeter":
        return t[m.detail.get("asked", "area")], t["step"]
    diag, step = t
    if m.kind == "operation":
        diag = diag.format(did=_OP_DID[lang].get(m.detail.get("student_op"), _OP_DID[lang]["add"]))
    return diag, step


_UNIT_KEYS = (r"единиц|перевод|перевед|перевёл|перевел|\bси\b|кило|милли|санти|микро|мега|"
              r"грамм|метр|секунд|порядк|бит|байт|бірлік|аудар|хбж|ретт|реті")
KEYWORDS = {
    "unit_mismatch": _UNIT_KEYS,
    "unit_scale": _UNIT_KEYS + r"|запят|степен|үтір|дәреже",
    "order": r"порядк|запят|степен|нул|разряд|үтір|нөл|дәреже|ретт|реті|разряд|тым\s+(?:үлкен|кіші)",
    "sign": r"знак|минус|плюс|отрицат|положит|противоположн|таңба|теріс|қарама",
    "inverse": r"числител|знаменател|обратн|наоборот|перевёрн|перевернут|алым|бөлім|кері",
    "area_perimeter": r"площад|периметр|аудан",
    "operation": r"действи|сложи|сложен|сумм|умнож|произвед|вычит|вычел|разност|делени|раздели|частн|"
                 r"амал|қос|көбейт|азайт|бөл",
    "rounding": r"округл|разряд|точност|сотых|десятых|тысячных|дөңгелект|дәлдік|ондық|жүздік",
}
_KEY_RX = {k: re.compile(v, re.I) for k, v in KEYWORDS.items()}


def mentions(m: Mistake, text: str) -> bool:
    """Текст (диагноз) уже говорит об этом типе ошибки."""
    return bool(_KEY_RX[m.kind].search(str(text or "")))
