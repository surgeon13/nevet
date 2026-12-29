"""Farm data model, inspired by farmOS's Asset + Log + Quantity pattern
(https://github.com/farmOS/farmOS): Assets are the things you grow or
maintain, Logs are events that happen to an asset over time, and
Quantities are numeric measurements attached to a Log (never directly
to an Asset — e.g. a harvest weight belongs to the harvest *log*, not
the plant itself, since a plant may be harvested multiple times).

- growers: the people growing things.
- assets: plants (with a life_stage) and worm bins.
- logs: seeding, germination, transplant, observation, input (e.g.
  feeding worms), harvest, delivery (to a recipient), movement.
- quantities: attached to a log (harvest weight, seed count, etc.).
"""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(os.environ.get("FARM_DB", str(Path.home() / "webapp" / "farm.db")))

ASSET_TYPES = ["plant", "worm_bin"]
PLANT_STAGES = ["seed", "germination", "seedling", "growing", "mature", "harvested", "archived"]

# Everything a player can log. "for" limits which kind of asset an action
# makes sense on (plant / worm_bin / any). "new_plant" actions are logged
# by the Add-a-plant form; "legacy" ones exist in older data only.
ACTIONS = [
    {"id": "watering",     "label": "Watering",      "verb": "watered",               "icon": "drop",     "for": "any"},
    {"id": "pruning",      "label": "Pruning",       "verb": "pruned",                "icon": "scissors", "for": "plant"},
    {"id": "fertilizing",  "label": "Fertilizing",   "verb": "fertilized",            "icon": "flask",    "for": "any"},
    {"id": "weeding",      "label": "Weeding",       "verb": "weeded around",         "icon": "leaf",     "for": "plant"},
    {"id": "pest_control", "label": "Pest control",  "verb": "treated pests on",      "icon": "bug",      "for": "plant"},
    {"id": "feeding",      "label": "Feeding worms", "verb": "fed",                   "icon": "worm",     "for": "worm_bin", "amount": True,
     "amount_label": "Worm food (per bin)", "weigh": True},           # weigh: in g or kg only (it earns XP per kg)
    {"id": "harvest",      "label": "Harvest",       "verb": "harvested",             "icon": "basket",   "for": "any", "amount": True,
     "amount_label": "Amount picked (per plant)"},
    {"id": "germination",  "label": "Sprouted",      "verb": "saw sprouts on",        "icon": "sparkle",  "for": "plant"},
    {"id": "transplant",   "label": "Transplant",    "verb": "transplanted",          "icon": "pot",      "for": "plant"},
    {"id": "observation",  "label": "Check-up",      "verb": "checked on",            "icon": "eye",      "for": "any"},
    {"id": "delivery",     "label": "Gave away",     "verb": "gave away produce from", "icon": "gift",    "for": "any", "amount": True, "recipient": True,
     "amount_label": "Amount given (per plant)"},
    {"id": "planting",     "label": "Planting",      "verb": "planted",               "icon": "sprout",   "new_plant": True},
    {"id": "seeding",      "label": "Sowing seeds",  "verb": "sowed",                 "icon": "seed",     "new_plant": True},
    {"id": "setup",        "label": "New worm bin",  "verb": "set up",                "icon": "worm",     "new_plant": True},
    {"id": "input",        "label": "Inputs",        "verb": "added inputs to",       "icon": "flask",    "legacy": True},
    {"id": "movement",     "label": "Moved",         "verb": "moved",                 "icon": "pot",      "legacy": True},
]
ACTION_BY_ID = {a["id"]: a for a in ACTIONS}
LOG_TYPES = [a["id"] for a in ACTIONS]
ACTIVE_STAGES_SQL = "(assets.life_stage IS NULL OR assets.life_stage NOT IN ('harvested', 'archived'))"
# Actions that move a plant forward automatically (never backwards).
AUTO_STAGE = {"seeding": "seed", "germination": "germination", "planting": "seedling", "transplant": "seedling"}


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS growers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            joined_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            asset_type TEXT NOT NULL,
            name TEXT NOT NULL,
            variety TEXT,
            life_stage TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            grower_id INTEGER REFERENCES growers(id),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            log_type TEXT NOT NULL,
            asset_id INTEGER REFERENCES assets(id),
            timestamp TEXT NOT NULL,
            notes TEXT,
            recipient TEXT,
            location TEXT
        );

        CREATE TABLE IF NOT EXISTS quantities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            log_id INTEGER NOT NULL REFERENCES logs(id),
            measure TEXT NOT NULL,
            value REAL NOT NULL,
            units TEXT,
            label TEXT
        );

        -- One row per photo/video the camera takes (timelapse or manual).
        -- path is relative to CAMERA_BASE_DIR, matching the /media route.
        CREATE TABLE IF NOT EXISTS captures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            path TEXT NOT NULL UNIQUE,
            taken_at TEXT NOT NULL,
            size_bytes INTEGER,
            source TEXT NOT NULL DEFAULT 'manual',
            online INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_captures_taken_at ON captures(taken_at);

        -- How much data the web app sent/received, per day, kind of
        -- request and how the visitor connected (see traffic.py).
        -- Garden map (garden_map.py): beds, paths, points and plant pins
        -- as GeoJSON geometry. created_by/updated_by are growers.id.
        CREATE TABLE IF NOT EXISTS map_features (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            category TEXT,
            name TEXT NOT NULL DEFAULT '',
            notes TEXT,
            color TEXT,
            geometry TEXT NOT NULL,
            asset_id INTEGER,
            created_by INTEGER,
            created_at TEXT NOT NULL,
            updated_by INTEGER,
            updated_at TEXT,
            deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_map_features_asset ON map_features(asset_id);

        -- Small key/value settings (e.g. the garden's map view).
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS web_traffic (
            day TEXT NOT NULL,
            kind TEXT NOT NULL,
            via TEXT NOT NULL,
            requests INTEGER NOT NULL DEFAULT 0,
            bytes_in INTEGER NOT NULL DEFAULT 0,
            bytes_out INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (day, kind, via)
        );
    """)
    # Hero avatars (added later): older databases get the new columns
    # in place, existing growers keep all their data.
    # Accounts (added later): a grower with a password_hash is a player
    # who can log in; growers without one are "unclaimed" heroes.
    # Who did each action (added later). Older logs are credited to the
    # owner of the plant they were logged on.
    log_cols = {r[1] for r in conn.execute("PRAGMA table_info(logs)")}
    if "grower_id" not in log_cols:
        conn.execute("ALTER TABLE logs ADD COLUMN grower_id INTEGER REFERENCES growers(id)")
        conn.execute("UPDATE logs SET grower_id = (SELECT grower_id FROM assets WHERE assets.id = logs.asset_id) "
                     "WHERE grower_id IS NULL")
        conn.commit()
    conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_grower ON logs(grower_id, timestamp)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_time ON logs(timestamp)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_quantities_log ON quantities(log_id)")     # (XP reads every log's weight)

    cols = {r[1] for r in conn.execute("PRAGMA table_info(growers)")}
    # Recycle bin (added later): deleted heroes keep their row with
    # deleted_at set until an admin restores or permanently deletes them.
    for col, decl in (("hero_class", "TEXT"), ("appearance", "TEXT"), ("password_hash", "TEXT"),
                      ("is_admin", "INTEGER NOT NULL DEFAULT 0"), ("last_login", "TEXT"),
                      ("deleted_at", "TEXT"), ("deleted_by", "TEXT")):
        if col not in cols:
            conn.execute(f"ALTER TABLE growers ADD COLUMN {col} {decl}")
    # 3D plant models (added later): the species a grower picked for a
    # plant (plants.py); empty means "detect it from the name".
    asset_cols = {r[1] for r in conn.execute("PRAGMA table_info(assets)")}
    if "species" not in asset_cols:
        conn.execute("ALTER TABLE assets ADD COLUMN species TEXT")
    # People's connections (added later): relationships and groups, see relations.py.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS relationships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            a_id INTEGER NOT NULL REFERENCES growers(id) ON DELETE CASCADE,
            b_id INTEGER NOT NULL REFERENCES growers(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            note TEXT,
            created_by INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE (a_id, b_id, kind)
        );
        CREATE TABLE IF NOT EXISTS groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'household',
            note TEXT,
            created_by INTEGER,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS group_members (
            group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL REFERENCES growers(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'member',
            PRIMARY KEY (group_id, grower_id)
        );
        CREATE INDEX IF NOT EXISTS idx_rel_b ON relationships(b_id);
        CREATE INDEX IF NOT EXISTS idx_gm_grower ON group_members(grower_id);
    """)
    # A connection needs both people: the one who adds it is created_by, the
    # other confirms. Rows from before confirmations existed count as confirmed.
    rel_cols = {r[1] for r in conn.execute("PRAGMA table_info(relationships)")}
    if "status" not in rel_cols:
        conn.execute("ALTER TABLE relationships ADD COLUMN status TEXT NOT NULL DEFAULT 'accepted'")
    # Events (added later, see events.py): parties, festivals and gatherings on the farm,
    # who's coming, volunteer tasks, check-ins, walk-in counts, a live log and feedback.
    # An event's own map (stage, food, parking...) lives in map_features with its event_id.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'gathering',
            starts_at TEXT NOT NULL,
            ends_at TEXT,
            place TEXT,
            description TEXT,
            capacity INTEGER,
            farm_act TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            created_by INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT,
            deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_events_start ON events(starts_at);
        CREATE TABLE IF NOT EXISTS event_rsvps (
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL,
            answer TEXT NOT NULL,
            guests INTEGER NOT NULL DEFAULT 0,
            bring TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (event_id, grower_id)
        );
        CREATE TABLE IF NOT EXISTS event_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            needed INTEGER NOT NULL DEFAULT 1,
            done INTEGER NOT NULL DEFAULT 0,
            created_by INTEGER,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_task_people (
            task_id INTEGER NOT NULL REFERENCES event_tasks(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL,
            PRIMARY KEY (task_id, grower_id)
        );
        CREATE TABLE IF NOT EXISTS event_checkins (
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL,
            at TEXT NOT NULL,
            by_id INTEGER,
            PRIMARY KEY (event_id, grower_id)
        );
        CREATE TABLE IF NOT EXISTS event_headcount (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            delta INTEGER NOT NULL,
            at TEXT NOT NULL,
            by_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS event_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            grower_id INTEGER,
            at TEXT NOT NULL,
            text TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_feedback (
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT,
            at TEXT NOT NULL,
            PRIMARY KEY (event_id, grower_id)
        );
        CREATE INDEX IF NOT EXISTS idx_event_notes ON event_notes(event_id, at);
        CREATE INDEX IF NOT EXISTS idx_event_heads ON event_headcount(event_id, at);
        -- an event's rooms, drawn in metres (venue_plan.py), and who sits where: a hero, or a typed name
        CREATE TABLE IF NOT EXISTS event_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            name TEXT NOT NULL, doc TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
            image BLOB, image_type TEXT, updated_by INTEGER, updated_at TEXT);
        CREATE INDEX IF NOT EXISTS idx_event_plans ON event_plans(event_id);
        CREATE TABLE IF NOT EXISTS event_seats (
            plan_id INTEGER NOT NULL REFERENCES event_plans(id) ON DELETE CASCADE, item TEXT NOT NULL, n INTEGER NOT NULL,
            grower_id INTEGER, name TEXT, PRIMARY KEY (plan_id, item, n));
        -- what there is to eat and drink (event_menu.py): one JSON document an event
        CREATE TABLE IF NOT EXISTS event_menus (
            event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE, doc TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1, updated_by INTEGER, updated_at TEXT);
    """)
    # NFC / RFID tags (added later, see tags.py): a sticker on a plant, a card for a whole-farm action,
    # an event's check-in tag or a hero's key fob; tag_scans keeps every tap and every reader scan.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL,
            target_id INTEGER,
            action TEXT,
            label TEXT,
            uid TEXT UNIQUE,
            tech TEXT,
            created_by INTEGER,
            created_at TEXT NOT NULL,
            last_scan_at TEXT,
            scans INTEGER NOT NULL DEFAULT 0,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS tag_scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tag_id INTEGER,
            uid TEXT,
            tech TEXT,
            via TEXT NOT NULL,
            reader TEXT,
            grower_id INTEGER,
            at TEXT NOT NULL,
            result TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_tag_scans_at ON tag_scans(at);
        CREATE INDEX IF NOT EXISTS idx_tag_scans_reader ON tag_scans(reader, at);
    """)
    map_cols = {r[1] for r in conn.execute("PRAGMA table_info(map_features)")}
    if "event_id" not in map_cols:
        conn.execute("ALTER TABLE map_features ADD COLUMN event_id INTEGER")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_map_features_event ON map_features(event_id)")
    # Games on the 3D farm (games.py): matches decided on the station, who played, and every stat
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS game_matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game TEXT NOT NULL,
            slot INTEGER NOT NULL,
            slot_start REAL NOT NULL,
            slot_end REAL NOT NULL,
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            style TEXT,
            data TEXT NOT NULL,
            winner TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (game, slot)
        );
        CREATE INDEX IF NOT EXISTS idx_game_matches_time ON game_matches(game, slot_start);
        CREATE TABLE IF NOT EXISTS game_players (
            match_id INTEGER NOT NULL REFERENCES game_matches(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL,
            side INTEGER,
            power REAL,
            result TEXT,
            PRIMARY KEY (match_id, grower_id)
        );
        CREATE INDEX IF NOT EXISTS idx_game_players_grower ON game_players(grower_id);
        CREATE TABLE IF NOT EXISTS game_stats (
            match_id INTEGER NOT NULL REFERENCES game_matches(id) ON DELETE CASCADE,
            grower_id INTEGER NOT NULL,
            stat TEXT NOT NULL,
            value INTEGER NOT NULL,
            PRIMARY KEY (match_id, grower_id, stat)
        );
        CREATE INDEX IF NOT EXISTS idx_game_stats_grower ON game_stats(grower_id, stat);
    """)
    # The campfire tournament (games.py): who entered, the rounds so far, the champion
    conn.execute("""CREATE TABLE IF NOT EXISTS game_tournaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            field TEXT NOT NULL,
            state TEXT NOT NULL,
            rounds INTEGER NOT NULL DEFAULT 0,
            champion_id INTEGER,
            runner_up_id INTEGER
        )""")
    gm_cols = {r[1] for r in conn.execute("PRAGMA table_info(game_matches)")}
    for col in ("tournament_id", "round"):
        if col not in gm_cols:
            conn.execute(f"ALTER TABLE game_matches ADD COLUMN {col} INTEGER")
    # Event QR codes (added later): how many opened the event's link, and how many signed up from it
    ev_cols = {r[1] for r in conn.execute("PRAGMA table_info(events)")}
    for col in ("qr_scans", "qr_joins"):
        if col not in ev_cols:
            conn.execute(f"ALTER TABLE events ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
    if "lineup" not in ev_cols:                       # the event's line-up (added later): "21:00 DJ Dana" a line
        conn.execute("ALTER TABLE events ADD COLUMN lineup TEXT")
    if "venue_id" not in ev_cols:                     # the venue on the garden map it's at (places.py, added later)
        conn.execute("ALTER TABLE events ADD COLUMN venue_id INTEGER")
    # Places (places.py, added later): map items that host events or run as points of sale and service, with
    # their crew, what they have (items, stock), every sale and stock change (moves), and supplies between them (flows).
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS places (
            feature_id INTEGER PRIMARY KEY,
            hosts_events INTEGER,
            capacity INTEGER,
            pos INTEGER,
            hours TEXT,
            offer TEXT,
            status TEXT,
            status_note TEXT,
            status_at TEXT,
            status_by INTEGER,
            currency TEXT,
            member_discount REAL,
            receipt_note TEXT,
            updated_at TEXT,
            updated_by INTEGER
        );
        CREATE TABLE IF NOT EXISTS place_crew (
            feature_id INTEGER NOT NULL,
            grower_id INTEGER NOT NULL,
            since TEXT NOT NULL,
            PRIMARY KEY (feature_id, grower_id)
        );
        CREATE TABLE IF NOT EXISTS place_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature_id INTEGER NOT NULL,
            item TEXT NOT NULL,
            unit TEXT,
            qty REAL,
            low REAL,
            price_cents INTEGER,
            section TEXT,
            sort INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT,
            updated_by INTEGER,
            deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_place_items_feature ON place_items(feature_id);
        CREATE TABLE IF NOT EXISTS place_moves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature_id INTEGER NOT NULL,
            item_id INTEGER,
            kind TEXT NOT NULL,
            qty REAL NOT NULL DEFAULT 0,
            note TEXT,
            flow_id INTEGER,
            by_id INTEGER,
            at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_place_moves_feature ON place_moves(feature_id, at);
        CREATE INDEX IF NOT EXISTS idx_place_moves_item ON place_moves(item_id, kind);
        CREATE TABLE IF NOT EXISTS place_flows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            from_id INTEGER,
            to_id INTEGER NOT NULL,
            item TEXT NOT NULL,
            qty REAL NOT NULL,
            unit TEXT,
            note TEXT,
            status TEXT NOT NULL DEFAULT 'asked',
            created_by INTEGER,
            created_at TEXT NOT NULL,
            sent_by INTEGER,
            sent_at TEXT,
            done_by INTEGER,
            done_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_place_flows_event ON place_flows(event_id, status);
        -- the register (pos.py): each point of sale's terminals, its orders (open tabs, paid, voided), their lines,
        -- and each closed shift with its cash count
        CREATE TABLE IF NOT EXISTS pos_terminals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            created_by INTEGER,
            created_at TEXT NOT NULL,
            last_seen TEXT,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS pos_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature_id INTEGER NOT NULL,
            terminal_id INTEGER,
            number INTEGER,
            status TEXT NOT NULL DEFAULT 'open',
            label TEXT,
            customer_id INTEGER,
            discount_pct REAL NOT NULL DEFAULT 0,
            subtotal_cents INTEGER NOT NULL DEFAULT 0,
            total_cents INTEGER NOT NULL DEFAULT 0,
            method TEXT,
            given_cents INTEGER,
            note TEXT,
            opened_by INTEGER,
            opened_at TEXT NOT NULL,
            paid_by INTEGER,
            paid_at TEXT,
            void_by INTEGER,
            void_at TEXT,
            void_reason TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_pos_orders_place ON pos_orders(feature_id, status, paid_at);
        CREATE INDEX IF NOT EXISTS idx_pos_orders_customer ON pos_orders(customer_id);
        CREATE TABLE IF NOT EXISTS pos_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES pos_orders(id) ON DELETE CASCADE,
            item_id INTEGER,
            name TEXT NOT NULL,
            price_cents INTEGER NOT NULL,
            qty INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_pos_lines_order ON pos_lines(order_id);
        CREATE TABLE IF NOT EXISTS pos_shifts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature_id INTEGER NOT NULL,
            terminal_id INTEGER,
            started_at TEXT,
            closed_at TEXT NOT NULL,
            closed_by INTEGER,
            orders INTEGER NOT NULL DEFAULT 0,
            total_cents INTEGER NOT NULL DEFAULT 0,
            cash_expected_cents INTEGER NOT NULL DEFAULT 0,
            cash_counted_cents INTEGER,
            note TEXT
        );
    """)
    # Payments (payments.py, added later): every payment for a register order or a wallet top-up, through any provider
    # (the counter, a member's wallet, a payment link, PayPlus, BTCPay...), what providers told us, and members' wallets
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            feature_id INTEGER,
            account TEXT NOT NULL,
            provider TEXT NOT NULL,
            method TEXT,
            amount_cents INTEGER NOT NULL,
            currency TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            ref TEXT,
            txn TEXT,
            link TEXT,
            receipt TEXT,
            note TEXT,
            created_by INTEGER,
            created_at TEXT NOT NULL,
            checked_at TEXT,
            paid_at TEXT,
            confirmed_by INTEGER,
            refunded_at TEXT,
            refunded_by INTEGER,
            refund_ref TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_payments_order ON payments(order_id);
        CREATE INDEX IF NOT EXISTS idx_payments_ref ON payments(provider, ref);
        CREATE TABLE IF NOT EXISTS payment_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account TEXT NOT NULL,
            event_key TEXT,
            payment_id INTEGER,
            kind TEXT,
            ok INTEGER NOT NULL DEFAULT 0,
            note TEXT,
            at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_payment_events_key ON payment_events(account, event_key);
        CREATE TABLE IF NOT EXISTS wallet_moves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grower_id INTEGER NOT NULL,
            delta_cents INTEGER NOT NULL,
            kind TEXT NOT NULL,
            order_id INTEGER,
            feature_id INTEGER,
            by_id INTEGER,
            note TEXT,
            at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_wallet_moves_grower ON wallet_moves(grower_id);
    """)
    po_cols = {r[1] for r in conn.execute("PRAGMA table_info(pos_orders)")}
    for col, decl in (("kind", "TEXT NOT NULL DEFAULT 'sale'"), ("pay_account", "TEXT"), ("payment_id", "INTEGER"), ("client_ref", "TEXT")):
        if col not in po_cols:
            conn.execute(f"ALTER TABLE pos_orders ADD COLUMN {col} {decl}")
    # (a sale sent twice, by a double tap or a register catching up after being offline, is kept once)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_pos_orders_client_ref ON pos_orders(feature_id, client_ref)")
    # "Till" is now "Register": devices still called by the old default name ("Till 1") take the new one, once
    if not conn.execute("SELECT 1 FROM app_settings WHERE key = 'registers_renamed'").fetchone():
        conn.execute("UPDATE pos_terminals SET name = 'Register' || substr(name, 5) WHERE name GLOB 'Till [0-9]*'")
        conn.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('registers_renamed', '1')")
        conn.commit()
    pl_cols = {r[1] for r in conn.execute("PRAGMA table_info(places)")}
    for col in ("pay_account", "pay_link"):
        if col not in pl_cols:
            conn.execute(f"ALTER TABLE places ADD COLUMN {col} TEXT")
    # Hero cards from other Nevet sites (cards.py): kept with a hero here, shown as "Also a hero at ..."
    conn.execute("""CREATE TABLE IF NOT EXISTS hero_cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        grower_id INTEGER NOT NULL REFERENCES growers(id) ON DELETE CASCADE,
        home_key TEXT NOT NULL, home_fp TEXT, home_name TEXT, home_url TEXT,
        remote_id TEXT, remote_name TEXT, card TEXT NOT NULL, issued TEXT,
        imported_at TEXT NOT NULL, imported_by INTEGER)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hero_cards_grower ON hero_cards(grower_id)")
    # The Nevet network (added later, see network.py): linked Nevets, the entries swapped with them (this Nevet's own
    # and theirs; only the newest about each thing), invite codes, and heroes' "that's me" links to heroes elsewhere.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS net_sites (
            key TEXT PRIMARY KEY, fp TEXT NOT NULL, name TEXT, url TEXT, area TEXT, about TEXT,
            status TEXT NOT NULL DEFAULT 'linked', links TEXT, their_have TEXT, invite TEXT,
            added_at TEXT, added_by INTEGER, last_ok TEXT, last_try TEXT, last_error TEXT, last_heard TEXT);
        CREATE TABLE IF NOT EXISTS net_feed (
            origin TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL, body TEXT,
            at TEXT NOT NULL, sig TEXT NOT NULL, got_at TEXT, PRIMARY KEY (origin, seq));
        CREATE INDEX IF NOT EXISTS idx_net_feed_thing ON net_feed(origin, kind, ref);
        CREATE TABLE IF NOT EXISTS net_invites (
            token TEXT PRIMARY KEY, made_by INTEGER, made_at TEXT NOT NULL, expires TEXT NOT NULL, used_by TEXT, used_at TEXT);
        CREATE TABLE IF NOT EXISTS net_hero_links (
            grower_id INTEGER NOT NULL, site_key TEXT NOT NULL, ref TEXT NOT NULL, at TEXT, PRIMARY KEY (grower_id, site_key));
    """)
    # Game tables (added later, see tables.py): chess between players; the state is the game's own JSON.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS game_tables (
            id INTEGER PRIMARY KEY AUTOINCREMENT, game TEXT NOT NULL, mode TEXT, status TEXT NOT NULL DEFAULT 'waiting',
            created_by INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, started_at TEXT, ended_at TEXT,
            version INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL, seats INTEGER NOT NULL, code TEXT);
        CREATE INDEX IF NOT EXISTS idx_game_tables_status ON game_tables(status, updated_at);
        CREATE TABLE IF NOT EXISTS game_seats (
            table_id INTEGER NOT NULL, seat INTEGER NOT NULL, grower_id INTEGER NOT NULL, joined_at TEXT, result TEXT,
            points INTEGER, PRIMARY KEY (table_id, seat));
        CREATE INDEX IF NOT EXISTS idx_game_seats_grower ON game_seats(grower_id);
        -- the party synth's saved patterns (synth.py)
        CREATE TABLE IF NOT EXISTS synth_presets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, grower_id INTEGER NOT NULL, name TEXT NOT NULL, data TEXT NOT NULL,
            shared INTEGER NOT NULL DEFAULT 0, created_at TEXT, updated_at TEXT);
        CREATE INDEX IF NOT EXISTS idx_synth_presets_grower ON synth_presets(grower_id);
        CREATE INDEX IF NOT EXISTS idx_synth_presets_shared ON synth_presets(shared, updated_at);
        -- Nevet Music (music.py): links to Bandcamp, SoundCloud and Mixcloud players, and the party queue
        CREATE TABLE IF NOT EXISTS music_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, kind TEXT, url TEXT, player TEXT NOT NULL UNIQUE,
            title TEXT, artist TEXT, image TEXT, added_by INTEGER, added_at TEXT);
        CREATE TABLE IF NOT EXISTS music_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT, item_id INTEGER NOT NULL, added_by INTEGER, added_at TEXT,
            state TEXT NOT NULL DEFAULT 'waiting', started_at TEXT, ended_at TEXT);
        CREATE INDEX IF NOT EXISTS idx_music_queue_state ON music_queue(state, id);
        -- time on Nevet (usage.py): counted by the pages while they're on screen; grower 0 is every guest together
        CREATE TABLE IF NOT EXISTS screen_time (
            day TEXT NOT NULL, grower_id INTEGER NOT NULL DEFAULT 0, place TEXT NOT NULL,
            seconds INTEGER NOT NULL DEFAULT 0, visits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, grower_id, place));
        CREATE TABLE IF NOT EXISTS screen_hours (
            day TEXT NOT NULL, hour INTEGER NOT NULL, seconds INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, hour));
        CREATE TABLE IF NOT EXISTS hero_looks (
            day TEXT NOT NULL, hero_id INTEGER NOT NULL, seconds INTEGER NOT NULL DEFAULT 0,
            visits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, hero_id));
        CREATE TABLE IF NOT EXISTS usage_marks (
            day TEXT NOT NULL, grower_id INTEGER NOT NULL DEFAULT 0, mark TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0, best INTEGER, PRIMARY KEY (day, grower_id, mark));
        -- every fight between two heroes (fights.py): the game, the match or table, when it ended, who won
        CREATE TABLE IF NOT EXISTS hero_fights (
            kind TEXT NOT NULL, ref TEXT NOT NULL, at TEXT NOT NULL, a INTEGER NOT NULL, b INTEGER NOT NULL,
            winner INTEGER, PRIMARY KEY (kind, ref, a, b));
        CREATE INDEX IF NOT EXISTS idx_hero_fights_a ON hero_fights(a, at);
        CREATE INDEX IF NOT EXISTS idx_hero_fights_b ON hero_fights(b, at);
    """)
    # Who invited whom (added later, see invites.py): each player's own invite code, the hero who
    # invited them and how, and the invite log.
    if "invited_by" not in cols:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(growers)")}
    for col, decl in (("invited_by", "INTEGER"), ("invited_via", "TEXT"), ("invite_code", "TEXT"),
                      ("net_share", "INTEGER NOT NULL DEFAULT 0"), ("net_same_look", "INTEGER NOT NULL DEFAULT 0"), ("look_at", "TEXT")):
        if col not in cols:
            conn.execute(f"ALTER TABLE growers ADD COLUMN {col} {decl}")
    conn.executescript("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_growers_invite_code ON growers(invite_code);
        CREATE INDEX IF NOT EXISTS idx_growers_invited_by ON growers(invited_by);
        CREATE TABLE IF NOT EXISTS invite_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            kind TEXT NOT NULL,
            inviter_id INTEGER,
            invitee_id INTEGER,
            via TEXT,
            place TEXT,
            note TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_invite_events_inviter ON invite_events(inviter_id, kind);
    """)
    return conn


# ---------------------------------------------------------------------
# Relationships and groups (see relations.py)
# ---------------------------------------------------------------------

def _now():
    return datetime.now().isoformat(timespec="seconds")


def add_relationship(a_id, b_id, kind, note=None, by=None, pending=False):
    """A is the <kind> of B; with pending=True the other person still has to
    confirm it (confirm_relationship). Returns False when it already exists (either
    direction for symmetric kinds) or the two are the same hero."""
    import relations
    if a_id == b_id or not relations.valid_kind(kind):
        return False
    symmetric = relations.KIND[kind][3]
    conn = get_conn()
    pairs = [(a_id, b_id)] + ([(b_id, a_id)] if symmetric else [])
    for x, y in pairs:
        if conn.execute("SELECT 1 FROM relationships WHERE a_id=? AND b_id=? AND kind=?", (x, y, kind)).fetchone():
            conn.close()
            return False
    conn.execute("INSERT INTO relationships (a_id, b_id, kind, note, created_by, created_at, status) VALUES (?,?,?,?,?,?,?)",
                 (a_id, b_id, kind, note, by, _now(), "pending" if pending else "accepted"))
    conn.commit()
    conn.close()
    return True


def relationships_of(grower_id):
    """Rows for a hero, normalised to the hero's point of view: other_id,
    other_name, other_appearance gender, kind, i_am_a, note."""
    conn = get_conn()
    rows = conn.execute("""
        SELECT r.id, r.kind, r.note, r.a_id, r.b_id, r.status, r.created_by,
               o.id AS other_id, o.name AS other_name, o.appearance AS other_look,
               o.deleted_at AS other_deleted
        FROM relationships r
        JOIN growers o ON o.id = CASE WHEN r.a_id = ? THEN r.b_id ELSE r.a_id END
        WHERE (r.a_id = ? OR r.b_id = ?) AND o.deleted_at IS NULL
        ORDER BY r.id""", (grower_id, grower_id, grower_id)).fetchall()
    conn.close()
    return [dict(r, i_am_a=(r["a_id"] == grower_id)) for r in rows]


def get_relationship(rel_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM relationships WHERE id = ?", (rel_id,)).fetchone()
    conn.close()
    return row


def confirm_relationship(rel_id):
    conn = get_conn()
    conn.execute("UPDATE relationships SET status = 'accepted' WHERE id = ?", (rel_id,))
    conn.commit()
    conn.close()


def pending_for(grower_id):
    """Number of connections waiting for this hero to confirm."""
    conn = get_conn()
    n = conn.execute("""SELECT COUNT(*) FROM relationships r
        JOIN growers o ON o.id = r.created_by AND o.deleted_at IS NULL
        WHERE r.status = 'pending' AND (r.a_id = ? OR r.b_id = ?) AND r.created_by != ?""",
                     (grower_id, grower_id, grower_id)).fetchone()[0]
    conn.close()
    return n


def remove_relationship(rel_id):
    conn = get_conn()
    conn.execute("DELETE FROM relationships WHERE id = ?", (rel_id,))
    conn.commit()
    conn.close()


def add_group(name, kind, creator_id, note=None):
    conn = get_conn()
    cur = conn.execute("INSERT INTO groups (name, kind, note, created_by, created_at) VALUES (?,?,?,?,?)",
                       (name, kind, note, creator_id, _now()))
    gid = cur.lastrowid
    conn.execute("INSERT INTO group_members (group_id, grower_id, role) VALUES (?,?, 'coordinator')", (gid, creator_id))
    conn.commit()
    conn.close()
    return gid


def get_group(group_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
    conn.close()
    return row


def list_groups(grower_id=None):
    """All groups with member counts, or just the ones a hero is in (with their role)."""
    conn = get_conn()
    sql = ("SELECT groups.*, (SELECT COUNT(*) FROM group_members m JOIN growers g ON g.id = m.grower_id "
           "WHERE m.group_id = groups.id AND g.deleted_at IS NULL) AS member_count")
    if grower_id is None:
        rows = conn.execute(sql + " FROM groups ORDER BY name COLLATE NOCASE").fetchall()
    else:
        rows = conn.execute(sql + ", gm.role AS my_role FROM groups JOIN group_members gm ON gm.group_id = groups.id "
                            "WHERE gm.grower_id = ? ORDER BY name COLLATE NOCASE", (grower_id,)).fetchall()
    conn.close()
    return rows


def group_members(group_id):
    conn = get_conn()
    rows = conn.execute("""
        SELECT growers.id, growers.name, growers.appearance, growers.hero_class, gm.role
        FROM group_members gm JOIN growers ON growers.id = gm.grower_id
        WHERE gm.group_id = ? AND growers.deleted_at IS NULL
        ORDER BY (gm.role = 'coordinator') DESC, growers.name COLLATE NOCASE""", (group_id,)).fetchall()
    conn.close()
    return rows


def group_role(group_id, grower_id):
    conn = get_conn()
    row = conn.execute("SELECT role FROM group_members WHERE group_id=? AND grower_id=?", (group_id, grower_id)).fetchone()
    conn.close()
    return row["role"] if row else None


def set_group_member(group_id, grower_id, role):
    conn = get_conn()
    conn.execute("INSERT INTO group_members (group_id, grower_id, role) VALUES (?,?,?) "
                 "ON CONFLICT(group_id, grower_id) DO UPDATE SET role = excluded.role", (group_id, grower_id, role))
    conn.commit()
    conn.close()


def remove_group_member(group_id, grower_id):
    """Removes a member; a group left without any coordinator promotes its longest-standing member."""
    conn = get_conn()
    conn.execute("DELETE FROM group_members WHERE group_id=? AND grower_id=?", (group_id, grower_id))
    left = conn.execute("SELECT grower_id, role FROM group_members WHERE group_id=? ORDER BY rowid", (group_id,)).fetchall()
    if left and not any(r["role"] == "coordinator" for r in left):
        conn.execute("UPDATE group_members SET role='coordinator' WHERE group_id=? AND grower_id=?",
                     (group_id, left[0]["grower_id"]))
    if not left:
        conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
    conn.commit()
    conn.close()


def delete_group(group_id):
    conn = get_conn()
    conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
    conn.commit()
    conn.close()


def get_setting(key, default=None):
    conn = get_conn()
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row[0] if row else default


def set_setting(key, value):
    conn = get_conn()
    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    conn.commit()
    conn.close()


def add_asset(asset_type, name, grower_id, variety=None, life_stage=None, species=None):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO assets (asset_type, name, variety, life_stage, status, grower_id, created_at, species) "
        "VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
        (asset_type, name, variety, life_stage, grower_id, datetime.now().isoformat(timespec="seconds"), species),
    )
    conn.commit()
    asset_id = cur.lastrowid
    conn.close()
    return asset_id


def set_species(asset_id, species):
    """Pick the 3D model species for a plant (None: detect it from the name again)."""
    conn = get_conn()
    conn.execute("UPDATE assets SET species = ? WHERE id = ?", (species or None, asset_id))
    conn.commit()
    conn.close()


def add_log(log_type, asset_id=None, notes=None, recipient=None, location=None, quantities=None,
            grower_id=None, new_stage=None):
    """Records an action. grower_id = the player who did it.
    quantities: list of dicts like {"measure": "weight", "value": 2.5, "units": "kg", "label": "tomatoes"}
    new_stage: set the plant's growth stage explicitly (e.g. "harvested" for a final harvest);
    otherwise some actions move a plant forward automatically, never backwards."""
    conn = get_conn()
    if grower_id is None and asset_id:
        # nobody given: credit the plant's owner (same rule as for old logs)
        owner = conn.execute("SELECT grower_id FROM assets WHERE id = ?", (asset_id,)).fetchone()
        grower_id = owner["grower_id"] if owner else None
    cur = conn.execute(
        "INSERT INTO logs (log_type, asset_id, timestamp, notes, recipient, location, grower_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (log_type, asset_id, datetime.now().isoformat(timespec="seconds"), notes, recipient, location, grower_id),
    )
    log_id = cur.lastrowid
    for q in (quantities or []):
        conn.execute(
            "INSERT INTO quantities (log_id, measure, value, units, label) VALUES (?, ?, ?, ?, ?)",
            (log_id, q.get("measure", "count"), q["value"], q.get("units"), q.get("label")),
        )
    if asset_id:
        asset = conn.execute("SELECT asset_type, life_stage FROM assets WHERE id = ?", (asset_id,)).fetchone()
        if asset and asset["asset_type"] == "plant":
            target = new_stage if new_stage in PLANT_STAGES else None
            if not target and log_type in AUTO_STAGE:
                auto = AUTO_STAGE[log_type]
                current = asset["life_stage"]
                if current not in PLANT_STAGES or PLANT_STAGES.index(auto) > PLANT_STAGES.index(current):
                    target = auto
            if target:
                conn.execute("UPDATE assets SET life_stage = ? WHERE id = ?", (target, asset_id))
    conn.commit()
    conn.close()
    return log_id


def log_kg_sql(alias="l"):
    """SQL for what one log weighed, in kg (its quantities in g or kg)."""
    return ("(SELECT COALESCE(SUM(CASE WHEN q.units = 'kg' THEN q.value ELSE q.value / 1000.0 END), 0) "
            "FROM quantities q WHERE q.log_id = {a}.id AND q.units IN ('g', 'kg'))").replace("{a}", alias)


def log_xp_sql(alias="l"):
    """SQL for the XP one log earns (heroes.action_xp): its action's base XP, plus its weight (capped) times the
    action's XP per kg."""
    import heroes
    base = "CASE {a}.log_type " + " ".join("WHEN '%s' THEN %d" % kv for kv in heroes.XP_ACTION.items()) + " ELSE %d END" % heroes.XP_BASE
    rate = "CASE {a}.log_type " + " ".join("WHEN '%s' THEN %g" % kv for kv in heroes.XP_PER_KG.items()) + " ELSE 0 END"
    return ("ROUND(" + base + " + (" + rate + ") * MIN(%g, " % heroes.XP_KG_CAP + log_kg_sql(alias) + "))").replace("{a}", alias)


def hero_xp_sql(id_expr="growers.id"):
    """SQL for a hero's XP: every log they made plus every plant or worm bin they look after."""
    import heroes
    return ("(COALESCE((SELECT SUM(" + log_xp_sql("xl") + ") FROM logs xl WHERE xl.grower_id = " + id_expr + "), 0)"
            " + %d * (SELECT COUNT(*) FROM assets xa WHERE xa.grower_id = " % heroes.XP_PLANT + id_expr + "))")


def xp_by_grower(since="", conn=None, until=""):
    """{grower_id: XP earned since a time (ISO text; "" = all time), and before `until` if given}: logs in that time
    and plants added in it."""
    import heroes
    own = conn is None
    conn = conn or get_conn()
    out = {}
    when_l, when_a, args = "", "", ()
    if since:
        when_l, when_a, args = when_l + " AND l.timestamp >= ?", when_a + " AND created_at >= ?", args + (since,)
    if until:
        when_l, when_a, args = when_l + " AND l.timestamp < ?", when_a + " AND created_at < ?", args + (until,)
    for gid, xp in conn.execute("SELECT l.grower_id, SUM(" + log_xp_sql("l") + ") FROM logs l "
                                "WHERE l.grower_id IS NOT NULL" + when_l + " GROUP BY l.grower_id", args):
        out[gid] = out.get(gid, 0) + (xp or 0)
    for gid, n in conn.execute("SELECT grower_id, COUNT(*) FROM assets WHERE grower_id IS NOT NULL" + when_a + " GROUP BY grower_id", args):
        out[gid] = out.get(gid, 0) + heroes.XP_PLANT * n
    if own:
        conn.close()
    return {g: int(round(v)) for g, v in out.items()}


def weighed(asset_id, log_type):
    """How often a plant or worm bin had an action, and the kg weighed in it: {"count", "kg", "last"}."""
    conn = get_conn()
    r = conn.execute("SELECT COUNT(*) AS count, COALESCE(SUM(" + log_kg_sql("l") + "), 0) AS kg, MAX(l.timestamp) AS last "
                     "FROM logs l WHERE l.asset_id = ? AND l.log_type = ?", (asset_id, log_type)).fetchone()
    conn.close()
    return {"count": r["count"], "kg": round(r["kg"] or 0, 2), "last": r["last"]}


def list_growers():
    conn = get_conn()
    rows = conn.execute("""
        SELECT growers.*,
               (SELECT COUNT(*) FROM assets WHERE assets.grower_id = growers.id) AS asset_count,
               (SELECT COUNT(*) FROM logs WHERE logs.grower_id = growers.id) AS log_count,
               (SELECT COUNT(*) FROM logs WHERE logs.grower_id = growers.id
                 AND logs.log_type = 'harvest') AS harvest_count,
               """ + hero_xp_sql("growers.id") + """ AS xp
        FROM growers WHERE growers.deleted_at IS NULL ORDER BY growers.name COLLATE NOCASE
    """).fetchall()
    conn.close()
    return rows


def grower_counts(grower_id):
    """A hero's counts and XP (pass them to heroes.progress(**counts))."""
    conn = get_conn()
    row = conn.execute("""
        SELECT
          (SELECT COUNT(*) FROM assets WHERE grower_id = :g) AS asset_count,
          (SELECT COUNT(*) FROM logs WHERE grower_id = :g) AS log_count,
          (SELECT COUNT(*) FROM logs WHERE grower_id = :g AND log_type = 'harvest') AS harvest_count,
          """ + hero_xp_sql(":g") + """ AS xp
    """, {"g": grower_id}).fetchone()
    conn.close()
    return dict(row)


def hero_name_taken(name, exclude_id=None):
    conn = get_conn()
    row = conn.execute(
        "SELECT id FROM growers WHERE lower(name) = lower(?) AND id != ?",
        (name, exclude_id or -1),
    ).fetchone()
    conn.close()
    return row is not None


def create_hero(name, hero_class, appearance_json, password_hash=None, is_admin=False):
    """Creates a hero (and, with a password_hash, a player account).
    Raises ValueError if the name is taken."""
    if hero_name_taken(name):
        raise ValueError("taken")
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO growers (name, joined_at, hero_class, appearance, password_hash, is_admin) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (name, datetime.now().isoformat(timespec="seconds"), hero_class, appearance_json,
         password_hash, 1 if is_admin else 0),
    )
    conn.commit()
    gid = cur.lastrowid
    conn.close()
    return gid


def update_hero(grower_id, name, hero_class, appearance_json):
    if hero_name_taken(name, exclude_id=grower_id):
        raise ValueError("taken")
    conn = get_conn()
    old = conn.execute("SELECT hero_class, appearance FROM growers WHERE id = ?", (grower_id,)).fetchone()
    conn.execute(
        "UPDATE growers SET name = ?, hero_class = ?, appearance = ? WHERE id = ?",
        (name, hero_class, appearance_json, grower_id),
    )
    if old and (old["hero_class"], old["appearance"]) != (hero_class, appearance_json):
        # (when the look changed: heroes who keep the same look on all their Nevets get the newest one, network.py)
        conn.execute("UPDATE growers SET look_at = ? WHERE id = ?", (datetime.now().isoformat(), grower_id))
    conn.commit()
    conn.close()


def get_grower(grower_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM growers WHERE id = ?", (grower_id,)).fetchone()
    conn.close()
    return row


def get_asset(asset_id):
    conn = get_conn()
    row = conn.execute(
        "SELECT assets.*, growers.name AS grower_name FROM assets "
        "LEFT JOIN growers ON growers.id = assets.grower_id WHERE assets.id = ?", (asset_id,)).fetchone()
    conn.close()
    return row


def list_assets():
    conn = get_conn()
    rows = conn.execute("""
        SELECT assets.*, growers.name AS grower_name
        FROM assets LEFT JOIN growers ON growers.id = assets.grower_id
        ORDER BY assets.created_at DESC
    """).fetchall()
    conn.close()
    return rows


def dashboard_summary():
    conn = get_conn()
    counts = {}
    for stage in PLANT_STAGES:
        counts[stage] = conn.execute(
            "SELECT COUNT(*) c FROM assets WHERE asset_type='plant' AND life_stage=?", (stage,)
        ).fetchone()["c"]
    counts["worm_bins"] = conn.execute(
        "SELECT COUNT(*) c FROM assets WHERE asset_type='worm_bin'"
    ).fetchone()["c"]
    counts["deliveries"] = conn.execute(
        "SELECT COUNT(*) c FROM logs WHERE log_type='delivery'"
    ).fetchone()["c"]
    counts["growers"] = conn.execute("SELECT COUNT(*) c FROM growers WHERE deleted_at IS NULL").fetchone()["c"]
    conn.close()
    return counts


def add_capture(kind, path, taken_at, size_bytes=None, source="manual", online=None):
    conn = get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO captures (kind, path, taken_at, size_bytes, source, online) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (kind, path, taken_at, size_bytes, source, online),
    )
    conn.commit()
    conn.close()


def capture_summary():
    conn = get_conn()
    row = conn.execute("""
        SELECT
            COUNT(*) AS total,
            SUM(kind = 'photo') AS photos,
            SUM(kind = 'video') AS videos,
            SUM(source = 'timelapse') AS timelapse,
            SUM(online = 0) AS offline,
            MAX(taken_at) AS last_at
        FROM captures
    """).fetchone()
    conn.close()
    return {k: (row[k] or 0) if k != "last_at" else row[k] for k in row.keys()}


# ---------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------

def find_grower_by_name(name, include_deleted=False):
    conn = get_conn()
    row = conn.execute("SELECT * FROM growers WHERE lower(name) = lower(?)"
                       + ("" if include_deleted else " AND deleted_at IS NULL"), (name,)).fetchone()
    conn.close()
    return row


def account_count():
    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM growers WHERE password_hash IS NOT NULL AND deleted_at IS NULL").fetchone()[0]
    conn.close()
    return n


def admin_count():
    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM growers WHERE is_admin = 1 AND password_hash IS NOT NULL "
                     "AND deleted_at IS NULL").fetchone()[0]
    conn.close()
    return n


# ---------------------------------------------------------------------
# Recycle bin: deleting a hero only hides it; an admin can restore it
# or delete it for good. Its actions and plants stay in the history.
# ---------------------------------------------------------------------

def delete_hero(grower_id, by_name):
    conn = get_conn()
    conn.execute("UPDATE growers SET deleted_at = ?, deleted_by = ? WHERE id = ? AND deleted_at IS NULL",
                 (datetime.now().isoformat(timespec="seconds"), by_name, grower_id))
    conn.commit()
    conn.close()


def restore_hero(grower_id):
    conn = get_conn()
    conn.execute("UPDATE growers SET deleted_at = NULL, deleted_by = NULL WHERE id = ?", (grower_id,))
    conn.commit()
    conn.close()


def purge_hero(grower_id):
    """Deletes a hero in the bin for good. Its logged actions and plants
    stay, credited to nobody."""
    conn = get_conn()
    if conn.execute("SELECT 1 FROM growers WHERE id = ? AND deleted_at IS NOT NULL", (grower_id,)).fetchone():
        conn.execute("UPDATE assets SET grower_id = NULL WHERE grower_id = ?", (grower_id,))
        conn.execute("UPDATE logs SET grower_id = NULL WHERE grower_id = ?", (grower_id,))
        conn.execute("UPDATE map_features SET created_by = NULL WHERE created_by = ?", (grower_id,))
        conn.execute("UPDATE map_features SET updated_by = NULL WHERE updated_by = ?", (grower_id,))
        conn.execute("DELETE FROM relationships WHERE a_id = ? OR b_id = ?", (grower_id, grower_id))
        conn.execute("DELETE FROM group_members WHERE grower_id = ?", (grower_id,))
        for table in ("event_rsvps", "event_task_people", "event_checkins", "event_feedback", "event_seats"):
            conn.execute(f"DELETE FROM {table} WHERE grower_id = ?", (grower_id,))
        conn.execute("UPDATE event_notes SET grower_id = NULL WHERE grower_id = ?", (grower_id,))
        conn.execute("UPDATE event_headcount SET by_id = NULL WHERE by_id = ?", (grower_id,))
        conn.execute("UPDATE event_checkins SET by_id = NULL WHERE by_id = ?", (grower_id,))
        conn.execute("UPDATE events SET created_by = NULL WHERE created_by = ?", (grower_id,))
        conn.execute("UPDATE event_tasks SET created_by = NULL WHERE created_by = ?", (grower_id,))
        conn.execute("UPDATE tag_scans SET grower_id = NULL WHERE grower_id = ?", (grower_id,))
        conn.execute("DELETE FROM place_crew WHERE grower_id = ?", (grower_id,))
        conn.execute("DELETE FROM net_hero_links WHERE grower_id = ?", (grower_id,))
        conn.execute("DELETE FROM synth_presets WHERE grower_id = ?", (grower_id,))      # (their synth patterns, shared ones too)
        __import__("usage").forget(grower_id, conn)                                      # (their time on Nevet)
        __import__("fights").forget(grower_id, conn)                                     # (their fights)
        conn.execute("UPDATE music_items SET added_by = NULL WHERE added_by = ?", (grower_id,))   # music they added stays
        conn.execute("UPDATE music_queue SET added_by = NULL WHERE added_by = ?", (grower_id,))
        for (tid,) in conn.execute("SELECT table_id FROM game_seats WHERE grower_id = ?", (grower_id,)).fetchall():
            conn.execute("DELETE FROM game_seats WHERE table_id = ?", (tid,))       # (their games go, with everyone's seats)
            conn.execute("DELETE FROM game_tables WHERE id = ?", (tid,))
        conn.execute("UPDATE game_tables SET created_by = NULL WHERE created_by = ?", (grower_id,))
        for table, col in (("places", "status_by"), ("places", "updated_by"), ("place_items", "updated_by"),
                           ("place_moves", "by_id"), ("place_flows", "created_by"), ("place_flows", "sent_by"),
                           ("place_flows", "done_by"), ("pos_terminals", "created_by"), ("pos_orders", "customer_id"),
                           ("pos_orders", "opened_by"), ("pos_orders", "paid_by"), ("pos_orders", "void_by"),
                           ("pos_shifts", "closed_by"), ("payments", "created_by"), ("payments", "confirmed_by"),
                           ("payments", "refunded_by"), ("wallet_moves", "by_id")):
            conn.execute(f"UPDATE {table} SET {col} = NULL WHERE {col} = ?", (grower_id,))
        conn.execute("UPDATE tags SET created_by = NULL WHERE created_by = ?", (grower_id,))
        conn.execute("UPDATE tags SET deleted_at = ?, uid = NULL WHERE kind = 'hero' AND target_id = ? AND deleted_at IS NULL", (_now(), grower_id))
        conn.execute("DELETE FROM growers WHERE id = ?", (grower_id,))
        conn.commit()
    conn.close()


def deleted_heroes():
    conn = get_conn()
    rows = conn.execute("""
        SELECT growers.*,
               (SELECT COUNT(*) FROM assets WHERE assets.grower_id = growers.id) AS asset_count,
               (SELECT COUNT(*) FROM logs WHERE logs.grower_id = growers.id) AS log_count,
               (SELECT COUNT(*) FROM logs WHERE logs.grower_id = growers.id
                 AND logs.log_type = 'harvest') AS harvest_count,
               """ + hero_xp_sql("growers.id") + """ AS xp
        FROM growers WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC""").fetchall()
    conn.close()
    return rows


def set_password(grower_id, password_hash):
    conn = get_conn()
    conn.execute("UPDATE growers SET password_hash = ? WHERE id = ?", (password_hash, grower_id))
    conn.commit()
    conn.close()


def set_admin(grower_id, is_admin):
    conn = get_conn()
    conn.execute("UPDATE growers SET is_admin = ? WHERE id = ?", (1 if is_admin else 0, grower_id))
    conn.commit()
    conn.close()


def touch_login(grower_id):
    conn = get_conn()
    conn.execute("UPDATE growers SET last_login = ? WHERE id = ?",
                 (datetime.now().isoformat(timespec="seconds"), grower_id))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------
# Activity: who did what, per player and for the whole garden.
# grower_id=None means everyone.
# ---------------------------------------------------------------------

def _who(grower_id, col="logs.grower_id"):
    return (f" AND {col} = ?", [grower_id]) if grower_id else ("", [])


def activity_totals(grower_id=None):
    """[(log_type, count)] most frequent first."""
    where, args = _who(grower_id)
    conn = get_conn()
    rows = conn.execute(f"SELECT log_type, COUNT(*) AS n FROM logs WHERE 1=1{where} "
                        f"GROUP BY log_type ORDER BY n DESC, log_type", args).fetchall()
    conn.close()
    return [(r["log_type"], r["n"]) for r in rows]


def activity_count(grower_id=None, since=None):
    where, args = _who(grower_id)
    if since:
        where += " AND logs.timestamp >= ?"
        args.append(since)
    conn = get_conn()
    n = conn.execute(f"SELECT COUNT(*) FROM logs WHERE 1=1{where}", args).fetchone()[0]
    conn.close()
    return n


def daily_activity(grower_id=None, days=14):
    """[(date, count)] for the last `days` days including today, zeros filled in."""
    from datetime import date, timedelta
    start = date.today() - timedelta(days=days - 1)
    where, args = _who(grower_id)
    conn = get_conn()
    rows = conn.execute(f"SELECT substr(timestamp, 1, 10) AS d, COUNT(*) AS n FROM logs "
                        f"WHERE timestamp >= ?{where} GROUP BY d", [start.isoformat()] + args).fetchall()
    conn.close()
    got = {r["d"]: r["n"] for r in rows}
    return [(start + timedelta(days=i), got.get((start + timedelta(days=i)).isoformat(), 0)) for i in range(days)]


def recent_activity(grower_id=None, log_type=None, asset_id=None, since=None, limit=50, offset=0):
    where, args = _who(grower_id)
    if log_type:
        where += " AND logs.log_type = ?"; args.append(log_type)
    if asset_id:
        where += " AND logs.asset_id = ?"; args.append(asset_id)
    if since:
        where += " AND logs.timestamp >= ?"; args.append(since)
    conn = get_conn()
    rows = conn.execute(f"""
        SELECT logs.*, assets.name AS asset_name, assets.asset_type AS asset_type,
               growers.name AS grower_name,
               (SELECT group_concat(trim(printf('%g', q.value) || ' ' || coalesce(q.units, '')), ', ')
                  FROM quantities q WHERE q.log_id = logs.id) AS amount
        FROM logs
        LEFT JOIN assets ON assets.id = logs.asset_id
        LEFT JOIN growers ON growers.id = logs.grower_id
        WHERE 1=1{where}
        ORDER BY logs.timestamp DESC, logs.id DESC
        LIMIT ? OFFSET ?""", args + [limit, offset]).fetchall()
    conn.close()
    return rows


def plants(grower_id=None, current=True):
    """Plants and worm bins; current=True: growing now, False: grown before
    (harvested or archived)."""
    where, args = _who(grower_id, "assets.grower_id")
    state = ACTIVE_STAGES_SQL if current else f"NOT {ACTIVE_STAGES_SQL}"
    conn = get_conn()
    rows = conn.execute(f"""
        SELECT assets.*, growers.name AS grower_name,
               (SELECT MAX(timestamp) FROM logs WHERE logs.asset_id = assets.id) AS last_action
        FROM assets LEFT JOIN growers ON growers.id = assets.grower_id
        WHERE {state}{where}
        ORDER BY assets.asset_type = 'worm_bin', assets.name COLLATE NOCASE""", args).fetchall()
    conn.close()
    return rows


def farm_numbers():
    """Live numbers for the farm: per asset, days since it was last watered
    (a whole-garden watering counts for every plant; never watered counts
    from when it was added) and feedings this month; and this week's totals
    for the farm's chalkboard."""
    from datetime import date, timedelta
    today = date.today()
    week = (today - timedelta(days=6)).isoformat()
    month = today.replace(day=1).isoformat()
    conn = get_conn()
    garden_watered = conn.execute("SELECT MAX(timestamp) FROM logs WHERE log_type = 'watering' AND asset_id IS NULL").fetchone()[0]
    rows = conn.execute("""
        SELECT assets.id, assets.created_at,
               (SELECT MAX(timestamp) FROM logs WHERE logs.asset_id = assets.id AND log_type = 'watering') AS watered,
               (SELECT COUNT(*) FROM logs WHERE logs.asset_id = assets.id AND log_type = 'feeding' AND timestamp >= ?) AS fed
        FROM assets""", (month,)).fetchall()
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]
    grams = one("""SELECT COALESCE(SUM(CASE WHEN q.units = 'kg' THEN q.value * 1000 ELSE q.value END), 0)
                   FROM quantities q JOIN logs ON logs.id = q.log_id
                   WHERE logs.log_type = 'harvest' AND logs.timestamp >= ? AND q.units IN ('g', 'kg')""", week)
    numbers = {
        "week": {
            "actions": one("SELECT COUNT(*) FROM logs WHERE timestamp >= ?", week),
            "harvests": one("SELECT COUNT(*) FROM logs WHERE log_type = 'harvest' AND timestamp >= ?", week),
            "kg": round(grams / 1000.0, 1),
            "waterings": one("SELECT COUNT(*) FROM logs WHERE log_type = 'watering' AND timestamp >= ?", week),
            "feedings": one("SELECT COUNT(*) FROM logs WHERE log_type = 'feeding' AND timestamp >= ?", week),
            "growing": one(f"SELECT COUNT(*) FROM assets WHERE {ACTIVE_STAGES_SQL}"),
            "heroes": one("SELECT COUNT(DISTINCT grower_id) FROM logs WHERE timestamp >= ? AND grower_id IS NOT NULL", week),
        },
        "month_feedings": one("SELECT COUNT(*) FROM logs WHERE log_type = 'feeding' AND timestamp >= ?", month),
        "assets": {},
    }
    conn.close()
    now = datetime.now()
    for r in rows:
        last = max([t for t in (r["watered"], garden_watered) if t] or [r["created_at"]])
        try:
            dry = max(0.0, (now - datetime.fromisoformat(last)).total_seconds() / 86400.0)
        except (TypeError, ValueError):
            dry = 0.0
        numbers["assets"][r["id"]] = {"dry": round(dry, 1), "fed": r["fed"]}
    return numbers


def last_logs(log_type):
    """{asset_id: timestamp of its latest log of this type}."""
    conn = get_conn()
    rows = conn.execute("SELECT asset_id, MAX(timestamp) FROM logs WHERE log_type = ? AND asset_id IS NOT NULL "
                        "GROUP BY asset_id", (log_type,)).fetchall()
    conn.close()
    return {r[0]: r[1] for r in rows}


def player_activity():
    """Per player: total actions, actions this week, favourite action, last action."""
    from datetime import date, timedelta
    week = (date.today() - timedelta(days=6)).isoformat()
    conn = get_conn()
    rows = conn.execute("""
        SELECT growers.id, growers.name,
               COUNT(logs.id) AS total,
               SUM(CASE WHEN logs.timestamp >= ? THEN 1 ELSE 0 END) AS week,
               MAX(logs.timestamp) AS last_action,
               (SELECT log_type FROM logs l2 WHERE l2.grower_id = growers.id
                 GROUP BY log_type ORDER BY COUNT(*) DESC LIMIT 1) AS favourite,
               (SELECT COUNT(*) FROM assets WHERE assets.grower_id = growers.id
                 AND (assets.life_stage IS NULL OR assets.life_stage NOT IN ('harvested', 'archived'))) AS growing
        FROM growers LEFT JOIN logs ON logs.grower_id = growers.id
        WHERE growers.deleted_at IS NULL
        GROUP BY growers.id
        HAVING total > 0 OR growing > 0
        ORDER BY total DESC, growers.name COLLATE NOCASE""", (week,)).fetchall()
    conn.close()
    return rows


def list_players():
    """Heroes that can log in, most recently active first (for the login picker)."""
    conn = get_conn()
    rows = conn.execute("""SELECT * FROM growers WHERE password_hash IS NOT NULL AND deleted_at IS NULL
                           ORDER BY last_login IS NULL, last_login DESC, name COLLATE NOCASE""").fetchall()
    unclaimed = conn.execute("SELECT * FROM growers WHERE password_hash IS NULL AND deleted_at IS NULL "
                             "ORDER BY name COLLATE NOCASE").fetchall()
    conn.close()
    return rows, unclaimed


def assets_by_ids(ids):
    if not ids:
        return []
    conn = get_conn()
    rows = conn.execute(f"SELECT * FROM assets WHERE id IN ({','.join('?' * len(ids))})", list(ids)).fetchall()
    conn.close()
    return rows
