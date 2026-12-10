# Обучение и сборка model.gguf на Kaggle

`train.ipynb` воспроизводит `model.gguf`: LoRA-дообучение Qwen3.5-0.8B на T4, слияние, сборка GGUF через
`scripts/build_gguf.py` (f16 → imatrix → Q4_0 и Q8_0 → срез словаря Q4_0) и бенч `model.gguf` на `data/check.csv`
на CPU тем же `llama-server`, что в образе. `model.gguf` — Q4_0 со срезанным словарём, тот же вид файла, что
идёт в образ и в релиз ([docs/VOCAB.md](../docs/VOCAB.md)); полный Q4_0 лежит рядом как `model-full.gguf`.

## Запуск

Код берётся из публичного репозитория https://github.com/waynescript1-ctrl/zhol по полному sha `COMMIT`
(`git fetch --depth 1 origin COMMIT` и `checkout`; если сервер не отдаёт коммит по sha — полный fetch).
Пустой `COMMIT` — остановка в ячейке 2 с текстом «укажи SHA релиза». Полученный sha печатается (`commit:`)
и сверяется с `COMMIT`.

Запасной путь — Kaggle Dataset с выгрузкой того же коммита (`CODE_DATASET`, подключить через Add Input):
внутри файл `COMMIT`, `VERSION` или `SOURCE_COMMIT.txt` с sha. Ноутбук берёт его, только если git не сработал,
печатает sha из файла и останавливается, если он не равен `COMMIT`.

1. Подставить параметры одной командой (main уже запушен, `model.gguf` релиза и `bench_results.json` полного
   бенча релизной модели под рукой; нужен `pip install nbformat`):

   ```bash
   python scripts/kaggle_prepare.py --model models/model.gguf --bench-json bench_results.json
   ```

   Скрипт ставит `COMMIT` = sha `origin/main` (или `--ref`), проверяет, что `data/synth/synth_final.csv` есть
   в этом коммите (иначе ошибка), считает `EXPECTED_SYNTH_SHA256`, `EXPECTED_TRAIN_SHA256` (шаг `merge` рецепта
   в `git archive` коммита, без GPU), `EXPECTED_SHA256` (sha256 `--model` или `--expected-sha256`),
   `EXPECTED_METRICS` (из `--bench-json`), валидирует ноутбук nbformat, обновляет `dataset_sources` в
   `kernel-metadata.json` и печатает команды загрузки. Сам ничего не загружает. `--check` — только проверка.
2. Закоммитить `kaggle/train.ipynb` и `kaggle/kernel-metadata.json` (коммит ноутбука не меняет код по `COMMIT`),
   `kaggle kernels push -p kaggle` (T4, интернет — в `kernel-metadata.json`) или в веб-интерфейсе
   Accelerator — GPU T4, Internet — On, Run All.
3. Результат: `kaggle kernels output yako64/ai-tutor-qwen3-5-lora -p out/`.

## Синтетика: откуда и почему ошибка, а не пропуск

Рецепт финальной модели — `train.csv` + синтетика модели-учителя с долей 0.3. Без файла синтетики получилась бы
другая модель, поэтому при `SYNTH_SHARE > 0` отсутствие файла — ошибка: ячейка 2 останавливается, шаг `merge`
запускается с `--require-synth`, после него проверяется, что синтетика взята.

Источник по умолчанию — `SYNTH_SOURCE = 'repo'`: `data/synth/synth_final.csv` коммитится в репозиторий и приходит
с клоном по `COMMIT`. Файл небольшой (принятые строки `synth_train.csv` сейчас — около 320 КБ, итоговый набор
не больше), так что отдельный датасет не нужен, а коммит фиксирует и код, и данные одним sha.
Альтернатива — `SYNTH_SOURCE = 'dataset'` и `SYNTH_DATASET = '<владелец>/<slug>'`
(`kaggle_prepare.py --synth-source dataset --synth-dataset ... --synth-file <локальная копия>`); если файл есть
и в коммите, и в датасете, они должны совпадать. `SYNTH_SHARE = 0` — обучение только на `data/train.csv`, явно.


## Параметры (первая ячейка)

| параметр | по умолчанию | что это |
|---|---|---|
| `REPO_URL`, `COMMIT` | URL репозитория, пусто | откуда код; `COMMIT` — полный sha релиза, обязателен |
| `CODE_DATASET` | пусто | запасной Kaggle Dataset с выгрузкой того же коммита |
| `SYNTH_SHARE` | 0.3 | доля синтетики модели-учителя в итоговом train-файле (шаг `merge`) |
| `SYNTH_CSV`, `SYNTH_SOURCE`, `SYNTH_DATASET` | `data/synth/synth_final.csv`, `repo`, пусто | файл синтетики и откуда он (см. выше); нет файла при `SYNTH_SHARE > 0` — ошибка |
| `EXPECTED_SYNTH_SHA256`, `EXPECTED_TRAIN_SHA256` | пусто | sha256 синтетики и train-файла после merge; при несовпадении остановка до обучения |
| `EXPECTED_SHA256` | пусто | sha256 `model.gguf` из релиза; сверка в последней ячейке, несовпадение — не ошибка (см. ниже) |
| `EXPECTED_METRICS`, `METRIC_TOL` | `{}`, 0.02 | доли `json_ok`, `leak`, `lang_ok`, `fallback` релизной модели и допуск; хуже допуска — ошибка |
| `SMOKE` | `False` | `True` — проверка всего конвейера: 800 строк, 1 эпоха, 40 записей eval, калибровка `SMOKE_CALIB_N`, бенч 10 записей; сверки train-файла и метрик пропускаются |
| `LLAMA_TAG` | `b13075` | версия llama.cpp (конвертер, `gguf-py` для среза словаря и бинарники ubuntu-x64, в том числе `llama-imatrix`, `llama-quantize`, `llama-server`) |
| `TRIM_VOCAB` | `True` | срез словаря Q4_0 (`build_gguf.py --trim-vocab`): `model.gguf` = урезанная модель, `model-full.gguf` = полная; `False` — `model.gguf` = полный Q4_0 (`--no-trim-vocab`) |

Остальной рецепт (v1.2: targets `q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj`, 1 эпоха, lr 2e-4, rank 32,
батч 2 × накопление 8 = 16 строк на шаг, `ref_share` 0.7 — у 0.7 строк `data/train.csv` эталон ближайшей другой записи
той же группы в сообщении задачи, как в образе; кванты `q4_0,q8_0`, слои `ssm` в Q8_0, калибровка imatrix 300 записей,
seed 42) лежит в словаре `RECIPE` файла `scripts/final_recipe.py` и в ноутбуке не дублируется. Рецепт v1.1 отличался
двумя эпохами, батчем 4 × 4 и `ref_share` 0 (без эталона в сообщении); с эталоном в сообщении bs 4 не помещается
в 12 ГБ видеопамяти, поэтому батч 2 × 8.

## Единый рецепт: ноутбук и локальная сборка

Ноутбук вызывает `scripts/final_recipe.py` по шагам: `merge` (`data/synth/merge_train.py --synth-share 0.3`
над `data/train.csv` и `SYNTH_CSV`) → `train` (`train/train_lora.py` на объединённом файле, с `--ref-share 0.7 --ref-csv data/train.csv`) → `gguf`
(`scripts/build_gguf.py --trim-vocab`: f16 → imatrix → Q4_0 и Q8_0 → `scripts/trim_vocab.py` с теми же
аргументами, что `make trim-vocab`, и `gguf-py` из клона llama.cpp `LLAMA_TAG`) → `report`. Срез идёт в той же
ячейке сборки, на CPU; токенизатор Qwen3.5 для него берётся из кэша HF, куда он попал при обучении.
Локально те же шаги одной командой:

```bash
make final-recipe LLAMA_CPP=path/to/llama.cpp LLAMA_BIN_DIR=path/to/llama-bin FINAL_ARGS="--require-synth"
# то же без make:
python scripts/final_recipe.py all --work build --llama-cpp path/to/llama.cpp --bin path/to/llama-bin
python scripts/final_recipe.py all --dry-run --llama-cpp x --bin y    # только напечатать команды
```

В конце `report` печатает коммит, sha256 train-файла после merge (и его же с нормализованными переводами
строк), размер и sha256 `model.gguf` (срез) и полного Q4_0 (`model-full.gguf`), версии torch, transformers,
peft; то же пишется в `final_recipe.json`
(в Output ноутбука и в `build/` локально).

## Что совпадает с локальной сборкой, а что нет

| что | совпадает бит-в-бит | почему |
|---|---|---|
| train-файл после merge (sha256) | да | merge не использует случайность без `--shuffle`, отбор синтетики детерминирован, CSV пишется одинаково на любой ОС; совпадает при тех же `data/train.csv` и `synth_final.csv` (то есть при том же коммите) |
| команды и аргументы обучения, версии llama.cpp | да | один скрипт, `RECIPE` и `LLAMA_TAG` |
| `model.gguf` (sha256) | нет | другой GPU (T4 в Kaggle против локального), другие версии torch/CUDA, порядок операций с плавающей запятой и fp16 autocast дают чуть другие веса; imatrix считается на весах, поэтому тоже отличается |
| срез словаря при одном и том же полном Q4_0 | да | список токенов зависит только от файла модели и текстов репозитория по `COMMIT` (`data/`, `prompts/`, `web/*.js`); проверено: шаг среза `build_gguf.py` дал файл, совпавший бит-в-бит с ручным `make trim-vocab` ([docs/VOCAB.md](../docs/VOCAB.md)) |
| метрики бенча на `data/check.csv` | близко, не точно | сравнивать их: доли JSON, утечек, языка, качество; разброс из-за весов |

Поэтому сравнение с локальной сборкой — по sha256 train-файла и по метрикам бенча, а не по sha модели.
Если sha256 train-файла отличается, чаще всего это другой коммит либо файл `.csv` с другими переводами строк
(сравнить вторую строку `sha256 (LF)`).

## Результат (Output)

`model.gguf` (Q4_0 с imatrix и срезанным словарём, идёт в образ), `model-full.gguf` (тот же Q4_0 с полным
словарём), `model-q8_0.gguf`, `build_gguf.json` (размеры, sha256 файлов, калибровка), `trim_vocab.json` (отчёт среза),
`final_recipe.json`, `lora-adapter/`, `BENCH_REPORT.md`, `bench_results.json`, `llama-server.log`.

## Где sha

- коммит кода: параметр `COMMIT`; печатается в ячейке 2 (`commit:`) и в последней ячейке,
  попадает в `BENCH_REPORT.md` (строка «Версия») и `final_recipe.json`;
- sha256 модели: последняя ячейка (`sha256 :` и сверка с `EXPECTED_SHA256`), `build_gguf.json`
  (`files.model.gguf.sha256` — урезанная модель, `files.model-q4_0.gguf.sha256` — полная, она же `model-full.gguf`)
  и `BENCH_REPORT.md`.

Бит-в-бит совпадение `model.gguf` при прогоне на другом GPU не гарантировано (таблица выше): совпадение sha256
доказывает идентичность, несовпадение само по себе не ошибка. Критерий эквивалентности — входы бит-в-бит
(`COMMIT`, синтетика, train-файл) и метрики бенча в пределах `METRIC_TOL`.

## Сколько длится

Замер smoke-прогона (версия 7 ноутбука, коммит `62d392e`, T4 + 4 CPU); столбец оценки посчитан для рецепта v1.1
(2 эпохи, без эталона в сообщении):

| этап | smoke | полный прогон v1.1 (оценка) |
|---|---|---|
| обучение + слияние + eval | 6.1 мин (800 строк, 1 эпоха, 50 шагов) | ~25–30 мин (2000 строк × 2 эпохи = 250 шагов) |
| сборка GGUF | 5.6 мин, из них imatrix 4.5 мин (40 записей, 12 тыс. токенов, 23 блока по 512) | ~40 мин: imatrix на CPU ~48 с на 4 блока, 300 записей ≈ 88 тыс. токенов ≈ 172 блока ≈ 35 мин |
| бенч на CPU | 10 записей, ~7 с на запись | 100 записей ≈ 12 мин |

Итого полный прогон рецепта v1.1 — порядка 1.5 ч (оценка по smoke, не замер). Рецепт v1.2 (1 эпоха, эталон группы
в сообщении): прогон 16 на T4 (10.12, 22:25–23:47, 82 мин) завершён: SHA-256 обучающего файла совпал, метрики бенча эквивалентны релизу; локально на RTX 4070 обучение v1.2
заняло около 28 минут. Если imatrix нужно быстрее — уменьшить
`CALIB_N` (время почти линейно по числу записей); по умолчанию 300, как в `scripts/build_gguf.py`.

Smoke-результат: `model.gguf` Q4_0, 502 138 688 байт (478.9 МиБ), `model-q8_0.gguf` 774.2 МиБ; бенч на 10
записях: JSON 100%, утечки 0%, язык 100%, запасные 0%, задержка средняя 7.0 с, p95 10.5 с.
