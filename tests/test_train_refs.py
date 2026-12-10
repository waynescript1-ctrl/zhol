"""Эталон группы в сообщении задачи при обучении (train/targets.py reference_plan, prompt_messages)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.lookup import LookupRetriever, RefIndex  # noqa: E402
from app.tutor import build_messages  # noqa: E402
from train.targets import REF_SHARE, lookup_refs, prompt_messages, reference_plan  # noqa: E402


def mk(i, topic="дроби", et="sum_denominators", lang="ru", ok="false", a=1, b=2):
    return {"id": str(i), "subject": "math", "level": "5", "topic": topic, "language": lang,
            "task": f"Сложите дроби {a}/{b} и {a + 1}/{b + 1}.", "correct_answer": "1",
            "student_answer": "2", "is_correct": ok, "error_type": et,
            "ref_diagnosis": f"Ты сложил знаменатели {i}.", "ref_hints": "Шаг один | Шаг два",
            "ref_check": "Что общего у знаменателей?"}


def train_rows():
    rows = [mk(i, a=i, b=i + 3) for i in range(1, 11)]  # группа из 10 записей
    rows.append(mk(11, topic="проценты", et="wrong_base", a=5, b=7))  # одна запись в группе
    rows.append(mk(12, et="other_type", a=3, b=9))  # та же тема, другой тип ошибки — своя группа
    return rows


def test_reference_is_other_row_of_same_group():
    ref = train_rows()
    plan = reference_plan(ref, ref, share=1.0)
    for row, got in zip(ref, plan):
        if row["id"] in ("11", "12"):
            assert got is None  # во всей группе одна запись — эталона нет
            continue
        assert got is not None and got["id"] != row["id"]
        key = ("topic", "language", "is_correct", "error_type")
        assert all(got[k] == row[k] for k in key)


def test_share_and_synth_rows_without_reference():
    ref = train_rows()
    synth = [mk(500 + i, a=i, b=i + 3) for i in range(1, 6)]  # те же группы, но не из train.csv
    rows = ref + synth
    plan = reference_plan(rows, ref, share=0.7, seed=42)
    assert all(p is None for p in plan[len(ref):])
    assert sum(p is not None for p in plan) == round(0.7 * 10)
    assert plan == reference_plan(rows, ref, share=0.7, seed=42)  # выбор детерминирован по seed
    assert reference_plan(rows, ref, share=0) == [None] * len(rows)
    assert REF_SHARE == 0.7


def test_message_is_the_inference_inline_message(monkeypatch):
    ref = train_rows()
    row, other = ref[0], ref[1]
    for var in ("FEWSHOT_PLACE", "FEWSHOT_INLINE_TASK", "TUTOR_ANALYSIS"):
        monkeypatch.delenv(var, raising=False)
    got = prompt_messages(row, "json", other)
    monkeypatch.setenv("FEWSHOT_PLACE", "inline")
    assert got == build_messages(row, [{**other, "_group": "1"}])  # как в образе
    assert len(got) == 2 and "Опорный разбор" in got[1]["content"]
    assert other["ref_diagnosis"] in got[1]["content"]
    assert row["ref_diagnosis"] not in got[1]["content"]  # свой эталон в промпт не попадает
    monkeypatch.delenv("FEWSHOT_PLACE")
    assert prompt_messages(row, "json") == build_messages(row, [])  # без эталона — как раньше


def test_eval_rows_use_inference_lookup():
    ref = train_rows()
    new = mk(900, a=4, b=7)
    want = LookupRetriever(None, RefIndex(ref)).top(new, 1)
    got = lookup_refs([new], ref)
    assert want and got[0] is not None and got[0]["id"] == want[0]["id"]
    assert lookup_refs([mk(901, lang="kk")], ref) == [None]  # группы на этом языке нет


def test_answer_loss_equals_full_logits_loss():
    """Логиты только в позициях ответа дают тот же лосс, что полный model(..., labels=...)."""
    import pytest
    torch = pytest.importorskip("torch")
    pytest.importorskip("peft")
    pytest.importorskip("transformers")
    from train.train_lora import answer_loss

    class Out:
        def __init__(self, logits):
            self.logits = logits

    class Tiny(torch.nn.Module):  # срез скрытых состояний — как transformers slice_logits_to_keep
        def __init__(self):
            super().__init__()
            torch.manual_seed(0)
            self.emb, self.head = torch.nn.Embedding(50, 8), torch.nn.Linear(8, 50)

        def forward(self, input_ids, attention_mask=None, logits_to_keep=0):
            h = self.emb(input_ids)
            if isinstance(logits_to_keep, torch.Tensor) and logits_to_keep.dtype == torch.bool:
                h = h[logits_to_keep]
            return Out(self.head(h))

    m = Tiny()
    ids = torch.randint(0, 50, (3, 9))
    lab = torch.full((3, 9), -100)
    lab[0, 5:9], lab[1, 3:6], lab[2, 7:9] = ids[0, 5:9], ids[1, 3:6], ids[2, 7:9]
    logits = m(ids).logits
    full = torch.nn.functional.cross_entropy(logits[:, :-1].reshape(-1, 50).float(), lab[:, 1:].reshape(-1),
                                             ignore_index=-100)
    assert torch.allclose(answer_loss(m, ids, lab, torch.ones_like(ids)), full)
