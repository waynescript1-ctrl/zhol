/* Кабинет учителя: загрузка CSV класса, POST /class/check, сводка, ученики, рейтинг,
   частые ошибки, разборы репетитора, отчёт CSV и печать. Без библиотек и без сети. */
(function () {
  'use strict';

  // Все строки интерфейса. Ключи в ru и kk совпадают (это проверяет тест).
  const I18N = {
    ru: {
      skip: 'К содержанию',
      nav_aria: 'Разделы кабинета',
      nav_summary: 'Сводка',
      nav_g_report: 'Отчёт',
      nav_g_data: 'Данные',
      nav_load: 'Загрузка',
      nav_offline: 'Жол · офлайн',
      nav_students: 'Ученики',
      nav_rating: 'Рейтинг',
      nav_errors: 'Частые ошибки',
      nav_journal: 'Журнал',
      lang_aria: 'Язык интерфейса',
      eyebrow: 'кабинет учителя',
      title: 'Кабинет учителя',
      sub: 'Загрузите ответы класса в CSV: репетитор разберёт каждую запись и покажет, кому нужна поддержка и какие ошибки встречаются чаще. Всё работает без интернета.',
      upload: 'Загрузить CSV',
      demo: 'Пример класса',
      load_eyebrow: 'загрузка',
      load_title: 'Ответы класса',
      drop_title: 'Перетащите CSV-файл сюда',
      drop_hint: 'или нажмите, чтобы выбрать файл. Нужны колонки <code>task</code>, <code>correct_answer</code>, <code>student_answer</code>; для списка учеников добавьте <code>student</code>. До 200 записей.',
      checking: 'Репетитор проверяет записи…',
      done: 'Готово: проверено {n} из {t}.',
      err_network: 'Сервер не ответил. Проверьте, что «Жол» запущен.',
      err_type: 'Нужен файл в формате CSV.',
      empty: 'Пока нет данных. Загрузите CSV или откройте пример класса.',
      export: 'Скачать отчёт CSV',
      print: 'Печать',
      exporting: 'Готовлю отчёт…',
      sum_eyebrow: 'сводка',
      sum_title: 'Сводка по классу',
      total: 'Всего записей',
      checked: 'Проверено',
      correct: 'Верно',
      share: 'Доля верных',
      skipped: 'Не проверено',
      donut_label: 'Доля верных ответов: {p}',
      donut_small: 'верно',
      by_subject: 'По предметам',
      by_language: 'По языку записи',
      by_topic: 'Темы, где труднее всего',
      of: '{c} из {t}',
      err_eyebrow: 'ошибки',
      errors_title: 'Три частые ошибки',
      errors_note_type: 'Считаются по типу ошибки из файла. Рядом — тема, где она встретилась.',
      errors_note_subject: 'В файле нет типа ошибки, поэтому неверные ответы сгруппированы по предметам.',
      errors_none: 'Неверных ответов нет.',
      times: 'встречается: {n}',
      rating_eyebrow: 'рейтинг',
      rating_title: 'Рейтинг класса',
      rating_note: 'Ученики по доле верных ответов. Это не оценка, а подсказка, кому сейчас уделить время.',
      place: '{n} место',
      support: 'Нужна поддержка',
      ok: 'Справляется',
      students_eyebrow: 'ученики',
      students_title: 'Ученики',
      students_caption: 'Ученики класса: доля верных ответов, состояние и слабые предметы',
      col_student: 'Ученик',
      col_result: 'Верно',
      col_share: 'Доля',
      col_status: 'Состояние',
      col_weak: 'Слабые предметы',
      col_open: 'Записи',
      open: 'Записи',
      open_aria: 'Открыть записи ученика {name}',
      no_weak: 'нет',
      no_name: 'Без имени',
      card_eyebrow: 'ученик',
      student_meta: 'Верно {c} из {t} · {p}',
      hidden_note: 'Верный ответ ученику не показывается: репетитор ведёт к нему вопросами и подсказками.',
      close: 'Закрыть',
      task: 'Задача',
      student_answer: 'Ответ ученика',
      v_ok: 'Верно',
      v_bad: 'Есть ошибка',
      v_skip: 'Не проверено',
      diagnosis: 'что увидел репетитор',
      steps: 'шаги подсказки',
      question: 'проверочный вопрос',
      journal_eyebrow: 'журнал',
      journal_title: 'Журнал действий',
      log_file: 'Загружен файл {name}',
      log_demo: 'Открыт пример класса',
      log_checked: 'Проверено {n} записей, верно {c}',
      log_error: 'Ошибка: {m}',
      log_export: 'Скачан отчёт CSV',
      log_print: 'Отправлено на печать',
      log_student: 'Открыты записи: {name}',
      log_lang: 'Язык интерфейса: русский',
      demo_name: 'пример класса',
      footer: '«Жол» — офлайн-репетитор. Ответы класса проверяются на этом компьютере и никуда не отправляются.',
      s_math: 'математика',
      s_physics: 'физика',
      s_chemistry: 'химия',
      s_informatics: 'информатика',
      l_ru: 'русский',
      l_kk: 'казахский',
      brand_aria: 'Жол — к репетитору',
      back: '← К репетитору',
      nav_lessons: 'Занятия',
      local: 'Занятия на этом компьютере',
      lessons_eyebrow: 'занятия',
      lessons_title: 'Занятия на этом компьютере',
      lessons_local: 'хранится только здесь',
      lessons_note: 'Готовые итоги занятий учеников, которые занимались на этом компьютере по очереди. Модель их заново не проверяет: здесь только счёт задач и их исходов.',
      lessons_students: 'Учеников',
      lessons_sessions: 'Занятий',
      lessons_tasks: 'Разобрано задач',
      lessons_period: 'Период',
      lessons_hard: 'Где класс ошибался чаще',
      lessons_hard_lead: 'Темы, где задачи решены после подсказок или не решены. Число — сколько таких задач.',
      lessons_hard_none: 'Задач, решённых после подсказок или не решённых, нет.',
      lessons_hard_item: '{n} · учеников: {s}',
      lessons_by_student: 'Ученики',
      lessons_col_sessions: 'Занятий',
      lessons_col_tasks: 'Задач',
      lessons_empty: 'На этом компьютере пока нет ни одного занятия.',
      lessons_how: 'Журнал наполняется сам: ученик решает задачи у репетитора, и когда он нажимает «Новое занятие» или меняет имя в профиле, итог его занятия сохраняется на этом компьютере. Занятия без задач не записываются.',
      lessons_open_tutor: 'Открыть репетитора',
      log_lessons: 'Открыты занятия на этом компьютере: {n}',
      lessons_draft: 'занятие идёт',
      lessons_broken: 'Журнал занятий на этом компьютере не удалось прочитать: запись повреждена. Новые занятия запишутся в чистый журнал.',
      lessons_draft_note: 'Занятие, которое ещё идёт, записывается по ходу: незаконченная задача пока считается «прервана».',
      place_shared: 'общее {n} место',
    },
    kk: {
      skip: 'Мазмұнға өту',
      nav_aria: 'Кабинет бөлімдері',
      nav_summary: 'Қорытынды',
      nav_g_report: 'Есеп', // kk: проверить носителем
      nav_g_data: 'Деректер',
      nav_load: 'Жүктеу',
      nav_offline: 'Жол · офлайн',
      nav_students: 'Оқушылар',
      nav_rating: 'Рейтинг',
      nav_errors: 'Жиі қателер',
      nav_journal: 'Журнал',
      lang_aria: 'Интерфейс тілі',
      eyebrow: 'мұғалім кабинеті',
      title: 'Мұғалім кабинеті',
      sub: 'Сыныптың жауаптарын CSV түрінде жүктеңіз: репетитор әр жазбаны талдап, кімге қолдау керек екенін және қандай қателер жиі кездесетінін көрсетеді. Бәрі интернетсіз жұмыс істейді.',
      upload: 'CSV жүктеу',
      demo: 'Сынып үлгісі',
      load_eyebrow: 'жүктеу',
      load_title: 'Сынып жауаптары',
      drop_title: 'CSV файлын осында сүйреп әкеліңіз',
      drop_hint: 'немесе файлды таңдау үшін басыңыз. <code>task</code>, <code>correct_answer</code>, <code>student_answer</code> бағандары керек; оқушылар тізімі үшін <code>student</code> бағанын қосыңыз. 200 жазбаға дейін.',
      checking: 'Репетитор жазбаларды тексеріп жатыр…',
      done: 'Дайын: {t} жазбаның {n} тексерілді.',
      err_network: 'Сервер жауап бермеді. «Жол» іске қосылғанын тексеріңіз.',
      err_type: 'CSV форматындағы файл керек.',
      empty: 'Әзірге дерек жоқ. CSV жүктеңіз немесе сынып үлгісін ашыңыз.',
      export: 'CSV есебін жүктеп алу',
      print: 'Басып шығару',
      exporting: 'Есеп дайындалып жатыр…',
      sum_eyebrow: 'қорытынды',
      sum_title: 'Сынып бойынша қорытынды',
      total: 'Барлық жазба',
      checked: 'Тексерілді',
      correct: 'Дұрыс',
      share: 'Дұрыс жауап үлесі',
      skipped: 'Тексерілмеді',
      donut_label: 'Дұрыс жауаптар үлесі: {p}',
      donut_small: 'дұрыс',
      by_subject: 'Пәндер бойынша',
      by_language: 'Жазба тілі бойынша',
      by_topic: 'Ең қиын тақырыптар',
      of: '{t} ішінен {c}',
      err_eyebrow: 'қателер',
      errors_title: 'Ең жиі кездесетін үш қате',
      errors_note_type: 'Файлдағы қате түрі бойынша саналады. Жанында — қате кездескен тақырып.',
      errors_note_subject: 'Файлда қате түрі жоқ, сондықтан қате жауаптар пәндер бойынша топталды.',
      errors_none: 'Қате жауаптар жоқ.',
      times: 'кездесуі: {n}',
      rating_eyebrow: 'рейтинг',
      rating_title: 'Сынып рейтингі',
      rating_note: 'Оқушылар дұрыс жауап үлесі бойынша. Бұл баға емес, қазір кімге көбірек көңіл бөлу керегін көрсетеді.',
      place: '{n}-орын',
      support: 'Қолдау керек',
      ok: 'Жақсы меңгеруде',
      students_eyebrow: 'оқушылар',
      students_title: 'Оқушылар',
      students_caption: 'Сынып оқушылары: дұрыс жауап үлесі, жағдайы және әлсіз пәндері',
      col_student: 'Оқушы',
      col_result: 'Дұрыс',
      col_share: 'Үлесі',
      col_status: 'Жағдайы',
      col_weak: 'Әлсіз пәндер',
      col_open: 'Жазбалар',
      open: 'Жазбалар',
      open_aria: '{name} оқушысының жазбаларын ашу',
      no_weak: 'жоқ',
      no_name: 'Аты жоқ',
      card_eyebrow: 'оқушы',
      student_meta: '{t} жазбаның {c} дұрыс · {p}',
      hidden_note: 'Дұрыс жауап оқушыға көрсетілмейді: репетитор оған сұрақтар мен кеңестер арқылы жетелейді.',
      close: 'Жабу',
      task: 'Есеп',
      student_answer: 'Оқушының жауабы',
      v_ok: 'Дұрыс',
      v_bad: 'Қате бар',
      v_skip: 'Тексерілмеді',
      diagnosis: 'репетитор не байқады',
      steps: 'кеңес қадамдары',
      question: 'тексеру сұрағы',
      journal_eyebrow: 'журнал',
      journal_title: 'Әрекеттер журналы',
      log_file: '{name} файлы жүктелді',
      log_demo: 'Сынып үлгісі ашылды',
      log_checked: '{n} жазба тексерілді, дұрысы {c}',
      log_error: 'Қате: {m}',
      log_export: 'CSV есебі жүктелді',
      log_print: 'Басып шығаруға жіберілді',
      log_student: 'Жазбалар ашылды: {name}',
      log_lang: 'Интерфейс тілі: қазақша',
      demo_name: 'сынып үлгісі',
      footer: '«Жол» — офлайн репетитор. Сынып жауаптары осы компьютерде тексеріледі және ешқайда жіберілмейді.',
      s_math: 'математика',
      s_physics: 'физика',
      s_chemistry: 'химия',
      s_informatics: 'информатика',
      l_ru: 'орыс тілі',
      l_kk: 'қазақ тілі',
      brand_aria: 'Жол — репетиторға', // kk: проверить носителем
      back: '← Репетиторға', // kk: проверить носителем
      nav_lessons: 'Сабақтар', // kk: проверить носителем
      local: 'Осы компьютердегі сабақтар', // kk: проверить носителем
      lessons_eyebrow: 'сабақтар', // kk: проверить носителем
      lessons_title: 'Осы компьютердегі сабақтар', // kk: проверить носителем
      lessons_local: 'тек осында сақталады', // kk: проверить носителем
      lessons_note: 'Осы компьютерде кезекпен оқыған оқушылардың дайын сабақ қорытындылары. Модель оларды қайта тексермейді: мұнда тек есептер мен олардың нәтижелері саналады.', // kk: проверить носителем
      lessons_students: 'Оқушылар', // kk: проверить носителем
      lessons_sessions: 'Сабақтар', // kk: проверить носителем
      lessons_tasks: 'Талданған есептер', // kk: проверить носителем
      lessons_period: 'Кезең', // kk: проверить носителем
      lessons_hard: 'Сынып жиі қателескен тақырыптар', // kk: проверить носителем
      lessons_hard_lead: 'Есептері кеңестерден кейін шешілген немесе шешілмеген тақырыптар. Сан — осындай есептердің саны.', // kk: проверить носителем
      lessons_hard_none: 'Кеңестерден кейін шешілген немесе шешілмеген есеп жоқ.', // kk: проверить носителем
      lessons_hard_item: '{n} · оқушы: {s}', // kk: проверить носителем
      lessons_by_student: 'Оқушылар', // kk: проверить носителем
      lessons_col_sessions: 'Сабақ', // kk: проверить носителем
      lessons_col_tasks: 'Есеп', // kk: проверить носителем
      lessons_empty: 'Бұл компьютерде әзірге бірде-бір сабақ жоқ.', // kk: проверить носителем
      lessons_how: 'Журнал өздігінен толады: оқушы репетитормен есеп шығарады, ол «Жаңа сабақ» батырмасын басқанда немесе профильде атын өзгерткенде, сабағының қорытындысы осы компьютерде сақталады. Есепсіз сабақтар жазылмайды.', // kk: проверить носителем
      lessons_open_tutor: 'Репетиторды ашу', // kk: проверить носителем
      log_lessons: 'Осы компьютердегі сабақтар ашылды: {n}', // kk: проверить носителем
      lessons_draft: 'сабақ жүріп жатыр', // kk: проверить носителем
      lessons_broken: 'Осы компьютердегі сабақтар журналын оқу мүмкін болмады — жазба бүлінген. Жаңа сабақтар таза журналға жазылады.', // kk: проверить носителем
      lessons_draft_note: 'Әлі жүріп жатқан сабақ барысында жазылады: аяқталмаған есеп әзірге «тоқтатылды» деп саналады.', // kk: проверить носителем
      place_shared: '{n}-орын, ортақ', // kk: проверить носителем
    },
  };

  // Язык интерфейса — общий для всех страниц «Жол» (ключ tutor.ui, как на главной; по умолчанию — казахский).
  // Старый ключ кабинета читается как запасной.
  const LANG_KEY = 'tutor.ui';
  const OLD_LANG_KEY = 'zhol.teacher.lang';
  const $ = (id) => document.getElementById(id);
  const state = {
    lang: 'kk',
    data: null, // ответ /class/check
    input: null, // { body: Blob, name: string } — для отчёта CSV
    student: null, // открытый ученик
    journal: [], // [{ at: Date, key, args }]
  };

  try {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(LANG_KEY)); } catch (e) { saved = null; }
    if (saved !== 'ru' && saved !== 'kk') saved = localStorage.getItem(OLD_LANG_KEY);
    if (saved === 'ru' || saved === 'kk') state.lang = saved;
  } catch (e) {
    /* хранилище недоступно — остаётся язык по умолчанию */
  }

  function t(key, args) {
    let s = (I18N[state.lang] && I18N[state.lang][key]) || I18N.ru[key] || key;
    if (args) for (const k of Object.keys(args)) s = s.split('{' + k + '}').join(String(args[k]));
    return s;
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  }
  function pct(x) {
    return Math.round((Number(x) || 0) * 100) + '%';
  }
  function subjectName(key) {
    const k = 's_' + key;
    return I18N.ru[k] ? t(k) : key;
  }
  function langName(key) {
    const k = 'l_' + key;
    return I18N.ru[k] ? t(k) : key;
  }
  function personName(key) {
    return key ? key : t('no_name');
  }

  // ---------- Язык ----------
  function applyLang() {
    document.documentElement.lang = state.lang === 'kk' ? 'kk' : 'ru';
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (key === 'drop_hint') el.innerHTML = t(key); // в подсказке только наш <code>
      else el.textContent = t(key);
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria')));
    });
    document.querySelectorAll('.lang button').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.lang === state.lang));
    });
    document.title = t('title') + ' · Жол';
    if (state.data) render();
    renderLessons();
    renderJournal();
  }
  function setLang(lang) {
    if (lang === state.lang) return;
    state.lang = lang;
    try {
      localStorage.setItem(LANG_KEY, JSON.stringify(lang));
    } catch (e) {
      /* без сохранения */
    }
    log('log_lang');
    applyLang();
  }

  // ---------- Журнал ----------
  function log(key, args) {
    state.journal.unshift({ at: new Date(), key, args: args || null });
    if (state.journal.length > 30) state.journal.pop();
    renderJournal();
  }
  function renderJournal() {
    $('journal-wrap').hidden = state.journal.length === 0;
    $('journal-list').innerHTML = state.journal
      .map((j) => {
        const hh = String(j.at.getHours()).padStart(2, '0');
        const mm = String(j.at.getMinutes()).padStart(2, '0');
        const ss = String(j.at.getSeconds()).padStart(2, '0');
        return '<li><time datetime="' + j.at.toISOString() + '">' + hh + ':' + mm + ':' + ss + '</time><span>' + esc(t(j.key, j.args)) + '</span></li>';
      })
      .join('');
  }

  // ---------- Состояние загрузки ----------
  function setBusy(busy, text, isError) {
    $('loader').hidden = !busy;
    const st = $('status');
    st.textContent = text || '';
    st.classList.toggle('error', !!isError);
    ['pick', 'demo', 'export', 'file'].forEach((id) => {
      $(id).disabled = busy;
    });
    document.querySelector('main').setAttribute('aria-busy', String(busy));
  }

  async function check(body, name) {
    state.input = { body, name };
    setBusy(true, t('checking'));
    let res;
    try {
      res = await fetch('/class/check?ui_lang=' + state.lang, {
        method: 'POST',
        headers: { 'Content-Type': 'text/csv' },
        body,
      });
    } catch (e) {
      setBusy(false, t('err_network'), true);
      log('log_error', { m: t('err_network') });
      return;
    }
    let data = null;
    try {
      data = await res.json();
    } catch (e) {
      data = null;
    }
    if (!res.ok || !data || !data.summary) {
      const msg = (data && data.message) || t('err_network');
      setBusy(false, msg, true);
      log('log_error', { m: msg });
      return;
    }
    state.data = data;
    state.student = null;
    const s = data.summary;
    setBusy(false, t('done', { n: s.checked, t: s.total }));
    log('log_checked', { n: s.checked, c: s.correct });
    $('file-name').textContent = name;
    $('empty').hidden = true;
    $('report').hidden = false;
    $('student-card').hidden = true;
    render();
    $('summary').focus({ preventScroll: true });
    $('summary').scrollIntoView({ block: 'start' });
  }

  function takeFile(file) {
    if (!file) return;
    if (!/\.csv$/i.test(file.name) && !/csv|text\/plain|excel/i.test(file.type || '')) {
      setBusy(false, t('err_type'), true);
      return;
    }
    log('log_file', { name: file.name });
    check(file, file.name);
  }

  async function loadDemo() {
    setBusy(true, t('checking'));
    let text;
    try {
      const r = await fetch('/web/teacher.demo.csv');
      if (!r.ok) throw new Error(String(r.status));
      text = await r.text();
    } catch (e) {
      setBusy(false, t('err_network'), true);
      return;
    }
    log('log_demo');
    check(new Blob([text], { type: 'text/csv' }), t('demo_name'));
  }

  // ---------- Отрисовка ----------
  function meter(share) {
    const p = Math.max(0, Math.min(100, Math.round((Number(share) || 0) * 100)));
    return '<span class="meter' + (share < 0.6 ? ' low' : '') + '" aria-hidden="true"><span style="width:' + p + '%"></span></span>';
  }
  function bars(list, nameOf, limit) {
    const items = (list || []).slice(0, limit || list.length);
    return items
      .map(
        (g) =>
          '<li><div class="bar-head"><span>' + esc(nameOf(g.key)) + '</span><span>' + pct(g.share) + ' · ' +
          esc(t('of', { c: g.correct, t: g.total })) + '</span></div>' + meter(g.share) + '</li>',
      )
      .join('');
  }

  function renderDonut(s) {
    const share = Number(s.share) || 0;
    const r = 70;
    const len = 2 * Math.PI * r;
    const on = (share * len).toFixed(2);
    // SVG вставляется как HTML-разметка: пространство имён браузер задаёт сам.
    $('donut').innerHTML =
      '<svg viewBox="0 0 180 180" role="img" aria-label="' + esc(t('donut_label', { p: pct(share) })) + '">' +
      '<circle class="track" cx="90" cy="90" r="' + r + '" fill="none" stroke-width="16"/>' +
      '<circle class="value" cx="90" cy="90" r="' + r + '" fill="none" stroke-width="16" stroke-linecap="round" ' +
      'stroke-dasharray="' + on + ' ' + len.toFixed(2) + '" transform="rotate(-90 90 90)"/>' +
      '<text class="big" x="90" y="94" text-anchor="middle">' + pct(share) + '</text>' +
      '<text class="small" x="90" y="116" text-anchor="middle">' + esc(t('donut_small')) + '</text></svg>';
  }

  function renderSummary(s) {
    renderDonut(s);
    const kpis = [
      ['total', s.total],
      ['correct', s.correct],
      ['share', pct(s.share)],
    ];
    if (s.skipped) kpis.push(['skipped', s.skipped]);
    $('kpis').innerHTML = kpis.map(([k, v]) => '<div><dt>' + esc(t(k)) + '</dt><dd>' + esc(v) + '</dd></div>').join('');
    $('by-subject').innerHTML = bars(s.by_subject, subjectName);
    $('by-language').innerHTML = bars(s.by_language, langName);
    const topics = (s.by_topic || []).filter((g) => g.share < 1);
    $('by-topic').innerHTML = bars(topics, topicKk, 5);
    $('by-topic').parentElement.hidden = topics.length === 0;
  }

  function renderErrors(s, rows) {
    const te = s.top_errors || { by: 'subject', items: [] };
    const items = (te.items || []).slice(0, 3);
    const wrong = rows.filter((r) => r.status === 'checked' && r.correct === false).length;
    if (!items.length) {
      $('errors-note').textContent = t('errors_none');
      $('top-errors').innerHTML = '';
      return;
    }
    $('errors-note').textContent = te.by === 'error_type' ? t('errors_note_type') : t('errors_note_subject');
    $('top-errors').innerHTML = items
      .map((it, i) => {
        let title;
        let code = '';
        if (te.by === 'error_type') {
          // Тема берётся из записей, где встретилась эта ошибка.
          const row = rows.find((r) => r.error_type === it.key && r.correct === false);
          title = row && row.topic ? topicKk(row.topic) : it.key;
          // вместо внутреннего кода — подпись ошибки на языке интерфейса (если она известна)
          code = ((window.ERROR_TYPE_NAME || {})[state.lang] || {})[it.key] || '';
        } else {
          title = subjectName(it.key);
        }
        const share = wrong ? Math.round((it.count / wrong) * 100) + '%' : '';
        return '<li><span class="err-n">#' + (i + 1) + '</span><span class="err-key">' + esc(title) + '</span>' +
          (code ? '<span class="err-code">' + esc(code) + '</span>' : '') +
          '<span class="err-count">' + esc(t('times', { n: it.count })) + (share ? ' <span class="muted" style="font-size:14px;font-weight:500">· ' + share + '</span>' : '') +
          '</span></li>';
      })
      .join('');
  }

  // Равная доля и равное число верных — общее место; следующее место идёт после всех, кто его делит (1, 2, 3, 3, 5).
  function ranked(students) {
    const list = students.slice().sort((a, b) => b.share - a.share || b.correct - a.correct);
    list.forEach((x, i) => {
      const prev = list[i - 1];
      x.place = i > 0 && prev.share === x.share && prev.correct === x.correct ? prev.place : i + 1;
    });
    list.forEach((x) => {
      x.shared = list.filter((y) => y.place === x.place).length > 1;
    });
    return list;
  }
  function statusChip(st) {
    return st.needs_help
      ? '<span class="chip support">' + esc(t('support')) + '</span>'
      : '<span class="chip ok">' + esc(t('ok')) + '</span>';
  }

  function renderRating(students) {
    const list = ranked(students);
    $('rating').hidden = list.length === 0;
    $('podium').innerHTML = list
      .slice(0, 3)
      .map(
        (st) =>
          '<li class="' + (st.place === 1 ? 'first' : '') + '"><span class="place">' + esc(t(st.shared ? 'place_shared' : 'place', { n: st.place })) + '</span>' +
          '<span class="who">' + esc(personName(st.key)) + '</span><span class="pts">' + pct(st.share) + '</span>' +
          '<span class="muted">' + esc(t('of', { c: st.correct, t: st.total })) + '</span></li>',
      )
      .join('');
    $('rank-list').innerHTML = list
      .slice(3)
      .map(
        (st) =>
          '<li><span class="rank-n">' + st.place + '</span><span>' + esc(personName(st.key)) +
          (st.shared ? ' <span class="muted tie">· ' + esc(t('place_shared', { n: st.place })) + '</span>' : '') + '</span>' +
          statusChip(st) + '<span class="rank-share">' + pct(st.share) + '</span></li>',
      )
      .join('');
  }

  function renderStudents(students) {
    $('students').hidden = students.length === 0;
    $('students-body').innerHTML = students
      .map((st, i) => {
        const weak = (st.weak_subjects || []).length
          ? st.weak_subjects.map((k) => '<span class="subj">' + esc(subjectName(k)) + '</span>').join('')
          : '<span class="muted">' + esc(t('no_weak')) + '</span>';
        const active = state.student === st.key ? ' class="active"' : '';
        return '<tr' + active + '><td class="name">' + esc(personName(st.key)) + '</td>' +
          '<td class="num" data-label="' + esc(t('col_result')) + '">' + esc(t('of', { c: st.correct, t: st.total })) + '</td>' +
          '<td class="num" data-label="' + esc(t('col_share')) + '">' + meter(st.share) + pct(st.share) + '</td>' +
          '<td>' + statusChip(st) + '</td>' +
          '<td data-label="' + esc(t('col_weak')) + '">' + weak + '</td>' +
          '<td class="no-print"><button type="button" class="open-btn" data-i="' + i + '" aria-label="' +
          esc(t('open_aria', { name: personName(st.key) })) + '">' + esc(t('open')) + '</button></td></tr>';
      })
      .join('');
  }

  function renderStudentCard() {
    const card = $('student-card');
    if (state.student == null || !state.data) {
      card.hidden = true;
      return;
    }
    const st = state.data.summary.students.find((x) => x.key === state.student);
    const rows = state.data.rows.filter((r) => (r.student || '') === state.student);
    if (!st) {
      card.hidden = true;
      return;
    }
    $('student-title').textContent = personName(st.key);
    $('student-meta').textContent = t('student_meta', { c: st.correct, t: st.total, p: pct(st.share) });
    $('records').innerHTML = rows
      .map((r) => {
        let verdict;
        if (r.status !== 'checked') verdict = '<span class="chip skip">' + esc(t('v_skip')) + '</span>';
        else if (r.correct) verdict = '<span class="chip ok">' + esc(t('v_ok')) + '</span>';
        else verdict = '<span class="chip support">' + esc(t('v_bad')) + '</span>';
        const meta = [subjectName(r.subject), topicKk(r.topic), langName(r.language)].filter(Boolean).map(esc).join(' · ');
        let body = '';
        if (r.status === 'checked' && r.answer) {
          const a = r.answer;
          body =
            '<div class="rec-block"><h3>' + esc(t('diagnosis')) + '</h3><p>' + esc(a.diagnosis) + '</p></div>' +
            '<div class="rec-block"><h3>' + esc(t('steps')) + '</h3><ol>' +
            (a.hint_steps || []).map((h) => '<li>' + esc(h) + '</li>').join('') + '</ol></div>' +
            '<div class="rec-block"><h3>' + esc(t('question')) + '</h3><p>' + esc(a.check_question) + '</p></div>';
        } else if (r.reason_text) {
          body = '<p class="muted">' + esc(r.reason_text) + '</p>';
        }
        // Верный ответ из файла намеренно не выводится: в ответе API его и нет.
        return '<li><div class="rec-head">' + verdict + '<span>№' + esc(r.n) + '</span><span>' + meta + '</span></div>' +
          '<p class="rec-task"><span class="visually-hidden">' + esc(t('task')) + ': </span>' + esc(r.task) + '</p>' +
          '<p class="rec-answer">' + esc(t('student_answer')) + ': <b>' + esc(r.student_answer) + '</b></p>' + body + '</li>';
      })
      .join('');
    card.hidden = false;
  }

  function render() {
    const d = state.data;
    if (!d) return;
    const s = d.summary;
    renderSummary(s);
    renderErrors(s, d.rows || []);
    renderRating(s.students || []);
    renderStudents(s.students || []);
    renderStudentCard();
    if (window.ErrMap) window.ErrMap.teacher(state.data, !$('lessons').hidden); // карта ошибок: web/errmap.js
  }

  function openStudent(i) {
    const st = state.data.summary.students[i];
    if (!st) return;
    state.student = st.key;
    log('log_student', { name: personName(st.key) });
    renderStudents(state.data.summary.students);
    renderStudentCard();
    const card = $('student-card');
    card.scrollIntoView({ block: 'start' });
    card.focus({ preventScroll: true });
  }
  function closeStudent() {
    const key = state.student;
    state.student = null;
    $('student-card').hidden = true;
    if (state.data) renderStudents(state.data.summary.students);
    const idx = state.data ? state.data.summary.students.findIndex((x) => x.key === key) : -1;
    const btn = document.querySelector('.open-btn[data-i="' + idx + '"]');
    if (btn) btn.focus();
  }

  // ---------- Занятия на этом компьютере (localStorage tutor.class, пишет web/class.js) ----------
  // Это уже готовые итоги занятий: модель их заново не проверяет, мы только считаем задачи по исходам.
  const CLASS_KEY = 'tutor.class';
  const ST_ORDER = ['solvedFirst', 'solvedNoHints', 'solvedAfter', 'solvedRepeat', 'unsolved', 'skipped', 'interrupted'];
  const ST_ALWAYS = ['solvedFirst', 'solvedAfter', 'unsolved', 'skipped'];
  const ST_HARD = ['solvedAfter', 'unsolved'];

  // Тот же разбор, что в class.js: битую запись пропускаем, неизвестный исход (незаконченная задача
  // в черновике идущего занятия) считаем «прервана». lessonsBroken — журнал не читается целиком.
  let lessonsBroken = false;
  function readLessons() {
    lessonsBroken = false;
    let raw = null;
    try {
      raw = localStorage.getItem(CLASS_KEY);
    } catch (e) {
      raw = null;
    }
    if (!raw) return [];
    let v = null;
    try {
      v = JSON.parse(raw);
    } catch (e) {
      v = null;
    }
    if (!v || v.v !== 1 || !Array.isArray(v.entries)) {
      lessonsBroken = true;
      return [];
    }
    const num = (x) => (typeof x === 'number' && isFinite(x) ? x : 0);
    return v.entries
      .filter((e) => e && typeof e === 'object' && Array.isArray(e.tasks) && e.tasks.length && num(e.started))
      .map((e) => {
        const who = e.student && typeof e.student === 'object' ? e.student : {};
        return {
          student: { name: String(who.name || '').trim(), group: String(who.group || '').trim() },
          started: num(e.started),
          ended: num(e.ended) || num(e.started),
          draft: !!e.draft,
          tasks: e.tasks
            .filter((x) => x && typeof x === 'object')
            .map((x) => ({
              subject: String(x.subject || ''),
              topic: String(x.topic || ''),
              status: ST_ORDER.includes(x.status) ? x.status : 'interrupted',
            })),
        };
      });
  }
  // Тема из журнала (по-русски) — на языке кабинета: казахские названия в web/phrases.js (TOPIC_KK).
  function topicKk(topic) {
    return topic && state.lang === 'kk' ? (window.TOPIC_KK || {})[topic] || topic : topic || '';
  }
  // Подписи исходов — те же, что на сайте репетитора (web/phrases.js).
  function stLabel(st) {
    const ui = window.UI && window.UI[state.lang];
    return (ui && ui.classCols && ui.classCols[st]) || st;
  }
  function lessonTopic(x) {
    const ui = (window.UI && window.UI[state.lang]) || {};
    const subj = (ui.subjects || {})[x.subject] || x.subject || '';
    let topic = x.topic || ui.customTask || '';
    if (x.topic) topic = topicKk(x.topic);
    return subj ? subj + ': ' + topic : topic;
  }
  const pad2 = (n) => String(n).padStart(2, '0');
  function fmtDay(ts) {
    const d = new Date(ts);
    return pad2(d.getDate()) + '.' + pad2(d.getMonth() + 1) + '.' + d.getFullYear();
  }
  function fmtPeriod(a, b) {
    const hm = (ts) => { const d = new Date(ts); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()); };
    return fmtDay(a) === fmtDay(b) ? fmtDay(a) + ', ' + hm(a) + '–' + hm(b) : fmtDay(a) + ' ' + hm(a) + ' – ' + fmtDay(b) + ' ' + hm(b);
  }

  function lessonsSummary(entries) {
    const who = (e) => String(e.student.name || '').trim().toLowerCase() + '|' + String(e.student.group || '').trim().toLowerCase();
    const tasks = entries.flatMap((e) => e.tasks);
    const count = (list, st) => list.filter((x) => x.status === st).length;
    const cols = ST_ORDER.filter((st) => ST_ALWAYS.includes(st) || count(tasks, st) > 0);
    const people = new Map();
    entries.forEach((e) => {
      const k = who(e);
      const p = people.get(k) || { name: String(e.student.name || '').trim(), group: String(e.student.group || '').trim(), sessions: 0, tasks: [] };
      p.sessions++;
      if (e.draft) p.draft = true;
      p.tasks.push(...e.tasks);
      people.set(k, p);
    });
    const hard = new Map();
    entries.forEach((e) => e.tasks.forEach((x) => {
      if (!ST_HARD.includes(x.status)) return;
      const k = lessonTopic(x);
      const h = hard.get(k) || { topic: k, n: 0, by: {}, who: new Set() };
      h.n++;
      h.by[x.status] = (h.by[x.status] || 0) + 1;
      h.who.add(who(e));
      hard.set(k, h);
    }));
    const hardList = [...hard.values()].sort((a, b) => b.n - a.n || b.who.size - a.who.size || a.topic.localeCompare(b.topic));
    const from = Math.min(...entries.map((e) => e.started || Date.now()));
    const to = Math.max(...entries.map((e) => e.ended || e.started || Date.now()));
    return { tasks, cols, people: [...people.values()], hardList, from, to, count };
  }

  function renderLessons() {
    const sec = $('lessons');
    if (window.ErrMap) window.ErrMap.teacher(state.data, !sec.hidden); // карта ошибок: web/errmap.js
    if (sec.hidden) return;
    const entries = readLessons();
    const body = $('lessons-body');
    if (!entries.length) {
      body.innerHTML = '<div class="lessons-empty"><p class="lessons-empty-title">' + esc(t(lessonsBroken ? 'lessons_broken' : 'lessons_empty')) + '</p>' +
        '<p class="muted">' + esc(t('lessons_how')) + '</p><a class="btn-link" href="/">' + esc(t('lessons_open_tutor')) + ' →</a></div>';
      return;
    }
    const s = lessonsSummary(entries);
    const kpis = [['lessons_students', s.people.length]];
    if (entries.length !== s.people.length) kpis.push(['lessons_sessions', entries.length]);
    kpis.push(['lessons_tasks', s.tasks.length]);
    let html = '<dl class="kpis lessons-kpis">' + kpis.map(([k, v]) => '<div><dt>' + esc(t(k)) + '</dt><dd>' + esc(v) + '</dd></div>').join('') +
      '<div class="period"><dt>' + esc(t('lessons_period')) + '</dt><dd>' + esc(fmtPeriod(s.from, s.to)) + '</dd></div></dl>';
    html += '<ul class="st-row">' + s.cols.map((st) => '<li class="st-' + st + '"><b>' + s.count(s.tasks, st) + '</b> ' + esc(stLabel(st)) + '</li>').join('') + '</ul>';
    html += '<h3>' + esc(t('lessons_hard')) + '</h3><p class="muted small">' + esc(t('lessons_hard_lead')) + '</p>';
    html += s.hardList.length
      ? '<ol class="hard-list">' + s.hardList.map((h) => '<li><span class="hard-topic">' + esc(h.topic) + '</span><span class="hard-n">' +
          esc(t('lessons_hard_item', { n: h.n, s: h.who.size })) + '</span><span class="muted hard-by">' +
          esc(ST_HARD.filter((st) => h.by[st]).map((st) => stLabel(st) + ': ' + h.by[st]).join(', ')) + '</span></li>').join('') + '</ol>'
      : '<p class="muted">' + esc(t('lessons_hard_none')) + '</p>';
    html += '<h3>' + esc(t('lessons_by_student')) + '</h3><div class="table-wrap"><table class="students-table lessons-table"><thead><tr>' +
      '<th scope="col">' + esc(t('col_student')) + '</th><th scope="col" class="num">' + esc(t('lessons_col_tasks')) + '</th>' +
      s.cols.map((st) => '<th scope="col" class="num">' + esc(stLabel(st)) + '</th>').join('') + '</tr></thead><tbody>' +
      s.people.map((p) => '<tr><td class="name">' + esc(p.name || t('no_name')) + (p.group ? ' <span class="muted">· ' + esc(p.group) + '</span>' : '') +
        (p.sessions > 1 ? ' <span class="muted">· ' + esc(t('lessons_col_sessions')) + ': ' + p.sessions + '</span>' : '') +
        (p.draft ? ' <span class="chip live">' + esc(t('lessons_draft')) + '</span>' : '') + '</td>' +
        '<td class="num" data-label="' + esc(t('lessons_col_tasks')) + '">' + p.tasks.length + '</td>' +
        s.cols.map((st) => { const n = s.count(p.tasks, st); return '<td class="num' + (n ? '' : ' zero') + '" data-label="' + esc(stLabel(st)) + '">' + n + '</td>'; }).join('') +
        '</tr>').join('') + '</tbody></table></div>';
    if (entries.some((e) => e.draft)) html += '<p class="muted small">' + esc(t('lessons_draft_note')) + '</p>';
    body.innerHTML = html;
  }

  function openLessons(scroll) {
    const sec = $('lessons');
    sec.hidden = false;
    $('empty').hidden = true;
    renderLessons();
    log('log_lessons', { n: readLessons().length });
    if (scroll !== false) {
      sec.scrollIntoView({ block: 'start' });
      sec.focus({ preventScroll: true });
    }
  }

  // ---------- Отчёт CSV и печать ----------
  async function exportCsv() {
    if (!state.input) return;
    const btn = $('export');
    btn.disabled = true;
    $('status').textContent = t('exporting');
    try {
      const res = await fetch('/class/check?format=csv&sep=semicolon&ui_lang=' + state.lang, {
        method: 'POST',
        headers: { 'Content-Type': 'text/csv' },
        body: state.input.body,
      });
      if (!res.ok) throw new Error(String(res.status));
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = (state.lang === 'kk' ? 'synyp-esebi' : 'otchet-klassa') + '.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      $('status').textContent = '';
      log('log_export');
    } catch (e) {
      $('status').textContent = t('err_network');
      $('status').classList.add('error');
    } finally {
      btn.disabled = false;
    }
  }

  // ---------- События ----------
  document.querySelectorAll('.lang button').forEach((b) => b.addEventListener('click', () => setLang(b.dataset.lang)));
  $('pick').addEventListener('click', () => $('file').click());
  $('demo').addEventListener('click', loadDemo);
  $('local').addEventListener('click', () => openLessons());
  // журнал мог пополниться на соседней вкладке репетитора
  window.addEventListener('storage', (e) => { if (e.key === CLASS_KEY) renderLessons(); });
  $('file').addEventListener('change', (e) => {
    takeFile(e.target.files && e.target.files[0]);
    e.target.value = '';
  });
  const drop = $('drop');
  ['dragenter', 'dragover'].forEach((ev) =>
    drop.addEventListener(ev, (e) => {
      e.preventDefault();
      drop.classList.add('over');
    }),
  );
  ['dragleave', 'drop'].forEach((ev) =>
    drop.addEventListener(ev, (e) => {
      e.preventDefault();
      drop.classList.remove('over');
    }),
  );
  drop.addEventListener('drop', (e) => takeFile(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]));
  // Файл, брошенный мимо зоны, не должен открываться вместо страницы.
  window.addEventListener('dragover', (e) => e.preventDefault());
  window.addEventListener('drop', (e) => e.preventDefault());
  $('students-body').addEventListener('click', (e) => {
    const b = e.target.closest('.open-btn');
    if (b) openStudent(Number(b.dataset.i));
  });
  $('close-student').addEventListener('click', closeStudent);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state.student != null) closeStudent();
  });
  $('export').addEventListener('click', exportCsv);
  $('print').addEventListener('click', () => {
    log('log_print');
    window.print();
  });

  applyLang();
  if (location.hash === '#lessons') openLessons();
})();
