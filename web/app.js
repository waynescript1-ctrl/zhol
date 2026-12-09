/* Страница репетитора. Без сборки и без внешних библиотек. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); }
      catch (e) { return fallback; }
    },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* приватный режим */ } },
  };

  const state = {
    ui: store.get("tutor.ui", "kk"),
    profile: store.get("tutor.profile", null),
    mode: store.get("tutor.mode", "socrates"),
    source: "sample",
    samples: [],
    backend: "",
    timings: [],
    session: null,   // текущий разбор: {req, attempt, done}
    busy: false,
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
      if (c === null || c === undefined || c === "") continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  /* ------------------------------------------------------------ язык интерфейса */

  function applyUi() {
    document.documentElement.lang = state.ui === "kk" ? "kk" : "ru";
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const v = t(node.dataset.i18n);
      if (typeof v === "string") node.textContent = v;
    });
    document.querySelectorAll(".lang-switch button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.lang === state.ui)));
    $("obGoal").placeholder = t("obGoalPh");
    $("profileChip").title = t("profileHint");
    $("profileChip").setAttribute("aria-label", t("profileHint"));
    for (const opt of $("cSubject").options) opt.textContent = t("subjects")[opt.value];
    renderSamples();
    renderProfile();
    renderBackend();
    renderMetrics();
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
    $("obForm").querySelector("button[type=submit]").textContent = state.profile ? t("obUpdate") : t("obSave");
    const dlg = $("onboarding");
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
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
    for (const x of state.timings.slice(0, 6)) {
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
    const keep = sel.value;
    sel.replaceChildren();
    for (const subj of ["math", "physics", "chemistry", "informatics"]) {
      const items = state.samples.filter((s) => s.subject === subj);
      if (!items.length) continue;
      const group = el("optgroup", { label: t("subjects")[subj] });
      for (const s of items) {
        const short = s.task.length > 58 ? s.task.slice(0, 56) + "…" : s.task;
        group.append(el("option", { value: s.id }, `${short} (${t("langs")[s.language]})`));
      }
      sel.append(group);
    }
    if (keep) sel.value = keep;
    showSample(false);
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

  $("sampleSelect").addEventListener("change", () => showSample(true));

  function setSource(src) {
    state.source = src;
    $("sampleBox").hidden = src !== "sample";
    $("customBox").hidden = src !== "custom";
    $("srcSample").setAttribute("aria-selected", String(src === "sample"));
    $("srcCustom").setAttribute("aria-selected", String(src === "custom"));
    if (src === "sample") showSample(true);
    else $("studentAnswer").value = "";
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
      return { sampleId: s.id, language: s.language, task: s.task, student };
    }
    const task = $("cTask").value.trim();
    const correct = $("cCorrect").value.trim();
    if (!task || !correct || !student) return null;
    return { subject: $("cSubject").value, language: $("cLang").value, task, correct, student };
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
    dialog.replaceChildren(el("p", { class: "empty" }, t("emptyPage")));
  }

  function phrases(req) { return TONE[req.language][toneOf()]; }

  function entry(mark, kind, ...children) {
    const node = el("div", { class: "entry " + (kind || "") },
      el("span", { class: "mark", "aria-hidden": "true" }, mark || ""),
      el("div", { class: "body" }, ...children));
    dialog.append(node);
    return node;
  }

  function say(text, cls) { return text ? el("p", { class: cls || "say" }, text) : null; }

  function scrollTo(node) {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    node.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "nearest" });
  }

  function studentLine(req, answer, attempt) {
    entry("", "student",
      el("p", { class: "label" }, attempt > 1 ? `${t("attempt")(attempt)}: ${t("newAnswer").toLowerCase()}` : t("studentSaid")),
      el("p", { class: "answer", lang: req.language }, answer));
  }

  function busy(on) {
    state.busy = on;
    $("runBtn").disabled = on;
    $("runBtn").textContent = on ? t("running") : t("run");
    document.querySelectorAll(".retry button, .retry input, .soc-controls button, .soc-controls input")
      .forEach((n) => { if (on) n.disabled = true; });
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
    state.session = { req, attempt: 1, done: false };
    dialog.replaceChildren();
    const ph = phrases(req);
    const head = entry("", "greet", el("p", { class: "say", lang: req.language }, ph.greet(nameOf())),
      state.profile && state.profile.goal && ph.goal ? el("p", { class: "aside", lang: req.language }, ph.goal(state.profile.goal)) : null,
      el("p", { class: "task", lang: req.language }, req.task));
    studentLine(req, req.student, 1);
    scrollTo(head);
    await runAttempt(req, req.student, true);
  });

  async function runAttempt(req, student, first) {
    busy(true);
    const ph = phrases(req);
    try {
      const [answer, check] = await Promise.all([askTutor(req, student), checkAnswer(req, student)]);
      if (!answer || !answer.diagnosis) { errorEntry(t("errEmpty")); retryBox(req); return; }
      if (check.correct) {
        if (first) {
          entry("✓", "success", say(ph.already(nameOf())));
          explain(req, answer, true);
        } else {
          success(req, student);
        }
        return;
      }
      if (!first) entry("", "note", say(ph.notYet));
      if (state.mode === "socrates") socrates(req, answer);
      else explain(req, answer, false);
    } catch (e) {
      errorEntry(t("errNet"));
      if (!first) retryBox(req);
    } finally {
      busy(false);
    }
  }

  function explain(req, a, correct) {
    const ph = phrases(req);
    const lang = req.language;
    entry(correct ? "" : "?", "diag",
      correct ? null : el("p", { class: "lead" }, ph.diagIntro),
      el("p", { class: "model", lang }, a.diagnosis));
    if (a.hint_steps && a.hint_steps.length) {
      const list = el("ol", { class: "steps", lang });
      a.hint_steps.forEach((h) => list.append(el("li", null, h)));
      entry("", "path", el("p", { class: "lead" }, ph.stepsIntro), list);
    }
    const last = checkQuestion(req, a);
    if (!correct) retryBox(req); else state.session.done = true;
    scrollTo(last);
  }

  function checkQuestion(req, a) {
    const ph = phrases(req);
    if (!a.check_question) return dialog.lastElementChild;
    return entry("≟", "check",
      el("p", { class: "lead" }, ph.checkIntro),
      el("p", { class: "model", lang: req.language }, a.check_question));
  }

  function socrates(req, a) {
    const ph = phrases(req);
    const lang = req.language;
    const opener = entry("?", "diag",
      el("p", { class: "lead" }, ph.socOpen),
      el("p", { class: "model", lang }, a.diagnosis),
      say(ph.socAsk, "aside"));
    scrollTo(opener);
    const steps = (a.hint_steps || []).slice();
    let shown = 0;
    const list = el("ol", { class: "steps reveal", lang });
    let pathEntry = null;

    const controls = el("div", { class: "soc-controls" });
    const nextBtn = el("button", { type: "button", class: "next" }, ph.next);
    const thought = el("input", { type: "text", placeholder: t("thoughtPh"), "aria-label": t("thoughtPh") });
    const sendBtn = el("button", { type: "submit", class: "ghost" }, t("send"));
    const form = el("form", { class: "thought" }, thought, sendBtn);
    controls.append(nextBtn, form);
    const ctrlEntry = entry("", "controls", controls);

    function reveal(note) {
      if (note) {
        dialog.insertBefore(el("div", { class: "entry student" },
          el("span", { class: "mark", "aria-hidden": "true" }),
          el("div", { class: "body" }, el("p", { class: "answer thought-text" }, note))), ctrlEntry);
        dialog.insertBefore(el("div", { class: "entry note" },
          el("span", { class: "mark", "aria-hidden": "true" }),
          el("div", { class: "body" }, say(ph.thoughtAck))), ctrlEntry);
      }
      if (shown < steps.length) {
        if (!pathEntry) {
          pathEntry = el("div", { class: "entry path" },
            el("span", { class: "mark", "aria-hidden": "true" }),
            el("div", { class: "body" }, list));
          dialog.insertBefore(pathEntry, ctrlEntry);
        }
        shown += 1;
        list.append(el("li", { class: "fresh" },
          el("span", { class: "step-lead" }, TONE[lang].step(shown, steps.length, toneOf())), " ", steps[shown - 1]));
        list.querySelectorAll("li.fresh").forEach((li, i, all) => { if (i < all.length - 1) li.classList.remove("fresh"); });
      }
      if (shown >= steps.length) {
        ctrlEntry.remove();
        list.querySelectorAll("li.fresh").forEach((li) => li.classList.remove("fresh"));
        const last = checkQuestion(req, a);
        retryBox(req);
        scrollTo(last);
      } else {
        scrollTo(ctrlEntry);
        nextBtn.focus();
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
    if (!steps.length) reveal("");
    else nextBtn.focus({ preventScroll: true });
  }

  function retryBox(req) {
    const ph = phrases(req);
    const input = el("input", { type: "text", autocomplete: "off", "aria-label": t("newAnswer"), lang: req.language });
    const btn = el("button", { type: "submit", class: "primary small" }, t("checkBtn"));
    const form = el("form", { class: "retry" }, input, btn);
    const node = entry("", "retry-entry", ph.retry ? el("p", { class: "lead" }, ph.retry) : null, form);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = input.value.trim();
      if (!v || state.busy) { input.focus(); return; }
      node.remove();
      state.session.attempt += 1;
      studentLine(req, v, state.session.attempt);
      await runAttempt(req, v, false);
    });
    return node;
  }

  function success(req, answer) {
    const ph = phrases(req);
    state.session.done = true;
    const node = entry("✓", "success",
      el("p", { class: "say" }, ph.success(nameOf())),
      el("p", { class: "answer", lang: req.language }, answer));
    scrollTo(node);
  }

  /* ------------------------------------------------------------ старт */

  async function init() {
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
