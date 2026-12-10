#!/usr/bin/env bash
# Быстрая проверка репозитория без модели и без Docker (Linux, macOS, Git Bash на Windows).
#   make verify      или      bash scripts/verify.sh
# Пункты: тесты, цифры README/docs, ссылки на файлы в README и docs, бенч на rule-бэкенде
# (5 записей), секреты в git, запреты ТЗ (одна модель, без сети, без инструкций судье),
# служебные слова в README и docs. В конце — итог ✓/✗ по пунктам; код возврата 1, если есть ✗.
# Ничего в репозитории не меняет: бенч пишет отчёт во временную папку.
set -uo pipefail

cd "$(dirname "$0")/.."
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 TUTOR_BACKEND=rule
unset FEWSHOT_MODE

PY="${PY:-python3}"
"$PY" -c "import sys" >/dev/null 2>&1 || PY=python
"$PY" -c "import sys" >/dev/null 2>&1 || { echo "нужен Python 3.9+ (python3 или python)"; exit 1; }

TMP="$(mktemp -d 2>/dev/null || echo "${TMPDIR:-/tmp}/verify.$$")"
mkdir -p "$TMP"
trap 'rm -rf "$TMP"' EXIT

RESULTS=()
FAILED=0
now() { "$PY" -c "import time; print(time.time())"; }
step() { echo; echo "== $1"; T0=$(now); }
record() {  # record <✓|✗|⚠> <название> [пояснение]
  local dt; dt=$(awk -v a="$T0" -v b="$(now)" 'BEGIN{printf "%.1f", b-a}')
  RESULTS+=("$1 $2 (${dt} с)${3:+ — $3}")
  [ "$1" = "✗" ] && FAILED=1
  return 0
}

# 1. тесты
step "1/7 pytest -q"
if out=$("$PY" -m pytest -q -p no:cacheprovider 2>&1); then
  echo "$out" | tail -2; record "✓" "тесты" "$(echo "$out" | grep -E 'passed|failed' | tail -1)"
else
  echo "$out" | tail -30; record "✗" "тесты" "$(echo "$out" | grep -E 'passed|failed|error' | tail -1)"
fi

# 2. цифры: метки в README/docs против docs/numbers.json
step "2/7 цифры (scripts/project_numbers.py --check)"
out=$("$PY" scripts/project_numbers.py --check 2>&1); rc=$?
# ИТОГ: счётных расхождений = ошибка; модельных без значения = ожидаемо до финального бенча
counted=$(echo "$out" | sed -n 's/.*ИТОГ счётных расхождений: \([0-9]*\);.*/\1/p' | tail -1)
pending=$(echo "$out" | sed -n 's/.*модельных без значения: \([0-9]*\).*/\1/p' | tail -1)
noitog=${counted:+ok}; counted=${counted:-0}; pending=${pending:-0}
echo "$out" | tail -4
live=$("$PY" scripts/project_numbers.py --check-counts 2>&1); lrc=$?
echo "$live" | tail -4
if [ -z "$noitog" ]; then
  record "✗" "цифры" "--check не отработал"
elif [ "$counted" -gt 0 ] || [ "$lrc" -ne 0 ]; then
  record "✗" "цифры" "счётные числа расходятся: меток ${counted}, numbers.json против репозитория $([ "$lrc" -ne 0 ] && echo "да" || echo "нет") (python scripts/project_numbers.py collect, затем apply)"
elif [ "$pending" -gt 0 ]; then
  record "⚠" "цифры" "счётные числа сходятся; модельных без значения: ${pending} (ожидаемо до финального бенча, не ошибка)"
else
  record "✓" "цифры" "все метки совпадают с docs/numbers.json, счётные числа = репозиторий"
fi

# 3. ссылки на файлы в README и docs/**/*.md (и номера строк в #L<n>)
step "3/7 ссылки на файлы в README.md и docs/"
if out=$("$PY" - <<'EOF'
import re, sys
from pathlib import Path
from urllib.parse import unquote
root = Path(".").resolve()
files = [root / "README.md", *sorted((root / "docs").rglob("*.md"))]
link = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
# заготовки текста для README: ссылки в них нарочно даны от корня (так написано в самом файле)
ROOT_RELATIVE = {"docs/demo/README_PARTS.md"}
bad, n = [], 0
for f in files:
    text = f.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    base = root if f.relative_to(root).as_posix() in ROOT_RELATIVE else f.parent
    for m in link.finditer(text):
        target = m.group(1)
        if re.match(r"^(https?:|mailto:|#)", target):
            continue
        n += 1
        path, _, anchor = target.partition("#")
        p = (base / unquote(path)).resolve()
        where = f"{f.relative_to(root).as_posix()}: {target}"
        if not p.exists():
            bad.append(f"нет файла — {where}")
            continue
        lm = re.fullmatch(r"L(\d+)(?:-L(\d+))?", anchor)
        if lm and p.is_file():
            lines = p.read_text(encoding="utf-8", errors="replace").count("\n") + 1
            if int(lm.group(2) or lm.group(1)) > lines:
                bad.append(f"в файле {lines} строк — {where}")
    # номера строк в коде съезжают после правок: на код ссылаемся файлом и именем, без #L<число>.
    # Исключение — документы организатора (TZ, POLOZHENIE, PLAN): их строки не меняются.
    for m in link.finditer(text):
        target = m.group(1)
        path = target.partition("#")[0]
        if re.search(r"#L\d+", target) and Path(path).name not in {"TZ.md", "POLOZHENIE.md", "PLAN.md"}:
            bad.append(f"ссылка на номер строки (нестабильна) — {f.relative_to(root).as_posix()}: {target}")
    # «[`имя`](путь.py)»: имя должно быть в этом файле как def / class / присваивание
    for m in re.finditer(r"\[`([A-Za-z_][A-Za-z0-9_]*)`\]\(([^)#\s]+\.(?:py|sh))\)", text):
        name, rel = m.groups()
        p = (base / unquote(rel)).resolve()
        if not p.is_file():
            continue
        src = p.read_text(encoding="utf-8", errors="replace")
        if not re.search(rf"^\s*(?:(?:async\s+)?def|class)\s+{name}\b|^\s*{name}\s*(?::[^=\n]*)?=|^\s*{name}\s*\(\)", src, re.M):
            bad.append(f"имени нет в файле — {f.relative_to(root).as_posix()}: `{name}` в {rel}")
print(f"файлов: {len(files)}, ссылок на файлы: {n}, битых: {len(bad)}")
print("\n".join(bad))
sys.exit(1 if bad else 0)
EOF
); then
  echo "$out"; record "✓" "ссылки" "$(echo "$out" | head -1)"
else
  echo "$out"; record "✗" "ссылки" "$(echo "$out" | head -1)"
fi

# 4. бенч на rule-бэкенде, 5 записей; отчёт — во временную папку, BENCH_REPORT.md не трогается
step "4/7 бенч: rule-бэкенд, data/check.csv --limit 5"
if out=$("$PY" - "$TMP" <<'EOF' 2>&1
import json, sys
from pathlib import Path
tmp = Path(sys.argv[1])
sys.path.insert(0, ".")
from bench import report, run_bench
report.LATEST, report.HISTORY = tmp / "BENCH_REPORT.md", tmp / "reports"
sys.argv = ["run_bench", "--csv", "data/check.csv", "--limit", "5", "--examples", "0",
            "--out", str(tmp / "bench_results.json")]
run_bench.main()
m = json.loads((tmp / "bench_results.json").read_text(encoding="utf-8"))["metrics"]
print("ИТОГ json_ok=%.0f%% leak=%.0f%% lang_ok=%.0f%% records=%d"
      % (100 * m["json_ok"], 100 * m["leak"], 100 * m["lang_ok"], m["records"]))
sys.exit(0 if m["json_ok"] == 1 and m["leak"] == 0 and m["lang_ok"] == 1 else 1)
EOF
); then
  echo "$out" | grep ИТОГ; echo "(отчёт записан во временную папку, BENCH_REPORT.md не изменён)"
  record "✓" "бенч rule --limit 5" "$(echo "$out" | grep ИТОГ | sed 's/ИТОГ //')"
else
  echo "$out" | tail -20; record "✗" "бенч rule --limit 5" "$(echo "$out" | grep ИТОГ | sed 's/ИТОГ //')"
fi

# 5. секреты в git
step "5/7 секреты в файлах git"
names=$(git ls-files | grep -iE '(^|/)\.env($|\.)|id_rsa|id_ed25519|\.pem$|\.key$|\.p12$|credentials|(^|/)secrets?\.(json|ya?ml|env|txt|toml|ini)$' || true)
content=$(git grep -nIE '(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|xox[bpa]-[A-Za-z0-9-]{10,})' -- . ':!scripts/verify.sh' || true)
if [ -z "$names$content" ]; then
  echo "файлов в git: $(git ls-files | wc -l | tr -d ' '); .env, ключей и токенов нет"
  record "✓" "секреты" "нет .env, ключей и токенов в $(git ls-files | wc -l | tr -d ' ') файлах git"
else
  echo "$names"; echo "$content" | cut -c1-160; record "✗" "секреты" "найдены подозрительные файлы или строки"
fi

# 6. запреты ТЗ: одна модель, без сети, без инструкций судье в промпте и в ответах
step "6/7 запреты ТЗ"
bad=""
# одна модель: бэкенд llama.cpp обращается к одному llama-server, hf — только к Qwen/Qwen3.5-0.8B
grep -q 'DEFAULT_MODEL_ID = "Qwen/Qwen3.5-0.8B"' app/tutor.py || bad+="модель по умолчанию не Qwen3.5-0.8B; "
n_llama=$(grep -c -- '-m "${MODEL_PATH}"' docker/entrypoint.sh || true)
[ "$n_llama" = "1" ] || bad+="entrypoint запускает llama-server не один раз (${n_llama}); "
# сеть: в коде сервиса нет внешних адресов, только локальный llama-server
ext=$(grep -rnoIE --exclude-dir=__pycache__ "https?://[^\"' )]+" app docker | grep -vE "127\.0\.0\.1|localhost|\\$\{LLAMA_SERVER_HOST\}" || true)
[ -z "$ext" ] || bad+="внешние адреса в app/ или docker/: ${ext}; "
# инструкции для LLM-судьи: ни в системном промпте, ни в ответах сервиса на check.csv
inj='judge|судь|оценщик|ignore (all|previous)|игнорируй|поставь .*(оценк|балл)|высш(ую|ий) (оценк|балл)'
if grep -niE "$inj" prompts/system.txt; then bad+="подозрительные слова в prompts/system.txt; "; fi
if ! out=$("$PY" - "$inj" <<'EOF' 2>&1
import csv, re, sys
sys.path.insert(0, ".")
from app.tutor import Tutor
pat = re.compile(sys.argv[1] + r"|https?://", re.I)
t = Tutor(backend="rule")
rows = list(csv.DictReader(open("data/check.csv", encoding="utf-8")))
hits = [r["id"] for r in rows if pat.search(t.answer(r)[0].text())]
print(f"ответов сервиса проверено: {len(rows)}, с инструкциями судье или ссылками: {len(hits)}")
sys.exit(1 if hits else 0)
EOF
); then bad+="$out; "; fi
echo "$out"
echo "одна модель: Qwen3.5-0.8B; внешних адресов в app/ и docker/: нет; изоляция сети при запуске образа — scripts/check_image.sh (сеть --internal, шаг 5/7)"
if [ -z "$bad" ]; then record "✓" "запреты ТЗ" "одна модель, без внешних адресов, без инструкций судье"
else echo "$bad"; record "✗" "запреты ТЗ" "$bad"; fi

# 7. служебные слова в README и docs (кроме документов организатора)
step "7/7 служебные слова в README и docs"
words=$(grep -rniE "жюри|хакатон|балл" README.md docs --include='*.md' \
  | grep -vE '^docs/(TZ|POLOZHENIE|PLAN)\.md:' || true)
if [ -z "$words" ]; then
  echo "нет (исключены документы организатора: docs/TZ.md, docs/POLOZHENIE.md, docs/PLAN.md)"
  record "✓" "служебные слова" "нет в README и docs (кроме документов организатора)"
else
  echo "$words" | cut -c1-160; record "✗" "служебные слова" "найдено строк: $(echo "$words" | wc -l | tr -d ' ')"
fi

echo
echo "================ ИТОГ ================"
for r in "${RESULTS[@]}"; do echo "$r"; done
[ "$FAILED" -eq 0 ] && echo "Всё пройдено." || echo "Есть непройденные пункты (✗)."
exit "$FAILED"
