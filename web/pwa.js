/* Регистрация service worker для установки «Жол» как приложения. Без сети и внешних адресов. */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function () {
    navigator.serviceWorker.register('/web/sw.js', { scope: '/web/' }).catch(function () {});
  });
}
