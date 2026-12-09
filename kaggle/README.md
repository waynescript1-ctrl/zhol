# Обучение и сборка model.gguf на Kaggle

`train.ipynb` воспроизводит `model.gguf`: LoRA-дообучение Qwen3.5-0.8B на T4, слияние, сборка GGUF через
`scripts/build_gguf.py` (f16 → imatrix → Q4_0 и Q8_0) и бенч `model.gguf` на `data/check.csv` на CPU тем же
`llama-server`, что в образе.

## Запуск

1. Код берётся из приватного Kaggle Dataset `yako64/zhol-src` (`SOURCE = 'dataset'`): архив коммита и
   `SOURCE_COMMIT.txt` с его sha. Обновить датасет под текущий коммит:

   ```bash
   d=$(mktemp -d) && git archive HEAD | tar x -C "$d" && git rev-parse HEAD > "$d/SOURCE_COMMIT.txt"
   echo '{"id": "yako64/zhol-src", "title": "zhol-src", "licenses": [{"name": "other"}]}' > "$d/dataset-metadata.json"
   kaggle datasets version -p "$d" -r zip -m "$(git rev-parse HEAD)"
   ```

   Либо `SOURCE = 'github'` (+ `BRANCH`/`COMMIT`) — клон публичного репозитория.
2. Ноутбук: `kaggle kernels push -p kaggle` (метаданные в `kernel-metadata.json`: T4, интернет, датасет
   подключён) или в веб-интерфейсе Accelerator — GPU T4, Internet — On, Run All.
3. Результат: `kaggle kernels output yako64/ai-tutor-qwen3-5-lora -p out/`.

## Параметры (первая ячейка)

| параметр | по умолчанию | что это |
|---|---|---|
| `TARGETS` | `q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj` | модули LoRA, рецепт ho1 (без проекций DeltaNet) |
| `EPOCHS`, `LR`, `RANK` | 2, 2e-4, 32 | как в локальном обучении |
| `BS`, `GRAD_ACCUM` | 4, 4 | эффективный батч 16, как локально (там 8 × 2); bs 8 на T4 падает с CUDA OOM (проверено smoke-прогоном, версия 6) |
| `TRAIN_CSV`, `EXTRA_CSV` | `data/train.csv`, `None` | `None` — `data/synth/synth_train.csv`, если он есть в коммите, иначе без доп. данных; синтетика: `EXTRA_CSV = 'data/synth/synth_final.csv'` |
| `QUANT_TYPES` | `q4_0,q8_0` | кванты `build_gguf.py`; Q4_0 становится `model.gguf`, Q8_0 — `model-q8_0.gguf` |
| `CALIB_N` | 300 | записей калибровки imatrix (как по умолчанию в скрипте; ru и kk поровну, seed 42) |
| `SMOKE` | `False` | `True` — проверка всего конвейера: 800 строк, 1 эпоха, 40 записей eval, калибровка `SMOKE_CALIB_N`, бенч 10 записей |
| `LLAMA_TAG` | `b13075` | версия llama.cpp (конвертер и бинарники ubuntu-x64, в том числе `llama-imatrix`, `llama-quantize`, `llama-server`) |

## Результат (Output)

`model.gguf` (Q4_0 с imatrix), `model-q8_0.gguf`, `build_gguf.json` (размеры, sha256 файлов, калибровка),
`lora-adapter/`, `BENCH_REPORT.md`, `bench_results.json`, `llama-server.log`.

## Где sha

- коммит кода: `SOURCE_COMMIT.txt` в датасете; печатается в ячейке 2 (`commit:`) и в последней ячейке,
  попадает в `BENCH_REPORT.md` (строка «Версия»);
- sha256 модели: последняя ячейка (`sha256 :`), `build_gguf.json` (`files.model-q4_0.gguf.sha256` —
  тот же файл, что `model.gguf`) и `BENCH_REPORT.md`.

## Сколько длится

Замер smoke-прогона (версия 7 ноутбука, коммит `62d392e`, T4 + 4 CPU):

| этап | smoke | полный прогон (оценка) |
|---|---|---|
| обучение + слияние + eval | 6.1 мин (800 строк, 1 эпоха, 50 шагов) | ~25–30 мин (2000 строк × 2 эпохи = 250 шагов) |
| сборка GGUF | 5.6 мин, из них imatrix 4.5 мин (40 записей, 12 тыс. токенов, 23 блока по 512) | ~40 мин: imatrix на CPU ~48 с на 4 блока, 300 записей ≈ 88 тыс. токенов ≈ 172 блока ≈ 35 мин |
| бенч на CPU | 10 записей, ~7 с на запись | 100 записей ≈ 12 мин |

Итого полный прогон — порядка 1.5 ч (оценка по smoke, не замер). Если imatrix нужно быстрее — уменьшить
`CALIB_N` (время почти линейно по числу записей); по умолчанию 300, как в `scripts/build_gguf.py`.

Smoke-результат: `model.gguf` Q4_0, 502 138 688 байт (478.9 МиБ), `model-q8_0.gguf` 774.2 МиБ; бенч на 10
записях: JSON 100%, утечки 0%, язык 100%, запасные 0%, задержка средняя 7.0 с, p95 10.5 с.
