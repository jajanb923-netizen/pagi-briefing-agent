#!/usr/bin/env bash
# Pagi — deploy to a Fly.io Sprite.
# Prerequisites:
#   - sprite CLI authed:  `sprite login` (browser OAuth) or
#     `sprite auth setup --token "org-slug/org-id/token-id/token-value"`
#     (token comes from the Fly.io dashboard; never paste it in chat or in this repo)
#   - Connectors created in the dashboard (see below) with access
#     granted to sprites named pagi-*.
#   - Env vars set (gateway URLs from the connector detail pages — these are
#     NOT secrets: the gateway authenticates the calling Sprite, not the URL).
#
# Deploy modes (SEARCH_PROVIDER):
#   github (default, Plan B — no third-party keys needed):
#     - GitHub connector (OAuth in dashboard, no key to paste)
#       GITHUB_GATEWAY_URL="https://api.sprites.dev/v1/gateway/github/<conn-id>"
#     - OpenRouter managed connector (1 click in dashboard, no key; :free = $0)
#       MODEL_GATEWAY_URL="https://api.sprites.dev/v1/gateway/openrouter/<conn-id>"
#       MODEL_NAME="openai/gpt-oss-20b:free"
#   tavily (Plan A — needs a Tavily key + a Groq key in the dashboard):
#     - Tavily connector (community, bring your own key)
#       TAVILY_GATEWAY_URL="https://api.sprites.dev/v1/gateway/tavily/<conn-id>"
#     - Groq Custom API connector (base https://api.groq.com/openai/v1)
#       MODEL_GATEWAY_URL="https://api.sprites.dev/v1/gateway/custom/<conn-id>"
#       MODEL_NAME="openai/gpt-oss-20b"
# Usage: SEARCH_PROVIDER=github GITHUB_GATEWAY_URL=... MODEL_GATEWAY_URL=... ./deploy.sh
set -euo pipefail

SPRITE="${SPRITE:-pagi}"
ORG="${ORG:-jajan-bae}"
SEARCH_PROVIDER="${SEARCH_PROVIDER:-github}"
MODEL_NAME="${MODEL_NAME:-openai/gpt-oss-20b:free}"

if [ "$SEARCH_PROVIDER" = "github" ]; then
  : "${GITHUB_GATEWAY_URL:?set GITHUB_GATEWAY_URL from the GitHub connector page}"
elif [ "$SEARCH_PROVIDER" = "tavily" ]; then
  : "${TAVILY_GATEWAY_URL:?set TAVILY_GATEWAY_URL from the Tavily connector page}"
else
  echo "SEARCH_PROVIDER must be github or tavily" >&2; exit 1
fi
: "${MODEL_GATEWAY_URL:?set MODEL_GATEWAY_URL from the model connector page}"

export PATH="$HOME/.local/bin:$PATH"

echo "== 1. Sprite (create if missing) =="
if sprite list -o "$ORG" 2>/dev/null | grep -q "^${SPRITE}\b"; then
  echo "sprite $SPRITE already exists"
else
  sprite create -o "$ORG" --skip-console --label hacksgiving "$SPRITE"
fi

echo "== 2. Push agent code =="
sprite file push -o "$ORG" -s "$SPRITE" agent.py /app/agent.py

echo "== 3. Public URL (judges + demo need no login) =="
sprite config update -o "$ORG" -s "$SPRITE" --url-auth public

echo "== 4. Register service 'pagi' (port 8080, auto-starts on wake) =="
cat > /tmp/pagi-service.json <<EOF
{
  "cmd": "python3",
  "args": ["-u", "/app/agent.py"],
  "dir": "/app",
  "env": {
    "PORT": "8080",
    "DATA_DIR": "/app/data",
    "SEARCH_PROVIDER": "$SEARCH_PROVIDER",
    "MODEL_NAME": "$MODEL_NAME",
    "TAVILY_GATEWAY_URL": "${TAVILY_GATEWAY_URL:-}",
    "GITHUB_GATEWAY_URL": "${GITHUB_GATEWAY_URL:-}",
    "MODEL_GATEWAY_URL": "$MODEL_GATEWAY_URL"
  },
  "http_port": 8080,
  "needs": []
}
EOF
sprite api -o "$ORG" "/v1/sprites/$SPRITE/services/pagi" -- \
  -X PUT -H "Content-Type: application/json" --data-binary @/tmp/pagi-service.json

echo "== 5. Start service =="
sprite api -o "$ORG" "/v1/sprites/$SPRITE/services/pagi/start" -- -X POST

echo "== 6. Health check (wakes the sprite; may take ~30s cold) =="
sprite info -o "$ORG" -s "$SPRITE"
# NOTE: the Sprite's real URL is https://pagi-b63rf.sprites.app — NOT
# ${SPRITE}-${ORG}.sprites.app (that guess was wrong; verified 28 Nov).
HEALTH_URL="${SPRITE_URL:-https://pagi-b63rf.sprites.app}"
for i in $(seq 1 12); do
  if curl -fsS "${HEALTH_URL}/health" 2>/dev/null; then
    echo; echo "OK — Pagi is live."
    exit 0
  fi
  echo "waiting for wake ($i/12)…"
  sleep 5
done
echo "WARNING: health check did not answer — check service logs:"
echo "  sprite api -o $ORG /v1/sprites/$SPRITE/services/pagi/logs"
exit 1
