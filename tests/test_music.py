"""Nevet Music (music.py): reading Bandcamp, SoundCloud and Mixcloud links and embed codes, only ever their own
players, the station fetching only from them, the shared list and the party queue."""
import json

import pytest

import farm_db
import music
from conftest import SEED, _client

H = {"X-CSRF-Token": "test-token"}

SC_OEMBED = {"version": 1.0, "type": "rich", "provider_name": "SoundCloud", "title": "Garden Groove by DJ Tomato",
             "author_name": "DJ Tomato", "thumbnail_url": "https://i1.sndcdn.com/artworks-000-t500x500.jpg",
             "html": '<iframe width="100%" height="400" scrolling="no" frameborder="no" src="https://w.soundcloud.com/player/'
                     '?visual=true&url=https%3A%2F%2Fapi.soundcloud.com%2Ftracks%2F123456&show_artwork=true"></iframe>'}
MC_OEMBED = {"type": "rich", "title": "Sunday Compost Session", "author_name": "Worm FM",
             "image": "https://thumbnailer.mixcloud.com/unsafe/300x300/x.jpg",
             "html": '<iframe width="100%" height="120" src="https://player-widget.mixcloud.com/widget/iframe/?hide_cover=1&amp;'
                     'feed=%2Fwormfm%2Fsunday-compost-session%2F" frameborder="0"></iframe>'}
BC_PAGE = """<!DOCTYPE html><html><head><title>Seeds | The Sprouts</title>
<meta property="og:title" content="Seeds, by The Sprouts">
<meta property="og:image" content="https://f4.bcbits.com/img/a123_5.jpg">
<meta property="og:site_name" content="The Sprouts">
<meta property="og:video" content="https://bandcamp.com/EmbeddedPlayer/v=2/album=3656183138/size=large/tracklist=false/artwork=small/">
<meta name="bc-page-properties" content="{&quot;item_type&quot;:&quot;a&quot;,&quot;item_id&quot;:3656183138,&quot;tralbum_page_version&quot;:0}">
</head><body>...</body></html>"""

SC_LINK = "https://soundcloud.com/djtomato/garden-groove"
MC_LINK = "https://www.mixcloud.com/wormfm/sunday-compost-session/"
BC_LINK = "https://thesprouts.bandcamp.com/album/seeds?from=search"


def fake_fetch(url):
    if url.startswith("https://soundcloud.com/oembed"):
        return url, json.dumps(SC_OEMBED)
    if url.startswith("https://app.mixcloud.com/oembed/"):
        return url, json.dumps(MC_OEMBED)
    if url == "https://thesprouts.bandcamp.com/album/seeds":
        return url, BC_PAGE
    raise music.MusicError("not in the test's internet: " + url)


def offline(url):
    raise music.MusicError("The station couldn't reach the music service: is it online?")


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(music, "fetch", fake_fetch)


def test_links_from_each_service(web):
    sc = music.read_link("Listen to this! " + SC_LINK + "?si=abc")
    assert sc == {"source": "soundcloud", "kind": "track", "url": SC_LINK + "?si=abc", "title": "Garden Groove", "artist": "DJ Tomato",
                  "player": "https://w.soundcloud.com/player/?url=https%3A%2F%2Fapi.soundcloud.com%2Ftracks%2F123456",
                  "image": "https://i1.sndcdn.com/artworks-000-t500x500.jpg"}
    mc = music.read_link(MC_LINK)
    assert (mc["source"], mc["kind"], mc["title"], mc["artist"]) == ("mixcloud", "show", "Sunday Compost Session", "Worm FM")
    assert mc["player"] == "https://player-widget.mixcloud.com/widget/iframe/?hide_cover=1&feed=%2Fwormfm%2Fsunday-compost-session%2F"
    bc = music.read_link(BC_LINK)
    assert (bc["source"], bc["kind"], bc["title"], bc["artist"], bc["url"]) == ("bandcamp", "album", "Seeds", "The Sprouts", "https://thesprouts.bandcamp.com/album/seeds")
    assert bc["player"].startswith("https://bandcamp.com/EmbeddedPlayer/album=3656183138/size=large/")
    assert music.read_link("m.soundcloud.com/djtomato/garden-groove")["title"] == "Garden Groove"     # (no https://, the mobile site)


def test_without_the_internet_soundcloud_and_mixcloud_still_play_bandcamp_asks_for_the_embed(monkeypatch):
    monkeypatch.setattr(music, "fetch", offline)
    sc = music.read_link(SC_LINK)
    assert sc["player"] == music.soundcloud_player(SC_LINK) and sc["title"] == "Garden groove" and sc["artist"] == "Djtomato"
    mc = music.read_link(MC_LINK)
    assert mc["player"] == "https://www.mixcloud.com/widget/iframe/?feed=%2Fwormfm%2Fsunday-compost-session%2F"
    with pytest.raises(music.MusicError, match="Embed code"):
        music.read_link(BC_LINK)


def test_embed_codes(monkeypatch):
    monkeypatch.setattr(music, "fetch", offline)
    bc = music.read_link('<iframe style="border: 0; width: 350px; height: 120px;" src="https://bandcamp.com/EmbeddedPlayer/track=987/size=large/'
                         'bgcol=ffffff/linkcol=0687f5/tracklist=false/artwork=small/transparent=true/" seamless>'
                         '<a href="https://thesprouts.bandcamp.com/track/carrot">Carrot by The Sprouts</a></iframe>')
    assert (bc["kind"], bc["title"], bc["artist"], bc["url"]) == ("track", "Carrot", "The Sprouts", "https://thesprouts.bandcamp.com/track/carrot")
    assert bc["player"] == music.bandcamp_player("track", 987)
    sc = music.read_link('<iframe width="100%" height="166" scrolling="no" frameborder="no" allow="autoplay" '
                         'src="https://w.soundcloud.com/player/?url=https%3A//api.soundcloud.com/tracks/293&color=%23ff5500"></iframe>'
                         '<div><a href="https://soundcloud.com/djtomato" title="DJ Tomato">DJ Tomato</a> · '
                         '<a href="https://soundcloud.com/djtomato/beans" title="Beans">Beans</a></div>')
    assert (sc["title"], sc["artist"], sc["url"]) == ("Beans", "DJ Tomato", "https://soundcloud.com/djtomato/beans")
    assert sc["player"] == "https://w.soundcloud.com/player/?url=https%3A%2F%2Fapi.soundcloud.com%2Ftracks%2F293"
    mc = music.read_link('<iframe width="100%" height="120" src="https://www.mixcloud.com/widget/iframe/?hide_cover=1&feed=%2Fwormfm%2Fmix-two%2F"></iframe>')
    assert mc["title"] == "Mix two" and mc["artist"] == "Wormfm"


@pytest.mark.parametrize("text, says", [
    ("", "Paste a link"),
    ("hello there", "isn't a link"),
    ("https://www.youtube.com/watch?v=x", "somewhere else"),
    ("javascript:alert(1)", "isn't a link"),
    ("https://thesprouts.bandcamp.com/", "album or track"),
    ("https://thesprouts.bandcamp.com/music", "album or track"),
    ("https://www.mixcloud.com/live/wormfm/", "live streams"),
    ("https://soundcloud.com/discover", "track, set"),
    ('<iframe src="https://evil.example/EmbeddedPlayer/album=1/"></iframe>', "isn't a Bandcamp"),
    ('<iframe src="https://bandcamp.com/download?x=1"></iframe>', "isn't a Bandcamp"),
    ('<iframe src="https://w.soundcloud.com/player/?url=https%3A//evil.example/x"></iframe>', "no track"),
    ('<iframe src="javascript:alert(1)"></iframe>', "isn't a Bandcamp"),
])
def test_what_isnt_music(web, text, says):
    with pytest.raises(music.MusicError, match=says):
        music.read_link(text)


def test_only_their_players_and_only_their_hosts():
    assert music.safe_player("https://bandcamp.com/EmbeddedPlayer/album=1/")
    assert music.safe_player("https://w.soundcloud.com/player/?url=x")
    for bad in ("http://bandcamp.com/EmbeddedPlayer/album=1/", "https://bandcamp.com.evil.example/EmbeddedPlayer/",
                "https://user@bandcamp.com/EmbeddedPlayer/", "https://bandcamp.com:8443/EmbeddedPlayer/",
                'https://w.soundcloud.com/player/?url=x" onload="alert(1)', "https://w.soundcloud.com/other/", "", None):
        assert music.safe_player(bad) is None, bad
    for url in ("http://soundcloud.com/oembed", "https://evil.example/", "https://169.254.169.254/latest/", "https://localhost/",
                "https://bandcamp.com.evil.example/", "file:///etc/passwd"):
        with pytest.raises(music.MusicError):
            music.fetch(url)
    handler = music._SameServices()
    with pytest.raises(music.MusicError):
        handler.redirect_request(None, None, 302, "Found", {}, "https://127.0.0.1/admin")
    assert music._allowed_host("the-sprouts.bandcamp.com") and not music._allowed_host("a.b.bandcamp.com.evil")


def test_the_list_and_the_party_queue(app, member, admin, web):
    dana, noa = SEED["ids"]["Dana"], SEED["ids"]["Noa"]
    other = _client(app, noa)
    j = member.post("/api/music", json={"action": "add", "link": SC_LINK, "queue": True}, headers=H).get_json()
    assert j["note"] == "Added “Garden Groove”."
    sc = j["items"][0]
    assert sc["by"] == "Dana" and sc["height"] == 166 and "auto_play=true" in sc["src_play"] and "auto_play=false" in sc["src"]
    assert j["party"]["now"]["title"] == "Garden Groove" and j["party"]["next"] == []          # nothing was on: it plays
    again = member.post("/api/music", json={"action": "add", "link": SC_LINK + "?utm=1"}, headers=H).get_json()
    assert again["note"] == "“Garden Groove” is already here." and len(again["items"]) == 1
    mc = other.post("/api/music", json={"action": "add", "link": MC_LINK}, headers=H).get_json()["items"][0]
    bc = other.post("/api/music", json={"action": "add", "link": BC_LINK}, headers=H).get_json()["items"][0]
    assert "autoplay=1" in mc["src_play"] and bc["src"] == bc["src_play"] and bc["height"] == 120
    other.post("/api/music", json={"action": "queue", "id": mc["id"]}, headers=H)
    p = other.post("/api/music", json={"action": "queue", "id": bc["id"]}, headers=H, query_string={"part": "party"}).get_json()
    assert "items" not in p and [q["title"] for q in p["party"]["next"]] == ["Sunday Compost Session", "Seeds"]
    now_q = p["party"]["now"]["qid"]
    # Dana can't take Noa's off the queue or out of the list; Noa and admins can
    assert member.post("/api/music", json={"action": "unqueue", "qid": p["party"]["next"][1]["qid"]}, headers=H).status_code == 400
    assert member.post("/api/music", json={"action": "remove", "id": bc["id"]}, headers=H).status_code == 400
    # a speaker's late "it ended" for something already over changes nothing
    v = music.version()
    member.post("/api/music", json={"action": "next", "qid": now_q + 999}, headers=H)
    assert music.party()["now"]["qid"] == now_q
    # it ended: the next plays
    p = member.post("/api/music", json={"action": "next", "qid": now_q}, headers=H).get_json()["party"]
    assert p["now"]["title"] == "Sunday Compost Session" and [q["title"] for q in p["next"]] == ["Seeds"]
    assert member.get("/api/music", query_string={"v": music.version()}).get_json() == {"v": music.version(), "same": True}
    assert music.version() > v
    # Noa takes hers out of the list: out of the queue too, and the next one plays
    p = other.post("/api/music", json={"action": "remove", "id": mc["id"]}, headers=H).get_json()["party"]
    assert p["now"]["title"] == "Seeds" and p["next"] == []
    assert member.post("/api/music", json={"action": "clear"}, headers=H).status_code == 403
    assert admin.post("/api/music", json={"action": "clear"}, headers=H).get_json()["party"] == {"now": None, "next": []}
    r = member.post("/api/music", json={"action": "add", "link": "https://example.com/song"}, headers=H)
    assert r.status_code == 400 and "Bandcamp, SoundCloud and Mixcloud" in r.get_json()["error"]
    assert member.post("/api/music", json={"action": "dance"}, headers=H).status_code == 400
    for page in ("/music", "/music/speaker"):
        assert member.get(page).status_code == 200
    html = member.get("/music").get_data(as_text=True)
    assert "Garden Groove" in html and "Be the speaker" not in html                 # (the list comes from the page's data)
    conn = farm_db.get_conn()
    conn.execute("DELETE FROM music_queue")
    conn.execute("DELETE FROM music_items")
    conn.commit()
    conn.close()
    assert dana


def test_music_is_for_members(app, guest):
    assert guest.get("/api/music").status_code in (401, 403)
    assert guest.post("/api/music", json={"action": "add", "link": SC_LINK}, headers=H).status_code in (401, 403)
    r = guest.get("/music")
    assert r.status_code in (302, 303) and "/login" in r.headers["Location"]


def test_a_purged_hero_leaves_their_music(app, web):
    gid = farm_db.create_hero("Temp DJ", "farmer", "{}", None)
    item, _ = music.add(SC_LINK, gid)
    music.enqueue(item["id"], gid)
    farm_db.delete_hero(gid, "Michael")
    farm_db.purge_hero(gid)
    assert music.items()[0]["added_by"] is None and music.party()["now"]["queued_by"] is None
    music.remove(item["id"], None, True)
