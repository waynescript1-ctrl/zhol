/* Страница репетитора. Без сборки и без внешних библиотек.
   Профиль и настройки — в localStorage. Занятие, включая незаконченный разбор, — в sessionStorage
   (только эта вкладка): перезагрузка страницы возвращает разбор на то же место.

   Разбор задачи хранится как журнал событий (x.log):
     ans      — ответ (example: подставлен пример ошибки; thought: как думал перед ответом)
     res      — ответ репетитора на последний ответ ученика (data, correct, mode, ms)
     hint     — открыта ещё одна подсказка (режим «Сократ»)
     thought  — мысль ученика между подсказками
     reply    — ответ ученика на проверочный вопрос
     skip, takeaway, unclear
   Лист с диалогом целиком собирается из журнала (replay), а поля ввода внизу листа (tail)
   вычисляются из состояния задачи. Поэтому восстановление после перезагрузки и живой разбор
   рисуются одним и тем же кодом. */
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
  const DEBUG = new URLSearchParams(location.search).get("debug") === "1";
  /* Режим учителя: /?teacher=1 (ссылка из кабинета учителя). Только в нём на главной видны
     «Задача учителя» (вкладка с полем верного ответа) и «История занятия» с «Итогом для учителя».
     Запоминается в sessionStorage этой вкладки — до её закрытия; /?teacher=0 — выключить сразу.
     Без него ученик видит только задачи из списка. Скрытие — в style.css (.teacher-only). */
  const TEACHER = (() => {
    const q = new URLSearchParams(location.search).get("teacher");
    try {
      if (q === "1") sessionStorage.setItem("tutor.teacher", "1");
      else if (q === "0") sessionStorage.removeItem("tutor.teacher");
      return sessionStorage.getItem("tutor.teacher") === "1";
    } catch (e) { return q === "1"; }
  })();
  document.documentElement.classList.toggle("teacher", TEACHER);
  document.documentElement.classList.toggle("debug", DEBUG);

  const state = {
    ui: store.get("tutor.ui", "kk") === "ru" ? "ru" : "kk",
    profile: store.get("tutor.profile", null),
    mode: store.get("tutor.mode", "explain"), // по умолчанию — «Объяснить»: сразу ошибка, шаги — по кнопке
    source: "sample",
    samples: [],
    picked: false,       // ученик сам выбрал задачу в списке
    unfolded: false,     // телефон: блок выбора задачи раскрыт вручную («изменить»)
    backend: "",
    timings: [],
    busy: false,
    view: "work",
    scroll: null,        // где был ученик до перехода к итогу
    exampleWrong: {},    // id примера → его ответ из набора неверный (можно подставить как пример ошибки)
    exampleFilled: null, // значение, подставленное кнопкой «пример ошибки»
    random: null,        // «Случайная задача»: {id, own} — own: поле оставлено пустым для своего ответа
    similar: null,       // {sampleId, of}: выбрана «похожая задача» к задаче №of
    listLang: null,      // язык, на котором построен список задач
    keepId: null,        // задача на другом языке, выбранная кодом (sampleList)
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

  /* Ответ — это число (или запись с цифрами: 0,61; 7/12; 11100111₂). Слова и эмодзи не отправляем. */
  const hasDigit = (s) => /[0-9₀-₉]/.test(String(s));

  function shorten(s, n) { return s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s; }
  const oneLine = (s) => String(s || "").replace(/\s+/g, " ").trim();

  /* ------------------------------------------------------------ занятие */

  const LESSON_KEY = "tutor.lesson";
  const newLesson = () => ({ v: 2, started: null, tasks: [], shown: null });
  let lesson = sstore.get(LESSON_KEY, null);
  if (!lesson || lesson.v !== 2 || !Array.isArray(lesson.tasks)) lesson = newLesson();
  /* Верный ответ «Задачи учителя» живёт только в памяти страницы (задача → ответ): в sessionStorage,
     localStorage и журнал класса он не попадает. После перезагрузки его нет — открытая задача учителя
     становится «прерванной», а форма предлагает вписать ответ ещё раз (restoreSheet). */
  const customCorrect = new WeakMap();
  const correctOf = (x) => (x && customCorrect.get(x)) || "";
  lesson.tasks.forEach((x) => { if (x && "correct" in x) delete x.correct; }); // запись старого вида
  // черновик занятия — сразу и в журнал класса (web/class.js): вкладку могут закрыть без «Нового занятия»
  const saveLesson = () => { sstore.set(LESSON_KEY, lesson); if (window.JolClass) window.JolClass.draft(lesson); };

  const answersOf = (x) => x.log.filter((e) => e.k === "ans");
  const ownAnswers = (x) => answersOf(x).filter((e) => !e.example);
  const isOpen = (x) => x && x.status === "active";
  const isSolved = (x) => /^solved/.test(x.status || "");

  /* Последний ответ, на который ещё нет ответа репетитора (запрос шёл или упал). */
  function pending(x) {
    for (let i = x.log.length - 1; i >= 0; i--) {
      if (x.log[i].k === "res") return null;
      if (x.log[i].k === "ans") return x.log[i];
    }
    return null;
  }
  function lastTurn(x) {
    for (let i = x.log.length - 1; i >= 0; i--) if (x.log[i].k === "res") return x.log[i];
    return null;
  }
  /* Сколько собственных (не пример) ответов ученика оказались неверными. */
  function wrongOwn(x) {
    let n = 0, last = null;
    x.log.forEach((e) => { if (e.k === "ans") last = e; else if (e.k === "res" && last && !last.example && !e.correct) n++; });
    return n;
  }
  const THOUGHT_MIN = 3; // мысль короче трёх знаков не принимаем
  const hintTotal = (r) => (r && r.data ? 1 + (r.data.hint_steps || []).length : 0);

  function finish(x, status) {
    x.status = status;
    x.ended = Date.now();
    // задача закончена: верхнее поле снова открыто — пустое, старый ответ в нём не остаётся
    if (status !== "interrupted") { $("studentAnswer").value = ""; state.exampleFilled = null; resetTopConf(); }
    saveLesson();
    renderHistory();
  }
  /* Чем кончилась решённая задача. «Сократ» без единой открытой подсказки — «после вопроса,
     без подсказок»; в «Объяснить» разбор ошибки виден сразу — «после подсказок». */
  function solvedStatus(x) {
    const all = answersOf(x);
    // задача уже была в этом занятии (прервана, пропущена, решена): ответ видели — не «с первой попытки»
    if (all.length === 1 && !all[0].example) return x.repeatOf ? "solvedRepeat" : "solvedFirst";
    const turns = x.log.filter((e) => e.k === "res" && !e.correct && e.data);
    if (turns.every((r) => r.mode === "socrates") && !x.log.some((e) => e.k === "hint")) return "solvedNoHints";
    return "solvedAfter";
  }
  /* Пропуск: если после первого ответа были новые — «не решена», иначе — «пропущена». */
  const skipStatus = (x) => (answersOf(x).length > 1 ? "unsolved" : "skipped");

  function startTask(req) {
    const now = Date.now();
    if (!lesson.started) {
      lesson.started = now;
      // имя фиксируется в начале занятия: смена профиля потом не переписывает чужой итог
      if (state.profile) lesson.student = { name: state.profile.name, group: state.profile.group || "", goal: state.profile.goal || "" };
    }
    const prev = lesson.tasks.findIndex((y) => (req.sampleId ? y.sampleId === req.sampleId : y.task === req.task));
    lesson.tasks.push({
      sampleId: req.sampleId || null, subject: req.subject, language: req.language,
      topic: req.topic || "", task: req.task,
      status: "active", started: now, ended: null, takeaway: "", unclear: "",
      repeatOf: prev >= 0 ? prev + 1 : null, log: [],
      // «Закрепить: похожая задача» (web/similar.js): номер задачи, к которой взята похожая
      similarOf: state.similar && req.sampleId && state.similar.sampleId === req.sampleId ? state.similar.of : null,
    });
    state.similar = null;
    lesson.shown = lesson.tasks.length - 1;
    if (!req.sampleId) customCorrect.set(lesson.tasks[lesson.shown], req.correct);
    saveLesson();
    renderHistory();
    return lesson.tasks[lesson.shown];
  }

  function topicLabel(x, lang) {
    if (!x.topic) return UI[lang || state.ui].customTask;
    return (lang || state.ui) === "kk" ? (TOPIC_KK[x.topic] || x.topic) : x.topic;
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
      const res = x.log.filter((e) => e.k === "res");
      answersOf(x).forEach((a, j) => {
        const r = res[j];
        if (j) answers.append(el("span", { class: "arrow", "aria-hidden": "true" }, "→"));
        answers.append(el("span", {
          class: "ans " + (r ? (r.correct ? "ok" : "no") : "wait") + (a.example ? " ex" : ""),
          lang: x.language, title: a.example ? t("exampleTag") : null,
        }, a.text));
      });
      list.prepend(el("li", { class: "h-item st-" + x.status },
        el("div", { class: "h-top" },
          el("span", { class: "h-num" }, `${i + 1}.`),
          el("span", { class: "h-subj" }, `${t("subjects")[x.subject] || ""} · ${t("langs")[x.language] || ""}`),
          x.repeatOf ? el("span", { class: "h-rep", title: t("sumRepeat")(x.repeatOf) }, t("repeatTag")) : null,
          el("span", { class: "badge" }, t("status")[x.status])),
        el("div", { class: "h-task", lang: x.language }, shorten(x.task, 70)),
        x.log.length ? answers : null,
        x.takeaway ? el("div", { class: "h-take", lang: x.language }, "✎ ", x.takeaway) : null,
        x.unclear ? el("div", { class: "h-take", lang: x.language }, "? ", x.unclear) : null));
    });
  }

  /* ------------------------------------------------------------ итог для учителя */

  const pad = (n) => String(n).padStart(2, "0");
  const fmtDate = (ts) => { const d = new Date(ts); return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`; };
  const fmtTime = (ts) => { const d = new Date(ts); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };
  function fmtDur(ms) {
    const s = Math.max(0, Math.round(ms / 1000));
    const m = Math.floor(s / 60);
    return m ? `${m} ${t("minUnit")} ${pad(s % 60)} ${t("sec")}` : `${s} ${t("sec")}`;
  }
  function lastActivity(x) {
    const e = x.log[x.log.length - 1];
    return Math.max(x.started, x.ended || 0, e && e.at ? e.at : 0);
  }
  const asNum = (s) => (/^[-−]?\d+(?:[.,]\d+)?$/.test(String(s).trim())
    ? parseFloat(String(s).trim().replace(",", ".").replace("−", "-")) : null);

  /* Факт, а не оценка: не меньше трёх своих ответов подряд, каждый отличается от прошлого ровно на 1,
     все — десятичные числа (двоичные 11100110 → 11100111 не считаем). Мысли ученика серию не прерывают:
     пометка о том, как менялись ответы, а не о том, что он писал. */
  function guessPairs(x) {
    const runs = [];
    let run = [];
    const close = () => { if (run.length >= 3) runs.push(run.map((a) => a.text).join(" → ")); run = []; };
    x.log.forEach((e) => {
      if (e.k !== "ans" || e.example) return;
      const v = asNum(e.text);
      const decimal = v !== null && !/^[01]{2,}$/.test(e.text.trim());
      const prev = run.length ? asNum(run[run.length - 1].text) : null;
      const step = decimal && prev !== null && Math.abs(Math.abs(v - prev) - 1) < 1e-9;
      if (!step) { close(); run = decimal ? [e] : []; }
      else run.push(e);
    });
    close();
    return runs;
  }

  function taskDetails(x) {
    const res = x.log.filter((e) => e.k === "res");
    const diags = [];
    res.forEach((r) => { if (!r.correct && r.data && r.data.diagnosis && !diags.includes(r.data.diagnosis)) diags.push(r.data.diagnosis); });
    // подсказки за все разборы задачи: «Сократ» — сколько открыто (разбор ошибки — первая подсказка);
    // «Объяснить» — разбор ошибки виден сразу, считаются открытые шаги решения
    const soc = [], exp = [];
    let cur = null;
    x.log.forEach((e) => {
      if (e.k === "res") {
        cur = null;
        if (!e.correct && e.data) {
          if (e.mode === "socrates") { cur = { opened: 0, total: hintTotal(e) }; soc.push(cur); }
          else { cur = { opened: 1, total: hintTotal(e) }; exp.push(cur); }
        }
      } else if (e.k === "hint" && cur) cur.opened++;
    });
    const sum = (list, k) => list.reduce((a, c) => a + c[k], 0);
    const hints = [];
    if (soc.length) hints.push(t("hintsOpened")(sum(soc, "opened"), sum(soc, "total"), soc.length));
    if (sum(exp, "total") > exp.length) hints.push(t("hintsSteps")(sum(exp, "opened") - exp.length, sum(exp, "total") - exp.length, exp.length));
    const thoughts = [];
    x.log.forEach((e) => { if ((e.k === "ans" && e.thought) || e.k === "thought") thoughts.push(e.k === "ans" ? e.thought : e.text); });
    const replies = x.log.filter((e) => e.k === "reply").map((e) => e.text);
    const answers = answersOf(x).map((a) => a.text + (a.example ? ` (${t("exampleTag")})` : "")
      + (!a.example && a.conf && t("conf") ? ` (${t("conf")[a.conf]})` : ""));
    const modes = [...new Set(res.map((r) => r.mode))];
    // путь ученика (web/path.js): подсказки обоих режимов вместе, разбор ошибки — одна из них
    const all = soc.concat(exp);
    const hintNums = all.length ? { opened: sum(all, "opened"), total: sum(all, "total") } : null;
    return {
      diags, hints: hints.join("; "), hintNums, thoughts, replies, answers, modes, guess: guessPairs(x),
      time: fmtDur((isOpen(x) ? Date.now() : (x.ended || lastActivity(x))) - x.started),
    };
  }

  /* Уверенные ошибки задачи: свой ответ с выбором «Точно знаю», оказавшийся неверным (web/confid.js). */
  const sureWrongOf = (x) => (window.JolConf ? window.JolConf.sureWrong(window.JolConf.answersFromLog(x.log)) : 0);
  const sureWrongAll = () => lesson.tasks.reduce((a, x) => a + sureWrongOf(x), 0);

  /* Только факты: что было, сколько раз, чем кончилось. Никаких процентов и оценок. */
  function buildReport() {
    const tasks = lesson.tasks;
    const facts = [];
    const who = lesson.student || state.profile; // ученик, который начал это занятие
    if (who) {
      facts.push([t("sumStudent"), who.name + (who.group ? `, ${who.group}` : "")]);
      if (who.goal) facts.push([t("sumGoal"), who.goal]);
    }
    if (tasks.length) {
      const end = Math.max(...tasks.map(lastActivity));
      facts.push([t("sumDate"), `${fmtDate(lesson.started)}, ${fmtTime(lesson.started)}–${fmtTime(end)}`]);
    }
    facts.push([t("sumTasks"), String(tasks.length)]);
    const statuses = ["solvedFirst", "solvedRepeat", "solvedNoHints", "solvedAfter", "unsolved", "skipped", "interrupted", "active"]
      .map((st) => [t("status")[st], tasks.filter((x) => x.status === st).length, st])
      .filter((r) => r[1] > 0 || ["solvedFirst", "solvedAfter", "unsolved", "skipped"].includes(r[2]));
    facts.push([t("sumAnswers"), String(tasks.reduce((a, x) => a + ownAnswers(x).length, 0))]);
    const examples = tasks.reduce((a, x) => a + answersOf(x).filter((e) => e.example).length, 0);
    if (examples) facts.push([t("sumExamples"), String(examples)]);
    // режим считаем по задачам: в скольких задачах он был использован
    const modes = {};
    tasks.forEach((x) => taskDetails(x).modes.forEach((m) => { modes[m] = (modes[m] || 0) + 1; }));
    const modeText = Object.keys(modes).map((m) => `${t("modeNames")[m] || m} — ${t("tasksN")(modes[m])}`).join("; ");
    if (modeText) facts.push([t("sumModes"), modeText]);

    const topics = [];
    tasks.forEach((x) => {
      const s = `${t("subjects")[x.subject] || x.subject}: ${topicLabel(x)}`;
      if (!topics.includes(s)) topics.push(s);
    });
    const title = (x) => shorten(oneLine(x.task), 90);
    const full = (x) => oneLine(x.task); // в списке задач и в печати условие целиком
    const afterHints = tasks.filter((x) => x.status === "solvedAfter")
      .map((x) => `${full(x)} (${ownAnswers(x).map((a) => a.text).join(" → ")})`);
    const takeaways = tasks.filter((x) => x.takeaway).map((x) => ({ text: x.takeaway, of: title(x), lang: x.language }));
    const unclear = tasks.filter((x) => x.unclear).map((x) => ({ text: x.unclear, of: title(x), lang: x.language }));
    const list = tasks.map((x, i) => {
      const d = taskDetails(x);
      return {
        n: i + 1, task: full(x), lang: x.language, st: x.status, status: t("status")[x.status],
        meta: `${t("subjects")[x.subject] || x.subject} · ${topicLabel(x)} · ${t("langs")[x.language] || x.language}`
          + (x.repeatOf ? ` · ${t("sumRepeat")(x.repeatOf)}` : "") + (x.similarOf ? ` · ${t("similarTag")(x.similarOf)}` : ""),
        d, takeaway: x.takeaway, unclear: x.unclear,
        similar: tasks.map((y, j) => [y, j + 1]).filter(([y]) => y.similarOf === i + 1)
          .map(([y, n]) => (isSolved(y) ? t("similarDone")(n) : t("similarOpen")(n, t("status")[y.status]))),
      };
    });
    return { facts, statuses, topics, afterHints, takeaways, unclear, list };
  }

  /* Строки подробностей по задаче — общие для экрана и текста для копирования. */
  function detailRows(x) {
    const rows = [];
    if (x.d.answers.length) rows.push([t("sumAnswersOf"), x.d.answers.join(" → "), "ans"]);
    x.d.diags.forEach((s) => rows.push([t("sumDiag"), s, "diag"]));
    if (x.d.hints) rows.push([t("sumHints"), x.d.hints]);
    if (x.d.thoughts.length) rows.push([t("sumThoughts"), x.d.thoughts.map((s) => `«${s}»`).join("; "), "quote"]);
    x.d.replies.forEach((s) => rows.push([t("sumReplies"), `«${s}»`, "quote"]));
    if (x.takeaway) rows.push([t("takeawayLabel"), `«${x.takeaway}»`, "quote"]);
    if (x.unclear) rows.push([t("unclearLabel"), `«${x.unclear}»`, "quote"]);
    x.similar.forEach((s) => rows.push([t("sumSimilar"), s, "similar"]));
    rows.push([t("sumTime"), x.d.time]);
    x.d.guess.forEach((p) => rows.push(["!", t("sumGuess")(p), "guess"]));
    return rows;
  }

  /* Данные для пути ученика и QR-кода: только факты занятия, без ответов.
     Вывод ученика («Мой вывод») чистим от всего, что может быть верным ответом: последний ответ
     решённой задачи и верный ответ задачи учителя заменяются на «…». */
  function scrubAnswers(text, secrets) {
    let out = oneLine(text);
    secrets.forEach((sec) => { if (sec) out = out.split(sec).join("…"); });
    const nums = secrets.map(asNum).filter((v) => v !== null);
    return out.replace(/[-−]?\d+(?:[.,]\d+)?/g, (m) => (nums.includes(asNum(m)) ? "…" : m));
  }
  function recap() {
    const who = lesson.student || state.profile;
    const secrets = [];
    lesson.tasks.forEach((x) => {
      if (correctOf(x)) secrets.push(oneLine(correctOf(x)));
      const a = answersOf(x);
      if (isSolved(x) && a.length) secrets.push(oneLine(a[a.length - 1].text));
    });
    return {
      ui: state.ui,
      name: who ? who.name : "",
      group: who ? who.group || "" : "",
      date: lesson.started ? fmtDate(lesson.started) : "",
      tasks: lesson.tasks.map((x, i) => ({
        n: i + 1, topic: topicLabel(x), subjectName: t("subjects")[x.subject] || x.subject,
        status: x.status, attempts: ownAnswers(x).length, hints: taskDetails(x).hintNums,
        takeaway: x.takeaway ? scrubAnswers(x.takeaway, secrets) : "", similarOf: x.similarOf || null,
        confWrong: sureWrongOf(x),
      })),
    };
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

    const rc = empty ? null : recap();
    if (rc && window.JolPath) body.append(window.JolPath.render(rc)); // путь ученика (web/path.js)
    const dl = el("dl", { class: "facts" });
    r.facts.forEach(([k, v]) => dl.append(el("div", null, el("dt", null, k), el("dd", null, v))));
    body.append(dl);
    if (empty) { body.append(el("p", { class: "lesson-empty" }, t("summaryEmpty"))); return; }

    const stat = el("ul", { class: "status-row" });
    r.statuses.forEach(([label, n, st]) => stat.append(el("li", { class: "st-" + st }, el("b", null, String(n)), " ", label)));
    body.append(stat);
    // одна спокойная строка — только если были уверенные ошибки
    const sure = sureWrongAll();
    if (sure) body.append(el("p", { class: "conf-line" }, el("b", null, t("confWrong")(sure)), " ",
      el("span", { class: "conf-note" }, t("confWrongNote"))));
    const qr = window.JolQR && window.JolQR.card(rc); // итог в QR-коде (web/qr.js)
    if (qr) body.append(qr);

    const section = (title, ...kids) => el("section", { class: "lesson-sec" }, el("h3", null, title), ...kids);
    const simpleList = (items) => items.length
      ? el("ul", { class: "plain" }, ...items.map((s) => el("li", null, s)))
      : el("p", { class: "muted" }, t("sumNone"));
    const quoteList = (items) => items.length
      ? el("ul", { class: "plain takeaways" }, ...items.map((x) =>
        el("li", null, el("q", { lang: x.lang }, x.text), el("span", { class: "muted" }, " — ", x.of))))
      : el("p", { class: "muted" }, t("sumNone"));

    body.append(section(t("sumTopics"), simpleList(r.topics)));
    body.append(section(t("sumAfterHints"), simpleList(r.afterHints)));
    body.append(section(t("sumTakeaways"), quoteList(r.takeaways)));
    body.append(section(t("sumUnclear"), quoteList(r.unclear)));

    const ol = el("ol", { class: "task-list" });
    r.list.forEach((x) => {
      const rows = el("dl", { class: "tl-rows" });
      detailRows(x).forEach(([k, v, kind]) => rows.append(el("div", { class: "tl-row" + (kind ? " is-" + kind : "") },
        el("dt", null, kind === "guess" ? "" : k), el("dd", { lang: kind && kind !== "guess" && kind !== "similar" ? x.lang : null }, v))));
      ol.append(el("li", { class: "st-" + x.st },
        el("div", { class: "tl-meta" }, x.meta, el("span", { class: "badge" }, x.status)),
        el("div", { class: "tl-task", lang: x.lang }, x.task),
        rows));
    });
    body.append(section(t("sumTaskList"), ol));
    body.append(el("p", { class: "legend" }, t("sumLegend")));
  }

  function reportText() {
    const r = buildReport();
    const lines = [t("reportHead"), ""];
    r.facts.forEach(([k, v]) => lines.push(`${k}: ${v}`));
    r.statuses.forEach(([label, n]) => lines.push(`  · ${label}: ${n}`));
    const sure = sureWrongAll();
    if (sure) lines.push("", `${t("confWrong")(sure)}. ${t("confWrongNote")}`);
    const block = (title, items) => {
      lines.push("", `${title}:`);
      (items.length ? items : [t("sumNone")]).forEach((s) => lines.push(`  · ${s}`));
    };
    block(t("sumTopics"), r.topics);
    block(t("sumAfterHints"), r.afterHints);
    block(t("sumTakeaways"), r.takeaways.map((x) => `«${x.text}» — ${x.of}`));
    block(t("sumUnclear"), r.unclear.map((x) => `«${x.text}» — ${x.of}`));
    lines.push("", `${t("sumTaskList")}:`);
    r.list.forEach((x) => {
      lines.push(`${x.n}. ${x.task}`, `   ${x.meta}`, `   → ${x.status}`);
      detailRows(x).forEach(([k, v, kind]) => lines.push(kind === "guess" ? `   ! ${v}` : `   ${k}: ${oneLine(v)}`));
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

  function resetLesson() {
    if (state.busy) return;
    if (window.JolClass) window.JolClass.save(lesson); // итог ученика — в журнал класса (web/class.js)
    lesson = newLesson();
    saveLesson();
    clearSheet();
    renderHistory();
    if (state.view === "lesson") renderLesson();
  }
  $("newLessonBtn").addEventListener("click", async () => {
    if (!(await ask(t("newLessonAsk"), t("askClear")))) return;
    resetLesson();
  });

  /* Подтверждение — свой небольшой диалог на языке интерфейса (а не window.confirm). */
  function ask(text, yes, no) {
    const dlg = $("askDlg");
    if (typeof dlg.showModal !== "function") return Promise.resolve(window.confirm(text));
    $("askText").textContent = text;
    $("askYes").textContent = yes;
    $("askNo").textContent = no || t("askNo");
    dlg.returnValue = "";
    return new Promise((resolve) => {
      dlg.addEventListener("close", () => resolve(dlg.returnValue === "yes"), { once: true });
      dlg.showModal();
      $("askNo").focus();
    });
  }

  /* Итог — отдельный экран в истории браузера: «назад» возвращает к задаче на то же место. */
  function showView(v) {
    if (v === state.view) { renderViewChrome(); if (v === "lesson") renderLesson(); return; }
    if (v === "lesson") state.scroll = { y: window.scrollY, page: $("page").scrollTop, side: document.querySelector(".side").scrollTop };
    const inLesson = $("lessonView").contains(document.activeElement);
    state.view = v;
    renderViewChrome();
    if (v === "lesson") { renderLesson(); window.scrollTo(0, 0); $("lessonView").scrollTop = 0; return; }
    // итог закрыт кнопкой «назад» браузера, а фокус был в нём — не терять его на <body>
    if (inLesson) { const b = shown($("lessonBtn")) ? $("lessonBtn") : taskStart(); if (b) b.focus({ preventScroll: true }); }
    const sc = state.scroll;
    if (sc) requestAnimationFrame(() => {
      $("page").scrollTop = sc.page;
      document.querySelector(".side").scrollTop = sc.side;
      window.scrollTo(0, sc.y);
    });
  }
  function renderViewChrome() {
    const v = state.view;
    $("workView").hidden = v !== "work";
    $("lessonView").hidden = v !== "lesson";
    // подпись кнопки — действие («Итог занятия» / «← К задаче»), а не состояние: без aria-pressed;
    // класс is-back — только для вида (web/style.css, web/shell.css)
    $("lessonBtn").classList.toggle("is-back", v === "lesson");
    // на узком телефоне — короткая подпись (web/shell.css); полная остаётся в title и для экранного диктора
    const full = v === "lesson" ? t("backToTask") : t("lessonBtn");
    const short = v === "lesson" ? t("backToTaskShort") : t("lessonBtnShort");
    const arrow = v === "lesson" ? "← " : "";
    $("lessonBtnText").replaceChildren(el("span", { class: "lb-full" }, arrow + full),
      el("span", { class: "lb-short", "aria-hidden": "true" }, arrow + short));
    $("lessonBtn").title = full;
    // подвал — внутри прокручиваемого итога, под листом: на большом экране он не ложится поверх листа
    const foot = document.querySelector(".site-foot");
    if (foot) {
      if (v === "lesson") $("lessonView").append(foot);
      else if (foot.parentNode !== document.body) document.body.insertBefore(foot, $("onboarding"));
    }
  }
  function openLesson() {
    if (state.view === "lesson") return;
    history.pushState({ view: "lesson" }, "", "#summary");
    showView("lesson");
    // фокус — на заголовок итога (как в итоге класса, web/class.js): диктор называет новый экран,
    // а Tab идёт дальше по листу, а не по скрытой теперь форме задачи
    $("lessonTitle").focus({ preventScroll: true });
  }
  function closeLesson() {
    if (history.state && history.state.view === "lesson") history.back();
    else { history.replaceState({ view: "work" }, "", location.pathname + location.search); showView("work"); }
  }
  window.addEventListener("popstate", (e) => showView(e.state && e.state.view === "lesson" ? "lesson" : "work"));
  $("lessonBtn").addEventListener("click", () => (state.view === "lesson" ? closeLesson() : openLesson()));
  $("historyOpen").addEventListener("click", openLesson);

  /* ------------------------------------------------------------ язык интерфейса */

  /* Тема: выбор кнопкой хранится в localStorage; без выбора — как в системе (prefers-color-scheme).
     Атрибут data-theme ставит ещё скрипт в <head>, до отрисовки. Кнопка — переключатель, как на других
     страницах (web/theme.js): подпись постоянная («Тёмная тема»), состояние — в aria-pressed
     (нажата = тёмная тема включена); подпись не меняется вместе с состоянием. */
  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
  const isDark = () => (document.documentElement.dataset.theme || (darkQuery.matches ? "dark" : "light")) === "dark";
  function syncTheme() {
    const b = $("themeBtn");
    const label = t("themeDark");
    b.setAttribute("aria-label", label);
    b.title = label;
    b.setAttribute("aria-pressed", String(isDark()));
    b.querySelector(".theme-label").textContent = label;   // подпись видна только в меню на телефоне
  }
  $("themeBtn").addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("tutor.theme", next); } catch (e) { /* приватный режим */ }
    syncTheme();
  });
  darkQuery.addEventListener("change", syncTheme);

  /* Размер текста (A− / A+ в профиле): 3 шага — множитель --text-scale на :root, на него
     умножается базовый размер шрифта в style.css. Выбор — в localStorage «zhol.textsize»
     (0, 1, 2); скрипт в <head> ставит его ещё до отрисовки. */
  const TEXT_SCALES = ["1", "1.15", "1.3"];
  const TEXT_SIZE_KEY = "zhol.textsize";
  let textSize = (() => {
    try { const v = Number(localStorage.getItem(TEXT_SIZE_KEY)); return v >= 0 && v < TEXT_SCALES.length ? Math.trunc(v) : 0; }
    catch (e) { return 0; }
  })();
  function applyTextSize() {
    const root = document.documentElement;
    if (textSize) root.style.setProperty("--text-scale", TEXT_SCALES[textSize]);
    else root.style.removeProperty("--text-scale");
    root.dataset.textsize = String(textSize);   // для раскладки: на телефоне при крупном тексте карточки тона — столбиком
    $("textSizeName").textContent = t("textSizeNames")[textSize];
    $("textSizeDown").disabled = textSize === 0;
    $("textSizeUp").disabled = textSize === TEXT_SCALES.length - 1;
  }
  function setTextSize(n) {
    textSize = Math.max(0, Math.min(TEXT_SCALES.length - 1, n));
    try { localStorage.setItem(TEXT_SIZE_KEY, String(textSize)); } catch (e) { /* приватный режим */ }
    applyTextSize();
  }
  $("textSizeDown").addEventListener("click", () => setTextSize(textSize - 1));
  $("textSizeUp").addEventListener("click", () => setTextSize(textSize + 1));

  /* Шапка на телефоне (web/shell.css): разделы, ученик, проектор, тема и язык — в меню «☰».
     Esc и нажатие вне меню закрывают его; после Esc фокус возвращается на кнопку меню. */
  const topBar = document.querySelector(".top");
  const menuOpen = () => $("menuBtn").getAttribute("aria-expanded") === "true";
  function setMenu(open, refocus) {
    topBar.classList.toggle("menu-open", open);
    $("menuBtn").setAttribute("aria-expanded", String(open));
    if (open) { const first = $("topMenu").querySelector("a, button"); if (first) first.focus(); }
    else if (refocus) $("menuBtn").focus();
  }
  $("menuBtn").addEventListener("click", () => setMenu(!menuOpen()));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && menuOpen()) setMenu(false, true); });
  document.addEventListener("click", (e) => { if (menuOpen() && !e.target.closest("#topMenu, #menuBtn")) setMenu(false); });
  $("topMenu").addEventListener("click", (e) => { if (e.target.closest("a, #profileChip")) setMenu(false); });
  // Tab из меню (или Shift+Tab с «☰») увёл фокус наружу — меню закрывается, а не висит поверх элемента
  // в фокусе. Без relatedTarget (окно браузера потеряло фокус) меню не трогаем.
  const leaveMenu = (e) => {
    const to = e.relatedTarget;
    if (menuOpen() && to instanceof Element && !to.closest("#topMenu, #menuBtn")) setMenu(false);
  };
  $("topMenu").addEventListener("focusout", leaveMenu);
  $("menuBtn").addEventListener("focusout", leaveMenu);

  /* «Насколько ты уверен?» под верхним полем ответа (web/confid.js): необязательно,
     сбрасывается на новой задаче; на сервер не отправляется — только в журнал занятия. */
  const topConf = window.JolConf ? window.JolConf.widget(state.ui) : null;
  if (topConf) $("studentAnswer").after(topConf.node);
  const resetTopConf = () => { if (topConf) topConf.reset(); };

  function applyUi() {
    document.documentElement.lang = state.ui;
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const v = t(node.dataset.i18n);
      if (typeof v === "string") node.textContent = v;
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((node) => {
      const v = t(node.dataset.i18nAria);
      if (typeof v === "string") node.setAttribute("aria-label", v);
    });
    document.querySelectorAll(".lang-switch button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.lang === state.ui)));
    // «Рус/Қаз» одним нажатием: видимая подпись — на другом языке, и lang — только у неё; имя кнопки
    // для диктора («Переключить на казахский») — на языке интерфейса, как и lang самой кнопки (от <html>)
    const other = state.ui === "ru" ? "kk" : "ru";
    $("langQuick").replaceChildren(el("span", { lang: other }, other === "ru" ? "Рус" : "Қаз"));
    $("langQuick").setAttribute("aria-label", t("langQuick"));
    $("obGoal").placeholder = t("obGoalPh");
    $("studentAnswer").placeholder = answerPh();
    if (topConf) topConf.setLang(state.ui);
    syncRandomNote();
    $("obSubmit").textContent = state.profile ? t("obUpdate") : t("obSave");
    syncTheme();
    applyTextSize();
    for (const opt of $("cSubject").options) opt.textContent = opt.value ? t("subjects")[opt.value] : t("pickSubject");
    for (const opt of $("cLang").options) opt.textContent = t("langNames")[opt.value];
    maskCorrect($("cCorrect").classList.contains("is-masked"));
    if ($("obNameErr").textContent) $("obNameErr").textContent = t("errName");
    renderSamples();
    renderProfile();
    renderBackend();
    renderMetrics();
    renderHistory();
    renderViewChrome();
    if (state.view === "lesson") renderLesson();
    if (!sheet) renderEmpty();
    syncForm();
  }

  /* ------------------------------------------------------------ профиль */

  /* «Пропустить» в знакомстве: анкета больше не открывается сама; заполнить её можно позже —
     кнопка «Профиль» в шапке. Без профиля занятие идёт без имени (named) и без строк ученика в итоге. */
  const OB_SKIP_KEY = "tutor.obSkipped";
  const obSkipped = () => !!store.get(OB_SKIP_KEY, false);
  const needOnboarding = () => !state.profile && !obSkipped();

  function renderProfile() {
    const chip = $("profileChip");
    chip.replaceChildren();
    const hint = state.profile ? t("profileHint") : t("profileFill");
    chip.title = hint;
    chip.setAttribute("aria-label", hint);
    $("obSkip").hidden = !!state.profile;
    if (!state.profile) {
      chip.hidden = !obSkipped();
      chip.append(el("span", { class: "chip-name" }, t("profileEmpty")));
      return;
    }
    chip.hidden = false;
    chip.append(el("span", { class: "chip-avatar", "aria-hidden": "true" }, state.profile.name.charAt(0).toUpperCase()));
    chip.append(el("span", { class: "chip-name" }, state.profile.name));
    if (state.profile.group) chip.append(el("span", { class: "chip-meta" }, state.profile.group));
    // тон («Дос» / «Ұстаз» / «Кратко») — только в профиле: в шапке без пояснения он непонятен
  }

  function setNameError(on) {
    $("obNameErr").textContent = on ? t("errName") : "";
    if (on) $("obName").setAttribute("aria-invalid", "true");
    else $("obName").removeAttribute("aria-invalid");
  }

  function openOnboarding() {
    const p = state.profile || {};
    $("obName").value = p.name || "";
    $("obGroup").value = p.group || "";
    $("obGoal").value = p.goal || "";
    setNameError(false);
    const tone = p.tone || "dos";
    document.querySelectorAll('input[name="tone"]').forEach((r) => { r.checked = r.value === tone; });
    $("obSubmit").textContent = state.profile ? t("obUpdate") : t("obSave");
    const dlg = $("onboarding");
    if (!dlg.open) obOpener = document.activeElement;
    if (typeof dlg.showModal === "function") { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute("open", "");
    $("obName").focus();
  }

  /* Окно знакомства закрыто («Пропустить», «Начать», Esc при заполненном профиле). Браузер возвращает
     фокус туда, где он был до окна; но при входе окно открывается само (фокуса ещё нигде нет), а «Профиль»
     в меню «☰» на телефоне к закрытию уже скрыт — тогда фокус оставался на <body> и первый Tab уходил
     мимо формы. В этих случаях — на кнопку меню (окно открыли из него) или на первое поле задачи. */
  let obOpener = null;
  const shown = (n) => !!n && n.isConnected && !n.disabled && n.getClientRects().length > 0;
  function taskStart() {
    const ids = (state.source === "custom" ? ["cSubject", "cTask"] : ["sampleSelect"]).concat(["taskFold", "studentAnswer", "runBtn"]);
    return ids.map($).find(shown) || null;
  }
  $("onboarding").addEventListener("close", () => {
    const a = document.activeElement;
    const from = obOpener;
    obOpener = null;
    if (a && a !== document.body && !$("onboarding").contains(a) && shown(a)) return;
    const back = from && from.closest && from.closest("#topMenu") && shown($("menuBtn")) ? $("menuBtn") : taskStart();
    if (back) back.focus();
  });

  $("obForm").addEventListener("submit", (e) => {
    const name = $("obName").value.trim();
    if (!name) { e.preventDefault(); setNameError(true); $("obName").focus(); return; }
    const before = state.profile;
    const tone = (document.querySelector('input[name="tone"]:checked') || {}).value || "dos";
    state.profile = { name, group: $("obGroup").value.trim(), goal: $("obGoal").value.trim(), tone };
    store.set("tutor.profile", state.profile);
    renderProfile();
    if (!$("onboarding").showModal) $("onboarding").removeAttribute("open");
    // другой ученик за тем же компьютером: его записи не должны смешиваться с чужими
    if (before && before.name.trim().toLowerCase() !== name.toLowerCase() && lesson.tasks.length) {
      setTimeout(async () => {
        if (!(await ask(t("profileNewLesson"), t("askNewLesson")))) return;
        const s = sheet && sheet.x;
        if (isOpen(s)) finish(s, "interrupted");
        resetLesson();
      }, 0);
    }
  });
  $("obName").addEventListener("input", () => { if ($("obName").value.trim()) setNameError(false); });
  $("onboarding").addEventListener("cancel", (e) => { if (needOnboarding()) e.preventDefault(); });
  $("obSkip").addEventListener("click", () => {
    store.set(OB_SKIP_KEY, true);
    const dlg = $("onboarding");
    if (dlg.open && typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open");
    renderProfile();
  });
  $("profileChip").addEventListener("click", openOnboarding);

  document.querySelectorAll(".lang-switch button").forEach((b) =>
    b.addEventListener("click", () => { state.ui = b.dataset.lang; store.set("tutor.ui", state.ui); applyUi(); }));
  // телефон: язык — одним нажатием прямо в шапке, без меню
  $("langQuick").addEventListener("click", () => { state.ui = state.ui === "ru" ? "kk" : "ru"; store.set("tutor.ui", state.ui); applyUi(); });

  /* ------------------------------------------------------------ сеть и время ответа */

  /* withHeaders — вернуть и заголовки ответа: { data, headers } (нужно разбору: X-Tutor-Source). */
  async function api(path, body, kind, withHeaders) {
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
      const data = await res.json();
      return withHeaders ? { data, headers: res.headers } : data;
    } finally {
      if (kind) {
        state.timings.unshift({ kind, path, ms: performance.now() - started, ok });
        state.timings = state.timings.slice(0, 30);
        renderMetrics();
      }
    }
  }

  /* Время везде одним форматом: 3,1 с; быстрее 0,05 с — «< 0,1 с» (а не «0,0 с»). */
  const fmtSec1 = (ms, lang) => (ms < 50 ? "< 0,1" : (ms / 1000).toFixed(1).replace(".", ",")) + " " + UI[lang || state.ui].sec;
  const fmtSec = (ms) => fmtSec1(ms);
  /* Счётчик ожидания идёт с нуля: 0,0 с, 0,1 с, … */
  const fmtTick = (ms, lang) => (ms / 1000).toFixed(1).replace(".", ",") + " " + UI[lang].sec;

  /* Технический блок (эндпоинты, бэкенд) — только с ?debug=1. */
  function renderMetrics() {
    $("metrics").hidden = !DEBUG;
    if (!DEBUG) return;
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
    $("backendName").textContent = !b ? "" : b === "rule" ? t("backendNote") : `${b}: ${t("backendModel")}`;
    // без модели ответы — шаблоны: говорим об этом прямо и одной фразой везде (под кнопкой, в «Времени ответа», на проекторе)
    $("backendNote").hidden = b !== "rule";
  }

  /* ------------------------------------------------------------ задачи */

  async function loadSamples() {
    const [info, samples] = await Promise.all([api("/demo/info"), api("/demo/samples")]);
    state.backend = info.backend;
    state.samples = samples;
    $("samplesError").hidden = true;
    renderSamples();
    renderBackend();
  }

  /* Список задач не пришёл (сервер выключен, страница открыта из кэша): на месте списка —
     «Сервер не ответил» и «Повторить», а не пустое поле без объяснения. */
  $("samplesRetry").addEventListener("click", async () => {
    const btn = $("samplesRetry");
    btn.disabled = true;
    try {
      await loadSamples();
      if ($("formError").textContent === t("errNet")) $("formError").textContent = "";
      if (!sheet) restoreSheet();
      syncForm();
      $("sampleSelect").focus();
    } catch (e) {
      $("samplesError").hidden = false;
    } finally {
      btn.disabled = false;
    }
  });

  /* Подписи задач в списке. Условие целиком, если оно короче LABEL_MAX; иначе без хвоста
     «Ответ округлите…» / «Жауабын…» (в нём нет чисел задачи) и, если всё ещё длинно, — по целому
     слову с «…». Середину с числами не режем: числа, которыми похожие задачи отличаются, обычно
     в начале. Если две подписи всё же совпали — у обеих полный текст. Полное условие всё равно
     видно под списком, когда подпись короче (syncTaskText). Чистая функция: проверяется в тестах. */
  const LABEL_MAX = 100;
  function sampleLabels(list) {
    const cut = (task) => {
      const parts = oneLine(task).split(/(?<=[.?!])\s+/);
      let k = parts.length;
      while (k > 1 && /^(ответ|жауаб)/i.test(parts[k - 1])) k--;
      let out = parts.slice(0, k).join(" "), more = k < parts.length;
      if (out.length > LABEL_MAX) {
        const sp = out.lastIndexOf(" ", LABEL_MAX - 1);
        out = out.slice(0, sp > LABEL_MAX / 2 ? sp : LABEL_MAX - 1);
        more = true;
      }
      if (!more) return out;
      out = out.replace(/[\s,;:–—-]+$/, "");
      return out + (/[.?!]$/.test(out) ? " …" : "…");
    };
    const labels = new Map(list.map((s) => [s.id, cut(s.task)]));
    const seen = {};
    labels.forEach((v) => { seen[v] = (seen[v] || 0) + 1; });
    list.forEach((s) => { if (seen[labels.get(s.id)] > 1) labels.set(s.id, oneLine(s.task)); });
    return labels;
  }

  /* В списке — только задачи на языке интерфейса (и задача, которая сейчас в работе на листе,
     если она на другом языке: её нельзя потерять посреди разбора). state.keepId — задача, выбранная
     кодом на другом языке (например, «похожая задача» той же темы); сбрасывается при смене языка. */
  function sampleList() {
    const keep = [state.keepId, sheet && isOpen(sheet.x) ? sheet.x.sampleId : null];
    const list = state.samples.filter((s) => s.language === state.ui || keep.includes(s.id));
    return list.length ? list : state.samples;
  }
  /* Выбрать задачу по id: если её нет в списке (другой язык), список перестраивается с ней. */
  function selectSample(id) {
    const sel = $("sampleSelect");
    if (![...sel.options].some((o) => o.value === id)) { state.keepId = id; renderSamples(); }
    sel.value = id;
  }

  function renderSamples() {
    const sel = $("sampleSelect");
    let keep = sel.value;
    if (state.listLang !== state.ui) { state.listLang = state.ui; state.keepId = null; }
    const list = sampleList();
    const labels = sampleLabels(list);
    sel.replaceChildren();
    for (const subj of ["math", "physics", "chemistry", "informatics"]) {
      const items = list.filter((s) => s.subject === subj);
      if (!items.length) continue;
      const group = el("optgroup", { label: t("subjects")[subj] });
      for (const s of items) group.append(el("option", { value: s.id, lang: s.language }, labels.get(s.id)));
      sel.append(group);
    }
    // пока ученик сам ничего не выбрал или выбранной задачи нет в списке (сменился язык) — первая задача
    const has = (id) => [...sel.options].some((o) => o.value === id);
    if ((!state.picked && !sheet) || !has(keep)) keep = sel.options.length ? sel.options[0].value : "";
    if (keep) sel.value = keep;
    showSample();
  }

  function currentSample() {
    return state.samples.find((s) => s.id === $("sampleSelect").value) || null;
  }

  /* Кнопку «пример ошибки» показываем, только если ответ из набора действительно неверный. */
  function showSample() {
    const s = currentSample();
    $("sampleTask").textContent = s ? s.task : "";
    $("sampleTask").lang = s ? s.language : "";
    syncTaskText();
    if (s && !s.student_answer) state.exampleWrong[s.id] = false; // сервер не отдаёт верный ответ под видом примера
    if (s && state.exampleWrong[s.id] === undefined) {
      state.exampleWrong[s.id] = null;
      api("/demo/check", { sample_id: s.id, student_answer: s.student_answer })
        .then((r) => { state.exampleWrong[s.id] = !r.correct; if (currentSample() === s) { showSample(); revealRun(); } })
        .catch(() => { state.exampleWrong[s.id] = undefined; });
    }
    syncForm();
  }

  /* Полный текст задачи под списком — только если в списке он не виден целиком (сокращён или
     обрезан по ширине поля). Иначе тот же текст был бы на экране дважды. */
  let measureCtx = null;
  function selectCut(sel) {
    const o = sel.selectedOptions[0];
    if (!o || !sel.clientWidth) return false;
    const cs = getComputedStyle(sel);
    measureCtx = measureCtx || document.createElement("canvas").getContext("2d");
    measureCtx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    return measureCtx.measureText(o.text).width > sel.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  }
  function syncTaskText() {
    const s = currentSample(), sel = $("sampleSelect");
    const o = sel.selectedOptions[0];
    $("sampleTask").hidden = !s || (!!o && o.text === oneLine(s.task) && !selectCut(sel));
  }
  window.addEventListener("resize", syncTaskText);

  $("sampleSelect").addEventListener("change", () => {
    state.picked = true;
    if (state.keepId && state.keepId !== $("sampleSelect").value) { state.keepId = null; renderSamples(); }
    if (sheet && !isOpen(sheet.x)) clearSheet(); // прошлый разбор относится к другой задаче
    $("studentAnswer").value = "";
    state.exampleFilled = null;
    clearRandom();
    showSample();
    revealRun();
  });
  /* Большой экран: левая колонка прокручивается сама (style.css, .side). Длинное условие
     (например, Fe₂O₃) уводит «Разобрать» за нижний край — после выбора задачи колонка плавно
     доезжает до кнопки, поле ответа остаётся выше на экране. Ещё раз — когда под полем ответа
     появилась «Подставить пример ошибки» (ответ /demo/check) и сдвинула кнопку. Прокрутка только
     вниз и только если кнопка за краем. Телефон не трогаем: там кнопка прилипает к низу
     (phone.css, #runBtn.dock). */
  function revealRun() {
    const side = document.querySelector(".side");
    if (isPhone() || side.scrollHeight <= side.clientHeight) return;
    const fade = parseFloat(getComputedStyle(side).paddingBottom) || 0;  // растворяющийся нижний край
    const over = $("runBtn").getBoundingClientRect().bottom - (side.getBoundingClientRect().bottom - fade);
    if (over > 0) side.scrollBy({ top: over + 8, behavior: smooth() });
  }
  $("exampleBtn").addEventListener("click", () => {
    const s = currentSample();
    if (!s || state.source !== "sample") return;
    $("studentAnswer").value = s.student_answer;
    state.exampleFilled = s.student_answer;
    $("formError").textContent = "";
    $("runBtn").focus();
  });
  /* «Случайная задача»: любая задача из списка на языке интерфейса. В двух случаях из трёх —
     с неверным ответом из набора (как «Подставить пример ошибки»: сервер отдаёт только ответы,
     которые не совпадают с верным, и это проверено через /demo/check), в одном из трёх — с пустым
     полем: ученик вписывает свой ответ, можно и верный. Верный ответ в браузер не приходит. */
  const answerPh = () => state.source === "custom" ? t("answerPhCustom")
    : state.random && state.random.own ? t("randomOwnPh") : t("answerPh");
  function syncRandomNote() {
    const r = state.random, note = $("randomNote");
    note.hidden = !r || state.source !== "sample";
    note.textContent = r ? t(r.own ? "randomNoteOwn" : "randomNoteWrong") : "";
  }
  function clearRandom() {
    if (!state.random) return;
    state.random = null;
    $("studentAnswer").placeholder = answerPh();
    syncRandomNote();
  }
  async function knownWrong(s) {
    if (!s.student_answer) return false;
    const w = state.exampleWrong[s.id];
    if (w === true || w === false) return w;
    try {
      const r = await api("/demo/check", { sample_id: s.id, student_answer: s.student_answer });
      state.exampleWrong[s.id] = !r.correct;
      return !r.correct;
    } catch (e) { return false; }
  }
  $("randomBtn").addEventListener("click", async () => {
    if (state.busy || state.source !== "sample" || (sheet && isOpen(sheet.x)) || !state.samples.length) return;
    const cur = $("sampleSelect").value;
    const pool = state.samples.filter((s) => s.language === state.ui && s.id !== cur);
    if (!pool.length) return;
    const s = pool[Math.floor(Math.random() * pool.length)];
    const wrong = await knownWrong(s);
    if (state.busy || (sheet && isOpen(sheet.x))) return;
    if (sheet) clearSheet(); // прошлый разбор относится к другой задаче
    selectSample(s.id);
    state.picked = true;
    const own = !wrong || Math.random() < 1 / 3;
    state.random = { id: s.id, own };
    $("studentAnswer").value = own ? "" : s.student_answer;
    state.exampleFilled = own ? null : s.student_answer;
    $("formError").textContent = "";
    $("studentAnswer").placeholder = answerPh();
    showSample();
    syncRandomNote();
    revealRun();
    if (own) $("studentAnswer").focus({ preventScroll: true });
    else $("runBtn").focus({ preventScroll: true });
  });
  /* Enter в поле ответа — то же, что «Разобрать» (проверки и подсказка «Сначала впиши ответ.» — там же). */
  $("studentAnswer").addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    if (!$("runBtn").disabled) $("runBtn").click();
  });
  $("studentAnswer").addEventListener("input", () => {
    if ($("studentAnswer").value.trim() !== state.exampleFilled) state.exampleFilled = null;
    $("formError").textContent = "";
    $("studentAnswer").removeAttribute("aria-invalid");
    syncForm();
  });

  /* Верный ответ учителя набирается под маской (ученик может стоять рядом); «показать» — проверить, что вписано. */
  function maskCorrect(on) {
    $("cCorrect").classList.toggle("is-masked", on);
    $("cCorrectShow").setAttribute("aria-pressed", String(!on));
    $("cCorrectShow").textContent = on ? t("showAnswer") : t("hideAnswer");
  }
  $("cCorrectShow").addEventListener("click", () => maskCorrect(!$("cCorrect").classList.contains("is-masked")));
  ["cTask", "cCorrect", "cSubject"].forEach((id) => $(id).addEventListener("input", () => { $("formError").textContent = ""; }));
  // «••••» поверх поля — только когда в нём что-то вписано; длина маски от числа знаков не зависит
  const syncDots = () => $("cCorrectBox").classList.toggle("filled", !!$("cCorrect").value);
  $("cCorrect").addEventListener("input", syncDots);
  $("cSubject").addEventListener("change", () => { $("cSubject").removeAttribute("aria-invalid"); $("formError").textContent = ""; });

  function setSource(src) {
    if (!TEACHER) src = "sample"; // у ученика вкладки «Задача учителя» нет
    if (sheet && isOpen(sheet.x)) return;
    if (src !== state.source && sheet) clearSheet();
    state.source = src;
    $("sampleBox").hidden = src !== "sample";
    $("customBox").hidden = src !== "custom";
    [["srcSample", "sample"], ["srcCustom", "custom"]].forEach(([id, v]) => {
      $(id).setAttribute("aria-selected", String(src === v));
      $(id).tabIndex = src === v ? 0 : -1;
    });
    $("studentAnswer").value = "";
    state.exampleFilled = null;
    // во вкладке учителя ответ вписывает взрослый — подпись не «Твой ответ», а «Ответ ученика»
    const lab = document.querySelector("label[for=studentAnswer]");
    lab.dataset.i18n = src === "custom" ? "studentAnswerCustom" : "studentAnswer";
    lab.textContent = t(lab.dataset.i18n);
    state.random = null;
    $("studentAnswer").placeholder = answerPh();
    syncRandomNote();
    if (!sheet) renderEmpty();
    if (src === "sample") showSample();
    else if (!$("cTask").value.trim()) $("cLang").value = state.ui;
    syncForm();
  }
  /* Вкладка во время разбора не заперта: спрашиваем, закончить ли текущую задачу (она станет «прервана»,
     как при «Новой задаче»), и переключаем. */
  async function switchSource(src) {
    if (src === state.source || state.busy) return;
    if (sheet && isOpen(sheet.x)) {
      if (!(await ask(t("switchAsk"), t("switchYes"), t("switchNo")))) {
        $(state.source === "sample" ? "srcSample" : "srcCustom").focus();
        return;
      }
      if (state.busy) return;
      if (sheet && isOpen(sheet.x)) interruptTask();
    }
    setSource(src);
  }
  $("srcSample").addEventListener("click", () => switchSource("sample"));
  $("srcCustom").addEventListener("click", () => switchSource("custom"));

  function setMode(mode) {
    state.mode = mode;
    store.set("tutor.mode", mode);
    document.querySelectorAll(".mode-switch button").forEach((b) => {
      b.setAttribute("aria-checked", String(b.dataset.mode === mode));
      b.tabIndex = b.dataset.mode === mode ? 0 : -1;
    });
  }
  document.querySelectorAll(".mode-switch button").forEach((b) =>
    b.addEventListener("click", () => setMode(b.dataset.mode)));

  /* Телефон: «Разобрать» прилипает к низу экрана (web/phone.css, #runBtn.dock) только после того,
     как выбор режима «Объяснить / Сократ» целиком побывал на экране, и никогда не ложится на него:
     пока выбор режима в нижней полосе экрана (там, где липкая кнопка), кнопка стоит на своём месте.
     Иначе ученик жмёт «Разобрать», не видя, что режим можно выбрать. */
  (function dockRunButton() {
    const sw = document.querySelector(".mode-switch"), btn = $("runBtn");
    const ZONE = 96;   // нижние 96 px экрана — место липкой кнопки
    let seen = false;
    // «увидел» — только при прокрутке: при загрузке панель ещё короткая (список задач не пришёл)
    const check = (e) => {
      const r = sw.getBoundingClientRect(), h = innerHeight;
      if (e && e.type === "scroll" && r.bottom <= h - ZONE) seen = true;
      btn.classList.toggle("dock", seen && !(r.top < h && r.bottom > h - ZONE));
    };
    addEventListener("scroll", check, { passive: true });
    addEventListener("resize", () => check());
    /* Режим выбран, а выбор режима стоит в нижней полосе (360×740: сразу под ним край экрана) —
       страница чуть доезжает вверх, выбор режима выходит из полосы, и «Разобрать» видна под ним
       или прилипает к низу. Ученику не нужно догадываться, что надо прокрутить. */
    sw.addEventListener("click", () => {
      seen = true;
      const r = sw.getBoundingClientRect(), over = r.bottom - (innerHeight - ZONE);
      if (isPhone() && over > 0 && r.top < innerHeight) scrollBy({ top: over + 8, behavior: smooth() });
      check();
    });
  })();

  /* Стрелки ←/→ (и ↑/↓) внутри групп вкладок и режимов. */
  function arrowNav(container, selector, activate) {
    container.addEventListener("keydown", (e) => {
      const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (!d) return;
      const items = [...container.querySelectorAll(selector)].filter((b) => !b.disabled);
      const i = items.indexOf(document.activeElement);
      if (i < 0 || !items.length) return;
      e.preventDefault();
      const next = items[(i + d + items.length) % items.length];
      next.focus();
      activate(next);
    });
  }
  arrowNav(document.querySelector(".source-switch"), "[role=tab]", (b) => switchSource(b.dataset.src));
  arrowNav(document.querySelector(".mode-switch"), "[role=radio]", (b) => setMode(b.dataset.mode));

  /* Пока задача не закончена, верхняя форма закрыта: нельзя подменить задачу или вписать
     ответ «с первой попытки». Кнопка становится «Новая задача» (текущая — «прервана»). */
  function syncForm() {
    const active = !!(sheet && isOpen(sheet.x));
    const customShown = !!(sheet && !sheet.x.sampleId);
    ["sampleSelect", "studentAnswer", "exampleBtn", "randomBtn", "cSubject", "cLang", "cTask", "cCorrect", "cCorrectShow"]
      .forEach((id) => { $(id).disabled = active || state.busy; });
    // вкладки во время разбора открыты: нажатие спросит, закончить ли текущую задачу (switchSource)
    ["srcSample", "srcCustom"].forEach((id) => { $(id).disabled = state.busy; });
    // во время разбора свой выбор уверенности — у поля нового ответа на листе; верхний блок скрыт,
    // чтобы на экране не было двух одинаковых вопросов. Задача закончена — он снова на месте
    if (topConf) { topConf.disable(active || state.busy); topConf.node.hidden = active; }
    // «пример ошибки» — только во вкладке «Из списка» (у задачи учителя нет «типичной ошибки» из набора),
    // только если ответ из набора действительно неверный и только пока задача не в работе
    const s = currentSample();
    $("exampleBtn").hidden = active || state.busy || state.source !== "sample" || !(s && state.exampleWrong[s.id] === true);
    $("randomBtn").hidden = active || state.busy || state.source !== "sample" || !state.samples.length;
    $("cCorrectBox").hidden = customShown;
    $("cCorrectMask").hidden = !customShown;
    // задача закончена и на листе её конец: главная кнопка там («Следующая задача»), «Разобрать» приглушена
    const quiet = active || (!!sheet && !$("studentAnswer").value.trim());
    const btn = $("runBtn");
    btn.disabled = state.busy;
    btn.classList.toggle("is-busy", state.busy);
    btn.classList.toggle("primary", !quiet || state.busy);
    btn.classList.toggle("ghost", quiet && !state.busy);
    btn.classList.toggle("run-new", active && !state.busy);
    btn.textContent = state.busy ? t("running") : active ? t("newTask") : t("run");
    syncFold();
  }

  /* Телефон: после «Разобрать» выбор задачи и условие сворачиваются в строку «Задача: … · изменить»
     (web/style.css, .task-panel.folded — только на узком экране); нажатие раскрывает их обратно. */
  function syncFold() {
    const x = sheet && sheet.x;
    const fold = !!x && !state.unfolded;
    document.querySelector(".task-panel").classList.toggle("folded", fold);
    $("taskFold").hidden = !fold;
    if (fold) {
      $("taskFoldText").textContent = shorten(x.task.replace(/\s+/g, " "), 60);
      $("taskFoldText").lang = x.language;
    }
  }
  $("taskFold").addEventListener("click", () => {
    state.unfolded = true;
    syncFold();
    const tab = TEACHER ? $(state.source === "sample" ? "srcSample" : "srcCustom") : $("sampleSelect");
    tab.focus({ preventScroll: true });
    tab.scrollIntoView({ block: "nearest" });
  });

  /* Запрос текущей задачи. Для примера из списка верного ответа в браузере нет:
     разбор идёт через /demo/tutor по id, задача учителя — напрямую через POST /tutor. */
  function buildRequest() {
    const student = $("studentAnswer").value.trim();
    if (state.source === "sample") {
      const s = currentSample();
      if (!s || !student) return null;
      return { sampleId: s.id, subject: s.subject, topic: s.topic, language: s.language, task: s.task, student };
    }
    const task = $("cTask").value.trim();
    // поле верного ответа очищается после «Разобрать»; та же задача ещё раз — ответ из памяти страницы
    const same = sheet && !sheet.x.sampleId && sheet.x.task === task ? correctOf(sheet.x) : "";
    const correct = $("cCorrect").value.trim() || same;
    if (!task || !correct || !student) return null;
    return { subject: $("cSubject").value, topic: "", language: $("cLang").value, task, correct, student };
  }
  const reqOf = (x) => ({ sampleId: x.sampleId, subject: x.subject, language: x.language, topic: x.topic, task: x.task, correct: correctOf(x) });

  /* Разбор и его источник: { body, source }. */
  async function askTutor(req, student) {
    const r = req.sampleId
      ? await api("/demo/tutor", { sample_id: req.sampleId, student_answer: student }, "tutor", true)
      : await api("/tutor", {
        subject: req.subject, language: req.language, task: req.task,
        correct_answer: req.correct, student_answer: student,
      }, "tutor", true);
    return { body: r.data, source: tutorSource(r.headers) };
  }

  /* Откуда разбор: model — дообученная модель, reference — эталонные разборы train.csv, template — шаблон.
     Только по заголовкам (тело ответа — строго три поля): X-Tutor-Source, если он есть;
     иначе X-Tutor-Fallback: 1 — шаблон, без него — модель. Пока POST /tutor ставит только
     X-Tutor-Fallback, эталон по нему показывается как шаблон. */
  const SOURCES = ["model", "reference", "template"];
  function tutorSource(headers) {
    const head = String((headers && headers.get("X-Tutor-Source")) || "").trim().toLowerCase();
    if (SOURCES.includes(head)) return head;
    return headers && headers.get("X-Tutor-Fallback") === "1" ? "template" : "model";
  }
  /* Метка источника у разбора на листе — на языке интерфейса; пояснение — в title и для диктора. */
  const SOURCE_KEYS = { model: ["srcModel", "srcModelNote"], reference: ["srcRef", "srcRefNote"], template: ["srcTpl", "srcTplNote"] };
  function sourceTag(r) {
    const keys = r && SOURCE_KEYS[r.src];
    if (!keys) return null;
    const note = t(keys[1]);
    return el("span", { class: "src-tag", lang: state.ui, title: note, "data-src": r.src },
      t(keys[0]), el("span", { class: "visually-hidden" }, " — " + note));
  }

  function checkAnswer(req, student) {
    const body = req.sampleId ? { sample_id: req.sampleId, student_answer: student }
      : { correct_answer: req.correct, student_answer: student };
    return api("/demo/check", body, "check");
  }

  /* ------------------------------------------------------------ лист с диалогом */

  const dialog = $("dialog");
  let sheet = null; // что сейчас на листе: {x, own, answers, turn, revealed, replied, list, error}

  function renderEmpty() {
    // во вкладке учителя задачу не выбирают, а вписывают; «слева» — на широком экране, «выше» — на телефоне
    const text = state.source === "custom"
      ? el("p", null, el("span", { class: "on-wide" }, t("emptyCustomWide")), el("span", { class: "on-narrow" }, t("emptyCustomNarrow")),
        " ", t("emptyCustomNote"))
      : el("p", null, t("emptyPage"));
    // приветствие: тёмный баннер с синим пятном и тремя шагами пути (01 ошибка — 02 подсказки — 03 ответ),
    // под ним заголовок и одна строка пояснения
    const hero = el("div", { class: "hero" },
      el("p", { class: "hero-name", "aria-hidden": "true" }, "Жол"),
      el("p", { class: "hero-status" }, t("heroStatus")));
    const steps = el("ol", { class: "hero-steps" });
    (t("welcomeSteps") || []).forEach(([title, sub], i) => steps.append(el("li", null,
      el("span", null, el("span", { class: "hero-step-n" }, `0${i + 1}`), ` ${title}`), el("small", null, sub))));
    hero.append(steps);
    text.classList.add("welcome-lead");
    dialog.removeAttribute("lang"); // приветствие — на языке интерфейса (lang у <html>)
    dialog.replaceChildren(el("div", { class: "empty welcome" },
      hero, el("p", { class: "welcome-title" }, t("welcomeTitle")), text));
  }


  const ph = (lang) => TONE[lang][toneOf()];

  function makeEntry(mark, kind, ...children) {
    return el("div", { class: "entry " + (kind || "") },
      el("span", { class: "mark", "aria-hidden": "true" }, mark || ""),
      el("div", { class: "body" }, ...children));
  }
  /* Запись диалога (до полей ввода внизу листа). */
  function add(mark, kind, ...children) {
    const node = makeEntry(mark, kind, ...children);
    const firstTail = dialog.querySelector(".tail");
    dialog.insertBefore(node, firstTail);
    if (sheet && !sheet.added) sheet.added = node;
    return node;
  }
  /* Поле ввода внизу листа; пересобирается из состояния задачи. */
  function tail(mark, kind, ...children) {
    const node = makeEntry(mark, "tail " + (kind || ""), ...children);
    dialog.append(node);
    return node;
  }
  const clearTail = () => dialog.querySelectorAll(".tail").forEach((n) => n.remove());

  function say(text, cls, lang) { return text ? el("p", { class: cls || "say", lang: lang || null }, text) : null; }

  const smooth = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  /* Мобильная раскладка (узкий или низкий экран): прокручивается страница, а не лист. */
  const isPhone = () => window.matchMedia("(max-width: 800px), (max-height: 599.98px)").matches
    || getComputedStyle(document.body).overflowY !== "hidden";

  function scrollTo(node, block) {
    node.scrollIntoView({ behavior: smooth(), block: block || "nearest" });
  }

  /* Телефон, первый ответ репетитора после «Разобрать»: плавно к его началу,
     с запасом на шапку, если она прилипает к верху экрана. */
  function scrollToAnswer(node) {
    if (!node) return;
    const top = document.querySelector(".top");
    const cs = top ? getComputedStyle(top) : null;
    const stuck = cs && (cs.position === "sticky" || cs.position === "fixed") ? top.getBoundingClientRect().height : 0;
    node.style.scrollMarginTop = Math.round(stuck + 12) + "px";
    node.scrollIntoView({ behavior: smooth(), block: "start" });
  }

  /* Показать новое: прокрутить так, чтобы был виден конец (поле ввода),
     но начало (first) не уезжало за верхний край. Если всё помещается — не двигать. */
  function showSpan(first, last, instant) {
    if (!first || !last) return;
    const box = isPhone() ? null : $("page");
    const top = box ? box.getBoundingClientRect().top : 0;
    const height = box ? box.clientHeight : window.innerHeight;
    const toFirst = first.getBoundingClientRect().top - top - 14;
    const toLast = last.getBoundingClientRect().bottom - top - height + 18;
    const delta = Math.min(toFirst, toLast);
    if (delta > 0) (box || window).scrollBy({ top: delta, behavior: instant ? "auto" : smooth() });
  }

  /* «Читать вслух» у разбора репетитора (window.speechSynthesis). Кнопка есть, только если
     в браузере есть голос для языка разбора (ru-* для ru, kk-* для kk); голоса нет — нет и кнопки.
     Читается только то, что уже на листе (разбор, шаги, проверочный вопрос); верного ответа
     в разборе нет, и сюда он не добавляется. Повторное нажатие — стоп. */
  const synth = "speechSynthesis" in window && typeof window.SpeechSynthesisUtterance === "function" ? window.speechSynthesis : null;
  function voiceFor(lang) {
    if (!synth) return null;
    const want = String(lang || "").toLowerCase();
    return synth.getVoices().find((v) => {
      const vl = String(v.lang || "").toLowerCase().replace("_", "-");
      return vl === want || vl.startsWith(want + "-");
    }) || null;
  }
  let speaking = null;   // кнопка, чей текст сейчас читается
  function stopSpeech() {
    if (!synth) return;
    const b = speaking;
    speaking = null;
    synth.cancel();
    if (b) markSpeak(b, false);
  }
  function markSpeak(b, on) {
    const L = UI[b.lang] || UI[state.ui];
    b.setAttribute("aria-pressed", String(on));
    b.querySelector(".speak-label").textContent = on ? L.readStop : L.readAloud;
  }
  /* Текст для чтения: из узлов записи, без самой кнопки. */
  const speakText = (entry) => [...entry.querySelectorAll(".body p, .body li")]
    .map((n) => n.textContent.trim()).filter(Boolean).join(" \n");
  function speak(b) {
    if (speaking === b) { stopSpeech(); return; }
    stopSpeech();
    const voice = voiceFor(b.lang);
    const entries = b.speakEntries ? b.speakEntries() : [];
    const text = entries.map(speakText).filter(Boolean).join(" \n");
    if (!voice || !text) return;
    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice;
    u.lang = voice.lang;
    const done = () => { if (speaking === b) { speaking = null; markSpeak(b, false); } };
    u.onend = done;
    u.onerror = done;
    speaking = b;
    markSpeak(b, true);
    synth.speak(u);
  }
  /* Значок «Читать вслух» — линейный, как значки темы: динамик и волна; при чтении — квадрат «стоп».
     Видимый значок выбирает CSS по aria-pressed у кнопки. */
  const SVG_NS = "http://www.w3.org/2000/svg";
  function speakIcon() {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "speak-icon");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const add = (cls, d) => {
      const path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("class", cls);
      path.setAttribute("d", d);
      svg.appendChild(path);
    };
    add("i-play", "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z");
    add("i-play", "M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11");
    add("i-stop", "M8 8h8v8H8z");
    return svg;
  }
  function speakButton(lang, entries) {
    const b = el("button", { type: "button", class: "ghost speak-btn", lang, "aria-pressed": "false" },
      speakIcon(), el("span", { class: "speak-label" }));
    b.speakEntries = entries;
    b.addEventListener("click", () => speak(b));
    markSpeak(b, false);
    return b;
  }
  /* Поставить кнопку в запись разбора — только если голос для языка есть. */
  function attachSpeak(host, lang, entries) {
    host.dataset.speakLang = lang;
    host.speakEntries = entries;
    syncSpeak(host);
  }
  function syncSpeak(host) {
    const have = host.querySelector(":scope > .body > .speak-btn");
    if (voiceFor(host.dataset.speakLang)) {
      if (!have) host.querySelector(":scope > .body").append(speakButton(host.dataset.speakLang, host.speakEntries));
    } else if (have) {
      if (speaking === have) stopSpeech();
      have.remove();
    }
  }
  // голоса в Chrome приходят не сразу: появились (или пропали) — расставить кнопки заново
  if (synth && synth.addEventListener) synth.addEventListener("voiceschanged", () =>
    dialog.querySelectorAll("[data-speak-lang]").forEach(syncSpeak));
  window.addEventListener("pagehide", stopSpeech);

  function openSheet(x) {
    sheet = { x, own: 0, answers: 0, turn: null, revealed: 0, replied: false, list: null, error: false, added: null };
    // разбор идёт на языке задачи: lang на листе, чтобы экранный диктор читал подписи («Твой ответ»,
    // «Пропустить задачу», «Новый ответ») с верным произношением и в kk-интерфейсе
    dialog.lang = x.language;
    stopSpeech();
    dialog.replaceChildren();
    greet(x);
    x.log.forEach(renderEvent);
    renderTail();
    syncForm();
  }

  function clearSheet() {
    stopSpeech();
    sheet = null;
    lesson.shown = null;
    saveLesson();
    if (state.source === "custom") { $("cCorrect").value = ""; syncDots(); }
    renderEmpty();
    syncForm();
  }

  function greet(x) {
    const lang = x.language, p = ph(lang);
    const meta = x.topic ? `${UI[lang].subjects[x.subject]} · ${topicLabel(x, lang)}` : UI[lang].subjects[x.subject];
    add("", "greet",
      say(named(p.greet), "say", lang),
      lesson.tasks.indexOf(x) === 0 && state.profile && state.profile.goal && p.goal ? say(p.goal(state.profile.goal), "aside", lang) : null,
      el("div", { class: "task" },
        el("span", { class: "task-meta" }, meta),
        el("p", { class: "task-body", lang }, x.task)));
  }

  /* Новое событие: в журнал, на лист, и пересобрать поля ввода. */
  function addEvent(ev) {
    const x = sheet.x;
    ev.at = ev.at || Date.now();
    x.log.push(ev);
    saveLesson();
    renderHistory();
    clearTail();
    sheet.added = null;
    const before = new Set(dialog.querySelectorAll(".entry"));
    renderEvent(ev);
    renderTail();
    tellNew(ev, before);
    showSpan(sheet.added || dialog.lastElementChild, dialog.lastElementChild);
  }

  /* ------------------------------------------------------------ экранный диктор */

  /* Лист разбора — не «живая» область: поля ввода внизу пересобираются на каждое событие, и диктор
     перечитывал бы форму целиком. Новое он слышит из одной скрытой строки role=status (#srStatus):
     «Думаю…», вердикт, разбор ошибки или вопрос, подсказку, «Записано». Пауза перед следующей
     подсказкой озвучивается своей строкой рядом с кнопкой (web/think.js). */
  function announce(text, lang) {
    const box = $("srStatus");
    const s = oneLine(text);
    if (!box || !s) return;
    if (lang) box.lang = lang; else box.removeAttribute("lang");
    // та же фраза ещё раз подряд — текст всё равно меняется, иначе диктор её не повторит
    box.textContent = box.textContent === s ? s + "\u00A0" : s;
  }
  /* Что сказать о записи листа: реплика репетитора — целиком, без штампа времени и «Читать вслух»;
     у записи ученика (его ответ он только что набрал сам) — только «Записано в итог.», если есть. */
  function spoken(entry) {
    const body = entry.querySelector(":scope > .body");
    if (!body) return "";
    if (entry.classList.contains("student")) {
      const saved = body.querySelector(".saved-note");
      return saved ? saved.textContent : "";
    }
    const copy = body.cloneNode(true);
    copy.querySelectorAll(".stamp, .src-tag, .speak-btn").forEach((n) => n.remove());
    copy.querySelectorAll("p, li, div").forEach((n) => n.append(" "));   // абзацы не слипаются
    return copy.textContent;
  }
  function tellNew(ev, before) {
    let fresh = [...dialog.querySelectorAll(".entry:not(.tail)")].filter((n) => !before.has(n));
    // верный ответ — вердикт; разбор «почему верно» остаётся на листе, целиком его не зачитываем
    if (ev.k === "res" && ev.correct) fresh = fresh.filter((n) => n.classList.contains("success"));
    const parts = fresh.map(spoken);
    // новая подсказка дописана в уже открытый список — её пункт отдельно
    const li = ev.k === "hint" ? dialog.querySelector(".steps li.fresh:last-child") : null;
    if (li && !fresh.some((n) => n.contains(li))) parts.unshift(li.textContent);
    announce(parts.join(" "), sheet.x.language);
  }

  function renderEvent(ev) {
    const x = sheet.x, lang = x.language, L = UI[lang], p = ph(lang);
    if (ev.k !== "hint") {
      sheet.list = null;
      dialog.querySelectorAll("li.fresh").forEach((li) => li.classList.remove("fresh"));
    }
    switch (ev.k) {
      case "ans": {
        sheet.answers += 1;
        if (!ev.example) sheet.own += 1;
        if (ev.thought) add("", "student thought-entry",
          el("span", { class: "label" }, L.howThought), el("span", { class: "answer thought-text", lang }, ev.thought));
        const label = ev.example ? L.exampleTag : sheet.own > 1 ? L.attempt(sheet.own) : L.studentSaid;
        sheet.ansNode = el("span", { class: "answer", lang }, ev.text);
        add("", "student" + (ev.example ? " is-example" : ""), el("span", { class: "label" }, label), sheet.ansNode);
        break;
      }
      case "res": renderTurn(ev); break;
      case "hint": renderHint(); break;
      case "thought": {
        add("", "student thought-entry", el("span", { class: "answer thought-text", lang }, ev.text));
        const more = sheet.turn && sheet.revealed < hintTotal(sheet.turn);
        add("", "note", say(more ? p.thoughtAck : p.thoughtAckEnd, "say", lang));
        break;
      }
      case "reply":
        sheet.replied = true;
        add("", "student reply-saved", el("span", { class: "label" }, L.replyLabel),
          el("span", { class: "answer thought-text", lang }, ev.text), el("span", { class: "saved-note" }, L.saved));
        break;
      case "skip":
        add("→", "note skipped", say(L.skipped, "say", lang));
        break;
      case "takeaway":
        add("✎", "student takeaway-saved", el("span", { class: "label" }, L.takeawayTitle),
          el("span", { class: "answer", lang }, ev.text), el("span", { class: "saved-note" }, L.saved));
        break;
      case "unclear":
        add("?", "student takeaway-saved", el("span", { class: "label" }, L.unclearTitle),
          el("span", { class: "answer", lang }, ev.text), el("span", { class: "saved-note" }, L.saved));
        break;
      default: break;
    }
  }

  /* Ответ репетитора на один ответ ученика. Штамп на полях — реально измеренное время. */
  function renderTurn(r) {
    const x = sheet.x, lang = x.language, L = UI[lang], p = ph(lang);
    sheet.turn = r;
    sheet.revealed = 0;
    sheet.parts = null;
    sheet.replied = false;
    sheet.replyOpen = false;
    // зелёный штамп с «✓» — только у верного ответа; у разбора ошибки — синий, без галочки
    let stamp = r.ms != null ? el("span", { class: "stamp" + (r.correct ? " ok" : ""), lang },
      `${r.correct ? "✓ " : ""}${fmtSec1(r.ms, lang)} · ${L.offline}`) : null;
    if (!r.correct && sheet.ansNode) sheet.ansNode.classList.add("ans-wrong");
    const takeStamp = () => { const s = stamp; stamp = null; return s; };
    if (r.correct) {
      // «Получилось!» — только здесь: сервис сверил ответ с верным (r.correct); ниже — счёт задач темы
      const got = el("p", { class: "got-it", lang }, L.gotIt);
      const progress = topicProgress(x, lang);
      if (sheet.answers === 1) {
        add("✓", "success", takeStamp(), got, say(named(p.already), "say", lang), progress);
        if (r.data) explainBlock(r, true, null);
      } else {
        // ответ ученика уже стоит строкой выше («Попытка N»); не повторяем число под «верно»
        add("✓", "success", takeStamp(), got, say(named(p.success), "say", lang), progress);
      }
      return;
    }
    if (!r.data) { add("!", "error", takeStamp(), say(L.errEmpty, "say", lang)); return; }
    if (sheet.answers > 1) add("", "note", takeStamp(), say(p.notYet, "say", lang));
    // после второй и следующих ошибок — другой вопрос: что изменилось в решении
    if (r.mode === "socrates") add("?", "soc", takeStamp(), sourceTag(r), el("p", { class: "say soc-q", lang }, sheet.own > 1 && p.socAgain ? p.socAgain : p.socOpen));
    else explainBlock(r, false, takeStamp());
  }

  /* Сколько задач той же темы (и предмета) решено в этом занятии к этой задаче включительно:
     задачи до неё — по их итогу, сама она — решена (её ответ только что сверен как верный).
     Повтор той же задачи считается один раз. У своей задачи темы нет — строки нет. */
  function topicProgress(x, lang) {
    if (!x.topic) return null;
    const upto = lesson.tasks.indexOf(x);
    const seen = new Set();
    lesson.tasks.forEach((y, i) => {
      if (y.topic !== x.topic || y.subject !== x.subject) return;
      if (y === x || (i < upto && isSolved(y))) seen.add(y.sampleId || y.task);
    });
    return el("p", { class: "topic-progress", lang }, UI[lang].topicSolved(topicLabel(x, lang), seen.size));
  }

  /* Разбор уже начинается со своей подводки с двоеточием («Жауабың дұрыс емес: …») —
     тогда своя подводка не нужна, иначе два двоеточия подряд. */
  const ownLead = (d) => /^[^.!?:]{1,40}:/.test(String(d || "").trim());
  /* Подводка-вердикт в начале разбора («Ответ неверный:», «Жауабың дұрыс емес:») на листе ученика
     заменяется мягкой подводкой тона («Давай разберём…» / «Талдап көрейік…»); остальной текст разбора —
     как вернул сервис. В блоке JSON и в итоге занятия текст не меняется. */
  const VERDICT_LEAD = /^\s*(?:ответ\s+неверн(?:ый|о)|неверно|жауабың\s+(?:дұрыс\s+емес|қате)|дұрыс\s+емес)\s*[:.,!—–-]\s*/iu;
  const softDiag = (d) => {
    const text = String(d || "");
    const rest = text.replace(VERDICT_LEAD, "");
    return rest.trim() ? rest : text;
  };

  /* «Объяснить»: разбор ошибки виден сразу (это подсказка 1), шаги решения открываются по одному
     кнопкой «Ещё подсказка» (renderHint), проверочный вопрос — после последнего шага.
     Верный ответ (задача уже решена) — разбор «почему верно» целиком: кнопок подсказок после решения нет.
     «Читать вслух» у разбора читает только то, что уже на листе: sheet.parts пополняет renderHint. */
  function explainBlock(r, correct, stamp) {
    const lang = sheet.x.language, p = ph(lang);
    const diag = add(correct ? "" : "!", "diag", stamp, sourceTag(r),
      correct || ownLead(softDiag(r.data.diagnosis)) ? null : el("p", { class: "lead", lang }, p.diagIntro),
      el("p", { class: "model", lang }, correct ? r.data.diagnosis : softDiag(r.data.diagnosis)));
    const parts = [diag];
    const steps = r.data.hint_steps || [];
    if (correct) {
      if (steps.length) {
        const list = el("ol", { class: "steps", lang });
        steps.forEach((h) => list.append(el("li", null, h)));
        parts.push(add("", "path", list));
      }
      sheet.revealed = hintTotal(r);
    } else {
      sheet.revealed = 1;
      sheet.parts = parts;
    }
    if (sheet.revealed >= hintTotal(r)) {
      const check = checkEntry(r);
      if (check) parts.push(check);
    }
    attachSpeak(diag, lang, () => parts.filter((n) => n.isConnected));
  }

  function checkEntry(r) {
    const lang = sheet.x.language;
    if (!r.data || !r.data.check_question) return null;
    return add("?", "check",
      el("p", { class: "lead", lang }, ph(lang).checkIntro),
      el("p", { class: "model", lang }, r.data.check_question));
  }

  /* Подсказка 1 — разбор ошибки, дальше — шаги; в конце — проверочный вопрос. В «Сократе» по кнопке
     открывается и разбор; в «Объяснить» он уже на листе (explainBlock), по кнопке идут только шаги. */
  function renderHint() {
    const r = sheet.turn;
    if (!r || !r.data) return;
    const lang = sheet.x.language, p = ph(lang);
    const explain = r.mode !== "socrates";
    const steps = r.data.hint_steps || [];
    const total = hintTotal(r);
    if (sheet.revealed >= total) return;
    sheet.revealed += 1;
    const i = sheet.revealed;
    if (!sheet.list) {
      sheet.list = el("ol", { class: "steps reveal", lang });
      // номер на полях продолжается, если список прервала мысль ученика: «03», а не снова «01»
      sheet.list.style.counterReset = `hint ${explain ? i - 2 : i - 1}`;
      if (explain) {
        const pathEntry = add("", "path", i === 2 ? el("p", { class: "lead", lang }, p.stepsIntro) : null, sheet.list);
        if (sheet.parts) sheet.parts.push(pathEntry);
      } else {
        const pathEntry = add("", "path", sheet.list);
        attachSpeak(pathEntry, lang, () => [pathEntry]);   // читает только уже открытые подсказки
      }
    }
    sheet.list.querySelectorAll("li.fresh").forEach((li) => li.classList.remove("fresh"));
    const lead = i === 1 ? p.diagIntro : TONE[lang].step(i - 1, steps.length, toneOf());
    const text = i === 1 ? softDiag(r.data.diagnosis) : steps[i - 2];
    const li = el("li", { class: "fresh" });
    if (lead && !(i === 1 && ownLead(text))) li.append(el("span", { class: "step-lead" }, lead), " ");
    li.append(text);
    sheet.list.append(li);
    if (i === total) {
      const check = checkEntry(r);
      if (check && explain && sheet.parts) sheet.parts.push(check);
      sheet.list = null;
    }
  }

  /* «Что вернул сервис (JSON)»: ответ POST /tutor (или /demo/tutor для задачи из списка) без правок.
     В нём только diagnosis, hint_steps, check_question — верного ответа там нет. Показывается
     в режиме проектора, под показом (?tour=1) и по ?json=1. */
  const jsonOn = () => document.documentElement.classList.contains("projector")
    || ["json", "tour"].some((k) => new URLSearchParams(location.search).get(k) === "1");
  function jsonBox() {
    if (!sheet || !sheet.raw || !jsonOn()) return;
    const L = UI[state.ui];
    const box = el("details", { class: "json-box", lang: state.ui },   // блок JSON — на языке интерфейса
      el("summary", null, L.jsonTitle, el("code", { class: "json-path" }, "POST " + sheet.raw.path)),
      el("p", { class: "json-note" }, L.jsonNote),
      el("pre", { class: "json-pre", tabindex: "0" }, JSON.stringify(sheet.raw.body, null, 2)));
    if (sheet.jsonOpen) box.open = true;
    box.addEventListener("toggle", () => { if (sheet) sheet.jsonOpen = box.open; });
    tail("", "json-entry", box);
  }

  // проектор включили или выключили — блок JSON появляется или убирается сразу
  new MutationObserver(() => {
    const on = jsonOn();
    if (sheet && !state.busy && on !== !!dialog.querySelector(".json-entry")) renderTail();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });

  /* Поля ввода внизу листа — из состояния задачи; блок JSON (если включён) — последним, под ними. */
  function renderTail() {
    if (state.busy) return; // внизу листа сейчас «Думаю…»
    clearTail();
    if (!sheet) return;
    renderInputs();
    jsonBox();
  }
  function renderInputs() {
    const x = sheet.x;
    if (pending(x)) { if (sheet.error && isOpen(x)) errorBox(); return; }
    const r = lastTurn(x);
    if (isSolved(x)) {
      if (r && r.data && r.data.check_question && !sheet.replied && sheet.answers === 1) replyBox();
      if (!x.takeaway) takeawayBox();
      nextBox();
      return;
    }
    if (x.status === "skipped" || x.status === "unsolved") {
      if (!x.unclear) unclearBox();
      nextBox();
      return;
    }
    if (!isOpen(x) || !r) return;
    if (!r.data) { retryBox(); return; }
    const total = hintTotal(r);
    const complete = sheet.revealed >= total;
    if (!complete) socControls(r, total);
    // одно главное действие — новый ответ; ниже, тише — необязательные поля:
    // мысль между подсказками (не со 2-й ошибки: там «Мой ход мысли» уже в форме ответа)
    // и ответ на проверочный вопрос (за ссылкой)
    retryBox();
    if (!complete && wrongOwn(x) < 2) thoughtBox();
    if (complete && r.data.check_question && !sheet.replied) replyBox();
  }

  /* Куда поставить курсор после нового события: следующая подсказка, иначе — новый ответ.
     На сенсорном экране в текстовые поля не прыгаем: клавиатура закрыла бы только что
     появившийся разбор. */
  function focusTail() {
    const b = dialog.querySelector(".tail .next")
      || dialog.querySelector(".tail.retry-entry textarea") || dialog.querySelector(".tail.retry-entry input")
      || dialog.querySelector(".tail textarea") || dialog.querySelector(".tail .next-task");
    if (!b) return;
    if (b.matches("input, textarea") && window.matchMedia("(pointer: coarse)").matches) return;
    b.focus({ preventScroll: true });
  }

  function fieldError(id) { return el("p", { class: "field-error", role: "alert", id }); }
  let uid = 0;
  const nextId = (p) => `${p}-${++uid}`;

  /* Кнопка следующей подсказки и счётчик. «Сократ» считает подсказки (разбор ошибки — первая),
     «Объяснить» — шаги решения (разбор уже на листе). */
  function socControls(r, total) {
    const x = sheet.x, lang = x.language, L = UI[lang], p = ph(lang);
    const off = r.mode === "socrates" ? 0 : 1;
    const nextBtn = el("button", { type: "button", class: "next", lang }, sheet.revealed ? p.next : p.hintBtn);
    // счётчик создаётся заново на каждый шаг: не «живой» — новую подсказку диктор слышит из #srStatus
    const counter = el("span", { class: "soc-count" }, `${sheet.revealed - off} / ${total - off}`);
    tail("", "controls", el("div", { class: "soc-controls" }, nextBtn, counter));
    // «Подумай» (web/think.js): перед 2-й и следующими подсказками — пауза от открытия прошлой;
    // мысль, записанная после подсказки, паузу снимает
    if (sheet.revealed && window.JolThink) {
      let since = 0;
      x.log.forEach((e) => { if (e.k === "hint") since = e.at || 0; else if (e.k === "thought" || e.k === "res") since = 0; });
      window.JolThink.gate(nextBtn, since, lang);
    }
    nextBtn.addEventListener("click", () => {
      if (state.busy || (window.JolThink && window.JolThink.waiting(nextBtn))) return;
      addEvent({ k: "hint" });
      focusTail(); // после последней подсказки — в поле «Новый ответ»
    });
  }

  /* Необязательная мысль между подсказками — ниже и тише поля нового ответа, чтобы главное действие было одно. */
  function thoughtBox() {
    const x = sheet.x, lang = x.language, L = UI[lang];
    const thoughtId = nextId("thought"), thoughtErrId = nextId("thought-err");
    const thought = el("input", { type: "text", id: thoughtId, placeholder: L.thoughtPh, maxlength: "200", lang,
      "aria-describedby": thoughtErrId });
    const sendBtn = el("button", { type: "submit", class: "ghost" }, L.send);
    const form = el("form", { class: "thought" }, thought, sendBtn);
    const thoughtErr = fieldError(thoughtErrId);
    // свёрнуто в одну тихую строку: главное действие на экране — новый ответ
    thought.setAttribute("aria-label", L.thoughtLabel);
    const more = el("details", { class: "thought-more" },
      el("summary", { class: "opt-label" }, L.thoughtLabel, el("span", { class: "opt" }, ` · ${L.optional}`)),
      form, thoughtErr);
    more.addEventListener("toggle", () => { if (more.open) thought.focus(); });
    tail("", "thought-entry-box", more);
    thought.addEventListener("input", () => { thoughtErr.textContent = ""; thought.removeAttribute("aria-invalid"); });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = oneLine(thought.value);
      if (!v) { thought.focus(); return; }
      if (v.length < THOUGHT_MIN) { thoughtErr.textContent = L.thoughtShort; thought.setAttribute("aria-invalid", "true"); thought.focus(); return; }
      addEvent({ k: "thought", text: v });
      focusTail();
    });
  }

  function retryBox() {
    const x = sheet.x, lang = x.language, L = UI[lang], p = ph(lang);
    // со 2-го неверного ответа — поле «Мой ход мысли» над ответом; необязательное: пустое не мешает проверке
    const needThought = wrongOwn(x) >= 2;
    const errId = nextId("retry-err"), thoughtErrId = nextId("thought-err");
    const thought = needThought ? el("textarea", { rows: "2", maxlength: "200", lang, placeholder: L.thoughtNeedPh,
      "aria-label": L.thoughtNeed, class: "need-thought", "aria-describedby": thoughtErrId }) : null;
    const thoughtErr = needThought ? fieldError(thoughtErrId) : null;
    const input = el("input", { type: "text", autocomplete: "off", maxlength: "60", "aria-label": L.newAnswer,
      placeholder: L.newAnswer, lang, "aria-describedby": errId });
    const btn = el("button", { type: "submit", class: "primary small" }, L.checkBtn);
    const form = el("form", { class: "retry", novalidate: true }, input, btn);
    const err = fieldError(errId);
    const skip = el("button", { type: "button", class: "link" }, L.skipBtn);
    // «Насколько ты уверен?» — новый выбор на каждую попытку (блок создаётся заново)
    const conf = window.JolConf ? window.JolConf.widget(lang) : null;
    tail("✎", "retry-entry",
      p.retry ? el("p", { class: "lead", lang }, p.retry) : null,
      needThought ? el("p", { class: "aside need-thought-lead", lang }, L.thoughtNeed, el("span", { class: "opt" }, ` · ${L.optional}`)) : null,
      thought, thoughtErr, form, err, conf ? conf.node : null, el("div", { class: "quiet-links" }, skip));
    const clearErr = (n, box) => { box.textContent = ""; n.removeAttribute("aria-invalid"); };
    input.addEventListener("input", () => clearErr(input, err));
    if (thought) thought.addEventListener("input", () => clearErr(thought, thoughtErr));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (state.busy) return;
      const v = input.value.trim();
      const th = thought ? oneLine(thought.value) : "";
      if (th && th.length < THOUGHT_MIN) { thoughtErr.textContent = L.thoughtShort; thought.setAttribute("aria-invalid", "true"); thought.focus(); return; }
      if (!v) { err.textContent = L.errFillAnswer; input.setAttribute("aria-invalid", "true"); input.focus(); return; }
      if (!hasDigit(v)) { err.textContent = L.errNumber; input.setAttribute("aria-invalid", "true"); input.focus(); return; }
      submitAnswer({ k: "ans", text: v, thought: th || undefined, conf: (conf && conf.value) || undefined });
    });
    skip.addEventListener("click", () => {
      if (state.busy || !isOpen(x)) return;
      finish(x, skipStatus(x));
      addEvent({ k: "skip" });
      syncForm();
    });
  }

  /* Ответ на проверочный вопрос необязателен: за тихой ссылкой, раскрывается по щелчку. */
  function replyBox() {
    const lang = sheet.x.language, L = UI[lang];
    const input = el("input", { type: "text", maxlength: "200", lang, placeholder: L.checkReplyPh, "aria-label": L.checkReplyAria });
    const btn = el("button", { type: "submit", class: "ghost" }, L.takeawaySave);
    const form = el("form", { class: "thought reply-form" }, input, btn);
    const formId = nextId("reply");
    form.id = formId;
    const open = el("button", { type: "button", class: "link reply-open", lang, "aria-expanded": String(!!sheet.replyOpen),
      "aria-controls": formId }, L.replyOpen);
    form.hidden = !sheet.replyOpen;
    open.hidden = !!sheet.replyOpen;
    // ссылка — в одной строке с «Пропустить задачу»; само поле — отдельной записью ниже
    const links = dialog.querySelector(".tail.retry-entry .quiet-links");
    if (links) links.append(open);
    const box = tail("", "reply-entry", links ? null : open, form);
    if (links) box.hidden = !sheet.replyOpen;
    open.addEventListener("click", () => {
      sheet.replyOpen = true;
      open.hidden = true;
      box.hidden = false;
      open.setAttribute("aria-expanded", "true");
      form.hidden = false;
      input.focus();
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = oneLine(input.value);
      if (!v) { input.focus(); return; }
      addEvent({ k: "reply", text: v });
      focusTail();
    });
  }

  function noteBox(kind, title, ask, placeholder, save, main) {
    const lang = sheet.x.language, L = UI[lang];
    const area = el("textarea", { rows: "2", maxlength: "240", placeholder, "aria-label": title, lang });
    const btn = el("button", { type: "submit", class: main ? "primary small" : "ghost" }, L.takeawaySave);
    const form = el("form", { class: "takeaway" }, area, btn);
    tail("✎", "takeaway-entry " + kind, el("p", { class: "lead", lang }, title), ask ? say(ask, "aside", lang) : null, form);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = oneLine(area.value);
      if (!v) { area.focus(); return; }
      save(v);
    });
  }
  /* «Мой вывод» — на языке задачи. */
  function takeawayBox() {
    const x = sheet.x, L = UI[x.language];
    noteBox("", L.takeawayTitle, ph(x.language).takeawayAsk, L.takeawayPh, (v) => {
      x.takeaway = v;
      addEvent({ k: "takeaway", text: v });
      focusTail();
    }, true);
  }
  /* После пропуска — «Что осталось непонятным?» (необязательно). */
  function unclearBox() {
    const x = sheet.x, L = UI[x.language];
    noteBox("unclear-entry", L.unclearTitle, null, L.unclearPh, (v) => {
      x.unclear = v;
      addEvent({ k: "unclear", text: v });
      focusTail();
    }, false);
  }

  /* Одна главная кнопка: пока не сохранено «Мой вывод», «Следующая задача» — второстепенная. */
  function nextBox() {
    const x = sheet.x, L = UI[x.language];
    const main = !(isSolved(x) && !x.takeaway);
    // после «верно» — «Закрепить: похожая задача» (web/similar.js), если в списке есть нерешённая той же темы/предмета
    const sim = isSolved(x) && state.source === "sample" && window.JolSimilar ? window.JolSimilar.pick(x, lesson.tasks, state.samples) : null;
    const simBtn = sim ? el("button", { type: "button", class: (main ? "primary" : "ghost") + " next-task similar-task", lang: x.language }, L.similarBtn) : null;
    const btn = el("button", { type: "button", class: (main && !sim ? "primary" : "ghost") + " next-task" }, L.nextTask);
    tail("", "next-entry", el("div", { class: "next-row" }, simBtn, btn));
    btn.addEventListener("click", () => goNext());
    if (simBtn) simBtn.addEventListener("click", () => goNext(sim, lesson.tasks.indexOf(x) + 1));
  }

  /* Следующая задача: на том же языке, по кругу; лист очищается, курсор — в поле ответа.
     similar — задача из списка, выбранная кнопкой «Закрепить: похожая задача» к задаче №of. */
  function goNext(similar, of) {
    const lang = sheet ? sheet.x.language : state.ui;
    clearSheet();
    state.similar = similar ? { sampleId: similar.id, of } : null;
    if (similar) {
      selectSample(similar.id);
      state.picked = true;
      showSample();
    } else if (state.source === "sample" && state.samples.length) {
      const list = state.samples;
      const i = list.findIndex((s) => s.id === $("sampleSelect").value);
      let next = null;
      for (let k = 1; k <= list.length && !next; k++) {
        const s = list[(i + k) % list.length];
        if (s.language === lang) next = s;
      }
      next = next || list[(i + 1) % list.length];
      selectSample(next.id);
      state.picked = true;
      showSample();
    } else {
      $("cTask").value = "";
      { $("cCorrect").value = ""; syncDots(); }
    }
    $("studentAnswer").value = "";
    state.exampleFilled = null;
    clearRandom();
    const panel = document.querySelector(".task-panel");
    panel.scrollIntoView({ behavior: smooth(), block: "start" });
    (state.source === "sample" ? $("studentAnswer") : $("cTask")).focus({ preventScroll: true });
  }

  function errorBox() {
    const lang = sheet.x.language, L = UI[lang];
    const btn = el("button", { type: "button", class: "primary small" }, L.retryNet);
    tail("!", "error", say(L.errNet, "say", lang), btn);
    btn.addEventListener("click", () => runAttempt());
  }

  /* Ожидание: «Думаю… 3,2 с» с живым счётчиком. */
  let waitTimer = null;
  function busy(on) {
    state.busy = on;
    syncForm();
    if (waitTimer) { clearInterval(waitTimer); waitTimer = null; }
    if ($("waiting")) $("waiting").remove();
    if (!on || !sheet) return;
    const lang = sheet.x.language, L = UI[lang];
    const t0 = performance.now();
    const sec = el("span", { class: "think-sec" }, fmtTick(0, lang));
    // счётчик идёт каждые 0,1 с — это не «живая» область; диктору — одна фраза через announce
    dialog.append(el("div", { class: "entry waiting tail", id: "waiting" },
      el("span", { class: "mark", "aria-hidden": "true" }),
      el("div", { class: "body" },
        el("span", { class: "dots", "aria-hidden": "true" }, el("i"), el("i"), el("i")),
        el("span", { class: "think", lang }, L.thinking, " ", sec))));
    waitTimer = setInterval(() => { sec.textContent = fmtTick(performance.now() - t0, lang); }, 100);
    // то, что видно на экране: «Репетитор думает…» (подпись web/motion.js), без неё — «Думаю…»
    setTimeout(() => {
      const w = $("waiting");
      if (!w || !state.busy) return;
      const shownText = w.querySelector(".mo-think-text");
      announce(shownText ? shownText.textContent : L.thinking, lang);
    }, 0);
  }

  function submitAnswer(ev) {
    addEvent(ev);
    return runAttempt();
  }

  async function runAttempt() {
    if (!sheet || state.busy) return;
    const s = sheet, x = s.x;
    const ans = pending(x);
    if (!ans) return;
    s.error = false;
    clearTail();
    busy(true);
    showSpan($("waiting"), $("waiting"));
    const t0 = performance.now();
    const req = reqOf(x);
    s.raw = null;
    try {
      // первый ответ: разбор и проверка вместе (верный сразу — репетитор объясняет почему);
      // новый ответ: сначала быстрая проверка, модель зовём только для неверного
      let answer = null, source = null, ok;
      if (answersOf(x).length === 1) {
        const [a, check] = await Promise.all([askTutor(req, ans.text), checkAnswer(req, ans.text)]);
        answer = a.body; source = a.source; ok = !!check.correct;
      } else {
        ok = !!(await checkAnswer(req, ans.text)).correct;
        if (!ok && sheet === s) ({ body: answer, source } = await askTutor(req, ans.text));
      }
      const ms = Math.round(performance.now() - t0);
      busy(false);
      if (sheet !== s) return;
      // ответ сервиса как есть — для блока «Что вернул сервис (JSON)» (только в памяти, не в журнале)
      if (answer) s.raw = { path: req.sampleId ? "/demo/tutor" : "/tutor", body: answer };
      const data = answer && answer.diagnosis
        ? { diagnosis: answer.diagnosis, hint_steps: answer.hint_steps || [], check_question: answer.check_question || "" } : null;
      if (ok) finish(x, solvedStatus(x));
      const firstTurn = answersOf(x).length === 1;
      // src — источник разбора (метка на листе); в итог занятия и путь ученика не идёт
      addEvent({ k: "res", correct: ok, mode: state.mode, ms, data, ...(data && source ? { src: source } : {}) });
      syncForm();
      focusTail();
      if (firstTurn && isPhone()) scrollToAnswer(sheet.added);
    } catch (e) {
      busy(false);
      if (sheet !== s) return;
      s.error = true;
      renderTail();
      announce(UI[x.language].errNet, x.language);
      showSpan(dialog.lastElementChild, dialog.lastElementChild);
    }
  }

  /* Прервать текущую задачу: в итоге она «прервана», лист и верхнее поле ответа — чистые. */
  function interruptTask() {
    finish(sheet.x, "interrupted");
    clearSheet();
    $("studentAnswer").value = "";
    resetTopConf();
    state.exampleFilled = null;
  }

  $("runBtn").addEventListener("click", async () => {
    $("formError").textContent = "";
    if (state.busy) return;
    if (needOnboarding()) { openOnboarding(); return; }
    if (sheet && isOpen(sheet.x)) {
      if (!(await ask(t("interruptAsk"), t("askInterrupt")))) return;
      if (!sheet || !isOpen(sheet.x)) return;
      interruptTask();
      (state.source === "sample" ? $("studentAnswer") : $("cTask")).focus();
      return;
    }
    const typed = $("studentAnswer").value.trim();
    if (typed && !hasDigit(typed)) {
      $("formError").textContent = t("errNumber");
      $("studentAnswer").setAttribute("aria-invalid", "true");
      $("studentAnswer").focus();
      return;
    }
    if (state.source === "custom" && !$("cSubject").value) {
      $("formError").textContent = t("errSubject");
      $("cSubject").setAttribute("aria-invalid", "true");
      $("formError").scrollIntoView({ block: "nearest" });
      $("cSubject").focus();
      return;
    }
    if (state.source === "sample" && !state.samples.length) {
      // список задач не пришёл (сервер был недоступен, страница открыта из кэша): пробуем ещё раз,
      // а если сервера по-прежнему нет — говорим про сервер, а не про ответ
      try {
        await loadSamples();
      } catch (e) {
        $("samplesError").hidden = false;
        $("formError").textContent = t("errNet");
        $("formError").scrollIntoView({ block: "nearest" });
        return;
      }
    }
    const req = buildRequest();
    if (!req) {
      $("formError").textContent = state.source === "sample" ? t("errFillAnswer") : t("errFill");
      $("formError").scrollIntoView({ block: "nearest" });
      (state.source === "sample" ? $("studentAnswer") : $("cTask")).focus();
      return;
    }
    if (!req.subject) {
      $("formError").textContent = t("errSubject");
      $("formError").scrollIntoView({ block: "nearest" });
      $("cSubject").focus();
      return;
    }
    const example = state.source === "sample" && state.exampleFilled !== null && req.student === state.exampleFilled;
    clearRandom();
    const x = startTask(req);
    // верный ответ учителя — уже в памяти страницы; в поле (и в DOM) его больше нет, на месте поля — «••••»
    if (!req.sampleId) { $("cCorrect").value = ""; syncDots(); }
    state.unfolded = false; // новая задача — блок выбора снова свёрнут (на телефоне)
    maskCorrect(true);
    openSheet(x);
    $("page").scrollTop = 0;
    if (isPhone()) scrollTo($("page"), "start");
    const conf = !example && topConf ? topConf.value : null;
    resetTopConf(); // выбор — для этой попытки; у следующей задачи начинаем без него
    submitAnswer(example ? { k: "ans", text: req.student, example: true }
      : Object.assign({ k: "ans", text: req.student }, conf ? { conf } : {}));
  });

  /* ------------------------------------------------------------ старт */

  /* Вернуть на лист задачу, которая была открыта до перезагрузки. */
  function restoreSheet() {
    lesson.tasks.forEach((x, i) => { if (isOpen(x) && i !== lesson.shown) x.status = "interrupted"; });
    const x = lesson.shown !== null ? lesson.tasks[lesson.shown] : null;
    if (!x) { lesson.shown = null; saveLesson(); return; }
    if (x.sampleId) {
      if (!state.samples.some((s) => s.id === x.sampleId)) { if (isOpen(x)) x.status = "interrupted"; lesson.shown = null; saveLesson(); return; }
      setSource("sample");
      selectSample(x.sampleId);
      state.picked = true;
      showSample();
    } else {
      setSource("custom");
      $("cSubject").value = x.subject;
      $("cLang").value = x.language;
      $("cTask").value = x.task;
      { $("cCorrect").value = ""; syncDots(); }
      if (!correctOf(x)) {
        // страница перезагружена: верного ответа учителя больше нет — задачу не продолжаем, а
        // честно отмечаем прерванной; условие уже в форме, ответ учитель впишет заново
        const open = isOpen(x);
        if (open) { x.status = "interrupted"; x.ended = Date.now(); }
        lesson.shown = null;
        saveLesson();
        renderHistory();
        renderEmpty();
        syncForm();
        if (open) $("formError").textContent = t("errReCorrect");
        return;
      }
    }
    // идёт разбор — в закрытом верхнем поле первый ответ; задача закончена — поле пустое для новой
    const first = answersOf(x)[0];
    $("studentAnswer").value = isOpen(x) && first ? first.text : "";
    openSheet(x);
    if (isOpen(x) && pending(x)) runAttempt();
    else requestAnimationFrame(showLast);
  }

  /* Вернуться к последней записи разбора: после перезагрузки и после поворота телефона. */
  function showLast() {
    if (!sheet || state.view !== "work") return;
    const entries = [...dialog.querySelectorAll(".entry:not(.tail)")];
    const last = entries[entries.length - 1];
    if (!last) return;
    const box = isPhone() ? null : $("page");
    if (box) box.scrollTop = 0;
    else window.scrollTo(0, 0);
    showSpan(last, dialog.lastElementChild, true);
  }
  window.matchMedia("(orientation: portrait)").addEventListener("change", () => setTimeout(showLast, 250));

  async function init() {
    setMode(state.mode === "socrates" ? "socrates" : "explain");
    $("srcSample").tabIndex = 0;
    $("srcCustom").tabIndex = -1;
    // ученик: вкладок нет — список задач не панель вкладки, а обычный блок формы
    if (!TEACHER) ["role", "aria-labelledby"].forEach((a) => $("sampleBox").removeAttribute(a));
    if ("scrollRestoration" in history) history.scrollRestoration = "manual"; // место на листе возвращаем сами
    if (location.hash === "#summary") history.replaceState({ view: "work" }, "", location.pathname + location.search);
    else history.replaceState({ view: "work" }, "", location.href);
    applyUi();
    // показ (/?tour=1) идёт поверх страницы: знакомство не открываем ни под ним, ни после Esc —
    // оно откроется при первом действии (кнопка «Разобрать») или при обычном заходе
    if (needOnboarding() && new URLSearchParams(location.search).get("tour") !== "1") openOnboarding();
    try {
      await loadSamples();
      setSource("sample");
      restoreSheet();
    } catch (e) {
      // сообщение и «Повторить» — на месте списка задач (samplesError), а не под кнопкой «Разобрать»
      $("samplesError").hidden = false;
    }
  }

  init();
})();
