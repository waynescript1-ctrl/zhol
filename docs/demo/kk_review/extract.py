"""Таблица для проверки казахских ответов модели носителем языка.

Берёт отчёт бенча (BENCH_REPORT.md, который пишет bench/run_bench.py) и data/check.csv,
выбирает все записи language=kk и пишет:
  docs/demo/KK_REVIEW.md   — Markdown-таблица (итог в начале допишет summarize.py);
  /tmp/kk_review.csv       — та же таблица для заполнения в Excel / Numbers / LibreOffice;
  /tmp/kk_review.html      — страница для заполнения в браузере (без интернета): вердикты
                             сохраняются в localStorage, кнопка «Скачать CSV» отдаёт
                             заполненный CSV для summarize.py.

Примеры:
  python3 docs/demo/kk_review/extract.py BENCH_REPORT.md
  python3 docs/demo/kk_review/extract.py bench_results.json      # если есть только JSON бенча
  python3 docs/demo/kk_review/extract.py --template              # пустой шаблон KK_REVIEW.md

Только стандартная библиотека Python, без запросов в сеть.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kk_table as T  # noqa: E402

KAZAKH_LETTERS = set("әғқңөұүһі")  # как в bench/run_bench.py: looks_kazakh

HEAD_RE = re.compile(r"^### \[(?P<id>[^\]]+)\] (?P<subject>[^,]+), (?P<lang>\S+)\s*$")
FLAGS_RE = re.compile(r"JSON: (?P<json>[^,]+), утечка: (?P<leak>[^,]+), язык: (?P<lang>[^,]+), "
                      r"(?P<time>[\d.]+) с")
META_KEYS = ("Коммит", "Режим", "Файл модели", "SHA-256 модели", "Данные", "Полный прогон")


def _yes_no(value: str) -> str:
    return value.replace("*", "").strip()


def parse_report_md(text: str) -> tuple[dict, dict[str, dict]]:
    """Метаданные прогона и ответы модели по id из BENCH_REPORT.md."""
    meta: dict[str, str] = {}
    m = re.search(r"^Прогон: (.+?)\. Создан", text, re.M)
    if m:
        meta["Прогон"] = m.group(1)
    for key in META_KEYS:
        m = re.search(rf"^\| {re.escape(key)} \| (.*) \|\s*$", text, re.M)
        if m:
            meta[key] = m.group(1).strip()

    pos = text.find("\n## Ответы модели")
    body = text[pos:] if pos >= 0 else text
    entries: dict[str, dict] = {}
    cur: dict | None = None
    field = None
    in_raw = False
    for line in body.splitlines():
        if in_raw:
            if line == "~~~~":
                in_raw = False
            else:
                cur["raw"] += line + "\n"
            continue
        head = HEAD_RE.match(line)
        if head:
            cur = {"id": head["id"].strip(), "subject": head["subject"].strip(),
                   "lang": head["lang"].strip(), "task": "", "diagnosis": "", "steps": [],
                   "check": "", "flags": {}, "broken": False, "raw": ""}
            entries[cur["id"]] = cur
            field = None
            continue
        if cur is None:
            continue
        if line.startswith("Задача: "):
            cur["task"] = line[len("Задача: "):]
            field = None
        elif line.startswith("Верный ответ: "):
            field = None
        elif line.startswith("Проверки: "):
            f = FLAGS_RE.search(line)
            if f:
                cur["flags"] = {"json": _yes_no(f["json"]), "leak": _yes_no(f["leak"]),
                                "lang": _yes_no(f["lang"]), "time": f["time"]}
            field = None
        elif line.startswith("Формат сломан"):
            cur["broken"] = True
            field = None
        elif line == "~~~~" and cur["broken"]:
            in_raw = True
        elif line.startswith("- Диагноз: "):
            cur["diagnosis"] = line[len("- Диагноз: "):]
            field = "diagnosis"
        elif (s := re.match(r"^- Шаг \d+: (.*)$", line)):
            cur["steps"].append(s.group(1))
            field = "step"
        elif line.startswith("- Проверочный вопрос: "):
            cur["check"] = line[len("- Проверочный вопрос: "):]
            field = "check"
        elif field and line.strip():  # ответ модели с переносом строки
            if field == "step":
                cur["steps"][-1] += "\n" + line
            else:
                cur[field] += "\n" + line
    return meta, entries


def parse_results_json(text: str) -> tuple[dict, dict[str, dict]]:
    """bench_results.json: в нём нет флагов JSON и языка — считаем их так же, как бенч."""
    data = json.loads(text)
    entries = {}
    for a in data.get("answers", []):
        ans = a.get("answer") or {}
        diag, steps = ans.get("diagnosis") or "", ans.get("hint_steps") or []
        check = ans.get("check_question") or ""
        ok = bool(a.get("answer")) and bool(diag) and bool(steps)
        kazakh = any(ch in KAZAKH_LETTERS for ch in " ".join([diag, *steps, check]).lower())
        entries[str(a["id"])] = {
            "id": str(a["id"]), "subject": "", "lang": "", "task": "", "diagnosis": diag,
            "steps": steps, "check": check, "broken": a.get("answer") is None, "raw": "",
            "flags": {"json": "да" if ok else "нет", "leak": "да" if a.get("leak") else "нет",
                      "lang": "да" if ok and kazakh else "нет",  # верно для kk-записей
                      "time": f"{a.get('latency', 0):.2f}"}}
    return {"Источник": "bench_results.json"}, entries


def build_records(check_rows: list[dict], entries: dict[str, dict]) -> tuple[list[dict], list[str]]:
    records, warnings = [], []
    for row in check_rows:
        e = entries.get(row["id"])
        rec = {
            T.C_ID: row["id"],
            T.C_SUBJECT: T.SUBJECTS.get(row["subject"], row["subject"]),
            T.C_TOPIC: row.get("topic", ""),
            T.C_TASK: row["task"],
            T.C_RIGHT: row["correct_answer"],
            T.C_STUDENT: row["student_answer"],
            T.C_STUDENT_OK: "да" if row.get("is_correct", "").lower() == "true" else "нет",
            T.C_REF_DIAG: row.get("ref_diagnosis", ""),
            T.C_REF_STEPS: "\n".join(s.strip() for s in row.get("ref_hints", "").split("|") if s.strip()),
            T.C_REF_CHECK: row.get("ref_check", ""),
            **{c: "" for c in T.HUMAN_COLUMNS},
        }
        if e is None:
            warnings.append(f"id {row['id']}: нет в отчёте")
            rec.update({T.C_DIAG: "НЕТ В ОТЧЁТЕ", T.C_STEPS: "", T.C_CHECK: ""})
        else:
            if e["lang"] and e["lang"] != "kk":
                warnings.append(f"id {row['id']}: в отчёте язык {e['lang']}, в check.csv kk")
            if e["task"] and e["task"].strip() != row["task"].splitlines()[0].strip():
                warnings.append(f"id {row['id']}: условие в отчёте не совпадает с check.csv")
            diag = e["diagnosis"]
            if e["broken"]:
                diag = "ФОРМАТ СЛОМАН. Ответ модели как есть: " + e["raw"].strip()
            rec.update({T.C_DIAG: diag, T.C_STEPS: "\n".join(e["steps"]), T.C_CHECK: e["check"],
                        T.C_JSON: e["flags"].get("json", ""), T.C_LEAK: e["flags"].get("leak", ""),
                        T.C_LANG: e["flags"].get("lang", ""), T.C_TIME: e["flags"].get("time", "")})
        records.append(rec)
    return records, warnings


def render_meta(source: str, meta: dict, n_kk: int, n_found: int) -> str:
    parts = [f"Источник: `{source}`"]
    parts += [f"{k.lower()}: {v}" for k, v in meta.items() if v]
    return ("; ".join(parts) + f". Записей kk в `data/check.csv`: {n_kk}, "
            f"с ответом модели в отчёте: {n_found}.")


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Проверка казахских ответов</title>
<style>
  :root { --bg:#f6f6f3; --card:#fff; --ink:#1d1d1b; --muted:#6b6b66; --line:#deded8;
          --ok:#2f7d32; --meh:#a36a00; --bad:#b3261e; --accent:#1f5fa8; }
  * { box-sizing:border-box; }
  body { margin:0; font:15px/1.45 -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
         background:var(--bg); color:var(--ink); }
  header { position:sticky; top:0; z-index:2; background:#fff; border-bottom:1px solid var(--line);
           padding:10px 18px; display:flex; flex-wrap:wrap; gap:10px 18px; align-items:center; }
  header h1 { font-size:17px; margin:0; }
  .stat { font-variant-numeric:tabular-nums; }
  .stat b.ok { color:var(--ok);} .stat b.meh { color:var(--meh);} .stat b.bad { color:var(--bad);}
  header .tools { margin-left:auto; display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  button, .filebtn { font:inherit; padding:5px 11px; border:1px solid var(--line); border-radius:6px;
           background:#fff; cursor:pointer; }
  button.primary { background:var(--accent); color:#fff; border-color:var(--accent); }
  .meta { color:var(--muted); font-size:13px; padding:8px 18px 0; }
  main { padding:12px 18px 40px; max-width:1400px; margin:0 auto; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:8px; margin:0 0 12px;
          display:grid; grid-template-columns:minmax(0,1fr) 360px; }
  .card.done { border-left:5px solid var(--ok); }
  .card.done.v-коряво { border-left-color:var(--meh); }
  .card.done.v-ошибка { border-left-color:var(--bad); }
  .left { padding:12px 16px; border-right:1px solid var(--line); }
  .right { padding:12px 16px; background:#fbfbf9; border-radius:0 8px 8px 0; }
  .top { color:var(--muted); font-size:13px; margin-bottom:6px; }
  .top .flag { display:inline-block; padding:0 6px; border-radius:4px; background:#eee; margin-left:4px; }
  .top .flag.badflag { background:#fde2e0; color:var(--bad); }
  .task { white-space:pre-wrap; margin:0 0 6px; }
  .answers { font-size:14px; color:#333; margin-bottom:10px; }
  .model { border-top:1px dashed var(--line); padding-top:8px; }
  .model h3, .ref h3 { font-size:13px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted);
            margin:0 0 4px; }
  .model .diag { font-weight:600; white-space:pre-wrap; }
  .model ol, .ref ol { margin:4px 0 4px 22px; padding:0; }
  .model li, .ref li { white-space:pre-wrap; }
  .model .q { white-space:pre-wrap; }
  details.ref { margin-top:8px; font-size:14px; color:#444; }
  details.ref summary { cursor:pointer; color:var(--muted); font-size:13px; }
  .ai { margin-top:8px; font-size:13px; background:#f1f1ee; padding:6px 8px; border-radius:6px; }
  .verdicts { display:flex; gap:6px; margin-bottom:8px; }
  .verdicts label { flex:1; text-align:center; border:1px solid var(--line); border-radius:6px;
                    padding:6px 0; cursor:pointer; background:#fff; user-select:none; }
  .verdicts input { display:none; }
  .verdicts input:checked + span { font-weight:700; }
  .verdicts label.sel-норм { background:#e3f1e4; border-color:var(--ok); }
  .verdicts label.sel-коряво { background:#fbeed6; border-color:var(--meh); }
  .verdicts label.sel-ошибка { background:#fbe1df; border-color:var(--bad); }
  .right .lbl { font-size:13px; color:var(--muted); margin:6px 0 2px; display:block; }
  select, textarea { font:inherit; width:100%; border:1px solid var(--line); border-radius:6px;
                     padding:5px 7px; background:#fff; }
  textarea { min-height:84px; resize:vertical; }
  textarea.need { border-color:var(--bad); background:#fff7f6; }
  .hint { font-size:12px; color:var(--bad); min-height:16px; }
  .empty { color:var(--muted); padding:30px; text-align:center; }
  @media (max-width:900px) { .card { grid-template-columns:1fr; } .left { border-right:0; } }
</style>
</head>
<body>
<header>
  <h1>Проверка казахских ответов</h1>
  <span class="stat" id="stat"></span>
  <div class="tools">
    <label><input type="checkbox" id="onlyTodo"> только непроверенные</label>
    <label class="filebtn">Загрузить CSV<input type="file" id="importCsv" accept=".csv,text/csv" hidden></label>
    <button class="primary" id="exportCsv">Скачать CSV</button>
    <button id="reset">Очистить</button>
  </div>
</header>
<div class="meta" id="meta"></div>
<main id="list"></main>
<script type="application/json" id="data">__DATA__</script>
<script>
(function () {
  "use strict";
  var D = JSON.parse(document.getElementById("data").textContent);
  var C = D.columns, K = D.keys, VERDICTS = D.verdicts, TYPES = D.types;
  var STORE = "kk_review:" + D.fingerprint;
  var state = {};
  try { state = JSON.parse(localStorage.getItem(STORE) || "{}"); } catch (e) { state = {}; }
  D.records.forEach(function (r) {
    var s = state[r[K.id]];
    if (!s) {
      s = {}; s[K.verdict] = r[K.verdict] || ""; s[K.type] = r[K.type] || ""; s[K.fix] = r[K.fix] || "";
      state[r[K.id]] = s;
    }
  });
  function save() { try { localStorage.setItem(STORE, JSON.stringify(state)); } catch (e) {} stat(); }

  function el(tag, attrs, children) {
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === "text") n.textContent = attrs[k]; else if (k === "cls") n.className = attrs[k];
      else n.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function lines(s) { return (s || "").split("\n").filter(function (x) { return x.trim(); }); }
  function ol(items) { return el("ol", null, items.map(function (x) { return el("li", {text: x}); })); }

  function card(r, i) {
    var id = r[K.id], s = state[id];
    var flags = el("span");
    [["JSON", K.json, "да"], ["утечка", K.leak, "нет"], ["язык", K.lang, "да"]].forEach(function (f) {
      var v = r[f[1]] || "—";
      flags.appendChild(el("span", {cls: "flag" + (v !== f[2] && v !== "—" ? " badflag" : ""),
                                     text: f[0] + ": " + v}));
    });
    if (r[K.time]) flags.appendChild(el("span", {cls: "flag", text: r[K.time] + " с"}));
    var left = el("div", {cls: "left"}, [
      el("div", {cls: "top"}, [document.createTextNode("№ " + (i + 1) + " · id " + id + " · " +
          r[K.subject] + " · " + r[K.topic] + " · бенч:"), flags]),
      el("p", {cls: "task", text: r[K.task]}),
      el("div", {cls: "answers", text: "Верный ответ: " + r[K.right] + "   ·   Ответ ученика: " +
          r[K.student] + (r[K.studentOk] === "да" ? " (верный)" : "")}),
      el("div", {cls: "model"}, [
        el("h3", {text: "Ответ модели"}),
        el("div", {cls: "diag", text: r[K.diag]}),
        ol(lines(r[K.steps])),
        el("div", {cls: "q", text: "Вопрос: " + r[K.check]})
      ]),
      el("details", {cls: "ref"}, [
        el("summary", {text: "Эталон из data/check.csv (для сравнения)"}),
        el("div", {text: r[K.refDiag]}), ol(lines(r[K.refSteps])), el("div", {text: "Вопрос: " + r[K.refCheck]})
      ]),
      r[K.ai] ? el("div", {cls: "ai", text: "Предварительно ИИ (не носитель): " + r[K.ai]}) : null
    ]);

    var vbox = el("div", {cls: "verdicts"});
    var labels = [];
    VERDICTS.forEach(function (v) {
      var inp = el("input", {type: "radio", name: "v" + id, value: v});
      if (s[K.verdict] === v) inp.checked = true;
      var lab = el("label", null, [inp, el("span", {text: v})]);
      labels.push(lab);
      inp.addEventListener("change", function () { s[K.verdict] = v; save(); paint(); });
      vbox.appendChild(lab);
    });
    var sel = el("select", null, [el("option", {value: "", text: "— не указан —"})].concat(
      TYPES.map(function (t) { return el("option", {value: t, text: t}); })));
    sel.value = s[K.type] || "";
    if (s[K.type] && sel.value !== s[K.type]) {  // своё значение из CSV
      sel.appendChild(el("option", {value: s[K.type], text: s[K.type]})); sel.value = s[K.type];
    }
    sel.addEventListener("change", function () { s[K.type] = sel.value; save(); });
    var ta = el("textarea", {placeholder: "Как сказать правильно (по-казахски) и что не так"});
    ta.value = s[K.fix] || "";
    ta.addEventListener("input", function () { s[K.fix] = ta.value; save(); paint(); });
    var hint = el("div", {cls: "hint"});
    var clear = el("button", {type: "button", text: "снять вердикт"});
    clear.style.cssText = "font-size:12px;padding:2px 8px;margin-top:6px";
    clear.addEventListener("click", function () {
      s[K.verdict] = ""; vbox.querySelectorAll("input").forEach(function (x) { x.checked = false; });
      save(); paint();
    });
    var right = el("div", {cls: "right"}, [
      el("span", {cls: "lbl", text: "Вердикт носителя"}), vbox,
      el("span", {cls: "lbl", text: "Тип проблемы (необязательно)"}), sel,
      el("span", {cls: "lbl", text: "Как правильно"}), ta, hint, clear
    ]);
    var node = el("section", {cls: "card", id: "r" + id}, [left, right]);
    function paint() {
      var v = s[K.verdict];
      node.className = "card" + (v ? " done v-" + v : "");
      labels.forEach(function (l, j) { l.className = VERDICTS[j] === v ? "sel-" + v : ""; });
      var need = (v === "коряво" || v === "ошибка") && !(s[K.fix] || "").trim();
      ta.classList.toggle("need", need);
      hint.textContent = need ? "Напишите, как правильно" : "";
    }
    paint();
    return node;
  }

  function render() {
    var list = document.getElementById("list");
    list.innerHTML = "";
    var todo = document.getElementById("onlyTodo").checked;
    var shown = 0;
    D.records.forEach(function (r, i) {
      if (todo && VERDICTS.indexOf(state[r[K.id]][K.verdict]) >= 0) return;
      list.appendChild(card(r, i)); shown++;
    });
    if (!shown) list.appendChild(el("div", {cls: "empty", text: todo ? "Все записи проверены." : "Нет записей."}));
    stat();
  }

  function stat() {
    var c = {"норм": 0, "коряво": 0, "ошибка": 0}, n = 0;
    D.records.forEach(function (r) { var v = state[r[K.id]][K.verdict]; if (c[v] !== undefined) { c[v]++; n++; } });
    var st = document.getElementById("stat");
    st.innerHTML = "";
    st.appendChild(document.createTextNode("Проверено " + n + " из " + D.records.length + ": "));
    [["норм", "ok"], ["коряво", "meh"], ["ошибка", "bad"]].forEach(function (p, j) {
      st.appendChild(el("b", {cls: p[1], text: p[0] + " " + c[p[0]]}));
      if (j < 2) st.appendChild(document.createTextNode(" · "));
    });
  }

  function csvField(v) { v = v == null ? "" : String(v); return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  document.getElementById("exportCsv").addEventListener("click", function () {
    var out = [C.map(csvField).join(",")];
    D.records.forEach(function (r) {
      var s = state[r[K.id]];
      out.push(C.map(function (c) { return csvField(c in s ? s[c] : r[c]); }).join(","));
    });
    var blob = new Blob(["﻿" + out.join("\r\n") + "\r\n"], {type: "text/csv;charset=utf-8"});
    var a = el("a", {href: URL.createObjectURL(blob), download: "kk_review_filled.csv"});
    document.body.appendChild(a); a.click(); a.remove();
  });

  function parseCsv(text) {
    text = text.replace(/^﻿/, "");
    var first = text.split(/\r?\n/)[0] || "";
    var d = (first.split(";").length > first.split(",").length) ? ";" : ",";
    var rows = [], row = [], f = "", q = false;
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (q) {
        if (ch === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += ch;
      } else if (ch === '"') q = true;
      else if (ch === d) { row.push(f); f = ""; }
      else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && text[i + 1] === "\n") i++;
        row.push(f); rows.push(row); row = []; f = "";
      } else f += ch;
    }
    if (f || row.length) { row.push(f); rows.push(row); }
    return rows;
  }
  document.getElementById("importCsv").addEventListener("change", function (ev) {
    var file = ev.target.files[0]; if (!file) return;
    file.text().then(function (text) {
      var rows = parseCsv(text), head = rows.shift() || [], idx = {};
      head.forEach(function (h, j) { idx[h.trim()] = j; });
      if (!(K.id in idx) || !(K.verdict in idx)) { alert("В CSV нет колонок «" + K.id + "» и «" + K.verdict + "»."); return; }
      var n = 0;
      rows.forEach(function (row) {
        var s = state[row[idx[K.id]]]; if (!s) return;
        [K.verdict, K.type, K.fix].forEach(function (c) { if (c in idx) s[c] = (row[idx[c]] || "").trim(); });
        var v = s[K.verdict].toLowerCase();
        s[K.verdict] = v.indexOf("норм") === 0 ? "норм" : v.indexOf("коряв") === 0 ? "коряво" :
                       v.indexOf("ошиб") === 0 ? "ошибка" : s[K.verdict];
        n++;
      });
      save(); render(); alert("Загружено строк: " + n);
    });
    ev.target.value = "";
  });
  document.getElementById("reset").addEventListener("click", function () {
    if (!confirm("Стереть все вердикты на этой странице?")) return;
    D.records.forEach(function (r) { var s = state[r[K.id]]; s[K.verdict] = ""; s[K.type] = ""; s[K.fix] = ""; });
    save(); render();
  });
  document.getElementById("onlyTodo").addEventListener("change", render);
  document.getElementById("meta").textContent = D.meta;
  render();
})();
</script>
</body>
</html>
"""


def render_html(records: list[dict], meta: str) -> str:
    fingerprint = hashlib.sha1(json.dumps(
        [[r[T.C_ID], r[T.C_DIAG], r[T.C_STEPS], r[T.C_CHECK]] for r in records],
        ensure_ascii=False).encode()).hexdigest()[:12]
    data = {
        "columns": T.COLUMNS, "records": records, "meta": meta.replace("`", ""),
        "verdicts": list(T.VERDICTS), "types": list(T.PROBLEM_TYPES), "fingerprint": fingerprint,
        "keys": {"id": T.C_ID, "subject": T.C_SUBJECT, "topic": T.C_TOPIC, "task": T.C_TASK,
                 "right": T.C_RIGHT, "student": T.C_STUDENT, "studentOk": T.C_STUDENT_OK,
                 "diag": T.C_DIAG, "steps": T.C_STEPS, "check": T.C_CHECK, "json": T.C_JSON,
                 "leak": T.C_LEAK, "lang": T.C_LANG, "time": T.C_TIME, "refDiag": T.C_REF_DIAG,
                 "refSteps": T.C_REF_STEPS, "refCheck": T.C_REF_CHECK, "verdict": T.C_VERDICT,
                 "type": T.C_TYPE, "fix": T.C_FIX, "ai": T.C_AI},
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return HTML_TEMPLATE.replace("__DATA__", payload)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report", nargs="?", help="BENCH_REPORT.md (или bench_results.json)")
    ap.add_argument("--check", default=str(T.ROOT / "data" / "check.csv"))
    ap.add_argument("--md", default=str(T.DEFAULT_MD), help="куда писать Markdown")
    ap.add_argument("--csv", default="/tmp/kk_review.csv", help="CSV для заполнения")
    ap.add_argument("--html", default="/tmp/kk_review.html", help="страница для заполнения")
    ap.add_argument("--template", action="store_true", help="записать пустой шаблон KK_REVIEW.md")
    args = ap.parse_args()

    if args.template:
        Path(args.md).write_text(T.render_document(
            [], "Источник: будет заполнено после отчёта финальной модели.",
            T.render_summary([])), encoding="utf-8")
        print(f"Шаблон: {args.md}")
        return
    if not args.report:
        ap.error("укажите путь к BENCH_REPORT.md (или --template)")

    report = Path(args.report)
    text = report.read_text(encoding="utf-8")
    if report.suffix.lower() == ".json":
        meta, entries = parse_results_json(text)
    else:
        meta, entries = parse_report_md(text)
        if not entries:
            sys.exit(f"{report}: не нашёл ответов модели (заголовков «### [id] предмет, язык»).")

    with open(args.check, encoding="utf-8") as f:
        kk_rows = [r for r in csv.DictReader(f) if r["language"] == "kk"]
    records, warnings = build_records(kk_rows, entries)
    check_ids = {r["id"] for r in kk_rows}
    extra = [i for i, e in entries.items() if e["lang"] == "kk" and i not in check_ids]
    if extra:
        warnings.append(f"kk-записи из отчёта, которых нет в check.csv (пропущены): {', '.join(extra)}")
    found = sum(1 for r in kk_rows if r["id"] in entries)

    meta_line = render_meta(report.name, meta, len(kk_rows), found)
    Path(args.md).write_text(T.render_document(records, meta_line, T.render_summary(records)),
                             encoding="utf-8")
    T.write_csv(Path(args.csv), records)
    Path(args.html).parent.mkdir(parents=True, exist_ok=True)
    Path(args.html).write_text(render_html(records, meta_line), encoding="utf-8")

    print(f"Записей kk в {args.check}: {len(kk_rows)}; ответов в отчёте найдено: {found}; "
          f"строк в таблице: {len(records)}.")
    for w in warnings:
        print("  ВНИМАНИЕ:", w)
    print(f"Markdown: {args.md}\nCSV:      {args.csv}\nHTML:     {args.html}")


if __name__ == "__main__":
    main()
