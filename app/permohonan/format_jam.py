"""
Format jam — Sistem Manajemen Permit, ExpertPath Indonesia.

Jam ditampilkan 24 jam bila pengaturan ``format_jam_24`` aktif
(bawaan: aktif), atau 12 jam bila dimatikan lewat Pengaturan Sistem.
Validasi jam tidak berubah — hanya tampilannya.
"""

from permohonan.models import PengaturanSistem


def format_jam_24_aktif():
    """Apakah tampilan jam 24 jam aktif (pengaturan_sistem)?"""
    try:
        nilai = PengaturanSistem.objects.get(kunci="format_jam_24").nilai
    except PengaturanSistem.DoesNotExist:
        return True
    return nilai.strip().lower() in ("1", "true", "ya", "yes")


def format_jam(jam):
    """Format satu ``datetime.time`` sesuai pengaturan ("" bila None)."""
    if jam is None:
        return ""
    if format_jam_24_aktif():
        return jam.strftime("%H:%M")
    return jam.strftime("%I:%M %p")
