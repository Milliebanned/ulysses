# Ulysses

**Works for the best version of you.**

You set the rules while you're thinking clearly. Later, when you're not (2 a.m.,
angry, grieving, under pressure from a scammer, or as memory fades), Ulysses holds
you to them, in your own voice.

Built for [Fly.io Hacksgiving 2026](https://fly.io/hacksgiving/). Ulysses lives on a
[Fly Sprite](https://fly.io/sprites/) and reaches every outside service through
[Sprites connectors](https://fly.io/connectors/), so **no API key ever lands on its
computer**, and it **cannot move money**.

> Work in progress. This README grows as the build does.

## Connectors and what each one does

| Connector | Job |
|---|---|
| Google Gemini | Turns spoken rules into structured rules; yes/no decisions with confidence (Decisions API) |
| Era | Reads your bank, read-only. The connector does not forward money movement. |
| AgentMail | Ulysses's own inbox (bank alerts, "send me money" emails) |
| Pinecone | Memory: what's normal for you, and known scam patterns |
| Box | Your sealed rules and voice recordings |
| Apify | Looks up unknown payees and messages in public scam reports |
| Deepgram | Speech to text for spoken rules; audio for voice notes |
| Telegram (Custom API connector) | Reaches your phone with a voice note |

## Layout

```
ulysses/gateway.py   every outside call goes through the Sprites gateway; refuses credential headers
ulysses/db.py        SQLite on the Sprite's persistent disk (separate from the code)
ulysses/server.py    web service on :8080 (the Sprite URL routes here and wakes the Sprite)
tests/               includes a test that fails if anything resembling a key is committed
scripts/deploy.sh    copy to the Sprite, run tests there, (re)start the service
```

## Run the tests

```sh
python3 -m unittest discover -s tests -t .
```
