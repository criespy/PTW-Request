"""URL publik — formulir pengajuan, detail permit, tautan persetujuan."""

from django.urls import path

from . import views

urlpatterns = [
    path("ajukan/", views.AjukanView.as_view(), name="ajukan"),
    path(
        "ajukan/selesai/<path:nomor>/",
        views.PengajuanSelesaiView.as_view(),
        name="pengajuan-selesai",
    ),
    path("izin/<path:nomor>/", views.DetailIzinView.as_view(), name="detail-izin"),
    path("persetujuan/", views.PersetujuanView.as_view(), name="persetujuan"),
]
