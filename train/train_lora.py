"""LoRA-дообучение Qwen3.5-0.8B на data/train.csv и слияние весов.

Запускается в Kaggle (GPU T4) из ноутбука kaggle/train.ipynb:
  python train/train_lora.py --out /kaggle/working/merged

Модель учится отвечать в формате сервиса без few-shot: системный промпт из
prompts/system.txt и сообщение пользователя из app/tutor.py, ответ — эталонный JSON
из CSV. Лосс считается только по токенам ответа.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoTokenizer, get_cosine_schedule_with_warmup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from train.targets import REF_SHARE, lookup_refs, prompt_messages, reference_plan, target_text  # noqa: E402


def load_model(model_id: str, dtype):
    try:
        from transformers import AutoModelForCausalLM
        return AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype)
    except (ValueError, KeyError):
        from transformers import AutoModelForImageTextToText
        return AutoModelForImageTextToText.from_pretrained(model_id, torch_dtype=dtype)


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("ref_diagnosis")]


def encode(tok, row: dict, max_len: int, fmt: str = "json", ref: dict | None = None) -> dict:
    # fmt=compact: строки «диагноз / - шаг / ? вопрос» и вердикт кода в промпте (train/targets.py);
    # ref — эталон группы в сообщении задачи, как в образе с FEWSHOT_PLACE=inline
    prompt = tok.apply_chat_template(prompt_messages(row, fmt, ref), tokenize=False,
                                     add_generation_prompt=True, enable_thinking=False)
    answer = target_text(row, fmt) + tok.eos_token
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    a_ids = tok(answer, add_special_tokens=False)["input_ids"]
    ids = (p_ids + a_ids)[:max_len]
    labels = ([-100] * len(p_ids) + a_ids)[:max_len]
    return {"input_ids": ids, "labels": labels}


def batches(items: list[dict], bs: int, pad_id: int, shuffle: bool):
    order = list(range(len(items)))
    if shuffle:
        random.shuffle(order)
    for i in range(0, len(order), bs):
        chunk = [items[j] for j in order[i:i + bs]]
        n = max(len(c["input_ids"]) for c in chunk)
        ids = torch.full((len(chunk), n), pad_id)
        lab = torch.full((len(chunk), n), -100)
        att = torch.zeros((len(chunk), n), dtype=torch.long)
        for k, c in enumerate(chunk):
            L = len(c["input_ids"])
            ids[k, :L] = torch.tensor(c["input_ids"])
            lab[k, :L] = torch.tensor(c["labels"])
            att[k, :L] = 1
        yield ids, lab, att


def answer_loss(model, ids, lab, att):
    """Лосс по токенам ответа — то же значение, что model(..., labels=lab).loss (среднее по токенам
    с меткой, логиты в float32), но логиты считаются только в позициях, которые предсказывают токен
    ответа: при словаре 248 тыс. полные логиты длинного промпта (эталон группы в сообщении) не
    помещаются в 12 ГБ видеопамяти."""
    keep = torch.zeros_like(lab, dtype=torch.bool)
    keep[:, :-1] = lab[:, 1:] != -100  # логит позиции t предсказывает токен t+1
    out = model(input_ids=ids, attention_mask=att, logits_to_keep=keep)
    logits = out.logits.reshape(-1, out.logits.shape[-1]).float()
    return torch.nn.functional.cross_entropy(logits, lab[:, 1:][keep[:, :-1]])


@torch.no_grad()
def eval_loss(model, items, bs, pad_id, device) -> float:
    model.eval()
    total, count = 0.0, 0
    for ids, lab, att in batches(items, bs, pad_id, shuffle=False):
        loss = answer_loss(model, ids.to(device), lab.to(device), att.to(device))
        total += loss.item()
        count += 1
    model.train()
    return total / max(count, 1)



def safe_eval(model, items, bs, pad_id, device, tries=4):
    """eval_loss с повтором: сбой сети (лимит запросов к хабу) не должен ронять обучение."""
    import time
    for k in range(tries):
        try:
            return eval_loss(model, items, bs, pad_id, device)
        except Exception as e:  # noqa: BLE001
            print(f"eval retry {k + 1}/{tries}: {type(e).__name__}", flush=True)
            time.sleep(30)
    return float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3.5-0.8B")
    ap.add_argument("--train", default=str(ROOT / "data" / "train.csv"))
    ap.add_argument("--extra", nargs="*", default=[], help="доп. CSV в том же формате")
    ap.add_argument("--eval", default=str(ROOT / "data" / "check.csv"))
    ap.add_argument("--out", default="merged")
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--bs", type=int, default=8)
    ap.add_argument("--grad-accum", type=int, default=2)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--max-len", type=int, default=768)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--format", choices=["json", "compact"], default="json",
                    help="формат ответа модели: json (как раньше) или compact (JSON собирает сервис)")
    ap.add_argument("--ref-share", type=float, nargs="?", const=REF_SHARE, default=0.0,
                    help="доля строк --ref-csv, у которых в сообщении задачи стоит эталон другой записи "
                         f"той же группы, как в образе (FEWSHOT_PLACE=inline); без значения — {REF_SHARE}; "
                         "0 (по умолчанию) — без эталонов, как в v1.1; синтетика всегда без эталона")
    ap.add_argument("--ref-csv", default=str(ROOT / "data" / "train.csv"),
                    help="откуда брать эталоны групп (тот же файл, что FEWSHOT_CSV в образе)")
    # 18 из 24 слоёв Qwen3.5 — линейное внимание (Gated DeltaNet): его проекции называются
    # in_proj_qkv / in_proj_z / in_proj_a / in_proj_b / out_proj, без них эти слои не обучаются
    ap.add_argument("--targets", default="q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj,"
                    "in_proj_qkv,in_proj_z,in_proj_a,in_proj_b,out_proj")
    args = ap.parse_args()

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    tok = AutoTokenizer.from_pretrained(args.model)
    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id

    rows = read_rows(Path(args.train))
    for extra in args.extra:
        rows += read_rows(Path(extra))
    eval_rows = read_rows(Path(args.eval))
    train_refs, eval_refs = [None] * len(rows), [None] * len(eval_rows)
    if args.ref_share > 0:
        ref_rows = read_rows(Path(args.ref_csv))
        train_refs = reference_plan(rows, ref_rows, args.ref_share, args.seed)
        eval_refs = lookup_refs(eval_rows, ref_rows)  # проверочный набор — как в образе: группа по условию
        print(f"ref-share {args.ref_share}: эталон группы у {sum(x is not None for x in train_refs)} "
              f"из {len(rows)} строк train, у {sum(x is not None for x in eval_refs)} из {len(eval_rows)} eval")
    train_items = [encode(tok, r, args.max_len, args.format, ref) for r, ref in zip(rows, train_refs)]
    eval_items = [encode(tok, r, args.max_len, args.format, ref) for r, ref in zip(eval_rows, eval_refs)]
    print(f"format {args.format}")
    print(f"train {len(train_items)}  eval {len(eval_items)}  "
          f"max tokens {max(len(x['input_ids']) for x in train_items)}")

    # T4 не умеет bf16: веса в fp32, вычисления в fp16 через autocast
    model = load_model(args.model, torch.float32).to(device)
    model.config.use_cache = False
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    lora = LoraConfig(r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05, bias="none",
                      target_modules=args.targets.split(","),
                      task_type="CAUSAL_LM")
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.0)
    steps_per_epoch = math.ceil(len(train_items) / args.bs / args.grad_accum)
    total_steps = int(steps_per_epoch * args.epochs)
    sched = get_cosine_schedule_with_warmup(opt, int(total_steps * 0.05), total_steps)
    scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda")

    print(f"eval loss before: {safe_eval(model, eval_items, args.bs, pad_id, device):.4f}")
    step, micro = 0, 0
    model.train()
    while step < total_steps:
        for ids, lab, att in batches(train_items, args.bs, pad_id, shuffle=True):
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=device == "cuda"):
                loss = answer_loss(model, ids.to(device), lab.to(device), att.to(device))
            scaler.scale(loss / args.grad_accum).backward()
            micro += 1
            if micro % args.grad_accum:
                continue
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad(set_to_none=True)
            sched.step()
            step += 1
            if step % 25 == 0:
                print(f"step {step}/{total_steps} loss {loss.item():.4f}", flush=True)
            if step % steps_per_epoch == 0:
                print(f"eval loss step {step}: "
                      f"{safe_eval(model, eval_items, args.bs, pad_id, device):.4f}", flush=True)
                model.save_pretrained(f"{args.out}-adapter")  # чекпоинт LoRA после каждой эпохи
            if step >= total_steps:
                break

    print(f"eval loss after: {safe_eval(model, eval_items, args.bs, pad_id, device):.4f}")
    merged = model.merge_and_unload()
    merged.config.use_cache = True
    merged.save_pretrained(args.out, safe_serialization=True)
    tok.save_pretrained(args.out)
    # формат вывода рядом с весами: сервис (hf) и сборка GGUF берут режим отсюда
    (Path(args.out) / "model.format").write_text(args.format + "\n", encoding="utf-8")
    # конвертеру GGUF нужны исходные конфиги (шаблон чата, препроцессор) — докладываем недостающие
    from huggingface_hub import snapshot_download
    try:
        src = Path(snapshot_download(args.model, allow_patterns=["*.json", "*.jinja", "*.txt"],
                                     local_files_only=True))
    except Exception:  # noqa: BLE001 — нет в кэше: берём из сети
        src = Path(snapshot_download(args.model, allow_patterns=["*.json", "*.jinja", "*.txt"]))
    for f in src.iterdir():
        dst = Path(args.out) / f.name
        # веса и индекс шардов не копируем: снапшот может содержать исходные веса,
        # и конвертер взял бы их вместо дообученных
        if f.suffix not in (".json", ".jinja", ".txt") or f.name.endswith(".index.json"):
            continue
        if f.is_file() and not dst.exists():
            dst.write_bytes(f.read_bytes())
    print(f"saved merged model to {args.out}")


if __name__ == "__main__":
    main()
