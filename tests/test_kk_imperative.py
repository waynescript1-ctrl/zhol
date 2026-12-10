"""kk-шаги: 3-е лицо -> повелительное на «сен»; флаг merge_train выключен — train-файл бит-в-бит прежний."""

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data" / "synth"))
sys.path.insert(0, str(ROOT / "scripts"))
import kk_imperative as k  # noqa: E402
import merge_train as m  # noqa: E402

FORMS = {
    "тексереді": "тексер", "есептейді": "есепте", "салыстырады": "салыстыр", "қосады": "қос",
    "табады": "тап", "жазады": "жаз", "алады": "ал", "шығарады": "шығар", "көбейтеді": "көбейт",
    "бөледі": "бөл", "ауыстырады": "ауыстыр",
    "жазбайды": "жазба", "қоспайды": "қоспа", "бөлмейді": "бөлме", "тексермейді": "тексерме",
}
VOCAB = frozenset(FORMS.values())


@pytest.mark.parametrize("third,imp", sorted(FORMS.items()))
def test_forms(third, imp):
    assert k.to_imperative(third) == imp
    assert k.kk_imperative_step(f"Нәтижені {third}", VOCAB) == f"Нәтижені {imp}"


def test_keeps_punctuation_and_case():
    assert k.kk_imperative_step("Жауапты тексереді.", VOCAB) == "Жауапты тексер."
    assert k.kk_imperative_step("Санды бөледі ", VOCAB) == "Санды бөл "


@pytest.mark.parametrize("step", [
    "x мәні табылады",                         # страдательный: «табыл» нет в словаре
    "Энергия сақталмайды",                     # без дополнения
    "Нәтиже Паскальмен шығады",                # непереходный
    "Евклид алгоритмі қалдықпен бөлуді қолданады",   # есть подлежащее
    "Сирек ауру қорытынды ықтималдықты айтарлықтай азайтады",
    "Жылу бөлінеді",                           # без дополнения
    "Түбірді тексерген",                       # причастие
    "Түбірді тексер",                          # уже повелительное
    "Нәтижені тексереді ме?",                  # вопрос
    "Нәтижені тексерді",                       # прошедшее
])
def test_untouched(step):
    vocab = VOCAB | {"табыл", "сақталма", "шық", "қолдан", "азайт", "бөлін"}
    assert k.kk_imperative_step(step, vocab) == step


def test_needs_vocab():
    assert k.kk_imperative_step("Нәтижені тексереді", frozenset()) == "Нәтижені тексереді"


def test_default_vocab_from_corpus():
    v = k.default_vocab()
    for w in ("тексер", "есепте", "тап", "жаз", "қос"):
        assert w in v
    assert "табыл" not in v and "бол" not in v


def test_rows_ru_untouched_and_count():
    rows = [
        {"language": "ru", "ref_hints": "Нәтижені тексереді | Проверь ответ"},
        {"language": "kk", "ref_hints": "Нәтижені тексереді | Жауапты жаз | Санды бөледі"},
        {"language": "kk", "ref_hints": ""},
    ]
    out, n = k.apply_rows(rows, VOCAB)
    assert n == 2
    assert out[0] is rows[0]
    assert out[1]["ref_hints"] == "Нәтижені тексер | Жауапты жаз | Санды бөл"
    assert rows[1]["ref_hints"].startswith("Нәтижені тексереді")   # исходник не меняется


def _expected_train_sha() -> str:
    nb = json.loads((ROOT / "kaggle" / "train.ipynb").read_text(encoding="utf-8"))
    src = "".join("".join(c["source"]) for c in nb["cells"])
    return re.search(r"EXPECTED_TRAIN_SHA256 = '([0-9a-f]{64})'", src).group(1)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_flag_off_keeps_f2_hash_and_on_changes(tmp_path, capsys):
    off, on = tmp_path / "off.csv", tmp_path / "on.csv"
    base = ["--train", str(ROOT / "data" / "train.csv"),
            "--synth", str(ROOT / "data" / "synth" / "synth_final.csv"), "--synth-share", "0.3"]
    assert m.main(base + ["--out", str(off)]) == 0
    assert _sha(off) == _expected_train_sha()
    assert m.main(base + ["--out", str(on), "--kk-imperative"]) == 0
    out = capsys.readouterr().out
    n = int(re.search(r"kk-imperative: \S+ kk-\S+ (\d+)", out).group(1))
    assert n > 0 and _sha(on) != _sha(off)
    a, b = m.g.read_csv(off), m.g.read_csv(on)
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    assert diff and all(x["language"] == "kk" for x, _ in diff)
    assert all({c for c in x if x[c] != y[c]} == {"ref_hints"} for x, y in diff)


def test_final_recipe_flag(tmp_path, capsys):
    import final_recipe as fr
    fr.main(["merge", "--work", str(tmp_path), "--dry-run"])
    assert "--kk-imperative" not in capsys.readouterr().out
    fr.main(["merge", "--work", str(tmp_path), "--dry-run", "--kk-imperative"])
    assert "--kk-imperative" in capsys.readouterr().out
