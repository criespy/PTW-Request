"""Uji penomoran permit dan model transaksi."""

from datetime import date

from django.test import TestCase

from data_master.models import Area, Departemen, Gedung, Karyawan
from permohonan.alur_kerja import terbitkan_nomor_permit
from permohonan.models import (
    KategoriPemohon,
    PermohonanIzinKerja,
    UrutanNomorIzin,
)


class UjiPenomoran(TestCase):
    def test_nomor_internal_dimulai_dari_0001(self):
        nomor = terbitkan_nomor_permit(
            KategoriPemohon.INTERNAL, date(2026, 12, 4)
        )
        self.assertEqual(nomor, "PTW/INT/2026/12/0001")

    def test_nomor_berjalan_per_kategori(self):
        terbitkan_nomor_permit(KategoriPemohon.INTERNAL, date(2026, 12, 4))
        self.assertEqual(
            terbitkan_nomor_permit(KategoriPemohon.INTERNAL, date(2026, 12, 4)),
            "PTW/INT/2026/12/0002",
        )
        # Eksternal punya urutan sendiri — tetap 0001.
        self.assertEqual(
            terbitkan_nomor_permit(KategoriPemohon.EXTERNAL, date(2026, 12, 4)),
            "PTW/EXT/2026/12/0001",
        )

    def test_nomor_reset_setiap_bulan(self):
        terbitkan_nomor_permit(KategoriPemohon.INTERNAL, date(2026, 12, 4))
        self.assertEqual(
            terbitkan_nomor_permit(KategoriPemohon.INTERNAL, date(2027, 1, 5)),
            "PTW/INT/2027/01/0001",
        )

    def test_penghitung_tersimpan_per_bulan(self):
        terbitkan_nomor_permit(KategoriPemohon.INTERNAL, date(2026, 12, 4))
        baris = UrutanNomorIzin.objects.get(
            kategori_pemohon=KategoriPemohon.INTERNAL, tahun=2026, bulan=12
        )
        self.assertEqual(baris.nomor_terakhir, 1)


class UjiModelPermohonan(TestCase):
    def setUp(self):
        self.departemen = Departemen.objects.create(
            kode_departemen="IT", nama_departemen="Teknologi Informasi"
        )
        self.gedung = Gedung.objects.create(
            kode_gedung="GDG-01", nama_gedung="Gedung 1"
        )
        self.area = Area.objects.create(
            gedung=self.gedung, kode_area="GDG1-RND", nama_area="RnD"
        )
        self.pemohon = Karyawan.objects.create(
            nama_karyawan="Aries",
            email="aries@expertpath.id",
            departemen=self.departemen,
        )

    def _buat_permohonan(self, nomor="PTW/INT/2026/12/0001"):
        from datetime import time

        return PermohonanIzinKerja.objects.create(
            nomor_izin=nomor,
            kategori_pemohon=KategoriPemohon.INTERNAL,
            pemohon_karyawan=self.pemohon,
            nama_pemohon="Aries",
            email_pemohon="aries@expertpath.id",
            departemen=self.departemen,
            nama_pemberi_kerja="Budi",
            email_pemberi_kerja="budi@expertpath.id",
            gedung=self.gedung,
            area=self.area,
            nama_gedung_snapshot="Gedung 1",
            nama_area_snapshot="RnD",
            tanggal_mulai=date(2026, 12, 10),
            tanggal_selesai=date(2026, 12, 11),
            jam_mulai=time(8, 0),
            jam_selesai=time(17, 0),
            jumlah_pekerja=3,
        )

    def test_permohonan_tersimpan_dengan_status_awal(self):
        permohonan = self._buat_permohonan()
        self.assertEqual(permohonan.status, "PENDING_USER_APPROVAL")
        self.assertEqual(permohonan.nomor_izin, "PTW/INT/2026/12/0001")

    def test_email_dirapikan_ke_huruf_kecil(self):
        permohonan = self._buat_permohonan()
        permohonan.email_pemohon = "  ARIES@ExpertPath.ID "
        permohonan.save()
        self.assertEqual(permohonan.email_pemohon, "aries@expertpath.id")

    def test_nomor_izin_unik(self):
        self._buat_permohonan()
        from django.db import IntegrityError

        with self.assertRaises(IntegrityError):
            self._buat_permohonan()
