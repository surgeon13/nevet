"""Game tables: the games corner's chess (and later card) tables, where heroes play each other.

A table is one game: which game, its seats and who sits in them, and the game's state (chess.py keeps the rules).
It waits until every seat is taken, then starts. Members sit at a table on their own phone (or the same person takes
several seats, to play on one tablet together). Everyone signed in can watch. Each change bumps the table's version,
so phones asking "anything new?" every second get a tiny answer when nothing changed.

Games never give XP or powers (those only grow from garden work): they give results, wins and trophies.
"""
import json
import secrets
import threading
from datetime import datetime, timedelta

import chess
import farm_db

GAMES = {
    "chess": {"name": "Chess", "emoji": "♟️", "seats": 2, "about": "Two players, the usual rules."},
    "chess4": {"name": "Chess for four", "emoji": "♞", "seats": 4, "about": "Four players on a cross-shaped board: in teams, or everyone for themselves."},
}
MODES = {"teams": "Teams: Red and Yellow against Blue and Green", "ffa": "Free-for-all: points for every piece taken"}
STALE_DAYS = 2              # a table nobody touched for this long, still waiting for players, is cleared away
_lock = threading.Lock()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _seat_names(game):
    return [s["name"] for s in chess.seats(game)]


def create(game, mode, user_id, sit=None):
    """A new table. sit: a seat number to take, or "all" (one device, everyone takes turns)."""
    if game not in GAMES:
        raise ValueError("No such game.")
    st = chess.new(game, mode)
    conn = farm_db.get_conn()
    cur = conn.execute("INSERT INTO game_tables (game, mode, status, created_by, created_at, updated_at, version, state, seats, code) "
                       "VALUES (?, ?, 'waiting', ?, ?, ?, 1, ?, ?, ?)",
                       (game, st["mode"], user_id, _now(), _now(), json.dumps(st), GAMES[game]["seats"], secrets.token_hex(3)))
    tid = cur.lastrowid
    conn.commit()
    conn.close()
    if sit == "all":
        for s in range(GAMES[game]["seats"]):
            take_seat(tid, s, user_id)
    elif sit is not None:
        take_seat(tid, int(sit), user_id)
    return tid


def get(tid):
    conn = farm_db.get_conn()
    t = conn.execute("SELECT * FROM game_tables WHERE id = ?", (tid,)).fetchone()
    if not t:
        conn.close()
        return None
    seats = conn.execute("SELECT s.*, g.name, g.appearance, g.hero_class FROM game_seats s JOIN growers g ON g.id = s.grower_id "
                         "WHERE s.table_id = ? ORDER BY s.seat", (tid,)).fetchall()
    conn.close()
    out = dict(t)
    out["state"] = json.loads(t["state"])
    out["seat_rows"] = [dict(r) for r in seats]
    return out


def _bump(conn, tid, st=None, status=None, ended=False):
    sets, args = ["version = version + 1", "updated_at = ?"], [_now()]
    if st is not None:
        sets.append("state = ?")
        args.append(json.dumps(st))
    if status:
        sets.append("status = ?")
        args.append(status)
        if status == "playing":
            sets.append("started_at = ?")
            args.append(_now())
    if ended:
        sets.append("ended_at = ?")
        args.append(_now())
    conn.execute(f"UPDATE game_tables SET {', '.join(sets)} WHERE id = ?", (*args, tid))


def take_seat(tid, seat, user_id):
    """Sits a hero at a free seat; the game starts when every seat is taken."""
    with _lock:
        conn = farm_db.get_conn()
        t = conn.execute("SELECT * FROM game_tables WHERE id = ?", (tid,)).fetchone()
        if not t or t["status"] != "waiting":
            conn.close()
            raise ValueError("That game has already started.")
        if not (0 <= seat < t["seats"]):
            conn.close()
            raise ValueError("There's no such seat.")
        if conn.execute("SELECT 1 FROM game_seats WHERE table_id = ? AND seat = ?", (tid, seat)).fetchone():
            conn.close()
            raise ValueError("Someone is already sitting there.")
        conn.execute("INSERT INTO game_seats (table_id, seat, grower_id, joined_at) VALUES (?, ?, ?, ?)", (tid, seat, user_id, _now()))
        full = conn.execute("SELECT COUNT(*) FROM game_seats WHERE table_id = ?", (tid,)).fetchone()[0] >= t["seats"]
        _bump(conn, tid, status="playing" if full else None)
        conn.commit()
        conn.close()


def leave_seat(tid, seat, user_id):
    """Gets up from a seat before the game starts."""
    with _lock:
        conn = farm_db.get_conn()
        t = conn.execute("SELECT status FROM game_tables WHERE id = ?", (tid,)).fetchone()
        if not t or t["status"] != "waiting":
            conn.close()
            raise ValueError("The game has started: resign instead.")
        conn.execute("DELETE FROM game_seats WHERE table_id = ? AND seat = ? AND grower_id = ?", (tid, seat, user_id))
        _bump(conn, tid)
        conn.commit()
        conn.close()


def cancel(tid, user_id, is_admin=False):
    """The one who made a table (or an admin) clears it away before it starts."""
    conn = farm_db.get_conn()
    t = conn.execute("SELECT * FROM game_tables WHERE id = ?", (tid,)).fetchone()
    if not t or t["status"] != "waiting" or (t["created_by"] != user_id and not is_admin):
        conn.close()
        raise ValueError("Only who made it can clear it away, before it starts.")
    conn.execute("DELETE FROM game_seats WHERE table_id = ?", (tid,))
    conn.execute("DELETE FROM game_tables WHERE id = ?", (tid,))
    conn.commit()
    conn.close()


def my_seats(t, user_id):
    return [r["seat"] for r in t["seat_rows"] if r["grower_id"] == user_id]


def act(tid, user_id, action, data):
    """A player's move, resignation or draw answer. Returns the table. Raises ValueError."""
    with _lock:
        t = get(tid)
        if not t:
            raise ValueError("No such game.")
        if t["status"] != "playing":
            raise ValueError("The game isn't on." if t["status"] == "waiting" else "The game is over.")
        mine = my_seats(t, user_id)
        st = t["state"]
        if action == "move":
            if st["turn"] not in mine:
                raise ValueError("It isn't your turn.")
            st = chess.play(st, st["turn"], data or {})
        elif action == "resign":
            seat = data.get("seat") if isinstance(data, dict) and data.get("seat") in mine else (st["turn"] if st["turn"] in mine else (mine or [None])[0])
            if seat is None:
                raise ValueError("You aren't playing in this game.")
            st = chess.resign(st, seat)
        elif action == "draw":
            if not mine:
                raise ValueError("You aren't playing in this game.")
            if len(set(mine)) > 1:
                raise ValueError("Playing both sides: there's no one to offer a draw to.")
            st = chess.draw(st, mine[0], (data or {}).get("answer"))
        elif action == "undo":
            st = _undo(t, user_id)
        else:
            raise ValueError("Unknown action.")
        conn = farm_db.get_conn()
        over = bool(st["result"])
        _bump(conn, tid, st, status="over" if over else None, ended=over)
        if over:
            _results(conn, t, st)
        conn.commit()
        conn.close()
        return get(tid)


def _undo(t, user_id):
    """One device, every seat the same person (learning, or playing together on a tablet): take the last move back."""
    if any(r["grower_id"] != user_id for r in t["seat_rows"]):
        raise ValueError("Taking moves back is for games played on one device.")
    st = chess.new(t["game"], t["mode"])
    moves = [h for h in t["state"]["history"] if "f" in h]
    if not moves:
        raise ValueError("There's no move to take back.")
    for h in moves[:-1]:
        st = chess.play(st, h["seat"], {"from": h["f"], "to": h["t"], "promo": h.get("promo")})
    return st


def _results(conn, t, st):
    r = st["result"]
    for row in t["seat_rows"]:
        res = "draw" if r["draw"] else "win" if row["seat"] in r["winners"] else "loss"
        conn.execute("UPDATE game_seats SET result = ?, points = ? WHERE table_id = ? AND seat = ?",
                     (res, st["points"][row["seat"]], t["id"], row["seat"]))


def lobby(user_id=None):
    """Tables waiting for players, games being played, and the latest results."""
    tidy()
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT * FROM game_tables WHERE status != 'over' OR ended_at >= ? ORDER BY status = 'over', updated_at DESC LIMIT 40",
                        ((datetime.now() - timedelta(days=7)).isoformat(timespec="seconds"),)).fetchall()
    out = {"waiting": [], "playing": [], "over": []}
    for r in rows:
        seats = conn.execute("SELECT s.seat, s.grower_id, s.result, g.name FROM game_seats s JOIN growers g ON g.id = s.grower_id "
                             "WHERE s.table_id = ? ORDER BY s.seat", (r["id"],)).fetchall()
        st = json.loads(r["state"])
        names = _seat_names(r["game"])
        item = {"id": r["id"], "game": r["game"], "info": GAMES[r["game"]], "mode": r["mode"], "status": r["status"],
                "seats": [{"seat": i, "color": names[i], "who": next((s["name"] for s in seats if s["seat"] == i), None),
                           "result": next((s["result"] for s in seats if s["seat"] == i), None)} for i in range(r["seats"])],
                "moves": st.get("moves", 0), "updated": r["updated_at"], "result": st.get("result"),
                "mine": any(s["grower_id"] == user_id for s in seats),
                "my_turn": r["status"] == "playing" and any(s["grower_id"] == user_id and s["seat"] == st["turn"] for s in seats)}
        out[r["status"]].append(item)
    conn.close()
    out["over"] = out["over"][:10]
    return out


def tidy():
    """Clears away tables that waited for players for days."""
    conn = farm_db.get_conn()
    old = (datetime.now() - timedelta(days=STALE_DAYS)).isoformat(timespec="seconds")
    ids = [r["id"] for r in conn.execute("SELECT id FROM game_tables WHERE status = 'waiting' AND updated_at < ?", (old,))]
    for tid in ids:
        conn.execute("DELETE FROM game_seats WHERE table_id = ?", (tid,))
        conn.execute("DELETE FROM game_tables WHERE id = ?", (tid,))
    conn.commit()
    conn.close()


def live():
    """The two-player game moved most recently in the last hour (for the chess table on the 3D farm)."""
    conn = farm_db.get_conn()
    r = conn.execute("SELECT id, state FROM game_tables WHERE game = 'chess' AND status = 'playing' AND updated_at >= ? "
                     "ORDER BY updated_at DESC LIMIT 1", ((datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds"),)).fetchone()
    conn.close()
    if not r:
        return None
    st = json.loads(r["state"])
    return {"id": r["id"], "board": {k: p[:2] for k, p in st["board"].items()}, "moves": st["moves"]}


def record(grower_id):
    """A hero's games: played, won, drawn and lost, by game."""
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT t.game, s.result, COUNT(*) AS n FROM game_seats s JOIN game_tables t ON t.id = s.table_id "
                        "WHERE s.grower_id = ? AND t.status = 'over' GROUP BY t.game, s.result", (grower_id,)).fetchall()
    conn.close()
    out = {}
    for r in rows:
        g = out.setdefault(r["game"], {"game": r["game"], "info": GAMES.get(r["game"], {}), "win": 0, "draw": 0, "loss": 0, "played": 0})
        g[r["result"] or "loss"] += r["n"]
        g["played"] += r["n"]
    return list(out.values())


def view(t, user_id):
    """What a phone needs to show a table: the board, the seats, whose turn, and (on your turn) your legal moves."""
    st = t["state"]
    names = _seat_names(t["game"])
    mine = my_seats(t, user_id)
    seats = []
    for i in range(t["seats"]):
        row = next((r for r in t["seat_rows"] if r["seat"] == i), None)
        seats.append({"seat": i, "color": chess.seats(t["game"])[i]["color"], "name": names[i],
                      "who": row["name"] if row else None, "hero": row["grower_id"] if row else None,
                      "appearance": json.loads(row["appearance"]) if row and row["appearance"] else None,
                      "out": i in st["out"], "points": st["points"][i], "result": row["result"] if row else None})
    return {"id": t["id"], "game": t["game"], "mode": t["mode"], "status": t["status"], "version": t["version"],
            "size": chess.VARIANTS[t["game"]]["size"], "board": st["board"], "turn": st["turn"], "check": st.get("check", []),
            "out": st["out"], "result": st["result"], "draw_offer": st["draw_offer"], "seats": seats, "mine": mine,
            "solo": bool(mine) and all(r["grower_id"] == user_id for r in t["seat_rows"]) and len(t["seat_rows"]) == t["seats"],
            "history": st["history"][-80:], "moves_count": st["moves"],
            "legal": chess.legal_moves(st) if t["status"] == "playing" and st["turn"] in mine else [],
            "holes": [[x, y] for x in range(chess.VARIANTS[t["game"]]["size"]) for y in range(chess.VARIANTS[t["game"]]["size"])
                      if not chess.valid(t["game"], x, y)]}
