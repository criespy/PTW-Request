"""Formulir Konsol Admin — satu ModelForm per tabel master."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import (
    validate_password,
)
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db import IntegrityError, transaction

from data_master.models import (
    Apd,
    Area,
    Departemen,
    Gedung,
    HariLibur,
    ItemChecklist,
    ItemChecklistPenutupan,
    JenisPekerjaan,
    Karyawan,
    PenyetujuArea,
    Perusahaan,
)
from permohonan.models import PengaturanSistem, Pengguna

User = get_user_model()
from permohonan.tampilan import (
    KUNCI_NAMA_PERUSAHAAN,
    KUNCI_WARNA_PRIMER,
    KUNCI_WARNA_SEKUNDER,
    bersihkan_nama_perusahaan,
    bersihkan_warna,
    validasi_berkas_logo,
)

# (model, field yang bisa diubah admin)
FORMULIR_MASTER = {
    "gedung": (Gedung, ["kode_gedung", "nama_gedung", "alamat", "urutan", "aktif"]),
    "area": (Area, ["gedung", "kode_area", "nama_area", "keterangan", "urutan", "aktif"]),
    "departemen": (Departemen, ["kode_departemen", "nama_departemen", "aktif"]),
    "karyawan": (
        Karyawan,
        [
            "nik",
            "nama_karyawan",
            "email",
            "no_telepon",
            "departemen",
            "jabatan",
            "adalah_direktur",
            "jenis_karyawan",
            "aktif",
        ],
    ),
    "perusahaan": (
        Perusahaan,
        [
            "kode_perusahaan",
            "nama_perusahaan",
            "alamat",
            "nama_kontak",
            "email_kontak",
            "no_telepon_kontak",
            "aktif",
        ],
    ),
    "penyetuju-area": (PenyetujuArea, ["area", "karyawan", "aktif"]),
    "jenis-pekerjaan": (
        JenisPekerjaan,
        ["kode_jenis", "nama_jenis", "deskripsi", "urutan", "aktif"],
    ),
    "apd": (Apd, ["jenis_pekerjaan", "kode_apd", "nama_apd", "urutan", "aktif"]),
    "checklist": (
        ItemChecklist,
        ["jenis_pekerjaan", "kode_item", "teks_item", "wajib", "urutan", "aktif"],
    ),
    "hari-libur": (
        HariLibur,
        ["tanggal", "nama_hari_libur", "jenis_libur", "aktif"],
    ),
    "checklist-penutupan": (
        ItemChecklistPenutupan,
        ["kode_item", "teks_item", "wajib", "urutan", "aktif"],
    ),
}


def _bersihkan_email(form, nama_field):
    email = form.cleaned_data.get(nama_field)
    return email.strip().lower() if email else email


def buat_formulir_master(model, fields):
    """Bangun ModelForm untuk satu tabel master.

    Dibangun dengan ``type()`` karena badan class bersarang tidak dapat
    melihat argumen fungsi pembungkusnya (aturan scope class Python).
    """

    def clean_email(self):
        return _bersihkan_email(self, "email")

    def clean_email_kontak(self):
        return _bersihkan_email(self, "email_kontak")

    meta = type(
        "Meta",
        (),
        {
            "model": model,
            "fields": fields,
            "widgets": {
                "deskripsi": forms.Textarea(attrs={"rows": 3}),
                "keterangan": forms.Textarea(attrs={"rows": 3}),
                "alamat": forms.Textarea(attrs={"rows": 2}),
                "teks_item": forms.Textarea(attrs={"rows": 3}),
            },
        },
    )
    return type(
        "FormulirMaster",
        (forms.ModelForm,),
        {
            "Meta": meta,
            "clean_email": clean_email,
            "clean_email_kontak": clean_email_kontak,
        },
    )


# Judul & kolom daftar per fungsi (dipakai template daftar).
DAFTAR_MASTER = {
    "gedung": ("Gedung", Gedung, [("kode_gedung", "Kode"), ("nama_gedung", "Nama"), ("alamat", "Alamat")]),
    "area": ("Area", Area, [("gedung", "Gedung"), ("kode_area", "Kode"), ("nama_area", "Nama")]),
    "departemen": ("Departemen", Departemen, [("kode_departemen", "Kode"), ("nama_departemen", "Nama")]),
    "karyawan": (
        "Karyawan",
        Karyawan,
        [("nama_karyawan", "Nama"), ("email", "Email"), ("departemen", "Departemen"), ("jabatan", "Jabatan")],
    ),
    "perusahaan": (
        "Perusahaan Eksternal",
        Perusahaan,
        [("kode_perusahaan", "Kode"), ("nama_perusahaan", "Nama"), ("nama_kontak", "Kontak")],
    ),
    "penyetuju-area": (
        "Penyetuju Area",
        PenyetujuArea,
        [("area", "Area"), ("karyawan", "Karyawan")],
    ),
    "jenis-pekerjaan": (
        "Kategori Pekerjaan",
        JenisPekerjaan,
        [("kode_jenis", "Kode"), ("nama_jenis", "Nama"), ("deskripsi", "Deskripsi")],
    ),
    "apd": (
        "APD",
        Apd,
        [("kode_apd", "Kode"), ("nama_apd", "Nama"), ("jenis_pekerjaan", "Kategori")],
    ),
    "checklist": (
        "Item Checklist",
        ItemChecklist,
        [("kode_item", "Kode"), ("teks_item", "Teks Item"), ("jenis_pekerjaan", "Kategori"), ("wajib", "Wajib")],
    ),
    "hari-libur": (
        "Hari Libur",
        HariLibur,
        [("tanggal", "Tanggal"), ("nama_hari_libur", "Nama"), ("jenis_libur", "Jenis")],
    ),
    "checklist-penutupan": (
        "Item Checklist Penutupan",
        ItemChecklistPenutupan,
        [("kode_item", "Kode"), ("teks_item", "Teks Item"), ("wajib", "Wajib")],
    ),
}


def _karyawan_tanpa_akun():
    """Karyawan aktif yang belum punya akun Pengguna (satu akun maks)."""
    return Karyawan.objects.filter(
        aktif=True, akun_pengguna__isnull=True
    ).order_by("nama_karyawan")


def _auth_tanpa_akun():
    """Akun auth.User yang belum punya baris Pengguna."""
    return User.objects.exclude(
        username__in=Pengguna.objects.values("username")
    ).order_by("username")


class FormulirPenggunaBaru(forms.Form):
    """Buat akun login baru + baris Pengguna dalam satu transaksi.

    Aturan peran (keputusan eksplisit): peran ADMIN di Pengguna BUKAN
    superuser Django. Akun baru dibuat sebagai auth.User biasa
    (``is_superuser=False``); peran ADMIN/HSE boleh kelola data master
    operasional, tetapi kelola pengguna & Pengaturan Sistem tetap hanya
    superuser Django (lihat ``boleh_kelola_pengguna``). Akun superuser
    hanya lahir dari ``createsuperuser`` — atau dari menautkan akun
    superuser yang sudah ada (lihat ``FormulirTautkanPengguna``).

    Sumber login hanya LOKAL: LDAP disiapkan tetapi belum aktif
    (``LDAP_AKTIF=false``), jadi tidak ada pilihan LDAP di sini.
    """

    karyawan = forms.ModelChoiceField(
        queryset=_karyawan_tanpa_akun(),
        label="Karyawan",
        empty_label="— Pilih karyawan —",
        help_text="Hanya karyawan aktif yang belum punya akun. "
        "Satu karyawan maks. satu akun; nama, email, dan departemen "
        "selalu dibaca dari Karyawan ini.",
    )
    username = forms.CharField(
        max_length=150,
        label="Username",
        help_text="Unik di auth.User dan Pengguna. Dipakai untuk login.",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    peran = forms.ChoiceField(
        choices=Pengguna.Peran.choices,
        label="Peran",
        help_text="ADMIN boleh kelola data master; HSE masuk antrean "
        "persetujuan; PENGAWAS hanya lihat. Bukan superuser Django.",
    )
    kata_sandi = forms.CharField(
        label="Kata Sandi",
        widget=forms.PasswordInput(render_value=False),
        help_text="Minimal 8 karakter, tidak boleh terlalu umum atau "
        "seluruhnya angka (validator kata sandi Django).",
    )
    konfirmasi_kata_sandi = forms.CharField(
        label="Konfirmasi Kata Sandi",
        widget=forms.PasswordInput(render_value=False),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Queryset dinilai ulang tiap buka halaman — karyawan yang
        # baru ditautkan langsung hilang dari pilihan.
        self.fields["karyawan"].queryset = _karyawan_tanpa_akun()

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if not username:
            raise forms.ValidationError("Username wajib diisi.")
        UnicodeUsernameValidator()(username)
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Username sudah dipakai.")
        if Pengguna.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Username sudah dipakai.")
        return username

    def clean_karyawan(self):
        karyawan = self.cleaned_data.get("karyawan")
        if karyawan is not None and Pengguna.objects.filter(
            karyawan=karyawan
        ).exists():
            raise forms.ValidationError(
                "Karyawan ini sudah punya akun — pilih karyawan lain."
            )
        return karyawan

    def clean(self):
        data = super().clean()
        sandi = data.get("kata_sandi")
        konfirmasi = data.get("konfirmasi_kata_sandi")
        if sandi and konfirmasi and sandi != konfirmasi:
            self.add_error(
                "konfirmasi_kata_sandi",
                "Konfirmasi kata sandi tidak cocok.",
            )
        if sandi:
            try:
                validate_password(
                    sandi,
                    user=User(username=data.get("username", "")),
                )
            except forms.ValidationError as exc:
                self.add_error("kata_sandi", exc)
        return data

    @transaction.atomic
    def simpan(self):
        """Buat auth.User + Pengguna — keduanya, atau tidak sama sekali."""
        data = self.cleaned_data
        karyawan = data["karyawan"]
        User.objects.create_user(
            username=data["username"],
            email=karyawan.email,
            password=data["kata_sandi"],
        )
        return Pengguna.objects.create(
            username=data["username"],
            karyawan=karyawan,
            peran=data["peran"],
            sumber_login=Pengguna.SumberLogin.LOKAL,
        )


class FormulirTautkanPengguna(forms.Form):
    """Tautkan auth.User yang sudah ada ke Karyawan — tanpa ubah sandi.

    Untuk akun superuser dari ``createsuperuser`` yang tidak tampil di
    daftar Pengguna: form ini hanya membuat baris Pengguna; auth.User
    (termasuk kata sandi dan status superuser-nya) tidak disentuh sama
    sekali. Akun superuser yang ditautkan tetap superuser — ia tetap
    boleh kelola pengguna & Pengaturan Sistem.
    """

    pengguna_auth = forms.ModelChoiceField(
        queryset=_auth_tanpa_akun(),
        label="Akun Login",
        empty_label="— Pilih akun login —",
        help_text="Hanya akun auth.User yang belum punya baris Pengguna. "
        "Kata sandi dan status superuser akun ini tidak diubah.",
    )
    karyawan = forms.ModelChoiceField(
        queryset=_karyawan_tanpa_akun(),
        label="Karyawan",
        empty_label="— Pilih karyawan —",
        help_text="Hanya karyawan aktif yang belum punya akun.",
    )
    peran = forms.ChoiceField(
        choices=Pengguna.Peran.choices,
        label="Peran",
        help_text="Peran di Pengguna. Bila akun yang ditautkan adalah "
        "superuser Django, ia tetap superuser apa pun peran ini.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pengguna_auth"].queryset = _auth_tanpa_akun()
        self.fields["karyawan"].queryset = _karyawan_tanpa_akun()

    def clean_pengguna_auth(self):
        auth = self.cleaned_data.get("pengguna_auth")
        if auth is not None and Pengguna.objects.filter(
            username=auth.username
        ).exists():
            raise forms.ValidationError(
                "Akun ini sudah tertaut ke Karyawan — pilih akun lain."
            )
        return auth

    def clean_karyawan(self):
        karyawan = self.cleaned_data.get("karyawan")
        if karyawan is not None and Pengguna.objects.filter(
            karyawan=karyawan
        ).exists():
            raise forms.ValidationError(
                "Karyawan ini sudah punya akun — pilih karyawan lain."
            )
        return karyawan

    @transaction.atomic
    def simpan(self):
        """Hanya buat baris Pengguna — auth.User tidak disentuh."""
        data = self.cleaned_data
        return Pengguna.objects.create(
            username=data["pengguna_auth"].username,
            karyawan=data["karyawan"],
            peran=data["peran"],
            sumber_login=Pengguna.SumberLogin.LOKAL,
        )


class FormulirPengaturan(forms.ModelForm):
    """Ubah nilai satu kunci pengaturan sistem (superuser saja).

    Kunci tampilan (warna primer/sekunder, nama perusahaan) divalidasi
    seperti di FormulirTampilan — nilai tidak valid tidak pernah
    tersimpan, jadi halaman selalu merender warna/nama yang benar.
    """

    class Meta:
        model = PengaturanSistem
        fields = ["nilai", "deskripsi"]
        widgets = {"nilai": forms.TextInput(attrs={"size": 60})}

    def clean_nilai(self):
        nilai = self.cleaned_data.get("nilai", "")
        kunci = self.instance.kunci if self.instance else ""
        if kunci in (KUNCI_WARNA_PRIMER, KUNCI_WARNA_SEKUNDER):
            return bersihkan_warna(nilai)
        if kunci == KUNCI_NAMA_PERUSAHAAN:
            return bersihkan_nama_perusahaan(nilai)
        return nilai


class FormulirTampilan(forms.Form):
    """Warna tema + nama perusahaan (Pengaturan Sistem, superuser saja).

    Disimpan sebagai tiga kunci pengaturan_sistem (warna_primer,
    warna_sekunder, nama_perusahaan) — tanpa migrasi, tanpa redeploy.
    Template merender pemilih warna (``<input type="color">``) di
    samping kolom teks hex; keduanya disinkronkan JavaScript di
    halaman, tetapi validasi yang menentukan adalah di server sini.
    """

    warna_primer = forms.CharField(
        max_length=7,
        label="Warna Primer",
        help_text="Kode hex 6 digit, contoh #0b3d5c (bawaan: navy). "
        "Dipakai tombol/lencana primer, tautan, judul, dan sidebar.",
        widget=forms.TextInput(
            attrs={
                "placeholder": "#0b3d5c",
                "inputmode": "text",
                "autocomplete": "off",
                "spellcheck": "false",
            }
        ),
    )
    warna_sekunder = forms.CharField(
        max_length=7,
        label="Warna Sekunder",
        help_text="Kode hex 6 digit, contoh #f2b705 (bawaan: kuning "
        "safety). Dipakai tombol utama dan aksen merek.",
        widget=forms.TextInput(
            attrs={
                "placeholder": "#f2b705",
                "inputmode": "text",
                "autocomplete": "off",
                "spellcheck": "false",
            }
        ),
    )
    nama_perusahaan = forms.CharField(
        max_length=100,
        label="Nama Perusahaan",
        help_text="Merek di Konsol, halaman publik, kop PDF, dan email. "
        "Maks. 100 karakter, tanpa <, >, \" atau baris baru.",
        widget=forms.TextInput(attrs={"size": 60, "autocomplete": "off"}),
    )

    def clean_warna_primer(self):
        return bersihkan_warna(self.cleaned_data.get("warna_primer"))

    def clean_warna_sekunder(self):
        return bersihkan_warna(self.cleaned_data.get("warna_sekunder"))

    def clean_nama_perusahaan(self):
        return bersihkan_nama_perusahaan(
            self.cleaned_data.get("nama_perusahaan")
        )


class FormulirLogo(forms.Form):
    """Unggah logo perusahaan (Pengaturan Tampilan, superuser saja).

    Disimpan sebagai satu berkas ``logo/logo.<ext>`` di MEDIA_ROOT;
    unggah ulang menimpa logo lama. Validasi isi (tanda awal format,
    ukuran) ada di ``validasi_berkas_logo`` — SVG ditolak.
    """

    logo = forms.FileField(
        label="Logo Perusahaan",
        help_text="PNG, JPG, atau WebP, maks. 2 MB. SVG tidak diterima. "
        "Logo tampil di sidebar Konsol, halaman masuk, dan halaman publik "
        "menggantikan tanda EP.",
    )

    def clean_logo(self):
        return validasi_berkas_logo(self.cleaned_data.get("logo"))


class FormulirEmail(forms.Form):
    """Parameter server email SMTP (superuser saja).

    Kata sandi tidak pernah ditampilkan kembali: field selalu kosong
    saat halaman dibuka; kosong saat simpan = pertahankan kata sandi
    yang tersimpan (bukan menghapusnya).
    """

    aktif = forms.BooleanField(
        required=False,
        label="Aktifkan SMTP",
        help_text="Bila aktif dan host terisi, semua email PTW dikirim "
        "lewat server ini. Bila tidak aktif, email memakai backend "
        "bawaan (konsol di pengembangan).",
    )
    host = forms.CharField(
        max_length=255,
        required=False,
        label="Host Server SMTP",
        help_text="Contoh: mail.expertpath.id. Wajib bila SMTP diaktifkan.",
    )
    port = forms.IntegerField(
        min_value=1,
        max_value=65535,
        initial=587,
        label="Port",
        help_text="1–65535. Umumnya 587 (STARTTLS) atau 465 (SSL).",
    )
    pengguna = forms.CharField(
        max_length=255,
        required=False,
        label="Nama Pengguna SMTP",
        help_text="Contoh: form@expertpath.id. Kosongkan bila server "
        "tidak butuh autentikasi.",
    )
    sandi = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        label="Kata Sandi SMTP",
        help_text="Kosongkan untuk memakai kata sandi yang tersimpan. "
        "Kata sandi tersimpan tidak pernah ditampilkan.",
    )
    gunakan_tls = forms.BooleanField(
        required=False,
        initial=True,
        label="Gunakan TLS (STARTTLS)",
    )
    gunakan_ssl = forms.BooleanField(
        required=False,
        label="Gunakan SSL",
        help_text="TLS dan SSL tidak boleh aktif bersamaan.",
    )
    pengirim = forms.EmailField(
        required=False,
        label="Alamat Pengirim (From)",
        help_text="Alamat yang tampil sebagai pengirim email PTW.",
    )
    balas_ke = forms.EmailField(
        required=False,
        label="Balas Ke (Reply-To)",
        help_text="Opsional — balasan email PTW dikirim ke alamat ini.",
    )

    def clean(self):
        data = super().clean()
        if data.get("aktif") and not (data.get("host") or "").strip():
            self.add_error(
                "host", "Host server SMTP wajib diisi bila SMTP diaktifkan."
            )
        if data.get("gunakan_tls") and data.get("gunakan_ssl"):
            self.add_error(
                "gunakan_ssl",
                "TLS dan SSL tidak boleh aktif bersamaan — pilih salah satu.",
            )
        return data
