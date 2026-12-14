# MediaJosJis — Modular Automation Platform (MVP 1: YouTube Auto-Clip & Shorts Auto-Upload)

Platform automation lintas-platform (**Windows lokal & Linux VPS**) dengan **Web Dashboard** modern dan **Headless CLI / Worker**.

## Fitur MVP 1 (`youtube_clipper`)
- **YouTube Ingest (`yt-dlp`)**: Unduh video + transkrip ber-timestamp (`json3` dengan *word-level timing* / VTT) + data *Most Replayed Heatmap*.
- **AI Highlight Selector (Local 9Router)**: Terhubung ke proxy lokal **9router** (`http://localhost:20128/v1`), mengambil daftar model & combo dinamis dari `/v1/models`, memilih momen viral terbaik, membuat judul, deskripsi, dan hashtag Shorts — dengan *fallback* otomatis ke Heatmap jika 9router sedang offline.
- **9:16 Vertical Renderer (`FFmpeg`)**: Mode `center_crop` atau `blur_bg` (`1080x1920`, H.264/AAC), *burned-in subtitle* bergaya Shorts (`.ass`), dan **Watermark** (Logo PNG transparan atau Teks `@channel` dengan 6 posisi *Shorts-safe*, opasitas, dan ukuran).
- **Semi-Auto & Autopilot Upload (YouTube Data API v3)**: Review klip di browser, edit metadata/timestamp/crop/watermark, re-render 1 klik, lalu upload — atau aktifkan mode **Autopilot** (+ opsi **Dry-Run** aman tanpa kuota).
- **Dual Mode**: Web Dashboard (React + Vite + Bun + FastAPI) & **Headless CLI** untuk batch, cron, Task Scheduler, dan Linux VPS.

---

## Prasyarat

- **Python 3.12+** & **[uv](https://docs.astral.sh/uv/)**
- **Bun** (untuk build/dev frontend Web UI)
- **FFmpeg** dengan `libass` (`winget install -e --id Gyan.FFmpeg` di Windows, atau `sudo apt install ffmpeg fonts-dejavu-core` di Ubuntu/Debian)
- **9router** lokal berjalan di `http://localhost:20128/v1` (opsional, bisa dikonfigurasi di `.env` atau halaman Settings)

---

## Menjalankan Secara Lokal (Windows / Linux)

1. Salin `.env.example` menjadi `.env` (opsional, nilai default sudah siap pakai):
   ```powershell
   Copy-Item .env.example .env
   ```

2. Instal dependensi backend & frontend:
   ```powershell
   cd backend; uv sync --extra dev
   cd ../frontend; bun install
   ```

3. Cek kesiapan sistem:
   ```powershell
   cd backend; uv run mediajosjis doctor
   ```

4. Jalankan **Web Dashboard** (Dev Mode):
   - Windows: `.\scripts\dev.ps1`
   - Linux/macOS: `./scripts/dev.sh`
   - Akses Web UI di `http://127.0.0.1:5173` (API di `http://127.0.0.1:8000`).

---

## Mode Headless CLI (Tanpa UI / Batch / Scheduler)

```powershell
# Cek sistem & daftar model di 9router lokal
.\scripts\headless.ps1 doctor
.\scripts\headless.ps1 models

# Generate 3 klip vertikal 9:16 + subtitle + watermark teks (semi-auto lokal)
.\scripts\headless.ps1 clip "https://www.youtube.com/watch?v=VIDEO_ID" `
  --clips 3 --crop blur_bg --watermark-text "@mediajosjis" --watermark-pos top_right

# Autopilot + Dry-Run (simulasi upload tanpa menghabiskan kuota YouTube API)
.\scripts\headless.ps1 clip "https://www.youtube.com/watch?v=VIDEO_ID" `
  --clips 2 --autopilot --dry-run --json

# Batch headless dari file daftar URL (1 URL per baris)
.\scripts\headless.ps1 batch urls.txt --autopilot --privacy private

# Upload 1 klip hasil render sebelumnya
.\scripts\headless.ps1 upload <CLIP_ID> --privacy private

# Jalankan API + background worker saja tanpa frontend dev server
.\scripts\headless.ps1 server --headless --host 0.0.0.0 --port 8000
```

Di Linux VPS gunakan `./scripts/headless.sh` dengan argumen yang sama.

---

## Setup YouTube Data API v3 (Auto-Upload Shorts)

1. Buka [Google Cloud Console](https://console.cloud.google.com/) -> buat Project baru -> aktifkan **YouTube Data API v3**.
2. Di **APIs & Services -> OAuth consent screen**: pilih External, tambahkan akun Google Anda sebagai **Test User**, tambahkan scope `youtube.upload` dan `youtube.readonly`.
3. Di **Credentials -> Create Credentials -> OAuth client ID**:
   - Untuk Web UI: pilih **Web application**, tambahkan Authorized redirect URI `http://127.0.0.1:8000/api/auth/youtube/callback` (atau domain VPS Anda).
   - Unduh file JSON lalu unggah lewat halaman **Settings -> YouTube Channel** (atau simpan sebagai `data/client_secrets.json`).
4. Login OAuth:
   - **Web UI**: klik tombol **Connect YouTube** di halaman Settings.
   - **PC Lokal Headless**: `uv run mediajosjis auth youtube`
   - **Linux VPS Tanpa Browser**: `uv run mediajosjis auth youtube --no-browser` (buka URL yang dicetak di browser PC Anda lalu paste URL redirect / authorization code kembali), atau unggah `youtube_token.json` dari PC lokal lewat Settings UI.

> **Catatan YouTube API**: OAuth app yang masih dalam status *Testing* akan otomatis menyetel hasil upload menjadi **`private`** hingga diverifikasi Google. Kuota gratis default adalah 10.000 unit/hari (~6 upload/hari, 1.600 unit per upload).

---

## Deploy di Linux VPS (Docker Compose)

```bash
cp .env.example .env
# Edit .env: set VPS_BASIC_AUTH=admin:passwordkuat jika dashboard dibuka ke publik
docker compose up -d --build
```

Untuk menjalankan CLI headless di dalam container VPS:
```bash
docker compose exec mediajosjis uv run --no-sync mediajosjis doctor
docker compose exec mediajosjis uv run --no-sync mediajosjis clip "https://youtu.be/..." --autopilot --privacy private
```
