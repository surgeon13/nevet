// Durak (durak.html): the other players, the cards on the table and your own hand. The station deals, keeps the rules
// and plays for the computer (durak.py); this page asks every second whether anything changed.
(function () {
  'use strict';
  var V = window.NEVET_TABLE, root = document.getElementById('dk');
  if (!V || !root) return;
  var API = root.dataset.api, CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var SUIT = { s: '♠', h: '♥', d: '♦', c: '♣' }, NAME = { s: 'spades', h: 'hearts', d: 'diamonds', c: 'clubs' };
  var busy = false, sel = null, wasTurn = false, seen = 0, got = Date.now();
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  var toastTimer;
  function toast(m) { var t = $('dk-toast'); t.textContent = m; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 3500); }
  function api(method, body) {
    return fetch(API + (method === 'GET' ? '?v=' + V.version : ''), { method: method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF }, body: body ? JSON.stringify(body) : undefined })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || 'Something went wrong.'); return d; }); });
  }
  function take(d) { if (d.version < V.version) return; V = d; got = Date.now(); render(); }
  function send(body) {
    if (busy) return;
    busy = true; sel = null;
    api('POST', body).then(function (d) { busy = false; if (d.gone) location.href = '/games'; else if (d.go) location.href = d.go; else take(d); },
                           function (e) { busy = false; toast(e.message); render(); });
  }

  // ---------------------------------------------------------------- pieces
  function label(c) { return ({ T: '10', J: 'Jack', Q: 'Queen', K: 'King', A: 'Ace' }[c[0]] || c[0]) + ' of ' + NAME[c[1]]; }
  function card(c, cls) {
    if (c === 'back') return '<span class="card back ' + (cls || '') + '"></span>';
    return '<span class="card ' + (c[1] === 'h' || c[1] === 'd' ? 'red ' : '') + (cls || '') + '"><b>' + (c[0] === 'T' ? '10' : c[0]) + '</b><i>' + SUIT[c[1]] + '</i></span>';
  }
  function seatOf(seat) { return V.seats.filter(function (s) { return s.seat === seat; })[0] || {}; }
  function isMe(seat) { return V.mine.indexOf(seat) >= 0; }
  function who(seat) { return isMe(seat) ? 'You' : seatOf(seat).who || 'Seat ' + (seat + 1); }
  var portraits = {};
  function portrait(s) {
    if (s.emoji) return '<span aria-hidden="true">' + s.emoji + '</span>';
    if (!s.hero || !s.appearance || !window.NevetHero || !NevetHero.supported()) return '<span aria-hidden="true">🌱</span>';
    if (portraits[s.hero] === undefined) { try { portraits[s.hero] = NevetHero.snapshot(s.appearance, window.NEVET_CATALOG, 120, 140); } catch (e) { portraits[s.hero] = ''; } }
    return portraits[s.hero] ? '<img src="' + portraits[s.hero] + '" alt="">' : '<span aria-hidden="true">🌱</span>';
  }
  function T() { return V.table; }
  function O() { return (T() && T().options) || null; }
  function mine() { return O() && O().turn; }
  function names(seats) { var n = seats.map(who); return n.length > 2 ? n.slice(0, -1).join(', ') + ' and ' + n[n.length - 1] : n.join(' and '); }

  // ---------------------------------------------------------------- what's going on
  function statusText() {
    if (V.status === 'waiting') return V.seats.length < 2 ? 'Waiting for friends, or start against the computer.' : V.seats.length + ' players sitting. Start when everyone is here.';
    var t = T(), o = O();
    if (t.over) return t.durak === null ? '🤝 Nobody is the durak!' : isMe(t.durak) ? '🤡 You are the durak!' : '🤡 ' + who(t.durak) + ' is the durak!';
    if (mine()) {
      if (o.role === 'defend') return '🛡 Your turn: beat the card' + (t.table.length > 1 ? 's' : '') + ' or take ' + (t.table.length > 1 ? 'them' : 'it');
      if (!t.table.length) return '⚔️ Your turn: attack ' + who(t.defender);
      return (t.taking ? who(t.defender) + ' takes. Add more?' : 'All beaten. Add another card?');
    }
    var w = t.waiting;
    if (!w.length) return '';
    if (w[0] === t.defender) return '🛡 ' + who(w[0]) + ' defends';
    return t.table.length ? names(w) + (w.length > 1 ? ' may' : ' may') + ' add cards' : '⚔️ ' + who(w[0]) + ' attacks ' + (isMe(t.defender) ? 'you' : who(t.defender));
  }

  // ---------------------------------------------------------------- the waiting room
  function waiting() {
    var rows = [], sat = V.mine.length, free = V.max - V.seats.length;
    for (var i = 0; i < V.max; i++) {
      var s = seatOf(i);
      if (!s.who && i > V.seats.length + 1) continue;
      rows.push('<li class="hd-wseat"><span class="hd-pic">' + (s.who ? portrait(s) : '') + '</span><span>' +
        (s.who ? '<b>' + esc(s.who) + '</b>' + (isMe(i) ? ' <small>(you)</small>' : '') : '<span class="muted">Free seat</span>') + '</span>' +
        (!s.who && !sat ? '<button type="button" class="btn btn-primary btn-small" data-sit="' + i + '">Sit here</button>' : '') +
        (isMe(i) && !V.creator ? '<button type="button" class="btn btn-ghost btn-small" data-leave="' + i + '">Leave</button>' : '') + '</li>');
    }
    var alone = V.seats.length + V.bots < 2;
    return '<ul class="hd-wait">' + rows.join('') + '</ul>' + (sat ? '<div class="dk-bots">🤖 Computer players ' +
      '<button type="button" class="btn btn-ghost" data-bots="' + (V.bots - 1) + '"' + (V.bots ? '' : ' disabled') + ' aria-label="One fewer">−</button><b>' + V.bots + '</b>' +
      '<button type="button" class="btn btn-ghost" data-bots="' + (V.bots + 1) + '"' + (V.bots < free ? '' : ' disabled') + ' aria-label="One more">+</button></div>' +
      '<div class="hd-actions"><button type="button" class="btn btn-primary" data-do="start">' + (alone ? 'Play against the computer' : 'Deal the cards') + '</button>' : '<div class="hd-actions">') +
      (V.creator ? '<button type="button" class="btn btn-ghost" data-do="cancel">Clear the table away</button>' : '') + '</div>';
  }

  // ---------------------------------------------------------------- the table
  function others(t) {
    var ps = t.players, at = 0;
    ps.forEach(function (p, i) { if (isMe(p.seat)) at = i + 1; });
    ps = ps.slice(at).concat(ps.slice(0, at)).filter(function (p) { return !isMe(p.seat); });         // (from your left, round the table)
    return '<ul class="dk-others">' + ps.map(function (p) {
      var role = t.over || p.out ? '' : p.seat === t.defender ? '🛡' : p.seat === t.attacker ? '⚔️' : '';
      return '<li class="dk-o' + (t.waiting.indexOf(p.seat) >= 0 ? ' on' : '') + (p.out ? ' safe' : '') + '">' +
        (role ? '<span class="dk-role" title="' + (role === '🛡' ? 'Defends' : 'Attacks') + '">' + role + '</span>' : '') +
        '<span class="hd-pic">' + portrait(seatOf(p.seat)) + '</span><b>' + esc(who(p.seat)) + '</b>' +
        '<small>' + (p.out ? '✓ safe' : '🂠 ' + p.cards) + (p.left ? ' · 🤖' : '') + '</small></li>';
    }).join('') + '</ul>';
  }
  function felt(t) {
    var o = sel && O() ? O().cards[sel] : null, red = t.trump === 'h' || t.trump === 'd', n = t.table.length * 2;
    var pairs = t.table.map(function (p, i) {
      var pick = o && o.beats && o.beats.indexOf(i) >= 0, fresh = i >= seen ? ' new' : '';
      return (pick ? '<button type="button" class="dk-pair pick" data-on="' + i + '" aria-label="Beat the ' + label(p[0]) + '">' : '<span class="dk-pair' + fresh + '">') +
        card(p[0]) + (p[1] ? card(p[1]) : '') + (pick ? '</button>' : '</span>');
    }).join('');
    seen = t.table.length;
    return '<div class="dk-felt"><div class="dk-pack"><div class="dk-pile">' +
      (t.pack ? card(t.trump_card, 'trump') + (t.pack > 1 ? card('back') : '') : '<span class="suit' + (red ? ' red' : '') + '">' + SUIT[t.trump] + '</span>') + '</div>' +
      (t.pack ? t.pack + ' left' : 'trump') + '</div><div class="dk-pairs">' + (n ? pairs : '<span class="dk-none">' + (t.over ? '' : 'Round ' + t.round) + '</span>') +
      (o && o.pass ? '<button type="button" class="dk-passon" data-pass="1">↪ Pass it on</button>' : '') + '</div></div>';
  }
  function hand(t) {
    if (!t.hand) return '';
    var o = O(), per = window.innerWidth < 520 ? 9 : 14, rows = [], cards = t.hand;
    var lines = Math.max(1, Math.ceil(cards.length / per)), each = Math.ceil(cards.length / lines);
    for (var r = 0; r < lines; r++) rows.push(cards.slice(r * each, (r + 1) * each));
    return '<div class="dk-hand' + (mine() ? ' mine' : '') + '" role="group" aria-label="Your cards">' + rows.map(function (row) {
      return '<div class="dk-row">' + row.map(function (c) {
        var can = o && o.cards[c];
        return '<button type="button" class="dk-c' + (can ? ' can' : '') + (sel === c ? ' sel' : '') + (c[1] === t.trump ? ' trump' : '') + '" data-card="' + c + '" aria-label="' +
          label(c) + (c[1] === t.trump ? ', trump' : '') + (can ? '' : ', can’t be played now') + '">' + card(c) + '</button>';
      }).join('') + '</div>';
    }).join('') + '</div>';
  }
  function acts(t) {
    var o = O(), h = '';
    if (!o) return '';
    var me = t.players.filter(function (p) { return isMe(p.seat); })[0];
    if (o.take) h += '<button type="button" class="hd-act dk-act-take" data-do="take">Take ' + (t.table.length > 1 ? 'them' : 'it') + '</button>';
    if (o.done) h += '<button type="button" class="hd-act check" data-do="done">' + (t.taking ? 'No more' : 'Done') + '</button>';
    if (sel) h = '<span class="dk-hint">Tap the card to beat' + (o.cards[sel] && o.cards[sel].pass ? ', or pass it on' : '') + '</span>' + h;
    if (!h) h = '<span class="dk-hint">' + (me.out ? 'You’re safe! Watching the others.' : mine() ? 'Tap a card to attack' : Object.keys(o.cards).length ? 'You can add a raised card' : '') + '</span>';
    return '<div class="dk-acts">' + h + '</div>';
  }
  function log(t) {
    return '<ol class="hd-log">' + t.log.slice().reverse().map(function (l) {
      return '<li>' + (l.seat !== null ? '<b>' + esc(l.seat !== null ? seatOf(l.seat).who : '') + '</b> ' : '') + esc(l.text) + '</li>';
    }).join('') + '</ol>';
  }
  function ending(t) {
    var ps = t.players.slice().sort(function (a, b) { return (a.place || 99) - (b.place || 99); });
    var me = V.mine.length && t.durak !== null && isMe(t.durak);
    return '<div class="dk-end"><div class="big" aria-hidden="true">' + (t.durak === null ? '🤝' : V.mine.length && !me ? '🎉' : '🤡') + '</div><h3>' +
      esc(t.durak === null ? 'The last cards went together' : me ? 'The fool’s hat is yours. Another go?' : V.mine.length ? 'You got away!' : who(t.durak) + ' wears the fool’s hat') + '</h3><ol>' +
      ps.map(function (p) { return '<li>' + (p.seat === t.durak ? '🤡 ' : (p.place || '') + '. ') + esc(who(p.seat)) + (p.left ? ' <small>(left)</small>' : '') + '</li>'; }).join('') + '</ol>' +
      (V.mine.length ? '<button type="button" class="btn btn-primary" data-do="again">Play again</button>' : t.next ? '<a class="btn btn-primary" href="/games/' + t.next + '">To the next game</a>' : '') + '</div>';
  }
  function render() {
    var t = T();
    $('dk-status').textContent = statusText();
    $('dk-status').className = 'hd-status' + (mine() ? ' is-mine' : '') + (V.status === 'over' ? ' is-over' : '');
    if (sel && !(O() && O().cards[sel])) sel = null;
    var focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.card : null;
    $('dk-body').innerHTML = V.status === 'waiting' ? waiting() : others(t) + (t.over ? ending(t) : felt(t) + acts(t) + hand(t)) +
      '<div class="hd-actions"><button type="button" class="btn btn-ghost btn-small" id="dk-away" data-do="play_for" hidden></button>' +
      (O() && !t.over && !t.players.some(function (p) { return isMe(p.seat) && p.out; }) ? '<button type="button" class="btn btn-ghost btn-small" data-do="leave">Leave the game</button>' : '') + '</div>' + log(t);
    if (focus) { var f = root.querySelector('[data-card="' + focus + '"]'); if (f) f.focus(); }
    $('dk-join').hidden = V.status !== 'waiting';
    if (mine() && !wasTurn && navigator.vibrate) navigator.vibrate([40, 60, 40]);
    wasTurn = !!mine();
    away();
  }
  function away() {                                   // someone hasn't moved for a while: the computer can, for them
    var t = T(), b = $('dk-away');
    if (!b || !O() || V.status !== 'playing') return;
    var w = t.waiting.filter(function (s) { return !isMe(s) && !seatOf(s).bot && !t.players.some(function (p) { return p.seat === s && p.bot !== null; }); });
    b.hidden = !w.length || t.ago + (Date.now() - got) / 1000 < V.wait_s;
    b.textContent = '🤖 Play for ' + names(w) + ' (away)';
  }

  // ---------------------------------------------------------------- taps
  root.addEventListener('click', function (e) {
    var b = e.target.closest('[data-do],[data-sit],[data-leave],[data-bots],[data-card],[data-on],[data-pass]');
    if (!b) return;
    var d = b.dataset;
    if (d.sit) return send({ action: 'sit', seat: +d.sit });
    if (d.leave) return send({ action: 'leave', seat: +d.leave });
    if (d.bots) return send({ action: 'bots', n: +d.bots });
    if (d.on) return send({ action: 'card', card: sel, on: +d.on });
    if (d.pass) return send({ action: 'pass', card: sel });
    if (d.card) {
      var o = O() && O().cards[d.card];
      if (!o) { sel = null; render(); return; }
      if (o.throw) return send({ action: 'card', card: d.card });
      if (o.beats.length === 1 && !o.pass) return send({ action: 'card', card: d.card, on: o.beats[0] });
      if (!o.beats.length && o.pass) return send({ action: 'pass', card: d.card });
      sel = sel === d.card ? null : d.card;
      render();
      return;
    }
    if (d.do === 'cancel' && !confirm('Clear this table away?')) return;
    if (d.do === 'leave' && !confirm('Leave the game? It counts as a loss, and the computer plays your cards on. (To stop for now, just close the page: the game waits for you.)')) return;
    send({ action: d.do });
  });
  $('dk-help-btn').addEventListener('click', function () { var h = $('dk-help'); h.hidden = !h.hidden; this.setAttribute('aria-expanded', String(!h.hidden)); });
  addEventListener('resize', render);

  function poll() {
    if (document.hidden || busy) return setTimeout(poll, 700);
    api('GET').then(function (d) { if (!d.same && !busy) take(d); else away(); }, function () {})
      .then(function () { setTimeout(poll, V.status === 'over' ? 5000 : 900); });
  }
  render();
  setTimeout(poll, 900);
  window.NevetDurak = { view: function () { return V; } };
})();
