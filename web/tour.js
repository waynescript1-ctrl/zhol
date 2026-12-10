/* Режим показа: /?tour=1.
   Полноэкранный слой поверх страницы: живой разбор четырёх задач (/?tour=1&n=2 — только
   первых двух), листается клавишами,
   кликом или свайпом. Каждый ответ репетитора приходит от сервиса (POST /demo/tutor)
   в момент показа — заранее записанных ответов здесь нет. Верный ответ в браузер не попадает.
   Запросы: до первого «дальше» ни одного /demo/tutor (грузится только список задач).
   Запрос задачи уходит, когда открывается её слайд; когда ответ пришёл, заранее запрашивается
   ровно одна следующая задача. В полёте — не больше текущей и следующей, остальные отменяются.
   Пока ответа на текущую задачу нет, на <main> стоит aria-busy="true".
   Слой — собственный <dialog> в top layer, поэтому разметка основной страницы не важна.
   Без tour=1 в адресе скрипт ничего не делает. */
(function () {
  "use strict";

  const params = new URLSearchParams(location.search);
  if (params.get("tour") !== "1") return;

  /* Сценарий: по одной задаче на предмет, две на казахском. lang — до загрузки /demo/samples. */
  const ALL_TASKS = [
    { id: "2", lang: "ru" },    // математика
    { id: "9", lang: "kk" },    // физика
    { id: "83", lang: "kk" },   // химия
    { id: "85", lang: "ru" },   // информатика
  ];
  /* &n=2 — показ только из первых n задач. Сервер модели отвечает на один запрос за раз,
     поэтому задачи за пределами n не запрашиваются никогда, даже заранее: живая задача
     на главной странице после Esc не встаёт в очередь за ними. Без n — все четыре. */
  const nParam = Number.parseInt(params.get("n") || "", 10);
  const TASKS = ALL_TASKS.slice(0, nParam >= 1 && nParam <= ALL_TASKS.length ? nParam : ALL_TASKS.length);
  const TASK_IDS = TASKS.map((x) => x.id);
  const SLOW_MS = 30000;                     // после 30 с — сообщение и «Повторить», ответ всё ещё ждём
  const END = TASK_IDS.length + 1;           // сегменты: 0 — обложка, 1..n — задачи, n+1 — конец

  const SUBJECTS = { math: "Математика", physics: "Физика", chemistry: "Химия", informatics: "Информатика" };

  const T = {
    ru: {
      langName: "по-русски",
      task: (n, total) => `Задача ${n} / ${total}`,
      step: (i, n) => `${i} / ${n}`,
      condition: "Условие задачи",
      student: "Ответ ученика",
      hidden: "Верный ответ знает только репетитор, на экран он не попадает.",
      diag: "В чём ошибка",
      steps: (i, n) => `Подсказка ${i} / ${n}`,
      check: "Проверь себя",
      thinking: "Репетитор думает…",
      time: "Время ответа",
      slow: "Репетитор думает дольше 30 секунд.",
      slowSub: "Можно подождать — ответ появится сам. Или запросите заново.",
      errNet: "Сервер не ответил.",
      errHttp: (c) => `Сервер ответил ошибкой (HTTP ${c}).`,
      errEmpty: "Модель не смогла собрать ответ в нужном формате.",
      errMissing: "Такой задачи нет на сервере.",
      errSub: "Показ не прерывается: повторите запрос или перейдите к следующей задаче.",
      retry: "Повторить",
      skip: "следующая задача",
      next: "Дальше",
      prev: "Назад",
      exit: "Выход",
      keys: [["→", "пробел"], "дальше", ["←"], "назад", ["R"], "повторить", ["Esc"], "выход"],
      ready: "готово",
      pending: "думает…",
      failed: "ошибка",
      notRun: "ответ не показан",
      backendModel: "Qwen3.5-0.8B",
      json: "Что вернул сервис (JSON)",
    },
    kk: {
      langName: "қазақша",
      task: (n, total) => `Есеп ${n} / ${total}`,
      step: (i, n) => `${i} / ${n}`,
      condition: "Есептің шарты",
      student: "Оқушының жауабы",
      hidden: "Дұрыс жауапты репетитор біледі, бірақ экранға шығармайды.",
      diag: "Қате неде",
      steps: (i, n) => `Кеңес ${i} / ${n}`,
      check: "Өзіңді тексер",
      thinking: "Репетитор ойланып жатыр…",
      time: "Жауап уақыты",
      slow: "Репетитор 30 секундтан астам уақыт ойланып жатыр.",
      slowSub: "Күте тұрыңыз — жауап дайын болғанда экранға өзі шығады. Немесе сұрауды қайталаңыз.",
      errNet: "Сервер жауап бермеді.",
      errHttp: (c) => `Серверден қате келді (HTTP ${c}).`,
      errEmpty: "Репетитор жауапты қажетті пішімде бере алмады. Қайталап көріңіз.",
      errMissing: "Бұл есеп серверде табылмады.",
      errSub: "Көрсетілім тоқтамайды: сұрауды қайталаңыз немесе келесі есепке өтіңіз.",
      retry: "Қайталау",
      skip: "келесі есеп",
      next: "Әрі қарай",
      prev: "Артқа",
      exit: "Шығу",
      keys: [["→", "бос орын"], "әрі қарай", ["←"], "артқа", ["R"], "қайталау", ["Esc"], "шығу"],
      ready: "дайын",
      pending: "ойланып жатыр…",
      failed: "қате",
      notRun: "жауап көрсетілмеді",
      backendModel: "Qwen3.5-0.8B",
      json: "Сервис жауабы (JSON)",
    },
  };

  /* Обложка и последний слайд не относятся к одной задаче — подписи на двух языках.
     К ученику — на «сен», к ведущему и залу — на «сіз». [x] — клавиша или кнопка. */
  const BOTH = {
    title: "Жол — көрсетілім / показ",
    tagline: { kk: "Жауапты айтпайды, жолды көрсетеді", ru: "Не говорит ответ, а показывает путь" },
    lead: {
      kk: ["Бір есеп", "Екі есеп", "Үш есеп", "Төрт есеп"][TASKS.length - 1] + " көз алдыңызда талданады",
      ru: "Живой разбор " + ["одной задачи", "двух задач", "трёх задач", "четырёх задач"][TASKS.length - 1],
    },
    startKeys: {
      kk: ["Бастау үшін ", ["бос орын"], " пернесін басыңыз"],
      ru: ["Нажмите ", ["пробел"], ", чтобы начать"],
    },
    startTouch: {
      kk: ["Бастау үшін ", ["Әрі қарай"], " батырмасын басыңыз"],
      ru: ["Нажмите ", ["Дальше"], ", чтобы начать"],
    },
    service: "Сервис", // одно слово в обоих языках, как «Сервис жауабы»
    done: { kk: "Көрсетілім аяқталды", ru: "Показ окончен" },
    avg: { kk: "Орташа жауап уақыты", ru: "Среднее время ответа" },
    begin: { kk: "Сабақты бастау", ru: "Начать заниматься" },
  };

  /* ------------------------------------------------------------ состояние */

  const state = {
    seg: 0,
    i: 0,
    backend: "",
    samplesStatus: "idle",   // idle | pending | ok | error
    samplesError: null,
    tasks: TASKS.map(({ id, lang }) => ({
      id, lang, sample: null, status: "idle", started: 0, ms: 0, data: null, error: null, ctrl: null, slow: false,
    })),
  };
  let lastKey = "";
  let timer = 0;
  let raising = false;
  let active = false;

  /* ------------------------------------------------------------ элементы */

  /* значок «Жол» — линия пути с двумя узлами, как в шапке сайта */
  function markEl() {
    const s = el("span", { class: "zt-mark", "aria-hidden": "true" });
    s.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 18 C9 18 9 6 14 6 S20 12 20 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="4" cy="18" r="2" fill="var(--zt-desk)" stroke="currentColor" stroke-width="1.5"/><circle cx="20" cy="12" r="2" fill="var(--zt-desk)" stroke="#2f5bff" stroke-width="1.5"/></svg>';
    return s;
  }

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
    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined || c === false || c === "") continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  const root = el("dialog", { class: "zt-root", "aria-label": BOTH.title, tabindex: "-1" });
  const top = el("header", { class: "zt-top" });
  const barFill = el("i");
  const bar = el("div", { class: "zt-bar", "aria-hidden": "true" }, barFill);
  const stage = el("main", { class: "zt-stage", "aria-live": "polite" });
  const btnExit = el("button", { type: "button", class: "zt-btn zt-exit", onclick: () => exit() });
  const btnPrev = el("button", { type: "button", class: "zt-btn zt-prev", onclick: () => prev() });
  const btnNext = el("button", { type: "button", class: "zt-btn primary zt-next", onclick: () => next() });
  const keysHint = el("div", { class: "zt-keys" });
  const foot = el("footer", { class: "zt-foot" }, btnExit, keysHint, btnPrev, btnNext);
  root.append(top, bar, stage, foot);

  /* ------------------------------------------------------------ сеть */

  /* Время — везде одним форматом: один знак после запятой, меньше 0,1 с — «< 0,1 с». */
  function fmtSec(ms) {
    const s = ms / 1000;
    if (s < 0.1) return "< 0,1 с";
    return s.toFixed(1).replace(".", ",") + " с";
  }

  function elapsedOf(task) { return performance.now() - task.started; }

  /* Esc отменяет всё, что показ ещё ждёт: разборы — через task.ctrl, служебные запросы — через life. */
  const life = new AbortController();

  async function getJSON(path) {
    const ctrl = new AbortController();
    const kill = setTimeout(() => ctrl.abort(), SLOW_MS);
    life.signal.addEventListener("abort", () => ctrl.abort(), { once: true });
    try {
      const res = await fetch(path, { cache: "no-store", signal: ctrl.signal });
      if (!res.ok) throw { kind: "http", code: res.status };
      return await res.json();
    } catch (e) {
      throw e && e.kind ? e : { kind: "net" };
    } finally {
      clearTimeout(kill);
    }
  }

  function normalize(raw) {
    const data = raw && typeof raw === "object" ? raw : {};
    const str = (v) => (typeof v === "string" ? v.trim() : "");
    return {
      diagnosis: str(data.diagnosis),
      hint_steps: Array.isArray(data.hint_steps) ? data.hint_steps.map(str).filter(Boolean) : [],
      check_question: str(data.check_question),
    };
  }

  function currentTask() {
    return state.seg >= 1 && state.seg < END ? state.tasks[state.seg - 1] : null;
  }

  /* Живой запрос разбора. Время — от отправки этого запроса до разобранного ответа. */
  function ask(task) {
    if (!active || !task.sample) return;
    if (task.ctrl) task.ctrl.abort();
    const ctrl = new AbortController();
    Object.assign(task, { status: "pending", started: performance.now(), ms: 0, data: null, error: null, ctrl, slow: false });
    run(task, ctrl);
  }

  async function run(task, ctrl) {
    let result;
    try {
      const res = await fetch("/demo/tutor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sample_id: task.id, student_answer: task.sample.student_answer }),
        cache: "no-store",
        signal: ctrl.signal,
      });
      if (!res.ok) throw { kind: "http", code: res.status };
      let raw;
      try { raw = await res.json(); } catch (err) { throw { kind: "empty" }; }
      const data = normalize(raw);
      if (!data.diagnosis) throw { kind: "empty" };
      result = { status: "ok", data, raw };
    } catch (e) {
      result = { status: "error", error: e && e.kind ? e : { kind: "net" } };
    }
    if (task.ctrl !== ctrl) return;   // запрос отменён, заменён повтором или показ закрыт
    Object.assign(task, result, { ms: performance.now() - task.started, ctrl: null });
    update();
  }

  function cancel(task) {
    const c = task.ctrl;
    Object.assign(task, { status: "idle", started: 0, ms: 0, data: null, raw: null, error: null, ctrl: null, slow: false });
    if (c) c.abort();
  }

  /* Какие разборы должны быть запрошены сейчас: текущая задача, а когда её ответ пришёл —
     ещё одна следующая (страховка). Всё, что дальше, отменяется. Если ведущий заново открывает
     задачу, на которой была ошибка, запрос повторяется сам. */
  let syncedSeg = 0;
  function syncRequests() {
    if (!active || state.samplesStatus !== "ok") return;
    const entered = state.seg !== syncedSeg;
    syncedSeg = state.seg;
    const c = state.seg - 1;
    state.tasks.forEach((t, k) => { if (t.status === "pending" && k !== c && k !== c + 1) cancel(t); });
    const cur = currentTask();
    if (!cur || !cur.sample) return;
    if (cur.status === "idle" || (entered && cur.status === "error")) ask(cur);
    const nx = state.tasks[c + 1];
    if (cur.status === "ok" && nx && nx.sample && nx.status === "idle") ask(nx);
  }

  function update() {
    syncRequests();
    render();
  }

  /* При входе — только служебное: бэкенд и список задач. Разборы не запрашиваются. */
  async function loadSamples() {
    state.samplesStatus = "pending";
    state.samplesError = null;
    render();
    let samples;
    try {
      const [info, list] = await Promise.all([getJSON("/demo/info").catch(() => null), getJSON("/demo/samples")]);
      if (info && info.backend) state.backend = String(info.backend);
      samples = list;
    } catch (e) {
      if (!active) return;
      state.samplesStatus = "error";
      state.samplesError = e;
      render();
      return;
    }
    if (!active) return;
    state.samplesStatus = "ok";
    const byId = new Map((Array.isArray(samples) ? samples : []).map((s) => [String(s.id), s]));
    for (const task of state.tasks) {
      task.sample = byId.get(task.id) || null;
      if (!task.sample) Object.assign(task, { status: "error", error: { kind: "missing" } });
      else if (task.status === "error" && task.error && task.error.kind === "missing") Object.assign(task, { status: "idle", error: null });
    }
    update();   // если ведущий уже листает задачи — запрос текущей уходит сейчас
  }

  /* R — только текущая задача: на обложке и в конце разборы не запрашиваются. */
  function retry() {
    const task = currentTask();
    if (state.samplesStatus === "error" || (task && !task.sample && task.status === "error")) {
      if (state.samplesStatus !== "pending") loadSamples();
      return;
    }
    if (!canRetry()) return;
    ask(task);
    update();
  }

  function canRetry() {
    if (state.samplesStatus === "error") return true;
    const task = currentTask();
    return !!task && (task.status === "error" || (task.status === "pending" && task.slow));
  }

  /* ------------------------------------------------------------ слайды */

  function slidesOf(seg) {
    if (seg === 0) return [{ kind: "cover" }];
    if (seg === END) return [{ kind: "end" }];
    const task = state.tasks[seg - 1];
    const list = [{ kind: "task" }];
    if (task.status === "ok") {
      list.push({ kind: "diag" });
      task.data.hint_steps.forEach((_, k) => list.push({ kind: "step", k }));
      if (task.data.check_question) list.push({ kind: "check" });
    } else if (task.sample) {
      list.push({ kind: "wait" });
    }
    return list;
  }

  function next() {
    const n = slidesOf(state.seg).length;
    if (state.i < n - 1) state.i += 1;
    else if (state.seg < END) { state.seg += 1; state.i = 0; }
    else return;   // последний слайд: дальше ничего — не зацикливаемся и не выходим
    update();
  }

  function prev() {
    if (state.i > 0) state.i -= 1;
    else if (state.seg > 0) { state.seg -= 1; state.i = slidesOf(state.seg).length - 1; }
    else return;
    update();
  }

  function jump(seg) {
    state.seg = Math.max(0, Math.min(END, seg));
    state.i = 0;
    update();
  }

  function overallProgress() {
    let total = 0;
    let before = 0;
    for (let s = 0; s <= END; s += 1) {
      const n = slidesOf(s).length;
      if (s < state.seg) before += n;
      total += n;
    }
    return total > 1 ? (before + state.i) / (total - 1) : 0;
  }

  /* ------------------------------------------------------------ отрисовка */

  /* Подпись сервиса — только когда отвечает модель; режим шаблонов (rule) на экран не выводим. */
  function backendText(lang) {
    const b = state.backend;
    if (!b || b === "rule") return "";
    return `${b} · ${T[lang].backendModel}`;
  }

  /* Последний слайд общий для двух языков — статусы тоже на двух языках. */
  function statusText(task) {
    const both = (k) => `${T.kk[k]} · ${T.ru[k]}`;
    if (task.status === "ok") return el("span", { class: "zt-st ok" }, `✓ ${both("ready")} · ${fmtSec(task.ms)}`);
    if (task.status === "error") return el("span", { class: "zt-st err" }, both("failed"));
    if (task.status === "pending") {
      return el("span", { class: "zt-st wait" }, `${both("pending")} `,
        el("span", { "data-zt-elapsed": task.id }, elapsedLabel(task)));
    }
    return el("span", { class: "zt-st wait" }, both("notRun"));
  }

  function elapsedLabel(task) { return Math.floor(elapsedOf(task) / 1000) + " с"; }

  function renderTop(slide, task, lang) {
    const brand = el("div", { class: "zt-brand" }, markEl(), "Жол");
    top.replaceChildren(brand);
    if (task) {
      const t = T[lang];
      const slides = slidesOf(state.seg);
      /* Сколько шагов в задаче, известно только после ответа модели — до него шаги не показываем,
         чтобы «шаг 2 / 2» не превращалось в «шаг 2 / 7». */
      const known = task.status === "ok";
      const dots = known ? el("span", { class: "zt-dots", "aria-hidden": "true" },
        slides.map((_, k) => el("i", { class: k === state.i ? "on" : k < state.i ? "done" : "" }))) : null;
      top.append(el("div", { class: "zt-meta", lang },
        el("span", { class: "zt-progress" }, t.task(state.seg, TASK_IDS.length)),
        known ? el("span", { class: "zt-stepno" }, t.step(state.i + 1, slides.length)) : null,
        dots,
        task.sample ? el("span", { class: "zt-subject" }, `${SUBJECTS[task.sample.subject] || task.sample.subject} · ${t.langName}`) : null));
      const chips = el("div", { class: "zt-chips", lang });
      if (task.status === "ok") {
        chips.append(el("span", { class: "zt-chip ok" }, `${t.time}: `, el("b", null, fmtSec(task.ms))));
      } else if (task.status === "pending") {
        chips.append(el("span", { class: "zt-chip wait" }, `${t.pending} `,
          el("b", { "data-zt-elapsed": task.id }, elapsedLabel(task))));
      } else if (task.status === "error") {
        chips.append(el("span", { class: "zt-chip err" }, el("b", null, t.failed)));
      }
      const be = backendText(lang);
      if (be) chips.append(el("span", { class: "zt-chip zt-backend" }, be));
      top.append(chips);
    }
  }

  function renderFoot(lang) {
    const t = T[lang === "both" ? "ru" : lang];
    const tk = T.kk;
    const label = (key) => (lang === "both"
      ? el("span", { class: "zt-btn-text zt-two" }, el("span", { lang: "kk" }, tk[key]), el("span", { lang: "ru" }, T.ru[key]))
      : el("span", { class: "zt-btn-text", lang }, t[key]));
    btnExit.replaceChildren(el("span", { "aria-hidden": "true" }, "×"), label("exit"));
    /* На телефоне подпись скрыта и видно только «×»: имя кнопки — явно, на языке слайда
       (на обложке и последнем слайде — на двух, как «Қайталау · Повторить»). */
    btnExit.setAttribute("aria-label", lang === "both" ? `${tk.exit} · ${T.ru.exit}` : t.exit);
    btnExit.title = "Esc";
    btnPrev.replaceChildren(el("span", { "aria-hidden": "true" }, "←"), label("prev"));
    btnNext.replaceChildren(label("next"), el("span", { "aria-hidden": "true" }, "→"));
    btnPrev.disabled = state.seg === 0 && state.i === 0;
    btnNext.disabled = state.seg === END;
    const keys = t.keys;
    const kbds = (list) => list.map((x, j) => [j ? " / " : "", el("kbd", null, x)]);
    const parts = [];
    for (let k = 0; k < keys.length; k += 2) {
      if (keys[k][0] === "R" && !canRetry()) continue;
      if (lang === "both") {
        /* Каждая половина на своём языке: «[→] / [бос орын] әрі қарай · [пробел] дальше».
           Клавиши, одинаковые в обоих языках (стрелки, Esc), — один раз, в казахской половине. */
        const ruOnly = keys[k].filter((x) => !tk.keys[k].includes(x));
        parts.push(el("span", { class: "zt-key" },
          el("span", { lang: "kk" }, kbds(tk.keys[k]), " ", tk.keys[k + 1]), " · ",
          el("span", { lang: "ru" }, ruOnly.length ? [kbds(ruOnly), " "] : null, keys[k + 1])));
      } else {
        parts.push(el("span", { class: "zt-key" }, kbds(keys[k]), " ", keys[k + 1]));
      }
    }
    keysHint.replaceChildren(...parts);
    keysHint.lang = lang === "both" ? "ru" : lang;
  }

  function strip(task, lang) {
    const t = T[lang];
    return el("div", { class: "zt-strip" },
      el("p", { class: "zt-strip-task" }, task.sample.task),
      el("p", { class: "zt-strip-ans" }, `${t.student}: `, el("b", null, task.sample.student_answer)));
  }

  function retryButton(lang) {
    return el("button", { type: "button", class: "zt-btn primary zt-retry", onclick: () => retry() },
      T[lang].retry, el("kbd", null, "R"));
  }

  function waitBlock(task, lang) {
    const t = T[lang];
    if (task.status === "error") {
      const e = task.error || { kind: "net" };
      const msg = e.kind === "http" ? t.errHttp(e.code) : e.kind === "empty" ? t.errEmpty
        : e.kind === "missing" ? t.errMissing : t.errNet;
      return el("div", { class: "zt-alert", role: "alert" },
        el("p", { class: "zt-alert-title" }, msg),
        el("p", { class: "zt-alert-sub" }, t.errSub),
        el("div", { class: "zt-actions" }, retryButton(lang),
          el("span", { class: "zt-skip" }, el("kbd", null, "→"), " — ", t.skip)));
    }
    /* Секунды — в одном блоке с текстом: на узком экране они переносятся целиком под текст,
       а не сжимаются в столбик справа. */
    const thinking = el("div", { class: "zt-wait" },
      el("span", { class: "zt-pulse", "aria-hidden": "true" }, el("span"), el("span"), el("span")),
      el("span", { class: "zt-wait-text" }, t.thinking,
        task.status === "pending" ? [" ", el("span", { class: "zt-elapsed", "data-zt-elapsed": task.id }, elapsedLabel(task))] : null));
    if (task.status === "pending" && task.slow) {
      return el("div", { class: "zt-waitbox" }, thinking,
        el("div", { class: "zt-alert" },
          el("p", { class: "zt-alert-title" }, t.slow),
          el("p", { class: "zt-alert-sub" }, t.slowSub),
          el("div", { class: "zt-actions" }, retryButton(lang),
            el("span", { class: "zt-skip" }, el("kbd", null, "→"), " — ", t.skip))));
    }
    return thinking;
  }

  /* На обложке — только список задач; статусы и время — на последнем слайде, после живых ответов. */
  function coverRows(withStatus) {
    return el("ol", { class: "zt-rows" }, state.tasks.map((task, k) => {
      const l = langOf(task);
      const t = T[l];
      const subj = task.sample ? `${SUBJECTS[task.sample.subject] || task.sample.subject} · ${t.langName}` : "…";
      return el("li", { lang: l, class: "zt-row" },
        el("span", { class: "zt-row-n" }, String(k + 1)),
        el("span", { class: "zt-row-subj" }, subj),
        withStatus ? statusText(task) : null);
    }));
  }

  function bilingual(pair, cls) {
    return el("p", { class: cls },
      el("span", { lang: "kk", class: "kk" }, pair.kk),
      el("span", { lang: "ru", class: "ru" }, pair.ru));
  }

  function renderCover() {
    const slide = el("div", { class: "zt-slide zt-cover" },
      el("h1", { class: "zt-cover-title" }, markEl(), "Жол"),
      bilingual(BOTH.tagline, "zt-tag"),
      el("p", { class: "zt-cover-lead" }, el("span", { lang: "kk" }, BOTH.lead.kk), " · ", el("span", { lang: "ru" }, BOTH.lead.ru)));
    if (state.samplesStatus === "error") {
      const e = state.samplesError || { kind: "net" };
      slide.append(el("div", { class: "zt-alert", role: "alert" },
        el("p", { class: "zt-alert-title" },
          el("span", { lang: "kk" }, e.kind === "http" ? T.kk.errHttp(e.code) : T.kk.errNet), " ",
          el("span", { lang: "ru" }, e.kind === "http" ? T.ru.errHttp(e.code) : T.ru.errNet)),
        el("div", { class: "zt-actions" },
          el("button", { type: "button", class: "zt-btn primary zt-retry", onclick: () => retry() },
            `${T.kk.retry} · ${T.ru.retry}`, el("kbd", null, "R")))));
    } else {
      slide.append(coverRows(false));
    }
    const phrase = (parts, lang) => el("span", { lang }, parts.map((x) => (Array.isArray(x) ? el("kbd", null, x[0]) : x)));
    slide.append(
      el("p", { class: "zt-start zt-start-keys" }, phrase(BOTH.startKeys.kk, "kk"), phrase(BOTH.startKeys.ru, "ru")),
      el("p", { class: "zt-start zt-start-touch" }, phrase(BOTH.startTouch.kk, "kk"), phrase(BOTH.startTouch.ru, "ru")));
    const be = state.backend;
    if (be && be !== "rule") {
      slide.append(el("p", { class: "zt-cover-foot" },
        el("span", { class: "zt-chip zt-backend" }, `${BOTH.service}: `,
          el("b", null, be), ` · ${T.ru.backendModel}`)));
    }
    return slide;
  }

  function renderEnd() {
    const okTimes = state.tasks.filter((t) => t.status === "ok").map((t) => t.ms);
    const slide = el("div", { class: "zt-slide zt-cover zt-end" },
      el("h1", { class: "zt-cover-title" }, markEl(), "Жол"),
      bilingual(BOTH.done, "zt-tag"),
      coverRows(true));
    if (okTimes.length > 1) {
      const avg = okTimes.reduce((a, b) => a + b, 0) / okTimes.length;
      slide.append(el("p", { class: "zt-avg" }, `${BOTH.avg.kk} · ${BOTH.avg.ru}: `, el("b", null, fmtSec(avg))));
    }
    // последний экран: показ закрывается, ученик остаётся на главной странице и решает сам
    slide.append(el("div", { class: "zt-actions zt-begin-row" },
      el("button", { type: "button", class: "zt-btn primary zt-begin", onclick: () => exit() },
        el("span", { lang: "kk" }, BOTH.begin.kk), " · ", el("span", { lang: "ru" }, BOTH.begin.ru))));
    slide.append(el("p", { class: "zt-start zt-esc-hint" },
      el("span", null, el("kbd", null, "Esc"), ` — ${T.kk.exit} · ${T.ru.exit}`)));
    return slide;
  }

  function langOf(task) {
    const l = task.sample ? task.sample.language : task.lang;
    return l === "kk" ? "kk" : "ru";
  }

  function renderTaskSlide(task, slide) {
    const lang = langOf(task);
    const t = T[lang];
    const node = el("div", { class: "zt-slide zt-k-" + slide.kind, lang });
    if (!task.sample) {
      if (state.samplesStatus === "error" || task.status === "error") {
        node.append(waitBlock(Object.assign({}, task, { status: "error", error: task.error || state.samplesError }), lang));
      } else {
        node.append(el("div", { class: "zt-wait" },
          el("span", { class: "zt-pulse", "aria-hidden": "true" }, el("span"), el("span"), el("span")),
          el("span", { class: "zt-wait-text" }, t.thinking)));
      }
      return node;
    }
    if (slide.kind === "task") {
      node.append(
        el("p", { class: "zt-label" }, t.condition),
        el("p", { class: "zt-big" }, task.sample.task),
        el("div", { class: "zt-answer-row" },
          el("p", { class: "zt-label" }, t.student),
          el("p", { class: "zt-answer" }, task.sample.student_answer)),
        el("p", { class: "zt-note" }, t.hidden));
      return node;
    }
    node.append(strip(task, lang));
    if (slide.kind === "wait") {
      node.append(waitBlock(task, lang));
    } else if (slide.kind === "diag") {
      node.append(el("p", { class: "zt-label" }, t.diag), el("p", { class: "zt-model" }, task.data.diagnosis));
    } else if (slide.kind === "step") {
      const steps = task.data.hint_steps;
      node.append(el("p", { class: "zt-label" }, t.steps(slide.k + 1, steps.length)),
        el("ol", { class: "zt-steps" }, steps.slice(0, slide.k + 1).map((s, j) =>
          el("li", { class: j === slide.k ? "cur" : "" }, el("span", { class: "zt-n" }, String(j + 1)), el("span", null, s)))));
    } else if (slide.kind === "check") {
      node.append(el("p", { class: "zt-label" }, t.check), el("p", { class: "zt-model zt-check" }, task.data.check_question));
    }
    // на последнем слайде задачи — ответ сервиса POST /demo/tutor как есть (верного ответа в нём нет)
    const kinds = slidesOf(state.seg);
    if (task.raw && state.i === kinds.length - 1 && slide.kind !== "task") {
      node.append(el("details", { class: "zt-json" },
        el("summary", null, t.json, " ", el("code", null, "POST /demo/tutor")),
        el("pre", { tabindex: "0" }, JSON.stringify(task.raw, null, 2))));
    }
    return node;
  }

  function render() {
    if (!active) return;
    const slides = slidesOf(state.seg);
    if (state.i > slides.length - 1) state.i = slides.length - 1;
    const slide = slides[state.i];
    const task = currentTask();
    const lang = task ? langOf(task) : "both";
    /* «Думает»: ответа на текущую задачу ещё нет. По этому атрибуту запись видео ждёт ответ. */
    const busy = !!task && (task.status === "pending" || (!task.sample && state.samplesStatus === "pending"));
    if (busy) stage.setAttribute("aria-busy", "true");
    else stage.removeAttribute("aria-busy");

    renderTop(slide, task, lang);
    renderFoot(lang);
    barFill.style.width = (overallProgress() * 100).toFixed(1) + "%";

    const node = slide.kind === "cover" ? renderCover() : slide.kind === "end" ? renderEnd() : renderTaskSlide(task, slide);
    const key = `${state.seg}:${state.i}:${slide.kind}`;
    if (key !== lastKey) node.classList.add("zt-in");
    lastKey = key;
    stage.replaceChildren(node);
    stage.scrollTop = 0;
    fit();
    if (!root.contains(document.activeElement)) root.focus({ preventScroll: true });
  }

  /* Короткий слайд крупнее (до +30 %), длинный ответ модели не вылезает за экран:
     начинаем с 1,3 и уменьшаем шрифт слайда, пока не влезет. */
  function fit() {
    let f = 1.3;
    root.style.setProperty("--zt-fit", String(f));
    while (stage.scrollHeight > stage.clientHeight + 1 && f > 0.6) {
      f = Math.round((f - 0.05) * 100) / 100;
      root.style.setProperty("--zt-fit", String(f));
    }
  }

  /* Раз в 250 мс: секунды ожидания и переход в «дольше 30 с». Перерисовка — только при смене состояния. */
  function tick() {
    let changed = false;
    for (const task of state.tasks) {
      if (task.status !== "pending") continue;
      if (!task.slow && elapsedOf(task) > SLOW_MS) { task.slow = true; changed = true; }
      root.querySelectorAll(`[data-zt-elapsed="${task.id}"]`).forEach((n) => { n.textContent = elapsedLabel(task); });
    }
    if (changed) render();
  }

  /* ------------------------------------------------------------ управление */

  function onKey(e) {
    if (!active || e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    if ((k === " " || k === "Spacebar") && e.target.closest?.("button, summary")) return;   // пробел нажимает кнопку или раскрывает «JSON»
    let handled = true;
    if (k === "ArrowRight" || k === " " || k === "Spacebar" || k === "PageDown") next();
    else if (k === "ArrowLeft" || k === "PageUp") prev();
    else if (k === "Escape" || k === "Esc") exit();
    else if (e.code === "KeyR") retry();
    else if (k === "Home") jump(0);
    else if (k === "End") jump(END);
    else if (/^Digit[1-9]$/.test(e.code) && Number(e.code.slice(5)) <= TASK_IDS.length) jump(Number(e.code.slice(5)));
    else handled = false;
    if (handled) { e.preventDefault(); e.stopPropagation(); }
  }

  /* Щелчок мышью по странице показа ничего не листает: только клавиши, кнопки и свайп. */

  let touchX = null;
  let touchY = null;
  function onTouchStart(e) { const p = e.changedTouches[0]; touchX = p.clientX; touchY = p.clientY; }
  function onTouchEnd(e) {
    if (touchX === null) return;
    const p = e.changedTouches[0];
    const dx = p.clientX - touchX;
    const dy = p.clientY - touchY;
    touchX = null;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) {
      if (dx < 0) next(); else prev();
    }
  }

  let resizeFrame = 0;
  function onResize() {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(fit);
  }

  /* Если страница откроет свой модальный диалог поверх показа — поднимаем показ обратно наверх. */
  const observer = new MutationObserver((records) => {
    if (raising || !active) return;
    const opened = records.some((r) => r.target !== root && r.target.tagName === "DIALOG" && r.target.open);
    if (!opened || typeof root.showModal !== "function") return;
    raising = true;
    try { root.close(); root.showModal(); root.focus({ preventScroll: true }); } catch (err) { /* остаёмся как есть */ }
    raising = false;
  });

  const savedTitle = document.title;
  let focusBefore = null;   // что было в фокусе до показа — туда фокус вернётся после выхода

  /* После выхода фокус — на прежнее место; если его не было (показ открылся вместе со страницей) —
     на выбор задачи, с которого ученик начинает сам, а во вкладке «Задача учителя» — на поле ответа. */
  function returnFocus() {
    const shown = (n) => n && n !== document.body && n.isConnected && !n.disabled && n.getClientRects().length > 0;
    const to = [focusBefore, document.getElementById("sampleSelect"), document.getElementById("studentAnswer")].find(shown);
    if (to) to.focus();
  }

  function exit() {
    if (!active) return;
    active = false;
    clearInterval(timer);
    for (const task of state.tasks) {
      if (task.ctrl) { const c = task.ctrl; task.ctrl = null; c.abort(); }
    }
    life.abort();
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("resize", onResize);
    observer.disconnect();
    try { if (root.open) root.close(); } catch (err) { /* уже закрыт */ }
    root.remove();
    document.documentElement.classList.remove("zt-on");
    document.title = savedTitle;
    const url = new URL(location.href);
    url.searchParams.delete("tour");
    url.searchParams.delete("n");
    history.replaceState(history.state, "", url.pathname + url.search + url.hash);
    returnFocus();
  }

  function start() {
    active = true;
    focusBefore = document.activeElement;
    document.documentElement.classList.add("zt-on");
    document.title = BOTH.title;
    document.body.append(root);
    if (typeof root.showModal === "function") root.showModal();
    else root.setAttribute("open", "");
    root.focus({ preventScroll: true });
    root.addEventListener("cancel", (e) => { e.preventDefault(); exit(); });
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", onResize);
    stage.addEventListener("touchstart", onTouchStart, { passive: true });
    stage.addEventListener("touchend", onTouchEnd, { passive: true });
    observer.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["open"] });
    timer = setInterval(tick, 250);
    render();
    loadSamples();
  }

  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start, { once: true });
})();
