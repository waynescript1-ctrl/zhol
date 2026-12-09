/* «Подумай» / «Ойлан»: в режиме «Сократ» следующая подсказка открывается после короткой паузы.
   Первая подсказка — без паузы. Пауза считается от времени, когда открыта прошлая подсказка
   (из журнала задачи), поэтому перерисовка листа и перезагрузка её не сбрасывают.
   Длительность: 8 с; в режиме проектора (живой показ на сцене) — 3 с; в показе /?tour=1 — 2 с;
   выключена в профиле (галочка «Пауза „Подумай“») — 0.
   Кнопка не блокирует ничего, кроме себя: поле «Новый ответ» доступно всё время.
   Кнопка остаётся в фокусе (aria-disabled, а не disabled); экранный диктор слышит один раз
   «Подсказка будет доступна через N секунд» и «Подсказка доступна». prefers-reduced-motion —
   без кольца, только текст. */
(function () {
  "use strict";
  const KEY = "tutor.think";
  const enabled = () => { try { return localStorage.getItem(KEY) !== "0"; } catch (e) { return true; } };
  const tour = new URLSearchParams(location.search).get("tour") === "1";

  function seconds() {
    if (!enabled()) return 0;
    if (tour) return 2;
    if (document.documentElement.classList.contains("projector")) return 3;
    return 8;
  }

  const NS = "http://www.w3.org/2000/svg";
  function ring(totalMs, passedMs) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "think-ring");
    svg.setAttribute("aria-hidden", "true");
    const r = document.createElementNS(NS, "rect");
    r.setAttribute("x", "1.5"); r.setAttribute("y", "1.5");
    r.setAttribute("rx", "12"); r.setAttribute("pathLength", "100");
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
    btn.replaceChildren(label, ring(total, Math.max(0, passed)));
    btn.after(live);
    const left = () => Math.max(0, Math.ceil((total - (Date.now() - since)) / 1000));
    // живую область заполняем после вставки в DOM — иначе диктор может её не озвучить
    setTimeout(() => { if (btn.getAttribute("aria-disabled") === "true") live.textContent = L.thinkLive(left()); }, 60);
    label.textContent = L.thinkWait(left());
    const timer = setInterval(() => {
      if (!btn.isConnected) { clearInterval(timer); return; }
      const n = left();
      if (n > 0) { label.textContent = L.thinkWait(n); return; }
      clearInterval(timer);
      btn.classList.remove("think-wait");
      btn.removeAttribute("aria-disabled");
      btn.textContent = ready;
      live.textContent = L.thinkReady;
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

  window.JolThink = { gate, waiting, seconds };
})();
