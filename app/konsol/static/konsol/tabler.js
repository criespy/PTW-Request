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
})();
