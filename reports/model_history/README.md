# Версии модели на отложенных темах

Источник чисел для [docs/MODEL_HISTORY.md](../../docs/MODEL_HISTORY.md) (таблица «Версии»).

| файл | версия | запуск |
|---|---|---|
| `base.json` | базовая Qwen3.5-0.8B, 2 примера в промпте | `bench.run_bench --examples 2` |
| `ho1.json` | LoRA r32, attention+MLP, 2 эпохи, lr 2e-4 | `bench.run_bench --examples 0` |
| `ho2.json` | ho1 + слои Gated DeltaNet | `bench.run_bench --examples 0` |
| `ho3.json` | 1 эпоха, lr 5e-5 | `bench.run_bench --examples 0` |

Дата замеров: 09.12.2026 (базовая — 17:29, ho1 — 18:23, ho2 — 19:01, ho3 — 19:22 по времени файлов).
Машина: Windows, Intel i5-13400F; модели — GGUF Q8_0 в `llama-server`, сервис `TUTOR_BACKEND=llamacpp FEWSHOT_K=0`
(у базовой в промпте 2 примера). Замеры шли при параллельной нагрузке на машине, поэтому время сравнимо грубо.

## Что в файле

- `score_ref` — сводка `python -m bench.score_ref --csv data/synth/holdout_topics.csv bench_results.json --json out.json`
  (поле `summary`: chrF `all`, `language.ru`, `language.kk`, по предметам и по `is_correct`; 354 записи).
- `bench` — метрики `bench.run_bench` (JSON, утечки, язык, среднее и p95 времени). `fallback_count_recomputed` — число
  запасных ответов, пересчитанное `app.tutor.is_fallback` по сохранённым ответам: у базовой версии бенч того дня
  ещё не писал это поле (оно в исходных метриках `null`), у ho1-ho3 пересчёт совпал с метрикой прогона (0).

Сами `bench_results.json` (по 260-340 КБ, с текстами ответов) в git не кладутся: выше этого лежат только метрики.
Файлы собраны из локальных папок `runs/<версия>/bench_results.json`; chrF пересчитан `bench.score_ref` из этих файлов
09.12.2026 при сборке reports, значения совпали с числами документа.

## Как повторить

```bash
# llama-server с моделью версии на порту 8081, затем
FEWSHOT_K=0 TUTOR_BACKEND=llamacpp python -m bench.run_bench --csv data/synth/holdout_topics.csv --examples 0 --out bench_results.json
python -m bench.score_ref --csv data/synth/holdout_topics.csv bench_results.json --json score.json
```

Веса версий (ho1-ho3, базовая) в репозиторий не входят.
