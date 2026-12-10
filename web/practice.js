/* Тренажёр ученика: задачи учебного пакета (GET /courses/{name}/tasks — без верных ответов),
   проверка и разбор репетитора (POST /courses/{name}/answer), прогресс в localStorage,
   отчёт CSV для кабинета учителя (POST /courses/{name}/report). Без библиотек и без сети. */
/* mistakes:begin — тетрадь ошибок: чистая логика без DOM (её проверяет tests/test_mistake_book.py через node).
   Задача с ошибкой (неверный ответ, дальше — подсказки) записывается с датой ошибки и шагом интервала.
   Шаг 0 — задача возвращается через 1 день после ошибки, шаг 1 — через 3 дня. Решил при повторе
   с первой попытки (без подсказок) — шаг вперёд, после последнего шага задача уходит из тетради.
   Снова ошибся — дата ошибки обновляется, шаг снова 0. Время приходит только через now(). */
(function (root) {
  'use strict';
  const KEY = 'zhol.mistakes.v1';
  const STEPS = [1, 3]; // дни после ошибки
  const MAX = 200; // не больше стольких задач: самые старые уходят первыми
  const DAY = 864e5;

  // номер календарного дня по местному времени: «через 1 день» = на следующий день, в любой час
  function dayNum(ts) {
    return Math.floor((ts - new Date(ts).getTimezoneOffset() * 60000) / DAY);
  }
  const str = (v, n) => (typeof v === 'string' ? v.slice(0, n) : '');
  // старые или битые данные не роняют страницу: берём только целые записи
  function clean(raw) {
    const list = raw && typeof raw === 'object' && Array.isArray(raw.items) ? raw.items : [];
    const out = [];
    const seen = new Set();
    for (const it of list) {
      if (!it || typeof it !== 'object') continue;
      const course = str(it.course, 200);
      const id = typeof it.id === 'number' ? String(it.id) : str(it.id, 200);
      const at = Number(it.at);
      const step = Number(it.step);
      if (!course || !id || !Number.isFinite(at) || at <= 0) continue;
      const k = course + '\n' + id;
      if (seen.has(k)) continue;
      seen.add(k);
      out.push({
        course, id, topic: str(it.topic, 300), task: str(it.task, 2000), at,
        step: Number.isInteger(step) && step >= 0 && step < STEPS.length ? step : 0,
      });
    }
    return out.slice(-MAX);
  }

  function create(store, now) {
    let items = [];
    try {
      items = clean(JSON.parse(store.getItem(KEY) || 'null'));
    } catch (e) {
      items = [];
    }
    function write() {
      try {
        store.setItem(KEY, JSON.stringify({ v: 1, items }));
      } catch (e) {
        /* хранилище недоступно — тетрадь живёт до перезагрузки */
      }
    }
    const find = (course, id) => items.find((x) => x.course === course && x.id === String(id)) || null;
    function isDue(it) {
      return !!it && dayNum(now()) - dayNum(it.at) >= STEPS[it.step];
    }
    return {
      // ошибка: записать задачу (или обновить дату ошибки и начать интервалы заново)
      add(course, task) {
        const id = String(task.id);
        let it = find(course, id);
        if (!it) {
          it = { course, id };
          items.push(it);
          if (items.length > MAX) items.splice(0, items.length - MAX);
        }
        it.topic = str(task.topic, 300);
        it.task = str(task.task, 2000);
        it.at = now();
        it.step = 0;
        write();
        return it;
      },
      // решено с первой попытки при повторе: 'next' — вернётся ещё раз, 'done' — ушла из тетради
      passed(course, id) {
        const it = find(course, id);
        if (!isDue(it)) return null;
        if (it.step + 1 < STEPS.length) {
          it.step += 1;
          write();
          return 'next';
        }
        items = items.filter((x) => x !== it);
        write();
        return 'done';
      },
      get: find,
      isDue,
      list: (course) => items.filter((x) => x.course === course),
      due: (course) => items.filter((x) => x.course === course && isDue(x)).sort((a, b) => a.at - b.at),
      clear(course) {
        items = items.filter((x) => x.course !== course);
        write();
      },
    };
  }

  root.JolMistakes = { create, clean, dayNum, KEY, STEPS };
})(typeof window !== 'undefined' ? window : globalThis);
/* mistakes:end */
/* mastery:begin — «Освоено» по теме и «Цель на сегодня»: чистая логика без DOM
   (её проверяет tests/test_mastery.py через node). Новой схемы нет: всё лежит в том же объекте
   zhol.practice.v1, в необязательных полях mastery и goal; без них старый прогресс читается как раньше.
   Серия темы: задача темы решена с 1-й или 2-й попытки — закрашен кружок; три подряд — тема освоена.
   Вторая неверная попытка начинает серию заново; освоенная тема остаётся освоенной.
   Цель на сегодня — счёт решённых задач за календарный день (номер дня даёт вызывающий код через now()). */
(function (root) {
  'use strict';
  const NEED = 3; // кружков в серии
  const GOAL = 3; // задач в цели на сегодня
  const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
  const okRun = (v) => (Number.isInteger(v) && v >= 0 ? Math.min(v, NEED) : 0);

  // старый прогресс без серии: задачи темы, решённые не позже второй попытки (порядок не известен)
  function seed(records, topic) {
    let run = 0;
    if (isObj(records)) {
      for (const id of Object.keys(records)) {
        const r = records[id];
        if (isObj(r) && r.topic === topic && r.solved === true && Number.isInteger(r.tries) && r.tries >= 1 && r.tries <= 2) run += 1;
      }
    }
    run = Math.min(run, NEED);
    return { run, done: run >= NEED };
  }
  function entry(m, course, topic) {
    const c = isObj(m) && isObj(m[course]) ? m[course] : null;
    const e = c && isObj(c[topic]) ? c[topic] : null;
    return e ? { run: okRun(e.run), done: e.done === true } : null;
  }
  // состояние темы: записанная серия, а если её ещё нет — из старого прогресса
  function topicState(m, course, topic, records) {
    return entry(m, course, topic) || seed(records, topic);
  }
  // попытка по задаче темы; attempt — номер попытки при этом показе задачи (1, 2, …)
  function hit(m, course, topic, records, attempt, correct) {
    const before = topicState(m, course, topic, records);
    const event = correct && attempt <= 2 ? 'win' : !correct && attempt === 2 ? 'miss' : null;
    if (!event || !isObj(m)) return { event: null, run: before.run, done: before.done, justDone: false, restarted: false };
    const run = event === 'win' ? Math.min(before.run + 1, NEED) : 0;
    const done = before.done || run >= NEED;
    if (!isObj(m[course])) m[course] = {};
    m[course][topic] = { run, done };
    return { event, run, done, justDone: done && !before.done, restarted: event === 'miss' && before.run > 0 };
  }
  // «можно идти дальше»: первая неосвоенная тема по порядку — когда хотя бы одна тема уже освоена
  function nextTopic(m, course, order, records) {
    const st = order.map((tp) => topicState(m, course, tp, records));
    if (!st.some((s) => s.done)) return null;
    const i = st.findIndex((s) => !s.done);
    return i >= 0 ? order[i] : null;
  }
  // битые поля не роняют страницу: берём только целые записи
  function clean(raw) {
    const out = {};
    if (!isObj(raw)) return out;
    for (const course of Object.keys(raw)) {
      if (!isObj(raw[course])) continue;
      for (const topic of Object.keys(raw[course])) {
        const e = entry(raw, course, topic);
        if (e) (out[course] = out[course] || {})[topic] = e;
      }
    }
    return out;
  }

  function goalClean(raw) {
    const g = isObj(raw) ? raw : {};
    return {
      on: g.on === true,
      day: Number.isInteger(g.day) ? g.day : 0,
      n: Number.isInteger(g.n) && g.n > 0 ? g.n : 0,
    };
  }
  const goalToday = (g, day) => (g.day === day ? g.n : 0);
  function goalHit(g, day) {
    if (g.day !== day) {
      g.day = day;
      g.n = 0;
    }
    g.n += 1;
    return g.n;
  }

  root.JolMastery = { NEED, GOAL, seed, topicState, hit, nextTopic, clean, goalClean, goalToday, goalHit };
})(typeof window !== 'undefined' ? window : globalThis);
/* mastery:end */

(function () {
  'use strict';

  // Все строки интерфейса. Ключи в ru и kk совпадают (это проверяет тест).
  const I18N = {
    ru: {
      skip: 'К содержанию',
      nav_aria: 'Разделы тренажёра',
      nav_task: 'Задача',
      nav_progress: 'Прогресс',
      nav_report: 'Отчёт',
      lang_aria: 'Язык задач и интерфейса',
      eyebrow: 'ученику',
      title: 'Тренажёр',
      sub: 'Решай задачи учебного пакета. Репетитор не называет ответ: он показывает, где ошибка, и даёт подсказки по одной. Прогресс сохраняется в этом браузере.',
      setup_eyebrow: 'настройка',
      setup_title: 'Что решаем',
      f_course: 'Учебный пакет',
      f_topic: 'Тема',
      f_student: 'Имя ученика',
      ph_student: 'Например, Айгерим',
      all_topics: 'Все темы',
      task_eyebrow: 'задача',
      task_count: '{n} из {total}',
      f_answer: 'Твой ответ',
      ph_answer: 'Твой ответ',
      check: 'Проверить',
      checking: 'Проверяю…',
      ok: 'Верно',
      wrong: 'Пока неверно',
      next_hint: 'Следующая подсказка',
      retry: 'Попробовать ещё раз',
      next_task: 'Следующая задача',
      skip_task: 'Пропустить задачу',
      no_tasks: 'В этой теме нет задач на выбранном языке.',
      progress_eyebrow: 'прогресс',
      progress_title: 'Прогресс по темам',
      by_topics: 'По темам',
      progress_total: 'Решено задач: {solved} из {total}, с первой попытки — {first}.',
      progress_none: 'Пока ни одной задачи. Начни с любой темы.',
      reset: 'Сбросить прогресс этого пакета',
      reset_confirm: 'Удалить прогресс по этому пакету в этом браузере?',
      report_eyebrow: 'учителю',
      report_title: 'Отчёт для учителя',
      report_note: 'Файл CSV с первой попыткой по каждой задаче. Учитель открывает его в кабинете учителя: «Загрузить CSV». Верных ответов в файле нет: кабинет учителя берёт их на сервере по номеру задачи.',
      export: 'Отчёт для учителя (CSV)',
      open_teacher: 'Кабинет учителя',
      exported: 'Отчёт сохранён: {name}.',
      export_empty: 'Сначала реши хотя бы одну задачу.',
      need_answer: 'Впиши ответ.',
      need_number: 'Напиши ответ числом.',
      no_courses: 'Учебные пакеты не найдены. Скажи учителю.',
      offline: 'Сервер репетитора недоступен. Запусти сервис и обнови страницу.',
      failed: 'Не получилось: {msg}',
      tasks_count: '{n} {w}',
      nav_mistakes: 'Ошибки',
      mk_eyebrow: 'ошибки',
      mk_title: 'Тетрадь ошибок',
      mk_note: 'Сюда попадают задачи, решённые после подсказок или нерешённые. Через 1 день и через 3 дня после ошибки они вернутся сюда.',
      mk_back: 'Повторить',
      mk_offer: 'Повтори — теперь без подсказок?',
      mk_open: 'Решить снова',
      mk_empty: 'Тетрадь пуста. Задачи с ошибками попадут сюда сами.',
      mk_none_due: 'Сегодня повторять нечего. Задачи вернутся в свой день.',
      mk_count: 'В тетради задач: {n}.',
      mk_added: 'Задача записана в тетрадь ошибок: вернёмся к ней завтра.',
      mk_next: 'Решено без подсказок. Вернёмся к этой задаче ещё раз через пару дней.',
      mk_done: 'Решено без подсказок. Задача ушла из тетради ошибок.',
      ms_done: 'Освоено',
      ms_next: 'можно идти дальше',
      ms_run: 'Серия по теме: {n} из 3',
      ms_note: 'Кружок закрашивается, когда задача темы решена с первой или второй попытки. Три подряд — тема освоена.',
      ms_win: 'Кружок по теме закрашен: {n} из 3.',
      ms_just: 'Тема освоена. Можно идти дальше.',
      ms_just_next: 'Тема освоена. Можно идти дальше: {topic}.',
      ms_restart: 'Серия по теме начинается заново — следующая задача её продолжит.',
      goal_toggle: 'Цель на сегодня: 3 задачи',
      goal_line: 'Сегодня: {n} из {total} задач',
      footer: 'Жол · тренажёр по учебным пакетам · работает без интернета',
      nav_back: '← К репетитору',
    },
    kk: {
      skip: 'Мазмұнға өту',
      nav_aria: 'Жаттықтырғыш бөлімдері',
      nav_task: 'Есеп',
      nav_progress: 'Жетістіктер',
      nav_report: 'Қорытынды',
      lang_aria: 'Есептер мен интерфейс тілі',
      eyebrow: 'оқушыға',
      title: 'Жаттықтырғыш',
      sub: 'Оқу жинағының есептерін шығар. Репетитор жауапты айтпайды: қатенің қайда екенін көрсетіп, кеңестерді біртіндеп береді. Жетістіктерің осы браузерде сақталады.',
      setup_eyebrow: 'баптау',
      setup_title: 'Не шығарамыз?',
      f_course: 'Оқу жинағы',
      f_topic: 'Тақырып',
      f_student: 'Оқушының аты',
      ph_student: 'Мысалы, Айгерім',
      all_topics: 'Барлық тақырыптар',
      task_eyebrow: 'есеп',
      task_count: '{n} / {total}',
      f_answer: 'Сенің жауабың',
      ph_answer: 'Сенің жауабың',
      check: 'Тексеру',
      checking: 'Тексеріп жатырмын…',
      ok: 'Дұрыс',
      wrong: 'Әзірге дұрыс емес',
      next_hint: 'Келесі кеңес',
      retry: 'Қайта шығару',
      next_task: 'Келесі есеп',
      skip_task: 'Есепті өткізіп жіберу',
      no_tasks: 'Бұл тақырыпта таңдалған тілде есеп жоқ.',
      progress_eyebrow: 'жетістіктер',
      progress_title: 'Тақырыптар бойынша жетістіктер',
      by_topics: 'Тақырыптар бойынша',
      progress_total: '{total} есептің ішінен {solved} шығарылды, бірден — {first}.',
      progress_none: 'Әзірге бірде-бір есеп шығарылған жоқ. Кез келген тақырыптан баста.',
      reset: 'Осы жинақ бойынша жетістіктерді тазалау',
      reset_confirm: 'Осы браузердегі осы жинақ бойынша жетістіктер өшірілсін бе?',
      report_eyebrow: 'мұғалімге',
      report_title: 'Мұғалімге арналған қорытынды',
      report_note: 'Әр есеп бойынша бірінші талпыныс жазылған CSV файл. Мұғалім оны мұғалім кабинетінде ашады: «CSV файлын ашу». Файлда дұрыс жауаптар жоқ: мұғалім кабинеті оларды серверден есеп нөмірі бойынша алады.',
      export: 'Мұғалімге арналған қорытынды (CSV)',
      open_teacher: 'Мұғалім кабинеті',
      exported: 'Қорытынды сақталды: {name}.',
      export_empty: 'Алдымен кемінде бір есеп шығар.',
      need_answer: 'Жауабыңды жаз.',
      need_number: 'Жауабыңды санмен жаз.',
      no_courses: 'Оқу жинақтары табылмады. Мұғалімге айт.',
      offline: 'Репетитор сервері қолжетімсіз. Сервисті іске қосып, бетті жаңарт.',
      failed: 'Болмады: {msg}',
      tasks_count: '{n} есеп',
      nav_mistakes: 'Қателер',
      mk_eyebrow: 'қателер',
      mk_title: 'Қате дәптері',
      mk_note: 'Мұнда кеңестерден кейін шығарылған немесе шығарылмаған есептер жиналады. Қатеден 1 күн және 3 күн өткен соң олар осында қайта оралады.',
      mk_back: 'Қайталау',
      mk_offer: 'Қайтала — енді кеңессіз шығара аласың ба?',
      mk_open: 'Қайта шығару',
      mk_empty: 'Дәптер бос. Қатесі бар есептер мұнда өздігінен түседі.',
      mk_none_due: 'Бүгін қайталайтын есеп жоқ. Есептер өз күнінде қайта оралады.',
      mk_count: 'Дәптердегі есептер саны: {n}.',
      mk_added: 'Есеп қате дәптеріне жазылды: ертең оған қайта ораламыз.',
      mk_next: 'Есеп кеңессіз шығарылды. Бұл есепке бірнеше күннен кейін тағы бір рет ораламыз.',
      mk_done: 'Есеп кеңессіз шығарылды. Ол қате дәптерінен шықты.',
      ms_done: 'Меңгерілді',
      ms_next: 'әрі қарай жүруге болады',
      ms_run: 'Тақырып бойынша серия: {n} / 3',
      ms_note: 'Тақырыптың есебі бірінші немесе екінші талпыныстан шықса, дөңгелек боялады. Қатарынан үшеуі — тақырып меңгерілді.',
      ms_win: 'Тақырып бойынша дөңгелек боялды: {n} / 3.',
      ms_just: 'Тақырып меңгерілді. Әрі қарай жүруге болады.',
      ms_just_next: 'Тақырып меңгерілді. Әрі қарай жүруге болады: {topic}.',
      ms_restart: 'Тақырып бойынша серия қайта басталады — келесі есеп оны жалғастырады.',
      goal_toggle: 'Бүгінгі мақсат: 3 есеп',
      goal_line: 'Бүгін: {n} / {total} есеп',
      footer: 'Жол · оқу жинақтары бойынша жаттықтырғыш · интернетсіз жұмыс істейді',
      nav_back: '← Репетиторға',
    },
  };

  const KEY = 'zhol.practice.v1';
  // Язык интерфейса — общий для всех страниц «Жол» (tutor.ui, как на главной; по умолчанию — казахский).
  // Язык из прежних настроек тренажёра — запасной.
  const UI_KEY = 'tutor.ui';
  function uiLang(old) {
    let v = null;
    try { v = JSON.parse(localStorage.getItem(UI_KEY)); } catch (e) { v = null; }
    if (v !== 'ru' && v !== 'kk') v = old;
    return v === 'ru' ? 'ru' : 'kk';
  }
  // Ответ — число: как на главной (web/app.js, hasDigit), без цифры не отправляем.
  const hasDigit = (s) => /[0-9₀-₉]/.test(String(s));
  function answerError(text) {
    const box = document.getElementById('answer-err');
    if (box) box.textContent = text;
    const inp = document.getElementById('answer');
    if (text) inp.setAttribute('aria-invalid', 'true');
    else inp.removeAttribute('aria-invalid');
  }
  // Имя ученика — из профиля главной (tutor.profile, web/app.js). Своё имя в тренажёре сохраняется,
  // пока на главной не вошёл другой ученик: тогда берём новое имя из профиля.
  function profileName() {
    try {
      const p = JSON.parse(localStorage.getItem('tutor.profile'));
      return p && typeof p.name === 'string' ? p.name.trim().slice(0, 100) : '';
    } catch (e) {
      return '';
    }
  }
  const $ = (id) => document.getElementById(id);
  const saved = load();
  // Всё время страницы — через now(): в проверках подставляют свою дату.
  function now() {
    return Date.now();
  }
  // Тетрадь ошибок — в своём ключе localStorage рядом с KEY; без хранилища — только в памяти.
  const store = {
    getItem: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
    setItem: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* без сохранения */ } },
  };
  const book = window.JolMistakes.create(store, now);
  const M = window.JolMastery;
  const today = () => window.JolMistakes.dayNum(now()); // календарный день — как в тетради ошибок
  const fromProfile = profileName();
  const ownName = typeof saved.student === 'string' ? saved.student : '';
  const state = {
    lang: uiLang(saved.lang),
    student: fromProfile && fromProfile !== saved.fromProfile ? fromProfile : (ownName || fromProfile),
    fromProfile,
    course: saved.course || '',
    topic: saved.topic || '',
    progress: saved.progress && typeof saved.progress === 'object' ? saved.progress : {},
    mastery: M.clean(saved.mastery), // серии «Освоено» по темам: { пакет: { тема: { run, done } } }
    goal: M.goalClean(saved.goal), // цель на сегодня: { on, day, n }, по умолчанию выключена
    attempt: 0, // номер попытки при этом показе задачи
    courses: [],
    tasks: [], // задачи пакета на текущем языке, без верных ответов
    current: null,
    hints: [],
    shown: 0,
    hintsFor: null, // id задачи, к которой открыты подсказки
    busy: false,
    firstTry: true, // первая попытка этого показа задачи: подсказок ещё не было
  };

  // «Насколько ты уверен?» под строкой ответа (web/confid.js, тексты — web/phrases.js).
  // Необязательно; сбрасывается на новой задаче и новой попытке. На сервер не отправляется:
  // в прогрессе этого браузера считаются только уверенные ошибки (sure_wrong).
  const conf = window.JolConf && window.UI ? window.JolConf.widget(state.lang) : null;
  if (conf) $('check').before(conf.node); // в форме ответа: на телефоне — между полем и «Проверить»
  const confText = (key) => ((window.UI || {})[state.lang] || {})[key];

  function load() {
    try {
      return JSON.parse(localStorage.getItem(KEY) || '{}') || {};
    } catch (e) {
      return {};
    }
  }
  function save() {
    try {
      localStorage.setItem(KEY, JSON.stringify({
        lang: state.lang, student: state.student, fromProfile: state.fromProfile, course: state.course,
        topic: state.topic, progress: state.progress, mastery: state.mastery, goal: state.goal,
      }));
    } catch (e) {
      /* хранилище недоступно — работаем без сохранения */
    }
  }
  function t(key, args) {
    let s = (I18N[state.lang] && I18N[state.lang][key]) || I18N.ru[key] || key;
    if (args) for (const k of Object.keys(args)) s = s.split('{' + k + '}').join(String(args[k]));
    return s;
  }
  function status(text, isError) {
    const el = $('status');
    el.textContent = text || '';
    el.classList.toggle('error', !!isError);
  }
  function courseProgress() {
    if (!state.progress[state.course]) state.progress[state.course] = {};
    return state.progress[state.course];
  }
  function courseInfo() {
    return state.courses.find((c) => c.name === state.course) || null;
  }
  // тема на языке страницы: в пакетах темы записаны по-русски, перевод — topics_kk из course.json
  function topicName(topic) {
    if (state.lang !== 'kk') return topic;
    const info = courseInfo();
    return (info && info.topics_kk && info.topics_kk[topic]) || topic;
  }

  async function api(path, body) {
    let res;
    try {
      res = await fetch(path, body === undefined ? {} : {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
    } catch (e) {
      throw new Error(t('offline'));
    }
    if (!res.ok) {
      let msg = res.status + '';
      try {
        const j = await res.json();
        if (j && j.detail) msg = typeof j.detail === 'string' ? j.detail : res.status + '';
      } catch (e) {
        /* не JSON */
      }
      throw new Error(t('failed', { msg }));
    }
    return res;
  }

  // ---------- Язык ----------
  function applyLang() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = t(el.getAttribute('data-i18n'));
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria')));
    });
    document.querySelectorAll('[data-i18n-ph]').forEach((el) => {
      el.setAttribute('placeholder', t(el.getAttribute('data-i18n-ph')));
    });
    document.querySelectorAll('.lang button').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.lang === state.lang));
    });
    document.title = t('title') + ' · Жол';
    if (conf) conf.setLang(state.lang);
    renderCourses();
    renderGoal();
  }

  // ---------- Пакеты и темы ----------
  function renderCourses() {
    const sel = $('course');
    sel.textContent = '';
    for (const c of state.courses) {
      const o = document.createElement('option');
      o.value = c.name;
      const n = (c.tasks_by_language && c.tasks_by_language[state.lang]) || 0;
      o.textContent = (state.lang === 'kk' ? c.title_kk : c.title) + ' · ' + t('tasks_count', { n, w: ruPlural(n, 'задача', 'задачи', 'задач') });
      sel.appendChild(o);
    }
    sel.value = state.course;
  }
  function renderTopics() {
    const sel = $('topic');
    sel.textContent = '';
    const all = document.createElement('option');
    all.value = '';
    all.textContent = t('all_topics');
    sel.appendChild(all);
    const info = courseInfo();
    const present = new Set(state.tasks.map((x) => x.topic));
    for (const topic of (info ? info.topics : [])) {
      if (!present.has(topic)) continue;
      const o = document.createElement('option');
      o.value = topic;
      o.textContent = topicName(topic);
      sel.appendChild(o);
    }
    if (!present.has(state.topic)) state.topic = '';
    sel.value = state.topic;
  }

  async function loadCourses() {
    try {
      const res = await api('/courses');
      state.courses = await res.json();
    } catch (e) {
      status(e.message, true);
      return;
    }
    if (!state.courses.length) {
      status(t('no_courses'), true);
      return;
    }
    if (!courseInfo()) state.course = state.courses[0].name;
    renderCourses();
    await loadTasks();
  }

  async function loadTasks() {
    const q = '?lang=' + encodeURIComponent(state.lang);
    try {
      const res = await api('/courses/' + encodeURIComponent(state.course) + '/tasks' + q);
      state.tasks = await res.json();
      status('');
    } catch (e) {
      state.tasks = [];
      status(e.message, true);
    }
    renderTopics();
    renderProgress();
    nextTask(false);
    save();
  }

  // ---------- Задача ----------
  function pool() {
    return state.topic ? state.tasks.filter((x) => x.topic === state.topic) : state.tasks;
  }
  function nextTask(advance) {
    const list = pool();
    const done = courseProgress();
    let start = 0;
    if (state.current) {
      const i = list.findIndex((x) => x.id === state.current.id);
      if (i >= 0) start = advance ? i + 1 : i;
    }
    let pick = null;
    for (let k = 0; k < list.length && !pick; k++) {
      const cand = list[(start + k) % list.length];
      if (!(done[cand.id] && done[cand.id].solved)) pick = cand;
    }
    if (!pick && list.length) pick = list[start % list.length]; // всё решено — по кругу
    state.current = pick;
    renderTask();
  }
  function renderTask() {
    const x = state.current;
    $('task-box').hidden = !x;
    $('task-empty').hidden = !!x;
    $('feedback').hidden = true;
    announce('');
    state.hintsFor = null;
    state.firstTry = true;
    state.attempt = 0;
    $('ms-msg').hidden = true;
    renderTaskDots();
    $('mk-review').hidden = !(x && book.isDue(book.get(state.course, x.id)));
    syncMain();
    if (!x) {
      $('task-count').textContent = '';
      return;
    }
    const list = pool();
    $('task-count').textContent = t('task_count', { n: list.indexOf(x) + 1, total: list.length });
    $('task-topic').textContent = state.lang === 'kk' ? (x.topic_kk || topicName(x.topic)) : x.topic;
    $('task-text').textContent = x.task;
    $('answer').value = '';
    $('answer').disabled = false;
    $('check').disabled = false;
    if (conf) { conf.reset(); conf.disable(false); }
  }

  async function check(ev) {
    ev.preventDefault();
    const x = state.current;
    const value = $('answer').value.trim();
    if (!x || state.busy) return;
    if (!value || !hasDigit(value)) {
      answerError(t(value ? 'need_number' : 'need_answer'));
      $('answer').focus();
      return;
    }
    answerError('');
    const sure = conf ? conf.value : null; // выбор этой попытки
    state.busy = true;
    $('check').disabled = true;
    $('check').textContent = t('checking');
    status('');
    let data;
    try {
      const res = await api('/courses/' + encodeURIComponent(state.course) + '/answer',
        { id: x.id, student_answer: value, student: state.student });
      data = await res.json();
    } catch (e) {
      status(e.message, true);
      return;
    } finally {
      state.busy = false;
      $('check').disabled = false;
      $('check').textContent = t('check');
    }
    // серия темы считается по прогрессу до этой попытки — поэтому раньше record()
    state.attempt += 1;
    const ms = M.hit(state.mastery, state.course, x.topic, courseProgress(), state.attempt, !!data.correct);
    if (data.correct) M.goalHit(state.goal, today());
    record(x, value, data.correct, sure);
    showFeedback(data);
    noteMistake(x, !!data.correct);
    noteMastery(ms);
    renderGoal();
    announce(feedbackText());
  }

  /* Диктор: вердикт и новые подсказки озвучиваются через постоянную скрытую область role=status
     (#fb-live). Блок #feedback появляется вместе с текстом — такое появление диктор может пропустить. */
  let liveTimer = 0;
  function announce(text) {
    const el = $('fb-live');
    clearTimeout(liveTimer);
    el.textContent = '';
    // текст — чуть позже очистки: та же фраза второй раз подряд тоже прозвучит
    if (text) liveTimer = setTimeout(() => { el.textContent = text; }, 50);
  }
  const sentence = (s) => (/[.!?…:]$/.test(s) ? s : s + '.');
  function feedbackText() {
    const parts = [$('verdict').textContent];
    for (const id of ['mk-msg', 'ms-msg', 'diagnosis']) {
      if (!$(id).hidden && $(id).textContent) parts.push($(id).textContent);
    }
    $('hints').querySelectorAll('li').forEach((li) => parts.push(li.textContent));
    if (!$('check-q').hidden) parts.push($('check-q').textContent);
    return parts.filter(Boolean).map(sentence).join(' ');
  }

  // ---------- «Освоено» по теме и цель на сегодня ----------
  function topicOrder() {
    const info = courseInfo();
    const present = new Set(state.tasks.map((x) => x.topic));
    return (info ? info.topics : []).filter((k) => present.has(k));
  }
  function topicState(topic) {
    return M.topicState(state.mastery, state.course, topic, courseProgress());
  }
  // три кружка; закрашены — по текущей серии
  function dots(run, cls) {
    const box = document.createElement('span');
    box.className = 'ms-dots' + (cls ? ' ' + cls : '');
    box.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < M.NEED; i++) {
      const d = document.createElement('span');
      d.className = 'ms-dot' + (i < run ? ' on' : '');
      box.appendChild(d);
    }
    return box;
  }
  function renderTaskDots() {
    const box = $('task-ms');
    box.textContent = '';
    const x = state.current;
    box.hidden = !x;
    if (!x) return;
    const s = topicState(x.topic);
    box.appendChild(dots(s.run));
    if (s.done) {
      const chip = document.createElement('span');
      chip.className = 'ms-chip';
      chip.textContent = t('ms_done');
      box.appendChild(chip);
    }
    box.setAttribute('aria-label', s.done ? t('ms_done') + '. ' + t('ms_run', { n: s.run }) : t('ms_run', { n: s.run }));
  }
  function noteMastery(ms) {
    let text = '';
    if (ms.justDone) {
      const next = M.nextTopic(state.mastery, state.course, topicOrder(), courseProgress());
      text = next ? t('ms_just_next', { topic: topicName(next) }) : t('ms_just');
    } else if (ms.event === 'win' && !ms.done) {
      text = t('ms_win', { n: ms.run });
    } else if (ms.restarted) {
      text = t('ms_restart');
    }
    const el = $('ms-msg');
    el.textContent = text;
    el.hidden = !text;
    renderTaskDots();
  }
  function renderGoal() {
    const on = state.goal.on;
    $('goal-on').checked = on;
    const line = $('goal-line');
    line.hidden = !on;
    line.textContent = on ? t('goal_line', { n: Math.min(M.goalToday(state.goal, today()), M.GOAL), total: M.GOAL }) : '';
  }

  // ---------- Тетрадь ошибок ----------
  // Неверный ответ (дальше — подсказки) записывает задачу в тетрадь. Верно с первой попытки,
  // когда задача пришла на повтор, — шаг интервала вперёд или задача уходит из тетради.
  function noteMistake(x, correct) {
    let key = '';
    if (!correct) {
      book.add(state.course, x);
      key = 'mk_added';
    } else if (state.firstTry) {
      const r = book.passed(state.course, x.id);
      if (r) key = r === 'done' ? 'mk_done' : 'mk_next';
    }
    state.firstTry = false;
    $('mk-review').hidden = true;
    const msg = $('mk-msg');
    msg.textContent = key ? t(key) : '';
    msg.hidden = !key;
    renderMistakes();
  }
  function taskTopic(x) {
    return state.lang === 'kk' ? (x.topic_kk || topicName(x.topic)) : x.topic;
  }
  function renderMistakes() {
    const all = book.list(state.course);
    const byId = new Map(state.tasks.map((x) => [String(x.id), x]));
    // на повтор — задачи этого пакета на языке страницы, чей день настал
    const due = book.due(state.course).map((it) => byId.get(it.id)).filter(Boolean);
    $('mk-count').textContent = all.length ? t('mk_count', { n: all.length }) : t('mk_empty');
    $('mk-due').hidden = !due.length;
    $('mk-none').hidden = !all.length || due.length > 0;
    $('mk-n').textContent = due.length ? '· ' + due.length : '';
    const list = $('mk-list');
    list.textContent = '';
    for (const x of due) {
      const li = document.createElement('li');
      const body = document.createElement('div');
      body.className = 'mk-body';
      const topic = document.createElement('span');
      topic.className = 'subj';
      topic.textContent = taskTopic(x);
      const text = document.createElement('p');
      text.className = 'mk-task';
      text.textContent = x.task;
      body.append(topic, text);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'mk-open';
      btn.textContent = t('mk_open');
      btn.setAttribute('aria-label', t('mk_open') + ': ' + taskTopic(x));
      btn.addEventListener('click', () => openReview(x));
      li.append(body, btn);
      list.appendChild(li);
    }
  }
  function openReview(x) {
    if (!pool().includes(x)) {
      state.topic = '';
      $('topic').value = '';
      save();
    }
    state.current = x;
    answerError('');
    renderTask();
    $('task-card').scrollIntoView({ block: 'start' });
    $('answer').focus({ preventScroll: true });
  }

  function record(x, value, correct, level) {
    const p = courseProgress();
    const r = p[x.id] || { topic: x.topic, lang: x.language, tries: 0, first: '', first_ok: false, solved: false };
    if (r.tries === 0) {
      r.first = value;
      r.first_ok = !!correct;
    }
    r.tries += 1;
    r.solved = r.solved || !!correct;
    if (level === 'sure' && !correct) r.sure_wrong = (r.sure_wrong || 0) + 1; // поле необязательное
    p[x.id] = r;
    save();
    renderProgress();
  }

  function showFeedback(data) {
    const fb = $('feedback');
    fb.hidden = false;
    fb.classList.toggle('is-ok', !!data.correct);
    fb.classList.toggle('is-wrong', !data.correct);
    const v = $('verdict');
    v.className = 'chip ' + (data.correct ? 'ok' : 'support');
    v.textContent = data.correct ? t('ok') : t('wrong');
    $('diagnosis').textContent = data.diagnosis || '';
    // повторная попытка той же задачи: сколько подсказок ученик уже открыл, столько и видно
    const x = state.current;
    const keep = x && state.hintsFor === x.id ? state.shown : 0;
    state.hintsFor = x ? x.id : null;
    state.hints = Array.isArray(data.hint_steps) ? data.hint_steps : [];
    state.shown = 0;
    $('hints').textContent = '';
    $('check-q').textContent = data.check_question || '';
    $('check-q').hidden = true;
    do revealHint(); while (state.shown < Math.min(keep, state.hints.length));
    $('retry').hidden = !!data.correct;
    $('answer').disabled = !!data.correct;
    $('check').disabled = !!data.correct;
    if (conf) { conf.reset(); conf.disable(!!data.correct); }
    syncMain();
    (data.correct ? $('next-task') : $('next-hint').hidden ? $('retry') : $('next-hint')).focus();
  }
  /* Одна синяя кнопка: после неверного ответа — «Подсказка» (пока есть), затем «Попробовать ещё раз»;
     «Следующая задача» синяя только после верного ответа. */
  function syncMain() {
    const fb = $('feedback');
    const wrong = !fb.hidden && fb.classList.contains('is-wrong');
    const main = fb.hidden ? $('check')
      : !wrong ? $('next-task')
      : !$('next-hint').hidden ? $('next-hint')
      : !$('retry').hidden ? $('retry') : $('check');
    ['check', 'next-hint', 'retry', 'next-task'].forEach((id) => $(id).classList.toggle('primary', $(id) === main));
    // задача решена — пропускать нечего: остаётся только «Следующая задача»
    $('skip').hidden = !fb.hidden && !wrong;
  }
  function revealHint() {
    if (state.shown < state.hints.length) {
      const li = document.createElement('li');
      li.textContent = state.hints[state.shown];
      $('hints').appendChild(li);
      state.shown += 1;
    }
    const more = state.shown < state.hints.length;
    const hadFocus = document.activeElement === $('next-hint');
    $('next-hint').hidden = !more;
    // проверочный вопрос — после последней подсказки
    $('check-q').hidden = more || !$('check-q').textContent;
    syncMain();
    // кнопка подсказки скрылась вместе с фокусом: фокус — на следующее действие, а не в начало страницы
    if (hadFocus && !more) {
      (!$('retry').hidden ? $('retry') : !$('answer').disabled ? $('answer') : $('next-task')).focus();
    }
  }

  function retry() {
    // разбор и уже открытые подсказки остаются на экране: ученик решает заново, глядя на них
    $('retry').hidden = true;
    syncMain();
    $('answer').disabled = false;
    $('check').disabled = false;
    $('answer').select();
    $('answer').focus();
  }

  // ---------- Прогресс ----------
  function renderProgress() {
    const list = $('progress-list');
    list.textContent = '';
    const p = courseProgress();
    const info = courseInfo();
    const totals = {};
    for (const x of state.tasks) {
      const g = totals[x.topic] || (totals[x.topic] = { total: 0, solved: 0, tried: 0 });
      g.total += 1;
      if (p[x.id]) {
        g.tried += 1;
        if (p[x.id].solved) g.solved += 1;
      }
    }
    const order = (info ? info.topics : []).filter((k) => totals[k]);
    let solved = 0;
    let first = 0;
    for (const x of state.tasks) {
      if (p[x.id] && p[x.id].solved) solved += 1;
      if (p[x.id] && p[x.id].first_ok) first += 1;
    }
    $('progress-total').textContent = Object.keys(p).length
      ? t('progress_total', { solved, total: state.tasks.length, first })
      : t('progress_none');
    // одна спокойная строка — только если были уверенные ошибки
    let sure = 0;
    for (const x of state.tasks) if (p[x.id] && p[x.id].sure_wrong > 0) sure += p[x.id].sure_wrong;
    const line = $('progress-conf');
    if (line) {
      line.hidden = !(sure && confText('confWrong'));
      line.textContent = '';
      if (!line.hidden) {
        const b = document.createElement('b');
        b.textContent = confText('confWrong')(sure);
        const note = document.createElement('span');
        note.className = 'conf-note';
        note.textContent = confText('confWrongNote');
        line.append(b, ' ', note);
      }
    }
    $('progress-n').textContent = order.length ? '· ' + order.length : '';
    const next = M.nextTopic(state.mastery, state.course, order, p);
    for (const topic of order) {
      const g = totals[topic];
      const share = g.total ? g.solved / g.total : 0;
      const li = document.createElement('li');
      const head = document.createElement('div');
      head.className = 'bar-head';
      const name = document.createElement('span');
      name.textContent = topicName(topic);
      const num = document.createElement('span');
      num.textContent = g.solved + ' / ' + g.total;
      head.append(name, num);
      const meter = document.createElement('span');
      meter.className = 'meter' + (g.tried > g.solved ? ' low' : '');
      const fill = document.createElement('span');
      fill.style.width = Math.round(share * 100) + '%';
      meter.appendChild(fill);
      const s = M.topicState(state.mastery, state.course, topic, p);
      const row = document.createElement('div');
      row.className = 'ms-row';
      const sr = document.createElement('span');
      sr.className = 'visually-hidden';
      sr.textContent = t('ms_run', { n: s.run });
      row.append(dots(s.run), sr);
      if (s.done || topic === next) {
        const chip = document.createElement('span');
        chip.className = s.done ? 'ms-chip' : 'ms-chip ms-go';
        chip.textContent = t(s.done ? 'ms_done' : 'ms_next');
        row.appendChild(chip);
      }
      li.classList.toggle('ms-next-topic', topic === next);
      li.append(head, meter, row);
      list.appendChild(li);
    }
    renderMistakes();
    if (state.current) renderTaskDots();
    renderGoal();
  }

  // ---------- Отчёт для учителя ----------
  async function exportCsv() {
    const p = courseProgress();
    const attempts = Object.keys(p).filter((id) => p[id].tries > 0 && p[id].first)
      .map((id) => ({ id, student_answer: p[id].first }));
    if (!attempts.length) {
      status(t('export_empty'), true);
      return;
    }
    try {
      const res = await api('/courses/' + encodeURIComponent(state.course) + '/report',
        { student: state.student, attempts });
      const blob = await res.blob();
      const who = (state.student || 'student').replace(/[^\p{L}\p{N}_-]+/gu, '_');
      const name = 'practice_' + state.course + '_' + who + '.csv';
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = name;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => {
        URL.revokeObjectURL(a.href);
        a.remove();
      }, 0);
      status(t('exported', { name }));
    } catch (e) {
      status(e.message, true);
    }
  }

  // ---------- События ----------
  document.querySelectorAll('.lang button').forEach((b) => b.addEventListener('click', () => {
    if (b.dataset.lang === state.lang) return;
    state.lang = b.dataset.lang;
    try { localStorage.setItem(UI_KEY, JSON.stringify(state.lang)); } catch (e) { /* без сохранения */ }
    answerError('');
    state.current = null;
    applyLang();
    loadTasks();
  }));
  $('course').addEventListener('change', () => {
    state.course = $('course').value;
    state.topic = '';
    state.current = null;
    loadTasks();
  });
  $('topic').addEventListener('change', () => {
    state.topic = $('topic').value;
    state.current = null;
    save();
    nextTask(false);
  });
  $('student').value = state.student;
  $('student').addEventListener('input', () => {
    state.student = $('student').value.trim();
    save();
  });
  $('answer-form').addEventListener('submit', check);
  $('answer').addEventListener('input', () => answerError(''));
  $('next-hint').addEventListener('click', () => {
    const before = state.shown;
    revealHint();
    // диктору — только то, что появилось: новая подсказка и, после последней, проверочный вопрос
    const parts = [state.shown > before ? state.hints[state.shown - 1] : ''];
    if (!$('check-q').hidden) parts.push($('check-q').textContent);
    announce(parts.filter(Boolean).map(sentence).join(' '));
  });
  $('retry').addEventListener('click', retry);
  $('next-task').addEventListener('click', () => {
    nextTask(true);
    $('answer').focus();
  });
  $('skip').addEventListener('click', () => nextTask(true));
  $('reset').addEventListener('click', () => {
    if (!window.confirm(t('reset_confirm'))) return;
    state.progress[state.course] = {};
    state.mastery[state.course] = {};
    book.clear(state.course);
    save();
    renderProgress();
  });
  $('export').addEventListener('click', exportCsv);
  $('goal-on').addEventListener('change', () => {
    state.goal.on = $('goal-on').checked;
    save();
    renderGoal();
  });

  // темы прогресса: на широком экране список открыт, на телефоне свёрнут в одну строку
  if (window.matchMedia && !window.matchMedia('(max-width: 720px)').matches) $('progress-fold').open = true;

  applyLang();
  loadCourses();
})();
