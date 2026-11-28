# 🌅 Pagi — a personal briefing agent that lives on a Fly.io Sprite

**Hacksgiving 2026 entry** · Fly.io · Grand prize track

Pagi ("morning" in Bahasa Indonesia) is a personal agent that lives on a
Fly.io Sprite. Give it a topic and it researches the live web, writes a
short briefing with cited sources, and saves every briefing to the Sprite's
persistent disk — so your briefings survive sleep, wake, and checkpoints.
Open its URL any morning and your briefings are still there.

- 🚀 **Live demo:** https://pagi-jajan-bae.sprites.app/ *(live after deploy — see STATUS.md)*
- 🏆 **Hacksgiving 2026:** https://fly.io/hacksgiving/

## What it does

```
You: "berita AI hari ini"
Pagi: 1. searches the live web (Tavily connector — today's news, not stale knowledge)
      2. synthesises a ≤250-word briefing with a model (Groq gpt-oss-20b)
      3. saves it to the Sprite's persistent disk (briefings.jsonl)
      4. serves it on the Sprite's own public URL
```

- Briefings in **Bahasa Indonesia** by default (it's a personal agent for an
  Indonesian user), with an English option.
- Every claim comes from that day's search results, with title + URL cited.
  If nothing fresh is found, Pagi says so — it never invents facts.

## How it runs on Sprites

- **Sprite:** `pagi` in the `jajan-bae` org, Ubuntu base image, Python stdlib only.
- **Service:** `agent.py` runs as a Sprite service on port 8080, so the Sprite
  wakes on HTTP request and sleeps when idle (idle = not billed).
- **Persistence:** briefings live in `data/briefings.jsonl` on the Sprite's
  ext4 disk — they survive hibernation and checkpoint restores.
- **URL:** public (`--url-auth public`), no login needed to read briefings.

## Connectors (the interesting part)

Pagi uses **two Sprites connectors** and holds **zero credentials** — the agent
only knows gateway URLs; the Sprites gateway attaches the stored credentials.

| Connector | Used for | Credential lives in |
|---|---|---|
| **Tavily** (community connector) | Live web search (`POST /search`) | Fly.io org, never in the Sprite |
| **Groq — Custom API connector** | Model `openai/gpt-oss-20b` via OpenAI-compatible `/chat/completions` | Fly.io org, never in the Sprite |

The model client is provider-agnostic (gateway base URL + model name from the
environment), so the same code also works with the **OpenRouter managed
connector** with no code change.

No API key, token, or secret is in this repo, in the Sprite's environment, or
in any file Pagi writes.

## Run it yourself

```bash
# 1. Create the Sprite (needs: sprite auth setup with a Sprites API token)
sprite create pagi --skip-console --label hacksgiving

# 2. Push the agent in
sprite file push -s pagi agent.py /app/agent.py

# 3. Make its URL public
sprite config update -s pagi --url-auth public

# 4. Register + start the service (gateway URLs from your connector pages)
TAVILY_GATEWAY_URL="https://api.sprites.dev/v1/gateway/tavily/<conn-id>" \
MODEL_GATEWAY_URL="https://api.sprites.dev/v1/gateway/custom/<conn-id>" \
  bash deploy.sh

# 5. Try it
curl https://pagi-<org>.sprites.app/health
curl -X POST https://pagi-<org>.sprites.app/api/brief \
  -H 'Content-Type: application/json' \
  -d '{"topic": "berita AI hari ini", "lang": "id"}'
```

Or run it locally (stub gateways, no keys) — see `test_local.py`:
```bash
python3 test_local.py   # 12/12 checks, zero network calls to real APIs
```

## Cost

- Fly.io Free plan: $1 starter credit, no card. A Sprite bills only while
  awake; Pagi idles to $0 between briefings. A few hours of demo ≈ < $0.10.
- Tavily free plan: 1,000 credits/month, no card. One briefing = 1 credit.
- Groq free tier: one briefing ≈ 2,000 in + ≤1,024 out tokens.

## Files

- `agent.py` — the whole agent (stdlib only, ~400 lines)
- `test_local.py` — end-to-end test with stub gateways (12 checks)
- `deploy.sh` — Sprite create → push → service → public URL → health check
- `DESIGN.md` — why this design, connector choices, budget, fallbacks
- `DEMO.md` — the demo script + Reddit post draft
- `STATUS.md` — build log

## License

MIT — see `LICENSE`.
