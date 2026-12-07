"""
Pengaturan email SMTP — Sistem Manajemen Permit, ExpertPath Indonesia.

Parameter SMTP disimpan di ``pengaturan_sistem`` (bukan tabel baru) dan
diatur lewat Konsol Admin (khusus superuser). Kata sandi SMTP TIDAK
pernah disimpan mentah: nilainya dienkripsi Fernet dengan kunci yang
diturunkan dari ``SECRET_KEY`` (PBKDF2-HMAC-SHA256), jadi kunci yang
sama di server lain tidak bisa membukanya dan tokennya tidak berguna
tanpa ``SECRET_KEY`` deployment ini.

Pengiriman email (``alur_kerja._kirim_email``) memakai parameter ini
bila SMTP diaktifkan dan host terisi; bila tidak, perilaku lama tetap
berlaku (backend dari settings — konsol di pengembangan).
"""

import base64
import logging

from django.conf import settings
from django.core.mail import EmailMessage, get_connection

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from permohonan.models import PengaturanSistem
from permohonan.tampilan import baca_nama_perusahaan, format_pengirim

logger = logging.getLogger(__name__)

# Kunci pengaturan_sistem untuk email.
KUNCI_AKTIF = "email_aktif"
KUNCI_HOST = "email_host"
KUNCI_PORT = "email_port"
KUNCI_PENGGUNA = "email_pengguna"
KUNCI_SANDI = "email_sandi"
KUNCI_GUNAKAN_TLS = "email_gunakan_tls"
KUNCI_GUNAKAN_SSL = "email_gunakan_ssl"
KUNCI_PENGIRIM = "email_pengirim"  # sudah ada sejak Slice 1
KUNCI_BALAS_KE = "email_balas_ke"

# Nilai sandi tersimpan selalu diawali penanda ini; nilai mentah lama
# (bila pernah ada) dianggap tidak ada — tidak pernah dibaca mentah.
AWALAN_TERENKRIPSI = "fernet:"

# Jeda minimum antar uji kirim per sesi (detik) — sekali klik, tanpa
# pengulangan latar belakang.
JEDA_UJI_DETIK = 30


def _nilai_bool(teks, bawaan=False):
    if teks is None:
        return bawaan
    return str(teks).strip().lower() in ("1", "true", "ya", "yes", "on")


def _kunci_fernet():
    """Kunci Fernet dari SECRET_KEY deployment ini (bukan dari data)."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"ptw-email-sandi-v1",
        iterations=200_000,
    )
    return base64.urlsafe_b64encode(
        kdf.derive(settings.SECRET_KEY.encode("utf-8"))
    )


def enkripsi_sandi(sandi):
    """Enkripsi kata sandi SMTP untuk disimpan; string kosong tetap kosong."""
    if not sandi:
        return ""
    token = Fernet(_kunci_fernet()).encrypt(sandi.encode("utf-8"))
    return AWALAN_TERENKRIPSI + token.decode("ascii")


def dekripsi_sandi(nilai):
    """Dekripsi kata sandi tersimpan; gagal / bukan token → string kosong.

    Nilai mentah (tanpa awalan) sengaja TIDAK dikembalikan — bila ada
    yang pernah menyimpan sandi mentah, ia dianggap tidak ada.
    """
    if not nilai or not str(nilai).startswith(AWALAN_TERENKRIPSI):
        return ""
    try:
        return (
            Fernet(_kunci_fernet())
            .decrypt(str(nilai)[len(AWALAN_TERENKRIPSI):].encode("ascii"))
            .decode("utf-8")
        )
    except InvalidToken:
        logger.warning("Kata sandi SMTP tersimpan tidak dapat didekripsi.")
        return ""


def _baca_kunci(kunci, bawaan=""):
    try:
        return PengaturanSistem.objects.get(kunci=kunci).nilai
    except PengaturanSistem.DoesNotExist:
        return bawaan


def baca_pengaturan_email():
    """Baca semua parameter email SMTP dari pengaturan_sistem."""
    port_teks = _baca_kunci(KUNCI_PORT, "587")
    try:
        port = int(port_teks)
    except (TypeError, ValueError):
        port = 587
    return {
        "aktif": _nilai_bool(_baca_kunci(KUNCI_AKTIF, "false")),
        "host": _baca_kunci(KUNCI_HOST, "").strip(),
        "port": port,
        "pengguna": _baca_kunci(KUNCI_PENGGUNA, "").strip(),
        "sandi_terisi": bool(_baca_kunci(KUNCI_SANDI, "")),
        "sandi": dekripsi_sandi(_baca_kunci(KUNCI_SANDI, "")),
        "gunakan_tls": _nilai_bool(_baca_kunci(KUNCI_GUNAKAN_TLS, "true")),
        "gunakan_ssl": _nilai_bool(_baca_kunci(KUNCI_GUNAKAN_SSL, "false")),
        "pengirim": _baca_kunci(KUNCI_PENGIRIM, "").strip().lower(),
        "balas_ke": _baca_kunci(KUNCI_BALAS_KE, "").strip().lower(),
    }


def simpan_pengaturan_email(data, diubah_oleh=""):
    """Simpan parameter email; kata sandi hanya ditulis bila tidak kosong.

    ``data`` adalah dict hasil formulir (kunci sama seperti
    ``baca_pengaturan_email`` tanpa ``sandi_terisi``). Aturan kosong =
    simpan berlaku di sini: ``sandi`` kosong berarti pertahankan kata
    sandi yang sudah tersimpan — tidak pernah menghapusnya.
    """
    pasangan = [
        (KUNCI_AKTIF, "true" if data.get("aktif") else "false"),
        (KUNCI_HOST, (data.get("host") or "").strip()),
        (KUNCI_PORT, str(data.get("port") or 587)),
        (KUNCI_PENGGUNA, (data.get("pengguna") or "").strip()),
        (KUNCI_GUNAKAN_TLS, "true" if data.get("gunakan_tls") else "false"),
        (KUNCI_GUNAKAN_SSL, "true" if data.get("gunakan_ssl") else "false"),
        (KUNCI_PENGIRIM, (data.get("pengirim") or "").strip().lower()),
        (KUNCI_BALAS_KE, (data.get("balas_ke") or "").strip().lower()),
    ]
    for kunci, nilai in pasangan:
        PengaturanSistem.objects.update_or_create(
            kunci=kunci,
            defaults={"nilai": nilai, "diubah_oleh": diubah_oleh},
        )
    sandi_baru = data.get("sandi") or ""
    if sandi_baru:
        PengaturanSistem.objects.update_or_create(
            kunci=KUNCI_SANDI,
            defaults={
                "nilai": enkripsi_sandi(sandi_baru),
                "diubah_oleh": diubah_oleh,
            },
        )


def koneksi_smtp_dari_pengaturan():
    """Koneksi SMTP dari parameter tersimpan, atau None bila belum diatur.

    Mengembalikan None bila SMTP tidak aktif atau host kosong — pemanggil
    lalu memakai backend bawaan settings. Melempar ValueError bila
    TLS dan SSL sama-sama aktif (tidak boleh terjadi lewat formulir).
    """
    cfg = baca_pengaturan_email()
    if not cfg["aktif"] or not cfg["host"]:
        return None
    if cfg["gunakan_tls"] and cfg["gunakan_ssl"]:
        raise ValueError(
            "TLS dan SSL tidak boleh aktif bersamaan pada pengaturan email."
        )
    return get_connection(
        backend="django.core.mail.backends.smtp.EmailBackend",
        host=cfg["host"],
        port=cfg["port"],
        username=cfg["pengguna"] or None,
        password=cfg["sandi"] or None,
        use_tls=cfg["gunakan_tls"],
        use_ssl=cfg["gunakan_ssl"],
        fail_silently=False,
    )


def _bersihkan_pesan_error(pesan, sandi=""):
    """Buang kata sandi (dan token terenkripsinya) dari pesan error.

    Pesan error SMTP kadang menggemakan kredensial; jangan pernah
    menampilkannya ke pengguna.
    """
    teks = str(pesan)[:500]
    if sandi:
        teks = teks.replace(sandi, "***")
    if AWALAN_TERENKRIPSI in teks:
        # Potong dari penanda token sampai spasi berikutnya.
        bagian = teks.split(AWALAN_TERENKRIPSI, 1)
        ekor = bagian[1].split(" ", 1)
        teks = bagian[0] + "***" + (" " + ekor[1] if len(ekor) > 1 else "")
    return teks


def kirim_email_uji(penerima):
    """Kirim satu email uji ke ``penerima`` memakai parameter tersimpan.

    Mengembalikan ``(berhasil, pesan)`` — pesan aman ditampilkan di UI
    (tanpa kata sandi). Tidak mengirim ke siapa pun selain penerima.
    """
    cfg = baca_pengaturan_email()
    if not cfg["aktif"] or not cfg["host"]:
        return (
            False,
            "SMTP belum dikonfigurasi — aktifkan dan isi host server "
            "di Pengaturan Email, lalu simpan.",
        )
    pengirim = cfg["pengirim"] or getattr(
        settings, "DEFAULT_FROM_EMAIL", ""
    )
    try:
        koneksi = koneksi_smtp_dari_pengaturan()
        pesan = EmailMessage(
            subject=f"Uji Email — {baca_nama_perusahaan()}",
            body=(
                "Ini email uji dari Sistem Manajemen Permit "
                f"{baca_nama_perusahaan()}.\n\n"
                "Bila Anda menerima email ini, parameter SMTP di "
                "Pengaturan Email sudah benar."
            ),
            from_email=format_pengirim(pengirim),
            to=[penerima],
            reply_to=[cfg["balas_ke"]] if cfg["balas_ke"] else None,
            connection=koneksi,
        )
        pesan.send()
    except Exception as exc:  # noqa: BLE001 — pesan error ditampilkan ke admin
        return (
            False,
            "Gagal mengirim email uji: "
            + _bersihkan_pesan_error(exc, cfg["sandi"]),
        )
    return (True, f"Email uji terkirim ke {penerima}.")
