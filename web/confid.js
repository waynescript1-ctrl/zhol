/* «Насколько ты уверен?» — необязательный выбор рядом с полем ответа: «Уверен» / «Думаю» / «Угадываю».
   Нажимать не обязательно; выбор сбрасывается на новой задаче и на новой попытке.
   Выбор пишется только в журнал занятия этого браузера (поле попытки c: sure | think | guess)
   и на сервер не отправляется: запрос к репетитору остаётся прежним.
   «Уверенная ошибка» — свой ответ (не пример ошибки) с выбором «Уверен», который оказался неверным.
   Тексты — в web/phrases.js (UI.ru / UI.kk: confAsk, conf, confWrong, confWrongNote, pathConfWrong).
   Доступность: role=radiogroup, у кнопок role=radio и aria-checked; стрелки, Home/End, пробел и Enter;
   повторное нажатие на выбранную кнопку снимает выбор. */
(function () {
  "use strict";

  const LEVELS = ["sure", "think", "guess"];
  const isLevel = (v) => LEVELS.includes(v);

  /* Попытка из журнала → проверенный вид. Старые записи без поля остаются как были: {t, ex}. */
  function cleanAnswer(a) {
    const o = { t: a && a.t != null ? String(a.t) : "", ex: !!(a && a.ex) };
    if (a && isLevel(a.c) && !o.ex) {
      o.c = a.c;
      if (a.w === true) o.w = true;
    }
    return o;
  }

  /* Журнал задачи на главной (события ans/res) → попытки для журнала класса: уверенность и
     «неверно» (w) — только если уверенность была выбрана. */
  function answersFromLog(log) {
    const out = [];
    let last = null;
    (Array.isArray(log) ? log : []).forEach((e) => {
      if (!e || typeof e !== "object") return;
      if (e.k === "ans") {
        last = { t: e.text, ex: !!e.example };
        if (isLevel(e.conf) && !e.example) last.c = e.conf;
        out.push(last);
      } else if (e.k === "res" && last) {
        if (last.c && e.correct === false) last.w = true;
        last = null;
      }
    });
    return out.map(cleanAnswer);
  }

  /* Сколько уверенных ошибок среди попыток (формат журнала класса). */
  const sureWrong = (answers) => (Array.isArray(answers) ? answers : [])
    .filter((a) => a && a.c === "sure" && a.w === true && !a.ex).length;

  /* ------------------------------------------------------------ выбор */

  let uid = 0;

  /* Три кнопки-сегмента. lang — язык подписей (ключ UI). Возвращает узел и управление. */
  function widget(lang) {
    const id = "conf-" + (++uid);
    const root = document.createElement("div");
    root.className = "conf";
    const ask = document.createElement("span");
    ask.className = "conf-ask";
    ask.id = id + "-ask";
    const askText = document.createElement("span");
    const opt = document.createElement("span");
    opt.className = "conf-opt";
    ask.append(askText, opt);
    const group = document.createElement("div");
    group.className = "conf-seg";
    group.setAttribute("role", "radiogroup");
    group.setAttribute("aria-labelledby", ask.id);
    const btns = LEVELS.map((lv) => {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("role", "radio");
      b.dataset.conf = lv;
      group.append(b);
      return b;
    });
    root.append(ask, group);

    let value = null;
    let cur = lang;
    function sync() {
      btns.forEach((b, i) => {
        const on = b.dataset.conf === value;
        b.setAttribute("aria-checked", String(on));
        // одна кнопка в порядке Tab: выбранная, а без выбора — первая
        b.tabIndex = (value ? on : i === 0) ? 0 : -1;
      });
    }
    function setLang(l) {
      cur = l;
      root.lang = l; // вопрос «Насколько ты уверен?» — на том же языке, что и кнопки
      const L = (window.UI || {})[l] || {};
      askText.textContent = L.confAsk || "";
      opt.textContent = L.optional ? ` · ${L.optional}` : "";
      btns.forEach((b) => { b.textContent = (L.conf || {})[b.dataset.conf] || b.dataset.conf; b.lang = l; });
    }
    function pick(v) {
      value = value === v ? null : v; // повторное нажатие снимает выбор
      sync();
    }
    btns.forEach((b, i) => {
      b.addEventListener("click", () => pick(b.dataset.conf));
      b.addEventListener("keydown", (e) => {
        let j = null;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") j = (i + 1) % btns.length;
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp") j = (i + btns.length - 1) % btns.length;
        else if (e.key === "Home") j = 0;
        else if (e.key === "End") j = btns.length - 1;
        if (j === null) return;
        e.preventDefault();
        value = btns[j].dataset.conf; // как у обычной группы переключателей: стрелка выбирает
        sync();
        btns[j].focus();
      });
    });
    setLang(cur);
    sync();
    return {
      node: root,
      get value() { return value; },
      reset() { value = null; sync(); },
      setLang,
      disable(on) { btns.forEach((b) => { b.disabled = !!on; }); root.classList.toggle("is-off", !!on); },
    };
  }

  window.JolConf = { LEVELS, cleanAnswer, answersFromLog, sureWrong, widget };
})();
