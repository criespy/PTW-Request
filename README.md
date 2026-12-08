# Sistem Manajemen Permit — ExpertPath Indonesia

Permit to Work (PTW) — Izin Kerja Risiko Tinggi — sebagai aplikasi Django.
Menggantikan workflow n8n yang rapuh, dengan rantai persetujuan dan pengalaman
email satu klik yang sama, di database baru yang bersih (fresh).

> Program ini memakai nama ExpertPath Indonesia.

## Slice 1 — yang sudah ada di repo ini

- Kerangka Django 5.2 + Python 3.13, aplikasi `permohonan` dan `data_master`.
- **24 tabel** sebagai model Django + migrasi, sesuai Desain Database PTW:
  11 master, 9 transaksi permohonan, 4 sistem & audit.
- **Konsol Admin kustom** (bukan Django Admin bawaan): login, menu per fungsi,
  dan CRUD data master. Administrator (HSE) dapat mengelola data master
  operasional, **kecuali** data master pengguna — itu khusus superuser,
  ditegakkan di sisi server.
- Login lokal Django untuk MVP. Pengguna tertaut ke `master_karyawan`
  (`pengguna.karyawan_id` wajib + unik); detail pengguna selalu dibaca dari
  karyawan, tidak pernah diduplikasi.
- LDAP disiapkan saja (`django-auth-ldap` sebagai backend opsional,
  `LDAP_AKTIF=false` secara bawaan) — **tidak diaktifkan**.
- Docker Compose: Django + Gunicorn + PostgreSQL 16.
- Database baru **`EXPERTPATH_PERMIT2WORK`**. Database lama
  `EXPERTPATH_HSE` ditinggalkan apa adanya — tidak disentuh, tidak dibaca,
  tidak dimigrasi.

Yang **belum** ada di Slice 1–3: (tidak ada — MVP selesai; LDAP
masih tahap berikutnya, v1.1).

## Perubahan Pengajuan Izin — yang baru di repo ini

- **Perusahaan Eksternal bisa diketik** (`/ajukan/`): kolom perusahaan
  adalah kombinasi dropdown + ketik — pilih dari daftar perusahaan
  yang sudah terdaftar, atau ketik nama baru dan perusahaan itu
  didaftarkan (`master_perusahaan`, kode `PRSH-001`, ...) saat
  pengajuan disimpan. Nama yang sama (tanpa memperhatikan huruf
  besar/kecil) tidak pernah diduplikasi.
- **Pemberi Kerja dicari dari Karyawan** (`/ajukan/cari-karyawan/`):
  ketik minimal 3 huruf nama, lalu pilih dari hasil pencarian sisi
  server (hanya Karyawan aktif, maksimal 10 hasil). Nama yang diketik
  tanpa dipilih tidak diterima. Email Pemberi Kerja terisi otomatis
  dari email Karyawan yang dipilih (read-only) dan selalu diambil
  dari data Karyawan di server — nilai dari browser diabaikan.
- **Format jam 24 jam** (pengaturan `format_jam_24`, bawaan aktif):
  Jam Mulai / Jam Selesai tampil 24 jam di detail permit, PDF, dan
  email; matikan lewat Pengaturan Sistem (Konsol, superuser) untuk
  tampilan 12 jam. Validasi jam tidak berubah.
- **Tanpa uraian umum**: kolom Uraian Pekerjaan umum dihapus dari
  formulir — uraian tetap wajib per Kategori Pekerjaan yang dipilih.
  Kolom model tidak dihapus (tidak ada migrasi).
- **Checklist per kategori berurutan**: bila lebih dari satu kategori
  dicentang, semua item kategori pertama tampil dulu, baru kategori
  berikutnya, dalam urutan kategori dicentang; tiap kelompok tetap
  membawa judul kategorinya. Validasi jawaban tetap per kategori.
- **APD Lainnya bisa diketik**: bila APD "Others" dipilih, kolom teks
  muncul; teks tersimpan sebagai snapshot `Lainnya: <teks>` pada
  daftar APD permit. Memilih Lainnya tanpa teks ditolak validasi.
- **Pengaturan Tampilan — warna tema + nama perusahaan + logo** (superuser,
  Konsol → Pengaturan Tampilan, atau Pengaturan Sistem):
  warna primer (`warna_primer`, bawaan navy `#0b3d5c`) dan warna
  sekunder (`warna_sekunder`, bawaan kuning safety `#f2b705`) —
  masing-masing pemilih warna + kolom teks hex, divalidasi server
  sebagai `#RRGGBB` — serta nama perusahaan (`nama_perusahaan`,
  bawaan "ExpertPath Indonesia", maks. 100 karakter, tanpa HTML).
  Logo perusahaan (`logo_perusahaan`) diunggah di halaman yang sama
  (PNG/JPG/WebP, maks. 2 MB, SVG ditolak; satu berkas
  `media/logo/logo.<ext>`, dilayani view publik `/logo-perusahaan/`,
  bisa dihapus kembali ke tanda EP) dan menggantikan tanda EP di
  sidebar Konsol, halaman masuk, dan halaman publik. Ketiganya
  tersimpan di `pengaturan_sistem` dan langsung dipakai
  semua halaman (Konsol, login, pengajuan, detail, penutupan,
  persetujuan), merek/nama perusahaan di email (subjek + isi email
  uji, penutup semua email PTW, nama tampil pengirim) dan kop PDF
  permit — tanpa redeploy atau restart. Template membaca nilai lewat
  prosesor konteks `permohonan.tampilan`; bila belum ada pengaturan,
  bawaan navy/kuning dan "ExpertPath Indonesia" yang dipakai.

## Email pengajuan ber-PDF, tombol kembali, dan kirim ulang tahap — yang baru di repo ini

- **Email pengajuan ke penyetuju + pemohon, keduanya dengan PDF**:
  saat pengajuan disimpan, Pemberi Kerja menerima email tahap dengan
  tautan setujui/tolak dan PDF detail permit terlampir; pemohon
  menerima email pemberitahuan bahwa permohonannya diterima sistem,
  berisi detail permit dan PDF yang sama terlampir. PDF dibuat dari
  kode PDF Slice 3; bila PDF gagal dibuat, kedua email tetap dikirim
  tanpa lampiran dan kegagalan dicatat di log.
- **Tombol Kembali di detail permit** (`/izin/<nomor>/`): kembali ke
  halaman sebelumnya (mis. halaman persetujuan) bila perujuknya masih
  di situs yang sama, kalau tidak ada kembali ke Konsol.
- **Kirim Ulang Email Tahap diperbaiki**: baris persetujuan kini
  dipastikan dari penerima SAAT INI sebelum mengirim — penyetuju yang
  ditunjuk setelah pengajuan (mis. Penyetuju Area baru untuk Area yang
  sebelumnya kosong) tetap menerima email kirim ulang, dan tautannya
  dapat dipakai untuk menyetujui. Bila masih tidak ada penyetuju,
  Konsol melaporkan itu dengan jelas dan Jejak Audit mencatat
  hasilnya (`terkirim` / `tidak ada penyetuju` / `gagal kirim`).
  Perbaikan yang sama berlaku untuk kirim ulang penutupan dan untuk
  keputusan setujui/tolak yang diklik langsung.

## Slice 3 — yang baru di repo ini

- **Dasbor Administrator (HSE) dengan data live** (`/konsol/`):
  tiga kartu — Total Permit Diterbitkan, Permit Terbuka
  (semua status `PENDING_*` + `APPROVED` yang belum ditutup),
  Permit Tertutup (`CLOSED` + `REJECTED`) — selalu konsisten
  (terbuka + tertutup = diterbitkan), dihitung langsung dari
  `permohonan_izin_kerja` setiap kali halaman dibuka. Daftar Permit
  lengkap dengan Nomor, Kategori, Tanggal Pengajuan, Pemohon, dan
  Status, plus saringan status, kategori, gedung, rentang tanggal
  pengajuan, hanya yang memerlukan Direktur, hanya yang terlambat
  ditutup, dan pencarian nomor / pemohon / perusahaan. Saringan hanya
  memengaruhi daftar, bukan kartu ringkasan. Permit `APPROVED` yang
  sudah lewat Sampai Tanggal tanpa penutupan membawa lencana
  "Terlambat ditutup".
- **Formulir Penutupan** (`/izin/<nomor>/penutupan/`, tanpa login):
  satu formulir tunggal untuk semua permit, dibuka dari detail
  permit. Hanya untuk permit `APPROVED` dan hanya sejak hari
  terakhir jadwal. Isinya tanggal/jam selesai aktual, insiden
  (uraian wajib bila ada), catatan, dan satu daftar periksa
  penutupan dari `master_item_checklist_penutupan` — satu
  Ya/Tidak + Keterangan per item; semua item wajib harus dijawab,
  jawaban "Tidak" pada item wajib wajib disertai Keterangan.
  Jawaban tersimpan sebagai snapshot di
  `permohonan_penutupan_checklist`. Data awal kini 5 item
  (TUTUP-01 s.d. TUTUP-05, Rencana §5.5).
- **Persetujuan penutupan** (`permohonan/alur_kerja.py`):
  User (Pemberi Kerja) → Area → HSE, tanpa Direktur. Status baru
  `PENDING_CLOSING_USER_APPROVAL` / `PENDING_CLOSING_AREA_APPROVAL` /
  `PENDING_CLOSING_HSE_APPROVAL`; permit menjadi `CLOSED` hanya
  setelah HSE menyetujui penutupan. Pola yang sama dengan pembuka:
  tautan bertanda tangan per penerima (`/penutupan-persetujuan/`,
  garam berbeda sehingga token pembuka tidak berlaku untuk
  penutupan), GET konfirmasi / POST memutuskan, klik kedua tidak
  valid, kelayakan diperiksa ulang saat klik, auto-skip bila
  orangnya sama, klik pertama menang di Area dan HSE. Penolakan
  penutupan butuh alasan wajib — permit kembali ke `APPROVED`
  (bukan `REJECTED`) dan pemohon dapat mengajukan ulang sebagai
  baris penutupan baru (riwayat utuh; `permohonan_penutupan`
  kini FK, bukan OneToOne — migrasi `0002`). Keputusan penutupan
  tercatat di tabel terpisah `permohonan_persetujuan_penutupan`.
  Email tahap penutupan memakai jalur email yang sama dengan
  pembuka (termasuk SMTP dari Pengaturan Email bila dikonfigurasi).
- **PDF permit** (WeasyPrint): unduh dari detail permit di Konsol
  (`/konsol/izin/<id>/pdf/`, login wajib, hak sama dengan detail).
  Berisi nomor, kategori, pemohon, Pemberi Kerja, gedung/area,
  masa berlaku, pekerja, pekerjaan + uraian, APD, checklist,
  lini masa persetujuan dengan nama penyetuju sebenarnya,
  penanda/alasan Direktur, dan — bila ada — Formulir Penutupan
  beserta jawaban checklist dan lini masa persetujuan penutupannya.
  WeasyPrint ditambahkan ke `requirements.txt`; pustaka sistemnya
  (Pango, Cairo, HarfBuzz, GDK-Pixbuf, font DejaVu) dipasang di
  `Dockerfile`.
- **Pengujian**: 141 uji (134 sebelumnya + 7 baru) — email pengajuan
  ber-PDF ke penyetuju dan pemohon, pengajuan tetap berhasil bila PDF
  gagal, tombol kembali detail, kirim ulang setelah penyetuju
  ditunjuk belakangan, kirim ulang tanpa penyetuju, dan kirim ulang
  HSE memakai kelompok saat ini. Lolos di SQLite dan PostgreSQL 16
  kecuali 1 uji dasbor yang sudah gagal sebelumnya dan bergantung
  akhir pekan.
- **Perbaikan pemohon Internal**: empat field pemohon (Nama, Email,
  No. Telepon, Departemen) dikunci ke data Karyawan pengguna yang
  login — untuk pengajuan Internal nilainya selalu diambil dari
  Karyawan itu, bukan dari yang diketik browser; tanpa akun yang
  terhubung ke Karyawan, pengajuan Internal ditolak dengan galat
  formulir (bukan 500). Pengajuan Eksternal tetap bisa tanpa login.
  **Pengujian**: 150 uji (141 sebelumnya + 9 baru) — pemohon Internal
  terkunci ke Karyawan login (nilai browser diabaikan), Internal
  anonim dan login tanpa Karyawan ditolak, pemohon = Pemberi Kerja
  ditolak, Eksternal tanpa login tetap bisa, regresi kasus pemohon
  bukan Karyawan tidak 500, dan penjaga `ajukan_permohonan`. Lolos
  di SQLite kecuali 1 uji dasbor yang sudah gagal sebelumnya dan
  bergantung akhir pekan (juga lolos di PostgreSQL 16, kecuali uji
  dasbor akhir pekan yang sama).

## Revamp UI dengan Tabler — yang baru di repo ini

- **Tabler 1.8.1** (UI kit berbasis Bootstrap 5) dipakai di semua
  halaman: login, formulir pengajuan, detail permit, formulir
  penutupan, halaman persetujuan, dan seluruh Konsol (dasbor, daftar
  permit + saringan, Antrean HSE, detail permit, data master,
  Pengaturan Sistem, Pengaturan Email). Berkas Tabler di-vendor ke
  repo (`app/konsol/static/tabler/` — hanya `tabler.min.css`,
  `tabler.min.js`, `tabler-theme.min.js`, tanpa CDN; lihat
  `README.md` di direktori itu untuk cara memperbarui).
- **Layout vertical floating, ala Tabler standar**: sidebar Konsol
  mengambang (`navbar-floating` +
  `data-bs-navbar-style="floating"` di `<html>`) — ada margin dan
  sudut membulat, tidak lagi menempel di alur halaman. Tidak ada lagi
  bar atas horizontal: sakelar tema, nama pengguna, dan tombol Keluar
  semuanya di footer sidebar. Folded-hover sudah dilepas (pilihan
  Aries, head 67b652e) — sidebar tidak lagi terlipat jadi rel ikon.
- **Sakelar tema gelap/terang di footer sidebar Konsol**, di kiri nama
  pengguna (ikon bulan di tema terang, matahari di tema gelap). Klik
  mengganti tema seketika; pilihan tersimpan di localStorage peramban
  (dibaca `tabler-theme.min.js` sebelum render, jadi tidak ada kilat
  tema salah) DAN di server sebagai `Pengguna.tema` lewat
  `POST /konsol/tema/` — server menang saat login. Tema gelap
  memperbaiki warna hardcode tema terang (judul, angka dasbor, lencana,
  peringatan) di `tabler-tema.css`.
- **Tema ExpertPath**: primer Tabler = navy `#0b3d5c`, tombol utama
  kuning safety `#f2b705` (`app/konsol/static/konsol/tabler-tema.css`);
  sidebar Konsol navy gelap. Template PDF (`pdf_izin.html`) tidak
  diubah — tetap memakai gaya WeasyPrint sendiri.
- **Perilaku tidak berubah**: semua field, tombol, tautan, dan JS
  tetap sama (combo Perusahaan, pencarian Pemberi Kerja 3 huruf,
  pemohon Internal terkunci, checklist per kategori berurutan, APD
  Lainnya, kirim ulang email tahap, unduh PDF, uji email SMTP).
  Form Django diberi kelas Tabler lewat
  `app/konsol/static/konsol/tabler.js` (tanpa mengubah markup server);
  kelas lama (`.tombol`, `.lencana`, `.peringatan`) tetap didukung
  sebagai alias di `tabler-tema.css`. CSS lama `gaya.css` dihapus.
- **Tambah Pengguna** (`/konsol/pengguna/tambah/`, superuser saja):
  buat akun login baru — pilih Karyawan aktif tanpa akun, username,
  peran, kata sandi — yang membuat auth.User dan baris Pengguna
  sekaligus dalam satu transaksi; atau tautkan auth.User yang sudah
  ada (mis. superuser dari `createsuperuser` yang tidak tampil di
  daftar Pengguna) ke Karyawan tanpa mengubah kata sandi/status
  superuser-nya. Peran ADMIN di Pengguna bukan superuser Django:
  ADMIN boleh kelola data master, tetapi kelola pengguna &
  Pengaturan Sistem tetap hanya superuser. Daftar Karyawan
  menampilkan kolom Akun (username + peran, atau —).
- **Pengujian**: 203 uji, semua lolos — termasuk uji dasbor yang
  bergantung akhir pekan (lolos di hari kerja).

## Slice 2 — yang baru di repo ini

- **Formulir pengajuan publik** (`/ajukan/`, tanpa login): kategori
  pemohon Internal / Eksternal (perusahaan wajib untuk Eksternal),
  Gedung + Area (Area tersaring menurut Gedung), Dari–Sampai + Jam
  Mulai / Jam Selesai, pekerja (nama sesuai jumlah), Kategori Pekerjaan
  multi-select dari data master + uraian per kategori, checklist per
  kategori yang dipilih, dan APD. Lencana Direktur tampil langsung di
  formulir bila jadwal melewati 17:00 atau jatuh Sabtu / Minggu
  (hari libur diperiksa server saat pengajuan).
- **Validasi jadwal di server** (`validasi_jadwal()`): tidak backdated
  (Dari Tanggal ≥ hari pengajuan), maksimal 7 hari kalender inklusif.
- **Penomoran** sudah ada di Slice 1; Slice 2 memakainya saat pengajuan
  tersimpan — satu urutan per kategori per bulan, reset bulanan.
- **Mesin persetujuan** (`permohonan/alur_kerja.py`): Pemberi Kerja →
  Area → HSE (kelompok Departemen HSE, klik pertama menang, nama
  penyetuju dicatat) → Direktur bersyarat (`perlu_persetujuan_direktur()`
  atas setiap tanggal: Sabtu / Minggu / hari libur dari
  `master_hari_libur`, atau jam selesai setelah 17:00; tepat 17:00
  tidak memicu). Auto-skip tingkat berikut bila orangnya sama, dengan
  catatan; penolakan di tingkat mana pun butuh alasan → REJECTED;
  kelayakan diperiksa ulang saat klik; permit tanpa penyetuju ditahan
  dan admin diberi tahu.
- **Tautan persetujuan bertanda tangan**: tiap penerima mendapat
  tautannya sendiri (`/persetujuan/?token=...`, ditandatangani dengan
  `SECRET_KEY`, berlaku 30 hari). GET menampilkan halaman konfirmasi;
  POST yang memutuskan — prefetch email tidak bisa menyetujui /
  menolak. Klik kedua, tingkat salah, atau penyetuju tidak layak
  menampilkan Konfirmasi Tidak Valid.
- **Email pluggable**: backend mengikuti settings — konsol di
  pengembangan, SMTP bila `EMAIL_HOST` diisi di .env. Sejak perubahan
  ini, SMTP juga bisa dikonfigurasi dari Konsol Admin (khusus
  superuser) di `/konsol/pengaturan-email/` — host, port, pengguna,
  kata sandi (terenkripsi Fernet, kosong = pertahankan), TLS/SSL,
  pengirim, dan Balas Ke — plus uji kirim email ke satu alamat.
  Bila SMTP aktif di pengaturan, semua email PTW memakai server itu
  tanpa redeploy; bila belum dikonfigurasi, perilaku lama tetap berlaku.
- **Konsol**: Antrean HSE (`/konsol/antrean-hse/`), detail permit
  (`/konsol/izin/<id>/`) dengan lini masa persetujuan, dan kirim ulang
  email tahap. Login dan hak akses sama seperti Slice 1.
- **Pengujian**: 83 uji (58 dari Slice 1+2 + 25 baru) — penomoran,
  validasi jadwal, pemicu Direktur, rantai persetujuan, auto-skip,
  klik pertama menang, perlindungan satu klik, penolakan, dan view
  pengajuan / persetujuan. Lolos di SQLite dan PostgreSQL 16.

## Teknologi

| Lapisan | Pilihan |
| --- | --- |
| Framework | Django 5.2 (LTS) + template Django |
| UI | Tabler 1.8.1 (vendored, tanpa CDN) |
| Bahasa | Python 3.13 |
| Database | PostgreSQL 16, database `EXPERTPATH_PERMIT2WORK` |
| Server aplikasi | Gunicorn dalam Docker, di belakang Caddy |
| Host (usulan) | archi02, `ptw.expertpath.id` |
| Email | SMTP `mail.expertpath.id:587`, STARTTLS |
| Zona waktu | Asia/Jakarta di mana-mana |

## Struktur

```
.
├── docker-compose.yml        # app + Postgres 16
├── .env.example              # contoh variabel lingkungan (tanpa rahasia)
├── app/
│   ├── manage.py
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── entrypoint.sh
│   ├── config/               # settings, urls, wsgi, asgi
│   ├── data_master/          # model master: Gedung, Area, Karyawan, ...
│   ├── permohonan/           # model transaksi + alur_kerja.py (penomoran)
│   └── konsol/               # Konsol Admin kustom (login + CRUD master)
└── README.md
```

## Menjalankan secara lokal (pengembangan)

Butuh Python 3.13 dan PostgreSQL 16, atau cukup Docker (lihat bawah).

```bash
cd app
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env   # lalu isi rahasianya
# Untuk cek cepat tanpa Postgres, pakai SQLite:
DB_ENGINE=sqlite python manage.py migrate
DB_ENGINE=sqlite python manage.py createsuperuser
DB_ENGINE=sqlite python manage.py runserver
```

> SQLite hanya untuk cek cepat di laptop. Default yang dikirim adalah
> PostgreSQL — jangan jadikan SQLite sebagai default produksi.

## Menjalankan dengan Docker

```bash
cp .env.example .env   # isi DJANGO_SECRET_KEY, DB_PASSWORD, dst.
docker compose up --build -d
docker compose exec app python manage.py createsuperuser
```

Aplikasi berjalan di `http://localhost:8000`, Konsol Admin di
`http://localhost:8000/konsol/`. Database Postgres tidak dipublikasikan
ke host secara bawaan.

## Penyiapan awal (setelah migrasi, sebelum go-live)

Urutan ini mengikuti Desain Database Bagian 8:

```bash
# 1. Buat administrator pertama (Karyawan + akun Pengguna peran ADMIN).
#    Kata sandi akun login dibuat lewat createsuperuser, tidak pernah
#    ditulis di dokumen atau di repo.
python manage.py siapkan_admin_pertama --nama Aries --email aries@expertpath.id --username aries
python manage.py createsuperuser --username aries --email aries@expertpath.id

# 2. Muat data awal: 5 Kategori Pekerjaan, 5 item Checklist Penutupan,
#    dan kunci pengaturan_sistem (termasuk ldap_* yang nonaktif).
python manage.py muat_data_awal

# 3. Administrator pertama mengisi data master dari nol di Konsol Admin:
#    Departemen → Gedung → Area → Karyawan → Perusahaan eksternal →
#    Penyetuju Area → Kategori Pekerjaan → APD & Checklist → Checklist
#    Penutupan → Hari Libur → Pengaturan Sistem.
```

## Penomoran permit

`permohonan/alur_kerja.py::terbitkan_nomor_permit()` menerbitkan nomor
secara atomik dari `urutan_nomor_izin`, satu urutan per kategori per bulan:

- Internal: `PTW/INT/<tahun>/<bulan>/<nomor urut 4 digit>`
- Eksternal: `PTW/EXT/<tahun>/<bulan>/<nomor urut 4 digit>`

Nomor urut di-reset setiap bulan (0001 di bulan baru) dan tidak pernah
dipakai ulang di dalam bulan yang sama.

## Konvensi penamaan (Rencana §6.1)

- Tabel: `snake_case` Bahasa (`master_gedung`, `permohonan_izin_kerja`).
- Class Django: `PascalCase` Bahasa (`PermohonanIzinKerja`, `Karyawan`).
- Fungsi: `snake_case` Bahasa (`terbitkan_nomor_permit()`).
- Nilai status: **tetap Inggris, huruf besar** (`APPROVED`, `REJECTED`,
  `PENDING_USER_APPROVAL`, `PENDING_HSE_APPROVAL`,
  `PENDING_DIRECTOR_APPROVAL`, `CLOSED`, `PENDING_CLOSING_*`).
  Ini pengecualian yang disengaja di Rencana §6.1 — dokumen Desain
  Database memakai padanan Bahasa untuk status yang sama
  (`MENUNGGU_PEMBERI_KERJA` = `PENDING_USER_APPROVAL`,
  `DISETUJUI` = `APPROVED`, `DITUTUP` = `CLOSED`, dst.).
  Kode memakai nilai Inggris; label tampil di layar memakai Bahasa.
- Nilai kategori pemohon juga Inggris: `INTERNAL`, `EXTERNAL`.

## Peran & hak akses Konsol Admin

| Peran | Hak di Konsol Admin |
| --- | --- |
| Superuser (administrator pertama) | Semua, termasuk data master pengguna (`pengguna`) dan Pengaturan Sistem. |
| `ADMIN` / `HSE` | Lihat dasbor + tambah/ubah/nonaktifkan data master operasional (Gedung, Area, Departemen, Karyawan, Perusahaan, Penyetuju Area, Jenis Pekerjaan, APD, Checklist, Checklist Penutupan, Hari Libur). |
| `PENGAWAS` | Lihat saja. |
| Tanpa akun tertaut | Tidak bisa masuk Konsol Admin. |

Pembatasan ditegakkan di view (sisi server), bukan hanya dengan
menyembunyikan menu. Membuka URL pengguna secara langsung sebagai
Administrator (HSE) ditolak dengan 403.

## LDAP (nanti, v1.1)

- `LDAP_AKTIF=false` secara bawaan. Selama false, semua login lokal.
- Untuk mengaktifkan nanti: pasang `app/requirements-ldap.txt`,
  isi `LDAP_SERVER_URL`, `LDAP_BASE_DN`, `LDAP_BIND_DN`, dan
  `LDAP_BIND_PASSWORD` di `.env`, lalu set `LDAP_AKTIF=true`.
- LDAP hanya menjawab "siapa orang ini" — peran tetap diatur admin di
  `pengguna`, hak persetujuan tetap dibaca dari `master_karyawan`.

## Pengujian

```bash
cd app
DB_ENGINE=sqlite python manage.py test
```

Termasuk uji penomoran (`terbitkan_nomor_permit`), uji model master,
dan uji hak akses Konsol Admin.

## Cadangan

Database baru dicadangkan dengan `pg_dump` — lihat Rencana Bagian 12.
Database lama tidak pernah dicadangkan dari sini; ia bukan bagian sistem ini.
