# Архитектура

Сервис получает задачу, верный ответ и ответ ученика и всегда возвращает JSON `{diagnosis, hint_steps, check_question}` на языке записи. Все числа проекта — в [README](../README.md) (метки из `docs/numbers.json`), здесь только устройство.

## Путь запроса

```mermaid
flowchart TD
    A[POST /tutor] --> B[Нормализация входа<br/>normalize_row]
    B --> C[Промпт<br/>build_messages]
    C --> D[llama-server<br/>response_format json_schema]
    D --> E[Разбор и достройка JSON<br/>parse_or_repair]
    E --> E2[Чистка алфавитов<br/>fix_scripts]
    E2 --> F[Маскировка утечек и запасные поля<br/>remove_leaks]
    F --> G{Язык ответа<br/>совпал?<br/>language_ok}
    G -- да --> W{Ответ слабый?<br/>is_weak}
    W -- нет --> KK[Казахские правки<br/>fix_kk_answer]
    W -- да, бюджет есть --> R[Повтор с температурой<br/>берётся лучший]
    R --> KK
    KK --> J[200 + JSON]
    G -- нет, бюджет есть --> H[Повтор с пометкой языка<br/>LANG_NOTE]
    H --> I{Язык совпал?}
    I -- да --> KK
    I -- нет --> K[Замена полей не на том языке<br/>force_language]
    G -- нет, бюджета нет --> K
    K --> KK
    D -. таймаут / сбой .-> E
    B -. любое исключение .-> L[fallback_answer]
    L --> J
```

Порядок в коде: `Tutor.answer` вызывает `Tutor._answer`, тот — `Tutor._attempt` (генерация, разбор, чистка алфавитов, маскировка), затем проверяет язык и полноту ответа; последним `Tutor.answer` применяет казахские правки `app/kk_fix.py:fix_kk_answer`. Ниже шаги в порядке прохождения запроса.

### 1. Вход и нормализация

`app/server.py:answer` читает тело запроса как байты и сам разбирает JSON (`utf-8-sig`, битое тело превращается в пустой словарь). `normalize_row` приводит четыре поля (`subject`, `task`, `correct_answer`, `student_answer`) к строкам через `as_text` (числа, `null`, списки, `bool`), а язык — через `app/tutor.py:normalize_language`: `KK`, `kz`, `қаз`, `Russian` дают `kk`/`ru`, а при неизвестном значении язык определяется по казахским буквам в задаче и ответе ученика (`looks_kazakh`), по умолчанию `ru`. Поэтому ни одно тело запроса не даёт 422. Весь вызов обёрнут в `try`: любое исключение возвращает `fallback_answer(lang)`.

### 2. Промпт

`app/tutor.py:build_messages` собирает сообщения: системная инструкция `prompts/system.txt`, затем, если включены примеры, пары «задача → эталонный JSON» (`user_message`, `reference_json`) и сообщение с текущей задачей. Примеры — либо фиксированные из `data/train.csv` (`load_fewshot`, `FEWSHOT_K`), либо ближайшие по символьным 3-граммам того же языка и предмета (`Retriever.top`, при `FEWSHOT_MODE=retrieve`); источник можно заменить через `FEWSHOT_CSV`. В образе `FEWSHOT_K=1`, `FEWSHOT_MODE=lookup`, `FEWSHOT_PLACE=inline`: `app/lookup.py:LookupRetriever` находит группу, которую определило условие, и помечает её эталон (`_group`); `build_messages` ставит этот эталон в конец сообщения с задачей с указанием повторить его фразы, а числа и обозначения брать только из условия. Пример другой темы (группа не найдена: ближайшее условие или необязательный индекс `FEWSHOT_LOOKUP_EXTRA`) идёт отдельной парой сообщений, без требования повторять; в образе `FEWSHOT_LOOKUP_FALLBACK=none`, поэтому на новой теме примера нет вовсе. Диагноз, шаги и вопрос пишет модель. Промпт при обучении (`train/train_lora.py`) строится теми же функциями; в рецепте v1.2 у 0.7 строк `data/train.csv` эталон группы стоит в сообщении, как в образе, остальные строки — без эталона, поэтому `FEWSHOT_K=0` тоже работает. Режим `TUTOR_REF_LOOKUP=1` (целиком эталонный ответ с `X-Tutor-Fallback: 1`) остался для сравнения и в образе выключен: такие ответы не считаются работой модели; схема — [README, «Как репетитор отвечает»](../README.md#как-репетитор-отвечает).

### 3. Генерация в llama-server

`app/tutor.py:LlamaCppBackend.generate` отправляет запрос в `/v1/chat/completions` с `response_format: json_schema` (`ANSWER_SCHEMA`: диагноз, 2–4 шага, вопрос), `temperature: 0`, `max_tokens` из `LLAMA_MAX_TOKENS` и `enable_thinking: false`. Таймаут — `LLAMA_TIMEOUT`. Сам `llama-server` поднимает `docker/entrypoint.sh` с флагами из `scripts/llama_server_args.sh` и до запуска сервиса ждёт `/health` не дольше `LLAMA_WAIT` секунд; при неудаче контейнер завершается с кодом 1. Остальные бэкенды: `RuleBackend` (шаблон без модели) и `HFBackend` (transformers, для отладки).

### 4. Разбор и достройка

`app/tutor.py:parse_or_repair`: сначала `parse_answer` берёт объект `{…}` из текста и проверяет типы; если JSON обрезан (упёрлись в `max_tokens`), `repair_truncated` через `_closed_prefix` находит самый длинный префикс с закрытыми значениями и дописывает скобки. Незакрытое поле или шаг отбрасывается целиком. Ошибка бэкенда в `Tutor._attempt` превращается в пустой разбор, и дальше его заполняют запасные поля.

Затем `app/kk_fix.py:fix_scripts` чистит смешение алфавитов в ответе модели: латинские буквы-двойники внутри кириллических слов («Kатализатор») заменяются кириллицей, иероглифы удаляются. Опустевшие поля потом заменятся запасными.

### 5. Маскировка утечек и запасные поля

`app/tutor.py:remove_leaks` для неверного ответа ученика применяет `app/leak.py:mask_answer` к диагнозу, шагам и (строже, `question=True`) к проверочному вопросу, затем отбрасывает всё, где `leaks_answer` всё ещё находит ответ. Если ответ ученика верен, ответ не маскируется. Недостающие части берутся из `FALLBACK` на языке записи: диагноз, вопрос и шагов не меньше двух (не больше четырёх). Что `leak.py` считает записью ответа (формы чисел, дроби, интервалы, итоговый контекст для чисел из условия) — в докстринге модуля; формы, которые проверка сознательно не ловит, — `tests/LEAK_FINDINGS.md`.

### 6. Проверка языка и повтор

`Tutor.answer` проверяет `language_ok`: наличие казахских букв `әғқңөұүһі` в тексте ответа должно совпадать с языком записи (та же проверка, что в `bench/run_bench.py`). Если нет, генерация повторяется один раз с добавкой `LANG_NOTE` к сообщению пользователя, но только когда первая попытка заняла не больше половины `TUTOR_TIME_BUDGET` и остаётся больше секунды; таймаут повтора равен остатку бюджета. Если повтор тоже не на том языке или бюджета нет, `force_language` заменяет запасным текстом только поля не на том языке, а при безнадёжном случае отдаёт `fallback_answer`.

Отдельно `Tutor._answer` проверяет полноту: если ответ на нужном языке, но слабый (`is_weak`: диагноз пуст или из шаблона, своих шагов меньше двух), делается один повтор с температурой `TUTOR_RETRY_TEMPERATURE` в том же бюджете времени, и из двух ответов берётся лучший по `quality`.

### 7. Казахские правки

`Tutor.answer` для записей на казахском применяет `app/kk_fix.py:fix_kk_answer` ко всем полям: окончание после числа цифрами выбирается по сингармонизму чтения числа (`4-ге` → `4-ке`, `6-ге` → `6-ға`; меняется только уже стоящее окончание того же падежа), русские слова-кальки заменяются казахскими (`например` → `мысалы`). Язык проверяется до этих правок, потому что они заменяют русские слова казахскими.

### 8. Ответ

`app/server.py:answer` ещё раз проверяет, что диагноз не пуст и шагов не меньше двух (иначе `fallback_answer`), и возвращает `TutorAnswer.to_dict()` со статусом 200. Заголовок `X-Tutor-Source` показывает источник: `model`, `reference` (эталон группы) или `template` (запасной разбор); `X-Tutor-Fallback: 1` ставится для `reference` и `template`.

## Данные и обучение

```mermaid
flowchart LR
    A[data/train.csv<br/>+ data/synth/synth_final.csv<br/>merge_train.py, доля 0.3] --> B[train/train_lora.py<br/>LoRA]
    B --> C[слияние с весами<br/>merged/]
    C --> D[scripts/build_gguf.py<br/>f16 → imatrix → Q4_0]
    D --> E[models/model.gguf в образе]
    S[data/synth/gen_tasks.py<br/>задачи новых тем] --> T[data/synth/gen_refs.py<br/>учитель + фильтры]
    T --> A
```

- **Данные.** `data/train.csv` — задачи с эталонными разборами (`ref_diagnosis`, `ref_hints`, `ref_check`). Для новых тем `data/synth/gen_tasks.py` строит условия и ошибки ученика кодом, а `data/synth/gen_refs.py` получает разборы от модели-учителя и пропускает через фильтры (`json`, `format`, `length`, `leak`, `lang`, `style`); принятые строки скрипт пишет в `data/synth/synth_train.csv`, итоговый набор после `--finalize-only` — `data/synth/synth_final.csv` (подробности в `data/synth/README.md`). В репозитории лежит только `synth_final.csv`: `data/synth/merge_train.py` смешивает его с `data/train.csv` (доля синтетики 0.3), без него при `SYNTH_SHARE > 0` ноутбук останавливается.
- **Обучение.** `train/train_lora.py` кодирует пример так же, как сервис (`SYSTEM_PROMPT`, `user_message`, `reference_json` из `app/tutor.py`), считает лосс только по токенам ответа и после каждой эпохи сохраняет адаптер; в рецепте v1.2 у 0.7 строк `data/train.csv` в сообщении задачи стоит эталон другой записи той же группы, как в образе (`ref_share` в `scripts/final_recipe.py`); в конце веса сливаются в `--out`. `--extra` подключает дополнительные CSV.
- **Сборка.** `kaggle/train.ipynb` по конфигу первой ячейки (`COMMIT`, `SYNTH_SHARE`, `SYNTH_CSV` и др.) вызывает шаги `scripts/final_recipe.py`: `merge` → `train` → `gguf` (версия llama.cpp из базового образа, `LLAMA_TAG`) → `report`, затем прогоняет бенч и печатает sha256 файла. Подробности — в [kaggle/README.md](../kaggle/README.md).
- **Квантование.** `scripts/build_gguf.py` (`make gguf`): f16 → imatrix на текстах в формате сервиса → Q4_0, IQ4_NL, Q4_K_M, Q8_0; выбор кванта — `bench/QUANT.md`.

## Проверка

- **Бенч.** `bench/run_bench.py` прогоняет `data/check.csv` через сервис или напрямую (`--url`), считает долю корректного JSON, утечки, язык и время, пишет `bench_results.json` и отчёт `BENCH_REPORT.md` (`bench/report.py`). `bench/speed.py` — скорость в ток/с (медиана по записям), `bench/score_ref.py` — близость к эталонам (chrF), `bench/analyze.py` — разбор по предмету, языку и верности ответа с худшими записями.
- **Отложенные темы.** `train/split_topics.py` откладывает темы целиком (обе языковые версии): обучение на `data/synth/train_minus_holdout.csv`, бенч и `score_ref` на `data/synth/holdout_topics.csv`. `FEWSHOT_CSV` позволяет не подсматривать отложенные темы и в подборе примеров.
- **Тесты.** `python -m pytest` (каталог `tests/`): `test_tutor.py` — промпт, разбор, подбор примеров; `test_leak_masking.py` — формы записи ответа и маскировка; `test_robustness.py` — любые тела запроса, языки, обрезанный JSON, бюджет времени, entrypoint и флаги Makefile; `test_server.py` — HTTP-эндпоинты на rule-бэкенде; `test_kk_fix.py` — казахские правки; `test_platforms.py` — выбор числа потоков. Страницы `web/` проверяют свои тесты (`test_teacher_page.py`, `test_poll_page.py`, `test_offline_cache.py` и др.).

## Веб-страницы

Каталог `web/` отдаёт тот же сервис (`app/demo.py`: `/web/…` — статика, `/` — главная, `/sw.js` — service worker с корня сайта). Без сборки, библиотек и внешних адресов. Верхняя панель общая для всех страниц (`shell.css`, на телефоне `phone.css`), фразы ru и kk — `phrases.js` и словари в самих скриптах страниц.

| Страница | Скрипты | Стили | Описание |
| --- | --- | --- | --- |
| `/` (`index.html`) — репетитор | `app.js`, `phrases.js`, `think.js`, `similar.js`, `confid.js`, `path.js`, `qr.js`, `class.js`, `errmap.js`, `tour.js`, `projector.js`, `glow.js`, `motion.js`, `pwa.js` | `style.css`, `flow.css`, `tour.css`, `class.css`, `errmap.css`, `projector.css`, `glow.css`, `path.css`, `confid.css`, `qr.css`, `think.css`, `motion.css`, `compact.css`, `shell.css`, `phone.css` | [demo/README_PARTS.md](demo/README_PARTS.md) |
| `/web/practice.html` — тренажёр | `practice.js`, `phrases.js`, `confid.js`, `projector.js`, `theme.js`, `glow.js`, `pwa.js` | `teacher.css`, `practice.css`, `confid.css`, `projector.css`, `glow.css`, `shell.css`, `phone.css` | [PRACTICE.md](PRACTICE.md) |
| `/web/teacher.html` — кабинет учителя | `teacher.js`, `phrases.js`, `errmap.js`, `projector.js`, `theme.js`, `glow.js`, `motion.js`, `pwa.js` | `teacher.css`, `errmap.css`, `projector.css`, `glow.css`, `motion.css`, `shell.css`, `phone.css` | [TEACHER.md](TEACHER.md) |
| `/web/poll.html` — «Вопрос классу» | `poll.js`, `theme.js`, `pwa.js` | `style.css`, `poll.css`, `shell.css`, `phone.css` | [CLASS_MODE.md](CLASS_MODE.md#после-проверки-листок-было--стало-вопрос-классу) |
| `/web/ready.html` — готовность к показу | `ready.js`, `phrases.js`, `theme.js`, `pwa.js` | `teacher.css`, `ready.css`, `shell.css`, `phone.css` | [DEMO_LIVE.md](DEMO_LIVE.md) |
| `/web/live.html` — живой разбор | `live.js`, `theme.js` | `teacher.css`, `live.css`, `shell.css` | [DEMO_LIVE.md](DEMO_LIVE.md) |

Кроме страниц: `sw.js` (офлайн-кэш первых пяти страниц, список `ASSETS`), `manifest.webmanifest` и `icons/` (установка как приложение), `teacher.demo.csv` и `teacher.demo.lessons.json` (примеры для кабинета, без верных ответов). Что каждая страница подключает и что лежит в кэше, сверяют `tests/test_offline_cache.py` и `tests/test_docs_features.py`.
