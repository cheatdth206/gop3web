/**
 * Phase 17A — Track 1D: Top 5 Trending Packages + Dynamic Combo Bundles Checkout
 * Exports window.DthTrendingPackages ({ mountTrending, mountBundles, mountAll, openBundleModal })
 */
(function (global) {
  "use strict";

  const ZALO_VN_RE = /^0[35789]\d{8}$/;

  function escapeHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatVnd(amount) {
    const num = Math.max(0, Math.round(Number(amount) || 0));
    return num.toLocaleString("vi-VN") + "đ";
  }

  function resolveElement(elOrSelector) {
    if (!elOrSelector) return null;
    if (typeof elOrSelector === "string") {
      return document.querySelector(elOrSelector);
    }
    return elOrSelector instanceof Element ? elOrSelector : null;
  }

  function serviceIconClass(serviceType, platform) {
    const p = String(platform || "").toLowerCase();
    if (p === "tiktok") return "fa-brands fa-tiktok";
    if (p === "facebook") return "fa-brands fa-facebook";
    if (p === "instagram") return "fa-brands fa-instagram";
    if (p === "youtube") return "fa-brands fa-youtube";
    if (p === "threads") return "fa-brands fa-threads";
    if (p === "telegram") return "fa-brands fa-telegram";
    const s = String(serviceType || "").toLowerCase();
    if (s === "hotlike") return "fa-solid fa-fire-flame-curved";
    if (s === "chungsuc") return "fa-solid fa-gamepad";
    if (s === "locket") return "fa-solid fa-camera-retro";
    if (s === "premium") return "fa-solid fa-gem";
    return "fa-solid fa-bolt";
  }

  function targetFieldMeta(item, index) {
    const st = String(item.service_type || "").toLowerCase();
    const pkgName = String(item.package_name || "Dịch vụ #" + (index + 1));
    if (st === "locket" || item.username_required) {
      return {
        label: pkgName + " — Username / Link Locket",
        placeholder: "VD: minhan.04 hoặc https://locket.cam/minhan.04",
        required: true
      };
    }
    if (st === "hotlike" || item.uid_required) {
      return {
        label: pkgName + " — UID Liên Quân",
        placeholder: "Nhập UID Liên Quân (9–20 chữ số)",
        required: true
      };
    }
    if (st === "chungsuc") {
      return {
        label: pkgName + " — Mã mời / Link Chung Sức",
        placeholder: "Dán mã mời hoặc link sự kiện Chung Sức",
        required: true
      };
    }
    if (st === "premium") {
      return {
        label: pkgName + " — Email / Tài khoản cần nâng cấp",
        placeholder: "Nhập email hoặc tài khoản nhận gói Premium",
        required: true
      };
    }
    return {
      label: pkgName + " — Link mục tiêu MXH",
      placeholder: "Dán link bài viết / video / trang cá nhân công khai",
      required: item.link_required !== false
    };
  }

  function activateTabAndPackage(item) {
    const tabKey = String(item.target_tab || item.service_type || "mxh").trim().toLowerCase();
    if (typeof global.switchTab === "function") {
      try { global.switchTab(tabKey); } catch (_) {}
    } else {
      const btn =
        document.getElementById("tab-" + tabKey) ||
        document.querySelector('.service-tab-btn[data-tab="' + tabKey + '"]');
      if (btn && typeof btn.click === "function") btn.click();
    }

    if (tabKey === "mxh" && item.platform) {
      const platBtn = document.querySelector('#mxhPlatformFilter [data-platform="' + item.platform + '"]');
      if (platBtn && typeof platBtn.click === "function") platBtn.click();
    }

    const pkgId = String(item.package_id || "").trim();
    if (pkgId) {
      setTimeout(function () {
        const matchEl =
          document.querySelector('[data-package-id="' + pkgId.replace(/"/g, "") + '"]') ||
          document.querySelector('[data-pkg-id="' + pkgId.replace(/"/g, "") + '"]') ||
          document.querySelector('[data-service-id="' + pkgId.replace(/"/g, "") + '"]');
        if (matchEl && typeof matchEl.click === "function") {
          matchEl.click();
        }
      }, 150);
    }

    const panel = document.getElementById("panel-" + tabKey);
    if (panel && typeof panel.scrollIntoView === "function") {
      const reduced =
        typeof global.matchMedia === "function" &&
        global.matchMedia("(prefers-reduced-motion: reduce)").matches;
      panel.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
    }

    global.dispatchEvent(
      new CustomEvent("dth:trending-package-selected", { detail: item })
    );
  }

  function guessSavedZalo() {
    const ids = ["hotLikeZalo", "mxhZaloInput", "locketZaloInput", "csZaloInput", "premZaloInput", "cartZaloInput"];
    for (let i = 0; i < ids.length; i += 1) {
      const el = document.getElementById(ids[i]);
      const v = el ? String(el.value || "").replace(/\s+/g, "") : "";
      if (ZALO_VN_RE.test(v)) return v;
    }
    try {
      const stored = String(localStorage.getItem("dth_customer_zalo") || localStorage.getItem("dth_last_zalo") || "").replace(/\s+/g, "");
      if (ZALO_VN_RE.test(stored)) return stored;
    } catch (_) {}
    return "";
  }

  function getActiveRefCode() {
    try {
      const params = new URLSearchParams(global.location.search || "");
      const fromUrl = String(params.get("ref") || "").trim();
      if (fromUrl) return fromUrl;
      return String(localStorage.getItem("dth_ref_code") || "").trim();
    } catch (_) {
      return "";
    }
  }

  function ensureBundleModal() {
    let modal = document.getElementById("dthBundleOrderModal");
    if (modal) return modal;

    modal = document.createElement("div");
    modal.id = "dthBundleOrderModal";
    modal.hidden = true;
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "dthBundleModalTitle");
    modal.innerHTML =
      '<div class="dth-bundle-modal-box">' +
        '<div class="dth-bundle-modal-header">' +
          '<h3 id="dthBundleModalTitle" class="dth-bundle-modal-title">' +
            '<i class="fa-solid fa-layer-group" aria-hidden="true"></i> <span>Đặt Combo Ưu Đãi</span>' +
          "</h3>" +
          '<button type="button" class="dth-bundle-modal-close" data-role="close-modal" aria-label="Đóng hộp thoại">' +
            '<i class="fa-solid fa-xmark" aria-hidden="true"></i>' +
          "</button>" +
        "</div>" +
        '<div class="dth-bundle-modal-body" data-role="modal-body"></div>' +
        '<div class="dth-bundle-modal-footer" data-role="modal-footer"></div>' +
      "</div>";

    document.body.appendChild(modal);

    function closeModal() {
      modal.hidden = true;
      document.body.style.overflow = "";
    }

    modal.addEventListener("click", function (ev) {
      if (ev.target === modal || (ev.target && ev.target.closest && ev.target.closest('[data-role="close-modal"]'))) {
        closeModal();
      }
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !modal.hidden) {
        closeModal();
      }
    });

    modal._closeBundleModal = closeModal;
    return modal;
  }

  function handoffToVietQrModal(orderResp, bundle, modal) {
    const bankInfo = orderResp.bank_info || {};
    const orderPayload = {
      order_id: orderResp.order_id || orderResp.batch_code,
      order_code: orderResp.order_id || orderResp.batch_code,
      batch_code: orderResp.batch_code || orderResp.order_id,
      is_bundle: true,
      amount: Number(orderResp.amount || bundle.promo_price || 0),
      amount_formatted: orderResp.amount_formatted || formatVnd(orderResp.amount || bundle.promo_price || 0),
      qr_url: orderResp.qr_url || "",
      bank_name: orderResp.bank_name || bankInfo.bank_name || "",
      bank_id: orderResp.bank_id || bankInfo.bank_id || bankInfo.bank_bin || "",
      bank_bin: orderResp.bank_bin || bankInfo.bank_bin || bankInfo.bank_id || "",
      account_number: orderResp.account_number || bankInfo.account_number || bankInfo.account_no || "",
      account_name: orderResp.account_name || bankInfo.account_name || "",
      content: orderResp.content || bankInfo.content || orderResp.order_id || orderResp.batch_code || "",
      service_name: bundle.title || "Combo Ưu Đãi DTHub",
      expires_at: orderResp.expires_at,
      expires_at_ms: orderResp.expires_at_ms,
      server_time_ms: orderResp.server_time_ms
    };

    if (typeof global.openPaymentModal === "function" && orderPayload.qr_url) {
      if (modal && typeof modal._closeBundleModal === "function") {
        modal._closeBundleModal();
      }
      global.openPaymentModal(orderPayload);
      return;
    }

    global.dispatchEvent(new CustomEvent("dth:open-payment-modal", { detail: orderPayload }));

    const mainPayModal = document.getElementById("paymentModal");
    if (mainPayModal && mainPayModal.classList.contains("active")) {
      if (modal && typeof modal._closeBundleModal === "function") {
        modal._closeBundleModal();
      }
      return;
    }

    // Fallback inline VietQR card inside bundle modal so checkout always completes cleanly
    const body = modal.querySelector('[data-role="modal-body"]');
    const footer = modal.querySelector('[data-role="modal-footer"]');
    const titleSpan = modal.querySelector("#dthBundleModalTitle span");
    if (titleSpan) titleSpan.textContent = "Thanh Toán Combo #" + orderPayload.order_id;

    const safeQrUrl = (/^https?:\/\//i.test(orderPayload.qr_url) || /^data:image\//i.test(orderPayload.qr_url) || (orderPayload.qr_url.startsWith("/") && !orderPayload.qr_url.startsWith("//")))
      ? orderPayload.qr_url
      : "";
    body.innerHTML =
      '<div class="dth-bundle-qr-fallback">' +
        (safeQrUrl
          ? '<img src="' + escapeHtml(safeQrUrl) + '" alt="Mã VietQR thanh toán Combo">'
          : "") +
        "<div><strong>Mã Combo:</strong> <code>" + escapeHtml(orderPayload.order_id) + "</code></div>" +
        "<div><strong>Số tiền:</strong> <strong class=\"dth-bundle-promo-price\">" + escapeHtml(orderPayload.amount_formatted) + "</strong></div>" +
        (orderPayload.account_number
          ? "<div><strong>STK:</strong> <code>" + escapeHtml(orderPayload.account_number) + "</code> · <strong>ND:</strong> <code>" + escapeHtml(orderPayload.content) + "</code></div>"
          : "") +
      "</div>";

    footer.innerHTML =
      '<a class="dth-bundle-order-btn" href="/track/' + encodeURIComponent(orderPayload.order_id) + '" style="text-decoration:none;">' +
        '<i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i> <span>Theo dõi đơn Combo</span>' +
      "</a>";
  }

  function openBundleModal(bundle) {
    if (!bundle) return;
    const modal = ensureBundleModal();
    const titleSpan = modal.querySelector("#dthBundleModalTitle span");
    const body = modal.querySelector('[data-role="modal-body"]');
    const footer = modal.querySelector('[data-role="modal-footer"]');

    if (titleSpan) titleSpan.textContent = bundle.title || "Đặt Combo Ưu Đãi";

    const items = Array.isArray(bundle.items) ? bundle.items : [];
    const savedZalo = guessSavedZalo();

    let fieldsHtml =
      '<div class="dth-bundle-pricing" style="padding-top:0;border-top:none;">' +
        '<div class="dth-bundle-price-group">' +
          '<span class="dth-bundle-promo-price">' + escapeHtml(bundle.promo_price_formatted || formatVnd(bundle.promo_price)) + "</span>" +
          (Number(bundle.original_price) > Number(bundle.promo_price)
            ? '<span class="dth-bundle-orig-price">' + escapeHtml(bundle.original_price_formatted || formatVnd(bundle.original_price)) + "</span>"
            : "") +
        "</div>" +
        (Number(bundle.discount_pct || bundle.savings_pct || 0) > 0
          ? '<span class="dth-bundle-save-badge"><i class="fa-solid fa-tag" aria-hidden="true"></i> -' + escapeHtml(bundle.discount_pct || bundle.savings_pct) + "%</span>"
          : "") +
      "</div>" +
      '<div class="dth-bundle-field">' +
        '<label class="dth-bundle-label" for="dthBundleZaloInput">Số Zalo liên hệ (bắt buộc)</label>' +
        '<input type="tel" id="dthBundleZaloInput" class="dth-bundle-input" inputmode="numeric" maxlength="12" placeholder="VD: 0912345678" value="' + escapeHtml(savedZalo) + '" required>' +
      "</div>";

    items.forEach(function (item, idx) {
      const meta = targetFieldMeta(item, idx);
      const inputId = "dthBundleTarget_" + idx;
      fieldsHtml +=
        '<div class="dth-bundle-field">' +
          '<label class="dth-bundle-label" for="' + inputId + '">' + escapeHtml(meta.label) + "</label>" +
          '<input type="text" id="' + inputId + '" class="dth-bundle-input" data-item-index="' + idx + '" data-service-type="' + escapeHtml(item.service_type || "") + '" data-package-id="' + escapeHtml(item.package_id || "") + '" placeholder="' + escapeHtml(meta.placeholder) + '"' + (meta.required ? " required" : "") + ">" +
        "</div>";
    });

    fieldsHtml += '<div class="dth-bundle-error" data-role="bundle-error" hidden role="alert"></div>';
    body.innerHTML = fieldsHtml;

    footer.innerHTML =
      '<button type="button" class="dth-clipboard-btn-ghost" data-role="close-modal">Hủy</button>' +
      '<button type="button" class="dth-bundle-order-btn" data-role="submit-bundle" style="width:auto;min-width:170px;">' +
        '<i class="fa-solid fa-qrcode" aria-hidden="true"></i> <span>Tạo VietQR Thanh Toán</span>' +
      "</button>";

    const errBox = body.querySelector('[data-role="bundle-error"]');
    const submitBtn = footer.querySelector('[data-role="submit-bundle"]');
    const zaloInput = body.querySelector("#dthBundleZaloInput");

    function showErr(msg) {
      errBox.textContent = msg;
      errBox.hidden = false;
    }

    submitBtn.addEventListener("click", function () {
      errBox.hidden = true;
      const rawZalo = String(zaloInput ? zaloInput.value : "").replace(/[\s.-]+/g, "");
      if (!ZALO_VN_RE.test(rawZalo)) {
        showErr("Vui lòng nhập SĐT Zalo Việt Nam hợp lệ (10 chữ số, bắt đầu 03/05/07/08/09).");
        if (zaloInput) zaloInput.focus();
        return;
      }

      const targetsMap = {};
      const targetInputs = body.querySelectorAll("input[data-item-index]");
      for (let i = 0; i < targetInputs.length; i += 1) {
        const inp = targetInputs[i];
        const idx = inp.getAttribute("data-item-index");
        const st = inp.getAttribute("data-service-type") || "";
        const val = String(inp.value || "").trim();
        if (inp.required && !val) {
          showErr("Vui lòng nhập đầy đủ mục tiêu (Link / UID / Username) cho từng dịch vụ trong Combo.");
          inp.focus();
          return;
        }
        targetsMap[String(idx)] = val;
        if (st && !targetsMap[st]) {
          targetsMap[st] = val;
        }
      }

      submitBtn.disabled = true;
      const prevHtml = submitBtn.innerHTML;
      submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang tạo đơn...</span>';

      fetch("/api/bundles/order", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          bundle_id: bundle.id,
          bundle_slug: bundle.slug,
          zalo: rawZalo,
          targets_map: targetsMap,
          targets: targetsMap,
          ref_code: getActiveRefCode()
        })
      })
        .then(function (resp) {
          return resp.json().catch(function () { return {}; }).then(function (data) {
            return { ok: resp.ok, status: resp.status, data: data };
          });
        })
        .then(function (res) {
          if (!res.ok || !res.data || (!res.data.ok && !res.data.success)) {
            const msg = (res.data && (res.data.msg || res.data.error)) || "Không thể tạo đơn Combo. Vui lòng thử lại.";
            showErr(msg);
            submitBtn.disabled = false;
            submitBtn.innerHTML = prevHtml;
            return;
          }
          try {
            localStorage.setItem("dth_customer_zalo", rawZalo);
          } catch (_) {}
          handoffToVietQrModal(res.data, bundle, modal);
        })
        .catch(function () {
          showErr("Lỗi kết nối máy chủ. Vui lòng thử lại sau giây lát.");
          submitBtn.disabled = false;
          submitBtn.innerHTML = prevHtml;
        });
    });

    modal.hidden = false;
    document.body.style.overflow = "hidden";
    setTimeout(function () {
      try {
        if (!savedZalo && zaloInput) zaloInput.focus();
      } catch (_) {}
    }, 50);
  }

  function renderTrendingInto(containerEl, payload, options) {
    const opts = options || {};
    const items = Array.isArray(payload && payload.items) ? payload.items : [];
    if (items.length === 0 && !opts.showEmpty) {
      containerEl.innerHTML = "";
      return;
    }

    const winLabel = payload && payload.window === "24h" ? "24 giờ qua" : "7 ngày qua";
    const shownItems = items.slice(0, 5);
    const topCount = shownItems.length > 0 && shownItems.length < 5 ? shownItems.length : 5;

    const section = document.createElement("section");
    section.className = "dth-trending-section";
    section.setAttribute("aria-label", "Top " + topCount + " gói dịch vụ bán chạy nhất");

    section.innerHTML =
      '<div class="dth-boost-header">' +
        '<div class="dth-boost-title-wrap">' +
          '<h3 class="dth-boost-heading"><i class="fa-solid fa-fire-flame-curved" aria-hidden="true"></i> Top ' + topCount + ' Gói Đang Cháy Hàng</h3>' +
          '<span class="dth-boost-window-badge"><i class="fa-regular fa-clock" aria-hidden="true"></i> ' + escapeHtml(winLabel) + "</span>" +
        "</div>" +
        '<p class="dth-boost-subtitle">Thống kê từ đơn chốt thực tế — bấm 1 chạm nhảy thẳng sang gói tương ứng.</p>' +
      "</div>";

    if (shownItems.length === 0) {
      const empty = document.createElement("p");
      empty.className = "dth-boost-subtitle";
      empty.textContent = "Đang cập nhật dữ liệu xu hướng mới nhất.";
      section.appendChild(empty);
      containerEl.innerHTML = "";
      containerEl.appendChild(section);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "dth-trending-grid";

    shownItems.forEach(function (item, idx) {
      const rank = Number(item.rank || idx + 1);
      const countNum = Number(item.order_count || 0);
      const countText = countNum > 0 ? escapeHtml(countNum) + " đơn" : "Đề xuất";
      const card = document.createElement("button");
      card.type = "button";
      card.className = "dth-trending-card";
      card.setAttribute("data-rank", String(rank));
      card.setAttribute("data-target-tab", String(item.target_tab || ""));
      card.innerHTML =
        '<div class="dth-trending-card-top">' +
          '<span class="dth-trending-rank rank-' + rank + '">#' + rank + "</span>" +
          '<span class="dth-trending-orders"><i class="' + serviceIconClass(item.service_type, item.platform) + '" aria-hidden="true"></i> ' + countText + "</span>" +
        "</div>" +
        '<div class="dth-trending-name">' + escapeHtml(item.package_name || "Gói phổ biến") + "</div>" +
        '<div class="dth-trending-footer">' +
          '<span class="dth-trending-price">' + escapeHtml(item.sample_price_formatted || formatVnd(item.sample_price)) + "</span>" +
          '<span class="dth-trending-go">Chọn <i class="fa-solid fa-chevron-right" aria-hidden="true"></i></span>' +
        "</div>";

      card.addEventListener("click", function () {
        activateTabAndPackage(item);
      });
      grid.appendChild(card);
    });

    section.appendChild(grid);
    containerEl.innerHTML = "";
    containerEl.appendChild(section);
  }

  function renderBundlesInto(containerEl, payload, options) {
    const opts = options || {};
    const bundles = Array.isArray(payload && (payload.bundles || payload.items))
      ? (payload.bundles || payload.items)
      : [];
    if (bundles.length === 0 && !opts.showEmpty) {
      containerEl.innerHTML = "";
      return;
    }

    const section = document.createElement("section");
    section.className = "dth-bundles-section";
    section.setAttribute("aria-label", "Combo ưu đãi tiết kiệm");

    section.innerHTML =
      '<div class="dth-boost-header">' +
        '<div class="dth-boost-title-wrap">' +
          '<h3 class="dth-boost-heading"><i class="fa-solid fa-layer-group" aria-hidden="true"></i> Combo Ưu Đãi Tiết Kiệm</h3>' +
        "</div>" +
        '<p class="dth-boost-subtitle">Ghép nhiều dịch vụ thanh toán 1 mã VietQR duy nhất — tự động trả hàng đồng bộ.</p>' +
      "</div>";

    if (bundles.length === 0) {
      const empty = document.createElement("p");
      empty.className = "dth-boost-subtitle";
      empty.textContent = "Hiện chưa có gói Combo nào đang mở bán.";
      section.appendChild(empty);
      containerEl.innerHTML = "";
      containerEl.appendChild(section);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "dth-bundles-grid";

    bundles.forEach(function (bundle) {
      const card = document.createElement("article");
      card.className = "dth-bundle-card";

      const discPct = Number(bundle.discount_pct || bundle.savings_pct || 0);
      const itemsHtml = (Array.isArray(bundle.items) ? bundle.items : [])
        .map(function (it) {
          const qty = Number(it.quantity || 0);
          return (
            '<li class="dth-bundle-item-row">' +
              '<span class="dth-bundle-item-name"><i class="' + serviceIconClass(it.service_type, it.platform) + '" aria-hidden="true"></i> ' + escapeHtml(it.package_name || "Dịch vụ") + "</span>" +
              (qty > 0 ? '<span class="dth-bundle-item-qty">×' + qty.toLocaleString("vi-VN") + "</span>" : "") +
            "</li>"
          );
        })
        .join("");

      card.innerHTML =
        "<div>" +
          '<div class="dth-bundle-top">' +
            '<h4 class="dth-bundle-title">' + escapeHtml(bundle.title || "Combo Ưu Đãi") + "</h4>" +
            (discPct > 0
              ? '<span class="dth-bundle-save-badge"><i class="fa-solid fa-tag" aria-hidden="true"></i> -' + discPct + "%</span>"
              : "") +
          "</div>" +
          (bundle.description ? '<p class="dth-bundle-desc">' + escapeHtml(bundle.description) + "</p>" : "") +
        "</div>" +
        '<ul class="dth-bundle-items">' + itemsHtml + "</ul>" +
        "<div>" +
          '<div class="dth-bundle-pricing">' +
            '<div class="dth-bundle-price-group">' +
              '<span class="dth-bundle-promo-price">' + escapeHtml(bundle.promo_price_formatted || formatVnd(bundle.promo_price)) + "</span>" +
              (Number(bundle.original_price) > Number(bundle.promo_price)
                ? '<span class="dth-bundle-orig-price">' + escapeHtml(bundle.original_price_formatted || formatVnd(bundle.original_price)) + "</span>"
                : "") +
            "</div>" +
          "</div>" +
          '<button type="button" class="dth-bundle-order-btn" style="margin-top:10px;">' +
            '<i class="fa-solid fa-bolt" aria-hidden="true"></i> <span>Đặt Combo Ngay</span>' +
          "</button>" +
        "</div>";

      const btn = card.querySelector(".dth-bundle-order-btn");
      btn.addEventListener("click", function () {
        openBundleModal(bundle);
      });
      grid.appendChild(card);
    });

    section.appendChild(grid);
    containerEl.innerHTML = "";
    containerEl.appendChild(section);
  }

  const HOME_FEED_CACHE_KEY = "dth_home_feed_v1";
  const HOME_FEED_CACHE_TS_KEY = "dth_home_feed_ts";
  const HOME_FEED_CACHE_TTL_MS = 60000;
  let gHomeFeedMem = null;
  let gHomeFeedMemTs = 0;
  let gHomeFeedInFlight = null;

  function getCachedHomeFeed() {
    const now = Date.now();
    if (gHomeFeedMem && gHomeFeedMemTs > 0 && (now - gHomeFeedMemTs) < HOME_FEED_CACHE_TTL_MS) {
      return gHomeFeedMem;
    }
    try {
      const ts = Number(sessionStorage.getItem(HOME_FEED_CACHE_TS_KEY) || 0);
      if (Number.isFinite(ts) && ts > 0 && (now - ts) < HOME_FEED_CACHE_TTL_MS) {
        const raw = sessionStorage.getItem(HOME_FEED_CACHE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && (parsed.ok || parsed.success)) {
            gHomeFeedMem = parsed;
            gHomeFeedMemTs = ts;
            return parsed;
          }
        }
      }
    } catch (_) {}
    return null;
  }

  function persistHomeFeedCache(data) {
    if (!data || (!data.ok && !data.success)) return;
    const now = Date.now();
    gHomeFeedMem = data;
    gHomeFeedMemTs = now;
    try {
      sessionStorage.setItem(HOME_FEED_CACHE_KEY, JSON.stringify(data));
      sessionStorage.setItem(HOME_FEED_CACHE_TS_KEY, String(now));
      const rhItems = data.recent_history && Array.isArray(data.recent_history.items) ? data.recent_history.items : null;
      if (rhItems && rhItems.length > 0) {
        sessionStorage.setItem("dth_recent_history_items", JSON.stringify(rhItems));
        sessionStorage.setItem("dth_recent_history_ts", String(now));
      }
    } catch (_) {}
  }

  function fetchHomeFeed() {
    const cached = getCachedHomeFeed();
    if (cached) return Promise.resolve(cached);
    if (gHomeFeedInFlight) return gHomeFeedInFlight;

    gHomeFeedInFlight = fetch("/api/public/home-feed", { credentials: "omit" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (data && (data.ok || data.success)) {
          persistHomeFeedCache(data);
          return data;
        }
        return null;
      })
      .catch(function () { return null; })
      .finally(function () {
        gHomeFeedInFlight = null;
      });
    return gHomeFeedInFlight;
  }

  function mountTrending(containerElOrSel, options) {
    const containerEl = resolveElement(containerElOrSel);
    if (!containerEl) return Promise.resolve(null);
    const cachedFeed = getCachedHomeFeed();
    if (cachedFeed && cachedFeed.trending_packages) {
      renderTrendingInto(containerEl, cachedFeed.trending_packages, options);
      return Promise.resolve(cachedFeed.trending_packages);
    }
    return fetch("/api/public/trending-packages", { credentials: "omit" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (data && (data.ok || data.success)) {
          renderTrendingInto(containerEl, data, options);
        }
        return data;
      })
      .catch(function () { return null; });
  }

  function mountBundles(containerElOrSel, options) {
    const containerEl = resolveElement(containerElOrSel);
    if (!containerEl) return Promise.resolve(null);
    const cachedFeed = getCachedHomeFeed();
    if (cachedFeed && cachedFeed.bundles) {
      renderBundlesInto(containerEl, cachedFeed.bundles, options);
      return Promise.resolve(cachedFeed.bundles);
    }
    return fetch("/api/public/bundles", { credentials: "omit" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (data && (data.ok || data.success)) {
          renderBundlesInto(containerEl, data, options);
        }
        return data;
      })
      .catch(function () { return null; });
  }

  function mountAll(cfg) {
    const c = cfg || {};
    const trendEl = c.trendingContainer ? resolveElement(c.trendingContainer) : null;
    const bundleEl = c.bundlesContainer ? resolveElement(c.bundlesContainer) : null;
    if (!trendEl && !bundleEl) return Promise.resolve([]);

    return fetchHomeFeed().then(function (feed) {
      const results = [];
      if (trendEl) {
        if (feed && feed.trending_packages && (feed.trending_packages.ok || feed.trending_packages.success)) {
          renderTrendingInto(trendEl, feed.trending_packages, c.trendingOptions);
          results.push(feed.trending_packages);
        } else {
          results.push(mountTrending(trendEl, c.trendingOptions));
        }
      }
      if (bundleEl) {
        if (feed && feed.bundles && (feed.bundles.ok || feed.bundles.success)) {
          renderBundlesInto(bundleEl, feed.bundles, c.bundlesOptions);
          results.push(feed.bundles);
        } else {
          results.push(mountBundles(bundleEl, c.bundlesOptions));
        }
      }
      return Promise.all(results);
    });
  }

  global.DthHomeFeed = {
    fetchHomeFeed: fetchHomeFeed,
    getCachedHomeFeed: getCachedHomeFeed
  };

  global.DthTrendingPackages = {
    mountTrending: mountTrending,
    mountBundles: mountBundles,
    mountAll: mountAll,
    fetchHomeFeed: fetchHomeFeed,
    openBundleModal: openBundleModal,
    renderTrendingInto: renderTrendingInto,
    renderBundlesInto: renderBundlesInto
  };
})(window);
