"""
View Konsol Admin kustom — Sistem Manajemen Permit, ExpertPath Indonesia.

Bukan Django Admin bawaan. Semua pembatasan hak ditegakkan di sini
(sisi server), bukan hanya dengan menyembunyikan menu.
"""

from django.contrib.auth import logout as keluar_sesi
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import ListView, TemplateView, UpdateView
from django.views.generic.edit import CreateView

from data_master.models import (
    Area,
    ItemChecklistPenutupan,
    Karyawan,
    PenyetujuArea,
)
from permohonan.alur_kerja import kirim_ulang_email_tahap
from permohonan.models import (
    LogAudit,
    PengaturanSistem,
    Pengguna,
    PermohonanIzinKerja,
    StatusPermohonan,
)
from .forms import DAFTAR_MASTER, FORMULIR_MASTER, FormulirPengaturan, buat_formulir_master
from .izin import (
    boleh_kelola_master,
    boleh_kelola_pengguna,
    boleh_masuk_konsol,
    label_peran,
)


# ------------------------------------------------------------------ mixin
class KonsolMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Syarat masuk Konsol Admin: login + akun Pengguna / superuser."""

    def test_func(self):
        return boleh_masuk_konsol(self.request.user)

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks["peran"] = label_peran(self.request.user)
        konteks["menu_master"] = [
            (slug, judul) for slug, (judul, _, _) in DAFTAR_MASTER.items()
        ]
        return konteks


class KelolaMasterMixin(KonsolMixin):
    """Syarat ubah data master: superuser atau peran ADMIN/HSE."""

    def test_func(self):
        return super().test_func() and boleh_kelola_master(self.request.user)


class SuperuserMixin(KonsolMixin):
    """Syarat kelola pengguna & pengaturan: superuser saja."""

    def test_func(self):
        return super().test_func() and boleh_kelola_pengguna(self.request.user)


# ------------------------------------------------------------------ masuk
class MasukView(LoginView):
    """Halaman login Konsol Admin — sama dengan login Dasbor."""

    template_name = "konsol/masuk.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks["peran"] = ""
        return konteks


def beranda_akar(request):
    """Akar situs: ke Konsol bila sudah login, ke halaman masuk bila belum."""
    if request.user.is_authenticated and boleh_masuk_konsol(request.user):
        return redirect("beranda")
    return redirect("masuk")


def keluar(request):
    """Keluar (POST) — GET menampilkan konfirmasi."""
    if request.method == "POST":
        keluar_sesi(request)
        return redirect("masuk")
    return render(request, "konsol/keluar.html", {"peran": label_peran(request.user)})


# ------------------------------------------------------------------ beranda
class BerandaView(KonsolMixin, TemplateView):
    template_name = "konsol/beranda.html"

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        total = PermohonanIzinKerja.objects.count()
        terbuka = PermohonanIzinKerja.objects.filter(
            status__startswith="PENDING"
        ).count() + PermohonanIzinKerja.objects.filter(
            status="APPROVED"
        ).count()
        tertutup = PermohonanIzinKerja.objects.filter(
            status__in=["CLOSED", "REJECTED"]
        ).count()
        konteks.update(
            {
                "total_izin": total,
                "izin_terbuka": terbuka,
                "izin_tertutup": tertutup,
                "jumlah_gedung": Area.objects.values("gedung").distinct().count(),
                "jumlah_area": Area.objects.count(),
                "jumlah_karyawan": Karyawan.objects.filter(aktif=True).count(),
                "jumlah_penyetuju_area": PenyetujuArea.objects.filter(
                    aktif=True
                ).count(),
                "peringatan": self._peringatan(),
                "izin_terbaru": PermohonanIzinKerja.objects.order_by(
                    "-diajukan_pada"
                )[:10],
            }
        )
        return konteks

    def _peringatan(self):
        """Peringatan konfigurasi (Desain Database Bagian 8)."""
        peringatan = []
        if not Karyawan.objects.filter(aktif=True, departemen__kode_departemen="HSE").exists():
            peringatan.append(
                "Belum ada karyawan aktif di Departemen HSE — tingkat HSE "
                "tidak dapat diputuskan."
            )
        if not Karyawan.objects.filter(aktif=True, adalah_direktur=True).exists():
            peringatan.append(
                "Belum ada karyawan yang ditandai sebagai Direktur."
            )
        if not ItemChecklistPenutupan.objects.filter(aktif=True, wajib=True).exists():
            peringatan.append(
                "Checklist Penutupan belum punya item aktif yang wajib."
            )
        area_tanpa_penyetuju = Area.objects.filter(
            aktif=True
        ).exclude(
            daftar_penyetuju__aktif=True
        ).count()
        if area_tanpa_penyetuju:
            peringatan.append(
                f"{area_tanpa_penyetuju} area aktif belum punya penyetuju aktif."
            )
        return peringatan


# ------------------------------------------------------------------ master
def _info_master(slug):
    judul, model, kolom = DAFTAR_MASTER[slug]
    return judul, model, kolom


class DaftarMaster(KonsolMixin, ListView):
    template_name = "konsol/daftar.html"
    paginate_by = 25

    def dispatch(self, request, *args, **kwargs):
        self.judul, self.model, self.kolom = _info_master(kwargs["master"])
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.model.objects.order_by("id")

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        baris_tabel = []
        for baris in konteks["object_list"]:
            nilai = []
            for nama_field, _ in self.kolom:
                isi = getattr(baris, nama_field, None)
                if isi is None:
                    nilai.append("—")
                elif isinstance(isi, bool):
                    nilai.append("Ya" if isi else "Tidak")
                else:
                    nilai.append(str(isi))
            baris_tabel.append((baris, nilai))
        konteks.update(
            {
                "judul": self.judul,
                "slug": self.kwargs["master"],
                "kolom": self.kolom,
                "baris_tabel": baris_tabel,
                "boleh_ubah": boleh_kelola_master(self.request.user),
            }
        )
        return konteks


class TambahMaster(KelolaMasterMixin, CreateView):
    template_name = "konsol/formulir.html"

    def dispatch(self, request, *args, **kwargs):
        self.judul, self.model, _ = _info_master(kwargs["master"])
        model_form, fields = FORMULIR_MASTER[kwargs["master"]]
        self.form_class = buat_formulir_master(model_form, fields)
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.model.objects.all()

    def get_success_url(self):
        return reverse("master-daftar", kwargs={"master": self.kwargs["master"]})

    def form_valid(self, form):
        form.instance.dibuat_oleh = self.request.user.get_username()
        form.instance.diubah_oleh = self.request.user.get_username()
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks.update(
            {"judul": f"Tambah {self.judul}", "slug": self.kwargs["master"]}
        )
        return konteks


class UbahMaster(KelolaMasterMixin, UpdateView):
    template_name = "konsol/formulir.html"

    def dispatch(self, request, *args, **kwargs):
        self.judul, self.model, _ = _info_master(kwargs["master"])
        model_form, fields = FORMULIR_MASTER[kwargs["master"]]
        self.form_class = buat_formulir_master(model_form, fields)
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.model.objects.all()

    def get_success_url(self):
        return reverse("master-daftar", kwargs={"master": self.kwargs["master"]})

    def form_valid(self, form):
        form.instance.diubah_oleh = self.request.user.get_username()
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks.update(
            {"judul": f"Ubah {self.judul}", "slug": self.kwargs["master"]}
        )
        return konteks


class AlihAktifMaster(KelolaMasterMixin, View):
    """Nonaktifkan / aktifkan lagi satu baris master (POST saja)."""

    def post(self, request, master, pk):
        _, model, _ = _info_master(master)
        baris = get_object_or_404(model, pk=pk)
        baris.aktif = not baris.aktif
        baris.diubah_oleh = request.user.get_username()
        baris.save(update_fields=["aktif", "diubah_pada", "diubah_oleh"])
        return redirect("master-daftar", master=master)


# ------------------------------------------------------------------ pengguna
class DaftarPengguna(SuperuserMixin, ListView):
    """Daftar akun pengguna — superuser saja (403 untuk HSE)."""

    template_name = "konsol/pengguna.html"
    model = Pengguna
    paginate_by = 25

    def get_queryset(self):
        return Pengguna.objects.select_related("karyawan").order_by("username")


class AlihAktifPengguna(SuperuserMixin, View):
    def post(self, request, pk):
        pengguna = get_object_or_404(Pengguna, pk=pk)
        pengguna.aktif = not pengguna.aktif
        pengguna.save(update_fields=["aktif", "diubah_pada"])
        return redirect("pengguna")


# ------------------------------------------------------------------ pengaturan
class DaftarPengaturan(SuperuserMixin, ListView):
    template_name = "konsol/pengaturan.html"
    model = PengaturanSistem
    paginate_by = 50

    def get_queryset(self):
        return PengaturanSistem.objects.order_by("kunci")


class UbahPengaturan(SuperuserMixin, UpdateView):
    template_name = "konsol/formulir.html"
    model = PengaturanSistem
    form_class = FormulirPengaturan

    def get_success_url(self):
        return reverse("pengaturan")

    def form_valid(self, form):
        form.instance.diubah_oleh = self.request.user.get_username()
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks.update({"judul": f"Ubah Pengaturan: {self.object.kunci}"})
        return konteks


# ------------------------------------------------------------------ log audit
class DaftarLogAudit(KonsolMixin, ListView):
    """Log audit — hanya baca, tidak bisa diubah dari Konsol."""

    template_name = "konsol/log_audit.html"
    model = LogAudit
    paginate_by = 50

    def get_queryset(self):
        return LogAudit.objects.select_related("permohonan").order_by(
            "-terjadi_pada"
        )


# ------------------------------------------------------------------ izin
class DaftarAntreanHse(KonsolMixin, ListView):
    """Antrean persetujuan HSE — permit yang menunggu tingkat HSE."""

    template_name = "konsol/antrean_hse.html"
    paginate_by = 25

    def get_queryset(self):
        return (
            PermohonanIzinKerja.objects.filter(
                status=StatusPermohonan.MENUNGGU_HSE
            )
            .select_related("gedung", "area")
            .order_by("-diajukan_pada")
        )


class DetailIzin(KonsolMixin, TemplateView):
    """Detail permit di Konsol — semua bagian + lini masa persetujuan."""

    template_name = "konsol/detail_izin.html"

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        izin = get_object_or_404(
            PermohonanIzinKerja.objects.select_related(
                "gedung", "area", "departemen", "perusahaan"
            ).prefetch_related(
                "daftar_pekerja",
                "daftar_pekerjaan",
                "daftar_apd",
                "daftar_checklist",
                "daftar_persetujuan",
                "daftar_log_audit",
            ),
            pk=kwargs["pk"],
        )
        konteks["izin"] = izin
        return konteks


class KirimUlangEmail(KonsolMixin, View):
    """Kirim ulang email tahap yang sedang menunggu (POST saja)."""

    def post(self, request, pk):
        izin = get_object_or_404(PermohonanIzinKerja, pk=pk)
        base_url = request.build_absolute_uri("/").rstrip("/")
        terkirim = kirim_ulang_email_tahap(izin, base_url)
        from django.contrib import messages

        if terkirim:
            messages.success(
                request,
                f"Email tahap dikirim ulang ke {', '.join(terkirim)}.",
            )
        else:
            messages.error(
                request,
                "Tidak ada email yang terkirim — periksa data master "
                "penyetuju tingkat ini.",
            )
        return redirect("detail-izin", pk=pk)
