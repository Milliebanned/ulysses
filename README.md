# Ulysses

**Works for the best version of you.**

Write down what matters while your mind is clear: *"I don't eat granola. It makes me ill."*
If you forget it, or drift away from it, your own words come back when the moment calls for them,
along with a message in your own voice.

It can help people in the early stages of memory loss, and anyone who is tired, stressed, angry or
trying to keep a promise to themselves. Money rules are one optional use.

Built for [Fly.io Hacksgiving 2026](https://fly.io/hacksgiving/). Ulysses lives on a
[Fly Sprite](https://fly.io/sprites/) and reaches every outside service through
[Sprites connectors](https://fly.io/connectors/), so it needs **no API keys on its
computer**. Its bank connector is read-only, so it **cannot move money**.

**Try it:** https://ulysses-b6w3m.sprites.app (about a minute, no sign-up)  
**Read the docs:** https://ulysses-b6w3m.sprites.app/docs (what it's for, how it uses Fly.io, how it was built)

> Work in progress. This README grows as the build does.

## What works today

1. **Write or speak up to five notes** about anything, then seal them. Sealed notes can't be edited.
2. **Record a message to yourself.** It stays in your browser and is never uploaded.
3. **Describe a moment.** Gemini scores every note, and code brings back the best match at 70% or more.
   What comes back is always your exact words. If one fits, the on-page phone rings with your voice.
4. **Try to talk it round.** Ulysses reads your sealed notes from disk again and compares their fingerprint.

Optional money rules test example events against a practice bank account. For those, plain code
(`rule_fires` in `ulysses/engine.py`) makes the whole decision.

**Limits:** Ulysses isn't a medical device. It can miss a match, so silence never means something is
safe. It hasn't been tested with people who have memory loss. For now, you describe each moment
yourself, and visitor tests never message anyone. Noticing real moments by itself, sending reminders
to your real phone, and private personal copies aren't built yet.

## Connectors

| Connector | Job | In the public demo |
|---|---|---|
| Google Gemini | Compares moments with notes, reads custom money rules, names pressure tactics | Yes |
| Deepgram | Turns speech into text, and made the sample voice | Yes |
| Era | Money rules: reads a practice bank account, read-only | Yes |
| Pinecone, Apify | One money rule: known scam patterns and public reports | Yes |
| AgentMail, Box, Telegram | Connected and tested from the Sprite | Not yet |

## Layout

```
ulysses/gateway.py   every outside call goes through the Sprites gateway; refuses credential headers
ulysses/engine.py    notes, money rules and their decisions
ulysses/db.py        SQLite on the Sprite's persistent disk (separate from the code)
ulysses/server.py    web service on :8080 (the Sprite URL routes here and wakes the Sprite)
tests/               includes a test that fails if anything resembling a key is committed
scripts/deploy.sh    copy to the Sprite, run tests there, (re)start the service
```

## Run the tests

```sh
python3 -m unittest discover -s tests -t .
```
