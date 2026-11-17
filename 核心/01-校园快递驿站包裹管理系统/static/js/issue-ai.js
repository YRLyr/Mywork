(() => {
  const panel = document.querySelector("[data-issue-ai]");
  if (!panel || !window.fetch) return;
  const form = document.querySelector("#issue-registration");
  const input = panel.querySelector("textarea");
  const status = panel.querySelector("[role=status]");
  const generate = panel.querySelector("[data-generate]");
  const cancel = panel.querySelector("[data-cancel]");
  const apply = panel.querySelector("[data-apply]");
  const key = `issue-ai:${panel.dataset.owner}`;
  const endpoint = panel.dataset.issueAi;
  let current = null;
  let latest = null;
  let timer;

  const types = new Map(Array.from(form.elements.issue_type.options, option => [option.value, option.text]));
  const active = task => ["queued", "running"].includes(task?.status);

  async function request(url, payload) {
    const options = payload === undefined ? {} : {
      method: "POST", headers: {
        "Content-Type": "application/json", "X-CSRFToken": form.elements.csrfmiddlewaretoken.value
      }, body: JSON.stringify(payload)
    };
    const reply = await fetch(url, options);
    const data = await reply.json();
    if (!reply.ok) throw new Error(data.message || "请求失败。");
    return data;
  }

  function url(id, action = "") {
    return `${endpoint}${id}/${action ? action + "/" : ""}`;
  }

  function render(task) {
    if (task.id !== current) return;
    latest = task;
    const result = task.result;
    generate.disabled = active(task);
    cancel.hidden = !active(task) && task.status !== "succeeded";
    apply.hidden = task.status !== "succeeded" || result.status !== "suggested";
    const detail = {
      queued: "等待处理…", running: "处理中，可继续填写登记表。",
      failed: task.message, cancelled: "已放弃本次建议，可以重新生成或人工登记。",
      succeeded: result.candidate
        ? `候选：${types.get(result.candidate)}。请核对后再填入表单。${result.next_step}`
        : result.next_step
    }[task.status];
    status.textContent = detail || "可直接人工登记。";
  }

  function failure(id, error) {
    if (id !== current) return;
    generate.disabled = false;
    cancel.hidden = true;
    apply.hidden = true;
    status.textContent = `${error.message} 可刷新查询任务状态或继续人工登记。`;
  }

  async function poll(id) {
    try {
      const task = await request(url(id));
      if (id !== current) return;
      render(task);
      if (active(task)) timer = setTimeout(() => poll(id), 700);
    } catch (error) {
      failure(id, error);
    }
  }

  function run(id) {
    request(url(id, "execute"), {}).then(task => {
      if (id === current && active(latest)) render(task);
    }).catch(error => failure(id, error));
    timer = setTimeout(() => poll(id), 250);
  }

  generate.addEventListener("click", async () => {
    if (!input.reportValidity()) return;
    clearTimeout(timer);
    const id = crypto.randomUUID();
    current = id;
    latest = null;
    generate.disabled = true;
    cancel.hidden = true;
    apply.hidden = true;
    status.textContent = "正在提交…";
    try {
      const task = await request(endpoint, { id, observation: input.value });
      if (current !== id) return;
      sessionStorage.setItem(key, id);
      render(task);
      run(id);
    } catch (error) {
      failure(id, error);
    }
  });

  cancel.addEventListener("click", async () => {
    const id = current;
    cancel.disabled = true;
    try {
      const task = await request(url(id, "cancel"), {});
      if (id === current) render(task);
    } catch (error) {
      failure(id, error);
    } finally {
      cancel.disabled = false;
    }
  });

  apply.addEventListener("click", () => {
    const result = latest?.result;
    if (latest?.status !== "succeeded" || result.status !== "suggested") return;
    form.elements.issue_type.value = result.candidate;
    if (!form.elements.description.value.trim()) form.elements.description.value = latest.observation;
    status.textContent = "候选已填入登记表。核对类型和描述后，点击「登记问题件」保存。";
    form.elements.issue_type.focus();
  });

  const saved = sessionStorage.getItem(key);
  if (saved) {
    current = saved;
    request(url(saved)).then(task => {
      if (current !== saved) return;
      input.value = task.observation;
      render(task);
      if (task.status === "queued") run(saved);
      if (task.status === "running") poll(saved);
    }).catch(error => failure(saved, error));
  }
})();
