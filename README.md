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

**[Website](https://ulysses-b6w3m.sprites.app)** · **[Try the live demo](https://ulysses-b6w3m.sprites.app/demo)** (about a minute, no sign-up) · **[Read the docs](https://ulysses-b6w3m.sprites.app/docs)**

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
| A one-command install that adds the connections and makes an inbox | Tested with stand-ins for Fly and AgentMail, including failures. A real new install hasn't been finished yet. |
| A trusted witness, and using Box, Pinecone and Apify in the agent | Not built yet |

In the **live demo**, you seal rules, then an example email, calendar event or payment arrives. You don't say that you're
breaking a rule. It scores your rules with the same code as the private agent. The events are made up, but every check is real.
The phone is on the page, and the demo never sends email or messages anyone.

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
- **Wake on request:** Telegram and email signals wake the Sprite through its URL. The setup page only shows your details with a private link that expires.
- **Checkpoints:** each sealed rule gets a real Sprite checkpoint. If that fails, Ulysses says so.
- **Service:** Sprites brings the agent back after a crash or cold start, and it checks for anything it missed.
- **Connectors:** Telegram and calendar (Custom API), AgentMail, Google Gemini and Era.
  Deepgram made the demo's sample voice.

## Get your own Ulysses

Everyone runs their own copy, on their own Fly account with their own connections. Nobody shares a Ulysses.
You need a Mac or Linux computer, Telegram, a Google account for Gemini, and a Fly account. The installer asks before
adding Fly's `sprite` tool. If you don't use a terminal,
someone you trust can do this part. They'll be able to control your Ulysses if they can access your Fly account.

**Follow the [illustrated five-step guide](https://ulysses-b6w3m.sprites.app/start).** In short:

1. Make a Telegram bot with @BotFather and copy its token.
2. Copy a [Gemini key](https://aistudio.google.com/apikey).
3. Run this command. Sign in to Fly, paste the two codes and answer its questions:

   ```sh
   cd ~ && curl -fsSL https://github.com/Milliebanned/ulysses/archive/refs/heads/main.tar.gz | tar xz && cd ulysses-main && ./install.sh
   ```

4. Open the link it gives you and tap **Start** in Telegram. After that, your Ulysses only answers you.
5. Set a rule, record your voice, seal it and **close everything**.

The installer creates your Sprite and adds the connections through Fly's API. Each one is limited by label to your Ulysses.
With your permission, it also makes an AgentMail inbox that can only receive email. You don't need to sign up for it. Its
wake-up signal only covers that inbox. Keys go straight to Fly's connectors. The installer doesn't save them on your computer
or put them on the Sprite. Fly has the only copy of the inbox's key, so if you remove that connection, you can't get back
into the inbox.

To forward your normal email, or connect a calendar or bank, send `/setup` to your bot. You still set those up by hand.
Run the same command again to update Ulysses or finish setup. Your rules and settings are kept.

The services have their own limits and prices. Fly charges for anything beyond your plan's included usage.

## Limits

- **It isn't a medical device.** It can miss things or choose the wrong rule, so **silence never means something is safe.**
  It hasn't been tested with people who have memory loss.
- **If Fly can't wake the Sprite, Ulysses can't warn anyone.** This happened to the builder's Ulysses on November 29, 2026,
  after the real email test. It's designed to check for anything it missed when it starts again, but that may be too late.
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
ulysses/home.py      the private service: Telegram, wake-up signals and the setup page
ulysses/setup.py     checks and turns on each connection
install.sh           gives one person their own Ulysses
ulysses/ics.py       reads a calendar feed
ulysses/gateway.py   connector calls, which refuse common credential headers
ulysses/engine.py    reads rules and scores events; used by both the agent and the demo
ulysses/db.py        SQLite on the Sprite's disk
ulysses/demo.py      the public demo
ulysses/server.py    the public website
tests/               run with: python3 -m unittest discover -s tests -t .
```

MIT licensed.
