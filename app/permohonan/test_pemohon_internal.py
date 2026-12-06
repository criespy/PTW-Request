"""Uji pemohon Internal terkunci ke Karyawan pengguna login.

Regresi kasus 2026-12-06: pengajuan INTERNAL dengan pemohon "Kuswa"
<riespratama@gmail.com> (bukan Karyawan) lolos validasi formulir lalu
mati 500 di ck_kategori_pemohon_konsisten karena pemohon_karyawan
NULL. Sekarang empat field pemohon (nama, email, telepon, departemen)
diisi dari Karyawan pengguna login dan dikunci — nilai browser
diabaikan server.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from data_master.models import ItemChecklist
from permohonan.alur_kerja import ajukan_permohonan
from permohonan.models import PermohonanIzinKerja
from permohonan.tests import (
    buat_akun_pengguna,
    buat_data_master,
    data_pengajuan,
    senin_berikutnya,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiPemohonInternalTerkunci(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        self.pengguna = buat_akun_pengguna(self.m["pemohon"])

    def _data_post(self, **ganti):
        mulai = senin_berikutnya()
        item = ItemChecklist.objects.filter(aktif=True).first()
        data = {
            "kategori_pemohon": "INTERNAL",
            "nama_pemohon": "Aries",
            "email_pemohon": "aries@expertpath.id",
            "no_telepon_pemohon": "0812",
            "departemen": str(self.m["dept_it"].pk),
            "perusahaan": "",
            "pemberi_kerja_karyawan": str(self.m["pemberi_kerja"].pk),
            "email_pemberi_kerja": "palsu@contoh.id",
            "gedung": str(self.m["gedung"].pk),
            "area": str(self.m["area"].pk),
            "tanggal_mulai": mulai.isoformat(),
            "tanggal_selesai": (mulai + timedelta(days=1)).isoformat(),
            "jam_mulai": "08:00",
            "jam_selesai": "17:00",
            "jumlah_pekerja": "2",
            "nama_pekerja": "Andi\nBeni",
            "jenis_pekerjaan": [str(self.m["jenis"].pk)],
            f"uraian_{self.m['jenis'].pk}": "Pengelasan pagar",
            f"checklist_{item.pk}": "ya",
            f"keterangan_{item.pk}": "Sudah dicek.",
        }
        data.update(ganti)
        return data

    # ------------------------------------------- 1. terkunci ke Karyawan
    def test_internal_diisi_dari_karyawan_login_nilai_browser_diabaikan(self):
        self.client.force_login(self.pengguna)
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                # Nilai palsu dari browser — semuanya harus diabaikan.
                nama_pemohon="Kuswa",
                email_pemohon="riespratama@gmail.com",
                no_telepon_pemohon="081999999999",
                departemen=str(self.m["dept_hse"].pk),
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        karyawan = self.m["pemohon"]
        self.assertEqual(izin.pemohon_karyawan, karyawan)
        self.assertEqual(izin.nama_pemohon, "Aries")
        self.assertEqual(izin.email_pemohon, "aries@expertpath.id")
        self.assertEqual(izin.no_telepon_pemohon, karyawan.no_telepon or "")
        self.assertEqual(izin.departemen, self.m["dept_it"])

    # ------------------------------------------- 2. anonim ditolak
    def test_internal_anonim_ditolak_dengan_galat_bukan_500(self):
        tanggapan = self.client.post(reverse("ajukan"), self._data_post())
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(
            tanggapan, "harus login dengan akun yang terhubung"
        )
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ------------------------------------------- 3. login tanpa Karyawan
    def test_internal_login_tanpa_karyawan_ditolak(self):
        tanpa_karyawan = User.objects.create_user(
            username="tanpa-karyawan", password="kata-sandi-uji"
        )
        self.client.force_login(tanpa_karyawan)
        tanggapan = self.client.post(reverse("ajukan"), self._data_post())
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(
            tanggapan, "harus login dengan akun yang terhubung"
        )
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ------------------------------------------- 4. pemohon = pemberi kerja
    def test_internal_pemohon_sama_dengan_pemberi_kerja_ditolak(self):
        self.client.force_login(self.pengguna)
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                pemberi_kerja_karyawan=str(self.m["pemohon"].pk)
            ),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "tidak boleh sama dengan")
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ------------------------------------------- 5. eksternal tetap bebas
    def test_eksternal_tanpa_login_tetap_bisa(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                kategori_pemohon="EXTERNAL",
                nama_pemohon="Dimas",
                email_pemohon="dimas@vendor.id",
                no_telepon_pemohon="0813",
                departemen="",
                perusahaan="PT Vendor Baru",
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        self.assertIsNone(izin.pemohon_karyawan)
        self.assertEqual(izin.nama_pemohon, "Dimas")
        self.assertEqual(izin.email_pemohon, "dimas@vendor.id")

    # ------------------------------------------- 6. regresi kasus Kuswa
    def test_regresi_kasus_kuswa_tidak_500(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                nama_pemohon="Kuswa",
                email_pemohon="riespratama@gmail.com",
            ),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ------------------------------------------- 7. penjaga alur kerja
    def test_ajukan_permohonan_internal_tanpa_karyawan_validation_error(self):
        with self.assertRaises(ValidationError) as ctx:
            ajukan_permohonan(
                data_pengajuan(self.m, pemohon_karyawan=None)
            )
        self.assertIn("harus login", str(ctx.exception))
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ------------------------------------------- 8. tampilan formulir
    def test_formulir_get_menampilkan_data_terkunci_untuk_login(self):
        self.client.force_login(self.pengguna)
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Aries")
        self.assertContains(tanggapan, "terkunci ke data Karyawan Anda")

    def test_formulir_get_anonim_mengarahkan_login_untuk_internal(self):
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "/masuk/")
