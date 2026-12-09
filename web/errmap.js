/* Карта ошибок: где класс спотыкается — одним взглядом.
   Строки — темы, столбцы — чем закончилась задача (или результат проверки из файла), в клетке —
   сколько задач. Только счёт того, что уже есть в данных: журнал занятий этого компьютера
   (localStorage tutor.class, пишет class.js) или ответ POST /class/check в кабинете учителя.
   Никаких оценок и процентов. Заливка — одна спокойная шкала, и только у исходов с трудностью;
   число в клетке видно всегда. Нажатие на клетку или тему — список задач этой клетки.
   Тексты — в phrases.js (ключи em*). */
(function () {
  "use strict";

  const KEY = "tutor.class";
  const STATUSES = ["solvedFirst", "solvedNoHints", "solvedAfter", "solvedRepeat", "unsolved", "skipped", "interrupted"];
  const ALWAYS = ["solvedFirst", "solvedAfter", "unsolved", "skipped"];
  const HARD = ["solvedAfter", "unsolved"]; // как «Где класс ошибался» в class.js

  const lang = () => (document.documentElement.lang === "kk" ? "kk" : "ru");
  const ui = () => (window.UI && window.UI[lang()]) || {};
  const t = (k) => ui()[k];
  const str = (v) => (v === null || v === undefined ? "" : String(v));
  const oneLine = (s) => str(s).replace(/\s+/g, " ").trim();
  const shorten = (s, n) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
  const clean = (s) => str(s).replace(/­/g, "");
  const cap = (s) => str(s).charAt(0).toLocaleUpperCase() + str(s).slice(1); // шапка столбцов — с прописной, как «Предмет и тема»

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children) {
      if (c === null || c === undefined || c === "" || c === false) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  /* ------------------------------------------------------------ данные */

  /* Журнал занятий этого компьютера: тот же разбор, что в class.js (битое пропускаем). */
  function readLog() {
    let v = null;
    try { v = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { v = null; }
    if (!v || v.v !== 1 || !Array.isArray(v.entries)) return [];
    return v.entries.filter((e) => e && typeof e === "object" && Array.isArray(e.tasks) && e.tasks.length && e.started)
      .map((e) => {
        const who = e.student && typeof e.student === "object" ? e.student : {};
        return {
          student: { name: str(who.name).trim(), group: str(who.group).trim() },
          tasks: e.tasks.filter((x) => x && typeof x === "object").map((x) => ({
            subject: str(x.subject), topic: str(x.topic), language: str(x.language), task: str(x.task),
            status: STATUSES.includes(x.status) ? x.status : "interrupted",
            answers: (Array.isArray(x.answers) ? x.answers : []).filter((a) => a && typeof a === "object")
              .map((a) => ({ t: str(a.t), ex: !!a.ex })),
          })),
        };
      });
  }

  function subjectName(key) { return ((t("subjects") || {})[key]) || key || ""; }
  function topicName(x) {
    if (!x.topic) return t("customTask") || "";
    return lang() === "kk" ? (window.TOPIC_KK || {})[x.topic] || x.topic : x.topic;
  }

  /* Модель: { cols:[{key,label,hard}], rows:[{label,subject,cells:{col:[item]}}] } */
  function fromLessons(entries) {
    const tasks = [];
    (entries || []).forEach((e) => e.tasks.forEach((x) => tasks.push({ e, x })));
    const present = new Set(tasks.map((p) => p.x.status));
    const cols = STATUSES.filter((st) => ALWAYS.includes(st) || present.has(st))
      .map((st) => ({ key: st, label: clean((t("classCols") || {})[st] || st), hard: HARD.includes(st) }));
    const rows = new Map();
    tasks.forEach(({ e, x }) => {
      const subject = subjectName(x.subject);
      const topic = topicName(x);
      const k = subject + "|" + topic;
      const r = rows.get(k) || { subject, topic, cells: {} };
      (r.cells[x.status] = r.cells[x.status] || []).push({
        who: e.student.name || t("classNoName") || "",
        group: e.student.group,
        task: x.task, lang: x.language,
        verdict: (t("status") || {})[x.status] || x.status,
        answer: x.answers.map((a) => a.t + (a.ex ? ` (${t("exampleTag") || ""})` : "")).join(" → "),
      });
      rows.set(k, r);
    });
    return finish(cols, [...rows.values()]);
  }

  /* Ответ POST /class/check: верно / есть ошибка / не проверено. Верного ответа в нём нет — и не показываем. */
  function fromReport(data) {
    const list = (data && Array.isArray(data.rows)) ? data.rows : [];
    const outcome = (r) => (r.status !== "checked" ? "skip" : r.correct ? "ok" : "bad");
    const present = new Set(list.map(outcome));
    const cols = [
      { key: "ok", label: t("emOk"), hard: false },
      { key: "bad", label: t("emBad"), hard: true },
      { key: "skip", label: t("emSkip"), hard: false },
    ].filter((c) => c.key !== "skip" || present.has("skip"));
    const rows = new Map();
    list.forEach((r) => {
      const subject = subjectName(str(r.subject));
      const topic = str(r.topic) ? topicName({ topic: str(r.topic) }) : t("emNoTopic");
      const k = subject + "|" + topic;
      const row = rows.get(k) || { subject, topic, cells: {} };
      const o = outcome(r);
      (row.cells[o] = row.cells[o] || []).push({
        who: str(r.student) || t("classNoName") || "",
        task: str(r.task), lang: str(r.language),
        verdict: cols.find((c) => c.key === o).label,
        answer: str(r.student_answer),
        n: r.n,
      });
      rows.set(k, row);
    });
    return finish(cols, [...rows.values()]);
  }

  function finish(cols, rows) {
    const n = (r, keys) => keys.reduce((s, k) => s + ((r.cells[k] || []).length), 0);
    const hardKeys = cols.filter((c) => c.hard).map((c) => c.key);
    const allKeys = cols.map((c) => c.key);
    rows.forEach((r) => { r.hardN = n(r, hardKeys); r.total = n(r, allKeys); });
    rows.sort((a, b) => b.hardN - a.hardN || b.total - a.total || (a.subject + a.topic).localeCompare(b.subject + b.topic));
    let max = 0;
    rows.forEach((r) => hardKeys.forEach((k) => { max = Math.max(max, (r.cells[k] || []).length); }));
    return { cols, rows, max };
  }

  /* 0 — без заливки; 1..4 — светлее/темнее по числу задач относительно самой «тяжёлой» клетки. */
  function level(count, max) {
    if (!count || !max) return 0;
    return Math.max(1, Math.min(4, Math.ceil((count / max) * 4)));
  }

  /* ------------------------------------------------------------ отрисовка */

  let uid = 0;
  function render(model, opts) {
    opts = opts || {};
    const id = "em" + (++uid);
    const box = el("section", { class: "errmap", "aria-labelledby": id + "t" });
    box.append(el(opts.heading || "h3", { class: "em-title", id: id + "t" }, opts.title || t("emTitle")));
    if (!model.rows.length) {
      box.append(el("div", { class: "em-empty" },
        el("p", { class: "em-empty-title" }, t("emEmpty")),
        opts.emptyHow ? el("p", null, opts.emptyHow) : null));
      return box;
    }
    if (opts.lead) box.append(el("p", { class: "em-lead" }, opts.lead));

    const detail = el("div", { class: "em-detail", id: id + "d", role: "region", "aria-live": "polite", "aria-label": t("emListLabel"), hidden: true });
    let current = null;
    function show(btn, row, cols) {
      if (current === btn) { hide(); return; }
      box.querySelectorAll(".em-on").forEach((b) => { b.classList.remove("em-on"); b.setAttribute("aria-expanded", "false"); });
      btn.classList.add("em-on");
      btn.setAttribute("aria-expanded", "true");
      current = btn;
      const items = [];
      cols.forEach((c) => (row.cells[c.key] || []).forEach((it) => items.push(it)));
      const where = cols.length === 1 ? cols[0].label : t("emAll");
      const ol = el("ol", { class: "em-items" }, ...items.map((it) => el("li", null,
        el("div", { class: "em-meta" },
          el("b", null, it.who), it.group ? el("span", { class: "em-muted" }, " · " + it.group) : null,
          el("span", { class: "em-badge" }, it.verdict)),
        el("div", { class: "em-task", lang: it.lang || null }, shorten(oneLine(it.task), 200)),
        it.answer ? el("div", { class: "em-ans" }, el("span", { class: "em-muted" }, t("emAnswers") + ": "), el("span", { lang: it.lang || null }, it.answer)) : null)));
      detail.replaceChildren(
        el("div", { class: "em-detail-head" },
          el("h4", null, `${row.subject ? row.subject + ": " : ""}${row.topic} · ${where} — ${items.length}`),
          el("button", { type: "button", class: "em-close", onclick: hide }, t("emClose"))),
        ol);
      detail.hidden = false;
    }
    function hide() {
      if (current) { current.classList.remove("em-on"); current.setAttribute("aria-expanded", "false"); current.focus(); }
      current = null;
      detail.hidden = true;
    }

    // телефон (errmap.css): до 4 клеток в строке — одной линией, больше — списком «исход … число»
    const cells = model.cols.length + 1;
    const table = el("table", { class: "em-grid" + (cells > 4 ? " em-many" : ""), style: `--em-cells: ${cells}` });
    table.append(el("caption", { class: "em-cap" }, t("emCaption")));
    table.append(el("thead", null, el("tr", null,
      el("th", { scope: "col", class: "em-topic-h" }, t("emTopic")),
      ...model.cols.map((c) => el("th", { scope: "col", class: "em-col" + (c.hard ? " em-hard" : "") }, cap(c.label))),
      el("th", { scope: "col", class: "em-col em-sum" }, t("emTotal")))));
    const tbody = el("tbody");
    model.rows.forEach((row) => {
      const label = `${row.subject ? row.subject + ": " : ""}${row.topic}`;
      const rowBtn = el("button", { type: "button", class: "em-row-btn", "aria-expanded": "false", "aria-controls": id + "d",
        "aria-label": t("emRowAria")(label, row.total) },
        row.subject ? el("span", { class: "em-subj" }, row.subject) : null,
        el("span", { class: "em-topic" }, row.topic));
      rowBtn.addEventListener("click", () => show(rowBtn, row, model.cols));
      const tr = el("tr", null, el("th", { scope: "row" }, rowBtn));
      model.cols.forEach((c) => {
        const n = (row.cells[c.key] || []).length;
        const lv = c.hard ? level(n, model.max) : 0;
        const td = el("td", { class: "em-cell" + (c.hard ? " em-hard" : "") + " em-l" + lv + (n ? "" : " em-zero"), "data-label": c.label });
        if (n) {
          const b = el("button", { type: "button", class: "em-n", "aria-expanded": "false", "aria-controls": id + "d",
            "aria-label": t("emCellAria")(label, c.label, n) }, String(n));
          b.addEventListener("click", () => show(b, row, [c]));
          td.append(b);
        } else td.append(el("span", { class: "em-n" }, "0"));
        tr.append(td);
      });
      tr.append(el("td", { class: "em-cell em-sum", "data-label": t("emTotal") }, el("span", { class: "em-n" }, String(row.total))));
      tbody.append(tr);
    });
    table.append(tbody);
    box.append(el("div", { class: "em-wrap" }, table));

    const scale = el("div", { class: "em-legend", "aria-hidden": "true" },
      el("span", null, t("emLess")), ...[1, 2, 3, 4].map((l) => el("i", { class: "em-l" + l })), el("span", null, t("emMore")));
    box.append(el("div", { class: "em-foot" }, scale, el("p", { class: "em-note" }, opts.note || "")));
    box.append(detail);
    return box;
  }

  /* ------------------------------------------------------------ места встраивания */

  /* Итог класса (class.js): карта по журналу занятий этого компьютера. */
  function lessons(entries) {
    return render(fromLessons(entries), { lead: t("emLeadLessons"), note: t("emNoteLessons"), emptyHow: t("emEmptyLessons") });
  }

  /* Кабинет учителя: раздел #errmap — карта по файлу (если загружен) и по занятиям (если раздел открыт). */
  function teacher(data, lessonsOpen) {
    const sec = document.getElementById("errmap");
    if (!sec) return;
    navText();
    const kids = [];
    if (data) kids.push(render(fromReport(data), { title: t("emFromReport"), lead: t("emLeadReport"), note: t("emNoteReport") }));
    if (lessonsOpen) kids.push(render(fromLessons(readLog()), { title: t("emFromLessons"), lead: t("emLeadLessons"), note: t("emNoteLessons"), emptyHow: t("emEmptyLessons") }));
    sec.hidden = !kids.length;
    const body = document.getElementById("errmap-body");
    if (body) body.replaceChildren(...kids);
    const ey = sec.querySelector("[data-em='eyebrow']");
    if (ey) ey.textContent = t("emEyebrow");
    const h = sec.querySelector("[data-em='title']");
    if (h) h.textContent = t("emTitle");
  }
  function navText() {
    document.querySelectorAll("[data-em='nav']").forEach((n) => { n.textContent = t("emTitle"); });
  }

  window.ErrMap = { fromLessons, fromReport, render, lessons, teacher, readLog, level };
})();
