"""Uji penomoran permit dan model transaksi."""

from datetime import date, time, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from data_master.models import (
    Apd,
    Area,
    Departemen,
    Gedung,
    HariLibur,
    ItemChecklist,
    JenisPekerjaan,
    Karyawan,
    PenyetujuArea,
    Perusahaan,
)
from permohonan.alur_kerja import (
    ajukan_permohonan,
    boleh_bekerja,
    buat_tautan_persetujuan,
    perlu_persetujuan_direktur,
    setujui_permohonan,
    tolak_permohonan,
    validasi_jadwal,
    terbitkan_nomor_permit,
)
from permohonan.models import (
    KategoriPemohon,
    Keputusan,
    PermohonanIzinKerja,
    PermohonanPersetujuan,
    PengaturanSistem,
    StatusPermohonan,
    TingkatPersetujuan,
    UrutanNomorIzin,
)


def buat_data_master():
    """Data master minimal untuk uji alur (dikembalikan sebagai dict)."""
    dept_it = Departemen.objects.create(
        kode_departemen="IT", nama_departemen="Teknologi Informasi"
    )
    dept_hse = Departemen.objects.create(
        kode_departemen="HSE", nama_departemen="HSE"
    )
    gedung = Gedung.objects.create(kode_gedung="GDG-01", nama_gedung="Gedung 1")
    area = Area.objects.create(
        gedung=gedung, kode_area="GDG1-RND", nama_area="RnD"
    )
    pemohon = Karyawan.objects.create(
        nama_karyawan="Aries",
        email="aries@expertpath.id",
        departemen=dept_it,
    )
    pemberi_kerja = Karyawan.objects.create(
        nama_karyawan="Budi",
        email="budi@expertpath.id",
        departemen=dept_it,
    )
    penyetuju_area = Karyawan.objects.create(
        nama_karyawan="Citra",
        email="citra@expertpath.id",
        departemen=dept_it,
    )
    hse_1 = Karyawan.objects.create(
        nama_karyawan="Dewi",
        email="dewi@expertpath.id",
        departemen=dept_hse,
    )
    hse_2 = Karyawan.objects.create(
        nama_karyawan="Eko",
        email="eko@expertpath.id",
        departemen=dept_hse,
    )
    direktur = Karyawan.objects.create(
        nama_karyawan="Fajar",
        email="fajar@expertpath.id",
        departemen=dept_it,
        adalah_direktur=True,
    )
    PenyetujuArea.objects.create(area=area, karyawan=penyetuju_area)
    jenis = JenisPekerjaan.objects.create(
        kode_jenis="HOT-WORK", nama_jenis="Hot Work"
    )
    ItemChecklist.objects.create(
        jenis_pekerjaan=jenis, kode_item="HW-01", teks_item="Alat las dicek?"
    )
    Apd.objects.create(kode_apd="HELM", nama_apd="Helm keselamatan")
    for kunci, nilai in [
        ("jam_batas_direktur", "17:00"),
        ("kode_departemen_hse", "HSE"),
        ("maks_hari_berlaku", "7"),
        ("email_admin", "aries@expertpath.id"),
    ]:
        PengaturanSistem.objects.create(kunci=kunci, nilai=nilai)
    return {
        "dept_it": dept_it,
        "dept_hse": dept_hse,
        "gedung": gedung,
        "area": area,
        "pemohon": pemohon,
        "pemberi_kerja": pemberi_kerja,
        "penyetuju_area": penyetuju_area,
        "hse_1": hse_1,
        "hse_2": hse_2,
        "direktur": direktur,
        "jenis": jenis,
    }


def buat_akun_pengguna(karyawan, username=None, peran=None):
    """Buat auth.User + baris Pengguna yang tertaut ke Karyawan.

    Dipakai uji formulir pengajuan Internal: pemohon dikunci ke
    Karyawan pengguna yang login.
    """
    from django.contrib.auth.models import User

    from permohonan.models import Pengguna

    username = username or karyawan.email.split("@")[0]
    user = User.objects.create_user(username=username, password="kata-sandi-uji")
    Pengguna.objects.create(
        username=username,
        karyawan=karyawan,
        peran=peran or Pengguna.Peran.PENGAWAS,
    )
    return user


def senin_berikutnya():
    """Senin berikutnya dari hari ini (dipakai jadwal uji)."""
    hari_ini = timezone.localdate()
    return hari_ini + timedelta(days=(7 - hari_ini.weekday()) % 7 or 7)


def data_pengajuan(m, **ganti):
    """Dict cleaned_data untuk ajukan_permohonan (Senin–Selasa, 08–17)."""
    mulai = senin_berikutnya()
    data = {
        "kategori_pemohon": KategoriPemohon.INTERNAL,
        "pemohon_karyawan": m["pemohon"],
        "nama_pemohon": "Aries",
        "email_pemohon": "aries@expertpath.id",
        "no_telepon_pemohon": "0812",
        "departemen": m["dept_it"],
        "perusahaan": None,
        "nama_pemberi_kerja": "Budi",
        "email_pemberi_kerja": "budi@expertpath.id",
        "pemberi_kerja_karyawan": m["pemberi_kerja"],
        "gedung": m["gedung"],
        "area": m["area"],
        "tanggal_mulai": mulai,
        "tanggal_selesai": mulai + timedelta(days=1),
        "jam_mulai": time(8, 0),
        "jam_selesai": time(17, 0),
        "jumlah_pekerja": 2,
        "nama_pekerja": ["Andi", "Beni"],
        "jenis_pekerjaan": [m["jenis"]],
        "uraian_per_jenis": {str(m["jenis"].pk): "Pengelasan pagar"},
        "jawaban_checklist": {},
        "apd": [],
    }
    data.update(ganti)
    return data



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


class UjiValidasiJadwal(TestCase):
    def test_backdated_ditolak(self):
        hari_ini = date(2026, 12, 7)
        with self.assertRaises(ValidationError):
            validasi_jadwal(
                date(2026, 12, 6), date(2026, 12, 7), hari_ini=hari_ini
            )

    def test_hari_ini_diterima(self):
        hari_ini = date(2026, 12, 7)
        validasi_jadwal(date(2026, 12, 7), date(2026, 12, 7), hari_ini=hari_ini)

    def test_tujuh_hari_diterima_delapan_ditolak(self):
        hari_ini = date(2026, 12, 7)
        validasi_jadwal(
            date(2026, 12, 7), date(2026, 12, 13), hari_ini=hari_ini
        )
        with self.assertRaises(ValidationError):
            validasi_jadwal(
                date(2026, 12, 7), date(2026, 12, 14), hari_ini=hari_ini
            )

    def test_selesai_sebelum_mulai_ditolak(self):
        with self.assertRaises(ValidationError):
            validasi_jadwal(date(2026, 12, 8), date(2026, 12, 7))


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiPemicuDirektur(TestCase):
    def setUp(self):
        self.m = buat_data_master()

    def test_hari_kerja_08_17_tidak_perlu(self):
        # Senin 2026-12-07, 08:00–17:00.
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 7), date(2026, 12, 7), time(17, 0)
        )
        self.assertFalse(perlu)
        self.assertEqual(alasan, "")

    def test_tepat_1700_tidak_memicu_1701_memicu(self):
        perlu, _ = perlu_persetujuan_direktur(
            date(2026, 12, 7), date(2026, 12, 7), time(17, 0)
        )
        self.assertFalse(perlu)
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 7), date(2026, 12, 7), time(17, 1)
        )
        self.assertTrue(perlu)
        self.assertIn("17:01", alasan)

    def test_selesai_1900_memicu(self):
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 7), date(2026, 12, 7), time(19, 0)
        )
        self.assertTrue(perlu)
        self.assertIn("19:00", alasan)

    def test_sabtu_dan_minggu_memicu(self):
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 5), date(2026, 12, 5), time(12, 0)
        )
        self.assertTrue(perlu)
        self.assertIn("Sabtu 2026-12-05", alasan)
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 6), date(2026, 12, 6), time(12, 0)
        )
        self.assertTrue(perlu)
        self.assertIn("Minggu 2026-12-06", alasan)

    def test_rentang_mencakup_akhir_pekan_memicu(self):
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 11), date(2026, 12, 12), time(12, 0)
        )
        self.assertTrue(perlu)
        self.assertIn("Sabtu 2026-12-12", alasan)

    def test_hari_libur_hari_kerja_memicu(self):
        HariLibur.objects.create(
            tanggal=date(2026, 12, 9),
            nama_hari_libur="Hari Libur Uji",
            jenis_libur="nasional",
        )
        perlu, alasan = perlu_persetujuan_direktur(
            date(2026, 12, 9), date(2026, 12, 9), time(12, 0)
        )
        self.assertTrue(perlu)
        self.assertIn("Hari Libur Uji", alasan)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class UjiAlurPersetujuan(TestCase):
    def setUp(self):
        self.m = buat_data_master()

    def _ajukan(self, **ganti):
        return ajukan_permohonan(data_pengajuan(self.m, **ganti))

    def test_jalur_lancar_tiga_orang_berbeda(self):
        from django.core import mail

        izin = self._ajukan()
        self.assertEqual(izin.status, "PENDING_USER_APPROVAL")
        self.assertTrue(izin.nomor_izin.startswith("PTW/INT/"))
        # Email tahap pertama sampai ke Pemberi Kerja, plus pemberitahuan
        # pengajuan ke pemohon — keduanya dengan lampiran PDF.
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("budi@expertpath.id", mail.outbox[0].to)

        izin = setujui_permohonan(
            izin,
            TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"],
            "budi@expertpath.id",
        )
        self.assertEqual(izin.status, "PENDING_DEPT_AREA_APPROVAL")
        izin = setujui_permohonan(
            izin,
            TingkatPersetujuan.AREA,
            self.m["penyetuju_area"],
            "citra@expertpath.id",
        )
        self.assertEqual(izin.status, "PENDING_HSE_APPROVAL")
        izin = setujui_permohonan(
            izin,
            TingkatPersetujuan.HSE,
            self.m["hse_1"],
            "dewi@expertpath.id",
        )
        self.assertEqual(izin.status, "APPROVED")
        self.assertIsNotNone(izin.diterbitkan_pada)
        # Nama HSE yang menyetujui tercatat, bukan label "HSE".
        baris_hse = PermohonanPersetujuan.objects.get(
            permohonan=izin, tingkat="HSE"
        )
        self.assertEqual(baris_hse.nama_penyetuju_snapshot, "Dewi")
        self.assertEqual(baris_hse.email_penyetuju_snapshot, "dewi@expertpath.id")

    def test_rantai_direktur_setelah_hse(self):
        izin = self._ajukan(jam_selesai=time(19, 0))
        self.assertTrue(izin.memerlukan_direktur)
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.HSE,
            self.m["hse_1"], "dewi@expertpath.id",
        )
        self.assertEqual(izin.status, "PENDING_DIRECTOR_APPROVAL")
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.DIREKTUR,
            self.m["direktur"], "fajar@expertpath.id",
        )
        self.assertEqual(izin.status, "APPROVED")
        baris = PermohonanPersetujuan.objects.get(
            permohonan=izin, tingkat="DIREKTUR"
        )
        self.assertEqual(baris.nama_penyetuju_snapshot, "Fajar")

    def test_tautan_direktur_tanpa_pemicu_tidak_valid(self):
        izin = self._ajukan()
        with self.assertRaises(ValidationError):
            setujui_permohonan(
                izin, TingkatPersetujuan.DIREKTUR,
                self.m["direktur"], "fajar@expertpath.id",
            )

    def test_auto_skip_pemberi_kerja_juga_penyetuju_area(self):
        # Budi (Pemberi Kerja) juga dipetakan sebagai penyetuju Area.
        PenyetujuArea.objects.create(
            area=self.m["area"], karyawan=self.m["pemberi_kerja"]
        )
        izin = self._ajukan()
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        # Tingkat Area dilewati otomatis — langsung ke HSE.
        self.assertEqual(izin.status, "PENDING_HSE_APPROVAL")
        baris_area = PermohonanPersetujuan.objects.filter(
            permohonan=izin, tingkat="AREA"
        )
        self.assertTrue(
            all(b.keputusan == Keputusan.TERLEWATI for b in baris_area)
        )
        self.assertTrue(all(b.terlewati_otomatis for b in baris_area))

    def test_auto_skip_direktur_yang_juga_hse(self):
        # Fajar Direktur juga anggota Departemen HSE.
        self.m["direktur"].departemen = self.m["dept_hse"]
        self.m["direktur"].save()
        izin = self._ajukan(jam_selesai=time(19, 0))
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.HSE,
            self.m["direktur"], "fajar@expertpath.id",
        )
        # Satu klik Fajar tidak dihitung sebagai HSE sekaligus Direktur.
        self.assertEqual(izin.status, "APPROVED")
        baris = PermohonanPersetujuan.objects.get(
            permohonan=izin, tingkat="DIREKTUR"
        )
        self.assertEqual(baris.keputusan, Keputusan.TERLEWATI)
        self.assertTrue(baris.terlewati_otomatis)

    def test_klik_pertama_menang_area(self):
        kedua = Karyawan.objects.create(
            nama_karyawan="Dedi",
            email="dedi@expertpath.id",
            departemen=self.m["dept_it"],
        )
        PenyetujuArea.objects.create(area=self.m["area"], karyawan=kedua)
        izin = self._ajukan()
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        # Penyetuju kedua sudah terlambat — permit berpindah.
        with self.assertRaises(ValidationError):
            setujui_permohonan(
                izin, TingkatPersetujuan.AREA, kedua, "dedi@expertpath.id"
            )

    def test_klik_kedua_tidak_valid(self):
        izin = self._ajukan()
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        with self.assertRaises(ValidationError):
            setujui_permohonan(
                izin, TingkatPersetujuan.PEMBERI_KERJA,
                self.m["pemberi_kerja"], "budi@expertpath.id",
            )

    def test_tolak_dengan_alasan(self):
        from django.core import mail

        izin = self._ajukan()
        izin = tolak_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
            "Form tidak lengkap.",
        )
        self.assertEqual(izin.status, "REJECTED")
        self.assertEqual(izin.alasan_penolakan, "Form tidak lengkap.")
        baris = PermohonanPersetujuan.objects.get(
            permohonan=izin, tingkat="PEMBERI_KERJA"
        )
        self.assertEqual(baris.keputusan, Keputusan.DITOLAK)
        self.assertEqual(baris.nama_penyetuju_snapshot, "Budi")
        # Pemohon menerima email berisi alasan.
        self.assertTrue(
            any("Form tidak lengkap." in m.body for m in mail.outbox)
        )
        # Tautan berikutnya tidak valid.
        with self.assertRaises(ValidationError):
            setujui_permohonan(
                izin, TingkatPersetujuan.AREA,
                self.m["penyetuju_area"], "citra@expertpath.id",
            )

    def test_tolak_tanpa_alasan_ditolak(self):
        izin = self._ajukan()
        with self.assertRaises(ValidationError):
            tolak_permohonan(
                izin, TingkatPersetujuan.PEMBERI_KERJA,
                self.m["pemberi_kerja"], "budi@expertpath.id", "   ",
            )
        self.assertEqual(
            PermohonanIzinKerja.objects.get(pk=izin.pk).status,
            "PENDING_USER_APPROVAL",
        )

    def test_hse_bukan_anggota_tidak_boleh(self):
        izin = self._ajukan()
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        # Budi bukan anggota Departemen HSE.
        with self.assertRaises(ValidationError):
            setujui_permohonan(
                izin, TingkatPersetujuan.HSE,
                self.m["pemberi_kerja"], "budi@expertpath.id",
            )

    def test_hse_kedua_tidak_bisa_setelah_pertama(self):
        izin = self._ajukan()
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.HSE,
            self.m["hse_1"], "dewi@expertpath.id",
        )
        with self.assertRaises(ValidationError):
            setujui_permohonan(
                izin, TingkatPersetujuan.HSE,
                self.m["hse_2"], "eko@expertpath.id",
            )

    def test_area_tanpa_penyetuju_ditahan(self):
        from django.core import mail

        PenyetujuArea.objects.all().delete()
        izin = self._ajukan()
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        # Ditahan di PENDING_DEPT_AREA_APPROVAL, admin diberi tahu.
        self.assertEqual(izin.status, "PENDING_DEPT_AREA_APPROVAL")
        self.assertTrue(
            any("aries@expertpath.id" in m.to for m in mail.outbox)
        )

    def test_penomoran_eksternal_terpisah(self):
        perusahaan = Perusahaan.objects.create(
            kode_perusahaan="EXT-001", nama_perusahaan="PT Vendor"
        )
        izin_int = self._ajukan()
        izin_ext = self._ajukan(
            kategori_pemohon=KategoriPemohon.EXTERNAL,
            pemohon_karyawan=None,
            departemen=None,
            perusahaan=perusahaan,
        )
        self.assertTrue(izin_int.nomor_izin.startswith("PTW/INT/"))
        self.assertTrue(izin_ext.nomor_izin.startswith("PTW/EXT/"))
        self.assertEqual(izin_int.nomor_izin[-4:], "0001")
        self.assertEqual(izin_ext.nomor_izin[-4:], "0001")

    def test_boleh_bekerja_hanya_setelah_terbit_dan_dalam_jadwal(self):
        izin = self._ajukan()
        self.assertFalse(boleh_bekerja(izin))
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.PEMBERI_KERJA,
            self.m["pemberi_kerja"], "budi@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.AREA,
            self.m["penyetuju_area"], "citra@expertpath.id",
        )
        izin = setujui_permohonan(
            izin, TingkatPersetujuan.HSE,
            self.m["hse_1"], "dewi@expertpath.id",
        )
        dari_jadwal = timezone.make_aware(
            timezone.datetime.combine(
                izin.tanggal_mulai, izin.jam_mulai
            )
        )
        self.assertTrue(boleh_bekerja(izin, saat=dari_jadwal))
        sebelum_jadwal = dari_jadwal - timedelta(days=1)
        self.assertFalse(boleh_bekerja(izin, saat=sebelum_jadwal))
        sesudah_jadwal = timezone.make_aware(
            timezone.datetime.combine(
                izin.tanggal_selesai + timedelta(days=1), izin.jam_mulai
            )
        )
        self.assertFalse(boleh_bekerja(izin, saat=sesudah_jadwal))

