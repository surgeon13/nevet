#!/usr/bin/env python3
"""Pack Nevet for the Android app: webapp/, the changelog and the list of companion repos, with a VERSION file saying
which commit it is. Usage: bundle.py OUT.zip"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WHAT = ["webapp", "config/extra_repos.conf", "CHANGELOG.md", "android/VERSION"]


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout


def main(out):
    commit, when = git("log", "-1", "--format=%H %ct").split()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(set(git("ls-files", "-co", "--exclude-standard", "-z", *WHAT).split("\0")) - {""}):
            if (REPO / name).is_file():
                z.write(REPO / name, name)
        z.writestr("VERSION", json.dumps({"commit": commit, "time": int(when), "branch": "stable", "repo": "surgeon13/nevet"}))
    print(f"{out}: {out.stat().st_size / 1e6:.1f} MB, {commit[:7]}")


if __name__ == "__main__":
    main(sys.argv[1])
