"""Formulir Konsol Admin — satu ModelForm per tabel master."""

from django import forms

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
from permohonan.models import PengaturanSistem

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


class FormulirPengaturan(forms.ModelForm):
    """Ubah nilai satu kunci pengaturan sistem (superuser saja)."""

    class Meta:
        model = PengaturanSistem
        fields = ["nilai", "deskripsi"]
        widgets = {"nilai": forms.TextInput(attrs={"size": 60})}
