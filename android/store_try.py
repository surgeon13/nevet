#!/usr/bin/env python3
"""Try Nevet's F-Droid repository with the real F-Droid app, on an emulator (the workflow runs this): add it from its
link, find Nevet, install it. Usage: store_try.py FDROID.apk STORE OUT   (STORE: what store.py made for http://127.0.0.1:18998)"""
import functools
import http.server
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

fdroid, store, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
link = re.search(r"<code>(http[^<]+)</code>", (Path(store) / "index.html").read_text())[1]


def adb(*a, raw=False):
    r = subprocess.run(["adb", *a], capture_output=True, timeout=200)
    return r.stdout if raw else (r.stdout + r.stderr).decode(errors="replace")


def shot(name):
    (out / f"store-{name}.png").write_bytes(adb("exec-out", "screencap", "-p", raw=True))


def screen():
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    try:
        nodes = ET.fromstring(adb("exec-out", "cat", "/sdcard/ui.xml", raw=True)).iter("node")
    except ET.ParseError:
        return []
    return [(n.get("text") or n.get("content-desc") or "", [int(x) for x in re.findall(r"\d+", n.get("bounds"))]) for n in nodes]


def tap(pattern, seconds=60, need=True):
    t = time.time()
    while time.time() - t < seconds:
        for text, b in screen():
            if re.fullmatch(pattern, text.strip(), re.I):
                adb("shell", "input", "tap", str((b[0] + b[2]) // 2), str((b[1] + b[3]) // 2))
                print("tapped", text, flush=True)
                time.sleep(2)
                return True
            if re.fullmatch("wait", text.strip(), re.I):                  # (the slow emulator's own "isn't responding")
                adb("shell", "input", "tap", str((b[0] + b[2]) // 2), str((b[1] + b[3]) // 2))
        time.sleep(1.5)
    if need:
        raise AssertionError(f"no {pattern!r} on the screen, only: {[x for x, _ in screen() if x]}")
    return False


def installed():
    return "versionCode" in adb("shell", "dumpsys", "package", "farm.nevet.app")


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 18998), functools.partial(http.server.SimpleHTTPRequestHandler, directory=store))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    adb("reverse", "tcp:18998", "tcp:18998")
    adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")          # (the slow emulator's own complaints)
    adb("uninstall", "farm.nevet.app")
    print(adb("install", "-r", fdroid).strip())
    adb("shell", "pm", "grant", "org.fdroid.fdroid", "android.permission.POST_NOTIFICATIONS")
    adb("shell", "appops", "set", "org.fdroid.fdroid", "REQUEST_INSTALL_PACKAGES", "allow")
    adb("shell", "monkey", "-p", "org.fdroid.fdroid", "1")
    for _ in range(60):                               # (its first look at its own repositories)
        if any(x == "New apps" for x, _b in screen()):
            break
        time.sleep(2)
    time.sleep(3)
    shot("1-open")
    add = "add repo.*|add|add new repo.*|add repository"
    ways = [link.replace("http://", "fdroidrepo://"), link.replace("http://", "FDROIDREPO://"), "https://fdroid.link/#" + link, link]
    for n, way in enumerate(ways):
        print("link", way[:40], adb("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW", "-c", "android.intent.category.BROWSABLE", "-d", f"'{way}'", "org.fdroid.fdroid").strip())
        time.sleep(8)
        print("then:", [x for x, _ in screen() if x][:14])
        shot(f"2-link{n}")
        if tap(add, 6, need=False):
            break
    else:                                             # by hand, as someone typing the address would
        tap("repositories")
        shot("2-repos")
        tap("add repo.*|add|add new repo.*|add repository")
        time.sleep(3)
        print("by hand:", [x for x, _ in screen() if x])
        shot("2-hand")
        tap("enter.*manually.*|.*manual.*")
        adb("shell", "input", "text", f"'{link}'")
        shot("2-typed")
        tap("add|add repo.*")
        time.sleep(6)
        tap(add)
    time.sleep(8)
    shot("3-added")
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "market://details?id=farm.nevet.app", "org.fdroid.fdroid")
    time.sleep(8)
    shot("4-nevet")
    tap("install")
    for _ in range(40):
        if installed():
            break
        tap("install|ok|continue", 2, need=False)
        time.sleep(1)
    shot("5-installed")
    assert installed(), "F-Droid didn't install it"
    time.sleep(6)
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "market://details?id=farm.nevet.app", "org.fdroid.fdroid")
    time.sleep(5)
    shot("6-after")
    words = [x for x, _ in screen() if x]
    print("the page now:", words)
    assert not any(re.search("incompatible|different sign|not compatible", x, re.I) for x in words), words
    if len(sys.argv) > 4:                             # a phone that already has the app from GitHub (both keys)
        adb("uninstall", "farm.nevet.app")
        print(adb("install", "-r", sys.argv[4]).strip())
        adb("shell", "am", "force-stop", "org.fdroid.fdroid")
        adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "market://details?id=farm.nevet.app", "org.fdroid.fdroid")
        time.sleep(10)
        shot("7-from-github")
        print("over the GitHub app:", [x for x, _ in screen() if x])
        print("installed over it:", adb("install", "-r", str(next(Path(store).glob("fdroid/repo/*.apk")))).strip())
    print("ok  F-Droid adds the repository and installs Nevet from it")


try:
    main()
except BaseException as e:
    shot("0-when-it-failed")
    print("::error title=Store test::" + f"{type(e).__name__}: {e}"[:3000].replace("%", "%25").replace("\n", "%0A"))
    sys.exit(1)
