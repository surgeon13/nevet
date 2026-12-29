# API reference

The web app runs on port 8000. All routes are relative to
`http://<pi-ip>:8000`.

## Pages (browser routes)

Every page needs a logged-in player except `/login`, `/register`,
`/join`, `/e/<id>`, `/cards/import`, `/api/site`, `/healthz` and `POST /api/stats` (API key). All POST forms carry a
`_csrf` token. Visitors without an account can also open these pages as
viewers, GET only (`webapp/viewers.py`, when the admin allows guests): `/`,
`/farm` (with `/api/farm/live`, `/api/games/now` and `/extras/...`), `/time`,
`/leaderboards` (`/stats`), `/digest`, `/powers`, `/growers`, `/growers/<id>`,
`/activity`, `/assets`, `/assets/<id>`, `/events` and `/t/<code>`, plus
`/gallery` and `/media/...` if guests may see photos. The one POST a viewer may send is `/api/time` (their time,
nameless). Any other viewer POST gets
a redirect to `/login?why=join` (or `403` with a JSON error under `/api/`);
other pages redirect to `/login?why=members`.

| Method | Path | Description |
|---|---|---|
| GET | `/` | Dashboard: 3D hub (tap the brain for the farm, ⓘ for About), last 3 photos, garden activity (Everyone / Just me) |
| GET, POST | `/login` | Tap-your-hero picker + password |
| GET, POST | `/register` | Sign up (or claim an existing hero without a password); `?name=` prefills |
| POST | `/logout` | Log out |
| GET, POST | `/account` | Change your password |
| GET, POST | `/log` | Log an action (watering, pruning, harvest...) on one or more plants or the whole garden; `?asset=ID` preselects a plant |
| GET, POST | `/plants/new` | Add a plant or worm bin (logs the planting as your action); optional `species` (catalog id, otherwise from the name) |
| GET | `/activity` | Full history; filters `who`, `type`, `plant`, `period` (7/30/90), `page` |
| GET | `/growers` | Heroes roster |
| GET | `/growers/<id>` | Hero profile: level/XP, gear, growing now, grown before, actions |
| GET, POST | `/growers/<id>/customize` | Edit hero look (own hero, or admin) |
| POST | `/growers/<id>/password` | Admin sets a new password for a player |
| POST | `/growers/<id>/delete` | Move a hero to the recycle bin (own hero with `password`, or admin; never the last admin) |
| GET | `/recycle-bin` | Deleted heroes (admin) |
| POST | `/recycle-bin/<id>/restore` | Bring a hero back (admin) |
| POST | `/recycle-bin/<id>/purge` | Delete a binned hero for good; its plants and actions stay, unassigned (admin) |
| POST | `/recycle-bin/empty` | Delete every binned hero for good (admin) |
| GET | `/farm` | The farm: all heroes doing a group activity in 3D (`?act=harvest`/`water`/`plant`/`campfire`/`party` starts on one; otherwise auto). Built from the garden map when areas are drawn (`garden_map.farm_layout()`), with this week's numbers and each plant's days since watering (`farm_db.farm_numbers()`) |
| GET | `/map` | Garden map: draw beds/areas, paths and points, pin plants; `?asset=ID` shows (or starts pinning) that plant, `?place=ID` opens a place's panel |
| GET | `/map/control` | The control room for the garden map's places (venues, farm stand, storage) |
| GET | `/events/<id>/map` | An event's map (`?place=ID` opens a place's panel) |
| GET | `/events/<id>/menu`, `/events/<id>/menu/cards` | The event's menu (open to everyone if its organizer says so), and QR cards for the tables |
| GET | `/events/<id>/plan` | The event's venue plan: rooms, tables and seats |
| GET | `/events/<id>/control` | The event's control room: every point of sale and service live, alerts, the supplies board |
| GET/POST | `/pos` | Registers: every register you can sell at (members); POST `name`, `preset` (or empty), `where` (an event's id, or empty for the garden) makes a new register in one step and opens it with `?new=1` |
| GET | `/pos/<id>` | POS mode: the register of one point of sale (the crew, the admin, or anyone while it has no crew); `?new=1` shows the first-time tips |
| GET | `/map/export.geojson` | Download the whole garden map as a GeoJSON file |
| GET | `/assets` | Plants: 3D garden + table with a picture of each plant |
| GET | `/assets/<id>` | One plant: 3D model (tap a stage to see it), full history |
| POST | `/assets/<id>/species` | Pick which plant model it's drawn with: `species` = a catalog id, or `auto` (from the name) |
| GET | `/gallery` | Photos/videos grouped by date |
| GET | `/media/<path>` | One media file (guarded to stay inside `CAMERA_BASE_DIR`) |
| GET | `/leaderboards` | The Leaderboards tab (`/stats` still works): the hero ranking by XP with a podium (`?period=7`, `30` or `all`: XP earned in that time), top fives (most active, steadiest rhythm, harvest, strongest fighters, glory, goals, inviters, catchers), the mud arena (glory, records, the tournament's bracket, the hall of champions), football, the latest matches, and the stats other programs send |
| GET | `/settings` | ⚙️ Settings (members; the gear in the top bar): you, the look, this farm (more for admins), System (the logs and `sysinfo.facts()`: version from `.git`, device, uptime, Python, database size, free space) |
| GET | `/logs` | System logs (watchdog, capture, web app, updates), refreshes every 5s; under Settings › System |
| GET | `/manifest.webmanifest`, `/sw.js`, `/offline` | the home-screen app: its name and icons, its service worker, and the page it shows when Nevet is out of reach |
| GET | `/healthz` | `ok` when the app and database respond (used by the watchdog and updater) |
| GET | `/powers` | How fighting powers work: the formula, exponential levels, the fractal rhythm, the Mandelbrot set with every hero on it, the bout rules and everyone's powers |
| GET | `/api/games/now` | `?mode=campfire`: the current and next slot of the mud tournament (a bout or the champion's `ceremony`); `?mode=play`: the current and next football match. Made on first ask (JSON: `now`, `mode`, `arena`, `football`, `timing`, `tournament`). Each bout has its `round`, `bout` of `bouts`, `stage` (group / semi / final), `advance` (who goes through), `style`, `fighters` (id, name, corner, level, effective power, spirit) and `events` (`t` seconds from the bell, `a` attacker, `d` defender, `m` move, `r` hit / ko / dodge / slip, `p` points); each match its `teams` (the keeper last), `keepers`, `events` (`t` from kick-off, `type` goal / save / miss, `team`, `by`, `assist`, `keeper`) and `score` |
| GET | `/join` | Short link in the welcome screen's QR code: counts the scan, then sign-up (`?i=` invite code). Public |
| GET | `/i/<code>` | A player's own invite link: logs the visit (once per visitor) in the invite log, then sign-up with their code filled in and "<name> invited you". A logged-in player goes to that hero's page. An old or unknown code shows "This invite link has expired". Public |
| POST | `/growers/<id>/inviter` | Who invited this hero (`inviter` = hero id; `clear=1` for admins). The hero can set it once; admins can always change it. A loop is refused |
| GET | `/time` | The farm story; `?view=tree` opens the mother tree, `&hero=<id>` focuses a hero's branch. The page's data includes `tree` (`nodes`: id, name, joined, by, via, color, kids; `links`: a, b, kind, group, la, lb, date) and `counts` |
| GET, POST | `/events` | All events (now, upcoming, past); POST creates one (`venue_id`: a venue on the garden map; an empty place and capacity are taken from it) |
| GET | `/events/<id>` | One event: answers, volunteers, check-ins, walk-in counter, log, feedback, photos, numbers, Invite card. `?join=1` (from a QR code) highlights "Are you coming?" |
| POST | `/events/<id>/rsvp` | `answer` = going / maybe / no / clear, `guests`, `bring`, optional `next`. With `X-Requested-With: fetch` it answers JSON: `{ok, error, answer, going, maybe, expected}` (the dashboard's one-tap buttons) |
| GET | `/e/<id>` | An event's short link (its QR code). Counts the scan once per visitor; players go to the event, visitors see the invitation (event details only, no names) and log in or sign up (`?i=` invite code), then land on the event. Public |
| GET | `/events/<id>/qr.svg` | The event's QR code as SVG; `?download=1` saves it, `?invite=1` (admin) adds the invite code |
| GET | `/events/<id>/poster` | Printable A4 poster with the event's QR code; `?invite=1` (admin) adds the invite code |

## JSON API

### `POST /api/stats`

Logs one game-stats snapshot. Used by `webapp/game_stats.py` internally,
or callable directly (e.g. from other code/devices on the network).

**Headers:**
```
X-API-Key: <WEBAPP_API_KEY>
Content-Type: application/json
```

**Body** (all fields optional — send only what you have; omitted fields
are stored as `NULL` for that row):
```json
{
  "xp": 120,
  "time_played": 3600,
  "compost": 3.5,
  "credits": 50,
  "plant_growth": 0.82,
  "extra": "anything you want to note"
}
```

**Response:** `200 {"ok": true}` on success, `401` if `X-API-Key` is
missing or wrong.

**Example:**
```bash
curl -X POST http://<pi-ip>:8000/api/stats \
  -H "X-API-Key: $WEBAPP_API_KEY" -H "Content-Type: application/json" \
  -d '{"xp": 120, "compost": 3.5, "credits": 50}'
```

Each call inserts a new row into the `stats_log` SQLite table — it's a
log, not an upsert, so `/stats` always shows the single latest row as
"current" and the rest as history.

### `GET /api/site`

This Nevet site for other sites (public, no login): `{"name", "url", "key", "fingerprint", "nevet_cards": 1}`.
`key` is the site's Ed25519 public key (base64url) that signs its hero cards (`webapp/cards.py`,
`webapp/ed25519.py`); `fingerprint` is the first 16 hex digits of its SHA-256, in groups of four.

A hero card (`<name>.nevetcard.json`, or as text: `NEVETCARD1:` + base64url(zlib(JSON))):
`{"nevet_card": 1, "id", "hero": {"name", "class", "appearance", "joined"}, "home": {"name", "url", "key"},
"passport": {"level", "xp", "rank", "actions", "plants", "harvest_kg", "worm_kg", "events"}, "issued", "sig"}`.
`sig` is the Ed25519 signature (base64url) of the card without `sig`, as JSON with sorted keys and no spaces.

### The Nevet network (`network.py`)

[NETWORK.md](NETWORK.md) explains it. `POST /api/net/sync` is public (no login, no CSRF): every call must be signed
by a linked Nevet's key, or carry a valid invite token.

Call and answer: `{"nevet_net": 1, "from": {"key", "name", "url"}, "to": "<the other's key>", "at": "<ISO time>",
"have": {"<a Nevet's key>": <the last entry number held>}, "entries": [...], "invite": "<token>" (optional), "sig"}`.
`sig` is the Ed25519 signature (base64url) of the rest, as JSON with sorted keys and no spaces; `at` may be up to a
day off. An entry: `{"nevet_net": 1, "origin", "seq", "kind": "site" | "hero" | "hello", "ref", "body", "at", "sig"}`,
signed by `origin`; a newer `seq` about the same `kind` and `ref` replaces the older, and a `hero` with
`body: null` is removed. Answers: `200`, `400` (not a call for this Nevet, or the time is more than a day off),
`401` (bad signature), `403` (not linked, or blocked), `413` (over 3 MB).

| Method | Path | Does |
|---|---|---|
| POST | `/api/net/sync` | Swap feeds with a linked Nevet (above) |
| GET, POST | `/network` | The Network page (members): `action` = `share` (`share`, `same_look`), `claim` (`site`, `ref`), `unclaim` (`site`); admins also `settings` (`site_name`, `url`, `area`, `about`), `invite`, `join` (`code`), `sync`, `unlink` / `block` (`key`) |

### `GET /api/logs`

Requires session login (log in via `/login` first in the same browser/
client — this is not the `X-API-Key` mechanism). Returns the last 150
lines of each log file:

```json
{
  "watchdog": ["2026-09-22 09:12:01 OK  latency=14ms signal=78%", "..."],
  "capture": ["2026-09-22 09:10:00 Photo #0042: saved ...", "..."],
  "webapp": ["2026-09-22 09:09:55 INFO Successful login from 10.0.0.5", "..."]
}
```

### Garden map (`/api/map/...`)

Used by the map page; all need a logged-in session, and every `POST`
needs the page's CSRF token in an `X-CSRF-Token` header. Geometry is
GeoJSON in WGS84 (`[longitude, latitude]`).

| Method | Path | Does |
|---|---|---|
| GET | `/api/map/features` | All map items as a GeoJSON `FeatureCollection` |
| POST | `/api/map/features` | Add one: `{"kind", "category", "name", "notes", "color", "geometry"}`; for a plant pin `{"kind": "asset", "asset_id", "geometry"}` (pinning an already pinned plant moves its pin) |
| POST | `/api/map/features/<id>` | Change any of `name`, `category`, `notes`, `color`, `geometry` |
| POST | `/api/map/features/<id>/delete` | Remove (soft delete, can be undone) |
| POST | `/api/map/features/<id>/restore` | Undo a removal |
| GET | `/api/map/deleted` | The 10 most recently removed items |
| POST | `/api/map/home` | Admin: save `{"lat", "lng", "zoom"}` as the view the map opens on |

Kinds and their categories: `area` (Polygon) bed, zone, greenhouse,
orchard, herbs, lawn, compost, water, wild, seating, community, venue,
other;
`path` (LineString) path, irrigation, fence, other; `point` (Point) tap,
compost, tree, tools, seat, hive, rain, gate, node, venue, stand, store,
note; `asset` (Point)
a plant or worm bin. Each feature's `properties` also carry
`category_label`, `area_m2` or `length_m`, `created_by`, `updated_by` and
their times; plant pins add the plant's `name`, `variety`, `stage` and
`owner`; points and areas add `place` (`pos`, `hosts_events`, `capacity`,
`hours`, `offer`, `status`).

### Places, supplies and the control room (`/api/places/...`, `/api/flows`)

Members only (a logged-in session, `X-CSRF-Token` on every `POST`). Each
place call answers with the whole place: its settings (`hosts_events`,
`capacity`, `pos`, `hours`, `offer`, `status`, `currency`,
`member_discount`, `receipt_note`), `crew`, `items` (`item`, `unit`,
`qty` (stock: `null` = not counted), `low`, `price_cents` (`null` = not for
sale), `section`, `sold`, `sold_today`, `low_now`, `out`), `sales`
(`orders`, `total_cents`, `open_tabs`), `flows`, its `events` (venues) and
`can_run`.

| Method | Path | Does |
|---|---|---|
| GET/POST | `/api/places/<id>` | A map point's or area's place; POST changes any of `hosts_events`, `capacity`, `pos`, `hours`, `offer`, `member_discount`, `currency`, `receipt_note` |
| POST | `/api/places/<id>/status` | `{"status": "open" \| "busy" \| "closed" \| "help" \| "out", "note"}` |
| POST | `/api/places/<id>/crew` | `{"join": true}` yourself (only while it has no crew), or `{"join", "grower_id"}` (the crew) |
| POST | `/api/places/<id>/items[/<item_id>]` | Add (or change) an item: `item`, `price`, `section`, `qty`, `unit`, `low` |
| POST | `/api/places/<id>/items/<item_id>/tap` | One more sold or served (`{"n": -1}` takes one back) |
| POST | `/api/places/<id>/items/<item_id>/delete` | Remove an item from the menu (past sales keep it) |
| POST | `/api/places/<id>/preset` | `{"preset": "farm" \| "bar" \| "club" \| "restaurant" \| "shop" \| "members" \| "festival"}` adds a starter menu |
| POST | `/api/flows` | Supplies: `{"to_id", "from_id" (null: from anyone), "item", "qty", "unit", "note", "send"}` (`send`: on the way now) |
| POST | `/api/flows/<id>/send` \| `arrive` \| `cancel` | Moves them along (`send` may say `{"from_id"}`); the stock follows |
| GET, POST | `/api/events/<id>/menu` | The event's menu. POST (organizer, admin), with the `version` you read: `doc` saves it (`push`: ids of changed things to bring to their register, `drop`: register items to take off sale), or `paste` (a typed list), `bring` (a register's id), `copy` (an event's id); `register` (a name) makes a new register. 409 with the newest menu if somebody saved in between |
| GET, POST | `/api/events/<id>/plans` | The event's venue plans with their seats, and who's coming. POST (organizer, admin) makes one: `name`, `template` or `copy` (a plan's id) |
| POST | `/api/plans/<id>`, `/api/plans/<id>/delete` | Save `doc` over `version` (organizer, admin; 409 with the newest plans if somebody saved in between), or delete it |
| GET, POST | `/api/plans/<id>/image` | The picture to trace over: the raw JPEG, PNG or WebP (3 MB at most), empty to remove it |
| POST | `/api/plans/<id>/seat` | `{item, n, hero}` or `{item, n, name}` gives a seat, `{auto: true}` seats everyone (organizer, admin); `{item, n, me: true}` takes one if the plan is open, `{leave: true}` gives it up |
| GET | `/api/map/board`, `/api/events/<id>/board` | The control room: `places`, `flows`, `alerts` (worst first), `totals`, the `event` |

### The register (`/api/pos/<place_id>/...`)

Only the place's crew (or anyone while it has no crew, and the admin).
Prices always come from the menu on the server; amounts are in cents.

| Method | Path | Does |
|---|---|---|
| GET | `/api/pos/<id>` | The register: place, menu items, `terminals`, open `tabs`, today's `summary`, payment `methods`, `presets` |
| POST | `/api/pos/<id>/terminals` | Add a register `{"name"}`; `/terminals/<tid>/delete` removes one |
| POST | `/api/pos/<id>/orders` | `{"lines": [{"item_id", "qty"}], "action": "keep" \| "pay", "method": "cash" \| "card" \| "tokens" \| "other", "given" (cash), "id" (a tab), "terminal_id", "label", "customer_id", "discount_pct", "note", "custom": [{"name", "price"}] (typed-in amounts, up to 20), "client_ref" (the device's id for this sale: sending it again returns the same order, never a second sale), "at" (when a sale made offline happened, local time, up to 2 days back)}` → `{"order", "state"}` |
| GET | `/api/pos/<id>/orders/<oid>` | One order with its lines (a receipt, or a tab to carry on) |
| POST | `/api/pos/<id>/orders/<oid>/void` | Void a sale or drop a tab `{"reason"}`; the stock comes back |
| GET | `/api/pos/<id>/members?q=` | Heroes to put on an order, with their visits and spend here |
| GET | `/api/pos/<id>/report` | Sales since `?since=` (default: today, or the event): totals, `by_method`, `by_item`, `by_hour`, `by_terminal`, `by_seller`, voids, open tabs, `recent`; `?shift=1&terminal=` for the shift on now |
| POST | `/api/pos/<id>/close` | Close the shift: `{"terminal_id", "float", "counted", "note"}` → expected cash and the difference |
| GET | `/pos/<id>/sales.csv` | Every sale line (no customers' names) |
| POST | `/api/pos/<id>/orders` with `"method": "online", "account"` (or `"method": "link"`) | Starts an online payment: the order stays open and `order.payment` has the `link`, a `qr_svg` and its `status` |
| GET | `/api/pos/<id>/payments/<pid>` | A waiting payment's status (asks the provider every few seconds); `paid` comes with the `order` |
| POST | `/api/pos/<id>/payments/<pid>/cancel` \| `confirm` \| `refund` | Stop waiting; confirm a payment-link payment by hand; refund one (`{"by_hand": true}` when done in the payment app) |
| POST | `/api/pos/<id>/orders/<oid>/void` | Also `{"by_hand": true}`; answers `refunds` (a BTCPay refund comes as a `link` and `qr_svg`) |
| POST | `/api/pos/<id>/wallet/topup` | `{"customer_id", "amount", "method", "account", "given", "terminal_id"}` |
| POST | `/api/pos/<id>/wallet/cashout` | `{"customer_id", "amount"}` (no amount: all of it, in cash) |
| GET | `/api/pos/<id>/wallet/<hero_id>` | A member's balance and latest moves (the crew) |

### Self-service (`kiosk.py`)

A device turned into a self-service register is signed out: it reaches only these (anything else redirects to
its kiosk page, or answers `403` under `/api/`). The crew can call them too, to try it.

| Method | Path | Does |
|---|---|---|
| GET/POST | `/kiosk/<id>` | The kiosk: the customers' screen on the kiosk device; for the crew, the setup page (`?try=1`: the customers' screen while signed in). POST (crew) signs this device out and makes it the kiosk |
| POST | `/kiosk/exit` | The device stops being a kiosk; on to sign in |
| GET | `/api/kiosk/<id>` | `place` (name, currency, `open`, hours), `items` (`id`, `item`, `price_cents`, `section`, `unit`, `out`, `few`: no stock counts or sales), `ready`, `test` |
| POST | `/api/kiosk/<id>/orders` | `{"lines": [{"item_id", "qty"}], "client_ref"}` → `{"order", "payment"}` with the payment's `link` and `qr_svg`. Not more than is in stock; drops whatever an earlier customer left unpaid there; the same `client_ref` again returns the same order |
| GET | `/api/kiosk/<id>/payments/<pid>` | How it's going: `pending`, `paid` (with `order`: `number`, `total_cents`, `lines`), `failed`, `expired`, `cancelled` |
| POST | `/api/kiosk/<id>/payments/<pid>/cancel` | The customer gave up: the payment stops and the order is dropped (its stock comes back) |

### The games corner (`tables.py`, `chess.py`)

Members only (visitors get `403` or the sign-in page). A table's `state` is the game's own JSON (`chess.py`):
squares are `"x,y"` from Red's (or white's) bottom left, a piece is `[seat, type, moved, promoted]`.

| Method | Path | Does |
|---|---|---|
| GET, POST | `/games` | The lobby; POST `game` (`chess`, `chess4`), `mode` (`teams`, `ffa`), `sit` (a seat number, or `all` for one device) makes a table |
| GET | `/games/<id>` | A table: the board, its seats and heroes |
| GET | `/api/tables/<id>?v=<version>` | The table as the asking player sees it (`board`, `turn`, `check`, `seats`, `mine`, `legal` on your turn, `history`, `result`); `{"v", "same": true}` when nothing changed since that version |
| POST | `/api/tables/<id>` | `{"action": "sit" \| "leave", "seat"}`, `{"action": "move", "from": "x,y", "to": "x,y", "promo": "Q"}`, `{"action": "resign"}`, `{"action": "draw", "answer": "offer" \| "accept" \| "decline"}`, `{"action": "undo"}` (one device), `{"action": "cancel"}` (who made it, before it starts) |
| GET | `/api/tables/live` | The two-player game moved most recently in the last hour (`id`, `board`, `moves`), for the 3D farm's chess table |
| GET | `/games/<id>/screen` | Texas Hold'em: the table screen (never anyone's own cards before the showdown) |

Texas Hold'em (`holdem.py`): POST `/games` with `game=holdem` (`sit`: a seat, or empty to set up from the screen;
admins: `action=cards_mode`, `cards_mode` = `all` / `adults` / `off`). On `/api/tables/<id>`: `{"action": "start"}`
(two or more seated), `"fold"`, `"check"`, `"call"`, `{"action": "raise", "amount": <your whole bet this round>}`,
`"allin"`, `"next"` (the next hand), `"fold_for"` (whoever set it up, after 45 s), `"leave"`. GET `?screen=1` is the
table screen's view. A player's view adds `hand`, `hint` and `options` (`check`, `call`, `min_to`, `max_to`); the
cards of others appear only under `shown` at the showdown.

Durak (`durak.py`) and Plots & Sprouts (`plots.py`): POST `/games` with `game=durak` (`mode` = `throw` / `pass`) or
`game=plots` (`mode` = `short` / `full`), and `bots` = 1-5 to start at once against the computer. Both: `{"action":
"bots", "n"}` (before the start), `"start"`, `"leave"` (the computer takes over), `"play_for"` (one move for someone away
45 s), `"again"` → `{"go"}`. A GET also makes the computer's next move when it's due. Durak: `{"action": "card", "card",
"on"?}`, `{"action": "pass", "card"}`, `"take"`, `"done"`; only your own view has `hand` and `options`. Plots & Sprouts:
`"roll"`, `"fee"`, `"boots"`, `"buy"`, `"auction"`, `{"action": "bid", "amount"}`, `"pass"`, `"settle"`, `"giveup"`,
`"end"`, `{"action": "grow" | "cut" | "lend" | "back", "plot"}`, `{"action": "trade", "to": <seat>, "give", "get", "pay",
"ask"}`, `"accept"`, `"decline"`, `"withdraw"`; `options.can` and `options.plots` say what's allowed now.

### The party synth's patterns (`synth.py`)

| Method | Path | Does |
|---|---|---|
| GET | `/api/synth` | `{"mine", "shared", "styles", "member"}`: your patterns, the ones others shared here (`by`), and the starter styles (`when`, `where`, `about`, `try`). Each has its `data`. A visitor gets the styles only |
| POST | `/api/synth` | `{"action": "save", "name", "data", "shared", "id"?}` (with `id`: save over one of yours) → the lists and `saved`; `{"action": "share", "id", "shared"}`; `{"action": "delete", "id"}` (yours, or any shared one for an admin); `{"action": "code", "data"}` → `{"code"}`; `{"action": "decode", "code"}` → `{"data"}` |

A pattern's `data`: `bpm` (60-300), `swing` (0-0.6), `scale` (`phrygian`, `minor`, `minorPent`, `harmMinor`,
`chromatic`), `acid` (16 × `{active, degreeIndex, accent, slide, octave}`: notes are steps of the scale, A1 + `p303.tune`
at the bottom), `drums` (`bd`, `sd`, `cp`, `ch`, `oh`, `rs`: 16 × true/false each), `p303` (`wave`, `cutoff`, `reso`,
`depth`, `decay`, `accent`, `drive`, `tune`), `p909` (`level`, `tune`, `decay` per drum) and `mute` (`tb303`, `tr909`).
Values out of range are brought into it; a pattern without 16 steps gets `400`.

### Music (`music.py`)

Members only (visitors get `403`, or the sign-in page). An item: `id`, `source` (`bandcamp`, `soundcloud`, `mixcloud`),
`kind`, `url` (on the service), `title`, `artist`, `image`, `added_by` / `by`, `src` and `src_play` (the service's own
player, without and with autoplay; only ever `bandcamp.com/EmbeddedPlayer/`, `w.soundcloud.com/player/` or a Mixcloud
`/widget/iframe/`), `height`.

| Method | Path | Does |
|---|---|---|
| GET | `/music` | The music page: add, listen, the party queue |
| GET | `/music/speaker` | The party speaker: plays the queue |
| GET | `/api/music?v=<version>&part=party` | `{"v", "party": {"now", "next"}, "items", "me", "admin"}` (`part=party`: without `items`); `{"v", "same": true}` when nothing changed. `now` and each of `next` add `qid` and `queued_by` |
| POST | `/api/music` | `{"action": "add", "link", "queue"?}` (a link or an embed code; `note` says what happened), `{"action": "remove", "id"}` (who added it, or an admin), `{"action": "queue", "id"}`, `{"action": "unqueue", "qid"}`, `{"action": "next", "qid"?}` (with `qid`: only if that's still playing), `{"action": "clear"}` (admins) |

To look a link up, the station fetches only from the services (https, their hosts, redirects only among them):
SoundCloud's and Mixcloud's oEmbed, and the Bandcamp page (its `bc-page-properties` or `og:video`).

### Payments: providers and the public pages (`payments.py`, [PAYMENTS.md](PAYMENTS.md))

| Method | Path | Does |
|---|---|---|
| POST | `/api/pay/webhook/<account>` | A provider's confirmation (public, no CSRF). PayPlus: `hash` header = base64 HMAC-SHA256 of the body with the secret key, `User-Agent: PayPlus`; BTCPay: `BTCPay-Sig: sha256=<hex HMAC>`. Then Nevet asks the provider and compares the amount. `401` for a bad signature |
| GET, POST | `/pay/test/<pid>?t=` | The test account's pretend checkout (`PAY_TEST=1`), signed link |
| GET | `/pay/done/<pid>?t=` | Where a customer's phone lands after paying: paid, waiting or not |
| GET | `/wallet` | Your own wallet: balance and every move |

### Time on Nevet, numbers and fights (`usage.py`, `fights.py`)

| Method | Path | Does |
|---|---|---|
| GET | `/api/catches?days=` | What each hero tapped away on the 3D farm: `{"board": [{"id", "name", "total", "kinds": {kind: n}, "rank"}], "kinds"}` |
| POST | `/api/time` | A page's time report from `static/js/nevet-time.js`: JSON `{"t": {place or "farm.<part>": seconds}, "v": {place: visits}, "h": {hero_id: seconds}, "m": {mark: {"n", "best"}}}`, or a form with `data` (that JSON) and `_csrf` when the page is put away (`sendBeacon`). Unknown places and parts are dropped, at most 900 s a report. Guests may send it too (nameless, as grower 0; one report per 10 s per address, else `429`). Returns `{"ok", "added"}` |
| GET | `/numbers` | 📊 Nevet in numbers (members; `?period=7`, `30` or `all`): time by place and farm part, busy hours and weekdays, your own time, the newer parts' counts, everyone's time (admins) |
| GET | `/api/fights` | Members: everyone's fight record (`?days=` for a window, default all time): `board` (each hero's `fights`, `wins`, `losses`, `draws`, `ratio`, `win_pct`, `opponents`, `rank`, best ratio first), `grid` (`heroes` and `cells[a][b] = [wins, losses, draws]`), `kinds` |
| GET | `/api/fights/<grower_id>` | Members: one hero's record: totals, `ratio`, `win_pct`, `unbeaten`, `best_streak`, `streak` (`kind`, `n`), `kinds` (each game), `opponents` (each with their record and the last fight), `nemesis`, `favourite`, `rival`. `404` for no such hero |

`/api/games/now?mode=campfire` (the farm's arena) also gives each bout's `h2h`: the wrestlers' fights with each other
before it, `{"<a>-<b>": [a's wins, b's wins, draws]}` (a < b).

### `GET /api/places.json`

The garden map's places (or `?event=<id>`) as GeoJSON for other programs
and Nevet sites: each place a Point with its status, hours, offer,
capacity, items (stock, prices, sold today) and sales totals; each supply
on the move a LineString from one place to the other; plus `totals` and
`alerts`. No names of people. Same access as `/api/map.geojson`: a
logged-in browser or `X-API-Key`.

```bash
curl -H "X-API-Key: $WEBAPP_API_KEY" "http://<pi-ip>:8000/api/places.json?event=3"
```

### `GET /api/map.geojson`

The same `FeatureCollection` for other programs, for example another
Nevet garden sharing its map: send `X-API-Key: <WEBAPP_API_KEY>` (only
accepted once the key has been changed from the default), or call it
from a logged-in browser.

```bash
curl -H "X-API-Key: $WEBAPP_API_KEY" http://<pi-ip>:8000/api/map.geojson
```

## Database schema

**`farm.db`** (`FARM_DB`, default `~/webapp/farm.db`), created and
migrated automatically by `webapp/farm_db.py`:

| Table | What it holds |
|---|---|
| `growers` | Heroes/players: `name`, `hero_class`, `appearance` (JSON), `password_hash`, `is_admin`, `last_login`, `deleted_at` / `deleted_by` (set while in the recycle bin) |
| `assets` | Plants and worm bins: `name`, `asset_type`, `variety`, `life_stage`, `grower_id` (owner), `species` (3D model picked by a player; NULL = worked out from the name, see `webapp/plants.py`) |
| `logs` | Actions: `log_type`, `asset_id` (NULL = whole garden), `grower_id` (who did it), `timestamp`, `notes`, `recipient` |
| `quantities` | Amounts attached to a log (harvest weight, pieces given away) |
| `captures` | Every photo/video the camera took |
| `map_features` | Garden map items: `kind` (area / path / point / asset), `category`, `name`, `notes`, `color`, `geometry` (GeoJSON), `asset_id` (plant pins), `created_by` / `updated_by` (growers.id) with times, `deleted_at` (removed, can be restored) |
| `places` | What a map point or area does as a place (`feature_id` = map_features.id): `hosts_events`, `capacity`, `pos`, `hours`, `offer`, `status` (+ `status_note`, `status_at`, `status_by`), register settings `currency`, `member_discount`, `receipt_note` (NULL = by its type / the default) |
| `place_crew` | Who runs a place: `feature_id`, `grower_id`, `since` |
| `place_items` | What a place has: `item`, `unit`, `qty` (stock; NULL = not counted), `low`, `price_cents` (NULL = not for sale), `section`, `sort`, `deleted_at` |
| `place_moves` | Every stock change and status: `kind` (sold (minus = given back), set (counted), in, out, status), `qty`, `note`, `flow_id`, `by_id`, `at` |
| `place_flows` | Supplies between places on one map: `event_id`, `from_id` (NULL = from anyone), `to_id`, `item`, `qty`, `unit`, `note`, `status` (asked / sent / done / cancelled) and who and when for each step |
| `pos_terminals` | A place's registers: `name`, `last_seen`, `deleted_at` |
| `pos_orders` | Register orders: `kind` (sale, topup, cashout), `pay_account`, `payment_id`, `status` (open = a tab or waiting for a payment, paid, void), `number` (the receipt, per place), `terminal_id`, `label`, `customer_id`, `discount_pct`, `subtotal_cents`, `total_cents`, `method`, `given_cents`, who opened, paid and voided it and when |
| `pos_lines` | An order's lines: `item_id`, `name` and `price_cents` (as sold), `qty` |
| `payments` | Every payment of a register order or wallet top-up: `order_id`, `feature_id`, `account`, `provider` (counter, wallet, link, test, payplus, btcpay), `method`, `amount_cents`, `currency`, `status` (pending, paid, failed, cancelled, expired, refunded, late), `ref` (the provider's page/invoice), `txn`, `link`, who and when (created, paid, confirmed, refunded), `refund_ref` |
| `payment_events` | Every provider message: `account`, `event_key` (unique: the same message never counts twice), `payment_id`, `ok`, `note` |
| `wallet_moves` | Members' wallets: `grower_id`, `delta_cents` (+ top-up, refund; − spend, cash-out), `kind`, `order_id`, `feature_id`, `by_id` |
| `pos_shifts` | Closed shifts: `terminal_id`, `started_at`, `closed_at`, `orders`, `total_cents`, `cash_expected_cents` (float + cash sales), `cash_counted_cents` |
| `synth_presets` | The party synth's saved patterns: `grower_id`, `name`, `data` (the pattern's JSON, see above), `shared` (everyone on this Nevet can load it), created and updated times |
| `music_items` | Music: `source`, `kind`, `url`, `player` (the service's player, unique), `title`, `artist`, `image`, `added_by`, `added_at` |
| `music_queue` | The party queue: `item_id`, `added_by`, `state` (waiting, playing (one at most), done), `started_at`, `ended_at` |
| `app_settings` | Small key/value settings, e.g. `map_home` (the view the map opens on), `pos_currency` (the registers' currency sign, default ₪), `fights_match` / `fights_tables` (how far `fights.sync()` has read) |
| `screen_time` | Time on Nevet per `day` × `grower_id` (0 = guests) × `place` (or `farm.<part>`): `seconds`, `visits` |
| `screen_hours` | Everyone's seconds per `day` × `hour` |
| `hero_looks` | Time spent on each hero's page per `day` × `hero_id`: `seconds`, `visits` (someone else's visits only) |
| `usage_marks` | Moments per `day` × `grower_id` × `mark` (`space`, `herald` = a tap on an event announcement, `tap.<kind>` = surprises tapped away on the farm: `frogs`, `bubbles`, `cows`, `aliens`, `ufos`, `chickens`, `veg`): `count`, `best` (the furthest space level) |
| `hero_fights` | Every fight between two heroes: `kind` (arena, football, chess, chess4, holdem), `ref` (the match or table), `at` (when it ended), `a` < `b`, `winner` (a, b or NULL for a draw) |
| `web_traffic` | Data the web app moved, per `day` × `kind` (media / static / page / api) × `via` (lan / tailscale / internet): `requests`, `bytes_in`, `bytes_out`. Requests from the Pi itself aren't counted |

Action types (`log_type`): watering, pruning, fertilizing, weeding,
pest_control, feeding (worm bins), harvest, germination, transplant,
observation, delivery, planting, seeding, setup (new worm bin); older
data may also contain input and movement. A plant is "growing now"
until its stage is harvested or archived.

**`game_stats.db`** (`STATS_DB`), table `stats_log`:

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER PK | autoincrement |
| `timestamp` | TEXT | ISO 8601, set server-side at insert time |
| `xp` | INTEGER | nullable |
| `time_played` | INTEGER | nullable |
| `compost` | REAL | nullable |
| `credits` | INTEGER | nullable |
| `plant_growth` | REAL | nullable |
| `extra` | TEXT | free-form note, nullable |

Both `app.py` (`/api/stats`) and `webapp/game_stats.py` (`log_stat()`)
read/write `stats_log`.

## Environment variables

Set in `.env` at the repo root (copied from `config/.env.example` by
`install.sh`, git-ignored):

| Variable | Used by | Purpose |
|---|---|---|
| `WEBAPP_API_KEY` | `app.py` | Required `X-API-Key` header for `POST /api/stats`; also lets other programs read `GET /api/map.geojson` once changed from the default |
| `WEBAPP_SECRET` | `app.py` | Flask session signing key. If left as the placeholder, a random key is generated once and stored in `.flask_secret` next to `farm.db` |
| `NEVET_MAP_CENTER` | `garden_map.py` | Where the map opens before the admin saves the garden's spot: `lat,lng,zoom` (default: Israel, `31.6,34.95,8`) |
| `WEBAPP_OPEN_SIGNUP` | `app.py` | `true` (default): anyone reaching the site can sign up. `false`: only logged-in players can add accounts |
| `NEVET_PORT` | `app.py` | The web app's port (default 8000) |
| `NEVET_PUBLIC_URL` | `payments.py` | This Nevet's public https address (e.g. Tailscale Funnel's), for payment providers' confirmations and customers' return pages |
| `PAY_TEST` | `payments.py` | `1`: the test payment account (a pretend checkout, no money) |
| `PAY_CURRENCY` | `payments.py` | The currency sent to payment providers (default `ILS`) |
| `PAY_<NAME>_PROVIDER` … | `payments.py` | A payment account: `PROVIDER` (payplus, btcpay), `LABEL`, and its keys: PayPlus `API_KEY`, `SECRET_KEY`, `PAGE_UID`, `SANDBOX`, `INVOICE`; BTCPay `URL`, `STORE_ID`, `API_KEY`, `WEBHOOK_SECRET`, `REFUND_METHOD` ([PAYMENTS.md](PAYMENTS.md)) |

`/api/logs` needs a logged-in session (returns 401 JSON otherwise);
`/healthz` and `POST /api/stats` (with the API key) work without one.

Set directly in the rendered systemd unit (`install.sh` fills these in
automatically — not normally edited by hand):

| Variable | Used by | Purpose |
|---|---|---|
| `CAMERA_BASE_DIR` | `app.py`, `logging_config.py` | Root of runtime data (default `~/camera_captures`) |
| `STATS_DB` | `app.py`, `game_stats.py` | Path to the SQLite stats DB |
