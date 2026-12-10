/* music-player.js - the music services' own players, for the Music page, the party speaker and the 3D farm.
 *
 *   NevetPlayer.frame(item, play, mini) -> an <iframe> of Bandcamp's, SoundCloud's or Mixcloud's player
 *       (play: start after the tap that asked for it; mini: their slim player). The address comes from the
 *       station (music.py checks it is one of theirs); nothing else goes in.
 *   NevetPlayer.whenEnds(item, iframe, done)
 *       calls done() when a SoundCloud or Mixcloud item has played to its end, using their own control scripts
 *       (loaded only when this is asked for). Bandcamp's player can't say, so done never comes for it.
 *   NevetPlayer.deck(box, { mini }) -> { show(item, done), clear() }   (done: a queue; without it, just the player)
 *       one thing after another in the same place (the party speaker, the farm's radio): starts each one, says when
 *       it ends, and keeps a SoundCloud or Mixcloud player to load the next song from the same service itself.
 *       Phones only let music start after a tap in the player; a player that has been tapped once may go on to the
 *       next song, but a new one would wait for a new tap. When a song is held back like that, a big ▶ says so.
 */
(function () {
  'use strict';
  var scripts = {};
  function script(src) {
    return scripts[src] || (scripts[src] = new Promise(function (ok, no) {
      var s = document.createElement('script'); s.src = src; s.async = true; s.onload = ok; s.onerror = no;
      document.head.appendChild(s);
    }));
  }
  function frame(it, play, mini) {
    var f = document.createElement('iframe');
    f.className = 'mu-frame mu-frame-' + it.source + (mini ? ' mu-frame-mini' : '');
    f.src = mini ? it.src_mini : play ? it.src_play : it.src;
    f.height = mini ? it.height_mini : it.height;
    f.width = '100%';
    f.title = it.label + ' player: ' + it.title;
    f.setAttribute('allow', 'autoplay; encrypted-media');
    f.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation');
    f.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
    f.setAttribute('frameborder', '0'); f.setAttribute('scrolling', 'no');
    return f;
  }
  function whenEnds(it, f, done) {
    var over = false;
    function end() { if (!over && f.isConnected) { over = true; done(); } }
    if (it.source === 'soundcloud') {
      script('https://w.soundcloud.com/player/api.js').then(function () {
        if (!f.isConnected || !window.SC) return;
        var w = window.SC.Widget(f), E = window.SC.Widget.Events;
        w.bind(E.READY, function () { w.play(); });
        w.bind(E.FINISH, function () {               // (a set goes on to its next track by itself: wait and see)
          setTimeout(function () { w.isPaused(function (paused) { if (paused) end(); }); }, 2500);
        });
      }, function () {});
    } else if (it.source === 'mixcloud') {
      script('https://widget.mixcloud.com/media/js/widgetApi.js').then(function () {
        if (!f.isConnected || !window.Mixcloud) return;
        var w = window.Mixcloud.PlayerWidget(f);
        w.ready.then(function () { w.events.ended.on(end); w.play(); });
      }, function () {});
    }
  }
  // ---------------------------------------------------------------- one after another, in one place
  var SC_API = 'https://w.soundcloud.com/player/api.js', MC_API = 'https://widget.mixcloud.com/media/js/widgetApi.js';
  function param(url, name) { try { return new URL(url).searchParams.get(name); } catch (e) { return null; } }
  function mixcloudKey(it) {                           // "/someone/their-show/", as Mixcloud's load() wants it
    var feed = param(it.player, 'feed') || it.url || '';
    try { if (/^https?:/.test(feed)) feed = new URL(feed).pathname; } catch (e) { /* as it is */ }
    return feed;
  }
  function control(it, f, mini) {                      // -> a promise of the same few controls, whichever service
    if (it.source === 'soundcloud') {
      return script(SC_API).then(function () {
        if (!window.SC) throw new Error('no SoundCloud');
        var w = window.SC.Widget(f), E = window.SC.Widget.Events;
        return new Promise(function (ok) {
          var done = false;
          w.bind(E.READY, function () {
            if (done) return;
            done = true;
            ok({
              play: function () { w.play(); },
              paused: function (cb) { w.isPaused(cb); },
              load: function (next) {
                var opts = { auto_play: true, show_artwork: true, show_comments: false, hide_related: true, visual: false, color: '#76a83a' };
                if (mini) { opts.inverse = false; opts.show_user = true; }
                w.load(param(next.player, 'url') || next.url, opts);
              },
              onPlay: function (fn) { w.bind(E.PLAY, fn); },
              onEnd: function (fn) {                   // (a set goes on to its next track by itself: wait and see)
                w.bind(E.FINISH, function () { setTimeout(function () { w.isPaused(function (p) { if (p) fn(); }); }, 2500); });
              }
            });
          });
        });
      });
    }
    return script(MC_API).then(function () {
      if (!window.Mixcloud) throw new Error('no Mixcloud');
      var w = window.Mixcloud.PlayerWidget(f);
      return w.ready.then(function () {
        return {
          play: function () { var p = w.play(); if (p && p.catch) p.catch(function () {}); },
          paused: function (cb) { if (w.getIsPaused) w.getIsPaused().then(cb, function () {}); },
          load: function (next) { var p = w.load(mixcloudKey(next), true); if (p && p.catch) p.catch(function () {}); },
          onPlay: function (fn) { if (w.events.play) w.events.play.on(fn); },
          onEnd: function (fn) { w.events.ended.on(fn); }
        };
      });
    });
  }
  function deck(box, opts) {
    opts = opts || {};
    var cur = null, tap = null;
    function noTap() { if (tap) { tap.remove(); tap = null; } }
    function askTap(c) {                               // the browser held the song back: one tap starts it
      if (tap || !cur) return;
      tap = document.createElement('button');
      tap.type = 'button'; tap.className = 'mu-tap' + (opts.mini ? ' mu-tap-mini' : '');
      var big = document.createElement('b'); big.textContent = '▶ Tap to start the music';
      var why = document.createElement('small'); why.textContent = 'This browser waits for a tap before playing. If it still doesn’t start, tap ▶ in the player.';
      tap.appendChild(big); if (!opts.mini) tap.appendChild(why);
      tap.addEventListener('click', function () {
        c.play();
        why.textContent = 'Starting… if nothing plays, tap ▶ in the player itself.';
        setTimeout(function () { c.paused(function (p) { if (!p) noTap(); }); }, 2500);
      });
      box.insertBefore(tap, box.firstChild);
    }
    function check(c, tok) {                           // a few seconds on, still not playing: ask for the tap
      setTimeout(function () {
        if (!cur || cur.tok !== tok) return;
        c.paused(function (p) { if (p && cur && cur.tok === tok) askTap(c); });
      }, 3500);
    }
    function show(it, done) {
      var tok = {};
      noTap();
      // (the services' control scripts only come in for a queue, which has to know when a song ends)
      var api = (it.source === 'soundcloud' || it.source === 'mixcloud') && typeof done === 'function';
      if (api && cur && cur.ctl && cur.it.source === it.source && cur.f.isConnected) {
        cur.it = it; cur.done = done; cur.tok = tok; cur.over = false;   // (the same player: it loads the next one itself)
        cur.f.height = opts.mini ? it.height_mini : it.height;
        cur.f.title = it.label + ' player: ' + it.title;
        cur.ctl.then(function (c) { if (cur && cur.tok === tok) { c.load(it); check(c, tok); } }, function () {});
        return cur.f;
      }
      box.innerHTML = '';
      var f = frame(it, true, opts.mini);
      box.appendChild(f);
      var me = cur = { it: it, f: f, done: done, tok: tok, over: false, ctl: null };
      if (api) {
        me.ctl = control(it, f, opts.mini);
        me.ctl.then(function (c) {
          c.onEnd(function () { if (cur === me && !me.over && f.isConnected) { me.over = true; if (me.done) me.done(); } });
          c.onPlay(function () { if (cur === me) noTap(); });
          if (cur !== me) return;
          c.play(); check(c, me.tok);
        }, function () {});
      }
      return f;
    }
    function clear() { cur = null; noTap(); box.innerHTML = ''; }
    return { show: show, clear: clear, playing: function () { return cur && cur.it; } };
  }

  window.NevetPlayer = { frame: frame, whenEnds: whenEnds, deck: deck };
})();
