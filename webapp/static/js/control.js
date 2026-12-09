/* The control room (templates/control.html, places.board()): every point of sale and service on a map with its
 * status, crew, stock and takings, the supplies moving between them, and what needs attention first. Refreshes
 * itself every 10 seconds; status changes and supplies can be handled right here. */
(function () {
  'use strict';
  var D = window.NEVET_CONTROL, B = D && D.board;
  if (!B) return;
  var CSRF = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function api(method, url, body) {
    return fetch(url, { method: method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
                        body: body ? JSON.stringify(body) : undefined })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.error || 'Something went wrong.'); return j; }); },
            function () { throw new Error("Can't reach Nevet right now."); });
  }
  function money(c, cur) {
    if (c == null) return '';
    c = Math.round(c);
    return (cur || B.totals.currency || '') + Math.floor(c / 100).toLocaleString() + (c % 100 ? '.' + ('0' + c % 100).slice(-2) : '');
  }
  function qty(q) { return q == null ? '' : (Math.round(q * 1000) / 1000).toString(); }
  function mins(iso) { return iso ? Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000)) : 0; }
  function ago(iso) { var m = mins(iso); return !iso ? '' : m < 1 ? 'just now' : m < 60 ? m + ' min ago' : Math.round(m / 60) + ' h ago'; }
  var toastTimer;
  function toast(t) { var el = $('cr-toast'); el.textContent = t; el.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { el.hidden = true; }, 4000); }
  var STAT = {};
  B.statuses.forEach(function (s) { STAT[s.id] = s; });

  function kpi(v, label, cls) { return '<p class="cr-kpi' + (cls ? ' ' + cls : '') + '"><b>' + v + '</b><small>' + label + '</small></p>'; }
  function render() {
    var t = B.totals, h = '';
    if (B.event) h += kpi(B.event.attended + (B.event.capacity ? ' / ' + B.event.capacity : ''), 'people here' + (B.event.expected ? ' · ' + B.event.expected + ' expected' : ''));
    h += kpi(t.open + ' / ' + t.places, 'points open') + kpi(money(t.taken_cents), 'money taken' + (B.event ? '' : ' today')) + kpi(t.orders, 'sales · ' + money(t.sales_cents)) +
         kpi(t.open_tabs, 'open tabs') + kpi(t.flows_open, 'supplies moving') + kpi(t.alerts, 'need attention', t.alerts ? 'is-alert' : '');
    $('cr-kpis').innerHTML = h;
    $('cr-alerts').innerHTML = B.alerts.length ? '<ul>' + B.alerts.map(function (a) {
      return '<li class="lv' + a.level + '">' + (a.level >= 3 ? '🆘 ' : a.level === 2 ? '⚠️ ' : '🔸 ') + esc(a.text) + '</li>';
    }).join('') + '</ul>' : '<p class="cr-ok">✓ All good: nobody needs help, nothing has run out.</p>';
    var pos = B.places.filter(function (p) { return p.pos; });
    $('cr-places').innerHTML = pos.length ? pos.map(placeCard).join('') :
      '<p class="muted">No points of sale or service yet. On the map, pin a bar, food stall, shop, tokens, info, first aid, water or storage point (or switch “Point of sale or service” on for any point).</p>';
    bindPlaces();
    renderFlows();
    var venues = B.places.filter(function (p) { return p.hosts_events; });
    $('cr-venues').innerHTML = venues.length ? '<h3>Venues</h3><ul class="cr-venues">' + venues.map(function (v) {
      return '<li><b>' + esc(v.name) + '</b>' + (v.capacity ? ' <small>room for ' + v.capacity + '</small>' : '') +
             ((v.events || []).length ? '<ul>' + v.events.map(function (e) { return '<li>' + esc(e.emoji + ' ' + e.title) + ' <small>' + esc(e.when) + (e.phase === 'now' ? ' · on now' : '') + '</small></li>'; }).join('') + '</ul>' : ' <small class="muted">· nothing planned</small>') + '</li>';
    }).join('') + '</ul>' : '';
    fillForm();
    $('cr-live').textContent = 'Live · updated ' + B.updated.slice(11, 16);
  }
  function sells(p) { return (p.sales && (p.sales.orders || p.sales.open_tabs)) || (p.items || []).some(function (i) { return i.price_cents != null; }); }
  function placeCard(p) {
    var st = STAT[p.status], s = p.sales || {};
    var items = (p.items || []).filter(function (i) { return i.qty != null || i.sold_today; });
    return '<article class="cr-place' + (p.status === 'help' ? ' is-help' : p.status === 'out' ? ' is-out' : '') + '" style="--c:' + esc(p.color || '#4c9a5b') + '">' +
      '<header><span class="cr-dot"></span><div><b>' + esc(p.name) + '</b><small>' + esc(p.category_label) + (p.hours ? ' · ' + esc(p.hours) : '') + '</small></div>' +
      '<select class="cr-status" data-place="' + p.id + '" style="--s:' + (st ? st.color : '#b9bfb9') + '" aria-label="Status of ' + esc(p.name) + '">' +
      '<option value="">' + (st ? '' : 'Status?') + '</option>' + B.statuses.map(function (x) { return '<option value="' + x.id + '"' + (x.id === p.status ? ' selected' : '') + '>' + esc(x.label) + '</option>'; }).join('') +
      '</select></header>' +
      (p.status_note ? '<p class="cr-note">“' + esc(p.status_note) + '” <small>' + ago(p.status_at) + '</small></p>' : p.status_at ? '<p class="cr-note"><small>Status ' + ago(p.status_at) + '</small></p>' : '') +
      (sells(p) ? '<p class="cr-sales"><b>' + money(s.sales_cents, p.currency) + '</b> · ' + (s.orders || 0) + ' sale' + (s.orders === 1 ? '' : 's') + (s.open_tabs ? ' · ' + s.open_tabs + ' open tab' + (s.open_tabs === 1 ? '' : 's') : '') + '</p>' : '') +
      (items.length ? '<ul class="cr-stock">' + items.map(function (i) {
        var cls = i.out ? 'is-out' : i.low_now ? 'is-low' : '';
        return '<li class="' + cls + '"><span>' + esc(i.item) + '</span><b>' + (i.qty == null ? '—' : qty(i.qty) + (i.unit ? ' ' + esc(i.unit) : '')) + '</b>' +
               (i.sold_today ? '<small>' + qty(i.sold_today) + ' sold</small>' : '<small></small>') + '</li>';
      }).join('') + '</ul>' : '') +
      '<footer><span class="cr-crew">' + (p.crew.length ? '👥 ' + p.crew.map(function (c) { return esc(c.name); }).join(', ') : '<span class="muted">No crew yet</span>') + '</span>' +
      '<a href="' + D.urls.pos + p.id + '">Register</a><a href="' + esc(D.urls.map) + '?place=' + p.id + '">Map</a>' +
      '<button type="button" class="cr-link" data-ask="' + p.id + '">Supplies…</button></footer></article>';
  }
  function bindPlaces() {
    document.querySelectorAll('.cr-status').forEach(function (sel) {
      sel.addEventListener('change', function () {
        if (!sel.value) return;
        var note = sel.value === 'help' || sel.value === 'out' ? prompt('A note with it? (optional)', '') : '';
        api('POST', D.urls.places + sel.dataset.place + '/status', { status: sel.value, note: note || '' }).then(function () { load(); toast('Updated.'); })
          .catch(function (e) { toast(e.message); });
      });
    });
    document.querySelectorAll('[data-ask]').forEach(function (b) {
      b.addEventListener('click', function () {
        var f = $('cr-flow-form');
        f.elements.to_id.value = b.dataset.ask;
        f.scrollIntoView({ behavior: 'smooth', block: 'center' });
        f.elements.item.focus();
      });
    });
  }
  function options(selected, withAnyone) {
    return (withAnyone ? '<option value="">Anyone (whoever has it)</option>' : '') + B.places.map(function (p) {
      return '<option value="' + p.id + '"' + (String(p.id) === String(selected) ? ' selected' : '') + '>' + esc(p.name) + '</option>';
    }).join('');
  }
  function fillForm() {
    var f = $('cr-flow-form');
    if (f.contains(document.activeElement)) return;
    var to = f.elements.to_id.value, from = f.elements.from_id.value;
    f.elements.to_id.innerHTML = options(to, false);
    f.elements.from_id.innerHTML = options(from, true);
    var names = {};
    B.places.forEach(function (p) { (p.items || []).forEach(function (i) { names[i.item] = 1; }); });
    $('cr-names').innerHTML = Object.keys(names).sort().map(function (n) { return '<option value="' + esc(n) + '">'; }).join('');
  }
  function renderFlows() {
    var cols = { asked: [], sent: [], done: [] };
    B.flows.forEach(function (f) { if (cols[f.status]) cols[f.status].push(f); });
    var label = { asked: 'Asked for', sent: 'On the way', done: 'Arrived' };
    $('cr-board').innerHTML = ['asked', 'sent', 'done'].map(function (k) {
      return '<div class="cr-col is-' + k + '"><h4>' + label[k] + ' <span>' + cols[k].length + '</span></h4>' + (cols[k].length ? cols[k].map(flowCard).join('') : '<p class="muted">—</p>') + '</div>';
    }).join('');
    document.querySelectorAll('[data-step]').forEach(function (b) {
      b.addEventListener('click', function () {
        var body = {}, sel = document.querySelector('[data-from-for="' + b.dataset.id + '"]');
        if (sel) { if (!sel.value) { toast('Pick where it’s sent from.'); return; } body.from_id = +sel.value; }
        api('POST', D.urls.flows + '/' + b.dataset.id + '/' + b.dataset.step, body).then(function () { load(); toast(b.dataset.step === 'arrive' ? 'Arrived. Stock updated.' : b.dataset.step === 'send' ? 'On the way.' : 'Cancelled.'); })
          .catch(function (e) { toast(e.message); });
      });
    });
  }
  function flowCard(f) {
    var h = '<div class="cr-flow"><b>' + esc(f.what) + '</b><small>' + esc((f.from_name || 'anyone') + ' → ' + (f.to_name || '?')) + '</small>' +
            '<small>' + (f.status === 'done' ? 'arrived ' + ago(f.done_at) : f.status === 'sent' ? 'sent ' + ago(f.sent_at) : 'asked ' + ago(f.created_at)) +
            (f.created_by_name ? ' · ' + esc(f.created_by_name) : '') + (f.note ? ' · ' + esc(f.note) : '') + '</small>';
    if (f.status === 'asked') {
      if (!f.from_id) h += '<select data-from-for="' + f.id + '"><option value="">Send from…</option>' + B.places.filter(function (p) { return p.id !== f.to_id; }).map(function (p) { return '<option value="' + p.id + '">' + esc(p.name) + '</option>'; }).join('') + '</select>';
      h += '<div class="cr-flow-act"><button type="button" class="btn btn-primary btn-small" data-step="send" data-id="' + f.id + '">Send</button>' +
           '<button type="button" class="btn btn-ghost btn-small" data-step="cancel" data-id="' + f.id + '">✕</button></div>';
    } else if (f.status === 'sent') {
      h += '<div class="cr-flow-act"><button type="button" class="btn btn-primary btn-small" data-step="arrive" data-id="' + f.id + '">Arrived</button>' +
           '<button type="button" class="btn btn-ghost btn-small" data-step="cancel" data-id="' + f.id + '">✕</button></div>';
    }
    return h + '</div>';
  }
  $('cr-flow-form').addEventListener('submit', function (e) {
    e.preventDefault();
    var f = e.target, send = e.submitter && e.submitter.value === 'send';
    var body = { item: f.elements.item.value, qty: f.elements.qty.value, unit: f.elements.unit.value, note: f.elements.note.value,
                 to_id: +f.elements.to_id.value, from_id: f.elements.from_id.value ? +f.elements.from_id.value : null, send: send };
    if (send && !body.from_id) { toast('Pick where it’s sent from.'); return; }
    api('POST', D.urls.flows, body).then(function () {
      f.elements.item.value = ''; f.elements.qty.value = ''; f.elements.note.value = '';
      document.activeElement.blur(); load(); toast(send ? 'On the way.' : 'Asked.');
    }).catch(function (err) { toast(err.message); });
  });

  function load() {
    return api('GET', D.urls.board).then(function (b) { B = b; render(); }).catch(function () { $('cr-live').textContent = 'Offline · trying again'; });
  }
  render();
  setInterval(function () {
    if (document.hidden || document.activeElement && document.activeElement.closest && document.activeElement.closest('select, form')) return;
    load();
  }, 10000);
  window.NevetControl = { board: function () { return B; }, load: load };
})();
