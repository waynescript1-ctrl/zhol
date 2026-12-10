"""Казахская постобработка ответа: сингармонизм падежных окончаний после чисел цифрами.

Правило (Қазақ энциклопедиясы, «Сан есімнің емлесі»; Сыздықова, §34): окончание после числа,
записанного цифрами, пишется через дефис и выбирается по чтению последнего слова числа:
3-ке (үш), 6-ға (алты), 25-ке (жиырма бес), 120-ға (жүз жиырма), 2000-ға (екі мың).

Исправляется только уже стоящее окончание другого варианта того же падежа
(«4-ге» -> «4-ке»); новые окончания не добавляются. Не трогаются: десятичные дроби,
числа с разделителем тысяч, показатели степени, числа внутри слов и обозначений,
формы с -на/-не, -нда/-нде (могут быть притяжательными), порядковые и прочие окончания.
"""

from __future__ import annotations

import re

UNITS = {0: "нөл", 1: "бір", 2: "екі", 3: "үш", 4: "төрт", 5: "бес",
         6: "алты", 7: "жеті", 8: "сегіз", 9: "тоғыз"}
TENS = {1: "он", 2: "жиырма", 3: "отыз", 4: "қырық", 5: "елу",
        6: "алпыс", 7: "жетпіс", 8: "сексен", 9: "тоқсан"}

BACK = set("аоұы")
FRONT = set("әеөүіэи")
VOWELS = BACK | FRONT
VOICELESS = set("кқпстфхцчшщ")
NASAL = set("мнң")


def last_word(number: str) -> str | None:
    """Последнее слово чтения целого числа; None, если число читать не берёмся."""
    if not number.isdigit() or (len(number) > 1 and number[0] == "0"):
        return None
    n = int(number)
    if n == 0:
        return "нөл"
    if n % 10:
        return UNITS[n % 10]
    if n % 100:
        return TENS[n % 100 // 10]
    if n % 1000:
        return "жүз"
    if n % 1_000_000:
        return "мың"
    if n % 1_000_000_000:
        return "миллион"
    return None


def _harmony(word: str) -> str:
    for ch in reversed(word):
        if ch in BACK:
            return "back"
        if ch in FRONT:
            return "front"
    return "back"


def _sound(word: str) -> str:
    ch = word[-1]
    if ch in VOWELS:
        return "vowel"
    if ch in VOICELESS:
        return "voiceless"
    if ch in NASAL:
        return "nasal"
    return "voiced"  # л р й у ж з


# падеж -> (все варианты, выбор формы по (звук, гармония))
def _dative(s, h):
    return ("қа" if h == "back" else "ке") if s == "voiceless" else ("ға" if h == "back" else "ге")


def _genitive(s, h):
    c = {"vowel": "н", "nasal": "н", "voiced": "д", "voiceless": "т"}[s]
    return c + ("ың" if h == "back" else "ің")


def _ablative(s, h):
    c = {"vowel": "д", "nasal": "н", "voiced": "д", "voiceless": "т"}[s]
    return c + ("ан" if h == "back" else "ен")


def _locative(s, h):
    return ("т" if s == "voiceless" else "д") + ("а" if h == "back" else "е")


def _accusative(s, h):
    c = {"vowel": "н", "nasal": "д", "voiced": "д", "voiceless": "т"}[s]
    return c + ("ы" if h == "back" else "і")


def _possessive3(s, h):
    return ("с" if s == "vowel" else "") + ("ы" if h == "back" else "і")


CASES = [
    ({"ға", "ге", "қа", "ке"}, _dative),
    ({"ның", "нің", "дың", "дің", "тың", "тің"}, _genitive),
    ({"нан", "нен", "дан", "ден", "тан", "тен"}, _ablative),
    ({"да", "де", "та", "те"}, _locative),
    ({"ны", "ні", "ды", "ді", "ты", "ті"}, _accusative),
    ({"сы", "сі", "ы", "і"}, _possessive3),
]

# слово «у» на конце (елу) ведёт себя как гласная в дательном, исходном и местном падежах
_U_AS_VOWEL = {_dative, _ablative, _locative}


def suffix_for(number: str, suffix: str) -> str | None:
    """Правильный вариант окончания того же падежа или None, если не берёмся."""
    word = last_word(number)
    low = suffix.lower()
    if word is None:
        return None
    for forms, rule in CASES:
        if low in forms:
            s, h = _sound(word), _harmony(word)
            if word.endswith("у") and rule in _U_AS_VOWEL:
                s = "vowel"
            right = rule(s, h)
            if suffix.isupper():
                right = right.upper()
            return right
    return None


_LETTER = r"[^\W\d_]"
_NUM_SUFFIX = re.compile(
    rf"(?<![\w.,^/_·])(?<!\d )(\d+)([-‑–])({_LETTER}+)(?!{_LETTER}|\d)")


def fix_number_suffixes(text: str) -> str:
    def repl(m: re.Match) -> str:
        right = suffix_for(m.group(1), m.group(3))
        if right is None or right.lower() == m.group(3).lower():
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}{right}"

    return _NUM_SUFFIX.sub(repl, text)


# ---------------------------------------------------------------- кальки -> норма
# Русские вставки в казахском тексте -> казахская норма. Только пары, где норма отдельным
# словом встречается в kk-эталонах data/train.csv (ref_diagnosis, ref_hints, ref_check),
# а вставка — ни разу во всех kk-полях train.csv и check.csv. Заменяется только слово целиком
# в этой форме. В комментарии: (вставка в kk-полях, норма в kk-эталонах train.csv).
CALQUES: dict[str, str] = {
    "значит": "яғни",          # 0, 32
    "то есть": "яғни",         # 0, 32
    "например": "мысалы",      # 0, 5
    "поэтому": "сондықтан",    # 0, 23
    "задача": "есеп",          # 0, 7
    "ответ": "жауап",          # 0, 7
    "шаг": "қадам",            # 0, 6
    "уравнение": "теңдеу",     # 0, 17
    "проверь": "тексер",       # 0, 50
    "скорость": "жылдамдық",   # 0, 17
    "если": "егер",            # 0, 33
    "только": "тек",           # 0, 85
    # служебные русские слова внутри казахского текста (видели в ответах модели:
    # «күш береді — это …», «өзгереді ли?»); смешение языков в поле = 0 за запись
    "центростремительное ускорение": "центрге тартқыш үдеу",
    "центростремительная сила": "центрге тартқыш күш",
    "центростремительное сила": "центрге тартқыш күш",
    "ускорение": "үдеу",
    "уравнениены": "теңдеуді",
    "тогда": "онда",
    "время": "уақыт",
    "каждая": "әр", "каждый": "әр", "каждое": "әр",
    "слабый": "әлсіз", "слабая": "әлсіз",
    "— это": "— бұл",
    "это": "бұл",
    "или": "немесе",
    "чтобы": "үшін",
    # из ответов модели на прогонах check/holdout; норма — термин kk-эталонов («реагент» там
    # свой термин, его не трогаем): (вставка в kk-полях эталонов, норма в kk-эталонах train.csv)
    "продуктар": "өнімдер",    # 0, 54 («ΔHf(өнімдер)»)
    "продуктер": "өнімдер",    # 0, 54
    "продукты": "өнімдер",     # 0, 54
    "продукт": "өнім",         # 0, 86
    "знак": "таңба",           # 0, 44
    "и": "және",               # 0, 253 («А и Б» -> «А және Б»)
}
# русская частица «ли» перед «?» → казахская «ма/ме» по гармонии предыдущего слова
_RU_LI = re.compile(r"([^\W\d_]+)\s+ли(?=\s*\?)")


def _li(m: re.Match) -> str:
    # вариант частицы по последнему звуку (жоқ па, бар ма, кең бе); не читается — ма/ме по гармонии
    right = particle_for(m.group(1))
    return m.group(1) + " " + (right or ("ме" if _harmony(m.group(1)) == "front" else "ма"))


def fix_calques(text: str) -> str:
    for bad, good in CALQUES.items():
        text = re.sub(rf"(?<!{_LETTER}){bad}(?!{_LETTER})", good, text)
        cap_bad, cap_good = bad[:1].upper() + bad[1:], good[:1].upper() + good[1:]
        text = re.sub(rf"(?<!{_LETTER}){cap_bad}(?!{_LETTER})", cap_good, text)
    return text


# Смешение алфавитов: малая модель иногда вставляет латинские буквы-двойники внутрь
# кириллических слов («ыдыrau», «Kатализатор») и иероглифы. Двойники меняем на кириллицу
# только в словах, где уже есть кириллица и все латинские буквы — двойники; иероглифы убираем.
_HOMO = str.maketrans("aceopxykmtABCEHKMOPTXY", "асеорхукмтАВСЕНКМОРТХУ")
_HOMO_SET = set("aceopxykmtABCEHKMOPTXY")
_WORD = re.compile(r"[^\W\d_]+")
_SURROGATE = re.compile(r"[\ud800-\udfff]")  # половинки эмодзи ломают кодирование ответа в UTF-8
# ANSI-последовательности (\x1b[31m) и управляющие символы из ответа модели клиенту не отдаём;
# \t, \n, \r остаются, \v и \f становятся пробелом
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])")
_CTRL_SPACE = re.compile(r"[\x0b\x0c]")
_CTRL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f]")
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯豈-﫿]+")


# арабская графика не бывает ни в ru-, ни в kk-ответе (казахский здесь только кириллицей): «құيدан»
_ARABIC = re.compile("[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]+")
# латинские двойники казахских букв (турецкая ı, шва ə): внутри слова с кириллицей -> казахская буква
_KK_LOOKALIKE = str.maketrans("ıİəƏ", "іІәӘ")
_KK_LOOKALIKE_SET = set("ıİəƏ")


# Латинская «I» в начале кириллического слова («Imпликация», F2: 71111). Это может быть и «И»,
# и казахская «І» («іздеу», «ішкі»), поэтому «И» ставим только для начал слов из kk-полей эталонов,
# синтетики и наборов проверки, где после «и» идёт согласная; ни одно из них не встречается с «і»
# (tests/test_kk_native.py). Остальные слова не трогаем.
_I_STEMS = frozenset("инвер интег импли изото импул идеал индук итера индек итеру интер".split())


def _latin_i_word(w: str) -> str | None:
    rest = w[1:]
    if w[:1] != "I" or len(w) < 5 or not any("Ѐ" <= ch <= "ӿ" for ch in rest):
        return None
    if any("a" <= ch.lower() <= "z" and ch not in _HOMO_SET for ch in rest):
        return None
    cand = "И" + rest.translate(_HOMO)
    return cand if cand[:5].lower() in _I_STEMS else None


def _fix_word(m: re.Match) -> str:
    w = m.group(0)
    fixed = _latin_i_word(w)
    if fixed is not None:
        return fixed
    if _KK_LOOKALIKE_SET & set(w) and any("Ѐ" <= ch <= "ӿ" for ch in w):
        w = w.translate(_KK_LOOKALIKE)
    latin = [ch for ch in w if "a" <= ch.lower() <= "z"]
    if (latin and len(latin) < len(w) and all(ch in _HOMO_SET for ch in latin)
            and any("Ѐ" <= ch <= "ӿ" for ch in w)):
        return w.translate(_HOMO)
    return w


def fix_scripts(text: str) -> str:
    if not text:
        return text
    text = _CTRL.sub("", _CTRL_SPACE.sub(" ", _ANSI.sub("", text)))
    text = _SURROGATE.sub("", _ARABIC.sub("", _CJK.sub("", text)))
    text = _WORD.sub(_fix_word, text)
    return re.sub(r"[ 	]{2,}", " ", text).strip()


# «меньше 1», «больше 0» перед целым числом -> «1-ден кіші», «0-ден үлкен» (так в kk-эталонах:
# «негізі 1-ден кіші»); окончание исходного падежа по чтению числа. Без числа не трогаем.
_RU_CMP = re.compile(rf"(?<!{_LETTER})([Бб]ольше|[Мм]еньше)\s+(\d+)(?![\d.,]\d|{_LETTER})")


def _cmp(m: re.Match) -> str:
    suffix = suffix_for(m.group(2), "ден")
    if suffix is None:
        return m.group(0)
    word = "үлкен" if m.group(1).lower() == "больше" else "кіші"
    return f"{m.group(2)}-{suffix} {word}"


# ---------------------------------------------------------------- казахская фонетика для частиц
KK_LETTERS = "а-яёәғқңөұүһі"
_W = rf"[{KK_LETTERS}]"

BACK_K = set("аоұыяё")
FRONT_K = set("әеөүіэи")
VOICELESS_K = set("кқпстфхцчшщ")
NASAL_K = set("мнң")
# после них сонорные/звонкие: л р й у ж з
SONOR_MA = set("лрйу")
ZH_Z = set("жз")
DEVOICED = set("бвгд")  # в заимствованиях на конце читаются глухо: «клуб па», «секундқа»


def harmony(word: str) -> str | None:
    """'back'/'front' по последней гласной; 'у' после гласной — согласный. None — гласных нет."""
    w = word.lower()
    for i in range(len(w) - 1, -1, -1):
        ch = w[i]
        if ch == "ь" and i == len(w) - 1:
            return None  # «моль», «диагональ»: в эталонах и так и так
        if ch == "и":
            return None  # и = ый/ій или заимствование (цифрды, кельвинге): не берёмся
        if ch in BACK_K:
            return "back"
        if ch in FRONT_K:
            return "front"
        if ch == "у" and i < len(w) - 1 and (i == 0 or w[i - 1] not in "аеәоөұүыі"):
            return "back"  # «секунд», «радиус»: у — гласная заимствования
    return None


# ---------------------------------------------------------------- вопросительная частица
# Правило: после гласной, л р й у — ма/ме; после м н ң ж з — ба/бе; после глухих и б в г д —
# па/пе; а/е по последней гласной слова. Слова с последней гласной «и» и на «ь» не трогаем.
# Частица — отдельное слово перед «?» или «,». На kk-полях train.csv и check.csv правка
# не меняет ни одного символа (tests/test_kk_checks.py).

def particle_for(word: str) -> str | None:
    """Правильная частица после слова или None, если слово не берёмся читать."""
    w = word.lower()
    if len(w) < 2 or not re.fullmatch(rf"{_W}+", w):
        return None
    h = harmony(w)
    if h is None:
        return None
    last = w[-1]
    if last in BACK_K | FRONT_K or last in SONOR_MA or last == "ю":
        c = "м"
    elif last in NASAL_K or last in ZH_Z:
        c = "б"
    elif last in VOICELESS_K or last in DEVOICED:
        c = "п"
    else:
        return None  # ь, ъ, ё и прочее
    return c + ("а" if h == "back" else "е")


# частица — отдельное слово перед «?» или «,» (дальше «әлде …»); слово перед ней — из казахских букв
_PARTICLE = re.compile(rf"(?<![\w-])({_W}{{2,}})(\s+)(ма|ме|ба|бе|па|пе)(?=\s*[?,])", re.I)


def wrong_particles(text: str) -> list[tuple[str, str, str]]:
    """[(слово, стоит, надо)] для всех неверных частиц."""
    out = []
    for m in _PARTICLE.finditer(str(text)):
        right = particle_for(m.group(1))
        if right and right != m.group(3).lower():
            out.append((m.group(1), m.group(3), right))
    return out


def fix_particles(text: str) -> str:
    def repl(m: re.Match) -> str:
        right = particle_for(m.group(1))
        if not right or right == m.group(3).lower():
            return m.group(0)
        if m.group(3)[0].isupper():
            right = right.capitalize()
        return m.group(1) + m.group(2) + right
    return _PARTICLE.sub(repl, str(text)) if text else text



# Неверные словоформы из ответов модели (замер reports/image_f1, разбор scripts/kk_review.py) ->
# норма. Только пары, где неверная форма не встречается ни в одном kk-поле train.csv, check.csv и
# data/synth, а норма встречается в эталонах; слово целиком. (неверная: 0, норма в kk-текстах)
KK_FORMS: dict[str, str] = {
    "яғені": "яғни",                   # 0, 44
    "газның": "газдың",                # 0, 4
    "концентрацияды": "концентрацияны",  # 0, 39
    "периоді": "периоды",              # 0, 91
    "санны": "санды",                  # 0, 33
    "секундтен": "секундтан",          # 0, 1
    "мүлні": "мүлде",                  # 0, 15 («Егер ауру мүлде кездеспесе …», шаблон Байеса)
    "көлдене": "көлденең",             # 0, 15 (F2: 1434, 737, 1510 «көлдене перпендикуляр»)
    "жалғастар": "жалғастыр",          # 0, 15 (F2: 71021 «нөлге тең болғанша жалғастар»)
    "қосылғылар": "қосылғыштар",       # 0, «қосылғыш*» 65 (F2: 71051)
    "қосылғыларды": "қосылғыштарды",   # 0, «қосылғыш*» 65
}
# «Дұрыс: ты …» — русское «ты» сразу после «Дұрыс:» (в эталонах всегда «Дұрыс: сен …»)
_DURYS_TY = re.compile(r"^(\s*Дұрыс:\s+)ты(?=\s)")
# «Егер ауру мүлні болса» (F2: 177, 814, 981, 1175): одна замена «мүлні» -> «мүлде» давала
# «мүлде болса» — противоположный смысл. В эталонах «мүлде кездеспесе» 30 раз, «мүлде болса» 0.
# Стоит до KK_FORMS, поэтому ловит и уже исправленное «мүлде болса».
_MULDE_BOLSA = re.compile(r"(?<![\w-])([Мм])үл(?:ні|де)\s+болса(?![\w-])")


def fix_forms(text: str) -> str:
    text = _DURYS_TY.sub(r"\1сен", text)
    text = _MULDE_BOLSA.sub(r"\1үлде кездеспесе", text)
    for bad, good in KK_FORMS.items():
        text = re.sub(rf"(?<![\w-]){bad}(?![\w-])", good, text)
        text = re.sub(rf"(?<![\w-]){bad.capitalize()}(?![\w-])", good.capitalize(), text)
    return text


# ---------------------------------------------------------------- заикание малой модели
# Подряд идущий повтор слова или оборота из 2–3 слов («атымен атымен тұрады», «нөлден бастап
# нөлден бастап оқы») и слог, повторённый 3+ раз внутри слова («уақытқытқыт» -> «уақыт»).
# В kk-полях эталонов и синтетики таких повторов нет ни одного (tests/test_kk_checks.py).
_STUTTER_WORD = re.compile(rf"(?<![\w-])({_W}{{3,}}(?:\s+{_W}{{2,}}){{0,2}})\s+\1(?![\w-])", re.I)
_STUTTER_SYL = re.compile(rf"(?<={_W})({_W}{{2,4}})\1{{2,}}(?![\w-])", re.I)


def fix_stutter(text: str) -> str:
    prev = None
    while prev != text:  # «a a a» -> «a»: повторять, пока есть что схлопывать
        prev = text
        text = _STUTTER_WORD.sub(r"\1", text)
    return _STUTTER_SYL.sub(r"\1", text)


# ---------------------------------------------------------------- винительный отглагольного имени
# «бөлуды» -> «бөлуді»: после основы на -у окончание по гармонии основы. Берёмся только за слово,
# где основа читается однозначно (последняя гласная по harmony), и только когда окончание
# противоположно; прошедшее время на -ды у глаголов с основой на -у — это «жауды» (задняя
# основа, окончание верное и так).
_VN_ACC = re.compile(rf"(?<![\w-])({_W}{{1,}}у)(ды|ді)(?![\w-])", re.I)


def _vn_acc(m: re.Match) -> str:
    stem, suf = m.group(1), m.group(2)
    h = harmony(stem)
    if h is None:
        return m.group(0)
    want = "ды" if h == "back" else "ді"
    if suf.lower() == want:
        return m.group(0)
    return stem + (want.upper() if suf.isupper() else want)


def fix_verbal_noun(text: str) -> str:
    return _VN_ACC.sub(_vn_acc, text)


# ---------------------------------------------------------------- окончания после единиц измерения
# «41 см-ты», «58 см-ға», «1 А-ны», «5 г-тан», «2 В-ден» (ответы модели) -> по чтению полного
# названия единицы, как в kk-эталонах: «Ом-нан», «Ом-ды», «см-ді», «г-ды», «с-ты», «мкФ-ты»,
# «К-ге», «кДж-ге». Только сокращение сразу после числа и только окончание другого варианта
# того же падежа (как fix_number_suffixes). Единица -> (звук на конце чтения, гармония).
_UNIT_READING: dict[str, tuple[str, str]] = {}
for _units, _read in (
        (("Ом", "кОм", "МОм"), ("nasal", "back")),            # ом: «Ом-нан», «Ом-ды» в эталонах
        (("м", "см", "мм", "км"), ("voiced", "front")),       # метр: «см-ді» в эталонах
        (("г", "кг", "мг"), ("nasal", "back")),               # грамм: «г-ды» в эталонах
        (("с", "мс", "мкс"), ("voiceless", "back")),          # секунд: «с-ты» в эталонах
        (("Ф", "мкФ", "нФ", "пФ"), ("voiceless", "back")),    # фарад: «мкФ-ты» в эталонах
        (("Дж", "кДж", "мДж", "МДж"), ("voiced", "front")),   # джоуль: «кДж-ге» в эталонах
        (("К",), ("nasal", "front")),                          # кельвин: «К-ге» в эталонах
        (("А", "мА", "кА"), ("voiced", "front")),             # ампер
        (("В", "мВ", "кВ"), ("voiceless", "back")),           # вольт
        (("Вт", "кВт", "МВт"), ("voiceless", "back")),        # ватт
        (("л", "мл"), ("voiced", "front")),                   # литр
):
    for _u in _units:
        _UNIT_READING[_u] = _read
_UNIT_NAMES = "|".join(sorted(map(re.escape, _UNIT_READING), key=len, reverse=True))
_UNIT_SUFFIX = re.compile(
    rf"(?<![\w.,^/_·])(\d+(?:[.,]\d+)?\s?)({_UNIT_NAMES})([-‑–])({_LETTER}+)(?!{_LETTER}|\d)")


def fix_unit_suffixes(text: str) -> str:
    def repl(m: re.Match) -> str:
        sound, harm = _UNIT_READING[m.group(2)]
        low = m.group(4).lower()
        for forms, rule in CASES:
            if low in forms:
                right = rule(sound, harm)
                if right != low:
                    return m.group(1) + m.group(2) + m.group(3) + right
                break
        return m.group(0)

    return _UNIT_SUFFIX.sub(repl, text)


# ---------------------------------------------------------------- устойчивые ошибки модели
# Каждая — в нескольких ответах замера (night/ans_main), верная форма — в kk-эталонах, неверная —
# ни разу ни в одном kk-поле train/check/synth (tests/test_kk_recurring.py).
# «екі еселен бұрыштың» (F2: 1434, 737, 1510) -> «еселенген», эталоны: «екі еселенген бұрыш» 15
_ESELEN = re.compile(r"(?<![\w-])([Ее]селен)(?=\s+бұрыш)")
# «Сен … шатады» (F2: 1175, 177, 814, 981) -> «шатастырдың», как в шаблоне эталона (24 раза):
# подлежащее «Сен» в том же предложении, значит нужна форма 2-го лица прошедшего времени
_SEN_SHATADY = re.compile(r"(\bСен\b[^.?!]*?)(?<![\w-])шатады(?![\w-])")
# «көбейтуді керек еді», «бөлуды керек» (F2: 70048, 72066, 72132, 72065): перед «керек» имя
# действия без винительного падежа («бөлу керек», 214 раз в эталонах); «керек ету» не трогаем
_VN_KEREK = re.compile(rf"(?<![\w-])({_W}+у)(?:ды|ді)(\s+керек)(?![\w-])(?!\s+ет)", re.I)
# «адресдер», «Адресларды», «адресқа» (F2: 1278, 568, 1222; F2b: 1278): основа «адрес» на глухую
# переднего ряда -> «адрестер», «адрестерді», «адреске», как в эталонах (адрестер 16, адресі 46)
_ADDRESS_PL = re.compile(r"(?<![\w-])([Аа]дрес)(?:дер|лер|лар|дар|тар)([а-яәғқңөұүһі]*)(?![\w-])")
_ADDRESS_SG = re.compile(r"(?<![\w-])([Аа]дрес)(қа|ға|ка|ды|ты|ны|дың|тың|ның|дан|тан|нан|да|та)"
                         r"(?![\w-])")


# Несуществующие основы и опечатки терминов: неверная форма в kk-полях эталонов, синтетики и наборов
# проверки — 0, верная — есть (tests/test_kk_native.py). Только начало слова, окончание сохраняется.
# «қышқұрдың» (F2: 1461) -> «қышқылдың» (қышқыл* 288); «таппамадың» (72049) -> «таппадың» (2);
# «Куат» (70060) -> «Қуат» (78); «ЕҚК» (70150) -> «ЭҚК» (91)
_STEM_TYPOS = (
    (re.compile(r"(?<![\w-])([Ққ])ышқұр"), r"\1ышқыл"),
    (re.compile(r"(?<![\w-])([Тт])аппамад"), r"\1аппад"),
    (re.compile(r"(?<![\w-])Куат"), "Қуат"),
    (re.compile(r"(?<![\w-])куат"), "қуат"),
    (re.compile(r"(?<![\w-])ЕҚК(?![^\W\d_])"), "ЭҚК"),
)
# «22,4 л/моль молярлық массасына бөл» (F2: 72049): 22,4 л/моль — молярлық көлем. Только сразу
# после «л/моль»: в эталонах «л/моль молярлық масса» 0, «л/моль молярлық көлем» 32; без единицы
# «молярлық масса» почти всегда верна и не трогается
_MOLAR_VOLUME = re.compile(r"(л/моль\s+молярлық\s+)масса(сына|сын|сы|ға)?(?![\w-])")
_MOLAR_VOLUME_SUFFIX = {None: "", "сына": "ге", "сын": "ін", "сы": "і", "ға": "ге"}
# «Ом-ы есептеу үшін», «Ом-ты есептеп», «Ом-ы: R = U / I» (F2: 70129): Ом как величина вместо
# «кедергі». Только без числа впереди (единица после числа — «12 Ом-нан» — верна) и только перед
# «есепте…/тап…/таб…» или двоеточием; «Ом-ды кОм-ға аудар» не трогается. В эталонах без числа — 0
_OHM_AS_QTY = re.compile(r"(?<![\w-])(?<!\d)(?<!\d\s)Ом-(?:ы|ты|ды|ны)(?=\s+(?:есепте|тап|таб))")
# «Ом-ы:» — только в начале поля или предложения (шаг-заголовок); «Тізбектің Ом-ы:» не трогаем
_OHM_AS_QTY_COLON = re.compile(r"(?:^|(?<=[.!?]\s))Ом-ы(?=:)")


def fix_terms(text: str) -> str:
    for rx, good in _STEM_TYPOS:
        text = rx.sub(good, text)
    text = _MOLAR_VOLUME.sub(lambda m: m.group(1) + "көлем" + _MOLAR_VOLUME_SUFFIX[m.group(2)], text)
    text = _OHM_AS_QTY_COLON.sub("Кедергі", text)
    return _OHM_AS_QTY.sub("кедергіні", text)


def _case_word(sound: str, harm: str, suffix: str) -> str | None:
    if not suffix:
        return ""
    for forms, rule in CASES:
        if suffix.lower() in forms:
            return rule(sound, harm)
    return None


def _address_pl(m: re.Match) -> str:
    rest = _case_word("voiced", "front", m.group(2))  # после «-тер»
    return m.group(0) if rest is None else m.group(1) + "тер" + rest


def _address_sg(m: re.Match) -> str:
    return m.group(1) + _case_word("voiceless", "front", m.group(2))


# Кириллица в химической формуле (F2: 72049 «О₂», 1791 «n(Зn)», «m(О)»; F1: 72049 «О₂»;
# F2b: 72121 «ЗnSO₄»): заглавная-двойник перед подстрочной цифрой, одиночная заглавная в скобках
# после латинской буквы величины и «З»/двойник перед строчной латинской буквой символа элемента
_CYR_LAT = {"А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P",
            "С": "C", "Т": "T", "Х": "X"}
_ELEMENTS = set("Al Ag Au Ar As Ba Be Bi Br Ca Cd Ce Cl Co Cr Cs Cu He Hf Hg Ho Kr Mg Mn Mo "
                "Os Pa Pb Pd Pt Pu Ta Tc Te Th Ti Tl Zn Zr".split())
# формула с подстрочной цифрой из латиницы и кириллических заглавных-двойников («О₂», «Н₂О»)
_CYR_SUB = re.compile(r"(?<![^\W\d_])[A-Za-zАВЕКМНОРСТХ₀-₉()]*[₀-₉][A-Za-zАВЕКМНОРСТХ₀-₉()]*"
                      r"(?![^\W\d_])")
_CYR_PAREN = re.compile(r"(?<=[A-Za-z]\()([АВЕКМНОРСТХ])(?=\))")
_CYR_ELEMENT = re.compile(r"(?<![^\W\d_])([АВЕКМНОРСТХЗ])([a-z])(?![a-z])")


def _cyr_element(m: re.Match) -> str:
    lat = "Z" if m.group(1) == "З" else _CYR_LAT[m.group(1)]
    return lat + m.group(2) if lat + m.group(2) in _ELEMENTS else m.group(0)


def fix_formula_letters(text: str) -> str:
    text = _CYR_SUB.sub(lambda m: "".join(_CYR_LAT.get(ch, ch) for ch in m.group(0)), text)
    text = _CYR_PAREN.sub(lambda m: _CYR_LAT[m.group(1)], text)
    return _CYR_ELEMENT.sub(_cyr_element, text)


def fix_recurring(text: str) -> str:
    text = _ESELEN.sub(r"\1ген", text)
    text = _SEN_SHATADY.sub(r"\1шатастырдың", text)
    text = _VN_KEREK.sub(r"\1\2", text)
    text = _ADDRESS_PL.sub(_address_pl, text)
    return _ADDRESS_SG.sub(_address_sg, text)


# ---------------------------------------------------------------- механические сбои морфологии
# Слова, которых нет в kk-эталонах train/check: модель повторяет аффикс или букву на стыке
# (tests/test_kk_morph.py). Каждое правило не меняет ни одного слова kk-полей train/check/синтетики.
_KK_VOWEL = "аәеиоөұүыіэюяё"  # без «у» и «й»: «қайсысы», «туу», «сауу» — верные слова
# двойное притяжательное 3-го лица после основы на гласную: «энергиясысына» -> «энергиясына»
# (энергиясына 18 в эталонах). Основа от 3 букв: «кісісі» (кісі + сі) — верное слово
_POSS_TWICE = re.compile(
    rf"(?<![\w-])({_W}{{2,}}[{_KK_VOWEL}])(сы|сі)\2(на|не|ның|нің|нда|нде|нан|нен|ны|ні|мен|н)?"
    r"(?![\w-])", re.I)
# удвоенное «у» имени действия после основы на согласную: «болуу» -> «болу» (болу 19, «уу» в
# эталонах 0). Перед основой нужна гласная: односложные «туу», «жуу», «қуу» и «сауу» верны
_VN_UU = re.compile(
    rf"(?<![\w-])({_W}*[{_KK_VOWEL}]{_W}*[бвгғджзклмнңпрстфхцчшщ])у(у)"
    r"(ға|ге|ды|ді|дың|дің|да|де|дан|ден|мен|ы|і)?(?![\w-])", re.I)
# лишний «-ар/-ер» между каузативом на «-йт» и окончанием настоящего времени: «азайтарады» ->
# «азайтады» (8 в эталонах), «көбейтереді» -> «көбейтеді». Основа многосложная: «қайтарады»
# (қайт + ар, «возвращает») — верное слово
_CAUS_AR = re.compile(
    rf"(?<![\w-])({_W}*[{_KK_VOWEL}]{_W}*[аеә]йт)(?:ар|ер)(ады|еді)(?![\w-])", re.I)
# «теңге» кончается на гласную переднего ряда: дательный только «теңгеге»
_TENGE_DAT = re.compile(r"(?<![\w-])([Тт]еңге)(?:ке|қа|ка|ға)(?![\w-])")


def fix_morph(text: str) -> str:
    text = _POSS_TWICE.sub(lambda m: m.group(1) + m.group(2) + (m.group(3) or ""), text)
    text = _VN_UU.sub(lambda m: m.group(1) + m.group(2) + (m.group(3) or ""), text)
    text = _CAUS_AR.sub(r"\1\2", text)
    return _TENGE_DAT.sub(r"\1ге", text)


def fix_kk_text(text: str) -> str:
    if not text:
        return text
    text = fix_unit_suffixes(fix_number_suffixes(text))
    text = _RU_LI.sub(_li, fix_calques(_RU_CMP.sub(_cmp, text)))
    text = fix_terms(fix_recurring(fix_formula_letters(text)))
    return fix_stutter(fix_verbal_noun(fix_morph(fix_particles(fix_forms(text)))))


# Английские вставки (видели в ответах модели) -> термин или оборот, однозначный в любом
# контексте; фразы, где перевод требует согласования падежа («example of conditional
# probability»), не трогаем. Ни одна фраза не встречается в эталонах и задачах.
EN_RU: dict[str, str] = {
    "comes from both the acid and the base": "поступает и из кислоты, и из основания",
    "comes from the acid": "поступает из кислоты",
    "from the dissociation": "от диссоциации",
    "permutations without repetition": "перестановки без повторений",
    "raised to the power of": "в степени",
    "floor division": "целочисленное деление",
    "shorter than": "короче, чем",
    "at index": "с индексом",
    "last bit": "последний бит",
    "mol": "моль",             # эталоны пишут «моль» (ru и kk), «mol» — ни разу
}
EN_KK: dict[str, str] = {
    "mol": "моль",
}


def _replace_phrases(text: str, table: dict[str, str]) -> str:
    for bad, good in table.items():
        text = re.sub(rf"(?<![A-Za-z]){re.escape(bad)}(?![A-Za-z])", good, text)
        cap_bad, cap_good = bad[:1].upper() + bad[1:], good[:1].upper() + good[1:]
        text = re.sub(rf"(?<![A-Za-z]){re.escape(cap_bad)}(?![A-Za-z])", cap_good, text)
        # английская расшифровка в скобках после того же термина: «X (X)» -> «X»
        text = re.sub(rf"(?i)({re.escape(good)})\s*\({re.escape(good)}\)", r"\1", text)
    return text


def fix_foreign(text: str, lang: str) -> str:
    """Чинит поле на месте: однозначные чужие слова -> язык записи (kk: калькы, «ли», «больше N»,
    английские единицы; ru: английские вставки). Поле целиком на чужом языке не чинится."""
    if not text:
        return text
    if lang == "kk":
        return _replace_phrases(fix_kk_text(text), EN_KK)
    return _replace_phrases(text, EN_RU)


def fix_kk_answer(ans, row: dict):
    """Применяет fix_foreign к полям ответа на языке записи; без изменений — тот же объект."""
    if ans is None:
        return ans
    lang = "kk" if row.get("language") == "kk" else "ru"
    out = type(ans)(fix_foreign(ans.diagnosis, lang),
                    [fix_foreign(h, lang) for h in ans.hint_steps],
                    fix_foreign(ans.check_question, lang))
    if (out.diagnosis, out.hint_steps, out.check_question) == (ans.diagnosis, ans.hint_steps,
                                                                ans.check_question):
        return ans
    return out
