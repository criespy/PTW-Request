"""URL utama Sistem Manajemen Permit — ExpertPath Indonesia."""

from django.urls import include, path

urlpatterns = [
    # Konsol Admin kustom (bukan Django Admin bawaan) melayani seluruh
    # permukaan web Slice 1: login, beranda, dan CRUD data master.
    path("", include("konsol.urls")),
]
