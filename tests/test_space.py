"""Zooming out of the farm into space (farm-space.js): the sky's arithmetic is right, and the page is told roughly
where the farm is on the Earth (only roughly, and more roughly for a guest)."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import garden_map

SPACE_JS = Path(__file__).resolve().parent.parent / "webapp" / "static" / "js" / "farm-space.js"


def _node(script):
    if not shutil.which("node"):
        if os.environ.get("CI"):
            raise AssertionError("node is needed for the sky test")
        pytest.skip("node isn't installed")
    code = f"const S = require({json.dumps(str(SPACE_JS))}).NevetSpace, A = S.astro;\n{script}"
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_sky_is_where_it_really_is():
    out = _node("""
      const at = s => A.jd(new Date(s));
      const lon = v => ((Math.atan2(v[1], v[0]) * 180 / Math.PI) % 360 + 360) % 360;
      console.log(JSON.stringify({
        newMoon: A.phaseName(at('2024-01-11T11:57Z')), fullMoon: A.phaseName(at('2024-01-25T17:54Z')),
        firstQuarter: A.phaseName(at('2024-01-18T03:53Z')),
        equinox: A.sunLon(at('2024-03-20T03:06Z')), solstice: A.sunLon(at('2024-06-20T20:51Z')),
        era2000: A.era(2451545) * 180 / Math.PI,
        earthAtEquinox: lon(A.helio('earth', at('2024-03-20T03:06Z'))),
        jupiterOpp: [lon(A.helio('jupiter', at('2023-11-03T05:00Z'))), lon(A.helio('earth', at('2023-11-03T05:00Z')))],
        marsOpp: [lon(A.helio('mars', at('2022-12-08T05:00Z'))), lon(A.helio('earth', at('2022-12-08T05:00Z')))],
        saturnR: Math.hypot.apply(null, A.helio('saturn', at('2025-01-01T00:00Z'))),
        levels: S.levels, AT: S.AT, MAX: S.MAX,
        dists: S.levels.slice(1).map(S.distFor)
      }));
    """)
    assert out["newMoon"] == "New moon" and out["fullMoon"] == "Full moon" and out["firstQuarter"] == "First quarter"
    assert min(out["equinox"], 360 - out["equinox"]) < 0.5                         # the Sun at the March equinox: 0 degrees
    assert abs(out["solstice"] - 90) < 0.5
    assert abs(out["era2000"] - 280.46) < 0.01                                      # the Earth's turn at J2000
    assert abs(out["earthAtEquinox"] - 180) < 0.5
    for planet, earth in (out["jupiterOpp"], out["marsOpp"]):                     # at opposition: lined up with the Earth
        assert abs((planet - earth + 180) % 360 - 180) < 2.5
    assert 9.0 < out["saturnR"] < 10.1
    assert out["levels"] == ["clouds", "earth", "moon", "inner", "solar", "stars", "galaxy"]
    d = out["dists"]
    assert all(out["AT"] < a < b <= out["MAX"] for a, b in zip(d, d[1:])), d      # each level further than the last


def _space(client):
    page = client.get("/farm").get_data(as_text=True)
    return json.loads(re.search(r"window\.NEVET_FARM = (.*?);</script>", page).group(1))["space"]


def test_the_page_knows_roughly_where_the_farm_is(member, guest):
    import farm_db
    conn = farm_db.get_conn()
    conn.execute("DELETE FROM app_settings WHERE key = 'map_home'")
    conn.commit()
    conn.close()
    s = _space(member)
    assert s["lat"] is None and s["lng"] is None and s["earth"].endswith("img/earth.png") and s["here"]   # (the page guesses)
    garden_map.set_home(32.08531, 34.78177, 15)
    try:
        assert (_space(member)["lat"], _space(member)["lng"]) == (32.1, 34.8)
        assert (_space(guest)["lat"], _space(guest)["lng"]) == (32, 35)
    finally:
        conn = farm_db.get_conn()
        conn.execute("DELETE FROM app_settings WHERE key = 'map_home'")
        conn.commit()
        conn.close()
