#!/bin/sh
# Give one person their own Ulysses, on their own Fly account.
#
#   ./install.sh               # makes a Sprite called my-ulysses
#   ./install.sh mums-ulysses  # or choose a name
#
# It asks for a Telegram bot token and a Gemini key, then does the rest: it adds the
# connections in Fly, makes an inbox that can only receive email, and sets up its wake-up
# signal. Run it again to finish setup or to update. Your rules and settings are kept.
#
# Keys go straight to Fly's connectors. They're never saved on this computer or put on
# the Sprite. They travel through pipes, so they don't appear in the list of running commands.
set -eu
cd "$(dirname "$0")"

NAME="${1:-my-ulysses}"
ORG="${SPRITE_ORG:-}"   # optional; the sprite tool uses your default organization
LABEL="ulysses-$NAME"   # only a Sprite with this label can use this Ulysses's connections

case "$NAME" in
  *[!a-z0-9-]*|-*|*-|"") echo "Use only lowercase letters, numbers and hyphens in the name."; exit 1 ;;
esac

# ---- Fly's tool --------------------------------------------------------------

# It's usually installed in one of these folders, which a new Mac doesn't search.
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
  echo "Sign in to Fly in the browser window that opens. You can make an account there too."
  sprite login
  SPRITES="$(sp list)" || { echo "That sign-in didn't work. Please run this again."; exit 1; }
fi

# ---- the Sprite --------------------------------------------------------------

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

echo "Installing Ulysses and checking it. This can take a minute…"
LOG="$(mktemp)"
trap 'rm -f "$LOG"; stty echo 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
if ! SPRITE_NAME="$NAME" MODULE=ulysses.home SPRITE_ORG="$ORG" ./scripts/deploy.sh >"$LOG" 2>&1; then
  tail -n 25 "$LOG"
  echo "Ulysses couldn't be installed. Please run this again."
  exit 1
fi

# Telegram and email must be able to reach it. Nothing private is shown without a secret.
sp config update -s "$NAME" --url-auth public --label "$LABEL" >/dev/null
URL="$(sp info -s "$NAME" | grep -Eo 'https://[a-z0-9-]+\.sprites\.app' | head -n 1)"
[ -n "$URL" ] || { echo "Couldn't find the Sprite's web address."; exit 1; }
ZONE="$(readlink /etc/localtime 2>/dev/null | sed -n 's#.*/zoneinfo/##p')"

home() { sp exec -s "$NAME" --no-stdin --dir /home/sprite/ulysses -- python3 -m ulysses.home "$@"; }

LINK="$(home start --url "$URL" --name "$NAME" --timezone "${ZONE:-UTC}" 2>/dev/null | tail -n 1)"

# With nobody at the keyboard to answer questions, show the setup page instead.
if [ ! -t 0 ] && [ -z "${ULYSSES_ASK:-}" ]; then
  printf '\nYour Ulysses is installed. Open this private link to set it up. It works for 24 hours:\n\n%s\n\n' "$LINK"
  echo "Don't share this link."
  exit 0
fi

# ---- connections -------------------------------------------------------------

# Send JSON from stdin to Fly's connector API. Prints only the HTTP status.
fly_post() {
  sp api "/v1/oauth/connections/$1" -- -s -o /dev/null -w '\n%{http_code}\n' -X POST \
    -H 'Content-Type: application/json' --data-binary @- 2>/dev/null | tail -n 1
}

# Read a key without showing it. What's typed goes into SECRET.
ask_secret() {
  printf '%s' "$1"
  stty -echo 2>/dev/null || true
  read -r SECRET || { stty echo 2>/dev/null || true; echo; echo "Setup stopped. Run this again to finish."; exit 1; }
  stty echo 2>/dev/null || true
  echo
  SECRET="$(printf '%s' "$SECRET" | tr -d '[:space:]')"
}

POLICY="\"access_policy\":{\"sprite_labels\":[\"$LABEL\"]}"
DONE=" $(home done 2>/dev/null | tail -n 1) "
echo

case "$DONE" in *" telegram "*) echo "✓ Telegram is connected" ;; *)
  echo "1. Your Telegram bot. In Telegram, message @BotFather, send /newbot, and copy the token it gives you."
  while :; do
    ask_secret "   Paste the token (it stays hidden), then press Return: "
    case "$SECRET" in
      *[!A-Za-z0-9:_-]*|"") echo "   That doesn't look like a bot token. Try again."; continue ;;
      [0-9]*:?*) ;;
      *) echo "   That doesn't look like a bot token. Try again."; continue ;;
    esac
    STATUS="$(printf '{"name":"telegram-%s","base_api_url":"https://api.telegram.org","access_token":"%s","auth_method":"url_path","auth_url_path_template":"bot{token}",%s}' \
      "$NAME" "$SECRET" "$POLICY" | fly_post custom_api)"
    SECRET=""
    case "$STATUS" in 2??) ;; *) echo "   Fly couldn't save that (error $STATUS). Try again."; continue ;; esac
    if RESULT="$(home connect telegram 2>/dev/null)"; then echo "✓ Telegram is connected"; break; fi
    echo "   $(printf '%s\n' "$RESULT" | tail -n 1)"
  done ;;
esac

case "$DONE" in *" gemini "*) echo "✓ Gemini is connected" ;; *)
  echo
  echo "2. Your Gemini key, which lets Ulysses understand things. Get one at https://aistudio.google.com/apikey"
  echo "   On the free tier, Google may use what Ulysses checks to improve its products."
  while :; do
    ask_secret "   Paste the key (it stays hidden), then press Return: "
    case "$SECRET" in *[!A-Za-z0-9._-]*|"") echo "   That doesn't look like a Gemini key. Try again."; continue ;; esac
    STATUS="$(printf '{"provider":"gemini","api_key":"%s",%s}' "$SECRET" "$POLICY" | fly_post api_key)"
    SECRET=""
    case "$STATUS" in 2??) ;; *) echo "   Fly or Google didn't accept that key (error $STATUS). Try again."; continue ;; esac
    if RESULT="$(home connect gemini 2>/dev/null)"; then echo "✓ Gemini is connected"; break; fi
    echo "   $(printf '%s\n' "$RESULT" | tail -n 1)"
    echo "   Run this again in a few minutes. If it still fails, remove this Gemini connection in Fly first."
    exit 1
  done ;;
esac

# Ulysses only receives email, so AgentMail doesn't need the person's address or a code.
add_email() {
  BELL="$(home bell 2>/dev/null | tail -n 1)"
  case "$BELL" in https://*) ;; *) return 1 ;; esac
  USERNAME="ulysses-$(LC_ALL=C tr -dc 'a-z0-9' </dev/urandom 2>/dev/null | head -c 10)"
  MADE="$(printf '{"username":"%s"}' "$USERNAME" | curl -fsS -X POST -H 'Content-Type: application/json' \
    --data-binary @- https://api.agentmail.to/v0/agent/sign-up 2>/dev/null | tr -d '\n')" || return 1
  KEY="$(printf '%s' "$MADE" | sed -n 's/.*"api_key" *: *"\([A-Za-z0-9._-]*\)".*/\1/p')"
  INBOX="$(printf '%s' "$MADE" | sed -n 's/.*"inbox_id" *: *"\([A-Za-z0-9@._-]*\)".*/\1/p')"
  MADE=""
  [ -n "$KEY" ] && [ -n "$INBOX" ] || return 1
  # The signal only covers this inbox. Both secrets go to curl through a pipe.
  printf 'header = "Authorization: Bearer %s"\ndata = "{\\"url\\":\\"%s\\",\\"event_types\\":[\\"message.received\\"],\\"inbox_ids\\":[\\"%s\\"]}"\n' \
    "$KEY" "$BELL" "$INBOX" | curl -fsS -o /dev/null -X POST -H 'Content-Type: application/json' \
    -K - https://api.agentmail.to/v0/webhooks 2>/dev/null || return 1
  STATUS="$(printf '{"provider":"agentmail","api_key":"%s",%s}' "$KEY" "$POLICY" | fly_post api_key)"
  KEY=""
  case "$STATUS" in 2??) ;; *) return 1 ;; esac
  home connect email "$INBOX" >/dev/null 2>&1
}

case "$DONE" in *" email "*) echo "✓ Email is connected" ;; *)
  echo
  echo "3. Email, which lets Ulysses watch by itself. It gets its own inbox, which can only receive email."
  echo "   AgentMail (agentmail.to) runs the inbox and keeps its email. You don't need to sign up or give a password."
  printf "   Make the inbox? Type y, then press Return: "
  read -r ANSWER || ANSWER=""
  case "$ANSWER" in
    y|Y|yes|Yes|YES)
      if add_email; then echo "✓ Email is connected"
      else echo "   The inbox couldn't be set up. Everything else still works. Run this again to try email again."; fi ;;
    *) echo "   Skipped. Run this again whenever you want to add it." ;;
  esac ;;
esac

# ---- finished ----------------------------------------------------------------

START="$(home link 2>/dev/null | tail -n 1)"
echo
case "$START" in
  https://t.me/*)
    echo "Your Ulysses is ready. Open this link, then tap Start in Telegram:"
    printf '\n%s\n\n' "$START"
    echo "Don't share it. The first person to use it becomes your Ulysses's owner." ;;
  *) echo "Your Ulysses is up to date. You can close this window." ;;
esac
