# Протокол проверок

Кто проверял, что нашёл, чем закреплено. События 9 декабря 2026.

| Роль | Что нашли | Чем закреплено | Статус |
| --- | --- | --- | --- |
| Методист (40 случайных записей отложенных тем, рубрика ТЗ, один оценщик) | Оценка по рубрике из 100: базовая модель 13,1, дообученная 20,1 (оценки методиста файлом не сохранены: замер не сохранён, повторить на выборке `bench/judge_local.py` или другим оценщиком). При верном ответе ученика модель повторяла число ответа | Маска применяется всегда: `tests/test_leak_masking.py::test_correct_student_answer_not_repeated` | закрыто |
| Методист | Латиница-двойники и иероглифы в ответах | `fix_scripts` в `app/kk_fix.py`; `tests/test_quality_guards.py::test_cjk_only_fields_are_replaced_not_left_empty` | закрыто |
| Второй разработчик, разбор кода, волна 1 (9 ошибок: проверка языка kk, kk-числительные, огромный ввод, единицы, пустое тело, шаги не строки, два JSON подряд) | Все 9 исправлены | `tests/test_review_fixes.py` (в т.ч. `test_force_language_kk_catches_short_russian`, `test_kk_number_words_with_endings_leak`, `test_huge_task_fast_on_rule_backend`, `test_answer_with_unit_leaks_when_correct_has_unit`, `test_empty_body_not_called_correct`, `test_parse_answer_keeps_only_string_steps`, `test_parse_answer_two_objects`), `tests/test_robustness.py` | закрыто |
| Второй разработчик, волна 2 | Пустые поля после чистки алфавитов | `tests/test_quality_guards.py::test_cjk_only_fields_are_replaced_not_left_empty` | закрыто |
| Второй разработчик, волна 2 | Язык проверялся по всему тексту: одна казахская буква пропускала русские шаги. Теперь проверка по полям, 0 ложных срабатываний на 2100 эталонах | `tests/test_gen_refs.py::test_language_per_field`; для ответа сервиса — `tests/test_robustness.py::test_force_language_replaces_only_bad_fields` | закрыто |
| Второй разработчик, волна 2 | В демо «2x=70» засчитывалось как ответ; теперь только «имя = ответ» | Правило в `app/demo.py` (комментарий у разбора `=`); `tests/test_demo_check.py::test_equals_only_after_a_name` («2x=70» не засчитывается, «x = 70» засчитывается) | закрыто |
| Носитель казахского языка, вычитка | 7 строк интерфейса (через PR); 5 правок запасных ответов: «басқа сандар үшін де дұрыс бола ма?», «Қандай ережені…», без «жарайсың» | Тексты в `app/tutor.py`; «жарайсың» запрещено фильтром `data/synth/gen_refs.py`; отсутствие похвалы в запасном ответе — `tests/test_demo_check.py::test_correct_fallback_is_neutral`, остальные формулировки тестом не закреплены | исправлено |
| Проверка образа так, как у организаторов | Размер, старт, сеть, read-only | `scripts/check_image.sh` (запуск: `make check-image`) | скрипт есть; результат прогона берётся из `BENCH_REPORT.md` |

Все указанные файлы и тесты проверены поиском по репозиторию на момент записи.

## Честно о данных

`data/check.csv` похож на train: дообученная модель почти дословно воспроизводит на нём эталонные разборы. Вдобавок в образе эталон группы из `data/train.csv` стоит в сообщении задачи, и модель повторяет его фразы с числами задачи (`FEWSHOT_PLACE=inline`, [README](../README.md#эталон-группы-в-сообщении-задачи)), так что chrF на `check.csv` меряет точность повторения эталона. Поэтому цифры на `check.csv` показывают, что сервис работает и формат соблюдается, а не как модель обобщает.

Честный ориентир качества — 8 отложенных тем, которых модель не видела при подборе рецепта: `data/synth/holdout_topics.csv` (<!--n:holdout_rows-->354<!--/n--> записи), разбиение делает `train/split_topics.py`; обучение идёт на `data/synth/train_minus_holdout.csv`. Метрики отложенных тем `scripts/project_numbers.py` пишет в `docs/numbers.json` ключами `quality_holdout_base` и `quality_holdout_ours`, только если переданы `--base-holdout-score` и `--ours-holdout-score`; в текущем `docs/numbers.json` этих ключей нет, есть только число записей отложенных тем (`holdout_rows`). Прогон отложенных тем с настройками образа (`FEWSHOT_MODE=lookup`) честен, только если эталоны берутся из `data/synth/train_minus_holdout.csv` (`FEWSHOT_CSV`): в `data/train.csv` эти темы есть.

Оценка методиста (13,1 и 20,1 из 100; файла с оценками нет, замер не сохранён, повторить) сделана одним оценщиком на 40 записях: это ориентир, а не статистически надёжная разница.
