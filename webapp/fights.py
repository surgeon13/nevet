"""Fights: every hero's record against every other hero, and a win/loss ratio for all.

Every time two heroes meet, one beats the other (or it's a draw), and that is kept as one row of
hero_fights: the kind of game, which match or table, when it ended, the two heroes, and who won.

- The mud arena (games.py): the bout's winner beat each of the others; of the others, more points
  beat fewer, and the same points is a draw.
- Football: everyone in the winning team beat everyone in the losing team (teammates don't fight).
- The games corner (tables.py): chess, chess for four, Texas Hold'em, Durak (everyone who got rid of
  their cards beat the durak) and Plots & Sprouts; the computer's players don't count. A winner beat each loser,
  a drawn game is a draw between them all, teammates (chess for four in teams) don't count, and a
  hero playing several seats on one tablet doesn't fight themselves.

The rows are worked out from the games' own records (sync()), the first time from all the history
there is, then only what's new, so nothing that already happened is lost. A fight only counts once
it's over (a bout decided ahead is shown on the farm first).

From the rows: wins, losses, draws, the ratio (wins for each loss: 3 wins and 2 losses is 1.5; with
no losses at all the ratio is the number of wins), the win rate, streaks, the record against each
opponent, the nemesis (who beat you most), the favourite opponent (whom you beat most) and the
rival (the one you meet most). Stats only: games never give XP or powers.

The mud arena and football are on the leaderboards for everyone; the games corner is members only,
so its fights only show to members (PUBLIC kinds for guests).
"""
import json
from datetime import datetime, timedelta

import farm_db

KINDS = {
    "arena": {"emoji": "🔥", "name": "Mud arena"},
    "football": {"emoji": "⚽", "name": "Football"},
    "chess": {"emoji": "♟️", "name": "Chess"},
    "chess4": {"emoji": "♞", "name": "Chess for four"},
    "holdem": {"emoji": "🃏", "name": "Hold'em"},
    "durak": {"emoji": "🤡", "name": "Durak"},
    "plots": {"emoji": "🏡", "name": "Plots & Sprouts"},
}
PUBLIC = ("arena", "football")      # what guests may see (the games corner is members only)
GRID_MAX = 12                       # the head-to-head grid shows the heroes with the most fights, up to this many


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _since(days):
    return (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds") if days else ""


def kinds_for(member):
    return tuple(KINDS) if member else PUBLIC


# ---------------------------------------------------------------- who beat whom
def _add(rows, kind, ref, at, x, y, winner):
    """One fight between x and y (winner: x, y or None for a draw), stored with the smaller id first."""
    if x is None or y is None or x == y:
        return
    a, b = (x, y) if x < y else (y, x)
    rows.append((kind, str(ref), at, a, b, winner))


def arena_pairs(data, ref, at):
    """A mud bout's fights: the winner beat each of the others; the others by points."""
    rows = []
    ids = [f["id"] for f in data.get("fighters") or []]
    pts = {int(k): v for k, v in (data.get("points") or {}).items()}
    win = data.get("winner")
    win = int(win) if win not in (None, "", "draw") else None
    for i, x in enumerate(ids):
        for y in ids[i + 1:]:
            if win in (x, y):
                _add(rows, "arena", ref, at, x, y, win)
            else:
                px, py = pts.get(x, 0), pts.get(y, 0)
                _add(rows, "arena", ref, at, x, y, x if px > py else y if py > px else None)
    return rows


def football_pairs(players, ref, at):
    """players: [(grower_id, side, result)]. Everyone against everyone in the other team."""
    rows = []
    for i, (x, sx, rx) in enumerate(players):
        for y, sy, ry in players[i + 1:]:
            if sx == sy:
                continue
            _add(rows, "football", ref, at, x, y, x if rx == "won" else y if ry == "won" else None)
    return rows


def table_pairs(game, mode, seats, ref, at):
    """seats: [(seat, grower_id, result)] of a finished game at a table."""
    rows = []
    teams = game == "chess4" and mode == "teams"
    for i, (s1, x, r1) in enumerate(seats):
        for s2, y, r2 in seats[i + 1:]:
            if teams and s1 % 2 == s2 % 2:        # (chess for four in teams: seats 0 and 2 against 1 and 3)
                continue
            if r1 == "draw" and r2 == "draw":
                _add(rows, game, ref, at, x, y, None)
            elif r1 == "win" and r2 == "loss":
                _add(rows, game, ref, at, x, y, x)
            elif r2 == "win" and r1 == "loss":
                _add(rows, game, ref, at, x, y, y)
    return rows


def _setting(conn, key):
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def _set(conn, key, value):
    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))


def sync(conn=None):
    """Bring the fights up to date with the games' own records: matches past the last one done, and tables
    that finished since. Cheap when there's nothing new. Returns how many fights it added."""
    own = conn is None
    conn = conn or farm_db.get_conn()
    rows = []
    last = int(_setting(conn, "fights_match") or 0)
    top = last
    for m in conn.execute("SELECT id, game, style, data, ends_at FROM game_matches WHERE id > ? ORDER BY id", (last,)).fetchall():
        top = max(top, m["id"])
        if m["game"] == "arena" and m["style"] != "ceremony":
            try:
                rows += arena_pairs(json.loads(m["data"]), m["id"], m["ends_at"])
            except (ValueError, TypeError, KeyError):
                continue
        elif m["game"] == "football":
            ps = conn.execute("SELECT grower_id, side, result FROM game_players WHERE match_id = ?", (m["id"],)).fetchall()
            rows += football_pairs([(p[0], p[1], p[2]) for p in ps], m["id"], m["ends_at"])
    since = _setting(conn, "fights_tables") or ""
    newest = since
    for t in conn.execute("SELECT id, game, mode, ended_at FROM game_tables WHERE status = 'over' AND ended_at IS NOT NULL AND ended_at >= ?",
                          (since,)).fetchall():
        newest = max(newest, t["ended_at"])
        seats = conn.execute("SELECT seat, grower_id, result FROM game_seats WHERE table_id = ? ORDER BY seat", (t["id"],)).fetchall()
        rows += table_pairs(t["game"], t["mode"], [(s[0], s[1], s[2]) for s in seats], t["id"], t["ended_at"])
    added = 0
    if rows:
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO hero_fights (kind, ref, at, a, b, winner) VALUES (?, ?, ?, ?, ?, ?)", rows)
        added = conn.total_changes - before
    if top != last:
        _set(conn, "fights_match", top)
    if newest != since:
        _set(conn, "fights_tables", newest)
    if rows or top != last or newest != since:
        conn.commit()
    if own:
        conn.close()
    return added


# ---------------------------------------------------------------- the numbers
def ratio(wins, losses):
    """Wins for each loss (no losses: the wins themselves)."""
    return round(wins / losses, 2) if losses else float(wins)


def _blank():
    return {"fights": 0, "wins": 0, "losses": 0, "draws": 0}


def _finish(r):
    r["ratio"] = ratio(r["wins"], r["losses"])
    r["win_pct"] = round(100 * r["wins"] / r["fights"]) if r["fights"] else None
    r["unbeaten"] = r["fights"] > 0 and r["losses"] == 0
    return r


def _rows(conn, days, kinds, who=None):
    kinds = [k for k in (kinds or KINDS) if k in KINDS] or ["arena"]
    q = ",".join("?" * len(kinds))
    sql = (f"SELECT kind, ref, at, a, b, winner FROM hero_fights WHERE kind IN ({q}) AND at <= ? AND at >= ?"
           + (" AND (a = ? OR b = ?)" if who else "") + " ORDER BY at, kind, ref")
    args = [*kinds, _now(), _since(days)] + ([who, who] if who else [])
    return conn.execute(sql, args).fetchall()


def _names(conn):
    return {r[0]: r[1] for r in conn.execute("SELECT id, name FROM growers WHERE deleted_at IS NULL")}


def record(grower_id, days=None, kinds=None):
    """One hero's fights: totals, ratio, streaks, each kind, and the record against every opponent."""
    conn = farm_db.get_conn()
    sync(conn)
    rows = _rows(conn, days, kinds, grower_id)
    names = _names(conn)
    conn.close()
    me = _blank()
    by_kind, vs, run, best, last = {}, {}, 0, 0, None
    for r in rows:
        other = r["b"] if r["a"] == grower_id else r["a"]
        if other not in names:          # (a hero in the recycle bin)
            continue
        res = "draws" if r["winner"] is None else "wins" if r["winner"] == grower_id else "losses"
        for box in (me, by_kind.setdefault(r["kind"], _blank()), vs.setdefault(other, _blank())):
            box["fights"] += 1
            box[res] += 1
        vs[other]["last"] = r["at"]
        vs[other]["last_result"] = res
        run = run + 1 if res == "wins" else 0
        best = max(best, run)
        last = res
    streak, n = None, 0                  # the streak going on now: wins, losses or draws in a row
    for r in reversed(rows):
        other = r["b"] if r["a"] == grower_id else r["a"]
        if other not in names:
            continue
        res = "draws" if r["winner"] is None else "wins" if r["winner"] == grower_id else "losses"
        if streak is None:
            streak = res
        if res != streak:
            break
        n += 1
    _finish(me)
    me["best_streak"] = best
    me["streak"] = {"kind": streak, "n": n} if streak else None
    me["kinds"] = [dict(_finish(v), kind=k, **KINDS[k]) for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1]["fights"])]
    opp = [dict(_finish(v), id=o, name=names[o]) for o, v in vs.items()]
    opp.sort(key=lambda x: (-x["fights"], -x["wins"], x["name"].lower()))
    me["opponents"] = opp
    me["opponents_n"] = len(opp)
    lost = [o for o in opp if o["losses"] > 0]
    beat = [o for o in opp if o["wins"] > 0]
    me["nemesis"] = max(lost, key=lambda o: (o["losses"] - o["wins"], o["losses"]), default=None)
    me["favourite"] = max(beat, key=lambda o: (o["wins"] - o["losses"], o["wins"]), default=None)
    me["rival"] = max(opp, key=lambda o: (o["fights"], -abs(o["wins"] - o["losses"])), default=None)
    me["last"] = last
    return me


def board(days=None, kinds=None):
    """Every hero with a fight: wins, losses, draws, ratio, win rate, opponents met. Best ratio first
    (more fights first when it's the same)."""
    conn = farm_db.get_conn()
    sync(conn)
    rows = _rows(conn, days, kinds)
    names = _names(conn)
    conn.close()
    by, met = {}, {}
    for r in rows:
        a, b = r["a"], r["b"]
        if a not in names or b not in names:
            continue
        for me, other in ((a, b), (b, a)):
            box = by.setdefault(me, _blank())
            box["fights"] += 1
            box["draws" if r["winner"] is None else "wins" if r["winner"] == me else "losses"] += 1
            met.setdefault(me, set()).add(other)
    out = [dict(_finish(v), id=g, name=names[g], opponents=len(met[g])) for g, v in by.items()]
    out.sort(key=lambda x: (-x["ratio"], -x["fights"], x["name"].lower()))
    for i, r in enumerate(out, 1):
        r["rank"] = i
    return out


def grid(days=None, kinds=None, heroes=None):
    """The head-to-head grid: for the heroes with the most fights (up to GRID_MAX), each one's
    wins, losses and draws against each other one. {"heroes": [{id, name}], "cells": {a: {b: [w, l, d]}}}."""
    rows_b = board(days, kinds)
    pick = sorted(rows_b, key=lambda r: (-r["fights"], r["name"].lower()))[:heroes or GRID_MAX]
    ids = {r["id"] for r in pick}
    conn = farm_db.get_conn()
    rows = _rows(conn, days, kinds)
    conn.close()
    cells = {}
    for r in rows:
        a, b = r["a"], r["b"]
        if a not in ids or b not in ids:
            continue
        for me, other in ((a, b), (b, a)):
            c = cells.setdefault(me, {}).setdefault(other, [0, 0, 0])
            c[2 if r["winner"] is None else 0 if r["winner"] == me else 1] += 1
    order = sorted(pick, key=lambda r: (-r["ratio"], -r["fights"], r["name"].lower()))
    return {"heroes": [{"id": r["id"], "name": r["name"]} for r in order], "cells": cells}


def between(ids, before=None, kinds=None):
    """The records among a few heroes (a bout's wrestlers before it starts): {"a-b": [a's wins, b's wins, draws]}
    with a < b."""
    ids = sorted({int(i) for i in ids if i is not None})
    if len(ids) < 2:
        return {}
    conn = farm_db.get_conn()
    sync(conn)
    q = ",".join("?" * len(ids))
    kinds = [k for k in (kinds or KINDS) if k in KINDS]
    kq = ",".join("?" * len(kinds))
    rows = conn.execute(f"SELECT a, b, winner FROM hero_fights WHERE a IN ({q}) AND b IN ({q}) AND kind IN ({kq}) AND at <= ?",
                        (*ids, *ids, *kinds, before or _now())).fetchall()
    conn.close()
    out = {}
    for r in rows:
        c = out.setdefault(f"{r['a']}-{r['b']}", [0, 0, 0])
        c[2 if r["winner"] is None else 0 if r["winner"] == r["a"] else 1] += 1
    return out


def summary(days=None, kinds=None):
    """For the numbers page: how many fights, of which kinds, draws, and the pair who met most."""
    conn = farm_db.get_conn()
    sync(conn)
    rows = _rows(conn, days, kinds)
    names = _names(conn)
    conn.close()
    by_kind, pairs, draws = {}, {}, 0
    for r in rows:
        by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1
        draws += r["winner"] is None
        if r["a"] in names and r["b"] in names:
            pairs[(r["a"], r["b"])] = pairs.get((r["a"], r["b"]), 0) + 1
    top = max(pairs.items(), key=lambda kv: kv[1], default=None)
    return {"fights": len(rows), "draws": draws, "kinds": [dict(KINDS[k], kind=k, n=n) for k, n in sorted(by_kind.items(), key=lambda kv: -kv[1])],
            "pair": {"names": [names[top[0][0]], names[top[0][1]]], "ids": list(top[0]), "n": top[1]} if top else None}


def forget(grower_id, conn):
    """A hero deleted for good: their fights go too."""
    conn.execute("DELETE FROM hero_fights WHERE a = ? OR b = ?", (grower_id, grower_id))
