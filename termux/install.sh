#!/usr/bin/env bash
# install.sh - Nevet on an Android phone, in Termux.
#
# In Termux (from F-Droid or GitHub, not the Play Store), run:
#
#   curl -fsSL https://raw.githubusercontent.com/surgeon13/nevet/stable/termux/install.sh | bash
#
# It installs Python and git, gets Nevet from GitHub (the tested `stable` branch) into ~/nevet, installs Flask and
# waitress, makes the settings file (.env, with a new private API key), adds the `nevet` command, sets it to start
# with the phone (if the Termux:Boot app is there) and starts it. Running it again updates everything and keeps your
# data and settings. Settings: NEVET_DIR (~/nevet), NEVET_BRANCH (stable), NEVET_REPO (the GitHub address).
set -euo pipefail

main() {
    local REPO_URL="${NEVET_REPO:-https://github.com/surgeon13/nevet.git}"
    local BRANCH="${NEVET_BRANCH:-stable}"
    local DIR="${NEVET_DIR:-$HOME/nevet}"
    local TERMUX=0
    case "${PREFIX:-}" in *com.termux*) TERMUX=1 ;; esac
    echo "🌱 Installing Nevet into $DIR"
    [ "$TERMUX" = 1 ] || echo "   (not in Termux: the same steps on this Linux machine; install python3 and git yourself)"

    if [ "$TERMUX" = 1 ]; then
        echo "→ Termux packages (python, git)..."
        yes | pkg upgrade -y >/dev/null 2>&1 || true
        pkg install -y python git curl termux-tools </dev/null >/dev/null
        pkg install -y python-pip </dev/null >/dev/null 2>&1 || true     # (pip is its own package in Termux now)
    fi
    command -v python3 >/dev/null && command -v git >/dev/null || { echo "Needs python3 and git."; exit 1; }

    echo "→ Nevet from GitHub ($BRANCH)..."
    if [ -d "$DIR/.git" ]; then
        git -C "$DIR" config core.fileMode false        # (file modes on a phone aren't changes: updates keep coming)
        git -C "$DIR" fetch -q origin "$BRANCH" </dev/null
        git -C "$DIR" checkout -q "$BRANCH" 2>/dev/null || git -C "$DIR" checkout -q -b "$BRANCH" FETCH_HEAD
        git -C "$DIR" merge -q --ff-only FETCH_HEAD || echo "   (local changes here: kept them, not updated)"
    else
        git clone -q --branch "$BRANCH" "$REPO_URL" "$DIR" </dev/null 2>/dev/null \
            || git clone -q "$REPO_URL" "$DIR" </dev/null
        git -C "$DIR" config core.fileMode false
    fi

    echo "→ Flask and waitress..."
    python3 -m pip --version >/dev/null 2>&1 || python3 -m ensurepip -q >/dev/null 2>&1 || true
    pip_reqs() {
        python3 -m pip install -q --upgrade -r "$DIR/webapp/requirements.txt" </dev/null 2>/dev/null \
            || python3 -m pip install -q --upgrade --break-system-packages -r "$DIR/webapp/requirements.txt" </dev/null
    }
    if ! pip_reqs; then
        [ "$TERMUX" = 1 ] || exit 1
        echo "   (one of them needs building on the phone: getting the compiler, then trying again)"
        pkg install -y clang </dev/null >/dev/null
        pip_reqs
    fi

    if [ ! -f "$DIR/.env" ]; then
        echo "→ Settings (.env)..."
        local key; key=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
        {
            echo "# Nevet's settings on this phone (made by termux/install.sh; see config/.env.example for all of them)"
            echo "WEBAPP_API_KEY=$key"
            echo "# empty: a random key is made and kept next to the database"
            echo "WEBAPP_SECRET="
            echo "WEBAPP_OPEN_SIGNUP=true"
            echo "NEVET_PORT=8000"
            echo "# follow GitHub's tested branch every N minutes (0 = never)"
            echo "NEVET_UPDATE_BRANCH=$BRANCH"
            echo "NEVET_UPDATE_MIN=30"
            echo "# a garden photo with the phone's camera every N minutes (0 = off; needs the Termux:API app)"
            echo "NEVET_PHOTO_EVERY_MIN=0"
        } > "$DIR/.env"
        chmod 600 "$DIR/.env"
    fi

    chmod +x "$DIR/termux/nevet.sh" "$DIR/termux/install.sh" 2>/dev/null || true
    local BIN="${PREFIX:-$HOME/.local}/bin"
    mkdir -p "$BIN"
    printf '#!%s\n# Nevet (termux/nevet.sh): nevet start | stop | status | open | logs | update | help\nexec bash "%s" "$@"\n' \
        "$(command -v bash)" "$DIR/termux/nevet.sh" > "$BIN/nevet"
    chmod +x "$BIN/nevet"

    [ "$TERMUX" = 1 ] && bash "$DIR/termux/nevet.sh" boot on >/dev/null
    bash "$DIR/termux/nevet.sh" restart </dev/null
    cat <<EOF

✅ Nevet is installed. On this phone:  nevet open
   nevet status · nevet logs · nevet stop · nevet update · nevet help

   For it to keep running when the screen is off:
   • Android Settings > Apps > Termux > Battery: Unrestricted
   • Termux:Boot (F-Droid), opened once, starts Nevet with the phone
EOF
}

main "$@"
