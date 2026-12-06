/* synth-midi.js - the party synth's pattern as a standard MIDI file (.mid), and back. No libraries: it all runs in
 * the browser, so nothing new is needed on the Pi.
 *
 *   NevetMidi.write(pattern, name) -> Uint8Array
 *       one bar of 4/4, format 1: a tempo track, "TB-303" on channel 1 and "TR-909" on channel 10
 *   NevetMidi.read(bytes) -> { bpm, scale, acid?, drums?, p303?, info: { notes, hits, bar, bars } }
 *       the first bar that has notes: the lowest note on each 16th becomes the 303 line, the drum channel the 909
 *       (a file without drums leaves the 909 as it is, one without a melody the 303)
 *
 * The 303 line: A1 (MIDI note 33) is the synth's bottom note. Accents are loud (velocity 127, the others 90). A slide
 * holds the note before it into the next (the two overlap), which is how 303-style instruments and DAWs read it; a
 * slide to the same note is one long note. The 909 uses the General MIDI drum notes, so any DAW or drum machine
 * hears kick, snare, clap and hats.
 */
(function (root) {
  'use strict';
  var PPQ = 96, STEP = PPQ / 4, BAR = STEP * 16, GATE = 18, OVERLAP = 4, BASE = 33;
  var SCALES = { phrygian: [0, 1, 3, 5, 7, 8, 10], minor: [0, 2, 3, 5, 7, 8, 10], minorPent: [0, 3, 5, 7, 10],
                 harmMinor: [0, 2, 3, 5, 7, 8, 11], chromatic: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] };
  var DRUMS = ['bd', 'sd', 'cp', 'ch', 'oh', 'rs'];
  var GM = { bd: 36, sd: 38, cp: 39, ch: 42, oh: 46, rs: 37 };
  var FROM_GM = { 35: 'bd', 36: 'bd', 37: 'rs', 38: 'sd', 40: 'sd', 39: 'cp', 42: 'ch', 44: 'ch', 46: 'oh', 49: 'oh', 51: 'oh', 57: 'oh', 59: 'oh' };

  function vlq(n) { var out = [n & 0x7f]; while ((n = Math.floor(n / 128))) out.unshift((n & 0x7f) | 0x80); return out; }
  function ascii(s) { var out = []; for (var i = 0; i < s.length && out.length < 60; i++) { var c = s.charCodeAt(i); out.push(c >= 32 && c < 127 ? c : 63); } return out; }
  function u32(n) { return [n >>> 24 & 255, n >>> 16 & 255, n >>> 8 & 255, n & 255]; }
  function meta(t, type, bytes) { return { t: t, o: 0, d: [0xff, type].concat(vlq(bytes.length), bytes) }; }
  function chunk(events, end) {                    // events {t, o (order at the same tick), d: bytes} -> an MTrk chunk
    events.sort(function (a, b) { return a.t - b.t || a.o - b.o; });
    var body = [], last = 0;
    events.forEach(function (e) { body = body.concat(vlq(e.t - last), e.d); last = e.t; });
    body = body.concat(vlq(Math.max(0, end - last)), [0xff, 0x2f, 0]);   // the track ends with the bar, so it loops
    return ascii('MTrk').concat(u32(body.length), body);
  }
  function pitch(pat, s) {
    var sc = SCALES[pat.scale] || SCALES.phrygian, deg = Math.max(0, s.degreeIndex | 0);
    var semi = (deg >= sc.length ? 12 : sc[deg]) + 12 * (s.octave | 0) + Math.round((pat.p303 && pat.p303.tune) || 0);
    return Math.max(0, Math.min(127, BASE + semi));
  }

  function write(pat, name) {
    var swing = Math.round((pat.swing || 0) * STEP * 0.5);
    var at = function (i) { return i * STEP + (i % 2 ? swing : 0); };
    var tempo = Math.round(60000000 / Math.max(60, Math.min(300, pat.bpm || 120)));
    var head = [meta(0, 0x03, ascii(name || 'Nevet pattern')), meta(0, 0x51, [tempo >> 16 & 255, tempo >> 8 & 255, tempo & 255]),
                meta(0, 0x58, [4, 2, 24, 8])];
    // the 303: a note per active step; a slide overlaps the note before (or holds it, to the same note)
    var notes = [], cur = null;
    (pat.acid || []).forEach(function (s, i) {
      if (!s || !s.active) { cur = null; return; }
      var p = pitch(pat, s);
      if (cur && s.slide && cur.p === p) { cur.end = at(i) + GATE; return; }
      if (cur && s.slide) cur.end = at(i) + OVERLAP;
      cur = { p: p, v: s.accent ? 127 : 90, start: at(i), end: at(i) + GATE };
      notes.push(cur);
    });
    var bass = [meta(0, 0x03, ascii('TB-303'))];
    notes.forEach(function (n) {
      bass.push({ t: n.start, o: 2, d: [0x90, n.p, n.v] }, { t: Math.min(BAR, n.end), o: 1, d: [0x80, n.p, 0] });
    });
    // the 909 on the drum channel (10)
    var kit = [meta(0, 0x03, ascii('TR-909'))], lv = (pat.p909 && pat.p909.level) || {};
    DRUMS.forEach(function (d) {
      var v = Math.round((typeof lv[d] === 'number' ? lv[d] : 0.8) * 127);
      ((pat.drums || {})[d] || []).forEach(function (on, i) {
        if (on && v > 0) kit.push({ t: at(i), o: 2, d: [0x99, GM[d], v] }, { t: at(i) + 6, o: 1, d: [0x89, GM[d], 0] });
      });
    });
    var bytes = ascii('MThd').concat(u32(6), [0, 1, 0, 3, PPQ >> 8, PPQ & 255], chunk(head, BAR), chunk(bass, BAR), chunk(kit, BAR));
    return new Uint8Array(bytes);
  }

  function read(data) {
    var b = data instanceof Uint8Array ? data : new Uint8Array(data), p = 0;
    function need(n) { if (p + n > b.length) throw new Error('This MIDI file is cut short.'); }
    function num(n) { need(n); var v = 0; for (var i = 0; i < n; i++) v = v * 256 + b[p++]; return v; }
    function tag() { need(4); var s = String.fromCharCode(b[p], b[p + 1], b[p + 2], b[p + 3]); p += 4; return s; }
    function vl() { var v = 0, c, k = 0; do { need(1); c = b[p++]; v = v * 128 + (c & 0x7f); } while ((c & 0x80) && ++k < 4); return v; }
    if (b.length < 14 || tag() !== 'MThd') throw new Error('That isn’t a MIDI file (.mid).');
    var hlen = num(4); num(2); var tracks = num(2), div = num(2);
    p += hlen - 6;
    if (div & 0x8000) throw new Error('This MIDI file counts time in video frames. Export it again with beats (PPQ).');
    if (!div) throw new Error('This MIDI file has no timing.');
    var notes = [], tempo = 0, open = {};
    for (var k = 0; k < tracks && p + 8 <= b.length; k++) {
      var id = tag(), len = num(4), end = Math.min(b.length, p + len);
      if (id !== 'MTrk') { p = end; continue; }
      var t = 0, run = 0;
      while (p < end) {
        t += vl(); need(1);
        var st = b[p];
        if (st & 0x80) p++;
        else if (run) st = run;
        else throw new Error('This MIDI file is damaged.');
        if (st === 0xff) {
          need(1); var type = b[p++], ml = vl(); need(ml);
          if (type === 0x51 && ml === 3 && !tempo) tempo = b[p] << 16 | b[p + 1] << 8 | b[p + 2];
          p += ml; continue;
        }
        if (st === 0xf0 || st === 0xf7) { var sl = vl(); need(sl); p += sl; continue; }
        run = st;
        var hi = st & 0xf0, ch = st & 15, d1, d2 = 0;
        need(1); d1 = b[p++];
        if (hi !== 0xc0 && hi !== 0xd0) { need(1); d2 = b[p++]; }
        var key = ch * 128 + d1;
        if (hi === 0x90 && d2 > 0) { var n = { t: t, ch: ch, key: d1, vel: d2, end: null }; notes.push(n); (open[key] = open[key] || []).push(n); }
        else if (hi === 0x80 || hi === 0x90) { var q = open[key]; if (q && q.length) q.shift().end = t; }
      }
      p = end;
    }
    if (!notes.length) throw new Error('There are no notes in this MIDI file.');
    var step = div / 4, bar = div * 4, first = Math.min.apply(null, notes.map(function (n) { return n.t; }));
    var b0 = Math.floor((first + step / 2) / bar) * bar, last = Math.max.apply(null, notes.map(function (n) { return n.t; }));
    var mel = [], drums = {}, hits = 0;
    DRUMS.forEach(function (d) { drums[d] = []; for (var i = 0; i < 16; i++) drums[d].push(false); });
    notes.forEach(function (n) {
      var i = Math.round((n.t - b0) / step);
      if (i < 0 || i > 15) return;
      if (n.ch === 9) { var d = FROM_GM[n.key]; if (d && !drums[d][i]) { drums[d][i] = true; hits++; } return; }
      if (!mel[i] || n.key < mel[i].key) mel[i] = n;
    });
    var out = { bpm: tempo ? Math.max(60, Math.min(300, Math.round(60000000 / tempo))) : 120,
                info: { notes: 0, hits: hits, bar: Math.round(b0 / bar) + 1, bars: Math.floor(last / bar) + 1 } };
    if (hits) out.drums = drums;
    var keys = mel.filter(Boolean).map(function (n) { return n.key; });
    if (keys.length) {
      // into the synth's three octaves (A0 to A3), by whole octaves; notes still outside fold in
      var lo = Math.min.apply(null, keys), hiK = Math.max.apply(null, keys), shift = 0;
      while (lo + shift < BASE - 12) shift += 12;
      while (hiK + shift > BASE + 24 && lo + shift - 12 >= BASE - 12) shift -= 12;
      var acid = [];
      for (var i = 0; i < 16; i++) {
        var m = mel[i];
        if (!m) { acid.push(null); continue; }
        var semi = m.key + shift - BASE;
        while (semi < -12) semi += 12;
        while (semi > 24) semi -= 12;
        var oct = semi === 24 ? 1 : Math.floor(semi / 12), prev = mel[i - 1];
        acid.push({ active: true, degreeIndex: semi - 12 * oct, octave: oct, accent: m.vel > 100,
                    slide: i > 0 && !!prev && prev.end !== null && prev.end > m.t, _end: m.end, _t: m.t });
        out.info.notes++;
      }
      // a note held at least half a step into the next empty step goes on there: a slide to the same note (a tie)
      for (var j = 1; j < 16; j++) {
        var a = acid[j - 1];
        if (!acid[j] && a && a._end !== null && a._end - (b0 + j * step) >= step / 2) {
          acid[j] = { active: true, degreeIndex: a.degreeIndex, octave: a.octave, accent: false, slide: true, _end: a._end, _t: a._t };
        }
      }
      out.acid = acid.map(function (s) {
        return s ? { active: true, degreeIndex: s.degreeIndex, octave: s.octave, accent: s.accent, slide: s.slide }
                 : { active: false, degreeIndex: 0, octave: 0, accent: false, slide: false };
      });
      out.scale = 'chromatic';                    // every note exactly as written
      out.p303 = { tune: 0 };
    }
    return out;
  }

  root.NevetMidi = { write: write, read: read, GM: GM };
})(typeof window !== 'undefined' ? window : this);
