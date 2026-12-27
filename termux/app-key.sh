#!/usr/bin/env bash
# Makes the private key that signs the Nevet Android app, and shows the two secrets to put on GitHub
# (docs/ANDROID.md, "Your own signing key"). Run it once, in Termux or on any computer with openssl:
#   bash termux/app-key.sh [folder to keep it in]
# (The same key signs Nevet's own F-Droid repository, android/store.py.)
# Lose the key and installed apps can't be updated any more; whoever has it can make updates. Keep it, and keep it private.
set -euo pipefail
dir="${1:-$HOME/nevet-app-key}"
umask 077
command -v openssl >/dev/null || { echo "openssl is missing. In Termux: pkg install openssl-tool"; exit 1; }
mkdir -p "$dir"
if [ ! -f "$dir/nevet-app.p12" ]; then
    openssl rand -hex 24 > "$dir/password.txt"
    openssl req -x509 -newkey rsa:3072 -nodes -days 18250 -subj "/CN=Nevet app" \
        -keyout "$dir/key.tmp" -out "$dir/cert.tmp" 2>/dev/null
    openssl pkcs12 -export -name nevet -inkey "$dir/key.tmp" -in "$dir/cert.tmp" -passout "file:$dir/password.txt" -out "$dir/nevet-app.p12"
    rm -f "$dir/key.tmp" "$dir/cert.tmp"
fi
base64 < "$dir/nevet-app.p12" | tr -d '\n' > "$dir/secret.txt"
[ "${2:-}" = quiet ] && exit 0
cat <<TXT

Your key is in $dir. Save a copy of nevet-app.p12 and password.txt somewhere safe and private.

On GitHub: your nevet repository > Settings > Secrets and variables > Actions > New repository secret. Add these two:

Name:    NEVET_KEYSTORE_PASSWORD
Secret:  $(cat "$dir/password.txt")

Name:    NEVET_KEYSTORE_BASE64
Secret (one long line):
$(cat "$dir/secret.txt")

Never send them to anyone or paste them anywhere else.
TXT
