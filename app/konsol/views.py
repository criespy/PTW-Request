"""
View Konsol Admin kustom — Sistem Manajemen Permit, ExpertPath Indonesia.

Bukan Django Admin bawaan. Semua pembatasan hak ditegakkan di sini
(sisi server), bukan hanya dengan menyembunyikan menu.
"""

from django.contrib import messages
from django.contrib.auth import logout as keluar_sesi
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import ListView, TemplateView, UpdateView
from django.views.generic.edit import CreateView

from permohonan.pengaturan_email import (
    JEDA_UJI_DETIK,
    KUNCI_SANDI,
    baca_pengaturan_email,
    kirim_email_uji,
    simpan_pengaturan_email,
)

from data_master.models import (
    Area,
    Gedung,
    ItemChecklistPenutupan,
    Karyawan,
    PenyetujuArea,
)
from permohonan.alur_kerja import (
    _tingkat_dari_status,
    _tingkat_penutupan_dari_status,
    kirim_ulang_email_tahap,
    kirim_ulang_email_tahap_penutupan,
    penerima_tingkat,
)
from permohonan.models import (
    LogAudit,
    PengaturanSistem,
    Pengguna,
    PermohonanIzinKerja,
    PermohonanPenutupan,
    STATUS_TERBUKA,
    STATUS_TERTUTUP,
    StatusPermohonan,
)
from permohonan.pdf import render_pdf_izin
from permohonan.tampilan import (
    EKSTENSI_LOGO,
    baca_logo_perusahaan,
    baca_nama_perusahaan,
    baca_warna_primer,
    baca_warna_sekunder,
    hapus_logo_perusahaan,
    simpan_logo_perusahaan,
    simpan_tampilan,
)
from .forms import (
    DAFTAR_MASTER,
    FORMULIR_MASTER,
    FormulirEmail,
    FormulirLogo,
    FormulirPengaturan,
    FormulirPenggunaBaru,
    FormulirTampilan,
    FormulirTautkanPengguna,
    buat_formulir_master,
)
from .izin import (
    boleh_kelola_master,
    boleh_kelola_pengguna,
    boleh_masuk_konsol,
    label_peran,
    profil_pengguna,
    tema_pengguna,
)


# ------------------------------------------------------------------ mixin
class KonsolMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Syarat masuk Konsol Admin: login + akun Pengguna / superuser."""

    def test_func(self):
        return boleh_masuk_konsol(self.request.user)

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks["peran"] = label_peran(self.request.user)
        konteks["tema_pengguna"] = tema_pengguna(
            self.request.user, self.request.session
        )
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


class LogoPerusahaan(View):
    """Layani berkas logo perusahaan (publik, tanpa login).

    Halaman masuk membutuhkannya sebelum login. Hanya berkas yang
    tersimpan lewat Pengaturan Tampilan yang dilayani — jalurnya
    divalidasi di ``baca_logo_perusahaan`` (``logo/logo.<ext>`` dan
    berkas ada), jadi tidak ada path traversal. Bukan WhiteNoise:
    WhiteNoise hanya melayani staticfiles, bukan unggahan.
    """

    def get(self, request):
        jalur = baca_logo_perusahaan()
        if not jalur:
            raise Http404("Belum ada logo.")
        ekstensi = jalur.rsplit(".", 1)[-1].lower()
        tanggapan = FileResponse(
            default_storage.open(jalur, "rb"),
            content_type=EKSTENSI_LOGO[ekstensi],
        )
        tanggapan["Cache-Control"] = "public, max-age=86400"
        return tanggapan


def keluar(request):
    """Keluar (POST) — GET menampilkan konfirmasi."""
    if request.method == "POST":
        keluar_sesi(request)
        return redirect("masuk")
    return render(request, "konsol/keluar.html", {"peran": label_peran(request.user)})


# ------------------------------------------------------------------ tema
class SimpanTema(KonsolMixin, View):
    """Simpan preferensi tema gelap/terang pengguna (server).

    Dipanggil tombol tema di footer sidebar Konsol. GET mengembalikan tema
    tersimpan saat ini; POST JSON {"tema": "terang"|"gelap"} menyimpannya
    ke baris Pengguna (atau sesi server bila akun belum punya baris
    Pengguna). Server adalah sumber kebenaran: saat login, tema server
    yang ditulis ke localStorage peramban.
    """

    def get(self, request):
        return JsonResponse(
            {"tema": tema_pengguna(request.user, request.session)}
        )

    def post(self, request):
        import json

        try:
            muatan = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"galat": "Badan JSON tidak valid."}, status=400)
        tema = muatan.get("tema")
        if tema not in (Pengguna.Tema.TERANG, Pengguna.Tema.GELAP):
            return JsonResponse(
                {"galat": "Tema harus 'terang' atau 'gelap'."}, status=400
            )
        profil = profil_pengguna(request.user)
        if profil is not None:
            profil.tema = tema
            profil.save(update_fields=["tema", "diubah_pada"])
        else:
            request.session["tema"] = tema
        return JsonResponse({"tema": tema})


# ------------------------------------------------------------------ beranda
class BerandaView(KonsolMixin, TemplateView):
    """Dasbor Administrator (HSE) — data LIVE dari permohonan_izin_kerja.

    Kartu ringkasan dihitung langsung setiap kali halaman dibuka
    (Rencana §5.3): terbuka + tertutup = diterbitkan. Saringan hanya
    memengaruhi daftar di bawah, bukan kartu ringkasan.
    """

    template_name = "konsol/beranda.html"
    paginate_by = 25

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        semua = PermohonanIzinKerja.objects.all()
        total = semua.count()
        terbuka = semua.filter(status__in=STATUS_TERBUKA).count()
        tertutup = semua.filter(status__in=STATUS_TERTUTUP).count()
        daftar = self._saring(semua)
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
                "daftar_izin": daftar,
                "jumlah_saring": daftar.count(),
                "daftar_status": StatusPermohonan.choices,
                "daftar_gedung": Gedung.objects.filter(
                    aktif=True
                ).order_by("nama_gedung"),
                "saring": self._nilai_saring(),
            }
        )
        return konteks

    def _nilai_saring(self):
        """Nilai saringan saat ini (untuk mengisi ulang formulir)."""
        get = self.request.GET
        return {
            "status": get.get("status", ""),
            "kategori": get.get("kategori", ""),
            "gedung": get.get("gedung", ""),
            "dari": get.get("dari", ""),
            "sampai": get.get("sampai", ""),
            "direktur": get.get("direktur", ""),
            "terlambat": get.get("terlambat", ""),
            "q": get.get("q", ""),
        }

    def _saring(self, queryset):
        """Saring daftar permit: status, kategori, gedung, tanggal,
        hanya Direktur, hanya terlambat ditutup, pencarian teks."""
        from django.db.models import Q
        from django.utils import timezone

        get = self.request.GET
        qs = queryset.select_related("gedung", "area").prefetch_related(
            "daftar_penutupan"
        ).order_by(
            "-diajukan_pada"
        )
        if get.get("status"):
            qs = qs.filter(status=get["status"])
        if get.get("kategori"):
            qs = qs.filter(kategori_pemohon=get["kategori"])
        if get.get("gedung"):
            qs = qs.filter(gedung_id=get["gedung"])
        if get.get("dari"):
            qs = qs.filter(diajukan_pada__date__gte=get["dari"])
        if get.get("sampai"):
            qs = qs.filter(diajukan_pada__date__lte=get["sampai"])
        if get.get("direktur") == "1":
            qs = qs.filter(memerlukan_direktur=True)
        if get.get("terlambat") == "1":
            qs = qs.filter(
                status=StatusPermohonan.DISETUJUI,
                tanggal_selesai__lt=timezone.localdate(),
            )
        if get.get("q"):
            cari = get["q"].strip()
            qs = qs.filter(
                Q(nomor_izin__icontains=cari)
                | Q(nama_pemohon__icontains=cari)
                | Q(nama_perusahaan_snapshot__icontains=cari)
            )
        return qs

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
        if self.kwargs["master"] == "karyawan":
            # Arah sebaliknya: karyawan mana yang sudah punya akun login.
            # Ditambah sebagai kolom baca-saja — bukan alur ubah baru.
            akun = {
                p.karyawan_id: p for p in Pengguna.objects.all()
            }
            konteks["kolom"] = list(self.kolom) + [("akun", "Akun")]
            konteks["baris_tabel"] = [
                (
                    baris,
                    list(nilai)
                    + [
                        (
                            f"{p.username} ({p.get_peran_display()})"
                            if (p := akun.get(baris.pk)) is not None
                            else "—"
                        )
                    ],
                )
                for baris, nilai in baris_tabel
            ]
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


class TambahPengguna(SuperuserMixin, TemplateView):
    """Tambah akun Pengguna — superuser saja (403 untuk HSE).

    Dua formulir di satu halaman, dibedakan ``aksi`` pada POST:

    - ``baru``: buat auth.User + baris Pengguna sekaligus (atomik).
      Peran ADMIN di Pengguna BUKAN superuser Django — akun baru tidak
      bisa kelola pengguna & Pengaturan Sistem; itu tetap hanya
      superuser Django (dari ``createsuperuser`` atau akun superuser
      yang ditautkan lewat formulir kedua).
    - ``tautkan``: tautkan auth.User yang sudah ada (mis. superuser
      dari ``createsuperuser`` yang tidak tampil di daftar Pengguna)
      ke Karyawan — hanya baris Pengguna yang dibuat, auth.User dan
      kata sandinya tidak disentuh.
    """

    template_name = "konsol/pengguna_tambah.html"

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks["form_baru"] = kwargs.get("form_baru") or FormulirPenggunaBaru()
        konteks["form_tautkan"] = (
            kwargs.get("form_tautkan") or FormulirTautkanPengguna()
        )
        return konteks

    def post(self, request, *args, **kwargs):
        from django.db import IntegrityError

        aksi = request.POST.get("aksi", "")
        if aksi == "tautkan":
            form = FormulirTautkanPengguna(request.POST)
            if not form.is_valid():
                return self.render_to_response(
                    self.get_context_data(form_tautkan=form)
                )
            try:
                pengguna = form.simpan()
            except IntegrityError:
                form.add_error(
                    None,
                    "Akun atau karyawan itu baru saja dipakai — muat "
                    "ulang halaman dan coba lagi.",
                )
                return self.render_to_response(
                    self.get_context_data(form_tautkan=form)
                )
            messages.success(
                request,
                f"Akun {pengguna.username} ditautkan ke "
                f"{pengguna.karyawan.nama_karyawan}.",
            )
            return redirect("pengguna")
        form = FormulirPenggunaBaru(request.POST)
        if not form.is_valid():
            return self.render_to_response(
                self.get_context_data(form_baru=form)
            )
        try:
            pengguna = form.simpan()
        except IntegrityError:
            form.add_error(
                None,
                "Username atau karyawan itu baru saja dipakai — muat "
                "ulang halaman dan coba lagi.",
            )
            return self.render_to_response(
                self.get_context_data(form_baru=form)
            )
        messages.success(
            request,
            f"Akun {pengguna.username} dibuat untuk "
            f"{pengguna.karyawan.nama_karyawan}.",
        )
        return redirect("pengguna")


# ------------------------------------------------------------------ pengaturan
class DaftarPengaturan(SuperuserMixin, ListView):
    template_name = "konsol/pengaturan.html"
    model = PengaturanSistem
    paginate_by = 50

    def get_queryset(self):
        # Kata sandi SMTP tidak tampil di daftar umum — hanya dikelola
        # lewat Pengaturan Email (nilainya terenkripsi, tidak untuk dibaca).
        return PengaturanSistem.objects.exclude(
            kunci=KUNCI_SANDI
        ).order_by("kunci")


class UbahPengaturan(SuperuserMixin, UpdateView):
    template_name = "konsol/formulir.html"
    model = PengaturanSistem
    form_class = FormulirPengaturan

    def dispatch(self, request, *args, **kwargs):
        # Kata sandi SMTP tidak bisa diubah dari formulir umum.
        if kwargs.get("pk") == KUNCI_SANDI:
            return redirect("pengaturan-email")
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        return reverse("pengaturan")

    def form_valid(self, form):
        form.instance.diubah_oleh = self.request.user.get_username()
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks.update({"judul": f"Ubah Pengaturan: {self.object.kunci}"})
        return konteks


class PengaturanEmail(SuperuserMixin, TemplateView):
    """Pengaturan server email SMTP — superuser saja.

    Satu halaman untuk semua parameter SMTP + uji kirim. Kata sandi
    tidak pernah dirender kembali ke halaman (field selalu kosong;
    kosong saat simpan = pertahankan yang tersimpan).
    """

    template_name = "konsol/pengaturan_email.html"

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        cfg = baca_pengaturan_email()
        konteks.update(
            {
                "form": kwargs.get("form") or self._form_awal(cfg),
                "sandi_terisi": cfg["sandi_terisi"],
                "smtp_aktif": cfg["aktif"] and bool(cfg["host"]),
                "host_saat_ini": cfg["host"],
            }
        )
        return konteks

    @staticmethod
    def _form_awal(cfg):
        awal = {k: v for k, v in cfg.items() if k not in ("sandi",)}
        awal["sandi"] = ""
        return FormulirEmail(initial=awal)

    def post(self, request, *args, **kwargs):
        form = FormulirEmail(request.POST)
        if not form.is_valid():
            return self.render_to_response(
                self.get_context_data(form=form)
            )
        simpan_pengaturan_email(
            form.cleaned_data, diubah_oleh=request.user.get_username()
        )
        messages.success(request, "Pengaturan email disimpan.")
        return redirect("pengaturan-email")


class PengaturanTampilan(SuperuserMixin, TemplateView):
    """Warna tema + nama perusahaan + logo — superuser saja (403 untuk HSE).

    Satu halaman untuk kunci tampilan (warna_primer, warna_sekunder,
    nama_perusahaan, logo_perusahaan). Disimpan ke pengaturan_sistem
    dan langsung dipakai semua halaman/email/PDF berikutnya — tanpa
    redeploy atau restart. Validasi hex/nama ada di FormulirTampilan;
    validasi logo ada di FormulirLogo.

    POST dibedakan lewat ``aksi``: kosong = simpan warna/nama,
    ``unggah-logo`` = unggah berkas logo, ``hapus-logo`` = hapus logo
    (kembali ke tanda "EP").
    """

    template_name = "konsol/pengaturan_tampilan.html"

    def get_context_data(self, **kwargs):
        konteks = super().get_context_data(**kwargs)
        konteks["form"] = kwargs.get("form") or FormulirTampilan(
            initial={
                "warna_primer": baca_warna_primer(),
                "warna_sekunder": baca_warna_sekunder(),
                "nama_perusahaan": baca_nama_perusahaan(),
            }
        )
        konteks["form_logo"] = kwargs.get("form_logo") or FormulirLogo()
        konteks["logo_ada"] = bool(baca_logo_perusahaan())
        return konteks

    def post(self, request, *args, **kwargs):
        aksi = request.POST.get("aksi", "")
        if aksi == "hapus-logo":
            hapus_logo_perusahaan()
            messages.success(request, "Logo dihapus; merek kembali ke EP.")
            return redirect("pengaturan-tampilan")
        if aksi == "unggah-logo":
            form_logo = FormulirLogo(request.POST, request.FILES)
            if not form_logo.is_valid():
                return self.render_to_response(
                    self.get_context_data(form_logo=form_logo)
                )
            simpan_logo_perusahaan(
                form_logo.cleaned_data["logo"],
                diubah_oleh=request.user.get_username(),
            )
            messages.success(request, "Logo perusahaan disimpan.")
            return redirect("pengaturan-tampilan")
        form = FormulirTampilan(request.POST)
        if not form.is_valid():
            return self.render_to_response(
                self.get_context_data(form=form)
            )
        simpan_tampilan(
            form.cleaned_data["warna_primer"],
            form.cleaned_data["warna_sekunder"],
            form.cleaned_data["nama_perusahaan"],
            diubah_oleh=request.user.get_username(),
        )
        messages.success(request, "Pengaturan tampilan disimpan.")
        return redirect("pengaturan-tampilan")


class UjiEmail(SuperuserMixin, View):
    """Kirim satu email uji ke alamat yang dimasukkan admin (POST saja).

    Sekali klik = sekali kirim, tanpa pengulangan. Dibatasi satu uji
    per 30 detik per sesi. Pesan error SMTP dibersihkan dari kata sandi
    sebelum ditampilkan.
    """

    def post(self, request, *args, **kwargs):
        penerima = (request.POST.get("penerima") or "").strip().lower()
        if "@" not in penerima or "." not in penerima.rsplit("@", 1)[-1]:
            messages.error(request, "Masukkan alamat email penerima yang valid.")
            return redirect("pengaturan-email")
        sekarang = timezone.now()
        terakhir = request.session.get("uji_email_terakhir")
        if terakhir:
            from django.utils.dateparse import parse_datetime

            waktu_terakhir = parse_datetime(terakhir)
            if waktu_terakhir and (sekarang - waktu_terakhir).total_seconds() < JEDA_UJI_DETIK:
                messages.error(
                    request,
                    "Tunggu sebentar sebelum menguji lagi "
                    f"(sekali per {JEDA_UJI_DETIK} detik).",
                )
                return redirect("pengaturan-email")
        request.session["uji_email_terakhir"] = sekarang.isoformat()
        berhasil, pesan = kirim_email_uji(penerima)
        if berhasil:
            messages.success(request, pesan)
        else:
            messages.error(request, pesan)
        return redirect("pengaturan-email")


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
                "daftar_penutupan__daftar_checklist",
                "daftar_penutupan__daftar_persetujuan",
            ),
            pk=kwargs["pk"],
        )
        konteks["izin"] = izin
        konteks["penutupan_aktif"] = izin.penutupan_aktif
        return konteks


class UnduhPdfIzin(KonsolMixin, View):
    """Unduh PDF permit — login wajib, hak sama dengan detail."""

    def get(self, request, pk):
        from django.http import HttpResponse

        izin = get_object_or_404(PermohonanIzinKerja, pk=pk)
        try:
            pdf = render_pdf_izin(izin)
        except RuntimeError as exc:
            return HttpResponse(str(exc), status=503)
        nama_berkas = (
            izin.nomor_izin.replace("/", "-") + ".pdf"
        )
        tanggapan = HttpResponse(pdf, content_type="application/pdf")
        tanggapan["Content-Disposition"] = (
            f'attachment; filename="{nama_berkas}"'
        )
        return tanggapan


class KirimUlangEmailPenutupan(KonsolMixin, View):
    """Kirim ulang email tahap penutupan yang sedang menunggu (POST)."""

    def post(self, request, pk):
        penutupan = get_object_or_404(PermohonanPenutupan, pk=pk)
        base_url = request.build_absolute_uri("/").rstrip("/")
        terkirim = kirim_ulang_email_tahap_penutupan(penutupan, base_url)
        if terkirim:
            messages.success(
                request,
                f"Email penutupan dikirim ulang ke "
                f"{', '.join(terkirim)}.",
            )
        else:
            tingkat = _tingkat_penutupan_dari_status(
                penutupan.status_penutupan
            )
            if not penerima_tingkat(penutupan.permohonan, tingkat):
                messages.error(
                    request,
                    "Tidak ada penyetuju untuk tingkat ini — tetapkan "
                    "penyetuju di data master, lalu klik Kirim Ulang lagi.",
                )
            else:
                messages.error(
                    request,
                    "Tidak ada email penutupan yang terkirim — periksa "
                    "Pengaturan Email / SMTP.",
                )
        return redirect(
            "detail-izin", pk=penutupan.permohonan_id
        )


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
            tingkat = _tingkat_dari_status(izin.status)
            if not penerima_tingkat(izin, tingkat):
                messages.error(
                    request,
                    "Tidak ada penyetuju untuk tingkat ini — tetapkan "
                    "penyetuju di data master, lalu klik Kirim Ulang lagi.",
                )
            else:
                messages.error(
                    request,
                    "Tidak ada email yang terkirim — periksa Pengaturan "
                    "Email / SMTP.",
                )
        return redirect("detail-izin", pk=pk)
