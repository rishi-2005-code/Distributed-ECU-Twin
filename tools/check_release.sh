#!/bin/sh
# Disposable test key, never uploaded. No release signing authority.
set -eu
temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
openssl genpkey -algorithm Ed25519 -out "$temp/test.pem"
openssl pkey -in "$temp/test.pem" -pubout -out "$temp/public.pem"
mkdir -p build/inventory
for role in controller plant gateway drive bench_gateway monitor electrical electrical_metered recorder wireless line_hil pump_rig
do
  image=".pio/build/$role/firmware.bin"
  inventory="build/inventory/$role.cdx.json"
  python3 tools/sbom.py "$role" > "$inventory"
  python3 -m lab.release sign "$role" "$image" "$inventory" "$temp/test.pem" "$temp/$role.json" --counter 2
  python3 -m lab.release verify "$role" "$image" "$inventory" "$temp/public.pem" "$temp/$role.json" --counter 1
done
