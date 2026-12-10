"""Тип ошибки ученика по числам (app/mistake.py) и подстановка диагноза в Tutor.answer."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from app import mistake
from app.kk_fix import fix_kk_text
from app.leak import leaks_answer
from app.tutor import Tutor, TutorAnswer, claims_right, language_ok

ROOT = Path(__file__).resolve().parent.parent

# (условие, верный ответ, ответ ученика) — тип должен сработать
FIRES = {
    "unit_mismatch": {
        "ru": [("Скорость 36 км/ч. Выразите её в м/с.", "10 м/с", "36"),
               ("Масса 500 г. Найдите массу в кг.", "0,5", "500"),
               ("Давление 30900 Па. Выразите его в кПа.", "30,9", "30900")],
        "kk": [("Жылдамдық 72 км/сағ. Жауабын м/с-пен жазыңыз.", "20", "72"),
               ("Массасы 1500 г. Жауабын килограммен жазыңыз.", "1,5", "1500"),
               ("Қысым 2000 Па. Жауабын кПа-мен беріңіз.", "2", "2000")],
    },
    "unit_scale": {
        "ru": [("Тело массой 200 г подняли на высоту 5 м. Найдите потенциальную энергию тела (g = 10 м/с²).",
                "10", "10000"),
               ("Пружину жёсткостью 250 Н/м растянули на 4 см. Найдите силу упругости.", "10", "1000"),
               ("Длина проводника 50 см, сила тока 2 А, индукция 0,4 Тл. Найдите силу Ампера.", "0,4", "40")],
        "kk": [("Массасы 200 г дене 5 м биіктікке көтерілді. Потенциалдық энергиясын табыңыз (g = 10 м/с²).",
                "10", "10000"),
               ("Серіппенің қатаңдығы 250 Н/м, ол 4 см-ге созылды. Серпімділік күшін табыңыз.", "10", "1000"),
               ("Ұзындығы 50 см өткізгіштен 2 А ток өтеді, индукция 0,4 Тл. Ампер күшін табыңыз.", "0,4", "40")],
    },
    "sign": {
        "ru": [("Решите уравнение x + 5 = 2.", "-3", "3"),
               ("Найдите производную функции f(x) = 5 − 2x.", "-2", "2"),
               ("Вычислите 4 − 9.", "−5", "5")],
        "kk": [("Теңдеуді шешіңіз: x + 7 = 3.", "-4", "4"),
               ("Есептеңіз: 3 − 10.", "−7", "7"),
               ("K₂MnO₄ қосылысындағы марганецтің тотығу дәрежесін анықтаңыз.", "+6", "−6")],
    },
    "inverse": {
        "ru": [("Найдите частное 10 / 4.", "2,5", "0,4"),
               ("Найдите относительную плотность газа по воздуху: M = 44 г/моль, M(возд) = 29 г/моль.",
                "1,52", "0,66"),
               ("Звук распространяется со скоростью 340 м/с, частота 170 Гц. Найдите длину волны.", "2", "0,5")],
        "kk": [("Дыбыс 340 м/с жылдамдықпен таралады, жиілігі 170 Гц. Толқын ұзындығын табыңыз.", "2", "0,5"),
               ("Газдың ауа бойынша салыстырмалы тығыздығын табыңыз: M = 44 г/моль, ауа 29 г/моль.",
                "1,52", "0,66"),
               ("12 санын 5-ке бөліңіз.", "2,4", "0,42")],
    },
    "area_perimeter": {
        "ru": [("Длина прямоугольника 5 см, ширина 8 см. Найдите площадь прямоугольника.", "40 см²", "26 см²"),
               ("Длина прямоугольника 5 см, ширина 8 см. Найдите его периметр.", "26 см", "40 см"),
               ("Стороны треугольника 3 см, 4 см и 5 см. Найдите площадь треугольника.", "6", "12")],
        "kk": [("Тіктөртбұрыштың ұзындығы 5 см, ені 8 см. Оның ауданын табыңыз.", "40 см²", "26 см²"),
               ("Квадраттың қабырғасы 6 см. Периметрін табыңыз.", "24", "36"),
               ("Үшбұрыштың қабырғалары 3 см, 4 см және 5 см. Ауданын табыңыз.", "6", "12")],
    },
    "operation": {
        "ru": [("Найдите сумму чисел 7 и 8.", "15", "56"),
               ("Сколько нейтронов в ядре изотопа Sr-88, если порядковый номер 38?", "50", "126"),
               ("Скорость звука 340 м/с, частота 680 Гц. Найдите длину волны.", "0,5", "231200")],
        "kk": [("7 мен 8 сандарының қосындысын табыңыз.", "15", "56"),
               ("Sr-88 изотопының ядросында неше нейтрон бар, реттік нөмірі 38?", "50", "126"),
               ("Дыбыс 340 м/с жылдамдықпен таралады, жиілігі 680 Гц. Толқын ұзындығын табыңыз.", "0,5", "231200")],
    },
}

# срабатывать нельзя: ученик прав, другая ошибка, нет чисел
SILENT = {
    "unit_mismatch": [("Скорость 36 км/ч. Выразите её в м/с.", "10 м/с", "10"),
                      ("Скорость 36 км/ч. Выразите её в м/с.", "10 м/с", "12"),
                      ("Жылдамдық 72 км/сағ. Жауабын м/с-пен жазыңыз.", "20", "білмеймін")],
    "unit_scale": [("Тело массой 200 г подняли на высоту 5 м. Найдите потенциальную энергию тела (g = 10 м/с²).",
                    "10", "10"),
                   ("Тело массой 200 г подняли на высоту 5 м. Найдите потенциальную энергию тела (g = 10 м/с²).",
                    "10", "100"),        # в 10 раз — у граммов порядок 1000, это не перевод единиц
                   ("Найдите произведение 7 · 8.", "56", "560")],
    "sign": [("Решите уравнение x + 5 = 2.", "-3", "-3"),
             ("Найдите наибольшее значение функции y = −x² + 2x − 2.", "−1", "1"),   # ±1 — сомнение
             ("Теңдеуді шешіңіз: x + 7 = 3.", "-4", "x = минус төрт")],
    "inverse": [("Найдите частное 10 / 4.", "2,5", "2,5"),
                ("Найдите частное 6 / 5.", "1,2", "0,83"),       # около 1 — не различить
                ("Найдите частное 10 / 4.", "2,5", "4")],
    "area_perimeter": [("Длина прямоугольника 5 см, ширина 8 см. Найдите площадь прямоугольника.", "40 см²", "40"),
                       ("Длина прямоугольника 5 см, ширина 8 см. Найдите площадь прямоугольника.", "40 см²", "45"),
                       ("Периметр квадрата 20 см. Найдите площадь квадрата.", "25", "80")],
    "operation": [("Найдите сумму чисел 7 и 8.", "15", "15"),
                  ("Найдите сумму чисел 7, 8 и 2.", "17", "112"),   # три числа — совпадение возможно
                  ("Найдите предел: lim (x→0) sin(3x) / (2x).", "3/2", "1")],
}

LANGS = ("ru", "kk")


def _detect(task, c, s, lang="ru"):
    return mistake.detect(task, c, s, "math", lang)


@pytest.mark.parametrize("kind", sorted(FIRES))
@pytest.mark.parametrize("lang", LANGS)
def test_fires(kind, lang):
    cases = FIRES[kind][lang]
    assert len(cases) >= 3
    for task, c, s in cases:
        m = _detect(task, c, s, lang)
        assert m is not None and m.kind == kind and m.high, (task, c, s, m)


def test_area_perimeter_detail():
    m = _detect(*FIRES["area_perimeter"]["ru"][0])
    assert m.detail["asked"] == "area"
    m = _detect(*FIRES["area_perimeter"]["ru"][1])
    assert m.detail["asked"] == "perimeter"
    m = _detect(*FIRES["operation"]["ru"][0])
    assert m.detail == {"student_op": "mul", "correct_op": "add"}


@pytest.mark.parametrize("kind", sorted(SILENT))
def test_silent(kind):
    assert len(SILENT[kind]) >= 3
    for task, c, s in SILENT[kind]:
        m = _detect(task, c, s)
        assert m is None or m.kind != kind, (task, c, s, m)


def test_silent_on_text_and_empty():
    assert _detect("Назовите столицу Казахстана.", "Астана", "Алматы") is None
    assert _detect("Решите уравнение x + 5 = 2.", "-3", "") is None
    assert _detect("Решите неравенство.", "(−4; 28)", "(28; +∞)") is None
    assert _detect("", "", "5") is None


def test_inverse_with_one_in_task_is_not_high():
    m = _detect("Длина волны 1 м, период 4 с. Найдите скорость волны.", "0,25", "4")
    assert m is None or not m.high


# ---------------------------------------------------------------- отключённые по замеру типы

DISABLED_FIRES = {
    "rounding": [("Найдите x. Ответ округлите до сотых.", "2,13", "2,1"),
                 ("Найдите x. Ответ округлите до целых.", "3", "2,96"),
                 ("Найдите x. Ответ округлите до тысячных.", "0,452", "0,45")],
    "order": [("Вычислите выражение.", "21,3", "2,13"),
              ("Вычислите выражение.", "0,125", "1,25"),
              ("Есептеңіз.", "3,75", "375")],
}


@pytest.mark.parametrize("kind", sorted(DISABLED_FIRES))
def test_disabled_types_are_silent_by_default(kind, monkeypatch):
    assert kind in mistake.DISABLED
    for task, c, s in DISABLED_FIRES[kind]:
        assert _detect(task, c, s) is None
    monkeypatch.setattr(mistake, "DISABLED", frozenset())
    for task, c, s in DISABLED_FIRES[kind]:
        m = _detect(task, c, s)
        assert m is not None and m.kind == kind, (task, c, s, m)
    for task, c, s in [("Найдите x. Ответ округлите до сотых.", "2,13", "2,13"),
                       ("Найдите x. Ответ округлите до сотых.", "2,13", "5,4"),
                       ("Найдите x.", "2,13", "не знаю")]:
        m = _detect(task, c, s)
        assert m is None or m.kind != kind


# ---------------------------------------------------------------- шаблоны

def _all_texts():
    for kind in mistake.TEMPLATES:
        for lang in LANGS:
            details = [{"asked": "area"}, {"asked": "perimeter"}] if kind == "area_perimeter" else \
                [{"student_op": op} for op in ("add", "sub", "mul", "div")] if kind == "operation" else [{}]
            for d in details:
                m = mistake.Mistake(kind, 0.9, d)
                diag, step = mistake.texts(m, lang)
                yield m, lang, diag, step


def test_templates_have_no_digits_and_right_language():
    for m, lang, diag, step in _all_texts():
        for t in (diag, step):
            assert t and not any(ch.isdigit() for ch in t), t
        assert language_ok(TutorAnswer(diag, [step], ""), lang), (m.kind, lang)
        assert not claims_right(diag), diag
        assert mistake.mentions(m, diag), (m.kind, diag)
        if lang == "kk":   # казахские правки не меняют шаблоны: грамматика уже правильная
            assert fix_kk_text(diag) == diag and fix_kk_text(step) == step


def _rows():
    rows = []
    for p in [ROOT / "data" / "check.csv", *sorted((ROOT / "data" / "eval").glob("*.csv"))]:
        with p.open(encoding="utf-8-sig") as f:
            rows += list(csv.DictReader(f))
    return rows


def test_templates_never_leak():
    """Ни один шаблон не называет верный ответ: строки check.csv и eval/*.csv, все примеры теста
    и ответы, похожие на слова шаблонов (десятки, сотни, единица)."""
    cases = [(r["task"], r["correct_answer"]) for r in _rows()]
    for kind in FIRES:
        for lang in LANGS:
            cases += [(t, c) for t, c, _ in FIRES[kind][lang]]
    cases += [("Найдите x.", c) for c in ("1", "2", "10", "100", "1000", "0", "-1", "0,5", "1/2", "3")]
    texts = list(_all_texts())
    for task, correct in cases:
        for _, _, diag, step in texts:
            assert not leaks_answer(diag, correct, task), (diag, correct)
            assert not leaks_answer(step, correct, task), (step, correct)
            assert not leaks_answer(diag, correct, task, question=True), (diag, correct)


def test_mentions():
    m = mistake.Mistake("area_perimeter", 0.95, {"asked": "area"})
    assert mistake.mentions(m, "Ты нашёл периметр вместо площади.")
    assert not mistake.mentions(m, "Ты неправильно посчитал элементы списка.")
    m = mistake.Mistake("sign", 0.95)
    assert mistake.mentions(m, "Сен таңбаны қате қойдың.")
    assert not mistake.mentions(m, "Есепті қайта оқы.")


# ---------------------------------------------------------------- Tutor.answer с поддельной моделью

class Fake:
    def __init__(self, data: dict):
        self.raw = json.dumps(data, ensure_ascii=False)

    def generate(self, row, fewshot):
        return self.raw


def make(data: dict) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    t.backend = Fake(data)
    return t


ROW_RU = {"id": "m1", "subject": "math", "language": "ru",
          "task": "Длина прямоугольника 5 см, ширина 8 см. Найдите площадь прямоугольника.",
          "correct_answer": "40 см²", "student_answer": "26 см²"}
ROW_KK = {"id": "m2", "subject": "math", "language": "kk",
          "task": "Тіктөртбұрыштың ұзындығы 5 см, ені 8 см. Оның ауданын табыңыз.",
          "correct_answer": "40 см²", "student_answer": "26 см²"}

JUNK_RU = {"diagnosis": "Ты неправильно посчитал элементы списка и перепутал индексы.",
           "hint_steps": ["Выпиши длину и ширину прямоугольника", "Подумай, какая формула нужна для ответа"],
           "check_question": "Как найти площадь квадрата со стороной три сантиметра?"}
GOOD_RU = {"diagnosis": "Ты нашёл периметр, а нужно было найти площадь прямоугольника.",
           "hint_steps": ["Вспомни формулу площади прямоугольника", "Подставь длину и ширину"],
           "check_question": "Чем площадь отличается от периметра?"}
JUNK_KK = {"diagnosis": "Сен тізімнің элементтерін қате санадың.",
           "hint_steps": ["Тіктөртбұрыштың ұзындығы мен енін жаз", "Қандай формула керек екенін ойла"],
           "check_question": "Қабырғасы үш сантиметр шаршының ауданы қалай табылады?"}


def test_junk_diagnosis_replaced_steps_kept(monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")  # прежнее поведение
    t = make(JUNK_RU)
    ans, _ = t.answer(ROW_RU)
    diag, step = mistake.texts(mistake.detect(ROW_RU["task"], "40 см²", "26 см²"), "ru")
    assert ans.diagnosis == diag
    assert ans.hint_steps == JUNK_RU["hint_steps"]
    assert ans.check_question == JUNK_RU["check_question"]
    s = t.last_stats
    assert s["mistake_type"] == "area_perimeter" and s["mistake_fields"] == 1
    assert not any(leaks_answer(x, ROW_RU["correct_answer"], ROW_RU["task"]) for x in ans.text().split(". "))


def test_good_diagnosis_untouched():
    t = make(GOOD_RU)
    ans, _ = t.answer(ROW_RU)
    assert ans.diagnosis == GOOD_RU["diagnosis"] and ans.hint_steps == GOOD_RU["hint_steps"]
    assert t.last_stats["mistake_type"] == "area_perimeter" and t.last_stats["mistake_fields"] == 0


def test_kk_junk_replaced(monkeypatch):
    monkeypatch.setenv("TUTOR_TEMPLATE_FILL", "1")
    t = make(JUNK_KK)
    ans, _ = t.answer(ROW_KK)
    assert ans.diagnosis == mistake.TEMPLATES["area_perimeter"]["kk"]["area"]
    assert ans.hint_steps == JUNK_KK["hint_steps"]
    assert language_ok(ans, "kk")


def test_few_own_steps_get_template_step_first():
    t = make({"diagnosis": "Ошибка.", "hint_steps": ["Подумай"], "check_question": "Понял?"})
    ans, _ = t.answer(ROW_RU)
    diag, step = mistake.texts(mistake.detect(ROW_RU["task"], "40 см²", "26 см²"), "ru")
    assert ans.diagnosis == diag and ans.hint_steps[0] == step
    assert 2 <= len(ans.hint_steps) <= 4
    assert t.last_stats["mistake_fields"] == 2


def test_rule_backend_gets_typed_diagnosis():
    t = Tutor(backend="rule", fewshot_k=0)
    ans, _ = t.answer(ROW_RU)
    assert ans.diagnosis == mistake.TEMPLATES["area_perimeter"]["ru"]["area"]


def test_switch_off(monkeypatch):
    monkeypatch.setenv("MISTAKE_HINTS", "0")
    t = make(JUNK_RU)
    ans, _ = t.answer(ROW_RU)
    assert ans.diagnosis == JUNK_RU["diagnosis"]
    assert t.last_stats["mistake_type"] is None and t.last_stats["mistake_fields"] == 0


def test_right_student_and_unknown_type_untouched():
    t = make(JUNK_RU)
    ans, _ = t.answer(dict(ROW_RU, student_answer="40 см²"))
    assert ans.diagnosis != mistake.TEMPLATES["area_perimeter"]["ru"]["area"]
    t = make(JUNK_RU)
    ans, _ = t.answer(dict(ROW_RU, student_answer="45 см²"))
    assert ans.diagnosis == JUNK_RU["diagnosis"]
    assert t.last_stats["mistake_type"] is None


def test_same_answer_with_and_without_counters():
    on, off = make(JUNK_RU), make(JUNK_RU)
    off._tls = None
    for row in (ROW_RU, ROW_KK):
        assert on.answer(row)[0].to_dict() == off.answer(row)[0].to_dict()
