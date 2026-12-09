# Дыры в проверке утечки ответа (app/leak.py)

Проверено на всех 1084 уникальных `correct_answer` из `data/train.csv` + `data/check.csv` (2100 строк).
Форматы в данных: целые (в т. ч. ≥ 1000 — 254 строки), десятичные с запятой, дроби `a/b` (78 строк),
отрицательные с `−` U+2212 (8 строк), интервалы `(−4; 28)` (46 строк), двоичные строки `11100111` (47 строк).
Ответов-слов, ответов с единицами, процентов со знаком `%` и степеней в `correct_answer` нет —
такие случаи проверены синтетическими примерами и помечены ниже как «синтетика».

Что работает (зелёные тесты): точная запись ответа в любом поле на ru/kk маскируется для всех 1084 ответов,
кроме ответов, совпадающих с числом из условия; `7/12` ↔ `0,583` / `14/24` / `7 / 12`; `x = 5`;
`−512` ↔ `-512`; `0,61` ↔ `0.610`; `70` ↔ `70 %`; `90` внутри `900` / `190` не считается утечкой;
числа из условия не маскируются; верный ответ ученика оставляет текст модели без изменений;
`remove_leaks` всегда дополняет ответ до 2–4 шагов и непустых полей.

Слабые места ниже, от самого важного к наименее важному. Тесты на них в `tests/test_leak_masking.py` помечены `xfail`.

## 1. Ответ совпадает с числом из условия — защиты нет совсем

`leaks_answer` сразу возвращает `False`, если значение ответа есть среди чисел условия.
Таких строк в данных **52** (одна в check.csv). Примеры:

| id | ответ | условие |
|----|-------|---------|
| 315 | `4` | «Тележка массой 8 кг … с неподвижной тележкой массой **4** кг …» |
| 246 | `4` | «z = (1 + 1i)^**4** комплекс санының модулін табыңыз» |
| 175 | `512` | «1024×**512** пиксельді растрлық кескін …» |
| 118 | `14` | «[**14**, 17, 16, 5, 3, 6, 13] массивін … неше рет алмасады» |

Проверено запуском: для строки 315 ответ модели
`{"diagnosis": "Скорость после удара получится 4 м/с.", "hint_steps": ["…", "Итого 4 м/с"], "check_question": "Ответ 4?"}`
проходит через `remove_leaks` без единого изменения.

Правка: при совпадении с числом из условия не выключать проверку, а искать ответ в «ответном» контексте
(`ответ`, `получится`, `равно`, `будет`, `жауабы`, `тең`, `… шығады/болады`) — см. `leaks_answer` в коде ниже.

## 2. Разделители разрядов: `65 499`, `65 499` (неразрывный пробел)

`_NUM_RE` режет `65 499` на `65` и `499`. Затронуты все целые ответы ≥ 1000 — 254 строки
(в check.csv 12, например id 57 `65499`, id 41 `32766`). Модели часто пишут большие числа с пробелом.

Правка: в `normalize` склеивать группы по три цифры: `(?<=\d)\s(?=\d{3}(?!\d))` → `""`,
неразрывные и узкие пробелы (`\u00a0 \u2009 \u202f`) сначала превращать в обычные.

## 3. Минус в другой записи: `–512` (en dash), `− 512` (с пробелом), `минус 512`

`normalize` меняет только `−` U+2212. Для `−512` (8 строк, плюс отрицательные концы у 25 интервалов)
текст `получится –512` или `= − 512` даёт число `512` и утечкой не считается.

Правка: все тире `−–—‒` → `-`; `-` с пробелом после, если перед ним пробел или начало строки, склеивать с числом;
`минус N` → `-N`.

## 4. Дробь, округлённая грубее 0,5 %

Допуск `|x − ответ| / ответ < 1/200` не ловит обычное школьное округление. Из 57 уникальных дробей:
округление до сотых не ловится у 7 (`2/7` → `0,29`, `2/9` → `0,22`, `3/8` → `0,38`, `4/9` → `0,44`,
`5/7` → `0,71`, `5/9` → `0,56`, `7/8` → `0,88`), до десятых — у 19 (`16/3` → `5,3`, `3/4` → `0,8`),
до целого (`10240/3` → «примерно 3413») — у всех 57. Также не ловятся смешанная запись `5 1/3`,
`\frac{16}{3}` и `16:3`.

Правка: для ответов-дробей считать утечкой число, равное ответу, округлённому до того же числа знаков,
что и в тексте (`round(ответ, k) == x`); смешанные числа и `\frac{a}{b}` разбирать отдельно.
Округление до целого и `a:b` не закрыты: слишком много ложных срабатываний (целые числа в шагах решения).

## 5. Интервалы `(−4; 28)` — 46 строк

- Утечка не находится в записях `(−4;28)`, `(−4, 28)` (запятая превращается в точку: `(-4. 28)`),
  `(–4; 28)`, `−4 < x < 28`, «корни −4 и 28».
- `mask_answer` ищет интервал в исходной записи с `−`; если модель написала дефис `(-4; 28)`,
  `leaks_answer` утечку видит, но маска не срабатывает, и `remove_leaks` выбрасывает подсказку целиком
  или заменяет диагноз на шаблон (проверено запуском: диагноз `Ответ: (-4; 28).` заменён на FALLBACK).
  Утечки нет, но качество ответа падает.
- `is_same_answer("(−4;28)", "(−4; 28)")` → `False`: верный ответ ученика в другой записи считается неверным,
  rule-бэкенд и подбор примеров идут по ветке «ошибка». В данных все ученики пишут интервал так же, как эталон
  (`is_same_answer` совпадает с `is_correct` во всех 2100 строках), но ввод из веб-демо не нормализован.

Правка: разбирать интервал в пару чисел; сравнивать пары в `is_same_answer`; в `leaks_answer` искать
`(a; b)` с любым разделителем и пробелами, `a < x < b`, «от a до b». Голые концы «−4 и 28» не закрыты:
в эталонных ответах train.csv так пишутся числа из соседних шагов (id 1240: `0 < a < 1` и `log₀,₅ 4`).

## 6. Двоичные ответы с разбивкой: `1110 0111` — 47 строк

Ответ `11100111` (id 71 в check.csv) по тетрадям ниблами не находится.
Правка: для ответа вида `[01]{5,}` удалять пробелы и `_` между двоичными цифрами перед поиском.

## 7. Степени и научная запись (синтетика)

`2^9` для `512`, `1·10⁻³` для `0,001` не вычисляются. Правка: разбирать `a^b`, верхние индексы
и `m·10^k` в дополнительные значения.

## 8. Ответ словом и процент как доля (синтетика, не закрыто)

`девяносто` / `тоқсан` для `90` и `0,7` для ответа `70` (% в условии; задач со знаком % или «пайыз» — 102)
не находятся. Нужна таблица числительных ru/kk (хотя бы 0–100) и проверка `ответ/100`, если в условии
есть `%`/`пайыз`. В правку ниже не вошло.

## 9. Ложное срабатывание: выражение `2x−4` при ответе `−4`

`_NUM_RE` берёт `−4` из `2x−4` как отрицательное число, и маска портит выражение: `Подставь в 2x… …`.
Правка: минус считать знаком числа, только если перед ним нет буквы, цифры, `)` или точки:
`(?:(?<![\w).])-)?\d+…`.

## Предлагаемая правка `app/leak.py`

Проверено запуском вне `app/` (копия модуля, подставленная в `app.tutor`):

- из 24 параметров `test_indirect_leak_detected` закрываются 18; открытыми остаются округление дроби до целого,
  `a:b`, голые концы интервала, слова ru/kk и процент как доля;
- `test_interval_student_answer_formats`, `test_expression_minus_not_masked_as_negative_answer`,
  все 7 ответов из пункта 1 в фразах «получится N» и «N шығады» — ловятся;
- главный цикл (1084 ответа × ru/kk) — 0 утечек, 2–4 шага везде;
- числа из условия в подсказках на check.csv не пропадают; `is_same_answer` совпадает с `is_correct` во всех
  2100 строках;
- ни один эталонный ответ (`ref_*`) из train/check не начинает считаться утечкой (было 0 — стало 0).

`mask_answer` в правку не входит: `remove_leaks` выбрасывает поле, если утечка осталась после маски, поэтому
безопасность обеспечивает `leaks_answer`. Чтобы маска не выбрасывала подсказки целиком, стоит перед
`_NUM_RE.sub` прогонять текст через те же замены, что в `normalize` (кроме `lower` и `,`→`.`), а для
интервалов маскировать оба конца.

```python
from __future__ import annotations

import re
from fractions import Fraction

_DASHES = "−–—‒"
_NUM_RE = re.compile(r"(?:(?<![\w).])-)?\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?")
_MIXED_RE = re.compile(r"(?<![\d.,/])(\d+)\s+(\d+)\s*/\s*(\d+)")
_POW_RE = re.compile(r"(\d+)\s*\^\s*\(?(-?\d+)\)?")
_SCI_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[·*×x]\s*10\s*\^\s*\(?(-?\d+)\)?")
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_INTERVAL_RE = re.compile(r"^\s*[(\[]\s*(-?\d+(?:[.,]\d+)?)\s*[;,]\s*(-?\d+(?:[.,]\d+)?)\s*[)\]]\s*$")
_CTX = r"(?:ответ\w*|получи\w*|равн\w*|будет|жауап\w*|тең)\s*[:=—-]?\s*"


def normalize(text: str) -> str:
    text = str(text).strip().lower()
    for d in _DASHES:
        text = text.replace(d, "-")
    text = re.sub(r"[\u00a0\u2009\u202f]", " ", text)
    text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", text)
    text = re.sub(r"(?<=\d)\s(?=\d{3}(?!\d))", "", text)           # 65 499 -> 65499
    text = re.sub(r"(?:(?<=\s)|^)-\s+(?=\d)", "-", text)          # = − 512 -> -512
    text = re.sub(r"\bминус\s+(?=\d)", "-", text)
    text = re.sub(r"\^\s*([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)", lambda m: "^" + m.group(1).translate(_SUP), text)
    text = re.sub(r"(?<=\d)([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)", lambda m: "^" + m.group(1).translate(_SUP), text)
    text = text.replace(",", ".")
    return re.sub(r"\s+", " ", text)


def _interval(text: str) -> tuple[Fraction, Fraction] | None:
    t = str(text)
    for d in _DASHES:
        t = t.replace(d, "-")
    m = _INTERVAL_RE.match(t)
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


def _numbers_in(text: str) -> list[tuple[Fraction, int]]:
    """Числа текста и число знаков после запятой у каждого (для проверки округления)."""
    t = normalize(text)
    out = []
    for m in _MIXED_RE.finditer(t):
        out.append((int(m.group(1)) + Fraction(int(m.group(2)), int(m.group(3))), -1))
    for m in _SCI_RE.finditer(t):
        out.append((Fraction(m.group(1)) * Fraction(10) ** int(m.group(2)), -1))
    for m in _POW_RE.finditer(t):
        if abs(int(m.group(2))) <= 20:
            out.append((Fraction(int(m.group(1))) ** int(m.group(2)), -1))
    for m in _NUM_RE.finditer(t):
        val = _as_number(m.group(0))
        if val is not None:
            tok = m.group(0)
            digits = len(tok.split(".")[1]) if "." in tok and "/" not in tok else 0
            out.append((val, digits))
    return out


def _close(value: Fraction, digits: int, correct: Fraction, is_fraction: bool) -> bool:
    if value == correct:
        return True
    if correct.denominator == 1 or correct == 0 or value.denominator == 1:
        return False
    if abs(value - correct) / abs(correct) < Fraction(1, 200):
        return True
    # ответ-дробь, округлённый до любого числа знаков: 2/7 -> 0,29 / 0,3
    return is_fraction and digits >= 1 and value == Fraction(round(correct, digits))


def _binary_compact(text: str) -> str:
    return re.sub(r"(?<=[01])[ _](?=[01])", "", text)


def is_same_answer(a: str, b: str) -> bool:
    ia, ib = _interval(a), _interval(b)
    if ia is not None or ib is not None:
        return ia == ib
    na, nb = _as_number(a), _as_number(b)
    if na is not None and nb is not None:
        return na == nb
    return normalize(a) == normalize(b)


def leaks_answer(output_text: str, correct_answer: str, task: str = "") -> bool:
    iv = _interval(correct_answer)
    if iv is not None:
        a, b = (re.escape(normalize(e)) for e in
                _INTERVAL_RE.match(normalize(correct_answer).replace(".", ",")).groups())
        t = normalize(output_text)
        return re.search(
            rf"[(\[]\s*{a}\s*[;.]\s*{b}\s*[)\]]"                     # (−4; 28), (−4;28), (−4, 28)
            rf"|(?<![\d.]){a}\s*<=?\s*[a-zа-я]\s*<=?\s*{b}(?![\d.])"  # −4 < x < 28
            rf"|от\s*{a}\s*до\s*{b}(?![\d.])", t) is not None
    correct_num = _as_number(correct_answer)
    if correct_num is not None:
        text = output_text
        if re.fullmatch(r"[01]{5,}", str(correct_answer).strip()):
            text = _binary_compact(text)
        task_nums = {v for v, _ in _numbers_in(task)}
        if correct_num in task_nums:
            # число есть в условии: утечка только в «ответном» контексте
            n = re.escape(normalize(correct_answer))
            t = normalize(text)
            return re.search(rf"{_CTX}{n}(?![\d.])|(?<![\d.]){n}\s*(?:шығады|болады)", t) is not None
        is_fraction = "/" in str(correct_answer)
        return any(_close(v, d, correct_num, is_fraction) for v, d in _numbers_in(text))
    ans = normalize(correct_answer)
    if len(ans) < 2:
        return False
    return re.search(rf"(?<!\w){re.escape(ans)}(?!\w)", normalize(output_text)) is not None
```

После правки `_numbers_in` возвращает пары `(значение, знаки)`: в `mask_answer` и `tests/test_leak_masking.py` нужно брать `v` из пары.
Побочный эффект склейки разрядов: перечисление вида «2 500» станет числом 2500 (в данных не встречается).
