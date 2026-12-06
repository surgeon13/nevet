/* party-synth.js - the little synth docked above the farm's bottom bar in party mode.
 *
 * The sound comes from AcidEngine (kg13-acid-space/engine/acid-engine.js,
 * kept up to date next to Nevet and served at /extras/acid/engine/): a
 * TB-303 bass line and a TR-909 drum kit on one 16-step sequencer. This file
 * is only the interface, sized for a phone:
 *
 *   [▶] [303 •][909 •]  BPM − 128 +  🎲 ≡ ▾      transport, engine tabs (the dot mutes/unmutes), patterns
 *   [ 16 steps, the playing one lit ]              303: tap = on → accent → slide → off, drag up/down = note
 *                                                  909: tap = toggle the chosen drum
 *   (knobs)                                        303: cutoff reso env decay accent drive, saw/square
 *                                                  909: drum chips + level tune decay, swing
 *   tip line                                       explains what you touch and what you hear
 *
 *   NevetSynth.mount(rootEl, engine, { onStep, onTransport, onShow, patterns: {url, member, admin} })
 * Pattern and knobs are remembered in this browser (localStorage, if allowed). With `patterns` (the farm passes
 * /api/synth, see synth.py) the ≡ button opens Patterns: save the pattern with your hero, load it on any phone,
 * share it with everyone on this Nevet or as a code, and the starter styles, from disco to jungle, each with a
 * short lesson on its trick.
 */
(function () {
  'use strict';
  var STORE = 'nevet-party-synth-v1';
  var KNOBS303 = [
    { k: 'cutoff', label: 'Cutoff', min: 60, max: 6000, log: true, def: 420, fmt: function (v) { return v >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v) + ''; },
      tip: 'Cutoff opens the filter: darker to brighter. The dance floor lights up with it.' },
    { k: 'reso', label: 'Reso', min: 0.5, max: 28, def: 12, fmt: function (v) { return Math.round(v) + ''; },
      tip: 'Resonance is the squelchy acid peak at the cutoff. The light beams glow with it.' },
    { k: 'depth', label: 'Env', min: 0, max: 1.5, def: 0.7, fmt: function (v) { return Math.round(v * 100) + ''; },
      tip: 'Env mod: how far each note sweeps the filter open. More = more "wow".' },
    { k: 'decay', label: 'Decay', min: 0.03, max: 0.8, def: 0.22, fmt: function (v) { return Math.round(v * 1000) + ''; },
      tip: 'Decay: how fast each note closes again. Short = plucky, long = singing.' },
    { k: 'accent', label: 'Accent', min: 0, max: 1.5, def: 0.6, fmt: function (v) { return Math.round(v * 100) + ''; },
      tip: 'Accent: how much louder and brighter accented steps are. Dancers hop on them.' },
    { k: 'drive', label: 'Drive', min: 0, max: 1, def: 0.22, fmt: function (v) { return Math.round(v * 100) + ''; },
      tip: 'Drive saturates the sound before the filter: warmer, then dirtier.' }
  ];
  var DRUM_TIPS = {
    bd: 'Kick: the four-on-the-floor heartbeat. The dancers step on it and the speakers pump.',
    sd: 'Snare: tone plus a burst of noise, usually on beats 2 and 4.',
    cp: 'Clap: several quick noise bursts, the classic 909 backbeat.',
    ch: 'Closed hat: a short tick that drives the groove. It cuts off the open hat.',
    oh: 'Open hat: a longer "tsss", great on the off-beats (step 3, 7, 11, 15).',
    rs: 'Rim: a dry click for syncopation, between the kicks.'
  };
  var P303_KEYS = ['wave', 'cutoff', 'reso', 'depth', 'decay', 'accent', 'drive', 'tune'];
  var DRUM_COLORS = { bd: '#ff8a3d', sd: '#ffd84d', cp: '#ff5fa2', ch: '#5ec8ff', oh: '#7dff6a', rs: '#c49bff' };
  var KNOBS909 = [
    { k: 'level', label: 'Level', min: 0, max: 1, def: 0.8, fmt: function (v) { return Math.round(v * 100) + ''; }, tip: 'Level of the chosen drum.' },
    { k: 'tune', label: 'Tune', min: -12, max: 12, def: 0, fmt: function (v) { return (v > 0 ? '+' : '') + Math.round(v); }, tip: 'Tune the chosen drum up or down (in semitones).' },
    { k: 'decay', label: 'Decay', min: 0, max: 1, def: 0.5, fmt: function (v) { return Math.round(v * 100) + ''; }, tip: 'Decay: how long the chosen drum rings.' },
    { k: 'swing', label: 'Swing', min: 0, max: 0.6, def: 0, fmt: function (v) { return Math.round(v * 100) + '%'; }, tip: 'Swing pushes every second 16th a little late: straight → shuffled.' }
  ];

  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  // a small knob: drag up/down (or the wheel) to turn, double-tap to reset
  function knob(spec, get, set, onTouch) {
    var wrap = el('div', 'ps-knob'), dial = el('div', 'ps-dial'), val = el('span', 'ps-kval'), lab = el('span', 'ps-klab', spec.label);
    dial.setAttribute('role', 'slider'); dial.setAttribute('aria-label', spec.label); dial.tabIndex = 0;
    dial.innerHTML = '<svg viewBox="0 0 36 36" aria-hidden="true"><circle class="ps-track" cx="18" cy="18" r="14"/><path class="ps-arc" d=""/><line class="ps-ptr" x1="18" y1="18" x2="18" y2="6"/></svg>';
    wrap.appendChild(dial); wrap.appendChild(val); wrap.appendChild(lab);
    function norm(v) { return spec.log ? Math.log(v / spec.min) / Math.log(spec.max / spec.min) : (v - spec.min) / (spec.max - spec.min); }
    function denorm(n) { n = clamp(n, 0, 1); return spec.log ? spec.min * Math.pow(spec.max / spec.min, n) : spec.min + n * (spec.max - spec.min); }
    function draw() {
      var v = get(), n = clamp(norm(v), 0, 1), a0 = -135, a = a0 + n * 270;
      var rad = function (d) { return (d - 90) * Math.PI / 180; };
      var p = function (d) { return (18 + 14 * Math.cos(rad(d))).toFixed(2) + ' ' + (18 + 14 * Math.sin(rad(d))).toFixed(2); };
      dial.querySelector('.ps-arc').setAttribute('d', n > 0.002 ? 'M' + p(a0) + ' A14 14 0 ' + (a - a0 > 180 ? 1 : 0) + ' 1 ' + p(a) : '');
      dial.querySelector('.ps-ptr').setAttribute('transform', 'rotate(' + a + ' 18 18)');
      val.textContent = spec.fmt(v);
      dial.setAttribute('aria-valuetext', spec.fmt(v));
    }
    var start = null, lastTap = 0;
    dial.addEventListener('pointerdown', function (e) {
      e.preventDefault(); dial.setPointerCapture(e.pointerId);
      var t = performance.now();
      if (t - lastTap < 300) { set(spec.def); draw(); onTouch(spec); lastTap = 0; return; }
      lastTap = t; start = { y: e.clientY, n: norm(get()) }; onTouch(spec); wrap.classList.add('on');
    });
    dial.addEventListener('pointermove', function (e) {
      if (!start) return;
      set(denorm(start.n + (start.y - e.clientY) / 140)); draw();
    });
    function up() { start = null; wrap.classList.remove('on'); }
    dial.addEventListener('pointerup', up); dial.addEventListener('pointercancel', up);
    dial.addEventListener('wheel', function (e) { e.preventDefault(); set(denorm(norm(get()) - Math.sign(e.deltaY) * 0.03)); draw(); onTouch(spec); }, { passive: false });
    dial.addEventListener('keydown', function (e) {
      var d = e.key === 'ArrowUp' || e.key === 'ArrowRight' ? 0.03 : e.key === 'ArrowDown' || e.key === 'ArrowLeft' ? -0.03 : 0;
      if (d) { e.preventDefault(); set(denorm(norm(get()) + d)); draw(); onTouch(spec); }
    });
    draw();
    return { el: wrap, draw: draw };
  }

  function mount(root, eng, hooks) {
    hooks = hooks || {};
    var tab = '303', drum = 'bd', knobs = [], cells = [], drumMute = {};
    load();

    root.innerHTML = '';
    root.classList.add('ps');
    // row 1: transport, tabs, tempo, generate, hide
    var top = el('div', 'ps-top');
    var play = el('button', 'ps-play', '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path class="ps-i-play" d="M7 4.5v15l13-7.5z"/><rect class="ps-i-stop" x="6" y="6" width="12" height="12" rx="2"/></svg>');
    play.type = 'button'; play.setAttribute('aria-label', 'Play');
    var tabs = el('div', 'ps-tabs');
    var t303 = el('button', 'ps-tab', '<i class="ps-led"></i>303'), t909 = el('button', 'ps-tab', '<i class="ps-led"></i>909');
    t303.type = t909.type = 'button'; t303.dataset.tab = '303'; t909.dataset.tab = '909';
    t303.setAttribute('aria-label', 'TB-303 bass line'); t909.setAttribute('aria-label', 'TR-909 drums');
    tabs.appendChild(t303); tabs.appendChild(t909);
    var bpm = el('div', 'ps-bpm'), minus = el('button', 'ps-mini', '−'), bval = el('span', 'ps-bval'), plus = el('button', 'ps-mini', '+');
    minus.type = plus.type = 'button'; minus.setAttribute('aria-label', 'Slower'); plus.setAttribute('aria-label', 'Faster');
    bpm.appendChild(minus); bpm.appendChild(bval); bpm.appendChild(plus);
    var swing = el('button', 'ps-mini ps-swing', ''); swing.type = 'button'; swing.title = 'Swing'; swing.setAttribute('aria-label', 'Swing');
    var gen = el('button', 'ps-mini ps-gen', '🎲'); gen.type = 'button'; gen.title = 'New pattern'; gen.setAttribute('aria-label', 'New pattern');
    var hide = el('button', 'ps-mini ps-hide', '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>');
    hide.type = 'button'; hide.title = 'Hide (keeps playing)'; hide.setAttribute('aria-label', 'Hide the synth, keep playing');
    var PAT = hooks.patterns && hooks.patterns.url ? hooks.patterns : null, pat = null;
    if (PAT) {
      pat = el('button', 'ps-mini ps-pat', '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M4 6h10M4 12h10M4 18h6"/><path d="M18 17V5l3 1.5" stroke-linejoin="round"/><circle cx="16" cy="17.5" r="2.3" fill="currentColor" stroke="none"/></svg>');
      pat.type = 'button'; pat.title = 'Patterns: save, load, styles'; pat.setAttribute('aria-label', 'Patterns: save, load and the styles');
      pat.setAttribute('aria-expanded', 'false');
    }
    [play, tabs, bpm, swing, gen, pat, hide].forEach(function (x) { if (x) top.appendChild(x); });
    // row 2: the steps
    var grid = el('div', 'ps-steps');
    for (var i = 0; i < 16; i++) { var c = el('button', 'ps-step'); c.type = 'button'; c.dataset.i = i; grid.appendChild(c); cells.push(c); }
    // row 3: knobs (rebuilt per tab), row 4: the tip
    var ctl = el('div', 'ps-ctl'), tip = el('p', 'ps-tip');
    // the TR-909 view: a little drum machine, every drum on its own row
    var dm = el('div', 'ps-dm'), dmCells = {}, dmLabels = {};
    AcidEngine.DRUMS.forEach(function (d) {
      var rowEl = el('div', 'ps-dm-row'), lab = el('button', 'ps-dm-lab', d.toUpperCase());
      lab.type = 'button'; lab.dataset.drum = d; lab.style.setProperty('--dc', DRUM_COLORS[d]);
      lab.title = AcidEngine.DRUM_NAMES[d] + ': tap to mute'; lab.setAttribute('aria-label', AcidEngine.DRUM_NAMES[d] + ', tap to mute');
      rowEl.appendChild(lab); dmLabels[d] = lab; dmCells[d] = [];
      for (var j = 0; j < 16; j++) {
        var c = el('span', 'ps-dm-cell' + (j % 4 === 0 ? ' beat' : '')); c.dataset.drum = d; c.dataset.i = j;
        c.style.setProperty('--dc', DRUM_COLORS[d]); rowEl.appendChild(c); dmCells[d].push(c);
      }
      dm.appendChild(rowEl);
    });
    root.appendChild(top); root.appendChild(grid); root.appendChild(ctl); root.appendChild(dm); root.appendChild(tip);

    function say(t) { tip.textContent = t; }
    // the whole pattern as one object: what this browser remembers, what Patterns saves (synth.py checks it)
    function snapshot() {
      var p = {};
      P303_KEYS.forEach(function (k) { p[k] = eng.p303[k]; });
      return { v: 1, bpm: eng.bpm, swing: eng.swing, scale: eng.scale || 'phrygian', acid: eng.acid, drums: eng.drums, p303: p,
               p909: { level: Object.assign({}, eng.p909.level, drumMute), tune: eng.p909.tune, decay: eng.p909.decay },   // a muted drum is saved at its real level
               mute: { tb303: eng.mute.tb303, tr909: eng.mute.tr909 } };
    }
    function save() {
      try { localStorage.setItem(STORE, JSON.stringify(snapshot())); } catch (e) {}
    }
    function applyState(s) {                             // a pattern into the engine (it plays on from the next step)
      if (s.scale && eng.setScale) eng.setScale(s.scale);
      if (s.bpm) eng.bpm = Math.max(60, Math.min(300, s.bpm));
      if (typeof s.swing === 'number') eng.swing = s.swing;
      if (s.acid && s.acid.length === 16) eng.acid = s.acid.map(function (x) {
        return { active: !!x.active, degreeIndex: x.degreeIndex | 0, accent: !!x.accent, slide: !!x.slide, octave: x.octave | 0 };
      });
      if (s.drums) Object.keys(eng.drums).forEach(function (k) { if (s.drums[k] && s.drums[k].length === 16) eng.drums[k] = s.drums[k].map(Boolean); });
      if (s.p303) Object.keys(s.p303).forEach(function (k) { if (k in eng.p303) eng.set303(k, s.p303[k]); });
      if (s.p909) ['level', 'tune', 'decay'].forEach(function (g) { if (s.p909[g]) Object.keys(eng.p909[g]).forEach(function (k) { if (typeof s.p909[g][k] === 'number') eng.p909[g][k] = s.p909[g][k]; }); });
      if (s.mute) { eng.setMute('tb303', !!s.mute.tb303); eng.setMute('tr909', !!s.mute.tr909); }
      Object.keys(drumMute).forEach(function (k) { delete drumMute[k]; });
    }
    function load() {
      try { var s = JSON.parse(localStorage.getItem(STORE) || 'null'); if (s) applyState(s); } catch (e) {}
    }

    function drawTop() {
      root.classList.toggle('playing', eng.playing);
      play.setAttribute('aria-label', eng.playing ? 'Stop' : 'Play');
      bval.textContent = eng.bpm;
      t303.classList.toggle('active', tab === '303'); t909.classList.toggle('active', tab === '909');
      t303.classList.toggle('muted', eng.mute.tb303); t909.classList.toggle('muted', eng.mute.tr909);
      root.dataset.tab = tab;
      swing.textContent = 'SW ' + Math.round(eng.swing * 100) + '%';
      swing.classList.toggle('on', eng.swing > 0);
    }
    function drawSteps() {
      cells.forEach(function (c, i) {
        var s = eng.acid[i], html = '';
        if (tab === '303') {
          c.className = 'ps-step' + (s.active ? ' on' : '') + (s.active && s.accent ? ' acc' : '') + (s.active && s.slide ? ' sld' : '') + (i % 4 === 0 ? ' beat' : '');
          html = s.active ? '<b>' + eng.noteName(i).replace(/\d/, '') + '</b><small>' + eng.noteName(i).replace(/\D/g, '') + '</small>' : '';
          c.setAttribute('aria-label', 'Step ' + (i + 1) + ': ' + (s.active ? eng.noteName(i) + (s.accent ? ', accent' : '') + (s.slide ? ', slide' : '') : 'rest'));
        } else {
          var on = eng.drums[drum][i];
          c.className = 'ps-step drum' + (on ? ' on' : '') + (i % 4 === 0 ? ' beat' : '');
          c.style.setProperty('--dc', DRUM_COLORS[drum]);
          html = '<span class="ps-dots">' + AcidEngine.DRUMS.map(function (d) { return eng.drums[d][i] ? '<i style="background:' + DRUM_COLORS[d] + '"></i>' : ''; }).join('') + '</span>';
          c.setAttribute('aria-label', 'Step ' + (i + 1) + ': ' + AcidEngine.DRUM_NAMES[drum] + (on ? ' on' : ' off'));
        }
        if (c.innerHTML !== html) c.innerHTML = html;
      });
    }
    function drawCtl() {
      ctl.innerHTML = ''; knobs = [];
      if (tab === '303') {
        var wave = el('button', 'ps-wave', eng.p303.wave === 'square' ? 'SQR' : 'SAW'); wave.type = 'button';
        wave.title = 'Oscillator: saw or square';
        wave.addEventListener('click', function () { eng.set303('wave', eng.p303.wave === 'square' ? 'sawtooth' : 'square'); wave.textContent = eng.p303.wave === 'square' ? 'SQR' : 'SAW'; say('Saw is buzzy and bright, square is hollow and woody.'); save(); });
        ctl.appendChild(wave);
        KNOBS303.forEach(function (sp) {
          var kn = knob(sp, function () { return eng.p303[sp.k]; }, function (v) { eng.set303(sp.k, v); save(); }, function (s) { say(s.tip); });
          ctl.appendChild(kn.el); knobs.push(kn);
        });
      } else {
        var chips = el('div', 'ps-drums');
        AcidEngine.DRUMS.forEach(function (d) {
          var b = el('button', 'ps-drum' + (d === drum ? ' active' : ''), d.toUpperCase()); b.type = 'button';
          b.style.setProperty('--dc', DRUM_COLORS[d]); b.title = AcidEngine.DRUM_NAMES[d];
          b.addEventListener('click', function () { drum = d; drawCtl(); drawSteps(); say(DRUM_TIPS[d]); });
          chips.appendChild(b);
        });
        ctl.appendChild(chips);
        KNOBS909.forEach(function (sp) {
          var get = sp.k === 'swing' ? function () { return eng.swing; } : function () { return eng.p909[sp.k][drum]; };
          var set = sp.k === 'swing' ? function (v) { eng.swing = v; save(); } : function (v) { eng.p909[sp.k][drum] = v; save(); };
          var kn = knob(sp, get, set, function (s) { say(s.tip + (s.k !== 'swing' ? ' (' + AcidEngine.DRUM_NAMES[drum] + ')' : '')); });
          ctl.appendChild(kn.el); knobs.push(kn);
        });
      }
    }
    function drawDrums() {
      AcidEngine.DRUMS.forEach(function (d) {
        dmLabels[d].classList.toggle('muted', !!drumMute[d]);
        dmCells[d].forEach(function (c, i) { c.classList.toggle('on', !!eng.drums[d][i]); });
      });
    }
    function drawAll() { drawTop(); drawSteps(); drawCtl(); drawDrums(); }

    // ---- steps: tap cycles, drag changes the note (303)
    var drag = null;
    grid.addEventListener('pointerdown', function (e) {
      var c = e.target.closest('.ps-step'); if (!c) return;
      e.preventDefault(); c.setPointerCapture(e.pointerId);
      drag = { i: +c.dataset.i, y: e.clientY, moved: false, deg: eng.acid[+c.dataset.i].degreeIndex, oct: eng.acid[+c.dataset.i].octave };
    });
    grid.addEventListener('pointermove', function (e) {
      if (!drag || tab !== '303') return;
      var dy = Math.round((drag.y - e.clientY) / 14);
      if (!dy && !drag.moved) return;
      drag.moved = true;
      var n = eng.degrees.length - 1, total = drag.deg + drag.oct * n + dy;          // walk the scale, across octaves
      total = clamp(total, -n, 2 * n);
      var s = eng.acid[drag.i];
      s.active = true; s.octave = Math.floor(total / n); s.degreeIndex = ((total % n) + n) % n;
      if (s.octave > 1) { s.octave = 1; s.degreeIndex = n; }
      drawSteps(); say('Step ' + (drag.i + 1) + ': ' + eng.noteName(drag.i) + '. Drag up and down to pick the note.');
    });
    function stepUp() {
      if (!drag) return;
      var i = drag.i, moved = drag.moved; drag = null;
      if (moved) { save(); return; }
      if (tab === '303') {
        var s = eng.acid[i];
        if (!s.active) { s.active = true; s.accent = false; s.slide = false; say('On: the note plays. Tap again for an accent.'); }
        else if (!s.accent && !s.slide) { s.accent = true; say('Accent: louder and brighter. Tap again to slide into it.'); }
        else if (s.accent) { s.accent = false; s.slide = i > 0; say(i > 0 ? 'Slide: the previous note glides into this one. Tap again for a rest.' : 'The first step can\'t slide. Tap again for a rest.'); if (!s.slide) s.active = false; }
        else { s.active = false; s.slide = false; say('Rest: silence on this step. Space makes the groove.'); }
      } else {
        eng.drums[drum][i] = !eng.drums[drum][i];
        say(AcidEngine.DRUM_NAMES[drum] + (eng.drums[drum][i] ? ' on step ' : ' off step ') + (i + 1) + '.');
      }
      drawSteps(); save();
    }
    grid.addEventListener('pointerup', stepUp); grid.addEventListener('pointercancel', function () { drag = null; });

    // ---- top row
    play.addEventListener('click', function () { eng.toggle(); });
    [t303, t909].forEach(function (t) {
      t.addEventListener('click', function () {
        var which = t.dataset.tab === '303' ? 'tb303' : 'tr909', name = t.dataset.tab === '303' ? 'TB-303 bass line' : 'TR-909 drums';
        if (tab !== t.dataset.tab) {                                // a tap switches to that machine...
          tab = t.dataset.tab; drawSteps(); drawCtl(); drawDrums();
          if (eng.mute[which]) say(name + ' is muted: tap ' + t.dataset.tab + ' again to hear it.');
          else say(tab === '303' ? 'TB-303: the squelchy bass line. Tap steps, drag for notes. Tap 303 again to mute it.'
                                 : 'TR-909: the drum machine. Tap or drag across the grid. Tap a drum\'s name to mute it, 909 to mute all.');
        } else {                                                     // ...a tap on the one you're on mutes / unmutes it
          eng.setMute(which, !eng.mute[which]);
          say(name + (eng.mute[which] ? ' muted. Tap ' + t.dataset.tab + ' again to bring it back.' : ' back on.'));
        }
        drawTop(); save();
      });
    });
    // the drum machine: tap a cell, or drag across a row to paint; tap a drum's name to mute it
    var paint = null;
    function cellAt(e) { var el2 = document.elementFromPoint(e.clientX, e.clientY); return el2 && el2.classList.contains('ps-dm-cell') ? el2 : null; }
    dm.addEventListener('pointerdown', function (e) {
      var lab = e.target.closest('.ps-dm-lab');
      if (lab) {
        var d = lab.dataset.drum;
        if (drumMute[d] !== undefined) { eng.p909.level[d] = drumMute[d]; delete drumMute[d]; say(AcidEngine.DRUM_NAMES[d] + ' back on.'); }
        else { drumMute[d] = eng.p909.level[d] || 0.8; eng.p909.level[d] = 0; say(AcidEngine.DRUM_NAMES[d] + ' muted. Tap ' + d.toUpperCase() + ' again to bring it back.'); }
        drawDrums(); return;
      }
      var c = cellAt(e); if (!c) return;
      e.preventDefault();
      var d2 = c.dataset.drum, i2 = +c.dataset.i;
      paint = { drum: d2, value: !eng.drums[d2][i2] };
      eng.drums[d2][i2] = paint.value; drawDrums();
      say(DRUM_TIPS[d2]);
    });
    dm.addEventListener('pointermove', function (e) {
      if (!paint) return;
      var c = cellAt(e); if (!c || c.dataset.drum !== paint.drum) return;   // paint along the row you started on
      var i3 = +c.dataset.i;
      if (eng.drums[paint.drum][i3] !== paint.value) { eng.drums[paint.drum][i3] = paint.value; drawDrums(); }
    });
    function endPaint() { if (paint) { paint = null; save(); } }
    dm.addEventListener('pointerup', endPaint); dm.addEventListener('pointercancel', endPaint); dm.addEventListener('pointerleave', endPaint);
    swing.addEventListener('click', function () {
      var steps = [0, 0.15, 0.3, 0.45], k2 = (steps.indexOf(Math.round(eng.swing * 100) / 100) + 1) % steps.length;
      eng.swing = steps[k2]; drawTop(); save();
      say(eng.swing ? 'Swing ' + Math.round(eng.swing * 100) + '%: every second 16th comes a little late, for a shuffle.' : 'No swing: straight 16ths.');
    });
    var BPM_MIN = 60, BPM_MAX = 300;                   // up to gabber and speedcore
    function setTempo(b) {
      b = Math.round(Math.max(BPM_MIN, Math.min(BPM_MAX, b)));
      eng.setBpm(b);
      if (eng.bpm !== b) {                              // (an older engine stops at 180: set it directly, the steps read it)
        eng.bpm = b;
        if (eng.playing && eng.onTransport) eng.onTransport({ playing: true, bpm: b });
      }
    }
    function nudge(d) {
      setTempo(eng.bpm + d); drawTop(); save();
      say('BPM ' + eng.bpm + (eng.bpm > 160 ? ': fast! The dancers and the lights go half-time.' : ': the tempo. The whole party follows it.'));
    }
    var rep = null;
    bval.title = 'Tap to type a tempo (60-300 BPM)'; bval.style.cursor = 'pointer';
    bval.addEventListener('click', function () {
      var v = window.prompt('Tempo, from ' + BPM_MIN + ' to ' + BPM_MAX + ' BPM', eng.bpm);
      if (v !== null && v !== '' && isFinite(+v)) { setTempo(+v); drawTop(); save(); say('BPM ' + eng.bpm + '.'); }
    });
    [[minus, -1], [plus, 1]].forEach(function (pr) {
      // hold it down: one step, then faster the longer you hold (2, 5, then 10 at a time: 128 to 300 in about three seconds)
      pr[0].addEventListener('pointerdown', function (e) {
        e.preventDefault(); nudge(pr[1]);
        var t0 = Date.now(); clearInterval(rep);
        rep = setInterval(function () { var held = Date.now() - t0; if (held > 400) nudge(pr[1] * (held > 2600 ? 10 : held > 1500 ? 5 : 2)); }, 120);
      });
      ['pointerup', 'pointerleave', 'pointercancel'].forEach(function (ev) { pr[0].addEventListener(ev, function () { clearInterval(rep); }); });
    });
    gen.addEventListener('click', function () {
      if (eng.scale === 'chromatic' && eng.setScale) eng.setScale('phrygian');      // (random notes from every note sound wrong)
      var st = eng.generate();
      drawSteps(); drawDrums(); save();
      say('New "' + st + '" pattern. Tweak it, or roll again.');
    });
    hide.addEventListener('click', function () { if (hooks.onShow) hooks.onShow(false); });

    // ---- Patterns: save with your hero, load on any phone, share here or as a code, and the starter styles
    if (PAT) patterns();
    function patterns() {
      var CSRF = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
      var sheet = el('div', 'ps-sheet'), lists = null, cur = null, busy = false;
      sheet.hidden = true; sheet.setAttribute('role', 'dialog'); sheet.setAttribute('aria-label', 'Patterns');
      sheet.innerHTML =
        '<div class="ps-sh-head"><b>Patterns</b><button type="button" class="ps-mini ps-sh-x" aria-label="Close">✕</button></div>' +
        '<div class="ps-sh-body">' +
        (PAT.member
          ? '<form class="ps-save"><input class="ps-name" type="text" maxlength="40" placeholder="Name this pattern" aria-label="Pattern name" autocomplete="off">' +
            '<button type="submit" class="ps-btn">Save</button><button type="button" class="ps-btn alt ps-over" hidden>Save over</button>' +
            '<label class="ps-share"><input type="checkbox" class="ps-share-in"> Share with everyone on this Nevet</label></form>'
          : '<p class="ps-empty">Sign in to save your own patterns. You can play every style below.</p>') +
        '<section class="ps-sec ps-sec-mine"><h4>Mine</h4><ul class="ps-list ps-mine"></ul></section>' +
        '<section class="ps-sec ps-sec-shared"><h4>Shared here</h4><ul class="ps-list ps-shared"></ul></section>' +
        '<section class="ps-sec"><h4>Styles, from disco to jungle</h4><ul class="ps-list ps-styles"></ul></section>' +
        (PAT.member
          ? '<section class="ps-sec"><h4>Pattern codes</h4><div class="ps-code"><input class="ps-code-in" type="text" placeholder="Paste a code from a friend" aria-label="Pattern code" autocomplete="off">' +
            '<button type="button" class="ps-btn ps-code-load">Load</button><button type="button" class="ps-btn alt ps-code-make">Make a code for what’s playing</button></div></section>'
          : '') +
        (window.NevetMidi
          ? '<section class="ps-sec"><h4>MIDI</h4><div class="ps-midi"><button type="button" class="ps-btn alt ps-midi-out">Export .mid</button>' +
            '<button type="button" class="ps-btn alt ps-midi-in">Import .mid</button><input type="file" class="ps-midi-file" accept=".mid,.midi,audio/midi,audio/x-midi" hidden></div>' +
            '<p class="ps-empty">One bar: the 303 on channel 1, the 909 on the drum channel (10). Import takes the first bar with notes.</p></section>'
          : '') +
        '<p class="ps-sh-msg" role="status"></p></div>';
      root.appendChild(sheet);
      var $ = function (q) { return sheet.querySelector(q); };
      var form = $('.ps-save'), nameIn = $('.ps-name'), over = $('.ps-over'), shareIn = $('.ps-share-in'), msg = $('.ps-sh-msg');
      var saveBtn = form && form.querySelector('button[type=submit]');
      function overTo(on) { over.hidden = !on; saveBtn.textContent = on ? 'Save new' : 'Save'; }   // (one of yours loaded: save over it, or as a new one)
      sheet.addEventListener('keydown', function (e) { e.stopPropagation(); });   // the farm's shortcut keys stay out of the text boxes
      document.addEventListener('keydown', function (e) {               // Esc closes Patterns first (not the farm)
        if (e.key === 'Escape' && !sheet.hidden) { e.stopPropagation(); e.preventDefault(); open(false); }
      }, true);
      function note(t, bad) { msg.textContent = t || ''; msg.classList.toggle('bad', !!bad); }
      function call(body) {
        return fetch(PAT.url, body ? { method: 'POST', credentials: 'same-origin', body: JSON.stringify(body),
                                      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF } }
                                   : { credentials: 'same-origin' })
          .then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (j) {
              if (!r.ok) throw new Error(j.error || 'That didn’t work. Check the connection and try again.');
              return j;
            });
          });
      }
      function got(j) { if (j && j.styles) { lists = j; render(); } return j; }
      function fail(e) { busy = false; note(e.message, true); }
      function open(on) {
        sheet.hidden = !on; pat.classList.toggle('on', on); pat.setAttribute('aria-expanded', on);
        if (on) { note(lists ? '' : 'Loading…'); call().then(got).then(function () { if (msg.textContent === 'Loading…') note(''); }, fail); }
      }
      pat.addEventListener('click', function () { open(sheet.hidden); });
      $('.ps-sh-x').addEventListener('click', function () { open(false); });

      function use(p, kind) {
        applyState(p.data); setTempo(p.data.bpm); drawAll(); save();
        cur = { kind: kind, id: p.id, name: p.name, shared: !!p.shared };
        if (nameIn) {
          nameIn.value = kind === 'mine' ? p.name : '';
          overTo(kind === 'mine');
          if (kind === 'mine') shareIn.checked = !!p.shared;
        }
        render();
        if (kind === 'style') say(p.name + ': ' + p['try']);
        else say('"' + p.name + '" is loaded' + (eng.playing ? ' and playing.' : '. Press ▶ to hear it.'));
        note('');
      }
      function act(body, done) {
        if (busy) return; busy = true;
        call(body).then(function (j) { busy = false; got(j); if (done) done(j); }, fail);
      }
      function li(p, kind) {
        var item = el('li', 'ps-it' + (cur && cur.kind === kind && cur.id === p.id ? ' cur' : ''));
        var b = el('button', 'ps-it-load'), t = el('b'), sm = el('small');
        b.type = 'button'; t.textContent = p.name;
        sm.textContent = kind === 'style' ? p.when + ' · ' + p.where + ' · ' + p.data.bpm + ' BPM'
                       : kind === 'shared' ? 'by ' + p.by + ' · ' + p.data.bpm + ' BPM'
                       : (p.shared ? 'shared here · ' : '') + p.data.bpm + ' BPM';
        b.appendChild(t); b.appendChild(sm); item.appendChild(b);
        b.addEventListener('click', function () { use(p, kind); });
        if (kind === 'mine') {
          var sh = el('button', 'ps-mini ps-it-share' + (p.shared ? ' on' : ''), '👥'); sh.type = 'button';
          sh.title = p.shared ? 'Shared with everyone here: tap to keep it to yourself' : 'Only you: tap to share it with everyone here';
          sh.setAttribute('aria-label', sh.title); sh.setAttribute('aria-pressed', !!p.shared);
          sh.addEventListener('click', function () {
            act({ action: 'share', id: p.id, shared: !p.shared }, function () { note(p.shared ? '"' + p.name + '" is yours alone again.' : '"' + p.name + '" is shared with everyone here.'); });
          });
          item.appendChild(sh);
        }
        if (kind === 'mine' || (kind === 'shared' && PAT.admin)) {
          var del = el('button', 'ps-mini ps-it-del', '🗑'); del.type = 'button';
          del.title = 'Delete "' + p.name + '"'; del.setAttribute('aria-label', del.title);
          del.addEventListener('click', function () {
            if (!window.confirm('Delete "' + p.name + '"' + (kind === 'shared' ? ' by ' + p.by : '') + '?')) return;
            act({ action: 'delete', id: p.id }, function () {
              if (cur && cur.kind === kind && cur.id === p.id) { cur = null; if (over) overTo(false); render(); }
              note('Deleted.');
            });
          });
          item.appendChild(del);
        }
        if (kind === 'style' && cur && cur.kind === 'style' && cur.id === p.id) {
          var lesson = el('div', 'ps-lesson'), about = el('p'), tr = el('p', 'ps-try'), tb = el('b', '', 'Try: ');
          about.textContent = p.about; tr.appendChild(tb); tr.appendChild(document.createTextNode(p['try']));
          lesson.appendChild(about); lesson.appendChild(tr); item.appendChild(lesson);
        }
        return item;
      }
      function fill(q, items, kind, empty) {
        var ul = $(q); ul.innerHTML = '';
        items.forEach(function (p) { ul.appendChild(li(p, kind)); });
        if (!items.length && empty) { var e = el('li', 'ps-empty'); e.textContent = empty; ul.appendChild(e); }
        ul.parentNode.hidden = !items.length && !empty;
      }
      function render() {
        if (!lists) return;
        fill('.ps-mine', lists.mine, 'mine', PAT.member ? 'Nothing saved yet. Make a pattern you like, name it and save it above.' : '');
        fill('.ps-shared', lists.shared, 'shared', '');
        fill('.ps-styles', lists.styles, 'style', '');
      }
      if (window.NevetMidi) {
        var file = $('.ps-midi-file');
        $('.ps-midi-out').addEventListener('click', function () {
          var name = cur && cur.name ? cur.name : 'Nevet pattern';
          try {
            var url = URL.createObjectURL(new Blob([NevetMidi.write(snapshot(), name)], { type: 'audio/midi' })), a = el('a');
            a.href = url; a.download = name.replace(/[^\w\- ]+/g, '').trim().replace(/\s+/g, '-').toLowerCase() + '.mid';
            if (a.download === '.mid') a.download = 'nevet-pattern.mid';
            document.body.appendChild(a); a.click(); a.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
            note('Saved ' + a.download + ': one bar at ' + eng.bpm + ' BPM. Open it in any DAW or drum machine.');
          } catch (e) { note('Couldn\u2019t make the MIDI file here.', true); }
        });
        $('.ps-midi-in').addEventListener('click', function () { file.value = ''; file.click(); });
        file.addEventListener('change', function () {
          var f = file.files && file.files[0];
          if (!f) return;
          if (f.size > 512 * 1024) { note('That file is too big for one pattern.', true); return; }
          var rd = new FileReader();
          rd.onload = function () {
            try {
              var got = NevetMidi.read(rd.result), i = got.info;
              if (!got.acid && !got.drums) throw new Error('Nothing in that bar the synth can play.');
              use({ id: 0, name: f.name.replace(/\.midi?$/i, ''), data: got }, 'midi');
              note('Imported bar ' + i.bar + (i.bars > 1 ? ' of ' + i.bars : '') + ': ' + i.notes + ' notes for the 303, ' + i.hits + ' drum hits for the 909' +
                   (got.drums ? '' : ' (the 909 kept its pattern)') + '. Save it to keep it.');
            } catch (e) { note(e.message, true); }
          };
          rd.onerror = function () { note('Couldn\u2019t read that file.', true); };
          rd.readAsArrayBuffer(f);
        });
      }
      if (form) {
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          var name = nameIn.value.trim() || 'My pattern';
          act({ action: 'save', name: name, data: snapshot(), shared: shareIn.checked }, function (j) {
            cur = { kind: 'mine', id: j.saved, name: name }; nameIn.value = name; overTo(true); render();
            note('Saved "' + name + '"' + (shareIn.checked ? ', shared with everyone here.' : '. Load it on any phone you sign in on.'));
          });
        });
        over.addEventListener('click', function () {
          if (!cur || cur.kind !== 'mine') return;
          var name = nameIn.value.trim() || cur.name;
          act({ action: 'save', id: cur.id, name: name, data: snapshot(), shared: shareIn.checked }, function () {
            cur.name = name; render(); note('Saved over "' + name + '".');
          });
        });
        var codeIn = $('.ps-code-in');
        $('.ps-code-load').addEventListener('click', function () {
          if (!codeIn.value.trim()) { note('Paste a code first. It starts with NEVETSYNTH1:', true); return; }
          act({ action: 'decode', code: codeIn.value }, function (j) { use({ id: 0, name: 'From a code', data: j.data }, 'code'); note('Loaded the code. Save it to keep it.'); });
        });
        $('.ps-code-make').addEventListener('click', function () {
          act({ action: 'code', data: snapshot() }, function (j) {
            codeIn.value = j.code; codeIn.focus(); codeIn.select();
            var copied = function () { note('Code copied. Send it to a friend: they paste it here, on any Nevet.'); };
            try { navigator.clipboard.writeText(j.code).then(copied, function () { note('Copy the code from the box and send it to a friend.'); }); }
            catch (e) { note('Copy the code from the box and send it to a friend.'); }
          });
        });
      }
    }

    // ---- the engine tells us what plays
    var lastLit = -1;
    function lightCol(i, on) { cells[i].classList.toggle('now', on); AcidEngine.DRUMS.forEach(function (d) { dmCells[d][i].classList.toggle('now', on); }); }
    eng.onStep = function (info) {
      if (lastLit >= 0) lightCol(lastLit, false);
      lightCol(info.step, true); lastLit = info.step;
      if (hooks.onStep) hooks.onStep(info);
    };
    eng.onTransport = function (t) {
      drawTop();
      if (!t.playing && lastLit >= 0) { lightCol(lastLit, false); lastLit = -1; }
      if (hooks.onTransport) hooks.onTransport(t);
    };

    drawAll();
    say('Press ▶ to play. Tap steps: on → accent → slide → rest; drag up/down for the note.');
    return { redraw: drawAll, say: say };
  }

  window.NevetSynth = { mount: mount };
})();
