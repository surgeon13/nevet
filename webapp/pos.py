"""The till: POS mode for every point of sale on the map (places.py), on any phone, tablet or computer.

A generic, basic point of sale for a bar, café, club, clothes shop, restaurant, farm stand, festival booth or any
venue whose members come back:

* the menu (or catalogue) is the place's items that have a price, in sections (Drinks, Food, T-shirts...); their
  stock goes down as they sell, and they show "sold out" at 0;
* every device that sells is a terminal ("Bar till 1"), so each sale says where it was rung up and who sold it;
* an order can stay open as a tab ("Table 4", or a member's name) and be paid later;
* paying records how it was paid (cash, card, tokens, other). Nevet doesn't move money: it keeps the record, works
  out the change for cash and gives a numbered receipt;
* a member (a hero here) can be on the order: the place's member discount applies, and their visits and spend add up
  (only the place's crew sees them);
* a paid order can be voided, and its stock comes back;
* the report adds up any stretch of time (by payment, item, hour, terminal and seller), and closing a shift counts the
  cash in the drawer against what it should hold.

Prices are kept in cents (agorot), so sums are exact. Tables are made in farm_db.get_conn().
"""
from datetime import datetime

import farm_db
import places

METHODS = [("cash", "Cash", "💵"), ("card", "Card", "💳"), ("tokens", "Tokens", "🎟️"), ("other", "Other", "🧾")]
METHOD = {m[0]: {"id": m[0], "label": m[1], "emoji": m[2]} for m in METHODS}
LABEL_MAX, NOTE_MAX, TERMINAL_MAX, LINES_MAX, LINE_QTY_MAX = 30, 200, 30, 100, 999

# Starter menus: (section, item, price). Everything can be changed after.
PRESETS = {
    "farm": ("Farm stand", [("Produce", "Vegetables (bag)", 15), ("Produce", "Eggs (dozen)", 24), ("Produce", "Herbs (bunch)", 8),
                            ("Produce", "Seedling", 10), ("Garden", "Worm compost (bag)", 25), ("Garden", "Worm tea (bottle)", 15)]),
    "bar": ("Bar or café", [("Drinks", "Beer", 28), ("Drinks", "Wine", 32), ("Drinks", "Cider", 28), ("Drinks", "Soft drink", 12),
                            ("Drinks", "Water", 8), ("Hot", "Coffee", 12), ("Hot", "Tea", 10), ("Food", "Snack", 15)]),
    "club": ("Club", [("Door", "Entry", 60), ("Door", "Member entry", 40), ("Door", "Guest list", 0), ("Door", "Locker", 10),
                      ("Bar", "Beer", 28), ("Bar", "Cocktail", 45), ("Bar", "Water", 8), ("Bar", "Energy drink", 18)]),
    "restaurant": ("Restaurant", [("Starters", "Bread and dips", 24), ("Starters", "Salad", 38), ("Mains", "Main course", 68),
                                  ("Mains", "Kids' meal", 38), ("Desserts", "Dessert", 32), ("Drinks", "Soft drink", 12),
                                  ("Drinks", "Coffee", 12)]),
    "shop": ("Clothes shop", [("Tops", "T-shirt", 90), ("Tops", "Hoodie", 180), ("Tops", "Tank top", 70),
                              ("Accessories", "Hat", 60), ("Accessories", "Tote bag", 45), ("Accessories", "Socks", 30)]),
    "members": ("Members' venue", [("Membership", "Monthly membership", 250), ("Membership", "10-visit card", 300),
                                   ("Membership", "Day pass", 40), ("Membership", "Guest pass", 30), ("Extras", "Locker", 10),
                                   ("Extras", "Drink", 10)]),
    "festival": ("Festival booth", [("Tokens", "10 tokens", 50), ("Tokens", "20 tokens", 95), ("Merch", "T-shirt", 90),
                                    ("Merch", "Cup (deposit)", 5)]),
}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def money(cents, currency="₪"):
    if cents is None:
        return ""
    neg, cents = cents < 0, abs(int(cents))
    s = f"{currency}{cents // 100:,}" + (f".{cents % 100:02d}" if cents % 100 else "")
    return ("-" if neg else "") + s


# ---------------------------------------------------------------- terminals

def terminals(fid, conn=None):
    own = conn is None
    conn = conn or farm_db.get_conn()
    rows = conn.execute("SELECT * FROM pos_terminals WHERE feature_id = ? AND deleted_at IS NULL ORDER BY id", (fid,)).fetchall()
    if own:
        conn.close()
    return [dict(r) for r in rows]


def add_terminal(fid, name, user_id):
    name = " ".join(str(name or "").split())[:TERMINAL_MAX] or f"Till {len(terminals(fid)) + 1}"
    conn = farm_db.get_conn()
    cur = conn.execute("INSERT INTO pos_terminals (feature_id, name, created_by, created_at) VALUES (?, ?, ?, ?)",
                       (fid, name, user_id, _now()))
    conn.commit()
    conn.close()
    return cur.lastrowid


def remove_terminal(fid, terminal_id):
    conn = farm_db.get_conn()
    conn.execute("UPDATE pos_terminals SET deleted_at = ? WHERE id = ? AND feature_id = ?", (_now(), terminal_id, fid))
    conn.commit()
    conn.close()


def terminal_of(fid, terminal_id, conn):
    if not terminal_id:
        return None
    return conn.execute("SELECT * FROM pos_terminals WHERE id = ? AND feature_id = ? AND deleted_at IS NULL",
                        (terminal_id, fid)).fetchone()


def add_preset(fid, preset, user_id):
    """Adds a starter menu's items (skipping names already there). Returns how many were added."""
    if preset not in PRESETS:
        raise ValueError("Unknown starter menu.")
    added = 0
    for i, (section, name, price) in enumerate(PRESETS[preset][1]):
        try:
            places.save_item(fid, {"item": name, "section": section, "price_cents": int(price * 100), "sort": i}, user_id)
            added += 1
        except ValueError:
            pass
    return added


# ---------------------------------------------------------------- orders

def _order_lines(conn, order_id):
    return [dict(r) for r in conn.execute("SELECT * FROM pos_lines WHERE order_id = ? ORDER BY id", (order_id,))]


def get_order(fid, order_id, conn=None):
    own = conn is None
    conn = conn or farm_db.get_conn()
    row = conn.execute(
        "SELECT o.*, t.name AS terminal_name, c.name AS customer_name, s.name AS seller_name, v.name AS void_by_name"
        " FROM pos_orders o LEFT JOIN pos_terminals t ON t.id = o.terminal_id LEFT JOIN growers c ON c.id = o.customer_id"
        " LEFT JOIN growers s ON s.id = COALESCE(o.paid_by, o.opened_by) LEFT JOIN growers v ON v.id = o.void_by"
        " WHERE o.id = ? AND o.feature_id = ?", (order_id, fid)).fetchone()
    out = None
    if row:
        out = dict(row)
        out["lines"] = _order_lines(conn, order_id)
        out["method_label"] = METHOD.get(out["method"] or "", {}).get("label", "")
    if own:
        conn.close()
    return out


def open_tabs(fid, conn=None):
    own = conn is None
    conn = conn or farm_db.get_conn()
    rows = conn.execute("SELECT o.id, o.label, o.total_cents, o.opened_at, o.customer_id, c.name AS customer_name,"
                        " (SELECT COALESCE(SUM(qty), 0) FROM pos_lines l WHERE l.order_id = o.id) AS n"
                        " FROM pos_orders o LEFT JOIN growers c ON c.id = o.customer_id"
                        " WHERE o.feature_id = ? AND o.status = 'open' ORDER BY o.opened_at", (fid,)).fetchall()
    if own:
        conn.close()
    return [dict(r) for r in rows]


def clean_order(data):
    """Checks an order from the till. Returns (fields, error). Prices always come from the menu here, never the device."""
    if not isinstance(data, dict):
        return {}, "Send the order as JSON."
    lines = data.get("lines") or []
    if not isinstance(lines, list) or len(lines) > LINES_MAX:
        return {}, "That order has too many lines."
    clean = {}
    for ln in lines:
        try:
            iid, q = int(ln.get("item_id")), int(ln.get("qty"))
        except (TypeError, ValueError, AttributeError):
            return {}, "An order line doesn't look right."
        if q < 0 or q > LINE_QTY_MAX:
            return {}, f"At most {LINE_QTY_MAX} of one thing."
        if q:
            clean[iid] = clean.get(iid, 0) + q
    action = data.get("action") or "pay"
    if action not in ("keep", "pay"):
        return {}, "Keep it as a tab, or pay."
    method = data.get("method")
    if action == "pay" and method not in METHOD:
        return {}, "Pick how it's paid."
    if action == "pay" and not clean:
        return {}, "Add something to the order first."
    try:
        given = places.money_cents(data.get("given")) if method == "cash" else None
        discount = places._num(data.get("discount_pct"), 0, 100) if data.get("discount_pct") not in (None, "") else None
        customer = int(data["customer_id"]) if data.get("customer_id") else None
        order_id = int(data["id"]) if data.get("id") else None
        terminal = int(data["terminal_id"]) if data.get("terminal_id") else None
    except (TypeError, ValueError):
        return {}, "Amounts are numbers."
    label = " ".join(str(data.get("label") or "").split())[:LABEL_MAX] or None
    if action == "keep" and not (label or customer):
        return {}, "Give the tab a name (a table, or a member)."
    return {"lines": clean, "action": action, "method": method if action == "pay" else None, "given_cents": given,
            "discount_pct": discount, "customer_id": customer, "id": order_id, "terminal_id": terminal, "label": label,
            "note": " ".join(str(data.get("note") or "").split())[:NOTE_MAX] or None}, None


def save_order(fid, fields, user_id):
    """Saves an order from the till: a new or updated tab (action 'keep'), or a payment ('pay'). The stock follows the
    order: what's added comes off the shelf, what's taken off goes back. Returns the order, or raises ValueError."""
    conn = farm_db.get_conn()
    try:
        extra = places._extra(conn, fid)
        menu = {r["id"]: r for r in conn.execute("SELECT * FROM place_items WHERE feature_id = ?", (fid,))}
        old_lines = {}
        if fields["id"]:
            o = conn.execute("SELECT * FROM pos_orders WHERE id = ? AND feature_id = ?", (fields["id"], fid)).fetchone()
            if not o or o["status"] != "open":
                raise ValueError("That tab was already paid or closed. Refresh the till.")
            for ln in _order_lines(conn, o["id"]):
                if ln["item_id"]:
                    old_lines[ln["item_id"]] = old_lines.get(ln["item_id"], 0) + ln["qty"]
            old_prices = {ln["item_id"]: ln["price_cents"] for ln in _order_lines(conn, o["id"])}
        else:
            old_prices = {}
        lines = []
        for iid, q in fields["lines"].items():
            it = menu.get(iid)
            if not it or (it["deleted_at"] and iid not in old_lines):
                raise ValueError("Something on the order isn't on the menu any more. Refresh the till.")
            price = old_prices.get(iid, it["price_cents"])    # (a tab keeps the price it was ordered at)
            if price is None:
                raise ValueError(f"{it['item']} has no price yet.")
            lines.append((iid, it["item"], price, q))
        subtotal = sum(p * q for _, _, p, q in lines)
        if fields["discount_pct"] is not None:
            pct = fields["discount_pct"]
        else:
            pct = extra["member_discount"] if fields["customer_id"] else 0
        total = int(round(subtotal * (1 - pct / 100)))
        if fields["action"] == "pay" and fields["method"] == "cash" and fields["given_cents"] is not None and fields["given_cents"] < total:
            raise ValueError(f"That's less than the total ({money(total, extra['currency'])}).")
        if fields["customer_id"] and not conn.execute("SELECT 1 FROM growers WHERE id = ? AND deleted_at IS NULL", (fields["customer_id"],)).fetchone():
            raise ValueError("That member isn't here any more.")
        term = terminal_of(fid, fields["terminal_id"], conn)
        now = _now()
        if fields["id"]:
            order_id = fields["id"]
            conn.execute("UPDATE pos_orders SET label = ?, customer_id = ?, discount_pct = ?, subtotal_cents = ?, total_cents = ?, note = ?"
                         " WHERE id = ?", (fields["label"], fields["customer_id"], pct, subtotal, total, fields["note"], order_id))
            conn.execute("DELETE FROM pos_lines WHERE order_id = ?", (order_id,))
        else:
            cur = conn.execute("INSERT INTO pos_orders (feature_id, terminal_id, status, label, customer_id, discount_pct, subtotal_cents,"
                               " total_cents, note, opened_by, opened_at) VALUES (?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?)",
                               (fid, term["id"] if term else None, fields["label"], fields["customer_id"], pct, subtotal, total,
                                fields["note"], user_id, now))
            order_id = cur.lastrowid
        conn.executemany("INSERT INTO pos_lines (order_id, item_id, name, price_cents, qty) VALUES (?, ?, ?, ?, ?)",
                         [(order_id, iid, name, p, q) for iid, name, p, q in lines])
        # the stock follows the order
        for iid in set(old_lines) | set(fields["lines"]):
            diff = fields["lines"].get(iid, 0) - old_lines.get(iid, 0)
            if diff and menu.get(iid):
                places.adjust(conn, menu[iid], -diff, "sold", user_id, note=f"order {order_id}")
        if fields["action"] == "pay":
            number = (conn.execute("SELECT MAX(number) FROM pos_orders WHERE feature_id = ?", (fid,)).fetchone()[0] or 0) + 1
            conn.execute("UPDATE pos_orders SET status = 'paid', method = ?, given_cents = ?, paid_by = ?, paid_at = ?, number = ?,"
                         " terminal_id = COALESCE(?, terminal_id) WHERE id = ?",
                         (fields["method"], fields["given_cents"], user_id, now, number, term["id"] if term else None, order_id))
        if term:
            conn.execute("UPDATE pos_terminals SET last_seen = ? WHERE id = ?", (now, term["id"]))
        conn.commit()
        return get_order(fid, order_id, conn)
    finally:
        conn.close()


def void_order(fid, order_id, user_id, reason=None):
    """Voids a paid order or drops an open tab; everything on it goes back into stock."""
    conn = farm_db.get_conn()
    try:
        o = conn.execute("SELECT * FROM pos_orders WHERE id = ? AND feature_id = ?", (order_id, fid)).fetchone()
        if not o or o["status"] not in ("open", "paid"):
            raise ValueError("That order is already void.")
        menu = {r["id"]: r for r in conn.execute("SELECT * FROM place_items WHERE feature_id = ?", (fid,))}
        for ln in _order_lines(conn, order_id):
            if ln["item_id"] in menu:
                places.adjust(conn, menu[ln["item_id"]], ln["qty"], "sold", user_id, note=f"void order {order_id}")
        conn.execute("UPDATE pos_orders SET status = 'void', void_by = ?, void_at = ?, void_reason = ? WHERE id = ?",
                     (user_id, _now(), " ".join(str(reason or "").split())[:NOTE_MAX] or ("tab dropped" if o["status"] == "open" else None), order_id))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- members

def members(fid, q="", limit=30):
    """Heroes to put on an order, with their visits and spend at this place (most regular first)."""
    q = " ".join(str(q or "").split())
    conn = farm_db.get_conn()
    rows = conn.execute(
        "SELECT g.id, g.name, COUNT(o.id) AS visits, COALESCE(SUM(o.total_cents), 0) AS spent_cents, MAX(o.paid_at) AS last"
        " FROM growers g LEFT JOIN pos_orders o ON o.customer_id = g.id AND o.feature_id = ? AND o.status = 'paid'"
        " WHERE g.deleted_at IS NULL AND g.name LIKE ? GROUP BY g.id ORDER BY visits DESC, g.name COLLATE NOCASE LIMIT ?",
        (fid, f"%{q}%", limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- reports and shifts

def _paid(conn, fid, since=None, until=None, terminal_id=None, status="paid"):
    sql, args = "SELECT o.*, s.name AS seller_name, t.name AS terminal_name FROM pos_orders o" \
                " LEFT JOIN growers s ON s.id = o.paid_by LEFT JOIN pos_terminals t ON t.id = o.terminal_id" \
                " WHERE o.feature_id = ? AND o.status = ?", [fid, status]
    col = "o.void_at" if status == "void" else "o.paid_at"
    if since:
        sql += f" AND {col} >= ?"
        args.append(since)
    if until:
        sql += f" AND {col} < ?"
        args.append(until)
    if terminal_id:
        sql += " AND o.terminal_id = ?"
        args.append(terminal_id)
    return conn.execute(sql + f" ORDER BY {col} DESC", args).fetchall()


def summary(fid, since=None, conn=None):
    """The short version for the map and the control room: orders and takings since `since`, open tabs."""
    own = conn is None
    conn = conn or farm_db.get_conn()
    since = since or datetime.now().strftime("%Y-%m-%dT00:00:00")
    row = conn.execute("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM pos_orders WHERE feature_id = ? AND status = 'paid' AND paid_at >= ?",
                       (fid, since)).fetchone()
    tabs = conn.execute("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM pos_orders WHERE feature_id = ? AND status = 'open'", (fid,)).fetchone()
    if own:
        conn.close()
    return {"orders": row[0], "total_cents": row[1], "open_tabs": tabs[0], "tabs_cents": tabs[1]}


def report(fid, since=None, until=None, terminal_id=None):
    """Adds up the sales: totals, by payment, by item, by hour, by terminal and by seller, plus voids and open tabs."""
    since = since or datetime.now().strftime("%Y-%m-%dT00:00:00")
    conn = farm_db.get_conn()
    orders = _paid(conn, fid, since, until, terminal_id)
    voids = _paid(conn, fid, since, until, terminal_id, status="void")
    by_method, by_hour, by_terminal, by_seller, by_item = {}, {}, {}, {}, {}
    discount = 0
    for o in orders:
        m = by_method.setdefault(o["method"] or "other", {"orders": 0, "cents": 0})
        m["orders"] += 1
        m["cents"] += o["total_cents"]
        h = by_hour.setdefault(o["paid_at"][:13], {"orders": 0, "cents": 0})
        h["orders"] += 1
        h["cents"] += o["total_cents"]
        t = by_terminal.setdefault(o["terminal_name"] or "No till", {"orders": 0, "cents": 0})
        t["orders"] += 1
        t["cents"] += o["total_cents"]
        s = by_seller.setdefault(o["seller_name"] or "Someone", {"orders": 0, "cents": 0})
        s["orders"] += 1
        s["cents"] += o["total_cents"]
        discount += o["subtotal_cents"] - o["total_cents"]
        for ln in _order_lines(conn, o["id"]):
            i = by_item.setdefault(ln["name"], {"qty": 0, "cents": 0})
            i["qty"] += ln["qty"]
            i["cents"] += ln["qty"] * ln["price_cents"]
    tabs = open_tabs(fid, conn)
    extra = places._extra(conn, fid)
    conn.close()
    total = sum(o["total_cents"] for o in orders)
    return {
        "since": since, "until": until, "orders": len(orders), "total_cents": total,
        "average_cents": int(round(total / len(orders))) if orders else 0, "discount_cents": discount,
        "items_sold": sum(i["qty"] for i in by_item.values()),
        "by_method": [{"id": k, "label": METHOD.get(k, {}).get("label", k), **v} for k, v in sorted(by_method.items(), key=lambda kv: -kv[1]["cents"])],
        "by_item": [{"name": k, **v} for k, v in sorted(by_item.items(), key=lambda kv: (-kv[1]["qty"], kv[0]))],
        "by_hour": [{"hour": k[11:13] + ":00", "day": k[:10], **v} for k, v in sorted(by_hour.items())],
        "by_terminal": [{"name": k, **v} for k, v in sorted(by_terminal.items(), key=lambda kv: -kv[1]["cents"])],
        "by_seller": [{"name": k, **v} for k, v in sorted(by_seller.items(), key=lambda kv: -kv[1]["cents"])],
        "voids": len(voids), "void_cents": sum(v["total_cents"] for v in voids),
        "open_tabs": len(tabs), "tabs_cents": sum(t["total_cents"] for t in tabs),
        "recent": [{"id": o["id"], "number": o["number"], "at": o["paid_at"], "total_cents": o["total_cents"], "method": o["method"],
                    "label": o["label"], "seller": o["seller_name"], "terminal": o["terminal_name"]} for o in orders[:40]],
        "currency": extra["currency"],
    }


def last_close(fid, terminal_id=None, conn=None):
    own = conn is None
    conn = conn or farm_db.get_conn()
    sql, args = "SELECT * FROM pos_shifts WHERE feature_id = ?", [fid]
    if terminal_id:
        sql += " AND (terminal_id = ? OR terminal_id IS NULL)"
        args.append(terminal_id)
    row = conn.execute(sql + " ORDER BY closed_at DESC LIMIT 1", args).fetchone()
    if own:
        conn.close()
    return row


def shift(fid, terminal_id=None):
    """The shift that's on now: since this till (or the whole place) was last closed, or since the start of the day."""
    last = last_close(fid, terminal_id)
    since = last["closed_at"] if last else datetime.now().strftime("%Y-%m-%dT00:00:00")
    r = report(fid, since=since, terminal_id=terminal_id)
    r["cash_cents"] = next((m["cents"] for m in r["by_method"] if m["id"] == "cash"), 0)
    r["last_close"] = dict(last) if last else None
    return r


def close_shift(fid, terminal_id, counted_cents, float_cents, note, user_id):
    """Closes the shift: what the drawer should hold (the float plus the cash sales) against what was counted."""
    s = shift(fid, terminal_id)
    expected = (float_cents or 0) + s["cash_cents"]
    conn = farm_db.get_conn()
    cur = conn.execute("INSERT INTO pos_shifts (feature_id, terminal_id, started_at, closed_at, closed_by, orders, total_cents,"
                       " cash_expected_cents, cash_counted_cents, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (fid, terminal_id, s["since"], _now(), user_id, s["orders"], s["total_cents"], expected, counted_cents,
                        " ".join(str(note or "").split())[:NOTE_MAX] or None))
    conn.commit()
    conn.close()
    return {"id": cur.lastrowid, "orders": s["orders"], "total_cents": s["total_cents"], "cash_expected_cents": expected,
            "cash_counted_cents": counted_cents,
            "difference_cents": None if counted_cents is None else counted_cents - expected, "currency": s["currency"]}


def orders_csv(fid, since=None, until=None):
    """Every order line in a stretch of time, for a spreadsheet (no customers' names)."""
    import csv
    import io
    conn = farm_db.get_conn()
    rows = conn.execute(
        "SELECT o.number, o.status, o.paid_at, o.void_at, o.method, o.label, t.name AS terminal, s.name AS seller,"
        " o.discount_pct, l.name AS item, l.qty, l.price_cents FROM pos_orders o JOIN pos_lines l ON l.order_id = o.id"
        " LEFT JOIN pos_terminals t ON t.id = o.terminal_id LEFT JOIN growers s ON s.id = o.paid_by"
        " WHERE o.feature_id = ? AND o.status IN ('paid', 'void') AND COALESCE(o.paid_at, o.void_at) >= ?"
        + (" AND COALESCE(o.paid_at, o.void_at) < ?" if until else "") + " ORDER BY o.paid_at, l.id",
        (fid, since or "0000", until) if until else (fid, since or "0000")).fetchall()
    conn.close()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["receipt", "status", "paid_at", "void_at", "method", "tab", "till", "sold_by", "discount_%", "item", "qty", "price", "line_total"])
    for r in rows:
        w.writerow([r["number"], r["status"], r["paid_at"] or "", r["void_at"] or "", r["method"] or "", r["label"] or "", r["terminal"] or "",
                    r["seller"] or "", r["discount_pct"] or 0, r["item"], r["qty"], f"{r['price_cents'] / 100:.2f}",
                    f"{r['qty'] * r['price_cents'] / 100:.2f}"])
    return out.getvalue()
