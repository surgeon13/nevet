"""An event's menu (event_menu.py): what's checked, who may write and read it, typing a whole list, and the registers it's
sold at: the same things, prices and "sold out" in both."""
import os
from datetime import date, timedelta

import pytest

import event_menu as M
import events
import places
import pos
from conftest import SEED, PASSWORD, _client

H = {"X-CSRF-Token": "test-token"}


@pytest.fixture
def ev():
    eid = events.create({"title": "New Year's party", "kind": "party", "starts_at": (date.today() + timedelta(days=2)).isoformat() + "T21:00",
                         "ends_at": None, "place": None, "description": None, "capacity": None, "farm_act": "party"}, SEED["ids"]["Michael"])
    yield eid
    events.delete(eid)


def post(c, eid, **body):
    return c.post(f"/api/events/{eid}/menu", json=body, headers=H)


def thing(d, name):
    return next(i for s in d["doc"]["sections"] for i in s["items"] if i["name"] == name)


def reg(fid):
    return {i["item"]: i for i in places.items(fid)}


def test_menus_are_checked():
    ok = {"sections": [{"id": "s1", "name": " Food ", "items": [{"id": "m1", "name": "Soup", "price": 2500, "tags": ["vegan", "poison"], "junk": 1}]}]}
    assert M.clean(ok)["sections"][0] == {"id": "s1", "name": "Food", "place": None, "items": [
        {"id": "m1", "name": "Soup", "about": "", "price": 2500, "tags": ["vegan"], "out": False, "reg": None}]}
    for bad in (None, {}, {"sections": [{"id": "s1", "name": "", "items": []}]}, {"sections": ok["sections"] * 2},
                {"sections": [{"id": "s1", "name": "x", "items": [{"id": "m1", "name": "y", "price": -5}]}]},
                {"sections": [{"id": "s1", "name": "x", "items": [{"id": "m1", "name": "y", "price": True}]}]}):
        with pytest.raises(ValueError):
            M.clean(bad)


def test_a_typed_list():
    doc = {"sections": []}
    assert M.paste(doc, "Drinks:\n- Beer 20\nMulled wine, with orange - ₪25\nWater\n7 Up 12,50\n# Sweets\nHoney cake … 15₪\n\ndrinks:\nTea 0") == 6
    drinks, sweets = doc["sections"]
    assert [(i["name"], i["about"], i["price"]) for i in drinks["items"]] == [
        ("Beer", "", 2000), ("Mulled wine", "with orange", 2500), ("Water", "", None), ("7 Up", "", 1250), ("Tea", "", 0)]
    assert [(i["name"], i["price"]) for i in sweets["items"]] == [("Honey cake", 1500)]
    M.clean(doc)


def test_who_writes_and_who_reads(app, admin, member, guest, ev):
    assert post(member, ev, version=0, paste="Beer 20").status_code == 403
    assert post(admin, ev, version=0, paste="Beer 20").get_json()["added"] == 1
    assert post(admin, ev, version=0, paste="Wine 30").status_code == 409                              # an old page doesn't win
    assert "See the menu" in member.get(f"/events/{ev}").get_data(as_text=True)
    d = member.get(f"/api/events/{ev}/menu").get_json()
    assert not d["manage"] and thing(d, "Beer")["price"] == 2000 and "points" not in d and "reg" not in thing(d, "Beer")
    out = app.test_client()
    for c in (guest, out):                                                                            # not opened to everyone yet
        assert c.get(f"/events/{ev}/menu").status_code == 302 and c.get(f"/api/events/{ev}/menu").status_code == 401
    d = admin.get(f"/api/events/{ev}/menu").get_json()
    post(admin, ev, version=d["version"], doc=dict(d["doc"], public=True))
    for c in (guest, out):
        assert "Beer" in c.get(f"/events/{ev}/menu").get_data(as_text=True)
        assert post(c, ev, version=2, paste="Hack 1").status_code in (400, 401, 403)
    assert member.get(f"/events/{ev}/menu/cards").status_code == 200 and out.get(f"/events/{ev}/menu/cards").status_code == 302
    assert member.get("/events/99999/menu").status_code == 404


def test_the_menu_and_the_register_are_one(admin, member, ev):
    d = post(admin, ev, version=0, paste="Drinks:\nBeer 20\nWine 30\nWater").get_json()
    bar = post(admin, ev, register="Main bar").get_json()["register"]
    doc = d["doc"]
    drinks = next(s for s in doc["sections"] if s["name"] == "Drinks")
    drinks["place"] = bar
    d = post(admin, ev, version=1, doc=doc).get_json()
    assert {k: (v["price_cents"], v["section"]) for k, v in reg(bar).items()} == {"Beer": (2000, "Drinks"), "Wine": (3000, "Drinks")}      # (water has no price)
    # changed on the menu: the register follows
    beer = thing(d, "Beer")
    beer.update(name="Pale ale", price=2200)
    d = post(admin, ev, version=2, doc=d["doc"], push=[beer["id"]]).get_json()
    assert reg(bar)["Pale ale"]["price_cents"] == 2200 and "Beer" not in reg(bar)
    # changed on the register: the menu follows, and saving something else on an old page doesn't undo it
    places.save_item(bar, {"price_cents": 3500, "qty": 1}, 1, reg(bar)["Wine"]["id"])
    d = post(admin, ev, version=3, doc=dict(d["doc"], note="Hello")).get_json()
    assert thing(d, "Wine")["price"] == 3500 and not thing(d, "Wine")["out"] and reg(bar)["Wine"]["qty"] == 1
    places.tap(reg(bar)["Wine"]["id"], 1, 1)                                                          # the last bottle
    d = admin.get(f"/api/events/{ev}/menu").get_json()
    assert thing(d, "Wine")["out"] and M.numbers(ev)["out"] == 1
    thing(d, "Wine")["out"] = False                                                                   # there's more after all
    d = post(admin, ev, version=4, doc=d["doc"], push=[thing(d, "Wine")["id"]]).get_json()
    assert reg(bar)["Wine"]["qty"] is None and not thing(d, "Wine")["out"]
    thing(d, "Wine")["out"] = True
    d = post(admin, ev, version=5, doc=d["doc"], push=[thing(d, "Wine")["id"]]).get_json()
    assert reg(bar)["Wine"]["out"] and thing(d, "Wine")["out"]
    # sold somewhere else: it moves there
    stall = pos.new_till("Food stall", "", ev, SEED["ids"]["Michael"])
    next(s for s in d["doc"]["sections"] if s["name"] == "Drinks")["place"] = stall
    d = post(admin, ev, version=6, doc=d["doc"]).get_json()
    assert not reg(bar) and set(reg(stall)) == {"Pale ale", "Wine"} and reg(stall)["Wine"]["out"]
    # removed from both, or taken off the register only
    s = next(s for s in d["doc"]["sections"] if s["name"] == "Drinks")
    wine = thing(d, "Wine")
    s["items"].remove(wine)
    d = post(admin, ev, version=7, doc=d["doc"], drop=[wine["reg"]]).get_json()
    assert set(reg(stall)) == {"Pale ale"}
    places.delete_item(reg(stall)["Pale ale"]["id"], 1)
    d = admin.get(f"/api/events/{ev}/menu").get_json()
    assert thing(d, "Pale ale")["out"]
    assert post(admin, ev, version=8, doc=d["doc"]).status_code == 200 and not reg(stall)
    assert events.export(events.get(ev))["menu"][0]["items"][0]["name"] == "Pale ale"


def test_bringing_a_registers_things_and_copying(admin, ev):
    ids = SEED["ids"]
    bar = pos.new_till("Bar", "", ev, ids["Michael"])
    places.save_item(bar, {"item": "Juice", "price_cents": 1200, "section": "Drinks"}, 1)
    places.save_item(bar, {"item": "Cups"}, 1)
    d = post(admin, ev, version=0, bring=bar).get_json()
    assert d["added"] == 1 and thing(d, "Juice")["reg"] == reg(bar)["Juice"]["id"]
    assert post(admin, ev, version=1, bring=bar).status_code == 400                                   # all there already
    other = events.create({"title": "Next one", "kind": "party", "starts_at": (date.today() + timedelta(days=9)).isoformat() + "T21:00", "ends_at": None,
                           "place": None, "description": None, "capacity": None, "farm_act": "party"}, ids["Michael"])
    d = post(admin, other, version=0, copy=ev).get_json()
    assert thing(d, "Juice")["price"] == 1200 and thing(d, "Juice")["reg"] is None
    events.delete(other)


def test_only_a_registers_crew_changes_it(app, admin, ev):
    ids = SEED["ids"]
    mine = events.create({"title": "Dana's dinner", "kind": "party", "starts_at": (date.today() + timedelta(days=3)).isoformat() + "T19:00", "ends_at": None,
                          "place": None, "description": None, "capacity": None, "farm_act": "party"}, ids["Dana"])
    bar = pos.new_till("Michael's bar", "", mine, ids["Michael"])
    dana = _client(app, ids["Dana"])
    d = post(dana, mine, version=0, paste="Soup 10").get_json()
    d["doc"]["sections"][0]["place"] = bar
    r = post(dana, mine, version=1, doc=d["doc"])
    assert r.status_code == 400 and "crew" in r.get_json()["error"] and not reg(bar)
    elsewhere = pos.new_till("Another event's bar", "", ev, ids["Dana"])                               # not at this event: not linked
    d["doc"]["sections"][0]["place"] = elsewhere
    assert post(dana, mine, version=1, doc=d["doc"]).get_json()["doc"]["sections"][0]["place"] is None and not reg(elsewhere)
    events.delete(mine)


def test_writing_it_on_a_phone(app, ev):
    pw = pytest.importorskip("playwright.sync_api") if not os.environ.get("CI") else __import__("playwright.sync_api", fromlist=["x"])
    import threading
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 390, "height": 844})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda x: x.accept())
            page.goto(base + "/login")
            page.fill("input[name=name]", "Michael") if page.locator("input[name=name]").is_visible() else \
                page.locator(".picker-hero[data-name='Michael']").first.click()
            page.fill("input[name=password]", PASSWORD)
            page.locator("button[type=submit]").first.click()
            page.wait_for_load_state()
            page.goto(f"{base}/events/{ev}/menu")
            page.click("text=+ Add to Drinks")
            page.fill("#em-name", "Mulled <wine>")
            page.fill("#em-price", "25,50")
            page.click("[data-tag=alcohol]")
            page.press("#em-price", "Enter")
            page.wait_for_selector("text=Another one?")
            page.click("[data-do=close]")
            page.locator(".em-sec", has_text="Drinks").locator("[data-section]").click()              # sold at a new register
            page.select_option("#em-place", "new")
            page.fill("#em-regname", "Main bar")
            page.click("[data-save=section]")
            page.wait_for_selector(".em-sec a:has-text('Main bar')")
            bar = next(p for p in M.points(ev) if p["name"] == "Main bar")
            assert [(i["item"], i["price_cents"]) for i in bar["items"]] == [("Mulled <wine>", 2550)]
            page.click("[data-item]")
            page.check("#em-out")
            page.click("[data-save=item]")
            page.wait_for_selector(".em-it.out")
            assert places.items(bar["id"])[0]["out"]
            page.click("#em-edit")
            assert page.locator(".em-sec").count() == 1 and "25.50" in page.inner_text("#em-body")
            page.click("#em-edit")
            page.click("[data-item]")
            page.click("[data-do=remove]")
            page.wait_for_function("!document.querySelector('[data-item]')")
            assert not places.items(bar["id"]) and not errors, errors
            b.close()
    finally:
        srv.shutdown()
