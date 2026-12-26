"""Plots & Sprouts (plots.py): rent, whole colours, growing evenly, auctions, debts, going broke, trades, the mud, the
computer's players, and a game over the API."""
import pytest

import plots as P
import tables

H = {"X-CSRF-Token": "test-token"}


def game(n=2, **own):
    """A game where player 0 is to play; own: p0=[plots], p1=[plots]."""
    st = P.new(list(range(n)))
    st["turn"] = 0
    for who, ks in own.items():
        for k in ks:
            st["plots"][str(k)] = {"by": int(who[1:]), "lvl": 0, "lent": False}
    return st


def dice(monkeypatch, *rolls):
    left = [list(r) for r in rolls]
    monkeypatch.setattr(P, "_roll", lambda: left.pop(0))


def test_the_board():
    assert len(P.BOARD) == 32 and len(P.OWNABLE) == 24
    assert [P.BOARD[k]["kind"] for k in (0, 8, 16, 24)] == ["gate", "mud", "rest", "splash"]
    assert all(P.BOARD[k]["group"] in P.GROUPS for k in P.OWNABLE if P.BOARD[k]["kind"] == "plot")
    assert all(0 <= c[1]["to"] < 32 for c in P.CARDS if "to" in c[1])


def test_buying_and_rent(monkeypatch):
    dice(monkeypatch, (1, 2), (1, 2))
    st = P.play(game(), 0, "roll", {})
    assert st["phase"] == "buy" and P.options(st, 0)["can"][:2] == ["buy", "auction"]
    with pytest.raises(ValueError):
        P.play(st, 1, "roll", {})
    st = P.play(P.play(st, 0, "buy", {}), 0, "end", {})
    assert st["players"][0]["cash"] == 1440 and st["turn"] == 1
    st = P.play(st, 1, "roll", {})
    assert [p["cash"] for p in st["players"]] == [1446, 1494] and st["phase"] == "act"


def test_whole_colours_and_even_growing():
    st = game(p0=[1, 3], p1=[5])
    assert P.rent(st, 1) == 12 and P.rent(st, 5) == 10
    st = P.play(st, 0, "grow", {"plot": 1})
    assert P.rent(st, 1) == 24 and P.rent(st, 3) == 12 and st["players"][0]["cash"] == 1450
    with pytest.raises(ValueError):
        P.play(st, 0, "grow", {"plot": 1})                                 # evenly
    with pytest.raises(ValueError):
        P.play(st, 0, "lend", {"plot": 3})                                 # not while the colour has sprouts
    with pytest.raises(ValueError):
        P.play(st, 0, "trade", {"to": 1, "give": [3], "get": [5]})
    st = P.play(P.play(st, 0, "cut", {"plot": 1}), 0, "lend", {"plot": 1})
    assert st["players"][0]["cash"] == 1505 and P.rent(st, 1) == 0
    assert P.play(st, 0, "back", {"plot": 1})["players"][0]["cash"] == 1472
    assert P.rent(game(p1=[4, 12, 20]), 4) == 100 and P.rent(game(p1=[10, 26]), 10, [3, 4]) == 70


def test_auction(monkeypatch):
    dice(monkeypatch, (1, 2))
    st = P.play(P.play(game(3), 0, "roll", {}), 0, "auction", {})
    st = P.play(st, 1, "bid", {"amount": 20})
    for bad in (20, 5000):
        with pytest.raises(ValueError):
            P.play(st, 2, "bid", {"amount": bad})
    st = P.play(P.play(P.play(st, 2, "pass", {}), 0, "bid", {"amount": 30}), 1, "pass", {})
    assert st["auction"] is None and st["plots"]["3"]["by"] == 0 and st["players"][0]["cash"] == 1470 and st["phase"] == "act"


def test_debt_and_going_broke(monkeypatch):
    dice(monkeypatch, (1, 2), (1, 2))
    st = game(3, p0=[9], p1=[1, 3])
    st["plots"]["3"]["lvl"] = 5
    st["players"][0]["cash"] = 200
    st = P.play(st, 0, "roll", {})                                         # 228 for a big tree
    assert st["phase"] == "debt" and "settle" not in P.options(st, 0)["can"]
    paid = P.play(P.play(st, 0, "lend", {"plot": 9}), 0, "settle", {})
    assert paid["players"][0]["cash"] == 42 and paid["players"][1]["cash"] == 1728 and paid["phase"] == "act"
    st = P.play(st, 0, "giveup", {})
    assert st["players"][0]["out"] and st["plots"]["9"]["by"] == 1 and st["players"][1]["cash"] == 1700 and st["turn"] == 1
    st["turn"], st["phase"], st["debt"] = 2, "debt", {"amount": 9999, "to": 1}
    st = P.play(st, 2, "giveup", {})
    assert st["over"] and P.results(st) == {0: "loss", 1: "win", 2: "loss"}


def test_trades():
    st = game(p0=[1, 9], p1=[3])
    st = P.play(st, 0, "trade", {"to": 1, "give": [9], "get": [3], "pay": 50})
    assert P.waiting(st) == [1]
    with pytest.raises(ValueError):
        P.play(st, 0, "roll", {})
    assert P.play(st, 1, "decline", {})["plots"]["3"]["by"] == 1
    st = P.play(st, 1, "accept", {})
    assert P.whole(st, 1) == 0 and st["plots"]["9"]["by"] == 1 and [p["cash"] for p in st["players"]] == [1450, 1550]
    for bad in ({"to": 0, "pay": 5}, {"to": 1}, {"to": 1, "give": [9], "pay": 5}, {"to": 1, "pay": 99999}, {"to": 1, "pay": -5, "ask": 5}):
        with pytest.raises(ValueError):
            P.play(st, 0, "trade", bad)


def test_the_mud(monkeypatch):
    dice(monkeypatch, (1, 1), (2, 2), (5, 5))
    st = game(p0=list(P.OWNABLE))
    st["players"][0]["at"] = 16
    monkeypatch.setattr(P, "CARDS", [("Nothing.", {"cash": 1})])
    st["pile"] = [0] * 9
    for _ in range(3):
        st = P.play(st, 0, "roll", {})
    assert st["players"][0]["at"] == P.MUD and st["players"][0]["mud"] == 1 and st["phase"] == "act"      # three doubles
    st["phase"] = "roll"
    assert {"fee", "roll"} <= set(P.options(st, 0)["can"])
    dice(monkeypatch, (1, 2), (1, 2), (1, 3))
    for _ in range(3):
        st = dict(P.play(st, 0, "roll", {}), phase="roll")
    assert st["players"][0]["mud"] == 0 and st["players"][0]["at"] == 12                                   # pulled out the third time
    # too poor to be pulled out: raise it, pay, and the square still counts
    dice(monkeypatch, (1, 2))
    st = game(p0=[1])
    st["players"][0].update(at=P.MUD, mud=3, cash=30)
    st = P.play(st, 0, "roll", {})
    assert st["phase"] == "debt"
    st = P.play(P.play(st, 0, "lend", {"plot": 1}), 0, "settle", {})
    assert st["phase"] == "buy" and st["players"][0]["cash"] == 10


def test_the_computer_finishes_its_games():
    for g in range(12):
        st = P.new([], {s: s % 5 for s in range(2 + g % 5)}, ("short", "full")[g % 2])
        while not st["over"]:
            st = P.bot_step(st)
            assert all(p["cash"] >= 0 for p in st["players"]) and st["steps"] < 20000
        assert st["winner"] is not None


def test_a_whole_game_through_the_api(member, monkeypatch):
    monkeypatch.setattr(tables, "BOT_S", 0)
    url = member.post("/games", data={"game": "plots", "mode": "short", "bots": "2", "_csrf": "test-token"}).headers["Location"]
    api = "/api/tables/" + url.rsplit("/", 1)[1]
    assert b"NEVET_BOARD" in member.get(url).data and "Continue" in member.get("/games").get_data(as_text=True)
    for _ in range(4000):
        v = member.get(api).get_json()
        if v["status"] == "over":
            break
        o = v["table"]["options"]
        if not o["turn"]:
            continue
        a = next(x for x in ("decline", "buy", "settle", "roll", "pass", "auction", "end", "giveup") if x in o["can"])
        assert member.post(api, json={"action": a}, headers=H).status_code == 200
    assert v["status"] == "over" and v["table"]["over"]
    assert "won" in member.get("/games").get_data(as_text=True)
    assert member.post(api, json={"action": "roll"}, headers=H).status_code == 400
