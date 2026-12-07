"""Uji Pengaturan Tampilan: warna tema + nama perusahaan (superuser)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from permohonan.alur_kerja import _kirim_email, ajukan_permohonan
from permohonan.models import PengaturanSistem, Pengguna
from permohonan.pdf import nama_perusahaan_pdf
from permohonan.tampilan import (
    baca_nama_perusahaan,
    baca_warna_primer,
    baca_warna_sekunder,
    tanda_tangan_email,
)
from permohonan.tests import buat_data_master, data_pengajuan

from .test_email import KoneksiPalsu, _atur_smtp
from .tests import buat_akun

User = get_user_model()

NAMA_BARU = "Contoh Corp"

DATA_TAMPILAN = {
    "warna_primer": "#112233",
    "warna_sekunder": "#aabbcc",
    "nama_perusahaan": NAMA_BARU,
}


def _atur_nama(nama=NAMA_BARU):
    PengaturanSistem.objects.update_or_create(
        kunci="nama_perusahaan", defaults={"nilai": nama}
    )


class UjiAksesTampilan(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="rahasia-kuat-123"
        )
        self.hse = buat_akun("hseuser", Pengguna.Peran.HSE)

    def test_hse_403_buka_pengaturan_tampilan(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.get(reverse("pengaturan-tampilan"))
        self.assertEqual(tanggapan.status_code, 403)

    def test_hse_403_simpan_pengaturan_tampilan(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.post(
            reverse("pengaturan-tampilan"), DATA_TAMPILAN
        )
        self.assertEqual(tanggapan.status_code, 403)
        self.assertFalse(
            PengaturanSistem.objects.filter(kunci="warna_primer").exists()
        )
        self.assertFalse(
            PengaturanSistem.objects.filter(kunci="nama_perusahaan").exists()
        )

    def test_tanpa_login_dialihkan(self):
        tanggapan = self.client.get(reverse("pengaturan-tampilan"))
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/masuk/", tanggapan.url)

    def test_tautan_sidebar_hanya_untuk_superuser(self):
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertNotContains(tanggapan, "pengaturan-tampilan")
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, "pengaturan-tampilan")

    def test_superuser_bisa_buka_dan_melihat_nilai_bawaan(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("pengaturan-tampilan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, 'value="#0b3d5c"')
        self.assertContains(tanggapan, 'value="#f2b705"')
        self.assertContains(tanggapan, 'value="ExpertPath Indonesia"')
        self.assertContains(tanggapan, 'type="color"')

    def test_warna_tidak_valid_ditolak(self):
        self.client.force_login(self.admin)
        for warna_buruk in ("merah", "#12345", "#gggggg", "123456"):
            tanggapan = self.client.post(
                reverse("pengaturan-tampilan"),
                {
                    "warna_primer": warna_buruk,
                    "warna_sekunder": "#aabbcc",
                    "nama_perusahaan": NAMA_BARU,
                },
            )
            self.assertEqual(tanggapan.status_code, 200)
            self.assertContains(tanggapan, "kode hex")
        self.assertFalse(
            PengaturanSistem.objects.filter(kunci="warna_primer").exists()
        )

    def test_nama_kosong_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengaturan-tampilan"),
            {
                "warna_primer": "#112233",
                "warna_sekunder": "#aabbcc",
                "nama_perusahaan": "   ",
            },
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertFalse(
            PengaturanSistem.objects.filter(
                kunci="nama_perusahaan"
            ).exists()
        )

    def test_nama_dengan_html_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengaturan-tampilan"),
            {
                "warna_primer": "#112233",
                "warna_sekunder": "#aabbcc",
                "nama_perusahaan": "<b>Corp</b>",
            },
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "tidak boleh mengandung")
        self.assertFalse(
            PengaturanSistem.objects.filter(
                kunci="nama_perusahaan"
            ).exists()
        )

    def test_warna_valid_disimpan_dan_dirender(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengaturan-tampilan"),
            {
                "warna_primer": "#AABBCC",
                "warna_sekunder": "#112233",
                "nama_perusahaan": NAMA_BARU,
            },
            follow=True,
        )
        self.assertContains(tanggapan, "Pengaturan tampilan disimpan.")
        # Hex dinormalisasi ke huruf kecil.
        self.assertEqual(baca_warna_primer(), "#aabbcc")
        self.assertEqual(baca_warna_sekunder(), "#112233")
        self.assertEqual(baca_nama_perusahaan(), NAMA_BARU)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, "--warna-primer:#aabbcc;")
        self.assertContains(tanggapan, "--warna-sekunder:#112233;")

    def test_nama_baru_mengganti_semua_label_nama_lama(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("pengaturan-tampilan"), DATA_TAMPILAN)
        # Konsol (beranda): merek, judul, footer.
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, NAMA_BARU)
        self.assertNotContains(tanggapan, "ExpertPath Indonesia")
        # Halaman masuk: merek + judul (diuji tanpa login — pengguna
        # yang sudah login dialihkan dari /masuk/ ke beranda).
        self.client.logout()
        tanggapan = self.client.get(reverse("masuk"))
        self.assertContains(tanggapan, NAMA_BARU)
        self.assertNotContains(tanggapan, "ExpertPath Indonesia")
        # Halaman publik pengajuan: merek, judul, footer.
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, NAMA_BARU)
        self.assertNotContains(tanggapan, "ExpertPath Indonesia")

    def test_bawaan_tanpa_pengaturan_tersimpan(self):
        """Tanpa baris pengaturan: navy/kuning + nama bawaan."""
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, "--warna-primer:#0b3d5c;")
        self.assertContains(tanggapan, "--warna-sekunder:#f2b705;")
        self.assertContains(tanggapan, "ExpertPath Indonesia")
        self.client.logout()
        tanggapan = self.client.get(reverse("masuk"))
        self.assertContains(tanggapan, "ExpertPath Indonesia")

    def test_nilai_tersimpan_tidak_valid_pakai_bawaan(self):
        PengaturanSistem.objects.create(
            kunci="warna_primer", nilai="bukan-warna"
        )
        PengaturanSistem.objects.create(
            kunci="warna_sekunder", nilai="#12"
        )
        PengaturanSistem.objects.create(
            kunci="nama_perusahaan", nilai="   "
        )
        self.assertEqual(baca_warna_primer(), "#0b3d5c")
        self.assertEqual(baca_warna_sekunder(), "#f2b705")
        self.assertEqual(baca_nama_perusahaan(), "ExpertPath Indonesia")
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, "--warna-primer:#0b3d5c;")
        self.assertContains(tanggapan, "ExpertPath Indonesia")

    def test_ubah_pengaturan_umum_warna_tidak_valid_ditolak(self):
        """Jalur edit per-kunci (Pengaturan Sistem) ikut tervalidasi."""
        PengaturanSistem.objects.create(
            kunci="warna_primer", nilai="#0b3d5c"
        )
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengaturan-ubah", kwargs={"pk": "warna_primer"}),
            {"nilai": "bukan-hex", "deskripsi": ""},
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "kode hex")
        self.assertEqual(
            PengaturanSistem.objects.get(kunci="warna_primer").nilai,
            "#0b3d5c",
        )


class UjiTampilanEmailPdf(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="rahasia-kuat-123"
        )

    def test_tanda_tangan_email_memakai_nama_baru(self):
        self.assertIn("ExpertPath Indonesia", tanda_tangan_email())
        _atur_nama()
        self.assertIn(NAMA_BARU, tanda_tangan_email())
        self.assertNotIn("ExpertPath Indonesia", tanda_tangan_email())

    def test_email_uji_memakai_nama_baru(self):
        """Subjek + isi + nama tampil pengirim email uji (SMTP palsu)."""
        _atur_nama()
        _atur_smtp()
        koneksi = KoneksiPalsu()
        with patch(
            "permohonan.pengaturan_email.get_connection",
            return_value=koneksi,
        ):
            from permohonan.pengaturan_email import kirim_email_uji

            berhasil, _ = kirim_email_uji("uji@expertpath.id")
        self.assertTrue(berhasil)
        self.assertEqual(len(koneksi.terkirim), 1)
        pesan = koneksi.terkirim[0]
        self.assertEqual(pesan.subject, f"Uji Email — {NAMA_BARU}")
        self.assertIn(NAMA_BARU, pesan.body)
        self.assertNotIn("ExpertPath Indonesia", pesan.body)
        self.assertNotIn("ExpertPath Indonesia", pesan.subject)
        self.assertEqual(
            pesan.from_email, f'"{NAMA_BARU}" <ptw@expertpath.id>'
        )

    def test_kirim_email_memakai_nama_tampil_pengirim(self):
        _atur_nama()
        _atur_smtp()
        koneksi = KoneksiPalsu()
        with patch(
            "permohonan.pengaturan_email.get_connection",
            return_value=koneksi,
        ):
            hasil = _kirim_email("penerima@expertpath.id", "Subjek", "Isi")
        self.assertTrue(hasil)
        self.assertEqual(
            koneksi.terkirim[0].from_email,
            f'"{NAMA_BARU}" <ptw@expertpath.id>',
        )

    def test_nama_perusahaan_pdf_memakai_nama_baru(self):
        self.assertEqual(
            nama_perusahaan_pdf(), "ExpertPath Indonesia"
        )
        _atur_nama()
        self.assertEqual(nama_perusahaan_pdf(), NAMA_BARU)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiEmailPengajuanNamaBaru(TestCase):
    """Email alur kerja (persetujuan + pemberitahuan) memakai nama baru."""

    def setUp(self):
        self.m = buat_data_master()
        _atur_nama()

    def test_kedua_email_pengajuan_memakai_nama_baru(self):
        ajukan_permohonan(data_pengajuan(self.m))
        self.assertEqual(len(mail.outbox), 2)
        for pesan in mail.outbox:
            self.assertIn(NAMA_BARU, pesan.body)
            self.assertNotIn("ExpertPath Indonesia", pesan.body)
