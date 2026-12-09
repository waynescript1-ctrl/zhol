"""Срез словаря GGUF: убрать из модели токены, которые репетитору не нужны.

У Qwen3.5-0.8B словарь около 248 тысяч токенов, а матрица эмбеддингов общая с выходным
слоем (tied lm_head): на каждом сгенерированном токене считаются логиты по всему словарю.
Скрипт оставляет только нужные токены и вырезает остальные строки матрицы. Квантованные
блоки копируются как есть (строки независимы), метаданные токенизатора пересобираются
согласованно: токены, типы, merges, id служебных токенов.

Что остаётся:
  1. служебные токены (чат-шаблон, <think>, eos/pad и т. д.: всё, что не обычный токен);
  2. 256 байтовых символов GPT-2 (любой текст всегда раскладывается на оставшиеся куски);
  3. все токены, которые даёт токенизатор Qwen3.5 на наших текстах (--texts) и на самом
     чат-шаблоне модели (роли system / user / assistant, служебные слова: без них
     «assistant» распался бы на куски и модель увидела бы другую последовательность токенов);
  4. запас: кириллица (в том числе казахские буквы), латиница до 4 букв в слове, цифры,
     греческий, математические знаки и стрелки, пунктуация и пробельные токены;
  5. все промежуточные токены, из которых по merges собираются оставленные
     (иначе слияние не дойдёт до нужного токена).
Merges, у которых хоть одна часть или результат вырезаны, удаляются.

Запуск:
  python scripts/trim_vocab.py --model in.gguf --out out.gguf
  make trim-vocab MODEL=in.gguf OUT=out.gguf

Нужны gguf-py из llama.cpp (pip install gguf или --gguf-py путь/к/llama.cpp/gguf-py),
numpy и для токенизации текстов transformers с токенизатором Qwen3.5 в локальном кэше
(HF_HUB_OFFLINE=1 выставляется сам). Тесты логики без модели: tests/test_trim_vocab.py.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# типы токенов GGUF (llama.cpp: llama_token_type)
T_NORMAL, T_UNKNOWN, T_CONTROL, T_USER_DEFINED, T_UNUSED, T_BYTE = 1, 2, 3, 4, 5, 6

DEFAULT_TEXT_GLOBS = (
    "data/train.csv", "data/check.csv", "data/synth/*.csv", "data/synth/*.txt",
    "data/synth/prompts/*.txt", "data/eval/*", "data/extra/*.csv", "prompts/*", "web/*.js",
)


# ---------- байтовый алфавит GPT-2 ----------

def bytes_to_unicode() -> dict[int, str]:
    """Таблица GPT-2: байт -> печатный символ (так хранятся токены байтового BPE)."""
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(0xA1, 0xAD)) + list(range(0xAE, 0x100))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {b: chr(c) for b, c in zip(bs, cs)}


B2U = bytes_to_unicode()
U2B = {u: b for b, u in B2U.items()}


def token_to_text(tok: str) -> str | None:
    """Строка токена -> обычный текст; None, если байты не образуют целых символов UTF-8."""
    try:
        return bytes(U2B[c] for c in tok).decode("utf-8")
    except (KeyError, UnicodeDecodeError):
        return None


# ---------- запас: какие токены оставлять по виду ----------

def _is_cyrillic(ch: str) -> bool:
    o = ord(ch)
    return 0x0400 <= o <= 0x052F or 0x1C80 <= o <= 0x1C8F or o == 0x2116  # №


def _is_greek(ch: str) -> bool:
    o = ord(ch)
    return 0x0370 <= o <= 0x03FF or 0x1F00 <= o <= 0x1FFF


def _is_math_or_punct(ch: str) -> bool:
    o = ord(ch)
    if o < 0x80:
        return not ch.isalnum()  # ASCII: пунктуация, пробелы, управляющие
    if 0x2000 <= o <= 0x23FF:  # пунктуация, индексы, валюты, стрелки, математика, технические
        return True
    if 0x25A0 <= o <= 0x25FF or 0x27C0 <= o <= 0x27EF or 0x2980 <= o <= 0x2AFF:
        return True
    if 0x00A0 <= o <= 0x00BF or o in (0x00D7, 0x00F7):  # знаки латиницы-1: °, ±, ², ³, ·, «», ×, ÷
        return True
    if 0x3000 <= o <= 0x303F or o in (0xFF08, 0xFF09):
        return False
    return unicodedata.category(ch)[0] in ("P", "S") and o < 0x3000


def reserve_token(text: str, max_latin: int = 4, max_punct: int = 8) -> bool:
    """Нужен ли токен «про запас» по его виду (text — токен как обычный текст)."""
    body = text.lstrip(" ")
    if not body:
        return len(text) <= max_punct  # пробельные токены
    if all(_is_cyrillic(c) or c in "-'’" for c in body) and any(_is_cyrillic(c) for c in body):
        return True
    if all(c.isdigit() and c.isascii() for c in body):
        return len(body) <= 3
    if all(_is_greek(c) for c in body):
        return True
    if all(c.isascii() and c.isalpha() for c in body):
        return len(body) <= max_latin
    if all(_is_math_or_punct(c) or c.isspace() for c in body):
        return len(body) <= max_punct
    return False


# ---------- тексты проекта ----------

JS_STRING = re.compile(r"""(?:"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`)""")


def iter_texts(paths: list[Path]):
    """Тексты из файлов: ячейки csv, строки-литералы js, остальное целиком."""
    for p in paths:
        suffix = p.suffix.lower()
        try:
            raw = p.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        if suffix == ".csv":
            csv.field_size_limit(1 << 24)
            for row in csv.reader(raw.splitlines(keepends=True)):
                for cell in row:
                    if cell:
                        yield cell
        elif suffix == ".js":
            for m in JS_STRING.finditer(raw):
                s = next(g for g in m.groups() if g is not None)
                if len(s) > 1:
                    yield s
        else:
            for line in raw.splitlines():
                if line.strip():
                    yield line


ROLE_WORDS = ("system", "user", "assistant", "tool", "function", "think")


def template_texts(template: str | None):
    """Тексты самого чат-шаблона и роли, как их кладёт шаблон (токен роли и перевод строки)."""
    if template:
        yield template
        for line in template.splitlines():
            if line.strip():
                yield line
    for w in ROLE_WORDS:
        yield "<|im_start|>" + w + chr(10)
        yield w + chr(10)
        yield " " + w


def expand_globs(root: Path, patterns) -> list[Path]:
    out: list[Path] = []
    for pat in patterns:
        for p in sorted(root.glob(pat)):
            if p.is_file() and p not in out:
                out.append(p)
    return out


# ---------- ядро: выбор токенов ----------

def parse_merges(merges: list[str]) -> list[tuple[str, str]]:
    out = []
    for m in merges:
        left, _, right = m.partition(" ")
        out.append((left, right))
    return out


def merge_closure(keep: set[int], tokens: list[str], pairs: list[tuple[str, str]]) -> set[int]:
    """Добавить промежуточные токены: у каждого оставленного токена — обе части любого merge,
    который его даёт, и так рекурсивно."""
    index = {t: i for i, t in enumerate(tokens)}
    produced: dict[int, list[tuple[int, int]]] = {}
    for left, right in pairs:
        i, j, k = index.get(left), index.get(right), index.get(left + right)
        if i is not None and j is not None and k is not None:
            produced.setdefault(k, []).append((i, j))
    keep = set(keep)
    stack = list(keep)
    while stack:
        k = stack.pop()
        for i, j in produced.get(k, ()):
            for x in (i, j):
                if x not in keep:
                    keep.add(x)
                    stack.append(x)
    return keep


def choose_tokens(tokens: list[str], types: list[int], pairs: list[tuple[str, str]],
                  text_ids: set[int], reserve: bool = True) -> tuple[set[int], dict]:
    keep: set[int] = set()
    stats = {"special": 0, "bytes": 0, "texts": 0, "reserve": 0}
    byte_set = set(B2U.values())
    for i, (tok, ty) in enumerate(zip(tokens, types)):
        if ty not in (T_NORMAL, T_UNUSED):
            keep.add(i)
            stats["special"] += 1
        elif tok in byte_set:
            keep.add(i)
            stats["bytes"] += 1
    n = len(keep)
    keep |= {i for i in text_ids if types[i] == T_NORMAL}
    stats["texts"] = len(keep) - n
    if reserve:
        n = len(keep)
        for i, (tok, ty) in enumerate(zip(tokens, types)):
            if ty == T_NORMAL and i not in keep:
                text = token_to_text(tok)
                if text is not None and reserve_token(text):
                    keep.add(i)
        stats["reserve"] = len(keep) - n
    n = len(keep)
    keep = merge_closure(keep, tokens, pairs)
    stats["closure"] = len(keep) - n
    stats["total"] = len(keep)
    return keep, stats


def remap_vocab(tokens, types, scores, pairs, keep: set[int]):
    """Новые списки токенов, типов, scores и merges; отображение старый id -> новый."""
    order = sorted(keep)
    old2new = {o: n for n, o in enumerate(order)}
    new_tokens = [tokens[o] for o in order]
    new_types = [types[o] for o in order]
    new_scores = [scores[o] for o in order] if scores is not None else None
    kept = set(new_tokens)
    new_merges = [f"{l} {r}" for l, r in pairs if l in kept and r in kept and (l + r) in kept]
    return order, old2new, new_tokens, new_types, new_scores, new_merges


# ---------- чтение и запись GGUF ----------

def import_gguf(gguf_py: str | None):
    candidates = [gguf_py, os.environ.get("GGUF_PY")]
    for c in candidates:
        if c and Path(c).is_dir():
            sys.path.insert(0, str(Path(c)))
    try:
        import gguf  # noqa: F401
    except ImportError:
        sys.exit("gguf-py не найден: pip install gguf или --gguf-py <llama.cpp>/gguf-py")
    return gguf


def load_hf_tokenizer(name: str):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(name)


def token_ids_of_texts(tk, tokens: list[str], texts) -> tuple[set[int], int]:
    """Объединение id токенов по всем текстам (id токенизатора HF совпадают с id в GGUF)."""
    seen: set[int] = set()
    n = 0
    batch: list[str] = []

    def flush():
        nonlocal batch
        if batch:
            for ids in tk(batch, add_special_tokens=False)["input_ids"]:
                seen.update(ids)
            batch = []

    for t in texts:
        batch.append(t)
        n += 1
        if len(batch) >= 256:
            flush()
    flush()
    return {i for i in seen if i < len(tokens)}, n


def check_hf_ids_match(tk, tokens: list[str], sample: int = 3000) -> None:
    step = max(1, len(tokens) // sample)
    for i in range(0, min(len(tokens), len(tk)), step):
        t = tk.convert_ids_to_tokens(i)
        if t != tokens[i] and not tokens[i].startswith("[PAD"):
            sys.exit(f"id {i}: токенизатор HF «{t}», GGUF «{tokens[i]}» — словари не совпадают")


def trim(model: Path, out: Path, *, gguf_py: str | None, hf_name: str, text_globs,
         reserve: bool, report: Path | None, root: Path = ROOT) -> dict:
    gguf = import_gguf(gguf_py)
    import numpy as np

    reader = gguf.GGUFReader(str(model), "r")
    F = reader.fields

    def arr(key):
        f = F.get(key)
        return None if f is None else f.contents()

    tokens = list(arr("tokenizer.ggml.tokens"))
    types = [int(x) for x in arr("tokenizer.ggml.token_type")]
    scores = arr("tokenizer.ggml.scores")
    scores = None if scores is None else [float(x) for x in scores]
    merges = list(arr("tokenizer.ggml.merges") or [])
    if arr("tokenizer.ggml.model") != "gpt2":
        sys.exit("скрипт рассчитан на байтовый BPE (tokenizer.ggml.model = gpt2)")
    n_vocab = len(tokens)
    pairs = parse_merges(merges)

    tk = load_hf_tokenizer(hf_name)
    check_hf_ids_match(tk, tokens)
    files = expand_globs(root, text_globs)
    import itertools
    text_ids, n_texts = token_ids_of_texts(
        tk, tokens, itertools.chain(iter_texts(files), template_texts(arr("tokenizer.chat_template"))))

    keep, stats = choose_tokens(tokens, types, pairs, text_ids, reserve=reserve)
    order, old2new, new_tokens, new_types, new_scores, new_merges = remap_vocab(
        tokens, types, scores, pairs, keep)

    # тензоры со словарной размерностью
    vocab_tensors = [t for t in reader.tensors if n_vocab in [int(x) for x in t.shape]]
    names = {t.name for t in vocab_tensors}
    if names - {"token_embd.weight", "output.weight"}:
        sys.exit(f"неожиданные тензоры со словарной размерностью: {sorted(names)}")
    tied = "output.weight" not in names

    arch = arr("general.architecture")
    writer = gguf.GGUFWriter(str(out), arch)
    for key, f in F.items():
        if key.startswith("GGUF.") or key == "general.architecture":
            continue
        if key == "tokenizer.ggml.tokens":
            writer.add_key_value(key, new_tokens, f.types[0], f.types[1])
        elif key == "tokenizer.ggml.token_type":
            writer.add_key_value(key, new_types, f.types[0], f.types[1])
        elif key == "tokenizer.ggml.scores":
            writer.add_key_value(key, new_scores, f.types[0], f.types[1])
        elif key == "tokenizer.ggml.merges":
            writer.add_key_value(key, new_merges, f.types[0], f.types[1])
        elif key.endswith("_token_id") and key.startswith("tokenizer.ggml."):
            old = int(f.contents())
            if old not in old2new:
                sys.exit(f"{key} = {old}: служебный токен вырезан")
            writer.add_key_value(key, old2new[old], f.types[0])
        elif key.endswith(".vocab_size"):
            writer.add_key_value(key, len(new_tokens), f.types[0])
        elif f.types[0] == gguf.GGUFValueType.ARRAY:
            writer.add_key_value(key, f.contents(), f.types[0], f.types[1])
        else:
            writer.add_key_value(key, f.contents(), f.types[0])
    writer.add_string("trim_vocab.source_tokens", str(n_vocab))

    idx = np.asarray(order, dtype=np.int64)
    for t in reader.tensors:
        data = np.asarray(t.data)
        if t.name in names:
            axis = [int(x) for x in t.shape].index(n_vocab)
            if axis != 1:  # ne[1] = число строк (токенов) в «обычной» матрице эмбеддингов
                sys.exit(f"{t.name}: словарь не по второй оси shape {list(t.shape)}")
            data = data[idx]
        writer.add_tensor(t.name, data, raw_dtype=t.tensor_type)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file(progress=False)
    writer.close()

    res = {
        "model": str(model), "out": str(out), "tied_embeddings": tied,
        "tokens_before": n_vocab, "tokens_after": len(new_tokens),
        "merges_before": len(merges), "merges_after": len(new_merges),
        "text_files": len(files), "text_pieces": n_texts, "text_token_ids": len(text_ids),
        "kept_by": stats,
        "bytes_before": model.stat().st_size, "bytes_after": out.stat().st_size,
    }
    if report:
        report.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="исходный GGUF (Q4_0 и т. п.)")
    ap.add_argument("--out", required=True, help="куда записать GGUF со срезанным словарём")
    ap.add_argument("--gguf-py", help="каталог gguf-py из llama.cpp, если пакет gguf не установлен")
    ap.add_argument("--hf-name", default="Qwen/Qwen3.5-0.8B", help="токенизатор HF (из локального кэша)")
    ap.add_argument("--texts", nargs="*", default=list(DEFAULT_TEXT_GLOBS),
                    help="маски файлов с текстами относительно корня проекта")
    ap.add_argument("--no-reserve", action="store_true", help="не добавлять запас по виду токена")
    ap.add_argument("--report", help="записать итог в JSON")
    a = ap.parse_args(argv)
    res = trim(Path(a.model), Path(a.out), gguf_py=a.gguf_py, hf_name=a.hf_name,
               text_globs=a.texts, reserve=not a.no_reserve,
               report=Path(a.report) if a.report else None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
