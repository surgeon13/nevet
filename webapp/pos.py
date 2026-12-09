"""The register: POS mode for every point of sale on the map (places.py), on any phone, tablet or computer.

A generic, basic point of sale for a bar, café, club, clothes shop, restaurant, farm stand, festival booth or any
venue whose members come back:

* the menu (or catalogue) is the place's items that have a price, in sections (Drinks, Food, T-shirts...); their
  stock goes down as they sell, and they show "sold out" at 0;
* every device that sells is a terminal ("Bar register 1"), so each sale says where it was rung up and who sold it;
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
from datetime import datetime, timedelta

import farm_db
import payments
import places

METHODS = [("cash", "Cash", "💵"), ("card", "Card", "💳"), ("tokens", "Tokens", "🎟️"), ("other", "Other", "🧾")]
METHOD = {m[0]: {"id": m[0], "label": m[1], "emoji": m[2]} for m in METHODS}      # paid at the counter
EXTRA_METHODS = {"wallet": {"id": "wallet", "label": "Wallet", "emoji": "👛"}, "online": {"id": "online", "label": "Online", "emoji": "📲"},
                 "link": {"id": "link", "label": "Payment link", "emoji": "🔗"}}
LABEL_MAX, NOTE_MAX, TERMINAL_MAX, LINES_MAX, LINE_QTY_MAX, CUSTOM_MAX = 30, 200, 30, 100, 999, 20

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
    name = " ".join(str(name or "").split())[:TERMINAL_MAX] or f"Register {len(terminals(fid)) + 1}"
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
        out["method_label"] = method_label(out["method"], out.get("pay_account")) if out["method"] else ""
        pays = [p for p in payments.for_order(order_id, conn) if p["provider"] not in ("counter", "wallet")]
        out["online"] = [{k: p[k] for k in ("id", "account", "provider", "status", "ref", "txn", "amount_cents", "paid_at", "refund_ref")}
                         for p in pays]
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


def method_label(method, account=None):
    """'Cash', 'Wallet', 'Payment link', or the online account's own label ('Card · Bit · Apple Pay (Main)')."""
    if method == "online" and account:
        acc = payments.accounts().get(account)
        return acc["label"] if acc else account
    return (METHOD.get(method) or EXTRA_METHODS.get(method) or {"label": method or "Other"})["label"]


def clean_order(data):
    """Checks an order from the register. Returns (fields, error). Prices always come from the menu here, never the device."""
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
    custom = []                                       # amounts typed in at the register ("Vegetables 23.50"): no menu item, no stock
    for c in (data.get("custom") or [])[:CUSTOM_MAX]:
        try:
            cents = places.money_cents(c.get("price"))
        except (TypeError, ValueError, AttributeError):
            return {}, "A typed-in amount doesn't look right."
        if not cents:
            continue
        custom.append((" ".join(str(c.get("name") or "").split())[:places.ITEM_MAX] or "Other", cents))
    action = data.get("action") or "pay"
    if action not in ("keep", "pay"):
        return {}, "Keep it as a tab, or pay."
    method, account = data.get("method"), None
    if method == "link":
        method, account = "online", "link"
    elif method == "online":
        account = str(data.get("account") or "")[:20]
        if not account:
            return {}, "Pick the payment account."
    if action == "pay" and method not in METHOD and method not in ("wallet", "online"):
        return {}, "Pick how it's paid."
    if action == "pay" and not clean and not custom:
        return {}, "Add something to the order first."
    ref = str(data.get("client_ref") or "")[:40] or None
    at = None
    if data.get("at"):                                # (a sale made while the register was offline: when it really happened)
        try:
            when = datetime.fromisoformat(str(data["at"])[:19])
            if timedelta(0) <= datetime.now() - when <= timedelta(days=2):
                at = when.isoformat(timespec="seconds")
        except ValueError:
            pass
    try:
        given = places.money_cents(data.get("given")) if method == "cash" else None
        discount = places._num(data.get("discount_pct"), 0, 100) if data.get("discount_pct") not in (None, "") else None
        customer = int(data["customer_id"]) if data.get("customer_id") else None
        order_id = int(data["id"]) if data.get("id") else None
        terminal = int(data["terminal_id"]) if data.get("terminal_id") else None
    except (TypeError, ValueError):
        return {}, "Amounts are numbers."
    if method == "wallet" and action == "pay" and not customer:
        return {}, "Put the member on the order to pay from their wallet."
    label = " ".join(str(data.get("label") or "").split())[:LABEL_MAX] or None
    if action == "keep" and not (label or customer):
        return {}, "Give the tab a name (a table, or a member)."
    return {"lines": clean, "custom": custom, "client_ref": ref, "at": at,
            "action": action, "method": method if action == "pay" else None, "account": account,
            "given_cents": given, "discount_pct": discount, "customer_id": customer, "id": order_id, "terminal_id": terminal,
            "label": label, "note": " ".join(str(data.get("note") or "").split())[:NOTE_MAX] or None}, None


def save_order(fid, fields, user_id, ctx=None):
    """Saves an order from the register: a new or updated tab (action 'keep'), or a payment ('pay'). The stock follows the
    order: what's added comes off the shelf, what's taken off goes back. Returns the order (with "payment" when an
    online payment was started), or raises ValueError."""
    conn = farm_db.get_conn()
    if fields.get("client_ref"):                      # sent before (a double tap, a register catching up): the same sale, once
        seen = conn.execute("SELECT id FROM pos_orders WHERE feature_id = ? AND client_ref = ?", (fid, fields["client_ref"])).fetchone()
        if seen:
            conn.close()
            order = get_order(fid, seen["id"])
            order["payment"], order["repeat"] = None, True
            return order
    try:
        extra = places._extra(conn, fid)
        menu = {r["id"]: r for r in conn.execute("SELECT * FROM place_items WHERE feature_id = ?", (fid,))}
        old_lines = {}
        if fields["id"]:
            o = conn.execute("SELECT * FROM pos_orders WHERE id = ? AND feature_id = ?", (fields["id"], fid)).fetchone()
            if not o or o["status"] != "open" or (o["kind"] or "sale") != "sale":
                raise ValueError("That tab was already paid or closed. Refresh the register.")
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
                raise ValueError("Something on the order isn't on the menu any more. Refresh the register.")
            price = old_prices.get(iid, it["price_cents"])    # (a tab keeps the price it was ordered at)
            if price is None:
                raise ValueError(f"{it['item']} has no price yet.")
            lines.append((iid, it["item"], price, q))
        lines += [(None, name, cents, 1) for name, cents in fields.get("custom") or []]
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
        if fields["action"] == "pay" and fields["method"] == "wallet" and payments.balance(fields["customer_id"], conn) < total:
            raise ValueError(f"The wallet has {money(payments.balance(fields['customer_id'], conn), extra['currency'])}: not enough for this.")
        term = terminal_of(fid, fields["terminal_id"], conn)
        now = fields.get("at") or _now()
        label = fields["label"]
        if fields["action"] == "pay" and fields["method"] == "online" and not label:
            label = "Waiting for payment"
        if fields["id"]:
            order_id = fields["id"]
            conn.execute("UPDATE pos_orders SET label = ?, customer_id = ?, discount_pct = ?, subtotal_cents = ?, total_cents = ?, note = ?,"
                         " terminal_id = COALESCE(?, terminal_id) WHERE id = ?",
                         (label, fields["customer_id"], pct, subtotal, total, fields["note"], term["id"] if term else None, order_id))
            conn.execute("DELETE FROM pos_lines WHERE order_id = ?", (order_id,))
        else:
            cur = conn.execute("INSERT INTO pos_orders (feature_id, terminal_id, status, label, customer_id, discount_pct, subtotal_cents,"
                               " total_cents, note, opened_by, opened_at, client_ref) VALUES (?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (fid, term["id"] if term else None, label, fields["customer_id"], pct, subtotal, total,
                                fields["note"], user_id, now, fields.get("client_ref")))
            order_id = cur.lastrowid
        conn.executemany("INSERT INTO pos_lines (order_id, item_id, name, price_cents, qty) VALUES (?, ?, ?, ?, ?)",
                         [(order_id, iid, name, p, q) for iid, name, p, q in lines])
        # the stock follows the order
        for iid in set(old_lines) | set(fields["lines"]):
            diff = fields["lines"].get(iid, 0) - old_lines.get(iid, 0)
            if diff and menu.get(iid):
                places.adjust(conn, menu[iid], -diff, "sold", user_id, note=f"order {order_id}")
        if term:
            conn.execute("UPDATE pos_terminals SET last_seen = ? WHERE id = ?", (now, term["id"]))
        conn.commit()
    finally:
        conn.close()
    payment = None
    if fields["action"] == "pay":
        payment = pay(fid, order_id, fields["method"], user_id, account=fields.get("account"), given_cents=fields["given_cents"], ctx=ctx,
                      at=fields.get("at"))
    order = get_order(fid, order_id)
    order["payment"] = payment
    return order


def pay(fid, order_id, method, user_id, account=None, given_cents=None, ctx=None, at=None):
    """Pays an open order: at the counter or from a wallet right away, or online (a payment link or a provider's
    page): then the order stays open, waiting, until the payment comes in (payments.settle -> complete). Returns the
    online payment, or None."""
    conn = farm_db.get_conn()
    try:
        o = conn.execute("SELECT * FROM pos_orders WHERE id = ? AND feature_id = ?", (order_id, fid)).fetchone()
        if not o or o["status"] != "open":
            raise ValueError("That order was already paid or closed. Refresh the register.")
        if method in METHOD:
            if method == "cash" and given_cents is not None and given_cents < o["total_cents"]:
                raise ValueError("That's less than the total.")
            pid = payments.record(conn, o, method, o["total_cents"], user_id)
            complete(conn, o, method, user_id, payment_id=pid, given_cents=given_cents, at=at)
        elif method == "wallet":
            if (o["kind"] or "sale") != "sale" or not o["customer_id"]:
                raise ValueError("Put the member on the order to pay from their wallet.")
            payments.wallet_move(conn, o["customer_id"], -o["total_cents"], "spend", user_id, order_id=o["id"], feature_id=fid)
            pid = payments.record(conn, o, "wallet", o["total_cents"], user_id, account="wallet", provider_kind="wallet")
            complete(conn, o, "wallet", user_id, payment_id=pid, at=at)
        elif method == "online":
            conn.commit()
            conn.close()
            conn = None
            ctx = dict(ctx or {})
            row = places.feature(fid)
            ctx.setdefault("what", f"{(row['name'] if row else '') or 'Order'} #{order_id}")
            ctx["pay_link"] = _pay_link(fid)
            try:
                return payments.start(dict(o), account, user_id, ctx)
            except payments.ProviderError as e:
                raise ValueError(str(e)) from e
        else:
            raise ValueError("Pick how it's paid.")
        conn.commit()
        return None
    finally:
        if conn:
            conn.close()


def _pay_link(fid):
    conn = farm_db.get_conn()
    row = conn.execute("SELECT pay_link FROM places WHERE feature_id = ?", (fid,)).fetchone()
    conn.close()
    return row["pay_link"] if row else None


def complete(conn, order, method, user_id, account=None, payment_id=None, given_cents=None, at=None):
    """Marks an order paid, with its receipt number (inside the caller's transaction). A wallet top-up goes into the
    member's wallet now."""
    fid = order["feature_id"]
    number = (conn.execute("SELECT MAX(number) FROM pos_orders WHERE feature_id = ?", (fid,)).fetchone()[0] or 0) + 1
    label = None if order["label"] == "Waiting for payment" else order["label"]
    conn.execute("UPDATE pos_orders SET status = 'paid', method = ?, given_cents = ?, paid_by = ?, paid_at = ?, number = ?,"
                 " pay_account = ?, payment_id = ?, label = ? WHERE id = ?",
                 (method, given_cents, user_id, at or _now(), number, account, payment_id, label, order["id"]))
    if (order["kind"] or "sale") == "topup" and order["customer_id"]:
        payments.wallet_move(conn, order["customer_id"], order["total_cents"], "topup", user_id, order_id=order["id"], feature_id=fid)


def _special(fid, kind, customer_id, cents, terminal_id, user_id, label, name, status="open", method=None):
    conn = farm_db.get_conn()
    try:
        if not conn.execute("SELECT 1 FROM growers WHERE id = ? AND deleted_at IS NULL", (customer_id,)).fetchone():
            raise ValueError("Pick a member.")
        term = terminal_of(fid, terminal_id, conn)
        cur = conn.execute("INSERT INTO pos_orders (feature_id, terminal_id, kind, status, label, customer_id, subtotal_cents, total_cents,"
                           " opened_by, opened_at) VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)",
                           (fid, term["id"] if term else None, kind, label, customer_id, cents, cents, user_id, _now()))
        oid = cur.lastrowid
        conn.execute("INSERT INTO pos_lines (order_id, item_id, name, price_cents, qty) VALUES (?, NULL, ?, ?, 1)", (oid, name, cents))
        if status == "paid":
            o = conn.execute("SELECT * FROM pos_orders WHERE id = ?", (oid,)).fetchone()
            payments.wallet_move(conn, customer_id, cents, "cashout", user_id, order_id=oid, feature_id=fid)    # (cents < 0)
            pid = payments.record(conn, o, method, cents, user_id)
            complete(conn, o, method, user_id, payment_id=pid)
        conn.commit()
        return oid
    finally:
        conn.close()


def topup(fid, customer_id, cents, terminal_id, method, user_id, account=None, given_cents=None, ctx=None):
    """Money into a member's wallet, paid any way but from a wallet. Returns the order (with its online payment)."""
    if not cents or cents <= 0 or cents > places.PRICE_MAX:
        raise ValueError("Top up with an amount above 0.")
    if method == "wallet":
        raise ValueError("A wallet can't be topped up from a wallet.")
    oid = _special(fid, "topup", customer_id, cents, terminal_id, user_id, "Wallet top-up", "Wallet top-up")
    try:
        payment = pay(fid, oid, method, user_id, account=account, given_cents=given_cents, ctx=ctx)
    except ValueError:
        void_order(fid, oid, user_id, "top-up not paid")
        raise
    order = get_order(fid, oid)
    order["payment"] = payment
    return order


def cashout(fid, customer_id, cents, terminal_id, user_id):
    """Gives a member their wallet's money back in cash (all of it when cents is None). Returns the order."""
    have = payments.balance(customer_id)
    cents = have if cents is None else cents
    if cents <= 0:
        raise ValueError("There's nothing in the wallet to give back.")
    if cents > have:
        raise ValueError(f"The wallet only has {money(have, places.currency_default())}.")
    oid = _special(fid, "cashout", customer_id, -cents, terminal_id, user_id, "Wallet cash-out", "Wallet cash-out", status="paid", method="cash")
    return get_order(fid, oid)


def void_order(fid, order_id, user_id, reason=None, refund_by_hand=False):
    """Voids a paid order or drops an open tab; everything on it goes back into stock. Money paid goes back the way it
    came: online payments through their provider (or by hand, confirmed), a wallet is credited, a top-up taken back
    out of the wallet. Returns {"refunds": [...]} (links or notes for the crew), or raises ValueError."""
    conn = farm_db.get_conn()
    o = conn.execute("SELECT * FROM pos_orders WHERE id = ? AND feature_id = ?", (order_id, fid)).fetchone()
    pays = payments.for_order(order_id, conn) if o else []
    conn.close()
    if not o or o["status"] not in ("open", "paid"):
        raise ValueError("That order is already void.")
    kind = o["kind"] or "sale"
    if kind == "cashout":
        raise ValueError("A cash-out can't be voided: top the wallet up again instead.")
    if o["status"] == "paid" and kind == "topup" and payments.balance(o["customer_id"]) < o["total_cents"]:
        raise ValueError("Part of this top-up was already spent, so it can't be taken back.")
    refunds = []
    for p in pays:
        if p["status"] == "pending":
            payments.cancel(p["id"], user_id)
        elif p["status"] in ("paid", "late") and p["provider"] not in ("counter", "wallet"):
            try:
                r = payments.refund(p["id"], user_id, done_by_hand=refund_by_hand)
            except payments.ProviderError as e:
                raise ValueError(str(e)) from e
            refunds.append({"payment": p["id"], "link": r.get("link"), "note": r.get("note"), "label": method_label("online", p["account"])})
        elif p["status"] == "paid":
            payments.refund(p["id"], user_id)                        # (the record: the money goes back below, or as cash)
    conn = farm_db.get_conn()
    try:
        menu = {r["id"]: r for r in conn.execute("SELECT * FROM place_items WHERE feature_id = ?", (fid,))}
        for ln in _order_lines(conn, order_id):
            if ln["item_id"] in menu:
                places.adjust(conn, menu[ln["item_id"]], ln["qty"], "sold", user_id, note=f"void order {order_id}")
        if o["status"] == "paid" and o["method"] == "wallet" and o["customer_id"]:
            payments.wallet_move(conn, o["customer_id"], o["total_cents"], "refund", user_id, order_id=order_id, feature_id=fid)
        if o["status"] == "paid" and kind == "topup":
            payments.wallet_move(conn, o["customer_id"], -o["total_cents"], "topup back", user_id, order_id=order_id, feature_id=fid)
        conn.execute("UPDATE pos_orders SET status = 'void', void_by = ?, void_at = ?, void_reason = ? WHERE id = ?",
                     (user_id, _now(), " ".join(str(reason or "").split())[:NOTE_MAX] or ("tab dropped" if o["status"] == "open" else None), order_id))
        conn.commit()
    finally:
        conn.close()
    return {"refunds": refunds}


# ---------------------------------------------------------------- members

def members(fid, q="", limit=30):
    """Heroes to put on an order, with their visits and spend at this place (most regular first)."""
    q = " ".join(str(q or "").split())
    conn = farm_db.get_conn()
    rows = conn.execute(
        "SELECT g.id, g.name, COUNT(o.id) AS visits, COALESCE(SUM(o.total_cents), 0) AS spent_cents, MAX(o.paid_at) AS last,"
        " (SELECT COALESCE(SUM(w.delta_cents), 0) FROM wallet_moves w WHERE w.grower_id = g.id) AS wallet_cents"
        " FROM growers g LEFT JOIN pos_orders o ON o.customer_id = g.id AND o.feature_id = ? AND o.status = 'paid' AND o.kind = 'sale'"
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
    """The short version for the map and the control room since `since`: sales (orders, sales_cents: what was sold,
    however it was paid), the money taken (total_cents: everything but wallet payments, which were paid in at a
    top-up; cash-outs count minus), and open tabs."""
    own = conn is None
    conn = conn or farm_db.get_conn()
    since = since or datetime.now().strftime("%Y-%m-%dT00:00:00")
    row = conn.execute("SELECT COALESCE(SUM(kind = 'sale'), 0), COALESCE(SUM(CASE WHEN kind = 'sale' THEN total_cents END), 0),"
                       " COALESCE(SUM(CASE WHEN method != 'wallet' THEN total_cents END), 0) FROM pos_orders"
                       " WHERE feature_id = ? AND status = 'paid' AND paid_at >= ?", (fid, since)).fetchone()
    tabs = conn.execute("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM pos_orders WHERE feature_id = ? AND status = 'open'", (fid,)).fetchone()
    if own:
        conn.close()
    return {"orders": row[0], "sales_cents": row[1], "total_cents": row[2], "open_tabs": tabs[0], "tabs_cents": tabs[1]}


def report(fid, since=None, until=None, terminal_id=None):
    """Adds up the sales: totals, by payment, by item, by hour, by terminal and by seller, plus voids and open tabs."""
    since = since or datetime.now().strftime("%Y-%m-%dT00:00:00")
    conn = farm_db.get_conn()
    orders = _paid(conn, fid, since, until, terminal_id)
    voids = _paid(conn, fid, since, until, terminal_id, status="void")
    by_method, by_hour, by_terminal, by_seller, by_item = {}, {}, {}, {}, {}
    discount = 0
    kinds = {"topup": 0, "cashout": 0}
    for o in orders:
        kind = o["kind"] or "sale"
        if kind != "sale":
            kinds[kind] = kinds.get(kind, 0) + o["total_cents"]
        key = f"online:{o['pay_account']}" if o["method"] == "online" else (o["method"] or "other")
        m = by_method.setdefault(key, {"orders": 0, "cents": 0, "label": method_label(o["method"], o["pay_account"])})
        m["orders"] += 1
        m["cents"] += o["total_cents"]
        h = by_hour.setdefault(o["paid_at"][:13], {"orders": 0, "cents": 0})
        h["orders"] += 1
        h["cents"] += o["total_cents"]
        t = by_terminal.setdefault(o["terminal_name"] or "No register", {"orders": 0, "cents": 0})
        t["orders"] += 1
        t["cents"] += o["total_cents"]
        s = by_seller.setdefault(o["seller_name"] or "Someone", {"orders": 0, "cents": 0})
        s["orders"] += 1
        s["cents"] += o["total_cents"]
        discount += o["subtotal_cents"] - o["total_cents"]
        for ln in (_order_lines(conn, o["id"]) if kind == "sale" else []):
            i = by_item.setdefault(ln["name"], {"qty": 0, "cents": 0})
            i["qty"] += ln["qty"]
            i["cents"] += ln["qty"] * ln["price_cents"]
    tabs = open_tabs(fid, conn)
    extra = places._extra(conn, fid)
    late = [dict(r) for r in conn.execute("SELECT id, order_id, account, amount_cents, paid_at FROM payments WHERE feature_id = ? AND status = 'late'", (fid,))]
    conn.close()
    sales = [o for o in orders if (o["kind"] or "sale") == "sale"]
    sold = sum(o["total_cents"] for o in sales)
    return {
        "since": since, "until": until, "orders": len(sales), "sales_cents": sold,
        "total_cents": sum(o["total_cents"] for o in orders if o["method"] != "wallet"),
        "wallet_cents": sum(o["total_cents"] for o in sales if o["method"] == "wallet"),
        "topups_cents": kinds.get("topup", 0), "cashouts_cents": -kinds.get("cashout", 0),
        "average_cents": int(round(sold / len(sales))) if sales else 0, "discount_cents": discount,
        "items_sold": sum(i["qty"] for i in by_item.values()), "late_payments": late,
        "by_method": [{"id": k, **v} for k, v in sorted(by_method.items(), key=lambda kv: -kv[1]["cents"])],
        "by_item": [{"name": k, **v} for k, v in sorted(by_item.items(), key=lambda kv: (-kv[1]["qty"], kv[0]))],
        "by_hour": [{"hour": k[11:13] + ":00", "day": k[:10], **v} for k, v in sorted(by_hour.items())],
        "by_terminal": [{"name": k, **v} for k, v in sorted(by_terminal.items(), key=lambda kv: -kv[1]["cents"])],
        "by_seller": [{"name": k, **v} for k, v in sorted(by_seller.items(), key=lambda kv: -kv[1]["cents"])],
        "voids": len(voids), "void_cents": sum(v["total_cents"] for v in voids),
        "open_tabs": len(tabs), "tabs_cents": sum(t["total_cents"] for t in tabs),
        "recent": [{"id": o["id"], "number": o["number"], "at": o["paid_at"], "total_cents": o["total_cents"], "method": o["method"],
                    "method_label": method_label(o["method"], o["pay_account"]), "kind": o["kind"] or "sale",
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
    """The shift that's on now: since this register (or the whole place) was last closed, or since the start of the day."""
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
    w.writerow(["receipt", "status", "paid_at", "void_at", "method", "tab", "register", "sold_by", "discount_%", "item", "qty", "price", "line_total"])
    for r in rows:
        w.writerow([r["number"], r["status"], r["paid_at"] or "", r["void_at"] or "", r["method"] or "", r["label"] or "", r["terminal"] or "",
                    r["seller"] or "", r["discount_pct"] or 0, r["item"], r["qty"], f"{r['price_cents'] / 100:.2f}",
                    f"{r['qty'] * r['price_cents'] / 100:.2f}"])
    return out.getvalue()


# ---------------------------------------------------------------- the registers page: every register, and a new one in one go

# what a new register is on the map, by its starter menu: (on the garden map, on an event's map)
TILL_KIND = {"farm": ("stand", "shop"), "bar": ("bar", "bar"), "club": ("bar", "entrance"), "restaurant": ("food", "food"),
             "shop": ("shop", "shop"), "members": ("stand", "entrance"), "festival": ("shop", "tokens"), "": ("stand", "shop")}


def _where(event_id):
    """[lng, lat] for a new register: the event's venue or its map, or the garden's spot, or the middle of what's drawn."""
    import garden_map
    import json
    import random
    if event_id:
        import events
        ev = events.get(event_id)
        if ev and ev.get("venue_id"):
            row = places.feature(ev["venue_id"])
            if row:
                c = places.center(row)
                return [c[0] + random.uniform(-6e-5, 6e-5), c[1] + random.uniform(-6e-5, 6e-5)]
    rows = garden_map.list_features(event_id) or ([] if not event_id else garden_map.list_features())
    home = garden_map.get_home()
    if home and not (event_id and rows):
        lng, lat = home["lng"], home["lat"]
    elif rows:
        pts = []
        for r in rows:
            g = json.loads(r["geometry"])
            pts += [g["coordinates"]] if g["type"] == "Point" else (g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"])
        lng, lat = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    else:
        v = garden_map.default_view()
        lng, lat = v["lng"], v["lat"]
    return [round(lng + random.uniform(-1e-4, 1e-4), 8), round(lat + random.uniform(-1e-4, 1e-4), 8)]


def new_till(name, preset, event_id, user_id):
    """A point of sale with its register, ready to sell, in one go: a pin on the map (the garden's, or the event's; move it
    later), its starter menu, open, with whoever made it as its first crew. Returns its id."""
    import garden_map
    name = " ".join(str(name or "").split())[:garden_map.NAME_MAX]
    if not name:
        raise ValueError("Give the register a name, like “Farm stand” or “Main bar”.")
    if preset and preset not in PRESETS:
        raise ValueError("Pick a starter menu (or none).")
    cat = TILL_KIND.get(preset or "", TILL_KIND[""])[1 if event_id else 0]
    fid = garden_map.create_feature({"kind": "point", "category": cat, "name": name, "event_id": event_id,
                                     "geometry": {"type": "Point", "coordinates": _where(event_id)}}, user_id)
    places.save_settings(fid, {"pos": 1}, user_id)
    places.set_status(fid, "open", None, user_id)
    places.set_crew(fid, user_id, True)
    if preset:
        add_preset(fid, preset, user_id)
    add_terminal(fid, "Register 1", user_id)
    return fid


def tills(user):
    """Every point of sale you might sell at: the garden map's, and those of events on now, coming up in the next two
    weeks or just over. With where it is, how it's doing, today's sales and whether you can use it."""
    import events
    import garden_map
    now = datetime.now()
    maps = [(None, None)]
    for ev in events.list_events():
        if ev["status"] != "cancelled" and ev["start"] - timedelta(days=14) <= now <= ev["end"] + timedelta(days=1):
            maps.append((ev["id"], ev))
    out = []
    conn = farm_db.get_conn()
    for event_id, ev in maps:
        since = places.sales_since(event_id, now)
        for r in garden_map.list_features(event_id):
            p = garden_map.place_props(r)
            if not p or not p["pos"]:
                continue
            cat = garden_map.category(r["kind"], r["category"], bool(event_id)) or {}
            crew = places.crew(r["id"], conn)
            out.append({"id": r["id"], "name": r["name"] or cat.get("label", "Register"), "category_label": cat.get("label", ""),
                        "icon": cat.get("icon"), "color": r["color"] or cat.get("color"), "status": p["status"],
                        "status_label": (places.STATUS.get(p["status"]) or {}).get("label", ""),
                        "event": {"id": ev["id"], "title": ev["title"], "emoji": ev["kind_info"]["emoji"], "phase": ev["phase"], "when": ev["when"]} if ev else None,
                        "sales": summary(r["id"], since=since, conn=conn), "items": conn.execute(
                            "SELECT COUNT(*) FROM place_items WHERE feature_id = ? AND deleted_at IS NULL AND price_cents IS NOT NULL", (r["id"],)).fetchone()[0],
                        "crew": [c["name"] for c in crew],
                        "mine": any(c["id"] == user["id"] for c in crew),
                        "can_run": user.get("is_admin") or not crew or any(c["id"] == user["id"] for c in crew),
                        "currency": places._extra(conn, r["id"])["currency"]})
    conn.close()
    order = {"now": 0, None: 1, "upcoming": 2, "past": 3}
    out.sort(key=lambda t: (not t["mine"], order.get((t["event"] or {}).get("phase"), 1), not t["can_run"], not t["items"], t["name"].lower()))
    return out
