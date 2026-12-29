"""Venue plans (venue_plan.py): rooms drawn in metres, checked on the way in; who may draw, who may sit; seats given out,
chosen and lost; saving over somebody else's change; and the drawing screen itself in a real browser."""
import os
from datetime import date, timedelta

import pytest

import events
import venue_plan as V
from conftest import SEED, PASSWORD, _client

H = {"X-CSRF-Token": "test-token"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


@pytest.fixture
def ev():
    """A party of Michael's: Dana comes with two guests, Yoav alone, Noa can't."""
    ids = SEED["ids"]
    eid = events.create({"title": "New Year's party", "kind": "party", "starts_at": (date.today() + timedelta(days=2)).isoformat() + "T21:00", "ends_at": None, "place": None,
                         "description": None, "capacity": None, "farm_act": "party"}, ids["Michael"])
    events.set_rsvp(eid, ids["Dana"], "going", 2)
    events.set_rsvp(eid, ids["Yoav"], "going")
    events.set_rsvp(eid, ids["Noa"], "no")
    yield eid
    events.delete(eid)


def make(c, eid, **body):
    d = c.post(f"/api/events/{eid}/plans", json={"template": "party", **body}, headers=H).get_json()
    return d["created"], next(p for p in d["plans"] if p["id"] == d["created"])


def test_every_template_is_a_good_plan():
    for t in V.TEMPLATES:
        d = V.template(t)
        assert V.clean(d) == d and all(0 <= i["x"] <= d["room"]["w"] and 0 <= i["y"] <= d["room"]["h"] for i in d["items"])
        assert t == "empty" or any(i["t"] == "entrance" for i in d["items"])


def test_plans_are_checked():
    ok = {"room": {"w": 10, "h": 8}, "items": [{"id": "i1", "t": "round", "x": 99, "y": -3, "w": 1.5, "h": 1.5, "r": 725, "n": 999,
                                               "label": " <b>1</b>  x ", "c": "red;}", "junk": 1}]}
    it = V.clean(ok)["items"][0]
    assert it == {"id": "i1", "t": "round", "x": 10, "y": 0, "w": 1.5, "h": 1.5, "r": 5, "n": 40, "label": "<b>1</b> x"}
    for bad in (None, {}, {"room": {"w": 10, "h": 8}, "items": [{"id": "i1", "t": "dragon"}]}, {"room": {"w": "x", "h": 1}, "items": []},
                {"room": {"w": float("nan"), "h": 1}, "items": []}, dict(ok, items=ok["items"] * 2), dict(ok, items=ok["items"] * 700)):
        with pytest.raises(ValueError):
            V.clean(bad)


def test_only_the_organizer_draws(admin, member, guest, ev):
    assert member.post(f"/api/events/{ev}/plans", json={"template": "party"}, headers=H).status_code == 403
    pid, p = make(admin, ev, name="Upstairs")
    assert p["name"] == "Upstairs" and len(p["doc"]["items"]) > 10
    assert member.get(f"/events/{ev}/plan").status_code == 200 and "Draw the venue" not in member.get(f"/events/{ev}").get_data(as_text=True)
    assert member.post(f"/api/plans/{pid}", json={"version": 1, "doc": p["doc"]}, headers=H).status_code == 403
    assert member.post(f"/api/plans/{pid}/delete", json={}, headers=H).status_code == 403
    assert guest.get(f"/events/{ev}/plan").status_code != 200 and guest.get(f"/api/events/{ev}/plans").status_code != 200
    r = admin.post(f"/api/plans/{pid}", json={"version": 1, "doc": dict(p["doc"], items=p["doc"]["items"][:3])}, headers=H)
    assert r.get_json()["version"] == 2
    r = admin.post(f"/api/plans/{pid}", json={"version": 1, "doc": p["doc"]}, headers=H)            # an old copy doesn't win
    assert r.status_code == 409 and len(r.get_json()["plans"][0]["doc"]["items"]) == 3
    copy, q = make(admin, ev, copy=pid, name="")
    assert q["name"] == "Upstairs" and len(q["doc"]["items"]) == 3
    assert len(admin.post(f"/api/plans/{copy}/delete", json={}, headers=H).get_json()["plans"]) == 1


def test_seating(admin, member, app, ev):
    ids = SEED["ids"]
    pid, p = make(admin, ev)
    table = next(i["id"] for i in p["doc"]["items"] if i["t"] == "round")
    seat = lambda c, **b: c.post(f"/api/plans/{pid}/seat", json=b, headers=H)
    assert seat(member, item=table, n=1, hero=ids["Dana"]).status_code == 403                     # not hers to give
    assert seat(member, item=table, n=1, me=True).status_code == 400                              # and not open to choose
    d = seat(admin, item=table, n=1, name="Grandma  Rosa").get_json()
    assert d["plans"][0]["seats"] == [{"item": table, "n": 1, "hero": None, "name": "Grandma Rosa"}]
    assert seat(admin, item=table, n=7, name="x").status_code == 400 and seat(admin, item="nope", n=1, name="x").status_code == 400
    admin.post(f"/api/plans/{pid}", json={"version": 1, "doc": dict(p["doc"], open=True)}, headers=H)
    assert seat(member, item=table, n=1, me=True).status_code == 400                              # taken
    assert seat(member, item=table, n=2, me=True).status_code == 200
    assert seat(member, item=table, n=3, me=True).status_code == 200                              # she moves: one seat each
    assert [s["n"] for s in V.plans(ev)[0]["seats"]] == [1, 3]
    assert "Your seat" in member.get(f"/events/{ev}").get_data(as_text=True)
    d = seat(admin, auto=True).get_json()                                                         # Yoav, and Dana's two guests
    assert d["seated"] == 3 and d["left"] == 0 and d["coming"]["waiting"] == []
    names = [s["name"] for s in d["plans"][0]["seats"]]
    assert {"Dana", "Dana +1", "Dana +2", "Yoav", "Grandma Rosa"} == set(names)
    assert ", Table 1, seat 3" in events.people_csv(events.get(ev))
    seat(member, leave=True)
    assert ids["Dana"] not in V.seats_of(ev)
    items = [dict(i, n=1) if i["id"] == table else i for i in p["doc"]["items"]]                  # fewer seats: they're given up
    admin.post(f"/api/plans/{pid}", json={"version": 2, "doc": dict(p["doc"], items=items)}, headers=H)
    assert [s["n"] for s in V.plans(ev)[0]["seats"] if s["item"] == table] == [1]
    assert events.export(events.get(ev))["venue_plans"][0]["seating"]


def test_company_sits_together(ev):
    pid = V.create(ev, "Small", "empty")
    V.save(pid, 1, {"room": {"w": 9, "h": 9}, "items": [{"id": "a", "t": "round", "x": 2, "y": 2, "w": 1, "h": 1, "n": 2},
                                                       {"id": "b", "t": "round", "x": 5, "y": 5, "w": 1, "h": 1, "n": 3}]})
    assert V.seat_everyone(pid) == (4, 0)
    by = {s["name"]: s["item"] for s in V.plans(ev)[0]["seats"]}
    assert by["Dana"] == by["Dana +1"] == by["Dana +2"] == "b" and by["Yoav"] == "a"


def test_the_picture_underneath(admin, member, ev):
    pid, _p = make(admin, ev, template="empty")
    url = f"/api/plans/{pid}/image"
    assert member.get(url).status_code == 404
    assert admin.post(url, data=b"<svg onload=alert(1)>", headers=H).status_code == 400
    assert member.post(url, data=PNG, headers=H).status_code == 403
    assert admin.post(url, data=PNG, headers=H).get_json()["plans"][0]["image"] is True
    r = member.get(url)
    assert r.data == PNG and r.mimetype == "image/png" and r.headers["X-Content-Type-Options"] == "nosniff"
    assert admin.post(url, data=b"", headers=H).get_json()["plans"][0]["image"] is False


def test_drawing_with_a_finger_and_a_mouse(app, ev):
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
            page.goto(base + "/login")
            page.fill("input[name=name]", "Michael") if page.locator("input[name=name]").is_visible() else \
                page.locator(".picker-hero[data-name='Michael']").first.click()
            page.fill("input[name=password]", PASSWORD)
            page.locator("button[type=submit]").first.click()
            page.wait_for_load_state()
            page.goto(f"{base}/events/{ev}/plan")
            page.click("[data-temp=empty]")
            page.click("[data-add=round]")
            assert page.evaluate("NevetPlan.doc().items.map(i => [i.t, i.label, i.n])") == [["round", "1", 6]]
            spot = """(id) => { const i = NevetPlan.doc().items.find(q => q.id === id), v = NevetPlan.view(), r = document.getElementById('vp-svg').getBoundingClientRect();
                       return [r.left + (i.x - v.x) / v.w * r.width, r.top + (i.y - v.y) / v.h * r.height, r.width / v.w]; }"""
            x, y, m = page.evaluate(spot, "i1")
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x - 3 * m, y - 2 * m, steps=5)                                    # three metres left, two up
            page.mouse.up()
            assert page.evaluate("[NevetPlan.doc().items[0].x, NevetPlan.doc().items[0].y]") == [2, 2]
            page.click("[data-do=repeat]")
            page.click("[data-menu=repeat]")                                                  # 3 across, 2 down
            assert page.evaluate("NevetPlan.doc().items.map(i => i.label)") == ["1", "2", "3", "4", "5", "6"]
            page.click("[data-u=undo]")
            assert page.evaluate("NevetPlan.doc().items.length") == 1
            page.click("[data-u=redo]")
            page.click("[data-seat='2']")
            page.click("#vp-dialog [data-name='Dana +1']")
            page.wait_for_function("NevetPlan.data().plans[0].seats.length === 1")
            page.click("#vp-edit")                                                            # Done
            page.wait_for_function("NevetPlan.data().plans[0].version >= 2")
            assert len(V.plans(ev)[0]["doc"]["items"]) == 6 and V.plans(ev)[0]["seats"][0]["name"] == "Dana +1"
            assert page.evaluate("new Promise(ok => NevetPlan.picture(ok))").startswith("data:image/png")
            page.mouse.move(x, y)                                                             # looking: a drag moves the view, not the tables
            page.mouse.down()
            page.mouse.move(x + 40, y + 40, steps=3)
            page.mouse.up()
            assert page.evaluate("NevetPlan.doc().items[0].x") == 2 and not errors, errors
            b.close()
    finally:
        srv.shutdown()
