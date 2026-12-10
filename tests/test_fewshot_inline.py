"""FEWSHOT_PLACE=inline: эталон своей группы идёт в сообщении задачи, пример другой темы — отдельным диалогом."""
from app.tutor import build_messages

ROW = {"language": "ru", "subject": "math", "task": "Найдите 7·8.", "correct_answer": "56", "student_answer": "54"}
REF = {**ROW, "task": "Найдите 6·9.", "correct_answer": "54", "student_answer": "52",
       "ref_diagnosis": "Ты ошибся в таблице умножения.", "ref_hints": "Вспомни 6·9 | Проверь сложением",
       "ref_check": "Сколько будет 6·10?"}


def test_group_reference_goes_inline(monkeypatch):
    monkeypatch.setenv("FEWSHOT_PLACE", "inline")
    msgs = build_messages(ROW, [{**REF, "_group": "1"}])
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "Опорный разбор" in msgs[-1]["content"] and "Ты ошибся в таблице умножения." in msgs[-1]["content"]


def test_other_topic_example_stays_separate_turn(monkeypatch):
    monkeypatch.setenv("FEWSHOT_PLACE", "inline")
    msgs = build_messages(ROW, [REF])
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert "Опорный разбор" not in msgs[-1]["content"]


def test_default_is_separate_turn(monkeypatch):
    monkeypatch.delenv("FEWSHOT_PLACE", raising=False)
    msgs = build_messages(ROW, [{**REF, "_group": "1"}])
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]


def test_topic_base_used_only_without_train_group(monkeypatch, tmp_path):
    """FEWSHOT_LOOKUP_EXTRA: тема, которой нет в train.csv, берёт пример из дополнительной базы
    (без пометки группы — отдельным диалогом); задачи check.csv по-прежнему берут эталон train."""
    import csv
    from app import lookup
    monkeypatch.setenv("FEWSHOT_LOOKUP_EXTRA", "data/synth/synth_final.csv")
    lookup.reset_index()
    try:
        lr = lookup.LookupRetriever(None)
        synth = list(csv.DictReader(open(lookup.ROOT / "data" / "synth" / "synth_final.csv", encoding="utf-8")))
        from app.tutor import student_is_right
        idx = lookup.get_index()
        new = next(r for r in synth if not idx.nearest_rows(r, student_is_right(r), 1) and lr.top(r, 1))
        got = lr.top(new, 1)
        assert got and not got[0].get("_group") and got[0]["topic"] == new["topic"]
        check = next(csv.DictReader(open(lookup.ROOT / "data" / "check.csv", encoding="utf-8")))
        assert lr.top(check, 1)[0].get("_group") == "1"
    finally:
        monkeypatch.delenv("FEWSHOT_LOOKUP_EXTRA")
        lookup.reset_index()


def test_reference_form_check_is_kept():
    """Проверочное задание в форме эталона train.csv остаётся, даже без «?» и с числами условия."""
    from app.tutor import fix_question, is_reference_check
    imperative = "Кемінде бір басқа жолды тауып, оның ұзындығын жауабыңмен салыстыр."
    assert is_reference_check(imperative)
    assert fix_question(imperative, "kk") == imperative
    assert is_reference_check("A38B₁₆ санын екілік жүйеде қалай жазасың?")
    assert not is_reference_check("Проверь себя ещё раз внимательно")
    assert fix_question("Проверь себя ещё раз внимательно", "ru") == ""
