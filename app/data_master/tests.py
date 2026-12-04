"""Uji model data master."""

from datetime import date

from django.db import IntegrityError
from django.test import TestCase

from data_master.models import (
    Area,
    Departemen,
    Gedung,
    HariLibur,
    Karyawan,
    PenyetujuArea,
)


class UjiModelMaster(TestCase):
    def setUp(self):
        self.departemen = Departemen.objects.create(
            kode_departemen="HSE", nama_departemen="Health Safety Environment"
        )
        self.gedung = Gedung.objects.create(
            kode_gedung="GDG-01", nama_gedung="Gedung 1"
        )

    def test_email_karyawan_dirapikan(self):
        karyawan = Karyawan.objects.create(
            nama_karyawan="Aries",
            email="  ARIES@ExpertPath.ID ",
            departemen=self.departemen,
        )
        self.assertEqual(karyawan.email, "aries@expertpath.id")

    def test_email_karyawan_unik(self):
        Karyawan.objects.create(
            nama_karyawan="Aries",
            email="aries@expertpath.id",
            departemen=self.departemen,
        )
        with self.assertRaises(IntegrityError):
            Karyawan.objects.create(
                nama_karyawan="Aries Lain",
                email="aries@expertpath.id",
                departemen=self.departemen,
            )

    def test_nama_area_unik_per_gedung(self):
        Area.objects.create(
            gedung=self.gedung, kode_area="GDG1-RND", nama_area="RnD"
        )
        with self.assertRaises(IntegrityError):
            Area.objects.create(
                gedung=self.gedung, kode_area="GDG1-RND2", nama_area="RnD"
            )

    def test_tahun_hari_libur_diisi_dari_tanggal(self):
        libur = HariLibur.objects.create(
            tanggal=date(2026, 12, 25),
            nama_hari_libur="Natal",
            jenis_libur=HariLibur.JenisLibur.NASIONAL,
        )
        self.assertEqual(libur.tahun, 2026)

    def test_penyetuju_area_unik(self):
        area = Area.objects.create(
            gedung=self.gedung, kode_area="GDG1-RND", nama_area="RnD"
        )
        karyawan = Karyawan.objects.create(
            nama_karyawan="Diwanto",
            email="diwanto@expertpath.id",
            departemen=self.departemen,
        )
        PenyetujuArea.objects.create(area=area, karyawan=karyawan)
        with self.assertRaises(IntegrityError):
            PenyetujuArea.objects.create(area=area, karyawan=karyawan)
