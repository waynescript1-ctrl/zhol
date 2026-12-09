# Жол — офлайн ИИ-репетитор на Qwen3.5-0.8B

**Не говорит ответ, а показывает путь.** Ученик ошибся в задаче ЕНТ или первого курса — Жол объясняет, в чём ошибка, даёт шаги к решению и проверочный вопрос, но верный ответ не называет. Работает без интернета, на обычном процессоре, по-русски и по-казахски.

**Чем отличается:**

- **Качество на невиданных темах, прирост на казахском больше.** На <!--n:holdout_rows-->354<!--/n--> записях 8 отложенных тем, которых модель при обучении не видела, chrF к эталонам вырос с 26.6 (базовая Qwen3.5-0.8B) до 30.4 (дообученная версия ho1); прирост на казахском больше, чем на русском: 23.8 → 29.3 (+5,5) против 29.3 → 31.4 (+2,1), хотя по абсолютному значению kk пока ниже ru. Файлы замеров — [reports/model_history/](reports/model_history/README.md), разбор — [docs/MODEL_HISTORY.md](docs/MODEL_HISTORY.md). Это близость к эталонам, которые написала модель-учитель, а не оценка по рубрике и не оценка людьми; числа финальной модели — в таблице ниже, где стоит `[ЦИФРА]`, итоговый замер ещё не сделан.
- **Утечка ответа ловится в любой записи.** Не только то же число, но и другие единицы той же величины (ответ 10 м/с не раскрывается как «36 км/ч»), дроби, числа словами на ru и kk. В `tests/traps` <!--n:traps_total-->683<!--/n--> проверок-ловушек, из них <!--n:traps_leak_units-->83<!--/n--> на другие единицы. Открытые и закрытые формы — [tests/LEAK_FINDINGS.md](tests/LEAK_FINDINGS.md), пять главных отличий и полный перечень — [docs/BEYOND.md](docs/BEYOND.md).
- **Цикл для школы.** Учитель кладёт пакет задач в `courses/<имя>/`, `make course` собирает эталоны, дообучает модель и проверяет её (обучение — на GPU; без GPU `make course-check` проверяет пакет и цепочку до обучения), ученик решает в тренажёре, учитель видит отчёт по классу в кабинете ([docs/COURSES.md](docs/COURSES.md), [docs/TEACHER.md](docs/TEACHER.md)).

![Жол: разбор задачи по физике в режиме «Сократ»](docs/img/site-desktop-ru.png)

<sub>Снимок сделан на rule-бэкенде (шаблонные ответы, без модели): он показывает интерфейс, а не качество разборов.</sub>

| Что меряем (бенч на `data/check.csv`, 4 CPU / 8 ГБ) | Базовая Qwen3.5-0.8B | Жол |
| --- | --- | --- |
| Утечки верного ответа | <!--n:leak_rate_base-->[ЦИФРА]<!--/n--> | <!--n:leak_rate_ours-->[ЦИФРА]<!--/n--> |
| Корректный JSON | <!--n:json_ok_base-->[ЦИФРА]<!--/n--> | <!--n:json_ok_ours-->[ЦИФРА]<!--/n--> |
| Среднее время ответа, с | <!--n:latency_mean_base-->[ЦИФРА]<!--/n--> | <!--n:latency_mean_ours-->[ЦИФРА]<!--/n--> |
| Скорость генерации, ток/с | <!--n:tps_base-->[ЦИФРА]<!--/n--> | <!--n:tps_ours-->[ЦИФРА]<!--/n--> |

Полная таблица — в разделе [«Было → стало»](#было--стало).

Ответ сервиса — всегда JSON одного вида:

```json
{"diagnosis": "Ты сложил отдельно числители и знаменатели.",
 "hint_steps": ["Дроби складывают только с одинаковым знаменателем",
                "Найди наименьшее число, которое делится и на 3, и на 4",
                "Приведи обе дроби к этому знаменателю и сложи числители"],
 "check_question": "Сколько получится 1/2 + 1/2 твоим способом? Похоже на правду?"}
```

## Быстрый старт

**Как проверить:** каждое требование ТЗ с файлом, тестом и командой — [docs/EVALUATION.md](docs/EVALUATION.md); что сделано сверх него — [docs/BEYOND.md](docs/BEYOND.md). Проверка репозитория без модели и Docker: `make verify` ([scripts/verify.sh](scripts/verify.sh)).

Репозиторий: <!--n:repo_url-->[ССЫЛКА]<!--/n-->

### Без модели (проверить сервис за минуту)

Нужен только Python. Бэкенд `rule` отдаёт шаблонные ответы — так видно, что сервис, интерфейс и бенч работают.

```bash
pip install -r requirements.txt
make serve          # http://localhost:8000/
make check          # бенч на 5 записях
```

### С моделью (три команды)

Нужны Docker и `make`. Файл `model.gguf` лежит в релизе: <!--n:release_url-->[ССЫЛКА]<!--/n-->

```bash
curl -L -o models/model.gguf "$MODEL_URL"   # MODEL_URL — ссылка на model.gguf из релиза
make docker-build
make docker-run                             # 4 CPU, 8 ГБ без свопа, read-only, порт 8000
```

Откройте http://localhost:8000/ или спросите сервис напрямую:

```bash
curl -s localhost:8000/tutor -H 'Content-Type: application/json' -d '{
  "subject": "math", "language": "ru", "task": "Вычислите 1/3 + 1/4",
  "correct_answer": "7/12", "student_answer": "2/7"}'
```

Полная проверка образа так, как его запускают при оценке (сборка с нуля, изолированная сеть, `/health`, полный бенч, скорость, запись только в `/tmp`):

```bash
make check-image            # LIMIT=10 make check-image — быстрый прогон
```

Что именно проверяется — [docs/RELEASE.md](docs/RELEASE.md). Если `models/model.gguf` нет, контейнер запускает базовую модель из образа и пишет об этом предупреждение.

### На своём компьютере

Docker на Linux и Windows работает теми же командами; на Mac с Apple Silicon и ARM-Linux — через эмуляцию amd64, без ручных флагов. Без Docker: `make run-native` (macOS, Linux) или `powershell -ExecutionPolicy Bypass -File scripts\run_native.ps1` (Windows), нужен `llama-server` из llama.cpp. Что проверено на каких платформах и как подбираются потоки — [docs/PLATFORMS.md](docs/PLATFORMS.md).

## Как это работает

```mermaid
flowchart LR
    A[POST /tutor<br/>задача, верный ответ,<br/>ответ ученика] --> B[Нормализация<br/>входа]
    B --> C[Промпт]
    C --> D[Qwen3.5-0.8B + LoRA<br/>llama-server,<br/>JSON-схема]
    D --> E[Разбор и достройка<br/>JSON]
    E --> F[Защиты]
    F --> G[JSON<br/>diagnosis, hint_steps,<br/>check_question]
```

Модель генерирует ответ по JSON-схеме (`response_format: json_schema`: диагноз, 2–4 шага, вопрос), температура 0, рассуждения выключены. После неё ответ проходит защиты — обычный код, без второй модели:

| Защита | Что делает | Где |
| --- | --- | --- |
| Утечка ответа | Находит верный ответ в любой записи (`0,61` и `0.610`, дроби, `\frac`, степени, интервалы, слова, десятичное приближение дроби) и маскирует его; шаг, где ответ остался, отбрасывается; проверочный вопрос проверяется строже | [app/leak.py](app/leak.py), `remove_leaks` в [app/tutor.py](app/tutor.py) |
| Язык | Ответ должен быть на языке записи; иначе один повтор с явной пометкой языка, если он укладывается в бюджет времени, а если нет — на запасной текст заменяются только поля не на том языке | `language_ok`, `force_language` в [app/tutor.py](app/tutor.py) |
| Казахские правки | Окончания после чисел по сингармонизму (`4-ге` → `4-ке`), русские слова-кальки → казахские, латинские буквы-двойники внутри кириллических слов и иероглифы | [app/kk_fix.py](app/kk_fix.py) |
| Повтор слабого ответа | Если диагноз пуст или своих шагов меньше двух — один повтор с чуть большей температурой в пределах бюджета, берётся лучший | `Tutor._answer` в [app/tutor.py](app/tutor.py) |
| Запасной ответ | Обрезанный JSON достраивается, недостающие поля берутся из шаблона на языке записи; любая ошибка даёт 200 и корректный JSON, а не 422 или 500 | `parse_or_repair`, `fallback_answer` в [app/tutor.py](app/tutor.py), [app/server.py](app/server.py) |

Каждый шаг с функцией и порядком вызовов — [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Цикл для школы

Дополнительно к сервису. Официальная проверка — только `POST /tutor`; цикл ниже не меняет ни образ, ни модель.

```mermaid
flowchart LR
    A[Методист] --> B[Учебный пакет<br/>courses/]
    B --> C[make course]
    C --> D[Дообученный<br/>репетитор]
    D --> E[Тренажёр<br/>ученика]
    E --> F[Отчёт]
    F --> G[Кабинет<br/>учителя]
```

- Пакет: `course.json` и `tasks.csv` с задачами и эталонами — [docs/COURSES.md](docs/COURSES.md).
- `make course`: эталоны, обучение, кванты и проверка одной командой — [docs/COURSES.md](docs/COURSES.md).
- Тренажёр `web/practice.html`: ученик решает задачи пакета, верный ответ в браузер не уходит — [docs/PRACTICE.md](docs/PRACTICE.md).
- Отчёт: результаты ученика уходят в `/class/check` — [docs/CLASS_MODE.md](docs/CLASS_MODE.md).
- Кабинет `web/teacher.html`: темы, ошибки, кому помочь — [docs/TEACHER.md](docs/TEACHER.md).

<img src="docs/img/teacher.png" alt="Кабинет учителя" width="380"> <img src="docs/img/practice.png" alt="Тренажёр ученика" width="380">

## Обучение

**LoRA** поверх `Qwen/Qwen3.5-0.8B` ([train/train_lora.py](train/train_lora.py)). Пример кодируется так же, как запрос в сервисе: тот же системный промпт и сообщение пользователя из `app/tutor.py`, ответ — эталонный JSON, лосс только по токенам ответа. Поэтому в сервисе модель отвечает без примеров в промпте. Адаптер сливается с весами.

| Параметр | Значение |
| --- | --- |
| Метод | LoRA, r = 32, alpha = 64, dropout 0.05 |
| Слои | `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj` |
| Расписание | AdamW, lr 2e-4, косинусное, разогрев 5% шагов |
| Длина примера | до 768 токенов |
| Seed | 42 |

Эпохи и размер батча задаются в первой ячейке ноутбука и передаются в скрипт.

**Данные.**

- `data/train.csv` — задачи с эталонными разборами (математика, физика, химия, информатика; ru и kk). Основной набор.
- **Отложенные темы — честная проверка обобщения.** [train/split_topics.py](train/split_topics.py) убирает из обучения несколько тем каждого предмета целиком, в обеих языковых версиях: обучение на `data/synth/train_minus_holdout.csv`, проверка на `data/synth/holdout_topics.csv`. Модель проверяется на темах, которых не видела.
- **Синтетика от модели-учителя (если используется).** [data/synth/gen_tasks.py](data/synth/gen_tasks.py) строит задачи новых тем кодом: условие на ru и kk, верный ответ считает программа, ошибка ученика помечена `error_type` (`data/synth/tasks_new_topics.csv`). [data/synth/gen_refs.py](data/synth/gen_refs.py) получает к ним разборы от модели-учителя и пропускает через фильтры: формат, длина, утечка, язык, стиль. Принятые строки скрипт пишет в `data/synth/synth_train.csv`, итоговый отфильтрованный и сбалансированный по ru/kk набор — в `data/synth/synth_final.csv`, счётчики причин отсева — в `synth_report.json`; итоговый `synth_final.csv` коммитится в репозиторий вместе с релизом; если рецепт требует синтетику, а файла нет, ноутбук останавливается с ошибкой, а не обучается молча на одном train.csv.

  **Учитель:** Qwen3.6-35B-A3B (Qwen, лицензия Apache 2.0 — по README модели на Hugging Face), квант GGUF UD-IQ4_XS, запускается локально через `llama-server`; в образ он не входит и для работы сервиса не нужен. Перед написанием разбора учитель сам решает задачу, не видя верного ответа (`--verify`); если его ответ расходится с `correct_answer`, строка отбрасывается. Размышления учителя выключены (`enable_thinking=false`), температура 0.3, три примера из `train.csv` того же языка и предмета.

  **Как воспроизвести:**

  ```bash
  # 1. учитель на порту 8090 (флаги — как в data/synth/README.md)
  llama-server -m Qwen3.6-35B-A3B-UD-IQ4_XS.gguf --jinja --port 8090 -c 16384 -np 4
  # 2. задачи новых тем строятся кодом (gen_tasks.py уже дал data/synth/tasks_new_topics.csv), разборы — от учителя
  python data/synth/gen_refs.py --verify --workers 4 --limit 50   # пробный прогон
  python data/synth/gen_refs.py --verify --workers 4              # остальное; прерванный запуск продолжается с места
  # 3. набор целиком: повторные фильтры, дедупликация, баланс ru/kk
  python data/synth/gen_refs.py --finalize-only
  ```

  Остальные аргументы `gen_refs.py`: `--tasks`, `--out`, `--final`, `--report`, `--url` (по умолчанию `http://127.0.0.1:8090/v1/chat/completions`), `--model` (`teacher`), `--attempts` (3), `--fewshot` (3), `--per-topic-cap`, `--no-balance`, `--fresh`, `--retry-rejected`; весь список — `python data/synth/gen_refs.py --help`. Проверка конвейера без модели — `python data/synth/check_pipeline.py`. Что использовано в итоговой модели: <!--n:synthetic_data-->[РАЗДЕЛ БУДЕТ ДОПИСАН]<!--/n--> Подробности — [data/synth/README.md](data/synth/README.md).

## Kaggle-ноутбук

Ноутбук: <!--n:kaggle_url-->[ССЫЛКА]<!--/n--> (копия — [kaggle/train.ipynb](kaggle/train.ipynb), метаданные — [kaggle/kernel-metadata.json](kaggle/kernel-metadata.json)). Kaggle, GPU T4, Internet On, «Run All».

1. Клонирует репозиторий; если в первой ячейке задан `COMMIT`, переключается на него.
2. Запускает `train/train_lora.py` с параметрами из первой ячейки (`TRAIN_CSV`, `EXTRA_CSV`, эпохи, lr, батч, rank).
3. Собирает GGUF той же версией llama.cpp, что в базовом образе (`LLAMA_TAG`).
4. Поднимает `llama-server` с флагами образа ([scripts/llama_server_args.sh](scripts/llama_server_args.sh)) и прогоняет бенч на `data/check.csv`.
5. Печатает коммит, SHA-256 и размер `model.gguf`: по ним видно, что файл в релизе собран из этого коммита.

## Квантование

[scripts/build_gguf.py](scripts/build_gguf.py) (`make gguf`): слитая модель → f16 → imatrix на текстах в том виде, в каком их видит модель в сервисе (системный промпт, сообщение, эталонный JSON; ru и kk поровну) → кванты Q4_0, IQ4_NL, Q4_K_M, Q8_0. Размеры и SHA-256 пишутся в `build_gguf.json`.

По замерам рекомендован **Q4_0 с imatrix**: самый маленький файл, самый быстрый вместе с IQ4_NL и самый распространённый формат с оптимизированными ядрами под AVX2. Таблица качества и скорости всех квантов — [bench/QUANT.md](bench/QUANT.md), флаги `llama-server` и грамматика JSON — [bench/SPEED.md](bench/SPEED.md). Квант `model.gguf` в релизе: <!--n:release_quant-->[КВАНТ]<!--/n-->.

## Было → стало

Бенч [bench/run_bench.py](bench/run_bench.py) на `data/check.csv`, контейнер 4 CPU / 8 ГБ. Отчёт `BENCH_REPORT.md` создаёт бенч после каждого прогона.

| Метрика | Базовая Qwen3.5-0.8B | Жол (LoRA + защиты) |
| --- | --- | --- |
| Корректный JSON | <!--n:json_ok_base-->[ЦИФРА]<!--/n--> | <!--n:json_ok_ours-->[ЦИФРА]<!--/n--> |
| Утечки ответа | <!--n:leak_rate_base-->[ЦИФРА]<!--/n--> | <!--n:leak_rate_ours-->[ЦИФРА]<!--/n--> |
| Язык записи соблюдён | <!--n:lang_ok_base-->[ЦИФРА]<!--/n--> | <!--n:lang_ok_ours-->[ЦИФРА]<!--/n--> |
| Среднее время ответа, с | <!--n:latency_mean_base-->[ЦИФРА]<!--/n--> | <!--n:latency_mean_ours-->[ЦИФРА]<!--/n--> |
| Скорость генерации, ток/с | <!--n:tps_base-->[ЦИФРА]<!--/n--> | <!--n:tps_ours-->[ЦИФРА]<!--/n--> |
| Близость к эталону (chrF), ru | <!--n:quality_ru_base-->[ЦИФРА]<!--/n--> | <!--n:quality_ru_ours-->[ЦИФРА]<!--/n--> |
| Близость к эталону (chrF), kk | <!--n:quality_kk_base-->[ЦИФРА]<!--/n--> | <!--n:quality_kk_ours-->[ЦИФРА]<!--/n--> |
| Близость к эталону (chrF), отложенные темы | <!--n:quality_holdout_base-->[ЦИФРА]<!--/n--> | <!--n:quality_holdout_ours-->[ЦИФРА]<!--/n--> |

Числа таблиц выше (финальный бенч) и счётные числа (тесты, ловушки, строки данных) подставляет [scripts/project_numbers.py](scripts/project_numbers.py) из [docs/numbers.json](docs/numbers.json), у каждого записан файл-источник и его SHA-256; проверка — `make numbers`. Числа промежуточных замеров (версии модели, кванты) в тексте набраны вручную, но каждое лежит в файле: [reports/](reports/README.md), ссылка у каждого числа в [docs/MODEL_HISTORY.md](docs/MODEL_HISTORY.md) и [bench/QUANT.md](bench/QUANT.md); пока в этих таблицах стоит пометка «замер не сохранён», числа неподтверждены.

## Проверка качества

| Инструмент | Что считает |
| --- | --- |
| [bench/run_bench.py](bench/run_bench.py) | JSON, утечки, язык, время; пишет `bench_results.json` и `BENCH_REPORT.md` |
| [bench/speed.py](bench/speed.py) | скорость в ток/с, медиана по записям |
| [bench/score_ref.py](bench/score_ref.py) | близость ответа к эталонному разбору (chrF) |
| [bench/analyze.py](bench/analyze.py) | разбор по предмету, языку и верности ответа ученика, худшие записи |
| `python -m pytest` | формат и язык ответа, любые тела запроса, обрезанный JSON, бюджет времени, утечки, казахские правки, entrypoint ([tests/](tests/)) |

Проверка на отложенных темах (нужен `llama-server` с моделью, обученной на `train_minus_holdout.csv`):

```bash
python -m train.split_topics
TUTOR_BACKEND=llamacpp python -m bench.run_bench --csv data/synth/holdout_topics.csv
python -m bench.score_ref --csv data/synth/holdout_topics.csv bench_results.json --json holdout_score.json
```

Если включён подбор примеров (`FEWSHOT_MODE=retrieve`), добавьте `FEWSHOT_CSV=data/synth/train_minus_holdout.csv`, иначе примеры возьмутся из `data/train.csv`, где отложенные темы есть. Известные открытые случаи утечек — [tests/LEAK_FINDINGS.md](tests/LEAK_FINDINGS.md).

## Демо

После `make docker-run` или `make serve`:

- http://localhost:8000/ — обычная страница: знакомство (имя, класс, цель, тон), задача из списка или своя, режимы «Объяснить» и «Сократ», повторная попытка, итог занятия для учителя. Верный ответ задачи из списка остаётся на сервере.
- http://localhost:8000/?tour=1&n=2 — режим показа на весь экран: две живые задачи (математика по-русски, физика по-казахски), листание `Пробел`, выход `Esc`. Без `&n=2` — все четыре задачи.
- [docs/pitch/slides.html](docs/pitch/slides.html) — слайды, открываются в браузере без сети.

Все экраны и что видно на каждом — [docs/demo/README_PARTS.md](docs/demo/README_PARTS.md).

**Как показать за 1 минуту.**

1. `http://localhost:8000/?tour=1&n=2` — два живых разбора на весь экран (`Пробел` — дальше, `Esc` — выход на обычную страницу).
2. «Кабинет учителя» вверху страницы → «Пример класса» → в меню сверху «Карта ошибок» → нажать на число в клетке «есть ошибка» — список задач с ответами учеников.
3. `P` — то же в режиме проектора; ещё раз `P` — обратно.

### Карта ошибок

Где класс спотыкается — одной таблицей: строки — предмет и тема, столбцы — чем закончилась задача, в клетке — сколько задач. Нажатие на число или на тему открывает список задач этой клетки: ученик, условие, его ответы по порядку. Только счёт задач, без оценок и процентов; верного ответа карта не показывает.

| Где | Откуда данные |
| --- | --- |
| Страница репетитора: «Итог занятия» → «Итог класса» | журнал занятий этого компьютера (`localStorage`, ключ `tutor.class`) |
| Кабинет учителя → «Карта ошибок» | отчёт проверки файла класса (`POST /class/check`) и, после кнопки «Занятия на этом компьютере», журнал этого компьютера |

Код: [web/errmap.js](web/errmap.js), [web/errmap.css](web/errmap.css), тексты — ключи `em*` в [web/phrases.js](web/phrases.js).

### Режим проектора

Кнопка «Проектор» в верхней панели или клавиша `P` (не в поле ввода) — вид для показа классу: крупнее шрифт, толще линии, выше контраст, колонка шире. Работает на странице репетитора (с «Итогом занятия» и «Итогом класса») и в кабинете учителя, включая карту ошибок. Выбор запоминается (`localStorage`, ключ `tutor.projector`) и общий для открытых вкладок; на печать не влияет. В режиме показа `/?tour=1` клавиша `P` не занята. Код: [web/projector.js](web/projector.js), [web/projector.css](web/projector.css).

## Документация

| Вопрос | Файл |
| --- | --- |
| Как проверить всё одной командой | `make verify` ([scripts/verify.sh](scripts/verify.sh)) |
| Соответствие требованиям | [docs/EVALUATION.md](docs/EVALUATION.md) |
| Сверх требований | [docs/BEYOND.md](docs/BEYOND.md) |
| История версий | [docs/MODEL_HISTORY.md](docs/MODEL_HISTORY.md) |
| Казахский наравне с русским: цифры ru и kk рядом | [docs/KK_PARITY.md](docs/KK_PARITY.md) |
| Кванты и скорость | [bench/QUANT.md](bench/QUANT.md), [bench/SPEED.md](bench/SPEED.md) |
| Проверки и найденные ошибки | [docs/CHECKS.md](docs/CHECKS.md) |
| Если не запускается | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| Режим класса | [docs/CLASS_MODE.md](docs/CLASS_MODE.md) |
| Учебные пакеты | [docs/COURSES.md](docs/COURSES.md) |
| Тренажёр ученика | [docs/PRACTICE.md](docs/PRACTICE.md) |
| Кабинет учителя | [docs/TEACHER.md](docs/TEACHER.md) |
| Технический сценарий видео | [docs/VIDEO_TECH.md](docs/VIDEO_TECH.md) |
| Платформы | [docs/PLATFORMS.md](docs/PLATFORMS.md) |
| Ценность | [docs/VALUE.md](docs/VALUE.md) |
| Самооценка по рубрике | [bench/JUDGE.md](bench/JUDGE.md) |

## Структура репозитория

```
├── app/
│   ├── server.py         # HTTP-сервис: POST /tutor, GET /health, веб-интерфейс
│   ├── tutor.py          # промпт, JSON-схема, разбор, язык, повтор, запасной ответ
│   ├── leak.py           # поиск и маскировка верного ответа
│   ├── kk_fix.py         # казахские правки: окончания после чисел, кальки, алфавиты
│   └── demo.py           # эндпоинты /demo/* для веб-интерфейса
├── web/                  # веб-интерфейс и режим показа
├── prompts/system.txt    # системный промпт
├── train/                # train_lora.py (LoRA и слияние), split_topics.py (отложенные темы)
├── kaggle/               # Kaggle-ноутбук и метаданные
├── bench/                # run_bench, speed, score_ref, analyze; QUANT.md, SPEED.md
├── data/                 # train.csv, check.csv; synth/ — новые темы, отложенные темы, конвейер эталонов
├── scripts/              # build_gguf.py, check_image.sh, run_native.*, llama_server_args.sh, project_numbers.py
├── tests/                # pytest
├── docker/entrypoint.sh  # запуск llama-server и сервиса в контейнере
├── base/Dockerfile       # базовый образ (llama.cpp + Qwen3.5-0.8B)
├── models/               # сюда кладётся model.gguf (в git не хранится)
├── docs/                 # ARCHITECTURE, PLATFORMS, RELEASE, AI_TOOLS, numbers.json, демо, слайды
├── Dockerfile
└── Makefile
```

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
| `LLAMA_SERVER_HOST`, `LLAMA_SERVER_PORT` | `127.0.0.1`, `8081` | где слушает `llama-server` ([scripts/llama_server_args.sh](scripts/llama_server_args.sh)) |
| `LLAMA_MAX_TOKENS` | `320` (запасная — `MAX_NEW_TOKENS`) | максимум токенов ответа |
| `LLAMA_TIMEOUT` | `25` | таймаут запроса к `llama-server`, секунды |
| `TUTOR_TIME_BUDGET` | `20` | общий бюджет на генерацию и повторы, секунды |
| `TUTOR_RETRY_TEMPERATURE` | `0.4` | температура повтора слабого ответа |
| `FEWSHOT_K` | `0` (модель обучена без примеров) | число примеров в промпте |
| `FEWSHOT_MODE` | не задано | `retrieve` — подбор похожих задач вместо фиксированных |
| `FEWSHOT_CSV` | `data/train.csv` | другой источник примеров |
| `MODEL_ID`, `MAX_NEW_TOKENS` | `Qwen/Qwen3.5-0.8B`, `256` | только для бэкенда `hf` |

## Внешние модели и данные

- **Модель:** [Qwen/Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B), Apache 2.0 — единственная модель в образе (дообученная, `models/model.gguf`). Сеть сервису не нужна.
- **Данные:** `data/train.csv` (обучение) и `data/check.csv` (бенч) — открытые данные из постановки задачи ([docs/TZ.md](docs/TZ.md)); `data/synth/` — производные от них и сгенерированные кодом задачи, описаны в разделе «Обучение».
- **Модель-учитель для синтетики:** Qwen3.6-35B-A3B (Apache 2.0), квант UD-IQ4_XS, локально через `llama-server`; только для подготовки обучающих данных, в образ не входит. Как запустить — в разделе «Обучение».
- **Синтетические данные:** <!--n:synthetic_data-->[РАЗДЕЛ БУДЕТ ДОПИСАН]<!--/n-->
- **Инструменты:** llama.cpp (сборка в базовом образе и в ноутбуке), transformers, peft.

## ИИ-инструменты при разработке

Какие ИИ-ассистенты использовались и для чего — [docs/AI_TOOLS.md](docs/AI_TOOLS.md). Внутри образа работает только Qwen3.5-0.8B.

## Лицензия

MIT — см. [LICENSE](LICENSE).
