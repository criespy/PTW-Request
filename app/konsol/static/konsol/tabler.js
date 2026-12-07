/* Penyesuai form Django ke kelas Tabler/Bootstrap.
   Form Django merender input polos (tanpa kelas); skrip ini memberi
   kelas form-control / form-select / form-check-input agar tampil
   seperti komponen Tabler, tanpa mengubah markup server. */
(function () {
  function rapikan(form) {
    form.querySelectorAll("input, select, textarea").forEach(function (el) {
      var tipe = (el.getAttribute("type") || "").toLowerCase();
      if (tipe === "checkbox" || tipe === "radio") {
        el.classList.add("form-check-input");
      } else if (tipe === "hidden" || tipe === "submit" || tipe === "button") {
        /* dibiarkan */
      } else if (el.tagName === "SELECT") {
        el.classList.add("form-select");
      } else {
        el.classList.add("form-control");
      }
    });
    // Label radio/checkbox Django: jadikan form-check agar sejajar.
    form.querySelectorAll("label").forEach(function (label) {
      if (label.querySelector("input[type='checkbox'], input[type='radio']")) {
        label.classList.add("form-check", "form-check-inline");
      }
    });
  }
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form").forEach(rapikan);
    // Tabel polos di konten utama: jadikan tabel Tabler.
    document.querySelectorAll("main table, .page-body table").forEach(function (t) {
      t.classList.add("table", "table-vcenter");
    });
  });

  // Sakelar tema gelap/terang di footer sidebar Konsol (#tombol-tema, di
  // kiri nama pengguna). Klik mengganti tema seketika, menyimpannya di
  // localStorage peramban (dibaca tabler-theme.min.js sebelum render,
  // jadi tidak ada kilat tema salah) DAN ke server lewat /konsol/tema/
  // bila login — server menang saat login berikutnya.
  var tombolTema = document.getElementById("tombol-tema");
  if (tombolTema) {
    tombolTema.addEventListener("click", function () {
      var gelap =
        document.documentElement.getAttribute("data-bs-theme") === "dark";
      var temaPeramban = gelap ? "light" : "dark"; // nilai Tabler
      var temaServer = gelap ? "terang" : "gelap"; // nilai Django
      document.documentElement.setAttribute("data-bs-theme", temaPeramban);
      try {
        localStorage.setItem("tabler-theme", temaPeramban);
      } catch (e) {}
      var urlTema = tombolTema.getAttribute("data-url-tema");
      if (!urlTema) {
        return;
      }
      var csrf = "";
      var cocok = document.cookie.match(/(?:^|; )csrftoken=([^;]*)/);
      if (cocok) {
        csrf = decodeURIComponent(cocok[1]);
      } else {
        var masukan = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (masukan) {
          csrf = masukan.value;
        }
      }
      fetch(urlTema, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrf,
        },
        body: JSON.stringify({ tema: temaServer }),
      }).catch(function () {
        /* Tema peramban sudah tersimpan; server menyusul lain kali. */
      });
    });
  }
})();
