/* nevet-time.js - counts the time spent on this page, for "Nevet in numbers" (see usage.py).
 *
 * It only counts while the page is on the screen and someone is there: after 5 minutes with no tap, key, scroll or
 * mouse move it pauses (20 on the 3D farm, where watching is the point), and it starts again with the next one.
 * Every 30 seconds, and when the page is put away, it sends what it counted to /api/time. Nothing else is sent: which
 * part of Nevet this is (the page says, in <body data-place>), whose hero page it is (data-hero), and the moments
 * pages mark.
 *
 *   NevetTime.part('party')                  the part of the farm being looked at ('' for none)
 *   NevetTime.mark('space', { n: 1, best: 6 })   a moment: n more of them, and/or the best so far (usage.MARKS)
 *   NevetTime.flush()                        send now
 */
(function () {
  'use strict';
  var body = document.body;
  var place = body && body.getAttribute('data-place');
  var url = body && body.getAttribute('data-time-url');
  if (!place || !url || window.NevetTime) return;
  var hero = +(body.getAttribute('data-hero') || 0);
  var csrf = body.getAttribute('data-csrf') || '';
  var IDLE = (place === 'farm' ? 20 : 5) * 60000;
  var EVERY = window.NEVET_TIME_EVERY || 30000;
  var t = {}, v = {}, h = {}, m = {}, part = '', last = Date.now(), active = Date.now(), sending = false;
  v[place] = 1;

  function on() { return document.visibilityState === 'visible' && Date.now() - active < IDLE; }
  function tick() {                                    // (adds the time since the last tick, if it counts)
    var now = Date.now(), dt = Math.min(5000, Math.max(0, now - last)) / 1000;
    last = now;
    if (!on() || !dt) return;
    t[place] = (t[place] || 0) + dt;
    if (part) t[place + '.' + part] = (t[place + '.' + part] || 0) + dt;
    if (hero) h[hero] = (h[hero] || 0) + dt;
  }
  setInterval(tick, 1000);
  ['pointerdown', 'keydown', 'wheel', 'touchstart', 'scroll', 'mousemove'].forEach(function (e) {
    window.addEventListener(e, function () { if (Date.now() - active > IDLE) last = Date.now(); active = Date.now(); }, { passive: true, capture: true });
  });

  function take(o) {                                   // whole seconds out of o; the rest stays for next time
    var out = {}, any = false;
    Object.keys(o).forEach(function (k) { var s = Math.floor(o[k]); if (s > 0) { out[k] = s; o[k] -= s; any = true; } });
    return any ? out : null;
  }
  function payload() {
    tick();
    var p = {}, tt = take(t), hh = take(h);
    if (tt) p.t = tt;
    if (hh) p.h = hh;
    if (Object.keys(v).length) { p.v = v; v = {}; }
    if (Object.keys(m).length) { p.m = m; m = {}; }
    return Object.keys(p).length ? p : null;
  }
  function send(leaving) {
    var p = payload();
    if (!p) return;
    var data = JSON.stringify(p);
    if (leaving && navigator.sendBeacon) {             // (the page is going away: the browser sends it on its own)
      var fd = new FormData();
      fd.append('_csrf', csrf); fd.append('data', data);
      if (navigator.sendBeacon(url, fd)) return;
    }
    if (sending && !leaving) { merge(p); return; }
    sending = true;
    fetch(url, { method: 'POST', credentials: 'same-origin', keepalive: true, body: data,
                 headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf } })
      .then(function (r) { if (!r.ok && r.status !== 429 && r.status !== 401 && r.status !== 403) merge(p); })
      .catch(function () { merge(p); })               // (offline: it goes with the next one)
      .then(function () { sending = false; });
  }
  function merge(p) {                                  // put an unsent report back
    Object.keys(p.t || {}).forEach(function (k) { t[k] = (t[k] || 0) + p.t[k]; });
    Object.keys(p.h || {}).forEach(function (k) { h[k] = (h[k] || 0) + p.h[k]; });
    Object.keys(p.v || {}).forEach(function (k) { v[k] = (v[k] || 0) + p.v[k]; });
    Object.keys(p.m || {}).forEach(function (k) { addMark(k, p.m[k]); });
  }
  function addMark(k, o) {
    var cur = m[k] || (m[k] = {});
    if (o.n) cur.n = (cur.n || 0) + o.n;
    if (o.best !== undefined && o.best !== null) cur.best = Math.max(cur.best === undefined ? -1 : cur.best, o.best);
  }
  setInterval(function () { send(false); }, EVERY);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') send(true);
    else { last = Date.now(); active = Date.now(); }
  });
  window.addEventListener('pagehide', function () { send(true); });

  window.NevetTime = {
    place: place,
    part: function (p) { tick(); part = p || ''; },
    mark: function (k, o) { addMark(k, o || { n: 1 }); },
    flush: function () { send(false); },
    counting: on
  };
})();
