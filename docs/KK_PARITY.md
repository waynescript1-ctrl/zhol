# Казахский наравне с русским: цифры ru и kk рядом

Каждая таблица ниже — вывод [scripts/kk_parity.py](../scripts/kk_parity.py) по сохранённым ответам бенча: метрики
считаются отдельно для записей `language=ru` и `language=kk`, строка **kk−ru** — разница (у долей — в процентных
пунктах, п.п.).

**Вывод.** По формату, утечкам, языку записи и запасным ответам дообученные версии отвечают на казахском так же, как на
русском (100% / 0% / 100% / 0% в обоих языках), а по близости к эталону (chrF) казахский пока ниже на 1,8–3,2 пункта
(у базовой модели разрыв был 5,5, и у неё 37,1% казахских ответов были запасным шаблоном против 5,1% русских).

## Отложенные темы, 354 записи (176 ru, 178 kk)

8 тем, которых версии ho1–ho3 при обучении не видели ([data/synth/holdout_topics.csv](../data/synth/holdout_topics.csv)).
Ответы — `runs/<версия>/bench_results.json` (локальные прогоны 09.12.2026, в git не входят, как описано в
[reports/model_history/README.md](../reports/model_history/README.md)); chrF по языкам совпадает с
`score_ref.language` в [reports/model_history/](../reports/model_history/README.md) (`base.json`, `ho1.json`, `ho2.json`, `ho3.json`),
число запасных ответов базовой (66 kk + 9 ru = 75) — с `bench.fallback_count_recomputed` в `base.json`.

| версия | язык | n | JSON ok | утечки | язык ок | язык по полям | запасные | chrF | длина, симв. | время, с |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base | ru | 176 | 100.0% | 0.0% | 100.0% | 99.4% | 5.1% | 29.3 | 450 | 4.31 |
| base | kk | 178 | 100.0% | 0.0% | 100.0% | 97.2% | 37.1% | 23.8 | 349 | 5.89 |
| base | **kk−ru** | +2 | +0.0 п.п. | +0.0 п.п. | +0.0 п.п. | -2.2 п.п. | +32.0 п.п. | -5.5 | -101 | +1.58 |
| ho1 | ru | 176 | 100.0% | 0.0% | 100.0% | 92.0% | 0.0% | 31.4 | 270 | 3.89 |
| ho1 | kk | 178 | 100.0% | 0.0% | 100.0% | 98.3% | 0.0% | 29.3 | 281 | 5.40 |
| ho1 | **kk−ru** | +2 | +0.0 п.п. | +0.0 п.п. | +0.0 п.п. | +6.3 п.п. | +0.0 п.п. | -2.1 | +11 | +1.51 |
| ho2 | ru | 176 | 100.0% | 0.0% | 100.0% | 100.0% | 0.0% | 30.1 | 271 | 3.18 |
| ho2 | kk | 178 | 100.0% | 0.0% | 100.0% | 94.4% | 0.0% | 28.2 | 277 | 4.60 |
| ho2 | **kk−ru** | +2 | +0.0 п.п. | +0.0 п.п. | +0.0 п.п. | -5.6 п.п. | +0.0 п.п. | -1.8 | +6 | +1.42 |
| ho3 | ru | 176 | 100.0% | 0.0% | 100.0% | 100.0% | 0.0% | 31.2 | 274 | 2.98 |
| ho3 | kk | 178 | 100.0% | 0.0% | 100.0% | 94.4% | 0.0% | 28.0 | 293 | 4.23 |
| ho3 | **kk−ru** | +2 | +0.0 п.п. | +0.0 п.п. | +0.0 п.п. | -5.6 п.п. | +0.0 п.п. | -3.2 | +19 | +1.26 |

Версии: base — Qwen3.5-0.8B с 2 примерами в промпте, ho1–ho3 — LoRA без отложенных тем (рецепты —
[reports/model_history/README.md](../reports/model_history/README.md), разбор — [MODEL_HISTORY.md](MODEL_HISTORY.md)).

## data/check.csv, 100 записей (45 ru, 55 kk)

| версия | язык | n | JSON ok | утечки | язык ок | язык по полям | запасные | chrF | длина, симв. | время, с |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base | ru | 45 | 100.0% | 0.0% | 97.8% | 95.6% | 4.4% | 31.7 | 420 | 3.47 |
| base | kk | 55 | 100.0% | 0.0% | 98.2% | 96.4% | 34.5% | 23.6 | 346 | 4.79 |
| base | **kk−ru** | +10 | +0.0 п.п. | +0.0 п.п. | +0.4 п.п. | +0.8 п.п. | +30.1 п.п. | -8.1 | -74 | +1.32 |
| F1 Q4_0 | ru | 45 | 100.0% | 0.0% | 100.0% | 97.8% | 0.0% | 90.9 | 277 | 0.41 |
| F1 Q4_0 | kk | 55 | 100.0% | 0.0% | 100.0% | 100.0% | 0.0% | 73.8 | 259 | 0.53 |
| F1 Q4_0 | **kk−ru** | +10 | +0.0 п.п. | +0.0 п.п. | +0.0 п.п. | +2.2 п.п. | +0.0 п.п. | -17.1 | -18 | +0.11 |

Ответы — `runs/base_fs2/bench_results.json` и `runs/f1_q4_check/bench_results.json` (09.12.2026). chrF F1 на
check.csv качество не мерит: F1 обучена на всём `train.csv`, а 95 из 100 эталонных диагнозов check.csv дословно
встречаются среди `ref_diagnosis` в `train.csv` (проверка ниже). Из этой таблицы для F1 значимы формат, утечки, язык и
запасные ответы; время F1 и base снято в разных условиях машины, сравнивать стоит только ru и kk внутри одного прогона.

## Финальная модель

Бенч итоговой модели на `data/check.csv` в настройках образа; числа — из [numbers.json](numbers.json). chrF здесь завышен и качество разбора не мерит: группы задач `check.csv` есть в `train.csv`, а в образе эталон группы стоит в сообщении задачи, и модель повторяет его фразы с числами задачи (`FEWSHOT_MODE=lookup`, `FEWSHOT_PLACE=inline`, [README](../README.md#эталон-группы-в-сообщении-задачи)). Разрыв ru и kk на новых темах — таблица отложенных тем выше.

| метрика | ru | kk |
|---|---:|---:|
| chrF к эталону | <!--n:quality_ru_ours-->95,9<!--/n--> | <!--n:quality_kk_ours-->96,7<!--/n--> |

Язык записи соблюдён (оба языка вместе): <!--n:lang_ok_ours-->100,0%<!--/n-->.
Средние оценки по рубрике для ru и kk выводит тот же скрипт из [reports/rubric/](../reports/rubric/README.md), когда там
появятся файлы `scripts/rubric_compare.py`; сейчас их нет, раздел пропускается.

## Что значат столбцы

- **JSON ok** — ответ разобран, есть диагноз и шаги (как в [bench/run_bench.py](../bench/run_bench.py)).
- **утечки** — поле `leak` прогона.
- **язык ок** — проверка бенча: казахские буквы есть во всём ответе тогда и только тогда, когда запись kk.
- **язык по полям** — строгая проверка сервиса [`language_ok`](../app/tutor.py): каждое поле на языке записи, без явных
  русских слов в kk-поле и казахских в ru-поле. Её провалы — не нули по ТЗ, а кандидаты на правку: в сервисе такое поле
  уходит на повтор или заменяется ([`force_language`](../app/tutor.py)).
- **запасные** — диагноз из шаблона, а не от модели ([`is_fallback`](../app/tutor.py)).
- **chrF** — близость к эталонному разбору, 0–100 ([bench/score_ref.py](../bench/score_ref.py)).
- **длина** — символов в диагнозе, шагах и вопросе вместе; **время** — среднее время ответа.

## Где казахский хуже и что с этим делается

- **chrF kk ниже на 1,8–3,2 пункта у ho1–ho3.** Синтетика новых тем строится поровну на двух языках
  ([data/synth/tasks_new_topics.csv](../data/synth/tasks_new_topics.csv): 600 ru и 600 kk, генератор —
  [data/synth/gen_tasks.py](../data/synth/gen_tasks.py)), итоговый набор балансируется по ru/kk
  ([data/synth/merge_train.py](../data/synth/merge_train.py)); в `data/train.csv` 1007 kk и 993 ru.
- **Строгая проверка по полям у ho2 и ho3: kk 94,4% против ru 100%.** В сервисе такие поля не доходят до ученика как
  есть: повтор с пометкой языка, затем замена только чужих полей; правки калек и алфавитов — в
  [app/kk_fix.py](../app/kk_fix.py). У ho1 картина обратная (ru 92,0%, kk 98,3%).
- **kk-ответы дольше на 1,3–1,6 с** во всех версиях на отложенных темах; среднее время всех версий в пределах нормы ТЗ
  (до 10 с). Причину отдельно не замеряли.
- **Типы дефектов в kk-ответах.** 55 kk-ответов модели F1 прочитаны вручную: неверная по сути подсказка,
  грамматика, кальки, обрывки; детекторы в [data/synth/kk_checks.py](../data/synth/kk_checks.py) и слабые
  темы для второго круга учителя — [KK_QUALITY.md](KK_QUALITY.md).
- **Носитель языка.** Вердикты носителя по kk-ответам финальной модели собираются в [docs/demo/KK_REVIEW.md](demo/KK_REVIEW.md).

## Что сделано для казахского

- **Правки ответа:** окончания после чисел по сингармонизму (`4-ге` → `4-ке`), русские кальки → казахские слова,
  латинские буквы-двойники и иероглифы — [app/kk_fix.py](../app/kk_fix.py), тесты [tests/test_kk_fix.py](../tests/test_kk_fix.py).
- **Проверка смешения языков:** в рантайме по каждому полю — [`language_ok`](../app/tutor.py) и
  [`force_language`](../app/tutor.py); пословный аудит прогона — [bench/lang_audit.py](../bench/lang_audit.py),
  описание и калибровка — [LANG_AUDIT.md](LANG_AUDIT.md); ловушки языка —
  [tests/traps/test_trap_language.py](../tests/traps/test_trap_language.py) (<!--n:traps_language-->51<!--/n--> проверок).
- **Задачи на казахском в 3 учебных пакетах** ([COURSES.md](COURSES.md)): электричество
  <!--n:course_tasks_electricity_kk-->84<!--/n--> kk из <!--n:course_tasks_electricity-->168<!--/n-->, системы счисления
  <!--n:course_tasks_numsys_kk-->66<!--/n--> из <!--n:course_tasks_numsys-->132<!--/n-->, стехиометрия
  <!--n:course_tasks_stoich_kk-->70<!--/n--> из <!--n:course_tasks_stoich-->140<!--/n--> (`courses/*/tasks.csv`).
- **Интерфейс на казахском:** переключатель ҚАЗ и выбор «Қазақша» в [web/index.html](../web/index.html), тексты
  интерфейса и фразы репетитора на ru и kk — [web/phrases.js](../web/phrases.js).
- **Квантование без перекоса:** imatrix калибруется на ru и kk поровну — [scripts/build_gguf.py](../scripts/build_gguf.py).
- **Оценка поровну:** отложенные темы — 176 ru и 178 kk, задачи пакетов для сравнения версий
  ([data/eval/unseen_courses.csv](../data/eval/unseen_courses.csv)) — 45 ru и 45 kk.

## Как повторить

```bash
python scripts/kk_parity.py \
  --run base data/synth/holdout_topics.csv runs/base_fs2_holdout/bench_results.json \
  --run ho1  data/synth/holdout_topics.csv runs/ho1_q8/bench_results.json \
  --run ho2  data/synth/holdout_topics.csv runs/ho2_q8/bench_results.json \
  --run ho3  data/synth/holdout_topics.csv runs/ho3_q8/bench_results.json \
  --run base data/check.csv runs/base_fs2/bench_results.json \
  --run "F1 Q4_0" data/check.csv runs/f1_q4_check/bench_results.json \
  --json kk_parity.json

# сколько эталонных диагнозов check.csv дословно есть в train.csv (95 из 100)
python -c "import csv; t={r['ref_diagnosis'].strip() for r in csv.DictReader(open('data/train.csv',encoding='utf-8'))}; c=list(csv.DictReader(open('data/check.csv',encoding='utf-8'))); print(sum(r['ref_diagnosis'].strip() in t for r in c), len(c))"
```

CSV указывается явно: id в `check.csv` и `holdout_topics.csv` пересекаются, язык и эталон записи берутся по id из CSV прогона.
