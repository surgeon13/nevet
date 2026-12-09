"""Payments on the registers (payments.py, pos.py): the test checkout end to end, payment links confirmed by the crew,
PayPlus and BTCPay through their APIs (answered here by a pretend server), signed messages checked and never counted
twice, refunds on voids, late payments, and members' wallets."""
import base64
import hashlib
import hmac
import json
import re

import pytest

from conftest import SEED, _client, nevet_app

import payments
import pos

H = {"X-CSRF-Token": "test-token"}


def post(client, url, body=None):
    r = client.post(url, json=body or {}, headers=H)
    return r, r.get_json(silent=True)


@pytest.fixture(scope="module")
def bar():
    """A bar on the event's map with a menu (no crew: anyone can use its register)."""
    c = _client(nevet_app.app, SEED["ids"]["Dana"])
    r, f = post(c, f"/api/events/{SEED['event']}/map/features", {"kind": "point", "category": "bar", "name": "Cocktail bar",
                                                                  "geometry": {"type": "Point", "coordinates": [34.95, 31.61]}})
    fid = f["id"]
    post(c, f"/api/places/{fid}/preset", {"preset": "bar"})
    items = c.get(f"/api/places/{fid}").get_json()["items"]
    beer = next(i for i in items if i["item"] == "Beer")
    post(c, f"/api/places/{fid}/items/{beer['id']}", {"qty": "50"})
    return {"id": fid, "beer": beer["id"], "price": beer["price_cents"]}


def stock(client, bar):
    return next(i for i in client.get(f"/api/places/{bar['id']}").get_json()["items"] if i["id"] == bar["beer"])["qty"]


def order(client, bar, n=2, **how):
    return post(client, f"/api/pos/{bar['id']}/orders", {"action": "pay", "lines": [{"item_id": bar["beer"], "qty": n}], **how})


def test_test_checkout_end_to_end(member, guest, bar, monkeypatch):
    monkeypatch.setenv("PAY_TEST", "1")
    before = stock(member, bar)
    r, x = order(member, bar, 2, method="online", account="test")
    assert r.status_code == 200, x
    o, p = x["order"], x["order"]["payment"]
    assert o["status"] == "open" and p["status"] == "pending" and p["amount_cents"] == 2 * bar["price"]
    assert "<svg" in p["qr_svg"] and "/pay/test/" in p["link"]
    assert stock(member, bar) == before - 2                                   # set aside while it waits
    link = p["link"].split("://", 1)[-1].split("/", 1)[1]
    page = guest.get("/" + link)                                              # the customer's phone, not logged in
    assert page.status_code == 200 and b"Test payment" in page.data
    r = guest.post("/" + link, data={"do": "pay", "_csrf": "test-token"})
    assert r.status_code == 302 and "/pay/done/" in r.headers["Location"]
    y = member.get(f"/api/pos/{bar['id']}/payments/{p['id']}").get_json()
    assert y["status"] == "paid" and y["order"]["status"] == "paid" and y["order"]["number"]
    assert y["order"]["method"] == "online" and y["order"]["label"] is None
    assert stock(member, bar) == before - 2                                   # sold once, not twice
    # the same message again changes nothing
    raw, headers = payments.test_message(payments.get(p["id"]))
    r = guest.post("/api/pay/webhook/test", data=raw, headers=headers, content_type="application/json")
    assert r.status_code == 200 and r.data == b"already seen"
    assert member.get(f"/api/pos/{bar['id']}/orders/{o['id']}").get_json()["number"] == y["order"]["number"]


def test_bad_messages_are_refused(guest, bar, monkeypatch):
    monkeypatch.setenv("PAY_TEST", "1")
    body = json.dumps({"ref": "test-1", "status": "paid"}).encode()
    assert guest.post("/api/pay/webhook/test", data=body, headers={"X-Nevet-Test-Sig": "nope"}).status_code == 401
    assert guest.post("/api/pay/webhook/nosuch", data=body).status_code == 401
    assert guest.get("/pay/test/1?t=wrong").status_code == 404                # the public pages need their signature


def test_a_declined_payment_keeps_the_tab(member, guest, bar, monkeypatch):
    monkeypatch.setenv("PAY_TEST", "1")
    r, x = order(member, bar, 1, method="online", account="test", label="Table 9")
    p = x["order"]["payment"]
    guest.post("/" + p["link"].split("://", 1)[-1].split("/", 1)[1], data={"do": "fail", "_csrf": "test-token"})
    y = member.get(f"/api/pos/{bar['id']}/payments/{p['id']}").get_json()
    assert y["status"] == "failed"
    tabs = member.get(f"/api/pos/{bar['id']}").get_json()["tabs"]
    assert any(t["id"] == x["order"]["id"] and t["label"] == "Table 9" for t in tabs)
    r, z = post(member, f"/api/pos/{bar['id']}/orders", {"id": x["order"]["id"], "action": "pay", "method": "cash", "label": "Table 9",
                                                         "lines": [{"item_id": bar["beer"], "qty": 1}]})
    assert z["order"]["status"] == "paid" and z["order"]["method"] == "cash"


def test_payment_link_confirmed_and_refunded_by_hand(member, bar):
    r, d = post(member, f"/api/places/{bar['id']}", {"pay_link": "https://pay.example.org/me?amount={amount}"})
    assert r.status_code == 200
    r, x = order(member, bar, 1, method="link")
    p = x["order"]["payment"]
    assert p["manual"] and p["link"] == f"https://pay.example.org/me?amount={bar['price'] / 100:.2f}"
    r, y = post(member, f"/api/pos/{bar['id']}/payments/{p['id']}/confirm")
    assert y["status"] == "paid" and y["order"]["method"] == "link"
    r, err = post(member, f"/api/pos/{bar['id']}/orders/{x['order']['id']}/void", {"reason": "oops"})
    assert r.status_code == 400 and "payment app" in err["error"]                # nothing moves until they refund it
    r, ok = post(member, f"/api/pos/{bar['id']}/orders/{x['order']['id']}/void", {"reason": "oops", "by_hand": True})
    assert r.status_code == 200 and payments.get(p["id"])["status"] == "refunded"
    r, bad = post(member, f"/api/places/{bar['id']}", {"pay_link": "http://insecure.example"})
    assert r.status_code == 400


class FakeProvider:
    """Answers a provider's API like the real one would, and remembers what Nevet asked."""
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, method, url, headers=None, body=None, timeout=15):
        self.calls.append((method, url, headers or {}, body))
        for pattern, answer in self.answers:
            if re.search(pattern, url):
                return answer(body) if callable(answer) else answer
        return 404, {}


def test_payplus(member, guest, bar, monkeypatch):
    for k, v in {"PROVIDER": "payplus", "API_KEY": "k1", "SECRET_KEY": "s3cret", "PAGE_UID": "page-1", "SANDBOX": "1"}.items():
        monkeypatch.setenv(f"PAY_MAIN_{k}", v)
    amount = 3 * bar["price"]
    ipn = {"amount": amount / 100}
    fake = FakeProvider([
        (r"/PaymentPages/generateLink$", (200, {"results": {"status": "success", "code": 0},
                                               "data": {"page_request_uid": "PR-1", "payment_page_link": "https://payments.payplus.co.il/PR-1"}})),
        (r"/PaymentPages/ipn$", lambda body: (200, {"results": {"status": "success"}, "data": {
            "transaction_uid": "T-1", "status_code": "000", "amount": ipn["amount"], "currency": "ILS"}})),
        (r"/Transactions/RefundByTransactionUID$", (200, {"results": {"status": "success"}, "data": {"transaction": {"uid": "R-1"}}})),
    ])
    monkeypatch.setattr(payments, "_http", fake)
    r, d = post(member, f"/api/places/{bar['id']}", {"pay_account": "main"})
    assert r.status_code == 200, d
    state = member.get(f"/api/pos/{bar['id']}").get_json()
    assert any(o["account"] == "main" for o in state["pay"]["online"])
    assert "s3cret" not in json.dumps(state) and "k1" not in json.dumps(state)        # keys never reach the page
    r, x = order(member, bar, 3, method="online", account="main")
    p = x["order"]["payment"]
    method, url, headers, body = fake.calls[0]
    assert url == "https://restapidev.payplus.co.il/api/v1.0/PaymentPages/generateLink"
    assert headers == {"api-key": "k1", "secret-key": "s3cret"} and body["amount"] == amount / 100
    assert body["payment_page_uid"] == "page-1" and body["more_info"] == f"nevet-{p['id']}"
    assert p["link"] == "https://payments.payplus.co.il/PR-1"

    def callback(sig_key="s3cret", agent="PayPlus"):
        raw = json.dumps({"transaction": {"uid": "T-1", "payment_page_request_uid": "PR-1", "status_code": "000",
                                          "amount": amount / 100, "currency": "ILS"}}).encode()
        sig = base64.b64encode(hmac.new(sig_key.encode(), raw, hashlib.sha256).digest()).decode()
        return guest.post("/api/pay/webhook/main", data=raw, headers={"hash": sig, "User-Agent": agent}, content_type="application/json")

    assert callback(sig_key="wrong").status_code == 401
    assert callback(agent="curl").status_code == 401
    ipn["amount"] = 1.0                                                     # PayPlus says a different amount: not accepted
    assert callback().status_code == 200
    assert payments.get(p["id"])["status"] == "pending"
    ipn["amount"] = amount / 100
    assert callback().status_code == 200                                   # the same message again: tried again, now it adds up
    y = member.get(f"/api/pos/{bar['id']}/payments/{p['id']}").get_json()
    assert y["status"] == "paid" and payments.get(p["id"])["txn"] == "T-1"
    r, v = post(member, f"/api/pos/{bar['id']}/orders/{x['order']['id']}/void", {"reason": "customer changed their mind"})
    assert r.status_code == 200, v
    refund_call = [c for c in fake.calls if c[1].endswith("RefundByTransactionUID")][0]
    assert refund_call[3]["transaction_uid"] == "T-1" and refund_call[3]["amount"] == amount / 100
    assert payments.get(p["id"])["status"] == "refunded"
    post(member, f"/api/places/{bar['id']}", {"pay_account": ""})


def test_btcpay(member, guest, bar, monkeypatch):
    for k, v in {"PROVIDER": "btcpay", "URL": "https://btc.example", "STORE_ID": "S1", "API_KEY": "tok", "WEBHOOK_SECRET": "whs"}.items():
        monkeypatch.setenv(f"PAY_COIN_{k}", v)
    fake = FakeProvider([
        (r"/stores/S1/invoices$", (200, {"id": "INV-1", "checkoutLink": "https://btc.example/i/INV-1"})),
        (r"/invoices/INV-1/refund$", (200, {"id": "PP-1", "viewLink": "https://btc.example/pull-payments/PP-1"})),
        (r"/invoices/INV-1$", (200, {"id": "INV-1", "status": "Settled", "amount": f"{bar['price'] / 100:.2f}", "currency": "ILS"})),
    ])
    monkeypatch.setattr(payments, "_http", fake)
    post(member, f"/api/places/{bar['id']}", {"pay_account": "coin"})
    r, x = order(member, bar, 1, method="online", account="coin")
    p = x["order"]["payment"]
    assert p["link"] == "https://btc.example/i/INV-1" and fake.calls[0][2] == {"Authorization": "token tok"}
    assert fake.calls[0][3]["currency"] == "ILS" and fake.calls[0][3]["amount"] == f"{bar['price'] / 100:.2f}"
    raw = json.dumps({"deliveryId": "D-1", "type": "InvoiceSettled", "invoiceId": "INV-1", "storeId": "S1"}).encode()
    bad = guest.post("/api/pay/webhook/coin", data=raw, headers={"BTCPay-Sig": "sha256=00"}, content_type="application/json")
    assert bad.status_code == 401
    sig = "sha256=" + hmac.new(b"whs", raw, hashlib.sha256).hexdigest()
    assert guest.post("/api/pay/webhook/coin", data=raw, headers={"BTCPay-Sig": sig}, content_type="application/json").status_code == 200
    assert payments.get(p["id"])["status"] == "paid"
    r, v = post(member, f"/api/pos/{bar['id']}/orders/{x['order']['id']}/void", {"reason": "refund"})
    assert v["refunds"][0]["link"] == "https://btc.example/pull-payments/PP-1" and "<svg" in v["refunds"][0]["qr_svg"]
    post(member, f"/api/places/{bar['id']}", {"pay_account": ""})


def test_late_payment_is_kept_for_a_refund(member, bar, monkeypatch):
    monkeypatch.setenv("PAY_TEST", "1")
    r, x = order(member, bar, 1, method="online", account="test")
    p = x["order"]["payment"]
    post(member, f"/api/pos/{bar['id']}/payments/{p['id']}/cancel")
    post(member, f"/api/pos/{bar['id']}/orders", {"id": x["order"]["id"], "action": "pay", "method": "card",
                                                  "label": "x", "lines": [{"item_id": bar["beer"], "qty": 1}]})
    raw, headers = payments.test_message(payments.get(p["id"]))
    payments.webhook("test", headers, raw)                                  # the customer paid anyway, later
    assert payments.get(p["id"])["status"] == "late"
    rep = member.get(f"/api/pos/{bar['id']}/report").get_json()
    assert any(l["id"] == p["id"] for l in rep["late_payments"])
    r, y = post(member, f"/api/pos/{bar['id']}/payments/{p['id']}/refund")
    assert y["status"] == "refunded"
    assert member.get(f"/api/pos/{bar['id']}/orders/{x['order']['id']}").get_json()["method"] == "card"   # still paid by card, once


def test_wallets(member, app, bar):
    noa = SEED["ids"]["Noa"]
    url = f"/api/pos/{bar['id']}"
    start = payments.balance(noa)
    if start:                                                                # (left over from another test)
        post(member, url + "/wallet/cashout", {"customer_id": noa})
    r, t = post(member, url + "/wallet/topup", {"customer_id": noa, "amount": "100", "method": "cash", "given": "100"})
    assert r.status_code == 200 and t["balance_cents"] == 10000, t
    r, x = order(member, bar, 2, method="wallet", customer_id=noa)
    assert x["order"]["status"] == "paid" and x["order"]["method"] == "wallet"
    spent = x["order"]["total_cents"]                                       # (the member discount, if any, applies)
    assert payments.balance(noa) == 10000 - spent
    r, err = order(member, bar, 30, method="wallet", customer_id=noa)
    assert r.status_code == 400 and "wallet" in err["error"]
    r, err = order(member, bar, 1, method="wallet")
    assert r.status_code == 400                                            # whose wallet?
    post(member, f"{url}/orders/{x['order']['id']}/void", {"reason": "spilled"})
    assert payments.balance(noa) == 10000                                   # back in the wallet
    rep = member.get(url + "/report").get_json()
    assert rep["topups_cents"] >= 10000 and rep["by_item"] and all(i["name"] != "Wallet top-up" for i in rep["by_item"])
    shift = member.get(url + "/report?shift=1").get_json()["cash_cents"]
    r, c = post(member, url + "/wallet/cashout", {"customer_id": noa})
    assert c["balance_cents"] == 0 and c["order"]["total_cents"] == -10000
    assert member.get(url + "/report?shift=1").get_json()["cash_cents"] == shift - 10000     # the drawer gave it back
    r, err = post(member, url + "/wallet/cashout", {"customer_id": noa})
    assert r.status_code == 400
    noa_client = _client(app, noa)
    assert "Cashed out" in noa_client.get("/wallet").get_data(as_text=True)
    assert member.get("/wallet").status_code == 200
    assert member.get(url + f"/wallet/{noa}").get_json()["balance_cents"] == 0


def test_only_the_crew_change_how_a_place_is_paid(member, app):
    c = member
    r, f = post(c, f"/api/events/{SEED['event']}/map/features", {"kind": "point", "category": "food", "name": "Crêpes",
                                                                  "geometry": {"type": "Point", "coordinates": [34.951, 31.611]}})
    post(c, f"/api/places/{f['id']}/crew", {"join": True})
    yoav = _client(app, SEED["ids"]["Yoav"])
    r, err = post(yoav, f"/api/places/{f['id']}", {"pay_link": "https://pay.example.org/x"})
    assert r.status_code == 403
    r, ok = post(yoav, f"/api/places/{f['id']}", {"hours": "10:00-14:00"})
    assert r.status_code == 200                                            # (anyone can still fill in the hours)
    r, ok = post(c, f"/api/places/{f['id']}", {"pay_account": "nosuch"})
    assert r.status_code == 400
