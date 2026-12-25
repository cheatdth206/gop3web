/* ==========================================================================
   DTH ADMIN — 1-Touch Customer Self-Claim Reconciliation Queue
   Mounted inside #adminSelfClaimsMount on /admin and /admin/cashflow
   ========================================================================== */
(function (global) {
  "use strict";

  var esc = function (v) {
    return global.escapeHtml
      ? global.escapeHtml(v)
      : String(v == null ? "" : v)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
  };
  var fmtVnd = function (v) {
    return global.formatVND
      ? global.formatVND(v)
      : Math.round(Number(v || 0)).toLocaleString("vi-VN") + "đ";
  };
  var toast = function (msg, type) {
    if (global.showToast) global.showToast(msg, type || "info");
    else alert(msg);
  };

  async function adminApi(url, opts) {
    if (typeof global.adminFetch === "function") {
      return global.adminFetch(url, opts);
    }
    if (["POST", "PUT", "PATCH", "DELETE"].includes(String((opts || {}).method || "GET").toUpperCase())) {
      throw new Error("Hãy tải lại trang quản trị để xác thực yêu cầu.");
    }
    var headers = Object.assign(
      { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
      (opts && opts.headers) || {}
    );
    var res = await fetch(url, Object.assign({}, opts || {}, { headers: headers }));
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || data.msg || "Lỗi máy chủ (" + res.status + ")");
    }
    return data;
  }

  async function loadSelfClaimsQueue() {
    var mount = document.getElementById("adminSelfClaimsMount");
    if (!mount) return;
    try {
      var data = await adminApi("/api/admin/self-claims?status=PENDING_REVIEW&limit=30");
      var claims = Array.isArray(data.claims) ? data.claims : [];
      if (!claims.length) {
        mount.hidden = true;
        mount.innerHTML = "";
        return;
      }
      mount.hidden = false;
      var rowsHtml = claims
        .map(function (c) {
          var cand = c.candidate_transaction || null;
          var candTransId = c.candidate_trans_id || (cand && cand.trans_id) || "";
          var candHint = cand
            ? "Gợi ý GD #" + esc(cand.trans_id) + " (" + fmtVnd(cand.amount) + " • " + esc(cand.description || cand.content || "") + ")"
            : "Chưa tìm thấy GD khớp tự động — nhập mã GD Bank bên dưới";
          var receiptBtn = c.has_receipt && c.receipt_image_data
            ? '<button type="button" class="btn-sm btn-secondary" data-sc-view-receipt="' + c.id + '"><i class="fa-regular fa-image"></i> Xem bill</button>'
            : '<span class="text-muted">Không đính bill</span>';

          return (
            '<tr data-sc-row="' + c.id + '">' +
              '<td class="col-nowrap"><code class="font-mono">#' + esc(c.claim_code) + '</code><br><small class="text-muted">' + esc(c.created_at || "") + '</small></td>' +
              '<td class="col-nowrap"><strong class="text-gold tabular-nums">' + fmtVnd(c.claimed_amount) + '</strong><br><small class="font-mono">FT: ' + esc(c.bank_ft_code) + '</small></td>' +
              '<td><div>Zalo: <code>' + esc(c.zalo_phone || "—") + '</code></div><small class="text-muted">' + esc(c.transfer_note || c.bank_name || "") + '</small></td>' +
              '<td class="col-nowrap">' + receiptBtn + '</td>' +
              '<td>' +
                '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">' +
                  '<input type="text" class="admin-input admin-input-sm font-mono" style="width:128px;" data-sc-trans-inp="' + c.id + '" value="' + esc(candTransId) + '" placeholder="Mã GD Bank">' +
                  '<input type="text" class="admin-input admin-input-sm font-mono" style="width:124px;" data-sc-order-inp="' + c.id + '" value="' + esc(c.order_code || "") + '" placeholder="Mã đơn (#...)">' +
                  '<span class="admin-badge badge-pending">Khớp ' + Number(c.confidence_score || 0) + '%</span>' +
                '</div>' +
                '<small class="text-muted" style="display:block;margin-top:3px;">' + candHint + '</small>' +
              '</td>' +
              '<td class="col-nowrap">' +
                '<div class="sv-actions-inline" style="display:flex;gap:6px;">' +
                  '<button type="button" class="btn-sm btn-approve" data-sc-approve="' + c.id + '"><i class="fa-solid fa-check"></i> Duyệt 1 chạm</button>' +
                  '<button type="button" class="btn-sm btn-delete" data-sc-reject="' + c.id + '" aria-label="Từ chối yêu cầu đối soát" title="Từ chối"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>' +
                '</div>' +
              '</td>' +
            '</tr>'
          );
        })
        .join("");

      mount.innerHTML =
        '<div style="margin: 12px 0 16px; padding: 14px; border-radius: 12px; border: 1px solid rgba(245, 158, 11, 0.35); background: rgba(245, 158, 11, 0.06);">' +
          '<div class="flex-between" style="margin-bottom:10px;gap:8px;flex-wrap:wrap;">' +
            '<div>' +
              '<strong class="text-gold"><i class="fa-solid fa-hand-holding-dollar"></i> Khách Tự Nhận Tiền Chuyển Khoản Sai Nội Dung (' + claims.length + ' chờ duyệt)</strong>' +
              '<div class="text-muted" style="font-size:0.82rem;">Hệ thống đã ghép sẵn cặp gợi ý Mã GD Bank + Mã đơn. Bấm Duyệt 1 chạm để gạch nợ &amp; tự xuất đơn ngay.</div>' +
            '</div>' +
            '<button type="button" class="btn-admin-action btn-sm" id="btnReloadSelfClaims"><i class="fa-solid fa-rotate"></i> Làm mới</button>' +
          '</div>' +
          '<div class="admin-table-responsive table-responsive">' +
            '<table class="admin-table">' +
              '<thead><tr><th>Mã YC</th><th>Số Tiền / FT</th><th>Khách Hàng</th><th>Biên Lai</th><th>Cặp Ghép Gợi Ý (GD Bank → Mã Đơn)</th><th>Thao Tác</th></tr></thead>' +
              '<tbody>' + rowsHtml + '</tbody>' +
            '</table>' +
          '</div>' +
        '</div>';

      mount._claimsCache = claims;
    } catch (_) {
      // Non-blocking if admin session not ready
    }
  }

  function bindSelfClaimEvents() {
    var mount = document.getElementById("adminSelfClaimsMount");
    if (!mount || mount.dataset.scBound === "1") return;
    mount.dataset.scBound = "1";

    mount.addEventListener("click", async function (ev) {
      if (ev.target.closest && ev.target.closest("#btnReloadSelfClaims")) {
        loadSelfClaimsQueue();
        return;
      }
      var viewBtn = ev.target.closest && ev.target.closest("[data-sc-view-receipt]");
      if (viewBtn) {
        var cid = Number(viewBtn.getAttribute("data-sc-view-receipt"));
        var found = (mount._claimsCache || []).find(function (x) { return Number(x.id) === cid; });
        if (found && found.receipt_image_data) {
          var w = window.open("", "_blank", "noopener,width=560,height=740");
          if (w) {
            w.document.write(
              '<!DOCTYPE html><title>Biên lai #' + esc(found.claim_code) + '</title>' +
              '<body style="margin:0;background:#0f172a;display:flex;align-items:center;justify-content:center;min-height:100vh;">' +
              '<img src="' + esc(found.receipt_image_data) + '" style="max-width:96%;max-height:95vh;border-radius:10px;"></body>'
            );
          }
        }
        return;
      }

      var appBtn = ev.target.closest && ev.target.closest("[data-sc-approve]");
      if (appBtn) {
        var id = appBtn.getAttribute("data-sc-approve");
        var transInp = mount.querySelector('[data-sc-trans-inp="' + id + '"]');
        var ordInp = mount.querySelector('[data-sc-order-inp="' + id + '"]');
        var transId = (transInp && transInp.value || "").trim();
        var ordCode = (ordInp && ordInp.value || "").trim().replace(/^#+/, "");
        if (!transId || !ordCode) {
          toast("Vui lòng kiểm tra đủ Mã GD Bank và Mã đơn trước khi duyệt.", "warning");
          return;
        }
        appBtn.disabled = true;
        try {
          var res = await adminApi("/api/admin/self-claims/" + encodeURIComponent(id) + "/approve", {
            method: "POST",
            body: JSON.stringify({ trans_id: transId, order_code: ordCode })
          });
          toast(res.msg || "Đã duyệt khớp & kích hoạt đơn thành công!", "success");
          await loadSelfClaimsQueue();
          document.getElementById("btnRefreshUnmatchedTrans")?.click();
        } catch (err) {
          toast(err.message || "Không thể duyệt khớp yêu cầu này.", "error");
        } finally {
          appBtn.disabled = false;
        }
        return;
      }

      var rejBtn = ev.target.closest && ev.target.closest("[data-sc-reject]");
      if (rejBtn) {
        var rid = rejBtn.getAttribute("data-sc-reject");
        rejBtn.disabled = true;
        try {
          await adminApi("/api/admin/self-claims/" + encodeURIComponent(rid) + "/reject", {
            method: "POST",
            body: JSON.stringify({ admin_note: "Từ chối từ bảng đối soát dòng tiền" })
          });
          toast("Đã từ chối yêu cầu tự nhận tiền.", "info");
          await loadSelfClaimsQueue();
        } catch (err) {
          toast(err.message || "Lỗi từ chối yêu cầu.", "error");
        } finally {
          rejBtn.disabled = false;
        }
      }
    });
  }

  function init() {
    if (!document.getElementById("adminSelfClaimsMount")) return;
    bindSelfClaimEvents();
    loadSelfClaimsQueue();
    document.getElementById("btnRefreshUnmatchedTrans")?.addEventListener("click", function () {
      setTimeout(loadSelfClaimsQueue, 400);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})(typeof window !== "undefined" ? window : globalThis);
