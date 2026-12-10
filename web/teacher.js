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
      nav_help: 'Кому помочь',
      nav_errors: 'Частые ошибки',
      nav_journal: 'Журнал',
      lang_aria: 'Язык интерфейса',
      title: 'Кабинет учителя',
      sub: 'Загрузите ответы класса в CSV: репетитор разберёт каждую запись и покажет, кому нужна поддержка и какие ошибки встречаются чаще. Всё работает без интернета.',
      upload: 'Загрузить CSV',
      demo: 'Пример класса',
      load_eyebrow: 'загрузка',
      load_title: 'Ответы класса',
      drop_title: 'Перетащите CSV-файл сюда',
      drop_hint: 'или нажмите, чтобы выбрать файл. Нужны колонки «Задача», «Верный ответ», «Ответ ученика» — или <code>task</code>, <code>correct_answer</code>, <code>student_answer</code>. По желанию: «Ученик» (<code>student</code>), «Тема» (<code>topic</code>), «Предмет» (<code>subject</code>). Разделитель — запятая или точка с запятой; до 200 записей.',
      checking: 'Репетитор проверяет записи…',
      done: 'Готово: проверено {n} из {t}.',
      err_network: 'Сервер не ответил. Проверьте, что «Жол» запущен.',
      err_type: 'Нужен файл в формате CSV.',
      empty: 'Пока нет данных. Загрузите CSV или откройте пример класса.',
      export: 'Скачать отчёт CSV',
      print: 'Печать',
      print_report: 'Печать отчёта',
      sum_eyebrow: 'сводка',
      sum_title: 'Сводка по классу',
      total: 'Всего записей',
      checked: 'Проверено',
      correct: 'Верно',
      share: 'Доля верных',
      skipped: 'Не проверено',
      donut_label: 'Верных ответов: {c} из {t}',
      donut_big: '{c}',
      donut_small: 'верно из {t}',
      by_subject: 'По предметам',
      by_language: 'По языку записи',
      by_topic: 'Темы, где труднее всего',
      of: '{c} из {t}',
      err_eyebrow: 'ошибки',
      errors_title: 'Три частые ошибки',
      errors_note_type: 'Считаются по типу ошибки из файла. Рядом — тема, где она встретилась.',
      errors_note_subject: 'В файле нет типа ошибки, поэтому неверные ответы сгруппированы по предметам.',
      errors_none: 'Неверных ответов нет.',
      err_of: '{c} из {t} {w}',
      help_eyebrow: 'поддержка',
      help_title: 'Кому помочь первым',
      help_note: 'Сверху — ученики, у которых меньше всего верных ответов. Это не оценка, а подсказка, кому сейчас уделить время. «Нужна поддержка» — верных меньше, чем 3 из 5.',
      help_of: 'верно {c} из {t}',
      support: 'Нужна поддержка',
      support_hint: 'Верных ответов меньше, чем 3 из 5',
      ok: 'Справляется',
      students_eyebrow: 'ученики',
      students_title: 'Ученики',
      students_caption: 'Ученики класса: доля верных ответов, состояние и слабые предметы',
      col_student: 'Ученик',
      col_result: 'Верно',
      col_status: 'Состояние',
      col_weak: 'Слабые предметы',
      col_open: 'Ответы',
      open: 'Ответы',
      open_aria: 'Открыть ответы ученика {name}',
      no_weak: 'нет',
      no_name: 'Без имени',
      card_eyebrow: 'ученик',
      student_meta: 'Верно {c} из {t}',
      hidden_note: 'Верный ответ ученику не показывается: репетитор ведёт к нему вопросами и подсказками.',
      close: 'Закрыть',
      task: 'Задача',
      student_answer: 'Ответ ученика',
      v_ok: 'Верно',
      v_bad: 'Есть ошибка',
      v_skip: 'Не проверено',
      diagnosis: 'Что увидел репетитор',
      steps: 'Шаги подсказки',
      question: 'Проверочный вопрос',
      journal_eyebrow: 'журнал',
      journal_title: 'Журнал действий',
      log_file: 'Загружен файл {name}',
      log_demo: 'Открыт пример класса',
      log_checked: 'Проверено записей: {n}, верно: {c}',
      log_error: 'Ошибка: {m}',
      log_export: 'Скачан отчёт CSV',
      log_print: 'Отправлено на печать',
      log_student: 'Открыты ответы ученика: {name}',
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
      back: 'Репетитор — режим учителя',
      back_aria: 'Открыть репетитора в режиме учителя',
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
      lessons_hard_lead2: 'Темы, где задачи решены после подсказок, не решены или прерваны после неверного ответа. Число — сколько таких задач; сверху — где их больше.',
      lessons_hard_none2: 'Задач, решённых после подсказок, не решённых или прерванных после неверного ответа, нет.',
      lessons_hard_item: '{n} {wn} · {s} {w}',
      lessons_by_student: 'Ученики',
      lessons_col_sessions: 'Занятий',
      lessons_col_tasks: 'Задач',
      lessons_empty: 'На этом компьютере пока нет ни одного занятия.',
      lessons_how: 'Журнал наполняется сам: ученик решает задачи у репетитора, и когда он нажимает «Новое занятие» или меняет имя в профиле, итог его занятия сохраняется на этом компьютере. Занятия без задач не записываются.',
      lessons_open_tutor: 'Открыть репетитора',
      log_lessons: 'Открыты занятия на этом компьютере: {n}',
      lessons_draft: 'занятие идёт',
      lessons_broken: 'Журнал занятий на этом компьютере не удалось прочитать: запись повреждена. Новые занятия запишутся в чистый журнал.',
      lessons_draft_note: 'Занятие, которое ещё идёт, записывается по ходу: задача, над которой ученик сейчас работает, пока отмечена как «прервана», но не входит ни в «Где класс ошибался чаще», ни в план.',
      dyn_title: 'Было → стало',
      dyn_lead: 'Сколько задач ученик решил с первой попытки в каждом занятии. Внизу — номер занятия (№), над точкой — число задач. Занятие, которое ещё идёт, не учитывается.',
      dyn_wait: 'Динамика появится после трёх занятий.',
      dyn_wait_names: 'Динамика появится после трёх занятий: {names}.',
      dyn_point: 'Занятие {i}, {d}: с первой попытки {c} из {t}.',
      dyn_aria: '{name}: задачи, решённые с первой попытки, по занятиям. {points} Было {a}, стало {b}.',
      dyn_dates: 'Занятие 1 — {a}; занятие {n} — {b}.',
      nav_practice: 'Тренажёр',
      nav_poll: 'Вопрос классу',
      nav_pairs: 'Пары',
      lessons_demo: 'Показать на примере занятий',
      lessons_files_add: 'Добавить журналы из файлов',
      lessons_files_remove: 'Убрать добавленные',
      lessons_files_src: 'журнал этого компьютера и {k} {w}',
      em_from_merged: 'По занятиям с этого компьютера и из {k} {w}',
      lessons_title_merged: 'Занятия с этого компьютера и из {k} {w}',
      lessons_files_loaded: 'Загружено: {n} {wn} с {k} {wk}.',
      lessons_files_dups: 'Повторы не учтены: {n}.',
      lessons_files_note: 'Файлы журналов с компьютеров учеников (кнопка «Сохранить журнал в файл» в «Итоге класса»). Читаются только на этой странице: журнал этого компьютера не меняется.',
      lessons_file_json: 'Файл «{name}» не читается: он повреждён или это не JSON.',
      lessons_file_format: 'Файл «{name}» — не журнал «Жол». Нужен файл, сохранённый кнопкой «Сохранить журнал в файл» в «Итоге класса».',
      lessons_file_version: 'Файл «{name}» сохранён в другой версии журнала — прочитать его не удалось.',
      lessons_file_empty: 'В файле «{name}» нет занятий.',
      log_files: 'Добавлены журналы из файлов: {n}',
      log_files_off: 'Добавленные журналы убраны',
      demo_off: 'Убрать пример',
      demo_flag: 'Пример — не настоящие данные',
      demo_flag_note: 'Пять учеников с готовыми занятиями: задачи и неверные ответы взяты из проверочного набора «Жол». В журнал этого компьютера ничего не записано.',
      log_demo_lessons: 'Открыт пример занятий',
      log_demo_off: 'Пример занятий убран',
      plan_open: 'План на 5 минут',
      plan_eyebrow: 'на следующий урок',
      plan_title: 'План на 5 минут',
      plan_src: 'Источник: {src}.',
      plan_src_file: 'ответы класса ({name})',
      plan_src_lessons: 'занятия на этом компьютере',
      plan_src_demo: 'пример занятий',
      plan_src_files: 'журналы из файлов: {k}',
      plan_errors: '3 частые ошибки класса',
      plan_question: 'Вопрос для обсуждения',
      plan_people: 'Кому уделить время',
      plan_topics: 'Что повторить завтра',
      plan_pairs: 'Кто с кем сядет',
      plan_nothing: 'В этих данных такого нет.',
      plan_big: 'Крупно',
      log_plan: 'Открыт план на 5 минут',
      sheet_open: 'Листок для печати',
      sheet_title: 'Задачи на повторение',
      sheet_topics: 'Темы: {list}',
      sheet_date: 'Дата: {d}',
      sheet_name: 'Имя и фамилия',
      sheet_answer: 'Ответ:',
      sheet_key: 'Ключ ответов у учителя.',
      sheet_loading: 'Собираю задачи…',
      sheet_src: 'Темы, где класс чаще ошибался: {list}.',
      sheet_near: 'В учебных пакетах нет задач именно по этим темам, поэтому взяты задачи того же предмета.',
      sheet_no_weak: 'В этих данных нет тем с ошибками, поэтому листок собирать не из чего.',
      sheet_no_tasks: 'В учебных пакетах пока нет задач на этом языке по темам, где класс ошибался. Листок не собран.',
      sheet_err: 'Не удалось получить задачи с сервера. Проверьте, что «Жол» запущен.',
      log_sheet: 'Собран листок для печати',
      pairs_eyebrow: 'взаимопомощь',
      pairs_title: 'Пары взаимопомощи',
      pairs_lead: 'Кто с кем сядет: рядом с учеником, который ошибся в теме, — одноклассник, у которого по этой теме в этих данных всё верно и которому самому не нужна поддержка. У одного помощника — не больше двух учеников. Это только предложение, решаете вы.',
      pairs_none: 'По этим данным подходящих пар нет: по темам с ошибками не нашлось одноклассника, у которого всё верно и которому самому не нужна поддержка.',
      pairs_col_who: 'Ученик',
      pairs_col_mate: 'Сядет рядом',
      pairs_col_topic: 'Тема',
      template: 'Скачать шаблон CSV',
      log_template: 'Скачан шаблон CSV',
      key_open: 'Ключ ответов (только учителю)',
      key_title: 'Ключ ответов — только для учителя',
      key_print: 'Печать ключа',
      key_loading: 'Получаю ответы…',
      key_err: 'Не удалось получить ответы с сервера. Проверьте, что «Жол» запущен.',
      key_local: 'Ключ ответов открывается только на компьютере, где запущен «Жол» (адрес localhost): на другие устройства ответы не выдаются.',
      key_none: 'нет в пакете',
      log_print_key: 'Ключ ответов отправлен на печать',
      print_title: 'Отчёт по классу · Жол',
      names_hide: 'Скрыть имена',
      alias: 'Ученик {i}',
      log_names_on: 'Имена скрыты: вместо них номера учеников',
      log_names_off: 'Имена снова показаны',
      next_title: 'К следующему уроку',
      print_meta: 'Источник: {src}. Дата: {d}',
    },
    kk: {
      skip: 'Мазмұнға өту',
      nav_aria: 'Кабинет бөлімдері',
      nav_summary: 'Қорытынды',
      nav_g_report: 'Нәтижелер',
      nav_g_data: 'Деректер',
      nav_load: 'Жүктеу',
      nav_offline: 'Жол · интернетсіз',
      nav_students: 'Оқушылар',
      nav_help: 'Кімге көмек керек',
      nav_errors: 'Жиі қателер',
      nav_journal: 'Журнал',
      lang_aria: 'Интерфейс тілі',
      title: 'Мұғалім кабинеті',
      sub: 'Сыныптың жауаптарын CSV түрінде жүктеңіз: репетитор әр жазбаны талдап, кімге қолдау керек екенін және қандай қателер жиі кездесетінін көрсетеді. Бәрі интернетсіз жұмыс істейді.',
      upload: 'CSV файлын ашу',
      demo: 'Сынып үлгісі',
      load_eyebrow: 'жүктеу',
      load_title: 'Сынып жауаптары',
      drop_title: 'CSV файлын осында сүйреп әкеліңіз',
      drop_hint: 'немесе файлды таңдау үшін басыңыз. «Есеп», «Дұрыс жауап», «Оқушы жауабы» бағандары керек — немесе <code>task</code>, <code>correct_answer</code>, <code>student_answer</code>. Қаласаңыз: «Оқушы» (<code>student</code>), «Тақырып» (<code>topic</code>), «Пән» (<code>subject</code>). Бөлгіш — үтір немесе нүктелі үтір; 200 жазбаға дейін.',
      checking: 'Репетитор жазбаларды тексеріп жатыр…',
      done: 'Дайын: {t} жазбаның ішінен {n} тексерілді.',
      err_network: 'Сервер жауап бермеді. «Жол» іске қосылғанын тексеріңіз.',
      err_type: 'CSV форматындағы файл керек.',
      empty: 'Әзірге дерек жоқ. CSV жүктеңіз немесе сынып үлгісін ашыңыз.',
      export: 'Нәтижені CSV түрінде жүктеп алу',
      print: 'Басып шығару',
      print_report: 'Қорытындыны басып шығару',
      sum_eyebrow: 'қорытынды',
      sum_title: 'Сынып бойынша қорытынды',
      total: 'Барлық жазба',
      checked: 'Тексерілді',
      correct: 'Дұрыс',
      share: 'Дұрыс жауап үлесі',
      skipped: 'Тексерілмеді',
      donut_label: 'Дұрыс жауаптар: {t} ішінен {c}',
      donut_big: '{c}',
      donut_small: '{t} ішінен дұрыс',
      by_subject: 'Пәндер бойынша',
      by_language: 'Жазба тілі бойынша',
      by_topic: 'Ең қиын тақырыптар',
      of: '{t} ішінен {c}',
      err_eyebrow: 'қателер',
      errors_title: 'Ең жиі кездесетін үш қате',
      errors_note_type: 'Файлдағы қате түрі бойынша саналады. Жанында — қате кездескен тақырып.',
      errors_note_subject: 'Файлда қате түрі жоқ, сондықтан қате жауаптар пәндер бойынша топталды.',
      errors_none: 'Қате жауаптар жоқ.',
      err_of: '{t} қатенің {c}-{part}',
      help_eyebrow: 'қолдау',
      help_title: 'Алдымен кімге көмектесу керек',
      help_note: 'Жоғарыда — дұрыс жауабы ең аз оқушылар. Бұл баға емес: қазір кімге көбірек көңіл бөлу керек екенін көрсетеді. «Қолдау керек» — дұрыс жауаптары 5 ішінен 3-тен аз.',
      help_of: '{t}-{abl} {c} дұрыс',
      support: 'Қолдау керек',
      support_hint: 'Дұрыс жауаптары 5 ішінен 3-тен аз',
      ok: 'Үлгеріп жүр',
      students_eyebrow: 'оқушылар',
      students_title: 'Оқушылар',
      students_caption: 'Сынып оқушылары: дұрыс жауап үлесі, жағдайы және әлсіз пәндері',
      col_student: 'Оқушы',
      col_result: 'Дұрыс',
      col_status: 'Жағдайы',
      col_weak: 'Әлсіз пәндер',
      col_open: 'Жауаптар',
      open: 'Жауаптары',
      open_aria: '{name} оқушысының жауаптарын ашу',
      no_weak: 'жоқ',
      no_name: 'Аты жоқ',
      card_eyebrow: 'оқушы',
      student_meta: '{t} жазбаның ішінен {c} дұрыс',
      hidden_note: 'Дұрыс жауап оқушыға көрсетілмейді: репетитор оған сұрақтар мен кеңестер арқылы жетелейді.',
      close: 'Жабу',
      task: 'Есеп',
      student_answer: 'Оқушының жауабы',
      v_ok: 'Дұрыс',
      v_bad: 'Қате бар',
      v_skip: 'Тексерілмеді',
      diagnosis: 'Репетитор нені байқады?',
      steps: 'Кеңес қадамдары',
      question: 'Тексеру сұрағы',
      journal_eyebrow: 'журнал',
      journal_title: 'Әрекеттер журналы',
      log_file: '{name} файлы жүктелді',
      log_demo: 'Сынып үлгісі ашылды',
      log_checked: '{n} жазба тексерілді, дұрысы {c}',
      log_error: 'Қате: {m}',
      log_export: 'Нәтиже CSV түрінде жүктеп алынды',
      log_print: 'Басып шығаруға жіберілді',
      log_student: 'Оқушы жауаптары ашылды: {name}',
      log_lang: 'Интерфейс тілі: қазақша',
      demo_name: 'сынып үлгісі',
      footer: '«Жол» — интернетсіз жұмыс істейтін репетитор. Сынып жауаптары осы компьютерде тексеріледі және ешқайда жіберілмейді.',
      s_math: 'математика',
      s_physics: 'физика',
      s_chemistry: 'химия',
      s_informatics: 'информатика',
      l_ru: 'орыс тілі',
      l_kk: 'қазақ тілі',
      brand_aria: 'Жол — репетиторға оралу',
      back: 'Репетитор — мұғалім режимі',
      back_aria: 'Репетиторды мұғалім режимінде ашу',
      nav_lessons: 'Сабақтар',
      local: 'Осы компьютердегі сабақтар',
      lessons_eyebrow: 'сабақтар',
      lessons_title: 'Осы компьютердегі сабақтар',
      lessons_local: 'тек осында сақталады',
      lessons_note: 'Осы компьютерде кезек-кезек оқыған оқушылардың дайын сабақ қорытындылары. Модель оларды қайта тексермейді: мұнда тек есептер мен олардың нәтижелері саналады.',
      lessons_students: 'Оқушылар',
      lessons_sessions: 'Сабақтар',
      lessons_tasks: 'Талданған есептер',
      lessons_period: 'Кезең',
      lessons_hard: 'Сынып жиі қателескен тақырыптар',
      lessons_hard_lead2: 'Есептері кеңестерден кейін шығарылған, шығарылмаған немесе қате жауаптан кейін тоқтатылған тақырыптар. Сан — осындай есептердің саны; жоғарыда — олар көбірек кездесетін тақырыптар.',
      lessons_hard_none2: 'Кеңестерден кейін шығарылған, шығарылмаған немесе қате жауаптан кейін тоқтатылған есеп жоқ.',
      lessons_hard_item: '{n} есеп · {s} оқушы',
      lessons_by_student: 'Оқушылар',
      lessons_col_sessions: 'Сабақ',
      lessons_col_tasks: 'Есеп',
      lessons_empty: 'Бұл компьютерде әзірге бірде-бір сабақ жоқ.',
      lessons_how: 'Журнал өздігінен толады: оқушы «Жаңа сабақ» батырмасын басқанда немесе профильде атын өзгерткенде, оның сабақ қорытындысы осы компьютерде сақталады. Есепсіз сабақтар жазылмайды.',
      lessons_open_tutor: 'Репетиторды ашу',
      log_lessons: 'Осы компьютердегі сабақтар ашылды: {n}',
      lessons_draft: 'сабақ жүріп жатыр',
      lessons_broken: 'Осы компьютердегі сабақтар журналын оқу мүмкін болмады — жазба бүлінген. Жаңа сабақтар таза журналға жазылады.',
      lessons_draft_note: 'Әлі жүріп жатқан сабақ барысында жазылады: оқушы қазір шығарып жатқан есеп әзірге «тоқтатылды» деп белгіленеді, бірақ «Сынып жиі қателескен тақырыптар» тізіміне де, жоспарға да кірмейді.',
      dyn_title: 'Бұрын → қазір',
      dyn_lead: 'Оқушының әр сабақта бірден шығарған есептерінің саны. Төменде — сабақтың нөмірі (№), нүктенің үстінде — есеп саны. Әлі жүріп жатқан сабақ есептелмейді.',
      dyn_wait: 'Динамиканы үш сабақтан кейін көресіз.',
      dyn_wait_names: 'Динамиканы үш сабақтан кейін көресіз: {names}.',
      dyn_point: '{i}-сабақ, {d}: бірден шығарылды — {c}, барлығы {t} есеп.',
      dyn_aria: '{name}: бірден шығарылған есептер, сабақтар бойынша. {points} Бұрын {a} еді, қазір {b}.',
      dyn_dates: '1-сабақ — {a}; {n}-сабақ — {b}.',
      nav_practice: 'Жаттықтырғыш',
      nav_poll: 'Сыныпқа сұрақ',
      nav_pairs: 'Жұптар',
      lessons_demo: 'Сабақтар үлгісін көрсету',
      lessons_files_add: 'Журналдарды файлдардан қосу',
      lessons_files_remove: 'Қосылғандарды алып тастау',
      lessons_files_src: 'осы компьютердің журналы және {k} файл',
      em_from_merged: 'Осы компьютердегі және {k} файлдағы сабақтар бойынша',
      lessons_title_merged: 'Осы компьютердегі және {k} файлдағы сабақтар',
      lessons_files_loaded: 'Жүктелді: {k} компьютерден {n} сабақ.',
      lessons_files_dups: 'Қайталанғандар есептелмеді: {n}.',
      lessons_files_note: 'Оқушылар компьютерлеріндегі журнал файлдары («Сынып қорытындысы» бөліміндегі «Журналды файлға сақтау» батырмасы). Тек осы бетте оқылады: осы компьютердің журналы өзгермейді.',
      lessons_file_json: '«{name}» файлы оқылмайды: ол бүлінген немесе JSON емес.',
      lessons_file_format: '«{name}» файлы — «Жол» журналы емес. «Сынып қорытындысы» бөліміндегі «Журналды файлға сақтау» батырмасымен сақталған файл керек.',
      lessons_file_version: '«{name}» файлы журналдың басқа нұсқасында сақталған — оны оқу мүмкін болмады.',
      lessons_file_empty: '«{name}» файлында сабақ жоқ.',
      log_files: 'Файлдардан журналдар қосылды: {n}',
      log_files_off: 'Қосылған журналдар алынып тасталды',
      demo_off: 'Үлгіні алып тастау',
      demo_flag: 'Үлгі — нақты деректер емес',
      demo_flag_note: 'Дайын сабақтары бар бес оқушы: есептер мен қате жауаптар «Жол» тексеру жинағынан алынған. Осы компьютердің журналына ештеңе жазылмады.',
      log_demo_lessons: 'Сабақтар үлгісі ашылды',
      log_demo_off: 'Сабақтар үлгісі алынып тасталды',
      plan_open: '5 минуттық жоспар',
      plan_eyebrow: 'келесі сабаққа',
      plan_title: '5 минуттық жоспар',
      plan_src: 'Дереккөз: {src}.',
      plan_src_file: 'сынып жауаптары ({name})',
      plan_src_lessons: 'осы компьютердегі сабақтар',
      plan_src_demo: 'сабақтар үлгісі',
      plan_src_files: 'файлдардағы журналдар: {k}',
      plan_errors: 'Сыныптың жиі кездесетін 3 қатесі',
      plan_question: 'Талқылауға сұрақ',
      plan_people: 'Кімге көбірек уақыт бөлу керек',
      plan_topics: 'Ертең нені қайталау керек',
      plan_pairs: 'Кім кіммен отырады',
      plan_nothing: 'Бұл деректерде мұндай жоқ.',
      plan_big: 'Үлкейту',
      log_plan: '5 минуттық жоспар ашылды',
      sheet_open: 'Басып шығаруға арналған парақ',
      sheet_title: 'Қайталауға арналған есептер',
      sheet_topics: 'Тақырыптар: {list}',
      sheet_date: 'Күні: {d}',
      sheet_name: 'Аты-жөні',
      sheet_answer: 'Жауабы:',
      sheet_key: 'Жауаптар кілті мұғалімде.',
      sheet_loading: 'Есептер жиналып жатыр…',
      sheet_src: 'Сынып жиі қателескен тақырыптар: {list}.',
      sheet_near: 'Оқу жинақтарында дәл осы тақырыптар бойынша есеп жоқ, сондықтан сол пәннің есептері алынды.',
      sheet_no_weak: 'Бұл деректерде қатесі бар тақырып жоқ, сондықтан парақ құрастыруға негіз жоқ.',
      sheet_no_tasks: 'Сынып қателескен тақырыптар бойынша оқу жинақтарында бұл тілде әзірге есеп жоқ. Парақ құрастырылмады.',
      sheet_err: 'Серверден есептер алынбады. «Жол» іске қосылғанын тексеріңіз.',
      log_sheet: 'Басып шығаруға арналған парақ құрастырылды',
      pairs_eyebrow: 'өзара көмек',
      pairs_title: 'Өзара көмек жұптары',
      pairs_lead: 'Кім кіммен отырады: тақырыпта қателескен оқушының қасына — осы деректерде бұл тақырып бойынша бәрі дұрыс және өзіне қолдау қажет емес сыныптасы. Бір көмекшіге — екі оқушыдан артық емес. Бұл тек ұсыныс, шешімді сіз қабылдайсыз.',
      pairs_none: 'Бұл деректер бойынша лайықты жұп жоқ: қате кеткен тақырыптар бойынша бәрін дұрыс шығарған және өзіне қолдау қажет емес сыныптас табылмады.',
      pairs_col_who: 'Оқушы',
      pairs_col_mate: 'Қасына отырады',
      pairs_col_topic: 'Тақырып',
      template: 'CSV шаблонын жүктеп алу',
      log_template: 'CSV шаблоны жүктеп алынды',
      key_open: 'Жауаптар кілті (тек мұғалімге)',
      key_title: 'Жауаптар кілті — тек мұғалімге арналған',
      key_print: 'Кілтті басып шығару',
      key_loading: 'Жауаптар алынып жатыр…',
      key_err: 'Серверден жауаптар алынбады. «Жол» іске қосылғанын тексеріңіз.',
      key_local: 'Жауаптар кілті тек «Жол» іске қосылған компьютерде ашылады (localhost мекенжайы): басқа құрылғыларға жауаптар берілмейді.',
      key_none: 'жинақта жоқ',
      log_print_key: 'Жауаптар кілті басып шығаруға жіберілді',
      print_title: 'Сынып бойынша қорытынды · Жол',
      names_hide: 'Аттарды жасыру',
      alias: '{i}-оқушы',
      log_names_on: 'Аттар жасырылды: орнына оқушылардың нөмірлері',
      log_names_off: 'Аттар қайта көрсетілді',
      next_title: 'Келесі сабаққа',
      print_meta: 'Дереккөз: {src}. Күні: {d}',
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
    input: null, // { body: Blob, name: string } — имя источника; тело — для сообщения об ошибке на новом языке
    student: null, // открытый ученик
    demoRaw: null, // пример занятий (web/teacher.demo.lessons.json) — только в памяти, в localStorage не пишется
    demoLessons: null, // он же в разобранном виде, как readLessons()
    files: [], // журналы из файлов других компьютеров: [{ name, device, lessons }] — только в памяти страницы
    fileErrors: [], // [{ name, error }] — файлы последнего выбора, которые не удалось прочитать
    journal: [], // [{ at: Date, key, args }]
    status: null, // строка состояния: { key, args, error } или { text, error, body } — см. setStatus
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
  function subjectName(key) {
    const k = 's_' + key;
    return I18N.ru[k] ? t(k) : key;
  }
  function langName(key) {
    const k = 'l_' + key;
    return I18N.ru[k] ? t(k) : key;
  }
  // ---------- Имена: «Скрыть имена» для проектора ----------
  // Вместо имени — «Ученик N» во всех блоках страницы (номер — по первому появлению в файле, затем в занятиях).
  // Выбор помнится до закрытия вкладки (sessionStorage); пока его нет, имена скрыты в режиме проектора.
  // Чистые функции плана и пар работают с настоящими именами; отчёт CSV — тоже с ними: это файл учителя.
  const NAMES_KEY = 'tutor.teacher.hideNames';
  let namesChoice = null;
  try {
    const v = sessionStorage.getItem(NAMES_KEY);
    namesChoice = v === '1' ? true : v === '0' ? false : null;
  } catch (e) {
    namesChoice = null;
  }
  let aliasCache = null;
  function namesHidden() {
    return namesChoice !== null ? namesChoice : document.documentElement.classList.contains('projector');
  }
  function aliasNumbers() {
    const map = new Map();
    const add = (n) => {
      const k = String(n || '').trim().toLocaleLowerCase();
      if (k && !map.has(k)) map.set(k, map.size + 1);
    };
    ((state.data && state.data.rows) || []).forEach((r) => add(r.student));
    lessonEntries().forEach((e) => add(e.student.name));
    return map;
  }
  function personName(key) {
    if (!key) return t('no_name');
    if (!namesHidden()) return key;
    if (!aliasCache) aliasCache = aliasNumbers();
    const k = String(key).trim().toLocaleLowerCase();
    if (!aliasCache.has(k)) aliasCache.set(k, aliasCache.size + 1);
    return t('alias', { i: aliasCache.get(k) });
  }
  // Копии данных для карты ошибок: имена в клетках — те же, что на странице.
  function shownData() {
    if (!state.data || !namesHidden()) return state.data;
    return Object.assign({}, state.data, {
      rows: (state.data.rows || []).map((r) => Object.assign({}, r, { student: r.student ? personName(r.student) : '' })),
    });
  }
  function shownLessons(list) {
    if (!namesHidden()) return list;
    return list.map((e) => Object.assign({}, e, {
      student: Object.assign({}, e.student, { name: e.student && e.student.name ? personName(e.student.name) : '' }),
    }));
  }
  function syncNamesButtons() {
    ['names-btn', 'plan-names'].forEach((id) => $(id).setAttribute('aria-pressed', String(namesHidden())));
  }
  function applyNames() {
    aliasCache = null;
    syncNamesButtons();
    if (state.data) render();
    renderLessons();
    renderJournal();
  }
  function toggleNames() {
    namesChoice = !namesHidden();
    try {
      sessionStorage.setItem(NAMES_KEY, namesChoice ? '1' : '0');
    } catch (e) {
      /* без сохранения: выбор действует до перезагрузки */
    }
    log(namesChoice ? 'log_names_on' : 'log_names_off');
    applyNames();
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
    drawStatus();
    reaskStatus();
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
        // имя ученика хранится как есть и показывается так, как сейчас на странице (или «Ученик N»)
        const args = j.args && 'who' in j.args ? { name: personName(j.args.who) } : j.args;
        return '<li><time datetime="' + j.at.toISOString() + '">' + hh + ':' + mm + ':' + ss + '</time><span>' + esc(t(j.key, args)) + '</span></li>';
      })
      .join('');
  }

  // ---------- Состояние загрузки ----------
  // Строка состояния хранится ключом словаря с параметрами, а не готовым текстом: applyLang перерисовывает
  // её на новом языке. Ошибку файла сервер присылает готовым текстом на языке запроса (text) — при смене
  // языка тот же файл (body) отправляется ещё раз с новым ui_lang, и строка берёт новый текст (reaskStatus).
  function setStatus(key, args, isError, extra) {
    state.status = key || (extra && extra.text) ? Object.assign({ key, args: args || null, error: !!isError }, extra) : null;
    drawStatus();
  }
  function drawStatus() {
    const s = state.status;
    const st = $('status');
    st.textContent = !s ? '' : s.text != null ? s.text : t(s.key, s.args);
    st.classList.toggle('error', !!(s && s.error));
  }
  async function reaskStatus() {
    const s = state.status;
    if (!s || !s.body) return;
    try {
      const res = await fetch('/class/check?ui_lang=' + state.lang, { method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: s.body });
      const data = await res.json();
      if (state.status === s && !res.ok && data && data.message) {
        s.text = data.message;
        drawStatus();
      }
    } catch (e) {
      /* остаётся прежний текст */
    }
  }
  function setBusy(busy, key, args, isError, extra) {
    $('loader').hidden = !busy;
    setStatus(key, args, isError, extra);
    ['pick', 'demo', 'export', 'file'].forEach((id) => {
      $(id).disabled = busy;
    });
    document.querySelector('main').setAttribute('aria-busy', String(busy));
    // проверка идёт долго (модель разбирает каждую запись): индикатор — в поле зрения
    if (busy) {
      const r = $('loader').getBoundingClientRect();
      if (r.top < 0 || r.bottom > window.innerHeight) $('loader').scrollIntoView({ block: 'center' });
    }
  }

  // Имя источника: имя файла как есть или ключ словаря ({ key }) — тогда переводится при смене языка.
  function fileLabel() {
    const n = state.input && state.input.name;
    return n && typeof n === 'object' ? t(n.key) : String(n || '');
  }
  // Новый файл не прочитался: отчёт, имя и «Скачать отчёт CSV» прошлого файла убираются, чтобы ошибка
  // не стояла над отчётом, который к выбранному файлу не относится.
  function clearReport() {
    state.data = null;
    state.input = null;
    state.student = null;
    $('file-name').textContent = '';
    $('report').hidden = true;
    $('student-card').hidden = true;
    $('empty').hidden = !$('lessons').hidden;
    renderErrmap();
    renderExtras();
  }
  async function check(body, name) {
    state.input = { body, name };
    // key — ключ словаря (сеть), msg — готовый текст сервера про сам файл
    const fail = (key, msg) => {
      clearReport();
      if (key) setBusy(false, key, null, true);
      else setBusy(false, null, null, true, { text: msg, body });
      log('log_error', { m: key ? t(key) : msg });
    };
    setBusy(true, 'checking');
    let res;
    try {
      res = await fetch('/class/check?ui_lang=' + state.lang, {
        method: 'POST',
        headers: { 'Content-Type': 'text/csv' },
        body,
      });
    } catch (e) {
      fail('err_network');
      return;
    }
    let data = null;
    try {
      data = await res.json();
    } catch (e) {
      data = null;
    }
    if (!res.ok || !data || !data.summary) {
      if (data && data.message) fail(null, data.message);
      else fail('err_network');
      return;
    }
    state.data = data;
    state.student = null;
    const s = data.summary;
    setBusy(false, 'done', { n: s.checked, t: s.total });
    log('log_checked', { n: s.checked, c: s.correct });
    $('empty').hidden = true;
    $('report').hidden = false;
    $('student-card').hidden = true;
    render();
    // Прокрутка — в следующем кадре: скелет ожидания (web/motion.js, высотой в экран) убирается
    // наблюдателем aria-busy уже после этого кода. Прокрутка до его удаления (плавная — особенно)
    // доезжает до старого места сводки и оказывается на высоту скелета ниже неё.
    requestAnimationFrame(() => {
      $('summary').focus({ preventScroll: true });
      $('summary').scrollIntoView({ block: 'start' });
    });
  }

  function takeFile(file) {
    if (!file) return;
    if (!/\.csv$/i.test(file.name) && !/csv|text\/plain|excel/i.test(file.type || '')) {
      setBusy(false, 'err_type', null, true);
      return;
    }
    log('log_file', { name: file.name });
    check(file, file.name);
  }

  async function loadDemo() {
    setBusy(true, 'checking');
    let text;
    try {
      const r = await fetch('/web/teacher.demo.csv');
      if (!r.ok) throw new Error(String(r.status));
      text = await r.text();
    } catch (e) {
      setBusy(false, 'err_network', null, true);
      return;
    }
    log('log_demo');
    check(new Blob([text], { type: 'text/csv' }), { key: 'demo_name' });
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
          '<li><div class="bar-head"><span>' + esc(nameOf(g.key)) + '</span><span>' +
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
      '<svg viewBox="0 0 180 180" role="img" aria-label="' + esc(t('donut_label', { c: s.correct, t: s.total })) + '">' +
      '<circle class="track" cx="90" cy="90" r="' + r + '" fill="none" stroke-width="16"/>' +
      '<circle class="value" cx="90" cy="90" r="' + r + '" fill="none" stroke-width="16" stroke-linecap="round" ' +
      'stroke-dasharray="' + on + ' ' + len.toFixed(2) + '" transform="rotate(-90 90 90)"/>' +
      // крупно — только число верных, «из скольких» — мелкой второй строкой: так подпись помещается в кольцо на обоих языках
      '<text class="big" x="90" y="96" text-anchor="middle">' + esc(t('donut_big', { c: s.correct, t: s.total })) + '</text>' +
      '<text class="small" x="90" y="118" text-anchor="middle">' + esc(t('donut_small', { c: s.correct, t: s.total })) + '</text></svg>';
  }

  function renderSummary(s) {
    renderDonut(s);
    const kpis = [
      ['total', s.total],
      ['correct', s.correct],
    ];
    if (s.skipped) kpis.push(['skipped', s.skipped]);
    $('kpis').innerHTML = kpis.map(([k, v]) => '<div><dt>' + esc(t(k)) + '</dt><dd>' + esc(v) + '</dd></div>').join('');
    $('by-subject').innerHTML = bars(s.by_subject, subjectName);
    $('by-language').innerHTML = bars(s.by_language, langName);
    // трудные темы: сначала те, где больше неверных ответов (одна ошибка в теме с одной записью — ниже)
    const wrongOf = (g) => g.total - g.correct;
    const topics = (s.by_topic || []).filter((g) => g.share < 1)
      .sort((a, b) => wrongOf(b) - wrongOf(a) || a.share - b.share || b.total - a.total);
    $('by-topic').innerHTML = bars(topics, topicKk, 5);
    $('by-topic').parentElement.hidden = topics.length === 0;
  }

  function renderErrors(s, rows) {
    const te = s.top_errors || { by: 'subject', items: [] };
    const items = (te.items || []).slice(0, 3);
    const wrong = rows.filter((r) => r.status === 'checked' && r.correct === false).length;
    $('errors').classList.toggle('is-empty', !items.length); // пустой блок не печатается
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
        // «3 из 8 ошибок» / «8 қатенің 3-еуі»: без процентов, только счёт
        const of = wrong ? t('err_of', { c: it.count, t: wrong, w: ruPlural(wrong, 'ошибки', 'ошибок', 'ошибок'), part: kkPart(it.count) }) : String(it.count);
        return '<li><span class="err-n">#' + (i + 1) + '</span><span class="err-key">' + esc(title) + '</span>' +
          (code ? '<span class="err-code">' + esc(code) + '</span>' : '') +
          '<span class="err-count">' + esc(of) + '</span></li>';
      })
      .join('');
  }

  // «Кому помочь первым»: меньшая доля верных — выше; при равной доле — у кого больше неверных.
  function helpOrder(students) {
    return students.slice().sort((a, b) => a.share - b.share || (b.total - b.correct) - (a.total - a.correct) ||
      String(a.key || '').localeCompare(String(b.key || '')));
  }
  // порог «Нужна поддержка» — как HELP_BELOW = 0.6 в app/classroom.py: верных меньше, чем 3 из 5
  function statusChip(st) {
    return st.needs_help
      ? '<span class="chip state support" title="' + esc(t('support_hint')) + '">' + esc(t('support')) + '</span>'
      : '<span class="chip state ok">' + esc(t('ok')) + '</span>';
  }

  function renderRating(students) {
    const list = helpOrder(students);
    $('rating').hidden = list.length === 0;
    $('help-first').innerHTML = list
      .map(
        (st) =>
          '<li' + (st.needs_help ? ' class="needs"' : '') + '><span class="who">' + esc(personName(st.key)) + '</span>' +
          '<span class="help-of">' + esc(t('help_of', { c: st.correct, t: st.total, abl: kkAbl(st.total) })) + '</span>' +
          statusChip(st) + '</li>',
      )
      .join('');
  }

  function renderStudents(students) {
    $('students').hidden = students.length === 0;
    $('students-body').innerHTML = students
      .map((st, i) => {
        const weak = (st.weak_subjects || []).length
          ? st.weak_subjects.map((k) => '<span class="subj">' + esc(subjectName(k)) + '</span>').join('<span class="visually-hidden">, </span>')
          : '<span class="muted">' + esc(t('no_weak')) + '</span>';
        const active = state.student === st.key ? ' class="active"' : '';
        return '<tr' + active + '><td class="name">' + esc(personName(st.key)) + '</td>' +
          // столбец уже называется «Верно» / «Дұрыс» (и подпись data-label на телефоне): в ячейке — только счёт
          '<td class="num" data-label="' + esc(t('col_result')) + '">' + esc(t('of', { c: st.correct, t: st.total })) + '</td>' +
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
    $('student-meta').textContent = t('student_meta', { c: st.correct, t: st.total });
    // занятия этого ученика (по имени) из журнала кабинета: пример, этот компьютер и файлы
    const me = String(st.key || '').trim().toLocaleLowerCase();
    const mine = me ? lessonEntries().filter((e) => e.student.name.toLocaleLowerCase() === me) : [];
    $('student-dyn').innerHTML = dynBlock(lessonDynamics(mine), false);
    $('records').innerHTML = rows
      .map((r) => {
        let verdict;
        if (r.status !== 'checked') verdict = '<span class="chip skip">' + esc(t('v_skip')) + '</span>';
        else if (r.correct) verdict = '<span class="chip ok">' + esc(t('v_ok')) + '</span>';
        else verdict = '<span class="chip support">' + esc(t('v_bad')) + '</span>';
        const meta = [subjectName(r.subject), topicKk(r.topic), langName(r.language)].filter(Boolean).map(esc).join(' · ');
        // текст задачи и разбор — на языке задачи: lang на элементе, чтобы экранный диктор читал их
        // с нужным произношением (заголовки и подписи — на языке интерфейса)
        const tl = r.language === 'kk' || r.language === 'ru' ? ' lang="' + r.language + '"' : '';
        let body = '';
        if (r.status === 'checked' && r.answer) {
          const a = r.answer;
          body =
            '<div class="rec-block"><h3>' + esc(t('diagnosis')) + '</h3><p' + tl + '>' + esc(a.diagnosis) + '</p></div>' +
            '<div class="rec-block"><h3>' + esc(t('steps')) + '</h3><ol' + tl + '>' +
            (a.hint_steps || []).map((h) => '<li>' + esc(h) + '</li>').join('') + '</ol></div>' +
            '<div class="rec-block"><h3>' + esc(t('question')) + '</h3><p' + tl + '>' + esc(a.check_question) + '</p></div>';
        } else if (r.reason_text) {
          body = '<p class="muted">' + esc(r.reason_text) + '</p>';
        }
        // Верный ответ из файла намеренно не выводится: в ответе API его и нет.
        return '<li><div class="rec-head">' + verdict + '<span>№' + esc(r.n) + '</span><span>' + meta + '</span></div>' +
          '<p class="rec-task"><span class="visually-hidden">' + esc(t('task')) + ': </span><span' + tl + '>' + esc(r.task) + '</span></p>' +
          '<p class="rec-answer">' + esc(t('student_answer')) + ': <b>' + esc(r.student_answer) + '</b></p>' + body + '</li>';
      })
      .join('');
    card.hidden = false;
  }

  function render() {
    const d = state.data;
    if (!d) return;
    aliasCache = null;
    const s = d.summary;
    $('file-name').textContent = fileLabel();
    renderSummary(s);
    renderErrors(s, d.rows || []);
    renderRating(s.students || []);
    renderStudents(s.students || []);
    renderStudentCard();
    renderErrmap();
    renderExtras();
  }

  function openStudent(i) {
    const st = state.data.summary.students[i];
    if (!st) return;
    state.student = st.key;
    log('log_student', { who: st.key });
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
  const ST_HARD = ['solvedAfter', 'unsolved', 'interrupted'];
  // прерванная задача трудная, если ученик успел дать хотя бы один ответ (он был неверным — иначе задача решена);
  // задача, которую ученик решает прямо сейчас (pureLive), — ещё без итога
  const isHard = (x, e, i) => ST_HARD.includes(x.status) && (x.status !== 'interrupted' || x.answers > 0) && !pureLive(e, i, x);

  // Тот же разбор, что в class.js: битую запись пропускаем, неизвестный исход (незаконченная задача
  // в черновике идущего занятия) считаем «прервана». lessonsBroken — журнал не читается целиком.
  let lessonsBroken = false;
  function readLessons() {
    return normalizeLessons(readLessonsRaw());
  }
  // Записи журнала этого компьютера как есть (с ответами и текстом задач) — для карты ошибок и слияния.
  function readLessonsRaw() {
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
    return cleanJournalLessons(v.entries);
  }
  function normalizeLessons(list) {
    const num = (x) => (typeof x === 'number' && isFinite(x) ? x : 0);
    return list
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
              answers: Array.isArray(x.answers) ? x.answers.length : 0,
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
    entries.forEach((e) => e.tasks.forEach((x, i) => {
      if (!isHard(x, e, i)) return;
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

  // Занятия для разделов кабинета: пример (если включён) или журнал этого компьютера.
  function lessonEntries() {
    return state.demoLessons || normalizeLessons(mergedLessons().lessons);
  }
  // Журнал этого компьютера + журналы из файлов (без повторов). Без файлов — просто журнал этого компьютера.
  function mergedLessons() {
    const local = readLessonsRaw();
    if (!state.files.length) return { lessons: local, added: 0, devices: 0, dups: 0 };
    let dev = '';
    try {
      dev = localStorage.getItem('tutor.device') || ''; // номер этого компьютера, если с него уже сохраняли файл
    } catch (e) {
      dev = '';
    }
    return mergeJournals({ device: dev, lessons: local }, state.files);
  }
  function renderLessons() {
    const sec = $('lessons');
    aliasCache = null;
    renderErrmap();
    renderExtras();
    renderStudentCard(); // «Было → стало» в карточке берёт те же занятия
    if (sec.hidden) return;
    const demo = !!state.demoLessons;
    const nf = fileCount();
    $('lessons-local').hidden = demo;
    $('lessons-local').textContent = nf ? t('lessons_files_src', { k: nf, w: ruPlural(nf, 'файл', 'файла', 'файлов') }) : t('lessons_local');
    $('lessons-files-add').hidden = demo;
    $('lessons-title').textContent = nf && !demo ? t('lessons_title_merged', { k: nf, w: ruPlural(nf, 'файла', 'файлов', 'файлов') }) : t('lessons_title');
    renderFilesBox(demo);
    $('lessons-demo').textContent = t(demo ? 'demo_off' : 'lessons_demo');
    $('lessons-demo').setAttribute('aria-pressed', String(demo));
    const entries = lessonEntries();
    const body = $('lessons-body');
    sec.classList.toggle('is-empty', !entries.length); // пустой раздел не печатается
    if (!entries.length) {
      body.innerHTML = '<div class="lessons-empty"><p class="lessons-empty-title">' + esc(t(lessonsBroken ? 'lessons_broken' : 'lessons_empty')) + '</p>' +
        '<p class="muted">' + esc(t('lessons_how')) + '</p><div class="lessons-empty-actions"><a class="btn-link" href="/">' + esc(t('lessons_open_tutor')) + ' →</a>' +
        '<button type="button" class="demo-lessons-btn">' + esc(t('lessons_demo')) + '</button></div></div>';
      return;
    }
    const s = lessonsSummary(entries);
    const kpis = [['lessons_students', s.people.length]];
    if (entries.length !== s.people.length) kpis.push(['lessons_sessions', entries.length]);
    kpis.push(['lessons_tasks', s.tasks.length]);
    let html = demo ? '<p class="demo-flag">' + esc(t('demo_flag')) + '</p>' : '';
    html += '<dl class="kpis lessons-kpis">' + kpis.map(([k, v]) => '<div><dt>' + esc(t(k)) + '</dt><dd>' + esc(v) + '</dd></div>').join('') +
      '<div class="period"><dt>' + esc(t('lessons_period')) + '</dt><dd>' + esc(fmtPeriod(s.from, s.to)) + '</dd></div></dl>';
    html += '<ul class="st-row">' + s.cols.map((st) => '<li class="st-' + st + '"><b>' + s.count(s.tasks, st) + '</b> ' + esc(stLabel(st)) + '</li>').join('') + '</ul>';
    html += '<h3>' + esc(t('lessons_hard')) + '</h3><p class="muted small">' + esc(t('lessons_hard_lead2')) + '</p>';
    html += s.hardList.length
      ? '<ol class="hard-list">' + s.hardList.map((h) => '<li><span class="hard-topic">' + esc(h.topic) + '</span><span class="hard-n">' +
          esc(t('lessons_hard_item', { n: h.n, wn: ruPlural(h.n, 'задача', 'задачи', 'задач'), s: h.who.size,
            w: ruPlural(h.who.size, 'ученик', 'ученика', 'учеников') })) + '</span><span class="muted hard-by">' +
          esc(ST_HARD.filter((st) => h.by[st]).map((st) => stLabel(st) + ': ' + h.by[st]).join(', ')) + '</span></li>').join('') + '</ol>'
      : '<p class="muted">' + esc(t('lessons_hard_none2')) + '</p>';
    html += '<h3>' + esc(t('lessons_by_student')) + '</h3><div class="table-wrap"><table class="students-table lessons-table"><thead><tr>' +
      '<th scope="col">' + esc(t('col_student')) + '</th><th scope="col" class="num">' + esc(t('lessons_col_tasks')) + '</th>' +
      s.cols.map((st) => '<th scope="col" class="num">' + esc(stLabel(st)) + '</th>').join('') + '</tr></thead><tbody>' +
      s.people.map((p) => '<tr><td class="name">' + esc(personName(p.name)) + (p.group ? ' <span class="muted">· ' + esc(p.group) + '</span>' : '') +
        (p.sessions > 1 ? ' <span class="muted">· ' + esc(t('lessons_col_sessions')) + ': ' + p.sessions + '</span>' : '') +
        (p.draft ? ' <span class="chip live">' + esc(t('lessons_draft')) + '</span>' : '') + '</td>' +
        '<td class="num" data-label="' + esc(t('lessons_col_tasks')) + '">' + p.tasks.length + '</td>' +
        s.cols.map((st) => { const n = s.count(p.tasks, st); return '<td class="num' + (n ? '' : ' zero') + '" data-label="' + esc(stLabel(st)) + '">' + n + '</td>'; }).join('') +
        '</tr>').join('') + '</tbody></table></div>';
    if (entries.some((e) => e.draft)) html += '<p class="muted small">' + esc(t('lessons_draft_note')) + '</p>';
    html += '<div class="dyn">' + dynBlock(lessonDynamics(entries), true) + '</div>';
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

  // ---------- «Было → стало»: задачи с первой попытки по занятиям ----------
  // Чистая функция без DOM: тест запускает этот блок в node.
  /* dynamics:begin */
  const DYN_MIN = 3; // график — только когда у ученика законченных занятий не меньше трёх
  // Занятия → ученики (имя + группа, как в таблице «Ученики») со списком законченных занятий по времени:
  // { started, first — задач решено с первой попытки, total — всего задач }. Идущее занятие (draft) не берём:
  // его итог ещё меняется.
  function lessonDynamics(entries) {
    const people = new Map();
    (Array.isArray(entries) ? entries : []).forEach((e) => {
      if (!e || e.draft || !Array.isArray(e.tasks) || !e.tasks.length) return;
      const who = e.student && typeof e.student === 'object' ? e.student : {};
      const name = String(who.name || '').trim();
      const group = String(who.group || '').trim();
      const k = name.toLocaleLowerCase() + '|' + group.toLocaleLowerCase();
      const p = people.get(k) || { name, group, points: [] };
      p.points.push({
        started: Number(e.started) || 0,
        first: e.tasks.filter((x) => x && x.status === 'solvedFirst').length,
        total: e.tasks.length,
      });
      people.set(k, p);
    });
    return [...people.values()].map((p) => {
      p.points.sort((a, b) => a.started - b.started);
      p.ready = p.points.length >= DYN_MIN;
      return p;
    });
  }
  /* dynamics:end */

  // Мини-график одного ученика: inline SVG, точки и линия. По горизонтали — номер занятия,
  // над точкой — сколько задач решено с первой попытки. Шкала — от 0 до наибольшего числа задач в занятии.
  function dynChart(p) {
    const pts = p.points;
    const n = pts.length;
    const W = 300;
    const H = 140;
    const L = 26;
    const R = 14;
    const T = 22;
    const B = 28;
    const max = Math.max(1, ...pts.map((x) => x.total));
    const x = (i) => L + (n === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (n - 1));
    const y = (v) => T + (H - T - B) * (1 - v / max);
    const every = n <= 10 ? 1 : Math.ceil(n / 8); // подписи не наползают друг на друга
    const showLabel = (i) => i === 0 || i === n - 1 || i % every === 0;
    const name = personName(p.name);
    const said = pts.map((q, i) => t('dyn_point', { i: i + 1, d: fmtDay(q.started), c: q.first, t: q.total })).join(' ');
    const aria = t('dyn_aria', { name, points: said, a: pts[0].first, b: pts[n - 1].first });
    let svg = '<svg class="dyn-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(aria) + '">';
    [0, max].forEach((v) => {
      svg += '<line class="dyn-grid" x1="' + L + '" x2="' + (W - R + 4) + '" y1="' + y(v) + '" y2="' + y(v) + '"/>' +
        '<text class="dyn-axis" x="' + (L - 6) + '" y="' + (y(v) + 4) + '" text-anchor="end">' + v + '</text>';
    });
    svg += '<polyline class="dyn-line" points="' + pts.map((q, i) => x(i).toFixed(1) + ',' + y(q.first).toFixed(1)).join(' ') + '"/>';
    pts.forEach((q, i) => {
      const cx = x(i).toFixed(1);
      const cy = y(q.first).toFixed(1);
      svg += '<circle class="dyn-dot" cx="' + cx + '" cy="' + cy + '" r="4"/>';
      if (showLabel(i)) {
        svg += '<text class="dyn-val" x="' + cx + '" y="' + (y(q.first) - 9).toFixed(1) + '" text-anchor="middle">' + q.first + '</text>' +
          '<text class="dyn-axis" x="' + cx + '" y="' + (H - 8) + '" text-anchor="middle">№' + (i + 1) + '</text>';
      }
    });
    svg += '</svg>';
    return '<figure class="dyn-fig"><figcaption><b>' + esc(name) + '</b>' + (p.group ? ' <span class="muted">· ' + esc(p.group) + '</span>' : '') +
      '</figcaption>' + svg + '<p class="muted small dyn-dates">' +
      esc(t('dyn_dates', { a: fmtDay(pts[0].started), n, b: fmtDay(pts[n - 1].started) })) + '</p></figure>';
  }
  // Блок «Было → стало» для списка учеников: графики у тех, у кого не меньше трёх занятий,
  // остальные — одной строкой. withNames=false — строка без имён (карточка одного ученика).
  function dynBlock(list, withNames) {
    const ready = list.filter((p) => p.ready);
    const wait = list.filter((p) => !p.ready);
    let html = '<h3>' + esc(t('dyn_title')) + '</h3>';
    if (ready.length) html += '<p class="muted small">' + esc(t('dyn_lead')) + '</p><div class="dyn-list">' + ready.map(dynChart).join('') + '</div>';
    if (!ready.length || (wait.length && !withNames)) html += '<p class="muted dyn-wait">' + esc(t('dyn_wait')) + '</p>';
    else if (wait.length) html += '<p class="muted dyn-wait">' + esc(t('dyn_wait_names', { names: wait.map((p) => personName(p.name)).join(', ') })) + '</p>';
    return html;
  }

  // ---------- Отчёт CSV и печать: файлы (шаблон и отчёт) собираются в браузере ----------
  function saveFile(text, name) {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  /* template:begin */
  // Шаблон своей таблицы: латинские колонки, «;» (так сохраняет Excel с русской локалью), BOM для Excel
  // и две строки-примера — верный ответ и неверный (13 → 1011 вместо 1101: цифры в обратном порядке).
  const TEMPLATE_CSV = '\uFEFF' + [
    'student;task;correct_answer;student_answer;topic;subject',
    'Айгерим;Резисторы 4 Ом и 6 Ом соединены последовательно. Найдите общее сопротивление цепи в омах.;10;10;последовательное соединение резисторов;physics',
    'Нұрлан;13 ондық санын екілік санау жүйесіне аударыңыз.;1101;1011;перевод из десятичной системы в двоичную;informatics',
  ].join('\r\n') + '\r\n';
  /* template:end */
  function downloadTemplate() {
    saveFile(TEMPLATE_CSV, state.lang === 'kk' ? 'zhauaptar-shablony.csv' : 'shablon-otvetov.csv');
    log('log_template');
  }

  // Отчёт CSV — из уже полученных данных, без повторной проверки.
  // Те же колонки, подписи и порядок, что у report_csv в app/classroom.py (подписи — LABELS там же), плюс
  // доля верных числом в процентах: по ней таблицу можно отсортировать. Тексты разбора — те, что на экране.
  // «;», CRLF и BOM: Excel с русской локалью открывает файл двойным щелчком. Тест запускает блок в node.
  /* csv:begin */
  const CSV_LABELS = {
    ru: {
      n: '№', id: 'id', student: 'Ученик', subject: 'Предмет', topic: 'Тема', language: 'Язык', task: 'Задача',
      student_answer: 'Ответ ученика', correct: 'Верно', yes: 'да', no: 'нет', diagnosis: 'Разбор репетитора',
      hints: 'Подсказки', check_question: 'Проверочный вопрос', skipped: 'не проверено', summary: 'Итого',
      checked: 'Проверено', correct_count: 'Верных', share: 'Доля верных', share_pct: 'Доля верных, %',
      total: 'Всего', by_subject: 'По предметам', by_topic: 'По темам', by_language: 'По языкам',
      top_errors: 'Частые ошибки', error_type: 'Тип ошибки', count: 'Сколько раз', students: 'Ученики',
      needs_help: 'Нужна поддержка', lang_ru: 'русский', lang_kk: 'казахский', math: 'математика',
      physics: 'физика', chemistry: 'химия', informatics: 'информатика',
      reason_empty: 'пустое условие или верный ответ', reason_not_object: 'запись не является объектом',
      reason_not_text: 'ученик, тема или тип ошибки — не текст',
    },
    kk: {
      n: '№', id: 'id', student: 'Оқушы', subject: 'Пән', topic: 'Тақырып', language: 'Тіл', task: 'Есеп',
      student_answer: 'Оқушының жауабы', correct: 'Дұрыс', yes: 'иә', no: 'жоқ', diagnosis: 'Репетитор талдауы',
      hints: 'Кеңестер', check_question: 'Тексеру сұрағы', skipped: 'тексерілмеді', summary: 'Қорытынды',
      checked: 'Тексерілді', correct_count: 'Дұрыс жауаптар', share: 'Дұрыс жауап үлесі',
      share_pct: 'Дұрыс жауап үлесі, %', total: 'Барлығы', by_subject: 'Пәндер бойынша',
      by_topic: 'Тақырыптар бойынша', by_language: 'Тілдер бойынша', top_errors: 'Жиі кездесетін қателер',
      error_type: 'Қате түрі', count: 'Саны', students: 'Оқушылар', needs_help: 'Қолдау керек',
      lang_ru: 'орыс тілі', lang_kk: 'қазақ тілі', math: 'математика', physics: 'физика', chemistry: 'химия',
      informatics: 'информатика', reason_empty: 'есеп немесе дұрыс жауап бос', reason_not_object: 'жазба объект емес',
      reason_not_text: 'оқушы, тақырып немесе қате түрі — мәтін емес',
    },
  };
  // ячейка не становится формулой в Excel (как safe_cell на сервере); кавычки — только где нужно
  function csvCell(v) {
    let s = String(v === null || v === undefined ? '' : v);
    if (/^[=@\t\r]/.test(s) || (/^[+-]/.test(s) && !/^[+-]\d+(?:[.,]\d+)?$/.test(s))) s = "'" + s;
    return /[;"\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  // data — ответ /class/check; ui — 'ru' | 'kk'; names.topic(тема) и names.error(код) — подписи, как на экране;
  // pct: false — без колонки процентов (ровно как серверный отчёт)
  function reportCsv(data, ui, names, pct) {
    const L = CSV_LABELS[ui === 'kk' ? 'kk' : 'ru'];
    const withPct = pct !== false;
    const label = (k) => (Object.prototype.hasOwnProperty.call(L, k) ? L[k] : k);
    const topic = (x) => (names && names.topic ? names.topic(String(x || '')) : String(x || ''));
    const errName = (k) => (names && names.error ? names.error(k) : k);
    const ofTotal = (c, n) => (ui === 'kk' ? n + ' ішінен ' + c : c + ' из ' + n);
    const ofErrors = (c, w) => (ui === 'kk' ? w + ' қатенің ішінен ' + c
      : c + ' из ' + w + ' ' + (w % 10 === 1 && w % 100 !== 11 ? 'ошибки' : 'ошибок'));
    const percent = (c, n) => (n ? Math.round((100 * c) / n) : 0);
    const lines = [];
    const row = (...cells) => lines.push(cells.map(csvCell).join(';'));
    const has = (v) => v !== null && v !== undefined;
    const s = data.summary;
    row(L.n, L.id, L.student, L.subject, L.topic, L.language, L.task, L.student_answer, L.correct, L.diagnosis,
      L.hints, L.check_question);
    (data.rows || []).forEach((r) => {
      if (r.status !== 'checked') {
        row(r.n, has(r.id) ? r.id : '', has(r.student) ? r.student : '', label(r.subject || ''), topic(r.topic),
          r.language ? label('lang_' + r.language) : '', has(r.task) ? r.task : '',
          has(r.student_answer) ? r.student_answer : '', L.skipped, label('reason_' + r.reason), '', '');
        return;
      }
      const a = r.answer || {};
      row(r.n, r.id, r.student, label(r.subject), topic(r.topic), label('lang_' + r.language), r.task, r.student_answer,
        r.correct ? L.yes : L.no, a.diagnosis, (a.hint_steps || []).join(' | '), a.check_question);
    });
    const tail = (c, n) => (withPct ? [percent(c, n)] : []);
    row();
    row(L.summary);
    row(L.total, s.total);
    row(L.checked, s.checked);
    row(L.correct_count, s.correct);
    row(L.share, ofTotal(s.correct, s.checked));
    if (withPct) row(L.share_pct, percent(s.correct, s.checked));
    [['by_subject', L.subject, label], ['by_topic', L.topic, topic], ['by_language', L.language, (k) => label('lang_' + k)]]
      .forEach(([key, title, fmt]) => {
        let groups = s[key] || [];
        if (!groups.length) return;
        // как в кабинете: тема с одной записью не попадает в начало «самых трудных»
        if (key === 'by_topic') groups = groups.slice().sort((a, b) => (a.total < 2) - (b.total < 2));
        row();
        row(L[key]);
        row(title, L.total, L.correct_count, L.share, ...(withPct ? [L.share_pct] : []));
        groups.forEach((g) => row(fmt(g.key), g.total, g.correct, ofTotal(g.correct, g.total), ...tail(g.correct, g.total)));
      });
    const te = s.top_errors || { items: [] };
    if ((te.items || []).length) {
      row();
      row(L.top_errors);
      row(te.by === 'error_type' ? L.error_type : L.subject, L.count);
      te.items.forEach((e) => row(te.by === 'error_type' ? errName(e.key) : label(e.key), ofErrors(e.count, te.wrong)));
    }
    if ((s.students || []).length) {
      row();
      row(L.students);
      row(L.student, L.total, L.correct_count, L.share, ...(withPct ? [L.share_pct] : []), L.needs_help);
      s.students.forEach((st) => row(st.key, st.total, st.correct, ofTotal(st.correct, st.total),
        ...tail(st.correct, st.total), st.needs_help ? L.yes : L.no));
    }
    return '﻿' + lines.map((l) => l + '\r\n').join('');
  }
  /* csv:end */
  function exportCsv() {
    if (!state.data) return;
    const ui = state.lang === 'kk' ? 'kk' : 'ru';
    const csv = reportCsv(state.data, ui, {
      topic: (x) => (ui === 'kk' && x ? (window.TOPIC_KK || {})[x] || x : x),
      error: (k) => ((window.ERROR_TYPE_NAME || {})[ui] || {})[k] || k,
    });
    saveFile(csv, (ui === 'kk' ? 'synyp-qorytyndysy' : 'otchet-klassa') + '.csv');
    log('log_export');
  }

  // ---------- План на 5 минут и пары взаимопомощи: чистые функции ----------
  // Без DOM и состояния страницы: на входе { rows, top_errors, students } из /class/check и/или
  // { entries } — занятия; на выходе только имена и темы из этих данных. Тест запускает этот блок в node.
  /* pure:begin */
  const PURE_HARD = ['solvedAfter', 'unsolved', 'interrupted'];
  function pureAnswers(x) {
    return Array.isArray(x.answers) ? x.answers.length : Number(x.answers) || 0;
  }
  // Идущее занятие (черновик class.js): последняя задача, записанная «прервана», ещё решается — на сайте
  // она «идёт разбор». Итога у неё нет: в «Где класс ошибался чаще», план и пары она не попадает.
  function pureLive(e, i, x) {
    return !!(e && e.draft) && x.status === 'interrupted' && i === ((e && e.tasks) || []).length - 1;
  }
  // задача занятия с трудностью: решена после подсказок, не решена или прервана после неверного ответа
  function pureHard(x, e, i) {
    return PURE_HARD.includes(x.status) && (x.status !== 'interrupted' || pureAnswers(x) > 0) && !pureLive(e, i, x);
  }
  // Ученик → тема → сколько записей/задач с ошибкой (bad) и верных (good).
  // Верно: запись файла с correct=true или задача занятия, решённая с первой попытки.
  function topicFacts(data) {
    const facts = new Map();
    const add = (name, subject, topic, ok) => {
      name = String(name || '').trim();
      topic = String(topic || '').trim();
      if (!name || !topic) return;
      const k = name.toLocaleLowerCase();
      const p = facts.get(k) || { name, topics: new Map() };
      const tp = p.topics.get(topic) || { subject: String(subject || ''), bad: 0, good: 0 };
      if (ok) tp.good++;
      else tp.bad++;
      p.topics.set(topic, tp);
      facts.set(k, p);
    };
    ((data && data.rows) || []).forEach((r) => {
      if (r && r.status === 'checked' && typeof r.correct === 'boolean') add(r.student, r.subject, r.topic, r.correct);
    });
    ((data && data.entries) || []).forEach((e) => (e.tasks || []).forEach((x, i) => {
      const name = e.student && e.student.name;
      if (x.status === 'solvedFirst') add(name, x.subject, x.topic, true);
      else if (pureHard(x, e, i)) add(name, x.subject, x.topic, false);
    }));
    return facts;
  }
  // Кому уделить время: ученики с ошибками (по файлу и занятиям вместе), меньшая доля верных — выше.
  // У кого ошибок нет, в список не попадает. Не больше PLAN_PEOPLE человек: это приоритет, а не весь класс.
  const PLAN_PEOPLE = 3;
  const PLAN_TOPICS = 3;
  function priority(data) {
    const list = [...topicFacts(data).values()].map((p) => {
      let good = 0;
      let bad = 0;
      p.topics.forEach((tp) => { good += tp.good; bad += tp.bad; });
      return { name: p.name, good, bad };
    }).filter((p) => p.bad > 0);
    list.sort((a, b) => a.good / (a.good + a.bad) - b.good / (b.good + b.bad) || b.bad - a.bad || a.name.localeCompare(b.name));
    return list.slice(0, PLAN_PEOPLE).map((p) => p.name);
  }
  // Пары: ученику с ошибкой в теме — одноклассник, у которого по этой теме есть верные и нет неверных,
  // который сам не в «Нужна поддержка» и не в списке «Кому уделить время». У помощника — не больше 2 подопечных.
  // Нет такого одноклассника — пары нет.
  const PAIR_MAX = 2;
  function pairs(data) {
    const people = [...topicFacts(data).values()].sort((a, b) => a.name.localeCompare(b.name));
    const busy = new Set(priority(data).map((n) => n.toLocaleLowerCase()));
    ((data && data.students) || []).forEach((st) => { if (st && st.needs_help) busy.add(String(st.key || '').trim().toLocaleLowerCase()); });
    const needs = [];
    people.forEach((p) => p.topics.forEach((tp, topic) => { if (tp.bad) needs.push({ p, topic, subject: tp.subject }); }));
    needs.sort((a, b) => a.topic.localeCompare(b.topic) || a.p.name.localeCompare(b.p.name));
    const load = new Map(); // помощник → подопечные
    const out = [];
    needs.forEach(({ p, topic, subject }) => {
      const mates = people.filter((q) => {
        const tp = q !== p && q.topics.get(topic);
        if (!tp || tp.good === 0 || tp.bad > 0 || busy.has(q.name.toLocaleLowerCase())) return false;
        const mine = load.get(q.name) || new Set();
        return mine.has(p.name) || mine.size < PAIR_MAX;
      });
      if (!mates.length) return;
      const size = (q) => (load.get(q.name) || new Set()).size;
      mates.sort((a, b) => size(a) - size(b) || a.name.localeCompare(b.name));
      const already = mates.find((q) => (load.get(q.name) || new Set()).has(p.name));
      const mate = already || mates[0];
      load.set(mate.name, (load.get(mate.name) || new Set()).add(p.name));
      const same = out.find((o) => o.who === p.name && o.mate === mate.name);
      if (same) same.topics.push({ topic, subject });
      else out.push({ who: p.name, mate: mate.name, topics: [{ topic, subject }] });
    });
    return out.sort((a, b) => a.who.localeCompare(b.who) || a.mate.localeCompare(b.mate));
  }
  // Темы с ошибками: неверные записи файла + трудные задачи занятий; сверху — где ошибок больше.
  // Ими пользуются «План на 5 минут» и «Листок для печати».
  function weakTopics(data) {
    const topics = new Map();
    const bump = (topic, subject) => {
      topic = String(topic || '').trim();
      if (!topic) return;
      const h = topics.get(topic) || { topic, subject: String(subject || ''), n: 0 };
      h.n++;
      topics.set(topic, h);
    };
    ((data && data.rows) || []).forEach((r) => {
      if (r && r.status === 'checked' && r.correct === false) bump(r.topic, r.subject);
    });
    ((data && data.entries) || []).forEach((e) => (e.tasks || []).forEach((x, i) => { if (pureHard(x, e, i)) bump(x.topic, x.subject); }));
    return [...topics.values()].sort((a, b) => b.n - a.n || a.topic.localeCompare(b.topic));
  }
  // План на 5 минут: три частые ошибки (вопрос для обсуждения — только из записей на языке интерфейса data.lang;
  // на другом языке вопрос не берётся), кому уделить время (до PLAN_PEOPLE имён) и до PLAN_TOPICS тем на повтор.
  // Если у ошибок с вопросом (их не меньше двух) вопрос один и тот же — он возвращается один раз в question,
  // а у ошибок пустой: на странице он стоит над списком, а не повторяется в каждой ошибке.
  // errorNames — подписи типов ошибок (ERROR_TYPE_NAME).
  function plan(data) {
    const rows = ((data && data.rows) || []).filter((r) => r && r.status === 'checked');
    const names = (data && data.errorNames) || {};
    const lang = data && data.lang;
    const wrong = rows.filter((r) => r.correct === false);
    const errors = [];
    const seen = new Set();
    const te = data && data.top_errors;
    if (te && te.by === 'error_type') {
      (te.items || []).forEach((it) => {
        const bad = wrong.filter((r) => r.error_type === it.key);
        if (errors.length >= 3 || !bad.length) return;
        const withTopic = bad.find((r) => r.topic) || bad[0];
        const withQ = bad.find((r) => r.answer && String(r.answer.check_question || '').trim() && r.language === lang);
        errors.push({
          name: names[it.key] || '',
          topic: String(withTopic.topic || ''),
          subject: String(withTopic.subject || ''),
          question: withQ ? String(withQ.answer.check_question).trim() : '',
        });
        if (withTopic.topic) seen.add(String(withTopic.topic));
      });
    }
    const topicList = weakTopics(data);
    topicList.forEach((h) => {
      if (errors.length < 3 && !seen.has(h.topic)) {
        errors.push({ name: '', topic: h.topic, subject: h.subject, question: '' });
        seen.add(h.topic);
      }
    });
    let question = '';
    const asked = errors.filter((e) => e.question);
    if (asked.length > 1 && asked.every((e) => e.question === asked[0].question)) {
      question = asked[0].question;
      errors.forEach((e) => { e.question = ''; });
    }
    return {
      errors, question, people: priority(data),
      topics: topicList.slice(0, PLAN_TOPICS).map((h) => ({ topic: h.topic, subject: h.subject })),
    };
  }
  /* pure:end */

  // ---------- Журналы с других компьютеров: чистые функции ----------
  // Файл пишет web/class.js (exportJournal, «Сохранить журнал в файл»). Без DOM: тест запускает этот блок в node.
  /* journal:begin */
  const JOURNAL_STATUSES = ['solvedFirst', 'solvedNoHints', 'solvedAfter', 'solvedRepeat', 'unsolved', 'skipped', 'interrupted'];
  // Записи журнала → проверенный вид (как clean в class.js): битые пропускаем, лишние поля не берём,
  // неизвестный исход — «прервана», у старых записей нет уверенности (c, w) — так и остаётся.
  function cleanJournalLessons(list) {
    const s = (v) => (v === null || v === undefined ? '' : String(v));
    const n = (v) => (typeof v === 'number' && isFinite(v) ? v : 0);
    const obj = (v) => v && typeof v === 'object' && !Array.isArray(v);
    return (Array.isArray(list) ? list : [])
      .filter((e) => obj(e) && Array.isArray(e.tasks) && e.tasks.some(obj) && n(e.started))
      .map((e) => {
        const who = obj(e.student) ? e.student : {};
        return {
          student: { name: s(who.name).trim(), group: s(who.group).trim() },
          started: n(e.started),
          ended: n(e.ended) || n(e.started),
          draft: !!e.draft,
          tasks: e.tasks.filter(obj).map((x) => ({
            subject: s(x.subject), topic: s(x.topic), language: s(x.language), task: s(x.task),
            status: JOURNAL_STATUSES.includes(x.status) ? x.status : 'interrupted',
            answers: (Array.isArray(x.answers) ? x.answers : []).filter(obj).map((a) => {
              const o = { t: s(a.t), ex: !!a.ex };
              if (['sure', 'think', 'guess'].includes(a.c) && !o.ex) {
                o.c = a.c;
                if (a.w === true) o.w = true;
              }
              return o;
            }),
            takeaway: s(x.takeaway).trim(), unclear: s(x.unclear).trim(),
          })),
        };
      });
  }
  // Текст файла → { ok, device, lessons } или { ok: false, error: 'json' | 'format' | 'version' | 'empty' }.
  function parseJournal(text) {
    let v = null;
    try {
      v = JSON.parse(String(text == null ? '' : text).replace(/^\uFEFF/, ''));
    } catch (e) {
      return { ok: false, error: 'json' };
    }
    if (!v || typeof v !== 'object' || Array.isArray(v) || v.format !== 'zhol-journal') return { ok: false, error: 'format' };
    if (v.version !== 1) return { ok: false, error: 'version' };
    const device = typeof v.device === 'string' ? v.device.trim().slice(0, 40) : '';
    if (!device || !Array.isArray(v.lessons)) return { ok: false, error: 'format' };
    const lessons = cleanJournalLessons(v.lessons);
    if (!lessons.length) return { ok: false, error: 'empty' };
    return { ok: true, device, lessons, skipped: v.lessons.length - lessons.length };
  }
  // Журнал этого компьютера + журналы из файлов. Одно занятие — компьютер + начало + имя: тот же файл,
  // добавленный дважды, или два файла с одного компьютера не задваивают занятие. Из двух копий берём
  // законченную, потом более позднюю; копия этого компьютера — всегда своя (она самая свежая).
  // added — сколько занятий пришло из файлов, devices — со скольких компьютеров, dups — сколько повторов не учтено.
  function mergeJournals(local, files) {
    const key = (dev, e) => dev + '|' + e.started + '|' + e.student.name.trim().toLocaleLowerCase();
    const map = new Map();
    const localDev = String((local && local.device) || '') || '\u0000local';
    cleanJournalLessons(local && local.lessons).forEach((e) => map.set(key(localDev, e), { e, dev: localDev, file: false }));
    let dups = 0;
    (Array.isArray(files) ? files : []).forEach((f) => {
      const dev = String((f && f.device) || '');
      if (!dev) return;
      cleanJournalLessons(f.lessons).forEach((e) => {
        const k = key(dev, e);
        const prev = map.get(k);
        if (!prev) {
          map.set(k, { e, dev, file: true });
          return;
        }
        dups++;
        const better = prev.file && ((prev.e.draft && !e.draft) || (prev.e.draft === e.draft && e.ended > prev.e.ended));
        if (better) map.set(k, { e, dev, file: true });
      });
    });
    const all = [...map.values()].sort((a, b) => a.e.started - b.e.started || a.dev.localeCompare(b.dev));
    const fromFiles = all.filter((x) => x.file);
    return {
      lessons: all.map((x) => x.e),
      added: fromFiles.length,
      devices: new Set(fromFiles.map((x) => x.dev)).size,
      dups,
    };
  }
  /* journal:end */

  // ---------- Журналы из файлов на странице: только в памяти, журнал этого компьютера не меняется ----------
  async function addJournalFiles(list) {
    const files = Array.from(list || []);
    if (!files.length) return;
    const read = await Promise.all(files.map((f) =>
      f.text().then((text) => ({ name: f.name, res: parseJournal(text) }), () => ({ name: f.name, res: { ok: false, error: 'json' } }))));
    state.fileErrors = [];
    let n = 0;
    read.forEach(({ name, res }) => {
      if (res.ok) {
        state.files.push({ name, device: res.device, lessons: res.lessons, sig: JSON.stringify([res.device, res.lessons]) });
        n++;
      } else state.fileErrors.push({ name, error: res.error });
    });
    if (n && state.demoLessons) {
      state.demoRaw = null;
      state.demoLessons = null;
    }
    log('log_files', { n });
    renderLessons();
  }
  /* Сколько разных файлов загружено: тот же журнал, добавленный ещё раз, — повтор, а не новый файл
     (его занятия и так не учитываются дважды — см. mergeJournals) */
  function fileCount() {
    return new Set(state.files.map((f) => f.sig)).size;
  }
  function removeJournalFiles() {
    state.files = [];
    state.fileErrors = [];
    log('log_files_off');
    renderLessons();
    $('lessons-files-add').focus();
  }
  const FILE_ERRORS = { json: 'lessons_file_json', format: 'lessons_file_format', version: 'lessons_file_version', empty: 'lessons_file_empty' };
  function renderFilesBox(demo) {
    const box = $('lessons-files-box');
    const has = state.files.length > 0;
    box.hidden = demo || (!has && !state.fileErrors.length);
    if (box.hidden) return;
    let html = '';
    if (has) {
      const m = mergedLessons();
      html += '<p class="lessons-files-msg">' + esc(t('lessons_files_loaded', {
        n: m.added, k: m.devices,
        wn: ruPlural(m.added, 'занятие', 'занятия', 'занятий'), wk: ruPlural(m.devices, 'компьютера', 'компьютеров', 'компьютеров'),
      })) + (m.dups ? ' <span class="muted">' + esc(t('lessons_files_dups', { n: m.dups })) + '</span>' : '') + '</p>';
    }
    if (state.fileErrors.length) {
      html += '<ul class="lessons-files-errors">' + state.fileErrors.map((x) => '<li>' + esc(t(FILE_ERRORS[x.error] || FILE_ERRORS.json, { name: x.name })) + '</li>').join('') + '</ul>';
    }
    if (has) html += '<button type="button" class="no-print" id="lessons-files-off">' + esc(t('lessons_files_remove')) + '</button>';
    $('lessons-files-status').innerHTML = html;
  }

  // ---------- Пример занятий, план и пары на странице ----------
  // Пример — web/teacher.demo.lessons.json: только в памяти страницы, журнал tutor.class не трогается.
  async function showDemoLessons() {
    let v = null;
    try {
      const r = await fetch('/web/teacher.demo.lessons.json');
      if (!r.ok) throw new Error(String(r.status));
      v = await r.json();
    } catch (e) {
      setBusy(false, 'err_network', null, true);
      return;
    }
    // время в файле — минуты от начала последнего дня примера (он «прошёл» за последний час);
    // отрицательное — прошлые дни: по ним в карточке ученика рисуется «Было → стало»
    const t0 = Date.now() - 60 * 60000;
    state.demoRaw = (v.entries || []).map((e) => ({
      student: e.student,
      started: t0 + e.start_min * 60000,
      ended: t0 + e.end_min * 60000,
      tasks: e.tasks,
    }));
    state.demoLessons = normalizeLessons(state.demoRaw);
    log('log_demo_lessons');
    openLessons();
  }
  function hideDemoLessons() {
    state.demoRaw = null;
    state.demoLessons = null;
    log('log_demo_off');
    renderLessons();
    const btn = $('lessons').hidden ? $('local') : $('lessons-demo');
    btn.focus();
  }
  // Данные для плана и пар: ответ /class/check и занятия, если раздел занятий открыт.
  function planInput() {
    const d = state.data;
    return {
      rows: d ? d.rows || [] : [],
      top_errors: d ? d.summary.top_errors : null,
      students: d ? d.summary.students || [] : [],
      entries: $('lessons').hidden ? [] : lessonEntries(),
      errorNames: ((window.ERROR_TYPE_NAME || {})[state.lang]) || {},
      lang: state.lang,
    };
  }
  function hasPlanData(inp) {
    return inp.rows.length > 0 || inp.entries.length > 0;
  }
  // Карта ошибок: при примере занятий она строится по примеру, а не по журналу этого компьютера.
  function renderErrmap() {
    const EM = window.ErrMap;
    if (!EM) return;
    const open = !$('lessons').hidden;
    if (!open || (!state.demoRaw && !state.files.length && !namesHidden())) {
      EM.teacher(shownData(), open);
      return;
    }
    // пример занятий, журнал этого компьютера вместе с журналами из файлов или имена скрыты
    EM.teacher(shownData(), false);
    const ui = (window.UI && window.UI[state.lang]) || {};
    const kids = [];
    if (state.demoRaw) {
      const flag = document.createElement('p');
      flag.className = 'demo-flag';
      flag.textContent = t('demo_flag');
      kids.push(flag);
    }
    const raw = state.demoRaw || mergedLessons().lessons;
    const nf = fileCount();
    const title = !state.demoRaw && nf ? t('em_from_merged', { k: nf, w: ruPlural(nf, 'файла', 'файлов', 'файлов') }) : ui.emFromLessons;
    kids.push(EM.render(EM.fromLessons(shownLessons(raw)), { title, lead: ui.emLeadLessons, note: ui.emNoteLessons, emptyHow: ui.emEmptyLessons }));
    $('errmap-body').append(...kids);
    $('errmap').hidden = false;
  }
  const cap = (s) => String(s || '').charAt(0).toLocaleUpperCase() + String(s || '').slice(1);
  function topicLine(x) {
    const ui = (window.UI && window.UI[state.lang]) || {};
    const subj = (ui.subjects || {})[x.subject] || '';
    return (subj ? subj + ': ' : '') + topicKk(x.topic);
  }
  function pairsHtml(list) {
    return '<div class="pairs-cols" aria-hidden="true"><span>' + esc(t('pairs_col_who')) + '</span><span></span><span>' +
      esc(t('pairs_col_mate')) + '</span><span>' + esc(t('pairs_col_topic')) + '</span></div><ul class="pairs-list">' + list.map((p) =>
      '<li><span class="pair-who" data-label="' + esc(t('pairs_col_who')) + '">' + esc(personName(p.who)) + '</span>' +
      '<span class="pair-arrow" aria-hidden="true">→</span>' +
      '<span class="pair-mate" data-label="' + esc(t('pairs_col_mate')) + '">' + esc(personName(p.mate)) + '</span>' +
      '<span class="pair-topic" data-label="' + esc(t('pairs_col_topic')) + '">' + p.topics.map((x) => esc(topicLine(x))).join('<br>') + '</span></li>').join('') + '</ul>';
  }
  function renderPairs(inp) {
    const sec = $('pairs');
    sec.hidden = !hasPlanData(inp);
    if (sec.hidden) return;
    const list = pairs(inp);
    sec.classList.toggle('is-empty', !list.length); // без пар блок не печатается
    const flag = state.demoLessons && inp.entries.length ? '<p class="demo-flag">' + esc(t('demo_flag')) + '</p>' : '';
    $('pairs-body').innerHTML = flag + (list.length
      ? pairsHtml(list)
      : '<p class="muted">' + esc(t('pairs_none')) + '</p>');
  }
  // Откуда данные плана и отчёта: файл класса, пример занятий, этот компьютер, журналы из файлов.
  function sources(inp) {
    const src = [];
    if (state.data) src.push(t('plan_src_file', { name: fileLabel() }));
    if (inp.entries.length && state.demoLessons) src.push(t('plan_src_demo'));
    else if (inp.entries.length) {
      if (!state.files.length || readLessonsRaw().length) src.push(t('plan_src_lessons'));
      if (state.files.length) src.push(t('plan_src_files', { k: fileCount() }));
    }
    return src;
  }
  // Шапка печатного отчёта: название, источник и дата (на экране не видна).
  function renderPrintHead() {
    $('print-title').textContent = t('print_title');
    $('print-meta').textContent = t('print_meta', { src: sources(planInput()).join(' + '), d: fmtDay(Date.now()) });
  }
  function renderPlan() {
    const inp = planInput();
    const p = plan(inp);
    const src = sources(inp);
    const none = '<p class="muted">' + esc(t('plan_nothing')) + '</p>';
    let html = state.demoLessons && inp.entries.length ? '<p class="demo-flag">' + esc(t('demo_flag')) + '</p>' : '';
    html += '<p class="muted plan-src">' + esc(t('plan_src', { src: src.join(' + ') })) + '</p>';
    html += '<section class="plan-block"><h3>' + esc(t('plan_errors')) + '</h3>' + (p.errors.length
      ? (p.question ? '<p class="plan-q plan-q-shared"><span class="plan-q-label">' + esc(t('plan_question')) + ':</span> ' + esc(p.question) + '</p>' : '') +
        // у ошибки — подпись (или тема) и тема; вопрос — только свой, если он есть и не общий для всех
        '<ol class="plan-errors">' + p.errors.map((e) => '<li><p class="plan-err-name">' + esc(cap(e.name || topicLine(e))) + '</p>' +
          (e.name && e.topic ? '<p class="muted">' + esc(topicLine(e)) + '</p>' : '') +
          (e.question ? '<p class="plan-q"><span class="plan-q-label">' + esc(t('plan_question')) + ':</span> ' + esc(e.question) + '</p>' : '') +
          '</li>').join('') + '</ol>'
      : none) + '</section>';
    html += '<section class="plan-block"><h3>' + esc(t('plan_people')) + '</h3>' + (p.people.length
      ? '<ul class="plan-people">' + p.people.map((n) => '<li>' + esc(personName(n)) + '</li>').join('') + '</ul>' : none) + '</section>';
    html += '<section class="plan-block"><h3>' + esc(t('plan_topics')) + '</h3>' + (p.topics.length
      ? '<ul class="plan-topics">' + p.topics.map((x) => '<li>' + esc(topicLine(x)) + '</li>').join('') + '</ul>' : none) + '</section>';
    const pl = pairs(inp);
    if (pl.length) html += '<section class="plan-block"><h3>' + esc(t('plan_pairs')) + '</h3>' + pairsHtml(pl) + '</section>';
    $('plan-body').innerHTML = html;
  }
  let planFrom = null;
  function openPlan() {
    planFrom = document.activeElement;
    renderPlan();
    $('plan').hidden = false;
    document.body.classList.add('plan-open');
    $('plan').scrollTop = 0;
    $('plan').focus();
    log('log_plan');
  }
  function closePlan() {
    $('plan').hidden = true;
    document.body.classList.remove('plan-open');
    if (planFrom && planFrom.focus) planFrom.focus();
  }
  // ---------- Листок для печати ----------
  // 5–6 задач по темам, где класс чаще ошибался. Условия — из GET /courses/{name}/tasks:
  // этот API не отдаёт верных ответов, поэтому их нет и на листке (ключ — у учителя).
  const SHEET_MAX = 6;
  const sheetCache = new Map();
  async function getJson(url) {
    if (sheetCache.has(url)) return sheetCache.get(url);
    const r = await fetch(url);
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const v = await r.json();
    sheetCache.set(url, v);
    return v;
  }
  // По очереди из каждой группы, пока не наберётся max: так в листок попадают разные темы.
  function roundRobin(groups, max) {
    const out = [];
    const seen = new Set();
    for (let i = 0; out.length < max; i++) {
      let any = false;
      for (const g of groups) {
        const x = g[i];
        if (!x) continue;
        any = true;
        const k = (x.course || '') + '|' + x.id;
        if (seen.has(k) || out.length >= max) continue;
        seen.add(k);
        out.push(x);
      }
      if (!any) break;
    }
    return out;
  }
  // Задачи пакета, разложенные по темам (по одной на тему за круг).
  function byTopic(list) {
    const m = new Map();
    list.forEach((x) => { if (!m.has(x.topic)) m.set(x.topic, []); m.get(x.topic).push(x); });
    return roundRobin([...m.values()], list.length);
  }
  async function collectSheet(weak, lang) {
    const courses = await getJson('/courses');
    const q = (name, topic) => '/courses/' + encodeURIComponent(name) + '/tasks?lang=' + lang + (topic ? '&topic=' + encodeURIComponent(topic) : '');
    // у задачи — имя пакета: по нему и id ключ ответов находит её на сервере
    const fromCourse = async (name, topic) => (await getJson(q(name, topic))).map((x) => Object.assign({ course: name }, x));
    const groups = [];
    for (const w of weak) {
      const c = courses.find((x) => (x.topics || []).includes(w.topic));
      if (c) groups.push(await fromCourse(c.name, w.topic));
    }
    let tasks = roundRobin(groups, SHEET_MAX);
    let near = false;
    if (!tasks.length) {
      // точных тем нет: задачи пакетов того же предмета, что и темы с ошибками
      const subjects = [...new Set(weak.map((w) => w.subject).filter(Boolean))];
      const alt = [];
      for (const s of subjects) {
        for (const c of courses.filter((x) => x.subject === s)) alt.push(byTopic(await fromCourse(c.name, '')));
      }
      tasks = roundRobin(alt, SHEET_MAX);
      near = tasks.length > 0;
    }
    return { tasks, near };
  }
  function sheetTopic(x) {
    return state.lang === 'kk' ? x.topic_kk || x.topic : x.topic;
  }
  let sheetFrom = null;
  let sheetRun = 0;
  async function renderSheet() {
    const run = ++sheetRun;
    const body = $('sheet-body');
    const st = $('sheet-status');
    $('sheet-print').disabled = true;
    resetSheetKey();
    body.innerHTML = '';
    const weak = weakTopics(planInput());
    if (!weak.length) {
      st.textContent = '';
      body.innerHTML = '<p class="sheet-msg">' + esc(t('sheet_no_weak')) + '</p>';
      return;
    }
    st.textContent = t('sheet_loading');
    let res;
    try {
      res = await collectSheet(weak, state.lang === 'kk' ? 'kk' : 'ru');
    } catch (e) {
      if (run !== sheetRun) return;
      st.textContent = '';
      body.innerHTML = '<p class="sheet-msg">' + esc(t('sheet_err')) + '</p>';
      return;
    }
    if (run !== sheetRun) return;
    const src = '<p class="muted no-print sheet-src">' + esc(t('sheet_src', { list: weak.slice(0, 5).map(topicLine).join('; ') })) + '</p>';
    if (!res.tasks.length) {
      st.textContent = '';
      body.innerHTML = src + '<p class="sheet-msg">' + esc(t('sheet_no_tasks')) + '</p>';
      return;
    }
    st.textContent = '';
    const topics = [...new Set(res.tasks.map(sheetTopic))];
    const date = fmtDay(Date.now()); // дд.мм.гггг на обоих языках (kk-KZ в браузере даёт 2026-12-10)
    const lines = '<div class="sheet-lines" aria-hidden="true"><span></span><span></span></div>';
    body.innerHTML = src +
      (res.near ? '<p class="muted no-print sheet-near">' + esc(t('sheet_near')) + '</p>' : '') +
      '<div class="sheet-head">' +
        '<p class="sheet-topics">' + esc(t('sheet_topics', { list: topics.join('; ') })) + '</p>' +
        '<p class="sheet-meta"><span>' + esc(t('sheet_date', { d: date })) + '</span>' +
        '<span class="sheet-name">' + esc(t('sheet_name')) + ': <span class="sheet-fill" aria-hidden="true"></span></span></p>' +
      '</div>' +
      '<ol class="sheet-tasks">' + res.tasks.map((x) =>
        '<li><p class="sheet-task">' + esc(x.task) + '</p>' +
        '<p class="sheet-ans">' + esc(t('sheet_answer')) + '</p>' + lines + '</li>').join('') + '</ol>' +
      '<p class="sheet-key">' + esc(t('sheet_key')) + '</p>';
    $('sheet-print').disabled = false;
    sheetTasks = res.tasks;
    $('sheet-key-open').disabled = false;
  }
  function openSheet() {
    sheetFrom = document.activeElement;
    $('sheet').hidden = false;
    document.body.classList.add('sheet-open');
    $('sheet').scrollTop = 0;
    $('sheet').focus();
    log('log_sheet');
    renderSheet();
  }
  function closeSheet() {
    sheetRun++;
    resetSheetKey();
    $('sheet').hidden = true;
    document.body.classList.remove('sheet-open');
    if (sheetFrom && sheetFrom.focus) sheetFrom.focus();
  }

  // ---------- Ключ ответов к листку (только учителю) ----------
  // Верные ответы — только к задачам этого листка и только по кнопке: POST /courses/answer-key отвечает
  // на компьютере, где запущен «Жол» (с телефона ученика по адресу школьной сети — 403, app/courses_api.py).
  // Ключ печатается отдельной страницей («Печать ключа»); «Печать» листка ключ не печатает (teacher.css).
  let sheetTasks = [];
  let keyRun = 0;
  function resetSheetKey() {
    keyRun++;
    sheetTasks = [];
    $('sheet-key-box').hidden = true;
    $('sheet-key-body').innerHTML = '';
    $('sheet-key-status').textContent = '';
    $('sheet-key-open').disabled = true;
    $('sheet-key-open').setAttribute('aria-expanded', 'false');
    $('sheet-key-print').disabled = true;
    document.body.classList.remove('print-key');
  }
  // начало условия — чтобы сверить строку ключа с задачей листка
  function shortTask(text) {
    const one = String(text || '').replace(/\s+/g, ' ').trim();
    return one.length > 90 ? one.slice(0, 89).trimEnd() + '…' : one;
  }
  async function toggleSheetKey() {
    const box = $('sheet-key-box');
    const btn = $('sheet-key-open');
    if (!box.hidden) {
      box.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
      return;
    }
    box.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    box.scrollIntoView({ block: 'start' });
    if ($('sheet-key-body').childElementCount) return;
    const run = ++keyRun;
    const tasks = sheetTasks.slice();
    const st = $('sheet-key-status');
    st.textContent = t('key_loading');
    let list = null;
    let local = true;
    try {
      const r = await fetch('/courses/answer-key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tasks: tasks.map((x) => ({ course: x.course, id: x.id })) }),
      });
      if (r.status === 403) local = false;
      else if (r.ok) list = await r.json();
    } catch (e) {
      list = null;
    }
    if (run !== keyRun) return;
    if (!Array.isArray(list)) {
      st.textContent = t(local ? 'key_err' : 'key_local');
      return;
    }
    const by = new Map(list.map((k) => [k.course + '|' + k.id, k.correct_answer]));
    st.textContent = '';
    $('sheet-key-body').innerHTML =
      '<p class="key-meta">' + esc(t('sheet_title')) + ' · ' + esc(t('sheet_date', { d: fmtDay(Date.now()) })) + '</p>' +
      '<ol class="key-list">' + tasks.map((x) => {
        const ans = by.get(x.course + '|' + x.id);
        return '<li><span class="key-task">' + esc(shortTask(x.task)) + '</span>' +
          (ans ? '<b class="key-ans">' + esc(ans) + '</b>' : '<span class="muted key-ans">' + esc(t('key_none')) + '</span>') + '</li>';
      }).join('') + '</ol>';
    $('sheet-key-print').disabled = false;
  }
  function printSheetKey() {
    document.body.classList.add('print-key');
    log('log_print_key');
    window.print();
  }
  // после печати ключа обычная печать (Ctrl+P) снова печатает листок, а не ключ
  window.addEventListener('afterprint', () => document.body.classList.remove('print-key'));
  // дата в шапке печатного отчёта — на момент печати
  window.addEventListener('beforeprint', renderPrintHead);

  // Всё, что строится из файла и занятий вместе: плашка примера, кнопка плана, пары.
  function renderExtras() {
    const inp = planInput();
    renderPrintHead();
    $('demo-banner').hidden = !(state.demoLessons && !$('lessons').hidden);
    $('class-actions').hidden = !hasPlanData(inp);
    $('next').hidden = !hasPlanData(inp);
    syncSticky();
    if (!$('sheet').hidden) {
      if (hasPlanData(inp)) renderSheet();
      else closeSheet();
    }
    renderPairs(inp);
    if (!$('plan').hidden) {
      if (hasPlanData(inp)) renderPlan();
      else closePlan();
    }
  }

  // ---------- События ----------
  document.querySelectorAll('.lang button').forEach((b) => b.addEventListener('click', () => setLang(b.dataset.lang)));
  $('pick').addEventListener('click', () => $('file').click());
  $('template').addEventListener('click', downloadTemplate);
  $('demo').addEventListener('click', loadDemo);
  // Меню разделов: ссылка на раздел, которого сейчас нет на странице (нет данных), скрыта
  function syncNav() {
    document.querySelectorAll('.nav a[href^="#"]').forEach((a) => {
      const sec = document.getElementById(a.getAttribute('href').slice(1));
      a.hidden = !!sec && !!sec.closest('[hidden]');
    });
  }
  new MutationObserver(syncNav).observe(document.querySelector('main'),
    { attributes: true, attributeFilter: ['hidden'], subtree: true });
  syncNav();
  $('local').addEventListener('click', () => openLessons());
  $('lessons-demo').addEventListener('click', () => (state.demoLessons ? hideDemoLessons() : showDemoLessons()));
  $('lessons-body').addEventListener('click', (e) => { if (e.target.closest('.demo-lessons-btn')) showDemoLessons(); });
  $('demo-off').addEventListener('click', hideDemoLessons);
  $('lessons-files-add').addEventListener('click', () => $('lessons-files').click());
  $('lessons-files').addEventListener('change', (e) => {
    addJournalFiles(e.target.files).finally(() => { e.target.value = ''; });
  });
  $('lessons-files-status').addEventListener('click', (e) => { if (e.target.closest('#lessons-files-off')) removeJournalFiles(); });
  $('plan-open').addEventListener('click', openPlan);
  $('plan-open-end').addEventListener('click', openPlan);
  $('sheet-open-end').addEventListener('click', openSheet);
  $('names-btn').addEventListener('click', toggleNames);
  $('plan-names').addEventListener('click', toggleNames);
  // проектор включили или выключили (web/projector.js): без выбора учителя имена следуют за ним
  let projOn = document.documentElement.classList.contains('projector');
  new MutationObserver(() => {
    const on = document.documentElement.classList.contains('projector');
    if (on === projOn) return;
    projOn = on;
    if (namesChoice === null) applyNames();
    syncSticky();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  $('plan-close').addEventListener('click', closePlan);
  $('sheet-open').addEventListener('click', openSheet);
  $('sheet-close').addEventListener('click', closeSheet);
  $('sheet-print').addEventListener('click', () => { document.body.classList.remove('print-key'); log('log_print'); window.print(); });
  $('sheet-key-open').addEventListener('click', toggleSheetKey);
  $('sheet-key-print').addEventListener('click', printSheetKey);
  $('plan-print').addEventListener('click', () => { log('log_print'); window.print(); });
  $('plan-big').addEventListener('click', () => {
    const on = !$('plan').classList.contains('plan-big');
    $('plan').classList.toggle('plan-big', on);
    $('plan-big').setAttribute('aria-pressed', String(on));
  });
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
  // план и листок — модальные (aria-modal): Tab и Shift+Tab ходят по кругу внутри
  function trapTab(e, modal) {
    const items = [...modal.querySelectorAll('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
      .filter((x) => !x.disabled && x.getClientRects().length);
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1], cur = document.activeElement;
    const outside = !modal.contains(cur) || cur === modal;
    if (e.shiftKey && (cur === first || outside)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (cur === last || outside)) { e.preventDefault(); first.focus(); }
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !$('sheet').hidden) closeSheet();
    else if (e.key === 'Escape' && !$('plan').hidden) closePlan();
    else if (e.key === 'Escape' && state.student != null) closeStudent();
    else if (e.key === 'Tab' && !$('sheet').hidden) trapTab(e, $('sheet'));
    else if (e.key === 'Tab' && !$('plan').hidden) trapTab(e, $('plan'));
  });
  $('export').addEventListener('click', exportCsv);
  $('print').addEventListener('click', () => {
    log('log_print');
    window.print();
  });

  // ---------- Высота липкой шапки → отступ прокрутки ----------
  // Переходы по меню, к сводке и к карточке ученика останавливаются под шапкой: scroll-padding-top
  // в teacher.css берёт её фактическую высоту (--stick-h). Высота меняется с шириной окна, языком
  // (меню переносится) и режимом проектора.
  // --stick-h — шапка и (на широком экране) липкая панель плана: под ними не прячется заголовок раздела
  function syncSticky() {
    const top = document.querySelector('.topbar');
    const h = Math.round(top ? top.getBoundingClientRect().height : 0);
    const bar = $('class-actions');
    const stuck = !bar.hidden && getComputedStyle(bar).position === 'sticky';
    const b = stuck ? Math.round(bar.getBoundingClientRect().height) : 0;
    const root = document.documentElement.style;
    root.setProperty('--hdr-h', h + 'px');
    root.setProperty('--stick-h', h + b + 'px');
  }
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(syncSticky);
    if (document.querySelector('.topbar')) ro.observe(document.querySelector('.topbar'));
    ro.observe($('class-actions'));
  }
  window.addEventListener('resize', syncSticky);

  syncNamesButtons();
  applyLang();
  syncSticky();
  if (location.hash === '#lessons') openLessons();
})();
