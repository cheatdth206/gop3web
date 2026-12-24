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
  function syncChoice() {
    const env = choice.value === "env";
    id("aiProviderFields").hidden = env;
    id("aiProviderReset").hidden = !env;
    reset.required = env;
    key.value = "";
    reset.checked = false;
  }
  function render(data) {
    choice.value = data.source === "env" ? "env" : (data.provider || "gemini");
    model.value = data.source === "admin" ? data.model : "";
    syncChoice();
    status.textContent = data.connection_status === "storage_error" ? "Lỗi đọc kho cấu hình AI." :
      (data.configured ? "Đã cấu hình " + data.provider + " · " + data.model + " (chưa xác minh kết nối)." : "Chưa cấu hình API AI.") +
      (data.storage_ready ? "" : " Chưa có khoá mã hoá máy chủ; chỉ có thể dùng ENV.");
  }
  choice.addEventListener("change", () => { model.value = ""; syncChoice(); });
  save.disabled = true;
  C.adminFetch("/api/admin/ai-provider").then(render).catch(() => {
    status.textContent = "Không tải được cấu hình AI.";
  }).finally(() => { save.disabled = false; });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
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
      save.disabled = false;
    }
  });
})();
