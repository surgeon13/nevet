"""The 3D farm loads in a real (headless) browser and every activity runs without a JavaScript error.

Needs Playwright (pip install playwright && playwright install chromium). Without it this test is skipped on your
computer, but it must run on GitHub (CI=true), so a broken farm can't reach the Pi.
"""
import json
import os
import threading

import pytest

from conftest import PASSWORD, SEED, nevet_app

playwright = pytest.importorskip("playwright.sync_api", reason="Playwright isn't installed") if not os.environ.get("CI") \
    else __import__("playwright.sync_api", fromlist=["sync_playwright"])

GL = ["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"]


@pytest.fixture(scope="module")
def server():
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, nevet_app.app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_farm_runs_every_activity(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 1000, "height": 700})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server + "/login")
        page.fill("input[name=name]", "Michael") if page.locator("input[name=name]").is_visible() else \
            page.locator(".picker-hero[data-name='Michael']").first.click()
        page.fill("input[name=password]", PASSWORD)
        page.locator("button[type=submit]").first.click()
        page.wait_for_url(lambda u: "/login" not in u)
        page.goto(server + "/farm")
        page.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.heroes.length > 0", timeout=60000)
        page.evaluate("NevetFarm.simulate(1)")
        assert page.evaluate("NevetFarm.chess().pieces") == 32                 # the chess table in the play park
        page.wait_for_timeout(300)
        page.evaluate("NevetFarm.view('village')")                            # (the test farm has an event on, so it opens on that)
        page.wait_for_timeout(300)
        assert page.evaluate("NevetFarm.view().view") == "village"              # the village view, with its level bubbles
        assert page.evaluate("NevetFarm.view().bubbles") == 3                   # the garden beds, the waterflow, the mother tree
        page.click("[data-act=harvest]")                                       # an activity: its own camera again
        assert page.evaluate("NevetFarm.view().view") is None
        for act in ["harvest", "water", "plant", "animals", "play", "campfire", "party", "campfire"]:
            page.evaluate(f"NevetFarm.setActivity('{act}'); NevetFarm.simulate(12)")
        assert page.evaluate("NevetFarm.debugFold().t") == 0          # back at the campfire: the arena is open again
        page.evaluate("NevetFarm.setActivity('party'); NevetFarm.simulate(8)")
        assert page.evaluate("NevetFarm.debugFold().t") == 1          # the party: folded into the fire tower
        route = page.evaluate("NevetFarm.path([0, -6], [0, 30])")         # from the yard through the arch to the mud pit
        assert route and abs(route[-1][0]) < 1 and abs(route[-1][1] - 30) < 1, route
        # the waterflow at the top: heroes walk round the rivers and the lake, and over the bridges
        page.goto(server + "/farm?water=20")
        page.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.heroes.length > 0", timeout=60000)
        assert page.evaluate("NevetFarm.blocked(40, 34, 0.3)")          # the east river
        assert page.evaluate("NevetFarm.blocked(3, 100, 0.3)")          # the lake
        route = page.evaluate("NevetFarm.path([20, -1.25], [56, -1.25])")    # along the east track, over the brook's bridge
        assert route and abs(route[-1][0] - 56) < 1, route
        page.evaluate("NevetFarm.simulate(5)")
        assert not errors, errors
        browser.close()


def test_guest_farm_and_tv_view(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 800, "height": 600})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for url in ["/farm", "/farm?tv=1"]:
            page.goto(server + url)
            page.wait_for_function("window.NevetFarm && NevetFarm.heroes", timeout=60000)
            page.evaluate("NevetFarm.simulate(5)")
        assert not errors, errors
        browser.close()


def test_mother_tree_page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 1000, "height": 700})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server + "/time?view=tree")
        page.wait_for_function("window.NevetTime && NevetTime.state().mode === 'tree'", timeout=60000)
        page.wait_for_timeout(1500)
        st = page.evaluate("NevetTime.state()")
        assert st["grown"] == st["heroes"] and st["generations"] >= 2, st          # every hero on the tree
        assert page.locator(".tt-node").count() == st["heroes"] + 1                  # and the farm, the root
        page.locator(".tt-node:not(.root)").first.click()
        page.wait_for_timeout(500)
        assert page.evaluate("NevetTime.state().selected")
        assert not errors, errors
        browser.close()


def test_till_map_panel_and_control_room(server):
    """POS mode sells in a real browser (the first-time tips, ×2, undo, a typed-in amount, cash with the change in big,
    the receipt, a card sale from the keyboard, a sale made offline and sent when back), the map shows the place's panel, and the
    control room draws without a JavaScript error."""
    import garden_map
    import places
    import pos
    from conftest import SEED
    me = SEED["ids"]["Michael"]
    fid = garden_map.create_feature({"kind": "point", "category": "food", "name": "Soup stall", "event_id": SEED["event"],
                                     "geometry": {"type": "Point", "coordinates": [34.95, 31.6]}}, me)
    pos.add_preset(fid, "restaurant", me)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 1000, "height": 700})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/tile.openstreetmap.org/**", lambda r: r.fulfill(status=200, content_type="image/png", body=b""))
        page.goto(server + "/login")
        page.fill("input[name=name]", "Michael") if page.locator("input[name=name]").is_visible() else \
            page.locator(".picker-hero[data-name='Michael']").first.click()
        page.fill("input[name=password]", PASSWORD)
        page.locator("button[type=submit]").first.click()
        page.wait_for_url(lambda u: "/login" not in u)
        page.goto(f"{server}/pos/{fid}?new=1")
        page.wait_for_selector("#tips-ok")                                     # first time here: how it works
        page.click("#tips-ok")
        page.wait_for_selector(".pos-item")
        page.click("#pos-mult")
        page.click("#pos-mults [data-mult='2']")                               # ×2 for the next tap
        page.locator(".pos-item", has_text="Main course").click()
        page.locator(".pos-item", has_text="Coffee").click()
        page.locator(".pos-item", has_text="Coffee").click()
        page.click("#pos-undo")                                                # the second coffee was a mistake
        page.click("#pos-amount")                                              # something not on the menu
        for k in "12.5":
            page.click(f"#ca-pad [data-k='{k}']")
        page.fill("#ca-name", "Bread")
        page.click("#ca-ok")
        state = page.evaluate("NevetPOS.state()")
        assert state["totals"]["total"] == 2 * 6800 + 1200 + 1250 and state["terminal"], state
        page.click(".pos-big-pay[data-quick=cash]")                            # cash: they hand over 200
        page.locator(".pos-notes button", has_text="200").click()
        page.wait_for_selector("#pos-paid:not([hidden])")
        assert "39.50" in page.inner_text(".pos-paid-change"), page.inner_text("#pos-paid")
        page.click("#paid-receipt")
        page.wait_for_selector("#pos-receipt")
        assert "Receipt 1" in page.inner_text("#pos-receipt") and "Bread" in page.inner_text("#pos-receipt")
        page.click("#pos-dialog-close")
        page.locator(".pos-item", has_text="Coffee").click()                    # a card sale from the keyboard
        page.keyboard.press("k")
        page.wait_for_selector("#pos-paid:not([hidden])")
        assert "Card" in page.inner_text("#pos-paid")
        page.keyboard.press("Enter")                                           # on to the next customer
        page.wait_for_selector("#pos-paid", state="hidden")
        page.context.set_offline(True)                                         # the connection drops: it keeps selling
        page.locator(".pos-item", has_text="Coffee").click()
        page.keyboard.press("k")
        page.wait_for_selector(".pos-paid.is-offline")
        assert page.is_visible("#pos-queue") and page.inner_text("#pos-queue-n") == "1"
        page.keyboard.press("Enter")
        page.context.set_offline(False)                                        # back: the sale is sent by itself
        page.wait_for_selector("#pos-queue", state="hidden", timeout=15000)
        assert places.items(fid)[0]["sold"] >= 0 and pos.summary(fid)["orders"] == 3
        page.goto(f"{server}/events/{SEED['event']}/map?place={fid}")
        page.wait_for_selector("#ed-place .pl-status")
        page.goto(f"{server}/events/{SEED['event']}/control")
        page.wait_for_selector(".cr-place")
        assert page.locator(".cr-place", has_text="Soup stall").count() == 1
        assert not errors, errors
        browser.close()


def test_till_online_payment_and_wallet(server, monkeypatch):
    """An online payment in a real browser: the register shows the QR code, the customer pays on their own phone (the
    test checkout), and the register finishes the sale by itself. Then a wallet top-up and a sale paid from it."""
    import garden_map
    import payments
    import pos
    from conftest import SEED
    monkeypatch.setenv("PAY_TEST", "1")
    monkeypatch.setenv("NEVET_PUBLIC_URL", server)                          # (where the customer's phone opens the link)
    me = SEED["ids"]["Michael"]
    fid = garden_map.create_feature({"kind": "point", "category": "shop", "name": "Merch tent", "event_id": SEED["event"],
                                     "geometry": {"type": "Point", "coordinates": [34.952, 31.602]}}, me)
    pos.add_preset(fid, "shop", me)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        register = browser.new_page(viewport={"width": 1000, "height": 760})
        errors = []
        register.on("pageerror", lambda e: errors.append(str(e)))
        register.goto(server + "/login")
        register.fill("input[name=name]", "Michael") if register.locator("input[name=name]").is_visible() else \
            register.locator(".picker-hero[data-name='Michael']").first.click()
        register.fill("input[name=password]", PASSWORD)
        register.locator("button[type=submit]").first.click()
        register.wait_for_url(lambda u: "/login" not in u)
        register.add_init_script("try { localStorage.setItem('nevet-till-tips', '1') } catch (e) {}")   # seen the tips
        register.goto(f"{server}/pos/{fid}")
        register.locator(".pos-item", has_text="Hoodie").click()
        register.click("#pos-pay")
        register.locator(".pos-method", has_text="Test payment").click()
        register.click("#pay-ok")
        register.wait_for_selector(".pos-qr svg")
        link = register.locator(".pos-link a").get_attribute("href")
        phone = browser.new_page(viewport={"width": 390, "height": 700})        # the customer's phone, not logged in
        phone.goto(link)
        phone.locator("button[value=pay]").click()
        phone.wait_for_selector(".pay-state.ok")
        register.wait_for_selector("#pos-receipt", timeout=15000)                  # the register noticed by itself
        assert "Test payment" in register.inner_text("#pos-receipt")
        register.click("#r-new")
        # a wallet: top up Noa with cash, then pay from it
        register.click("#pos-menu-btn")
        register.click("[data-go=wallets]")
        register.locator("#m-list [data-m]", has_text="Noa").click()
        register.fill("#w-amount", "500")
        register.click("#w-topup")
        register.locator(".pos-method", has_text="Cash").click()
        register.click("#pay-ok")
        register.wait_for_function("document.getElementById('pos-toast').innerText.indexOf('Topped up') >= 0")
        register.wait_for_selector("#w-topup")
        register.click("#pos-dialog-close")
        register.locator(".pos-item", has_text="Hat").click()
        register.click("#pos-member")
        register.locator("#m-list [data-m]", has_text="Noa").click()
        register.click("#pos-pay")
        register.locator(".pos-method", has_text="Wallet").click()
        register.click("#pay-ok")
        register.wait_for_selector("#pos-paid:not([hidden])")
        assert "Wallet" in register.inner_text("#pos-paid")
        assert not errors, errors
        browser.close()


def test_self_service_kiosk(server, monkeypatch):
    """Self-service in a real browser: the crew start it (the device signs out and stays on the kiosk), a customer
    taps what they want, scans the QR code and pays on their own phone, the kiosk thanks them, and the crew take the
    device back by pressing and holding the corner."""
    import pos
    from conftest import SEED
    monkeypatch.setenv("PAY_TEST", "1")
    monkeypatch.setenv("NEVET_PUBLIC_URL", server)                          # (where the customer's phone opens the link)
    fid = pos.new_till("Kiosk stand", "farm", None, SEED["ids"]["Michael"])
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server + "/login")
        page.fill("input[name=name]", "Michael") if page.locator("input[name=name]").is_visible() else \
            page.locator(".picker-hero[data-name='Michael']").first.click()
        page.fill("input[name=password]", PASSWORD)
        page.locator("button[type=submit]").first.click()
        page.wait_for_url(lambda u: "/login" not in u)
        page.goto(f"{server}/kiosk/{fid}")
        page.locator("button", has_text="Start self-service on this device").click()
        page.wait_for_selector(".ks-item")
        page.goto(server + "/")                                                # signed out: everything leads back here
        page.wait_for_selector(".ks-item")
        assert f"/kiosk/{fid}" in page.url
        page.locator(".ks-item", has_text="Eggs").click()
        page.locator(".ks-item", has_text="Eggs").click()
        page.locator(".ks-item", has_text="Seedling").click()
        page.click("#ks-basket")
        page.locator("#ks-sheet li", has_text="Seedling").locator("[data-d='-1']").click()   # changed their mind
        page.click("#ks-sheet-pay")
        page.wait_for_selector(".ks-qr svg")
        st = page.evaluate("NevetKiosk.state()")
        assert st["totals"]["n"] == 2 and st["payment"]["status"] == "pending", st
        phone = browser.new_page(viewport={"width": 390, "height": 700})        # the customer's own phone
        phone.goto(st["payment"]["link"])
        phone.locator("button[value=pay]").click()
        phone.wait_for_selector(".pay-state.ok")
        page.wait_for_selector(".ks-screen.is-paid", timeout=15000)            # the kiosk noticed by itself
        assert "Thank you" in page.inner_text("#ks-screen") and "2 × Eggs" in page.inner_text("#ks-screen")
        assert pos.summary(fid)["orders"] == 1
        page.click("#ks-done")
        page.wait_for_selector("#ks-screen", state="hidden")
        box = page.locator("#ks-staff").bounding_box()                          # the crew: press and hold the corner
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_selector("#ks-leave", timeout=4000)
        page.mouse.up()
        page.click("#ks-leave")
        page.wait_for_url(lambda u: "/login" in u)
        assert not errors, errors
        browser.close()


def test_chess_between_two_phones(server):
    """Two heroes play chess, each in their own browser: moves by tapping, the other sees them within a second, and
    both see the checkmate."""
    import tables
    from conftest import SEED
    tid = tables.create("chess", None, SEED["ids"]["Michael"], 0)
    tables.take_seat(tid, 1, SEED["ids"]["Dana"])
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        pages, errors = {}, []
        for who in ("Michael", "Dana"):
            pg = browser.new_page(viewport={"width": 390, "height": 800})
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(server + "/login")
            pg.fill("input[name=name]", who) if pg.locator("input[name=name]").is_visible() else \
                pg.locator(f".picker-hero[data-name='{who}']").first.click()
            pg.fill("input[name=password]", PASSWORD)
            pg.locator("button[type=submit]").first.click()
            pg.wait_for_url(lambda u: "/login" not in u)
            pg.goto(f"{server}/games/{tid}")
            pg.wait_for_selector(".sq")
            pages[who] = pg

        def move(who, a, b):
            pg = pages[who]
            k = lambda n: f"{'abcdefgh'.index(n[0])},{int(n[1]) - 1}"
            pg.wait_for_selector(f".sq.can[data-k='{k(a)}']", timeout=8000)    # (their turn has come)
            pg.click(f".sq[data-k='{k(a)}']")
            pg.click(f".sq[data-k='{k(b)}']")
            pg.wait_for_selector(f".sq[data-k='{k(b)}'] .pc")

        assert "Your move" in pages["Michael"].inner_text("#cg-status")
        move("Michael", "f2", "f3")
        move("Dana", "e7", "e5")
        move("Michael", "g2", "g4")
        move("Dana", "d8", "h4")
        for pg in pages.values():
            pg.wait_for_function("document.getElementById('cg-status').textContent.indexOf('checkmate') >= 0", timeout=8000)
        assert "Dana" in pages["Michael"].inner_text("#cg-status")
        assert not errors, errors
        browser.close()


def test_holdem_phones_and_the_table_screen(server):
    """Texas Hold'em in real browsers: two phones and the table screen. Your cards show only while you hold them, the
    screen never has anyone's cards before the showdown, and a hand plays through to it."""
    import tables
    from conftest import SEED
    tid = tables.create("holdem", None, SEED["ids"]["Michael"], 0)
    tables.take_seat(tid, 1, SEED["ids"]["Dana"])
    tables.start(tid, SEED["ids"]["Michael"])
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        errors = []

        def open_as(who, path, w=390):
            ctx = browser.new_context(viewport={"width": w, "height": 800}, has_touch=True)
            pg = ctx.new_page()
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(server + "/login")
            pg.fill("input[name=name]", who) if pg.locator("input[name=name]").is_visible() else \
                pg.locator(f".picker-hero[data-name='{who}']").first.click()
            pg.fill("input[name=password]", PASSWORD)
            pg.locator("button[type=submit]").first.click()
            pg.wait_for_url(lambda u: "/login" not in u)
            pg.goto(server + path)
            pg.wait_for_selector("#hd-status")
            return pg

        mike, dana = open_as("Michael", f"/games/{tid}"), open_as("Dana", f"/games/{tid}")
        screen = open_as("Michael", f"/games/{tid}/screen", 1200)
        hands = {seat: p["hand"] for seat, p in ((p["seat"], p) for p in tables.get(tid)["state"]["players"])}
        html = screen.content()
        assert not any(f'"{c}"' in html for c in hands[0] + hands[1])            # not even in the page's data
        assert screen.locator(".hd-felt .card.back").count() == 4               # two backs each, no faces
        assert not mike.is_visible("#hd-hand .faces .card")                     # hidden until held
        box = mike.locator("#hd-hand").bounding_box()
        mike.mouse.move(box["x"] + 30, box["y"] + 30)
        mike.mouse.down()
        assert mike.is_visible("#hd-hand .faces .card")
        mike.mouse.up()
        assert not mike.is_visible("#hd-hand .faces .card")
        for _ in range(12):                                                     # call and check to the showdown
            st = tables.get(tid)["state"]
            if st["street"] == "showdown":
                break
            pg = mike if st["players"][st["turn"]]["seat"] == 0 else dana
            pg.wait_for_selector(".hd-act.call, .hd-act.check", timeout=8000)
            pg.locator(".hd-act.call, .hd-act.check").first.click()
            pg.wait_for_timeout(250)
        screen.wait_for_selector(".hd-shown", timeout=8000)                    # the screen shows both hands now
        assert screen.locator(".hd-felt .hd-board .card:not(.blank)").count() == 5
        assert not errors, errors
        browser.close()


TAP_ONE = """() => {
    var S = NevetFarm.surpriseStage(), r = NevetFarm.renderer.domElement.getBoundingClientRect(), list = S.targets(), n = list.length;
    for (var i = 0; i < n; i++) {
        var v = list[i].p.clone().project(NevetFarm.camera);
        if (v.z > 1 || Math.abs(v.x) > 0.95 || Math.abs(v.y) > 0.95) continue;
        var ok = S.tap({ clientX: r.left + (v.x + 1) / 2 * r.width, clientY: r.top + (1 - v.y) / 2 * r.height });
        if (S.mine) return { tapped: ok, mine: S.mine, before: n, after: S.targets().length };          // (the big saucer needs five)
    }
    return null;
}"""


def test_surprises_play_out(server):
    """The farm's random events (the alien invasion, zombie cow waves, pink flying frogs, the bubble storm, the chicken
    disco, the vegetable rain, the golden unicorn with the news) run from start to end without a JavaScript error, say so in the banner, and clean up after
    themselves. ?surprises=0 keeps them away."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 900, "height": 640})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for kind, length in (("aliens", 30), ("zombies", 100), ("frogs", 110), ("bubbles", 50), ("disco", 30), ("veg", 45), ("unicorn", 40)):
            page.goto(f"{server}/farm?act=harvest&surprise={kind}" + ("&aliens=all" if kind == "aliens" else ""))
            page.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.heroes.length > 0", timeout=60000)
            page.evaluate("NevetFarm.simulate(6)")
            s = page.evaluate("NevetFarm.surprise()")
            assert s["active"] == kind and s["objects"] > 0, s
            assert page.locator(".farm-surprise").is_visible()
            if kind == "aliens":
                assert len(s["play"]["extras"]) == 6 and s["play"]["saucers"] == 7, s
            if kind == "zombies":                                                     # big cows, and now and then a rainbow out the back
                page.evaluate("NevetFarm.simulate(6)")
                cows = page.evaluate("NevetFarm.surpriseStage().objs.filter(function (o) { return o.userData && o.userData.legs; }).map(function (o) { return o.scale.x; })")
                assert cows and min(cows) >= 1.8
                page.evaluate("NevetFarm.surpriseStage().objs.forEach(function (o) { if (o.userData && o.userData.legs && o.visible) o.userData.fartAt = 0; })")
                page.evaluate("NevetFarm.simulate(0.2)")
                assert page.evaluate("NevetFarm.surprise().puffs") > 0
                page.evaluate("NevetFarm.simulate(2.5)")
                assert page.evaluate("NevetFarm.surprise().puffs") < len(cows)                # (each puff fades away)
            if kind == "frogs":                                                       # they eat the leaves; tap one and it goes for a swim
                page.evaluate("NevetFarm.simulate(6)")
                assert page.evaluate("NevetFarm.plants.filter(function (p) { return p.eaten > 0; }).length") > 0
            if kind != "unicorn":                                                     # everything can be tapped away, and it counts
                page.evaluate("NevetFarm.simulate(%d)" % {"aliens": 7, "zombies": 0, "frogs": 0}.get(kind, 3))
                got = page.evaluate(TAP_ONE)
                assert got and got["tapped"] and got["mine"] == 1, (kind, got)
                assert got["after"] < got["before"], (kind, got)
                assert "1 by you" in page.locator(".farm-surprise small").inner_text()
            if kind == "unicorn":                                                     # the event on its banner; tap it for the event's card
                assert s["play"]["title"] and page.locator(".farm-surprise .fs-go").is_visible()
                page.evaluate("NevetFarm.simulate(4)")
                assert page.evaluate("""() => {
                    var S = NevetFarm.surpriseStage(), a = S.play.state().at;
                    var v = new THREE.Vector3(a[0], a[1], a[2]).project(NevetFarm.camera), r = NevetFarm.renderer.domElement.getBoundingClientRect();
                    return S.tap({ clientX: r.left + (v.x + 1) / 2 * r.width, clientY: r.top + (1 - v.y) / 2 * r.height });
                }""") is True
                card = page.locator(".uni-card")
                assert card.is_visible() and card.locator(".uni-title").inner_text().strip() == s["play"]["title"]
                assert card.locator(".uni-go").get_attribute("href")
                card.locator(".uni-x").click()
                assert page.locator(".uni-card").count() == 0
            page.evaluate(f"NevetFarm.simulate({length})")
            s = page.evaluate("NevetFarm.surprise()")
            assert s["active"] is None and s["count"] == 1 and s["next"] > 0, s         # over, tidied up, the next one still to come
            if kind == "frogs":                                                       # ...and the leaves grow back
                page.evaluate("NevetFarm.simulate(50)")
                assert page.evaluate("NevetFarm.plants.filter(function (p) { return p.eaten > 0.01; }).length") == 0
        page.goto(f"{server}/farm?act=harvest&surprises=0")
        page.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.heroes.length > 0", timeout=60000)
        page.evaluate("NevetFarm.simulate(400)")
        assert page.evaluate("NevetFarm.surprise().count") == 0
        assert page.evaluate("NevetFarm.surprise('frogs')") is True                    # (by hand it still works)
        assert not errors, errors
        browser.close()


def test_the_big_saucer_takes_five_taps_and_heroes_keep_count(server):
    """Five taps on the big saucer and they all leave early; what a signed-in hero taps lands on their own page."""
    import usage
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 900, "height": 640})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server + "/login")
        page.fill("input[name=name]", "Dana") if page.locator("input[name=name]").is_visible() else \
            page.locator(".picker-hero[data-name='Dana']").first.click()
        page.fill("input[name=password]", PASSWORD)
        page.locator("button[type=submit]").first.click()
        page.wait_for_load_state()
        before = usage.catches(SEED["ids"]["Dana"])
        page.goto(f"{server}/farm?act=harvest&surprise=aliens&aliens=all")
        page.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.heroes.length > 0", timeout=60000)
        page.evaluate("NevetFarm.simulate(13)")
        n = page.evaluate("""() => {
            var S = NevetFarm.surpriseStage(), big = function () { return S.targets().filter(function (q) { return q.r === 5 && q.p.y > 14 && q.p.distanceTo(S.at) < 17; })[0]; };
            for (var i = 0; i < 4; i++) big().hit();
            if (S.mine || S.t > 20) return -1;
            big().hit();
            var early = S.t > 23.9;
            S.targets().slice(0, 6).forEach(function (q) { q.hit(); });
            return early ? S.mine : -2;
        }""")
        assert n >= 2
        page.evaluate("NevetFarm.simulate(12)")
        assert page.evaluate("NevetFarm.surprise().active") is None and not errors, errors
        page.wait_for_timeout(800)                                                    # (sent as soon as it's over)
        after = usage.catches(SEED["ids"]["Dana"])
        assert after["total"] == before["total"] + n and after["today"] >= n and after["rank"]
        page.goto(f"{server}/growers/{SEED['ids']['Dana']}")
        assert "Saucers and other craft" in page.locator("#catches").inner_text()
        page.goto(f"{server}/stats")
        assert "Dana" in page.locator("#catches ~ .board-wrap").first.inner_text()
        browser.close()


def test_event_announcements(server):
    """Events are announced in one clear place above the brain (not a pop-up flying round): a card for what's on now
    and coming up, one at a time, with dots to choose, each a link to its event."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{server}/")
        box = page.locator("#announce")
        assert box.is_visible()
        first = box.locator(".announce-item:not([hidden])")
        assert first.count() == 1 and first.locator(".announce-title").inner_text().strip()
        assert "/e/" in first.get_attribute("href") or "/events/" in first.get_attribute("href")
        dots = box.locator(".announce-dot")
        if dots.count() > 1:
            dots.nth(1).click()
            assert box.locator(".announce-item:not([hidden])").get_attribute("data-i") == "1"
        assert page.locator(".herald-card").count() == 0 and not page.evaluate("'NevetHerald' in window")
        assert not errors, errors
        browser.close()


def test_brain_ring_turns_and_spins(server):
    """The ring round the brain turns by itself (slowly, the same way round as ever), a sideways drag spins it, the
    dial buttons bring the highlighted section round to the front, and on a phone there's a clear band between the ring
    and the Log button, with the farm's numbers after it."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        page = browser.new_page(viewport={"width": 400, "height": 830})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server + "/login")                                                   # (a member: no welcome box for guests on top)
        page.fill("input[name=name]", "Michael") if page.locator("input[name=name]").is_visible() else \
            page.locator(".picker-hero[data-name='Michael']").first.click()
        page.fill("input[name=password]", PASSWORD)
        page.locator("button[type=submit]").first.click()
        page.wait_for_url(lambda u: "/login" not in u)
        page.goto(f"{server}/")
        page.evaluate("document.querySelectorAll('dialog[open]').forEach(function (d) { d.close(); })")
        page.wait_for_function("window.NevetHub", timeout=30000)
        a = page.evaluate("NevetHub.state()")
        page.wait_for_timeout(2500)
        b = page.evaluate("NevetHub.state()")
        assert b["turn"] > a["turn"]                                                   # (round it goes)
        box = page.locator("#hub-canvas").bounding_box()
        y = box["y"] + box["height"] * 0.3
        page.mouse.move(box["x"] + 60, y); page.mouse.down()
        for k in range(1, 9):
            page.mouse.move(box["x"] + 60 + k * 25, y)
        page.mouse.up()
        c = page.evaluate("NevetHub.state()")
        assert c["turn"] - b["turn"] > 0.1                                             # (spun by hand)
        page.evaluate("hubNav(1)"); page.wait_for_timeout(2500)
        n = page.evaluate("NevetHub.state()")
        frac = ((n["turn"] - page.evaluate("current") / n["nodes"]) % 1 + 1) % 1
        assert min(frac, 1 - frac) < 0.05                                              # (the highlighted one came round to the front)
        tiles = page.locator(".hub-data .hd-tile")
        assert tiles.count() == 8
        last = tiles.nth(7).bounding_box()
        ring = page.locator("#hub-3d-wrap").bounding_box()
        assert ring["y"] + ring["height"] <= 830 - 72 - 40                            # (a clear band between the ring and the Log button)
        assert last["y"] > ring["y"] + ring["height"]                                  # (the numbers come after it)
        assert not errors, errors
        browser.close()


def _acid_engine():
    """The party synth's engine (kg13-acid-space): CI checks it out next to Nevet, a computer may have it next door."""
    from pathlib import Path
    for src in (os.environ.get("NEVET_TEST_ACID"), Path(__file__).resolve().parents[2] / "kg13-acid-space" / "engine" / "acid-engine.js"):
        if src and Path(src).is_file():
            return Path(src)
    if os.environ.get("CI"):
        raise AssertionError("CI should check out kg13-acid-space (see .github/workflows/check.yml)")
    pytest.skip("kg13-acid-space isn't next to Nevet")


def test_synth_patterns_save_load_and_styles(server):
    """The party synth's Patterns on a phone: a style loads with its lesson, a pattern saved with your hero comes back
    after a reload, a code loads it again, and a viewer gets the styles but no saving."""
    import shutil
    from conftest import DATA, SEED
    import synth
    dest = DATA / "extras" / "acid" / "engine"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(_acid_engine(), dest / "acid-engine.js")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        errors = []

        def open_synth(pg):
            pg.goto(server + "/farm")
            pg.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.synth()", timeout=60000)
            pg.evaluate("NevetFarm.setActivity('party'); NevetFarm.simulate(2)")
            if pg.locator(".farm-tools-btn").is_visible():                    # (on a phone the synth is in the ⋯ menu)
                pg.click(".farm-tools-btn")
            pg.click("#farm-synth")
            pg.click(".ps-pat")
            pg.wait_for_selector(".ps-styles .ps-it", timeout=8000)

        pg = browser.new_page(viewport={"width": 390, "height": 800})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(server + "/login")
        pg.fill("input[name=name]", "Yoav") if pg.locator("input[name=name]").is_visible() else \
            pg.locator(".picker-hero[data-name='Yoav']").first.click()
        pg.fill("input[name=password]", PASSWORD)
        pg.locator("button[type=submit]").first.click()
        pg.wait_for_url(lambda u: "/login" not in u)
        open_synth(pg)
        assert pg.locator(".ps-styles .ps-it").count() == 7
        pg.click(".ps-styles .ps-it-load:has(b:text-is('Jungle'))")
        assert pg.locator(".ps-lesson").count() == 1 and "half the speed" in pg.inner_text(".ps-lesson")
        assert pg.inner_text(".ps-bval").startswith("165") and pg.evaluate("NevetFarm.synth().bpm") == 165
        assert pg.evaluate("NevetFarm.synth().drums.bd.filter(Boolean).length") == 2
        pg.keyboard.press("Escape")                                           # closes the sheet, stays on the farm
        assert pg.locator(".ps-sheet").is_hidden() and "/farm" in pg.url
        pg.click(".ps-pat")
        pg.fill(".ps-name", "Yoav's jungle a1")                               # (letters and digits don't drive the farm)
        pg.click(".ps-save button[type=submit]")
        pg.wait_for_selector(".ps-mine .ps-it.cur")
        assert "Saved" in pg.inner_text(".ps-sh-msg") and pg.inner_text(".ps-save button[type=submit]") == "Save new"
        mine = synth.lists(SEED["ids"]["Yoav"])["mine"]
        assert [m["name"] for m in mine] == ["Yoav's jungle a1"] and mine[0]["data"]["bpm"] == 165
        # another pattern plays, the saved one comes back after a reload
        pg.click(".ps-styles .ps-it-load:has(b:text-is('Disco'))")
        assert pg.evaluate("NevetFarm.synth().bpm") == 118
        pg.reload()
        open_synth(pg)
        pg.locator(".ps-mine .ps-it-load", has_text="Yoav's jungle a1").click()
        assert pg.evaluate("NevetFarm.synth().bpm") == 165
        # a code for it, loaded back
        pg.click(".ps-code-make")
        pg.wait_for_function("document.querySelector('.ps-code-in').value.indexOf('NEVETSYNTH1:') === 0")
        pg.click(".ps-styles .ps-it-load:has(b:text-is('Techno'))")
        assert pg.evaluate("NevetFarm.synth().bpm") == 130
        pg.click(".ps-code-load")
        pg.wait_for_function("NevetFarm.synth().bpm === 165")
        # MIDI: export it as a .mid, play something else, import the file back
        with pg.expect_download() as dl:
            pg.click(".ps-midi-out")
        mid = dl.value.path()
        assert dl.value.suggested_filename.endswith(".mid") and open(mid, "rb").read(4) == b"MThd"
        pg.click(".ps-styles .ps-it-load:has(b:text-is('Disco'))")
        pg.set_input_files(".ps-midi-file", str(mid))
        pg.wait_for_function("NevetFarm.synth().bpm === 165 && NevetFarm.synth().scale === 'chromatic'")
        assert "Imported bar 1" in pg.inner_text(".ps-sh-msg")
        assert pg.evaluate("NevetFarm.synth().acid.filter(s => s.active).length") == 4
        # sharing: Noa would see it
        pg.click(".ps-mine .ps-it-share")
        pg.wait_for_selector(".ps-mine .ps-it-share.on")
        assert synth.lists(SEED["ids"]["Noa"])["shared"][0]["name"] == "Yoav's jungle a1"
        # a viewer: the styles, no saving
        guest = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
        guest.on("pageerror", lambda e: errors.append(str(e)))
        open_synth(guest)
        assert guest.locator(".ps-styles .ps-it").count() == 7 and guest.locator(".ps-save").count() == 0
        guest.click(".ps-styles .ps-it-load:has(b:text-is('Acid house'))")
        assert guest.evaluate("NevetFarm.synth().p303.reso") == 22
        assert not errors, errors
        browser.close()
    conn = __import__("farm_db").get_conn()
    conn.execute("DELETE FROM synth_presets WHERE grower_id = ?", (SEED["ids"]["Yoav"],))
    conn.commit()
    conn.close()


SC_STUB = """(function () {            // the test's stand-in for SoundCloud's player-control script
  window.__sc = {};
  var W = function () { return { bind: function (e, fn) { window.__sc[e] = fn; if (e === 'ready') setTimeout(fn, 20); },
                                 play: function () { window.__sc.played = true; }, isPaused: function (cb) { cb(true); },
                                 load: function (url) { window.__sc.loaded = url; } }; };
  W.Events = { READY: 'ready', FINISH: 'finish', PLAY: 'play', PAUSE: 'pause' };
  window.SC = { Widget: W };
})();"""
MC_STUB = """window.Mixcloud = { PlayerWidget: function () {   // ... and for Mixcloud's (window.__mcBlocked: a phone that wants a tap)
  var w = window.__mcw = { paused: true, loads: [], plays: 0, on: {}, made: (window.__mcw ? window.__mcw.made : 0) + 1 };
  function ev(name) { return { on: function (fn) { (w.on[name] = w.on[name] || []).push(fn); }, off: function () {} }; }
  function fire(name) { (w.on[name] || []).forEach(function (fn) { fn(); }); }
  window.__mc = function () { w.paused = true; fire('ended'); };
  return { ready: Promise.resolve(),
           play: function () { w.plays++; if (!window.__mcBlocked) { w.paused = false; fire('play'); } return Promise.resolve(); },
           getIsPaused: function () { return Promise.resolve(w.paused); },
           load: function (key, start) { w.loads.push(key); w.paused = !(start && !window.__mcBlocked); if (!w.paused) fire('play'); return Promise.resolve(); },
           events: { ended: ev('ended'), play: ev('play'), pause: ev('pause') } }; } };"""


def test_music_party_with_a_speaker(server, monkeypatch):
    """Dana adds music from her phone and queues it; the speaker (a laptop) plays the queue, moves on when a
    SoundCloud and then a Mixcloud item ends, and Dana's phone and the farm's party show what's on."""
    import music
    from test_music import BC_LINK, MC_LINK, SC_LINK, fake_fetch
    monkeypatch.setattr(music, "fetch", fake_fetch)
    srcs = []

    def outside(route):                       # no internet in tests: the services' players and scripts are stand-ins
        url = route.request.url
        srcs.append(url)
        if url.startswith("https://w.soundcloud.com/player/api.js"):
            return route.fulfill(status=200, content_type="text/javascript", body=SC_STUB)
        if "widgetApi.js" in url:
            return route.fulfill(status=200, content_type="text/javascript", body=MC_STUB)
        return route.fulfill(status=200, content_type="text/html", body="<html><body>a player</body></html>")

    def login(ctx, name):
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(server + "/login")
        pg.fill("input[name=name]", name) if pg.locator("input[name=name]").is_visible() else \
            pg.locator(f".picker-hero[data-name='{name}']").first.click()
        pg.fill("input[name=password]", PASSWORD)
        pg.locator("button[type=submit]").first.click()
        pg.wait_for_url(lambda u: "/login" not in u)
        return pg

    errors = []
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        phone_ctx = browser.new_context(viewport={"width": 390, "height": 844})
        phone_ctx.route(lambda u: not u.startswith(server), outside)
        phone = login(phone_ctx, "Dana")
        phone.goto(server + "/music")
        assert "Nothing yet" in phone.inner_text(".mu-list")
        phone.fill("#mu-link", SC_LINK)
        phone.check(".mu-also input")
        phone.click(".mu-add button[type=submit]")
        phone.wait_for_selector(".mu-card")
        assert "Added “Garden Groove”" in phone.inner_text(".mu-msg") and "Garden Groove" in phone.inner_text(".mu-party")
        for link in (MC_LINK, BC_LINK):
            phone.fill("#mu-link", link)
            phone.uncheck(".mu-also input")
            phone.click(".mu-add button[type=submit]")
            phone.wait_for_function(f"document.querySelectorAll('.mu-card').length === {2 if link == MC_LINK else 3}")
        assert [t.inner_text() for t in phone.locator(".mu-card .mu-title").all()] == ["Seeds", "Sunday Compost Session", "Garden Groove"]
        phone.locator(".mu-card", has_text="Sunday Compost Session").locator(".mu-queue").click()
        phone.wait_for_selector(".mu-next li")
        # listening on the phone: one player at a time, the service's own
        seeds = phone.locator(".mu-card", has_text="Seeds")
        seeds.locator(".mu-listen").click()
        src = seeds.locator("iframe").get_attribute("src")
        assert src.startswith("https://bandcamp.com/EmbeddedPlayer/album=3656183138/")
        assert "allow-top-navigation" not in seeds.locator("iframe").get_attribute("sandbox")
        phone.locator(".mu-card", has_text="Garden Groove").locator(".mu-listen").click()
        assert phone.locator(".mu-card iframe").count() == 1

        # the speaker
        laptop_ctx = browser.new_context(viewport={"width": 1100, "height": 800})
        laptop_ctx.route(lambda u: not u.startswith(server), outside)
        laptop = login(laptop_ctx, "Michael")
        laptop.goto(server + "/music/speaker")
        assert "Garden Groove" in laptop.inner_text(".mu-now") and laptop.locator(".mu-stage iframe").count() == 0
        laptop.click(".mu-start")
        frame = laptop.locator(".mu-stage iframe")
        assert "auto_play=true" in frame.get_attribute("src") and frame.get_attribute("allow").startswith("autoplay")
        laptop.wait_for_function("window.__sc && window.__sc.finish && window.__sc.played")
        laptop.evaluate("window.__sc.finish()")                        # the track ended
        laptop.wait_for_function("document.querySelector('.mu-now').innerText.indexOf('Sunday Compost Session') >= 0", timeout=10000)
        assert "autoplay=1" in laptop.locator(".mu-stage iframe").get_attribute("src")
        phone.wait_for_function("document.querySelector('.mu-party').innerText.indexOf('Sunday Compost Session') >= 0", timeout=10000)

        # the farm's party shows what's on
        farm = phone_ctx.new_page()
        farm.goto(server + "/farm")
        farm.wait_for_function("window.NevetFarm && NevetFarm.heroes", timeout=60000)
        farm.evaluate("NevetFarm.setActivity('party')")
        farm.wait_for_selector("#farm-nowplaying:not([hidden])")
        assert "Sunday Compost Session" in farm.inner_text("#farm-nowplaying")

        laptop.wait_for_function("typeof window.__mc === 'function'")
        laptop.evaluate("window.__mc()")                               # the show ended: nothing left
        laptop.wait_for_function("document.querySelector('.mu-now').innerText.indexOf('queue is empty') >= 0", timeout=10000)
        assert laptop.locator(".mu-stage iframe").count() == 0
        assert any(u.startswith("https://widget.mixcloud.com/media/js/widgetApi.js") for u in srcs)
        assert not errors, errors
        browser.close()
    conn = __import__("farm_db").get_conn()
    conn.execute("DELETE FROM music_queue")
    conn.execute("DELETE FROM music_items")
    conn.commit()
    conn.close()


def test_music_mixcloud_plays_on_from_show_to_show(server, monkeypatch):
    """Phones hold a Mixcloud show back until someone taps: the speaker says so with a big ▶ that starts it, and the
    next Mixcloud show plays in the same player (it loads it itself), so one tap keeps the party going."""
    import json as _json
    import music
    from test_music import MC_LINK, MC_OEMBED, fake_fetch
    MC2_LINK = "https://www.mixcloud.com/wormfm/worm-disco-night/"

    def fetch2(url):
        if url.startswith("https://app.mixcloud.com/oembed/") and "worm-disco-night" in url:
            return url, _json.dumps(dict(MC_OEMBED, title="Worm Disco Night", html=MC_OEMBED["html"].replace("sunday-compost-session", "worm-disco-night")))
        return fake_fetch(url)
    monkeypatch.setattr(music, "fetch", fetch2)
    first, _ = music.add(MC_LINK, SEED_ID("Dana"))
    second, _ = music.add(MC2_LINK, SEED_ID("Dana"))
    music.enqueue(first["id"], SEED_ID("Dana"))
    music.enqueue(second["id"], SEED_ID("Dana"))
    errors = []

    def outside(route):
        if "widgetApi.js" in route.request.url:
            return route.fulfill(status=200, content_type="text/javascript", body=MC_STUB)
        return route.fulfill(status=200, content_type="text/html", body="<html><body>a player</body></html>")

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 800})
            ctx.route(lambda u: not u.startswith(server), outside)
            ctx.add_init_script("window.__mcBlocked = true")               # like a phone: no music before a tap
            pg = ctx.new_page()
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(server + "/login")
            pg.fill("input[name=name]", "Michael") if pg.locator("input[name=name]").is_visible() else \
                pg.locator(".picker-hero[data-name='Michael']").first.click()
            pg.fill("input[name=password]", PASSWORD)
            pg.locator("button[type=submit]").first.click()
            pg.wait_for_url(lambda u: "/login" not in u)
            pg.goto(server + "/music/speaker")
            pg.click(".mu-start")
            pg.wait_for_selector(".mu-stage .mu-tap", timeout=10000)        # held back: the big ▶ asks for the tap
            assert "Tap to start" in pg.inner_text(".mu-tap")
            pg.evaluate("window.__mcBlocked = false")                     # (the tap lets it play)
            pg.click(".mu-tap")
            pg.wait_for_function("window.__mcw.plays >= 2 && !window.__mcw.paused")
            pg.wait_for_selector(".mu-tap", state="detached", timeout=5000)
            pg.evaluate("document.querySelector('.mu-stage iframe').dataset.first = '1'")
            pg.evaluate("window.__mc()")                                  # the show ended: the next one, same player
            pg.wait_for_function("document.querySelector('.mu-now').innerText.indexOf('Worm Disco Night') >= 0", timeout=10000)
            pg.wait_for_function("window.__mcw.loads.length === 1")
            assert pg.evaluate("window.__mcw.loads[0]") == "/wormfm/worm-disco-night/"
            assert pg.evaluate("window.__mcw.made") == 1 and pg.get_attribute(".mu-stage iframe", "data-first") == "1"
            assert pg.locator(".mu-stage iframe").count() == 1 and "Worm Disco Night" in pg.get_attribute(".mu-stage iframe", "title")
            pg.wait_for_timeout(4000)
            assert pg.locator(".mu-tap").count() == 0                     # (it played on by itself: no tap needed)
            assert not errors, errors
            browser.close()
    finally:
        conn = __import__("farm_db").get_conn()
        conn.execute("DELETE FROM music_queue")
        conn.execute("DELETE FROM music_items")
        conn.commit()
        conn.close()


def test_music_on_the_farm_in_every_activity(server, monkeypatch):
    """Music plays on the farm in any activity: the synth starts with the first tap and plays on from one activity
    to the next; the 🔊 menu switches to the party queue or a song from Music (in its service's slim player) or
    off, and the choice is remembered. A viewer gets the synth only."""
    import shutil
    import music
    from conftest import DATA
    from test_music import MC_LINK, SC_LINK, fake_fetch
    monkeypatch.setattr(music, "fetch", fake_fetch)
    dest = DATA / "extras" / "acid" / "engine"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(_acid_engine(), dest / "acid-engine.js")
    sc, _ = music.add(SC_LINK, SEED_ID("Dana"))
    mc, _ = music.add(MC_LINK, SEED_ID("Dana"))
    music.enqueue(mc["id"], SEED_ID("Dana"))
    errors = []

    def outside(route):
        if route.request.url.startswith("https://widget.mixcloud.com/media/js/widgetApi.js"):
            return route.fulfill(status=200, content_type="text/javascript", body=MC_STUB)
        return route.fulfill(status=200, content_type="text/html", body="<html><body>a player</body></html>")

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        ctx = browser.new_context(viewport={"width": 390, "height": 800})
        ctx.route(lambda u: not u.startswith(server), outside)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(server + "/login")
        pg.fill("input[name=name]", "Dana") if pg.locator("input[name=name]").is_visible() else \
            pg.locator(".picker-hero[data-name='Dana']").first.click()
        pg.fill("input[name=password]", PASSWORD)
        pg.locator("button[type=submit]").first.click()
        pg.wait_for_url(lambda u: "/login" not in u)
        pg.goto(server + "/farm")
        pg.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.synth()", timeout=60000)
        pg.evaluate("NevetFarm.setActivity('harvest')")
        assert pg.locator("#farm-sound").is_visible() and "fm-armed" in pg.get_attribute("#farm-sound", "class")
        assert not pg.evaluate("NevetFarm.synth().playing")
        pg.mouse.click(200, 420)                                         # the first tap on the farm: the music starts
        pg.wait_for_function("NevetFarm.synth().playing")
        pg.evaluate("NevetFarm.setActivity('party')")
        pg.evaluate("NevetFarm.setActivity('watering')")
        assert pg.evaluate("NevetFarm.synth().playing"), "the music stopped when the activity changed"
        assert "active" in pg.get_attribute("#farm-sound", "class")
        # the party queue, played here
        pg.click("#farm-sound")
        pg.click(".fm-opt:has-text('The party queue')")
        pg.wait_for_selector(".fm-radio iframe")
        assert not pg.evaluate("NevetFarm.synth().playing")
        src = pg.get_attribute(".fm-radio iframe", "src")
        assert "mini=1" in src and "autoplay=1" in src and "Sunday Compost Session" in pg.inner_text(".fm-radio")
        assert pg.locator("#farm-nowplaying").is_hidden()
        pg.wait_for_function("typeof window.__mc === 'function'")
        pg.evaluate("window.__mc()")                                     # it ended: the queue is empty now
        pg.wait_for_function("document.querySelector('.fm-radio').innerText.indexOf('Empty') >= 0", timeout=10000)
        assert pg.locator(".fm-radio iframe").count() == 0
        # a song from Music
        pg.click("#farm-sound")
        pg.click(".fm-opt:has-text('A song from Music')")
        pg.click(".fm-song:has-text('Garden Groove')")
        pg.wait_for_selector(".fm-radio iframe")
        src = pg.get_attribute(".fm-radio iframe", "src")
        assert src.startswith("https://w.soundcloud.com/player/") and "auto_play=true" in src and pg.get_attribute(".fm-radio iframe", "height") == "20"
        pg.evaluate("NevetFarm.setActivity('harvest')")
        assert pg.locator(".fm-radio iframe").count() == 1                # it plays on
        # off, and remembered
        pg.click("#farm-sound")
        pg.click(".fm-opt:has-text('No music')")
        assert pg.locator(".fm-radio").is_hidden() and pg.locator(".fm-radio iframe").count() == 0
        pg.reload()
        pg.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.synth()", timeout=60000)
        assert "fm-armed" not in (pg.get_attribute("#farm-sound", "class") or "")
        pg.mouse.click(200, 420)
        pg.wait_for_timeout(300)
        assert not pg.evaluate("NevetFarm.synth().playing")
        # a viewer: the synth, or nothing
        guest = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
        guest.on("pageerror", lambda e: errors.append(str(e)))
        guest.goto(server + "/farm")
        guest.wait_for_function("window.NevetFarm && NevetFarm.heroes && NevetFarm.synth()", timeout=60000)
        guest.click("#farm-sound")
        assert [t.inner_text().split("\n")[0] for t in guest.locator(".fm-opt b").all()] == ["Our synth", "No music"]
        assert not errors, errors
        browser.close()
    conn = __import__("farm_db").get_conn()
    conn.execute("DELETE FROM music_queue")
    conn.execute("DELETE FROM music_items")
    conn.commit()
    conn.close()


def test_zoom_out_to_space_and_back(server):
    """Zoom out and keep going: over the farm (birds, a balloon, the land all round), into the clouds, then space at
    the real size (above the clouds, the dark sky, the edge of space, the space station's height), Planet Nevet with
    the Nevets on it, the Moon, the planets, the Solar System, the nearest stars and the Milky Way. 🚀 goes a level
    further, ⤓ Farm comes home, and the Space tool flies straight out to Planet Nevet. Guests can go too."""
    errors = []
    others = [{"name": "Haifa Garden", "lat": 32.8, "lng": 35.0}, {"name": "Berlin Allotment", "lat": 52.5, "lng": 13.4}]
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(args=GL)
        ctx = browser.new_context(viewport={"width": 390, "height": 800})
        # (two other Nevets on the planet: the network will share where Nevets are; here the page is told directly)
        ctx.add_init_script("Object.defineProperty(window, 'NEVET_FARM', { configurable: true, get: function () { return this.__nf; },"
                            " set: function (v) { if (v && v.space) v.space.nodes = %s; this.__nf = v; } });" % json.dumps(others))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(server + "/login")
        pg.fill("input[name=name]", "Dana") if pg.locator("input[name=name]").is_visible() else \
            pg.locator(".picker-hero[data-name='Dana']").first.click()
        pg.fill("input[name=password]", PASSWORD)
        pg.locator("button[type=submit]").first.click()
        pg.wait_for_url(lambda u: "/login" not in u)
        pg.goto(server + "/farm")
        pg.wait_for_function("window.NevetFarm && NevetFarm.heroes && window.NevetSpace && window.NevetLand", timeout=60000)
        pg.evaluate("NevetFarm.setActivity('harvest'); NevetFarm.controls.autoRotate = false")
        assert pg.evaluate("NevetFarm.controls.maxDistance") == pg.evaluate("NevetSpace.MAX")
        assert pg.locator("#farm-space-hud").is_hidden() and pg.locator("#farm-veil").is_hidden()
        s = pg.evaluate("NevetFarm.space(240)")                         # just past the farm: a hint to keep going
        assert not s["on"] and "Up, up and away" in pg.inner_text("#farm-space-hud")
        assert s["land"] and s["air"]                                    # (the land all round, the birds and clouds: made now)
        # every level, in order: the first two are still the farm, the rest are space
        for lv in pg.evaluate("NevetSpace.levels"):
            s = pg.evaluate(f"NevetFarm.space(NevetSpace.distFor('{lv}'))")
            assert s["level"] == lv, (lv, s)
            assert s["on"] == (lv not in ("over", "clouds")), (lv, s)
            pg.wait_for_timeout(50)
            assert s["label"] == pg.inner_text("#farm-space-hud .fsh-words b")
        assert pg.locator(".fsh-out").is_hidden()                       # the Milky Way: as far as it goes
        s = pg.evaluate("NevetFarm.space(NevetSpace.distFor('clouds'))")   # inside the clouds: the farm hands over
        assert s["veil"] > 0.3 and not s["on"]
        s = pg.evaluate("NevetFarm.space(NevetSpace.distFor('high'))")
        assert s["on"] and 5 < s["alt"] < 15 and "km up" in pg.inner_text("#farm-space-hud small")   # (the real height)
        s = pg.evaluate("NevetFarm.space(NevetSpace.distFor('edge'))")
        assert 80 < s["alt"] < 250
        s = pg.evaluate("NevetFarm.space(NevetSpace.distFor('planet'))")
        assert s["nodes"] == 3 and "Home of every Nevet" in pg.inner_text("#farm-space-hud small")
        # 🚀: one level further
        pg.click(".fsh-out")
        pg.wait_for_function("NevetFarm.space().level === 'moon' && !NevetFarm.space().gliding", timeout=30000)
        # ⤓ Farm: all the way home
        pg.click(".fsh-home")
        pg.wait_for_function("!NevetFarm.space().on && NevetFarm.space().dist < 250 && !NevetFarm.space().gliding", timeout=30000)
        pg.wait_for_function("document.getElementById('farm-space-hud').hidden && document.getElementById('farm-veil').hidden", timeout=10000)
        # the Space tool: straight out to Planet Nevet
        if pg.locator(".farm-tools-btn").is_visible():                  # (on a phone it's in the ⋯ menu)
            pg.click(".farm-tools-btn")
        pg.click("#farm-space")
        pg.wait_for_function("NevetFarm.space().level === 'planet' && !NevetFarm.space().gliding", timeout=40000)
        # a guest can fly out too (and sees this Nevet on the planet)
        guest = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
        guest.on("pageerror", lambda e: errors.append(str(e)))
        guest.goto(server + "/farm")
        guest.wait_for_function("window.NevetFarm && NevetFarm.heroes && window.NevetSpace", timeout=60000)
        g = guest.evaluate("NevetFarm.space(NevetSpace.distFor('galaxy'))")
        assert g["level"] == "galaxy" and g["on"]
        assert not errors, errors
        browser.close()

def SEED_ID(name):
    from conftest import SEED
    return SEED["ids"][name]
