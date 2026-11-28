# 🌅 Pagi — a personal briefing agent that lives on a Fly.io Sprite

**Hacksgiving 2026 entry** · Fly.io · Grand prize track

Pagi ("morning" in Bahasa Indonesia) is a personal agent that lives on a
Fly.io Sprite. Give it a topic and it researches live data, writes a
short briefing with cited sources, and saves every briefing to the Sprite's
persistent disk — so your briefings survive sleep, wake, and checkpoints.
Open its URL any morning and your briefings are still there.

**Repo Radar mode (deployed):** give it a topic and Pagi finds the hottest
GitHub repos about it, then writes a short digest — what each repo does,
why it's notable, with stars, language, and links. The same agent also
supports a Tavily web-news mode (see DESIGN.md) with no code change: only
the research source swaps via `SEARCH_PROVIDER`.

- 🚀 **Live demo:** https://pagi-jajan-bae.sprites.app/ *(live after deploy — see STATUS.md)*
- 🏆 **Hacksgiving 2026:** https://fly.io/hacksgiving/

## What it does

```
You: "AI agents"
Pagi: 1. searches GitHub for the hottest repos on the topic (GitHub connector)
      2. synthesises a ≤250-word digest with a model (OpenRouter, gpt-oss-20b:free)
      3. saves it to the Sprite's persistent disk (briefings.jsonl)
      4. serves it on the Sprite's own public URL
```

- Briefings in **Bahasa Indonesia** by default (it's a personal agent for an
  Indonesian user), with an English option.
- Every claim comes from live search results, with title + URL cited.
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
| **GitHub** (OAuth) | Live repo search (`GET /search/repositories`) | Fly.io org, never in the Sprite |
| **OpenRouter — managed** | Model `openai/gpt-oss-20b:free` via OpenAI-compatible `/chat/completions` | Fly.io org, never in the Sprite |

The model client is provider-agnostic (gateway base URL + model name from the
environment), so the same code also works with **Tavily** (web search) +
**Groq** (Custom API connector) by setting `SEARCH_PROVIDER=tavily` — see
`deploy.sh` and DESIGN.md.

No API key, token, or secret is in this repo, in the Sprite's environment, or
in any file Pagi writes.

## Run it yourself

```bash
# 1. Create the Sprite (needs: `sprite login` in a browser, or a Sprites API token)
sprite create pagi --skip-console --label hacksgiving

# 2. Push the agent in
sprite file push -s pagi agent.py /app/agent.py

# 3. Make its URL public
sprite config update -s pagi --url-auth public

# 4. Register + start the service (gateway URLs from your connector pages)
SEARCH_PROVIDER=github \
GITHUB_GATEWAY_URL="https://api.sprites.dev/v1/gateway/github/<conn-id>" \
MODEL_GATEWAY_URL="https://api.sprites.dev/v1/gateway/openrouter/<conn-id>" \
MODEL_NAME="openai/gpt-oss-20b:free" \
  bash deploy.sh

# 5. Try it
curl https://pagi-<org>.sprites.app/health
curl -X POST https://pagi-<org>.sprites.app/api/brief \
  -H 'Content-Type: application/json' \
  -d '{"topic": "AI agents", "lang": "id"}'
```

Or run it locally (stub gateways, no keys) — see `test_local.py`:
```bash
python3 test_local.py   # 12/12 checks, zero network calls to real APIs
```

## Cost

- Fly.io Free plan: $1 starter credit, no card. A Sprite bills only while
  awake; Pagi idles to $0 between briefings. A few hours of demo ≈ < $0.10.
- OpenRouter managed connector: `:free` models = $0, billed to Fly.
- GitHub connector: OAuth, no key, no cost.

## Files

- `agent.py` — the whole agent (stdlib only, ~400 lines)
- `test_local.py` — end-to-end test with stub gateways (12 checks)
- `deploy.sh` — Sprite create → push → service → public URL → health check
- `DESIGN.md` — why this design, connector choices, budget, fallbacks
- `DEMO.md` — the demo script + Reddit post draft
- `STATUS.md` — build log

## License

MIT — see `LICENSE`.
