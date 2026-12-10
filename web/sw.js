/* Service worker «Жол». Регистрируется с корня (/sw.js, область «/», см. web/pwa.js и app/demo.py).
   Кэширует только статику: главная (`/` и /web/index.html), кабинет учителя, тренажёр, «Вопрос классу», страница готовности.
   Всё остальное (запросы к серверу: /demo/*, /tutor, /class/*, /courses/*, /health) он не перехватывает:
   они идут напрямую в сеть, а при её отсутствии страница сама показывает ошибку на ru/kk.
   Ответы здесь не подделываются. */
const CACHE = 'zhol-static-v51';
const ASSETS = [
  '/',
  '/web/teacher.html',
  '/web/practice.html',
  '/web/ready.html',
  '/web/poll.html',
  '/web/index.html',
  '/web/app.js',
  '/web/tour.js',
  '/web/class.js',
  '/web/style.css',
  '/web/flow.css',
  '/web/tour.css',
  '/web/class.css',
  '/web/teacher.js',
  '/web/phrases.js',
  '/web/practice.js',
  '/web/teacher.css',
  '/web/practice.css',
  '/web/ready.js',
  '/web/ready.css',
  '/web/poll.js',
  '/web/poll.css',
  '/web/teacher.demo.csv',
  '/web/teacher.demo.lessons.json',
  '/web/pwa.js',
  '/web/errmap.js',
  '/web/errmap.css',
  '/web/projector.js',
  '/web/projector.css',
  '/web/theme.js',
  '/web/glow.js',
  '/web/glow.css',
  '/web/qr.js',
  '/web/qr.css',
  '/web/path.js',
  '/web/path.css',
  '/web/confid.js',
  '/web/confid.css',
  '/web/similar.js',
  '/web/think.js',
  '/web/think.css',
  '/web/motion.js',
  '/web/motion.css',
  '/web/compact.css',
  '/web/shell.css',
  '/web/phone.css',
  '/web/manifest.webmanifest',
  '/web/icons/icon-192.png',
  '/web/icons/icon-512.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(ASSETS.map((u) => c.add(new Request(u, { cache: 'reload' })))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || ASSETS.indexOf(url.pathname) === -1) return;
  // Из кэша сразу, в фоне обновляем копию, когда сеть есть.
  event.respondWith(
    caches.open(CACHE).then((c) =>
      c.match(url.pathname).then((hit) => {
        const net = fetch(req).then((res) => {
          if (res && res.ok) c.put(url.pathname, res.clone());
          return res;
        });
        if (hit) { net.catch(() => {}); return hit; }
        return net;
      })
    )
  );
});
