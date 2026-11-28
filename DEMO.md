# Pagi — DEMO script + Reddit post draft

## Demo video (60–90 detik, direkam dari browser/terminal)

1. **Buka URL Sprite** `https://pagi-jajan-bae.sprites.app/` — tampil UI Pagi.
2. **Ketik topik** `AI agents` → klik "Buatkan briefing".
   Tunggu ~10–30 detik → digest repo muncul (nama repo + ★ + bahasa + alasan
   menarik) + daftar sumber (link GitHub).
3. **Tunjukkan persistence (ini poin Sprite-nya):**
   ```bash
   sprite exec -s pagi -- ls -la /app/data/ && cat /app/data/briefings.jsonl | head -c 600
   sprite checkpoint -s pagi        # snapshot ~1 detik
   ```
   Lalu refresh UI → briefing masih ada (selamat dari sleep/wake).
4. **Tunjukkan service + biaya:**
   ```bash
   sprite info -s pagi              # URL + status
   sprite api /v1/usage/pagi        # pemakaian — harus <$0.10
   ```
5. **Tutup:** "Pagi — personal briefing agent yang tinggal di Sprite.
   Dua connector, nol kredensial di dalam Sprite."

## Reddit post (r/flyio — cek live sebelum posting; fallback r/selfhosted)

Judul:
> I built Pagi — a personal briefing agent that lives on a Fly.io Sprite ☀️ (Hacksgiving 2026)

Isi:
> Pagi ("morning" in Indonesian) is my Hacksgiving entry: a personal agent
> that lives on a Sprite. Give it a topic, it finds the hottest GitHub repos
> about it through the GitHub connector, writes a short digest with
> OpenRouter (gpt-oss-20b:free) through the managed connector, and saves
> every briefing to the Sprite's persistent disk — so briefings survive
> sleep, wake, and checkpoints.
>
> The agent holds zero credentials: it only knows gateway URLs, the Sprites
> gateway attaches the keys. Code is stdlib-only Python, one file.
>
> 🔗 Live demo: https://pagi-jajan-bae.sprites.app/
> 🔗 Code: https://github.com/jajanb923-netizen/pagi-briefing-agent
> @flydotio — built for Hacksgiving 2026! 🥧
>
> (Video demo: <link bila ada>)

Catatan:
- Tag @flydotio ditulis literal di body (Reddit tidak punya @-mention
  seperti X; form submit meminta "the one where you tagged @flydotio").
- Akun: u/dailydriftgame (akun X user suspended — JANGAN pakai X).
- Posting dari browser parent bila sudah login Reddit; kalau belum,
  user posting dari HP dengan draft ini.

## Checklist submit (Google Form)
- [ ] Nama: Hendrik
- [ ] Email: jajanb923@gmail.com (+ email akun Fly.io sama)
- [ ] Nama agen: Pagi
- [ ] Deskripsi: 1–2 kalimat (dari README)
- [ ] Connector: GitHub (OAuth) + OpenRouter managed (`openai/gpt-oss-20b:free`)
- [ ] Link kode: https://github.com/jajanb923-netizen/pagi-briefing-agent
- [ ] Link demo: https://pagi-jajan-bae.sprites.app/
- [ ] Link post Reddit: <URL post setelah terbit>
- Deadline: 29 Nov 23:59 PST = 30 Nov 15:59 WIB (target 29 Nov malam WIB)
