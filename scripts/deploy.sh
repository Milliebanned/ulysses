#!/bin/sh
# Deploy Ulysses to a Sprite.
#   Set SPRITE_ORG to your Fly organization first.
#   ./scripts/deploy.sh                                            the public demo
#   SPRITE_NAME=ulysses-home MODULE=ulysses.home ./scripts/deploy.sh   a private Ulysses
#   - copies the code to /home/sprite/ulysses (data lives separately in
#     /home/sprite/ulysses-data and is never touched)
#   - runs the tests on the Sprite
#   - (re)creates the "ulysses" service on port 8080, which the Sprite URL routes to
set -eu

ORG="${SPRITE_ORG:?set SPRITE_ORG to your Fly organization}"
SPRITE="${SPRITE_NAME:-ulysses}"
MODULE="${MODULE:-ulysses.server}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"

echo "→ copying code to sprite $SPRITE"
COPYFILE_DISABLE=1 tar -C "$HERE" --no-xattrs -czf - --exclude .git --exclude __pycache__ --exclude '*.pyc' . |
  sprite exec -o "$ORG" -s "$SPRITE" --stdin -- sh -c '
    set -e
    rm -rf /home/sprite/ulysses.new && mkdir -p /home/sprite/ulysses.new
    tar -xzf - -C /home/sprite/ulysses.new
    rm -rf /home/sprite/ulysses.old
    [ -d /home/sprite/ulysses ] && mv /home/sprite/ulysses /home/sprite/ulysses.old || true
    mv /home/sprite/ulysses.new /home/sprite/ulysses
    mkdir -p /home/sprite/ulysses-data'

echo "→ running tests on the sprite"
sprite exec -o "$ORG" -s "$SPRITE" --no-stdin -- sh -c \
  'cd /home/sprite/ulysses && python3 -m unittest discover -s tests -t . -q'

echo "→ (re)starting service"
sprite exec -o "$ORG" -s "$SPRITE" --no-stdin -- sh -c '
  MODULE="$1"
  if sprite-env services get ulysses >/dev/null 2>&1; then
    sprite-env services restart ulysses --duration 3s
  else
    sprite-env services create ulysses --cmd python3 --args "-m,$MODULE" \
      --dir /home/sprite/ulysses --env "PYTHONUNBUFFERED=1" --http-port 8080 --duration 3s
  fi' sh "$MODULE"

echo "→ health check"
sprite exec -o "$ORG" -s "$SPRITE" --no-stdin -- sh -c 'sleep 1; curl -s localhost:8080/health'
echo
