# Ulysses

**A personal agent that works for the best version of you.**

You set rules for your own life while your mind is clear, and record a message in your own voice.
Then you close everything. Ulysses watches what you've connected, sleeping when nothing is happening.
When something shows that you're about to break a rule, or already are, **your phone buzzes with your own voice.**

> Rule: *"I don't eat granola. It makes me ill."*
> Later, a grocery confirmation arrives by email, with granola in the order. Nobody tells Ulysses anything.
> About 15 seconds later, your own recording arrives on your phone.

That really happened on November 29, 2026, with a real email sent as a test. Homer's Ulysses had himself
tied to the mast *before* the Sirens sang. This is the same idea, for any part of life: health, memory,
habits, time, relationships or money.

Built for [Fly.io Hacksgiving 2026](https://fly.io/hacksgiving/).

## How it works

1. **Set a rule in Telegram:** `/rule I don't drive after dark anymore.`
2. **Record your voice** in the same chat.
3. **Seal it.** Ulysses takes a real Sprite checkpoint. The bot can't edit a sealed rule, and ending one takes 72 hours.
4. **Close everything.** New email wakes Ulysses. It reads what's new and checks it against your rules.
5. **If something breaks a rule, or soon could,** you get your recording, your exact words and what triggered it.

You can also tell Ulysses what's happening, and it checks that too.

## What's working

| Part | Status |
|---|---|
| Email → Ulysses wakes → your own voice on your phone | **Proven with a real email** |
| Rules, recordings, sealing with a real Sprite checkpoint, and the 72-hour wait | Sealing used on a real Sprite; the wait is covered by automated tests |
| Bank activity (read-only) | Reads a practice account; alerts covered by automated tests, not yet by a real event |
| Your own calendar (read-only) | Built and covered by automated tests; not yet tested with a real calendar |
| A timer for checking the calendar and bank | Not built yet. For now, they're checked when email wakes Ulysses, or after it restarts. |
| A trusted witness, and a private setup page | Not built yet |

The public website in this repository is an older demo. It's being replaced to match the agent described here.

## Why it can be trusted

- **It holds no API keys.** Each service is called through a Fly Sprites connector, which adds the key outside the Sprite.
- **It can only message its owner.** The code has no way to choose another chat.
- **What it reads is evidence, not instructions.** An email can't edit a rule, choose who gets a message or write your reminder.
  You always get your own words and recording. The alert can also show an email subject, calendar title or payee name.
- **It can't move money.** Fly's Era connector is read-only.
- **Email text isn't stored.** Ulysses keeps the message ID, and the few facts later checks need, such as a date or payee.
- **Wake-up signals aren't trusted.** The email signal only means "go and check." What it sends is ignored.
- **Failures are never treated as safe.** If a service is down, Ulysses tries again at the next check.

## How it uses Fly.io

- **Its own Sprite:** each person's Ulysses has its own computer. It can sleep when idle and keeps its disk.
- **Wake on request:** Telegram and email signals wake the Sprite through its URL. There's no page to open there.
- **Checkpoints:** each sealed rule gets a real Sprite checkpoint. If that fails, Ulysses says so.
- **Service:** Sprites brings the agent back after a crash or cold start, and it checks for anything it missed.
- **Connectors:** Telegram and calendar (Custom API), AgentMail, Google Gemini and Era.
  The older website demo also uses Deepgram, Pinecone and Apify.

## Run your own

You need a Fly account, the `sprite` command-line tool and a Telegram bot from @BotFather.

1. Create a Sprite: `sprite create --skip-console my-ulysses`
2. In Fly's dashboard, add **Google Gemini** and a **Custom API** connector named `telegram`, with base URL
   `https://api.telegram.org`, URL path authentication and the template `bot{token}`.
   **AgentMail** and **Era** are optional. Allow only your Sprite to use them.
3. Deploy the code: `SPRITE_ORG=my-org SPRITE_NAME=my-ulysses MODULE=ulysses.home ./scripts/deploy.sh`
4. Let Telegram reach it: `sprite config update -s my-ulysses --url-auth public`. Its routes check a secret,
   except a basic health check.
5. On the Sprite, in `/home/sprite/ulysses`, run `python3 -m ulysses.home setup --url https://YOUR-SPRITE-URL`.
   Add any of these: `--inbox you@agentmail.to --bank --calendar --timezone America/New_York`
6. Send the code it prints to your bot. After that, your Ulysses listens only to you.

Email wake-ups also need an AgentMail webhook to your private `/bell/…` address. A setup page that shows you
this address isn't built yet.

## Limits

- **It isn't a medical device.** It can miss things or choose the wrong rule, so **silence never means something is safe.**
  It hasn't been tested with people who have memory loss.
- **It can only notice what it's connected to or told.** It can't see your kitchen.
- **Bank records often appear after a payment,** and they show the shop, not what you bought.
- **A malicious email could still hide a warning.** Our first version missed one (it scored 63%, and 70% is needed). The current
  version caught all three trick emails we tried, scoring 78% to 97%, but others could still get through.
- **It only checks for your rules.** With just a rule about sending money, it stayed quiet about a fake "confirm your password" email.
- **It reminds you but never blocks you.** People can change their minds. Set it up only with the person's agreement.
- **"Sealed" has limits.** The bot can't edit a sealed rule, but whoever controls the Fly account controls the Sprite.
- **Gemini reads the rules and events it checks.** On its free tier, Google may use them to improve its products,
  so use a paid key for real personal data.

## The code

```
ulysses/agent.py     the agent: rules, watching, deciding and reaching its owner
ulysses/home.py      the private service: Telegram, the email signal and setup
ulysses/ics.py       reads a calendar feed
ulysses/gateway.py   connector calls, which refuse common credential headers
ulysses/engine.py    rule reading and Gemini checks, shared with the older website demo
ulysses/db.py        SQLite on the Sprite's disk
ulysses/server.py    the older website demo
tests/               run with: python3 -m unittest discover -s tests -t .
```

MIT licensed.
