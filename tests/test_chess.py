"""Chess (chess.py) and the game tables (tables.py): the rules checked against the known move counts, every special
rule, four-player chess, and playing through the API."""
import pytest

import chess
import tables
from conftest import SEED, _client

H = {"X-CSRF-Token": "test-token"}


def sq(name):
    return f"{'abcdefghijklmn'.index(name[0])},{int(name[1:]) - 1}"


def moves(st, *names):
    """Plays moves given as 'e2e4' (or 'e7e8q') in turn."""
    for m in names:
        st = chess.play(st, st["turn"], {"from": sq(m[:2]), "to": sq(m[2:4]), "promo": m[4:].upper() or None})
    return st


@pytest.mark.parametrize("fen,counts", [
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [20, 400, 8902]),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039]),            # castling, pins
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812]),                                  # en passant
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]),           # promotions
])
def test_move_counts_match_the_known_numbers(fen, counts):
    st = chess.from_fen(fen)
    assert [chess.perft(st, d + 1) for d in range(len(counts))] == counts


def test_checkmate_stalemate_and_draws():
    st = moves(chess.new(), "f2f3", "e7e5", "g2g4", "d8h4")                    # the fool's mate
    assert st["result"] == {"winners": [1], "how": "checkmate", "draw": False} and st["history"][-1]["mate"]
    with pytest.raises(ValueError):
        moves(st, "a2a3")
    st = chess.from_fen("7k/8/6K1/5Q2/8/8/8/8 w - - 0 1")
    assert moves(st, "f5f7")["result"]["how"] == "stalemate"                  # no move, but not in check
    st = chess.from_fen("7k/8/8/8/8/8/8/K6q w - - 0 1")
    assert moves(st, "a1b2", "h1b1", "b2b1")["result"]["how"] == "not enough pieces left to checkmate"
    st = chess.new()
    st = moves(st, "g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1", "f6g8")
    assert st["result"]["how"] == "the same position three times"
    st = chess.draw(chess.new(), 0, "offer")
    with pytest.raises(ValueError):
        chess.draw(st, 0, "accept")                                            # not your own offer
    assert chess.draw(st, 1, "accept")["result"]["draw"]
    assert chess.resign(chess.new(), 0)["result"]["winners"] == [1]


def test_castling_en_passant_and_promotion():
    st = chess.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    st = moves(st, "e1g1")
    b = st["board"]
    assert b[sq("g1")][1] == "K" and b[sq("f1")][1] == "R" and sq("h1") not in b
    st = moves(st, "e8c8")
    assert st["board"][sq("c8")][1] == "K" and st["board"][sq("d8")][1] == "R"
    st = chess.from_fen("4k3/8/8/8/8/8/8/R3K2r w Q - 0 1")                      # attacked squares on the way: no
    assert not any(m["to"] == sq("c1") for m in chess.legal_moves(st))
    st = moves(chess.new(), "e2e4", "a7a6", "e4e5", "d7d5")
    st = moves(st, "e5d6")
    assert sq("d5") not in st["board"] and st["history"][-1]["take"] == "P"
    st = chess.from_fen("8/P6k/8/8/8/8/8/K7 w - - 0 1")
    assert moves(st, "a7a8n")["board"][sq("a8")][1] == "N"
    assert moves(st, "a7a8")["board"][sq("a8")][1] == "Q"


def test_four_player_chess():
    st = chess.new("chess4", "teams")
    assert sum(chess.valid("chess4", x, y) for x in range(14) for y in range(14)) == 160 and len(st["board"]) == 64
    assert st["board"][sq("h1")][:2] == [0, "K"] and st["board"][sq("g1")][:2] == [0, "Q"]     # Red: queen on the left
    assert st["board"][sq("a7")][:2] == [1, "K"] and st["board"][sq("g14")][:2] == [2, "K"] and st["board"][sq("n8")][:2] == [3, "K"]
    assert [len(chess.legal_moves(st, s)) for s in range(4)] == [20] * 4
    assert chess.perft(st, 2) == 395
    with pytest.raises(ValueError):
        chess.play(st, 1, {"from": sq("b4"), "to": sq("c4")})                 # Red moves first
    # teams: checkmate one of the other team and your team wins; resigning ends it for the team
    assert chess.resign(st, 1)["result"]["winners"] == [0, 2]
    # free-for-all: points for pieces, out when checkmated, the last king standing ends it
    st = chess.new("chess4", "ffa")
    st = chess.resign(st, 1)
    assert st["out"] == [1] and not st["result"] and st["turn"] == 0
    st = chess.play(st, 0, {"from": sq("e2"), "to": sq("e3")})
    assert st["turn"] == 2                                                     # Blue is skipped
    st = chess.resign(chess.resign(st, 2), 3)
    assert st["result"]["winners"] == [0]
    # Red's pawn promotes in the middle
    st = chess.new("chess4", "ffa")
    b = st["board"]
    b[sq("e7")] = [0, "P", 1, 0]
    del b[sq("e2")]
    st = chess.play(st, 0, {"from": sq("e7"), "to": sq("e8"), "promo": "Q"})
    assert st["board"][sq("e8")] == [0, "Q", 1, 1]


def test_four_player_checkmate_gives_points_and_grey_pieces():
    st = chess.new("chess4", "ffa")
    st["board"] = {}
    put = lambda name, seat, t: st["board"].__setitem__(sq(name), [seat, t, 1, 0])
    put("h1", 0, "K"); put("a7", 1, "K"); put("g14", 2, "K"); put("n8", 3, "K")
    put("d10", 0, "R")
    for p in ("a6", "b6", "b7", "b8"):
        put(p, 1, "P")
    st = chess.play(st, 0, {"from": sq("d10"), "to": sq("a10")})               # Blue's king: nowhere to go
    assert 1 in st["out"] and st["points"][0] == 20 and st["turn"] == 2
    assert {"seat": 1, "event": "checkmated", "by": 0} in st["history"]
    # Blue's pawns stay, grey: anyone may take them, for no points
    assert st["board"][sq("b8")][0] == 1
    st["turn"] = 0
    st["board"][sq("b10")] = [0, "R", 1, 0]
    st = chess.play(st, 0, {"from": sq("b10"), "to": sq("b8")})
    assert st["board"][sq("b8")][:2] == [0, "R"] and st["points"][0] == 20


def test_tables_through_the_api(app, member):
    dana, yoav = SEED["ids"]["Dana"], SEED["ids"]["Yoav"]
    other = _client(app, yoav)
    r = member.post("/games", data={"game": "chess", "sit": "0", "_csrf": "test-token"})
    tid = int(r.headers["Location"].rsplit("/", 1)[1])
    v = member.get(f"/api/tables/{tid}").get_json()
    assert v["status"] == "waiting" and v["mine"] == [0]
    assert member.get(f"/api/tables/{tid}?v={v['version']}").get_json() == {"v": v["version"], "same": True}
    assert "Waiting for players" in other.get("/games").get_data(as_text=True)
    r = other.post(f"/api/tables/{tid}", json={"action": "sit", "seat": 0}, headers=H)
    assert r.status_code == 400                                                # taken
    v = other.post(f"/api/tables/{tid}", json={"action": "sit", "seat": 1}, headers=H).get_json()
    assert v["status"] == "playing" and v["legal"] == []                       # white moves first
    assert other.post(f"/api/tables/{tid}", json={"action": "move", "from": sq("e7"), "to": sq("e5")}, headers=H).status_code == 400
    play = lambda c, m: c.post(f"/api/tables/{tid}", json={"action": "move", "from": sq(m[:2]), "to": sq(m[2:])}, headers=H)
    assert play(member, "f2f3").status_code == 200
    assert play(member, "e2e4").status_code == 400                             # not twice
    play(other, "e7e5"); play(member, "g2g4")
    v = play(other, "d8h4").get_json()
    assert v["status"] == "over" and v["result"]["how"] == "checkmate"
    assert {r["game"]: (r["win"], r["loss"]) for r in tables.record(yoav)}["chess"][0] >= 1
    assert "Latest results" in member.get("/games").get_data(as_text=True)
    page = member.get(f"/games/{tid}").get_data(as_text=True)
    assert "NEVET_TABLE" in page and 'id="pc-K"' in page


def test_one_device_and_taking_back(member):
    r = member.post("/games", data={"game": "chess4", "mode": "ffa", "sit": "all", "_csrf": "test-token"})
    tid = int(r.headers["Location"].rsplit("/", 1)[1])
    v = member.get(f"/api/tables/{tid}").get_json()
    assert v["status"] == "playing" and v["solo"] and len(v["legal"]) == 20
    v = member.post(f"/api/tables/{tid}", json={"action": "move", "from": sq("h2"), "to": sq("h4")}, headers=H).get_json()
    assert v["turn"] == 1 and len(v["legal"]) == 20                            # the same person plays Blue now
    v = member.post(f"/api/tables/{tid}", json={"action": "undo"}, headers=H).get_json()
    assert v["turn"] == 0 and v["moves_count"] == 0
    assert member.post(f"/api/tables/{tid}", json={"action": "draw", "answer": "offer"}, headers=H).status_code == 400


def test_waiting_tables_can_be_left_and_cleared(app, member, guest):
    r = member.post("/games", data={"game": "chess", "sit": "1", "_csrf": "test-token"})
    tid = int(r.headers["Location"].rsplit("/", 1)[1])
    assert guest.get(f"/games/{tid}").status_code == 302                       # visitors: sign in
    assert guest.get(f"/api/tables/{tid}").status_code in (401, 403)
    other = _client(app, SEED["ids"]["Noa"])
    assert other.post(f"/api/tables/{tid}", json={"action": "cancel"}, headers=H).status_code == 400   # not theirs
    v = member.post(f"/api/tables/{tid}", json={"action": "leave", "seat": 1}, headers=H).get_json()
    assert v["mine"] == []
    assert member.post(f"/api/tables/{tid}", json={"action": "cancel"}, headers=H).get_json()["gone"]
    assert member.get(f"/games/{tid}").status_code == 404
