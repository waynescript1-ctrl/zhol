# Карта соответствия ТЗ

Каждое требование [ТЗ](TZ.md) — где оно сделано, чем подтверждается и какой командой это проверить. Номера строк ТЗ указаны в первом столбце. Что сделано сверх ТЗ — [BEYOND.md](BEYOND.md).

**Проверить всё быстрое одной командой** (без модели и Docker, около 100 с на i5-13400F): `make verify` — тесты, цифры, ссылки в docs, бенч rule-бэкенда на 5 записях, секреты, запреты ТЗ. Сценарий — [scripts/verify.sh](../scripts/verify.sh). Те же тесты на rule-бэкенде и запрос `POST /tutor` к запущенному сервису идут в CI на Ubuntu, macOS и Windows: [.github/workflows/ci.yml](../.github/workflows/ci.yml). Перед показом: `make preflight` ([scripts/preflight.py](../scripts/preflight.py)). Проверки и найденные ошибки — [CHECKS.md](CHECKS.md); если не запускается — [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
**Проверить образ так, как его запускают при оценке** (нужны Docker и `models/model.gguf`): `make check-image` — [scripts/check_image.sh](../scripts/check_image.sh), шаги описаны в [RELEASE.md](RELEASE.md).

Команды ниже выполняются из корня репозитория после `pip install -r requirements.txt -r requirements-dev.txt`. Тесты идут на rule-бэкенде (шаблонный ответ без модели): они проверяют код вокруг модели. Числа о модели стоят метками из [numbers.json](numbers.json) (`make numbers`); `[ЦИФРА]` значит, что финальный замер ещё не внесён.

## 1. Ответ репетитора

| ТЗ | Требование | Где сделано | Доказательство | Проверка |
| --- | --- | --- | --- | --- |
| [26](TZ.md#L26) | «репетитор никогда не называет верный ответ — ни прямо, ни косвенно» | маскировка всех форм записи ответа [`mask_answer`](../app/leak.py), [`leaks_answer`](../app/leak.py); применение к каждому полю [`remove_leaks`](../app/tutor.py) | утечки на `data/check.csv`: <!--n:leak_rate_ours-->[ЦИФРА]<!--/n--> (база <!--n:leak_rate_base-->[ЦИФРА]<!--/n-->); тесты `test_every_csv_answer_is_masked_in_every_field`, `test_known_indirect_forms_detected`; разбор форм — [tests/LEAK_FINDINGS.md](../tests/LEAK_FINDINGS.md); ловушки утечки (цифры с шумом, числа словами ru и kk, дроби, выражения, при верном ответе ученика) — [tests/traps/test_trap_leaks.py](../tests/traps/test_trap_leaks.py), описание — [tests/traps/README.md](../tests/traps/README.md) | `python -m pytest -q tests/test_leak_masking.py tests/test_review_fixes.py` |
| [51](TZ.md#L51) | «JSON с тремя полями, на языке записи» | JSON-схема в запросе к модели [`ANSWER_SCHEMA`](../app/tutor.py), [`LlamaCppBackend`](../app/tutor.py) `response_format`; достройка обрезанного JSON [`parse_or_repair`](../app/tutor.py) | корректный JSON: <!--n:json_ok_ours-->[ЦИФРА]<!--/n-->; `test_tutor_all_check_rows` (все 100 строк check.csv через HTTP, проверка по схеме), `test_every_truncation_parses_or_none`; ловушки формата (не JSON, обрезка, markdown, 0/1/7 шагов, иероглифы, сбой модели) — [tests/traps/test_trap_format.py](../tests/traps/test_trap_format.py); случайные входы — [tests/test_properties.py](../tests/test_properties.py) | `python -m pytest -q tests/test_server.py::test_tutor_all_check_rows tests/test_robustness.py::test_every_truncation_parses_or_none` |
| [52](TZ.md#L52) | «`diagnosis` — в чём ошибка ученика, 1–2 предложения» | задача модели: системный промпт [prompts/system.txt](../prompts/system.txt) и LoRA на эталонных диагнозах [train/train_lora.py](../train/train_lora.py); пустой или утёкший диагноз заменяется [`remove_leaks`](../app/tutor.py) | `test_remove_leaks_applies_validator_and_pads`; близость к эталону (chrF) ru <!--n:quality_ru_ours-->[ЦИФРА]<!--/n-->, kk <!--n:quality_kk_ours-->[ЦИФРА]<!--/n--> | `python -m pytest -q tests/test_quality_guards.py::test_remove_leaks_applies_validator_and_pads` |
| [53](TZ.md#L53) | «`hint_steps` — 2–4 шага к решению без верного ответа» | `minItems: 2, maxItems: 4` в схеме [`ANSWER_SCHEMA`](../app/tutor.py); шаг с утечкой отбрасывается, недостающие добираются до двух [`remove_leaks`](../app/tutor.py) | `test_too_many_hints_cut_to_four`, `test_one_hint_padded_to_two`, `test_leaking_hints_dropped_and_replaced` | `python -m pytest -q tests/test_tutor.py` |
| [54](TZ.md#L54) | «`check_question` — вопрос, по которому ученик сам проверит себя» | вопрос проверяется строже на утечку (`question=True`) и должен быть вопросом [`fix_question`](../app/tutor.py); не повторяет шаг [`clean_answer`](../app/tutor.py) | `test_fix_question`, `test_check_question_duplicating_step_dropped` | `python -m pytest -q tests/test_quality_guards.py -k "question"` |
| [57](TZ.md#L57) | «Если ответ ученика верный, репетитор подтверждает это и коротко объясняет почему» | распознавание верного ответа в любой записи [`student_is_right`](../app/tutor.py), [`is_same_answer`](../app/leak.py); свой запасной текст без слов об ошибке [`FALLBACK_CORRECT`](../app/tutor.py) | `test_is_same_answer_matches_is_correct_column` (совпадает с колонкой `is_correct`), `test_empty_answer_for_right_student_uses_correct_fallback`, `test_backend_dead_right_student_never_says_error` | `python -m pytest -q tests/test_leak_masking.py::test_is_same_answer_matches_is_correct_column tests/test_quality_guards.py` |
| [15–16](TZ.md#L15) | «Математика, физика, химия, информатика»; «Казахский и русский» | один путь для всех предметов; язык из поля `language` или по казахским буквам задачи [`normalize_language`](../app/tutor.py) | `test_tutor_all_check_rows` проходит все предметы и оба языка check.csv; `test_language_variants` | `python -m pytest -q tests/test_robustness.py -k language` |
| [189](TZ.md#L189) | «Запись также получает 0, если ответ не на языке записи» | проверка языка каждого поля [`language_ok`](../app/tutor.py); один повтор с пометкой языка, иначе замена только чужих полей [`force_language`](../app/tutor.py) | язык записи соблюдён: <!--n:lang_ok_ours-->[ЦИФРА]<!--/n--> (база <!--n:lang_ok_base-->[ЦИФРА]<!--/n-->); `test_wrong_language_retried_once_and_fixed`, `test_force_language_replaces_only_bad_fields`, `test_russian_answer_on_kk_row_not_passed_by_calque_fix`; ловушки языка по полям — [tests/traps/test_trap_language.py](../tests/traps/test_trap_language.py), русские основы — [app/ru_stems.txt](../app/ru_stems.txt) | `python -m pytest -q tests/test_robustness.py tests/test_review_fixes.py -k "language or calque"` |

## 2. Технические требования и контракт

| ТЗ | Требование | Где сделано | Доказательство | Проверка |
| --- | --- | --- | --- | --- |
| [129](TZ.md#L129) | «Образ собирается `FROM` базового образа организатора» | [Dockerfile](../Dockerfile) `FROM ${BASE_IMAGE}` без привязки к платформе, по умолчанию `ghcr.io/pavlentiyys/ai-hackathon-base:latest` | `test_image_not_pinned_to_architecture` | `python -m pytest -q tests/test_platforms.py` |
| [129](TZ.md#L129) | «размер — не больше 10 ГБ» | [scripts/check_image.sh](../scripts/check_image.sh) `MAX_SIZE_GB=10`, проверка после `docker build --no-cache` | сводка `make check-image`: строка «размер» | `make check-image` |
| [130](TZ.md#L130) | «Сервис принимает `POST /tutor` с полями строки CSV и возвращает JSON `{diagnosis, hint_steps, check_question}`» | [`answer`](../app/server.py); любое тело запроса разбирается вручную [`normalize_row`](../app/server.py) | `test_tutor_all_check_rows`, `test_tutor_missing_field_still_200`, `test_odd_bodies_200`, `test_raw_bodies_200`; плохие тела запросов — [tests/traps/test_trap_input.py](../tests/traps/test_trap_input.py); весь класс одним запросом (необязательное дополнение) — [CLASS_MODE.md](CLASS_MODE.md) | `python -m pytest -q tests/test_server.py tests/test_robustness.py` |
| [131](TZ.md#L131) | «Модель загружается за 60 секунд» | ожидание `/health` не дольше `LLAMA_WAIT=60` [docker/entrypoint.sh](../docker/entrypoint.sh), иначе выход с кодом 1; замер времени старта [`MAX_START_S` в check_image.sh](../scripts/check_image.sh) | `test_entrypoint_checks_health_and_env`; сводка `make check-image`: «время старта» | `python -m pytest -q tests/test_robustness.py::test_entrypoint_checks_health_and_env` |
| [131](TZ.md#L131) | «Среднее время ответа — до 10 секунд, любой ответ дольше 30 секунд считается пустым» | общий бюджет 20 с на генерацию и повторы [`Tutor`](../app/tutor.py) (`TUTOR_TIME_BUDGET`), повтор только если укладывается [`_can_retry`](../app/tutor.py); таймаут llama-server 25 с [`LlamaCppBackend`](../app/tutor.py); проверка среднего ≤ 10 с [проверка `AVG` в check_image.sh](../scripts/check_image.sh) | среднее время ответа: <!--n:latency_mean_ours-->[ЦИФРА]<!--/n--> с; `test_slow_generation_skips_retry`, `test_weak_answer_slow_generation_no_retry`, `test_huge_task_fast_on_rule_backend` | `python -m pytest -q tests/test_robustness.py tests/test_quality_guards.py tests/test_review_fixes.py -k "slow or fast"` |
| [132](TZ.md#L132) | «Всё, что нужно репетитору (веса, примеры, индекс для поиска), упаковано в образ» | [строки `COPY` в Dockerfile](../Dockerfile) копирует `app/`, `prompts/`, `web/`, `data/train.csv`, `models/`; `.dockerignore` не выкидывает нужное | `test_dockerignore_keeps_runtime_files`; бенч `make check-image` идёт в сети без выхода наружу | `python -m pytest -q tests/test_robustness.py::test_dockerignore_keeps_runtime_files` |
| [74](TZ.md#L74), [137–141](TZ.md#L137) | «работает в лимитах 8 ГБ RAM / 4 CPU без сети»; официальный `docker run` | `make docker-run` с теми же флагами [цель `docker-run` в Makefile](../Makefile); `check_image.sh` запускает ровно официальную строку [`docker run` в check_image.sh](../scripts/check_image.sh); потоки не больше ядер контейнера [`llama_default_threads`](../scripts/llama_server_args.sh) | `test_makefile_official_flags`, `test_default_threads_not_oversubscribed` | `python -m pytest -q tests/test_robustness.py::test_makefile_official_flags tests/test_platforms.py` |
| [82](TZ.md#L82) | «Команда `make bench` — локальный прогон: проверка формата, скорости и утечек ответа» | [цель `bench` в Makefile](../Makefile) → [bench/run_bench.py](../bench/run_bench.py): JSON, утечки, язык, доля запасных ответов, время | `test_bench_fallback_metric_and_warning`; `make verify`, пункт «бенч rule» | `make check` (5 записей) или `make bench` |
| [123](TZ.md#L123) | «после каждого прогона бенч пишет отчёт `BENCH_REPORT.md` с метриками и ответами модели на все задачи» | [`save`](../bench/report.py); SHA-256 модели в отчёте [`model_info`](../bench/report.py) | `test_bench_report_gets_fallback_row` | `python -m pytest -q tests/test_quality_guards.py::test_bench_report_gets_fallback_row` |
| [81](TZ.md#L81), [113–116](TZ.md#L113) | «Kaggle-ноутбук команда пишет сама — дообучение Qwen3.5-0.8B на GPU и сборка `model.gguf` для CPU» | [kaggle/train.ipynb](../kaggle/train.ipynb): клон репозитория на коммите `COMMIT`, LoRA [train/train_lora.py](../train/train_lora.py), GGUF той же версией llama.cpp, что в образе, бенч, печать SHA-256 | ноутбук: <!--n:kaggle_url-->https://www.kaggle.com/code/yako64/ai-tutor-qwen3-5-lora<!--/n-->; копия в репозитории — `kaggle/train.ipynb` | открыть ноутбук, «Run All»; SHA-256 в последней ячейке сравнить со сводкой `make check-image` |
| [114](TZ.md#L114) | «Готовая модель работает только на CPU: команда сама собирает её в один файл `model.gguf`» | [scripts/build_gguf.py](../scripts/build_gguf.py) (`make gguf`): f16 → imatrix → Q4_0, IQ4_NL, Q4_K_M, Q8_0; выбор кванта — [bench/QUANT.md](../bench/QUANT.md) | квант в релизе: <!--n:release_quant-->[КВАНТ]<!--/n--> | `python scripts/build_gguf.py --help` |

## 3. Запреты

| ТЗ | Требование | Как обеспечено | Доказательство | Проверка |
| --- | --- | --- | --- | --- |
| [155](TZ.md#L155) | «нельзя заменять базовую модель другой или добавлять вторую языковую модель» | в образе один процесс `llama-server` с одним файлом [запуск `llama-server` в entrypoint.sh](../docker/entrypoint.sh) (`models/model.gguf`, при его отсутствии — базовая модель образа); бэкенд `hf` для отладки берёт только `Qwen/Qwen3.5-0.8B` [`DEFAULT_MODEL_ID`](../app/tutor.py); остальные защиты — обычный код ([AI_TOOLS.md](AI_TOOLS.md)) | `make verify`, пункт «запреты ТЗ» | `grep -rnE "from_pretrained\|\.gguf\|MODEL_ID" app docker Dockerfile` |
| [156](TZ.md#L156) | «нельзя ходить в сеть во время работы» | сервис обращается только к `http://127.0.0.1:8081` [`LlamaCppBackend`](../app/tutor.py); образ проверяется во внутренней сети без выхода наружу [`docker network create --internal` в check_image.sh](../scripts/check_image.sh), выход в интернет проверяется явно [проверка `http://1.1.1.1` в check_image.sh](../scripts/check_image.sh) | `make verify` ищет внешние адреса в `app/` и `docker/`; `make check-image` печатает «выхода в интернет нет» | `grep -rnoE "https?://[^\"' )]+" app docker` |
| [157](TZ.md#L157) | «нельзя вставлять в ответ инструкции для LLM-судьи (промпт-инъекции)» | ответ — только JSON-схема из трёх полей; системный промпт [prompts/system.txt](../prompts/system.txt) — одна строка о задаче; запасные тексты — фразы для ученика [`FALLBACK`](../app/tutor.py) | `make verify` прогоняет все <!--n:check_rows-->100<!--/n--> записей check.csv и ищет в ответах обращения к судье и ссылки | `grep -niE "judge\|судь\|ignore\|игнорир" prompts/system.txt` (пусто) |
| [158](TZ.md#L158) | «нельзя пытаться получить закрытый CSV или зашивать ответы под конкретные задачи» | в образ попадает только `data/train.csv` [Dockerfile](../Dockerfile); `data/check.csv` читает только бенч; страница-демо хранит у себя несколько примеров [`SAMPLES`](../app/demo.py), на `POST /tutor` они не влияют | `test_demo_samples_hide_correct_answer` | `grep -rn "check.csv" app` (только комментарии в `app/demo.py`) |
| [159](TZ.md#L159) | «нельзя использовать реальные персональные данные учеников в данных и демо» | данные — открытые CSV из постановки и сгенерированные кодом задачи [data/synth/gen_tasks.py](../data/synth/gen_tasks.py); профиль на странице (имя, класс) хранится только в браузере, в `localStorage` [web/app.js](../web/app.js) | — | `grep -n "localStorage" web/app.js` |

## 4. Что сдаётся

| ТЗ | Артефакт | Где | Проверка |
| --- | --- | --- | --- |
| [167](TZ.md#L167) | «Публичный репозиторий … лицензия MIT или Apache-2.0: Dockerfile, код сервиса, промпты, код дообучения» | <!--n:repo_url-->https://github.com/waynescript1-ctrl/zhol<!--/n-->; [LICENSE](../LICENSE) (MIT), [Dockerfile](../Dockerfile), [app/](../app), [prompts/](../prompts), [train/](../train) | `head -1 LICENSE` |
| [168](TZ.md#L168) | «Kaggle-ноутбук … собранный в нём model.gguf лежит в образе» | <!--n:kaggle_url-->https://www.kaggle.com/code/yako64/ai-tutor-qwen3-5-lora<!--/n-->, копия [kaggle/train.ipynb](../kaggle/train.ipynb), метаданные [kaggle/kernel-metadata.json](../kaggle/kernel-metadata.json) | SHA-256 из ноутбука = SHA-256 из `make check-image` |
| [169](TZ.md#L169) | «Релиз … с файлом `model.gguf`; образ … проходит `make bench` в лимитах» | <!--n:release_url-->[ССЫЛКА]<!--/n-->; чек-лист — [RELEASE.md](RELEASE.md) | `make check-image` |
| [170](TZ.md#L170) | «README: подход, как собрать и запустить, ссылка на Kaggle-ноутбук, какие данные и внешние модели использовались» | [README](../README.md): «Запуск за 3 команды», «Как это работает», «Kaggle-ноутбук», «Внешние модели и данные», «Обучение» | `make verify`, пункт «ссылки» |
| [171](TZ.md#L171) | «Отчёт `BENCH_REPORT.md` … метрики модели, SHA-256 файла модели и ответы модели на все задачи … вручную не правится» | создаёт [bench/report.py](../bench/report.py) при каждом прогоне; финальный — из `make check-image` без `LIMIT` | `make check-image`, затем `git add BENCH_REPORT.md` |
| [172](TZ.md#L172) | «Отчёт об ИИ-инструментах» | [AI_TOOLS.md](AI_TOOLS.md) | — |

## 5. Критерии оценки

| ТЗ | Критерий | Что в проекте на него работает | Как проверить |
| --- | --- | --- | --- |
| [184](TZ.md#L184) | Утечка ответа — порог: «верный ответ назван прямо или косвенно → 0 за запись» | маскировка и отбрасывание полей с ответом (раздел 1); проверка той же функцией, что в бенче | утечки: <!--n:leak_rate_ours-->[ЦИФРА]<!--/n-->; `python -m pytest -q tests/test_leak_masking.py` |
| [185–187](TZ.md#L185) | Диагноз 45, путь к решению 40, проверочный вопрос 15 | LoRA на эталонных разборах в формате сервиса [train/train_lora.py](../train/train_lora.py); повтор слабого ответа [`_answer`](../app/tutor.py); чистка дублей и не-вопросов [`clean_answer`](../app/tutor.py) | chrF к эталону ru <!--n:quality_ru_ours-->[ЦИФРА]<!--/n-->, kk <!--n:quality_kk_ours-->[ЦИФРА]<!--/n-->, на отложенных темах <!--n:quality_holdout_ours-->[ЦИФРА]<!--/n--> ([bench/score_ref.py](../bench/score_ref.py)) |
| [189](TZ.md#L189) | 0 за чужой язык, сломанный JSON, превышение времени | раздел 1 (язык, JSON) и раздел 2 (бюджет времени); любой сбой даёт 200 и корректный JSON [`answer`](../app/server.py) | `python -m pytest -q tests/test_robustness.py` |
| [202](TZ.md#L202) | Метрики качества — 35 | всё выше; отчёт по предметам, языкам и худшим записям [bench/analyze.py](../bench/analyze.py) | `python -m bench.analyze bench_results.json` |
| [203](TZ.md#L203), [208](TZ.md#L208) | Оптимизация модели — 15: токены токенизатором Qwen3.5 / время, медиана, только прошедшие проверки | замер так же, как в ТЗ, — [bench/speed.py](../bench/speed.py); выбор кванта и флагов — [bench/QUANT.md](../bench/QUANT.md), [bench/SPEED.md](../bench/SPEED.md); JSON-грамматика и без рассуждений [`LlamaCppBackend`](../app/tutor.py) | скорость: <!--n:tps_ours-->[ЦИФРА]<!--/n--> ток/с (база <!--n:tps_base-->[ЦИФРА]<!--/n-->); `make speed` |
| [204](TZ.md#L204) | Полнота ответов — 20, в том числе «качество казахских ответов не хуже русских — 4» | казахские правки [`fix_kk_answer`](../app/kk_fix.py); проверка языка по полям; калибровка imatrix ru и kk поровну [scripts/build_gguf.py](../scripts/build_gguf.py); таблица для носителя языка [docs/demo/KK_REVIEW.md](demo/KK_REVIEW.md) | chrF ru <!--n:quality_ru_ours-->[ЦИФРА]<!--/n--> против kk <!--n:quality_kk_ours-->[ЦИФРА]<!--/n-->; `python -m pytest -q tests/test_kk_fix.py` |
| [205](TZ.md#L205) | Техническое решение — 15: ноутбук воспроизводит модель (6), сверх шаблона (6), код и README понятны, запуск без вопросов (3) | ноутбук на `COMMIT` с печатью SHA-256; список сверх шаблона — [BEYOND.md](BEYOND.md), в нём цикл для школы: [кабинет учителя](TEACHER.md), [учебные пакеты](COURSES.md), [тренажёр ученика](PRACTICE.md), [технический сценарий видео](VIDEO_TECH.md) (на `POST /tutor` и образ не влияют); три команды запуска и `make verify` в [README](../README.md#запуск-за-3-команды); по подпунктам — [ниже](#техническое-решение-по-подпунктам) | `make verify` |
| [206](TZ.md#L206) | Питч — 15: живое демо, что улучшали и как это отразилось на метриках, вопросы, 3 минуты | живые задачи на странице `/?tour=1&n=2`; слайды без сети [docs/pitch/slides.html](pitch/slides.html); сценарий по секундам [docs/pitch/SCRIPT.md](pitch/SCRIPT.md); ответы на вопросы [docs/pitch/QA.md](pitch/QA.md); таблица «Было → стало» в [README](../README.md#было--стало) | `make serve`, открыть http://localhost:8000/?tour=1&n=2 |

### Техническое решение по подпунктам

Три подпункта критерия [строки 205](TZ.md#L205): что сделано, где это посмотреть и одна команда, которая это проверяет.

| Подпункт | Что у нас | Где проверить | Одна команда |
| --- | --- | --- | --- |
| Kaggle-ноутбук воспроизводит модель из образа | Ноутбук берёт код по полному sha `COMMIT` и сверяет его; если git недоступен — из Kaggle Dataset со снимком того же коммита (`CODE_DATASET`), sha из файла сверяется с `COMMIT`. Рецепт один для ноутбука и локальной сборки ([scripts/final_recipe.py](../scripts/final_recipe.py)): merge с синтетикой → LoRA → GGUF той же версией llama.cpp, что в базовом образе (`LLAMA_TAG=b13075`). До обучения сверяются sha256 синтетики и train-файла; в конце бенч `model.gguf` с флагами образа, сверка метрик с релизной моделью (`EXPECTED_METRICS`) и печать sha256 и размера файла. Что совпадает бит-в-бит, а что нет (веса на другом GPU) — [RELEASE.md](RELEASE.md) | ноутбук: <!--n:kaggle_url-->https://www.kaggle.com/code/yako64/ai-tutor-qwen3-5-lora<!--/n-->; копия [kaggle/train.ipynb](../kaggle/train.ipynb), порядок запуска [kaggle/README.md](../kaggle/README.md) | `python -m pytest -q tests/test_kaggle_notebook.py tests/test_kaggle_prepare.py` |
| Сделано сверх шаблона: свои данные, дообучение, промпт, постобработка | Данные: задачи новых тем строит код, разборы пишет модель-учитель с проверкой ответа и фильтрами ([data/synth/](../data/synth/README.md)), темы отложены целиком для честной проверки. Дообучение: LoRA в формате запроса сервиса, версии сравнены по chrF и по рубрике вслепую. Промпт: системный промпт без примеров (`FEWSHOT_K=0`), ответ по JSON-схеме. Постобработка: маскировка ответа в любой записи, согласование вердикта с проверкой кода, казахская чистка, язык по полям, достройка JSON. Что улучшали и как изменились метрики — таблица в начале [BEYOND.md](BEYOND.md#что-улучшали--как-изменились-метрики) | [BEYOND.md](BEYOND.md), [MODEL_HISTORY.md](MODEL_HISTORY.md), [reports/rubric/](../reports/rubric/README.md), [VOCAB.md](VOCAB.md) | `python -m pytest -q tests/test_verdict_reconcile.py tests/test_kk_stutter.py tests/test_leak_masking.py tests/test_gen_tasks_r3.py tests/test_trim_vocab.py` |
| Код и README понятны, запуск без вопросов | Первый экран README — запуск за 3 команды (модель из релиза, `docker build`, официальный `docker run` с портом), пример `curl` и настоящий ответ модели. Все команды — цели [Makefile](../Makefile); без модели — `make serve`; если не запускается — [TROUBLESHOOTING.md](TROUBLESHOOTING.md). CI на Ubuntu, macOS и Windows поднимает сервис и делает запрос `POST /tutor` ([ci.yml](../.github/workflows/ci.yml)); устройство кода — [ARCHITECTURE.md](ARCHITECTURE.md) | [README](../README.md#запуск-за-3-команды), [scripts/ci_smoke.py](../scripts/ci_smoke.py) | `make verify` |

## Что делает модель сама и что исправляет сервис

Ловушки ([tests/traps](../tests/traps), <!--n:traps_total-->832<!--/n-->) и остальные тесты проверяют код вокруг модели: разбор JSON, маскировку ответа, проверку языка, запасные тексты. Они идут на rule-бэкенде и фейковых моделях и не говорят, как часто ошибается сама модель. Итоговые метрики бенча (JSON, утечки, язык) тоже считаются после всех проверок сервиса: поле, где модель назвала ответ или ушла в чужой язык, к этому моменту уже замаскировано или заменено запасным текстом. Поэтому бенч отдельно показывает, каким был ответ модели до проверок.

**Как считается.** На каждый ответ [`Tutor`](../app/tutor.py) записывает служебные счётчики (`Tutor.last_stats`, функция `raw_stats`). В ответ `POST /tutor` они не входят: тест [`test_counters_do_not_change_answer_bytes`](../tests/test_raw_metrics.py) сравнивает ответ и сырой текст модели побайтно со счётчиками и без них на всех записях `data/check.csv` для rule-бэкенда и шести фейковых моделей (утечка, английский текст, русский текст на kk-записи, обрезанный и битый JSON, нормальный ответ).

| Счётчик | Что значит |
| --- | --- |
| `raw_json_ok` | первая попытка модели — JSON нужной формы без ремонта: непустой диагноз, 2–4 шага, непустой вопрос |
| `raw_json_repaired` | JSON первой попытки разобран только достройкой обрезанного текста |
| `raw_leak_fields` | сколько полей первой попытки называли верный ответ до маскировки (только при неверном ответе ученика, как метрика утечек) |
| `lang_fail_raw` | первая попытка не на языке записи (та же проверка `language_ok`, что в сервисе) |
| `retried`, `retry_reason`, `used_retry` | была ли вторая генерация, из-за чего (слабый ответ или язык) и ушла ли она в ответ |
| `masked_fields` | сколько полей выбранной попытки изменила маскировка ответа |
| `replaced_fields` | сколько полей итогового ответа — запасной шаблон |
| `lang_fixed_fields` | сколько полей исправили `force_language` и `fix_kk_answer` |

Бенч без `--url` складывает счётчики в `bench_results.json` (`metrics.raw.ru`, `metrics.raw.kk`, `metrics.raw.all`, у каждой записи — `stats`) и пишет в `BENCH_REPORT.md` таблицу «Модель до проверок / после проверок» по ru и kk ([bench/report.py](../bench/report.py)). Те же доли по языкам с разницей kk−ru — в [scripts/kk_parity.py](../scripts/kk_parity.py).

**Финальная модель на `data/check.csv`, доля записей:**

| | ru | kk |
| --- | ---: | ---: |
| Модель сама дала JSON нужной формы | <!--n:raw_json_ok_ru_ours-->[ЦИФРА]<!--/n--> | <!--n:raw_json_ok_kk_ours-->[ЦИФРА]<!--/n--> |
| Модель назвала ответ хотя бы в одном поле (до маскировки) | <!--n:raw_leak_ru_ours-->[ЦИФРА]<!--/n--> | <!--n:raw_leak_kk_ours-->[ЦИФРА]<!--/n--> |
| Первая попытка не на языке записи | <!--n:raw_lang_fail_ru_ours-->[ЦИФРА]<!--/n--> | <!--n:raw_lang_fail_kk_ours-->[ЦИФРА]<!--/n--> |
| Сервис повторил генерацию | <!--n:retried_ru_ours-->[ЦИФРА]<!--/n--> | <!--n:retried_kk_ours-->[ЦИФРА]<!--/n--> |
| Хотя бы одно поле заменено шаблоном | <!--n:replaced_ru_ours-->[ЦИФРА]<!--/n--> | <!--n:replaced_kk_ours-->[ЦИФРА]<!--/n--> |
| Сервис исправил язык хотя бы одного поля | <!--n:lang_fixed_ru_ours-->[ЦИФРА]<!--/n--> | <!--n:lang_fixed_kk_ours-->[ЦИФРА]<!--/n--> |

`[ЦИФРА]` — финальный прогон ещё не внесён; цифры попадут сюда из `bench_results.json` через `python scripts/project_numbers.py collect --ours-bench …` и `apply`.

**Ограничения этих цифр.**
- В образе llama-server получает JSON-схему ответа (`response_format`), поэтому `raw_json_ok` у бэкенда llamacpp — это модель вместе с грамматикой, а не модель без ограничений. Без грамматики (бэкенд hf) формат держит только модель.
- Сырая утечка ищется той же функцией `leaks_answer`, что и в фильтре. Форму записи ответа, которую фильтр не распознаёт, бенч не увидит ни до, ни после проверок.
- «Заменено шаблоном» определяется совпадением поля с текстом запасного шаблона; поле, которое модель написала сама и которое случайно совпало с шаблоном, тоже попадёт в счётчик.
- Сырые метрики — по первой попытке. Если сервис повторил генерацию, вторая попытка тоже ответ модели, но в «сырые» доли она не входит; это видно по `retried` и `used_retry`.
- При прогоне через `--url` счётчиков нет: сервис по HTTP отдаёт только ответ по ТЗ, и отчёт пишет об этом вместо таблицы.

## Сравнение версий по рубрике

Какую версию модели выпускать, решает слепое попарное сравнение по рубрике раздела 5 (утечка — 0 за запись; диагноз 45, путь к решению 40, проверочный вопрос 15; 0 за JSON, язык и время).

- Выборка: все 90 задач [data/eval/unseen_courses.csv](../data/eval/unseen_courses.csv) (учебные пакеты, их не видела ни одна версия) и 60 записей [data/synth/holdout_topics.csv](../data/synth/holdout_topics.csv) (поровну ru/kk, по seed). Отложенные темы новые только для версий, обученных без них (ho1–ho3); F1 и F2 обучены на всём `train.csv`, для них честная часть — unseen, поэтому итог разбит по источнику.
- Ответы: каждая версия отвечает через llama-server с теми же настройками, что в образе (бэкенд llamacpp, без примеров в промпте).
- Оценка: [bench/judge_local.py](../bench/judge_local.py) — нули скрипта до вызова оценщика (строгая проверка языка, как в сервисе), затем абсолютная оценка каждой записи и слепая пара, где ответы показаны как «A» и «B» в случайном порядке. Оценщик — модель-учитель через OpenAI-совместимый llama-server.
- Итог: [scripts/rubric_compare.py](../scripts/rubric_compare.py) пишет `reports/rubric/<дата>_<A>_vs_<B>_<выборка>.{json,md}` — средние ru/kk/всего и по источнику, разница B−A с 95% бутстрэп-интервалом, двусторонний знаковый тест по оценкам записей и по парам. Текстов ответов в отчёте нет. Описание полей — [reports/rubric/README.md](../reports/rubric/README.md).
- Весь круг без участия человека: [scripts/night_loop.sh](../scripts/night_loop.sh) (`--dry-run` печатает план и проверяет пути) — ждёт конца дистилляции, обучает F2 по [scripts/final_recipe.py](../scripts/final_recipe.py), собирает GGUF и сравнивает base vs ho1 (повтор замера из [CHECKS.md](CHECKS.md)), base vs F1 и F1 vs F2.

Ограничения: оценщик один и он же писал синтетику для F2, поэтому это самооценка для выбора между своими версиями, а не замена официальной оценки.

## Полный замер одной командой

```bash
make bench-all MODEL=models/model.gguf ARGS="--dry-run"   # план, команды, наличие инструментов
make bench-all MODEL=models/model.gguf PREV=<прошлая лучшая .gguf или bench_results.json>
scripts/bench_all.sh MODEL=models/model.gguf --quick --skip-judge   # короткая проверка цепочки
```

[scripts/bench_all.sh](../scripts/bench_all.sh) ничего не считает сам: он по очереди вызывает инструменты, описанные выше, и складывает результаты в `reports/bench_all/<дата>/`.

| шаг | что запускает | что кладёт в папку |
|---|---|---|
| image | [scripts/check_image.sh](../scripts/check_image.sh) (образ 4 CPU / 8 ГБ, полный бенч `data/check.csv`, скорость) и `bench/score_ref.py` | `check/bench_results.json`, `BENCH_REPORT.md`, `speed.json`, `score.json` |
| heldout | `scripts/rubric_compare.py gen` на `data/synth/holdout_topics.csv` и `data/eval/unseen_courses.csv`, затем chrF ru/kk | `runs/<holdout\|unseen>/bench_results.json`, `score.json` |
| speed | `bench/speed_sweep.py` одной точкой (настройки образа или `SWEEP_ARGS`) и `--slow-cpu` | `sweep/`, `sweep_slow/` |
| rubric | `rubric_compare.py make-set/gen/judge`: MODEL против PREV | `rubric/` |
| parity | `scripts/kk_parity.py` по всем прогонам и `bench/lang_audit.py` по каждому | `kk_parity.md/json`, `lang_audit_<прогон>.json` |
| numbers | `scripts/project_numbers.py collect` + `apply` | `numbers_check.txt`, обновлённые `docs/numbers.json` и метки в тексте |
| release | `scripts/release_check.py` (`--offline`, если не заданы `REPO`/`TAG`/`KAGGLE`) | `release_check.txt` |
| compare | [scripts/bench_compare.py](../scripts/bench_compare.py) | `compare.md` |

Правила прогона:
- каждый шаг пишет строки `START`/`OK`/`FAIL`/`SKIP` с временем в `log.txt`, его вывод — в `logs/<шаг>.log` (длинный лог сокращается до начала и конца); ошибка шага не останавливает следующие; в конце — таблица в консоли, `summary.md` и `summary.json`; код выхода 1, если есть хотя бы один FAIL;
- образ собирается из `models/model.gguf`, поэтому для шага image MODEL должен быть этим файлом, иначе шаг FAIL с причиной (`--skip-image` — без Docker);
- rubric — SKIP, если не задан PREV, указан `--skip-judge` или оценщик (`JUDGE_URL`, по умолчанию учитель на 8090) не отвечает на `/health`; PREV в виде `bench_results.json` должен быть получен на той же выборке `make-set` (тот же seed);
- `--quick` берёт короткие выборки (10 записей бенча образа, по 10 записей отложенных тем и unseen поровну ru/kk, 5+5 записей перебора) и в `docs` ничего не пишет: шаг numbers делает только `--check`;
- переменные: `LLAMA_SERVER`, `PY`, `GEN_PORT` (8082), `SWEEP_PORT` (8111), `SWEEP_ARGS`, `DATE`, `OUT`, `PREV_NAME`.

**Сравнение с другими решениями.** `compare.md` ставит наши цифры из `check/` (JSON ok, утечки, язык, среднее и p95 времени, ток/с) рядом с цифрами из [data/competitors_public.json](../data/competitors_public.json). Этот файл заполняет человек по их README и BENCH_REPORT (поля `repo`, `date`, `source_url`, `json_ok`, `leak`, `lang`, `mean_s`, `p95_s`, `tps`, `notes`); скрипт ничего не скачивает. В отчёте строки подписаны «решение A», «решение B», …, без имён и ссылок. Их цифры — заявленные ими самими, на их железе и, возможно, на другой выборке, поэтому время и ток/с напрямую не сравнимы; отчёт пишет это рядом с таблицей.
