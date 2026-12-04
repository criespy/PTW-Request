"""
PDF permit — Sistem Manajemen Permit, ExpertPath Indonesia.

Slice 3: permit yang sudah disetujui diterbitkan sebagai PDF bersih
(WeasyPrint, Rencana §8). Diunduh dari halaman detail di Konsol
(login wajib, hak yang sama dengan detail). Tidak ada penukaran mesin
secara diam-diam: bila WeasyPrint tidak terpasang, unduhan gagal
dengan pesan yang jelas, bukan PDF dari mesin lain.
"""

from django.template.loader import render_to_string
from django.utils import timezone

from permohonan.models import PengaturanSistem


def nama_perusahaan_pdf():
    """Nama perusahaan pada kop PDF — dari Pengaturan Sistem."""
    try:
        return PengaturanSistem.objects.get(
            kunci="nama_perusahaan"
        ).nilai or "ExpertPath Indonesia"
    except PengaturanSistem.DoesNotExist:
        return "ExpertPath Indonesia"


def render_pdf_izin(permohonan):
    """Render permit sebagai PDF (bytes).

    Memuat ulang permit beserta seluruh relasinya agar PDF selalu
    menampilkan snapshot yang tersimpan, bukan data master terbaru.
    """
    from permohonan.models import PermohonanIzinKerja

    izin = PermohonanIzinKerja.objects.select_related(
        "gedung", "area", "departemen", "perusahaan"
    ).prefetch_related(
        "daftar_pekerja",
        "daftar_pekerjaan",
        "daftar_apd",
        "daftar_checklist",
        "daftar_persetujuan",
        "daftar_penutupan__daftar_checklist",
        "daftar_penutupan__daftar_persetujuan",
    ).get(pk=permohonan.pk)
    try:
        from weasyprint import HTML
    except ImportError as exc:
        raise RuntimeError(
            "WeasyPrint belum terpasang — PDF permit tidak dapat dibuat."
        ) from exc
    html = render_to_string(
        "permohonan/pdf_izin.html",
        {
            "izin": izin,
            "perusahaan": nama_perusahaan_pdf(),
            "dibuat_pada": timezone.localtime(),
            "penutupan": izin.penutupan_terakhir,
        },
    )
    return HTML(string=html).write_pdf()
