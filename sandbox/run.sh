#!/bin/sh
# Чат в контейнере. Проверка изоляции: sandbox/run.sh python -m sandbox.check
set -e
cd "$(dirname "$0")/.."
docker build -q -f sandbox/Dockerfile -t shop-agent . >/dev/null

socket_dir=$(mktemp -d)   # папка для сокета прокси
chmod 711 "$socket_dir"
python3 sandbox/proxy.py "$socket_dir/llm.sock" &
proxy=$!
trap 'kill $proxy; rm -rf "$socket_dir"' EXIT
while [ ! -S "$socket_dir/llm.sock" ]; do kill -0 $proxy; sleep 0.1; done

[ -t 0 ] && tty=-t
docker run --rm -i $tty \
  --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 512m --memory-swap 512m --cpus 2 --pids-limit 100 \
  --tmpfs /tmp:mode=1777 --tmpfs /app/traces:mode=1777 --tmpfs /app/eval/results:mode=1777 \
  -v "$socket_dir:/run/llm" shop-agent "$@"
