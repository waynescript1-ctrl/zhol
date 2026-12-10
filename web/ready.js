/* «Готовность к показу» (web/ready.html): проверки из браузера перед показом «Жол».
   Только запросы к этому же серверу (GET /health, GET /demo/info, GET /demo/samples,
   POST /demo/tutor) и локальные API браузера (service worker, Cache Storage, Resource Timing).
   Наружу ничего не уходит. Верного ответа браузер не знает: «без верного ответа» здесь —
   в ответе /demo/tutor нет поля correct_answer. Обращение к ведущему — «вы» / «сіз».
   Подписи — обычными словами; адреса, поля и имена кэша — мелкой строкой под пунктом (.ready-tech):
   это имена из кода, они не переводятся. */
(function () {
  'use strict';

  var T = {
    ru: {
      skip: 'К содержанию',
      nav_aria: 'Разделы',
      nav_back: '← К репетитору',
      nav_practice: 'Тренажёр',
      nav_teacher: 'Кабинет учителя',
      lang_aria: 'Язык интерфейса',
      eyebrow: 'ведущему',
      title: 'Готовность к показу',
      sub: 'Откройте эту страницу перед показом: она проверяет сервер, модель, разбор, работу без интернета и тексты. Страница обращается только к этому же серверу и ничего не отправляет наружу.',
      again: 'Проверить ещё раз',
      list_title: 'пункты проверки',
      foot: 'Для технической проверки: страница обращается к /health, /demo/info, /demo/samples и /demo/tutor. Верный ответ в браузер не приходит.',
      sum_wait: 'Проверяем…',
      sum_ok: 'Готово к показу',
      sum_warn: 'Не всё готово · предупреждений: {n}',
      sum_bad: 'Есть проблемы: {n}',
      what_to_do: 'Что сделать:',
      st_ok: 'готово', st_bad: 'проблема', st_wait: 'проверяется', st_warn: 'предупреждение',
      checking: 'проверяется…',
      no_server: 'Сервер не отвечает — пункт не проверен.',
      fix_no_server: 'Сначала запустите сервер (первый пункт).',

      server: 'Сервер отвечает',
      server_ok: 'Ответ за {ms} мс',
      server_bad: 'Сервер не отвечает.',
      server_fix: 'Запустите сервер из папки проекта (make serve) и нажмите «Проверить ещё раз».',

      backend: 'Модель для разбора',
      backend_rule: 'Модель не подключена: ответы по шаблонам. Для показа запустите модель.',
      backend_rule_fix: 'Запустите сервер с моделью: make docker-run (через Docker) или make run-native (без Docker), затем нажмите «Проверить ещё раз».',
      backend_model: 'Модель подключена',
      backend_other: 'Способ разбора: {name}',
      backend_bad: 'Сервер не сообщил, чем он разбирает ответы.',
      backend_fix: 'Проверьте, что запущен сервер этого проекта.',

      samples: 'Пример задачи приходит',
      samples_ok: 'Примеров задач: {n}',
      samples_bad: 'Примеры задач не пришли.',
      samples_fix: 'Перезапустите сервер: примеры задач встроены в него.',

      tutor: 'Разбор приходит, верного ответа в нём нет',
      tutor_ok: 'Пример №{id}: объяснение ошибки, подсказки ({h}) и вопрос для самопроверки; верного ответа нет',
      tutor_missing: 'В разборе не хватает: {f}.',
      part_diagnosis: 'объяснения ошибки',
      part_hints: 'подсказок',
      part_check: 'вопроса для самопроверки',
      tutor_leak: 'Вместе с разбором сервер прислал верный ответ.',
      tutor_bad: 'Разбор не пришёл.',
      tutor_fix: 'Посмотрите журнал сервера. Если работаете с моделью, проверьте, что она запущена.',

      time: 'Время разбора',
      time_ok: '{ms} мс',
      time_warn: '{ms} мс — дольше 10 секунд',
      time_warn_fix: 'Сделайте один-два разбора заранее, чтобы модель прогрелась, и закройте тяжёлые программы.',
      time_bad: 'Нет замера: разбор не пришёл.',

      cache: 'Страницы открываются без интернета',
      cache_ok: 'Страницы сохранены в браузере этого компьютера',
      cache_wait: 'Страницы сохраняются…',
      cache_no_sw: 'Браузер не сохраняет страницы для работы без интернета.',
      cache_no_cache: 'Страницы ещё не сохранены.',
      cache_fix: 'Откройте страницу по адресу localhost (по IP-адресу без https браузер страницы не сохраняет) и обновите её один раз при работающем сервере.',

      dict: 'Тексты на казахском и русском',
      dict_ok: 'Тексты интерфейса загружены: на казахском — {kk}, на русском — {ru}',
      dict_bad: 'Тексты интерфейса не загрузились.',
      dict_fix: 'Обновите страницу; если не помогло — проверьте, что файл web/phrases.js на месте.',

      ext: 'Страница не обращается в интернет',
      ext_ok: 'Все обращения страницы ({n}) — к этому же серверу',
      ext_bad: 'Обращения на другие адреса: {list}',
      ext_fix: 'Уберите эти адреса из страницы: «Жол» работает без интернета.'
    },
    kk: {
      skip: 'Мазмұнға өту',
      nav_aria: 'Бөлімдер',
      nav_back: '← Репетиторға',
      nav_practice: 'Жаттықтырғыш',
      nav_teacher: 'Мұғалім кабинеті',
      lang_aria: 'Интерфейс тілі',
      eyebrow: 'жүргізушіге',
      title: 'Көрсетуге дайындық',
      sub: 'Көрсету алдында осы бетті ашыңыз: ол серверді, модельді, талдауды, интернетсіз жұмысты және мәтіндерді тексереді. Бет тек осы серверге жүгінеді, сыртқа ештеңе жібермейді.',
      again: 'Қайта тексеру',
      list_title: 'тексеру тармақтары',
      foot: 'Техникалық тексеру үшін: бет /health, /demo/info, /demo/samples және /demo/tutor мекенжайларына жүгінеді. Дұрыс жауап браузерге келмейді.',
      sum_wait: 'Тексеріп жатырмыз…',
      sum_ok: 'Көрсетуге дайын',
      sum_warn: 'Толық дайын емес · ескерту: {n}',
      sum_bad: 'Мәселе бар: {n}',
      what_to_do: 'Не істеу керек:',
      st_ok: 'дайын', st_bad: 'мәселе', st_wait: 'тексерілуде', st_warn: 'ескерту',
      checking: 'тексерілуде…',
      no_server: 'Сервер жауап бермейді — тармақ тексерілмеді.',
      fix_no_server: 'Алдымен серверді іске қосыңыз (бірінші тармақ).',

      server: 'Сервер жауап береді',
      server_ok: 'Жауап {ms} мс ішінде келді',
      server_bad: 'Сервер жауап бермейді.',
      server_fix: 'Жоба қалтасында серверді іске қосыңыз (make serve) және «Қайта тексеру» батырмасын басыңыз.',

      backend: 'Талдау моделі',
      backend_rule: 'Модель қосылмаған: жауаптар шаблон бойынша. Көрсету үшін модельді іске қосыңыз.',
      backend_rule_fix: 'Серверді модельмен іске қосыңыз: make docker-run (Docker арқылы) немесе make run-native (Docker-сіз), содан кейін «Қайта тексеру» батырмасын басыңыз.',
      backend_model: 'Модель қосылған',
      backend_other: 'Талдау тәсілі: {name}',
      backend_bad: 'Сервер жауаптарды немен талдайтынын хабарламады.',
      backend_fix: 'Осы жобаның сервері іске қосылғанын тексеріңіз.',

      samples: 'Есеп мысалы келеді',
      samples_ok: 'Есеп мысалдары: {n}',
      samples_bad: 'Есеп мысалдары келмеді.',
      samples_fix: 'Серверді қайта іске қосыңыз: есеп мысалдары оның ішінде бар.',

      tutor: 'Талдау келеді, онда дұрыс жауап жоқ',
      tutor_ok: '№{id} мысал: қатенің түсіндірмесі, кеңестер ({h}) және өзін-өзі тексеру сұрағы бар; дұрыс жауап жоқ',
      tutor_missing: 'Талдауда мыналар жоқ: {f}.',
      part_diagnosis: 'қатенің түсіндірмесі',
      part_hints: 'кеңестер',
      part_check: 'өзін-өзі тексеру сұрағы',
      tutor_leak: 'Сервер талдаумен бірге дұрыс жауапты да жіберді.',
      tutor_bad: 'Талдау келмеді.',
      tutor_fix: 'Сервер журналын қараңыз. Модельмен жұмыс істесеңіз, оның іске қосылғанын тексеріңіз.',

      time: 'Талдау уақыты',
      time_ok: '{ms} мс',
      time_warn: '{ms} мс — 10 секундтан ұзақ',
      time_warn_fix: 'Модель толық жүктелуі үшін алдын ала бір-екі талдау жасаңыз және ауыр бағдарламаларды жабыңыз.',
      time_bad: 'Өлшем жоқ: талдау келмеді.',

      cache: 'Беттер интернетсіз ашылады',
      cache_ok: 'Беттер осы компьютердің браузерінде сақталған',
      cache_wait: 'Беттер сақталып жатыр…',
      cache_no_sw: 'Браузер интернетсіз жұмыс үшін беттерді сақтамайды.',
      cache_no_cache: 'Беттер әлі сақталмаған.',
      cache_fix: 'Бетті localhost мекенжайы арқылы ашыңыз (https-сіз IP мекенжайы арқылы браузер беттерді сақтамайды) және сервер жұмыс істеп тұрғанда бір рет жаңартыңыз.',

      dict: 'Қазақша және орысша мәтіндер',
      dict_ok: 'Интерфейс мәтіндері жүктелді: қазақша — {kk}, орысша — {ru}',
      dict_bad: 'Интерфейс мәтіндері жүктелмеді.',
      dict_fix: 'Бетті жаңартыңыз; көмектеспесе, web/phrases.js файлы орнында екенін тексеріңіз.',

      ext: 'Бет интернетке жүгінбейді',
      ext_ok: 'Беттің барлық сұраулары ({n}) — осы серверге',
      ext_bad: 'Басқа мекенжайларға сұраулар: {list}',
      ext_fix: 'Бұл мекенжайларды беттен алып тастаңыз: «Жол» интернетсіз жұмыс істейді.'
    }
  };
  window.READY_UI = T;

  var ORDER = ['server', 'backend', 'samples', 'tutor', 'time', 'cache', 'dict', 'ext'];
  var SLOW_MS = 10000;
  var CACHE_PREFIX = 'zhol-static-';
  var root = document.documentElement;
  var lang = (function () {
    var v = null;
    try { v = JSON.parse(localStorage.getItem('tutor.ui')); } catch (e) { v = null; }
    return v === 'ru' ? 'ru' : 'kk';
  })();
  // state[id] = { s: 'wait'|'ok'|'warn'|'bad', key, vars, fix }
  var state = {};
  var run = 0;

  function fmt(s, vars) {
    return String(s).replace(/\{(\w+)\}/g, function (m, k) {
      return vars && vars[k] !== undefined ? String(vars[k]) : m;
    });
  }
  function t(key, vars) {
    var d = T[lang] || T.ru;
    return fmt(d[key] !== undefined ? d[key] : (T.ru[key] !== undefined ? T.ru[key] : key), vars);
  }
  function msText(ms) {
    // kk-KZ в Chromium разделяет тысячи запятой («8,491» читается как 8,5) — группы пробелом для обоих языков
    return Math.round(ms).toLocaleString('ru-RU').replace(/ /g, ' ');
  }

  // ---------- разметка списка ----------
  var list = document.getElementById('list');
  var rows = {};
  ORDER.forEach(function (id) {
    var li = document.createElement('li');
    li.className = 'ready-item';
    li.dataset.check = id;
    li.innerHTML = '<span class="ready-mark" aria-hidden="true"></span>' +
      '<div class="ready-body"><span class="ready-label"></span><span class="sr-status"></span>' +
      '<span class="ready-detail"></span><span class="ready-tech" hidden></span><p class="ready-fix" hidden></p></div>';
    list.appendChild(li);
    rows[id] = li;
    state[id] = { s: 'wait' };
  });

  // tech — техническая подробность (адрес, поле, имя кэша) для мелкой строки под пунктом
  function set(id, s, key, vars, fix, tech) {
    state[id] = { s: s, key: key, vars: vars, fix: fix, tech: tech || '' };
    paint(id);
    summary();
  }

  function paint(id) {
    var li = rows[id], st = state[id];
    li.dataset.state = st.s;
    li.querySelector('.ready-label').textContent = t(id);
    li.querySelector('.sr-status').textContent = ' — ' + t('st_' + st.s) + '. ';
    var vars = st.vars;
    // названия частей разбора — на текущем языке (язык можно переключить после проверки)
    if (vars && vars.parts) vars = { f: vars.parts.map(function (k) { return t(k); }).join(', ') };
    var detail = st.key ? t(st.key, vars) : t('checking');
    li.querySelector('.ready-detail').textContent = detail;
    var tech = li.querySelector('.ready-tech');
    tech.hidden = !st.tech;
    tech.textContent = st.tech || '';
    var fix = li.querySelector('.ready-fix');
    if (st.fix && (st.s === 'bad' || st.s === 'warn')) {
      fix.hidden = false;
      fix.textContent = '';
      var b = document.createElement('b');
      b.textContent = t('what_to_do') + ' ';
      fix.appendChild(b);
      // команды («make serve») — целиком, без переноса посреди слова
      var txt = t(st.fix), re = /make [\w-]+/g, last = 0, m;
      while ((m = re.exec(txt))) {
        fix.appendChild(document.createTextNode(txt.slice(last, m.index)));
        var code = document.createElement('code');
        code.className = 'ready-cmd';
        code.textContent = m[0];
        fix.appendChild(code);
        last = re.lastIndex;
      }
      fix.appendChild(document.createTextNode(txt.slice(last)));
    } else {
      fix.hidden = true;
    }
  }

  function summary() {
    var bad = 0, warn = 0, wait = 0;
    ORDER.forEach(function (id) {
      var s = state[id].s;
      if (s === 'bad') bad++; else if (s === 'warn') warn++; else if (s === 'wait') wait++;
    });
    var box = document.getElementById('summary'), text;
    if (bad) { box.dataset.state = 'bad'; text = t('sum_bad', { n: bad }); }
    else if (wait) { box.dataset.state = 'wait'; text = t('sum_wait'); }
    else if (warn) { box.dataset.state = 'warn'; text = t('sum_warn', { n: warn }); }
    else { box.dataset.state = 'ok'; text = t('sum_ok'); }
    document.getElementById('summaryText').textContent = text;
  }

  function applyLang() {
    root.lang = lang;
    document.title = t('title') + ' · Жол';
    document.querySelectorAll('[data-i18n]').forEach(function (el) { el.textContent = t(el.getAttribute('data-i18n')); });
    document.querySelectorAll('[data-i18n-aria]').forEach(function (el) { el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))); });
    document.querySelectorAll('.lang button').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.lang === lang)); });
    ORDER.forEach(paint);
    summary();
  }
  document.querySelectorAll('.lang button').forEach(function (b) {
    b.addEventListener('click', function () {
      lang = b.dataset.lang === 'ru' ? 'ru' : 'kk';
      try { localStorage.setItem('tutor.ui', JSON.stringify(lang)); } catch (e) { /* без сохранения */ }
      applyLang();
    });
  });

  // ---------- запросы к этому же серверу ----------
  function request(path, opts, timeoutMs) {
    var ctl = typeof AbortController === 'function' ? new AbortController() : null;
    var timer = ctl ? setTimeout(function () { ctl.abort(); }, timeoutMs) : 0;
    var o = { cache: 'no-store', headers: { 'Accept': 'application/json' } };
    if (opts && opts.body) {
      o.method = 'POST';
      o.headers['Content-Type'] = 'application/json';
      o.body = JSON.stringify(opts.body);
    }
    if (ctl) o.signal = ctl.signal;
    var t0 = performance.now();
    return fetch(path, o).then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json().then(function (data) { return { data: data, ms: performance.now() - t0 }; });
    }).finally(function () { clearTimeout(timer); });
  }

  function checkServer(my) {
    return request('/health', null, 5000).then(function (r) {
      if (my !== run) return false;
      var ok = r.data && r.data.status === 'ok';
      set('server', ok ? 'ok' : 'bad', ok ? 'server_ok' : 'server_bad', { ms: msText(r.ms) }, ok ? null : 'server_fix', 'GET /health');
      return ok;
    }).catch(function () {
      if (my === run) set('server', 'bad', 'server_bad', null, 'server_fix', 'GET /health');
      return false;
    });
  }

  function checkBackend(my) {
    return request('/demo/info', null, 5000).then(function (r) {
      if (my !== run) return;
      var name = r.data && typeof r.data.backend === 'string' ? r.data.backend : '';
      if (!name) { set('backend', 'bad', 'backend_bad', null, 'backend_fix', 'GET /demo/info · TUTOR_BACKEND'); return; }
      var tech = 'GET /demo/info · TUTOR_BACKEND=' + name;
      // без модели разбор идёт по шаблонам: показывать так нельзя — предупреждение, итог не «Готово»
      if (name === 'rule') { set('backend', 'warn', 'backend_rule', null, 'backend_rule_fix', tech); return; }
      // llamacpp — llama-server, hf — transformers; имя способа — в мелкой строке
      var key = name === 'llamacpp' || name === 'hf' ? 'backend_model' : 'backend_other';
      set('backend', 'ok', key, { name: name }, null, tech);
    }).catch(function () {
      if (my === run) set('backend', 'bad', 'backend_bad', null, 'backend_fix', 'GET /demo/info · TUTOR_BACKEND');
    });
  }

  function checkSamplesAndTutor(my) {
    return request('/demo/samples', null, 5000).then(function (r) {
      if (my !== run) return;
      var arr = Array.isArray(r.data) ? r.data.filter(function (x) { return x && x.id && x.task; }) : [];
      if (!arr.length) { throw new Error('no samples'); }
      set('samples', 'ok', 'samples_ok', { n: arr.length }, null, 'GET /demo/samples');
      // пример с ответом ученика: разбор ошибки; запасной — первый пример
      var ex = arr.filter(function (x) { return x.student_answer; })[0] || arr[0];
      return request('/demo/tutor', { body: { sample_id: String(ex.id), student_answer: String(ex.student_answer || '0') } }, 60000)
        .then(function (tr) {
          if (my !== run) return;
          var d = tr.data || {}, missing = [];
          // поле ответа -> его название для учителя (ключ словаря)
          if (typeof d.diagnosis !== 'string' || !d.diagnosis.trim()) missing.push(['diagnosis', 'part_diagnosis']);
          if (!Array.isArray(d.hint_steps) || !d.hint_steps.length) missing.push(['hint_steps', 'part_hints']);
          if (typeof d.check_question !== 'string' || !d.check_question.trim()) missing.push(['check_question', 'part_check']);
          var tech = 'POST /demo/tutor · sample_id=' + ex.id;
          if (Object.prototype.hasOwnProperty.call(d, 'correct_answer')) set('tutor', 'bad', 'tutor_leak', null, 'tutor_fix', tech + ' · correct_answer');
          else if (missing.length) {
            set('tutor', 'bad', 'tutor_missing', { parts: missing.map(function (m) { return m[1]; }) }, 'tutor_fix',
              tech + ' · ' + missing.map(function (m) { return m[0]; }).join(', '));
          }
          else set('tutor', 'ok', 'tutor_ok', { id: ex.id, h: d.hint_steps.length }, null, tech);
          var slow = tr.ms > SLOW_MS;
          set('time', slow ? 'warn' : 'ok', slow ? 'time_warn' : 'time_ok', { ms: msText(tr.ms) }, slow ? 'time_warn_fix' : null);
        }, function () {
          if (my !== run) return;
          set('tutor', 'bad', 'tutor_bad', null, 'tutor_fix', 'POST /demo/tutor');
          set('time', 'bad', 'time_bad', null, 'tutor_fix');
        });
    }).catch(function () {
      if (my !== run) return;
      set('samples', 'bad', 'samples_bad', null, 'samples_fix', 'GET /demo/samples');
      set('tutor', 'bad', 'tutor_bad', null, 'samples_fix');
      set('time', 'bad', 'time_bad', null, 'samples_fix');
    });
  }

  // ---------- офлайн-кэш: service worker и Cache Storage ----------
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function findCache() {
    if (!window.caches) return Promise.resolve('');
    return caches.keys().then(function (keys) {
      return keys.filter(function (k) { return k.indexOf(CACHE_PREFIX) === 0; })[0] || '';
    }).catch(function () { return ''; });
  }
  function checkCache(my) {
    var tech = 'Service Worker · Cache Storage';
    if (!('serviceWorker' in navigator) || !window.isSecureContext) {
      set('cache', 'bad', 'cache_no_sw', null, 'cache_fix', tech);
      return Promise.resolve();
    }
    var tries = 0;
    function step() {
      return navigator.serviceWorker.getRegistration('/web/').then(function (reg) {
        if (my !== run) return;
        var active = reg && reg.active;
        if (!active) {
          if (tries++ < 20) {
            set('cache', 'wait', reg ? 'cache_wait' : null, null, null, tech);
            return wait(500).then(step);
          }
          set('cache', 'bad', 'cache_no_sw', null, 'cache_fix', tech);
          return;
        }
        return findCache().then(function (name) {
          if (my !== run) return;
          if (name) set('cache', 'ok', 'cache_ok', null, null, 'Service Worker · ' + name);
          else set('cache', 'bad', 'cache_no_cache', null, 'cache_fix', tech + ' · ' + CACHE_PREFIX + '*');
        });
      }).catch(function () {
        if (my === run) set('cache', 'bad', 'cache_no_sw', null, 'cache_fix', tech);
      });
    }
    return step();
  }

  // ---------- словари интерфейса (web/phrases.js) ----------
  function checkDict() {
    var ui = window.UI;
    var kk = ui && ui.kk ? Object.keys(ui.kk).length : 0;
    var ru = ui && ui.ru ? Object.keys(ui.ru).length : 0;
    if (kk && ru) set('dict', 'ok', 'dict_ok', { kk: kk, ru: ru }, null, 'web/phrases.js');
    else set('dict', 'bad', 'dict_bad', null, 'dict_fix', 'web/phrases.js');
  }

  // ---------- внешние запросы: Resource Timing ----------
  var seen = {};
  function foreign(url) {
    try {
      var u = new URL(url, location.href);
      if (u.protocol === 'data:' || u.protocol === 'blob:') return false;
      return u.origin !== location.origin;
    } catch (e) { return false; }
  }
  function noteEntries(entries) {
    entries.forEach(function (e) { if (e && e.name) seen[e.name] = true; });
  }
  function checkExternal() {
    noteEntries(performance.getEntriesByType('resource'));
    noteEntries(performance.getEntriesByType('navigation'));
    var all = Object.keys(seen), bad = all.filter(foreign);
    if (bad.length) {
      var hosts = bad.map(function (u) { try { return new URL(u).host; } catch (e) { return u; } });
      hosts = hosts.filter(function (h, i) { return hosts.indexOf(h) === i; });
      set('ext', 'bad', 'ext_bad', { list: hosts.join(', ') }, 'ext_fix');
    } else {
      set('ext', 'ok', 'ext_ok', { n: all.length });
    }
  }
  if (typeof PerformanceObserver === 'function') {
    try {
      new PerformanceObserver(function (l) {
        noteEntries(l.getEntries());
        if (state.ext.s !== 'wait') checkExternal();
      }).observe({ type: 'resource', buffered: true });
    } catch (e) { /* старый браузер: хватит getEntriesByType */ }
  }

  // ---------- запуск ----------
  var btn = document.getElementById('again');
  function runAll() {
    var my = ++run;
    ORDER.forEach(function (id) { state[id] = { s: 'wait' }; paint(id); });
    summary();
    btn.disabled = true;
    checkDict();
    var server = checkServer(my).then(function (up) {
      if (my !== run) return;
      if (!up) {
        // сервер молчит: остальные запросы к нему не шлём
        ['backend', 'samples', 'tutor', 'time'].forEach(function (id) { set(id, 'bad', 'no_server', null, 'fix_no_server'); });
        return;
      }
      return Promise.all([checkBackend(my), checkSamplesAndTutor(my)]);
    });
    Promise.all([server, checkCache(my)]).then(function () {
      if (my !== run) return;
      checkExternal();
      btn.disabled = false;
    });
  }
  btn.addEventListener('click', runAll);

  applyLang();
  if (document.readyState === 'complete') runAll();
  else window.addEventListener('load', runAll);
})();
