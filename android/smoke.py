#!/usr/bin/env python3
"""Try the built app on an emulator (the GitHub workflow runs this): does Nevet start in it, do its pages show, does it
come back after its process is killed and after an app update? Screenshots go to OUT. Usage: smoke.py APK OUT [TRY]
(TRY: a folder with newer.apk, nevet-app.json and public.apk, to let the app update itself with)."""
import http.cookiejar
import http.server
import json
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import websocket                                  # (websocket-client)

APP = "farm.nevet.app"
PORT = 18000
URL = f"http://127.0.0.1:{PORT}"
apk, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)


def adb(*a, check=True, raw=False):
    r = subprocess.run(["adb", *a], capture_output=True, timeout=300)
    if check and r.returncode:
        raise RuntimeError(f"adb {' '.join(a)}: {r.stdout.decode()[-300:]} {r.stderr.decode()[-300:]}")
    return r.stdout if raw else r.stdout.decode(errors="replace")


def shot(name):
    (out / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", raw=True))


def wait(what, test, seconds):
    t = time.time()
    while time.time() - t < seconds:
        try:
            v = test()
            if v:
                print(f"ok  {what} ({time.time() - t:.0f} s)", flush=True)
                return v
        except (OSError, RuntimeError, ValueError, KeyError, IndexError, websocket.WebSocketException):
            pass
        time.sleep(1.5)
    raise AssertionError(f"{what}: not within {seconds} s")


def up():
    return urllib.request.urlopen(f"{URL}/healthz", timeout=5).read() == b"ok"


def js(code):
    """Run a line in the page the app shows (an emulator lets its WebViews be looked into)."""
    pid = adb("shell", "pidof", APP).split()[0]
    adb("forward", "tcp:19222", f"localabstract:webview_devtools_remote_{pid}")
    page = [p for p in json.load(urllib.request.urlopen("http://127.0.0.1:19222/json", timeout=10)) if p["type"] == "page"][0]
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60, suppress_origin=True)
    try:
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                            "params": {"expression": code, "awaitPromise": True, "returnByValue": True, "userGesture": True}}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == 1:
                return m["result"]["result"].get("value")
    finally:
        ws.close()


def go(path):
    js(f"location.href = {path!r}")
    time.sleep(3)
    wait(f"{path} shows", lambda: js("document.readyState") == "complete", 60)


def make_hero():
    jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    page = jar.open(f"{URL}/register").read().decode()
    data = {"_csrf": re.search(r'name="_csrf" value="([^"]+)"', page)[1], "name": "Sprout", "password": "green-beans", "confirm": "green-beans"}
    r = jar.open(f"{URL}/register", urllib.parse.urlencode(data).encode())
    assert "Sprout" in r.read().decode(), "no account was made"


def main():
    adb("install", "-r", apk)
    adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS", check=False)
    adb("forward", f"tcp:{PORT}", "tcp:8000")
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    time.sleep(3)
    shot("1-waking-up")
    wait("Nevet answers in the app", up, 300)
    make_hero()
    wait("the page shows", lambda: "127.0.0.1" in js("location.href") and js("document.readyState") == "complete", 90)
    go("/login")
    time.sleep(4)
    shot("2-login")
    js("""(async () => { const c = document.querySelector('[name=_csrf]').value;
          await fetch('/login', {method: 'POST', body: new URLSearchParams({_csrf: c, name: 'Sprout', password: 'green-beans'})}); })()""")
    go("/")
    time.sleep(8)
    shot("3-home")
    assert js("document.cookie !== undefined && !location.pathname.startsWith('/login')"), "the login didn't hold"
    go("/farm")
    time.sleep(25)
    shot("4-farm")
    go("/settings")
    js("(document.getElementById('phone') || document.body).scrollIntoView()")
    time.sleep(2)
    shot("5-nevet-settings")
    js("""(() => { const a = document.createElement('a'); a.download = 'smoke.txt';
          a.href = URL.createObjectURL(new Blob(['hello'], {type: 'text/plain'})); a.click(); })()""")
    wait("a file made by a page is saved", lambda: "smoke.txt" in adb("shell", "ls", "/sdcard/Download/"), 20)
    js("location.href = 'nevet-app://settings'")
    time.sleep(4)
    shot("6-app-settings")
    assert "SettingsActivity" in adb("shell", "dumpsys", "activity", "activities"), "the app settings didn't open"
    adb("shell", "input", "swipe", "300", "1000", "300", "200", "300")
    time.sleep(1)
    shot("7-app-settings-more")
    adb("shell", "cmd", "statusbar", "expand-notifications")
    time.sleep(3)
    shot("8-notification")
    adb("shell", "cmd", "statusbar", "collapse")

    adb("root")
    time.sleep(4)
    adb("wait-for-device")
    adb("forward", f"tcp:{PORT}", "tcp:8000")
    old = adb("shell", "pidof", f"{APP}:python").strip()
    assert old, "no Python process"
    adb("shell", "kill", "-9", old)
    wait("it starts again after its process is killed", lambda: adb("shell", "pidof", f"{APP}:python", check=False).strip() not in ("", old) and up(), 120)
    adb("shell", "input", "keyevent", "HOME")
    adb("install", "-r", apk)
    adb("forward", f"tcp:{PORT}", "tcp:8000")
    wait("it starts by itself after an app update", up, 180)
    adb("reboot")
    time.sleep(20)
    adb("wait-for-device")
    wait("the emulator starts again", lambda: adb("shell", "getprop", "sys.boot_completed").strip() == "1", 240)
    adb("forward", f"tcp:{PORT}", "tcp:8000")
    wait("it starts with the phone", up, 240)
    assert "Sprout" in urllib.request.urlopen(f"{URL}/login", timeout=20).read().decode(), "the farm's data is gone"
    print("ok  the farm is still there")


def code():
    return int(re.search(r"versionCode=(\d+)", adb("shell", "dumpsys", "package", APP))[1])


def updates_itself(folder):
    """The app finds a newer build (served from here), installs it by itself with nobody touching the screen, and goes on
    with the same farm. That build is signed with the private key, as the public one's successor; after it, a build with
    only the public key must be refused."""
    class Files(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=folder)

        def do_GET(self):
            self.path = self.path.replace("/nevet.apk", "/newer.apk")
            super().do_GET()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 18999), Files)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    adb("root")
    time.sleep(4)
    adb("wait-for-device")
    adb("reverse", "tcp:18999", "tcp:18999")
    adb("forward", f"tcp:{PORT}", "tcp:8000")
    adb("shell", f"echo http://127.0.0.1:18999 > /data/data/{APP}/files/nevet/update_from && chmod 644 /data/data/{APP}/files/nevet/update_from")
    before = code()
    adb("shell", "input", "keyevent", "HOME")
    adb("shell", "cmd", "jobscheduler", "run", "-f", APP, "77")
    time.sleep(12)
    assert code() == before, "it installed something without being allowed to"
    adb("shell", "cmd", "statusbar", "expand-notifications")
    time.sleep(2)
    shot("9-newer-app")
    adb("shell", "cmd", "statusbar", "collapse")
    adb("shell", "appops", "set", APP, "REQUEST_INSTALL_PACKAGES", "allow")
    adb("shell", "cmd", "jobscheduler", "run", "-f", APP, "77")
    wait("the app updates itself, with nobody touching the phone", lambda: code() == before + 1, 150)
    wait("it starts again after updating itself", up, 180)
    assert "Sprout" in urllib.request.urlopen(f"{URL}/login", timeout=20).read().decode(), "the farm's data is gone"
    r = adb("install", "-r", f"{folder}/public.apk", check=False)
    assert code() == before + 1, "a build with the public key was let in"
    print("ok  a build with only the public key is refused:", r.strip()[-200:])


try:
    main()
    if len(sys.argv) > 3:
        updates_itself(sys.argv[3])
except BaseException as e:
    try:
        shot("0-when-it-failed")
        log = adb("logcat", "-d", "-t", "3000", check=False)
        (out / "logcat.txt").write_text(log)
        adb("root", check=False)
        time.sleep(3)
        status = adb("shell", "cat", f"/data/data/{APP}/files/nevet/state/status.json", check=False)
        ours = "\n".join(ln for ln in log.splitlines() if re.search(r"nevet|python|AndroidRuntime|chaquo", ln, re.I))[-2500:]
        print("::error title=Smoke test::" + f"{type(e).__name__}: {e}\n{status}\n{ours}".replace("%", "%25").replace("\r", "").replace("\n", "%0A"))
    except Exception as again:
        print(f"::error title=Smoke test::{type(e).__name__}: {e} (and then {again})")
    sys.exit(1)
