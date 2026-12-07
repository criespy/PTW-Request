"""Uji logo perusahaan: unggah/hapus di Pengaturan Tampilan (superuser)."""

import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from permohonan.models import PengaturanSistem, Pengguna
from permohonan.tampilan import baca_logo_perusahaan

from .tests import buat_akun

User = get_user_model()

MEDIA_UJI = tempfile.mkdtemp(prefix="media-logo-uji-")

# PNG 1x1 piksel (valid) — cukup untuk validasi tanda awal + render <img>.
PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
    b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)
JPG_PALSU = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x02\x00\x00\x01\x00\x01\x00\x00"
WEBP_PALSU = b"RIFF\x24\x00\x00\x00WEBPVP8 \x10\x00\x00\x00\x00\x00\x00\x00\x00\x00"
SVG_CONTOH = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
TEKS_BUKAN_GAMBAR = b"ini bukan gambar"


def _berkas(nama, isi):
    return SimpleUploadedFile(nama, isi, content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_UJI)
class UjiLogo(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="x"
        )
        self.hse = buat_akun("hseuser", Pengguna.Peran.HSE)

    def _unggah(self, nama="logo.png", isi=PNG_1X1):
        return self.client.post(
            reverse("pengaturan-tampilan"),
            {"aksi": "unggah-logo", "logo": _berkas(nama, isi)},
        )

    def test_belum_ada_logo_404(self):
        tanggapan = self.client.get(reverse("logo-perusahaan"))
        self.assertEqual(tanggapan.status_code, 404)

    def test_unggah_png_superuser_tampil_di_sidebar_dan_masuk(self):
        self.client.force_login(self.admin)
        tanggapan = self._unggah()
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(baca_logo_perusahaan(), "logo/logo.png")
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, '<img src="/logo-perusahaan/"')
        self.assertContains(tanggapan, 'alt="ExpertPath Indonesia"')
        self.client.logout()
        tanggapan = self.client.get(reverse("masuk"))
        self.assertContains(tanggapan, '<img src="/logo-perusahaan/"')

    def test_logo_dilayani_anonim(self):
        self.client.force_login(self.admin)
        self._unggah()
        self.client.logout()
        tanggapan = self.client.get(reverse("logo-perusahaan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(tanggapan["Content-Type"], "image/png")
        self.assertEqual(b"".join(tanggapan.streaming_content), PNG_1X1)

    def test_unggah_ulang_menimpa_dan_menghapus_yang_lama(self):
        self.client.force_login(self.admin)
        self._unggah("logo.png", PNG_1X1)
        self._unggah("logo.jpg", JPG_PALSU)
        self.assertEqual(baca_logo_perusahaan(), "logo/logo.jpg")
        import os

        self.assertFalse(os.path.exists(f"{MEDIA_UJI}/logo/logo.png"))
        self.assertTrue(os.path.exists(f"{MEDIA_UJI}/logo/logo.jpg"))

    def test_svg_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self._unggah("logo.svg", SVG_CONTOH)
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "SVG tidak diterima")
        self.assertEqual(baca_logo_perusahaan(), "")

    def test_berkas_teks_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self._unggah("logo.png", TEKS_BUKAN_GAMBAR)
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "bukan gambar")
        self.assertEqual(baca_logo_perusahaan(), "")

    def test_terlalu_besar_ditolak(self):
        self.client.force_login(self.admin)
        besar = PNG_1X1 + b"\x00" * (2_000_000 + 1)
        tanggapan = self._unggah("logo.png", besar)
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "maks. 2 MB")
        self.assertEqual(baca_logo_perusahaan(), "")

    def test_hse_403_unggah_dan_hapus(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self._unggah()
        self.assertEqual(tanggapan.status_code, 403)
        tanggapan = self.client.post(
            reverse("pengaturan-tampilan"), {"aksi": "hapus-logo"}
        )
        self.assertEqual(tanggapan.status_code, 403)

    def test_hapus_logo_kembali_ke_ep(self):
        self.client.force_login(self.admin)
        self._unggah()
        tanggapan = self.client.post(
            reverse("pengaturan-tampilan"), {"aksi": "hapus-logo"}
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(baca_logo_perusahaan(), "")
        self.assertFalse(
            PengaturanSistem.objects.get(kunci="logo_perusahaan").nilai
        )
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, "merek-kotak")

    def test_logo_tampil_di_halaman_publik(self):
        self.client.force_login(self.admin)
        self._unggah()
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertContains(tanggapan, '<img src="/logo-perusahaan/"')
