#!/usr/bin/env bash
# Signs an APK with the private key, as the successor of the public one the first builds had, so it installs over them
# without losing the farm. From then on Android refuses builds signed with only the public key (Android 9 and newer;
# Android 7 and 8 don't know about successors and go on with the public key).
# Usage: sign.sh IN.apk OUT.apk KEY.p12   (its password in NEVET_KEYSTORE_PASSWORD)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tool="$(ls -d "$ANDROID_HOME"/build-tools/*/ | sort -V | tail -1)apksigner"
line="$(mktemp -d)/lineage"
old=(--ks "$here/nevet-public.p12" --ks-type PKCS12 --ks-pass pass:nevet-public)
new=(--ks "$3" --ks-type PKCS12 --ks-pass env:NEVET_KEYSTORE_PASSWORD)
"$tool" rotate --out "$line" --old-signer "${old[@]}" --set-rollback false --new-signer "${new[@]}"
"$tool" sign --lineage "$line" --rotation-min-sdk-version 28 --out "$2" "${old[@]}" --next-signer "${new[@]}" "$1"
"$tool" verify --verbose --print-certs "$2" | grep -E "Verified using v|certificate SHA-256"
