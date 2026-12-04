"""
View publik — Sistem Manajemen Permit, ExpertPath Indonesia.

Formulir pengajuan (tanpa login), tampilan detail permit, dan halaman
persetujuan dari tautan email (Rencana §5.1–5.2). View tidak pernah
memperbarui status secara langsung — semua keputusan lewat
``alur_kerja.setujui_permohonan()`` / ``tolak_permohonan()``.

Persetujuan lewat tautan: GET menampilkan halaman konfirmasi (tombol
Setujui / formulir Tolak), POST yang memutuskan — sehingga prefetch
oleh pemindai email tidak pernah dapat menyetujui atau menolak
(Rencana §8, varian konfirmasi-lalu-POST).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from data_master.models import Apd, ItemChecklist, ItemChecklistPenutupan, Karyawan
from permohonan.alur_kerja import (
    _rapikan_email,
    ajukan_penutupan,
    ajukan_permohonan,
    setujui_penutupan,
    setujui_permohonan,
    tolak_penutupan,
    tolak_permohonan,
    urai_tautan_penutupan,
    urai_tautan_persetujuan,
    TokenTidakValid,
)
from permohonan.forms import FormulirPengajuan, FormulirPenutupan
from permohonan.models import LogAudit, PermohonanIzinKerja


def _base_url(request):
    return request.build_absolute_uri("/").rstrip("/")


def _konteks_formulir():
    """Data master untuk template formulir (dibaca saat dibuka)."""
    return {
        "daftar_checklist": ItemChecklist.objects.filter(
            aktif=True
        ).select_related("jenis_pekerjaan"),
        "daftar_apd": Apd.objects.filter(aktif=True).select_related(
            "jenis_pekerjaan"
        ),
    }


class AjukanView(View):
    """Formulir pengajuan publik (tanpa login)."""

    template_name = "permohonan/ajukan.html"

    def get(self, request):
        konteks = {"form": FormulirPengajuan()}
        konteks.update(_konteks_formulir())
        return render(request, self.template_name, konteks)

    def post(self, request):
        form = FormulirPengajuan(request.POST)
        if not form.is_valid():
            konteks = {"form": form}
            konteks.update(_konteks_formulir())
            return render(request, self.template_name, konteks)
        try:
            permohonan = ajukan_permohonan(
                form.cleaned_data, base_url=_base_url(request)
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            konteks = {"form": form}
            konteks.update(_konteks_formulir())
            return render(request, self.template_name, konteks)
        return redirect("pengajuan-selesai", nomor=permohonan.nomor_izin)


class PengajuanSelesaiView(View):
    """Halaman konfirmasi pengajuan: nomor, masa berlaku, penanda Direktur."""

    template_name = "permohonan/konfirmasi_pengajuan.html"

    def get(self, request, nomor):
        permohonan = get_object_or_404(
            PermohonanIzinKerja, nomor_izin=nomor
        )
        return render(request, self.template_name, {"izin": permohonan})


class DetailIzinView(View):
    """Tampilan detail permit publik (nomor izin + lini masa)."""

    template_name = "permohonan/detail.html"

    def get(self, request, nomor):
        permohonan = get_object_or_404(
            PermohonanIzinKerja.objects.select_related(
                "gedung", "area", "departemen", "perusahaan"
            ).prefetch_related(
                "daftar_pekerja",
                "daftar_pekerjaan",
                "daftar_apd",
                "daftar_checklist",
                "daftar_persetujuan",
                "daftar_log_audit",
                "daftar_penutupan__daftar_checklist",
                "daftar_penutupan__daftar_persetujuan",
            ),
            nomor_izin=nomor,
        )
        return render(request, self.template_name, {"izin": permohonan})


class AjukanPenutupanView(View):
    """Formulir Penutupan publik (tanpa login, Rencana §5.5).

    Hanya untuk permit APPROVED dan hanya sejak hari terakhir jadwal.
    """

    template_name = "permohonan/penutupan.html"

    def _muat_izin(self, nomor):
        return get_object_or_404(
            PermohonanIzinKerja.objects.select_related("gedung", "area"),
            nomor_izin=nomor,
        )

    def _item_penutupan(self):
        return ItemChecklistPenutupan.objects.filter(
            aktif=True
        ).order_by("urutan", "kode_item")

    def get(self, request, nomor):
        izin = self._muat_izin(nomor)
        return render(
            request,
            self.template_name,
            {
                "izin": izin,
                "form": FormulirPenutupan(permohonan=izin),
                "daftar_penutupan": self._item_penutupan(),
            },
        )

    def post(self, request, nomor):
        izin = self._muat_izin(nomor)
        form = FormulirPenutupan(request.POST, permohonan=izin)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "izin": izin,
                    "form": form,
                    "daftar_penutupan": self._item_penutupan(),
                },
            )
        try:
            ajukan_penutupan(
                izin, form.cleaned_data, base_url=_base_url(request)
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            return render(
                request,
                self.template_name,
                {
                    "izin": izin,
                    "form": form,
                    "daftar_penutupan": self._item_penutupan(),
                },
            )
        messages.success(
            request,
            f"Formulir Penutupan {izin.nomor_izin} diajukan dan menunggu "
            "persetujuan Pemberi Kerja.",
        )
        return redirect("detail-izin", nomor=izin.nomor_izin)


class PersetujuanPenutupanView(View):
    """Halaman persetujuan penutupan dari tautan email bertanda tangan.

    Pola yang sama dengan persetujuan pembuka: GET menampilkan halaman
    konfirmasi, POST yang memutuskan — prefetch email tidak pernah
    dapat menyetujui atau menolak.
    """

    template_name = "permohonan/persetujuan.html"
    template_tidak_valid = "permohonan/tidak_valid.html"

    def _muat(self, request):
        token = request.GET.get("token") or request.POST.get("token") or ""
        try:
            return urai_tautan_penutupan(token)
        except TokenTidakValid:
            return None

    def _karyawan_dari_email(self, email):
        return Karyawan.objects.filter(
            email=_rapikan_email(email), aktif=True
        ).first()

    def get(self, request):
        hasil = self._muat(request)
        if hasil is None:
            return render(request, self.template_tidak_valid, status=400)
        baris, email = hasil
        penutupan = baris.penutupan
        permohonan = penutupan.permohonan
        aksi = request.GET.get("aksi", "setuju")
        return render(
            request,
            self.template_name,
            {
                "izin": permohonan,
                "baris": baris,
                "email": email,
                "aksi": aksi,
                "token": request.GET.get("token", ""),
                "penutupan": penutupan,
            },
        )

    def post(self, request):
        hasil = self._muat(request)
        if hasil is None:
            return render(request, self.template_tidak_valid, status=400)
        baris, email = hasil
        penutupan = baris.penutupan
        permohonan = penutupan.permohonan
        karyawan = self._karyawan_dari_email(email)
        if karyawan is None:
            karyawan = baris.karyawan
        aksi = request.POST.get("aksi", "setuju")
        try:
            if aksi == "tolak":
                alasan = request.POST.get("alasan", "")
                tolak_penutupan(
                    penutupan,
                    baris.tingkat,
                    karyawan,
                    email,
                    alasan,
                    base_url=_base_url(request),
                )
                messages.success(
                    request,
                    f"Penutupan {permohonan.nomor_izin} ditolak dengan "
                    "alasan.",
                )
            else:
                setujui_penutupan(
                    penutupan,
                    baris.tingkat,
                    karyawan,
                    email,
                    base_url=_base_url(request),
                )
                messages.success(
                    request,
                    f"Penutupan {permohonan.nomor_izin} disetujui pada "
                    f"tingkat {baris.get_tingkat_display()}.",
                )
        except ValidationError as exc:
            LogAudit.objects.create(
                permohonan=permohonan,
                kejadian=LogAudit.Kejadian.DIAJUKAN,
                tingkat=baris.tingkat,
                pelaku=email,
                detail={
                    "percobaan_gagal_penutupan": str(exc),
                    "penutupan": penutupan.pk,
                },
            )
            return render(
                request,
                self.template_tidak_valid,
                {"pesan": str(exc)},
                status=400,
            )
        return redirect(
            reverse("detail-izin", kwargs={"nomor": permohonan.nomor_izin})
        )


class PersetujuanView(View):
    """Halaman persetujuan dari tautan email bertanda tangan."""

    template_name = "permohonan/persetujuan.html"
    template_tidak_valid = "permohonan/tidak_valid.html"

    def _muat(self, request):
        """Uraikan token; kembalikan (baris, email) atau render tidak valid."""
        token = request.GET.get("token") or request.POST.get("token") or ""
        try:
            return urai_tautan_persetujuan(token)
        except TokenTidakValid:
            return None

    def _karyawan_dari_email(self, email):
        return Karyawan.objects.filter(
            email=_rapikan_email(email), aktif=True
        ).first()

    def get(self, request):
        hasil = self._muat(request)
        if hasil is None:
            return render(request, self.template_tidak_valid, status=400)
        baris, email = hasil
        permohonan = baris.permohonan
        aksi = request.GET.get("aksi", "setuju")
        return render(
            request,
            self.template_name,
            {
                "izin": permohonan,
                "baris": baris,
                "email": email,
                "aksi": aksi,
                "token": request.GET.get("token", ""),
            },
        )

    def post(self, request):
        hasil = self._muat(request)
        if hasil is None:
            return render(request, self.template_tidak_valid, status=400)
        baris, email = hasil
        permohonan = baris.permohonan
        karyawan = self._karyawan_dari_email(email)
        # Pemberi Kerja / Area yang belum tercatat di master_karyawan
        # tetap dikenali lewat email; karyawan dari baris bila ada.
        if karyawan is None:
            karyawan = baris.karyawan
        aksi = request.POST.get("aksi", "setuju")
        try:
            if aksi == "tolak":
                alasan = request.POST.get("alasan", "")
                tolak_permohonan(
                    permohonan,
                    baris.tingkat,
                    karyawan,
                    email,
                    alasan,
                    base_url=_base_url(request),
                )
                messages.success(
                    request,
                    f"Permit {permohonan.nomor_izin} ditolak dengan alasan.",
                )
            else:
                setujui_permohonan(
                    permohonan,
                    baris.tingkat,
                    karyawan,
                    email,
                    base_url=_base_url(request),
                )
                messages.success(
                    request,
                    f"Permit {permohonan.nomor_izin} disetujui pada "
                    f"tingkat {baris.get_tingkat_display()}.",
                )
        except ValidationError as exc:
            # Klik kedua, tingkat salah, atau penyetuju tidak layak:
            # Konfirmasi Tidak Valid, tanpa mengubah keadaan.
            LogAudit.objects.create(
                permohonan=permohonan,
                kejadian=LogAudit.Kejadian.DIAJUKAN,
                tingkat=baris.tingkat,
                pelaku=email,
                detail={"percobaan_gagal": str(exc)},
            )
            return render(
                request,
                self.template_tidak_valid,
                {"pesan": str(exc)},
                status=400,
            )
        return redirect(
            reverse("detail-izin", kwargs={"nomor": permohonan.nomor_izin})
        )
