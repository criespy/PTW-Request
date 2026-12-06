"""Uji perubahan Pengajuan Izin: perusahaan ketik-baru, cari Pemberi
Kerja, email dari Karyawan, format jam 24, tanpa uraian umum,
checklist per kategori berurutan, APD Lainnya."""

from datetime import timedelta

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from data_master.models import (
    Apd,
    ItemChecklist,
    JenisPekerjaan,
    Perusahaan,
)
from permohonan.alur_kerja import ajukan_permohonan
from permohonan.forms import FormulirPengajuan
from permohonan.models import (
    PengaturanSistem,
    PermohonanApd,
    PermohonanIzinKerja,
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
class UjiPengajuanBaru(TestCase):
    def setUp(self):
        self.m = buat_data_master()
        self.client = Client()
        # Pengajuan Internal dikunci ke Karyawan pengguna login.
        self.pengguna = buat_akun_pengguna(self.m["pemohon"])
        self.client.force_login(self.pengguna)
        # Kategori kedua + checklistnya (untuk uji urutan kelompok).
        self.jenis_2 = JenisPekerjaan.objects.create(
            kode_jenis="CONFINED", nama_jenis="Confined Space", urutan=2
        )
        self.item_2a = ItemChecklist.objects.create(
            jenis_pekerjaan=self.jenis_2,
            kode_item="CS-01",
            teks_item="Oksigen dicek?",
            urutan=1,
        )
        self.item_2b = ItemChecklist.objects.create(
            jenis_pekerjaan=self.jenis_2,
            kode_item="CS-02",
            teks_item="Pengawas standby?",
            urutan=2,
        )
        self.item_1 = ItemChecklist.objects.filter(
            jenis_pekerjaan=self.m["jenis"]
        ).first()
        # APD Lainnya (master "Others") + satu APD biasa.
        self.apd_lainnya = Apd.objects.create(
            kode_apd="APD-025", nama_apd="Others", urutan=99
        )
        self.apd_helm = Apd.objects.create(
            kode_apd="HELM-2", nama_apd="Helm keselamatan", urutan=1
        )
        self.perusahaan_lama = Perusahaan.objects.create(
            kode_perusahaan="EXT-001", nama_perusahaan="PT Vendor"
        )
        PengaturanSistem.objects.create(kunci="format_jam_24", nilai="true")

    # ---------------------------------------------------------- bantuan
    def _data_post(self, **ganti):
        mulai = senin_berikutnya()
        data = {
            "kategori_pemohon": "INTERNAL",
            "nama_pemohon": "Aries",
            "email_pemohon": "aries@expertpath.id",
            "no_telepon_pemohon": "0812",
            "departemen": str(self.m["dept_it"].pk),
            "perusahaan": "",
            "pemberi_kerja_karyawan": str(self.m["pemberi_kerja"].pk),
            "email_pemberi_kerja": "",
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
            f"checklist_{self.item_1.pk}": "ya",
            f"keterangan_{self.item_1.pk}": "Sudah dicek.",
        }
        data.update(ganti)
        return data

    # --------------------------------------------------- 1. Perusahaan
    def test_perusahaan_baru_dibuat_saat_pengajuan(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                kategori_pemohon="EXTERNAL",
                departemen="",
                perusahaan="PT Baru Jaya",
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        baru = Perusahaan.objects.get(nama_perusahaan="PT Baru Jaya")
        self.assertTrue(baru.kode_perusahaan.startswith("PRSH-"))
        izin = PermohonanIzinKerja.objects.get()
        self.assertEqual(izin.perusahaan, baru)
        self.assertEqual(izin.nama_perusahaan_snapshot, "PT Baru Jaya")

    def test_perusahaan_ada_tidak_diduplikasi_case_insensitive(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                kategori_pemohon="EXTERNAL",
                departemen="",
                perusahaan="pt vendor",
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(
            Perusahaan.objects.filter(
                nama_perusahaan__iexact="PT Vendor"
            ).count(),
            1,
        )
        izin = PermohonanIzinKerja.objects.get()
        self.assertEqual(izin.perusahaan, self.perusahaan_lama)

    def test_perusahaan_dipilih_lewat_pk_lama_diterima(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                kategori_pemohon="EXTERNAL",
                departemen="",
                perusahaan=str(self.perusahaan_lama.pk),
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        self.assertEqual(izin.perusahaan, self.perusahaan_lama)

    def test_formulir_menampilkan_datalist_perusahaan(self):
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, "daftar-perusahaan")
        self.assertContains(tanggapan, "PT Vendor")

    # --------------------------------------------- 2. Cari Pemberi Kerja
    def test_cari_karyawan_kurang_3_huruf_kosong(self):
        for q in ("", "B", "Bu"):
            tanggapan = self.client.get(reverse("cari-karyawan"), {"q": q})
            self.assertEqual(tanggapan.status_code, 200)
            self.assertEqual(tanggapan.json(), {"hasil": []})

    def test_cari_karyawan_3_huruf_mengembalikan_cocok(self):
        tanggapan = self.client.get(reverse("cari-karyawan"), {"q": "Bud"})
        self.assertEqual(tanggapan.status_code, 200)
        hasil = tanggapan.json()["hasil"]
        self.assertEqual(len(hasil), 1)
        self.assertEqual(hasil[0]["nama"], "Budi")
        self.assertEqual(hasil[0]["email"], "budi@expertpath.id")
        self.assertEqual(hasil[0]["id"], self.m["pemberi_kerja"].pk)

    def test_cari_karyawan_tanpa_cocok_kosong(self):
        tanggapan = self.client.get(reverse("cari-karyawan"), {"q": "Zzz"})
        self.assertEqual(tanggapan.json(), {"hasil": []})

    def test_cari_karyawan_hanya_yang_aktif(self):
        self.m["pemberi_kerja"].aktif = False
        self.m["pemberi_kerja"].save()
        tanggapan = self.client.get(reverse("cari-karyawan"), {"q": "Bud"})
        self.assertEqual(tanggapan.json(), {"hasil": []})

    def test_pemberi_kerja_tanpa_pilih_ditolak(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(pemberi_kerja_karyawan=""),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    def test_pemberi_kerja_nonaktif_ditolak(self):
        self.m["pemberi_kerja"].aktif = False
        self.m["pemberi_kerja"].save()
        tanggapan = self.client.post(reverse("ajukan"), self._data_post())
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ----------------------------------------- 3. Email dari Karyawan
    def test_email_pemberi_kerja_dari_karyawan_bukan_browser(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(email_pemberi_kerja="palsu@contoh.id"),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        self.assertEqual(izin.email_pemberi_kerja, "budi@expertpath.id")
        self.assertEqual(izin.nama_pemberi_kerja, "Budi")

    def test_email_pemberi_kerja_readonly_di_formulir(self):
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertContains(tanggapan, "readonly")

    # ------------------------------------------------ 4. Format jam 24
    def test_jam_tampil_24_bila_pengaturan_aktif(self):
        izin = ajukan_permohonan(data_pengajuan(self.m))
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": izin.nomor_izin})
        )
        self.assertContains(tanggapan, "08:00–17:00")
        self.assertNotContains(tanggapan, "05:00 PM")

    def test_jam_tampil_12_bila_pengaturan_mati(self):
        PengaturanSistem.objects.filter(kunci="format_jam_24").update(
            nilai="false"
        )
        izin = ajukan_permohonan(data_pengajuan(self.m))
        tanggapan = self.client.get(
            reverse("detail-izin", kwargs={"nomor": izin.nomor_izin})
        )
        self.assertContains(tanggapan, "05:00 PM")
        self.assertNotContains(tanggapan, "17:00")

    def test_format_jam_bawaan_24_bila_pengaturan_belum_ada(self):
        PengaturanSistem.objects.filter(kunci="format_jam_24").delete()
        izin = ajukan_permohonan(data_pengajuan(self.m))
        self.assertEqual(izin.jam_selesai_teks, "17:00")

    # ------------------------------------------- 5. Tanpa uraian umum
    def test_form_tidak_punya_field_uraian_umum(self):
        form = FormulirPengajuan()
        self.assertNotIn("uraian_pekerjaan", form.fields)

    def test_pengajuan_tanpa_uraian_umum_berhasil(self):
        tanggapan = self.client.post(reverse("ajukan"), self._data_post())
        self.assertEqual(tanggapan.status_code, 302)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 1)

    def test_uraian_per_kategori_tetap_wajib(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(**{f"uraian_{self.m['jenis'].pk}": ""}),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    # ---------------------------------- 6. Checklist per kategori urut
    def test_kelompok_checklist_urut_centang(self):
        data = self._data_post(
            jenis_pekerjaan=[
                str(self.jenis_2.pk),
                str(self.m["jenis"].pk),
            ],
            **{
                f"uraian_{self.jenis_2.pk}": "Masuk tangki",
                f"checklist_{self.item_2a.pk}": "ya",
                f"checklist_{self.item_2b.pk}": "ya",
            },
        )
        form = FormulirPengajuan(
            data, pengguna_karyawan=self.m["pemohon"]
        )
        self.assertTrue(form.is_valid(), form.errors)
        kelompok = form.kelompok_checklist()
        nama_kelompok = [
            (jenis.nama_jenis if jenis else "Umum")
            for jenis, _ in kelompok
        ]
        self.assertEqual(nama_kelompok, ["Confined Space", "Hot Work"])
        # Semua item kategori pertama dulu, baru kategori berikutnya.
        item_kelompok = [
            [i.kode_item for i in items] for _, items in kelompok
        ]
        self.assertEqual(item_kelompok[0], ["CS-01", "CS-02"])
        self.assertEqual(item_kelompok[1], [self.item_1.kode_item])

    def test_kelompok_checklist_dua_kategori_tersimpan(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                jenis_pekerjaan=[
                    str(self.jenis_2.pk),
                    str(self.m["jenis"].pk),
                ],
                **{
                    f"uraian_{self.jenis_2.pk}": "Masuk tangki",
                    f"checklist_{self.item_2a.pk}": "ya",
                    f"checklist_{self.item_2b.pk}": "tidak",
                    f"keterangan_{self.item_2b.pk}": "Butuh pengawas.",
                },
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        self.assertEqual(izin.daftar_pekerjaan.count(), 2)
        self.assertEqual(izin.daftar_checklist.count(), 3)

    def test_template_menampilkan_kelompok_per_kategori(self):
        tanggapan = self.client.get(reverse("ajukan"))
        self.assertContains(tanggapan, "kelompok-checklist")
        self.assertContains(tanggapan, "Confined Space")
        self.assertContains(tanggapan, "Hot Work")

    # ------------------------------------------------ 7. APD Lainnya
    def test_apd_lainnya_teks_tersimpan(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                apd=[str(self.apd_helm.pk), str(self.apd_lainnya.pk)],
                apd_lainnya_teks="Sarung tangan karet",
            ),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        snapshot = {
            baris.nama_apd_snapshot
            for baris in PermohonanApd.objects.filter(permohonan=izin)
        }
        self.assertIn("Helm keselamatan", snapshot)
        self.assertIn("Lainnya: Sarung tangan karet", snapshot)

    def test_apd_lainnya_kosong_ditolak(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(
                apd=[str(self.apd_lainnya.pk)],
                apd_lainnya_teks="",
            ),
        )
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(PermohonanIzinKerja.objects.count(), 0)

    def test_apd_tanpa_lainnya_tidak_butuh_teks(self):
        tanggapan = self.client.post(
            reverse("ajukan"),
            self._data_post(apd=[str(self.apd_helm.pk)]),
        )
        self.assertEqual(tanggapan.status_code, 302)
        izin = PermohonanIzinKerja.objects.get()
        self.assertEqual(
            list(
                PermohonanApd.objects.filter(permohonan=izin).values_list(
                    "nama_apd_snapshot", flat=True
                )
            ),
            ["Helm keselamatan"],
        )
