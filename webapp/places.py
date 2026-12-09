"""Places on the map that do things: venues that host events, and points of sale and service that share live data.

Any point or area on a map (garden_map.py: the garden map, or an event's map) can be a place:

* a **venue** (on the garden map) hosts events (events.venue_id), up to its capacity. Its panel on the map lists the
  events there and plans a new one there.
* a **point of sale or service** (a bar, food stall, farm stand, shop, token booth, info point, first aid, water,
  storage...) shares how it's doing (open, busy, closed, needs help, sold out), its opening hours and what it
  offers, and what it has: items, with a price if it sells them (pos.py is its register), and a stock count that goes
  down with every sale and a "low" mark. Every change to the stock is kept with its time (place_moves).
* **supplies** move between places (place_flows): a point asks for something ("2 kegs of beer"), another place sends
  it (its stock goes down) and it arrives (the stock at the other end goes up). Volunteers, tokens on a cash run,
  ice, water, power: anything with a name and an amount.

Who runs a point: its crew (anyone can join). Once a place has a crew, only the crew (and the admin) use its register and
see who bought what; everyone can still see how it's doing.

board() puts a whole map together for the control room, alerts first; feed() shares it as GeoJSON with other
programs and Nevet sites. Tables are made in farm_db.get_conn().
"""
import math
from datetime import datetime, timedelta

import farm_db
import garden_map

STATUSES = [("open", "Open", "#3f9a4f"), ("busy", "Busy", "#e69138"), ("closed", "Closed", "#8a8f8a"),
            ("help", "Needs help", "#d9534f"), ("out", "Sold out", "#8e44ad")]
STATUS = {s[0]: {"id": s[0], "label": s[1], "color": s[2]} for s in STATUSES}
FLOW_STATUS = {"asked": "Asked for", "sent": "On the way", "done": "Arrived", "cancelled": "Cancelled"}
ITEM_MAX, UNIT_MAX, NOTE_MAX, HOURS_MAX, OFFER_MAX, SECTION_MAX, STATUS_NOTE_MAX = 40, 12, 200, 80, 500, 24, 120
QTY_MAX = 1_000_000
PRICE_MAX = 10_000_000                 # in cents (100,000.00)
WAITING_MIN = 15                       # supplies asked for and not sent for this long: an alert
DONE_HOURS = 6                         # arrived supplies stay on the board this long


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _conn():
    return farm_db.get_conn()


def _num(v, lo=0, hi=QTY_MAX, whole=False):
    """A number from a form or JSON (None for empty), or ValueError."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError
    n = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    if not math.isfinite(n) or n < lo or n > hi:
        raise ValueError
    return int(round(n)) if whole else round(n, 3)


def money_cents(v):
    """'12.50' / 12.5 -> 1250 (None for empty), or ValueError."""
    n = _num(v, 0, PRICE_MAX / 100)
    return None if n is None else int(round(n * 100))


def _text(v, limit):
    return " ".join(str(v or "").split())[:limit]


def qty_text(q):
    if q is None:
        return ""
    return str(int(q)) if float(q).is_integer() else f"{q:g}"


# ---------------------------------------------------------------- the place itself

def feature(fid, conn=None):
    """A live point or area on any map (a row with the place columns), or None."""
    row = garden_map.get_feature(fid)
    return row if row and row["kind"] in ("area", "point") else None


def center(row):
    """[lng, lat] of a point, or the middle of an area."""
    import json
    g = json.loads(row["geometry"])
    if g["type"] == "Point":
        return g["coordinates"]
    ring = g["coordinates"][0][:-1] or g["coordinates"][0]
    return [round(sum(p[0] for p in ring) / len(ring), 8), round(sum(p[1] for p in ring) / len(ring), 8)]


def _extra(conn, fid):
    row = conn.execute("SELECT currency, member_discount, receipt_note, pay_account, pay_link FROM places WHERE feature_id = ?", (fid,)).fetchone()
    return {"currency": (row["currency"] if row else None) or currency_default(),
            "member_discount": (row["member_discount"] if row else None) or 0,
            "receipt_note": (row["receipt_note"] if row else None) or "",
            "pay_account": (row["pay_account"] if row else None) or "", "pay_link": (row["pay_link"] if row else None) or ""}


def currency_default():
    return farm_db.get_setting("pos_currency") or "₪"


def settings(row, conn=None):
    """Everything a place is set to: hosts events, capacity, point of sale, hours, offer, status, register settings."""
    own = conn is None
    conn = conn or _conn()
    out = (garden_map.place_props(row) or {}) | _extra(conn, row["id"])
    if own:
        conn.close()
    out["status_label"] = STATUS[out["status"]]["label"] if out.get("status") in STATUS else ""
    return out


def _upsert(conn, fid, fields, user_id):
    conn.execute("INSERT INTO places (feature_id) VALUES (?) ON CONFLICT(feature_id) DO NOTHING", (fid,))
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE places SET {sets}, updated_at = ?, updated_by = ? WHERE feature_id = ?",
                     (*fields.values(), _now(), user_id, fid))


def clean_settings(data, row):
    """Checks a place's settings. Returns (fields, error)."""
    if not isinstance(data, dict):
        return {}, "Send the place's settings as JSON."
    out = {}
    try:
        if "hosts_events" in data:
            if row["event_id"] and data["hosts_events"]:
                return {}, "Places on an event's map can't host other events. Mark venues on the garden map."
            out["hosts_events"] = 1 if data["hosts_events"] else 0
        if "capacity" in data:
            out["capacity"] = _num(data["capacity"], 0, 1_000_000, whole=True)
        if "pos" in data:
            out["pos"] = 1 if data["pos"] else 0
        if "member_discount" in data:
            out["member_discount"] = _num(data["member_discount"], 0, 100) or 0
    except (ValueError, TypeError):
        return {}, "Capacity is a number of people, and the member discount a percentage (0-100)."
    if "hours" in data:
        out["hours"] = _text(data["hours"], HOURS_MAX) or None
    if "offer" in data:
        offer = str(data["offer"] or "").strip()
        if len(offer) > OFFER_MAX:
            return {}, f"What it offers can be at most {OFFER_MAX} characters."
        out["offer"] = offer or None
    if "currency" in data:
        out["currency"] = _text(data["currency"], 4) or None
    if "receipt_note" in data:
        out["receipt_note"] = _text(data["receipt_note"], NOTE_MAX) or None
    if "pay_account" in data:                          # (payments.py: an account set up in .env, or none)
        import payments
        acc = str(data["pay_account"] or "")
        if acc and (acc not in payments.accounts() or acc == "link"):
            return {}, "That payment account isn't set up on this Nevet."
        out["pay_account"] = acc or None
    if "pay_link" in data:
        link = str(data["pay_link"] or "").strip()
        if link and (not link.startswith("https://") or len(link) > 300 or any(c.isspace() for c in link)):
            return {}, "The payment link starts with https:// (at most 300 characters)."
        out["pay_link"] = link or None
    return out, None


def save_settings(fid, fields, user_id):
    conn = _conn()
    _upsert(conn, fid, fields, user_id)
    conn.commit()
    conn.close()


def set_status(fid, status, note, user_id):
    if status not in STATUS:
        raise ValueError("unknown status")
    conn = _conn()
    _upsert(conn, fid, {"status": status, "status_note": _text(note, STATUS_NOTE_MAX) or None,
                        "status_at": _now(), "status_by": user_id, "pos": 1}, user_id)
    conn.execute("INSERT INTO place_moves (feature_id, kind, note, by_id, at) VALUES (?, 'status', ?, ?, ?)",
                 (fid, status, user_id, _now()))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- crew

def crew(fid, conn=None):
    own = conn is None
    conn = conn or _conn()
    rows = conn.execute("SELECT c.grower_id AS id, g.name, c.since FROM place_crew c JOIN growers g ON g.id = c.grower_id "
                        "WHERE c.feature_id = ? AND g.deleted_at IS NULL ORDER BY c.since", (fid,)).fetchall()
    if own:
        conn.close()
    return [dict(r) for r in rows]


def set_crew(fid, grower_id, on):
    conn = _conn()
    if on:
        conn.execute("INSERT OR IGNORE INTO place_crew (feature_id, grower_id, since) VALUES (?, ?, ?)", (fid, grower_id, _now()))
    else:
        conn.execute("DELETE FROM place_crew WHERE feature_id = ? AND grower_id = ?", (fid, grower_id))
    conn.commit()
    conn.close()


def may_set_crew(fid, user, grower_id, on):
    """Who changes a crew: anyone can leave; the first person can join a place with no crew; after that the crew
    (and the admin) add people."""
    if not user or user.get("guest"):
        return False
    if not on and grower_id == user["id"]:
        return True
    return can_run(fid, user)


def can_run(fid, user):
    """May this person use the place's register and see its customers? The admin, its crew, or anyone while it has no crew."""
    if not user or user.get("guest"):
        return False
    if user.get("is_admin"):
        return True
    people = crew(fid)
    return not people or any(p["id"] == user["id"] for p in people)


# ---------------------------------------------------------------- items: what a place has (and sells)

def _item_row(r, sold=0, sold_today=0):
    d = dict(r)
    d["sold"], d["sold_today"] = sold or 0, sold_today or 0
    d["low_now"] = d["qty"] is not None and d["low"] is not None and d["qty"] <= d["low"]
    d["out"] = d["qty"] is not None and d["qty"] <= 0
    d["for_sale"] = d["price_cents"] is not None
    return d


def items(fid, conn=None, since=None):
    """A place's items: name, unit, stock (qty: None = not counted), low mark, price (cents: None = not for sale),
    register section, how many sold (ever, and since `since`: today by default)."""
    own = conn is None
    conn = conn or _conn()
    since = since or datetime.now().strftime("%Y-%m-%dT00:00:00")
    rows = conn.execute(
        "SELECT i.*, (SELECT COALESCE(SUM(m.qty), 0) FROM place_moves m WHERE m.item_id = i.id AND m.kind = 'sold') AS sold,"
        " (SELECT COALESCE(SUM(m.qty), 0) FROM place_moves m WHERE m.item_id = i.id AND m.kind = 'sold' AND m.at >= ?) AS sold_today"
        " FROM place_items i WHERE i.feature_id = ? AND i.deleted_at IS NULL ORDER BY i.section IS NULL, i.section, i.sort, i.id",
        (since, fid)).fetchall()
    if own:
        conn.close()
    out = []
    for r in rows:
        d = _item_row(r, r["sold"], r["sold_today"])
        out.append(d)
    return out


def get_item(item_id, conn=None):
    own = conn is None
    conn = conn or _conn()
    row = conn.execute("SELECT * FROM place_items WHERE id = ? AND deleted_at IS NULL", (item_id,)).fetchone()
    if own:
        conn.close()
    return row


def clean_item(data, existing=None):
    """Checks an item (name, unit, stock, low mark, price, section). Returns (fields, error)."""
    if not isinstance(data, dict):
        return {}, "Send the item as JSON."
    out = {}
    if "item" in data or not existing:
        name = _text(data.get("item"), ITEM_MAX)
        if not name:
            return {}, "Give the item a name."
        out["item"] = name
    if "unit" in data:
        out["unit"] = _text(data.get("unit"), UNIT_MAX) or None
    if "section" in data:
        out["section"] = _text(data.get("section"), SECTION_MAX) or None
    try:
        if "qty" in data:
            out["qty"] = _num(data.get("qty"))
        if "low" in data:
            out["low"] = _num(data.get("low"))
        if "price" in data:
            out["price_cents"] = money_cents(data.get("price"))
        if "sort" in data:
            out["sort"] = _num(data.get("sort"), -1000, 1000, whole=True) or 0
    except (ValueError, TypeError):
        return {}, "Amounts and prices are numbers (0 or more)."
    return out, None


def _find_item(conn, fid, name):
    return conn.execute("SELECT * FROM place_items WHERE feature_id = ? AND deleted_at IS NULL AND item = ? COLLATE NOCASE",
                        (fid, name)).fetchone()


def save_item(fid, fields, user_id, item_id=None):
    """Adds an item (or updates item_id). A new stock count is kept as a move ('set'). Returns the item id, or
    raises ValueError when the name is taken."""
    conn = _conn()
    try:
        if "item" in fields:
            clash = _find_item(conn, fid, fields["item"])
            if clash and clash["id"] != item_id:
                raise ValueError(f"There's already {clash['item']} here.")
        if item_id is None:
            cur = conn.execute("INSERT INTO place_items (feature_id, item, unit, qty, low, price_cents, section, sort, updated_at, updated_by) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (fid, fields["item"], fields.get("unit"), fields.get("qty"), fields.get("low"),
                                fields.get("price_cents"), fields.get("section"), fields.get("sort", 0), _now(), user_id))
            item_id = cur.lastrowid
            if fields.get("qty") is not None:
                _move(conn, fid, item_id, "set", fields["qty"], user_id, note="counted")
        else:
            old = conn.execute("SELECT * FROM place_items WHERE id = ? AND feature_id = ?", (item_id, fid)).fetchone()
            if not old:
                raise ValueError("That item is gone.")
            if fields:
                sets = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE place_items SET {sets}, updated_at = ?, updated_by = ? WHERE id = ?",
                             (*fields.values(), _now(), user_id, item_id))
            if "qty" in fields and fields["qty"] != old["qty"] and fields["qty"] is not None:
                _move(conn, fid, item_id, "set", fields["qty"], user_id, note=f"counted (was {qty_text(old['qty']) or 'not counted'})")
        conn.commit()
        return item_id
    finally:
        conn.close()


def delete_item(item_id, user_id):
    conn = _conn()
    conn.execute("UPDATE place_items SET deleted_at = ?, updated_by = ? WHERE id = ?", (_now(), user_id, item_id))
    conn.commit()
    conn.close()


def _move(conn, fid, item_id, kind, qty, user_id, note=None, flow_id=None):
    conn.execute("INSERT INTO place_moves (feature_id, item_id, kind, qty, note, flow_id, by_id, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (fid, item_id, kind, qty, note, flow_id, user_id, _now()))


def adjust(conn, item, delta, kind, user_id, note=None, flow_id=None):
    """Changes an item's stock by delta (when it's counted; never below 0) and keeps the move.
    kind: 'sold' (qty = how many sold: delta is minus that), 'in', 'out'."""
    if item["qty"] is not None:
        conn.execute("UPDATE place_items SET qty = MAX(0, qty + ?), updated_at = ?, updated_by = ? WHERE id = ?",
                     (delta, _now(), user_id, item["id"]))
    _move(conn, item["feature_id"], item["id"], kind, -delta if kind == "sold" else abs(delta), user_id, note, flow_id)


def tap(item_id, n, user_id):
    """A quick count from the map or the control room: n more sold or served (minus to undo)."""
    conn = _conn()
    item = conn.execute("SELECT * FROM place_items WHERE id = ? AND deleted_at IS NULL", (item_id,)).fetchone()
    if item:
        adjust(conn, item, -n, "sold", user_id, note="tap")
        conn.commit()
    conn.close()
    return bool(item)


# ---------------------------------------------------------------- supplies between places

def clean_flow(data):
    if not isinstance(data, dict):
        return {}, "Send the supplies as JSON."
    name = _text(data.get("item"), ITEM_MAX)
    if not name:
        return {}, "Say what's needed."
    try:
        qty = _num(data.get("qty"), 0.001)
    except (ValueError, TypeError):
        qty = None
    if not qty:
        return {}, "Say how many (more than 0)."
    try:
        to_id = int(data.get("to_id"))
        from_id = int(data["from_id"]) if data.get("from_id") not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return {}, "Pick where it goes (and where from)."
    return {"item": name, "qty": qty, "unit": _text(data.get("unit"), UNIT_MAX) or None,
            "note": _text(data.get("note"), NOTE_MAX) or None, "to_id": to_id, "from_id": from_id,
            "send": bool(data.get("send"))}, None


def _same_map(a, b):
    return (a["event_id"] or None) == (b["event_id"] or None)


def create_flow(fields, user_id):
    """Asks for supplies at to_id (from from_id, or from anyone), or sends them straight away (send). Returns the id,
    or raises ValueError."""
    to = feature(fields["to_id"])
    if not to:
        raise ValueError("That place isn't on the map any more.")
    frm = feature(fields["from_id"]) if fields.get("from_id") else None
    if fields.get("from_id") and (not frm or not _same_map(frm, to)):
        raise ValueError("Supplies move between places on the same map.")
    if frm and frm["id"] == to["id"]:
        raise ValueError("Pick two different places.")
    conn = _conn()
    cur = conn.execute("INSERT INTO place_flows (event_id, from_id, to_id, item, qty, unit, note, status, created_by, created_at) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, 'asked', ?, ?)",
                       (to["event_id"], frm["id"] if frm else None, to["id"], fields["item"], fields["qty"], fields["unit"],
                        fields["note"], user_id, _now()))
    flow_id = cur.lastrowid
    conn.commit()
    conn.close()
    if fields.get("send") and frm:
        move_flow(flow_id, "send", user_id)
    return flow_id


def get_flow(flow_id, conn=None):
    own = conn is None
    conn = conn or _conn()
    row = conn.execute("SELECT * FROM place_flows WHERE id = ?", (flow_id,)).fetchone()
    if own:
        conn.close()
    return row


def move_flow(flow_id, action, user_id, from_id=None):
    """send (asked -> on the way: the stock leaves the source), arrive (-> arrived: the stock reaches its place),
    cancel (a sent one's stock goes back). Raises ValueError when it can't."""
    conn = _conn()
    try:
        fl = conn.execute("SELECT * FROM place_flows WHERE id = ?", (flow_id,)).fetchone()
        if not fl:
            raise ValueError("Those supplies aren't on the board any more.")
        to = feature(fl["to_id"])
        if from_id and from_id != fl["from_id"]:
            if fl["status"] != "asked":
                raise ValueError("They're already on the way.")
            frm = feature(from_id)
            if not frm or not to or not _same_map(frm, to) or frm["id"] == to["id"]:
                raise ValueError("Send them from another place on the same map.")
            conn.execute("UPDATE place_flows SET from_id = ? WHERE id = ?", (from_id, flow_id))
            fl = conn.execute("SELECT * FROM place_flows WHERE id = ?", (flow_id,)).fetchone()
        label = f"{qty_text(fl['qty'])} {fl['unit'] or ''} {fl['item']}".replace("  ", " ")

        def take_out():
            src = _find_item(conn, fl["from_id"], fl["item"]) if fl["from_id"] else None
            if src:
                adjust(conn, src, -fl["qty"], "out", user_id, note=f"sent: {label}", flow_id=flow_id)

        if action == "send":
            if fl["status"] != "asked":
                raise ValueError("Those are already on their way.")
            if not fl["from_id"]:
                raise ValueError("Pick where they're sent from.")
            take_out()
            conn.execute("UPDATE place_flows SET status = 'sent', sent_by = ?, sent_at = ? WHERE id = ?", (user_id, _now(), flow_id))
        elif action == "arrive":
            if fl["status"] not in ("asked", "sent"):
                raise ValueError("Those already arrived (or were cancelled).")
            if fl["status"] == "asked":
                take_out()
                conn.execute("UPDATE place_flows SET sent_by = ?, sent_at = ? WHERE id = ?", (user_id, _now(), flow_id))
            dest = _find_item(conn, fl["to_id"], fl["item"])
            if not dest:                                   # a new thing here: it's counted from now on
                cur = conn.execute("INSERT INTO place_items (feature_id, item, unit, qty, updated_at, updated_by) VALUES (?, ?, ?, 0, ?, ?)",
                                   (fl["to_id"], fl["item"], fl["unit"], _now(), user_id))
                dest = conn.execute("SELECT * FROM place_items WHERE id = ?", (cur.lastrowid,)).fetchone()
            adjust(conn, dest, fl["qty"], "in", user_id, note=f"arrived: {label}", flow_id=flow_id)
            conn.execute("UPDATE place_flows SET status = 'done', done_by = ?, done_at = ? WHERE id = ?", (user_id, _now(), flow_id))
        elif action == "cancel":
            if fl["status"] not in ("asked", "sent"):
                raise ValueError("Those already arrived (or were cancelled).")
            if fl["status"] == "sent" and fl["from_id"]:
                src = _find_item(conn, fl["from_id"], fl["item"])
                if src:
                    adjust(conn, src, fl["qty"], "in", user_id, note=f"came back: {label}", flow_id=flow_id)
            conn.execute("UPDATE place_flows SET status = 'cancelled', done_by = ?, done_at = ? WHERE id = ?", (user_id, _now(), flow_id))
        else:
            raise ValueError("Unknown step.")
        conn.commit()
    finally:
        conn.close()


def flows(event_id=None, place_id=None, now=None):
    """Supplies on a map: everything asked for or on the way, and what arrived in the last few hours (newest first)."""
    now = now or datetime.now()
    since = (now - timedelta(hours=DONE_HOURS)).isoformat(timespec="seconds")
    where, args = ("fl.event_id = ?", [event_id]) if event_id else ("fl.event_id IS NULL", [])
    if place_id:
        where += " AND (fl.from_id = ? OR fl.to_id = ?)"
        args += [place_id, place_id]
    conn = _conn()
    rows = conn.execute(
        "SELECT fl.*, ff.name AS from_name, ft.name AS to_name, ff.category AS from_cat, ft.category AS to_cat,"
        " g1.name AS created_by_name, g2.name AS sent_by_name, g3.name AS done_by_name FROM place_flows fl"
        " LEFT JOIN map_features ff ON ff.id = fl.from_id LEFT JOIN map_features ft ON ft.id = fl.to_id"
        " LEFT JOIN growers g1 ON g1.id = fl.created_by LEFT JOIN growers g2 ON g2.id = fl.sent_by"
        " LEFT JOIN growers g3 ON g3.id = fl.done_by"
        f" WHERE {where} AND (fl.status IN ('asked', 'sent') OR fl.done_at >= ?) ORDER BY fl.status = 'done', fl.created_at DESC",
        args + [since]).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["status_label"] = FLOW_STATUS.get(d["status"], d["status"])
        d["what"] = f"{qty_text(d['qty'])} {d['unit'] or ''} {d['item']}".replace("  ", " ").strip()
        d["waiting_min"] = int((now - datetime.fromisoformat(d["created_at"])).total_seconds() // 60)
        out.append(d)
    return out


# ---------------------------------------------------------------- venues: the events a place hosts

def events_at(fid, now=None):
    """Events at a venue that are on now or still to come (not cancelled), soonest first."""
    import events
    return [e for e in events.list_events() if e.get("venue_id") == fid and e["phase"] in ("now", "upcoming")]


def venues():
    """The garden map's places that host events: [(id, name, capacity)] for the event form."""
    out = []
    for r in garden_map.list_features():
        p = garden_map.place_props(r)
        if p and p["hosts_events"]:
            out.append({"id": r["id"], "name": r["name"] or garden_map.category(r["kind"], r["category"])["label"],
                        "capacity": p["capacity"]})
    return out


# ---------------------------------------------------------------- one place, the whole board, the shared feed

def sales_since(event_id=None, now=None):
    """Where the day's (or the event's) sales are counted from."""
    now = now or datetime.now()
    if event_id:
        import events
        ev = events.get(event_id)
        if ev:
            return min(ev["start"] - timedelta(hours=6), now.replace(hour=0, minute=0, second=0)).isoformat(timespec="seconds")
    return now.strftime("%Y-%m-%dT00:00:00")


def card(row, conn=None, since=None, with_items=True):
    """One place for the map panel and the control room."""
    import pos
    own = conn is None
    conn = conn or _conn()
    s = settings(row, conn)
    cat = garden_map.category(row["kind"], row["category"], bool(row["event_id"])) or {}
    d = {"id": row["id"], "kind": row["kind"], "category": row["category"], "category_label": cat.get("label", ""),
         "icon": cat.get("icon") or ("area" if row["kind"] == "area" else "pin"),
         "name": row["name"] or cat.get("label", "Place"), "color": row["color"] or cat.get("color"),
         "center": center(row), "event_id": row["event_id"]} | s
    d["crew"] = crew(row["id"], conn)
    if with_items:
        d["items"] = items(row["id"], conn, since=since)
    if s["pos"]:
        d["sales"] = pos.summary(row["id"], since=since, conn=conn)
    if own:
        conn.close()
    return d


def board(event_id=None, now=None):
    """A whole map's places for the control room: each place with its status, crew, items and sales; the supplies
    moving between them; and the alerts (needs help, sold out, running low, supplies waiting), worst first."""
    now = now or datetime.now()
    since = sales_since(event_id, now)
    conn = _conn()
    places = []
    for r in garden_map.list_features(event_id):
        p = garden_map.place_props(r)
        if p and (p["pos"] or p["hosts_events"]):
            places.append(card(r, conn, since=since))
    conn.close()
    fl = flows(event_id, now=now)
    for p in places:
        if p["hosts_events"]:
            p["events"] = [{"id": e["id"], "title": e["title"], "when": e["when"], "emoji": e["kind_info"]["emoji"],
                            "phase": e["phase"], "expected": e["expected"]} for e in events_at(p["id"], now)]
    alerts = []
    for p in places:
        if p.get("status") == "help":
            alerts.append({"level": 3, "place_id": p["id"], "text": f"{p['name']} needs help" + (f": {p['status_note']}" if p.get("status_note") else "")})
        elif p.get("status") == "out":
            alerts.append({"level": 2, "place_id": p["id"], "text": f"{p['name']} is sold out" + (f": {p['status_note']}" if p.get("status_note") else "")})
        for it in p.get("items", []):
            if it["out"]:
                alerts.append({"level": 2, "place_id": p["id"], "item_id": it["id"], "text": f"No {it['item']} left at {p['name']}"})
            elif it["low_now"]:
                alerts.append({"level": 1, "place_id": p["id"], "item_id": it["id"],
                               "text": f"{p['name']} is low on {it['item']} ({qty_text(it['qty'])} {it['unit'] or ''})".replace(" )", ")")})
    for f in fl:
        if f["status"] == "asked" and f["waiting_min"] >= WAITING_MIN:
            alerts.append({"level": 2, "flow_id": f["id"], "place_id": f["to_id"],
                           "text": f"{f['to_name'] or 'A place'} has waited {f['waiting_min']} min for {f['what']}"})
    alerts.sort(key=lambda a: -a["level"])
    pos_places = [p for p in places if p["pos"]]
    totals = {"places": len(pos_places), "open": sum(1 for p in pos_places if p.get("status") in ("open", "busy")),
              "sales_cents": sum((p.get("sales") or {}).get("sales_cents", 0) for p in pos_places),
              "taken_cents": sum((p.get("sales") or {}).get("total_cents", 0) for p in pos_places),
              "orders": sum((p.get("sales") or {}).get("orders", 0) for p in pos_places),
              "open_tabs": sum((p.get("sales") or {}).get("open_tabs", 0) for p in pos_places),
              "flows_open": sum(1 for f in fl if f["status"] in ("asked", "sent")), "alerts": len(alerts),
              "currency": currency_default()}
    out = {"places": places, "flows": fl, "alerts": alerts, "totals": totals, "since": since,
           "statuses": [STATUS[s[0]] for s in STATUSES], "updated": now.isoformat(timespec="seconds")}
    if event_id:
        import events
        ev = events.get(event_id)
        if ev:
            out["event"] = {"id": ev["id"], "title": ev["title"], "emoji": ev["kind_info"]["emoji"], "when": ev["when"],
                            "phase": ev["phase"], "attended": ev["attended"], "expected": ev["expected"], "capacity": ev["capacity"]}
    return out


def feed(event_id=None):
    """The board as GeoJSON for other programs and Nevet sites: each place a Point (status, hours, offer, capacity,
    items with stock and prices, sales totals) and each supply on the move a LineString from one place to the other.
    Nothing about who bought what, and no names of people."""
    b = board(event_id)
    feats = []
    where = {p["id"]: p["center"] for p in b["places"]}
    for p in b["places"]:
        props = {k: p.get(k) for k in ("id", "name", "category", "category_label", "hosts_events", "capacity", "pos",
                                        "hours", "offer", "status", "status_label", "status_at", "currency")}
        props["items"] = [{"item": i["item"], "unit": i["unit"], "qty": i["qty"], "low": i["low"],
                           "price": None if i["price_cents"] is None else i["price_cents"] / 100, "sold_today": i["sold_today"]}
                          for i in p.get("items", [])]
        if p.get("sales"):
            props["sales"] = {k: p["sales"][k] for k in ("orders", "sales_cents", "total_cents", "open_tabs")}
        if p.get("events"):
            props["events"] = [{"title": e["title"], "when": e["when"]} for e in p["events"]]
        feats.append({"type": "Feature", "id": f"place-{p['id']}", "geometry": {"type": "Point", "coordinates": p["center"]},
                      "properties": props})
    for f in b["flows"]:
        if f["from_id"] in where and f["to_id"] in where:
            feats.append({"type": "Feature", "id": f"flow-{f['id']}",
                          "geometry": {"type": "LineString", "coordinates": [where[f["from_id"]], where[f["to_id"]]]},
                          "properties": {"flow": f["id"], "item": f["item"], "qty": f["qty"], "unit": f["unit"],
                                         "status": f["status"], "from": f["from_name"], "to": f["to_name"], "at": f["created_at"]}})
    out = {"type": "FeatureCollection", "name": (b.get("event") or {}).get("title") or "Nevet places",
           "updated": b["updated"], "totals": b["totals"], "alerts": [a["text"] for a in b["alerts"]], "features": feats}
    return out
