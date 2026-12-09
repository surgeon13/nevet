"""Payments for the registers (pos.py): every payment is a record here, whatever it goes through, and the money itself never
touches Nevet. Card numbers never reach it: customers pay on the provider's own page (a QR code or a link on the register),
and Nevet only learns that they paid.

Accounts (who gets the money) are set in the .env file, one block per account, so the keys stay out of the database
and the web pages:

    PAY_MAIN_PROVIDER=payplus            # payplus, btcpay
    PAY_MAIN_LABEL=Card · Bit · Apple Pay
    PAY_MAIN_API_KEY=...  PAY_MAIN_SECRET_KEY=...  PAY_MAIN_PAGE_UID=...  PAY_MAIN_SANDBOX=1

Each point of sale picks one (places.pay_account), so every vendor at a festival can use their own account. Two more
are always there: **link** (the place's own payment link, e.g. a Bit or PayBox business link: the register shows its QR
code and the crew confirm when they see the money), and **test** (PAY_TEST=1: a pretend checkout inside Nevet, to
try everything without money).

A payment goes pending -> paid (or failed / cancelled / expired), and paid -> refunded. Providers confirm in two ways,
either is enough: a signed message to /api/pay/webhook/<account> (needs NEVET_PUBLIC_URL, a public https address such
as Tailscale Funnel's), and the register asking every few seconds while it waits (check()). A message is never trusted
on its own: its signature is checked, then the payment is looked up with the provider and its amount compared, and
the same message twice changes nothing (payment_events).

Members' wallets (wallet_moves): money paid in at a register (a top-up), spent at any register here, given back on a void,
cashed out at the end. Only the member, the crew of a register serving them and the admin see a wallet.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import farm_db

STATUSES = {"pending": "Waiting for payment", "paid": "Paid", "failed": "Didn't go through", "cancelled": "Cancelled",
            "expired": "Expired", "refunded": "Refunded", "late": "Paid after it was cancelled: refund it"}
COUNTER = {"cash", "card", "tokens", "other"}         # paid at the counter: recorded as they happen
EXPIRES_MIN = 30
CHECK_EVERY_S = 4


def _now():
    return datetime.now().isoformat(timespec="seconds")


def currency_code():
    return (os.environ.get("PAY_CURRENCY") or "ILS").upper()[:3]


def public_url(fallback=""):
    """Where providers and customers' phones reach this Nevet (NEVET_PUBLIC_URL, e.g. https://raspi03b.<tailnet>.ts.net)."""
    return (os.environ.get("NEVET_PUBLIC_URL") or fallback or "").rstrip("/")


_SECRET = []


def _secret():
    """The site's own secret (the same one that signs logins), for signing Nevet's public payment links."""
    if not _SECRET:
        import auth
        _SECRET.append(("payments:" + auth.load_secret_key(farm_db.DB_PATH.parent)).encode())
    return _SECRET[0]


def sign(text):
    """A short signature for public links Nevet hands out (the test checkout, the thank-you page)."""
    return hmac.new(_secret(), str(text).encode(), hashlib.sha256).hexdigest()[:24]


def _http(method, url, headers=None, body=None, timeout=15):
    """One JSON request to a provider -> (status, parsed body). Tests replace this."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json",
                                                                          "Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProviderError(f"Can't reach the payment provider ({getattr(e, 'reason', e)}).")
    try:
        return status, json.loads(raw.decode() or "null")
    except ValueError:
        return status, {"raw": raw[:300].decode(errors="replace")}


class ProviderError(Exception):
    pass


# ---------------------------------------------------------------- providers

class Provider:
    """One kind of payment provider. Subclasses fill in what they can do."""
    kind, methods, online, manual = "", "", True, False

    def __init__(self, account):
        self.a = account

    def setting(self, key, default=""):
        return self.a["env"].get(key, default)

    def create(self, p, ctx):            # -> {"ref", "link", "receipt"?}
        raise NotImplementedError

    def status(self, p):                 # -> {"state": paid|pending|failed|expired, "txn", "amount_cents", "currency"} or None
        return None

    def verify(self, headers, raw):      # -> the message as a dict, or raise ProviderError
        raise ProviderError("This account doesn't take messages.")

    def event(self, msg):                # -> {"ref", "key", "hint"}
        return {}

    def refund(self, p):                 # -> {"ref"?, "link"?, "note"?}
        raise ProviderError("Refund it in the provider's own app.")

    def cancel(self, p):
        pass


class TestProvider(Provider):
    """A pretend checkout inside Nevet (PAY_TEST=1): the whole flow, no money."""
    kind, methods = "test", "Test payment: no real money"

    def create(self, p, ctx):
        base = ctx.get("base", "")
        return {"ref": f"test-{p['id']}", "link": f"{base}/pay/test/{p['id']}?t={sign(p['id'])}"}

    def verify(self, headers, raw):
        if not hmac.compare_digest(headers.get("x-nevet-test-sig", ""), sign(raw.decode())):
            raise ProviderError("bad signature")
        return json.loads(raw)

    def event(self, msg):
        return {"ref": msg.get("ref"), "key": msg.get("txn"), "hint": msg.get("status"),
                "txn": msg.get("txn"), "amount_cents": msg.get("amount_cents"), "currency": msg.get("currency")}

    def refund(self, p):
        return {"ref": f"test-refund-{p['id']}", "note": "Test refund: no money moved."}


class LinkProvider(Provider):
    """The place's own payment link (a Bit, PayBox or any payment page): the register shows its QR code, and the crew
    confirm when they see the money arrive. Refunds happen in their payment app."""
    kind, methods, manual = "link", "Your payment link (Bit, PayBox...)", True

    def create(self, p, ctx):
        link = (ctx.get("pay_link") or "").strip()
        if not link:
            raise ProviderError("This place has no payment link yet (set it in the place's payment settings).")
        amount = f"{p['amount_cents'] / 100:.2f}"
        return {"ref": f"link-{p['id']}", "link": link.replace("{amount}", amount).replace("{ref}", f"nevet-{p['id']}")}


class PayPlus(Provider):
    """PayPlus (Israel): cards, Bit, Apple Pay and Google Pay on PayPlus's own payment page, and its official
    receipts (Invoice+). PAY_<X>_API_KEY, _SECRET_KEY, _PAGE_UID (the payment page), _SANDBOX=1 (their test system),
    _INVOICE=1 (issue a receipt with each payment). Written from PayPlus's API documentation: try it on their sandbox
    before using it for real."""
    kind, methods = "payplus", "Card · Bit · Apple Pay · Google Pay"

    def base(self):
        return ("https://restapidev.payplus.co.il" if self.setting("SANDBOX") in ("1", "true", "yes")
                else "https://restapi.payplus.co.il") + "/api/v1.0"

    def headers(self):
        return {"api-key": self.setting("API_KEY"), "secret-key": self.setting("SECRET_KEY")}

    def create(self, p, ctx):
        body = {"payment_page_uid": self.setting("PAGE_UID"), "amount": round(p["amount_cents"] / 100, 2),
                "currency_code": p["currency"], "charge_method": 1, "sendEmailApproval": False, "sendEmailFailure": False,
                "more_info": f"nevet-{p['id']}", "expiry_datetime": str(EXPIRES_MIN),
                "items": [{"name": ctx.get("what") or "Order", "quantity": 1, "price": round(p["amount_cents"] / 100, 2)}],
                "initial_invoice": self.setting("INVOICE") in ("1", "true", "yes")}
        base = public_url()
        if base:
            body.update(refURL_success=f"{base}/pay/done/{p['id']}?t={sign(p['id'])}",
                        refURL_failure=f"{base}/pay/done/{p['id']}?t={sign(p['id'])}",
                        refURL_callback=f"{base}/api/pay/webhook/{self.a['id']}")
        status, r = _http("POST", self.base() + "/PaymentPages/generateLink", self.headers(), body)
        data = (r or {}).get("data") or {}
        if status >= 400 or not data.get("payment_page_link"):
            raise ProviderError("PayPlus didn't make the payment page: " + str(((r or {}).get("results") or {}).get("description") or status))
        return {"ref": data.get("page_request_uid"), "link": data["payment_page_link"]}

    def verify(self, headers, raw):
        if headers.get("user-agent", "") != "PayPlus" or not headers.get("hash"):
            raise ProviderError("not from PayPlus")
        key = self.setting("SECRET_KEY").encode()
        sent = headers.get("hash", "")
        msg = json.loads(raw)
        for text in (raw, json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode()):    # (the raw body, or as JSON.stringify writes it)
            if hmac.compare_digest(base64.b64encode(hmac.new(key, text, hashlib.sha256).digest()).decode(), sent):
                return msg
        raise ProviderError("bad signature")

    @staticmethod
    def _txn(msg):
        """The transaction in a callback or an IPN answer, whichever shape it comes in."""
        for t in ((msg or {}).get("transaction"), (msg or {}).get("data"), msg):
            if isinstance(t, list):
                t = t[0] if t else None
            if isinstance(t, dict) and (t.get("status_code") or t.get("uid") or t.get("transaction_uid")):
                return t
        return {}

    def event(self, msg):
        t = self._txn(msg)
        return {"ref": t.get("payment_page_request_uid") or (msg or {}).get("payment_page_request_uid") or t.get("page_request_uid"),
                "key": t.get("uid") or t.get("transaction_uid"), "hint": "paid" if str(t.get("status_code")) == "000" else None}

    def status(self, p):
        if not p.get("ref"):
            return None
        status, r = _http("POST", self.base() + "/PaymentPages/ipn", self.headers(), {"payment_request_uid": p["ref"]})
        t = self._txn(r)
        if status >= 400 or not t:
            return None                                    # nothing yet (or not found): still waiting
        code = str(t.get("status_code") or "")
        amount = t.get("amount")
        return {"state": "paid" if code == "000" else "failed" if code else "pending",
                "txn": t.get("uid") or t.get("transaction_uid"),
                "amount_cents": int(round(float(amount) * 100)) if amount not in (None, "") else None,
                "currency": (t.get("currency") or t.get("currency_code") or "").upper() or None}

    def refund(self, p):
        if not p.get("txn"):
            raise ProviderError("PayPlus didn't give a transaction to refund.")
        status, r = _http("POST", self.base() + "/Transactions/RefundByTransactionUID", self.headers(),
                          {"transaction_uid": p["txn"], "amount": round(p["amount_cents"] / 100, 2),
                           "initial_invoice": self.setting("INVOICE") in ("1", "true", "yes")})
        res = (r or {}).get("results") or {}
        if status >= 400 or str(res.get("status", "")).lower() not in ("success", ""):
            raise ProviderError("PayPlus didn't refund it: " + str(res.get("description") or status))
        return {"ref": self._txn(r).get("uid") or "payplus"}


class BTCPay(Provider):
    """BTCPay Server (open source): Bitcoin and Lightning, priced in shekels at the moment of paying.
    PAY_<X>_URL (your BTCPay server), _STORE_ID, _API_KEY (Greenfield API key: invoices, pull payments),
    _WEBHOOK_SECRET (from the store's webhook settings, pointing at /api/pay/webhook/<account>),
    _REFUND_METHOD (BTC by default). A Pi 3B is too small to run BTCPay itself: use a server or a host."""
    kind, methods = "btcpay", "Bitcoin · Lightning"

    def api(self, path):
        return f"{self.setting('URL').rstrip('/')}/api/v1/stores/{self.setting('STORE_ID')}{path}"

    def headers(self):
        return {"Authorization": f"token {self.setting('API_KEY')}"}

    def create(self, p, ctx):
        body = {"amount": f"{p['amount_cents'] / 100:.2f}", "currency": p["currency"],
                "metadata": {"orderId": f"nevet-{p['id']}", "itemDesc": ctx.get("what") or "Order"},
                "checkout": {"expirationMinutes": EXPIRES_MIN}}
        base = public_url()
        if base:
            body["checkout"]["redirectURL"] = f"{base}/pay/done/{p['id']}?t={sign(p['id'])}"
        status, r = _http("POST", self.api("/invoices"), self.headers(), body)
        if status >= 400 or not (r or {}).get("checkoutLink"):
            raise ProviderError("BTCPay didn't make the invoice: " + str((r or {}).get("message") or status))
        return {"ref": r["id"], "link": r["checkoutLink"]}

    def verify(self, headers, raw):
        sent = headers.get("btcpay-sig", "")
        want = "sha256=" + hmac.new(self.setting("WEBHOOK_SECRET").encode(), raw, hashlib.sha256).hexdigest()
        if not self.setting("WEBHOOK_SECRET") or not hmac.compare_digest(sent, want):
            raise ProviderError("bad signature")
        return json.loads(raw)

    def event(self, msg):
        return {"ref": msg.get("invoiceId"), "key": msg.get("deliveryId") or f"{msg.get('invoiceId')}:{msg.get('type')}",
                "hint": {"InvoiceSettled": "paid", "InvoiceExpired": "expired", "InvoiceInvalid": "failed"}.get(msg.get("type"))}

    def status(self, p):
        if not p.get("ref"):
            return None
        status, r = _http("GET", self.api(f"/invoices/{p['ref']}"), self.headers())
        if status >= 400 or not isinstance(r, dict):
            return None
        state = {"Settled": "paid", "Expired": "expired", "Invalid": "failed"}.get(r.get("status"), "pending")
        try:
            amount = int(round(float(r.get("amount")) * 100))
        except (TypeError, ValueError):
            amount = None
        return {"state": state, "txn": r.get("id"), "amount_cents": amount, "currency": (r.get("currency") or "").upper() or None}

    def refund(self, p):
        status, r = _http("POST", self.api(f"/invoices/{p['ref']}/refund"), self.headers(),
                          {"refundVariant": "Fiat", "paymentMethod": self.setting("REFUND_METHOD") or "BTC",
                           "name": f"Refund: Nevet payment {p['id']}"})
        if status >= 400 or not (r or {}).get("id"):
            raise ProviderError("BTCPay didn't make the refund: " + str((r or {}).get("message") or status))
        return {"ref": r["id"], "link": r.get("viewLink"),
                "note": "Give the customer this refund link (QR): they claim it with their own wallet."}

    def cancel(self, p):
        try:
            _http("POST", self.api(f"/invoices/{p['ref']}/status"), self.headers(), {"status": "Invalid"})
        except ProviderError:
            pass


PROVIDERS = {"test": TestProvider, "link": LinkProvider, "payplus": PayPlus, "btcpay": BTCPay}
NEEDS = {"payplus": ("API_KEY", "SECRET_KEY", "PAGE_UID"), "btcpay": ("URL", "STORE_ID", "API_KEY")}


def accounts():
    """{id: account}: the ones set in the environment (PAY_<NAME>_PROVIDER...), the place's own link, and the test
    account (PAY_TEST=1). An account missing a key it needs is listed with `problem` set and can't be used."""
    out = {"link": {"id": "link", "provider": "link", "label": "Payment link (QR)", "env": {}, "test": False}}
    if os.environ.get("PAY_TEST", "").lower() in ("1", "true", "yes"):
        out["test"] = {"id": "test", "provider": "test", "label": "Test payment (no real money)", "env": {}, "test": True}
    for key, value in os.environ.items():
        m = re.match(r"^PAY_([A-Z0-9]+)_PROVIDER$", key)
        if not m or value not in PROVIDERS or value in ("test", "link"):
            continue
        name = m.group(1)
        env = {k[len(f"PAY_{name}_"):]: v for k, v in os.environ.items() if k.startswith(f"PAY_{name}_")}
        acc = {"id": name.lower(), "provider": value, "env": env,
               "label": env.get("LABEL") or f"{PROVIDERS[value].methods} ({name.title()})",
               "test": env.get("SANDBOX", "").lower() in ("1", "true", "yes")}
        missing = [n for n in NEEDS.get(value, ()) if not env.get(n)]
        if missing:
            acc["problem"] = "missing " + ", ".join(f"PAY_{name}_{n}" for n in missing)
        out[acc["id"]] = acc
    return out


def public_accounts():
    """The accounts for the page (never the keys)."""
    return [{"id": a["id"], "provider": a["provider"], "label": a["label"], "methods": PROVIDERS[a["provider"]].methods,
             "test": a["test"], "problem": a.get("problem")} for a in accounts().values()]


def provider(account_id):
    acc = accounts().get(account_id or "")
    if not acc or acc.get("problem"):
        raise ProviderError("That payment account isn't set up on this Nevet.")
    return PROVIDERS[acc["provider"]](acc)


# ---------------------------------------------------------------- payment records

def _row(conn, pid):
    r = conn.execute("SELECT * FROM payments WHERE id = ?", (pid,)).fetchone()
    return dict(r) if r else None


def get(pid, conn=None):
    own = conn is None
    conn = conn or farm_db.get_conn()
    p = _row(conn, pid)
    if own:
        conn.close()
    if p:
        p["status_label"] = STATUSES.get(p["status"], p["status"])
    return p


def for_order(order_id, conn):
    return [dict(r) for r in conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id", (order_id,))]


def record(conn, order, method, amount_cents, user_id, account="counter", provider_kind="counter", status="paid", txn=None, note=None):
    """A payment that's done as it happens (the counter, a wallet), inside the caller's transaction."""
    cur = conn.execute("INSERT INTO payments (order_id, feature_id, account, provider, method, amount_cents, currency, status, txn, note,"
                       " created_by, created_at, paid_at, confirmed_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (order["id"], order["feature_id"], account, provider_kind, method, amount_cents, currency_code(), status, txn, note,
                        user_id, _now(), _now() if status == "paid" else None, user_id))
    return cur.lastrowid


def start(order, account_id, user_id, ctx):
    """Starts an online payment for an open order: the provider's page, its link and QR code. Returns the payment, or
    raises ProviderError (the payment is then kept as failed, and the order stays open)."""
    prov = provider(account_id)
    conn = farm_db.get_conn()
    try:
        for old in conn.execute("SELECT * FROM payments WHERE order_id = ? AND status = 'pending'", (order["id"],)).fetchall():
            conn.execute("UPDATE payments SET status = 'cancelled', note = 'replaced by a new payment' WHERE id = ?", (old["id"],))
        cur = conn.execute("INSERT INTO payments (order_id, feature_id, account, provider, method, amount_cents, currency, status, created_by, created_at)"
                           " VALUES (?, ?, ?, ?, 'online', ?, ?, 'pending', ?, ?)",
                           (order["id"], order["feature_id"], account_id, prov.kind, order["total_cents"], currency_code(), user_id, _now()))
        pid = cur.lastrowid
        conn.commit()
        p = _row(conn, pid)
    finally:
        conn.close()
    try:
        made = prov.create(p, ctx)
    except (ProviderError, NotImplementedError, KeyError, ValueError) as e:
        _set(pid, status="failed", note=str(e)[:200])
        raise ProviderError(str(e)) from e
    _set(pid, ref=made.get("ref"), link=made.get("link"), receipt=made.get("receipt"))
    return get(pid)


def _set(pid, conn=None, **fields):
    own = conn is None
    conn = conn or farm_db.get_conn()
    conn.execute(f"UPDATE payments SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?", (*fields.values(), pid))
    if own:
        conn.commit()
        conn.close()


def settle(pid, user_id=None, txn=None, amount_cents=None, currency=None, by_provider=True):
    """The money is in: the payment is paid and its order with it (pos.complete). The same news twice changes nothing,
    and an amount that doesn't match isn't accepted. A payment that comes in after it was cancelled is kept as 'late'
    for the crew to refund. Returns the payment."""
    import pos
    p = get(pid)
    if not p:
        return None
    if amount_cents is not None and (amount_cents != p["amount_cents"] or (currency and currency != p["currency"])):
        _set(pid, note=f"amount didn't match: {amount_cents} {currency}")
        raise ProviderError("The amount paid doesn't match the order.")
    if p["status"] == "paid" or p["status"] == "late":
        return p
    if p["status"] != "pending":
        _set(pid, status="late", txn=txn or p["txn"], paid_at=_now(), note="paid after it was cancelled")
        return get(pid)
    conn = farm_db.get_conn()
    try:
        cur = conn.execute("UPDATE payments SET status = 'paid', paid_at = ?, txn = COALESCE(?, txn), confirmed_by = ? WHERE id = ? AND status = 'pending'",
                           (_now(), txn, None if by_provider else user_id, pid))
        if cur.rowcount:
            order = conn.execute("SELECT * FROM pos_orders WHERE id = ?", (p["order_id"],)).fetchone()
            if order and order["status"] == "open":
                pos.complete(conn, order, p["method"] if p["method"] != "online" else ("link" if p["provider"] == "link" else "online"),
                             user_id or p["created_by"], account=p["account"], payment_id=pid)
            elif order and order["status"] == "paid":     # paid another way meanwhile: this one must go back
                conn.execute("UPDATE payments SET status = 'late', note = 'the order was already paid' WHERE id = ?", (pid,))
        conn.commit()
    finally:
        conn.close()
    return get(pid)


def apply(pid, result):
    """What a provider said about a payment (status()) -> the payment, updated."""
    if not result:
        return get(pid)
    if result["state"] == "paid":
        return settle(pid, txn=result.get("txn"), amount_cents=result.get("amount_cents"), currency=result.get("currency"))
    if result["state"] in ("failed", "expired"):
        conn = farm_db.get_conn()
        conn.execute("UPDATE payments SET status = ? WHERE id = ? AND status = 'pending'", (result["state"], pid))
        conn.commit()
        conn.close()
    return get(pid)


def check(pid, force=False):
    """Asks the provider how a waiting payment is doing (not more often than every few seconds)."""
    p = get(pid)
    if not p or p["status"] != "pending":
        return p
    if not force and p["checked_at"] and (datetime.now() - datetime.fromisoformat(p["checked_at"])).total_seconds() < CHECK_EVERY_S:
        return p
    _set(pid, checked_at=_now())
    try:
        prov = provider(p["account"])
        result = prov.status(p)
    except ProviderError:
        return get(pid)
    if not result and p["created_at"] < (datetime.now() - timedelta(minutes=EXPIRES_MIN + 5)).isoformat(timespec="seconds") and not prov.manual:
        result = {"state": "expired"}
    try:
        return apply(pid, result)
    except ProviderError:
        return get(pid)


def cancel(pid, user_id):
    p = get(pid)
    if not p or p["status"] != "pending":
        return p
    try:
        provider(p["account"]).cancel(p)
    except ProviderError:
        pass
    _set(pid, status="cancelled", note=f"cancelled by #{user_id}")
    return get(pid)


def confirm(pid, user_id):
    """The crew saw the money arrive (a payment link has no other way to tell)."""
    return settle(pid, user_id=user_id, by_provider=False)


def refund(pid, user_id, done_by_hand=False):
    """Gives a payment back through its provider (or records that the crew did it by hand). Returns
    {"payment", "link"?, "note"?}, or raises ProviderError."""
    p = get(pid)
    if not p or p["status"] not in ("paid", "late"):
        raise ProviderError("Only a paid payment can be refunded.")
    out = {}
    if p["provider"] in ("counter", "wallet"):
        pass                                               # the register gives cash back / the wallet is credited by the void
    elif p["provider"] == "link" or done_by_hand:
        if not done_by_hand:
            raise ProviderError("Refund it in your payment app first, then confirm here.")
        out["note"] = "Refunded by hand."
    else:
        out = provider(p["account"]).refund(p)
    _set(pid, status="refunded", refunded_at=_now(), refunded_by=user_id, refund_ref=out.get("link") or out.get("ref"))
    out["payment"] = get(pid)
    return out


# ---------------------------------------------------------------- messages from providers

def webhook(account_id, headers, raw):
    """A provider's message: check its signature, find the payment, ask the provider to be sure, settle it.
    Returns (http status, text). A message that was already acted on is answered but changes nothing; one that
    couldn't be acted on yet (the provider wasn't sure, the amount didn't match) is tried again when it comes again."""
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}       # (header names in any case)
    try:
        prov = provider(account_id)
        msg = prov.verify(headers, raw)
        ev = prov.event(msg)
    except (ProviderError, ValueError, KeyError) as e:
        _log(account_id, None, None, "rejected", False, str(e)[:120])
        return 401, "rejected"
    conn = farm_db.get_conn()
    p = conn.execute("SELECT * FROM payments WHERE account = ? AND ref = ? ORDER BY id DESC LIMIT 1", (account_id, ev.get("ref"))).fetchone()
    seen = conn.execute("SELECT ok FROM payment_events WHERE account = ? AND event_key = ?", (account_id, ev.get("key"))).fetchone() \
        if ev.get("key") else None
    conn.close()
    if not p:
        _log(account_id, None, None, "unknown", False, f"no payment for {ev.get('ref')}")
        return 200, "unknown payment"                       # (answered, so the provider stops resending)
    if seen and seen["ok"]:
        return 200, "already seen"
    note = None
    try:
        if prov.kind == "test":                            # (a pretend checkout: its message is the whole truth)
            if ev.get("hint") == "paid":
                settle(p["id"], txn=ev.get("txn"), amount_cents=ev.get("amount_cents"), currency=ev.get("currency"))
            elif ev.get("hint") in ("failed", "expired"):
                apply(p["id"], {"state": ev["hint"]})
        else:
            check(p["id"], force=True)
    except ProviderError as e:
        note = str(e)[:120]
    after = get(p["id"])
    done = after["status"] != "pending" or ev.get("hint") is None
    _log(account_id, ev.get("key"), p["id"], ev.get("hint") or "message", done and not note, note)
    return 200, "ok" if done and not note else "noted"


def _log(account_id, key, pid, kind, ok, note):
    """Keeps a provider's message (by its key: a message seen before is updated, not added again)."""
    conn = farm_db.get_conn()
    try:
        if key and conn.execute("SELECT 1 FROM payment_events WHERE account = ? AND event_key = ?", (account_id, key)).fetchone():
            conn.execute("UPDATE payment_events SET ok = ?, note = ?, payment_id = ?, at = ? WHERE account = ? AND event_key = ?",
                         (1 if ok else 0, note, pid, _now(), account_id, key))
        else:
            conn.execute("INSERT INTO payment_events (account, event_key, payment_id, kind, ok, note, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (account_id, key, pid, kind, 1 if ok else 0, note, _now()))
        conn.commit()
    finally:
        conn.close()


def test_message(p, status="paid"):
    """The test checkout's 'Pay' button: the message a provider would send, and its signature."""
    raw = json.dumps({"ref": p["ref"], "status": status, "txn": f"test-txn-{p['id']}",
                      "amount_cents": p["amount_cents"], "currency": p["currency"]}).encode()
    return raw, {"X-Nevet-Test-Sig": sign(raw.decode())}


# ---------------------------------------------------------------- wallets

def balance(grower_id, conn=None):
    own = conn is None
    conn = conn or farm_db.get_conn()
    b = conn.execute("SELECT COALESCE(SUM(delta_cents), 0) FROM wallet_moves WHERE grower_id = ?", (grower_id,)).fetchone()[0]
    if own:
        conn.close()
    return b


def wallet_move(conn, grower_id, delta_cents, kind, user_id, order_id=None, feature_id=None, note=None):
    """Adds or takes money in a wallet, inside the caller's transaction. Taking more than there is raises ValueError."""
    if delta_cents < 0 and balance(grower_id, conn) + delta_cents < 0:
        raise ValueError("There isn't enough in the wallet.")
    conn.execute("INSERT INTO wallet_moves (grower_id, delta_cents, kind, order_id, feature_id, by_id, note, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (grower_id, delta_cents, kind, order_id, feature_id, user_id, note, _now()))


def wallet(grower_id, limit=50):
    """A member's wallet: the balance and the latest moves, with where they happened."""
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT w.*, f.name AS place FROM wallet_moves w LEFT JOIN map_features f ON f.id = w.feature_id"
                        " WHERE w.grower_id = ? ORDER BY w.id DESC LIMIT ?", (grower_id, limit)).fetchall()
    out = {"balance_cents": balance(grower_id, conn), "moves": [dict(r) for r in rows]}
    conn.close()
    return out
