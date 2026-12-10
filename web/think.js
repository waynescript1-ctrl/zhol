/* «Подумай» / «Ойлан»: в режимах «С вопросами» и «Объяснить» следующая подсказка открывается после короткой паузы.
   Первая подсказка — без паузы. Пауза считается от времени, когда открыта прошлая подсказка
   (из журнала задачи), поэтому перерисовка листа и перезагрузка её не сбрасывают.
   Длительность: 2 с (и в показе /?tour=1, и в режиме проектора); выключена в профиле
   (галочка «Пауза „Подумай“») — 0.
   Кнопка не блокирует ничего, кроме себя: поле «Новый ответ» доступно всё время. Под кнопкой —
   строка «Чтобы ты успел подумать сам»; ученик начал печатать новый ответ или мысль — пауза снимается.
   Пропуск: нажатие во время отсчёта меняет строку на «Нажми ещё раз — подсказка откроется сразу»,
   повторное нажатие открывает подсказку, не дожидаясь конца отсчёта.
   Кнопка остаётся в фокусе (aria-disabled, а не disabled); экранный диктор слышит один раз
   «Подсказка будет доступна через N секунд» и «Подсказка доступна». prefers-reduced-motion —
   без кольца, только текст. */
(function () {
  "use strict";
  const KEY = "tutor.think";
  const enabled = () => { try { return localStorage.getItem(KEY) !== "0"; } catch (e) { return true; } };
  const PAUSE_S = 2;
  const seconds = () => (enabled() ? PAUSE_S : 0);
  // поля, ввод в которые снимает паузу: «Новый ответ» и «Моя мысль» (web/app.js retryBox, thoughtBox)
  const TYPING = "form.retry input, form.thought:not(.reply-form) input, textarea.need-thought";

  const NS = "http://www.w3.org/2000/svg";
  /* Кольцо идёт в 1,5 px снаружи кнопки (inset −3px, линия 2px): радиус = радиус кнопки + 1,5,
     тогда скругления совпадают при любом масштабе (и в режиме проектора). */
  function ring(totalMs, passedMs, btnRadius) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "think-ring");
    svg.setAttribute("aria-hidden", "true");
    const r = document.createElementNS(NS, "rect");
    r.setAttribute("x", "1.5"); r.setAttribute("y", "1.5");
    r.setAttribute("rx", String((btnRadius >= 0 ? btnRadius : 10) + 1.5)); r.setAttribute("pathLength", "100");
    r.style.animationDuration = totalMs + "ms";
    r.style.animationDelay = -passedMs + "ms";
    svg.append(r);
    return svg;
  }

  /* btn — кнопка «Ещё подсказка»; since — когда открыта прошлая подсказка (0 — без паузы). */
  function gate(btn, since, lang) {
    const total = seconds() * 1000;
    if (!since || total <= 0) return;
    const passed = Date.now() - since;
    if (passed >= total) return;
    const L = window.UI[lang] || window.UI.ru;
    const ready = btn.textContent;
    const label = document.createElement("span");
    label.className = "think-label";
    const live = document.createElement("span");
    live.className = "visually-hidden";
    live.setAttribute("aria-live", "polite");
    btn.classList.add("think-wait");
    btn.setAttribute("aria-disabled", "true");
    btn.replaceChildren(label, ring(total, Math.max(0, passed), parseFloat(getComputedStyle(btn).borderTopLeftRadius)));
    btn.after(live);
    const why = document.createElement("p");
    why.className = "think-why";
    why.lang = lang;
    why.textContent = L.thinkWhy;
    const row = btn.parentElement && btn.parentElement.classList.contains("soc-controls") ? btn.parentElement : btn;
    row.after(why);
    const left = () => Math.max(0, Math.ceil((total - (Date.now() - since)) / 1000));
    // живую область заполняем после вставки в DOM — иначе диктор может её не озвучить
    setTimeout(() => { if (btn.getAttribute("aria-disabled") === "true") live.textContent = L.thinkLive(left()); }, 60);
    label.textContent = L.thinkWait(left());
    let timer = 0;
    function open() {
      clearInterval(timer);
      document.removeEventListener("input", onType, true);
      why.remove();
      if (!btn.isConnected) return;
      btn.classList.remove("think-wait");
      btn.removeAttribute("aria-disabled");
      btn.textContent = ready;
      live.textContent = L.thinkReady;
    }
    // ученик сам начал печатать ответ или мысль — значит, уже думает: подсказку не держим
    function onType(e) {
      if (e.target && e.target.matches && e.target.matches(TYPING) && String(e.target.value || "").trim()) open();
    }
    document.addEventListener("input", onType, true);
    // первое нажатие во время отсчёта — подсказать, что можно не ждать; второе — открыть сразу
    // (обработчик app.js стоит после этого и видит кнопку уже без aria-disabled)
    let asked = false;
    btn.addEventListener("click", (e) => {
      if (btn.getAttribute("aria-disabled") !== "true") return;
      if (asked) { open(); return; }
      asked = true;
      e.stopImmediatePropagation();
      why.textContent = L.thinkAgain;
      live.textContent = L.thinkAgain;
    });
    timer = setInterval(() => {
      if (!btn.isConnected) { open(); return; }
      const n = left();
      if (n > 0) { label.textContent = L.thinkWait(n); return; }
      open();
    }, 200);
  }
  const waiting = (btn) => btn.getAttribute("aria-disabled") === "true";

  /* Галочка в профиле (диалог знакомства) — настройка этого компьютера. */
  function settingRow() {
    const form = document.getElementById("obForm");
    const actions = form && form.querySelector(".ob-actions");
    if (!actions || document.getElementById("obThink")) return;
    const box = document.createElement("input");
    box.type = "checkbox";
    box.id = "obThink";
    box.checked = enabled();
    box.addEventListener("change", () => { try { localStorage.setItem(KEY, box.checked ? "1" : "0"); } catch (e) { /* приватный режим */ } });
    const text = document.createElement("span");
    text.dataset.i18n = "thinkSetting"; // язык переключает app.js (applyUi)
    const ui = document.documentElement.lang === "kk" ? "kk" : "ru";
    text.textContent = window.UI[ui].thinkSetting;
    const label = document.createElement("label");
    label.className = "think-setting";
    label.append(box, text);
    actions.before(label);
  }
  settingRow();

  window.JolThink = { gate, waiting };
})();
