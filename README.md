# Capri Render (prototipe)

App lokal buat render video di laptop Arch Linux Reza: seret zip paket render,
klik **Render Semua**, selesai. Tanpa terminal, tanpa AI, tanpa Antigravity.
App ini tidak meng-upload apa pun.

Urutan yang dijalankan app selalu sama:
**Ekstrak → Setup → Render → Mux → Verifikasi**

## Install di Arch (sekali saja)

```bash
sudo pacman -S --needed python python-pyside6 ffmpeg unzip
```

Lalu ekstrak zip app ini, mis. ke `~/capri-render/`, dan jalankan:

```bash
cd ~/capri-render
python3 capri_render.py
```

## Cara pakai

1. Seret zip paket render dari Capri ke jendela app (atau klik **Pilih Zip**).
2. App membaca `manifest.json` di dalam zip dan menampilkan judul, folder,
   skill, spec, audio, dan nama file final. Periksa sebentar.
3. Klik **Render Semua**. Log proses tampil di app; tahap yang jalan ditandai.
4. Selesai: klik **Buka Folder** untuk melihat video final di `~/Videos/<folder>/`,
   atau **Salin Caption** untuk menyalin caption siap tempel.
5. Upload tetap manual setelah konfirmasi slot ke Capri — app tidak upload.

Catatan paket revisi: beberapa zip revisi tidak menyertakan folder skill
(skill sudah ada di laptop dari paket sebelumnya). App tidak menghapus folder
skill yang sudah ada. Kalau folder skill tidak ditemukan, app berhenti dengan
pesan jelas: ekstrak dulu zip paket versi sebelumnya, lalu jalankan zip revisi.

Zip lama tanpa `manifest.json`: app mendeteksi terbatas dari struktur zip
(folder teratas, spec `.kurz.json`/`.roblox.json`, satu audio `.mp3` di
`project/`) lalu **meminta konfirmasi dulu**. App tidak jalan diam-diam dan
tidak menebak nama file di luar yang terbaca dari spec.

## Shortcut menu aplikasi (.desktop)

```bash
bash install.sh
```

Skrip itu menyalin app ke `~/.local/share/capri-render/` dan memasang
`capri-render.desktop` ke `~/.local/share/applications/`, jadi "Capri Render"
muncul di menu aplikasi. Tidak butuh sudo, tidak mengubah file sistem.

## Format manifest.json (untuk paket render berikutnya)

Taruh di dalam zip sebagai `<folder>/manifest.json`:

```json
{
  "manifest_version": 1,
  "title": "Kenapa Langit Biru, Padahal Udara Tidak Berwarna? ☀️",
  "caption": "Langit biru dan senja merah ternyata fenomena yang sama 👀 #ilmubasic #sains #faktaunik #kenapabisagitu #shorts",
  "folder": "kenapa_langit_biru",
  "skill": "kurzgesagt",
  "spec": "langit.kurz.json",
  "render_output": "kenapa-langit-biru-kurz.mp4",
  "audio": "project/cahaya-sfx.mp3",
  "final_output": "kenapa-langit-biru.mp4",
  "videos_dir": "~/Videos"
}
```

| Field | Arti |
|---|---|
| `title` | Judul video (ditampilkan di app) |
| `caption` | Caption siap salin |
| `folder` | Folder paket di `~/Videos/<folder>/` |
| `skill` | Nama skill, mis. `kurzgesagt` atau `roblox` |
| `spec` | File spec di `project/`, mis. `langit.kurz.json` |
| `render_output` | Nama mp4 hasil render di `project/` |
| `audio` | Audio final, relatif terhadap folder paket |
| `final_output` | Nama mp4 final setelah mux, di folder paket |
| `videos_dir` | Opsional, default `~/Videos` |

Aturan paket tetap: paket render hanya dibuat setelah suara + JSON timing
final dari Reza, supaya tidak render dua kali.

### Engine Clara

Manifest dengan `"engine": "clara"` dan `"project_name"` memakai
Clara-Vale-Studio/roblox-animation: app setup studio bila belum ada,
menyalin project, render preview storyboard, render final dengan
`produce.py`, lalu menyalin final ke folder paket. Audio/SFX sudah jadi
dari Clara, jadi tidak ada mux terpisah. Paket lama tanpa `engine`
tetap memakai alur skill `/roblox`/`kurzgesagt`.
Preview Clara memakai `--gl=swangle --concurrency=1` (software renderer) agar WebGL tetap jalan di Chrome Headless Shell yang GPU-nya mati. Saat Setup, app juga mempatch `~/roblox-animation-studio/scripts/export.sh` dari `--gl=angle --concurrency=3` ke `--gl=swangle --concurrency=1` sebelum `produce.py`, supaya render final tidak gagal WebGL. Patch ini idempoten.

## Keamanan

- App hanya menjalankan langkah tetap dengan argumen terstruktur, bukan
  perintah shell bebas dari manifest.
- Ekstrak zip menolak path keluar folder tujuan (zip-slip) dan symlink.
- Nama folder/skill/spec/file divalidasi; semua path tetap di dalam `~/Videos`.
- Command yang akan dijalankan ditampilkan di log sebelum jalan.

## Uji tanpa GUI

```bash
python3 capri_render.py --dry-run ~/Downloads/paket.zip   # rencana command saja
python3 capri_render.py --detect ~/Downloads/paket.zip    # isi manifest/deteksi
python3 tests/test_capri_render.py                        # unit test logika
```
