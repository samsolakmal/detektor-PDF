# Veritas Review

Aplikasi lokal untuk memeriksa pola teks pada satu dokumen PDF atau Word `.docx`. Aplikasi menampilkan skor indikasi, jumlah kata, jumlah halaman PDF, rincian indikator, dan riwayat pemeriksaan.

> Skor berasal dari aturan sederhana; bukan bukti bahwa seseorang menggunakan AI. Aplikasi belum memiliki login dan sebaiknya hanya digunakan di komputer sendiri.

## Menjalankan dengan Laragon + MySQL

### 1. Nyalakan MySQL dan siapkan database

1. Buka Laragon dan jalankan layanan MySQL.
2. Buat database `review_db` dengan encoding `utf8mb4` menggunakan HeidiSQL atau phpMyAdmin.

### 2. Atur koneksi

Pastikan `.env` tersedia di folder proyek. Jika belum ada, salin contoh:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Isi `DATABASE_URL` sesuai user, password, port, dan nama database MySQL Laragon. Contoh konfigurasi Laragon lokal dengan user `root` tanpa password:

```env
DATABASE_URL=mysql+pymysql://root:@127.0.0.1:3306/review_db?charset=utf8mb4
```

Jika password memiliki karakter khusus seperti `@`, `:` atau `/`, URL-encode password tersebut. Jangan kirim atau commit `.env`.

### 3. Chat dokumen offline

Chat dokumen mencari teks yang sudah tersimpan di MySQL lokal menggunakan FULLTEXT
dan menampilkan kutipan asli beserta sumbernya. Chatbot tidak memakai model AI,
API, atau koneksi internet. MySQL Laragon harus berjalan agar pencarian lokal berfungsi.

### 4. Pasang dependensi, buat tabel, dan jalankan

Di PowerShell pada folder proyek:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m alembic upgrade head
python web_app.py
```

Jika PowerShell menolak aktivasi environment, jalankan perintah dengan interpreter virtual environment secara langsung:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe web_app.py
```

Buka **http://127.0.0.1:5000** setelah aplikasi berjalan. Antarmukanya memakai HTML/CSS dan Flask, sedangkan database tetap MySQL lokal. Biarkan MySQL Laragon tetap berjalan saat memakai chatbot.

## Menggunakan aplikasi

1. Buka halaman **Analisis dokumen**.
2. Unggah satu PDF atau file Word `.docx`.
3. Jika ingin bertanya tentang isi dokumen, centang **Simpan teks dokumen untuk chatbot**. Tanpa centang, aplikasi hanya menyimpan ringkasan analisis seperti sebelumnya.
4. Klik **Analisis dokumen** untuk melihat skor dan indikator.
5. Buka halaman **Chat dokumen**, pilih semua dokumen atau satu dokumen, lalu ajukan pertanyaan.
6. Gunakan **Kelola dokumen chatbot** untuk menghapus teks dokumen yang telah disimpan. Ringkasan analisis tetap tersimpan.
7. Gunakan halaman **Riwayat** untuk hasil sebelumnya atau halaman **Database** untuk memeriksa record yang tersimpan.

Untuk melihat tabel secara langsung, buka database `review_db` di HeidiSQL atau phpMyAdmin, lalu lihat tabel `analysis_records`.

## Data dan batasan

MySQL selalu menyimpan ID, waktu, jenis dokumen, skor, jumlah halaman/kata, dan rincian indikator di `analysis_records`. Nama file serta teks hasil ekstraksi hanya disimpan jika pengguna mencentang persetujuan chatbot; isinya dipecah menjadi potongan pada tabel `knowledge_documents` dan `document_chunks`. Menghapus dokumen dari tab chatbot menghapus nama file dan teksnya, tetapi tidak menghapus ringkasan analisis.

Pencarian menggunakan MySQL `FULLTEXT` (pencocokan kata, bukan pencarian semantik). Chatbot memilih maksimal dua kalimat yang cocok dan mendukung pertanyaan khusus seperti “Isi file ini apa?”, “Ini tugas siapa?”, “Berapa persen ini AI?”, serta jumlah kata dokumen. Angka untuk pertanyaan AI adalah skor indikasi berbasis aturan, bukan probabilitas bahwa file dibuat AI. Jawaban diambil langsung dari database; chatbot tidak membuat jawaban generatif. Pertanyaan dicatat di `chat_history.json`, sedangkan jawaban dan percakapan aktif hanya disimpan sementara di sesi browser. Periksa sumber yang ditampilkan. Jangan publikasikan aplikasi ini ke internet atau unggah dokumen sensitif.

Dokumen yang disimpan untuk chatbot diindeks di MySQL lokal agar dapat dicari tanpa API key atau koneksi internet; ini bukan pelatihan model AI. Untuk “Ini file siapa?”, chatbot membaca label nama/penyusun pada dokumen. Jika tidak menemukannya, nama dari nama file hanya ditampilkan sebagai perkiraan, bukan kepastian.

PDF hasil scan tanpa teks digital belum didukung karena OCR belum tersedia.

## Pengujian

```powershell
python -m unittest discover -s tests
```

## Struktur proyek

| File/folder | Fungsi |
|---|---|
| `web_app.py` | Server Flask lokal untuk antarmuka HTML, unggah, chatbot, riwayat, dan database. |
| `templates/` | Halaman HTML aplikasi. |
| `static/site.css` | Gaya antarmuka HTML. |
| `detector.py` | Ekstraksi teks PDF/DOCX dan perhitungan indikator. |
| `database.py` | Model SQLAlchemy, koneksi MySQL, operasi riwayat, dan pencarian potongan dokumen. |
| `chatbot.py` | Pencarian potongan dokumen lokal dan penyajian kutipan beserta sumbernya. |
| `migrations/` | Migrasi skema database dengan Alembic. |
| `requirements.txt` | Dependensi Python. |
| `.env.example` | Contoh konfigurasi koneksi lokal. |
| `laporan_tugas.md` | Ringkasan teknis proyek. |
