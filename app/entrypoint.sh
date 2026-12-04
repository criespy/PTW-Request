#!/bin/sh
# Entrypoint: tunggu Postgres, migrasi, kumpulkan static, lalu Gunicorn.
# Superuser pertama dibuat dari env bila diisi (lihat README — kata sandi
# sebaiknya dibuat lewat `createsuperuser`, bukan dari .env).
set -e

echo "Menunggu PostgreSQL di ${DB_HOST:-db}:${DB_PORT:-5432}..."
python - <<'PY'
import os, time
import psycopg

for attempt in range(60):
    try:
        conn = psycopg.connect(
            host=os.environ.get("DB_HOST", "db"),
            port=int(os.environ.get("DB_PORT", "5432")),
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            dbname=os.environ.get("DB_NAME", "EXPERTPATH_PERMIT2WORK"),
            connect_timeout=5,
        )
        conn.close()
        print("PostgreSQL siap.")
        break
    except Exception as exc:
        if attempt == 59:
            raise
        print(f"  belum siap ({exc.__class__.__name__}), mencoba lagi...")
        time.sleep(2)
PY

python manage.py migrate --noinput
python manage.py collectstatic --noinput

if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
python - <<'PY'
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django

django.setup()
from django.contrib.auth import get_user_model

User = get_user_model()
username = os.environ["DJANGO_SUPERUSER_USERNAME"]
if not User.objects.filter(username=username).exists():
    User.objects.create_superuser(
        username=username,
        email=os.environ.get("DJANGO_SUPERUSER_EMAIL", ""),
        password=os.environ["DJANGO_SUPERUSER_PASSWORD"],
    )
    print(f"Superuser '{username}' dibuat.")
else:
    print(f"Superuser '{username}' sudah ada, dilewati.")
PY
fi

exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 2 \
    --threads 2 \
    --timeout 60 \
    --access-logfile - \
    --error-logfile -
