/* Venue plans (venue_plan.html): a small drawing engine for rooms, in metres (see venue_plan.py for what a plan is).
 * Looking: drag to move, pinch or wheel to zoom, tap a table to see who sits there. Editing (the organizer): tap something
 * to choose it, drag it, turn and stretch it by its handles; everything lands on a grid. It saves itself. */
(function () {
  'use strict';
  var N = window.NEVET_VENUE, root = document.getElementById('vp');
  if (!N || !root) return;
  var D = N.data, IT = N.items, svg = document.getElementById('vp-svg');
  var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var pid = null, doc = null, edit = false, sel = null, seatOpen = null, group = 'Seating', view = null;
  var undo = [], redo = [], dirty = false, saving = false, saveTimer, snap = 0.25;
  var COLORS = ['#c98f5a', '#e07a5f', '#d6609f', '#7a5fb5', '#3d84c4', '#4c9a5b', '#e3bb23', '#8a8f8a'];
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function f(n) { return Math.round(n * 1000) / 1000; }
  var toastTimer;
  function toast(m) { var t = $('vp-toast'); t.textContent = m; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 3800); }
  function api(url, body, raw) {
    return fetch(url, { method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': CSRF, 'Content-Type': raw ? 'application/octet-stream' : 'application/json' },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) { var e = new Error(d.error || 'That didn’t work. Try again.'); e.status = r.status; e.data = d; throw e; } return d; }); });
  }
  function plan() { return D.plans.filter(function (p) { return p.id === pid; })[0]; }
  function item(id) { return doc && doc.items.filter(function (i) { return i.id === id; })[0]; }
  function seatsAt(id) { return plan().seats.filter(function (s) { return s.item === id; }); }
  function name(it) {
    var l = it.label || '', k = { round: 'Table', table: 'Table', row: 'Row' }[it.t] || IT[it.t].label;
    return !l || l.length <= 4 ? (k + ' ' + l).trim() : l;
  }
  function point(it) { return D.points.filter(function (p) { return p.id === it.place; })[0]; }

  // ---------------------------------------------------------------- drawing (each thing round its own middle, unturned)
  function rect(x, y, w, h, fill, more) { return '<rect x="' + f(x) + '" y="' + f(y) + '" width="' + f(w) + '" height="' + f(h) + '" fill="' + fill + '" ' + (more || '') + '/>'; }
  function circle(x, y, r, fill, more) { return '<circle cx="' + f(x) + '" cy="' + f(y) + '" r="' + f(r) + '" fill="' + fill + '" ' + (more || '') + '/>'; }
  function line(a, b, c, d, col, w, more) { return '<line x1="' + f(a) + '" y1="' + f(b) + '" x2="' + f(c) + '" y2="' + f(d) + '" stroke="' + col + '" stroke-width="' + w + '" ' + (more || '') + '/>'; }
  function text(x, y, size, s, col, more) { return '<text x="' + f(x) + '" y="' + f(y) + '" font-size="' + f(size) + '" fill="' + (col || '#26331f') + '" text-anchor="middle" dominant-baseline="central" font-family="system-ui, sans-serif" font-weight="700" ' + (more || '') + '>' + esc(s) + '</text>'; }
  function seatSpots(it) {                             // where the seats are, in the item's own space
    var n = it.n || 0, w = it.w, h = it.h, out = [], k, gap = 0.27;
    if (!n) return out;
    if (it.t === 'round' || it.t === 'high') for (k = 0; k < n; k++) { var a = -Math.PI / 2 + k / n * Math.PI * 2; out.push([Math.cos(a) * (w / 2 + gap), Math.sin(a) * (h / 2 + gap)]); }
    else if (it.t === 'table') {
      var ends = n >= 6 && n % 2 === 0 && h >= 0.7 ? 2 : n % 2, side = (n - ends) / 2;
      for (k = 0; k < side; k++) out.push([-w / 2 + (k + 0.5) * w / side, -h / 2 - gap]);
      if (ends) out.push([w / 2 + gap, 0]);
      for (k = side - 1; k >= 0; k--) out.push([-w / 2 + (k + 0.5) * w / side, h / 2 + gap]);
      if (ends === 2) out.push([-w / 2 - gap, 0]);
    } else for (k = 0; k < n; k++) out.push([-w / 2 + (k + 0.5) * w / n, 0]);
    return out;
  }
  function initials(s) { var w = s.trim().split(/\s+/); return (w[0].charAt(0) + (w[1] ? w[1].charAt(0) === '+' ? w[1] : w[1].charAt(0) : (w[0].charAt(1) || ''))).toUpperCase(); }
  function drawSeats(it, R) {
    var taken = {}, spots = seatSpots(it), tight = it.t === 'round' || it.t === 'high' || it.t === 'table' ? 0.23 : Math.min(0.23, it.w / Math.max(1, it.n) * 0.42);
    seatsAt(it.id).forEach(function (s) { taken[s.n] = s; });
    return spots.map(function (p, k) {
      var s = taken[k + 1], mine = s && s.hero === D.me;
      return circle(p[0], p[1], tight, mine ? '#f0b429' : s ? '#4c9a5b' : '#fffdf6', 'stroke="' + (mine ? '#9a6b00' : s ? '#2f6a3a' : '#a58d6c') + '" stroke-width=".04"') +
        (s ? '<g transform="translate(' + f(p[0]) + ' ' + f(p[1]) + ') rotate(' + -R + ')">' + text(0, 0.01, tight * 0.95, initials(s.name), mine ? '#3a2a00' : '#fff') + '</g>' : '');
    }).join('');
  }
  function shape(it) {
    var w = it.w, h = it.h, x = -w / 2, y = -h / 2, c = it.c, s = '', k, R = it.r, m = Math.min(w, h);
    function emoji(size, dy) { return '<g transform="rotate(' + -R + ')">' + text(0, dy || 0, size, IT[it.t].emoji) + '</g>'; }
    function word(size, col, dy) { return '<g transform="rotate(' + (R > 90 && R < 270 ? 180 : 0) + ')">' + text(0, dy || 0, size, it.label || IT[it.t].label, col) + '</g>'; }
    function up(size, s2, col, dy) { return '<g transform="rotate(' + -R + ')">' + text(0, dy || 0, size, s2, col) + '</g>'; }
    var wood = c || '#c98f5a', edge = 'stroke="rgba(0,0,0,.35)" stroke-width=".04"', soft = 'rx="' + f(Math.min(0.15, m / 4)) + '" ';
    switch (it.t) {
      case 'round': case 'high':
        s = '<ellipse rx="' + f(w / 2) + '" ry="' + f(h / 2) + '" fill="' + wood + '" ' + edge + '/>' + drawSeats(it, R) + (it.label ? up(Math.min(0.62, m * 0.42), it.label, '#fff', 0) : it.t === 'high' ? emoji(m * 0.6) : ''); break;
      case 'table': s = rect(x, y, w, h, wood, soft + edge) + drawSeats(it, R) + (it.label ? up(Math.min(0.6, m * 0.65), it.label, '#fff', 0) : ''); break;
      case 'chair': s = rect(x, y, w, h, c || '#e9dcc3', soft + edge) + drawSeats(it, R); break;
      case 'row': s = drawSeats(it, R) + (it.label ? '<g transform="translate(' + f(x - 0.3) + ' 0)">' + up(0.4, it.label, '#5c6b5e') + '</g>' : ''); break;
      case 'bench': s = rect(x, y, w, h, wood, soft + edge) + drawSeats(it, R); break;
      case 'sofa': s = rect(x, y, w, h, c || '#7a5fb5', 'rx=".2" ' + edge) + rect(x + 0.12, y + h * 0.32, w - 0.24, h * 0.6, 'rgba(255,255,255,.28)', 'rx=".12"') + '<g transform="translate(0 ' + f(h * 0.12) + ')">' + drawSeats(it, R) + '</g>'; break;
      case 'bar': s = rect(x, y, w, h, c || '#7a4b2a', soft + edge) + rect(x + 0.08, y + 0.08, w - 0.16, Math.max(0.1, h * 0.28), 'rgba(255,255,255,.25)', 'rx=".05"') + word(Math.min(0.55, h * 0.5), '#fff', h * 0.12); break;
      case 'stage': s = rect(x, y, w, h, c || '#4b3a66', soft + edge); for (k = 1; k < w; k++) s += line(x + k, y, x + k, y + h, 'rgba(255,255,255,.1)', 0.03); s += word(Math.min(1.2, h * 0.3, w * 0.16), '#fff', it.label ? 0 : h * 0.18) + (it.label ? '' : up(Math.min(1.4, h * 0.35), '🎤', '', -h * 0.16)); break;
      case 'dance':
        s = rect(x, y, w, h, c || '#f3d1e4', 'stroke="#d6609f" stroke-width=".05"'); var cell = Math.max(0.5, m / 6);
        for (k = 0; k < 300 && k < Math.ceil(w / cell) * Math.ceil(h / cell); k++) { var cx = k % Math.ceil(w / cell), cy = Math.floor(k / Math.ceil(w / cell)); if ((cx + cy) % 2) s += rect(x + cx * cell, y + cy * cell, Math.min(cell, w - cx * cell), Math.min(cell, h - cy * cell), 'rgba(214,96,159,.28)'); }
        s += word(Math.min(1.4, m * 0.17, w * 0.11), '#7c2354', it.label ? 0 : m * 0.16) + (it.label ? '' : up(Math.min(1.6, m * 0.26), '🪩', '', -m * 0.1)); break;
      case 'dj': s = rect(x, y, w, h, c || '#222b3a', soft + edge) + circle(-w * 0.27, 0, m * 0.3, '#111', 'stroke="#8fa3c0" stroke-width=".04"') + circle(w * 0.27, 0, m * 0.3, '#111', 'stroke="#8fa3c0" stroke-width=".04"') + up(m * 0.4, it.label || 'DJ', '#fff'); break;
      case 'speaker': s = rect(x, y, w, h, c || '#222', soft + edge) + circle(0, m * 0.12, m * 0.27, '#555', 'stroke="#999" stroke-width=".03"') + circle(0, -m * 0.28, m * 0.1, '#777'); break;
      case 'screen': s = rect(x, y, w, h, c || '#1565c0', edge) + word(0.35, '#1565c0', h / 2 + 0.3); break;
      case 'wall': s = rect(x, y, w, h, c || '#4a4f4b'); break;
      case 'window': s = rect(x, y, w, h, '#bfe3f7', 'stroke="#4a4f4b" stroke-width=".05"') + line(x, 0, x + w, 0, '#4a90b8', 0.04); break;
      case 'door': s = rect(x, y, w, h, '#fffdf6', 'stroke="#4a4f4b" stroke-width=".03"') + line(x, y, x, y - w, '#8a5a2b', 0.07) + '<path d="M' + f(x) + ' ' + f(y - w) + ' A' + f(w) + ' ' + f(w) + ' 0 0 1 ' + f(x + w) + ' ' + f(y) + '" fill="none" stroke="#8a5a2b" stroke-width=".03" stroke-dasharray=".1 .08"/>'; break;
      case 'column': s = rect(x, y, w, h, c || '#4a4f4b', 'rx=".05"'); break;
      case 'stairs': s = rect(x, y, w, h, c || '#dcdfd8', 'stroke="#6b726c" stroke-width=".04"'); for (k = 0.3; k < h; k += 0.3) s += line(x, y + k, x + w, y + k, '#6b726c', 0.03); s += line(0, y + h - 0.2, 0, y + 0.3, '#26331f', 0.05) + '<path d="M-.15 ' + f(y + 0.45) + ' L0 ' + f(y + 0.2) + ' L.15 ' + f(y + 0.45) + '" fill="none" stroke="#26331f" stroke-width=".05"/>'; break;
      case 'zone': case 'parking': case 'tent': case 'kitchen': case 'wc':
        var zc = c || { zone: '#8a8f8a', parking: '#5f7fa8', tent: '#e3a04a', kitchen: '#d98a4a', wc: '#5aa9c9' }[it.t];
        s = rect(x, y, w, h, zc, 'fill-opacity=".28" stroke="' + zc + '" stroke-width=".07"' + (it.t === 'zone' ? ' stroke-dasharray=".3 .2"' : '') + ' rx=".1"');
        s += (it.t === 'zone' ? '' : up(Math.min(2.4, m * 0.42), IT[it.t].emoji, '', it.label ? -m * 0.13 : 0)) + (it.label ? word(Math.min(1.4, m * 0.2, w / Math.max(4, it.label.length) * 1.5), '#26331f', it.t === 'zone' ? 0 : m * 0.27) : ''); break;
      case 'text': s = word(h * 0.75, c || '#26331f'); break;
      case 'exit': s = rect(x, y, w, h, c || '#1e8e3e', soft) + word(Math.min(0.4, h * 0.55), '#fff'); if (!it.label) s = rect(x, y, w, h, c || '#1e8e3e', soft) + up(Math.min(0.42, h * 0.6), 'EXIT', '#fff'); break;
      default:                                         // a coloured card with its picture, and its name below
        s = rect(x, y, w, h, c || { entrance: '#cfe8c9', food: '#f2dfb8', coats: '#dcd3ee', gifts: '#f7d4d4', photo: '#fbe3ef', aid: '#ffffff', water: '#cfe9f7', power: '#fff0b3', plant: '#dff0d8', tree: '#d9efd6', fire: '#ffe0c2', extinguisher: '#ffd9d6' }[it.t] || '#eef2e6', (it.t === 'tree' || it.t === 'fire' || it.t === 'plant' ? 'rx="' + f(m / 2) + '" ' : soft) + edge) + emoji(m * 0.72);
        if (it.label) s += '<g transform="rotate(' + -R + ')">' + text(0, m / 2 + 0.32, 0.36, it.label) + '</g>';
    }
    var pt = point(it);
    if (pt) s += '<g transform="translate(' + f(w / 2 - 0.05) + ' ' + f(-h / 2 + 0.05) + ')">' + circle(0, 0, 0.2, pt.color, 'stroke="#fff" stroke-width=".06"') + '</g>';
    return s;
  }
  var UNDER = { zone: 0, parking: 0, dance: 1, tent: 1, kitchen: 2, wc: 2, stage: 2, stairs: 2, wall: 3, window: 4, door: 4, column: 3, text: 9 };
  function layer(it) { return UNDER[it.t] === undefined ? 5 : UNDER[it.t]; }
  function px() { return view.w / Math.max(1, svg.clientWidth || 360); }                        // metres a screen pixel is
  function world(grid) {                               // the whole drawing, without what's chosen
    var W = doc.room.w, H = doc.room.h, s = rect(0, 0, W, H, '#fffef9'), k, step = Math.max(W, H) > 60 ? 5 : 1;
    if (plan().image) s += '<image href="' + N.urls.plan + pid + '/image?v=' + plan().version + '" x="0" y="0" width="' + W + '" height="' + H + '" preserveAspectRatio="xMidYMid meet" opacity="' + (doc.dim === undefined ? 0.5 : doc.dim) + '"/>';
    if (grid) {
      for (k = step; k < W; k += step) s += line(k, 0, k, H, k % (step * 5) ? '#e6eadd' : '#c9d2bd', k % (step * 5) ? 0.02 * step : 0.03 * step);
      for (k = step; k < H; k += step) s += line(0, k, W, k, k % (step * 5) ? '#e6eadd' : '#c9d2bd', k % (step * 5) ? 0.02 * step : 0.03 * step);
    }
    s += rect(0, 0, W, H, 'none', 'stroke="#4a4f4b" stroke-width="' + f(Math.max(0.12, Math.min(0.4, W / 150))) + '"');
    doc.items.map(function (it, i) { return [layer(it), i, it]; }).sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }).forEach(function (q) {
      var it = q[2], pad = Math.max(0, (edit ? 34 : 38) * px() - Math.min(it.w, it.h)) / 2, extra = it.n && (it.t === 'round' || it.t === 'table' || it.t === 'high') ? 0.5 : 0;
      pad = Math.max(pad * 0.7, extra);
      s += '<g class="it" data-id="' + it.id + '" transform="translate(' + it.x + ' ' + it.y + ') rotate(' + it.r + ')">' + rect(-it.w / 2 - pad, -it.h / 2 - pad, it.w + 2 * pad, it.h + 2 * pad, 'transparent') + shape(it) + '</g>';
    });
    return s;
  }
  function handles() {
    var it = item(sel);
    if (!it) return '';
    var u = px(), w = it.w / 2 + 4 * u, h = it.h / 2 + 4 * u, s = rect(-w, -h, 2 * w, 2 * h, 'none', 'stroke="#e67700" stroke-width="' + f(2 * u) + '" stroke-dasharray="' + f(6 * u) + ' ' + f(4 * u) + '"');
    if (edit) {
      s += line(0, -h, 0, -h - 30 * u, '#e67700', f(2 * u));
      [['turn', 0, -h - 30 * u, '#e67700'], ['size', w, h, '#fff']].forEach(function (q) {
        s += '<g data-h="' + q[0] + '" style="cursor:' + (q[0] === 'turn' ? 'grab' : 'nwse-resize') + '">' + circle(q[1], q[2], f(20 * u), 'transparent') + circle(q[1], q[2], f(9 * u), q[3], 'stroke="#e67700" stroke-width="' + f(2.5 * u) + '"') + '</g>';
      });
    }
    return '<g transform="translate(' + it.x + ' ' + it.y + ') rotate(' + it.r + ')">' + s + '</g>';
  }
  function tall() {                                    // on a phone the drawing is as tall as the room needs, and no taller
    var st = $('vp-stage'), narrow = window.innerWidth < 940;
    st.classList.toggle('starting', !$('vp-start').hidden);
    st.style.height = narrow && doc && $('vp-start').hidden ? Math.round(Math.max(240, Math.min(window.innerHeight * 0.46, st.clientWidth * (doc.room.h / doc.room.w) + 66))) + 'px' : '';
  }
  function strip() { return 50 / Math.max(120, svg.clientHeight || 400); }      // the part of the view the buttons stand on
  function fit() {
    tall();
    var W = doc.room.w, H = doc.room.h, bar = strip(), a = (svg.clientWidth || 360) / Math.max(1, (svg.clientHeight || 400) * (1 - bar)), m = Math.max(W, H) * 0.04 + 0.3, w = W + 2 * m, h = H + 2 * m;
    if (w / h < a) w = h * a; else h = w / a;
    view = { x: W / 2 - w / 2, y: H / 2 - h / 2, w: w, h: h / (1 - bar) };             // the strip under the room is for the buttons
  }
  function draw() {
    if (!doc) { svg.innerHTML = ''; return; }
    if (!view) fit();
    svg.setAttribute('viewBox', [view.x, view.y, view.w, view.h].map(f).join(' '));
    svg.innerHTML = world(true) + handles();
  }
  function zoom(k, cx, cy) {                           // (cx, cy: the spot that stays where it is, in metres)
    if (!view) return;
    var max = Math.max(doc.room.w, doc.room.h) * 4, w = Math.max(1.5, Math.min(max, view.w * k)); k = w / view.w;
    if (cx === undefined) { cx = view.x + view.w / 2; cy = view.y + view.h / 2; }
    view = { x: cx - (cx - view.x) * k, y: cy - (cy - view.y) * k, w: w, h: view.h * k };
    draw();
  }

  // ---------------------------------------------------------------- changing it
  function before() { undo.push(JSON.stringify(doc)); if (undo.length > 80) undo.shift(); redo = []; }
  function changed(quiet) { dirty = true; saved('…'); clearTimeout(saveTimer); saveTimer = setTimeout(save, 900); draw(); if (!quiet) panel(); buttons(); }
  function saved(s) { $('vp-saved').textContent = s; }
  function save() {
    if (!dirty || saving || !plan()) return Promise.resolve();
    saving = true; dirty = false;
    var p = plan();
    return api(N.urls.plan + p.id, { version: p.version, doc: doc }).then(function (r) {
      saving = false; p.version = r.version; p.seats = r.seats; p.doc = JSON.parse(JSON.stringify(doc)); saved(dirty ? '…' : 'Saved ✓');
      if (dirty) return save();
    }, function (e) {
      saving = false;
      if (e.status === 409) { D = Object.assign(D, e.data); toast(e.message); openPlan(p.id); }
      else { dirty = true; saved('Not saved'); toast(e.message); clearTimeout(saveTimer); saveTimer = setTimeout(save, 6000); }
    });
  }
  window.addEventListener('beforeunload', function (e) { if (dirty || saving) { save(); e.preventDefault(); e.returnValue = ''; } });
  function step(from, to) { if (!from.length) return; to.push(JSON.stringify(doc)); doc = JSON.parse(from.pop()); if (!item(sel)) sel = null; changed(); }
  function buttons() { var b = $('vp-undo').children; b[0].disabled = !undo.length; b[1].disabled = !redo.length; }
  function newId() { var k = 0; doc.items.forEach(function (i) { var n = parseInt(i.id.replace(/\D/g, ''), 10) || 0; if (n > k) k = n; }); return 'i' + (k + 1); }
  function nextNumber() { var k = 0; doc.items.forEach(function (i) { if (/^\d+$/.test(i.label || '')) k = Math.max(k, +i.label); }); return String(k + 1); }
  function clamp(v, hi) { return f(Math.max(0, Math.min(hi, v))); }
  function round(v) { return snap ? Math.round(v / snap) * snap : v; }
  function add(t) {
    if (doc.items.length >= 600) return toast('This plan is full. Make another one for the next room.');
    before();
    var d = IT[t], big = Math.max(doc.room.w, doc.room.h) > 40 && ['stage', 'dance', 'bar', 'food', 'wc', 'tent', 'parking', 'zone'].indexOf(t) >= 0 ? 2.5 : 1;
    var x = clamp(round(view.x + view.w / 2), doc.room.w), y = clamp(round(view.y + view.h * (1 - strip()) / 2), doc.room.h);
    while (doc.items.some(function (i) { return Math.abs(i.x - x) < 0.2 && Math.abs(i.y - y) < 0.2; }) && y < doc.room.h) { y = clamp(y + 0.75, doc.room.h); x = clamp(x + 0.5, doc.room.w); if (x >= doc.room.w) break; }
    var it = { id: newId(), t: t, x: x, y: y, w: d.w * big, h: d.h * big, r: 0, n: d.n };
    if (t === 'round' || t === 'table') it.label = nextNumber();
    doc.items.push(it); sel = it.id; changed();
  }
  function remove() { if (!item(sel)) return; if (seatsAt(sel).length && !confirm('People have seats here. Remove it, and their seats?')) return; before(); doc.items = doc.items.filter(function (i) { return i.id !== sel; }); sel = null; changed(); }
  function copy(it, dx, dy) { var c = JSON.parse(JSON.stringify(it)); c.id = newId(); c.x = clamp(it.x + dx, doc.room.w); c.y = clamp(it.y + dy, doc.room.h); if (/^\d+$/.test(c.label || '')) c.label = nextNumber(); delete c.place; doc.items.push(c); return c; }
  function repeat(cols, rows, gap) {
    var it = item(sel), a = Math.abs(it.r % 180 - 90) < 45, chairs = it.n && (it.t === 'round' || it.t === 'table') ? 1 : 0;
    var w = (a ? it.h : it.w) + chairs + gap, h = (a ? it.w : it.h) + chairs + gap, out = 0;
    if (it.x + (cols - 1) * w > doc.room.w || it.y + (rows - 1) * h > doc.room.h) out = 1;
    before();
    for (var r = 0; r < rows; r++) for (var c = 0; c < cols; c++) if ((r || c) && doc.items.length < 600 && it.x + c * w <= doc.room.w && it.y + r * h <= doc.room.h) copy(it, c * w, r * h);
    changed(); if (out) toast('Some didn’t fit in the room. Move the first one up and left, or make the room bigger.');
  }

  // ---------------------------------------------------------------- fingers and mouse
  var ptr = {}, act = null;
  function at(e) { var r = svg.getBoundingClientRect(); return { x: view.x + (e.clientX - r.left) / r.width * view.w, y: view.y + (e.clientY - r.top) / r.height * view.h }; }
  svg.addEventListener('pointerdown', function (e) {
    if (!doc) return;
    svg.focus({ preventScroll: true });
    try { svg.setPointerCapture(e.pointerId); } catch (x) { /* (a made-up pointer in a test) */ }
    ptr[e.pointerId] = e;
    var ids = Object.keys(ptr);
    if (ids.length === 2) { if (act && act.moved && act.was) { doc = JSON.parse(act.was); } act = { k: 'pinch', d: gap(), view: Object.assign({}, view), mid: mid() }; return; }
    var h = e.target.closest('[data-h]'), g = e.target.closest('.it'), id = g && g.dataset.id, p = at(e), it;
    if (edit && h) { it = item(sel); act = { k: h.dataset.h, it: it, was: JSON.stringify(doc) }; }
    else if (edit && id && (id === sel || e.pointerType === 'mouse')) { it = item(id); act = { k: 'move', it: it, dx: it.x - p.x, dy: it.y - p.y, was: JSON.stringify(doc), id: id }; }
    else act = { k: 'pan', id: id, view: Object.assign({}, view) };
    act.x = e.clientX; act.y = e.clientY;
  });
  function gap() { var a = Object.keys(ptr).map(function (k) { return ptr[k]; }); return Math.hypot(a[0].clientX - a[1].clientX, a[0].clientY - a[1].clientY); }
  function mid() { var a = Object.keys(ptr).map(function (k) { return ptr[k]; }); return at({ clientX: (a[0].clientX + a[1].clientX) / 2, clientY: (a[0].clientY + a[1].clientY) / 2 }); }
  svg.addEventListener('pointermove', function (e) {
    if (!ptr[e.pointerId] || !act) return;
    ptr[e.pointerId] = e;
    if (act.k === 'pinch') { if (Object.keys(ptr).length === 2) { var m = mid(); view.x += act.mid.x - m.x; view.y += act.mid.y - m.y; m = mid(); zoom(act.d / Math.max(20, gap()) * act.view.w / view.w, m.x, m.y); act.mid = mid(); } return; }
    if (!act.moved && Math.hypot(e.clientX - act.x, e.clientY - act.y) < 6) return;
    act.moved = true;
    var p = at(e), it = act.it, u = px();
    if (act.k === 'pan') { view.x = act.view.x - (e.clientX - act.x) * u; view.y = act.view.y - (e.clientY - act.y) * u; }
    else if (act.k === 'move') { if (sel !== act.id) { sel = act.id; panel(); } it.x = clamp(round(p.x + act.dx), doc.room.w); it.y = clamp(round(p.y + act.dy), doc.room.h); }
    else if (act.k === 'turn') it.r = (Math.round((Math.atan2(p.y - it.y, p.x - it.x) * 180 / Math.PI + 90) / 15) * 15 + 360) % 360;
    else if (act.k === 'size') {
      var a = -it.r * Math.PI / 180, dx = p.x - it.x, dy = p.y - it.y, s2 = snap ? 0.1 : 0.01, nw = Math.abs(dx * Math.cos(a) - dy * Math.sin(a)) * 2, nh = Math.abs(dx * Math.sin(a) + dy * Math.cos(a)) * 2;
      nw = Math.max(0.2, Math.round(nw / s2) * s2); nh = Math.max(0.1, Math.round(nh / s2) * s2);
      if (it.t === 'round' || it.t === 'high' || it.t === 'tree' || it.t === 'fire') nw = nh = Math.max(nw, nh);
      it.w = f(nw); it.h = f(nh);
    }
    draw();
  });
  function up(e) {
    if (!ptr[e.pointerId]) return;
    delete ptr[e.pointerId];
    var a = act;
    if (Object.keys(ptr).length) { act = null; return; }
    act = null;
    if (!a || a.k === 'pinch') return;
    if (a.moved) { if (a.was) { undo.push(a.was); redo = []; changed(); } return; }
    if (e.type === 'pointercancel' || a.k === 'turn' || a.k === 'size') return;
    if (a.k === 'move' && a.id === sel) return;
    sel = a.id && a.id !== sel ? a.id : null; seatOpen = null; draw(); panel();                     // a tap
  }
  svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
  svg.addEventListener('wheel', function (e) { if (!doc) return; e.preventDefault(); var p = at(e); zoom(Math.pow(1.0015, e.deltaY), p.x, p.y); }, { passive: false });
  svg.addEventListener('keydown', function (e) {
    var it = item(sel), k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && edit) { e.preventDefault(); return e.shiftKey ? step(redo, undo) : step(undo, redo); }
    if (e.key === 'Tab' && doc && doc.items.length && !e.altKey) {                                   // (Tab goes from one thing to the next; past the last it leaves)
      var i = doc.items.findIndex(function (q) { return q.id === sel; }) + (e.shiftKey ? -1 : 1);
      if (i >= 0 && i < doc.items.length) { e.preventDefault(); sel = doc.items[i].id; draw(); panel(); }
      return;
    }
    if (e.key === 'Escape') { sel = null; draw(); panel(); return; }
    if (!edit || !it) return;
    if (k) { e.preventDefault(); before(); it.x = clamp(it.x + k[0] * (e.shiftKey ? 1 : snap || 0.05), doc.room.w); it.y = clamp(it.y + k[1] * (e.shiftKey ? 1 : snap || 0.05), doc.room.h); changed(true); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); remove(); }
    else if (e.key.toLowerCase() === 'r') { before(); it.r = (it.r + 15) % 360; changed(true); }
    else if (e.key.toLowerCase() === 'd') { before(); sel = copy(it, 0.5, 0.5).id; changed(); }
  });

  // ---------------------------------------------------------------- the panel below: add, change, seats
  function stepper(k, label, v, lo, hi, by, unit) {
    return '<label>' + label + (unit ? ' (' + unit + ')' : '') + '<span class="vp-step"><button type="button" data-step="' + k + '" data-by="-' + by + '" aria-label="Less">−</button><input type="number" data-num="' + k + '" value="' + v + '" min="' + lo + '" max="' + hi + '" step="' + by + '" inputmode="decimal"><button type="button" data-step="' + k + '" data-by="' + by + '" aria-label="More">+</button></span></label>';
  }
  function seatList(it) {
    if (!it.n) return '';
    var by = {}, h = '', k; seatsAt(it.id).forEach(function (s) { by[s.n] = s; });
    for (k = 1; k <= it.n; k++) {
      var s = by[k], mine = s && s.hero === D.me, free = !s && (D.manage || doc.open), cls = mine ? 'mine taken' : s ? 'taken' : 'free', w = '<i>' + k + '</i>' + esc(s ? (mine ? s.name + ' (you)' : s.name) : D.manage ? 'Free' : doc.open ? 'Sit here' : 'Free');
      h += '<li>' + (D.manage || free || mine ? '<button type="button" class="' + cls + '" data-seat="' + k + '">' + w + '</button>' : '<span class="s ' + cls + '">' + w + '</span>') + '</li>';
    }
    return '<ul class="vp-seats">' + h + '</ul>';
  }
  function panel() {
    var el = $('vp-panel'), it = item(sel), h = '';
    if (!doc) { el.innerHTML = ''; list(); return; }
    if (it) {
      h = '<h3>' + IT[it.t].emoji + ' ' + esc(name(it)) + (it.n ? ' <small class="muted">' + seatsAt(it.id).length + ' of ' + it.n + ' seats taken</small>' : '') + '</h3>';
      var pt = point(it);
      if (pt) h += '<p><span style="color:' + pt.color + '">●</span> ' + esc(pt.name) + (pt.status_label ? ': ' + esc(pt.status_label) : '') + ' · <a href="' + pt.url + '">Open the register</a></p>';
      if (edit) {
        h += '<div class="vp-tools"><button type="button" class="btn btn-ghost btn-small" data-do="turn">⟳ Turn</button><button type="button" class="btn btn-ghost btn-small" data-do="copy">⧉ Copy</button>' +
          '<button type="button" class="btn btn-ghost btn-small" data-do="repeat">▦ Repeat…</button><button type="button" class="btn btn-ghost btn-small" data-do="remove" style="color:#c24848">Remove</button></div><div class="vp-fields">' +
          '<label>' + (it.t === 'round' || it.t === 'table' ? 'Number or name' : 'Name') + '<input type="text" id="vp-label" maxlength="40" value="' + esc(it.label || '') + '"></label>' +
          (IT[it.t].group === 'Seating' ? stepper('n', 'Seats', it.n || 0, 0, 40, 1) : '') + stepper('w', it.t === 'round' || it.t === 'high' ? 'Across' : 'Length', it.w, 0.1, 1000, 0.1, 'm') + (it.t === 'round' || it.t === 'high' ? '' : stepper('h', 'Depth', it.h, 0.1, 1000, 0.1, 'm')) +
          (['bar', 'food', 'kitchen', 'entrance', 'coats', 'water', 'aid', 'gifts'].indexOf(it.t) >= 0 && D.points.length ? '<label>Its register or point<select id="vp-place"><option value="">None</option>' + D.points.map(function (p) { return '<option value="' + p.id + '"' + (p.id === it.place ? ' selected' : '') + '>' + esc(p.name) + '</option>'; }).join('') + '</select></label>' : '') + '</div>' +
          '<div class="vp-colors" role="group" aria-label="Colour"><button type="button" data-color="" aria-pressed="' + !it.c + '" aria-label="Its own colour" style="background:linear-gradient(135deg,#fff 45%,#bbb 45% 55%,#fff 55%)"></button>' +
          COLORS.map(function (c) { return '<button type="button" data-color="' + c + '" aria-pressed="' + (it.c === c) + '" aria-label="Colour ' + c + '" style="background:' + c + '"></button>'; }).join('') + '</div>';
      }
      h += seatList(it);
    } else if (edit) {
      var groups = []; N.order.forEach(function (t) { if (groups.indexOf(IT[t].group) < 0) groups.push(IT[t].group); });
      h = '<h3>Add</h3><div class="vp-groups" role="group" aria-label="Kinds of things">' + groups.map(function (g) { return '<button type="button" data-group="' + g + '" aria-pressed="' + (g === group) + '">' + g + '</button>'; }).join('') + '</div>' +
        '<div class="vp-pal">' + N.order.filter(function (t) { return IT[t].group === group; }).map(function (t) { return '<button type="button" data-add="' + t + '"><span aria-hidden="true">' + IT[t].emoji + '</span>' + esc(IT[t].label) + '</button>'; }).join('') + '</div>' +
        '<p class="muted">Tap one to add it. Then drag it, turn it with the top handle and stretch it with the corner one.</p>';
    }
    el.innerHTML = h; list();
  }
  function list() {                                    // the numbers, who still needs a seat, and every table
    var el = $('vp-list');
    if (!doc || (edit && sel)) { el.innerHTML = ''; return; }
    var seats = 0, taken = plan().seats.length, h = '', wait = D.coming.waiting, noSeat = wait.reduce(function (a, u) { return a + (u.hero ? 1 : 0) + u.guests.length; }, 0);
    doc.items.forEach(function (i) { seats += i.n || 0; });
    var mine = plan().seats.filter(function (s) { return s.hero === D.me; })[0], my = mine && item(mine.item);
    h = '<h3>' + (seats ? seats + ' seats · ' + taken + ' taken' : 'No seats drawn') + '</h3><p class="muted">' + f(doc.room.w) + ' × ' + f(doc.room.h) + ' m' + (D.coming.expected ? ' · ' + D.coming.expected + ' coming' + (seats && seats < D.coming.expected ? ', so ' + (D.coming.expected - seats) + ' more seats are needed' : '') : '') + '</p>';
    if (my) h += '<p>🪑 Your seat: <b>' + esc(name(my)) + ', seat ' + mine.n + '</b></p>';
    else if (doc.open && !edit && seats > taken) h += '<p>Tap a table and choose your seat.</p>';
    if (D.manage && noSeat && seats > taken) h += '<p><b>' + noSeat + '</b> coming without a seat yet. <button type="button" class="btn btn-ghost btn-small" data-do="auto">Seat everyone</button></p>';
    if (!sel) doc.items.filter(function (i) { return i.n && i.t !== 'chair'; }).sort(function (a, b) { return name(a).localeCompare(name(b), undefined, { numeric: true }); }).forEach(function (i) {
      var s = seatsAt(i.id);
      h += '<details><summary data-find="' + i.id + '">' + esc(name(i)) + ' <small>' + s.length + ' of ' + i.n + '</small></summary><p>' + (s.length ? s.map(function (q) { return esc(q.name); }).join(', ') : 'Nobody yet') + '</p></details>';
    });
    el.innerHTML = h;
  }

  // ---------------------------------------------------------------- dialogs
  function dialog(h) { var d = $('vp-dialog'); d.innerHTML = h; if (!d.open) d.showModal(); }
  function close() { if ($('vp-dialog').open) $('vp-dialog').close(); }
  function seatDialog(n) {
    var it = item(sel), s = seatsAt(sel).filter(function (q) { return q.n === n; })[0], chips = '';
    seatOpen = n;
    D.coming.waiting.forEach(function (u) { if (u.hero) chips += '<button type="button" data-hero="' + u.hero + '">' + esc(u.name) + '</button>'; u.guests.forEach(function (g) { chips += '<button type="button" data-name="' + esc(g) + '">' + esc(g) + '</button>'; }); });
    dialog('<h3>' + esc(name(it)) + ', seat ' + n + '</h3>' + (s ? '<p>Now: <b>' + esc(s.name) + '</b> <button type="button" class="btn btn-ghost btn-small" data-free="1">Free the seat</button></p>' : '') +
      (chips ? '<p class="muted">Coming, without a seat:</p><div class="vp-chips">' + chips + '</div>' : '') +
      '<label>Any hero<select id="vp-hero"><option value="">Choose…</option>' + D.heroes.map(function (r) { return '<option value="' + r.id + '">' + esc(r.name) + '</option>'; }).join('') + '</select></label>' +
      '<label style="margin-top:10px">Or type a name<input type="text" id="vp-name" maxlength="40" placeholder="Grandma Rosa"></label><div class="row"><button type="button" class="btn btn-primary" data-typed="1">Put them here</button><button type="button" class="btn btn-ghost" data-close="1">Close</button></div>');
  }
  function more() {
    var m = '';
    if (D.manage && doc) m += '<button type="button" class="btn btn-ghost" data-menu="room">📏 Size, name and picture</button>';
    if (D.manage) m += '<button type="button" class="btn btn-ghost" data-menu="new">➕ Another room or area</button>';
    if (doc) m += '<button type="button" class="btn btn-ghost" data-menu="print">🖨️ Print it, with the seating</button><button type="button" class="btn btn-ghost" data-menu="png">⬇ Save as a picture</button>';
    m += '<a class="btn btn-ghost" href="' + N.urls.map + '">🗺️ The big outdoor map</a>';
    if (D.manage && doc) m += '<button type="button" class="btn btn-ghost" data-menu="delete" style="color:#c24848">Delete this plan</button>';
    dialog('<h3>' + esc(N.title) + '</h3><div class="menu">' + m + '<button type="button" class="btn btn-ghost" data-close="1">Close</button></div>');
  }
  function roomDialog() {
    dialog('<h3>The room</h3><label>Name<input type="text" id="vp-rname" maxlength="40" value="' + esc(plan().name) + '"></label><div class="vp-fields"><label>Width (m)<input type="number" id="vp-rw" min="2" max="1000" step="0.1" value="' + doc.room.w + '"></label><label>Depth (m)<input type="number" id="vp-rh" min="2" max="1000" step="0.1" value="' + doc.room.h + '"></label></div>' +
      '<label class="vp-check"><input type="checkbox" id="vp-open"' + (doc.open ? ' checked' : '') + '> People choose their own seats</label><label class="vp-check"><input type="checkbox" id="vp-snap"' + (snap ? ' checked' : '') + '> Things land on the grid (25 cm)</label>' +
      '<h4 style="margin:12px 0 4px">A picture to trace over</h4><p class="muted" style="margin:0 0 8px">A photo or scan of the real floor plan. It fills the room, so set the size above to match it.</p>' +
      (plan().image ? '<label>How strong it shows<input type="range" id="vp-dim" min="0" max="1" step="0.05" value="' + doc.dim + '" style="width:100%"></label>' : '') +
      '<div class="row"><button type="button" class="btn btn-ghost" data-menu="image">📷 ' + (plan().image ? 'Another picture' : 'Choose a picture') + '</button>' + (plan().image ? '<button type="button" class="btn btn-ghost" data-menu="noimage">Take it away</button>' : '') + '</div><div class="row"><button type="button" class="btn btn-primary" data-menu="saveroom">Done</button></div>');
  }
  function start() {                                   // no plan yet, or another one: what to start from
    var pick = N.suggest, el = $('vp-start');
    el.hidden = false; tall();
    el.innerHTML = '<h3>' + (D.plans.length ? 'Another room or area' : 'Draw the venue') + '</h3><p class="muted">Start from the nearest one: everything in it can be moved, changed and removed.</p><label>Name<input type="text" id="vp-newname" maxlength="40" value="' + (D.plans.length ? '' : 'The hall') + '" placeholder="The yard, Upstairs…"></label>' +
      '<div class="vp-temps">' + N.templates.map(function (t) { return '<button type="button" data-temp="' + t.id + '"' + (t.id === pick ? ' class="on"' : '') + '><span aria-hidden="true">' + t.emoji + '</span>' + esc(t.name) + '<small>' + t.w + ' × ' + t.h + ' m</small></button>'; }).join('') + '</div>' +
      (N.others.length ? '<label>Or copy one from another event<select id="vp-copy"><option value="">Choose…</option>' + N.others.map(function (o) { return '<option value="' + o.id + '">' + esc(o.event + ': ' + o.name) + '</option>'; }).join('') + '</select></label>' : '') + (D.plans.length ? '<p><button type="button" class="btn btn-ghost btn-small" data-close="1">Never mind</button></p>' : '');
  }
  function make(body) { body.name = ($('vp-newname') || {}).value; api(N.urls.plans, body).then(function (d) { D = d; $('vp-start').hidden = true; edit = true; openPlan(d.created); toast('Tap something to change it, or add more below.'); }, function (e) { toast(e.message); }); }
  function seatCall(body) { return save().then(function () { return api(N.urls.plan + pid + '/seat', body); }).then(function (d) { refresh(d); return d; }, function (e) { toast(e.message); reload(); }); }
  function refresh(d) {                                // seats and people, without touching what's being drawn
    var cur = plan(); D = d;
    if (!plan()) { openPlan(null); return; }
    if (cur && (dirty || saving || act)) { plan().version = cur.version; } else if (JSON.stringify(plan().doc) !== JSON.stringify(doc)) { doc = JSON.parse(JSON.stringify(plan().doc)); undo = []; redo = []; }
    if (!item(sel)) sel = null;
    tabs(); draw(); if (!busyTyping()) panel(); else list(); buttons();
  }
  function busyTyping() { var a = document.activeElement; return a && $('vp-panel').contains(a) && /INPUT|SELECT/.test(a.tagName); }
  function reload() { return api(N.urls.plans).then(refresh, function () { }); }

  function picture(done) {                             // the plan as a picture: the whole room, the photo under it included
    var W = doc.room.w + 1, H = doc.room.h + 1, k = Math.min(2400 / Math.max(W, H), 160), img = plan().image ? fetch(N.urls.plan + pid + '/image').then(function (r) { return r.blob(); }).then(function (b) { return new Promise(function (ok) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.readAsDataURL(b); }); }) : Promise.resolve('');
    img.then(function (src) {
      var s = world(false); if (src) s = s.replace(/<image href="[^"]*"/, '<image href="' + src + '"');
      var im = new Image(), cv = document.createElement('canvas'); cv.width = Math.round(W * k); cv.height = Math.round(H * k);
      im.onload = function () { var c = cv.getContext('2d'); c.fillStyle = '#fff'; c.fillRect(0, 0, cv.width, cv.height); c.drawImage(im, 0, 0, cv.width, cv.height); done(cv.toDataURL('image/png')); };
      im.onerror = function () { toast('This browser can’t save it. Print it instead.'); };
      im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="' + cv.width + '" height="' + cv.height + '" viewBox="-.5 -.5 ' + W + ' ' + H + '">' + s + '</svg>');
    });
  }
  $('vp-file').addEventListener('change', function () {
    var file = this.files[0], im = new Image(); this.value = '';
    if (!file) return;
    im.onload = function () {                          // (made smaller here: a phone's photo is far bigger than it needs)
      var k = Math.min(1, 2000 / Math.max(im.width, im.height)), cv = document.createElement('canvas'); cv.width = im.width * k; cv.height = im.height * k; cv.getContext('2d').drawImage(im, 0, 0, cv.width, cv.height); URL.revokeObjectURL(im.src);
      cv.toBlob(function (b) { save().then(function () { return api(N.urls.plan + pid + '/image', b, true); }).then(function (d) { refresh(d); roomDialog(); }, function (e) { toast(e.message); }); }, 'image/jpeg', 0.82);
    };
    im.onerror = function () { toast('That isn’t a picture this browser can open.'); };
    im.src = URL.createObjectURL(file);
  });

  // ---------------------------------------------------------------- taps on the page
  function setNum(k, v, quiet) {
    var it = item(sel), lo = k === 'n' ? 0 : 0.1, hi = k === 'n' ? 40 : 1000; v = Math.max(lo, Math.min(hi, k === 'n' ? Math.round(v) : f(v)));
    if (!isFinite(v) || !it || it[k] === v) return;
    if (k === 'n' && seatsAt(sel).some(function (s) { return s.n > v; }) && !confirm('Somebody has one of those seats. Take it away?')) return panel();
    before(); it[k] = v; if (k === 'w' && (it.t === 'round' || it.t === 'high')) it.h = v;
    changed(quiet);
  }
  root.addEventListener('click', function (e) {
    if (e.target === $('vp-dialog')) return close();
    var b = e.target.closest('button, summary'), it = item(sel);
    if (!b) return;
    var d = b.dataset;
    if (d.close) { close(); $('vp-start').hidden = !!D.plans.length; if (doc) { fit(); draw(); } return; }
    if (d.tab) { save().then(function () { sel = null; view = null; openPlan(+d.tab); }); return; }
    if (d.z) { if (d.z === 'fit') { fit(); draw(); } else zoom(d.z === 'in' ? 0.7 : 1.4); return; }
    if (d.u) return d.u === 'undo' ? step(undo, redo) : step(redo, undo);
    if (d.temp) return make({ template: d.temp });
    if (d.group) { group = d.group; return panel(); }
    if (d.add) return add(d.add);
    if (d.step) return setNum(d.step, (it[d.step] || 0) + parseFloat(d.by));
    if (d.color !== undefined) { before(); if (d.color) it.c = d.color; else delete it.c; return changed(); }
    if (d.find) { sel = d.find; it = item(sel); draw(); sel = null; return; }
    if (d.seat) {
      var s = seatsAt(sel).filter(function (q) { return q.n === +d.seat; })[0];
      if (D.manage) return seatDialog(+d.seat);
      if (s && s.hero === D.me) { if (confirm('Give up your seat?')) seatCall({ leave: true }); return; }
      return seatCall({ item: sel, n: +d.seat, me: true }).then(function (r) { if (r) toast('That’s your seat 🪑'); });
    }
    if (d.hero) { close(); return seatCall({ item: sel, n: seatOpen, hero: +d.hero }); }
    if (d.name) { close(); return seatCall({ item: sel, n: seatOpen, name: d.name }); }
    if (d.free) { close(); return seatCall({ item: sel, n: seatOpen }); }
    if (d.typed) { var h = +$('vp-hero').value, nm = $('vp-name').value.trim(); if (!h && !nm) return toast('Choose somebody, or type a name.'); close(); return seatCall(h ? { item: sel, n: seatOpen, hero: h } : { item: sel, n: seatOpen, name: nm }); }
    if (d.do === 'turn') { before(); it.r = (it.r + 45) % 360; return changed(); }
    if (d.do === 'copy') { before(); sel = copy(it, 0.75, 0.75).id; return changed(); }
    if (d.do === 'remove') return remove();
    if (d.do === 'auto') return seatCall({ auto: true }).then(function (r) { if (r) toast(r.seated + ' seated' + (r.left ? ', ' + r.left + ' without a seat: add more' : ' 🪑')); });
    if (d.do === 'repeat') return dialog('<h3>Repeat ' + esc(name(it)) + '</h3><p class="muted">Makes rows of the same thing, to the right and down. Tables get the next numbers.</p><div class="vp-fields"><label>Across<input type="number" id="vp-cols" min="1" max="30" value="3"></label><label>Down<input type="number" id="vp-rows" min="1" max="30" value="2"></label><label>Space between (m)<input type="number" id="vp-gap" min="0" max="50" step="0.1" value="' + (IT[it.t].group === 'Seating' ? 1 : 0.5) + '"></label></div><div class="row"><button type="button" class="btn btn-primary" data-menu="repeat">Make them</button><button type="button" class="btn btn-ghost" data-close="1">Close</button></div>');
    if (b.id === 'vp-more') return more();
    if (b.id === 'vp-edit') { edit = !edit; sel = null; if (!edit) save(); mode(); draw(); panel(); return; }
    switch (d.menu) {
      case 'repeat': var c = +$('vp-cols').value || 1, r = +$('vp-rows').value || 1, g = +$('vp-gap').value || 0; close(); repeat(Math.min(30, Math.max(1, c)), Math.min(30, Math.max(1, r)), Math.max(0, g)); break;
      case 'room': roomDialog(); break;
      case 'new': close(); start(); break;
      case 'image': $('vp-file').click(); break;
      case 'noimage': save().then(function () { return api(N.urls.plan + pid + '/image', new Blob([]), true); }).then(function (x) { refresh(x); roomDialog(); }, function (x) { toast(x.message); }); break;
      case 'saveroom':
        var w = parseFloat($('vp-rw').value), ht = parseFloat($('vp-rh').value), nn = $('vp-rname').value.trim();
        if (!(w >= 2 && w <= 1000 && ht >= 2 && ht <= 1000)) return toast('A room is 2 to 1,000 metres a side.');
        before(); doc.room = { w: f(w), h: f(ht) }; doc.open = $('vp-open').checked; snap = $('vp-snap').checked ? 0.25 : 0; if ($('vp-dim')) doc.dim = +$('vp-dim').value;
        doc.items.forEach(function (i) { i.x = clamp(i.x, doc.room.w); i.y = clamp(i.y, doc.room.h); });
        close(); view = null; changed();
        if (nn && nn !== plan().name) save().then(function () { return api(N.urls.plan + pid, { version: plan().version, name: nn }); }).then(function (x) { plan().version = x.version; plan().name = nn; tabs(); }, function (x) { toast(x.message); });
        break;
      case 'print': close(); sel = null; view = null; edit = false; mode(); save(); fit(); draw(); panel(); root.querySelectorAll('.vp-list details').forEach(function (x) { x.open = true; }); setTimeout(function () { fit(); draw(); window.print(); }, 150); break;
      case 'png': close(); picture(function (src) { var a = document.createElement('a'); a.href = src; a.download = (N.title + ' - ' + plan().name).replace(/[^\p{L}\p{N} ._-]+/gu, '') + '.png'; document.body.appendChild(a); a.click(); a.remove(); }); break;
      case 'delete': if (confirm('Delete “' + plan().name + '” with its seating? This can’t be undone.')) { dirty = false; api(N.urls.plan + pid + '/delete', {}).then(function (x) { close(); D = x; edit = false; openPlan(null); }, function (x) { toast(x.message); }); } break;
    }
  });
  root.addEventListener('change', function (e) {
    var it = item(sel), t = e.target;
    if (t.dataset.num) return setNum(t.dataset.num, parseFloat(t.value));
    if (t.id === 'vp-label' && it) { before(); if (t.value.trim()) it.label = t.value.trim().slice(0, 40); else delete it.label; changed(); }
    if (t.id === 'vp-place' && it) { before(); if (t.value) it.place = +t.value; else delete it.place; changed(); }
    if (t.id === 'vp-copy' && t.value) make({ copy: +t.value });
  });
  function tabs() { $('vp-tabs').innerHTML = D.plans.length ? D.plans.map(function (p) { return '<button type="button" role="tab" data-tab="' + p.id + '" aria-selected="' + (p.id === pid) + '">' + esc(p.name) + '</button>'; }).join('') : '<b style="align-self:center">' + esc(N.title) + '</b>'; }
  function mode() { var b = $('vp-edit'); b.hidden = !D.manage || !doc; b.textContent = edit ? 'Done' : 'Edit'; $('vp-undo').hidden = !edit; svg.style.cursor = edit ? 'default' : 'grab'; if (!edit) saved(''); }
  function openPlan(id) {
    var p = D.plans.filter(function (q) { return q.id === id; })[0] || D.plans[0];
    pid = p ? p.id : null; doc = p ? JSON.parse(JSON.stringify(p.doc)) : null;
    undo = []; redo = []; view = null; sel = null;
    $('vp-start').hidden = !!p || !D.manage;
    dirty = false; tabs(); mode(); draw(); panel(); buttons();
    if (!p) { if (D.manage) start(); else $('vp-panel').innerHTML = '<p>The organizer hasn’t drawn this venue yet.</p>'; }
  }
  window.addEventListener('resize', function () { if (doc) { fit(); draw(); } });
  setInterval(function () { if (!document.hidden && !dirty && !saving && !act && !$('vp-dialog').open && !busyTyping() && $('vp-start').hidden) reload(); }, 10000);
  openPlan(N.first);
  window.NevetPlan = { doc: function () { return doc; }, view: function () { return view; }, data: function () { return D; }, save: save, picture: picture, selected: function () { return sel; } };
})();
