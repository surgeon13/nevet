"""Chess for Nevet's games corner: the rules, kept on the station, so nobody can cheat and everyone watching sees the
same board.

Two boards:

- chess: the usual 8x8 for two players (white moves first). All the rules: castling, en passant, promotion, check,
  checkmate, stalemate, and draws by agreement, by too little material to mate, by the same position three times,
  and after 50 moves each without a capture or a pawn move.
- chess4: four players on a cross: 14x14 without its 3x3 corners (160 squares). Red at the bottom, Blue on the
  left, Yellow at the top, Green on the right, each with the usual army (queen on their left, king on their right),
  playing in that order (clockwise). Pawns promote on reaching the middle (their 8th rank). No en passant.
  Kings are never taken: a player who can't get out of check is out (checkmated), as is one with no move at all
  on their turn (stalemated); their pieces stay on the board in grey, as walls anyone can take.
  * teams: Red and Yellow against Blue and Green. Checkmate either of the other team and your team wins.
  * ffa (free-for-all): points for taking pieces (pawn 1, knight 3, bishop 3, rook 5, queen 9, a promoted queen 1,
    grey pieces 0) and 20 for a checkmate. When one king is left, the most points wins.

A game's state is plain JSON (kept in the database); play(state, move) checks a move and returns the next state.
Squares are (x, y) from the bottom left of the board as Red (or white) sees it; names like e4 (files a-n, ranks
1-14).
"""
import copy
import json

KNIGHT = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))
KING = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
VALUES = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 0}
MATE_POINTS = 20
PROMOS = ("Q", "R", "B", "N")
BACK = "RNBQKBNR"                              # from the player's left to right

VARIANTS = {
    "chess": {"size": 8, "seats": [
        {"color": "white", "name": "White", "fwd": (0, 1)},
        {"color": "black", "name": "Black", "fwd": (0, -1)}], "modes": ["standard"]},
    "chess4": {"size": 14, "seats": [
        {"color": "red", "name": "Red", "fwd": (0, 1), "team": 0},
        {"color": "blue", "name": "Blue", "fwd": (1, 0), "team": 1},
        {"color": "yellow", "name": "Yellow", "fwd": (0, -1), "team": 0},
        {"color": "green", "name": "Green", "fwd": (-1, 0), "team": 1}], "modes": ["teams", "ffa"]},
}


def seats(variant):
    return VARIANTS[variant]["seats"]


def valid(variant, x, y):
    n = VARIANTS[variant]["size"]
    if not (0 <= x < n and 0 <= y < n):
        return False
    if variant == "chess4" and (x < 3 or x > 10) and (y < 3 or y > 10):
        return False
    return True


def name(variant, sq):
    return "abcdefghijklmn"[sq[0]] + str(sq[1] + 1)


def _right(fwd):
    return (fwd[1], -fwd[0])


def _start_rank(variant, seat):
    """Where a seat's back rank and pawns start: (a square on the back rank, the direction along it to the right)."""
    n = VARIANTS[variant]["size"]
    fx, fy = seats(variant)[seat]["fwd"]
    rx, ry = _right((fx, fy))
    if variant == "chess":
        return ((0, 0) if seat == 0 else (7, 7)), (rx, ry)
    left = {0: (3, 0), 1: (0, 10), 2: (10, 13), 3: (13, 3)}[seat]
    return left, (rx, ry)


def new(variant="chess", mode=None):
    """A new game."""
    if variant not in VARIANTS:
        raise ValueError("No such chess.")
    mode = mode if mode in VARIANTS[variant]["modes"] else VARIANTS[variant]["modes"][0]
    board = {}
    for seat, info in enumerate(seats(variant)):
        fx, fy = info["fwd"]
        (lx, ly), (rx, ry) = _start_rank(variant, seat)
        order = BACK if variant == "chess4" or seat == 0 else BACK[::-1]      # (two players: both queens on the d-file)
        for i, t in enumerate(order):
            board[(lx + rx * i, ly + ry * i)] = [seat, t, 0, 0]
            board[(lx + rx * i + fx, ly + ry * i + fy)] = [seat, "P", 0, 0]
    st = {"variant": variant, "mode": mode, "board": _out(board), "turn": 0, "out": [], "ep": None, "half": 0, "moves": 0,
          "points": [0] * len(seats(variant)), "history": [], "reps": {}, "result": None, "draw_offer": None, "check": []}
    st["reps"][_key(st, board)] = 1
    return st


def _out(board):
    return {f"{x},{y}": p for (x, y), p in board.items()}


def _in(st):
    return {tuple(int(v) for v in k.split(",")): list(p) for k, p in st["board"].items()}


def _key(st, board):
    return json.dumps([sorted((f"{x},{y}", p[0], p[1], p[2] if p[1] in "KR" else 0) for (x, y), p in board.items()),
                       st["turn"], st["ep"], sorted(st["out"])], separators=(",", ":"))


def _active(st, seat):
    return seat not in st["out"]


def _team(st, seat):
    return seats(st["variant"])[seat].get("team", seat) if st["mode"] == "teams" else seat


def _foe(st, seat, other):
    """Does `other` play against `seat`? (Grey pieces belong to nobody.)"""
    return other != seat and _active(st, other) and _team(st, other) != _team(st, seat)


def _takeable(st, seat, piece):
    if piece[1] == "K":
        return False                                     # kings are never taken
    owner = piece[0]
    return owner != seat and (not _active(st, owner) or _team(st, owner) != _team(st, seat))


def attacked(st, board, sq, by):
    """Is a square attacked by any of the seats in `by` (active seats' pieces only)?"""
    v = st["variant"]
    x, y = sq
    for dx, dy in KNIGHT:
        p = board.get((x + dx, y + dy))
        if p and p[1] == "N" and p[0] in by:
            return True
    for dx, dy in KING:
        p = board.get((x + dx, y + dy))
        if p and p[1] == "K" and p[0] in by:
            return True
    for dirs, kinds in ((DIAG, "BQ"), (ORTHO, "RQ")):
        for dx, dy in dirs:
            cx, cy = x + dx, y + dy
            while valid(v, cx, cy):
                p = board.get((cx, cy))
                if p:
                    if p[1] in kinds and p[0] in by:
                        return True
                    break
                cx, cy = cx + dx, cy + dy
    for s in by:                                          # a pawn of seat s attacks one step forward and to a side
        fx, fy = seats(v)[s]["fwd"]
        rx, ry = _right((fx, fy))
        for side in (1, -1):
            p = board.get((x - fx - rx * side, y - fy - ry * side))
            if p and p[1] == "P" and p[0] == s:
                return True
    return False


def _foes(st, seat):
    return [s for s in range(len(seats(st["variant"]))) if _foe(st, seat, s)]


def _king(board, seat):
    for sq, p in board.items():
        if p[0] == seat and p[1] == "K":
            return sq
    return None


def in_check(st, board, seat):
    k = _king(board, seat)
    return bool(k and attacked(st, board, k, _foes(st, seat)))


def _promo_square(v, seat, sq):
    fx, fy = seats(v)[seat]["fwd"]
    if v == "chess":
        return sq[1] == (7 if fy == 1 else 0)
    x, y = sq
    return {(0, 1): y >= 7, (1, 0): x >= 7, (0, -1): y <= 6, (-1, 0): x <= 6}[(fx, fy)]


def _pawn_home(v, seat, sq):
    (lx, ly), _ = _start_rank(v, seat)
    fx, fy = seats(v)[seat]["fwd"]
    return (sq[0] - lx) * fx + (sq[1] - ly) * fy == 1 if fx or fy else False


def _pseudo(st, board, seat):
    """Moves by the rules of each piece, before checking that the mover's king is left safe."""
    v = st["variant"]
    out = []
    for (x, y), p in list(board.items()):
        if p[0] != seat:
            continue
        t = p[1]

        def add(tx, ty, flag=None):
            if _promo_square(v, seat, (tx, ty)) and t == "P":
                for pr in PROMOS:
                    out.append(((x, y), (tx, ty), pr, flag))
            else:
                out.append(((x, y), (tx, ty), None, flag))

        if t == "P":
            fx, fy = seats(v)[seat]["fwd"]
            rx, ry = _right((fx, fy))
            one = (x + fx, y + fy)
            if valid(v, *one) and one not in board:
                add(*one)
                two = (x + 2 * fx, y + 2 * fy)
                if not p[2] and _pawn_home(v, seat, (x, y)) and valid(v, *two) and two not in board:
                    add(*two, flag="double")
            for side in (1, -1):
                c = (x + fx + rx * side, y + fy + ry * side)
                if not valid(v, *c):
                    continue
                q = board.get(c)
                if q and _takeable(st, seat, q):
                    add(*c)
                elif st["ep"] and tuple(st["ep"][0]) == c and st["ep"][2] != seat and _foe(st, seat, st["ep"][2]):
                    add(*c, flag="ep")
        elif t in "NK":
            for dx, dy in (KNIGHT if t == "N" else KING):
                c = (x + dx, y + dy)
                if valid(v, *c):
                    q = board.get(c)
                    if not q or _takeable(st, seat, q):
                        add(*c)
        else:
            dirs = DIAG if t == "B" else ORTHO if t == "R" else DIAG + ORTHO
            for dx, dy in dirs:
                cx, cy = x + dx, y + dy
                while valid(v, cx, cy):
                    q = board.get((cx, cy))
                    if q:
                        if _takeable(st, seat, q):
                            add(cx, cy)
                        break
                    add(cx, cy)
                    cx, cy = cx + dx, cy + dy
        if t == "K" and not p[2]:
            out += _castles(st, board, seat, (x, y))
    return out


def _castles(st, board, seat, k):
    v = st["variant"]
    foes = _foes(st, seat)
    if attacked(st, board, k, foes):
        return []
    out = []
    rx, ry = _right(seats(v)[seat]["fwd"])
    for d in (1, -1):
        dx, dy = rx * d, ry * d
        cx, cy, between = k[0] + dx, k[1] + dy, []
        while valid(v, cx, cy) and (cx, cy) not in board:
            between.append((cx, cy))
            cx, cy = cx + dx, cy + dy
        rook = board.get((cx, cy))
        if not rook or rook[0] != seat or rook[1] != "R" or rook[2] or len(between) < 2:
            continue
        passes = [(k[0] + dx, k[1] + dy), (k[0] + 2 * dx, k[1] + 2 * dy)]
        if any(attacked(st, board, sq, foes) for sq in passes):
            continue
        out.append((k, passes[1], None, "castle"))
    return out


def _apply(st, board, mv):
    """The board after a move (no checks), and what was taken."""
    b = dict(board)
    (fx, fy), (tx, ty), promo, flag = mv
    p = list(b.pop((fx, fy)))
    taken = b.get((tx, ty))
    if flag == "ep":
        victim = tuple(st["ep"][1])
        taken = b.pop(victim, None)
    if flag == "castle":
        dx, dy = (1 if tx > fx else -1 if tx < fx else 0), (1 if ty > fy else -1 if ty < fy else 0)
        cx, cy = tx + dx, ty + dy
        while (cx, cy) not in b:
            cx, cy = cx + dx, cy + dy
        rook = list(b.pop((cx, cy)))
        rook[2] = 1
        b[(fx + dx, fy + dy)] = rook
    p[2] = 1
    if promo:
        p[1], p[3] = promo, 1
    b[(tx, ty)] = p
    return b, taken


def _legal(st, board, seat):
    return [mv for mv in _pseudo(st, board, seat) if not in_check(st, _apply(st, board, mv)[0], seat)]


def legal_moves(st, seat=None):
    """The legal moves of the seat to move (or another seat), as [{"from": "x,y", "to": "x,y", "promo"}]."""
    if st["result"]:
        return []
    seat = st["turn"] if seat is None else seat
    return [{"from": f"{a[0]},{a[1]}", "to": f"{b[0]},{b[1]}", "promo": pr} for a, b, pr, _ in _legal(st, _in(st), seat)]


def _sq(s):
    try:
        x, y = (int(v) for v in str(s).split(","))
        return x, y
    except ValueError:
        raise ValueError("That isn't a square.")


def _insufficient(board):
    rest = [p for p in board.values() if p[1] != "K"]
    return not rest or (len(rest) == 1 and rest[0][1] in "BN")


def _next_turn(st, board, seat):
    n = len(seats(st["variant"]))
    s = seat
    for _ in range(n):
        s = (s + 1) % n
        if _active(st, s):
            return s
    return seat


def _finish(st, result):
    st["result"] = result
    st["draw_offer"] = None


def _end_4p(st, board, by=None):
    """Four players: who's out (checkmated or stalemated on their turn), and whether the game is over."""
    n = len(seats(st["variant"]))
    changed = True
    while changed and not st["result"]:
        changed = False
        for s in range(n):
            if not _active(st, s) or st["result"]:
                continue
            check = in_check(st, board, s)
            if (check or s == st["turn"]) and not _legal(st, board, s):
                st["out"].append(s)
                why = "checkmated" if check else "stalemated"
                credit = by if check else None
                if credit is not None and st["mode"] == "ffa":
                    st["points"][credit] += MATE_POINTS
                st["history"].append({"seat": s, "event": why, "by": credit})
                if st["mode"] == "teams":
                    lost = _team(st, s)
                    win = [x for x in range(n) if _team(st, x) != lost]
                    _finish(st, {"winners": win, "how": f"{seats(st['variant'])[s]['name']} was {why}", "draw": False})
                    return
                if st["turn"] == s:
                    st["turn"] = _next_turn(st, board, s)
                changed = True
        left = [s for s in range(n) if _active(st, s)]
        if st["mode"] == "ffa" and len(left) <= 1:
            best = max(st["points"])
            top = [s for s in range(n) if st["points"][s] == best]
            win = [s for s in top if s in left] or top                     # (a tie: the king still standing wins it)
            _finish(st, {"winners": win, "how": "one king left: the most points wins", "draw": False})


def play(st, seat, move):
    """Plays a move ({"from": "x,y", "to": "x,y", "promo": "Q"}) for a seat. Returns the new state; raises
    ValueError if it isn't that seat's turn or the move isn't legal."""
    if st["result"]:
        raise ValueError("The game is over.")
    if seat != st["turn"]:
        raise ValueError("It isn't your turn.")
    board = _in(st)
    a, b = _sq(move.get("from")), _sq(move.get("to"))
    promo = move.get("promo") or None
    options = [mv for mv in _legal(st, board, seat) if mv[0] == a and mv[1] == b]
    if not options:
        raise ValueError("That move isn't allowed.")
    pick = [mv for mv in options if mv[2] == (promo or (options[0][2] and "Q"))]
    mv = pick[0] if pick else options[0]
    st = copy.deepcopy(st)
    v = st["variant"]
    piece = board[a]
    nb, taken = _apply(st, board, mv)
    st["draw_offer"] = None if st["draw_offer"] not in (None, seat) else st["draw_offer"]
    if taken and st["mode"] == "ffa" and _active(st, taken[0]):
        st["points"][seat] += 1 if taken[3] else VALUES[taken[1]]
    st["half"] = 0 if (taken or piece[1] == "P") else st["half"] + 1
    st["moves"] += 1
    if mv[3] == "double":
        fx, fy = seats(v)[seat]["fwd"]
        st["ep"] = [[a[0] + fx, a[1] + fy], [b[0], b[1]], seat] if v == "chess" else None
    else:
        st["ep"] = None
    rec = {"seat": seat, "piece": piece[1], "from": name(v, a), "to": name(v, b), "f": f"{a[0]},{a[1]}", "t": f"{b[0]},{b[1]}",
           "take": taken[1] if taken else None, "promo": mv[2], "castle": mv[3] == "castle"}
    st["board"] = _out(nb)
    st["turn"] = _next_turn(st, nb, seat)
    if v == "chess":
        other = 1 - seat
        check = in_check(st, nb, other)
        none = not _legal(st, nb, other)
        rec["check"] = check
        rec["mate"] = check and none
        st["history"].append(rec)
        key = _key(st, nb)
        st["reps"][key] = st["reps"].get(key, 0) + 1
        if check and none:
            _finish(st, {"winners": [seat], "how": "checkmate", "draw": False})
        elif none:
            _finish(st, {"winners": [], "how": "stalemate", "draw": True})
        elif _insufficient(nb):
            _finish(st, {"winners": [], "how": "not enough pieces left to checkmate", "draw": True})
        elif st["reps"][key] >= 3:
            _finish(st, {"winners": [], "how": "the same position three times", "draw": True})
        elif st["half"] >= 100:
            _finish(st, {"winners": [], "how": "50 moves each without a capture or a pawn move", "draw": True})
    else:
        rec["check"] = [s for s in range(4) if _active(st, s) and s != seat and in_check(st, nb, s)]
        st["history"].append(rec)
        _end_4p(st, nb, by=seat)
    st["check"] = [s for s in range(len(seats(v))) if _active(st, s) and in_check(st, nb, s)] if not st["result"] else []
    return st


def resign(st, seat):
    """A player gives up: two players, or teams, the others win; free-for-all, they're out."""
    if st["result"]:
        raise ValueError("The game is over.")
    st = copy.deepcopy(st)
    n = len(seats(st["variant"]))
    st["history"].append({"seat": seat, "event": "resigned"})
    if st["variant"] == "chess" or st["mode"] == "teams":
        win = [s for s in range(n) if _team(st, s) != _team(st, seat)]
        _finish(st, {"winners": win, "how": f"{seats(st['variant'])[seat]['name']} resigned", "draw": False})
        return st
    st["out"].append(seat)
    board = _in(st)
    if st["turn"] == seat:
        st["turn"] = _next_turn(st, board, seat)
    _end_4p(st, board)
    st["check"] = [s for s in range(n) if _active(st, s) and in_check(st, board, s)] if not st["result"] else []
    return st


def draw(st, seat, answer):
    """Two players: offer a draw ("offer"), or answer one ("accept" / "decline")."""
    if st["result"] or st["variant"] != "chess":
        raise ValueError("No draws here.")
    st = copy.deepcopy(st)
    if answer == "offer":
        st["draw_offer"] = seat
    elif answer == "accept" and st["draw_offer"] not in (None, seat):
        _finish(st, {"winners": [], "how": "agreed", "draw": True})
    elif answer == "decline":
        st["draw_offer"] = None
    else:
        raise ValueError("There's no draw to answer.")
    return st


def perft(st, depth):
    """Counts the move sequences `depth` moves deep (to check the rules against the known numbers)."""
    return _perft(st["variant"], st["mode"], _in(st), st["turn"], st["ep"], list(st["out"]), depth)


def _perft(v, mode, board, seat, ep, out, depth):
    s = {"variant": v, "mode": mode, "ep": ep, "out": out}
    moves = _legal(s, board, seat)
    if depth == 1:
        return len(moves)
    total = 0
    for mv in moves:
        nb, _ = _apply(s, board, mv)
        nep = None
        if mv[3] == "double" and v == "chess":
            fx, fy = seats(v)[seat]["fwd"]
            nep = [[mv[0][0] + fx, mv[0][1] + fy], list(mv[1]), seat]
        total += _perft(v, mode, nb, (seat + 1) % len(seats(v)), nep, out, depth - 1)
    return total


def from_fen(fen):
    """A two-player position from FEN (for tests and puzzles)."""
    parts = fen.split()
    board = {}
    for r, row in enumerate(parts[0].split("/")):
        x = 0
        for ch in row:
            if ch.isdigit():
                x += int(ch)
                continue
            seat = 0 if ch.isupper() else 1
            y = 7 - r
            t = ch.upper()
            moved = 0 if (t == "P" and y == (1 if seat == 0 else 6)) else 1
            board[(x, y)] = [seat, t, moved, 0]
            x += 1
    rights = parts[2] if len(parts) > 2 else "-"
    for seat, (k, h, a) in enumerate((("K", "Q", "Q"), ("k", "q", "q"))):
        y = 0 if seat == 0 else 7
        king_ok, rooks = False, {}
        for flag, rx in (((k, 7), (h, 0)) if True else ()):
            pass
        for ch, rx in ((("K", 7), ("Q", 0)) if seat == 0 else (("k", 7), ("q", 0))):
            if ch in rights and board.get((rx, y), [None, None])[:2] == [seat, "R"] and board.get((4, y), [None, None])[:2] == [seat, "K"]:
                board[(rx, y)][2] = 0
                board[(4, y)][2] = 0
    st = new("chess")
    st["board"] = _out(board)
    st["turn"] = 0 if (len(parts) < 2 or parts[1] == "w") else 1
    ep = parts[3] if len(parts) > 3 else "-"
    if ep != "-":
        ex, ey = "abcdefgh".index(ep[0]), int(ep[1]) - 1
        mover = 1 - st["turn"]
        st["ep"] = [[ex, ey], [ex, ey + (1 if mover == 0 else -1)], mover]
    st["half"] = int(parts[4]) if len(parts) > 4 else 0
    st["reps"] = {_key(st, board): 1}
    return st
