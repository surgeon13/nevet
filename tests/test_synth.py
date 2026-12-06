"""The party synth's patterns (synth.py): one checked shape, codes, saved and shared patterns, and the starter styles."""
import copy

import pytest

import farm_db
import synth
from conftest import SEED, _client

H = {"X-CSRF-Token": "test-token"}


def pattern(**changes):
    d = copy.deepcopy(synth.LIBRARY[2]["data"])
    d.update(changes)
    return d


def test_the_starter_styles_are_the_seven_simple_ones():
    assert [s["name"] for s in synth.LIBRARY] == ["Disco", "Chicago house", "Acid house", "Techno", "Breakbeat", "Acid techno", "Jungle"]
    assert len({s["id"] for s in synth.LIBRARY}) == 7
    for s in synth.LIBRARY:
        assert synth.clean(s["data"]) == s["data"]                       # already in the one shape
        assert s["about"] and s["try"] and s["when"] and s["where"]
        assert any(st["active"] for st in s["data"]["acid"]) and any(s["data"]["drums"]["bd"])
    bpm = {s["name"]: s["data"]["bpm"] for s in synth.LIBRARY}
    assert bpm["Disco"] < bpm["Chicago house"] < bpm["Techno"] < bpm["Acid techno"] < bpm["Jungle"]
    assert synth.LIBRARY[0]["data"]["acid"][2] == {"active": True, "degreeIndex": 0, "accent": False, "slide": False, "octave": 1}


def test_clean_keeps_one_shape_and_every_number_in_range():
    d = pattern(bpm=999, swing=-3, scale="nonsense", extra="dropped")
    d["acid"][0].update(slide=True, degreeIndex=99, octave=5)
    d["acid"][1] = {"active": False, "accent": True, "slide": True, "degreeIndex": 3}
    d["p303"].update(cutoff=10 ** 9, reso="loud", wave="noise")
    d["p909"]["level"]["bd"] = 7
    d["drums"]["cp"] = [True] * 5                                       # not 16 steps: an empty row
    d["mute"] = "yes"
    c = synth.clean(d)
    assert c["bpm"] == 300 and c["swing"] == 0 and c["scale"] == "phrygian" and "extra" not in c
    assert c["acid"][0] == {"active": True, "degreeIndex": 7, "accent": True, "slide": False, "octave": 1}   # the first step can't slide
    assert c["acid"][1] == {"active": False, "degreeIndex": 3, "accent": False, "slide": False, "octave": 0}
    assert c["p303"]["cutoff"] == 6000 and c["p303"]["reso"] == 12 and c["p303"]["wave"] == "sawtooth"
    assert c["p909"]["level"]["bd"] == 1 and c["drums"]["cp"] == [False] * 16
    assert c["mute"] == {"tb303": False, "tr909": False}
    for bad in (None, [], "x", {"acid": []}, {"acid": [1] * 16}):
        with pytest.raises(ValueError):
            synth.clean(bad)


def test_codes_carry_a_pattern_exactly():
    for s in synth.LIBRARY:
        code = synth.to_code(s["data"])
        assert code.startswith(synth.CODE_PREFIX) and len(code) < 200
        assert synth.from_code(code) == s["data"]
    code = synth.to_code(synth.LIBRARY[0]["data"])
    wrapped = code[:30] + "\n  " + code[30:70] + " " + code[70:]             # (a chat app wrapped it)
    assert synth.from_code(wrapped) == synth.LIBRARY[0]["data"]
    for bad in ("", "hello", synth.CODE_PREFIX, synth.CODE_PREFIX + "!!!", code[:-6], synth.CODE_PREFIX + "A" * 3000):
        with pytest.raises(ValueError):
            synth.from_code(bad)


def test_saving_loading_sharing_and_deleting(app, member):
    dana, noa = SEED["ids"]["Dana"], SEED["ids"]["Noa"]
    other = _client(app, noa)
    j = member.get("/api/synth").get_json()
    assert j["member"] and len(j["styles"]) == 7 and j["mine"] == []
    j = member.post("/api/synth", json={"action": "save", "name": "  My   acid  ", "data": pattern(bpm=131)}, headers=H).get_json()
    pid = j["saved"]
    assert [(p["id"], p["name"], p["shared"], p["data"]["bpm"]) for p in j["mine"]] == [(pid, "My acid", False, 131)]
    assert other.get("/api/synth").get_json()["shared"] == []                      # only Dana sees it
    j = member.post("/api/synth", json={"action": "share", "id": pid, "shared": True}, headers=H).get_json()
    assert j["mine"][0]["shared"]
    seen = other.get("/api/synth").get_json()["shared"]
    assert [(p["name"], p["by"], p["mine"]) for p in seen] == [("My acid", "Dana", False)]
    # Noa can't save over it or delete it, only load it (and save it as her own)
    for body in ({"action": "save", "id": pid, "name": "Mine now", "data": pattern()}, {"action": "delete", "id": pid},
                 {"action": "share", "id": pid, "shared": False}):
        r = other.post("/api/synth", json=body, headers=H)
        assert r.status_code == 400, body
    assert other.post("/api/synth", json={"action": "save", "name": "Copy", "data": seen[0]["data"]}, headers=H).get_json()["mine"][0]["name"] == "Copy"
    # Dana saves over hers, then deletes it
    j = member.post("/api/synth", json={"action": "save", "id": pid, "name": "Better acid", "data": pattern(bpm=133), "shared": True}, headers=H).get_json()
    assert (j["saved"], j["mine"][0]["name"], j["mine"][0]["data"]["bpm"]) == (pid, "Better acid", 133)
    assert member.post("/api/synth", json={"action": "save", "name": "x", "data": {"acid": []}}, headers=H).status_code == 400
    assert member.post("/api/synth", json={"action": "delete", "id": pid}, headers=H).get_json()["mine"] == []
    assert member.post("/api/synth", json={"action": "nope"}, headers=H).status_code == 400
    conn = farm_db.get_conn()
    conn.execute("DELETE FROM synth_presets WHERE grower_id IN (?, ?)", (dana, noa))
    conn.commit()
    conn.close()


def test_codes_through_the_api_and_admins_can_take_down_shared_ones(app, member, admin):
    code = member.post("/api/synth", json={"action": "code", "data": pattern(bpm=127)}, headers=H).get_json()["code"]
    assert member.post("/api/synth", json={"action": "decode", "code": code}, headers=H).get_json()["data"]["bpm"] == 127
    assert "isn't a Nevet synth code" in member.post("/api/synth", json={"action": "decode", "code": "hi"}, headers=H).get_json()["error"]
    pid = member.post("/api/synth", json={"action": "save", "name": "Private", "data": pattern()}, headers=H).get_json()["saved"]
    assert admin.post("/api/synth", json={"action": "delete", "id": pid}, headers=H).status_code == 400     # not shared: not theirs to delete
    member.post("/api/synth", json={"action": "share", "id": pid, "shared": True}, headers=H)
    assert admin.post("/api/synth", json={"action": "delete", "id": pid}, headers=H).status_code == 200
    assert member.get("/api/synth").get_json()["mine"] == []


def test_viewers_get_the_styles_only(app, guest):
    j = guest.get("/api/synth").get_json()
    assert not j["member"] and len(j["styles"]) == 7 and j["mine"] == [] and j["shared"] == []
    assert guest.post("/api/synth", json={"action": "code", "data": pattern()}, headers=H).status_code in (401, 403)


def test_a_purged_hero_takes_their_patterns(app):
    gid = farm_db.create_hero("Temp", "farmer", "{}", None)
    synth.save(gid, "Temp groove", pattern(), shared=True)
    assert synth.lists(SEED["ids"]["Dana"])["shared"][0]["by"] == "Temp"
    farm_db.delete_hero(gid, "Michael")
    assert synth.lists(SEED["ids"]["Dana"])["shared"] == []                  # a hero in the bin: their shared ones hide
    farm_db.purge_hero(gid)
    conn = farm_db.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM synth_presets WHERE grower_id = ?", (gid,)).fetchone()[0] == 0
    conn.close()


def _node(script, payload):
    import json
    import os
    import shutil
    import subprocess
    from pathlib import Path
    if not shutil.which("node"):
        if os.environ.get("CI"):
            raise AssertionError("node is needed for the MIDI test")
        pytest.skip("node isn't installed")
    midi = Path(__file__).resolve().parent.parent / "webapp" / "static" / "js" / "synth-midi.js"
    code = f"const M = require({json.dumps(str(midi))}).NevetMidi; const IN = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n{script}"
    r = subprocess.run(["node", "-e", code], input=json.dumps(payload), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_midi_files_carry_every_style_there_and_back():
    """Each style as a .mid and read back gives the same notes, accents, slides, drums and tempo (as exact notes:
    the read pattern is chromatic, with the key in the notes)."""
    out = _node("""
        const res = IN.map(p => {
          const a = M.write(p, 'x'), got = M.read(a);
          const again = M.write(Object.assign({}, p, got, {p303: Object.assign({}, p.p303, got.p303), p909: p.p909}), 'x');
          return {same: Buffer.from(a).equals(Buffer.from(again)), bpm: got.bpm, info: got.info, head: Buffer.from(a.slice(0, 4)).toString(),
                  slides: got.acid.filter(s => s.slide).length, accents: got.acid.filter(s => s.accent).length};
        });
        console.log(JSON.stringify(res));""", [s["data"] for s in synth.LIBRARY])
    for s, r in zip(synth.LIBRARY, out):
        d = s["data"]
        assert r["head"] == "MThd" and r["same"], s["name"]
        assert r["bpm"] == d["bpm"] and r["info"]["bar"] == 1 and r["info"]["bars"] == 1
        assert r["info"]["notes"] == sum(st["active"] for st in d["acid"]), s["name"]
        assert r["info"]["hits"] == sum(sum(row) for row in d["drums"].values()), s["name"]
        assert r["accents"] == sum(st["accent"] for st in d["acid"]) and r["slides"] == sum(st["slide"] and d["acid"][i - 1]["active"] for i, st in enumerate(d["acid"]))


def test_reading_midi_from_elsewhere():
    """A file from a DAW: a C minor bass line two octaves up, on a later bar, a long note and a drum part; and files
    that aren't MIDI at all."""
    out = _node(r"""
        const vlq = n => { const o = [n & 127]; while ((n >>= 7)) o.unshift((n & 127) | 128); return o; };
        const u32 = n => [n >>> 24 & 255, n >>> 16 & 255, n >>> 8 & 255, n & 255];
        const trk = ev => { let b = [], last = 0; ev.forEach(([t, ...d]) => { b.push(...vlq(t - last), ...d); last = t; });
                            b.push(0, 255, 47, 0); return [...Buffer.from('MTrk'), ...u32(b.length), ...b]; };
        const div = 480, st = div / 4, bar = div * 4;
        // bar 2: C3 (48) + 24 = C5 72 on step 0 (loud), Eb5 on step 4 held for 3 steps, G5 on step 8; kick + snare on ch 10
        const mel = [[bar, 0x90, 72, 120], [bar + 100, 0x80, 72, 0], [bar + 4 * st, 0x90, 75, 80], [bar + 7 * st - 10, 0x80, 75, 0],
                     [bar + 8 * st, 0x90, 79, 80], [bar + 8 * st + 60, 0x90, 79, 0]];
        const drums = [[bar, 0x99, 36, 100], [bar + 10, 0x89, 36, 0], [bar + 4 * st, 0x99, 38, 100], [bar + 4 * st + 10, 0x99, 38, 0],
                       [bar + 4 * st + 11, 0x99, 81, 100]];   // (a triangle: no 909 drum for it)
        const tempo = [[0, 255, 81, 3, 0x07, 0xa1, 0x20]];          // 500000 us = 120 BPM
        const file = Uint8Array.from([...Buffer.from('MThd'), ...u32(6), 0, 1, 0, 3, div >> 8, div & 255, ...trk(tempo), ...trk(mel), ...trk(drums)]);
        const got = M.read(file);
        const errs = [Uint8Array.from([1, 2, 3]), Uint8Array.from(Buffer.from('MThd')), file.slice(0, 40)].map(b => { try { M.read(b); return null; } catch (e) { return e.message; } });
        console.log(JSON.stringify({got, errs}));""", None)
    got = out["got"]
    assert got["bpm"] == 120 and got["scale"] == "chromatic" and got["info"] == {"notes": 3, "hits": 2, "bar": 2, "bars": 2}
    semis = [(s["degreeIndex"] + 12 * s["octave"]) if s["active"] else None for s in got["acid"]]
    # brought down two octaves into the synth's range: C3 is 3 semitones above A2 (A1 + 12)
    assert semis[:9] == [15, None, None, None, 18, 18, 18, None, 22], semis
    assert got["acid"][0]["accent"] and not got["acid"][4]["accent"]
    assert [got["acid"][i]["slide"] for i in (4, 5, 6)] == [False, True, True]      # the long note: held on
    assert got["drums"]["bd"][0] and got["drums"]["sd"][4] and sum(map(sum, got["drums"].values())) == 2
    assert out["errs"][0] and "MIDI" in out["errs"][0] and all(out["errs"])
