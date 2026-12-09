# Проверка всего класса

`POST /class/check` проверяет ответы целого класса за один запрос: каждая запись проходит через тот же `Tutor.answer`, что и `POST /tutor`, записи идут по очереди. Сеть не нужна. `POST /tutor` работает как раньше.

## Вход

CSV в теле запроса (`Content-Type: text/csv`), загрузка файла через форму (`multipart/form-data`) или JSON-список записей.

| колонка | обязательна | что это |
|---|---|---|
| `task`, `student_answer` | да | как в `/tutor` |
| `correct_answer` | да, кроме двух случаев | как в `/tutor`. Можно не присылать, если есть `course` и `id` (ответ берётся из `courses/<course>/tasks.csv`) или `source=check` и `id` (строка `data/check.csv`, как в примере класса `web/teacher.demo.csv`): верный ответ подставляет сервер, в браузер он не приходит |
| `subject`, `language` | нет | как в `/tutor`; без `language` язык определяется по тексту задачи |
| `student` | нет | имя ученика, нужно для списка «кому нужна помощь» |
| `topic` | нет | тема, нужна для доли верных по темам |
| `error_type` | нет | тип ошибки; без него частые ошибки считаются по предметам |
| `id` | нет | номер записи; без него берётся номер строки |

Разделитель CSV определяется сам (`,`, `;` или табуляция). Кодировка UTF-8, а если файл в ней не читается, cp1251: в ней сохраняет таблицы Excel на Windows.

Ограничения: до 200 записей и до 2 МБ на запрос. Строка без условия или без верного ответа не проверяется и попадает в отчёт со статусом `skipped`, остальные записи проверяются.

Параметры запроса:

- `ui_lang=ru|kk`: язык заголовков CSV-отчёта и сообщений об ошибках, по умолчанию `ru`. Разбор каждой записи всегда идёт на языке этой записи.
- `format=json|csv`: по умолчанию JSON; `csv` возвращает отчёт для Excel в UTF-8 с BOM.
- `sep=comma|semicolon`: разделитель CSV-отчёта. Excel с русской локалью открывает по двойному щелчку только файл с `;`.

## Пример

```bash
uvicorn app.server:app --port 8000

# JSON-сводка
curl -s -X POST "http://localhost:8000/class/check?ui_lang=kk" \
     -H "Content-Type: text/csv" --data-binary @class.csv

# отчёт для Excel
curl -s -X POST "http://localhost:8000/class/check?format=csv&sep=semicolon" \
     -H "Content-Type: text/csv" --data-binary @class.csv -o report.csv

# файл через форму
curl -s -X POST "http://localhost:8000/class/check" -F "file=@class.csv"
```

`class.csv`:

```csv
student,subject,language,task,correct_answer,student_answer
Айгерим,math,ru,"Найдите f′(2), если f(x) = (5x − 1)^2.",90,18
Нурлан,informatics,kk,"−25 санын 8 биттік қосымша кодта жазыңыз.",11100111,11100111
```

## Ответ JSON

```json
{
  "ui_lang": "ru",
  "summary": {
    "total": 2, "checked": 2, "skipped": 0, "correct": 1, "share": 0.5,
    "by_subject":  [{"key": "math", "total": 1, "correct": 0, "share": 0.0}, ...],
    "by_topic":    [],
    "by_language": [{"key": "ru", "total": 1, "correct": 0, "share": 0.0}, ...],
    "top_errors":  {"by": "subject", "wrong": 1, "items": [{"key": "math", "count": 1}]},
    "students":    [{"key": "Айгерим", "total": 1, "correct": 0, "share": 0.0,
                     "needs_help": true, "weak_subjects": ["math"]}, ...],
    "needs_help":  ["Айгерим"]
  },
  "rows": [
    {"n": 1, "id": 1, "student": "Айгерим", "subject": "math", "topic": "", "language": "ru",
     "task": "...", "student_answer": "18", "error_type": "", "status": "checked",
     "correct": false,
     "answer": {"diagnosis": "...", "hint_steps": ["...", "..."], "check_question": "..."}}
  ]
}
```

Группы в `by_*` и `students` отсортированы от самой низкой доли верных. Помощь нужна ученику, у которого верных меньше 60 %. Строка со статусом `skipped` вместо `correct` и `answer` содержит `reason` (`empty` или `not_object`) и `reason_text` на языке `ui_lang`.

Ошибки входа: `400` (пустой вход, нет обязательных колонок, нечитаемый JSON) и `413` (больше 200 записей или больше 2 МБ). Тело ответа: `{"error": "empty|columns|unreadable|too_many|too_big", "message": "..."}`.

В CSV-отчёте сначала идёт таблица по записям (№, ученик, предмет, тема, язык, задача, ответ ученика, верно, диагноз, подсказки через ` | `, проверочный вопрос), за ней итоги, верные по предметам, темам и языкам, частые ошибки и список учеников. Доли даны счётом, без процентов: «верных» — «2 из 3» (по-казахски «3 ішінен 2»), частая ошибка — «3 из 8 ошибок» («8 қатенің ішінен 3»). В JSON остаётся числовое поле `share`. Ячейки, которые Excel принял бы за формулу (`=…`, `@…`), начинаются с апострофа.

Время ответа растёт с числом записей: при модели это число записей, умноженное на время одного ответа `/tutor`.
