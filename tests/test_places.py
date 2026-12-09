"""Places on the map (places.py) and the register (pos.py): venues that host events, points of sale and service with
their status, crew, stock and register, supplies moving between places, the control room and the shared feed."""
import pytest

from conftest import SEED, _client, nevet_app

H = {"X-CSRF-Token": "test-token"}


def post(client, url, body=None):
    r = client.post(url, json=body or {}, headers=H)
    return r, r.get_json(silent=True)


def point(client, category, name, lng, lat, event=SEED["event"]):
    url = f"/api/events/{event}/map/features" if event else "/api/map/features"
    r, f = post(client, url, {"kind": "point", "category": category, "name": name,
                              "geometry": {"type": "Point", "coordinates": [lng, lat]}})
    assert r.status_code == 201, f
    return f


@pytest.fixture(scope="module")
def spots(app_module):
    """A festival: a bar and a storage point on the event's map, a venue on the garden map."""
    c = _client(app_module, SEED["ids"]["Dana"])
    bar = point(c, "bar", "Main bar", 34.9001, 31.6001)
    store = point(c, "store", "Storage", 34.9003, 31.6002)
    r, venue = post(c, "/api/map/features", {"kind": "area", "category": "venue", "name": "The big lawn", "geometry": {
        "type": "Polygon", "coordinates": [[[34.9, 31.6], [34.9004, 31.6], [34.9004, 31.6004], [34.9, 31.6]]]}})
    assert r.status_code == 201, venue
    return {"bar": bar["id"], "store": store["id"], "venue": venue["id"], "bar_feature": bar}


@pytest.fixture(scope="module")
def app_module():
    nevet_app.app.config["TESTING"] = True
    return nevet_app.app


def test_places_have_sensible_defaults(spots):
    assert spots["bar_feature"]["properties"]["place"]["pos"] is True          # a bar is a point of sale by its type
    assert spots["bar_feature"]["properties"]["place"]["hosts_events"] is False


def test_status_items_and_the_till(member, admin, spots):
    bar = spots["bar"]
    r, d = post(member, f"/api/places/{bar}/status", {"status": "open"})
    assert r.status_code == 200 and d["status"] == "open" and d["status_label"] == "Open"
    r, d = post(member, f"/api/places/{bar}/preset", {"preset": "bar"})
    assert r.status_code == 200 and len(d["items"]) >= 6, d
    beer = next(i for i in d["items"] if i["item"] == "Beer")
    r, d = post(member, f"/api/places/{bar}/items/{beer['id']}", {"qty": "20", "low": "5", "unit": "cans"})
    assert r.status_code == 200
    r, d = post(member, f"/api/places/{bar}", {"member_discount": "10", "hours": "18:00-02:00"})
    assert d["member_discount"] == 10 and d["hours"] == "18:00-02:00"

    assert member.get(f"/pos/{bar}").status_code == 200
    state = member.get(f"/api/pos/{bar}").get_json()
    assert state["place"]["currency"] and state["methods"][0]["id"] == "cash"
    r, t = post(member, f"/api/pos/{bar}/terminals", {"name": "Bar register 1"})
    tid = t["id"]

    # a tab: 2 beers, kept open for a member
    r, x = post(member, f"/api/pos/{bar}/orders", {"terminal_id": tid, "action": "keep", "label": "Table 4",
                                                   "customer_id": SEED["ids"]["Noa"], "lines": [{"item_id": beer["id"], "qty": 2}]})
    assert r.status_code == 200 and x["order"]["status"] == "open", x
    tab = x["order"]
    assert next(i for i in x["state"]["items"] if i["id"] == beer["id"])["qty"] == 18      # the stock follows the tab
    # paid later with a third beer, in cash: the member discount, the change, a receipt number
    r, x = post(member, f"/api/pos/{bar}/orders", {"id": tab["id"], "terminal_id": tid, "action": "pay", "method": "cash", "given": "100",
                                                   "customer_id": SEED["ids"]["Noa"], "label": "Table 4", "lines": [{"item_id": beer["id"], "qty": 3}]})
    o = x["order"]
    assert o["status"] == "paid" and o["number"] == 1 and o["subtotal_cents"] == 3 * beer["price_cents"]
    assert o["total_cents"] == round(o["subtotal_cents"] * 0.9) and o["given_cents"] == 10000, o
    assert next(i for i in x["state"]["items"] if i["id"] == beer["id"])["qty"] == 17
    # prices come from the menu, never the device; and not more than is in stock... a card sale of 1
    r, x = post(member, f"/api/pos/{bar}/orders", {"terminal_id": tid, "action": "pay", "method": "card",
                                                   "lines": [{"item_id": beer["id"], "qty": 1, "price_cents": 1}]})
    assert x["order"]["total_cents"] == beer["price_cents"]
    card_sale = x["order"]["id"]
    r, _ = post(member, f"/api/pos/{bar}/orders", {"action": "pay", "method": "cash", "given": "1", "lines": [{"item_id": beer["id"], "qty": 1}]})
    assert r.status_code == 400                                       # less cash than the total
    # void the card sale: the beer goes back
    r, x = post(member, f"/api/pos/{bar}/orders/{card_sale}/void", {"reason": "wrong register"})
    assert next(i for i in x["state"]["items"] if i["id"] == beer["id"])["qty"] == 17

    rep = member.get(f"/api/pos/{bar}/report").get_json()
    assert rep["orders"] == 1 and rep["voids"] == 1 and rep["by_method"][0]["id"] == "cash"
    assert rep["by_item"][0] == {"name": "Beer", "qty": 3, "cents": 3 * beer["price_cents"]}
    sh = member.get(f"/api/pos/{bar}/report?shift=1&terminal={tid}").get_json()
    r, closed = post(member, f"/api/pos/{bar}/close", {"terminal_id": tid, "float": "200", "counted": str((20000 + sh["cash_cents"]) / 100)})
    assert closed["difference_cents"] == 0 and closed["cash_expected_cents"] == 20000 + sh["cash_cents"]
    members = member.get(f"/api/pos/{bar}/members?q=Noa").get_json()["members"]
    assert members[0]["name"] == "Noa" and members[0]["visits"] == 1
    csv = member.get(f"/pos/{bar}/sales.csv").get_data(as_text=True)
    assert "Beer" in csv and "Noa" not in csv                       # the spreadsheet has no customers' names


def test_the_crew_runs_the_till(member, admin, app, spots):
    bar = spots["bar"]
    yoav = _client(app, SEED["ids"]["Yoav"])
    r, d = post(member, f"/api/places/{bar}/crew", {"join": True})          # Dana: the first crew member
    assert [c["name"] for c in d["crew"]] == ["Dana"]
    assert yoav.get(f"/api/pos/{bar}").status_code == 403                    # not crew: no register
    assert "Only the crew" in yoav.get(f"/pos/{bar}").get_data(as_text=True)
    r, _ = post(yoav, f"/api/places/{bar}/crew", {"join": True})
    assert r.status_code == 403                                              # can't add himself
    assert admin.get(f"/api/pos/{bar}").status_code == 200                   # the admin can
    r, d = post(member, f"/api/places/{bar}/crew", {"join": True, "grower_id": SEED["ids"]["Yoav"]})
    assert r.status_code == 200 and {c["name"] for c in d["crew"]} == {"Dana", "Yoav"}
    assert yoav.get(f"/api/pos/{bar}").status_code == 200
    r, d = post(yoav, f"/api/places/{bar}/crew", {"join": False})            # anyone can leave
    assert {c["name"] for c in d["crew"]} == {"Dana"}


def test_supplies_move_stock_between_places(member, spots):
    bar, store = spots["bar"], spots["store"]
    r, d = post(member, f"/api/places/{store}/items", {"item": "Beer", "qty": "100", "unit": "cans"})
    assert r.status_code == 200
    before = next(i for i in member.get(f"/api/places/{bar}").get_json()["items"] if i["item"] == "Beer")["qty"]
    r, f = post(member, "/api/flows", {"to_id": bar, "item": "beer", "qty": "24", "unit": "cans"})      # asked, from anyone
    assert r.status_code == 200
    board = member.get(f"/api/events/{SEED['event']}/board").get_json()
    flow = next(x for x in board["flows"] if x["id"] == f["id"])
    assert flow["status"] == "asked" and flow["from_id"] is None
    r, _ = post(member, f"/api/flows/{f['id']}/send", {"from_id": store})
    assert r.status_code == 200
    assert member.get(f"/api/places/{store}").get_json()["items"][0]["qty"] == 76
    r, _ = post(member, f"/api/flows/{f['id']}/arrive")
    after = next(i for i in member.get(f"/api/places/{bar}").get_json()["items"] if i["item"] == "Beer")["qty"]
    assert after == before + 24
    r, _ = post(member, f"/api/flows/{f['id']}/arrive")
    assert r.status_code == 400                                              # it can only arrive once
    # a request across maps is refused
    garden_spot = point(member, "stand", "Farm stand", 34.91, 31.61, event=None)
    r, err = post(member, "/api/flows", {"to_id": bar, "from_id": garden_spot["id"], "item": "Eggs", "qty": 1})
    assert r.status_code == 400 and "same map" in err["error"]


def test_the_control_room_raises_alerts(member, spots):
    bar = spots["bar"]
    post(member, f"/api/places/{bar}/status", {"status": "help", "note": "Two people, quickly"})
    r, d = post(member, f"/api/places/{bar}/items", {"item": "Ice", "qty": "2", "low": "5", "unit": "bags"})
    board = member.get(f"/api/events/{SEED['event']}/board").get_json()
    texts = [a["text"] for a in board["alerts"]]
    assert texts[0].startswith("Main bar needs help: Two people")              # the worst first
    assert any("low on Ice" in t for t in texts)
    assert board["totals"]["sales_cents"] > 0 and board["event"]["title"] == "Full moon party"
    page = member.get(f"/events/{SEED['event']}/control")
    assert page.status_code == 200 and b"Control room" in page.data
    assert member.get("/map/control").status_code == 200
    post(member, f"/api/places/{bar}/status", {"status": "open"})


def test_venues_host_events(member, spots):
    venue = spots["venue"]
    form = member.get("/events/new").get_data(as_text=True)
    assert "The big lawn" in form                                             # a venue to pick
    r = member.post("/events", data={"_csrf": "test-token", "title": "Lawn concert", "kind": "party", "date": "2099-06-01",
                                     "time": "19:00", "venue_id": str(venue), "place": ""})
    assert r.status_code == 302, r.get_data(as_text=True)[:400]
    d = member.get(f"/api/places/{venue}").get_json()
    assert d["hosts_events"] and [e["title"] for e in d["events"]] == ["Lawn concert"]
    ev_url = r.headers["Location"]
    page = member.get(ev_url).get_data(as_text=True)
    assert f"/map?place={venue}" in page and "The big lawn" in page          # the event links to its venue
    r = member.post("/events", data={"_csrf": "test-token", "title": "Nowhere", "kind": "party", "date": "2099-06-02",
                                     "venue_id": str(spots["bar"])})
    assert r.status_code == 400                                               # a bar on an event map isn't a venue


def test_sharing_and_privacy(guest, member, spots):
    assert guest.get("/api/places.json").status_code == 401
    r = guest.get(f"/api/places.json?event={SEED['event']}", headers={"X-API-Key": "test-api-key"})
    feed = r.get_json()
    assert r.status_code == 200 and feed["type"] == "FeatureCollection"
    kinds = {f["geometry"]["type"] for f in feed["features"]}
    assert kinds == {"Point", "LineString"}                                   # places, and the supplies between them
    text = r.get_data(as_text=True)
    assert "Noa" not in text and "Dana" not in text                           # no customers or crew in the shared data
    for url in (f"/pos/{spots['bar']}", "/map/control", f"/events/{SEED['event']}/control"):
        assert guest.get(url).status_code in (302, 401, 403)                  # visitors don't see registers or the control room
    assert guest.get(f"/api/places/{spots['bar']}").status_code in (401, 403)
    exp = member.get(f"/events/{SEED['event']}/export.json").get_json()
    assert any(p["name"] == "Main bar" and p["sales"]["orders"] >= 1 for p in exp["places"]["places"])


def test_tills_page_and_a_new_till_in_one_step(member, guest, spots):
    """/pos lists every register you can use and makes a new one in one step: a point on the map, open, you on its
    crew, a menu from a preset and a first register, then straight into selling."""
    page = member.get("/pos").get_data(as_text=True)
    assert "Main bar" in page and "Set up a new register" in page
    assert guest.get("/pos").status_code in (302, 401, 403)                     # visitors have no registers
    r = member.post("/pos", data={"name": "Lemonade stand", "preset": "bar", "where": "garden", "_csrf": "test-token"})
    assert r.status_code == 302 and "/pos/" in r.headers["Location"] and "new=1" in r.headers["Location"], r.headers
    fid = int(r.headers["Location"].split("/pos/")[1].split("?")[0])
    state = member.get(f"/api/pos/{fid}").get_json()
    assert state["place"]["name"] == "Lemonade stand" and state["place"]["status"] == "open"
    assert len(state["items"]) >= 4 and state["terminals"][0]["name"] == "Register 1"
    assert any(c["name"] == "Dana" for c in member.get(f"/api/places/{fid}").get_json()["crew"])
    assert "Lemonade stand" in member.get("/pos").get_data(as_text=True)
    r = member.post("/pos", data={"name": "At the festival", "preset": "", "where": str(SEED["event"]), "_csrf": "test-token"})
    efid = int(r.headers["Location"].split("/pos/")[1].split("?")[0])
    f = member.get(f"/api/places/{efid}").get_json()
    assert f["event_id"] == SEED["event"] and member.get(f"/api/pos/{efid}").get_json()["items"] == []


def test_amounts_repeats_and_sales_made_offline(member, spots):
    """A typed-in amount sells without a menu item; a sale sent twice (a retry after a lost connection) is one
    sale; a sale made offline keeps the time it was made."""
    bar = spots["bar"]
    state = member.get(f"/api/pos/{bar}").get_json()
    tid, item = state["terminals"][0]["id"], state["items"][0]
    body = {"terminal_id": tid, "action": "pay", "method": "cash", "client_ref": "dev1-0001",
            "lines": [{"item_id": item["id"], "qty": 1}], "custom": [{"name": "Vegetables 1.2 kg", "price": "12.50"}]}
    r, x = post(member, f"/api/pos/{bar}/orders", body)
    assert r.status_code == 200 and x["order"]["status"] == "paid", x
    o = x["order"]
    assert o["total_cents"] == item["price_cents"] + 1250 and any(l["name"] == "Vegetables 1.2 kg" for l in o["lines"]), o
    r, y = post(member, f"/api/pos/{bar}/orders", body)                       # the same sale again: not sold twice
    assert r.status_code == 200 and y["order"]["id"] == o["id"]
    r, _ = post(member, f"/api/pos/{bar}/orders", dict(body, client_ref="dev1-0002", custom=[{"name": "x", "price": "-5"}]))
    assert r.status_code == 400                                               # no negative amounts
    from datetime import datetime, timedelta
    when = (datetime.now() - timedelta(hours=3)).replace(microsecond=0)
    r, z = post(member, f"/api/pos/{bar}/orders", dict(body, client_ref="dev1-0003", custom=[], at=when.isoformat()))
    assert r.status_code == 200 and z["order"]["paid_at"].replace("T", " ")[:16] == when.isoformat().replace("T", " ")[:16], z
    long_ago = (datetime.now() - timedelta(days=5)).isoformat()
    r, w = post(member, f"/api/pos/{bar}/orders", dict(body, client_ref="dev1-0004", custom=[], at=long_ago))
    assert r.status_code == 200 and w["order"]["paid_at"][:10] == datetime.now().date().isoformat()   # too old: now


def test_old_till_names_become_register_names_once():
    """"Till" became "Register": devices still called by the old default name are renamed once; names people chose stay."""
    import farm_db
    conn = farm_db.get_conn()
    conn.execute("DELETE FROM app_settings WHERE key = 'registers_renamed'")
    for name in ("Till 1", "Till 12", "Bar till 1", "Tiller"):
        conn.execute("INSERT INTO pos_terminals (feature_id, name, created_at) VALUES (-1, ?, '2026-01-01')", (name,))
    conn.commit()
    conn.close()
    conn = farm_db.get_conn()
    names = [r[0] for r in conn.execute("SELECT name FROM pos_terminals WHERE feature_id = -1 ORDER BY id")]
    assert names == ["Register 1", "Register 12", "Bar till 1", "Tiller"]
    conn.execute("INSERT INTO pos_terminals (feature_id, name, created_at) VALUES (-1, 'Till 2', '2026-01-01')")
    conn.commit()
    conn.close()
    conn = farm_db.get_conn()                                          # (once: a name typed in later stays as it is)
    assert conn.execute("SELECT COUNT(*) FROM pos_terminals WHERE name = 'Till 2'").fetchone()[0] == 1
    conn.execute("DELETE FROM pos_terminals WHERE feature_id = -1")
    conn.commit()
    conn.close()
