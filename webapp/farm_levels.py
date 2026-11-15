"""Levels for the 3D farm's village view, like the levels in a village game: three places on the farm have a level,
and it only grows from what really happens in the garden and among its people:

* the garden beds, with every plant added to the garden;
* the waterflow (the pond and the pump at first), with every watering: its level brings the farm's water, a spring
  brook, a lily pond, the east river, a waterfall, the west river, fountains, the lake, rapids, a water wheel and a
  rainbow (static/js/farm3d.js, STREAMS and POOLS);
* the mother tree, with every hero on the farm.

Each has one measure. Level 1 comes with the first `first` of it, and every next level needs GROW times as much as the
one before (so early levels come quickly and later ones take real work), up to MAX. Everything is counted from the
records that are already there, so levels never need saving and can't be bought or faked, and the measures only ever
add up, so a level never goes back down.

levels() -> [{id, name, emoji, view, level, value, shown, next, pct, grows, (waterflow: stages)}] for the farm page
(static/js/farm3d.js draws a bubble with the level on each place).
"""
import math

import farm_db

GROW = 1.6
MAX = 20

# id, name, emoji, view, what makes it grow, unit (for "12 waterings"), first level at
PLACES = [
    ("garden", "Garden beds", "🌱", "village", "every plant added to the garden", "plants", 1),
    ("waterflow", "Waterflow", "💧", "village", "every watering", "waterings", 1),
    ("mother", "Mother tree", "🌳", "village", "every hero on the farm", "heroes", 1),
]
# what the waterflow's levels bring to the farm (static/js/farm3d.js builds them)
WATER_STAGES = [
    (0, "the pond and the pump"), (2, "a spring brook into the pond"), (4, "a lily pond on the brook"),
    (6, "the east river out of the pond"), (8, "a waterfall at the spring"), (10, "the west river past the mother tree"),
    (12, "fountains by the dance field"), (14, "the lake, with a jetty and a boat"), (16, "rapids and a second waterfall"),
    (18, "a water wheel and its mill"), (20, "a rainbow over the waterfall"),
]


def at(level, first):
    """How much of the measure level `level` needs (0 for level 0)."""
    return 0 if level <= 0 else first * GROW ** (level - 1)


def level_of(value, first):
    """-> (level, share of the way to the next level 0..1)."""
    if value < first:
        return 0, max(0.0, value / first)
    lv = min(MAX, int(math.floor(math.log(value / first, GROW) + 1e-9)) + 1)
    if lv >= MAX:
        return MAX, 1.0
    lo, hi = at(lv, first), at(lv + 1, first)
    return lv, max(0.0, min(1.0, (value - lo) / (hi - lo)))


def measures(conn=None):
    """{place id: value} from the records (each one on its own, so a missing table only leaves that one at 0)."""
    own = conn is None
    conn = conn or farm_db.get_conn()
    out = {}

    def one(key, sql):
        try:
            out[key] = conn.execute(sql).fetchone()[0] or 0
        except Exception:                               # (an old database: that place stays at level 0)
            out[key] = 0
    one("garden", "SELECT COUNT(*) FROM assets WHERE asset_type = 'plant'")
    one("waterflow", "SELECT COUNT(*) FROM logs WHERE log_type = 'watering'")
    one("mother", "SELECT COUNT(*) FROM growers WHERE deleted_at IS NULL")
    if own:
        conn.close()
    return out


ONE = {"heroes": "hero", "matches": "match", "kinds of plants": "kind of plant"}


def _shown(value, unit):
    v = round(value, 1) if isinstance(value, float) and value % 1 else int(value)
    if v == 1:
        unit = ONE.get(unit, unit[:-1] if unit.endswith("s") else unit)
    return f"{v:g} {unit}" if isinstance(v, float) else f"{v} {unit}"


def levels(conn=None):
    m = measures(conn)
    out = []
    for pid, name, emoji, view, grows, unit, first in PLACES:
        value = m.get(pid, 0) or 0
        lv, pct = level_of(value, first)
        nxt = None if lv >= MAX else at(lv + 1, first)
        if nxt is not None:                            # (a count's next level is a whole number of them)
            nxt = round(nxt, 1) if first < 1 else int(math.ceil(nxt - 1e-9))
            lo = at(lv, first) if first < 1 else math.ceil(at(lv, first) - 1e-9)
            pct = max(0.0, min(1.0, (value - lo) / ((nxt - lo) or 1)))
        out.append({"id": pid, "name": name, "emoji": emoji, "view": view, "level": lv, "value": value,
                    "shown": _shown(value, unit), "next": nxt, "next_shown": _shown(nxt, unit) if nxt is not None else None,
                    "pct": round(pct, 3), "grows": grows})
        if pid == "waterflow":                          # what its water is now, and what the next level brings
            have = [t for need, t in WATER_STAGES if need <= lv]
            ahead = [(need, t) for need, t in WATER_STAGES if need > lv]
            out[-1].update(water_now=have, water_next={"level": ahead[0][0], "what": ahead[0][1]} if ahead else None)
    return out
