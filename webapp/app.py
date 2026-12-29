#!/usr/bin/env python3
"""Camera gallery + game stats web app for the Insta360 Pi camera project."""
import os
import re
import hmac
import json
import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from flask.sessions import SecureCookieSessionInterface
from flask import Flask, render_template, request, redirect, url_for, session, send_from_directory, jsonify, abort, g
from logging_config import setup_logging, LOGS_DIR
import about
import usage
import event_menu
import venue_plan
import fights
import sysinfo
import activity_views as av
import auth
import farm_db
import farm_levels
import bulk
import extras
import events
import garden_map
import payments
import places
import pos
import kiosk
import network
import tables
import chess
import synth
import music
import qr
import games
import tags
import netaccess
import relations
import heroes
import invites
import leaderboards
import viewers
import plants
import plots
import timeline
import today
import traffic
import digest
import durak
import cards

BASE_DIR = Path(os.environ.get("CAMERA_BASE_DIR", str(Path.home() / "camera_captures")))
PHOTO_DIR = BASE_DIR / "photos"
VIDEO_DIR = BASE_DIR / "videos"
DB_PATH = Path(os.environ.get("STATS_DB", str(Path.home() / "webapp" / "game_stats.db")))

app = Flask(__name__)
app.secret_key = auth.load_secret_key(farm_db.DB_PATH.parent)
app.config.update(
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),   # stay logged in for a month
)


class _SessionInterface(SecureCookieSessionInterface):
    """Session cookies get the Secure flag when the page came over https
    (e.g. through Tailscale Funnel), but still work over plain http at home."""
    def get_cookie_secure(self, app):
        return request.is_secure


app.session_interface = _SessionInterface()
app.wsgi_app = netaccess.LocalProxyFix(app.wsgi_app)      # real visitor addresses behind a tunnel on the Pi
logger = setup_logging(app)
av.register(app)
traffic_counter = traffic.TrafficCounter(farm_db.get_conn).install(app)

# Pages anyone can open without logging in. Visitors without an account can also look around a set of pages
# as viewers (viewers.ENDPOINTS: the brain, the farm, the story, leaderboards...), but can't change anything.
PUBLIC_ENDPOINTS = {"login", "register", "join", "invite_link", "event_join", "healthz", "static", "api_add_stats", "api_map_geojson", "api_tag_scan",
                    "cards_import", "api_site", "api_places_feed", "api_pay_webhook", "pay_test", "pay_done", "api_net_sync",
                    "manifest", "service_worker", "offline",
                    "event_menu_page", "api_event_menu"}               # (an event's menu, only if its organizer opened it to everyone)
# their own API key (or the Pi itself), a provider's signature, another Nevet's signature:
CSRF_EXEMPT = {"api_add_stats", "api_tag_scan", "api_pay_webhook", "api_net_sync"}
# A device turned into a self-service register (kiosk.py) is signed out and can only open these (and the static files):
KIOSK_ENDPOINTS = {"kiosk_page", "kiosk_exit", "api_kiosk", "api_kiosk_order", "api_kiosk_payment"}
KIOSK_ALSO = {"static", "healthz", "api_pay_webhook", "pay_test", "pay_done", "api_net_sync", "manifest", "service_worker", "offline"}

LOG_FILES = {
    "watchdog": LOGS_DIR / "watchdog.log",
    "capture": LOGS_DIR / "capture.log",
    "webapp": LOGS_DIR / "webapp.log",
    "update": LOGS_DIR / "update.log",
}


def tail_lines(path, n=150):
    if not path.exists():
        return []
    with path.open("r", errors="replace") as f:
        lines = f.readlines()
    return [line.rstrip("\n") for line in lines[-n:]]


def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stats_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            xp INTEGER,
            time_played INTEGER,
            compost REAL,
            credits INTEGER,
            plant_growth REAL,
            extra TEXT
        )
    """)
    return conn


def safe_next(target):
    """Only follow ?next= to pages on this site (no open redirects)."""
    if not target:
        return None
    parts = urlparse(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def log_in(row):
    session.clear()
    session.permanent = True
    session["user_id"] = row["id"]
    session["show_today"] = 1                 # the dashboard greets them with today's farm
    farm_db.touch_login(row["id"])


@app.before_request
def load_user_and_guard():
    network.start()                                        # (swapping with linked Nevets, in the background; once)
    g.user = None
    uid = session.get("user_id")
    if uid:
        row = farm_db.get_grower(uid)
        if row and row["password_hash"] and not row["deleted_at"]:
            g.user = {"id": row["id"], "name": row["name"], "is_admin": bool(row["is_admin"])}
        else:
            session.clear()                       # account deleted or password cleared
    g.viewer = False
    g.kiosk = _kiosk_session() if g.user is None and session.get("kiosk") else None
    if g.kiosk and request.endpoint not in KIOSK_ENDPOINTS | KIOSK_ALSO:
        if request.path.startswith("/api/"):                       # a self-service register reaches nothing else
            return jsonify({"error": "This device is a self-service register."}), 403
        return redirect(url_for("kiosk_page", fid=g.kiosk["fid"]))
    if g.user is None and request.endpoint not in PUBLIC_ENDPOINTS and not (g.kiosk and request.endpoint in KIOSK_ENDPOINTS):
        looking = viewers.allowed(request.remote_addr)
        if looking and request.method in ("GET", "HEAD") and viewers.viewable(request.endpoint):
            g.user, g.viewer = dict(viewers.GUEST), True          # a viewer: can look, can't change anything
            return None
        if looking and request.method == "POST" and request.endpoint == "api_time":
            g.user, g.viewer = dict(viewers.GUEST), True          # (a guest's time on the pages they can see: counted, nameless)
            return None
        if looking and request.method not in ("GET", "HEAD"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Viewers can look around but not change things. Join Nevet to take part."}), 403
            return redirect(url_for("login", why="join"))
        if request.path.startswith("/api/"):
            return jsonify({"error": "login required"}), 401
        return redirect(url_for("login", next=request.full_path if request.query_string else request.path,
                                why="members" if looking else None))
    if request.method == "POST" and request.endpoint not in CSRF_EXEMPT:
        # forms send the token as a field, the map page's JSON calls as a header
        if not auth.csrf_ok(session, request.form.get("_csrf") or request.headers.get("X-CSRF-Token")):
            logger.warning("Rejected form without valid token: %s from %s", request.path, request.remote_addr)
            if request.path.startswith("/api/"):
                return jsonify({"error": "This page was open too long. Refresh it and try again."}), 400
            return render_template("message.html", title="Form expired",
                                   message="That form was open too long or came from somewhere else. "
                                           "Go back, refresh the page and try again."), 400


def _kiosk_session():
    """The self-service register this signed-out device is, checked on every request: the place must still be there, and
    the crew member who started it must still be able to run its register. Otherwise the device stops being a kiosk."""
    k = session.get("kiosk") or {}
    try:
        fid, by = int(k["fid"]), int(k["by"])
    except (KeyError, TypeError, ValueError):
        session.clear()
        return None
    row = farm_db.get_grower(by)
    starter = {"id": by, "name": row["name"], "is_admin": bool(row["is_admin"])} if row and row["password_hash"] and not row["deleted_at"] else None
    if not starter or not places.feature(fid) or not places.can_run(fid, starter):
        session.clear()
        return None
    return {"fid": fid, "by": by, "by_name": starter["name"]}


@app.context_processor
def inject_user():
    u, viewer = g.get("user"), bool(g.get("viewer"))
    # time on Nevet (usage.py): which part of Nevet this page is, for nevet-time.js (signed in or a guest; not a kiosk)
    place = usage.place_of(request.endpoint) if u and not g.get("kiosk") and request.method == "GET" else None
    hero = (request.view_args or {}).get("grower_id") if request.endpoint in ("grower_page", "hero_card") else None
    return {"current_user": None if viewer else u, "viewer": viewer, "csrf_token": lambda: auth.csrf_token(session),
            "pending_connections": farm_db.pending_for(u["id"]) if u and not viewer else 0,
            "time_place": place, "time_hero": hero}


app.jinja_env.globals["is_viewer"] = lambda: bool(g.get("viewer"))      # (for macros imported without the page's context)


def human_size(num_bytes):
    num_bytes = float(num_bytes)
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.1f}{unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f}TB"


def recent_photos(n=9):
    """Just the last N photos for a compact dashboard preview — the full,
    unbounded listing lives on the /gallery page, not here."""
    if not PHOTO_DIR.exists():
        return []
    files = [f for f in PHOTO_DIR.rglob("*") if f.suffix.lower() in (".jpg", ".jpeg")]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [
        {"name": f.name, "path": f"photos/{f.relative_to(PHOTO_DIR)}"}
        for f in files[:n]
    ]


def scan_assets():
    """Build a date-grouped listing of photos and videos with basic stats."""
    days = {}
    total_photos = total_videos = total_bytes = 0

    for kind, root in (("photo", PHOTO_DIR), ("video", VIDEO_DIR)):
        if not root.exists():
            continue
        for day_dir in sorted(root.iterdir(), reverse=True):
            if not day_dir.is_dir():
                continue
            for f in sorted(day_dir.iterdir(), reverse=True):
                if f.suffix.lower() not in (".jpg", ".jpeg", ".mp4"):
                    continue
                size = f.stat().st_size
                total_bytes += size
                if kind == "photo":
                    total_photos += 1
                else:
                    total_videos += 1
                days.setdefault(day_dir.name, {"photos": [], "videos": []})
                days[day_dir.name][f"{kind}s"].append({
                    "name": f.name,
                    "path": f"{kind}s/{day_dir.name}/{f.name}",
                    "size": human_size(size),
                })

    return {
        "days": days,
        "total_photos": total_photos,
        "total_videos": total_videos,
        "total_size": human_size(total_bytes),
    }


@app.route("/")
def hub():
    banner = session.pop("banner", None)      # set once by _after_logging, shown once
    if banner:
        banner["label"] = av.action_meta(banner.get("action"))["label"]
    report = today.report(g.user["id"])
    # the "Today at the farm" pop-up: after logging in, and on the first visit of each day,
    # when there is something to tell (actions logged today or things to do); never for viewers
    day = report["date"].isoformat()
    greet = not g.viewer and bool(session.pop("show_today", None) or session.get("today_seen") != day)
    if not g.viewer:
        session["today_seen"] = day
    return render_template(
        "console.html", today=report, greet=greet and not banner and bool(report["groups"] or report["todos"]),
        summary=farm_db.dashboard_summary(),
        recent=recent_photos(3) if not g.viewer or viewers.photos() else [],
        everyone=av.activity_bundle(None),
        mine=None if g.viewer else av.activity_bundle(g.user["id"]),
        viewer_photos=viewers.photos(),
        players=farm_db.player_activity(),
        banner=banner,
        about=about.info(),
        events_now=events.happening(),
        events_next=events.upcoming(days=60),
        events_soon=_events_for_dashboard(g.user["id"]), announce=_announce(),
        board=leaderboards.dashboard(g.user["id"]), catalog=heroes.catalog(),
    )


def _announce():
    """The events announced on the dashboard (the bar above the brain) and on the farm (the golden unicorn): what's
    on now and the next events (60 days), how many are going and how many jobs still need hands."""
    out = []
    for ev in events.soon(limit=8, days=60):
        need = sum(t["open"] for t in events.tasks(ev["id"]) if not t["done"])
        out.append({"id": ev["id"], "title": ev["title"], "emoji": ev["kind_info"]["emoji"], "when": f"{ev['start']:%a %-d %b · %H:%M}",
                    "days": ev["days_to"], "now": ev["phase"] == "now", "place": ev.get("place") or "",
                    "going": ev["expected"], "need": need,
                    "url": url_for("event_join", event_id=ev["id"], v=1) if g.viewer else url_for("event_page", event_id=ev["id"])})
    return out


def _events_for_dashboard(me):
    """The next few events for the dashboard's "Coming up" strip: your answer and a QR code to invite people."""
    out = []
    for ev in events.soon(limit=4):
        mine = events.rsvp_of(ev["id"], me)
        ev["mine"] = mine["answer"] if mine else None
        ev["link"] = _event_link(ev)
        ev["qr"] = _event_qr(ev, scale=6)
        out.append(ev)
    return out


@app.route("/time")
def time_page():
    """The farm's story as a vine through time (static/js/time3d.js)."""
    view = "tree" if request.args.get("view") == "tree" else "vine"
    try:
        focus = int(request.args.get("hero") or 0) or None
    except ValueError:
        focus = None
    return render_template("time.html", story=timeline.story(public=g.viewer), view=view, focus=focus, me=g.user["id"])


@app.route("/gallery")
def gallery():
    return render_template("index.html", assets=scan_assets())


# ---------------------------------------------------------------------
# Heroes (growers). Creating and customizing a hero needs no password:
# just pick a username, like joining a game. Farm records (assets,
# logs) still need the admin login.
# ---------------------------------------------------------------------

def hero_view(row, counts=None):
    counts = counts or {k: row[k] for k in ("asset_count", "log_count", "harvest_count", "xp") if k in row.keys()}
    hero_class, appearance = heroes.hero_for_row(row)
    cls = heroes.class_by_id(hero_class)
    return {
        "id": row["id"],
        "name": row["name"],
        "joined_at": row["joined_at"],
        "class": cls,
        "appearance": appearance,
        "counts": counts,
        "progress": heroes.progress(**counts),
        "has_account": bool(row["password_hash"]) if "password_hash" in row.keys() else False,
    }


def can_edit_hero(grower_id):
    return bool(g.user and (g.user["id"] == grower_id or g.user["is_admin"]))


@app.route("/growers")
def growers_page():
    roster = [hero_view(r) for r in farm_db.list_growers()]
    in_bin = len(farm_db.deleted_heroes()) if g.user["is_admin"] else 0
    return render_template("growers.html", heroes=roster, catalog=heroes.catalog(),
                           deleted=request.args.get("deleted"), in_bin=in_bin)


def render_hero_form(hero_id, name, hero_class, appearance, error=None, welcome=False):
    cat = heroes.catalog()
    return render_template(
        "hero_form.html", hero_id=hero_id, name=name, error=error, welcome=welcome,
        hero_class=heroes.normalize_class(hero_class), appearance=appearance, catalog=cat,
    )


@app.route("/growers/new")
def grower_new():
    # New heroes are created by signing up, so every hero has a password.
    return redirect(url_for("register"))


@app.route("/growers/<int:grower_id>/customize", methods=["GET", "POST"])
def grower_customize(grower_id):
    row = farm_db.get_grower(grower_id)
    if not row or row["deleted_at"]:
        abort(404)
    if not can_edit_hero(grower_id):
        return render_template("message.html", title="Not your hero",
                               message=f"Only {row['name']} (or an admin) can change this hero."), 403
    if request.method == "POST":
        name, error = heroes.validate_name(request.form.get("name"))
        hero_class = heroes.normalize_class(request.form.get("hero_class"))
        appearance = heroes.from_form(request.form, name, hero_class)
        if not error:
            try:
                farm_db.update_hero(grower_id, name, hero_class, json.dumps(appearance))
            except ValueError:
                error = f"The name “{name}” is already taken. Try another one."
            else:
                network.kick()                         # (a shared hero's new look goes out to the linked Nevets)
                return redirect(url_for("grower_page", grower_id=grower_id))
        return render_hero_form(grower_id, name, hero_class, appearance, error)
    hero_class, appearance = heroes.hero_for_row(row)
    return render_hero_form(grower_id, row["name"], hero_class, appearance,
                            welcome=request.args.get("welcome") == "1")


@app.route("/growers/<int:grower_id>/password", methods=["POST"])
def grower_reset_password(grower_id):
    """Admins can set a new password for any player who forgot theirs."""
    if not (g.user and g.user["is_admin"]):
        abort(403)
    row = farm_db.get_grower(grower_id)
    if not row:
        abort(404)
    password = request.form.get("password", "")
    error = auth.validate_password(password, request.form.get("confirm", ""))
    if error:
        return redirect(url_for("grower_page", grower_id=grower_id, pw_error=error))
    farm_db.set_password(grower_id, auth.hash_password(password))
    logger.info("Admin %s set a new password for %s", g.user["name"], row["name"])
    return redirect(url_for("grower_page", grower_id=grower_id, pw_set=1))


def gender_of(look_json):
    try:
        return json.loads(look_json or "{}").get("gender")
    except ValueError:
        return None


def connections_for(grower_id, viewer):
    """What a profile shows under "Family & connections". Confirmed ones
    show to everyone; waiting ones only to the two people (and admins)."""
    out = []
    for r in farm_db.relationships_of(grower_id):
        pending = r["status"] == "pending"
        parties = (r["a_id"], r["b_id"])
        if pending and not (viewer["is_admin"] or viewer["id"] in parties):
            continue
        d = relations.describe(r["kind"], r["other_name"], gender_of(r["other_look"]), r["i_am_a"], r["note"])
        requester = r["created_by"]
        d.update(id=r["id"], other_id=r["other_id"], pending=pending,
                 can_confirm=pending and viewer["id"] != requester and (viewer["is_admin"] or viewer["id"] in parties),
                 requested_by_other=pending and requester == r["other_id"])
        out.append(d)
    return out


@app.route("/growers/<int:grower_id>/relationships", methods=["POST"])
def relationship_add(grower_id):
    row = farm_db.get_grower(grower_id)
    if not row or row["deleted_at"]:
        abort(404)
    if not can_edit_hero(grower_id):
        abort(403)
    def back(**kw):
        return redirect(url_for("grower_page", grower_id=grower_id, **kw) + "#connections")
    try:
        other = int(request.form.get("other", ""))
    except ValueError:
        return back(rel_error="Pick who they are.")
    o = farm_db.get_grower(other)
    kind, other_is_a = relations.parse_choice(request.form.get("rel"))
    if not o or o["deleted_at"] or other == grower_id or not kind:
        return back(rel_error="Pick another hero and how you are connected.")
    a, b = (other, grower_id) if other_is_a else (grower_id, other)
    if not farm_db.add_relationship(a, b, kind, relations.clean_note(request.form.get("note")), g.user["id"], pending=True):
        return back(rel_error="That connection is already there.")
    return back(rel_sent=o["name"])


@app.route("/relationships/<int:rel_id>/confirm", methods=["POST"])
def relationship_confirm(rel_id):
    """The other person (or an admin, for a hero with no account yet) confirms a connection."""
    r = farm_db.get_relationship(rel_id)
    if not r:
        abort(404)
    me = g.user["id"]
    if me == r["created_by"] or not (g.user["is_admin"] or me in (r["a_id"], r["b_id"])):
        abort(403)       # you can't confirm your own request
    farm_db.confirm_relationship(rel_id)
    back = request.form.get("back")
    return redirect(url_for("grower_page", grower_id=int(back) if back and back.isdigit() else me) + "#connections")


@app.route("/relationships/<int:rel_id>/delete", methods=["POST"])
def relationship_delete(rel_id):
    r = farm_db.get_relationship(rel_id)
    if not r:
        abort(404)
    if not (g.user["is_admin"] or g.user["id"] in (r["a_id"], r["b_id"])):
        abort(403)
    farm_db.remove_relationship(rel_id)
    back = request.form.get("back")
    return redirect(url_for("grower_page", grower_id=int(back) if back and back.isdigit() else g.user["id"]) + "#connections")


# ---------------------------------------------------------------------
# Groups: households, families, community gardens, volunteer teams.
# ---------------------------------------------------------------------

def can_manage_group(group_id):
    return bool(g.user["is_admin"] or farm_db.group_role(group_id, g.user["id"]) == "coordinator")


@app.route("/groups", methods=["GET", "POST"])
def groups_page():
    error = None
    if request.method == "POST":
        name = " ".join((request.form.get("name") or "").split())[:60]
        kind = request.form.get("kind") if request.form.get("kind") in relations.GROUP_KIND else "household"
        if not name:
            error = "Give the group a name."
        else:
            gid = farm_db.add_group(name, kind, g.user["id"], relations.clean_note(request.form.get("note")))
            return redirect(url_for("group_page", group_id=gid))
    return render_template("groups.html", groups=farm_db.list_groups(), mine={r["id"] for r in farm_db.list_groups(g.user["id"])},
                           kinds=relations.GROUP_KINDS, kind_names=relations.GROUP_KIND, error=error)


@app.route("/groups/<int:group_id>")
def group_page(group_id):
    grp = farm_db.get_group(group_id)
    if not grp:
        abort(404)
    members = [dict(m, appearance=heroes.hero_for_row(m)[1]) for m in farm_db.group_members(group_id)]
    ids = {m["id"] for m in members}
    return render_template("group_detail.html", group=grp, members=members, kind_name=relations.GROUP_KIND.get(grp["kind"], "Group"),
                           can_manage=can_manage_group(group_id), my_role=farm_db.group_role(group_id, g.user["id"]),
                           roles=relations.GROUP_ROLES, role_names=relations.GROUP_ROLE,
                           others=[r for r in farm_db.list_growers() if r["id"] not in ids],
                           open_join=grp["kind"] in ("community", "volunteers"), error=request.args.get("error"))


@app.route("/groups/<int:group_id>/members", methods=["POST"])
def group_member_set(group_id):
    if not farm_db.get_group(group_id):
        abort(404)
    action = request.form.get("action", "add")
    role = request.form.get("role") if request.form.get("role") in relations.GROUP_ROLE else "member"
    me = g.user["id"]
    if action == "join":                       # open groups: community gardens, volunteer teams
        if farm_db.get_group(group_id)["kind"] not in ("community", "volunteers"):
            abort(403)
        if not farm_db.group_role(group_id, me):
            farm_db.set_group_member(group_id, me, "member")
    elif action == "leave":
        farm_db.remove_group_member(group_id, me)
        return redirect(url_for("groups_page"))
    else:
        if not can_manage_group(group_id):
            abort(403)
        try:
            who = int(request.form.get("grower", ""))
        except ValueError:
            abort(400)
        target = farm_db.get_grower(who)
        if not target or target["deleted_at"]:
            abort(404)
        if action == "remove":
            if farm_db.group_role(group_id, who) == "coordinator":
                coords = [m for m in farm_db.group_members(group_id) if m["role"] == "coordinator"]
                if len(coords) <= 1:
                    return redirect(url_for("group_page", group_id=group_id, error="A group needs a coordinator."))
            farm_db.remove_group_member(group_id, who)
        else:
            farm_db.set_group_member(group_id, who, role)
    return redirect(url_for("group_page", group_id=group_id))


@app.route("/groups/<int:group_id>/delete", methods=["POST"])
def group_delete(group_id):
    if not farm_db.get_group(group_id):
        abort(404)
    if not can_manage_group(group_id):
        abort(403)
    farm_db.delete_group(group_id)
    return redirect(url_for("groups_page"))


@app.route("/growers/<int:grower_id>")
def grower_page(grower_id):
    grower = farm_db.get_grower(grower_id)
    if not grower:
        abort(404)
    if grower["deleted_at"]:
        if g.user["is_admin"]:
            return redirect(url_for("recycle_bin"))
        abort(404)
    hero = hero_view(grower, farm_db.grower_counts(grower_id))
    bundle = av.activity_bundle(grower_id)
    pw = games.powers(grower_id)
    usage.look_visit(grower_id, None if g.viewer else g.user["id"])          # (someone came to see this hero)
    return render_template(
        "grower_detail.html", grower=grower, hero=hero, b=bundle, is_me=g.user["id"] == grower_id,
        my_time=usage.summary(7, grower_id)["me"] if not g.viewer and g.user["id"] == grower_id else None,
        catalog=heroes.catalog(), can_edit=can_edit_hero(grower_id),
        has_account=bool(grower["password_hash"]), created=request.args.get("created") == "1",
        pw_set=request.args.get("pw_set") == "1", pw_error=request.args.get("pw_error"),
        delete_error=request.args.get("delete_error"),
        connections=[] if g.viewer else connections_for(grower_id, g.user), rel_error=request.args.get("rel_error"), rel_sent=request.args.get("rel_sent"),
        rel_options=relations.form_options(), my_groups=farm_db.list_groups(grower_id),
        group_kind_names=relations.GROUP_KIND,
        rel_candidates=[r for r in farm_db.list_growers() if r["id"] != grower_id],
        powers=pw, powers_k=games.LEVEL_POWER, skills=games.SKILLS, game_stats=games.hero_stats(grower_id), glory=games.glory(games.hero_stats(grower_id)),
        matches=games.recent_matches(6, grower_id), styles=games.ARENA_STYLES,
        fight_record=fights.record(grower_id, None, fights.kinds_for(not g.viewer)), catches=usage.catches(grower_id),
        invites=invites.summary(grower_id), mine=_my_invite(grower_id) if g.user["id"] == grower_id and not g.viewer else None,
        passports=_passports(grower_id),
        inviter_candidates=[] if g.viewer else _inviter_candidates(grower_id),
    )


def _passports(grower_id):
    """Where else a hero is a hero: live from linked Nevets (members only), then from hero cards brought by hand."""
    live = [] if g.viewer else network.passports(grower_id)
    sites = {p["fingerprint"] for p in live}
    return live + [p for p in cards.passports(grower_id) if p["fingerprint"] not in sites]


def _inviter_candidates(grower_id):
    below = invites.descendants(grower_id)             # (not someone they invited: the tree can't go round in a circle)
    return [r for r in farm_db.list_growers() if r["id"] != grower_id and r["id"] not in below]


# ---------------------------------------------------------------------
# Deleting heroes: they go to a recycle bin first, where an admin can
# restore them or delete them for good.
# ---------------------------------------------------------------------

def admin_only():
    if not g.user["is_admin"]:
        abort(403)


@app.route("/growers/<int:grower_id>/delete", methods=["POST"])
def grower_delete(grower_id):
    row = farm_db.get_grower(grower_id)
    if not row or row["deleted_at"]:
        abort(404)
    is_me = g.user["id"] == grower_id
    if not (is_me or g.user["is_admin"]):
        abort(403)
    def back(error):
        return redirect(url_for("grower_page", grower_id=grower_id, delete_error=error))
    if is_me and not auth.check_password(row["password_hash"], request.form.get("password", "")):
        return back("That password isn't right.")
    if row["is_admin"] and row["password_hash"] and farm_db.admin_count() <= 1:
        return back("This is the only admin. Make another player admin first, so someone can still manage Nevet.")
    farm_db.delete_hero(grower_id, g.user["name"])
    logger.info("%s moved hero %s to the recycle bin", g.user["name"], row["name"])
    if is_me:
        session.clear()
        return render_template("message.html", title="Hero deleted",
                               message=f"{row['name']} is in the recycle bin. An admin can restore it "
                                       "with all its actions and plants."), 200
    return redirect(url_for("growers_page", deleted=row["name"]))


@app.route("/recycle-bin")
def recycle_bin():
    admin_only()
    rows = farm_db.deleted_heroes()
    binned = []
    for r in rows:
        h = hero_view(r)
        h.update(deleted_at=r["deleted_at"], deleted_by=r["deleted_by"])
        binned.append(h)
    return render_template("recycle_bin.html", heroes=binned, catalog=heroes.catalog(),
                           notice=request.args.get("notice"))


@app.route("/recycle-bin/<int:grower_id>/restore", methods=["POST"])
def recycle_restore(grower_id):
    admin_only()
    row = farm_db.get_grower(grower_id)
    if not row or not row["deleted_at"]:
        abort(404)
    farm_db.restore_hero(grower_id)
    logger.info("%s restored hero %s from the recycle bin", g.user["name"], row["name"])
    return redirect(url_for("recycle_bin", notice=f"{row['name']} is back."))


@app.route("/recycle-bin/<int:grower_id>/purge", methods=["POST"])
def recycle_purge(grower_id):
    admin_only()
    row = farm_db.get_grower(grower_id)
    if not row or not row["deleted_at"]:
        abort(404)
    farm_db.purge_hero(grower_id)
    logger.info("%s permanently deleted hero %s", g.user["name"], row["name"])
    return redirect(url_for("recycle_bin", notice=f"{row['name']} was deleted for good."))


@app.route("/recycle-bin/empty", methods=["POST"])
def recycle_empty():
    admin_only()
    rows = farm_db.deleted_heroes()
    for r in rows:
        farm_db.purge_hero(r["id"])
    logger.info("%s emptied the recycle bin (%d heroes)", g.user["name"], len(rows))
    return redirect(url_for("recycle_bin", notice=f"Recycle bin emptied ({len(rows)} deleted for good)."))


@app.route("/growers/<int:grower_id>/assets/new")
def asset_new(grower_id):
    return redirect(url_for("plant_new"))


def plant_view(a):
    """What the 3D plant models need to know about an asset."""
    return {"id": a["id"], "name": a["name"], "type": a["asset_type"], "stage": a["life_stage"] or "",
            "species": plants.species_for(a), "model_stage": plants.model_stage(a["life_stage"], a["asset_type"]),
            "url": url_for("asset_page", asset_id=a["id"])}


@app.route("/assets")
def assets_page():
    assets = [dict(a) for a in farm_db.list_assets()]
    garden = [plant_view(a) for a in assets]
    for a, v in zip(assets, garden):
        a["species"] = v["species"]
        a["model_stage"] = v["model_stage"]
    return render_template("assets.html", assets=assets, garden=garden,
                           plant_catalog=plants.subset({v["species"] for v in garden}))


@app.route("/assets/<int:asset_id>")
def asset_page(asset_id):
    asset = farm_db.get_asset(asset_id)
    if not asset:
        abort(404)
    view = plant_view(asset)
    fed = farm_db.weighed(asset_id, "feeding") if asset["asset_type"] == "worm_bin" else None
    picked = farm_db.weighed(asset_id, "harvest") if asset["asset_type"] != "worm_bin" else None
    return render_template("asset_detail.html", asset=asset, pinned=garden_map.asset_pinned(asset_id),
                           fed=fed, harvested=picked,
                           asset_tags=tags.list_tags("plant", asset_id),
                           history=farm_db.recent_activity(asset_id=asset_id, limit=100),
                           plant=view, species=plants.species(view["species"]), picked=plants.valid(asset["species"]),
                           detected=plants.detect(asset["name"], asset["variety"], asset["asset_type"]),
                           species_groups=plants.groups(), plant_catalog=plants.catalog(), stages=plants.STAGES,
                           notice=request.args.get("notice"))


@app.route("/assets/<int:asset_id>/species", methods=["POST"])
def asset_species(asset_id):
    """Pick which 3D model a plant is drawn with ('auto' = from its name)."""
    asset = farm_db.get_asset(asset_id)
    if not asset:
        abort(404)
    choice = request.form.get("species", "auto")
    if choice != "auto" and not plants.valid(choice):
        abort(400)
    farm_db.set_species(asset_id, None if choice == "auto" else choice)
    logger.info("%s set %s's 3D model to %s", g.user["name"], asset["name"], choice)
    return redirect(url_for("asset_page", asset_id=asset_id, notice="Model updated."))


@app.route("/assets/<int:asset_id>/logs/new")
def log_new(asset_id):
    return redirect(url_for("log_action", asset=asset_id))


def _after_logging(before, action, n, whole=False, plant=None):
    """Back to the dashboard with a one-time 'logged, +XP' banner."""
    after = heroes.progress(**farm_db.grower_counts(g.user["id"]))
    session["banner"] = {"action": action, "n": n, "whole": whole, "new_plant": plant,
                         "xp": after["xp"] - before["xp"],
                         "level": after["level"] if after["level"] > before["level"] else None}
    return redirect(url_for("hub") + "#activity")


@app.route("/log", methods=["GET", "POST"])
def log_action():
    """One screen: what did you do, on which plants, any details."""
    me = g.user["id"]
    error = None
    form = request.form if request.method == "POST" else {}
    if request.method == "POST":
        action = request.form.get("action", "")
        meta = farm_db.ACTION_BY_ID.get(action)
        wanted = [int(x) for x in request.form.getlist("asset") if x.isdigit()]
        targets = farm_db.assets_by_ids(wanted)
        whole = request.form.get("whole_garden") == "1"
        amount = request.form.get("amount", "").strip().replace(",", ".")
        unit = request.form.get("unit") if request.form.get("unit") in av.AMOUNT_UNITS else "g"
        if meta and meta.get("weigh") and unit not in ("g", "kg"):       # worm food is weighed (it earns XP per kg)
            unit = "g"
        stage = request.form.get("stage") if request.form.get("stage") in ("germination", "seedling", "growing", "mature") else None
        if action == "harvest" and request.form.get("final") == "1":
            stage = "harvested"
        if not meta or meta.get("new_plant") or meta.get("legacy"):
            error = "Pick what you did."
        elif not targets and not whole:
            error = "Pick at least one plant, or “Whole garden”."
        elif amount and not re.fullmatch(r"\d+(\.\d+)?", amount):
            error = "The amount should be a number, like 250 or 1.5."
        if not error:
            before = heroes.progress(**farm_db.grower_counts(me))
            notes = (request.form.get("notes") or "").strip()[:500] or None
            recipient = (request.form.get("recipient") or "").strip()[:80] or None if meta.get("recipient") else None
            for asset in targets:
                qty = None
                if amount and meta.get("amount"):
                    qty = [{"measure": "weight" if unit in ("g", "kg") else "count",
                            "value": float(amount), "units": unit, "label": asset["name"]}]
                farm_db.add_log(action, asset["id"], notes=notes, recipient=recipient, quantities=qty,
                                grower_id=me, new_stage=stage)
            if whole:
                qty = [{"measure": "weight" if unit in ("g", "kg") else "count", "value": float(amount),
                        "units": unit, "label": "garden"}] if amount and meta.get("amount") else None
                farm_db.add_log(action, None, notes=notes, recipient=recipient, quantities=qty, grower_id=me)
            logger.info("%s logged %s x%d%s", g.user["name"], action, len(targets), " + whole garden" if whole else "")
            return _after_logging(before, action, len(targets), whole)
    growing = farm_db.plants(None, current=True)
    mine = [p for p in growing if p["grower_id"] == me]
    others = [p for p in growing if p["grower_id"] != me]
    if request.method == "POST":
        selected = {int(x) for x in request.form.getlist("asset") if x.isdigit()}
    else:
        selected = {int(x) for x in request.args.getlist("asset") if x.isdigit()}   # a to-do link can pick several
    return render_template(
        "log_action.html", error=error, form=form,
        actions=[a for a in farm_db.ACTIONS if not a.get("legacy") and not a.get("new_plant")],
        selected_action=form.get("action") or request.args.get("action", ""),
        mine=mine, others=others, selected=selected, units=av.AMOUNT_UNITS, xp=heroes.xp_rules(),
    )


@app.route("/plants/new", methods=["GET", "POST"])
def plant_new():
    """Add a plant or worm bin you look after; logs the planting as your action."""
    error = None
    form = request.form if request.method == "POST" else {"how": request.args.get("how", "planting"), "asset_type": "plant"}
    if request.method == "POST":
        name = " ".join(request.form.get("name", "").split())[:40]
        variety = " ".join(request.form.get("variety", "").split())[:40] or None
        kind = request.form.get("asset_type") if request.form.get("asset_type") in farm_db.ASSET_TYPES else "plant"
        species = request.form.get("species")
        species = species if kind == "plant" and plants.valid(species) else None    # None: from the name
        how = request.form.get("how") if request.form.get("how") in ("seeding", "planting", "growing") else "planting"
        if not name:
            error = "Give it a name, like “Cherry tomato” or “Worm bin 2”."
        else:
            before = heroes.progress(**farm_db.grower_counts(g.user["id"]))
            if kind == "worm_bin":
                aid = farm_db.add_asset("worm_bin", name, g.user["id"], variety=variety)
                farm_db.add_log("setup", aid, notes=request.form.get("notes") or None, grower_id=g.user["id"])
                action = "setup"
            else:
                stage = {"seeding": "seed", "planting": "seedling", "growing": "growing"}[how]
                aid = farm_db.add_asset("plant", name, g.user["id"], variety=variety, life_stage=stage, species=species)
                action = "seeding" if how == "seeding" else "planting"
                farm_db.add_log(action, aid, notes=request.form.get("notes") or None,
                                grower_id=g.user["id"], new_stage=stage)
            logger.info("%s added %s %s", g.user["name"], kind, name)
            return _after_logging(before, action, 1, plant=name)
    return render_template("plant_new.html", error=error, form=form, species_groups=plants.groups(),
                           plant_catalog=plants.catalog())


def _map_beds():
    """Areas drawn on the garden map that plants can go in: [(id, label, row)]."""
    out = []
    for f in garden_map.list_features():
        if f["kind"] != "area":
            continue
        cat = garden_map.category("area", f["category"]) or {}
        label = f["name"] or cat.get("label", "Area")
        if f["name"] and cat.get("label"):
            label += f" ({cat['label'].lower()})"
        out.append((f["id"], label, f))
    return out


@app.route("/plants/bulk", methods=["GET", "POST"])
def plants_bulk():
    """Many plants at once from a typed list ("olive x 5"), checked in a preview first."""
    step = request.form.get("step") if request.method == "POST" else None
    beds = _map_beds()
    ctx = dict(species_groups=plants.groups(), beds=[(i, l) for i, l, _ in beds], max_total=bulk.MAX_TOTAL)
    text = request.form.get("text", "")
    how = request.form.get("how") if request.form.get("how") in ("seeding", "planting", "growing") else "planting"
    place = request.form.get("place", type=int)
    if step == "preview":
        rows, problems = bulk.parse(text)
        if not rows:
            return render_template("plants_bulk.html", error="Type at least one plant, like “olive x 5”.", text=text, how=how, place=place, **ctx)
        taken = bulk.existing_names()
        for r in rows:
            r["names"] = bulk.names_for(r["name"], r["count"], taken)
        return render_template("plants_bulk.html", rows=rows, problems=problems, text=text, how=how, place=place, **ctx)
    if step == "add":
        names, counts = request.form.getlist("name"), request.form.getlist("count")
        varieties, species = request.form.getlist("variety"), request.form.getlist("species")
        rows = []
        for i, raw in enumerate(names):
            name = bulk._clean_name(raw)
            try:
                count = max(0, min(bulk.MAX_PER_LINE, int(counts[i])))
            except (IndexError, ValueError):
                count = 0
            if name and count:
                sp = species[i] if i < len(species) and plants.valid(species[i]) else None
                var = " ".join((varieties[i] if i < len(varieties) else "").split())[:40] or None
                rows.append((name, count, var, sp))
        total = sum(r[1] for r in rows)
        if not rows:
            return render_template("plants_bulk.html", error="Nothing to add: every line has a count of 0.", text=text, how=how, place=place, **ctx)
        if total > bulk.MAX_TOTAL:
            return render_template("plants_bulk.html", error=f"That's {total} plants; add at most {bulk.MAX_TOTAL} at a time.", text=text, how=how, place=place, **ctx)
        me = g.user["id"]
        before = heroes.progress(**farm_db.grower_counts(me))
        stage = {"seeding": "seed", "planting": "seedling", "growing": "growing"}[how]
        action = "seeding" if how == "seeding" else "planting"
        notes = (request.form.get("notes") or "").strip()[:500] or None
        taken = bulk.existing_names()
        new_ids = []
        for name, count, var, sp in rows:
            for nm in bulk.names_for(name, count, taken):
                aid = farm_db.add_asset("plant", nm, me, variety=var, life_stage=stage, species=sp)
                farm_db.add_log(action, aid, notes=notes, grower_id=me, new_stage=stage)
                taken.add(nm.lower())
                new_ids.append(aid)
        bed = next((f for i, _, f in beds if i == place), None)
        if bed:                                        # pin them on the garden map, spread over the bed
            geom = json.loads(bed["geometry"])
            pins = [json.loads(f["geometry"])["coordinates"] for f in garden_map.list_features() if f["kind"] == "asset"]
            for aid, pt in zip(new_ids, bulk.spread_points(geom, len(new_ids), pins)):
                garden_map.create_feature({"kind": "asset", "asset_id": aid, "category": "plant",
                                           "geometry": {"type": "Point", "coordinates": pt}}, me)
        logger.info("%s added %d plants at once%s", g.user["name"], len(new_ids), f" in {bed['name'] or 'a bed'}" if bed else "")
        return _after_logging(before, action, len(new_ids), plant=f"{len(new_ids)} plants")
    return render_template("plants_bulk.html", text=text, how=how, place=place, **ctx)


@app.route("/activity")
def activity():
    """Full history with filters: who, what, which plant, when."""
    who = request.args.get("who", type=int)
    kind = request.args.get("type") if request.args.get("type") in farm_db.LOG_TYPES else None
    plant = request.args.get("plant", type=int)
    period = request.args.get("period") if request.args.get("period") in ("7", "30", "90") else "all"
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 60
    since = (datetime.now() - timedelta(days=int(period))).date().isoformat() if period != "all" else None
    rows = farm_db.recent_activity(who, kind, plant, since, limit=per_page + 1, offset=(page - 1) * per_page)
    has_more = len(rows) > per_page
    rows = rows[:per_page]
    conn = farm_db.get_conn()
    all_growers = conn.execute("SELECT id, name FROM growers WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE").fetchall()
    all_assets = conn.execute("SELECT id, name, asset_type FROM assets ORDER BY name COLLATE NOCASE").fetchall()
    used_types = [r[0] for r in conn.execute("SELECT DISTINCT log_type FROM logs")]
    conn.close()
    action_opts = [a for a in farm_db.ACTIONS if not a.get("legacy") or a["id"] in used_types]
    params = {k: v for k, v in {"who": who, "type": kind, "plant": plant,
                                 "period": None if period == "all" else period}.items() if v}
    return render_template(
        "activity.html", groups=av.group_by_day(rows), who=who, kind=kind, plant=plant, period=period,
        page=page, has_more=has_more, params=params, growers=all_growers, assets=all_assets,
        action_opts=action_opts, totals=farm_db.activity_totals(who) if not (kind or plant or since) else None,
    )


@app.route("/extras/<name>/")
@app.route("/extras/<name>/<path:filepath>")
def extra_file(name, filepath="index.html"):
    """Files of a companion repo (config/extra_repos.conf), e.g. the acid synth."""
    full = extras.path_for(name, filepath)
    if full is None:
        abort(404)
    if full.is_dir():
        full = full / "index.html"
    if not full.is_file():
        abort(404)
    resp = send_from_directory(full.parent, full.name)
    resp.headers["Cache-Control"] = "no-cache"          # updates show up on the next load
    return resp


@app.route("/media/<path:filepath>")
def media(filepath):
    full = (BASE_DIR / filepath).resolve()
    if not str(full).startswith(str(BASE_DIR.resolve()) + os.sep):
        abort(403)
    if not full.is_file():
        abort(404)
    return send_from_directory(full.parent, full.name)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(safe_next(request.args.get("next")) or url_for("hub"))
    error, name = None, ""
    if request.method == "POST":
        name = " ".join(request.form.get("name", "").split())
        key = request.remote_addr or "?"
        if auth.limiter.blocked(key):
            error = "Too many wrong tries. Wait a few minutes and try again."
        else:
            row = farm_db.find_grower_by_name(name) if name else None
            if row and auth.check_password(row["password_hash"], request.form.get("password", "")):
                auth.limiter.reset(key)
                log_in(row)
                logger.info("Login: %s from %s", row["name"], key)
                return redirect(safe_next(request.args.get("next")) or url_for("hub"))
            auth.limiter.fail(key)
            logger.warning("Failed login for %r from %s", name, key)
            if row and not row["password_hash"]:
                error = f"The hero “{row['name']}” has no password yet. Sign up with that name to claim it."
            else:
                error = "Wrong name or password."
    players, unclaimed = farm_db.list_players()
    return render_template(
        "login.html", error=error, name=name, open_signup=auth.open_signup(),
        why=request.args.get("why") if request.args.get("why") in ("members", "join") else None,
        look_around=viewers.allowed(request.remote_addr),
        no_accounts=not players, catalog=heroes.catalog(),
        players=[{"name": p["name"], "appearance": heroes.hero_for_row(p)[1]} for p in players],
        unclaimed=[u["name"] for u in unclaimed],
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    """Sign up = create a hero with a password. Signing up with the name of
    an existing hero that has no password yet claims that hero (and all its
    plants and logs). The very first account becomes the admin."""
    first_account = farm_db.account_count() == 0
    if not g.user and not auth.open_signup() and not first_account:
        return render_template("message.html", title="Sign-up is closed",
                               message="Ask a player who already has an account to add you."), 403
    error, name = None, (request.args.get("name") or "")[:20]
    # visitors from the internet (not home WiFi or your Tailscale devices) need an invite code: the farm's,
    # or any player's own code (which also says who invited them)
    need_code = not g.user and not first_account and netaccess.from_internet(request.remote_addr) and not auth.public_signup()
    link_code = session.get("invite_from") if not g.user else None          # came through someone's invite link (/i/<code>)
    inviter = invites.find_code(request.form.get("invite") or request.args.get("invite") or link_code or "") if not g.user else None
    if request.method == "POST":
        name, error = heroes.validate_name(request.form.get("name"))
        password = request.form.get("password", "")
        if need_code and not error:
            code = (request.form.get("invite") or "").strip().upper().replace(" ", "")
            want = farm_db.get_setting("invite_code") or ""
            personal = invites.find_code(code)
            if not (want and hmac.compare_digest(code, want)) and not personal:
                auth.limiter.fail(request.remote_addr or "?")
                error = "That invite code isn't right. Ask the player who invited you for their code or link."
            elif auth.limiter.blocked(request.remote_addr or "?"):
                error = "Too many wrong tries. Wait a few minutes and try again."
            else:
                inviter = personal or inviter
        if not error:
            error = auth.validate_password(password, request.form.get("confirm", ""))
        if not error:
            existing = farm_db.find_grower_by_name(name, include_deleted=True)
            if existing and existing["deleted_at"]:
                error = f"“{existing['name']}” is in the recycle bin. An admin can restore it, or pick another name."
            elif existing and existing["password_hash"]:
                error = f"The name “{existing['name']}” is already taken. Pick another one or log in."
            elif existing:
                farm_db.set_password(existing["id"], auth.hash_password(password))
                if first_account:
                    farm_db.set_admin(existing["id"], True)
                gid, claimed = existing["id"], True
            else:
                hero_class, look = heroes.default_appearance(name)
                carried = _session_card() if not g.user else None       # joining with a hero card from another site: their look comes too
                if carried:
                    hero_class, look = carried[1]["class"], heroes.normalize(carried[1]["appearance"], name, carried[1]["class"])
                gid = farm_db.create_hero(name, hero_class, json.dumps(look),
                                          password_hash=auth.hash_password(password), is_admin=first_account)
                claimed = False
                if carried:
                    cards.attach(gid, carried[0], carried[1], gid)
                    session.pop("card", None)
                    logger.info("%s joined with a hero card from %s (%s)", name, carried[1]["home"]["name"], carried[1]["home"]["fingerprint"])
        if not error:                                    # who invited them: the player adding them, an invite link or code, or "who invited you?"
            if g.user:
                inv_id, via = g.user["id"], "added"
            elif inviter:
                inv_id, via = inviter["id"], "link" if link_code and invites.clean_code(link_code) == inviter["invite_code"] else "code"
            else:
                pick = farm_db.find_grower_by_name((request.form.get("invited_by") or "").strip()) if request.form.get("invited_by") else None
                inv_id, via = (pick["id"], "set") if pick else (None, None)
            if inv_id and not (claimed and farm_db.get_grower(gid)["invited_by"]):
                invites.set_inviter(gid, inv_id, via, by=g.user["id"] if g.user else gid, place=netaccess.where(request.remote_addr))
            session.pop("invite_from", None)
            from_screen = bool(session.pop("from_screen", None)) and not g.user
            join_ev = session.pop("join_event", None) if not g.user else None
            if from_screen:
                farm_db.set_setting("screen_joins", str(int(farm_db.get_setting("screen_joins") or 0) + 1))
            logger.info("New account %s%s%s%s%s", name, " (claimed existing hero)" if claimed else "",
                        " [admin]" if first_account else "", " (from the welcome screen's QR code)" if from_screen else "",
                        f" (invited by #{inv_id}, {invites.VIA.get(via, via)})" if inv_id else "")
            if g.user:          # a player adding someone else: stay logged in as yourself
                return redirect(url_for("grower_page", grower_id=gid, created=1))
            log_in(farm_db.get_grower(gid))
            if join_ev and events.get(join_ev):         # came from an event's QR code: straight to "Are you coming?"
                events.count_qr(join_ev, "joins")
                return redirect(url_for("event_page", event_id=join_ev, join=1, welcome=1) + "#rsvp")
            return redirect(url_for("grower_customize", grower_id=gid, welcome=1))
    join_ev = events.get(session["join_event"]) if session.get("join_event") and not g.user else None
    pickable = [] if g.user or inviter or first_account else [r["name"] for r in farm_db.list_growers() if r["password_hash"]]
    carried = _session_card() if not g.user else None
    return render_template("register.html", error=error, name=name or (carried[1]["name"] if carried else ""), first_account=first_account,
                           need_code=need_code, join_ev=join_ev, card=carried[1] if carried else None,
                           inviter=inviter, inviter_code=inviter["invite_code"] if inviter else "", pickable=pickable)


def _session_card():
    """A hero card someone chose to join with (cards_import), checked again: (card, info) or None."""
    card, err = cards.parse(session.get("card"))
    if err:
        return None
    info, err = cards.check(card)
    return None if err else (card, info)


# ---------------------------------------------------------------------
# Hero cards (cards.py): take your hero to another Nevet site
# ---------------------------------------------------------------------

@app.route("/api/site")
def api_site():
    """This site's name and public key, for other Nevet sites."""
    return jsonify(cards.site(_tag_base()))


@app.route("/growers/<int:grower_id>/card")
def hero_card(grower_id):
    row = farm_db.get_grower(grower_id)
    if not row or row["deleted_at"]:
        abort(404)
    if g.viewer or not can_edit_hero(grower_id):
        return render_template("message.html", title="Not your hero",
                               message=f"Only {row['name']} (or an admin) can make {row['name']}'s hero card."), 403
    card = cards.make(grower_id, _tag_base())
    text = cards.to_text(card)
    return render_template("hero_card.html", hero=hero_view(row, farm_db.grower_counts(grower_id)), card=card, text=text,
                           qr_svg=qr.svg(qr.encode(text, ecl="L"), quiet=2, scale=3, title="QR code with the hero card"),
                           me=cards.site(_tag_base()), catalog=heroes.catalog())


@app.route("/growers/<int:grower_id>/card.json")
def hero_card_file(grower_id):
    row = farm_db.get_grower(grower_id)
    if not row or row["deleted_at"]:
        abort(404)
    if g.viewer or not can_edit_hero(grower_id):
        abort(403)
    body = json.dumps(cards.make(grower_id, _tag_base()), indent=1, ensure_ascii=False)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", row["name"]).strip("-") or "hero"
    return app.response_class(body, mimetype="application/json",
                              headers={"Content-Disposition": f'attachment; filename="{safe}.nevetcard.json"'})


@app.route("/cards/import", methods=["GET", "POST"])
def cards_import():
    """Bring a hero card from another site: check it, then join with it, add it to your hero, or (admins) add a visiting hero."""
    me = None if (not g.user or g.viewer) else g.user
    text = (request.form.get("card") or "").strip()
    if request.method == "POST" and request.files.get("file") and not text:
        text = request.files["file"].read(cards.MAX_BYTES + 1).decode("utf-8", "replace")
    info, error, card = None, None, None
    if request.method == "POST":
        card, error = cards.parse(text)
        if not error:
            info, error = cards.check(card)
        how = request.form.get("how")
        if info and how == "join" and not me:
            session["card"] = cards.to_text(card)
            return redirect(url_for("register"))
        if info and how == "mine" and me:
            cards.attach(me["id"], card, info, me["id"])
            if request.form.get("look") == "on":
                row = farm_db.get_grower(me["id"])
                farm_db.update_hero(me["id"], row["name"], info["class"], json.dumps(heroes.normalize(info["appearance"], row["name"], info["class"])))
            logger.info("%s added a hero card from %s", me["name"], info["home"]["name"])
            return redirect(url_for("grower_page", grower_id=me["id"]) + "#cards")
        if info and how == "visitor" and me and me["is_admin"]:
            if farm_db.find_grower_by_name(info["name"], include_deleted=True):
                error = f"There's already a hero called “{info['name']}” here, so the visitor can't be added with that name."
            else:
                gid = farm_db.create_hero(info["name"], info["class"], json.dumps(info["appearance"]))
                cards.attach(gid, card, info, me["id"])
                logger.info("%s added visiting hero %s from %s", me["name"], info["name"], info["home"]["name"])
                return redirect(url_for("grower_page", grower_id=gid, created=1))
    return render_template("card_import.html", info=info, error=error, text=cards.to_text(card) if info else text,
                           me=me, catalog=heroes.catalog(), here=cards.site(_tag_base()))


@app.route("/growers/<int:grower_id>/cards/<int:card_id>/delete", methods=["POST"])
def hero_card_remove(grower_id, card_id):
    if not can_edit_hero(grower_id):
        abort(403)
    cards.remove(card_id, grower_id)
    return redirect(url_for("grower_page", grower_id=grower_id) + "#cards")


@app.route("/i/<code>")
def invite_link(code):
    """A player's own invite link: counts the visit (once per visitor), then sign-up with their code filled in.
    Players who are already logged in see whose link it was."""
    code = invites.clean_code(code)
    who = invites.find_code(code)
    if g.user:
        return redirect(url_for("grower_page", grower_id=who["id"]) if who else url_for("hub"))
    if not who:
        return render_template("message.html", title="This invite link has expired",
                               message="Ask the player who sent it for a fresh one (their Account page has it)."), 404
    if session.get("invite_from") != code:
        session["invite_from"] = code
        invites.log("opened", inviter=who["id"], place=netaccess.where(request.remote_addr))
    return redirect(url_for("register", invite=code))


@app.route("/join")
def join():
    """The short link in the welcome screen's QR code (`nevet screen`): counts the scan, then sign-up
    (with the invite code filled in: /join?i=CODE). Players who are already logged in go to the dashboard."""
    if g.user:
        return redirect(url_for("hub"))
    if not session.get("from_screen"):
        session["from_screen"] = 1
        farm_db.set_setting("screen_scans", str(int(farm_db.get_setting("screen_scans") or 0) + 1))
    code = re.sub(r"[^A-Z0-9]", "", (request.args.get("i") or "").upper())[:12]
    return redirect(url_for("register", invite=code) if code else url_for("register"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/account", methods=["GET", "POST"])
def account():
    message, error = None, None
    if request.method == "POST" and request.form.get("action") == "new_invite":
        if not g.user["is_admin"]:
            abort(403)
        farm_db.set_setting("invite_code", netaccess.new_invite_code())
        logger.info("%s made a new invite code", g.user["name"])
        message = "New invite code made. The old one no longer works."
    elif request.method == "POST" and request.form.get("action") == "viewers":
        if not g.user["is_admin"]:
            abort(403)
        viewers.save(request.form.get("guest_view"), request.form.get("guest_photos") == "on")
        logger.info("%s set visitors to %s (photos %s)", g.user["name"], viewers.mode(), "on" if viewers.photos() else "off")
        message = "Saved who can look around without an account."
    elif request.method == "POST" and request.form.get("action") == "site_name":
        if not g.user["is_admin"]:
            abort(403)
        cards.set_site_name(request.form.get("site_name"))
        message = "Saved this farm's name for hero cards."
    elif request.method == "POST" and request.form.get("action") == "new_my_code":
        invites.code_for(g.user["id"], renew=True)
        logger.info("%s made a new personal invite code", g.user["name"])
        message = "Your new invite link is ready. The old link no longer works."
    elif request.method == "POST":
        row = farm_db.get_grower(g.user["id"])
        new = request.form.get("new_password", "")
        if not auth.check_password(row["password_hash"], request.form.get("current_password", "")):
            error = "Your current password isn't right."
        else:
            error = auth.validate_password(new, request.form.get("confirm", ""))
        if not error:
            farm_db.set_password(row["id"], auth.hash_password(new))
            logger.info("%s changed their password", row["name"])
            message = "Password changed."
    invite = None
    if g.user["is_admin"]:
        invite = farm_db.get_setting("invite_code")
        if not invite:
            invite = netaccess.new_invite_code()
            farm_db.set_setting("invite_code", invite)
    return render_template("account.html", message=message, error=error, invite=invite, mine=_my_invite(g.user["id"]),
                           invite_log=invites.recent(20) if g.user["is_admin"] else None,
                           guest_view=viewers.mode(), guest_photos=viewers.photos(), guest_modes=viewers.MODES,
                           here=netaccess.where(request.remote_addr), secure=request.is_secure,
                           site=cards.site(_tag_base()) if g.user["is_admin"] else None)


def _my_invite(grower_id):
    """A hero's invite card: their link and code, its QR code, who invited them and whom they invited."""
    info = invites.summary(grower_id, with_code=True)
    info["link"] = _tag_base() + "i/" + info["code"]
    info["shown"] = info["link"].split("://", 1)[-1]
    info["qr"] = qr.svg(qr.encode(info["link"], ecl="M"), quiet=2, scale=5, title="QR code with your invite link")
    return info


@app.route("/growers/<int:grower_id>/inviter", methods=["POST"])
def grower_inviter(grower_id):
    """Who invited this hero: they can say so once themselves; an admin can set or clear it."""
    row = farm_db.get_grower(grower_id)
    if not row or row["deleted_at"]:
        abort(404)
    is_me = g.user["id"] == grower_id
    if not (g.user["is_admin"] or (is_me and not row["invited_by"])):
        abort(403)
    if request.form.get("clear") and g.user["is_admin"]:
        invites.clear_inviter(grower_id, by=g.user["id"])
        logger.info("%s cleared who invited %s", g.user["name"], row["name"])
        return redirect(url_for("grower_page", grower_id=grower_id) + "#connections")
    try:
        inviter_id = int(request.form.get("inviter") or 0)
    except ValueError:
        inviter_id = 0
    if not invites.set_inviter(grower_id, inviter_id, "set", by=g.user["id"], place=netaccess.where(request.remote_addr)):
        return redirect(url_for("grower_page", grower_id=grower_id, rel_error="That can't be the hero who invited them (it would go round in a circle).") + "#connections")
    logger.info("%s set who invited %s", g.user["name"], row["name"])
    return redirect(url_for("grower_page", grower_id=grower_id) + "#connections")


@app.route("/stats")
@app.route("/leaderboards")
def stats():
    """The leaderboards (it was the XP page, so /stats still works): the hero ranking by XP from real garden work,
    the top-five boards, the arena and football."""
    conn = get_db()
    latest = conn.execute("SELECT * FROM stats_log ORDER BY id DESC LIMIT 1").fetchone()
    history = conn.execute("SELECT * FROM stats_log ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    period = request.args.get("period", "30")
    days = {"7": 7, "30": 30, "all": None}.get(period, 30)
    board = games.leaderboard(days)
    fighters = sorted((r for r in board if r.get("bouts")), key=lambda r: (-r.get("glory", 0), -r.get("wins", 0), r["name"].lower()))
    players = sorted((r for r in board if r.get("matches")), key=lambda r: (-r.get("goals", 0), -r.get("match_wins", 0), r["name"].lower()))
    return render_template("stats.html", latest=latest, history=history, fighters=fighters, players=players, period=period if period in ("7", "30", "all") else "30",
                           lb=leaderboards.rankings(days, g.user["id"]), catalog=heroes.catalog(), skills=games.SKILLS, xp=heroes.xp_rules(),
                           recent=games.recent_matches(10), totals=games.totals(), styles=games.ARENA_STYLES,
                           bracket=games.bracket(), champions=games.champions(8), records=games.records(games.leaderboard(None)),
                           moves=[k for k in ("punches", "pushes", "strikes") if any(r.get(k) for r in fighters)],
                           names={g["id"]: g["name"] for g in farm_db.list_growers()},
                           fight_board=fights.board(days, fights.kinds_for(not g.viewer)), fight_grid=fights.grid(days, fights.kinds_for(not g.viewer)),
                           catch_board=usage.catch_board(days), catch_kinds=usage.CATCHES)


@app.route("/api/catches")
def api_catches():
    """What each hero tapped away on the 3D farm: frogs, bubbles, cows... (?days=7|30, default all time). Members only."""
    days = request.args.get("days", type=int)
    return jsonify({"board": usage.catch_board(days), "kinds": {k: {"emoji": e, "name": n, "did": d} for k, (e, n, d) in usage.CATCHES.items()}})


# ---------- fights (fights.py): every hero's record against every other ----------
@app.route("/api/fights")
def api_fights():
    """Everyone's fight record (?days=7|30, default all time): wins, losses, draws, ratio, win rate, and the
    head-to-head grid. Members only (it includes the games corner)."""
    days = request.args.get("days", type=int)
    return jsonify({"board": fights.board(days), "grid": fights.grid(days), "kinds": fights.KINDS})


@app.route("/api/fights/<int:grower_id>")
def api_fights_hero(grower_id):
    """One hero's fights: totals, ratio, streaks, each kind, and the record against every opponent."""
    if not farm_db.get_grower(grower_id):
        return jsonify({"error": "No such hero."}), 404
    return jsonify(fights.record(grower_id, request.args.get("days", type=int)))


# ---------- time on Nevet (usage.py) ----------
@app.route("/api/time", methods=["POST"])
def api_time():
    """A page's report of the time spent on it (static/js/nevet-time.js: JSON, or a form with `data` when the page is
    being put away). Guests' time is added to everyone else's guest time, with no name."""
    raw = request.get_json(silent=True)
    if raw is None:
        try:
            raw = json.loads(request.form.get("data") or "{}")
        except ValueError:
            raw = {}
    if g.viewer:
        if not usage.guest_may_report(request.remote_addr or "?"):
            return jsonify({"ok": False, "error": "too often"}), 429
        return jsonify({"ok": True, "added": usage.record(0, raw, guest=True)})
    return jsonify({"ok": True, "added": usage.record(g.user["id"], raw)})


@app.route("/numbers")
def numbers_page():
    """Nevet in numbers: where the time goes, when Nevet is busy, your own time, everyone's (admins only), and the
    newer parts of Nevet counted (usage.py)."""
    period = request.args.get("period", "30")
    days = {"7": 7, "30": 30, "all": None}.get(period, 30)
    admin = bool(g.user.get("is_admin"))
    return render_template("numbers.html", s=usage.summary(days, g.user["id"], admin), f=usage.features(days, admin), fx=fights.summary(days),
                           period=period if period in ("7", "30", "all") else "30", admin=admin, levels=usage.SPACE_LEVEL_NAMES,
                           hm=usage.hm, when={"7": "this week", "30": "the last 30 days", "all": "all time"}.get(period, "the last 30 days"))


@app.route("/digest")
@app.route("/digest/<day>")
def digest_page(day=None):
    """The weekly garden digest (digest.py): this week, or the week with that day in it."""
    d = digest.week(digest.parse_day(day))
    for h in d["helpers"]:
        h["appearance"] = heroes.hero_for_row(h.pop("row"))[1]
    link = url_for("digest_page", day=d["start"].isoformat(), _external=True)
    return render_template("digest.html", d=d, share=digest.text(d, link), link=link, catalog=heroes.catalog(),
                           when=lambda e: events.when_text(e["start"], None))


@app.route("/powers")
def powers_page():
    """How heroes' fighting powers work: real garden work, exponential levels, the fractal rhythm and the Mandelbrot set."""
    P = games.all_powers()
    rows = sorted(({"id": r["id"], "name": r["name"], **P[r["id"]]} for r in farm_db.list_growers() if r["id"] in P),
                  key=lambda r: (-r["total"], r["name"].lower()))
    W = games.RHYTHM_DAYS
    examples = [(label, games.fractal_dimension(days, W)) for label, days in (
        ("every day", range(W)), ("every other day", range(0, W, 2)), ("every weekend", [d for d in range(W) if d % 7 in (5, 6)]),
        ("once a week", range(0, W, 7)), ("every two weeks", range(0, W, 14)), ("once a month", range(0, W, 30)),
        ("one busy weekend, then nothing", [60, 61, 62]))]
    examples = [(label, round(d, 2), games.mandel_c(d), games.style_of(games.mandel_c(d))) for label, d in examples]
    levels = [(lv, round(games.level_mult(lv), 1)) for lv in (1, 3, 5, 8, 10, 15, 20)]
    dots = [{"name": r["name"], "c": r["c"], "style": r["style"]["id"], "me": r["id"] == g.user["id"]} for r in rows]
    return render_template("powers.html", g_=games, rows=rows, mine=P.get(g.user["id"]), examples=examples, levels=levels, dots=dots,
                           classes={c["id"]: c for c in heroes.catalog()["classes"]})


@app.route("/api/games/now")
def api_games_now():
    """The current and next match of an activity (made here, the same for everyone): ?mode=campfire for the mud
    tournament, ?mode=play for football. The farm calls this while it shows that activity; each match is made the
    first time someone asks for it."""
    return jsonify(games.now_playing(mode=request.args.get("mode", "play")))


# ---------- Nevet as an app on a phone's home screen ----------
APK_URL = "https://github.com/surgeon13/nevet/releases/download/android/nevet.apk"     # (built by .github/workflows/android.yml)


@app.route("/manifest.webmanifest")
def manifest():
    """The app's name, icon and colours for the phone's home screen, with shortcuts on a long press."""
    icon = lambda f, size, purpose="any": {"src": url_for("static", filename=f"icons/{f}"), "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}
    short = lambda name, url: {"name": name, "url": url, "icons": [icon("icon-192.png", 192)]}
    r = jsonify({"id": "/", "name": "Nevet", "short_name": "Nevet", "description": "The community garden, its heroes and its farm",
                 "start_url": "/", "scope": "/", "display": "standalone", "background_color": "#f6f8f3", "theme_color": "#4c9a5b",
                 "icons": [icon("icon-192.png", 192), icon("icon-512.png", 512), icon("maskable-512.png", 512, "maskable")],
                 "shortcuts": [short("The farm", url_for("farm_page")), short("Events", url_for("events_page")), short("Map", url_for("map_page"))]})
    r.mimetype = "application/manifest+json"
    return r


@app.route("/sw.js")
def service_worker():
    """The offline page's service worker (static/js/sw.js), with this version's name in it so an update replaces it."""
    js = (Path(app.static_folder) / "js" / "sw.js").read_text(encoding="utf-8")
    r = app.response_class(js.replace("__VERSION__", sysinfo.version()["commit"] or "1"), mimetype="text/javascript")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.route("/offline")
def offline():
    """What a phone shows when Nevet can't be reached (kept on the phone by the service worker)."""
    return render_template("offline.html", icon=(Path(app.static_folder) / "icons" / "nevet.svg").read_text(encoding="utf-8"))


@app.route("/settings")
def settings_page():
    """⚙️ Settings, for everything that isn't the garden: your account, the look, this farm (admins), and System
    (the live logs and a few facts about the computer Nevet runs on). The gear at the top of every page."""
    return render_template("settings.html", facts=sysinfo.facts(farm_db.DB_PATH), logs=list(LOG_FILES), apk_url=APK_URL,
                           in_app="NevetApp" in (request.user_agent.string or ""), reach=kiosk.reachable_root(request.url_root))


@app.route("/logs")
def logs_page():
    return render_template("logs.html")


@app.route("/api/logs")
def api_logs():
    return jsonify({name: tail_lines(path) for name, path in LOG_FILES.items()})


@app.route("/api/stats", methods=["POST"])
def api_add_stats():
    key = os.environ.get("WEBAPP_API_KEY", "changeme-api-key")
    sent = request.headers.get("X-API-Key", "")
    default_from_outside = key == "changeme-api-key" and netaccess.where(request.remote_addr) == "internet"
    if not hmac.compare_digest(sent, key) or default_from_outside:
        logger.warning("Rejected /api/stats call from %s (bad API key)", request.remote_addr)
        abort(401)
    data = request.get_json(force=True, silent=True) or {}
    logger.info("Stats logged: %s", {k: v for k, v in data.items() if k != "extra"})
    conn = get_db()
    conn.execute(
        "INSERT INTO stats_log (timestamp, xp, time_played, compost, credits, plant_growth, extra) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            datetime.now().isoformat(timespec="seconds"),
            data.get("xp"), data.get("time_played"), data.get("compost"),
            data.get("credits"), data.get("plant_growth"), str(data.get("extra", "")),
        ),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------- garden map ----------
def _map_assets(rows):
    """Plants and worm bins for the 'pin a plant' list."""
    pinned = {r["asset_id"] for r in rows if r["asset_id"]}
    out = []
    for a in farm_db.list_assets():
        done = a["life_stage"] in ("harvested", "archived")
        out.append({"id": a["id"], "name": a["name"], "type": a["asset_type"], "variety": a["variety"] or "",
                    "stage": av.stage_label(a["life_stage"]), "owner": a["grower_name"] or "", "done": done,
                    "pinned": a["id"] in pinned, "url": url_for("asset_page", asset_id=a["id"]),
                    "log_url": url_for("log_action", asset=a["id"])})
    out.sort(key=lambda a: (a["done"], a["type"] == "worm_bin", a["name"].lower()))
    return out


@app.route("/map")
def map_page():
    rows = garden_map.list_features()
    data = {
        "features": garden_map.feature_collection(rows),
        "categories": garden_map.CATEGORIES,
        "palette": garden_map.PALETTE,
        "assets": _map_assets(rows),
        "home": garden_map.get_home(),
        "defaultView": garden_map.default_view(),
        "isAdmin": g.user["is_admin"],
        "focus": request.args.get("asset", type=int),
        "focusPlace": request.args.get("place", type=int),
        "places": _places_js(),
        "urls": {"features": url_for("api_map_features"), "home": url_for("api_map_home"),
                 "deleted": url_for("api_map_deleted"), "export": url_for("map_export"),
                 "board": url_for("api_board"), "control": url_for("control_room")},
    }
    return render_template("map.html", data=data)


def _places_js():
    """What the map's place panel needs to know (places.py)."""
    return {"statuses": [places.STATUS[s[0]] for s in places.STATUSES], "currency": places.currency_default(),
            "api": "/api/places/", "flows": url_for("api_flows"), "pos": "/pos/", "newEvent": url_for("event_new")}


def _map_json(fid, status=200):
    return jsonify(garden_map.feature_dict(garden_map.get_feature(fid))), status


def _map_label(fields_or_row):
    ev = fields_or_row["event_id"] if "event_id" in fields_or_row.keys() else None
    cat = garden_map.category(fields_or_row["kind"], fields_or_row["category"], bool(ev))
    return (cat["label"] if cat else fields_or_row["kind"]).lower()


def _feature_in(fid, event_id, include_deleted=False):
    """A map item, only if it belongs to this map (the garden's when event_id is None)."""
    row = garden_map.get_feature(fid, include_deleted=include_deleted)
    return row if row and (row["event_id"] or None) == (event_id or None) else None


def _map_create(event_id=None):
    fields, err = garden_map.clean(request.get_json(silent=True), event_id=event_id)
    if err:
        return jsonify({"error": err}), 400
    fid = garden_map.create_feature(fields, g.user["id"])
    row = garden_map.get_feature(fid)
    logger.info("%s mapped %s %s%s", g.user["name"], _map_label(row), row["asset_name"] or row["name"] or f"#{fid}",
                f" for event #{event_id}" if event_id else "")
    return _map_json(fid, 201)


def _map_update(fid, event_id=None):
    row = _feature_in(fid, event_id)
    if not row:
        return jsonify({"error": "That map item is gone. Refresh the map."}), 404
    fields, err = garden_map.clean(request.get_json(silent=True), existing=row, event_id=event_id)
    if err:
        return jsonify({"error": err}), 400
    garden_map.update_feature(fid, fields, g.user["id"])
    return _map_json(fid)


def _map_delete(fid, event_id=None):
    row = _feature_in(fid, event_id)
    if not row or not garden_map.delete_feature(fid, g.user["id"]):
        return jsonify({"error": "That map item is already gone."}), 404
    logger.info("%s removed %s %s from the map", g.user["name"], _map_label(row), row["asset_name"] or row["name"] or f"#{fid}")
    return jsonify({"ok": True, "id": fid})


def _map_restore(fid, event_id=None):
    if not _feature_in(fid, event_id, include_deleted=True) or not garden_map.restore_feature(fid, g.user["id"]):
        return jsonify({"error": "Can't bring that back (already restored, or the plant was pinned again)."}), 409
    return _map_json(fid)


@app.route("/api/map/features", methods=["GET", "POST"])
def api_map_features():
    if request.method == "GET":
        return jsonify(garden_map.feature_collection())
    return _map_create()


@app.route("/api/map/features/<int:fid>", methods=["POST"])
def api_map_feature_update(fid):
    return _map_update(fid)


@app.route("/api/map/features/<int:fid>/delete", methods=["POST"])
def api_map_feature_delete(fid):
    return _map_delete(fid)


@app.route("/api/map/features/<int:fid>/restore", methods=["POST"])
def api_map_feature_restore(fid):
    return _map_restore(fid)


@app.route("/api/map/deleted")
def api_map_deleted():
    return jsonify({"features": [garden_map.feature_dict(r) | {"deleted_at": r["deleted_at"]}
                                 for r in garden_map.recently_deleted()]})


@app.route("/api/map/home", methods=["POST"])
def api_map_home():
    if not g.user["is_admin"]:
        return jsonify({"error": "Only the admin can set the garden's spot."}), 403
    data = request.get_json(silent=True) or {}
    try:
        garden_map.set_home(data.get("lat"), data.get("lng"), data.get("zoom"))
    except (ValueError, TypeError):
        return jsonify({"error": "That spot isn't on the map."}), 400
    logger.info("%s set the garden's map spot", g.user["name"])
    return jsonify({"ok": True, "home": garden_map.get_home()})


@app.route("/map/export.geojson")
def map_export():
    body = json.dumps(garden_map.feature_collection(), ensure_ascii=False, indent=1)
    name = f"nevet-garden-map-{datetime.now():%Y-%m-%d}.geojson"
    return app.response_class(body, mimetype="application/geo+json",
                              headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.route("/api/farm/live")
def api_farm_live():
    """New actions since a log id, for the farm's live (TV) view to play out."""
    since = request.args.get("since", 0, type=int)
    rows = farm_db.recent_activity(limit=20)
    events = [{"id": r["id"], "type": r["log_type"], "who": r["grower_name"] or "Someone",
               "verb": (farm_db.ACTION_BY_ID.get(r["log_type"]) or {}).get("verb", r["log_type"].replace("_", " ")),
               "what": r["asset_name"] or "the whole garden", "time": r["timestamp"]}
              for r in rows if r["id"] > since]
    latest = max([since] + [e["id"] for e in events])
    return jsonify({"latest": latest, "events": list(reversed(events))})


@app.route("/api/map.geojson")
def api_map_geojson():
    """Read-only garden map for other programs (e.g. other Nevet gardens):
    a logged-in browser, or an X-API-Key header matching WEBAPP_API_KEY
    (only when that key has been changed from the default)."""
    key = os.environ.get("WEBAPP_API_KEY", "")
    sent = request.headers.get("X-API-Key", "")
    if not g.user and not (key and key != "changeme-api-key" and hmac.compare_digest(sent, key)):
        return jsonify({"error": "login or API key required"}), 401
    return jsonify(garden_map.feature_collection())


# ---------- events: parties, festivals and gatherings on the farm (events.py) ----------
def _event_or_404(event_id):
    ev = events.get(event_id)
    if not ev:
        abort(404)
    return ev


def _event_manager(ev):
    if not events.can_manage(ev, g.user):
        abort(403)


def _event_link(ev, invite=False):
    """The short link an event's QR code opens: /e/<id> (with the invite code for posters made by an admin)."""
    url = _tag_base() + f"e/{ev['id']}"
    code = farm_db.get_setting("invite_code") if invite else None
    return url + (f"?i={code}" if code else "")


def _event_qr(ev, scale=4, invite=False):
    return qr.svg(qr.encode(_event_link(ev, invite)), quiet=2, scale=scale, title="QR code to join " + ev["title"])


@app.route("/e/<int:event_id>")
def event_join(event_id):
    """Where an event's QR code leads. Counts the scan (once per visitor), then: players go to the event
    with "Are you coming?" ready; visitors without a hero see the invitation, and can log in or sign up
    and land back on the event."""
    ev = events.get(event_id)
    if not ev:
        return render_template("message.html", title="Event not found",
                               message="This event isn't on Nevet any more. Ask the person who invited you."), 404
    seen = session.get("ev_seen") or []
    if event_id not in seen and request.args.get("v") != "1":          # (v=1: a viewer clicked it on the events page)
        events.count_qr(event_id)
        session["ev_seen"] = (seen + [event_id])[-30:]
    if g.user:
        return redirect(url_for("event_page", event_id=event_id, join=1) + ("#rsvp" if ev["phase"] == "upcoming" else ""))
    session["join_event"] = event_id
    code = re.sub(r"[^A-Z0-9]", "", (request.args.get("i") or "").upper())[:12]
    return render_template("event_invite.html", ev=ev, code=code, open_signup=auth.open_signup(),
                           next_url=url_for("event_page", event_id=event_id, join=1))


@app.route("/events/<int:event_id>/qr.svg")
def event_qr_svg(event_id):
    ev = _event_or_404(event_id)
    invite = request.args.get("invite") == "1" and g.user["is_admin"]
    resp = app.response_class(_event_qr(ev, scale=10, invite=invite), mimetype="image/svg+xml")
    if request.args.get("download"):
        resp.headers["Content-Disposition"] = f'attachment; filename="nevet-event-{ev["id"]}-qr.svg"'
    return resp


@app.route("/events/<int:event_id>/poster")
def event_poster(event_id):
    """A printable poster with the event's QR code, for the gate, a notice board or a shop window."""
    ev = _event_or_404(event_id)
    invite = request.args.get("invite") == "1" and g.user["is_admin"]
    link = _event_link(ev, invite)
    return render_template("event_poster.html", ev=ev, link=link, shown=link.split("://", 1)[-1],
                           qr_svg=qr.svg(qr.encode(link, ecl="Q"), quiet=2, scale=12, title="QR code to join " + ev["title"]),
                           invite=invite)


def _back_to_event(ev, anchor=None, error=None):
    return redirect(url_for("event_page", event_id=ev["id"], error=error) + (f"#{anchor}" if anchor else ""))


def _wants_json():
    return request.headers.get("X-Requested-With") == "fetch"


@app.route("/events", methods=["GET", "POST"])
def events_page():
    if request.method == "POST":
        fields, err = _event_fields()
        if err:
            return render_template("event_form.html", ev=None, form=request.form, error=err, kinds=events.KINDS, acts=events.FARM_ACTS,
                                   venues=places.venues()), 400
        eid = events.create(fields, g.user["id"])
        logger.info("%s planned the event %s (%s)", g.user["name"], fields["title"], fields["starts_at"])
        return redirect(url_for("event_page", event_id=eid))
    evs = events.list_events()
    return render_template("events.html", now=[e for e in evs if e["phase"] == "now"],
                           upcoming=[e for e in evs if e["phase"] == "upcoming"],
                           past=list(reversed([e for e in evs if e["phase"] in ("past", "cancelled")])))


def _event_fields():
    """The event form, with its venue checked: a place on the garden map that hosts events. An event at a venue
    takes the venue's name as its place, and its capacity, unless they're filled in."""
    fields, err = events.clean(request.form)
    if err or not fields.get("venue_id"):
        return fields, err
    venue = next((v for v in places.venues() if v["id"] == fields["venue_id"]), None)
    if not venue:
        return fields, "That venue isn't on the garden map any more. Pick another, or none."
    fields["place"] = fields["place"] or venue["name"]
    fields["capacity"] = fields["capacity"] or venue["capacity"]
    return fields, None


def _venue_feature(ev):
    vid = ev.get("venue_id")
    row = places.feature(vid) if vid else None
    return garden_map.feature_dict(row) if row and not row["event_id"] else None


@app.route("/events/new")
def event_new():
    day = request.args.get("date") or (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
    form = {"date": day, "time": "18:00", "kind": request.args.get("kind", "party"), "venue_id": request.args.get("venue", type=int)}
    return render_template("event_form.html", ev=None, form=form, error=None, kinds=events.KINDS, acts=events.FARM_ACTS,
                           venues=places.venues())


@app.route("/events/<int:event_id>")
def event_page(event_id):
    ev = _event_or_404(event_id)
    me = g.user["id"]
    rs = events.rsvps(event_id)
    checked = events.checkins(event_id)
    checked_ids = {c["grower_id"] for c in checked}
    fb = events.feedback(event_id)
    return render_template(
        "event.html", ev=ev, manage=events.can_manage(ev, g.user), error=request.args.get("error"),
        rsvps=rs, mine=events.rsvp_of(event_id, me), answers=events.ANSWERS,
        tasks=events.tasks(event_id), checkins=checked, checked_ids=checked_ids, me_in=me in checked_ids,
        to_check=[r for r in rs if r["answer"] != "no" and r["grower_id"] not in checked_ids],
        everyone=[r for r in farm_db.list_growers() if r["id"] not in checked_ids],
        notes=events.notes(event_id), photos=events.photos(ev), feedback=fb,
        my_feedback=next((f for f in fb if f["grower_id"] == me), None),
        summary=events.summary(ev), arrivals=events.arrivals(ev), lineup=events.lineup(ev), on_now=events.now_next(ev)[0],
        map_count=len(garden_map.list_features(event_id)), plan=venue_plan.numbers(event_id), menu=event_menu.numbers(event_id), my_seat=venue_plan.seats_of(event_id).get(me),
        venue=_venue_feature(ev), points=[p for p in places.board(event_id)["places"] if p["pos"]], statuses=places.STATUS,
        acts=dict(events.FARM_ACTS),
        link=_event_link(ev), qr_svg=_event_qr(ev, scale=5),
        joining=bool(request.args.get("join")), welcome=bool(request.args.get("welcome")))


@app.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
def event_edit(event_id):
    ev = _event_or_404(event_id)
    _event_manager(ev)
    if request.method == "POST":
        fields, err = _event_fields()
        if err:
            return render_template("event_form.html", ev=ev, form=request.form, error=err, kinds=events.KINDS, acts=events.FARM_ACTS,
                                   venues=places.venues()), 400
        events.update(event_id, fields)
        return redirect(url_for("event_page", event_id=event_id))
    form = {"title": ev["title"], "kind": ev["kind"], "date": ev["start"].strftime("%Y-%m-%d"), "time": ev["start"].strftime("%H:%M"),
            "end_date": ev["ends_at"][:10] if ev["ends_at"] else "", "end_time": ev["ends_at"][11:16] if ev["ends_at"] else "",
            "place": ev["place"] or "", "description": ev["description"] or "", "capacity": ev["capacity"] or "", "farm_act": ev["farm_act"],
            "lineup": ev.get("lineup") or "", "venue_id": ev.get("venue_id")}
    return render_template("event_form.html", ev=ev, form=form, error=None, kinds=events.KINDS, acts=events.FARM_ACTS,
                           venues=places.venues())


@app.route("/events/<int:event_id>/status", methods=["POST"])
def event_status(event_id):
    ev = _event_or_404(event_id)
    _event_manager(ev)
    status = "cancelled" if request.form.get("status") == "cancelled" else "planned"
    events.set_status(event_id, status)
    logger.info("%s %s the event %s", g.user["name"], "cancelled" if status == "cancelled" else "brought back", ev["title"])
    return _back_to_event(ev)


@app.route("/events/<int:event_id>/delete", methods=["POST"])
def event_delete(event_id):
    ev = _event_or_404(event_id)
    _event_manager(ev)
    events.delete(event_id)
    logger.info("%s deleted the event %s", g.user["name"], ev["title"])
    return redirect(url_for("events_page"))


@app.route("/events/<int:event_id>/rsvp", methods=["POST"])
def event_rsvp(event_id):
    ev = _event_or_404(event_id)
    if ev["status"] == "cancelled" and request.form.get("answer") != "clear":
        err = "This event was cancelled."
    else:
        err = events.set_rsvp(event_id, g.user["id"], request.form.get("answer"), request.form.get("guests"), request.form.get("bring"))
    if _wants_json():                    # the dashboard's one-tap buttons
        ev = events.get(event_id)
        mine = events.rsvp_of(event_id, g.user["id"])
        return jsonify({"ok": not err, "error": err, "answer": mine["answer"] if mine else None,
                        "going": ev["going"], "maybe": ev["maybe"], "expected": ev["expected"]}), (400 if err else 200)
    nxt = safe_next(request.form.get("next"))
    if nxt and not err:
        return redirect(nxt)
    return _back_to_event(ev, "rsvp", err)


@app.route("/events/<int:event_id>/tasks", methods=["POST"])
def event_task_add(event_id):
    ev = _event_or_404(event_id)
    _event_manager(ev)
    return _back_to_event(ev, "tasks", events.add_task(event_id, request.form.get("title"), request.form.get("needed"), g.user["id"]))


@app.route("/events/<int:event_id>/tasks/<int:task_id>/<what>", methods=["POST"])
def event_task_change(event_id, task_id, what):
    ev = _event_or_404(event_id)
    t = events.task(task_id)
    if not t or t["event_id"] != event_id:
        abort(404)
    if what == "volunteer":
        events.toggle_volunteer(task_id, g.user["id"])
    elif what in ("done", "undone", "delete"):
        _event_manager(ev)
        if what == "delete":
            events.delete_task(task_id)
        else:
            events.set_task_done(task_id, what == "done")
    else:
        abort(404)
    return _back_to_event(ev, "tasks")


@app.route("/events/<int:event_id>/checkin", methods=["POST"])
def event_checkin(event_id):
    ev = _event_or_404(event_id)
    who = request.form.get("grower_id", type=int) or g.user["id"]
    if who != g.user["id"] and not events.can_manage(ev, g.user):
        abort(403)
    if not farm_db.get_grower(who):
        abort(404)
    if request.form.get("out"):
        events.check_out(event_id, who)
    else:
        events.check_in(event_id, who, g.user["id"])
    return _back_to_event(ev, "day")


@app.route("/events/<int:event_id>/walkin", methods=["POST"])
def event_walkin(event_id):
    ev = _event_or_404(event_id)
    total = events.count_walk_in(event_id, request.form.get("delta", type=int) or 1, g.user["id"])
    if _wants_json():
        fresh = events.get(event_id)
        return jsonify({"walk_ins": total, "attended": fresh["attended"]})
    return _back_to_event(ev, "day")


@app.route("/events/<int:event_id>/notes", methods=["POST"])
def event_note_add(event_id):
    ev = _event_or_404(event_id)
    return _back_to_event(ev, "log", events.add_note(event_id, g.user["id"], request.form.get("text")))


@app.route("/events/<int:event_id>/notes/<int:note_id>/delete", methods=["POST"])
def event_note_delete(event_id, note_id):
    ev = _event_or_404(event_id)
    n = events.note(note_id)
    if not n or n["event_id"] != event_id:
        abort(404)
    if n["grower_id"] != g.user["id"]:
        _event_manager(ev)
    events.delete_note(note_id)
    return _back_to_event(ev, "log")


@app.route("/events/<int:event_id>/feedback", methods=["POST"])
def event_feedback(event_id):
    ev = _event_or_404(event_id)
    return _back_to_event(ev, "feedback", events.set_feedback(event_id, g.user["id"], request.form.get("rating"), request.form.get("comment")))


def _event_filename(ev, ext):
    slug = re.sub(r"[^a-z0-9]+", "-", ev["title"].lower()).strip("-")[:40] or "event"
    return f"nevet-event-{ev['start']:%Y-%m-%d}-{slug}.{ext}"


@app.route("/events/<int:event_id>/export.<fmt>")
def event_export(event_id, fmt):
    ev = _event_or_404(event_id)
    if fmt == "csv":
        body, mime = "﻿" + events.people_csv(ev), "text/csv"            # the BOM lets Excel read Hebrew names
    elif fmt == "json":
        body, mime = json.dumps(events.export(ev), ensure_ascii=False, indent=1, default=str), "application/json"
    elif fmt == "geojson":
        body, mime = json.dumps(garden_map.feature_collection(event_id=event_id, garden_name=ev["title"]), ensure_ascii=False, indent=1), "application/geo+json"
    else:
        abort(404)
    return app.response_class(body, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{_event_filename(ev, fmt)}"'})


@app.route("/events/<int:event_id>/map")
def event_map(event_id):
    ev = _event_or_404(event_id)
    garden = garden_map.list_features()
    data = {
        "features": garden_map.feature_collection(event_id=event_id, garden_name=ev["title"]),
        "background": garden_map.feature_collection(garden),
        "categories": garden_map.EVENT_CATEGORIES,
        "palette": garden_map.PALETTE,
        "assets": [],
        "home": garden_map.get_home(),
        "defaultView": garden_map.default_view(),
        "isAdmin": False,
        "focus": None,
        "focusPlace": request.args.get("place", type=int),
        "places": _places_js(),
        "venue": _venue_feature(ev),
        "event": {"id": ev["id"], "title": ev["title"], "emoji": ev["kind_info"]["emoji"], "when": ev["when"],
                  "url": url_for("event_page", event_id=event_id)},
        "urls": {"features": url_for("api_event_map_features", event_id=event_id),
                 "deleted": url_for("api_event_map_deleted", event_id=event_id),
                 "export": url_for("event_export", event_id=event_id, fmt="geojson"), "home": None,
                 "board": url_for("api_event_board", event_id=event_id),
                 "control": url_for("event_control", event_id=event_id)},
    }
    return render_template("map.html", data=data, event=ev)


@app.route("/api/events/<int:event_id>/map/features", methods=["GET", "POST"])
def api_event_map_features(event_id):
    _event_or_404(event_id)
    if request.method == "GET":
        return jsonify(garden_map.feature_collection(event_id=event_id))
    return _map_create(event_id)


@app.route("/api/events/<int:event_id>/map/features/<int:fid>", methods=["POST"])
def api_event_map_feature_update(event_id, fid):
    _event_or_404(event_id)
    return _map_update(fid, event_id)


@app.route("/api/events/<int:event_id>/map/features/<int:fid>/delete", methods=["POST"])
def api_event_map_feature_delete(event_id, fid):
    _event_or_404(event_id)
    return _map_delete(fid, event_id)


@app.route("/api/events/<int:event_id>/map/features/<int:fid>/restore", methods=["POST"])
def api_event_map_feature_restore(event_id, fid):
    _event_or_404(event_id)
    return _map_restore(fid, event_id)


@app.route("/api/events/<int:event_id>/map/deleted")
def api_event_map_deleted(event_id):
    _event_or_404(event_id)
    return jsonify({"features": [garden_map.feature_dict(r) | {"deleted_at": r["deleted_at"]}
                                 for r in garden_map.recently_deleted(event_id=event_id)]})


# ---------- the menu: what an event has to eat and drink (event_menu.py) ----------
def _menu_data(ev):
    """The menu for whoever is asking: readers get what's on it; the organizer and the admin also how it's put together."""
    manage = bool(g.user) and events.can_manage(ev, g.user)
    doc = event_menu.view(ev["id"])
    if not manage:
        return {"manage": False, "doc": {"note": doc["note"], "sections": [
            {"id": s["id"], "name": s["name"], "items": [{k: i[k] for k in ("id", "name", "about", "price", "tags", "out")} for i in s["items"]]}
            for s in doc["sections"] if s["items"]]}}
    return {"manage": True, "doc": doc, "version": event_menu.get(ev["id"])[1], "others": event_menu.others(ev["id"]),
            "points": [{"id": p["id"], "name": p["name"], "url": url_for("pos_page", fid=p["id"]), "sells": sum(i["for_sale"] for i in p["items"])}
                       for p in event_menu.points(ev["id"])]}


def _menu_event(event_id):
    """The event, if this visitor may read its menu: members, and everyone else once the organizer opened it."""
    ev = events.get(event_id)
    return ev if ev and (g.user or event_menu.get(event_id)[0]["public"]) else None


@app.route("/events/<int:event_id>/menu")
def event_menu_page(event_id):
    ev = _menu_event(event_id)
    if not ev:
        if g.user:
            abort(404)
        return redirect(url_for("login", next=request.path, why="members"))
    return render_template("event_menu.html", ev=ev, data=_menu_data(ev), currency=places.currency_default(),
                           tags=[{"id": k, "emoji": v[0], "label": v[1], "diet": v[2]} for k, v in event_menu.TAGS.items()])


@app.route("/events/<int:event_id>/menu/cards")
def event_menu_cards(event_id):
    """A sheet of small cards for the tables and the bar, each with the QR code of the menu."""
    ev = _event_or_404(event_id)
    link = _tag_base() + f"events/{event_id}/menu"
    return render_template("event_menu_cards.html", ev=ev, public=event_menu.get(event_id)[0]["public"], shown=link.split("://", 1)[-1],
                           qr_svg=qr.svg(qr.encode(link), quiet=2, scale=6, title="QR code of the menu"))


@app.route("/api/events/<int:event_id>/menu", methods=["GET", "POST"])
def api_event_menu(event_id):
    ev = _menu_event(event_id)
    if not ev:
        return jsonify({"error": "There's no menu to see here."}), 404 if g.user else 401
    if request.method == "GET":
        return jsonify(_menu_data(ev))
    if not g.user:
        return jsonify({"error": "login required"}), 401
    _event_manager(ev)
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    extra = {}
    try:
        if isinstance(d.get("register"), str):                  # a new register at the event, for a section to be sold at
            extra["register"] = pos.new_till(d["register"], "", event_id, g.user["id"])
        else:
            doc = d.get("doc")
            if "doc" not in d:
                doc = event_menu.view(event_id)
                if "paste" in d:
                    extra["added"] = event_menu.paste(doc, d["paste"])
                elif "bring" in d:
                    extra["added"] = event_menu.bring(doc, event_id, d["bring"])
                elif "copy" in d:
                    if not events.get(d["copy"] if isinstance(d["copy"], int) else 0):
                        raise ValueError("That event isn't there any more.")
                    doc = event_menu.copy(event_id, d["copy"])
            event_menu.save(event_id, d.get("version"), doc, g.user, [x for x in d.get("push") or [] if isinstance(x, str)],
                            [x for x in d.get("drop") or [] if isinstance(x, int)])
    except event_menu.Conflict as e:
        return jsonify(_menu_data(ev) | {"error": str(e)}), 409
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(_menu_data(ev) | extra)


# ---------- venue plans: an event's rooms, tables and seats (venue_plan.py) ----------
def _plan_or_404(pid, manage=True):
    """A plan of a live event (which only its organizer and the admin may change)."""
    r = venue_plan.row(pid)
    ev = events.get(r["event_id"]) if r else None
    if not ev:
        abort(404)
    if manage and not events.can_manage(ev, g.user):
        abort(403)
    return r, ev


def _plan_data(ev):
    manage = events.can_manage(ev, g.user)
    points = [{"id": p["id"], "name": p["name"], "status": p.get("status"), "status_label": p.get("status_label") or "",
               "color": (places.STATUS.get(p.get("status")) or {}).get("color", "#b9bfb9"), "url": url_for("pos_page", fid=p["id"])}
              for p in places.board(ev["id"])["places"] if p["pos"]]
    return {"plans": venue_plan.plans(ev["id"]), "manage": manage, "me": g.user["id"], "points": points,
            "coming": {"expected": ev["expected"], "waiting": venue_plan.unseated(ev["id"])},
            "heroes": [{"id": r["id"], "name": r["name"]} for r in farm_db.list_growers()] if manage else []}


@app.route("/events/<int:event_id>/plan")
def event_plan(event_id):
    ev = _event_or_404(event_id)
    first = request.args.get("plan", type=int)
    return render_template("venue_plan.html", ev=ev, data=_plan_data(ev), first=first, others=venue_plan.others(event_id), order=list(venue_plan.ITEMS),
                           items={k: dict(zip(("group", "emoji", "label", "w", "h", "n"), v)) for k, v in venue_plan.ITEMS.items()},
                           templates=[{"id": k, "emoji": v[0], "name": v[1], "w": v[2], "h": v[3]} for k, v in venue_plan.TEMPLATES.items()],
                           suggest=venue_plan.BY_KIND.get(ev["kind"], "party"))


@app.route("/api/events/<int:event_id>/plans", methods=["GET", "POST"])
def api_event_plans(event_id):
    ev = _event_or_404(event_id)
    if request.method == "GET":
        return jsonify(_plan_data(ev))
    _event_manager(ev)
    d = request.get_json(silent=True) or {}
    try:
        pid = venue_plan.create(event_id, d.get("name"), d.get("template"), d.get("copy") if isinstance(d.get("copy"), int) else None, g.user["id"])
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(_plan_data(ev) | {"created": pid})


@app.route("/api/plans/<int:pid>", methods=["POST"])
def api_plan_save(pid):
    _r, ev = _plan_or_404(pid)
    d = request.get_json(silent=True) or {}
    try:
        version = venue_plan.save(pid, d.get("version"), d.get("doc"), d.get("name"), g.user["id"])
    except venue_plan.Conflict as e:
        return jsonify(_plan_data(ev) | {"error": str(e)}), 409
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"version": version, "seats": next(p["seats"] for p in venue_plan.plans(ev["id"]) if p["id"] == pid)})


@app.route("/api/plans/<int:pid>/delete", methods=["POST"])
def api_plan_delete(pid):
    _r, ev = _plan_or_404(pid)
    venue_plan.delete(pid)
    return jsonify(_plan_data(ev))


@app.route("/api/plans/<int:pid>/image", methods=["GET", "POST"])
def api_plan_image(pid):
    """The picture under a plan (a photo of the real floor plan, to trace over). POST: the file's bytes, or nothing to
    take it away."""
    _r, ev = _plan_or_404(pid, manage=request.method == "POST")
    if request.method == "GET":
        got = venue_plan.image(pid)
        if not got:
            abort(404)
        return app.response_class(got[0], mimetype=got[1], headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=600"})
    if (request.content_length or 0) > venue_plan.IMAGE_MAX:
        return jsonify({"error": "That picture is too big (3 MB at most)."}), 413
    try:
        venue_plan.set_image(pid, request.get_data(cache=False))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(_plan_data(ev))


@app.route("/api/plans/<int:pid>/seat", methods=["POST"])
def api_plan_seat(pid):
    """Who sits where. The organizer: {"item", "n", "hero" or "name" (neither: free the seat)}, or {"auto": true} for
    everyone who's coming. Anyone: {"item", "n", "me": true} where seats are open to choose, {"leave": true}."""
    r, ev = _plan_or_404(pid, manage=False)
    d, me = request.get_json(silent=True) or {}, g.user["id"]
    extra = {}
    try:
        if d.get("leave"):
            venue_plan.stand_up(ev["id"], me)
        elif d.get("me"):
            venue_plan.take(pid, str(d.get("item") or ""), int(d.get("n") or 0), me)
        elif not events.can_manage(ev, g.user):
            abort(403)
        elif d.get("auto"):
            extra["seated"], extra["left"] = venue_plan.seat_everyone(pid)
        else:
            venue_plan.seat(pid, str(d.get("item") or ""), int(d.get("n") or 0), d.get("hero") if isinstance(d.get("hero"), int) else None, d.get("name"))
    except (TypeError, ValueError) as e:
        return jsonify({"error": str(e) if isinstance(e, ValueError) else "Choose a seat."}), 400
    return jsonify(_plan_data(ev) | extra)


# ---------- places: venues, points of sale and service, supplies, the control room (places.py) ----------
def _place_or_404(fid):
    row = places.feature(fid)
    if not row:
        abort(404)
    return row


def _json_error(msg, status=400):
    return jsonify({"error": msg}), status


def _place_json(row):
    d = places.card(row, since=places.sales_since(row["event_id"]))
    d["flows"] = places.flows(row["event_id"], place_id=row["id"])
    d["can_run"] = places.can_run(row["id"], g.user)
    d["is_crew"] = any(c["id"] == g.user["id"] for c in d["crew"])
    if d["can_run"]:                                   # (the crew can add people)
        in_crew = {c["id"] for c in d["crew"]}
        d["heroes"] = [{"id": r["id"], "name": r["name"]} for r in farm_db.list_growers() if r["id"] not in in_crew]
    d["till"] = url_for("pos_page", fid=row["id"])
    if d.get("hosts_events"):
        d["events"] = [{"id": e["id"], "title": e["title"], "when": e["when"], "emoji": e["kind_info"]["emoji"],
                        "url": url_for("event_page", event_id=e["id"])} for e in places.events_at(row["id"])]
        d["new_event"] = url_for("event_new", venue=row["id"])
    others = [r for r in garden_map.list_features(row["event_id"]) if r["id"] != row["id"] and garden_map.place_props(r)]
    d["others"] = [{"id": r["id"], "name": r["name"] or garden_map.category(r["kind"], r["category"], bool(r["event_id"]))["label"]}
                   for r in others]
    return jsonify(d)


@app.route("/api/places/<int:fid>", methods=["GET", "POST"])
def api_place(fid):
    row = _place_or_404(fid)
    if request.method == "POST":
        fields, err = places.clean_settings(request.get_json(silent=True), row)
        if err:
            return _json_error(err)
        if ({"pay_account", "pay_link", "currency", "member_discount"} & set(fields)) and not places.can_run(fid, g.user):
            return _json_error("Only the crew here change how it's paid.", 403)
        places.save_settings(fid, fields, g.user["id"])
        row = places.feature(fid)
    return _place_json(row)


@app.route("/api/places/<int:fid>/status", methods=["POST"])
def api_place_status(fid):
    row = _place_or_404(fid)
    data = request.get_json(silent=True) or {}
    try:
        places.set_status(fid, data.get("status"), data.get("note"), g.user["id"])
    except ValueError:
        return _json_error("Pick how it's doing.")
    logger.info("%s: %s is %s", g.user["name"], row["name"] or f"place #{fid}", data.get("status"))
    return _place_json(places.feature(fid))


@app.route("/api/places/<int:fid>/crew", methods=["POST"])
def api_place_crew(fid):
    """Join or leave the crew yourself ({join}), or (crew) add or take off someone else ({grower_id, join})."""
    _place_or_404(fid)
    data = request.get_json(silent=True) or {}
    on = bool(data.get("join"))
    try:
        who = int(data.get("grower_id") or g.user["id"])
    except (TypeError, ValueError):
        return _json_error("Pick someone.")
    if not places.may_set_crew(fid, g.user, who, on):
        return _json_error("Only the crew here can add people to it. Ask one of them.", 403)
    if who != g.user["id"] and not farm_db.get_grower(who):
        return _json_error("That hero isn't here any more.", 404)
    places.set_crew(fid, who, on)
    return _place_json(places.feature(fid))


@app.route("/api/places/<int:fid>/items", methods=["POST"])
@app.route("/api/places/<int:fid>/items/<int:item_id>", methods=["POST"])
def api_place_item(fid, item_id=None):
    _place_or_404(fid)
    if item_id and not (places.get_item(item_id) or {"feature_id": None})["feature_id"] == fid:
        return _json_error("That item is gone. Refresh.", 404)
    fields, err = places.clean_item(request.get_json(silent=True), existing=item_id)
    if err:
        return _json_error(err)
    try:
        places.save_item(fid, fields, g.user["id"], item_id)
    except ValueError as e:
        return _json_error(str(e))
    return _place_json(places.feature(fid))


@app.route("/api/places/<int:fid>/items/<int:item_id>/<what>", methods=["POST"])
def api_place_item_do(fid, item_id, what):
    _place_or_404(fid)
    item = places.get_item(item_id)
    if not item or item["feature_id"] != fid:
        return _json_error("That item is gone. Refresh.", 404)
    if what == "delete":
        places.delete_item(item_id, g.user["id"])
    elif what == "tap":
        n = (request.get_json(silent=True) or {}).get("n", 1)
        places.tap(item_id, -1 if n == -1 else 1, g.user["id"])
    else:
        abort(404)
    return _place_json(places.feature(fid))


@app.route("/api/places/<int:fid>/preset", methods=["POST"])
def api_place_preset(fid):
    _place_or_404(fid)
    try:
        n = pos.add_preset(fid, (request.get_json(silent=True) or {}).get("preset"), g.user["id"])
    except ValueError as e:
        return _json_error(str(e))
    places.save_settings(fid, {"pos": 1}, g.user["id"])
    return _place_json(places.feature(fid)) if n else _json_error("Those are all on the menu already.")


@app.route("/api/flows", methods=["POST"])
def api_flows():
    fields, err = places.clean_flow(request.get_json(silent=True))
    if err:
        return _json_error(err)
    try:
        fid = places.create_flow(fields, g.user["id"])
    except ValueError as e:
        return _json_error(str(e))
    logger.info("%s asked for %s %s for place #%s", g.user["name"], fields["qty"], fields["item"], fields["to_id"])
    return jsonify({"ok": True, "id": fid})


@app.route("/api/flows/<int:flow_id>/<action>", methods=["POST"])
def api_flow_step(flow_id, action):
    if action not in ("send", "arrive", "cancel"):
        abort(404)
    data = request.get_json(silent=True) or {}
    try:
        frm = int(data["from_id"]) if data.get("from_id") else None
        places.move_flow(flow_id, action, g.user["id"], from_id=frm)
    except (ValueError, TypeError) as e:
        return _json_error(str(e) or "That didn't work.")
    return jsonify({"ok": True})


@app.route("/api/map/board")
def api_board():
    return jsonify(places.board())


@app.route("/api/events/<int:event_id>/board")
def api_event_board(event_id):
    _event_or_404(event_id)
    return jsonify(places.board(event_id))


def _control(ev=None):
    data = {"board": places.board(ev["id"] if ev else None),
            "urls": {"board": url_for("api_event_board", event_id=ev["id"]) if ev else url_for("api_board"),
                     "map": url_for("event_map", event_id=ev["id"]) if ev else url_for("map_page"),
                     "flows": url_for("api_flows"), "places": "/api/places/", "pos": "/pos/",
                     "feed": url_for("api_places_feed", event=ev["id"]) if ev else url_for("api_places_feed")}}
    return render_template("control.html", data=data, event=ev)


@app.route("/map/control")
def control_room():
    """The control room for the garden map's places: venues, the farm stand, storage..."""
    return _control()


@app.route("/events/<int:event_id>/control")
def event_control(event_id):
    """The festival's control room: every point of sale and service, their stock and takings, supplies on the move."""
    return _control(_event_or_404(event_id))


@app.route("/api/places.json")
def api_places_feed():
    """The places of the garden map (or ?event=ID) as GeoJSON with their live state, for other programs and Nevet
    sites: a logged-in browser, or an X-API-Key header matching WEBAPP_API_KEY (once it's changed from the default).
    Never says who bought what."""
    key = os.environ.get("WEBAPP_API_KEY", "")
    sent = request.headers.get("X-API-Key", "")
    if not g.user and not (key and key != "changeme-api-key" and hmac.compare_digest(sent, key)):
        return _json_error("login or API key required", 401)
    event_id = request.args.get("event", type=int)
    if event_id and not events.get(event_id):
        abort(404)
    return jsonify(places.feed(event_id))


# ---------- the register: POS mode for each point of sale (pos.py) ----------
def _till_or_403(fid):
    row = _place_or_404(fid)
    if not places.can_run(fid, g.user):
        names = ", ".join(c["name"] for c in places.crew(fid))
        return row, _json_error(f"Only the crew here use the register ({names}). Ask one of them to add you.", 403)
    return row, None


def _till_state(row):
    fid = row["id"]
    s = places.settings(row)
    cat = garden_map.category(row["kind"], row["category"], bool(row["event_id"])) or {}
    return {"place": {"id": fid, "name": row["name"] or cat.get("label", "Register"), "category_label": cat.get("label", ""),
                      "event_id": row["event_id"], "status": s.get("status"), "currency": s["currency"],
                      "member_discount": s["member_discount"], "receipt_note": s["receipt_note"], "hours": s["hours"]},
            "items": places.items(fid), "terminals": pos.terminals(fid), "tabs": pos.open_tabs(fid),
            "pay": _pay_options(fid, s),
            "summary": pos.summary(fid, since=places.sales_since(row["event_id"])),
            "methods": [pos.METHOD[m[0]] for m in pos.METHODS],
            "presets": [{"id": k, "label": v[0]} for k, v in pos.PRESETS.items()],
            "statuses": [places.STATUS[x[0]] for x in places.STATUSES],
            "me": {"id": g.user["id"], "name": g.user["name"]}}


def _pay_options(fid, s):
    """How this register can take money besides the counter: its online account, its payment link, the test account."""
    accs = payments.accounts()
    online = []
    for acc_id in [s.get("pay_account"), "link" if s.get("pay_link") else None, "test"]:
        a = accs.get(acc_id or "")
        if a and not a.get("problem") and all(o["account"] != a["id"] for o in online):
            online.append({"account": a["id"], "label": a["label"], "methods": payments.PROVIDERS[a["provider"]].methods,
                           "manual": a["provider"] == "link", "test": a["test"]})
    return {"online": online, "wallet": True, "currency_code": payments.currency_code(),
            "accounts": payments.public_accounts(), "account": s.get("pay_account") or "", "link": s.get("pay_link") or "",
            "public_url": bool(payments.public_url())}


def _payment_json(p, fid):
    if not p:
        return None
    acc = payments.accounts().get(p["account"]) or {}
    out = {k: p[k] for k in ("id", "order_id", "account", "provider", "status", "status_label", "amount_cents", "currency", "link",
                             "paid_at", "refund_ref", "note")}
    out.update(label=acc.get("label", p["account"]), manual=p["provider"] == "link", test=bool(acc.get("test")))
    if p["status"] == "pending" and p["link"]:
        out["qr_svg"] = qr.svg(qr.encode(p["link"]), quiet=2, scale=6, title="Scan to pay")
    if p["status"] == "paid":
        out["order"] = pos.get_order(fid, p["order_id"])
    return out


def _pay_ctx():
    return {"base": kiosk.reachable_root(request.url_root)}      # (a customer's phone must be able to open it)


@app.route("/pos", methods=["GET", "POST"])
def tills_page():
    """Every register you can sell at, and a new one in one go (pos.new_till: a pin, a starter menu, open, you as its crew)."""
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("tills_page")))
    error = None
    if request.method == "POST":
        try:
            where = (request.form.get("where") or "").strip()
            event_id = int(where) if where.isdigit() else None       # empty (or anything else): the garden map
            if event_id and not events.get(event_id):
                raise ValueError("That event isn't there any more.")
            fid = pos.new_till(request.form.get("name"), request.form.get("preset") or "", event_id, g.user["id"])
        except ValueError as e:
            error = str(e)
        else:
            logger.info("%s set up a new register: %s", g.user["name"], request.form.get("name"))
            return redirect(url_for("pos_page", fid=fid, new=1))
    evs = [e for e in events.list_events() if e["phase"] in ("now", "upcoming") and e["status"] != "cancelled"]
    every = pos.tills(g.user)
    ready = [t for t in every if t["items"] or t["sales"]["orders"] or t["mine"]]      # points with nothing to sell go below
    return render_template("tills.html", tills=ready, quiet=[t for t in every if t not in ready], presets=[(k, v[0]) for k, v in pos.PRESETS.items()],
                           events=evs, error=error, form=request.form if request.method == "POST" else {}), 400 if error else 200


@app.route("/pos/<int:fid>")
def pos_page(fid):
    """POS mode: the register for one point of sale, full screen on a phone, tablet or computer."""
    row = _place_or_404(fid)
    allowed = places.can_run(fid, g.user)
    data = _till_state(row) if allowed else None
    map_url = url_for("event_map", event_id=row["event_id"], place=fid) if row["event_id"] else url_for("map_page", place=fid)
    if data:
        data["isNew"] = bool(request.args.get("new"))
        data["mapUrl"] = map_url
    return render_template("pos.html", data=data, place=row, crew=places.crew(fid), back=url_for("tills_page"),
                           api=f"/api/pos/{fid}", map_url=map_url)


@app.route("/api/pos/<int:fid>")
def api_pos(fid):
    row, err = _till_or_403(fid)
    return err or jsonify(_till_state(row))


@app.route("/api/pos/<int:fid>/terminals", methods=["POST"])
@app.route("/api/pos/<int:fid>/terminals/<int:tid>/delete", methods=["POST"])
def api_pos_terminals(fid, tid=None):
    row, err = _till_or_403(fid)
    if err:
        return err
    if tid:
        pos.remove_terminal(fid, tid)
        return jsonify({"terminals": pos.terminals(fid)})
    new_id = pos.add_terminal(fid, (request.get_json(silent=True) or {}).get("name"), g.user["id"])
    return jsonify({"id": new_id, "terminals": pos.terminals(fid)})


@app.route("/api/pos/<int:fid>/orders", methods=["POST"])
def api_pos_order(fid):
    row, err = _till_or_403(fid)
    if err:
        return err
    fields, msg = pos.clean_order(request.get_json(silent=True))
    if msg:
        return _json_error(msg)
    try:
        order = pos.save_order(fid, fields, g.user["id"], ctx=_pay_ctx())
    except ValueError as e:
        return _json_error(str(e))
    order["payment"] = _payment_json(order.get("payment"), fid)
    if order["status"] == "paid":
        logger.info("%s sold %s at %s (receipt %s, %s)", g.user["name"], pos.money(order["total_cents"]),
                    row["name"] or f"place #{fid}", order["number"], order["method"])
    return jsonify({"order": order, "state": _till_state(places.feature(fid))})


@app.route("/api/pos/<int:fid>/orders/<int:oid>")
def api_pos_order_get(fid, oid):
    row, err = _till_or_403(fid)
    if err:
        return err
    order = pos.get_order(fid, oid)
    return jsonify(order) if order else _json_error("That order isn't here.", 404)


@app.route("/api/pos/<int:fid>/orders/<int:oid>/void", methods=["POST"])
def api_pos_void(fid, oid):
    row, err = _till_or_403(fid)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    try:
        done = pos.void_order(fid, oid, g.user["id"], data.get("reason"), refund_by_hand=bool(data.get("by_hand")))
    except ValueError as e:
        return _json_error(str(e))
    logger.info("%s voided order %s at %s", g.user["name"], oid, row["name"] or f"place #{fid}")
    for r in done["refunds"]:
        if r.get("link"):
            r["qr_svg"] = qr.svg(qr.encode(r["link"]), quiet=2, scale=6, title="Scan to get the refund")
    return jsonify({"ok": True, "refunds": done["refunds"], "state": _till_state(places.feature(fid))})


def _payment_of(fid, pid):
    p = payments.get(pid)
    return p if p and p["feature_id"] == fid else None


@app.route("/api/pos/<int:fid>/payments/<int:pid>", methods=["GET"])
@app.route("/api/pos/<int:fid>/payments/<int:pid>/<action>", methods=["POST"])
def api_pos_payment(fid, pid, action=None):
    """A payment the register is waiting for: how it's doing (asking the provider every few seconds), and cancel,
    confirm (a payment link: the crew saw the money) or refund (one that came in late)."""
    row, err = _till_or_403(fid)
    if err:
        return err
    p = _payment_of(fid, pid)
    if not p:
        return _json_error("That payment isn't here.", 404)
    try:
        if action is None:
            p = payments.check(pid)
        elif action == "cancel":
            p = payments.cancel(pid, g.user["id"])
        elif action == "confirm":
            if p["provider"] != "link":
                return _json_error("Only a payment link is confirmed by hand. This one confirms itself.", 400)
            p = payments.confirm(pid, g.user["id"])
            logger.info("%s confirmed a payment-link payment %s at %s", g.user["name"], pid, row["name"] or f"place #{fid}")
        elif action == "refund":
            r = payments.refund(pid, g.user["id"], done_by_hand=bool((request.get_json(silent=True) or {}).get("by_hand")))
            out = _payment_json(r["payment"], fid)
            out.update(refund_link=r.get("link"), refund_note=r.get("note"))
            if r.get("link"):
                out["refund_qr"] = qr.svg(qr.encode(r["link"]), quiet=2, scale=6, title="Scan to get the refund")
            return jsonify(out)
        else:
            abort(404)
    except payments.ProviderError as e:
        return _json_error(str(e))
    out = _payment_json(p, fid)
    if p["status"] == "paid":
        out["state"] = _till_state(places.feature(fid))
    return jsonify(out)


# ---------- the games corner: chess between players (tables.py, chess.py) ----------
@app.route("/games", methods=["GET", "POST"])
def games_page():
    """Tables waiting for players, games on now (to watch), the latest results, and a new table (POST)."""
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("games_page")))
    error = None
    if request.method == "POST" and request.form.get("action") == "cards_mode":
        if not g.user["is_admin"]:
            abort(403)
        if request.form.get("cards_mode") in tables.CARDS_MODES:
            farm_db.set_setting("cards_mode", request.form.get("cards_mode"))
            logger.info("%s set card games to %s", g.user["name"], request.form.get("cards_mode"))
        return redirect(url_for("games_page"))
    if request.method == "POST":
        try:
            tid = tables.create(request.form.get("game"), request.form.get("mode"), g.user["id"], request.form.get("sit") or None,
                                bots=request.form.get("bots", 0, type=int))
            if request.form.get("game") in tables.BOT_GAMES and request.form.get("bots", type=int):
                tables.start(tid, g.user["id"])                              # (against the computer: play at once)
        except ValueError as e:
            error = str(e)
        else:
            logger.info("%s set up a %s table", g.user["name"], request.form.get("game"))
            if request.form.get("game") == "holdem" and not request.form.get("sit"):
                return redirect(url_for("table_screen", tid=tid))            # (set up from the screen in the middle)
            return redirect(url_for("table_page", tid=tid))
    return render_template("games.html", lobby=tables.lobby(g.user["id"]), games=tables.GAMES, modes=tables.MODES, error=error,
                           record=tables.record(g.user["id"]), cards=tables.can_play_cards(g.user["id"]), cards_mode=tables.cards_mode(),
                           cards_modes=tables.CARDS_MODES, durak_modes=durak.MODES, plots_modes=plots.MODES)


@app.route("/games/<int:tid>")
def table_page(tid):
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("table_page", tid=tid)))
    t = tables.get(tid)
    if not t:
        abort(404)
    if t["game"] == "holdem":
        return _cards_page(t, screen=False)
    if t["game"] in tables.BOT_GAMES:
        link = kiosk.reachable_root(request.url_root) + url_for("table_page", tid=tid)
        return render_template(t["game"] + ".html", t=t, view=tables.view(t, g.user["id"]), catalog=heroes.catalog(),
                               board={"squares": plots.BOARD, "groups": plots.GROUPS, "gate": plots.GATE, "fee": plots.MUD_FEE},
                               qr_svg=qr.svg(qr.encode(link), quiet=2, scale=4, title="Join this table"))
    return render_template("table.html", t=t, view=tables.view(t, g.user["id"]), info=tables.GAMES[t["game"]],
                           catalog=heroes.catalog(), link=kiosk.reachable_root(request.url_root) + url_for("table_page", tid=tid),
                           qr_svg=qr.svg(qr.encode(kiosk.reachable_root(request.url_root) + url_for("table_page", tid=tid)), quiet=2, scale=4,
                                         title="Join this game"))


def _cards_page(t, screen):
    link = kiosk.reachable_root(request.url_root) + url_for("table_page", tid=t["id"])
    return render_template("holdem.html", t=t, view=tables.view(t, g.user["id"], screen=screen), info=tables.GAMES["holdem"],
                           screen=screen, catalog=heroes.catalog(), link=link,
                           qr_svg=qr.svg(qr.encode(link), quiet=2, scale=4, title="Join this table"))


@app.route("/games/<int:tid>/screen")
def table_screen(tid):
    """Cards: the table itself, for a TV, a tablet or a laptop in the middle: the shared cards, the pot, the players.
    Never anyone's own cards (until the showdown), even when the one signed in on it is playing too."""
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("table_screen", tid=tid)))
    t = tables.get(tid)
    if not t or t["game"] != "holdem":
        abort(404)
    return _cards_page(t, screen=True)


@app.route("/api/tables/live")
def api_tables_live():
    """The two-player chess game being played now (the latest moved), for the table on the 3D farm."""
    if g.viewer:
        return jsonify({})
    return jsonify(tables.live() or {})


@app.route("/api/tables/<int:tid>", methods=["GET", "POST"])
def api_table(tid):
    """GET ?v=<version>: the table (or {"v", "same": true} when nothing changed). POST {"action": sit | leave | move |
    resign | draw | undo | cancel, ...}."""
    if g.viewer:
        return _json_error("Sign in to play.", 403)
    t = tables.get(tid)
    if not t:
        return _json_error("No such game.", 404)
    screen = request.args.get("screen") == "1"
    if request.method == "GET":
        t = tables.tick(t)
        if request.args.get("v", type=int) == t["version"]:
            return jsonify({"v": t["version"], "same": True})
        return jsonify(tables.view(t, g.user["id"], screen=screen))
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    try:
        if action == "start":
            tables.start(tid, g.user["id"])
        elif action == "sit":
            tables.take_seat(tid, int(data.get("seat", -1)), g.user["id"])
        elif action == "bots":
            tables.set_bots(tid, g.user["id"], int(data.get("n", 0)))
        elif action == "again":
            return jsonify({"ok": True, "go": url_for("table_page", tid=tables.again(tid, g.user["id"]))})
        elif action == "leave" and t["status"] == "waiting":
            tables.leave_seat(tid, int(data.get("seat", -1)), g.user["id"])
        elif action == "cancel":
            tables.cancel(tid, g.user["id"], g.user["is_admin"])
            return jsonify({"ok": True, "gone": True})
        else:
            tables.act(tid, g.user["id"], action, data, is_admin=g.user["is_admin"])
    except (ValueError, TypeError) as e:
        return _json_error(str(e))
    t = tables.get(tid)
    if t["status"] == "over" and t["game"] not in tables.HANDS and action in ("move", "resign", "draw"):
        logger.info("Game %s over: %s", tid, t["state"]["result"].get("how"))
    return jsonify(tables.view(t, g.user["id"], screen=screen))


# ---------- the party synth's patterns (synth.py): saved with your hero, shared here, codes, the starter styles ----------
@app.route("/api/synth", methods=["GET", "POST"])
def api_synth():
    """GET: the patterns you can load: yours, the ones shared here, and the starter styles (a viewer gets the styles).
    POST {"action": "save", "name", "data", "shared", "id"?} | {"action": "share", "id", "shared"} | {"action": "delete", "id"}
    | {"action": "code", "data"} -> {"code"} | {"action": "decode", "code"} -> {"data"}."""
    me = None if g.viewer else g.user["id"]
    saved = None
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        action = data.get("action")
        try:
            if action == "code":
                return jsonify({"code": synth.to_code(data.get("data"))})
            if action == "decode":
                return jsonify({"data": synth.from_code(data.get("code"))})
            if action == "save":
                saved = synth.save(me, data.get("name"), data.get("data"), shared=bool(data.get("shared")), preset_id=data.get("id"))
            elif action == "share":
                synth.set_shared(int(data.get("id") or 0), me, bool(data.get("shared")))
            elif action == "delete":
                synth.remove(int(data.get("id") or 0), me, g.user["is_admin"])
            else:
                return _json_error("Unknown action.")
        except (ValueError, TypeError) as e:
            return _json_error(str(e))
    out = synth.lists(me) if me else {"mine": [], "shared": []}
    out.update(styles=synth.library(), member=me is not None, saved=saved)
    return jsonify(out)


def _space_data():
    """Where the farm sits on Planet Nevet (from the map's home, set by an admin on the Map: it decides where the farm
    is on the made-up planet and when it's day there) and what to call it. Only roughly:
    seen from space a town is plenty (about 10 km for the family, about 100 km for a guest). No home yet: the page
    guesses from its time zone. `nodes`: the other Nevets to show on the planet, each joined to this one by a line
    (none yet: the network doesn't share where a Nevet is; when it does, linked Nevets go here, just as roughly)."""
    home = garden_map.get_home() or {}
    places = 0 if g.viewer else 1

    def rough(v):
        return round(float(v), places) if isinstance(v, (int, float)) else None
    return {"lat": rough(home.get("lat")), "lng": rough(home.get("lng")),
            "here": cards.site_name() or "Our farm", "nodes": []}


# ---------- Nevet Music (music.py): Bandcamp, SoundCloud and Mixcloud, and the party's speaker ----------
@app.route("/music")
def music_page():
    """The music everyone added, listening on this phone, and the party queue."""
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("music_page")))
    return render_template("music.html", state=_music_state(), speaker=False)


@app.route("/music/speaker")
def music_speaker():
    """The device plugged into the speakers: plays the party queue in order."""
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("music_speaker")))
    return render_template("music.html", state=_music_state(part="party"), speaker=True)


def _music_state(part=None):
    out = {"v": music.version(), "party": music.party(), "me": g.user["id"], "admin": bool(g.user["is_admin"])}
    if part != "party":
        out["items"] = music.items()
    return out


@app.route("/api/music", methods=["GET", "POST"])
def api_music():
    """GET ?part=party&v=<version>: the party (now and next) and, without part, everything added; {"v", "same": true}
    when nothing changed. POST {"action": "add", "link"} | "remove" {"id"} | "queue" {"id"} | "unqueue" {"qid"}
    | "next" {"qid"?} | "clear" (admins)."""
    if g.viewer:
        return _json_error("Music is for members: sign in.", 403)
    part = request.args.get("part")
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        action, me, admin = data.get("action"), g.user["id"], bool(g.user["is_admin"])
        note = None
        try:
            if action == "add":
                item, new = music.add(data.get("link"), me)
                note = ("Added “{}”." if new else "“{}” is already here.").format(item["title"])
                if data.get("queue"):
                    music.enqueue(item["id"], me)
            elif action == "remove":
                music.remove(int(data.get("id") or 0), me, admin)
            elif action == "queue":
                music.enqueue(int(data.get("id") or 0), me)
            elif action == "unqueue":
                music.unqueue(int(data.get("qid") or 0), me, admin)
            elif action == "next":
                qid = data.get("qid")
                music.next_up(int(qid) if qid else None)
            elif action == "clear":
                if not admin:
                    return _json_error("Only admins can clear the party queue.", 403)
                music.clear()
            else:
                return _json_error("Unknown action.")
        except music.MusicError as e:
            return _json_error(str(e))
        except (TypeError, ValueError):
            return _json_error("That didn't work.")
        out = _music_state(part)
        out["note"] = note
        return jsonify(out)
    v = request.args.get("v", type=int)
    if v is not None and v == music.version():
        return jsonify({"v": v, "same": True})
    return jsonify(_music_state(part))


# ---------- the Nevet network: linked Nevets send and receive, heroes shared across them (network.py) ----------
@app.route("/api/net/sync", methods=["POST"])
def api_net_sync():
    """Another Nevet swaps feeds with this one (public: every call is signed by the calling Nevet's key)."""
    if (request.content_length or 0) > network.REQ_MAX:
        return jsonify({"error": "That call is too big."}), 413
    answer, status = network.handle(request.get_json(silent=True))
    return jsonify(answer), status


@app.route("/network", methods=["GET", "POST"])
def network_page():
    """Linked Nevets and the heroes they share. Every member: their own hero's sharing and "that's me" links.
    Admins: this Nevet's address, invite codes, entering another Nevet's code, swapping now, unlinking."""
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("network_page")))
    me_id, admin = g.user["id"], g.user["is_admin"]
    message, error, invite = None, None, None
    if admin:
        network.saw_address(kiosk.reachable_root(request.url_root))
    if request.method == "POST":
        action = request.form.get("action")
        if action in ("settings", "invite", "join", "sync", "unlink", "block") and not admin:
            abort(403)
        if action == "settings":
            error = network.save_settings(request.form.get("url"), request.form.get("area"), request.form.get("about"))
            if request.form.get("site_name") is not None:
                cards.set_site_name(request.form.get("site_name"))
            message = None if error else "Saved."
        elif action == "invite":
            invite = network.make_invite(me_id, kiosk.reachable_root(request.url_root))
            invite["qr"] = qr.svg(qr.encode(invite["code"], ecl="L"), quiet=2, scale=4, title="Invite code")
            logger.info("%s made a network invite code", g.user["name"])
        elif action == "join":
            info, error = network.read_invite(request.form.get("code"))
            if info:
                ok, message = network.accept(info, me_id)
        elif action == "sync":
            done = network.sync_all()
            message = " ".join(f"{name}: {'✓' if ok else '✗'} {msg}" for name, ok, msg in done) or "No linked Nevet can be reached from here: they call this one."
        elif action in ("unlink", "block"):
            network.unlink(request.form.get("key"), block=action == "block")
            logger.info("%s %s a Nevet (%s)", g.user["name"], "blocked" if action == "block" else "unlinked", request.form.get("key"))
            message = "Blocked: it can't link again." if action == "block" else "Unlinked. What it sent is forgotten here."
        elif action == "share":
            network.set_sharing(me_id, request.form.get("share") == "on", request.form.get("same_look") == "on")
            message = "Saved. Linked Nevets get it within a few minutes."
        elif action == "claim":
            message = "Saved. When your hero there says the same about you, it's confirmed." \
                if network.claim(me_id, request.form.get("site"), request.form.get("ref")) else None
            error = None if message else "That hero isn't on a linked Nevet any more."
        elif action == "unclaim":
            network.unclaim(me_id, request.form.get("site"))
            message = "Removed."
    others = network.remote_heroes()
    return render_template("network.html", me=network.me(), sites=network.sites(), heroes=others, admin=admin,
                           sharing=network.sharing(me_id), links=network.my_links(me_id), says_me=network.says_me(me_id),
                           invite=invite, message=message, error=error, catalog=heroes.catalog(),
                           guess=kiosk.reachable_root(request.url_root))


# ---------- self-service: a register customers use themselves, paying by QR code (kiosk.py) ----------
def _kiosk_or_403(fid):
    """(place row, the user its sales are made under, the self-service register's id, error): the kiosk device for this
    place, or a crew member trying it out."""
    row = _place_or_404(fid)
    if g.kiosk:
        if g.kiosk["fid"] != fid:
            return row, None, None, _json_error("This device is the self-service register of another place.", 403)
        by = g.kiosk["by"]
    else:
        if g.viewer or not places.can_run(fid, g.user):
            return row, None, None, _json_error("Only the crew here can try the self-service register.", 403)
        by = g.user["id"]
    return row, by, kiosk.terminal(fid, by), None


@app.route("/kiosk/<int:fid>", methods=["GET", "POST"])
def kiosk_page(fid):
    """Self-service. For the kiosk device: the customers' screen. For the crew: what it is, a try-out, and starting it
    (POST: this device leaves the crew member's account and becomes the kiosk)."""
    row = _place_or_404(fid)
    if g.kiosk:
        if g.kiosk["fid"] != fid:
            return redirect(url_for("kiosk_page", fid=g.kiosk["fid"]))
        return render_template("kiosk.html", place=row, data=kiosk.state(row), mode="kiosk", api=f"/api/kiosk/{fid}")
    if g.viewer:
        return redirect(url_for("login", why="members", next=url_for("kiosk_page", fid=fid)))
    if not places.can_run(fid, g.user):
        return render_template("message.html", title="Self-service", message="Only the crew here can set up its self-service register."), 403
    data = kiosk.state(row)
    if request.method == "POST":
        if not data["ready"]:
            return redirect(url_for("kiosk_page", fid=fid))
        by = g.user
        kiosk.terminal(fid, by["id"])
        session.clear()
        session.permanent = True
        session["kiosk"] = {"fid": fid, "by": by["id"]}
        logger.info("%s turned this device into the self-service register of %s", by["name"], row["name"] or f"place #{fid}")
        return redirect(url_for("kiosk_page", fid=fid))
    mode = "try" if request.args.get("try") and data["ready"] else "setup"
    return render_template("kiosk.html", place=row, data=data, mode=mode, api=f"/api/kiosk/{fid}",
                           link=kiosk.reachable_root(request.url_root), till=url_for("pos_page", fid=fid))


@app.route("/kiosk/exit", methods=["POST"])
def kiosk_exit():
    """A crew member takes the device back: it stops being a kiosk, and they sign in."""
    fid = (g.kiosk or {}).get("fid")
    if g.kiosk:
        logger.info("The self-service register of place #%s was closed on this device", fid)
        session.clear()
    return redirect(url_for("login", next=url_for("pos_page", fid=fid)) if fid else url_for("login"))


@app.route("/api/kiosk/<int:fid>")
def api_kiosk(fid):
    row, by, tid, err = _kiosk_or_403(fid)
    return err or jsonify(kiosk.state(row))


@app.route("/api/kiosk/<int:fid>/orders", methods=["POST"])
def api_kiosk_order(fid):
    """A customer's order: {lines: [{item_id, qty}], client_ref} -> its payment's QR code."""
    row, by, tid, err = _kiosk_or_403(fid)
    if err:
        return err
    if not kiosk.state(row)["place"]["open"]:
        return _json_error("Sorry, we're closed right now.")
    try:
        order, p = kiosk.order(row, tid, by, request.get_json(silent=True), _pay_ctx())
    except ValueError as e:
        return _json_error(str(e))
    if not p:
        return _json_error("The payment couldn't start. Please try again.")
    logger.info("Self-service at %s: order %s, %s, waiting for the payment", row["name"] or f"place #{fid}", order["id"],
                pos.money(order["total_cents"]))
    return jsonify({"order": {"id": order["id"], "total_cents": order["total_cents"]}, "payment": _kiosk_payment(p, fid)})


def _kiosk_payment(p, fid):
    """A payment as the customer's screen needs it: no names, no references, just where it's at."""
    out = {"id": p["id"], "status": p["status"], "amount_cents": p["amount_cents"]}
    if p["status"] == "pending" and p["link"]:
        out["link"] = p["link"]
        out["qr_svg"] = qr.svg(qr.encode(p["link"]), quiet=2, scale=8, title="Scan to pay")
    if p["status"] == "paid":
        o = pos.get_order(fid, p["order_id"])
        out["order"] = {"number": o["number"], "total_cents": o["total_cents"],
                        "lines": [{"name": ln["name"], "qty": ln["qty"]} for ln in o["lines"]]}
    return out


@app.route("/api/kiosk/<int:fid>/payments/<int:pid>", methods=["GET"])
@app.route("/api/kiosk/<int:fid>/payments/<int:pid>/<action>", methods=["POST"])
def api_kiosk_payment(fid, pid, action=None):
    """How the customer's payment is doing (asking the provider every few seconds), or cancel it (the order is dropped)."""
    row, by, tid, err = _kiosk_or_403(fid)
    if err:
        return err
    p = kiosk.payment_of(fid, tid, pid)
    if not p:
        return _json_error("That payment isn't here.", 404)
    if action == "cancel":
        dropped = kiosk.cancel(fid, p, by)
        return jsonify({"ok": True, "dropped": dropped, "payment": _kiosk_payment(payments.get(pid), fid)})
    if action is not None:
        abort(404)
    return jsonify(_kiosk_payment(payments.check(pid), fid))


@app.route("/api/pos/<int:fid>/wallet/<what>", methods=["POST"])
def api_pos_wallet(fid, what):
    """Top up a member's wallet ({customer_id, amount, method, account, given, terminal_id}) or give it back in cash
    ({customer_id, amount or nothing for all of it, terminal_id})."""
    row, err = _till_or_403(fid)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    try:
        customer = int(data.get("customer_id") or 0)
        amount = places.money_cents(data.get("amount"))
        tid = int(data["terminal_id"]) if data.get("terminal_id") else None
        given = places.money_cents(data.get("given")) if data.get("method") == "cash" else None
    except (TypeError, ValueError):
        return _json_error("Amounts are numbers, like 50 or 50.50.")
    if not customer:
        return _json_error("Pick a member.")
    method, account = data.get("method"), data.get("account")
    if method == "link":
        method, account = "online", "link"
    try:
        if what == "topup":
            order = pos.topup(fid, customer, amount, tid, method, g.user["id"], account=account, given_cents=given, ctx=_pay_ctx())
            order["payment"] = _payment_json(order.get("payment"), fid)
        elif what == "cashout":
            order = pos.cashout(fid, customer, amount, tid, g.user["id"])
        else:
            abort(404)
    except ValueError as e:
        return _json_error(str(e))
    logger.info("%s: wallet %s of %s for hero #%s at %s", g.user["name"], what, pos.money(order["total_cents"]), customer, row["name"] or f"place #{fid}")
    return jsonify({"order": order, "balance_cents": payments.balance(customer), "state": _till_state(places.feature(fid))})


@app.route("/api/pos/<int:fid>/wallet/<int:gid>")
def api_pos_wallet_of(fid, gid):
    row, err = _till_or_403(fid)
    return err or jsonify(payments.wallet(gid, limit=20))


@app.route("/api/pay/webhook/<account>", methods=["POST"])
def api_pay_webhook(account):
    """Where payment providers tell Nevet a payment went through. Checked by the provider's signature, then with
    the provider itself (payments.webhook)."""
    raw = request.get_data(cache=False)[:65536]
    status, text = payments.webhook(account, dict(request.headers), raw)
    if status != 200:
        logger.warning("Refused a payment message for %s from %s", account, request.remote_addr)
    return app.response_class(text, status=status, mimetype="text/plain")


def _public_payment(pid):
    p = payments.get(pid)
    if not p or not hmac.compare_digest(request.args.get("t", ""), payments.sign(pid)):
        abort(404)
    row = places.feature(p["feature_id"])
    return p, (row["name"] if row else None) or "Nevet"


@app.route("/pay/test/<int:pid>", methods=["GET", "POST"])
def pay_test(pid):
    """The test account's pretend checkout (PAY_TEST=1): what a customer sees on a provider's page, with no money."""
    p, where = _public_payment(pid)
    if p["provider"] != "test":
        abort(404)
    if request.method == "POST" and p["status"] == "pending":
        raw, headers = payments.test_message(p, "paid" if request.form.get("do") == "pay" else "failed")
        payments.webhook(p["account"], headers, raw)
        return redirect(url_for("pay_done", pid=pid, t=request.args.get("t")))
    return render_template("pay_page.html", p=payments.get(pid), where=where, test=True)


@app.route("/pay/done/<int:pid>")
def pay_done(pid):
    """Where a customer's phone lands after paying on a provider's page."""
    p, where = _public_payment(pid)
    if p["status"] == "pending":
        p = payments.check(pid)
    return render_template("pay_page.html", p=p, where=where, test=False)


@app.route("/wallet")
def wallet_page():
    """Your wallet: what's in it, and where it was topped up and spent."""
    if g.viewer:
        return redirect(url_for("login", why="members"))
    w = payments.wallet(g.user["id"], limit=100)
    return render_template("wallet.html", wallet=w, currency=places.currency_default())


@app.route("/api/pos/<int:fid>/members")
def api_pos_members(fid):
    row, err = _till_or_403(fid)
    return err or jsonify({"members": pos.members(fid, request.args.get("q", ""))})


@app.route("/api/pos/<int:fid>/report")
def api_pos_report(fid):
    row, err = _till_or_403(fid)
    if err:
        return err
    tid = request.args.get("terminal", type=int)
    if request.args.get("shift"):
        return jsonify(pos.shift(fid, tid))
    return jsonify(pos.report(fid, since=request.args.get("since") or places.sales_since(row["event_id"]), terminal_id=tid))


@app.route("/api/pos/<int:fid>/close", methods=["POST"])
def api_pos_close(fid):
    row, err = _till_or_403(fid)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    try:
        counted = places.money_cents(data.get("counted"))
        float_ = places.money_cents(data.get("float")) or 0
        tid = int(data["terminal_id"]) if data.get("terminal_id") else None
    except (ValueError, TypeError):
        return _json_error("The cash is an amount, like 1250 or 1250.50.")
    result = pos.close_shift(fid, tid, counted, float_, data.get("note"), g.user["id"])
    logger.info("%s closed a shift at %s: %s", g.user["name"], row["name"] or f"place #{fid}", pos.money(result["total_cents"]))
    return jsonify(result)


@app.route("/pos/<int:fid>/sales.csv")
def pos_csv(fid):
    row = _place_or_404(fid)
    if not places.can_run(fid, g.user):
        abort(403)
    body = pos.orders_csv(fid, since=request.args.get("since"))
    name = f"nevet-sales-{re.sub(r'[^a-z0-9]+', '-', (row['name'] or 'register').lower()).strip('-')}-{datetime.now():%Y-%m-%d}.csv"
    return app.response_class(body, mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- NFC / RFID tags and QR labels (tags.py; readers: scripts/nevet_tags.py) ----------
app.jinja_env.filters["uid"] = tags.pretty_uid


def _powerbar(p):
    """A power's bar width in % on a log scale (powers grow exponentially with levels): 6 -> 28, 50 -> 57, 250 -> 80, 1000 -> 100."""
    try:
        return max(2, min(100, round(100 * math.log10(1 + float(p)) / 3)))
    except (TypeError, ValueError):
        return 0


app.jinja_env.filters["powerbar"] = _powerbar


def _tag_base():
    """Where tag links point: the address saved on the Tags page, NEVET_JOIN_URL, or this site."""
    base = farm_db.get_setting("tag_base_url") or os.environ.get("NEVET_JOIN_URL") or kiosk.reachable_root(request.url_root)
    return base.rstrip("/") + "/"


def _tag_url(tag):
    return _tag_base() + "t/" + tag["code"]


def _tag_manager(tag):
    if not (g.user["is_admin"] or tag["created_by"] == g.user["id"]):
        abort(403)


QUICK_ACTIONS = ("watering", "observation", "weeding", "fertilizing", "pruning", "pest_control", "feeding", "germination")


@app.route("/t/<code>")
def tag_landing(code):
    """What a phone opens when it touches a tag (or scans its QR label)."""
    tag = tags.by_code(code)
    if not tag:
        return render_template("message.html", title="Unknown tag",
                               message="This tag isn't linked to anything on Nevet (any more). An admin can set it up on the Tags page."), 404
    tags.record(tag, "phone", grower_id=None if g.viewer else g.user["id"], result="opened by a viewer" if g.viewer else "opened on a phone")
    ctx = {"tag": tag, "url": _tag_url(tag), "xp": heroes.xp_rules()}
    if tag["kind"] == "plant":
        asset = farm_db.get_asset(tag["target_id"])
        if not asset:
            abort(404)
        worm = asset["asset_type"] == "worm_bin"
        quick = [a for a in (["feeding", "observation", "watering"] if worm else ["watering", "observation", "weeding", "pruning"])]
        if tag["action"] and tag["action"] in QUICK_ACTIONS:
            quick = [tag["action"]] + [a for a in quick if a != tag["action"]]
        ctx.update(asset=asset, quick=[farm_db.ACTION_BY_ID[a] for a in quick[:4]],
                   more=[farm_db.ACTION_BY_ID[a] for a in ("harvest", "fertilizing", "pest_control", "transplant", "delivery") if not worm or a != "transplant"],
                   history=farm_db.recent_activity(asset_id=asset["id"], limit=3))
    elif tag["kind"] == "action":
        last = farm_db.get_conn().execute("""SELECT logs.timestamp, growers.name FROM logs LEFT JOIN growers ON growers.id = logs.grower_id
                                             WHERE logs.log_type = ? AND logs.asset_id IS NULL ORDER BY logs.timestamp DESC LIMIT 1""", (tag["action"],)).fetchone()
        ctx.update(last=last)
    elif tag["kind"] == "event":
        ev = events.get(tag["target_id"])
        if not ev:
            abort(404)
        ctx.update(ev=ev, checked=g.user["id"] in {c["grower_id"] for c in events.checkins(ev["id"])})
    return render_template("tag.html", **ctx)


@app.route("/t/<code>/log", methods=["POST"])
def tag_log(code):
    """One tap in the garden: log this plant's action, or the whole-farm action, as you."""
    tag = tags.by_code(code)
    if not tag or tag["kind"] not in ("plant", "action"):
        abort(404)
    action = tag["action"] if tag["kind"] == "action" else request.form.get("action")
    if action not in (tags.FARM_ACTIONS if tag["kind"] == "action" else QUICK_ACTIONS):
        abort(400)
    before = heroes.progress(**farm_db.grower_counts(g.user["id"]))
    notes = (request.form.get("notes") or "").strip()[:500] or None
    qty = None                                   # worm food weighed on the tag page (it earns XP per kg)
    amount = (request.form.get("amount") or "").strip().replace(",", ".")
    if farm_db.ACTION_BY_ID[action].get("weigh") and re.fullmatch(r"\d+(\.\d+)?", amount) and float(amount) > 0:
        unit = request.form.get("unit") if request.form.get("unit") in ("g", "kg") else "kg"
        qty = [{"measure": "weight", "value": float(amount), "units": unit, "label": tag["name"]}]
    farm_db.add_log(action, tag["target_id"] if tag["kind"] == "plant" else None, notes=notes, quantities=qty,
                    grower_id=g.user["id"])
    tags.record(tag, "phone", grower_id=g.user["id"], result=f"{farm_db.ACTION_BY_ID[action]['label']} logged")
    logger.info("%s logged %s with the tag %s (%s)", g.user["name"], action, tag["code"], tag["name"])
    return _after_logging(before, action, 1 if tag["kind"] == "plant" else 0, whole=tag["kind"] == "action")


@app.route("/t/<code>/checkin", methods=["POST"])
def tag_checkin(code):
    tag = tags.by_code(code)
    if not tag or tag["kind"] != "event" or not events.get(tag["target_id"]):
        abort(404)
    events.check_in(tag["target_id"], g.user["id"], g.user["id"])
    logger.info("%s checked in to event #%s with a tag", g.user["name"], tag["target_id"])
    return redirect(url_for("event_page", event_id=tag["target_id"]) + "#day")


@app.route("/tags", methods=["GET", "POST"])
def tags_page():
    error = request.args.get("error")
    if request.method == "POST":
        if request.form.get("base_url") is not None:
            if not g.user["is_admin"]:
                abort(403)
            base = (request.form.get("base_url") or "").strip()
            if base and not re.match(r"^https?://[^\s/]+", base):
                error = "Tag links start with http:// or https://"
            else:
                farm_db.set_setting("tag_base_url", base.rstrip("/") + "/" if base else "")
                return redirect(url_for("tags_page"))
        else:
            kind = request.form.get("kind")
            target = request.form.get("target_id", type=int) or request.form.get("target_" + (kind or ""), type=int)
            action = request.form.get("action") or request.form.get("action_farm" if kind == "action" else "action_plant")
            tag, error = tags.create(kind, target, action, request.form.get("label"), request.form.get("uid"),
                                     request.form.get("tech"), g.user["id"])
            if tag:
                logger.info("%s made the tag %s (%s: %s)", g.user["name"], tag["code"], tag["kind"], tag["name"])
                back = request.form.get("back")
                return redirect(back if back and back.startswith("/") and not back.startswith("//") else url_for("tags_page", made=tag["id"]) + f"#tag-{tag['id']}")
    all_tags = tags.list_tags()
    for t in all_tags:
        t["url"] = _tag_url(t)
    return render_template("tags.html", tags=all_tags, error=error, base=_tag_base(), made=request.args.get("made", type=int),
                           kinds=tags.KINDS, techs=tags.TECHS, farm_actions=[farm_db.ACTION_BY_ID[a] for a in tags.FARM_ACTIONS],
                           plant_actions=[farm_db.ACTION_BY_ID[a] for a in tags.PLANT_ACTIONS],
                           assets=farm_db.plants(None, current=True), evs=[e for e in events.list_events() if e["phase"] != "past"],
                           growers=farm_db.list_growers(), unknown=tags.unknown_uids(), scans=tags.recent_scans(15),
                           prefill={k: request.args.get(k) for k in ("kind", "target", "uid")})


@app.route("/tags/<int:tag_id>/<what>", methods=["POST"])
def tag_change(tag_id, what):
    tag = tags.get(tag_id)
    if not tag:
        abort(404)
    _tag_manager(tag)
    err = None
    if what == "link":
        err = tags.link_uid(tag_id, request.form.get("uid"), request.form.get("tech"))
    elif what == "unlink":
        tags.unlink_uid(tag_id)
    elif what == "rename":
        tags.rename(tag_id, request.form.get("label"))
    elif what == "delete":
        tags.delete(tag_id)
        logger.info("%s deleted the tag %s", g.user["name"], tag["code"])
    else:
        abort(404)
    return redirect(url_for("tags_page", error=err) + ("" if what == "delete" else f"#tag-{tag_id}"))


@app.route("/tags/<int:tag_id>/flipper.<fmt>")
def tag_flipper_file(tag_id, fmt):
    """The tag as a Flipper Zero file: .nfc (NTAG215 with the link) or .rfid (EM4100 fob)."""
    tag = tags.get(tag_id)
    if not tag or fmt not in ("nfc", "rfid"):
        abort(404)
    if fmt == "rfid" and not tag["uid"]:
        _tag_manager(tag)
        tags.link_uid(tag_id, tags.em4100_id(tag), "em4100")       # the fob you write will be recognised by the reader
        tag = tags.get(tag_id)
    body = tags.flipper_nfc(tag, _tag_url(tag)) if fmt == "nfc" else tags.flipper_rfid(tag)
    return app.response_class(body, mimetype="text/plain",
                              headers={"Content-Disposition": f'attachment; filename="{tags.file_name(tag, fmt)}"'})


@app.route("/tags/print")
def tags_print():
    """A sheet of labels: each tag's QR code, name and code (cut out, laminate, stick next to the NFC sticker)."""
    ids = {int(x) for x in request.args.getlist("id") if x.isdigit()}
    chosen = [t for t in tags.list_tags() if not ids or t["id"] in ids]
    for t in chosen:
        t["url"] = _tag_url(t)
        t["svg"] = qr.svg(qr.encode(t["url"]), quiet=2, scale=4, title="QR code for " + t["name"])
    return render_template("tags_print.html", tags=chosen)


def _reader_allowed():
    """Readers post from the Pi itself (nevet tags reader), or anywhere with WEBAPP_API_KEY."""
    if netaccess._loopback(request.remote_addr):         # the Pi itself (after LocalProxyFix: never a Funnel visitor)
        return True
    key = os.environ.get("WEBAPP_API_KEY", "changeme-api-key")
    sent = request.headers.get("X-API-Key", "")
    return bool(sent) and key != "changeme-api-key" and hmac.compare_digest(sent, key)


@app.route("/api/tags/scan", methods=["POST"])
def api_tag_scan():
    if not _reader_allowed():
        return jsonify({"error": "readers post from the Pi itself, or with the X-API-Key header"}), 401
    data = request.get_json(silent=True) or {}
    res = tags.reader_scan(data.get("uid"), (data.get("tech") or "")[:20] or None, (data.get("reader") or "reader")[:40],
                           (data.get("via") or "reader")[:20], check=bool(data.get("check")))
    logger.info("Tag reader %s: %s", data.get("reader") or "reader", res.get("text"))
    return jsonify(res), 200 if res.get("ok") else 400


# ---------- the farm: every hero together (tap the brain on the dashboard) ----------
FARM_MAX_HEROES = 20          # heroes on the 3D farm (the rave field has room for many more dancers)
# what grows in the farm's empty bed spots and the planting field
FARM_MAX_PLANTS = 80          # plants drawn on the farm (each one is 2 meshes)
FARM_FILL_SPECIES = ("tomato", "cherry_tomato", "bell_pepper", "lettuce", "basil", "mint", "carrot", "strawberry",
                     "sunflower", "corn", "zucchini", "pumpkin", "green_beans", "parsley", "chard", "radish", "spinach",
                     "apple", "lemon", "olive", "fig", "bees", "compost_worms")


# the farm's setting (chosen on the farm page; the same for everyone on this Nevet)
FARM_WORLDS = ("classic", "desert", "seaside", "forest", "snow", "jungle", "savanna", "island", "city")
FARM_ACTS = ("harvest", "water", "plant", "animals", "play", "campfire", "party")


def farm_world():
    """?world=desert previews a setting; otherwise the one chosen for this Nevet."""
    w = request.args.get("world")
    if w not in FARM_WORLDS:
        w = farm_db.get_setting("farm_world") or "classic"
    return w if w in FARM_WORLDS else "classic"


@app.route("/farm/world", methods=["POST"])
def farm_world_set():
    w = request.form.get("world")
    if w not in FARM_WORLDS:
        abort(400)
    farm_db.set_setting("farm_world", w)
    app.logger.info("%s set the farm to %s", g.user["name"], w)
    act = request.form.get("act")
    return redirect(url_for("farm_page", act=act if act in FARM_ACTS else None))


@app.route("/farm")
def farm_page():
    rows = farm_db.list_growers()
    POWERS = games.all_powers()
    # players who log in come first, most recently active first; the current player always joins
    rows = sorted(rows, key=lambda r: r["last_login"] or "", reverse=True)            # most recent first...
    rows = sorted(rows, key=lambda r: (r["id"] != g.user["id"], not r["password_hash"]))  # ...within each group (stable)
    live = next(iter(events.happening()), None)       # an event on now: the people who checked in come first
    here = {c["grower_id"] for c in events.checkins(live["id"])} if live else set()
    rows = sorted(rows, key=lambda r: (r["id"] != g.user["id"], r["id"] not in here))
    playing = set(games.participants())              # heroes in the current matches always come along
    keep = [r for r in rows if r["id"] in playing]
    rows = keep + [r for r in rows if r["id"] not in playing] if len(rows) > FARM_MAX_HEROES else rows
    party = [hero_view(r) for r in rows[:FARM_MAX_HEROES]]
    current = sorted(farm_db.plants(current=True), key=lambda a: a["last_action"] or a["created_at"] or "", reverse=True)
    growing = [plant_view(a) for a in current[:FARM_MAX_PLANTS]]          # the most recently tended ones
    numbers = farm_db.farm_numbers()
    data = {
        "heroes": [{"id": h["id"], "name": h["name"], "level": h["progress"]["level"], "appearance": h["appearance"],
                    "powers": (POWERS.get(h["id"]) or {}).get("powers")} for h in party],
        "gamesUrl": url_for("api_games_now"),
        "chessUrl": None if g.viewer else url_for("api_tables_live"),        # (the chess table in the play park)
        "more": max(0, len(rows) - FARM_MAX_HEROES),
        "plants": [{"id": p["id"], "name": p["name"], "type": p["type"], "species": p["species"], "stage": p["model_stage"],
                    "dry": numbers["assets"].get(p["id"], {}).get("dry", 0),
                    "fed": numbers["assets"].get(p["id"], {}).get("fed", 0)} for p in growing],
        # the party's music engine (TB-303 + TR-909) from kg13-acid-space, when it's downloaded
        "acidEngine": url_for("extra_file", name="acid", filepath="engine/acid-engine.js") if extras.available("acid", "engine/acid-engine.js") else None,
        "synth": {"url": url_for("api_synth"), "member": not g.viewer, "admin": bool(g.user.get("is_admin")) and not g.viewer},   # its patterns (synth.py)
        "music": None if g.viewer else {"url": url_for("api_music", part="party"), "api": url_for("api_music"), "page": url_for("music_page")},   # what the party's speaker plays
        "space": _space_data(),                                          # zoomed all the way out (farm-space.js)
        "announce": _announce(), "eventsUrl": url_for("events_page"),   # the events the golden unicorn announces (a surprise in farm3d.js)
        "map": garden_map.farm_layout(),          # the garden map in metres (None: nothing drawn yet)
        "week": numbers["week"],                  # for the chalkboard
        "monthFeedings": numbers["month_feedings"],
        "plantCatalog": plants.subset({p["species"] for p in growing} | set(FARM_FILL_SPECIES)),
        "catalog": heroes.catalog(),
        "gardenName": "Nevet Farm",
        "tv": request.args.get("tv") == "1",          # the live channel view (no buttons, runs by itself)
        "lastLog": (lambda c: (c.execute("SELECT COALESCE(MAX(id), 0) FROM logs").fetchone()[0], c.close())[0])(farm_db.get_conn()),
        "start": request.args.get("act") if request.args.get("act") in FARM_ACTS else None,
        "world": farm_world(),                    # the land around the farm (see FARM_WORLDS)
        "community": invites.community(),         # how far the farm has bloomed with its people (invites.py)
        "levels": farm_levels.levels(),           # the village view's levels on every building and field (farm_levels.py)
        "event": (lambda e: {"id": e["id"], "title": e["title"], "emoji": e["kind_info"]["emoji"], "act": e["farm_act"] or e["kind_info"]["act"],
                             "ends": e["end"].isoformat(timespec="minutes"), "here": len(here) + max(0, e["walk_ins"]),
                             "lineup": [{"at": s["at"].isoformat(timespec="minutes"), "end": s["end"].isoformat(timespec="minutes"),
                                         "time": s["time"], "what": s["what"]} for s in events.lineup(e)]}
                  if e else None)(live),
    }
    return render_template("farm.html", data=data)


@app.route("/healthz")
def healthz():
    """Unauthenticated liveness check used by the watchdog. Touches the
    database so a stuck DB counts as unhealthy too."""
    try:
        farm_db.get_conn().close()
    except Exception as e:  # pragma: no cover
        app.logger.error("healthz: database check failed: %s", e)
        return "db error", 500
    return "ok", 200


def _stop(signum, frame):
    """systemd stops the service with SIGTERM: save traffic counts first."""
    traffic_counter.flush()
    raise SystemExit(0)


def _ipv6_works():
    """Can we listen on IPv6? (Not on every system; checked on a spare port.)"""
    import socket
    try:
        s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s.bind(("::", 0))
        finally:
            s.close()
        return True
    except (OSError, AttributeError):
        return False


if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, _stop)
    # waitress is a production-grade server (multi-threaded, doesn't hang
    # on slow clients the way Flask's built-in dev server can). Falls back
    # to the dev server if waitress isn't installed yet.
    try:
        from waitress import serve
        # IPv6 too when available: some WiFi networks give the Pi only an
        # IPv6 address, and the site should still answer there.
        port = int(os.environ.get("NEVET_PORT", "8000") or 8000)          # (8000; another one if a phone already uses it)
        listen = f"0.0.0.0:{port} [::]:{port}" if _ipv6_works() else f"0.0.0.0:{port}"
        app.logger.info("Starting web app with waitress on :%s (%s)", port, "IPv4 + IPv6" if "[::]" in listen else "IPv4")
        serve(app, listen=listen, threads=6, channel_timeout=60)
    except ImportError:
        app.logger.warning("waitress not installed - using Flask dev server")
        app.run(host="0.0.0.0", port=int(os.environ.get("NEVET_PORT", "8000") or 8000), threaded=True)
