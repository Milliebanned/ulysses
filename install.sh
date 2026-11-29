#!/bin/sh
# Give one person their own Ulysses, on their own Fly account.
#
#   ./install.sh               # makes a Sprite called my-ulysses
#   ./install.sh mums-ulysses  # or choose a name
#
# When it finishes, it prints a private link to the setup page. Run it again to
# update Ulysses or get a new link. Your rules and settings are kept.
set -eu
cd "$(dirname "$0")"

NAME="${1:-my-ulysses}"
ORG="${SPRITE_ORG:-}"   # optional; the sprite tool uses your default organization

case "$NAME" in
  *[!a-z0-9-]*|-*|*-|"") echo "Use only lowercase letters, numbers and hyphens in the name."; exit 1 ;;
esac

# Fly's tool is usually installed in one of these folders, which a new Mac doesn't search.
PATH="$HOME/.local/bin:$HOME/bin:$HOME/.bin:$PATH"
export PATH

if ! command -v sprite >/dev/null 2>&1; then
  echo "Ulysses needs Fly's Sprite tool, which isn't on this computer yet."
  printf "Install it from sprites.dev now? Type y, then press Return: "
  read -r ANSWER || ANSWER=""
  case "$ANSWER" in
    y|Y|yes|Yes|YES) curl -fsSL https://sprites.dev/install.sh | sh ;;
    *) echo "OK, nothing was installed. Run this again when you're ready."; exit 1 ;;
  esac
  if ! command -v sprite >/dev/null 2>&1; then
    echo "Fly's tool didn't install. See https://docs.fly.io/sprites/cli/installation"
    exit 1
  fi
fi

sp() { cmd="$1"; shift; if [ -n "$ORG" ]; then sprite "$cmd" -o "$ORG" "$@"; else sprite "$cmd" "$@"; fi; }

if ! SPRITES="$(sp list 2>/dev/null)"; then
  echo "Sign in to Fly in the browser window that opens."
  sprite login
  SPRITES="$(sp list)" || { echo "That sign-in didn't work. Please run this again."; exit 1; }
fi

if printf '%s\n' "$SPRITES" | tr -s '[:space:]' '\n' | grep -qx "$NAME"; then
  # Never install over a Sprite that's used for something else.
  if ! sp exec -s "$NAME" --no-stdin -- test -f /home/sprite/ulysses/ulysses/home.py; then
    echo "You already have a Sprite called $NAME that isn't a Ulysses. Choose another name."
    exit 1
  fi
  echo "Updating your Ulysses, $NAME. Your rules and settings will be kept."
else
  echo "Making your Ulysses, $NAME."
  sp create --skip-console "$NAME" </dev/null
fi

SPRITE_NAME="$NAME" MODULE=ulysses.home SPRITE_ORG="$ORG" ./scripts/deploy.sh

# Telegram and email must be able to reach it. Nothing private is shown without a secret.
sp config update -s "$NAME" --url-auth public >/dev/null
URL="$(sp info -s "$NAME" | grep -Eo 'https://[a-z0-9-]+\.sprites\.app' | head -n 1)"
[ -n "$URL" ] || { echo "Couldn't find the Sprite's web address."; exit 1; }

echo
echo "Your Ulysses is ready. Open this private link to set it up. It works for 24 hours:"
echo
sp exec -s "$NAME" --no-stdin --dir /home/sprite/ulysses -- python3 -m ulysses.home start --url "$URL" --name "$NAME"
echo
echo "Don't share this link."
