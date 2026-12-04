"""The Nevet network (network.py): Nevets that send to and receive from each other, and heroes shared across them.

Most tests run several Nevets in this one process, each with its own database (switched in and out), and pass their
calls straight to each other's /api/net/sync handler. The last one starts a second Nevet as a real server."""
import contextlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from conftest import PASSWORD, ROOT, SEED

import auth
import cards
import farm_db
import heroes
import network


class Site:
    """Another Nevet: its own database (and so its own key), a name, and an address if it can be reached."""

    def __init__(self, name, url=""):
        self.name, self.url, self.down = name, url, False
        self.db = Path(tempfile.mkdtemp(prefix="nevet-net-")) / "farm.db"
        with self.at():
            farm_db.get_conn().close()
            cards.set_site_name(name)
            if url:
                farm_db.set_setting("net_url", url)
            self.key = network.my_key()

    @contextlib.contextmanager
    def at(self):
        old = farm_db.DB_PATH
        farm_db.DB_PATH = self.db
        try:
            yield self
        finally:
            farm_db.DB_PATH = old

    def do(self, fn, *a, **k):
        with self.at():
            return fn(*a, **k)

    def hero(self, name, share=True, password=True, same_look=False):
        with self.at():
            cls, look = heroes.default_appearance(name)
            gid = farm_db.create_hero(name, cls, json.dumps(look), auth.hash_password(PASSWORD) if password else None)
            farm_db.get_conn().execute("UPDATE growers SET joined_at = '2026-01-01T09:00:00' WHERE id = ?", (gid,)).connection.commit()
            if share:
                network.set_sharing(gid, True, same_look)
            return gid

    def link_to(self, other):
        """This Nevet's admin enters the other's invite code."""
        code = other.do(network.make_invite, 1, "")["code"]
        info, err = self.do(network.read_invite, code)
        assert not err, err
        return self.do(network.accept, info, 1)

    def names(self):
        return sorted(h["name"] for h in self.do(network.remote_heroes))


@pytest.fixture
def net(monkeypatch):
    """Makes Nevets; a call to an address goes straight to that Nevet's handler (unless it's down)."""
    monkeypatch.delenv("NEVET_PUBLIC_URL", raising=False)
    by_url = {}

    def call(to, body, url):
        site = by_url.get(url)
        if not site or site.down:
            raise ConnectionError("couldn't reach it")
        with site.at():
            answer, status = network.handle(json.loads(json.dumps(body)))
        if status != 200:
            raise ConnectionError(answer.get("error"))
        return json.loads(json.dumps(answer))

    monkeypatch.setattr(network, "transport", call)

    def make(name, url=""):
        s = Site(name, url)
        if url:
            by_url[url] = s
        return s
    return make


def test_two_nevets_send_and_receive_even_when_one_cant_be_reached(net):
    hill = net("Hill farm", "http://hill.test")              # can be reached
    home = net("Home garden")                                # behind home WiFi: it can only call out
    hill.hero("Omer")
    nadia = home.hero("Nadia")
    home.hero("Kiddo", password=False)                       # a child's hero (no sign-in): never shared
    home.hero("Quiet", share=False)                          # didn't choose to share
    ok, msg = home.link_to(hill)
    assert ok, msg
    assert [s["name"] for s in hill.do(network.sites)] == ["Home garden"]           # linked both ways at once
    assert hill.names() == ["Nadia"] and home.names() == ["Omer"]                   # sent and received
    # she changes her hero's look at home: it's on the hill after home's next call
    with home.at():
        row = farm_db.get_grower(nadia)
        cls, look = heroes.hero_for_row(row)
        other = next(o["id"] for c in heroes.categories() if c["id"] == "outfitColor" for o in c["options"] if o["id"] != look["outfitColor"])
        farm_db.update_hero(nadia, "Nadia", cls, json.dumps(dict(look, outfitColor=other)))
    home.do(network.sync_all)
    assert hill.do(network.remote_heroes)[0]["appearance"]["outfitColor"] == other
    # her work there too: a plant she looks after
    with home.at():
        farm_db.add_asset("plant", "Tomato", nadia)
    home.do(network.sync_all)
    assert hill.do(network.remote_heroes)[0]["passport"]["plants"] == 1
    # she stops sharing: she's gone from the hill too
    home.do(network.set_sharing, nadia, False, False)
    home.do(network.sync_all)
    assert hill.names() == []
    assert home.do(network.sync_all)[0][1]                   # (nothing new: still fine)


def test_nevets_that_cant_reach_each_other_talk_through_one_they_both_link_to(net):
    hub = net("Village hub", "http://hub.test")
    a, c, d = net("Garden A"), net("Garden C"), net("Stranger D")
    for s in (a, c, d):
        assert s.link_to(hub)[0]
    a.hero("Ayala")
    c.hero("Carmel")
    d.hero("Dov")
    hub.hero("Hagit")
    ok, msg = c.link_to(a)                                   # neither can be reached: linked on C's side for now
    assert not ok and "Garden A" in msg
    for s in (a, c, a, c, d, a):
        s.do(network.sync_all)
    assert [x["name"] for x in a.do(network.sites)] == ["Garden C", "Village hub"]   # C's hello came through the hub
    assert a.names() == ["Carmel", "Hagit"] and c.names() == ["Ayala", "Hagit"]
    assert d.names() == ["Hagit"]                            # the hub only carries a feed to the Nevets its maker linked
    assert hub.names() == ["Ayala", "Carmel", "Dov"]
    # A unlinks C: the hub stops carrying A's feed to C (and C's to A)
    a.do(network.unlink, c.key)
    for s in (a, c, a, c):
        s.do(network.sync_all)
    assert a.names() == ["Hagit"]


def test_the_same_hero_on_two_nevets_stays_the_same(net):
    hill, home = net("Hill farm", "http://hill.test"), net("Home garden")
    assert home.link_to(hill)[0]
    dana_h = hill.hero("Dana", same_look=True)
    dana_m = home.hero("Dana", same_look=True)
    home.do(network.sync_all)
    there = next(h for h in hill.do(network.remote_heroes) if h["name"] == "Dana")
    assert hill.do(network.claim, dana_h, there["site"], there["ref"])         # "that's me", on the hill
    assert not hill.do(network.my_links, dana_h)[0]["confirmed"]
    home.do(network.sync_all)
    asks = home.do(network.says_me, dana_m)
    assert [h["site_name"] for h in asks] == ["Hill farm"]                      # home: "she says she's you"
    assert home.do(network.claim, dana_m, asks[0]["site"], asks[0]["ref"])
    home.do(network.sync_all)
    assert hill.do(network.my_links, dana_h)[0]["confirmed"] and home.do(network.my_links, dana_m)[0]["confirmed"]
    pp = hill.do(network.passports, dana_h)
    assert pp and pp[0]["home"] == "Home garden" and pp[0]["live"]
    # she changes her look at home: the hill puts it on her by itself, and it doesn't bounce back and forth
    with home.at():
        cls, look = heroes.hero_for_row(farm_db.get_grower(dana_m))
        other = next(o["id"] for c in heroes.categories() if c["id"] == "outfitColor" for o in c["options"] if o["id"] != look["outfitColor"])
        farm_db.update_hero(dana_m, "Dana", cls, json.dumps(dict(look, outfitColor=other)))
        at_home = farm_db.get_grower(dana_m)["look_at"]
    home.do(network.sync_all)
    with hill.at():
        row = farm_db.get_grower(dana_h)
        assert json.loads(row["appearance"])["outfitColor"] == other and row["look_at"] == at_home
    home.do(network.sync_all)
    home.do(network.sync_all)
    assert home.do(lambda: farm_db.get_grower(dana_m)["look_at"]) == at_home
    # a claim nobody confirms stays unconfirmed, and can be taken back
    home.do(network.unclaim, dana_m, hill.key)
    home.do(network.sync_all)
    assert not hill.do(network.my_links, dana_h)[0]["confirmed"] and not hill.do(network.passports, dana_h)


def test_only_linked_nevets_get_in_and_nothing_can_be_changed_on_the_way(net):
    hill, home, evil = net("Hill farm", "http://hill.test"), net("Home garden"), net("Evil")
    assert home.link_to(hill)[0]
    home.hero("Nadia")
    home.do(network.sync_all)

    def call(site, to, entries=(), **extra):
        with site.at():
            conn = farm_db.get_conn()
            body = network._message(conn, to, dict({"entries": list(entries)}, **extra))
            conn.close()
            return network._sign(body)

    ans, status = hill.do(network.handle, call(evil, hill.key))
    assert status == 403                                     # not linked
    req = call(home, hill.key)
    req["have"] = {"x": 1}                                   # changed after it was signed
    assert hill.do(network.handle, req)[1] == 401
    assert hill.do(network.handle, call(home, evil.key))[1] == 400            # meant for another Nevet
    # an entry changed on the way (by a Nevet in the middle, say) is dropped
    with home.at():
        conn = farm_db.get_conn()
        e = next(x for x in network._entries_for(conn, hill.key, {}) if x["kind"] == "hero")
        conn.close()
    e["seq"] += 100
    e["body"]["name"] = "Mallory"
    assert hill.do(network.handle, call(home, hill.key, [e]))[1] == 200
    assert hill.names() == ["Nadia"]
    # an invite code works for one Nevet only, and not after it's used
    code = hill.do(network.make_invite, 1, "")["code"]
    other = net("Other")
    info, _ = other.do(network.read_invite, code)
    assert other.do(network.accept, info, 1)[0]
    info, _ = evil.do(network.read_invite, code)
    ok, msg = evil.do(network.accept, info, 1)
    assert not ok and "isn't linked" in msg
    assert "Evil" not in [s["name"] for s in hill.do(network.sites)]
    # a changed or broken code isn't accepted
    assert hill.do(network.read_invite, code[:-6] + "AAAAAA")[1]
    assert hill.do(network.read_invite, "hello")[1]
    assert hill.do(network.read_invite, hill.do(network.make_invite, 1, "")["code"])[1] == "That's this Nevet's own invite code."
    # blocked: it can't come back with a fresh code made before
    code = hill.do(network.make_invite, 1, "")["code"]
    hill.do(network.unlink, other.key, block=True)
    other.do(network.accept, other.do(network.read_invite, code)[0], 1)
    assert [s["status"] for s in hill.do(network.sites) if s["name"] == "Other"] == ["blocked"]


def test_the_network_page(app, member, admin, guest, net):
    assert guest.get("/network").status_code == 302                         # visitors: no
    page = member.get("/network").get_data(as_text=True)
    assert "Your hero on the network" in page and "Make an invite code" not in page
    assert member.post("/network", data={"action": "invite", "_csrf": "test-token"}).status_code == 403
    page = admin.post("/network", data={"action": "invite", "_csrf": "test-token"}).get_data(as_text=True)
    assert "NEVETLINK1:" in page and "<svg" in page
    page = admin.post("/network", data={"action": "settings", "url": "ftp://x", "_csrf": "test-token"}).get_data(as_text=True)
    assert "must start with http" in page
    # an admin enters another Nevet's code; its hero shows up; a member says "that's me"
    valley = net("Valley farm", "http://valley.test")
    valley.hero("Dana")
    code = valley.do(network.make_invite, 1, "")["code"]
    page = admin.post("/network", data={"action": "join", "code": code, "_csrf": "test-token"}).get_data(as_text=True)
    assert "Linked with Valley farm" in page and "Valley farm" in page
    r = member.post("/network", data={"action": "share", "share": "on", "same_look": "on", "_csrf": "test-token"})
    assert network.sharing(SEED["ids"]["Dana"]) == {"share": True, "same_look": True, "can": True}
    there = network.remote_heroes()[0]
    member.post("/network", data={"action": "claim", "site": there["site"], "ref": there["ref"], "_csrf": "test-token"})
    assert network.my_links(SEED["ids"]["Dana"])[0]["site_name"] == "Valley farm"
    network.sync_all()
    assert valley.names() == sorted(["Dana"] + [n for n in ("Michael",) if network.sharing(SEED["ids"][n])["share"]])
    page = member.get("/network").get_data(as_text=True)
    assert "You on other Nevets" in page and "Waiting" in page
    page = admin.post("/network", data={"action": "unlink", "key": valley.key, "_csrf": "test-token"}).get_data(as_text=True)
    assert "Unlinked" in page and network.remote_heroes() == []
    member.post("/network", data={"action": "share", "_csrf": "test-token"})                    # (back as it was)
    assert network.sharing(SEED["ids"]["Dana"])["share"] is False


def test_a_real_second_nevet_over_http(monkeypatch):
    """A second Nevet running as its own server: this one links with it, sends and receives over real HTTP."""
    monkeypatch.delenv("NEVET_PUBLIC_URL", raising=False)
    data = Path(tempfile.mkdtemp(prefix="nevet-far-"))
    proc = subprocess.Popen([sys.executable, str(ROOT / "tests" / "net_site.py"), str(data)], stdout=subprocess.PIPE, text=True)
    try:
        far = json.loads(proc.stdout.readline())
        info, err = network.read_invite(far["code"])
        assert not err and info["name"] == "Faraway garden"
        ok, msg = network.accept(info, SEED["ids"]["Michael"])
        assert ok, msg
        assert [h["name"] for h in network.remote_heroes()] == ["Yael"]
        noa = SEED["ids"]["Noa"]
        network.set_sharing(noa, True, False)
        assert network.sync_with(info["key"])[0]
        with sqlite3.connect(data / "farm.db") as db:
            got = [json.loads(b)["name"] for (b,) in db.execute("SELECT body FROM net_feed WHERE kind = 'hero' AND body IS NOT NULL "
                                                                    "AND origin = ?", (network.my_key(),))]
        assert got == ["Noa"]
    finally:
        proc.kill()
        network.set_sharing(SEED["ids"]["Noa"], False, False)
        if "info" in locals() and info:
            network.unlink(info["key"])
