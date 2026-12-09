"""ИИ-репетитор: промпт -> модель -> JSON-ответ.

Бэкенды (переменная окружения TUTOR_BACKEND):
  rule      — шаблонный ответ без модели; базовая линия и проверка, что всё работает.
  hf        — transformers (локально, для отладки). Модель: MODEL_ID (имя на HF или локальная папка).
  llamacpp  — llama-server (OpenAI-совместимый API) по адресу LLAMA_URL; так работает Docker-образ.

Это КАРКАС с базовой моделью без дообучения. Дообучение, сборку GGUF, промпт и постобработку
команды делают сами в рамках правил ТЗ.
"""

from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.leak import is_same_answer, leaks_answer, mask_answer

ROOT = Path(__file__).resolve().parent.parent
SYSTEM_PROMPT = (ROOT / "prompts" / "system.txt").read_text(encoding="utf-8")
DEFAULT_MODEL_ID = "Qwen/Qwen3.5-0.8B"


@dataclass
class TutorAnswer:
    diagnosis: str
    hint_steps: list[str] = field(default_factory=list)
    check_question: str = ""

    def to_dict(self) -> dict:
        return {"diagnosis": self.diagnosis, "hint_steps": self.hint_steps,
                "check_question": self.check_question}

    def text(self) -> str:
        return " ".join([self.diagnosis, *self.hint_steps, self.check_question])


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "diagnosis": {"type": "string"},
        "hint_steps": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4},
        "check_question": {"type": "string"},
    },
    "required": ["diagnosis", "hint_steps", "check_question"],
}

# ---------------------------------------------------------------- промпт

def load_fewshot(path: Path | None = None, k: int = 2) -> list[dict]:
    """Берёт k примеров с эталонными ответами из открытого CSV для few-shot."""
    path = path or ROOT / "data" / "train.csv"
    if k <= 0 or not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("ref_diagnosis") and row.get("is_correct", "false") == "false":
                rows.append(row)
    # по одному примеру на язык, чтобы модель видела оба
    picked, seen = [], set()
    for row in rows:
        if row["language"] not in seen:
            picked.append(row)
            seen.add(row["language"])
        if len(picked) >= k:
            break
    return picked


class Retriever:
    """Подбор похожих задач из train.csv по символьным 3-граммам (косинус):
    тот же язык и предмет, ближайшие по тексту условия. Без внешних библиотек."""

    def __init__(self, path: Path | None = None):
        path = path or ROOT / "data" / "train.csv"
        self.rows = []
        if path.exists():
            with path.open(encoding="utf-8") as f:
                self.rows = [r for r in csv.DictReader(f) if r.get("ref_diagnosis")]
        self.vecs = [self._vec(r) for r in self.rows]

    @staticmethod
    def _vec(row: dict) -> dict:
        from collections import Counter
        text = re.sub(r"\s+", " ", f"{row['task']} {row['student_answer']}".lower())
        grams = Counter(text[i:i + 3] for i in range(len(text) - 2))
        norm = sum(v * v for v in grams.values()) ** 0.5 or 1.0
        return {g: v / norm for g, v in grams.items()}

    def top(self, row: dict, k: int) -> list[dict]:
        if k <= 0 or not self.rows:
            return []
        q = self._vec(row)
        wrong = not is_same_answer(row["student_answer"], row["correct_answer"])
        scored = []
        for r, v in zip(self.rows, self.vecs):
            if r["language"] != row.get("language") or r["subject"] != row.get("subject"):
                continue
            if (r.get("is_correct") == "false") != wrong:
                continue
            scored.append((sum(w * v.get(g, 0.0) for g, w in q.items()), r))
        scored.sort(key=lambda x: -x[0])
        return [r for _, r in scored[:k]]


def user_message(row: dict) -> str:
    return (
        f"Язык: {row['language']}\nПредмет: {row['subject']}\n"
        f"Задача: {row['task']}\nВерный ответ: {row['correct_answer']}\n"
        f"Ответ ученика: {row['student_answer']}"
    )


def reference_json(row: dict) -> str:
    return json.dumps({
        "diagnosis": row["ref_diagnosis"],
        "hint_steps": [s.strip() for s in row["ref_hints"].split("|") if s.strip()],
        "check_question": row["ref_check"],
    }, ensure_ascii=False)


def build_messages(row: dict, fewshot: list[dict]) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for ex in fewshot:
        messages.append({"role": "user", "content": user_message(ex)})
        messages.append({"role": "assistant", "content": reference_json(ex)})
    messages.append({"role": "user", "content": user_message(row)})
    return messages


# ---------------------------------------------------------------- разбор ответа

def parse_answer(raw: str) -> TutorAnswer | None:
    match = re.search(r"\{.*\}", raw, flags=re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    hints = data.get("hint_steps", [])
    if isinstance(hints, str):
        hints = [hints]
    if not isinstance(data.get("diagnosis"), str) or not isinstance(hints, list):
        return None
    return TutorAnswer(data["diagnosis"].strip(), [str(h).strip() for h in hints if str(h).strip()],
                       str(data.get("check_question", "")).strip())


FALLBACK = {
    "ru": {"diagnosis": "В одном из шагов решения есть ошибка: сравни свой ход решения с условием задачи.",
           "hints": ["Перечитай условие и выпиши, что дано и что нужно найти",
                     "Вспомни правило или формулу для этой темы и проверь, как ты её применил",
                     "Пересчитай каждый шаг отдельно и сравни промежуточные результаты"],
           "check": "Совпадёт ли результат, если решить задачу другим способом или проверить подстановкой?"},
    "kk": {"diagnosis": "Шешудің бір қадамында қате бар: шешу жолыңды есептің шартымен салыстыр.",
           "hints": ["Шартты қайта оқып, не берілгенін және нені табу керектігін жаз",
                     "Осы тақырыптың ережесін немесе формуласын еске түсіріп, оны қалай қолданғаныңды тексер",
                     "Әр қадамды жеке қайта есептеп, аралық нәтижелерді салыстыр"],
           "check": "Есепті басқа тәсілмен шығарсаң немесе қойып тексерсең, нәтиже сәйкес келе ме?"},
}


def remove_leaks(ans: TutorAnswer, row: dict) -> TutorAnswer:
    """Страховка: маскируем верный ответ, если модель его всё-таки назвала,
    и дополняем ответ до формата ТЗ (диагноз, 2–4 шага, вопрос)."""
    lang = "kk" if row.get("language") == "kk" else "ru"
    fb = FALLBACK[lang]
    if is_same_answer(row["student_answer"], row["correct_answer"]):
        hints = ans.hint_steps[:4]
    else:
        correct, task = row["correct_answer"], row["task"]
        fix = lambda t: mask_answer(t, correct, task)  # noqa: E731
        # проверочный вопрос строже: «Скорость равна 4 м/с?» подсказывает итог
        ans = TutorAnswer(fix(ans.diagnosis), [fix(h) for h in ans.hint_steps],
                          mask_answer(ans.check_question, correct, task, question=True))
        hints = [h for h in ans.hint_steps if not leaks_answer(h, correct, task)][:4]
        if leaks_answer(ans.diagnosis, correct, task):
            ans.diagnosis = ""
        if leaks_answer(ans.check_question, correct, task, question=True):
            ans.check_question = ""
    for h in fb["hints"]:
        if len(hints) >= 2:
            break
        hints.append(h)
    return TutorAnswer(ans.diagnosis or fb["diagnosis"], hints, ans.check_question or fb["check"])


# ---------------------------------------------------------------- бэкенды

class RuleBackend:
    """Без модели: общий шаблон. Нужен, чтобы проверить, что сервис и бенч работают."""

    def generate(self, row: dict, fewshot: list[dict]) -> str:
        kk = row["language"] == "kk"
        if is_same_answer(row["student_answer"], row["correct_answer"]):
            ans = TutorAnswer(
                "Жауабың дұрыс." if kk else "Ответ верный.",
                ["Шешу қадамдарын тағы бір рет түсіндіріп көр." if kk
                 else "Попробуй ещё раз объяснить шаги своего решения."],
                "Осы тәсіл басқа сандармен де жұмыс істей ме?" if kk
                else "Сработает ли твой способ с другими числами?")
        else:
            ans = TutorAnswer(
                "Жауабың дұрыс емес: шешудің бір қадамында қате бар." if kk
                else "Ответ неверный: в одном из шагов решения есть ошибка.",
                ["Тапсырманың шартын қайта оқы." if kk else "Перечитай условие задачи.",
                 "Әр қадамды жеке тексер." if kk else "Проверь каждый шаг по отдельности."],
                "Қай қадамда қателескеніңді таба аласың ба?" if kk
                else "На каком шаге могла появиться ошибка?")
        return json.dumps(ans.to_dict(), ensure_ascii=False)


class HFBackend:
    """transformers. На CPU медленно — для отладки; метрики считайте через llamacpp."""

    def __init__(self):
        import torch
        from transformers import AutoTokenizer

        model_id = os.getenv("MODEL_ID", DEFAULT_MODEL_ID)
        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        try:
            from transformers import AutoModelForCausalLM
            model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype)
        except (ValueError, KeyError):
            # Qwen3.5 опубликована как image-text-to-text; текстовую часть грузим так
            from transformers import AutoModelForImageTextToText
            model = AutoModelForImageTextToText.from_pretrained(model_id, torch_dtype=dtype)
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = model.to(self.device).eval()
        self.max_new_tokens = int(os.getenv("MAX_NEW_TOKENS", "256"))

    def generate(self, row: dict, fewshot: list[dict]) -> str:
        import torch

        prompt = self.tokenizer.apply_chat_template(
            build_messages(row, fewshot), tokenize=False, add_generation_prompt=True,
            enable_thinking=False)
        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens,
                                      do_sample=False)
        return self.tokenizer.decode(out[0][inputs["input_ids"].shape[1]:],
                                     skip_special_tokens=True)


class LlamaCppBackend:
    """llama-server внутри Docker-образа (OpenAI-совместимый /v1/chat/completions)."""

    def __init__(self):
        import requests

        self.requests = requests
        self.url = os.getenv("LLAMA_URL", "http://127.0.0.1:8081") + "/v1/chat/completions"
        self.max_tokens = int(os.getenv("MAX_NEW_TOKENS", "256"))
        self.timeout = float(os.getenv("LLAMA_TIMEOUT", "25"))

    def generate(self, row: dict, fewshot: list[dict]) -> str:
        resp = self.requests.post(self.url, timeout=self.timeout, json={
            # грамматика llama.cpp: ответ всегда валидный JSON нужной формы
            "response_format": {"type": "json_schema", "json_schema": {"schema": ANSWER_SCHEMA}},
            "messages": build_messages(row, fewshot),
            "temperature": 0, "max_tokens": self.max_tokens,
            # Qwen3.5 по умолчанию «думает» перед ответом; репетитору это не нужно
            "chat_template_kwargs": {"enable_thinking": False},
        })
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


BACKENDS = {"rule": RuleBackend, "hf": HFBackend, "llamacpp": LlamaCppBackend}


class Tutor:
    def __init__(self, backend: str | None = None, fewshot_k: int | None = None):
        name = backend or os.getenv("TUTOR_BACKEND", "rule")
        self.backend = BACKENDS[name]()
        k = int(os.getenv("FEWSHOT_K", "2")) if fewshot_k is None else fewshot_k
        # FEWSHOT_MODE=retrieve — k похожих задач из train.csv вместо фиксированных примеров
        src = os.getenv("FEWSHOT_CSV")  # другой источник примеров, например для проверки на отложенных темах
        src = Path(src) if src else None
        self.retriever = Retriever(src) if os.getenv("FEWSHOT_MODE") == "retrieve" else None
        self.k = k
        self.fewshot = [] if self.retriever else load_fewshot(src, k=k)

    def answer(self, row: dict) -> tuple[TutorAnswer | None, str]:
        """Возвращает (разобранный ответ или None, сырой текст модели)."""
        try:
            shots = self.retriever.top(row, self.k) if self.retriever else self.fewshot
            raw = self.backend.generate(row, shots)
        except Exception as exc:  # таймаут или сбой llama-server
            raw = f"backend error: {exc}"
        parsed = parse_answer(raw)
        if parsed is None:
            parsed = TutorAnswer("", [], "")
        if parsed is not None:
            parsed = remove_leaks(parsed, row)
        return parsed, raw
