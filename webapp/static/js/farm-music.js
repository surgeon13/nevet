/* farm-music.js - music while you're on the 3D farm, in every activity, not only at the party.
 *
 * The 🔊 button picks what plays: our learning synth (or the farm's own beat, without the synth's engine), the
 * party queue (this phone plays it, like the party speaker, and moves on when an item ends), or one song from
 * Music. The choice is remembered on this device. Browsers only play sound after a tap, so it starts again with
 * your first tap on the farm. A song plays in its service's own slim player, in a small panel under the title.
 *
 *   NevetFarmMusic.mount({ button, member, api, page, synth: {label, start, stop, playing} }) -> { synthChanged(on) }
 */
(function () {
  'use strict';
  var KEY = 'nevet.farm.music';
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || 'null') || {}; } catch (e) { return {}; } }
  function store(s) { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) {} }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function mount(o) {
    var btn = o.button, CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
    var saved = load(), mode = 'off', song = null, qid = null, partyV = null, timer = null, armed = null;
    var want = saved.mode || 'synth', wantSong = saved.song || null;
    if (!o.member && want !== 'off') want = 'synth';
    if (want === 'song' && !(wantSong && wantSong.src_mini)) want = 'synth';
    var pending = want !== 'off' ? want : null;

    // ---- the menu under the 🔊 button
    var menu = el('div', 'fm-menu'); menu.hidden = true; menu.setAttribute('role', 'menu'); menu.setAttribute('aria-label', 'Music on the farm');
    var radio = el('div', 'fm-radio'); radio.hidden = true; radio.setAttribute('aria-live', 'polite');
    document.body.appendChild(menu); document.body.appendChild(radio);
    btn.setAttribute('aria-haspopup', 'menu');
    btn.title = 'Music on the farm';

    function option(key, icon, title, sub, fn) {
      var cur = mode === 'off' && pending ? pending : mode;          // (before the first tap: what will start)
      var b = el('button', 'fm-opt' + (cur === key ? ' on' : '')); b.type = 'button'; b.setAttribute('role', 'menuitemradio');
      b.setAttribute('aria-checked', cur === key);
      b.appendChild(el('span', 'fm-ic', icon));
      var w = el('span', 'fm-w'); w.appendChild(el('b', '', title)); if (sub) w.appendChild(el('small', '', sub)); b.appendChild(w);
      b.addEventListener('click', fn); return b;
    }
    function drawMenu(items) {
      menu.innerHTML = '';
      menu.appendChild(el('p', 'fm-h', 'Music on the farm'));
      menu.appendChild(option('synth', '🎛️', o.synth.label, o.synth.sub, function () { close(); play('synth'); }));
      if (o.member) {
        menu.appendChild(option('queue', '🎉', 'The party queue', 'This phone plays it, like the party speaker', function () { close(); play('queue'); }));
        var pick = option('song', '🎵', 'A song from Music', mode === 'song' && song ? song.title : 'Bandcamp, SoundCloud, Mixcloud', function () { listSongs(); });
        menu.appendChild(pick);
        if (items) {
          var ul = el('div', 'fm-songs');
          if (!items.length) {
            var none = el('a', 'fm-empty', 'Nothing in Music yet: add some →'); none.href = o.page; ul.appendChild(none);
          }
          items.forEach(function (it) {
            var b = el('button', 'fm-song'); b.type = 'button';
            b.appendChild(el('b', '', it.title));
            b.appendChild(el('small', '', [it.artist, it.label].filter(Boolean).join(' · ')));
            b.addEventListener('click', function () { close(); play('song', it); });
            ul.appendChild(b);
          });
          menu.appendChild(ul);
        }
      }
      menu.appendChild(option('off', '🔇', 'No music', '', function () { close(); play('off'); }));
    }
    function listSongs() {
      fetch(o.api, { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { if (j && j.items) drawMenu(j.items); }, function () {});
    }
    function close() { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      if (!menu.hidden) return close();
      drawMenu(null); menu.hidden = false; btn.setAttribute('aria-expanded', 'true');
    });
    document.addEventListener('pointerdown', function (e) { if (!menu.hidden && !menu.contains(e.target) && e.target !== btn && !btn.contains(e.target)) close(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !menu.hidden) { e.stopPropagation(); close(); } }, true);

    // ---- the radio panel: what's playing from Music, in the service's slim player (one player, kept from song to
    // song where it can be: see NevetPlayer.deck)
    var stage = el('div', 'fm-stage'), deck = NevetPlayer.deck(stage, { mini: true }), shownKey = null;
    function drawRadio(it, note) {
      Array.prototype.slice.call(radio.children).forEach(function (c) { if (c !== stage) c.remove(); });
      radio.hidden = mode !== 'queue' && mode !== 'song';
      document.body.classList.toggle('fm-radio-on', !radio.hidden);
      if (radio.hidden) { deck.clear(); shownKey = null; return; }
      var row = el('div', 'fm-row');
      var w = el('div', 'fm-w');
      w.appendChild(el('b', '', it ? it.title : (mode === 'queue' ? 'The party queue' : 'Music')));
      w.appendChild(el('small', '', it ? [it.artist, it.label, mode === 'queue' ? 'party queue' : ''].filter(Boolean).join(' · ') : note || ''));
      row.appendChild(el('span', 'fm-ic', mode === 'queue' ? '🎉' : '🎵'));
      row.appendChild(w);
      if (mode === 'queue' && it) row.appendChild(small('⏭', 'Next', function () { next(qid); }));
      row.appendChild(small('✕', 'Stop the music', function () { play('off'); }));
      radio.insertBefore(row, radio.firstChild);
      if (!stage.parentNode) radio.appendChild(stage);
      if (it) {
        var key = mode + ':' + (mode === 'queue' ? qid : it.id);
        if (key !== shownKey) {
          shownKey = key;
          var mine = qid;
          deck.show(it, mode === 'queue' ? function () { if (mode === 'queue' && qid === mine) next(mine); } : null);
        }
        if (it.source === 'bandcamp') radio.appendChild(el('p', 'fm-note', mode === 'queue' ? 'Bandcamp can’t say when it ends: tap ⏭ then.' : 'Tap ▶ in Bandcamp’s player.'));
      } else { deck.clear(); shownKey = null; }
    }
    function small(text, title, fn) {
      var b = el('button', 'fm-btn', text); b.type = 'button'; b.title = title; b.setAttribute('aria-label', title);
      b.addEventListener('click', fn); return b;
    }

    // ---- the party queue, played here
    function poll() {
      fetch(o.api + '?part=party' + (partyV !== null ? '&v=' + partyV : ''), { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j || j.same || mode !== 'queue') return;
          partyV = j.v;
          var now = j.party && j.party.now;
          if (now && now.qid === qid) return;                 // (the same: let it play on)
          qid = now ? now.qid : null;
          drawRadio(now, 'Empty. Add music from any phone: Music → + Party.');
        }, function () {});
    }
    function next(from) {
      if (!from) return;
      fetch(o.api + '?part=party', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
                                     body: JSON.stringify({ action: 'next', qid: from }) })
        .then(function () { partyV = null; poll(); }, function () {});
    }

    // ---- what plays
    function play(m, it) {
      if (armed) disarm();
      pending = null;
      clearInterval(timer); timer = null; qid = null; partyV = null; song = null;
      if (m !== 'synth' && o.synth.playing()) { mode = m; o.synth.stop(); }
      mode = m;
      if (m === 'synth') { o.synth.start(); drawRadio(null); }
      else if (m === 'queue') { drawRadio(null, 'Looking…'); poll(); timer = setInterval(poll, 4000); }
      else if (m === 'song') { song = it; drawRadio(it); }
      else drawRadio(null);
      store(m === 'song' ? { mode: 'song', song: it } : { mode: m });
      paint();
    }
    function paint() {
      var on = mode !== 'off';
      btn.classList.toggle('active', on); btn.setAttribute('aria-pressed', on);
      btn.classList.toggle('fm-armed', !!armed);
    }

    // ---- start again with the first tap (browsers only play sound after one)
    function disarm() { document.removeEventListener('pointerdown', armed, true); document.removeEventListener('keydown', armed, true); armed = null; paint(); }
    if (want !== 'off') {
      armed = function (e) {
        if (e.type === 'keydown' && (e.key === 'Escape' || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName))) return;
        var t = e.target && e.target.closest ? e.target : null;
        if (btn.contains(e.target) || menu.contains(e.target) || (t && t.closest('#farm-synth-dock, #farm-synth'))) { disarm(); return; }   // (they're choosing, or playing the synth themselves)
        play(want, wantSong);
      };
      document.addEventListener('pointerdown', armed, true);
      document.addEventListener('keydown', armed, true);
      btn.title = 'Music on the farm: it starts with your first tap';
    }
    paint();

    return {
      synthChanged: function (on) {                          // ▶ / ■ on the synth itself
        pending = null;
        if (on && mode !== 'synth') { var was = mode; mode = 'synth'; if (was !== 'off') { clearInterval(timer); timer = null; qid = null; drawRadio(null); } if (armed) disarm(); store({ mode: 'synth' }); }
        else if (!on && mode === 'synth') { mode = 'off'; store({ mode: 'off' }); }
        paint();
      },
      mode: function () { return mode; },
      play: play
    };
  }
  window.NevetFarmMusic = { mount: mount };
})();
