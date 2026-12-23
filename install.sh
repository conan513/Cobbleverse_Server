#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
RUNTIME_DIR="$ROOT/.runtime"
PYTHON_DIR="$RUNTIME_DIR/python"
PYTHON="$PYTHON_DIR/bin/python3.12"
PYTHON_URL='https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz'
PYTHON_SHA256='bcf13b51a5db1de95ae4e72498c0d46f14dd79a7fee55b58cb7f4166687b9093'

for tool in curl tar sha256sum; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'A portable telepítéshez szükséges eszköz hiányzik: %s\n' "$tool" >&2
    exit 1
  fi
done

if [[ "$(uname -s)" != Linux || "$(uname -m)" != x86_64 ]]; then
  printf 'Ez a portable telepítő jelenleg 64 bites x86_64 Linuxot támogat.\n' >&2
  exit 1
fi

if [[ ! -x "$PYTHON" ]]; then
  if [[ -e "$PYTHON_DIR" ]]; then
    printf 'A portable Python telepítése hiányos: %s\nTöröld ezt a könyvtárat, majd futtasd újra az install.sh parancsot.\n' "$PYTHON_DIR" >&2
    exit 1
  fi
  mkdir -p -- "$RUNTIME_DIR"
  archive="$(mktemp "$RUNTIME_DIR/python.XXXXXX.tar.gz")"
  staging="$(mktemp -d "$RUNTIME_DIR/python.XXXXXX")"
  trap 'rm -f -- "$archive"; [[ -z "$staging" ]] || rm -r -- "$staging"' EXIT
  printf 'Portable Python 3.12 letöltése...\n'
  curl --fail --location --silent --show-error --retry 3 "$PYTHON_URL" --output "$archive"
  printf '%s  %s\n' "$PYTHON_SHA256" "$archive" | sha256sum --check --status || {
    printf 'A portable Python ellenőrzőösszege nem egyezik.\n' >&2
    exit 1
  }
  tar -xzf "$archive" --directory "$staging" --strip-components=1
  if [[ ! -x "$staging/bin/python3.12" ]]; then
    printf 'A portable Python archívuma nem a várt fájlszerkezetű.\n' >&2
    exit 1
  fi
  mv -- "$staging" "$PYTHON_DIR"
  staging=""
  rm -f -- "$archive"
  trap - EXIT
fi

exec "$PYTHON" "$ROOT/setup_server.py"
