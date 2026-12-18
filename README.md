# IoT Pekan 14: Pengambilan Gambar Webcam Berkala & Unggah ke Google Drive (Python)

Program Python modular untuk mengambil gambar dari webcam secara berkala setiap **5 menit (300 detik)** dan mengunggahnya secara otomatis ke folder tujuan di **Google Drive** menggunakan **Google Drive API v3**.

## Struktur Proyek

```text
iot-webcam-gdrive-p14/
├── main.py                  # Entry point CLI, penjadwalan berkala & graceful shutdown
├── requirements.txt         # Daftar dependensi Python
├── .env.example             # Template konfigurasi environment (aman dibagikan)
├── .gitignore               # Mencegah file sensitif & hasil sementara ikut ter-commit
├── README.md                # Dokumentasi setup dan penggunaan
├── captures/                # Folder penyimpanan hasil tangkapan lokal
│   └── .gitkeep
└── src/
    ├── __init__.py
    ├── config.py            # Loader & validator konfigurasi dari .env / CLI
    ├── logger.py            # Pengaturan logging terminal & file log (tanpa emoji)
    ├── camera.py            # Modul pengambilan gambar webcam dengan OpenCV
    └── drive_uploader.py    # Modul OAuth 2.0 & unggah gambar ke Google Drive API
```

## Fitur Utama

- Pengambilan gambar otomatis setiap 300 detik (5 menit), dapat diubah lewat `.env` atau argumen `--interval` untuk uji coba cepat.
- Unggah otomatis ke folder tujuan di Google Drive menggunakan `GOOGLE_DRIVE_FOLDER_ID`.
- Penanganan error yang rapi untuk:
  - Webcam tidak terdeteksi, sedang dipakai aplikasi lain, atau gagal membaca frame.
  - File `credentials.json` hilang/rusak atau `token.json` tidak valid/kedaluwarsa.
  - Koneksi internet terputus (program tidak crash dan file lokal tetap dipertahankan).
- Logging terstruktur di terminal dan file `logs/app.log`.
- Keamanan kredensial melalui `.env.example` dan `.gitignore`.

---

## 1. Setup Google Cloud Console & Google Drive API

1. Buka [Google Cloud Console](https://console.cloud.google.com/) dan buat proyek baru (misalnya `iot-webcam-gdrive-p14`).
2. Aktifkan **Google Drive API**:
   - Buka menu **APIs & Services** -> **Library**.
   - Cari **Google Drive API**, lalu klik **Enable**.
3. Konfigurasi **OAuth consent screen** (Google Auth Platform):
   - Buka **APIs & Services** -> **OAuth consent screen** (atau **Google Auth Platform** -> **Overview**).
   - Pilih tipe **External** (jika menggunakan akun Gmail pribadi), isi nama aplikasi dan email dukungan.
   - Pada bagian **Test users** (Audience), tambahkan alamat email Google yang akan dipakai untuk login.
4. Buat **OAuth Client ID**:
   - Buka **APIs & Services** -> **Credentials** -> **Create Credentials** -> **OAuth client ID**.
   - Pilih **Application type**: **Desktop app**, beri nama bebas, lalu klik **Create**.
   - Unduh file JSON yang dihasilkan, ganti namanya menjadi `credentials.json`, dan letakkan di root folder proyek (`iot-webcam-gdrive-p14/credentials.json`).
5. Dapatkan **Folder ID** tujuan di Google Drive:
   - Buka Google Drive di browser, buat folder baru (misalnya `IoT_Webcam_P14`).
   - Buka folder tersebut dan lihat URL di address bar:
     `https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz`
   - Bagian setelah `/folders/` (`1AbCdEfGhIjKlMnOpQrStUvWxYz`) adalah `GOOGLE_DRIVE_FOLDER_ID`.

> **Catatan Keamanan:** Jangan pernah membagikan atau meng-commit file `.env`, `credentials.json`, dan `token.json` ke GitHub atau repositori publik.

---

## 2. Instalasi di Windows (PowerShell)

Pastikan Python 3.10+ sudah terpasang, lalu jalankan perintah berikut di folder proyek:

```powershell
# 1. Buat virtual environment
python -m venv .venv

# 2. Aktifkan virtual environment
.\.venv\Scripts\Activate.ps1

# 3. Install dependensi
pip install -r requirements.txt

# 4. Salin template konfigurasi
Copy-Item .env.example .env
```

Buka file `.env` dan isi `GOOGLE_DRIVE_FOLDER_ID` dengan ID folder Google Drive Anda.

---

## 3. Cara Menjalankan & Menguji Program

### A. Uji Coba Webcam Saja (Tanpa Upload Google Drive)
Cocok untuk memastikan webcam terbaca sebelum menghubungkan ke Google Drive:

```powershell
python main.py --once --no-upload
```

Hasil foto akan tersimpan di folder `captures/`. Jika laptop memiliki lebih dari satu kamera, coba `--camera-index 1`.

### B. Uji Coba 1 Kali Tangkap + Unggah ke Google Drive
Pada eksekusi pertama, browser akan otomatis terbuka untuk login akun Google dan memberikan izin akses Google Drive. Setelah berhasil, file `token.json` akan dibuat otomatis untuk pemakaian berikutnya.

```powershell
python main.py --once
```

### C. Uji Coba Berkala Singkat (Misalnya Setiap 10 Detik, Sebanyak 3 Kali)

```powershell
python main.py --interval 10 --max-captures 3
```

### D. Menjalankan Mode Normal (Berkala Setiap 5 Menit / 300 Detik)

```powershell
python main.py
```

Tekan `Ctrl+C` kapan saja untuk menghentikan program secara rapi.

### Opsi Argumen CLI Lainnya

| Argumen | Fungsi |
| :--- | :--- |
| `--interval <detik>` | Mengubah interval pengambilan gambar (default: `300`). |
| `--once` | Mengambil dan mengunggah 1 gambar lalu berhenti. |
| `--max-captures <n>` | Membatasi jumlah siklus pengambilan gambar. |
| `--camera-index <idx>` | Memilih indeks webcam (default: `0`). |
| `--no-upload` | Hanya menyimpan gambar lokal tanpa unggah ke Google Drive. |
| `--delete-local` | Menghapus file lokal otomatis setelah berhasil diunggah. |
| `--env-file <path>` | Menggunakan file `.env` di lokasi kustom. |

---

## 4. Penanganan Masalah Umum (Troubleshooting)

- **Webcam tidak terdeteksi**: Pastikan tidak ada aplikasi lain (Zoom, Teams, Camera) yang sedang memakai webcam, periksa Privacy Settings -> Camera di Windows, atau coba `--camera-index 1`.
- **Error `credentials.json` tidak ditemukan**: Pastikan file JSON dari Google Cloud Console sudah diletakkan di root proyek dengan nama persis `credentials.json`.
- **Error HTTP 404 saat unggah**: `GOOGLE_DRIVE_FOLDER_ID` salah atau akun Google yang dipakai login tidak memiliki akses ke folder tersebut.
- **Error autentikasi / token kedaluwarsa (HTTP 401 / RefreshError)**: Hapus file `token.json` lalu jalankan kembali `python main.py --once` untuk login ulang.
- **Koneksi internet terputus**: Program akan mencatat log error jaringan, menyimpan gambar tetap aman di folder `captures/`, dan melanjutkan jadwal pada siklus berikutnya.
