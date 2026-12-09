"""Калибровка imatrix в формате вывода модели и пределы длины в JSON-схеме генерации."""
import csv
import json
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import build_gguf  # noqa: E402
from app.tutor import (ANSWER_SCHEMA, COMPACT_LIMITS, build_messages, generation_schema,  # noqa: E402
                       parse_compact, ref_answer, reference_compact, reference_json)
from train.targets import read_rows  # noqa: E402

TRAIN = ROOT / "data" / "train.csv"


class FakeTok:
    chat_template = "<|im_start|>{{ m }}<|im_end|>"
    eos_token = "<|im_end|>"

    def apply_chat_template(self, messages, tokenize, add_generation_prompt, enable_thinking):
        assert not tokenize and add_generation_prompt and enable_thinking is False
        body = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages)
        return body + "<|im_start|>assistant\n"


def _rows(n=6):
    return build_gguf.calib_rows(TRAIN, n, 42)


def test_calib_json_unchanged():
    """json — тот же текст, что собирался до появления --format (build_messages + reference_json)."""
    rows, tok = _rows(), FakeTok()
    old = "".join(tok.apply_chat_template(build_messages(r, []), tokenize=False, add_generation_prompt=True,
                                          enable_thinking=False) + reference_json(r) + "<|im_end|>\n" for r in rows)
    assert build_gguf.calib_text(rows, tok, "json") == old


def test_calib_compact_uses_compact_targets():
    rows, tok = _rows(), FakeTok()
    text = build_gguf.calib_text(rows, tok, "compact")
    chunks = [c for c in text.split("<|im_start|>assistant\n")[1:]]
    assert len(chunks) == len(rows)
    for row, chunk in zip(rows, chunks):
        target = chunk.split("<|im_end|>")[0]
        assert target == reference_compact(row)
        assert not target.lstrip().startswith("{")
        assert parse_compact(target) is not None
    assert "Проверка: ответ ученика" in text           # вердикт, как в сервисе в режиме compact
    assert '"hint_steps"' not in text


def test_calib_format_auto(tmp_path):
    assert build_gguf.calib_format(tmp_path) == "json"
    (tmp_path / "model.format").write_text("compact\n", encoding="utf-8")
    assert build_gguf.calib_format(tmp_path) == "compact"
    assert build_gguf.calib_format(tmp_path, "json") == "json"     # явный флаг важнее файла
    (tmp_path / "model.format").write_text("xml\n", encoding="utf-8")
    assert build_gguf.calib_format(tmp_path) == "json"
    with pytest.raises(SystemExit):
        build_gguf.calib_format(tmp_path, "xml")


def test_cli_has_format_flag():
    src = (ROOT / "scripts" / "build_gguf.py").read_text(encoding="utf-8")
    assert '"--format", default="auto"' in src
    assert "calib_format(merged, args.format)" in src


# ---------------------------------------------------------------- JSON-схема генерации

def test_generation_schema_limits():
    for lang in ("ru", "kk"):
        s = generation_schema(lang)
        jsonschema.Draft202012Validator.check_schema(s)
        lim = COMPACT_LIMITS[lang]
        p = s["properties"]
        assert p["diagnosis"]["maxLength"] == lim["diagnosis"]
        assert p["hint_steps"]["items"]["maxLength"] == lim["step"]
        assert p["check_question"]["maxLength"] == lim["check"]
        assert (p["hint_steps"]["minItems"], p["hint_steps"]["maxItems"]) == (2, 4)
        assert s["required"] == ANSWER_SCHEMA["required"]
    assert generation_schema("xx") == generation_schema("ru")


def test_generation_schema_accepts_all_train_targets():
    """Пределы не должны отсекать эталоны: каждый ответ train.csv проходит схему своего языка."""
    bad = []
    for r in read_rows(TRAIN):
        data = ref_answer(r).to_dict()
        if not jsonschema.Draft202012Validator(generation_schema(r["language"])).is_valid(data):
            bad.append(r["id"])
    assert not bad, bad[:10]


def test_llamacpp_payload_uses_generation_schema():
    import app.tutor as T

    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "{}"}}]}

    class Req:
        @staticmethod
        def post(url, timeout, json):
            sent.update(json)
            return Resp()

    b = T.LlamaCppBackend.__new__(T.LlamaCppBackend)
    b.requests, b.url, b.max_tokens, b.timeout = Req, "u", 100, 1
    with (ROOT / "data" / "check.csv").open(encoding="utf-8") as f:
        row = next(r for r in csv.DictReader(f) if r["language"] == "kk")
    b.generate(row, [])
    assert sent["response_format"]["json_schema"]["schema"] == generation_schema("kk")
