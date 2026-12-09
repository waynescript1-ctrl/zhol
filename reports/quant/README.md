# Выбор кванта GGUF: исходные файлы замеров

Источник чисел для [bench/QUANT.md](../../bench/QUANT.md) и таблицы «Квантование» в
[docs/MODEL_HISTORY.md](../../docs/MODEL_HISTORY.md).

Дата: 09.12.2026 (прогоны 18:41-19:05 по времени файлов). Машина: Windows, Intel i5-13400F, при параллельной
нагрузке других процессов. Модель: ho2 (отладочная), сервис `TUTOR_BACKEND=llamacpp FEWSHOT_K=0`,
`llama-server -t 4 -c 2048 -np 1`.

Для каждого кванта `<квант>` из `q8_0`, `q4_0`, `iq4_nl`, `q4_k_m`, `q4_k_m_noimat`:

| файл | что внутри | команда |
|---|---|---|
| `<квант>.bench.txt` | JSON, утечки, язык, запасные ответы, время (60 записей) | `python -m bench.run_bench --csv data/synth/holdout_topics.csv --limit 60 --examples 0 --out <квант>.bench.json` |
| `<квант>.score.txt`, `.score.json` | chrF к эталонам: всего, ru, kk, по предметам (`json` — только поле `summary`) | `python -m bench.score_ref --csv data/synth/holdout_topics.csv <квант>.bench.json --json <квант>.score.json` |
| `<квант>.speed.txt` | ток/с и время ответа через сервис, 30 записей | `python -m bench.speed --limit 30 --json <квант>.speed.json` |
| `build_gguf.json` | сборка: размеры в байтах и SHA-256 четырёх GGUF, калибровка imatrix (300 записей, seed 42) | `python scripts/build_gguf.py` (`make gguf`) |

Q4_K_M без imatrix (`q4_k_m_noimat`) собран тем же конвейером без `--imatrix`; в `build_gguf.json` его нет
(размер файла 534701696 байт, время создания 19:01, позже остальных; его SHA-256 не записан).

Не сохранены в git: сами GGUF, `*.bench.json` (тексты ответов, по 43-45 КБ), `*.speed.json`, `*.uv.log`;
журналы `llama-server` этих прогонов пустые, поэтому версия сборки llama.cpp здесь не подтверждается
(в базовом образе — `b13075`, см. [docs/PLATFORMS.md](../../docs/PLATFORMS.md)).
