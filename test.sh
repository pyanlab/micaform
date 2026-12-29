#!/usr/bin/env bash
# Simulated devices only. Run from a checkout without installing the application.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export QT_QPA_PLATFORM=offscreen XDG_CONFIG_HOME="$tmp" XDG_RUNTIME_DIR="$tmp"
for suite in language.py driver.py safety.py ratbag.py qa snow catalog264.py; do
  echo "Testing $suite"
  python3 -EsB "tests/$suite" source
done
