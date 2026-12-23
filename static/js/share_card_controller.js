/* ==========================================================================
   DTHub — Share Card Studio Controller (UI, 14-Theme Filter, API & Export)
   Works identically on Homepage (#toolPaneShareCard) & SEO Tool Page
   Depends on: window.DthShareCardThemes, window.DthShareCardRenderer
   Exports: window.DthShareCardController
   ========================================================================== */
(function (global) {
  "use strict";

  const SITE_URL = "https://dth206.vercel.app";

  const state = {
    mode: "hotlike",
    skin: "titanium_gold",
    group: "all",
    ratio: "story",
    hotlike: {
      uid: "1879586756",
      playerName: "DTHub • Liên Quân VIP",
      currentHot: 1288888,
      isOnline: true,
      postCount: 78,
      avatarImg: null,
      isSample: true,
    },
    locket: {
      username: "dth206",
      displayName: "DTHub VIP",
      hasGold: true,
      avatarUrl: "",
      avatarImg: null,
      isSample: true,
    },
  };

  let gBoundRoot = null;
  let gAvatarReqSeq = 0;
  let gQrMatrix = null;
  let gToastTimer = null;

  // ==========================================================================
  // SAFE HELPERS (SELF-CONTAINED SO STANDALONE SEO PAGE WORKS WITHOUT app.js)
  // ==========================================================================
  function getThemesApi() {
    return global.DthShareCardThemes || null;
  }

  function getRendererApi() {
    return global.DthShareCardRenderer || null;
  }

  function cleanLocketUsername(raw) {
    if (typeof global.cleanLocketUser === "function") {
      return global.cleanLocketUser(raw);
    }
    let s = String(raw || "").trim();
    if (!s) return "";
    if (s.includes("locket.cam/")) {
      const parts = s.split("locket.cam/");
      s = (parts[1] || "").split(/[/?#]/)[0];
    }
    return s.replace(/^@+/, "").replace(/[^A-Za-z0-9_.-]/g, "");
  }

  function notify(message, type) {
    if (typeof global.showToast === "function") {
      global.showToast(message, type || "info");
      return;
    }
    let el = document.getElementById("dthScStandaloneToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "dthScStandaloneToast";
      el.className = "sc-floating-toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = String(message || "");
    el.setAttribute("data-tone", type || "info");
    el.classList.add("is-visible");
    if (gToastTimer) clearTimeout(gToastTimer);
    gToastTimer = setTimeout(function () {
      el.classList.remove("is-visible");
    }, 3400);
  }

  async function fetchJsonSafe(url, options) {
    if (typeof global.safeFetchJson === "function") {
      return global.safeFetchJson(url, options);
    }
    const opts = Object.assign({ headers: { Accept: "application/json" } }, options || {});
    const res = await fetch(url, opts);
    let data = {};
    try {
      data = await res.json();
    } catch (_) {
      data = {};
    }
    return { res, data };
  }

  function getStudioRoot() {
    return (
      document.getElementById("toolPaneShareCard") ||
      document.getElementById("seoShareCardStudio") ||
      document.querySelector("[data-share-card-studio]")
    );
  }

  function getCanvasEl() {
    return document.getElementById("shareCardCanvas");
  }

  // ==========================================================================
  // RENDERING PIPELINE (AWAITS WEB FONTS + HIGH-DPI CANVAS)
  // ==========================================================================
  function renderCard(waitForFonts) {
    const canvas = getCanvasEl();
    const renderer = getRendererApi();
    if (!canvas || !renderer) return false;

    if (!gQrMatrix && typeof renderer.buildQrV2LMatrix === "function") {
      gQrMatrix = renderer.buildQrV2LMatrix(SITE_URL);
    }

    const opts = {
      qrMatrix: gQrMatrix,
      siteUrl: SITE_URL,
    };

    if (waitForFonts && typeof renderer.renderAsync === "function") {
      renderer.renderAsync(canvas, state, opts);
      return true;
    }
    return renderer.render(canvas, state, opts);
  }

  // ==========================================================================
  // THEME FILTER BAR & 14-THEME SWATCH GRID BUILDER
  // ==========================================================================
  function buildGroupFilterBar(root) {
    const bar = root.querySelector("#shareCardGroupBar");
    const themesApi = getThemesApi();
    if (!bar || !themesApi) return;

    const counts = themesApi.getGroupCounts();
    const frag = document.createDocumentFragment();
    themesApi.GROUPS.forEach((grp) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sc-group-pill";
      btn.setAttribute("data-sc-group", grp.key);
      const isAct = state.group === grp.key;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-pressed", isAct ? "true" : "false");

      const labelSpan = document.createElement("span");
      labelSpan.textContent = grp.key === "all" ? `${grp.label} (${counts.all || 14})` : grp.label;
      btn.appendChild(labelSpan);

      if (grp.key !== "all") {
        const countSpan = document.createElement("span");
        countSpan.className = "sc-group-count";
        countSpan.textContent = String(counts[grp.key] || 0);
        btn.appendChild(countSpan);
      }
      frag.appendChild(btn);
    });

    bar.innerHTML = "";
    bar.appendChild(frag);
  }

  function buildThemeGrid(root) {
    const grid = root.querySelector("#shareCardThemeGrid");
    const themesApi = getThemesApi();
    if (!grid || !themesApi) return;

    const list = themesApi.getThemesByGroup(state.group);
    const activeKey = themesApi.resolveThemeKey(state.skin);
    const frag = document.createDocumentFragment();

    list.forEach((theme) => {
      const isSelected = theme.key === activeKey;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "share-card-skin-btn sc-theme-item";
      if (isSelected) btn.classList.add("active");
      btn.setAttribute("data-sc-skin", theme.key);
      btn.setAttribute("data-sc-group", theme.group);
      btn.setAttribute("data-sc-tone", theme.isLight ? "light" : "dark");
      btn.setAttribute("aria-pressed", isSelected ? "true" : "false");

      const swatch = document.createElement("span");
      swatch.className = "sc-swatch";
      swatch.setAttribute("aria-hidden", "true");
      swatch.style.background = theme.swatch;

      const meta = document.createElement("span");
      meta.className = "sc-theme-meta";

      const title = document.createElement("span");
      title.className = "sc-theme-name";
      title.textContent = theme.name;

      const tone = document.createElement("span");
      tone.className = "sc-theme-tone";
      tone.textContent = theme.isLight ? "Sáng" : "Tối";

      meta.appendChild(title);
      meta.appendChild(tone);

      const check = document.createElement("span");
      check.className = "sc-theme-check";
      check.setAttribute("aria-hidden", "true");
      check.innerHTML =
        '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 8.4 6.5 11.7 13 4.8"/></svg>';

      btn.appendChild(swatch);
      btn.appendChild(meta);
      btn.appendChild(check);
      frag.appendChild(btn);
    });

    grid.innerHTML = "";
    grid.appendChild(frag);
  }

  function syncUi(root) {
    const scope = root || getStudioRoot();
    if (!scope) return;

    const isHotlike = state.mode !== "locket";
    const themesApi = getThemesApi();
    const curTheme = themesApi ? themesApi.getTheme(state.skin) : null;
    if (curTheme) state.skin = curTheme.key;

    scope.querySelectorAll(".share-card-mode-btn[data-sc-mode]").forEach((btn) => {
      const act = btn.getAttribute("data-sc-mode") === state.mode;
      btn.classList.toggle("active", act);
      btn.setAttribute("aria-selected", act ? "true" : "false");
    });

    scope.querySelectorAll(".sc-group-pill[data-sc-group]").forEach((btn) => {
      const act = btn.getAttribute("data-sc-group") === state.group;
      btn.classList.toggle("active", act);
      btn.setAttribute("aria-pressed", act ? "true" : "false");
    });

    scope.querySelectorAll(".share-card-skin-btn[data-sc-skin]").forEach((btn) => {
      const key = themesApi
        ? themesApi.resolveThemeKey(btn.getAttribute("data-sc-skin"))
        : btn.getAttribute("data-sc-skin");
      const act = key === state.skin;
      btn.classList.toggle("active", act);
      btn.setAttribute("aria-pressed", act ? "true" : "false");
    });

    scope.querySelectorAll(".share-card-ratio-btn[data-sc-ratio]").forEach((btn) => {
      const act = btn.getAttribute("data-sc-ratio") === state.ratio;
      btn.classList.toggle("active", act);
      btn.setAttribute("aria-pressed", act ? "true" : "false");
    });

    const labelEl = scope.querySelector("#shareCardTargetLabel");
    const inpEl = scope.querySelector("#shareCardTargetInput");
    const hintEl = scope.querySelector("#shareCardStatusHint");
    const boostBtn = scope.querySelector("#btnShareCardBoost");
    const activeThemeChip = scope.querySelector("#shareCardActiveThemeName");
    const ratioMetaEl = scope.querySelector("#shareCardPreviewMeta");

    if (labelEl) {
      labelEl.innerHTML = isHotlike
        ? '<svg class="sc-inline-ico" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="6" width="20" height="12" rx="4"/><path d="M6 12h4M8 10v4"/><circle cx="15.5" cy="11" r="1"/><circle cx="17.5" cy="13" r="1"/></svg><span>Nhập UID Liên Quân để lấy Độ Hot thật</span>'
        : '<svg class="sc-inline-ico" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"/></svg><span>Nhập @Username hoặc Link Locket Profile</span>';
    }

    if (inpEl) {
      inpEl.inputMode = isHotlike ? "numeric" : "text";
      inpEl.placeholder = isHotlike
        ? "Nhập UID Liên Quân (VD: 1879586756)..."
        : "Nhập @username hoặc link locket.cam/...";
    }

    if (boostBtn) {
      boostBtn.innerHTML = isHotlike
        ? '<svg class="sc-btn-ico" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z"/></svg><span>Tăng Thêm Độ Hot Ngay</span>'
        : '<svg class="sc-btn-ico" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m2 4 3 12h14l3-12-6 7-4-7-4 7-6-7zm3 16h14"/></svg><span>Nâng Locket Gold Cho Nick Này</span>';
    }

    if (activeThemeChip && curTheme) {
      activeThemeChip.textContent = curTheme.name;
    }

    if (ratioMetaEl) {
      const dims = state.ratio === "square" ? "1080 × 1080 px (1:1)" : "1080 × 1920 px (9:16)";
      const themeLabel = curTheme ? curTheme.name : state.skin;
      ratioMetaEl.textContent = `${dims} • ${themeLabel} • PNG HD`;
    }

    if (hintEl) {
      if (isHotlike && state.hotlike.isSample) {
        hintEl.textContent = "Đang hiển thị mẫu xem trước HD. Nhập UID thật để cập nhật tên nhân vật, Độ Hot và danh hiệu tức thì.";
        hintEl.removeAttribute("data-state");
      } else if (!isHotlike && state.locket.isSample) {
        hintEl.textContent = "Đang hiển thị mẫu xem trước HD. Nhập @username Locket thật để tải ảnh đại diện và tạo thẻ Locket Gold VIP.";
        hintEl.removeAttribute("data-state");
      }
    }
  }

  // ==========================================================================
  // AVATAR PROXY LOADER (ZERO TAINTED CANVAS)
  // ==========================================================================
  function loadAvatarViaProxy(rawAvatarUrl, targetMode) {
    const cleanUrl = String(rawAvatarUrl || "").trim();
    const reqSeq = ++gAvatarReqSeq;
    const bucket = targetMode === "hotlike" ? state.hotlike : state.locket;
    bucket.avatarImg = null;

    if (!cleanUrl || !/^https:\/\//i.test(cleanUrl)) {
      renderCard(false);
      return;
    }

    const proxyUrl = `/api/tools/avatar-proxy?url=${encodeURIComponent(cleanUrl)}`;
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = function () {
      if (reqSeq !== gAvatarReqSeq) return;
      bucket.avatarImg = img;
      renderCard(false);
    };
    img.onerror = function () {
      if (reqSeq !== gAvatarReqSeq) return;
      bucket.avatarImg = null;
      renderCard(false);
    };
    img.src = proxyUrl;
  }

  // ==========================================================================
  // REAL PROFILE / UID LOOKUP
  // ==========================================================================
  async function handleLookupSubmit(e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    const root = getStudioRoot();
    if (!root) return;

    const inpEl = root.querySelector("#shareCardTargetInput");
    const btnEl = root.querySelector("#btnShareCardFetch");
    const hintEl = root.querySelector("#shareCardStatusHint");
    const rawVal = String(inpEl ? inpEl.value : "").trim();
    const requestMode = state.mode;
    const isHotlike = requestMode !== "locket";

    if (!rawVal) {
      notify(isHotlike ? "Vui lòng nhập UID Liên Quân trước!" : "Vui lòng nhập @Username hoặc Link Locket!", "warning");
      if (inpEl) inpEl.focus();
      return;
    }

    if (btnEl?.disabled) return;
    let expectedInput = rawVal;
    const isCurrent = () => state.mode === requestMode && String(inpEl?.value || "").trim() === expectedInput;
    const origHtml = btnEl ? btnEl.innerHTML : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.setAttribute("aria-busy", "true");
      btnEl.innerHTML =
        '<span class="sc-spinner" aria-hidden="true"></span><span>Đang lấy dữ liệu...</span>';
    }

    try {
      if (isHotlike) {
        const cleanUid = rawVal;
        if (!/^\d{6,22}$/.test(cleanUid)) {
          throw new Error("UID Liên Quân không hợp lệ (cần 6–22 chữ số).");
        }
        if (inpEl) inpEl.value = cleanUid;
        expectedInput = cleanUid;

        const { res, data } = await fetchJsonSafe(`/api/hotlike/check-uid?uid=${encodeURIComponent(cleanUid)}&mode=fire`);
        if (!isCurrent()) return;
        if (!res.ok || data.ok === false || data.success === false) {
          throw new Error(data.error || data.msg || "Không tìm thấy nhân vật Liên Quân với UID này.");
        }

        const lookupOk = data.verified === true && data.lookup_available !== false && Boolean(data.player_name) && data.current_hot != null && Number.isFinite(Number(data.current_hot));
        const pName = String(data.player_name || data.name || data.ign || "").trim() || `Chiến Binh #${cleanUid.slice(-4)}`;
        const hotVal = data.current_hot != null ? (Number(data.current_hot) || 0) : 0;

        state.hotlike = {
          uid: cleanUid,
          playerName: pName,
          currentHot: hotVal,
          isOnline: Boolean(data.is_online),
          postCount: data.post_count != null ? Number(data.post_count) : null,
          avatarImg: null,
          isSample: !lookupOk,
        };

        const renderer = getRendererApi();
        const rank = renderer ? renderer.getHotlikeRankTier(hotVal) : { title: "VIP" };
        if (hintEl) {
          if (lookupOk) {
            hintEl.textContent = `Đã tra cứu ${state.hotlike.playerName} • Độ Hot: ${hotVal.toLocaleString("vi-VN")} (${rank.title}).`;
            hintEl.setAttribute("data-state", "verified");
          } else {
            hintEl.textContent = data.note || `Đã ghi nhận UID ${cleanUid}. Máy chủ tra cứu tên đang tạm bận — thẻ hiển thị chế độ dự phòng.`;
            hintEl.setAttribute("data-state", "warning");
          }
        }
        renderCard(true);
        notify(lookupOk ? "Đã cập nhật thẻ Độ Hot Liên Quân HD!" : "Đã cập nhật UID lên thẻ (chế độ dự phòng).", lookupOk ? "success" : "info");
      } else {
        const cleanU = cleanLocketUsername(rawVal);
        const validName = /^@?[A-Za-z0-9_.-]{1,64}$/.test(rawVal);
        const validLink = /^(?:https?:\/\/)?(?:www\.)?locket\.cam\/[A-Za-z0-9_.-]{1,64}(?:[/?#].*)?$/i.test(rawVal);
        if (!cleanU || (!validName && !validLink)) {
          throw new Error("Username Locket không hợp lệ.");
        }
        if (inpEl) inpEl.value = cleanU;
        expectedInput = cleanU;

        const { res, data } = await fetchJsonSafe("/api/locket/user-info", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ username: cleanU }),
        });
        if (!isCurrent()) return;
        const profileUid = String(data.user?.uid || "").trim();
        const isValidProfile = data.found !== false && data.user?.found !== false &&
          profileUid && !/^(?:unknown|none|null|undefined|0|không xác định)$/i.test(profileUid) &&
          String(data.user?.username || "").replace(/^@+/, "").toLowerCase() === cleanU.toLowerCase();
        if (!res.ok || !(data.success || data.ok) || !isValidProfile) {
          throw new Error(data.error || data.msg || "Không tìm thấy hồ sơ Locket này.");
        }

        const u = data.user;
        const avUrl = u.profile_picture_url || u.avatar_url || "";
        state.locket = {
          username: String(u.username || cleanU).replace(/^@+/, ""),
          displayName: String(u.display_name || u.first_name || u.username || cleanU).trim(),
          hasGold: Boolean(u.has_gold),
          avatarUrl: avUrl,
          avatarImg: null,
          isSample: false,
        };

        if (hintEl) {
          hintEl.textContent = `Đã tra cứu hồ sơ @${state.locket.username} (${state.locket.displayName}).`;
          hintEl.setAttribute("data-state", "verified");
        }
        loadAvatarViaProxy(avUrl, "locket");
        notify("Đã cập nhật thẻ Locket Gold Profile HD!", "success");
      }
    } catch (err) {
      if (!isCurrent()) return;
      const msg = (err && err.message) || "Không thể lấy dữ liệu tạo thẻ lúc này.";
      if (hintEl) {
        hintEl.textContent = msg;
        hintEl.setAttribute("data-state", "error");
      }
      notify(msg, "error");
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.removeAttribute("aria-busy");
        btnEl.innerHTML = origHtml;
      }
    }
  }

  // ==========================================================================
  // PNG HD EXPORT & 1-TAP WEB SHARE API (iOS / ANDROID / DESKTOP FALLBACK)
  // ==========================================================================
  function getExportFilename() {
    const mode = state.mode === "locket" ? "locket" : "hotlike";
    const ratio = state.ratio === "square" ? "1x1" : "story_9x16";
    const themeSlug = String(state.skin || "vip").replace(/[^a-z0-9_-]/gi, "");
    const idPart =
      mode === "locket"
        ? String(state.locket.username || "profile").replace(/[^a-zA-Z0-9_-]/g, "")
        : String(state.hotlike.uid || "uid").replace(/[^0-9]/g, "");
    return `DTHub_${mode}_${idPart || "vip"}_${themeSlug}_${ratio}.png`;
  }

  function exportCanvasBlob(callback) {
    const canvas = getCanvasEl();
    if (!canvas) {
      callback(null);
      return;
    }

    // Ensure crisp latest frame before export
    renderCard(false);

    const tryExport = (allowRetryWithoutAvatar) => {
      try {
        if (typeof canvas.toBlob === "function") {
          canvas.toBlob(
            function (blob) {
              if (blob) {
                callback(blob);
              } else if (allowRetryWithoutAvatar) {
                state.locket.avatarImg = null;
                state.hotlike.avatarImg = null;
                renderCard(false);
                tryExport(false);
              } else {
                callback(null);
              }
            },
            "image/png",
            1.0
          );
        } else {
          callback(null);
        }
      } catch (_) {
        if (allowRetryWithoutAvatar) {
          state.locket.avatarImg = null;
          state.hotlike.avatarImg = null;
          renderCard(false);
          tryExport(false);
        } else {
          callback(null);
        }
      }
    };

    tryExport(true);
  }

  function triggerBlobDownload(blob, fileName) {
    const url = global.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () {
      try {
        global.URL.revokeObjectURL(url);
      } catch (_) {}
    }, 2500);
  }

  function downloadPng(customToast) {
    exportCanvasBlob(function (blob) {
      if (!blob) {
        notify("Không thể xuất ảnh PNG từ trình duyệt hiện tại.", "error");
        return;
      }
      triggerBlobDownload(blob, getExportFilename());
      const ua = (global.navigator && global.navigator.userAgent) || "";
      const isRestrictedWebView = /Zalo|TikTok|FBAN|FBAV|Instagram/i.test(ua);
      if (isRestrictedWebView) {
        notify("Nếu Zalo/TikTok không tự tải ảnh, hãy nhấn giữ ảnh xem trước để lưu về máy.", "info");
      } else {
        notify(customToast || "Đã tải Thẻ Khoe PNG HD về máy! Sẵn sàng đăng Story.", "success");
      }
    });
  }

  function shareNative() {
    exportCanvasBlob(async function (blob) {
      if (!blob) {
        notify("Không thể xuất ảnh để chia sẻ.", "error");
        return;
      }
      const fileName = getExportFilename();
      const isHotlike = state.mode !== "locket";
      const shareTitle = isHotlike ? "Thẻ Độ Hot Liên Quân • DTHub VIP" : "Thẻ Locket Gold Profile • DTHub VIP";
      const shareText = "Tạo thẻ khoe Story HD 14 giao diện miễn phí tại https://dth206.vercel.app";

      try {
        if (typeof File !== "undefined" && navigator && typeof navigator.share === "function") {
          const pngFile = new File([blob], fileName, { type: "image/png" });
          const payload = { files: [pngFile], title: shareTitle, text: shareText };
          if (typeof navigator.canShare === "function" && navigator.canShare({ files: [pngFile] })) {
            await navigator.share(payload);
            notify("Đã mở bảng chia sẻ Story thành công!", "success");
            return;
          }
        }
      } catch (err) {
        if (err && err.name === "AbortError") return;
      }

      triggerBlobDownload(blob, fileName);
      notify("Thiết bị chưa hỗ trợ chia sẻ tệp trực tiếp — đã tự động tải ảnh PNG HD về máy!", "info");
    });
  }

  function handleBoostClick() {
    const isHotlike = state.mode !== "locket";
    if (typeof global.switchTab === "function") {
      if (isHotlike) {
        global.switchTab("hotlike");
        const uidEl = document.getElementById("hotLikeUid");
        if (uidEl) {
          if (!state.hotlike.isSample && state.hotlike.uid) {
            uidEl.value = state.hotlike.uid;
            uidEl.dispatchEvent(new Event("input", { bubbles: true }));
          }
          setTimeout(function () {
            uidEl.focus();
          }, 120);
        }
        notify("Đã chuyển sang Tăng Hot Liên Quân — chọn gói để bứt phá Độ Hot ngay!", "success");
      } else {
        global.switchTab("locket");
        const lkEl = document.getElementById("locketUserInput");
        if (lkEl) {
          if (!state.locket.isSample && state.locket.username) {
            lkEl.value = state.locket.username;
            lkEl.dispatchEvent(new Event("input", { bubbles: true }));
          }
          setTimeout(function () {
            lkEl.focus();
          }, 120);
        }
        notify("Đã chuyển sang Nâng Cấp Locket Gold — sẵn sàng kích hoạt Gold VIP!", "success");
      }
      return;
    }

    // Standalone SEO tool page navigation fallback
    global.location.href = isHotlike ? "/?tab=hotlike" : "/?tab=locket";
  }

  // ==========================================================================
  // PUBLIC STATE MUTATORS
  // ==========================================================================
  function setMode(nextMode) {
    const normalized = nextMode === "locket" ? "locket" : "hotlike";
    if (state.mode === normalized) return;
    state.mode = normalized;
    const root = getStudioRoot();
    const inp = root ? root.querySelector("#shareCardTargetInput") : null;
    if (inp) {
      inp.value =
        normalized === "locket"
          ? state.locket.isSample
            ? ""
            : state.locket.username
          : state.hotlike.isSample
            ? ""
            : state.hotlike.uid;
    }
    syncUi(root);
    renderCard(false);
  }

  function setGroup(nextGroup) {
    const themesApi = getThemesApi();
    const valid = themesApi && themesApi.GROUPS.some((g) => g.key === nextGroup) ? nextGroup : "all";
    if (state.group === valid) return;
    state.group = valid;
    const root = getStudioRoot();
    if (root) {
      buildThemeGrid(root);
      syncUi(root);
    }
  }

  function setTheme(nextThemeKey) {
    const themesApi = getThemesApi();
    const resolved = themesApi ? themesApi.resolveThemeKey(nextThemeKey) : String(nextThemeKey || "titanium_gold");
    if (state.skin === resolved) return;
    state.skin = resolved;
    const root = getStudioRoot();
    syncUi(root);
    renderCard(false);
  }

  function setRatio(nextRatio) {
    const normalized = nextRatio === "square" || nextRatio === "1:1" ? "square" : "story";
    if (state.ratio === normalized) return;
    state.ratio = normalized;
    const root = getStudioRoot();
    syncUi(root);
    renderCard(false);
  }

  // ==========================================================================
  // INITIALIZATION & EVENT DELEGATION
  // ==========================================================================
  function init(options) {
    const root = getStudioRoot();
    if (!root) return false;

    const opts = options && typeof options === "object" ? options : {};
    if (opts.defaultMode && gBoundRoot !== root) {
      state.mode = opts.defaultMode === "locket" ? "locket" : "hotlike";
    }
    if (opts.defaultTheme && gBoundRoot !== root) {
      const api = getThemesApi();
      state.skin = api ? api.resolveThemeKey(opts.defaultTheme) : opts.defaultTheme;
    }

    const groupBar = root.querySelector("#shareCardGroupBar");
    if (groupBar && !groupBar.children.length) {
      buildGroupFilterBar(root);
    }
    const themeGrid = root.querySelector("#shareCardThemeGrid");
    if (themeGrid && !themeGrid.children.length) {
      buildThemeGrid(root);
    }

    syncUi(root);
    renderCard(true);

    if (gBoundRoot === root) return true;
    gBoundRoot = root;

    const form = root.querySelector("#shareCardLookupForm");
    if (form) {
      form.addEventListener("submit", handleLookupSubmit);
      const inp = form.querySelector("#shareCardTargetInput");
      if (inp) {
        inp.addEventListener("keydown", function (ev) {
          // Guard Vietnamese / CJK IME composition so Enter doesn't accidentally submit mid-word
          if (ev.isComposing || ev.keyCode === 229) return;
        });
      }
    }

    root.addEventListener("click", function (e) {
      const modeBtn = e.target.closest(".share-card-mode-btn[data-sc-mode]");
      if (modeBtn) {
        e.preventDefault();
        setMode(modeBtn.getAttribute("data-sc-mode"));
        return;
      }

      const groupBtn = e.target.closest(".sc-group-pill[data-sc-group]");
      if (groupBtn) {
        e.preventDefault();
        setGroup(groupBtn.getAttribute("data-sc-group"));
        if (typeof groupBtn.scrollIntoView === "function") {
          try {
            groupBtn.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
          } catch (_) {}
        }
        return;
      }

      const skinBtn = e.target.closest(".share-card-skin-btn[data-sc-skin]");
      if (skinBtn) {
        e.preventDefault();
        setTheme(skinBtn.getAttribute("data-sc-skin"));
        return;
      }

      const ratioBtn = e.target.closest(".share-card-ratio-btn[data-sc-ratio]");
      if (ratioBtn) {
        e.preventDefault();
        setRatio(ratioBtn.getAttribute("data-sc-ratio"));
        return;
      }
    });

    // Keyboard arrow navigation inside mode tablist
    const modeSwitch = root.querySelector(".share-card-mode-switch");
    if (modeSwitch) {
      modeSwitch.addEventListener("keydown", function (e) {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        const tabs = Array.from(modeSwitch.querySelectorAll(".share-card-mode-btn[data-sc-mode]"));
        const idx = tabs.indexOf(document.activeElement);
        if (idx < 0 || !tabs.length) return;
        e.preventDefault();
        const nextIdx = e.key === "ArrowRight" ? (idx + 1) % tabs.length : (idx - 1 + tabs.length) % tabs.length;
        const nextBtn = tabs[nextIdx];
        nextBtn.focus();
        setMode(nextBtn.getAttribute("data-sc-mode"));
      });
    }

    const btnDl = root.querySelector("#btnShareCardDownload");
    if (btnDl) btnDl.addEventListener("click", function () { downloadPng(); });

    const btnShare = root.querySelector("#btnShareCardNative");
    if (btnShare) btnShare.addEventListener("click", shareNative);

    const btnBoost = root.querySelector("#btnShareCardBoost");
    if (btnBoost) btnBoost.addEventListener("click", handleBoostClick);

    return true;
  }

  function autoBoot() {
    const root = getStudioRoot();
    if (!root) return;
    const defaultMode = root.getAttribute("data-default-mode") || "hotlike";
    init({ defaultMode });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", autoBoot, { once: true });
    } else {
      autoBoot();
    }
  }

  global.DthShareCardController = {
    init,
    render: renderCard,
    setMode,
    setGroup,
    setTheme,
    setRatio,
    downloadPng,
    shareNative,
    handleBoostClick,
    getState: function () {
      return state;
    },
  };

  // Backwards-compatible global hooks for app.js tab switchers
  global.renderShareCardCanvas = function () {
    return renderCard(false);
  };
})(typeof window !== "undefined" ? window : globalThis);
