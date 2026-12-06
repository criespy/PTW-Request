"""Uji view publik: formulir pengajuan dan tautan persetujuan."""

from datetime import time, timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from data_master.models import ItemChecklist
from permohonan.alur_kerja import (
    ajukan_permohonan,
    buat_tautan_persetujuan,
    setujui_permohonan,
)
from permohonan.models import (
    PermohonanIzinKerja,
    PermohonanPersetujuan,
    TingkatPersetujuan,
)
from permohonan.tests import (
    buat_akun_pengguna,
    buat_data_master,
    data_pengajuan,
    senin_berikutnya,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiViewPengajuan(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        # Pengajuan Internal dikunci ke Karyawan pengguna login.
        self.pengguna = buat_akun_pengguna(self.m["pemohon"])
        self.client.force_login(self.pengguna)

    def test_formulir_memuat(self):
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Hot Work")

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

    def test_pengajuan_berhasil(self):
        tanggapan = self.client.post(reverse("ajukan"), self._data_post())
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        self.assertTrue(izin.nomor_izin.startswith("PTW/INT/"))
        self.assertEqual(izin.status, "PENDING_USER_APPROVAL")
        self.assertEqual(izin.daftar_pekerja.count(), 2)
        self.assertEqual(izin.daftar_pekerjaan.count(), 1)
        # Email Pemberi Kerja dari Karyawan, bukan dari nilai browser.
        self.assertEqual(izin.email_pemberi_kerja, "budi@expertpath.id")
        self.assertEqual(izin.nama_pemberi_kerja, "Budi")
        # Dua email: tahap Pemberi Kerja + pemberitahuan pemohon.
        self.assertEqual(len(mail.outbox), 2)

    def test_pengajuan_backdated_ditolak_tanpa_baris(self):
        kemarin = timezone.localdate() - timedelta(days=1)
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                tanggal_mulai=kemarin.isoformat(),
                tanggal_selesai=kemarin.isoformat(),
            ),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    def test_pengajuan_lebih_7_hari_ditolak(self):
        mulai = senin_berikutnya()
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                tanggal_selesai=(mulai + timedelta(days=7)).isoformat()
            ),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    def test_eksternal_tanpa_perusahaan_ditolak(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(kategori_pemohon="EXTERNAL", departemen=""),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    def test_detail_memuat_lini_masa(self):
        izin = ajukan_permohonan(data_pengajuan(self.m))
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, izin.nomor_izin)
        self.assertContains(tanggapan, "Pemberi Kerja")


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiViewPersetujuan(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        self.izin = ajukan_permohonan(data_pengajuan(self.m))

    def _tautan(self, tingkat, email):
        baris = PermohonanPersetujuan.objects.get(
            permohonan=self.izin, tingkat=tingkat
        )
        return buat_tautan_persetujuan(baris, email, "http://testserver")

    def test_halaman_persetujuan_memuat(self):
        tautan = self._tautan("PEMBERI_KERJA", "budi@expertpath.id")
        tanggapan = self.client.get(tautan)
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "budi@expertpath.id")

    def test_setujui_lewat_tautan(self):
        tautan = self._tautan("PEMBERI_KERJA", "budi@expertpath.id")
        token = tautan.split("token=", 1)[1]
        tanggapan = self.client.post(
            reverse("persetujuan"), {"token": token, "aksi": "setuju"}
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.izin.refresh_from_db()
        self.assertEqual(self.izin.status, "PENDING_DEPT_AREA_APPROVAL")

    def test_klik_kedua_tidak_valid(self):
        tautan = self._tautan("PEMBERI_KERJA", "budi@expertpath.id")
        token = tautan.split("token=", 1)[1]
        self.client.post(
            reverse("persetujuan"), {"token": token, "aksi": "setuju"}
        )
        tanggapan = self.client.post(
            reverse("persetujuan"), {"token": token, "aksi": "setuju"}
        )
        self.assertEqual(tanggapan.status_code, 400)
        self.assertContains(
            tanggapan, "Konfirmasi Tidak Valid", status_code=400
        )

    def test_token_palsu_tidak_valid(self):
        tanggapan = self.client.get(
            reverse("persetujuan"), {"token": "palsu"}
        )
        self.assertEqual(tanggapan.status_code, 400)

    def test_tolak_lewat_tautan_dengan_alasan(self):
        tautan = self._tautan("PEMBERI_KERJA", "budi@expertpath.id")
        token = tautan.split("token=", 1)[1]
        tanggapan = self.client.post(
            reverse("persetujuan"),
            {"token": token, "aksi": "tolak", "alasan": "Form tidak lengkap."},
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.izin.refresh_from_db()
        self.assertEqual(self.izin.status, "REJECTED")
        self.assertEqual(self.izin.alasan_penolakan, "Form tidak lengkap.")

    def test_tolak_tanpa_alasan_tidak_valid(self):
        tautan = self._tautan("PEMBERI_KERJA", "budi@expertpath.id")
        token = tautan.split("token=", 1)[1]
        tanggapan = self.client.post(
            reverse("persetujuan"),
            {"token": token, "aksi": "tolak", "alasan": ""},
        )
        self.assertEqual(tanggapan.status_code, 400)
        self.izin.refresh_from_db()
        self.assertEqual(self.izin.status, "PENDING_USER_APPROVAL")

    def test_rantai_penuh_lewat_tautan_sampai_approved(self):
        for tingkat, karyawan, email in [
            ("PEMBERI_KERJA", self.m["pemberi_kerja"], "budi@expertpath.id"),
            ("AREA", self.m["penyetuju_area"], "citra@expertpath.id"),
            ("HSE", self.m["hse_1"], "dewi@expertpath.id"),
        ]:
            baris = PermohonanPersetujuan.objects.get(
                permohonan=self.izin, tingkat=tingkat
            )
            tautan = buat_tautan_persetujuan(
                baris, email, "http://testserver"
            )
            token = tautan.split("token=", 1)[1]
            tanggapan = self.client.post(
                reverse("persetujuan"), {"token": token, "aksi": "setuju"}
            )
            self.assertEqual(tanggapan.status_code, 302)
        self.izin.refresh_from_db()
        self.assertEqual(self.izin.status, "APPROVED")


class UjiAntreanHse(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        User.objects.create_superuser(
            "admin", "admin@expertpath.id", "kata-sandi-kuat"
        )

    def test_antrean_wajib_login(self):
        tanggapan = self.client.get(reverse("antrean-hse"))
        self.assertEqual(tanggapan.status_code, 302)
        self.assertIn("/masuk/", tanggapan.url)

    def test_superuser_bisa_buka_antrean(self):
        self.client.login(username="admin", password="kata-sandi-kuat")
        tanggapan = self.client.get(reverse("antrean-hse"))
        self.assertEqual(tanggapan.status_code, 200)
