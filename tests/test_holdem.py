"""Texas Hold'em (holdem.py) and its tables: hands ranked right, betting by the rules, side pots, nobody's cards
seen by anyone else, play chips that always add up, and the card games switch."""
import json
import random

import pytest

import farm_db
import holdem as H
import tables
from conftest import SEED, _client

H_ = {"X-CSRF-Token": "test-token"}


def best(cards):
    return H.best(cards.split())[0]


def test_hands_are_ranked_right():
    order = ["2h 7d 9c Jh Ks 3c 4d", "Kh Kd 9c Jh 4s 3c 2d", "Kh Kd 9c 9h 4s 3c 2d", "Kh Kd Kc 9h 4s 3c 2d",
             "Ah 2d 3c 4s 5h 9d Kc", "6h 7d 8c 9s Th 2d 2c", "Ah 3h 7h 9h Jh 2d 2c", "6h 6d 6c 2s 2h Ad Kc",
             "9h 9d 9c 9s 2h Ad Kc", "5h 6h 7h 8h 9h Ad Kc", "Ts Js Qs Ks As 2d 3c"]
    ranks = [best(c) for c in order]
    assert ranks == sorted(ranks) and len(set(r[0] for r in ranks)) == 9
    assert H.describe(ranks[4]) == "Straight, Five high" and H.describe(ranks[-1]) == "Royal flush"
    assert H.describe(ranks[7]) == "Full house, Sixes over Twos"
    assert best("Ah Kd 9c 8h 2s 3c 4d") > best("Ah Qd 9c 8h 2s 3c 4d")          # kickers count
    assert best("Ah Ad 9c 8h 2s 3c 4d") == best("As Ac 9d 8s 2c 3d 4h")          # a tie is a tie
    assert H.hint(["Ah", "Kh"], []) == "Ace and King suited" and H.hint(["Ah", "Ad"], []) == "Pair of Aces"


def stacked(monkeypatch, cards):
    """The next deck: cards in the order they're dealt (round one of hole cards, round two, burn, flop...)."""
    monkeypatch.setattr(H, "new_deck", lambda: list(reversed(cards.split())))


def test_heads_up_order_and_an_uncontested_pot(monkeypatch):
    st = H.new([0, 1])
    stacked(monkeypatch, "Ah Kd As Kc 2c 3d 4h 5s 6d 7c 8h 9s")
    st = H.start_hand(st)
    p = {q["seat"]: q for q in st["players"]}
    assert st["players"][st["dealer"]]["seat"] == 0                            # two players: the button...
    assert p[0]["bet"] == 10 and p[1]["bet"] == 20                              # ...posts the small blind
    assert st["players"][st["turn"]]["seat"] == 0                               # ...and acts first before the flop
    assert p[1]["hand"] == ["Ah", "As"] and p[0]["hand"] == ["Kd", "Kc"]       # dealt one at a time, from the big blind
    with pytest.raises(ValueError):
        H.act(st, 1, "call")                                                   # not their turn
    with pytest.raises(ValueError):
        H.act(st, 0, "check")                                                  # 10 to call
    with pytest.raises(ValueError):
        H.act(st, 0, "raise", 30)                                              # a raise is at least the big blind more
    st = H.act(st, 0, "call")
    st = H.act(st, 1, "check")
    assert st["street"] == "flop" and len(st["board"]) == 3
    assert st["players"][st["turn"]]["seat"] == 1                               # after the flop the big blind starts
    st = H.act(st, 1, "raise", 60)
    st = H.act(st, 0, "fold")
    assert st["street"] == "showdown" and st["result"]["uncontested"] and st["result"]["shown"] == {}
    assert {q["seat"]: q["chips"] for q in st["players"]} == {0: 980, 1: 1020}
    st = H.start_hand(st)
    assert st["players"][st["dealer"]]["seat"] == 1                             # the button moves


def test_side_pots(monkeypatch):
    st = H.new([0, 1, 2])
    st["players"][1]["chips"] = 100                                            # a short stack
    # dealt from seat 1 (left of the button, seat 0): 1, 2, 0, then again; burn, flop, burn, turn, burn, river
    stacked(monkeypatch, "Ah 2c 7s Ad 3d 8s Xx Kc 9d 4h Xx 5c Xx Js")
    st = H.start_hand(st)
    seat = lambda s: next(q for q in st["players"] if q["seat"] == s)
    assert seat(1)["hand"] == ["Ah", "Ad"] and seat(2)["hand"] == ["2c", "3d"]
    st = H.act(st, 0, "raise", 300)                                            # the button raises
    st = H.act(st, 1, "allin")                                                 # aces, all in for 100
    st = H.act(st, 2, "call")
    for _ in range(3):
        cur = st["players"][st["turn"]]["seat"]
        st = H.act(st, cur, "check")
        cur = st["players"][st["turn"]]["seat"]
        st = H.act(st, cur, "check")
    assert st["street"] == "showdown"
    pots = st["result"]["pots"]
    assert pots[0] == {"amount": 300, "winners": [1], "hand": "Pair of Aces"}    # the main pot: aces
    assert pots[1]["amount"] == 400 and pots[1]["winners"] == [0]                # the side pot between the other two
    assert sum(q["chips"] for q in st["players"]) == 2100
    assert seat(1)["chips"] == 300 and seat(0)["chips"] == 1100 and seat(2)["chips"] == 700


def test_chips_always_add_up():
    rnd = random.Random(7)
    for _ in range(60):
        st = H.new([0, 3, 4, 6][:rnd.randint(2, 4)])
        total = sum(p["chips"] for p in st["players"])
        for _h in range(60):
            if st["winner"] is not None:
                break
            st = H.start_hand(st)
            while st["street"] != "showdown":
                seat = st["players"][st["turn"]]["seat"]
                o = H.options(st, seat)
                a = rnd.choice(["fold", "call", "call", "check", "raise", "allin"])
                try:
                    st = H.act(st, seat, a, rnd.randint(o["min_to"], o["max_to"]) if a == "raise" else None)
                except ValueError:
                    st = H.act(st, seat, "call")
            assert sum(p["chips"] for p in st["players"]) == total


def test_a_table_through_the_api(app, member, admin):
    michael, dana, yoav = (SEED["ids"][n] for n in ("Michael", "Dana", "Yoav"))
    r = admin.post("/games", data={"game": "holdem", "sit": "0", "_csrf": "test-token"})
    tid = int(r.headers["Location"].rsplit("/", 1)[1])
    yo = _client(app, yoav)
    assert admin.post(f"/api/tables/{tid}", json={"action": "start"}, headers=H_).status_code == 400   # one player
    assert member.post(f"/api/tables/{tid}", json={"action": "sit", "seat": 3}, headers=H_).status_code == 200
    assert member.post(f"/api/tables/{tid}", json={"action": "sit", "seat": 4}, headers=H_).status_code == 400   # one seat each
    yo.post(f"/api/tables/{tid}", json={"action": "sit", "seat": 5}, headers=H_)
    v = admin.post(f"/api/tables/{tid}", json={"action": "start"}, headers=H_).get_json()
    assert v["status"] == "playing" and len(v["table"]["hand"]) == 2
    mine, theirs = v["table"]["hand"], member.get(f"/api/tables/{tid}").get_json()["table"]["hand"]
    screen = admin.get(f"/api/tables/{tid}?screen=1")
    assert "hand" not in screen.get_json()["table"] and not any(f'"{c}"' in screen.get_data(as_text=True) for c in mine + theirs)   # the table screen: nobody's cards
    assert not any(f'"{c}"' in member.get(f"/api/tables/{tid}").get_data(as_text=True) for c in mine)   # nor anyone else's phone
    page = admin.get(f"/games/{tid}/screen").get_data(as_text=True)
    assert "NEVET_TABLE" in page and not any(f'"{c}"' in page for c in mine)
    # play the hand out: everyone calls or checks to the end
    for _ in range(20):
        v = admin.get(f"/api/tables/{tid}").get_json()["table"]
        if v["street"] == "showdown":
            break
        c = {michael: admin, dana: member, yoav: yo}[{0: michael, 3: dana, 5: yoav}[v["turn"]]]
        r = c.post(f"/api/tables/{tid}", json={"action": "call"}, headers=H_)
        assert r.status_code == 200, r.get_json()
    v = admin.get(f"/api/tables/{tid}?screen=1").get_json()["table"]
    assert v["street"] == "showdown" and len(v["shown"]) == 3 and len(v["board"]) == 5          # the showdown: all shown
    assert sum(p["chips"] for p in v["players"]) == 3000
    v = member.post(f"/api/tables/{tid}", json={"action": "next"}, headers=H_).get_json()
    assert v["table"]["hand_no"] == 2
    # someone walks away: whoever set it up can fold for them (after a while)
    turn = v["table"]["turn"]
    assert admin.post(f"/api/tables/{tid}", json={"action": "fold_for"}, headers=H_).status_code == 400
    t = tables.get(tid)
    st = t["state"]
    st["at"] = "2020-01-01T00:00:00"
    conn = farm_db.get_conn()
    conn.execute("UPDATE game_tables SET state = ? WHERE id = ?", (json.dumps(st), tid))
    conn.commit()
    conn.close()
    v = admin.post(f"/api/tables/{tid}", json={"action": "fold_for"}, headers=H_).get_json()
    assert v["table"]["turn"] != turn
    # everyone else leaves: the last one wins the game
    for c in (member, yo):
        c.post(f"/api/tables/{tid}", json={"action": "leave"}, headers=H_)
    v = admin.get(f"/api/tables/{tid}").get_json()
    assert v["status"] == "over" and v["table"]["winner"] == 0
    assert {r["game"]: r["win"] for r in tables.record(michael)}["holdem"] >= 1


def test_the_card_games_switch(app, admin, member):
    noa = _client(app, SEED["ids"]["Noa"])
    assert member.post("/games", data={"action": "cards_mode", "cards_mode": "off", "_csrf": "test-token"}).status_code == 403
    admin.post("/games", data={"action": "cards_mode", "cards_mode": "off", "_csrf": "test-token"})
    page = noa.post("/games", data={"game": "holdem", "sit": "0", "_csrf": "test-token"}).get_data(as_text=True)
    assert "Card games are off here." in page and 'value="holdem"' not in noa.get("/games").get_data(as_text=True)
    admin.post("/games", data={"action": "cards_mode", "cards_mode": "adults", "_csrf": "test-token"})
    farm_db.add_relationship(SEED["ids"]["Dana"], SEED["ids"]["Noa"], "parent")            # Noa is Dana's child
    try:
        assert "for grown-ups" in noa.post("/games", data={"game": "holdem", "sit": "0", "_csrf": "test-token"}).get_data(as_text=True)
        r = member.post("/games", data={"game": "holdem", "sit": "0", "_csrf": "test-token"})
        tid = int(r.headers["Location"].rsplit("/", 1)[1])
        assert noa.post(f"/api/tables/{tid}", json={"action": "sit", "seat": 1}, headers=H_).status_code == 400
        member.post(f"/api/tables/{tid}", json={"action": "cancel"}, headers=H_)
    finally:
        conn = farm_db.get_conn()
        conn.execute("DELETE FROM relationships WHERE a_id = ? AND b_id = ? AND kind = 'parent'", (SEED["ids"]["Dana"], SEED["ids"]["Noa"]))
        conn.commit()
        conn.close()
        admin.post("/games", data={"action": "cards_mode", "cards_mode": "all", "_csrf": "test-token"})
