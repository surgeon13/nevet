/* POS mode: the till of one point of sale (templates/pos.html, pos.py, /api/pos/<id>/*).
 *
 * Tap the menu to build an order, then pay (cash, card, tokens, other) or keep it open as a tab. A member on the
 * order gets the place's member discount. Each device remembers which till (terminal) it is. The menu button holds
 * the day's sales (and voids), closing the shift with a cash count, the menu editor (with starter menus) and the
 * tills. Prices always come from the server: the device only says what and how many.
 */
(function () {
  'use strict';
  var S = window.NEVET_POS;
  var root = document.getElementById('pos');
  if (!S || !root) return;
  var API = root.dataset.api, PLACE_API = root.dataset.placeApi;
  var CSRF = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  function $(id) { return document.getElementById(id); }

  // ---------------------------------------------------------------- helpers
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function api(method, url, body) {
    return fetch(url, {
      method: method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || ('Something went wrong (' + r.status + ').'));
        return j;
      });
    }, function () { throw new Error("Can't reach Nevet. The order is still here: try again in a moment."); });
  }
  function store(key, val) {
    try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { return null; }
  }
  function money(c) {
    if (c == null) return '';
    var neg = c < 0; c = Math.abs(Math.round(c));
    return (neg ? '-' : '') + (S.place.currency || '') + Math.floor(c / 100).toLocaleString() + (c % 100 ? '.' + ('0' + c % 100).slice(-2) : '');
  }
  function cents(v) { var n = parseFloat(String(v || '').replace(',', '.')); return isNaN(n) ? null : Math.round(n * 100); }
  function qty(q) { return q == null ? '' : (Math.round(q * 1000) / 1000).toString(); }
  function time(iso) { return iso ? iso.slice(11, 16) : ''; }
  var toastTimer;
  function toast(text) {
    var t = $('pos-toast');
    t.textContent = text; t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 4000);
  }

  // ---------------------------------------------------------------- state
  var TKEY = 'nevet-till-' + S.place.id;
  var terminal = null, section = store('nevet-till-section-' + S.place.id) || '';
  var order;
  function newOrder() { order = { id: null, lines: {}, label: '', customer: null, discount: null, note: '' }; }
  newOrder();
  function byId(id) { for (var i = 0; i < S.items.length; i++) if (S.items[i].id === id) return S.items[i]; return null; }
  function forSale() { return S.items.filter(function (it) { return it.price_cents != null; }); }

  function pickTerminal() {
    var saved = +store(TKEY);
    terminal = S.terminals.filter(function (t) { return t.id === saved; })[0] || null;
    if (!terminal && S.terminals.length === 1) { terminal = S.terminals[0]; store(TKEY, terminal.id); }
    if (!terminal && !S.terminals.length) {
      return api('POST', API + '/terminals', { name: 'Till 1' }).then(function (r) {
        S.terminals = r.terminals; terminal = r.terminals[0]; store(TKEY, terminal.id); renderTop();
      }).catch(function (e) { toast(e.message); });
    }
    if (!terminal) openTills(true);
  }

  // ---------------------------------------------------------------- top bar, sections, menu grid
  function renderTop() {
    $('pos-place').textContent = S.place.name;
    $('pos-terminal').textContent = (terminal ? terminal.name : 'Pick this till') + ' · ' + S.me.name;
    var st = S.statuses.filter(function (x) { return x.id === S.place.status; })[0];
    var b = $('pos-status');
    b.textContent = st ? st.label : 'Status';
    b.style.setProperty('--c', st ? st.color : '#8a8f8a');
    var n = S.tabs.length;
    $('pos-tabs-n').hidden = !n; $('pos-tabs-n').textContent = n;
  }
  function sections() {
    var seen = {}, out = [];
    forSale().forEach(function (it) { var s = it.section || 'Other'; if (!seen[s]) { seen[s] = 1; out.push(s); } });
    return out;
  }
  function renderMenu() {
    var secs = sections(), nav = $('pos-sections');
    if (section && secs.indexOf(section) < 0) section = '';
    nav.hidden = secs.length < 2;
    nav.innerHTML = '<button type="button" data-sec=""' + (section ? '' : ' class="active"') + '>All</button>' +
      secs.map(function (s) { return '<button type="button" data-sec="' + esc(s) + '"' + (s === section ? ' class="active"' : '') + '>' + esc(s) + '</button>'; }).join('');
    nav.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () { section = b.dataset.sec; store('nevet-till-section-' + S.place.id, section); renderMenu(); });
    });
    var list = forSale().filter(function (it) { return !section || (it.section || 'Other') === section; });
    var grid = $('pos-grid');
    if (!forSale().length) {
      grid.innerHTML = '<div class="pos-empty"><h2>Set up the menu</h2><p>Start from a ready menu (you can change everything after), or add items one by one.</p>' +
        '<div class="pos-presets">' + S.presets.map(function (p) { return '<button type="button" class="btn btn-ghost" data-preset="' + p.id + '">' + esc(p.label) + '</button>'; }).join('') + '</div>' +
        '<button type="button" class="btn btn-primary" id="pos-add-first">+ Add an item</button></div>';
      grid.querySelectorAll('[data-preset]').forEach(function (b) { b.addEventListener('click', function () { addPreset(b.dataset.preset); }); });
      $('pos-add-first').addEventListener('click', function () { editItem(null); });
      return;
    }
    grid.innerHTML = list.map(function (it) {
      var inOrder = order.lines[it.id] || 0;
      var left = it.qty == null ? '' : it.out ? 'Sold out' : qty(Math.max(0, it.qty - inOrder)) + ' left';
      return '<button type="button" class="pos-item' + (it.out ? ' is-out' : it.low_now ? ' is-low' : '') + (inOrder ? ' in-order' : '') + '" data-item="' + it.id + '"' + (it.out ? ' disabled' : '') + '>' +
             '<span class="pos-item-name">' + esc(it.item) + '</span><span class="pos-item-price">' + money(it.price_cents) + '</span>' +
             (left ? '<span class="pos-item-left">' + left + '</span>' : '') + (inOrder ? '<span class="pos-item-n">' + inOrder + '</span>' : '') + '</button>';
    }).join('');
    grid.querySelectorAll('[data-item]').forEach(function (b) {
      b.addEventListener('click', function () { add(+b.dataset.item, 1); });
    });
  }

  // ---------------------------------------------------------------- the order
  function add(id, n) {
    var it = byId(id);
    if (!it) return;
    var q = (order.lines[id] || 0) + n;
    if (n > 0 && it.qty != null && q > it.qty + (order.saved && order.saved[id] || 0)) { toast('Only ' + qty(it.qty) + ' ' + (it.unit || '') + ' of ' + it.item + ' left.'); return; }
    if (q <= 0) delete order.lines[id]; else order.lines[id] = q;
    renderOrder(); renderMenu();
    if (navigator.vibrate && n > 0) navigator.vibrate(12);
  }
  function totals() {
    var sub = 0;
    Object.keys(order.lines).forEach(function (id) { var it = byId(+id); if (it) sub += it.price_cents * order.lines[id]; });
    var pct = order.discount != null ? order.discount : (order.customer ? (S.place.member_discount || 0) : 0);
    var total = Math.round(sub * (1 - pct / 100));
    return { sub: sub, pct: pct, total: total, n: Object.keys(order.lines).reduce(function (s, id) { return s + order.lines[id]; }, 0) };
  }
  function renderOrder() {
    var ids = Object.keys(order.lines), t = totals();
    $('pos-order-title').textContent = order.id ? 'Tab: ' + (order.label || (order.customer && order.customer.name) || '') : 'New order';
    $('pos-member').textContent = order.customer ? '👤 ' + order.customer.name : '👤 Member';
    $('pos-member').classList.toggle('active', !!order.customer);
    $('pos-discount').textContent = t.pct ? '−' + t.pct + '%' : '% Discount';
    $('pos-discount').classList.toggle('active', !!t.pct);
    $('pos-lines').innerHTML = ids.length ? ids.map(function (id) {
      var it = byId(+id), q = order.lines[id];
      if (!it) return '';
      return '<li><span class="pos-line-name">' + esc(it.item) + '<small>' + money(it.price_cents) + '</small></span>' +
             '<span class="pos-step"><button type="button" data-step="-1" data-id="' + id + '" aria-label="One less">−</button><b>' + q + '</b>' +
             '<button type="button" data-step="1" data-id="' + id + '" aria-label="One more">+</button></span>' +
             '<span class="pos-line-total">' + money(it.price_cents * q) + '</span></li>';
    }).join('') : '<li class="pos-lines-empty">Tap the menu to add things.</li>';
    $('pos-lines').querySelectorAll('[data-step]').forEach(function (b) {
      b.addEventListener('click', function () { add(+b.dataset.id, +b.dataset.step); });
    });
    $('pos-totals').innerHTML = (t.pct ? '<p><span>Subtotal</span><span>' + money(t.sub) + '</span></p><p><span>Discount ' + t.pct + '%' + (order.customer && order.discount == null ? ' (member)' : '') + '</span><span>−' + money(t.sub - t.total) + '</span></p>' : '') +
                               '<p class="pos-total"><span>Total</span><span>' + money(t.total) + '</span></p>';
    $('pos-pay').textContent = t.n ? 'Pay ' + money(t.total) : 'Pay';
    $('pos-pay').disabled = !t.n;
    $('pos-keep').disabled = !t.n && !order.id;
    $('pos-keep').textContent = order.id ? 'Save tab' : 'Keep as tab';
    $('pos-clear').textContent = order.id ? 'Drop tab' : 'Clear';
    $('pos-peek-text').textContent = t.n ? t.n + ' item' + (t.n === 1 ? '' : 's') + (order.id ? ' · ' + (order.label || 'tab') : '') : 'Nothing yet';
    $('pos-peek-total').textContent = t.n ? money(t.total) : '';
    root.classList.toggle('has-order', t.n > 0);
  }
  function linesBody() {
    return Object.keys(order.lines).map(function (id) { return { item_id: +id, qty: order.lines[id] }; });
  }
  function orderBody(extra) {
    return Object.assign({ id: order.id, terminal_id: terminal && terminal.id, label: order.label || (order.customer && order.customer.name) || '',
                           customer_id: order.customer && order.customer.id, discount_pct: order.discount, note: order.note, lines: linesBody() }, extra);
  }
  function afterSave(r) {
    applyState(r.state);
    newOrder(); renderOrder(); renderMenu();
    root.classList.remove('order-open');
  }

  $('pos-peek').addEventListener('click', function () { root.classList.toggle('order-open'); });
  $('pos-clear').addEventListener('click', function () {
    if (order.id) {
      if (!confirm('Drop this tab? Everything on it goes back into stock.')) return;
      api('POST', API + '/orders/' + order.id + '/void', { reason: 'tab dropped' }).then(function (r) { afterSave(r); toast('Tab dropped.'); }).catch(function (e) { toast(e.message); });
      return;
    }
    newOrder(); renderOrder(); renderMenu();
  });
  $('pos-keep').addEventListener('click', function () {
    var name = order.label || (order.customer && order.customer.name) || '';
    dialog('<h2>Keep it open as a tab</h2><p class="muted">Pay it later from <b>Tabs</b>, on any till here.</p>' +
      '<label class="pos-field">Name of the tab<input id="tab-name" maxlength="30" value="' + esc(name) + '" placeholder="e.g. Table 4, or a name"></label>' +
      '<div class="pos-quick">' + ['Table 1', 'Table 2', 'Table 3', 'Table 4', 'Bar'].map(function (x) { return '<button type="button" class="pos-chip" data-q="' + x + '">' + x + '</button>'; }).join('') + '</div>' +
      '<button type="button" class="btn btn-primary pos-wide" id="tab-save">Keep the tab</button>');
    $('pos-dialog-body').querySelectorAll('[data-q]').forEach(function (b) { b.addEventListener('click', function () { $('tab-name').value = b.dataset.q; }); });
    $('tab-name').focus();
    $('tab-save').addEventListener('click', function () {
      order.label = $('tab-name').value.trim();
      if (!order.label && !order.customer) { toast('Give the tab a name.'); return; }
      api('POST', API + '/orders', orderBody({ action: 'keep' })).then(function (r) { closeDialog(); afterSave(r); toast('Tab kept: ' + (r.order.label || r.order.customer_name)); })
        .catch(function (e) { toast(e.message); });
    });
  });

  // ---------------------------------------------------------------- paying
  $('pos-pay').addEventListener('click', function () {
    var t = totals();
    if (!t.n) return;
    dialog('<h2>Pay ' + money(t.total) + '</h2><div class="pos-methods">' + S.methods.map(function (m) {
      return '<button type="button" class="pos-method" data-m="' + m.id + '"><span>' + m.emoji + '</span>' + esc(m.label) + '</button>';
    }).join('') + '</div><div id="pay-cash" hidden><label class="pos-field">Cash given<input id="pay-given" inputmode="decimal" placeholder="' + (t.total / 100) + '"></label>' +
      '<div class="pos-quick" id="pay-quick"></div><p class="pos-change" id="pay-change"></p></div>' +
      '<button type="button" class="btn btn-primary pos-wide" id="pay-ok" disabled>Pick how it’s paid</button>');
    var method = null;
    var quick = [t.total], steps = [1000, 2000, 5000, 10000, 20000];
    steps.forEach(function (s) { var up = Math.ceil(t.total / s) * s; if (up > t.total && quick.indexOf(up) < 0 && quick.length < 5) quick.push(up); });
    $('pay-quick').innerHTML = quick.map(function (c, i) { return '<button type="button" class="pos-chip" data-c="' + c + '">' + (i ? money(c) : 'Exact') + '</button>'; }).join('');
    function change() {
      var g = cents($('pay-given').value), el = $('pay-change');
      if (g == null) { el.textContent = ''; return; }
      el.textContent = g < t.total ? 'Short by ' + money(t.total - g) : 'Change: ' + money(g - t.total);
      el.classList.toggle('is-short', g < t.total);
    }
    $('pay-quick').querySelectorAll('[data-c]').forEach(function (b) { b.addEventListener('click', function () { $('pay-given').value = (+b.dataset.c / 100); change(); }); });
    $('pay-given').addEventListener('input', change);
    $('pos-dialog-body').querySelectorAll('[data-m]').forEach(function (b) {
      b.addEventListener('click', function () {
        method = b.dataset.m;
        $('pos-dialog-body').querySelectorAll('[data-m]').forEach(function (x) { x.classList.toggle('active', x === b); });
        $('pay-cash').hidden = method !== 'cash';
        $('pay-ok').disabled = false;
        $('pay-ok').textContent = 'Paid ' + money(t.total) + ' · ' + (S.methods.filter(function (m) { return m.id === method; })[0] || {}).label;
        if (method === 'cash') $('pay-given').focus();
      });
    });
    $('pay-ok').addEventListener('click', function () {
      var given = method === 'cash' ? $('pay-given').value : null;
      if (method === 'cash' && given && cents(given) < t.total) { toast('That’s less than the total.'); return; }
      $('pay-ok').disabled = true;
      api('POST', API + '/orders', orderBody({ action: 'pay', method: method, given: given })).then(function (r) {
        afterSave(r); receipt(r.order);
      }).catch(function (e) { $('pay-ok').disabled = false; toast(e.message); });
    });
  });

  function receipt(o, old) {
    var sub = o.subtotal_cents, h = '<div class="pos-receipt" id="pos-receipt"><h2>' + esc(S.place.name) + '</h2>' +
      '<p class="pos-r-meta">' + (o.status === 'void' ? '<b class="pos-void">VOID</b> · ' : '') + 'Receipt ' + (o.number || '—') + ' · ' + esc((o.paid_at || o.opened_at || '').replace('T', ' ').slice(0, 16)) + '</p><table>' +
      o.lines.map(function (l) { return '<tr><td>' + l.qty + ' × ' + esc(l.name) + '</td><td>' + money(l.qty * l.price_cents) + '</td></tr>'; }).join('') + '</table>' +
      (o.discount_pct ? '<p class="pos-r-row"><span>Discount ' + o.discount_pct + '%</span><span>−' + money(sub - o.total_cents) + '</span></p>' : '') +
      '<p class="pos-r-row pos-r-total"><span>Total</span><span>' + money(o.total_cents) + '</span></p>' +
      '<p class="pos-r-row"><span>' + esc(o.method_label || '') + '</span><span>' + (o.given_cents != null ? money(o.given_cents) : '') + '</span></p>' +
      (o.given_cents != null && o.given_cents > o.total_cents ? '<p class="pos-r-row pos-r-change"><span>Change</span><span>' + money(o.given_cents - o.total_cents) + '</span></p>' : '') +
      '<p class="pos-r-meta">' + esc([o.seller_name && 'Served by ' + o.seller_name, o.terminal_name, o.customer_name && 'Member: ' + o.customer_name].filter(Boolean).join(' · ')) + '</p>' +
      (S.place.receipt_note ? '<p class="pos-r-note">' + esc(S.place.receipt_note) + '</p>' : '') + '</div>' +
      '<div class="pos-dialog-actions"><button type="button" class="btn btn-ghost" id="r-print">Print</button>' +
      (old ? '' : '<button type="button" class="btn btn-primary" id="r-new">New sale</button>') + '</div>';
    dialog(h, 'is-receipt');
    $('r-print').addEventListener('click', function () { window.print(); });
    if ($('r-new')) $('r-new').addEventListener('click', closeDialog);
  }

  // ---------------------------------------------------------------- members and discounts
  $('pos-member').addEventListener('click', function () {
    dialog('<h2>Who is it for?</h2><p class="muted">A member gets ' + (S.place.member_discount ? '<b>' + S.place.member_discount + '% off</b>' : 'their visits counted') + '.</p>' +
      '<label class="pos-field"><input id="m-q" placeholder="Search a name" autocomplete="off"></label><ul class="pos-list" id="m-list"><li class="muted">Loading…</li></ul>' +
      (order.customer ? '<button type="button" class="btn btn-ghost pos-wide" id="m-none">No member on this order</button>' : ''));
    function load() {
      api('GET', API + '/members?q=' + encodeURIComponent($('m-q').value)).then(function (r) {
        $('m-list').innerHTML = r.members.length ? r.members.map(function (m) {
          return '<li><button type="button" data-m="' + m.id + '" data-name="' + esc(m.name) + '"><b>' + esc(m.name) + '</b><small>' +
                 (m.visits ? m.visits + ' visit' + (m.visits === 1 ? '' : 's') + ' · ' + money(m.spent_cents) + ' · last ' + esc((m.last || '').slice(0, 10)) : 'First time here') + '</small></button></li>';
        }).join('') : '<li class="muted">Nobody by that name.</li>';
        $('m-list').querySelectorAll('[data-m]').forEach(function (b) {
          b.addEventListener('click', function () { order.customer = { id: +b.dataset.m, name: b.dataset.name }; closeDialog(); renderOrder(); });
        });
      }).catch(function (e) { $('m-list').innerHTML = '<li class="muted">' + esc(e.message) + '</li>'; });
    }
    var timer; $('m-q').addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(load, 200); });
    load();
    if ($('m-none')) $('m-none').addEventListener('click', function () { order.customer = null; closeDialog(); renderOrder(); });
  });
  $('pos-discount').addEventListener('click', function () {
    dialog('<h2>Discount</h2><div class="pos-quick">' + [0, 5, 10, 15, 20, 50, 100].map(function (p) {
      return '<button type="button" class="pos-chip" data-p="' + p + '">' + (p ? p + '%' : 'None') + '</button>'; }).join('') + '</div>' +
      '<label class="pos-field">Or another %<input id="d-pct" inputmode="decimal" placeholder="e.g. 12"></label>' +
      (order.customer && S.place.member_discount ? '<p class="muted">Members get ' + S.place.member_discount + '% here. <button type="button" class="link" id="d-member">Use that</button></p>' : '') +
      '<button type="button" class="btn btn-primary pos-wide" id="d-ok">Apply</button>');
    function set(p) { order.discount = p; closeDialog(); renderOrder(); }
    $('pos-dialog-body').querySelectorAll('[data-p]').forEach(function (b) { b.addEventListener('click', function () { set(+b.dataset.p); }); });
    $('d-ok').addEventListener('click', function () { var v = parseFloat($('d-pct').value); if (!isNaN(v) && v >= 0 && v <= 100) set(v); else toast('A percentage from 0 to 100.'); });
    if ($('d-member')) $('d-member').addEventListener('click', function () { set(null); });
  });

  // ---------------------------------------------------------------- tabs
  $('pos-tabs-btn').addEventListener('click', openTabs);
  function openTabs() {
    var h = '<h2>Open tabs</h2>';
    h += S.tabs.length ? '<ul class="pos-list">' + S.tabs.map(function (t) {
      return '<li><button type="button" data-tab="' + t.id + '"><b>' + esc(t.label || t.customer_name || 'Tab') + '</b><small>' + t.n + ' item' + (t.n === 1 ? '' : 's') + ' · since ' + time(t.opened_at) + '</small><span>' + money(t.total_cents) + '</span></button></li>';
    }).join('') + '</ul>' : '<p class="muted">No open tabs. Build an order and tap <b>Keep as tab</b>.</p>';
    dialog(h);
    $('pos-dialog-body').querySelectorAll('[data-tab]').forEach(function (b) {
      b.addEventListener('click', function () {
        if (Object.keys(order.lines).length && !order.id && !confirm('Put the order you’re making aside and open this tab?')) return;
        api('GET', API + '/orders/' + b.dataset.tab).then(function (o) {
          newOrder();
          order.id = o.id; order.label = o.label || ''; order.saved = {};
          order.customer = o.customer_id ? { id: o.customer_id, name: o.customer_name } : null;
          order.discount = o.discount_pct || null;
          if (order.customer && o.discount_pct === S.place.member_discount) order.discount = null;
          o.lines.forEach(function (l) { order.lines[l.item_id] = (order.lines[l.item_id] || 0) + l.qty; order.saved[l.item_id] = (order.saved[l.item_id] || 0) + l.qty; });
          closeDialog(); renderOrder(); renderMenu(); root.classList.add('order-open');
        }).catch(function (e) { toast(e.message); });
      });
    });
  }

  // ---------------------------------------------------------------- status
  $('pos-status').addEventListener('click', function () {
    dialog('<h2>How is it going?</h2><p class="muted">Everyone sees this on the map and in the control room.</p><div class="pos-statuses">' + S.statuses.map(function (x) {
      return '<button type="button" class="pos-chip' + (x.id === S.place.status ? ' active' : '') + '" data-s="' + x.id + '" style="--c:' + x.color + '">' + esc(x.label) + '</button>';
    }).join('') + '</div><label class="pos-field">Note (optional)<input id="s-note" maxlength="120" placeholder="e.g. Out of ice, need 2 people"></label>');
    $('pos-dialog-body').querySelectorAll('[data-s]').forEach(function (b) {
      b.addEventListener('click', function () {
        api('POST', PLACE_API + '/status', { status: b.dataset.s, note: $('s-note').value }).then(function (d) {
          S.place.status = d.status; renderTop(); closeDialog(); toast(d.status_label + '.');
        }).catch(function (e) { toast(e.message); });
      });
    });
  });

  // ---------------------------------------------------------------- the menu button: sales, menu, tills
  $('pos-menu-btn').addEventListener('click', function () {
    dialog('<h2>' + esc(S.place.name) + '</h2><div class="pos-menu">' +
      '<button type="button" data-go="sales"><span>📊</span><b>Sales</b><small>Today, voids, the CSV</small></button>' +
      '<button type="button" data-go="close"><span>💰</span><b>Close the shift</b><small>Count the cash in the drawer</small></button>' +
      '<button type="button" data-go="menu"><span>📋</span><b>Menu and stock</b><small>Items, prices, starter menus</small></button>' +
      '<button type="button" data-go="tills"><span>🖥️</span><b>Tills</b><small>Which till this device is</small></button>' +
      '<button type="button" data-go="screen"><span>⛶</span><b>Full screen</b><small>For a tablet on the counter</small></button>' +
      '<a href="' + esc(root.dataset.back) + '"><span>🗺️</span><b>Back to the map</b><small>This place on the map</small></a></div>');
    $('pos-dialog-body').querySelectorAll('[data-go]').forEach(function (b) {
      b.addEventListener('click', function () {
        var go = b.dataset.go;
        if (go === 'sales') openSales();
        else if (go === 'close') openClose();
        else if (go === 'menu') openMenu();
        else if (go === 'tills') openTills(false);
        else if (go === 'screen') { closeDialog(); var el = document.documentElement; if (el.requestFullscreen) el.requestFullscreen().catch(function () {}); }
      });
    });
  });

  function bars(rows, key) {
    var max = Math.max.apply(null, rows.map(function (r) { return r[key]; }).concat([1]));
    return rows.map(function (r) { return Math.max(3, Math.round(r[key] / max * 100)); });
  }
  function openSales() {
    dialog('<h2>Sales</h2><p class="muted">Loading…</p>');
    api('GET', API + '/report').then(function (r) {
      var h = '<h2>Sales today</h2><div class="pos-kpis"><p><b>' + money(r.total_cents) + '</b><small>taken</small></p><p><b>' + r.orders + '</b><small>sales</small></p>' +
              '<p><b>' + money(r.average_cents) + '</b><small>average</small></p><p><b>' + r.items_sold + '</b><small>items</small></p></div>';
      if (r.by_method.length) h += '<h3>By payment</h3><table class="pos-table">' + r.by_method.map(function (m) { return '<tr><td>' + esc(m.label) + '</td><td>' + m.orders + '</td><td>' + money(m.cents) + '</td></tr>'; }).join('') + '</table>';
      if (r.by_hour.length) {
        var w = bars(r.by_hour, 'cents');
        h += '<h3>By hour</h3><div class="pos-hours">' + r.by_hour.map(function (x, i) { return '<div title="' + x.hour + ': ' + money(x.cents) + '"><span style="height:' + w[i] + '%"></span><small>' + x.hour.slice(0, 2) + '</small></div>'; }).join('') + '</div>';
      }
      if (r.by_item.length) h += '<h3>What sold</h3><table class="pos-table">' + r.by_item.map(function (i) { return '<tr><td>' + esc(i.name) + '</td><td>' + i.qty + '</td><td>' + money(i.cents) + '</td></tr>'; }).join('') + '</table>';
      if (r.by_terminal.length > 1) h += '<h3>By till</h3><table class="pos-table">' + r.by_terminal.map(function (x) { return '<tr><td>' + esc(x.name) + '</td><td>' + x.orders + '</td><td>' + money(x.cents) + '</td></tr>'; }).join('') + '</table>';
      if (r.by_seller.length) h += '<h3>Who sold</h3><table class="pos-table">' + r.by_seller.map(function (x) { return '<tr><td>' + esc(x.name) + '</td><td>' + x.orders + '</td><td>' + money(x.cents) + '</td></tr>'; }).join('') + '</table>';
      h += '<p class="muted">' + [r.discount_cents ? 'Discounts ' + money(r.discount_cents) : '', r.voids ? r.voids + ' voided (' + money(r.void_cents) + ')' : '', r.open_tabs ? r.open_tabs + ' open tabs (' + money(r.tabs_cents) + ')' : ''].filter(Boolean).join(' · ') + '</p>';
      if (r.recent.length) h += '<h3>Sales</h3><ul class="pos-list">' + r.recent.map(function (o) {
        return '<li><button type="button" data-o="' + o.id + '"><b>#' + o.number + ' · ' + time(o.at) + '</b><small>' + esc([o.label, o.seller, o.terminal].filter(Boolean).join(' · ')) + '</small><span>' + money(o.total_cents) + '</span></button></li>';
      }).join('') + '</ul>';
      h += '<a class="btn btn-ghost pos-wide" href="' + esc(root.dataset.csv) + '">Download every sale (CSV)</a>';
      dialog(h);
      $('pos-dialog-body').querySelectorAll('[data-o]').forEach(function (b) { b.addEventListener('click', function () { showOrder(+b.dataset.o); }); });
    }).catch(function (e) { toast(e.message); });
  }
  function showOrder(id) {
    api('GET', API + '/orders/' + id).then(function (o) {
      receipt(o, true);
      if (o.status === 'paid') {
        var a = document.createElement('button');
        a.type = 'button'; a.className = 'btn btn-ghost pos-void-btn'; a.textContent = 'Void this sale';
        a.addEventListener('click', function () {
          var why = prompt('Why void it? (the stock goes back)', 'Mistake');
          if (why === null) return;
          api('POST', API + '/orders/' + id + '/void', { reason: why }).then(function (r) { applyState(r.state); renderMenu(); toast('Voided.'); openSales(); })
            .catch(function (e) { toast(e.message); });
        });
        $('pos-dialog-body').querySelector('.pos-dialog-actions').prepend(a);
      }
    }).catch(function (e) { toast(e.message); });
  }

  function openClose() {
    dialog('<h2>Close the shift</h2><p class="muted">Loading…</p>');
    api('GET', API + '/report?shift=1' + (terminal ? '&terminal=' + terminal.id : '')).then(function (r) {
      var h = '<h2>Close the shift</h2><p class="muted">' + esc(terminal ? terminal.name : 'All tills') + ' · since ' + esc(r.since.replace('T', ' ').slice(0, 16)) + '</p>' +
              '<div class="pos-kpis"><p><b>' + money(r.total_cents) + '</b><small>taken</small></p><p><b>' + r.orders + '</b><small>sales</small></p><p><b>' + money(r.cash_cents) + '</b><small>in cash</small></p></div>' +
              (r.open_tabs ? '<p class="pos-warn">' + r.open_tabs + ' tab' + (r.open_tabs === 1 ? ' is' : 's are') + ' still open (' + money(r.tabs_cents) + ').</p>' : '') +
              '<label class="pos-field">Float at the start (cash the drawer started with)<input id="c-float" inputmode="decimal" placeholder="0"></label>' +
              '<label class="pos-field">Cash counted in the drawer now<input id="c-count" inputmode="decimal" placeholder="e.g. ' + (r.cash_cents / 100) + '"></label>' +
              '<p class="pos-change" id="c-diff"></p><label class="pos-field">Note<input id="c-note" maxlength="200" placeholder="(optional)"></label>' +
              '<button type="button" class="btn btn-primary pos-wide" id="c-ok">Close the shift</button>' +
              (r.last_close ? '<p class="muted">Last closed ' + esc(r.last_close.closed_at.replace('T', ' ').slice(0, 16)) + '.</p>' : '');
      dialog(h);
      function diff() {
        var f = cents($('c-float').value) || 0, c = cents($('c-count').value), el = $('c-diff');
        if (c == null) { el.textContent = 'The drawer should hold ' + money(f + r.cash_cents) + '.'; el.classList.remove('is-short'); return; }
        var d = c - (f + r.cash_cents);
        el.textContent = d === 0 ? 'Spot on.' : d > 0 ? money(d) + ' more than expected.' : money(-d) + ' short.';
        el.classList.toggle('is-short', d < 0);
      }
      $('c-float').addEventListener('input', diff); $('c-count').addEventListener('input', diff); diff();
      $('c-ok').addEventListener('click', function () {
        api('POST', API + '/close', { terminal_id: terminal && terminal.id, float: $('c-float').value, counted: $('c-count').value, note: $('c-note').value })
          .then(function (x) {
            dialog('<h2>Shift closed</h2><div class="pos-kpis"><p><b>' + money(x.total_cents) + '</b><small>taken</small></p><p><b>' + x.orders + '</b><small>sales</small></p></div>' +
                   '<p>The drawer should hold <b>' + money(x.cash_expected_cents) + '</b>' + (x.cash_counted_cents != null ? ', counted <b>' + money(x.cash_counted_cents) + '</b>: ' +
                   (x.difference_cents === 0 ? 'spot on.' : x.difference_cents > 0 ? money(x.difference_cents) + ' over.' : money(-x.difference_cents) + ' short.') : '.') + '</p>' +
                   '<button type="button" class="btn btn-primary pos-wide" id="c-done">Done</button>');
            $('c-done').addEventListener('click', closeDialog);
          }).catch(function (e) { toast(e.message); });
      });
    }).catch(function (e) { toast(e.message); });
  }

  // ---------------------------------------------------------------- the menu and its stock
  function openMenu() {
    var h = '<h2>Menu and stock</h2><p class="muted">Prices and stock are shared by every till here. Items without a price (ice, cups, volunteers) are stock only.</p>';
    h += S.items.length ? '<ul class="pos-list">' + S.items.map(function (it) {
      return '<li><button type="button" data-edit="' + it.id + '"><b>' + esc(it.item) + '</b><small>' + esc([it.section, it.qty == null ? 'not counted' : qty(it.qty) + ' ' + (it.unit || '') + ' in stock', it.low != null ? 'low at ' + qty(it.low) : ''].filter(Boolean).join(' · ')) +
             '</small><span>' + (it.price_cents == null ? '—' : money(it.price_cents)) + '</span></button></li>';
    }).join('') + '</ul>' : '';
    h += '<button type="button" class="btn btn-primary pos-wide" id="mn-add">+ Add an item</button>' +
         '<h3>Start from a ready menu</h3><div class="pos-presets">' + S.presets.map(function (p) { return '<button type="button" class="btn btn-ghost btn-sm" data-preset="' + p.id + '">' + esc(p.label) + '</button>'; }).join('') + '</div>' +
         '<p class="muted">They add to what’s here (nothing is replaced). Change any price after.</p>';
    dialog(h);
    $('pos-dialog-body').querySelectorAll('[data-edit]').forEach(function (b) { b.addEventListener('click', function () { editItem(byId(+b.dataset.edit)); }); });
    $('mn-add').addEventListener('click', function () { editItem(null); });
    $('pos-dialog-body').querySelectorAll('[data-preset]').forEach(function (b) { b.addEventListener('click', function () { addPreset(b.dataset.preset); }); });
  }
  function editItem(it) {
    it = it || {};
    dialog('<h2>' + (it.id ? esc(it.item) : 'New item') + '</h2><form id="it-form" class="pos-form">' +
      '<label class="pos-field">Name<input name="item" maxlength="40" required value="' + esc(it.item || '') + '" placeholder="e.g. Beer, T-shirt M, Day pass"></label>' +
      '<div class="pos-row"><label class="pos-field">Price (' + esc(S.place.currency) + ')<input name="price" inputmode="decimal" value="' + (it.price_cents == null ? '' : it.price_cents / 100) + '" placeholder="empty: not for sale"></label>' +
      '<label class="pos-field">Section<input name="section" maxlength="24" value="' + esc(it.section || '') + '" placeholder="e.g. Drinks" list="it-secs"></label></div>' +
      '<datalist id="it-secs">' + sections().map(function (s) { return '<option value="' + esc(s) + '">'; }).join('') + '</datalist>' +
      '<div class="pos-row"><label class="pos-field">In stock<input name="qty" inputmode="decimal" value="' + qty(it.qty) + '" placeholder="empty: not counted"></label>' +
      '<label class="pos-field">Unit<input name="unit" maxlength="12" value="' + esc(it.unit || '') + '" placeholder="e.g. bottles"></label>' +
      '<label class="pos-field">Low at<input name="low" inputmode="decimal" value="' + qty(it.low) + '" placeholder="—"></label></div>' +
      '<div class="pos-dialog-actions">' + (it.id ? '<button type="button" class="btn btn-ghost pos-danger" id="it-del">Remove</button>' : '') +
      '<button type="button" class="btn btn-ghost" id="it-back">Back</button><button type="submit" class="btn btn-primary">Save</button></div></form>');
    var f = $('it-form');
    f.elements.item.focus();
    $('it-back').addEventListener('click', openMenu);
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      var body = {};
      ['item', 'price', 'section', 'qty', 'unit', 'low'].forEach(function (k) { body[k] = f.elements[k].value; });
      api('POST', PLACE_API + '/items' + (it.id ? '/' + it.id : ''), body).then(function () { return refresh(); }).then(function () { openMenu(); toast('Saved.'); })
        .catch(function (e2) { toast(e2.message); });
    });
    if ($('it-del')) $('it-del').addEventListener('click', function () {
      if (!confirm('Remove ' + it.item + ' from the menu? Past sales keep it.')) return;
      api('POST', PLACE_API + '/items/' + it.id + '/delete', {}).then(function () { return refresh(); }).then(function () { openMenu(); toast('Removed.'); })
        .catch(function (e2) { toast(e2.message); });
    });
  }
  function addPreset(id) {
    api('POST', PLACE_API + '/preset', { preset: id }).then(function () { return refresh(); }).then(function () {
      toast('Added the menu. Tap ☰ › Menu and stock to change prices.'); if (!$('pos-dialog').hidden) openMenu();
    }).catch(function (e) { toast(e.message); });
  }

  // ---------------------------------------------------------------- tills (terminals)
  function openTills(mustPick) {
    var h = '<h2>' + (mustPick ? 'Which till is this device?' : 'Tills') + '</h2><p class="muted">Each phone, tablet or computer that sells here is a till, so every sale says where it was rung up. This device remembers its till.</p>' +
      '<ul class="pos-list">' + S.terminals.map(function (t) {
        return '<li><button type="button" data-t="' + t.id + '"' + (terminal && terminal.id === t.id ? ' class="active"' : '') + '><b>' + esc(t.name) + '</b><small>' +
               (terminal && terminal.id === t.id ? 'This device' : t.last_seen ? 'Last sale ' + esc(t.last_seen.replace('T', ' ').slice(0, 16)) : 'No sales yet') + '</small><span>' + (terminal && terminal.id === t.id ? '✓' : 'Use') + '</span></button></li>';
      }).join('') + '</ul><div class="pos-row"><label class="pos-field">A new till<input id="t-name" maxlength="30" placeholder="e.g. Bar 2, Door, Tablet"></label></div>' +
      '<button type="button" class="btn btn-ghost pos-wide" id="t-add">+ Add the till</button>' +
      (terminal && S.terminals.length > 1 ? '<button type="button" class="link pos-danger" id="t-del">Remove “' + esc(terminal.name) + '”</button>' : '');
    dialog(h);
    $('pos-dialog-body').querySelectorAll('[data-t]').forEach(function (b) {
      b.addEventListener('click', function () { terminal = S.terminals.filter(function (t) { return t.id === +b.dataset.t; })[0]; store(TKEY, terminal.id); renderTop(); closeDialog(); });
    });
    $('t-add').addEventListener('click', function () {
      api('POST', API + '/terminals', { name: $('t-name').value }).then(function (r) {
        S.terminals = r.terminals; terminal = r.terminals.filter(function (t) { return t.id === r.id; })[0]; store(TKEY, r.id); renderTop(); closeDialog(); toast('This device is now ' + terminal.name + '.');
      }).catch(function (e) { toast(e.message); });
    });
    if ($('t-del')) $('t-del').addEventListener('click', function () {
      if (!confirm('Remove this till? Its past sales stay.')) return;
      api('POST', API + '/terminals/' + terminal.id + '/delete', {}).then(function (r) { S.terminals = r.terminals; terminal = null; store(TKEY, ''); pickTerminal(); renderTop(); })
        .catch(function (e) { toast(e.message); });
    });
  }
  $('pos-where').addEventListener('click', function () { openTills(false); });

  // ---------------------------------------------------------------- dialogs
  function dialog(html, cls) {
    $('pos-dialog-body').innerHTML = html;
    $('pos-dialog').className = 'pos-dialog' + (cls ? ' ' + cls : '');
    $('pos-dialog').hidden = false; $('pos-dialog-back').hidden = false;
    $('pos-dialog').scrollTop = 0;
  }
  function closeDialog() { $('pos-dialog').hidden = true; $('pos-dialog-back').hidden = true; $('pos-dialog-body').innerHTML = ''; }
  $('pos-dialog-close').addEventListener('click', closeDialog);
  $('pos-dialog-back').addEventListener('click', closeDialog);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !$('pos-dialog').hidden) closeDialog(); });

  // ---------------------------------------------------------------- keeping up to date
  function applyState(st) {
    if (!st) return;
    S.items = st.items; S.tabs = st.tabs; S.terminals = st.terminals; S.summary = st.summary;
    S.place = Object.assign(S.place, st.place);
    if (terminal) terminal = S.terminals.filter(function (t) { return t.id === terminal.id; })[0] || terminal;
    renderTop();
  }
  function refresh() {
    return api('GET', API).then(function (st) { applyState(st); renderMenu(); renderOrder(); });
  }
  setInterval(function () {               // stock, tabs and status from the other tills, while nobody's mid-order
    if (document.hidden || !$('pos-dialog').hidden || Object.keys(order.lines).length) return;
    refresh().catch(function () {});
  }, 30000);

  renderTop(); renderMenu(); renderOrder(); pickTerminal();
  window.NevetPOS = { state: function () { return { S: S, order: order, terminal: terminal, totals: totals() }; }, refresh: refresh };
})();
