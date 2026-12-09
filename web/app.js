/* Страница репетитора. Без сборки и без внешних библиотек.
   Профиль и настройки — в localStorage, история занятия — в sessionStorage (только эта вкладка). */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  function makeStore(area) {
    return {
      get(key, fallback) {
        try { const v = area().getItem(key); return v === null ? fallback : JSON.parse(v); }
        catch (e) { return fallback; }
      },
      set(key, value) { try { area().setItem(key, JSON.stringify(value)); } catch (e) { /* приватный режим */ } },
    };
  }
  const store = makeStore(() => localStorage);
  const sstore = makeStore(() => sessionStorage);

  const state = {
    ui: store.get("tutor.ui", "kk") === "ru" ? "ru" : "kk",
    profile: store.get("tutor.profile", null),
    mode: store.get("tutor.mode", "socrates"),
    source: "sample",
    samples: [],
    picked: false,   // ученик сам выбрал задачу в списке
    backend: "",
    timings: [],
    session: null,   // текущий разбор: {req, attempt, done, idx}
    busy: false,
    view: "work",
  };

  const t = (key) => UI[state.ui][key];
  const toneOf = () => (state.profile && state.profile.tone) || "dos";
  const nameOf = () => (state.profile && state.profile.name) || "";

  /* ------------------------------------------------------------ элементы */

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") node.className = v;
        else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v === true ? "" : v);
      }
    }
    for (const c of children) {
      if (c === null || c === undefined || c === "" || c === false) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  /* Фраза с именем; если имени нет — без пустой запятой. */
  function named(fn) {
    const s = fn(nameOf());
    if (nameOf()) return s;
    const out = s.replace(/^\s*,\s*/, "").replace(/,\s*([.!])/g, "$1").replace(/\s+,/g, ",");
    return out.charAt(0).toUpperCase() + out.slice(1);
  }

  function shorten(s, n) { return s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s; }

  /* ------------------------------------------------------------ история занятия */

  const LESSON_KEY = "tutor.lesson";
  let lesson = sstore.get(LESSON_KEY, null);
  if (!lesson || !Array.isArray(lesson.tasks)) lesson = { started: null, tasks: [] };
  const saveLesson = () => sstore.set(LESSON_KEY, lesson);
  const activeTask = () => {
    const x = lesson.tasks[lesson.tasks.length - 1];
    return x && x.status === "active" ? x : null;
  };

  /* Закрыть незаконченную задачу. Без единого ответа — убрать (разбор не состоялся).
     Явный пропуск — «пропущена»; переход к другой задаче: были новые ответы — «не решена»,
     нового ответа после подсказок не было — «пропущена». */
  function closeActive(explicitSkip) {
    const x = activeTask();
    if (!x) return;
    if (!x.attempts.length) lesson.tasks.pop();
    else {
      x.status = explicitSkip || x.attempts.length < 2 ? "skipped" : "unsolved";
      x.ended = Date.now();
    }
    saveLesson();
  }

  function startTask(req) {
    closeActive(false);
    const now = Date.now();
    if (!lesson.started) lesson.started = now;
    lesson.tasks.push({
      sampleId: req.sampleId || null, subject: req.subject, language: req.language,
      topic: req.topic || "", task: req.task, attempts: [], status: "active",
      takeaway: "", started: now, ended: null,
    });
    saveLesson();
    renderHistory();
    return lesson.tasks.length - 1;
  }

  function recordAttempt(idx, answer, correct) {
    const x = lesson.tasks[idx];
    if (!x) return;
    x.attempts.push({ answer, correct, mode: state.mode, at: Date.now() });
    if (correct) {
      x.status = x.attempts.length === 1 ? "solvedFirst" : "solvedAfter";
      x.ended = Date.now();
    }
    saveLesson();
    renderHistory();
  }

  function topicLabel(x) {
    if (!x.topic) return t("customTask");
    return state.ui === "kk" ? (TOPIC_KK[x.topic] || x.topic) : x.topic;
  }

  function renderHistory() {
    const list = $("historyList");
    list.replaceChildren();
    const n = lesson.tasks.length;
    $("historyCount").textContent = n ? String(n) : "";
    $("historyEmpty").hidden = n > 0;
    $("historyOpen").hidden = n === 0;
    $("lessonCount").hidden = n === 0;
    $("lessonCount").textContent = String(n);
    lesson.tasks.forEach((x, i) => {
      const answers = el("span", { class: "h-answers" });
      x.attempts.forEach((a, j) => {
        if (j) answers.append(el("span", { class: "arrow", "aria-hidden": "true" }, "→"));
        answers.append(el("span", { class: "ans " + (a.correct ? "ok" : "no"), lang: x.language }, a.answer));
      });
      list.prepend(el("li", { class: "h-item st-" + x.status },
        el("div", { class: "h-top" },
          el("span", { class: "h-num" }, `${i + 1}.`),
          el("span", { class: "h-subj" }, `${t("subjects")[x.subject] || ""} · ${t("langs")[x.language] || ""}`),
          el("span", { class: "badge" }, t("status")[x.status])),
        el("div", { class: "h-task", lang: x.language }, shorten(x.task, 70)),
        x.attempts.length ? answers : null,
        x.takeaway ? el("div", { class: "h-take" }, "✎ ", x.takeaway) : null));
    });
  }

  /* ------------------------------------------------------------ итог для учителя */

  const pad = (n) => String(n).padStart(2, "0");
  const fmtDate = (ts) => { const d = new Date(ts); return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`; };
  const fmtTime = (ts) => { const d = new Date(ts); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };

  function lastActivity(x) {
    const a = x.attempts[x.attempts.length - 1];
    return Math.max(x.started, x.ended || 0, a ? a.at : 0);
  }

  /* Только факты: что было, сколько раз, чем кончилось. */
  function buildReport() {
    const tasks = lesson.tasks;
    const facts = [];
    if (state.profile) {
      facts.push([t("sumStudent"), state.profile.name + (state.profile.group ? `, ${state.profile.group}` : "")]);
      if (state.profile.goal) facts.push([t("sumGoal"), state.profile.goal]);
    }
    if (tasks.length) {
      const end = Math.max(...tasks.map(lastActivity));
      facts.push([t("sumDate"), `${fmtDate(lesson.started)}, ${fmtTime(lesson.started)}–${fmtTime(end)}`]);
    }
    facts.push([t("sumTasks"), String(tasks.length)]);
    const statuses = ["solvedFirst", "solvedAfter", "unsolved", "skipped", "active"]
      .map((st) => [t("status")[st], tasks.filter((x) => x.status === st).length, st])
      .filter((r) => r[1] > 0 || r[2] !== "active");
    const answers = tasks.reduce((a, x) => a + x.attempts.length, 0);
    facts.push([t("sumAnswers"), String(answers)]);
    const modes = {};
    tasks.forEach((x) => x.attempts.forEach((a) => { modes[a.mode] = (modes[a.mode] || 0) + 1; }));
    const modeText = Object.keys(modes).map((m) => `${t("modeNames")[m] || m} — ${t("timesN")(modes[m])}`).join("; ");
    if (modeText) facts.push([t("sumModes"), modeText]);

    const topics = [];
    tasks.forEach((x) => {
      const s = `${t("subjects")[x.subject] || x.subject}: ${topicLabel(x)}`;
      if (!topics.includes(s)) topics.push(s);
    });
    const title = (x) => shorten(x.task.replace(/\s+/g, " "), 90);
    const afterHints = tasks.filter((x) => x.status === "solvedAfter")
      .map((x) => `${title(x)} (${t("attemptsN")(x.attempts.length)})`);
    const takeaways = tasks.filter((x) => x.takeaway).map((x) => ({ text: x.takeaway, of: title(x) }));
    const list = tasks.map((x, i) => ({
      n: i + 1, task: title(x), lang: x.language,
      meta: `${t("subjects")[x.subject] || x.subject} · ${topicLabel(x)} · ${t("langs")[x.language] || x.language}`,
      answers: x.attempts.map((a) => a.answer), status: t("status")[x.status], st: x.status, takeaway: x.takeaway,
    }));
    return { facts, statuses, topics, afterHints, takeaways, list };
  }

  function renderLesson() {
    const body = $("lessonBody");
    body.replaceChildren();
    $("copyStatus").textContent = "";
    const r = buildReport();
    const empty = !lesson.tasks.length;
    $("copyBtn").disabled = empty;
    $("printBtn").disabled = empty;
    $("newLessonBtn").disabled = empty;

    const dl = el("dl", { class: "facts" });
    r.facts.forEach(([k, v]) => dl.append(el("div", null, el("dt", null, k), el("dd", null, v))));
    body.append(dl);
    if (empty) { body.append(el("p", { class: "lesson-empty" }, t("summaryEmpty"))); return; }

    const stat = el("ul", { class: "status-row" });
    r.statuses.forEach(([label, n, st]) => stat.append(el("li", { class: "st-" + st }, el("b", null, String(n)), " ", label)));
    body.append(stat);

    const section = (title, ...kids) => el("section", { class: "lesson-sec" }, el("h3", null, title), ...kids);
    const simpleList = (items) => items.length
      ? el("ul", { class: "plain" }, ...items.map((s) => el("li", null, s)))
      : el("p", { class: "muted" }, t("sumNone"));

    body.append(section(t("sumTopics"), simpleList(r.topics)));
    body.append(section(t("sumAfterHints"), simpleList(r.afterHints)));
    body.append(section(t("sumTakeaways"), r.takeaways.length
      ? el("ul", { class: "plain takeaways" }, ...r.takeaways.map((x) =>
        el("li", null, el("q", null, x.text), el("span", { class: "muted" }, " — ", x.of))))
      : el("p", { class: "muted" }, t("sumNone"))));

    const ol = el("ol", { class: "task-list" });
    r.list.forEach((x) => ol.append(el("li", { class: "st-" + x.st },
      el("div", { class: "tl-meta" }, x.meta, el("span", { class: "badge" }, x.status)),
      el("div", { class: "tl-task", lang: x.lang }, x.task),
      x.answers.length ? el("div", { class: "tl-answers" }, `${t("sumAnswersOf")}: `,
        el("span", { lang: x.lang }, x.answers.join(" → "))) : null,
      x.takeaway ? el("div", { class: "tl-take" }, `${t("takeawayLabel")}: `, el("q", null, x.takeaway)) : null)));
    body.append(section(t("sumTaskList"), ol));
    body.append(el("p", { class: "legend" }, t("sumLegend")));
  }

  function reportText() {
    const r = buildReport();
    const lines = [t("reportHead"), ""];
    r.facts.forEach(([k, v]) => lines.push(`${k}: ${v}`));
    r.statuses.forEach(([label, n]) => lines.push(`  · ${label}: ${n}`));
    lines.push("", `${t("sumTopics")}:`);
    (r.topics.length ? r.topics : [t("sumNone")]).forEach((s) => lines.push(`  · ${s}`));
    lines.push("", `${t("sumAfterHints")}:`);
    (r.afterHints.length ? r.afterHints : [t("sumNone")]).forEach((s) => lines.push(`  · ${s}`));
    lines.push("", `${t("sumTakeaways")}:`);
    if (r.takeaways.length) r.takeaways.forEach((x) => lines.push(`  · «${x.text}» — ${x.of}`));
    else lines.push(`  · ${t("sumNone")}`);
    lines.push("", `${t("sumTaskList")}:`);
    r.list.forEach((x) => {
      lines.push(`${x.n}. ${x.task}`, `   ${x.meta}`);
      if (x.answers.length) lines.push(`   ${t("sumAnswersOf")}: ${x.answers.join(" → ")}`);
      lines.push(`   → ${x.status}`);
      if (x.takeaway) lines.push(`   ${t("takeawayLabel")}: «${x.takeaway}»`);
    });
    lines.push("", t("sumLegend"));
    return lines.join("\n");
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    } catch (e) { /* ниже — запасной способ */ }
    const ta = el("textarea", { class: "visually-hidden", readonly: true });
    ta.value = text;
    document.body.append(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  }

  $("copyBtn").addEventListener("click", async () => {
    const ok = await copyText(reportText());
    $("copyStatus").textContent = ok ? t("copied") : t("copyFail");
    $("copyStatus").className = "copy-status " + (ok ? "ok" : "fail");
  });
  $("printBtn").addEventListener("click", () => window.print());
  $("newLessonBtn").addEventListener("click", () => {
    if (!window.confirm(t("newLessonAsk"))) return;
    lesson = { started: null, tasks: [] };
    saveLesson();
    state.session = null;
    renderEmpty();
    renderHistory();
    renderLesson();
  });

  function setView(v) {
    state.view = v;
    $("workView").hidden = v !== "work";
    $("lessonView").hidden = v !== "lesson";
    $("lessonBtn").setAttribute("aria-pressed", String(v === "lesson"));
    $("lessonBtnText").textContent = v === "lesson" ? "← " + t("backToTask") : t("lessonBtn");
    if (v === "lesson") { renderLesson(); window.scrollTo(0, 0); $("lessonView").scrollTop = 0; }
  }
  $("lessonBtn").addEventListener("click", () => setView(state.view === "lesson" ? "work" : "lesson"));
  $("historyOpen").addEventListener("click", () => setView("lesson"));

  /* ------------------------------------------------------------ язык интерфейса */

  function applyUi() {
    document.documentElement.lang = state.ui;
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const v = t(node.dataset.i18n);
      if (typeof v === "string") node.textContent = v;
    });
    document.querySelectorAll(".lang-switch button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.lang === state.ui)));
    $("obGoal").placeholder = t("obGoalPh");
    $("obSubmit").textContent = state.profile ? t("obUpdate") : t("obSave");
    $("profileChip").title = t("profileHint");
    $("profileChip").setAttribute("aria-label", t("profileHint"));
    for (const opt of $("cSubject").options) opt.textContent = t("subjects")[opt.value];
    renderSamples();
    renderProfile();
    renderBackend();
    renderMetrics();
    renderHistory();
    setView(state.view);
    if (!state.session) renderEmpty();
    if (state.busy) $("runBtn").textContent = t("running");
  }

  /* ------------------------------------------------------------ профиль */

  function renderProfile() {
    const chip = $("profileChip");
    chip.replaceChildren();
    if (!state.profile) { chip.hidden = true; return; }
    chip.hidden = false;
    const toneName = { dos: "Дос", ustaz: "Ұстаз", short: t("toneShortName") }[toneOf()];
    chip.append(el("span", { class: "chip-avatar", "aria-hidden": "true" }, state.profile.name.charAt(0).toUpperCase()));
    chip.append(el("span", { class: "chip-name" }, state.profile.name));
    if (state.profile.group) chip.append(el("span", { class: "chip-meta" }, state.profile.group));
    chip.append(el("span", { class: "chip-tone" }, toneName));
  }

  function openOnboarding() {
    const p = state.profile || {};
    $("obName").value = p.name || "";
    $("obGroup").value = p.group || "";
    $("obGoal").value = p.goal || "";
    const tone = p.tone || "dos";
    document.querySelectorAll('input[name="tone"]').forEach((r) => { r.checked = r.value === tone; });
    $("obSubmit").textContent = state.profile ? t("obUpdate") : t("obSave");
    const dlg = $("onboarding");
    if (typeof dlg.showModal === "function") { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute("open", "");
    $("obName").focus();
  }

  $("obForm").addEventListener("submit", (e) => {
    const name = $("obName").value.trim();
    if (!name) { e.preventDefault(); $("obName").focus(); return; }
    const tone = (document.querySelector('input[name="tone"]:checked') || {}).value || "dos";
    state.profile = { name, group: $("obGroup").value.trim(), goal: $("obGoal").value.trim(), tone };
    store.set("tutor.profile", state.profile);
    renderProfile();
    if (!$("onboarding").showModal) $("onboarding").removeAttribute("open");
  });
  $("onboarding").addEventListener("cancel", (e) => { if (!state.profile) e.preventDefault(); });
  $("profileChip").addEventListener("click", openOnboarding);

  document.querySelectorAll(".lang-switch button").forEach((b) =>
    b.addEventListener("click", () => { state.ui = b.dataset.lang; store.set("tutor.ui", state.ui); applyUi(); }));

  /* ------------------------------------------------------------ сеть и время ответа */

  async function api(path, body, kind) {
    const started = performance.now();
    let ok = false;
    try {
      const res = await fetch(path, {
        method: body ? "POST" : "GET",
        headers: body ? { "Content-Type": "application/json" } : {},
        body: body ? JSON.stringify(body) : undefined,
      });
      ok = res.ok;
      if (!res.ok) throw new Error("HTTP " + res.status);
      return await res.json();
    } finally {
      if (kind) {
        state.timings.unshift({ kind, path, ms: performance.now() - started, ok });
        state.timings = state.timings.slice(0, 30);
        renderMetrics();
      }
    }
  }

  function fmtSec(ms) {
    const s = (ms / 1000).toFixed(ms < 10000 ? 2 : 1);
    return s.replace(".", ",") + " " + t("sec");
  }

  function renderMetrics() {
    const list = $("metricsList");
    list.replaceChildren();
    $("metricsEmpty").hidden = state.timings.length > 0;
    const tutorTimes = state.timings.filter((x) => x.kind === "tutor" && x.ok).map((x) => x.ms);
    if (tutorTimes.length > 1) {
      const avg = tutorTimes.reduce((a, b) => a + b, 0) / tutorTimes.length;
      list.append(el("li", { class: "avg" },
        el("span", null, `${t("metricsAvg")} (${tutorTimes.length})`), el("b", null, fmtSec(avg))));
    }
    for (const x of state.timings.slice(0, 4)) {
      list.append(el("li", { class: x.ok ? "" : "fail" },
        el("span", null, x.kind === "tutor" ? t("reqTutor") : t("reqCheck"), el("code", null, x.path)),
        el("b", null, x.ok ? fmtSec(x.ms) : "×")));
    }
  }

  function renderBackend() {
    const b = state.backend;
    $("backendName").textContent = !b ? "" : b === "rule" ? `rule: ${t("backendRule")}` : `${b}: ${t("backendModel")}`;
  }

  /* ------------------------------------------------------------ задачи */

  function renderSamples() {
    const sel = $("sampleSelect");
    let keep = sel.value;
    sel.replaceChildren();
    for (const subj of ["math", "physics", "chemistry", "informatics"]) {
      const items = state.samples.filter((s) => s.subject === subj);
      if (!items.length) continue;
      const group = el("optgroup", { label: t("subjects")[subj] });
      for (const s of items) {
        group.append(el("option", { value: s.id }, `${shorten(s.task, 56)} (${t("langs")[s.language]})`));
      }
      sel.append(group);
    }
    // пока ученик сам ничего не выбрал, первой показываем задачу на языке интерфейса
    let fill = false;
    if (!state.picked && !state.session && state.samples.length) {
      const first = state.samples.find((s) => s.language === state.ui) || state.samples[0];
      if (first.id !== keep) { keep = first.id; fill = true; }
    }
    if (keep) sel.value = keep;
    showSample(fill && state.source === "sample");
  }

  function currentSample() {
    return state.samples.find((s) => s.id === $("sampleSelect").value) || null;
  }

  function showSample(fillAnswer) {
    const s = currentSample();
    $("sampleTask").textContent = s ? s.task : "";
    $("sampleTask").lang = s ? s.language : "";
    if (s && fillAnswer) $("studentAnswer").value = s.student_answer;
  }

  $("sampleSelect").addEventListener("change", () => { state.picked = true; showSample(true); });

  function setSource(src) {
    state.source = src;
    $("sampleBox").hidden = src !== "sample";
    $("customBox").hidden = src !== "custom";
    $("srcSample").setAttribute("aria-selected", String(src === "sample"));
    $("srcCustom").setAttribute("aria-selected", String(src === "custom"));
    if (src === "sample") showSample(true);
    else {
      $("studentAnswer").value = "";
      if (!$("cTask").value.trim()) $("cLang").value = state.ui;
    }
  }
  $("srcSample").addEventListener("click", () => setSource("sample"));
  $("srcCustom").addEventListener("click", () => setSource("custom"));

  function setMode(mode) {
    state.mode = mode;
    store.set("tutor.mode", mode);
    document.querySelectorAll(".mode-switch button").forEach((b) =>
      b.setAttribute("aria-checked", String(b.dataset.mode === mode)));
  }
  document.querySelectorAll(".mode-switch button").forEach((b) =>
    b.addEventListener("click", () => setMode(b.dataset.mode)));

  /* Запрос текущей задачи. Для примера из списка верного ответа в браузере нет:
     разбор идёт через /demo/tutor по id, своя задача — напрямую через POST /tutor. */
  function buildRequest() {
    const student = $("studentAnswer").value.trim();
    if (state.source === "sample") {
      const s = currentSample();
      if (!s || !student) return null;
      return { sampleId: s.id, subject: s.subject, topic: s.topic, language: s.language, task: s.task, student };
    }
    const task = $("cTask").value.trim();
    const correct = $("cCorrect").value.trim();
    if (!task || !correct || !student) return null;
    return { subject: $("cSubject").value, topic: "", language: $("cLang").value, task, correct, student };
  }

  function askTutor(req, student) {
    if (req.sampleId) return api("/demo/tutor", { sample_id: req.sampleId, student_answer: student }, "tutor");
    return api("/tutor", {
      subject: req.subject, language: req.language, task: req.task,
      correct_answer: req.correct, student_answer: student,
    }, "tutor");
  }

  function checkAnswer(req, student) {
    const body = req.sampleId ? { sample_id: req.sampleId, student_answer: student }
      : { correct_answer: req.correct, student_answer: student };
    return api("/demo/check", body, "check");
  }

  /* ------------------------------------------------------------ диалог */

  const dialog = $("dialog");

  function renderEmpty() {
    dialog.replaceChildren(el("div", { class: "empty" },
      el("p", { class: "empty-mark", "aria-hidden": "true" }, "?"),
      el("p", null, t("emptyPage"))));
  }

  function phrases(req) { return TONE[req.language][toneOf()]; }

  function makeEntry(mark, kind, ...children) {
    return el("div", { class: "entry " + (kind || "") },
      el("span", { class: "mark", "aria-hidden": "true" }, mark || ""),
      el("div", { class: "body" }, ...children));
  }
  function entry(mark, kind, ...children) {
    const node = makeEntry(mark, kind, ...children);
    dialog.append(node);
    return node;
  }

  function say(text, cls, lang) { return text ? el("p", { class: cls || "say", lang: lang || null }, text) : null; }

  const smooth = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  const isPhone = () => window.matchMedia("(max-width: 800px)").matches;

  function scrollTo(node, block) {
    node.scrollIntoView({ behavior: smooth(), block: block || "nearest" });
  }

  /* Показать ответ репетитора: прокрутить так, чтобы был виден конец (поле нового ответа),
     но начало ответа (first) не уезжало за верхний край. Если всё помещается — не двигать. */
  function showSpan(first, last) {
    const box = isPhone() ? null : $("page");
    const top = box ? box.getBoundingClientRect().top : 0;
    const height = box ? box.clientHeight : window.innerHeight;
    const toFirst = first.getBoundingClientRect().top - top - 14;
    const toLast = last.getBoundingClientRect().bottom - top - height + 18;
    const delta = Math.min(toFirst, toLast);
    if (delta > 0) (box || window).scrollBy({ top: delta, behavior: smooth() });
  }

  function studentLine(req, answer, attempt) {
    entry("", "student",
      el("span", { class: "label" }, attempt > 1 ? t("attempt")(attempt) : t("studentSaid")),
      el("span", { class: "answer", lang: req.language }, answer));
  }

  function busy(on) {
    state.busy = on;
    $("runBtn").disabled = on;
    $("runBtn").textContent = on ? t("running") : t("run");
    $("runBtn").classList.toggle("is-busy", on);
    document.querySelectorAll(".retry button, .retry input, .retry-entry .link, .soc-controls button, .soc-controls input")
      .forEach((n) => { if (on) n.disabled = true; });
    if (on) {
      const w = el("div", { class: "entry waiting", id: "waiting" },
        el("span", { class: "mark", "aria-hidden": "true" }),
        el("div", { class: "body" }, el("span", { class: "dots", "aria-hidden": "true" }, el("i"), el("i"), el("i")),
          el("span", { class: "visually-hidden" }, t("running"))));
      dialog.append(w);
    } else if ($("waiting")) $("waiting").remove();
  }

  function errorEntry(msg) {
    const node = entry("!", "error", say(msg));
    scrollTo(node);
  }

  $("runBtn").addEventListener("click", async () => {
    $("formError").textContent = "";
    if (state.busy) return;
    const req = buildRequest();
    if (!req) {
      $("formError").textContent = state.source === "sample" ? t("errFillAnswer") : t("errFill");
      return;
    }
    const idx = startTask(req);
    state.session = { req, attempt: 1, done: false, idx };
    dialog.replaceChildren();
    $("page").scrollTop = 0;
    const ph = phrases(req);
    const meta = req.topic
      ? `${UI[req.language].subjects[req.subject]} · ${req.language === "kk" ? (TOPIC_KK[req.topic] || req.topic) : req.topic}`
      : UI[req.language].subjects[req.subject];
    entry("", "greet",
      say(named(ph.greet), "say", req.language),
      idx === 0 && state.profile && state.profile.goal && ph.goal ? say(ph.goal(state.profile.goal), "aside", req.language) : null,
      el("div", { class: "task" },
        el("span", { class: "task-meta" }, meta),
        el("p", { class: "task-body", lang: req.language }, req.task)));
    studentLine(req, req.student, 1);
    if (isPhone()) scrollTo($("page"), "start");
    await runAttempt(req, req.student, true);
  });

  async function runAttempt(req, student, first) {
    const sess = state.session;
    busy(true);
    const ph = phrases(req);
    try {
      const [answer, check] = await Promise.all([askTutor(req, student), checkAnswer(req, student)]);
      busy(false);
      if (state.session !== sess) return;
      recordAttempt(sess.idx, student, !!check.correct);
      if (check.correct) {
        let top;
        if (first) {
          top = entry("✓", "success", say(named(ph.already), "say", req.language));
          if (answer && answer.diagnosis) explain(req, answer, true);
        } else {
          top = success(req, student);
        }
        sess.done = true;
        showSpan(top, takeawayBox(req));
        return;
      }
      if (!answer || !answer.diagnosis) { errorEntry(t("errEmpty")); retryBox(req); return; }
      if (!first) entry("", "note", say(ph.notYet, "say", req.language));
      if (state.mode === "socrates") socrates(req, answer);
      else explain(req, answer, false);
    } catch (e) {
      busy(false);
      errorEntry(t("errNet"));
      if (!first) retryBox(req);
    } finally {
      if (state.busy) busy(false);
    }
  }

  function explain(req, a, correct) {
    const ph = phrases(req);
    const lang = req.language;
    const first = entry(correct ? "" : "!", "diag",
      correct ? null : el("p", { class: "lead", lang }, ph.diagIntro),
      el("p", { class: "model", lang }, a.diagnosis));
    if (a.hint_steps && a.hint_steps.length) {
      const list = el("ol", { class: "steps", lang });
      a.hint_steps.forEach((h) => list.append(el("li", null, h)));
      entry("", "path", el("p", { class: "lead", lang }, ph.stepsIntro), list);
    }
    const end = checkQuestion(req, a);
    showSpan(first, correct ? end : retryBox(req));
  }

  function checkQuestion(req, a) {
    const ph = phrases(req);
    if (!a.check_question) return dialog.lastElementChild;
    return entry("?", "check",
      el("p", { class: "lead", lang: req.language }, ph.checkIntro),
      el("p", { class: "model", lang: req.language }, a.check_question));
  }

  function socrates(req, a) {
    const ph = phrases(req);
    const lang = req.language;
    const opener = entry("?", "diag",
      el("p", { class: "lead", lang }, ph.socOpen),
      el("p", { class: "model", lang }, a.diagnosis),
      say(ph.socAsk, "aside", lang));
    const steps = (a.hint_steps || []).slice();
    let shown = 0;
    const list = el("ol", { class: "steps reveal", lang });
    let pathEntry = null;

    const controls = el("div", { class: "soc-controls" });
    const nextBtn = el("button", { type: "button", class: "next", lang }, ph.next);
    const thought = el("input", { type: "text", placeholder: t("thoughtPh"), "aria-label": t("thoughtPh"), maxlength: "200" });
    const sendBtn = el("button", { type: "submit", class: "ghost" }, t("send"));
    const form = el("form", { class: "thought" }, thought, sendBtn);
    const counter = el("span", { class: "soc-count", "aria-live": "polite" });
    controls.append(nextBtn, counter, form);
    const ctrlEntry = entry("", "controls", controls);
    showSpan(opener, ctrlEntry);

    function updateCounter() { counter.textContent = steps.length ? `${shown} / ${steps.length}` : ""; }

    function reveal(note) {
      if (note) {
        dialog.insertBefore(makeEntry("", "student thought-entry",
          el("span", { class: "answer thought-text" }, note)), ctrlEntry);
        dialog.insertBefore(makeEntry("", "note", say(ph.thoughtAck, "say", lang)), ctrlEntry);
      }
      if (shown < steps.length) {
        if (!pathEntry) {
          pathEntry = makeEntry("", "path", list);
          dialog.insertBefore(pathEntry, ctrlEntry);
        }
        shown += 1;
        list.append(el("li", { class: "fresh" },
          el("span", { class: "step-lead" }, TONE[lang].step(shown, steps.length, toneOf())), " ", steps[shown - 1]));
        list.querySelectorAll("li.fresh").forEach((li, i, all) => { if (i < all.length - 1) li.classList.remove("fresh"); });
      }
      updateCounter();
      if (shown >= steps.length) {
        ctrlEntry.remove();
        list.querySelectorAll("li.fresh").forEach((li) => li.classList.remove("fresh"));
        checkQuestion(req, a);
        const box = retryBox(req);
        showSpan(pathEntry || opener, box);
        box.querySelector("input").focus({ preventScroll: true });
      } else {
        showSpan(pathEntry, ctrlEntry);
        nextBtn.focus({ preventScroll: true });
      }
    }

    nextBtn.addEventListener("click", () => reveal(""));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = thought.value.trim();
      if (!v) { thought.focus(); return; }
      thought.value = "";
      reveal(v);
    });
    updateCounter();
    if (!steps.length) reveal("");
    else nextBtn.focus({ preventScroll: true });
  }

  function retryBox(req) {
    const ph = phrases(req);
    const input = el("input", { type: "text", autocomplete: "off", "aria-label": t("newAnswer"),
      placeholder: t("newAnswer"), lang: req.language });
    const btn = el("button", { type: "submit", class: "primary small" }, t("checkBtn"));
    const form = el("form", { class: "retry" }, input, btn);
    const skip = el("button", { type: "button", class: "link" }, t("skipBtn"));
    const node = entry("✎", "retry-entry", ph.retry ? el("p", { class: "lead", lang: req.language }, ph.retry) : null, form, skip);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = input.value.trim();
      if (!v || state.busy) { input.focus(); return; }
      node.remove();
      state.session.attempt += 1;
      studentLine(req, v, state.session.attempt);
      await runAttempt(req, v, false);
    });
    skip.addEventListener("click", () => {
      if (state.busy || !state.session) return;
      closeActive(true);
      renderHistory();
      state.session.done = true;
      node.remove();
      scrollTo(entry("→", "note skipped", say(t("skipped"))));
      $("sampleSelect").focus({ preventScroll: true });
    });
    return node;
  }

  function success(req, answer) {
    const ph = phrases(req);
    return entry("✓", "success",
      el("p", { class: "say", lang: req.language }, named(ph.success)),
      el("p", { class: "answer", lang: req.language }, answer));
  }

  /* «Что я понял»: вывод ученика своими словами, сохраняется в историю занятия. */
  function takeawayBox(req) {
    const ph = phrases(req);
    const idx = state.session.idx;
    const area = el("textarea", { rows: "2", maxlength: "240", placeholder: t("takeawayPh"), "aria-label": t("takeawayTitle") });
    const btn = el("button", { type: "submit", class: "primary small" }, t("takeawaySave"));
    const form = el("form", { class: "takeaway" }, area, btn);
    const node = entry("✎", "takeaway-entry",
      el("p", { class: "lead" }, t("takeawayTitle")),
      ph.takeawayAsk ? say(ph.takeawayAsk, "aside", req.language) : null, form);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = area.value.trim().replace(/\s+/g, " ");
      if (!v) { area.focus(); return; }
      const x = lesson.tasks[idx];
      if (x) { x.takeaway = v; saveLesson(); renderHistory(); }
      const saved = makeEntry("✎", "student takeaway-saved",
        el("span", { class: "label" }, t("takeawayTitle")),
        el("span", { class: "answer" }, v),
        el("span", { class: "saved-note" }, t("takeawaySaved")));
      node.replaceWith(saved);
      scrollTo(saved);
    });
    return node;
  }

  /* ------------------------------------------------------------ старт */

  async function init() {
    closeActive(false); // незаконченная задача до перезагрузки страницы
    setMode(state.mode === "explain" ? "explain" : "socrates");
    applyUi();
    if (!state.profile) openOnboarding();
    try {
      const [info, samples] = await Promise.all([api("/demo/info"), api("/demo/samples")]);
      state.backend = info.backend;
      state.samples = samples;
      renderSamples();
      renderBackend();
      setSource("sample");
    } catch (e) {
      $("formError").textContent = t("errNet");
    }
  }

  init();
})();
