/**
 * Phase 19 (Batch C — Track 3): Admin Telegram Broadcast Console Controller
 * Drives /admin/telegram-broadcast: KPIs, 3 quick templates, XSS-safe Telegram HTML preview,
 * Admin test send, auto-chaining safe batch runner (25/batch), pause/resume, and campaign history.
 */
(function () {
  "use strict";

  const C = window.AdminCore || {};
  const escapeHtml = C.escapeHtml || function (s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  };
  const showToast = C.showToast || function (msg) { console.log(msg); };
  const adminFetch = C.adminFetch || async function (url, opts) {
    if (window.adminFetch) return window.adminFetch(url, opts);
    if (["POST", "PUT", "PATCH", "DELETE"].includes(String((opts || {}).method || "GET").toUpperCase())) {
      throw new Error("Hãy tải lại trang quản trị để xác thực yêu cầu.");
    }
    const reqOpts = Object.assign({ credentials: "include" }, opts || {});
    const headers = new Headers(reqOpts.headers || {});
    if (!headers.has("X-Requested-With")) headers.set("X-Requested-With", "XMLHttpRequest");
    if (typeof reqOpts.body === "string" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    try {
      const tok = (window.sessionStorage && window.sessionStorage.getItem("dth_admin_token")) || "";
      if (tok && !headers.has("X-Admin-Token")) headers.set("X-Admin-Token", tok);
    } catch (_) {}
    reqOpts.headers = headers;
    const res = await fetch(url, reqOpts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || data.msg || data.message || ("HTTP " + res.status));
    return data;
  };

  let gTemplates = [];
  let gCampaigns = [];
  let gAudienceStats = {};
  let gActiveCampaignId = null;
  let gAutoLoopRunning = false;
  let gPauseRequested = false;
  let gOverviewPromise = null;
  let gOverviewLastTs = 0;

  function isSafeHttpUrl(raw) {
    const val = String(raw || "").trim();
    if (!val) return false;
    try {
      const u = new URL(val);
      return (u.protocol === "http:" || u.protocol === "https:") && Boolean(u.hostname);
    } catch (_) {
      return false;
    }
  }

  /**
   * XSS-safe Telegram HTML subset previewer.
   * Escapes ALL HTML first, then restores ONLY safe Telegram tags (b, strong, i, em, u, s, code, pre, safe https a).
   */
  function renderSafeTelegramPreviewHtml(rawText) {
    const src = String(rawText || "");
    if (!src.trim()) {
      return "Nhập nội dung bên trái để xem trước tin nhắn Telegram trực tiếp...";
    }
    let safe = escapeHtml(src);

    // Restore safe simple paired tags
    const simpleTags = ["b", "strong", "i", "em", "u", "s", "code", "pre"];
    simpleTags.forEach(function (tag) {
      const openRe = new RegExp("&lt;" + tag + "&gt;", "gi");
      const closeRe = new RegExp("&lt;\\/" + tag + "&gt;", "gi");
      safe = safe.replace(openRe, "<" + tag + ">").replace(closeRe, "</" + tag + ">");
    });

    // Restore safe <a href="https://...">label</a>
    safe = safe.replace(
      /&lt;a\s+href=(?:&quot;|&#39;)(https?:\/\/[^&"'\s<>]+)(?:&quot;|&#39;)&gt;([\s\S]*?)&lt;\/a&gt;/gi,
      function (_m, url, label) {
        if (!isSafeHttpUrl(url)) return label;
        return '<a href="' + escapeHtml(url) + '" target="_blank" rel="noopener noreferrer">' + label + "</a>";
      }
    );
    return safe;
  }

  function statusBadgeHtml(rawStatus) {
    const st = String(rawStatus || "DRAFT").toUpperCase();
    if (st === "COMPLETED") return '<span class="admin-status-pill status-completed">HOÀN TẤT</span>';
    if (st === "RUNNING" || st === "SENDING") return '<span class="admin-status-pill status-processing">ĐANG PHÁT</span>';
    if (st === "PARTIAL" || st === "PAUSED") return '<span class="admin-status-pill status-pending">' + (st === "PAUSED" ? "TẠM DỪNG" : "ĐANG DỞ") + "</span>";
    if (st === "CANCELLED") return '<span class="admin-status-pill status-failed">ĐÃ HỦY</span>';
    if (st === "READY") return '<span class="admin-status-pill status-processing">SẴN SÀNG</span>';
    return '<span class="admin-badge">' + escapeHtml(st) + "</span>";
  }

  function segmentLabel(seg) {
    if (seg === "with_zalo") return "Có SĐT Zalo";
    return "Tất cả đang nhận";
  }

  function getComposerPayload() {
    return {
      title: String(document.getElementById("tgBcTitle")?.value || "").trim(),
      target_segment: String(document.getElementById("tgBcSegment")?.value || "all_active").trim(),
      photo_url: String(document.getElementById("tgBcPhotoUrl")?.value || "").trim(),
      message_html: String(document.getElementById("tgBcMessageHtml")?.value || "").trim(),
      cta_label: String(document.getElementById("tgBcCtaLabel")?.value || "").trim(),
      cta_url: String(document.getElementById("tgBcCtaUrl")?.value || "").trim(),
    };
  }

  function updateLivePreview() {
    const p = getComposerPayload();
    const photoEl = document.getElementById("tgBcPreviewPhoto");
    const bodyEl = document.getElementById("tgBcPreviewBody");
    const ctaEl = document.getElementById("tgBcPreviewCta");
    const ctaTextEl = document.getElementById("tgBcPreviewCtaText");

    if (photoEl) {
      if (isSafeHttpUrl(p.photo_url)) {
        photoEl.src = p.photo_url;
        photoEl.hidden = false;
      } else {
        photoEl.hidden = true;
        photoEl.removeAttribute("src");
      }
    }

    if (bodyEl) {
      bodyEl.innerHTML = renderSafeTelegramPreviewHtml(p.message_html);
    }

    if (ctaEl && ctaTextEl) {
      if (p.cta_label && isSafeHttpUrl(p.cta_url)) {
        ctaTextEl.textContent = p.cta_label;
        ctaEl.hidden = false;
      } else {
        ctaEl.hidden = true;
      }
    }
  }

  function renderBotBanner(botStatus) {
    const st = botStatus || {};
    const banner = document.getElementById("tgBcBotBanner");
    const textEl = document.getElementById("tgBcBotStatusText");
    const ready = Boolean(st.has_token);
    const botHandle = "@" + String(st.bot_username || "huonglyai_bot").replace(/^@/, "");

    const handleEl = document.getElementById("tgBcQuickBotHandle");
    if (handleEl) handleEl.textContent = botHandle;

    const previewNameEl = document.getElementById("tgBcPreviewBotName");
    if (previewNameEl) previewNameEl.textContent = botHandle;

    const tokenHintEl = document.getElementById("tgBcTokenHint");
    if (tokenHintEl) {
      if (st.token_masked) {
        const srcLbl = st.token_source === "db" ? "CSDL Setting" : "Env CUSTOMER_TELEGRAM_BOT_TOKEN";
        tokenHintEl.textContent = "Token hiện tại: " + st.token_masked + " (nguồn: " + srcLbl + ")";
      } else {
        tokenHintEl.textContent = "Chưa có Token — hãy dán Bot Token của @huonglyai_bot vào ô trên rồi bấm nối Webhook.";
      }
    }

    const whInput = document.getElementById("tgBcWebhookUrlInput");
    if (whInput && (st.expected_url || st.webhook_url)) {
      whInput.value = st.expected_url || st.webhook_url;
    }

    const syncBadge = document.getElementById("tgBcSyncBadge");
    const syncBox = document.getElementById("tgBcSyncResultBox");
    const whInfo = (st.webhook_info && typeof st.webhook_info === "object") ? st.webhook_info : {};
    const actualUrl = String(st.webhook_url || whInfo.url || "").trim();
    const expectedUrl = String(st.expected_url || "https://dth206.vercel.app/api/telegram/customer-webhook").trim();
    const lastErr = String(st.last_error_message || whInfo.last_error_message || "").trim();
    const connected = Boolean(ready && actualUrl);

    if (syncBadge) {
      syncBadge.className = "badge-status " + (connected ? "badge-green" : (ready ? "badge-yellow" : "badge-red"));
      syncBadge.textContent = connected ? ("Đã kết nối " + botHandle) : (ready ? "Có Token • Chưa nối Webhook" : "Chưa cấu hình");
    }

    if (syncBox) {
      syncBox.classList.remove("is-ok", "is-err");
      if (connected) {
        syncBox.classList.add(lastErr ? "is-err" : "is-ok");
        const urlLabel = actualUrl === expectedUrl ? "URL chuẩn" : ("URL: " + actualUrl);
        const errLabel = lastErr || "Không có";
        syncBox.innerHTML =
          '<i class="fa-solid ' + (lastErr ? "fa-triangle-exclamation" : "fa-circle-check") + '" aria-hidden="true"></i> ' +
          "<span>Đã kết nối <strong>" + escapeHtml(botHandle) + "</strong> &bull; " + escapeHtml(urlLabel) + " &bull; Lỗi gần nhất: " + escapeHtml(errLabel) + "</span>";
      } else if (ready) {
        syncBox.innerHTML =
          '<i class="fa-solid fa-plug" aria-hidden="true"></i> ' +
          "<span>Đã phát hiện Token cho <strong>" + escapeHtml(botHandle) + "</strong>. Nhấn nút bên phải để nối Webhook tự động.</span>";
      }
    }

    if (!banner || !textEl) return;
    banner.classList.toggle("is-ready", ready);
    banner.classList.toggle("is-warn", !ready);
    if (ready) {
      textEl.textContent = "Bot khách " + botHandle + " đã sẵn sàng phát thông báo (Webhook: " + (st.webhook_path || "/api/telegram/customer-webhook") + ").";
    } else {
      textEl.textContent = "Chưa có Token cho " + botHandle + " — nhập Token ở khung trên hoặc khai báo CUSTOMER_TELEGRAM_BOT_TOKEN.";
    }
  }

  function renderAudienceStats(stats) {
    gAudienceStats = stats || {};
    const setNum = function (id, val) {
      const el = document.getElementById(id);
      if (el) el.textContent = Number(val || 0).toLocaleString("vi-VN");
    };
    setNum("tgBcStatReachable", stats.active_reachable);
    setNum("tgBcStatTotal", stats.total_subscribers);
    setNum("tgBcStatMuted", stats.muted_count);
    setNum("tgBcStatBlocked", stats.blocked_count);
    const zaloEl = document.getElementById("tgBcStatWithZalo");
    if (zaloEl) {
      zaloEl.textContent = "Có SĐT Zalo: " + Number(stats.with_zalo_count || 0).toLocaleString("vi-VN");
    }
  }

  function renderTemplates(templates) {
    gTemplates = Array.isArray(templates) ? templates : [];
    const bar = document.getElementById("tgBcTemplateBar");
    if (!bar) return;
    bar.innerHTML = '<span class="tgbc-template-label"><i class="fa-solid fa-bolt" aria-hidden="true"></i> Mẫu nhanh:</span>';

    gTemplates.forEach(function (tpl) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tgbc-tpl-btn";
      btn.setAttribute("data-tpl-key", tpl.key || "");
      btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> <span>' + escapeHtml(tpl.label || tpl.title || tpl.key) + "</span>";
      btn.addEventListener("click", function () {
        const titleEl = document.getElementById("tgBcTitle");
        const msgEl = document.getElementById("tgBcMessageHtml");
        const photoEl = document.getElementById("tgBcPhotoUrl");
        const ctaLblEl = document.getElementById("tgBcCtaLabel");
        const ctaUrlEl = document.getElementById("tgBcCtaUrl");
        if (titleEl) titleEl.value = tpl.title || tpl.label || "";
        if (msgEl) msgEl.value = tpl.message_html || "";
        if (photoEl && tpl.photo_url !== undefined) photoEl.value = tpl.photo_url || "";
        if (ctaLblEl) ctaLblEl.value = tpl.cta_label || "";
        if (ctaUrlEl) ctaUrlEl.value = tpl.cta_url || "";
        updateLivePreview();
        showToast("Đã nạp mẫu \"" + (tpl.label || tpl.title) + "\".", "info");
      });
      bar.appendChild(btn);
    });
  }

  function renderProgressCard(campaign, extraState) {
    const card = document.getElementById("tgBcProgressCard");
    if (!card || !campaign) return;
    card.hidden = false;

    const total = Math.max(0, Number(campaign.total_targets || 0));
    const sent = Math.max(0, Number(campaign.sent_count || 0));
    const blocked = Math.max(0, Number(campaign.blocked_count || 0));
    const failed = Math.max(0, Number(campaign.failed_count || 0));
    const done = sent + blocked + failed;
    const remaining = extraState && extraState.remaining_count !== undefined
      ? Math.max(0, Number(extraState.remaining_count))
      : Math.max(0, total - done);
    const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : (campaign.status === "COMPLETED" ? 100 : 0);

    const titleEl = document.getElementById("tgBcProgressTitle");
    if (titleEl) {
      titleEl.innerHTML =
        '<i class="fa-solid fa-tower-broadcast text-cyan" aria-hidden="true"></i> Chiến dịch #' + escapeHtml(campaign.id) + ": " + escapeHtml(campaign.title || "");
    }
    const setTxt = function (id, val) { const el = document.getElementById(id); if (el) el.textContent = val; };
    setTxt("tgBcProgTotal", total.toLocaleString("vi-VN"));
    setTxt("tgBcProgSent", sent.toLocaleString("vi-VN"));
    setTxt("tgBcProgBlocked", blocked.toLocaleString("vi-VN"));
    setTxt("tgBcProgFailed", failed.toLocaleString("vi-VN"));
    setTxt("tgBcProgRemain", remaining.toLocaleString("vi-VN"));

    const fill = document.getElementById("tgBcProgressFill");
    if (fill) fill.style.width = pct + "%";

    const st = String(campaign.status || "").toUpperCase();
    const pill = document.getElementById("tgBcProgressStatusPill");
    if (pill) {
      pill.className = "admin-status-pill " + (
        st === "COMPLETED" ? "status-completed"
          : st === "CANCELLED" ? "status-failed"
            : (st === "PAUSED" || st === "PARTIAL") ? "status-pending" : "status-processing"
      );
      pill.textContent = st === "COMPLETED" ? "HOÀN TẤT" : st === "CANCELLED" ? "ĐÃ HỦY" : gAutoLoopRunning ? "ĐANG PHÁT..." : (st === "PAUSED" ? "TẠM DỪNG" : "CHỜ NỐI LÔ");
    }

    const sub = document.getElementById("tgBcProgressSubtitle");
    if (sub && extraState && extraState.subtitle) {
      sub.textContent = extraState.subtitle;
    }

    const btnPause = document.getElementById("btnTgBcPauseLoop");
    const btnResume = document.getElementById("btnTgBcResumeBatch");
    const btnCancel = document.getElementById("btnTgBcCancelActive");
    const isFinished = st === "COMPLETED" || st === "CANCELLED";
    if (btnPause) btnPause.hidden = !gAutoLoopRunning;
    if (btnResume) btnResume.hidden = gAutoLoopRunning || isFinished || remaining <= 0;
    if (btnCancel) btnCancel.hidden = isFinished;
  }

  function renderCampaignsTable(campaigns) {
    gCampaigns = Array.isArray(campaigns) ? campaigns : [];
    const tbody = document.getElementById("tgBcCampaignsBody");
    if (!tbody) return;
    if (gCampaigns.length === 0) {
      tbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted">Chưa có chiến dịch phát tin nào.</td></tr>';
      return;
    }

    tbody.innerHTML = gCampaigns
      .map(function (c) {
        const st = String(c.status || "DRAFT").toUpperCase();
        const total = Number(c.total_targets || 0);
        const sent = Number(c.sent_count || 0);
        const blocked = Number(c.blocked_count || 0);
        const failed = Number(c.failed_count || 0);
        const canSend = st === "READY" || st === "PARTIAL" || st === "PAUSED" || st === "DRAFT";
        const canCancel = st !== "COMPLETED" && st !== "CANCELLED";
        const ts = c.created_at || (c.created_at_iso && C.formatTimeVN ? C.formatTimeVN(c.created_at_iso) : "—");

        return (
          '<tr data-campaign-id="' + escapeHtml(c.id) + '">' +
            '<td class="col-nowrap" data-label="ID"><code>#' + escapeHtml(c.id) + "</code></td>" +
            '<td data-label="Chiến Dịch"><strong>' + escapeHtml(c.title || "Chiến dịch") + "</strong>" +
              (c.cta_label ? '<div><small class="text-muted">CTA: ' + escapeHtml(c.cta_label) + "</small></div>" : "") +
            "</td>" +
            '<td class="col-nowrap" data-label="Phân Khúc"><span class="admin-badge">' + escapeHtml(segmentLabel(c.target_segment)) + "</span></td>" +
            '<td class="col-nowrap" data-label="Tiến Độ"><strong class="text-emerald">' + sent + "</strong> / " + total +
              (blocked > 0 || failed > 0 ? '<div><small class="text-muted">Chặn: ' + blocked + " · Lỗi: " + failed + "</small></div>" : "") +
            "</td>" +
            '<td class="col-nowrap" data-label="Trạng Thái">' + statusBadgeHtml(st) + "</td>" +
            '<td class="col-nowrap" data-label="Thời Gian"><small>' + escapeHtml(ts) + "</small></td>" +
            '<td class="col-nowrap action-buttons-cell" data-label="Thao Tác">' +
              '<div class="action-buttons-cell">' +
                '<button type="button" class="btn-sm btn-secondary" data-action="test-campaign" data-cid="' + escapeHtml(c.id) + '" title="Gửi thử tới Telegram Admin"><i class="fa-solid fa-flask" aria-hidden="true"></i> Thử</button>' +
                (canSend
                  ? '<button type="button" class="btn-sm btn-accept" data-action="send-campaign" data-cid="' + escapeHtml(c.id) + '"><i class="fa-solid fa-play" aria-hidden="true"></i> ' + (st === "PARTIAL" || st === "PAUSED" ? "Gửi Tiếp" : "Phát Tin") + "</button>"
                  : "") +
                (canCancel
                  ? '<button type="button" class="btn-sm btn-delete" data-action="cancel-campaign" data-cid="' + escapeHtml(c.id) + '"><i class="fa-solid fa-xmark" aria-hidden="true"></i> Hủy</button>'
                  : "") +
              "</div>" +
            "</td>" +
          "</tr>"
        );
      })
      .join("");
  }

  function renderSubscribersTable(subs) {
    const tbody = document.getElementById("tgBcSubscribersBody");
    if (!tbody) return;
    const list = Array.isArray(subs) ? subs : [];
    if (list.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">Chưa có khách hàng nào liên kết Customer Telegram Bot.</td></tr>';
      return;
    }

    tbody.innerHTML = list
      .map(function (s) {
        const display = [s.first_name, s.username ? "@" + s.username : ""].filter(Boolean).join(" · ") || "Khách Telegram";
        const badge = s.is_blocked
          ? '<span class="admin-status-pill status-failed">ĐÃ CHẶN BOT</span>'
          : s.is_subscribed
            ? '<span class="admin-status-pill status-completed">ĐANG NHẬN TIN</span>'
            : '<span class="admin-status-pill status-pending">ĐÃ TẮT KM</span>';
        const lastTs = s.last_active_at || (s.last_active_at_iso && C.formatTimeVN ? C.formatTimeVN(s.last_active_at_iso) : "—");
        return (
          "<tr>" +
            '<td class="col-nowrap" data-label="Chat ID"><code>' + escapeHtml(s.chat_id) + "</code></td>" +
            '<td data-label="Khách Hàng"><strong>' + escapeHtml(display) + "</strong></td>" +
            '<td class="col-nowrap" data-label="SĐT Zalo">' + (s.zalo_phone ? escapeHtml(s.zalo_phone) : '<span class="text-dim">—</span>') + "</td>" +
            '<td class="col-nowrap" data-label="Trạng Thái">' + badge + "</td>" +
            '<td class="col-nowrap" data-label="Hoạt Động Cuối"><small>' + escapeHtml(lastTs) + "</small></td>" +
          "</tr>"
        );
      })
      .join("");
  }

  async function loadOverview(silent, force = false) {
    if (gOverviewPromise) return gOverviewPromise;
    if (!force && gOverviewLastTs > 0 && (Date.now() - gOverviewLastTs) < 2000) {
      return null;
    }
    gOverviewPromise = (async () => {
    try {
      const data = await adminFetch("/api/admin/telegram-broadcast/overview");
      gOverviewLastTs = Date.now();
      renderBotBanner(data.bot_status);
      renderAudienceStats(data.audience_stats || {});
      renderTemplates(data.templates || []);
      renderCampaignsTable(data.campaigns || []);
      renderSubscribersTable(data.recent_subscribers || []);
      if (!silent) {
        // Keep progress card synced if an active campaign is tracked
        if (gActiveCampaignId) {
          const found = gCampaigns.find(function (c) { return Number(c.id) === Number(gActiveCampaignId); });
          if (found) renderProgressCard(found);
        }
      }
    } catch (err) {
      if (!silent) showToast(err.message || "Không thể tải dữ liệu Telegram Broadcast.", "error");
    } finally {
      gOverviewPromise = null;
    }
    })();
    return gOverviewPromise;
  }

  async function createCampaignFromComposer() {
    const p = getComposerPayload();
    if (!p.title) {
      showToast("Vui lòng nhập tiêu đề chiến dịch.", "warning");
      document.getElementById("tgBcTitle")?.focus();
      return null;
    }
    if (!p.message_html) {
      showToast("Vui lòng nhập nội dung tin nhắn Telegram.", "warning");
      document.getElementById("tgBcMessageHtml")?.focus();
      return null;
    }
    const res = await adminFetch("/api/admin/telegram-broadcast/campaigns", {
      method: "POST",
      body: JSON.stringify(p),
    });
    showToast(res.msg || "Đã tạo chiến dịch thành công!", "success");
    await loadOverview(true, true);
    return res.campaign || null;
  }

  async function runAutoChainedBatches(campaignId) {
    if (gAutoLoopRunning) {
      showToast("Đang có một chiến dịch phát tin đang chạy.", "warning");
      return;
    }
    gActiveCampaignId = Number(campaignId);
    gAutoLoopRunning = true;
    gPauseRequested = false;

    const existing = gCampaigns.find(function (c) { return Number(c.id) === gActiveCampaignId; });
    if (existing) {
      renderProgressCard(existing, { subtitle: "Đang gửi lô 25 khách hàng..." });
    }

    try {
      while (!gPauseRequested) {
        const res = await adminFetch(
          "/api/admin/telegram-broadcast/campaigns/" + encodeURIComponent(gActiveCampaignId) + "/send-batch",
          {
            method: "POST",
            body: JSON.stringify({ batch_size: 25 }),
          }
        );

        const camp = res.campaign || {
          id: gActiveCampaignId,
          title: existing ? existing.title : ("Chiến dịch #" + gActiveCampaignId),
          total_targets: res.total_targets,
          sent_count: res.sent_count,
          blocked_count: res.blocked_count,
          failed_count: res.failed_count,
          status: res.status,
        };

        if (res.rate_limited) {
          gAutoLoopRunning = false;
          const retrySec = Number(res.retry_after || 5);
          renderProgressCard(camp, {
            remaining_count: res.remaining_count,
            subtitle: "Telegram giới hạn tốc độ (429). Vui lòng đợi " + retrySec + " giây rồi bấm 'Gửi Tiếp Phần Còn Lại'.",
          });
          showToast("Tạm dừng an toàn do giới hạn 429 Telegram (đợi " + retrySec + "s).", "warning");
          await loadOverview(true);
          return;
        }

        if (!res.has_more || Number(res.remaining_count || 0) <= 0 || String(camp.status || "").toUpperCase() === "COMPLETED") {
          gAutoLoopRunning = false;
          renderProgressCard(camp, {
            remaining_count: 0,
            subtitle: "Đã hoàn tất gửi toàn bộ chiến dịch!",
          });
          showToast("Chiến dịch #" + gActiveCampaignId + " hoàn tất! Thành công: " + (camp.sent_count || 0) + ", Chặn Bot: " + (camp.blocked_count || 0) + ".", "success");
          await loadOverview(true);
          return;
        }

        renderProgressCard(camp, {
          remaining_count: res.remaining_count,
          subtitle: "Đã gửi lô xong — tự động nối lô kế tiếp (còn " + res.remaining_count + " khách)...",
        });

        await new Promise(function (resolve) { setTimeout(resolve, 350); });
      }

      // Paused by admin click
      gAutoLoopRunning = false;
      const latest = gCampaigns.find(function (c) { return Number(c.id) === gActiveCampaignId; }) || existing;
      if (latest) {
        renderProgressCard(latest, { subtitle: "Đã tạm dừng nối lô. Bấm 'Gửi Tiếp Phần Còn Lại' khi muốn tiếp tục." });
      }
      showToast("Đã tạm dừng phát lô tiếp theo.", "info");
      await loadOverview(true);
    } catch (err) {
      gAutoLoopRunning = false;
      showToast(err.message || "Lỗi khi phát lô chiến dịch.", "error");
      await loadOverview(true);
    }
  }

  function wrapTextareaSelection(openTag, closeTag) {
    const ta = document.getElementById("tgBcMessageHtml");
    if (!ta) return;
    const start = ta.selectionStart || 0;
    const end = ta.selectionEnd || 0;
    const val = ta.value || "";
    const selected = val.slice(start, end) || "nội dung";
    ta.value = val.slice(0, start) + openTag + selected + closeTag + val.slice(end);
    ta.focus();
    ta.setSelectionRange(start + openTag.length, start + openTag.length + selected.length);
    updateLivePreview();
  }

  async function syncCustomerWebhook() {
    const btn = document.getElementById("btnTgBcSyncWebhook");
    const tokenInput = document.getElementById("tgBcBotTokenInput");
    const syncBox = document.getElementById("tgBcSyncResultBox");
    const syncBadge = document.getElementById("tgBcSyncBadge");
    if (!btn) return;

    const rawToken = String(tokenInput?.value || "").trim();
    const origHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang nối Webhook &amp; kiểm tra...</span>';

    try {
      const res = await adminFetch("/api/admin/telegram-broadcast/sync-webhook", {
        method: "POST",
        body: JSON.stringify({ bot_token: rawToken }),
      });
      if (tokenInput && rawToken) tokenInput.value = "";
      if (syncBox) {
        syncBox.classList.remove("is-err");
        syncBox.classList.add("is-ok");
        syncBox.innerHTML =
          '<i class="fa-solid fa-circle-check" aria-hidden="true"></i> ' +
          "<span>" + escapeHtml(res.status_text || res.msg || "Đã kết nối Webhook thành công!") + "</span>";
      }
      if (syncBadge) {
        syncBadge.className = "badge-status badge-green";
        syncBadge.textContent = "Đã kết nối @" + String(res.bot_username || "huonglyai_bot").replace(/^@/, "");
      }
      showToast(res.status_text || res.msg || "Đã nối Webhook thành công!", "success");
      await loadOverview(true);
    } catch (err) {
      if (syncBox) {
        syncBox.classList.remove("is-ok");
        syncBox.classList.add("is-err");
        syncBox.innerHTML =
          '<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ' +
          "<span>" + escapeHtml(err.message || "Không thể kết nối Webhook.") + "</span>";
      }
      showToast(err.message || "Không thể nối Webhook Telegram.", "error");
    } finally {
      if (btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function bindEvents() {
    document.getElementById("btnTgBcRefreshOverview")?.addEventListener("click", function () {
      loadOverview(false, true);
    });

    document.getElementById("btnTgBcSyncWebhook")?.addEventListener("click", syncCustomerWebhook);

    document.getElementById("btnToggleTgBcToken")?.addEventListener("click", function () {
      const inp = document.getElementById("tgBcBotTokenInput");
      const icon = this.querySelector("i");
      if (!inp) return;
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      if (icon) {
        icon.classList.toggle("fa-eye", !show);
        icon.classList.toggle("fa-eye-slash", show);
      }
    });

    ["tgBcTitle", "tgBcPhotoUrl", "tgBcMessageHtml", "tgBcCtaLabel", "tgBcCtaUrl"].forEach(function (id) {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", updateLivePreview);
        el.addEventListener("change", updateLivePreview);
      }
    });

    document.querySelectorAll(".tgbc-fmt-btn[data-wrap-open]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        wrapTextareaSelection(btn.getAttribute("data-wrap-open") || "", btn.getAttribute("data-wrap-close") || "");
      });
    });

    document.getElementById("btnTgBcTestDraft")?.addEventListener("click", async function () {
      const btn = this;
      const p = getComposerPayload();
      if (!p.message_html) {
        showToast("Vui lòng nhập nội dung tin nhắn trước khi gửi thử.", "warning");
        return;
      }
      btn.disabled = true;
      try {
        const res = await adminFetch("/api/admin/telegram-broadcast/preview-test", {
          method: "POST",
          body: JSON.stringify(p),
        });
        showToast(res.msg || "Đã gửi tin thử tới Telegram Admin!", "success");
      } catch (err) {
        showToast(err.message || "Không thể gửi tin thử tới Admin.", "error");
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("btnTgBcSaveDraft")?.addEventListener("click", async function () {
      const btn = this;
      btn.disabled = true;
      try {
        await createCampaignFromComposer();
      } catch (err) {
        showToast(err.message || "Không thể lưu chiến dịch.", "error");
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("tgBcComposerForm")?.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      const btn = document.getElementById("btnTgBcLaunch");
      if (btn) btn.disabled = true;
      try {
        const camp = await createCampaignFromComposer();
        if (camp && camp.id) {
          await runAutoChainedBatches(camp.id);
        }
      } catch (err) {
        showToast(err.message || "Không thể tạo và phát chiến dịch.", "error");
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    document.getElementById("btnTgBcPauseLoop")?.addEventListener("click", function () {
      gPauseRequested = true;
    });

    document.getElementById("btnTgBcResumeBatch")?.addEventListener("click", function () {
      if (gActiveCampaignId) runAutoChainedBatches(gActiveCampaignId);
    });

    document.getElementById("btnTgBcCancelActive")?.addEventListener("click", async function () {
      if (!gActiveCampaignId) return;
      gPauseRequested = true;
      try {
        const res = await adminFetch(
          "/api/admin/telegram-broadcast/campaigns/" + encodeURIComponent(gActiveCampaignId) + "/cancel",
          { method: "POST", body: JSON.stringify({}) }
        );
        showToast(res.msg || "Đã hủy chiến dịch.", "info");
        if (res.campaign) renderProgressCard(res.campaign, { subtitle: "Chiến dịch đã bị hủy." });
        await loadOverview(true, true);
      } catch (err) {
        showToast(err.message || "Không thể hủy chiến dịch.", "error");
      }
    });

    document.getElementById("tgBcCampaignsBody")?.addEventListener("click", async function (ev) {
      const btn = ev.target && ev.target.closest ? ev.target.closest("button[data-action]") : null;
      if (!btn) return;
      const action = btn.getAttribute("data-action");
      const cid = Number(btn.getAttribute("data-cid"));
      if (!cid) return;

      if (action === "test-campaign") {
        btn.disabled = true;
        try {
          const res = await adminFetch("/api/admin/telegram-broadcast/campaigns/" + cid + "/test", {
            method: "POST",
            body: JSON.stringify({}),
          });
          showToast(res.msg || "Đã gửi tin thử tới Admin!", "success");
        } catch (err) {
          showToast(err.message || "Không thể gửi tin thử.", "error");
        } finally {
          btn.disabled = false;
        }
      } else if (action === "send-campaign") {
        await runAutoChainedBatches(cid);
      } else if (action === "cancel-campaign") {
        btn.disabled = true;
        try {
          const res = await adminFetch("/api/admin/telegram-broadcast/campaigns/" + cid + "/cancel", {
            method: "POST",
            body: JSON.stringify({}),
          });
          showToast(res.msg || "Đã hủy chiến dịch.", "info");
          await loadOverview(true, true);
        } catch (err) {
          showToast(err.message || "Không thể hủy chiến dịch.", "error");
        } finally {
          btn.disabled = false;
        }
      }
    });
  }

  function boot() {
    const panel = document.getElementById("panel-telegram-broadcast");
    if (!panel || panel.dataset.tgbcBound === "1") return;
    panel.dataset.tgbcBound = "1";
    bindEvents();
    updateLivePreview();
    loadOverview(false);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
