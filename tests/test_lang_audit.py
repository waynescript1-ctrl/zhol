import json
from pathlib import Path

import pytest

from bench.lang_audit import (Vocab, audit_answer, audit_run, calibrate, fix_answer_kk, foreign_words,
                              language_map, load_rows, main, tokens, TRAIN)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def vocab():
    return Vocab.build(load_rows(TRAIN))


@pytest.mark.parametrize("text,words", [
    ("Әр қадамды тексер — это маңызды", ["это"]),
    ("Центростремительное ускорение: a = v²/R", ["Центростремительное", "ускорение"]),
    ("Аргументі меньше 1 болатын логарифм неге кеміледі?", ["меньше"]),
    ("log₂a = log₂b тогда a = b", ["тогда"]),
    ("HF — слабый қышқыл", ["слабый"]),
    ("Кₐ-ны қойып, уравнениены шеш", ["уравнениены"]),
])
def test_russian_in_kk(vocab, text, words):
    assert foreign_words(text, "kk", vocab) == words


@pytest.mark.parametrize("text", [
    "Фотон энергиясын тап: E = hc/λ",
    "12 В кернеуде тізбектен қандай ток жүреді?",
    "15 °C-ты кельвинге айналдыр, кОм мен мкФ-ты ұмытпа",
    "Сен log₂(а) = b формуласын қолдандың",
    "1 кг оттың массасын тап",                       # «от» — казахское «огонь»
    "Алгоритмді интервалда тексер, коэффициентті тап",  # термины с казахскими окончаниями
    "Жылдамдық 5 м/с, уақыт 10 мин",
])
def test_clean_kk(vocab, text):
    assert foreign_words(text, "kk", vocab) == []


@pytest.mark.parametrize("text", [
    "При поиске по маске компьютер перебирает адреса",
    "Если да, найдите корни уравнения",
    "Атомы и ионы в растворе, размер файла в байт",
    "Ответ найден и считан верно",
])
def test_clean_ru(vocab, text):
    assert foreign_words(text, "ru", vocab) == []


@pytest.mark.parametrize("text,words", [
    ("Проверь, что формула верна, және жауапты тап", ["және", "жауапты"]),
    ("Сложи массы атомдар", ["атомдар"]),
])
def test_kazakh_in_ru(vocab, text, words):
    assert foreign_words(text, "ru", vocab) == words


def test_tokens_context():
    kinds = {t.raw: t.kind for t in tokens("12 В, 4-ке, 5 м/с, log₂(а), Ньютон, kg")}
    assert kinds["В"] == "unit" and kinds["ке"] == "suffix" and kinds["м"] == "unit"
    assert kinds["а"] == "unit" and kinds["Ньютон"] == "word" and kinds["kg"] == "latin"


def test_audit_answer_fields(vocab):
    ans = {"diagnosis": "Сен формуланы дұрыс қолдандың.",
           "hint_steps": ["Шартты қайта оқы", "Каждая бөлік 8 адреспен"],
           "check_question": "Нәтиже өзгереді ли?"}
    hits = audit_answer(ans, "kk", vocab)
    assert [(h["field"], h["words"]) for h in hits] == [("hint2", ["Каждая"]), ("check_question", ["ли"])]
    # fix_kk_text убирает «ли» и «каждая» (CALQUES)
    assert [h["field"] for h in audit_answer(fix_answer_kk(ans), "kk", vocab)] == []


def test_calibration_refs_clean(vocab):
    """Эталоны чистые: ложных срабатываний ≤0,5% (по train — без слов самой записи)."""
    extra = [load_rows(ROOT / "data" / "check.csv")]
    cal = calibrate(load_rows(TRAIN), extra, vocab)
    for c in cal.values():
        assert len(c["false"]) <= 0.005 * c["total"]


def test_calibration_detects_injected(vocab):
    """Та же калибровка видит смешение, если подмешать русское слово в казахский эталон."""
    rows = [r for r in load_rows(ROOT / "data" / "check.csv") if r["language"] == "kk"][:20]
    for r in rows:
        r["ref_check"] = r["ref_check"].rstrip("?") + " или нет?"
    cal = calibrate([], [rows], vocab)
    assert len(cal["extra0"]["false"]) == len(rows)


def test_run_and_cli(tmp_path, vocab, capsys):
    rows = load_rows(ROOT / "data" / "check.csv")
    kk = next(r for r in rows if r["language"] == "kk")
    ru = next(r for r in rows if r["language"] == "ru")
    results = {"metrics": {}, "answers": [
        {"id": kk["id"], "answer": {"diagnosis": "Сен қате таптың, это маңызды",
                                    "hint_steps": ["Шартты оқы"], "check_question": "Неге?"}},
        {"id": ru["id"], "answer": {"diagnosis": "Ты ошибся в знаке",
                                    "hint_steps": ["Проверь знак"], "check_question": "Почему?"}},
        {"id": "нет-такого", "answer": None}]}
    path = tmp_path / "bench_results.json"
    path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    langs = language_map(results["answers"], [ROOT / "data" / "check.csv"])
    rep = audit_run(results["answers"], langs, vocab)
    assert rep["per_lang"] == {"kk": [1, 1], "ru": [0, 1]}
    rep2 = audit_run(results["answers"], langs, vocab, fix_kk=True)
    assert rep2["per_lang"]["kk"] == [0, 1]
    out = tmp_path / "rep.json"
    assert main([str(path), "--csv", str(ROOT / "data" / "check.csv"), "--json", str(out)]) == 1
    assert "смешанных записей 1/1" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))
