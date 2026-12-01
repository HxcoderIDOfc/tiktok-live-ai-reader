# TikTok LIVE AI Reader (Koyeb Ready)

Sistem otomatis untuk menangkap komentar TikTok LIVE, menjawab pertanyaan penonton menggunakan AI (`free/openrouter` dengan fallback `ciora-ai-free`), dan membacakannya dengan suara **Edge-TTS** ke **OBS / TikTok LIVE Studio Browser Source**.

## Fitur
- **Mode AI Jawab Pertanyaan:** Otomatis mendeteksi pertanyaan penonton (tanda `?`, kata tanya seperti *apa/kenapa/gimana*, atau awalan `!tanya` / `!ai`), menjawab singkat dengan AI, lalu membacakannya lewat TTS.
- **2 Jalur Koneksi TikTok:**
  1. **Langsung dari Dashboard:** Masukkan username TikTok dan klik **Connect** (`TikTokLive`).
  2. **Webhook TikFinity:** Endpoint `POST /webhook/tikfinity` jika ingin memakai TikFinity sebagai penangkap komentar.
- **OBS Overlay (`/overlay`):** Tampilan transparan dengan antrian audio otomatis + WebSocket heartbeat agar Koyeb Free Tier tidak sleep saat live.
- **Simulasi Tes:** Bisa tes pertanyaan langsung dari Dashboard tanpa harus sedang live.

## Cara Deploy ke Koyeb
1. Upload folder ini ke repository **GitHub** kamu (jangan upload file `.env`).
2. Buka **Koyeb** → **Create Web Service** → pilih repository GitHub tersebut.
3. Pada **Builder**, pilih **Dockerfile**.
4. Pada **Environment Variables**, tambahkan:
   - `AI_BASE_URL` = `https://ciora.id/v1`
   - `AI_API_KEY` = `isi_api_key_ciora_kamu`
   - `AI_MODEL` = `free/openrouter`
   - `AI_FALLBACK_MODEL` = `ciora-ai-free`
   - `EULER_API_KEY` = *(opsional, sangat disarankan jika koneksi langsung TikTok dari cloud kena limit; daftar gratis di eulerstream.com)*
5. Pastikan **Health check** mengarah ke `/health` pada port `8000`, lalu klik **Deploy**.

## Cara Pakai Saat Live
1. Buka URL aplikasi Koyeb kamu (`https://nama-app.koyeb.app`) untuk membuka **Dashboard**.
2. Salin URL Overlay (`https://nama-app.koyeb.app/overlay`) dan tambahkan di **OBS Studio / TikTok LIVE Studio** sebagai **Browser Source** (ukuran `520 x 240`).
3. Masukkan username TikTok kamu di Dashboard lalu klik **Connect** (atau tes dulu lewat bagian **Tes Simulasi Pertanyaan**).
