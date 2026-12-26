"""Durak ("the fool") for the games corner: two to six players, heroes or the computer.

36 cards (six up to ace), six each; the last card of the pack shows the trump suit. One player attacks, the next one
defends: every attacking card has to be beaten by a higher card of its suit, or by a trump. Everyone but the defender
may throw in more cards of the ranks already on the table, up to six in all and never more than the defender held when
the attack began. All beaten: the cards are out of the game and the defender attacks next. Can't or won't: the defender
takes them all (the others may add to them first) and misses the turn to attack. Then everyone draws back up to six,
the attacker first and the defender last. When the pack is finished, whoever runs out of cards is safe; the last one
holding cards is the durak. If the last cards go together, nobody is.

mode "throw": throw-in durak, as above. mode "pass": passing durak: before beating anything the defender may add a card
of the same rank and pass the whole attack on to the next player (if they hold enough cards to answer it).

The station shuffles and keeps the rules; a phone only ever gets its own cards. The computer's players (bot_move) decide
from their own hand and what everyone can see, never from anyone else's cards. No chips, no stakes: just a fool.
"""
import copy
import secrets
import time

RANKS = "6789TJQKA"
SUITS = "shdc"
SYMBOL = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}
MODES = {"throw": "Throw-in: everyone may add cards of the same ranks", "pass": "Passing: the defender may also pass the attack on"}
HAND = 6
MOST = 6                                              # attacking cards in one round
BOTS = [("Potato", "🥔"), ("Cabbage", "🥬"), ("Pumpkin", "🎃"), ("Carrot", "🥕"), ("Garlic", "🧄")]


def new_deck():
    cards = [r + s for r in RANKS for s in SUITS]
    secrets.SystemRandom().shuffle(cards)
    return cards


def value(card):
    return RANKS.index(card[0])


def face(card):
    return ("10" if card[0] == "T" else card[0]) + SYMBOL[card[1]]


def beats(card, attack, trump):
    """Does this card beat that one?"""
    if card[1] == attack[1]:
        return value(card) > value(attack)
    return card[1] == trump


# ---------------------------------------------------------------- the game
def new(seats, bots=None, mode="throw"):
    """A game: seats of the heroes, and {seat: which computer player (0-4)}. The lowest trump attacks first."""
    bots = bots or {}
    order = sorted([*seats, *bots])
    if not 2 <= len(order) <= 6:
        raise ValueError("Durak is for two to six players.")
    deck = new_deck()                                 # (cards are drawn from the end; deck[0], drawn last, shows the trumps)
    st = {"mode": mode if mode in MODES else "throw", "trump_card": deck[0], "trump": deck[0][1], "deck": deck, "gone": 0,
          "players": [{"seat": s, "hand": [], "bot": bots.get(s), "left": False, "out": False, "place": None} for s in order],
          "attacker": 0, "defender": 1, "table": [], "limit": 0, "taking": False, "done": [], "round": 0, "steps": 0,
          "over": False, "durak": None, "log": [], "ts": 0}
    for _ in range(HAND):
        for p in st["players"]:
            p["hand"].append(deck.pop())
    lowest = [(min((value(c) for c in p["hand"] if c[1] == st["trump"]), default=99), i) for i, p in enumerate(st["players"])]
    _begin(st, min(lowest)[1])
    return st


def _say(st, seat, text):
    st["log"] = (st["log"] + [{"seat": seat, "text": text, "round": st["round"]}])[-40:]


def _next(st, i, test=lambda p: not p["out"]):
    n = len(st["players"])
    for k in range(1, n):
        j = (i + k) % n
        if test(st["players"][j]):
            return j
    return None


def _begin(st, attacker):
    st.update(attacker=attacker, defender=_next(st, attacker), table=[], taking=False, done=[], round=st["round"] + 1, ts=time.time())
    st["limit"] = min(MOST, len(st["players"][st["defender"]]["hand"]))


def _index(st, seat):
    i = next((k for k, p in enumerate(st["players"]) if p["seat"] == seat), None)
    if i is None:
        raise ValueError("You aren't playing in this game.")
    return i


def _ranks(st):
    return {c[0] for pair in st["table"] for c in pair if c}


def _open(st):
    """The attacks not beaten yet (their places on the table)."""
    return [k for k, (_a, b) in enumerate(st["table"]) if not b]


def _throwable(st, i):
    """The cards this player may put on the table as an attack now."""
    p = st["players"][i]
    if st["over"] or p["out"] or i == st["defender"]:
        return []
    if not st["table"]:
        return list(p["hand"]) if i == st["attacker"] else []
    if len(st["table"]) >= st["limit"]:
        return []
    ranks = _ranks(st)
    return [c for c in p["hand"] if c[0] in ranks]


def _pass_to(st):
    """Passing durak: who would defend next if the defender passed the attack on (or None if it can't be)."""
    if st["mode"] != "pass" or st["over"] or st["taking"] or not st["table"] or any(b for _a, b in st["table"]):
        return None
    if len({a[0] for a, _b in st["table"]}) != 1 or len(st["table"]) >= MOST:
        return None
    j = _next(st, st["defender"], lambda p: not p["out"] and p["hand"])
    return j if j is not None and len(st["players"][j]["hand"]) > len(st["table"]) else None


def waiting(st):
    """The seats the game waits for now."""
    if st["over"]:
        return []
    if not st["table"]:
        return [st["players"][st["attacker"]]["seat"]]
    if _open(st) and not st["taking"]:
        return [st["players"][st["defender"]]["seat"]]
    return [p["seat"] for i, p in enumerate(st["players"]) if p["seat"] not in st["done"] and _throwable(st, i)]


def options(st, seat):
    """What a player may do: {"cards": {card: {"throw", "beats": [places], "pass"}}, "take", "done"}."""
    i = _index(st, seat)
    p, cards = st["players"][i], {}
    out = {"cards": cards, "take": False, "done": False, "role": "", "turn": seat in waiting(st)}
    if st["over"] or p["out"] or p["bot"] is not None:
        return dict(out, turn=False)
    if i == st["defender"]:
        out["role"] = "defend"
        if st["table"] and not st["taking"] and _open(st):
            to = _pass_to(st)
            for c in p["hand"]:
                b = [k for k in _open(st) if beats(c, st["table"][k][0], st["trump"])]
                on = to is not None and c[0] == st["table"][0][0][0]
                if b or on:
                    cards[c] = {"beats": b, "pass": on}
            out["take"] = True
    else:
        out["role"] = "attack" if i == st["attacker"] else "throw"
        if seat not in st["done"]:
            for c in _throwable(st, i):
                cards[c] = {"throw": True}
        out["done"] = out["turn"] and bool(st["table"])
    return out


def act(st, seat, action, card=None, on=None):
    """A move: "card" (attack, throw in, or beat the attack at place `on`), "pass" (pass the attack on with a card),
    "take", "done" (nothing more to throw in). Raises ValueError."""
    st = copy.deepcopy(st)
    if st["over"]:
        raise ValueError("The game is over.")
    i = _index(st, seat)
    p = st["players"][i]
    if p["out"]:
        raise ValueError("You're out of cards: you're safe.")
    if action in ("card", "pass") and card not in p["hand"]:
        raise ValueError("That card isn't in your hand.")
    before = _ranks(st)
    if action == "card" and i == st["defender"]:
        if st["taking"]:
            raise ValueError("You're taking these cards.")
        fits = [k for k in _open(st) if beats(card, st["table"][k][0], st["trump"])]
        if on is None and len(fits) == 1:
            on = fits[0]
        if on not in fits:
            raise ValueError("That card doesn't beat it." if on is not None or not fits else "Choose which card to beat.")
        p["hand"].remove(card)
        st["table"][on][1] = card
        _say(st, seat, f"beats {face(st['table'][on][0])} with {face(card)}")
    elif action == "card":
        if card not in _throwable(st, i):
            if not st["table"]:
                raise ValueError("Someone else attacks now.")
            raise ValueError("No more cards fit in this attack." if len(st["table"]) >= st["limit"] else "Only ranks that are already on the table.")
        _say(st, seat, ("attacks with " if not st["table"] else "adds ") + face(card))
        p["hand"].remove(card)
        st["table"].append([card, None])
    elif action == "pass":
        to = _pass_to(st)
        if i != st["defender"] or to is None or card[0] != st["table"][0][0][0]:
            raise ValueError("You can't pass this on.")
        p["hand"].remove(card)
        st["table"].append([card, None])
        st.update(attacker=i, defender=to, limit=min(MOST, len(st["players"][to]["hand"])), done=[])
        _say(st, seat, f"passes it on with {face(card)}")
    elif action == "take":
        if i != st["defender"] or not _open(st) or st["taking"]:
            raise ValueError("There's nothing to take.")
        st["taking"], st["done"] = True, []
        _say(st, seat, "takes the cards")
    elif action == "done":
        if seat not in waiting(st) or not st["table"] or i == st["defender"]:
            raise ValueError("It isn't your turn.")
        st["done"].append(seat)
    else:
        raise ValueError("Unknown action.")
    if _ranks(st) - before:
        st["done"] = []                               # (new ranks on the table: everyone may think again)
    st["steps"] += 1
    st["ts"] = time.time()
    if st["table"] and not waiting(st):
        _end_round(st)
    return st


def play(st, seat, action, data):
    """A move as a phone sends it (tables.py)."""
    on = data.get("on")
    return act(st, seat, action, str(data.get("card") or ""), int(on) if on is not None else None)


def summary(st, who):
    """How a finished game ended, for the lobby (who: seat -> name)."""
    return f"{who.get(st['durak'])} is the durak" if st["durak"] is not None else "nobody is the durak"


PACE = 1.3                                            # seconds between the computer's moves
FAST = 0                                              # extra moves at once when only the computer still plays


def _end_round(st):
    """Beaten or taken; everyone draws; whoever has no cards left is safe; the next attack, or the end."""
    ps, a, d = st["players"], st["attacker"], st["defender"]
    cards = [c for pair in st["table"] for c in pair if c]
    if st["taking"]:
        ps[d]["hand"] += cards
        _say(st, ps[d]["seat"], f"picks up {len(cards)} card" + ("s" if len(cards) != 1 else ""))
    else:
        st["gone"] += len(cards)
        _say(st, ps[d]["seat"], "beat them all")
    n = len(ps)
    order = [i for i in ((a + k) % n for k in range(n)) if i != d] + [d]
    for i in order:
        while st["deck"] and not ps[i]["out"] and len(ps[i]["hand"]) < HAND:
            ps[i]["hand"].append(st["deck"].pop())
    if not st["deck"]:
        for i in order:
            if not ps[i]["out"] and not ps[i]["hand"]:
                ps[i].update(out=True, place=1 + sum(1 for p in ps if p["out"]))
                _say(st, ps[i]["seat"], "has no cards left: safe!")
    left = [i for i, p in enumerate(ps) if not p["out"]]
    if len(left) <= 1:
        st.update(over=True, table=[], ts=time.time(), durak=ps[left[0]]["seat"] if left else None)
        _say(st, st["durak"], "is the durak!" if left else "Nobody is the durak this time")
        return
    if not st["taking"] and not ps[d]["out"]:
        first = d
    else:
        first = _next(st, d)
    _begin(st, first)


# ---------------------------------------------------------------- the computer's players
def _cost(card, trump):
    return value(card) + (12 if card[1] == trump else 0)


def bot_move(st, seat):
    """What the computer does at this seat: (action, card, on). It looks at its own hand and at what's on the table for
    everyone (the attack, the trump suit, how many cards are left in the pack and in each hand)."""
    i = _index(st, seat)
    hand, trump, pack = st["players"][i]["hand"], st["trump"], len(st["deck"])
    cost = lambda c: _cost(c, trump)
    if i == st["defender"]:
        to = _pass_to(st)
        if to is not None:
            same = sorted((c for c in hand if c[0] == st["table"][0][0][0]), key=cost)
            if same and (same[0][1] != trump or pack < 6):
                return "pass", same[0], None
        free, plan = sorted(hand, key=cost), []
        for k in sorted(_open(st), key=lambda k: -cost(st["table"][k][0])):       # the hardest one first
            c = next((c for c in free if beats(c, st["table"][k][0], trump)), None)
            if c is None:
                return "take", None, None
            free.remove(c)
            plan.append((c, k))
        dear = sum(1 for c, _k in plan if c[1] == trump and value(c) >= RANKS.index("Q"))
        if dear and pack > 8 and len(st["table"]) <= 2:                            # (too good to spend this early)
            return "take", None, None
        c, k = min(plan, key=lambda x: cost(x[0]))
        return "card", c, k
    can = sorted(_throwable(st, i), key=cost)
    if not st["table"]:
        pairs = lambda c: sum(1 for x in hand if x[0] == c[0] and x[1] != trump) - 1 if c[1] != trump else 0
        return "card", min(can, key=lambda c: cost(c) - 2 * pairs(c)), None
    plain = [c for c in can if c[1] != trump]
    if plain and (pack == 0 or value(plain[0]) <= RANKS.index("T" if st["taking"] else "Q")):
        return "card", plain[0], None
    weak = len(st["players"][st["defender"]]["hand"]) <= 2 and not st["taking"]
    if can and pack == 0 and weak and len(hand) > 1:                               # (the end: press the one who's nearly out)
        return "card", can[0], None
    return "done", None, None


def bot_step(st, seat=None):
    """One move by a computer player the game waits for (or by the computer for the player at `seat`). None if there's
    no one to move."""
    who = [s for s in waiting(st) if (s == seat if seat is not None else st["players"][_index(st, s)]["bot"] is not None)]
    if not who:
        return None
    if st["steps"] > 4000:                            # (can't happen, but a game must end)
        return dict(copy.deepcopy(st), over=True, table=[])
    return act(st, who[0], *bot_move(st, who[0]))


def heroes_in(st):
    """Heroes (not the computer) still holding cards."""
    return [p["seat"] for p in st["players"] if p["bot"] is None and not p["out"]]


def leave(st, seat):
    """A hero gets up in the middle of a game: the computer plays their cards on, and they've lost."""
    p = st["players"][_index(st, seat)]
    if p["bot"] is not None or p["out"] or st["over"]:
        raise ValueError("You aren't playing any more.")
    st = copy.deepcopy(st)
    st["players"][_index(st, seat)].update(bot=-1, left=True)
    _say(st, seat, "left: the computer plays on")
    return st


def results(st):
    """{seat: "win", "loss" or "draw"} of a finished game."""
    return {p["seat"]: "loss" if p["left"] or p["seat"] == st["durak"] else "win" if st["durak"] is not None else "draw" for p in st["players"]}


# ---------------------------------------------------------------- what each screen may see
def public(st):
    """What everyone may see: how many cards each player has, never which."""
    return {"mode": st["mode"], "trump": st["trump"], "trump_card": st["trump_card"], "pack": len(st["deck"]), "gone": st["gone"],
            "attacker": st["players"][st["attacker"]]["seat"], "defender": st["players"][st["defender"]]["seat"], "table": st["table"],
            "limit": st["limit"], "taking": st["taking"], "waiting": waiting(st), "round": st["round"], "over": st["over"], "durak": st["durak"],
            "ago": round(max(0, time.time() - st["ts"]), 1), "log": st["log"][-12:], "next": st.get("next"),
            "players": [{"seat": p["seat"], "cards": len(p["hand"]), "bot": p["bot"], "left": p["left"], "out": p["out"], "place": p["place"]}
                        for p in st["players"]]}


def private(st, seat):
    """A player's own view: the table, plus their cards and what they may do with each."""
    v = public(st)
    p = next((q for q in st["players"] if q["seat"] == seat), None)
    if p and p["bot"] is None:
        v["hand"] = sorted(p["hand"], key=lambda c: (c[1] == st["trump"], SUITS.index(c[1]), value(c)))
        v["options"] = options(st, seat)
    return v
