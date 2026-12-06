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
    apd_lainnya,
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
    # Nama / email pemohon TIDAK required di level field — untuk
    # INTERNAL keduanya diisi dari Karyawan pengguna login (lihat
    # clean()), untuk EKSTERNAL diwajibkan di clean().
    nama_pemohon = forms.CharField(
        max_length=150, required=False, label="Nama Pemohon"
    )
    email_pemohon = forms.EmailField(required=False, label="Email Pemohon")
    no_telepon_pemohon = forms.CharField(
        max_length=30, required=False, label="No. Telepon Pemohon"
    )
    departemen = forms.ModelChoiceField(
        queryset=Departemen.objects.filter(aktif=True),
        required=False,
        label="Departemen Pemohon",
        help_text="Wajib untuk pemohon Internal.",
    )
    perusahaan = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(
            attrs={
                "list": "daftar-perusahaan",
                "placeholder": "Pilih dari daftar atau ketik nama baru",
            }
        ),
        label="Nama Perusahaan / Penyedia Jasa",
        help_text="Wajib untuk pemohon Eksternal. Pilih perusahaan yang "
        "sudah terdaftar, atau ketik nama baru — perusahaan baru akan "
        "didaftarkan saat pengajuan disimpan.",
    )
    pemberi_kerja_karyawan = forms.ModelChoiceField(
        queryset=Karyawan.objects.filter(aktif=True),
        label="Nama Pemberi Kerja",
        help_text="Ketik minimal 3 huruf nama, lalu pilih dari hasil "
        "pencarian. Nama yang diketik tanpa dipilih tidak diterima.",
    )
    email_pemberi_kerja = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"readonly": True}),
        label="Email Pemberi Kerja",
        help_text="Terisi otomatis dari email Karyawan yang dipilih.",
    )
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
    apd = forms.ModelMultipleChoiceField(
        queryset=Apd.objects.filter(aktif=True),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="APD yang Disediakan",
    )
    apd_lainnya_teks = forms.CharField(
        max_length=150,
        required=False,
        label="APD Lainnya",
        help_text="Wajib diisi bila APD Lainnya dipilih.",
    )

    def __init__(self, *args, pengguna_karyawan=None, **kwargs):
        """``pengguna_karyawan`` = Karyawan pengguna yang sedang login.

        Bila ada, empat field pemohon (nama, email, telepon, departemen)
        diisi awal dari Karyawan itu dan dikunci (readonly/disabled) —
        untuk pengajuan INTERNAL nilainya selalu diambil dari sini,
        bukan dari yang diketik browser.
        """
        self.karyawan_pengguna = pengguna_karyawan
        super().__init__(*args, **kwargs)
        # Daftar checklist & APD yang tampil mengikuti kategori yang
        # dipilih — dihitung ulang dari data master saat formulir dibuka
        # dan saat dikirim, bukan daftar tetap di kode (Rencana §5.1).
        self.fields["apd"].queryset = Apd.objects.filter(
            aktif=True
        ).order_by("urutan", "nama_apd")
        if pengguna_karyawan is not None:
            self.fields["nama_pemohon"].initial = (
                pengguna_karyawan.nama_karyawan
            )
            self.fields["email_pemohon"].initial = pengguna_karyawan.email
            self.fields["no_telepon_pemohon"].initial = (
                pengguna_karyawan.no_telepon or ""
            )
            if pengguna_karyawan.departemen_id:
                self.fields["departemen"].initial = (
                    pengguna_karyawan.departemen_id
                )
            for nama_field in (
                "nama_pemohon",
                "email_pemohon",
                "no_telepon_pemohon",
            ):
                self.fields[nama_field].widget.attrs["readonly"] = True
            self.fields["departemen"].widget.attrs["disabled"] = True

    # ---------------------------------------------------------- bantuan
    def _item_checklist_terpilih(self):
        """Item checklist untuk kategori yang dipilih + item umum."""
        jenis_terpilih = self.cleaned_data.get("jenis_pekerjaan")
        if not jenis_terpilih:
            return ItemChecklist.objects.none()
        return ItemChecklist.objects.filter(aktif=True).filter(
            models_Q_jenis(jenis_terpilih)
        ).order_by("urutan", "kode_item")

    def urutan_jenis_dipilih(self):
        """Kategori yang dicentang, dalam urutan dicentang pengguna.

        Diambil dari urutan pengiriman ``jenis_pekerjaan`` (POST),
        bukan dari urutan master — urutan centang inilah yang dipakai
        pengelompokan checklist. Bila formulir belum terikat, urutan
        master yang dipakai.
        """
        pks = []
        mentah_list = self.data.getlist("jenis_pekerjaan") if hasattr(
            self.data, "getlist"
        ) else self.data.get("jenis_pekerjaan")
        if isinstance(mentah_list, str):
            mentah_list = [mentah_list]
        for mentah in mentah_list or []:
            try:
                pk = int(mentah)
            except (TypeError, ValueError):
                continue
            if pk not in pks:
                pks.append(pk)
        if not pks:
            return list(self.cleaned_data.get("jenis_pekerjaan") or [])
        urutan = {pk: i for i, pk in enumerate(pks)}
        jenis = list(
            JenisPekerjaan.objects.filter(pk__in=pks, aktif=True)
        )
        jenis.sort(key=lambda j: urutan.get(j.pk, len(urutan)))
        return jenis

    def kelompok_checklist(self):
        """Checklist dikelompokkan per kategori: [(jenis|None, [item])].

        Kelompok umum (tanpa kategori) paling dulu, lalu tiap kategori
        yang dicentang dalam urutan dicentang — semua item kategori
        pertama tampil dulu, baru kategori berikutnya. Dipakai template
        dan divalidasi per kategori di ``clean()``.
        """
        kelompok = []
        umum = list(
            ItemChecklist.objects.filter(
                aktif=True, jenis_pekerjaan__isnull=True
            ).order_by("urutan", "kode_item")
        )
        if umum:
            kelompok.append((None, umum))
        for jenis in self.urutan_jenis_dipilih():
            item = list(
                ItemChecklist.objects.filter(
                    aktif=True, jenis_pekerjaan=jenis
                ).order_by("urutan", "kode_item")
            )
            if item:
                kelompok.append((jenis, item))
        return kelompok

    def clean_email_pemohon(self):
        return _rapikan_email(self.cleaned_data.get("email_pemohon") or "")

    def clean_email_pemberi_kerja(self):
        # Nilai dari browser selalu diabaikan — clean() mengisinya dari
        # Karyawan yang dipilih (lihat butir 3).
        return _rapikan_email(self.cleaned_data.get("email_pemberi_kerja") or "")

    def _selesaikan_perusahaan(self, data):
        """Selesaikan field perusahaan (kombinasi pilih / ketik baru).

        Mengembalikan perusahaan yang dipakai, atau None bila nama baru
        yang akan didaftarkan saat pengajuan disimpan
        (``data["perusahaan_baru"]``).
        """
        mentah = (data.get("perusahaan") or "").strip()
        if data.get("kategori_pemohon") != KategoriPemohon.EXTERNAL:
            data["perusahaan"] = None
            data["perusahaan_baru"] = ""
            return None
        if not mentah:
            self.add_error(
                "perusahaan",
                "Nama perusahaan wajib diisi untuk pemohon Eksternal.",
            )
            return None
        if mentah.isdigit():
            cocok = Perusahaan.objects.filter(
                pk=int(mentah), aktif=True
            ).first()
            if cocok is not None:
                data["perusahaan"] = cocok
                data["perusahaan_baru"] = ""
                return cocok
        cocok = (
            Perusahaan.objects.filter(nama_perusahaan__iexact=mentah)
            .order_by("-aktif", "nama_perusahaan")
            .first()
        )
        if cocok is not None:
            data["perusahaan"] = cocok
            data["perusahaan_baru"] = ""
            return cocok
        data["perusahaan"] = None
        data["perusahaan_baru"] = mentah
        return None

    def clean(self):
        data = super().clean()
        # --- INTERNAL: pemohon dikunci ke Karyawan pengguna login.
        #     Nilai apa pun yang dikirim browser untuk keempat field
        #     pemohon diabaikan; tanpa Karyawan tertaut, pengajuan
        #     Internal ditolak dengan galat formulir (bukan 500 dari
        #     ck_kategori_pemohon_konsisten).
        kategori = data.get("kategori_pemohon")
        if kategori == KategoriPemohon.INTERNAL:
            karyawan = self.karyawan_pengguna
            if karyawan is None:
                self.add_error(
                    None,
                    "Untuk pengajuan Internal, Anda harus login dengan "
                    "akun yang terhubung ke data Karyawan.",
                )
                data["pemohon_karyawan"] = None
            else:
                data["pemohon_karyawan"] = karyawan
                data["nama_pemohon"] = karyawan.nama_karyawan
                data["email_pemohon"] = _rapikan_email(karyawan.email)
                data["no_telepon_pemohon"] = karyawan.no_telepon or ""
                data["departemen"] = karyawan.departemen
        elif kategori == KategoriPemohon.EXTERNAL:
            data["pemohon_karyawan"] = None
            if not (data.get("nama_pemohon") or "").strip():
                self.add_error(
                    "nama_pemohon",
                    "Nama Pemohon wajib diisi untuk pemohon Eksternal.",
                )
            if not data.get("email_pemohon"):
                self.add_error(
                    "email_pemohon",
                    "Email Pemohon wajib diisi untuk pemohon Eksternal.",
                )
        # --- kategori pemohon menentukan asal yang wajib diisi.
        if kategori == KategoriPemohon.INTERNAL and not data.get("departemen"):
            self.add_error(
                "departemen", "Departemen wajib diisi untuk pemohon Internal."
            )
        self._selesaikan_perusahaan(data)
        # --- Pemberi Kerja harus Karyawan yang dipilih dari pencarian;
        #     email selalu diambil dari Karyawan itu, bukan dari browser.
        karyawan_pk = data.get("pemberi_kerja_karyawan")
        if karyawan_pk is None:
            if "pemberi_kerja_karyawan" not in self.errors:
                self.add_error(
                    "pemberi_kerja_karyawan",
                    "Pilih Pemberi Kerja dari hasil pencarian (ketik minimal "
                    "3 huruf nama). Nama yang diketik tanpa dipilih tidak "
                    "diterima.",
                )
        else:
            data["nama_pemberi_kerja"] = karyawan_pk.nama_karyawan
            data["email_pemberi_kerja"] = _rapikan_email(karyawan_pk.email)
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
        #     Tidak ada lagi uraian umum — tiap kategori wajib punya
        #     uraiannya sendiri.
        uraian_per_jenis = {}
        for jenis in data.get("jenis_pekerjaan") or []:
            teks = (self.data.get(f"uraian_{jenis.pk}") or "").strip()
            if not teks:
                self.add_error(
                    None,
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
        # --- APD Lainnya: bila dipilih, teksnya wajib diisi.
        lainnya = apd_lainnya()
        teks_lainnya = (data.get("apd_lainnya_teks") or "").strip()
        if lainnya is not None and lainnya in (data.get("apd") or []):
            if not teks_lainnya:
                self.add_error(
                    "apd_lainnya_teks",
                    "Isi APD Lainnya bila APD Lainnya dipilih.",
                )
            data["apd_lainnya"] = teks_lainnya
        else:
            data["apd_lainnya"] = ""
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
        # --- pemohon_karyawan sudah ditetapkan di awal clean():
        #     INTERNAL dari Karyawan pengguna login, EKSTERNAL None.
        #     Tidak ada lagi pencocokan lewat email — itulah yang
        #     dulu diam-diam menghasilkan None lalu 500.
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
