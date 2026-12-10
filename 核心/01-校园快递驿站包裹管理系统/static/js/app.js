(() => {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function setupNavigation() {
    const openButton = document.querySelector("[data-nav-open]");
    const closeButton = document.querySelector("[data-nav-close]");
    const close = () => document.body.classList.remove("nav-open");
    openButton?.addEventListener("click", () => document.body.classList.add("nav-open"));
    closeButton?.addEventListener("click", close);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
  }

  function setupProxyForms() {
    document.querySelectorAll("[data-proxy-form]").forEach((form) => {
      const toggle = form.querySelector("[data-proxy-toggle]");
      const fields = form.querySelector("[data-proxy-fields]");
      if (!toggle || !fields) return;

      const sync = () => {
        const enabled = toggle.checked;
        fields.classList.toggle("is-hidden", !enabled);
        fields.querySelectorAll("input, select, textarea").forEach((input) => {
          input.disabled = !enabled;
          if (["proxy_name", "proxy_phone", "proxy_id_card_no"].includes(input.name)) {
            input.required = enabled;
          }
        });
      };

      toggle.addEventListener("change", sync);
      form.addEventListener("reset", () => requestAnimationFrame(sync));
      sync();
    });
  }

  function setupMessageDismissal() {
    document.querySelectorAll("[data-dismiss-message]").forEach((button) => {
      button.addEventListener("click", () => {
        const message = button.closest(".message");
        if (!message) return;
        message.style.opacity = "0";
        message.style.transform = "translateY(-4px)";
        window.setTimeout(() => message.remove(), reducedMotion ? 0 : 180);
      });
    });
  }

  function setupTableFilters() {
    document.querySelectorAll("[data-table-search]").forEach((input) => {
      const table = document.getElementById(input.dataset.tableTarget);
      const tbody = table?.querySelector("tbody");
      if (!tbody) return;

      const rows = Array.from(tbody.querySelectorAll("tr")).filter((row) => !row.querySelector("td[colspan]"));
      const columnCount = table.querySelectorAll("thead th").length || 1;
      const noResult = document.createElement("tr");
      noResult.className = "table-filter-empty is-filtered-out";
      noResult.innerHTML = `<td colspan="${columnCount}"><div class="table-empty">没有符合条件的记录</div></td>`;
      tbody.append(noResult);

      input.addEventListener("input", () => {
        const keyword = input.value.trim().toLocaleLowerCase("zh-CN");
        let visibleCount = 0;
        rows.forEach((row) => {
          const matched = !keyword || row.textContent.toLocaleLowerCase("zh-CN").includes(keyword);
          row.classList.toggle("is-filtered-out", !matched);
          if (matched) visibleCount += 1;
        });
        noResult.classList.toggle("is-filtered-out", visibleCount !== 0 || rows.length === 0);
      });
    });
  }

  function setupSensitiveValues() {
    document.querySelectorAll("[data-reveal]").forEach((button) => {
      const valueNode = button.parentElement?.querySelector("[data-sensitive]");
      if (!valueNode) return;
      valueNode.dataset.masked = valueNode.textContent;
      let hideTimer;

      const hide = () => {
        valueNode.textContent = valueNode.dataset.masked;
        valueNode.dataset.visible = "false";
        button.textContent = "显示";
      };

      button.addEventListener("click", () => {
        window.clearTimeout(hideTimer);
        if (valueNode.dataset.visible === "true") {
          hide();
          return;
        }
        valueNode.textContent = valueNode.dataset.value;
        valueNode.dataset.visible = "true";
        button.textContent = "隐藏";
        hideTimer = window.setTimeout(hide, 8000);
      });
    });
  }

  function setupConfirmations() {
    const dialog = document.querySelector("[data-confirm-dialog]");
    if (!dialog) return;
    const title = dialog.querySelector("[data-confirm-title]");
    const message = dialog.querySelector("[data-confirm-message]");
    const accept = dialog.querySelector("[data-confirm-accept]");
    const cancel = dialog.querySelector("[data-confirm-cancel]");
    let pendingForm = null;

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        pendingForm = form;
        title.textContent = form.dataset.confirmTitle || "确认执行此操作？";
        const fields = form.elements;
        if (form.dataset.issueConfirm === "create") {
          const label = field => fields[field].selectedOptions[0].text;
          message.textContent = `登记一条${label("issue_type")}。关联包裹：${label("package_id")}。优先联系：${label("contact_target")}。快递员：${label("responsible_courier_id")}。描述：${fields.description.value.trim()}`;
        } else if (form.dataset.issueConfirm === "update") {
          message.textContent = `确认后更新 ${form.dataset.issueNumber} 的状态为「${fields.process_status.selectedOptions[0].text}」。处理结果：${fields.process_result.value.trim() || "清空"}。`;
        } else {
          message.textContent = form.dataset.confirmMessage || "请核对信息后继续。";
        }
        if (typeof dialog.showModal === "function") {
          dialog.showModal();
        } else if (window.confirm(`${title.textContent}\n${message.textContent}`)) {
          form.submit();
        }
      });
    });

    cancel?.addEventListener("click", () => {
      pendingForm = null;
      dialog.close();
    });
    accept?.addEventListener("click", () => {
      const form = pendingForm;
      pendingForm = null;
      dialog.close();
      form?.submit();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) {
        pendingForm = null;
        dialog.close();
      }
    });
    dialog.addEventListener("close", () => { pendingForm = null; });
  }

  function setupSubmittingStates() {
    document.querySelectorAll("form[data-submit-form]").forEach((form) => {
      form.addEventListener("submit", () => {
        const button = form.querySelector("button[type='submit']");
        if (!button || button.disabled) return;
        button.dataset.originalText = button.innerHTML;
        button.disabled = true;
        button.classList.add("is-loading");
        const label = button.dataset.submitText || "正在处理…";
        const icon = button.querySelector(".icon");
        button.innerHTML = icon ? `${icon.outerHTML}<span>${label}</span>` : label;
      });
    });
  }

  function animateMetric(node, rawValue) {
    const target = Number(rawValue ?? 0);
    if (!Number.isFinite(target) || reducedMotion) {
      node.textContent = rawValue ?? 0;
      return;
    }
    const decimals = String(rawValue).includes(".") ? 1 : 0;
    const start = performance.now();
    const duration = 420;
    const tick = (now) => {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      node.textContent = (target * eased).toFixed(decimals);
      if (progress < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function setupDashboard() {
    document.querySelectorAll("[data-metric]").forEach((node) => animateMetric(node, node.dataset.value));
    const button = document.querySelector("[data-dashboard-refresh]");
    const sync = document.querySelector("[data-dashboard-sync]");
    if (!button || !window.StationAPI) return;

    button.addEventListener("click", async () => {
      button.disabled = true;
      button.classList.add("is-loading");
      if (sync) sync.textContent = "正在读取最新数据…";
      try {
        const data = await window.StationAPI.getJSON(button.dataset.url);
        Object.entries(data.metrics || {}).forEach(([key, value]) => {
          const node = document.querySelector(`[data-metric="${key}"]`);
          if (node) animateMetric(node, value);
        });
        (data.shelf_area || []).forEach((item) => {
          const row = document.querySelector(`[data-shelf-area="${CSS.escape(String(item.area_code))}"]`);
          if (!row) return;
          const used = row.querySelector(".occupancy-head strong span");
          const progress = row.querySelector(".progress");
          const bar = progress?.querySelector("span");
          const note = row.querySelector("small");
          if (used) used.textContent = item.used_quantity;
          if (bar) bar.style.setProperty("--progress", `${item.occupancy_rate}%`);
          if (progress) progress.setAttribute("aria-valuenow", item.occupancy_rate);
          if (note) note.textContent = `占用 ${item.occupancy_rate}%`;
        });
        if (sync) {
          const updated = new Date(data.updated_at);
          sync.textContent = `已更新 · ${updated.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}`;
        }
      } catch (error) {
        if (sync) sync.textContent = error.message || "更新失败，请稍后重试";
      } finally {
        button.disabled = false;
        button.classList.remove("is-loading");
      }
    });
  }

  function setCurrentDate() {
    const node = document.querySelector("[data-current-date]");
    if (!node) return;
    node.textContent = new Intl.DateTimeFormat("zh-CN", {
      year: "numeric",
      month: "long",
      day: "numeric",
      weekday: "short",
    }).format(new Date());
  }

  setupNavigation();
  setupProxyForms();
  setupMessageDismissal();
  setupTableFilters();
  setupSensitiveValues();
  setupConfirmations();
  setupSubmittingStates();
  setupDashboard();
  setCurrentDate();
})();
