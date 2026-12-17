/* event-herald.js - the chaos herald: now and then a herald flies over the dashboard's brain (and the 3D farm) to
 * announce what's on: the events planned in Nevet, how many are going, the jobs still needing hands. Tap it for the
 * event. It's mathematically chaotic, on purpose:
 *
 *   - It flies along the Lorenz attractor (dx = σ(y - x), dy = x(ρ - z) - y, dz = xy - βz, with σ = 10, ρ = 28,
 *     β = 8/3: the butterfly-shaped path of chaos theory), worked out step by step (Runge-Kutta, 4th order).
 *   - A faint twin starts 0.01 away from it. Watch the two fly together, then apart: the butterfly effect. "🦋 Nudge"
 *     moves the herald by a millionth and leaves the twin on the old path, so you can watch your nudge change its future.
 *   - When it comes, which event it announces and which joke it tells come from the logistic map x → 3.99·x·(1 − x),
 *     which never repeats and can't be guessed.
 *
 *   NevetHerald.start({ scene, camera, canvas, events, center: THREE.Vector3 (or follow: function -> one), scale, vscale, size, member, planUrl,
 *                       first: seconds, every: [min, max] seconds, active: function () { return true; } })
 *     events: [{ id, title, emoji, when, days, now, place, going, need, url }] (app.py _herald)
 *   -> { show(i), hide(), state() }  (the tests use state(); window.NevetHerald.last is the latest one)
 */
(function (root) {
  'use strict';
  var THREE = root.THREE;
  var SIGMA = 10, RHO = 28, BETA = 8 / 3, H = 0.005, SPEED = 0.35, SHOW_S = 18, TWIN_GAP = 0.01;

  function lorenz(s) { return [SIGMA * (s[1] - s[0]), s[0] * (RHO - s[2]) - s[1], s[0] * s[1] - BETA * s[2]]; }
  function rk4(s) {                                    // one step of the Lorenz system
    function add(a, b, k) { return [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k]; }
    var k1 = lorenz(s), k2 = lorenz(add(s, k1, H / 2)), k3 = lorenz(add(s, k2, H / 2)), k4 = lorenz(add(s, k3, H));
    return [s[0] + H / 6 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]), s[1] + H / 6 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]),
            s[2] + H / 6 * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2])];
  }
  function logistic(seed) {                            // x -> 3.99 x (1 - x): chaos in one line
    var x = seed;
    return function () { x = 3.99 * x * (1 - x); if (x <= 0 || x >= 1 || !isFinite(x)) x = 0.3141; return x; };
  }

  // ---------------------------------------------------------------- what it says
  var LINES = {
    later: [
      '📣 Breaking: the worms have voted. Everyone must come to {title}, {in}.',
      '🦋 A butterfly flapped its wings in the compost, so {title} is {in}. That’s chaos theory.',
      '🐔 The chickens are already practising for {title}. {going}',
      '🍅 Chaos maths says there’s a {pct}% chance of snacks at {title}.',
      '🌀 The Lorenz attractor can’t be predicted. {title} can: {when}.',
      '🧟 Even the zombie cows said maybe to {title}.',
      '🛸 The aliens asked if they can come to {title}. We said bring peas.',
      '🐸 The pink frogs heard about {title}. Hide the lettuce.',
      '🧮 3.99 · x · (1 − x) says: go to {title}. You can’t argue with maths.',
      '🌻 The sunflowers turned to face {title}. {in}.'
    ],
    soon: ['⏰ Tomorrow! {title}. Set an alarm, tell a worm.', '🚨 {title} is tomorrow. The scarecrow is ironing his shirt.'],
    now: ['🎉 Happening right now: {title}{at}! Why are you still looking at a screen? 😄',
          '📍 {title} is on right now{at}. The chaos is real.'],
    need: ['🙋 {title} needs {need} more helper{s}. The scarecrow can’t do it alone.',
           '🧤 {need} job{s} at {title} still need hands. Volunteers get eternal glory (and maybe cake).'],
    none: ['😴 Nothing planned. The worms are bored. Plan an event?',
           '🦋 Chaos predicts a party, but nobody has planned one yet.',
           '🐓 The rooster has nothing to announce. He announced it anyway.']
  };
  function fill(s, ev, pct) {
    var days = ev ? ev.days : 0;
    return s.replace('{title}', ev ? ev.title : '').replace('{when}', ev ? ev.when : '')
      .replace('{in}', days <= 0 ? 'today' : days === 1 ? 'tomorrow' : 'in ' + days + ' days')
      .replace('{going}', ev && ev.going ? ev.going + ' going so far.' : 'Nobody’s said yes yet: be the first!')
      .replace('{pct}', String(pct)).replace('{need}', ev ? ev.need : 0).replace('{s}', ev && ev.need === 1 ? '' : 's')
      .replace('{at}', ev && ev.place ? ' at ' + ev.place : '');
  }

  // ---------------------------------------------------------------- pictures
  function badge(ev, ghost) {                          // the herald itself: the event's emoji and its name on a pink pill
    var c = document.createElement('canvas'); c.width = 512; c.height = 192;
    var g = c.getContext('2d');
    g.globalAlpha = ghost ? 0.45 : 1;
    g.fillStyle = ghost ? '#9b7bd8' : '#ff4f9a';
    g.beginPath(); if (g.roundRect) g.roundRect(8, 30, 496, 132, 66); else g.rect(8, 30, 496, 132); g.fill();
    g.fillStyle = '#ffffff'; g.beginPath(); g.arc(88, 96, 56, 0, Math.PI * 2); g.fill();
    g.font = '64px system-ui, "Apple Color Emoji", "Segoe UI Emoji", sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(ev ? ev.emoji || '🎈' : '😴', 88, 100);
    g.textAlign = 'left'; g.fillStyle = '#ffffff';
    var title = ev ? ev.title : 'Nothing planned';
    g.font = 'bold 40px system-ui, sans-serif';
    while (g.measureText(title).width > 340 && title.length > 4) title = title.slice(0, -2);
    if (ev && title !== ev.title) title = title.replace(/\s+$/, '') + '…';
    g.fillText(title, 160, 80);
    g.font = '30px system-ui, sans-serif';
    g.fillText(ev ? (ev.now ? '📣 on now!' : ev.days <= 0 ? '📣 today' : ev.days === 1 ? '📣 tomorrow' : '📣 in ' + ev.days + ' days') : '📣 plan one?', 160, 124);
    var t = new THREE.CanvasTexture(c);
    return t;
  }
  function trail(color, n) {
    var g = new THREE.BufferGeometry(), pos = new Float32Array(n * 3), a = new Float32Array(n);
    for (var i = 0; i < n; i++) a[i] = Math.pow(i / (n - 1), 1.6);
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('a', new THREE.BufferAttribute(a, 1));
    var m = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { color: { value: new THREE.Color(color) }, k: { value: 1 } },
      vertexShader: 'attribute float a; varying float vA; void main(){ vA = a; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform vec3 color; uniform float k; varying float vA; void main(){ gl_FragColor = vec4(color, vA * k); }' });
    var line = new THREE.Line(g, m); line.frustumCulled = false;
    return line;
  }

  function start(o) {
    if (!THREE || !o || !o.scene || !o.camera || !o.canvas) return null;
    var events = (o.events || []).slice(0, 12), center = o.center || new THREE.Vector3(), scale = o.scale || 0.2, size = o.size || 1.6;
    var chaos = logistic(0.123 + ((Date.now() / 7919) % 1) * 0.75);
    var group = new THREE.Group(); group.visible = false; o.scene.add(group);
    var mainMat = new THREE.SpriteMaterial({ transparent: true, depthTest: false, depthWrite: false, fog: false });
    var twinMat = new THREE.SpriteMaterial({ transparent: true, depthTest: false, depthWrite: false, fog: false, opacity: 0.55 });
    var herald = new THREE.Sprite(mainMat), twin = new THREE.Sprite(twinMat);
    herald.renderOrder = 20; twin.renderOrder = 19;
    var N = 160, path = trail('#ff4f9a', N), path2 = trail('#9b7bd8', N);
    path.renderOrder = path2.renderOrder = 18;
    group.add(path2); group.add(path); group.add(twin); group.add(herald);
    var pts = [], pts2 = [];
    var bits = new THREE.Group(); o.scene.add(bits);            // (the confetti when it's caught)
    var S = { on: false, s: null, s2: null, t: 0, ev: null, i: -1, next: o.first || 8, card: null, line: '', shown: 0, caught: 0, nudges: 0 };

    var vscale = o.vscale || scale;
    function toWorld(s, v) {                           // (Lorenz's z is up)
      var c = o.follow ? o.follow() : center;
      return v.set(c.x + s[0] * scale, c.y + (s[2] - 25) * vscale, c.z + s[1] * scale);
    }
    function pick() {                                  // which event (or none) the chaos chooses
      if (!events.length) return -1;
      var now = events.filter(function (e) { return e.now; });
      if (now.length && chaos() < 0.6) return events.indexOf(now[Math.floor(chaos() * now.length)]);
      return Math.floor(chaos() * events.length);
    }
    function say(ev) {                                 // which joke
      var x = chaos(), pct = Math.round(x * 100);
      var list = !ev ? LINES.none : ev.now ? LINES.now : ev.need > 0 && chaos() < 0.45 ? LINES.need : ev.days === 1 ? LINES.soon : LINES.later;
      return fill(list[Math.floor(x * list.length) % list.length], ev, pct);
    }
    function show(i) {
      if (i === undefined) i = pick();
      S.i = i; S.ev = i >= 0 ? events[i] : null; S.line = say(S.ev);
      if (mainMat.map) mainMat.map.dispose();
      if (twinMat.map) twinMat.map.dispose();
      mainMat.map = badge(S.ev, false); twinMat.map = badge(S.ev, true);
      mainMat.needsUpdate = twinMat.needsUpdate = true;
      var s = [1 + chaos() * 4, 1 + chaos() * 4, 20 + chaos() * 10];
      for (var k = 0; k < 600; k++) s = rk4(s);       // (on the butterfly already)
      S.s = s; S.s2 = [s[0] + TWIN_GAP, s[1], s[2]];
      pts = []; pts2 = [];
      S.t = 0; S.on = true; S.shown++;
      group.visible = true;
    }
    function hide() {
      S.on = false; group.visible = false; closeCard();
      var x = chaos(), ev = o.every || [35, 110];
      S.next = events.length ? ev[0] + (ev[1] - ev[0]) * x : ev[1] * 2 + ev[1] * 2 * x;   // (nothing planned: now and then)
    }

    // ---- the card: tap the herald
    function closeCard() { if (S.card) { S.card.remove(); S.card = null; } }
    function card() {
      closeCard();
      var ev = S.ev, el = document.createElement('div');
      el.className = 'herald-card'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', ev ? ev.title : 'The chaos herald');
      function add(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; el.appendChild(n); return n; }
      var x = add('button', 'hc-x', '✕'); x.type = 'button'; x.setAttribute('aria-label', 'Close');
      add('div', 'hc-emoji', ev ? ev.emoji || '🎈' : '🦋');
      add('b', 'hc-title', ev ? ev.title : 'The chaos herald');
      if (ev) add('div', 'hc-when', (ev.now ? 'On now · ' : '') + ev.when + (ev.place ? ' · ' + ev.place : ''));
      add('p', 'hc-line', S.line);
      if (ev && (ev.going || ev.need)) add('div', 'hc-facts', (ev.going ? '🙋 ' + ev.going + ' going' : '') + (ev.going && ev.need ? ' · ' : '') + (ev.need ? '🧤 ' + ev.need + ' job' + (ev.need === 1 ? '' : 's') + ' need hands' : ''));
      var sep = add('div', 'hc-chaos', '');
      var row = add('div', 'hc-row');
      if (ev && ev.url) { var a = document.createElement('a'); a.className = 'btn btn-primary btn-small'; a.href = ev.url; a.textContent = ev.now ? '🙌 I’m here' : 'See the event'; row.appendChild(a); }
      else if (!ev && o.member && o.planUrl) { var p = document.createElement('a'); p.className = 'btn btn-primary btn-small'; p.href = o.planUrl; p.textContent = '🎈 Plan an event'; row.appendChild(p); }
      var nudge = document.createElement('button'); nudge.type = 'button'; nudge.className = 'btn btn-ghost btn-small'; nudge.textContent = '🦋 Nudge'; row.appendChild(nudge);
      if (events.length > 1) { var nx = document.createElement('button'); nx.type = 'button'; nx.className = 'btn btn-ghost btn-small'; nx.textContent = 'Next ➜'; row.appendChild(nx);
        nx.addEventListener('click', function () { show((S.i + 1) % events.length); card(); }); }
      x.addEventListener('click', function () { hide(); });
      nudge.addEventListener('click', function () {   // the butterfly effect, by hand: a millionth now, a different future
        S.s2 = S.s.slice(); S.s = [S.s[0] + 1e-6, S.s[1], S.s[2]]; pts2 = pts.slice(); S.t = Math.min(S.t, 4); S.nudges++;
        if (root.NevetTime) root.NevetTime.mark('butterfly');
        sep.textContent = '🦋 You moved it by 0.000001. Watch its twin: soon they’ll fly apart, and its whole future is different.';
      });
      S.card = el; S.sepEl = sep;
      (o.cardParent || document.body).appendChild(el);
    }
    function burst(at) {
      for (var k = 0; k < 26; k++) {
        var sp = new THREE.Sprite(new THREE.SpriteMaterial({ color: ['#ff4f9a', '#ffd34d', '#5cc46a', '#6fb7ff', '#ffffff'][k % 5], depthTest: false, transparent: true, fog: false }));
        sp.scale.setScalar(size * 0.09); sp.position.copy(at); sp.renderOrder = 21;
        sp.userData.v = new THREE.Vector3(Math.random() - 0.5, Math.random() * 0.8, Math.random() - 0.5).multiplyScalar(size * 2.6);
        sp.userData.t = 0; bits.add(sp);
      }
    }
    function caught() {
      S.caught++; burst(herald.position); card();
      if (root.NevetTime) root.NevetTime.mark('herald');
    }

    // ---- taps: a tap on the herald is the herald's, not the scene's
    var ray = new THREE.Raycaster(), ptr = new THREE.Vector2(), down = null, swallow = false;
    ray.camera = o.camera;
    function hit(e) {
      if (!S.on) return false;
      var r = o.canvas.getBoundingClientRect();
      ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ptr, o.camera);
      return ray.intersectObject(herald).length > 0 || ray.intersectObject(twin).length > 0;
    }
    o.canvas.addEventListener('pointerdown', function (e) { down = { x: e.clientX, y: e.clientY, t: Date.now() }; if (hit(e)) e.stopImmediatePropagation(); }, true);
    o.canvas.addEventListener('pointerup', function (e) {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 10 || Date.now() - down.t > 700) return;
      if (hit(e)) { e.stopImmediatePropagation(); swallow = true; caught(); setTimeout(function () { swallow = false; }, 400); }
    }, true);
    o.canvas.addEventListener('click', function (e) { if (swallow || hit(e)) { e.stopImmediatePropagation(); e.preventDefault(); } }, true);
    o.canvas.addEventListener('pointermove', function (e) { if (e.pointerType !== 'touch' && S.on && hit(e)) o.canvas.style.cursor = 'pointer'; }, true);

    // ---- every frame
    var last = performance.now(), v = new THREE.Vector3(), still = root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches;
    function loop(now) {
      requestAnimationFrame(loop);
      var dt = Math.min(0.1, (now - last) / 1000); last = now;
      var active = !o.active || o.active();
      if (!active) { group.visible = false; return; }
      bits.children.slice().forEach(function (b) {
        b.userData.t += dt; b.userData.v.y -= dt * size * 2.4;
        b.position.addScaledVector(b.userData.v, dt); b.material.opacity = Math.max(0, 1 - b.userData.t / 1.3);
        if (b.userData.t > 1.3) { bits.remove(b); b.material.dispose(); }
      });
      if (!S.on) {
        if (document.visibilityState === 'visible') S.next -= dt;
        if (S.next <= 0) show();
        return;
      }
      group.visible = true;
      S.t += dt;
      var steps = still ? 0 : Math.ceil(dt * SPEED / H);
      for (var k = 0; k < steps; k++) { S.s = rk4(S.s); S.s2 = rk4(S.s2); }
      toWorld(S.s, herald.position); pts.push(herald.position.clone()); if (pts.length > N) pts.shift();
      toWorld(S.s2, twin.position); pts2.push(twin.position.clone()); if (pts2.length > N) pts2.shift();
      [[path, pts], [path2, pts2]].forEach(function (pp) {
        var arr = pp[0].geometry.attributes.position.array, list = pp[1];
        for (var j = 0; j < N; j++) { var q = list[Math.max(0, list.length - N + j)] || list[0] || herald.position; arr[j * 3] = q.x; arr[j * 3 + 1] = q.y; arr[j * 3 + 2] = q.z; }
        pp[0].geometry.attributes.position.needsUpdate = true;
      });
      var fade = Math.min(1, S.t / 0.8) * (S.card ? 1 : Math.min(1, Math.max(0, (SHOW_S - S.t) / 1.2)));
      var wob = 1 + Math.sin(S.t * 7) * 0.04;
      herald.scale.set(size * 2.67 * wob, size * wob, 1); twin.scale.set(size * 2.67 * 0.8, size * 0.8, 1);
      mainMat.opacity = fade; twinMat.opacity = 0.55 * fade;
      path.material.uniforms.k.value = 0.85 * fade; path2.material.uniforms.k.value = 0.5 * fade;
      var gap = Math.hypot(S.s[0] - S.s2[0], S.s[1] - S.s2[1], S.s[2] - S.s2[2]);
      S.gap = gap;
      if (S.sepEl && S.card && !/moved it/.test(S.sepEl.textContent)) S.sepEl.textContent = '🦋 Its twin started 0.01 away. Now they’re ' + gap.toFixed(gap < 1 ? 3 : 1) + ' apart: that’s chaos.';
      if (!S.card && S.t > SHOW_S) hide();
    }
    requestAnimationFrame(loop);
    var api = { show: function (i) { show(i); }, hide: hide, catch: caught,
                state: function () { return { on: S.on, event: S.ev ? S.ev.id : null, line: S.line, shown: S.shown, caught: S.caught, nudges: S.nudges, gap: S.gap || 0, card: !!S.card, next: S.next }; },
                where: function () { return herald.position.clone(); } };
    root.NevetHerald.last = api;
    return api;
  }

  root.NevetHerald = { start: start, rk4: rk4, logistic: logistic, lines: LINES, fill: fill };
})(window);
