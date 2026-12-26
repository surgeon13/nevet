"""Game tables: the games corner's chess and card tables, where heroes play each other.

A table is one game: which game, its seats and who sits in them, and the game's state (chess.py keeps the rules).
It waits until every seat is taken, then starts. Members sit at a table on their own phone (or the same person takes
several seats, to play on one tablet together). Everyone signed in can watch. Each change bumps the table's version,
so phones asking "anything new?" every second get a tiny answer when nothing changed.

Games never give XP or powers (those only grow from garden work): they give results, wins and trophies.
"""
import json
import secrets
import threading
import time
from datetime import datetime, timedelta

import chess
import durak
import farm_db
import holdem
import plots

GAMES = {
    "chess": {"name": "Chess", "emoji": "♟️", "seats": 2, "about": "Two players, the usual rules."},
    "chess4": {"name": "Chess for four", "emoji": "♞", "seats": 4, "about": "Four players on a cross-shaped board: in teams, or everyone for themselves."},
    "holdem": {"name": "Texas Hold'em", "emoji": "🃏", "seats": 8, "min": 2, "cards": True,
               "about": "Two to eight players, play chips only. Your cards on your phone; one screen is the table."},
    "durak": {"name": "Durak", "emoji": "🤡", "seats": 6, "min": 2, "cards": True,
              "about": "Two to six players, or you against the computer. Get rid of your cards: the last one holding any is the durak."},
    "plots": {"name": "Plots & Sprouts", "emoji": "🏡", "seats": 6, "min": 2,
              "about": "Buy plots, grow sprouts on them, collect rent and trade. Two to six players, or you against the computer."},
}
BOT_GAMES = {"durak": durak, "plots": plots}          # games the computer can play too: these modules work the same way
HANDS = ("holdem", "durak", "plots")  # each player's own phone, one seat each, started by a tap (not when it's full)
BOT_S = 1                   # how long the computer "thinks" before a move, times the game's own pace
CARDS_MODES = {"all": "Everyone", "adults": "Grown-ups only (not anyone's child in Family)", "off": "Off"}
WAIT_S = 45                 # a player who hasn't moved for this long can be folded for by whoever set up the table
MODES = {"teams": "Teams: Red and Yellow against Blue and Green", "ffa": "Free-for-all: points for every piece taken"}
STALE_DAYS = 2              # a table nobody touched for this long, still waiting for players, is cleared away
_lock = threading.Lock()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _seat_names(game):
    if game in HANDS:
        return [f"Seat {i + 1}" for i in range(GAMES[game]["seats"])]
    return [s["name"] for s in chess.seats(game)]


def cards_mode():
    m = farm_db.get_setting("cards_mode") or "all"
    return m if m in CARDS_MODES else "all"


def can_play_cards(user_id):
    """Card games: on for everyone, for grown-ups only (heroes nobody is a parent of in Family), or off."""
    m = cards_mode()
    if m == "off":
        return False
    if m == "adults":
        conn = farm_db.get_conn()
        child = conn.execute("SELECT 1 FROM relationships WHERE b_id = ? AND kind = 'parent' AND status = 'accepted'", (user_id,)).fetchone()
        conn.close()
        return not child
    return True


def create(game, mode, user_id, sit=None, bots=0):
    """A new table. sit: a seat number to take, or "all" (one device, everyone takes turns). bots: computer players."""
    if game not in GAMES:
        raise ValueError("No such game.")
    if game == "holdem":
        if not can_play_cards(user_id):
            raise ValueError("Card games are off here." if cards_mode() == "off" else "Card games here are for grown-ups.")
        st, sit = {"street": "lobby"}, (None if sit == "all" else sit)
        mode = "chips"
    elif game in BOT_GAMES:
        st = {"street": "lobby", "bots": max(0, min(int(bots or 0), GAMES[game]["seats"] - 1)), "mode": mode if mode in BOT_GAMES[game].MODES else next(iter(BOT_GAMES[game].MODES))}
        sit = 0                                       # (whoever sets it up plays)
    else:
        st = chess.new(game, mode)
    conn = farm_db.get_conn()
    cur = conn.execute("INSERT INTO game_tables (game, mode, status, created_by, created_at, updated_at, version, state, seats, code) "
                       "VALUES (?, ?, 'waiting', ?, ?, ?, 1, ?, ?, ?)",
                       (game, st.get("mode", mode), user_id, _now(), _now(), json.dumps(st), GAMES[game]["seats"], secrets.token_hex(3)))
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
        if t["game"] in HANDS:
            if conn.execute("SELECT 1 FROM game_seats WHERE table_id = ? AND grower_id = ?", (tid, user_id)).fetchone():
                conn.close()
                raise ValueError("One seat each: your cards are yours.")
            if t["game"] == "holdem" and not can_play_cards(user_id):
                conn.close()
                raise ValueError("Card games here are for grown-ups.")
        conn.execute("INSERT INTO game_seats (table_id, seat, grower_id, joined_at) VALUES (?, ?, ?, ?)", (tid, seat, user_id, _now()))
        full = t["game"] not in HANDS and conn.execute("SELECT COUNT(*) FROM game_seats WHERE table_id = ?", (tid,)).fetchone()[0] >= t["seats"]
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


def start(tid, user_id):
    """Cards: deal the first hand, once at least two are sitting (any of them, or whoever set up the table)."""
    with _lock:
        t = get(tid)
        if not t or t["game"] not in HANDS or t["status"] != "waiting":
            raise ValueError("That game has already started.")
        if t["game"] in BOT_GAMES:
            return _start_bots(t, user_id)
        if len(t["seat_rows"]) < GAMES["holdem"]["min"]:
            raise ValueError("Wait for at least one more player.")
        if t["created_by"] != user_id and not my_seats(t, user_id):
            raise ValueError("Only a player can start it.")
        st = holdem.start_hand(holdem.new([r["seat"] for r in t["seat_rows"]]))
        conn = farm_db.get_conn()
        _bump(conn, tid, st, status="playing")
        conn.commit()
        conn.close()
        return get(tid)


# ---------------------------------------------------------------- games the computer can play too (durak.py, plots.py)
def _start_bots(t, user_id):
    if user_id not in [r["grower_id"] for r in t["seat_rows"]]:
        raise ValueError("Only a player can start it.")
    taken = [r["seat"] for r in t["seat_rows"]]
    free = [s for s in range(t["seats"]) if s not in taken]
    n = min(len(free), t["state"].get("bots", 0))
    if len(taken) + n < 2:
        n = 1                                         # (nobody else came: the computer plays)
    st = BOT_GAMES[t["game"]].new(taken, {s: k for k, s in enumerate(free[:n])}, t["mode"])
    conn = farm_db.get_conn()
    _bump(conn, t["id"], st, status="playing")
    conn.commit()
    conn.close()
    return get(t["id"])


def _save_bots(t, st):
    conn = farm_db.get_conn()
    _bump(conn, t["id"], st, status="over" if st["over"] else None, ended=st["over"])
    if st["over"]:
        res = BOT_GAMES[t["game"]].results(st)
        for row in t["seat_rows"]:
            conn.execute("UPDATE game_seats SET result = ? WHERE table_id = ? AND seat = ?", (res[row["seat"]], t["id"], row["seat"]))
    conn.commit()
    conn.close()
    return get(t["id"])


def set_bots(tid, user_id, n):
    """How many computer players join when the game starts (any player at the table)."""
    with _lock:
        t = get(tid)
        if not t or t["game"] not in BOT_GAMES or t["status"] != "waiting" or not my_seats(t, user_id):
            raise ValueError("Only a player can do that, before the game starts.")
        st = dict(t["state"], bots=max(0, min(int(n), t["seats"] - len(t["seat_rows"]))))
        conn = farm_db.get_conn()
        _bump(conn, tid, st)
        conn.commit()
        conn.close()


def again(tid, user_id):
    """Another game with the same rules and as many computer players: a new table with whoever asked sitting at it. The
    others see it on the old one and sit down. One hero alone: it starts at once. Returns the new table's id."""
    t = get(tid)
    if not t or t["game"] not in BOT_GAMES or t["status"] != "over" or not my_seats(t, user_id):
        raise ValueError("Finish this game first.")
    then = get(t["state"].get("next") or 0)
    if then:
        return then["id"]
    bots = sum(1 for p in t["state"]["players"] if p["bot"] is not None and not p["left"])
    new = create(t["game"], t["mode"], user_id, bots=bots)
    if len(t["seat_rows"]) == 1:
        start(new, user_id)
    with _lock:
        conn = farm_db.get_conn()
        _bump(conn, tid, dict(t["state"], next=new))
        conn.commit()
        conn.close()
    return new


def tick(t):
    """The computer players' moves, one at a time and at a pace people can follow: made when a phone at the table asks
    what's new (so a game nobody looks at stands still). Returns the table as it is now."""
    def due(x):
        st = x["state"]
        if x["game"] not in BOT_GAMES or x["status"] != "playing":
            return None
        game = BOT_GAMES[x["game"]]
        alone = not game.heroes_in(st)                # (every hero is out already: it goes on faster)
        if time.time() - st["ts"] < game.PACE * (BOT_S / 3 if alone else BOT_S):
            return None
        st = game.bot_step(st)
        for _ in range(game.FAST if alone else 0):
            st = game.bot_step(st) or st if st and not st["over"] else st
        return st
    if not due(t):
        return t
    with _lock:
        t = get(t["id"])                              # (another phone may have asked a moment ago)
        st = due(t) if t else None
        return _save_bots(t, st) if st else t


def _act_bots(t, user_id, action, data):
    st, mine, game = t["state"], my_seats(t, user_id), BOT_GAMES[t["game"]]
    if not mine:
        raise ValueError("You aren't playing in this game.")
    me = next(p for p in st["players"] if p["seat"] == mine[0])
    if action == "play_for":                          # someone walked away: the computer makes this one move for them
        waited = time.time() - st["ts"]
        if waited < WAIT_S:
            raise ValueError(f"Give them {int(WAIT_S - waited) + 1} more seconds.")
        for seat in [s for s in game.waiting(st) if s != mine[0]]:
            st = game.bot_step(st, seat) or st
        return st
    if me["bot"] is not None:
        raise ValueError("You left this game.")
    if action == "leave":
        st = game.leave(st, mine[0])
        if not any(p["bot"] is None for p in st["players"]):                       # nobody left to watch: play it out
            while not st["over"]:
                st = game.bot_step(st)
        return st
    return game.play(st, mine[0], action, data)


def _view_bots(t, user_id):
    game = BOT_GAMES[t["game"]]
    st, mine = t["state"], my_seats(t, user_id)
    seats = [{"seat": r["seat"], "who": r["name"], "hero": r["grower_id"], "result": r["result"],
              "appearance": json.loads(r["appearance"]) if r["appearance"] else None} for r in t["seat_rows"]]
    for p in st.get("players", []):
        if p["bot"] is not None and not p["left"]:
            name, emoji = durak.BOTS[p["bot"]]
            seats.append({"seat": p["seat"], "who": name, "emoji": emoji, "bot": True, "hero": None, "result": None, "appearance": None})
    out = {"id": t["id"], "game": t["game"], "mode": t["mode"], "status": t["status"], "version": t["version"], "seats": seats, "mine": mine,
           "creator": t["created_by"] == user_id, "wait_s": WAIT_S, "max": t["seats"], "bots": st.get("bots", 0), "table": None}
    if t["status"] != "waiting":
        out["table"] = game.private(st, mine[0]) if mine else game.public(st)
    return out


def _act_cards(t, user_id, action, data, is_admin=False):
    st = t["state"]
    mine = my_seats(t, user_id)
    data = data if isinstance(data, dict) else {}
    if action in ("fold", "check", "call", "raise", "allin"):
        if not mine:
            raise ValueError("You aren't playing in this game.")
        return holdem.act(st, mine[0], action, data.get("amount"))
    if action == "next":
        if not mine and t["created_by"] != user_id:
            raise ValueError("Only a player can deal the next hand.")
        return holdem.start_hand(st)
    if action == "fold_for":
        if t["created_by"] != user_id and not is_admin:
            raise ValueError("Only whoever set up the table can do that.")
        if st["turn"] is None:
            raise ValueError("Nobody is to play.")
        waited = (datetime.now() - datetime.fromisoformat(st["at"])).total_seconds()
        if waited < WAIT_S:
            raise ValueError(f"Give them {int(WAIT_S - waited)} more seconds.")
        return holdem.fold_for(st, st["players"][st["turn"]]["seat"])
    if action == "leave":
        if not mine:
            raise ValueError("You aren't playing in this game.")
        return holdem.leave(st, mine[0])
    raise ValueError("Unknown action.")


def act(tid, user_id, action, data, is_admin=False):
    """A player's move, resignation or draw answer (chess), or turn (cards). Returns the table. Raises ValueError."""
    with _lock:
        t = get(tid)
        if not t:
            raise ValueError("No such game.")
        if t["status"] != "playing":
            raise ValueError("The game isn't on." if t["status"] == "waiting" else "The game is over.")
        mine = my_seats(t, user_id)
        st = t["state"]
        if t["game"] in BOT_GAMES:
            return _save_bots(t, _act_bots(t, user_id, action, data if isinstance(data, dict) else {}))
        if t["game"] == "holdem":
            st = _act_cards(t, user_id, action, data, is_admin)
            conn = farm_db.get_conn()
            over = st["winner"] is not None
            _bump(conn, tid, st, status="over" if over else None, ended=over)
            if over:
                for row in t["seat_rows"]:
                    conn.execute("UPDATE game_seats SET result = ?, points = ? WHERE table_id = ? AND seat = ?",
                                 ("win" if row["seat"] == st["winner"] else "loss",
                                  next((p["chips"] for p in st["players"] if p["seat"] == row["seat"]), 0), tid, row["seat"]))
            conn.commit()
            conn.close()
            return get(tid)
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
    """The user's own games to go on with (kept for as long as it takes), tables waiting for players, the others' games
    being played (of the last week), and the latest results."""
    tidy()
    conn = farm_db.get_conn()
    week = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
    rows = conn.execute("SELECT * FROM game_tables t WHERE status = 'waiting' OR updated_at >= ? "
                        "OR (status = 'playing' AND EXISTS (SELECT 1 FROM game_seats s WHERE s.table_id = t.id AND s.grower_id = ?)) "
                        "ORDER BY status = 'over', updated_at DESC LIMIT 80", (week, user_id)).fetchall()
    out = {"mine": [], "waiting": [], "playing": [], "over": []}
    for r in rows:
        seats = conn.execute("SELECT s.seat, s.grower_id, s.result, g.name FROM game_seats s JOIN growers g ON g.id = s.grower_id "
                             "WHERE s.table_id = ? ORDER BY s.seat", (r["id"],)).fetchall()
        st = json.loads(r["state"])
        names = _seat_names(r["game"])
        if r["game"] == "holdem":
            st = {"moves": st.get("hand_no", 0), "turn": st["players"][st["turn"]]["seat"] if st.get("turn") is not None else None,
                  "result": {"winners": [st["winner"]], "how": "the last one with chips", "draw": False} if st.get("winner") is not None else None}
        bots, turns = {}, None
        if r["game"] in BOT_GAMES:
            bots = {p["seat"]: "🤖 " + durak.BOTS[p["bot"]][0] for p in st.get("players", []) if p["bot"] is not None and not p["left"]}
            turns = BOT_GAMES[r["game"]].waiting(st) if "players" in st else []
            who = {**bots, **{s["seat"]: s["name"] for s in seats}}
            st = {"moves": st.get("round", 0), "turn": None, "result": {"how": BOT_GAMES[r["game"]].summary(st, who), "draw": False} if st.get("over") else None}
        item = {"id": r["id"], "game": r["game"], "info": GAMES[r["game"]], "mode": r["mode"], "status": r["status"],
                "seats": [{"seat": i, "color": names[i], "who": next((s["name"] for s in seats if s["seat"] == i), bots.get(i)),
                           "result": next((s["result"] for s in seats if s["seat"] == i), None)} for i in range(r["seats"])
                          if r["game"] not in HANDS or i in bots or any(s["seat"] == i for s in seats)],
                "moves": st.get("moves", 0), "updated": r["updated_at"], "result": st.get("result"),
                "mine": any(s["grower_id"] == user_id for s in seats),
                "my_turn": r["status"] == "playing" and any(s["grower_id"] == user_id and (s["seat"] in turns if turns is not None else s["seat"] == st["turn"]) for s in seats)}
        out["mine" if item["mine"] and r["status"] == "playing" else r["status"]].append(item)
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


def view(t, user_id, screen=False):
    """What a phone needs to show a table: the board, the seats, whose turn, and (on your turn) your legal moves.
    Cards: a player's own two cards only; the table screen (screen=True) never gets anyone's."""
    if t["game"] == "holdem":
        return _view_cards(t, user_id, screen)
    if t["game"] in BOT_GAMES:
        return _view_bots(t, user_id)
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


def _view_cards(t, user_id, screen):
    st = t["state"]
    mine = my_seats(t, user_id)
    seats = [{"seat": r["seat"], "who": r["name"], "hero": r["grower_id"], "result": r["result"],
              "appearance": json.loads(r["appearance"]) if r["appearance"] else None} for r in t["seat_rows"]]
    out = {"id": t["id"], "game": "holdem", "status": t["status"], "version": t["version"], "seats": seats, "mine": mine,
           "creator": t["created_by"] == user_id, "screen": screen, "wait_s": WAIT_S, "max": GAMES["holdem"]["seats"]}
    if t["status"] == "waiting":
        out["table"] = None
        return out
    out["table"] = holdem.public(st) if screen or not mine else holdem.private(st, mine[0])
    return out
