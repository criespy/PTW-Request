"""
Layanan alur kerja — Sistem Manajemen Permit, ExpertPath Indonesia.

Satu tempat untuk semua perubahan status dan aturan alur (Rencana §7):
view tidak pernah memperbarui status secara langsung.

Slice 1 hanya berisi penerbitan nomor permit. Fungsi alur persetujuan
(``setujui_permohonan()``, ``tolak_permohonan()``, ``lanjutkan_alur()``,
``perlu_persetujuan_direktur()``, ``validasi_jadwal()``,
``ajukan_penutupan()``) datang di Slice 2–3.
"""

from datetime import date

from django.db import transaction

from .models import KategoriPemohon, UrutanNomorIzin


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
