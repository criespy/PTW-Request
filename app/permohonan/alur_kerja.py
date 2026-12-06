"""
Layanan alur kerja — Sistem Manajemen Permit, ExpertPath Indonesia.

Satu tempat untuk semua perubahan status dan aturan alur (Rencana §7):
view tidak pernah memperbarui status secara langsung.

Slice 2: pengajuan + mesin persetujuan (Pemberi Kerja → Area → HSE →
Direktur bersyarat). Formulir Penutupan datang di Slice 3.
"""

import hashlib
import logging
from datetime import date, time, timedelta

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from data_master.models import (
    Apd,
    Area,
    HariLibur,
    ItemChecklist,
    ItemChecklistPenutupan,
    JenisPekerjaan,
    Karyawan,
    PenyetujuArea,
    Perusahaan,
)
from permohonan.format_jam import format_jam
from permohonan.models import (
    DasarKelayakan,
    KategoriPemohon,
    Keputusan,
    LogAudit,
    PengaturanSistem,
    PermohonanChecklist,
    PermohonanApd,
    PermohonanIzinKerja,
    PermohonanPekerja,
    PermohonanPekerjaan,
    PermohonanPenutupan,
    PermohonanPenutupanChecklist,
    PermohonanPersetujuan,
    PermohonanPersetujuanPenutupan,
    StatusPenutupan,
    StatusPermohonan,
    TingkatPersetujuan,
    UrutanNomorIzin,
)
from permohonan.pengaturan_email import koneksi_smtp_dari_pengaturan

# Urutan tingkat persetujuan pembuka (Rencana §4).
TINGKAT_BERURUTAN = [
    TingkatPersetujuan.PEMBERI_KERJA,
    TingkatPersetujuan.AREA,
    TingkatPersetujuan.HSE,
    TingkatPersetujuan.DIREKTUR,
]

STATUS_TINGKAT = {
    TingkatPersetujuan.PEMBERI_KERJA: StatusPermohonan.MENUNGGU_PEMBERI_KERJA,
    TingkatPersetujuan.AREA: StatusPermohonan.MENUNGGU_AREA,
    TingkatPersetujuan.HSE: StatusPermohonan.MENUNGGU_HSE,
    TingkatPersetujuan.DIREKTUR: StatusPermohonan.MENUNGGU_DIREKTUR,
}

# Tautan persetujuan berlaku 30 hari sejak email tahap dikirim.
MASA_BERLAKU_TOKEN_HARI = 30

GARAM_TOKEN = "persetujuan-ptw"

logger = logging.getLogger(__name__)


def apd_lainnya():
    """APD "Lainnya" — baris master bernama Others / Other / Lainnya.

    Dipakai formulir pengajuan (teks bebas) dan penyimpanan snapshot.
    Mengembalikan None bila master belum punya baris semacam itu.
    """
    from django.db.models import Q

    return (
        Apd.objects.filter(aktif=True)
        .filter(
            Q(nama_apd__iexact="others")
            | Q(nama_apd__iexact="other")
            | Q(nama_apd__iexact="lainnya")
        )
        .order_by("urutan", "nama_apd")
        .first()
    )


def _dapatkan_atau_buat_perusahaan(nama):
    """Cari perusahaan berdasarkan nama (tanpa memperhatikan huruf
    besar/kecil); bila belum ada, daftarkan sebagai perusahaan baru.

    Kode dibuat berurutan (PRSH-001, PRSH-002, ...) — sama polanya
    dengan kode master lain yang dibuat server. Tidak pernah membuat
    duplikat untuk nama yang sama.
    """
    nama = (nama or "").strip()
    ada = (
        Perusahaan.objects.filter(nama_perusahaan__iexact=nama)
        .order_by("-aktif", "nama_perusahaan")
        .first()
    )
    if ada is not None:
        return ada
    nomor = Perusahaan.objects.count() + 1
    while True:
        kode = f"PRSH-{nomor:03d}"
        try:
            return Perusahaan.objects.create(
                kode_perusahaan=kode, nama_perusahaan=nama
            )
        except IntegrityError:
            nomor += 1


# ------------------------------------------------------------------ nomor
def terbitkan_nomor_permit(kategori_pemohon, tanggal=None):
    """Terbitkan nomor permit berikutnya untuk kategori & bulan pengajuan.

    Format: ``PTW/INT/<tahun>/<bulan>/<nomor urut 4 digit>`` untuk
    INTERNAL dan ``PTW/EXT/...`` untuk EKSTERNAL. Nomor urut di-reset
    setiap bulan dan tidak pernah dipakai ulang di dalam bulan yang sama.

    Penghitung dinaikkan secara atomik (``SELECT ... FOR UPDATE``) dalam
    transaksi yang sama dengan pembuatan permohonan, sehingga dua
    pengajuan bersamaan tidak pernah mendapat nomor yang sama.
    """
    if tanggal is None:
        tanggal = date.today()
    kode = "INT" if kategori_pemohon == KategoriPemohon.INTERNAL else "EXT"
    with transaction.atomic():
        urutan, _ = UrutanNomorIzin.objects.select_for_update().get_or_create(
            kategori_pemohon=kategori_pemohon,
            tahun=tanggal.year,
            bulan=tanggal.month,
            defaults={"nomor_terakhir": 0},
        )
        urutan.nomor_terakhir += 1
        urutan.save(update_fields=["nomor_terakhir", "diubah_pada"])
        nomor = urutan.nomor_terakhir
    return f"PTW/{kode}/{tanggal.year}/{tanggal.month:02d}/{nomor:04d}"


# ------------------------------------------------------------------ jadwal
def validasi_jadwal(tanggal_mulai, tanggal_selesai, hari_ini=None):
    """Periksa jadwal pengajuan (Rencana §4, ``validasi_jadwal()``).

    - Tidak dapat backdated: tanggal mulai tidak boleh sebelum hari
      pengajuan (Asia/Jakarta).
    - Masa berlaku maksimal 7 hari kalender inklusif.
    - Tanggal selesai tidak boleh sebelum tanggal mulai.

    Melempar ``ValidationError`` bila ada aturan yang dilanggar.
    """
    if hari_ini is None:
        hari_ini = timezone.localdate()
    if tanggal_selesai < tanggal_mulai:
        raise ValidationError(
            "Tanggal selesai tidak boleh sebelum tanggal mulai."
        )
    if tanggal_mulai < hari_ini:
        raise ValidationError(
            "Tanggal mulai tidak boleh sebelum hari ini "
            "(pengajuan tidak dapat backdated)."
        )
    maks_hari = _pengaturan_int("maks_hari_berlaku", 7)
    if (tanggal_selesai - tanggal_mulai).days + 1 > maks_hari:
        raise ValidationError(
            f"Masa berlaku izin maksimal {maks_hari} hari kalender. "
            "Bagi pekerjaan menjadi permit berikutnya."
        )


def _pengaturan_int(kunci, bawaan):
    try:
        return int(PengaturanSistem.objects.get(kunci=kunci).nilai)
    except (PengaturanSistem.DoesNotExist, ValueError):
        return bawaan


def _pengaturan_teks(kunci, bawaan=""):
    try:
        return PengaturanSistem.objects.get(kunci=kunci).nilai
    except PengaturanSistem.DoesNotExist:
        return bawaan


def _jam_batas_direktur():
    teks = _pengaturan_teks("jam_batas_direktur", "17:00").strip()
    try:
        jam, menit = teks.split(":")
        return time(int(jam), int(menit))
    except ValueError:
        return time(17, 0)


def perlu_persetujuan_direktur(tanggal_mulai, tanggal_selesai, jam_selesai):
    """Tentukan apakah jadwal memicu persetujuan Direktur (Rencana §4).

    Diperiksa satu kali saat pengajuan, atas setiap tanggal dari
    Dari Tanggal sampai Sampai Tanggal inklusif. Pemicu: jam selesai
    melewati pukul 17:00, hari Sabtu, hari Minggu, atau hari libur
    (``master_hari_libur``). Berakhir tepat pukul 17:00 TIDAK memicu.

    Mengembalikan ``(perlu, alasan)`` — alasan berupa teks yang dapat
    dibaca manusia, misalnya ``"Sabtu 2026-12-05; Selesai 19:00 —
    setelah 17:00"``.
    """
    jam_batas = _jam_batas_direktur()
    alasan = []
    tanggal = tanggal_mulai
    while tanggal <= tanggal_selesai:
        if tanggal.weekday() == 5:
            alasan.append(f"Sabtu {tanggal.isoformat()}")
        elif tanggal.weekday() == 6:
            alasan.append(f"Minggu {tanggal.isoformat()}")
        libur = HariLibur.objects.filter(tanggal=tanggal, aktif=True).first()
        if libur:
            alasan.append(
                f"Hari libur: {libur.nama_hari_libur} ({tanggal.isoformat()})"
            )
        tanggal += timedelta(days=1)
    if jam_selesai > jam_batas:
        alasan.append(
            f"Selesai {jam_selesai.strftime('%H:%M')} — setelah "
            f"{jam_batas.strftime('%H:%M')}"
        )
    # Satu alasan per pemicu; hari libur yang jatuh di akhir pekan
    # tetap tercatat satu kali per tanggal (nama harinya sudah jelas).
    return bool(alasan), "; ".join(alasan)


def boleh_bekerja(permohonan, saat=None):
    """Apakah pekerjaan boleh dimulai pada ``saat`` ini?

    Hanya bila permit sudah APPROVED / diterbitkan (``diterbitkan_pada``
    terisi) DAN saat ini berada di dalam rentang jadwal yang diajukan
    (Rencana §4). Permit PENDING_* atau yang sudah melewati
    Sampai Tanggal tidak memberi hak bekerja.
    """
    if saat is None:
        saat = timezone.localtime()
    if permohonan.status != StatusPermohonan.DISETUJUI:
        return False
    if not permohonan.diterbitkan_pada:
        return False
    hari = saat.date()
    if hari < permohonan.tanggal_mulai or hari > permohonan.tanggal_selesai:
        return False
    jam = saat.time()
    if hari == permohonan.tanggal_mulai and jam < permohonan.jam_mulai:
        return False
    if hari == permohonan.tanggal_selesai and jam > permohonan.jam_selesai:
        return False
    return True


# ------------------------------------------------------------------ kelayakan
def _kode_departemen_hse():
    return _pengaturan_teks("kode_departemen_hse", "HSE")


def daftar_karyawan_hse():
    """Karyawan aktif di Departemen HSE — kelompok penyetuju tingkat HSE."""
    return Karyawan.objects.filter(
        aktif=True, departemen__kode_departemen=_kode_departemen_hse()
    ).order_by("nama_karyawan")


def daftar_karyawan_direktur():
    """Karyawan aktif yang ditandai sebagai Direktur."""
    return Karyawan.objects.filter(
        aktif=True, adalah_direktur=True
    ).order_by("nama_karyawan")


def daftar_penyetuju_area(area):
    """Karyawan aktif yang dipetakan sebagai penyetuju area ini."""
    return Karyawan.objects.filter(
        aktif=True,
        area_yang_disetujui__area=area,
        area_yang_disetujui__aktif=True,
    ).order_by("nama_karyawan")


def penerima_tingkat(permohonan, tingkat):
    """Daftar penerima email tahap: ``[(karyawan, email, nama), ...]``.

    ``karyawan`` boleh ``None`` untuk Pemberi Kerja yang belum tercatat
    di ``master_karyawan`` (identitasnya email).
    """
    if tingkat == TingkatPersetujuan.PEMBERI_KERJA:
        return [
            (
                permohonan.pemberi_kerja_karyawan,
                permohonan.email_pemberi_kerja,
                permohonan.nama_pemberi_kerja,
            )
        ]
    if tingkat == TingkatPersetujuan.AREA:
        return [
            (karyawan, karyawan.email, karyawan.nama_karyawan)
            for karyawan in daftar_penyetuju_area(permohonan.area)
        ]
    if tingkat == TingkatPersetujuan.HSE:
        return [
            (karyawan, karyawan.email, karyawan.nama_karyawan)
            for karyawan in daftar_karyawan_hse()
        ]
    if tingkat == TingkatPersetujuan.DIREKTUR:
        return [
            (karyawan, karyawan.email, karyawan.nama_karyawan)
            for karyawan in daftar_karyawan_direktur()
        ]
    return []


def _rapikan_email(email):
    return email.strip().lower() if email else email


def _identitas_sama(karyawan_a, email_a, karyawan_b, email_b):
    """Apakah dua identitas adalah orang yang sama?

    Dicocokkan dengan id Karyawan bila keduanya punya, kalau tidak
    dengan email yang dinormalisasi (Rencana §4, auto-skip).
    """
    if karyawan_a and karyawan_b:
        return karyawan_a.pk == karyawan_b.pk
    return _rapikan_email(email_a) == _rapikan_email(email_b)


# ------------------------------------------------------------------ token
def buat_tautan_persetujuan(baris, email, base_url=""):
    """Buat tautan persetujuan bertanda tangan untuk satu penerima.

    Token berisi id baris persetujuan + email penerima, ditandatangani
    dengan ``SECRET_KEY`` (``django.core.signing``). Nilai token tidak
    pernah disimpan; untuk baris perorangan (Pemberi Kerja / Area)
    hash-nya disimpan di ``token_hash``.
    """
    muatan = {"baris": baris.pk, "email": _rapikan_email(email)}
    token = signing.dumps(muatan, salt=GARAM_TOKEN)
    if baris.tingkat in (
        TingkatPersetujuan.PEMBERI_KERJA,
        TingkatPersetujuan.AREA,
    ):
        baris.token_hash = hashlib.sha256(token.encode()).hexdigest()
        baris.token_kedaluwarsa_pada = timezone.now() + timedelta(
            days=MASA_BERLAKU_TOKEN_HARI
        )
        baris.save(update_fields=["token_hash", "token_kedaluwarsa_pada"])
    return f"{base_url.rstrip('/')}{reverse('persetujuan')}?token={token}"


class TokenTidakValid(Exception):
    """Tautan persetujuan tidak dapat dipakai (rusak / kedaluwarsa)."""


def urai_tautan_persetujuan(token):
    """Uraikan token menjadi ``(baris_persetujuan, email)``.

    Memeriksa tanda tangan dan masa berlaku token. Pemeriksaan status
    dan kelayakan penyetuju dilakukan pemanggil (``setujui_`` /
    ``tolak_``) karena bergantung pada tingkatnya.
    """
    try:
        muatan = signing.loads(token, salt=GARAM_TOKEN)
        baris = PermohonanPersetujuan.objects.select_related(
            "permohonan"
        ).get(pk=muatan["baris"])
    except (signing.BadSignature, KeyError, TypeError, ValueError,
            PermohonanPersetujuan.DoesNotExist):
        raise TokenTidakValid("Tautan persetujuan tidak valid.")
    email = _rapikan_email(muatan.get("email", ""))
    if not email:
        raise TokenTidakValid("Tautan persetujuan tidak valid.")
    if (
        baris.token_kedaluwarsa_pada
        and timezone.now() > baris.token_kedaluwarsa_pada
    ):
        raise TokenTidakValid("Tautan persetujuan sudah kedaluwarsa.")
    return baris, email


# ------------------------------------------------------------------ email
def _kirim_email(penerima, subjek, isi, base_url="", lampiran=None):
    """Kirim satu email; backend diatur settings (konsol di dev).

    Bila SMTP dikonfigurasi di Pengaturan Email (Konsol Admin), pakai
    koneksi SMTP tersimpan itu — tanpa redeploy atau ubah .env. Bila
    belum dikonfigurasi, pakai backend bawaan settings seperti dulu.

    ``lampiran`` bila ada berupa ``(nama_berkas, isi_bytes,
    tipe_mime)`` dan dilampirkan pada email ini.

    Mengembalikan True bila terkirim, False bila gagal — kegagalan
    dicatat pemanggil, bukan dilempar, agar pengajuan tidak gagal
    hanya karena email.
    """
    pengirim = _pengaturan_teks("email_pengirim", "") or getattr(
        settings, "DEFAULT_FROM_EMAIL", ""
    )
    balas_ke = _pengaturan_teks("email_balas_ke", "")
    try:
        koneksi = koneksi_smtp_dari_pengaturan()
        pesan = EmailMessage(
            subjek,
            isi,
            pengirim or None,
            [penerima],
            reply_to=[balas_ke] if balas_ke else None,
            connection=koneksi,
        )
        if lampiran is not None:
            nama_berkas, isi_berkas, tipe_mime = lampiran
            pesan.attach(nama_berkas, isi_berkas, tipe_mime)
        pesan.send()
        return True
    except Exception:
        return False


def _nama_berkas_pdf(permohonan):
    """Nama berkas PDF permit, mis. ``PTW-EXT-2026-12-0001.pdf``."""
    return permohonan.nomor_izin.replace("/", "-") + ".pdf"


def _buat_lampiran_pdf(permohonan):
    """Render PDF permit untuk dilampirkan pada email.

    Mengembalikan ``(nama_berkas, isi_bytes, tipe_mime)`` atau None
    bila PDF gagal dibuat — kegagalan dicatat di log dan TIDAK
    menggagalkan pengiriman email maupun pengajuan.
    """
    try:
        from permohonan.pdf import render_pdf_izin

        return (
            _nama_berkas_pdf(permohonan),
            render_pdf_izin(permohonan),
            "application/pdf",
        )
    except Exception as exc:  # noqa: BLE001 — PDF tidak boleh menggagalkan email
        logger.warning(
            "PDF permit %s gagal dibuat untuk lampiran email: %s",
            permohonan.nomor_izin,
            exc,
        )
        return None


_URUTAN_TINGKAT = {
    TingkatPersetujuan.PEMBERI_KERJA: 1,
    TingkatPersetujuan.AREA: 2,
    TingkatPersetujuan.HSE: 3,
    TingkatPersetujuan.DIREKTUR: 4,
}

_DASAR_TINGKAT = {
    TingkatPersetujuan.PEMBERI_KERJA: DasarKelayakan.DITUNJUK,
    TingkatPersetujuan.AREA: DasarKelayakan.PEMETAAN_AREA,
    TingkatPersetujuan.HSE: DasarKelayakan.DEPARTEMEN_HSE,
    TingkatPersetujuan.DIREKTUR: DasarKelayakan.PENANDA_DIREKTUR,
}


def _pastikan_baris_tahap(permohonan, tingkat):
    """Pastikan ada baris persetujuan untuk penerima tingkat saat ini.

    Baris persetujuan dibuat sebagai snapshot saat pengajuan; bila
    saat itu belum ada penyetuju (mis. belum ada Penyetuju Area untuk
    Area ini), tidak ada baris sama sekali — dan kirim ulang email
    tahap tidak punya baris untuk menautkan token, sehingga tidak ada
    email yang terkirim walaupun penyetuju sudah ditunjuk belakangan.
    Fungsi ini membuat baris yang kurang dari penerima SAAT INI
    (bukan snapshot lama), sehingga kirim ulang selalu bekerja.
    Baris yang sudah ada tidak pernah dihapus atau diubah.
    """
    sekarang = timezone.now() + timedelta(days=MASA_BERLAKU_TOKEN_HARI)
    for karyawan, email, nama in penerima_tingkat(permohonan, tingkat):
        if tingkat in (TingkatPersetujuan.HSE, TingkatPersetujuan.DIREKTUR):
            # Baris kelompok: satu per tingkat.
            PermohonanPersetujuan.objects.get_or_create(
                permohonan=permohonan,
                tingkat=tingkat,
                defaults={
                    "urutan_tingkat": _URUTAN_TINGKAT[tingkat],
                    "dasar_kelayakan": _DASAR_TINGKAT[tingkat],
                    "token_kedaluwarsa_pada": sekarang,
                },
            )
            continue
        PermohonanPersetujuan.objects.get_or_create(
            permohonan=permohonan,
            tingkat=tingkat,
            email_penyetuju_snapshot=_rapikan_email(email),
            defaults={
                "urutan_tingkat": _URUTAN_TINGKAT[tingkat],
                "karyawan": karyawan,
                "nama_penyetuju_snapshot": nama,
                "dasar_kelayakan": _DASAR_TINGKAT[tingkat],
                "token_kedaluwarsa_pada": sekarang,
            },
        )


def kirim_email_tahap(permohonan, tingkat, base_url="", lampiran_pdf=None):
    """Kirim email tahap ke semua penerima tingkat itu.

    Setiap penerima mendapat tautannya sendiri. Baris persetujuan
    dipastikan dulu dari penerima saat ini (lihat
    ``_pastikan_baris_tahap``), jadi kirim ulang tetap bekerja bila
    penyetuju baru ditunjuk setelah pengajuan. Mengembalikan daftar
    email yang berhasil dikirim.
    """
    _pastikan_baris_tahap(permohonan, tingkat)
    penerima = penerima_tingkat(permohonan, tingkat)
    baris_tingkat = PermohonanPersetujuan.objects.filter(
        permohonan=permohonan, tingkat=tingkat
    )
    terkirim = []
    for karyawan, email, nama in penerima:
        # Baris perorangan dicocokkan ke penerimanya; baris kelompok
        # (HSE / Direktur) hanya satu dan dipakai semua penerima.
        baris = baris_tingkat.filter(
            email_penyetuju_snapshot=email
        ).first() or baris_tingkat.first()
        if baris is None:
            continue
        tautan = buat_tautan_persetujuan(baris, email, base_url)
        subjek = (
            f"[PTW] Persetujuan {permohonan.nomor_izin} — "
            f"{baris.get_tingkat_display()}"
        )
        isi = (
            f"Yth. {nama},\n\n"
            f"Permit {permohonan.nomor_izin} ({permohonan.nama_pemohon}, "
            f"{permohonan.nama_area_snapshot}, "
            f"{permohonan.tanggal_mulai} s.d. {permohonan.tanggal_selesai} "
            f"{format_jam(permohonan.jam_mulai)}–"
            f"{format_jam(permohonan.jam_selesai)}) "
            f"menunggu persetujuan Anda sebagai "
            f"{baris.get_tingkat_display()}.\n\n"
        )
        if permohonan.memerlukan_direktur:
            isi += (
                "Catatan: permit ini memerlukan persetujuan Direktur "
                f"({permohonan.alasan_memerlukan_direktur}).\n\n"
            )
        isi += (
            f"Buka tautan ini untuk menyetujui atau menolak:\n{tautan}\n\n"
            "Tautan ini hanya berlaku untuk Anda dan hanya untuk tingkat "
            "ini.\n— Sistem Manajemen Permit, ExpertPath Indonesia\n"
        )
        if _kirim_email(email, subjek, isi, base_url, lampiran_pdf):
            terkirim.append(email)
    if terkirim and baris_tingkat.exists():
        baris_tingkat.update(email_terkirim_pada=timezone.now())
    return terkirim


def kirim_email_admin(permohonan, pesan):
    """Beri tahu admin (peringatan tanpa penyetuju, Rencana §4)."""
    admin = _pengaturan_teks("email_admin", "")
    if not admin:
        return False
    subjek = f"[PTW] Perlu perhatian — {permohonan.nomor_izin}"
    isi = (
        f"Permit {permohonan.nomor_izin} ({permohonan.nama_pemohon}) "
        f"tertahan:\n\n{pesan}\n\n"
        "Buka Konsol Admin untuk menindaklanjuti.\n"
        "— Sistem Manajemen Permit, ExpertPath Indonesia\n"
    )
    return _kirim_email(admin, subjek, isi)


def kirim_email_pemohon(permohonan, subjek, isi, lampiran=None):
    """Kirim email status ke pemohon."""
    return _kirim_email(permohonan.email_pemohon, subjek, isi, lampiran=lampiran)


def kirim_email_pemberitahuan_pengajuan(permohonan, lampiran_pdf=None):
    """Beri tahu pemohon bahwa pengajuannya diterima sistem.

    Isi detail permit dan lampiran PDF yang sama dengan yang dikirim
    ke penyetuju. Mengembalikan True bila terkirim.
    """
    subjek = f"[PTW] Permohonan {permohonan.nomor_izin} diterima"
    isi = (
        f"Yth. {permohonan.nama_pemohon},\n\n"
        f"Permohonan izin kerja Anda sudah diterima oleh sistem.\n\n"
        f"Nomor Permit: {permohonan.nomor_izin}\n"
        f"Kategori: {permohonan.get_kategori_pemohon_display()}"
    )
    if permohonan.nama_perusahaan_snapshot:
        isi += f" — {permohonan.nama_perusahaan_snapshot}"
    isi += (
        f"\nArea: {permohonan.nama_gedung_snapshot} — "
        f"{permohonan.nama_area_snapshot}\n"
        f"Masa Berlaku: {permohonan.tanggal_mulai} s.d. "
        f"{permohonan.tanggal_selesai} "
        f"{format_jam(permohonan.jam_mulai)}–"
        f"{format_jam(permohonan.jam_selesai)}\n"
        f"Pemberi Kerja: {permohonan.nama_pemberi_kerja} "
        f"({permohonan.email_pemberi_kerja})\n"
        f"Status: menunggu persetujuan Pemberi Kerja\n\n"
        "Detail lengkap permit terlampir sebagai PDF pada email ini.\n"
        "— Sistem Manajemen Permit, ExpertPath Indonesia\n"
    )
    return kirim_email_pemohon(permohonan, subjek, isi, lampiran_pdf)


# ------------------------------------------------------------------ audit
def _catat_audit(permohonan, kejadian, tingkat=None, pelaku=None, detail=None):
    LogAudit.objects.create(
        permohonan=permohonan,
        kejadian=kejadian,
        tingkat=tingkat,
        pelaku=pelaku,
        detail=detail or {},
    )


# ------------------------------------------------------------------ pengajuan
def ajukan_permohonan(data, base_url=""):
    """Simpan satu pengajuan lengkap dalam satu transaksi (Rencana §5.1).

    ``data`` adalah ``cleaned_data`` dari ``FormulirPengajuan``:
    kategori_pemohon, pemohon_karyawan, nama_pemohon, email_pemohon,
    no_telepon_pemohon, departemen, perusahaan, nama_pemberi_kerja,
    email_pemberi_kerja, pemberi_kerja_karyawan, gedung, area,
    tanggal_mulai, tanggal_selesai, jam_mulai, jam_selesai,
    nama_pekerja (list), jenis_pekerjaan (list), uraian_per_jenis
    (dict pk → teks), jawaban_checklist (dict pk → (jawaban,
    keterangan)), apd (list).

    Mengembalikan permohonan yang sudah tersimpan, lengkap dengan
    nomor permit, penanda Direktur, dan baris-baris persetujuan.
    """
    hari_ini = timezone.localdate()
    validasi_jadwal(
        data["tanggal_mulai"], data["tanggal_selesai"], hari_ini=hari_ini
    )
    # --- penjaga lapis kedua untuk ck_kategori_pemohon_konsisten:
    #     INTERNAL tanpa pemohon_karyawan ditolak di sini sebagai
    #     ValidationError (galat formulir), bukan IntegrityError 500.
    if data["kategori_pemohon"] == KategoriPemohon.INTERNAL and not data.get(
        "pemohon_karyawan"
    ):
        raise ValidationError(
            "Untuk pengajuan Internal, Anda harus login dengan akun "
            "yang terhubung ke data Karyawan."
        )
    if data["kategori_pemohon"] == KategoriPemohon.EXTERNAL and not data.get(
        "perusahaan"
    ) and not (data.get("perusahaan_baru") or "").strip():
        raise ValidationError(
            "Nama perusahaan wajib diisi untuk pemohon Eksternal."
        )
    if _rapikan_email(data["email_pemberi_kerja"]) == _rapikan_email(
        data["email_pemohon"]
    ):
        raise ValidationError(
            "Email Pemberi Kerja tidak boleh sama dengan email pemohon."
        )
    if data["area"].gedung_id != data["gedung"].pk:
        raise ValidationError("Area yang dipilih bukan bagian dari Gedung ini.")
    # --- perusahaan eksternal: baru diketik didaftarkan di sini, di
    #     dalam transaksi yang sama dengan pembuatan permit.
    perusahaan = data.get("perusahaan")
    if data["kategori_pemohon"] == KategoriPemohon.EXTERNAL:
        if perusahaan is None:
            nama_baru = (data.get("perusahaan_baru") or "").strip()
            if not nama_baru:
                raise ValidationError(
                    "Nama perusahaan wajib diisi untuk pemohon Eksternal."
                )
    if len(data["nama_pekerja"]) != data["jumlah_pekerja"]:
        raise ValidationError(
            "Jumlah nama pekerja harus sama dengan jumlah pekerja."
        )
    perlu, alasan = perlu_persetujuan_direktur(
        data["tanggal_mulai"], data["tanggal_selesai"], data["jam_selesai"]
    )

    with transaction.atomic():
        nomor = terbitkan_nomor_permit(data["kategori_pemohon"], hari_ini)
        if perusahaan is None and data.get("perusahaan_baru"):
            perusahaan = _dapatkan_atau_buat_perusahaan(
                data["perusahaan_baru"]
            )
        permohonan = PermohonanIzinKerja.objects.create(
            nomor_izin=nomor,
            kategori_pemohon=data["kategori_pemohon"],
            pemohon_karyawan=data.get("pemohon_karyawan"),
            nama_pemohon=data["nama_pemohon"],
            email_pemohon=data["email_pemohon"],
            no_telepon_pemohon=data.get("no_telepon_pemohon", ""),
            departemen=data.get("departemen"),
            nama_departemen_snapshot=(
                data["departemen"].nama_departemen
                if data.get("departemen")
                else ""
            ),
            perusahaan=perusahaan,
            nama_perusahaan_snapshot=(
                perusahaan.nama_perusahaan if perusahaan else ""
            ),
            pemberi_kerja_karyawan=data.get("pemberi_kerja_karyawan"),
            nama_pemberi_kerja=data["nama_pemberi_kerja"],
            email_pemberi_kerja=data["email_pemberi_kerja"],
            gedung=data["gedung"],
            area=data["area"],
            nama_gedung_snapshot=data["gedung"].nama_gedung,
            nama_area_snapshot=data["area"].nama_area,
            tanggal_mulai=data["tanggal_mulai"],
            tanggal_selesai=data["tanggal_selesai"],
            jam_mulai=data["jam_mulai"],
            jam_selesai=data["jam_selesai"],
            jumlah_pekerja=data["jumlah_pekerja"],
            memerlukan_direktur=perlu,
            alasan_memerlukan_direktur=alasan,
        )
        for urutan, nama in enumerate(data["nama_pekerja"], start=1):
            PermohonanPekerja.objects.create(
                permohonan=permohonan, nama_pekerja=nama, urutan=urutan
            )
        for jenis in data["jenis_pekerjaan"]:
            PermohonanPekerjaan.objects.create(
                permohonan=permohonan,
                jenis_pekerjaan=jenis,
                nama_jenis_snapshot=jenis.nama_jenis,
                uraian_pekerjaan=data["uraian_per_jenis"].get(str(jenis.pk), ""),
            )
        lainnya = apd_lainnya()
        for apd in data.get("apd", []):
            if lainnya is not None and apd.pk == lainnya.pk:
                teks_lainnya = (data.get("apd_lainnya") or "").strip()
                if not teks_lainnya:
                    raise ValidationError(
                        "APD Lainnya wajib diisi teksnya bila dipilih."
                    )
                PermohonanApd.objects.create(
                    permohonan=permohonan,
                    apd=apd,
                    nama_apd_snapshot=f"Lainnya: {teks_lainnya}",
                    keterangan="APD lainnya",
                )
                continue
            PermohonanApd.objects.create(
                permohonan=permohonan, apd=apd, nama_apd_snapshot=apd.nama_apd
            )
        for item_pk, (jawaban, keterangan) in data.get(
            "jawaban_checklist", {}
        ).items():
            item = ItemChecklist.objects.get(pk=item_pk)
            PermohonanChecklist.objects.create(
                permohonan=permohonan,
                item_checklist=item,
                teks_item_snapshot=item.teks_item,
                jawaban=jawaban,
                keterangan=keterangan,
            )
        _buat_baris_persetujuan(permohonan)
        _catat_audit(
            permohonan,
            LogAudit.Kejadian.DIAJUKAN,
            pelaku=data["email_pemohon"],
            detail={"nomor_izin": nomor, "kategori": data["kategori_pemohon"]},
        )

    # Email tahap pertama + pemberitahuan pemohon dikirim setelah
    # transaksi tersimpan; kegagalan email tidak membatalkan pengajuan
    # (dapat dikirim ulang dari Konsol). PDF permit dilampirkan pada
    # keduanya; bila PDF gagal dibuat, email tetap dikirim tanpa
    # lampiran dan kegagalan dicatat di log.
    lampiran_pdf = _buat_lampiran_pdf(permohonan)
    kirim_email_tahap(
        permohonan,
        TingkatPersetujuan.PEMBERI_KERJA,
        base_url,
        lampiran_pdf=lampiran_pdf,
    )
    kirim_email_pemberitahuan_pengajuan(permohonan, lampiran_pdf)
    return permohonan


def _buat_baris_persetujuan(permohonan):
    """Buat baris persetujuan untuk semua tingkat (Rencana §6.2).

    Pemberi Kerja: satu baris (email dari formulir). Area: satu baris
    per penyetuju aktif area itu. HSE dan Direktur: satu baris kelompok
    per tingkat — pelaku diisi saat keputusan dibuat. Baris Direktur
    hanya dibuat bila ``memerlukan_direktur``.
    """
    sekarang = timezone.now() + timedelta(days=MASA_BERLAKU_TOKEN_HARI)
    PermohonanPersetujuan.objects.create(
        permohonan=permohonan,
        tingkat=TingkatPersetujuan.PEMBERI_KERJA,
        urutan_tingkat=1,
        karyawan=permohonan.pemberi_kerja_karyawan,
        nama_penyetuju_snapshot=permohonan.nama_pemberi_kerja,
        email_penyetuju_snapshot=permohonan.email_pemberi_kerja,
        dasar_kelayakan=DasarKelayakan.DITUNJUK,
        token_kedaluwarsa_pada=sekarang,
    )
    for penyetuju in daftar_penyetuju_area(permohonan.area):
        PermohonanPersetujuan.objects.create(
            permohonan=permohonan,
            tingkat=TingkatPersetujuan.AREA,
            urutan_tingkat=2,
            karyawan=penyetuju,
            nama_penyetuju_snapshot=penyetuju.nama_karyawan,
            email_penyetuju_snapshot=penyetuju.email,
            dasar_kelayakan=DasarKelayakan.PEMETAAN_AREA,
            token_kedaluwarsa_pada=sekarang,
        )
    PermohonanPersetujuan.objects.create(
        permohonan=permohonan,
        tingkat=TingkatPersetujuan.HSE,
        urutan_tingkat=3,
        dasar_kelayakan=DasarKelayakan.DEPARTEMEN_HSE,
        token_kedaluwarsa_pada=sekarang,
    )
    if permohonan.memerlukan_direktur:
        PermohonanPersetujuan.objects.create(
            permohonan=permohonan,
            tingkat=TingkatPersetujuan.DIREKTUR,
            urutan_tingkat=4,
            dasar_kelayakan=DasarKelayakan.PENANDA_DIREKTUR,
            token_kedaluwarsa_pada=sekarang,
        )


# ------------------------------------------------------------------ keputusan
def _baris_untuk_keputusan(permohonan, tingkat, karyawan, email):
    """Cari baris persetujuan yang masih MENUNGGU untuk pelaku ini.

    Untuk Pemberi Kerja / Area: baris perorangan yang emailnya cocok.
    Untuk HSE / Direktur: satu baris kelompok. Mengembalikan None bila
    tidak ada baris yang dapat diputuskan pelaku ini.
    """
    email = _rapikan_email(email)
    if tingkat in (TingkatPersetujuan.PEMBERI_KERJA, TingkatPersetujuan.AREA):
        return PermohonanPersetujuan.objects.filter(
            permohonan=permohonan,
            tingkat=tingkat,
            keputusan=Keputusan.MENUNGGU,
            email_penyetuju_snapshot=email,
        ).first()
    return PermohonanPersetujuan.objects.filter(
        permohonan=permohonan,
        tingkat=tingkat,
        keputusan=Keputusan.MENUNGGU,
    ).first()


def _periksa_kelayakan(permohonan, tingkat, karyawan, email):
    """Periksa ulang kelayakan pelaku pada saat klik (Rencana §4).

    Mengembalikan ``(boleh, pesan)``. Karyawan yang sudah keluar dari
    Departemen HSE, dicabut penanda Direkturnya, atau dinonaktifkan
    langsung kehilangan haknya, walaupun tautannya masih ada.
    """
    email = _rapikan_email(email)
    if tingkat == TingkatPersetujuan.PEMBERI_KERJA:
        if email != _rapikan_email(permohonan.email_pemberi_kerja):
            return False, "Email ini bukan Pemberi Kerja pada permit ini."
        return True, ""
    if tingkat == TingkatPersetujuan.AREA:
        if not karyawan or not karyawan.aktif:
            return False, "Penyetuju Area tidak aktif."
        if not PenyetujuArea.objects.filter(
            area=permohonan.area, karyawan=karyawan, aktif=True
        ).exists():
            return False, "Karyawan ini bukan penyetuju Area ini."
        return True, ""
    if tingkat == TingkatPersetujuan.HSE:
        if not karyawan or not karyawan.aktif:
            return False, "Karyawan HSE tidak aktif."
        if karyawan.departemen is None or (
            karyawan.departemen.kode_departemen != _kode_departemen_hse()
        ):
            return False, "Karyawan ini bukan anggota Departemen HSE."
        return True, ""
    if tingkat == TingkatPersetujuan.DIREKTUR:
        if not permohonan.memerlukan_direktur:
            return False, "Permit ini tidak memerlukan persetujuan Direktur."
        if not karyawan or not karyawan.aktif:
            return False, "Direktur tidak aktif."
        if not karyawan.adalah_direktur:
            return False, "Karyawan ini bukan Direktur."
        return True, ""
    return False, "Tingkat tidak dikenal."


def _catat_keputusan(baris, karyawan, email, keputusan, alasan="",
                     pertahankan_email=False):
    """Isi baris persetujuan dengan keputusan + snapshot pelaku.

    ``pertahankan_email=True`` dipakai auto-skip tingkat kelompok /
    multi-penyetuju: baris tiap penyetuju tetap membawa emailnya
    sendiri (unik per tingkat), sementara pelaku yang menyebabkan
    skip tercatat di nama + karyawan.
    """
    baris.karyawan = karyawan
    baris.nama_penyetuju_snapshot = (
        karyawan.nama_karyawan if karyawan else baris.nama_penyetuju_snapshot
    )
    if not pertahankan_email:
        baris.email_penyetuju_snapshot = _rapikan_email(email)
    baris.keputusan = keputusan
    baris.diputuskan_pada = timezone.now()
    baris.alasan = alasan or None
    baris.save()


def _pelaku_berikutnya_sama(permohonan, tingkat_berikut, karyawan, email):
    """Apakah pelaku baru saja menyetujui juga calon tingkat berikut?

    Dipakai untuk auto-skip: satu klik tidak pernah dihitung sebagai
    dua persetujuan (Rencana §4).
    """
    if tingkat_berikut == TingkatPersetujuan.AREA:
        for calon in daftar_penyetuju_area(permohonan.area):
            if _identitas_sama(karyawan, email, calon, calon.email):
                return True
        return False
    if tingkat_berikut == TingkatPersetujuan.HSE:
        return any(
            _identitas_sama(karyawan, email, calon, calon.email)
            for calon in daftar_karyawan_hse()
        )
    if tingkat_berikut == TingkatPersetujuan.DIREKTUR:
        return any(
            _identitas_sama(karyawan, email, calon, calon.email)
            for calon in daftar_karyawan_direktur()
        )
    return False


def lanjutkan_alur(permohonan, karyawan, email, base_url=""):
    """Pindahkan permit ke tingkat berikut, atau terbitkan bila selesai.

    Menangani auto-skip (tingkat berikut orangnya sama dilewati dengan
    catatan), penahanan bila tidak ada penyetuju (tandai + beri tahu
    admin, jangan menyetujui diam-diam), dan penerbitan permit setelah
    persetujuan terakhir.
    """
    tingkat_saat_ini = _tingkat_dari_status(permohonan.status)
    indeks = TINGKAT_BERURUTAN.index(tingkat_saat_ini)
    for tingkat_berikut in TINGKAT_BERURUTAN[indeks + 1:]:
        if (
            tingkat_berikut == TingkatPersetujuan.DIREKTUR
            and not permohonan.memerlukan_direktur
        ):
            continue
        if _pelaku_berikutnya_sama(
            permohonan, tingkat_berikut, karyawan, email
        ):
            for baris in PermohonanPersetujuan.objects.filter(
                permohonan=permohonan,
                tingkat=tingkat_berikut,
                keputusan=Keputusan.MENUNGGU,
            ):
                _catat_keputusan(
                    baris,
                    karyawan,
                    email,
                    Keputusan.TERLEWATI,
                    pertahankan_email=True,
                )
                baris.terlewati_otomatis = True
                baris.catatan = (
                    f"auto-skip: {baris.nama_penyetuju_snapshot} sudah "
                    "menyetujui tingkat sebelumnya"
                )
                baris.save(update_fields=["terlewati_otomatis", "catatan"])
            _catat_audit(
                permohonan,
                LogAudit.Kejadian.TERLEWATI,
                tingkat=tingkat_berikut,
                pelaku=email,
                detail={"alasan": "auto-skip: orang yang sama"},
            )
            continue
        penerima = penerima_tingkat(permohonan, tingkat_berikut)
        if not penerima:
            _catat_audit(
                permohonan,
                LogAudit.Kejadian.DIAJUKAN,
                tingkat=tingkat_berikut,
                pelaku="sistem",
                detail={"alasan": "tidak ada penyetuju — permit ditahan"},
            )
            kirim_email_admin(
                permohonan,
                f"Tidak ada penyetuju untuk tingkat "
                f"{tingkat_berikut} — permit ditahan di "
                f"{STATUS_TINGKAT[tingkat_berikut]}.",
            )
            permohonan.status = STATUS_TINGKAT[tingkat_berikut]
            permohonan.save(update_fields=["status"])
            return permohonan
        permohonan.status = STATUS_TINGKAT[tingkat_berikut]
        permohonan.save(update_fields=["status"])
        kirim_email_tahap(permohonan, tingkat_berikut, base_url)
        return permohonan
    # Tidak ada tingkat berikut — persetujuan terakhir selesai.
    permohonan.status = StatusPermohonan.DISETUJUI
    permohonan.diterbitkan_pada = timezone.now()
    permohonan.selesai_pada = timezone.now()
    permohonan.save(
        update_fields=["status", "diterbitkan_pada", "selesai_pada"]
    )
    _catat_audit(
        permohonan,
        LogAudit.Kejadian.DITERBITKAN,
        pelaku=email,
        detail={"nomor_izin": permohonan.nomor_izin},
    )
    kirim_email_pemohon(
        permohonan,
        f"[PTW] Permit {permohonan.nomor_izin} disetujui",
        f"Permit {permohonan.nomor_izin} sudah disetujui dan diterbitkan. "
        f"Pekerjaan boleh dimulai {permohonan.tanggal_mulai} "
        f"{format_jam(permohonan.jam_mulai)} sampai {permohonan.tanggal_selesai} "
        f"{format_jam(permohonan.jam_selesai)}.\n"
        "— Sistem Manajemen Permit, ExpertPath Indonesia\n",
    )
    return permohonan


def _tingkat_dari_status(status):
    for tingkat, status_tingkat in STATUS_TINGKAT.items():
        if status_tingkat == status:
            return tingkat
    raise ValidationError(f"Status {status} bukan status persetujuan.")


def setujui_permohonan(permohonan, tingkat, karyawan, email, base_url=""):
    """Setujui satu tingkat persetujuan.

    Memeriksa berurutan: permit masih pada status yang diharapkan
    tingkat itu, ada baris MENUNGGU untuk pelaku ini, dan pelaku
    memang layak saat klik. Satu transaksi: keputusan + audit +
    perpindahan status tidak pernah setengah-setengah.
    """
    with transaction.atomic():
        permohonan = PermohonanIzinKerja.objects.select_for_update().get(
            pk=permohonan.pk
        )
        if permohonan.status != STATUS_TINGKAT.get(tingkat):
            raise ValidationError(
                "Permit tidak lagi berada pada tingkat ini "
                "(sudah diputuskan atau sudah berpindah)."
            )
        # Baris untuk penyetuju yang ditunjuk belakangan mungkin belum
        # ada (dibuat sebagai snapshot saat pengajuan) — pastikan dulu.
        boleh, pesan = _periksa_kelayakan(permohonan, tingkat, karyawan, email)
        if not boleh:
            raise ValidationError(pesan)
        _pastikan_baris_tahap(permohonan, tingkat)
        baris = _baris_untuk_keputusan(permohonan, tingkat, karyawan, email)
        if baris is None:
            raise ValidationError(
                "Tidak ada persetujuan yang menunggu untuk Anda "
                "pada tingkat ini."
            )
        _catat_keputusan(baris, karyawan, email, Keputusan.DISETUJUI)
        _catat_audit(
            permohonan,
            LogAudit.Kejadian.DISETUJUI,
            tingkat=tingkat,
            pelaku=email,
            detail={"nama": baris.nama_penyetuju_snapshot},
        )
        lanjutkan_alur(permohonan, karyawan, email, base_url)
    return PermohonanIzinKerja.objects.get(pk=permohonan.pk)


def tolak_permohonan(permohonan, tingkat, karyawan, email, alasan, base_url=""):
    """Tolak permit di satu tingkat — alasan wajib (Rencana §4).

    Status menjadi REJECTED, alasan dan penolak dicatat, pemohon
    menerima email berisi alasan. Tautan berikutnya menjadi tidak valid.
    """
    alasan = (alasan or "").strip()
    if not alasan:
        raise ValidationError("Alasan penolakan wajib diisi.")
    with transaction.atomic():
        permohonan = PermohonanIzinKerja.objects.select_for_update().get(
            pk=permohonan.pk
        )
        if permohonan.status != STATUS_TINGKAT.get(tingkat):
            raise ValidationError(
                "Permit tidak lagi berada pada tingkat ini "
                "(sudah diputuskan atau sudah berpindah)."
            )
        boleh, pesan = _periksa_kelayakan(permohonan, tingkat, karyawan, email)
        if not boleh:
            raise ValidationError(pesan)
        _pastikan_baris_tahap(permohonan, tingkat)
        baris = _baris_untuk_keputusan(permohonan, tingkat, karyawan, email)
        if baris is None:
            raise ValidationError(
                "Tidak ada persetujuan yang menunggu untuk Anda "
                "pada tingkat ini."
            )
        _catat_keputusan(baris, karyawan, email, Keputusan.DITOLAK, alasan)
        permohonan.status = StatusPermohonan.DITOLAK
        permohonan.alasan_penolakan = alasan
        permohonan.selesai_pada = timezone.now()
        permohonan.save(
            update_fields=["status", "alasan_penolakan", "selesai_pada"]
        )
        _catat_audit(
            permohonan,
            LogAudit.Kejadian.DITOLAK,
            tingkat=tingkat,
            pelaku=email,
            detail={"nama": baris.nama_penyetuju_snapshot, "alasan": alasan},
        )
        kirim_email_pemohon(
            permohonan,
            f"[PTW] Permit {permohonan.nomor_izin} ditolak",
            f"Permit {permohonan.nomor_izin} ditolak oleh "
            f"{baris.nama_penyetuju_snapshot} "
            f"({baris.get_tingkat_display()}).\n\nAlasan: {alasan}\n"
            "— Sistem Manajemen Permit, ExpertPath Indonesia\n",
        )
    return PermohonanIzinKerja.objects.get(pk=permohonan.pk)


def kirim_ulang_email_tahap(permohonan, base_url=""):
    """Kirim ulang email tahap yang sedang menunggu (dari Konsol).

    Baris persetujuan dipastikan dari penerima SAAT INI sebelum
    mengirim (lihat ``_pastikan_baris_tahap``), jadi penyetuju yang
    baru ditunjuk setelah pengajuan tetap menerima email. Jejak Audit
    mencatat apa yang sebenarnya terjadi: siapa penerimanya dan
    kepada siapa email terkirim, atau bahwa tidak ada penyetuju.
    """
    tingkat = _tingkat_dari_status(permohonan.status)
    penerima = penerima_tingkat(permohonan, tingkat)
    terkirim = kirim_email_tahap(permohonan, tingkat, base_url)
    if not penerima:
        alasan = "tidak ada penyetuju untuk tingkat ini"
    elif not terkirim:
        alasan = "email gagal terkirim"
    else:
        alasan = "terkirim"
    _catat_audit(
        permohonan,
        LogAudit.Kejadian.EMAIL_DIKIRIM_ULANG,
        tingkat=tingkat,
        detail={
            "penerima": [email for _, email, _ in penerima],
            "terkirim": terkirim,
            "hasil": alasan,
        },
    )
    return terkirim


# ------------------------------------------------------------------ penutupan
# Slice 3: Formulir Penutupan + persetujuan penutupan (Rencana §4, §5.5).
# Satu fungsi layanan per perubahan status, seperti alur pembuka di atas;
# view tidak pernah memperbarui status secara langsung. Direktur tidak
# ikut menyetujui penutupan, walaupun ia menyetujui pengajuannya.

TINGKAT_PENUTUPAN = [
    TingkatPersetujuan.PEMBERI_KERJA,
    TingkatPersetujuan.AREA,
    TingkatPersetujuan.HSE,
]

STATUS_PENUTUPAN_TINGKAT = {
    TingkatPersetujuan.PEMBERI_KERJA: StatusPenutupan.MENUNGGU_PEMBERI_KERJA,
    TingkatPersetujuan.AREA: StatusPenutupan.MENUNGGU_AREA,
    TingkatPersetujuan.HSE: StatusPenutupan.MENUNGGU_HSE,
}

GARAM_TOKEN_PENUTUPAN = "penutupan-ptw"


def ajukan_penutupan(permohonan, data, base_url=""):
    """Simpan satu Formulir Penutupan dalam satu transaksi (Rencana §5.5).

    ``data`` adalah ``cleaned_data`` dari ``FormulirPenutupan``:
    tanggal_selesai_aktual, jam_selesai_aktual, ada_insiden,
    uraian_insiden, catatan_penutupan, jawaban_penutupan
    (dict pk item → (jawaban, keterangan)).

    Aturan: hanya permit APPROVED yang dapat ditutup; pengajuan
    penutupan hanya sejak hari terakhir jadwal (Sampai Tanggal);
    semua item wajib harus dijawab; jawaban "Tidak" pada item wajib
    wajib disertai Keterangan; insiden wajib diuraikan. Penutupan
    yang ditolak dapat diajukan ulang sebagai baris baru.
    """
    hari_ini = timezone.localdate()
    if permohonan.status != StatusPermohonan.DISETUJUI:
        raise ValidationError(
            "Hanya permit yang sudah disetujui (APPROVED) yang dapat "
            "ditutup."
        )
    if hari_ini < permohonan.tanggal_selesai:
        raise ValidationError(
            "Formulir Penutupan baru dapat diajukan pada hari terakhir "
            f"jadwal ({permohonan.tanggal_selesai}) atau setelahnya."
        )
    if permohonan.penutupan_aktif is not None:
        raise ValidationError(
            "Permit ini sudah memiliki Formulir Penutupan yang sedang "
            "menunggu persetujuan."
        )
    if data.get("ada_insiden") and not (data.get("uraian_insiden") or "").strip():
        raise ValidationError(
            "Uraian insiden wajib diisi bila ada insiden selama pekerjaan."
        )
    jawaban = data.get("jawaban_penutupan") or {}
    for item in ItemChecklistPenutupan.objects.filter(aktif=True):
        nilai, keterangan = jawaban.get(item.pk, ("", ""))
        if item.wajib and nilai not in ("ya", "tidak"):
            raise ValidationError(
                f"Item checklist penutupan wajib dijawab: {item.teks_item}"
            )
        if item.wajib and nilai == "tidak" and not (keterangan or "").strip():
            raise ValidationError(
                "Keterangan wajib diisi bila jawaban "
                f"\"Tidak\" pada item wajib: {item.teks_item}"
            )

    with transaction.atomic():
        permohonan = PermohonanIzinKerja.objects.select_for_update().get(
            pk=permohonan.pk
        )
        if permohonan.status != StatusPermohonan.DISETUJUI:
            raise ValidationError(
                "Permit tidak lagi berstatus APPROVED."
            )
        penutupan = PermohonanPenutupan.objects.create(
            permohonan=permohonan,
            diajukan_oleh_karyawan=permohonan.pemohon_karyawan,
            nama_pengaju_snapshot=permohonan.nama_pemohon,
            email_pengaju_snapshot=permohonan.email_pemohon,
            tanggal_selesai_aktual=data["tanggal_selesai_aktual"],
            jam_selesai_aktual=data["jam_selesai_aktual"],
            ada_insiden=bool(data.get("ada_insiden")),
            uraian_insiden=(data.get("uraian_insiden") or "").strip(),
            catatan_penutupan=(data.get("catatan_penutupan") or "").strip(),
            status_penutupan=StatusPenutupan.MENUNGGU_PEMBERI_KERJA,
        )
        for item in ItemChecklistPenutupan.objects.filter(aktif=True):
            nilai, keterangan = jawaban.get(item.pk, ("", ""))
            if nilai not in ("ya", "tidak"):
                continue
            PermohonanPenutupanChecklist.objects.create(
                penutupan=penutupan,
                item_penutupan=item,
                teks_item_snapshot=item.teks_item,
                wajib_snapshot=item.wajib,
                jawaban=nilai,
                keterangan=(keterangan or "").strip(),
            )
        _buat_baris_persetujuan_penutupan(penutupan)
        permohonan.status = StatusPermohonan.MENUNGGU_PENUTUPAN_USER
        permohonan.save(update_fields=["status"])
        _catat_audit(
            permohonan,
            LogAudit.Kejadian.PENUTUPAN_DIAJUKAN,
            pelaku=permohonan.email_pemohon,
            detail={"nomor_izin": permohonan.nomor_izin},
        )

    # Email tahap pertama dikirim setelah transaksi tersimpan.
    kirim_email_tahap_penutupan(
        penutupan, TingkatPersetujuan.PEMBERI_KERJA, base_url
    )
    return penutupan


def _buat_baris_persetujuan_penutupan(penutupan):
    """Buat baris persetujuan penutupan (User → Area → HSE).

    Pemberi Kerja: satu baris (email dari permit). Area: satu baris
    per penyetuju aktif area itu. HSE: satu baris kelompok — pelaku
    diisi saat keputusan dibuat. Tanpa tingkat Direktur.
    """
    permohonan = penutupan.permohonan
    sekarang = timezone.now() + timedelta(days=MASA_BERLAKU_TOKEN_HARI)
    PermohonanPersetujuanPenutupan.objects.create(
        penutupan=penutupan,
        tingkat=TingkatPersetujuan.PEMBERI_KERJA,
        urutan_tingkat=1,
        karyawan=permohonan.pemberi_kerja_karyawan,
        nama_penyetuju_snapshot=permohonan.nama_pemberi_kerja,
        email_penyetuju_snapshot=permohonan.email_pemberi_kerja,
        dasar_kelayakan=DasarKelayakan.DITUNJUK,
        token_kedaluwarsa_pada=sekarang,
    )
    for penyetuju in daftar_penyetuju_area(permohonan.area):
        PermohonanPersetujuanPenutupan.objects.create(
            penutupan=penutupan,
            tingkat=TingkatPersetujuan.AREA,
            urutan_tingkat=2,
            karyawan=penyetuju,
            nama_penyetuju_snapshot=penyetuju.nama_karyawan,
            email_penyetuju_snapshot=penyetuju.email,
            dasar_kelayakan=DasarKelayakan.PEMETAAN_AREA,
            token_kedaluwarsa_pada=sekarang,
        )
    PermohonanPersetujuanPenutupan.objects.create(
        penutupan=penutupan,
        tingkat=TingkatPersetujuan.HSE,
        urutan_tingkat=3,
        dasar_kelayakan=DasarKelayakan.DEPARTEMEN_HSE,
        token_kedaluwarsa_pada=sekarang,
    )


# ------------------------------------------------------------------ token penutupan
def buat_tautan_penutupan(baris, email, base_url=""):
    """Tautan persetujuan penutupan bertanda tangan untuk satu penerima.

    Sama polanya dengan tautan pembuka, dengan garam berbeda sehingga
    token pembuka tidak pernah berlaku untuk penutupan, dan sebaliknya.
    """
    muatan = {"baris": baris.pk, "email": _rapikan_email(email)}
    token = signing.dumps(muatan, salt=GARAM_TOKEN_PENUTUPAN)
    if baris.tingkat in (
        TingkatPersetujuan.PEMBERI_KERJA,
        TingkatPersetujuan.AREA,
    ):
        baris.token_hash = hashlib.sha256(token.encode()).hexdigest()
        baris.token_kedaluwarsa_pada = timezone.now() + timedelta(
            days=MASA_BERLAKU_TOKEN_HARI
        )
        baris.save(update_fields=["token_hash", "token_kedaluwarsa_pada"])
    return (
        f"{base_url.rstrip('/')}{reverse('persetujuan-penutupan')}"
        f"?token={token}"
    )


def urai_tautan_penutupan(token):
    """Uraikan token penutupan menjadi ``(baris, email)``."""
    try:
        muatan = signing.loads(token, salt=GARAM_TOKEN_PENUTUPAN)
        baris = PermohonanPersetujuanPenutupan.objects.select_related(
            "penutupan__permohonan"
        ).get(pk=muatan["baris"])
    except (signing.BadSignature, KeyError, TypeError, ValueError,
            PermohonanPersetujuanPenutupan.DoesNotExist):
        raise TokenTidakValid("Tautan penutupan tidak valid.")
    email = _rapikan_email(muatan.get("email", ""))
    if not email:
        raise TokenTidakValid("Tautan penutupan tidak valid.")
    if (
        baris.token_kedaluwarsa_pada
        and timezone.now() > baris.token_kedaluwarsa_pada
    ):
        raise TokenTidakValid("Tautan penutupan sudah kedaluwarsa.")
    return baris, email


# ------------------------------------------------------------------ email penutupan
def _pastikan_baris_tahap_penutupan(penutupan, tingkat):
    """Pastikan ada baris persetujuan penutupan untuk penerima saat ini.

    Sama masalahnya dengan alur pembuka: baris dibuat sebagai snapshot
    saat penutupan diajukan, jadi penyetuju yang ditunjuk belakangan
    tidak punya baris untuk ditautkan tokennya.
    """
    permohonan = penutupan.permohonan
    sekarang = timezone.now() + timedelta(days=MASA_BERLAKU_TOKEN_HARI)
    for karyawan, email, nama in penerima_tingkat(permohonan, tingkat):
        if tingkat == TingkatPersetujuan.HSE:
            PermohonanPersetujuanPenutupan.objects.get_or_create(
                penutupan=penutupan,
                tingkat=tingkat,
                defaults={
                    "urutan_tingkat": _URUTAN_TINGKAT[tingkat],
                    "dasar_kelayakan": _DASAR_TINGKAT[tingkat],
                    "token_kedaluwarsa_pada": sekarang,
                },
            )
            continue
        PermohonanPersetujuanPenutupan.objects.get_or_create(
            penutupan=penutupan,
            tingkat=tingkat,
            email_penyetuju_snapshot=_rapikan_email(email),
            defaults={
                "urutan_tingkat": _URUTAN_TINGKAT[tingkat],
                "karyawan": karyawan,
                "nama_penyetuju_snapshot": nama,
                "dasar_kelayakan": _DASAR_TINGKAT[tingkat],
                "token_kedaluwarsa_pada": sekarang,
            },
        )


def kirim_email_tahap_penutupan(penutupan, tingkat, base_url=""):
    """Kirim email tahap penutupan ke semua penerima tingkat itu."""
    _pastikan_baris_tahap_penutupan(penutupan, tingkat)
    permohonan = penutupan.permohonan
    penerima = penerima_tingkat(permohonan, tingkat)
    baris_tingkat = PermohonanPersetujuanPenutupan.objects.filter(
        penutupan=penutupan, tingkat=tingkat
    )
    terkirim = []
    for karyawan, email, nama in penerima:
        baris = baris_tingkat.filter(
            email_penyetuju_snapshot=email
        ).first() or baris_tingkat.first()
        if baris is None:
            continue
        tautan = buat_tautan_penutupan(baris, email, base_url)
        subjek = (
            f"[PTW] Penutupan {permohonan.nomor_izin} — "
            f"{baris.get_tingkat_display()}"
        )
        isi = (
            f"Yth. {nama},\n\n"
            f"Formulir Penutupan permit {permohonan.nomor_izin} "
            f"({permohonan.nama_pemohon}, {permohonan.nama_area_snapshot}) "
            f"menunggu persetujuan Anda sebagai "
            f"{baris.get_tingkat_display()}.\n\n"
            f"Pekerjaan selesai {penutupan.tanggal_selesai_aktual} "
            f"{format_jam(penutupan.jam_selesai_aktual)}.\n"
        )
        if penutupan.ada_insiden:
            isi += (
                "Catatan: ada insiden selama pekerjaan — lihat uraian "
                "insiden pada formulir.\n\n"
            )
        isi += (
            f"Buka tautan ini untuk menyetujui atau menolak penutupan:\n"
            f"{tautan}\n\n"
            "Tautan ini hanya berlaku untuk Anda dan hanya untuk tingkat "
            "ini.\n— Sistem Manajemen Permit, ExpertPath Indonesia\n"
        )
        if _kirim_email(email, subjek, isi, base_url):
            terkirim.append(email)
    if terkirim and baris_tingkat.exists():
        baris_tingkat.update(email_terkirim_pada=timezone.now())
    return terkirim


# ------------------------------------------------------------------ keputusan penutupan
def _baris_penutupan_untuk_keputusan(penutupan, tingkat, karyawan, email):
    """Baris persetujuan penutupan yang masih MENUNGGU untuk pelaku ini."""
    email = _rapikan_email(email)
    if tingkat in (TingkatPersetujuan.PEMBERI_KERJA, TingkatPersetujuan.AREA):
        return PermohonanPersetujuanPenutupan.objects.filter(
            penutupan=penutupan,
            tingkat=tingkat,
            keputusan=Keputusan.MENUNGGU,
            email_penyetuju_snapshot=email,
        ).first()
    return PermohonanPersetujuanPenutupan.objects.filter(
        penutupan=penutupan,
        tingkat=tingkat,
        keputusan=Keputusan.MENUNGGU,
    ).first()


def _tingkat_penutupan_dari_status(status_penutupan):
    for tingkat, status_tingkat in STATUS_PENUTUPAN_TINGKAT.items():
        if status_tingkat == status_penutupan:
            return tingkat
    raise ValidationError(
        f"Status penutupan {status_penutupan} bukan status persetujuan."
    )


def lanjutkan_penutupan(penutupan, karyawan, email, base_url=""):
    """Pindahkan penutupan ke tingkat berikut, atau tutup permit.

    Menangani auto-skip (tingkat berikut orangnya sama), penahanan
    bila tidak ada penyetuju, dan penutupan permit setelah HSE
    menyetujui (status permit menjadi CLOSED).
    """
    permohonan = penutupan.permohonan
    tingkat_saat_ini = _tingkat_penutupan_dari_status(
        penutupan.status_penutupan
    )
    indeks = TINGKAT_PENUTUPAN.index(tingkat_saat_ini)
    for tingkat_berikut in TINGKAT_PENUTUPAN[indeks + 1:]:
        if _pelaku_berikutnya_sama(
            permohonan, tingkat_berikut, karyawan, email
        ):
            for baris in PermohonanPersetujuanPenutupan.objects.filter(
                penutupan=penutupan,
                tingkat=tingkat_berikut,
                keputusan=Keputusan.MENUNGGU,
            ):
                _catat_keputusan(
                    baris,
                    karyawan,
                    email,
                    Keputusan.TERLEWATI,
                    pertahankan_email=True,
                )
                baris.terlewati_otomatis = True
                baris.catatan = (
                    f"auto-skip: {baris.nama_penyetuju_snapshot} sudah "
                    "menyetujui tingkat sebelumnya"
                )
                baris.save(update_fields=["terlewati_otomatis", "catatan"])
            _catat_audit(
                permohonan,
                LogAudit.Kejadian.TERLEWATI,
                tingkat=tingkat_berikut,
                pelaku=email,
                detail={
                    "alasan": "auto-skip penutupan: orang yang sama",
                    "penutupan": penutupan.pk,
                },
            )
            continue
        penerima = penerima_tingkat(permohonan, tingkat_berikut)
        if not penerima:
            _catat_audit(
                permohonan,
                LogAudit.Kejadian.PENUTUPAN_DIAJUKAN,
                tingkat=tingkat_berikut,
                pelaku="sistem",
                detail={
                    "alasan": "tidak ada penyetuju penutupan — ditahan",
                    "penutupan": penutupan.pk,
                },
            )
            kirim_email_admin(
                permohonan,
                f"Tidak ada penyetuju penutupan untuk tingkat "
                f"{tingkat_berikut} — penutupan {permohonan.nomor_izin} "
                f"ditahan di {STATUS_PENUTUPAN_TINGKAT[tingkat_berikut]}.",
            )
            penutupan.status_penutupan = STATUS_PENUTUPAN_TINGKAT[
                tingkat_berikut
            ]
            penutupan.save(update_fields=["status_penutupan"])
            permohonan.status = {
                TingkatPersetujuan.PEMBERI_KERJA: StatusPermohonan.MENUNGGU_PENUTUPAN_USER,
                TingkatPersetujuan.AREA: StatusPermohonan.MENUNGGU_PENUTUPAN_AREA,
                TingkatPersetujuan.HSE: StatusPermohonan.MENUNGGU_PENUTUPAN_HSE,
            }[tingkat_berikut]
            permohonan.save(update_fields=["status"])
            return penutupan
        penutupan.status_penutupan = STATUS_PENUTUPAN_TINGKAT[tingkat_berikut]
        penutupan.save(update_fields=["status_penutupan"])
        permohonan.status = {
            TingkatPersetujuan.PEMBERI_KERJA: StatusPermohonan.MENUNGGU_PENUTUPAN_USER,
            TingkatPersetujuan.AREA: StatusPermohonan.MENUNGGU_PENUTUPAN_AREA,
            TingkatPersetujuan.HSE: StatusPermohonan.MENUNGGU_PENUTUPAN_HSE,
        }[tingkat_berikut]
        permohonan.save(update_fields=["status"])
        kirim_email_tahap_penutupan(penutupan, tingkat_berikut, base_url)
        return penutupan
    # Tidak ada tingkat berikut — HSE menyetujui penutupan.
    penutupan.status_penutupan = StatusPenutupan.DITUTUP
    penutupan.selesai_pada = timezone.now()
    penutupan.save(update_fields=["status_penutupan", "selesai_pada"])
    permohonan.status = StatusPermohonan.DITUTUP
    permohonan.selesai_pada = timezone.now()
    permohonan.save(update_fields=["status", "selesai_pada"])
    _catat_audit(
        permohonan,
        LogAudit.Kejadian.DITUTUP,
        pelaku=email,
        detail={
            "nomor_izin": permohonan.nomor_izin,
            "penutupan": penutupan.pk,
        },
    )
    kirim_email_pemohon(
        permohonan,
        f"[PTW] Permit {permohonan.nomor_izin} ditutup",
        f"Formulir Penutupan permit {permohonan.nomor_izin} sudah "
        "disetujui HSE. Permit resmi ditutup.\n"
        "— Sistem Manajemen Permit, ExpertPath Indonesia\n",
    )
    return penutupan


def setujui_penutupan(penutupan, tingkat, karyawan, email, base_url=""):
    """Setujui satu tingkat persetujuan penutupan.

    Memeriksa berurutan: penutupan masih pada status yang diharapkan
    tingkat itu, ada baris MENUNGGU untuk pelaku ini, dan pelaku
    memang layak saat klik. Satu transaksi, seperti pembuka.
    """
    with transaction.atomic():
        penutupan = PermohonanPenutupan.objects.select_for_update().get(
            pk=penutupan.pk
        )
        permohonan = penutupan.permohonan
        if penutupan.status_penutupan != STATUS_PENUTUPAN_TINGKAT.get(tingkat):
            raise ValidationError(
                "Penutupan tidak lagi berada pada tingkat ini "
                "(sudah diputuskan atau sudah berpindah)."
            )
        boleh, pesan = _periksa_kelayakan(permohonan, tingkat, karyawan, email)
        if not boleh:
            raise ValidationError(pesan)
        _pastikan_baris_tahap_penutupan(penutupan, tingkat)
        baris = _baris_penutupan_untuk_keputusan(
            penutupan, tingkat, karyawan, email
        )
        if baris is None:
            raise ValidationError(
                "Tidak ada persetujuan penutupan yang menunggu untuk Anda "
                "pada tingkat ini."
            )
        _catat_keputusan(baris, karyawan, email, Keputusan.DISETUJUI)
        _catat_audit(
            permohonan,
            LogAudit.Kejadian.PENUTUPAN_DISETUJUI,
            tingkat=tingkat,
            pelaku=email,
            detail={
                "nama": baris.nama_penyetuju_snapshot,
                "penutupan": penutupan.pk,
            },
        )
        lanjutkan_penutupan(penutupan, karyawan, email, base_url)
    return PermohonanPenutupan.objects.get(pk=penutupan.pk)


def tolak_penutupan(penutupan, tingkat, karyawan, email, alasan, base_url=""):
    """Tolak Formulir Penutupan di satu tingkat — alasan wajib.

    Penolakan penutupan BUKAN penolakan permit: status permit kembali
    ke APPROVED (terbuka, menunggu penutupan) dan pemohon dapat
    mengajukan ulang Formulir Penutupan yang diperbaiki sebagai baris
    baru (Rencana §4).
    """
    alasan = (alasan or "").strip()
    if not alasan:
        raise ValidationError("Alasan penolakan wajib diisi.")
    with transaction.atomic():
        penutupan = PermohonanPenutupan.objects.select_for_update().get(
            pk=penutupan.pk
        )
        permohonan = penutupan.permohonan
        if penutupan.status_penutupan != STATUS_PENUTUPAN_TINGKAT.get(tingkat):
            raise ValidationError(
                "Penutupan tidak lagi berada pada tingkat ini "
                "(sudah diputuskan atau sudah berpindah)."
            )
        boleh, pesan = _periksa_kelayakan(permohonan, tingkat, karyawan, email)
        if not boleh:
            raise ValidationError(pesan)
        _pastikan_baris_tahap_penutupan(penutupan, tingkat)
        baris = _baris_penutupan_untuk_keputusan(
            penutupan, tingkat, karyawan, email
        )
        if baris is None:
            raise ValidationError(
                "Tidak ada persetujuan penutupan yang menunggu untuk Anda "
                "pada tingkat ini."
            )
        _catat_keputusan(baris, karyawan, email, Keputusan.DITOLAK, alasan)
        penutupan.status_penutupan = StatusPenutupan.DITOLAK
        penutupan.alasan_penolakan = alasan
        penutupan.save(
            update_fields=["status_penutupan", "alasan_penolakan"]
        )
        permohonan.status = StatusPermohonan.DISETUJUI
        permohonan.save(update_fields=["status"])
        _catat_audit(
            permohonan,
            LogAudit.Kejadian.PENUTUPAN_DITOLAK,
            tingkat=tingkat,
            pelaku=email,
            detail={
                "nama": baris.nama_penyetuju_snapshot,
                "alasan": alasan,
                "penutupan": penutupan.pk,
            },
        )
        kirim_email_pemohon(
            permohonan,
            f"[PTW] Penutupan {permohonan.nomor_izin} ditolak",
            f"Formulir Penutupan permit {permohonan.nomor_izin} ditolak "
            f"oleh {baris.nama_penyetuju_snapshot} "
            f"({baris.get_tingkat_display()}).\n\nAlasan: {alasan}\n"
            "Silakan perbaiki dan ajukan ulang Formulir Penutupan.\n"
            "— Sistem Manajemen Permit, ExpertPath Indonesia\n",
        )
    return PermohonanPenutupan.objects.get(pk=penutupan.pk)


def kirim_ulang_email_tahap_penutupan(penutupan, base_url=""):
    """Kirim ulang email tahap penutupan yang sedang menunggu (Konsol)."""
    tingkat = _tingkat_penutupan_dari_status(penutupan.status_penutupan)
    penerima = penerima_tingkat(penutupan.permohonan, tingkat)
    terkirim = kirim_email_tahap_penutupan(penutupan, tingkat, base_url)
    if not penerima:
        alasan = "tidak ada penyetuju untuk tingkat ini"
    elif not terkirim:
        alasan = "email gagal terkirim"
    else:
        alasan = "terkirim"
    _catat_audit(
        penutupan.permohonan,
        LogAudit.Kejadian.EMAIL_DIKIRIM_ULANG,
        tingkat=tingkat,
        detail={
            "penerima": [email for _, email, _ in penerima],
            "terkirim": terkirim,
            "hasil": alasan,
            "penutupan": penutupan.pk,
        },
    )
    return terkirim
