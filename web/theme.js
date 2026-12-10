/* Кнопка темы в верхней панели кабинета учителя и тренажёра (#themeBtn): тёмная / светлая.
   Выбор — в localStorage (tutor.theme), общий с главной. Кнопка-переключатель: подпись постоянная
   («Тёмная тема», на языке страницы), состояние — в aria-pressed (нажата = тёмная тема включена). */
(function () {
  "use strict";
  var root = document.documentElement, btn = document.getElementById("themeBtn");
  if (!btn) return;
  var q = window.matchMedia("(prefers-color-scheme: dark)");
  var LABEL = { ru: "Тёмная тема", kk: "Қараңғы режим" };
  function dark() { return (root.dataset.theme || (q.matches ? "dark" : "light")) === "dark"; }
  function sync() {
    var label = LABEL[root.lang] || LABEL.ru;
    btn.setAttribute("aria-label", label); btn.title = label; btn.setAttribute("aria-pressed", String(dark()));
    root.dataset.theme = dark() ? "dark" : "light";
  }
  btn.addEventListener("click", function () {
    root.dataset.theme = dark() ? "light" : "dark";
    try { localStorage.setItem("tutor.theme", root.dataset.theme); } catch (e) {}
    sync();
  });
  q.addEventListener("change", sync);
  new MutationObserver(sync).observe(root, { attributes: true, attributeFilter: ["lang"] });
  sync();
})();
