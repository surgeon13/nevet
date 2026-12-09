/* farm-space.js - zoom out of the farm far enough and you leave it: through the clouds, above the Earth with the farm
 * on it, the Moon, the Sun and the planets where they really are right now, the whole Solar System, the nearest stars
 * and the Milky Way. The farm (farm3d.js) hands over when its camera is far enough out, and takes back on the way in.
 *
 * Everything is drawn here; the only picture is the Earth's map (static/img/earth.png, drawn from Natural Earth's
 * public-domain coastlines). The Sun lights the Earth as it does right now, so the night side is where it's night.
 * Sizes and distances are squeezed so everything can be seen (the planets are drawn far bigger and closer than they
 * are); the labels give the real numbers.
 *
 *   var space = NevetSpace.create(renderer, { earth, lat, lng, here })   (no lat/lng: guessed from the time zone)
 *   space.frame(dist, dir, aspect, date) draws, for the farm camera's distance `dist` (farm metres, AT and beyond) and
 *       its direction from its target `dir` (farm axes: x east, y up, z south); returns { level, label, sub }
 *   NevetSpace.AT, NevetSpace.MAX, NevetSpace.distFor(level)   the farm distances where space starts, ends, and each level
 *   NevetSpace.astro                                          the sky's arithmetic (the tests check it)
 */
(function (root) {
  'use strict';
  var THREE = root.THREE;
  var PI = Math.PI, TAU = PI * 2, RAD = PI / 180;
  var AT = 360;                         // the farm camera's distance where space begins (farm3d.js puts the clouds round it)
  var D0 = 0.14, DMAX = 6e6, SPAN = 2e4;
  var ALPHA = Math.log(DMAX / D0) / Math.log(SPAN);
  var MAX = AT * SPAN;
  function spaceD(dist) { return D0 * Math.pow(Math.max(1, dist / AT), ALPHA); }          // farm metres -> space units
  function farmDist(D) { return AT * Math.pow(D / D0, 1 / ALPHA); }
  var AU = 400;                         // the Earth's orbit, in space units (Earth radius 1); the other orbits ~ sqrt(a)
  function orbitR(au) { return AU * Math.sqrt(au); }
  var LEVELS = [                        // [from D, id, label]
    [0, 'clouds', 'Above the clouds'], [1.6, 'earth', 'Planet Earth'], [12, 'moon', 'The Earth and the Moon'],
    [250, 'inner', 'The inner planets'], [2500, 'solar', 'The Solar System'], [2.4e4, 'stars', 'Among the stars'],
    [8e5, 'galaxy', 'The Milky Way']];
  var GO = { earth: 4.2, moon: 95, inner: 1000, solar: 9000, stars: 9e4, galaxy: 5.4e6 };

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

  // ---------------------------------------------------------------- the scene
  function create(renderer, o) {
    var scene = new THREE.Scene();
    scene.background = new THREE.Color(0x02040b);
    var cam = new THREE.PerspectiveCamera(42, 1, 0.001, 10);
    scene.add(new THREE.AmbientLight(0x6070a0, 0.22));
    var sunLight = new THREE.PointLight(0xffffff, 1.6, 0, 0);
    scene.add(sunLight);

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

    // the Sun
    var sun = new THREE.Group();
    sun.add(new THREE.Mesh(new THREE.SphereGeometry(22, 32, 20), new THREE.MeshBasicMaterial({ color: 0xfff1a8 })));
    var halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,236,160,1)', 'rgba(255,170,60,0)'), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
    halo.scale.setScalar(150); sun.add(halo);
    var sunName = label('☀️ The Sun'); sunName.position.set(0, 24, 0); sun.add(sunName);
    var sunDot = dot(0xfff1a8, 7); sun.add(sunDot);
    scene.add(sun);

    // the Earth: tilted, turning, lit from where the Sun really is
    var earth = new THREE.Group(), tilt = new THREE.Group(), spin = new THREE.Group();
    tilt.rotation.x = 23.44 * RAD; earth.add(tilt); tilt.add(spin);
    var earthMat = new THREE.MeshPhongMaterial({ color: 0x2a8fd6, shininess: 10, specular: 0x223344 });
    if (o.earth) new THREE.TextureLoader().load(o.earth, function (tx) { earthMat.map = tx; earthMat.color.set(0xffffff); earthMat.needsUpdate = true; });
    spin.add(new THREE.Mesh(new THREE.SphereGeometry(1, 72, 48), earthMat));
    var cloudLayer = new THREE.Mesh(new THREE.SphereGeometry(1.012, 64, 40), new THREE.MeshLambertMaterial({ map: cloudsTex(), transparent: true, depthWrite: false, opacity: 0.7 }));
    spin.add(cloudLayer);
    var atmo = new THREE.Mesh(new THREE.SphereGeometry(1.07, 48, 32), new THREE.ShaderMaterial({
      side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
      vertexShader: 'varying vec3 vN; void main(){ vN = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'varying vec3 vN; void main(){ float k = pow(max(0.0, 0.78 - dot(vN, vec3(0.0, 0.0, 1.0))), 3.0); gl_FragColor = vec4(0.35, 0.66, 1.0, 1.0) * k * 1.6; }'
    }));
    earth.add(atmo);
    // the farm on it
    var lat = o.lat, lng = o.lng, guessed = o.guessed;
    if (typeof lat !== 'number' || typeof lng !== 'number' || !isFinite(lat) || !isFinite(lng)) {
      // no place on the map yet: guess from the clock (15 degrees of longitude to an hour), halfway up to the pole
      lng = Math.max(-180, Math.min(180, -new Date().getTimezoneOffset() / 4)); lat = 30; guessed = true;
    }
    var here = new THREE.Vector3(Math.cos(lat * RAD) * Math.cos(lng * RAD), Math.sin(lat * RAD), -Math.cos(lat * RAD) * Math.sin(lng * RAD));
    var pin = new THREE.Group(); pin.position.copy(here).multiplyScalar(1.004); spin.add(pin);
    pin.add(new THREE.Mesh(new THREE.SphereGeometry(0.0016, 10, 6), new THREE.MeshBasicMaterial({ color: 0xff4f9a })));
    var pinGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex('rgba(255,90,160,1)', 'rgba(255,90,160,0)'), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, sizeAttenuation: false }));
    pinGlow.scale.setScalar(0.05); pin.add(pinGlow);
    var pinName = label('🌱 ' + (o.here || 'Our farm') + (guessed ? ' (about here)' : '')); pin.add(pinName);
    var earthName = label('🌍 Earth'); earthName.position.set(0, 1.2, 0); earth.add(earthName);
    var earthDot = dot(0x6fb7ff, 6); earth.add(earthDot);
    scene.add(earth);

    // the Moon, at its real place round the Earth (so its phase is the real one)
    var MOON_R = 30;
    var moonM = new THREE.Mesh(new THREE.SphereGeometry(0.27, 40, 24), new THREE.MeshLambertMaterial({ map: moonTex() }));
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
    var focus = new THREE.Vector3(), dirW = new THREE.Vector3(), dirL = new THREE.Vector3(), dirE = new THREE.Vector3();
    var info = { level: null, label: '', sub: '' };

    function show(o3, on, op) {
      o3.visible = on;
      if (on && op !== undefined && o3.material) o3.material.opacity = op;
    }

    function frame(dist, dir, aspect, date) {
      var D = spaceD(dist), J = jd(date || new Date());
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
      earth.updateMatrixWorld(true);
      pin.getWorldPosition(farmW);

      // the camera: over the farm, then the Earth, then the Sun, then the middle of the galaxy
      up.copy(farmW).sub(Ew).normalize();
      north.copy(axis).sub(tmp.copy(up).multiplyScalar(axis.dot(up))).normalize();
      east.crossVectors(north, up).normalize();
      var lnD = Math.log(D), kw = smooth(Math.log(4), Math.log(70), lnD);
      dirL.copy(east).multiplyScalar(dir.x).addScaledVector(up, dir.y).addScaledVector(north, -dir.z).normalize();
      dirL.lerp(up, smooth(Math.log(0.25), Math.log(2.5), lnD) * 0.85).normalize();    // (higher up: more from straight above the farm)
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
      cam.position.copy(focus).addScaledVector(dirW, D * kA);
      cam.up.copy(kw < 0.5 ? up : Y);
      if (Math.abs(cam.up.dot(dirW)) > 0.97) cam.up.copy(kw < 0.5 ? north : X);
      cam.lookAt(focus);
      cam.aspect = aspect; cam.near = Math.max(0.0004, D * 0.004); cam.far = Math.max(D * 60, 2400 + D * 3, 9e4);
      if (c > 0) cam.far = Math.max(cam.far, GR * 3);
      cam.updateProjectionMatrix();
      stars.position.copy(cam.position); stars.scale.setScalar(cam.far * 0.8);
      sunLight.position.set(0, 0, 0);

      // what shows at this distance
      var nearEarth = D < 40, far = D > 300;
      show(pinName, D < 8); show(pinGlow, D < 30);
      pinGlow.scale.setScalar(0.022 + 0.006 * Math.sin(Date.now() / 300));
      show(earthName, D > 8 && D < 3500); show(earthDot, D > 25 && D < 8e4);
      show(moonM, D < 3500); show(moonName, D > 6 && D < 700); show(moonDot, D > 60 && D < 3000);
      show(moonOrbit, D > 6 && D < 1500, 0.4 * (1 - smooth(400, 1500, D)));
      show(sunName, D > 300 && D < 6e4); show(moonM, D < 3500); show(sunDot, D > 2000 && D < 6e5);
      halo.scale.setScalar(Math.max(150, D * 0.02));
      orbits.forEach(function (ob) { show(ob, D > 300 && D < 3e5, 0.4 * smooth(300, 1200, D) * (1 - smooth(4e4, 3e5, D))); });
      Object.keys(PL).forEach(function (k) { show(PL[k].label, PL[k].outer ? D > 1500 && D < 1.1e4 : D > 300 && D < 3500); });
      galPts.visible = coreGlow.visible = D > 2e5;
      galMat.opacity = smooth(2e5, 2.5e6, D) * 0.75; coreGlow.material.opacity = galMat.opacity * 0.8;
      show(youName, D > 2.5e5); show(youDot, D > 2.5e5);
      neighbours.visible = D > 5000 && D < 1e6;
      neighbours.children.forEach(function (g) { g.children[1].visible = D > 1.4e4 && D < 1.6e5; });
      stars.material.opacity = 1 - smooth(4e5, 2e6, D) * 0.85;
      atmo.visible = !far; cloudLayer.visible = D < 200;
      if (nearEarth) halo.visible = true;

      renderer.render(scene, cam);

      // the label
      var lv = LEVELS[0];
      for (var i = 0; i < LEVELS.length; i++) if (D >= LEVELS[i][0]) lv = LEVELS[i];
      var sub = '';
      if (lv[1] === 'clouds') sub = 'About ' + fmt((cam.position.distanceTo(Ew) - 1) * 6371) + ' km above ' + (o.here || 'the farm');
      else if (lv[1] === 'earth') sub = '12,742 km across · it’s ' + (up.dot(tmp.copy(Ew).negate().normalize()) > 0 ? 'day' : 'night') + ' at ' + (o.here || 'the farm');
      else if (lv[1] === 'moon') sub = 'The Moon is 384,400 km away · ' + phaseName(J).toLowerCase() + ' tonight';
      else if (lv[1] === 'inner') sub = 'The Sun is 150 million km away: its light takes 8 minutes to reach us';
      else if (lv[1] === 'solar') sub = 'Neptune is 4.5 billion km from the Sun · drawn much closer here';
      else if (lv[1] === 'stars') sub = 'The nearest stars are 4 to 40 light years away (drawn much closer here)';
      else sub = 'Our galaxy: about 100,000 light years across, with 100 to 400 billion stars';
      info.level = lv[1]; info.label = lv[2]; info.sub = sub; info.D = D;
      return info;
    }
    return { frame: frame, scene: scene, camera: cam };
  }
  function gauss(R) { return Math.sqrt(-2 * Math.log(R() + 1e-9)) * Math.cos(TAU * R()); }

  root.NevetSpace = {
    create: create, AT: AT, MAX: MAX, spaceD: spaceD,
    distFor: function (level) { return farmDist(GO[level]); },
    levels: LEVELS.map(function (l) { return l[1]; }),
    astro: { jd: jd, helio: helio, moon: moon, sunLon: sunLon, phaseName: phaseName, era: era }
  };
})(typeof window !== 'undefined' ? window : this);
