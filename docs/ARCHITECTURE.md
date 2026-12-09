# Архитектура

Сервис получает задачу, верный ответ и ответ ученика и всегда возвращает JSON `{diagnosis, hint_steps, check_question}` на языке записи. Все числа проекта — в [README](../README.md) (метки из `docs/numbers.json`), здесь только устройство.

## Путь запроса

```mermaid
flowchart TD
    A[POST /tutor] --> B[Нормализация входа<br/>normalize_row]
    B --> C[Промпт<br/>build_messages]
    C --> D[llama-server<br/>response_format json_schema]
    D --> E[Разбор и достройка JSON<br/>parse_or_repair]
    E --> F[Маскировка утечек и запасные поля<br/>remove_leaks]
    F --> G{Язык ответа<br/>совпал?<br/>language_ok}
    G -- да --> J[200 + JSON]
    G -- нет, бюджет есть --> H[Повтор с пометкой языка<br/>LANG_NOTE]
    H --> I{Язык совпал?}
    I -- да --> J
    I -- нет --> K[Замена полей не на том языке<br/>force_language]
    G -- нет, бюджета нет --> K
    K --> J
    D -. таймаут / сбой .-> E
    B -. любое исключение .-> L[fallback_answer]
    L --> J
```

Порядок в коде: `Tutor.answer` вызывает `Tutor._attempt` (генерация, разбор, маскировка), затем проверяет язык. Ниже шаги в порядке прохождения запроса.

### 1. Вход и нормализация

`app/server.py:answer` читает тело запроса как байты и сам разбирает JSON (`utf-8-sig`, битое тело превращается в пустой словарь). `normalize_row` приводит четыре поля (`subject`, `task`, `correct_answer`, `student_answer`) к строкам через `as_text` (числа, `null`, списки, `bool`), а язык — через `app/tutor.py:normalize_language`: `KK`, `kz`, `қаз`, `Russian` дают `kk`/`ru`, а при неизвестном значении язык определяется по казахским буквам в задаче и ответе ученика (`looks_kazakh`), по умолчанию `ru`. Поэтому ни одно тело запроса не даёт 422. Весь вызов обёрнут в `try`: любое исключение возвращает `fallback_answer(lang)`.

### 2. Промпт

`app/tutor.py:build_messages` собирает сообщения: системная инструкция `prompts/system.txt`, затем, если включены примеры, пары «задача → эталонный JSON» (`user_message`, `reference_json`) и сообщение с текущей задачей. Примеры — либо фиксированные из `data/train.csv` (`load_fewshot`, `FEWSHOT_K`), либо ближайшие по символьным 3-граммам того же языка и предмета (`Retriever.top`, при `FEWSHOT_MODE=retrieve`); источник можно заменить через `FEWSHOT_CSV`. В образе `FEWSHOT_K=0`: модель обучена отвечать без примеров, и промпт при обучении (`train/train_lora.py`) строится теми же функциями.

### 3. Генерация в llama-server

`app/tutor.py:LlamaCppBackend.generate` отправляет запрос в `/v1/chat/completions` с `response_format: json_schema` (`ANSWER_SCHEMA`: диагноз, 2–4 шага, вопрос), `temperature: 0`, `max_tokens` из `LLAMA_MAX_TOKENS` и `enable_thinking: false`. Таймаут — `LLAMA_TIMEOUT`. Сам `llama-server` поднимает `docker/entrypoint.sh` с флагами из `scripts/llama_server_args.sh` и до запуска сервиса ждёт `/health` не дольше `LLAMA_WAIT` секунд; при неудаче контейнер завершается с кодом 1. Остальные бэкенды: `RuleBackend` (шаблон без модели) и `HFBackend` (transformers, для отладки).

### 4. Разбор и достройка

`app/tutor.py:parse_or_repair`: сначала `parse_answer` берёт объект `{…}` из текста и проверяет типы; если JSON обрезан (упёрлись в `max_tokens`), `repair_truncated` через `_closed_prefix` находит самый длинный префикс с закрытыми значениями и дописывает скобки. Незакрытое поле или шаг отбрасывается целиком. Ошибка бэкенда в `Tutor._attempt` превращается в пустой разбор, и дальше его заполняют запасные поля.

### 5. Маскировка утечек и запасные поля

`app/tutor.py:remove_leaks` для неверного ответа ученика применяет `app/leak.py:mask_answer` к диагнозу, шагам и (строже, `question=True`) к проверочному вопросу, затем отбрасывает всё, где `leaks_answer` всё ещё находит ответ. Если ответ ученика верен, ответ не маскируется. Недостающие части берутся из `FALLBACK` на языке записи: диагноз, вопрос и шагов не меньше двух (не больше четырёх). Что `leak.py` считает записью ответа (формы чисел, дроби, интервалы, итоговый контекст для чисел из условия) — в докстринге модуля; открытые случаи — `tests/LEAK_FINDINGS.md`.

### 6. Проверка языка и повтор

`Tutor.answer` проверяет `language_ok`: наличие казахских букв `әғқңөұүһі` в тексте ответа должно совпадать с языком записи (та же проверка, что в `bench/run_bench.py`). Если нет, генерация повторяется один раз с добавкой `LANG_NOTE` к сообщению пользователя, но только когда первая попытка заняла не больше половины `TUTOR_TIME_BUDGET` и остаётся больше секунды; таймаут повтора равен остатку бюджета. Если повтор тоже не на том языке или бюджета нет, `force_language` заменяет запасным текстом только поля не на том языке, а при безнадёжном случае отдаёт `fallback_answer`.

### 7. Ответ

`app/server.py:answer` ещё раз проверяет, что диагноз не пуст и шагов не меньше двух (иначе `fallback_answer`), и возвращает `TutorAnswer.to_dict()` со статусом 200.

## Данные и обучение

```mermaid
flowchart LR
    A[data/train.csv<br/>data/synth/synth_train.csv] --> B[train/train_lora.py<br/>LoRA]
    B --> C[слияние с весами<br/>merged/]
    C --> D[convert_hf_to_gguf.py<br/>model.gguf Q8_0]
    D --> E[models/model.gguf в образе]
    S[data/synth/gen_tasks.py<br/>задачи новых тем] --> T[data/synth/gen_refs.py<br/>учитель + фильтры]
    T --> A
```

- **Данные.** `data/train.csv` — задачи с эталонными разборами (`ref_diagnosis`, `ref_hints`, `ref_check`). Для новых тем `data/synth/gen_tasks.py` строит условия и ошибки ученика кодом, а `data/synth/gen_refs.py` получает разборы от модели-учителя и пропускает через фильтры (`json`, `format`, `length`, `leak`, `lang`, `style`); принятые строки пишутся в `data/synth/synth_train.csv` (подробности в `data/synth/README.md`).
- **Обучение.** `train/train_lora.py` кодирует пример так же, как сервис (`SYSTEM_PROMPT`, `user_message`, `reference_json` из `app/tutor.py`), считает лосс только по токенам ответа и после каждой эпохи сохраняет адаптер; в конце веса сливаются в `--out`. `--extra` подключает дополнительные CSV.
- **Сборка.** `kaggle/train.ipynb` запускает обучение по конфигу первой ячейки (`COMMIT`, `EXTRA_CSV` и др.), конвертирует веса в GGUF версией llama.cpp из базового образа (`LLAMA_TAG`), прогоняет бенч и печатает sha256 файла. Подробности — в README, раздел «Дообучение».

## Проверка

- **Бенч.** `bench/run_bench.py` прогоняет `data/check.csv` через сервис или напрямую (`--url`), считает долю корректного JSON, утечки, язык и время, пишет `bench_results.json` и отчёт `BENCH_REPORT.md` (`bench/report.py`). `bench/speed.py` — скорость в ток/с (медиана по записям), `bench/score_ref.py` — близость к эталонам (chrF), `bench/analyze.py` — разбор по предмету, языку и верности ответа с худшими записями.
- **Отложенные темы.** `train/split_topics.py` откладывает темы целиком (обе языковые версии): обучение на `data/synth/train_minus_holdout.csv`, бенч и `score_ref` на `data/synth/holdout_topics.csv`. `FEWSHOT_CSV` позволяет не подсматривать отложенные темы и в подборе примеров.
- **Тесты.** `python -m pytest` (каталог `tests/`): `test_tutor.py` — промпт, разбор, подбор примеров; `test_leak_masking.py` — формы записи ответа и маскировка; `test_robustness.py` — любые тела запроса, языки, обрезанный JSON, бюджет времени, entrypoint и флаги Makefile; `test_server.py` — HTTP-эндпоинты на rule-бэкенде.
