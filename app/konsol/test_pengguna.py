"""Uji Tambah Pengguna: buat akun + tautkan superuser ke Karyawan."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from data_master.models import Departemen, Karyawan
from konsol.tests import buat_akun
from permohonan.models import Pengguna

User = get_user_model()


def buat_karyawan(nama, email):
    departemen, _ = Departemen.objects.get_or_create(
        kode_departemen="IT", defaults={"nama_departemen": "Teknologi Informasi"}
    )
    return Karyawan.objects.create(
        nama_karyawan=nama, email=email, departemen=departemen
    )


class UjiTambahPengguna(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries",
            email="aries@expertpath.id",
            password="rahasia-kuat-123",
        )
        self.hse = buat_akun("hseuser", Pengguna.Peran.HSE)
        self.karyawan_baru = buat_karyawan("Budi Baru", "budi@expertpath.id")

    def _data_baru(self, **ubah):
        data = {
            "aksi": "baru",
            "karyawan": str(self.karyawan_baru.pk),
            "username": "budi",
            "peran": Pengguna.Peran.HSE,
            "kata_sandi": "rahasia-kuat-123",
            "konfirmasi_kata_sandi": "rahasia-kuat-123",
        }
        data.update(ubah)
        return data

    def test_tanpa_login_dialihkan(self):
        tanggapan = self.client.get(reverse("pengguna-tambah"))
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/masuk/", tanggapan.url)

    def test_hse_403_get_dan_post(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.get(reverse("pengguna-tambah"))
        self.assertEqual(tanggapan.status_code, 403)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"), self._data_baru()
        )
        self.assertEqual(tanggapan.status_code, 403)
        self.assertFalse(User.objects.filter(username="budi").exists())

    def test_superuser_bisa_buka_halaman(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("pengguna-tambah"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Akun Baru")
        self.assertContains(tanggapan, "Tautkan Akun Login")

    def test_buat_akun_berhasil(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"), self._data_baru()
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(tanggapan.url, reverse("pengguna"))
        auth = User.objects.get(username="budi")
        self.assertTrue(auth.check_password("rahasia-kuat-123"))
        self.assertFalse(auth.is_superuser)
        self.assertEqual(auth.email, "budi@expertpath.id")
        pengguna = Pengguna.objects.get(username="budi")
        self.assertEqual(pengguna.karyawan, self.karyawan_baru)
        self.assertEqual(pengguna.peran, Pengguna.Peran.HSE)
        self.assertEqual(pengguna.sumber_login, Pengguna.SumberLogin.LOKAL)
        # Nama/email dibaca dari Karyawan, bukan disimpan di Pengguna.
        self.assertEqual(pengguna.nama, "Budi Baru")
        self.assertEqual(pengguna.email, "budi@expertpath.id")
        daftar = self.client.get(reverse("pengguna"))
        self.assertContains(daftar, "budi")
        self.assertContains(daftar, "Budi Baru")

    def test_admin_pengguna_bukan_superuser(self):
        """Aturan eksplisit: peran ADMIN != superuser Django."""
        self.client.force_login(self.admin)
        self.client.post(
            reverse("pengguna-tambah"),
            self._data_baru(peran=Pengguna.Peran.ADMIN),
        )
        admin_baru = User.objects.get(username="budi")
        self.assertFalse(admin_baru.is_superuser)
        # Ia boleh kelola master, tetapi tidak boleh kelola pengguna.
        self.client.force_login(admin_baru)
        self.client.raise_request_exception = False
        tanggapan = self.client.get(reverse("pengguna"))
        self.assertEqual(tanggapan.status_code, 403)

    def test_karyawan_berakun_tidak_bisa_dipilih(self):
        karyawan_lama = Karyawan.objects.get(
            email="hseuser@expertpath.id"
        )
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("pengguna-tambah"))
        # Karyawan berakun tidak ada di pilihan kedua formulir
        # (value="1" saja tidak cukup sebagai bukti: pk 1 juga dipakai
        # auth.User aries di formulir tautkan — cek queryset langsung).
        self.assertNotIn(
            karyawan_lama,
            tanggapan.context["form_baru"].fields["karyawan"].queryset,
        )
        self.assertNotIn(
            karyawan_lama,
            tanggapan.context["form_tautkan"].fields["karyawan"].queryset,
        )
        tanggapan = self.client.post(
            reverse("pengguna-tambah"),
            self._data_baru(karyawan=str(karyawan_lama.pk)),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(Pengguna.objects.count(), 1)

    def test_username_duplikat_ditolak(self):
        User.objects.create_user(
            username="duplikat", password="rahasia-kuat-123"
        )
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"), self._data_baru(username="duplikat")
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Username sudah dipakai.")
        self.assertFalse(Pengguna.objects.filter(username="duplikat").exists())
        self.assertEqual(Pengguna.objects.count(), 1)

    def test_username_pengguna_duplikat_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"), self._data_baru(username="hseuser")
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Username sudah dipakai.")
        self.assertEqual(Pengguna.objects.count(), 1)

    def test_kata_sandi_tidak_cocok_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"),
            self._data_baru(konfirmasi_kata_sandi="beda-kuat-123"),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "tidak cocok")
        self.assertFalse(User.objects.filter(username="budi").exists())
        self.assertFalse(Pengguna.objects.filter(username="budi").exists())

    def test_kata_sandi_terlalu_pendek_ditolak(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"),
            self._data_baru(
                kata_sandi="pendek1", konfirmasi_kata_sandi="pendek1"
            ),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertFalse(User.objects.filter(username="budi").exists())
        self.assertFalse(Pengguna.objects.filter(username="budi").exists())

    def test_tautkan_superuser_yang_sudah_ada(self):
        super2 = User.objects.create_superuser(
            username="super2",
            email="super2@expertpath.id",
            password="rahasia-kuat-123",
        )
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"),
            {
                "aksi": "tautkan",
                "pengguna_auth": str(super2.pk),
                "karyawan": str(self.karyawan_baru.pk),
                "peran": Pengguna.Peran.ADMIN,
            },
        )
        self.assertEqual(tanggapan.status_code, 302)
        pengguna = Pengguna.objects.get(username="super2")
        self.assertEqual(pengguna.karyawan, self.karyawan_baru)
        self.assertEqual(pengguna.peran, Pengguna.Peran.ADMIN)
        # auth.User tidak disentuh: sandi dan superuser tetap.
        super2.refresh_from_db()
        self.assertTrue(super2.check_password("rahasia-kuat-123"))
        self.assertTrue(super2.is_superuser)
        daftar = self.client.get(reverse("pengguna"))
        self.assertContains(daftar, "super2")

    def test_tautkan_karyawan_berakun_ditolak(self):
        karyawan_lama = Karyawan.objects.get(
            email="hseuser@expertpath.id"
        )
        auth_baru = User.objects.create_user(
            username="bebas", password="rahasia-kuat-123"
        )
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("pengguna-tambah"),
            {
                "aksi": "tautkan",
                "pengguna_auth": str(auth_baru.pk),
                "karyawan": str(karyawan_lama.pk),
                "peran": Pengguna.Peran.HSE,
            },
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(Pengguna.objects.count(), 1)

    def test_tautkan_hanya_superuser(self):
        super2 = User.objects.create_superuser(
            username="super2",
            email="super2@expertpath.id",
            password="rahasia-kuat-123",
        )
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.post(
            reverse("pengguna-tambah"),
            {
                "aksi": "tautkan",
                "pengguna_auth": str(super2.pk),
                "karyawan": str(self.karyawan_baru.pk),
                "peran": Pengguna.Peran.HSE,
            },
        )
        self.assertEqual(tanggapan.status_code, 403)
        self.assertFalse(Pengguna.objects.filter(username="super2").exists())

    def test_daftar_karyawan_tampilkan_akun(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(
            reverse("master-daftar", kwargs={"master": "karyawan"})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Akun")
        self.assertContains(tanggapan, "hseuser (HSE)")

    def test_teks_daftar_pengguna_diperbaiki(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("pengguna"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Tambah Pengguna")
        self.assertContains(tanggapan, "tidak tampil di daftar ini")
