#!/usr/bin/env bash
# Pagi — deploy to a Fly.io Sprite.
# Prerequisites:
#   - sprite CLI authed:  sprite auth setup --token "org-slug/org-id/token-id/token-value"
#     (token comes from the Fly.io dashboard; never paste it in chat or in this repo)
#   - Connectors created in the dashboard (Tavily + Groq Custom API) with access
#     granted to sprites named pagi-*.
#   - Env vars set (gateway URLs from the connector detail pages — these are
#     NOT secrets: the gateway authenticates the calling Sprite, not the URL):
#       TAVILY_GATEWAY_URL="https://api.sprites.dev/v1/gateway/tavily/<conn-id>"
#       MODEL_GATEWAY_URL="https://api.sprites.dev/v1/gateway/custom/<conn-id>"
#       MODEL_NAME="openai/gpt-oss-20b"   (optional)
# Usage: ./deploy.sh
set -euo pipefail

SPRITE="${SPRITE:-pagi}"
ORG="${ORG:-jajan-bae}"
MODEL_NAME="${MODEL_NAME:-openai/gpt-oss-20b}"

: "${TAVILY_GATEWAY_URL:?set TAVILY_GATEWAY_URL from the Tavily connector page}"
: "${MODEL_GATEWAY_URL:?set MODEL_GATEWAY_URL from the Groq connector page}"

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
    "MODEL_NAME": "$MODEL_NAME",
    "TAVILY_GATEWAY_URL": "$TAVILY_GATEWAY_URL",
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
for i in $(seq 1 12); do
  if curl -fsS "https://${SPRITE}-${ORG}.sprites.app/health" 2>/dev/null; then
    echo; echo "OK — Pagi is live."
    exit 0
  fi
  echo "waiting for wake ($i/12)…"
  sleep 5
done
echo "WARNING: health check did not answer — check service logs:"
echo "  sprite api -o $ORG /v1/sprites/$SPRITE/services/pagi/logs"
exit 1
