(function () {
  "use strict";
  const C = window.AdminCore;
  const id = (name) => document.getElementById(name);
  const form = id("aiProviderForm");
  if (!C || !form) return;
  const choice = id("aiProviderChoice"), model = id("aiProviderModel");
  const key = id("aiProviderKey"), password = id("aiProviderPassword");
  const reset = id("aiProviderConfirmReset"), save = id("aiProviderSave");
  const status = id("aiProviderStatus");
  const testCurrent = id("aiProviderTestCurrent"), testEnv = id("aiProviderTestEnv");
  let telegramSource = "env";
  function busy(active) {
    save.disabled = active;
    if (testCurrent) testCurrent.disabled = active;
    if (testEnv) testEnv.disabled = active;
  }
  function syncChoice() {
    const env = choice.value === "env";
    id("aiProviderFields").hidden = env;
    id("aiProviderReset").hidden = !env;
    reset.required = env;
    key.value = "";
    reset.checked = false;
  }
  function render(data) {
    telegramSource = data.telegram_ai_source === "web" ? "web" : "env";
    if (testCurrent) testCurrent.textContent = telegramSource === "web" ? "Kiểm tra AI web + Telegram" : "Kiểm tra AI web";
    if (testEnv) testEnv.textContent = telegramSource === "web" ? "Kiểm tra ENV (cấu hình riêng)" : "Kiểm tra ENV (Telegram)";
    choice.value = data.source === "env" ? "env" : (data.provider || "gemini");
    model.value = data.source === "admin" ? data.model : "";
    syncChoice();
    status.textContent = data.connection_status === "storage_error" ? "Lỗi đọc kho cấu hình AI." :
      (data.configured ? "Đã cấu hình " + data.provider + " · " + data.model + " (chưa xác minh kết nối)." : "Chưa cấu hình API AI.") +
      (data.storage_ready ? "" : " Chưa có khoá mã hoá máy chủ; chỉ có thể dùng ENV.") +
      (telegramSource === "web" ? " Telegram đang dùng chung cấu hình AI web." : " Telegram đang dùng cấu hình ENV riêng.");
  }
  choice.addEventListener("change", () => { model.value = ""; syncChoice(); });
  busy(true);
  C.adminFetch("/api/admin/ai-provider").then(render).catch(() => {
    status.textContent = "Không tải được cấu hình AI.";
  }).finally(() => { busy(false); });
  async function testConnection(source) {
    if (!password.reportValidity()) return;
    busy(true);
    try {
      const body = JSON.stringify({ action: "test", source, password: password.value });
      password.value = "";
      const data = await C.adminFetch("/api/admin/ai-provider", { method: "POST", body });
      const label = source === "env" ? (telegramSource === "web" ? "ENV (cấu hình riêng)" : "ENV (Telegram)") :
        (telegramSource === "web" ? "AI web + Telegram" : "AI web");
      const identity = [data.provider, data.model].filter(Boolean).join(" · ");
      const verified = data.connection_status === "verified";
      const detail = data.http_status == null ? (data.error_type || data.connection_status) : "HTTP " + data.http_status;
      status.textContent = label + (identity ? " · " + identity : "") + ": " +
        (verified ? "Kết nối thành công" : "Chưa kết nối được") + " (" + detail + ").";
      C.showToast(status.textContent, verified ? "success" : "error");
    } catch (err) {
      status.textContent = err.message || "Không kiểm tra được kết nối AI.";
      if (!err.isAuthRedirect) C.showToast(status.textContent, "error");
    } finally {
      password.value = "";
      busy(false);
    }
  }
  if (testCurrent) testCurrent.addEventListener("click", () => testConnection("current"));
  if (testEnv) testEnv.addEventListener("click", () => testConnection("env"));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    busy(true);
    try {
      const body = JSON.stringify({ provider: choice.value, model: model.value.trim(),
        api_key: key.value.trim(), password: password.value, confirm_reset: reset.checked });
      key.value = ""; password.value = "";
      const data = await C.adminFetch("/api/admin/ai-provider", { method: "POST", body });
      render(data);
      C.showToast(data.msg || "Đã lưu cấu hình.", "success");
    } catch (err) {
      status.textContent = err.message || "Không lưu được cấu hình AI.";
      if (!err.isAuthRedirect) C.showToast(status.textContent, "error");
    } finally {
      key.value = ""; password.value = "";
      busy(false);
    }
  });
})();
