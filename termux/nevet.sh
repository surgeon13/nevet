#!/usr/bin/env bash
# nevet.sh - Nevet on an Android phone, in Termux (the `nevet` command there).
#
# Runs the web app in the background and keeps it running: if it ever stops
# it starts again, and every NEVET_UPDATE_MIN minutes it follows GitHub's
# tested `stable` branch, like the Raspberry Pi does (scripts/auto_update.sh).
# The phone's own camera can take the garden photos (Termux:API).
#
#   nevet start | stop | restart | status    run it (and keep the phone awake for it)
#   nevet open                               open Nevet in the phone's browser
#   nevet url                                the addresses to open it from other devices
#   nevet logs                               follow what it's doing (Ctrl+C to stop following)
#   nevet update                             get the newest tested version now
#   nevet boot on | off                      start with the phone (needs the Termux:Boot app)
#   nevet photo                              take a garden photo with the phone's camera (needs Termux:API)
#   nevet backup                             copy the farm's data to the phone's storage (Nevet/ folder)
#
# Settings live in the repo's .env (termux/install.sh makes it): NEVET_PORT (8000), NEVET_UPDATE_MIN (30, 0 = never),
# NEVET_UPDATE_BRANCH (stable), NEVET_PHOTO_EVERY_MIN (0 = off). Everything also works on a normal Linux machine.
set -u

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
REPO_DIR="$(cd "$(dirname "$SELF")/.." && pwd)"
STATE="${NEVET_STATE_DIR:-$HOME/.nevet}"
PIDFILE="$STATE/supervisor.pid"
APPPID="$STATE/webapp.pid"
mkdir -p "$STATE"

load_env() {                                   # the repo's .env, like systemd's EnvironmentFile on the Pi
    [ -f "$REPO_DIR/.env" ] || return 0
    local line key val
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in ''|\#*) continue ;; esac
        key="${line%%=*}"; val="${line#*=}"
        [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
        val="${val%\"}"; val="${val#\"}"; val="${val%\'}"; val="${val#\'}"
        [ -z "${!key:-}" ] && export "$key=$val"
    done < "$REPO_DIR/.env"
}
load_env
export CAMERA_BASE_DIR="${CAMERA_BASE_DIR:-$HOME/camera_captures}"
export STATS_DB="${STATS_DB:-$CAMERA_BASE_DIR/game_stats.db}"
export PYTHONUNBUFFERED=1
PORT="${NEVET_PORT:-8000}"
UPDATE_MIN="${NEVET_UPDATE_MIN:-30}"
BRANCH="${NEVET_UPDATE_BRANCH:-stable}"
PHOTO_MIN="${NEVET_PHOTO_EVERY_MIN:-0}"
LOGDIR="$CAMERA_BASE_DIR/logs"
LOG="$LOGDIR/nevet-phone.log"
mkdir -p "$LOGDIR"

if [ -t 1 ]; then G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; B=$'\e[1m'; N=$'\e[0m'; else G=; Y=; R=; B=; N=; fi
say() { printf '%s\n' "$*"; }
log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
alive() { [ -f "$1" ] && kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
have() { command -v "$1" >/dev/null 2>&1; }

lan_ip() {                                     # the phone's address on the WiFi (no special permissions needed)
    python3 - <<'PY' 2>/dev/null
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("10.255.255.255", 1))
    ip = s.getsockname()[0]
    print("" if ip.startswith("127.") else ip)
except OSError:
    print("")
PY
}

healthy() {                                    # does the web app answer?
    python3 - "$PORT" <<'PY' 2>/dev/null
import sys, urllib.request
try:
    urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/healthz", timeout=3).read()
except Exception:
    sys.exit(1)
PY
}

urls() {
    local ip; ip=$(lan_ip)
    say "  On this phone:      ${B}http://localhost:$PORT${N}"
    [ -n "$ip" ] && say "  On the same WiFi:   ${B}http://$ip:$PORT${N}"
}

# ---------------------------------------------------------------- updates (GitHub's tested stable branch)
update_extras() {                              # the companion repos (the party synth's engine), like the Pi's auto_update.sh
    [ -f "$REPO_DIR/scripts/update_extras.sh" ] || return 0
    timeout 300 bash "$REPO_DIR/scripts/update_extras.sh" 2>&1 | grep -v "^$" || true
}

update_now() {                                 # -> 0 updated, 1 nothing new, 2 couldn't
    cd "$REPO_DIR" || return 2
    git rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 2
    timeout 60 git fetch -q origin "$BRANCH" 2>/dev/null || { log "update: couldn't reach GitHub"; return 2; }
    local here there
    here=$(git rev-parse HEAD); there=$(git rev-parse FETCH_HEAD)
    [ "$here" = "$there" ] && return 1
    if ! git merge-base --is-ancestor HEAD FETCH_HEAD; then log "update: local commits here, not updating"; return 2; fi
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then log "update: local changes here, not updating"; return 2; fi
    local reqs_before; reqs_before=$(git rev-parse HEAD:webapp/requirements.txt 2>/dev/null)
    git merge -q --ff-only FETCH_HEAD || { log "update: merge failed"; return 2; }
    if [ "$reqs_before" != "$(git rev-parse HEAD:webapp/requirements.txt 2>/dev/null)" ]; then
        pip_install >> "$LOG" 2>&1 || log "update: pip install failed"
    fi
    log "update: ${here:0:7} -> ${there:0:7} ($(git log -1 --format=%s | cut -c1-60))"
    return 0
}

pip_install() {
    python3 -m pip install -q --upgrade -r "$REPO_DIR/webapp/requirements.txt" 2>/dev/null \
        || python3 -m pip install -q --upgrade --break-system-packages -r "$REPO_DIR/webapp/requirements.txt"
}

# ---------------------------------------------------------------- the phone's camera
take_photo() {                                 # the same place and name as the Pi's camera photos, so the gallery has them
    have termux-camera-photo || { say "${Y}Needs the Termux:API app and: pkg install termux-api${N}"; return 1; }
    local day dir counter num ts file
    day=$(date +%Y-%m-%d); dir="$CAMERA_BASE_DIR/photos/$day"; mkdir -p "$dir"
    counter="$CAMERA_BASE_DIR/.photo_counter"; num=$(( $(cat "$counter" 2>/dev/null || echo 0) + 1 )); echo "$num" > "$counter"
    ts=$(date +%Y-%m-%d_%H-%M-%S); file="$dir/photo_${num}_${ts}.jpg"
    timeout 60 termux-camera-photo -c "${NEVET_PHOTO_CAMERA:-0}" "$file" </dev/null >/dev/null 2>&1
    if [ ! -s "$file" ]; then rm -f "$file"; log "photo: the camera didn't answer"; say "${R}The camera didn't take a photo (is Termux:API allowed to use it?)${N}"; return 1; fi
    python3 "$REPO_DIR/scripts/lib/record_capture.py" photo "$file" >/dev/null 2>&1 || true
    log "photo: $file"; say "${G}Saved${N} $file"
}

# ---------------------------------------------------------------- the supervisor (runs in the background)
supervise() {
    echo $$ > "$PIDFILE"
    local app=0 stopping=0 last_update last_photo now
    last_update=$(date +%s); last_photo=$(date +%s)
    stop_app() { [ "$app" -gt 0 ] && kill "$app" 2>/dev/null && wait "$app" 2>/dev/null; app=0; rm -f "$APPPID"; }
    trap 'stopping=1; stop_app; log "stopped"; rm -f "$PIDFILE"; exit 0' TERM INT HUP
    log "started (port $PORT, updates every ${UPDATE_MIN} min from $BRANCH)"
    [ "$UPDATE_MIN" -gt 0 ] 2>/dev/null && { update_extras >> "$LOG" 2>&1 & }
    while [ "$stopping" = 0 ]; do
        if [ "$app" = 0 ] || ! kill -0 "$app" 2>/dev/null; then
            [ "$app" != 0 ] && { log "the web app stopped; starting it again"; sleep 3; }
            (cd "$REPO_DIR/webapp" && exec python3 app.py) >> "$LOG" 2>&1 &
            app=$!; echo "$app" > "$APPPID"
        fi
        sleep 5 & wait $!
        now=$(date +%s)
        if [ "$UPDATE_MIN" -gt 0 ] 2>/dev/null && [ $((now - last_update)) -ge $((UPDATE_MIN * 60)) ]; then
            last_update=$now
            update_extras >> "$LOG" 2>&1
            if update_now; then log "restarting with the new version"; stop_app; fi
        fi
        if [ "$PHOTO_MIN" -gt 0 ] 2>/dev/null && [ $((now - last_photo)) -ge $((PHOTO_MIN * 60)) ]; then
            last_photo=$now; take_photo >/dev/null 2>&1 &
        fi
    done
}

start() {
    if alive "$PIDFILE"; then say "${G}Nevet is already running.${N}"; urls; return 0; fi
    have termux-wake-lock && termux-wake-lock 2>/dev/null       # (Android doesn't put it to sleep)
    nohup bash "$SELF" _supervise >/dev/null 2>&1 &
    say "Starting Nevet..."
    for _ in $(seq 1 40); do healthy && break; sleep 0.5; done
    if healthy; then say "${G}Nevet is running.${N}"; urls
    else say "${Y}Still starting (or it couldn't): see${N} nevet logs"; fi
}

stop() {
    if ! alive "$PIDFILE"; then say "Nevet isn't running."; rm -f "$PIDFILE"; return 0; fi
    kill "$(cat "$PIDFILE")" 2>/dev/null
    for _ in $(seq 1 20); do alive "$PIDFILE" || break; sleep 0.5; done
    alive "$APPPID" && kill "$(cat "$APPPID")" 2>/dev/null
    rm -f "$PIDFILE" "$APPPID"
    have termux-wake-unlock && termux-wake-unlock 2>/dev/null
    say "Nevet stopped."
}

status() {
    cd "$REPO_DIR" || return 1
    if alive "$PIDFILE"; then
        if healthy; then say "${G}● Nevet is running${N}"; else say "${Y}● Nevet is starting (or not answering yet)${N}"; fi
        urls
    else
        say "${R}○ Nevet is not running${N} (nevet start)"
    fi
    say "  Version:  $(git log -1 --format='%h %s' 2>/dev/null | cut -c1-70)"
    say "  Updates:  every ${UPDATE_MIN} min from GitHub's $BRANCH branch"
    [ -f "$HOME/.termux/boot/nevet" ] && say "  Starts with the phone (Termux:Boot)" || say "  Doesn't start with the phone (nevet boot on)"
    [ "$PHOTO_MIN" -gt 0 ] 2>/dev/null && say "  Garden photo every ${PHOTO_MIN} min with the phone's camera"
    say "  Data:     $(dirname "${FARM_DB:-$HOME/webapp/farm.db}")  ·  photos: $CAMERA_BASE_DIR"
}

boot() {
    local f="$HOME/.termux/boot/nevet"
    case "${1:-}" in
        on)
            mkdir -p "$HOME/.termux/boot"
            printf '#!%s\n# Nevet starts with the phone (Termux:Boot). Remove: nevet boot off\ntermux-wake-lock\nbash "%s" start\n' \
                "${PREFIX:-/usr}/bin/sh" "$SELF" > "$f"
            chmod +x "$f"
            say "${G}Nevet starts with the phone now.${N} (Install the Termux:Boot app from F-Droid and open it once.)" ;;
        off) rm -f "$f"; say "Nevet won't start with the phone." ;;
        *) [ -f "$f" ] && say "on" || say "off" ;;
    esac
}

backup() {                                     # one zip: safe copies of the databases (sqlite's own backup), settings, photos
    local dest base="$HOME/storage/shared"
    if [ ! -d "$base" ]; then
        have termux-setup-storage && { say "Allow Termux to use the phone's storage, then run nevet backup again."; termux-setup-storage; return 1; }
        base="$HOME"
    fi
    mkdir -p "$base/Nevet"
    dest="$base/Nevet/nevet-backup-$(date +%Y-%m-%d_%H-%M).zip"
    # (the Android app reads this same file: App settings > Bring a farm in)
    python3 - "$dest" "${FARM_DB:-$HOME/webapp/farm.db}" "$STATS_DB" "$REPO_DIR/.env" "$CAMERA_BASE_DIR" <<'PY' || { say "${R}The backup failed.${N}"; return 1; }
import datetime, json, os, sqlite3, sys, tempfile, zipfile
from pathlib import Path
dest, farm, stats, env, media = sys.argv[1:6]
with zipfile.ZipFile(dest + ".part", "w", zipfile.ZIP_DEFLATED) as z, tempfile.TemporaryDirectory() as tmp:
    z.writestr("nevet-backup.json", json.dumps({"made": datetime.datetime.now().isoformat(timespec="seconds"), "from": "termux"}))
    for src, name in ((farm, "farm.db"), (stats, "game_stats.db")):
        if os.path.exists(src):
            out = os.path.join(tmp, name)
            a, b = sqlite3.connect(src), sqlite3.connect(out)
            a.backup(b); b.close(); a.close()
            z.write(out, name)
    if os.path.exists(env):
        z.write(env, "env.txt")
    n = 0
    for kind in ("photos", "videos"):
        for f in sorted((Path(media) / kind).rglob("*")):
            if f.is_file():
                z.write(f, str(f.relative_to(media)), zipfile.ZIP_STORED); n += 1
os.replace(dest + ".part", dest)
print("  the farm, its settings and", n, "photos and videos")
PY
    say "${G}Backed up to${N} $dest"
}

case "${1:-status}" in
    start) start ;;
    stop) stop ;;
    restart) stop; start ;;
    status) status ;;
    url|urls) urls ;;
    open) if have termux-open-url; then termux-open-url "http://localhost:$PORT"; else say "http://localhost:$PORT"; fi ;;
    logs) tail -n 60 -F "$LOG" ;;
    update)
        update_extras
        update_now; rc=$?
        if [ $rc = 0 ]; then say "${G}Updated to the newest tested version.${N}"; alive "$PIDFILE" && { stop; start; }
        elif [ $rc = 1 ]; then say "Already the newest tested version."
        else say "${Y}Couldn't update (no internet, or local changes): see nevet logs${N}"; fi ;;
    boot) boot "${2:-}" ;;
    photo) take_photo ;;
    backup) backup ;;
    _supervise) supervise ;;
    help|-h|--help) sed -n '2,24p' "$SELF" | sed 's/^# \{0,1\}//' ;;
    *) say "usage: nevet start|stop|restart|status|open|url|logs|update|boot on|off|photo|backup"; exit 2 ;;
esac
