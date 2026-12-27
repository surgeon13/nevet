# Nevet on an Android phone

Nevet doesn't need a Raspberry Pi. An Android phone can be the station
instead: a spare phone on a charger in the shed, or the phone in your
pocket for a garden party. There are two ways:

- **The Nevet app** (the easy one): one file to install, with everything
  in it. Start here.
- **Termux**, a free app that gives Android a small Linux terminal: for
  those who want a command line, and for garden photos with the phone's
  camera.

Both follow the same tested `stable` branch as the Pi, by themselves, and
work on any 64-bit phone with Android 7 or newer.

**Contents**

- [The Nevet app](#the-nevet-app)
- [Moving from Termux to the app](#moving-from-termux-to-the-app)

With Termux:

1. [Step by step on a Galaxy Note 10](#step-by-step-on-a-galaxy-note-10)
2. [If the install gets stuck](#if-the-install-gets-stuck)
3. [Everyday use: `nevet`](#everyday-use-nevet)
4. [Keep it running with the screen off](#keep-it-running-with-the-screen-off)
5. [Open it from other phones](#open-it-from-other-phones)
6. [Garden photos with the phone's camera](#garden-photos-with-the-phones-camera)
7. [Your data, backups, and moving a farm over from the Pi](#your-data-backups-and-moving-a-farm-over-from-the-pi)
8. [What's different from the Pi](#whats-different-from-the-pi)
9. [Can GitHub run it by itself?](#can-github-run-it-by-itself)
10. [When something goes wrong](#when-something-goes-wrong)

## The Nevet app

1. On the phone, open
   **[nevet.apk](https://github.com/surgeon13/nevet/releases/download/android/nevet.apk)**
   and download it.
2. Open the downloaded file. The first time, Android asks to let the
   browser install apps: allow it, go back, and tap **Install**. (Play
   Protect may say it doesn't know the app: it isn't from the Play Store.)
3. Open **Nevet**. The first start takes up to a minute. Allow the
   notification, and make the first account: it becomes the admin.
4. If the phone is the station, open **Settings** (the gear) **> App
   settings > Let it run without battery limits**, and keep it on a
   charger.

While it runs, the phone shows a **Nevet is running** notification, with
the address for the others on the Wi-Fi and a **Stop** button. The app's
settings are under the gear in Nevet:

| Setting | What it does |
|---|---|
| Which Nevet | This phone's own farm, or another Nevet (a Pi, another phone) in a full-screen app |
| Start with the phone | On unless you turn it off |
| Others on the Wi-Fi can join | Off: only this phone can open it |
| Stay awake | Keeps answering with the screen off |
| Update by itself | New tested versions of Nevet and of the app, when nobody has used it for ten minutes ([how](#how-the-app-updates-itself)) |
| Save a backup / Bring a farm in | The whole farm in one zip: heroes, logs, settings, photos |

**Uninstalling the app deletes its farm**, so save a backup first. The
backup holds the settings and passwords too (scrambled, but still): keep
it private.

The app has no garden camera yet (Termux can take photos on a timer), and
payment keys go in through a backup's `env.txt`.

### How the app updates itself

Two things update, both under **App settings > Update by itself**:

- **Nevet** (the pages, the games, the server), often. Every half hour the
  app looks for a new tested version. One that can't start is dropped and
  the one before it runs.
- **The app** round it, now and then. Twice a day, on Wi-Fi, it looks for a
  newer app, downloads and checks it, and installs it over itself. The farm
  stays as it is.

Android asks **once** whether Nevet may install updates: tap **Let the app
install its updates** in App settings and switch on "Allow from this
source". On Android 12 and newer the updates then usually go in without a
question. On older phones, or when Android wants a tap, a notification says
so. **Look for an update now** does both at once.

(The first app, 1.0, can't do this yet: install the new one over it by hand
once, from the link above.)

### How it's built, and your own signing key

GitHub builds the app from `android/`, tries it on an emulator, and
publishes it (`.github/workflows/android.yml`). Android only installs an
update that's signed with the same key as the app that's there. Without a
key of your own, that is `android/nevet-public.p12`, which is in the public
repository: anyone could sign an app that installs over yours. So, once:

1. In Termux, run `nevet update`, `pkg install openssl-tool`, then
   `bash ~/nevet/termux/app-key.sh`. It makes the key and shows two
   secrets. (On a computer: the same script in Nevet's folder.)
2. On GitHub: the repository's **Settings > Secrets and variables >
   Actions > New repository secret**. Add both, with the names it shows.
3. On GitHub: **Actions > Android app > Run workflow**.
4. Keep `nevet-app.p12` and `password.txt` somewhere safe and private.
   Without them, installed apps can't get updates any more.

Nobody has to uninstall anything: the new key is the old one's successor
(`android/sign.sh`), so it installs as a normal update, and after that
Android refuses anything signed with only the public key. (Android 7 and 8
don't know about successors, and go on with the public one.)

### In F-Droid and other stores

**Nevet's own F-Droid repository.** F-Droid (and Droid-ify, and Neo Store)
can take apps from more places than its main list. Nevet's place is
**<https://surgeon13.github.io/nevet/>**: open it on the phone, tap **Add
Nevet to F-Droid**, and Nevet installs and updates there like any other
app. An app that came from F-Droid leaves its own updates to F-Droid. (Nevet
itself, the pages and the server, still updates as set in App settings.)

To switch it on: add your own signing key (above), then on GitHub choose
**Settings > Pages > Source > GitHub Actions**, and run the **Android app**
workflow. From then on every build of the app also updates the repository
(`android/store.py`). Its text and pictures are in `fastlane/metadata`.
Moving a phone from the public-key app: let it update itself once first, and
use Android 9 or newer.

**The main F-Droid list** would mean F-Droid builds the app itself, with its
own key, from an edition that only updates itself if the user switches that
on. **IzzyOnDroid** doesn't take apps written with AI help, or over 30 MB.
**Google Play** would need an edition without self-updating (Play does
that), built for Play's newest Android version.

## Moving from Termux to the app

1. In Termux: `nevet update`, then `nevet backup`. It makes
   `nevet-backup-….zip` in the phone's **Nevet** folder.
2. In the app: **App settings > Bring a farm in**, and choose that file.
3. Look round the farm. When all is well, in Termux: `nevet boot off` and
   `nevet stop`. (While both run, the app uses port 8001. Restart it after
   stopping Termux to get 8000 back.)

## Step by step on a Galaxy Note 10

About 30 minutes the first time, most of it waiting for downloads. Use
WiFi rather than mobile data (it's a few hundred MB), keep the phone on
its charger, and have about 500 MB free.

### 1. Get F-Droid

Termux comes from **F-Droid**, a free app store for open-source apps. Not
from the Play Store: Termux's own team recommends F-Droid or GitHub, and
its add-ons only work with a Termux from the same place.

1. In the phone's browser, open **f-droid.org** and tap **Download
   F-Droid**.
2. Open the downloaded file. Android says the browser isn't allowed to
   install apps: tap **Settings**, turn on **Allow from this source**, go
   back and tap **Install**.
3. Open F-Droid and give it a minute to load its list of apps.

### 2. Install Termux and its two helpers

In F-Droid, search for each of these and tap **Install** (allow F-Droid
to install apps the same way as above):

| App | What it's for | |
|---|---|---|
| **Termux** | The terminal Nevet runs in | Needed |
| **Termux:Boot** | Starts Nevet when the phone switches on | Recommended |
| **Termux:API** | Garden photos with the phone's camera | Optional |

(No F-Droid? The same apps are on
[Termux's GitHub releases page](https://github.com/termux/termux-app/releases):
for the Note 10 pick the file ending in `arm64-v8a.apk`. Get all of them
from the same place.)

### 3. Open Termux once

The first time, Termux says **Installing bootstrap packages...** for a
minute or two. Then it shows a welcome text ("Working with packages",
"Subscribing to additional repositories"...) and a `~ $` prompt with a
cursor. That's Termux ready.

Two things make typing easier: the row of keys above the keyboard (ESC,
CTRL, ALT, arrows) is Termux's own, and **long-press on the black screen
> Paste** pastes what you copied.

### 4. Paste the install line

Copy this whole line, paste it into Termux and press Enter:

```bash
curl -fsSL https://raw.githubusercontent.com/surgeon13/nevet/stable/termux/install.sh | bash
```

### 5. Wait while it works

Keep Termux on the screen while it installs (or pull down the
notifications and tap **Acquire wakelock** on Termux's notification), so
Android doesn't pause it. This is what you'll see, in order:

| The line says | What's happening | How long |
|---|---|---|
| `→ Termux packages. The first time, Termux updates itself...` | Termux picks a download server ("Testing the available mirrors"), then updates itself: many lines of `Get:`, `Unpacking`, `Setting up` | 5-15 minutes the first time |
| `→ Python and git...` | More `Get:` and `Setting up` lines | 2-5 minutes |
| `✓ Termux packages ready` | | |
| `→ Nevet from GitHub (stable)...` | Downloads Nevet | Under a minute |
| `→ Flask and waitress (a minute or two)...` | The web app's two Python parts | 1-3 minutes |
| `→ Settings (.env)...` | Makes Nevet's settings with its own private key | Seconds |
| `Nevet is running.` and two addresses | Done | |

As long as new lines keep appearing, it's working, even if one line sits
there for a minute (a big download). If nothing new appears for 10
minutes, see [If the install gets stuck](#if-the-install-gets-stuck).

### 6. Open Nevet and sign up

Type `nevet open` (or open **http://localhost:8000** in the phone's
browser) and sign up. The first account becomes the admin, as on the Pi.

### 7. Set the phone to keep it running

1. **Battery.** Settings > Apps > Termux > Battery > **Unrestricted**.
2. **Sleeping apps.** Settings > Battery and device care > Battery >
   Background usage limits: make sure Termux isn't in "Sleeping apps" or
   "Deep sleeping apps".
3. **Termux:Boot.** If you installed it, open it once (it shows nothing
   much: that's fine). From then on Nevet starts by itself after a
   restart.

The Note 10's last update (One UI 4.1) is Android 12, which can still
stop Termux now and then. If Termux ever says `[Process completed (signal
9)]`, see [Keep it running](#keep-it-running-with-the-screen-off), step 3.

### Updating, and running the line again

Nevet updates itself every 30 minutes from GitHub's tested `stable`
branch, and brings its companion repos along, like the Pi does: the party
synth's engine (kg13-acid-space) goes to `~/nevet-extras`, so the farm's
synth, its Patterns and MIDI work on the phone too. `nevet update` does
it all right away. Running the install line again any time is safe too: it updates
Termux and Nevet, and keeps your farm and settings.

## If the install gets stuck

**It sits at "Termux packages" with nothing new for 10 minutes or more:**

1. Tap **CTRL** (in the row above the keyboard), then **C**. That stops
   the install.
2. Type `dpkg --configure -a` and Enter. It finishes anything that was
   half installed (it's fine if it prints nothing).
3. Type `termux-change-repo` and Enter. A blue menu opens (move with the
   ↑ ↓ keys in the row above the keyboard, choose with Enter):
   **Mirror group**, Enter, then **Mirrors in Europe** (the closest group
   to Israel), Enter. It tests the mirrors and goes back to the `~ $`
   prompt.
4. Paste the install line again. It carries on from where it stopped.

**It says "Termux couldn't download its packages"**: the same, from step
3. Check the WiFi too.

**It stops at "Flask and waitress" with an error**: type `pkg upgrade`,
answer **y** to any question, then paste the install line again.

**`curl: command not found` or `bash: pkg: not found`**: Termux didn't
finish setting itself up. Close Termux (pull down the notifications and
tap **Exit** on Termux's notification), open it again, and wait for the
`~ $` prompt.

**It ends with "Still starting"**: wait a few seconds and type
`nevet status`. `nevet logs` shows what the web app is doing.

## Everyday use: `nevet`

| Type | What it does |
|---|---|
| `nevet` or `nevet status` | Is it running? Its addresses, version and settings |
| `nevet open` | Open Nevet in the phone's browser |
| `nevet url` | The addresses for other phones |
| `nevet start` / `stop` / `restart` | Start or stop it |
| `nevet logs` | Watch what it's doing (Ctrl+C to stop watching) |
| `nevet update` | Get the newest tested version now |
| `nevet boot on` / `off` | Start with the phone, or don't |
| `nevet photo` | Take a garden photo with the phone's camera |
| `nevet backup` | Copy the farm's data to the phone's storage |

Nevet looks after itself in the background. If the web app ever stops,
it starts again within a few seconds. Every 30 minutes it checks GitHub,
and when a new version has passed all the tests it updates and restarts.
It won't overwrite changes you made to the code on the phone.

Settings are in `~/nevet/.env` (open it with `nano ~/nevet/.env`, then
`nevet restart`):

| Setting | Default | |
|---|---|---|
| `NEVET_PORT` | `8000` | The port in the address |
| `NEVET_UPDATE_MIN` | `30` | Minutes between update checks (`0` = never) |
| `NEVET_UPDATE_BRANCH` | `stable` | Which branch to follow |
| `NEVET_PHOTO_EVERY_MIN` | `0` | A garden photo every N minutes (`0` = off) |
| `WEBAPP_OPEN_SIGNUP` | `true` | Anyone on the WiFi can sign up |

Everything else in [config/.env.example](../config/.env.example) works
here too.

## Keep it running with the screen off

Android likes to stop apps that work in the background. Nevet keeps the
phone awake while it runs (the Termux notification says "wake lock
held"), but you also need to tell Android to leave Termux alone:

1. **Battery.** Settings > Apps > Termux > Battery > **Unrestricted**.
   On a Samsung, also check Settings > Battery and device care > Battery >
   Background usage limits, and make sure Termux isn't under "Sleeping
   apps" or "Deep sleeping apps".
2. **Don't tap "Exit"** in Termux's notification. Closing the Termux
   window is fine; Exit stops everything.
3. **Android 12 only** (the Galaxy Note 10's last update, One UI 4.1, is
   Android 12): Android 12 can kill background programs it thinks are
   using too much (Termux shows `[Process completed (signal 9)]`). If that
   happens, connect the phone to a computer with USB debugging on and run
   this once:

   ```bash
   adb shell "/system/bin/device_config set_sync_disabled_for_tests persistent; /system/bin/device_config put activity_manager max_phantom_processes 2147483647"
   ```

   On Android 14 and newer, turn on **Disable child process restrictions**
   in Developer options instead.
4. **Start with the phone.** Install **Termux:Boot**, open it once, and
   Nevet starts by itself after a restart (`nevet boot on` is already
   set by the installer).

A phone left on a charger all day is fine. Take it off the charger now
and then if the battery gets warm, or use the charger's or phone's
"protect battery" setting (Samsung: Battery > More battery settings >
Protect battery, which stops charging at 85%).

## Open it from other phones

Anyone on the **same WiFi** can open the address that `nevet url` prints,
like `http://192.168.1.23:8000`. Phones on the WiFi count as the garden's
own, exactly as with the Pi.

- The address can change when the phone reconnects. To keep it the same,
  give the phone a fixed address in your router (often called "DHCP
  reservation"), or use the
  [Tailscale](https://play.google.com/store/apps/details?id=com.tailscale.ipn)
  app on the phone and on your own devices: its `100.x.y.z` address never
  changes and works from anywhere ([station guide](STATION.md#open-nevet-from-outside-the-garden-tailscale)).
- Guest WiFi networks often keep devices apart ("AP isolation"); use the
  main WiFi.

## Link the phone with your Pi

The phone's Nevet and the Pi's are two Nevets. To link them, so heroes who
share show up and stay up to date on both
([the network](NETWORK.md)): on the Pi, **🌍 Network › Make an invite
code**; on the phone, **🌍 Network**, paste the code, **Link**. On the same
WiFi they reach each other directly. Away from it (at a festival, say), the
phone keeps calling the Pi whenever the Pi can be reached (a tailnet, or a
public address), and catches up then.

## Self-service on the phone

The phone running Nevet can also be the stall's **self-service register**:
customers tap what they want on it and pay by scanning a QR code with
their own phone ([the guide](GUIDE.md#self-service-customers-buy-on-your-phone)).

1. Turn on test payments: `nano ~/nevet/.env`, add a line `PAY_TEST=1`,
   save, then `nevet restart`.
2. `nevet open`, sign in, open the register, then ☰ › **📱 Self-service** ›
   **Start self-service on this device**.
3. **Pin the browser** so customers can't leave it. On the Note 10:
   Settings › Biometrics and security (or Security and privacy) › Other
   security settings › **Pin windows** (newer versions: **Pin app**),
   turn it on. Other phones: Settings › Security › **App pinning**. Then open
   Recent apps, tap the browser's icon at the top of its card, and **Pin
   this app**. To unpin, hold Back and Recent apps together.
4. Keep it on a charger. Nevet keeps the screen on while self-service is
   open; you can also set Settings › Display › Screen timeout to the
   longest.

Customers' phones open this phone's WiFi address to pay (the one `nevet
url` prints), so they need to be **on the same WiFi**. A phone's own
hotspot works too, but then the customers need the hotspot's password.

To take the phone back: press and hold **⋯** in the corner, **Leave
self-service**, and sign in.

## Garden photos with the phone's camera

Install **Termux:API** (same place as Termux), then in Termux:

```bash
pkg install termux-api
nevet photo
```

Android asks once to let Termux:API use the camera. Photos land in the
same place as the Pi's camera photos (`~/camera_captures/photos/DATE/`),
so they show up in Nevet's gallery. For a photo every hour, set
`NEVET_PHOTO_EVERY_MIN=60` in `~/nevet/.env` and `nevet restart`. The
back camera is used; `NEVET_PHOTO_CAMERA=1` picks the front one. Some
phones only take photos while the screen is on.

## Your data, backups, and moving a farm over from the Pi

The farm lives inside Termux: `~/webapp/farm.db` (the farm),
`~/camera_captures/` (photos, logs and game stats) and `~/nevet/.env`
(settings). **Uninstalling Termux deletes all of it**, so back up:

```bash
nevet backup
```

The first time, Android asks to let Termux use the phone's storage
(say yes, then run `nevet backup` again). Backups go to the **Nevet**
folder in the phone's storage, where you can copy them to a computer.
Each is one zip with the farm, the settings and the photos, and the Nevet
app can [take it in](#moving-from-termux-to-the-app).

The phone runs **its own farm**: it doesn't sync with a Pi. To move the
Pi's farm onto the phone (with the Pi's Nevet stopped, so nothing
changes during the copy):

```bash
pkg install openssh
nevet stop
scp your-name@raspi03b:webapp/farm.db ~/webapp/farm.db
nevet start
```

Everyone logs in again once (the login keys are new), and their heroes,
logs and levels are all there. Stickers and QR codes made on the Pi point
at the Pi's address; make new ones from the phone's Nevet.

## What's different from the Pi

The garden game, the 3D farm, the map, the gallery, tags, invites and
the digest all work the same. These parts are the Pi's own and don't
run on a phone:

- the services (systemd) and the WiFi watchdog: on the phone, `nevet`'s
  own background loop does their job;
- the Insta360 USB camera (the phone's camera does photos instead);
- the Pi's own little screen and the shop window print;
- Tailscale Funnel, opening Nevet to the whole internet (it needs the
  `tailscale` command line; the Tailscale app covers your own devices).

## Can GitHub run it by itself?

Not quite. GitHub keeps Nevet's code and tests every change, but it
doesn't run servers for websites like Nevet: GitHub Pages only hosts
fixed pages, and Nevet needs Python and its database running all the
time. (GitHub Codespaces can run it for a while, but it stops when idle,
so it's for trying, not for a farm.)

What GitHub *does* do: the phone installs straight from it with the one
line above, and then follows the tested `stable` branch by itself, just
like the Pi. Push to `main`, the tests pass on GitHub, `stable` moves,
and within 30 minutes the phone has the new version.

## When something goes wrong

- **`nevet: command not found`**: the install didn't finish. Run the
  install line again and read the last thing it says.
- **It stopped by itself**: see
  [Keep it running](#keep-it-running-with-the-screen-off), then
  `nevet start`. `nevet logs` shows what happened.
- **Installing Flask failed**: the installer gets the compiler and tries
  again by itself. If it still fails, run `pkg upgrade`, then the install
  line again.
- **"Address already in use"**: another app uses port 8000. Set
  `NEVET_PORT=8080` in `~/nevet/.env` and `nevet restart`.
- **Other phones can't open it**: check they're on the same WiFi, that
  the address is what `nevet url` prints now, and that it isn't a guest
  WiFi.
- **Updates stopped**: `nevet update` says why. Usually it's a change
  someone made to the code on the phone; `cd ~/nevet && git status`
  shows it, and `git checkout -- .` puts the original back.
