# Учебные пакеты: новые уроки → обновлённый репетитор одной командой

## Зачем

Учитель или методист знает, какие задачи решают его ученики и где они ошибаются, но не
обязан знать, как устроены эталоны, LoRA и кванты. Учебный пакет — это папка с описанием
курса и таблицей задач. Остальное делает конвейер: модель-учитель пишет разборы, фильтры
отбраковывают плохие, репетитор дообучается, собирается GGUF, новая модель проверяется на
задачах пакета, которых она не видела, и пишется отчёт.

```bash
make course COURSE=courses/electricity COURSE_ARGS="--url http://127.0.0.1:8090/v1/chat/completions --model teacher"
```

## Формат пакета

```
courses/<имя>/
  course.json     # или course.yaml (нужен PyYAML)
  tasks.csv       # задачи
  gen.py          # необязательно: генератор tasks.csv
  REPORT.md       # пишет конвейер
  build/          # промежуточные файлы, в git не попадают
```

`course.json`:

| поле | что это |
|---|---|
| `name`, `title` | имя папки и название курса |
| `subject` | `math`, `physics`, `chemistry` или `informatics` |
| `languages` | `["ru", "kk"]` |
| `topics` | темы; каждая задача должна относиться к одной из них |
| `author` | автор пакета |
| `source` | откуда темы: ссылки (`repos`), что взято (`what`), лицензия источника (`license`, обязательно) |
| `generator`, `seed` | генератор и его зерно (если задачи генерируются кодом) |
| `id_start` | с какого id нумеровать задачи (id не должны пересекаться с `data/`) |
| `holdout_share` | доля отложенных задач, по умолчанию 0,15 |

`tasks.csv` — в формате [data/synth/tasks_new_topics.csv](../data/synth/tasks_new_topics.csv):
`id, subject, level, topic, language, task, correct_answer, student_answer, is_correct,
error_type, ref_diagnosis, ref_hints, ref_check`. Поля `ref_*` можно оставить пустыми —
их заполнит учитель. Если ответ ученика неверный, `error_type` — короткая метка типичной
ошибки (`parallel_as_series`, `milliamps_not_converted`…); если верный — пусто.

## Одна команда

```bash
python scripts/course.py validate courses/electricity          # только проверка
python scripts/course.py build courses/electricity             # план: все шаги и команды, ничего не запускает
python scripts/course.py build courses/electricity --run       # выполнить всё (= make course)
make course-check COURSE=courses/electricity                   # без модели и GPU: до обучения на заглушке
```

Шаги `build` ([scripts/course.py](../scripts/course.py)):

| шаг | что делает |
|---|---|
| `validate` | проверка пакета (ниже) |
| `split` | откладывает 15 % задач по каждой паре «тема, язык» (не меньше одной) в `build/holdout.csv`; на них модель не учится |
| `refs` | [gen_refs.py](../data/synth/gen_refs.py) `--verify` на обучающей части: учитель сам решает задачу и пишет разбор, фильтры (JSON, длина, утечка ответа, язык, тон) |
| `refs_holdout` | эталоны для отложенной части — по ним считается близость ответов |
| `merge` | [merge_train.py](../data/synth/merge_train.py): `data/train.csv` + принятые эталоны пакета |
| `train` | [train_lora.py](../train/train_lora.py), рецепт ho1: `--targets q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj --epochs 2` |
| `gguf` | [build_gguf.py](../scripts/build_gguf.py): слитая модель → imatrix → кванты |
| `bench` | поднимает сервис на новом кванте (`--quant`, по умолчанию q4_0, порт 8077) и гоняет [run_bench](../bench/run_bench.py) по отложенной части; отчёт бенча — в `build/bench/`, не в `BENCH_REPORT.md` проекта. Если сервис уже запущен — `--bench-url` |
| `score` | [score_ref](../bench/score_ref.py): chrF к эталонам отложенной части |
| `report` | `courses/<имя>/REPORT.md`: размер пакета, принято и отброшено эталонов, метрики, источник |

Полезные флаги: `--stop-before <шаг>`, `--start-at <шаг>` (продолжить с места),
`--teacher stub` (заглушка учителя в процессе — проверка проводки без модели; её отчёт
пишется в `build/REPORT.stub.md`), `--fresh` (эталоны заново), `--llama-cpp`, `--llama-bin`.

## Что проверяет валидатор

- `course.json`: все обязательные поля, предмет из ТЗ, языки только ru и kk, лицензия источника;
- `tasks.csv`: ровно колонки формата, без лишних;
- id — целые, без повторов и не пересекаются с `data/train.csv`, `data/check.csv`, `data/synth/tasks_new_topics.csv`;
- язык строки из курса; в условии kk есть казахские буквы, в ru — нет;
- тема перечислена в курсе; условие не пустое, дублей условий нет;
- верный ответ не пустой; если он не число, дробь или интервал — предупреждение;
- `is_correct` согласован с ответами (сравнение как в сервисе, `app.leak.is_same_answer`), у неверного ответа есть `error_type`, у верного нет;
- баланс языков: |ru − kk| не больше 10 % пакета (ошибка), по темам — предупреждение;
- если есть генератор, `tasks.csv` совпадает с его выводом (таблицу не правили вручную мимо генератора).

## Первый пакет: «Электричество и электроника»

[courses/electricity](../courses/electricity/course.json), физика, <!--n:course_tasks_electricity-->168<!--/n--> задач (<!--n:course_tasks_electricity_ru-->84<!--/n--> ru, <!--n:course_tasks_electricity_kk-->84<!--/n--> kk),
14 тем, 26 типов ошибок, 40 верных ответов ученика. Темы и формулы взяты из
лабораторных автора: PhysLab (мост Уитстона №32, ЭДС методом компенсации №33 с нормальным
элементом 1,01836 В, RLC-контур) и CircuitLab (закон Ома, делитель, гасящий резистор
светодиода, зарядка конденсатора, мощность). Тексты задач написаны заново.

Темы: закон Ома для участка цепи; последовательное и параллельное соединение; мощность и
работа тока; делитель напряжения; постоянная времени RC-цепи; зарядка конденсатора;
энергия конденсатора; напряжение на зажимах источника; гасящий резистор для светодиода;
мост Уитстона; ЭДС методом компенсации; резонансная частота контура.

Верный ответ вычисляет [gen.py](../courses/electricity/gen.py), неверный — та же формула с
типичной ошибкой: перепутал последовательное и параллельное, не перевёл мА в А или кОм в Ом,
сложил сопротивления при параллельном, забыл ½ в энергии конденсатора, перевернул
отношение плеч моста, взял ω вместо f и т. п. Казахские условия — школьная терминология
(кернеу, ток күші, кедергі, қуат, тізбектей / параллель жалғау, сыйымдылық, ЭҚК, ішкі
кедергі), как в задачах `data/train.csv`. [tests/test_course.py](../tests/test_course.py)
пересчитывает все ответы независимо: достаёт числа из условия и считает по формулам теста.

Пакеты: [electricity](../courses/electricity/course.json) — физика, <!--n:course_tasks_electricity-->168<!--/n--> задач (<!--n:course_tasks_electricity_ru-->84<!--/n--> ru, <!--n:course_tasks_electricity_kk-->84<!--/n--> kk); [numsys](../courses/numsys/course.json) — «Системы счисления и логика», информатика, <!--n:course_tasks_numsys-->132<!--/n--> задачи (<!--n:course_tasks_numsys_ru-->66<!--/n--> ru, <!--n:course_tasks_numsys_kk-->66<!--/n--> kk), 11 тем, составлено по школьной программе, ответы пересчитывает [tests/test_course_numsys.py](../tests/test_course_numsys.py).

Третий пакет: [stoich](../courses/stoich/course.json) — «Количество вещества и расчёты по уравнениям», химия 8–9 класса, <!--n:course_tasks_stoich-->140<!--/n--> задач (<!--n:course_tasks_stoich_ru-->70<!--/n--> ru, <!--n:course_tasks_stoich_kk-->70<!--/n--> kk), 10 тем, 32 типа ошибок, ответы пересчитывает [tests/test_course_stoich.py](../tests/test_course_stoich.py).

## Что нужно для полного цикла

- Шаг `train` идёт на GPU: ~20–30 мин (`data/train.csv` + эталоны пакета; 2 эпохи — свой параметр `--epochs` в `scripts/course.py`, рецепт ho1, не `RECIPE` релизной модели). Без GPU
  цепочка доходит до `merge`, дальше — на машине с GPU с `--start-at train`.
- Учитель — локальная модель на этапе подготовки данных (OpenAI-совместимый
  `/v1/chat/completions`, `--url`, `--model`). В образ репетитора он не входит: в образе
  только дообученная Qwen3.5-0.8B.
- В обучение идут эталоны, прошедшие фильтры и самопроверку учителя; сколько принято и
  отброшено, пишет REPORT.md.
- Заглушка учителя (`--teacher stub`) отдаёт эталоны других задач из `data/train.csv`: она
  проверяет проводку конвейера, и `make course-check` с ней останавливается перед `train`.
- Шагу `gguf` нужен llama.cpp (`--llama-cpp`, `--llama-bin`), шагу `bench` с автозапуском
  сервиса — `bash` и `llama-server` (как `make run-native`).
