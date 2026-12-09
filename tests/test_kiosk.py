"""Self-service (kiosk.py): a device the crew hand over to customers, who pick and pay by QR code on their own phone.
The device is signed out of the crew member's account and reaches nothing but this place's kiosk."""
from urllib.parse import urlparse

import pytest

from conftest import SEED, _client, nevet_app

H = {"X-CSRF-Token": "test-token"}


def post(client, url, body=None):
    r = client.post(url, json=body or {}, headers=H)
    return r, r.get_json(silent=True)


@pytest.fixture(scope="module")
def app_module():
    nevet_app.app.config["TESTING"] = True
    return nevet_app.app


@pytest.fixture(scope="module")
def stand(app_module):
    """A farm stand with a short menu, Dana on its crew."""
    import pos
    c = _client(app_module, SEED["ids"]["Dana"])
    r = c.post("/pos", data={"name": "Honesty stand", "preset": "farm", "where": "", "_csrf": "test-token"})
    fid = int(r.headers["Location"].split("/pos/")[1].split("?")[0])
    items = {i["item"]: i for i in nevet_app.places.items(fid)}
    nevet_app.places.save_item(fid, {"qty": 5}, SEED["ids"]["Dana"], items["Eggs (dozen)"]["id"])
    assert pos.terminals(fid)
    return {"fid": fid, "items": {k: v["id"] for k, v in items.items()}}


def kiosk_device(app, fid, who="Dana"):
    """A device a crew member turned into the kiosk (the start form signs it out of their account)."""
    c = _client(app, SEED["ids"][who])
    r = c.post(f"/kiosk/{fid}", data={"_csrf": "test-token"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/kiosk/{fid}"), r.headers
    with c.session_transaction() as s:
        assert "user_id" not in s and s["kiosk"]["fid"] == fid
        s["_csrf"] = "test-token"
    return c


def customer_pays(guest, link, do="pay", expect=302):
    u = urlparse(link)
    r = guest.post(f"{u.path}?{u.query}", data={"do": do, "_csrf": "test-token"})
    assert r.status_code == expect, r.status_code


def test_setup_needs_a_way_to_pay(member, stand, monkeypatch):
    monkeypatch.delenv("PAY_TEST", raising=False)
    page = member.get(f"/kiosk/{stand['fid']}").get_data(as_text=True)
    assert "No way to pay by QR code yet" in page and "PAY_TEST=1" in page
    r = member.post(f"/kiosk/{stand['fid']}", data={"_csrf": "test-token"})
    assert r.status_code == 302
    with member.session_transaction() as s:
        assert s.get("user_id") and not s.get("kiosk")                      # still signed in: nothing changed
    monkeypatch.setenv("PAY_TEST", "1")
    page = member.get(f"/kiosk/{stand['fid']}").get_data(as_text=True)
    assert "test payments" in page and "Start self-service on this device" in page and "App pinning" in page
    page = member.get(f"/kiosk/{stand['fid']}?try=1").get_data(as_text=True)
    assert "NEVET_KIOSK" in page and "Trying it out" in page


def test_the_kiosk_reaches_nothing_else(app_module, stand, monkeypatch):
    monkeypatch.setenv("PAY_TEST", "1")
    k = kiosk_device(app_module, stand["fid"])
    page = k.get(f"/kiosk/{stand['fid']}")
    assert page.status_code == 200 and "NEVET_KIOSK" in page.get_data(as_text=True)
    for url in ("/", "/map", f"/pos/{stand['fid']}", "/pos", "/login", "/account"):
        r = k.get(url)
        assert r.status_code == 302 and r.headers["Location"].endswith(f"/kiosk/{stand['fid']}"), (url, r.headers)
    assert k.get(f"/api/pos/{stand['fid']}").status_code == 403
    assert k.get("/api/places.json").status_code == 403
    st = k.get(f"/api/kiosk/{stand['fid']}").get_json()
    assert st["ready"] and st["test"] and st["place"]["name"] == "Honesty stand"
    assert all(set(i) <= {"id", "item", "price_cents", "section", "unit", "out", "few"} for i in st["items"])   # no stock or sales
    other = _client(app_module, SEED["ids"]["Dana"])
    r = other.post("/pos", data={"name": "Another stand", "preset": "farm", "where": "", "_csrf": "test-token"})
    fid2 = int(r.headers["Location"].split("/pos/")[1].split("?")[0])
    assert k.get(f"/api/kiosk/{fid2}").status_code == 403                    # only its own place
    assert k.get(f"/kiosk/{fid2}").headers["Location"].endswith(f"/kiosk/{stand['fid']}")


def test_a_customer_picks_scans_and_pays(app_module, guest, stand, monkeypatch):
    import places
    import pos
    monkeypatch.setenv("PAY_TEST", "1")
    fid, eggs = stand["fid"], stand["items"]["Eggs (dozen)"]
    k = kiosk_device(app_module, fid)
    r, x = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-1", "lines": [{"item_id": eggs, "qty": 2}]})
    assert r.status_code == 200, x
    p = x["payment"]
    assert p["status"] == "pending" and "<svg" in p["qr_svg"] and "/pay/test/" in p["link"]
    assert places.get_item(eggs)["qty"] == 3                                  # held while they pay
    r, again = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-1", "lines": [{"item_id": eggs, "qty": 2}]})
    assert again["payment"]["id"] == p["id"]                                  # a double tap is the same order
    assert k.get(f"/api/kiosk/{fid}/payments/{p['id']}").get_json()["status"] == "pending"
    customer_pays(guest, p["link"])                                           # on their own phone
    done = k.get(f"/api/kiosk/{fid}/payments/{p['id']}").get_json()
    assert done["status"] == "paid" and done["order"]["number"] and done["order"]["lines"] == [{"name": "Eggs (dozen)", "qty": 2}], done
    o = pos.get_order(fid, x["order"]["id"])
    assert o["status"] == "paid" and o["terminal_name"] == "Self-service" and o["seller_name"] == "Dana"
    assert "Dana" not in k.get(f"/api/kiosk/{fid}/payments/{p['id']}").get_data(as_text=True)   # no names on the screen
    # a crew member's own register payments aren't the kiosk's business
    crew = _client(app_module, SEED["ids"]["Dana"])
    r, y = post(crew, f"/api/pos/{fid}/orders", {"action": "pay", "method": "online", "account": "test",
                                                   "lines": [{"item_id": eggs, "qty": 1}]})
    assert k.get(f"/api/kiosk/{fid}/payments/{y['order']['payment']['id']}").status_code == 404
    post(crew, f"/api/pos/{fid}/payments/{y['order']['payment']['id']}/cancel")
    post(crew, f"/api/pos/{fid}/orders/{y['order']['id']}/void", {"reason": "test"})


def test_cancelled_or_abandoned_orders_put_the_stock_back(app_module, guest, stand, monkeypatch):
    import places
    import pos
    monkeypatch.setenv("PAY_TEST", "1")
    fid, eggs = stand["fid"], stand["items"]["Eggs (dozen)"]
    before = places.get_item(eggs)["qty"]
    k = kiosk_device(app_module, fid)
    r, a = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-2", "lines": [{"item_id": eggs, "qty": 1}]})
    assert places.get_item(eggs)["qty"] == before - 1
    r, c = post(k, f"/api/kiosk/{fid}/payments/{a['payment']['id']}/cancel")
    assert c["ok"] and c["dropped"] and c["payment"]["status"] == "cancelled"
    assert places.get_item(eggs)["qty"] == before and pos.get_order(fid, a["order"]["id"])["status"] == "void"
    # walked away: the next customer's order drops it
    r, b = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-3", "lines": [{"item_id": eggs, "qty": 1}]})
    r, d = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-4", "lines": [{"item_id": eggs, "qty": 1}]})
    assert pos.get_order(fid, b["order"]["id"])["status"] == "void" and places.get_item(eggs)["qty"] == before - 1
    customer_pays(guest, b["payment"]["link"], expect=200)                   # its QR code no longer takes money
    import payments
    assert payments.get(b["payment"]["id"])["status"] == "cancelled"
    r, _ = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-5", "lines": [{"item_id": eggs, "qty": 50}]})
    assert r.status_code == 400                                               # not more than there is
    r, _ = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-6", "lines": []})
    assert r.status_code == 400
    post(k, f"/api/kiosk/{fid}/payments/{d['payment']['id']}/cancel")


def test_closed_and_leaving_self_service(app_module, stand, monkeypatch):
    monkeypatch.setenv("PAY_TEST", "1")
    fid, eggs = stand["fid"], stand["items"]["Eggs (dozen)"]
    crew = _client(app_module, SEED["ids"]["Dana"])
    k = kiosk_device(app_module, fid)
    post(crew, f"/api/places/{fid}/status", {"status": "closed"})
    assert k.get(f"/api/kiosk/{fid}").get_json()["place"]["open"] is False
    r, x = post(k, f"/api/kiosk/{fid}/orders", {"client_ref": "k-7", "lines": [{"item_id": eggs, "qty": 1}]})
    assert r.status_code == 400 and "closed" in x["error"]
    post(crew, f"/api/places/{fid}/status", {"status": "open"})
    r = k.post("/kiosk/exit", data={"_csrf": "test-token"})                   # the crew take it back: sign in again
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert k.get(f"/api/kiosk/{fid}").status_code == 401
    # the kiosk ends by itself when whoever started it can't run the register any more
    k2 = kiosk_device(app_module, fid)
    yoav = SEED["ids"]["Yoav"]
    post(crew, f"/api/places/{fid}/crew", {"join": True, "grower_id": yoav})
    post(crew, f"/api/places/{fid}/crew", {"join": False})                   # Dana leaves the crew
    assert k2.get(f"/api/kiosk/{fid}").status_code == 401
    with k2.session_transaction() as s:
        assert not s.get("kiosk")
