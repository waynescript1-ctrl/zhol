// Живой разбор: отправляет запись в POST /tutor и печатает ответ в «терминал».
// Значки под таймером считает браузер (простая проверка, не серверная): JSON разобран и поля на месте,
// верный ответ не встречается в тексте как отдельное значение, язык — по казахским буквам.
(function () {
  "use strict";

  // примеры дословно из data/check.csv (id — номер строки там)
  var EXAMPLES = [
    {id: 2, subject: "math", language: "ru", topic: "производная сложной функции",
     task: "Найдите f′(2), если f(x) = (5x − 1)^2.", correct_answer: "90", student_answer: "18"},
    {id: 56, subject: "chemistry", language: "ru", topic: "массовая доля элемента",
     task: "Вычислите массовую долю элемента Fe в соединении Fe₂O₃ (M = 160 г/моль). Ответ в %, округлите до десятых.",
     correct_answer: "70", student_answer: "35"},
    {id: 85, subject: "informatics", language: "ru", topic: "маска подсети",
     task: "Сколько узлов можно адресовать в сети 192.168.0.0/29?", correct_answer: "6", student_answer: "8"},
    {id: 4, subject: "physics", language: "kk", topic: "формула тонкой линзы",
     task: "Зат фокус аралығы 15 см жинағыш линзадан 58 см қашықтықта тұр. Кескін линзадан қандай қашықтықта пайда болады? Жауабын см-мен, ондыққа дейін дөңгелектеңіз.",
     correct_answer: "20,2", student_answer: "11,9"},
    {id: 16, subject: "math", language: "kk", topic: "тригонометрическое уравнение на отрезке",
     task: "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?", correct_answer: "13", student_answer: "11"},
    {id: 83, subject: "chemistry", language: "kk", topic: "массовая доля элемента",
     task: "H₃PO₄ құрамындағы O массалық үлесі қандай? Қосылыстың молярлық массасы 98 г/моль. Жауабын пайызбен, ондыққа дейін.",
     correct_answer: "65,3", student_answer: "16,3"}
  ];
  var SUBJ = {math: "математика", physics: "физика", chemistry: "химия", informatics: "информатика"};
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

  function offline(msg) {
    out.textContent = "";
    out.append(el("p", "err", msg));
    out.append(el("p", "wait", "Запустите сервис из папки проекта:"));
    out.append(el("code", "", "make serve"));
    out.append(el("p", "wait", "и откройте http://localhost:8000/web/live.html"));
    $("backend").textContent = "сервер: нет связи";
  }

  function fill(ex) {
    $("subject").value = ex.subject;
    $("language").value = ex.language;
    $("task").value = ex.task;
    $("correct").value = ex.correct_answer;
    $("student").value = ex.student_answer;
    $("topic").value = ex.topic || "";
    Array.prototype.forEach.call($("examples").children, function (b) {
      b.setAttribute("aria-pressed", String(Number(b.dataset.id) === ex.id));
    });
  }

  EXAMPLES.forEach(function (ex) {
    var b = el("button");
    b.type = "button";
    b.dataset.id = ex.id;
    b.setAttribute("aria-pressed", "false");
    b.append(el("b", "", "id " + ex.id + " · " + ex.language), el("span", "", SUBJ[ex.subject]));
    b.title = ex.task;
    b.addEventListener("click", function () { fill(ex); ask(); });
    $("examples").append(b);
  });

  // ручная правка снимает отметку примера; topic шаблона больше не относится к задаче
  ["task", "student", "correct", "subject"].forEach(function (k) {
    $(k).addEventListener("input", function () {
      $("topic").value = "";
      Array.prototype.forEach.call($("examples").children, function (b) { b.setAttribute("aria-pressed", "false"); });
    });
  });

  $("reveal").addEventListener("click", function () {
    var inp = $("correct"), show = inp.type === "password";
    inp.type = show ? "text" : "password";
    this.textContent = show ? "скрыть" : "показать";
    this.setAttribute("aria-pressed", String(show));
  });

  form.addEventListener("submit", function (e) { e.preventDefault(); ask(); });

  async function ask() {
    var id = ++run;
    var row = {
      subject: $("subject").value, language: $("language").value, task: $("task").value.trim(),
      correct_answer: $("correct").value.trim(), student_answer: $("student").value.trim()
    };
    if ($("topic").value) row.topic = $("topic").value;
    if (!row.task || !row.correct_answer || !row.student_answer) return;
    var lang = row.language, head = HEAD[lang] || HEAD.ru;

    go.disabled = true;
    $("badges").hidden = true;
    $("note").hidden = true;
    out.textContent = "";
    var w = el("p", "wait", "> репетитор думает…");
    w.append(el("span", "cur"));
    out.append(w);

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
      offline("Сервер не отвечает (" + (err && err.message ? err.message : "нет связи") + ").");
      return;
    }
    if (id !== run) return;

    try { data = JSON.parse(raw); } catch (_) { data = null; }
    var jsonOk = !!data && typeof data.diagnosis === "string" && Array.isArray(data.hint_steps) &&
      typeof data.check_question === "string";
    var steps = jsonOk ? data.hint_steps.map(String) : [];
    var all = jsonOk ? [data.diagnosis].concat(steps, [data.check_question]).join("\n") : String(raw || "");
    var leak = leaked(all, row.correct_answer);
    var seen = KK.test(all) ? "kk" : (CYR.test(all) ? "ru" : "?");

    badge($("bJson"), jsonOk, jsonOk ? "JSON" : "JSON не разобран");
    badge($("bLeak"), !leak, leak ? "в тексте есть верный ответ" : "утечки нет");
    badge($("bLang"), seen === lang, seen === lang ? "язык " + lang : "язык: ждали " + lang + ", вижу " + seen);
    $("badges").hidden = false;
    $("note").hidden = false;

    out.textContent = "";
    if (!jsonOk) {
      out.append(el("p", "err", "Ответ не похож на JSON формата ТЗ:"));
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

  // какой бэкенд отвечает — с сервера, как есть
  fetch(API + "/demo/info").then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
    .then(function (info) { $("backend").textContent = "бэкенд: " + info.backend; })
    .catch(function () { offline("Сервер не отвечает."); });

  var n = Number(new URLSearchParams(location.search).get("ex"));
  if (n >= 1 && n <= EXAMPLES.length) { fill(EXAMPLES[n - 1]); ask(); }
  else fill(EXAMPLES[0]);
})();
