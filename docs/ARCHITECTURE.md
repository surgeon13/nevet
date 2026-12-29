# Architecture

Nevet runs entirely on a Raspberry Pi 3B, attached to an Insta360 Air
camera over USB (it exposes itself as a standard UVC webcam at
`/dev/video0` — no vendor SDK involved). Everything is orchestrated by
systemd: the web app plus three timers (timelapse, watchdog, auto-update) run in the background,
independent of any SSH session being open.

## Component overview

```
                     ┌────────────────────┐
   /dev/video0  ───▶ │  scripts/           │
  (Insta360 Air)     │  capture_photo.sh   │──▶ camera_captures/photos/YYYY-MM-DD/
                     │  capture_video.sh   │──▶ camera_captures/videos/YYYY-MM-DD/
                     └─────────┬───────────┘
                               │ triggered every N min by
                               │ nevet-timelapse.timer
                               ▼
                     ┌────────────────────┐
                     │ nevet-timelapse     │
                     │ .service (oneshot)  │
                     └────────────────────┘

   WiFi/gateway ───▶ ┌────────────────────┐
                     │ scripts/            │
                     │ wifi_watchdog.sh     │──▶ camera_captures/logs/watchdog.log
                     └─────────┬───────────┘
                               │ every 2 min via
                               │ nevet-watchdog.timer
                               ▼
                     ┌────────────────────┐
                     │ nevet-watchdog       │
                     │ .service (oneshot)  │
                     └────────────────────┘

                     ┌────────────────────┐
   Browser  ───────▶ │ webapp/app.py        │──▶ camera_captures/logs/webapp.log
  (port 8000)        │ (Flask, always on)   │──▶ webapp/game_stats.db (SQLite)
                     └────────────────────┘
                       run continuously by
                       nevet-webapp.service
```

All the services are `enable`d, so they survive reboots, SSH
disconnects, and crashes (`Restart=always` on the webapp; timers
re-fire the oneshots on schedule regardless of prior success/failure).

## Directory layout

```
nevet/                      <- this repo, cloned wherever you like
├── scripts/                 shell scripts (capture, watchdog, tests)
│   └── lib/log.sh            shared logging helper, sourced by the others
├── webapp/                   Flask app: gallery, login, stats, live logs
│   ├── app.py
│   ├── game_stats.py          importable helper for logging game stats
│   ├── logging_config.py      rotating file logging setup
│   ├── digest.py              the weekly garden digest
│   ├── cards.py, ed25519.py   signed hero cards between Nevet sites (plain-Python Ed25519)
│   ├── network.py             linked Nevets swap signed feeds (/api/net/sync): shared heroes, kept up to date
│   ├── chess.py, tables.py    chess rules (two and four players) and the games corner's tables
│   ├── holdem.py              Texas Hold'em: dealing, betting, side pots, hands; each phone sees only its own cards
│   ├── durak.py, plots.py     Durak and Plots & Sprouts (the property game), with the computer's players
│   ├── places.py, pos.py      venues, points of sale and service, supplies, the control room; the register
│   ├── payments.py            payment records, PayPlus / BTCPay / payment links / test checkout, wallets
│   ├── templates/
│   └── static/
├── tests/                    pytest: every page, the code, actions, the 3D farm (headless)
├── .github/workflows/        check.yml: runs the tests on every push; moves "stable" when main passes
├── android/                  the Nevet app: Kotlin shell (service, web view, settings) round the same Python server;
│                             nevet_main.py runs, updates, backs up and restores it, bundle.py packs webapp/
├── termux/                   Nevet on an Android phone: install.sh (one line from GitHub) and
│                              nevet.sh (runs the app, restarts it, follows "stable", phone camera)
├── systemd/                  unit file templates (__USER__/__HOME__/__REPO_DIR__
│                              placeholders, rendered by install.sh)
├── config/
│   ├── .env.example           secrets template -> copied to .env (git-ignored)
│   └── nevet-logrotate.conf   rotates the bash-generated logs
├── docs/                      this folder
└── install.sh                 one-shot installer

~/camera_captures/            <- runtime data, NOT part of the repo (.gitignore)
├── photos/YYYY-MM-DD/
├── videos/YYYY-MM-DD/
├── logs/
│   ├── capture.log
│   ├── watchdog.log
│   └── webapp.log
├── .photo_counter
├── .video_counter
└── .watchdog_fail_count

~/webapp/game_stats.db        <- SQLite DB (game stats), also git-ignored
```

The split is deliberate: code lives in the repo and is versioned;
captured media, logs, counters, and the stats database are runtime
state and never committed (`.gitignore` excludes `camera_captures/`,
`logs/`, `*.db`, `*.log`, and `.env`).

## Tests and the stable branch

`tests/` holds a pytest suite that builds a throwaway farm in a temporary folder (`tests/conftest.py`: heroes,
plants, a worm bin with weighed work, an event going on now, tags, a group) and checks:

- every page opens without a server error as a visitor, a member and an admin (new routes are picked up by
  themselves; a route with a new kind of URL part needs an example value in `tests/test_pages.py`);
- every Python file compiles, every template parses, every script is valid JavaScript and shell;
- the main actions (logging with weights and XP, quick logs from tags, CSRF, events, the digest, hero cards);
- the 3D farm runs every activity in headless Chromium (Playwright) without a JavaScript error, and the arena
  folds for the party and opens again.

GitHub runs them on every push (`.github/workflows/check.yml`, Python 3.11 like Raspberry Pi OS). When `main`
passes, the workflow fast-forwards the `stable` branch to that commit. `scripts/auto_update.sh` follows `stable`
(or `main` until `stable` exists, or whatever `NEVET_UPDATE_BRANCH` says), so the Pi only ever moves to tested
commits, and its own health check and rollback still guard the restart.

## Why systemd instead of a loop script

Early iterations used a raw foreground `python3 -m http.server` and a
manually-started `mjpg_streamer` process — both died the moment the
SSH session closed or the Pi rebooted. Every long-running piece now
runs as a systemd service or timer instead:

- **`nevet-webapp.service`** — `Type=simple`, `Restart=always`. If the
  Flask process crashes, systemd restarts it within 5 seconds.
- **`nevet-timelapse.timer`** — fires `nevet-timelapse.service`
  (`Type=oneshot`, runs `capture_photo.sh` once) every N minutes
  (configurable via `install.sh <minutes>`, default 5). Using a timer
  rather than a `while true; do ...; sleep; done` loop means each run
  is independently logged and inspectable via `journalctl`, and a
  failure in one run doesn't kill the loop.
- **`nevet-watchdog.timer`** — same pattern, every 2 minutes, running
  `wifi_watchdog.sh`.

## The WiFi watchdog

Runs every 2 minutes and **never reboots the Pi** (photo capture and the
database work offline). Each run:

1. Checks the internet over HTTP/TCP (ping alone is blocked on many
   networks) and tells apart *link down* (no IP / router unreachable)
   from *internet down but WiFi fine*.
2. Link down: reconnects, escalating from a device reconnect to a WiFi
   radio off/on to a NetworkManager restart (from the 3rd failed check,
   then every ~8 min).
   Internet down only: logs it and leaves WiFi alone.
3. Checks the web app on `/healthz` and restarts it after two misses.
4. Logs the adapter in use, signal, link rate, router ping, under-voltage,
   temperature, memory and disk every time.

It works with several WiFi adapters (built-in `wlan0` plus USB antennas):
it watches the one that carries the internet (the default route; set
`NEVET_WIFI_IFACE` to force one), turns power saving off on all of them,
and logs camera plug/unplug. `scripts/wifi_antenna.sh usb` makes a USB
antenna the preferred route with the built-in WiFi as backup, and
`nevet net` measures each adapter. `scripts/health_report.sh` summarises
the last 24 hours.

It also restarts `tailscaled` if it stopped, logs Tailscale state
changes, and when the WiFi gives no IPv4 address (online over IPv6 only)
it reconnects to ask for one. Reconnect escalation: device reconnect,
then radio off/on, then a NetworkManager restart from the 3rd failed
check (repeated every ~8 min).

The camera is optional: `scripts/lib/camera.sh` makes the capture scripts
skip quietly (logged once) while `/dev/video0` is missing.

## The web app

A Flask app served by waitress on port 8000:

- **`app.py`** routes; **`auth.py`** passwords, session key, CSRF and
  wrong-password limits; **`farm_db.py`** the farm database (with `relationships`, `groups` and `group_members` for families and volunteer groups, kinds in `relations.py`) (players,
  plants, actions) with in-place migrations; **`heroes.py`** hero
  catalog, validation and XP; **`activity_views.py`** the dashboard /
  profile / history data and small view helpers.
- **Viewers** — `viewers.py`: without a log-in, `load_user_and_guard()`
  lets a visitor open `viewers.ENDPOINTS` (GET only) with `g.user` set to a
  guest (`id` 0, not an admin) and `g.viewer` true; templates get
  `viewer` (and `current_user` stays empty), and macros use `is_viewer()`.
  Private bits (notes, recipients, connections, groups, invites, gender)
  are left out of the pages, and `timeline.story(public=True)` drops
  connections and groups from the story and the mother tree. The admin's
  `guest_view` / `guest_photos` settings decide who may look and whether
  photos are shown.
- **Accounts** — every other page except log-in, sign-up, `/healthz` and the
  API-key stats endpoint needs a player log-in. Players are growers
  with a salted password hash; the first account is admin. Deleting a
  hero is a soft delete (`growers.deleted_at`): binned heroes drop out
  of lists, counts and log-in until restored; deleting for good unlinks
  their plants and actions (`grower_id` set to NULL) before removing the
  row, so garden history survives.
- **Actions** — every log records who did it (`logs.grower_id`), so
  totals exist per player and for the whole garden: dashboard
  (Everyone / Just me), hero profiles, and the filterable `/activity`
  history.
- **The farm** — `/farm` passes up to 16 heroes, the garden's growing
  plants (species, stage, days since watered, feedings), the garden map
  projected to local metres (`garden_map.farm_layout()`) and this week's
  numbers (`farm_db.farm_numbers()`) to `static/js/farm3d.js`. With areas on
  the map, the bed area is built from the map (fitted, turned a quarter if
  that fits better), every shape registering its obstacles on the
  navigation grid; otherwise the farm uses its default beds. farm3d.js
  builds the farm from toon shapes, places each hero with `hero3d.js` and runs the group activities on a
  simulation clock. Static props and each hero's rig parts are merged into
  a few meshes (`NevetHero.merge`) to keep draw calls low on phones.
  The land around the farm is a setting (`static/js/farm-worlds.js`: its
  `CONFIG` for classic, desert, seaside, forest, snow, jungle, savanna,
  island and city, and `build()` for the scenery, given farm3d.js's helpers) stored as `app_settings.farm_world`, set by
  `POST /farm/world` and passed as `data.world` (`?world=` previews one);
  it picks the ground, sky, fog, ground cover and the scenery builder, and
  little moving things register a step function in `WORLD_ANIM`. The
  layout lives at the top of farm3d.js: `LAND` is the farm's edge
  (124 x 155 m), centred on the mud pit (`FIRE`, `ARENA_W`, `CAMP_R`) and
  the rave's dance field round it (`PARTY_C`, `STAGE_HX`/`STAGE_HZ`,
  `STAGE`). The farmyard is built at its first size in yard metres (`FARM`)
  into the `YARD` group, which scales it up `YS` times round the arch; while
  it is built `statics` is `YARD`, and anything heroes walk to is turned
  into farm metres with `yx`/`yz`/`YV` (plants keep `lpos`, their yard
  position). The farm's water is `STREAMS` and `POOLS` (each with the
  Waterflow level that brings it; `WATER_LV` from `data.levels`, or
  `?water=N`), sampled into `WATER_S` for `inWater()` (hedges, trees,
  tufts and rabbits keep out of it) and built in 'the farm's water':
  ribbons with a flowing ripple texture, banks, stones, swaying reeds
  (`SWAY_T`), bridges where a path crosses, waterfalls, fountains, the lake
  and the rest; their obstacles are `WATER_OBST` (bridges stay open). The
  big wheel is `WHEEL`, the play park `PLAY`, the hedge rows `HEDGE_X` and
  `YARD_X`. `BOX`, `OUT` (16 m) of meadow beyond the farm's edge, is what
  the scenery goes round: farm-worlds.js gets it and places its trees,
  animals and props outside it, so the farm stands clear of them. The navigation grid covers the whole farm. Each
  obstacle has a bounding box, and `buildNav()` marks only the cells it
  covers. A hero pushed off its route re-plans, and long walks turn into
  a jog. The Play activity hands out stations (`PST`: the ring, football,
  swings, slide, seesaw, trampoline, sandbox, watching the ring, touchline)
  and `stepFootball()` runs the ball and both teams outside the path
  planner. The mud arena is built around the campfire, its size from the
  number of heroes (`ARENA_W`; wall and gate obstacles in `ARENA_OBST`);
  in the Campfire dance everyone else dances round it (`CAMP`,
  `campSlot()`, `stepCamp()`: the party's dances, ring dances move the
  ring), `stepRing()` plays the station's bout (gather → intro → fight →
  outro, `RING.phase`) or the champion's ceremony, and in the Play park
  `stepMatch()` plays the station's football match. The fire is drawn
  with a noise shader on camera-facing planes (`FLAME_FS`, `flameBoard()`,
  also the torches) with a glow, ground light, embers, smoke and a
  flickering light (`FIREFX`). For the champion, its `uRainbow` uniform
  turns the flames rainbow. Show effects (`FX`): `makeJet()` /
  `fireJet()` are flame jets, used for the arena's braziers and the
  stage's pyro; `launchWork()` fires a firework, a pool of `Points`
  bursts; `makeCannon()` / `fireCannon()` are confetti cannons. All three
  are skipped when the device asks for reduced motion. The party stage
  (floor, booth, low LED screen with the `LED_FS` shader, light poles, speakers) stays
  up all the time and rests between parties (`stepStage()`); `PARTY.group`
  holds what only shows at a party. `FARM_DARK` / `lightTarget()` keep the farm
  in daylight unless the sun / moon button says night, and the campfire
  dims to dusk. `dressForFight()` rebuilds a wrestler with
  `NevetHero.fightLook()`: hero3d's `fight` body in the hero's own arena
  kit (the catalog's `fight` group: `fightTop`, `fightShorts`,
  `fightStyle`, `fightTrim`; `kitOf()` resolves "auto"), gloves in the
  corner's colour (`a.fightGloves`; gold plus a belt for the champion),
  and `undress()` changes them back. `addGear()` puts the style's props on a hero's
  arms, head and body and `removeGear()` takes them off.
- **Games** — `games.py` decides the matches the farm shows, so everyone
  watching sees the same one and the results can be kept. Powers come from
  the logs (`SKILL_WORK`, plus days active, event check-ins and volunteer
  jobs), the class, the level (exponential: `level_mult()`) and the fractal
  rhythm (`_rhythms()` / `fractal_dimension()`: the box-counting dimension
  of each hero's work days). `mandel_c()` puts the rhythm on the Mandelbrot
  set's real axis and `form_orbit()` iterates z → z² + c for a wrestler's
  form move by move; `contest()` turns two powers into the chance a move
  lands (the attacker's share, 10% to 90%); football compresses powers
  with `effective()`. `leaderboards.py` works out the rankings and boards
  from the same tables. `now_playing()`
  makes the current and next campfire slot (32 s: the tournament's next
  bout, or the champion's ceremony, or a new tournament; `game_tournaments`
  keeps the field, the rounds and the champion) and football match
  (60 s slots) the first time the farm asks (`/api/games/now`), picking
  whoever played least lately and never the same hero in both at once.
  Tables: `game_matches` (the script the farm plays, as JSON),
  `game_players` (who, which side, the power used, won/lost/draw) and
  `game_stats` (one row per stat per hero per match).
- **Events** — `events.py` keeps events (`events`) and what they gather:
  `event_rsvps`, `event_tasks` + `event_task_people`, `event_checkins`,
  `event_headcount` (every +1/−1 at the gate with its time, which gives the
  arrivals curve), `event_notes` (the live log) and `event_feedback`
  (tables made in `farm_db.get_conn()`). An event's map is `map_features`
  rows with `event_id` set and their own types (`garden_map.EVENT_CATEGORIES`);
  the garden map, its API and the 3D farm only see rows without one. The
  event map page reuses `templates/map.html` + `garden_map.js` with
  `D.event` and the garden as a faded `D.background`, saving through
  `/api/events/<id>/map/*`. `today.py`, `timeline.py` and the farm page
  (`data.event`) read events too.
- **Event menus** — `event_menu.py`: one JSON document an event
  (`event_menus`), checked by `clean()`. A section's `place` is the register
  that sells it, and `sell()` keeps `place_items` in step on every save; the
  register's row is the truth for the price and the stock, and `view()` reads
  it from there. Readers without an account get it only when `public` is on.
- **Venue plans** — `venue_plan.py`: an event's rooms, drawn in metres.
  `event_plans` keeps each as one JSON document (`room`, `items`) with a
  `version`, so a save over somebody else's is refused; `clean()` checks
  every document on the way in. `event_seats` says who sits where (a hero
  has one seat per event), and seats that vanish from the drawing are given
  up. `static/js/venue-plan.js` draws it as one SVG whose units are metres.
- **The village view's levels** — `farm_levels.py`. `PLACES` gives the
  three places with a level one measure each from the records (garden
  beds: plants added; waterflow: waterings; mother tree: heroes), and
  `WATER_STAGES` says what each waterflow level brings; `level_of()` gives
  level 1 at `first` and every next level at `GROW` (1.6) times as much, up
  to `MAX` (20), so levels never drop. `levels()` goes to the farm page as
  `data.levels`; farm3d.js's 'village view' draws a bubble on each place
  (`BUBBLES`, sized to the camera so they stay readable), frames the
  whole village (`VIEW`, `viewPose()`: a long lens from high in the south)
  and shows a card on a tap (`showLevel()`).
- **Invites and the mother tree** — `invites.py`. Every player has an
  `invite_code` (made when first needed, renewable). `/i/<code>` stores it
  in the session and logs an `opened` row in `invite_events`. Sign-up
  takes the farm's code or any player's code, records `growers.invited_by`
  and `invited_via` (link, code, added, set) and logs it.
  `set_inviter()` refuses loops (`descendants()`). `tree()` is the invite
  tree in the graph-theory sense: the nodes (outfit colour, join day,
  inviter `by`, generation `gen`, `kids`), loops cut if the data ever has
  one, and `generations`; no family links. `timeline.story()` adds `tree`
  and `counts` and tells "invited by" in the day's lines.
  `static/js/time3d.js` draws the tree as an SVG over the sky (`ROOT` the
  farm, `layout()`: generations in columns, every leaf a row, an inviter
  level with the middle of their heroes; under 700 px an indented list),
  grows it with the story (`stepTree()` eases each hero out of their
  inviter), pans and zooms it, lights up a hero's path from the root
  (`pathTo()`), and draws golden arcs over the vine.
  `invites.community()` turns heroes, invites, connections and groups into
  a bloom level (`1 - e^(-score/40)`) and the wonders it unlocks
  (`BLOOM`). The farm gets it as `data.community`: `PG` makes the plants
  taller, the mother tree (`MOTHER`) grows with it, and `stepBloom()`
  animates plant blossoms, petals, the rainbow, flocks, balloons,
  shooting stars and the aurora (`BLOOMFX`).
- **Tags** — `tags.py` keeps `tags` (code, kind plant/action/event/hero,
  target, the reader's action, an optional chip UID) and `tag_scans` (every
  phone tap and reader scan). `/t/<code>` is what NFC stickers and QR labels
  hold; `/api/tags/scan` (loopback or API key) runs `tags.reader_scan()`:
  a hero fob sets who's scanning at that reader for two minutes, then tags
  log as that hero. `tags.flipper_nfc()` builds an NTAG215 dump with the
  link as an NDEF URI record (Flipper NFC file format v4) and
  `flipper_rfid()` an EM4100 key. `scripts/nevet_tags.py` drives a Flipper
  Zero over its USB command line (`rfid read`) and exports the files.
- **Plant models** — `static/assets/plants/catalog.json` lists ~90
  species as a model archetype (fruiting, herb, leafy, root, vine, stalk,
  flower, berry, tree, succulent, mushroom, microgreens, worms, hive) plus
  parameters, with English/Hebrew keywords. `plants.py` loads it (cached by
  mtime) and detects a plant's species from its name and variety;
  `assets.species` overrides it. `static/js/plants3d.js` builds a species
  at any growth stage from simple shapes and bakes it into one
  vertex-coloured mesh plus one for the produce (two draw calls), which
  the plant page, the Plants garden and thumbnails, the add-plant preview
  and the farm all use.
- **Garden map** — `garden_map.py` stores beds, paths, points and plant
  pins as GeoJSON in `map_features` (soft delete for undo) and validates
  every shape; `/map` draws them with Leaflet and Leaflet-Geoman
  (vendored in `static/vendor/`) over OpenStreetMap or Esri satellite
  tiles, which the viewer's browser fetches directly. `/api/map.geojson`
  is the read-only door for other programs and future Nevet nodes.
- **Places** — `places.py` makes points and areas on any map into places:
  venues that host events (`events.venue_id`) and points of sale and
  service with a status, crew, items (stock, price, register section) and a
  log of every stock change (`places`, `place_crew`, `place_items`,
  `place_moves`). Supplies move between places on the same map
  (`place_flows`: asked → sent → arrived, the stock following each step).
  `board()` gathers a map for the control room (`/map/control`,
  `/events/<id>/control`, `static/js/control.js`) with alerts worst
  first, and `feed()` shares it as GeoJSON (`/api/places.json`) without
  anyone's name. What a type is by default (a bar sells, a venue hosts) is
  `garden_map.HOSTS_BY_DEFAULT` and `POS_BY_DEFAULT`.
- **The register** — `pos.py` is POS mode (`/pos/<id>`, `static/js/pos.js`):
  terminals, orders (open tabs, paid, void) and their lines, shifts with a
  cash count (`pos_terminals`, `pos_orders`, `pos_lines`, `pos_shifts`).
  Prices are kept in cents and always taken from the menu on the server;
  saving an order moves the stock by the difference from what it held
  before, so tabs, payments and voids keep the stock right. Only the crew
  (once a place has one) and the admin use a register and see customers.
- **Payments** — `payments.py` keeps a record of every payment
  (`payments`), whatever it goes through: the counter, a member's wallet
  (`wallet_moves`), the place's own payment link, the test checkout, or a
  provider (`PayPlus`, `BTCPay` classes: create a page/invoice, check its
  status, verify a signed message, refund). Accounts and their keys come
  only from `.env` (`PAY_<NAME>_*`). An online payment keeps its order
  open until `settle()`, which checks the amount, finishes the order
  (`pos.complete`) and can't happen twice; providers' messages
  (`/api/pay/webhook/<account>`, logged in `payment_events`) are verified,
  then confirmed by asking the provider, and the register polls as a
  fallback. Card numbers never reach the Pi ([PAYMENTS.md](PAYMENTS.md)).
- **Surprises on the 3D farm** — `farm3d.js` has a small registry,
  `surprise(id, {emoji, title, sub, weight, look, lookUp, lookDist, tilt, build})`. `build(S)` gets a
  stage (a spot near the heroes, speech bubbles, the heroes who watch and
  cheer, water splashes, timers, the banner) and returns `{step, done, state}`; it may move `S.at` (the frogs
  go to the garden) and set `S.targets()`: what can be tapped now, as `[{p, r, hit}]`. A tap on the canvas goes to the
  surprise first (`S.tap` finds the nearest target on the screen); `hit()` sends it away and calls `S.caught(kind)`, which
  counts it in the banner and in `usage_marks` (`tap.<kind>`, `usage.CATCHES`) for the signed-in hero. Six so far: aliens (a portal, the 15 m saucer, escorts, a crop circle and a random three of the
  `ALIEN_EXTRAS`), zombies, frogs, bubbles, disco and veg. Crowds (60 frogs, 160 bubbles, 36 chickens, 90
  vegetables) are drawn with `crowd()`: one shape with its colours baked into vertex colours (`bake()`), one
  `InstancedMesh` plus one for its ink outline, so a crowd costs a few draw calls. Eaten plants carry `p.eaten`
  (0–1), which shrinks them and grows back 5 s after the last munch. `tilt` turns the camera up towards the sky
  for a show up there. The next one comes 75–165 s after the last. A new one is
  one more `surprise(...)` call. The sky (`skyRig`: the dome, sun, moon,
  stars, rainbow, northern lights) follows the camera along the ground,
  and the far plane and haze grow with the zoom, so the sky never breaks
  at full zoom-out.
- **Time on Nevet** — `static/js/nevet-time.js` (on every page for members and guests, not the kiosk) counts
  seconds while the page is visible and in use (idle after 5 min, 20 on the farm), by place (`body[data-place]`,
  from `usage.ENDPOINTS`), by part of the farm (`NevetTime.part('party')`), the hero page being looked at, and marks
  (`NevetTime.mark('space', {best})`, `herald` for a tap on an event announcement). It sends every 30 s (`fetch`) and on `pagehide`
  (`sendBeacon`, form data with `_csrf`) to `POST /api/time`; a failed send is merged back. `usage.py` checks it
  (known places only, at most 900 s a report, the farm's parts never more than the farm) and adds it up per day in
  `screen_time` (guests as grower 0, one report per 10 s per address), `screen_hours`, `hero_looks` (a visit only
  counts someone else's page) and `usage_marks`. `summary()` and `features()` feed `/numbers`. Never XP.
- **Event announcements** — `_announce()` in `app.py` (`events.soon`, 60 days, 8 at most: title, emoji, a short
  when, place, going, jobs needing hands, a link: the event page, or its join page for guests). On the dashboard
  (`console.html`) it's the `.announce` card above the brain (one item shown, the next every 7 s, dots to choose,
  styles in `style.css`). On the farm it's `data.announce`, used by the `unicorn` surprise in `farm3d.js`: a
  white unicorn (`makeUnicorn()`: toon white with a lilac glow, a gold horn with a twinkle sprite, a pastel mane,
  vertex-coloured wings, an aura sprite cycling hue; scaled to the view's width) that hovers a fixed way along the
  camera's line of sight, with stardust (`sparkles()`: one `THREE.Points` with a star-shaped shader), a rainbow
  ribbon trail (`rainbowTrail()`) and a banner (`bannerCanvas()`, drawn without depth test so nothing hides it)
  hanging below it, billboarded to the camera.
  Its `when()` keeps it out of the random pick when there are no events. Its top banner carries a link (`S.link`),
  and a tap on it or its banner opens `.uni-card` (`farm.css`).
- **The brain's ring** — `console.html` places the nodes evenly by length round an oval (`ovalAngle()`, taller
  on a portrait screen: `ZK` from the canvas's aspect), the camera fitted so every label fits wherever the slow sway
  (`SWAY`, ±0.1 rad) takes it; overlapping labels are pushed apart each frame.
- **Settings** — `/settings` (`settings.html`), linked from the gear in `base.html`'s top bar; `sysinfo.py` reads
  the git commit straight from `.git`, the device (`/proc/device-tree/model`, Termux from `$PREFIX`, or `NEVET_DEVICE` in the Android app, whose commit comes from a `VERSION` file), uptime,
  Python, the database's size and free space.
- **Fights** — `fights.py` keeps `hero_fights` (kind, ref, at, a < b, winner or NULL for a draw), worked out from
  the games' own records by `sync()`: game matches past the `fights_match` mark (arena bouts from their data,
  football from `game_players`) and tables finished since `fights_tables`. The first sync reads all the history.
  Reads count only fights that are over (`at <= now`). `record()`, `board()`, `grid()`, `between()` (the arena board
  on the farm, from `games.now_playing`) and `summary()`. `PUBLIC` kinds (arena, football) for guests.
- **3D** — three.js (vendored in `static/js/`) draws the dashboard hub
  (brain with mycelium threads out to the section nodes; the highlighted one blooms), the
  plant garden, plant models (`plants3d.js`) and procedural heroes (`hero3d.js`, with idle motion,
  emotes and moving item effects); all of it runs in the viewer's
  browser, not on the Pi.
- **System logs (`/logs`)** — tails watchdog, capture, web app and
  update logs every 5 seconds. Reached from Settings › System.
- **Traffic** — `traffic.py` counts every response (requests, bytes in
  and out) per day, by type and by home network / Tailscale, buffers the
  counts in memory and writes them to the `web_traffic` table every 30 s
  and on shutdown. `nevet` shows the totals.

See `docs/API.md` for the full HTTP surface and `docs/TROUBLESHOOTING.md`
for known failure modes and fixes.

## Companion repos (extras)

`config/extra_repos.conf` lists repos that live next to Nevet. `scripts/update_extras.sh`
(run by `auto_update.sh` on every check) keeps a shallow read-only copy of each in
`~/nevet-extras/<name>` and writes `~/camera_captures/.update/extras.json`. `webapp/extras.py`
serves them at `/extras/<name>/` (configured names only, never `.git`, login required).
The farm's party mode loads `/extras/acid/engine/acid-engine.js` (kg13-acid-space's
UI-less TB-303 + TR-909 engine, `window.AcidEngine`) and `static/js/party-synth.js`
(the docked synth interface, `window.NevetSynth`). The engine's per-step `onStep`
callback drives the farm's beat clock (`beatsAt()`, phase-locked to the steps), lights
and dancers; `setViewShift()` lifts the 3D view while the dock is open.

The synth's **Patterns** sheet (the first part of Nevet Music): `webapp/synth.py` keeps patterns in
`synth_presets`, one JSON shape for everything (`clean()` checks every field and range, whatever a
browser or a code sends), shared ones listed for everyone, `NEVETSYNTH1:` codes (compact JSON, zlib,
base64url) and `LIBRARY`, the seven starter styles written in a small step notation
(`"0! - 0^~ 3"`: scale step, `^`/`v` octave, `!` accent, `~` slide, `-` rest). `static/js/synth-midi.js`
(`window.NevetMidi`) writes and reads standard MIDI files in the browser, with no library and nothing on
the Pi.

## Nevet Music

`webapp/music.py`: `read_link()` turns a pasted link or embed code into an item: SoundCloud and Mixcloud through their
oEmbed (with a fallback built from the link when the station is offline), Bandcamp by reading its page's
`bc-page-properties` / `og:video` for the album or track number. `fetch()` only reaches the three services
(https, allow-listed hosts, a redirect handler that refuses anywhere else, a size cap), and `safe_player()` accepts
only their players; the page never takes HTML from anyone. The party queue (`music_queue`) has one `playing` row at
most; `next_up(qid)` advances only if that row is still playing, so two speakers or a late "ended" never skip twice.
`static/js/music.js` renders the page from `/api/music` (polling with a version) and runs the speaker: one
sandboxed iframe, autoplay after a tap (`allow="autoplay"`), a screen wake lock, and, on the speaker only,
SoundCloud's `api.js` and Mixcloud's `widgetApi.js` to hear when an item ends (`static/js/music-player.js`, shared
with the farm). `static/js/farm-music.js` is the farm's 🔊: the synth (AcidEngine, or farm3d's built-in beat), the
party queue or one song in the services' slim players (`src_mini`), kept across activities, remembered in
localStorage and started by the first pointerdown/keydown (the browsers' autoplay rule). The farm polls `?part=party` while the
party is on and shows what's playing.

### Zooming out to space

Three scripts. `static/js/farm-land.js` (`NevetLand`) draws the land round the farm, 24 km across, on one 2048 px
canvas: the neighbours close in, then fields, woods, rivers, lakes, roads and villages (or dunes and round fields,
snow and pine woods, jungle, a city, the open sea and islands, by the world), seeded by the site's name, so each
Nevet has its own neighbourhood. `NevetLand.sea(o)` says where its sea is without drawing (the farm's ground dips
under the water there). `static/js/farm-space.js` (`NevetSpace`) is a second three.js scene drawn with the farm's
renderer, and `farm3d.js` joins them up.

- **Over the farm (farm3d.js).** OrbitControls go out to `NevetSpace.MAX` (7.2 million farm metres) when the page has
  `data.space` (not in the TV view). Past `FAR_FARM` (250 m) the farm's own glides stop, `limitTilt()` tips the view
  down towards the farm as you rise, the haze thins, the ground ring (`LANDR.radii`, out to 28 km) carries the land
  picture on a copy of its own mesh, and `makeAir()` adds birds, a hot-air balloon, a little plane and the low clouds
  (sprites 1.4 to 2.3 km up). These are made the first time someone zooms out that far. The label comes from
  `NevetSpace.below()`.
- **The hand-over.** At `NevetSpace.AT` (2,600 m, inside the clouds, behind the `#farm-veil`) `drawFrame()` renders
  `space.frame(dist, dir, aspect, now)` instead of the farm.
- **The real size, low down.** `spaceD()` maps the farm distance onto space units (the planet's radius is 1) at the real
  size up to AT, then `x + β·x²` in log distance beyond it. The climb carries straight on and each step goes further.
  `glideTo` (🚀, ⤓ Farm, the Space tool) glides evenly in log distance.
- **Two passes for depth.** Low down (`D < 0.35`) space draws in two passes: first the far layer (stars, the sky dome,
  the Sun, the Moon, the planets), then, with the depth buffer cleared and near/far fitted to the height, the close
  layer (`CLOSE`: the planet and everything on it). This keeps metres and astronomical units sharp in one view.
- **The ground and the sky.** Round the farm lies a curved patch of the planet (`capGeo`, 1,700 km out). Its shader lays
  the farm's land picture in the middle, a fainter picture of the country round about, then the planet's map. Above
  it is a deck of low clouds 2.3 km up. The sky dome darkens with height (`thin`) and lights with the Sun's height
  where you are, with a dusk glow. An airliner with its trail crosses 10.6 km up, and the space station (drawn 200
  times bigger) comes over 400 km up at its real speed.
- **The camera and the sky's arithmetic.** The camera's focus moves from the farm's pin to the planet, the Sun, then the
  galaxy's centre. Its tilt goes from the farm's own, over towards the horizon (to see it curve), then from straight
  above. Turning the farm view turns space. Positions are computed for the current time: the planets from JPL's
  approximate Keplerian elements, the Moon from a short series (so its phase is right), the planet's turn from the
  Earth Rotation Angle, tilted 23.44°. The nearest stars and the galaxy's pole and centre are set in their real
  directions. Orbits are drawn at `400·√AU` and bodies far bigger than life; the HUD (`#farm-space-hud`) gives the
  real numbers.
- **Planet Nevet.** Not the Earth: a made-up planet, generated in the page (`planetMap()` in `farm-space.js`, a
  1024×512 canvas) from 3D value noise on the sphere (`noise3`, 6 octaves for height, 4 for moisture), seeded by the
  site's name and its world, so every Nevet has its own planet and it never changes. There's one continent round the
  farm (low green country right round it), seas, lavender mountains, snow caps, a pink coastline that the cap's shader
  turns into a beach close up, and a ring (`RingGeometry` 1.7–2.65 radii, its UVs rewritten by radius). The worlds
  change it: a desert world is dry, a jungle wet, a snow world icy from 50°, an island world is open sea with the
  farm's own little island. Only this farm is on it. `data.space.nodes` (other Nevets: `name`, `lat`, `lng`) would be
  drawn as pins joined to this one by arcs; the list stays empty until farms are connected (a to-do).
- **What the page is told.** `data.space` is `_space_data()`: the map home's lat/lng rounded to 0.1° (whole degrees for a
  viewer), or nothing, and then the page guesses the longitude from its time zone.
- **Tests.** `NevetSpace.astro`, `NevetSpace.below`, `NevetLand.sea` and `NevetFarm.space(dist)` are what the tests
  check.

## Public access

`webapp/netaccess.py`: `LocalProxyFix` (WSGI) trusts `X-Forwarded-For/-Proto/-Host` only on
requests from the Pi itself (Tailscale Funnel's proxy), so `request.remote_addr` is the real
visitor and `request.is_secure` reflects https; `where(addr)` → local / lan / tailscale /
internet. Internet sign-ups need `app_settings.invite_code`; the session cookie's Secure flag
follows `request.is_secure`. `nevet public on|off|status` wraps `tailscale funnel`.
