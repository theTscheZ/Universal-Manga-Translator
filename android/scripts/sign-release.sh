#!/usr/bin/env bash
# Sign an assembled release without copying the private key into this repository.
set -euo pipefail
: "${ANDROID_HOME:?Set ANDROID_HOME to the Android SDK path}"
: "${MANGA_KEYSTORE:?Set MANGA_KEYSTORE to the existing PKCS#12 file}"
: "${MANGA_KEYSTORE_PASSWORD_FILE:?Set MANGA_KEYSTORE_PASSWORD_FILE to the private password file}"
[[ $# == 2 ]] || { echo "Usage: $0 input-unsigned.apk output.apk" >&2; exit 2; }
input=$1
output=$2
[[ ! -e $output ]] || { echo "The output already exists." >&2; exit 2; }
sdk="$ANDROID_HOME/build-tools/35.0.0"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$sdk/zipalign" -P 16 -f 4 "$input" "$work/aligned.apk"
"$sdk/apksigner" sign --ks "$MANGA_KEYSTORE" --ks-key-alias manga-reader --ks-type PKCS12 \
  --ks-pass "file:$MANGA_KEYSTORE_PASSWORD_FILE" --out "$work/signed.apk" "$work/aligned.apk"
verification=$("$sdk/apksigner" verify --print-certs "$work/signed.apk")
if ! grep -Fxq 'Signer #1 certificate SHA-256 digest: c46c95b5b04adbcb3a8cf9306cdf6d704ebfecd6612cddc15eea6a5da04ad57a' <<< "$verification"; then
  echo 'Signing certificate does not match the existing app.' >&2
  exit 1
fi
"$sdk/zipalign" -c -P 16 4 "$work/signed.apk"
cp "$work/signed.apk" "$output"
printf '%s\n' "$verification"
