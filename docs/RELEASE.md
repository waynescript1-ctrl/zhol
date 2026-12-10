# Сдача: чек-лист

Срок сдачи — 10 декабря 2026, 23:59.

## Проверка образа одной командой

```
make check-image            # полный прогон, около 15–30 минут
LIMIT=10 make check-image   # отладка на 10 записях
```

Скрипт `scripts/check_image.sh` повторяет официальный запуск:

1. `docker build --no-cache`, размер образа не больше 10 ГБ;
2. сеть `evalnet` (`--internal`, создаётся при отсутствии);
3. запуск с `--cpuset-cpus=0-3 --cpus=4 --memory=8g --memory-swap=8g --read-only --tmpfs /tmp:size=512m`;
4. время до ответа `/health` не больше 60 с, из сети нет выхода в интернет;
5. полный бенч из контейнера-клиента в той же сети (на базе того же образа) без `--limit`;
6. `bench/speed.py` внутри контейнера сервиса;
7. проверка, что вне `/tmp` ничего не записано (`docker diff`).

Результат: `BENCH_REPORT.md` и `bench_results.json` в корне, `reports/speed.json`. В конце печатается сводка:
размер, время старта, доли JSON, утечек, языка и запасных ответов, время ответа, медиана ток/с, SHA-256 `models/model.gguf`.
Код возврата ненулевой, если любая проверка не пройдена.

## Перед отправкой формы

- [ ] `models/model.gguf` — тот, что собран рецептом `scripts/final_recipe.py` (v1.2 — локально, RTX 4070); SHA-256 из сводки совпадает с файлом в релизе.
- [ ] В репозитории команды создан релиз GitHub, к нему прикреплён `model.gguf`; ссылка открывается без входа.
- [ ] Репозиторий публичный (или доступ у организаторов).
- [ ] В ноутбуке `kaggle/train.ipynb` в переменной `COMMIT` указан sha коммита, из которого собрана модель; ноутбук доступен организаторам.
- [ ] `make numbers` проходит (цифры в README и docs совпадают с `docs/numbers.json`); при расхождении — обновить `docs/numbers.json` и запустить `python scripts/project_numbers.py apply`, затем снова `make numbers`.
- [ ] `make check-image` прошёл полностью (без `LIMIT`), `BENCH_REPORT.md` из этого прогона закоммичен.
- [ ] В форму отправлены: ссылка на репозиторий, ссылка на релиз с `model.gguf`, ссылка на Kaggle-ноутбук, файл `BENCH_REPORT.md`.

## Финальная сборка: что совпадает бит-в-бит, что нет и почему

Локально и в Kaggle-ноутбуке модель собирает один скрипт, `scripts/final_recipe.py`
(`make final-recipe`; в ноутбуке — параметры `SYNTH_SHARE = 0.3`, `SYNTH_SOURCE`, `REPO_URL`, `COMMIT`):
merge `data/train.csv` с синтетикой (`merge_train.py --synth-share 0.3`) → `train_lora.py` (`ref_share` 0.7: у 0.7 строк `data/train.csv` в сообщении задачи стоит эталон другой записи той же группы, как в образе) → `build_gguf.py`
(Q4_0 с imatrix и слоями `ssm` в Q8_0, отдельно Q8_0, затем `--trim-vocab`: срез словаря Q4_0 тем же `scripts/trim_vocab.py`, что
`make trim-vocab`, с `gguf-py` из llama.cpp `LLAMA_TAG`; результат — `model.gguf`, полный Q4_0 остаётся
`model-q4_0.gguf`). В конце печатаются коммит, sha256 train-файла, размер и sha256 `model.gguf` и полного Q4_0,
версии torch, transformers и peft.

- Совпадает бит-в-бит: train-файл после merge (при том же коммите, то есть тех же `train.csv` и
  `synth_final.csv`), команды и аргументы, версия llama.cpp. Сверять по sha256 train-файла.
- Не совпадает: sha256 `model.gguf` и точные веса. Причина: обучение на разных GPU (Kaggle T4 и локальный),
  разные версии torch и CUDA, порядок операций с плавающей запятой; imatrix и квантование наследуют разницу.
  Сверять по метрикам бенча на `data/check.csv`, а не по sha модели.
- Срез словаря детерминирован: из того же полного Q4_0 и текстов того же коммита получается тот же файл бит-в-бит
  (проверено: шаг среза `build_gguf.py` на F2 `model-q4_0.gguf` с текстами коммита `be5278c` дал sha256
  `9fb48bc3…0166`, как ручной `make trim-vocab`). Список токенов зависит от текстов репозитория (`data/`,
  `prompts/`, `web/*.js`), поэтому на другом коммите число оставленных токенов может отличаться.
- Если файла синтетики нет в коде, обучение идёт только на `data/train.csv`, скрипт пишет об этом
  (`--require-synth` превращает это в ошибку; `train sha256` тогда равен sha256 `data/train.csv`).
- Для проверки, что в релизе лежит именно собранная модель, как и прежде сверяется sha256 `models/model.gguf`
  с файлом релиза и отчётом бенча.

## Автопроверка перед отправкой

```
make release-check REPO=owner/name TAG=v1.2 KAGGLE=user/slug
make release-check OFFLINE=1        # только локальные пункты, без сети
```

Скрипт `scripts/release_check.py` печатает ✓/✗/⚠ по каждому пункту и итог; код возврата 1, если есть ✗. Ничего не скачивает и не меняет.

Локально: лицензия MIT; `BENCH_REPORT.md` закоммичен и снят не на rule-бэкенде; SHA-256 модели из отчёта совпадает с записанным в README или `docs/numbers.json`; в `numbers.json` нет null, `make numbers` чисто; в README и docs не осталось пустых меток; рабочее дерево чистое, HEAD есть в удалённой ветке; нет служебных слов (тот же шаг, что в `make verify`).

Удалённо (анонимно, без токена, таймаут 15 с на запрос): репозиторий открывается без входа; в релизе `TAG` есть `model.gguf` и `model-full.gguf`, каждый больше 300 МБ, а SHA-256 из ответа GitHub совпадает с отчётом (если GitHub не отдал digest, скрипт печатает ⚠ с командой для ручной сверки); README в публичном репозитории ссылается на релиз и на Kaggle; ноутбук открывается без входа, статус последнего запуска берётся из `kaggle kernels status` (без CLI — ⚠). Без сети удалённые пункты дают ⚠, а не падение.

## Состав релиза GitHub

Теги вида `vX.Y`. Файлы релиза (все собираются одним рецептом `scripts/final_recipe.py`, версия llama.cpp зафиксирована в `LLAMA_TAG`):

| файл | что это | откуда |
|---|---|---|
| `model.gguf` | Q4_0 с imatrix, слоями `ssm` в Q8_0 и урезанным словарём ([docs/VOCAB.md](VOCAB.md)), основной файл: идёт в образ и в `make docker-run` | `model.gguf` из Output Kaggle-ноутбука (= `build/gguf/model.gguf` локально) |
| `model-full.gguf` | тот же Q4_0 с полным словарём, из него срезан `model.gguf` | `model-full.gguf` из Output ноутбука (= `build/gguf/model-q4_0.gguf` локально) |
| `SHA256SUMS` | суммы всех файлов выше | `sha256sum model*.gguf > SHA256SUMS` |
| `build_gguf.json`, `trim_vocab.json`, `final_recipe.json`, `BENCH_REPORT.md` | размеры, sha256, калибровка, отчёт среза, коммит и версии, бенч | Output ноутбука |

Числа (размеры, метрики, скорость) в релиз и в описание берутся только из [reports/](../reports/README.md),
`BENCH_REPORT.md` и `docs/numbers.json`; вручную их не переписывать.

Порядок:

1. Прогон `kaggle/train.ipynb` (Run All, [kaggle/README.md](../kaggle/README.md)); `python scripts/kaggle_prepare.py --check` перед запуском.
2. Скачать Output: `kaggle kernels output yako64/ai-tutor-qwen3-5-lora -p out/`.
3. `cd out && sha256sum model*.gguf > SHA256SUMS` (срез словаря уже сделан в ноутбуке, отдельный `make trim-vocab` не нужен).
4. Положить `out/model.gguf` в `models/`, прогнать `make check-image`, закоммитить `BENCH_REPORT.md`; sha256 в отчёте, `docs/numbers.json` и `SHA256SUMS` совпадают (`make numbers`).
5. Создать релиз и прикрепить файлы: `gh release create vX.Y out/model*.gguf out/SHA256SUMS out/build_gguf.json out/trim_vocab.json out/final_recipe.json --title vX.Y`.
6. `make release-check REPO=owner/name TAG=vX.Y KAGGLE=yako64/ai-tutor-qwen3-5-lora`.

Проверка скачанного файла и запуск (как в README):

```
curl -L -o models/model.gguf "$MODEL_URL"
curl -L -o models/SHA256SUMS "$SUMS_URL"
cd models && grep ' model.gguf$' SHA256SUMS | sha256sum -c; cd ..   # macOS: shasum -a 256 -c; Windows: Get-FileHash models/model.gguf -Algorithm SHA256
make docker-run
```

Для сравнения с полным словарём — положить `model-full.gguf` в `models/model.gguf` под этим именем (путь `MODEL_PATH` в образе один) и проверить по `SHA256SUMS` до переименования.
