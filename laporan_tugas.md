# Laporan Proyek Veritas Review

## 1. Pendahuluan

Veritas Review adalah aplikasi lokal untuk memeriksa pola tekstual pada dokumen
PDF atau Word `.docx`. Aplikasi mengekstrak teks dari dokumen, menghitung
beberapa indikator berbasis aturan, menampilkan skor indikasi, menyimpan hasil
analisis, dan menyediakan pencarian atau tanya-jawab sederhana terhadap teks
dokumen yang dipilih.

Pencarian informasi pada chatbot dilakukan secara lokal dengan database dan
MySQL FULLTEXT. Aplikasi tidak menggunakan model AI generatif, API eksternal,
atau koneksi internet untuk menjawab pertanyaan.

> Skor merupakan indikasi berdasarkan pola tulisan yang ditentukan di
> `detector.py`, bukan bukti bahwa dokumen dibuat oleh AI atau bukti
> kepengarangan. Skor tidak boleh menjadi satu-satunya dasar keputusan
> akademik.

## 2. Tujuan

Tujuan pengembangan aplikasi ini adalah:

1. Menguji pola penulisan pada dokumen PDF dan DOCX secara otomatis.
2. Menampilkan jumlah kata, jumlah halaman PDF, rincian indikator, dan skor
   indikasi.
3. Menyimpan ringkasan hasil pemeriksaan secara permanen di database MySQL.
4. Menyediakan pencarian kutipan lokal dari dokumen yang mendapat persetujuan
   pengguna untuk disimpan sebagai pengetahuan chatbot.
5. Menyediakan antarmuka lokal yang mudah digunakan.

## 3. Teknologi

| Teknologi | Fungsi |
|---|---|
| Python | Bahasa pemrograman utama aplikasi. |
| Flask | Framework web utama dan pengelolaan route aplikasi. |
| HTML/CSS | Tampilan antarmuka halaman analisis, chat, riwayat, dan database. |
| `pypdf` | Membaca teks dan jumlah halaman PDF. |
| `python-docx` | Membaca paragraf, tabel, header, footer, dan metadata DOCX. |
| SQLAlchemy + PyMySQL | Model data dan koneksi Python ke MySQL. |
| Alembic | Pembuatan serta pembaruan skema database. |
| MySQL Laragon | Penyimpanan riwayat dan teks dokumen yang diizinkan. |
| MySQL FULLTEXT | Pencarian potongan teks tanpa model atau API eksternal. |
| `unittest` | Pengujian ekstraksi, skor, database, chatbot, dan aplikasi web. |

## 4. Arsitektur dan Struktur Kode

| File/folder | Fungsi |
|---|---|
| `web_app.py` | Antarmuka Flask, route unggah, analisis, chat, riwayat, dan database. |
| `templates/` | Template HTML untuk halaman aplikasi. |
| `static/site.css` | Gaya antarmuka aplikasi web. |
| `detector.py` | Ekstraksi PDF/DOCX dan perhitungan indikator skor. |
| `database.py` | Model SQLAlchemy, koneksi MySQL, penyimpanan riwayat, dan pencarian teks. |
| `chatbot.py` | Pencarian potongan dokumen dan penyusunan jawaban berbasis kutipan. |
| `chat_history.json` | Penyimpanan permanen riwayat pertanyaan chatbot. |
| `migrations/` | Migrasi skema database dengan Alembic. |
| `tests/` | Pengujian otomatis. |
| `requirements.txt` | Daftar paket Python. |
| `.env.example` | Contoh konfigurasi koneksi MySQL. |
| `README.md` | Petunjuk instalasi, konfigurasi, dan penggunaan. |

## 5. Metode Perhitungan Indikator

Fungsi `analyze_text()` menghitung empat kelompok indikator:

1. **Karakter khusus**, dengan nilai maksimum 25.
   Mendeteksi em dash, en dash, zero-width space, dan zero-width non-joiner.
2. **Frasa transisi**, dengan nilai maksimum 30.
   Mencocokkan frasa transisi dalam bahasa Inggris dan Indonesia.
3. **Variasi panjang kalimat**, dengan nilai maksimum 30.
   Hitungan ini memperhitungkan standar deviasi jumlah kata pada kalimat.
4. **Pola daftar**, dengan nilai maksimum 15.
   Mendeteksi format daftar bernomor atau bertanda yang diikuti pola tertentu.

Nilai keempat kelompok dijumlahkan dan dibatasi maksimal 100. Perhitungan tidak
menggunakan machine learning, embedding, atau probabilitas kepengarangan.

## 6. Struktur Penyimpanan Database

Koneksi aplikasi menggunakan variabel `DATABASE_URL` pada file `.env`. Database
lokal default adalah `review_db` pada MySQL Laragon.

### `analysis_records`

Menyimpan ringkasan hasil setiap analisis:

- ID record
- Waktu analisis
- Jenis dokumen
- Skor
- Jumlah halaman
- Jumlah kata
- Rincian indikator

### `knowledge_documents`

Menyimpan metadata dokumen hanya ketika pengguna mencentang
**Simpan teks dokumen untuk chatbot**:

- ID yang terhubung ke `analysis_records`
- Nama file
- Jenis dan jumlah halaman dokumen
- Waktu penyimpanan

### `document_chunks`

Menyimpan potongan teks dari dokumen di `knowledge_documents`. Kolom `content`
memiliki indeks FULLTEXT untuk pencarian kata.

### `chat_history.json`

Menyimpan pertanyaan chatbot secara permanen pada file lokal beserta waktu dan
nama dokumen yang dipilih. Jawaban serta percakapan aktif hanya disimpan dalam
sesi browser.

## 7. Alur Kerja Sistem

1. Pengguna membuka halaman aplikasi melalui Flask.
2. Pengguna mengunggah file PDF atau Word `.docx`.
3. `extract_document()` mengekstrak teks dan metadata.
4. Untuk PDF, aplikasi membaca teks digital dan jumlah halaman.
5. Untuk DOCX, aplikasi membaca isi paragraf, tabel, header, dan footer.
6. `analyze_text()` menghitung jumlah kata dan seluruh indikator skor.
7. `save_analysis()` menyimpan ringkasan ke `analysis_records`.
8. Jika penyimpanan chatbot disetujui, teks dipotong dan disimpan pada
   `knowledge_documents` serta `document_chunks`.
9. Pada halaman Chat, pengguna dapat memilih seluruh dokumen atau satu dokumen.
10. Pertanyaan dicari dengan MySQL FULLTEXT atau diproses oleh pola pertanyaan
    khusus pada `chatbot.py`.
11. Aplikasi menampilkan kutipan teks beserta nama sumber dokumen.
12. Pertanyaan dicatat pada `chat_history.json`.
13. Halaman Riwayat dan Database membaca data yang tersimpan secara permanen.

## 8. Antarmuka Aplikasi

Aplikasi menyediakan empat fungsi utama:

- **Analisis dokumen:** unggah dokumen, lihat skor, dan lihat rincian indikator.
- **Chat dokumen:** pilih dokumen, ajukan pertanyaan, dan lihat kutipan sumber.
- **Riwayat:** melihat hasil analisis sebelumnya.
- **Database:** melihat status koneksi dan ringkasan record pada MySQL.

Pengguna juga dapat mengunduh riwayat pertanyaan dalam format JSON serta
menghapus teks dokumen yang disimpan untuk chatbot.

## 9. Pengujian

Pengujian dijalankan menggunakan `unittest` dengan perintah:

```powershell
python -m unittest discover -s tests
```

Tes mencakup ekstraksi PDF/DOCX, perhitungan indikator, operasi database,
pencarian potongan dokumen, jawaban chatbot, dan respons halaman Flask.

## 10. Keterbatasan

- PDF hasil scan tanpa lapisan teks tidak dapat diekstrak karena OCR belum
  tersedia.
- Pencarian menggunakan kecocokan kata FULLTEXT, bukan pencarian semantik.
- Jawaban chatbot mengambil kutipan dan informasi langsung dari database;
  aplikasi tidak menghasilkan jawaban generatif.
- Aplikasi belum memiliki login, autentikasi, atau pemisahan data pengguna.
- Penyimpanan sementara dan file riwayat bersifat lokal.
- Dokumen sensitif sebaiknya tidak diunggah atau dipublikasikan ke internet.

## 11. Cara Menjalankan

1. Jalankan layanan MySQL pada Laragon.
2. Buat database `review_db` dengan encoding `utf8mb4`.
3. Siapkan file `.env` dengan `DATABASE_URL` MySQL Laragon.
4. Pasang dependensi dan jalankan migrasi:

```powershell
python -m pip install -r requirements.txt
python -m alembic upgrade head
python web_app.py
```

5. Buka `http://127.0.0.1:5000`.
