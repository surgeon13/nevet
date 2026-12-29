/* An event's menu (event_menu.html): reading it, and for the organizer writing it. Every change is saved at once;
 * things in a section with a register ("Sold at") are on that register too (event_menu.py keeps them in step). */
(function () {
  'use strict';
  var N = window.NEVET_MENU, root = document.getElementById('em');
  if (!N || !root) return;
  var D = N.data, body = document.getElementById('em-body'), dlg = document.getElementById('em-dialog');
  var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var edit = D.manage && !D.doc.sections.some(function (s) { return s.items.length; }), diet = null, cur = null, busy = false, TAG = {};
  N.tags.forEach(function (t) { TAG[t.id] = t; });
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  var toastTimer;
  function toast(m) { var t = $('em-toast'); (dlg.open ? dlg : root).appendChild(t); t.textContent = m; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 3800); }
  function money(c) { return c === null || c === undefined ? '' : c === 0 ? 'Free' : N.currency + (c % 100 ? (c / 100).toFixed(2) : (c / 100).toLocaleString('en')); }
  function call(b) {
    return fetch(N.url, { method: b ? 'POST' : 'GET', credentials: 'same-origin', headers: { 'X-CSRF-Token': CSRF, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) { var e = new Error(d.error || 'That didn’t work. Try again.'); if (r.status === 409) e.data = d; throw e; } return d; }); });
  }
  // Sends a change. Nothing on the page changes until it's saved, so what's there is always what everyone sees.
  function send(b) {
    if (busy) return Promise.resolve(null);
    busy = true; $('em-saved').textContent = '…'; b.version = D.version;
    return call(b).then(function (d) { busy = false; D = d; $('em-saved').textContent = 'Saved ✓'; draw(); return d; }, function (e) {
      busy = false; $('em-saved').textContent = ''; if (e.data) { D = e.data; close(); draw(); } toast(e.message); return null;
    });
  }
  function draft() { return JSON.parse(JSON.stringify(D.doc)); }
  function find(doc, id) { for (var k = 0; k < doc.sections.length; k++) for (var j = 0; j < doc.sections[k].items.length; j++) if (doc.sections[k].items[j].id === id) return { s: doc.sections[k], i: doc.sections[k].items[j], at: j }; return null; }
  function section(doc, id) { return doc.sections.filter(function (s) { return s.id === id; })[0]; }
  function newId(doc) { var k = 0; doc.sections.forEach(function (s) { [s].concat(s.items).forEach(function (x) { k = Math.max(k, parseInt(x.id.replace(/\D/g, ''), 10) || 0); }); }); return 'm' + (k + 1); }
  function point(id) { return (D.points || []).filter(function (p) { return p.id === id; })[0]; }

  // ---------------------------------------------------------------- the page
  function suits(i) { return !diet || i.tags.indexOf(diet) >= 0 || (diet === 'vegetarian' && i.tags.indexOf('vegan') >= 0); }
  function row(i) {
    var w = '<span><b>' + esc(i.name) + '</b> ' + i.tags.map(function (t) { return '<span role="img" aria-label="' + TAG[t].label + '" title="' + TAG[t].label + '">' + TAG[t].emoji + '</span>'; }).join(' ') + (i.about ? '<small>' + esc(i.about) + '</small>' : '') + '</span>' + (i.out ? '<em>Sold out</em>' : '') + '<strong>' + esc(money(i.price)) + '</strong>';
    return '<li>' + (edit ? '<button type="button" class="em-it' + (i.out ? ' out' : '') + '" data-item="' + i.id + '">' + w + '</button>' : '<div class="em-it' + (i.out ? ' out' : '') + '">' + w + '</div>') + '</li>';
  }
  function draw() {
    var used = {}, h = '', any = false, doc = D.doc;
    doc.sections.forEach(function (s) { s.items.forEach(function (i) { any = true; i.tags.forEach(function (t) { used[t] = 1; }); }); });
    var diets = N.tags.filter(function (t) { return t.diet && (used[t.id] || (t.id === 'vegetarian' && used.vegan)); });
    if (!diets.some(function (t) { return t.id === diet; })) diet = null;
    if (doc.note) h += '<p class="em-note">' + esc(doc.note) + '</p>';
    if (!edit && diets.length) h += '<div class="em-diets" role="group" aria-label="Show only">' + diets.map(function (t) { return '<button type="button" data-diet="' + t.id + '" aria-pressed="' + (t.id === diet) + '">' + t.emoji + ' ' + t.label + '</button>'; }).join('') + '</div>';
    doc.sections.forEach(function (s) {
      var items = edit ? s.items : s.items.filter(suits), p = point(s.place);
      if (!edit && !items.length) return;
      h += '<section class="em-sec">' + (edit ? '<div class="em-sechead"><h3>' + esc(s.name) + '</h3><button type="button" class="btn btn-ghost btn-small" data-section="' + s.id + '">Change</button></div><p>' + (p ? '🧾 Sold at <a href="' + p.url + '">' + esc(p.name) + '</a>' : 'Not on a register') + '</p>' : '<h3>' + esc(s.name) + '</h3>') +
        '<ul class="em-list">' + items.map(row).join('') + '</ul>' + (edit ? '<button type="button" class="btn btn-ghost btn-small" data-new="' + s.id + '">+ Add to ' + esc(s.name) + '</button>' : '') + '</section>';
    });
    if (edit) {
      h += '<div class="em-add"><button type="button" class="btn btn-ghost" data-do="newsection">+ New section</button><button type="button" class="btn btn-ghost" data-do="paste">📋 Type or paste a whole list</button>' +
        (D.points.some(function (p) { return p.sells; }) ? '<button type="button" class="btn btn-ghost" data-do="bring">🧾 Bring what a register sells</button>' : '') + (D.others.length ? '<button type="button" class="btn btn-ghost" data-do="copy">Copy another event’s menu</button>' : '') + '</div>';
    } else if (!any) h += '<p class="em-note">The menu isn’t written yet.</p>';
    else {
      var key = N.tags.filter(function (t) { return used[t.id]; }).map(function (t) { return t.emoji + ' ' + t.label; }).join(' · ');
      h += '<div class="em-foot">' + (key ? '<p>' + key + '</p>' : '') + '<p>An allergy? Ask before you order: the signs here may not say everything.</p></div>';
    }
    body.innerHTML = h;
    $('em-edit').hidden = !D.manage; $('em-edit').textContent = edit ? 'Done' : 'Edit';
  }

  // ---------------------------------------------------------------- dialogs
  function dialog(h) { dlg.innerHTML = '<form method="dialog">' + h + '</form>'; if (!dlg.open) dlg.showModal(); }
  function close() { if (dlg.open) dlg.close(); }
  function buttons(main, more) { return '<div class="em-row"><button type="submit" class="btn btn-primary" data-save="' + main[0] + '">' + main[1] + '</button>' + (more || '') + '<button type="button" class="btn btn-ghost" data-do="close">Close</button></div>'; }
  function itemDialog(id, sid) {
    var f = id && find(D.doc, id), i = f ? f.i : { name: '', about: '', price: null, tags: [], out: false }, s = f ? f.s : section(D.doc, sid);
    cur = { id: id, sid: s.id };
    dialog('<h3>' + (f ? 'Change it' : 'Add to ' + esc(s.name)) + '</h3><label>Name<input id="em-name" maxlength="40" value="' + esc(i.name) + '" autocomplete="off"></label><label>What’s in it<input id="em-about" maxlength="200" value="' + esc(i.about) + '" autocomplete="off" placeholder="Optional"></label>' +
      '<div class="em-two"><label>Price (' + esc(N.currency) + ')<input id="em-price" inputmode="decimal" value="' + (i.price === null ? '' : i.price / 100) + '" placeholder="Empty: none shown" autocomplete="off"></label><label>Section<select id="em-section">' + D.doc.sections.map(function (q) { return '<option value="' + q.id + '"' + (q.id === s.id ? ' selected' : '') + '>' + esc(q.name) + '</option>'; }).join('') + '</select></label></div>' +
      '<div class="em-chips" role="group" aria-label="Signs">' + N.tags.map(function (t) { return '<button type="button" data-tag="' + t.id + '" aria-pressed="' + (i.tags.indexOf(t.id) >= 0) + '">' + t.emoji + ' ' + t.label + '</button>'; }).join('') + '</div>' +
      '<label class="em-check"><input type="checkbox" id="em-out"' + (i.out ? ' checked' : '') + '> Sold out</label>' + (point(s.place) ? '<p class="em-foot" style="text-align:left">🧾 The price and “sold out” are the same at ' + esc(point(s.place).name) + '. Without a price it can’t be sold there.</p>' : '') +
      buttons(['item', f ? 'Save' : 'Add'], (f ? '<button type="button" class="btn btn-ghost" data-move="-1" aria-label="Move up">↑</button><button type="button" class="btn btn-ghost" data-move="1" aria-label="Move down">↓</button><button type="button" class="btn btn-ghost em-danger" data-do="remove">Remove</button>' : '')));
    if (!f) $('em-name').focus();
  }
  function sectionDialog(id) {
    var s = id ? section(D.doc, id) : { name: '', place: null, items: [] };
    cur = { id: id };
    dialog('<h3>' + (id ? 'Change the section' : 'New section') + '</h3><label>Name<input id="em-name" maxlength="40" value="' + esc(s.name) + '" placeholder="Cocktails" autocomplete="off"></label>' +
      '<label>Sold at<select id="em-place"><option value="">Not on a register</option>' + D.points.map(function (p) { return '<option value="' + p.id + '"' + (p.id === s.place ? ' selected' : '') + '>🧾 ' + esc(p.name) + '</option>'; }).join('') + '<option value="new">+ A new register</option></select></label>' +
      '<label id="em-newreg" hidden>The new register’s name<input id="em-regname" maxlength="40" value="Bar" autocomplete="off"></label><p class="em-foot" style="text-align:left">Everything with a price goes on that register by itself.</p>' +
      buttons(['section', id ? 'Save' : 'Add'], id ? '<button type="button" class="btn btn-ghost" data-move="-1" aria-label="Move up">↑</button><button type="button" class="btn btn-ghost" data-move="1" aria-label="Move down">↓</button><button type="button" class="btn btn-ghost em-danger" data-do="remove">Remove</button>' : ''));
  }
  function more() {
    var h = '<h3>Menu</h3><div class="em-menu"><button type="button" class="btn btn-ghost" data-do="print">🖨️ Print the menu</button>' + (N.member ? '<a class="btn btn-ghost" href="' + N.cards + '">🔳 QR cards for the tables</a>' : '');
    if (D.manage) h += '<label class="em-check"><input type="checkbox" id="em-public"' + (D.doc.public ? ' checked' : '') + '> Anyone with the link can read it</label><label>A line at the top<input id="em-note" maxlength="300" value="' + esc(D.doc.note) + '" placeholder="Kitchen open till 23:00" autocomplete="off"></label>';
    dialog(h + '</div>' + (D.manage ? buttons(['page', 'Save']) : '<div class="em-row"><button type="button" class="btn btn-ghost" data-do="close">Close</button></div>'));
  }
  function choose(kind, title, list, note) { dialog('<h3>' + title + '</h3><p class="em-foot" style="text-align:left">' + note + '</p><div class="em-menu">' + list.map(function (x) { return '<button type="button" class="btn btn-ghost" data-' + kind + '="' + x.id + '">' + esc(x.name || x.title) + '</button>'; }).join('') + '</div><div class="em-row"><button type="button" class="btn btn-ghost" data-do="close">Close</button></div>'); }

  // ---------------------------------------------------------------- saving what's in a dialog
  function saveItem() {
    var name = $('em-name').value.trim(), raw = $('em-price').value.trim().replace(',', '.'), price = raw === '' ? null : Math.round(parseFloat(raw) * 100), doc = draft(), to = section(doc, $('em-section').value);
    if (!name) return toast('Give it a name.');
    if (raw !== '' && !/^\d+(\.\d+)?$/.test(raw)) return toast('The price is a number, like 25 or 12.50.');
    var f = cur.id && find(doc, cur.id), i = f ? f.i : { id: newId(doc), reg: null };
    i.name = name; i.about = $('em-about').value.trim(); i.price = price; i.out = $('em-out').checked;
    i.tags = [].map.call(dlg.querySelectorAll('[data-tag][aria-pressed=true]'), function (b) { return b.dataset.tag; });
    if (!f) to.items.push(i); else if (f.s !== to) { f.s.items.splice(f.at, 1); to.items.push(i); }
    var fresh = !f;
    send({ doc: doc, push: [i.id] }).then(function (d) { if (!d) return; if (fresh) { itemDialog(null, to.id); toast(name + ' added. Another one?'); } else close(); });
  }
  function saveSection() {
    var name = $('em-name').value.trim(), place = $('em-place').value;
    if (!name) return toast('Give the section a name.');
    var id = cur.id;
    function go(at) {
      var doc = draft(), s = id ? section(doc, id) : { id: newId(doc), items: [] }, renamed = s.name !== name;
      s.name = name; s.place = at; if (!id) doc.sections.push(s);
      send({ doc: doc, push: renamed ? s.items.map(function (i) { return i.id; }) : [] }).then(function (d) { if (d) close(); });
    }
    if (place !== 'new') return go(place ? +place : null);
    send({ register: $('em-regname').value.trim() }).then(function (d) { if (d) go(d.register); });
  }
  function move(by) {
    var doc = draft(), f = !dlg.querySelector('#em-place') && find(doc, cur.id), list = f ? f.s.items : doc.sections, at = f ? f.at : list.findIndex(function (s) { return s.id === cur.id; }), to = at + by;
    if (to < 0 || to >= list.length) return;
    list.splice(to, 0, list.splice(at, 1)[0]); send({ doc: doc });
  }
  function remove() {
    var doc = draft(), f = find(doc, cur.id), s = f ? null : section(doc, cur.id), gone = f ? [f.i] : s.items, regs = gone.filter(function (i) { return i.reg; }).map(function (i) { return i.reg; });
    if ((s && gone.length) || regs.length) if (!confirm('Remove “' + (f ? f.i.name : s.name) + '”' + (regs.length ? ' from the menu and the register' : ' and everything in it') + '?')) return;
    if (f) f.s.items.splice(f.at, 1); else doc.sections.splice(doc.sections.indexOf(s), 1);
    send({ doc: doc, drop: regs }).then(function (d) { if (d) close(); });
  }
  dlg.addEventListener('submit', function (e) {
    e.preventDefault();
    var b = dlg.querySelector('[data-save]'), k = b && b.dataset.save;
    if (k === 'item') saveItem();
    else if (k === 'section') saveSection();
    else if (k === 'paste') send({ paste: $('em-text').value }).then(function (d) { if (d) { close(); toast(d.added + ' added'); } });
    else if (k === 'page') { var doc = draft(); doc.public = $('em-public').checked; doc.note = $('em-note').value.trim(); send({ doc: doc }).then(function (d) { if (d) close(); }); }
  });
  root.addEventListener('change', function (e) { if (e.target.id === 'em-place') $('em-newreg').hidden = e.target.value !== 'new'; });
  root.addEventListener('click', function (e) {
    if (e.target === dlg) return close();
    var b = e.target.closest('button'), d = b && b.dataset;
    if (!b) return;
    if (d.diet) { diet = diet === d.diet ? null : d.diet; return draw(); }
    if (d.item) return itemDialog(d.item);
    if (d.new) return itemDialog(null, d.new);
    if (d.section) return sectionDialog(d.section);
    if (d.tag) return b.setAttribute('aria-pressed', b.getAttribute('aria-pressed') !== 'true');
    if (d.move) return move(+d.move);
    if (d.bring) return send({ bring: +d.bring }).then(function (r) { if (r) { close(); toast(r.added + ' added'); } });
    if (d.copy) { if (D.doc.sections.some(function (s) { return s.items.length; }) && !confirm('This replaces what’s on the menu now. Go on?')) return; return send({ copy: +d.copy }).then(function (r) { if (r) close(); }); }
    switch (d.do) {
      case 'edit': edit = !edit; $('em-saved').textContent = ''; draw(); break;
      case 'more': more(); break;
      case 'close': close(); break;
      case 'print': close(); edit = false; diet = null; draw(); window.print(); break;
      case 'remove': remove(); break;
      case 'newsection': sectionDialog(null); break;
      case 'paste': dialog('<h3>A whole list</h3><p class="em-foot" style="text-align:left">One thing a line. A line that ends in “:” starts a section.</p><textarea id="em-text" rows="9" placeholder="Drinks:&#10;Beer 20&#10;Mulled wine, with orange 25&#10;Sweets:&#10;Honey cake 15"></textarea>' + buttons(['paste', 'Add them'])); break;
      case 'bring': choose('bring', 'From which register?', D.points.filter(function (p) { return p.sells; }), 'Everything it sells comes to the menu, and stays the same in both.'); break;
      case 'copy': choose('copy', 'Which event’s menu?', D.others, 'With its prices. It isn’t on a register until you choose one.'); break;
    }
  });
  setInterval(function () { if (document.hidden || busy || dlg.open) return; call().then(function (d) { if (!busy && !dlg.open && JSON.stringify(d) !== JSON.stringify(D)) { D = d; draw(); } }, function () { }); }, 20000);
  draw();
})();
