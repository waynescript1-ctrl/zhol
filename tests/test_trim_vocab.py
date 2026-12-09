"""Срез словаря GGUF (scripts/trim_vocab.py): логика выбора токенов без модели."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("trim_vocab", ROOT / "scripts" / "trim_vocab.py")
tv = importlib.util.module_from_spec(spec)
sys.modules["trim_vocab"] = tv
spec.loader.exec_module(tv)


def enc(text: str) -> str:
    """Текст -> строка токена байтового BPE (как хранится в GGUF)."""
    return "".join(tv.B2U[b] for b in text.encode("utf-8"))


def test_byte_alphabet_is_bijection():
    assert len(tv.B2U) == 256 and len(set(tv.B2U.values())) == 256
    assert tv.B2U[ord(" ")] == "Ġ"
    assert tv.token_to_text(enc(" привет")) == " привет"


def test_partial_utf8_token_has_no_text():
    assert tv.token_to_text(tv.B2U[0xD0]) is None
    assert tv.token_to_text("☃☃☃") is None  # символы вне алфавита байтов


@pytest.mark.parametrize("text,expected", [
    (" привет", True), ("қазақша", True), (" әріп", True),
    (" the", True), ("of", True), (" tensor", False), (" international", False),
    ("7", True), ("2024", False), (" π", True), (" ∑", True), (" →", True),
    (" ,", True), ("\n\n", True), ("我", False), ("😀", False),
])
def test_reserve_rules(text, expected):
    assert tv.reserve_token(text) is expected


def vocab():
    # символы, слияния и токен, которого нет в merges
    base = [enc(c) for c in "abcd"]
    tokens = base + [enc("ab"), enc("abc"), enc("cd"), enc("zz"), "<|im_end|>", "[PAD9]"]
    types = [1, 1, 1, 1, 1, 1, 1, 1, 3, 5]
    merges = [f"{enc('a')} {enc('b')}", f"{enc('ab')} {enc('c')}", f"{enc('c')} {enc('d')}",
              f"{enc('z')} {enc('z')}"]  # последний даёт 'zz', частей z нет в словаре
    return tokens, types, merges


def test_merge_closure_adds_ancestors():
    tokens, types, merges = vocab()
    pairs = tv.parse_merges(merges)
    abc = tokens.index(enc("abc"))
    keep = tv.merge_closure({abc}, tokens, pairs)
    assert {tokens[i] for i in keep} == {enc("abc"), enc("ab"), enc("a"), enc("b"), enc("c")}


def test_choose_and_remap_are_consistent():
    tokens, types, merges = vocab()
    pairs = tv.parse_merges(merges)
    abc = tokens.index(enc("abc"))
    # в словаре нет байтовых символов, кроме a-d: отбор по тексту и служебным
    keep, stats = tv.choose_tokens(tokens, types, pairs, {abc}, reserve=False)
    assert tokens.index("<|im_end|>") in keep          # служебный остаётся
    assert tokens.index("[PAD9]") not in keep           # неиспользуемый уходит
    assert tokens.index(enc("cd")) not in keep and tokens.index(enc("zz")) not in keep
    order, old2new, nt, nty, nsc, nm = tv.remap_vocab(tokens, types, None, pairs, keep)
    assert nsc is None and len(nt) == len(nty) == len(keep)
    assert nm == [f"{enc('a')} {enc('b')}", f"{enc('ab')} {enc('c')}"]
    assert all(nt.index(x) == old2new[tokens.index(x)] for x in nt)
    assert order == sorted(order)  # относительный порядок id не меняется


def test_trim_gguf_roundtrip(tmp_path):
    gguf = pytest.importorskip("gguf")
    import numpy as np

    tokens, types, merges = vocab()
    n, dim = len(tokens), 32
    src = tmp_path / "in.gguf"
    w = gguf.GGUFWriter(str(src), "qwen35")
    w.add_key_value("tokenizer.ggml.model", "gpt2", gguf.GGUFValueType.STRING)
    w.add_key_value("tokenizer.ggml.tokens", tokens, gguf.GGUFValueType.ARRAY, gguf.GGUFValueType.STRING)
    w.add_key_value("tokenizer.ggml.token_type", types, gguf.GGUFValueType.ARRAY, gguf.GGUFValueType.INT32)
    w.add_key_value("tokenizer.ggml.merges", merges, gguf.GGUFValueType.ARRAY, gguf.GGUFValueType.STRING)
    w.add_key_value("tokenizer.ggml.eos_token_id", 8, gguf.GGUFValueType.UINT32)
    w.add_key_value("tokenizer.ggml.padding_token_id", 8, gguf.GGUFValueType.UINT32)
    emb = np.arange(n * dim, dtype=np.float32).reshape(n, dim)
    w.add_tensor("token_embd.weight", emb)
    w.add_tensor("output_norm.weight", np.ones(dim, dtype=np.float32))
    w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()

    # без токенизатора HF: подменяем выбор текстовых токенов
    class FakeTk:
        def __call__(self, batch, add_special_tokens=False):
            return {"input_ids": [[tokens.index(enc("abc"))] for _ in batch]}

        def __len__(self):
            return n

        def convert_ids_to_tokens(self, i):
            return tokens[i]

    tv.load_hf_tokenizer = lambda name: FakeTk()
    out = tmp_path / "out.gguf"
    res = tv.trim(src, out, gguf_py=None, hf_name="x", text_globs=["tests/test_trim_vocab.py"],
                  reserve=False, report=None)
    assert res["tokens_after"] < n and res["merges_after"] == 2

    r = gguf.GGUFReader(str(out))
    new_tokens = list(r.fields["tokenizer.ggml.tokens"].contents())
    assert len(new_tokens) == res["tokens_after"]
    eos = int(r.fields["tokenizer.ggml.eos_token_id"].contents())
    assert new_tokens[eos] == "<|im_end|>"
    t = next(x for x in r.tensors if x.name == "token_embd.weight")
    assert t.data.shape[0] == len(new_tokens)
    old_row = {tok: emb[i] for i, tok in enumerate(tokens)}
    for i, tok in enumerate(new_tokens):
        assert np.array_equal(np.asarray(t.data)[i], old_row[tok])


def test_template_texts_include_role_words():
    texts = list(tv.template_texts("{{ '<|im_start|>' + message.role }}"))
    assert "{{ '<|im_start|>' + message.role }}" in texts
    assert "<|im_start|>assistant\n" in texts and " system" in texts
    assert list(tv.template_texts(None))  # без шаблона роли всё равно есть
