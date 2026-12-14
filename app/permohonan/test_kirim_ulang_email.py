"""Uji email pengajuan ber-PDF, tombol kembali detail, dan kirim ulang
email tahap setelah penyetuju ditunjuk belakangan."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from data_master.models import Karyawan, PenyetujuArea
from permohonan.alur_kerja import (
    ajukan_permohonan,
    kirim_ulang_email_tahap,
    setujui_permohonan,
)
from permohonan.models import (
    LogAudit,
    PermohonanPersetujuan,
    TingkatPersetujuan,
)
from permohonan.tests import buat_data_master, data_pengajuan


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiEmailPengajuanPdf(TestCase):
    def setUp(self):
        self.m = buat_data_master()

    def test_pengajuan_kirim_dua_email_dengan_pdf(self):
        izin = ajukan_permohonan(data_pengajuan(self.m))
        self.assertEqual(len(mail.outbox), 2)
        penyetuju = next(
            m for m in mail.outbox if "budi@expertpath.id" in m.to
        )
        pemohon = next(
            m for m in mail.outbox if "aries@expertpath.id" in m.to
        )
        # (a) Email ke User sebagai penyetuju: tautan persetujuan.
        self.assertIn("Persetujuan", penyetuju.subject)
        self.assertIn("/persetujuan/?token=", penyetuju.body)
        self.assertIn(izin.nomor_izin, penyetuju.body)
        # (b) Email ke pemohon: pemberitahuan diterima sistem.
        self.assertIn("diterima", pemohon.subject)
        self.assertIn(izin.nomor_izin, pemohon.body)
        self.assertIn("menunggu persetujuan Pemberi Kerja", pemohon.body)
        # Keduanya melampirkan PDF detail permit yang sama.
        for pesan in (penyetuju, pemohon):
            self.assertEqual(len(pesan.attachments), 1)
            nama, isi, tipe = pesan.attachments[0]
            self.assertEqual(
                nama, izin.nomor_izin.replace("/", "-") + ".pdf"
            )
            self.assertEqual(tipe, "application/pdf")
            self.assertTrue(isi.startswith(b"%PDF"))

    def test_pengajuan_tetap_berhasil_bila_pdf_gagal(self):
        with patch(
            "permohonan.pdf.render_pdf_izin",
            side_effect=RuntimeError("WeasyPrint belum terpasang"),
        ):
            izin = ajukan_permohonan(data_pengajuan(self.m))
        self.assertTrue(izin.nomor_izin.startswith("PTW/INT/"))
        # Kedua email tetap terkirim, tanpa lampiran.
        self.assertEqual(len(mail.outbox), 2)
        for pesan in mail.outbox:
            self.assertEqual(pesan.attachments, [])


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiTombolKembaliDetail(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        self.izin = ajukan_permohonan(data_pengajuan(self.m))

    def test_detail_punya_tombol_kembali_ke_konsol(self):
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": self.izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "← Kembali")
        self.assertContains(tanggapan, "/konsol/")

    def test_detail_kembali_ke_halaman_perujuk(self):
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": self.izin.nomor_izin}),
            HTTP_REFERER="http://testserver/persetujuan/?token=x",
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(
            tanggapan, "http://testserver/persetujuan/?token=x"
        )


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiKirimUlangSetelahPenyetujuDitunjuk(TestCase):
    """Skenario persis laporan Aries: permit tertahan di AREA karena
    belum ada Penyetuju Area, lalu penyetuju ditunjuk, lalu Kirim Ulang
    Email Tahap diklik — email harus sampai ke penyetuju baru."""

    def setUp(self):
        self.m = buat_data_master()
        # Hapus pemetaan Area agar pengajuan tertahan di tingkat AREA.
        PenyetujuArea.objects.filter(area=self.m["area"]).delete()

    def _izin_tertahan_di_area(self):
        izin = ajukan_permohonan(data_pengajuan(self.m))
        izin = setujui_permohonan(
            izin,
            TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"],
            "budi@expertpath.id",
        )
        self.assertEqual(izin.status, "PENDING_DEPT_AREA_APPROVAL")
        self.assertFalse(
            PermohonanPersetujuan.objects.filter(
                permohonan=izin, tingkat=TingkatPersetujuan.AREA
            ).exists()
        )
        return izin

    def test_kirim_ulang_setelah_penyetuju_ditunjuk(self):
        izin = self._izin_tertahan_di_area()
        mail.outbox.clear()
        # Aries menunjuk karyawan sebagai Penyetuju Area.
        PenyetujuArea.objects.create(
            area=self.m["area"], karyawan=self.m["penyetuju_area"]
        )
        terkirim = kirim_ulang_email_tahap(izin, "http://testserver")
        self.assertEqual(terkirim, ["citra@expertpath.id"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("citra@expertpath.id", mail.outbox[0].to)
        self.assertIn("/persetujuan/?token=", mail.outbox[0].body)
        # Baris persetujuan Area untuk penyetuju baru kini ada.
        self.assertTrue(
            PermohonanPersetujuan.objects.filter(
                permohonan=izin,
                tingkat=TingkatPersetujuan.AREA,
                email_penyetuju_snapshot="citra@expertpath.id",
                keputusan="MENUNGGU",
            ).exists()
        )
        # Jejak Audit mencatat apa yang sebenarnya terjadi.
        audit = LogAudit.objects.filter(
            permohonan=izin,
            kejadian=LogAudit.Kejadian.EMAIL_DIKIRIM_ULANG,
        ).latest("terjadi_pada")
        self.assertEqual(audit.detail["hasil"], "terkirim")
        self.assertIn("citra@expertpath.id", audit.detail["penerima"])
        self.assertIn("citra@expertpath.id", audit.detail["terkirim"])
        # Tautan yang dikirim benar-benar dapat dipakai penyetuju baru.
        izin = setujui_permohonan(
            izin,
            TingkatPersetujuan.AREA,
            self.m["penyetuju_area"],
            "citra@expertpath.id",
        )
        self.assertEqual(izin.status, "PENDING_HSE_APPROVAL")

    def test_kirim_ulang_tanpa_penyetuju_melapor_jelas(self):
        izin = self._izin_tertahan_di_area()
        mail.outbox.clear()
        terkirim = kirim_ulang_email_tahap(izin, "http://testserver")
        self.assertEqual(terkirim, [])
        self.assertEqual(len(mail.outbox), 0)
        audit = LogAudit.objects.filter(
            permohonan=izin,
            kejadian=LogAudit.Kejadian.EMAIL_DIKIRIM_ULANG,
        ).latest("terjadi_pada")
        self.assertEqual(
            audit.detail["hasil"], "tidak ada penyetuju untuk tingkat ini"
        )
        self.assertEqual(audit.detail["penerima"], [])

    def test_kirim_ulang_hse_memakai_kelompok_saat_ini(self):
        """Staleness yang sama di tingkat kelompok: anggota HSE baru
        yang bergabung setelah pengajuan tetap menerima kirim ulang."""
        izin = self._izin_tertahan_di_area()
        PenyetujuArea.objects.create(
            area=self.m["area"], karyawan=self.m["penyetuju_area"]
        )
        izin = setujui_permohonan(
            izin,
            TingkatPersetujuan.AREA,
            self.m["penyetuju_area"],
            "citra@expertpath.id",
        )
        self.assertEqual(izin.status, "PENDING_HSE_APPROVAL")
        hse_baru = Karyawan.objects.create(
            nama_karyawan="Fitri",
            email="fitri@expertpath.id",
            departemen=self.m["dept_hse"],
        )
        mail.outbox.clear()
        terkirim = kirim_ulang_email_tahap(izin, "http://testserver")
        self.assertIn("dewi@expertpath.id", terkirim)
        self.assertIn("eko@expertpath.id", terkirim)
        self.assertIn("fitri@expertpath.id", terkirim)
        self.assertEqual(hse_baru.email, "fitri@expertpath.id")


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiTombolPenutupanDanNotifikasi(TestCase):
    """Tombol penutupan harus terlihat sebagai tombol (bukan teks
    polos), dan tombol kirim ulang di Konsol bernama
    "Kirim Ulang Notifikasi"."""

    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        self.izin = ajukan_permohonan(data_pengajuan(self.m))

    def test_tombol_penutupan_tampil_sebagai_tombol_saat_approved(self):
        self.izin.status = "APPROVED"
        self.izin.save(update_fields=["status"])
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": self.izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(
            tanggapan,
            'class="btn btn-success">Ajukan Formulir Penutupan</a>',
        )

    def test_tombol_penutupan_tidak_tampil_bila_belum_approved(self):
        self.assertNotEqual(self.izin.status, "APPROVED")
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": self.izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertNotContains(tanggapan, "Ajukan Formulir Penutupan")

    def test_konsol_detail_tombol_kirim_ulang_notifikasi(self):
        admin = get_user_model().objects.create_superuser(
            username="aries",
            email="aries@expertpath.id",
            password="rahasia-uji-123",
        )
        self.client.force_login(admin)
        tanggapan = self.client.get(f"/konsol/izin/{self.izin.pk}/")
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Kirim Ulang Notifikasi")
        self.assertNotContains(tanggapan, "Kirim Ulang Email Tahap")
