#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
SERVER_DIR="$ROOT/server"
JAVA="$ROOT/.runtime/java/bin/java"

if [[ ! -f "$SERVER_DIR/fabric-server-launch.jar" ]]; then
  printf 'Nincs telepített szerver. Először futtasd: ./install.sh\n' >&2
  exit 1
fi

if [[ ! -x "$JAVA" ]]; then
  printf 'A portable Java 21 runtime hiányzik. Futtasd újra az ./install.sh parancsot.\n' >&2
  exit 1
fi

if ! grep -qx 'eula=true' "$SERVER_DIR/eula.txt"; then
  printf 'Olvasd el az EULA-t (https://aka.ms/MinecraftEULA), majd állítsd eula=true értékre: %s/eula.txt\n' "$SERVER_DIR" >&2
  exit 1
fi

if ! "$JAVA" -version 2>&1 | grep -qE 'version "21([.]|")'; then
  printf 'A projektben lévő portable Java runtime nem Java 21.\n' >&2
  exit 1
fi

cd -- "$SERVER_DIR"
exec "$JAVA" \
  -Xms1G \
  -Xmx2500M \
  -XX:+UseG1GC \
  -XX:MaxGCPauseMillis=200 \
  -XX:+ParallelRefProcEnabled \
  -Dfile.encoding=UTF-8 \
  -Djava.awt.headless=true \
  -jar fabric-server-launch.jar nogui
