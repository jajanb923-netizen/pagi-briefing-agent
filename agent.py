#!/usr/bin/env python3
"""Pagi — personal briefing agent that lives on a Fly.io Sprite.

You ask for a topic. Pagi searches the live web through the Sprites
Tavily connector, synthesises a short cited briefing with a model reached
through the Sprites gateway (Groq gpt-oss-20b by default), saves the
briefing to the Sprite's persistent disk, and serves it on the Sprite's
own URL (port 8080).

Design rules:
- Python standard library only. No dependencies to install.
- No credential ever lives in this file, in the Sprite env, or in the repo.
  The agent only knows *gateway URLs*; the Sprites gateway attaches the
  stored credentials (Tavily key, Groq key) on the way out.
- Both gateway URLs and the model name come from the environment, so the
  same code works with Groq (Custom API connector) or OpenRouter
  (managed connector) without a code change.

Environment:
  SEARCH_PROVIDER     "tavily" (default) or "github" (Repo Radar fallback)
  TAVILY_GATEWAY_URL  e.g. https://api.sprites.dev/v1/gateway/tavily/<conn-id>
  GITHUB_GATEWAY_URL  e.g. https://api.sprites.dev/v1/gateway/github/<conn-id>
  MODEL_GATEWAY_URL   e.g. https://api.sprites.dev/v1/gateway/custom/<conn-id>
                      or https://api.sprites.dev/v1/gateway/openrouter/<conn-id>
  MODEL_NAME          e.g. openai/gpt-oss-20b (default; use the ":free"
                      variant, e.g. openai/gpt-oss-20b:free, on OpenRouter)
  PORT                default 8080
  DATA_DIR            default ./data (briefings.jsonl lives here)

Repo Radar mode (SEARCH_PROVIDER=github): instead of Tavily web search, the
agent searches GitHub repositories for the topic through the Sprites GitHub
connector (OAuth, no key) and briefs on the hottest matching repos. Same
endpoints, same disk store, same model call — only the research source swaps.
Use it when no Tavily key is available.

Endpoints:
  GET  /                    web UI
  GET  /health              {"ok": true, ...}
  GET  /api/status          which connectors are configured (booleans only)
  POST /api/brief           {"topic": "...", "lang": "id"|"en"} -> briefing
  GET  /api/briefings       list, newest first
  GET  /api/briefings/<id>  one briefing
"""

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PORT", "8080"))
DATA_DIR = Path(os.environ.get("DATA_DIR", "./data"))
STORE = DATA_DIR / "briefings.jsonl"
SEARCH_PROVIDER = os.environ.get("SEARCH_PROVIDER", "tavily").strip().lower()
TAVILY_GATEWAY_URL = os.environ.get("TAVILY_GATEWAY_URL", "").rstrip("/")
GITHUB_GATEWAY_URL = os.environ.get("GITHUB_GATEWAY_URL", "").rstrip("/")
MODEL_GATEWAY_URL = os.environ.get("MODEL_GATEWAY_URL", "").rstrip("/")
MODEL_NAME = os.environ.get("MODEL_NAME", "openai/gpt-oss-20b")

MAX_TOPIC_LEN = 200
MAX_RESULTS = 5
MAX_SOURCE_CHARS = 1200
MAX_TOKENS_OUT = 1024

SYSTEM_PROMPTS = {
    "id": (
        "Kamu Pagi, agen briefing pribadi. Tulis briefing dalam Bahasa Indonesia, "
        "maksimal 250 kata: 3-5 poin penting, lalu bagian 'Sumber:' berisi judul dan URL. "
        "Hanya pakai fakta dari hasil pencarian yang diberikan. Jangan mengarang fakta, "
        "angka, atau kutipan. Kalau hasil pencarian kosong atau tidak relevan, katakan "
        "terus terang bahwa tidak ada info terbaru yang ditemukan."
    ),
    "en": (
        "You are Pagi, a personal briefing agent. Write a briefing in English, "
        "at most 250 words: 3-5 key points, then a 'Sources:' section with title and URL. "
        "Use only facts from the search results provided. Do not invent facts, "
        "numbers, or quotes. If the search results are empty or irrelevant, say plainly "
        "that no fresh information was found."
    ),
}


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def post_json(url, payload, timeout):
    """POST JSON to a URL, return parsed JSON. No auth header: the Sprites
    gateway identifies the calling Sprite and attaches the credential."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"gateway HTTP {e.code}: {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"gateway unreachable: {e.reason}")


def get_json(url, timeout):
    """GET JSON from a URL. No auth header: the Sprites gateway identifies
    the calling Sprite and attaches the credential."""
    req = urllib.request.Request(
        url, method="GET", headers={"Accept": "application/vnd.github+json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"gateway HTTP {e.code}: {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"gateway unreachable: {e.reason}")


def search_tavily(query):
    """Live web search through the Tavily connector (1 credit, basic)."""
    if not TAVILY_GATEWAY_URL:
        raise RuntimeError("Tavily connector not configured (TAVILY_GATEWAY_URL)")
    data = post_json(
        TAVILY_GATEWAY_URL + "/search",
        {
            "query": query,
            "search_depth": "basic",
            "max_results": MAX_RESULTS,
            "topic": "news",
            "time_range": "day",
            "include_answer": False,
        },
        timeout=30,
    )
    results = []
    for r in data.get("results", [])[:MAX_RESULTS]:
        results.append(
            {
                "title": (r.get("title") or "")[:200],
                "url": r.get("url") or "",
                "content": (r.get("content") or "")[:MAX_SOURCE_CHARS],
            }
        )
    return results


def search_github(query):
    """Live repo search through the GitHub connector (Repo Radar mode).

    Top matching repos by stars, via the gateway's /search/repositories.
    No key is ever held: the gateway attaches the OAuth token.
    """
    if not GITHUB_GATEWAY_URL:
        raise RuntimeError("GitHub connector not configured (GITHUB_GATEWAY_URL)")
    q = urllib.parse.quote_plus(query)
    url = (f"{GITHUB_GATEWAY_URL}/search/repositories?q={q}"
           f"&sort=stars&order=desc&per_page={MAX_RESULTS}")
    data = get_json(url, timeout=30)
    results = []
    for r in data.get("items", [])[:MAX_RESULTS]:
        desc = (r.get("description") or "").strip()
        meta = (f"★ {r.get('stargazers_count', 0)} · "
                f"{r.get('language') or '—'} · "
                f"updated {str(r.get('updated_at') or '')[:10]}")
        results.append(
            {
                "title": (r.get("full_name") or "")[:200],
                "url": r.get("html_url") or "",
                "content": (desc + "\n" + meta)[:MAX_SOURCE_CHARS],
            }
        )
    return results


def search_web(query):
    """Research step: Tavily web search by default, GitHub repo search in
    Repo Radar mode (SEARCH_PROVIDER=github)."""
    if SEARCH_PROVIDER == "github":
        return search_github(query)
    return search_tavily(query)


def summarise(topic, lang, sources):
    """One model call through the gateway. Returns the briefing text."""
    if not MODEL_GATEWAY_URL:
        raise RuntimeError("Model connector not configured (MODEL_GATEWAY_URL)")
    context = "\n\n".join(
        f"[{i+1}] {s['title']}\n{s['url']}\n{s['content']}"
        for i, s in enumerate(sources)
    )
    label = ("Hasil pencarian repo GitHub:" if SEARCH_PROVIDER == "github"
             else "Hasil pencarian web hari ini:")
    user_prompt = (
        f"Topik: {topic}\n\n{label}\n{context or '(tidak ada hasil)'}"
        f"\n\nTulis briefing-nya."
    )
    data = post_json(
        MODEL_GATEWAY_URL + "/chat/completions",
        {
            "model": MODEL_NAME,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPTS[lang]},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.3,
            "max_tokens": MAX_TOKENS_OUT,
        },
        timeout=90,
    )
    try:
        text = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"unexpected model response: {str(data)[:300]}")
    if not text:
        raise RuntimeError("model returned an empty briefing")
    return text


def load_briefings():
    if not STORE.exists():
        return []
    out = []
    for line in STORE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return sorted(out, key=lambda b: b.get("created_at", ""), reverse=True)


def save_briefing(record):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with STORE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def make_briefing(topic, lang):
    sources = search_web(topic)
    text = summarise(topic, lang, sources)
    now = datetime.now(timezone.utc)
    record = {
        "id": now.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(3).hex(),
        "topic": topic,
        "lang": lang,
        "created_at": now.isoformat(),
        "model": MODEL_NAME,
        "sources": sources,
        "briefing": text,
    }
    save_briefing(record)
    log(f"briefing {record['id']} topic={topic!r} sources={len(sources)}")
    return record


UI_BLURB = {
    "tavily": ("Minta topik apa pun. Pagi riset web live (connector Tavily), "
               "merangkumnya (model via Sprites gateway), lalu menyimpan briefing "
               "di disk Sprite yang persisten."),
    "github": ("Minta topik apa pun. Pagi mencari repo GitHub terpanas untuk "
               "topik itu (connector GitHub), merangkumnya jadi digest "
               "(model via Sprites gateway), lalu menyimpan briefing di disk "
               "Sprite yang persisten."),
}
UI_HTML = """<!doctype html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pagi — your briefing agent on a Sprite</title>
<style>
body{font-family:system-ui,sans-serif;max-width:720px;margin:2em auto;padding:0 1em;color:#1a1a1a}
h1{font-size:1.6em} small{color:#666}
form{display:flex;gap:.5em;flex-wrap:wrap;margin:1em 0}
input[type=text]{flex:1;min-width:220px;padding:.6em;font-size:1em}
select,button{padding:.6em 1em;font-size:1em}
button{background:#7c3aed;color:#fff;border:0;border-radius:6px;cursor:pointer}
pre{white-space:pre-wrap;background:#f6f6f6;padding:1em;border-radius:8px}
.card{border:1px solid #ddd;border-radius:8px;padding:1em;margin:1em 0}
.muted{color:#666;font-size:.9em}
a{color:#7c3aed}
</style></head><body>
<h1>🌅 Pagi <small>— briefing agent yang tinggal di Fly.io Sprite</small></h1>
<p>__BLURB__</p>
<form id="f">
<input type="text" id="topic" placeholder="cth: berita AI hari ini / kabar timnas Indonesia" maxlength="200" required>
<select id="lang"><option value="id">Bahasa Indonesia</option><option value="en">English</option></select>
<button type="submit">Buatkan briefing</button>
</form>
<div id="status" class="muted"></div>
<div id="result"></div>
<h2>Briefing tersimpan</h2>
<div id="list"><p class="muted">Memuat…</p></div>
<script>
async function load(){
  const r = await fetch('/api/briefings'); const items = await r.json();
  const el = document.getElementById('list');
  if(!items.length){ el.innerHTML = '<p class="muted">Belum ada briefing. Buat yang pertama di atas.</p>'; return; }
  el.innerHTML = items.map(b =>
    `<div class="card"><b>${esc(b.topic)}</b> <span class="muted">${esc(b.created_at.slice(0,19).replace('T',' '))} UTC · ${esc(b.lang)}</span>`+
    `<pre>${esc(b.briefing)}</pre>`+
    `<div class="muted">Sumber: ` + b.sources.map(s=>`<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>`).join(' · ') + `</div></div>`).join('');
}
function esc(s){ return String(s??'').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
document.getElementById('f').addEventListener('submit', async e => {
  e.preventDefault();
  const topic = document.getElementById('topic').value.trim();
  const lang = document.getElementById('lang').value;
  const st = document.getElementById('status'); const res = document.getElementById('result');
  st.textContent = '🔍 Riset web live + merangkum… (biasanya 10–30 detik)';
  res.innerHTML = '';
  try {
    const r = await fetch('/api/brief', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({topic, lang})});
    const b = await r.json();
    if(!r.ok) throw new Error(b.error || ('HTTP '+r.status));
    st.textContent = '✅ Selesai — tersimpan di disk Sprite.';
    res.innerHTML = `<div class="card"><b>${esc(b.topic)}</b><pre>${esc(b.briefing)}</pre></div>`;
    load();
  } catch(err){ st.textContent = '❌ ' + err.message; }
});
load();
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False))

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 10240:
            raise ValueError("bad body size")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/":
            blurb = UI_BLURB.get(SEARCH_PROVIDER, UI_BLURB["tavily"])
            self._send(200, UI_HTML.replace("__BLURB__", blurb),
                       "text/html; charset=utf-8")
        elif path == "/health":
            self._json(200, {"ok": True, "agent": "pagi", "model": MODEL_NAME,
                             "search_provider": SEARCH_PROVIDER,
                             "briefings": len(load_briefings())})
        elif path == "/api/status":
            self._json(200, {"search_provider": SEARCH_PROVIDER,
                             "tavily_configured": bool(TAVILY_GATEWAY_URL),
                             "github_configured": bool(GITHUB_GATEWAY_URL),
                             "model_configured": bool(MODEL_GATEWAY_URL),
                             "model": MODEL_NAME})
        elif path == "/api/briefings":
            self._json(200, load_briefings())
        elif path.startswith("/api/briefings/"):
            bid = path.rsplit("/", 1)[-1]
            for b in load_briefings():
                if b["id"] == bid:
                    self._json(200, b)
                    return
            self._json(404, {"error": "briefing not found"})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/api/brief":
            self._json(404, {"error": "not found"})
            return
        try:
            payload = self._read_json()
        except (ValueError, json.JSONDecodeError):
            self._json(400, {"error": "invalid JSON body"})
            return
        topic = (payload.get("topic") or "").strip()
        lang = payload.get("lang") or "id"
        if lang not in SYSTEM_PROMPTS:
            lang = "id"
        if not (3 <= len(topic) <= MAX_TOPIC_LEN):
            self._json(400, {"error": "topic must be 3-200 characters"})
            return
        try:
            record = make_briefing(topic, lang)
        except RuntimeError as e:
            log(f"briefing failed topic={topic!r}: {e}")
            self._json(502, {"error": str(e)})
            return
        except Exception as e:  # never leak a stack trace to the client
            log(f"briefing unexpected error: {type(e).__name__}: {e}")
            self._json(500, {"error": "internal error while making the briefing"})
            return
        self._json(200, record)

    def log_message(self, fmt, *args):  # keep stdout for service logs only
        pass


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log(f"Pagi listening on :{PORT} search={SEARCH_PROVIDER} model={MODEL_NAME} "
        f"tavily={'yes' if TAVILY_GATEWAY_URL else 'no'} "
        f"github={'yes' if GITHUB_GATEWAY_URL else 'no'} "
        f"model_gw={'yes' if MODEL_GATEWAY_URL else 'no'}")
    server.serve_forever()


if __name__ == "__main__":
    main()
