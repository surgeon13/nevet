"""Durak (durak.py) and its tables: the rules, the computer's players, nobody's cards seen by anyone else, one hero
against the computer, leaving, and a game kept for later."""
import json

import pytest

import durak as D
import farm_db
import tables
from conftest import SEED, _client

H = {"X-CSRF-Token": "test-token"}


def game(*hands, trump="s", deck=(), mode="throw"):
    """A game with these hands; the first player attacks the second."""
    st = D.new(list(range(len(hands))), mode=mode)
    for p, h in zip(st["players"], hands):
        p["hand"] = h.split()
    st.update(trump=trump, deck=list(deck), attacker=0, defender=1, limit=min(6, len(hands[1].split())))
    return st


def hand(st, seat):
    return st["players"][seat]["hand"]


def test_deal():
    for n in range(2, 7):
        st = D.new(list(range(n)))
        assert all(len(p["hand"]) == 6 for p in st["players"]) and len(st["deck"]) == 36 - 6 * n
        assert len({c for p in st["players"] for c in p["hand"]} | set(st["deck"])) == 36
        trumps = [(D.value(c), p["seat"]) for p in st["players"] for c in p["hand"] if c[1] == st["trump"]]
        assert st["trump_card"][1] == st["trump"] and (not trumps or min(trumps)[1] == st["attacker"])
    for bad in ([0], list(range(7))):
        with pytest.raises(ValueError):
            D.new(bad)


def test_attack_beat_and_throw_in():
    st = game("7h 7d Kc", "8h 6s 9c", "7c Qd", deck=["Ah", "Ad", "Ac", "Tc", "Td", "Th", "9h", "9d", "9s", "8c"])
    with pytest.raises(ValueError):
        D.act(st, 2, "card", "7c")                                        # the attacker leads
    st = D.act(st, 0, "card", "7h")
    with pytest.raises(ValueError):
        D.act(st, 1, "card", "9c", 0)                                     # another suit doesn't beat it
    with pytest.raises(ValueError):
        D.act(st, 0, "card", "Kc")                                        # only ranks on the table
    st = D.act(st, 1, "card", "8h")
    assert sorted(D.waiting(st)) == [0, 2]                                # both may throw in a seven
    st = D.act(st, 2, "card", "7c")
    st = D.act(st, 1, "card", "6s")                                       # a trump beats any other suit
    st = D.act(st, 0, "done")
    assert st["gone"] == 4 and st["attacker"] == 1 and st["defender"] == 2      # all beaten: the defender attacks
    assert [len(hand(st, s)) for s in (0, 1, 2)] == [6, 2, 6]             # drawn: the attacker first, the defender last


def test_taking_and_the_limit():
    st = game("7h 7d 7c Kc", "Ts Js", "Qd Ac 6h", deck=["6c", "6d", "8d"])
    st = D.act(st, 0, "card", "7h")
    st = D.act(st, 0, "card", "7d")
    with pytest.raises(ValueError):
        D.act(st, 0, "card", "7c")                                        # the defender holds only two cards
    st = D.act(st, 1, "take")                                             # (nothing more fits, so the round ends)
    assert sorted(hand(st, 1)) == ["7d", "7h", "Js", "Ts"] and st["attacker"] == 2 and st["defender"] == 0


def test_passing_on():
    st = game("7h Kc", "7d Ac 9c", "7c Qd Qc 8d", mode="pass")
    st = D.act(st, 0, "card", "7h")
    assert D.options(st, 1)["cards"]["7d"]["pass"]
    st = D.act(st, 1, "pass", "7d")
    assert st["defender"] == 2 and st["attacker"] == 1 and len(st["table"]) == 2
    with pytest.raises(ValueError):
        D.act(st, 2, "pass", "7c")                                        # seat 0 has one card, for three attacks
    st = game("7h Kc", "7d Ac 9c", "7c Qd Qc 8d")
    st = D.act(st, 0, "card", "7h")
    with pytest.raises(ValueError):
        D.act(st, 1, "pass", "7d")                                        # not in throw-in durak


def test_the_end():
    st = game("7h", "6h 9c")
    st = D.act(st, 0, "card", "7h")
    st = D.act(st, 1, "take")
    assert st["over"] and st["durak"] == 1 and D.results(st) == {0: "win", 1: "loss"}
    st = D.act(D.act(game("7h", "8h"), 0, "card", "7h"), 1, "card", "8h")
    assert st["over"] and st["durak"] is None and D.results(st) == {0: "draw", 1: "draw"}


def test_the_computer_plays_by_the_rules():
    for g in range(150):
        st = D.new([], {s: s % 5 for s in range(2 + g % 5)}, ("throw", "pass")[g % 2])
        while not st["over"]:
            st = D.bot_step(st)
            on = [c for pair in st["table"] for c in pair if c]
            assert len(on) + sum(len(p["hand"]) for p in st["players"]) + len(st["deck"]) + st["gone"] == 36 and st["steps"] < 1000


def test_alone_against_the_computer(member, monkeypatch):
    monkeypatch.setattr(tables, "BOT_S", 0)
    r = member.post("/games", data={"game": "durak", "mode": "pass", "bots": "5", "_csrf": "test-token"})
    url = r.headers["Location"]
    api = "/api/tables/" + url.rsplit("/", 1)[1]
    assert b"Durak" in member.get(url).data
    for step in range(1500):
        v = member.get(api).get_json()
        t = v["table"]
        if v["status"] == "over":
            break
        assert len(t["players"]) == 6 and all("hand" not in p for p in t["players"])
        o = t["options"]
        if not o["turn"]:
            continue
        move = {"action": "done"} if o["done"] else {"action": "take"} if o["take"] else {"action": "card", "card": next(iter(o["cards"]))}
        for c, can in o["cards"].items():
            if can.get("beats"):
                move = {"action": "card", "card": c, "on": can["beats"][0]}
        r = member.post(api, json=move, headers=H)
        assert r.status_code == 200, r.get_json()
    assert v["status"] == "over"
    go = member.post(api, json={"action": "again"}, headers=H).get_json()["go"]
    assert go == member.post(api, json={"action": "again"}, headers=H).get_json()["go"]         # (one new game, not two)
    v = member.get("/api" + go.replace("/games/", "/tables/")).get_json()
    assert v["status"] == "playing" and len(v["seats"]) == 6 and v["mode"] == "pass"


def test_friends_at_a_table(app, admin, member):
    tid = int(admin.post("/games", data={"game": "durak", "mode": "throw", "_csrf": "test-token"}).headers["Location"].rsplit("/", 1)[1])
    api = f"/api/tables/{tid}"
    assert member.post(api, json={"action": "bots", "n": 2}, headers=H).status_code == 400        # not at the table yet
    assert member.post(api, json={"action": "sit", "seat": 1}, headers=H).status_code == 200
    assert member.post(api, json={"action": "sit", "seat": 2}, headers=H).status_code == 400      # one seat each
    admin.post(api, json={"action": "bots", "n": 1}, headers=H)
    v = admin.post(api, json={"action": "start"}, headers=H).get_json()
    assert v["status"] == "playing" and len(v["table"]["players"]) == 3
    theirs = member.get(api)
    if v["table"]["trump_card"] in v["table"]["hand"]:
        v["table"]["hand"].remove(v["table"]["trump_card"])
    table = {c for pair in theirs.get_json()["table"]["table"] for c in pair}
    assert not any(f'"{c}"' in theirs.get_data(as_text=True) for c in set(v["table"]["hand"]) - table)     # nobody else's cards
    noa = _client(app, SEED["ids"]["Noa"])                                                        # someone watching: no hands at all
    assert "hand" not in noa.get(api).get_json()["table"] and noa.post(api, json={"action": "done"}, headers=H).status_code == 400
    assert admin.post(api, json={"action": "play_for"}, headers=H).status_code == 400              # (give them time)
    member.post(api, json={"action": "leave"}, headers=H)                                         # the computer plays Dana's cards on
    assert member.post(api, json={"action": "done"}, headers=H).status_code == 400
    v = admin.post(api, json={"action": "leave"}, headers=H).get_json()                           # nobody left: it's played out
    assert v["status"] == "over"
    assert {s["result"] for s in v["seats"] if s["hero"]} == {"loss"}


def test_a_game_waits_for_its_player(member):
    """Close the page, come back days later: it's under Continue, just as it was."""
    url = member.post("/games", data={"game": "durak", "mode": "throw", "bots": "1", "_csrf": "test-token"}).headers["Location"]
    tid = int(url.rsplit("/", 1)[1])
    before = tables.get(tid)["state"]
    conn = farm_db.get_conn()
    conn.execute("UPDATE game_tables SET updated_at = '2025-01-01T10:00:00' WHERE id = ?", (tid,))
    conn.commit()
    conn.close()
    page = member.get("/games").get_data(as_text=True)
    assert "Continue" in page and f'href="{url}"' in page.split("Continue", 1)[1]
    assert json.dumps(tables.get(tid)["state"]) == json.dumps(before)
