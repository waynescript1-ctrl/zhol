/* «Путь ученика» / «Оқушының жолы» на экране «Итог занятия»: линия в стиле значка «Жол»,
   узел на каждую задачу занятия. Решена (с любой попытки) — залитый кружок с ✓; не решена или
   пропущена — кружок с ×; прервана или ещё идёт — пустой пунктирный кружок. Под линией — легенда
   одной строкой (только значки, которые есть на пути).
   Только факты занятия: тема, исход, число своих ответов, открытые подсказки. Ответов нет.
   Доступно как список: у каждого узла — полная подпись (её и читает диктор), на экране она видна при наведении и фокусе.
   На узком экране путь идёт сверху вниз. */
(function () {
  "use strict";
  let uid = 0;
  // ok — решена; miss — не решена или пропущена; open — прервана или ещё идёт
  const kindOf = (st) => (/^solved/.test(st) ? "ok" : st === "unsolved" || st === "skipped" ? "miss" : "open");
  const MARK = { ok: "✓", miss: "×", open: "" };

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  /* rc — данные итога из app.js: { ui, tasks: [{ n, topic, subjectName, status, attempts, hints, similarOf, confWrong }] } */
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
      li.append(el("span", "jp-dot", MARK[kindOf(x.status)]));
      li.firstChild.setAttribute("aria-hidden", "true");
      const text = el("span", "jp-text");
      text.setAttribute("aria-hidden", "true"); // диктор читает полную подсказку ниже — без повтора
      text.append(el("span", "jp-topic", `${x.n}. ${x.topic}`), el("span", "jp-att", L.pathAttempts(x.attempts)));
      // была уверенная ошибка («Уверен», а ответ неверный, web/confid.js) — маленькая метка
      if (x.confWrong && L.pathConfWrong) text.append(el("span", "jp-conf", L.pathConfWrong));
      li.append(text);
      const tip = [`${x.subjectName} · ${x.topic}`, L.status[x.status], L.pathAttempts(x.attempts)];
      if (x.confWrong && L.pathConfWrong) tip.push(L.pathConfWrong);
      if (x.hints) tip.push(L.pathHints(x.hints.opened, x.hints.total));
      if (x.similarOf) tip.push(L.similarTag(x.similarOf));
      const t = el("span", "jp-tip", `${x.n}. ${tip.join(" · ")}`);
      li.append(t);
      list.append(li);
    });
    list.setAttribute("aria-labelledby", hid);
    // легенда: только значки, которые есть на этом пути; для диктора подписи уже у каждого узла
    const kinds = new Set(rc.tasks.map((x) => kindOf(x.status)));
    const legend = el("p", "jpath-legend");
    legend.setAttribute("aria-hidden", "true");
    const openLabel = [...new Set(rc.tasks.filter((x) => kindOf(x.status) === "open")
      .map((x) => (x.status === "interrupted" ? L.pathLegendOpen : L.status[x.status])))].join(" / ");
    [["ok", L.pathLegendOk], ["miss", L.pathLegendMiss], ["open", openLabel]].forEach(([k, label]) => {
      if (!kinds.has(k) || !label) return;
      const item = el("span", `jpl-item jp-${k}`);
      item.append(el("span", "jp-dot", MARK[k]), el("span", null, label));
      legend.append(item);
    });
    sec.append(h, list);
    if (legend.childNodes.length) sec.append(legend);
    return sec;
  }

  window.JolPath = { render, kindOf };
})();
