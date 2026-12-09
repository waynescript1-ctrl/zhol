/* Режим проектора: показать классу на большом экране. Крупнее шрифт, толще линии, выше контраст,
   второстепенное (подсказки по клавишам, мелкие подписи) скрыто, колонка шире. Включается кнопкой
   в верхней панели, клавишей P (не в поле ввода) или адресом ?projector=1 (?projector=0 — выключить). Состояние — в localStorage (tutor.projector).
   Стили — в web/projector.css (класс .projector на <html>). Тур (/?tour=1) клавишу P не занимает. */
(function () {
  "use strict";

  const KEY = "tutor.projector";
  const root = document.documentElement;
  const lang = () => (root.lang === "kk" ? "kk" : "ru");
  const t = (k) => ((window.UI && window.UI[lang()]) || {})[k] || "";

  let on = false;
  try { on = localStorage.getItem(KEY) === "1"; } catch (e) { on = false; }
  // ?projector=1 в адресе — как нажатие кнопки: включает и запоминает (ссылка для компьютера в классе)
  const fromUrl = new URLSearchParams(location.search).get("projector");
  if (fromUrl === "1" || fromUrl === "0") {
    on = fromUrl === "1";
    try { localStorage.setItem(KEY, fromUrl); } catch (e) { /* приватный режим: только на эту вкладку */ }
  }
  root.classList.toggle("projector", on);

  const btn = document.createElement("button");
  btn.type = "button";
  btn.id = "projBtn";
  btn.className = "proj-btn";
  btn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M12 16v4M8 20h8"/></svg><span class="proj-label"></span>';

  function sync() {
    btn.setAttribute("aria-pressed", String(on));
    btn.setAttribute("aria-label", t("projAria"));
    btn.title = t("projAria");
    btn.querySelector(".proj-label").textContent = t("projBtn");
  }

  function set(next) {
    on = !!next;
    root.classList.toggle("projector", on);
    try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) { /* приватный режим: только на эту вкладку */ }
    sync();
    window.dispatchEvent(new Event("resize"));   // размеры меняются: пусть страница пересчитает свои
  }

  btn.addEventListener("click", () => set(!on));

  // в верхнюю панель — перед кнопкой темы (на обеих страницах она есть)
  const theme = document.getElementById("themeBtn");
  if (theme) theme.before(btn);

  // клавиша P: не в полях ввода и без модификаторов; по коду клавиши — работает и в казахской раскладке
  window.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
    if (e.code !== "KeyP") return;
    const tg = e.target;
    if (tg && tg.closest && tg.closest("input, textarea, select, [contenteditable=''], [contenteditable='true']")) return;
    e.preventDefault();
    set(!on);
  });

  // язык и вкладки: подпись — на языке страницы, состояние — общее для вкладок
  new MutationObserver(sync).observe(root, { attributes: true, attributeFilter: ["lang"] });
  window.addEventListener("storage", (e) => { if (e.key === KEY) { on = e.newValue === "1"; root.classList.toggle("projector", on); sync(); } });
  sync();

  window.JolProjector = { set, get: () => on };
})();
