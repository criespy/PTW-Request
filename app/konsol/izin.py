"""
Pembatasan hak akses Konsol Admin — ditegakkan di view (sisi server).

Aturan (Rencana §9, Desain Database Bagian 8):
- Masuk Konsol Admin: pengguna terotentikasi dengan akun Pengguna yang
  tertaut ke Karyawan aktif, atau superuser.
- Kelola data master operasional: superuser, atau Pengguna peran ADMIN/HSE.
- Kelola data master pengguna (``pengguna``) dan Pengaturan Sistem:
  superuser saja. Administrator (HSE) tidak mengelola akun pengguna.
- PENGAWAS: lihat saja.
"""

from permohonan.models import Pengguna


def profil_pengguna(user):
    """Kembalikan baris Pengguna untuk user login, atau None."""
    if not user or not user.is_authenticated:
        return None
    return Pengguna.objects.filter(username=user.get_username()).first()


def boleh_masuk_konsol(user):
    """Boleh membuka Konsol Admin (beranda + daftar)."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profil = profil_pengguna(user)
    return bool(
        profil
        and profil.aktif
        and profil.karyawan_id
        and profil.karyawan.aktif
    )


def boleh_kelola_master(user):
    """Boleh tambah / ubah / nonaktifkan data master operasional."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profil = profil_pengguna(user)
    return bool(
        profil
        and profil.aktif
        and profil.peran in (Pengguna.Peran.ADMIN, Pengguna.Peran.HSE)
    )


def boleh_kelola_pengguna(user):
    """Boleh mengelola data master pengguna — superuser saja."""
    return bool(user and user.is_authenticated and user.is_superuser)


def label_peran(user):
    """Label peran untuk tampilan (dari Pengguna, atau Superuser)."""
    if not user or not user.is_authenticated:
        return ""
    if user.is_superuser:
        return "Superuser"
    profil = profil_pengguna(user)
    return profil.peran if profil else "Tanpa peran"
