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
}
# русская частица «ли» перед «?» → казахская «ма/ме» по гармонии предыдущего слова
_RU_LI = re.compile(r"([^\W\d_]+)\s+ли(?=\s*\?)")


def _li(m: re.Match) -> str:
    return m.group(1) + (" ме" if _harmony(m.group(1)) == "front" else " ма")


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


def _fix_word(m: re.Match) -> str:
    w = m.group(0)
    latin = [ch for ch in w if "a" <= ch.lower() <= "z"]
    if (latin and len(latin) < len(w) and all(ch in _HOMO_SET for ch in latin)
            and any("Ѐ" <= ch <= "ӿ" for ch in w)):
        return w.translate(_HOMO)
    return w


def fix_scripts(text: str) -> str:
    if not text:
        return text
    text = _CTRL.sub("", _CTRL_SPACE.sub(" ", _ANSI.sub("", text)))
    text = _SURROGATE.sub("", _CJK.sub("", text))
    text = _WORD.sub(_fix_word, text)
    return re.sub(r"[ 	]{2,}", " ", text).strip()


def fix_kk_text(text: str) -> str:
    if not text:
        return text
    return _RU_LI.sub(_li, fix_calques(fix_number_suffixes(text)))


def fix_kk_answer(ans, row: dict):
    """Применяет правки к полям ответа; только для записей на казахском."""
    if ans is None or row.get("language") != "kk":
        return ans
    return type(ans)(fix_kk_text(ans.diagnosis),
                     [fix_kk_text(h) for h in ans.hint_steps],
                     fix_kk_text(ans.check_question))
