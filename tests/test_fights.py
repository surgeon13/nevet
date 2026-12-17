"""Fights (fights.py): who beat whom in every mud bout, football match and games-corner table, worked out from the
games' own records (all the history, then only what's new), only once a fight is over; every hero's record, ratio,
streaks and rivals; everyone's board and the head-to-head grid; the games corner only for members; gone with a
deleted hero."""
import json
from datetime import datetime, timedelta

import pytest

import farm_db
import fights
import heroes
from conftest import SEED

SLOT = 9_000_000        # (slots far from any real match)
H = {}                  # this test's own four heroes (other tests' games can't touch them)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _wipe(conn):
    conn.execute("DELETE FROM hero_fights")
    conn.execute("DELETE FROM app_settings WHERE key IN ('fights_match', 'fights_tables')")
    conn.execute("DELETE FROM game_players WHERE match_id IN (SELECT id FROM game_matches WHERE slot >= ?)", (SLOT,))
    conn.execute("DELETE FROM game_matches WHERE slot >= ?", (SLOT,))
    conn.execute("DELETE FROM game_seats WHERE table_id IN (SELECT id FROM game_tables WHERE code = 'fight-test')")
    conn.execute("DELETE FROM game_tables WHERE code = 'fight-test'")


@pytest.fixture(autouse=True)
def fresh():
    conn = farm_db.get_conn()
    _wipe(conn)
    conn.commit()
    conn.close()
    for k in ("Ari", "Bea", "Cal", "Eli"):
        cls, look = heroes.default_appearance(k)
        H[k] = farm_db.create_hero(f"Fighter {k}", cls, json.dumps(look), None)
    yield
    conn = farm_db.get_conn()
    _wipe(conn)
    conn.execute(f"UPDATE growers SET deleted_at = '2026-01-02' WHERE id IN ({','.join('?' * len(H))})", list(H.values()))
    conn.commit()
    conn.close()
    for gid in H.values():
        farm_db.purge_hero(gid)


def bout(slot, ids, winner, points, ends):
    conn = farm_db.get_conn()
    data = {"fighters": [{"id": g, "name": "?", "corner": i} for i, g in enumerate(ids)], "points": {str(k): v for k, v in points.items()},
            "winner": "draw" if winner is None else str(winner), "stage": "group"}
    conn.execute("""INSERT INTO game_matches (game, slot, slot_start, slot_end, starts_at, ends_at, style, data, winner, created_at)
                    VALUES ('arena', ?, 0, 0, ?, ?, 'mud', ?, ?, ?)""",
                 (SLOT + slot, _iso(ends - timedelta(minutes=1)), _iso(ends), json.dumps(data), data["winner"], _iso(datetime.now())))
    conn.commit()
    conn.close()


def football(slot, teams, won, ends):
    conn = farm_db.get_conn()
    mid = conn.execute("""INSERT INTO game_matches (game, slot, slot_start, slot_end, starts_at, ends_at, style, data, winner, created_at)
                          VALUES ('football', ?, 0, 0, ?, ?, NULL, '{}', ?, ?)""",
                       (SLOT + slot, _iso(ends - timedelta(minutes=1)), _iso(ends), str(won), _iso(datetime.now()))).lastrowid
    for side, team in enumerate(teams):
        for g in team:
            conn.execute("INSERT INTO game_players (match_id, grower_id, side, power, result) VALUES (?, ?, ?, 1, ?)",
                         (mid, g, side, "draw" if won is None else "won" if side == won else "lost"))
    conn.commit()
    conn.close()


def table(game, results, ended, mode=None):
    """results: [(grower_id, 'win'|'loss'|'draw')] by seat."""
    conn = farm_db.get_conn()
    tid = conn.execute("""INSERT INTO game_tables (game, mode, status, created_by, created_at, updated_at, started_at, ended_at, state, seats, code)
                          VALUES (?, ?, 'over', ?, ?, ?, ?, ?, '{}', ?, 'fight-test')""",
                       (game, mode, results[0][0], _iso(ended), _iso(ended), _iso(ended), _iso(ended), len(results))).lastrowid
    for seat, (g, r) in enumerate(results):
        conn.execute("INSERT INTO game_seats (table_id, seat, grower_id, result, points) VALUES (?, ?, ?, ?, 0)", (tid, seat, g, r))
    conn.commit()
    conn.close()


def test_who_beat_whom():
    at = "2026-01-01T10:00:00"
    # a mud bout: the winner beat both; of the other two, more points wins
    assert sorted(fights.arena_pairs({"fighters": [{"id": 3}, {"id": 1}, {"id": 2}], "winner": "1", "points": {"1": 9, "2": 4, "3": 6}}, 7, at)) == \
        sorted([("arena", "7", at, 1, 3, 1), ("arena", "7", at, 2, 3, 3), ("arena", "7", at, 1, 2, 1)])
    # same points: a draw
    assert fights.arena_pairs({"fighters": [{"id": 1}, {"id": 2}, {"id": 3}], "winner": "3", "points": {"1": 2, "2": 2}}, 8, at)[0][-1] is None
    # football: everyone against the other team, teammates don't fight
    rows = fights.football_pairs([(1, 0, "won"), (2, 0, "won"), (3, 1, "lost")], 9, at)
    assert sorted(r[3:] for r in rows) == [(1, 3, 1), (2, 3, 2)]
    # chess for four in teams: seats 0 and 2 against 1 and 3
    rows = fights.table_pairs("chess4", "teams", [(0, 1, "win"), (1, 2, "loss"), (2, 3, "win"), (3, 4, "loss")], 5, at)
    assert sorted(r[3:] for r in rows) == [(1, 2, 1), (1, 4, 1), (2, 3, 3), (3, 4, 3)]
    # one person playing both sides on a tablet: no fight
    assert fights.table_pairs("chess", None, [(0, 1, "win"), (1, 1, "loss")], 6, at) == []
    assert fights.ratio(3, 2) == 1.5 and fights.ratio(4, 0) == 4.0


def test_records_ratio_streaks_and_rivals():
    M, D, Y, N = H["Ari"], H["Bea"], H["Cal"], H["Eli"]
    now = datetime.now()
    bout(1, [D, Y, N], D, {D: 9, Y: 3, N: 1}, now - timedelta(days=3))
    bout(2, [Y, D], Y, {Y: 5, D: 2}, now - timedelta(days=2))
    football(3, [[D, N], [Y, M]], 0, now - timedelta(days=1, hours=2))
    table("chess", [(M, "win"), (D, "loss")], now - timedelta(days=1))
    bout(4, [N, D, Y], N, {N: 9, D: 1, Y: 0}, now + timedelta(hours=2))          # (decided, but not over yet: doesn't count)
    r = fights.record(D)
    assert (r["fights"], r["wins"], r["losses"], r["draws"]) == (6, 4, 2, 0)
    assert r["ratio"] == 2.0 and r["win_pct"] == 67 and r["best_streak"] == 2
    assert r["streak"] == {"kind": "losses", "n": 1}                               # (the chess game was the last)
    vs = {o["id"]: o for o in r["opponents"]}
    assert (vs[Y]["wins"], vs[Y]["losses"]) == (2, 1) and (vs[N]["wins"], vs[N]["losses"]) == (1, 0) and (vs[M]["wins"], vs[M]["losses"]) == (1, 1)
    assert r["rival"]["id"] == Y and r["favourite"]["id"] == Y and r["nemesis"]["id"] == M
    assert {k["kind"]: (k["wins"], k["losses"]) for k in r["kinds"]} == {"arena": (2, 1), "football": (2, 0), "chess": (0, 1)}
    # guests see the mud arena and football only
    g = fights.record(D, kinds=fights.PUBLIC)
    assert (g["wins"], g["losses"]) == (4, 1) and g["ratio"] == 4.0
    # everyone's board: best ratio first; the grid; the wrestlers' record before a bout
    b = fights.board()
    assert all(b[i]["ratio"] >= b[i + 1]["ratio"] for i in range(len(b) - 1))
    me = next(x for x in b if x["id"] == D)
    assert (me["wins"], me["losses"], me["opponents"]) == (4, 2, 3)
    grid = fights.grid()
    assert grid["cells"][D][Y] == [2, 1, 0] and grid["cells"][Y][D] == [1, 2, 0]
    h = fights.between([Y, D], kinds=("arena",))
    a, z = sorted((D, Y))
    assert h[f"{a}-{z}"] == ([1, 1, 0])
    # only what's new is added the next time: a draw, a day later
    bout(5, [D, Y], None, {D: 3, Y: 3}, now - timedelta(hours=1))
    r2 = fights.record(D)
    assert (r2["fights"], r2["draws"]) == (7, 1) and r2["streak"] == {"kind": "draws", "n": 1}
    s = fights.summary()
    assert s["fights"] >= 10 and s["draws"] >= 1 and s["pair"]["n"] >= 4       # (with other tests' games too)


def test_pages_and_api(member, guest):
    D, Y = H["Bea"], H["Cal"]
    now = datetime.now()
    bout(1, [D, Y], D, {D: 4, Y: 1}, now - timedelta(hours=3))
    table("chess", [(D, "win"), (Y, "loss")], now - timedelta(hours=2))
    html = member.get(f"/growers/{D}").get_data(as_text=True)
    assert 'id="fights"' in html and "Win/loss ratio" in html and "Chess" in html
    html = guest.get(f"/growers/{D}").get_data(as_text=True)
    assert 'id="fights"' in html and "♟️ Chess" not in html                         # (the games corner: members only)
    html = member.get("/leaderboards?period=all").get_data(as_text=True)
    assert "Fights: everyone" in html and "Head to head" in html
    assert member.get("/numbers").status_code == 200
    j = member.get("/api/fights").get_json()
    assert any(x["id"] == D and x["wins"] == 2 for x in j["board"])
    j = member.get(f"/api/fights/{D}").get_json()
    assert j["wins"] == 2 and j["unbeaten"] is True
    assert member.get("/api/fights/999999").status_code == 404
    assert guest.get("/api/fights").status_code in (302, 401, 403)


def test_arena_board_gets_the_record():
    """The farm's arena board shows the wrestlers' record against each other before their bout."""
    import games
    D, Y = H["Bea"], H["Cal"]
    now = datetime.now()
    bout(1, [D, Y], D, {D: 4, Y: 1}, now - timedelta(hours=3))
    out = games.now_playing(mode="campfire")
    for m in out["arena"]:
        if m.get("style") != "ceremony" and len(m.get("fighters") or []) > 1:
            assert "h2h" in m


def test_gone_with_a_deleted_hero():
    D = H["Bea"]
    conn = farm_db.get_conn()
    gid = conn.execute("INSERT INTO growers (name, joined_at) VALUES ('Temp Fighter', '2026-01-01')").lastrowid
    conn.commit()
    conn.close()
    bout(1, [gid, D], gid, {gid: 3, D: 0}, datetime.now() - timedelta(hours=1))
    assert fights.record(gid)["wins"] == 1
    conn = farm_db.get_conn()
    conn.execute("UPDATE growers SET deleted_at = '2026-01-02' WHERE id = ?", (gid,))
    conn.commit()
    conn.close()
    assert all(o["id"] != gid for o in fights.record(D)["opponents"])               # (the recycle bin: left out)
    farm_db.purge_hero(gid)
    conn = farm_db.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM hero_fights WHERE a = ? OR b = ?", (gid, gid)).fetchone()[0] == 0
    conn.close()
