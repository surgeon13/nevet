// Plots & Sprouts (plots.html): the board, the walk, what you may do, trades. The station rolls the dice, keeps the rules
// and plays for the computer (plots.py); this page asks every second whether anything changed.
(function () {
  'use strict';
  var V = window.NEVET_TABLE, B = window.NEVET_BOARD, SQ = B && B.squares, root = document.getElementById('ps');
  if (!V || !SQ || !root) return;
  var API = root.dataset.api, CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var COLORS = ['#c62828', '#1565c0', '#ef6c00', '#6a1b9a', '#00796b', '#5d4037'];
  var busy = false, wasTurn = false, got = Date.now(), shownAt = [], lastRoll = null, open = null, bid = null, deal = null;
  var CALM = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  var toastTimer;
  function toast(m) { var t = $('ps-toast'); t.textContent = m; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 3500); }
  function api(method, body) {
    return fetch(API + (method === 'GET' ? '?v=' + V.version : ''), { method: method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF }, body: body ? JSON.stringify(body) : undefined })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || 'Something went wrong.'); return d; }); });
  }
  function take(d) { if (d.version < V.version) return; V = d; got = Date.now(); render(); }
  function send(body) {
    if (busy) return;
    busy = true;
    api('POST', body).then(function (d) { busy = false; bid = null; if (d.gone) location.href = '/games'; else if (d.go) location.href = d.go; else take(d); },
                           function (e) { busy = false; toast(e.message); });
  }

  // ---------------------------------------------------------------- pieces
  function T() { return V.table; }
  function O() { return (T() && T().options) || null; }
  function can(a) { return !!O() && O().can.indexOf(a) >= 0; }
  function seatOf(seat) { return V.seats.filter(function (s) { return s.seat === seat; })[0] || {}; }
  function isMe(seat) { return V.mine.indexOf(seat) >= 0; }
  function name(seat) { return seatOf(seat).who || 'Seat ' + (seat + 1); }
  function who(i) { var s = T().players[i].seat; return isMe(s) ? 'You' : name(s); }
  function meIndex() { for (var i = 0; i < T().players.length; i++) if (isMe(T().players[i].seat)) return i; return -1; }
  function seeds(n) { return '<span aria-hidden="true">🌰</span> ' + String(n).replace(/\B(?=(\d{3})+$)/g, ','); }
  var portraits = {};
  function portrait(s) {
    if (s.emoji) return '<span style="font-size:24px" aria-hidden="true">' + s.emoji + '</span>';
    if (!s.hero || !s.appearance || !window.NevetHero || !NevetHero.supported()) return '<span aria-hidden="true">🌱</span>';
    if (portraits[s.hero] === undefined) { try { portraits[s.hero] = NevetHero.snapshot(s.appearance, window.NEVET_CATALOG, 120, 140); } catch (e) { portraits[s.hero] = ''; } }
    return portraits[s.hero] ? '<img src="' + portraits[s.hero] + '" alt="">' : '<span aria-hidden="true">🌱</span>';
  }
  function color(k) { return SQ[k].group ? B.groups[SQ[k].group] : '#9aa5a0'; }
  function sprouts(n) { return n === 5 ? '🌳' : new Array(n + 1).join('●'); }
  function cell(k) {                                  // the gate is bottom right; the walk goes left, up, right, down
    return k <= 8 ? [9, 9 - k] : k <= 16 ? [17 - k, 1] : k <= 24 ? [1, k - 15] : [k - 23, 9];
  }
  function chip(k, on, press) {
    var o = T().plots[k] || {}, s = SQ[k];
    return '<button type="button" class="ps-chip' + (o.lent ? ' lent' : '') + (on ? ' can' : '') + '" style="border-color:' + color(k) + '" ' + (press === undefined ? 'data-sq="' + k + '"' : 'data-pick="' + k + '" aria-pressed="' + press + '"') +
      ' title="' + esc(s.name) + '" aria-label="' + esc(s.name + (o.lent ? ', lent out' : '') + (o.lvl ? ', ' + o.lvl + (o.lvl > 1 ? ' sprouts' : ' sprout') : '')) + '">' + s.emoji + (o.lvl ? '<sub>' + (o.lvl === 5 ? '🌳' : o.lvl) + '</sub>' : '') + '</button>';
  }

  // ---------------------------------------------------------------- the board
  function buildBoard() {
    $('ps-board').innerHTML = SQ.map(function (s, k) {
      var c = cell(k);
      return '<button type="button" class="ps-sq' + (k % 8 === 0 ? ' corner' : s.kind !== 'plot' ? ' plain' : '') + (s.kind === 'mud' ? ' mud' : '') + '" data-sq="' + k + '" style="grid-area:' + c[0] + '/' + c[1] + '" aria-label="' + esc(s.name) + '">' +
        (s.group ? '<span class="ps-band" style="background:' + color(k) + '"></span>' : '') + '<span class="em" aria-hidden="true">' + s.emoji + '</span><span class="nm">' + esc(k % 8 ? s.name : '') + '</span><span class="ps-own"></span></button>';
    }).join('') + '<div class="ps-mid" id="ps-mid"></div>' + T().players.map(function (p, i) {
      var s = seatOf(p.seat);
      return '<span class="ps-tok" data-tok="' + i + '" style="background:' + COLORS[i] + '" aria-hidden="true">' + esc(s.emoji || (s.who || '?').charAt(0)) + '</span>';
    }).join('');
    $('ps-board').hidden = false;
    T().players.forEach(function (p, i) { shownAt[i] = p.at; });
  }
  function place() {
    var here = {};
    T().players.forEach(function (p, i) { if (!p.out) (here[shownAt[i]] = here[shownAt[i]] || []).push(i); });
    T().players.forEach(function (p, i) {
      var el = root.querySelector('[data-tok="' + i + '"]'), sq = root.querySelector('.ps-board [data-sq="' + shownAt[i] + '"]');
      el.hidden = p.out; el.style.display = p.out ? 'none' : '';
      if (p.out) return;
      var g = here[shownAt[i]], n = g.length, a = g.indexOf(i) / n * Math.PI * 2 - Math.PI / 2, r = n > 1 ? sq.offsetWidth * 0.24 : 0;
      el.style.left = sq.offsetLeft + sq.offsetWidth / 2 + Math.cos(a) * r + 'px';
      el.style.top = sq.offsetTop + sq.offsetHeight * 0.6 + Math.sin(a) * r + 'px';
      el.classList.toggle('on', i === T().turn && !T().over);
    });
  }
  var walking = null;
  function walk() {                                   // square by square, the way they came
    clearTimeout(walking);
    var more = false;
    T().players.forEach(function (p, i) {
      if (shownAt[i] === p.at) return;
      var d = (p.at - shownAt[i] + SQ.length) % SQ.length;
      if (CALM || d > 14) shownAt[i] = p.at; else { shownAt[i] = (shownAt[i] + 1) % SQ.length; more = true; }
    });
    place();
    if (more) walking = setTimeout(walk, 170);
  }
  function die(n, fresh) {
    var on = { 1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8] }[n], h = '';
    for (var k = 0; k < 9; k++) h += on.indexOf(k) >= 0 ? '<i></i>' : '<span></span>';
    return '<span class="ps-die' + (fresh ? ' new' : '') + '">' + h + '</span>';
  }
  function line(l) { return (l.seat !== null ? '<b>' + esc(name(l.seat)) + '</b> ' : '') + esc(l.text).replace(/#(\d+)/g, function (m, n) { return esc(name(+n)); }); }
  function board() {
    var t = T(), cur = t.players[t.turn];
    if (!$('ps-mid')) buildBoard();
    SQ.forEach(function (s, k) {
      var el = root.querySelector('.ps-board [data-sq="' + k + '"]'), o = t.plots[k];
      el.classList.toggle('lent', !!(o && o.lent));
      el.classList.toggle('here', !t.over && k === (t.auction ? t.auction.plot : cur.at));
      el.querySelector('.ps-own').style.background = o ? COLORS[o.by] : 'none';
      var b = el.querySelector('.ps-band'); if (b) b.textContent = o ? sprouts(o.lvl) : '';
    });
    var roll = t.rolled ? t.rolled.n : null, dice = t.rolled && t.rolled.dice, fresh = roll !== null && roll !== lastRoll;
    lastRoll = roll;
    var last = t.log[t.log.length - 1], news = t.card && t.steps - t.card.n < 4;
    $('ps-mid').innerHTML = '<h3>Plots &amp; Sprouts</h3><span class="round">Round ' + t.round + (t.rounds ? ' of ' + t.rounds : '') + '</span>' +
      (dice ? '<div class="ps-dice" role="img" aria-label="Dice: ' + dice[0] + ' and ' + dice[1] + '">' + die(dice[0], fresh) + die(dice[1], fresh) + '</div>' : '') +
      (news ? '<div class="ps-news">🦄 ' + esc(t.card.text) + '</div>' : '') + (last && !(news && /^reads the news/.test(last.text)) ? '<div class="ps-last"><span>' + line(last) + '</span></div>' : '');
    walk();
  }

  // ---------------------------------------------------------------- what's going on, and what you can do
  function statusText() {
    if (V.status === 'waiting') return V.seats.length < 2 ? 'Waiting for friends, or start against the computer.' : V.seats.length + ' players sitting. Start when everyone is here.';
    var t = T(), mine = O() && O().turn, me = meIndex(), at = SQ[t.players[t.turn].at];
    if (t.over) return '🏆 ' + (isMe(t.winner) ? 'You win the game!' : name(t.winner) + ' wins the game!');
    if (t.trade) return t.trade.to === me ? '🤝 ' + who(t.trade.by) + ' offers you a trade' : '🤝 ' + who(t.trade.to) + (t.trade.to === me ? ' think' : ' thinks') + ' about a trade';
    if (t.auction) return '🔔 Auction: ' + SQ[t.auction.plot].name + (mine ? '. Your bid?' : '. ' + who(t.auction.turn) + ' to bid');
    if (!mine) return who(t.turn) + (t.phase === 'buy' ? ' looks at ' + at.name : t.phase === 'debt' ? ' needs seeds' : ' to play');
    return { roll: t.players[me].mud ? '🐖 You’re in the mud' : t.dice ? '🎲 A double! Roll again' : '🎲 Your turn', buy: at.emoji + ' ' + at.name + ' is free. Buy it?',
             debt: '💸 You owe ' + (t.debt || {}).amount + ' and have ' + t.players[me].cash, act: 'Your turn: anything else?' }[t.phase] || '';
  }
  function btn(a, label, cls, extra) { return '<button type="button" class="hd-act ' + (cls || 'check') + '" data-do="' + a + '"' + (extra || '') + '>' + label + '</button>'; }
  function plotNames(l) { return l.map(function (k) { return SQ[k].emoji + ' ' + esc(SQ[k].name) + (T().plots[k] && T().plots[k].lent ? ' (lent out)' : ''); }).join(', '); }
  function side(plots, cash) { return [plots.length ? plotNames(plots) : '', cash ? seeds(cash) : ''].filter(Boolean).join(' + ') || 'nothing'; }
  function acts() {
    var t = T(), h = '', me = t.players[meIndex()];
    if (!O() || t.over) return '';
    if (t.trade && (can('accept') || can('withdraw'))) {
      var mine = can('withdraw');
      h += '<div class="ps-deal"><p>You get: <b>' + (mine ? side(t.trade.get, t.trade.ask) : side(t.trade.give, t.trade.pay)) + '</b></p><p>You give: <b>' + (mine ? side(t.trade.give, t.trade.pay) : side(t.trade.get, t.trade.ask)) + '</b></p></div>';
      return h + (mine ? btn('withdraw', 'Take it back', 'second') : btn('accept', 'Agree') + btn('decline', 'No, thanks', 'second'));
    }
    if (can('pass')) {
      var min = t.auction.bid + 10 <= me.cash ? t.auction.bid + 10 : me.cash, ups = [min, t.auction.bid + 50, t.auction.bid + 100].filter(function (x, i, a) { return x <= me.cash && a.indexOf(x) === i; });
      return '<p class="note">' + (t.auction.by === null ? 'No bids yet' : who(t.auction.by) + (who(t.auction.by) === 'You' ? ' have' : ' has') + ' the highest bid: ' + t.auction.bid) + '. Its price is ' + SQ[t.auction.plot].price + '; you have ' + me.cash + '.</p>' +
        (can('bid') ? ups.map(function (x) { return btn('bid', 'Bid ' + x, 'check', ' data-amount="' + x + '"'); }).join('') : '') + btn('pass', 'Pass', 'second');
    }
    if (can('buy')) h += btn('buy', 'Buy for ' + SQ[me.at].price);
    if (can('auction')) h += (can('buy') ? '' : '<p class="note">It costs ' + SQ[me.at].price + ' and you have ' + me.cash + '. Sell sprouts or lend a plot out to buy it.</p>') + btn('auction', 'Leave it to the auction', 'second');
    if (can('roll')) h += btn('roll', me.mud ? '🎲 Roll for a double' : '🎲 Roll');
    if (can('fee')) h += btn('fee', 'Pay ' + B.fee, 'second');
    if (can('boots')) h += btn('boots', '🥾 Use the boots', 'second');
    if (can('settle')) h += btn('settle', 'Pay ' + t.debt.amount);
    if (t.phase === 'debt' && can('giveup')) h += (can('settle') ? '' : '<p class="note">' + (me.cash + t.raise >= t.debt.amount ? 'Tap your plots below to sell sprouts or lend them out, or trade.' : 'Even selling everything isn’t enough. A trade may still save you.') + '</p>') + btn('giveup', 'Give up', 'dk-act-take');
    if (can('end')) h += btn('end', 'End turn ›');
    if (can('trade')) h += btn('trade', '🤝 Trade', 'second');
    return h;
  }
  function players() {
    var t = T(), o = O();
    return '<ul class="ps-players">' + t.players.map(function (p, i) {
      var own = Object.keys(t.plots).filter(function (k) { return t.plots[k].by === i; }).map(Number).sort(function (a, b) { return a - b; });
      return '<li class="ps-p' + (t.waiting.indexOf(p.seat) >= 0 ? ' on' : '') + (p.out ? ' gone' : '') + '"><span class="ps-dot" style="background:' + COLORS[i] + '"></span><span class="hd-pic">' + portrait(seatOf(p.seat)) + '</span>' +
        '<span><b>' + esc(name(p.seat)) + (isMe(p.seat) ? ' <small>(you)</small>' : '') + '</b><small>' + (p.out ? 'out' : [p.left ? 'left, 🤖 plays' : '', p.mud ? '🐖 in the mud' : '', p.boots ? '🥾 ' + p.boots : '', 'worth ' + p.worth].filter(Boolean).join(' · ')) + '</small></span>' +
        '<span class="ps-cash">' + (p.out ? '' : seeds(p.cash)) + '</span>' +
        (own.length ? '<span class="ps-chips">' + own.map(function (k) { return chip(k, isMe(p.seat) && o && o.plots[k] && (t.phase === 'debt' || o.plots[k].indexOf('grow') >= 0)); }).join('') + '</span>' : '') + '</li>';
    }).join('') + '</ul>';
  }
  function waiting() {
    var rows = [], sat = V.mine.length, free = V.max - V.seats.length;
    for (var i = 0; i < V.max; i++) {
      var s = seatOf(i);
      if (!s.who && i > V.seats.length + 1) continue;
      rows.push('<li class="hd-wseat"><span class="hd-pic">' + (s.who ? portrait(s) : '') + '</span><span>' + (s.who ? '<b>' + esc(s.who) + '</b>' + (isMe(i) ? ' <small>(you)</small>' : '') : '<span class="muted">Free seat</span>') + '</span>' +
        (!s.who && !sat ? '<button type="button" class="btn btn-primary btn-small" data-sit="' + i + '">Sit here</button>' : '') +
        (isMe(i) && !V.creator ? '<button type="button" class="btn btn-ghost btn-small" data-leave="' + i + '">Leave</button>' : '') + '</li>');
    }
    return '<ul class="hd-wait">' + rows.join('') + '</ul>' + (sat ? '<div class="dk-bots">🤖 Computer players ' +
      '<button type="button" class="btn btn-ghost" data-bots="' + (V.bots - 1) + '"' + (V.bots ? '' : ' disabled') + ' aria-label="One fewer">−</button><b>' + V.bots + '</b>' +
      '<button type="button" class="btn btn-ghost" data-bots="' + (V.bots + 1) + '"' + (V.bots < free ? '' : ' disabled') + ' aria-label="One more">+</button></div>' +
      '<div class="hd-actions"><button type="button" class="btn btn-primary" data-do="start">' + (V.seats.length + V.bots < 2 ? 'Play against the computer' : 'Start the game') + '</button>' : '<div class="hd-actions">') +
      (V.creator ? '<button type="button" class="btn btn-ghost" data-do="cancel">Clear the table away</button>' : '') + '</div>';
  }
  function ending() {
    var t = T(), ps = t.players.slice().sort(function (a, b) { return (b.seat === t.winner) - (a.seat === t.winner) || b.worth - a.worth; });
    return '<div class="dk-end"><div class="big" aria-hidden="true">🏆</div><h3>' + esc(isMe(t.winner) ? 'The farm is yours!' : name(t.winner) + ' has the best farm') + '</h3><ol>' +
      ps.map(function (p, i) { return '<li>' + (i + 1) + '. ' + esc(name(p.seat)) + ': ' + (p.out ? 'out' : seeds(p.worth)) + '</li>'; }).join('') + '</ol>' +
      (V.mine.length ? '<button type="button" class="btn btn-primary" data-do="again">Play again</button>' : t.next ? '<a class="btn btn-primary" href="/games/' + t.next + '">To the next game</a>' : '') + '</div>';
  }

  // ---------------------------------------------------------------- a square, and a trade
  function sheet(html) { var d = $('ps-sheet'); d.innerHTML = html; if (!d.open) d.showModal(); }
  function closeSheet() { open = null; deal = null; if ($('ps-sheet').open) $('ps-sheet').close(); }
  function square(k) {
    var t = T(), s = SQ[k], o = t.plots[k], doing = (O() && O().plots[k]) || [], rows = [], h;
    open = k;
    h = '<h3 style="' + (s.group ? 'background:' + color(k) + ';color:' + (['mint', 'sun', 'carrot', 'pond'].indexOf(s.group) >= 0 ? '#17230f' : '#fff') : '') + '">' + s.emoji + ' ' + esc(s.name) + '</h3>';
    if (s.price) {
      h += '<p>' + (o ? 'Belongs to <b>' + esc(who(o.by) === 'You' ? 'you' : who(o.by)) + '</b>' + (o.lent ? ', <b>lent out</b>: no rent' : '') : 'Free. Price <b>' + s.price + '</b>') + '</p>';
      if (s.kind === 'plot') {
        rows = ['Rent', 'With 1 sprout', '2 sprouts', '3 sprouts', '4 sprouts', 'A big tree 🌳'].map(function (l, i) { return [l, s.rents[i], o && !o.lent && o.lvl === i]; });
        rows.splice(1, 0, ['The whole colour', s.rents[0] * 2, false]);
        if (o && !o.lent && o.lvl === 0 && t.rents[k] === s.rents[0] * 2) { rows[0][2] = false; rows[1][2] = true; }
        rows.push(['A sprout costs', s.grow, false]);
      } else if (s.kind === 'path') rows = [1, 2, 3, 4].map(function (n) { return [n + ' path' + (n > 1 ? 's' : ''), 25 * Math.pow(2, n - 1), o && t.rents[k] === 25 * Math.pow(2, n - 1)]; });
      else rows = [['With one spring', '4 × the dice', false], ['With both', '10 × the dice', false]];
      rows.push(['Lent out, it brings', Math.floor(s.price / 2), false]);
      h += '<table>' + rows.map(function (r) { return '<tr' + (r[2] ? ' class="now"' : '') + '><td>' + r[0] + '</td><td>' + r[1] + '</td></tr>'; }).join('') + '</table>';
    } else h += '<p>' + { gate: 'Passing or landing here brings ' + B.gate + ' seeds.', card: 'News from the farm: good or bad luck.', tax: 'Pay ' + s.pay + '.', mud: 'Just looking, unless you’re stuck in it.',
                          rest: 'A quiet square. Nothing happens.', splash: 'Straight into the mud pit.' }[s.kind] + '</p>';
    var half = Math.floor(s.price / 2), back = half + Math.floor(half / 10);
    h += '<div class="row">' + (doing.indexOf('grow') >= 0 ? '<button type="button" class="btn btn-primary" data-plot="grow">' + (o.lvl === 4 ? '🌳 Grow a big tree' : '🌱 Grow a sprout') + ' (−' + s.grow + ')</button>' : '') +
      (doing.indexOf('back') >= 0 ? '<button type="button" class="btn btn-primary" data-plot="back">Take it back (−' + back + ')</button>' : '') +
      (doing.indexOf('cut') >= 0 ? '<button type="button" class="btn btn-ghost" data-plot="cut">Sell a sprout (+' + s.grow / 2 + ')</button>' : '') +
      (doing.indexOf('lend') >= 0 ? '<button type="button" class="btn btn-ghost" data-plot="lend">Lend it out (+' + half + ')</button>' : '') + '<button type="button" class="btn btn-ghost" data-close="1">Close</button></div>';
    sheet(h);
  }
  function trade() {
    var t = T(), me = meIndex(), others = t.players.map(function (p, i) { return i; }).filter(function (i) { return i !== me && !t.players[i].out; });
    if (!deal) deal = { to: others[0], give: [], get: [], pay: 0, ask: 0 };
    function plots(i, list, key) {
      var own = t.bare.filter(function (k) { return t.plots[k].by === i; }).sort(function (a, b) { return a - b; });
      return own.length ? '<div class="ps-chips" data-side="' + key + '">' + own.map(function (k) { return chip(k, false, list.indexOf(k) >= 0); }).join('') + '</div>' : '<p class="muted">No plots to trade.</p>';
    }
    sheet('<h3>🤝 Trade</h3><div class="ps-chips">' + others.map(function (i) { return '<button type="button" class="btn ' + (i === deal.to ? 'btn-primary' : 'btn-ghost') + ' btn-small" data-to="' + i + '">' + esc(who(i)) + '</button>'; }).join('') + '</div>' +
      '<h4>You give</h4>' + plots(me, deal.give, 'give') + '<p><label>🌰 Seeds <input type="number" inputmode="numeric" min="0" max="' + t.players[me].cash + '" step="10" id="ps-pay" value="' + deal.pay + '"></label></p>' +
      '<h4>You get from ' + esc(who(deal.to)) + '</h4>' + plots(deal.to, deal.get, 'get') + '<p><label>🌰 Seeds <input type="number" inputmode="numeric" min="0" max="' + t.players[deal.to].cash + '" step="10" id="ps-ask" value="' + deal.ask + '"></label></p>' +
      '<p class="muted">' + (deal.give.length || deal.get.length ? plotNames(deal.give.concat(deal.get)) : 'Tap plots to choose them. A colour with sprouts on it can’t be traded.') + '</p>' +
      '<div class="row"><button type="button" class="btn btn-primary" data-offer="1">Make the offer</button><button type="button" class="btn btn-ghost" data-close="1">Close</button></div>');
  }

  // ---------------------------------------------------------------- drawing it all
  function render() {
    var t = T(), mine = O() && O().turn;
    $('ps-status').textContent = statusText();
    $('ps-status').className = 'hd-status' + (mine ? ' is-mine' : '') + (V.status === 'over' ? ' is-over' : '');
    $('ps-join').hidden = V.status !== 'waiting';
    $('ps-wait').innerHTML = V.status === 'waiting' ? waiting() : '';
    if (V.status === 'waiting') return;
    board();
    var focus = document.activeElement && root.contains(document.activeElement) && document.activeElement.dataset.do;
    $('ps-acts').innerHTML = acts();
    if (focus) { var f = $('ps-acts').querySelector('[data-do="' + focus + '"]') || $('ps-acts').querySelector('button'); if (f) f.focus(); }
    $('ps-body').innerHTML = (t.over ? ending() : '') + players() + '<div class="hd-actions"><button type="button" class="btn btn-ghost btn-small" id="ps-away" data-do="play_for" hidden></button>' +
      (O() && !t.over && !t.players[meIndex()].out ? '<button type="button" class="btn btn-ghost btn-small" data-do="leave">Leave the game</button>' : '') + '</div>' +
      '<ol class="hd-log">' + t.log.slice().reverse().map(function (l) { return '<li>' + line(l) + '</li>'; }).join('') + '</ol>';
    if (open !== null && $('ps-sheet').open) square(open);
    if (deal && !can('trade')) closeSheet();
    if (mine && !wasTurn && navigator.vibrate) navigator.vibrate([40, 60, 40]);
    wasTurn = !!mine;
    away();
  }
  function away() {                                   // someone hasn't moved for a while: the computer can, for them
    var t = T(), b = $('ps-away');
    if (!b || !O() || V.status !== 'playing') return;
    var w = t.players.filter(function (p) { return t.waiting.indexOf(p.seat) >= 0 && !isMe(p.seat) && p.bot === null; });
    b.hidden = !w.length || t.ago + (Date.now() - got) / 1000 < V.wait_s;
    if (w.length) b.textContent = '🤖 Play for ' + name(w[0].seat) + ' (away)';
  }

  // ---------------------------------------------------------------- taps
  root.addEventListener('click', function (e) {
    if (e.target === $('ps-sheet')) return closeSheet();
    var b = e.target.closest('button');
    if (!b) return;
    var d = b.dataset;
    if (d.close) return closeSheet();
    if (d.sq) return square(+d.sq);
    if (d.plot) return send({ action: d.plot, plot: open });
    if (d.sit) return send({ action: 'sit', seat: +d.sit });
    if (d.leave) return send({ action: 'leave', seat: +d.leave });
    if (d.bots) return send({ action: 'bots', n: +d.bots });
    if (d.to) { deal = { to: +d.to, give: deal.give, get: [], pay: deal.pay, ask: 0 }; return trade(); }
    if (d.pick) {
      var list = deal[b.closest('[data-side]').dataset.side], at = list.indexOf(+d.pick);
      if (at >= 0) list.splice(at, 1); else list.push(+d.pick);
      return trade();
    }
    if (d.offer) { var m = deal; closeSheet(); return send({ action: 'trade', to: T().players[m.to].seat, give: m.give, get: m.get, pay: m.pay, ask: m.ask }); }
    if (!d.do) return;
    if (d.do === 'trade') { open = null; return trade(); }
    if (d.do === 'cancel' && !confirm('Clear this table away?')) return;
    if (d.do === 'giveup' && !confirm('Give up? You’re out of the game and lose everything.')) return;
    if (d.do === 'leave' && !confirm('Leave the game? It counts as a loss, and the computer plays on for you. (To stop for now, just close the page: the game waits for you.)')) return;
    send({ action: d.do, amount: d.amount ? +d.amount : undefined });
  });
  root.addEventListener('input', function (e) {
    if (e.target.id === 'ps-pay' && deal) deal.pay = Math.max(0, Math.floor(+e.target.value || 0));
    if (e.target.id === 'ps-ask' && deal) deal.ask = Math.max(0, Math.floor(+e.target.value || 0));
  });
  $('ps-sheet').addEventListener('close', function () { open = null; deal = null; });
  $('ps-help-btn').addEventListener('click', function () { var h = $('ps-help'); h.hidden = !h.hidden; this.setAttribute('aria-expanded', String(!h.hidden)); });
  addEventListener('resize', function () { if ($('ps-mid')) place(); });

  function poll() {
    if (document.hidden || busy) return setTimeout(poll, 700);
    api('GET').then(function (d) { if (!d.same && !busy) take(d); else away(); }, function () {})
      .then(function () { setTimeout(poll, V.status === 'over' ? 5000 : 900); });
  }
  render();
  setTimeout(poll, 900);
  window.NevetPlots = { view: function () { return V; } };
})();
