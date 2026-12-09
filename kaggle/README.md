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

   Переключение на GitHub, когда репозиторий станет публичным: в первой ячейке
   `SOURCE = 'github'`, `REPO = 'https://github.com/<владелец>/<имя>.git'`, `BRANCH = 'main'` и
   `COMMIT = '<полный sha коммита, из которого собирается модель>'`. Ноутбук клонирует репозиторий,
   делает `git checkout COMMIT` и печатает полученный sha (`commit:`). Датасет `dataset_sources` в
   `kernel-metadata.json` при этом не нужен. Для финального прогона `COMMIT` задавать всегда; при
   `SOURCE = 'dataset'` заданный `COMMIT` сверяется с `SOURCE_COMMIT.txt`, при несовпадении остановка.
2. Ноутбук: `kaggle kernels push -p kaggle` (метаданные в `kernel-metadata.json`: T4, интернет, датасет
   подключён) или в веб-интерфейсе Accelerator — GPU T4, Internet — On, Run All.
3. Результат: `kaggle kernels output yako64/ai-tutor-qwen3-5-lora -p out/`.

## Параметры (первая ячейка)

| параметр | по умолчанию | что это |
|---|---|---|
| `SOURCE`, `DATASET`, `REPO`, `BRANCH`, `COMMIT` | `dataset`, `yako64/zhol-src`, URL репозитория, `main`, пусто | откуда код и какой коммит (см. выше) |
| `SYNTH_SHARE` | 0.3 | доля синтетики модели-учителя в итоговом train-файле (`data/synth/merge_train.py --synth-share`) |
| `SYNTH_CSV` | `data/synth/synth_final.csv` | файл синтетики; если его нет в коде, обучение идёт только на `data/train.csv`, ноутбук и скрипт пишут об этом явно |
| `SMOKE` | `False` | `True` — проверка всего конвейера: 800 строк, 1 эпоха, 40 записей eval, калибровка `SMOKE_CALIB_N`, бенч 10 записей |
| `LLAMA_TAG` | `b13075` | версия llama.cpp (конвертер и бинарники ubuntu-x64, в том числе `llama-imatrix`, `llama-quantize`, `llama-server`) |

Остальной рецепт (targets `q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj`, 2 эпохи, lr 2e-4, rank 32,
батч 4 × 4 = 16 — bs 8 на T4 падает с CUDA OOM, кванты `q4_0,q8_0`, калибровка imatrix 300 записей, seed 42)
лежит в словаре `RECIPE` файла `scripts/final_recipe.py` и в ноутбуке не дублируется.

## Единый рецепт: ноутбук и локальная сборка

Ноутбук вызывает `scripts/final_recipe.py` по шагам: `merge` (`data/synth/merge_train.py --synth-share 0.3`
над `data/train.csv` и `SYNTH_CSV`) → `train` (`train/train_lora.py` на объединённом файле) → `gguf`
(`scripts/build_gguf.py`: f16 → imatrix → Q4_0 и Q8_0) → `report`. Локально те же шаги одной командой:

```bash
make final-recipe LLAMA_CPP=path/to/llama.cpp LLAMA_BIN_DIR=path/to/llama-bin FINAL_ARGS="--require-synth"
# то же без make:
python scripts/final_recipe.py all --work build --llama-cpp path/to/llama.cpp --bin path/to/llama-bin
python scripts/final_recipe.py all --dry-run --llama-cpp x --bin y    # только напечатать команды
```

В конце `report` печатает коммит, sha256 train-файла после merge (и его же с нормализованными переводами
строк), sha256 `model.gguf`, версии torch, transformers, peft; то же пишется в `final_recipe.json`
(в Output ноутбука и в `build/` локально).

## Что совпадает с локальной сборкой, а что нет

| что | совпадает бит-в-бит | почему |
|---|---|---|
| train-файл после merge (sha256) | да | merge не использует случайность без `--shuffle`, отбор синтетики детерминирован, CSV пишется одинаково на любой ОС; совпадает при тех же `data/train.csv` и `synth_final.csv` (то есть при том же коммите) |
| команды и аргументы обучения, версии llama.cpp | да | один скрипт, `RECIPE` и `LLAMA_TAG` |
| `model.gguf` (sha256) | нет | другой GPU (T4 в Kaggle против локального), другие версии torch/CUDA, порядок операций с плавающей запятой и fp16 autocast дают чуть другие веса; imatrix считается на весах, поэтому тоже отличается |
| метрики бенча на `data/check.csv` | близко, не точно | сравнивать их: доли JSON, утечек, языка, качество; разброс из-за весов |

Поэтому сравнение с локальной сборкой — по sha256 train-файла и по метрикам бенча, а не по sha модели.
Если sha256 train-файла отличается, чаще всего это другой коммит либо файл `.csv` с другими переводами строк
(сравнить вторую строку `sha256 (LF)`).

## Результат (Output)

`model.gguf` (Q4_0 с imatrix), `model-q8_0.gguf`, `build_gguf.json` (размеры, sha256 файлов, калибровка),
`final_recipe.json`, `lora-adapter/`, `BENCH_REPORT.md`, `bench_results.json`, `llama-server.log`.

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
