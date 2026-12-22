/* ==========================================================================
   DTHub Revenue & Automation UI Engine (Features #1, #3, #4, #5 Client Layer)
   - Contextual Tool-to-Order 1-Step Upsell across all 17 Free Tools
   - Home Order Form Deep-Link Prefill (?tab=mxh&prefill=..., ?tab=premium&voucher=...)
   - Universal Reopen / Stock=0 Restock Alert Modal (Email + @huonglyai_bot)
   ========================================================================== */
(function (global) {
  "use strict";

  function esc(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function cleanHandle(raw) {
    var s = String(raw || "").trim();
    if (!s) return "";
    var locketMatch = s.match(/locket\.cam\/([A-Za-z0-9._-]{2,40})/i);
    if (locketMatch) return locketMatch[1];
    var ttMatch = s.match(/tiktok\.com\/@([A-Za-z0-9._-]{2,40})/i);
    if (ttMatch && !/\/video\/\d+/i.test(s)) return "@" + ttMatch[1];
    return s.replace(/^@+/, "");
  }

  function detectPlatformFromInput(raw) {
    var s = String(raw || "").trim().toLowerCase();
    if (!s) return "";
    if (s.indexOf("locket.cam/") !== -1) return "locket";
    if (s.indexOf("tiktok.com") !== -1 || s.indexOf("vt.tiktok") !== -1 || s.indexOf("vm.tiktok") !== -1) return "tiktok";
    if (s.indexOf("facebook.com") !== -1 || s.indexOf("fb.com") !== -1 || s.indexOf("fb.watch") !== -1) return "facebook";
    if (s.indexOf("instagram.com") !== -1 || s.indexOf("instagr.am") !== -1) return "instagram";
    if (s.indexOf("threads.net") !== -1) return "threads";
    if (s.indexOf("youtube.com") !== -1 || s.indexOf("youtu.be") !== -1) return "youtube";
    if (s.indexOf("t.me/") !== -1 || s.indexOf("telegram.") !== -1) return "telegram";
    if (s.indexOf("shopee.") !== -1) return "shopee";
    if (/^\d{13,20}$/.test(s)) return "hotlike_or_fb";
    if (/^\d{8,12}$/.test(s)) return "hotlike";
    return "";
  }

  function buildOrderDeepLink(opts) {
    var tab = opts.tab || "mxh";
    var params = new URLSearchParams();
    params.set("tab", tab);
    if (opts.uid) params.set("uid", String(opts.uid).trim());
    if (opts.user) params.set("user", String(opts.user).trim().replace(/^@+/, ""));
    if (opts.prefill) params.set("prefill", String(opts.prefill).trim());
    if (opts.platform) params.set("platform", String(opts.platform).trim().toLowerCase());
    if (opts.pkg) params.set("pkg", String(opts.pkg).trim());
    if (opts.voucher) params.set("voucher", String(opts.voucher).trim().toUpperCase());
    if (opts.code) params.set("code", String(opts.code).trim());
    params.set("src", opts.src || "tool_upsell");
    return "/?" + params.toString();
  }

  function fireInputEvents(el) {
    if (!el) return;
    try {
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    } catch (_) {}
  }

  function activateHomeOrderTab(tabKey) {
    if (global.DTHLanding && typeof global.DTHLanding.openStep2 === "function") {
      global.DTHLanding.openStep2(tabKey);
    } else if (typeof global.switchTab === "function") {
      global.switchTab(tabKey);
    }
  }

  function jumpOrNavigateToOrder(opts) {
    var isHome = Boolean(
      document.getElementById("hotLikeUid") ||
      document.getElementById("locketUserInput") ||
      document.getElementById("mxhLinkInput") ||
      document.getElementById("panel-premium")
    );
    if (!isHome) {
      global.location.href = buildOrderDeepLink(opts);
      return;
    }
    applyHomePrefillObject(opts, true);
  }

  function applyHomePrefillObject(opts, scrollIntoViewNow) {
    var tab = String(opts.tab || "").trim().toLowerCase();
    if (!tab) return;
    activateHomeOrderTab(tab);

    setTimeout(function () {
      var focusEl = null;
      if (tab === "hotlike") {
        var hlInp = document.getElementById("hotLikeUid");
        var uidVal = String(opts.uid || opts.prefill || "").replace(/\D/g, "");
        if (hlInp && uidVal) {
          hlInp.value = uidVal;
          fireInputEvents(hlInp);
          focusEl = hlInp;
        }
      } else if (tab === "locket") {
        var lkInp = document.getElementById("locketUserInput");
        var userVal = cleanHandle(opts.user || opts.prefill || "");
        if (lkInp && userVal) {
          lkInp.value = userVal;
          fireInputEvents(lkInp);
          focusEl = lkInp;
        }
      } else if (tab === "chungsuc") {
        var csInp = document.getElementById("csCodeInput");
        var codeVal = String(opts.code || opts.prefill || "").trim();
        if (csInp && codeVal) {
          csInp.value = codeVal;
          fireInputEvents(csInp);
          focusEl = csInp;
        }
      } else if (tab === "mxh") {
        var plat = String(opts.platform || "").trim().toLowerCase();
        if (plat) {
          var platBtn = document.querySelector('#mxhPlatformPills [data-platform="' + plat + '"], .platform-pill[data-platform="' + plat + '"]');
          if (platBtn) platBtn.click();
        }
        var mxhInp = document.getElementById("mxhLinkInput");
        var linkVal = String(opts.prefill || opts.uid || "").trim();
        if (mxhInp && linkVal) {
          mxhInp.value = linkVal;
          fireInputEvents(mxhInp);
          focusEl = mxhInp;
        }
      } else if (tab === "premium") {
        var applyPrem = function () {
          if (opts.platform && typeof global.selectPremiumPlatform === "function") {
            global.selectPremiumPlatform(String(opts.platform).trim());
          }
          if (opts.pkg && typeof global.selectPremiumPackage === "function") {
            global.selectPremiumPackage(String(opts.pkg).trim());
          }
          if (opts.voucher) {
            var vBody = document.getElementById("voucherBody_prem");
            var vInp = document.getElementById("voucherInput_prem");
            if (vBody) vBody.style.display = "block";
            if (vInp) {
              vInp.value = String(opts.voucher).trim().toUpperCase();
              if (typeof global.applyVoucherForScope === "function") {
                setTimeout(function () { global.applyVoucherForScope("prem"); }, 120);
              }
            }
          }
        };
        if (typeof global.ensurePremiumServicesLoaded === "function") {
          global.ensurePremiumServicesLoaded(false).then(applyPrem).catch(applyPrem);
        } else {
          applyPrem();
        }
        focusEl = document.getElementById("premTargetInput");
      }

      if (scrollIntoViewNow && focusEl && typeof focusEl.scrollIntoView === "function") {
        focusEl.scrollIntoView({ behavior: "smooth", block: "center" });
        try { focusEl.focus({ preventScroll: true }); } catch (_) {}
      }
    }, 90);
  }

  function initUrlQueryPrefill() {
    var search = global.location && global.location.search;
    if (!search || search.length < 3) return;
    var sp = new URLSearchParams(search);
    var tab = (sp.get("tab") || "").trim().toLowerCase();
    var uid = (sp.get("uid") || "").trim();
    var user = (sp.get("user") || sp.get("username") || "").trim();
    var prefill = (sp.get("prefill") || sp.get("target") || sp.get("link") || "").trim();
    var platform = (sp.get("platform") || "").trim().toLowerCase();
    var pkg = (sp.get("pkg") || "").trim();
    var voucher = (sp.get("voucher") || "").trim().toUpperCase();
    var code = (sp.get("code") || "").trim();

    if (!tab && (uid || user || prefill || voucher)) {
      if (uid) tab = "hotlike";
      else if (user) tab = "locket";
      else if (voucher && (platform || pkg)) tab = "premium";
      else if (prefill) tab = "mxh";
    }
    if (!tab || ["hotlike", "locket", "chungsuc", "mxh", "premium"].indexOf(tab) === -1) return;
    if (!uid && !user && !prefill && !platform && !pkg && !voucher && !code) return;

    applyHomePrefillObject(
      { tab: tab, uid: uid, user: user, prefill: prefill, platform: platform, pkg: pkg, voucher: voucher, code: code },
      false
    );
  }

  /* --------------------------------------------------------------------------
     1. CONTEXTUAL TOOL-TO-ORDER UPSELL (17 Free Tools -> 1-Step Order Form)
     -------------------------------------------------------------------------- */
  function renderUpsellBarHtml(cfg) {
    var badge = cfg.badge || "GỢI Ý TỰ ĐỘNG";
    var title = cfg.title || "Chốt đơn tự động chỉ trong 1 bước";
    var primaryHref = buildOrderDeepLink(cfg.primaryOpts || { tab: "mxh" });
    var secondaryHtml = "";
    if (cfg.secondaryLabel && cfg.secondaryOpts) {
      var secHref = buildOrderDeepLink(cfg.secondaryOpts);
      secondaryHtml =
        '<a href="' + esc(secHref) + '" class="dth-ctx-upsell-btn is-secondary" data-ctx-upsell-link="secondary">' +
          '<span>' + esc(cfg.secondaryLabel) + '</span>' +
        '</a>';
    }
    return (
      '<div class="dth-ctx-upsell-card" role="region" aria-label="Đặt nhanh dịch vụ điền sẵn thông tin">' +
        '<div class="dth-ctx-upsell-copy">' +
          '<span class="dth-ctx-upsell-kicker">⚡ ' + esc(badge) + '</span>' +
          '<strong class="dth-ctx-upsell-title">' + esc(title) + '</strong>' +
        '</div>' +
        '<div class="dth-ctx-upsell-actions">' +
          '<a href="' + esc(primaryHref) + '" class="dth-ctx-upsell-btn is-primary" data-ctx-upsell-link="primary">' +
            '<span>' + esc(cfg.primaryLabel) + '</span>' +
          '</a>' +
          secondaryHtml +
        '</div>' +
      '</div>'
    );
  }

  function bindUpsellMountClicks(mount, getCfgFn) {
    if (!mount || mount.dataset.ctxBound === "1") return;
    mount.dataset.ctxBound = "1";
    mount.addEventListener("click", function (ev) {
      var a = ev.target && ev.target.closest ? ev.target.closest("[data-ctx-upsell-link]") : null;
      if (!a) return;
      var isHome = Boolean(document.getElementById("hotLikeUid") || document.getElementById("mxhLinkInput"));
      if (!isHome) return; // Follow prefilled href directly
      ev.preventDefault();
      var cfg = getCfgFn();
      var which = a.getAttribute("data-ctx-upsell-link");
      var opts = which === "secondary" && cfg.secondaryOpts ? cfg.secondaryOpts : cfg.primaryOpts;
      if (opts) jumpOrNavigateToOrder(opts);
    });
  }

  function initHomeToolsUpsells() {
    // A. Home Share Card Studio (#toolPaneShareCard & #seoShareCardStudio)
    document.querySelectorAll("[data-share-card-studio]").forEach(function (studio) {
      var inp = studio.querySelector("#shareCardTargetInput");
      var boostBtn = studio.querySelector("#btnShareCardBoost");
      var form = studio.querySelector("#shareCardLookupForm");
      if (!inp || !form) return;

      var mount = document.createElement("div");
      mount.className = "dth-ctx-upsell-mount";
      form.insertAdjacentElement("afterend", mount);

      function getScCfg() {
        var activeModeBtn = studio.querySelector(".share-card-mode-btn.active");
        var mode = (activeModeBtn && activeModeBtn.getAttribute("data-sc-mode")) || "hotlike";
        var raw = (inp.value || "").trim();
        if (mode === "locket") {
          var handle = cleanHandle(raw);
          var disp = handle ? ("@" + handle) : "tài khoản này";
          if (boostBtn) {
            var spanL = boostBtn.querySelector("span");
            if (spanL) spanL.textContent = handle ? ("Nâng cấp Locket Gold cho @" + handle) : "Nâng cấp Locket Gold vĩnh viễn";
          }
          return {
            badge: "ĐIỀN SẴN USERNAME",
            title: handle ? ("Sẵn sàng nâng cấp Locket Gold cho @" + handle) : "Mở khóa full huy hiệu vàng Locket Gold chính chủ",
            primaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
            primaryOpts: { tab: "locket", user: handle, src: "tool_story_locket" },
            secondaryLabel: "🚀 Tăng Follow MXH (từ 10k)",
            secondaryOpts: { tab: "mxh", prefill: handle ? ("https://www.tiktok.com/@" + handle) : "", platform: "tiktok", src: "tool_story_mxh" }
          };
        }
        var uidDigits = raw.replace(/\D/g, "");
        if (boostBtn) {
          var spanH = boostBtn.querySelector("span");
          if (spanH) spanH.textContent = uidDigits ? ("Tăng Hot cho UID " + uidDigits.slice(0, 14)) : "Tăng Độ Hot Liên Quân (từ 10k)";
        }
        return {
          badge: "ĐIỀN SẴN UID LIÊN QUÂN",
          title: uidDigits ? ("Đẩy Độ Hot tức thì cho UID " + uidDigits) : "Tăng Độ Hot Liên Quân tự động 24/7 không cần mật khẩu",
          primaryLabel: uidDigits ? ("🔥 Tăng Hot cho UID " + uidDigits.slice(0, 12) + " (chỉ từ 10k)") : "🔥 Tăng Hot Liên Quân (chỉ từ 10k)",
          primaryOpts: { tab: "hotlike", uid: uidDigits, src: "tool_story_hotlike" },
          secondaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
          secondaryOpts: { tab: "locket", src: "tool_story_locket_alt" }
        };
      }

      function refreshSc() {
        mount.innerHTML = renderUpsellBarHtml(getScCfg());
      }
      bindUpsellMountClicks(mount, getScCfg);
      inp.addEventListener("input", refreshSc);
      studio.addEventListener("click", function (e) {
        if (e.target && e.target.closest && e.target.closest(".share-card-mode-btn")) {
          setTimeout(refreshSc, 40);
        }
      });
      refreshSc();
    });

    // B. Home UID Extractor (#toolPaneUid)
    var uidRes = document.getElementById("toolUidResult");
    var uidValEl = document.getElementById("toolUidVal");
    var uidInpEl = document.getElementById("toolUidInput");
    if (uidRes && uidValEl) {
      var uidMount = document.createElement("div");
      uidMount.className = "dth-ctx-upsell-mount";
      uidRes.appendChild(uidMount);

      function getHomeUidCfg() {
        var extracted = (uidValEl.textContent || "").trim();
        if (extracted === "---") extracted = "";
        var rawUrl = (uidInpEl && uidInpEl.value ? uidInpEl.value : "").trim();
        var plat = detectPlatformFromInput(rawUrl) || "facebook";
        if (plat === "locket") {
          var u = cleanHandle(extracted || rawUrl);
          return {
            badge: "ĐIỀN SẴN LOCKET",
            title: "Kích hoạt Locket Gold vĩnh viễn cho @" + (u || "bạn"),
            primaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
            primaryOpts: { tab: "locket", user: u, src: "tool_uid_locket" }
          };
        }
        var targetForMxh = rawUrl || extracted;
        var labelTarget = extracted ? ("UID " + extracted.slice(0, 14)) : "UID này";
        var mxhPlat = ["tiktok", "facebook", "instagram", "threads", "youtube", "telegram", "shopee"].indexOf(plat) !== -1 ? plat : "facebook";
        return {
          badge: "CHỐT ĐƠN 1 BƯỚC",
          title: "Truyền thẳng " + labelTarget + " sang form đặt hàng tự động",
          primaryLabel: "🚀 Tăng Follow cho " + labelTarget + " (chỉ từ 10k)",
          primaryOpts: { tab: "mxh", platform: mxhPlat, prefill: targetForMxh, src: "tool_uid_mxh" },
          secondaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
          secondaryOpts: { tab: "locket", user: cleanHandle(extracted), src: "tool_uid_locket_alt" }
        };
      }

      function syncHomeUidUpsell() {
        uidMount.innerHTML = renderUpsellBarHtml(getHomeUidCfg());
        var legacyBtn = document.getElementById("btnToolUidGoMxh");
        if (legacyBtn) legacyBtn.style.display = "none";
      }
      bindUpsellMountClicks(uidMount, getHomeUidCfg);
      if (typeof MutationObserver !== "undefined") {
        new MutationObserver(syncHomeUidUpsell).observe(uidValEl, { childList: true, characterData: true, subtree: true });
      }
      syncHomeUidUpsell();
    }

    // C. Home TikTok No-Watermark (#toolPaneTiktok)
    var ttRes = document.getElementById("toolTiktokResult");
    var ttInp = document.getElementById("toolTiktokInput");
    if (ttRes && ttInp) {
      var ttMount = document.createElement("div");
      ttMount.className = "dth-ctx-upsell-mount";
      ttRes.appendChild(ttMount);
      var getTtCfg = function () {
        var link = (ttInp.value || "").trim();
        var authorText = (document.getElementById("toolTiktokAuthor")?.textContent || "").trim();
        return {
          badge: "ĐẨY XU HƯỚNG TIKTOK",
          title: authorText && authorText !== "@author" ? ("Tăng tương tác cho video của " + authorText) : "Đẩy View & Tim tự động cho video TikTok này",
          primaryLabel: "📈 Tăng View / Follow cho link này (chỉ từ 10k)",
          primaryOpts: { tab: "mxh", platform: "tiktok", prefill: link, src: "tool_tiktok_dl" },
          secondaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
          secondaryOpts: { tab: "locket", user: cleanHandle(authorText), src: "tool_tiktok_locket" }
        };
      };
      bindUpsellMountClicks(ttMount, getTtCfg);
      ttInp.addEventListener("input", function () { ttMount.innerHTML = renderUpsellBarHtml(getTtCfg()); });
      ttMount.innerHTML = renderUpsellBarHtml(getTtCfg());
    }

    // D. Home QR Generator (#toolPaneQr)
    var qrRes = document.getElementById("toolQrResult");
    var qrInp = document.getElementById("toolQrContent");
    if (qrRes && qrInp) {
      var qrMount = document.createElement("div");
      qrMount.className = "dth-ctx-upsell-mount";
      qrRes.appendChild(qrMount);
      var getQrCfg = function () {
        var val = (qrInp.value || "").trim();
        var plat = detectPlatformFromInput(val);
        if (plat === "locket") {
          var u = cleanHandle(val);
          return {
            badge: "LOCKET QR",
            title: "Mở khóa Locket Gold chính chủ cho @" + u,
            primaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
            primaryOpts: { tab: "locket", user: u, src: "tool_qr_locket" }
          };
        }
        return {
          badge: "TĂNG TƯƠNG TÁC TỰ ĐỘNG",
          title: "Kéo khách quét QR kết hợp tăng độ uy tín kênh của bạn",
          primaryLabel: "🚀 Tăng Follow cho link này (chỉ từ 10k)",
          primaryOpts: { tab: "mxh", platform: plat || "facebook", prefill: /^https?:\/\//i.test(val) ? val : "", src: "tool_qr_mxh" },
          secondaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
          secondaryOpts: { tab: "locket", src: "tool_qr_locket_alt" }
        };
      };
      bindUpsellMountClicks(qrMount, getQrCfg);
      qrInp.addEventListener("input", function () { qrMount.innerHTML = renderUpsellBarHtml(getQrCfg()); });
      qrMount.innerHTML = renderUpsellBarHtml(getQrCfg());
    }
  }

  function initStandaloneToolUpsells() {
    var path = (global.location && global.location.pathname) || "";
    var toolKey = (document.body && document.body.getAttribute("data-tool-key")) || "";
    if (toolKey === "story_card") return; // Already handled by [data-share-card-studio]

    var anchorBox =
      document.getElementById("seoLiveToolBox") ||
      document.querySelector(".dth-tool-shell-grid") ||
      document.querySelector("main .dth-auth-card, main .order-form-card, main section.seo-hero + section");

    if (!anchorBox) return;

    var RULES = [
      {
        match: function () { return toolKey === "uid_extractor" || path.indexOf("/lay-uid") === 0; },
        inputSel: "#seoExtractUrl",
        build: function (raw) {
          var plat = detectPlatformFromInput(raw);
          if (plat === "locket") {
            var u = cleanHandle(raw);
            return {
              badge: "ĐIỀN SẴN LOCKET",
              title: "Mở khóa Locket Gold vĩnh viễn cho @" + (u || "tài khoản này"),
              primaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
              primaryOpts: { tab: "locket", user: u, src: "seo_uid_locket" }
            };
          }
          var mxhPlat = ["tiktok", "facebook", "instagram", "threads", "youtube", "telegram", "shopee"].indexOf(plat) !== -1 ? plat : "facebook";
          return {
            badge: "ĐIỀN SẴN UID / LINK",
            title: raw ? "Truyền thẳng UID/link vừa lấy sang form đặt hàng 1 chạm" : "Lấy UID xong chốt đơn tăng Follow chỉ trong 1 bước",
            primaryLabel: "🚀 Tăng Follow cho UID này (chỉ từ 10k)",
            primaryOpts: { tab: "mxh", platform: mxhPlat, prefill: raw, src: "seo_uid_mxh" },
            secondaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
            secondaryOpts: { tab: "locket", user: cleanHandle(raw), src: "seo_uid_locket_alt" }
          };
        }
      },
      {
        match: function () {
          return (
            toolKey === "hotlike_check" ||
            path.indexOf("/kiem-tra-do-hot-lien-quan") === 0 ||
            path.indexOf("/so-sanh-do-hot-lien-quan") === 0 ||
            path.indexOf("/tao-ten-lien-quan") === 0 ||
            path.indexOf("/mod-aov") === 0
          );
        },
        inputSel: "#seoHotlikeUid, #pkUidA, #lqUidInput, input[inputmode='numeric']",
        build: function (raw) {
          var digits = String(raw || "").replace(/\D/g, "");
          return {
            badge: "ĐIỀN SẴN UID LIÊN QUÂN",
            title: digits ? ("Sẵn sàng đẩy Độ Hot tự động cho UID " + digits) : "Tăng Độ Hot & Chung Sức Liên Quân tự động 24/7",
            primaryLabel: digits ? ("🔥 Tăng Hot cho UID " + digits.slice(0, 12) + " (chỉ từ 10k)") : "🔥 Tăng Hot Liên Quân (chỉ từ 10k)",
            primaryOpts: { tab: "hotlike", uid: digits, src: "seo_lq_hotlike" },
            secondaryLabel: "⚡ Buff Chung Sức Liên Quân",
            secondaryOpts: { tab: "chungsuc", src: "seo_lq_chungsuc" }
          };
        }
      },
      {
        match: function () {
          return (
            toolKey === "tiktok_dl" ||
            path.indexOf("/tai-video-tiktok") === 0 ||
            path.indexOf("/cham-diem-kenh-tiktok") === 0 ||
            path.indexOf("/kiem-tra-shadowban-tiktok") === 0 ||
            path.indexOf("/tinh-thu-nhap-kenh") === 0 ||
            path.indexOf("/hashtag-xu-huong") === 0
          );
        },
        inputSel: "#seoTiktokUrl, #auditUsernameInput, #sbUsernameInput, #incFollowersInput, input[type='url'], input[type='text']",
        build: function (raw) {
          var clean = String(raw || "").trim();
          var prefillUrl = "";
          if (/^https?:\/\//i.test(clean)) prefillUrl = clean;
          else if (clean && !/^\d+$/.test(clean) && clean.length <= 40) {
            prefillUrl = "https://www.tiktok.com/@" + clean.replace(/^@+/, "");
          }
          return {
            badge: "BỨT TỐC KÊNH TIKTOK",
            title: prefillUrl ? ("Truyền sẵn kênh/video sang form Buff TikTok tự động") : "Tăng Follow, Tim & View TikTok mở Live / Giỏ hàng nhanh",
            primaryLabel: "🚀 Tăng Follow cho kênh này (chỉ từ 10k)",
            primaryOpts: { tab: "mxh", platform: "tiktok", prefill: prefillUrl, src: "seo_tiktok_upsell" },
            secondaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
            secondaryOpts: { tab: "locket", user: clean && !/^https?:/i.test(clean) ? cleanHandle(clean) : "", src: "seo_tiktok_locket" }
          };
        }
      },
      {
        match: function () {
          return (
            toolKey === "link_doctor" ||
            toolKey === "qr_gen" ||
            path.indexOf("/kiem-tra-link-cong-khai") === 0 ||
            path.indexOf("/tao-ma-qr") === 0 ||
            path.indexOf("/tao-bio-mien-phi") === 0 ||
            path.indexOf("/tao-khung-avatar") === 0 ||
            path.indexOf("/tao-gop-quy") === 0
          );
        },
        inputSel: "#seoDoctorUrl, #seoQrContent, #bioSlugInput, #bioDisplayName, input[type='text']",
        build: function (raw) {
          var clean = String(raw || "").trim();
          if (clean === "https://dth206.vercel.app") clean = "";
          var plat = detectPlatformFromInput(clean);
          var mxhPlat = ["tiktok", "facebook", "instagram", "threads", "youtube", "telegram", "shopee"].indexOf(plat) !== -1 ? plat : "tiktok";
          return {
            badge: "CHỐT ĐƠN 1 CHẠM",
            title: "Nâng cấp Locket Gold vĩnh viễn & Tăng tương tác MXH tự động 24/7",
            primaryLabel: "👑 Nâng cấp Locket Gold vĩnh viễn",
            primaryOpts: { tab: "locket", user: plat === "locket" ? cleanHandle(clean) : "", src: "seo_creator_locket" },
            secondaryLabel: "🚀 Tăng Follow MXH (chỉ từ 10k)",
            secondaryOpts: { tab: "mxh", platform: mxhPlat, prefill: /^https?:\/\//i.test(clean) ? clean : "", src: "seo_creator_mxh" }
          };
        }
      }
    ];

    var matchedRule = null;
    for (var i = 0; i < RULES.length; i++) {
      if (RULES[i].match()) {
        matchedRule = RULES[i];
        break;
      }
    }
    if (!matchedRule) return;

    var mount = document.createElement("div");
    mount.className = "dth-ctx-upsell-mount dth-ctx-upsell-mount--standalone";
    anchorBox.insertAdjacentElement("afterend", mount);

    var primaryInp = document.querySelector(matchedRule.inputSel);
    var getCfg = function () {
      var val = primaryInp ? primaryInp.value : "";
      return matchedRule.build(val);
    };
    var refresh = function () {
      mount.innerHTML = renderUpsellBarHtml(getCfg());
    };
    if (primaryInp) {
      primaryInp.addEventListener("input", refresh);
      primaryInp.addEventListener("change", refresh);
    }
    refresh();
  }

  /* --------------------------------------------------------------------------
     2. UNIVERSAL RESTOCK & SERVICE REOPEN MODAL (Email + @huonglyai_bot)
     -------------------------------------------------------------------------- */
  var restockModalEl = null;

  function ensureRestockModal() {
    if (restockModalEl) return restockModalEl;
    var wrap = document.createElement("div");
    wrap.id = "dthRestockAlertModal";
    wrap.className = "dth-restock-modal-backdrop";
    wrap.hidden = true;
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.setAttribute("aria-labelledby", "dthRestockModalTitle");
    wrap.innerHTML =
      '<div class="dth-restock-modal-card">' +
        '<div class="dth-restock-modal-head">' +
          '<h3 id="dthRestockModalTitle">🔔 Báo khi mở lại / có hàng lại</h3>' +
          '<button type="button" class="dth-restock-close" data-close-restock-modal aria-label="Đóng">&times;</button>' +
        '</div>' +
        '<p class="dth-restock-modal-desc" id="dthRestockModalDesc">Để lại Email hoặc Telegram, bot <strong>@huonglyai_bot</strong> sẽ nhắn tự động ngay giây phút có hàng / mở lại dịch vụ.</p>' +
        '<form id="dthRestockAlertForm" novalidate>' +
          '<input type="hidden" id="dthRestockKeyInput" value="">' +
          '<div class="dth-restock-field">' +
            '<label for="dthRestockEmailInput">Email nhận thông báo (khuyên dùng)</label>' +
            '<input type="email" id="dthRestockEmailInput" class="form-input dth-wizard-input" placeholder="VD: ban@gmail.com" autocomplete="email">' +
          '</div>' +
          '<div class="dth-restock-field">' +
            '<label for="dthRestockTgInput">@Username Telegram hoặc Chat ID</label>' +
            '<input type="text" id="dthRestockTgInput" class="form-input dth-wizard-input" placeholder="VD: @username_cua_ban" autocomplete="off">' +
          '</div>' +
          '<div class="dth-restock-field">' +
            '<label for="dthRestockZaloInput">SĐT Zalo (tùy chọn)</label>' +
            '<input type="tel" id="dthRestockZaloInput" class="form-input dth-wizard-input" inputmode="tel" placeholder="VD: 0912345678" autocomplete="tel">' +
          '</div>' +
          '<button type="submit" id="btnDthRestockSubmit" class="dth-btn-primary dth-btn-full">Đăng ký nhận tin tự động</button>' +
        '</form>' +
        '<div id="dthRestockFeedback" class="dth-restock-feedback" role="status" aria-live="polite" hidden></div>' +
        '<a id="dthRestockBotLink" href="https://t.me/huonglyai_bot?start=web" target="_blank" rel="noopener noreferrer" class="dth-restock-bot-cta" hidden>' +
          '🤖 Mở @huonglyai_bot bấm Start để nhận tin Telegram tức thì ↗' +
        '</a>' +
      '</div>';
    document.body.appendChild(wrap);

    wrap.addEventListener("click", function (ev) {
      if (ev.target === wrap || (ev.target.closest && ev.target.closest("[data-close-restock-modal]"))) {
        wrap.hidden = true;
      }
    });

    var form = wrap.querySelector("#dthRestockAlertForm");
    form.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      var key = (document.getElementById("dthRestockKeyInput").value || "").trim();
      var email = (document.getElementById("dthRestockEmailInput").value || "").trim();
      var tgRaw = (document.getElementById("dthRestockTgInput").value || "").trim();
      var zalo = (document.getElementById("dthRestockZaloInput").value || "").trim();
      var fb = document.getElementById("dthRestockFeedback");
      var botA = document.getElementById("dthRestockBotLink");
      var btn = document.getElementById("btnDthRestockSubmit");

      if (!email && !tgRaw && !zalo) {
        fb.hidden = false;
        fb.className = "dth-restock-feedback is-err";
        fb.textContent = "Vui lòng nhập ít nhất Email, @Telegram hoặc SĐT Zalo.";
        return;
      }

      var isNumericChat = /^-?\d{6,16}$/.test(tgRaw);
      var payload = {
        service_key: key,
        email: email,
        telegram_chat_id: isNumericChat ? tgRaw : "",
        telegram_username: isNumericChat ? "" : tgRaw.replace(/^@+/, ""),
        zalo_phone: zalo
      };

      btn.disabled = true;
      fb.hidden = false;
      fb.className = "dth-restock-feedback";
      fb.textContent = "Đang lưu đăng ký thông báo...";

      try {
        var res = await fetch("/api/public/restock-alert", {
          method: "POST",
          headers: { "Content-Type": "application/json", "Accept": "application/json" },
          body: JSON.stringify(payload)
        });
        var data = await res.json().catch(function () { return {}; });
        if (!res.ok || !data.ok) {
          fb.className = "dth-restock-feedback is-err";
          fb.textContent = data.error || "Không thể đăng ký lúc này. Vui lòng thử lại.";
          return;
        }
        try {
          if (email) localStorage.setItem("dth_saved_email", email);
          if (zalo) localStorage.setItem("dth_last_zalo", zalo);
        } catch (_) {}
        fb.className = "dth-restock-feedback is-ok";
        fb.textContent = data.msg || "Đã lưu đăng ký! Hệ thống sẽ báo ngay khi có hàng / mở lại.";
        if (data.bot_link && botA) {
          botA.href = data.bot_link;
          botA.hidden = false;
        }
      } catch (_) {
        fb.className = "dth-restock-feedback is-err";
        fb.textContent = "Lỗi kết nối mạng. Vui lòng kiểm tra mạng và thử lại.";
      } finally {
        btn.disabled = false;
      }
    });

    restockModalEl = wrap;
    return wrap;
  }

  function openRestockAlertModal(alertKey, label) {
    var modal = ensureRestockModal();
    document.getElementById("dthRestockKeyInput").value = alertKey || "hotlike";
    document.getElementById("dthRestockModalTitle").textContent = "🔔 Báo mở lại / có hàng: " + (label || alertKey);
    var fb = document.getElementById("dthRestockFeedback");
    var botA = document.getElementById("dthRestockBotLink");
    if (fb) { fb.hidden = true; fb.textContent = ""; }
    if (botA) {
      botA.href = "https://t.me/huonglyai_bot?start=maint_" + encodeURIComponent(alertKey || "web");
      botA.hidden = false;
    }
    try {
      var emInp = document.getElementById("dthRestockEmailInput");
      var zlInp = document.getElementById("dthRestockZaloInput");
      if (emInp && !emInp.value) emInp.value = localStorage.getItem("dth_saved_email") || "";
      if (zlInp && !zlInp.value) zlInp.value = localStorage.getItem("dth_last_zalo") || "";
    } catch (_) {}
    modal.hidden = false;
    setTimeout(function () {
      try { document.getElementById("dthRestockEmailInput").focus(); } catch (_) {}
    }, 40);
  }

  function bindGlobalRestockTriggers() {
    document.addEventListener("click", function (ev) {
      var btn = ev.target && ev.target.closest ? ev.target.closest("[data-restock-alert-key]") : null;
      if (!btn) return;
      ev.preventDefault();
      ev.stopPropagation();
      var key = btn.getAttribute("data-restock-alert-key") || "";
      var label = btn.getAttribute("data-restock-label") || key;
      if (key) openRestockAlertModal(key, label);
    });
  }

  function boot() {
    initUrlQueryPrefill();
    initHomeToolsUpsells();
    initStandaloneToolUpsells();
    bindGlobalRestockTriggers();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }

  global.DTHRevenueAutomation = {
    openRestockAlertModal: openRestockAlertModal,
    buildOrderDeepLink: buildOrderDeepLink,
    jumpOrNavigateToOrder: jumpOrNavigateToOrder
  };
})(typeof window !== "undefined" ? window : globalThis);
