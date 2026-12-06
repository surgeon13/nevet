/* music-player.js - the music services' own players, for the Music page, the party speaker and the 3D farm.
 *
 *   NevetPlayer.frame(item, play, mini) -> an <iframe> of Bandcamp's, SoundCloud's or Mixcloud's player
 *       (play: start after the tap that asked for it; mini: their slim player). The address comes from the
 *       station (music.py checks it is one of theirs); nothing else goes in.
 *   NevetPlayer.whenEnds(item, iframe, done)
 *       calls done() when a SoundCloud or Mixcloud item has played to its end, using their own control scripts
 *       (loaded only when this is asked for). Bandcamp's player can't say, so done never comes for it.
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
  window.NevetPlayer = { frame: frame, whenEnds: whenEnds };
})();
