/* Режим показа: /?tour=1.
   Полноэкранный слой поверх страницы: живой разбор четырёх задач, листается клавишами,
   кликом или свайпом. Каждый ответ репетитора приходит от сервиса (POST /demo/tutor)
   в момент показа — заранее записанных ответов здесь нет. Верный ответ в браузер не попадает.
   Слой — собственный <dialog> в top layer, поэтому разметка основной страницы не важна.
   Без tour=1 в адресе скрипт ничего не делает. */
(function () {
  "use strict";

  if (new URLSearchParams(location.search).get("tour") !== "1") return;

  /* Сценарий: по одной задаче на предмет, две на казахском. lang — до загрузки /demo/samples. */
  const TASKS = [
    { id: "2", lang: "ru" },    // математика
    { id: "9", lang: "kk" },    // физика
    { id: "83", lang: "kk" },   // химия
    { id: "85", lang: "ru" },   // информатика
  ];
  const TASK_IDS = TASKS.map((x) => x.id);
  const SLOW_MS = 30000;                     // после 30 с — сообщение и «Повторить», ответ всё ещё ждём
  const END = TASK_IDS.length + 1;           // сегменты: 0 — обложка, 1..4 — задачи, 5 — конец

  const SUBJECTS = { math: "Математика", physics: "Физика", chemistry: "Химия", informatics: "Информатика" };

  const T = {
    ru: {
      langName: "по-русски",
      task: (n, total) => `Задача ${n} / ${total}`,
      step: (i, n) => `шаг ${i} / ${n}`,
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
      backendRule: "шаблоны, без модели",
      backendModel: "Qwen3.5-0.8B",
    },
    kk: {
      langName: "қазақша",
      task: (n, total) => `Есеп ${n} / ${total}`,
      step: (i, n) => `қадам ${i} / ${n}`,
      condition: "Есептің шарты",
      student: "Оқушының жауабы",
      hidden: "Дұрыс жауапты репетитор біледі, бірақ экранға шығармайды.",
      diag: "Қате неде",                                   // kk: проверить носителем
      steps: (i, n) => `Кеңес ${i} / ${n}`,
      check: "Өзіңді тексер",
      thinking: "Репетитор ойланып жатыр…",                // kk: проверить носителем
      time: "Жауап уақыты",
      slow: "Репетитор 30 секундтан ұзақ ойланып жатыр.",  // kk: проверить носителем
      slowSub: "Күте тұруға болады — жауап келгенде өзі шығады. Немесе қайта сұраңыз.", // kk: проверить носителем
      errNet: "Сервер жауап бермеді.",
      errHttp: (c) => `Сервер қатемен жауап берді (HTTP ${c}).`, // kk: проверить носителем
      errEmpty: "Модель жауапты керекті пішінде құрастыра алмады.",
      errMissing: "Бұл есеп серверде табылмады.",           // kk: проверить носителем
      errSub: "Көрсетілім тоқтамайды: сұрауды қайталаңыз немесе келесі есепке өтіңіз.", // kk: проверить носителем
      retry: "Қайталау",                                    // kk: проверить носителем
      skip: "келесі есеп",                                  // kk: проверить носителем
      next: "Әрі қарай",
      prev: "Артқа",                                        // kk: проверить носителем
      exit: "Шығу",                                         // kk: проверить носителем
      keys: [["→", "пробел"], "әрі қарай", ["←"], "артқа", ["R"], "қайталау", ["Esc"], "шығу"], // kk: проверить носителем
      ready: "дайын",                                       // kk: проверить носителем
      pending: "ойланып жатыр…",                            // kk: проверить носителем
      failed: "қате",
      backendRule: "шаблондар, модельсіз",
      backendModel: "Qwen3.5-0.8B",
    },
  };

  /* Обложка и последний слайд не относятся к одной задаче — подписи на двух языках. */
  const BOTH = {
    tagline: { kk: "Жауапты айтпайды, жолды көрсетеді", ru: "Не говорит ответ, а показывает путь" },
    lead: { kk: "Төрт есепті тікелей талдау", ru: "Живой разбор четырёх задач" },  // kk: проверить носителем
    start: { kk: "бастау", ru: "начать" },
    service: { kk: "Сервис", ru: "Сервис" },
    done: { kk: "Көрсетілім аяқталды", ru: "Показ окончен" },                       // kk: проверить носителем
    avg: { kk: "Орташа жауап уақыты", ru: "Среднее время ответа" },               // kk: проверить носителем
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
  let swipedAt = 0;
  let timer = 0;
  let raising = false;
  let active = false;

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
    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined || c === false || c === "") continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  const root = el("dialog", { class: "zt-root", "aria-label": "Жол — режим показа", tabindex: "-1" });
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

  function fmtSec(ms) {
    const s = ms / 1000;
    return (s < 10 ? s.toFixed(2) : s.toFixed(1)).replace(".", ",") + " с";
  }

  function elapsedOf(task) { return performance.now() - task.started; }

  async function getJSON(path) {
    const ctrl = new AbortController();
    const kill = setTimeout(() => ctrl.abort(), SLOW_MS);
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

  /* Живой запрос разбора. Время — от отправки до разобранного ответа. */
  async function ask(task) {
    if (!active || !task.sample) return;
    if (task.ctrl) task.ctrl.abort();
    const ctrl = new AbortController();
    Object.assign(task, { status: "pending", started: performance.now(), ms: 0, data: null, error: null, ctrl, slow: false });
    render();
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
      if (task.ctrl !== ctrl) return;
      if (!data.diagnosis) throw { kind: "empty" };
      task.ms = performance.now() - task.started;
      task.data = data;
      task.status = "ok";
    } catch (e) {
      if (task.ctrl !== ctrl) return;   // запрос заменён повтором или показ закрыт
      task.ms = performance.now() - task.started;
      task.status = "error";
      task.error = e && e.kind ? e : { kind: "net" };
    } finally {
      if (task.ctrl === ctrl) task.ctrl = null;
    }
    render();
  }

  /* Прогрев: сразу после входа — задачи и все четыре разбора параллельно. */
  async function loadAll() {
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
    }
    state.tasks.filter((t) => t.sample && t.status !== "ok").forEach(ask);
    render();
  }

  function retry() {
    if (state.samplesStatus === "error" || state.tasks.some((t) => !t.sample && t.status === "error")) {
      if (state.samplesStatus !== "pending") loadAll();
      return;
    }
    const inTask = state.seg >= 1 && state.seg < END;
    const targets = inTask ? [state.tasks[state.seg - 1]] : state.tasks;
    targets.filter((t) => t.sample && (t.status === "error" || (t.status === "pending" && t.slow))).forEach(ask);
  }

  function canRetry() {
    if (state.samplesStatus === "error") return true;
    const inTask = state.seg >= 1 && state.seg < END;
    const targets = inTask ? [state.tasks[state.seg - 1]] : state.tasks;
    return targets.some((t) => t.status === "error" || (t.status === "pending" && t.slow));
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
    else return;
    render();
  }

  function prev() {
    if (state.i > 0) state.i -= 1;
    else if (state.seg > 0) { state.seg -= 1; state.i = slidesOf(state.seg).length - 1; }
    else return;
    render();
  }

  function jump(seg) {
    state.seg = Math.max(0, Math.min(END, seg));
    state.i = 0;
    render();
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

  function backendText(lang) {
    const b = state.backend;
    if (!b) return "";
    return b === "rule" ? `rule · ${T[lang].backendRule}` : `${b} · ${T[lang].backendModel}`;
  }

  function statusText(task, lang) {
    const t = T[lang];
    if (task.status === "ok") return el("span", { class: "zt-st ok" }, `${t.ready} · ${fmtSec(task.ms)}`);
    if (task.status === "error") return el("span", { class: "zt-st err" }, t.failed, " · ", el("kbd", null, "R"));
    if (task.status === "pending") {
      return el("span", { class: "zt-st wait" }, `${t.pending} `,
        el("span", { "data-zt-elapsed": task.id }, elapsedLabel(task)));
    }
    return el("span", { class: "zt-st wait" }, t.pending);
  }

  function elapsedLabel(task) { return Math.floor(elapsedOf(task) / 1000) + " с"; }

  function renderTop(slide, task, lang) {
    const brand = el("div", { class: "zt-brand" }, el("span", { class: "zt-mark", "aria-hidden": "true" }, "Ж"), "Жол");
    top.replaceChildren(brand);
    if (task) {
      const t = T[lang];
      const slides = slidesOf(state.seg);
      const dots = el("span", { class: "zt-dots", "aria-hidden": "true" },
        slides.map((_, k) => el("i", { class: k === state.i ? "on" : k < state.i ? "done" : "" })));
      top.append(el("div", { class: "zt-meta", lang },
        el("span", { class: "zt-progress" }, t.task(state.seg, TASK_IDS.length)),
        el("span", { class: "zt-stepno" }, t.step(state.i + 1, slides.length)),
        dots,
        task.sample ? el("span", { class: "zt-subject" }, `${SUBJECTS[task.sample.subject] || task.sample.subject} · ${t.langName}`) : null));
      const chips = el("div", { class: "zt-chips", lang });
      if (task.status === "ok") {
        chips.append(el("span", { class: "zt-chip ok" }, `${t.time}: `, el("b", null, fmtSec(task.ms))));
      } else if (task.status === "pending") {
        chips.append(el("span", { class: "zt-chip" }, `${t.pending} `,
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
    btnExit.title = "Esc";
    btnPrev.replaceChildren(el("span", { "aria-hidden": "true" }, "←"), label("prev"));
    btnNext.replaceChildren(label("next"), el("span", { "aria-hidden": "true" }, "→"));
    btnPrev.disabled = state.seg === 0 && state.i === 0;
    btnNext.disabled = state.seg === END;
    const keys = t.keys;
    const parts = [];
    for (let k = 0; k < keys.length; k += 2) {
      if (keys[k][0] === "R" && !canRetry()) continue;
      const word = lang === "both" ? `${tk.keys[k + 1]} · ${keys[k + 1]}` : keys[k + 1];
      parts.push(el("span", { class: "zt-key" }, keys[k].map((x, j) => [j ? " / " : "", el("kbd", null, x)]), " ", word));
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
    const thinking = el("div", { class: "zt-wait" },
      el("span", { class: "zt-pulse", "aria-hidden": "true" }, el("span"), el("span"), el("span")),
      el("span", null, t.thinking),
      task.status === "pending" ? el("span", { class: "zt-elapsed", "data-zt-elapsed": task.id }, elapsedLabel(task)) : null);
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

  function coverRows() {
    return el("ol", { class: "zt-rows" }, state.tasks.map((task, k) => {
      const l = langOf(task);
      const t = T[l];
      const subj = task.sample ? `${SUBJECTS[task.sample.subject] || task.sample.subject} · ${t.langName}` : "…";
      return el("li", { lang: l, class: "zt-row" },
        el("span", { class: "zt-row-n" }, String(k + 1)),
        el("span", { class: "zt-row-subj" }, subj),
        statusText(task, l));
    }));
  }

  function bilingual(pair, cls) {
    return el("p", { class: cls },
      el("span", { lang: "kk", class: "kk" }, pair.kk),
      el("span", { lang: "ru", class: "ru" }, pair.ru));
  }

  function renderCover() {
    const slide = el("div", { class: "zt-slide zt-cover" },
      el("h1", { class: "zt-cover-title" }, el("span", { class: "zt-mark", "aria-hidden": "true" }, "Ж"), "Жол"),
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
      slide.append(coverRows());
    }
    const be = state.backend;
    slide.append(el("p", { class: "zt-cover-foot" },
      be ? el("span", { class: "zt-chip zt-backend" }, `${BOTH.service.ru}: `,
        el("b", null, be), ` · ${be === "rule" ? `${T.kk.backendRule} / ${T.ru.backendRule}` : T.ru.backendModel}`) : null,
      el("span", { class: "zt-start" }, el("kbd", null, "→"), " / ", el("kbd", null, "пробел"), ` — ${BOTH.start.kk} · ${BOTH.start.ru}`)));
    return slide;
  }

  function renderEnd() {
    const okTimes = state.tasks.filter((t) => t.status === "ok").map((t) => t.ms);
    const slide = el("div", { class: "zt-slide zt-cover zt-end" },
      el("h1", { class: "zt-cover-title" }, el("span", { class: "zt-mark", "aria-hidden": "true" }, "Ж"), "Жол"),
      bilingual(BOTH.done, "zt-tag"),
      coverRows());
    if (okTimes.length > 1) {
      const avg = okTimes.reduce((a, b) => a + b, 0) / okTimes.length;
      slide.append(el("p", { class: "zt-avg" }, `${BOTH.avg.kk} · ${BOTH.avg.ru}: `, el("b", null, fmtSec(avg))));
    }
    slide.append(el("p", { class: "zt-cover-foot" },
      el("span", { class: "zt-start" }, el("kbd", null, "Esc"), ` — ${T.kk.exit} · ${T.ru.exit}`)));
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
          el("span", { class: "zt-pulse", "aria-hidden": "true" }, el("span"), el("span"), el("span")), el("span", null, t.thinking)));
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
    return node;
  }

  function render() {
    if (!active) return;
    const slides = slidesOf(state.seg);
    if (state.i > slides.length - 1) state.i = slides.length - 1;
    const slide = slides[state.i];
    const task = state.seg >= 1 && state.seg < END ? state.tasks[state.seg - 1] : null;
    const lang = task ? langOf(task) : "both";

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

  /* Длинный ответ модели не должен вылезать за экран: уменьшаем шрифт слайда, пока не влезет. */
  function fit() {
    let f = 1;
    root.style.setProperty("--zt-fit", "1");
    while (stage.scrollHeight > stage.clientHeight + 1 && f > 0.6) {
      f = Math.round((f - 0.06) * 100) / 100;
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
    let handled = true;
    if (k === "ArrowRight" || k === " " || k === "Spacebar" || k === "PageDown") next();
    else if (k === "ArrowLeft" || k === "PageUp") prev();
    else if (k === "Escape" || k === "Esc") exit();
    else if (e.code === "KeyR") retry();
    else if (k === "Home") jump(0);
    else if (k === "End") jump(END);
    else if (/^Digit[1-4]$/.test(e.code)) jump(Number(e.code.slice(5)));
    else handled = false;
    if (handled) { e.preventDefault(); e.stopPropagation(); }
  }

  function onStageClick(e) {
    if (Date.now() - swipedAt < 500) return;
    if (e.target.closest("button, a")) return;
    const sel = window.getSelection && String(window.getSelection());
    if (sel) return;
    const r = stage.getBoundingClientRect();
    if (e.clientX - r.left < r.width * 0.25) prev(); else next();
  }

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
      swipedAt = Date.now();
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

  function exit() {
    if (!active) return;
    active = false;
    clearInterval(timer);
    for (const task of state.tasks) {
      if (task.ctrl) { const c = task.ctrl; task.ctrl = null; c.abort(); }
    }
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("resize", onResize);
    observer.disconnect();
    try { if (root.open) root.close(); } catch (err) { /* уже закрыт */ }
    root.remove();
    document.documentElement.classList.remove("zt-on");
    document.title = savedTitle;
    const url = new URL(location.href);
    url.searchParams.delete("tour");
    history.replaceState(history.state, "", url.pathname + url.search + url.hash);
  }

  function start() {
    active = true;
    document.documentElement.classList.add("zt-on");
    document.title = "Жол — режим показа";
    document.body.append(root);
    if (typeof root.showModal === "function") root.showModal();
    else root.setAttribute("open", "");
    root.focus({ preventScroll: true });
    root.addEventListener("cancel", (e) => { e.preventDefault(); exit(); });
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", onResize);
    stage.addEventListener("click", onStageClick);
    stage.addEventListener("touchstart", onTouchStart, { passive: true });
    stage.addEventListener("touchend", onTouchEnd, { passive: true });
    observer.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["open"] });
    timer = setInterval(tick, 250);
    render();
    loadAll();
  }

  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start, { once: true });
})();
