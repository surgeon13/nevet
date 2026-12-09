// Self-service (kiosk.py): customers tap what they'd like on this device, then scan a QR code with their own phone
// and pay there. One customer at a time; an abandoned basket or payment clears itself for the next one.
(function () {
  'use strict';
  var S = window.NEVET_KIOSK, root = document.getElementById('ks');
  if (!S || !root) return;
  var API = root.dataset.api, MODE = root.dataset.mode;
  var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function money(c) {
    if (c == null) return '';
    var v = (c / 100).toFixed(2).replace(/\.00$/, '');
    return (S.place.currency || '') + v.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }
  function api(method, url, body) {
    return fetch(url, { method: method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
                        body: body ? JSON.stringify(body) : undefined })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok) { var e = new Error(d.error || 'Something went wrong. Please ask the crew.'); e.status = r.status; throw e; }
          return d;
        });
      }, function () { var e = new Error('No connection right now. Please ask the crew.'); e.offline = true; throw e; });
  }
  var toastTimer;
  function toast(msg) {
    var t = $('ks-toast'); t.textContent = msg; t.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 4000);
  }

  // ---------------------------------------------------------------- the menu and the basket
  var basket = {}, section = null, screen = 'menu';
  var QTY_MAX = 20;
  function item(id) { return S.items.filter(function (i) { return i.id === +id; })[0]; }
  function totals() {
    var n = 0, total = 0;
    Object.keys(basket).forEach(function (id) { var it = item(id); if (it && basket[id]) { n += basket[id]; total += basket[id] * it.price_cents; } });
    return { n: n, total: total };
  }
  function renderSections() {
    var secs = [];
    S.items.forEach(function (i) { var s = i.section || 'Other'; if (secs.indexOf(s) < 0) secs.push(s); });
    var nav = $('ks-sections');
    nav.hidden = secs.length < 2;
    if (secs.length < 2) { section = null; return; }
    if (section && secs.indexOf(section) < 0) section = null;
    nav.innerHTML = '<button type="button" data-sec=""' + (section ? '' : ' class="active"') + '>All</button>' + secs.map(function (s) {
      return '<button type="button" data-sec="' + esc(s) + '" style="--h:' + NevetLook.hue(s) + '"' + (s === section ? ' class="active"' : '') + '>' + esc(s) + '</button>';
    }).join('');
  }
  function renderGrid() {
    var list = S.items.filter(function (i) { return !section || (i.section || 'Other') === section; });
    $('ks-grid').innerHTML = list.length ? list.map(function (it) {
      var n = basket[it.id] || 0, e = NevetLook.emoji(it);
      return '<button type="button" class="ks-item' + (n ? ' in' : '') + '" data-id="' + it.id + '" style="--h:' + NevetLook.hue(it.section || 'Other') + '"' + (it.out ? ' disabled' : '') + '>' +
        (n ? '<span class="ks-n">' + n + '</span>' : '') + (e ? '<span class="ks-emoji" aria-hidden="true">' + e + '</span>' : '') +
        '<span class="ks-item-name">' + esc(it.item) + '</span>' +
        '<span class="ks-price">' + (it.out ? 'Sold out' : money(it.price_cents) + (it.unit && it.unit !== 'pcs' ? ' <small>/ ' + esc(it.unit) + '</small>' : '')) + '</span>' +
        (it.few && !it.out ? '<span class="ks-few">Only a few left</span>' : '') + '</button>';
    }).join('') : '<p class="ks-none">Nothing to buy here right now. Please ask the crew.</p>';
  }
  function renderBar() {
    var t = totals();
    $('ks-count').textContent = t.n ? '🧺 ' + t.n + (t.n === 1 ? ' thing' : ' things') : '🧺 Your basket is empty';
    $('ks-total').textContent = t.n ? money(t.total) : '';
    $('ks-pay').disabled = !t.n;
    $('ks-pay').textContent = t.n ? 'Pay ' + money(t.total) + ' ›' : 'Pay';
    root.classList.toggle('has-basket', !!t.n);
  }
  function render() { renderSections(); renderGrid(); renderBar(); if (!$('ks-sheet').hidden) renderSheet(); }

  function add(id, d) {
    var it = item(id);
    if (!it || (it.out && d > 0)) return;
    var n = Math.max(0, Math.min(QTY_MAX, (basket[id] || 0) + d));
    if (n) basket[id] = n; else delete basket[id];
    render();
  }
  $('ks-sections').addEventListener('click', function (e) {
    var b = e.target.closest('[data-sec]');
    if (b) { section = b.dataset.sec || null; renderSections(); renderGrid(); }
  });
  $('ks-grid').addEventListener('click', function (e) {
    var b = e.target.closest('.ks-item');
    if (!b || b.disabled) return;
    add(b.dataset.id, 1);
    var el = $('ks-grid').querySelector('[data-id="' + b.dataset.id + '"]');
    if (el && el.animate) el.animate([{ transform: 'scale(0.95)' }, { transform: 'scale(1)' }], { duration: 160 });
    if (navigator.vibrate) navigator.vibrate(12);
  });

  function renderSheet() {
    var t = totals(), ids = Object.keys(basket);
    $('ks-sheet').innerHTML = '<div class="ks-sheet-head"><h2>Your basket</h2><button type="button" class="ks-x" id="ks-sheet-close" aria-label="Close">✕</button></div>' +
      (ids.length ? '<ul class="ks-lines">' + ids.map(function (id) {
        var it = item(id);
        return '<li><span class="ks-line-name">' + (NevetLook.emoji(it) ? NevetLook.emoji(it) + ' ' : '') + esc(it.item) + '<small>' + money(it.price_cents) + ' each</small></span>' +
          '<span class="ks-stepper"><button type="button" data-d="-1" data-id="' + id + '" aria-label="One less">−</button><b>' + basket[id] + '</b>' +
          '<button type="button" data-d="1" data-id="' + id + '" aria-label="One more">+</button></span><span class="ks-line-total">' + money(basket[id] * it.price_cents) + '</span></li>';
      }).join('') + '</ul><p class="ks-sum">Total <b>' + money(t.total) + '</b></p>' +
      '<button type="button" class="ks-pay ks-wide" id="ks-sheet-pay">Pay ' + money(t.total) + ' ›</button>' +
      '<button type="button" class="ks-link" id="ks-empty">Empty the basket</button>'
      : '<p class="ks-none">Nothing in it yet: tap what you’d like.</p>');
    $('ks-sheet-close').addEventListener('click', closeSheet);
    $('ks-sheet').querySelectorAll('[data-d]').forEach(function (b) { b.addEventListener('click', function () { add(b.dataset.id, +b.dataset.d); }); });
    if ($('ks-sheet-pay')) $('ks-sheet-pay').addEventListener('click', function () { closeSheet(); pay(); });
    if ($('ks-empty')) $('ks-empty').addEventListener('click', function () { basket = {}; closeSheet(); render(); });
  }
  function openSheet() { renderSheet(); $('ks-sheet').hidden = false; $('ks-sheet-back').hidden = false; }
  function closeSheet() { $('ks-sheet').hidden = true; $('ks-sheet-back').hidden = true; }
  $('ks-basket').addEventListener('click', function () { if ($('ks-sheet').hidden) openSheet(); else closeSheet(); });
  $('ks-sheet-back').addEventListener('click', closeSheet);
  $('ks-pay').addEventListener('click', pay);

  // ---------------------------------------------------------------- paying: the QR code, waiting, thank you
  var payment = null, pollTimer = null, payStarted = 0, paying = false, doneTimer = null;
  function show(name, html) {
    screen = name;
    var el = $('ks-screen');
    el.className = 'ks-screen is-' + name;
    el.innerHTML = html;
    el.hidden = false;
  }
  function hideScreen() { screen = 'menu'; $('ks-screen').hidden = true; $('ks-screen').innerHTML = ''; }
  function ref() { return 'k' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

  function pay() {
    var t = totals();
    if (!t.n || paying) return;
    if (!S.ready) { toast('Paying here isn’t set up yet. Please ask the crew.'); return; }
    paying = true;
    show('starting', '<div class="ks-card"><div class="ks-spin" aria-hidden="true"></div><p>Getting your QR code…</p></div>');
    api('POST', API + '/orders', { client_ref: ref(), lines: Object.keys(basket).map(function (id) { return { item_id: +id, qty: basket[id] }; }) })
      .then(function (r) {
        paying = false;
        payment = r.payment; payStarted = Date.now();
        showQr();
        poll();
      }, function (e) {
        paying = false; hideScreen();
        toast(e.message);
        refresh();
      });
  }
  function showQr() {
    show('pay', '<div class="ks-card">' +
      '<p class="ks-step">Scan to pay</p><p class="ks-amount">' + money(payment.amount_cents) + '</p>' +
      '<div class="ks-qr">' + (payment.qr_svg || '') + '</div>' +
      '<ol class="ks-how"><li>Open your phone’s <b>camera</b></li><li>Point it at the code</li><li>Pay on your phone</li></ol>' +
      (S.test ? '<p class="ks-note">🧪 Test: tap "Pay (test)" on your phone. No real money.</p>' : '') +
      '<p class="ks-waiting"><span class="ks-dot"></span> Waiting for your payment…</p>' +
      '<button type="button" class="ks-ghost" id="ks-cancel">Cancel</button></div>');
    $('ks-cancel').addEventListener('click', function () { cancelPayment(false); });
  }
  function poll() {
    clearTimeout(pollTimer);
    if (!payment || screen !== 'pay' && screen !== 'still-paying') return;
    pollTimer = setTimeout(function () {
      api('GET', API + '/payments/' + payment.id).then(function (p) {
        if (!payment || p.id !== payment.id) return;
        if (p.status === 'paid') paid(p);
        else if (p.status === 'pending') poll();
        else failed(p.status);
      }, function () { poll(); });
    }, 2000);
  }
  function paid(p) {
    clearTimeout(pollTimer);
    var o = p.order || {};
    basket = {}; payment = null;
    show('paid', '<div class="ks-card"><p class="ks-tick" aria-hidden="true">✓</p><h2>Thank you!</h2>' +
      '<p class="ks-amount">' + money(o.total_cents) + ' paid</p>' +
      (o.number ? '<p class="ks-order">Order <b>' + o.number + '</b></p>' : '') +
      ((o.lines || []).length ? '<p class="ks-take">Please take: ' + o.lines.map(function (l) { return l.qty + ' × ' + esc(l.name); }).join(', ') + '</p>' : '') +
      '<button type="button" class="ks-pay ks-wide" id="ks-done">Done</button></div>');
    if (navigator.vibrate) navigator.vibrate([30, 60, 40]);
    $('ks-done').addEventListener('click', nextCustomer);
    clearTimeout(doneTimer); doneTimer = setTimeout(nextCustomer, 12000);
    render(); refresh();
  }
  function failed(status) {
    clearTimeout(pollTimer);
    payment = null;
    var why = { failed: 'The payment didn’t go through.', expired: 'The QR code ran out of time.', cancelled: 'The payment was cancelled.' }[status] || 'The payment didn’t go through.';
    show('failed', '<div class="ks-card"><p class="ks-tick is-no" aria-hidden="true">!</p><h2>' + why + '</h2><p>Nothing was charged. Your basket is still here.</p>' +
      '<button type="button" class="ks-pay ks-wide" id="ks-again">Try again</button><button type="button" class="ks-ghost" id="ks-back">Back to the menu</button></div>');
    $('ks-again').addEventListener('click', function () { hideScreen(); pay(); });
    $('ks-back').addEventListener('click', hideScreen);
    refresh();
  }
  function cancelPayment(reset) {
    clearTimeout(pollTimer);
    var p = payment;
    payment = null;
    if (reset) basket = {};
    hideScreen(); render();
    if (!p) return Promise.resolve();
    return api('POST', API + '/payments/' + p.id + '/cancel').then(function (r) {
      if (r.payment && r.payment.status === 'paid') { payment = p; paid(r.payment); }      // they had paid after all
      else refresh();
    }, function (e) { toast(e.message); });
  }
  function nextCustomer() { clearTimeout(doneTimer); basket = {}; section = null; hideScreen(); closeSheet(); render(); window.scrollTo(0, 0); }

  // ---------------------------------------------------------------- left alone: clear it for the next customer
  var lastTouch = Date.now(), askTimer = null;
  ['pointerdown', 'keydown'].forEach(function (ev) { document.addEventListener(ev, function () { lastTouch = Date.now(); }, true); });
  function stillThere(kind) {
    var secs = kind === 'pay' ? 30 : 20;
    var back = screen === 'pay' ? 'pay' : 'menu';
    show(kind === 'pay' ? 'still-paying' : 'still', '<div class="ks-card"><h2>' + (kind === 'pay' ? 'Still paying?' : 'Still there?') + '</h2>' +
      '<p>We’ll start over in <b id="ks-left">' + secs + '</b> seconds.</p>' +
      '<button type="button" class="ks-pay ks-wide" id="ks-here">' + (kind === 'pay' ? 'Yes, I’m paying' : 'Yes, I’m here') + '</button>' +
      '<button type="button" class="ks-ghost" id="ks-over">Start over</button></div>');
    clearInterval(askTimer);
    askTimer = setInterval(function () {
      secs -= 1;
      if ($('ks-left')) $('ks-left').textContent = secs;
      if (secs <= 0) { clearInterval(askTimer); startOver(); }
    }, 1000);
    $('ks-here').addEventListener('click', function () {
      clearInterval(askTimer); lastTouch = Date.now();
      if (back === 'pay' && payment) { payStarted = Date.now(); showQr(); poll(); } else hideScreen();
    });
    $('ks-over').addEventListener('click', function () { clearInterval(askTimer); startOver(); });
  }
  function startOver() {
    clearInterval(askTimer);
    if (payment) cancelPayment(true).then(nextCustomer); else nextCustomer();
  }
  setInterval(function () {
    var idle = (Date.now() - lastTouch) / 1000;
    if (screen === 'menu' && totals().n && idle > S.idle_s) { closeSheet(); stillThere('menu'); }
    else if (screen === 'pay' && (Date.now() - payStarted) / 1000 > S.pay_wait_s && idle > 30) stillThere('pay');
  }, 1000);

  // ---------------------------------------------------------------- keeping the menu up to date
  function refresh() {
    return api('GET', API).then(function (st) {
      S.items = st.items; S.place = st.place; S.ready = st.ready; S.test = st.test;
      Object.keys(basket).forEach(function (id) { var it = item(id); if (!it || it.out) delete basket[id]; });
      render(); closedScreen();
    }, function () {});
  }
  function closedScreen() {
    if (!S.place.open && screen === 'menu' && !totals().n) {
      show('closed', '<div class="ks-card"><p class="ks-tick is-closed" aria-hidden="true">🌙</p><h2>Sorry, we’re closed right now</h2>' +
        (S.place.hours ? '<p>Hours: ' + esc(S.place.hours) + '</p>' : '') + '</div>');
    } else if (S.place.open && screen === 'closed') hideScreen();
  }
  setInterval(function () { if ((screen === 'menu' && !totals().n) || screen === 'closed') refresh(); }, 30000);

  // ---------------------------------------------------------------- the crew's way out: press and hold ⋯
  var holdTimer = null;
  function holdStart(e) {
    e.preventDefault();
    $('ks-staff').classList.add('holding');
    holdTimer = setTimeout(function () {
      $('ks-staff').classList.remove('holding');
      if (MODE === 'try') { location.href = root.dataset.back; return; }
      show('staff', '<div class="ks-card"><h2>For the crew</h2><p>Leave self-service? This device stops being the self-service register, and a crew member signs in to use it as a register again.</p>' +
        '<button type="button" class="ks-pay ks-wide" id="ks-leave">Leave self-service</button><button type="button" class="ks-ghost" id="ks-stay">Stay</button></div>');
      $('ks-leave').addEventListener('click', function () { if (payment) cancelPayment(true); $('ks-exit').submit(); });
      $('ks-stay').addEventListener('click', hideScreen);
    }, 1500);
  }
  function holdEnd() { clearTimeout(holdTimer); $('ks-staff').classList.remove('holding'); }
  $('ks-staff').addEventListener('pointerdown', holdStart);
  ['pointerup', 'pointerleave', 'pointercancel'].forEach(function (ev) { $('ks-staff').addEventListener(ev, holdEnd); });
  $('ks-staff').addEventListener('contextmenu', function (e) { e.preventDefault(); });

  // ---------------------------------------------------------------- a kiosk: the screen stays on, full screen
  var lock = null;
  function keepAwake() {
    if (!navigator.wakeLock || document.visibilityState !== 'visible') return;
    navigator.wakeLock.request('screen').then(function (l) { lock = l; }, function () {});
  }
  document.addEventListener('visibilitychange', function () { if (!lock || lock.released) keepAwake(); });
  keepAwake();
  if (MODE === 'kiosk') {
    document.addEventListener('pointerdown', function () {
      var el = document.documentElement;
      if (!document.fullscreenElement && el.requestFullscreen) el.requestFullscreen().catch(function () {});
    }, true);
    history.pushState(null, '', location.href);                     // Back stays here
    window.addEventListener('popstate', function () { history.pushState(null, '', location.href); });
  }

  render(); closedScreen();
  window.NevetKiosk = { state: function () { return { S: S, basket: basket, screen: screen, payment: payment, totals: totals() }; } };
})();
