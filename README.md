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

### 3. Siapkan model chatbot lokal

Chat dokumen menggunakan model embedding multibahasa untuk mencari potongan yang
relevan dan model bahasa Qwen 2.5 1.5B melalui Transformers untuk menyusun
jawaban dari potongan tersebut. Tidak memakai Ollama atau API AI/cloud. Model
diunduh satu kali saat internet tersedia; setelah itu penggunaan aplikasi dapat
dilakukan offline. Siapkan ruang disk yang cukup untuk kedua model. MySQL Laragon
tetap harus berjalan saat memakai fitur chatbot.

### 4. Pasang dependensi, buat tabel, dan jalankan

Di PowerShell pada folder proyek:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python download_models.py
python -m alembic upgrade head
python web_app.py
```

Jalankan `python download_models.py` sekali dengan koneksi internet setelah
dependensi terpasang. Perintah ini menyimpan model embedding dan Qwen di cache
Hugging Face lokal. Jangan hapus cache model jika ingin tetap menggunakan chatbot
tanpa internet.

Jika PowerShell menolak aktivasi environment, jalankan perintah dengan interpreter virtual environment secara langsung:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe download_models.py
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

MySQL selalu menyimpan ID, waktu, jenis dokumen, skor, jumlah halaman/kata, dan rincian indikator di `analysis_records`. Nama file serta teks hasil ekstraksi hanya disimpan jika pengguna mencentang persetujuan chatbot; isinya dipecah menjadi potongan pada tabel `knowledge_documents` dan `document_chunks`. Setiap potongan baru juga menyimpan embedding 384 angka dalam kolom JSON. Menghapus dokumen dari tab chatbot menghapus nama file dan teksnya, tetapi tidak menghapus ringkasan analisis.

Pencarian menghitung cosine similarity embedding di Python; MySQL `FULLTEXT` menjadi fallback untuk potongan lama yang belum mempunyai embedding. Ambang kemiripan awal adalah `0.3`. Karena embedding belum memiliki indeks vektor khusus, pencarian memeriksa embedding yang tersimpan dan paling sesuai untuk koleksi dokumen lokal berukuran kecil. Untuk pertanyaan isi dokumen, Qwen menghasilkan jawaban berdasarkan potongan yang ditemukan dan chatbot menampilkan sumber dokumen. Pertanyaan khusus seperti “Isi file ini apa?”, “Ini tugas siapa?”, “Berapa persen ini AI?”, serta jumlah kata tetap dijawab dari data tersimpan. Angka untuk pertanyaan AI adalah skor indikasi berbasis aturan, bukan probabilitas bahwa file dibuat AI. Jawaban generatif lokal dapat keliru; periksa sumber yang ditampilkan. Pertanyaan dicatat di `chat_history.json`, sedangkan jawaban dan percakapan aktif hanya disimpan sementara di sesi browser. Jangan publikasikan aplikasi ini ke internet atau unggah dokumen sensitif.

Pemrosesan dokumen, embedding, pencarian, dan pembuatan jawaban dilakukan lokal setelah kedua model diunduh; tidak ada unduhan model saat runtime. Ini bukan pelatihan model AI. Potongan dokumen lama tanpa embedding tetap dapat dicari dengan pencocokan kata sampai dokumen diindeks ulang. Untuk “Ini file siapa?”, chatbot membaca label nama/penyusun pada dokumen. Jika tidak menemukannya, nama dari nama file hanya ditampilkan sebagai perkiraan, bukan kepastian.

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
| `embeddings.py` | Embedding teks lokal dengan model multibahasa. |
| `chatbot.py` | Pencarian potongan relevan, jawaban metadata, dan penyajian sumber. |
| `local_llm.py` | Pembuatan jawaban lokal menggunakan Transformers dan Qwen. |
| `download_models.py` | Pengunduhan satu kali model embedding dan bahasa ke cache lokal. |
| `migrations/` | Migrasi skema database dengan Alembic. |
| `requirements.txt` | Dependensi Python. |
| `.env.example` | Contoh konfigurasi koneksi lokal. |
| `laporan_tugas.md` | Ringkasan teknis proyek. |

tes 123
