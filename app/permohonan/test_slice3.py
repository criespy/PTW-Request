"""Uji Slice 3: dasbor live, Formulir Penutupan + persetujuan penutupan, PDF."""

from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from data_master.models import ItemChecklistPenutupan
from permohonan.alur_kerja import (
    ajukan_penutupan,
    ajukan_permohonan,
    buat_tautan_penutupan,
    buat_tautan_persetujuan,
    setujui_penutupan,
    setujui_permohonan,
    tolak_penutupan,
    tolak_permohonan,
    urai_tautan_penutupan,
    urai_tautan_persetujuan,
    TokenTidakValid,
)
from permohonan.models import (
    PermohonanIzinKerja,
    PermohonanPenutupan,
    PermohonanPersetujuan,
    PermohonanPersetujuanPenutupan,
    StatusPermohonan,
    StatusPenutupan,
    TingkatPersetujuan,
)
from permohonan.pdf import render_pdf_izin
from permohonan.tests import buat_data_master, data_pengajuan

User = get_user_model()


def buat_item_penutupan():
    """3 item checklist penutupan: 2 wajib, 1 tidak wajib."""
    return [
        ItemChecklistPenutupan.objects.create(
            kode_item="TUTUP-01",
            teks_item="Apakah area sudah bersih?",
            wajib=True,
            urutan=1,
        ),
        ItemChecklistPenutupan.objects.create(
            kode_item="TUTUP-02",
            teks_item="Apakah peralatan sudah dirapikan?",
            wajib=True,
            urutan=2,
        ),
        ItemChecklistPenutupan.objects.create(
            kode_item="TUTUP-03",
            teks_item="Apakah ada catatan tambahan?",
            wajib=False,
            urutan=3,
        ),
    ]


def data_penutupan(item, **ganti):
    """Dict cleaned_data untuk ajukan_penutupan (semua item dijawab Ya)."""
    hari_ini = timezone.localdate()
    data = {
        "tanggal_selesai_aktual": hari_ini,
        "jam_selesai_aktual": time(17, 0),
        "ada_insiden": False,
        "uraian_insiden": "",
        "catatan_penutupan": "",
        "jawaban_penutupan": {
            i.pk: ("ya", "") for i in item
        },
    }
    data.update(ganti)
    return data


def setujui_rantai_penuh(izin, m):
    """Setujui seluruh rantai pembuka sampai APPROVED.

    Membaca status saat ini di setiap putaran, sehingga auto-skip dan
    tingkat Direktur bersyarat tertangani apa pun harinya.
    """
    pemetaan = {
        StatusPermohonan.MENUNGGU_PEMBERI_KERJA: (
            TingkatPersetujuan.PEMBERI_KERJA,
            m["pemberi_kerja"],
            "budi@expertpath.id",
        ),
        StatusPermohonan.MENUNGGU_AREA: (
            TingkatPersetujuan.AREA,
            m["penyetuju_area"],
            "citra@expertpath.id",
        ),
        StatusPermohonan.MENUNGGU_HSE: (
            TingkatPersetujuan.HSE,
            m["hse_1"],
            "dewi@expertpath.id",
        ),
        StatusPermohonan.MENUNGGU_DIREKTUR: (
            TingkatPersetujuan.DIREKTUR,
            m["direktur"],
            "fajar@expertpath.id",
        ),
    }
    for _ in range(5):
        izin.refresh_from_db()
        if izin.status == StatusPermohonan.DISETUJUI:
            return izin
        tingkat, karyawan, email = pemetaan[izin.status]
        setujui_permohonan(izin, tingkat, karyawan, email)
    izin.refresh_from_db()
    return izin


def izin_disetujui(m, **ganti):
    """Ajukan permit yang berakhir hari ini lalu setujui seluruh rantai."""
    hari_ini = timezone.localdate()
    data = data_pengajuan(
        m,
        tanggal_mulai=hari_ini,
        tanggal_selesai=hari_ini,
        **ganti,
    )
    izin = ajukan_permohonan(data)
    izin = setujui_rantai_penuh(izin, m)
    assert izin.status == StatusPermohonan.DISETUJUI
    return izin


class UjiValidasiPenutupan(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.item = buat_item_penutupan()

    def test_hanya_approved_dapat_ditutup(self):
        izin = ajukan_permohonan(data_pengajuan(self.m))
        self.assertEqual(izin.status, StatusPermohonan.MENUNGGU_PEMBERI_KERJA)
        with self.assertRaises(ValidationError):
            ajukan_penutupan(izin, data_penutupan(self.item))

    def test_penutupan_sebelum_hari_terakhir_ditolak(self):
        # Permit Senin–Selasa minggu depan, sudah disetujui penuh.
        mulai = timezone.localdate() + timedelta(days=7)
        while mulai.weekday() >= 5:
            mulai += timedelta(days=1)
        izin = ajukan_permohonan(
            data_pengajuan(
                self.m, tanggal_mulai=mulai,
                tanggal_selesai=mulai + timedelta(days=1),
            )
        )
        izin = setujui_rantai_penuh(izin, self.m)
        self.assertEqual(izin.status, StatusPermohonan.DISETUJUI)
        with self.assertRaises(ValidationError):
            ajukan_penutupan(izin, data_penutupan(self.item))

    def test_item_wajib_belum_dijawab_ditolak(self):
        izin = izin_disetujui(self.m)
        jawaban = {i.pk: ("ya", "") for i in self.item[1:]}
        with self.assertRaises(ValidationError):
            ajukan_penutupan(
                izin, data_penutupan(self.item, jawaban_penutupan=jawaban)
            )
        self.assertFalse(
            PermohonanPenutupan.objects.filter(
                permohonan=izin
            ).exists()
        )

    def test_tidak_tanpa_keterangan_ditolak(self):
        izin = izin_disetujui(self.m)
        jawaban = {i.pk: ("ya", "") for i in self.item}
        jawaban[self.item[0].pk] = ("tidak", "")
        with self.assertRaises(ValidationError):
            ajukan_penutupan(
                izin, data_penutupan(self.item, jawaban_penutupan=jawaban)
            )

    def test_tidak_dengan_keterangan_diterima(self):
        izin = izin_disetujui(self.m)
        jawaban = {i.pk: ("ya", "") for i in self.item}
        jawaban[self.item[0].pk] = ("tidak", "Masih ada sisa material")
        penutupan = ajukan_penutupan(
            izin, data_penutupan(self.item, jawaban_penutupan=jawaban)
        )
        self.assertEqual(
            penutupan.daftar_checklist.get(
                item_penutupan=self.item[0]
            ).keterangan,
            "Masih ada sisa material",
        )

    def test_insiden_tanpa_uraian_ditolak(self):
        izin = izin_disetujui(self.m)
        with self.assertRaises(ValidationError):
            ajukan_penutupan(
                izin,
                data_penutupan(
                    self.item, ada_insiden=True, uraian_insiden=""
                ),
            )

    def test_penutupan_tersimpan_dan_status_berpindah(self):
        izin = izin_disetujui(self.m)
        penutupan = ajukan_penutupan(izin, data_penutupan(self.item))
        self.assertEqual(penutupan.daftar_checklist.count(), 3)
        self.assertEqual(
            penutupan.daftar_checklist.get(
                item_penutupan=self.item[0]
            ).teks_item_snapshot,
            "Apakah area sudah bersih?",
        )
        izin.refresh_from_db()
        self.assertEqual(
            izin.status, StatusPermohonan.MENUNGGU_PENUTUPAN_USER
        )
        self.assertEqual(
            penutupan.status_penutupan,
            StatusPenutupan.MENUNGGU_PEMBERI_KERJA,
        )
        # Satu baris User, satu Area, satu HSE.
        self.assertEqual(penutupan.daftar_persetujuan.count(), 3)


class UjiAlurPenutupan(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.item = buat_item_penutupan()

    def _penutupan(self, izin=None):
        izin = izin or izin_disetujui(self.m)
        return ajukan_penutupan(izin, data_penutupan(self.item))

    def test_jalur_lancar_menjadi_closed_hanya_setelah_hse(self):
        izin = izin_disetujui(self.m)
        penutupan = self._penutupan(izin)
        setujui_penutupan(
            penutupan, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        penutupan.refresh_from_db()
        izin.refresh_from_db()
        self.assertEqual(
            penutupan.status_penutupan, StatusPenutupan.MENUNGGU_AREA
        )
        self.assertNotEqual(izin.status, StatusPermohonan.DITUTUP)
        setujui_penutupan(
            penutupan, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        penutupan.refresh_from_db()
        izin.refresh_from_db()
        self.assertEqual(
            penutupan.status_penutupan, StatusPenutupan.MENUNGGU_HSE
        )
        self.assertNotEqual(izin.status, StatusPermohonan.DITUTUP)
        setujui_penutupan(
            penutupan, TingkatPersetujuan.HSE,
            self.m["hse_1"], "dewi@expertpath.id",
        )
        penutupan.refresh_from_db()
        izin.refresh_from_db()
        self.assertEqual(penutupan.status_penutupan, StatusPenutupan.DITUTUP)
        self.assertEqual(izin.status, StatusPermohonan.DITUTUP)
        self.assertIsNotNone(izin.selesai_pada)
        self.assertIsNotNone(penutupan.selesai_pada)

    def test_urutan_salah_ditolak(self):
        penutupan = self._penutupan()
        with self.assertRaises(ValidationError):
            setujui_penutupan(
                penutupan, TingkatPersetujuan.HSE,
                self.m["hse_1"], "dewi@expertpath.id",
            )

    def test_klik_pertama_menang_hse_penutupan(self):
        penutupan = self._penutupan()
        for tingkat, karyawan, email in [
            (TingkatPersetujuan.PEMBERI_KERJA, self.m["pemberi_kerja"], "budi@expertpath.id"),
            (TingkatPersetujuan.AREA, self.m["penyetuju_area"], "citra@expertpath.id"),
        ]:
            setujui_penutupan(penutupan, tingkat, karyawan, email)
        setujui_penutupan(
            penutupan, TingkatPersetujuan.HSE,
            self.m["hse_1"], "dewi@expertpath.id",
        )
        with self.assertRaises(ValidationError):
            setujui_penutupan(
                penutupan, TingkatPersetujuan.HSE,
                self.m["hse_2"], "eko@expertpath.id",
            )

    def test_klik_kedua_tidak_valid(self):
        penutupan = self._penutupan()
        setujui_penutupan(
            penutupan, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        with self.assertRaises(ValidationError):
            setujui_penutupan(
                penutupan, TingkatPersetujuan.PEMBERI_KERJA,
                self.m["pemberi_kerja"], "budi@expertpath.id",
            )

    def test_tolak_penutupan_kembali_ke_approved_dan_bisa_diajukan_ulang(self):
        izin = izin_disetujui(self.m)
        penutupan = self._penutupan(izin)
        setujui_penutupan(
            penutupan, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        tolak_penutupan(
            penutupan, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
            "Area belum bersih, perbaiki dulu.",
        )
        penutupan.refresh_from_db()
        izin.refresh_from_db()
        self.assertEqual(penutupan.status_penutupan, StatusPenutupan.DITOLAK)
        # Bukan REJECTED: permitnya tetap APPROVED dan terbuka.
        self.assertEqual(izin.status, StatusPermohonan.DISETUJUI)
        # Pengajuan ulang tercatat sebagai baris penutupan baru.
        penutupan_baru = ajukan_penutupan(izin, data_penutupan(self.item))
        self.assertNotEqual(penutupan_baru.pk, penutupan.pk)
        self.assertEqual(
            PermohonanPenutupan.objects.filter(permohonan=izin).count(), 2
        )
        izin.refresh_from_db()
        self.assertEqual(
            izin.status, StatusPermohonan.MENUNGGU_PENUTUPAN_USER
        )

    def test_tolak_tanpa_alasan_ditolak(self):
        penutupan = self._penutupan()
        with self.assertRaises(ValidationError):
            tolak_penutupan(
                penutupan, TingkatPersetujuan.PEMBERI_KERJA,
                self.m["pemberi_kerja"], "budi@expertpath.id", "",
            )

    def test_auto_skip_pemberi_kerja_juga_penyetuju_area(self):
        from data_master.models import PenyetujuArea

        # Pemetaan dibuat SETELAH izin disetujui, agar rantai pembuka
        # tidak ikut ter-skip — yang diuji hanya rantai penutupan.
        izin = izin_disetujui(self.m)
        PenyetujuArea.objects.create(
            area=self.m["area"], karyawan=self.m["pemberi_kerja"]
        )
        penutupan = self._penutupan(izin)
        setujui_penutupan(
            penutupan, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        penutupan.refresh_from_db()
        # Area dilewati otomatis (orang yang sama) — langsung ke HSE.
        self.assertEqual(
            penutupan.status_penutupan, StatusPenutupan.MENUNGGU_HSE
        )
        baris_area = penutupan.daftar_persetujuan.get(
            tingkat=TingkatPersetujuan.AREA,
            email_penyetuju_snapshot="budi@expertpath.id",
        )
        self.assertTrue(baris_area.terlewati_otomatis)

    def test_token_pembuka_tidak_berlaku_untuk_penutupan(self):
        izin = izin_disetujui(self.m)
        penutupan = self._penutupan(izin)
        baris_buka = PermohonanPersetujuan.objects.filter(
            permohonan=izin, tingkat=TingkatPersetujuan.PEMBERI_KERJA
        ).first()
        token_buka = buat_tautan_persetujuan(
            baris_buka, "budi@expertpath.id"
        ).split("token=")[-1]
        with self.assertRaises(TokenTidakValid):
            urai_tautan_penutupan(token_buka)
        baris_tutup = PermohonanPersetujuanPenutupan.objects.get(
            penutupan=penutupan,
            tingkat=TingkatPersetujuan.PEMBERI_KERJA,
        )
        token_tutup = buat_tautan_penutupan(
            baris_tutup, "budi@expertpath.id"
        ).split("token=")[-1]
        with self.assertRaises(TokenTidakValid):
            urai_tautan_persetujuan(token_tutup)


class UjiDasbor(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.item = buat_item_penutupan()
        self.admin = User.objects.create_superuser(
            username="aries",
            email="aries@expertpath.id",
            password="rahasia-kuat-123",
        )

    def _empat_izin(self):
        """1 pending, 1 ditolak, 1 approved, 1 closed."""
        pending = ajukan_permohonan(data_pengajuan(self.m))
        ditolak = ajukan_permohonan(data_pengajuan(self.m))
        tolak_permohonan(
            ditolak, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
            "Form tidak lengkap.",
        )
        approved = izin_disetujui(self.m)
        closed = izin_disetujui(self.m)
        penutupan = ajukan_penutupan(closed, data_penutupan(self.item))
        for tingkat, karyawan, email in [
            (TingkatPersetujuan.PEMBERI_KERJA, self.m["pemberi_kerja"], "budi@expertpath.id"),
            (TingkatPersetujuan.AREA, self.m["penyetuju_area"], "citra@expertpath.id"),
            (TingkatPersetujuan.HSE, self.m["hse_1"], "dewi@expertpath.id"),
        ]:
            setujui_penutupan(penutupan, tingkat, karyawan, email)
        return pending, ditolak, approved, closed

    def test_kartu_hitung_terbuka_tambah_tertutup_sama_dengan_total(self):
        self._empat_izin()
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(tanggapan.context["total_izin"], 4)
        self.assertEqual(tanggapan.context["izin_terbuka"], 2)
        self.assertEqual(tanggapan.context["izin_tertutup"], 2)
        self.assertEqual(
            tanggapan.context["izin_terbuka"]
            + tanggapan.context["izin_tertutup"],
            tanggapan.context["total_izin"],
        )

    def test_kartu_tidak_terpengaruh_saringan(self):
        self._empat_izin()
        self.client.force_login(self.admin)
        tanggapan = self.client.get(
            reverse("beranda"), {"status": "REJECTED"}
        )
        self.assertEqual(tanggapan.context["total_izin"], 4)
        self.assertEqual(tanggapan.context["jumlah_saring"], 1)

    def test_saring_status_gedung_dan_pencarian(self):
        pending, _, _, _ = self._empat_izin()
        self.client.force_login(self.admin)
        tanggapan = self.client.get(
            reverse("beranda"), {"q": pending.nomor_izin}
        )
        self.assertEqual(tanggapan.context["jumlah_saring"], 1)
        tanggapan = self.client.get(
            reverse("beranda"), {"gedung": self.m["gedung"].pk}
        )
        self.assertEqual(tanggapan.context["jumlah_saring"], 4)
        tanggapan = self.client.get(
            reverse("beranda"), {"status": "APPROVED"}
        )
        self.assertEqual(tanggapan.context["jumlah_saring"], 1)
        tanggapan = self.client.get(
            reverse("beranda"), {"direktur": "1"}
        )
        self.assertEqual(tanggapan.context["jumlah_saring"], 0)

    def test_daftar_menampilkan_nomor_tanggal_pemohon_status(self):
        pending, _, _, _ = self._empat_izin()
        self.client.force_login(self.admin)
        tanggapan = self.client.get(reverse("beranda"))
        self.assertContains(tanggapan, pending.nomor_izin)
        self.assertContains(tanggapan, "Aries")
        self.assertContains(tanggapan, "Menunggu Pemberi Kerja")


class UjiPdf(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.item = buat_item_penutupan()
        self.admin = User.objects.create_superuser(
            username="aries",
            email="aries@expertpath.id",
            password="rahasia-kuat-123",
        )

    def test_pdf_izin_disetujui(self):
        izin = izin_disetujui(self.m)
        pdf = render_pdf_izin(izin)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 1000)

    def test_pdf_memuat_penutupan_bila_ada(self):
        izin = izin_disetujui(self.m)
        penutupan = ajukan_penutupan(izin, data_penutupan(self.item))
        for tingkat, karyawan, email in [
            (TingkatPersetujuan.PEMBERI_KERJA, self.m["pemberi_kerja"], "budi@expertpath.id"),
            (TingkatPersetujuan.AREA, self.m["penyetuju_area"], "citra@expertpath.id"),
            (TingkatPersetujuan.HSE, self.m["hse_1"], "dewi@expertpath.id"),
        ]:
            setujui_penutupan(penutupan, tingkat, karyawan, email)
        pdf = render_pdf_izin(izin)
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_unduh_pdf_wajib_login_dan_berisi_pdf(self):
        izin = izin_disetujui(self.m)
        tanggapan = self.client.get(
            reverse("unduh-pdf", kwargs={"pk": izin.pk})
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.client.force_login(self.admin)
        tanggapan = self.client.get(
            reverse("unduh-pdf", kwargs={"pk": izin.pk})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(tanggapan["Content-Type"], "application/pdf")
        self.assertTrue(tanggapan.content.startswith(b"%PDF"))


class UjiTampilanPenutupan(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.item = buat_item_penutupan()

    def _data_post(self, **ganti):
        hari_ini = timezone.localdate()
        data = {
            "tanggal_selesai_aktual": hari_ini.isoformat(),
            "jam_selesai_aktual": "17:00",
            "catatan_penutupan": "",
            "pernyataan": "on",
        }
        for i in self.item:
            data[f"penutupan_{i.pk}"] = "ya"
            data[f"keterangan_tutup_{i.pk}"] = ""
        data.update(ganti)
        return data

    def test_formulir_penutupan_memuat(self):
        izin = izin_disetujui(self.m)
        tanggapan = self.client.get(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Apakah area sudah bersih?")

    def test_kirim_penutupan_lewat_form(self):
        izin = izin_disetujui(self.m)
        tanggapan = self.client.post(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin}),
            self._data_post(),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin.refresh_from_db()
        self.assertEqual(
            izin.status, StatusPermohonan.MENUNGGU_PENUTUPAN_USER
        )
        self.assertEqual(
            PermohonanPenutupan.objects.filter(permohonan=izin).count(), 1
        )

    def test_form_tidak_tanpa_keterangan_ditolak(self):
        izin = izin_disetujui(self.m)
        data = self._data_post()
        data[f"penutupan_{self.item[0].pk}"] = "tidak"
        tanggapan = self.client.post(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin}),
            data,
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(
            PermohonanPenutupan.objects.filter(permohonan=izin).count(), 0
        )

    def test_tautan_penutupan_setuju_lalu_klik_kedua_tidak_valid(self):
        izin = izin_disetujui(self.m)
        penutupan = ajukan_penutupan(izin, data_penutupan(self.item))
        baris = PermohonanPersetujuanPenutupan.objects.get(
            penutupan=penutupan,
            tingkat=TingkatPersetujuan.PEMBERI_KERJA,
        )
        token = buat_tautan_penutupan(
            baris, "budi@expertpath.id"
        ).split("token=")[-1]
        tanggapan = self.client.get(
            reverse("persetujuan-penutupan"), {"token": token}
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Persetujuan Penutupan")
        tanggapan = self.client.post(
            reverse("persetujuan-penutupan"),
            {"token": token, "aksi": "setuju"},
        )
        self.assertEqual(tanggapan.status_code, 302)
        penutupan.refresh_from_db()
        self.assertEqual(
            penutupan.status_penutupan, StatusPenutupan.MENUNGGU_AREA
        )
        # Klik kedua: token sama sudah tidak berlaku.
        tanggapan = self.client.post(
            reverse("persetujuan-penutupan"),
            {"token": token, "aksi": "setuju"},
        )
        self.assertEqual(tanggapan.status_code, 400)

    def test_tautan_penutupan_rusak_tidak_valid(self):
        tanggapan = self.client.get(
            reverse("persetujuan-penutupan"), {"token": "palsu"}
        )
        self.assertEqual(tanggapan.status_code, 400)


class UjiUxFormulirPenutupan(TestCase):
    """Peringatan dini terlalu awal + jawaban tidak hilang saat gagal."""

    def setUp(self):
        self.m = buat_data_master()
        self.item = buat_item_penutupan()

    def _data_post(self, **ganti):
        hari_ini = timezone.localdate()
        data = {
            "tanggal_selesai_aktual": hari_ini.isoformat(),
            "jam_selesai_aktual": "17:00",
            "catatan_penutupan": "Catatan saya",
            "pernyataan": "on",
        }
        for i in self.item:
            data[f"penutupan_{i.pk}"] = "ya"
            data[f"keterangan_tutup_{i.pk}"] = ""
        data.update(ganti)
        return data

    def _izin_berakhir_nanti(self):
        izin = izin_disetujui(self.m)
        selesai = timezone.localdate() + timedelta(days=4)
        PermohonanIzinKerja.objects.filter(pk=izin.pk).update(
            tanggal_selesai=selesai
        )
        izin.refresh_from_db()
        return izin

    def test_peringatan_dini_sebelum_hari_terakhir(self):
        izin = self._izin_berakhir_nanti()
        tanggapan = self.client.get(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Belum dapat diajukan")
        self.assertContains(
            tanggapan,
            "baru dapat diajukan pada hari terakhir jadwal",
        )
        # Tanggal Sampai Tanggal tampil pada peringatan.
        self.assertContains(
            tanggapan, izin.tanggal_selesai.strftime("%d")
        )
        self.assertContains(tanggapan, "disabled")

    def test_tanpa_peringatan_dini_pada_hari_terakhir(self):
        izin = izin_disetujui(self.m)  # berakhir hari ini
        tanggapan = self.client.get(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin})
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertNotContains(tanggapan, "Belum dapat diajukan")
        self.assertNotContains(tanggapan, "disabled")

    def test_gagal_tanggal_masa_depan_jawaban_tetap(self):
        izin = izin_disetujui(self.m)
        besok = timezone.localdate() + timedelta(days=1)
        data = self._data_post(
            tanggal_selesai_aktual=besok.isoformat()
        )
        data[f"penutupan_{self.item[0].pk}"] = "tidak"
        data[f"keterangan_tutup_{self.item[0].pk}"] = "Sisa material"
        tanggapan = self.client.post(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin}),
            data,
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(
            tanggapan, "tidak boleh di masa depan"
        )
        # Radio + keterangan + isian terikat tetap tampil.
        self.assertContains(
            tanggapan,
            f'name="penutupan_{self.item[0].pk}" value="tidak" checked',
        )
        self.assertContains(
            tanggapan,
            f'name="penutupan_{self.item[1].pk}" value="ya" checked',
        )
        self.assertContains(tanggapan, 'value="Sisa material"')
        self.assertContains(tanggapan, "Catatan saya")
        self.assertEqual(
            PermohonanPenutupan.objects.filter(permohonan=izin).count(), 0
        )

    def test_gagal_terlalu_awal_jawaban_tetap(self):
        izin = self._izin_berakhir_nanti()
        data = self._data_post()
        data[f"keterangan_tutup_{self.item[1].pk}"] = "Sudah rapi"
        tanggapan = self.client.post(
            reverse("ajukan-penutupan", kwargs={"nomor": izin.nomor_izin}),
            data,
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "Belum dapat diajukan")
        self.assertContains(
            tanggapan,
            f'name="penutupan_{self.item[1].pk}" value="ya" checked',
        )
        self.assertContains(tanggapan, 'value="Sudah rapi"')
        self.assertEqual(
            PermohonanPenutupan.objects.filter(permohonan=izin).count(), 0
        )
