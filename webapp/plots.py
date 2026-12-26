"""Plots & Sprouts: Nevet's own property game, for two to six players, heroes or the computer.

A walk round 32 squares of the farm with two dice. Land on a free plot and buy it (or it goes to an auction); land on
someone else's and pay them rent. Own a whole colour and its rent doubles, and sprouts can grow there: four, then a big
tree. Paths and springs pay by how many you own. Passing the gate brings 200 seeds. Three doubles in a row, or bad luck,
and you're stuck in the mud. Short of seeds: sell sprouts back, or lend plots out for half their price. Players trade on
their own turn. Who can't pay is out and whoever they owe gets everything.

mode "short": after 15 rounds the richest wins. mode "full": the last one standing wins.

Seeds are pretend money: never connected to wallets, payments or the registers, never bought or sold. Everything on
the board is open to everyone; the dice and the card pile are the station's (the operating system's random numbers).
"""
import copy
import secrets
import time

from durak import BOTS                                # (the same computer players)

MODES = {"short": "Short: the richest after 15 rounds wins", "full": "Full: until one player is left (it can take a few sittings)"}
PACE = 0.9                                            # seconds between the computer's moves
FAST = 15                                             # extra moves at once when only the computer still plays
START, GATE, MUD_FEE, SHORT = 1500, 200, 50, 15
LONGEST = 200                                         # a full game nobody can win ends here: the richest wins
GROUPS = {"soil": "#8d6748", "mint": "#5bbfa5", "pond": "#5aa9e0", "berry": "#d6609f", "carrot": "#ee9440", "rose": "#d9534f",
          "sun": "#e3bb23", "forest": "#37834a"}


def _p(name, emoji, group, price):
    grow = 50 if price < 130 else 100 if price < 210 else 150 if price < 290 else 200
    base = max(6, price // 10)
    return {"kind": "plot", "name": name, "emoji": emoji, "group": group, "price": price, "grow": grow,
            "rents": [base, base * 4, base * 10, base * 22, base * 30, base * 38]}


def _path(name):
    return {"kind": "path", "name": name, "emoji": "🛤️", "price": 200}


BOARD = [
    {"kind": "gate", "name": "The gate", "emoji": "🚪"},
    _p("Worm bin", "🪱", "soil", 60), {"kind": "card", "name": "Farm news", "emoji": "🦄"}, _p("Seed tray", "🌱", "soil", 60),
    _path("North path"), _p("Herb bed", "🌿", "mint", 100), {"kind": "tax", "name": "Mend the tools", "emoji": "🔧", "pay": 100},
    _p("Mint corner", "🍃", "mint", 120),
    {"kind": "mud", "name": "The mud pit", "emoji": "🐖"},
    _p("Chicken coop", "🐔", "pond", 140), {"kind": "spring", "name": "Waterflow", "emoji": "💧", "price": 150}, _p("Duck pond", "🦆", "pond", 160),
    _path("East path"), _p("Berry patch", "🫐", "berry", 180), _p("Bean arch", "🫘", "berry", 180), _p("Beehives", "🐝", "berry", 200),
    {"kind": "rest", "name": "The meadow", "emoji": "🌼"},
    _p("Orchard", "🍎", "carrot", 220), {"kind": "card", "name": "Farm news", "emoji": "🦄"}, _p("Greenhouse", "🪴", "carrot", 220),
    _path("South path"), _p("Barn", "🛖", "carrot", 240), _p("Play park", "🛝", "rose", 260), _p("Campfire", "🔥", "rose", 280),
    {"kind": "splash", "name": "Splash! Into the mud", "emoji": "💦"},
    _p("Windmill", "🌾", "sun", 300), {"kind": "spring", "name": "Sun power", "emoji": "☀️", "price": 150}, _p("Rave floor", "🪩", "sun", 320),
    _path("West path"), {"kind": "card", "name": "Farm news", "emoji": "🦄"}, _p("Fire tower", "🗼", "forest", 350), _p("Mother tree", "🌳", "forest", 400),
]
MUD = 8
OWNABLE = [i for i, s in enumerate(BOARD) if "price" in s]
CARDS = [
    ("Warm rain all night. The beds are happy.", {"cash": 50}), ("Your tomatoes win at the village fair!", {"cash": 100}),
    ("The sun panels had a great month.", {"cash": 150}), ("You sell honey at the market.", {"cash": 75}),
    ("Slugs ate the lettuce.", {"cash": -50}), ("The hose burst. Again.", {"cash": -80}), ("Feed for the chickens.", {"cash": -30}),
    ("A golden-horned unicorn carries you to the gate.", {"to": 0}), ("Hungry zombie cows chase you into the mud!", {"mud": True}),
    ("You find rubber boots. Keep them: they get you out of the mud once.", {"boots": True}),
    ("Harvest party at your place: every player brings you 20.", {"each": 20}),
    ("A storm! Mend your fields: 25 for each sprout, 100 for each big tree.", {"storm": True}),
    ("Pink flying frogs carry you three squares back.", {"back": 3}), ("You catch a ride to the next path.", {"path": True}),
    ("Everyone meets at the Mother tree.", {"to": 31}), ("Berries are ripe: off to the Berry patch.", {"to": 13}),
    ("Party tonight on the Rave floor!", {"to": 27}),
]


def _roll():
    return [secrets.randbelow(6) + 1, secrets.randbelow(6) + 1]


def _pile():
    p = list(range(len(CARDS)))
    secrets.SystemRandom().shuffle(p)
    return p


# ---------------------------------------------------------------- the game
def new(seats, bots=None, mode="short"):
    bots = bots or {}
    order = sorted([*seats, *bots])
    if not 2 <= len(order) <= 6:
        raise ValueError("Plots & Sprouts is for two to six players.")
    return {"mode": mode if mode in MODES else "short", "round": 1, "turn": secrets.randbelow(len(order)), "phase": "roll", "dice": None,
            "doubles": 0, "again": False, "plots": {}, "pile": _pile(), "auction": None, "trade": None, "debt": None, "card": None,
            "asked": {}, "over": False, "winner": None, "log": [], "steps": 0, "ts": time.time(), "first": None,
            "players": [{"seat": s, "cash": START, "at": 0, "mud": 0, "boots": 0, "bot": bots.get(s), "left": False, "out": False} for s in order]}


def _say(st, i, text):
    st["log"] = (st["log"] + [{"seat": st["players"][i]["seat"] if i is not None else None, "text": text}])[-40:]


def _index(st, seat):
    i = next((k for k, p in enumerate(st["players"]) if p["seat"] == seat), None)
    if i is None:
        raise ValueError("You aren't playing in this game.")
    return i


def alive(st):
    return [i for i, p in enumerate(st["players"]) if not p["out"]]


def owner(st, at):
    o = st["plots"].get(str(at))
    return o["by"] if o else None


def owned(st, i):
    return [int(k) for k, o in st["plots"].items() if o["by"] == i]


def _group(at):
    return [k for k in OWNABLE if BOARD[k].get("group") == BOARD[at].get("group") and BOARD[k]["kind"] == "plot"]


def whole(st, at):
    """The one who owns the whole colour of this plot (or None)."""
    who = {owner(st, k) for k in _group(at)}
    return who.pop() if len(who) == 1 else None


def rent(st, at, dice=None):
    """What landing here costs now."""
    o, s = st["plots"].get(str(at)), BOARD[at]
    if not o or o["lent"]:
        return 0
    if s["kind"] == "path":
        return 25 * 2 ** (sum(1 for k in owned(st, o["by"]) if BOARD[k]["kind"] == "path") - 1)
    if s["kind"] == "spring":
        return sum(dice or st["dice"] or [3, 4]) * (10 if sum(1 for k in owned(st, o["by"]) if BOARD[k]["kind"] == "spring") == 2 else 4)
    return s["rents"][o["lvl"]] * (2 if o["lvl"] == 0 and whole(st, at) is not None else 1)


def worth(st, i):
    """Seeds, plots (half for lent ones) and what their sprouts cost."""
    return st["players"][i]["cash"] + sum(BOARD[k]["price"] // (2 if st["plots"][str(k)]["lent"] else 1)
                                          + st["plots"][str(k)]["lvl"] * BOARD[k].get("grow", 0) for k in owned(st, i))


def could_raise(st, i):
    """The seeds a player could still make by selling every sprout and lending out every plot."""
    return sum(st["plots"][str(k)]["lvl"] * BOARD[k].get("grow", 0) // 2 + (0 if st["plots"][str(k)]["lent"] else BOARD[k]["price"] // 2)
               for k in owned(st, i))


def _pay(st, i, amount, to=None):
    """Pays now, or the game stops until the player has raised it (or gives up). True when paid."""
    p = st["players"][i]
    if p["cash"] >= amount:
        p["cash"] -= amount
        if to is not None:
            st["players"][to]["cash"] += amount
        return True
    st["debt"], st["phase"] = {"amount": amount, "to": to}, "debt"
    _say(st, i, f"is {amount - p['cash']} seeds short")
    return False


def _done(st):
    """The move is finished: roll again after a double, or tidy up and end the turn."""
    p = st["players"][st["turn"]]
    st["phase"] = "roll" if st["again"] and not p["mud"] and not p["out"] else "act"
    st["again"] = False if st["phase"] == "act" else st["again"]


def _to_mud(st, i):
    p = st["players"][i]
    p.update(at=MUD, mud=1)
    st["again"], st["doubles"] = False, 0
    _say(st, i, "is stuck in the mud")


def _go(st, i, at, forward=True):
    p = st["players"][i]
    if forward and at < p["at"]:
        p["cash"] += GATE
        _say(st, i, f"passes the gate: +{GATE}")
    p["at"] = at


def _land(st, i, depth=0):
    """What happens on the square a player stands on."""
    p, s = st["players"][i], BOARD[st["players"][i]["at"]]
    if "price" in s:
        o = owner(st, p["at"])
        if o is None:
            st["phase"] = "buy"
            return
        if o != i:
            due = rent(st, p["at"])
            if due:
                _say(st, i, f"owes #{st['players'][o]['seat']} {due} for {s['name']}")
                if not _pay(st, i, due, o):
                    return
    elif s["kind"] == "tax":
        _say(st, i, f"pays {s['pay']} to mend the tools")
        if not _pay(st, i, s["pay"]):
            return
    elif s["kind"] == "splash":
        _to_mud(st, i)
    elif s["kind"] == "card":
        if not st["pile"]:
            st["pile"] = _pile()
        text, do = CARDS[st["pile"].pop()]
        st["card"] = {"text": text, "seat": p["seat"], "n": st["steps"]}
        _say(st, i, "reads the news: " + text)
        if do.get("cash", 0) > 0:
            p["cash"] += do["cash"]
        elif "cash" in do:
            if not _pay(st, i, -do["cash"]):
                return
        elif "boots" in do:
            p["boots"] += 1
        elif "mud" in do:
            _to_mud(st, i)
        elif "each" in do:
            for k in alive(st):
                if k != i:
                    n = min(do["each"], st["players"][k]["cash"])
                    st["players"][k]["cash"] -= n
                    p["cash"] += n
        elif "storm" in do:
            due = sum(100 if st["plots"][str(k)]["lvl"] == 5 else 25 * st["plots"][str(k)]["lvl"] for k in owned(st, i))
            if due and not _pay(st, i, due):
                return
        else:
            if "to" in do:
                _go(st, i, do["to"])
            elif "path" in do:
                _go(st, i, next((p["at"] + k) % len(BOARD) for k in range(1, len(BOARD)) if BOARD[(p["at"] + k) % len(BOARD)]["kind"] == "path"))
            else:
                _go(st, i, (p["at"] - do["back"]) % len(BOARD), forward=False)
            if depth < 3:
                return _land(st, i, depth + 1)
    _done(st)


def _next_turn(st):
    n, i = len(st["players"]), st["turn"]
    if len(alive(st)) <= 1:
        return _finish(st)
    for _ in range(n):
        i = (i + 1) % n
        if i == 0:
            st["round"] += 1
        if not st["players"][i]["out"]:
            break
    st.update(turn=i, phase="roll", doubles=0, again=False, dice=None)
    if (st["mode"] == "short" and st["round"] > SHORT) or st["round"] > LONGEST:
        _finish(st)


def _finish(st):
    left = alive(st)
    best = max(left, key=lambda i: worth(st, i))
    st["round"] = min(st["round"], SHORT) if st["mode"] == "short" else st["round"]
    st.update(over=True, winner=st["players"][best]["seat"], phase="over", trade=None, auction=None, debt=None)
    _say(st, best, "wins the game!")


def _broke(st, i):
    """Out of the game: everything goes to whoever they owe (or back to the farm)."""
    p, to = st["players"][i], (st["debt"] or {}).get("to")
    for k in owned(st, i):
        o = st["plots"][str(k)]
        p["cash"] += o["lvl"] * BOARD[k].get("grow", 0) // 2
        o["lvl"] = 0
        if to is None:
            del st["plots"][str(k)]
        else:
            o["by"] = to
    if to is not None:
        st["players"][to]["cash"] += p["cash"]
        st["players"][to]["boots"] += p["boots"]
    p.update(cash=0, boots=0, out=True, mud=0)
    st["debt"], st["trade"] = None, None
    _say(st, i, "is out of the game")
    _next_turn(st)


# ---------------------------------------------------------------- what a player may do
def _busy(st):
    return st["trade"] is not None or st["auction"] is not None


def _may_grow(st, i, k):
    o, s = st["plots"][str(k)], BOARD[k]
    if s["kind"] != "plot" or whole(st, k) != i or o["lvl"] >= 5 or any(st["plots"][str(g)]["lent"] for g in _group(k)):
        return False
    return o["lvl"] == min(st["plots"][str(g)]["lvl"] for g in _group(k))


def _may_cut(st, k):
    o = st["plots"][str(k)]
    return o["lvl"] > 0 and o["lvl"] == max(st["plots"][str(g)]["lvl"] for g in _group(k))


def _bare(st, k):
    return BOARD[k]["kind"] != "plot" or all((st["plots"].get(str(g)) or {"lvl": 0})["lvl"] == 0 for g in _group(k))


def waiting(st):
    """The seats the game waits for now."""
    if st["over"]:
        return []
    i = st["trade"]["to"] if st["trade"] else st["auction"]["turn"] if st["auction"] else st["turn"]
    return [st["players"][i]["seat"]]


def options(st, seat):
    """What a player may do now: {"turn", "can": [actions], "plots": {at: [grow, cut, lend, back]}, "swap": [plots they
    could trade away]}."""
    i = _index(st, seat)
    p, out = st["players"][i], {"turn": seat in waiting(st), "can": [], "plots": {}}
    if st["over"] or p["out"] or p["bot"] is not None:
        return dict(out, turn=False)
    if st["trade"]:
        out["can"] = ["accept", "decline"] if st["trade"]["to"] == i else ["withdraw"] if st["trade"]["by"] == i else []
    elif st["auction"]:
        if st["auction"]["turn"] == i:
            out["can"] = (["bid"] if p["cash"] > st["auction"]["bid"] else []) + ["pass"]
    elif st["turn"] == i:
        ph = st["phase"]
        if ph == "roll":
            out["can"] = ["roll"] + ((["fee"] if p["cash"] >= MUD_FEE else []) + (["boots"] if p["boots"] else []) if p["mud"] else [])
        elif ph == "buy":
            out["can"] = (["buy"] if p["cash"] >= BOARD[p["at"]]["price"] else []) + ["auction"]
        elif ph == "debt":
            out["can"] = (["settle"] if p["cash"] >= st["debt"]["amount"] else []) + ["giveup"]
        elif ph == "act":
            out["can"] = ["end"]
        if len(alive(st)) > 1:
            out["can"].append("trade")
        for k in owned(st, i):
            o, can = st["plots"][str(k)], []
            if ph != "debt" and _may_grow(st, i, k) and p["cash"] >= BOARD[k]["grow"]:
                can.append("grow")
            if BOARD[k]["kind"] == "plot" and _may_cut(st, k):
                can.append("cut")
            if not o["lent"] and _bare(st, k):
                can.append("lend")
            if o["lent"] and ph != "debt" and p["cash"] >= back_price(k):
                can.append("back")
            if can:
                out["plots"][str(k)] = can
    return out


def back_price(k):
    half = BOARD[k]["price"] // 2
    return half + half // 10


def _numbers(x):
    if not isinstance(x, list):
        raise ValueError("That isn't an offer.")
    return sorted({int(k) for k in x})


def play(st, seat, action, data):
    """A player's move. Raises ValueError. data: "plot" (grow, cut, lend, back), "amount" (bid), or a trade's "to" (a
    seat), "give", "get" (plots), "pay", "ask" (seeds)."""
    st = copy.deepcopy(st)
    if st["over"]:
        raise ValueError("The game is over.")
    i = _index(st, seat)
    p, o = st["players"][i], options(dict(st, players=[dict(q, bot=None) for q in st["players"]]), seat)
    if action in ("grow", "cut", "lend", "back"):
        k = int(data.get("plot", -1))
        if action not in o["plots"].get(str(k), []):
            raise ValueError("You can't do that now.")
        mine, s = st["plots"][str(k)], BOARD[k]
        if action == "grow":
            p["cash"] -= s["grow"]
            mine["lvl"] += 1
            _say(st, i, f"grows {'a big tree' if mine['lvl'] == 5 else 'a sprout'} at {s['name']}")
        elif action == "cut":
            p["cash"] += s["grow"] // 2
            mine["lvl"] -= 1
            _say(st, i, f"sells a sprout from {s['name']}")
        elif action == "lend":
            p["cash"] += s["price"] // 2
            mine["lent"] = True
            _say(st, i, f"lends out {s['name']}")
        else:
            p["cash"] -= back_price(k)
            mine["lent"] = False
            _say(st, i, f"takes {s['name']} back")
    elif action not in o["can"]:
        raise ValueError("You can't do that now." if o["turn"] else "It isn't your turn.")
    elif action == "roll":
        _do_roll(st, i)
    elif action in ("fee", "boots"):
        if action == "fee":
            p["cash"] -= MUD_FEE
        else:
            p["boots"] -= 1
        p["mud"] = 0
        _say(st, i, "pays to get out of the mud" if action == "fee" else "walks out of the mud in rubber boots")
    elif action == "buy":
        p["cash"] -= BOARD[p["at"]]["price"]
        st["plots"][str(p["at"])] = {"by": i, "lvl": 0, "lent": False}
        _say(st, i, f"buys {BOARD[p['at']]['name']} for {BOARD[p['at']]['price']}")
        _done(st)
    elif action == "auction":
        others = alive(st)
        st["auction"] = {"plot": p["at"], "bid": 0, "by": None, "in": others, "turn": others[(others.index(i) + 1) % len(others)]}
        _say(st, i, f"leaves {BOARD[p['at']]['name']} to the auction")
    elif action in ("bid", "pass"):
        _do_bid(st, i, int(data.get("amount") or 0) if action == "bid" else None)
    elif action == "settle":
        d, st["debt"] = st["debt"], None
        _pay(st, i, d["amount"], d["to"])
        _say(st, i, f"pays {d['amount']}")
        if d.get("land"):
            _land(st, i)
        else:
            _done(st)
    elif action == "giveup":
        _broke(st, i)
    elif action == "end":
        _next_turn(st)
    elif action == "trade":
        _offer(st, i, data)
    else:
        _answer(st, i, action)
    st["steps"] += 1
    st["ts"] = time.time()
    return st


def _do_roll(st, i):
    p, dice = st["players"][i], _roll()
    st["dice"], double = dice, dice[0] == dice[1]
    st["rolled"] = {"dice": dice, "n": st["steps"]}
    _say(st, i, f"rolls {dice[0]} and {dice[1]}")
    if p["mud"]:
        if not double:
            if p["mud"] < 3:
                p["mud"] += 1
                st["phase"] = "act"
                return
            p["mud"] = 0
            _say(st, i, f"pays {MUD_FEE} to be pulled out of the mud")
            _go(st, i, (p["at"] + sum(dice)) % len(BOARD))
            st["again"] = False
            if _pay(st, i, MUD_FEE):
                _land(st, i)
            else:
                st["debt"]["land"] = True             # (once it's paid, the square they came to still counts)
            return
        p["mud"] = 0
        _say(st, i, "slips out of the mud")
        st["again"] = False
    else:
        st["doubles"] = st["doubles"] + 1 if double else 0
        st["again"] = double
        if st["doubles"] == 3:
            _to_mud(st, i)
            _done(st)
            return
    _go(st, i, (p["at"] + sum(dice)) % len(BOARD))
    _land(st, i)


def _do_bid(st, i, amount):
    a = st["auction"]
    later = [k for k in a["in"] if k != i]
    if amount is None:
        a["in"] = later
    else:
        if amount <= a["bid"] or amount > st["players"][i]["cash"]:
            raise ValueError(f"Bid more than {a['bid']}, and no more than you have.")
        a.update(bid=amount, by=i)
        _say(st, i, f"bids {amount}")
    if not a["in"] or (a["by"] is not None and a["in"] == [a["by"]]):
        name = BOARD[a["plot"]]["name"]
        if a["by"] is not None:
            st["players"][a["by"]]["cash"] -= a["bid"]
            st["plots"][str(a["plot"])] = {"by": a["by"], "lvl": 0, "lent": False}
            _say(st, a["by"], f"wins {name} for {a['bid']}")
        else:
            _say(st, None, f"Nobody wants {name}")
        st["auction"] = None
        _done(st)
        return
    n = len(st["players"])
    a["turn"] = next((i + k) % n for k in range(1, n + 1) if (i + k) % n in a["in"])


def _offer(st, i, data):
    to = _index(st, int(data.get("to", -1)))
    give, get = _numbers(data.get("give") or []), _numbers(data.get("get") or [])
    pay, ask = int(data.get("pay") or 0), int(data.get("ask") or 0)
    if to == i or st["players"][to]["out"]:
        raise ValueError("Choose another player.")
    if not (give or pay) and not (get or ask):
        raise ValueError("Choose what to trade.")
    if min(pay, ask) < 0 or pay > st["players"][i]["cash"] or ask > st["players"][to]["cash"]:
        raise ValueError("There aren't that many seeds.")
    if any(owner(st, k) != i for k in give) or any(owner(st, k) != to for k in get):
        raise ValueError("Those plots have changed hands.")
    if any(not _bare(st, k) for k in give + get):
        raise ValueError("Sell the sprouts of that colour first.")
    st["trade"] = {"by": i, "to": to, "give": give, "get": get, "pay": pay, "ask": ask}
    _say(st, i, f"offers #{st['players'][to]['seat']} a trade")


def _answer(st, i, action):
    t, st["trade"] = st["trade"], None
    if action != "accept":
        _say(st, i, "says no to the trade" if action == "decline" else "takes the offer back")
        return
    by, to = st["players"][t["by"]], st["players"][t["to"]]
    if by["cash"] < t["pay"] or to["cash"] < t["ask"]:
        raise ValueError("There aren't that many seeds any more.")
    by["cash"] += t["ask"] - t["pay"]
    to["cash"] += t["pay"] - t["ask"]
    for k in t["give"]:
        st["plots"][str(k)]["by"] = t["to"]
    for k in t["get"]:
        st["plots"][str(k)]["by"] = t["by"]
    _say(st, i, "agrees to the trade")


# ---------------------------------------------------------------- the computer's players
def _value(st, i, k, own=None):
    """What a plot is worth to a player (own: the plots they'd have besides)."""
    s, have = BOARD[k], set(own if own is not None else owned(st, i)) - {k}
    v = s["price"] * (0.55 if (st["plots"].get(str(k)) or {}).get("lent") else 1)
    if s["kind"] == "path":
        return v + 60 * sum(1 for x in have if BOARD[x]["kind"] == "path")
    if s["kind"] == "spring":
        return v
    others = [g for g in _group(k) if g != k]
    n = sum(1 for g in others if g in have)
    return v * (2.4 if n == len(others) else 1.25 if n else 1.05)


def _gain(st, i, get, give, cash):
    """How much better off a player is after a trade, by _value."""
    now, then = set(owned(st, i)), (set(owned(st, i)) | set(get)) - set(give)
    return sum(_value(st, i, k, then) for k in then) - sum(_value(st, i, k, now) for k in now) + cash


def _idea(st, i):
    """A trade that would finish a colour for this player, and that the other side ought to like: or None."""
    p = st["players"][i]
    for k in OWNABLE:
        o = owner(st, k)
        if BOARD[k]["kind"] != "plot" or o in (None, i) or not _bare(st, k) or any(owner(st, g) != i for g in _group(k) if g != k):
            continue
        for back in [[]] + [[x] for x in owned(st, i) if _bare(st, x) and x not in _group(k)]:
            need = -_gain(st, o, back, [k], 0)
            pay = max(0, int(need * 1.1 // 10 + 1) * 10)
            deal = {"to": st["players"][o]["seat"], "give": back, "get": [k], "pay": pay, "ask": 0}
            key = f"{i}:{k}:{back}"
            if pay <= p["cash"] - 100 and _gain(st, i, [k], back, -pay) > 40 and st["round"] - st["asked"].get(key, -99) >= 5:
                return key, deal
    return None


def bot_move(st, seat):
    """What the computer does at this seat: (action, data). Everything it goes by is on the board for everyone."""
    i = _index(st, seat)
    p, mine = st["players"][i], owned(st, i)
    if st["trade"]:
        t = st["trade"]
        good = _gain(st, i, t["give"], t["get"], t["pay"] - t["ask"])
        rival = _gain(st, t["by"], t["get"], t["give"], t["ask"] - t["pay"])          # (not if it helps them far more)
        return ("accept" if good > 0 and (good > 0.15 * rival) and p["cash"] >= t["ask"] else "decline"), {}
    if st["auction"]:
        a = st["auction"]
        most = min(int(_value(st, i, a["plot"]) * 0.9), p["cash"] - 60)
        step = 10 if a["bid"] < 100 else 20
        return ("bid", {"amount": a["bid"] + step}) if a["bid"] + step <= most else ("pass", {})
    if st["phase"] == "debt":
        if p["cash"] >= st["debt"]["amount"]:
            return "settle", {}
        if p["cash"] + could_raise(st, i) < st["debt"]["amount"]:
            return "giveup", {}
        o = options(dict(st, players=[dict(q, bot=None) for q in st["players"]]), seat)["plots"]
        single = [int(k) for k, c in o.items() if "lend" in c]
        if single:
            return "lend", {"plot": min(single, key=lambda k: (whole(st, k) == i, _value(st, i, k)))}
        return "cut", {"plot": min((int(k) for k, c in o.items() if "cut" in c), key=lambda k: BOARD[k]["price"])}
    if st["phase"] == "roll":
        if p["mud"] and p["boots"]:
            return "boots", {}
        if p["mud"] and p["cash"] > 400 and len(st["plots"]) < len(OWNABLE) - 4:      # (while there's still a lot to buy)
            return "fee", {}
        return "roll", {}
    if st["phase"] == "buy":
        price = BOARD[p["at"]]["price"]
        keep = 40 if _value(st, i, p["at"]) > price * 1.2 else 120
        return ("buy" if p["cash"] - price >= keep else "auction"), {}
    danger = max([rent(st, k, [3, 4]) for k in OWNABLE if owner(st, k) not in (None, i)], default=0)
    keep = max(150, min(700, int(danger * 0.6)))
    growing = [k for k in mine if _may_grow(st, i, k) and p["cash"] - BOARD[k]["grow"] >= keep]
    if growing:
        return "grow", {"plot": max(growing, key=lambda k: (BOARD[k]["rents"][st["plots"][str(k)]["lvl"] + 1] - BOARD[k]["rents"][st["plots"][str(k)]["lvl"]]) / BOARD[k]["grow"])}
    lent = [k for k in mine if st["plots"][str(k)]["lent"] and p["cash"] - back_price(k) >= keep + 100]
    if lent:
        return "back", {"plot": max(lent, key=lambda k: _value(st, i, k))}
    idea = _idea(st, i)
    if idea:
        return "trade", dict(idea[1], key=idea[0])
    return "end", {}


def bot_step(st, seat=None):
    """One move by the computer player the game waits for (or by the computer for the player at `seat`)."""
    who = [s for s in waiting(st) if (s == seat if seat is not None else st["players"][_index(st, s)]["bot"] is not None)]
    if not who:
        return None
    action, data = bot_move(st, who[0])
    out = play(st, who[0], action, data)
    if data.get("key"):
        out["asked"][data["key"]] = out["round"]
    if out["phase"] == "act" and waiting(out) == who and bot_move(out, who[0])[0] == "end":       # (nothing to see: on with it)
        out = play(out, who[0], "end", {})
    return out


def heroes_in(st):
    return [p["seat"] for p in st["players"] if p["bot"] is None and not p["out"]]


def leave(st, seat):
    """A hero gets up in the middle of a game: the computer plays on for them, and they've lost."""
    i = _index(st, seat)
    p = st["players"][i]
    if p["bot"] is not None or p["out"] or st["over"]:
        raise ValueError("You aren't playing any more.")
    st = copy.deepcopy(st)
    st["players"][i].update(bot=-1, left=True)
    _say(st, i, "left: the computer plays on")
    return st


def results(st):
    return {p["seat"]: "win" if p["seat"] == st["winner"] and not p["left"] else "loss" for p in st["players"]}


def summary(st, who):
    return f"{who.get(st['winner'])} won"


# ---------------------------------------------------------------- what each screen shows
def public(st):
    return {"mode": st["mode"], "round": st["round"], "rounds": SHORT if st["mode"] == "short" else None, "turn": st["turn"], "phase": st["phase"],
            "dice": st["dice"], "rolled": st.get("rolled"), "plots": st["plots"], "auction": st["auction"], "trade": st["trade"], "debt": st["debt"], "card": st["card"],
            "over": st["over"], "winner": st["winner"], "waiting": waiting(st), "log": st["log"][-14:], "steps": st["steps"], "next": st.get("next"),
            "ago": round(max(0, time.time() - st["ts"]), 1), "rents": {k: rent(st, int(k)) for k in st["plots"]},
            "bare": [int(k) for k in st["plots"] if _bare(st, int(k))],
            "players": [dict({k: p[k] for k in ("seat", "cash", "at", "mud", "boots", "bot", "left", "out")}, worth=worth(st, i))
                        for i, p in enumerate(st["players"])]}


def private(st, seat):
    v = public(st)
    v["options"] = options(st, seat)
    v["raise"] = could_raise(st, _index(st, seat))
    return v
