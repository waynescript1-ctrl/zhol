/* Движение «Жол»: скелетоны во время ожидания, живое «думает…», мягкое появление и пустые экраны.
   Работает поверх готовой страницы: следит за DOM (MutationObserver) и ничего не меняет в логике
   app.js / teacher.js / class.js. Задержек не добавляет — скелетон виден ровно столько, сколько
   идёт настоящий запрос. Стили — web/motion.css; тексты — window.MOTION_UI в web/phrases.js. */
(() => {
  "use strict";
  const root = document.documentElement;
  const TX = window.MOTION_UI || { ru: {}, kk: {} };
  const ui = () => (root.lang === "kk" ? "kk" : "ru");
  const tx = (key, lang) => (TX[lang || ui()] || TX.ru)[key] || TX.ru[key] || "";
  const SVG = "http://www.w3.org/2000/svg";

  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null) n.setAttribute(k, v);
    kids.forEach((c) => c != null && n.append(c));
    return n;
  }
  function s(tag, attrs) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    return n;
  }

  /* Значок «путь»: тонкая линия с тремя узлами, последний синий. */
  function pathArt() {
    const svg = s("svg", { viewBox: "0 0 120 44", class: "mo-art", "aria-hidden": "true", focusable: "false" });
    svg.append(s("path", { class: "mo-art-line", d: "M10 34 C 34 34, 38 12, 60 12 S 88 26, 110 22" }));
    [[10, 34], [60, 12]].forEach(([cx, cy]) => svg.append(s("circle", { class: "mo-art-node", cx, cy, r: 4 })));
    svg.append(s("circle", { class: "mo-art-node last", cx: 110, cy: 22, r: 4 }));
    return svg;
  }

  /* Маленькая линия с тремя узлами, по которой бежит синяя точка (transform, без перерисовки). */
  function runner() {
    const svg = s("svg", { viewBox: "0 0 64 12", class: "mo-run", "aria-hidden": "true", focusable: "false" });
    svg.append(s("line", { class: "mo-run-line", x1: 4, y1: 6, x2: 60, y2: 6 }));
    [4, 32, 60].forEach((cx) => svg.append(s("circle", { class: "mo-run-node", cx, cy: 6, r: 2.5 })));
    svg.append(s("circle", { class: "mo-run-dot", cx: 4, cy: 6, r: 3 }));
    return svg;
  }

  /* Текст, который сам меняется при смене языка. */
  const said = (tag, cls, key, lang) => {
    const n = h(tag, { class: cls, "data-mo": key, lang: lang || null }, tx(key, lang));
    if (lang) n.dataset.moLang = lang;
    return n;
  };
  function relabel() {
    document.querySelectorAll("[data-mo]").forEach((n) => {
      const v = tx(n.dataset.mo, n.dataset.moLang);
      if (n.textContent !== v) n.textContent = v;
    });
  }

  /* ---------------------------------------------------------------- репетитор: ожидание разбора */

  const dialog = document.getElementById("dialog");
  let longTimer = null;

  function bar(w, cls) { return h("span", { class: "mo-bar" + (cls ? " " + cls : ""), style: "--w:" + w }); }
  function skelEntry(kind, ...bars) {
    return h("div", { class: "entry tail mo-skel " + kind, "aria-hidden": "true" },
      h("span", { class: "mark" }), h("div", { class: "body" }, ...bars));
  }

  function onWaiting(w) {
    if (w.dataset.mo) return;
    w.dataset.mo = "1";
    const think = w.querySelector(".think");
    const lang = (think && think.getAttribute("lang")) || ui();
    const label = said("span", "mo-think-text", "moThink", lang);
    const row = h("span", { class: "mo-think" }, runner(), label);
    const sec = w.querySelector(".think-sec");
    if (sec) { sec.setAttribute("aria-hidden", "true"); row.append(sec); } // реальный счётчик app.js
    w.querySelector(".body").append(row);
    w.classList.add("mo-on");
    // геометрия как у будущего ответа. «Объяснить»: подводка и диагноз, три шага, «проверь себя».
    // «Сократ»: сначала только вопрос в две строки и кнопка «Подсказка» — шаги придут по одному.
    const soc = document.querySelector('.mode-switch [data-mode="socrates"][aria-checked="true"]');
    if (soc) w.after(skelEntry("soc", bar("94%", "q"), bar("56%", "q"), bar("7.5em", "btn")));
    else w.after(
      skelEntry("diag", bar("38%", "lead"), bar("92%"), bar("64%")),
      skelEntry("path", bar("30%", "lead"), bar("86%", "step"), bar("78%", "step"), bar("70%", "step")),
      skelEntry("check", bar("26%", "lead"), bar("72%")));
    const page = document.getElementById("page");
    if (page) page.setAttribute("aria-busy", "true");
    clearTimeout(longTimer);
    longTimer = setTimeout(() => {
      if (!w.isConnected) return;
      label.dataset.mo = "moThinkLong";
      label.textContent = tx("moThinkLong", lang);
    }, 6000);
  }
  function offWaiting() {
    clearTimeout(longTimer);
    if (dialog) dialog.querySelectorAll(".mo-skel").forEach((n) => n.remove());
    const page = document.getElementById("page");
    if (page) page.removeAttribute("aria-busy");
  }

  /* Мягкий каскад: записи, добавленные за один раз, появляются друг за другом (≤ 6 ступеней). */
  function cascade(nodes) {
    let i = 0;
    nodes.forEach((n) => {
      if (n.id === "waiting" || n.classList.contains("mo-skel")) return;
      n.style.setProperty("--mo-i", String(Math.min(i++, 6)));
    });
  }

  if (dialog) {
    new MutationObserver((records) => {
      const added = [];
      let gone = false;
      records.forEach((r) => {
        r.addedNodes.forEach((n) => { if (n.nodeType === 1 && n.classList.contains("entry")) added.push(n); });
        r.removedNodes.forEach((n) => { if (n.nodeType === 1 && n.id === "waiting") gone = true; });
      });
      const w = document.getElementById("waiting");
      if (gone && !w) offWaiting();
      if (w && w.isConnected) onWaiting(w);
      cascade(added);
    }).observe(dialog, { childList: true });
  }

  /* ---------------------------------------------------------------- пустые экраны */

  /* Голова пустого экрана: линия пути и (если надо) одна строка заголовка. */
  function head(titleKey) {
    return h("div", { class: "mo-empty-head", "data-mo-head": "1" }, pathArt(), titleKey ? said("p", "mo-empty-title", titleKey) : null);
  }
  const hasHead = (box) => box.querySelector(":scope > [data-mo-head]");

  function decorate() {
    // история занятия (боковая панель): заголовок + существующее пояснение
    const hist = document.getElementById("historyEmpty");
    if (hist && !(hist.previousElementSibling && hist.previousElementSibling.dataset.moHead)) {
      hist.before(head("moHistTitle"));
      hist.classList.add("mo-empty-how");
    }
    // итог занятия без задач: существующая строка — заголовок, новая — пояснение
    document.querySelectorAll("#lessonBody > p.lesson-empty").forEach((p) => {
      if (p.dataset.mo) return;
      p.dataset.mo = "";
      const box = h("div", { class: "mo-empty" });
      p.replaceWith(box);
      p.classList.add("mo-empty-title");
      box.append(head(null), p, said("p", "mo-empty-how", "moSumHow"));
    });
    // итог класса, карта ошибок, занятия в кабинете: у них уже есть заголовок и пояснение
    document.querySelectorAll(".class-empty, .em-empty, .lessons-empty").forEach((box) => {
      if (hasHead(box)) return;
      box.classList.add("mo-empty");
      box.prepend(head(null));
    });
    // кабинет до загрузки CSV
    const empty = document.querySelector("main #empty.empty");
    if (empty && !(empty.previousElementSibling && empty.previousElementSibling.dataset.moHead)) {
      const hd = head("moReportTitle");
      hd.classList.add("mo-report-head");
      empty.before(hd);
    }
    // журнал действий: пустым показываем, а не прячем
    const jl = document.getElementById("journal-list");
    if (jl && !document.querySelector("#journal [data-mo-head]")) {
      const box = h("div", { class: "mo-empty mo-journal-empty", "data-mo-head": "1" },
        pathArt(), said("p", "mo-empty-title", "moJournalTitle"), said("p", "mo-empty-how", "moJournalHow"));
      jl.before(box);
      document.getElementById("journal-wrap").classList.add("mo-journal");
    }
  }

  /* ---------------------------------------------------------------- кабинет: проверка класса */

  function teacherSkel() {
    const kpi = () => h("div", { class: "mo-kpi" }, bar("60%"), bar("40%", "big"));
    const row = (w) => h("div", { class: "mo-row" }, bar(w), bar("40%"), bar("50%"), bar("70%"));
    const rows = h("div", { class: "mo-rows" });
    ["62%", "48%", "70%", "54%", "66%", "44%"].forEach((w) => rows.append(row(w)));
    return h("div", { class: "mo-tskel", "aria-hidden": "true" },
      h("section", { class: "card mo-card" }, bar("10%", "lead"), bar("34%", "title"),
        h("div", { class: "mo-sum" }, h("span", { class: "mo-donut" }), h("div", { class: "mo-kpis" }, kpi(), kpi(), kpi(), kpi())),
        h("div", { class: "mo-bars" }, bar("90%"), bar("76%"), bar("84%"))),
      h("section", { class: "card mo-card" }, bar("10%", "lead"), bar("26%", "title"), rows));
  }
  const main = document.querySelector("main");
  const report = document.getElementById("report");
  if (main && report && document.getElementById("loader")) {
    new MutationObserver(() => {
      const busy = main.getAttribute("aria-busy") === "true";
      const sk = main.querySelector(".mo-tskel");
      if (busy && !sk && report.hidden) report.before(teacherSkel());
      if (!busy && sk) sk.remove();
      main.classList.toggle("mo-busy", busy && report.hidden);
    }).observe(main, { attributes: true, attributeFilter: ["aria-busy"] });
  }

  /* ---------------------------------------------------------------- без мигания при смене языка */

  let stillTimer = null;
  document.addEventListener("click", (e) => {
    if (!e.target.closest || !e.target.closest("[data-lang]")) return;
    // анимации на 0,6 с становятся мгновенными: перерисованный текст не «въезжает» заново
    root.classList.add("mo-still");
    clearTimeout(stillTimer);
    stillTimer = setTimeout(() => root.classList.remove("mo-still"), 600);
  }, true);

  new MutationObserver(relabel).observe(root, { attributes: true, attributeFilter: ["lang"] });
  new MutationObserver(decorate).observe(document.body, { childList: true, subtree: true });
  decorate();
})();
