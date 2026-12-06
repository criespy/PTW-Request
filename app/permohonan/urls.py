"""URL publik — formulir pengajuan, detail permit, tautan persetujuan."""

from django.urls import path

from . import views

urlpatterns = [
    path("ajukan/", views.AjukanView.as_view(), name="ajukan"),
    path(
        "ajukan/cari-karyawan/",
        views.CariKaryawanView.as_view(),
        name="cari-karyawan",
    ),
    path(
        "ajukan/selesai/<path:nomor>/",
        views.PengajuanSelesaiView.as_view(),
        name="pengajuan-selesai",
    ),
    # Penutupan HARUS sebelum detail: <path:nomor> pada detail akan
    # menelan ".../penutupan/" bila urutannya dibalik.
    path(
        "izin/<path:nomor>/penutupan/",
        views.AjukanPenutupanView.as_view(),
        name="ajukan-penutupan",
    ),
    path("izin/<path:nomor>/", views.DetailIzinView.as_view(), name="detail-izin"),
    path("persetujuan/", views.PersetujuanView.as_view(), name="persetujuan"),
    path(
        "penutupan-persetujuan/",
        views.PersetujuanPenutupanView.as_view(),
        name="persetujuan-penutupan",
    ),
]
