"""Nevet on an Android phone (termux/): the installer sets everything up from a git repo, and `nevet` starts the web app,
keeps it running (it comes back if it stops), follows the tested branch and stops cleanly. Run here on Linux, in a
throwaway home, the way Termux runs it on the phone (the termux-* extras are simply skipped)."""
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytest.importorskip("waitress", reason="the phone runs the app with waitress")
if not shutil.which("git"):
    pytest.skip("needs git", allow_module_level=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True,
                   capture_output=True, text=True)


def answers(port):
    try:
        return urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2).status == 200
    except Exception:
        return False


@pytest.fixture
def phone(tmp_path):
    """A 'GitHub' to install from (this tree, on a stable branch) and an empty phone home."""
    src = tmp_path / "github"
    shutil.copytree(ROOT, src, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.db", ".env",
                                                             "node_modules", ".flask_secret"))
    git("init", "-q", "-b", "stable", cwd=src)
    git("add", "-A", cwd=src)
    git("commit", "-qm", "stable", cwd=src)
    home = tmp_path / "home"
    home.mkdir()
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FARM_DB", "STATS_DB", "CAMERA_BASE_DIR", "WEBAPP_",
                                                                         "NEVET_"))}
    synth = tmp_path / "acid"                     # a companion repo (the party synth's engine), served from 'GitHub' too
    (synth / "engine").mkdir(parents=True)
    (synth / "engine" / "acid-engine.js").write_text("window.AcidEngine = {};\n")
    git("init", "-q", "-b", "main", cwd=synth)
    git("add", "-A", cwd=synth)
    git("commit", "-qm", "engine", cwd=synth)
    conf = tmp_path / "extra_repos.conf"
    conf.write_text(f"acid  file://{synth}  main\n")
    env.update(HOME=str(home), PREFIX=str(home / "usr"), NEVET_REPO=str(src), NEVET_PORT=str(port), NEVET_EXTRAS_CONF=str(conf))
    nevet = home / "usr" / "bin" / "nevet"
    yield {"src": src, "home": home, "port": port, "env": env, "nevet": nevet}
    if nevet.exists():
        subprocess.run([str(nevet), "stop"], env=env, capture_output=True, timeout=30)


def run(phone, *args, timeout=60):
    return subprocess.run([str(phone["nevet"]), *args], env=phone["env"], capture_output=True, text=True,
                          timeout=timeout)


def test_install_start_restart_update_stop(phone):
    r = subprocess.run(["bash", str(ROOT / "termux" / "install.sh")], env=phone["env"], capture_output=True, text=True,
                       timeout=300, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    home, port = phone["home"], phone["port"]
    assert "Nevet is running" in r.stdout and answers(port), r.stdout + r.stderr
    env_file = (home / "nevet" / ".env").read_text()
    assert "WEBAPP_API_KEY=changeme" not in env_file and "WEBAPP_API_KEY=" in env_file       # its own key
    assert (home / "webapp" / "farm.db").exists() and (home / "webapp" / ".flask_secret").exists()
    assert "running" in run(phone, "status").stdout

    # the web app stops: it comes back by itself
    pid = int((home / ".nevet" / "webapp.pid").read_text())
    os.kill(pid, 15)
    deadline = time.time() + 30
    while time.time() < deadline and not (answers(port) and int((home / ".nevet" / "webapp.pid").read_text()) != pid):
        time.sleep(0.5)
    assert answers(port), "the web app didn't come back"

    # a new tested version on GitHub: `nevet update` gets it and restarts (and the synth's engine comes along)
    out = run(phone, "update").stdout
    assert "Already" in out and (home / "nevet-extras" / "acid" / "engine" / "acid-engine.js").exists(), out
    (phone["src"] / "NEWS.txt").write_text("new\n")
    git("add", "-A", cwd=phone["src"])
    git("commit", "-qm", "a newer stable", cwd=phone["src"])
    out = run(phone, "update").stdout
    assert "Updated" in out and (home / "nevet" / "NEWS.txt").exists() and answers(port), out

    # running the installer again is an update, and keeps the settings
    r = subprocess.run(["bash", str(ROOT / "termux" / "install.sh")], env=phone["env"], capture_output=True, text=True,
                       timeout=300, stdin=subprocess.DEVNULL)
    assert r.returncode == 0 and (home / "nevet" / ".env").read_text() == env_file, r.stdout + r.stderr

    assert "starts with the phone" in run(phone, "boot", "on").stdout and (home / ".termux" / "boot" / "nevet").exists()
    run(phone, "boot", "off")
    assert not (home / ".termux" / "boot" / "nevet").exists()
    assert "Backed up" in run(phone, "backup").stdout

    assert "stopped" in run(phone, "stop").stdout
    assert not answers(port) and "not running" in run(phone, "status").stdout
