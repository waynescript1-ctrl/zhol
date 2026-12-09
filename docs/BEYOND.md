# Сверх требований

Что есть в проекте сверх [ТЗ](TZ.md) и репозитория-шаблона. В каждом пункте — что это даёт ученику, учителю или тому, кто запускает, и где это лежит в коде или тестах. Соответствие самим требованиям ТЗ — [EVALUATION.md](EVALUATION.md). Всё, что помечено тестом, проверяет `make verify`.

## Качество ответов

1. **Модель обучена в формате сервиса.** Пример для LoRA собирается теми же функциями, что запрос в сервисе (системный промпт, сообщение, эталонный JSON), лосс только по ответу, поэтому в образе модель отвечает без примеров в промпте и промпт короче. [train/train_lora.py](../train/train_lora.py), [app/tutor.py:133](../app/tutor.py#L133)
2. **Ответ по JSON-схеме прямо в llama-server.** Грамматика не даёт модели выйти из формата `{diagnosis, hint_steps[2–4], check_question}`. [app/tutor.py:45](../app/tutor.py#L45), [app/tutor.py:603](../app/tutor.py#L603), тест `test_answer_schema_shape`
3. **Рассуждения модели выключены.** Ответ сразу в JSON, без скрытого «думания», которое съедает время и токены. [app/tutor.py:607](../app/tutor.py#L607)
4. **Повтор слабого ответа.** Если диагноз пуст или из шаблона, а своих шагов меньше двух, — один повтор с чуть большей температурой; берётся лучший из двух. [app/tutor.py:672](../app/tutor.py#L672), [app/tutor.py:482](../app/tutor.py#L482), тесты `test_weak_answer_retried_with_higher_temperature`, `test_weak_retry_not_better_keeps_first`
5. **Чистка полей.** Шаги без дублей и без копии диагноза; проверочный вопрос действительно вопрос (по вопросительным словам ru и частицам kk) и не повторяет шаг. [app/tutor.py:439](../app/tutor.py#L439), [app/tutor.py:455](../app/tutor.py#L455), тесты `test_fix_question`, `test_clean_answer_dedupes_steps_and_diagnosis_copy`
6. **Верный ответ ученика.** Распознаётся в другой записи (`0,5` и `1/2`, с единицами), подтверждается без слов об ошибке и без повторения самого числа. [app/tutor.py:390](../app/tutor.py#L390), [app/tutor.py:373](../app/tutor.py#L373), тесты `test_is_same_answer_matches_is_correct_column`, `test_correct_student_answer_not_repeated`
7. **Подбор похожих задач (RAG).** По желанию (`FEWSHOT_MODE=retrieve`) в промпт идут ближайшие задачи того же языка и предмета по символьным 3-граммам. [app/tutor.py:78](../app/tutor.py#L78), тест `test_retriever_same_language_subject_and_correctness`

## Безопасность ответа

8. **Ответ ловится в любой записи числа.** `0,61` и `0.610`, `−512` / `минус 512`, `65 499`, смешанные и простые дроби, `\frac`, степени, `1·10⁻³`, `1e-3`, периодические дроби, `½`, невидимые символы внутри числа. [app/leak.py](../app/leak.py) (докстринг), [app/leak.py:239](../app/leak.py#L239), тесты `test_known_indirect_forms_detected`, `test_prep_number_forms`
9. **Приближения.** Десятичное приближение дроби (7/12 ≈ 0,583) и дробь, округлённая до нескольких знаков или до целого после слов «примерно», «получится». [app/leak.py:342](../app/leak.py#L342), [app/leak.py:407](../app/leak.py#L407), тест `test_final_context_indirect_forms`
10. **Интервалы.** `(−4; 28)`, `−4 < x < 28`, «от −4 до 28», голые концы «корни −4 и 28». [app/leak.py:362](../app/leak.py#L362), тесты `test_interval_with_hyphen_is_masked_not_dropped`, `test_interval_student_answer_formats`
11. **Числа словами на двух языках.** «семь двенадцатых», «две тысячи двадцать шесть», «он екіден жеті», kk-числительные с падежными окончаниями («тоқсанға») и собирательные («бесеу»). [app/leak.py:173](../app/leak.py#L173), тесты `test_number_words_anywhere`, `test_kk_number_words_with_endings_leak`
12. **Выражения, равные ответу.** «Получится 10·9» ловится, если выражение из цифр даёт верный ответ. [app/leak.py:545](../app/leak.py#L545), тест `test_more_leak_forms`
13. **Числа из условия остаются.** Если ответ совпадает с числом из условия, утечкой считается только итоговое упоминание («ответ…», «= … .», «… шығады»), а данные задачи в шагах сохраняются. [app/leak.py](../app/leak.py), тесты `test_task_numbers_survive_on_all_check_rows`, `test_task_number_as_data_is_kept`
14. **Две ступени защиты.** Сначала маскировка («…»), затем поле, где ответ всё ещё находится, отбрасывается и заменяется запасным; проверочный вопрос проверяется строже. [app/tutor.py:489](../app/tutor.py#L489), тест `test_leaking_hints_dropped_and_replaced`
15. **Открытый журнал дыр в проверке утечек.** Какие формы закрыты, какие нет, и тесты на каждую. [tests/LEAK_FINDINGS.md](../tests/LEAK_FINDINGS.md)

## Казахский язык

16. **Окончания после чисел по сингармонизму.** `4-ге` → `4-ке`, `6-ге` → `6-ға`: окончание выбирается по чтению числа, меняется только уже стоящее окончание того же падежа. [app/kk_fix.py:133](../app/kk_fix.py#L133), тесты `test_dative_table`, `test_other_cases`
17. **Русские кальки → казахские слова.** `например` → `мысалы` и др.; эталонные тексты при этом не меняются. [app/kk_fix.py:148](../app/kk_fix.py#L148), тест `test_references_unchanged`
18. **Смешение алфавитов.** Латинские буквы-двойники внутри кириллических слов («Kатализатор») заменяются, иероглифы убираются, опустевшие поля заполняются. [app/kk_fix.py:189](../app/kk_fix.py#L189), тест `test_cjk_only_fields_are_replaced_not_left_empty`
19. **Язык проверяется по каждому полю.** Одна казахская буква на весь ответ не пропускает русский шаг; правки калек не маскируют русский ответ. [app/tutor.py:315](../app/tutor.py#L315), тесты `test_russian_answer_on_kk_row_not_passed_by_calque_fix`, `test_force_language_kk_catches_short_russian`
20. **Замена только чужих полей.** Если повтор не помог, на запасной текст меняются только поля не на том языке, остальное остаётся от модели. [app/tutor.py:334](../app/tutor.py#L334), тест `test_force_language_replaces_only_bad_fields`
21. **Любое обозначение языка.** `KK`, `kz`, `қаз`, `Russian`, пустое поле — язык определяется и по буквам задачи. [app/tutor.py:292](../app/tutor.py#L292), тесты `test_language_variants`, `test_language_missing_detected_from_task`
22. **Запасные тексты на обоих языках и без цифр.** Шаблон не может стать утечкой. [app/tutor.py:358](../app/tutor.py#L358), тест `test_fallback_texts_have_no_digits_and_right_language`
23. **Проверка казахских ответов носителем языка.** Таблица с вердиктами и скрипты, которые собирают её из отчёта бенча и считают итог. [docs/demo/KK_REVIEW.md](demo/KK_REVIEW.md), [docs/demo/kk_review/README.md](demo/kk_review/README.md)

## Скорость

24. **Квантование с imatrix на текстах сервиса.** Калибровка — системный промпт, сообщение и эталонный JSON, ru и kk поровну; кванты Q4_0, IQ4_NL, Q4_K_M, Q8_0 одной командой `make gguf`. [scripts/build_gguf.py](../scripts/build_gguf.py), сравнение — [bench/QUANT.md](../bench/QUANT.md)
25. **Скорость меряется как в ТЗ.** Токены ответа токенизатором Qwen3.5, деление на время, медиана, отдельно по прошедшим проверки. [bench/speed.py](../bench/speed.py), `make speed`
26. **Замеры флагов llama-server и грамматики.** `-fa`, `-b/-ub`, JSON-схема включена и выключена. [bench/SPEED.md](../bench/SPEED.md)
27. **Потоки по ядрам контейнера.** 4, но не больше доступных: учитываются и `--cpuset-cpus`, и квота `--cpus` (cgroup `cpu.max`), без переподписки на слабой машине. [scripts/llama_server_args.sh:18](../scripts/llama_server_args.sh#L18), тест `test_default_threads_not_oversubscribed`, таблица — [PLATFORMS.md](PLATFORMS.md)
28. **Короткий промпт в образе.** `FEWSHOT_K=0`: обученной модели примеры не нужны, и модель читает меньше токенов до ответа. [Dockerfile:26](../Dockerfile#L26)

## Надёжность

29. **`POST /tutor` всегда 200 и корректный JSON.** Битое тело, числа вместо строк, `null`, списки, BOM, чужой `Content-Type`, пропущенные поля, исключение внутри. [app/server.py:56](../app/server.py#L56), тесты `test_odd_bodies_200`, `test_raw_bodies_200`, `test_raw_body_wrong_content_type`, `test_internal_error_gives_fallback_in_language`
30. **Достройка обрезанного JSON.** Если модель упёрлась в `max_tokens`, берётся самый длинный префикс с закрытыми значениями. [app/tutor.py:254](../app/tutor.py#L254), тесты `test_every_truncation_parses_or_none`, `test_truncated_keeps_closed_parts`
31. **Бюджет времени.** Повторы — только если укладываются в `TUTOR_TIME_BUDGET`, таймаут повтора равен остатку. [app/tutor.py:658](../app/tutor.py#L658), тесты `test_slow_generation_skips_retry`, `test_fast_generation_retries_with_remaining_timeout`
32. **Обрезка огромного ввода.** Условие до 4000 символов, ответы до 200: длинный запрос не съедает время ответа. [app/tutor.py:400](../app/tutor.py#L400), тесты `test_normalize_row_clips_long_fields`, `test_huge_task_fast_on_rule_backend`
33. **Запасной ответ при сбое модели.** На языке записи; если ученик прав — без слов «ошибка». [app/tutor.py:328](../app/tutor.py#L328), тест `test_backend_dead_right_student_never_says_error`
34. **Параллельные запросы.** Одновременные запросы получают корректные ответы. Тест `test_parallel_requests_valid` в [tests/test_review_fixes.py](../tests/test_review_fixes.py)
35. **Понятный отказ контейнера.** Если llama-server упал или не поднялся за `LLAMA_WAIT`, — сообщение и код 1, а не сервис с одними шаблонами; без `models/model.gguf` запускается базовая модель с предупреждением. [docker/entrypoint.sh:21](../docker/entrypoint.sh#L21), тест `test_entrypoint_checks_health_and_env`
36. **Доля запасных ответов в бенче.** Метрика `fallback` и предупреждение: зелёные JSON и утечки не могут держаться только на шаблоне. [bench/run_bench.py:98](../bench/run_bench.py#L98), тест `test_bench_fallback_metric_and_warning`

## Воспроизводимость

37. **Проверка образа как при оценке одной командой.** `make check-image`: сборка с нуля, размер, внутренняя сеть, официальные лимиты, время до `/health`, нет выхода в интернет, полный бенч, скорость, запись только в `/tmp`. [scripts/check_image.sh](../scripts/check_image.sh), [RELEASE.md](RELEASE.md)
38. **Единый источник чисел.** Все числа в README и docs подставляются из `numbers.json`, у каждого — файл-источник и его SHA-256; `make numbers` ловит расхождения. [scripts/project_numbers.py](../scripts/project_numbers.py), [numbers.json](numbers.json)
39. **Одни флаги llama-server везде.** Образ, Kaggle-ноутбук и запуск без Docker берут флаги из одного файла. [scripts/llama_server_args.sh](../scripts/llama_server_args.sh), тест `test_native_scripts_reuse_shared_args`
40. **Ноутбук на конкретном коммите.** `COMMIT` в первой ячейке, в конце — коммит, SHA-256 и размер `model.gguf` для сверки с релизом. [kaggle/train.ipynb](../kaggle/train.ipynb)
41. **Отложенные темы.** Темы убираются из обучения целиком в обеих языковых версиях, модель проверяется на том, чего не видела. [train/split_topics.py](../train/split_topics.py), [data/synth/holdout_topics.csv](../data/synth/holdout_topics.csv)
42. **Близость к эталонным разборам.** chrF по полям ответа, с разбивкой по языку, предмету и верности ответа ученика. [bench/score_ref.py](../bench/score_ref.py)
43. **Разбор результатов.** По предмету, языку и верности ответа ученика, с худшими записями. [bench/analyze.py](../bench/analyze.py)
44. **Конвейер синтетических данных с фильтрами.** Задачи новых тем строит код (ответ считает программа), разборы проходят фильтры формата, длины, утечки, языка и стиля; сквозная проверка на заглушке учителя. [data/synth/README.md](../data/synth/README.md), [data/synth/check_pipeline.py](../data/synth/check_pipeline.py)
45. **567 тестов без модели за ~10 секунд** (`python -m pytest --collect-only -q`): формат, язык, утечки, казахские правки, тела запросов, бюджет времени, entrypoint, флаги Makefile, потоки. [tests/](../tests)
46. **`make verify`.** Тесты, числа, ссылки в docs, бенч rule-бэкенда, секреты, запреты ТЗ, служебные слова — за секунды, без модели и Docker. [scripts/verify.sh](../scripts/verify.sh)

## Удобство запуска

47. **Без модели за минуту.** Бэкенд `rule` отдаёт шаблонный ответ: сервис, страница и бенч работают на одном Python. [app/tutor.py:526](../app/tutor.py#L526), [README](../README.md#без-модели-проверить-сервис-за-минуту)
48. **Без Docker на трёх системах.** `make run-native` (macOS, Linux, Git Bash) и PowerShell-скрипт для Windows; Ctrl+C гасит оба процесса. [scripts/run_native.sh](../scripts/run_native.sh), [scripts/run_native.ps1](../scripts/run_native.ps1), тест `test_run_native_sh_fails_clearly_without_llama_server`
49. **Mac и ARM без ручных флагов.** Платформа базового образа задана явно, сборка идёт через эмуляцию amd64. [Dockerfile:9](../Dockerfile#L9), тест `test_base_image_platform_pinned_to_amd64`, [PLATFORMS.md](PLATFORMS.md)
50. **Все настройки — переменными окружения** с таблицей значений по умолчанию. [README](../README.md#переменные-окружения)

## Для учителя и ученика

51. **Страница репетитора в том же образе** на порту 8000, без сборки и внешних библиотек, работает без сети. [web/index.html](../web/index.html), [web/app.js](../web/app.js)
52. **Знакомство.** Имя, класс, цель и тон обращения («Дос», «Ұстаз», коротко); профиль хранится только в браузере и на сервер не отправляется. [web/app.js](../web/app.js)
53. **Два режима.** «Объяснить» — весь разбор сразу; «Сократ» — подсказки по одной, ученик думает между ними. [web/app.js](../web/app.js)
54. **Повторная попытка.** Новый ответ проверяется на сервере, верный ответ задачи из списка в браузер не уходит. [app/demo.py:121](../app/demo.py#L121), тест `test_demo_samples_hide_correct_answer`
55. **Итог занятия для учителя.** Что решено, сколько подсказок открыто, цель ученика; кнопки «скопировать» и «печать». [web/app.js](../web/app.js)
56. **Интерфейс на казахском и русском.** [web/phrases.js](../web/phrases.js)
57. **Разбор не теряется при перезагрузке** страницы: занятие восстанавливается на том же месте. [web/app.js](../web/app.js)
58. **Режим показа на весь экран.** `/?tour=1&n=2` — живые задачи с листанием пробелом. [web/tour.js](../web/tour.js)
59. **Телефон.** Вёрстка под узкий экран. [docs/img/site-mobile-kk.png](img/site-mobile-kk.png)

## Документация

60. **Устройство по шагам** с диаграммой и именами функций. [ARCHITECTURE.md](ARCHITECTURE.md)
61. **Что проверено на каких платформах** и что нет. [PLATFORMS.md](PLATFORMS.md)
62. **Чек-лист сдачи.** [RELEASE.md](RELEASE.md)
63. **Питч.** Слайды без сети, сценарий по секундам, ответы на вопросы, сравнение с аналогами. [docs/pitch/README.md](pitch/README.md), [docs/pitch/SCRIPT.md](pitch/SCRIPT.md), [docs/pitch/QA.md](pitch/QA.md), [docs/pitch/COMPETITORS.md](pitch/COMPETITORS.md)
64. **Проверка «глазами новичка»** — человек без контекста команды открыл репозиторий и страницу. [docs/demo/REVIEW.md](demo/REVIEW.md)
65. **Запись демо только живыми ответами** модели, без подставных текстов. [docs/demo/record/README.md](demo/record/README.md)
66. **Карта соответствия ТЗ** с командами проверки. [EVALUATION.md](EVALUATION.md)
67. **Отчёт об ИИ-инструментах.** [AI_TOOLS.md](AI_TOOLS.md)
