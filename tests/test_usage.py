"""Time on Nevet (usage.py, /api/time, /numbers): counted where it was spent, checked, guests nameless, hero looks
without the looker, your own numbers for you, everyone's for admins, and gone with a deleted hero."""
import json

import pytest

import farm_db
import leaderboards
import usage
from conftest import SEED

H = {"X-CSRF-Token": "test-token"}


@pytest.fixture(autouse=True)
def fresh():
    def wipe():
        conn = farm_db.get_conn()
        for t in ("screen_time", "screen_hours", "hero_looks", "usage_marks"):
            conn.execute(f"DELETE FROM {t}")
        conn.commit()
        conn.close()
    wipe()
    usage._guest_seen.clear()
    yield
    wipe()


def rows(sql, args=()):
    conn = farm_db.get_conn()
    out = [tuple(r) for r in conn.execute(sql, args)]
    conn.close()
    return out


def test_time_is_counted_where_it_was_spent(member):
    dana = SEED["ids"]["Dana"]
    r = member.post("/api/time", json={"t": {"farm": 40, "farm.party": 30, "farm.space": 70, "brain": 20, "bogus": 99, "farm.nope": 5},
                                       "v": {"farm": 1, "brain": 9}, "m": {"space": {"n": 1, "best": 6}, "nope": {"n": 3}}}, headers=H)
    assert r.status_code == 200 and r.get_json()["added"] == 60
    got = dict((p, (s, v)) for _, _, p, s, v in rows("SELECT day, grower_id, place, seconds, visits FROM screen_time WHERE grower_id = ?", (dana,)))
    assert got == {"farm": (40, 1), "farm.party": (30, 0), "farm.space": (40, 0), "brain": (20, 5)}   # (a part no more than the farm)
    assert rows("SELECT SUM(seconds) FROM screen_hours") == [(60,)]
    assert rows("SELECT mark, count, best FROM usage_marks WHERE grower_id = ?", (dana,)) == [("space", 1, 6)]
    member.post("/api/time", json={"t": {"farm": 10}, "m": {"space": {"best": 3}}}, headers=H)      # (best stays the best)
    assert rows("SELECT seconds FROM screen_time WHERE grower_id = ? AND place = 'farm'", (dana,)) == [(50,)]
    assert rows("SELECT count, best FROM usage_marks WHERE grower_id = ?", (dana,)) == [(1, 6)]
    # one report can't hold more than a report can: scaled down
    member.post("/api/time", json={"t": {"map": 5000, "music": 5000}}, headers=H)
    assert sum(s for (s,) in rows("SELECT seconds FROM screen_time WHERE place IN ('map', 'music')")) <= usage.MAX_REPORT
    # and nothing at all without the page's token
    assert member.post("/api/time", json={"t": {"farm": 10}}).status_code == 400


def test_a_page_being_put_away_sends_a_form(member):
    r = member.post("/api/time", data={"_csrf": "test-token", "data": json.dumps({"t": {"heroes": 12}})})
    assert r.status_code == 200 and r.get_json()["added"] == 12


def test_guests_are_counted_together_without_names(guest):
    r = guest.post("/api/time", json={"t": {"farm": 30}, "h": {str(SEED["ids"]["Dana"]): 30}, "m": {"space": {"n": 1}}})
    assert r.status_code == 200 and r.get_json()["added"] == 30
    assert guest.post("/api/time", json={"t": {"farm": 30}}).status_code == 429        # (one report every few seconds)
    assert rows("SELECT grower_id, place, seconds FROM screen_time") == [(0, "farm", 30)]
    assert rows("SELECT * FROM hero_looks") == [] and rows("SELECT * FROM usage_marks") == []   # (no looks, no moments)


def test_looking_at_a_hero_counts_for_them_not_who_looked(member):
    noa, dana = SEED["ids"]["Noa"], SEED["ids"]["Dana"]
    member.get(f"/growers/{noa}")
    member.get(f"/growers/{dana}")                      # (your own page isn't someone looking at you)
    member.post("/api/time", json={"t": {"heroes": 25}, "h": {str(noa): 25, str(dana): 25, "99999": 5}}, headers=H)
    assert rows("SELECT hero_id, seconds, visits FROM hero_looks") == [(noa, 25, 1)]


def test_the_page_tells_the_timer_where_it_is(member, guest):
    page = member.get("/").get_data(as_text=True)
    assert 'data-place="brain"' in page and "nevet-time.js" in page and 'data-csrf="test-token"' in page
    page = member.get(f"/growers/{SEED['ids']['Noa']}").get_data(as_text=True)
    assert 'data-place="heroes"' in page and f'data-hero="{SEED["ids"]["Noa"]}"' in page
    assert 'data-place="farm"' in member.get("/farm").get_data(as_text=True)
    assert 'data-place="brain"' in guest.get("/").get_data(as_text=True)
    assert "data-place" not in guest.get("/login").get_data(as_text=True)


def test_numbers_for_you_and_everyone_for_admins(member, admin, guest):
    dana = SEED["ids"]["Dana"]
    member.post("/api/time", json={"t": {"farm": 600, "farm.party": 400, "brain": 120, "heroes": 60}}, headers=H)
    guest.post("/api/time", json={"t": {"farm": 90}})
    s = usage.summary(7, dana, admin=True)
    assert s["total"] == 870 and s["people"] == 1 and s["guests"] == 90 and s["farm"] == 690
    assert s["places"][0]["key"] == "farm" and s["farm_parts"][0]["key"] == "party"
    assert s["me"]["total"] == 780 and s["me"]["days_on"] == 1 and s["me"]["streak"] == 1
    assert [p["name"] for p in s["everyone"]] == ["Dana", "Guests"]
    page = member.get("/numbers?period=7").get_data(as_text=True)
    assert "Nevet in numbers" in page and "13 min" in page and "Your time" in page and "Everyone's time" not in page
    page = admin.get("/numbers").get_data(as_text=True)
    assert "Everyone's time" in page and "Guests" in page
    assert guest.get("/numbers").status_code == 302                           # (members only)
    mine = member.get(f"/growers/{dana}").get_data(as_text=True)
    assert "Your time on Nevet" in mine and "13 min" in mine
    assert "Your time on Nevet" not in member.get(f"/growers/{SEED['ids']['Noa']}").get_data(as_text=True)
    assert usage.hm(0) == "0 s" and usage.hm(59) == "59 s" and usage.hm(61) == "1 min" and usage.hm(3720) == "1 h 02 min"


def test_the_newer_parts_are_counted_from_whats_saved(admin):
    f = usage.features(30, admin=True)
    assert {"songs_played", "patterns", "chess", "holdem", "sales", "sales_cents", "events", "scans", "joined", "linked"} <= set(f)
    assert "sales_cents" not in usage.features(30)


def test_a_deleted_hero_takes_their_numbers(admin):
    conn = farm_db.get_conn()
    gid = conn.execute("INSERT INTO growers (name, joined_at) VALUES ('Temp Timer', '2026-01-01')").lastrowid
    conn.commit()
    conn.close()
    usage.record(gid, {"t": {"farm": 30}, "m": {"herald": {"n": 1}}})
    usage.look_visit(gid, SEED["ids"]["Dana"])
    conn = farm_db.get_conn()
    conn.execute("UPDATE growers SET deleted_at = '2026-01-02' WHERE id = ?", (gid,))
    conn.commit()
    conn.close()
    farm_db.purge_hero(gid)
    for t, col in (("screen_time", "grower_id"), ("usage_marks", "grower_id"), ("hero_looks", "hero_id")):
        assert rows(f"SELECT COUNT(*) FROM {t} WHERE {col} = ?", (gid,)) == [(0,)]


def test_surprises_tapped_on_the_farm_are_counted_for_each_hero(member, admin, guest):
    send = lambda c, m: c.post("/api/time", json={"m": m}, headers={"X-CSRF-Token": "test-token"})
    dana, michael = SEED["ids"]["Dana"], SEED["ids"]["Michael"]
    had = {i: usage.catches(i)["total"] for i in (dana, michael)}
    send(member, {"tap.frogs": {"n": 7}, "tap.cows": {"n": 2}, "tap.dragons": {"n": 9}})
    send(member, {"tap.frogs": {"n": 99999}})                                     # (no more than fast fingers can do)
    send(admin, {"tap.bubbles": {"n": 3}})
    send(guest, {"tap.frogs": {"n": 5}})                                          # guests can play, but nobody's name is on it
    c = usage.catches(dana)
    assert c["total"] == had[dana] + 409 and {k["kind"] for k in c["kinds"]} >= {"frogs", "cows"} and c["kinds"][0]["kind"] == "frogs"
    board = member.get("/api/catches").get_json()["board"]
    assert [r["name"] for r in board if r["id"] in (dana, michael)] == ["Dana", "Michael"] and board[0]["rank"] == 1
    assert sum(r["total"] for r in board) == sum(usage.catches(r["id"])["total"] for r in board)
    assert guest.get("/api/catches").status_code != 200
    assert "Flying frogs" in member.get(f"/growers/{dana}").get_data(as_text=True)
    top = next(b for b in leaderboards.rankings(7, dana)["boards"] if b["title"] == "Top catchers")
    assert [(r["name"], r["value"]) for r in top["rows"]] == [("Dana", "409"), ("Michael", "3")] and "flying frogs" in top["rows"][0]["sub"]
    main = leaderboards.rankings(None, dana)["main"]                              # (the hero ranking is still garden work only)
    assert [p["xp"] for p in main] == sorted((p["xp"] for p in main), reverse=True)
    assert "Top catchers" in member.get("/stats").get_data(as_text=True)
    assert "Caught on the farm" in member.get("/stats").get_data(as_text=True) and "tapped away" in member.get("/numbers").get_data(as_text=True)
