"""Texas Hold'em for the games corner, with play chips only.

The station is the dealer: it shuffles (with the operating system's random numbers), deals, keeps every player's two
cards secret (a phone only ever gets its own; the table screen gets none until the showdown), runs the betting and
works out who wins, side pots and all. Chips are pretend: never connected to wallets, payments or the registers, never
bought, sold or cashed out. Playing for money would be gambling; this is a card game.

The game: everyone starts with 1,000 chips; blinds 10 and 20, doubling every 12 hands so a game ends in good time.
The button moves round each hand. Two players: the button posts the small blind and acts first before the flop.
A raise must be at least the size of the last raise (or all in). When every other player has folded, the last one
takes the pot without showing. When the betting can't go on (everyone left is all in), the rest of the board is
dealt at once. Whoever runs out of chips is out; the last player with chips wins the game.
"""
import copy
import secrets
from datetime import datetime
from itertools import combinations

RANKS = "23456789TJQKA"
SUITS = "shdc"
START_CHIPS = 1000
BLINDS = (10, 20)
BLINDS_UP_EVERY = 12
CATEGORY = ["High card", "Pair", "Two pair", "Three of a kind", "Straight", "Flush", "Full house", "Four of a kind", "Straight flush"]
WORD = {14: "Ace", 13: "King", 12: "Queen", 11: "Jack", 10: "Ten", 9: "Nine", 8: "Eight", 7: "Seven", 6: "Six", 5: "Five", 4: "Four",
        3: "Three", 2: "Two"}
PLURAL = {6: "Sixes"}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _value(card):
    return RANKS.index(card[0]) + 2


def new_deck():
    cards = [r + s for r in RANKS for s in SUITS]
    secrets.SystemRandom().shuffle(cards)
    return cards


# ---------------------------------------------------------------- hands
def rank5(cards):
    """(category, tie-breakers) of five cards; bigger is better."""
    vals = sorted((_value(c) for c in cards), reverse=True)
    flush = len({c[1] for c in cards}) == 1
    uniq = sorted(set(vals), reverse=True)
    straight_top = None
    if len(uniq) == 5:
        if uniq[0] - uniq[4] == 4:
            straight_top = uniq[0]
        elif uniq == [14, 5, 4, 3, 2]:
            straight_top = 5                                  # the wheel: A-2-3-4-5
    counts = sorted(((vals.count(v), v) for v in uniq), reverse=True)
    if straight_top and flush:
        return (8, [straight_top])
    if counts[0][0] == 4:
        return (7, [counts[0][1], counts[1][1]])
    if counts[0][0] == 3 and counts[1][0] == 2:
        return (6, [counts[0][1], counts[1][1]])
    if flush:
        return (5, vals)
    if straight_top:
        return (4, [straight_top])
    if counts[0][0] == 3:
        return (3, [counts[0][1]] + [v for c, v in counts[1:]])
    if counts[0][0] == 2 and counts[1][0] == 2:
        return (2, [counts[0][1], counts[1][1], counts[2][1]])
    if counts[0][0] == 2:
        return (1, [counts[0][1]] + [v for c, v in counts[1:]])
    return (0, vals)


def best(cards):
    """The best five of up to seven cards: (rank, the five cards)."""
    if len(cards) < 5:
        return None, list(cards)
    return max(((rank5(c), list(c)) for c in combinations(cards, 5)), key=lambda x: x[0])


def _plural(v):
    return PLURAL.get(v) or WORD[v] + "s"


def describe(rank):
    if not rank:
        return ""
    cat, t = rank
    if cat == 8:
        return "Royal flush" if t[0] == 14 else f"Straight flush, {WORD[t[0]]} high"
    if cat == 7:
        return f"Four {_plural(t[0])}"
    if cat == 6:
        return f"Full house, {_plural(t[0])} over {_plural(t[1])}"
    if cat == 5:
        return f"Flush, {WORD[t[0]]} high"
    if cat == 4:
        return f"Straight, {WORD[t[0]]} high"
    if cat == 3:
        return f"Three {_plural(t[0])}"
    if cat == 2:
        return f"Two pair, {_plural(t[0])} and {_plural(t[1])}"
    if cat == 1:
        return f"Pair of {_plural(t[0])}"
    return f"High card, {WORD[t[0]]}"


def hint(hand, board):
    """What a player has now (for their phone): "Pair of Kings", or their two cards before the flop."""
    if len(board) < 3:
        a, b = sorted((_value(c) for c in hand), reverse=True)
        return f"Pair of {_plural(a)}" if a == b else f"{WORD[a]} and {WORD[b]}" + (" suited" if hand[0][1] == hand[1][1] else "")
    return describe(best(hand + board)[0])


# ---------------------------------------------------------------- the game
def new(seats):
    """A game for the players at these seats (at least two)."""
    if len(seats) < 2:
        raise ValueError("At least two players.")
    return {"players": [{"seat": s, "chips": START_CHIPS, "bet": 0, "total": 0, "folded": False, "allin": False, "out": False,
                         "hand": [], "acted": False, "last": None} for s in sorted(seats)],
            "dealer": -1, "blinds": list(BLINDS), "hand_no": 0, "deck": [], "board": [], "street": "waiting", "turn": None,
            "bet": 0, "min_raise": BLINDS[1], "log": [], "result": None, "winner": None, "at": _now(), "sb": None, "bb": None}


def _in_hand(p):
    return not p["out"] and not p["folded"]


def _can_act(p):
    return _in_hand(p) and not p["allin"]


def _after(st, i, test):
    n = len(st["players"])
    for k in range(1, n + 1):
        j = (i + k) % n
        if test(st["players"][j]):
            return j
    return None


def _put(st, i, amount):
    p = st["players"][i]
    amount = max(0, min(amount, p["chips"]))
    p["chips"] -= amount
    p["bet"] += amount
    p["total"] += amount
    if p["chips"] == 0:
        p["allin"] = True
    return amount


def _say(st, seat, text):
    st["log"] = (st["log"] + [{"seat": seat, "text": text, "hand": st["hand_no"]}])[-60:]


def start_hand(st):
    """Shuffles, moves the button, posts the blinds and deals two cards each."""
    st = copy.deepcopy(st)
    if st["winner"] is not None:
        raise ValueError("The game is over.")
    if st["street"] not in ("waiting", "showdown"):
        raise ValueError("A hand is being played.")
    alive = [i for i, p in enumerate(st["players"]) if not p["out"]]
    if len(alive) < 2:
        raise ValueError("Not enough players with chips.")
    st["hand_no"] += 1
    if st["hand_no"] > 1 and (st["hand_no"] - 1) % BLINDS_UP_EVERY == 0:
        st["blinds"] = [b * 2 for b in st["blinds"]]
        _say(st, None, f"Blinds up: {st['blinds'][0]} and {st['blinds'][1]}")
    for p in st["players"]:
        p.update({"bet": 0, "total": 0, "folded": False, "allin": False, "hand": [], "acted": False, "last": None})
    st["dealer"] = _after(st, st["dealer"] if st["dealer"] >= 0 else -1, lambda p: not p["out"])
    st["deck"], st["board"], st["result"] = new_deck(), [], None
    for _ in range(2):
        i = st["dealer"]
        for _k in range(len(alive)):
            i = _after(st, i, lambda p: not p["out"])
            st["players"][i]["hand"].append(st["deck"].pop())
    if len(alive) == 2:
        sb, bb = st["dealer"], _after(st, st["dealer"], lambda p: not p["out"])
    else:
        sb = _after(st, st["dealer"], lambda p: not p["out"])
        bb = _after(st, sb, lambda p: not p["out"])
    _put(st, sb, st["blinds"][0])
    _put(st, bb, st["blinds"][1])
    st["sb"], st["bb"] = sb, bb
    st["bet"] = max(st["players"][sb]["bet"], st["players"][bb]["bet"])
    st["min_raise"] = st["blinds"][1]
    st["street"] = "preflop"
    _say(st, None, f"Hand {st['hand_no']}: blinds {st['blinds'][0]} and {st['blinds'][1]}")
    st["turn"] = _after(st, bb, _can_act)
    st["at"] = _now()
    if st["turn"] is None or _round_done(st):
        _next_street(st)
    return st


def _round_done(st):
    """Is this round of betting over? Everyone who can still bet has acted and matched the bet (one player left who
    can bet, against all-ins, only has to match it: nobody could answer a raise)."""
    if sum(1 for p in st["players"] if _in_hand(p)) <= 1:
        return True
    able = [p for p in st["players"] if _can_act(p)]
    if not able:
        return True
    if len(able) == 1:
        return able[0]["bet"] >= st["bet"]
    return all(p["acted"] and p["bet"] == st["bet"] for p in able)


def options(st, seat):
    """What the player at this seat may do now: {fold, check, call, min_to, max_to} (or None if it isn't their turn)."""
    if st["turn"] is None or st["players"][st["turn"]]["seat"] != seat:
        return None
    p = st["players"][st["turn"]]
    to_call = min(st["bet"] - p["bet"], p["chips"])
    most = p["bet"] + p["chips"]
    least = min(st["bet"] + st["min_raise"], most)
    return {"fold": True, "check": to_call == 0, "call": to_call, "min_to": least, "max_to": most,
            "can_raise": most > st["bet"], "bet": st["bet"], "pot": pot(st)}


def pot(st):
    return sum(p["total"] for p in st["players"])


def act(st, seat, action, amount=None):
    """A player's turn: fold, check, call, raise (to an amount: their whole bet this round) or allin."""
    st = copy.deepcopy(st)
    if st["turn"] is None or st["players"][st["turn"]]["seat"] != seat:
        raise ValueError("It isn't your turn.")
    i = st["turn"]
    p = st["players"][i]
    o = options(st, seat)
    if action == "fold":
        p["folded"] = True
        _say(st, seat, "folds")
    elif action == "check":
        if not o["check"]:
            raise ValueError(f"You need to call {o['call']} (or fold).")
        _say(st, seat, "checks")
    elif action == "call":
        if o["call"] == 0:
            _say(st, seat, "checks")
        else:
            put = _put(st, i, o["call"])
            _say(st, seat, f"calls {put}" + (" (all in)" if p["allin"] else ""))
    elif action in ("raise", "allin"):
        to = o["max_to"] if action == "allin" else int(amount or 0)
        if not o["can_raise"] and action == "raise":
            raise ValueError("You can only call or fold.")
        if to > o["max_to"]:
            raise ValueError(f"You have {o['max_to']} at most.")
        if to < o["min_to"] and to != o["max_to"]:
            raise ValueError(f"Raise to at least {o['min_to']}.")
        if to <= st["bet"]:                                   # all in for less than a call
            put = _put(st, i, to - p["bet"])
            _say(st, seat, f"calls {put} (all in)")
        else:
            raise_by = to - st["bet"]
            _put(st, i, to - p["bet"])
            if raise_by >= st["min_raise"]:
                st["min_raise"] = raise_by
            word = "bets" if st["bet"] == 0 else "raises to"
            st["bet"] = to
            for q in st["players"]:
                if q is not p and _can_act(q):
                    q["acted"] = False                         # everyone answers the raise
            _say(st, seat, f"{word} {to}" + (" (all in)" if p["allin"] else ""))
    else:
        raise ValueError("Fold, check, call or raise.")
    p["acted"] = True
    p["last"] = action
    st["at"] = _now()
    _advance(st)
    return st


def fold_for(st, seat):
    """A player who walked away: the table folds (or checks) for them."""
    i = st["turn"]
    if i is None or st["players"][i]["seat"] != seat:
        raise ValueError("It isn't their turn.")
    o = options(st, seat)
    return act(st, seat, "check" if o["check"] else "fold")


def _advance(st):
    if sum(1 for p in st["players"] if _in_hand(p)) == 1:
        _win_uncontested(st)
        return
    if _round_done(st):
        _next_street(st)
    else:
        st["turn"] = _after(st, st["turn"], lambda q: _can_act(q) and (not q["acted"] or q["bet"] < st["bet"]))


def _next_street(st):
    while True:
        for p in st["players"]:
            p["bet"], p["acted"] = 0, False
        st["bet"], st["min_raise"] = 0, st["blinds"][1]
        if st["street"] == "preflop":
            st["deck"].pop()
            st["board"] += [st["deck"].pop() for _ in range(3)]
            st["street"] = "flop"
        elif st["street"] in ("flop", "turn"):
            st["deck"].pop()
            st["board"].append(st["deck"].pop())
            st["street"] = "turn" if st["street"] == "flop" else "river"
        else:
            _showdown(st)
            return
        able = [p for p in st["players"] if _can_act(p)]
        if len(able) >= 2:
            st["turn"] = _after(st, st["dealer"], _can_act)
            return
        # (one or nobody can bet any more: the rest of the board comes at once)


def _pots(st):
    """[(amount, eligible player indexes)], main pot first."""
    players = st["players"]
    levels = sorted({p["total"] for p in players if _in_hand(p) and p["total"] > 0})
    out, prev = [], 0
    for lvl in levels:
        amount = sum(max(0, min(p["total"], lvl) - prev) for p in players)
        elig = [i for i, p in enumerate(players) if _in_hand(p) and p["total"] >= lvl]
        if amount:
            out.append([amount, elig])
        prev = lvl
    extra = sum(max(0, p["total"] - prev) for p in players)       # (folded chips above every contender's level)
    if extra and out:
        out[-1][0] += extra
    return out


def _showdown(st):
    players = st["players"]
    ranks = {i: best(p["hand"] + st["board"]) for i, p in enumerate(players) if _in_hand(p)}
    result = {"pots": [], "shown": {}, "uncontested": False}
    for i, (rank, five) in ranks.items():
        result["shown"][str(players[i]["seat"])] = {"hand": players[i]["hand"], "name": describe(rank), "best": five}
    for amount, elig in _pots(st):
        top = max(ranks[i][0] for i in elig)
        winners = [i for i in elig if ranks[i][0] == top]
        share, odd = divmod(amount, len(winners))
        order = sorted(winners, key=lambda i: (i - st["dealer"] - 1) % len(players))
        for k, i in enumerate(order):
            players[i]["chips"] += share + (1 if k < odd else 0)
        result["pots"].append({"amount": amount, "winners": [players[i]["seat"] for i in winners], "hand": describe(top)})
        _say(st, None, " and ".join(f"#{players[i]['seat']}" for i in winners) + (" wins " if len(winners) == 1 else " share ")
             + f"{amount} with {describe(top).lower()}")
    _end_hand(st, result)


def _win_uncontested(st):
    i = next(k for k, p in enumerate(st["players"]) if _in_hand(p))
    amount = pot(st)
    st["players"][i]["chips"] += amount
    _say(st, st["players"][i]["seat"], f"takes {amount}")
    _end_hand(st, {"pots": [{"amount": amount, "winners": [st["players"][i]["seat"]], "hand": None}], "shown": {}, "uncontested": True})


def _end_hand(st, result):
    st["result"] = result
    st["street"] = "showdown"
    st["turn"] = None
    for p in st["players"]:
        p["bet"] = 0
        if p["chips"] == 0 and not p["out"]:
            p["out"] = True
            _say(st, p["seat"], "is out of chips")
    alive = [p for p in st["players"] if not p["out"]]
    if len(alive) == 1:
        st["winner"] = alive[0]["seat"]


def leave(st, seat):
    """A player leaves the game: their hand is folded and they're out."""
    st = copy.deepcopy(st)
    i = next((k for k, p in enumerate(st["players"]) if p["seat"] == seat), None)
    if i is None or st["players"][i]["out"]:
        raise ValueError("You aren't in this game.")
    if st["turn"] == i:
        st = act(st, seat, "fold")
    p = st["players"][i]
    p["folded"] = True
    if st["street"] not in ("waiting", "showdown") and sum(1 for q in st["players"] if _in_hand(q)) == 1:
        _win_uncontested(st)
    p["out"] = True
    p["chips"] = 0
    _say(st, seat, "left the game")
    alive = [q for q in st["players"] if not q["out"]]
    if len(alive) == 1:
        st["winner"] = alive[0]["seat"]
        st["turn"] = None
    return st


# ---------------------------------------------------------------- what each screen may see
def public(st):
    """What everyone may see (the table screen): never anyone's cards, except at the showdown."""
    shown = (st["result"] or {}).get("shown", {}) if st["street"] == "showdown" else {}
    return {"street": st["street"], "board": st["board"], "pot": pot(st), "bet": st["bet"], "blinds": st["blinds"], "hand_no": st["hand_no"],
            "dealer": st["players"][st["dealer"]]["seat"] if st["dealer"] >= 0 else None,
            "turn": st["players"][st["turn"]]["seat"] if st["turn"] is not None else None, "winner": st["winner"],
            "result": {k: v for k, v in (st["result"] or {}).items() if k != "shown"} if st["result"] else None, "shown": shown,
            "players": [{"seat": p["seat"], "chips": p["chips"], "bet": p["bet"], "total": p["total"], "folded": p["folded"],
                         "allin": p["allin"], "out": p["out"], "last": p["last"], "cards": len(p["hand"]) if not p["out"] else 0,
                         "sb": i == st["sb"], "bb": i == st["bb"]} for i, p in enumerate(st["players"])],
            "log": st["log"][-12:], "at": st["at"]}


def private(st, seat):
    """A player's own view: the table, plus their two cards, what they have, and what they may do."""
    v = public(st)
    p = next((q for q in st["players"] if q["seat"] == seat), None)
    if p:
        v["hand"] = p["hand"]
        v["hint"] = hint(p["hand"], st["board"]) if p["hand"] and not p["folded"] else ""
        v["options"] = options(st, seat)
    return v
