#!/bin/zsh
# Stops what demo/start.sh started, using the process ids it saved in demo/logs.

cd "$(dirname "$0")/.." || exit 1
for name in web fire ppe forklift exit; do
  file="demo/logs/${name}.pid"
  if [[ -f "$file" ]]; then
    kill "$(cat "$file")" 2>/dev/null
    rm -f "$file"
  fi
done
