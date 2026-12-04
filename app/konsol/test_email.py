"""Uji Pengaturan Email SMTP: hak akses admin, sandi, validasi, uji kirim."""

import smtplib
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from permohonan.alur_kerja import _kirim_email
from permohonan.models import PengaturanSistem, Pengguna
from permohonan.pengaturan_email import (
    baca_pengaturan_email,
    dekripsi_sandi,
    enkripsi_sandi,
    kirim_email_uji,
    simpan_pengaturan_email,
)

from .tests import buat_akun

User = get_user_model()

SANDI_UJI = "rahasia-smtp-uji"

DATA_FORM = {
    "aktif": "on",
    "host": "mail.expertpath.id",
    "port": "587",
    "pengguna": "ptw@expertpath.id",
    "gunakan_tls": "on",
    "pengirim": "ptw@expertpath.id",
    "balas_ke": "",
}


class KoneksiPalsu:
    """Koneksi SMTP palsu untuk uji — tidak menyentuh jaringan."""

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.terkirim = []
        self.gagal_dengan = None

    def send_messages(self, pesan_list):
        if self.gagal_dengan is not None:
            raise self.gagal_dengan
        self.terkirim.extend(pesan_list)
        return len(pesan_list)


def _atur_smtp(sandi=SANDI_UJI):
    data = {
        "aktif": True,
        "host": "mail.expertpath.id",
        "port": 587,
        "pengguna": "ptw@expertpath.id",
        "sandi": sandi,
        "gunakan_tls": True,
        "gunakan_ssl": False,
        "pengirim": "ptw@expertpath.id",
        "balas_ke": "",
    }
    simpan_pengaturan_email(data, diubah_oleh="aries")
    return data


class UjiEnkripsiSandi(TestCase):
    def test_bolak_balik(self):
        token = enkripsi_sandi(SANDI_UJI)
        self.assertTrue(token.startswith("fernet:"))
        self.assertEqual(dekripsi_sandi(token), SANDI_UJI)

    def test_nilai_mentah_tidak_pernah_dibaca(self):
        # Bila ada yang menyimpan sandi mentah, ia dianggap tidak ada.
        self.assertEqual(dekripsi_sandi(SANDI_UJI), "")
        self.assertEqual(dekripsi_sandi(""), "")

    def test_token_rusak_mengembalikan_kosong(self):
        self.assertEqual(dekripsi_sandi("fernet:bukan-token-valid"), "")


class UjiHakAksesEmail(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="rahasia-kuat-123"
        )
        self.hse = buat_akun("hseuser", Pengguna.Peran.HSE)

    def test_hse_403_halaman_pengaturan_email(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        self.assertEqual(
            self.client.get(reverse("pengaturan-email")).status_code, 403
        )

    def test_hse_403_simpan_pengaturan_email(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.post(
            reverse("pengaturan-email"), {**DATA_FORM, "sandi": SANDI_UJI}
        )
        self.assertEqual(tanggapan.status_code, 403)
        self.assertFalse(
            PengaturanSistem.objects.filter(kunci="email_host").exists()
        )

    def test_hse_403_uji_email(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.post(
            reverse("pengaturan-email-uji"),
            {"penerima": "uji@expertpath.id"},
        )
        self.assertEqual(tanggapan.status_code, 403)

    def test_tanpa_login_dialihkan(self):
        tanggapan = self.client.get(reverse("pengaturan-email"))
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/masuk/", tanggapan.url)

    def test_superuser_bisa_buka(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("pengaturan-email"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Pengaturan Email")

    def test_tautan_hanya_untuk_superuser(self):
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertNotContains(tanggapan, "pengaturan-email")
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, "pengaturan-email")


class UjiSimpanPengaturanEmail(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="rahasia-kuat-123"
        )
        self.client.force_login(self.admin)

    def test_simpan_menyimpan_semua_field(self):
        tanggapan = self.client.post(
            reverse("pengaturan-email"), {**DATA_FORM, "sandi": SANDI_UJI}
        )
        self.assertEqual(tanggapan.status_code, 302)
        cfg = baca_pengaturan_email()
        self.assertTrue(cfg["aktif"])
        self.assertEqual(cfg["host"], "mail.expertpath.id")
        self.assertEqual(cfg["port"], 587)
        self.assertEqual(cfg["pengguna"], "ptw@expertpath.id")
        self.assertTrue(cfg["gunakan_tls"])
        self.assertFalse(cfg["gunakan_ssl"])
        self.assertEqual(cfg["sandi"], SANDI_UJI)
        self.assertTrue(cfg["sandi_terisi"])

    def test_sandi_kosong_berarti_pertahankan(self):
        _atur_smtp(sandi="sandi-lama-uji")
        tanggapan = self.client.post(
            reverse("pengaturan-email"), {**DATA_FORM, "sandi": ""}
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(baca_pengaturan_email()["sandi"], "sandi-lama-uji")

    def test_sandi_baru_menggantikan_yang_lama(self):
        _atur_smtp(sandi="sandi-lama-uji")
        tanggapan = self.client.post(
            reverse("pengaturan-email"), {**DATA_FORM, "sandi": "sandi-baru-uji"}
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(baca_pengaturan_email()["sandi"], "sandi-baru-uji")

    def test_sandi_tidak_pernah_dirender(self):
        _atur_smtp()
        tanggapan = self.client.get(reverse("pengaturan-email"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertNotContains(tanggapan, SANDI_UJI)
        self.assertNotContains(tanggapan, "fernet:")

    def test_tls_dan_ssl_tidak_boleh_bersamaan(self):
        _atur_smtp()
        tanggapan = self.client.post(
            reverse("pengaturan-email"),
            {**DATA_FORM, "sandi": "", "gunakan_tls": "on", "gunakan_ssl": "on"},
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "tidak boleh aktif bersamaan")
        cfg = baca_pengaturan_email()
        self.assertTrue(cfg["gunakan_tls"])
        self.assertFalse(cfg["gunakan_ssl"])

    def test_host_wajib_bila_smtp_aktif(self):
        tanggapan = self.client.post(
            reverse("pengaturan-email"), {**DATA_FORM, "host": "", "sandi": ""}
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "wajib diisi")
        self.assertFalse(
            PengaturanSistem.objects.filter(kunci="email_host").exists()
        )

    def test_port_di_luar_rentang_ditolak(self):
        tanggapan = self.client.post(
            reverse("pengaturan-email"), {**DATA_FORM, "port": "70000", "sandi": ""}
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertFalse(
            PengaturanSistem.objects.filter(kunci="email_host").exists()
        )

    def test_sandi_tidak_tampil_di_daftar_pengaturan_umum(self):
        _atur_smtp()
        tanggapan = self.client.get(reverse("pengaturan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertNotContains(tanggapan, "email_sandi")

    def test_ubah_pengaturan_umum_sandi_dialihkan(self):
        tanggapan = self.client.get(
            reverse("pengaturan-ubah", kwargs={"pk": "email_sandi"})
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/konsol/pengaturan-email/", tanggapan.url)


class UjiKirimEmailUji(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="rahasia-kuat-123"
        )
        self.client.force_login(self.admin)

    def test_tanpa_konfigurasi_gagal_dengan_pesan_jelas(self):
        berhasil, pesan = kirim_email_uji("uji@expertpath.id")
        self.assertFalse(berhasil)
        self.assertIn("belum dikonfigurasi", pesan)

    def test_uji_berhasil_dengan_smtp_palsu(self):
        _atur_smtp()
        koneksi = KoneksiPalsu()
        with patch(
            "permohonan.pengaturan_email.get_connection",
            return_value=koneksi,
        ) as tiruan:
            tanggapan = self.client.post(
                reverse("pengaturan-email-uji"),
                {"penerima": "uji@expertpath.id"},
                follow=True,
            )
        self.assertContains(tanggapan, "Email uji terkirim ke uji@expertpath.id")
        self.assertEqual(len(koneksi.terkirim), 1)
        self.assertEqual(koneksi.terkirim[0].to, ["uji@expertpath.id"])
        # Koneksi dibangun dari parameter tersimpan.
        _, kwargs = tiruan.call_args
        self.assertEqual(kwargs["host"], "mail.expertpath.id")
        self.assertEqual(kwargs["port"], 587)
        self.assertEqual(kwargs["username"], "ptw@expertpath.id")
        self.assertEqual(kwargs["password"], SANDI_UJI)

    def test_uji_gagal_menampilkan_error_tanpa_sandi(self):
        _atur_smtp()
        koneksi = KoneksiPalsu()
        koneksi.gagal_dengan = smtplib.SMTPException(
            f"550 Relay denied untuk {SANDI_UJI}"
        )
        with patch(
            "permohonan.pengaturan_email.get_connection",
            return_value=koneksi,
        ):
            tanggapan = self.client.post(
                reverse("pengaturan-email-uji"),
                {"penerima": "uji@expertpath.id"},
                follow=True,
            )
        self.assertContains(tanggapan, "Gagal mengirim email uji")
        self.assertNotContains(tanggapan, SANDI_UJI)

    def test_uji_kedua_cepat_dibatasi(self):
        _atur_smtp()
        koneksi = KoneksiPalsu()
        with patch(
            "permohonan.pengaturan_email.get_connection",
            return_value=koneksi,
        ):
            self.client.post(
                reverse("pengaturan-email-uji"),
                {"penerima": "uji@expertpath.id"},
                follow=True,
            )
            tanggapan = self.client.post(
                reverse("pengaturan-email-uji"),
                {"penerima": "uji2@expertpath.id"},
                follow=True,
            )
        self.assertContains(tanggapan, "Tunggu sebentar")
        self.assertEqual(len(koneksi.terkirim), 1)

    def test_penerima_tidak_valid_ditolak(self):
        _atur_smtp()
        tanggapan = self.client.post(
            reverse("pengaturan-email-uji"),
            {"penerima": "bukan-email"},
            follow=True,
        )
        self.assertContains(tanggapan, "alamat email penerima yang valid")


class UjiPengirimanMemakaiPengaturan(TestCase):
    def test_kirim_email_memakai_smtp_tersimpan(self):
        _atur_smtp()
        koneksi = KoneksiPalsu()
        with patch(
            "permohonan.pengaturan_email.get_connection",
            return_value=koneksi,
        ) as tiruan:
            hasil = _kirim_email("penerima@expertpath.id", "Subjek", "Isi")
        self.assertTrue(hasil)
        self.assertEqual(len(koneksi.terkirim), 1)
        _, kwargs = tiruan.call_args
        self.assertEqual(kwargs["host"], "mail.expertpath.id")
        self.assertEqual(kwargs["port"], 587)
        self.assertEqual(kwargs["password"], SANDI_UJI)
        self.assertTrue(kwargs["use_tls"])
        self.assertFalse(kwargs["use_ssl"])

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_tanpa_konfigurasi_pakai_backend_bawaan(self):
        hasil = _kirim_email("penerima@expertpath.id", "Subjek", "Isi")
        self.assertTrue(hasil)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["penerima@expertpath.id"])
