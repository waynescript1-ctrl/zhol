/* Итог класса: журнал занятий, которые прошли на этом компьютере.
   Урок в классе: ученики по очереди садятся за один компьютер. Занятие пишется в журнал
   (localStorage, ключ tutor.class) по ходу дела: app.js вызывает JolClass.draft(lesson) при каждом
   изменении, а при закрытии вкладки черновик дописывается сразу. Когда ученик заканчивает занятие
   («Новое занятие» или смена имени в профиле), JolClass.save(lesson) записывает итог окончательно.
   Одно занятие — одна запись (по времени начала и имени). Только на этом устройстве, никуда не
   отправляется. Занятие без задач не записывается.
   Экран «Итог класса» — для учителя: только счёт фактов (сколько задач, с каким исходом),
   никаких оценок, процентов и долей.
   Не путать с «Проверкой всего класса» (POST /class/check, docs/CLASS_MODE.md): там учитель
   загружает таблицу ответов, здесь — живые занятия учеников. */
(function () {
  "use strict";

  const KEY = "tutor.class";
  const MAX_ENTRIES = 300;
  // порядок статусов — как в «Итоге занятия»
  const STATUSES = ["solvedFirst", "solvedNoHints", "solvedAfter", "solvedRepeat", "unsolved", "skipped", "interrupted"];
  const ALWAYS = ["solvedFirst", "solvedAfter", "unsolved", "skipped"];
  const HARD = ["solvedAfter", "unsolved", "interrupted"];
  // прерванная задача трудная, если ученик успел дать хотя бы один ответ (он был неверным — иначе задача решена)
  const isHard = (x) => HARD.includes(x.status) && (x.status !== "interrupted" || x.answers.length > 0);

  const $ = (id) => document.getElementById(id);
  const lang = () => (document.documentElement.lang === "ru" ? "ru" : "kk");
  const t = (key) => UI[lang()][key];

  /* ------------------------------------------------------------ журнал */

  // что случилось с журналом при последнем чтении/записи — показываем учителю на экране
  const note = { broken: false, skipped: 0, trimmed: 0, full: false };

  const num = (v) => (typeof v === "number" && isFinite(v) ? v : 0);
  const str = (v) => (v === null || v === undefined ? "" : String(v));

  /* Запись журнала из localStorage → проверенный вид; null, если прочитать нельзя. */
  function clean(e) {
    if (!e || typeof e !== "object" || !Array.isArray(e.tasks) || !e.tasks.length) return null;
    const who = e.student && typeof e.student === "object" ? e.student : {};
    const started = num(e.started);
    if (!started) return null;
    return {
      student: { name: str(who.name).trim(), group: str(who.group).trim() },
      started, ended: num(e.ended) || started, draft: !!e.draft,
      tasks: e.tasks.filter((x) => x && typeof x === "object").map((x) => ({
        subject: str(x.subject), topic: str(x.topic), language: str(x.language), task: str(x.task),
        status: STATUSES.includes(x.status) ? x.status : "interrupted",
        // уверенность попытки (c, w — web/confid.js) необязательна: старые записи — просто {t, ex}
        answers: (Array.isArray(x.answers) ? x.answers : []).filter((a) => a && typeof a === "object")
          .map((a) => (window.JolConf ? window.JolConf.cleanAnswer(a) : { t: str(a.t), ex: !!a.ex })),
        takeaway: str(x.takeaway).trim(), unclear: str(x.unclear).trim(),
      })),
    };
  }

  function load() {
    note.broken = false; note.skipped = 0;
    let raw = null;
    try { raw = localStorage.getItem(KEY); } catch (e) { raw = null; }
    if (!raw) return { v: 1, entries: [] };
    let v = null;
    try { v = JSON.parse(raw); } catch (e) { v = null; }
    if (!v || v.v !== 1 || !Array.isArray(v.entries)) { note.broken = true; return { v: 1, entries: [] }; }
    const entries = v.entries.map(clean).filter(Boolean);
    note.skipped = v.entries.length - entries.length;
    return { v: 1, entries, cleared: num(v.cleared) };
  }

  /* Записать журнал. Не хватило места — убираем самые старые занятия, пока не поместится. */
  function store(j) {
    let entries = j.entries;
    for (;;) {
      try {
        localStorage.setItem(KEY, JSON.stringify({ v: 1, entries, cleared: j.cleared || undefined }));
        note.trimmed += j.entries.length - entries.length;
        note.full = false;
        return true;
      } catch (e) {
        if (entries.length <= 1) { note.full = true; return false; }
        entries = entries.slice(Math.ceil(entries.length / 4)); // минус четверть самых старых
      }
    }
  }

  function lastAt(x) {
    const e = x.log && x.log[x.log.length - 1];
    return Math.max(x.started || 0, x.ended || 0, e && e.at ? e.at : 0);
  }

  /* Итог занятия → запись журнала (upsert: одно занятие — одна запись). Берём только то,
     что было в занятии. draft — занятие ещё идёт: запись обновится при следующем шаге ученика
     и окончательно — по «Новому занятию». Незаконченная задача записывается как «прервана». */
  function save(lesson, draft) {
    if (!lesson || !Array.isArray(lesson.tasks) || !lesson.tasks.length) return;
    const who = lesson.student || {};
    const ended = Math.max(...lesson.tasks.map(lastAt));
    const entry = clean({
      student: who, started: lesson.started || lesson.tasks[0].started || ended, ended, draft: !!draft,
      tasks: lesson.tasks.map((x) => Object.assign({}, x, {
        answers: window.JolConf ? window.JolConf.answersFromLog(x.log)
          : (x.log || []).filter((e) => e.k === "ans").map((e) => ({ t: e.text, ex: !!e.example })),
      })),
    });
    if (!entry) return;
    const j = load();
    // учитель очистил журнал, а с тех пор в этом занятии ничего не происходило — не возвращаем
    if (j.cleared && ended <= j.cleared) return;
    const same = (e) => e.started === entry.started && e.student.name === entry.student.name;
    const prev = j.entries.find(same);
    if (prev && JSON.stringify(prev) === JSON.stringify(entry)) return; // ничего не изменилось
    j.entries = j.entries.filter((e) => !same(e));
    j.entries.push(entry);
    j.entries.sort((a, b) => a.started - b.started);
    j.entries = j.entries.slice(-MAX_ENTRIES);
    store(j);
    if (isOpen()) render();
  }

  /* Черновик по ходу занятия: app.js сообщает о каждом изменении; пишем не чаще раза в 0,4 с
     и сразу — когда вкладку закрывают или прячут (ученик мог не нажать «Новое занятие»). */
  let pending = null, timer = 0;
  function draft(lesson) {
    pending = lesson;
    clearTimeout(timer);
    timer = setTimeout(flush, 400);
  }
  function flush() {
    clearTimeout(timer);
    let lesson = pending;
    pending = null;
    if (!lesson) { try { lesson = JSON.parse(sessionStorage.getItem("tutor.lesson") || "null"); } catch (e) { lesson = null; } }
    if (lesson) save(lesson, true);
  }
  window.addEventListener("pagehide", flush);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });

  /* ------------------------------------------------------------ файл журнала */

  /* journal:begin — содержимое файла журнала для кабинета учителя (web/teacher.js читает его
     parseJournal). Чистая функция без DOM: тест запускает этот блок в node.
     В файл попадают только поля журнала tutor.class. Верного ответа в файле нет: в журнале его
     поля нет вовсе (сайт хранит верный ответ «Задачи учителя» только в sessionStorage занятия),
     а у решённой задачи последний ответ ученика и есть верный — его не кладём, и в выводах
     ученика («понял», «неясно») это значение заменено на «…». */
  function exportJournal(entries, device, now) {
    const s = (v) => (v === null || v === undefined ? "" : String(v));
    const n = (v) => (typeof v === "number" && isFinite(v) ? v : 0);
    const obj = (v) => v && typeof v === "object" && !Array.isArray(v);
    const one = (v) => s(v).replace(/\s+/g, " ").trim();
    const asNum = (v) => (/^[-−]?\d+(?:[.,]\d+)?$/.test(one(v)) ? parseFloat(one(v).replace(",", ".").replace("−", "-")) : null);
    const mask = (text, secret) => {
      text = s(text).trim();
      if (!secret) return text;
      const sec = one(secret);
      if (sec) text = text.split(sec).join("…");
      const v = asNum(sec);
      return v === null ? text : text.replace(/[-−]?\d+(?:[.,]\d+)?/g, (m) => (asNum(m) === v ? "…" : m));
    };
    const lessons = (Array.isArray(entries) ? entries : [])
      .filter((e) => obj(e) && Array.isArray(e.tasks) && e.tasks.some(obj) && n(e.started))
      .map((e) => {
        const who = obj(e.student) ? e.student : {};
        return {
          student: { name: s(who.name).trim(), group: s(who.group).trim() },
          started: n(e.started), ended: n(e.ended) || n(e.started), draft: !!e.draft,
          tasks: e.tasks.filter(obj).map((x) => {
            const answers = (Array.isArray(x.answers) ? x.answers : []).filter(obj).map((a) => {
              const o = { t: s(a.t), ex: !!a.ex };
              if (["sure", "think", "guess"].includes(a.c) && !o.ex) { o.c = a.c; if (a.w === true) o.w = true; }
              return o;
            });
            // решённая задача: последний ответ — верный; его (и такие же раньше) в файл не кладём
            let secret = "";
            if (/^solved/.test(s(x.status)) && answers.length) {
              secret = answers[answers.length - 1].t;
              const v = asNum(secret);
              for (let i = answers.length - 1; i >= 0; i--) {
                const a = one(answers[i].t);
                if (a === one(secret) || (v !== null && asNum(a) === v)) answers.splice(i, 1);
              }
            }
            return {
              subject: s(x.subject), topic: s(x.topic), language: s(x.language), task: s(x.task), status: s(x.status),
              answers, takeaway: mask(x.takeaway, secret), unclear: mask(x.unclear, secret),
            };
          }),
        };
      });
    return { format: "zhol-journal", version: 1, device: s(device), exported_at: new Date(n(now) || Date.now()).toISOString(), lessons };
  }
  /* journal:end */

  // Случайный номер этого компьютера — только чтобы в кабинете не задвоить занятия из одного и того же
  // файла; хранится здесь же (localStorage tutor.device), ни с чем не связан.
  const DEVICE_KEY = "tutor.device";
  function deviceId() {
    let id = "";
    try { id = localStorage.getItem(DEVICE_KEY) || ""; } catch (e) { id = ""; }
    if (/^[a-z0-9]{4,16}$/.test(id)) return id;
    const abc = "abcdefghjkmnpqrstuvwxyz23456789";
    const rnd = new Uint8Array(6);
    if (window.crypto && crypto.getRandomValues) crypto.getRandomValues(rnd);
    else for (let i = 0; i < rnd.length; i++) rnd[i] = Math.floor(Math.random() * 256);
    id = Array.from(rnd, (b) => abc[b % abc.length]).join("");
    try { localStorage.setItem(DEVICE_KEY, id); } catch (e) { /* приватный режим: номер только на этот раз */ }
    return id;
  }

  /* ------------------------------------------------------------ счёт */

  const pad = (n) => String(n).padStart(2, "0");
  const fmtDate = (ts) => { const d = new Date(ts); return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`; };
  const fmtTime = (ts) => { const d = new Date(ts); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };
  const fmtSpan = (a, b) => (fmtDate(a) === fmtDate(b)
    ? `${fmtDate(a)}, ${fmtTime(a)}–${fmtTime(b)}` : `${fmtDate(a)} ${fmtTime(a)} – ${fmtDate(b)} ${fmtTime(b)}`);
  const oneLine = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const shorten = (s, n) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);

  const nameOf = (e) => e.student.name || t("classNoName");
  const whoKey = (e) => (e.student.name.toLowerCase() + "|" + e.student.group.toLowerCase());
  function topicOf(x) {
    const subj = (t("subjects") || {})[x.subject] || x.subject || "";
    const topic = !x.topic ? t("customTask") : (lang() === "kk" ? (window.TOPIC_KK || {})[x.topic] || x.topic : x.topic);
    return subj ? `${subj}: ${topic}` : topic;
  }
  const answersText = (x) => x.answers.map((a) => a.t + (a.ex ? ` (${t("exampleTag")})` : "")
    + (a.c && t("conf") ? ` (${t("conf")[a.c]})` : "")).join(" → ");
  const sureWrongIn = (tasks) => (window.JolConf ? tasks.reduce((n, x) => n + window.JolConf.sureWrong(x.answers), 0) : 0);
  const countSt = (tasks, st) => tasks.filter((x) => x.status === st).length;

  function summarize(entries) {
    const tasks = entries.flatMap((e) => e.tasks);
    const students = new Set(entries.map(whoKey)).size;
    const cols = STATUSES.filter((st) => ALWAYS.includes(st) || countSt(tasks, st) > 0);
    // темы, где задачи решены после подсказок, не решены или прерваны после неверного ответа — счёт задач;
    // сверху — темы, где таких задач больше
    const hard = new Map();
    entries.forEach((e) => e.tasks.forEach((x) => {
      if (!isHard(x)) return;
      const k = topicOf(x);
      const h = hard.get(k) || { topic: k, n: 0, by: {}, who: new Set() };
      h.n++;
      h.by[x.status] = (h.by[x.status] || 0) + 1;
      h.who.add(whoKey(e));
      hard.set(k, h);
    }));
    const hardList = [...hard.values()].sort((a, b) => b.n - a.n || b.who.size - a.who.size || a.topic.localeCompare(b.topic));
    const from = entries.length ? Math.min(...entries.map((e) => e.started)) : 0;
    const to = entries.length ? Math.max(...entries.map((e) => e.ended || e.started)) : 0;
    return { tasks, students, cols, hardList, from, to };
  }

  /* ------------------------------------------------------------ экран */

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

  const view = el("section", { class: "lesson class-view", id: "classView", hidden: true, "aria-labelledby": "classTitle" });
  view.innerHTML = `
    <div class="lesson-sheet class-sheet">
      <div class="lesson-head">
        <h2 id="classTitle" data-i18n="classTitle"></h2>
        <div class="lesson-actions class-actions">
          <button type="button" class="ghost" id="classBack"></button>
          <button type="button" class="ghost" id="classTeacher"></button>
          <button type="button" class="primary small" id="classCopy" data-i18n="copy"></button>
          <button type="button" class="ghost" id="classSave" data-i18n="classSave"></button>
          <button type="button" class="ghost" id="classPrint" data-i18n="print"></button>
        </div>
      </div>
      <p class="lesson-lead" data-i18n="classLead"></p>
      <p class="class-local" data-i18n="classLocal"></p>
      <div class="copy-status fail" id="classNotice" role="alert" hidden></div>
      <p class="copy-status" id="classStatus" role="status"></p>
      <div id="classBody"></div>
      <div class="class-clear-zone">
        <button type="button" class="link class-clear" id="classClear" data-i18n="classClear"></button>
      </div>
    </div>
    <dialog id="classClearDlg" class="ask class-clear-dlg" aria-labelledby="classClearText">
      <form method="dialog" class="ask-form">
        <p id="classClearText" data-i18n="classClearAsk"></p>
        <p class="class-clear-save">
          <button type="button" class="ghost" id="classClearSave" data-i18n="classSave"></button>
        </p>
        <p class="copy-status" id="classClearStatus" role="status"></p>
        <div class="ask-actions">
          <button type="submit" value="no" class="ghost" id="classClearNo" data-i18n="askNo"></button>
          <button type="submit" value="yes" class="ghost danger-strong" id="classClearYes" data-i18n="classClearYes"></button>
        </div>
      </form>
    </dialog>`;
  ($("lessonView") || document.body.lastElementChild).after(view);

  // кнопка рядом с «Итогом занятия» и ссылка в профиле
  const lessonBtn = el("button", { type: "button", class: "ghost", id: "classOpenLesson", "data-i18n": "classBtn", onclick: open });
  const newLesson = $("newLessonBtn");
  if (newLesson) newLesson.before(lessonBtn);
  const profileBtn = el("button", { type: "button", class: "link class-ob-link", id: "classOpenProfile", "data-i18n": "classFromProfile", onclick: openFromProfile });
  const obActions = document.querySelector("#obForm .ob-actions");
  if (obActions) obActions.before(profileBtn);

  const isOpen = () => !view.hidden;

  // Кабинет учителя (web/teacher.html) читает этот же журнал; подписи — здесь, чтобы не трогать phrases.js.
  const TEACHER = {
    ru: { open: "Открыть в кабинете учителя", link: "Кабинет учителя" },
    kk: { open: "Мұғалім кабинетінде ашу", link: "Мұғалім кабинеті" },
  };
  $("classTeacher").addEventListener("click", () => { location.href = "/web/teacher.html#lessons"; });

  function texts() {
    view.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });
    lessonBtn.textContent = t("classBtn");
    profileBtn.textContent = t("classFromProfile");
    $("classBack").textContent = "← " + t("classBack");
    $("classTeacher").textContent = TEACHER[lang()].open;
    const link = $("teacherLink");
    if (link) link.textContent = TEACHER[lang()].link;
  }

  function render() {
    texts();
    const body = $("classBody");
    body.replaceChildren();
    const entries = load().entries;
    const empty = !entries.length;
    $("classCopy").disabled = empty;
    $("classPrint").disabled = empty;
    $("classSave").disabled = empty;
    $("classClear").disabled = empty && !note.broken;
    notices();
    if (empty) {
      body.append(el("div", { class: "class-empty" },
        el("p", { class: "lesson-empty" }, t("classEmpty")),
        el("p", null, t("classEmptyHow"))));
      return;
    }
    const s = summarize(entries);

    const dl = el("dl", { class: "facts" });
    const fact = (k, v) => dl.append(el("div", null, el("dt", null, k), el("dd", null, v)));
    fact(t("classStudents"), String(s.students));
    if (entries.length !== s.students) fact(t("classSessions"), String(entries.length));
    fact(t("classTasks"), String(s.tasks.length));
    const sure = sureWrongIn(s.tasks); // только если ученики отмечали уверенность
    if (sure) fact(t("classConfWrong"), String(sure));
    fact(t("classPeriod"), fmtSpan(s.from, s.to));
    body.append(dl);

    const stat = el("ul", { class: "status-row" });
    s.cols.forEach((st) => stat.append(el("li", { class: "st-" + st }, el("b", null, String(countSt(s.tasks, st))), " ", t("status")[st])));
    body.append(stat);

    const section = (title, ...kids) => el("section", { class: "lesson-sec" }, el("h3", null, title), ...kids);

    // таблица по ученикам; на телефоне строки становятся карточками
    const table = el("table", { class: "class-table" });
    const head = el("tr", null,
      el("th", { scope: "col" }, t("classColStudent")),
      el("th", { scope: "col", class: "num" }, t("classColTasks")),
      ...s.cols.map((st) => el("th", { scope: "col", class: "num st-" + st }, t("classCols")[st])),
      el("th", { scope: "col" }, t("classColTopics")));
    table.append(el("thead", null, head));
    const tbody = el("tbody");
    entries.forEach((e, i) => {
      const topics = [...new Set(e.tasks.map(topicOf))];
      const detailId = "classDetail" + i;
      const btn = el("button", { type: "button", class: "link class-toggle", "aria-expanded": "false", "aria-controls": detailId }, t("classShow"));
      const detail = el("tr", { class: "class-detail", id: detailId, hidden: true },
        el("td", { colspan: String(s.cols.length + 3) }, taskList(e)));
      btn.addEventListener("click", () => {
        const on = btn.getAttribute("aria-expanded") !== "true";
        btn.setAttribute("aria-expanded", String(on));
        detail.hidden = !on;
      });
      tbody.append(el("tr", { class: "class-row" },
        el("th", { scope: "row", class: "who" },
          el("span", { class: "who-name" }, nameOf(e)),
          e.student.group ? el("span", { class: "who-group" }, e.student.group) : null,
          el("span", { class: "who-time" }, fmtSpan(e.started, e.ended || e.started))),
        el("td", { class: "num", "data-label": t("classColTasks") }, String(e.tasks.length)),
        ...s.cols.map((st) => {
          const n = countSt(e.tasks, st);
          return el("td", { class: "num st-" + st + (n ? "" : " zero"), "data-label": t("classCols")[st] }, String(n));
        }),
        // кнопка «Задачи и выводы» — под темами, а не отдельным столбцом: так таблица
        // помещается в ширину листа и на 1280, и с длинными казахскими заголовками
        el("td", { class: "topics", "data-label": t("classColTopics") }, topics.join("; "), el("div", { class: "toggle-col" }, btn))));
      tbody.append(detail);
    });
    table.append(tbody);
    body.append(section(t("classTable"), el("div", { class: "class-table-wrap" }, table)));

    const hard = s.hardList.length
      ? el("ol", { class: "class-hard" }, ...s.hardList.map((h) => el("li", null,
        el("span", { class: "hard-topic" }, h.topic),
        el("span", { class: "hard-n" }, t("classHardItem")(h.n, h.who.size)),
        el("span", { class: "muted hard-by" }, HARD.filter((st) => h.by[st]).map((st) => `${t("status")[st]}: ${h.by[st]}`).join(", ")))))
      : el("p", { class: "muted" }, t("classHardNone2"));
    body.append(section(t("classHard"), el("p", { class: "class-sub" }, t("classHardLead2")), hard));
    if (window.ErrMap) body.append(window.ErrMap.lessons(entries)); // карта ошибок: web/errmap.js
    body.append(el("p", { class: "legend" }, t("sumLegend"), " ", t("classLegendClosed")));
  }

  /* Что случилось с самим журналом: не читается, часть записей пропущена, не хватило места. */
  function notices() {
    const box = $("classNotice");
    const msgs = [];
    if (note.broken) msgs.push(t("classBroken"));
    if (note.skipped) msgs.push(t("classSkipped")(note.skipped));
    if (note.trimmed) msgs.push(t("classTrimmed")(note.trimmed));
    if (note.full) msgs.push(t("classFull"));
    box.replaceChildren(...msgs.map((m) => el("p", null, m)));
    box.hidden = !msgs.length;
  }

  function taskList(e) {
    const ol = el("ol", { class: "class-tasks" });
    e.tasks.forEach((x) => {
      ol.append(el("li", { class: "st-" + x.status },
        el("div", { class: "ct-meta" }, topicOf(x), el("span", { class: "badge" }, t("status")[x.status])),
        el("div", { class: "ct-task", lang: x.language || null }, shorten(oneLine(x.task), 160)),
        x.answers.length ? el("div", { class: "ct-row" }, el("b", null, t("sumAnswersOf") + ": "), el("span", { lang: x.language || null }, answersText(x))) : null,
        x.takeaway ? el("div", { class: "ct-row" }, el("b", null, t("takeawayLabel") + ": "), el("q", { lang: x.language || null }, x.takeaway)) : null,
        x.unclear ? el("div", { class: "ct-row" }, el("b", null, t("unclearLabel") + ": "), el("q", { lang: x.language || null }, x.unclear)) : null));
    });
    return ol;
  }

  function reportText() {
    const entries = load().entries;
    const s = summarize(entries);
    const lines = [t("classHead"), ""];
    lines.push(`${t("classStudents")}: ${s.students}`);
    if (entries.length !== s.students) lines.push(`${t("classSessions")}: ${entries.length}`);
    lines.push(`${t("classTasks")}: ${s.tasks.length}`);
    const sure = sureWrongIn(s.tasks);
    if (sure) lines.push(`${t("classConfWrong")}: ${sure}`);
    lines.push(`${t("classPeriod")}: ${fmtSpan(s.from, s.to)}`);
    s.cols.forEach((st) => lines.push(`  · ${t("status")[st]}: ${countSt(s.tasks, st)}`));
    lines.push("", `${t("classHard")}:`);
    if (!s.hardList.length) lines.push(`  · ${t("classHardNone2")}`);
    s.hardList.forEach((h) => lines.push(`  · ${h.topic} — ${t("classHardItem")(h.n, h.who.size)}`));
    lines.push("", `${t("classTable")}:`);
    entries.forEach((e, i) => {
      lines.push("", `${i + 1}. ${nameOf(e)}${e.student.group ? ", " + e.student.group : ""} — ${fmtSpan(e.started, e.ended || e.started)}`);
      lines.push("   " + s.cols.map((st) => `${t("classCols")[st]}: ${countSt(e.tasks, st)}`).join("; "));
      e.tasks.forEach((x, j) => {
        lines.push(`   ${i + 1}.${j + 1}. ${topicOf(x)} — ${t("status")[x.status]}`);
        lines.push(`        ${shorten(oneLine(x.task), 160)}`);
        if (x.answers.length) lines.push(`        ${t("sumAnswersOf")}: ${answersText(x)}`);
        if (x.takeaway) lines.push(`        ${t("takeawayLabel")}: «${oneLine(x.takeaway)}»`);
        if (x.unclear) lines.push(`        ${t("unclearLabel")}: «${oneLine(x.unclear)}»`);
      });
    });
    lines.push("", t("sumLegend") + " " + t("classLegendClosed"), t("classLocal"));
    return lines.join("\n").replace(/\u00AD/g, ""); // мягкие переносы из заголовков — не в текст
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

  function status(text, ok) {
    $("classStatus").textContent = text;
    $("classStatus").className = "copy-status " + (ok ? "ok" : "fail");
  }

  $("classCopy").addEventListener("click", async () => {
    const ok = await copyText(reportText());
    status(ok ? t("copied") : t("copyFail"), ok);
  });
  $("classPrint").addEventListener("click", () => window.print());
  // Журнал в файл — для кабинета учителя на другом компьютере. Без сети: файл собирается здесь же.
  function saveFile(out) {
    flush(); // черновик идущего занятия — сначала в журнал
    const entries = load().entries;
    if (!entries.length) return;
    const now = Date.now();
    const dev = deviceId();
    const d = new Date(now);
    const name = `zhol-zhurnal-${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}-${dev}.json`;
    try {
      const blob = new Blob([JSON.stringify(exportJournal(entries, dev, now), null, 1)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = el("a", { href: url, download: name, hidden: true });
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      out(t("classSaved")(name), true);
    } catch (e) {
      out(t("classSaveFail"), false);
    }
  }
  $("classSave").addEventListener("click", () => saveFile(status));

  /* Очистка журнала — не на виду (ссылка внизу листа) и только через своё подтверждение:
     в нём же кнопка «Сохранить журнал в файл», чтобы сначала сохранить. */
  function askClear() {
    const dlg = $("classClearDlg");
    const out = (text, ok) => {
      $("classClearStatus").textContent = text;
      $("classClearStatus").className = "copy-status " + (ok ? "ok" : "fail");
    };
    $("classClearStatus").textContent = "";
    $("classClearSave").hidden = !load().entries.length;
    $("classClearSave").onclick = () => saveFile(out);
    if (typeof dlg.showModal !== "function") return Promise.resolve(window.confirm(t("classClearAsk")));
    dlg.returnValue = "";
    return new Promise((resolve) => {
      dlg.addEventListener("close", () => resolve(dlg.returnValue === "yes"), { once: true });
      dlg.showModal();
      ($("classClearSave").hidden ? $("classClearNo") : $("classClearSave")).focus();
    });
  }
  $("classClear").addEventListener("click", async () => {
    if (!(await askClear())) return;
    clearTimeout(timer); pending = null;
    // пометка «очищено» — чтобы черновик занятия, в котором с тех пор ничего не было, не вернулся
    try { localStorage.setItem(KEY, JSON.stringify({ v: 1, entries: [], cleared: Date.now() })); }
    catch (e) { try { localStorage.removeItem(KEY); } catch (e2) { /* приватный режим */ } }
    note.trimmed = 0; note.full = false;
    render();
    status(t("classCleared"), true);
  });

  /* ------------------------------------------------------------ переходы */

  function show(on) {
    view.hidden = !on;
    document.body.classList.toggle("class-open", on);
    if (on) {
      render();
      $("classStatus").textContent = "";
      window.scrollTo(0, 0);
      view.scrollTop = 0;
      $("classTitle").setAttribute("tabindex", "-1");
      $("classTitle").focus({ preventScroll: true });
    } else {
      // профиль ещё не заполнен (учитель открыл итог из первого окна) — вернуть знакомство
      const ob = $("onboarding");
      let profile = null;
      try { profile = JSON.parse(localStorage.getItem("tutor.profile") || "null"); } catch (e) { profile = null; }
      if (!profile && ob && !ob.open && typeof ob.showModal === "function") ob.showModal();
    }
  }
  function open() {
    if (isOpen()) return;
    history.pushState({ view: "class" }, "", "#class");
    show(true);
  }
  function openFromProfile() {
    const ob = $("onboarding");
    if (ob && ob.open) ob.close();
    open();
  }
  function close() {
    if (history.state && history.state.view === "class") history.back();
    else { history.replaceState({ view: "work" }, "", location.pathname + location.search); show(false); }
  }
  $("classBack").addEventListener("click", close);
  window.addEventListener("popstate", (e) => show(!!(e.state && e.state.view === "class")));
  // журнал обновили в другой вкладке этого компьютера — перерисовать открытый экран
  window.addEventListener("storage", (e) => { if (e.key === KEY && isOpen()) render(); });

  // язык переключили — перерисовать (app.js уже поменял <html lang>)
  document.addEventListener("click", (e) => {
    if (e.target.closest && e.target.closest(".lang-switch button")) {
      $("classStatus").textContent = ""; // сообщение на прежнем языке не оставляем
      texts(); if (isOpen()) render();
    }
  });

  texts();
  if (location.hash === "#class") {
    history.replaceState({ view: "class" }, "", location.href);
    const ob = $("onboarding");
    if (ob && ob.open) ob.close();
    show(true);
  }

  window.JolClass = { save: (lesson) => { clearTimeout(timer); pending = null; save(lesson, false); }, draft, open };
})();
