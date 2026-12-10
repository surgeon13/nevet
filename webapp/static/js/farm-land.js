/* farm-land.js - the land round the farm, 12 km out each way: fields, woods, rivers, lakes, roads and villages (or
 * dunes and green circles, snow and pine woods, jungle, a city, the open sea and its islands, by the farm's world).
 * It's drawn once, on a canvas, the first time someone zooms out. The farm (farm3d.js) lays it round its own land,
 * and space (farm-space.js) lays the same picture on the planet, so the land under you stays the same as you rise.
 * Each Nevet gets its own neighbourhood (the picture is seeded by its name).
 *
 *   var land = NevetLand.make({ world, ground: [3 colours], seed, coast, isle, clear })
 *     -> { canvas, km: 24, sea(x, z), ground }
 *   x east and z south, in metres from the middle of the farm; coast: the z where the seaside's sea starts (north of
 *   it is sea); isle: the island world's own island (its radius); clear: no picture this close in (the farm's own land)
 */
(function (root) {
  'use strict';
  var SIZE = 2048, KM = 24, MPP = KM * 1000 / SIZE, HALF = SIZE / 2, TAU = Math.PI * 2;

  function rnd(seed) {
    seed = Math.abs(Math.floor(seed)) % 2147483647 || 1;
    return function () { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  }
  function hash(s) { var h = 2166136261; s = String(s); for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return Math.abs(h) || 1; }
  function P(m) { return HALF + m / MPP; }             // metres from the middle -> pixels
  function hex(c) { c = c.replace('#', ''); return [parseInt(c.slice(0, 2), 16), parseInt(c.slice(2, 4), 16), parseInt(c.slice(4, 6), 16)]; }
  function rgb(a, k, alpha) {                          // a colour, lighter (k > 0) or darker (k < 0)
    var v = hex(a).map(function (x) { return Math.round(k > 0 ? x + (255 - x) * k : x * (1 + k)); });
    return 'rgba(' + v[0] + ',' + v[1] + ',' + v[2] + ',' + (alpha === undefined ? 1 : alpha) + ')';
  }

  var STYLE = {
    classic: { kind: 'fields', crops: ['#cbb65a', '#a9c65c', '#86b24e', '#8d6b47', '#bcd57c', '#d9c47c', '#6e9f45', '#9fbf5a'], wood: '#4f7f3a', roof: ['#c4553b', '#d8784a', '#a8483a', '#e3d6c2'] },
    seaside: { kind: 'fields', crops: ['#c9c070', '#a7cc6a', '#8fbe64', '#9a7a52', '#c4dc90', '#b0d47e'], wood: '#5b8a44', roof: ['#f2efe8', '#d8784a', '#3f7fb0', '#e8e0d0'] },
    forest: { kind: 'woods', crops: ['#9cbf5e', '#b5c96c', '#7da850', '#8a6a46'], wood: '#3f7334', roof: ['#8a5a3c', '#6f4a34', '#c4553b'] },
    savanna: { kind: 'savanna', crops: ['#d8be72', '#c8a75a', '#b9a05a', '#a8b062'], wood: '#7f8e46', roof: ['#b5653e', '#d9b48a', '#8c5a3a'] },
    desert: { kind: 'desert', crops: ['#6faa4a', '#7fb552', '#8cbf5c'], wood: '#5f8f44', roof: ['#efe3cc', '#e2cfae', '#d9b48a'] },
    snow: { kind: 'snow', crops: ['#f6f8fb', '#eef2f7', '#e6ecf3'], wood: '#3d5e48', roof: ['#5a4a44', '#7a3f36', '#4a4e58'] },
    jungle: { kind: 'jungle', crops: ['#8fbf5a', '#a3c768', '#7aa84e'], wood: '#2f6e2c', roof: ['#b5653e', '#c9a46a', '#6f5a44'] },
    island: { kind: 'islands', crops: ['#9fd06c', '#87c45c'], wood: '#4c8f3c', roof: ['#f2efe8', '#e47b5a', '#5aa0c8'] },
    city: { kind: 'city', crops: ['#a9c65c', '#cbb65a', '#86b24e', '#bcd57c'], wood: '#4f7f3a', roof: ['#c4553b', '#9a9590', '#b9b2a8', '#7d7a76', '#d8d2c8'] }
  };

  // where the sea is: the island world's open sea round its islands, the seaside's north of its wavy shore
  function seaOf(o, R) {
    function rr(a, b) { return a + R() * (b - a); }
    var islets = [], coastAt = null, sea = function () { return false; };
    if (o.world === 'island') {
      islets.push({ x: 0, z: 0, r: o.isle || 140, k: 0 });
      for (var n = 0; n < 7; n++) {
        var a = rr(0, TAU), d = rr(2200, 10500);
        islets.push({ x: Math.cos(a) * d, z: Math.sin(a) * d, r: rr(180, 900), k: rr(0, 6) });
      }
      sea = function (x, z) {
        for (var i = 0; i < islets.length; i++) {
          var s = islets[i], dx = x - s.x, dz = z - s.z, an = Math.atan2(dz, dx);
          if (Math.hypot(dx, dz) < s.r * (1 + 0.22 * Math.sin(an * 3 + s.k) + 0.12 * Math.sin(an * 7 + s.k * 2))) return false;
        }
        return true;
      };
    } else if (typeof o.coast === 'number') {
      coastAt = function (x) {                         // (always north of the farm's own straight beach)
        var wob = Math.min(1, Math.max(0, (Math.abs(x) - 150) / 500));
        return o.coast - wob * (150 + 60 * Math.sin(x / 700) + 80 * Math.sin(x / 2300 + 1.3));
      };
      sea = function (x, z) { return z < coastAt(x); };
    }
    return { sea: sea, islets: islets, coastAt: coastAt };
  }
  function seedOf(o) { return rnd(hash((STYLE[o.world] ? o.world : 'classic') + '|' + (o.seed || 'nevet'))); }

  function make(o) {
    o = o || {};
    var world = STYLE[o.world] ? o.world : 'classic', st = STYLE[world], kind = st.kind;
    var ground = (o.ground && o.ground.length === 3) ? o.ground : ['#8cc76a', '#79b85a', '#a3d27a'];
    var R = seedOf(o), clear = o.clear || 700;
    var cv = document.createElement('canvas'); cv.width = cv.height = SIZE;
    var g = cv.getContext('2d');
    function rr(a, b) { return a + R() * (b - a); }
    function pick(list) { return list[Math.floor(R() * list.length)]; }
    function far(x, z, m) { return Math.hypot(x, z) > m; }

    var S = seaOf(o, R), sea = S.sea, islets = S.islets, coastAt = S.coastAt;

    // ---------------------------------------------------------------- the ground, with big soft patches
    g.fillStyle = ground[1]; g.fillRect(0, 0, SIZE, SIZE);
    for (var i = 0; i < 90; i++) {
      var bx = rr(0, SIZE), by = rr(0, SIZE), br = rr(90, 320);
      var gr = g.createRadialGradient(bx, by, 0, bx, by, br), pc = pick([[ground[0], 0], [ground[2], 0], [ground[1], -0.08], [ground[1], 0.08]]);
      gr.addColorStop(0, rgb(pc[0], pc[1], 0.22)); gr.addColorStop(1, rgb(pc[0], pc[1], 0));
      g.fillStyle = gr; g.fillRect(bx - br, by - br, br * 2, br * 2);
    }

    // ---------------------------------------------------------------- pieces
    function blob(x, z, rad, fill, jag) {               // an irregular patch (a wood, a lake, a clearing)
      var k = 28, jg = jag || 0.3, h2 = [rr(0, TAU), rr(0, TAU), rr(0, TAU), rr(0, TAU)], am = [rr(0.2, 1), rr(0.2, 1), rr(0, 0.6), rr(0, 0.4)];
      g.beginPath();
      for (var j = 0; j <= k; j++) {
        var an = j / k * TAU, rq = rad * (1 + jg * 0.55 * (am[0] * Math.sin(an * 2 + h2[0]) + am[1] * Math.sin(an * 3 + h2[1]) + am[2] * Math.sin(an * 5 + h2[2]) + am[3] * Math.sin(an * 7 + h2[3])));
        var px = P(x + Math.cos(an) * rq), pz = P(z + Math.sin(an) * rq);
        if (j) g.lineTo(px, pz); else g.moveTo(px, pz);
      }
      g.closePath(); g.fillStyle = fill; g.fill();
    }
    function speckle(x, z, rad, n, cols, size) {        // tree tops, bushes, palms
      for (var j = 0; j < n; j++) {
        var an = rr(0, TAU), rq = Math.sqrt(R()) * rad, sx = x + Math.cos(an) * rq, sz = z + Math.sin(an) * rq;
        if (sea(sx, sz) || !far(sx, sz, clear)) continue;
        g.fillStyle = pick(cols); g.beginPath(); g.arc(P(sx), P(sz), rr(0.6, size || 1.6), 0, TAU); g.fill();
      }
    }
    function wood(x, z, rad) {
      blob(x, z, rad, st.wood, 0.35);
      speckle(x, z, rad * 0.95, Math.min(260, rad / 6), [rgb(st.wood, -0.25), rgb(st.wood, 0.18), rgb(st.wood, -0.1)], 1.7);
    }
    function fieldsAt(cx, cz, rad, cell, crops) {       // a farming district: a rotated grid of fields
      var ang = rr(0, Math.PI), ca = Math.cos(ang), sa = Math.sin(ang), n = Math.ceil(rad * 2 / cell);
      for (var a = 0; a < n; a++) {
        for (var b = 0; b < n; b++) {
          var u = (a - n / 2 + 0.5) * cell, v = (b - n / 2 + 0.5) * cell;
          var x = cx + u * ca - v * sa, z = cz + u * sa + v * ca;
          if (Math.hypot(u, v) > rad * (0.7 + 0.3 * Math.sin(Math.atan2(v, u) * 3 + rad))) continue;
          if (sea(x, z) || !far(x, z, clear * 1.15)) continue;
          var w = cell * rr(0.82, 0.96) / MPP, h = cell * rr(0.55, 0.96) / MPP, col = pick(crops), kindF = R();
          g.save(); g.translate(P(x), P(z)); g.rotate(ang);
          g.fillStyle = col; g.fillRect(-w / 2, -h / 2, w, h);
          if (kindF < 0.12) {                           // an orchard: rows of trees
            g.fillStyle = rgb(st.wood, -0.1, 0.85);
            for (var ty = -h / 2 + 1; ty < h / 2; ty += 2.2) for (var tx = -w / 2 + 1; tx < w / 2; tx += 2.2) g.fillRect(tx, ty, 1.1, 1.1);
          } else if (kindF < 0.3) {                     // ploughed or planted in lines
            g.strokeStyle = rgb(col.charAt(0) === '#' ? col : '#8d6b47', -0.14, 0.7); g.lineWidth = 0.6;
            for (var ly = -h / 2 + 0.8; ly < h / 2; ly += 1.6) { g.beginPath(); g.moveTo(-w / 2, ly); g.lineTo(w / 2, ly); g.stroke(); }
          }
          g.strokeStyle = rgb(st.wood, -0.05, 0.35); g.lineWidth = 0.7; g.strokeRect(-w / 2, -h / 2, w, h);   // hedges between fields
          g.restore();
        }
      }
    }
    function randomPoint(minR, maxR) {
      for (var t = 0; t < 40; t++) {
        var an = rr(0, TAU), d = rr(minR, maxR), x = Math.cos(an) * d, z = Math.sin(an) * d;
        if (!sea(x, z)) return [x, z];
      }
      return null;
    }
    function wander(x, z, heading, steps, len, turn, avoid) {   // a winding line: a river or a road
      var pts = [[x, z]];
      for (var s = 0; s < steps; s++) {
        heading += rr(-turn, turn);
        if (avoid) {                                  // (keep off the farm itself)
          var dd = Math.hypot(x, z);
          if (dd < avoid * 1.6) heading += (Math.atan2(z, x) - heading) * 0.35 * (1 - dd / (avoid * 1.6));
        }
        x += Math.cos(heading) * len; z += Math.sin(heading) * len;
        pts.push([x, z]);
        if (Math.abs(x) > 13000 || Math.abs(z) > 13000) break;
      }
      return pts;
    }
    function stroke(pts, width, col) {
      g.beginPath();
      pts.forEach(function (p, j) { if (j) g.lineTo(P(p[0]), P(p[1])); else g.moveTo(P(p[0]), P(p[1])); });
      g.lineWidth = width; g.strokeStyle = col; g.lineCap = 'round'; g.lineJoin = 'round'; g.stroke();
    }
    function edgeStart() {
      var side = Math.floor(R() * 4), t = rr(-9000, 9000);
      return [[t, -12500, Math.PI / 2], [12500, t, Math.PI], [t, 12500, -Math.PI / 2], [-12500, t, 0]][side];
    }
    function river(width, col) {
      var s = edgeStart(), pts = wander(s[0], s[1], s[2], 260, 110, 0.35, clear * 1.4);
      stroke(pts, width + 3, rgb(st.wood, 0.1, 0.55));
      stroke(pts, width, col);
      return pts;
    }
    function lake(x, z, rad, col) { blob(x, z, rad + 40, rgb(ground[0], 0.12), 0.3); blob(x, z, rad, col, 0.3); }
    var roads = [];
    function road(a, b, width, col) {                 // from a to b, gently bending
      var pts = [a], steps = Math.max(2, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 400));
      var nx = -(b[1] - a[1]), nz = b[0] - a[0], nl = Math.hypot(nx, nz) || 1, bend = rr(-0.12, 0.12);
      for (var j = 1; j < steps; j++) {
        var t = j / steps, s = Math.sin(t * Math.PI) * bend * nl;
        pts.push([a[0] + (b[0] - a[0]) * t + nx / nl * s + rr(-40, 40), a[1] + (b[1] - a[1]) * t + nz / nl * s + rr(-40, 40)]);
      }
      pts.push(b);
      stroke(pts, width + 1.2, 'rgba(90,80,60,0.35)');
      stroke(pts, width, col);
      roads.push(pts);
      return pts;
    }
    function village(x, z, n, rad) {
      blob(x, z, rad * 0.8, rgb(ground[1], 0.08, 0.6), 0.25);
      for (var j = 0; j < n; j++) {
        var an = rr(0, TAU), d = Math.pow(R(), 0.7) * rad, hx = x + Math.cos(an) * d, hz = z + Math.sin(an) * d;
        if (sea(hx, hz) || !far(hx, hz, clear * 1.2)) continue;
        var w = rr(1, 2.4), h = rr(1, 2);
        g.save(); g.translate(P(hx), P(hz)); g.rotate(rr(0, Math.PI));
        g.fillStyle = 'rgba(0,0,0,0.25)'; g.fillRect(-w / 2 + 0.5, -h / 2 + 0.5, w, h);
        g.fillStyle = pick(st.roof); g.fillRect(-w / 2, -h / 2, w, h);
        g.restore();
      }
    }

    function pivot(x, z, rad) {                       // a round field, watered from the middle
      g.fillStyle = pick(st.crops); g.beginPath(); g.arc(P(x), P(z), rad / MPP, 0, TAU); g.fill();
      g.strokeStyle = 'rgba(60,90,40,0.5)'; g.lineWidth = 0.8; g.beginPath(); g.moveTo(P(x), P(z)); g.lineTo(P(x) + rad / MPP, P(z)); g.stroke();
    }

    // ---------------------------------------------------------------- close round the farm: the neighbours
    // (their fields, a farmstead or two, a pond and a copse, so there's something to see as soon as you rise)
    var j2, spots = [];
    if (kind !== 'islands' && kind !== 'city') {
      for (j2 = 0; j2 < 8; j2++) {
        var na = j2 / 8 * TAU + rr(-0.3, 0.3), nd = clear * rr(1.7, 4.2), nx = Math.cos(na) * nd, nz = Math.sin(na) * nd;
        if (sea(nx, nz)) continue;
        if (kind === 'desert') pivot(nx, nz, rr(90, 200));
        else if (kind === 'jungle') fieldsAt(nx, nz, rr(120, 260), rr(40, 80), st.crops);
        else fieldsAt(nx, nz, rr(200, 480), rr(45, 120), kind === 'snow' ? st.crops : st.crops.concat([ground[0]]));
      }
      if (kind !== 'desert') {
        for (j2 = 0; j2 < 3; j2++) { var wa = rr(0, TAU), wd = clear * rr(2, 4.6); if (!sea(Math.cos(wa) * wd, Math.sin(wa) * wd)) wood(Math.cos(wa) * wd, Math.sin(wa) * wd, rr(70, 190)); }
        var pa = rr(0, TAU), pd = clear * rr(2.2, 3.6);
        if (!sea(Math.cos(pa) * pd, Math.sin(pa) * pd)) lake(Math.cos(pa) * pd, Math.sin(pa) * pd, rr(35, 80), kind === 'snow' ? '#cfe3f2' : '#4f93c6');
      }
      for (j2 = 0; j2 < 4; j2++) { var fa = rr(0, TAU), fd = clear * rr(1.9, 4.5); if (!sea(Math.cos(fa) * fd, Math.sin(fa) * fd)) village(Math.cos(fa) * fd, Math.sin(fa) * fd, Math.round(rr(3, 7)), 40); }
    }

    // ---------------------------------------------------------------- the land, by the world
    if (kind === 'fields' || kind === 'woods' || kind === 'savanna' || kind === 'city' || kind === 'snow') {
      var nd = { fields: 46, woods: 16, savanna: 14, city: 22, snow: 18 }[kind];
      for (j2 = 0; j2 < nd; j2++) {
        var fp = randomPoint(kind === 'city' ? 5200 : clear * 1.6, 12500);
        if (fp) fieldsAt(fp[0], fp[1], rr(700, 2300), rr(140, 420), kind === 'snow' ? st.crops : st.crops.concat([ground[0], ground[2]]));
      }
    }
    if (kind === 'fields' || kind === 'woods' || kind === 'snow' || kind === 'city') {
      var nw = { fields: 30, woods: 85, snow: 60, city: 14 }[kind];
      for (j2 = 0; j2 < nw; j2++) {
        var wp = randomPoint(kind === 'city' ? 5200 : clear * 1.5, 13000);
        if (wp) wood(wp[0], wp[1], rr(kind === 'woods' ? 400 : 200, kind === 'woods' ? 1600 : 900));
      }
    }
    if (kind === 'savanna') {
      speckle(0, 0, 12500, 5200, ['#6f7c3c', '#7f8e46', '#5f6c34'], 1.4);     // acacias
      for (j2 = 0; j2 < 40; j2++) { var sp = randomPoint(clear * 1.5, 12500); if (sp) blob(sp[0], sp[1], rr(150, 600), 'rgba(196,160,96,0.45)', 0.4); }
    }
    if (kind === 'jungle') {
      speckle(0, 0, 12500, 16000, [rgb(st.wood, -0.25), rgb(st.wood, 0.12), rgb(st.wood, -0.05), '#3f8a34', '#2a5c26'], 2.4);
      for (j2 = 0; j2 < 9; j2++) { var cp = randomPoint(clear * 1.8, 11000); if (cp) fieldsAt(cp[0], cp[1], rr(300, 700), rr(90, 200), st.crops); }
    }
    if (kind === 'desert') {
      var dang = rr(0, Math.PI);
      for (j2 = 0; j2 < 520; j2++) {                   // dunes in long rows
        var dx2 = rr(-12500, 12500), dz2 = rr(-12500, 12500);
        if (!far(dx2, dz2, clear * 1.3)) continue;
        g.save(); g.translate(P(dx2), P(dz2)); g.rotate(dang + rr(-0.15, 0.15));
        g.fillStyle = R() < 0.5 ? rgb(ground[2], 0.15, 0.5) : rgb(ground[1], -0.12, 0.45);
        g.beginPath(); g.ellipse(0, 0, rr(40, 130), rr(3, 8), 0, 0, TAU); g.fill(); g.restore();
      }
      for (j2 = 0; j2 < 22; j2++) {                    // green circles, watered from the middle
        var pp = randomPoint(clear * 1.8, 12000); if (!pp) continue;
        pivot(pp[0], pp[1], rr(200, 420));
      }
      for (j2 = 0; j2 < 6; j2++) {                     // oases with date palms
        var op = randomPoint(clear * 2, 11000); if (!op) continue;
        lake(op[0], op[1], rr(60, 160), '#4f9fc4');
        speckle(op[0], op[1], rr(300, 600), 160, ['#4f7f34', '#6f9a3c', '#3d6a2a'], 1.6);
      }
    }
    if (kind === 'city') {                              // streets and blocks out to about 6 km, then suburbs
      var ca2 = Math.cos(0.32), sa2 = Math.sin(0.32), block = 170;
      for (var a2 = -40; a2 <= 40; a2++) {
        for (var b2 = -40; b2 <= 40; b2++) {
          var u2 = a2 * block, v2 = b2 * block, x2 = u2 * ca2 - v2 * sa2, z2 = u2 * sa2 + v2 * ca2, rq2 = Math.hypot(x2, z2);
          if (rq2 < clear * 1.1 || rq2 > 4200 + 700 * Math.sin(Math.atan2(z2, x2) * 3 + 1) + 400 * Math.sin(Math.atan2(z2, x2) * 5)) continue;
          g.save(); g.translate(P(x2), P(z2)); g.rotate(0.32);
          var bw = (block - 24) / MPP;
          if (R() < 0.12) { g.fillStyle = rgb(st.wood, 0.15); g.fillRect(-bw / 2, -bw / 2, bw, bw); speckle(x2, z2, block * 0.4, 14, [rgb(st.wood, -0.2)], 1.3); }
          else {
            g.fillStyle = '#a7a39c'; g.fillRect(-bw / 2, -bw / 2, bw, bw);
            for (var q = 0; q < 6; q++) {
              var qw = rr(2, bw * 0.45), qh = rr(2, bw * 0.45);
              g.fillStyle = 'rgba(0,0,0,0.3)'; g.fillRect(rr(-bw / 2, bw / 2 - qw) + 0.6, rr(-bw / 2, bw / 2 - qh) + 0.6, qw, qh);
              g.fillStyle = pick(st.roof); g.fillRect(rr(-bw / 2, bw / 2 - qw), rr(-bw / 2, bw / 2 - qh), qw, qh);
            }
          }
          g.restore();
        }
      }
      for (var av = 0; av < 3; av++) {                   // the avenues
        var aa = 0.32 + av * Math.PI / 3;
        stroke([[-Math.cos(aa) * 5200, -Math.sin(aa) * 5200], [Math.cos(aa) * 5200, Math.sin(aa) * 5200]], 2.2, '#cfcac0');
      }
      for (j2 = 0; j2 < 30; j2++) { var sb = randomPoint(4800, 11500); if (sb) village(sb[0], sb[1], 70, rr(250, 600)); }
    }
    if (kind === 'islands') {                           // the open sea, the islands and their beaches and reefs
      g.fillStyle = '#226f9c'; g.fillRect(0, 0, SIZE, SIZE);
      for (j2 = 0; j2 < 120; j2++) {
        var wx = rr(0, SIZE), wy = rr(0, SIZE), wr = rr(30, 160), wg = g.createRadialGradient(wx, wy, 0, wx, wy, wr);
        wg.addColorStop(0, R() < 0.5 ? 'rgba(24,80,120,0.35)' : 'rgba(46,130,170,0.3)'); wg.addColorStop(1, 'rgba(0,0,0,0)');
        g.fillStyle = wg; g.fillRect(wx - wr, wy - wr, wr * 2, wr * 2);
      }
      islets.forEach(function (s, k) {
        var sr = s.r;
        g.save();
        blob(s.x, s.z, sr * 2.1, 'rgba(70,190,210,0.55)', 0.25);     // the shallows
        blob(s.x, s.z, sr * 1.45, 'rgba(110,215,220,0.7)', 0.22);
        g.restore();
        if (!k) return;                                // (the farm's own island is the farm's)
        blob(s.x, s.z, sr * 1.08, '#efdca8', 0.22);
        blob(s.x, s.z, sr * 0.85, ground[1], 0.25);
        speckle(s.x, s.z, sr * 0.75, sr / 4, ['#4c8f3c', '#3d7a30', '#6aa84a'], 1.6);
        if (sr > 500) village(s.x + sr * 0.3, s.z, 30, sr * 0.3);
      });
    }

    // rivers, lakes, roads and villages (not in the desert, the city's streets or the open sea)
    if (kind !== 'islands' && kind !== 'desert') {
      var water = kind === 'snow' ? '#cfe3f2' : kind === 'jungle' ? '#8a8a55' : '#4f93c6';
      var rivers = kind === 'jungle' ? 2 : 1 + (R() < 0.5 ? 1 : 0);
      for (j2 = 0; j2 < rivers; j2++) river(kind === 'jungle' ? 7 : rr(3, 5), water);
      var lakes = { fields: 5, woods: 8, savanna: 3, snow: 9, jungle: 3, city: 2 }[kind] || 3;
      for (j2 = 0; j2 < lakes; j2++) { var lp = randomPoint(clear * 2.2, 12000); if (lp) lake(lp[0], lp[1], rr(150, 650), water); }
    }
    if (kind !== 'islands') {
      var roadCol = kind === 'snow' ? '#d9dde3' : kind === 'desert' ? '#cbb796' : '#dcd3bf';
      var ma = rr(0, Math.PI), off = rr(1600, 3200) * (R() < 0.5 ? -1 : 1);
      var mx = -Math.sin(ma) * off, mz = Math.cos(ma) * off;
      road([mx - Math.cos(ma) * 14000, mz - Math.sin(ma) * 14000], [mx + Math.cos(ma) * 14000, mz + Math.sin(ma) * 14000], 2.3, roadCol);
      var towns = kind === 'city' ? 4 : kind === 'desert' ? 4 : 8;
      for (j2 = 0; j2 < towns; j2++) {
        var tp = randomPoint(clear * 2.5, 11500); if (!tp) continue;
        spots.push(tp);
        var main = roads[0], best = main[0], bd = 1e9;
        main.forEach(function (p) { var dq = Math.hypot(p[0] - tp[0], p[1] - tp[1]); if (dq < bd) { bd = dq; best = p; } });
        road(tp, best, 1.4, roadCol);
      }
      var an2 = rr(0, TAU);                             // the lane to the farm (its gate is the end of it)
      var lane = [Math.cos(an2) * clear * 1.25, Math.sin(an2) * clear * 1.25];
      if (!sea(lane[0], lane[1])) {
        var mb = roads[0][0], bd2 = 1e9;
        roads[0].forEach(function (p) { var dq = Math.hypot(p[0] - lane[0], p[1] - lane[1]); if (dq < bd2) { bd2 = dq; mb = p; } });
        road(lane, mb, 1.2, kind === 'snow' ? '#e2e6ec' : '#c8b48a');
      }
      spots.forEach(function (tp2) { village(tp2[0], tp2[1], kind === 'city' ? 60 : Math.round(rr(50, 140)), rr(180, 450)); });
      for (j2 = 0; j2 < 40; j2++) { var fs = randomPoint(clear * 1.8, 12500); if (fs) village(fs[0], fs[1], Math.round(rr(2, 6)), 40); }   // farmsteads
    }

    // the seaside's sea, its beach and its waves
    if (coastAt && kind !== 'islands') {
      g.beginPath(); g.moveTo(0, 0);
      for (var sx = -12500; sx <= 12500; sx += 60) g.lineTo(P(sx), P(Math.max(-13000, Math.min(13000, coastAt(sx)))));
      g.lineTo(SIZE, 0); g.closePath();
      var sg = g.createLinearGradient(0, P(o.coast), 0, 0);
      sg.addColorStop(0, '#59b6df'); sg.addColorStop(0.08, '#3d97c9'); sg.addColorStop(1, '#25628f');
      g.fillStyle = sg; g.fill();
      g.lineWidth = 5; g.strokeStyle = '#f0dcaa'; g.stroke();
      g.lineWidth = 1.5; g.strokeStyle = 'rgba(255,255,255,0.7)'; g.stroke();
    }

    // the farm's own land in the middle stays the farm's
    g.globalCompositeOperation = 'destination-out';
    var cg = g.createRadialGradient(HALF, HALF, clear / MPP, HALF, HALF, clear * 1.45 / MPP);
    cg.addColorStop(0, 'rgba(0,0,0,1)'); cg.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = cg; g.fillRect(0, 0, SIZE, SIZE);
    g.globalCompositeOperation = 'source-over';
    return { canvas: cv, km: KM, sea: sea, ground: ground[0], clear: clear };
  }

  root.NevetLand = { make: make, sea: function (o) { return seaOf(o || {}, seedOf(o || {})).sea; }, hash: hash, KM: KM, SIZE: SIZE };
})(typeof window !== 'undefined' ? window : this);
