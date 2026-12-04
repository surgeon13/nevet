// Texas Hold'em (holdem.html): a player's phone (their own two cards, hold to peek; their turn's buttons) or the table
// screen in the middle (the shared cards, the pot, everyone's chips; nobody's cards until the showdown). The station
// deals and keeps the rules (holdem.py); this page asks every second whether anything changed.
(function () {
  'use strict';
  var V = window.NEVET_TABLE, root = document.getElementById('hd');
  if (!V || !root) return;
  var API = root.dataset.api, SCREEN = root.dataset.screen === '1';
  var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var SUIT = { s: '♠', h: '♥', d: '♦', c: '♣' }, busy = false, peek = false, raiseTo = null, nextTimer = null, wasTurn = false;
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  var toastTimer;
  function toast(m) { var t = $('hd-toast'); t.textContent = m; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 3500); }
  function api(method, body) {
    var q = method === 'GET' ? '?v=' + V.version + (SCREEN ? '&screen=1' : '') : (SCREEN ? '?screen=1' : '');
    return fetch(API + q, { method: method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
                            body: body ? JSON.stringify(body) : undefined })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || 'Something went wrong.'); return d; }); });
  }
  function send(body) {
    if (busy) return;
    busy = true;
    api('POST', body).then(function (d) { busy = false; if (d.gone) { location.href = '/games'; return; } V = d; raiseTo = null; render(); },
                           function (e) { busy = false; toast(e.message); });
  }

  // ---------------------------------------------------------------- pieces
  function card(c, cls) {
    if (!c) return '<span class="card blank ' + (cls || '') + '"></span>';
    if (c === 'back') return '<span class="card back ' + (cls || '') + '"></span>';
    var r = c[0] === 'T' ? '10' : c[0], red = c[1] === 'h' || c[1] === 'd';
    return '<span class="card ' + (red ? 'red ' : '') + (cls || '') + '"><b>' + r + '</b><i>' + SUIT[c[1]] + '</i></span>';
  }
  function seatOf(seat) { return V.seats.filter(function (s) { return s.seat === seat; })[0] || {}; }
  function who(seat) { var s = seatOf(seat); return s.who || ('Seat ' + (seat + 1)); }
  var portraits = {};
  function portrait(s) {
    if (!s || !s.hero || !s.appearance || !window.NevetHero || !NevetHero.supported()) return '';
    if (portraits[s.hero] === undefined) { try { portraits[s.hero] = NevetHero.snapshot(s.appearance, window.NEVET_CATALOG, 120, 140); } catch (e) { portraits[s.hero] = ''; } }
    return portraits[s.hero] ? '<img src="' + portraits[s.hero] + '" alt="">' : '';
  }
  function T() { return V.table; }
  function myTurn() { return !SCREEN && T() && T().options; }

  // ---------------------------------------------------------------- status
  function statusText() {
    if (V.status === 'waiting') {
      var n = V.seats.length;
      return n < 2 ? 'Waiting for players: ' + (2 - n) + ' more at least.' : n + ' players sitting. Start when everyone is here.';
    }
    var t = T();
    if (t.winner !== null && t.winner !== undefined) return '🏆 ' + who(t.winner) + ' wins the game!';
    if (t.street === 'showdown' && t.result) {
      return t.result.pots.map(function (p, i) {
        return (i ? 'Side pot: ' : '') + p.winners.map(who).join(' and ') + (p.winners.length > 1 ? ' share ' : ' wins ') + p.amount + (p.hand ? ' with ' + p.hand.toLowerCase() : '');
      }).join(' · ');
    }
    if (myTurn()) return 'Your turn' + (T().options.call ? ': ' + T().options.call + ' to call' : '');
    return t.turn !== null ? who(t.turn) + ' to play' : '';
  }

  // ---------------------------------------------------------------- the waiting room
  function renderWaiting() {
    var rows = [];
    for (var i = 0; i < V.max; i++) {
      var s = seatOf(i), you = V.mine.indexOf(i) >= 0;
      rows.push('<li class="hd-wseat' + (s.who ? ' taken' : '') + '"><span class="hd-pic">' + (portrait(s) || '<span class="hd-chip"></span>') + '</span><span>' +
        (s.who ? '<b>' + esc(s.who) + '</b>' + (you ? ' <small>(you)</small>' : '') : '<span class="muted">Seat ' + (i + 1) + '</span>') + '</span>' +
        (!s.who && !V.mine.length && !SCREEN ? '<button type="button" class="btn btn-primary btn-small" data-sit="' + i + '">Sit here</button>' : '') +
        (you && !SCREEN ? '<button type="button" class="btn btn-ghost btn-small" data-leave="' + i + '">Leave</button>' : '') + '</li>');
    }
    var can = V.seats.length >= 2 && (V.mine.length || V.creator);
    return '<ul class="hd-wait">' + rows.join('') + '</ul>' +
      '<div class="hd-actions">' + (can ? '<button type="button" class="btn btn-primary" data-do="start">Deal the first hand</button>' : '') +
      (V.creator ? '<button type="button" class="btn btn-ghost" data-do="cancel">Clear the table away</button>' : '') + '</div>';
  }

  // ---------------------------------------------------------------- the table (both views)
  function board(t, big) {
    var cards = [];
    for (var i = 0; i < 5; i++) cards.push(card(t.board[i], big ? 'big' : ''));
    return '<div class="hd-board' + (big ? ' big' : '') + '">' + cards.join('') + '</div>';
  }
  function playerRow(p, t) {
    var s = seatOf(p.seat), turn = t.turn === p.seat, shown = t.shown && t.shown[String(p.seat)];
    var tag = p.out ? 'out' : p.folded ? 'folded' : p.allin ? 'all in' : (p.last || '');
    var won = t.result && t.street === 'showdown' && t.result.pots.some(function (q) { return q.winners.indexOf(p.seat) >= 0; });
    return '<li class="hd-p' + (turn ? ' turn' : '') + (p.folded || p.out ? ' is-out' : '') + (won ? ' won' : '') + '">' +
      '<span class="hd-pic">' + (portrait(s) || '<span class="hd-chip"></span>') + '</span>' +
      '<span class="hd-pname"><b>' + esc(who(p.seat)) + (V.mine.indexOf(p.seat) >= 0 && !SCREEN ? ' <small>(you)</small>' : '') + '</b>' +
      '<small>' + p.chips + ' chips' + (tag ? ' · ' + esc(tag) : '') + '</small></span>' +
      (t.dealer === p.seat ? '<span class="hd-btn" title="The button: deals this hand">D</span>' : p.sb ? '<span class="hd-blind">SB</span>' : p.bb ? '<span class="hd-blind">BB</span>' : '') +
      (p.bet ? '<span class="hd-bet">' + p.bet + '</span>' : '') +
      '<span class="hd-pcards">' + (shown ? card(shown.hand[0], 'sm') + card(shown.hand[1], 'sm') : (p.cards && !p.folded ? card('back', 'sm') + card('back', 'sm') : '')) + '</span>' +
      (shown && shown.name ? '<small class="hd-shown">' + esc(shown.name) + '</small>' : '') + '</li>';
  }
  function renderScreen() {
    var t = T();
    return '<div class="hd-felt">' + board(t, true) +
      '<p class="hd-pot">Pot <b>' + t.pot + '</b>' + (t.bet ? ' · bet ' + t.bet : '') + ' · blinds ' + t.blinds[0] + '/' + t.blinds[1] + ' · hand ' + t.hand_no + '</p>' +
      '<ul class="hd-players">' + t.players.map(function (p) { return playerRow(p, t); }).join('') + '</ul></div>' +
      '<div class="hd-actions">' + (t.street === 'showdown' && t.winner === null && (V.mine.length || V.creator) ? '<button type="button" class="btn btn-primary" data-do="next">Deal the next hand <span id="hd-count"></span></button>' : '') +
      waitButton(t) + '</div>' +
      '<ol class="hd-log">' + t.log.slice().reverse().map(function (l) { return '<li>' + (l.seat !== null ? '<b>' + esc(who(l.seat)) + '</b> ' : '') + esc(l.text).replace(/#(\d+)/g, function (m, n) { return who(+n); }) + '</li>'; }).join('') + '</ol>';
  }
  function waitButton(t) {
    if (!V.creator || t.turn === null) return '';
    var waited = (Date.now() - new Date(t.at).getTime()) / 1000;
    return waited > V.wait_s ? '<button type="button" class="btn btn-ghost" data-do="fold_for">Fold for ' + esc(who(t.turn)) + ' (away)</button>' : '';
  }
  function renderHand() {
    var t = T(), me = t.players.filter(function (p) { return V.mine.indexOf(p.seat) >= 0; })[0];
    var o = t.options, html = '';
    html += board(t, false) + '<p class="hd-pot">Pot <b>' + t.pot + '</b> · blinds ' + t.blinds[0] + '/' + t.blinds[1] + '</p>';
    if (me) {
      var show = peek || t.street === 'showdown', has = t.hand && t.hand.length;
      html += '<div class="hd-me' + (o ? ' turn' : '') + '">' +
        '<div class="hd-hand' + (show ? ' peek' : '') + '" id="hd-hand" title="Hold to see your cards">' +
        (has ? '<span class="faces">' + card(t.hand[0], 'huge') + card(t.hand[1], 'huge') + '</span><span class="backs">' + card('back', 'huge') + card('back', 'huge') + '</span>' : '') + '</div>' +
        '<p class="hd-peek' + (show ? ' peek' : '') + '">' + (me.folded || me.out ? (me.out ? 'You’re out of chips.' : 'You folded this hand.') :
          '<span class="faces">' + esc(t.hint || '') + '</span><span class="backs">Hold the cards to see them</span>') + '</p>' +
        '<p class="hd-mychips"><b>' + me.chips + '</b> chips' + (me.bet ? ' · ' + me.bet + ' in this round' : '') + '</p></div>';
    }
    if (o) {
      var min = o.min_to, max = o.max_to, val = Math.max(min, Math.min(max, raiseTo || min));
      var half = Math.max(min, Math.min(max, o.bet + Math.round(o.pot / 2))), full = Math.max(min, Math.min(max, o.bet + o.pot));
      html += '<div class="hd-turn">' +
        '<div class="hd-main-acts"><button type="button" class="hd-act fold" data-do="fold">Fold</button>' +
        (o.check ? '<button type="button" class="hd-act check" data-do="check">Check</button>' : '<button type="button" class="hd-act call" data-do="call">Call ' + o.call + '</button>') + '</div>' +
        (o.can_raise ? '<div class="hd-raise"><div class="hd-quick">' +
          (min < max ? '<button type="button" data-to="' + min + '">Min ' + min + '</button>' : '') +
          (half > min && half < max ? '<button type="button" data-to="' + half + '">½ pot ' + half + '</button>' : '') +
          (full > half && full < max ? '<button type="button" data-to="' + full + '">Pot ' + full + '</button>' : '') +
          '<button type="button" data-to="' + max + '">All in ' + max + '</button></div>' +
          (min < max ? '<input type="range" id="hd-range" min="' + min + '" max="' + max + '" step="' + Math.max(1, t.blinds[0]) + '" value="' + val + '" aria-label="Raise to">' : '') +
          '<button type="button" class="hd-act raise" data-do="raise" data-amount="' + val + '" id="hd-raise-btn">' + (o.bet ? 'Raise to ' : 'Bet ') + val + '</button></div>' : '') +
        '</div>';
    }
    html += '<ul class="hd-players compact">' + t.players.map(function (p) { return playerRow(p, t); }).join('') + '</ul>';
    html += '<div class="hd-actions">' + (t.street === 'showdown' && t.winner === null ? '<button type="button" class="btn btn-primary" data-do="next">Deal the next hand</button>' : '') +
      waitButton(t) + (me && !me.out && V.status === 'playing' ? '<button type="button" class="btn btn-ghost btn-small" data-do="leave">Leave the game</button>' : '') +
      (V.status === 'over' ? '<a class="btn btn-primary" href="/games">New game</a>' : '') + '</div>';
    return html;
  }
  function render() {
    $('hd-status').textContent = statusText();
    $('hd-status').className = 'hd-status' + (myTurn() ? ' is-mine' : '') + (V.status === 'over' ? ' is-over' : '');
    $('hd-body').innerHTML = V.status === 'waiting' ? renderWaiting() : SCREEN ? renderScreen() : renderHand();
    $('hd-join').hidden = V.status !== 'waiting';
    var mt = !!myTurn();
    if (mt && !wasTurn && navigator.vibrate) navigator.vibrate([40, 60, 40]);
    wasTurn = mt;
    autoNext();
  }
  function autoNext() {                               // the table screen deals the next hand by itself after a little while
    clearInterval(nextTimer);
    var t = T();
    if (!SCREEN || !t || t.street !== 'showdown' || t.winner !== null || !(V.mine.length || V.creator)) return;
    var left = 12, hand = t.hand_no;
    nextTimer = setInterval(function () {
      left -= 1;
      var c = $('hd-count'); if (c) c.textContent = '(' + left + ')';
      if (left <= 0) { clearInterval(nextTimer); if (T() && T().hand_no === hand && T().street === 'showdown') send({ action: 'next' }); }
    }, 1000);
  }

  // ---------------------------------------------------------------- taps
  root.addEventListener('click', function (e) {
    var b = e.target.closest('[data-do],[data-sit],[data-leave],[data-to]');
    if (!b) return;
    if (b.dataset.sit) return send({ action: 'sit', seat: +b.dataset.sit });
    if (b.dataset.leave) return send({ action: 'leave', seat: +b.dataset.leave });
    if (b.dataset.to) { raiseTo = +b.dataset.to; render(); return; }
    var d = b.dataset.do;
    if (d === 'cancel' && !confirm('Clear this table away?')) return;
    if (d === 'leave' && !confirm('Leave the game? Your chips go.')) return;
    if (d === 'allin' && !confirm('All in?')) return;
    send({ action: d, amount: b.dataset.amount ? +b.dataset.amount : undefined });
  });
  root.addEventListener('input', function (e) {
    if (e.target.id !== 'hd-range') return;
    raiseTo = +e.target.value;
    var btn = $('hd-raise-btn');
    if (btn) { btn.dataset.amount = raiseTo; btn.textContent = (T().options.bet ? 'Raise to ' : 'Bet ') + raiseTo; }
  });
  function setPeek(on) {                              // (no redrawing while a finger is on the cards)
    if (peek === on) return;
    peek = on;
    var show = on || (T() && T().street === 'showdown'), h = $('hd-hand'), p = root.querySelector('.hd-peek');
    if (h) h.classList.toggle('peek', show);
    if (p) p.classList.toggle('peek', show);
  }
  root.addEventListener('pointerdown', function (e) { if (e.target.closest('#hd-hand')) { e.preventDefault(); setPeek(true); } });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (ev) { root.addEventListener(ev, function () { setPeek(false); }); });
  root.addEventListener('contextmenu', function (e) { if (e.target.closest('#hd-hand')) e.preventDefault(); });

  function poll() {
    if (document.hidden || busy || peek) return setTimeout(poll, 1200);
    api('GET').then(function (d) { if (!d.same) { V = d; render(); } }, function () {})
      .then(function () { setTimeout(poll, V.status === 'over' ? 8000 : 1000); });
  }
  render();
  setTimeout(poll, 1000);
  window.NevetHoldem = { view: function () { return V; }, peek: setPeek };
})();
