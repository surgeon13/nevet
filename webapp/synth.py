"""The party synth's patterns (the first part of Nevet Music): saved with your hero, shared with everyone on this Nevet,
passed to a friend as a short code, and a starter library with one simple pattern per style, from disco to jungle.

A pattern is everything the synth plays (static/js/party-synth.js, with AcidEngine from kg13-acid-space):

    {"v": 1, "bpm": 124, "swing": 0, "scale": "phrygian",
     "acid":  16 x {"active", "degreeIndex", "accent", "slide", "octave"},     the TB-303 line (notes are steps of the scale)
     "drums": {"bd" | "sd" | "cp" | "ch" | "oh" | "rs": 16 x true/false},      the TR-909
     "p303":  {"wave", "cutoff", "reso", "depth", "decay", "accent", "drive", "tune"},
     "p909":  {"level" | "tune" | "decay": {drum: number}},
     "mute":  {"tb303", "tr909"}}

clean() is the only way in: whatever a browser or a code sends, what's kept has exactly this shape, with every number
in range. The starter patterns are original, written for learning each style's trick; they copy no song.
"""
import base64
import binascii
import json
import zlib
from datetime import datetime

import farm_db

SCALES = {"phrygian": 7, "minor": 7, "minorPent": 5, "harmMinor": 7, "chromatic": 12}   # notes in each (+ the octave on top)
DRUMS = ("bd", "sd", "cp", "ch", "oh", "rs")
WAVES = ("sawtooth", "square")
P303 = {"cutoff": (60, 6000, 420), "reso": (0.5, 28, 12), "depth": (0, 1.5, 0.7), "decay": (0.03, 0.8, 0.22),
        "accent": (0, 1.5, 0.6), "drive": (0, 1, 0.22), "tune": (-12, 12, 0)}
P909 = {"level": (0, 1), "tune": (-12, 12), "decay": (0, 1)}
P909_DEFAULT = {"level": {"bd": 1, "sd": 0.8, "cp": 0.8, "ch": 0.6, "oh": 0.6, "rs": 0.6},
                "tune": {d: 0 for d in DRUMS}, "decay": {d: 0.5 for d in DRUMS}}
BPM = (60, 300)
SWING_MAX = 0.6
STEPS = 16
NAME_MAX = 40
PER_HERO = 200                      # saved patterns per hero
CODE_PREFIX = "NEVETSYNTH1:"
CODE_MAX = 1500


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v or v in (float("inf"), float("-inf")):
        return default
    return round(min(hi, max(lo, v)), 4)


def clean(data):
    """The pattern in its one shape, every value in range (ValueError if it isn't a pattern at all)."""
    if not isinstance(data, dict):
        raise ValueError("That isn't a synth pattern.")
    acid = data.get("acid")
    if not isinstance(acid, list) or len(acid) != STEPS:
        raise ValueError("A pattern has 16 steps.")
    scale = data.get("scale") if data.get("scale") in SCALES else "phrygian"
    top = SCALES[scale]
    steps = []
    for i, s in enumerate(acid):
        if not isinstance(s, dict):
            raise ValueError("One of the steps isn't right.")
        on = bool(s.get("active"))
        steps.append({"active": on, "degreeIndex": int(round(_num(s.get("degreeIndex"), 0, top, 0))),
                      "accent": on and bool(s.get("accent")), "slide": on and i > 0 and bool(s.get("slide")),
                      "octave": int(round(_num(s.get("octave"), -1, 1, 0)))})
    din = data.get("drums") if isinstance(data.get("drums"), dict) else {}
    drums = {d: [bool(x) for x in din[d]] if isinstance(din.get(d), list) and len(din[d]) == STEPS else [False] * STEPS
             for d in DRUMS}
    pin = data.get("p303") if isinstance(data.get("p303"), dict) else {}
    p303 = {"wave": pin.get("wave") if pin.get("wave") in WAVES else "sawtooth"}
    for k, (lo, hi, default) in P303.items():
        p303[k] = _num(pin.get(k), lo, hi, default)
    gin = data.get("p909") if isinstance(data.get("p909"), dict) else {}
    p909 = {}
    for grp, (lo, hi) in P909.items():
        vals = gin.get(grp) if isinstance(gin.get(grp), dict) else {}
        p909[grp] = {d: _num(vals.get(d), lo, hi, P909_DEFAULT[grp][d]) for d in DRUMS}
    mute = data.get("mute") if isinstance(data.get("mute"), dict) else {}
    return {"v": 1, "bpm": int(round(_num(data.get("bpm"), BPM[0], BPM[1], 128))), "swing": _num(data.get("swing"), 0, SWING_MAX, 0),
            "scale": scale, "acid": steps, "drums": drums, "p303": p303, "p909": p909,
            "mute": {"tb303": bool(mute.get("tb303")), "tr909": bool(mute.get("tr909"))}}


def _name(name):
    name = " ".join(str(name or "").split())[:NAME_MAX]
    return name or "My pattern"


# ---------- codes: a pattern as one line of text, to send to a friend (on this Nevet or any other)
def to_code(data):
    d = clean(data)
    p = d["p303"]
    packed = [1, d["bpm"], round(d["swing"] * 100), list(SCALES).index(d["scale"]),
              [int(s["active"]) | s["accent"] << 1 | s["slide"] << 2 | (s["octave"] + 1) << 3 | s["degreeIndex"] << 5 for s in d["acid"]],
              [sum(1 << i for i, on in enumerate(d["drums"][k]) if on) for k in DRUMS],
              [WAVES.index(p["wave"]), round(p["cutoff"]), round(p["reso"] * 10), round(p["depth"] * 100), round(p["decay"] * 1000),
               round(p["accent"] * 100), round(p["drive"] * 100), round(p["tune"])],
              [round(d["p909"]["level"][k] * 100) for k in DRUMS], [round(d["p909"]["tune"][k]) for k in DRUMS],
              [round(d["p909"]["decay"][k] * 100) for k in DRUMS], int(d["mute"]["tb303"]) | int(d["mute"]["tr909"]) << 1]
    raw = json.dumps(packed, separators=(",", ":")).encode()
    return CODE_PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("=")


def from_code(code):
    code = "".join(str(code or "").split())            # (chat apps wrap long lines)
    if not code.startswith(CODE_PREFIX) or len(code) > CODE_MAX:
        raise ValueError("That isn't a Nevet synth code. It starts with " + CODE_PREFIX)
    body = code[len(CODE_PREFIX):]
    try:
        z = zlib.decompressobj()
        raw = z.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)), 8192)
        if not z.eof:                                    # cut short (or far too big): its checksum never came
            raise ValueError
        v, bpm, swing, scale, acid, drums, p303, lv, tn, dc, mute = json.loads(raw)
        if v != 1:
            raise ValueError
        data = {"bpm": bpm, "swing": swing / 100, "scale": list(SCALES)[scale],
                "acid": [{"active": bool(s & 1), "accent": bool(s & 2), "slide": bool(s & 4), "octave": (s >> 3 & 3) - 1,
                          "degreeIndex": s >> 5} for s in acid],
                "drums": {k: [bool(drums[j] >> i & 1) for i in range(STEPS)] for j, k in enumerate(DRUMS)},
                "p303": {"wave": WAVES[p303[0]], "cutoff": p303[1], "reso": p303[2] / 10, "depth": p303[3] / 100,
                         "decay": p303[4] / 1000, "accent": p303[5] / 100, "drive": p303[6] / 100, "tune": p303[7]},
                "p909": {"level": {k: lv[j] / 100 for j, k in enumerate(DRUMS)}, "tune": {k: tn[j] for j, k in enumerate(DRUMS)},
                         "decay": {k: dc[j] / 100 for j, k in enumerate(DRUMS)}},
                "mute": {"tb303": bool(mute & 1), "tr909": bool(mute & 2)}}
    except (ValueError, TypeError, IndexError, KeyError, zlib.error, binascii.Error):
        raise ValueError("That code is broken: copy the whole line, from " + CODE_PREFIX + " to the end.") from None
    return clean(data)


# ---------- saved patterns
def _view(r, me):
    return {"id": r["id"], "name": r["name"], "by": r["by"], "mine": r["grower_id"] == me, "shared": bool(r["shared"]),
            "updated": r["updated_at"], "data": json.loads(r["data"])}


def lists(me):
    """{"mine": your patterns, "shared": the ones others shared here}, newest first."""
    conn = farm_db.get_conn()
    try:
        q = ("SELECT p.*, g.name AS by FROM synth_presets p JOIN growers g ON g.id = p.grower_id "
             "WHERE g.deleted_at IS NULL AND {} ORDER BY p.updated_at DESC, p.id DESC")
        mine = conn.execute(q.format("p.grower_id = ?"), (me,)).fetchall() if me else []
        shared = conn.execute(q.format("p.shared = 1 AND p.grower_id != ?") + " LIMIT 200", (me or 0,)).fetchall()
    finally:
        conn.close()
    return {"mine": [_view(r, me) for r in mine], "shared": [_view(r, me) for r in shared]}


def _own(conn, preset_id, me):
    r = conn.execute("SELECT * FROM synth_presets WHERE id = ?", (preset_id,)).fetchone()
    if not r:
        raise ValueError("That pattern isn't there any more.")
    if r["grower_id"] != me:
        raise ValueError("That's someone else's pattern: save it as a new one of yours.")
    return r


def save(me, name, data, shared=False, preset_id=None):
    """Saves a new pattern (or over one of yours, given its id). Returns its id."""
    d = json.dumps(clean(data), separators=(",", ":"))
    now = datetime.now().isoformat(timespec="seconds")
    conn = farm_db.get_conn()
    try:
        if preset_id:
            _own(conn, int(preset_id), me)
            conn.execute("UPDATE synth_presets SET name = ?, data = ?, shared = ?, updated_at = ? WHERE id = ?",
                         (_name(name), d, int(bool(shared)), now, int(preset_id)))
            conn.commit()
            return int(preset_id)
        if conn.execute("SELECT COUNT(*) FROM synth_presets WHERE grower_id = ?", (me,)).fetchone()[0] >= PER_HERO:
            raise ValueError(f"You have {PER_HERO} patterns saved: delete some first.")
        cur = conn.execute("INSERT INTO synth_presets (grower_id, name, data, shared, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (me, _name(name), d, int(bool(shared)), now, now))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def set_shared(preset_id, me, shared):
    conn = farm_db.get_conn()
    try:
        _own(conn, preset_id, me)
        conn.execute("UPDATE synth_presets SET shared = ? WHERE id = ?", (int(bool(shared)), preset_id))
        conn.commit()
    finally:
        conn.close()


def remove(preset_id, me, is_admin=False):
    """Deletes one of your patterns (an admin can also take down a shared one)."""
    conn = farm_db.get_conn()
    try:
        r = conn.execute("SELECT * FROM synth_presets WHERE id = ?", (preset_id,)).fetchone()
        if not r:
            raise ValueError("That pattern isn't there any more.")
        if r["grower_id"] != me and not (is_admin and r["shared"]):
            raise ValueError("That's someone else's pattern.")
        conn.execute("DELETE FROM synth_presets WHERE id = ?", (preset_id,))
        conn.commit()
    finally:
        conn.close()


# ---------- the starter library: one simple, original pattern per style, oldest first
def _line(text, scale):
    """'0! - 0^~ 3' -> 16 steps: a number is a step of the scale, ^ / v an octave up / down, ! an accent, ~ a slide, - a rest."""
    toks = text.split()
    assert len(toks) == STEPS, text
    out = []
    for t in toks:
        if t == "-":
            out.append({"active": False, "degreeIndex": 0, "accent": False, "slide": False, "octave": 0})
            continue
        deg = int("".join(c for c in t if c.isdigit()))
        assert deg <= SCALES[scale], t
        out.append({"active": True, "degreeIndex": deg, "accent": "!" in t, "slide": "~" in t, "octave": t.count("^") - t.count("v")})
    return out


def _beat(**rows):
    return {d: [c == "x" for c in rows.get(d, "." * STEPS)] for d in DRUMS}


def _style(sid, name, when, where, about, try_, bpm, scale, line, drums, swing=0, p303=None, level=None, tune=None, decay=None):
    p909 = {"level": dict(P909_DEFAULT["level"], **(level or {})), "tune": dict(P909_DEFAULT["tune"], **(tune or {})),
            "decay": dict(P909_DEFAULT["decay"], **(decay or {}))}
    data = clean({"bpm": bpm, "swing": swing, "scale": scale, "acid": _line(line, scale), "drums": drums,
                  "p303": p303 or {}, "p909": p909})
    return {"id": "style-" + sid, "name": name, "when": when, "where": where, "about": about, "try": try_, "data": data}


FOUR = "x...x...x...x..."          # the kick on every beat
BACK = "....x.......x..."          # 2 and 4
OFF = "..x...x...x...x."           # between the kicks

LIBRARY = [
    _style("disco", "Disco", "late 1970s", "New York and Munich",
           "The bass jumps between a note and the same note an octave up, over a kick on every beat and an open hi-hat "
           "between the kicks. That steady four-on-the-floor is where all the styles below come from.",
           "Mute the 909 and listen to the octave bounce alone. Then change the second half to another note.",
           118, "minor", "0 - 0^ - 0 - 0^ - 3 - 3^ - 3 - 3^ -",
           _beat(bd=FOUR, cp=BACK, oh=OFF, ch="x...x...x...x..."),
           p303={"wave": "sawtooth", "cutoff": 900, "reso": 5, "depth": 0.3, "decay": 0.2, "accent": 0.3, "drive": 0.1, "tune": 3},
           level={"ch": 0.45}),
    _style("chicago-house", "Chicago house", "mid-1980s", "Chicago",
           "House kept disco's kick on every beat and moved it to drum machines. The bass sits between the kicks, "
           "so kick and bass take turns.",
           "Listen to the kick and the bass taking turns. Put a clap on the last step for a lift into the next bar.",
           122, "minor", "- - 0 - - - 0 - - - 0 - - - 2 -",
           _beat(bd=FOUR, cp=BACK, oh=OFF),
           p303={"wave": "square", "cutoff": 650, "reso": 6, "depth": 0.4, "decay": 0.3, "accent": 0.4, "drive": 0.15}),
    _style("acid-house", "Acid house", "1987", "Chicago",
           "House with the TB-303 bass box, its filter turned by hand while it plays. Accents (pink steps) make notes "
           "shout, slides (the blue line) make them glide.",
           "Hold Cutoff and turn it slowly up and down while it plays, then add Reso for the squelch. That's the whole trick.",
           124, "phrygian", "0! - 0 0^~ - 0 1~ 0 0! - 2 0 - 0^ 0~ -",
           _beat(bd=FOUR, cp=BACK, oh=OFF),
           p303={"wave": "sawtooth", "cutoff": 380, "reso": 22, "depth": 0.9, "decay": 0.25, "accent": 0.9, "drive": 0.25}),
    _style("techno", "Techno", "late 1980s", "Detroit",
           "Techno made the drum machine faster and more machine-like. The hi-hats run in 16ths and the bass lands every "
           "three steps, across the kick's four.",
           "Count the bass: every three steps against the kick's four. Then add a little swing on the 909 tab.",
           130, "minor", "0 - - 0 - - 0 - - 0 - - 0^ - - -",
           _beat(bd=FOUR, cp=BACK, oh=OFF, ch="xx.xxx.xxx.xxx.x"),
           p303={"wave": "square", "cutoff": 800, "reso": 10, "depth": 0.5, "decay": 0.15, "accent": 0.5, "drive": 0.2, "tune": -2},
           level={"ch": 0.4}),
    _style("breakbeat", "Breakbeat", "early 1990s", "UK raves",
           "The kick stops playing on every beat: the drums are a broken beat, like the breaks DJs looped from funk "
           "records. Rave acts like The Prodigy built tracks on beats like this, with a loud, gritty bass riff on top.",
           "Turn Drive up for grit. Move the second kick (step 11) one step either way and hear the beat change.",
           135, "minor", "0! - - 0 - - 0^ - 0! - - 0 - 3 - -",
           _beat(bd="x.........x.....", sd=BACK, ch="x.x.x.x.x.x.x.x."),
           p303={"wave": "sawtooth", "cutoff": 1400, "reso": 12, "depth": 0.7, "decay": 0.2, "accent": 0.8, "drive": 0.6}),
    _style("acid-techno", "Acid techno", "mid-1990s", "London",
           "Faster and rougher than acid house: the 303 runs in non-stop 16ths with lots of drive, and the filter does "
           "all the talking.",
           "Drive and Reso up, then ride the Cutoff. Tune the kick down a little on the 909 tab for weight.",
           140, "phrygian", "0! 0 0^ 0 0! 1~ 0 0 0! 0 0^ 0 2~ 0 0^! 0",
           _beat(bd=FOUR, cp=BACK, oh=OFF),
           p303={"wave": "sawtooth", "cutoff": 600, "reso": 20, "depth": 1.0, "decay": 0.15, "accent": 0.8, "drive": 0.85},
           tune={"bd": -3}),
    _style("jungle", "Jungle", "mid-1990s", "London",
           "Fast, broken drums over a deep bass that moves at half the speed. The drums rush and the bass rolls slowly "
           "underneath.",
           "Mute the 909 and hear how slow the bass really is. Bring the drums back: fast and slow at once.",
           165, "minor", "0 - - - - - - - - - 0 - - 0 4~ -",
           _beat(bd="x.........x.....", sd=BACK, ch="x.x.x.x.x.x.x.x."),
           p303={"wave": "sawtooth", "cutoff": 200, "reso": 3, "depth": 0.15, "decay": 0.6, "accent": 0.2, "drive": 0.1}),
]


def library():
    return LIBRARY
