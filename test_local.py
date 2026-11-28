#!/usr/bin/env python3
"""Local end-to-end test for Pagi using stub gateway servers.

Starts fake Tavily / GitHub / model gateways on localhost, then the real
agent.py pointed at them, and exercises every endpoint — first in Tavily
mode, then in Repo Radar mode (SEARCH_PROVIDER=github). No real API keys,
no real Groq tokens. Run: python3 test_local.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STUB_PORT = 18711
AGENT_PORT = 18080

FAKE_RESULTS = {
    "results": [
        {"title": "AI News Today", "url": "https://example.com/ai-news",
         "content": "Researchers announced a new open model with strong reasoning scores.",
         "score": 0.95},
        {"title": "Tech Daily", "url": "https://example.com/tech-daily",
         "content": "A major cloud provider cut inference prices for small models.",
         "score": 0.88},
    ]
}

FAKE_REPOS = {
    "total_count": 2,
    "items": [
        {"full_name": "acme/agent-kit", "html_url": "https://github.com/acme/agent-kit",
         "description": "A toolkit for building small agents.",
         "stargazers_count": 1234, "language": "Python",
         "updated_at": "2026-11-28T00:00:00Z"},
        {"full_name": "acme/prompt-lab", "html_url": "https://github.com/acme/prompt-lab",
         "description": "Experiment tracker for prompts.",
         "stargazers_count": 567, "language": "TypeScript",
         "updated_at": "2026-11-27T00:00:00Z"},
    ],
}


class Stub(BaseHTTPRequestHandler):
    def _send(self, obj, status=200):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/github/search/repositories"):
            assert "q=" in self.path, "github search must carry q"
            self._send(FAKE_REPOS)
        else:
            self._send({"error": "unknown stub path"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/tavily/search":
            assert "query" in body, "tavily body must carry query"
            self._send(FAKE_RESULTS)
        elif self.path == "/model/chat/completions":
            assert body.get("model"), "model body must carry model"
            assert len(body.get("messages", [])) == 2, "expect system+user"
            self._send({"choices": [{"message": {"content":
                "• Poin satu dari hasil pencarian.\n• Poin dua dari hasil pencarian.\n\nSumber:\n- AI News Today — https://example.com/ai-news"}}]})
        else:
            self._send({"error": "unknown stub path"}, 404)

    def log_message(self, *a):
        pass


def http(method, url, payload=None):
    req = urllib.request.Request(url, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read() or b"null"
            try:
                return r.status, json.loads(raw)
            except json.JSONDecodeError:
                return r.status, raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def main():
    stub = ThreadingHTTPServer(("127.0.0.1", STUB_PORT), Stub)
    import threading
    threading.Thread(target=stub.serve_forever, daemon=True).start()

    tmp = tempfile.mkdtemp(prefix="pagi-test-")
    env = dict(os.environ,
               PORT=str(AGENT_PORT), DATA_DIR=tmp,
               TAVILY_GATEWAY_URL=f"http://127.0.0.1:{STUB_PORT}/tavily",
               MODEL_GATEWAY_URL=f"http://127.0.0.1:{STUB_PORT}/model",
               MODEL_NAME="openai/gpt-oss-20b")
    here = os.path.dirname(os.path.abspath(__file__))
    agent = subprocess.Popen([sys.executable, os.path.join(here, "agent.py")],
                             env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{AGENT_PORT}"
    checks = []
    try:
        for _ in range(30):
            try:
                s, _ = http("GET", base + "/health")
                if s == 200:
                    break
            except Exception:
                time.sleep(0.3)
        else:
            print("FAIL: agent did not start")
            print(agent.stdout.read())
            return 1

        def check(name, cond, extra=""):
            checks.append((name, bool(cond)))
            print(("PASS " if cond else "FAIL ") + name + (f" — {extra}" if extra else ""))

        s, h = http("GET", base + "/health")
        check("health 200 + ok", s == 200 and h.get("ok") is True, str(h))
        s, st = http("GET", base + "/api/status")
        check("status shows both connectors", s == 200 and st.get("tavily_configured") and st.get("model_configured"), str(st))
        s, b = http("POST", base + "/api/brief", {"topic": "berita AI hari ini", "lang": "id"})
        check("POST /api/brief 200", s == 200, str(b)[:200])
        check("briefing has sources", s == 200 and len(b.get("sources", [])) == 2)
        check("briefing text present", s == 200 and "Poin satu" in b.get("briefing", ""))
        bid = b.get("id", "")
        s, lst = http("GET", base + "/api/briefings")
        check("list contains briefing", s == 200 and len(lst) == 1 and lst[0]["id"] == bid)
        s, one = http("GET", base + f"/api/briefings/{bid}")
        check("get one briefing", s == 200 and one["id"] == bid)
        s, err = http("GET", base + "/api/briefings/nope")
        check("unknown id -> 404", s == 404)
        s, err = http("POST", base + "/api/brief", {"topic": "ab", "lang": "id"})
        check("short topic -> 400", s == 400, str(err))
        s, err = http("POST", base + "/api/brief", {"topic": "x" * 201, "lang": "id"})
        check("long topic -> 400", s == 400)
        store = os.path.join(tmp, "briefings.jsonl")
        check("briefing persisted to disk", os.path.exists(store) and "berita AI" in open(store).read())
        s, html_page = http("GET", base + "/")
        check("UI serves HTML", s == 200)
    finally:
        agent.terminate()

    # Phase 2: Repo Radar mode (SEARCH_PROVIDER=github)
    tmp2 = tempfile.mkdtemp(prefix="pagi-test-gh-")
    env2 = dict(os.environ,
                PORT=str(AGENT_PORT), DATA_DIR=tmp2,
                SEARCH_PROVIDER="github",
                GITHUB_GATEWAY_URL=f"http://127.0.0.1:{STUB_PORT}/github",
                MODEL_GATEWAY_URL=f"http://127.0.0.1:{STUB_PORT}/model",
                MODEL_NAME="openai/gpt-oss-20b:free")
    agent2 = subprocess.Popen([sys.executable, os.path.join(here, "agent.py")],
                              env=env2, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(30):
            try:
                s, _ = http("GET", base + "/health")
                if s == 200:
                    break
            except Exception:
                time.sleep(0.3)
        else:
            print("FAIL: github-mode agent did not start")
            print(agent2.stdout.read())
            return 1

        def check2(name, cond, extra=""):
            checks.append((name, bool(cond)))
            print(("PASS " if cond else "FAIL ") + name + (f" — {extra}" if extra else ""))

        s, st = http("GET", base + "/api/status")
        check2("github status shows provider", s == 200 and st.get("search_provider") == "github" and st.get("github_configured") and st.get("model_configured"), str(st))
        s, b = http("POST", base + "/api/brief", {"topic": "AI agents", "lang": "en"})
        check2("github POST /api/brief 200", s == 200, str(b)[:200])
        check2("github sources are repos", s == 200 and len(b.get("sources", [])) == 2 and b["sources"][0]["title"] == "acme/agent-kit")
        check2("github briefing text present", s == 200 and "Poin satu" in b.get("briefing", ""))
        store2 = os.path.join(tmp2, "briefings.jsonl")
        check2("github briefing persisted", os.path.exists(store2) and "AI agents" in open(store2).read())
        s, html_page = http("GET", base + "/")
        check2("github UI mentions repo", s == 200 and "repo GitHub" in html_page)
    finally:
        agent2.terminate()
        stub.shutdown()

    failed = [n for n, ok in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
