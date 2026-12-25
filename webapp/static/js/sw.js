// Nevet's service worker (served at /sw.js). One job: when Nevet can't be reached, show its own "can't reach Nevet"
// page, which reloads by itself when Nevet is back, instead of the browser's error page. It never keeps pages, photos
// or anything about the farm: everything always comes fresh from Nevet.
var CACHE = 'nevet-__VERSION__', OFFLINE = '/offline';
self.addEventListener('install', function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.add(new Request(OFFLINE, { cache: 'reload' })); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.map(function (k) { return k.indexOf('nevet-') === 0 && k !== CACHE ? caches.delete(k) : null; }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener('fetch', function (e) {
  if (e.request.mode !== 'navigate' || e.request.method !== 'GET') return;
  e.respondWith(fetch(e.request).catch(function () { return caches.match(OFFLINE); }));
});
