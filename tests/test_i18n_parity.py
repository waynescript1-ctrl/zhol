"""Паритет ru/kk во всех словарях интерфейса web/*.js и покрытие data-i18n в web/*.html.

JS разбирается через node: токенайзер находит пары `ru: {...}` / `kk: {...}` с общим
родителем (строки, комментарии и шаблоны учитываются), каждая пара вычисляется в vm.
Значения-функции (шаблоны фраз) сравниваются по плейсхолдерам их исходного текста.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from _node import run_node

WEB = Path(__file__).resolve().parent.parent / "web"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node не найден")

NODE_SCRIPT = r"""
const fs = require('fs'), vm = require('vm');
function pairs(src) {
  const out = []; const stack = [{ id: 0, kids: {} }]; let nid = 1, i = 0, line = 1;
  const n = src.length;
  let lastIdent = '', lastSig = '';
  while (i < n) {
    const c = src[i];
    if (c === '\n') { line++; i++; continue; }
    if (c === '/' && src[i + 1] === '/') { while (i < n && src[i] !== '\n') i++; continue; }
    if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); for (let k = i; k < e; k++) if (src[k] === '\n') line++; i = e + 2; continue; }
    if (c === '"' || c === "'") { i++; while (i < n && src[i] !== c) { if (src[i] === '\\') i++; i++; } i++; lastSig = 's'; continue; }
    if (c === '`') { i++; let d = 0; while (i < n) { if (src[i] === '\\') { i += 2; continue; } if (src[i] === '\n') line++; if (src[i] === '`' && d === 0) break; if (src[i] === '$' && src[i + 1] === '{') { d++; i += 2; continue; } if (src[i] === '}' && d > 0) d--; i++; } i++; lastSig = 's'; continue; }
    if (c === '/' && /[=(,:;!&|?{}\[]/.test(lastSig || ';')) { // regex literal
      i++; let cls = false; while (i < n && (src[i] !== '/' || cls)) { if (src[i] === '\\') i++; else if (src[i] === '[') cls = true; else if (src[i] === ']') cls = false; i++; } i++; lastSig = 's'; continue; }
    if (/[A-Za-z_$]/.test(c)) { let j = i; while (j < n && /[\w$]/.test(src[j])) j++; lastIdent = src.slice(i, j); lastSig = 'i'; i = j;
      if ((lastIdent === 'ru' || lastIdent === 'kk')) { const m = /^\s*:\s*\{/.exec(src.slice(j, j + 40)); if (m) { const start = j + m[0].length - 1; pending = { lang: lastIdent, start, line }; } }
      continue; }
    if (c === '{') { const fr = { id: nid++, start: i, pending: typeof pending !== 'undefined' && pending && pending.start === i ? pending : null }; stack.push(fr); lastSig = '{'; i++; continue; }
    if (c === '}') { const fr = stack.pop(); if (fr.pending) { const parent = stack[stack.length - 1]; (parent.kids[fr.pending.lang] = parent.kids[fr.pending.lang] || []).push({ text: src.slice(fr.start, i + 1), line: fr.pending.line }); } lastSig = '}'; i++;
      if (stack.length === 0) stack.push({ id: 0, kids: {} }); continue; }
    if (!/\s/.test(c)) lastSig = c; i++;
  }
  return stack;
}
var pending;
function collect(src) {
  // повторяем обход, но собираем пары на закрытии родителя
  const res = []; const stack = [{ kids: {} }]; let i = 0, line = 1; const n = src.length; let lastSig = ''; let pend = null;
  const flush = (fr) => { const k = fr.kids; if (k.ru && k.kk) for (let a = 0; a < Math.max(k.ru.length, k.kk.length); a++) res.push({ ru: k.ru[a], kk: k.kk[a] }); else if (k.ru || k.kk) res.push({ ru: (k.ru || [])[0], kk: (k.kk || [])[0], lonely: true }); };
  while (i < n) {
    const c = src[i];
    if (c === '\n') { line++; i++; continue; }
    if (c === '/' && src[i + 1] === '/') { while (i < n && src[i] !== '\n') i++; continue; }
    if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); for (let k = i; k < e; k++) if (src[k] === '\n') line++; i = e + 2; continue; }
    if (c === '"' || c === "'") { i++; while (i < n && src[i] !== c) { if (src[i] === '\\') i++; i++; } i++; lastSig = 's'; continue; }
    if (c === '`') { i++; let d = 0; while (i < n) { if (src[i] === '\\') { i += 2; continue; } if (src[i] === '\n') line++; if (src[i] === '`' && d === 0) break; if (src[i] === '$' && src[i + 1] === '{') { d++; i += 2; continue; } if (src[i] === '}' && d > 0) d--; i++; } i++; lastSig = 's'; continue; }
    if (c === '/' && /[=(,:;!&|?{}\[]/.test(lastSig || ';')) { i++; let cls = false; while (i < n && (src[i] !== '/' || cls)) { if (src[i] === '\\') i++; else if (src[i] === '[') cls = true; else if (src[i] === ']') cls = false; i++; } i++; lastSig = 's'; continue; }
    if (/[A-Za-z_$]/.test(c)) { let j = i; while (j < n && /[\w$]/.test(src[j])) j++; const id = src.slice(i, j); i = j; lastSig = 'i';
      if (id === 'ru' || id === 'kk') { const m = /^\s*:\s*\{/.exec(src.slice(j, j + 40)); if (m) pend = { lang: id, at: j + m[0].length - 1, line }; } continue; }
    if (c === '{') { stack.push({ kids: {}, start: i, pend: pend && pend.at === i ? pend : null }); lastSig = '{'; i++; continue; }
    if (c === '}') { const fr = stack.pop(); const parent = stack[stack.length - 1]; if (fr.pend && parent) (parent.kids[fr.pend.lang] = parent.kids[fr.pend.lang] || []).push({ text: src.slice(fr.start, i + 1), line: fr.pend.line }); flush(fr); lastSig = '}'; i++; if (!stack.length) stack.push({ kids: {} }); continue; }
    if (!/\s/.test(c)) lastSig = c; i++;
  }
  flush(stack[0]);
  return res;
}
const files = process.argv.slice(2);
const out = [];
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  collect(src).forEach((p, idx) => {
    const rec = { file: f.split(/[\\/]/).pop(), idx };
    for (const l of ['ru', 'kk']) {
      const o = p[l]; if (!o) { rec[l] = null; continue; }
      rec['line_' + l] = o.line;
      try { const v = vm.runInNewContext('(' + o.text + ')', {}, { timeout: 500 });
        const flat = {};
        (function walk(x, pre) { for (const k of Object.keys(x)) { const v2 = x[k], key = pre ? pre + '.' + k : k;
          if (typeof v2 === 'function') flat[key] = { fn: v2.toString() };
          else if (Array.isArray(v2)) v2.forEach((e, q) => { flat[key + '[' + q + ']'] = typeof e === 'object' && e ? JSON.stringify(e) : String(e); });
          else if (v2 && typeof v2 === 'object') walk(v2, key);
          else flat[key] = typeof v2 === 'string' ? v2 : { raw: String(v2) }; } })(v, '');
        rec[l] = flat;
      } catch (e) { rec[l] = null; rec['err_' + l] = String(e).slice(0, 120); }
    }
    out.push(rec);
  });
}
process.stdout.write(JSON.stringify(out));
"""

JS_FILES = sorted(p for p in WEB.glob("*.js") if p.name not in {"sw.js"})

# Файлы, которые парсятся, но где ru/kk — не словарь интерфейса (или словарь неполный по замыслу)
_cache = {}


def dictionaries():
    if "d" not in _cache:
        r = run_node("node", NODE_SCRIPT, JS_FILES)
        assert r.returncode == 0, r.stderr
        _cache["d"] = json.loads(r.stdout)
    return _cache["d"]


def label(rec):
    return f'{rec["file"]}:{rec.get("line_ru") or rec.get("line_kk")}'


PH = re.compile(r"\$\{[^}]*\}|\{[A-Za-z_][\w]*\}|%[sdif]|%\d\$s|\{\d+\}")


def text_of(v):
    return v["fn"] if isinstance(v, dict) and "fn" in v else (v if isinstance(v, str) else None)


# Грамматические плейсхолдеры: есть только в одном языке (русское склонение слова по числу,
# казахские окончания после числа), поэтому в сверку не входят.
LANG_SPECIFIC_PH = {"{w}", "{wk}", "{wn}", "{abl}", "{part}"}


def placeholders(s):
    return sorted(m for m in (re.sub(r"\s+", "", x) for x in PH.findall(s)) if m not in LANG_SPECIFIC_PH)


# Строки, которые одинаковы в ru и kk по смыслу: (файл, ключ) -> причина.
# Совпадают потому, что слово общее для обоих языков (заимствование или международное обозначение).
SAME_OK_KEYS = {
    "modeSocrates", "socrates",                              # режим «С вопросами» (ключ socrates)
    "minUnit", "sec",                                         # единицы «мин», «с»
    "math", "physics", "chemistry", "informatics",            # названия предметов (live.js, phrases.js subjects.*)
    "s_math", "s_physics", "s_chemistry", "s_informatics",    # то же в кабинете учителя
    "journal_eyebrow", "nav_journal",                         # «Журнал» — то же слово в kk
    "offline", "pending", "backend", "backend_other", "time_ok",  # «ОФЛАЙН» в live.js; технические подписи: «сервер: …», «бэкенд: », «{ms} мс»
    "diagnosis",                                              # колонка «Диагноз» отчёта CSV (как LABELS в app/classroom.py)
}
# Строки только из чисел, латиницы («JSON», «QR», «CSV»), знаков и «Жол» тоже допустимы.
SAME_OK_RE = re.compile(r"^[\W\d_]*([A-Za-z0-9.\-+/ ]+|Жол)?[\W\d_]*$")  # только числа/латиница/«Жол»/знаки

# Пары, где ru/kk — не словарь интерфейса (структура данных): их пропускаем целиком.
SKIP_PAIRS = set()


def real_pairs():
    return [r for r in dictionaries() if (r["file"], r["idx"]) not in SKIP_PAIRS]


def test_dictionaries_found():
    files = {r["file"] for r in dictionaries()}
    for need in ("phrases.js", "teacher.js", "practice.js", "ready.js", "class.js", "tour.js"):
        assert need in files, f"словарь не найден в {need}"


def test_all_pairs_parse_and_have_both_languages():
    bad = []
    for r in real_pairs():
        if r["ru"] is None or r["kk"] is None:
            bad.append(f'{label(r)}: нет пары или не разобрана ({r.get("err_ru") or r.get("err_kk") or "одна сторона отсутствует"})')
    assert not bad, "\n".join(bad)


def test_key_sets_match():
    bad = []
    for r in real_pairs():
        if r["ru"] is None or r["kk"] is None:
            continue
        a, b = set(r["ru"]), set(r["kk"])
        if a != b:
            bad.append(f'{label(r)}: только ru {sorted(a - b)}; только kk {sorted(b - a)}')
    assert not bad, "\n".join(bad)


def test_placeholders_match():
    bad = []
    for r in real_pairs():
        if r["ru"] is None or r["kk"] is None:
            continue
        for k in set(r["ru"]) & set(r["kk"]):
            a, b = text_of(r["ru"][k]), text_of(r["kk"][k])
            if a is None or b is None:
                continue
            pa, pb = placeholders(a), placeholders(b)
            if isinstance(r["ru"][k], dict) and "fn" in r["ru"][k]:
                continue  # функции: аргументы и тело различаются по языку, сверяем только строки
            if pa != pb:
                bad.append(f'{label(r)} [{k}]: ru {pa} != kk {pb}')
    assert not bad, "\n".join(bad)


# Намеренно пустые строки: в kk у названий тонов нет русской «расшифровки» рядом с «Дос»/«Ұстаз».
EMPTY_OK = {("kk", "toneDosTr"), ("kk", "toneUstazTr")}


def test_no_empty_strings():
    bad = []
    for r in real_pairs():
        for lang in ("ru", "kk"):
            for k, v in (r[lang] or {}).items():
                if isinstance(v, str) and not v.strip() and (lang, k) not in EMPTY_OK:
                    bad.append(f'{label(r)} {lang}.{k}')
    assert not bad, "\n".join(bad)


def test_kk_differs_from_ru():
    bad = []
    for r in real_pairs():
        if r["ru"] is None or r["kk"] is None:
            continue
        for k in set(r["ru"]) & set(r["kk"]):
            a, b = r["ru"][k], r["kk"][k]
            if isinstance(a, str) and a == b and a.strip():
                if k.split(".")[-1] in SAME_OK_KEYS or SAME_OK_RE.match(a):
                    continue
                bad.append(f'{label(r)} [{k}]: {a!r}')
    assert not bad, "kk совпадает с ru:\n" + "\n".join(bad)


HTML_DICTS = {
    # страница -> файлы, чьи словари покрывают её data-i18n
    "index.html": ["phrases.js"],
    "teacher.html": ["teacher.js"],
    "practice.html": ["practice.js"],
    "ready.html": ["ready.js"],
}


def _flat_keys(files, lang):
    keys = set()
    for r in dictionaries():
        if r["file"] in files and r[lang]:
            keys |= set(r[lang])
    return keys


@pytest.mark.parametrize("page", sorted(HTML_DICTS))
def test_data_i18n_keys_in_dictionary(page):
    html = (WEB / page).read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-aria|-ph)?="([\w.]+)"', html))
    for lang in ("ru", "kk"):
        have = _flat_keys(HTML_DICTS[page], lang)
        missing = sorted(used - have)
        assert not missing, f"{page}: ключей нет в {lang}: {missing}"
