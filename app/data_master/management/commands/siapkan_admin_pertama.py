"""
Buat administrator pertama: baris Karyawan + akun Pengguna peran ADMIN.

Kata sandi akun login TIDAK dibuat di sini — jalankan `createsuperuser`
dengan username yang sama sesudahnya; kata sandi ditetapkan Aries sendiri
saat pembuatan dan tidak pernah ditulis di dokumen atau di repo.
"""

from django.core.management.base import BaseCommand, CommandError

from data_master.models import Karyawan
from permohonan.models import Pengguna


class Command(BaseCommand):
    help = "Buat administrator pertama (Karyawan + Pengguna ADMIN)."

    def add_arguments(self, parser):
        parser.add_argument("--nama", default="Aries")
        parser.add_argument("--email", default="aries@expertpath.id")
        parser.add_argument("--username", default="aries")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        karyawan, dibuat_karyawan = Karyawan.objects.get_or_create(
            email=email,
            defaults={
                "nama_karyawan": options["nama"],
                "jenis_karyawan": Karyawan.JenisKaryawan.INTERNAL,
            },
        )
        if dibuat_karyawan:
            self.stdout.write(f"Karyawan {karyawan.nama_karyawan} dibuat.")
        else:
            self.stdout.write(f"Karyawan {karyawan.nama_karyawan} sudah ada.")

        pengguna, dibuat_pengguna = Pengguna.objects.get_or_create(
            username=options["username"],
            defaults={
                "karyawan": karyawan,
                "peran": Pengguna.Peran.ADMIN,
                "sumber_login": Pengguna.SumberLogin.LOKAL,
            },
        )
        if not dibuat_pengguna and pengguna.karyawan_id != karyawan.id:
            raise CommandError(
                f"Username {pengguna.username} sudah tertaut ke karyawan lain."
            )
        self.stdout.write(
            f"Pengguna {pengguna.username} (ADMIN, LOKAL): "
            f"{'dibuat' if dibuat_pengguna else 'sudah ada'}."
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Lanjutkan dengan: python manage.py createsuperuser "
                f"--username {pengguna.username} --email {email}"
            )
        )
