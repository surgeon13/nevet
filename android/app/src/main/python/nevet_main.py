"""Nevet inside the Android app: the same Flask app as on the Pi, served by waitress, from this phone.

The app's Kotlin side (android/app/src/main/java) starts this in a process of its own and calls run(). Everything
that isn't Android itself is here, in plain Python, so it's tested like the rest of Nevet (tests/test_android.py):

- The code. The app comes with a copy of Nevet (webapp.zip); newer tested versions come from GitHub's `stable` branch,
  the same one the Pi follows. Each lives in code/<commit>/ with a VERSION file. The newest runs; one that can't start
  is set aside and the one before it runs instead.
- The data. data/ (farm.db, game_stats.db, env, the session key), media/ (photos, videos, logs), extras/ (the synth).
  Updating the app or Nevet never touches them.
- Backups: one zip with the databases, settings and photos. `nevet backup` in Termux makes the same one, and putting
  one in moves the farm over (what was there is kept in data/before-import-...).
- A few controls for the app only (/_app/...): from the phone itself, with a key only the app can read.
"""
import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

REPO = "surgeon13/nevet"
BRANCH = "stable"
API = os.environ.get("NEVET_GITHUB_API", "https://api.github.com")
CODELOAD = os.environ.get("NEVET_GITHUB_ZIP", "https://codeload.github.com")
PACKAGES = {"flask", "waitress"}         # what the app carries; a Nevet that needs more needs a newer app
KEEP = ("webapp/", "config/extra_repos.conf", "CHANGELOG.md", "android/VERSION")      # what a copy of Nevet needs to run
MAX_ZIP = 80 * 1024 * 1024
UPDATE_EVERY = 30 * 60                   # like Termux: look for a new tested version every half hour...
IDLE = 10 * 60                           # ...and change to it when nobody has used Nevet for ten minutes
SKIP_ENV = ("NEVET_PORT", "NEVET_UPDATE_", "NEVET_PHOTO_", "CAMERA_BASE_DIR", "FARM_DB", "STATS_DB", "NEVET_EXTRAS_")
log = logging.getLogger("nevet.android")


class Box:
    """Where everything is, under the app's own folder."""

    def __init__(self, root):
        self.root = Path(root)
        self.data, self.media, self.extras = self.root / "data", self.root / "media", self.root / "extras"
        self.code, self.state, self.cache = self.root / "code", self.root / "state", self.root / "cache"
        self.farm, self.stats, self.env = self.data / "farm.db", self.data / "game_stats.db", self.data / "env"
        self.status, self.key = self.state / "status.json", self.state / "key"
        self.incoming = self.root / "import.zip"          # (a backup to put in, copied here by the app)
        for d in (self.data, self.media, self.extras, self.code, self.state, self.cache):
            d.mkdir(parents=True, exist_ok=True)

    def read(self, name, default=None):
        try:
            return json.loads((self.state / f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {} if default is None else default

    def write(self, name, value):
        tmp = self.state / f"{name}.json.tmp"
        tmp.write_text(json.dumps(value), encoding="utf-8")
        os.replace(tmp, self.state / f"{name}.json")

    def say(self, **kw):
        """What the app shows (state: starting, running, restarting, failed; port, pid, commit, and what happened)."""
        s = self.read("status")
        s.update(kw, pid=os.getpid(), at=time.time())
        self.write("status", s)
        return s


# ---------------------------------------------------------------- the code
def _inside(root, name):
    """The path of a zip's entry under root, or None if it would land outside it."""
    if not name or name.startswith(("/", "\\")) or "\\" in name or ":" in name:
        return None
    full = (root / name).resolve()
    return full if str(full).startswith(str(root.resolve()) + os.sep) else None


def unpack(zip_path, dest, strip=False, keep=None):
    """A zip into a folder: only files that belong under it, only the wanted ones; strip drops GitHub's top folder."""
    n = 0
    with zipfile.ZipFile(zip_path) as z:
        for item in z.infolist():
            name = item.filename.split("/", 1)[1] if strip and "/" in item.filename else item.filename
            if item.is_dir() or not name or (keep and not name.startswith(keep)):
                continue
            path = _inside(dest, name)
            if path is None:
                raise ValueError(f"a file outside its folder: {item.filename}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, open(path, "wb") as out:
                shutil.copyfileobj(src, out)
            n += 1
    return n


def _version_of(folder):
    try:
        v = json.loads((folder / "VERSION").read_text(encoding="utf-8"))
        return v if v.get("commit") and (folder / "webapp" / "app.py").is_file() else None
    except (OSError, ValueError, AttributeError):
        return None


def _settle(tmp, box, version):
    """A freshly unpacked copy becomes code/<commit>/ (all at once: a half-written copy is never there)."""
    (tmp / "VERSION").write_text(json.dumps(version), encoding="utf-8")
    if not _version_of(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("this isn't a copy of Nevet")
    final = box.code / version["commit"]
    if final.exists():
        shutil.rmtree(final, ignore_errors=True)
    os.replace(tmp, final)
    return final


def install_bundled(box, bundle, app_version):
    """The copy that came with the app, the first time and after each app update."""
    if not bundle or not Path(bundle).is_file():
        return None
    with zipfile.ZipFile(bundle) as z:
        version = json.loads(z.read("VERSION"))
    known = box.read("app")
    if known.get("version") != app_version:
        box.write("bad", [])                          # (a new app: every version gets another chance)
        box.write("app", {"version": app_version})
        box.say(new_app=False)
    elif versions(box):
        return None                                   # (already looked at, at this app's first start)
    if _version_of(box.code / version["commit"]):
        return None
    tmp = Path(tempfile.mkdtemp(prefix="bundle-", dir=box.cache))
    unpack(bundle, tmp, keep=KEEP)
    return _settle(tmp, box, version)


def versions(box):
    """The copies of Nevet here that can run, newest first."""
    bad = set(box.read("bad", []))
    out = []
    for folder in box.code.iterdir():
        v = _version_of(folder) if folder.is_dir() else None
        if v and v["commit"] not in bad:
            out.append((v.get("time") or 0, v["commit"], folder))
    return sorted(out, reverse=True)


def set_aside(box, commit):
    """This version can't start here: don't use it again (unless it's the only one)."""
    if len(versions(box)) < 2:
        return False
    box.write("bad", sorted(set(box.read("bad", [])) | {commit}))
    return True


def choose(box):
    """The version to run: the newest, unless it never came up the last three times."""
    for when, commit, folder in versions(box):
        t = box.read("trying")
        if t.get("commit") == commit and t.get("times", 0) >= 3 and set_aside(box, commit):
            continue
        box.write("trying", {"commit": commit, "times": t.get("times", 0) + 1 if t.get("commit") == commit else 1})
        for _, other, old in versions(box)[2:]:       # (this one and the one before it are enough)
            if other != commit:
                shutil.rmtree(old, ignore_errors=True)
        return commit, folder
    raise RuntimeError("There's no copy of Nevet here to run. Install the app again.")


# ---------------------------------------------------------------- updates from GitHub
def _open(url, timeout=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Nevet-Android", "Accept": "*/*"}), timeout=timeout)


def _branch(repo, branch):
    with _open(f"{API}/repos/{repo}/branches/{branch}") as r:
        c = json.load(r)["commit"]
    when = c["commit"]["committer"]["date"].replace("Z", "+00:00")
    return c["sha"], int(datetime.fromisoformat(when).timestamp())


def _download(repo, sha, box):
    path = Path(tempfile.mkstemp(prefix="get-", suffix=".zip", dir=box.cache)[1])
    with _open(f"{CODELOAD}/{repo}/zip/{sha}", timeout=120) as r, open(path, "wb") as out:
        size = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                return path
            size += len(chunk)
            if size > MAX_ZIP:
                raise ValueError("the download is far too big")
            out.write(chunk)


def _needs(folder):
    """The Python packages a copy of Nevet asks for."""
    try:
        lines = (folder / "webapp" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    names = (re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", ln) for ln in lines if not ln.lstrip().startswith(("#", "-")))
    return {m.group(1).lower().replace("_", "-") for m in names if m}


def _app_newer(folder, app_version):
    """Is there a newer Android app than this one (android/VERSION in the new code)?"""
    num = lambda s: tuple(int(x) for x in re.findall(r"\d+", s or "")[:3])
    try:
        return num((folder / "android" / "VERSION").read_text()) > num(app_version)
    except OSError:
        return False


def check_update(box, app_version=""):
    """Look for a newer tested Nevet and fetch it. "ready" (it runs from the next start), "current", "needs_app" or
    "error"."""
    zip_path = tmp = None
    try:
        sha, when = _branch(REPO, BRANCH)
        have = versions(box)
        if sha in box.read("bad", []) or (have and (have[0][1] == sha or have[0][0] >= when)):
            result = "current"
        else:
            zip_path = _download(REPO, sha, box)
            tmp = Path(tempfile.mkdtemp(prefix="new-", dir=box.cache))
            unpack(zip_path, tmp, strip=True, keep=KEEP)
            newer_app = _app_newer(tmp, app_version)
            if _needs(tmp) - PACKAGES:
                result = "needs_app"
            else:
                _settle(tmp, box, {"commit": sha, "time": when, "branch": BRANCH, "repo": REPO})
                result = "ready"
            box.say(new_app=newer_app or result == "needs_app")
        box.say(update=result, update_at=time.time(), update_error="")
    except Exception as e:                            # (no internet, GitHub busy: next time)
        result = "error"
        box.say(update=result, update_at=time.time(), update_error=str(e)[:200])
    finally:
        if zip_path:
            zip_path.unlink(missing_ok=True)
        if tmp and tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return result


def update_extras(box, code):
    """The companion repos Nevet serves (config/extra_repos.conf: the party synth), kept up to date the same way."""
    done = box.read("extras")
    try:
        lines = (code / "config" / "extra_repos.conf").read_text(encoding="utf-8").splitlines()
    except OSError:
        return done
    for line in lines:
        parts = line.split()
        m = re.match(r"https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?$", parts[1]) if len(parts) > 1 and not line.startswith("#") else None
        if not m or not re.fullmatch(r"[a-z0-9_-]+", parts[0]):
            continue
        name, zip_path, tmp = parts[0], None, None
        try:
            sha, _ = _branch(m.group(1), parts[2] if len(parts) > 2 else "main")
            if done.get(name) == sha and (box.extras / name).is_dir():
                continue
            zip_path = _download(m.group(1), sha, box)
            tmp = Path(tempfile.mkdtemp(prefix="extra-", dir=box.cache))
            unpack(zip_path, tmp, strip=True)
            shutil.rmtree(box.extras / name, ignore_errors=True)
            os.replace(tmp, box.extras / name)
            done[name] = sha
            box.write("extras", done)
        except Exception as e:
            log.info("extra %s: %s", name, e)
        finally:
            if zip_path:
                zip_path.unlink(missing_ok=True)
            if tmp and tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
    return done


# ---------------------------------------------------------------- backups
def backup(box, out):
    """The whole farm in one zip: the databases (sqlite's own safe copy), the settings, photos and videos."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("nevet-backup.json", json.dumps({"made": datetime.now().isoformat(timespec="seconds"), "from": "android"}))
        for db in (box.farm, box.stats):
            if db.is_file():
                tmp = box.cache / f"copy-{secrets.token_hex(4)}.db"
                a, b = sqlite3.connect(db), sqlite3.connect(tmp)
                try:
                    a.backup(b)
                finally:
                    b.close()
                    a.close()
                z.write(tmp, db.name)
                tmp.unlink(missing_ok=True)
        if box.env.is_file():
            z.write(box.env, "env.txt")
        for kind in ("photos", "videos"):
            for f in sorted((box.media / kind).rglob("*")):
                if f.is_file():
                    z.write(f, str(f.relative_to(box.media)), zipfile.ZIP_STORED)


def _farm_ok(path):
    """Is this file really a Nevet farm? Returns how many heroes it has, or raises."""
    with open(path, "rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise ValueError("farm.db in it isn't a database")
    conn = sqlite3.connect(path)
    try:
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("farm.db in it is damaged")
        return conn.execute("SELECT COUNT(*) FROM growers").fetchone()[0]
    except sqlite3.DatabaseError:
        raise ValueError("farm.db in it isn't a Nevet farm")
    finally:
        conn.close()


def _env_lines(path):
    out = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and re.fullmatch(r"\s*(export\s+)?[A-Z][A-Z0-9_]*\s*", k):
                out[k.replace("export ", "").strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def take_import(box):
    """A backup the app put at import.zip becomes this phone's farm. What was here moves to data/before-import-...;
    if anything is wrong with the backup, nothing changes. Returns what happened, or None if there wasn't one."""
    if not box.incoming.is_file():
        return None
    tmp = Path(tempfile.mkdtemp(prefix="import-", dir=box.cache))
    try:
        unpack(box.incoming, tmp, keep=("farm.db", "game_stats.db", "env.txt", "photos/", "videos/"))
        if not (tmp / "farm.db").is_file():
            raise ValueError("there's no farm.db in this file. Is it a Nevet backup?")
        heroes = _farm_ok(tmp / "farm.db")
        old = box.data / f"before-import-{datetime.now():%Y-%m-%d_%H-%M-%S}"
        old.mkdir()
        for f in list(box.data.glob("farm.db*")) + (list(box.data.glob("game_stats.db*")) if (tmp / "game_stats.db").is_file() else []):
            os.replace(f, old / f.name)
        for name in ("farm.db", "game_stats.db"):
            if (tmp / name).is_file():
                os.replace(tmp / name, box.data / name)
        env = {k: v for k, v in _env_lines(tmp / "env.txt").items() if not k.startswith(SKIP_ENV)}
        if env:
            if box.env.is_file():
                shutil.copy2(box.env, old / "env")
            _write_env(box, {**_env_lines(box.env), **env})
        photos = 0
        for kind in ("photos", "videos"):
            for f in (tmp / kind).rglob("*") if (tmp / kind).is_dir() else ():
                if f.is_file():
                    dest = box.media / f.relative_to(tmp)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(f, dest)
                    photos += 1
        result = {"ok": True, "heroes": heroes, "photos": photos, "at": time.time()}
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        result = {"ok": False, "error": "This isn't a zip file." if isinstance(e, zipfile.BadZipFile) else str(e), "at": time.time()}
    finally:
        box.incoming.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
    box.say(imported=result)
    return result


# ---------------------------------------------------------------- settings
def _write_env(box, env):
    fd = os.open(box.env, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("# Nevet's settings on this phone (see config/.env.example for all of them)\n")
        f.writelines(f"{k}={v}\n" for k, v in env.items())


def settings(box, options):
    """The environment Nevet reads its settings from: the phone's own (data/env), then where things are."""
    env = _env_lines(box.env)
    if not env.get("WEBAPP_API_KEY"):
        env = {"WEBAPP_API_KEY": secrets.token_urlsafe(24), "WEBAPP_OPEN_SIGNUP": "true", **env}
        _write_env(box, env)
    env.update(HOME=str(box.root), FARM_DB=str(box.farm), STATS_DB=str(box.stats), CAMERA_BASE_DIR=str(box.media),
               NEVET_EXTRAS_DIR=str(box.extras), TMPDIR=str(box.cache), NEVET_DEVICE=options.get("device") or "Android phone (Nevet app)")
    env.pop("NEVET_EXTRAS_CONF", None)
    return env


def pick_port(first, host, tries=20):
    """The first free port from `first` on (8000 is taken when Nevet also runs in Termux)."""
    for port in range(first, first + tries):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
            return port
        except OSError:
            continue
        finally:
            s.close()
    raise RuntimeError(f"Ports {first} to {first + tries - 1} are all in use.")


# ---------------------------------------------------------------- the app's own controls
class Controls:
    """Wraps Nevet: notes when it was last used, and answers /_app/... for the app itself: only from this phone, only
    with the key in state/key (the app's private folder)."""

    def __init__(self, app, box, key, app_version, restart):
        self.app, self.box, self.key, self.app_version, self.restart = app, box, key, app_version, restart
        self.used = time.time()

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if not path.startswith("/_app/"):
            if path != "/healthz":
                self.used = time.time()
            return self.app(environ, start_response)
        mine = environ.get("REMOTE_ADDR") in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
        if not mine or not hmac.compare_digest(environ.get("HTTP_X_NEVET_APP", "").encode(), self.key.encode()):
            return self._answer(start_response, "404 Not Found", {"error": "not found"})
        what, post = path[6:], environ.get("REQUEST_METHOD") == "POST"
        if what == "status":
            return self._answer(start_response, "200 OK", {**self.box.read("status"), "idle": round(time.time() - self.used, 1)})
        if what == "update" and post:
            result = check_update(self.box, self.app_version)
            if result == "ready":
                self.restart("a new version")
            return self._answer(start_response, "200 OK", {"update": result, "error": self.box.read("status").get("update_error", "")})
        if what == "restart" and post:
            self.restart("asked to")
            return self._answer(start_response, "200 OK", {"ok": True})
        if what == "backup":
            path = self.box.cache / f"backup-{secrets.token_hex(4)}.zip"
            backup(self.box, path)
            f = open(path, "rb")
            path.unlink()                             # (gone from the folder; still readable until it's sent)
            start_response("200 OK", [("Content-Type", "application/zip"), ("Content-Length", str(os.fstat(f.fileno()).st_size))])
            return iter(lambda: f.read(256 * 1024), b"")
        return self._answer(start_response, "404 Not Found", {"error": "not found"})

    @staticmethod
    def _answer(start_response, status, body):
        raw = json.dumps(body).encode()
        start_response(status, [("Content-Type", "application/json"), ("Content-Length", str(len(raw)))])
        return [raw]


def _key(box):
    try:
        k = box.key.read_text().strip()
        if len(k) >= 32:
            return k
    except OSError:
        pass
    k = secrets.token_hex(32)
    fd = os.open(box.key, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(k)
    return k


# ---------------------------------------------------------------- start
def _load(folder):
    """The Flask app of a copy of Nevet."""
    web = str(folder / "webapp")
    sys.path.insert(0, web)
    os.chdir(web)
    import app as nevet
    return nevet


def run(root, bundle="", app_version="", options="{}", leave=os._exit):
    """Start Nevet and serve it until the process ends. options: {"port", "wifi", "updates", "device"}."""
    box, opt = Box(root), json.loads(options or "{}")
    for f in box.cache.iterdir():                     # (leftovers of a start that was cut short)
        shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
    tempfile.tempdir = str(box.cache)
    box.say(state="starting", port=None, error="", commit="")
    commit = None
    try:
        install_bundled(box, bundle, app_version)
        take_import(box)
        os.environ.update(settings(box, opt))
        commit, folder = choose(box)
        nevet = _load(folder)
        from waitress.server import create_server
        host = "0.0.0.0" if opt.get("wifi", True) else "127.0.0.1"
        port = pick_port(int(opt.get("port") or 8000), host)

        def restart(why):
            box.say(state="restarting", why=why)

            def go():
                time.sleep(0.8)                       # (let the answer out first)
                stop(nevet)
                leave(0)
            threading.Thread(target=go, daemon=True).start()

        controls = Controls(nevet.app, box, _key(box), app_version, restart)
        server = create_server(controls, host=host, port=port, threads=6, channel_timeout=60, ident="nevet")
    except BaseException as e:                        # (this version can't start: the one before it, if there is one)
        log.error("Nevet can't start: %s", traceback.format_exc())
        again = bool(commit) and set_aside(box, commit)
        box.say(state="restarting" if again else "failed", error=f"{type(e).__name__}: {e}"[:400], trace=traceback.format_exc()[-3000:])
        if again:
            leave(3)
        return "failed"

    def settled():
        time.sleep(8)
        box.write("trying", {})                       # (it's up and stays up)

    def follow():
        time.sleep(20)
        update_extras(box, folder)
        while opt.get("updates", True):
            if check_update(box, app_version) == "ready":
                while time.time() - controls.used < IDLE:
                    time.sleep(30)
                return restart("a new version")
            time.sleep(UPDATE_EVERY)
            update_extras(box, folder)

    threading.Thread(target=settled, daemon=True).start()
    threading.Thread(target=follow, daemon=True).start()
    v = _version_of(folder)
    box.say(state="running", port=port, wifi=host == "0.0.0.0", commit=commit[:7], version_time=v.get("time"), started=time.time(), error="", trace="")
    server.run()
    return "stopped"


def stop(nevet=None):
    """Save what's only in memory (the traffic counts)."""
    nevet = nevet or sys.modules.get("app")
    try:
        nevet.traffic_counter.flush()
    except Exception:
        pass
