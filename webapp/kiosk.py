"""Self-service: a register that customers use themselves (a kiosk). A phone or tablet stands at the point of sale;
customers tap what they want and pay by scanning a QR code with their own phone. The device is signed out of the
crew member's account while it's a kiosk: it can only show this place's menu and take payments by QR code, so a
customer who leaves the page finds nothing else. A crew member signs in again to use it as a register.

Payments are online only, and must confirm themselves (no one is at the kiosk to tap "Money arrived"): the place's
own payment account when it has one, otherwise the test checkout (PAY_TEST=1). One customer at a time: a new order
from the kiosk drops whatever an earlier customer left unpaid there."""
import socket
from urllib.parse import urlparse

import farm_db
import payments
import places
import pos

TERMINAL = "Self-service"
IDLE_S = 60             # a basket left this long asks "Still there?" (the page)
PAY_WAIT_S = 300        # a QR code shown this long asks "Still paying?"


def account(row):
    """The payment account the kiosk uses for this place, or None: its own online account (not a payment link, which
    needs someone to confirm by hand), else the test checkout when it's on."""
    accs = payments.accounts()
    own = accs.get(places.settings(row).get("pay_account") or "")
    if own and own["provider"] != "link" and not own.get("problem"):
        return own
    return accs.get("test")


def terminal(fid, user_id):
    """The place's self-service register (made the first time)."""
    for t in pos.terminals(fid):
        if t["name"] == TERMINAL:
            return t["id"]
    return pos.add_terminal(fid, TERMINAL, user_id)


def menu(fid):
    """What customers can pick: the items with a price, and whether each has run out. No stock counts or sales."""
    return [{"id": i["id"], "item": i["item"], "price_cents": i["price_cents"], "section": i["section"], "unit": i["unit"],
             "out": i["out"], "few": bool(i["qty"] is not None and 0 < i["qty"] <= 3)}
            for i in places.items(fid) if i["for_sale"]]


def state(row):
    s = places.settings(row)
    acc = account(row)
    return {"place": {"id": row["id"], "name": row["name"] or "Self-service", "currency": s["currency"],
                      "status": s.get("status"), "open": s.get("status") not in ("closed", "out"), "hours": s["hours"]},
            "items": menu(row["id"]), "ready": bool(acc), "test": bool(acc and acc["test"]),
            "pay_label": acc["label"] if acc else None, "idle_s": IDLE_S, "pay_wait_s": PAY_WAIT_S}


def _drop(fid, order_id, user_id, why):
    """Drops an unpaid kiosk order: its payment stops, its stock comes back. A payment that came in meanwhile wins."""
    conn = farm_db.get_conn()
    pays = payments.for_order(order_id, conn)
    o = conn.execute("SELECT status FROM pos_orders WHERE id = ? AND feature_id = ?", (order_id, fid)).fetchone()
    conn.close()
    for p in pays:
        if p["status"] == "pending":
            p = payments.check(p["id"], force=True)
            if p and p["status"] == "paid":
                return False
            payments.cancel(p["id"], user_id)
    if o and o["status"] == "open":
        try:
            pos.void_order(fid, order_id, user_id, why)
        except ValueError:
            return False
    return True


def tidy(fid, tid, user_id):
    """One customer at a time: drops what an earlier customer left unpaid at this kiosk."""
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT id FROM pos_orders WHERE feature_id = ? AND terminal_id = ? AND status = 'open'", (fid, tid)).fetchall()
    conn.close()
    for r in rows:
        _drop(fid, r["id"], user_id, "self-service: left unpaid")


def order(row, tid, user_id, data, ctx):
    """A customer's order from the kiosk, paid by QR code. Returns (order, payment); raises ValueError."""
    acc = account(row)
    if not acc:
        raise ValueError("Paying here isn't set up yet. Ask the crew.")
    if not isinstance(data, dict):
        raise ValueError("Send the order as JSON.")
    lines = data.get("lines") or []
    if not isinstance(lines, list) or not lines:
        raise ValueError("Pick something first.")
    fields, msg = pos.clean_order({"lines": lines, "action": "pay", "method": "online", "account": acc["id"], "terminal_id": tid,
                                   "client_ref": data.get("client_ref"), "label": "Self-service"})
    if msg:
        raise ValueError(msg)
    if fields.get("client_ref"):            # sent twice (a double tap, a retry): the order and payment already going
        conn = farm_db.get_conn()
        seen = conn.execute("SELECT id FROM pos_orders WHERE feature_id = ? AND client_ref = ?", (row["id"], fields["client_ref"])).fetchone()
        pays = payments.for_order(seen["id"], conn) if seen else []
        conn.close()
        if seen:
            return pos.get_order(row["id"], seen["id"]), (payments.get(pays[-1]["id"]) if pays else None)
    tidy(row["id"], tid, user_id)
    have = {i["id"]: i for i in places.items(row["id"]) if i["for_sale"]}
    for iid, q in fields["lines"].items():           # customers can't take more than there is (the crew's register can)
        it = have.get(iid)
        if not it:
            raise ValueError("Something in your basket isn't sold any more. Please start over.")
        if it["qty"] is not None and q > it["qty"]:
            raise ValueError(f"Sorry, {it['item']} has sold out." if it["qty"] <= 0 else f"Sorry, there are only {it['qty']:g} of {it['item']} left.")
    try:
        o = pos.save_order(row["id"], fields, user_id, ctx=ctx)
    except ValueError:
        conn = farm_db.get_conn()          # (the order may be there, waiting for a payment that couldn't start)
        left = conn.execute("SELECT id FROM pos_orders WHERE feature_id = ? AND client_ref = ? AND status = 'open'",
                            (row["id"], fields.get("client_ref"))).fetchone() if fields.get("client_ref") else None
        conn.close()
        if left:
            _drop(row["id"], left["id"], user_id, "self-service: the payment couldn't start")
        raise
    return o, o.get("payment")


def payment_of(fid, tid, pid):
    """A payment this kiosk started (and no other)."""
    p = payments.get(pid)
    if not p or p["feature_id"] != fid:
        return None
    conn = farm_db.get_conn()
    o = conn.execute("SELECT terminal_id FROM pos_orders WHERE id = ?", (p["order_id"],)).fetchone()
    conn.close()
    return p if o and o["terminal_id"] == tid else None


def cancel(fid, p, user_id):
    """The customer gave up (or walked away): the payment stops and the order is dropped."""
    return _drop(fid, p["order_id"], user_id, "self-service: cancelled")


def lan_ip():
    """This device's address on the local network (for customers' phones on the same WiFi), or None."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))           # (no packet is sent: this only picks the network to use)
        ip = s.getsockname()[0]
    except OSError:
        ip = None
    finally:
        s.close()
    return ip if ip and not ip.startswith("127.") else None


def reachable_root(url_root):
    """Where a customer's phone can open this Nevet: NEVET_PUBLIC_URL, or the address the page was opened at; when
    that's the device itself (localhost, as on a phone running Nevet), its address on the WiFi instead."""
    public = payments.public_url()
    if public:
        return public
    u = urlparse(url_root or "")
    host = u.hostname or ""
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.startswith("127."):
        ip = lan_ip()
        if ip:
            return f"{u.scheme or 'http'}://{ip}{':' + str(u.port) if u.port else ''}"
    return (url_root or "").rstrip("/")
