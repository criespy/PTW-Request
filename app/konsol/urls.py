"""URL Konsol Admin kustom — login sama dengan Dasbor (satu sesi)."""

from django.urls import path

from . import views

urlpatterns = [
    path("", views.beranda_akar, name="beranda-akar"),
    path("masuk/", views.MasukView.as_view(), name="masuk"),
    path("keluar/", views.keluar, name="keluar"),
    path("logo-perusahaan/", views.LogoPerusahaan.as_view(), name="logo-perusahaan"),
    path("konsol/", views.BerandaView.as_view(), name="beranda"),
    path("konsol/tema/", views.SimpanTema.as_view(), name="tema"),
    path("konsol/log-audit/", views.DaftarLogAudit.as_view(), name="log-audit"),
    path("konsol/antrean-hse/", views.DaftarAntreanHse.as_view(), name="antrean-hse"),
    path("konsol/izin/<int:pk>/", views.DetailIzin.as_view(), name="detail-izin"),
    path(
        "konsol/izin/<int:pk>/pdf/",
        views.UnduhPdfIzin.as_view(),
        name="unduh-pdf",
    ),
    path(
        "konsol/izin/<int:pk>/kirim-ulang/",
        views.KirimUlangEmail.as_view(),
        name="kirim-ulang",
    ),
    path(
        "konsol/penutupan/<int:pk>/kirim-ulang/",
        views.KirimUlangEmailPenutupan.as_view(),
        name="kirim-ulang-penutupan",
    ),
    path("konsol/pengguna/", views.DaftarPengguna.as_view(), name="pengguna"),
    path(
        "konsol/pengguna/tambah/",
        views.TambahPengguna.as_view(),
        name="pengguna-tambah",
    ),
    path(
        "konsol/pengguna/<int:pk>/aktif/",
        views.AlihAktifPengguna.as_view(),
        name="pengguna-aktif",
    ),
    path(
        "konsol/pengaturan/",
        views.DaftarPengaturan.as_view(),
        name="pengaturan",
    ),
    path(
        "konsol/pengaturan/<str:pk>/ubah/",
        views.UbahPengaturan.as_view(),
        name="pengaturan-ubah",
    ),
    path(
        "konsol/pengaturan-tampilan/",
        views.PengaturanTampilan.as_view(),
        name="pengaturan-tampilan",
    ),
    path(
        "konsol/pengaturan-email/",
        views.PengaturanEmail.as_view(),
        name="pengaturan-email",
    ),
    path(
        "konsol/pengaturan-email/uji/",
        views.UjiEmail.as_view(),
        name="pengaturan-email-uji",
    ),
    path(
        "konsol/<slug:master>/",
        views.DaftarMaster.as_view(),
        name="master-daftar",
    ),
    path(
        "konsol/<slug:master>/tambah/",
        views.TambahMaster.as_view(),
        name="master-tambah",
    ),
    path(
        "konsol/<slug:master>/<int:pk>/ubah/",
        views.UbahMaster.as_view(),
        name="master-ubah",
    ),
    path(
        "konsol/<slug:master>/<int:pk>/aktif/",
        views.AlihAktifMaster.as_view(),
        name="master-aktif",
    ),
]
