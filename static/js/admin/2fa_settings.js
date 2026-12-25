/* Admin 2FA enrollment: passwords/OTPs are submitted only to same-origin
 * endpoints; backup codes stay in the private page and are never persisted. */
(function () {
  "use strict";
  const root = document.getElementById("admin2faSettings");
  if (!root || !window.AdminCore) return;
  const C = window.AdminCore;
  const el = (id) => document.getElementById(id);
  let challenge = "";
  let enabled = false;
  let needsCurrent = false;
  let needsTarget = false;
  const start = el("admin2faStartForm");
  const confirm = el("admin2faConfirmForm");
  const message = el("admin2faMessage");
  const action = el("admin2faAction");
  const inform = (text, error = false) => {
    message.textContent = String(text || "");
    message.className = error ? "text-danger" : "text-muted";
  };
  function updateTarget() {
    const disable = action.value === "disable";
    el("admin2faTargetGroup").hidden = disable;
    el("admin2faChatId").required = !disable;
  }
  function showState(data) {
    enabled = Boolean(data.enabled);
    el("admin2faStatus").textContent = enabled ? "Đang bật" : "Chưa bật";
    el("admin2faStatus").className = enabled ? "badge badge-success" : "badge badge-warning";
    const required = Boolean(data.policy_required);
    const notes = [enabled ? "Mã dự phòng còn lại: " + Number(data.backup_codes_remaining || 0) : "Chưa bật 2FA."];
    if (required) notes.push("Chính sách máy chủ bắt buộc 2FA.");
    if (data.password_policy === "weak") notes.push("Cảnh báo: mật khẩu quản trị yếu. Chủ hệ thống nên đổi riêng thành chuỗi ngẫu nhiên ít nhất 16 ký tự.");
    if (data.password_policy === "unverifiable") notes.push("Không thể đánh giá độ mạnh từ mật khẩu đã băm; hãy kiểm tra tại trình quản lý mật khẩu.");
    if (data.password_policy === "unconfigured") notes.push("Cảnh báo: chưa cấu hình mật khẩu quản trị.");
    el("admin2faMeta").textContent = notes.join(" • ");
    action.replaceChildren();
    const options = enabled ? [["reconfigure", "Đổi Telegram nhận OTP"], ...(required ? [] : [["disable", "Tắt 2FA"]])] : [["setup", "Bật 2FA"]];
    for (const [value, label] of options) {
      const node = document.createElement("option");
      node.value = value; node.textContent = label;
      action.append(node);
    }
    updateTarget();
    start.hidden = !el("admin2faBackups").hidden;
  }
  async function refresh() {
    try {
      const data = await C.adminFetch("/api/admin/2fa/status");
      showState(data);
    } catch (err) {
      inform(err.message || "Không thể tải cài đặt bảo mật.", true);
    }
  }
  function clearInputs() {
    el("admin2faPassword").value = "";
    el("admin2faChatId").value = "";
    el("admin2faCurrentCode").value = "";
    el("admin2faNewCode").value = "";
    challenge = "";
    confirm.hidden = true;
    needsCurrent = needsTarget = false;
  }
  action.addEventListener("change", updateTarget);
  el("adminLogoutAllSessions")?.addEventListener("click", async (event) => {
    const password = el("admin2faPassword").value;
    if (!password) { inform("Nhập mật khẩu hiện tại để xác nhận.", true); return; }
    if (!window.confirm("Đăng xuất tất cả phiên quản trị, kể cả thiết bị này?")) return;
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await C.adminFetch("/api/admin/security/logout-all", {method: "POST", body: JSON.stringify({password})});
      clearInputs();
      window.location.assign("/admin/login");
    } catch (err) { inform(err.message || "Chưa thể đăng xuất mọi phiên.", true); }
    finally { el("admin2faPassword").value = ""; button.disabled = false; }
  });
  start.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (challenge || el("admin2faSend").disabled) return;
    el("admin2faSend").disabled = true;
    const body = {action: action.value, password: el("admin2faPassword").value, chat_id: el("admin2faChatId").value.trim()};
    el("admin2faPassword").value = "";
    try {
      const data = await C.adminFetch("/api/admin/2fa/setup/start", {method: "POST", body: JSON.stringify(body)});
      if (!data.delivered || !data.challenge_id) throw new Error("Không nhận được mã xác nhận. Chưa thay đổi cài đặt.");
      challenge = String(data.challenge_id);
      needsCurrent = Boolean(data.requires_current);
      needsTarget = Boolean(data.requires_target);
      el("admin2faCurrentGroup").hidden = !needsCurrent;
      el("admin2faNewGroup").hidden = !needsTarget;
      el("admin2faCurrentCode").required = needsCurrent;
      el("admin2faNewCode").required = needsTarget;
      confirm.hidden = false;
      start.hidden = true;
      inform(data.msg);
      (needsCurrent ? el("admin2faCurrentCode") : el("admin2faNewCode")).focus();
    } catch (err) {
      inform(err.message || "Không thể gửi mã.", true);
    } finally {
      body.password = "";
      el("admin2faSend").disabled = false;
    }
  });
  confirm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!challenge || el("admin2faConfirm").disabled) return;
    const body = {challenge_id: challenge,
      current_code: needsCurrent ? el("admin2faCurrentCode").value.trim() : "",
      target_code: needsTarget ? el("admin2faNewCode").value.trim() : ""};
    el("admin2faCurrentCode").value = el("admin2faNewCode").value = "";
    el("admin2faConfirm").disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/2fa/setup/confirm", {method: "POST", body: JSON.stringify(body)});
      clearInputs();
      if (data.admin_token) C.setAdminToken(data.admin_token);
      else if (data.reauth_required) C.clearAdminToken();
      if (Array.isArray(data.backup_codes) && data.backup_codes.length) {
        el("admin2faBackupCodes").textContent = data.backup_codes.join("\n");
        el("admin2faBackups").hidden = false;
      }
      if (data.reauth_required) {
        start.hidden = true;
        el("admin2faRelogin").hidden = false;
        inform("Đã thay đổi bảo mật. Hãy lưu mã dự phòng rồi đăng nhập lại.");
      } else {
        inform(data.msg);
        await refresh();
      }
    } catch (err) {
      inform(err.message || "Không thể xác nhận.", true);
    } finally {
      body.current_code = "";
      body.target_code = "";
      el("admin2faConfirm").disabled = false;
    }
  });
  el("admin2faCancel").addEventListener("click", async () => {
    if (!challenge || el("admin2faConfirm").disabled) return;
    el("admin2faCancel").disabled = true;
    el("admin2faConfirm").disabled = true;
    try {
      await C.adminFetch("/api/admin/2fa/setup/cancel", {method: "POST", body: JSON.stringify({challenge_id: challenge})});
      clearInputs(); start.hidden = false;
      inform("Đã hủy yêu cầu. Cấu hình cũ chưa thay đổi.");
    } catch (err) {
      inform(err.message || "Chưa thể hủy. Hãy thử lại.", true);
    } finally {
      el("admin2faCancel").disabled = false;
      el("admin2faConfirm").disabled = false;
    }
  });
  el("admin2faHideCodes").addEventListener("click", () => {
    el("admin2faBackupCodes").textContent = "";
    el("admin2faBackups").hidden = true;
    if (el("admin2faRelogin").hidden) start.hidden = false;
  });
  window.addEventListener("pagehide", () => {
    clearInputs();
    el("admin2faBackupCodes").textContent = "";
  });
  refresh();
})();
