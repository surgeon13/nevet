"""The Nevet network: Nevets that send to and receive from each other, wherever they are.

Every Nevet keeps a feed: the things it shares (its own profile, and the heroes who chose to share theirs), each one
an entry signed with the site's key (the same key that signs hero cards) and numbered in order. Linked Nevets swap
feeds: one call to the other's /api/net/sync sends what the other hasn't got yet and brings back what this one
hasn't got. So a Nevet behind home WiFi, which nobody can reach, still sends and receives: it calls the others.

A Nevet that others can reach (on the same WiFi, a tailnet, or a public address) also carries the feeds of the
Nevets linked to it to the others they're linked with. Two Nevets that can't reach each other still talk, through
one they're both linked to. Every entry keeps the signature of the Nevet that made it all the way, so a Nevet in
the middle can carry it but can't change it, and it only carries a feed to the Nevets its maker lists as linked.

A newer entry about the same thing replaces the older one (a hero's newer profile replaces the last), and only the
newest is kept. A hero who stops sharing, or is deleted, goes out as removed.

Linking: an admin makes an invite code (text or a QR code, good for a week and for one Nevet) and gives it to the
other Nevet's admin, who enters it. Entering it links both: at once if the first Nevet can be reached, otherwise
through a Nevet both are linked to, or when the other admin enters this one's code too.

Heroes: sharing is each hero's own choice (off until they turn it on), and only for heroes who sign in themselves:
a hero without a password (a child, say) is never shared. A shared hero's name, class, look, the date they joined
and their passport (level, rank, jobs, kilograms, events) go to the linked Nevets, and stay up to date there. Never
family, groups, notes, photos or anything else. A hero can say "that's me" about their hero on another Nevet; when
both heroes say it about each other, the link is confirmed: each Nevet shows the other's live passport, and a hero
who asks for it keeps the same look on all their Nevets. XP and powers never travel: they only grow from garden
work on each Nevet.
"""
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta
from urllib.parse import urlparse

import cards
import ed25519
import farm_db
import heroes
import payments

logger = logging.getLogger(__name__)

PROTO = 1
LINK_PREFIX = "NEVETLINK1:"
SYNC_PATH = "/api/net/sync"
KINDS = ("site", "hero", "hello")
BATCH = 200                     # entries in one call, each way
ROUNDS = 6                      # calls in one sync, while there's more to send
ENTRY_MAX = 12000               # bytes of one entry
REQ_MAX = 3_000_000             # bytes of one call
TIMEOUT = 12                    # seconds to wait for another Nevet
EVERY_S = 300                   # sync every five minutes (and soon after anything changes)
INVITE_DAYS = 7
SKEW = timedelta(days=1)        # a call's time may be this far off (a Pi without a clock battery)
NAME_MAX, AREA_MAX, ABOUT_MAX, URL_MAX = 60, 60, 280, 200


# ---------------------------------------------------------------- this Nevet: its key, name and address
_keys = {}


def _seed():
    """This Nevet's signing key (cards.py makes it), read once: signing often happens mid-write."""
    db = str(farm_db.DB_PATH)
    if db not in _keys:
        seed = cards._seed()
        _keys[db] = (seed, cards._b64(ed25519.public_key(seed)))
    return _keys[db][0]


def my_key():
    _seed()
    return _keys[str(farm_db.DB_PATH)][1]


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _sign(obj):
    obj["sig"] = cards._b64(ed25519.sign(_seed(), cards.canonical(obj)))
    return obj


def _verified(key, obj):
    try:
        pub, sig = cards._unb64(key), cards._unb64(obj["sig"])
        return len(pub) == 32 and ed25519.verify(pub, cards.canonical(obj), sig)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _key_ok(key):
    try:
        return isinstance(key, str) and len(key) < 60 and len(cards._unb64(key)) == 32
    except (ValueError, TypeError):
        return False


def fp(key):
    return cards.fingerprint(cards._unb64(key))


def _url_ok(u):
    if not u:
        return True
    p = urlparse(u)
    return p.scheme in ("http", "https") and bool(p.hostname) and len(u) <= URL_MAX and not p.username


def address():
    """Where other Nevets can reach this one: the address an admin set, else NEVET_PUBLIC_URL, else the address on
    the WiFi seen when an admin last opened the Network page. Empty: it can't be reached, so it calls the others."""
    return (farm_db.get_setting("net_url") or payments.public_url() or farm_db.get_setting("net_url_seen") or "").rstrip("/")


def saw_address(u):
    if u and _url_ok(u) and farm_db.get_setting("net_url_seen") != u:
        farm_db.set_setting("net_url_seen", u)


def me():
    key = my_key()
    return {"key": key, "fp": fp(key), "name": cards.site_name(), "url": address(), "area": farm_db.get_setting("net_area") or "",
            "about": farm_db.get_setting("net_about") or "", "url_set": farm_db.get_setting("net_url") or ""}


def save_settings(url, area, about):
    url = (url or "").strip().rstrip("/")
    if not _url_ok(url):
        return "The address must start with http:// or https://, like http://192.168.1.23:8000."
    farm_db.set_setting("net_url", url)
    farm_db.set_setting("net_area", " ".join((area or "").split())[:AREA_MAX])
    farm_db.set_setting("net_about", " ".join((about or "").split())[:ABOUT_MAX])
    kick()
    return None


# ---------------------------------------------------------------- linked Nevets
def _site(conn, key):
    return conn.execute("SELECT * FROM net_sites WHERE key = ?", (key,)).fetchone()


def _linked(conn):
    return {r["key"] for r in conn.execute("SELECT key FROM net_sites WHERE status = 'linked'")}


def _links_of(conn, key):
    r = _site(conn, key)
    try:
        return set(json.loads(r["links"] or "[]")) if r else set()
    except ValueError:
        return set()


def _link(conn, key, name, url, by=None, invite=None):
    """Links a Nevet (or links it again). A blocked one stays blocked unless an admin here enters its code (by)."""
    r = _site(conn, key)
    name = " ".join(str(name or "Nevet").split())[:NAME_MAX] or "Nevet"
    url = url if _url_ok(url) else ""
    if r and r["status"] == "blocked" and by is None:
        return False
    if r:
        conn.execute("UPDATE net_sites SET status = 'linked', name = COALESCE(NULLIF(?, ''), name), url = COALESCE(NULLIF(?, ''), url), "
                     "invite = COALESCE(?, invite) WHERE key = ?", (name, url, invite, key))
    else:
        conn.execute("INSERT INTO net_sites (key, fp, name, url, status, added_at, added_by, invite) VALUES (?, ?, ?, ?, 'linked', ?, ?, ?)",
                     (key, fp(key), name, url, _now(), by, invite))
    return True


def sites():
    """The Nevets this one knows, with how they're doing and how many heroes they share."""
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT * FROM net_sites ORDER BY status = 'linked' DESC, name COLLATE NOCASE").fetchall()
    shared = {r["origin"]: r["n"] for r in conn.execute(
        "SELECT origin, COUNT(*) AS n FROM net_feed WHERE kind = 'hero' AND body IS NOT NULL GROUP BY origin")}
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["heroes"] = shared.get(r["key"], 0)
        d["reachable"] = bool(r["url"])
        d.pop("their_have", None)
        d.pop("invite", None)
        out.append(d)
    return out


def unlink(key, block=False):
    """Stops swapping with a Nevet and forgets what it sent. block: it can't link again with an old invite code."""
    conn = farm_db.get_conn()
    if block:
        conn.execute("UPDATE net_sites SET status = 'blocked', links = NULL, their_have = NULL, invite = NULL WHERE key = ?", (key,))
    else:
        conn.execute("DELETE FROM net_sites WHERE key = ?", (key,))
    conn.execute("DELETE FROM net_feed WHERE origin = ?", (key,))
    conn.execute("DELETE FROM net_hero_links WHERE site_key = ?", (key,))
    conn.execute("UPDATE net_invites SET expires = '' WHERE used_by = ?", (key,))     # (its old hello can't link it again)
    conn.commit()
    conn.close()
    refresh_own()
    kick()


# ---------------------------------------------------------------- the feed
def _canon(body):
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _entry(r):
    return {"nevet_net": PROTO, "origin": r["origin"], "seq": r["seq"], "kind": r["kind"], "ref": r["ref"],
            "body": json.loads(r["body"]) if r["body"] is not None else None, "at": r["at"], "sig": r["sig"]}


def _next_seq(conn):
    row = conn.execute("SELECT value FROM app_settings WHERE key = 'net_seq'").fetchone()
    n = max(int(row["value"]) if row else 0,
            conn.execute("SELECT COALESCE(MAX(seq), 0) FROM net_feed WHERE origin = ?", (my_key(),)).fetchone()[0]) + 1
    conn.execute("INSERT INTO app_settings (key, value) VALUES ('net_seq', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(n),))
    return n


def _publish(conn, kind, ref, body):
    """Adds an entry to this Nevet's feed, unless it says nothing new. Returns True if it did."""
    mine = my_key()
    last = conn.execute("SELECT body FROM net_feed WHERE origin = ? AND kind = ? AND ref = ? ORDER BY seq DESC LIMIT 1",
                        (mine, kind, ref)).fetchone()
    text = _canon(body) if body is not None else None
    if (last is None and body is None) or (last is not None and last["body"] == text):
        return False
    e = _sign({"nevet_net": PROTO, "origin": mine, "seq": _next_seq(conn), "kind": kind, "ref": ref, "body": body, "at": _now()})
    conn.execute("INSERT INTO net_feed (origin, seq, kind, ref, body, at, sig, got_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (mine, e["seq"], kind, ref, text, e["at"], e["sig"], e["at"]))
    conn.execute("DELETE FROM net_feed WHERE origin = ? AND kind = ? AND ref = ? AND seq < ?", (mine, kind, ref, e["seq"]))
    return True


def _hero_body(conn, row):
    hero_class, look = heroes.hero_for_row(row)
    also = [{"site": r["site_key"], "ref": r["ref"]} for r in
            conn.execute("SELECT site_key, ref FROM net_hero_links WHERE grower_id = ? ORDER BY site_key", (row["id"],))]
    return {"name": row["name"], "class": hero_class, "appearance": look, "joined": (row["joined_at"] or "")[:10],
            "passport": cards.passport(row["id"]), "same_look": bool(row["net_same_look"]),
            "look_at": (row["look_at"] or row["joined_at"] or "")[:26], "also": also}


def _sharing(conn):
    return conn.execute("SELECT * FROM growers WHERE net_share = 1 AND password_hash IS NOT NULL AND deleted_at IS NULL").fetchall()


_feed_lock = threading.RLock()       # (one writer of this Nevet's own feed at a time: its numbers must not repeat)


def refresh_own():
    """Brings this Nevet's own feed up to date: its profile, and the heroes who share theirs. Returns how many
    entries changed."""
    with _feed_lock:
        return _refresh_own()


def _refresh_own():
    conn = farm_db.get_conn()
    linked = sorted(_linked(conn))
    if not linked and not conn.execute("SELECT 1 FROM net_feed LIMIT 1").fetchone():
        conn.close()
        return 0
    m = me()
    rows = _sharing(conn)
    bodies = [(str(row["id"]), _hero_body(conn, row)) for row in rows]          # (read everything before writing)
    n = _publish(conn, "site", "site", {"name": m["name"], "url": m["url"], "area": m["area"], "about": m["about"],
                                         "links": linked, "heroes": len(rows), "nevet": PROTO})
    sharing = set()
    for ref, body in bodies:
        sharing.add(ref)
        n += _publish(conn, "hero", ref, body)
    for r in conn.execute("SELECT ref FROM net_feed WHERE origin = ? AND kind = 'hero' AND body IS NOT NULL", (my_key(),)).fetchall():
        if r["ref"] not in sharing:
            n += _publish(conn, "hero", r["ref"], None)                 # stopped sharing, or gone: removed everywhere
    conn.commit()
    conn.close()
    return n


def _have(conn):
    """How far this Nevet has each linked Nevet's feed: {its key: the last entry's number}."""
    out = {k: 0 for k in _linked(conn)}
    for r in conn.execute("SELECT origin, MAX(seq) AS s FROM net_feed GROUP BY origin"):
        if r["origin"] in out:
            out[r["origin"]] = r["s"]
    return out


def _entries_for(conn, to, their_have, limit=BATCH):
    """What to send a linked Nevet: this Nevet's own entries, and the feeds of other linked Nevets that list it as
    linked, after what it already has. Plus introductions addressed to it."""
    mine = my_key()
    linked = _linked(conn)
    if to not in linked:
        return []
    their_have = their_have if isinstance(their_have, dict) else {}
    near = _links_of(conn, to) | {to}          # an introduction goes to its Nevet, or to one linked to it that can carry it
    out = []
    for (origin,) in conn.execute("SELECT DISTINCT origin FROM net_feed").fetchall():
        if origin == to:
            continue
        if origin != mine and not (origin in linked and to in _links_of(conn, origin)):
            continue
        try:
            since = int(their_have.get(origin) or 0)
        except (TypeError, ValueError):
            since = 0
        out += [_entry(r) for r in conn.execute("SELECT * FROM net_feed WHERE origin = ? AND seq > ? ORDER BY seq LIMIT ?",
                                                (origin, since, limit)) if r["kind"] != "hello" or r["ref"] in near]
    out.sort(key=lambda e: (e["origin"] != mine, e["origin"], e["seq"]))
    return out[:limit]


def _clean(kind, body):
    """The body of an entry, checked and tidied for showing here (raises ValueError). The entry itself is kept
    exactly as it came, so its signature still holds when it's carried on."""
    if kind == "hero" and body is None:
        return None
    if not isinstance(body, dict):
        raise ValueError("no body")
    text = lambda k, n: " ".join(str(body.get(k) or "").split())[:n]
    if kind == "site":
        links = body.get("links") or []
        if not isinstance(links, list) or len(links) > 500 or not all(_key_ok(k) for k in links):
            raise ValueError("links")
        url = str(body.get("url") or "")
        return {"name": text("name", NAME_MAX) or "Nevet", "url": url if _url_ok(url) else "", "area": text("area", AREA_MAX),
                "about": text("about", ABOUT_MAX), "links": links, "heroes": int(body.get("heroes") or 0)}
    if kind == "hello":
        if not _key_ok(body.get("to")) or not isinstance(body.get("token"), str) or len(body["token"]) > 64:
            raise ValueError("hello")
        url = str(body.get("url") or "")
        return {"to": body["to"], "token": body["token"], "name": text("name", NAME_MAX), "url": url if _url_ok(url) else ""}
    name, err = heroes.validate_name(body.get("name"))
    if err:
        raise ValueError(err)
    hero_class = heroes.normalize_class(body.get("class"))
    look = heroes.normalize(body.get("appearance") if isinstance(body.get("appearance"), dict) else {}, name, hero_class)
    pp = body.get("passport") if isinstance(body.get("passport"), dict) else {}
    num = lambda k: pp.get(k) if isinstance(pp.get(k), (int, float)) and not isinstance(pp.get(k), bool) else 0
    clean_pp = {k: num(k) for k in ("level", "xp", "actions", "plants", "harvest_kg", "worm_kg", "events")}
    clean_pp["rank"] = str(pp.get("rank") or "")[:40]
    also = body.get("also") if isinstance(body.get("also"), list) else []
    also = [{"site": a["site"], "ref": str(a["ref"])[:20]} for a in also[:20]
            if isinstance(a, dict) and _key_ok(a.get("site")) and a.get("ref") is not None]
    return {"name": name, "class": hero_class, "appearance": look, "joined": text("joined", 10), "passport": clean_pp,
            "same_look": body.get("same_look") is True, "look_at": text("look_at", 26), "also": also}


def _store(conn, e):
    """Keeps an entry that came from another Nevet. Returns 'new', 'old' (had it, or a newer one) or 'bad'."""
    mine = my_key()
    try:
        origin, seq, kind, ref = e["origin"], e["seq"], e["kind"], e["ref"]
        if (e.get("nevet_net") != PROTO or not _key_ok(origin) or not isinstance(seq, int) or isinstance(seq, bool) or seq < 1
                or kind not in KINDS or not isinstance(ref, str) or len(ref) > 80 or not isinstance(e.get("at"), str)
                or len(e["at"]) > 32 or len(cards.canonical(e)) > ENTRY_MAX):
            return "bad"
    except (KeyError, TypeError, AttributeError):
        return "bad"
    if origin == mine:
        return "old"
    site = _site(conn, origin)
    if site and site["status"] == "blocked":
        return "old"
    if not (site and site["status"] == "linked") and not (kind == "hello" and ref == mine):
        return "old"                                       # not a Nevet this one swaps with
    if conn.execute("SELECT 1 FROM net_feed WHERE origin = ? AND (seq = ? OR (kind = ? AND ref = ? AND seq > ?))",
                    (origin, seq, kind, ref, seq)).fetchone():
        return "old"
    if not _verified(origin, e):
        return "bad"
    try:
        body = _clean(kind, e["body"])
    except (ValueError, TypeError, AttributeError):
        return "bad"
    conn.execute("INSERT INTO net_feed (origin, seq, kind, ref, body, at, sig, got_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (origin, seq, kind, ref, _canon(e["body"]) if e["body"] is not None else None, e["at"], e["sig"], _now()))
    conn.execute("DELETE FROM net_feed WHERE origin = ? AND kind = ? AND ref = ? AND seq < ?", (origin, kind, ref, seq))
    if kind == "site" and site:
        conn.execute("UPDATE net_sites SET name = ?, url = COALESCE(NULLIF(?, ''), url), area = ?, about = ?, links = ? WHERE key = ?",
                     (body["name"], body["url"], body["area"], body["about"], json.dumps(body["links"]), origin))
    if kind == "hello" and ref == mine and not (site and site["status"] == "linked"):
        _hello(conn, origin, body)
    return "new"


def _invite_ok(conn, token, key):
    inv = conn.execute("SELECT * FROM net_invites WHERE token = ?", (str(token or ""),)).fetchone()
    return bool(inv and inv["expires"] >= _now() and inv["used_by"] in (None, key))


def _use_invite(conn, token, key):
    conn.execute("UPDATE net_invites SET used_by = ?, used_at = ? WHERE token = ?", (key, _now(), token))


def _hello(conn, origin, body):
    """A Nevet that entered this one's invite code says hello (it came through a Nevet both are linked to)."""
    if _invite_ok(conn, body["token"], origin) and _link(conn, origin, body["name"], body["url"]):
        _use_invite(conn, body["token"], origin)
        conn.execute("DELETE FROM net_feed WHERE origin = ?", (origin,))       # (its whole feed comes next, from the start)
        logger.info("Linked with the Nevet %s (%s), through another Nevet", body["name"], fp(origin))


# ---------------------------------------------------------------- swapping: calling another Nevet, and being called
def _call(to, body, url):
    """Posts a signed call to another Nevet's /api/net/sync and returns its answer. Tests swap this out."""
    req = urllib.request.Request(url + SYNC_PATH, data=json.dumps(body, separators=(",", ":")).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": f"Nevet/{PROTO}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read(REQ_MAX + 1)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read(4000) or b"{}").get("error")
        except ValueError:
            msg = None
        raise ConnectionError(msg or f"it answered {e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise ConnectionError("couldn't reach it" + (f" ({getattr(e, 'reason', e)})" if str(getattr(e, 'reason', e)) else ""))
    if len(raw) > REQ_MAX:
        raise ConnectionError("its answer was too big")
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise ConnectionError("its answer wasn't a Nevet's")


transport = _call


def _apply(conn, entries):
    """Keeps the entries of a call. Introductions first: a Nevet that just linked through one gets the rest of
    that Nevet's feed in the same call."""
    entries = [e for e in (entries if isinstance(entries, list) else [])[:BATCH * 2]]
    entries.sort(key=lambda e: not (isinstance(e, dict) and e.get("kind") == "hello"))
    counts = {"new": 0, "old": 0, "bad": 0}
    for e in entries:
        counts[_store(conn, e) if isinstance(e, dict) else "bad"] += 1
    return counts


def _message(conn, to, extra=None):
    m = me()
    body = {"nevet_net": PROTO, "from": {"key": m["key"], "name": m["name"], "url": m["url"]}, "to": to, "at": _now(), "have": _have(conn)}
    body.update(extra or {})
    return body


def sync_with(key):
    """Swaps feeds with one linked Nevet that can be reached. Returns (ok, what happened)."""
    conn = farm_db.get_conn()
    site = _site(conn, key)
    if not site or site["status"] != "linked":
        conn.close()
        return False, "It isn't linked."
    if not site["url"]:
        conn.close()
        return False, "It can't be reached; it calls this Nevet instead."
    got = sent = 0
    try:
        for _ in range(ROUNDS):
            try:
                their_have = json.loads(site["their_have"] or "{}")
            except ValueError:
                their_have = {}
            out = _entries_for(conn, key, their_have)
            req = _message(conn, key, {"entries": out})
            if site["invite"]:
                req["invite"] = site["invite"]
            resp = transport(key, _sign(req), site["url"])
            if not isinstance(resp, dict) or not isinstance(resp.get("from"), dict) or resp["from"].get("key") != key \
                    or resp.get("to") != my_key() or not _verified(key, resp):
                raise ConnectionError("the answer wasn't signed by that Nevet (is the address right?)")
            counts = _apply(conn, resp.get("entries"))
            got += counts["new"]
            sent += len(out)
            conn.execute("UPDATE net_sites SET their_have = ?, invite = NULL, last_ok = ?, last_try = ?, last_error = NULL WHERE key = ?",
                         (json.dumps(resp.get("have") if isinstance(resp.get("have"), dict) else {}), _now(), _now(), key))
            conn.commit()
            site = _site(conn, key)
            if len(out) < BATCH and len(resp.get("entries") or []) < BATCH:
                break
    except ConnectionError as e:
        conn.execute("UPDATE net_sites SET last_try = ?, last_error = ? WHERE key = ?", (_now(), str(e)[:200], key))
        conn.commit()
        conn.close()
        return False, str(e)
    conn.close()
    if got:
        apply_looks()
    return True, f"Sent {sent}, received {got}."


def handle(req):
    """Another Nevet's call to /api/net/sync. Returns (answer, HTTP status)."""
    if not isinstance(req, dict) or req.get("nevet_net") != PROTO or not isinstance(req.get("from"), dict):
        return {"error": "That isn't a Nevet network call."}, 400
    mine, key = my_key(), req["from"].get("key")
    if req.get("to") != mine:
        return {"error": "That call is for another Nevet."}, 400
    if not _key_ok(key) or key == mine:
        return {"error": "That call has no Nevet key."}, 400
    try:
        at = datetime.fromisoformat(str(req.get("at")))
    except ValueError:
        return {"error": "That call has no time."}, 400
    if abs(datetime.now() - at.replace(tzinfo=None)) > SKEW:
        return {"error": "That call's time is more than a day off: check the clock."}, 400
    if not _verified(key, req):
        return {"error": "That call's signature doesn't match."}, 401
    conn = farm_db.get_conn()
    site = _site(conn, key)
    url = str(req["from"].get("url") or "")
    if site and site["status"] == "blocked":
        conn.close()
        return {"error": "This Nevet doesn't swap with yours."}, 403
    if not (site and site["status"] == "linked"):
        token = req.get("invite")
        if not (token and _invite_ok(conn, token, key) and _link(conn, key, req["from"].get("name"), url)):
            conn.close()
            return {"error": "This Nevet isn't linked with yours. Its admin can give you an invite code."}, 403
        _use_invite(conn, token, key)
        logger.info("Linked with the Nevet %s (%s): it entered an invite code", req["from"].get("name"), fp(key))
    elif url and _url_ok(url):
        conn.execute("UPDATE net_sites SET url = ? WHERE key = ?", (url, key))
    counts = _apply(conn, req.get("entries"))
    have = req.get("have") if isinstance(req.get("have"), dict) else {}
    conn.execute("UPDATE net_sites SET their_have = ?, last_heard = ? WHERE key = ?", (json.dumps(have), _now(), key))
    conn.commit()
    conn.close()
    if counts["new"]:
        apply_looks()
    refresh_own()                                               # (the freshest of this Nevet goes back in the answer)
    conn = farm_db.get_conn()
    answer = _sign(_message(conn, key, {"entries": _entries_for(conn, key, have)}))
    conn.close()
    if counts["new"]:
        kick()                                                  # carry it on to the others soon
    return answer, 200


def sync_all():
    """Swaps with every linked Nevet that can be reached. Returns [(name, ok, what happened)]."""
    refresh_own()
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT key, name FROM net_sites WHERE status = 'linked' AND COALESCE(url, '') != ''").fetchall()
    conn.close()
    out = []
    for r in rows:
        ok, msg = sync_with(r["key"])
        out.append((r["name"], ok, msg))
    return out


# ---------------------------------------------------------------- invite codes
def _b64z(obj):
    return cards._b64(zlib.compress(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), 9))


def make_invite(by, url_now=""):
    """A code another Nevet's admin enters to link with this one: good for a week, for one Nevet."""
    token = secrets.token_urlsafe(16)
    expires = (datetime.now() + timedelta(days=INVITE_DAYS)).isoformat(timespec="seconds")
    conn = farm_db.get_conn()
    conn.execute("INSERT INTO net_invites (token, made_by, made_at, expires) VALUES (?, ?, ?, ?)", (token, by, _now(), expires))
    conn.commit()
    conn.close()
    m = me()
    card = _sign({"nevet_link": PROTO, "name": m["name"], "key": m["key"], "url": m["url"] or url_now.rstrip("/"), "token": token, "expires": expires})
    return {"code": LINK_PREFIX + _b64z(card), "expires": expires, "url": card["url"]}


def read_invite(text):
    """An invite code, checked. Returns (info, error)."""
    text = "".join((text or "").split())
    if not text.startswith(LINK_PREFIX):
        return None, "That isn't a Nevet invite code (it starts with NEVETLINK1:)."
    try:
        raw = zlib.decompressobj().decompress(cards._unb64(text[len(LINK_PREFIX):]), 8000)
        card = json.loads(raw.decode("utf-8"))
        ok = isinstance(card, dict) and card.get("nevet_link") == PROTO and _key_ok(card.get("key")) and _verified(card["key"], card)
    except (ValueError, zlib.error, UnicodeDecodeError, TypeError):
        ok = False
    if not ok:
        return None, "That invite code couldn't be read, or was changed. Copy it again, whole."
    if card["key"] == my_key():
        return None, "That's this Nevet's own invite code."
    if str(card.get("expires") or "") < _now():
        return None, "That invite code has expired. Ask for a new one."
    url = str(card.get("url") or "")
    return {"key": card["key"], "fp": fp(card["key"]), "name": " ".join(str(card.get("name") or "Nevet").split())[:NAME_MAX],
            "url": url if _url_ok(url) else "", "token": str(card.get("token") or "")[:64]}, None


def accept(info, by):
    """Links with the Nevet whose invite code an admin here entered. Returns (linked both ways, what happened)."""
    m = me()
    with _feed_lock:
        conn = farm_db.get_conn()
        _link(conn, info["key"], info["name"], info["url"], by=by, invite=info["token"])
        _publish(conn, "hello", info["key"], {"to": info["key"], "token": info["token"], "name": m["name"], "url": m["url"]})
        conn.commit()
        conn.close()
    refresh_own()
    logger.info("Entered the invite code of the Nevet %s (%s)", info["name"], info["fp"])
    if info["url"]:
        ok, msg = sync_with(info["key"])
        if ok:
            return True, f"Linked with {info['name']}. {msg}"
        return False, f"Linked here, but {info['name']} couldn't be reached yet ({msg}). It will try again every few minutes."
    sync_all()
    return False, (f"Linked here. {info['name']} can't be reached from outside, so it will link when it calls this Nevet, "
                   "or through a Nevet you're both linked to. Or give its admin this Nevet's own invite code.")


# ---------------------------------------------------------------- heroes across Nevets
def _remote_rows(conn, origin=None):
    sql = ("SELECT f.*, s.name AS site_name, s.fp AS site_fp, s.url AS site_url FROM net_feed f JOIN net_sites s ON s.key = f.origin "
           "WHERE f.kind = 'hero' AND f.body IS NOT NULL AND s.status = 'linked'")
    return conn.execute(sql + (" AND f.origin = ?" if origin else "") + " ORDER BY s.name COLLATE NOCASE, f.ref",
                        (origin,) if origin else ()).fetchall()


def _hero(r):
    try:
        b = _clean("hero", json.loads(r["body"]))
    except (ValueError, TypeError):
        return None
    b.update({"site": r["origin"], "ref": r["ref"], "site_name": r["site_name"], "site_fp": r["site_fp"], "site_url": r["site_url"],
              "updated": r["at"][:10], "class_info": heroes.class_by_id(b["class"])})
    return b


def remote_heroes(origin=None):
    """The heroes linked Nevets share, newest profile each."""
    conn = farm_db.get_conn()
    rows = _remote_rows(conn, origin)
    conn.close()
    return [h for h in (_hero(r) for r in rows) if h]


def _says_me(h, mine, grower_id):
    return any(a["site"] == mine and a["ref"] == str(grower_id) for a in h["also"])


def my_links(grower_id):
    """A hero's "that's me" links: each with the hero there, and whether that hero said the same (confirmed)."""
    mine = my_key()
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT l.*, s.name AS site_name FROM net_hero_links l LEFT JOIN net_sites s ON s.key = l.site_key "
                        "WHERE l.grower_id = ? ORDER BY s.name", (grower_id,)).fetchall()
    out = []
    for r in rows:
        f = conn.execute("SELECT f.*, s.name AS site_name, s.fp AS site_fp, s.url AS site_url FROM net_feed f JOIN net_sites s ON s.key = f.origin "
                         "WHERE f.origin = ? AND f.kind = 'hero' AND f.ref = ? AND f.body IS NOT NULL", (r["site_key"], r["ref"])).fetchone()
        h = _hero(f) if f else None
        out.append({"site": r["site_key"], "site_name": r["site_name"] or "a Nevet", "ref": r["ref"], "hero": h,
                    "confirmed": bool(h and _says_me(h, mine, grower_id))})
    conn.close()
    return out


def says_me(grower_id):
    """Heroes on other Nevets who say they're this hero, and this hero hasn't said so back yet."""
    mine = my_key()
    claimed = {(l["site"], l["ref"]) for l in my_links(grower_id)}
    return [h for h in remote_heroes() if _says_me(h, mine, grower_id) and (h["site"], h["ref"]) not in claimed]


def claim(grower_id, site_key, ref):
    """This hero says "that's me" about a hero on a linked Nevet (one per Nevet)."""
    conn = farm_db.get_conn()
    ok = conn.execute("SELECT 1 FROM net_feed f JOIN net_sites s ON s.key = f.origin WHERE f.origin = ? AND f.kind = 'hero' AND f.ref = ? "
                      "AND f.body IS NOT NULL AND s.status = 'linked'", (site_key, str(ref))).fetchone()
    if ok:
        conn.execute("INSERT INTO net_hero_links (grower_id, site_key, ref, at) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(grower_id, site_key) DO UPDATE SET ref = excluded.ref, at = excluded.at", (grower_id, site_key, str(ref), _now()))
        conn.commit()
    conn.close()
    if ok:
        refresh_own()
        kick()
    return bool(ok)


def unclaim(grower_id, site_key):
    conn = farm_db.get_conn()
    conn.execute("DELETE FROM net_hero_links WHERE grower_id = ? AND site_key = ?", (grower_id, site_key))
    conn.commit()
    conn.close()
    refresh_own()
    kick()


def sharing(grower_id):
    row = farm_db.get_grower(grower_id)
    return {"share": bool(row["net_share"]), "same_look": bool(row["net_same_look"]), "can": bool(row["password_hash"])}


def set_sharing(grower_id, share, same_look):
    conn = farm_db.get_conn()
    conn.execute("UPDATE growers SET net_share = ?, net_same_look = ? WHERE id = ? AND password_hash IS NOT NULL",
                 (1 if share else 0, 1 if (share and same_look) else 0, grower_id))
    conn.commit()
    conn.close()
    refresh_own()
    kick()


def passports(grower_id):
    """Where else this hero is a hero, live from the network (confirmed links only), like hero cards' passports."""
    out = []
    for l in my_links(grower_id):
        h = l["hero"]
        if not (l["confirmed"] and h):
            continue
        pp = h["passport"]
        out.append({"id": None, "home": h["site_name"], "url": h["site_url"], "fingerprint": h["site_fp"], "name": h["name"],
                    "issued": h["updated"], "level": pp["level"], "rank": pp["rank"], "actions": pp["actions"],
                    "harvest_kg": pp["harvest_kg"], "worm_kg": pp["worm_kg"], "events": pp["events"], "live": True,
                    "key": l["site"], "ref": l["ref"]})
    return out


def apply_looks():
    """Heroes who keep the same look on all their Nevets: a newer look from a confirmed linked hero who also keeps
    the same look everywhere is put on here. Returns how many heroes changed."""
    mine = my_key()
    conn = farm_db.get_conn()
    rows = conn.execute("SELECT * FROM growers WHERE net_share = 1 AND net_same_look = 1 AND password_hash IS NOT NULL "
                        "AND deleted_at IS NULL").fetchall()
    changed = 0
    for row in rows:
        mine_at = (row["look_at"] or row["joined_at"] or "")[:26]
        best = None
        for l in conn.execute("SELECT * FROM net_hero_links WHERE grower_id = ?", (row["id"],)).fetchall():
            f = conn.execute("SELECT body FROM net_feed WHERE origin = ? AND kind = 'hero' AND ref = ? AND body IS NOT NULL",
                             (l["site_key"], l["ref"])).fetchone()
            if not f:
                continue
            try:
                h = _clean("hero", json.loads(f["body"]))
            except (ValueError, TypeError):
                continue
            if h["same_look"] and _says_me(h, mine, row["id"]) and h["look_at"] > mine_at and (not best or h["look_at"] > best["look_at"]):
                best = h
        if best:
            look = heroes.normalize(best["appearance"], row["name"], best["class"])
            conn.execute("UPDATE growers SET hero_class = ?, appearance = ?, look_at = ? WHERE id = ?",
                         (best["class"], json.dumps(look), best["look_at"], row["id"]))
            changed += 1
            logger.info("%s's look came from their linked hero", row["name"])
    conn.commit()
    conn.close()
    if changed:
        refresh_own()
    return changed


def forget_hero(conn, grower_id):
    """(farm_db.purge_hero) A hero deleted for good: their "that's me" links go."""
    conn.execute("DELETE FROM net_hero_links WHERE grower_id = ?", (grower_id,))


# ---------------------------------------------------------------- in the background: every few minutes, and soon after changes
_kick = threading.Event()
_thread = None
_lock = threading.Lock()


def kick():
    _kick.set()


def start():
    """Starts swapping in the background (once). NEVET_NET=0 turns it off (the tests do)."""
    global _thread
    import os
    if os.environ.get("NEVET_NET", "1") == "0":
        return
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="nevet-network", daemon=True)
            _thread.start()


def _loop():
    time.sleep(20)
    while True:
        try:
            conn = farm_db.get_conn()
            any_linked = conn.execute("SELECT 1 FROM net_sites WHERE status = 'linked' LIMIT 1").fetchone()
            conn.close()
            if any_linked:
                for name, ok, msg in sync_all():
                    if not ok:
                        logger.info("Network: %s: %s", name, msg)
                apply_looks()
        except Exception:                                   # (never let the network stop the farm)
            logger.exception("Network sync failed")
        _kick.wait(EVERY_S)
        if _kick.is_set():
            _kick.clear()
            time.sleep(3)                                   # (a few changes in a row go out together)
