"""
Muat data awal ke database baru yang masih kosong.

Idempotent — aman dijalankan berulang. Mengisi:
- 5 Kategori Pekerjaan awal (Hot Work, Confined Space, Lifting Permit,
  Maintenance, Fall Protection).
- 5 item Checklist Penutupan awal (Rencana §5.5: "Apakah area sudah
  bersih?", "Apakah peralatan sudah dirapikan?", ditambah 3 turunan).
- Kunci pengaturan_sistem (termasuk ldap_* yang nonaktif secara bawaan).
"""

from django.core.management.base import BaseCommand

from data_master.models import ItemChecklistPenutupan, JenisPekerjaan
from permohonan.models import PengaturanSistem

KATEGORI_AWAL = [
    ("HOT-WORK", "Hot Work", "Pekerjaan panas: pengelasan, pemotongan, gerinda.", 1),
    ("CONFINED", "Confined Space", "Pekerjaan di ruang terbatas.", 2),
    ("LIFTING", "Lifting Permit", "Pekerjaan pengangkatan beban.", 3),
    ("MAINTENANCE", "Maintenance", "Pekerjaan perawatan / perbaikan.", 4),
    ("FALL", "Fall Protection", "Pekerjaan di ketinggian.", 5),
]

ITEM_PENUTUPAN_AWAL = [
    ("TUTUP-01", "Apakah area sudah bersih?", True, 1),
    ("TUTUP-02", "Apakah peralatan sudah dirapikan?", True, 2),
    (
        "TUTUP-03",
        "Apakah peralatan dan material sudah dikeluarkan dari area?",
        True,
        3,
    ),
    ("TUTUP-04", "Apakah seluruh pekerja sudah keluar dari area?", True, 4),
    ("TUTUP-05", "Apakah area ditinggalkan dalam keadaan aman?", True, 5),
]

PENGATURAN_AWAL = [
    ("jam_batas_direktur", "17:00", "Selesai setelah jam ini memicu persetujuan Direktur"),
    ("format_jam_24", "true", "Format jam 24 jam: true = 24 jam (contoh 17:00); false = 12 jam (05:00 PM)"),
    ("kode_departemen_hse", "HSE", "Kode departemen yang anggotanya boleh menyetujui tingkat HSE"),
    ("maks_hari_berlaku", "7", "Batas masa berlaku izin dalam hari kalender"),
    ("email_admin", "aries@expertpath.id", "Administrator pertama — penerima peringatan konfigurasi"),
    ("email_pengirim", "", "Alamat pengirim email PTW — isi lewat Konsol Admin"),
    ("email_aktif", "false", "SMTP aktif: true = email PTW dikirim lewat server SMTP di bawah"),
    ("email_host", "", "Host server SMTP — isi lewat Pengaturan Email (Konsol Admin)"),
    ("email_port", "587", "Port server SMTP (587 STARTTLS / 465 SSL)"),
    ("email_pengguna", "", "Nama pengguna SMTP — isi lewat Pengaturan Email"),
    ("email_sandi", "", "Kata sandi SMTP terenkripsi — hanya lewat Pengaturan Email, tidak tampil di daftar ini"),
    ("email_gunakan_tls", "true", "Gunakan TLS (STARTTLS) untuk SMTP"),
    ("email_gunakan_ssl", "false", "Gunakan SSL untuk SMTP (tidak boleh bersama TLS)"),
    ("email_balas_ke", "", "Alamat Balas Ke (Reply-To) email PTW — opsional"),
    ("nama_perusahaan", "ExpertPath Indonesia", "Nama perusahaan — merek Konsol, halaman publik, kop PDF izin, dan email"),
    ("warna_primer", "#0b3d5c", "Warna primer tema (hex #RRGGBB) — bawaan navy; diubah lewat Pengaturan Tampilan"),
    ("warna_sekunder", "#f2b705", "Warna sekunder tema (hex #RRGGBB) — bawaan kuning safety; diubah lewat Pengaturan Tampilan"),
    ("logo_perusahaan", "", "Logo perusahaan (jalur relatif di media/logo/) — kosong = tanda EP; diubah lewat Pengaturan Tampilan"),
    ("ldap_aktif", "false", "Opsi LDAP: false = semua login lokal; aktifkan di tahap LDAP"),
    ("ldap_server_url", "", "Alamat server LDAP — isi saat aktivasi LDAP"),
    ("ldap_base_dn", "", "Base DN pencarian pengguna LDAP — isi saat aktivasi LDAP"),
    ("ldap_bind_dn", "", "DN akun baca direktori — kata sandinya secret server, bukan di sini"),
    ("ldap_atribut_email", "mail", "Atribut LDAP untuk email karyawan saat sinkronisasi"),
    ("ldap_atribut_nama", "cn", "Atribut LDAP untuk nama karyawan saat sinkronisasi"),
]


class Command(BaseCommand):
    help = "Muat data awal (kategori, checklist penutupan, pengaturan sistem)."

    def handle(self, *args, **options):
        for kode, nama, deskripsi, urutan in KATEGORI_AWAL:
            _, dibuat = JenisPekerjaan.objects.get_or_create(
                kode_jenis=kode,
                defaults={
                    "nama_jenis": nama,
                    "deskripsi": deskripsi,
                    "urutan": urutan,
                },
            )
            self.stdout.write(f"Kategori {kode}: {'dibuat' if dibuat else 'sudah ada'}")

        for kode, teks, wajib, urutan in ITEM_PENUTUPAN_AWAL:
            _, dibuat = ItemChecklistPenutupan.objects.get_or_create(
                kode_item=kode,
                defaults={"teks_item": teks, "wajib": wajib, "urutan": urutan},
            )
            self.stdout.write(f"Item penutupan {kode}: {'dibuat' if dibuat else 'sudah ada'}")

        for kunci, nilai, deskripsi in PENGATURAN_AWAL:
            _, dibuat = PengaturanSistem.objects.get_or_create(
                kunci=kunci, defaults={"nilai": nilai, "deskripsi": deskripsi}
            )
            self.stdout.write(f"Pengaturan {kunci}: {'dibuat' if dibuat else 'sudah ada'}")

        self.stdout.write(self.style.SUCCESS("Data awal selesai dimuat."))
