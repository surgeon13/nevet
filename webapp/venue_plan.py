"""Venue plans: a small drawing of an event's rooms, in real metres. Tables with numbered seats, the bar, the stage, walls,
doors and the rest (the outdoor event map, garden_map.py, is for the big picture round it).

An event can have several plans (the hall, the yard, upstairs). A plan is one JSON document:
  {"room": {"w", "h"}, "items": [{"id", "t", "x", "y", "w", "h", "r", "n", "label", "c", "place"}], "open", "dim"}
x, y is the middle of an item in metres from the top left corner, w and h its size, r its turn in degrees, n its seats;
place links a bar or register to its point of sale (places.py). open: people may choose their own seats. dim: how strongly
the picture underneath shows (a photo of the real floor plan, to trace over).

Who sits where is kept beside it (event_seats): a hero, or a typed name, on seat n of an item. A hero has one seat in an
event. The organizer and the admin draw and seat people; everyone signed in can look, and take a free seat if it's open.
"""
import json
import math
import re
from datetime import datetime

import farm_db

# type: (group, emoji, label, width, depth, seats), sizes in metres. The page draws them (static/js/venue-plan.js).
ITEMS = {
    "round": ("Seating", "⚪", "Round table", 1.5, 1.5, 6),
    "table": ("Seating", "▭", "Long table", 2.0, 0.8, 6),
    "high": ("Seating", "🍸", "High table", 0.7, 0.7, 0),
    "chair": ("Seating", "🪑", "Chair", 0.5, 0.5, 1),
    "row": ("Seating", "💺", "Row of chairs", 4.0, 0.6, 7),
    "sofa": ("Seating", "🛋️", "Sofa", 2.0, 0.9, 3),
    "bench": ("Seating", "🪵", "Bench", 1.8, 0.4, 4),
    "bar": ("Food and drink", "🍹", "Bar", 4.0, 0.8, 0),
    "food": ("Food and drink", "🍲", "Food table", 2.4, 0.8, 0),
    "kitchen": ("Food and drink", "👩‍🍳", "Kitchen", 3.0, 2.5, 0),
    "water": ("Food and drink", "🚰", "Water", 0.6, 0.6, 0),
    "stage": ("Party", "🎤", "Stage", 4.0, 2.5, 0),
    "dj": ("Party", "🎧", "DJ booth", 2.0, 1.0, 0),
    "dance": ("Party", "🪩", "Dance floor", 5.0, 4.0, 0),
    "speaker": ("Party", "🔊", "Speaker", 0.7, 0.7, 0),
    "screen": ("Party", "📽️", "Screen", 3.0, 0.2, 0),
    "photo": ("Party", "📸", "Photo corner", 2.0, 1.5, 0),
    "tree": ("Party", "🎄", "Festive tree", 1.4, 1.4, 0),
    "fire": ("Party", "🔥", "Fire", 1.5, 1.5, 0),
    "gifts": ("Party", "🎁", "Gifts", 1.2, 0.8, 0),
    "wall": ("Building", "🧱", "Wall", 4.0, 0.2, 0),
    "door": ("Building", "🚪", "Door", 1.0, 0.2, 0),
    "window": ("Building", "🪟", "Window", 1.5, 0.2, 0),
    "column": ("Building", "⬛", "Column", 0.4, 0.4, 0),
    "stairs": ("Building", "🪜", "Stairs", 1.2, 3.0, 0),
    "entrance": ("Services", "🎟️", "Entrance", 1.8, 1.0, 0),
    "exit": ("Services", "🏃", "Emergency exit", 1.2, 0.6, 0),
    "wc": ("Services", "🚻", "Toilets", 2.0, 2.0, 0),
    "coats": ("Services", "🧥", "Cloakroom", 2.0, 1.0, 0),
    "aid": ("Services", "⛑️", "First aid", 1.0, 1.0, 0),
    "extinguisher": ("Services", "🧯", "Fire extinguisher", 0.5, 0.5, 0),
    "power": ("Services", "🔌", "Power", 0.5, 0.5, 0),
    "plant": ("Services", "🪴", "Plant", 0.7, 0.7, 0),
    "tent": ("Big things", "⛺", "Tent", 6.0, 4.0, 0),
    "parking": ("Big things", "🅿️", "Parking", 10.0, 5.0, 0),
    "zone": ("Big things", "▨", "Area", 4.0, 3.0, 0),
    "text": ("Big things", "🔤", "Text", 2.0, 0.6, 0),
}
MAX_ITEMS, MAX_SEATS, MAX_PLANS, NAME_MAX, LABEL_MAX = 600, 40, 12, 40, 40
ROOM_MIN, ROOM_MAX = 2, 1000                          # metres a side: a tea room to a festival field
IMAGE_MAX = 3 * 1024 * 1024
_ID = re.compile(r"[a-z0-9]{1,12}")
_COLOR = re.compile(r"#[0-9a-f]{6}")


class Conflict(ValueError):
    """Somebody else changed the plan since it was opened."""


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _num(v, lo, hi, default=None):
    try:
        n = float(v)
        if not math.isfinite(n):
            raise ValueError
    except (TypeError, ValueError):
        if default is None:
            raise ValueError("A size or place in the plan isn't a number.")
        return default
    return round(max(lo, min(hi, n)), 3)


def _text(v, limit):
    return " ".join(str(v or "").split())[:limit]


def clean(doc):
    """A plan as a page sends it, checked: known things only, sensible numbers. Raises ValueError."""
    if not isinstance(doc, dict) or not isinstance(doc.get("room"), dict) or not isinstance(doc.get("items"), list):
        raise ValueError("That isn't a plan.")
    if len(doc["items"]) > MAX_ITEMS:
        raise ValueError(f"A plan can hold {MAX_ITEMS} things at most. Use another plan for the next room.")
    w, h = (_num(doc["room"].get(k), ROOM_MIN, ROOM_MAX) for k in ("w", "h"))
    items, ids = [], set()
    for it in doc["items"]:
        if not isinstance(it, dict) or it.get("t") not in ITEMS:
            raise ValueError("There's something in the plan this Nevet doesn't know.")
        i = str(it.get("id") or "")
        if not _ID.fullmatch(i) or i in ids:
            raise ValueError("Two things in the plan have the same number.")
        ids.add(i)
        out = {"id": i, "t": it["t"], "x": _num(it.get("x"), 0, w), "y": _num(it.get("y"), 0, h),
               "w": _num(it.get("w"), 0.1, ROOM_MAX), "h": _num(it.get("h"), 0.1, ROOM_MAX), "r": _num(it.get("r"), -3600, 3600, 0) % 360}
        n = int(_num(it.get("n"), 0, MAX_SEATS, 0))
        if n:
            out["n"] = n
        if _text(it.get("label"), LABEL_MAX):
            out["label"] = _text(it.get("label"), LABEL_MAX)
        if isinstance(it.get("c"), str) and _COLOR.fullmatch(it["c"].lower()):
            out["c"] = it["c"].lower()
        if isinstance(it.get("place"), int) and it["place"] > 0:
            out["place"] = it["place"]
        items.append(out)
    return {"room": {"w": w, "h": h}, "items": items, "open": bool(doc.get("open")), "dim": _num(doc.get("dim"), 0, 1, 0.5)}


# ---------------------------------------------------------------- rooms to start from
def _maker():
    items = []

    def add(t, x, y, r=0, **kw):
        _g, _e, _l, w, h, n = ITEMS[t]
        it = {"id": f"i{len(items) + 1}", "t": t, "x": x, "y": y, "w": w, "h": h, "r": r, "n": n, **kw}
        items.append(it)
        return it
    return items, add


def _party(add):
    add("dance", 6, 3.7, w=5, h=3.6)
    add("dj", 6, 1, w=2.2)
    add("speaker", 3.9, 0.9)
    add("speaker", 8.1, 0.9)
    add("bar", 13, 3.6, 90, w=4)
    add("tree", 1.4, 1.4)
    for k in range(6):
        add("round", 2.4 + (k % 3) * 3.4, 7.1 + (k // 3) * 2.6, label=str(k + 1))
    add("high", 11, 1.4)
    add("high", 11, 5.8)
    add("entrance", 12.6, 10.5)
    add("coats", 12.8, 8.6)
    add("wc", 13, 6.9, w=1.8, h=1.6)


def _dinner(add):
    for k in range(8):
        add("table", 2.4 + (k % 4) * 3.75, 3.6 + (k // 4) * 3, w=2.2, n=8, label=str(k + 1))
    add("food", 5, 0.8, w=3)
    add("bar", 11, 0.8, w=3)
    add("stage", 8, 9, w=4, h=1.6)
    add("entrance", 14.8, 9.2)


def _club(add):
    add("stage", 8, 1.5, w=6, h=2.6)
    add("dj", 8, 0.9)
    add("speaker", 4.3, 1.6, w=1, h=1)
    add("speaker", 11.7, 1.6, w=1, h=1)
    add("dance", 8, 6, w=9, h=6.4)
    add("bar", 1.2, 6.5, 90, w=6)
    for y in (3.6, 6, 8.4):
        add("sofa", 14.9, y, 90)
        add("high", 13.6, y)
    add("entrance", 13.6, 11.2)
    add("coats", 10.8, 11.2)
    add("wc", 2, 10.8)
    add("exit", 6.5, 11.6)


def _show(add):
    add("screen", 5, 0.25, w=4)
    add("stage", 5, 2.1, w=6, h=1.8)
    for k in range(7):
        add("row", 5.1, 4.4 + k * 1.05, w=7.4, n=13, label="ABCDEFG"[k])
    add("entrance", 5, 12.4)


def _field(add):
    add("stage", 40, 7, w=14, h=8)
    add("dance", 40, 22, w=26, h=18, label="In front of the stage")
    add("dj", 40, 6, w=3)
    for k in range(4):
        add("food", 8, 14 + k * 6, 90, w=5, h=3)
    add("bar", 72, 18, 90, w=10, h=3)
    add("tent", 68, 34, w=10, h=8, label="Chill-out")
    add("fire", 20, 42, w=3, h=3)
    add("wc", 73, 46, w=8, h=3)
    add("aid", 62, 46, w=4, h=3)
    add("water", 55, 46, w=2, h=2)
    add("zone", 14, 52, w=22, h=12, label="Camping")
    add("parking", 40, 56, w=20, h=6)
    add("entrance", 58, 58, w=5, h=2)


def _yard(add):
    add("fire", 8, 6, w=1.6, h=1.6)
    for k in range(6):
        a = math.radians(k * 60)
        add("bench", round(8 + 3 * math.cos(a), 2), round(6 + 3 * math.sin(a), 2), round((k * 60 + 90) % 360), label=str(k + 1))
    add("food", 13.8, 3, 90)
    add("table", 13, 8, w=2.2, n=8, label="7")
    add("water", 13.9, 5.2)
    add("entrance", 2, 11.2)


TEMPLATES = {
    "party": ("🎉", "Party in a hall", 14, 11, _party), "dinner": ("🍽️", "Dinner at long tables", 16, 10, _dinner),
    "club": ("🪩", "Club night", 16, 12, _club), "show": ("🎭", "Show with rows of chairs", 10, 13, _show),
    "yard": ("🔥", "Yard with a fire", 16, 12, _yard), "field": ("🎪", "Festival field", 80, 60, _field),
    "empty": ("⬜", "Empty room", 10, 8, lambda add: None),
}
BY_KIND = {"party": "party", "festival": "field", "campfire": "yard", "gathering": "yard", "workshop": "show", "market": "field"}


def template(tid):
    _e, _n, w, h, fill = TEMPLATES.get(tid) or TEMPLATES["empty"]
    items, add = _maker()
    fill(add)
    return clean({"room": {"w": w, "h": h}, "items": items})


# ---------------------------------------------------------------- the plans
def _conn():
    return farm_db.get_conn()


def row(pid, conn=None):
    own = conn is None
    conn = conn or _conn()
    r = conn.execute("SELECT id, event_id, name, doc, version, image_type, updated_at FROM event_plans WHERE id = ?", (pid,)).fetchone()
    if own:
        conn.close()
    return r


def create(event_id, name, template_id=None, copy_from=None, user_id=None):
    conn = _conn()
    try:
        if conn.execute("SELECT COUNT(*) FROM event_plans WHERE event_id = ?", (event_id,)).fetchone()[0] >= MAX_PLANS:
            raise ValueError(f"An event can have {MAX_PLANS} plans at most.")
        image = image_type = None
        if copy_from:
            src = conn.execute("SELECT name, doc, image, image_type FROM event_plans WHERE id = ?", (copy_from,)).fetchone()
            if not src:
                raise ValueError("That plan isn't there any more.")
            doc, image, image_type = json.loads(src["doc"]), src["image"], src["image_type"]
            for it in doc["items"]:                    # (registers belong to the other event)
                it.pop("place", None)
            name = name or src["name"]
        else:
            doc = template(template_id)
        cur = conn.execute("INSERT INTO event_plans (event_id, name, doc, image, image_type, updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (event_id, _text(name, NAME_MAX) or "The hall", json.dumps(doc), image, image_type, user_id, _now()))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def save(pid, version, doc=None, name=None, user_id=None):
    """The changed plan. Seats that aren't there any more are given up. Returns the new version."""
    conn = _conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        r = row(pid, conn)
        if not r:
            raise ValueError("This plan isn't there any more.")
        if r["version"] != version:
            raise Conflict("Somebody else changed this plan. Here's the newest one.")
        d = clean(doc) if doc is not None else json.loads(r["doc"])
        conn.execute("UPDATE event_plans SET doc = ?, name = ?, version = version + 1, updated_by = ?, updated_at = ? WHERE id = ?",
                     (json.dumps(d), _text(name, NAME_MAX) or r["name"], user_id, _now(), pid))
        seats = {it["id"]: it.get("n", 0) for it in d["items"]}
        for s in conn.execute("SELECT item, n FROM event_seats WHERE plan_id = ?", (pid,)).fetchall():
            if s["n"] > seats.get(s["item"], 0):
                conn.execute("DELETE FROM event_seats WHERE plan_id = ? AND item = ? AND n = ?", (pid, s["item"], s["n"]))
        conn.commit()
        return version + 1
    finally:
        conn.close()


def delete(pid):
    conn = _conn()
    conn.execute("DELETE FROM event_seats WHERE plan_id = ?", (pid,))
    conn.execute("DELETE FROM event_plans WHERE id = ?", (pid,))
    conn.commit()
    conn.close()


def set_image(pid, data):
    """The picture to trace over (JPEG, PNG or WebP), or None to take it away."""
    kind = None
    if data:
        if len(data) > IMAGE_MAX:
            raise ValueError("That picture is too big (3 MB at most).")
        kind = ("image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n"
                else "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None)
        if not kind:
            raise ValueError("Use a JPEG or PNG picture.")
    conn = _conn()
    conn.execute("UPDATE event_plans SET image = ?, image_type = ?, version = version + 1, updated_at = ? WHERE id = ?", (data or None, kind, _now(), pid))
    conn.commit()
    conn.close()


def image(pid):
    conn = _conn()
    r = conn.execute("SELECT image, image_type FROM event_plans WHERE id = ?", (pid,)).fetchone()
    conn.close()
    return (bytes(r["image"]), r["image_type"]) if r and r["image"] else None


def count(event_id):
    conn = _conn()
    n = conn.execute("SELECT COUNT(*) FROM event_plans WHERE event_id = ?", (event_id,)).fetchone()[0]
    conn.close()
    return n


def others(event_id):
    """Plans of other events, to copy (the newest first)."""
    conn = _conn()
    out = [dict(r) for r in conn.execute("SELECT p.id, p.name, e.title AS event FROM event_plans p JOIN events e ON e.id = p.event_id "
                                         "WHERE e.deleted_at IS NULL AND e.id != ? ORDER BY p.updated_at DESC LIMIT 30", (event_id,))]
    conn.close()
    return out


def plans(event_id):
    """Every plan of an event with its seats: [{id, name, version, doc, image, seats: [{item, n, hero, name}]}]."""
    conn = _conn()
    out = []
    for r in conn.execute("SELECT id, name, doc, version, image_type, updated_at FROM event_plans WHERE event_id = ? ORDER BY id", (event_id,)).fetchall():
        seats = conn.execute("SELECT s.item, s.n, s.grower_id AS hero, COALESCE(g.name, s.name) AS name FROM event_seats s "
                             "LEFT JOIN growers g ON g.id = s.grower_id WHERE s.plan_id = ? AND (s.grower_id IS NULL OR g.deleted_at IS NULL) "
                             "ORDER BY s.item, s.n", (r["id"],)).fetchall()
        out.append({"id": r["id"], "name": r["name"], "version": r["version"], "doc": json.loads(r["doc"]),
                    "image": bool(r["image_type"]), "seats": [dict(s) for s in seats]})
    conn.close()
    return out


# ---------------------------------------------------------------- who sits where
def table_name(it):
    """What people call it: "Table 4", "Sofa", "Row B"."""
    label = it.get("label") or ""
    kind = {"round": "Table", "table": "Table", "row": "Row"}.get(it["t"], ITEMS[it["t"]][2])
    return f"{kind} {label}".strip() if not label or len(label) <= 4 else label


def seat(pid, item, n, hero=None, name=None):
    """Puts a hero (who leaves any other seat in this event) or a typed name on a seat, or frees it."""
    conn = _conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        r = row(pid, conn)
        it = next((i for i in json.loads(r["doc"])["items"] if i["id"] == item), None) if r else None
        if not it or not 1 <= n <= it.get("n", 0):
            raise ValueError("That seat isn't there any more.")
        conn.execute("DELETE FROM event_seats WHERE plan_id = ? AND item = ? AND n = ?", (pid, item, n))
        name = _text(name, LABEL_MAX)
        if hero:
            if not conn.execute("SELECT 1 FROM growers WHERE id = ? AND deleted_at IS NULL", (hero,)).fetchone():
                raise ValueError("There's no such hero.")
            conn.execute("DELETE FROM event_seats WHERE grower_id = ? AND plan_id IN (SELECT id FROM event_plans WHERE event_id = ?)", (hero, r["event_id"]))
        if hero or name:
            conn.execute("INSERT INTO event_seats (plan_id, item, n, grower_id, name) VALUES (?, ?, ?, ?, ?)", (pid, item, n, hero or None, None if hero else name))
        conn.commit()
    finally:
        conn.close()


def take(pid, item, n, me):
    """A free seat for yourself, where the organizer lets people choose."""
    r = row(pid)
    if not r or not json.loads(r["doc"]).get("open"):
        raise ValueError("The organizer gives out the seats here.")
    conn = _conn()
    taken = conn.execute("SELECT grower_id FROM event_seats WHERE plan_id = ? AND item = ? AND n = ?", (pid, item, n)).fetchone()
    conn.close()
    if taken and taken["grower_id"] != me:
        raise ValueError("Somebody was just before you. Choose another seat.")
    seat(pid, item, n, hero=me)


def stand_up(event_id, me):
    conn = _conn()
    conn.execute("DELETE FROM event_seats WHERE grower_id = ? AND plan_id IN (SELECT id FROM event_plans WHERE event_id = ?)", (me, event_id))
    conn.commit()
    conn.close()


def unseated(event_id):
    """Who said they're coming and has no seat yet: [{hero, name, guests: how many of theirs aren't seated}]."""
    import events
    all_seats = [s for p in plans(event_id) for s in p["seats"]]
    heroes = {s["hero"] for s in all_seats if s["hero"]}
    names = [s["name"] for s in all_seats if not s["hero"]]
    out = []
    for r in events.rsvps(event_id):
        if r["answer"] != "going":
            continue
        guests = [g for g in (guest_name(r["name"], k + 1) for k in range(r["guests"] or 0)) if g not in names]
        if r["grower_id"] not in heroes or guests:
            out.append({"hero": None if r["grower_id"] in heroes else r["grower_id"], "name": r["name"], "guests": guests})
    return out


def guest_name(name, k):
    return _text(f"{name} +{k}", LABEL_MAX)


def seat_everyone(pid):
    """Gives everyone who's coming (and their guests, next to them) a free seat, table by table, keeping company together
    where a table has room. Returns (seated, left without a seat)."""
    r = row(pid)
    if not r:
        raise ValueError("This plan isn't there any more.")
    p = next(x for x in plans(r["event_id"]) if x["id"] == pid)
    used = {(s["item"], s["n"]) for s in p["seats"]}
    free = {it["id"]: [n for n in range(1, it.get("n", 0) + 1) if (it["id"], n) not in used] for it in p["doc"]["items"]}
    waiting = sorted(unseated(r["event_id"]), key=lambda u: -(len(u["guests"]) + bool(u["hero"])))
    seated = left = 0
    for u in waiting:
        party = ([(u["hero"], None)] if u["hero"] else []) + [(None, g) for g in u["guests"]]
        fits = [i for i, ns in free.items() if len(ns) >= len(party)]
        # the table that's started but has room (company!), and then the smallest room that fits
        fits.sort(key=lambda i: (len(free[i]) == next(it.get("n", 0) for it in p["doc"]["items"] if it["id"] == i), len(free[i])))
        spots = [(fits[0], n) for n in free[fits[0]][:len(party)]] if fits else [(i, n) for i, ns in free.items() for n in ns][:len(party)]
        for (item, n), (hero, name) in zip(spots, party):
            seat(pid, item, n, hero=hero, name=name)
            free[item].remove(n)
            seated += 1
        left += len(party) - len(spots)
    return seated, left


def seats_of(event_id):
    """{hero id: "The hall, Table 4, seat 2"}: for the event page and the spreadsheet."""
    out = {}
    for p in plans(event_id):
        items = {it["id"]: it for it in p["doc"]["items"]}
        for s in p["seats"]:
            if s["hero"] and s["item"] in items:
                it = items[s["item"]]
                out[s["hero"]] = f"{p['name']}, {table_name(it)}" + (f", seat {s['n']}" if it.get("n", 0) > 1 else "")
    return out


def numbers(event_id):
    """{"plans", "seats", "taken"} of an event."""
    ps = plans(event_id)
    return {"plans": len(ps), "seats": sum(it.get("n", 0) for p in ps for it in p["doc"]["items"]), "taken": sum(len(p["seats"]) for p in ps)}


def export(event_id):
    return [{"name": p["name"], "room": p["doc"]["room"], "items": p["doc"]["items"],
             "seating": [{"at": table_name(next((i for i in p["doc"]["items"] if i["id"] == s["item"]), {"t": "chair"})), "seat": s["n"], "name": s["name"]}
                         for s in p["seats"]]} for p in plans(event_id)]
