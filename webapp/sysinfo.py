"""A few plain facts about the computer Nevet runs on, for Settings › System (no extra packages, nothing sent)."""
import os
import platform
import shutil
import time
from pathlib import Path

STARTED = time.time()
REPO = Path(__file__).resolve().parent.parent


def version():
    """The code's git commit (short) and branch, read straight from .git (no git command needed)."""
    git = REPO / ".git"
    try:
        head = (git / "HEAD").read_text().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            branch = ref.rsplit("/", 1)[-1]
            f = git / ref
            if f.exists():
                sha = f.read_text().strip()
            else:                                   # (refs packed into one file)
                sha = next((ln.split()[0] for ln in (git / "packed-refs").read_text().splitlines()
                            if ln.endswith(" " + ref)), "")
        else:
            branch, sha = "", head
        return {"commit": sha[:7], "branch": branch}
    except (OSError, StopIteration):
        return {"commit": "", "branch": ""}


def device():
    """What it's running on: a Raspberry Pi (its model), Termux on Android, or another computer."""
    if "com.termux" in os.environ.get("PREFIX", ""):
        return "Android phone (Termux)"
    try:
        model = Path("/proc/device-tree/model").read_text().strip("\x00 \n")
        if model:
            return model
    except OSError:
        pass
    return f"{platform.system()} {platform.machine()}".strip()


def _ago(sec):
    sec = int(sec)
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    return f"{d} d {h} h" if d else f"{h} h {m} min" if h else f"{m} min"


def _size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def facts(db_path):
    """[(label, value)] for the System section."""
    v = version()
    out = [("Nevet version", (v["commit"] or "unknown") + (f" ({v['branch']})" if v["branch"] else "")),
           ("Running on", device()),
           ("Up for", _ago(time.time() - STARTED)),
           ("Python", platform.python_version())]
    try:
        out.append(("Database", _size(Path(db_path).stat().st_size)))
        du = shutil.disk_usage(Path(db_path).parent)
        out.append(("Free space", f"{_size(du.free)} of {_size(du.total)}"))
    except OSError:
        pass
    return out
