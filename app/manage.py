#!/usr/bin/env python
"""Utilitas baris perintah Django untuk Sistem Manajemen Permit."""
import os
import sys


def main():
    """Jalankan perintah administratif Django."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django tidak ditemukan. Pasang requirements dan aktifkan "
            "virtualenv terlebih dahulu."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
