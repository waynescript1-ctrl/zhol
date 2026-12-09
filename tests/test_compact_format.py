"""Режим вывода compact: модель пишет строки, JSON собирает сервис.

Разбор compact -> JSON, грамматика GBNF, обратимость эталонов train.csv, вердикт кода в промпте,
автодетект model.format, проброс --format в рецепт, режим по умолчанию — json.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app import tutor as T  # noqa: E402
from app.tutor import (COMPACT_LIMITS, SYSTEM_PROMPT, SYSTEM_PROMPT_COMPACT, Tutor, TutorAnswer,  # noqa: E402
                       build_messages, compact_grammar, detect_output_mode, parse_compact, parse_output,
                       ref_answer, reference_compact, reference_json, to_compact, user_message)
from train.targets import line_stats, prompt_messages, read_rows, target_text  # noqa: E402

TRAIN = read_rows(ROOT / "data" / "train.csv")


def row(lang="ru", student="5", correct="7"):
    return {"language": lang, "subject": "math", "topic": "дроби", "task": "Сколько будет 3 + 4?",
            "correct_answer": correct, "student_answer": student,
            "ref_diagnosis": "Ты сложил неверно.", "ref_hints": "Запиши слагаемые | Сложи по разрядам",
            "ref_check": "Чему равно 3 + 3?"}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ("TUTOR_OUTPUT", "MODEL_PATH", "MODEL_ID"):
        monkeypatch.delenv(k, raising=False)


# ---------------------------------------------------------------- разбор

def test_parse_valid():
    ans = parse_compact("Диагноз тут.\n- шаг один\n- шаг два\n- шаг три\n? Вопрос?")
    assert ans.to_dict() == {"diagnosis": "Диагноз тут.", "hint_steps": ["шаг один", "шаг два", "шаг три"],
                             "check_question": "Вопрос?"}


def test_parse_crlf_blank_lines_and_spaces():
    ans = parse_compact("\r\n  Диагноз.  \r\n\r\n-  шаг 1 \r\n- шаг 2\r\n\r\n?  Вопрос? \r\n")
    assert ans.to_dict() == {"diagnosis": "Диагноз.", "hint_steps": ["шаг 1", "шаг 2"],
                             "check_question": "Вопрос?"}


def test_parse_extra_lines():
    # строка без маркера — продолжение предыдущего поля; второй вопрос и хвост после вопроса отброшены
    ans = parse_compact("Диагноз\nпродолжение\n- шаг 1\nхвост шага\n- шаг 2\n- 3\n- 4\n- 5\n? В1?\n? В2?\nмусор")
    assert ans.diagnosis == "Диагноз продолжение"
    assert ans.hint_steps == ["шаг 1 хвост шага", "шаг 2", "3", "4", "5"]
    assert ans.check_question == "В1?"


def test_parse_broken():
    assert parse_compact("") is None
    assert parse_compact("   \n\n ") is None
    assert parse_compact('{"diagnosis": "x"}') is None          # JSON — не compact
    ans = parse_compact("Только диагноз")                        # обрезано после первой строки
    assert ans.to_dict() == {"diagnosis": "Только диагноз", "hint_steps": [], "check_question": ""}
    ans = parse_compact("- шаг без диагноза\n-\n? ")             # пустые маркеры не дают полей
    assert ans.to_dict() == {"diagnosis": "", "hint_steps": ["шаг без диагноза"], "check_question": ""}
    ans = parse_compact("Диагноз\n- отрицательное: -5 не ответ\n- - 3 тоже\n? Почему?")
    assert ans.hint_steps == ["отрицательное: -5 не ответ", "- 3 тоже"]


def test_parse_output_accepts_json_in_compact_mode():
    raw = json.dumps({"diagnosis": "Д", "hint_steps": ["a", "b"], "check_question": "В?"}, ensure_ascii=False)
    assert parse_output(raw, "compact").to_dict() == parse_output(raw, "json").to_dict()
    assert parse_output("Д\n- a\n- b\n? В?", "json") is None   # в режиме json строки не разбираются


# ---------------------------------------------------------------- грамматика

def test_grammar_structure():
    for lang in ("ru", "kk"):
        g = compact_grammar(lang)
        rules = dict(line.split(" ::= ", 1) for line in g.strip().splitlines())
        assert set(rules) == {"root", "diag", "step", "check"}
        assert rules["root"] == 'diag "\\n" step step step? step? check'   # 2–4 шага и вопрос
        lim = COMPACT_LIMITS[lang]
        assert rules["diag"].endswith(f'{{1,{lim["diagnosis"] - 1}}}')
        assert rules["step"] == f'"- " [^\\r\\n]{{2,{lim["step"]}}} "\\n"'
        assert rules["check"] == f'"? " [^\\r\\n]{{2,{lim["check"]}}}'
        assert g.count("[") == g.count("]") and g.count('"') % 2 == 0
    assert compact_grammar("xx") == compact_grammar("ru")


def _grammar_regex(lang):
    lim = COMPACT_LIMITS[lang]
    return re.compile(rf'[^\-?{{ \t\r\n][^\r\n]{{1,{lim["diagnosis"] - 1}}}\n'
                      rf'(?:- [^\r\n]{{2,{lim["step"]}}}\n){{2,4}}\? [^\r\n]{{2,{lim["check"]}}}')


def test_limits_cover_p99_of_train():
    stats = line_stats(TRAIN)
    for lang in ("ru", "kk"):
        for field, lim in (("diagnosis", "diagnosis"), ("step", "step"), ("check", "check")):
            assert COMPACT_LIMITS[lang][lim] >= stats[lang][field]["p99"] * 1.2
            assert COMPACT_LIMITS[lang][lim] >= stats[lang][field]["max"]


def test_all_train_targets_match_grammar():
    bad = [r["id"] for r in TRAIN if not _grammar_regex(r["language"]).fullmatch(reference_compact(r))]
    assert not bad


def test_llamacpp_payload(monkeypatch):
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "Д ок\n- a1\n- b1\n? В?"}}]}

    class Req:
        @staticmethod
        def post(url, timeout, json):
            sent.update(json)
            return Resp()

    b = T.LlamaCppBackend.__new__(T.LlamaCppBackend)
    b.requests, b.url, b.max_tokens, b.timeout = Req, "u", 100, 1
    b.generate(row("kk"), [])
    assert "response_format" in sent and "grammar" not in sent          # по умолчанию json
    sent.clear()
    b.output = "compact"
    b.generate(row("kk"), [])
    assert sent["grammar"] == compact_grammar("kk") and "response_format" not in sent
    assert sent["messages"][0]["content"] == SYSTEM_PROMPT_COMPACT


# ---------------------------------------------------------------- эталоны и обучение

def test_reference_roundtrip_2000_rows():
    assert len(TRAIN) == 2000
    for r in TRAIN:
        ref = ref_answer(r)
        back = parse_compact(reference_compact(r))
        assert back.to_dict() == ref.to_dict(), r["id"]
        assert 2 <= len(back.hint_steps) <= 4, r["id"]
        assert back.diagnosis == " ".join(r["ref_diagnosis"].split())
        assert back.check_question == " ".join(r["ref_check"].split())
        assert " | ".join(back.hint_steps) == " ".join(r["ref_hints"].split())


def test_reference_json_unchanged_and_fields_match_where_split_agrees():
    # JSON-цель прежних сборок не меняется; где «|» только разделитель, поля совпадают с compact
    same = 0
    for r in TRAIN:
        js = json.loads(reference_json(r))
        if "|" not in r["ref_hints"].replace(" | ", ""):
            assert js == parse_compact(reference_compact(r)).to_dict(), r["id"]
            same += 1
    assert same > 1900


def test_to_compact_never_breaks_structure():
    ans = TutorAnswer("- ? странный\nдиагноз", ["шаг\nс переносом", "два"], "вопрос\n?")
    back = parse_compact(to_compact(ans))
    assert back.diagnosis == "странный диагноз"
    assert back.hint_steps == ["шаг с переносом", "два"] and back.check_question == "вопрос ?"


def test_verdict_line_by_code():
    wrong, right = row(student="5"), row(student="7")
    assert user_message(wrong) == user_message(right).replace("Ответ ученика: 7", "Ответ ученика: 5")
    assert "Проверка" not in user_message(wrong)                       # json — без изменений
    assert user_message(wrong, "compact").endswith("Проверка: ответ ученика неверный.")
    assert user_message(right, "compact").endswith("Проверка: ответ ученика верный.")
    note = dict(wrong, _lang_note="Пиши по-русски.")
    assert user_message(note, "compact").endswith("неверный.\nПиши по-русски.")


def test_train_targets():
    r = TRAIN[0]
    assert target_text(r) == reference_json(r)
    assert target_text(r, "compact") == reference_compact(r)
    assert prompt_messages(r) == build_messages(r, [])
    assert prompt_messages(r, "compact") == build_messages(r, [], "compact")
    assert prompt_messages(r, "compact")[0]["content"] == SYSTEM_PROMPT_COMPACT
    with pytest.raises(ValueError):
        target_text(r, "yaml")


def test_fewshot_compact():
    msgs = build_messages(row(), [TRAIN[0]], "compact")
    assert msgs[2]["content"] == reference_compact(TRAIN[0])
    assert build_messages(row(), [TRAIN[0]])[0]["content"] == SYSTEM_PROMPT


def test_final_recipe_format(tmp_path, capsys):
    import final_recipe as fr

    assert fr.RECIPE["format"] == "json"
    fr.main(["all", "--work", str(tmp_path), "--dry-run", "--llama-cpp", "x", "--bin", "y"])
    out = capsys.readouterr().out
    assert "--format" not in out.split("train_lora.py", 1)[1].split("\n", 1)[0]
    fr.main(["all", "--work", str(tmp_path), "--dry-run", "--llama-cpp", "x", "--bin", "y",
             "--format", "compact"])
    out = capsys.readouterr().out
    assert "--format compact" in out.split("train_lora.py", 1)[1].split("\n", 1)[0]
    assert "model.format" in out
    fr.write_format(tmp_path / "gguf", "compact", dry=False)
    assert (tmp_path / "gguf" / "model.format").read_text(encoding="utf-8").strip() == "compact"


def test_train_lora_has_format_flag():
    src = (ROOT / "train" / "train_lora.py").read_text(encoding="utf-8")
    assert '"--format"' in src and "model.format" in src and "target_text(row, fmt)" in src


# ---------------------------------------------------------------- режим

def test_default_mode_is_json(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "model.gguf"))   # рядом нет model.format
    assert detect_output_mode() == "json"
    assert Tutor("rule").output == "json"


def test_model_format_file_autodetect(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "model.gguf"))
    (tmp_path / "model.format").write_text("compact\n", encoding="utf-8")
    assert detect_output_mode() == "compact"
    t = Tutor("rule")
    assert t.output == "compact" and t.backend.output == "compact"
    monkeypatch.setenv("TUTOR_OUTPUT", "json")                        # явная переменная сильнее
    assert detect_output_mode() == "json"
    monkeypatch.setenv("TUTOR_OUTPUT", "auto")
    assert detect_output_mode() == "compact"
    (tmp_path / "model.format").write_text("yaml", encoding="utf-8")  # неизвестное значение
    assert detect_output_mode() == "json"


def test_env_switch_and_hf_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "none" / "model.gguf"))
    monkeypatch.setenv("TUTOR_OUTPUT", "compact")
    assert detect_output_mode() == "compact"
    monkeypatch.delenv("TUTOR_OUTPUT")
    (tmp_path / "model.format").write_text("compact", encoding="utf-8")
    monkeypatch.setenv("MODEL_ID", str(tmp_path))
    assert detect_output_mode("hf") == "compact"
    assert detect_output_mode("llamacpp") == "json"


class _Compact:
    output = "json"

    def __init__(self, text):
        self.text = text

    def generate(self, row, fewshot):
        return self.text


def _tutor(text):
    t = Tutor("rule")
    t.backend = _Compact(text)
    t.output = "compact"
    return t


def test_tutor_compact_end_to_end():
    ans, raw = _tutor("Ты сложил разряды неверно.\n- Запиши слагаемые столбиком\n"
                      "- Сложи единицы и десятки\n? Сколько будет 3 + 3?").answer(row())
    assert ans.diagnosis == "Ты сложил разряды неверно."
    assert ans.hint_steps == ["Запиши слагаемые столбиком", "Сложи единицы и десятки"]
    assert ans.check_question == "Сколько будет 3 + 3?"


def test_tutor_compact_checks_still_apply():
    t = _tutor("Правильно будет 7, а не 5.\n- Сложи 3 и 4, получится 7\n- Проверь сложение\n? Ответ 7?")
    ans, _ = t.answer(row())
    assert "7" not in ans.text()                                       # утечки убраны
    assert 2 <= len(ans.hint_steps) <= 4 and ans.check_question
    assert t.last_stats["raw_json_ok"] and t.last_stats["raw_leak_fields"] >= 1


def test_tutor_compact_backend_error_is_not_diagnosis():
    class Boom:
        def generate(self, row, fewshot):
            raise TimeoutError("timeout")

    t = Tutor("rule")
    t.backend, t.output = Boom(), "compact"
    ans, raw = t.answer(row())
    assert raw.startswith("backend error") and "backend" not in ans.diagnosis
