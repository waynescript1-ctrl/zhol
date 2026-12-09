# Сверх требований

Что есть в проекте сверх [ТЗ](TZ.md) и репозитория-шаблона. Сначала пять главных отличий, у каждого — где это проверить. Дальше — сильные пункты по группам, в конце свёрнутые мелочи. Соответствие самим требованиям ТЗ — [EVALUATION.md](EVALUATION.md). Всё, что помечено тестом, проверяет `make verify`.

## Пять главных отличий

1. **Модель обучена в формате сервиса.** Пример для LoRA собирается теми же функциями, что запрос в сервисе (системный промпт, сообщение, эталонный JSON), лосс только по ответу (`labels = -100` для промпта), поэтому в образе модель отвечает без примеров в промпте (`FEWSHOT_K=0`) и промпт короче.
   Доказательство: [train/train_lora.py](../train/train_lora.py), [`build_messages`](../app/tutor.py), [`FEWSHOT_K` в Dockerfile](../Dockerfile).
2. **Проверка на темах, которых модель не видела.** Темы убираются из обучения целиком, в обеих языковых версиях; на <!--n:holdout_rows-->354<!--/n--> записях отложенных тем chrF к эталонам вырос с 26.6 у базовой модели до 30.4, прирост на kk больше, чем на ru (+5,5 против +2,1). Это близость к эталонам, которые написала модель-учитель, а не оценка людьми.
   Доказательство: [train/split_topics.py](../train/split_topics.py), [data/synth/holdout_topics.csv](../data/synth/holdout_topics.csv), [reports/model_history/](../reports/model_history/README.md), [MODEL_HISTORY.md](MODEL_HISTORY.md).
3. **Утечка ответа ловится в любой записи, а не только как то же число.** `0,61` и `0.610`, дроби и их приближения, интервалы, степени, `1e-3`, другие единицы той же величины, числа словами на ru и kk с падежными окончаниями («тоқсанға»), выражения, равные ответу. Числа из условия при этом остаются в шагах. Что ещё не закрыто — записано открыто.
   Доказательство: [app/leak.py](../app/leak.py), [tests/LEAK_FINDINGS.md](../tests/LEAK_FINDINGS.md), <!--n:traps_total-->683<!--/n--> ловушек в [tests/traps/](../tests/traps/README.md).
4. **Казахский как отдельная работа, а не перевод.** Окончания после чисел по сингармонизму (`4-ге` → `4-ке`, `6-ге` → `6-ға`), русские кальки → казахские слова, латинские буквы-двойники внутри кириллицы, язык проверяется по каждому полю ответа, а не по одной букве.
   Доказательство: [`fix_number_suffixes`](../app/kk_fix.py), [`language_ok`](../app/tutor.py), тесты `test_dative_table`, `test_russian_answer_on_kk_row_not_passed_by_calque_fix`, [KK_PARITY.md](KK_PARITY.md).
5. **Цикл для школы: пакет задач → тренажёр → кабинет учителя.** Учитель кладёт `courses/<имя>/` (`course.json` + `tasks.csv`), `make course` собирает эталоны и дообучает модель (обучение — на GPU; без GPU `make course-check` проверяет пакет и цепочку до обучения на заглушке). Ученик решает в тренажёре, где верный ответ не уходит в браузер; учитель видит отчёт по классу из `POST /class/check`.
   Доказательство: [COURSES.md](COURSES.md), [PRACTICE.md](PRACTICE.md), [TEACHER.md](TEACHER.md), [`public_task`](../app/courses_api.py), тесты `test_tasks_without_answer`, `test_report_has_no_correct_answer` в [tests/test_courses_api.py](../tests/test_courses_api.py).

## Качество ответов

6. **Ответ по JSON-схеме прямо в llama-server.** Грамматика не даёт модели выйти из формата `{diagnosis, hint_steps[2–4], check_question}`. [`ANSWER_SCHEMA`](../app/tutor.py), [`LlamaCppBackend`](../app/tutor.py), тест `test_answer_schema_shape`
7. **Повтор слабого ответа.** Если диагноз пуст или из шаблона, а своих шагов меньше двух, — один повтор с чуть большей температурой; берётся лучший из двух, и только если укладывается в `TUTOR_TIME_BUDGET`. [`_answer`](../app/tutor.py), [`is_weak`](../app/tutor.py), [`_can_retry`](../app/tutor.py), тесты `test_weak_answer_retried_with_higher_temperature`, `test_slow_generation_skips_retry`
8. **Верный ответ ученика.** Распознаётся в другой записи (`0,5` и `1/2`, с единицами), подтверждается без слов об ошибке и без повторения самого числа. [`student_is_right`](../app/tutor.py), тесты `test_is_same_answer_matches_is_correct_column`, `test_correct_student_answer_not_repeated`
9. **Две ступени защиты от утечки.** Сначала маскировка («…»), затем поле, где ответ всё ещё находится, заменяется запасным; доля таких замен видна в бенче (метрика `fallback` с предупреждением), так что зелёные утечки не могут держаться на одних шаблонах незаметно. [`remove_leaks`](../app/tutor.py), [`fallback_warning`](../bench/run_bench.py), тесты `test_leaking_hints_dropped_and_replaced`, `test_bench_fallback_metric_and_warning`
10. **Самооценка по рубрике локальным оценщиком.** Оценка записи = 0,45·диагноз + 0,40·путь + 0,15·вопрос, нули за JSON, время, язык и утечку ставит скрипт; попарное сравнение версий вслепую с бутстрэп-интервалом. Оценщик вне образа. [bench/JUDGE.md](../bench/JUDGE.md), [bench/judge_local.py](../bench/judge_local.py), тест `test_hard_zero_reasons`

## Надёжность

11. **`POST /tutor` всегда 200 и корректный JSON.** Битое тело, числа вместо строк, `null`, BOM, чужой `Content-Type`, пропущенные поля, исключение внутри, суррогаты Юникода. [`answer`](../app/server.py), тесты `test_odd_bodies_200`, `test_raw_bodies_200`, `test_internal_error_gives_fallback_in_language`
12. **Достройка обрезанного JSON.** Если модель упёрлась в `max_tokens`, берётся самый длинный префикс с закрытыми значениями. [`repair_truncated`](../app/tutor.py), тесты `test_every_truncation_parses_or_none`, `test_truncated_keeps_closed_parts`
13. **Запасной ответ при сбое модели — по предмету и на языке записи.** Без цифр (не может стать утечкой); если ученик прав — без слов «ошибка». [`fallback_texts`](../app/tutor.py), [`SUBJECT_HINTS`](../app/tutor.py), тесты `test_fallback_texts_have_no_digits_and_right_language`, `test_backend_dead_right_student_never_says_error`
14. **Понятный отказ контейнера.** Если llama-server упал или не поднялся за `LLAMA_WAIT`, — сообщение и код 1, а не сервис с одними шаблонами. [функция `fail` в entrypoint.sh](../docker/entrypoint.sh), тест `test_entrypoint_checks_health_and_env`
15. **Свойства на случайных входах.** Случайные записи и случайные плохие ответы модели, seed фиксирован; для каждого — 200, схема, 2–4 шага, вопрос с «?», язык, ответ не раскрыт. [tests/test_properties.py](../tests/test_properties.py)

## Скорость и воспроизводимость

16. **Квантование с imatrix на текстах сервиса.** Калибровка — системный промпт, сообщение и эталонный JSON, ru и kk поровну; кванты Q4_0, IQ4_NL, Q4_K_M, Q8_0 одной командой `make gguf`. [scripts/build_gguf.py](../scripts/build_gguf.py), [bench/QUANT.md](../bench/QUANT.md)
17. **Потоки по ядрам контейнера.** Учитываются и `--cpuset-cpus`, и квота `--cpus` (cgroup `cpu.max`), без переподписки на слабой машине. [`llama_default_threads`](../scripts/llama_server_args.sh), тест `test_default_threads_not_oversubscribed`
18. **Проверка образа как при оценке одной командой.** `make check-image`: сборка с нуля, размер, официальные лимиты, нет выхода в интернет, время до `/health`, бенч, скорость, запись только в `/tmp`. [scripts/check_image.sh](../scripts/check_image.sh)
19. **Единый источник чисел.** Числа в README и docs подставляются из `numbers.json`, у каждого — файл-источник и его SHA-256; `make numbers` ловит расхождения. [scripts/project_numbers.py](../scripts/project_numbers.py), [numbers.json](numbers.json)
20. **Конвейер синтетических данных с фильтрами.** Задачи новых тем строит код (ответ считает программа), разборы проходят фильтры формата, длины, утечки, языка и стиля. [data/synth/README.md](../data/synth/README.md), [data/synth/check_pipeline.py](../data/synth/check_pipeline.py)

## Для ученика и учителя

21. **Два режима разбора.** «Объяснить» — весь разбор сразу; «Сократ» — подсказки по одной, ученик думает между ними: следующая открывается после паузы «Подумай» (8 с, на проекторе 3 с, выключается в профиле); повторная попытка проверяется на сервере, верный ответ задачи из списка в браузер не уходит; после верного ответа — «Закрепить: похожая задача» той же темы, ещё не решённая в занятии. [web/app.js](../web/app.js), [web/think.js](../web/think.js), [web/similar.js](../web/similar.js), [`check`](../app/demo.py), тест `test_demo_samples_hide_correct_answer`
22. **Интерфейс переключается ҚАЗ / РУС.** Главная, тренажёр, кабинет учителя и живой разбор ([web/live.html](../web/live.html)). Что ещё не сделано: часть казахских формулировок интерфейса ещё ждёт сверки носителем (такие строки помечены в коде «kk: проверить носителем»). Темы в кабинете и в отчёте CSV на казахском идут по-казахски (`synyp-qorytyndysy.csv`, по-русски — `otchet-klassa.csv`); пример класса [web/teacher.demo.csv](../web/teacher.demo.csv) приходит без верных ответов — их подставляет сервер. [web/phrases.js](../web/phrases.js), [app/classroom.py](../app/classroom.py)
23. **Проверка класса за один запрос.** `POST /class/check` принимает CSV или JSON-список, каждую запись пропускает через тот же `Tutor.answer`, что и `/tutor`; битые строки пропускаются, есть лимиты. [CLASS_MODE.md](CLASS_MODE.md), тесты `test_same_answer_as_tutor_endpoint`, `test_broken_rows_skipped_not_fatal`
24. **Таблица для проверки kk-ответов носителем подготовлена, проверка ещё не сделана.** Скрипты собирают таблицу из отчёта бенча и считают итог по вердиктам; сама таблица заполнится после отчёта финальной модели. [docs/demo/KK_REVIEW.md](demo/KK_REVIEW.md), [docs/demo/kk_review/README.md](demo/kk_review/README.md)

<details>
<summary>Мелочи: инженерная гигиена и удобство запуска</summary>

25. **Рассуждения модели выключены** — ответ сразу в JSON. [`LlamaCppBackend`](../app/tutor.py)
26. **Чистка полей.** Шаги без дублей и без копии диагноза; проверочный вопрос действительно вопрос. [`clean_answer`](../app/tutor.py), [`fix_question`](../app/tutor.py)
27. **Подбор похожих задач (RAG)** по желанию (`FEWSHOT_MODE=retrieve`), по символьным 3-граммам. [`Retriever`](../app/tutor.py)
28. **Замена только полей не на том языке**, остальное остаётся от модели. [`force_language`](../app/tutor.py), тест `test_force_language_replaces_only_bad_fields`
29. **Любое обозначение языка** (`KK`, `kz`, `қаз`, `Russian`, пусто) — язык определяется и по буквам задачи. [`normalize_language`](../app/tutor.py)
30. **Русские основы для проверки kk-ответа** без казахских букв. [app/ru_stems.txt](../app/ru_stems.txt)
31. **Скорость меряется как в ТЗ** — токенизатором Qwen3.5, медиана, отдельно по прошедшим проверки; режимы `--parallel N` и `--cold`. [bench/speed.py](../bench/speed.py), [bench/SPEED.md](../bench/SPEED.md)
32. **Замеры флагов llama-server и грамматики** (`-fa`, `-b/-ub`, схема вкл/выкл). [bench/SPEED.md](../bench/SPEED.md)
33. **Обрезка огромного ввода**: условие до 4000 символов, ответы до 200. [`clip_row`](../app/tutor.py)
34. **Одни флаги llama-server** в образе, Kaggle-ноутбуке и запуске без Docker. [scripts/llama_server_args.sh](../scripts/llama_server_args.sh)
35. **Ноутбук на конкретном коммите**, в конце — SHA-256 и размер `model.gguf`. [kaggle/train.ipynb](../kaggle/train.ipynb)
36. **chrF по полям ответа** с разбивкой по языку, предмету и верности ответа ученика; разбор худших записей. [bench/score_ref.py](../bench/score_ref.py), [bench/analyze.py](../bench/analyze.py)
37. **<!--n:tests_total-->2461<!--/n--> тестов без модели** (`python -m pytest --collect-only -q`) и `make verify`: тесты, числа, ссылки в docs, бенч rule-бэкенда, секреты. [scripts/verify.sh](../scripts/verify.sh)
38. **Тесты в GitHub Actions** на rule-бэкенде. [.github/workflows/tests.yml](../.github/workflows/tests.yml)
39. **`make preflight`** — `/health`, `/tutor` на ru и kk, `/class/check`, страница без внешних ссылок. [scripts/preflight.py](../scripts/preflight.py)
40. **Без модели за минуту** — бэкенд `rule` с шаблонными ответами. [`RuleBackend`](../app/tutor.py)
41. **Без Docker на трёх системах** (`make run-native`, PowerShell-скрипт). [scripts/run_native.sh](../scripts/run_native.sh), [scripts/run_native.ps1](../scripts/run_native.ps1)
42. **Mac и ARM без ручных флагов** — платформа базового образа задана явно. [PLATFORMS.md](PLATFORMS.md)
43. **Страница репетитора в том же образе**, без сборки и внешних библиотек, работает без сети; пока идёт запрос — скелетон и «Репетитор думает…» ровно на время запроса, за заголовком — живое облако на WebGL с откатом на Canvas и неподвижным кадром при «уменьшить движение». [web/index.html](../web/index.html), [web/motion.js](../web/motion.js), [web/glow.js](../web/glow.js)
44. **Знакомство и тон обращения** («Дос», «Ұстаз», коротко); профиль только в браузере. [web/app.js](../web/app.js)
45. **Итог занятия для учителя**: «Путь ученика» — узел на каждую задачу (с первой попытки, после подсказок, не решена), что решено, сколько подсказок открыто, кнопки «скопировать» и «печать» и QR-код итога — свой кодировщик, без сети, верных ответов в коде нет. [web/app.js](../web/app.js), [web/path.js](../web/path.js), [web/qr.js](../web/qr.js)
46. **Разбор не теряется при перезагрузке** страницы: занятие восстанавливается на том же месте. [web/app.js](../web/app.js)
47. **Режим показа** `/?tour=1&n=2` и живой разбор на экране [web/live.html](../web/live.html). [web/tour.js](../web/tour.js), [DEMO_LIVE.md](DEMO_LIVE.md)
48. **Пакет «Электричество»** — <!--n:course_tasks_electricity-->168<!--/n--> задач на ru и kk. [courses/electricity/](../courses/electricity)
49. **Документация устройства и платформ.** [ARCHITECTURE.md](ARCHITECTURE.md), [PLATFORMS.md](PLATFORMS.md), [MODEL_HISTORY.md](MODEL_HISTORY.md), [CHECKS.md](CHECKS.md)
50. **Запись демо только живыми ответами** модели. [docs/demo/record/README.md](demo/record/README.md)
51. **Карта соответствия ТЗ** с командами проверки. [EVALUATION.md](EVALUATION.md)

</details>
