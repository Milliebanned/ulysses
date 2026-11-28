# Ulysses

**Works for the best version of you.**

You set the rules while you're thinking clearly. Later, when you're not (2 a.m.,
angry, grieving, under pressure from a scammer, or as memory fades), Ulysses holds you to them, in your own voice.

Built for [Fly.io Hacksgiving 2026](https://fly.io/hacksgiving/). Ulysses lives on a
[Fly Sprite](https://fly.io/sprites/) and reaches every outside service through
[Sprites connectors](https://fly.io/connectors/), so it needs **no API keys on its
computer**. Its bank connector is read-only, so it **cannot move money**.

**Try it:** https://ulysses-b6w3m.sprites.app (about a minute, no sign-up)  
**Read the docs:** https://ulysses-b6w3m.sprites.app/docs (why it's useful, how it uses Fly.io, how it was built)

> Work in progress. This README grows as the build does.

## What works today

1. **Make a rule** by typing one or choosing a ready-made one, then seal it. A sealed rule can't be edited.
2. **Record a message to yourself.** It stays in your browser and is never uploaded.
3. **Let the Siren sing.** Ulysses tests an example event against your rule, and each step
   appears as its connector responds. If the rule is broken, the on-page phone rings with your voice.
4. **Try to talk it out of the rule.** Gemini names your tactics, then Ulysses reads the sealed
   rule from disk again and compares its fingerprint.

**What's real:** every check shown, and the verdict. The web search is refreshed about once a day,
and the page shows when it last ran. **What's an example:** the five events, and the practice bank
account they're checked against. Visitor tests never message anyone.

**The rule decides, not the AI.** `rule_fires` in `ulysses/engine.py` is the whole verdict. If a
service is down, the page says so. If Ulysses can't check whether a payee is new, it says it
can't decide and never calls the payment safe.

## Connectors

| Connector | Job | In the public demo |
|---|---|---|
| Era | Reads a practice bank account, read-only | Yes |
| Google Gemini | Turns custom sentences into rules, and flags pressure (Decisions API) | Yes |
| Pinecone | Matches messages to known scam patterns | Yes |
| Apify | Searches the web for public reports | Yes |
| Deepgram | Made the sample voice | Yes |
| AgentMail, Box, Telegram | Connected and tested from the Sprite | Not yet |

## Layout

```
ulysses/gateway.py   every outside call goes through the Sprites gateway; refuses credential headers
ulysses/engine.py    rules, the verdict, and the evidence steps
ulysses/db.py        SQLite on the Sprite's persistent disk (separate from the code)
ulysses/server.py    web service on :8080 (the Sprite URL routes here and wakes the Sprite)
tests/               includes a test that fails if anything resembling a key is committed
scripts/deploy.sh    copy to the Sprite, run tests there, (re)start the service
```

## Run the tests

```sh
python3 -m unittest discover -s tests -t .
```
