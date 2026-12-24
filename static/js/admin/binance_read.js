(function () {
  "use strict";
  const C = window.AdminCore, id = x => document.getElementById(x);
  const form = id("binanceReadForm"); if (!C || !form) return;
  const key = id("binanceReadKey"), secret = id("binanceReadSecret"), password = id("binanceReadPassword");
  const notify = id("binanceReadNotify"), save = id("binanceReadSave"), test = id("binanceReadCheck"), remove = id("binanceReadRemove");
  const status = id("binanceReadStatus"), balance = id("binanceReadBalance"), recent = id("binanceReadRecent");
  const last = id("binanceReadLastScan");
  let configured = false, busy = false, ready = false, notifySaved = false;
  function sync() { save.disabled = busy || !ready; test.disabled = busy || !configured; remove.disabled = busy || !configured; }
  function render(data) {
    configured = !!data.configured; ready = !!data.storage_ready; notify.checked = !!data.notify; notifySaved = !!data.notify;
    status.textContent = data.storage_error ? "Lỗi đọc kho khóa mã hóa." :
      configured ? "Đã lưu khóa Binance. Quyền chỉ đọc được kiểm tra mỗi lần quét." :
      ready ? "Chưa kết nối Binance. Chỉ sử dụng khóa mới có Enable Reading." : "Chưa có khóa mã hóa trên máy chủ.";
    const s = data.snapshot || {};
    balance.textContent = s.balance !== undefined ? "Funding khả dụng: " + s.balance + " USDT · Đang khóa: " + (s.locked || "0") + " USDT" : "Chưa kiểm tra số dư.";
    const when = s.last_success ? new Date(s.last_success * 1000).toLocaleString("vi-VN") : "chưa có";
    last.textContent = "Lần thành công: " + when + (s.error ? " · " + s.error : "") +
      (s.truncated ? " · Lịch sử có thể chưa đầy đủ, cần đối chiếu trong Binance." : "") +
      (s.notification === "failed" ? " · Lỗi gửi thông báo, hãy kiểm tra giao dịch bên dưới." : "");
    const memo = id("binanceReadMemoStats"), m = s.memo_stats;
    if (memo) {
      if (!m) memo.textContent = "Ghi chú Binance: chưa có kết quả kiểm tra.";
      else if (!m.incoming) memo.textContent = "Chưa có giao dịch USDT đến trong kỳ để kiểm tra ghi chú.";
      else memo.textContent = "Ghi chú Binance (48 giờ): " + m.nonempty + "/" + m.incoming +
        " giao dịch có nội dung; " + m.field_present + " có trường ghi chú. " +
        (s.truncated ? "Lịch sử chưa đầy đủ. " : "") +
        "Chỉ thống kê, không lưu nội dung hoặc tự cộng ví.";
    }
    recent.replaceChildren();
    for (const tx of (Array.isArray(s.recent) ? s.recent : [])) {
      const row = document.createElement("li");
      const label = {pending_exact:"Khớp phiếu chờ duyệt",amount_mismatch:"Sai số tiền",already_processed:"Phiếu đã xử lý",no_matching_claim:"Chưa có phiếu trùng mã"}[tx.match] || "";
      row.textContent = new Date(tx.time_ms).toLocaleString("vi-VN") + " · +" + tx.amount + " USDT · " + tx.id + (label ? " · " + label : "") + (tx.claim_code ? " (" + tx.claim_code + ")" : "");
      recent.appendChild(row);
    }
    sync();
  }
  function clear() { key.value = ""; secret.value = ""; password.value = ""; }
  async function action(fn) {
    if (busy) return;
    busy = true; sync();
    try { await fn(); } catch (err) { status.textContent = err.message || "Không thể thao tác."; }
    finally { clear(); busy = false; sync(); }
  }
  form.addEventListener("submit", ev => {
    ev.preventDefault();
    action(async () => {
      const body = JSON.stringify({api_key:key.value.trim(),secret_key:secret.value.trim(),notify:notify.checked,password:password.value});
      clear(); const data = await C.adminFetch("/api/admin/binance-read",{method:"POST",body,timeoutMs:18000});
      render(data); C.showToast("Đã lưu khóa chỉ đọc.", "success");
    });
  });
  test.addEventListener("click", () => action(async () => {
    status.textContent = "Đang kiểm tra quyền và đọc số dư…";
    const data = await C.adminFetch("/api/admin/binance-read/check",{method:"POST",timeoutMs:20000});
    render(data);
    const r = data.result || {};
    if (!r.ok) status.textContent = r.error || "Lần kiểm tra chưa thành công.";
    else if (r.skipped) status.textContent = r.reason === "cooldown" ? "Vui lòng đợi 2 phút giữa hai lần kiểm tra." : "Đang bỏ qua lần kiểm tra: chưa bật hoặc có yêu cầu đang chạy.";
    else status.textContent = "Kiểm tra thành công. " + (r.new_count || 0) + " giao dịch mới; không tự cộng số dư.";
  }));
  remove.addEventListener("click", () => action(async () => {
    if (!confirm("Xóa khóa Binance đã lưu trên DTHub? Không thay đổi tài khoản Binance.")) return;
    const body = JSON.stringify({remove:true,confirm_remove:true,password:password.value});
    clear(); render(await C.adminFetch("/api/admin/binance-read",{method:"POST",body}));
  }));
  // While the settings page is open, poll only the opted-in admin's
  // read-only endpoint. Never interrupt typing a fresh credential.
  setInterval(() => {
    if (!configured || !notifySaved || busy || document.visibilityState !== "visible" ||
        !form.getClientRects().length || key.value || secret.value || password.value) return;
    action(async () => {
      const data = await C.adminFetch("/api/admin/binance-read/check",{method:"POST",timeoutMs:20000});
      render(data);
      if (data.result && !data.result.ok) status.textContent = data.result.error || "Kiểm tra Binance chưa thành công.";
    });
  }, 120000);
  sync(); C.adminFetch("/api/admin/binance-read").then(render).catch(() => { status.textContent = "Không tải được cấu hình Binance."; });
})();
