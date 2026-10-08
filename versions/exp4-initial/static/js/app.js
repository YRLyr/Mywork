(() => {
  const proxyForms = document.querySelectorAll("[data-proxy-form]");

  proxyForms.forEach((form) => {
    const toggle = form.querySelector("[data-proxy-toggle]");
    const fields = form.querySelector("[data-proxy-fields]");
    if (!toggle || !fields) return;

    const sync = () => {
      const enabled = toggle.checked;
      fields.classList.toggle("is-hidden", !enabled);
      fields.querySelectorAll("input, select, textarea").forEach((input) => {
        input.disabled = !enabled;
      });
    };

    toggle.addEventListener("change", sync);
    sync();
  });
})();
