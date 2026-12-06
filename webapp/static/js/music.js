/* music.js - Nevet Music (music.html): add Bandcamp / SoundCloud / Mixcloud links, listen on this phone, the party
 * queue, and the party speaker (the device on the speakers plays the queue and moves on when something ends).
 *
 * Players are the services' own (an iframe each, at most one per page, so only one thing plays). The station sends
 * their addresses (music.py checks them); this page never takes HTML from anyone. On the speaker page only, the
 * services' own player-control scripts are loaded to hear when a SoundCloud or Mixcloud item ends.
 */
(function () {
  'use strict';
  var root = document.getElementById('music');
  if (!root) return;
  var API = root.dataset.api, SPEAKER = root.classList.contains('mu-speaker');
  var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var S = JSON.parse(document.getElementById('mu-state').textContent);
  var $ = function (q) { return root.querySelector(q); };

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function button(cls, text, title, fn) {
    var b = el('button', 'btn ' + cls, text); b.type = 'button';
    if (title) { b.title = title; b.setAttribute('aria-label', title); }
    b.addEventListener('click', fn); return b;
  }
  function call(body, query) {
    var url = API + (query || '');
    return fetch(url, body ? { method: 'POST', credentials: 'same-origin', body: JSON.stringify(body),
                              headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF } }
                           : { credentials: 'same-origin' })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || 'That didn’t work. Is the station online?');
          return j;
        });
      });
  }
  function mine(userId) { return S.admin || userId === S.me; }
  function cover(it, cls) {
    var c = el('div', 'mu-cover ' + (cls || '') + ' mu-src-' + it.source);
    if (it.image) { var img = el('img'); img.src = it.image; img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer'; c.appendChild(img); }
    else c.textContent = { bandcamp: 'bc', soundcloud: '☁', mixcloud: 'mc' }[it.source] || '♫';
    return c;
  }
  function words(it, extra) {
    var w = el('div', 'mu-words');
    w.appendChild(el('b', 'mu-title', it.title));
    if (it.artist) w.appendChild(el('span', 'mu-artist', it.artist));
    w.appendChild(el('small', 'mu-meta', [it.label, it.kind].concat(extra || []).filter(Boolean).join(' · ')));
    return w;
  }
  function frame(it, play) {                       // the service's own player
    var f = el('iframe', 'mu-frame mu-frame-' + it.source);
    f.src = play ? it.src_play : it.src;
    f.height = it.height; f.width = '100%';
    f.title = it.label + ' player: ' + it.title;
    f.setAttribute('allow', 'autoplay; encrypted-media');
    f.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation');
    f.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
    f.setAttribute('frameborder', '0'); f.setAttribute('scrolling', 'no');
    return f;
  }

  // ---------- polling: the party changes on other phones
  var busy = false;
  function poll(ms, query) {
    setInterval(function () {
      if (busy || document.hidden && !SPEAKER) return;
      call(null, (query ? query + '&' : '?') + 'v=' + S.v).then(function (j) { if (!j.same) got(j); }, function () {});
    }, ms);
  }
  function got(j) {
    if (!j || j.v == null) return;
    S.v = j.v; S.party = j.party; if (j.items) S.items = j.items;
    render();
  }
  function act(body, done) {
    busy = true;
    return call(body, SPEAKER ? '?part=party' : '').then(function (j) { busy = false; got(j); if (done) done(j); },
                                                       function (e) { busy = false; say(e.message, true); });
  }
  function say(t, bad) {
    var m = $('.mu-msg') || $('.mu-hint');
    if (!m) return;
    m.hidden = false; m.textContent = t || ''; m.classList.toggle('bad', !!bad);
  }

  // ---------- the music page
  var open = null;                                 // {id, box}: the one player open on this page
  var cards = {};
  function partyCard() {
    var box = $('.mu-party'); box.innerHTML = '';
    var head = el('div', 'mu-party-head');
    head.appendChild(el('h3', '', '🎉 At the party'));
    var sp = el('a', 'btn btn-ghost mu-speaker-link', '🔊 Be the speaker'); sp.href = root.dataset.speakerUrl;
    sp.title = 'Open on the phone or laptop plugged into the speakers';
    head.appendChild(sp); box.appendChild(head);
    var now = S.party.now;
    if (!now) {
      box.appendChild(el('p', 'muted', 'Nothing is playing. Tap + Party on something below, and open “Be the speaker” on the device plugged into the speakers.'));
    } else {
      var row = el('div', 'mu-now-row');
      row.appendChild(cover(now, 'mu-cover-s'));
      row.appendChild(words(now, now.queued_by_name ? ['for ' + now.queued_by_name] : []));
      row.appendChild(button('btn-ghost mu-skip', '⏭', 'Skip to the next', function () { act({ action: 'next', qid: now.qid }); }));
      box.appendChild(el('p', 'mu-label', 'Playing now'));
      box.appendChild(row);
    }
    if (S.party.next.length) {
      box.appendChild(el('p', 'mu-label', 'Up next'));
      var ol = el('ol', 'mu-next');
      S.party.next.forEach(function (q) {
        var li = el('li');
        li.appendChild(words(q, q.queued_by_name ? ['for ' + q.queued_by_name] : []));
        if (mine(q.queued_by)) li.appendChild(button('btn-ghost mu-unq', '✕', 'Take “' + q.title + '” off the queue', function () { act({ action: 'unqueue', qid: q.qid }); }));
        ol.appendChild(li);
      });
      box.appendChild(ol);
    }
    if (S.admin && (now || S.party.next.length)) {
      box.appendChild(button('btn-ghost mu-clear', 'Clear the queue', '', function () {
        if (window.confirm('Stop the party music and clear the queue?')) act({ action: 'clear' });
      }));
    }
  }
  function card(it) {
    var c = el('article', 'panel mu-card');
    var top = el('div', 'mu-card-top');
    top.appendChild(cover(it));
    top.appendChild(words(it, it.by ? ['added by ' + it.by] : []));
    c.appendChild(top);
    var bar = el('div', 'mu-actions');
    var listen = button('btn-primary mu-listen', '▶ Listen', 'Listen to “' + it.title + '” on this phone', function () { toggle(it, c, listen); });
    bar.appendChild(listen);
    bar.appendChild(button('btn-ghost mu-queue', '+ Party', 'Play “' + it.title + '” at the party', function () {
      act({ action: 'queue', id: it.id }, function () { say('“' + it.title + '” is in the party queue.'); });
    }));
    if (it.url) {
      var a = el('a', 'btn btn-ghost mu-open', '↗'); a.href = it.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.title = 'Open it on ' + it.label + ' (to follow or buy)'; a.setAttribute('aria-label', a.title); bar.appendChild(a);
    }
    if (mine(it.added_by)) {
      bar.appendChild(button('btn-ghost mu-del', '🗑', 'Take “' + it.title + '” out of the list', function () {
        if (window.confirm('Take “' + it.title + '” out of everyone’s music?')) act({ action: 'remove', id: it.id });
      }));
    }
    c.appendChild(bar);
    var box = el('div', 'mu-player'); c.appendChild(box);
    return c;
  }
  function toggle(it, c, btn) {
    var box = c.querySelector('.mu-player'), was = open && open.id === it.id;
    if (open) { open.box.innerHTML = ''; open.btn.textContent = '▶ Listen'; open = null; }   // (one at a time)
    if (was) return;
    box.appendChild(frame(it, true));
    btn.textContent = '■ Close';
    open = { id: it.id, box: box, btn: btn };
  }
  function list() {
    var wrap = $('.mu-list'), seen = {};
    if (!S.items.length) { wrap.innerHTML = ''; wrap.appendChild(el('p', 'muted', 'Nothing yet. Paste the first link above.')); cards = {}; return; }
    var empty = wrap.querySelector(':scope > p'); if (empty) empty.remove();
    S.items.forEach(function (it, i) {                // (cards stay as they are, so an open player keeps playing)
      var c = cards[it.id] || (cards[it.id] = card(it));
      seen[it.id] = true;
      if (wrap.children[i] !== c) wrap.insertBefore(c, wrap.children[i] || null);
    });
    Object.keys(cards).forEach(function (id) {
      if (!seen[id]) { if (open && String(open.id) === id) open = null; cards[id].remove(); delete cards[id]; }
    });
  }

  // ---------- the speaker page
  var started = false, playing = null, ended = null, lock = null;
  var scripts = {};
  function script(src) {
    return scripts[src] || (scripts[src] = new Promise(function (ok, no) {
      var s = document.createElement('script'); s.src = src; s.async = true; s.onload = ok; s.onerror = no; document.head.appendChild(s);
    }));
  }
  function whenEnds(it, f, qid) {                  // the service's own control script says when it ends
    function done() { if (playing === qid) act({ action: 'next', qid: qid }); }
    if (it.source === 'soundcloud') {
      script('https://w.soundcloud.com/player/api.js').then(function () {
        if (playing !== qid || !window.SC) return;
        var w = window.SC.Widget(f), E = window.SC.Widget.Events;
        w.bind(E.READY, function () { w.play(); });
        w.bind(E.FINISH, function () {               // (a set goes on to its next track by itself: wait and see)
          setTimeout(function () { w.isPaused(function (paused) { if (paused) done(); }); }, 2500);
        });
      }, function () {});
    } else if (it.source === 'mixcloud') {
      script('https://widget.mixcloud.com/media/js/widgetApi.js').then(function () {
        if (playing !== qid || !window.Mixcloud) return;
        var w = window.Mixcloud.PlayerWidget(f);
        w.ready.then(function () { w.events.ended.on(done); w.play(); });
      }, function () {});
    }
  }
  function speaker() {
    var now = S.party.now, box = $('.mu-now'), stage = $('.mu-stage');
    box.innerHTML = '';
    if (now) {
      var row = el('div', 'mu-now-row mu-now-big');
      row.appendChild(cover(now, 'mu-cover-l'));
      row.appendChild(words(now, now.queued_by_name ? ['for ' + now.queued_by_name] : []));
      box.appendChild(el('p', 'mu-label', 'Playing now'));
      box.appendChild(row);
    } else {
      box.appendChild(el('p', 'mu-empty', 'The queue is empty. Add music from any phone: Music → + Party.'));
    }
    $('.mu-controls').hidden = !started || !now;
    $('.mu-hint').hidden = !(started && now && now.source === 'bandcamp');
    var up = $('.mu-upnext'); up.innerHTML = '';
    up.appendChild(el('p', 'mu-label', 'Up next'));
    if (!S.party.next.length) up.appendChild(el('p', 'muted', 'Nothing yet.'));
    else {
      var ol = el('ol', 'mu-next');
      S.party.next.forEach(function (q) { var li = el('li'); li.appendChild(words(q, q.queued_by_name ? ['for ' + q.queued_by_name] : [])); ol.appendChild(li); });
      up.appendChild(ol);
    }
    if (!started) return;
    var qid = now ? now.qid : null;
    if (qid === playing) return;                   // (the same thing: let it play on)
    playing = qid; stage.innerHTML = '';
    if (!now) return;
    var f = frame(now, true);
    stage.appendChild(f);
    whenEnds(now, f, qid);
  }
  function startSpeaker() {
    started = true;
    $('.mu-start-wrap').hidden = true;
    try { if (navigator.wakeLock) navigator.wakeLock.request('screen').then(function (l) { lock = l; }, function () {}); } catch (e) {}
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && lock === null && navigator.wakeLock) navigator.wakeLock.request('screen').then(function (l) { lock = l; }, function () {});
    });
    speaker();
  }

  function render() {
    if (SPEAKER) speaker();
    else { partyCard(); list(); }
  }

  if (SPEAKER) {
    $('.mu-start').addEventListener('click', startSpeaker);
    $('.mu-skip').addEventListener('click', function () { if (S.party.now) act({ action: 'next', qid: S.party.now.qid }); });
    window.NevetSpeaker = { playing: function () { return playing; }, ended: function () { if (playing) act({ action: 'next', qid: playing }); } };
    render();
    poll(3000, '?part=party');
  } else {
    var form = $('.mu-add'), input = form.querySelector('input[name=link]'), also = form.querySelector('input[name=queue]');
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var link = input.value.trim();
      if (!link) return;
      var btn = form.querySelector('button[type=submit]');
      btn.disabled = true; say('Looking it up…');
      act({ action: 'add', link: link, queue: also.checked }, function (j) {
        say(j.note + (also.checked ? ' It’s in the party queue too.' : ''));
        input.value = '';
      }).then(function () { btn.disabled = false; });
    });
    render();
    poll(5000);
  }
})();
