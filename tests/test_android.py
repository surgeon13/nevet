"""The Android app's Python side (android/app/src/main/python/nevet_main.py): it starts the bundled Nevet, follows the
tested versions on GitHub (a pretend one here), goes back when a version can't start, and moves farms in and out."""
import http.server
import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "android/app/src/main/python"))
import nevet_main as nm  # noqa: E402


def make_zip(path, files, top=""):
    with zipfile.ZipFile(path, "w") as z:
        for name, body in files.items():
            z.writestr(top + name, body)
    return path


def copy_of(commit, when, app="x = 1\n", needs="flask>=3.0\nwaitress>=2.1\n"):
    return {"VERSION": json.dumps({"commit": commit, "time": when}), "webapp/app.py": app, "webapp/requirements.txt": needs}


def bundle(path):
    """The real webapp, packed by the script the app's build uses."""
    subprocess.run([sys.executable, str(REPO / "android/bundle.py"), str(path)], check=True, capture_output=True)
    return path


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A pretend GitHub: gh.sha, gh.date and gh.files are what `stable` holds."""
    class GH(http.server.BaseHTTPRequestHandler):
        sha, date, files, gets = "b" * 40, "2026-01-01T00:00:00Z", {}, 0

        def do_GET(self):
            if "/branches/" in self.path:
                body = json.dumps({"commit": {"sha": GH.sha, "commit": {"committer": {"date": GH.date}}}}).encode()
            else:
                GH.gets += 1
                body = make_zip(tmp_path / "gh.zip", GH.files, "nevet-x/").read_bytes()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GH)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(nm, "API", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(nm, "CODELOAD", f"http://127.0.0.1:{srv.server_port}")
    yield GH
    srv.shutdown()


def test_bundled_copy_updates_and_going_back(tmp_path, github):
    box = nm.Box(tmp_path / "app")
    b = make_zip(tmp_path / "b.zip", copy_of("a" * 40, 100))
    nm.install_bundled(box, b, "1.0")
    assert nm.choose(box)[0] == "a" * 40
    github.files = {**copy_of("ignored", 0, "x = 2\n"), "docs/secret.md": "not needed"}
    assert nm.check_update(box, "1.0") == "ready"
    assert nm.choose(box)[0] == "b" * 40                                    # the newest one runs
    assert not (box.code / ("b" * 40) / "docs").exists()
    assert nm.check_update(box, "1.0") == "current" and github.gets == 1
    box.write("trying", {"commit": "b" * 40, "times": 3})                   # it never came up: back to the one before
    assert nm.choose(box)[0] == "a" * 40
    assert nm.check_update(box, "1.0") == "current"                         # (and it isn't fetched again)
    github.sha, github.date = "c" * 40, "2026-02-01T00:00:00Z"
    github.files = copy_of("x", 0, needs="flask\nwaitress\nnumpy\n")
    assert nm.check_update(box, "1.0") == "needs_app" and box.read("status")["new_app"]
    github.files = {"README.md": "no Nevet in here"}
    assert nm.check_update(box, "1.0") == "error"
    assert len(nm.versions(box)) == 1 and not list(box.cache.iterdir())


def test_a_zip_cannot_write_outside(tmp_path):
    bad = make_zip(tmp_path / "bad.zip", {"photos/../../../out.txt": "x"})
    with pytest.raises(ValueError):
        nm.unpack(bad, tmp_path / "in")
    assert not (tmp_path.parent / "out.txt").exists()


def test_a_bad_backup_changes_nothing(tmp_path):
    box = nm.Box(tmp_path / "app")
    box.farm.write_bytes(b"my farm")
    for files in ({"farm.db": "not a database"}, {"other.txt": "x"}):
        make_zip(box.incoming, files)
        r = nm.take_import(box)
        assert r["ok"] is False and r["error"]
        assert box.farm.read_bytes() == b"my farm" and not box.incoming.exists()
    box.incoming.write_text("no zip")
    assert nm.take_import(box)["ok"] is False


def test_port_already_taken():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    assert nm.pick_port(port, "127.0.0.1") > port
    s.close()


def _start(root, b, **opt):
    """The app's own process, as on the phone."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FARM_DB", "STATS_DB", "CAMERA", "WEBAPP", "NEVET"))}
    code = f"import sys; sys.path.insert(0, {str(REPO / 'android/app/src/main/python')!r}); import nevet_main as n; n.run(*sys.argv[1:])"
    opts = json.dumps({"port": 18200, "wifi": False, "updates": False, "device": "Test phone", **opt})
    st = root / "state/status.json"
    st.unlink(missing_ok=True)
    p = subprocess.Popen([sys.executable, "-c", code, str(root), str(b), "1.0.0", opts], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(150):
        try:
            s = json.loads(st.read_text())
            if s.get("state") in ("running", "failed", "restarting"):
                return p, s
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    p.kill()
    raise AssertionError("never started")


def _get(port, path, key=None, method="GET"):
    h = {"X-Nevet-App": key} if key else {}
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=h, method=method), timeout=20) as r:
        return r.read()


def test_nevet_runs_in_the_app_and_a_farm_moves(tmp_path):
    b, root = bundle(tmp_path / "webapp.zip"), tmp_path / "app"
    p, s = _start(root, b)
    try:
        assert s["state"] == "running", s
        port, key = s["port"], (root / "state/key").read_text()
        assert _get(port, "/healthz") == b"ok" and b"Nevet" in _get(port, "/login")
        with pytest.raises(urllib.error.HTTPError) as e:                    # the controls need the app's key
            _get(port, "/_app/backup")
        assert e.value.code == 404
        conn = sqlite3.connect(root / "data/farm.db")
        conn.execute("INSERT INTO growers (name, joined_at) VALUES ('Mover', '2026-01-01')")
        conn.commit()
        conn.close()
        (root / "media/photos").mkdir(parents=True, exist_ok=True)
        (root / "media/photos/leaf.jpg").write_bytes(b"jpg")
        assert json.loads(_get(port, "/_app/status", key))["idle"] >= 0
        saved = _get(port, "/_app/backup", key)
        _get(port, "/_app/restart", key, "POST")
        assert p.wait(15) == 0                                              # (the app starts it again)
    finally:
        p.kill()
    other = tmp_path / "other"                                              # another phone takes the farm in
    other.mkdir()
    (other / "import.zip").write_bytes(saved)
    p, s = _start(other, b)
    try:
        assert s["state"] == "running" and s["imported"]["ok"] and s["imported"]["heroes"] >= 1, s
        assert (other / "media/photos/leaf.jpg").read_bytes() == b"jpg"
        conn = sqlite3.connect(other / "data/farm.db")
        assert conn.execute("SELECT COUNT(*) FROM growers WHERE name = 'Mover'").fetchone()[0] == 1
        conn.close()
    finally:
        p.send_signal(signal.SIGKILL)


def test_a_version_that_cannot_start_is_set_aside(tmp_path):
    b, root = bundle(tmp_path / "webapp.zip"), tmp_path / "app"
    box = nm.Box(root)
    nm.unpack(make_zip(tmp_path / "broken.zip", copy_of("d" * 40, 9999999999, "raise RuntimeError('broken')\n")), box.code / ("d" * 40))
    p, s = _start(root, b)
    # (the first start of a new app looks at both: the newer one is broken)
    assert s["state"] == "restarting" and p.wait(10) == 3 and "broken" in s["error"]
    p, s = _start(root, b)
    p.kill()
    assert s["state"] == "running" and s["commit"] != "d" * 7


def test_home_screen_app(member, guest):
    m = guest.get("/manifest.webmanifest")
    assert m.mimetype == "application/manifest+json" and m.get_json()["display"] == "standalone"
    for icon in m.get_json()["icons"]:
        assert guest.get(icon["src"]).status_code == 200
    assert "__VERSION__" not in guest.get("/sw.js").get_data(as_text=True)
    assert "Can't reach Nevet" in guest.get("/offline").get_data(as_text=True)
    for path in ("/", "/farm", "/login"):
        assert 'rel="manifest"' in guest.get(path, follow_redirects=True).get_data(as_text=True)
    assert "nevet.apk" in member.get("/settings").get_data(as_text=True)
    inside = member.get("/settings", headers={"User-Agent": "Mozilla/5.0 NevetApp/1.0.0"}).get_data(as_text=True)
    assert "nevet-app://settings" in inside and "nevet.apk" not in inside
