"""Uji Konsol Admin: login wajib, dan batas hak ditegakkan di server."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from data_master.models import Departemen, Gedung, Karyawan
from permohonan.models import Pengguna

User = get_user_model()


def buat_akun(username, peran):
    """Buat auth User + Karyawan + Pengguna dengan peran tertentu."""
    departemen, _ = Departemen.objects.get_or_create(
        kode_departemen="IT", defaults={"nama_departemen": "Teknologi Informasi"}
    )
    karyawan = Karyawan.objects.create(
        nama_karyawan=username.capitalize(),
        email=f"{username}@expertpath.id",
        departemen=departemen,
    )
    user = User.objects.create_user(username=username, password="rahasia-kuat-123")
    Pengguna.objects.create(
        username=username, karyawan=karyawan, peran=peran
    )
    return user


class UjiKonsol(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="rahasia-kuat-123"
        )
        self.hse = buat_akun("hseuser", Pengguna.Peran.HSE)
        self.pengawas = buat_akun("pengawas", Pengguna.Peran.PENGAWAS)

    def test_tanpa_login_dialihkan_ke_masuk(self):
        tanggapan = self.client.get(reverse("beranda"))
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/masuk/", tanggapan.url)

    def test_superuser_bisa_buka_beranda(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "ExpertPath Indonesia")

    def test_hse_tidak_boleh_buka_pengguna(self):
        self.client.force_login(self.hse)
        self.client.raise_request_exception = False
        tanggapan = self.client.get(reverse("pengguna"))
        self.assertEqual(tanggapan.status_code, 403)

    def test_superuser_boleh_buka_pengguna(self):
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("pengguna"))
        self.assertEqual(tanggapan.status_code, 200)

    def test_hse_boleh_tambah_gedung(self):
        self.client.force_login(self.hse)
        tanggapan = self.client.post(
            reverse("master-tambah", kwargs={"master": "gedung"}),
            {"kode_gedung": "GDG-01", "nama_gedung": "Gedung 1", "alamat": "", "urutan": 1, "aktif": "on"},
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertTrue(Gedung.objects.filter(kode_gedung="GDG-01").exists())

    def test_pengawas_tidak_boleh_tambah_gedung(self):
        self.client.force_login(self.pengawas)
        self.client.raise_request_exception = False
        tanggapan = self.client.post(
            reverse("master-tambah", kwargs={"master": "gedung"}),
            {"kode_gedung": "GDG-02", "nama_gedung": "Gedung 2", "alamat": "", "urutan": 2, "aktif": "on"},
        )
        self.assertEqual(tanggapan.status_code, 403)
        self.assertFalse(Gedung.objects.filter(kode_gedung="GDG-02").exists())

    def test_halaman_masuk_memuat(self):
        tanggapan = self.client.get(reverse("masuk"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "ExpertPath Indonesia")
