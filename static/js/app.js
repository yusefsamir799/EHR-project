/* Small, plain JavaScript. Only external lib: flatpickr (date picker). */
document.addEventListener("DOMContentLoaded", () => {
  // date pickers
  document.querySelectorAll("input.datepick").forEach(el => {
    const fp = flatpickr(el, {dateFormat: "Y-m-d", altInput: true, altFormat: "d F Y", maxDate: "today", allowInput: false});
    // point the label at the visible date field, not the hidden original
    const label = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
    if (label && fp.altInput) { fp.altInput.id = el.id + "_display"; label.setAttribute("for", fp.altInput.id); }
  });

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
  });

  // Error messages from the server (form field errors, see templates/_macros.html):
  // 1) jump to the first field with an error, so it is visible even on a long form
  const firstBad = document.querySelector(".is-invalid:not([type=hidden])");
  if (firstBad) { firstBad.focus({preventScroll: true}); firstBad.scrollIntoView({block: "center"}); }

  // 2) as soon as the user edits that field, its red border and message disappear
  const clearError = e => {
    const el = e.target;
    if (!el.classList || !el.classList.contains("is-invalid")) return;
    // radio buttons: clear the whole group
    (el.name && el.type === "radio" ? document.getElementsByName(el.name) : [el]).forEach(x => x.classList.remove("is-invalid"));
    if (el._flatpickr && el._flatpickr.altInput) el._flatpickr.altInput.classList.remove("is-invalid");   // date picker shows a copy of the field
    const box = el.closest("fieldset, .input-group, .mb-3, .mb-2, [class*='col-']") || el.parentElement;
    box.querySelectorAll(".invalid-feedback.d-block").forEach(m => m.classList.remove("d-block"));
    const fs = el.closest("fieldset"); if (fs) fs.classList.remove("border", "border-danger", "rounded");
  };
  document.addEventListener("input", clearError);
  document.addEventListener("change", clearError);

  // confirm deletes
  document.querySelectorAll("form[data-confirm]").forEach(f =>
    f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
});
