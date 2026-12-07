"""Uji sakelar tema gelap/terang dan layout vertical floating Konsol."""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from permohonan.models import Pengguna

from .tests import buat_akun

User = get_user_model()


class UjiTema(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="aries", email="aries@expertpath.id", password="<redacted>"
        )
        self.hse = buat_akun("hseuser", Pengguna.Peran.HSE)

    def test_tombol_tema_di_kiri_nama_pengguna(self):
        """Tombol tema ada di footer sidebar, sebelum (di kiri) nama pengguna."""
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertEqual(tanggapan.status_code, 200)
        isi = tanggapan.content.decode("utf-8")
        self.assertIn('id="tombol-tema"', isi)
        self.assertIn('data-url-tema="/konsol/tema/"', isi)
        # Nama pengguna juga tampil di footer sidebar; periksa urutan di
        # dalam <aside> sidebar saja.
        bilah = isi[isi.index("<aside") : isi.index("</aside>")]
        self.assertLess(bilah.index("tombol-tema"), bilah.index("hseuser"))

    def test_tanpa_bar_atas_horizontal(self):
        """Tidak ada lagi bar atas horizontal di Konsol: tombol tema,
        nama pengguna, dan tombol Keluar semuanya di dalam sidebar."""
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        isi = tanggapan.content.decode("utf-8")
        self.assertNotIn("<header", isi)
        bilah = isi[isi.index("<aside") : isi.index("</aside>")]
        self.assertIn('id="tombol-tema"', bilah)
        self.assertIn("hseuser", bilah)
        self.assertIn("Keluar", bilah)
        self.assertIn('action="/keluar/"', bilah)

    def test_layout_vertical_tanpa_folded_hover(self):
        """Sidebar vertikal mengambang, folded-hover sudah dilepas
        (pilihan Aries, head 67b652e: data-bs-navbar-position vertical,
        tanpa data-bs-sidebar folded-hover)."""
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, 'data-bs-navbar-position="vertical"')
        self.assertContains(tanggapan, 'data-bs-navbar-style="floating"')
        self.assertContains(tanggapan, "navbar-floating")
        self.assertNotContains(tanggapan, "navbar-folded-hover")
        self.assertNotContains(tanggapan, 'data-bs-sidebar="folded-hover"')

    def test_tema_terang_bawaan(self):
        """Tanpa preferensi tersimpan, Konsol memakai tema terang."""
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, 'data-bs-theme="light"')

    def test_simpan_tema_gelap_ke_pengguna(self):
        """POST tema gelap tersimpan ke Pengguna; halaman berikut gelap."""
        self.client.force_login(self.hse)
        tanggapan = self.client.post(
            reverse("tema"),
            data=json.dumps({"tema": "gelap"}),
            content_type="application/json",
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(tanggapan.json()["tema"], "gelap")
        profil = Pengguna.objects.get(username="hseuser")
        self.assertEqual(profil.tema, Pengguna.Tema.GELAP)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, 'data-bs-theme="dark"')
        self.assertContains(
            tanggapan, 'localStorage.setItem("tabler-theme","dark")'
        )

    def test_simpan_tema_tidak_valid_ditolak(self):
        self.client.force_login(self.hse)
        tanggapan = self.client.post(
            reverse("tema"),
            data=json.dumps({"tema": "ungu"}),
            content_type="application/json",
        )
        self.assertEqual(tanggapan.status_code, 400)
        profil = Pengguna.objects.get(username="hseuser")
        self.assertEqual(profil.tema, Pengguna.Tema.TERANG)

    def test_simpan_tema_tanpa_login_dialihkan(self):
        tanggapan = self.client.post(
            reverse("tema"),
            data=json.dumps({"tema": "gelap"}),
            content_type="application/json",
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/masuk/", tanggapan.url)

    def test_tema_server_menang_atas_peramban(self):
        """Tema tersimpan di server dirender + disinkron ke localStorage."""
        profil = Pengguna.objects.get(username="hseuser")
        profil.tema = Pengguna.Tema.GELAP
        profil.save(update_fields=["tema"])
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, 'data-bs-theme="dark"')
        self.assertContains(
            tanggapan, 'localStorage.setItem("tabler-theme","dark")'
        )

    def test_superuser_tanpa_pengguna_disimpan_di_sesi(self):
        """Superuser tanpa baris Pengguna: tema disimpan di sesi server."""
        self.client.force_login(self.admin)
        tanggapan = self.client.post(
            reverse("tema"),
            data=json.dumps({"tema": "gelap"}),
            content_type="application/json",
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(self.client.session.get("tema"), "gelap")
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, 'data-bs-theme="dark"')

    def test_ambil_tema_tersimpan(self):
        self.client.force_login(self.hse)
        tanggapan = self.client.get(reverse("tema"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(tanggapan.json()["tema"], "terang")
