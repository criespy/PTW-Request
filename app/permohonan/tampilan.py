"""
Tampilan — warna tema, nama perusahaan, dan logo perusahaan dari
Pengaturan Sistem.

Satu-satunya sumber kebenaran untuk:
- warna primer (kunci ``warna_primer``, bawaan navy ``#0b3d5c``),
- warna sekunder (kunci ``warna_sekunder``, bawaan kuning safety
  ``#f2b705``),
- nama perusahaan (kunci ``nama_perusahaan``, bawaan
  ``"ExpertPath Indonesia"`` — kunci yang sama sudah dipakai kop PDF
  sejak Slice 3, kini juga dipakai merek Konsol, halaman publik, dan
  email),
- logo perusahaan (kunci ``logo_perusahaan``, bawaan kosong = tanda
  merek "EP" — berkas gambar di ``MEDIA_ROOT/logo/``, dilayani view
  publik ``logo-perusahaan``; SVG ditolak karena bisa membawa skrip).

Template membaca nilai lewat prosesor konteks
``prosesor_tampilan`` (didaftarkan di ``config.settings``); kode
Python (email, PDF) memakai fungsi ``baca_*`` di sini. Nilai yang
tersimpan tetapi tidak valid (mis. diubah lewat formulir umum dengan
nilai lama) tidak pernah dirender — selalu jatuh ke bawaan.
"""

import re

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import DatabaseError
from django.urls import reverse

KUNCI_WARNA_PRIMER = "warna_primer"
KUNCI_WARNA_SEKUNDER = "warna_sekunder"
KUNCI_NAMA_PERUSAHAAN = "nama_perusahaan"
KUNCI_LOGO_PERUSAHAAN = "logo_perusahaan"

WARNA_PRIMER_BAWAAN = "#0b3d5c"
WARNA_SEKUNDER_BAWAAN = "#f2b705"
NAMA_PERUSAHAAN_BAWAAN = "ExpertPath Indonesia"

PANJANG_NAMA_MAKS = 100

# Logo: maks. 2 MB, PNG/JPEG/WebP saja. SVG ditolak — berkas SVG bisa
# membawa skrip aktif dan dilayani sebagai berkas tersendiri, jadi
# tidak aman diterima dari unggahan admin.
UKURAN_LOGO_MAKS = 2_000_000
EKSTENSI_LOGO = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
# Tanda awal (magic bytes) tiap format — validasi isi, bukan hanya nama.
TANDA_LOGO = {
    "png": b"\x89PNG\r\n\x1a\n",
    "jpg": b"\xff\xd8\xff",
    "jpeg": b"\xff\xd8\xff",
    "webp": b"RIFF",
}
DIREKTORI_LOGO = "logo"

POLA_HEXA = re.compile(r"^#[0-9a-fA-F]{6}$")


def warna_hex_valid(nilai):
    """Apakah ``nilai`` warna hex valid (``#RRGGBB``)?"""
    return isinstance(nilai, str) and POLA_HEXA.match(nilai.strip()) is not None


def bersihkan_warna(nilai):
    """Normalisasi warna hex ke huruf kecil, atau ValidationError."""
    teks = (nilai or "").strip()
    if not warna_hex_valid(teks):
        raise ValidationError(
            "Warna harus kode hex 6 digit, contoh #0b3d5c."
        )
    return teks.lower()


def bersihkan_nama_perusahaan(nilai):
    """Normalisasi nama perusahaan, atau ValidationError.

    Nama wajib tidak kosong, maks. 100 karakter, tanpa karakter yang
    bisa membentuk HTML (``<``, ``>``, ``"``) atau baris baru — nama
    dipakai di merek halaman, subjek email, dan nama tampil pengirim,
    jadi tidak boleh mengandung markup.
    """
    teks = (nilai or "").strip()
    if not teks:
        raise ValidationError("Nama perusahaan wajib diisi.")
    if len(teks) > PANJANG_NAMA_MAKS:
        raise ValidationError(
            f"Nama perusahaan maks. {PANJANG_NAMA_MAKS} karakter."
        )
    if any(karakter in teks for karakter in '<>"\n\r'):
        raise ValidationError(
            "Nama perusahaan tidak boleh mengandung <, >, \" atau baris baru."
        )
    return teks


def _baca_pengaturan():
    """Baca kunci tampilan dalam satu query (dict kunci → nilai).

    Bila tabel belum ada (mis. sebelum migrasi pertama) kembalikan
    dict kosong — pemanggil memakai bawaan, halaman tetap dirender.
    """
    from permohonan.models import PengaturanSistem

    try:
        return dict(
            PengaturanSistem.objects.filter(
                kunci__in=(
                    KUNCI_WARNA_PRIMER,
                    KUNCI_WARNA_SEKUNDER,
                    KUNCI_NAMA_PERUSAHAAN,
                    KUNCI_LOGO_PERUSAHAAN,
                )
            ).values_list("kunci", "nilai")
        )
    except DatabaseError:
        return {}


def baca_warna_primer(nilai_tersimpan=None):
    """Warna primer: tersimpan & valid, atau bawaan navy."""
    if nilai_tersimpan is None:
        nilai_tersimpan = _baca_pengaturan().get(KUNCI_WARNA_PRIMER)
    if warna_hex_valid(nilai_tersimpan):
        return nilai_tersimpan.strip().lower()
    return WARNA_PRIMER_BAWAAN


def baca_warna_sekunder(nilai_tersimpan=None):
    """Warna sekunder: tersimpan & valid, atau bawaan kuning safety."""
    if nilai_tersimpan is None:
        nilai_tersimpan = _baca_pengaturan().get(KUNCI_WARNA_SEKUNDER)
    if warna_hex_valid(nilai_tersimpan):
        return nilai_tersimpan.strip().lower()
    return WARNA_SEKUNDER_BAWAAN


def baca_nama_perusahaan(nilai_tersimpan=None):
    """Nama perusahaan: tersimpan & valid, atau bawaan."""
    if nilai_tersimpan is None:
        nilai_tersimpan = _baca_pengaturan().get(KUNCI_NAMA_PERUSAHAAN)
    try:
        return bersihkan_nama_perusahaan(nilai_tersimpan)
    except (ValidationError, TypeError):
        return NAMA_PERUSAHAAN_BAWAAN


def _jalur_logo_valid(nilai):
    """Apakah ``nilai`` jalur logo yang sah (``logo/logo.<ekstensi>``)?"""
    if not isinstance(nilai, str):
        return False
    nilai = nilai.strip()
    if "/" in nilai.rsplit("/", 1)[-1]:
        return False
    bagian = nilai.split("/")
    if len(bagian) != 2 or bagian[0] != DIREKTORI_LOGO:
        return False
    nama, _, ekstensi = bagian[1].rpartition(".")
    return bool(nama) and ekstensi.lower() in EKSTENSI_LOGO


_TIDAK_DIBERIKAN = object()


def baca_logo_perusahaan(nilai_tersimpan=_TIDAK_DIBERIKAN):
    """Jalur relatif logo tersimpan yang sah dan berkasnya ada, atau "".

    Kosong = tidak ada logo → template memakai tanda merek "EP".
    """
    if nilai_tersimpan is _TIDAK_DIBERIKAN:
        nilai_tersimpan = _baca_pengaturan().get(KUNCI_LOGO_PERUSAHAAN)
    if not _jalur_logo_valid(nilai_tersimpan):
        return ""
    jalur = nilai_tersimpan.strip()
    if not default_storage.exists(jalur):
        return ""
    return jalur


def url_logo_perusahaan(nilai_tersimpan=_TIDAK_DIBERIKAN):
    """URL view publik logo (``/logo-perusahaan/``), atau "" bila kosong."""
    if baca_logo_perusahaan(nilai_tersimpan):
        return reverse("logo-perusahaan")
    return ""


def validasi_berkas_logo(berkas):
    """Validasi berkas logo unggahan, atau ValidationError.

    Ekstensi PNG/JPG/WebP, isi cocok dengan tanda awal format, ukuran
    maks. 2 MB. SVG ditolak (bisa membawa skrip aktif).
    """
    if berkas is None:
        raise ValidationError("Pilih berkas logo.")
    nama = (getattr(berkas, "name", "") or "").strip()
    ekstensi = nama.rsplit(".", 1)[-1].lower() if "." in nama else ""
    if ekstensi not in EKSTENSI_LOGO:
        raise ValidationError(
            "Logo harus PNG, JPG, atau WebP. SVG tidak diterima."
        )
    if berkas.size > UKURAN_LOGO_MAKS:
        raise ValidationError(
            f"Logo maks. {UKURAN_LOGO_MAKS // 1_000_000} MB."
        )
    awal = berkas.read(12)
    berkas.seek(0)
    tanda = TANDA_LOGO[ekstensi]
    if not awal.startswith(tanda):
        raise ValidationError("Berkas bukan gambar yang valid.")
    if ekstensi == "webp" and awal[8:12] != b"WEBP":
        raise ValidationError("Berkas bukan gambar WebP yang valid.")
    return berkas


def simpan_logo_perusahaan(berkas, diubah_oleh=""):
    """Simpan logo unggahan (sudah tervalidasi) sebagai logo/logo.<ext>.

    Nama berkas tetap sehingga unggah ulang menimpa logo lama; logo
    lama dengan ekstensi lain dihapus. Mengembalikan jalur relatif.
    """
    from permohonan.models import PengaturanSistem

    validasi_berkas_logo(berkas)
    ekstensi = berkas.name.rsplit(".", 1)[-1].lower()
    jalur_baru = f"{DIREKTORI_LOGO}/logo.{ekstensi}"
    logo_lama = baca_logo_perusahaan()
    if logo_lama and logo_lama != jalur_baru and default_storage.exists(logo_lama):
        default_storage.delete(logo_lama)
    if default_storage.exists(jalur_baru):
        default_storage.delete(jalur_baru)
    default_storage.save(jalur_baru, berkas)
    PengaturanSistem.objects.update_or_create(
        kunci=KUNCI_LOGO_PERUSAHAAN,
        defaults={"nilai": jalur_baru, "diubah_oleh": diubah_oleh},
    )
    return jalur_baru


def hapus_logo_perusahaan():
    """Hapus berkas logo dan kosongkan pengaturannya (kembali ke "EP")."""
    from permohonan.models import PengaturanSistem

    logo = baca_logo_perusahaan()
    if logo and default_storage.exists(logo):
        default_storage.delete(logo)
    PengaturanSistem.objects.update_or_create(
        kunci=KUNCI_LOGO_PERUSAHAAN, defaults={"nilai": ""}
    )


def _hex_ke_rgb(nilai_hex):
    """``#RRGGBB`` → ``(r, g, b)``."""
    nilai_hex = nilai_hex.lstrip("#")
    return tuple(int(nilai_hex[i : i + 2], 16) for i in (0, 2, 4))


def _campur_warna(nilai_hex, lain_hex, rasio):
    """Campur dua warna hex; ``rasio`` = bagian ``nilai_hex`` (0–1)."""
    r1, g1, b1 = _hex_ke_rgb(nilai_hex)
    r2, g2, b2 = _hex_ke_rgb(lain_hex)
    return "#%02x%02x%02x" % (
        round(r1 * rasio + r2 * (1 - rasio)),
        round(g1 * rasio + g2 * (1 - rasio)),
        round(b1 * rasio + b2 * (1 - rasio)),
    )


def _rgb_teks(nilai_hex):
    """``#RRGGBB`` → triplet ``"r, g, b"`` untuk variabel CSS ``-rgb``."""
    return ", ".join(str(bagian) for bagian in _hex_ke_rgb(nilai_hex))


def konteks_tampilan():
    """Nilai tampilan untuk template (dipakai prosesor konteks)."""
    tersimpan = _baca_pengaturan()
    primer = baca_warna_primer(tersimpan.get(KUNCI_WARNA_PRIMER))
    sekunder = baca_warna_sekunder(tersimpan.get(KUNCI_WARNA_SEKUNDER))
    return {
        "warna_primer": primer,
        "warna_primer_rgb": _rgb_teks(primer),
        # Varian terang/gelap primer untuk Tabler (latar lt di tema
        # terang, latar lt di tema gelap).
        "warna_primer_terang_rgb": _rgb_teks(
            _campur_warna(primer, "#ffffff", 0.10)
        ),
        "warna_primer_gelap_rgb": _rgb_teks(
            _campur_warna(primer, "#000000", 0.75)
        ),
        "warna_sekunder": sekunder,
        "warna_sekunder_rgb": _rgb_teks(sekunder),
        "nama_perusahaan": baca_nama_perusahaan(
            tersimpan.get(KUNCI_NAMA_PERUSAHAAN)
        ),
        "logo_perusahaan": url_logo_perusahaan(
            tersimpan.get(KUNCI_LOGO_PERUSAHAAN)
        ),
    }


def prosesor_tampilan(request):
    """Prosesor konteks: warna + nama perusahaan di semua template."""
    return konteks_tampilan()


def tanda_tangan_email():
    """Penutup email: ``— Sistem Manajemen Permit, <Nama>``."""
    return f"— Sistem Manajemen Permit, {baca_nama_perusahaan()}\n"


def format_pengirim(pengirim):
    """Alamat pengirim dengan nama tampil perusahaan.

    ``"Nama Perusahaan" <alamat>`` bila ``pengirim`` alamat polos;
    None bila kosong; dibiarkan apa adanya bila sudah mengandung
    nama tampil (``<...>``).
    """
    pengirim = (pengirim or "").strip()
    if not pengirim:
        return None
    if "<" in pengirim:
        return pengirim
    return f'"{baca_nama_perusahaan()}" <{pengirim}>'


def simpan_tampilan(warna_primer, warna_sekunder, nama_perusahaan,
                    diubah_oleh=""):
    """Simpan ketiga nilai tampilan (sudah tervalidasi formulir).

    Tanpa redeploy/restart — pembacaan berikutnya langsung memakai
    nilai baru. Mengembalikan dict nilai yang disimpan.
    """
    from permohonan.models import PengaturanSistem

    nilai = {
        KUNCI_WARNA_PRIMER: bersihkan_warna(warna_primer),
        KUNCI_WARNA_SEKUNDER: bersihkan_warna(warna_sekunder),
        KUNCI_NAMA_PERUSAHAAN: bersihkan_nama_perusahaan(nama_perusahaan),
    }
    for kunci, isi in nilai.items():
        PengaturanSistem.objects.update_or_create(
            kunci=kunci,
            defaults={"nilai": isi, "diubah_oleh": diubah_oleh},
        )
    return nilai
