/* Регистрация service worker для установки «Жол» как приложения. Без сети и внешних адресов.
   Один service worker на весь сайт: /sw.js с областью «/» (сервер отдаёт его с корня, app/demo.py),
   поэтому без сервера открываются и главная `/`, и страницы /web/. Прежняя регистрация с областью
   /web/ снимается, когда новая уже активна, — до этого страницы /web/ продолжают открываться из неё. */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function () {
    var sw = navigator.serviceWorker;
    function active(reg) {
      if (reg.active) return Promise.resolve();
      var w = reg.installing || reg.waiting;
      if (!w) return Promise.reject();
      return new Promise(function (ok, fail) {
        w.addEventListener('statechange', function () {
          if (w.state === 'activated') ok();
          else if (w.state === 'redundant') fail();
        });
      });
    }
    sw.register('/sw.js', { scope: '/' })
      .then(function (reg) { return active(reg).then(function () { return sw.getRegistrations(); }); })
      .then(function (regs) {
        regs.forEach(function (r) {
          if (/\/web\/$/.test(r.scope)) r.unregister();
        });
      })
      .catch(function () {});
  });
}
