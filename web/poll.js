/* «Вопрос классу» (web/poll.html): учитель вводит вопрос и 2–4 варианта, показывает классу крупно
   и считает поднятые руки кнопками +1 / −1. Без сети: всё в памяти страницы, последний вопрос —
   в localStorage ('zhol.poll.v1'). Пометка «типичная ошибка» ставится при вводе; на экране класса она
   появляется только по кнопке «Показать типичную ошибку» — когда руки посчитаны, чтобы разобрать вариант
   с классом (до голосования она не подсказывает ответ). Числа — только количество рук.
   Язык — общий ключ 'tutor.ui' (как на других страницах «Жол»). */
(function () {
  'use strict';

  var T = {
    ru: {
      skip: 'К содержанию',
      nav_teacher: 'Кабинет учителя',
      lang_aria: 'Язык',
      title: 'Вопрос классу',
      nav_aria: 'Разделы',
      nav_back: '← К репетитору',
      nav_practice: 'Тренажёр',
      sub: 'Задайте вопрос и 2–4 варианта. На экране класса — крупный текст; поднятые руки считайте кнопками +1 и −1.',
      q_label: 'Вопрос',
      q_ph: 'Например: сколько будет 0,5 · 0,2?',
      opts_label: 'Варианты ответа',
      opt_ph: 'Вариант {l}',
      opt_aria: 'Текст варианта {l}',
      typical: 'типичная ошибка',
      typical_aria: 'Вариант {l}: типичная ошибка',
      typical_hint: 'Классу пометка не видна, пока вы не нажмёте «Показать типичную ошибку» на экране класса.',
      remove_opt: 'Убрать',
      remove_aria: 'Убрать вариант {l}',
      add_opt: 'Добавить вариант',
      show: 'Показать классу',
      err_q: 'Напишите вопрос.',
      err_opts: 'Нужно хотя бы два варианта с текстом.',
      reset: 'Сбросить',
      reveal: 'Показать типичную ошибку',
      reveal_off: 'Скрыть типичную ошибку',
      typical_note: 'типичная ошибка — разберите',
      reveal_live: 'Вариант {l} — типичная ошибка: разберите её с классом.',
      reveal_hidden: 'Пометка типичной ошибки скрыта.',
      edit: 'Изменить вопрос',
      plus_aria: 'Плюс одна рука: вариант {l}',
      minus_aria: 'Минус одна рука: вариант {l}',
      hands: 'Рук: {n}',
      total: 'Всего рук: {n}',
      live: 'Вариант {l}: рук {n}',
      reset_done: 'Счёт сброшен.',
      reset_live: 'Счёт сброшен. Вернуть его можно кнопкой «Отменить» в течение 5 секунд.',
      undo: 'Отменить',
      undo_done: 'Счёт возвращён.',
      fs_on: 'На весь экран',
      fs_off: 'Выйти из полного экрана',
      keys: 'Клавиши: 1–4 — плюс одна рука, Shift + 1–4 — минус одна, F — на весь экран, Esc — выйти из полного экрана или изменить вопрос.',
      keys_nofs: 'Клавиши: 1–4 — плюс одна рука, Shift + 1–4 — минус одна, Esc — изменить вопрос.'
    },
    kk: {
      skip: 'Мазмұнға өту',
      nav_teacher: 'Мұғалім кабинеті',
      lang_aria: 'Тіл',
      title: 'Сыныпқа сұрақ',
      nav_aria: 'Бөлімдер',
      nav_back: '← Репетиторға',
      nav_practice: 'Жаттықтырғыш',
      sub: 'Сұрақ пен 2–4 нұсқа жазыңыз. Сынып экранында мәтін ірі болады; көтерілген қолдарды +1 және −1 батырмаларымен санаңыз.',
      q_label: 'Сұрақ',
      q_ph: 'Мысалы: 0,5 · 0,2 неге тең?',
      opts_label: 'Жауап нұсқалары',
      opt_ph: '{l} нұсқасы',
      opt_aria: '{l} нұсқасының мәтіні',
      typical: 'жиі кездесетін қате',
      typical_aria: '{l} нұсқасы: жиі кездесетін қате',
      typical_hint: 'Сынып экранында «Жиі кездесетін қатені көрсету» батырмасын баспайынша, белгі сыныпқа көрінбейді.',
      remove_opt: 'Алып тастау',
      remove_aria: '{l} нұсқасын алып тастау',
      add_opt: 'Нұсқа қосу',
      show: 'Сыныпқа көрсету',
      err_q: 'Сұрақты жазыңыз.',
      err_opts: 'Мәтіні бар кемінде екі нұсқа керек.',
      reset: 'Нөлдеу',
      reveal: 'Жиі кездесетін қатені көрсету',
      reveal_off: 'Жиі кездесетін қатені жасыру',
      typical_note: 'жиі кездесетін қате — талдаңыз',
      reveal_live: '{l} нұсқасы — жиі кездесетін қате: оны сыныппен талдаңыз.',
      reveal_hidden: 'Жиі кездесетін қате белгісі жасырылды.',
      edit: 'Сұрақты өзгерту',
      plus_aria: 'Бір қол қосу: {l} нұсқасы',
      minus_aria: 'Бір қол азайту: {l} нұсқасы',
      hands: 'Қол: {n}',
      total: 'Барлық қол: {n}',
      live: '{l} нұсқасы: {n} қол',
      reset_done: 'Санақ нөлденді.',
      reset_live: 'Санақ нөлденді. Оны 5 секунд ішінде «Болдырмау» батырмасымен қайтаруға болады.',
      undo: 'Болдырмау',
      undo_done: 'Санақ қайтарылды.',
      fs_on: 'Толық экран',
      fs_off: 'Толық экраннан шығу',
      keys: 'Пернелер: 1–4 — бір қол қосу, Shift + 1–4 — бір қол азайту, F — толық экран, Esc — толық экраннан шығу немесе сұрақты өзгерту.',
      keys_nofs: 'Пернелер: 1–4 — бір қол қосу, Shift + 1–4 — бір қол азайту, Esc — сұрақты өзгерту.'
    }
  };
  window.POLL_UI = T;

  var KEY = 'zhol.poll.v1';
  var LANG_KEY = 'tutor.ui';
  var MIN = 2, MAX = 4;
  var LETTERS = { ru: ['А', 'Б', 'В', 'Г'], kk: ['A', 'B', 'C', 'D'] };
  var root = document.documentElement;

  var lang = (function () {
    var v = null;
    try { v = JSON.parse(localStorage.getItem(LANG_KEY)); } catch (e) { v = null; }
    return v === 'ru' ? 'ru' : 'kk';
  })();

  function t(key, vars) {
    var d = T[lang] || T.ru;
    var s = d[key] !== undefined ? d[key] : (T.ru[key] !== undefined ? T.ru[key] : key);
    return String(s).replace(/\{(\w+)\}/g, function (m, k) {
      return vars && vars[k] !== undefined ? String(vars[k]) : m;
    });
  }
  function letter(i) { return LETTERS[lang][i] || String(i + 1); }

  // ---------- состояние ----------
  function blank() {
    return { q: '', opts: [{ text: '', typical: false }, { text: '', typical: false }], counts: [0, 0], shown: false, reveal: false };
  }
  function clean(raw) {
    // всё, что не похоже на сохранённый вопрос, — пустой вопрос
    if (!raw || typeof raw !== 'object' || !Array.isArray(raw.opts)) return blank();
    var opts = raw.opts.slice(0, MAX).map(function (o) {
      return { text: o && typeof o.text === 'string' ? o.text.slice(0, 200) : '', typical: !!(o && o.typical === true) };
    });
    while (opts.length < MIN) opts.push({ text: '', typical: false });
    var counts = opts.map(function (_, i) {
      var n = Array.isArray(raw.counts) ? Number(raw.counts[i]) : 0;
      return isFinite(n) && n > 0 ? Math.min(Math.floor(n), 999) : 0;
    });
    var seen = false;
    opts.forEach(function (o) { if (o.typical) { if (seen) o.typical = false; seen = true; } });
    return { q: typeof raw.q === 'string' ? raw.q.slice(0, 300) : '', opts: opts, counts: counts, shown: raw.shown === true,
      reveal: raw.reveal === true && seen };
  }
  function load() {
    try { return clean(JSON.parse(localStorage.getItem(KEY))); } catch (e) { return blank(); }
  }
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* приватный режим: только в памяти */ }
  }
  var state = load();

  // ---------- элементы ----------
  var $ = function (id) { return document.getElementById(id); };
  var editView = $('editView'), showView = $('showView');
  var form = $('pollForm'), qInput = $('question'), optList = $('optList'), addBtn = $('addOpt'), errBox = $('formError');
  var stageQ = $('stageQ'), stageList = $('stageList'), totalEl = $('total'), live = $('live');

  // ---------- ввод ----------
  function renderEdit() {
    qInput.value = state.q;
    qInput.placeholder = t('q_ph');
    optList.textContent = '';
    state.opts.forEach(function (o, i) {
      var li = document.createElement('li');
      li.className = 'poll-opt';

      var mark = document.createElement('span');
      mark.className = 'poll-letter';
      mark.setAttribute('aria-hidden', 'true');
      mark.textContent = letter(i);

      var inp = document.createElement('input');
      inp.type = 'text';
      inp.className = 'poll-input';
      inp.maxLength = 200;
      inp.value = o.text;
      inp.placeholder = t('opt_ph', { l: letter(i) });
      inp.setAttribute('aria-label', t('opt_aria', { l: letter(i) }));
      inp.addEventListener('input', function () { state.opts[i].text = inp.value; save(); recheckError(); });

      var lab = document.createElement('label');
      lab.className = 'poll-typical';
      var cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = o.typical;
      // у каждой галочки своё имя для чтения с экрана: с буквой варианта, видимая подпись — внутри имени
      cb.setAttribute('aria-label', t('typical_aria', { l: letter(i) }));
      cb.addEventListener('change', function () {
        state.opts.forEach(function (x, j) { x.typical = j === i ? cb.checked : false; });
        save();
        renderEdit();
        var again = optList.querySelectorAll('.poll-typical input')[i];
        if (again) again.focus();
      });
      var span = document.createElement('span');
      span.textContent = t('typical');
      lab.appendChild(cb);
      lab.appendChild(span);

      var rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'poll-btn poll-rm';
      rm.textContent = t('remove_opt');
      rm.setAttribute('aria-label', t('remove_aria', { l: letter(i) }));
      rm.disabled = state.opts.length <= MIN;
      rm.addEventListener('click', function () {
        state.opts.splice(i, 1);
        state.counts.splice(i, 1);
        save();
        renderEdit();
        var inputs = optList.querySelectorAll('input[type=text]');
        inputs[Math.min(i, inputs.length - 1)].focus();
      });

      li.appendChild(mark);
      li.appendChild(inp);
      li.appendChild(lab);
      li.appendChild(rm);
      optList.appendChild(li);
    });
    var hint = document.createElement('li');
    hint.className = 'poll-hint';
    hint.textContent = t('typical_hint');
    optList.appendChild(hint);
    addBtn.disabled = state.opts.length >= MAX;
  }

  // ошибка формы: прячется при вводе, как только её причина исправлена
  var errKey = '';
  function showError(key) {
    errKey = key;
    errBox.hidden = false;
    errBox.textContent = t(key);
    if (key === 'err_q') qInput.setAttribute('aria-invalid', 'true');
  }
  function clearError() {
    errKey = '';
    errBox.hidden = true;
    errBox.textContent = '';
    qInput.removeAttribute('aria-invalid');
  }
  function filled() { return state.opts.filter(function (o) { return o.text.trim(); }).length; }
  function recheckError() {
    if ((errKey === 'err_q' && qInput.value.trim()) || (errKey === 'err_opts' && filled() >= MIN)) clearError();
  }

  qInput.addEventListener('input', function () { state.q = qInput.value; save(); recheckError(); });
  addBtn.addEventListener('click', function () {
    if (state.opts.length >= MAX) return;
    state.opts.push({ text: '', typical: false });
    state.counts.push(0);
    save();
    renderEdit();
    var inputs = optList.querySelectorAll('input[type=text]');
    inputs[inputs.length - 1].focus();
  });

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    state.q = qInput.value.trim();
    // пустые варианты не показываем; счёт сохраняется у оставшихся
    var keep = [];
    state.opts.forEach(function (o, i) {
      o.text = o.text.trim();
      if (o.text) keep.push({ o: o, n: state.counts[i] || 0 });
    });
    var err = !state.q ? 'err_q' : (keep.length < MIN ? 'err_opts' : '');
    if (err) {
      showError(err);
      (err === 'err_q' ? qInput : optList.querySelector('input[type=text]')).focus();
      return;
    }
    clearError();
    state.opts = keep.map(function (k) { return k.o; });
    state.counts = keep.map(function (k) { return k.n; });
    state.shown = true;
    state.reveal = false;  // новый показ — пометка снова скрыта до подсчёта
    save();
    show();
  });

  // ---------- экран класса ----------
  function renderStage() {
    stageQ.textContent = state.q;
    stageList.textContent = '';
    state.opts.forEach(function (o, i) {
      var li = document.createElement('li');
      li.className = 'poll-row';
      li.innerHTML =
        '<div class="poll-row-head"><span class="poll-letter" aria-hidden="true"></span>' +
        '<div class="poll-row-what"><span class="poll-row-text"></span><span class="poll-row-note" hidden></span></div></div>' +
        '<div class="poll-bar-wrap"><div class="poll-track" aria-hidden="true"><div class="poll-bar"></div></div>' +
        '<span class="poll-count"></span></div>' +
        '<div class="poll-step"><button type="button" class="poll-btn poll-minus">−1</button>' +
        '<button type="button" class="poll-btn poll-plus">+1</button></div>';
      li.querySelector('.poll-letter').textContent = letter(i);
      li.querySelector('.poll-row-text').textContent = o.text;
      li.querySelector('.poll-minus').setAttribute('aria-label', t('minus_aria', { l: letter(i) }));
      li.querySelector('.poll-plus').setAttribute('aria-label', t('plus_aria', { l: letter(i) }));
      li.querySelector('.poll-minus').addEventListener('click', function () { bump(i, -1); });
      li.querySelector('.poll-plus').addEventListener('click', function () { bump(i, 1); });
      stageList.appendChild(li);
    });
    paintBars();
    paintTypical();
  }

  // типичная ошибка на экране класса: рамка, полоса и подпись у помеченного варианта — только по кнопке
  function typicalIndex() {
    for (var i = 0; i < state.opts.length; i++) if (state.opts[i].typical) return i;
    return -1;
  }
  function paintTypical() {
    var ti = typicalIndex();
    if (ti < 0) state.reveal = false;
    Array.prototype.forEach.call(stageList.children, function (li, i) {
      var on = state.reveal && i === ti;
      li.classList.toggle('poll-row-typical', on);
      var note = li.querySelector('.poll-row-note');
      note.hidden = !on;
      note.textContent = on ? t('typical_note') : '';
    });
    revealBtn.hidden = ti < 0;
    revealBtn.textContent = t(state.reveal ? 'reveal_off' : 'reveal');
  }

  function paintBars() {
    var max = Math.max.apply(null, state.counts.concat([1]));
    var total = 0;
    Array.prototype.forEach.call(stageList.children, function (li, i) {
      var n = state.counts[i] || 0;
      total += n;
      li.querySelector('.poll-bar').style.setProperty('--share', String(n / max));
      li.dataset.count = String(n);
      var c = li.querySelector('.poll-count');
      c.textContent = String(n);
      c.setAttribute('aria-label', t('hands', { n: n }));
      li.querySelector('.poll-minus').disabled = n === 0;
    });
    totalEl.textContent = t('total', { n: total });
  }

  function bump(i, d) {
    if (i < 0 || i >= state.counts.length) return;
    var n = Math.max(0, Math.min(999, (state.counts[i] || 0) + d));
    if (n === state.counts[i]) return;
    dropUndo();  // счёт пошёл заново — прежний уже не вернуть
    state.counts[i] = n;
    save();
    paintBars();
    live.textContent = t('live', { l: letter(i), n: n });
  }

  function show() {
    editView.hidden = true;
    showView.hidden = false;
    root.classList.add('poll-stage-on');
    renderStage();
    var first = stageList.querySelector('.poll-plus');
    if (first) first.focus();
  }
  function edit() {
    dropUndo();
    exitFs();
    state.shown = false;
    save();
    showView.hidden = true;
    editView.hidden = false;
    root.classList.remove('poll-stage-on');
    renderEdit();
    qInput.focus();
  }

  var revealBtn = $('revealBtn');
  revealBtn.addEventListener('click', function () {
    var ti = typicalIndex();
    if (ti < 0) return;
    state.reveal = !state.reveal;
    save();
    paintTypical();
    live.textContent = state.reveal ? t('reveal_live', { l: letter(ti) }) : t('reveal_hidden');
  });

  // ---------- сброс с отменой: 5 секунд счёт можно вернуть ----------
  var UNDO_MS = 5000;
  var resetBtn = $('resetBtn'), undoBar = $('undoBar'), undoBtn = $('undoBtn');
  var undo = null;  // { counts, reveal, timer }: пока плашка видна, сброс можно отменить
  function dropUndo() {
    if (!undo) return;
    clearTimeout(undo.timer);
    undo = null;
    var hadFocus = document.activeElement === undoBtn;
    undoBar.hidden = true;
    if (hadFocus) resetBtn.focus();
  }
  resetBtn.addEventListener('click', function () {
    var total = state.counts.reduce(function (a, n) { return a + n; }, 0);
    if (!total) { live.textContent = t('reset_done'); return; }  // сбрасывать нечего
    dropUndo();
    undo = { counts: state.counts.slice(), reveal: state.reveal, timer: setTimeout(dropUndo, UNDO_MS) };
    state.counts = state.opts.map(function () { return 0; });
    state.reveal = false;  // голосуют заново — пометка снова скрыта
    save();
    paintBars();
    paintTypical();
    $('undoText').textContent = t('reset_done');
    undoBar.hidden = false;
    live.textContent = t('reset_live');
  });
  undoBtn.addEventListener('click', function () {
    if (!undo) return;
    state.counts = undo.counts;
    state.reveal = undo.reveal;
    save();
    paintBars();
    paintTypical();
    dropUndo();
    live.textContent = t('undo_done');
  });
  $('editBtn').addEventListener('click', edit);

  // ---------- полный экран: Fullscreen API браузера (в старом Safari — с приставкой webkit) ----------
  var fsBtn = $('fsBtn');
  var fsOk = !!(document.fullscreenEnabled || document.webkitFullscreenEnabled);
  var fsLeftAt = 0, fsOurExit = false;
  function fsEl() { return document.fullscreenElement || document.webkitFullscreenElement || null; }
  function enterFs() {
    var f = root.requestFullscreen || root.webkitRequestFullscreen;
    var r = f ? f.call(root) : null;
    if (r && r.catch) r.catch(function () { /* браузер отказал: остаётся обычное окно */ });
  }
  function exitFs() {
    var f = document.exitFullscreen || document.webkitExitFullscreen;
    if (!f || !fsEl()) return;
    fsOurExit = true;
    var r = f.call(document);
    if (r && r.catch) r.catch(function () { /* уже вышли */ });
  }
  function syncFs() {
    var on = !!fsEl();
    // вышли не кнопкой и не F, а самим браузером (его Esc) — тот же Esc не должен увести к вводу
    if (!on && root.classList.contains('poll-fs') && !fsOurExit) fsLeftAt = Date.now();
    if (!on) fsOurExit = false;
    root.classList.toggle('poll-fs', on);
    fsBtn.textContent = t(on ? 'fs_off' : 'fs_on');
  }
  fsBtn.hidden = !fsOk;
  fsBtn.addEventListener('click', function () { if (fsEl()) exitFs(); else enterFs(); });
  document.addEventListener('fullscreenchange', syncFs);
  document.addEventListener('webkitfullscreenchange', syncFs);

  // клавиши на экране класса (по коду: любая раскладка): 1–4 — +1, Shift + 1–4 — −1, F — полный экран,
  // Esc — выйти из полного экрана, а если его нет — к вводу
  window.addEventListener('keydown', function (e) {
    if (showView.hidden || e.metaKey || e.ctrlKey || e.altKey) return;
    var m = /^(?:Digit|Numpad)([1-4])$/.exec(e.code || '');
    if (m) {
      e.preventDefault();
      bump(Number(m[1]) - 1, e.shiftKey ? -1 : 1);
    } else if (e.code === 'KeyF' && !e.shiftKey && !e.repeat && fsOk) {
      e.preventDefault();
      if (fsEl()) exitFs(); else enterFs();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      // в полном экране (или браузер только что вышел из него по этому же Esc) — к вводу не уходим
      if (fsEl() || root.classList.contains('poll-fs')) { exitFs(); return; }
      if (Date.now() - fsLeftAt < 500) return;
      edit();
    }
  });

  // ---------- липкая шапка: Tab / Shift+Tab не прячут поле под ней ----------
  // фактическая высота шапки -> --poll-head (из неё poll.css считает scroll-padding-top);
  // шапка не липкая (низкое окно) или скрыта (полный экран) — отступ 0
  var topbar = document.querySelector('.topbar');
  function syncHead() {
    var sticky = topbar.offsetParent !== null && getComputedStyle(topbar).position === 'sticky';
    root.style.setProperty('--poll-head', (sticky ? Math.ceil(topbar.getBoundingClientRect().height) : 0) + 'px');
  }
  if (typeof ResizeObserver === 'function') new ResizeObserver(syncHead).observe(topbar);
  window.addEventListener('resize', syncHead);
  document.addEventListener('fullscreenchange', syncHead);
  syncHead();

  // ---------- язык ----------
  function applyLang() {
    root.lang = lang;
    document.title = t('title') + ' · Жол';
    document.querySelectorAll('[data-i18n]').forEach(function (el) { el.textContent = t(el.getAttribute('data-i18n')); });
    document.querySelectorAll('[data-i18n-aria]').forEach(function (el) { el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))); });
    document.querySelectorAll('.poll-lang button').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.lang === lang)); });
    if (errKey) errBox.textContent = t(errKey);
    if (!undoBar.hidden) $('undoText').textContent = t('reset_done');
    $('keys').textContent = t(fsOk ? 'keys' : 'keys_nofs');
    syncFs();
    if (showView.hidden) renderEdit(); else renderStage();
  }
  document.querySelectorAll('.poll-lang button').forEach(function (b) {
    b.addEventListener('click', function () {
      lang = b.dataset.lang === 'ru' ? 'ru' : 'kk';
      try { localStorage.setItem(LANG_KEY, JSON.stringify(lang)); } catch (e) { /* без сохранения */ }
      applyLang();
    });
  });

  applyLang();
  if (state.shown && state.q && state.opts.filter(function (o) { return o.text.trim(); }).length >= MIN) {
    editView.hidden = true;
    showView.hidden = false;
    root.classList.add('poll-stage-on');
    renderStage();
  }
})();
