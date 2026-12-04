"""
Model data master — Sistem Manajemen Permit, ExpertPath Indonesia.

Satu tabel, satu konsep; nama tabel snake_case Bahasa dengan awalan
``master_`` (Rencana §6.1, Desain Database Bagian 1). Semua tabel master
memakai kolom standar: ``aktif`` (pengganti hapus), ``dibuat_pada``,
``diubah_pada``, ``dibuat_oleh``, ``diubah_oleh``.

Email selalu disimpan huruf kecil tanpa spasi — menutup bug padding
CHAR(128) di sistem lama.
"""

from django.db import models


class ModelDasar(models.Model):
    """Kolom standar semua tabel master (Desain Database Bagian 2)."""

    aktif = models.BooleanField(
        default=True,
        verbose_name="Aktif",
        help_text="Baris yang dinonaktifkan tidak muncul di formulir baru, "
        "tetapi riwayat lama tetap terbaca.",
    )
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    diubah_pada = models.DateTimeField(auto_now=True)
    dibuat_oleh = models.TextField(blank=True, null=True)
    diubah_oleh = models.TextField(blank=True, null=True)

    class Meta:
        abstract = True


def _rapikan_email(email):
    return email.strip().lower() if email else email


class Departemen(ModelDasar):
    """master_departemen — departemen / unit kerja karyawan dan pemohon."""

    kode_departemen = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Departemen"
    )
    nama_departemen = models.CharField(
        max_length=100, unique=True, verbose_name="Nama Departemen"
    )

    class Meta:
        db_table = "master_departemen"
        verbose_name = "Departemen"
        verbose_name_plural = "Departemen"
        ordering = ["nama_departemen"]

    def __str__(self):
        return self.nama_departemen


class Gedung(ModelDasar):
    """master_gedung — gedung / building."""

    kode_gedung = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Gedung"
    )
    nama_gedung = models.CharField(max_length=100, verbose_name="Nama Gedung")
    alamat = models.TextField(blank=True, verbose_name="Alamat")
    urutan = models.IntegerField(default=0, verbose_name="Urutan Tampil")

    class Meta:
        db_table = "master_gedung"
        verbose_name = "Gedung"
        verbose_name_plural = "Gedung"
        ordering = ["urutan", "nama_gedung"]

    def __str__(self):
        return self.nama_gedung


class Area(ModelDasar):
    """master_area — area kerja di dalam satu gedung."""

    gedung = models.ForeignKey(
        Gedung,
        on_delete=models.RESTRICT,
        related_name="daftar_area",
        verbose_name="Gedung",
    )
    kode_area = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Area"
    )
    nama_area = models.CharField(max_length=100, verbose_name="Nama Area")
    keterangan = models.TextField(blank=True, verbose_name="Keterangan")
    urutan = models.IntegerField(default=0, verbose_name="Urutan Tampil")

    class Meta:
        db_table = "master_area"
        verbose_name = "Area"
        verbose_name_plural = "Area"
        ordering = ["gedung__urutan", "urutan", "nama_area"]
        constraints = [
            models.UniqueConstraint(
                fields=["gedung", "nama_area"],
                name="uniq_area_per_gedung",
            )
        ]

    def __str__(self):
        return f"{self.nama_area} ({self.gedung.nama_gedung})"


class Karyawan(ModelDasar):
    """master_karyawan — satu-satunya tabel orang.

    Staf, pemohon, pemberi kerja, Area Manager, petugas HSE, dan Direktur
    semuanya baris di tabel ini. Peran dibaca dari relasi: penyetuju area di
    PenyetujuArea, anggota kelompok HSE lewat departemennya, Direktur lewat
    penanda ``adalah_direktur``.
    """

    class JenisKaryawan(models.TextChoices):
        INTERNAL = "internal", "Internal"
        EKSTERNAL = "eksternal", "Eksternal"

    class SumberData(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        LDAP = "LDAP", "LDAP"

    nik = models.CharField(
        max_length=50,
        unique=True,
        blank=True,
        null=True,
        verbose_name="NIK",
        help_text="Nomor induk karyawan; boleh kosong untuk eksternal.",
    )
    nama_karyawan = models.CharField(
        max_length=150, verbose_name="Nama Karyawan"
    )
    email = models.EmailField(unique=True, verbose_name="Email")
    no_telepon = models.CharField(
        max_length=30, blank=True, verbose_name="No. Telepon"
    )
    departemen = models.ForeignKey(
        Departemen,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="daftar_karyawan",
        verbose_name="Departemen",
    )
    jabatan = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Jabatan",
        help_text="Untuk tampilan saja; hak Direktur tidak dibaca dari teks ini.",
    )
    adalah_direktur = models.BooleanField(
        default=False,
        verbose_name="Adalah Direktur",
        help_text="TRUE = boleh memutuskan tingkat Direktur.",
    )
    jenis_karyawan = models.CharField(
        max_length=10,
        choices=JenisKaryawan.choices,
        default=JenisKaryawan.INTERNAL,
        verbose_name="Jenis Karyawan",
    )
    ldap_dn = models.TextField(
        unique=True, blank=True, null=True, verbose_name="LDAP DN"
    )
    sumber_data = models.CharField(
        max_length=10,
        choices=SumberData.choices,
        default=SumberData.MANUAL,
        verbose_name="Sumber Data",
    )

    class Meta:
        db_table = "master_karyawan"
        verbose_name = "Karyawan"
        verbose_name_plural = "Karyawan"
        ordering = ["nama_karyawan"]

    def __str__(self):
        return self.nama_karyawan

    def save(self, *args, **kwargs):
        self.email = _rapikan_email(self.email)
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if self.email:
            self.email = _rapikan_email(self.email)


class Perusahaan(ModelDasar):
    """master_perusahaan — perusahaan / penyedia jasa eksternal."""

    kode_perusahaan = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Perusahaan"
    )
    nama_perusahaan = models.CharField(
        max_length=150, verbose_name="Nama Perusahaan"
    )
    alamat = models.TextField(blank=True, verbose_name="Alamat")
    nama_kontak = models.CharField(
        max_length=150, blank=True, verbose_name="Nama Kontak (PIC)"
    )
    email_kontak = models.EmailField(blank=True, verbose_name="Email Kontak")
    no_telepon_kontak = models.CharField(
        max_length=30, blank=True, verbose_name="No. Telepon Kontak"
    )

    class Meta:
        db_table = "master_perusahaan"
        verbose_name = "Perusahaan Eksternal"
        verbose_name_plural = "Perusahaan Eksternal"
        ordering = ["nama_perusahaan"]

    def __str__(self):
        return self.nama_perusahaan

    def save(self, *args, **kwargs):
        self.email_kontak = _rapikan_email(self.email_kontak)
        super().save(*args, **kwargs)


class JenisPekerjaan(ModelDasar):
    """master_jenis_pekerjaan — Kategori Pekerjaan (bukan kategori pemohon).

    Data master, bukan daftar tetap di kode. Administrator (HSE) dapat
    menambah / mengubah kategori beserta rinciannya tanpa programmer.
    Isi awal: Hot Work, Confined Space, Lifting Permit, Maintenance,
    Fall Protection.
    """

    kode_jenis = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Jenis"
    )
    nama_jenis = models.CharField(
        max_length=100, verbose_name="Nama Kategori Pekerjaan"
    )
    deskripsi = models.TextField(blank=True, verbose_name="Deskripsi")
    urutan = models.IntegerField(default=0, verbose_name="Urutan Tampil")

    class Meta:
        db_table = "master_jenis_pekerjaan"
        verbose_name = "Kategori Pekerjaan"
        verbose_name_plural = "Kategori Pekerjaan"
        ordering = ["urutan", "nama_jenis"]

    def __str__(self):
        return self.nama_jenis


class Apd(ModelDasar):
    """master_apd — daftar APD yang bisa dipilih di formulir.

    ``jenis_pekerjaan`` kosong = APD umum untuk semua kategori;
    terisi = APD khusus kategori itu saja.
    """

    jenis_pekerjaan = models.ForeignKey(
        JenisPekerjaan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="daftar_apd",
        verbose_name="Kategori Pekerjaan",
        help_text="Kosongkan untuk APD umum (semua kategori).",
    )
    kode_apd = models.CharField(
        max_length=20, unique=True, verbose_name="Kode APD"
    )
    nama_apd = models.CharField(max_length=100, verbose_name="Nama APD")
    urutan = models.IntegerField(default=0, verbose_name="Urutan Tampil")

    class Meta:
        db_table = "master_apd"
        verbose_name = "APD"
        verbose_name_plural = "APD"
        ordering = ["urutan", "nama_apd"]

    def __str__(self):
        return self.nama_apd


class ItemChecklist(ModelDasar):
    """master_item_checklist — definisi pertanyaan pemeriksaan per kategori."""

    jenis_pekerjaan = models.ForeignKey(
        JenisPekerjaan,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="daftar_item_checklist",
        verbose_name="Kategori Pekerjaan",
        help_text="Kosongkan untuk pertanyaan umum (semua kategori).",
    )
    kode_item = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Item"
    )
    teks_item = models.TextField(verbose_name="Teks Item")
    wajib = models.BooleanField(
        default=True,
        verbose_name="Wajib",
        help_text="TRUE = formulir tidak bisa dikirim sebelum item ini dijawab.",
    )
    urutan = models.IntegerField(default=0, verbose_name="Urutan Tampil")

    class Meta:
        db_table = "master_item_checklist"
        verbose_name = "Item Checklist"
        verbose_name_plural = "Item Checklist"
        ordering = ["urutan", "kode_item"]

    def __str__(self):
        return self.teks_item


class HariLibur(ModelDasar):
    """master_hari_libur — kalender hari libur pemicu aturan Direktur."""

    class JenisLibur(models.TextChoices):
        NASIONAL = "nasional", "Nasional"
        CUTI_BERSAMA = "cuti_bersama", "Cuti Bersama"
        PERUSAHAAN = "perusahaan", "Perusahaan"

    tanggal = models.DateField(unique=True, verbose_name="Tanggal")
    nama_hari_libur = models.CharField(
        max_length=150, verbose_name="Nama Hari Libur"
    )
    jenis_libur = models.CharField(
        max_length=15,
        choices=JenisLibur.choices,
        verbose_name="Jenis Libur",
    )
    # DDL memakai kolom generated dari tanggal; Django mengisinya di save().
    tahun = models.IntegerField(editable=False, verbose_name="Tahun")

    class Meta:
        db_table = "master_hari_libur"
        verbose_name = "Hari Libur"
        verbose_name_plural = "Hari Libur"
        ordering = ["tanggal"]

    def __str__(self):
        return f"{self.tanggal} — {self.nama_hari_libur}"

    def save(self, *args, **kwargs):
        if self.tanggal:
            self.tahun = self.tanggal.year
        super().save(*args, **kwargs)


class PenyetujuArea(ModelDasar):
    """master_penyetuju_area — pemetaan karyawan yang menyetujui suatu area."""

    area = models.ForeignKey(
        Area,
        on_delete=models.RESTRICT,
        related_name="daftar_penyetuju",
        verbose_name="Area",
    )
    karyawan = models.ForeignKey(
        Karyawan,
        on_delete=models.RESTRICT,
        related_name="area_yang_disetujui",
        verbose_name="Karyawan",
    )

    class Meta:
        db_table = "master_penyetuju_area"
        verbose_name = "Penyetuju Area"
        verbose_name_plural = "Penyetuju Area"
        ordering = ["area__nama_area", "karyawan__nama_karyawan"]
        constraints = [
            models.UniqueConstraint(
                fields=["area", "karyawan"],
                name="uniq_penyetuju_per_area",
            )
        ]

    def __str__(self):
        return f"{self.karyawan.nama_karyawan} → {self.area.nama_area}"


class ItemChecklistPenutupan(ModelDasar):
    """master_item_checklist_penutupan — definisi item Formulir Penutupan.

    Satu daftar tunggal untuk semua izin — sengaja TANPA FK ke
    Kategori Pekerjaan. Isi awal: "Apakah area sudah bersih?" dan
    "Apakah peralatan sudah dirapikan?".
    """

    kode_item = models.CharField(
        max_length=20, unique=True, verbose_name="Kode Item"
    )
    teks_item = models.TextField(verbose_name="Teks Item")
    wajib = models.BooleanField(
        default=True,
        verbose_name="Wajib",
        help_text="TRUE = formulir tidak bisa dikirim sebelum item ini dijawab.",
    )
    urutan = models.IntegerField(default=0, verbose_name="Urutan Tampil")

    class Meta:
        db_table = "master_item_checklist_penutupan"
        verbose_name = "Item Checklist Penutupan"
        verbose_name_plural = "Item Checklist Penutupan"
        ordering = ["urutan", "kode_item"]

    def __str__(self):
        return self.teks_item
