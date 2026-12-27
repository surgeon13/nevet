#!/usr/bin/env python3
"""Nevet's own F-Droid repository: a small website that F-Droid and apps like it (Droid-ify, Neo Store) can add, and then
install and update Nevet from. GitHub Actions makes it after each build of the app and puts it on GitHub Pages.

Usage: store.py APK KEY.p12 OUT ADDRESS      (the key's password in NEVET_KEYSTORE_PASSWORD; needs fdroidserver)
OUT gets index.html (how to add it, with a QR code) and fdroid/repo. ADDRESS is where OUT will be served from.

The list of apps is signed with the app's private key: whoever added the repository only accepts lists signed with it."""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "webapp"))
import qr  # noqa: E402

APP = "farm.nevet.app"
SOURCE = "https://github.com/surgeon13/nevet"


def fingerprint(key, password):
    pem = subprocess.run(["openssl", "pkcs12", "-in", key, "-nokeys", "-passin", "env:NEVET_KEYSTORE_PASSWORD"], capture_output=True, check=True, text=True).stdout
    text = subprocess.run(["openssl", "x509", "-noout", "-text"], input=pem, capture_output=True, check=True, text=True).stdout
    if "rsaEncryption" not in text:
        sys.exit("F-Droid needs an RSA key. Make a new one with termux/app-key.sh.")
    der = subprocess.run(["openssl", "x509", "-outform", "DER"], input=pem.encode(), capture_output=True, check=True).stdout
    return hashlib.sha256(der).hexdigest()


def only_ours(apk, key, out):
    """The APK signed with the private key alone. (The one on GitHub carries the public key too, for phones that had it
    before; F-Droid doesn't take an app with two keys. To Android 9 and newer they're the same app.)"""
    tool = shutil.which("apksigner") or str(sorted(Path(os.environ["ANDROID_HOME"]).glob("build-tools/*/apksigner"), key=lambda p: [int(x) for x in re.findall(r"\d+", p.parent.name)])[-1])
    subprocess.run([tool, "sign", "--ks", key, "--ks-type", "PKCS12", "--ks-pass", "env:NEVET_KEYSTORE_PASSWORD", "--v4-signing-enabled", "false",
                    "--out", str(out), str(apk)], check=True)


def main(apk, key, out, address):
    password, out, address = os.environ["NEVET_KEYSTORE_PASSWORD"], Path(out).resolve(), address.rstrip("/")
    print_ = fingerprint(key, password)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "repo").mkdir()
        only_ours(apk, key, work / "ours.apk")
        name = f"nevet_{hashlib.sha256((work / 'ours.apk').read_bytes()).hexdigest()[:10]}.apk"    # (a new name each time: no stale copies on the way)
        shutil.move(work / "ours.apk", work / "repo" / name)
        shutil.copy(REPO / "webapp/static/icons/icon-192.png", work / "icon.png")
        shutil.copy(key, work / "key.p12")
        config = {"repo_url": f"{address}/fdroid/repo", "repo_name": "Nevet", "repo_icon": "icon.png", "archive_older": 0,
                  "repo_description": "The Nevet app, from its makers.", "repo_keyalias": "nevet", "keystore": "key.p12",
                  "keystorepass": password, "keypass": password, "keydname": "CN=Nevet app", "allow_disabled_algorithms": True}
        cfg = work / "config.yml"
        cfg.touch(0o600)
        cfg.write_text(json.dumps(config), encoding="utf-8")                       # (JSON is YAML too)
        page = REPO / "fastlane/metadata/android/en-US"
        (work / "metadata" / APP).mkdir(parents=True)
        shutil.copytree(page, work / "metadata" / APP / "en-US")
        (work / f"metadata/{APP}.yml").write_text(json.dumps({
            "Name": "Nevet", "Categories": ["Internet", "Games"], "License": "MIT", "AuthorName": "Nevet", "SourceCode": SOURCE,
            "IssueTracker": f"{SOURCE}/issues", "Changelog": f"{SOURCE}/blob/main/CHANGELOG.md"}), encoding="utf-8")
        if os.environ.get("CODE"):                                                  # (what's new, for this build)
            new = (REPO / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## ")[1].split("\n", 1)
            text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", re.sub(r"\n +", " ", new[1]).replace("**", "").replace("\n- ", "\n• ")).strip()
            (work / "metadata" / APP / "en-US/changelogs").mkdir()
            (work / "metadata" / APP / f"en-US/changelogs/{os.environ['CODE']}.txt").write_text(f"{new[0]}\n{text}"[:490].rsplit("\n", 1)[0], encoding="utf-8")
        subprocess.run(["fdroid", "update", "--pretty"], cwd=work, check=True)
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(work / "repo", out / "fdroid/repo", ignore=shutil.ignore_patterns("status", "index.html", "index.png", "index.css"))
    index = json.loads((out / "fdroid/repo/index-v2.json").read_text(encoding="utf-8"))
    app = index["packages"][APP]
    version = next(iter(app["versions"].values()))["manifest"]["versionName"]
    link = f"{address}/fdroid/repo?fingerprint={print_.upper()}"
    opens = "https://fdroid.link/#" + link             # (F-Droid's own; F-Droid 2 doesn't open fdroidrepos:// links any more)
    shutil.copy(REPO / "webapp/static/icons/icon-192.png", out / "icon.png")
    text = (REPO / "android/store.html").read_text(encoding="utf-8")
    for name, value in {"LINK": html.escape(link), "OPEN": html.escape(opens),
                        "QR": qr.svg(qr.encode(opens), quiet=2, scale=5, title="The address of Nevet's F-Droid repository"),
                        "APK": f"fdroid/repo/{name}", "VERSION": html.escape(version), "PRINT": " ".join(print_[i:i + 4] for i in range(0, 64, 4)).upper()}.items():
        text = text.replace("{{" + name + "}}", value)
    (out / "index.html").write_text(text, encoding="utf-8")
    print(f"Nevet {version}: {link}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
