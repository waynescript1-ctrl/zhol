// Живой разбор: отправляет запись в POST /tutor и печатает ответ в «терминал».
// Значки под таймером считает браузер (простая проверка, не серверная): JSON разобран и поля на месте,
// верный ответ не встречается в тексте как отдельное значение, язык — по казахским буквам.
(function () {
  "use strict";

  // примеры из data/check.csv приходят с сервера (GET /demo/live-examples) без верного ответа:
  // для них страница шлёт в POST /tutor пару source="check", id=N, ответ подставляет сервер
  var EXAMPLES = [];
  var current = null;  // выбранный пример; null — своя задача, верный ответ вписывает ведущий
  // тексты интерфейса; казахские термины — как на главной (web/phrases.js).
  // Страницей управляет ведущий (учитель): он выбирает пример или вписывает запись с верным ответом,
  // поэтому подписи и подсказки обращаются к нему на «сіз»; заголовок «өзіңді тексер» над вопросом
  // обращён к ученику и остаётся на «сен», как в тренажёре.
  var T = {
    ru: {
      title: "Жол — живой разбор", hud: "Живой разбор", offline: "офлайн",
      skip: "К содержанию", navAria: "Разделы", navBack: "← К репетитору", navPractice: "Тренажёр",
      navTeacher: "Кабинет учителя", langAria: "Язык интерфейса",
      inputAria: "Запись ученика", termAria: "Ответ репетитора", examples: "готовые примеры",
      subject: "предмет", taskLang: "язык задачи", optRu: "ru · русский", task: "задача",
      correct: "верный ответ", student: "ответ ученика", show: "показать", hide: "скрыть", run: "разобрать",
      math: "математика", physics: "физика", chemistry: "химия", informatics: "информатика",
      request: "запрос POST /tutor",
      note: "Значки: JSON разобран и поля на месте; верный ответ не встречается в тексте как отдельное значение (для примера проверяет сервер, для своей задачи — браузер); язык — по казахским буквам ә ғ қ ң ө ұ ү һ і.",
      hiddenAns: "скрыт на сервере",
      idleWide: "Выберите пример слева или впишите свою задачу и нажмите «разобрать».",
      idleNarrow: "Выберите пример выше или впишите свою задачу и нажмите «разобрать».",
      thinking: "> репетитор думает…",
      backend: "бэкенд: ", noServer: "сервер: нет связи", pending: "сервер: …",
      errNoAnswer: "Сервер не отвечает", errNoLink: "нет связи",
      startHint: "Запустите сервис из папки проекта:", openHint: "и откройте http://localhost:8000/web/live.html",
      notJson: "Ответ не похож на JSON нужного формата:",
      bJsonOk: "JSON", bJsonBad: "JSON не разобран", bLeakOk: "утечки нет", bLeakBad: "в тексте есть верный ответ",
      bLangOk: "язык ", bLangBad: function (want, seen) { return "язык: ждали " + want + ", вижу " + seen; }
    },
    kk: {
      title: "Жол — тікелей талдау", hud: "Тікелей талдау", offline: "офлайн",
      skip: "Мазмұнға өту", navAria: "Бөлімдер", navBack: "← Репетиторға", navPractice: "Жаттықтырғыш",
      navTeacher: "Мұғалім кабинеті", langAria: "Интерфейс тілі",
      inputAria: "Оқушының жазбасы", termAria: "Репетитордың жауабы", examples: "дайын мысалдар",
      subject: "пән", taskLang: "есептің тілі", optRu: "ru · орысша", task: "есептің шарты",
      correct: "дұрыс жауап", student: "оқушының жауабы", show: "көрсету", hide: "жасыру", run: "талдау",
      math: "математика", physics: "физика", chemistry: "химия", informatics: "информатика",
      request: "POST /tutor сұрауы",
      note: "Белгілер: JSON оқылды және өрістер орнында; дұрыс жауап мәтінде жеке мән ретінде кездеспейді (мысалды сервер, өз есебіңізді браузер тексереді); тіл қазақ әріптері бойынша анықталады: ә ғ қ ң ө ұ ү һ і.",
      hiddenAns: "серверде жасырын",
      idleWide: "Сол жақтан мысал таңдаңыз немесе өз есебіңізді жазып, «Талдау» батырмасын басыңыз.",
      idleNarrow: "Жоғарыдан мысал таңдаңыз немесе өз есебіңізді жазып, «Талдау» батырмасын басыңыз.",
      thinking: "> репетитор ойланып жатыр…",
      backend: "бэкенд: ", noServer: "сервер: байланыс жоқ", pending: "сервер: …",
      errNoAnswer: "Сервер жауап бермеді", errNoLink: "байланыс жоқ",
      startHint: "Қызметті жоба қалтасынан іске қосыңыз:", openHint: "содан кейін http://localhost:8000/web/live.html ашыңыз",
      notJson: "Жауап қажетті JSON форматына сәйкес емес:",
      bJsonOk: "JSON", bJsonBad: "JSON оқылмады", bLeakOk: "жауап ашылмады", bLeakBad: "мәтінде дұрыс жауап бар",
      bLangOk: "тіл ", bLangBad: function (want, seen) { return "тіл: " + want + " күтілді, " + seen + " шықты"; }
    }
  };
  function storedUi() {
    var q = new URLSearchParams(location.search).get("lang");
    if (q === "kk" || q === "ru") return q;
    try { return JSON.parse(localStorage.getItem("tutor.ui")) === "kk" ? "kk" : "ru"; } catch (e) { return "ru"; }
  }
  var ui = storedUi();
  var narrow = window.matchMedia ? window.matchMedia("(max-width: 900px)") : {matches: false};
  function t(k) { return T[ui][k]; }
  var HEAD = {
    ru: {diag: "в чём ошибка", steps: "подсказки", q: "проверь себя"},
    kk: {diag: "қате неде", steps: "кеңестер", q: "өзіңді тексер"}
  };
  var API = location.protocol === "file:" ? "http://localhost:8000" : "";
  var KK = /[әғқңөұүһіӘҒҚҢӨҰҮҺІ]/;
  var CYR = /[а-яёА-ЯЁ]/;
  var GLYPHS = "ABCDEFGHJKLMNPRSTUVXYZ0123456789#%&*+<>/\\=";
  var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var $ = function (id) { return document.getElementById(id); };
  var out = $("out"), ms = $("ms"), form = $("form"), go = $("go");
  var run = 0;  // номер текущего запуска: новый запрос обрывает печать старого
  var server = {state: "pending", name: ""};  // для подписи в шапке при смене языка
  var shown = null;     // что сейчас в «терминале» без ответа модели: idle / offline / thinking
  var lastBadges = null;

  function wait(t) { return new Promise(function (r) { setTimeout(r, still ? 0 : t); }); }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  // печать с курсором; невидимый хвост держит раскладку, текст не прыгает
  function type(p, text, cps, id) {
    if (still) { p.textContent = text; return Promise.resolve(); }
    var shown = document.createTextNode(""), cur = el("span", "cur"), rest = el("span", "rest", text);
    p.textContent = "";
    p.append(shown, cur, rest);
    var i = 0, step = Math.max(1, Math.round(text.length / 120));
    return new Promise(function (done) {
      (function tick() {
        if (id !== run) return done();
        i = Math.min(text.length, i + step);
        shown.data = text.slice(0, i);
        rest.textContent = text.slice(i);
        if (i < text.length) setTimeout(tick, 1000 / cps);
        else { cur.remove(); rest.remove(); done(); }
      })();
    });
  }

  // шифр-проявление заголовка: случайные знаки по одному встают на место
  function scramble(p, text, dur, id) {
    if (still) { p.textContent = text; return Promise.resolve(); }
    var t0 = performance.now();
    return new Promise(function (done) {
      (function frame(now) {
        if (id !== run) return done();
        var k = Math.min(1, (now - t0) / dur), fixed = Math.floor(k * text.length), s = "";
        for (var i = 0; i < text.length; i++) {
          var c = text[i];
          s += (i < fixed || c === " ") ? c : GLYPHS[(Math.random() * GLYPHS.length) | 0];
        }
        p.textContent = s;
        if (k < 1) requestAnimationFrame(frame); else done();
      })(t0);
    });
  }

  function norm(s) { return String(s).toLowerCase().replace(/,/g, ".").replace(/\s+/g, ""); }

  // верный ответ как отдельное значение: «6» не находится внутри «16», «0.6» или «192.168»
  function leaked(text, answer) {
    var a = norm(answer);
    if (!a) return false;
    var esc = a.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp("(^|[^\\d.])" + esc + "(?!\\d|\\.\\d)").test(norm(text));
  }

  function badge(node, ok, text) {
    node.textContent = (ok ? "✓ " : "✗ ") + text;
    node.classList.toggle("bad", !ok);
  }

  function badges(b) {
    lastBadges = b;
    badge($("bJson"), b.jsonOk, b.jsonOk ? t("bJsonOk") : t("bJsonBad"));
    badge($("bLeak"), !b.leak, b.leak ? t("bLeakBad") : t("bLeakOk"));
    badge($("bLang"), b.seen === b.lang, b.seen === b.lang ? t("bLangOk") + b.lang : t("bLangBad")(b.lang, b.seen));
  }

  function showServer() {
    $("backend").textContent = server.state === "ok" ? t("backend") + server.name :
      server.state === "off" ? t("noServer") : t("pending");
  }

  // подсказка «слева» верна только на широком экране; на узком колонки стоят друг под другом
  function idle() {
    shown = {kind: "idle"};
    out.textContent = "";
    var p = el("p", "idle");
    p.append(el("span", "", narrow.matches ? t("idleNarrow") : t("idleWide")), el("span", "cur"));
    out.append(p);
  }

  // detail: "" — без пояснения, true — «нет связи», строка — как есть (например, HTTP 500)
  function offline(detail) {
    shown = {kind: "offline", detail: detail};
    out.textContent = "";
    out.append(el("p", "err", t("errNoAnswer") + (detail ? " (" + (detail === true ? t("errNoLink") : detail) + ")." : ".")));
    out.append(el("p", "wait", t("startHint")));
    out.append(el("code", "", "make serve"));
    out.append(el("p", "wait", t("openHint")));
    server.state = "off";
    showServer();
  }

  function thinking() {
    shown = {kind: "thinking"};
    out.textContent = "";
    var w = el("p", "wait", t("thinking"));
    w.append(el("span", "cur"));
    out.append(w);
  }

  // язык интерфейса; язык ответа репетитора задаёт поле «язык задачи», от переключателя он не зависит
  function applyUi() {
    document.documentElement.lang = ui;
    document.title = t("title");
    document.querySelectorAll("[data-t]").forEach(function (n) { n.textContent = t(n.dataset.t); });
    document.querySelectorAll("[data-t-aria]").forEach(function (n) { n.setAttribute("aria-label", t(n.dataset.tAria)); });
    $("reveal").textContent = $("correct").type === "password" ? t("show") : t("hide");
    document.querySelectorAll(".lang button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.lang === ui));
    });
    Array.prototype.forEach.call($("examples").children, function (b) {
      b.lastChild.textContent = t(b.dataset.subject);
    });
    $("correct").placeholder = current ? t("hiddenAns") : "";
    showServer();
    if (lastBadges) badges(lastBadges);
    if (shown && shown.kind === "idle") idle();
    else if (shown && shown.kind === "offline") offline(shown.detail);
    else if (shown && shown.kind === "thinking") thinking();
  }

  document.querySelectorAll(".lang button").forEach(function (b) {
    b.addEventListener("click", function () {
      ui = b.dataset.lang;
      try { localStorage.setItem("tutor.ui", JSON.stringify(ui)); } catch (e) { /* приватный режим */ }
      applyUi();
    });
  });
  if (narrow.addEventListener) narrow.addEventListener("change", function () { if (shown && shown.kind === "idle") idle(); });

  // верный ответ примера в браузер не приходит: поле пустое, подпись «скрыт на сервере»
  function setCurrent(ex) {
    current = ex;
    $("correct").required = !ex;
    $("correct").placeholder = ex ? t("hiddenAns") : "";
    $("reveal").hidden = !!ex;  // показывать нечего: поле пустое, место отдаём подписи
  }

  function fill(ex) {
    $("subject").value = ex.subject;
    $("language").value = ex.language;
    $("task").value = ex.task;
    $("correct").value = "";
    setCurrent(ex);
    $("student").value = ex.student_answer;
    $("topic").value = ex.topic || "";
    Array.prototype.forEach.call($("examples").children, function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.id === String(ex.id)));
    });
  }

  function addExample(ex) {
    var b = el("button");
    b.type = "button";
    b.dataset.id = ex.id;
    b.dataset.subject = ex.subject;
    b.setAttribute("aria-pressed", "false");
    b.append(el("b", "", "id " + ex.id + " · " + ex.language), el("span", "", t(ex.subject)));
    b.title = ex.task;
    b.addEventListener("click", function () { fill(ex); ask(); });
    $("examples").append(b);
  }

  // ручная правка условия, предмета или верного ответа делает запись своей задачей: верный ответ
  // теперь вписывает ведущий; новый ответ ученика к примеру пример не снимает
  ["task", "correct", "subject", "language"].forEach(function (k) {
    $(k).addEventListener("input", function () {
      $("topic").value = "";
      setCurrent(null);
      Array.prototype.forEach.call($("examples").children, function (b) { b.setAttribute("aria-pressed", "false"); });
    });
  });

  $("reveal").addEventListener("click", function () {
    var inp = $("correct"), show = inp.type === "password";
    inp.type = show ? "text" : "password";
    this.textContent = show ? t("hide") : t("show");
    this.setAttribute("aria-pressed", String(show));
  });

  form.addEventListener("submit", function (e) { e.preventDefault(); ask(); });

  async function ask() {
    var id = ++run;
    var ex = current;
    var row = {
      subject: $("subject").value, language: $("language").value, task: $("task").value.trim(),
      student_answer: $("student").value.trim()
    };
    if (ex) { row.source = ex.source || "check"; row.id = ex.id; }
    else row.correct_answer = $("correct").value.trim();
    if ($("topic").value) row.topic = $("topic").value;
    if (!row.task || !row.student_answer || (!ex && !row.correct_answer)) return;
    var lang = row.language, head = HEAD[lang] || HEAD.ru;

    go.disabled = true;
    $("badges").hidden = true;
    $("note").hidden = true;
    lastBadges = null;
    thinking();

    var t0 = performance.now(), timing = true;
    (function tick() {
      if (!timing || id !== run) return;
      ms.textContent = Math.round(performance.now() - t0) + " мс";
      requestAnimationFrame(tick);
    })();

    var raw, data = null;
    try {
      var r = await fetch(API + "/tutor", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(row)
      });
      raw = await r.text();
      timing = false;
      ms.textContent = Math.round(performance.now() - t0) + " мс";
      if (!r.ok) throw new Error("HTTP " + r.status);
    } catch (err) {
      timing = false;
      if (id !== run) return;
      go.disabled = false;
      ms.textContent = "— мс";
      offline(err && err.message ? err.message : true);
      return;
    }
    if (id !== run) return;

    try { data = JSON.parse(raw); } catch (_) { data = null; }
    var jsonOk = !!data && typeof data.diagnosis === "string" && Array.isArray(data.hint_steps) &&
      typeof data.check_question === "string";
    var steps = jsonOk ? data.hint_steps.map(String) : [];
    var all = jsonOk ? [data.diagnosis].concat(steps, [data.check_question]).join("\n") : String(raw || "");
    var leak = ex ? (jsonOk ? await serverLeak(ex.id, data) : false) : leaked(all, row.correct_answer);
    if (id !== run) return;
    var seen = KK.test(all) ? "kk" : (CYR.test(all) ? "ru" : "?");

    badges({jsonOk: jsonOk, leak: leak, seen: seen, lang: lang});
    $("badges").hidden = false;
    $("note").hidden = false;

    shown = null;
    out.textContent = "";
    if (!jsonOk) {
      out.append(el("p", "err", t("notJson")));
      out.append(el("code", "", String(raw).slice(0, 400)));
      go.disabled = false;
      return;
    }

    var h = el("p", "h"); out.append(h);
    await scramble(h, head.diag, 450, id);
    var d = el("p", "diag"); out.append(d);
    await type(d, data.diagnosis, 55, id);

    await wait(350);
    if (id !== run) return;
    h = el("p", "h"); out.append(h);
    await scramble(h, head.steps, 450, id);
    for (var i = 0; i < steps.length; i++) {
      if (id !== run) return;
      var s = el("p", "step"); out.append(s);
      await type(s, (i + 1) + ". " + steps[i], 60, id);
      out.scrollTop = out.scrollHeight;
      await wait(600);
    }
    if (id !== run) return;
    h = el("p", "h"); out.append(h);
    await scramble(h, head.q, 450, id);
    var q = el("p", "q"); out.append(q);
    await type(q, "? " + data.check_question, 50, id);
    out.scrollTop = out.scrollHeight;
    if (id === run) go.disabled = false;
  }

  // утечка в разборе примера: верный ответ знает только сервер (та же проверка, что в тренажёре)
  async function serverLeak(exId, data) {
    try {
      var r = await fetch(API + "/demo/live-leak", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({id: exId, diagnosis: data.diagnosis, hint_steps: data.hint_steps,
                              check_question: data.check_question})
      });
      var j = r.ok ? await r.json() : null;
      return !!(j && j.leak);
    } catch (e) { return false; }
  }

  // какой бэкенд отвечает — с сервера, как есть
  fetch(API + "/demo/info").then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
    .then(function (info) { server = {state: "ok", name: info.backend}; showServer(); })
    .catch(function () {
      if (!run) offline("");  // разбор ещё не запускали — показать, как поднять сервис
      else { server.state = "off"; showServer(); }
    });

  idle();
  applyUi();
  fetch(API + "/demo/live-examples").then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
    .then(function (list) {
      EXAMPLES = Array.isArray(list) ? list : [];
      EXAMPLES.forEach(addExample);
      applyUi();
      var n = Number(new URLSearchParams(location.search).get("ex"));
      if (n >= 1 && n <= EXAMPLES.length) { fill(EXAMPLES[n - 1]); ask(); }
      else if (EXAMPLES.length && !run) fill(EXAMPLES[0]);
    })
    .catch(function () { /* без сервера примеров нет; «терминал» уже показывает, как его поднять */ });
})();
