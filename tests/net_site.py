"""A second Nevet for test_network.py: its own database, a hero who shares, an invite code. It prints its address and
the code as one line of JSON, then serves until it's stopped.  Usage: python3 tests/net_site.py <data folder>"""
import json
import os
import sys
from pathlib import Path

data = Path(sys.argv[1])
os.environ.update({"FARM_DB": str(data / "farm.db"), "STATS_DB": str(data / "game_stats.db"), "CAMERA_BASE_DIR": str(data / "camera"),
                   "NEVET_EXTRAS_DIR": str(data / "extras"), "WEBAPP_SECRET": "far-secret", "NEVET_NET": "0"})
os.environ.pop("NEVET_PUBLIC_URL", None)
(data / "camera").mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "webapp"))

import app        # noqa: E402
import auth       # noqa: E402
import cards      # noqa: E402
import farm_db    # noqa: E402
import heroes     # noqa: E402
import network    # noqa: E402
from werkzeug.serving import make_server   # noqa: E402

srv = make_server("127.0.0.1", 0, app.app, threaded=True)
url = f"http://127.0.0.1:{srv.server_port}"
cards.set_site_name("Faraway garden")
farm_db.set_setting("net_url", url)
cls, look = heroes.default_appearance("Yael")
gid = farm_db.create_hero("Yael", cls, json.dumps(look), auth.hash_password("secret12"))
network.set_sharing(gid, True, False)
print(json.dumps({"url": url, "code": network.make_invite(gid)["code"]}), flush=True)
srv.serve_forever()
