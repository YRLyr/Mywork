(() => {
  async function getJSON(url) {
    const response = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || payload.ok === false) {
      throw new Error(payload.message || "请求失败，请稍后重试。");
    }
    return payload;
  }

  window.StationAPI = Object.freeze({ getJSON });
})();
