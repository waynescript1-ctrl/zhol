/* «Путь ученика» / «Оқушының жолы» на экране «Итог занятия»: линия в стиле значка «Жол»,
   узел на каждую задачу занятия. С первой попытки — синяя точка; после вопроса, подсказок или
   при повторе — кольцо; не решена, пропущена, прервана — серый пунктир. Последний узел — синий.
   Только факты занятия: тема, исход, число своих ответов, открытые подсказки. Ответов нет.
   Доступно как список: у каждого узла — полная подпись (её и читает диктор), на экране она видна при наведении и фокусе.
   На узком экране путь идёт сверху вниз. */
(function () {
  "use strict";
  let uid = 0;
  const kindOf = (st) => (st === "solvedFirst" ? "first" : /^solved/.test(st) ? "ring" : "miss");

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  /* rc — данные итога из app.js: { ui, tasks: [{ n, topic, subjectName, status, attempts, hints, similarOf }] } */
  function render(rc) {
    const L = window.UI[rc.ui];
    const sec = el("section", "jpath");
    const hid = "jpath-h-" + (++uid);
    const h = el("h3", "jpath-title", L.pathTitle);
    h.id = hid;
    sec.setAttribute("aria-labelledby", hid);
    const list = el("ol", "jpath-list");
    rc.tasks.forEach((x, i) => {
      const last = i === rc.tasks.length - 1;
      const li = el("li", `jp-node jp-${kindOf(x.status)}${last ? " jp-last" : ""}`);
      li.tabIndex = 0;
      li.append(el("span", "jp-dot"));
      li.firstChild.setAttribute("aria-hidden", "true");
      const text = el("span", "jp-text");
      text.setAttribute("aria-hidden", "true"); // диктор читает полную подсказку ниже — без повтора
      text.append(el("span", "jp-topic", `${x.n}. ${x.topic}`), el("span", "jp-att", L.pathAttempts(x.attempts)));
      li.append(text);
      const tip = [`${x.subjectName} · ${x.topic}`, L.status[x.status], L.pathAttempts(x.attempts)];
      if (x.hints) tip.push(L.pathHints(x.hints.opened, x.hints.total));
      if (x.similarOf) tip.push(L.similarTag(x.similarOf));
      const t = el("span", "jp-tip", `${x.n}. ${tip.join(" · ")}`);
      li.append(t);
      list.append(li);
    });
    list.setAttribute("aria-labelledby", hid);
    sec.append(h, list);
    return sec;
  }

  window.JolPath = { render, kindOf };
})();
