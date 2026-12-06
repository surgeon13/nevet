"""Nevet Music: listening together to Bandcamp, SoundCloud and Mixcloud.

Members paste a link (or a service's embed code). The station looks up the title, the artist and the cover once, and
keeps only that and the address of the service's own player: the music itself streams from the service straight to
the phone that plays it, never through the Pi.

The party: anyone queues music, and one device plugged into the speakers opens the speaker page, which plays the
queue in order and moves on by itself when a SoundCloud or Mixcloud item ends (Bandcamp's player can't say when it
ends, so someone taps Next). Everyone else sees what's on and what's next on their own phone, and the farm's party
shows what's playing.

The station only ever fetches from these services (https, their own hosts, redirects only among them), and a player
is only ever one of their players (safe_player), built here from what the lookup found, never pasted HTML.
"""
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import farm_db

SOURCES = {"bandcamp": "Bandcamp", "soundcloud": "SoundCloud", "mixcloud": "Mixcloud"}
TIMEOUT = 10
PAGE_MAX = 1_500_000            # bytes read from a page at most
TITLE_MAX = 120
QUEUE_MAX = 100                 # waiting in the party queue at most
USER_AGENT = "Nevet/1.0 (a garden station looking up a music link)"

# a player is one of these, and nothing else
PLAYERS = {"bandcamp.com": "/EmbeddedPlayer/", "w.soundcloud.com": "/player/",
           "www.mixcloud.com": "/widget/iframe/", "player-widget.mixcloud.com": "/widget/iframe/"}
HEIGHT = {"bandcamp": 120, "soundcloud": 166, "soundcloud-set": 300, "mixcloud": 120}
MINI = {"bandcamp": 42, "soundcloud": 20, "mixcloud": 60}       # the services' slim players (the farm's radio)


class MusicError(ValueError):
    pass


# ---------- where the station may fetch from
def _allowed_host(host):
    host = (host or "").lower().rstrip(".")
    return (host in ("soundcloud.com", "api.soundcloud.com", "on.soundcloud.com", "m.soundcloud.com", "www.mixcloud.com",
                     "app.mixcloud.com", "api.mixcloud.com", "mixcloud.com", "bandcamp.com")
            or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\.bandcamp\.com", host) is not None)


class _SameServices(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != "https" or not _allowed_host(u.hostname):
            raise MusicError("The music service sent the station somewhere else. Try the link from its Share button.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameServices)


def fetch(url):
    """GET from one of the music services: (final url, text). The tests swap this for their own."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or not _allowed_host(u.hostname):
        raise MusicError("The station only looks things up on Bandcamp, SoundCloud and Mixcloud.")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"})
    try:
        with _opener.open(req, timeout=TIMEOUT) as r:
            return r.geturl(), r.read(PAGE_MAX).decode("utf-8", "replace")
    except MusicError:
        raise
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise MusicError("That link isn't there any more (or it's private).") from None
        raise MusicError(f"The music service answered {e.code}. Try again in a minute.") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise MusicError("The station couldn't reach the music service: is it online?") from None


# ---------- players
def safe_player(src):
    """src if it's one of the three services' players (https, their host, their player path), else None."""
    try:
        u = urllib.parse.urlsplit(src or "")
    except ValueError:
        return None
    path = PLAYERS.get((u.hostname or "").lower())
    if u.scheme != "https" or not path or not u.path.startswith(path) or u.username or u.port not in (None, 443):
        return None
    if any(c in src for c in "\"'<> \\\n\r\t"):
        return None
    return src


def bandcamp_player(kind, item_id):
    return ("https://bandcamp.com/EmbeddedPlayer/{}={}/size=large/bgcol=ffffff/linkcol=0687f5/tracklist=false/"
            "artwork=small/transparent=true/".format("album" if kind == "album" else "track", int(item_id)))


def soundcloud_player(target):
    return "https://w.soundcloud.com/player/?url=" + urllib.parse.quote(target, safe="")


def mixcloud_player(feed):
    return "https://www.mixcloud.com/widget/iframe/?feed=" + urllib.parse.quote(feed, safe="")


def play_src(item, autoplay=False, mini=False):
    """The player's address with Nevet's options: start playing (after a tap), and the slim one (mini)."""
    src = safe_player(item["player"])
    if not src:
        return None
    if item["source"] == "bandcamp" and mini:
        src = src.replace("/size=large/", "/size=small/").replace("tracklist=false/artwork=small/", "")
    elif item["source"] == "soundcloud":
        src += "&color=%2376a83a&show_artwork=true&show_comments=false&hide_related=true&visual=false"
        src += "&auto_play=" + ("true" if autoplay else "false") + ("&inverse=false&show_user=true" if mini else "")
    elif item["source"] == "mixcloud":
        src += ("&" if "?" in src else "?") + "hide_cover=1&light=1" + ("&autoplay=1" if autoplay else "") + ("&mini=1" if mini else "")
    return safe_player(src)


# ---------- reading a link or an embed code
def _clip(s, n=TITLE_MAX):
    s = " ".join(html.unescape(str(s or "")).split())
    return s[:n].rstrip()


def _slug_title(slug):
    return _clip(urllib.parse.unquote(slug).replace("-", " ").replace("_", " ")).capitalize()


def _meta(page, prop):
    for pat in (r'<meta[^>]+(?:property|name)=["\']{}["\'][^>]*content=["\']([^"\']*)["\']',
                r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{}["\']'):
        m = re.search(pat.format(re.escape(prop)), page, re.I)
        if m:
            return html.unescape(m.group(1))
    return None


def _image(url):
    u = urllib.parse.urlsplit(url or "")
    return url if u.scheme == "https" and u.hostname and not any(c in url for c in "\"'<> ") else None


def _iframe_src(text):
    m = re.search(r'<iframe[^>]*\ssrc=["\']([^"\']+)["\']', text, re.I)
    return html.unescape(m.group(1)) if m else None


def _link_text(text):
    """The words of the links after a pasted embed's player ("Album by Artist", "Artist · Title")."""
    words = [_clip(re.sub(r"<[^>]+>", "", t)) for t in re.findall(r"<a[^>]*>(.*?)</a>", text, re.I | re.S)]
    return [w for w in words if w]


def read_link(text):
    """A pasted link or embed code -> {source, kind, url, player, title, artist, image}. MusicError says what's wrong."""
    text = (text or "").strip()
    if not text:
        raise MusicError("Paste a link from Bandcamp, SoundCloud or Mixcloud.")
    if len(text) > 4000:
        raise MusicError("That's too long for a link.")
    if "<iframe" in text.lower():
        return _from_embed(text)
    m = re.search(r"https?://\S+", text)
    url = m.group(0).rstrip(".,)>\"'") if m else ("https://" + text if re.match(r"^[\w.-]+\.(com)/", text) else text)
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host:
        raise MusicError("That isn't a link. Copy it from the Share button on Bandcamp, SoundCloud or Mixcloud.")
    url = urllib.parse.urlunsplit(("https", host, u.path or "/", u.query, ""))
    if host.endswith("soundcloud.com"):
        return _soundcloud(url.replace("://m.soundcloud.com", "://soundcloud.com"))
    if host.endswith("mixcloud.com"):
        return _mixcloud(url)
    if host == "bandcamp.com" or host.endswith(".bandcamp.com"):
        return _bandcamp(url)
    raise MusicError("Nevet plays music from Bandcamp, SoundCloud and Mixcloud. That link is from somewhere else.")


def _soundcloud(url):
    path = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
    short = urllib.parse.urlsplit(url).hostname == "on.soundcloud.com"
    if not path or (not short and path[0] in ("discover", "search", "you", "feed", "stream", "upload", "charts")):
        raise MusicError("Paste a SoundCloud track, set (playlist) or profile link.")
    kind = "set" if len(path) >= 3 and path[1] == "sets" else "track" if len(path) >= 2 else "profile"
    title, artist, image, target = None, None, None, url.split("?")[0]
    try:
        _, body = fetch("https://soundcloud.com/oembed?format=json&url=" + urllib.parse.quote(url, safe=""))
        info = json.loads(body)
        title, artist, image = info.get("title"), info.get("author_name"), info.get("thumbnail_url")
        src = _iframe_src(info.get("html") or "")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(src or "").query).get("url")
        if q and urllib.parse.urlsplit(q[0]).hostname == "api.soundcloud.com":
            target = q[0]
            kind = "set" if "/playlists/" in target else "profile" if "/users/" in target else "track"
    except MusicError:
        if short:
            raise
    except (ValueError, TypeError, AttributeError):
        pass
    if title and artist and title.endswith(" by " + artist):
        title = title[: -len(" by " + artist)]
    return {"source": "soundcloud", "kind": kind, "url": url, "player": soundcloud_player(target),
            "title": _clip(title) or _slug_title(path[-1]), "artist": _clip(artist) or (_slug_title(path[0]) if not short else ""),
            "image": _image(image)}


def _mixcloud(url):
    path = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
    if not path or path[0] in ("live", "discover", "search", "upload", "select", "categories", "dashboard"):
        raise MusicError("Paste a Mixcloud show link (Mixcloud's live streams can't play here).")
    if not all(re.fullmatch(r"[\w.\-%~]+", p) for p in path):
        raise MusicError("That Mixcloud link looks broken.")
    feed = "/" + "/".join(path) + "/"
    title, artist, image, player = None, None, None, None
    for api in ("https://app.mixcloud.com/oembed/", "https://www.mixcloud.com/oembed/"):
        try:
            _, body = fetch(api + "?format=json&url=" + urllib.parse.quote("https://www.mixcloud.com" + feed, safe=""))
            info = json.loads(body)
            title, artist, image = info.get("title"), info.get("author_name"), info.get("image") or info.get("thumbnail_url")
            player = safe_player(_iframe_src(info.get("html") or ""))
            break
        except (MusicError, ValueError, TypeError, AttributeError):
            continue
    return {"source": "mixcloud", "kind": "show" if len(path) >= 2 else "profile", "url": "https://www.mixcloud.com" + feed,
            "player": player or mixcloud_player(feed), "title": _clip(title) or _slug_title(path[-1]),
            "artist": _clip(artist) or _slug_title(path[0]), "image": _image(image)}


def _bandcamp(url):
    u = urllib.parse.urlsplit(url)
    if not re.match(r"^/(album|track)/[^/]+", u.path or ""):
        raise MusicError("Paste a Bandcamp album or track link (the artist's front page has no player).")
    try:
        final, page = fetch(urllib.parse.urlunsplit(("https", u.hostname, u.path, "", "")))
    except MusicError as e:
        raise MusicError(str(e) + " Or paste the Embed code from the Share / Embed button on Bandcamp.") from None
    kind, item_id = None, None
    props = _meta(page, "bc-page-properties")
    if props:
        try:
            p = json.loads(props)
            kind, item_id = {"a": "album", "t": "track"}.get(p.get("item_type")), int(p.get("item_id"))
        except (ValueError, TypeError, AttributeError):
            kind, item_id = None, None
    if not item_id:
        for prop in ("og:video", "og:video:secure_url", "twitter:player"):
            m = re.search(r"/(album|track)=(\d+)", _meta(page, prop) or "")
            if m:
                kind, item_id = m.group(1), int(m.group(2))
                break
    if not item_id or not kind:
        raise MusicError("The station couldn't find Bandcamp's player on that page. Paste the Embed code from its Share / Embed button.")
    title, artist = _meta(page, "og:title") or "", ""
    m = re.match(r"^(.*), by (.*)$", title)
    if m:
        title, artist = m.group(1), m.group(2)
    if not artist:
        site = _meta(page, "og:site_name")
        artist = site or ""
    return {"source": "bandcamp", "kind": kind, "url": final.split("?")[0], "player": bandcamp_player(kind, item_id),
            "title": _clip(title) or _slug_title(u.path.split("/")[2]), "artist": _clip(artist), "image": _image(_meta(page, "og:image"))}


def _from_embed(text):
    src = safe_player(_iframe_src(text))
    if not src:
        raise MusicError("That embed code isn't a Bandcamp, SoundCloud or Mixcloud player.")
    host, words = urllib.parse.urlsplit(src).hostname, _link_text(text)
    if host == "bandcamp.com":
        m = re.search(r"/(album|track)=(\d+)", src)
        if not m:
            raise MusicError("That Bandcamp embed code has no album or track in it.")
        title, artist = (words[0] if words else ""), ""
        mm = re.match(r"^(.*) by (.*)$", title)
        if mm:
            title, artist = mm.group(1), mm.group(2)
        href = re.search(r'<a[^>]+href=["\'](https://[a-z0-9-]+\.bandcamp\.com/(?:album|track)/[^"\']+)', text, re.I)
        return {"source": "bandcamp", "kind": m.group(1), "url": href.group(1) if href else "", "player": bandcamp_player(m.group(1), m.group(2)),
                "title": _clip(title) or "Bandcamp " + m.group(1), "artist": _clip(artist), "image": None}
    if host == "w.soundcloud.com":
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(src).query).get("url")
        target = q[0] if q else ""
        if urllib.parse.urlsplit(target).hostname not in ("api.soundcloud.com", "soundcloud.com"):
            raise MusicError("That SoundCloud embed code has no track in it.")
        links = re.findall(r'<a[^>]+href=["\'](https://soundcloud\.com/[^"\']+)', text, re.I)
        return {"source": "soundcloud", "kind": "set" if "/playlists/" in target else "track", "url": links[-1] if links else "",
                "player": soundcloud_player(target), "title": _clip(words[-1]) if words else "SoundCloud",
                "artist": _clip(words[0]) if len(words) > 1 else "", "image": None}
    feed = (urllib.parse.parse_qs(urllib.parse.urlsplit(src).query).get("feed") or [""])[0]
    path = [p for p in feed.split("/") if p]
    if not path:
        raise MusicError("That Mixcloud embed code has no show in it.")
    item = _mixcloud("https://www.mixcloud.com/" + "/".join(path) + "/")
    return item


# ---------- the saved music
def _bump(conn):
    v = int((conn.execute("SELECT value FROM app_settings WHERE key = 'music_v'").fetchone() or [0])[0] or 0) + 1
    conn.execute("INSERT INTO app_settings (key, value) VALUES ('music_v', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(v),))
    return v


def version():
    return int(farm_db.get_setting("music_v", "0") or 0)


def _item(r):
    d = dict(r)
    d["label"] = SOURCES[d["source"]]
    d["height"] = HEIGHT["soundcloud-set" if d["source"] == "soundcloud" and d["kind"] in ("set", "profile") else d["source"]]
    d["src"], d["src_play"] = play_src(d), play_src(d, autoplay=True)
    d["src_mini"], d["height_mini"] = play_src(d, autoplay=True, mini=True), MINI[d["source"]]
    return d


def add(link, user_id):
    """Looks a link up and keeps it: (the item, whether it was new)."""
    found = read_link(link)
    player = safe_player(found["player"])
    if not player:
        raise MusicError("That player isn't one Nevet can show.")
    conn = farm_db.get_conn()
    try:
        old = conn.execute("SELECT * FROM music_items WHERE player = ?", (player,)).fetchone()
        if old:
            return _item(old), False
        cur = conn.execute("INSERT INTO music_items (source, kind, url, player, title, artist, image, added_by, added_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (found["source"], found["kind"], found["url"], player, found["title"], found["artist"], found["image"],
                            user_id, datetime.now().isoformat(timespec="seconds")))
        _bump(conn)
        conn.commit()
        return _item(conn.execute("SELECT * FROM music_items WHERE id = ?", (cur.lastrowid,)).fetchone()), True
    finally:
        conn.close()


def items():
    conn = farm_db.get_conn()
    try:
        rows = conn.execute("SELECT m.*, g.name AS by FROM music_items m LEFT JOIN growers g ON g.id = m.added_by "
                            "ORDER BY m.id DESC LIMIT 500").fetchall()
    finally:
        conn.close()
    return [_item(r) for r in rows]


def remove(item_id, user_id, is_admin):
    conn = farm_db.get_conn()
    try:
        r = conn.execute("SELECT * FROM music_items WHERE id = ?", (item_id,)).fetchone()
        if not r:
            raise MusicError("That isn't in the list any more.")
        if r["added_by"] != user_id and not is_admin:
            raise MusicError("Only whoever added it (or an admin) can take it out.")
        conn.execute("DELETE FROM music_queue WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM music_items WHERE id = ?", (item_id,))
        _promote(conn)
        _bump(conn)
        conn.commit()
    finally:
        conn.close()


# ---------- the party queue: one item is playing, the rest wait in order
def _promote(conn):
    """Nothing playing and someone waiting: the first in line plays."""
    if conn.execute("SELECT 1 FROM music_queue WHERE state = 'playing'").fetchone():
        return
    nxt = conn.execute("SELECT id FROM music_queue WHERE state = 'waiting' ORDER BY id LIMIT 1").fetchone()
    if nxt:
        conn.execute("UPDATE music_queue SET state = 'playing', started_at = ? WHERE id = ?",
                     (datetime.now().isoformat(timespec="seconds"), nxt["id"]))


def enqueue(item_id, user_id):
    conn = farm_db.get_conn()
    try:
        if not conn.execute("SELECT 1 FROM music_items WHERE id = ?", (item_id,)).fetchone():
            raise MusicError("That isn't in the list any more.")
        if conn.execute("SELECT COUNT(*) FROM music_queue WHERE state = 'waiting'").fetchone()[0] >= QUEUE_MAX:
            raise MusicError(f"The party queue is full ({QUEUE_MAX}).")
        conn.execute("INSERT INTO music_queue (item_id, added_by, added_at, state) VALUES (?, ?, ?, 'waiting')",
                     (item_id, user_id, datetime.now().isoformat(timespec="seconds")))
        _promote(conn)
        _bump(conn)
        conn.commit()
    finally:
        conn.close()


def unqueue(queue_id, user_id, is_admin):
    conn = farm_db.get_conn()
    try:
        r = conn.execute("SELECT * FROM music_queue WHERE id = ? AND state = 'waiting'", (queue_id,)).fetchone()
        if not r:
            raise MusicError("That isn't waiting any more.")
        if r["added_by"] != user_id and not is_admin:
            raise MusicError("Only whoever queued it (or an admin) can take it off.")
        conn.execute("DELETE FROM music_queue WHERE id = ?", (queue_id,))
        _bump(conn)
        conn.commit()
    finally:
        conn.close()


def next_up(playing_id=None):
    """What's playing is done; the next in line plays. With playing_id (the speaker's "it ended"), only if that's
    still what's playing, so a second speaker or a late message never skips twice."""
    conn = farm_db.get_conn()
    try:
        cur = conn.execute("SELECT id FROM music_queue WHERE state = 'playing'").fetchone()
        if playing_id is not None and (not cur or cur["id"] != playing_id):
            return False
        if cur:
            conn.execute("UPDATE music_queue SET state = 'done', ended_at = ? WHERE id = ?",
                         (datetime.now().isoformat(timespec="seconds"), cur["id"]))
        _promote(conn)
        _bump(conn)
        conn.commit()
        return True
    finally:
        conn.close()


def clear():
    conn = farm_db.get_conn()
    try:
        conn.execute("UPDATE music_queue SET state = 'done', ended_at = ? WHERE state IN ('waiting', 'playing')",
                     (datetime.now().isoformat(timespec="seconds"),))
        _bump(conn)
        conn.commit()
    finally:
        conn.close()


def party():
    """{"now": the playing item (with its queue id), "next": the waiting ones in order}."""
    conn = farm_db.get_conn()
    try:
        rows = conn.execute("SELECT q.id AS qid, q.state, q.added_by AS queued_by, g.name AS queued_by_name, m.* "
                            "FROM music_queue q JOIN music_items m ON m.id = q.item_id LEFT JOIN growers g ON g.id = q.added_by "
                            "WHERE q.state IN ('playing', 'waiting') ORDER BY q.state = 'playing' DESC, q.id").fetchall()
    finally:
        conn.close()
    out = [_item(r) for r in rows]
    now = out[0] if out and out[0]["state"] == "playing" else None
    return {"now": now, "next": [r for r in out if r["state"] == "waiting"]}
