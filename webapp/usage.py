"""Time on Nevet: where people spend their time, and a few moments worth counting.

The pages count it themselves (static/js/nevet-time.js): only while a page is on the screen and someone is there (no
tap, key or scroll for 5 minutes and it stops counting; 20 minutes on the 3D farm, where watching is the point). Every
30 seconds, and when the page is put away, they send what they counted to /api/time.

What's kept, per day (farm_db's tables):
  screen_time(day, grower_id, place, seconds, visits)  grower_id 0 is every guest together (no names, no devices).
                                                       place: a part of Nevet ('brain', 'farm', 'heroes'...), or a part
                                                       of the farm ('farm.party', 'farm.space', 'farm.synth'...).
  screen_hours(day, hour, seconds)                     everyone together: the hours of the day Nevet is busy.
  hero_looks(day, hero_id, seconds, visits)            time spent on each hero's own page, but not who was looking.
  usage_marks(day, grower_id, mark, count, best)       moments: trips into space (best: how far out), taps on
                                                       event announcements (the bar over the brain, the unicorn),
                                                       and the farm's surprises each hero tapped (CATCHES).

It stays on this Nevet: never shared with linked Nevets, never XP and never a race (no leaderboard of screen time; the
frogs, cows and bubbles tapped on the farm are a game, so those do have one: catch_board).
Everyone sees their own numbers and the farm's totals; admins see each person's (parents, their kids'). Deleting a
hero for good deletes their numbers.

The other numbers on the page (music, the synth, games, registers, the network, events, tags) are worked out from
what's already in the database, like the leaderboards: nothing extra is stored for them.
"""
import threading
import time
from datetime import date, datetime, timedelta

import farm_db

# the parts of Nevet, in the order the page shows them: key -> (emoji, label)
PLACES = {
    "brain": ("🧠", "The brain"),
    "farm": ("🌾", "The 3D farm"),
    "heroes": ("🦸", "Heroes"),
    "garden": ("🌱", "Plants and the garden"),
    "logging": ("✍️", "Logging work"),
    "map": ("🗺️", "The map"),
    "events": ("🎈", "Events"),
    "story": ("📖", "The story and digest"),
    "leaderboards": ("🏆", "Leaderboards"),
    "numbers": ("📊", "Nevet in numbers"),
    "games": ("♟️", "Games"),
    "music": ("🎵", "Music"),
    "registers": ("🧾", "Registers and wallet"),
    "network": ("🌐", "Network"),
    "tags": ("🏷️", "Tags and QR codes"),
    "settings": ("⚙️", "Account and settings"),
    "other": ("✨", "Everything else"),
}
# the parts of the 3D farm (counted inside the farm's own time)
FARM_PARTS = {
    "harvest": ("🧺", "Harvest"), "water": ("💧", "Watering"), "plant": ("🌱", "Planting"), "animals": ("🐔", "Animals"),
    "play": ("⚽", "Football"), "campfire": ("🔥", "The mud arena"), "party": ("🎉", "The party"),
    "village": ("🏘️", "The village view"), "space": ("🚀", "Up in the air and space"), "synth": ("🎹", "The synth"),
    "tv": ("📺", "Farm TV"),
}
# which part of Nevet each page is (Flask endpoint -> place); pages not listed are 'other'
ENDPOINTS = {
    "hub": "brain", "farm_page": "farm",
    "growers_page": "heroes", "grower_page": "heroes", "hero_card": "heroes", "grower_customize": "heroes",
    "grower_new": "heroes", "groups_page": "heroes", "group_page": "heroes",
    "assets_page": "garden", "asset_page": "garden", "asset_new": "garden", "plant_new": "garden", "plants_bulk": "garden",
    "gallery": "garden",
    "log_action": "logging", "log_new": "logging", "activity": "logging",
    "map_page": "map", "control_room": "map", "event_map": "map",
    "events_page": "events", "event_page": "events", "event_new": "events", "event_edit": "events",
    "event_control": "events", "event_plan": "events", "event_menu_page": "events", "event_join": "events", "event_poster": "events",
    "time_page": "story", "digest_page": "story",
    "stats": "leaderboards", "powers_page": "leaderboards",
    "numbers_page": "numbers",
    "games_page": "games", "table_page": "games", "table_screen": "games",
    "music_page": "music", "music_speaker": "music",
    "tills_page": "registers", "pos_page": "registers", "wallet_page": "registers",
    "network_page": "network", "cards_import": "network",
    "tags_page": "tags", "tags_print": "tags", "tag_landing": "tags",
    "account": "settings", "recycle_bin": "settings", "logs_page": "settings", "settings_page": "settings",
}
# the farm's surprises, tapped (farm3d.js, S.caught): kind -> (emoji, what they are, what the hero did). Marks "tap.<kind>"
CATCHES = {
    "frogs": ("🐸", "Flying frogs", "sent to the pond"),
    "bubbles": ("🫧", "Bubbles", "popped"),
    "cows": ("🐄", "Zombie cows", "cured"),
    "aliens": ("👽", "Little aliens", "beamed home"),
    "ufos": ("🛸", "Saucers and other craft", "chased off"),
    "chickens": ("🐔", "Disco chickens", "sent flying"),
    "veg": ("🥕", "Falling vegetables", "caught"),
}
MARKS = {"space", "herald"} | {f"tap.{k}" for k in CATCHES}     # (herald: a tap on an event announcement)
SPACE_LEVEL_NAMES = ["Over the farm", "Into the clouds", "Above the clouds", "The sky turns dark", "The edge of space",
                     "Where the space station flies", "Planet Nevet", "Planet Nevet and the Moon", "The inner planets",
                     "The Solar System", "Among the stars", "The Milky Way"]      # (NevetSpace.levels, in order)
SPACE_LEVELS = len(SPACE_LEVEL_NAMES)
MAX_REPORT = 900                      # seconds one report can add (pages send every 30 s, and when put away)
GUEST_GAP = 10                        # a guest's browser may report once in this many seconds
IDLE_MIN, FARM_IDLE_MIN = 5, 20       # (what nevet-time.js uses: documented here, used there)
_guest_seen, _guest_lock = {}, threading.Lock()


def place_of(endpoint):
    return ENDPOINTS.get(endpoint or "", "other")


def _today():
    return date.today().isoformat()


def _int(v, lo=0, hi=MAX_REPORT):
    try:
        return max(lo, min(hi, int(float(v))))
    except (TypeError, ValueError):
        return lo


def guest_may_report(addr):
    """Guests aren't signed in, so a page can't vouch for them: one report per browser address every few seconds."""
    now = time.monotonic()
    with _guest_lock:
        if now - _guest_seen.get(addr, -1e9) < GUEST_GAP:
            return False
        _guest_seen[addr] = now
        if len(_guest_seen) > 5000:                    # (forget the oldest)
            for k in sorted(_guest_seen, key=_guest_seen.get)[:2500]:
                _guest_seen.pop(k, None)
        return True


def clean(data, guest=False):
    """A page's report, checked: known places only, whole seconds, no more than a report can hold (farm parts no
    more than the farm itself, hero pages no more than the heroes' part). -> (seconds, visits, looks, marks)"""
    data = data if isinstance(data, dict) else {}
    secs, visits, looks, marks = {}, {}, {}, {}
    for k, v in (data.get("t") or {}).items() if isinstance(data.get("t"), dict) else ():
        main, _, part = str(k).partition(".")
        if main in PLACES and (not part or (main == "farm" and part in FARM_PARTS)):
            s = _int(v)
            if s:
                secs[str(k)] = s
    total = sum(s for k, s in secs.items() if "." not in k)
    if total > MAX_REPORT:                             # (too much for one report: scaled down to what one can hold)
        f = MAX_REPORT / total
        secs = {k: int(s * f) for k, s in secs.items()}
    for k in [k for k in secs if "." in k]:
        secs[k] = min(secs[k], secs.get("farm", 0))
        if not secs[k]:
            del secs[k]
    for k, v in (data.get("v") or {}).items() if isinstance(data.get("v"), dict) else ():
        if str(k) in PLACES:
            n = _int(v, 0, 5)
            if n:
                visits[str(k)] = n
    if not guest:
        heroes_s = secs.get("heroes", 0)
        for k, v in (data.get("h") or {}).items() if isinstance(data.get("h"), dict) else ():
            hid = _int(k, 0, 10 ** 9)
            s = min(_int(v), heroes_s)
            if hid and s:
                looks[hid] = s
        for k, v in (data.get("m") or {}).items() if isinstance(data.get("m"), dict) else ():
            if k in MARKS and isinstance(v, dict):
                n = _int(v.get("n"), 0, 400 if k.startswith("tap.") else 50)      # (fast fingers in 30 seconds)
                best = _int(v.get("best"), 0, SPACE_LEVELS - 1) if k == "space" and v.get("best") is not None else None
                if n or best is not None:
                    marks[k] = (n, best)
    return secs, visits, looks, marks


def record(grower_id, data, guest=False):
    """Adds a page's report to today's numbers. -> the seconds it added."""
    secs, visits, looks, marks = clean(data, guest)
    if not (secs or visits or marks):
        return 0
    gid = 0 if guest else int(grower_id)
    day, hour = _today(), datetime.now().hour
    conn = farm_db.get_conn()
    for place in set(secs) | set(visits):
        conn.execute("""INSERT INTO screen_time (day, grower_id, place, seconds, visits) VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(day, grower_id, place) DO UPDATE SET seconds = seconds + excluded.seconds,
                        visits = visits + excluded.visits""", (day, gid, place, secs.get(place, 0), visits.get(place, 0)))
    total = sum(s for k, s in secs.items() if "." not in k)
    if total:
        conn.execute("""INSERT INTO screen_hours (day, hour, seconds) VALUES (?, ?, ?)
                        ON CONFLICT(day, hour) DO UPDATE SET seconds = seconds + excluded.seconds""", (day, hour, total))
    if looks:
        known = {r[0] for r in conn.execute(f"SELECT id FROM growers WHERE deleted_at IS NULL AND id IN ({','.join('?' * len(looks))})",
                                            list(looks))}
        for hid, s in looks.items():
            if hid in known and hid != gid:             # (your own page isn't someone looking at you)
                conn.execute("""INSERT INTO hero_looks (day, hero_id, seconds, visits) VALUES (?, ?, ?, 0)
                                ON CONFLICT(day, hero_id) DO UPDATE SET seconds = seconds + excluded.seconds""", (day, hid, s))
    for mark, (n, best) in marks.items():
        conn.execute("""INSERT INTO usage_marks (day, grower_id, mark, count, best) VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(day, grower_id, mark) DO UPDATE SET count = count + excluded.count,
                        best = CASE WHEN excluded.best IS NULL THEN best WHEN best IS NULL THEN excluded.best
                                    ELSE MAX(best, excluded.best) END""", (day, gid, mark, n, best))
    conn.commit()
    conn.close()
    return total


def look_visit(hero_id, viewer_id):
    """Someone opened a hero's page (counted when the page is served, so it counts even if they leave at once)."""
    if not hero_id or hero_id == viewer_id:
        return
    conn = farm_db.get_conn()
    conn.execute("""INSERT INTO hero_looks (day, hero_id, seconds, visits) VALUES (?, ?, 0, 1)
                    ON CONFLICT(day, hero_id) DO UPDATE SET visits = visits + 1""", (_today(), hero_id))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- reading it back
def _since(days):
    return (date.today() - timedelta(days=days - 1)).isoformat() if days else ""


def hm(seconds):
    """1 h 05 min, 12 min, 40 s."""
    s = int(seconds or 0)
    if s < 60:
        return f"{s} s"
    m = s // 60
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h {m % 60:02d} min"


def _bars(rows, labels):
    """[(key, seconds, visits)] -> rows with emoji, label, share of the biggest and of the total."""
    total = sum(r[1] for r in rows) or 1
    top = max((r[1] for r in rows), default=0) or 1
    out = []
    for key, s, v in sorted(rows, key=lambda r: -r[1]):
        if not s:
            continue
        emoji, label = labels.get(key, ("✨", key))
        out.append({"key": key, "emoji": emoji, "label": label, "seconds": s, "time": hm(s), "visits": v,
                    "pct": round(100 * s / total), "w": max(2, round(100 * s / top))})
    return out


def summary(days=30, me=None, admin=False):
    """Everything the numbers page shows about time: the farm's totals, where the time goes, the farm's parts, the
    busy hours and weekdays, your own numbers, and (admins) everyone's."""
    since = _since(days)
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT grower_id, place, SUM(seconds), SUM(visits) FROM screen_time WHERE day >= ? GROUP BY grower_id, place",
                        (since,)).fetchall()
    hours = {h: s for h, s in conn.execute("SELECT hour, SUM(seconds) FROM screen_hours WHERE day >= ? GROUP BY hour", (since,))}
    days_rows = conn.execute("SELECT day, grower_id, SUM(seconds) FROM screen_time WHERE day >= ? AND place NOT LIKE '%.%' "
                             "GROUP BY day, grower_id", (since,)).fetchall()
    marks = conn.execute("SELECT grower_id, mark, SUM(count), MAX(best) FROM usage_marks WHERE day >= ? GROUP BY grower_id, mark",
                         (since,)).fetchall()
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM growers WHERE deleted_at IS NULL")}
    looked = conn.execute("SELECT SUM(seconds), SUM(visits) FROM hero_looks WHERE day >= ? AND hero_id = ?", (since, me or -1)).fetchone()
    conn.close()

    place_t, part_t, person = {}, {}, {}
    for gid, place, s, v in rows:
        main, _, part = place.partition(".")
        if part:
            a = part_t.setdefault(part, [0, 0]); a[0] += s
            continue
        a = place_t.setdefault(main, [0, 0]); a[0] += s; a[1] += v
        p = person.setdefault(gid, {"total": 0, "places": {}})
        p["total"] += s
        p["places"][main] = p["places"].get(main, 0) + s
    total = sum(a[0] for a in place_t.values())
    by_day = {}
    for d, gid, s in days_rows:
        by_day.setdefault(d, {})[gid] = s
    weekdays = [0] * 7
    for d, per in by_day.items():
        weekdays[date.fromisoformat(d).weekday()] += sum(per.values())
    space_best = max((b for g_, m, n, b in marks if m == "space" and b is not None), default=None)
    mark_n = {}
    for g_, m, n, b in marks:
        mark_n[m] = mark_n.get(m, 0) + (n or 0)

    out = {
        "days": days, "total": total, "total_hm": hm(total),
        "people": len([g_ for g_ in person if g_]), "guests": person.get(0, {}).get("total", 0),
        "brain": place_t.get("brain", [0])[0], "farm": place_t.get("farm", [0])[0], "heroes": place_t.get("heroes", [0])[0],
        "places": _bars([(k, a[0], a[1]) for k, a in place_t.items()], PLACES),
        "farm_parts": _bars([(k, a[0], 0) for k, a in part_t.items()], FARM_PARTS),
        "hours": [{"hour": h, "seconds": hours.get(h, 0)} for h in range(24)],
        "weekdays": [{"day": n, "seconds": s} for n, s in zip(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), weekdays)],
        "space_trips": mark_n.get("space", 0), "space_best": space_best,
        "herald_taps": mark_n.get("herald", 0), "catches": sum(n for m, n in mark_n.items() if m.startswith("tap.")),
    }
    top_h = max(out["hours"], key=lambda r: r["seconds"]) if total else None
    out["busiest_hour"] = top_h["hour"] if top_h and top_h["seconds"] else None
    if me:
        mine = person.get(me, {"total": 0, "places": {}})
        mine_days = sorted(d for d, per in by_day.items() if per.get(me))
        last14 = [(date.today() - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
        best = max((b for g_, m, n, b in marks if g_ == me and m == "space" and b is not None), default=None)
        out["me"] = {
            "total": mine["total"], "total_hm": hm(mine["total"]),
            "places": _bars([(k, s, 0) for k, s in mine["places"].items()], PLACES),
            "days_on": len(mine_days), "streak": _streak(set(mine_days)),
            "last14": [{"day": d, "seconds": by_day.get(d, {}).get(me, 0)} for d in last14],
            "space_best": best,
            "space_trips": sum(n or 0 for g_, m, n, b in marks if g_ == me and m == "space"),
            "looked_at": {"seconds": (looked[0] or 0) if looked else 0, "visits": (looked[1] or 0) if looked else 0},
        }
    if admin:
        last_day = {}
        for d, per in by_day.items():
            for gid in per:
                last_day[gid] = max(last_day.get(gid, ""), d)
        out["everyone"] = sorted(
            ({"id": gid, "name": names.get(gid, "?") if gid else "Guests", "guests": not gid, "total": p["total"], "total_hm": hm(p["total"]),
              "brain": hm(p["places"].get("brain", 0)), "farm": hm(p["places"].get("farm", 0)), "heroes": hm(p["places"].get("heroes", 0)),
              "days_on": sum(1 for per in by_day.values() if per.get(gid)), "last": last_day.get(gid, "")}
             for gid, p in person.items() if p["total"] and (not gid or gid in names)),
            key=lambda r: (r["guests"], -r["total"]))
    return out


def _streak(days):
    """Days in a row up to today (or yesterday) with some time on Nevet."""
    d = date.today()
    if d.isoformat() not in days:
        d -= timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    return n


def _catch_rows(days, grower_id=None):
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT m.grower_id, g.name, m.mark, SUM(m.count) FROM usage_marks m JOIN growers g ON g.id = m.grower_id "
                        "WHERE g.deleted_at IS NULL AND m.mark LIKE 'tap.%' AND m.day >= ?" + (" AND m.grower_id = ?" if grower_id else "") +
                        " GROUP BY m.grower_id, m.mark", (_since(days), *([grower_id] if grower_id else []))).fetchall()
    conn.close()
    return [(gid, name, mark[4:], n) for gid, name, mark, n in rows if n and mark[4:] in CATCHES]


def catch_board(days=None):
    """Everyone's catches on the 3D farm, most first: [{id, name, total, kinds: {kind: n}, rank}]."""
    per = {}
    for gid, name, kind, n in _catch_rows(days):
        p = per.setdefault(gid, {"id": gid, "name": name, "total": 0, "kinds": {}})
        p["kinds"][kind] = n
        p["total"] += n
    out = sorted(per.values(), key=lambda p: (-p["total"], p["name"].lower()))
    for p in out:                                      # (the same number, the same place)
        p["rank"] = 1 + sum(1 for q in out if q["total"] > p["total"])
    return out


def catches(grower_id):
    """One hero's catches, all time: {"total", "today", "rank", "kinds": [{kind, emoji, name, did, n}]}, most first."""
    mine = {kind: n for _g, _n, kind, n in _catch_rows(None, grower_id)}
    rank = next((p["rank"] for p in catch_board() if p["id"] == grower_id), None)
    kinds = [dict(kind=k, emoji=e, name=name, did=did, n=mine[k]) for k, (e, name, did) in CATCHES.items() if mine.get(k)]
    return {"total": sum(mine.values()), "today": sum(r[3] for r in _catch_rows(1, grower_id)), "rank": rank,
            "kinds": sorted(kinds, key=lambda k: -k["n"])}


def features(days=30, admin=False):
    """The newer parts of Nevet, counted from what's already in the database: music, the synth, games, the
    registers (amounts for admins only), the network, events, tags and new heroes."""
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds") if days else ""
    conn = farm_db.get_conn()

    def one(sql, args=()):
        try:
            r = conn.execute(sql, args).fetchone()
            return (r[0] or 0) if r else 0
        except Exception:                               # (a table this Nevet hasn't got yet)
            return 0
    out = {
        "songs_added": one("SELECT COUNT(*) FROM music_items WHERE added_at >= ?", (since,)),
        "songs_played": one("SELECT COUNT(*) FROM music_queue WHERE started_at IS NOT NULL AND started_at >= ?", (since,)),
        "patterns": one("SELECT COUNT(*) FROM synth_presets WHERE created_at >= ?", (since,)),
        "patterns_shared": one("SELECT COUNT(*) FROM synth_presets WHERE shared = 1 AND updated_at >= ?", (since,)),
        "chess": one("SELECT COUNT(*) FROM game_tables WHERE game = 'chess' AND status = 'over' AND ended_at >= ?", (since,)),
        "holdem": one("SELECT COUNT(*) FROM game_tables WHERE game = 'holdem' AND started_at >= ?", (since,)),
        "plots": one("SELECT COUNT(*) FROM game_tables WHERE game = 'plots' AND started_at >= ?", (since,)),
        "durak": one("SELECT COUNT(*) FROM game_tables WHERE game = 'durak' AND started_at >= ?", (since,)),
        "players": one("SELECT COUNT(DISTINCT s.grower_id) FROM game_seats s JOIN game_tables t ON t.id = s.table_id "
                       "WHERE t.updated_at >= ?", (since,)),
        "sales": one("SELECT COUNT(*) FROM pos_orders WHERE status = 'paid' AND paid_at >= ?", (since,)),
        "events": one("SELECT COUNT(*) FROM events WHERE deleted_at IS NULL AND starts_at >= ? AND starts_at <= ?",
                      (since, datetime.now().isoformat(timespec="seconds"))),
        "checkins": one("SELECT COUNT(*) FROM event_checkins WHERE at >= ?", (since,)),
        "rsvps": one("SELECT COUNT(*) FROM event_rsvps r JOIN events e ON e.id = r.event_id WHERE e.starts_at >= ? AND r.answer = 'going'",
                     (since,)),
        "scans": one("SELECT COUNT(*) FROM tag_scans WHERE at >= ?", (since,)),
        "joined": one("SELECT COUNT(*) FROM growers WHERE deleted_at IS NULL AND joined_at >= ?", (since,)),
        "linked": one("SELECT COUNT(*) FROM net_sites WHERE status = 'linked'"),
        "shared_heroes": one("SELECT COUNT(*) FROM growers WHERE deleted_at IS NULL AND net_share = 1"),
    }
    if admin:
        out["sales_cents"] = one("SELECT SUM(total_cents) FROM pos_orders WHERE status = 'paid' AND paid_at >= ?", (since,))
    conn.close()
    return out


def forget(grower_id, conn):
    """A hero deleted for good: their numbers go too (farm_db.purge_hero calls this with its connection)."""
    for table, col in (("screen_time", "grower_id"), ("usage_marks", "grower_id"), ("hero_looks", "hero_id")):
        conn.execute(f"DELETE FROM {table} WHERE {col} = ?", (grower_id,))
