# Сверх требований

Что есть в проекте сверх [ТЗ](TZ.md) и репозитория-шаблона. В каждом пункте — что это даёт ученику, учителю или тому, кто запускает, и где это лежит в коде или тестах. Соответствие самим требованиям ТЗ — [EVALUATION.md](EVALUATION.md). Всё, что помечено тестом, проверяет `make verify`.

## Качество ответов

1. **Модель обучена в формате сервиса.** Пример для LoRA собирается теми же функциями, что запрос в сервисе (системный промпт, сообщение, эталонный JSON), лосс только по ответу, поэтому в образе модель отвечает без примеров в промпте и промпт короче. [train/train_lora.py](../train/train_lora.py), [`build_messages`](../app/tutor.py)
2. **Ответ по JSON-схеме прямо в llama-server.** Грамматика не даёт модели выйти из формата `{diagnosis, hint_steps[2–4], check_question}`. [`ANSWER_SCHEMA`](../app/tutor.py), [`LlamaCppBackend`](../app/tutor.py), тест `test_answer_schema_shape`
3. **Рассуждения модели выключены.** Ответ сразу в JSON, без скрытого «думания», которое съедает время и токены. [`LlamaCppBackend`](../app/tutor.py)
4. **Повтор слабого ответа.** Если диагноз пуст или из шаблона, а своих шагов меньше двух, — один повтор с чуть большей температурой; берётся лучший из двух. [`_answer`](../app/tutor.py), [`is_weak`](../app/tutor.py), [`quality`](../app/tutor.py), тесты `test_weak_answer_retried_with_higher_temperature`, `test_weak_retry_not_better_keeps_first`
5. **Чистка полей.** Шаги без дублей и без копии диагноза; проверочный вопрос действительно вопрос (по вопросительным словам ru и частицам kk) и не повторяет шаг. [`fix_question`](../app/tutor.py), [`clean_answer`](../app/tutor.py), тесты `test_fix_question`, `test_clean_answer_dedupes_steps_and_diagnosis_copy`
6. **Верный ответ ученика.** Распознаётся в другой записи (`0,5` и `1/2`, с единицами), подтверждается без слов об ошибке и без повторения самого числа. [`student_is_right`](../app/tutor.py), [`FALLBACK_CORRECT`](../app/tutor.py), тесты `test_is_same_answer_matches_is_correct_column`, `test_correct_student_answer_not_repeated`
7. **Подбор похожих задач (RAG).** По желанию (`FEWSHOT_MODE=retrieve`) в промпт идут ближайшие задачи того же языка и предмета по символьным 3-граммам. [`Retriever`](../app/tutor.py), тест `test_retriever_same_language_subject_and_correctness`

## Безопасность ответа

8. **Ответ ловится в любой записи числа.** `0,61` и `0.610`, `−512` / `минус 512`, `65 499`, смешанные и простые дроби, `\frac`, степени, `1·10⁻³`, `1e-3`, периодические дроби, `½`, невидимые символы внутри числа. [app/leak.py](../app/leak.py) (докстринг), [`_prep`](../app/leak.py), тесты `test_known_indirect_forms_detected`, `test_prep_number_forms`
9. **Приближения.** Десятичное приближение дроби (7/12 ≈ 0,583) и дробь, округлённая до нескольких знаков или до целого после слов «примерно», «получится». [`_close`](../app/leak.py), [`_extra_final_spans`](../app/leak.py), тест `test_final_context_indirect_forms`
10. **Интервалы.** `(−4; 28)`, `−4 < x < 28`, «от −4 до 28», голые концы «корни −4 и 28». [`_interval_re`](../app/leak.py), тесты `test_interval_with_hyphen_is_masked_not_dropped`, `test_interval_student_answer_formats`
11. **Числа словами на двух языках.** «семь двенадцатых», «две тысячи двадцать шесть», «он екіден жеті», kk-числительные с падежными окончаниями («тоқсанға») и собирательные («бесеу»). [`_word_spans`](../app/leak.py), тесты `test_number_words_anywhere`, `test_kk_number_words_with_endings_leak`
12. **Выражения, равные ответу.** «Получится 10·9» ловится, если выражение из цифр даёт верный ответ. [`_expr_spans`](../app/leak.py), тест `test_more_leak_forms`
13. **Числа из условия остаются.** Если ответ совпадает с числом из условия, утечкой считается только итоговое упоминание («ответ…», «= … .», «… шығады»), а данные задачи в шагах сохраняются. [app/leak.py](../app/leak.py), тесты `test_task_numbers_survive_on_all_check_rows`, `test_task_number_as_data_is_kept`
14. **Две ступени защиты.** Сначала маскировка («…»), затем поле, где ответ всё ещё находится, отбрасывается и заменяется запасным; проверочный вопрос проверяется строже. [`remove_leaks`](../app/tutor.py), тест `test_leaking_hints_dropped_and_replaced`
15. **Открытый журнал дыр в проверке утечек.** Какие формы закрыты, какие нет, и тесты на каждую. [tests/LEAK_FINDINGS.md](../tests/LEAK_FINDINGS.md)

16. **Самооценка по рубрике локальным оценщиком.** Оценка записи = 0,45·диагноз + 0,40·путь + 0,15·вопрос, нули за JSON, время, язык и утечку ставит скрипт; попарное сравнение версий вслепую с бутстрэп-интервалом. Оценщик вне образа, только для самопроверки. [bench/JUDGE.md](../bench/JUDGE.md), [bench/judge_local.py](../bench/judge_local.py), тест `test_hard_zero_reasons` в [tests/test_judge_local.py](../tests/test_judge_local.py)

## Казахский язык

17. **Окончания после чисел по сингармонизму.** `4-ге` → `4-ке`, `6-ге` → `6-ға`: окончание выбирается по чтению числа, меняется только уже стоящее окончание того же падежа. [`fix_number_suffixes`](../app/kk_fix.py), тесты `test_dative_table`, `test_other_cases`
18. **Русские кальки → казахские слова.** `например` → `мысалы` и др.; эталонные тексты при этом не меняются. [`fix_calques`](../app/kk_fix.py), тест `test_references_unchanged`
19. **Смешение алфавитов.** Латинские буквы-двойники внутри кириллических слов («Kатализатор») заменяются, иероглифы убираются, опустевшие поля заполняются. [`fix_scripts`](../app/kk_fix.py), тест `test_cjk_only_fields_are_replaced_not_left_empty`
20. **Язык проверяется по каждому полю.** Одна казахская буква на весь ответ не пропускает русский шаг; правки калек не маскируют русский ответ. [`language_ok`](../app/tutor.py), тесты `test_russian_answer_on_kk_row_not_passed_by_calque_fix`, `test_force_language_kk_catches_short_russian`
21. **Замена только чужих полей.** Если повтор не помог, на запасной текст меняются только поля не на том языке, остальное остаётся от модели. [`force_language`](../app/tutor.py), тест `test_force_language_replaces_only_bad_fields`
22. **Любое обозначение языка.** `KK`, `kz`, `қаз`, `Russian`, пустое поле — язык определяется и по буквам задачи. [`normalize_language`](../app/tutor.py), тесты `test_language_variants`, `test_language_missing_detected_from_task`
23. **Запасные тексты на обоих языках и без цифр.** Шаблон не может стать утечкой. [`FALLBACK`](../app/tutor.py), тест `test_fallback_texts_have_no_digits_and_right_language`
24. **Проверка казахских ответов носителем языка.** Таблица с вердиктами и скрипты, которые собирают её из отчёта бенча и считают итог. [docs/demo/KK_REVIEW.md](demo/KK_REVIEW.md), [docs/demo/kk_review/README.md](demo/kk_review/README.md)

25. **Проверка расчёта за целый класс.** `POST /class/check` принимает CSV, файл из формы или JSON-список, каждую запись пропускает через тот же `Tutor.answer`, что и `/tutor`; отчёт в CSV, битые строки пропускаются, есть лимиты строк и размера. [CLASS_MODE.md](CLASS_MODE.md), [app/server.py](../app/server.py), тесты `test_same_answer_as_tutor_endpoint`, `test_broken_rows_skipped_not_fatal`, `test_csv_report_no_formulas`, `test_tutor_contract_unchanged` в [tests/test_class_check.py](../tests/test_class_check.py)
26. **Русские основы для проверки языка kk-ответа.** Поле без казахских букв, но с русскими словами из списка основ, считается русским; список собран из эталонов. [app/ru_stems.txt](../app/ru_stems.txt), `looks_russian` в [app/tutor.py](../app/tutor.py), тест `test_kk_row_plain_russian_field` в [tests/traps/test_trap_language.py](../tests/traps/test_trap_language.py)
27. **Суррогаты Юникода.** Одиночные половинки эмодзи во входе и в ответе модели убираются, а не дают HTTP 500. [app/kk_fix.py](../app/kk_fix.py), [app/server.py](../app/server.py), тесты `test_lone_surrogate_in_model_output`, `test_lone_surrogate_in_request` в [tests/traps/](../tests/traps)

## Скорость

28. **Квантование с imatrix на текстах сервиса.** Калибровка — системный промпт, сообщение и эталонный JSON, ru и kk поровну; кванты Q4_0, IQ4_NL, Q4_K_M, Q8_0 одной командой `make gguf`. [scripts/build_gguf.py](../scripts/build_gguf.py), сравнение — [bench/QUANT.md](../bench/QUANT.md)
29. **Скорость меряется как в ТЗ.** Токены ответа токенизатором Qwen3.5, деление на время, медиана, отдельно по прошедшим проверки. [bench/speed.py](../bench/speed.py), `make speed`
30. **Замеры флагов llama-server и грамматики.** `-fa`, `-b/-ub`, JSON-схема включена и выключена. [bench/SPEED.md](../bench/SPEED.md)
31. **Потоки по ядрам контейнера.** 4, но не больше доступных: учитываются и `--cpuset-cpus`, и квота `--cpus` (cgroup `cpu.max`), без переподписки на слабой машине. [`llama_default_threads`](../scripts/llama_server_args.sh), тест `test_default_threads_not_oversubscribed`, таблица — [PLATFORMS.md](PLATFORMS.md)
32. **Скорость при нагрузке и с холодным кэшем.** `speed.py --parallel N` — несколько запросов одновременно, `--cold` — без прогрева; последовательный режим не менялся. [bench/speed.py](../bench/speed.py), [bench/SPEED.md](../bench/SPEED.md), тесты `test_parallel_faster_and_throughput`, `test_main_cold_and_parallel` в [tests/test_speed.py](../tests/test_speed.py)
33. **Короткий промпт в образе.** `FEWSHOT_K=0`: обученной модели примеры не нужны, и модель читает меньше токенов до ответа. [`FEWSHOT_K` в Dockerfile](../Dockerfile)

## Надёжность

34. **`POST /tutor` всегда 200 и корректный JSON.** Битое тело, числа вместо строк, `null`, списки, BOM, чужой `Content-Type`, пропущенные поля, исключение внутри. [`answer`](../app/server.py), тесты `test_odd_bodies_200`, `test_raw_bodies_200`, `test_raw_body_wrong_content_type`, `test_internal_error_gives_fallback_in_language`
35. **Достройка обрезанного JSON.** Если модель упёрлась в `max_tokens`, берётся самый длинный префикс с закрытыми значениями. [`repair_truncated`](../app/tutor.py), тесты `test_every_truncation_parses_or_none`, `test_truncated_keeps_closed_parts`
36. **Бюджет времени.** Повторы — только если укладываются в `TUTOR_TIME_BUDGET`, таймаут повтора равен остатку. [`_can_retry`](../app/tutor.py), тесты `test_slow_generation_skips_retry`, `test_fast_generation_retries_with_remaining_timeout`
37. **Обрезка огромного ввода.** Условие до 4000 символов, ответы до 200: длинный запрос не съедает время ответа. [`clip_row`](../app/tutor.py), тесты `test_normalize_row_clips_long_fields`, `test_huge_task_fast_on_rule_backend`
38. **Запасной ответ при сбое модели.** На языке записи; если ученик прав — без слов «ошибка». [`fallback_answer`](../app/tutor.py), тест `test_backend_dead_right_student_never_says_error`
39. **Параллельные запросы.** Одновременные запросы получают корректные ответы. Тест `test_parallel_requests_valid` в [tests/test_review_fixes.py](../tests/test_review_fixes.py)
40. **Понятный отказ контейнера.** Если llama-server упал или не поднялся за `LLAMA_WAIT`, — сообщение и код 1, а не сервис с одними шаблонами; без `models/model.gguf` запускается базовая модель с предупреждением. [функция `fail` в entrypoint.sh](../docker/entrypoint.sh), тест `test_entrypoint_checks_health_and_env`
41. **Доля запасных ответов в бенче.** Метрика `fallback` и предупреждение: зелёные JSON и утечки не могут держаться только на шаблоне. [`fallback_warning`](../bench/run_bench.py), тест `test_bench_fallback_metric_and_warning`

## Воспроизводимость

42. **Проверка образа как при оценке одной командой.** `make check-image`: сборка с нуля, размер, внутренняя сеть, официальные лимиты, время до `/health`, нет выхода в интернет, полный бенч, скорость, запись только в `/tmp`. [scripts/check_image.sh](../scripts/check_image.sh), [RELEASE.md](RELEASE.md)
43. **Единый источник чисел.** Все числа в README и docs подставляются из `numbers.json`, у каждого — файл-источник и его SHA-256; `make numbers` ловит расхождения. [scripts/project_numbers.py](../scripts/project_numbers.py), [numbers.json](numbers.json)
44. **Одни флаги llama-server везде.** Образ, Kaggle-ноутбук и запуск без Docker берут флаги из одного файла. [scripts/llama_server_args.sh](../scripts/llama_server_args.sh), тест `test_native_scripts_reuse_shared_args`
45. **Ноутбук на конкретном коммите.** `COMMIT` в первой ячейке, в конце — коммит, SHA-256 и размер `model.gguf` для сверки с релизом. [kaggle/train.ipynb](../kaggle/train.ipynb)
46. **Отложенные темы.** Темы убираются из обучения целиком в обеих языковых версиях, модель проверяется на том, чего не видела. [train/split_topics.py](../train/split_topics.py), [data/synth/holdout_topics.csv](../data/synth/holdout_topics.csv)
47. **Близость к эталонным разборам.** chrF по полям ответа, с разбивкой по языку, предмету и верности ответа ученика. [bench/score_ref.py](../bench/score_ref.py)
48. **Разбор результатов.** По предмету, языку и верности ответа ученика, с худшими записями. [bench/analyze.py](../bench/analyze.py)
49. **Конвейер синтетических данных с фильтрами.** Задачи новых тем строит код (ответ считает программа), разборы проходят фильтры формата, длины, утечки, языка и стиля; сквозная проверка на заглушке учителя. [data/synth/README.md](../data/synth/README.md), [data/synth/check_pipeline.py](../data/synth/check_pipeline.py)
50. **<!--n:tests_total-->2280<!--/n--> тестов без модели** (`python -m pytest --collect-only -q`): формат, язык, утечки, казахские правки, тела запросов, бюджет времени, entrypoint, флаги Makefile, потоки, режим класса, ловушки, свойства. [tests/](../tests)
51. **`make verify`.** Тесты, числа, ссылки в docs, бенч rule-бэкенда, секреты, запреты ТЗ, служебные слова — без модели и Docker. [scripts/verify.sh](../scripts/verify.sh)
52. **Ловушки для `POST /tutor`: <!--n:traps_total-->683<!--/n--> случая.** Заведомо плохой ответ модели или плохой запрос (утечка в цифрах с шумом, словами, дробях; чужой язык по полям; битый JSON, 0/1/7 шагов, иероглифы; тело в 1,2 млн символов, cp1251, UTF-16) — сервис всё равно отдаёт 200 и ответ по ТЗ. Число — из `pytest tests/traps --collect-only -q`. [tests/traps/README.md](../tests/traps/README.md), `tests/traps/test_trap_leaks.py`, `test_trap_language.py`, `test_trap_format.py`, `test_trap_input.py`
53. **Свойства на случайных входах.** Случайные записи и случайные плохие ответы модели, seed фиксирован, номер случая воспроизводит его; для каждого — 200, схема, 2–4 шага, вопрос с «?», язык, ответ не раскрыт. [tests/test_properties.py](../tests/test_properties.py), тест `test_generator_is_deterministic`
54. **Тесты в GitHub Actions.** Те же тесты на rule-бэкенде при пуше в `main` и вручную, без модели и Docker. [.github/workflows/tests.yml](../.github/workflows/tests.yml)
55. **`make preflight` перед показом.** `/health`, `/tutor` на ru и kk, `/class/check`, страница без внешних ссылок, цифры в документах; итог «PREFLIGHT PASS N/N». [scripts/preflight.py](../scripts/preflight.py)
56. **Протокол проверок.** Кто проверял, что нашёл и чем закреплено. [CHECKS.md](CHECKS.md)
57. **Разбор неполадок запуска.** Симптом, причина, команда. [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
58. **История версий модели «было → стало».** Версии, кванты, вывод. [MODEL_HISTORY.md](MODEL_HISTORY.md)
59. **Лицензия MIT** в корне репозитория; проверка: `head -1 LICENSE` (`MIT License`). [LICENSE](../LICENSE)

## Удобство запуска

60. **Без модели за минуту.** Бэкенд `rule` отдаёт шаблонный ответ: сервис, страница и бенч работают на одном Python. [`RuleBackend`](../app/tutor.py), [README](../README.md#без-модели-проверить-сервис-за-минуту)
61. **Без Docker на трёх системах.** `make run-native` (macOS, Linux, Git Bash) и PowerShell-скрипт для Windows; Ctrl+C гасит оба процесса. [scripts/run_native.sh](../scripts/run_native.sh), [scripts/run_native.ps1](../scripts/run_native.ps1), тест `test_run_native_sh_fails_clearly_without_llama_server`
62. **Mac и ARM без ручных флагов.** Платформа базового образа задана явно, сборка идёт через эмуляцию amd64. [Dockerfile](../Dockerfile), тест `test_base_image_platform_pinned_to_amd64`, [PLATFORMS.md](PLATFORMS.md)
63. **Все настройки — переменными окружения** с таблицей значений по умолчанию. [README](../README.md#переменные-окружения)

## Для учителя и ученика

64. **Страница репетитора в том же образе** на порту 8000, без сборки и внешних библиотек, работает без сети. [web/index.html](../web/index.html), [web/app.js](../web/app.js)
65. **Знакомство.** Имя, класс, цель и тон обращения («Дос», «Ұстаз», коротко); профиль хранится только в браузере и на сервер не отправляется. [web/app.js](../web/app.js)
66. **Два режима.** «Объяснить» — весь разбор сразу; «Сократ» — подсказки по одной, ученик думает между ними. [web/app.js](../web/app.js)
67. **Повторная попытка.** Новый ответ проверяется на сервере, верный ответ задачи из списка в браузер не уходит. [`check`](../app/demo.py), тест `test_demo_samples_hide_correct_answer`
68. **Итог занятия для учителя.** Что решено, сколько подсказок открыто, цель ученика; кнопки «скопировать» и «печать». [web/app.js](../web/app.js)
69. **Интерфейс на казахском и русском.** [web/phrases.js](../web/phrases.js)
70. **Разбор не теряется при перезагрузке** страницы: занятие восстанавливается на том же месте. [web/app.js](../web/app.js)
71. **Режим показа на весь экран.** `/?tour=1&n=2` — живые задачи с листанием пробелом. [web/tour.js](../web/tour.js)
72. **Телефон.** Вёрстка под узкий экран. [docs/img/site-mobile-kk.png](img/site-mobile-kk.png)
73. **Кабинет учителя.** Страница строит отчёт по классу из ответа `POST /class/check`, работает офлайн (системные шрифты, без внешних скриптов), на ru и kk. [web/teacher.html](../web/teacher.html), [TEACHER.md](TEACHER.md), тест `tests/test_teacher_page.py`
74. **Учебные пакеты.** Папка `courses/<имя>/` (`course.json` + `tasks.csv`) превращается в обновлённого репетитора одной командой `make course`; без модели и GPU — `make course-check`. [scripts/course.py](../scripts/course.py), [COURSES.md](COURSES.md), тест `tests/test_course.py`
75. **Пакет «Электричество».** <!--n:course_tasks_electricity-->168<!--/n--> задач в `courses/electricity/tasks.csv` на русском и казахском, предмет physics. [courses/electricity/](../courses/electricity)
76. **Тренажёр ученика.** Верный ответ не уходит в браузер ни в задачах (только `id`, предмет, уровень, тема, язык, условие), ни в разборе, ни в CSV-отчёте для учителя: в отчёте вместо него `course` и `id`, а `/class/check` берёт верный ответ на сервере. [web/practice.html](../web/practice.html), [`public_task`](../app/courses_api.py), [`course_answer`](../app/classroom.py), [PRACTICE.md](PRACTICE.md), тесты `test_tasks_without_answer` и `test_report_has_no_correct_answer` в [tests/test_courses_api.py](../tests/test_courses_api.py)
77. **Запасной ответ по предмету.** При сбое модели второй шаг и проверочный вопрос называют, что проверить именно в математике, физике, химии или информатике, без цифр, на ru и kk. [`SUBJECT_HINTS`](../app/tutor.py), [`fallback_texts`](../app/tutor.py)

## Документация

78. **Устройство по шагам** с диаграммой и именами функций. [ARCHITECTURE.md](ARCHITECTURE.md)
79. **Что проверено на каких платформах** и что нет. [PLATFORMS.md](PLATFORMS.md)
80. **Чек-лист сдачи.** [RELEASE.md](RELEASE.md)
81. **Питч.** Слайды без сети, сценарий по секундам, ответы на вопросы, сравнение с аналогами. [docs/pitch/README.md](pitch/README.md), [docs/pitch/SCRIPT.md](pitch/SCRIPT.md), [docs/pitch/QA.md](pitch/QA.md), [docs/pitch/COMPETITORS.md](pitch/COMPETITORS.md)
82. **Проверка «глазами новичка»** — человек без контекста команды открыл репозиторий и страницу. [docs/demo/REVIEW.md](demo/REVIEW.md)
83. **Запись демо только живыми ответами** модели, без подставных текстов. [docs/demo/record/README.md](demo/record/README.md)
84. **Карта соответствия ТЗ** с командами проверки. [EVALUATION.md](EVALUATION.md)
85. **Отчёт об ИИ-инструментах.** [AI_TOOLS.md](AI_TOOLS.md)
86. **Терминал для записи видео.** Скрипт по шагам печатает настоящие команды и их настоящий вывод (`make verify`, бенч, запросы `/tutor`, `/class/check`, ловушки, preflight); сервис поднимает сам на rule-бэкенде. [scripts/video_terminal.sh](../scripts/video_terminal.sh), [VIDEO_TECH.md](VIDEO_TECH.md)
