"""
Formulir pengajuan publik — Sistem Manajemen Permit, ExpertPath Indonesia.

Satu formulir Django menggantikan formulir n8n (Rencana §5.1). Semua
aturan ditegakkan ulang di server oleh ``clean()`` + ``validasi_jadwal()``
— pemeriksaan browser saja tidak cukup.
"""

from django import forms
from django.core.exceptions import ValidationError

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
)
from permohonan.alur_kerja import (
    _rapikan_email,
    perlu_persetujuan_direktur,
    validasi_jadwal,
)
from permohonan.models import KategoriPemohon


class FormulirPengajuan(forms.Form):
    """Formulir Pengajuan Izin Kerja Risiko Tinggi (tanpa login)."""

    kategori_pemohon = forms.ChoiceField(
        choices=KategoriPemohon.choices,
        widget=forms.RadioSelect,
        label="Kategori Pemohon",
        help_text="Internal = tim sendiri; Eksternal = penyedia jasa.",
    )
    nama_pemohon = forms.CharField(max_length=150, label="Nama Pemohon")
    email_pemohon = forms.EmailField(label="Email Pemohon")
    no_telepon_pemohon = forms.CharField(
        max_length=30, required=False, label="No. Telepon Pemohon"
    )
    departemen = forms.ModelChoiceField(
        queryset=Departemen.objects.filter(aktif=True),
        required=False,
        label="Departemen Pemohon",
        help_text="Wajib untuk pemohon Internal.",
    )
    perusahaan = forms.ModelChoiceField(
        queryset=Perusahaan.objects.filter(aktif=True),
        required=False,
        label="Nama Perusahaan / Penyedia Jasa",
        help_text="Wajib untuk pemohon Eksternal.",
    )
    nama_pemberi_kerja = forms.CharField(
        max_length=150, label="Nama Pemberi Kerja"
    )
    email_pemberi_kerja = forms.EmailField(label="Email Pemberi Kerja")
    gedung = forms.ModelChoiceField(
        queryset=Gedung.objects.filter(aktif=True), label="Gedung"
    )
    area = forms.ModelChoiceField(
        queryset=Area.objects.filter(aktif=True), label="Area"
    )
    tanggal_mulai = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}), label="Dari Tanggal"
    )
    tanggal_selesai = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}), label="Sampai Tanggal"
    )
    jam_mulai = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}), label="Jam Mulai"
    )
    jam_selesai = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}), label="Jam Selesai"
    )
    jumlah_pekerja = forms.IntegerField(
        min_value=1, label="Jumlah Pekerja"
    )
    nama_pekerja = forms.CharField(
        widget=forms.Textarea(
            attrs={"rows": 4, "placeholder": "Satu nama per baris"}
        ),
        label="Nama Pekerja",
        help_text="Satu nama per baris; jumlahnya harus sama dengan "
        "jumlah pekerja.",
    )
    jenis_pekerjaan = forms.ModelMultipleChoiceField(
        queryset=JenisPekerjaan.objects.filter(aktif=True),
        widget=forms.CheckboxSelectMultiple,
        label="Kategori Pekerjaan",
        help_text="Pilih satu atau lebih dari data master.",
    )
    uraian_pekerjaan = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Uraian pekerjaan untuk kategori yang dipilih",
            }
        ),
        required=False,
        label="Uraian Pekerjaan",
        help_text="Bila lebih dari satu kategori dipilih, isi uraian "
        "per kategori pada kolom yang muncul.",
    )
    apd = forms.ModelMultipleChoiceField(
        queryset=Apd.objects.filter(aktif=True),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="APD yang Disediakan",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Daftar checklist & APD yang tampil mengikuti kategori yang
        # dipilih — dihitung ulang dari data master saat formulir dibuka
        # dan saat dikirim, bukan daftar tetap di kode (Rencana §5.1).
        self.fields["apd"].queryset = Apd.objects.filter(
            aktif=True
        ).order_by("urutan", "nama_apd")

    # ---------------------------------------------------------- bantuan
    def _item_checklist_terpilih(self):
        """Item checklist untuk kategori yang dipilih + item umum."""
        jenis_terpilih = self.cleaned_data.get("jenis_pekerjaan")
        if not jenis_terpilih:
            return ItemChecklist.objects.none()
        return ItemChecklist.objects.filter(aktif=True).filter(
            models_Q_jenis(jenis_terpilih)
        ).order_by("urutan", "kode_item")

    def clean_email_pemohon(self):
        return _rapikan_email(self.cleaned_data["email_pemohon"])

    def clean_email_pemberi_kerja(self):
        return _rapikan_email(self.cleaned_data["email_pemberi_kerja"])

    def clean(self):
        data = super().clean()
        # --- kategori pemohon menentukan asal yang wajib diisi.
        kategori = data.get("kategori_pemohon")
        if kategori == KategoriPemohon.INTERNAL and not data.get("departemen"):
            self.add_error(
                "departemen", "Departemen wajib diisi untuk pemohon Internal."
            )
        if kategori == KategoriPemohon.EXTERNAL and not data.get("perusahaan"):
            self.add_error(
                "perusahaan",
                "Nama perusahaan wajib diisi untuk pemohon Eksternal.",
            )
        # --- penjaga persetujuan diri sendiri (Rencana §4).
        if data.get("email_pemberi_kerja") and data.get("email_pemohon"):
            if data["email_pemberi_kerja"] == data["email_pemohon"]:
                self.add_error(
                    "email_pemberi_kerja",
                    "Email Pemberi Kerja tidak boleh sama dengan "
                    "email pemohon.",
                )
        # --- area memang milik gedung yang dipilih.
        if data.get("gedung") and data.get("area"):
            if data["area"].gedung_id != data["gedung"].pk:
                self.add_error(
                    "area", "Area yang dipilih bukan bagian dari Gedung ini."
                )
        # --- jadwal: tidak backdated, maksimal 7 hari.
        if data.get("tanggal_mulai") and data.get("tanggal_selesai"):
            try:
                validasi_jadwal(data["tanggal_mulai"], data["tanggal_selesai"])
            except ValidationError as exc:
                self.add_error("tanggal_mulai", exc)
        # --- pekerja: nama sesuai jumlah.
        nama_pekerja = []
        if data.get("nama_pekerja"):
            nama_pekerja = [
                baris.strip()
                for baris in data["nama_pekerja"].splitlines()
                if baris.strip()
            ]
        if data.get("jumlah_pekerja") and nama_pekerja:
            if len(nama_pekerja) != data["jumlah_pekerja"]:
                self.add_error(
                    "nama_pekerja",
                    f"Jumlah nama pekerja ({len(nama_pekerja)}) harus sama "
                    f"dengan jumlah pekerja ({data['jumlah_pekerja']}).",
                )
        data["nama_pekerja"] = nama_pekerja
        # --- uraian per kategori (kolom uraian_<pk> dari template).
        uraian_per_jenis = {}
        for jenis in data.get("jenis_pekerjaan") or []:
            teks = (self.data.get(f"uraian_{jenis.pk}") or "").strip()
            if not teks:
                teks = (data.get("uraian_pekerjaan") or "").strip()
            if not teks:
                self.add_error(
                    "uraian_pekerjaan",
                    f"Uraian pekerjaan untuk {jenis.nama_jenis} wajib diisi.",
                )
            uraian_per_jenis[str(jenis.pk)] = teks
        data["uraian_per_jenis"] = uraian_per_jenis
        # --- jawaban checklist (checklist_<pk> = ya/tidak,
        #     keterangan_<pk> = teks).
        jawaban = {}
        for item in self._item_checklist_terpilih():
            nilai = (self.data.get(f"checklist_{item.pk}") or "").strip()
            keterangan = (self.data.get(f"keterangan_{item.pk}") or "").strip()
            if item.wajib and nilai not in ("ya", "tidak"):
                self.add_error(
                    None,
                    f"Item checklist wajib dijawab: {item.teks_item}",
                )
            elif nilai in ("ya", "tidak"):
                jawaban[item.pk] = (nilai, keterangan)
        data["jawaban_checklist"] = jawaban
        # --- penanda Direktur, dinilai server saat pengajuan.
        if (
            data.get("tanggal_mulai")
            and data.get("tanggal_selesai")
            and data.get("jam_selesai")
        ):
            perlu, alasan = perlu_persetujuan_direktur(
                data["tanggal_mulai"],
                data["tanggal_selesai"],
                data.get("jam_selesai"),
            )
            data["perlu_persetujuan_direktur"] = perlu
            data["alasan_memerlukan_direktur"] = alasan
        # --- tautkan pemohon / pemberi kerja ke Karyawan bila ada.
        if data.get("email_pemohon"):
            data["pemohon_karyawan"] = Karyawan.objects.filter(
                email=data["email_pemohon"], aktif=True
            ).first()
        if data.get("email_pemberi_kerja"):
            data["pemberi_kerja_karyawan"] = Karyawan.objects.filter(
                email=data["email_pemberi_kerja"], aktif=True
            ).first()
        return data


def models_Q_jenis(jenis_terpilih):
    """Q: item umum (tanpa kategori) atau milik kategori terpilih."""
    from django.db.models import Q

    return Q(jenis_pekerjaan__isnull=True) | Q(
        jenis_pekerjaan__in=jenis_terpilih
    )


class FormulirPenutupan(forms.Form):
    """Formulir Penutupan — satu formulir tunggal untuk semua permit.

    Daftar periksa dibaca dari master_item_checklist_penutupan saat
    formulir dibuka (Rencana §5.5), bukan daftar tetap di kode.
    Identitas permit terisi otomatis dari permit dan tidak dapat diubah.
    """

    tanggal_selesai_aktual = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}),
        label="Tanggal Pekerjaan Selesai",
    )
    jam_selesai_aktual = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}),
        label="Jam Pekerjaan Selesai",
    )
    ada_insiden = forms.BooleanField(
        required=False,
        label="Ada insiden, kecelakaan, atau kerusakan selama pekerjaan",
    )
    uraian_insiden = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        label="Uraian Insiden",
        help_text="Wajib diisi bila ada insiden.",
    )
    catatan_penutupan = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        label="Catatan Hasil / Sisa Pekerjaan",
    )
    pernyataan = forms.BooleanField(
        required=True,
        label="Saya menyatakan isi Formulir Penutupan ini benar.",
    )

    def __init__(self, *args, permohonan=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.permohonan = permohonan

    def _item_penutupan(self):
        return ItemChecklistPenutupan.objects.filter(
            aktif=True
        ).order_by("urutan", "kode_item")

    def clean(self):
        data = super().clean()
        # --- jawaban checklist penutupan (penutupan_<pk> = ya/tidak,
        #     keterangan_tutup_<pk> = teks).
        jawaban = {}
        for item in self._item_penutupan():
            nilai = (self.data.get(f"penutupan_{item.pk}") or "").strip()
            keterangan = (
                self.data.get(f"keterangan_tutup_{item.pk}") or ""
            ).strip()
            if item.wajib and nilai not in ("ya", "tidak"):
                self.add_error(
                    None,
                    f"Item checklist penutupan wajib dijawab: "
                    f"{item.teks_item}",
                )
            elif item.wajib and nilai == "tidak" and not keterangan:
                self.add_error(
                    None,
                    "Keterangan wajib diisi bila jawaban \"Tidak\" pada "
                    f"item wajib: {item.teks_item}",
                )
            elif nilai in ("ya", "tidak"):
                jawaban[item.pk] = (nilai, keterangan)
        data["jawaban_penutupan"] = jawaban
        # --- insiden wajib diuraikan.
        if data.get("ada_insiden") and not (data.get("uraian_insiden") or "").strip():
            self.add_error(
                "uraian_insiden",
                "Uraian insiden wajib diisi bila ada insiden.",
            )
        # --- tanggal selesai aktual tidak boleh di masa depan.
        if data.get("tanggal_selesai_aktual"):
            from django.utils import timezone

            if data["tanggal_selesai_aktual"] > timezone.localdate():
                self.add_error(
                    "tanggal_selesai_aktual",
                    "Tanggal selesai aktual tidak boleh di masa depan.",
                )
        return data
