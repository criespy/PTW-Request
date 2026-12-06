"""
Model transaksi & sistem — Sistem Manajemen Permit, ExpertPath Indonesia.

Nama tabel snake_case Bahasa dengan awalan ``permohonan_`` (transaksi) atau
tanpa awalan (sistem: ``pengguna``, ``pengaturan_sistem``); model
PascalCase Bahasa (Rencana §6.1, Desain Database Bagian 1).

Catatan penamaan status: nilai status memakai Bahasa Inggris huruf besar
(Rencana §6.1 — pengecualian yang disengaja). Dokumen Desain Database
memakai padanan Bahasa untuk status yang sama:
``MENUNGGU_PEMBERI_KERJA`` = ``PENDING_USER_APPROVAL``,
``MENUNGGU_AREA`` = ``PENDING_DEPT_AREA_APPROVAL``,
``MENUNGGU_HSE`` = ``PENDING_HSE_APPROVAL``,
``MENUNGGU_DIREKTUR`` = ``PENDING_DIRECTOR_APPROVAL``,
``DISETUJUI`` = ``APPROVED``, ``DITOLAK`` = ``REJECTED``,
``DITUTUP`` = ``CLOSED``, ``KEDALUWARSA`` = ``EXPIRED``.
"""

import datetime

from django.db import models

from data_master.models import (
    Apd,
    Area,
    Departemen,
    Gedung,
    ItemChecklist,
    ItemChecklistPenutupan,
    JenisPekerjaan,
    Karyawan,
    Perusahaan,
    _rapikan_email,
)

class KategoriPemohon(models.TextChoices):
    INTERNAL = "INTERNAL", "Internal"
    EXTERNAL = "EXTERNAL", "Eksternal"


class StatusPermohonan(models.TextChoices):
    """Status siklus hidup izin — nilai Inggris (Rencana §6.1)."""

    MENUNGGU_PEMBERI_KERJA = "PENDING_USER_APPROVAL", "Menunggu Pemberi Kerja"
    MENUNGGU_AREA = "PENDING_DEPT_AREA_APPROVAL", "Menunggu Area"
    MENUNGGU_HSE = "PENDING_HSE_APPROVAL", "Menunggu HSE"
    MENUNGGU_DIREKTUR = "PENDING_DIRECTOR_APPROVAL", "Menunggu Direktur"
    DISETUJUI = "APPROVED", "Disetujui"
    DITOLAK = "REJECTED", "Ditolak"
    DITUTUP = "CLOSED", "Ditutup"
    MENUNGGU_PENUTUPAN_USER = (
        "PENDING_CLOSING_USER_APPROVAL",
        "Menunggu Penutupan — Pemberi Kerja",
    )
    MENUNGGU_PENUTUPAN_AREA = (
        "PENDING_CLOSING_AREA_APPROVAL",
        "Menunggu Penutupan — Area",
    )
    MENUNGGU_PENUTUPAN_HSE = (
        "PENDING_CLOSING_HSE_APPROVAL",
        "Menunggu Penutupan — HSE",
    )
    KEDALUWARSA = "EXPIRED", "Kedaluwarsa"
    DIBATALKAN = "CANCELLED", "Dibatalkan"


# Himpunan status dasbor (Rencana §5.3): terbuka + tertutup = diterbitkan.
# APPROVED saja bukan tertutup — permit yang disetujui tetap terbuka
# sampai Formulir Penutupannya disetujui HSE (CLOSED).
STATUS_TERBUKA = frozenset(
    {
        StatusPermohonan.MENUNGGU_PEMBERI_KERJA,
        StatusPermohonan.MENUNGGU_AREA,
        StatusPermohonan.MENUNGGU_HSE,
        StatusPermohonan.MENUNGGU_DIREKTUR,
        StatusPermohonan.DISETUJUI,
        StatusPermohonan.MENUNGGU_PENUTUPAN_USER,
        StatusPermohonan.MENUNGGU_PENUTUPAN_AREA,
        StatusPermohonan.MENUNGGU_PENUTUPAN_HSE,
    }
)
STATUS_TERTUTUP = frozenset(
    {StatusPermohonan.DITUTUP, StatusPermohonan.DITOLAK}
)


class StatusPenutupan(models.TextChoices):
    """Status Formulir Penutupan — nilai Inggris (Rencana §6.1)."""

    MENUNGGU_PEMBERI_KERJA = (
        "PENDING_CLOSING_USER_APPROVAL",
        "Menunggu Pemberi Kerja",
    )
    MENUNGGU_AREA = (
        "PENDING_CLOSING_AREA_APPROVAL",
        "Menunggu Area",
    )
    MENUNGGU_HSE = "PENDING_CLOSING_HSE_APPROVAL", "Menunggu HSE"
    DITUTUP = "CLOSED", "Ditutup"
    DITOLAK = "REJECTED", "Ditolak"


class TingkatPersetujuan(models.TextChoices):
    PEMBERI_KERJA = "PEMBERI_KERJA", "Pemberi Kerja"
    AREA = "AREA", "Area"
    HSE = "HSE", "HSE"
    DIREKTUR = "DIREKTUR", "Direktur"


class Keputusan(models.TextChoices):
    MENUNGGU = "MENUNGGU", "Menunggu"
    DISETUJUI = "DISETUJUI", "Disetujui"
    DITOLAK = "DITOLAK", "Ditolak"
    TERLEWATI = "TERLEWATI", "Terlewati (auto-skip)"
    KEDALUWARSA = "KEDALUWARSA", "Kedaluwarsa"


class DasarKelayakan(models.TextChoices):
    DITUNJUK = "DITUNJUK", "Ditunjuk"
    PEMETAAN_AREA = "PEMETAAN_AREA", "Pemetaan Area"
    DEPARTEMEN_HSE = "DEPARTEMEN_HSE", "Departemen HSE"
    PENANDA_DIREKTUR = "PENANDA_DIREKTUR", "Penanda Direktur"


class Jawaban(models.TextChoices):
    YA = "ya", "Ya"
    TIDAK = "tidak", "Tidak"


class PermohonanIzinKerja(models.Model):
    """permohonan_izin_kerja — satu baris per izin."""

    nomor_izin = models.CharField(
        max_length=32,
        unique=True,
        verbose_name="Nomor Izin",
        help_text="Diterbitkan server dari urutan_nomor_izin saat pengajuan.",
    )
    kategori_pemohon = models.CharField(
        max_length=10,
        choices=KategoriPemohon.choices,
        verbose_name="Kategori Pemohon",
    )
    pemohon_karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="permohonan_sebagai_pemohon",
        verbose_name="Pemohon (Karyawan)",
        help_text="Wajib untuk INTERNAL.",
    )
    nama_pemohon = models.CharField(max_length=150, verbose_name="Nama Pemohon")
    email_pemohon = models.EmailField(verbose_name="Email Pemohon")
    no_telepon_pemohon = models.CharField(
        max_length=30, blank=True, verbose_name="No. Telepon Pemohon"
    )
    departemen = models.ForeignKey(
        Departemen,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="daftar_permohonan",
        verbose_name="Departemen",
    )
    nama_departemen_snapshot = models.TextField(
        blank=True, null=True, verbose_name="Nama Departemen (snapshot)"
    )
    perusahaan = models.ForeignKey(
        Perusahaan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="daftar_permohonan",
        verbose_name="Perusahaan",
        help_text="Wajib untuk EKSTERNAL.",
    )
    nama_perusahaan_snapshot = models.TextField(
        blank=True, null=True, verbose_name="Nama Perusahaan (snapshot)"
    )
    pemberi_kerja_karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="permohonan_sebagai_pemberi_kerja",
        verbose_name="Pemberi Kerja (Karyawan)",
    )
    nama_pemberi_kerja = models.CharField(
        max_length=150, verbose_name="Nama Pemberi Kerja"
    )
    email_pemberi_kerja = models.EmailField(verbose_name="Email Pemberi Kerja")
    gedung = models.ForeignKey(
        Gedung,
        on_delete=models.RESTRICT,
        related_name="daftar_permohonan",
        verbose_name="Gedung",
    )
    area = models.ForeignKey(
        Area,
        on_delete=models.RESTRICT,
        related_name="daftar_permohonan",
        verbose_name="Area",
    )
    nama_gedung_snapshot = models.TextField(verbose_name="Nama Gedung (snapshot)")
    nama_area_snapshot = models.TextField(verbose_name="Nama Area (snapshot)")
    tanggal_mulai = models.DateField(verbose_name="Tanggal Mulai")
    tanggal_selesai = models.DateField(verbose_name="Tanggal Selesai")
    jam_mulai = models.TimeField(verbose_name="Jam Mulai")
    jam_selesai = models.TimeField(verbose_name="Jam Selesai")
    jumlah_pekerja = models.IntegerField(verbose_name="Jumlah Pekerja")
    memerlukan_direktur = models.BooleanField(
        default=False,
        verbose_name="Memerlukan Direktur",
        help_text="Ditetapkan sekali saat pengajuan dan dibekukan.",
    )
    alasan_memerlukan_direktur = models.TextField(
        blank=True, verbose_name="Alasan Memerlukan Direktur"
    )
    status = models.CharField(
        max_length=40,
        choices=StatusPermohonan.choices,
        default=StatusPermohonan.MENUNGGU_PEMBERI_KERJA,
        verbose_name="Status",
    )
    alasan_penolakan = models.TextField(blank=True, verbose_name="Alasan Penolakan")
    diajukan_pada = models.DateTimeField(
        auto_now_add=True, verbose_name="Diajukan Pada"
    )
    selesai_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Selesai Pada"
    )
    diterbitkan_pada = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Diterbitkan Pada",
        help_text="Terisi saat keputusan akhir DISETUJUI; sebelum itu pekerjaan "
        "belum boleh dimulai.",
    )

    class Meta:
        db_table = "permohonan_izin_kerja"
        verbose_name = "Permohonan Izin Kerja"
        verbose_name_plural = "Permohonan Izin Kerja"
        ordering = ["-diajukan_pada"]
        indexes = [
            models.Index(fields=["status"], name="idx_permohonan_status"),
            models.Index(
                fields=["kategori_pemohon", "diajukan_pada"],
                name="idx_permohonan_kategori",
            ),
            models.Index(
                fields=["gedung", "area"], name="idx_permohonan_lokasi"
            ),
            models.Index(
                fields=["tanggal_mulai", "tanggal_selesai"],
                name="idx_permohonan_tanggal",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(tanggal_selesai__gte=models.F("tanggal_mulai")),
                name="ck_tanggal_selesai_setelah_mulai",
            ),
            models.CheckConstraint(
                # Masa berlaku maks. 7 hari kalender (DDL A.10).
                condition=models.Q(
                    tanggal_selesai__lte=models.F("tanggal_mulai")
                    + datetime.timedelta(days=6)
                ),
                name="ck_masa_berlaku_maks_7_hari",
            ),
            models.CheckConstraint(
                condition=models.Q(jumlah_pekerja__gt=0),
                name="ck_jumlah_pekerja_positif",
            ),
            models.CheckConstraint(
                condition=~models.Q(
                    email_pemberi_kerja=models.F("email_pemohon")
                ),
                name="ck_pemberi_kerja_bukan_pemohon",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        kategori_pemohon=KategoriPemohon.INTERNAL,
                        pemohon_karyawan__isnull=False,
                    )
                    | models.Q(
                        kategori_pemohon=KategoriPemohon.EXTERNAL,
                        perusahaan__isnull=False,
                    )
                ),
                name="ck_kategori_pemohon_konsisten",
            ),
        ]

    def __str__(self):
        return f"{self.nomor_izin} — {self.nama_pemohon}"

    @property
    def jam_mulai_teks(self):
        """Jam Mulai sesuai pengaturan format jam (24 jam bawaan)."""
        from permohonan.format_jam import format_jam

        return format_jam(self.jam_mulai)

    @property
    def jam_selesai_teks(self):
        """Jam Selesai sesuai pengaturan format jam (24 jam bawaan)."""
        from permohonan.format_jam import format_jam

        return format_jam(self.jam_selesai)

    @property
    def penutupan_terakhir(self):
        """Formulir Penutupan terakhir yang diajukan untuk izin ini."""
        return self.daftar_penutupan.order_by("-diajukan_pada").first()

    @property
    def penutupan_aktif(self):
        """Penutupan yang sedang menunggu persetujuan (bila ada)."""
        penutupan = self.penutupan_terakhir
        if penutupan and penutupan.status_penutupan in (
            StatusPenutupan.MENUNGGU_PEMBERI_KERJA,
            StatusPenutupan.MENUNGGU_AREA,
            StatusPenutupan.MENUNGGU_HSE,
        ):
            return penutupan
        return None

    @property
    def terlambat_ditutup(self):
        """APPROVED yang sudah lewat Sampai Tanggal tanpa penutupan.

        Dipakai dasbor sebagai lencana peringatan (Rencana §5.3):
        permit tetap terbuka sampai penutupannya disetujui HSE.
        """
        from django.utils import timezone

        return (
            self.status == StatusPermohonan.DISETUJUI
            and self.tanggal_selesai < timezone.localdate()
            and self.penutupan_aktif is None
        )

    def save(self, *args, **kwargs):
        self.email_pemohon = _rapikan_email(self.email_pemohon)
        self.email_pemberi_kerja = _rapikan_email(self.email_pemberi_kerja)
        super().save(*args, **kwargs)


class PermohonanPekerja(models.Model):
    """permohonan_pekerja — nama-nama pekerja dalam satu izin."""

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.CASCADE,
        related_name="daftar_pekerja",
        verbose_name="Permohonan",
    )
    karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="permohonan_sebagai_pekerja",
        verbose_name="Karyawan",
        help_text="Tautan tambahan; nama snapshot-lah yang tercetak di PDF.",
    )
    nama_pekerja = models.CharField(max_length=150, verbose_name="Nama Pekerja")
    urutan = models.IntegerField(default=0, verbose_name="Urutan")

    class Meta:
        db_table = "permohonan_pekerja"
        verbose_name = "Pekerja"
        verbose_name_plural = "Pekerja"
        ordering = ["urutan"]
        constraints = [
            models.UniqueConstraint(
                fields=["permohonan", "urutan"],
                name="uniq_pekerja_per_permohonan",
            )
        ]

    def __str__(self):
        return self.nama_pekerja


class PermohonanPekerjaan(models.Model):
    """permohonan_pekerjaan — jenis pekerjaan yang dipilih + uraiannya."""

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.CASCADE,
        related_name="daftar_pekerjaan",
        verbose_name="Permohonan",
    )
    jenis_pekerjaan = models.ForeignKey(
        JenisPekerjaan,
        on_delete=models.RESTRICT,
        related_name="permohonan_pekerjaan",
        verbose_name="Kategori Pekerjaan",
    )
    nama_jenis_snapshot = models.TextField(
        verbose_name="Nama Kategori (snapshot)"
    )
    uraian_pekerjaan = models.TextField(verbose_name="Uraian Pekerjaan")

    class Meta:
        db_table = "permohonan_pekerjaan"
        verbose_name = "Pekerjaan"
        verbose_name_plural = "Pekerjaan"
        constraints = [
            models.UniqueConstraint(
                fields=["permohonan", "jenis_pekerjaan"],
                name="uniq_pekerjaan_per_permohonan",
            )
        ]

    def __str__(self):
        return f"{self.nama_jenis_snapshot}: {self.uraian_pekerjaan}"


class PermohonanApd(models.Model):
    """permohonan_apd — APD yang disediakan untuk izin ini."""

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.CASCADE,
        related_name="daftar_apd",
        verbose_name="Permohonan",
    )
    apd = models.ForeignKey(
        Apd,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="permohonan_apd",
        verbose_name="APD",
    )
    nama_apd_snapshot = models.TextField(verbose_name="Nama APD (snapshot)")
    keterangan = models.TextField(blank=True, verbose_name="Keterangan")

    class Meta:
        db_table = "permohonan_apd"
        verbose_name = "APD Permohonan"
        verbose_name_plural = "APD Permohonan"
        constraints = [
            models.UniqueConstraint(
                fields=["permohonan", "nama_apd_snapshot"],
                name="uniq_apd_per_permohonan",
            )
        ]

    def __str__(self):
        return self.nama_apd_snapshot


class PermohonanChecklist(models.Model):
    """permohonan_checklist — jawaban Ya/Tidak per item checklist."""

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.CASCADE,
        related_name="daftar_checklist",
        verbose_name="Permohonan",
    )
    item_checklist = models.ForeignKey(
        ItemChecklist,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="permohonan_checklist",
        verbose_name="Item Checklist",
    )
    teks_item_snapshot = models.TextField(verbose_name="Teks Item (snapshot)")
    jawaban = models.CharField(
        max_length=6, choices=Jawaban.choices, verbose_name="Jawaban"
    )
    keterangan = models.TextField(blank=True, verbose_name="Keterangan")

    class Meta:
        db_table = "permohonan_checklist"
        verbose_name = "Jawaban Checklist"
        verbose_name_plural = "Jawaban Checklist"
        constraints = [
            models.UniqueConstraint(
                fields=["permohonan", "item_checklist"],
                name="uniq_checklist_per_permohonan",
            )
        ]

    def __str__(self):
        return f"{self.teks_item_snapshot} — {self.jawaban}"


class PermohonanPersetujuan(models.Model):
    """permohonan_persetujuan — satu baris per tingkat persetujuan pembuka.

    Untuk HSE & Direktur hanya ada satu baris per tingkat (indeks unik
    parsial); ``karyawan`` + snapshot nama masih kosong saat baris dibuat
    dan diisi sistem saat keputusan dibuat.
    """

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.CASCADE,
        related_name="daftar_persetujuan",
        verbose_name="Permohonan",
    )
    tingkat = models.CharField(
        max_length=15,
        choices=TingkatPersetujuan.choices,
        verbose_name="Tingkat",
    )
    urutan_tingkat = models.IntegerField(verbose_name="Urutan Tingkat")
    karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="persetujuan_yang_diputuskan",
        verbose_name="Karyawan Penyetuju",
    )
    nama_penyetuju_snapshot = models.TextField(
        blank=True, null=True, verbose_name="Nama Penyetuju (snapshot)"
    )
    email_penyetuju_snapshot = models.EmailField(
        blank=True, null=True, verbose_name="Email Penyetuju (snapshot)"
    )
    dasar_kelayakan = models.CharField(
        max_length=20,
        choices=DasarKelayakan.choices,
        blank=True,
        null=True,
        verbose_name="Dasar Kelayakan",
    )
    penerima_email_snapshot = models.JSONField(
        blank=True, null=True, verbose_name="Penerima Email (snapshot)"
    )
    keputusan = models.CharField(
        max_length=12,
        choices=Keputusan.choices,
        default=Keputusan.MENUNGGU,
        verbose_name="Keputusan",
    )
    diputuskan_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Diputuskan Pada"
    )
    alasan = models.TextField(blank=True, null=True, verbose_name="Alasan")
    terlewati_otomatis = models.BooleanField(
        default=False, verbose_name="Terlewati Otomatis"
    )
    catatan = models.TextField(blank=True, verbose_name="Catatan")
    token_hash = models.TextField(blank=True, null=True, verbose_name="Token (hash)")
    token_kedaluwarsa_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Token Kedaluwarsa Pada"
    )
    email_terkirim_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Email Terkirim Pada"
    )
    dibuat_pada = models.DateTimeField(
        auto_now_add=True, verbose_name="Dibuat Pada"
    )

    class Meta:
        db_table = "permohonan_persetujuan"
        verbose_name = "Persetujuan"
        verbose_name_plural = "Persetujuan"
        ordering = ["urutan_tingkat"]
        indexes = [
            models.Index(
                fields=["permohonan", "urutan_tingkat"],
                name="idx_pers_permohonan",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["permohonan", "tingkat", "email_penyetuju_snapshot"],
                name="uniq_persetujuan_per_tingkat",
            ),
            models.UniqueConstraint(
                fields=["permohonan", "tingkat"],
                condition=models.Q(tingkat__in=["HSE", "DIREKTUR"]),
                name="uq_persetujuan_kelompok",
            ),
            models.CheckConstraint(
                condition=~models.Q(keputusan="DITOLAK")
                | models.Q(alasan__isnull=False),
                name="ck_alasan_wajib_saat_ditolak",
            ),
            models.CheckConstraint(
                condition=~models.Q(tingkat__in=["HSE", "DIREKTUR"])
                | models.Q(keputusan="MENUNGGU")
                | models.Q(karyawan__isnull=False),
                name="ck_kelompok_terisi_saat_diputuskan",
            ),
        ]

    def __str__(self):
        return f"{self.permohonan.nomor_izin} — {self.tingkat} ({self.keputusan})"

    def save(self, *args, **kwargs):
        self.email_penyetuju_snapshot = _rapikan_email(
            self.email_penyetuju_snapshot
        )
        super().save(*args, **kwargs)


class PermohonanPenutupan(models.Model):
    """permohonan_penutupan — satu Formulir Penutupan per izin.

    FK (bukan OneToOne): penutupan yang ditolak dapat diajukan ulang
    dan pengajuan ulang tercatat sebagai baris penutupan baru agar
    riwayatnya utuh (Rencana §5.5). ``penutupan_aktif`` di
    PermohonanIzinKerja menunjuk penutupan yang sedang berjalan.
    """

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.CASCADE,
        related_name="daftar_penutupan",
        verbose_name="Permohonan",
    )
    diajukan_oleh_karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="penutupan_yang_diajukan",
        verbose_name="Diajukan Oleh (Karyawan)",
    )
    nama_pengaju_snapshot = models.TextField(
        verbose_name="Nama Pengaju (snapshot)"
    )
    email_pengaju_snapshot = models.EmailField(
        verbose_name="Email Pengaju (snapshot)"
    )
    diajukan_pada = models.DateTimeField(
        auto_now_add=True, verbose_name="Diajukan Pada"
    )
    pekerjaan_selesai = models.BooleanField(
        default=False, verbose_name="Pekerjaan Selesai"
    )
    tanggal_selesai_aktual = models.DateField(
        blank=True, null=True, verbose_name="Tanggal Selesai Aktual"
    )
    jam_selesai_aktual = models.TimeField(
        blank=True, null=True, verbose_name="Jam Selesai Aktual"
    )
    ada_insiden = models.BooleanField(default=False, verbose_name="Ada Insiden")
    uraian_insiden = models.TextField(blank=True, verbose_name="Uraian Insiden")
    catatan_penutupan = models.TextField(
        blank=True, verbose_name="Catatan Penutupan"
    )
    status_penutupan = models.CharField(
        max_length=40,
        choices=StatusPenutupan.choices,
        default=StatusPenutupan.MENUNGGU_PEMBERI_KERJA,
        verbose_name="Status Penutupan",
    )
    alasan_penolakan = models.TextField(
        blank=True, verbose_name="Alasan Penolakan"
    )
    selesai_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Selesai Pada"
    )

    class Meta:
        db_table = "permohonan_penutupan"
        verbose_name = "Formulir Penutupan"
        verbose_name_plural = "Formulir Penutupan"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ada_insiden=False)
                | models.Q(uraian_insiden__isnull=False),
                name="ck_uraian_insiden_wajib",
            )
        ]

    @property
    def jam_selesai_aktual_teks(self):
        """Jam Selesai Aktual sesuai pengaturan format jam."""
        from permohonan.format_jam import format_jam

        return format_jam(self.jam_selesai_aktual)

    def __str__(self):
        return f"Penutupan {self.permohonan.nomor_izin}"

    def save(self, *args, **kwargs):
        self.email_pengaju_snapshot = _rapikan_email(
            self.email_pengaju_snapshot
        )
        super().save(*args, **kwargs)


class PermohonanPenutupanChecklist(models.Model):
    """permohonan_penutupan_checklist — jawaban per item checklist penutupan."""

    penutupan = models.ForeignKey(
        PermohonanPenutupan,
        on_delete=models.CASCADE,
        related_name="daftar_checklist",
        verbose_name="Penutupan",
    )
    item_penutupan = models.ForeignKey(
        ItemChecklistPenutupan,
        on_delete=models.RESTRICT,
        related_name="jawaban_penutupan",
        verbose_name="Item Checklist Penutupan",
    )
    teks_item_snapshot = models.TextField(verbose_name="Teks Item (snapshot)")
    wajib_snapshot = models.BooleanField(
        default=True, verbose_name="Wajib (snapshot)"
    )
    jawaban = models.CharField(
        max_length=6, choices=Jawaban.choices, verbose_name="Jawaban"
    )
    keterangan = models.TextField(blank=True, verbose_name="Keterangan")

    class Meta:
        db_table = "permohonan_penutupan_checklist"
        verbose_name = "Jawaban Checklist Penutupan"
        verbose_name_plural = "Jawaban Checklist Penutupan"
        constraints = [
            models.UniqueConstraint(
                fields=["penutupan", "item_penutupan"],
                name="uniq_checklist_tutup_per_penutupan",
            ),
            models.CheckConstraint(
                condition=models.Q(wajib_snapshot=False)
                | models.Q(jawaban="ya")
                | models.Q(keterangan__isnull=False),
                name="ck_keterangan_wajib_saat_tidak",
            ),
        ]

    def __str__(self):
        return f"{self.teks_item_snapshot} — {self.jawaban}"


class PermohonanPersetujuanPenutupan(models.Model):
    """permohonan_persetujuan_penutupan — tiga tingkat persetujuan penutupan.

    Terpisah dari PermohonanPersetujuan agar riwayat penutupan tidak
    tercampur dengan riwayat pembuka. Tanpa tingkat Direktur.
    """

    penutupan = models.ForeignKey(
        PermohonanPenutupan,
        on_delete=models.CASCADE,
        related_name="daftar_persetujuan",
        verbose_name="Penutupan",
    )
    tingkat = models.CharField(
        max_length=15,
        choices=[
            (TingkatPersetujuan.PEMBERI_KERJA, "Pemberi Kerja"),
            (TingkatPersetujuan.AREA, "Area"),
            (TingkatPersetujuan.HSE, "HSE"),
        ],
        verbose_name="Tingkat",
    )
    urutan_tingkat = models.IntegerField(verbose_name="Urutan Tingkat")
    karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="persetujuan_penutupan_yang_diputuskan",
        verbose_name="Karyawan Penyetuju",
    )
    nama_penyetuju_snapshot = models.TextField(
        blank=True, null=True, verbose_name="Nama Penyetuju (snapshot)"
    )
    email_penyetuju_snapshot = models.EmailField(
        blank=True, null=True, verbose_name="Email Penyetuju (snapshot)"
    )
    dasar_kelayakan = models.CharField(
        max_length=20,
        choices=[
            (DasarKelayakan.DITUNJUK, "Ditunjuk"),
            (DasarKelayakan.PEMETAAN_AREA, "Pemetaan Area"),
            (DasarKelayakan.DEPARTEMEN_HSE, "Departemen HSE"),
        ],
        blank=True,
        null=True,
        verbose_name="Dasar Kelayakan",
    )
    penerima_email_snapshot = models.JSONField(
        blank=True, null=True, verbose_name="Penerima Email (snapshot)"
    )
    keputusan = models.CharField(
        max_length=12,
        choices=Keputusan.choices,
        default=Keputusan.MENUNGGU,
        verbose_name="Keputusan",
    )
    diputuskan_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Diputuskan Pada"
    )
    alasan = models.TextField(blank=True, null=True, verbose_name="Alasan")
    terlewati_otomatis = models.BooleanField(
        default=False, verbose_name="Terlewati Otomatis"
    )
    catatan = models.TextField(blank=True, verbose_name="Catatan")
    token_hash = models.TextField(blank=True, null=True, verbose_name="Token (hash)")
    token_kedaluwarsa_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Token Kedaluwarsa Pada"
    )
    email_terkirim_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Email Terkirim Pada"
    )
    dibuat_pada = models.DateTimeField(
        auto_now_add=True, verbose_name="Dibuat Pada"
    )

    class Meta:
        db_table = "permohonan_persetujuan_penutupan"
        verbose_name = "Persetujuan Penutupan"
        verbose_name_plural = "Persetujuan Penutupan"
        ordering = ["urutan_tingkat"]
        indexes = [
            models.Index(
                fields=["penutupan", "urutan_tingkat"],
                name="idx_pers_tutup_penutupan",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["penutupan", "tingkat", "email_penyetuju_snapshot"],
                name="uniq_persetujuan_tutup_per_tingkat",
            ),
            models.UniqueConstraint(
                fields=["penutupan", "tingkat"],
                condition=models.Q(tingkat="HSE"),
                name="uq_persetujuan_tutup_kelompok",
            ),
            models.CheckConstraint(
                condition=~models.Q(keputusan="DITOLAK")
                | models.Q(alasan__isnull=False),
                name="ck_alasan_tutup_wajib_saat_ditolak",
            ),
            models.CheckConstraint(
                condition=~models.Q(tingkat="HSE")
                | models.Q(keputusan="MENUNGGU")
                | models.Q(karyawan__isnull=False),
                name="ck_kelompok_tutup_terisi_saat_diputuskan",
            ),
        ]

    def __str__(self):
        return f"{self.penutupan} — {self.tingkat} ({self.keputusan})"

    def save(self, *args, **kwargs):
        self.email_penyetuju_snapshot = _rapikan_email(
            self.email_penyetuju_snapshot
        )
        super().save(*args, **kwargs)


class UrutanNomorIzin(models.Model):
    """urutan_nomor_izin — penghitung nomor izin per kategori per bulan.

    Satu baris per (kategori, tahun, bulan). Nomor urut di-reset setiap
    bulan: izin pertama di bulan baru mulai lagi dari 0001.
    """

    kategori_pemohon = models.CharField(
        max_length=10,
        choices=KategoriPemohon.choices,
        verbose_name="Kategori Pemohon",
    )
    tahun = models.IntegerField(verbose_name="Tahun")
    bulan = models.IntegerField(verbose_name="Bulan")
    nomor_terakhir = models.IntegerField(
        default=0, verbose_name="Nomor Terakhir"
    )
    diubah_pada = models.DateTimeField(
        auto_now=True, verbose_name="Diubah Pada"
    )

    class Meta:
        db_table = "urutan_nomor_izin"
        verbose_name = "Urutan Nomor Izin"
        verbose_name_plural = "Urutan Nomor Izin"
        constraints = [
            models.UniqueConstraint(
                fields=["kategori_pemohon", "tahun", "bulan"],
                name="uniq_urutan_per_bulan",
            ),
            models.CheckConstraint(
                condition=models.Q(bulan__gte=1, bulan__lte=12),
                name="ck_bulan_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(nomor_terakhir__gte=0),
                name="ck_nomor_terakhir_positif",
            ),
        ]

    def __str__(self):
        return (
            f"{self.kategori_pemohon} {self.tahun}/{self.bulan:02d} "
            f"→ {self.nomor_terakhir:04d}"
        )


class LogAudit(models.Model):
    """log_audit — jejak append-only semua kejadian per izin.

    Baris di tabel ini tidak boleh diubah atau dihapus dari aplikasi.
    """

    class Kejadian(models.TextChoices):
        DIAJUKAN = "DIAJUKAN", "Diajukan"
        DISETUJUI = "DISETUJUI", "Disetujui"
        DITOLAK = "DITOLAK", "Ditolak"
        TERLEWATI = "TERLEWATI", "Terlewati (auto-skip)"
        EMAIL_DIKIRIM_ULANG = "EMAIL_DIKIRIM_ULANG", "Email Dikirim Ulang"
        DIBATALKAN = "DIBATALKAN", "Dibatalkan"
        DITERBITKAN = "DITERBITKAN", "Diterbitkan"
        MASA_BERLAKU_BERAKHIR = (
            "MASA_BERLAKU_BERAKHIR",
            "Masa Berlaku Berakhir",
        )
        PENUTUPAN_DIAJUKAN = "PENUTUPAN_DIAJUKAN", "Penutupan Diajukan"
        PENUTUPAN_DISETUJUI = "PENUTUPAN_DISETUJUI", "Penutupan Disetujui"
        PENUTUPAN_DITOLAK = "PENUTUPAN_DITOLAK", "Penutupan Ditolak"
        DITUTUP = "DITUTUP", "Ditutup"
        KEDALUWARSA = "KEDALUWARSA", "Kedaluwarsa"
        LOGIN = "LOGIN", "Login"
        SINKRONISASI_LDAP = "SINKRONISASI_LDAP", "Sinkronisasi LDAP"

    permohonan = models.ForeignKey(
        PermohonanIzinKerja,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="daftar_log_audit",
        verbose_name="Permohonan",
    )
    kejadian = models.CharField(
        max_length=25, choices=Kejadian.choices, verbose_name="Kejadian"
    )
    tingkat = models.CharField(
        max_length=15, blank=True, null=True, verbose_name="Tingkat"
    )
    pelaku = models.TextField(blank=True, null=True, verbose_name="Pelaku")
    detail = models.JSONField(blank=True, null=True, verbose_name="Detail")
    alamat_ip = models.GenericIPAddressField(
        blank=True, null=True, verbose_name="Alamat IP"
    )
    terjadi_pada = models.DateTimeField(
        auto_now_add=True, verbose_name="Terjadi Pada"
    )

    class Meta:
        db_table = "log_audit"
        verbose_name = "Log Audit"
        verbose_name_plural = "Log Audit"
        ordering = ["terjadi_pada"]
        indexes = [
            models.Index(
                fields=["permohonan", "terjadi_pada"],
                name="idx_audit_permohonan",
            )
        ]

    def __str__(self):
        return f"{self.kejadian} — {self.permohonan}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Log audit bersifat append-only: tidak boleh diubah.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Log audit bersifat append-only: tidak boleh dihapus.")


class Pengguna(models.Model):
    """pengguna — akun login dasbor / Konsol Admin.

    Setiap pengguna wajib terhubung ke satu baris ``master_karyawan``
    (1 karyawan = maks. 1 akun). Nama, email, departemen, dan jabatan
    TIDAK disimpan di sini — selalu dibaca dari karyawan yang tertaut.
    Kata sandi lokal dikelola Django Auth pada akun ``auth.User`` dengan
    username yang sama (lihat ``buat_pengguna_dari_karyawan`` di
    ``data_master``); akun LDAP tanpa kata sandi lokal.
    """

    class Peran(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        HSE = "HSE", "HSE"
        PENGAWAS = "PENGAWAS", "Pengawas"

    class SumberLogin(models.TextChoices):
        LOKAL = "LOKAL", "Lokal"
        LDAP = "LDAP", "LDAP"

    class Tema(models.TextChoices):
        TERANG = "terang", "Terang"
        GELAP = "gelap", "Gelap"

    username = models.CharField(
        max_length=150, unique=True, verbose_name="Username"
    )
    karyawan = models.OneToOneField(
        Karyawan,
        on_delete=models.RESTRICT,
        related_name="akun_pengguna",
        verbose_name="Karyawan",
    )
    peran = models.CharField(
        max_length=10, choices=Peran.choices, verbose_name="Peran"
    )
    tema = models.CharField(
        max_length=6,
        choices=Tema.choices,
        default=Tema.TERANG,
        verbose_name="Tema Tampilan",
        help_text="Preferensi tema gelap/terang pengguna di Konsol.",
    )
    sumber_login = models.CharField(
        max_length=6,
        choices=SumberLogin.choices,
        default=SumberLogin.LOKAL,
        verbose_name="Sumber Login",
    )
    terakhir_login_pada = models.DateTimeField(
        blank=True, null=True, verbose_name="Terakhir Login Pada"
    )
    aktif = models.BooleanField(default=True, verbose_name="Aktif")
    dibuat_pada = models.DateTimeField(
        auto_now_add=True, verbose_name="Dibuat Pada"
    )
    diubah_pada = models.DateTimeField(auto_now=True, verbose_name="Diubah Pada")

    class Meta:
        db_table = "pengguna"
        verbose_name = "Pengguna"
        verbose_name_plural = "Pengguna"
        ordering = ["username"]

    def __str__(self):
        return f"{self.username} ({self.peran})"

    @property
    def nama(self):
        """Nama pengguna — selalu dari karyawan yang tertaut."""
        return self.karyawan.nama_karyawan

    @property
    def email(self):
        """Email pengguna — selalu dari karyawan yang tertaut."""
        return self.karyawan.email

    @property
    def departemen(self):
        """Departemen pengguna — selalu dari karyawan yang tertaut."""
        return self.karyawan.departemen


class PengaturanSistem(models.Model):
    """pengaturan_sistem — pengaturan kunci-nilai."""

    kunci = models.CharField(
        max_length=100, primary_key=True, verbose_name="Kunci"
    )
    nilai = models.TextField(verbose_name="Nilai")
    deskripsi = models.TextField(blank=True, verbose_name="Deskripsi")
    diubah_pada = models.DateTimeField(auto_now=True, verbose_name="Diubah Pada")
    diubah_oleh = models.TextField(blank=True, null=True, verbose_name="Diubah Oleh")

    class Meta:
        db_table = "pengaturan_sistem"
        verbose_name = "Pengaturan Sistem"
        verbose_name_plural = "Pengaturan Sistem"
        ordering = ["kunci"]

    def __str__(self):
        return f"{self.kunci} = {self.nilai}"
