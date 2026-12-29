"""An event's menu: what there is to eat and drink, in sections, with prices if it's sold.

One menu per event, one JSON document:
  {"note", "public", "sections": [{"id", "name", "place", "items": [{"id", "name", "about", "price", "tags", "out", "reg"}]}]}
price is in cents (None: nothing shown, 0: "Free"). place is the register (a point of sale at the event,
places.py) that sells the section: what has a price in it is on that register too, linked by reg. The register then says what
it costs and whether it's sold out, wherever it was changed. public: people without an account may read it
(the QR code on the tables); otherwise only members can. The organizer and the admin write it.
"""
import json
import re
from datetime import datetime

import farm_db
import places

# key: (emoji, label, a diet people can pick on the page)
TAGS = {
    "vegan": ("🌱", "Vegan", True), "vegetarian": ("🥕", "Vegetarian", True), "gluten_free": ("🌾", "Gluten-free", True),
    "kosher": ("✡️", "Kosher", True), "spicy": ("🌶️", "Spicy", False), "alcohol": ("🍷", "Alcohol", False),
    "nuts": ("🥜", "Has nuts", False), "dairy": ("🥛", "Has dairy", False), "eggs": ("🥚", "Has eggs", False),
    "gluten": ("🍞", "Has gluten", False), "fish": ("🐟", "Has fish", False), "sesame": ("🫘", "Has sesame", False),
}
START = ("Food", "Drinks", "Sweets")
MAX_SECTIONS, MAX_ITEMS, NAME_MAX, ABOUT_MAX, NOTE_MAX = 30, 300, 40, 200, 300
_ID = re.compile(r"[a-z0-9]{1,12}")
NEWER = "Somebody else changed the menu just now. Here's the newest one: make your change again."


class Conflict(ValueError):
    """Somebody else changed the menu since it was opened."""


def _text(v, limit):
    return " ".join(str(v or "").split())[:limit]


def _empty():
    return {"note": "", "public": False, "sections": [{"id": f"s{k}", "name": n, "place": None, "items": []} for k, n in enumerate(START, 1)]}


def clean(doc):
    """A menu as a page sends it, checked. Raises ValueError."""
    if not isinstance(doc, dict) or not isinstance(doc.get("sections"), list):
        raise ValueError("That isn't a menu.")
    if len(doc["sections"]) > MAX_SECTIONS:
        raise ValueError(f"A menu can have {MAX_SECTIONS} sections at most.")
    ids, sections, count = set(), [], 0

    def new_id(v):
        if not isinstance(v, str) or not _ID.fullmatch(v) or v in ids:
            raise ValueError("Two things on the menu have the same number.")
        ids.add(v)
        return v
    for s in doc["sections"]:
        if not isinstance(s, dict) or not isinstance(s.get("items"), list) or not _text(s.get("name"), NAME_MAX):
            raise ValueError("Every section needs a name.")
        out = {"id": new_id(s.get("id")), "name": _text(s["name"], NAME_MAX), "items": [],
               "place": s["place"] if type(s.get("place")) is int and s["place"] > 0 else None}
        for it in s["items"]:
            if not isinstance(it, dict) or not _text(it.get("name"), NAME_MAX):
                raise ValueError("Everything on the menu needs a name.")
            price = it.get("price")
            if price is not None and (type(price) is not int or not 0 <= price <= places.PRICE_MAX):
                raise ValueError("A price on the menu isn't a number.")
            tags = it.get("tags") if isinstance(it.get("tags"), list) else []
            out["items"].append({"id": new_id(it.get("id")), "name": _text(it["name"], NAME_MAX), "about": _text(it.get("about"), ABOUT_MAX),
                                 "price": price, "tags": [t for t in TAGS if t in tags], "out": bool(it.get("out")),
                                 "reg": it["reg"] if type(it.get("reg")) is int and it["reg"] > 0 else None})
            count += 1
        sections.append(out)
    if count > MAX_ITEMS:
        raise ValueError(f"A menu can have {MAX_ITEMS} things at most.")
    return {"note": _text(doc.get("note"), NOTE_MAX), "public": bool(doc.get("public")), "sections": sections}


def get(event_id):
    """(the menu, its version); an empty one, version 0, when there's none yet."""
    conn = farm_db.get_conn()
    r = conn.execute("SELECT doc, version FROM event_menus WHERE event_id = ?", (event_id,)).fetchone()
    conn.close()
    return (json.loads(r["doc"]), r["version"]) if r else (_empty(), 0)


def save(event_id, version, doc, user, push=(), drop=()):
    """Saves the menu, and keeps the registers its sections are sold at in step (sell()): push names the things that were
    changed (their name, price or being sold out goes to the register), drop the register items to take off sale."""
    doc = clean(doc)
    now = datetime.now().isoformat(timespec="seconds")
    if get(event_id)[1] != version:
        raise Conflict(NEWER)
    sell(event_id, doc, user, set(push), set(drop))
    conn = farm_db.get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        r = conn.execute("SELECT version FROM event_menus WHERE event_id = ?", (event_id,)).fetchone()
        if (r["version"] if r else 0) != version:
            raise Conflict(NEWER)
        conn.execute("INSERT INTO event_menus (event_id, doc, version, updated_by, updated_at) VALUES (?, ?, 1, ?, ?) ON CONFLICT(event_id) DO UPDATE "
                     "SET doc = excluded.doc, version = version + 1, updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                     (event_id, json.dumps(doc), user["id"], now))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- the registers it's sold at
def points(event_id):
    """The event's registers, with everything on them: [{id, name, items}]."""
    return [{"id": p["id"], "name": p["name"], "items": p.get("items", [])} for p in places.board(event_id)["places"] if p["pos"]]


def _live(event_id):
    return {i["id"]: dict(i, place=p["id"]) for p in points(event_id) for i in p["items"]}


def sell(event_id, doc, user, push, drop):
    """Puts what's in a section with a register on that register, and links it. Only for registers this person may run."""
    at, live = {p["id"]: p for p in points(event_id)}, _live(event_id)
    old = {i["reg"] for s in get(event_id)[0]["sections"] for i in s["items"] if i["reg"]}
    todo = []

    def mine(place):
        if not places.can_run(place, user):
            raise ValueError(f"Only the crew of {at[place]['name']} can change what it sells. Ask them to add you.")
    for s in doc["sections"]:
        s["place"] = s["place"] if s["place"] in at else None
        for i in s["items"]:
            i["reg"] = i["reg"] if s["place"] and (i["reg"] in live or i["reg"] in old) else None
            row = live.get(i["reg"])
            if row and row["place"] != s["place"]:               # it moved to a section that's sold somewhere else
                drop.add(i["reg"])
                i["reg"] = row = None
            if s["place"] and ((i["reg"] is None and i["price"] is not None) or (i["id"] in push and (row or i["price"] is not None))):
                mine(s["place"])
                todo.append((s, i, row))
    kept = {i["reg"] for s in doc["sections"] for i in s["items"]}
    drop = [d for d in drop if d in old and d in live and d not in kept]
    for d in drop:
        mine(live[d]["place"])
    for d in drop:
        places.delete_item(d, user["id"])
    for s, i, row in todo:
        row = row or next((r for r in at[s["place"]]["items"] if r["item"].casefold() == i["name"].casefold() and r["id"] not in drop), None)
        fields = {"item": i["name"], "price_cents": i["price"], "section": s["name"][:places.SECTION_MAX]}
        if i["out"] and not (row and row["out"]):
            fields["qty"] = 0
        elif not i["out"] and row and row["out"] and i["id"] in push:
            fields["qty"] = None                                 # there's more of it, and nobody counted how much
        i["reg"] = places.save_item(s["place"], fields, user["id"], row["id"] if row else None)
    for s in doc["sections"]:
        for i in s["items"]:
            i["out"] = i["out"] and not i["reg"]                 # (a linked thing's stock says whether it's sold out)


# ---------------------------------------------------------------- adding many at once
def _ids(doc):
    """New ids, one after another, that nothing on the menu has."""
    k = max([int(re.sub(r"\D", "", x["id"]) or 0) for s in doc["sections"] for x in [s] + s["items"]] or [0])
    while True:
        k += 1
        yield f"m{k}"


def _section(doc, name, ids):
    s = next((s for s in doc["sections"] if s["name"].casefold() == name.casefold()), None)
    if not s:
        s = {"id": next(ids), "name": name, "place": None, "items": []}
        doc["sections"].append(s)
    return s


def _item(ids, name, about="", price=None, reg=None):
    return {"id": next(ids), "name": name, "about": about, "price": price, "tags": [], "out": False, "reg": reg}


_PRICE = re.compile(r"^(.*\S)[\s.…:–—-]+(?:[₪$€£]\s*)?(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:[₪$€£]|nis|ils)?$", re.I)
_SIGNED = re.compile(r"^(.*\S)\s*[₪$€£]\s*(\d{1,6}(?:[.,]\d{1,2})?)$")


def paste(doc, text):
    """A typed list: a line that ends in ":" (or starts with #) begins a section; "Name, what's in it 25" is one thing."""
    ids, section, n = _ids(doc), None, 0
    for line in str(text or "")[:20000].splitlines():
        line = line.strip().lstrip("•*").strip()
        if line.startswith("- "):
            line = line[2:].strip()
        if not line:
            continue
        if line.endswith(":") or line.startswith("#"):
            name = _text(line.strip("#: "), NAME_MAX)
            section = _section(doc, name, ids) if name else section
            continue
        m = _SIGNED.match(line) or _PRICE.match(line)
        price = places.money_cents(m.group(2).replace(",", ".")) if m else None
        name, _, about = (m.group(1).rstrip(" -–—:.…") if m else line).partition(",")
        section = section or (doc["sections"][0] if doc["sections"] else _section(doc, START[0], ids))
        if _text(name, NAME_MAX):
            section["items"].append(_item(ids, _text(name, NAME_MAX), _text(about, ABOUT_MAX), price))
            n += 1
    if not n:
        raise ValueError("Write one thing a line, like: Lentil soup, with bread 25")
    return n


def bring(doc, event_id, place_id):
    """Everything a register at the event sells, linked to it."""
    reg = next((r for r in points(event_id) if r["id"] == place_id), None)
    if not reg:
        raise ValueError("That register isn't at this event.")
    have, ids, n = {i["reg"] for s in doc["sections"] for i in s["items"]}, _ids(doc), 0
    for i in reg["items"]:
        if i["for_sale"] and i["id"] not in have:
            name = i["section"] or reg["name"]
            s = _section(doc, _text(name, NAME_MAX), ids)
            if s["place"] != reg["id"] and s["items"]:           # (that section is sold somewhere else, or nowhere)
                s = _section(doc, _text(f"{name[:18]}, {reg['name']}", NAME_MAX), ids)
            s["place"] = reg["id"]
            s["items"].append(_item(ids, _text(i["item"], NAME_MAX), "", i["price_cents"], i["id"]))
            n += 1
    if not n:
        raise ValueError("Everything it sells is on the menu already." if reg["items"] else "That register has nothing for sale yet.")
    return n


def copy(event_id, from_event):
    """Another event's menu instead of this one (registers stay with their own event)."""
    doc, version = get(from_event)
    if not version:
        raise ValueError("That event has no menu.")
    shown = view(from_event)
    for s, t in zip(doc["sections"], shown["sections"]):
        s["place"] = None
        for i, j in zip(s["items"], t["items"]):
            i.update(price=j["price"], reg=None, out=False)
    doc["public"] = get(event_id)[0]["public"]
    return doc


def others(event_id):
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT e.id, e.title FROM event_menus m JOIN events e ON e.id = m.event_id WHERE m.event_id != ? AND e.deleted_at IS NULL "
                        "ORDER BY e.starts_at DESC LIMIT 30", (event_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- reading it
def view(event_id):
    """The menu as people see it: what's sold at a register with the register's price, and sold out when it has none left
    (or it was taken off the register)."""
    doc, _v = get(event_id)
    if any(i["reg"] for s in doc["sections"] for i in s["items"]):
        live = _live(event_id)
        for i in (i for s in doc["sections"] for i in s["items"] if i["reg"]):
            row = live.get(i["reg"])
            i["out"] = row["out"] if row else True
            if row:
                i["price"] = row["price_cents"]
    return doc


def numbers(event_id):
    doc = view(event_id)
    items = [i for s in doc["sections"] for i in s["items"]]
    return {"items": len(items), "sections": [s["name"] for s in doc["sections"] if s["items"]], "out": sum(i["out"] for i in items), "public": doc["public"]}


def export(event_id):
    return [{"section": s["name"], "items": [{"name": i["name"], "about": i["about"], "price": None if i["price"] is None else i["price"] / 100,
                                             "tags": [TAGS[t][1] for t in i["tags"]], "sold_out": i["out"]} for i in s["items"]]}
            for s in view(event_id)["sections"] if s["items"]]
