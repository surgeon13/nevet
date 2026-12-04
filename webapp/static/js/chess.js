// A chess table (table.html): the board, the seats with their heroes, moves by tapping. The station keeps the rules
// (chess.py) and the game (tables.py); this page asks it every second whether anything changed.
(function () {
  'use strict';
  var V = window.NEVET_TABLE, root = document.getElementById('cg');
  if (!V || !root) return;
  var API = root.dataset.api;
  var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var FWD = { chess: [[0, 1], [0, -1]], chess4: [[0, 1], [1, 0], [0, -1], [-1, 0]] };
  var LOOK = {
    white: ['#f6f1e3', '#2b2b2b', '#2b2b2b'], black: ['#333333', '#0d0d0d', '#e8e8e8'], red: ['#d9534f', '#5a1715', '#ffffff'],
    blue: ['#3b7dd8', '#132b52', '#ffffff'], yellow: ['#f2c618', '#5a4706', '#3a2e00'], green: ['#3fa34d', '#123d18', '#ffffff'],
    out: ['#b3b8b3', '#666b66', '#f0f0f0']
  };
  var NAMES = { K: 'king', Q: 'queen', R: 'rook', B: 'bishop', N: 'knight', P: 'pawn' };
  var SYM = { K: '♔', Q: '♕', R: '♖', B: '♗', N: '♘', P: '' };
  var selected = null, spin = 0, busy = false, wasMyTurn = false;
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  var toastTimer;
  function toast(msg) { var t = $('cg-toast'); t.textContent = msg; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 3500); }

  function api(method, body) {
    return fetch(API + (method === 'GET' ? '?v=' + V.version : ''), {
      method: method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || 'Something went wrong.'); return d; }); });
  }

  // ---------------------------------------------------------------- whose eyes: your side at the bottom
  function mine(seat) { return V.mine.indexOf(seat) >= 0; }
  function myTurn() { return V.status === 'playing' && mine(V.turn); }
  function viewSeat() {
    var n = V.seats.length;
    if (V.solo) return V.status === 'playing' ? V.turn : 0;
    if (V.mine.length) return (V.mine[0] + spin) % n;
    return spin % n;
  }
  function place(x, y) {
    var f = FWD[V.game][viewSeat()], r = [f[1], -f[0]], c = (V.size - 1) / 2, dx = x - c, dy = y - c;
    return [Math.round(dx * r[0] + dy * r[1] + c), Math.round(-(dx * f[0] + dy * f[1]) + c)];
  }
  function sqName(x, y) { return 'abcdefghijklmn'[x] + (y + 1); }

  // ---------------------------------------------------------------- drawing
  function pieceSvg(p) {
    var seat = V.seats[p[0]], look = LOOK[V.out.indexOf(p[0]) >= 0 ? 'out' : seat.color];
    return '<svg class="pc" viewBox="0 0 45 45" style="--pc:' + look[0] + ';--pcs:' + look[1] + ';--pcd:' + look[2] + '" aria-hidden="true"><use href="#pc-' + p[1] + '"/></svg>';
  }
  function kingsInCheck() {
    var out = {};
    Object.keys(V.board).forEach(function (k) { var p = V.board[k]; if (p[1] === 'K' && V.check.indexOf(p[0]) >= 0) out[k] = true; });
    return out;
  }
  function renderBoard() {
    var n = V.size, b = $('cg-board'), holes = {}, last = null, checks = kingsInCheck();
    V.holes.forEach(function (h) { holes[h[0] + ',' + h[1]] = true; });
    for (var i = V.history.length - 1; i >= 0; i--) { if (V.history[i].f) { last = V.history[i]; break; } }
    var targets = {};
    if (selected) V.legal.forEach(function (m) { if (m.from === selected) targets[m.to] = true; });
    b.style.setProperty('--n', n);
    b.className = 'cg-board cg-' + V.game;
    var html = '';
    for (var x = 0; x < n; x++) {
      for (var y = 0; y < n; y++) {
        var k = x + ',' + y;
        if (holes[k]) continue;
        var pos = place(x, y), p = V.board[k];
        var cls = 'sq ' + ((x + y) % 2 ? 'light' : 'dark');
        if (last && (last.f === k || last.t === k)) cls += ' last';
        if (selected === k) cls += ' sel';
        if (targets[k]) cls += p ? ' hit' : ' to';
        if (checks[k]) cls += ' check';
        if (myTurn() && V.legal.some(function (m) { return m.from === k; })) cls += ' can';
        var label = sqName(x, y) + (p ? ': ' + V.seats[p[0]].name + ' ' + NAMES[p[1]] : '');
        html += '<button type="button" class="' + cls + '" data-k="' + k + '" style="grid-column:' + (pos[0] + 1) + ';grid-row:' + (pos[1] + 1) + '" aria-label="' + label + '">' +
          (p ? pieceSvg(p) : '') + (pos[1] === n - 1 && V.game === 'chess' ? '<i class="f">' + 'abcdefgh'[x] + '</i>' : '') +
          (pos[0] === 0 && V.game === 'chess' ? '<i class="r">' + (y + 1) + '</i>' : '') + '</button>';
      }
    }
    b.innerHTML = html;
  }
  var portraits = {};
  function portrait(s) {
    if (!s.hero || !s.appearance || !window.NevetHero || !NevetHero.supported()) return '';
    if (!portraits[s.hero]) { try { portraits[s.hero] = NevetHero.snapshot(s.appearance, window.NEVET_CATALOG, 120, 140); } catch (e) { portraits[s.hero] = ''; } }
    return portraits[s.hero] ? '<img src="' + portraits[s.hero] + '" alt="">' : '';
  }
  function renderSeats() {
    $('cg-seats').innerHTML = V.seats.map(function (s) {
      var you = mine(s.seat), turn = V.status === 'playing' && V.turn === s.seat;
      return '<li class="cg-seat c-' + s.color + (turn ? ' turn' : '') + (s.out ? ' is-out' : '') + '">' +
        '<span class="cg-pic">' + (portrait(s) || '<span class="cg-dot"></span>') + '</span>' +
        '<span class="cg-who"><b>' + esc(s.who || 'Free seat') + (you && !V.solo ? ' <small>(you)</small>' : '') + '</b>' +
        '<small>' + esc(s.name) + (V.mode === 'teams' ? ' · team ' + (s.seat % 2 ? 'Blue-Green' : 'Red-Yellow') : '') +
        (V.mode === 'ffa' ? ' · ' + s.points + ' points' : '') + (s.out ? ' · out' : '') + (s.result === 'win' ? ' · 🏆' : '') + (turn ? ' · to move' : '') + '</small></span>' +
        (V.status === 'waiting' && !s.who ? '<button type="button" class="btn btn-primary btn-small" data-sit="' + s.seat + '">Sit here</button>' : '') +
        (V.status === 'waiting' && you ? '<button type="button" class="btn btn-ghost btn-small" data-leave="' + s.seat + '">Leave</button>' : '') + '</li>';
    }).join('');
  }
  function winnersText(r) {
    if (r.draw) return 'Draw: ' + r.how + '.';
    var names = r.winners.map(function (s) { var x = V.seats[s]; return x.who ? x.who + ' (' + x.name + ')' : x.name; });
    return '🏆 ' + names.join(' and ') + (names.length > 1 ? ' win' : ' wins') + ': ' + r.how + '.';
  }
  function renderStatus() {
    var el = $('cg-status'), t = '';
    if (V.status === 'waiting') {
      var free = V.seats.filter(function (s) { return !s.who; }).length;
      t = 'Waiting for ' + free + ' more player' + (free === 1 ? '' : 's') + '.';
    } else if (V.result) {
      t = winnersText(V.result);
    } else {
      var s = V.seats[V.turn];
      t = myTurn() ? (V.solo ? s.name + ' to move' : 'Your move') : (s.name + ' to move' + (s.who ? ' (' + s.who + ')' : ''));
      if (V.check.indexOf(V.turn) >= 0) t += ': check!';
      if (V.draw_offer != null && V.draw_offer !== V.turn && mine(V.turn) === false && mine(V.draw_offer) === false) t += ' · a draw is offered';
    }
    el.textContent = t;
    el.className = 'cg-status' + (myTurn() ? ' is-mine' : '') + (V.result ? ' is-over' : '');
  }
  function renderActions() {
    var a = [], playing = V.status === 'playing';
    if (playing && V.mine.length) {
      if (V.draw_offer != null && !mine(V.draw_offer) && V.game === 'chess') {
        a.push('<span class="cg-offer">' + esc(V.seats[V.draw_offer].name) + ' offers a draw</span>');
        a.push('<button type="button" class="btn btn-primary btn-small" data-draw="accept">Accept</button><button type="button" class="btn btn-ghost btn-small" data-draw="decline">No thanks</button>');
      } else if (V.game === 'chess' && !V.solo) {
        a.push(V.draw_offer != null && mine(V.draw_offer) ? '<span class="muted">Draw offered…</span>' : '<button type="button" class="btn btn-ghost btn-small" data-draw="offer">Offer a draw</button>');
      }
      if (V.solo && V.moves_count) a.push('<button type="button" class="btn btn-ghost btn-small" data-act="undo">↶ Take back</button>');
      a.push('<button type="button" class="btn btn-ghost btn-small" data-act="resign">' + (V.mode === 'ffa' ? 'Resign (leave the game)' : 'Resign') + '</button>');
    }
    if (!V.mine.length || V.status !== 'playing') a.push('<button type="button" class="btn btn-ghost btn-small" data-act="turn">⟳ Turn the board</button>');
    if (V.status === 'waiting' && V.mine.length) a.push('<button type="button" class="btn btn-ghost btn-small" data-act="cancel">Clear the table away</button>');
    if (V.status === 'over') a.push('<a class="btn btn-primary btn-small" href="/games">New game</a>');
    $('cg-actions').innerHTML = a.join('');
    $('cg-invite').hidden = V.status !== 'waiting';
  }
  function renderMoves() {
    var li = [];
    V.history.forEach(function (h) {
      var s = V.seats[h.seat], c = s ? s.color : '';
      if (h.event) { li.push('<li class="ev c-' + c + '">' + esc(s.name) + ' ' + esc(h.event) + '</li>'); return; }
      var txt = h.castle ? '♔ castles' : (SYM[h.piece] || '') + h.from + (h.take ? '×' : '–') + h.to + (h.promo ? '=' + SYM[h.promo] : '');
      var chk = h.mate ? '#' : (h.check === true || (h.check && h.check.length)) ? '+' : '';
      li.push('<li class="c-' + c + '"><span class="cg-dot"></span>' + esc(txt + chk) + '</li>');
    });
    $('cg-moves').innerHTML = li.join('');
  }
  function render() {
    renderStatus(); renderSeats(); renderBoard(); renderActions(); renderMoves();
    var mt = myTurn();
    if (mt && !wasMyTurn && navigator.vibrate && !V.solo) navigator.vibrate(60);
    wasMyTurn = mt;
  }

  // ---------------------------------------------------------------- playing
  function send(body) {
    if (busy) return Promise.resolve();
    busy = true;
    return api('POST', body).then(function (d) {
      busy = false;
      if (d.gone) { location.href = '/games'; return; }
      V = d; selected = null; render();
    }, function (e) { busy = false; selected = null; render(); toast(e.message); });
  }
  function promoPick(moves, done) {
    var seat = V.seats[V.turn], look = LOOK[seat.color], box = $('cg-promo');
    box.innerHTML = '<p>Turn your pawn into:</p>' + ['Q', 'R', 'B', 'N'].map(function (t) {
      return '<button type="button" data-promo="' + t + '" aria-label="' + NAMES[t] + '"><svg class="pc" viewBox="0 0 45 45" style="--pc:' + look[0] + ';--pcs:' + look[1] + ';--pcd:' + look[2] + '"><use href="#pc-' + t + '"/></svg></button>';
    }).join('');
    box.hidden = false;
    box.onclick = function (e) { var b = e.target.closest('[data-promo]'); if (!b) return; box.hidden = true; done(b.dataset.promo); };
  }
  $('cg-board').addEventListener('click', function (e) {
    var b = e.target.closest('.sq');
    if (!b || !myTurn() || busy) return;
    var k = b.dataset.k;
    if (selected) {
      var moves = V.legal.filter(function (m) { return m.from === selected && m.to === k; });
      if (moves.length) {
        var from = selected;
        if (moves.length > 1 || moves[0].promo) { promoPick(moves, function (pr) { send({ action: 'move', from: from, to: k, promo: pr }); }); return; }
        send({ action: 'move', from: from, to: k });
        return;
      }
    }
    selected = (selected !== k && V.legal.some(function (m) { return m.from === k; })) ? k : null;
    renderBoard();
  });
  $('cg-seats').addEventListener('click', function (e) {
    var s = e.target.closest('[data-sit]'), l = e.target.closest('[data-leave]');
    if (s) send({ action: 'sit', seat: +s.dataset.sit });
    if (l) send({ action: 'leave', seat: +l.dataset.leave });
  });
  $('cg-actions').addEventListener('click', function (e) {
    var d = e.target.closest('[data-draw]'), a = e.target.closest('[data-act]');
    if (d) send({ action: 'draw', answer: d.dataset.draw });
    if (!a) return;
    var act = a.dataset.act;
    if (act === 'turn') { spin += 1; renderBoard(); return; }
    if (act === 'resign' && !confirm('Resign this game?')) return;
    if (act === 'cancel' && !confirm('Clear this table away?')) return;
    send({ action: act });
  });

  // ---------------------------------------------------------------- what's new? (every second; a tiny answer when nothing is)
  function poll() {
    if (document.hidden || busy) return setTimeout(poll, 1500);
    api('GET').then(function (d) {
      if (!d.same) { V = d; if (selected && !V.legal.some(function (m) { return m.from === selected; })) selected = null; render(); }
    }, function () {}).then(function () { setTimeout(poll, V.status === 'over' ? 8000 : 1000); });
  }
  render();
  setTimeout(poll, 1000);
  window.NevetChess = { view: function () { return V; } };
})();
