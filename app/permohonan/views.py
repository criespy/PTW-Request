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
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View

from data_master.models import (
    Apd,
    ItemChecklist,
    ItemChecklistPenutupan,
    JenisPekerjaan,
    Karyawan,
    Perusahaan,
)
from permohonan.alur_kerja import (
    _rapikan_email,
    ajukan_penutupan,
    ajukan_permohonan,
    apd_lainnya,
    setujui_penutupan,
    setujui_permohonan,
    tolak_penutupan,
    tolak_permohonan,
    urai_tautan_penutupan,
    urai_tautan_persetujuan,
    TokenTidakValid,
)
from permohonan.forms import FormulirPengajuan, FormulirPenutupan
from permohonan.models import LogAudit, Pengguna, PermohonanIzinKerja


def _karyawan_pengguna_login(request):
    """Karyawan pengguna yang sedang login, atau None.

    Dibaca dari baris ``pengguna`` yang tertaut ke ``auth.User``
    (username yang sama); hanya Karyawan aktif dari akun aktif yang
    dipakai — pemohon Internal dikunci ke Karyawan ini.
    """
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return None
    profil = (
        Pengguna.objects.filter(username=user.get_username())
        .select_related("karyawan", "karyawan__departemen")
        .first()
    )
    if (
        profil is None
        or not profil.aktif
        or profil.karyawan_id is None
        or not profil.karyawan.aktif
    ):
        return None
    return profil.karyawan


def _konteks_pengajuan(request, form=None):
    """Konteks tambahan formulir pengajuan: pemohon yang terkunci."""
    karyawan = _karyawan_pengguna_login(request)
    return {
        "pengguna_login": request.user.is_authenticated,
        "pemohon_terkunci": karyawan,
    }


def _base_url(request):
    return request.build_absolute_uri("/").rstrip("/")


def _kelompok_checklist_utama():
    """Checklist dikelompokkan per kategori dalam urutan master.

    Dipakai saat formulir pertama dibuka (belum ada kategori yang
    dicentang); setelah dicentang, urutan kelompok mengikuti urutan
    centang lewat ``FormulirPengajuan.kelompok_checklist()`` dan JS.
    """
    kelompok = []
    umum = list(
        ItemChecklist.objects.filter(
            aktif=True, jenis_pekerjaan__isnull=True
        ).order_by("urutan", "kode_item")
    )
    if umum:
        kelompok.append((None, umum))
    for jenis in JenisPekerjaan.objects.filter(aktif=True).order_by(
        "urutan", "nama_jenis"
    ):
        item = list(
            ItemChecklist.objects.filter(
                aktif=True, jenis_pekerjaan=jenis
            ).order_by("urutan", "kode_item")
        )
        if item:
            kelompok.append((jenis, item))
    return kelompok


def _konteks_formulir(form=None):
    """Data master untuk template formulir (dibaca saat dibuka)."""
    lainnya = apd_lainnya()
    kelompok = (
        form.kelompok_checklist()
        if form is not None and form.is_bound
        else _kelompok_checklist_utama()
    )
    return {
        "daftar_checklist": ItemChecklist.objects.filter(
            aktif=True
        ).select_related("jenis_pekerjaan"),
        "kelompok_checklist": kelompok,
        "daftar_apd": Apd.objects.filter(aktif=True).select_related(
            "jenis_pekerjaan"
        ),
        "daftar_perusahaan": Perusahaan.objects.filter(
            aktif=True
        ).order_by("nama_perusahaan"),
        "apd_lainnya_id": lainnya.pk if lainnya is not None else "",
    }


class CariKaryawanView(View):
    """Pencarian Pemberi Kerja untuk formulir pengajuan (tanpa login).

    Tidak menampilkan nama apa pun sebelum minimal 3 huruf diketik —
    pencarian sisi server, nama cocok sebagian (tanpa memperhatikan
    huruf besar/kecil), hanya Karyawan aktif, maksimal 10 hasil.
    """

    def get(self, request):
        cari = (request.GET.get("q") or "").strip()
        if len(cari) < 3:
            return JsonResponse({"hasil": []})
        hasil = (
            Karyawan.objects.filter(
                aktif=True, nama_karyawan__icontains=cari
            )
            .order_by("nama_karyawan")[:10]
            .values("pk", "nama_karyawan", "email")
        )
        return JsonResponse(
            {
                "hasil": [
                    {
                        "id": baris["pk"],
                        "nama": baris["nama_karyawan"],
                        "email": baris["email"],
                    }
                    for baris in hasil
                ]
            }
        )


class AjukanView(View):
    """Formulir pengajuan: Eksternal tanpa login, Internal terkunci
    ke Karyawan pengguna login (Rencana §5.1)."""

    template_name = "permohonan/ajukan.html"

    def get(self, request):
        form = FormulirPengajuan(
            pengguna_karyawan=_karyawan_pengguna_login(request)
        )
        konteks = {"form": form}
        konteks.update(_konteks_formulir(form))
        konteks.update(_konteks_pengajuan(request, form))
        return render(request, self.template_name, konteks)

    def post(self, request):
        form = FormulirPengajuan(
            request.POST,
            pengguna_karyawan=_karyawan_pengguna_login(request),
        )
        if not form.is_valid():
            konteks = {"form": form}
            konteks.update(_konteks_formulir(form))
            konteks.update(_konteks_pengajuan(request, form))
            return render(request, self.template_name, konteks)
        try:
            permohonan = ajukan_permohonan(
                form.cleaned_data, base_url=_base_url(request)
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            konteks = {"form": form}
            konteks.update(_konteks_formulir(form))
            konteks.update(_konteks_pengajuan(request, form))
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
        return render(
            request,
            self.template_name,
            {"izin": permohonan, "tautan_kembali": _tautan_kembali(request)},
        )


def _tautan_kembali(request):
    """Tautan tombol Kembali di halaman detail permit.

    Kembali ke halaman sebelumnya (mis. halaman persetujuan tempat
    penyetuju mengeklik tautan) bila perujuknya masih di situs yang
    sama; kalau tidak ada, kembali ke Konsol.
    """
    from urllib.parse import urlparse

    perujuk = request.META.get("HTTP_REFERER", "")
    if perujuk and urlparse(perujuk).netloc in ("", request.get_host()):
        return perujuk
    return reverse("beranda")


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

    def _item_penutupan(self, data_terkirim=None):
        """Item checklist penutupan, dengan jawaban terkirim bila ada.

        Jawaban/keterangan dari POST yang gagal divalidasi ditempelkan
        ke item agar template dapat menampilkannya lagi — pengiriman
        yang ditolak tidak boleh menghapus isian pemohon.
        """
        daftar = list(
            ItemChecklistPenutupan.objects.filter(aktif=True).order_by(
                "urutan", "kode_item"
            )
        )
        for item in daftar:
            item.jawaban_tersimpan = ""
            item.keterangan_tersimpan = ""
            if data_terkirim is not None:
                item.jawaban_tersimpan = (
                    data_terkirim.get(f"penutupan_{item.pk}") or ""
                ).strip()
                item.keterangan_tersimpan = (
                    data_terkirim.get(f"keterangan_tutup_{item.pk}") or ""
                ).strip()
        return daftar

    def _konteks(self, izin, form, data_terkirim=None):
        hari_ini = timezone.localdate()
        terlalu_awal = (
            izin.status == "APPROVED"
            and izin.penutupan_aktif is None
            and hari_ini < izin.tanggal_selesai
        )
        return {
            "izin": izin,
            "form": form,
            "daftar_penutupan": self._item_penutupan(data_terkirim),
            "hari_ini": hari_ini,
            "terlalu_awal": terlalu_awal,
            "tidak_bisa_diajukan": (
                izin.status != "APPROVED"
                or izin.penutupan_aktif is not None
                or terlalu_awal
            ),
        }

    def get(self, request, nomor):
        izin = self._muat_izin(nomor)
        return render(
            request,
            self.template_name,
            self._konteks(izin, FormulirPenutupan(permohonan=izin)),
        )

    def post(self, request, nomor):
        izin = self._muat_izin(nomor)
        form = FormulirPenutupan(request.POST, permohonan=izin)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                self._konteks(izin, form, request.POST),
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
                self._konteks(izin, form, request.POST),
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
