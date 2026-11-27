/* Small, plain JavaScript. Only external lib: flatpickr (date picker). */
document.addEventListener("DOMContentLoaded", () => {
  // date pickers
  document.querySelectorAll("input.datepick").forEach(el =>
    flatpickr(el, {dateFormat: "Y-m-d", altInput: true, altFormat: "d F Y", maxDate: "today", allowInput: false}));

  // password strength meter + rule checklist
  const pw = document.getElementById("password");
  if (pw) {
    const bar = document.querySelector(".strength > div");
    const rules = {len: v => v.length >= 10, lower: v => /[a-z]/.test(v), upper: v => /[A-Z]/.test(v),
                   digit: v => /\d/.test(v), special: v => /[^\w\s]/.test(v)};
    const upd = () => {
      let ok = 0;
      for (const [k, fn] of Object.entries(rules)) {
        const li = document.querySelector(`[data-rule="${k}"]`);
        const pass = fn(pw.value); if (li) li.classList.toggle("ok", pass); if (pass) ok++;
      }
      bar.style.width = (ok / 5 * 100) + "%";
      bar.style.background = ok < 3 ? "#b4390c" : ok < 5 ? "#d9a300" : "#2d8a3e";
    };
    pw.addEventListener("input", upd); upd();
    const use = document.getElementById("use-suggestion");
    if (use) use.addEventListener("click", () => {
      const s = document.getElementById("suggestion").textContent;
      pw.value = s; const p2 = document.getElementById("password2"); if (p2) p2.value = s;
      pw.type = "text"; upd();
    });
    const tog = document.getElementById("toggle-pw");
    if (tog) tog.addEventListener("click", () => { pw.type = pw.type === "password" ? "text" : "password"; });
  }

  // image preview before upload
  const img = document.getElementById("image");
  if (img) img.addEventListener("change", () => {
    const f = img.files[0], box = document.getElementById("preview");
    if (f && box) { box.src = URL.createObjectURL(f); box.classList.remove("d-none"); }
  });

  // live BMI
  const w = document.getElementById("weight_kg"), h = document.getElementById("height_cm"), out = document.getElementById("bmi");
  if (w && h && out) {
    const calc = () => { const a = parseFloat(w.value.replace(",", ".")), b = parseFloat(h.value.replace(",", "."));
      out.textContent = a > 0 && b > 0 ? (a / ((b / 100) ** 2)).toFixed(1) : "–"; };
    w.addEventListener("input", calc); h.addEventListener("input", calc); calc();
  }
  
  //-----------------------------------------------------------------------
  // inline validation for forms marked data-validate (the form keeps novalidate, so the
  // browser shows no pop-up; Bootstrap's was-validated class shows the message under the field)
  document.querySelectorAll("form[data-validate]").forEach(form => {
    form.addEventListener("submit", e => {
      if (!form.checkValidity()) {
        e.preventDefault();
        form.classList.add("was-validated");
        const first = form.querySelector(":invalid");
        if (first) first.focus();
      }
    });
    // a field the server marked invalid loses its red border as soon as the user edits it
    form.querySelectorAll(".is-invalid").forEach(el =>
      el.addEventListener("input", () => el.classList.remove("is-invalid")));
  });

  // confirm deletes
  document.querySelectorAll("form[data-confirm]").forEach(f =>
    f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
});
