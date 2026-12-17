/* farm-space.js - zoom out of the farm and keep going: up through the clouds, where planes fly, where the sky turns
 * dark, the edge of space and the space station's height, then the whole of Planet Nevet (a planet of its own, with
 * a ring, home of this Nevet and one day of every linked one), its Moon, the Sun and the planets where they really are
 * right now, the whole Solar System, the nearest stars and the Milky Way. The farm (farm3d.js) hands over inside the clouds, and takes back on
 * the way in.
 *
 * Up to the clouds everything is at its real size (a metre of the farm is a metre here), so the climb carries on
 * smoothly; further out each step of zoom goes further, and sizes and distances are squeezed so everything can be
 * seen (the labels give the real numbers). Planet Nevet's map is made here (planetMap), from this Nevet's name: its
 * own seas and continents in Nevet's colours, the farm on land that fits its world. The land round the farm is
 * farm-land.js's picture, the same one the farm lays round itself. The Sun lights the planet as it does right now, so
 * the night side is where it's night.
 *
 *   var space = NevetSpace.create(renderer, { lat, lng, here, world, nodes, land, ground, inner })
 *       (no lat/lng: guessed from the time zone; nodes: other Nevets [{ name, lat, lng }], linked to this one)
 *   space.frame(dist, dir, aspect, date) draws, for the farm camera's distance `dist` (farm metres, AT and beyond) and
 *       its direction from its target `dir` (farm axes: x east, y up, z south); returns { level, label, sub, D, alt }
 *   NevetSpace.below(dist, height, here)   the label while the farm itself is still drawn (over the farm, the clouds)
 *   NevetSpace.AT, NevetSpace.MAX, NevetSpace.distFor(level)   the farm distances where space starts, ends, and each level
 *   NevetSpace.astro                                          the sky's arithmetic (the tests check it)
 */
(function (root) {
  'use strict';
  var THREE = root.THREE;
  var PI = Math.PI, TAU = PI * 2, RAD = PI / 180;
  var R_M = 6371000;                    // the planet's radius in metres (in space units it's 1)
  var AT = 2600;                        // the farm camera's distance where space takes over (inside the clouds)
  var DA = AT / R_M, DMAX = 6e6, MAX = 7.2e6;
  var XM = Math.log(MAX / AT), BETA = (Math.log(DMAX / DA) - XM) / (XM * XM);
  function spaceD(dist) {               // farm metres -> space units: the real size up to AT, then each step goes further
    if (dist <= AT) return dist / R_M;
    var x = Math.log(dist / AT);
    return DA * Math.exp(x + BETA * x * x);
  }
  function farmDist(D) {
    if (D <= DA) return D * R_M;
    return AT * Math.exp((-1 + Math.sqrt(1 + 4 * BETA * Math.log(D / DA))) / (2 * BETA));
  }
  var AU = 400;                         // the Earth's orbit, in space units (Earth radius 1); the other orbits ~ sqrt(a)
  function orbitR(au) { return AU * Math.sqrt(au); }
  var LEVELS = [                        // [from D, id, label]; the first two are still the farm's own scene
    [250 / R_M, 'over', 'Over the farm'], [1600 / R_M, 'clouds', 'Into the clouds'], [7.06e-4, 'high', 'Above the clouds'],
    [7.6e-3, 'dark', 'The sky turns dark'], [0.035, 'edge', 'The edge of space'], [0.12, 'orbit', 'Where the space station flies'],
    [0.45, 'planet', 'Planet Nevet'], [12, 'moon', 'Planet Nevet and the Moon'], [250, 'inner', 'The inner planets'],
    [2500, 'solar', 'The Solar System'], [2.4e4, 'stars', 'Among the stars'], [8e5, 'galaxy', 'The Milky Way']];
  var GO = { over: 1e-4, clouds: 3.6e-4, high: 4.5e-3, dark: 0.016, edge: 0.05, orbit: 0.15, planet: 4.2, moon: 95, inner: 1000,
             solar: 9000, stars: 9e4, galaxy: 5.4e6 };
  function levelAt(D) { var lv = null; for (var i = 0; i < LEVELS.length; i++) if (D >= LEVELS[i][0]) lv = LEVELS[i]; return lv; }
  function height(km) { return km < 1 ? Math.round(km * 100) * 10 + ' m' : km < 20 ? km.toFixed(1) + ' km' : fmt(km) + ' km'; }
  function below(dist, h, here) {       // the label while the farm is still drawn: h is the camera's height in metres
    var lv = levelAt(dist / R_M);
    if (!lv) return null;
    var up = 'About ' + height(Math.max(0, h) / 1000) + ' up';
    return { level: lv[1], label: lv[2], sub: lv[1] === 'over' ? up + ' · ' + (here || 'the farm') + ' and the land all round' : up + ' · low clouds float 1 to 3 km up' };
  }

  // ---------------------------------------------------------------- the arithmetic of the sky
  function jd(date) { return date.getTime() / 86400000 + 2440587.5; }
  // the planets' mean orbits (JPL's approximate elements, 1800-2050): a, e, I, L, long. perihelion, long. node; and per century
  var EL = {
    mercury: [0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593, 0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081],
    venus:   [0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255, 0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418],
    earth:   [1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0, 0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0],
    mars:    [1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891, 0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343],
    jupiter: [5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909, -0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106],
    saturn:  [9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448, -0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794],
    uranus:  [19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503, -0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589],
    neptune: [30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574, 0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664]
  };
  function helio(name, J) {             // heliocentric ecliptic x, y, z (AU)
    var p = EL[name], T = (J - 2451545) / 36525;
    var a = p[0] + p[6] * T, e = p[1] + p[7] * T, I = (p[2] + p[8] * T) * RAD, L = p[3] + p[9] * T, w = p[4] + p[10] * T, O = (p[5] + p[11] * T) * RAD;
    var M = ((L - w) % 360) * RAD, om = (w * RAD) - O, E = M + e * Math.sin(M);
    for (var k = 0; k < 6; k++) E -= (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
    var xp = a * (Math.cos(E) - e), yp = a * Math.sqrt(1 - e * e) * Math.sin(E);
    var co = Math.cos(om), so = Math.sin(om), cO = Math.cos(O), sO = Math.sin(O), cI = Math.cos(I), sI = Math.sin(I);
    return [(co * cO - so * sO * cI) * xp + (-so * cO - co * sO * cI) * yp,
            (co * sO + so * cO * cI) * xp + (-so * sO + co * cO * cI) * yp,
            (so * sI) * xp + (co * sI) * yp];
  }
  function moon(J) {                    // the Moon seen from the Earth: ecliptic longitude and latitude (degrees)
    var d = J - 2451545, M = (134.963 + 13.064993 * d) * RAD, F = (93.272 + 13.229350 * d) * RAD;
    return { lon: ((218.316 + 13.176396 * d + 6.289 * Math.sin(M)) % 360 + 360) % 360, lat: 5.128 * Math.sin(F) };
  }
  function sunLon(J) {                  // the Sun's ecliptic longitude seen from the Earth (degrees)
    var e = helio('earth', J);
    return ((Math.atan2(-e[1], -e[0]) / RAD) % 360 + 360) % 360;
  }
  function era(J) { return TAU * (((0.7790572732640 + 1.00273781191135448 * (J - 2451545)) % 1 + 1) % 1); }   // the Earth's turn
  function phaseName(J) {
    var el = ((moon(J).lon - sunLon(J)) % 360 + 360) % 360;
    var names = ['New moon', 'Waxing crescent', 'First quarter', 'Waxing gibbous', 'Full moon', 'Waning gibbous', 'Last quarter', 'Waning crescent'];
    return names[Math.floor(((el + 22.5) % 360) / 45)];
  }
  function w(v) { return new THREE.Vector3(v[0], v[2], -v[1]); }        // ecliptic (x, y, z) -> the scene (y is ecliptic north)
  function fromLonLat(lon, lat) {
    var l = lon * RAD, b = lat * RAD;
    return w([Math.cos(b) * Math.cos(l), Math.cos(b) * Math.sin(l), Math.sin(b)]);
  }

  // ---------------------------------------------------------------- little pictures
  function canvas(wd, ht, draw) { var c = document.createElement('canvas'); c.width = wd; c.height = ht; draw(c.getContext('2d'), wd, ht); return c; }
  function rnd(seed) { return function () { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }; }
  function cloudsTex() {
    var R = rnd(7);
    return new THREE.CanvasTexture(canvas(1024, 512, function (g, W, H) {
      for (var i = 0; i < 420; i++) {
        var band = R(), lat = band < 0.45 ? (R() - 0.5) * 0.25 : (band < 0.75 ? 0.28 + R() * 0.18 : -0.28 - R() * 0.18);
        var x = R() * W, y = H * (0.5 - lat), r = 6 + R() * 26;
        for (var k = 0; k < 3; k++) {
          var gr = g.createRadialGradient(x + k * r * 0.8, y, 0, x + k * r * 0.8, y, r);
          gr.addColorStop(0, 'rgba(255,255,255,' + (0.5 + R() * 0.35) + ')'); gr.addColorStop(1, 'rgba(255,255,255,0)');
          g.fillStyle = gr; g.fillRect(x + k * r * 0.8 - r, y - r, r * 2, r * 2);
        }
      }
    }));
  }
  function moonTex() {
    var R = rnd(3);
    return new THREE.CanvasTexture(canvas(512, 256, function (g, W, H) {
      g.fillStyle = '#b8b6b0'; g.fillRect(0, 0, W, H);
      for (var i = 0; i < 9; i++) { g.fillStyle = 'rgba(90,92,96,0.35)'; g.beginPath(); g.ellipse(R() * W, H * (0.3 + R() * 0.4), 20 + R() * 50, 14 + R() * 30, R() * 3, 0, TAU); g.fill(); }
      for (var j = 0; j < 160; j++) {
        var x = R() * W, y = R() * H, r = 1.5 + Math.pow(R(), 3) * 14;
        g.fillStyle = 'rgba(70,70,74,0.35)'; g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill();
        g.strokeStyle = 'rgba(235,235,230,0.45)'; g.lineWidth = 1; g.beginPath(); g.arc(x - 0.6, y - 0.6, r, PI * 0.9, PI * 1.9); g.stroke();
      }
    }));
  }
  function bandsTex(cols) {
    return new THREE.CanvasTexture(canvas(256, 128, function (g, W, H) {
      for (var y = 0; y < H; y++) { g.fillStyle = cols[Math.floor((Math.sin(y * 0.35) * 0.5 + 0.5 + Math.sin(y * 0.09) * 0.3) * (cols.length - 1) + 0.3) % cols.length]; g.fillRect(0, y, W, 1); }
    }));
  }
  function glowTex(inner, outer) {
    return new THREE.CanvasTexture(canvas(128, 128, function (g, W) {
      var gr = g.createRadialGradient(W / 2, W / 2, 0, W / 2, W / 2, W / 2);
      gr.addColorStop(0, inner); gr.addColorStop(0.25, inner.replace(/[\d.]+\)$/, '0.55)')); gr.addColorStop(1, outer);
      g.fillStyle = gr; g.fillRect(0, 0, W, W);
    }));
  }
  function label(text, opts) {          // a name that stays the same size on the screen
    opts = opts || {};
    var px = opts.small ? 24 : 30, pad = 12, c = document.createElement('canvas'), g = c.getContext('2d');
    g.font = '700 ' + px + 'px -apple-system, Segoe UI, Roboto, sans-serif';
    var tw = Math.ceil(g.measureText(text).width);
    c.width = tw + pad * 2; c.height = px + pad * 1.6;
    g = c.getContext('2d'); g.font = '700 ' + px + 'px -apple-system, Segoe UI, Roboto, sans-serif';
    g.fillStyle = opts.bg || 'rgba(10, 16, 32, 0.62)';
    var r = c.height / 2; g.beginPath(); g.moveTo(r, 0); g.arcTo(c.width, 0, c.width, c.height, r); g.arcTo(c.width, c.height, 0, c.height, r);
    g.arcTo(0, c.height, 0, 0, r); g.arcTo(0, 0, c.width, 0, r); g.fill();
    g.fillStyle = opts.color || '#fff'; g.textBaseline = 'middle'; g.fillText(text, pad, c.height / 2 + 1);
    var s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false }));
    var hgt = opts.small ? 0.027 : 0.034; s.scale.set(hgt * c.width / c.height, hgt, 1);
    s.center.set(0.5, opts.below ? 1.4 : -0.5); s.renderOrder = 20;
    return s;
  }
  function dot(color, px) {
    var g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0], 3));
    return new THREE.Points(g, new THREE.PointsMaterial({ color: color, size: px, sizeAttenuation: false, transparent: true, depthWrite: false }));
  }
  function ringLine(r, color, n) {
    var pts = [];
    for (var i = 0; i < n; i++) { var a = i / n * TAU; pts.push(Math.cos(a) * r, 0, Math.sin(a) * r); }
    var g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    return new THREE.LineLoop(g, new THREE.LineBasicMaterial({ color: color, transparent: true, opacity: 0.35, depthWrite: false }));
  }
  function smooth(a, b, x) { var t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); }
  function fmt(n) { return Math.round(n).toLocaleString('en-US'); }

  // ---------------------------------------------------------------- Planet Nevet's map
  // A planet of its own, made in the page from this Nevet's name: seas, made-up continents, hills, lavender mountains
  // with snowy tops and ice at the poles, in Nevet's colours with a pink line round every coast. The farm is on land
  // that fits its world (a desert farm in a desert, an island farm on a little island in the open sea...).
  function noise3(seed) {                             // value noise in 3D (on the sphere: no seams, no squashed poles)
    var R = rnd(seed), perm = new Uint8Array(512), val = new Float32Array(256), i;
    for (i = 0; i < 256; i++) { perm[i] = i; val[i] = R(); }
    for (i = 255; i > 0; i--) { var j = Math.floor(R() * (i + 1)), t = perm[i]; perm[i] = perm[j]; perm[j] = t; }
    for (i = 0; i < 256; i++) perm[i + 256] = perm[i];
    function v(a, b, c) { return val[perm[perm[perm[a & 255] + (b & 255)] + (c & 255)]]; }
    function f(t) { return t * t * (3 - 2 * t); }
    return function (x, y, z) {
      var xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z), u = f(x - xi), w = f(y - yi), s = f(z - zi);
      var a = v(xi, yi, zi) + (v(xi + 1, yi, zi) - v(xi, yi, zi)) * u, b = v(xi, yi + 1, zi) + (v(xi + 1, yi + 1, zi) - v(xi, yi + 1, zi)) * u;
      var c = v(xi, yi, zi + 1) + (v(xi + 1, yi, zi + 1) - v(xi, yi, zi + 1)) * u, d = v(xi, yi + 1, zi + 1) + (v(xi + 1, yi + 1, zi + 1) - v(xi, yi + 1, zi + 1)) * u;
      var ab = a + (b - a) * w, cd = c + (d - c) * w;
      return ab + (cd - ab) * s;
    };
  }
  function hashStr(s) { var h = 2166136261; s = String(s); for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return (Math.abs(h) % 2147483646) + 1; }
  function planetMap(o, lat0, lng0) {
    var W = 1024, H = 512, SEA = 0.55, world = o.world || 'classic', seed = hashStr((o.here || 'Nevet') + '|' + world);
    var n1 = noise3(seed), n2 = noise3(seed * 7 + 3), R = rnd(seed);
    var off = [R() * 50, R() * 50, R() * 50];
    function fbm(n, x, y, z, oct) { var s = 0, a = 0.5, f = 1; for (var k = 0; k < oct; k++) { s += a * n(x * f + off[0], y * f + off[1], z * f + off[2]); a *= 0.5; f *= 2.03; } return s / (1 - Math.pow(0.5, oct)); }
    function unit(la, ln) { var c = Math.cos(la); return [c * Math.cos(ln), Math.sin(la), -c * Math.sin(ln)]; }
    var F = unit(lat0 * RAD, lng0 * RAD);                       // the farm
    var C = world === 'seaside' ? unit((lat0 - 9) * RAD, lng0 * RAD) : F;   // (the seaside: the land is to the south, the sea north)
    var big = world === 'island' ? 0 : 0.5, dry = world === 'desert' ? 0.45 : world === 'savanna' ? 0.25 : 0;
    var wet = world === 'jungle' ? 0.4 : world === 'forest' ? 0.25 : 0, cold = world === 'snow';
    var cv = document.createElement('canvas'); cv.width = W; cv.height = H;
    var g = cv.getContext('2d'), img = g.createImageData(W, H), px = img.data;
    var PAL = { deep: [26, 58, 106], sea: [43, 127, 184], shore: [63, 194, 207], sand: [242, 210, 180], dry: [238, 195, 166],
                grass: [124, 195, 106], lush: [74, 169, 85], hill: [167, 211, 138], rock: [187, 169, 224], snow: [246, 243, 255],
                ice: [238, 240, 255], pink: [255, 111, 174] };
    function mix(a, b, t) { t = Math.max(0, Math.min(1, t)); return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; }
    var E = new Float32Array(W * H), M = new Float32Array(W * H), x, y;
    for (y = 0; y < H; y++) {
      var la = (0.5 - (y + 0.5) / H) * PI;
      for (x = 0; x < W; x++) {
        var ln = ((x + 0.5) / W - 0.5) * TAU, p = unit(la, ln);
        var e = fbm(n1, p[0] * 1.8, p[1] * 1.8, p[2] * 1.8, 6);
        var dF = Math.acos(Math.max(-1, Math.min(1, p[0] * F[0] + p[1] * F[1] + p[2] * F[2])));
        var dC = Math.acos(Math.max(-1, Math.min(1, p[0] * C[0] + p[1] * C[1] + p[2] * C[2])));
        e += big * 0.2 * Math.exp(-Math.pow(dC / 0.5, 2));     // a continent round the farm...
        var flat = Math.exp(-Math.pow(dF / 0.14, 2));          // ...and low, green country right round it (no mountains on the farm)
        if (world !== 'island') e += (SEA + 0.05 + (e - 0.5) * 0.25 - e) * flat * big * 2;
        if (world === 'island') {                       // (open sea all round, and the farm's own little island)
          e -= 0.2 * Math.exp(-Math.pow(dF / 0.5, 2));
          e += (SEA + 0.03 - e) * Math.exp(-Math.pow(dF / 0.02, 2));
        }
        var near = Math.exp(-Math.pow(dF / 0.3, 2));
        E[y * W + x] = e;
        M[y * W + x] = fbm(n2, p[0] * 2.4, p[1] * 2.4, p[2] * 2.4, 4) - dry * near + wet * near - Math.abs(la) * 0.08;
      }
    }
    for (y = 0; y < H; y++) {
      var lat = Math.abs((0.5 - (y + 0.5) / H) * 180);
      for (x = 0; x < W; x++) {
        var i = y * W + x, e2 = E[i], m = M[i], c;
        if (e2 < SEA) {
          var dep = (SEA - e2) / 0.18;
          c = dep < 0.07 ? mix(PAL.shore, PAL.sea, dep / 0.07) : mix(PAL.sea, PAL.deep, Math.pow(dep, 0.7));
          if (lat > 74) c = mix(c, PAL.ice, (lat - 74) / 6);
        } else {
          var h = (e2 - SEA) / (1 - SEA);
          c = m < 0.42 ? mix(PAL.dry, PAL.grass, (m - 0.34) / 0.08) : m > 0.58 ? mix(PAL.grass, PAL.lush, (m - 0.58) / 0.08) : PAL.grass;
          if (h < 0.025) c = mix(PAL.sand, c, h / 0.025);
          if (h > 0.16) c = mix(c, PAL.hill, (h - 0.16) / 0.1);
          if (h > 0.27) c = mix(c, PAL.rock, (h - 0.27) / 0.1);
          if (h > 0.4) c = mix(c, PAL.snow, (h - 0.4) / 0.06);
          var iceAt = cold ? 50 : 66;
          if (lat > iceAt) c = mix(c, PAL.ice, (lat - iceAt) / 8);
        }
        if (Math.abs(e2 - SEA) < 0.0028) c = PAL.pink;           // (the pink line round every coast)
        px[i * 4] = c[0]; px[i * 4 + 1] = c[1]; px[i * 4 + 2] = c[2]; px[i * 4 + 3] = 255;
      }
    }
    g.putImageData(img, 0, 0);
    if (cold) {                                         // (a snowy farm: snow all round it)
      var fx = (lng0 / 360 + 0.5) * W, fy = (0.5 - lat0 / 180) * H, gr = g.createRadialGradient(fx, fy, 0, fx, fy, 60);
      gr.addColorStop(0, 'rgba(246,243,255,0.95)'); gr.addColorStop(1, 'rgba(246,243,255,0)');
      g.fillStyle = gr; g.fillRect(fx - 60, fy - 60, 120, 120);
    }
    return cv;
  }
  function ringTex() {                                  // Planet Nevet's ring: soft bands of pink, lavender and green
    return new THREE.CanvasTexture(canvas(512, 4, function (g, W, H) {
      var R = rnd(5);
      for (var x = 0; x < W; x++) {
        var t = x / W, a = (0.25 + 0.5 * R()) * Math.sin(PI * t) * (0.6 + 0.4 * Math.sin(t * 40) * Math.sin(t * 7));
        var c = t < 0.35 ? [255, 140, 190] : t < 0.7 ? [196, 172, 240] : [150, 220, 170];
        g.fillStyle = 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + Math.max(0, a).toFixed(3) + ')'; g.fillRect(x, 0, 1, H);
      }
    }));
  }

  // ---------------------------------------------------------------- pictures for the low sky
  function coarseTex(seed) {            // the country round about, 600 km across: woods darker, fields and towns lighter
    var R = rnd(seed || 9);
    var t = new THREE.CanvasTexture(canvas(1024, 1024, function (g, W) {
      function spot(x, y, r, v, a) { g.fillStyle = 'rgba(' + v + ',' + v + ',' + v + ',' + a + ')'; g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); }
      for (var i = 0; i < 320; i++) {                  // woods
        var x = R() * W, y = R() * W, sz = 10 + R() * 40;
        for (var k = 0; k < 26; k++) spot(x + (R() - 0.5) * sz * 2, y + (R() - 0.5) * sz, 1 + R() * 3, 80, 0.1);
      }
      for (var j = 0; j < 220; j++) {                  // fields, in patches
        var fx = R() * W, fy = R() * W;
        for (var q = 0; q < 26; q++) { g.fillStyle = 'rgba(' + (150 + Math.floor(R() * 50)) + ',' + (150 + Math.floor(R() * 50)) + ',150,0.28)'; g.fillRect(fx + (R() - 0.5) * 60, fy + (R() - 0.5) * 60, 2 + R() * 4, 2 + R() * 4); }
      }
      var towns = [];
      for (var n = 0; n < 90; n++) { var tx = R() * W, ty = R() * W; towns.push([tx, ty]); spot(tx, ty, 1 + Math.pow(R(), 3) * 6, 215, 0.55); }
      g.strokeStyle = 'rgba(200,200,200,0.3)'; g.lineWidth = 1;
      towns.forEach(function (a, i) { var b = towns[(i * 7 + 3) % towns.length]; if (Math.hypot(a[0] - b[0], a[1] - b[1]) < 260) { g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke(); } });
      for (var l = 0; l < 40; l++) spot(R() * W, R() * W, 1.5 + R() * 5, 40, 0.5);   // lakes
    }));
    return t;
  }
  function deckTex(seed) {              // the low clouds, 340 km across, with a clear sky over the farm
    var R = rnd(seed || 13);
    return new THREE.CanvasTexture(canvas(1024, 1024, function (g, W) {
      var mid = W / 2, kmPx = W / 340;
      for (var i = 0; i < 520; i++) {                 // fields of cloud, each made of many small puffs
        var x = R() * W, y = R() * W, d = Math.hypot(x - mid, y - mid) / kmPx, spread = (3 + R() * 9) * kmPx;
        if (d < 2.5) continue;
        var n = 6 + Math.floor(R() * 14), a = 0.18 + R() * 0.3, ang = R() * PI;
        for (var k = 0; k < n; k++) {
          var r = (0.5 + Math.pow(R(), 2) * 2.2) * kmPx, u = (R() - 0.5) * spread, v = (R() - 0.5) * spread * 0.45;
          var cx = x + u * Math.cos(ang) - v * Math.sin(ang), cy = y + u * Math.sin(ang) + v * Math.cos(ang);
          if (Math.hypot(cx - mid, cy - mid) / kmPx < 2) continue;
          var gr = g.createRadialGradient(cx, cy, 0, cx, cy, r);
          gr.addColorStop(0, 'rgba(255,255,255,' + a + ')'); gr.addColorStop(0.6, 'rgba(255,255,255,' + a * 0.6 + ')'); gr.addColorStop(1, 'rgba(255,255,255,0)');
          g.fillStyle = gr; g.fillRect(cx - r, cy - r, r * 2, r * 2);
        }
      }
      g.globalCompositeOperation = 'destination-out';       // (fading out at its edge)
      var eg = g.createRadialGradient(mid, mid, W * 0.36, mid, mid, W * 0.5);
      eg.addColorStop(0, 'rgba(0,0,0,0)'); eg.addColorStop(1, 'rgba(0,0,0,1)');
      g.fillStyle = eg; g.fillRect(0, 0, W, W);
    }));
  }
  function trailTex() {
    return new THREE.CanvasTexture(canvas(16, 256, function (g, W, H) {
      var gr = g.createLinearGradient(0, 0, 0, H);
      gr.addColorStop(0, 'rgba(255,255,255,0.85)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, W, H);
      var sg = g.createLinearGradient(0, 0, W, 0);
      g.globalCompositeOperation = 'destination-in';
      sg.addColorStop(0, 'rgba(0,0,0,0)'); sg.addColorStop(0.5, 'rgba(0,0,0,1)'); sg.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = sg; g.fillRect(0, 0, W, H);
    }));
  }
  function airliner() {                 // in metres, nose towards +z
    var g = new THREE.Group(), white = new THREE.MeshLambertMaterial({ color: 0xf4f6fa }), blue = new THREE.MeshLambertMaterial({ color: 0x3a6fd0 });
    var body = new THREE.Mesh(new THREE.CylinderGeometry(2.9, 2.9, 64, 10), white); body.rotation.x = PI / 2; g.add(body);
    var nose = new THREE.Mesh(new THREE.SphereGeometry(2.9, 10, 8), white); nose.position.z = 32; g.add(nose);
    var wing = new THREE.Mesh(new THREE.BoxGeometry(60, 0.8, 9), white); wing.position.z = 2; g.add(wing);
    var tail = new THREE.Mesh(new THREE.BoxGeometry(20, 0.6, 5), white); tail.position.z = -28; g.add(tail);
    var fin = new THREE.Mesh(new THREE.BoxGeometry(0.6, 11, 7), blue); fin.position.set(0, 6, -28); g.add(fin);
    return g;
  }
  function station() {                  // the space station, in metres: the truss, its solar wings and its modules
    var g = new THREE.Group(), grey = new THREE.MeshLambertMaterial({ color: 0xd9dde3 });
    var wingM = new THREE.MeshLambertMaterial({ color: 0x2b4a9a, emissive: 0x0a1530 }), gold = new THREE.MeshLambertMaterial({ color: 0xd8b25a });
    g.add(new THREE.Mesh(new THREE.BoxGeometry(109, 3, 3), grey));
    var mod = new THREE.Mesh(new THREE.CylinderGeometry(2.2, 2.2, 52, 10), grey); mod.rotation.x = PI / 2; g.add(mod);
    var mod2 = new THREE.Mesh(new THREE.CylinderGeometry(2.2, 2.2, 22, 10), grey); mod2.rotation.z = PI / 2; mod2.position.z = 14; g.add(mod2);
    [-50, -38, 38, 50].forEach(function (x) {
      [-1, 1].forEach(function (s) {
        var w = new THREE.Mesh(new THREE.BoxGeometry(11, 0.3, 34), wingM); w.position.set(x, 0, s * 20); g.add(w);
        var edge = new THREE.Mesh(new THREE.BoxGeometry(11.4, 0.2, 0.8), gold); edge.position.set(x, 0, s * 37); g.add(edge);
      });
    });
    var rad = new THREE.Mesh(new THREE.BoxGeometry(14, 0.3, 9), new THREE.MeshLambertMaterial({ color: 0xf2f2f2 })); rad.position.set(-14, 0, -8); g.add(rad);
    return g;
  }
  // a patch of the planet's surface round the farm, curved like the planet: rings (km) out from it, each point on the
  // sphere of radius 1 + lift (km); its position is from the farm's point (so the numbers stay small and exact)
  function capGeo(here, east, north, rings, seg, liftKm) {
    var pos = [], nor = [], uv = [], loc = [], idx = [], P = new THREE.Vector3(), T = new THREE.Vector3();
    var k = 1 + liftKm / 6371, lng0 = Math.atan2(-here.z, here.x) / RAD;
    function add(s, a) {
      var th = s / 6371;
      T.copy(east).multiplyScalar(Math.cos(a)).addScaledVector(north, Math.sin(a));
      P.copy(here).multiplyScalar(Math.cos(th)).addScaledVector(T, Math.sin(th)).normalize();
      pos.push(P.x * k - here.x, P.y * k - here.y, P.z * k - here.z);
      nor.push(P.x, P.y, P.z);
      var lat = Math.asin(Math.max(-1, Math.min(1, P.y))) / RAD, lng = Math.atan2(-P.z, P.x) / RAD, dl = ((lng - lng0 + 540) % 360) - 180;
      uv.push((lng0 + dl + 180) / 360, (lat + 90) / 180);
      loc.push(s * Math.cos(a), s * Math.sin(a));
    }
    function at(i, j) { return i === 0 ? 0 : 1 + (i - 1) * seg + (j % seg); }
    add(0, 0);
    var i, j;
    for (i = 1; i < rings.length; i++) for (j = 0; j < seg; j++) add(rings[i], j / seg * TAU);
    for (i = 1; i < rings.length; i++) {
      for (j = 0; j < seg; j++) {
        if (i === 1) idx.push(0, at(1, j), at(1, j + 1));
        else idx.push(at(i - 1, j), at(i, j), at(i - 1, j + 1), at(i - 1, j + 1), at(i, j), at(i, j + 1));
      }
    }
    var geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    geo.setAttribute('loc', new THREE.Float32BufferAttribute(loc, 2));
    geo.setIndex(idx);
    return geo;
  }

  // ---------------------------------------------------------------- the scene
  function create(renderer, o) {
    var scene = new THREE.Scene();
    scene.background = new THREE.Color(0x02040b);
    var cam = new THREE.PerspectiveCamera(42, 1, 0.001, 10);
    var amb = new THREE.AmbientLight(0x6070a0, 0.22); amb.layers.enableAll(); scene.add(amb);
    var sunLight = new THREE.PointLight(0xffffff, 1.0, 0, 0); sunLight.layers.enableAll();
    scene.add(sunLight);
    var CLOSE = 1;                                     // the layer drawn in the second pass, close up (see frame)
    function nearLayer(o3) { o3.traverse(function (c) { c.layers.set(CLOSE); }); }

    // the stars all round, far away (they follow the camera)
    var starG = new THREE.BufferGeometry(), sp = [], sc = [], R = rnd(11), col = new THREE.Color();
    for (var i = 0; i < 2600; i++) {
      var u = R() * 2 - 1, t = R() * TAU, s = Math.sqrt(1 - u * u);
      sp.push(s * Math.cos(t), u, s * Math.sin(t));
      col.setHSL(R() < 0.2 ? 0.08 : 0.6, 0.35, 0.65 + R() * 0.35); sc.push(col.r, col.g, col.b);
    }
    starG.setAttribute('position', new THREE.Float32BufferAttribute(sp, 3));
    starG.setAttribute('color', new THREE.Float32BufferAttribute(sc, 3));
    var stars = new THREE.Points(starG, new THREE.PointsMaterial({ size: 1.7, sizeAttenuation: false, vertexColors: true, transparent: true, depthWrite: false }));
    stars.renderOrder = -5; stars.frustumCulled = false;
    scene.add(stars);

    // the sky seen from inside the air: blue by day, darker and darker higher up, with the bright band on the horizon
    var skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide, transparent: true, depthWrite: false, depthTest: false,
      uniforms: { up: { value: new THREE.Vector3(0, 1, 0) }, sun: { value: new THREE.Vector3(1, 0, 0) }, thin: { value: 0 } },
      vertexShader: 'varying vec3 vD; void main(){ vD = (modelMatrix * vec4(position, 0.0)).xyz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: [
        'uniform vec3 up; uniform vec3 sun; uniform float thin; varying vec3 vD;',
        'void main(){',
        '  vec3 d = normalize(vD); float e = dot(d, up), s = dot(sun, up);',
        '  float day = smoothstep(-0.2, 0.1, s);',
        '  vec3 zen = mix(vec3(0.23, 0.5, 0.92), vec3(0.01, 0.02, 0.07), thin);',
        '  vec3 hor = mix(vec3(0.74, 0.86, 1.0), vec3(0.32, 0.58, 1.0), thin);',
        '  float band = exp(-max(e + 0.03 * thin, 0.0) * mix(3.5, 45.0, thin));',
        '  vec3 c = mix(zen, hor, band);',
        '  float sd = max(dot(d, sun), 0.0);',
        '  c += vec3(1.0, 0.92, 0.75) * pow(sd, 18.0) * 0.45 * day * (1.0 - thin * 0.6);',
        '  vec3 hs = normalize(sun - up * s + up * 0.0001), hd = normalize(d - up * e + up * 0.0001);',
        '  float dusk = smoothstep(-0.22, 0.0, s) * (1.0 - smoothstep(0.0, 0.22, s)) * band * pow(max(dot(hd, hs), 0.0), 2.0);',
        '  c = c * mix(0.05, 1.0, day) + vec3(1.0, 0.5, 0.25) * dusk * 0.7;',
        '  float a = (1.0 - thin) * mix(0.6, 0.97, day);',
        '  gl_FragColor = vec4(c, clamp(a, 0.0, 1.0));',
        '}'].join('\n')
    });
    var skyDome = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 24), skyMat);
    skyDome.frustumCulled = false; skyDome.renderOrder = 5;
    scene.add(skyDome);
    var skySun = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,250,225,1)', 'rgba(255,200,120,0)'), blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false, transparent: true, sizeAttenuation: false }));
    skySun.scale.setScalar(0.16); skySun.renderOrder = 9; scene.add(skySun);

    // the Sun
    var sun = new THREE.Group();
    sun.add(new THREE.Mesh(new THREE.SphereGeometry(22, 32, 20), new THREE.MeshBasicMaterial({ color: 0xfff1a8 })));
    var halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,236,160,1)', 'rgba(255,170,60,0)'), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
    halo.scale.setScalar(150); sun.add(halo);
    var sunName = label('☀️ The Sun'); sunName.position.set(0, 24, 0); sun.add(sunName);
    var sunDot = dot(0xfff1a8, 7); sun.add(sunDot);
    scene.add(sun);

    // Planet Nevet: tilted, turning, lit from where the Sun really is
    var earth = new THREE.Group(), tilt = new THREE.Group(), spin = new THREE.Group();
    tilt.rotation.x = 23.44 * RAD; earth.add(tilt); tilt.add(spin);
    var earthMat = new THREE.MeshLambertMaterial({ color: 0xffffff });
    var globe = new THREE.Mesh(new THREE.SphereGeometry(1, 128, 96), earthMat);
    spin.add(globe);
    var cloudLayer = new THREE.Mesh(new THREE.SphereGeometry(1.0016, 96, 64), new THREE.MeshLambertMaterial({ map: cloudsTex(), transparent: true, depthWrite: false, opacity: 0.7 }));
    spin.add(cloudLayer);
    var atmoMat = new THREE.ShaderMaterial({
      side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, uniforms: { k: { value: 1 } },
      vertexShader: 'varying vec3 vN; void main(){ vN = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform float k; varying vec3 vN; void main(){ float a = pow(max(0.0, 0.78 - dot(vN, vec3(0.0, 0.0, 1.0))), 3.0); gl_FragColor = vec4(0.35, 0.66, 1.0, 1.0) * a * 1.6 * k; }'
    });
    var atmo = new THREE.Mesh(new THREE.SphereGeometry(1.06, 64, 40), atmoMat);
    earth.add(atmo);

    // where the farm is
    var lat = o.lat, lng = o.lng, guessed = o.guessed;
    if (typeof lat !== 'number' || typeof lng !== 'number' || !isFinite(lat) || !isFinite(lng)) {
      // no place on the map yet: guess from the clock (15 degrees of longitude to an hour), halfway up to the pole
      lng = Math.max(-180, Math.min(180, -new Date().getTimezoneOffset() / 4)); lat = 30; guessed = true;
    }
    var planetTex = new THREE.CanvasTexture(planetMap(o, lat, lng));      // (Planet Nevet's own map, made here)
    planetTex.wrapS = THREE.RepeatWrapping; planetTex.anisotropy = 4;
    earthMat.map = planetTex;
    // its ring, round the equator: from the ground you see it as an arc across the sky
    var ringGeo = new THREE.RingGeometry(1.7, 2.65, 160, 1), ruv = ringGeo.attributes.uv, rpos = ringGeo.attributes.position;
    for (var ri = 0; ri < rpos.count; ri++) ruv.setXY(ri, (Math.hypot(rpos.getX(ri), rpos.getY(ri)) - 1.7) / 0.95, 0.5);
    var ring = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ map: ringTex(), transparent: true, side: THREE.DoubleSide, depthWrite: false }));
    ring.rotation.x = -PI / 2; ring.renderOrder = 4;
    tilt.add(ring);
    function onPlanet(la, ln) { return new THREE.Vector3(Math.cos(la * RAD) * Math.cos(ln * RAD), Math.sin(la * RAD), -Math.cos(la * RAD) * Math.sin(ln * RAD)); }
    var here = onPlanet(lat, lng);
    var hEast = new THREE.Vector3(here.z, 0, -here.x);
    if (hEast.lengthSq() < 1e-9) hEast.set(1, 0, 0);
    hEast.normalize();
    var hNorth = new THREE.Vector3().crossVectors(here, hEast).normalize();

    // the ground round the farm, curved like the planet: the farm's own land picture in the middle (the same as the
    // farm draws round itself), the country round about, then the planet's map
    var landKm = o.landKm || 24, groundCol = new THREE.Color(o.ground || '#79b85a');
    var capMat = new THREE.ShaderMaterial({
      transparent: true, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4,
      uniforms: { planet: { value: planetTex }, land: { value: o.land || null }, coarse: { value: coarseTex(7) }, sunL: { value: new THREE.Vector3(1, 0, 0) },
                  fade: { value: 1 }, hasLand: { value: o.land ? 1 : 0 }, landKm: { value: landKm }, ground: { value: groundCol }, inner: { value: o.inner || 0.45 },
                  hasPlanet: { value: 1 } },
      vertexShader: [
        'attribute vec2 loc; varying vec2 vUv; varying vec2 vLoc; varying vec3 vN;',
        'void main(){ vUv = uv; vLoc = loc; vN = normal; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }'].join('\n'),
      fragmentShader: [
        'uniform sampler2D planet; uniform sampler2D land; uniform sampler2D coarse; uniform vec3 sunL; uniform float fade;',
        'uniform float hasLand; uniform float landKm; uniform vec3 ground; uniform float inner; uniform float hasPlanet;',
        'varying vec2 vUv; varying vec2 vLoc; varying vec3 vN;',
        'void main(){',
        '  vec3 c = hasPlanet > 0.5 ? texture2D(planet, vUv).rgb : vec3(0.11, 0.36, 0.59);',
        '  float r = length(vLoc);',
        '  float pink = smoothstep(0.0, 0.25, c.r - c.g) * smoothstep(-0.12, 0.05, c.b - c.g);',
        '  c = mix(c, vec3(0.88, 0.84, 0.66), pink);',
        '  float sea = smoothstep(0.03, 0.12, c.b - max(c.r, c.g));',
        '  vec4 cs = texture2D(coarse, vLoc / 600.0 + 0.5);',
        '  c *= mix(1.0, cs.r * 2.0, cs.a * (1.0 - sea) * (1.0 - smoothstep(200.0, 290.0, r)) * smoothstep(landKm * 0.3, landKm * 0.5, r));',
        '  if (hasLand > 0.5) {',
        '    vec4 ln = texture2D(land, vLoc / landKm + 0.5);',
        '    float k = 1.0 - smoothstep(landKm * 0.34, landKm * 0.5, r);',
        '    c = mix(c, ln.rgb, ln.a * k);',
        '    c = mix(c, ground, (1.0 - smoothstep(inner, inner * 1.3, r)) * (1.0 - ln.a));',
        '  }',
        '  float l = dot(normalize(vN), sunL);',
        '  c *= mix(0.06, 1.05, smoothstep(-0.12, 0.3, l));',
        '  gl_FragColor = vec4(c, fade);',
        '}'].join('\n')
    });
    var RINGS = [0, 0.25, 0.5, 0.8, 1.2, 1.7, 2.4, 3.3, 4.5, 6, 8, 11, 15, 20, 27, 36, 48, 64, 85, 115, 155, 210, 280, 380, 520, 700, 950, 1300, 1700];
    var cap = new THREE.Mesh(capGeo(here, hEast, hNorth, RINGS, 96, 0), capMat);
    cap.position.copy(here); cap.renderOrder = 1; cap.frustumCulled = false;
    spin.add(cap);
    // the low clouds, 2.3 km up, with a clear sky over the farm
    var deckMat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, side: THREE.DoubleSide,
      uniforms: { map: { value: deckTex(13) }, sunL: { value: new THREE.Vector3(1, 0, 0) }, fade: { value: 1 } },
      vertexShader: 'attribute vec2 loc; varying vec2 vLoc; varying vec3 vN; void main(){ vLoc = loc; vN = normal; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: [
        'uniform sampler2D map; uniform vec3 sunL; uniform float fade; varying vec2 vLoc; varying vec3 vN;',
        'void main(){ vec4 t = texture2D(map, vLoc / 340.0 + 0.5); float l = dot(normalize(vN), sunL);',
        '  vec3 c = vec3(1.0) * mix(0.08, 1.0, smoothstep(-0.12, 0.3, l)) + vec3(0.05, 0.06, 0.1);',
        '  gl_FragColor = vec4(c, t.a * fade); }'].join('\n')
    });
    var deck = new THREE.Mesh(capGeo(here, hEast, hNorth, [0, 2, 4, 6, 9, 13, 18, 25, 34, 46, 62, 82, 108, 140, 172], 64, 2.3), deckMat);
    deck.position.copy(here); deck.renderOrder = 3; deck.frustumCulled = false;
    spin.add(deck);

    // an airliner going over, 10.6 km up, with its trail (drawn 4 times bigger)
    var plane = airliner(), trail = new THREE.Mesh(new THREE.PlaneGeometry(22, 3500), new THREE.MeshBasicMaterial({ map: trailTex(), transparent: true, depthWrite: false, opacity: 0.85 }));
    trail.geometry.rotateX(-PI / 2); trail.geometry.translate(0, 0, -1760);
    plane.add(trail);
    var planeG = new THREE.Group(); planeG.add(plane); plane.scale.setScalar(4 / R_M);
    spin.add(planeG);
    var planeFrom = new THREE.Vector3(), planeTo = new THREE.Vector3(), planeDir = new THREE.Vector3();
    (function () {
      var a = 0.6, ca = Math.cos(a), sa = Math.sin(a);
      planeFrom.copy(hEast).multiplyScalar(-36 * ca).addScaledVector(hNorth, -36 * sa + 7).multiplyScalar(1 / 6371);
      planeTo.copy(hEast).multiplyScalar(36 * ca).addScaledVector(hNorth, 36 * sa + 7).multiplyScalar(1 / 6371);
      planeDir.copy(planeTo).sub(planeFrom).normalize();
    })();
    // the space station, 400 km up (drawn 200 times bigger), coming over the farm
    var iss = station(), issG = new THREE.Group(); issG.add(iss); iss.scale.setScalar(200 / R_M);
    var issName = label('🛰️ The space station (drawn bigger)', { small: true }); issName.center.set(0.5, -0.6); issG.add(issName);
    spin.add(issG);
    var issV = new THREE.Vector3().copy(hEast).multiplyScalar(Math.cos(0.7)).addScaledVector(hNorth, Math.sin(0.7)).normalize();
    var issPhase = -0.15, issSeen = -1e9;

    // this Nevet on the planet, and the other Nevets with a line to each (when the network shares where they are)
    var pin = new THREE.Group(); pin.position.copy(here); spin.add(pin);
    var pinBall = new THREE.Mesh(new THREE.SphereGeometry(0.0016, 10, 6), new THREE.MeshBasicMaterial({ color: 0xff4f9a }));
    pinBall.position.copy(here).multiplyScalar(0.004); pin.add(pinBall);
    var pinGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,90,160,1)', 'rgba(255,90,160,0)'), blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false, transparent: true, sizeAttenuation: false }));
    pinGlow.scale.setScalar(0.05); pin.add(pinGlow);
    var pinName = label('🌱 ' + (o.here || 'Our farm') + (guessed ? ' (about here)' : '')); pin.add(pinName);
    var nodes = new THREE.Group(), pulses = [], others = (o.nodes || []).filter(function (n) { return n && typeof n.lat === 'number' && typeof n.lng === 'number'; });
    others.forEach(function (n) {
      var p = onPlanet(n.lat, n.lng), g = new THREE.Group(); g.position.copy(p).multiplyScalar(1.002);
      var gl = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(120,255,170,1)', 'rgba(120,255,170,0)'), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, sizeAttenuation: false }));
      gl.scale.setScalar(0.03); g.add(gl);
      var nm = label('🌱 ' + String(n.name || 'Nevet').slice(0, 40), { small: true }); g.add(nm);
      nodes.add(g);
      var ang = here.angleTo(p), pts = [];                // the line: up over the planet and down again
      for (var k = 0; k <= 48; k++) {
        var tt = k / 48, v = new THREE.Vector3().copy(here).multiplyScalar(Math.sin((1 - tt) * ang)).addScaledVector(p, Math.sin(tt * ang));
        if (ang > 1e-6) v.divideScalar(Math.sin(ang)); else v.copy(here);
        pts.push(v.normalize().multiplyScalar(1.002 + Math.sin(PI * tt) * (0.03 + 0.25 * ang / PI)));
      }
      var line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0xff6fae, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false }));
      nodes.add(line);
      var pulse = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,160,210,1)', 'rgba(255,160,210,0)'), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, sizeAttenuation: false }));
      pulse.scale.setScalar(0.018); nodes.add(pulse); pulses.push({ s: pulse, pts: pts, ph: pulses.length * 0.37 });
    });
    spin.add(nodes);
    var earthName = label('🌱 Planet Nevet'); earthName.position.set(0, 1.25, 0); earth.add(earthName);
    var earthDot = dot(0x6fb7ff, 6); earth.add(earthDot);
    // the TV satellites' ring, 36,000 km up over the equator
    var geoPts = [];
    for (var gk = 0; gk < 28; gk++) { var ga = gk / 28 * TAU; geoPts.push(Math.cos(ga) * 6.62, 0, Math.sin(ga) * 6.62); }
    var geoG = new THREE.BufferGeometry(); geoG.setAttribute('position', new THREE.Float32BufferAttribute(geoPts, 3));
    var geoRing = new THREE.Points(geoG, new THREE.PointsMaterial({ color: 0xbfe0ff, size: 2.6, sizeAttenuation: false, transparent: true, opacity: 0.8, depthWrite: false }));
    var geoName = label('📡 TV satellites · 36,000 km up', { small: true }); geoName.position.set(6.62, 0, 0); geoRing.add(geoName);
    tilt.add(geoRing);
    scene.add(earth);
    nearLayer(earth);                                  // (all of it is drawn close up, in the second pass)
    ring.layers.set(0);                                // (but the ring is far off in the sky, with the stars)

    // the Moon, at its real place round the planet (so its phase is the real one)
    var MOON_R = 30;
    var moonM = new THREE.Mesh(new THREE.SphereGeometry(0.27, 40, 24), new THREE.MeshLambertMaterial({ map: moonTex(), transparent: true }));
    moonM.renderOrder = 6;                             // (over the daytime sky: you can see the Moon by day)
    var moonName = label('🌙 The Moon'); moonName.position.set(0, 0.35, 0); moonM.add(moonName);
    var moonDot = dot(0xdddddd, 4); moonM.add(moonDot);
    scene.add(moonM);
    var moonOrbit = ringLine(MOON_R, 0x9fb3d9, 128); scene.add(moonOrbit);
    // the planets
    var PL = {
      mercury: { r: 0.56, c: 0xa9a29a, n: 'Mercury' }, venus: { r: 0.97, c: 0xe8cf91, n: 'Venus' },
      mars: { r: 0.68, c: 0xd0683f, n: 'Mars' }, jupiter: { outer: true, r: 4.2, tex: ['#d8c4a2', '#b98e64', '#efe2c8', '#a8774f', '#e2cfae'], n: 'Jupiter' },
      saturn: { outer: true, r: 3.8, tex: ['#e7d3a2', '#d4bb84', '#efe0b8'], n: 'Saturn', ring: true }, uranus: { outer: true, r: 2.3, c: 0x9fe3e8, n: 'Uranus' },
      neptune: { outer: true, r: 2.26, c: 0x4f7be8, n: 'Neptune' }
    };
    var orbits = [];
    Object.keys(PL).forEach(function (k) {
      var p = PL[k], g = new THREE.Group();
      var m = new THREE.Mesh(new THREE.SphereGeometry(p.r, 32, 20), new THREE.MeshLambertMaterial(p.tex ? { map: bandsTex(p.tex) } : { color: p.c }));
      g.add(m);
      if (p.ring) {
        var rg = new THREE.RingGeometry(p.r * 1.35, p.r * 2.3, 64);
        var ring = new THREE.Mesh(rg, new THREE.MeshBasicMaterial({ color: 0xe8d6a8, side: THREE.DoubleSide, transparent: true, opacity: 0.6 }));
        ring.rotation.x = -PI / 2 + 0.47; g.add(ring);
      }
      var nm = label(p.n); nm.position.set(0, p.r * 1.3, 0); g.add(nm);
      g.add(dot(p.c || 0xd9c39a, 5));
      p.g = g; p.label = nm; scene.add(g);
      var orbit = ringLine(orbitR(EL[k][0]), 0x8aa0c8, 192); scene.add(orbit); orbits.push(orbit);
    });
    var earthOrbit = ringLine(AU, 0x6fb7ff, 192); scene.add(earthOrbit); orbits.push(earthOrbit);

    // the Sun's neighbours, in their real directions (much closer than they are: light years squeezed)
    var NEAR = [['Alpha Centauri', 219.9, -60.8, 4.4, 0xfff2c4], ['Barnard’s Star', 269.5, 4.7, 6.0, 0xff9a6a], ['Sirius', 101.3, -16.7, 8.6, 0xcfe0ff],
                ['Procyon', 114.8, 5.2, 11.5, 0xfff7dd], ['Altair', 297.7, 8.9, 16.7, 0xf4f6ff], ['Vega', 279.2, 38.8, 25, 0xd8e6ff],
                ['Arcturus', 213.9, 19.2, 37, 0xffc58a]];
    var neighbours = new THREE.Group(), cosE = Math.cos(23.44 * RAD), sinE = Math.sin(23.44 * RAD);
    NEAR.forEach(function (s) {
      var a = s[1] * RAD, d = s[2] * RAD, x = Math.cos(d) * Math.cos(a), y = Math.cos(d) * Math.sin(a), z = Math.sin(d);
      var g = new THREE.Group();
      g.position.copy(w([x, y * cosE + z * sinE, -y * sinE + z * cosE])).multiplyScalar(26000 * (1 + Math.log(s[3] / 4.2) * 0.8));
      var glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,255,255,1)', 'rgba(255,255,255,0)'), color: s[4], blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, sizeAttenuation: false }));
      glow.scale.setScalar(0.05); g.add(glow);
      var nm = label(s[0] + ' · ' + s[3] + ' light years', { small: true }); nm.center.set(0.5, -0.45); g.add(nm);
      neighbours.add(g);
    });
    scene.add(neighbours);

    // the Milky Way: our Sun in one of its arms, about half way out
    var GR = 1.3e6, galaxy = new THREE.Group(), gp = [], gc = [], RG = rnd(5);
    for (var j = 0; j < 11000; j++) {
      var core = j < 2200, tt = core ? Math.abs(gauss(RG)) * 0.12 : Math.pow(RG(), 0.75);
      var arm = j % 4, ang = arm * PI / 2 + 2.3 * Math.log(1 + 7 * tt) + gauss(RG) * (core ? 3 : 0.28);
      var rr2 = tt * GR, sc2 = core ? 0 : rr2 * 0.09;
      gp.push(Math.cos(ang) * rr2 + gauss(RG) * sc2, gauss(RG) * GR * (core ? 0.05 : 0.012) * (1.2 - tt), Math.sin(ang) * rr2 + gauss(RG) * sc2);
      if (core) col.setHSL(0.11, 0.65, 0.55 + RG() * 0.2); else if (RG() < 0.06) col.setHSL(0.92, 0.7, 0.6); else col.setHSL(0.6, 0.45 + RG() * 0.2, 0.45 + RG() * 0.3);
      gc.push(col.r, col.g, col.b);
    }
    var galG = new THREE.BufferGeometry();
    galG.setAttribute('position', new THREE.Float32BufferAttribute(gp, 3)); galG.setAttribute('color', new THREE.Float32BufferAttribute(gc, 3));
    var galMat = new THREE.PointsMaterial({ size: 1.8, sizeAttenuation: false, vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0 });
    var galPts = new THREE.Points(galG, galMat); galPts.frustumCulled = false;
    galaxy.add(galPts);
    var coreGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,230,180,0.9)', 'rgba(255,200,120,0)'), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 }));
    coreGlow.scale.setScalar(GR * 0.55); galaxy.add(coreGlow);
    // set in the sky the way it really is: its north pole and its centre (towards Sagittarius), the Sun in its disc
    var ngp = fromLonLat(180.0, 29.8), toward = fromLonLat(266.8, -5.6);
    toward.sub(ngp.clone().multiplyScalar(toward.dot(ngp))).normalize();
    var gz = new THREE.Vector3().crossVectors(toward, ngp).normalize();
    galaxy.matrixAutoUpdate = false;
    galaxy.matrix.makeBasis(toward, ngp, gz).setPosition(toward.clone().multiplyScalar(GR * 0.55));
    scene.add(galaxy);
    var youName = label('☀️ You are here', { bg: 'rgba(255, 79, 154, 0.85)' }); youName.center.set(0.5, -0.6);
    scene.add(youName);
    var youDot = dot(0xff4f9a, 7); scene.add(youDot);


    var tmp = new THREE.Vector3(), farmW = new THREE.Vector3(), up = new THREE.Vector3(), north = new THREE.Vector3(), east = new THREE.Vector3();
    var axis = new THREE.Vector3(0, Math.cos(23.44 * RAD), Math.sin(23.44 * RAD)), Y = new THREE.Vector3(0, 1, 0), X = new THREE.Vector3(1, 0, 0);
    var focus = new THREE.Vector3(), dirW = new THREE.Vector3(), dirL = new THREE.Vector3(), dirE = new THREE.Vector3(), sunW = new THREE.Vector3();
    var spinQ = new THREE.Quaternion(), basis = new THREE.Matrix4(), bx = new THREE.Vector3(), by = new THREE.Vector3(), bz = new THREE.Vector3();
    var info = { level: null, label: '', sub: '' }, lastMs = 0;
    (function () {                                     // the airliner's heading along its way
      by.copy(here).normalize(); bz.copy(planeDir); bx.crossVectors(by, bz).normalize(); bz.crossVectors(bx, by).normalize();
      planeG.quaternion.setFromRotationMatrix(basis.makeBasis(bx, by, bz));
    })();

    function show(o3, on, op) {
      o3.visible = on;
      if (on && op !== undefined && o3.material) o3.material.opacity = op;
    }

    function frame(dist, dir, aspect, date) {
      var D = spaceD(dist), J = jd(date || new Date()), nowMs = Date.now(), dt = lastMs ? Math.min(1, (nowMs - lastMs) / 1000) : 0;
      lastMs = nowMs;
      // where everything is right now
      var E = helio('earth', J), Ew = w(E).normalize().multiplyScalar(orbitR(Math.hypot(E[0], E[1], E[2])));
      earth.position.copy(Ew);
      spin.rotation.y = era(J);
      cloudLayer.rotation.y = (J % 1) * 0.6;
      var mo = moon(J);
      moonM.position.copy(fromLonLat(mo.lon, mo.lat)).multiplyScalar(MOON_R).add(Ew);
      moonM.lookAt(Ew);
      moonOrbit.position.copy(Ew);
      Object.keys(PL).forEach(function (k) {
        var h = helio(k, J), rAU = Math.hypot(h[0], h[1], h[2]);
        PL[k].g.position.copy(w(h).normalize().multiplyScalar(orbitR(rAU)));
      });
      // the airliner on its way over (240 m a second, like a real one) and the space station on its orbit
      var pt = (nowMs / 1000 % 300) / 300;
      planeG.position.copy(here).multiplyScalar(1 + 10.6 / 6371).addScaledVector(planeFrom, 1 - pt).addScaledVector(planeTo, pt);
      var issOn = D > 0.03 && D < 1.6;
      if (issOn) {
        if (nowMs - issSeen > 60000) issPhase = -0.15;     // (back after a while: it comes over again)
        issSeen = nowMs; issPhase += dt * TAU / 5560;
        var cp = Math.cos(issPhase), sp2 = Math.sin(issPhase);
        issG.position.copy(here).multiplyScalar(cp).addScaledVector(issV, sp2).multiplyScalar(1 + 400 / 6371);
        by.copy(issG.position).normalize(); bz.copy(here).multiplyScalar(-sp2).addScaledVector(issV, cp).normalize();
        bx.crossVectors(by, bz).normalize();
        iss.quaternion.setFromRotationMatrix(basis.makeBasis(bx, by, bz));
      }
      earth.updateMatrixWorld(true);
      pin.getWorldPosition(farmW);
      sunW.copy(Ew).negate().normalize();              // (towards the Sun, from the planet)
      spin.getWorldQuaternion(spinQ).invert();
      capMat.uniforms.sunL.value.copy(sunW).applyQuaternion(spinQ);
      deckMat.uniforms.sunL.value.copy(capMat.uniforms.sunL.value);

      // the camera: over the farm, then the planet, then the Sun, then the middle of the galaxy
      up.copy(farmW).sub(Ew).normalize();
      north.copy(axis).sub(tmp.copy(up).multiplyScalar(axis.dot(up))).normalize();
      east.crossVectors(north, up).normalize();
      var lnD = Math.log(D), kw = smooth(Math.log(4), Math.log(70), lnD);
      // the tilt: the farm's own at first, then over towards the horizon (to see it curve and the sky darken), then
      // from straight above as the whole planet comes into view; turning the farm view turns it all
      var tiltU = Math.acos(Math.max(-1, Math.min(1, dir.y))), az = Math.atan2(dir.x, dir.z);
      var phi = tiltU + (1.2 - tiltU) * smooth(Math.log(DA), Math.log(DA * 10), lnD);
      phi += (0.12 - phi) * smooth(Math.log(0.15), Math.log(2.5), lnD);
      dirL.copy(east).multiplyScalar(Math.sin(phi) * Math.sin(az)).addScaledVector(up, Math.cos(phi)).addScaledVector(north, -Math.sin(phi) * Math.cos(az)).normalize();
      dirE.set(dir.x, dir.y, dir.z).normalize();
      dirW.copy(dirL).lerp(dirE, kw);
      if (dirW.lengthSq() < 0.01) dirW.copy(dirE);
      dirW.normalize();
      var a = smooth(Math.log(0.5), Math.log(5), lnD), b = smooth(Math.log(60), Math.log(700), lnD), c = smooth(Math.log(2e5), Math.log(2.5e6), lnD);
      if (c > 0) {                                     // (the galaxy: seen from above its disc, turning as you turn)
        tmp.copy(toward).multiplyScalar(dir.x * 0.5).addScaledVector(ngp, dir.y + 0.8).addScaledVector(gz, dir.z * 0.5).normalize();
        dirW.lerp(tmp, c).normalize();
      }
      focus.copy(farmW).lerp(Ew, a).multiplyScalar(1 - b);
      focus.lerp(tmp.copy(toward).multiplyScalar(GR * 0.55), c);
      var kA = Math.min(2.2, Math.max(1, 0.8 / aspect));          // (a phone held upright sees less side to side: stand further back)
      kA = 1 + (kA - 1) * smooth(Math.log(0.1), Math.log(0.8), lnD);     // (but not low down, where it's the farm's own view)
      cam.position.copy(focus).addScaledVector(dirW, D * kA);
      cam.up.copy(kw < 0.5 ? up : Y);
      if (Math.abs(cam.up.dot(dirW)) > 0.97) cam.up.copy(kw < 0.5 ? north : X);
      cam.lookAt(focus);
      cam.aspect = aspect;
      var hE = Math.max(0, cam.position.distanceTo(Ew) - 1), km = hE * 6371;    // how high up we are
      var two = D < 0.35;                              // (low down: the far things first, then the planet close up)
      cam.near = two ? 0.01 : Math.max(0.0004, D * 0.004); cam.far = Math.max(D * 60, 2400 + D * 3, 9e4);
      if (c > 0) cam.far = Math.max(cam.far, GR * 3);
      cam.updateProjectionMatrix();
      stars.position.copy(cam.position); stars.scale.setScalar(cam.far * 0.8);
      sunLight.position.set(0, 0, 0);

      // the sky from inside the air: blue, then darker and darker, then black
      var thin = smooth(Math.log(9), Math.log(110), Math.log(Math.max(0.01, km)));
      skyDome.visible = two && thin < 0.999;
      if (skyDome.visible) {
        skyDome.position.copy(cam.position); skyDome.scale.setScalar(cam.far * 0.5);
        skyMat.uniforms.up.value.copy(cam.position).sub(Ew).normalize(); skyMat.uniforms.sun.value.copy(sunW); skyMat.uniforms.thin.value = thin;
      }
      skySun.visible = two;
      if (two) skySun.position.copy(cam.position).addScaledVector(sunW, cam.far * 0.4);
      sun.children[0].visible = halo.visible = !two;

      // what shows at this distance
      var far = D > 300;
      show(pinName, D < 8); show(pinGlow, D > 0.02 && D < 30); pinBall.visible = km > 1500;
      pinGlow.scale.setScalar(0.022 + 0.006 * Math.sin(nowMs / 300));
      show(earthName, D > 8 && D < 3500); show(earthDot, D > 25 && D < 8e4);
      show(moonM, D < 3500); show(moonName, D > 6 && D < 700); show(moonDot, D > 60 && D < 3000);
      show(moonOrbit, D > 6 && D < 1500, 0.4 * (1 - smooth(400, 1500, D)));
      show(sunName, D > 300 && D < 6e4); show(sunDot, D > 2000 && D < 6e5);
      halo.scale.setScalar(Math.max(150, D * 0.02));
      orbits.forEach(function (ob) { show(ob, D > 300 && D < 3e5, 0.4 * smooth(300, 1200, D) * (1 - smooth(4e4, 3e5, D))); });
      Object.keys(PL).forEach(function (k) { show(PL[k].label, PL[k].outer ? D > 1500 && D < 1.1e4 : D > 300 && D < 3500); });
      galPts.visible = coreGlow.visible = D > 2e5;
      galMat.opacity = smooth(2e5, 2.5e6, D) * 0.75; coreGlow.material.opacity = galMat.opacity * 0.8;
      show(youName, D > 2.5e5); show(youDot, D > 2.5e5);
      neighbours.visible = D > 5000 && D < 1e6;
      neighbours.children.forEach(function (g) { g.children[1].visible = D > 1.4e4 && D < 1.6e5; });
      stars.material.opacity = 1 - smooth(4e5, 2e6, D) * 0.85;
      cap.visible = km < 3200; capMat.uniforms.fade.value = 1 - smooth(1000, 3200, km);
      globe.scale.setScalar(cap.visible ? 0.9994 : 1);
      deck.visible = km < 140; deckMat.uniforms.fade.value = 1 - smooth(35, 140, km);
      show(cloudLayer, D < 200 && km > 20, 0.7 * smooth(20, 110, km));
      atmo.visible = !far && km > 120; atmoMat.uniforms.k.value = smooth(120, 600, km);
      planeG.visible = km > 3 && km < 70;
      issG.visible = issOn; issName.visible = D > 0.05 && D < 1.2;
      nodes.visible = D > 0.3 && D < 60;
      nodes.children.forEach(function (n) { if (n.isGroup) n.children[1].visible = D > 0.6 && D < 15; });
      pulses.forEach(function (p) {
        var f = ((nowMs / 1000) * 0.22 + p.ph) % 1, k2 = Math.min(p.pts.length - 2, Math.floor(f * (p.pts.length - 1)));
        p.s.position.copy(p.pts[k2]).lerp(p.pts[k2 + 1], f * (p.pts.length - 1) - k2);
      });
      geoRing.visible = D > 1.5 && D < 60; geoName.visible = D > 3 && D < 30;

      if (two) {                                       // the far things, then the planet close up (each with depth to spare)
        cam.layers.set(0);
        renderer.render(scene, cam);
        var bg = scene.background, ac = renderer.autoClear;
        scene.background = null; renderer.autoClear = false; renderer.clearDepth();
        cam.layers.set(CLOSE);
        cam.near = Math.max(2e-7, hE * 0.03); cam.far = Math.sqrt(hE * (2 + hE)) * 2.4 + 0.02;
        cam.updateProjectionMatrix();
        renderer.render(scene, cam);
        scene.background = bg; renderer.autoClear = ac;
        cam.layers.enableAll();
      } else {
        cam.layers.enableAll();
        renderer.render(scene, cam);
      }

      // the label
      var lv = levelAt(D) || LEVELS[0], id = lv[1], sub, upTxt = 'About ' + height(km) + ' up';
      if (id === 'over' || id === 'clouds') sub = upTxt + ' · low clouds float 1 to 3 km up';
      else if (id === 'high') sub = upTxt + ' · planes fly about 10 km up';
      else if (id === 'dark') sub = upTxt + ' · the air thins out and the sky turns black';
      else if (id === 'edge') sub = upTxt + ' · space begins 100 km up (the Kármán line)';
      else if (id === 'orbit') sub = upTxt + ' · the space station goes round every 90 minutes, 400 km up';
      else if (id === 'planet') sub = 'Home of every Nevet · 12,742 km across · it’s ' + (up.dot(sunW) > 0 ? 'day' : 'night') + ' at ' + (o.here || 'the farm');
      else if (id === 'moon') sub = 'The Moon is 384,400 km away · ' + phaseName(J).toLowerCase() + ' tonight';
      else if (id === 'inner') sub = 'The Sun is 150 million km away: its light takes 8 minutes to reach us';
      else if (id === 'solar') sub = 'Neptune is 4.5 billion km from the Sun · drawn much closer here';
      else if (id === 'stars') sub = 'The nearest stars are 4 to 40 light years away (drawn much closer here)';
      else sub = 'Our galaxy: about 100,000 light years across, with 100 to 400 billion stars';
      info.level = id; info.label = lv[2]; info.sub = sub; info.D = D; info.alt = km; info.nodes = others.length + 1;
      return info;
    }
    return { frame: frame, scene: scene, camera: cam };
  }
  function gauss(R) { return Math.sqrt(-2 * Math.log(R() + 1e-9)) * Math.cos(TAU * R()); }

  root.NevetSpace = {
    create: create, below: below, AT: AT, MAX: MAX, spaceD: spaceD,
    distFor: function (level) { return farmDist(GO[level]); },
    levels: LEVELS.map(function (l) { return l[1]; }),
    astro: { jd: jd, helio: helio, moon: moon, sunLon: sunLon, phaseName: phaseName, era: era }
  };
})(typeof window !== 'undefined' ? window : this);
