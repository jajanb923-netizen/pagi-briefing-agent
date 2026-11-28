# Pagi — Hacksgiving 2026 (Fly.io) — DESIGN

## Ringkasan
**Pagi** adalah personal agent yang tinggal di Fly.io Sprite. Kamu minta topik,
dia riset web live, lalu menulis briefing singkat berkutipan — dan semua briefing
tersimpan di disk Sprite yang persisten, bisa dibuka lagi kapan pun lewat URL
Sprite-nya sendiri. Nama "Pagi" = "morning" (Bahasa Indonesia): agen yang
menyiapkan briefing pagimu sebelum kamu bangun.

- Halaman lomba: https://fly.io/hacksgiving/
- Submit: Google Form https://docs.google.com/forms/d/e/1FAIpQLSfZ_xearoDOSRXI3VjAbM4BJlObUdxSFO0SDwyZ8G6M2lapRQ/viewform
- Deadline: Minggu 29 Nov 2026 23:59 PST = **Senin 30 Nov 2026 15:59 WIB**
  (target internal: submit Minggu 29 Nov malam WIB)
- Hadiah: Grand $2.500 / 2nd $1.500 / Weird Uncle $1.000. Pemenang 1 Des via email.
- Akun Fly.io: jajanb923@gmail.com, org dashboard "jajan-bae" (Personal),
  Free plan $0/mo, banner "$1 starter credit — No card needed". TANPA kartu.

## Kenapa desain ini (target MENANG, bukan asal jadi)
1. **Personal agent betulan, bukan demo kosong.** Riset web live → briefing
   berkutipan → memori persisten. Juri bisa coba langsung di URL Sprite.
2. **Dua connector nyata, nol kredensial di dalam Sprite.**
   - **Tavily** (community connector): search web live (`POST /search`).
   - **Groq via Custom API connector**: model `openai/gpt-oss-20b`
     (OpenAI-compatible `/chat/completions`) — kunci Groq tidak pernah
     masuk ke Sprite/repo; gateway yang memasangkannya.
   - Fallback model (tanpa ubah kode): OpenRouter managed connector,
     karena client model generik (base URL + model name via env).
3. **Fitur Sprite yang didemokan, bukan sekadar disebut:** URL publik sendiri
   (port 8080), disk persisten (briefing selamat dari sleep/wake + checkpoint),
   service yang bangun otomatis saat Sprite bangun, idle = tidak ditagih.
4. **Bahasa Indonesia dulu** (ini agen pribadi Hendrik), dengan opsi English —
   pembeda yang jujur, bukan gimmick.

## Arsitektur
- Satu file Python stdlib-only: `agent.py` (tanpa dependensi — jalan di base
  image Sprite apa pun; `python3` sudah ada di Ubuntu base).
- HTTP server di port 8080 (diwajibkan proxy Sprite), dijalankan sebagai
  **Sprite service** `pagi` (auto-start saat Sprite bangun; bukan sesi exec —
  sesi exec yang menulis stdout terus-menerus membuat Sprite tidak pernah idle
  dan membakar kredit).
- Store: `data/briefings.jsonl` (satu baris JSON per briefing) di disk Sprite.
- Endpoint:
  - `GET /` — web UI (form topik + daftar briefing + toggle ID/EN).
  - `POST /api/brief` — body `{topic, lang}` → riset + ringkas → simpan → JSON.
  - `GET /api/briefings` — daftar briefing (terbaru dulu).
  - `GET /api/briefings/<id>` — satu briefing.
  - `GET /health` — `{"ok": true, ...}`.
- Env (diset di definisi service, BUKAN di repo):
  - `TAVILY_GATEWAY_URL` — mis. `https://api.sprites.dev/v1/gateway/tavily/<conn-id>`
  - `MODEL_GATEWAY_URL` — mis. `https://api.sprites.dev/v1/gateway/custom/<conn-id>`
  - `MODEL_NAME` — `openai/gpt-oss-20b`
  - `PORT=8080`, `DATA_DIR=/app/data`

## Alur briefing
1. Terima topik (maks 200 karakter) + lang (`id` default / `en`).
2. Tavily `POST {TAVILY_GATEWAY_URL}/search` body:
   `{query, search_depth: "basic", max_results: 5, topic: "news",
   time_range: "day", include_answer: false}` → 1 kredit/search
   (free plan Tavily: 1.000 kredit/bulan, tanpa kartu).
3. Konteks dipotong: maks 5 hasil × ~1.200 karakter → ~2.000 token.
4. Groq `POST {MODEL_GATEWAY_URL}/chat/completions` body:
   `{model, messages: [system, user], temperature: 0.3, max_tokens: 1024}`.
   System prompt: tulis briefing ≤ 250 kata, 3–5 poin + "Sumber:" dengan
   judul + URL; jangan mengarang fakta di luar hasil search; kalau hasil
   search kosong, katakan terus terang.
5. Simpan `{id, topic, lang, created_at, sources, briefing}` ke JSONL,
   kembalikan JSON + tampilkan di UI.

## Anggaran
- Fly.io: $1 starter credit (7 hari). Sprite idle = $0; demo beberapa jam
  aktif ≈ < $0.10 (CPU $0.0385/CPU-hour, RAM $0.021875/GB-hour).
  Service berhenti otomatis saat idle; matikan service + hancurkan Sprite
  setelah demo/submit bila perlu.
- Groq: free tier, model gpt-oss-20b. Satu briefing ≈ 2.000 in + ≤1.024 out.
  Tes lokal dibatasi: total ≤ 3.000 token (kuota harian shared 200 rb sudah
  terpakai ~111,5 rb oleh run Kaggle PLE 28 Nov 07:06–07:42 WIB).
- Tavily: free 1.000 kredit/bulan; demo pakai < 20 kredit.

## Yang masih butuh parent/browser (BLOKIR deploy)
- **B1 — Sprites API token:** buat di dashboard Fly.io, lalu berikan ke agen
  via Secure Vault (JANGAN via chat). Format token:
  `org-slug/org-id/token-id/token-value`. Lalu `sprite auth setup --token ...`.
- **B2 — Tavily key:** signup gratis di tavily.com (Google sign-in
  jajanb923@gmail.com, tanpa kartu) → copy API key → dashboard Fly.io →
  Connectors → Add connection → Tavily → paste key → grant akses ke Sprite
  `pagi` (name prefix `pagi-` atau allow).
- **B3 — Groq key:** console.groq.com → API Keys → Create (gratis) →
  dashboard Fly.io → Connectors → Add Custom API → nama `groq`,
  base `https://api.groq.com/openai/v1`, auth header `Bearer` → grant akses
  ke Sprite `pagi`.
- **B4 — Repo GitHub:** `create_repository` + `push_files` via connector
  GitHub (sudah connected). PERINGATAN: approval push-files di detached run
  pernah makan ~90 menit — mulai pagi ini.
- **B5 — Posting Reddit:** cek apakah browser parent login sebagai
  u/dailydriftgame; kalau tidak, user posting dari HP (draft disiapkan).
- **B6 — Submit Google Form:** parent isi dari browser setelah semua link ada
  (kode + demo + post Reddit).

## Fallback
- Kalau kunci Groq (B3) mentok: pakai **OpenRouter managed connector**
  (satu klik di dashboard, tanpa kunci; tagihan masuk ke Fly, model `:free`
  = $0; tetap dalam $1 credit). Kode tidak berubah (env saja).
- Kalau Tavily (B2) mentok: ganti riset ke **GitHub connector** (OAuth,
  akun sudah ada) + ubah agen jadi "Repo Radar" (digest repo). Ini rencana B,
  bukan rencana A.
- Kalau token Sprite (B1) belum ada sampai 29 Nov siang: submit tetap jalan
  dengan repo + demo video lokal (rekam UI lokal), tapi nilai "runs on Sprite"
  hilang — usahakan B1 hari ini.

## KEPUTUSAN 28 Nov ~13:30 WIB — Rencana B JADI JALUR UTAMA (Repo Radar)
Alasan: B2 (signup Tavily) dan B3 (buat key Groq) SAMA-SAMA mentok
Cloudflare Turnstile di cloud browser; keduanya butuh langkah HP user yang
hasilnya belum pasti, sementara waktu tersisa ~2 hari. Rencana B
menghapus kedua blokir itu sekaligus:
- Riset: **GitHub connector** (OAuth di dashboard Fly.io — user sudah login
  GitHub di cloud browser, tanpa Turnstile, tanpa key, tanpa akun baru).
  Gateway: `https://api.sprites.dev/v1/gateway/github/<conn-id>`,
  `GET /search/repositories?q=...&sort=stars` — terverifikasi di docs
  Fly.io (docs.fly.io/sprites/concepts/connectors, dibaca 28 Nov).
- Model: **OpenRouter managed connector** (1 klik di dashboard, tanpa key,
  model `:free` = $0; terverifikasi di docs yang sama).
- Implementasi: `SEARCH_PROVIDER=github` di agent.py (dispatch di
  `search_web()`; Tavily tetap ada sebagai varian). UI, prompt, dan
  `/api/status` menyesuaikan provider. Tes lokal: **18/18 PASS**
  (12 mode Tavily + 6 mode GitHub), 0 token Groq (stub model).
- Rencana A (Tavily + Groq) TETAP di repo sebagai varian (deploy.sh
  `SEARCH_PROVIDER=tavily`) — bukan dihapus, hanya bukan jalur deploy.
- Yang masih butuh parent/browser (semua di dashboard Fly.io, browser yang
  sudah login): (1) `sprite login` via URL OAuth CLI, (2) tambah GitHub
  connector (OAuth approve) + grant akses ke Sprite `pagi`, (3) aktifkan
  OpenRouter managed connector + grant akses ke Sprite `pagi`, (4) salin
  kedua gateway URL dari halaman detail connector.

## Timeline
- 28 Nov siang: kode + tes lokal + repo GitHub (push) + DESIGN/STATUS ini.
- 28 Nov sore/malam: deploy ke Sprite begitu B1–B3 selesai (parent).
- 29 Nov siang: demo live (briefing nyata) + posting Reddit + video (opsional).
- 29 Nov malam WIB: submit Google Form. Buffer ±18 jam sebelum deadline.
- 30 Nov: matikan service/Sprite bila tidak dipakai (hemat kredit).
