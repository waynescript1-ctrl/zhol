# Жол — офлайн ИИ-репетитор на Qwen3.5-0.8B

Репетитор разбирает неверный ответ ученика по задаче ЕНТ или первого курса и ведёт к решению, не называя верный ответ.

- **Что:** по задаче, верному ответу и ответу ученика модель возвращает диагноз ошибки, 2–4 шага к решению и проверочный вопрос. Работает без интернета, на CPU.
- **Для кого:** школьники 11 класса и студенты первого курса; математика, физика, химия, информатика на русском и казахском.
- **Главный результат:** утечек верного ответа — <!--n:leak_rate_ours-->[ЦИФРА]<!--/n-->, корректный JSON — <!--n:json_ok_ours-->[ЦИФРА]<!--/n-->, среднее время ответа — <!--n:latency_mean_ours-->[ЦИФРА]<!--/n--> с в контейнере 4 CPU / 8 ГБ.

Пример ответа:

```json
{"diagnosis": "Ты сложил отдельно числители и знаменатели.",
 "hint_steps": ["Дроби складывают только с одинаковым знаменателем",
                "Найди наименьшее число, которое делится и на 3, и на 4",
                "Приведи обе дроби к этому знаменателю и сложи числители"],
 "check_question": "Сколько получится 1/2 + 1/2 твоим способом? Похоже на правду?"}
```

## Ключевые метрики

Бенч `bench/run_bench.py` на `data/check.csv` (100 записей), контейнер 4 CPU / 8 ГБ. Полный отчёт — `BENCH_REPORT.md`.

| Метрика | Базовая Qwen3.5-0.8B | Наша (LoRA + сервис) |
| --- | --- | --- |
| Корректный JSON | <!--n:json_ok_base-->[ЦИФРА]<!--/n--> | <!--n:json_ok_ours-->[ЦИФРА]<!--/n--> |
| Утечки ответа | <!--n:leak_rate_base-->[ЦИФРА]<!--/n--> | <!--n:leak_rate_ours-->[ЦИФРА]<!--/n--> |
| Язык записи соблюдён | <!--n:lang_ok_base-->[ЦИФРА]<!--/n--> | <!--n:lang_ok_ours-->[ЦИФРА]<!--/n--> |
| Среднее время ответа, с | <!--n:latency_mean_base-->[ЦИФРА]<!--/n--> | <!--n:latency_mean_ours-->[ЦИФРА]<!--/n--> |
| Скорость генерации, ток/с | <!--n:tps_base-->[ЦИФРА]<!--/n--> | <!--n:tps_ours-->[ЦИФРА]<!--/n--> |
| Качество ответов, ru | <!--n:quality_ru_base-->[ЦИФРА]<!--/n--> | <!--n:quality_ru_ours-->[ЦИФРА]<!--/n--> |
| Качество ответов, kk | <!--n:quality_kk_base-->[ЦИФРА]<!--/n--> | <!--n:quality_kk_ours-->[ЦИФРА]<!--/n--> |

## Как это работает

```
POST /tutor → нормализация входа → промпт → llama-server (json_schema)
  → разбор / достройка JSON → проверка языка (один повтор) → маскировка утечек
  → запасные поля → JSON {diagnosis, hint_steps, check_question}
```

Каждый шаг с файлом и функцией — в [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

- `app/server.py` — HTTP-сервис (FastAPI): `POST /tutor`, `GET /health`, веб-интерфейс на `/`.
- `app/tutor.py` — промпт, обращение к модели, разбор и достройка JSON, язык, запасной ответ.
- `app/leak.py` — поиск верного ответа в тексте и его маскировка.
- `docker/entrypoint.sh` — запускает `llama-server` с `models/model.gguf`, ждёт готовности и запускает сервис на порту 8000.

## Что сделано сверх шаблона

**Надёжность ответа**

- **Всегда 200 и формат ТЗ.** `POST /tutor` разбирает тело вручную (`normalize_row` в `app/server.py`): числа, `null`, лишние и пропущенные поля, битый JSON и чужой Content-Type не дают 422. Язык приводится к `kk`/`ru` (`KK`, `kz`, `қаз`, `Russian`…), а если он не указан или непонятен, определяется по тексту задачи. Любое исключение внутри даёт запасной ответ на языке записи.
- **Язык ответа проверяется.** Если ответ не на языке записи, генерация повторяется один раз с пометкой языка. Повтор делается только если укладывается в бюджет времени; иначе на запасной текст заменяются лишь поля не на том языке (`Tutor.answer`, `force_language`).
- **Достройка обрезанного JSON.** Если ответ упёрся в `max_tokens`, `repair_truncated` оставляет закрытые поля и закрытые шаги и дописывает скобки; недостающее добирается из запасных полей.
- **Бюджет времени.** `TUTOR_TIME_BUDGET` ограничивает генерацию вместе с повтором; таймаут запроса к `llama-server` — `LLAMA_TIMEOUT`. Сбой или таймаут не роняет сервис.
- **Контейнер не стартует вслепую.** Если нет модели, нет `llama-server`, он упал при загрузке или не ответил на `/health` за `LLAMA_WAIT` секунд, `docker/entrypoint.sh` пишет причину в stderr и выходит с кодом 1, а не поднимает сервис с одним запасным ответом. Если `models/model.gguf` нет, но в образе есть базовая модель, запускается она — с предупреждением в stderr.
- **JSON-схема в llama-server.** Запрос идёт с `response_format: json_schema` (`ANSWER_SCHEMA`): `diagnosis`, `hint_steps` (2–4 строки), `check_question`. Рассуждения Qwen3.5 отключены (`enable_thinking: false`), температура 0.

**Защита от утечек**

- **Маскировка вместо удаления.** `mask_answer` заменяет названный верный ответ на «…» и сохраняет остальной текст; шаг, где ответ остался, отбрасывается; проверочный вопрос проверяется строже («Скорость равна 4 м/с?» подсказывает итог). Число из условия утечкой считается, только когда названо итогом («ответ», «получится», «=» в конце предложения), иначе шаги потеряли бы данные задачи.
- **Расширенные формы записи ответа** (`app/leak.py`): другая запись числа (`0,61` и `0.610`, `−512` и `минус 512`, `65 499`), дроби `14/24`, смешанные `5 1/3` и `\frac{16}{3}`, степени `2^9` и `10⁻³`, десятичное приближение дроби (`7/12 ≈ 0,583`) и дробь, округлённая до k знаков, интервалы `(−4; 28)`, `−4 < x < 28`, «от −4 до 28». Известные открытые случаи — в `tests/LEAK_FINDINGS.md`.

**Данные и проверка**

- **Свыше 350 тестов** (`pytest`): формат и язык ответа, любые тела запроса, обрезанный JSON, бюджет времени, маскировка утечек, entrypoint и флаги Makefile.
- **Проверка на отложенных темах.** `train/split_topics.py` целиком откладывает по две темы на предмет (обе языковые версии): `data/synth/holdout_topics.csv` для проверки, `data/synth/train_minus_holdout.csv` для обучения. Так видно, обобщает ли модель на темы, которых не видела.
- **Банк задач на 40 новых тем.** `data/synth/gen_tasks.py` генерирует `data/synth/tasks_new_topics.csv`: условия на ru и kk, верный ответ считает код, типичные ошибки ученика помечены `error_type`. Эталонные разборы к ним строит `data/synth/gen_refs.py` через модель-учителя с фильтрами (формат, длина, утечка, язык, стиль); подробности — в `data/synth/README.md`.
- **Замер скорости в ток/с.** `bench/speed.py` считает токены ответа и время на запись, итог — медиана. Рядом `bench/score_ref.py` (близость к эталону, chrF) и `bench/analyze.py` (разбор по предмету, языку и верности ответа).

**Модель и интерфейс**

- **LoRA-дообучение.** `train/train_lora.py` учит модель отвечать нужным JSON без примеров в промпте: системный промпт и сообщение пользователя те же, что в сервисе, лосс только по токенам ответа. Адаптер сливается с весами, Kaggle-ноутбук собирает `model.gguf`.
- **Подбор похожих задач.** `FEWSHOT_MODE=retrieve` подставляет в промпт `FEWSHOT_K` решённых задач того же языка и предмета, ближайших по символьным 3-граммам. Без внешних библиотек; в образе выключено (`FEWSHOT_K=0`).
- **Веб-интерфейс.** `web/` и `app/demo.py`: казахский и русский, примеры задач или своя задача, повторная проверка ответа ученика, время каждого ответа.
  - Два режима: «Объяснить» — ошибка и путь решения сразу; «Сократ» — сначала вопрос, подсказки по одной.
  - Знакомство при первом входе: имя, класс или группа, цель и тон общения (Дос, Ұстаз, Кратко). Данные хранятся только в браузере.
  - Верный ответ примера остаётся на сервере: страница получает только номер задачи.

## Собрать и проверить

Нужны Docker, `make` и Python с `pip install -r requirements.txt` (для бенча).

0. Скачайте `model.gguf` из релиза и положите в `models/model.gguf`. Релиз: <!--n:release_url-->[ССЫЛКА]<!--/n-->

```bash
curl -L -o models/model.gguf "$MODEL_URL"   # MODEL_URL — ссылка на model.gguf из релиза
```

1. Собрать образ:

```bash
make docker-build
```

2. Запустить с лимитами оценки. `make docker-run` выполняет `docker run --rm --cpus=4 --cpuset-cpus=0-3 --memory=8g --memory-swap=8g --read-only --tmpfs /tmp:size=512m -p 8000:8000`: 4 ядра, 8 ГБ без свопа, корневая файловая система только для чтения.

```bash
make docker-run
```

3. В другом терминале прогнать бенч на `data/check.csv`, он запишет `BENCH_REPORT.md` (и копию в `reports/`):

```bash
make docker-bench
```

4. Тесты (модель не нужна):

```bash
pip install -r requirements-dev.txt
python -m pytest
```

5. Скорость в ток/с. `make speed` обращается и к сервису (:8000), и к `llama-server` (:8081), поэтому подходит для локального запуска. В контейнере `llama-server` слушает только внутри, так что против образа скрипт (только стандартная библиотека) запускают внутри:

```bash
docker cp bench/speed.py <container>:/tmp/speed.py
docker cp data/check.csv <container>:/tmp/check.csv
docker exec -w /srv/tutor <container> python3 /tmp/speed.py --csv /tmp/check.csv --json /tmp/speed.json
```

Запрос к сервису:

```bash
curl -s localhost:8000/tutor -H 'Content-Type: application/json' -d '{
  "subject": "math", "language": "ru", "task": "Вычислите 1/3 + 1/4",
  "correct_answer": "7/12", "student_answer": "2/7"}'
```

Без Docker и без модели: `make bench` (шаблонный rule-бэкенд), `make serve` (сервис на :8000), `make check` (быстрая проверка на 5 записях). Без `models/model.gguf` контейнер запустит базовую модель из образа (`/opt/models/base.gguf`).

Проверка на отложенных темах (нужен запущенный `llama-server` с моделью, обученной на `train_minus_holdout.csv`):

```bash
python -m train.split_topics
TUTOR_BACKEND=llamacpp python -m bench.run_bench --csv data/synth/holdout_topics.csv
python -m bench.score_ref --csv data/synth/holdout_topics.csv bench_results.json
python -m bench.analyze --csv data/synth/holdout_topics.csv bench_results.json
```

Если включён подбор примеров, добавьте `FEWSHOT_MODE=retrieve FEWSHOT_CSV=data/synth/train_minus_holdout.csv`: иначе примеры берутся из `data/train.csv`, где отложенные темы есть.

Цифры в README и `docs/` подставляются из `docs/numbers.json` скриптом `scripts/project_numbers.py`; проверка — `make numbers`.

## Переменные окружения

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `TUTOR_BACKEND` | `rule` в коде, `llamacpp` в образе | `rule` — шаблон без модели, `hf` — transformers, `llamacpp` — `llama-server` |
| `MODEL_PATH` | `/srv/tutor/models/model.gguf` в образе | GGUF для `llama-server` |
| `BASE_MODEL_PATH` | `/opt/models/base.gguf` в базовом образе | запасная модель, если нет `MODEL_PATH` |
| `LLAMA_URL` | `http://127.0.0.1:8081` | адрес `llama-server` для сервиса |
| `LLAMA_THREADS` | `4`, но не больше доступных ядер | потоки `llama-server` (`-t`) |
| `LLAMA_CTX` | `2048` | контекст (`-c`) |
| `LLAMA_PARALLEL` | `1` | параллельные слоты (`-np`) |
| `LLAMA_EXTRA` | пусто | дополнительные флаги `llama-server` |
| `LLAMA_WAIT` | `60` | сколько секунд ждать загрузку модели, потом выход с кодом 1 |
| `LLAMA_BIN` | `/app/llama-server` | путь к `llama-server` |
| `LLAMA_SERVER_HOST`, `LLAMA_SERVER_PORT` | `127.0.0.1`, `8081` | где слушает `llama-server` (`scripts/llama_server_args.sh`) |
| `LLAMA_MAX_TOKENS` | `320` (запасная — `MAX_NEW_TOKENS`) | максимум токенов ответа |
| `LLAMA_TIMEOUT` | `25` | таймаут запроса к `llama-server`, секунды |
| `TUTOR_TIME_BUDGET` | `20` | общий бюджет на генерацию и повтор, секунды |
| `FEWSHOT_K` | `2` в коде, `0` в образе | число примеров в промпте |
| `FEWSHOT_MODE` | не задано | `retrieve` — подбор похожих задач вместо фиксированных |
| `FEWSHOT_CSV` | `data/train.csv` | другой источник примеров |
| `MODEL_ID`, `MAX_NEW_TOKENS` | `Qwen/Qwen3.5-0.8B`, `256` | только для бэкенда `hf` |

## Дообучение

Ноутбук: https://www.kaggle.com/code/yako64/ai-tutor-qwen3-5-lora (копия — `kaggle/train.ipynb`, метаданные — `kaggle/kernel-metadata.json`). Kaggle, GPU T4, Internet On, «Run All».

**Конфиг** — первая ячейка кода, остальное берётся из неё:

| Параметр | Значение | Что делает |
| --- | --- | --- |
| `REPO`, `BRANCH` | репозиторий проекта, `main` | что клонировать |
| `COMMIT` | пусто | пусто — последний коммит `BRANCH`; sha — воспроизводимый прогон |
| `LLAMA_TAG` | `b13075` | версия llama.cpp, та же, что в базовом образе |
| `EPOCHS`, `LR`, `BS`, `GRAD_ACCUM`, `RANK` | `2`, `2e-4`, `4`, `4`, `32` | передаются в `train/train_lora.py` |
| `TRAIN_CSV` | `data/train.csv` | основной набор |
| `EXTRA_CSV` | `None` | `None` — взять `data/synth/synth_train.csv`, если файл есть; `''` — не подключать; иначе путь к CSV |

Что делает ноутбук:

1. Клонирует репозиторий, при заданном `COMMIT` переключается на него и печатает sha.
2. Ставит зависимости и запускает `python train/train_lora.py --out /kaggle/working/merged --train <TRAIN_CSV> [--extra <EXTRA_CSV>] --epochs … --lr … --bs … --grad-accum … --rank …`.
3. Собирает GGUF версией llama.cpp `LLAMA_TAG`: `model.gguf` (Q8_0) и `model-q4_k_m.gguf`.
4. Поднимает `llama-server` с теми же флагами, что в образе (`scripts/llama_server_args.sh`), и с настройками образа (`FEWSHOT_K=0`), прогоняет бенч на `data/check.csv`, кладёт `BENCH_REPORT.md` и `bench_results.json` в Output.
5. Последняя ячейка печатает коммит, **sha256** и размер `model.gguf` и конфиг прогона: по ним проверяют, что файл в релизе получен именно из этого коммита.

Параметры `train/train_lora.py`:

| Параметр | Значение |
| --- | --- |
| Базовая модель | `Qwen/Qwen3.5-0.8B` |
| Метод | LoRA, r = 32, alpha = 64, dropout 0.05 |
| Слои | `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj` |
| Эпохи | 2 в ноутбуке (по умолчанию в скрипте 3) |
| Батч | 4 × накопление 4 в ноутбуке (по умолчанию 8 × 2) |
| Learning rate | 2e-4, косинусное расписание, разогрев 5% шагов, AdamW |
| Длина примера | до 768 токенов |
| Точность | веса fp32, вычисления fp16 (autocast), gradient checkpointing |
| Данные | `--train` (по умолчанию `data/train.csv`) и `--extra` (дополнительные CSV в том же формате); потери на `data/check.csv` после каждой эпохи |
| Seed | 42 |

Адаптер LoRA сохраняется после каждой эпохи. Для проверки на отложенных темах обучайте на `data/synth/train_minus_holdout.csv` (в ноутбуке — `TRAIN_CSV`).

## Данные и внешние модели

- **Обучение:** `data/train.csv` — 2000 задач с эталонными ответами репетитора (математика, физика, химия, информатика; ru и kk).
- **Проверка:** `data/check.csv` — 100 задач, на них считается бенч.
- **Новые темы:** `data/synth/` — банк задач на 40 тем, которых нет в `train.csv`, и конвейер эталонных разборов (`data/synth/README.md`).
- **Базовая модель:** [Qwen/Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B), лицензия Apache 2.0. Другие модели в образе не используются.
- **Синтетические данные:** <!--n:synthetic_data-->[РАЗДЕЛ БУДЕТ ДОПИСАН]<!--/n-->

Какие ИИ-ассистенты использовались при разработке — [docs/AI_TOOLS.md](docs/AI_TOOLS.md).

## Демо

После `make docker-run` (или `make serve`) откройте http://localhost:8000/ в браузере. При первом входе репетитор знакомится, дальше можно выбрать пример задачи или ввести свою, режим «Объяснить» или «Сократ» и язык интерфейса.

## Запуск на своём компьютере

Linux и Windows: `make docker-build && make docker-run`. На Mac с Apple Silicon и ARM-Linux те же команды работают через эмуляцию amd64, флаги не нужны.

Без Docker (нужны `llama-server` из llama.cpp и `pip install -r requirements.txt`): `make run-native` на macOS и Linux, `powershell -ExecutionPolicy Bypass -File scriptsun_native.ps1` на Windows.

Что проверено на каких платформах — [docs/PLATFORMS.md](docs/PLATFORMS.md).

## Структура

```
├── app/
│   ├── server.py         # HTTP-сервис: POST /tutor, GET /health
│   ├── tutor.py          # промпт, JSON-схема, разбор и достройка ответа, язык, запасной ответ, подбор примеров
│   ├── leak.py           # поиск и маскировка верного ответа
│   └── demo.py           # эндпоинты /demo/* для веб-интерфейса
├── web/                  # веб-интерфейс: index.html, app.js, phrases.js, style.css
├── prompts/system.txt    # системный промпт
├── train/                # train_lora.py (LoRA и слияние весов), split_topics.py (отложенные темы)
├── kaggle/               # Kaggle-ноутбук и его метаданные
├── bench/                # run_bench, speed, score_ref, analyze, report
├── tests/                # pytest: формат, язык, утечки, надёжность, entrypoint
├── scripts/              # llama_server_args.sh (флаги llama-server), project_numbers.py
├── data/                 # train.csv, check.csv; synth/ — новые темы, отложенные темы, конвейер эталонов
├── models/               # сюда кладётся model.gguf (в git не хранится)
├── docker/entrypoint.sh  # запуск llama-server и сервиса в контейнере
├── base/Dockerfile       # базовый образ (llama.cpp + Qwen3.5-0.8B)
├── docs/                 # ARCHITECTURE.md, AI_TOOLS.md, питч, документы организатора
├── Dockerfile
└── Makefile
```

## Лицензия

MIT — см. [LICENSE](LICENSE).

---

Документы организатора: [техническое задание](docs/TZ.md), [положение](docs/POLOZHENIE.md), [план](docs/PLAN.md).
