/**
 * DTHub AOV Mod Hub Controller
 * Hash Routing: #/catalog, #/mods, #/merge, #/patch, #/files, #/settings
 * Giu file .zip in-memory de truyen xuyen suot giua cac tab khong can tai xuong roi chon lai.
 */
(function () {
  "use strict";

  const VALID_ROUTES = new Set(["catalog", "mods", "merge", "patch", "files", "settings"]);

  const TEXT_PREVIEW_EXTS = new Set([
    "json", "txt", "xml", "ini", "cfg", "lua", "plist",
    "csv", "yaml", "yml", "properties", "conf", "toml", "md", "log",
  ]);
  const IMAGE_PREVIEW_EXTS = new Set(["png", "jpg", "jpeg", "webp", "gif", "bmp", "svg"]);
  const AUDIO_PREVIEW_EXTS = new Set(["ogg", "wav", "mp3", "m4a", "aac"]);

  const state = {
    route: "catalog",
    isAdmin: false,
    mods: [],
    activeCategory: "all",
    searchQuery: "",
    camFilter: "",
    selectedModIds: new Set(),
    mergeQueue: [],
    lastMerged: null,
    patchMode: "normalize-zip",
    patchResult: null,
    lastHeaderReportText: "",
    explorer: null,
    explorerRequestId: 0,
    previewObjectUrls: [],
  };

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(raw) {
    return String(raw == null ? "" : raw)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (!Number.isFinite(n) || n <= 0) return "0 B";
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / (1024 * 1024)).toFixed(2) + " MB";
  }

  function getExt(path) {
    const idx = String(path || "").lastIndexOf(".");
    return idx >= 0 ? String(path).slice(idx + 1).toLowerCase() : "";
  }

  function showToast(message, kind) {
    const stack = $("mhToastContainer");
    if (!stack) return;
    const item = document.createElement("div");
    item.className = "mh-toast" + (kind === "error" ? " is-error" : (kind === "success" ? " is-success" : ""));
    const iconCls = kind === "error"
      ? "fa-solid fa-circle-xmark"
      : (kind === "success" ? "fa-solid fa-circle-check" : "fa-solid fa-circle-info");
    item.innerHTML = '<i class="' + iconCls + '" aria-hidden="true"></i><span>' + escapeHtml(message) + "</span>";
    stack.appendChild(item);
    setTimeout(function () {
      if (item.parentNode) item.parentNode.removeChild(item);
    }, 4200);
  }

  function triggerBlobDownload(bytes, fileName, mimeType) {
    const blob = bytes instanceof Blob ? bytes : new Blob([bytes], { type: mimeType || "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName || "mod_package.zip";
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 3000);
  }

  function revokePreviewObjectUrls() {
    const previewPane = $("mhFilesPreviewPane");
    if (previewPane) {
      const mediaEls = previewPane.querySelectorAll("audio, video");
      for (let i = 0; i < mediaEls.length; i += 1) {
        try {
          mediaEls[i].pause();
          mediaEls[i].removeAttribute("src");
          mediaEls[i].load();
        } catch (_) {}
      }
    }
    while (state.previewObjectUrls.length > 0) {
      const u = state.previewObjectUrls.pop();
      try { URL.revokeObjectURL(u); } catch (_) {}
    }
  }

  function registerPreviewObjectUrl(blob) {
    const u = URL.createObjectURL(blob);
    state.previewObjectUrls.push(u);
    return u;
  }

  function closeMobileSidebar() {
    const sb = $("mhSidebar");
    const bd = $("mhSidebarBackdrop");
    if (sb) sb.classList.remove("is-open");
    if (bd) bd.classList.remove("is-open");
  }

  function openMobileSidebar() {
    const sb = $("mhSidebar");
    const bd = $("mhSidebarBackdrop");
    if (sb) sb.classList.add("is-open");
    if (bd) bd.classList.add("is-open");
  }

  // ========================================================================
  // HASH ROUTING
  // ========================================================================
  function parseRouteFromHash() {
    const raw = String(window.location.hash || "#/catalog").replace(/^#\/?/, "").split("?")[0].trim().toLowerCase();
    return VALID_ROUTES.has(raw) ? raw : "catalog";
  }

  function applyRoute(routeName) {
    const prevRoute = state.route;
    state.route = VALID_ROUTES.has(routeName) ? routeName : "catalog";
    if (prevRoute === "files" && state.route !== "files") {
      revokePreviewObjectUrls();
    }
    const views = document.querySelectorAll("[data-route-view]");
    for (let i = 0; i < views.length; i += 1) {
      const el = views[i];
      el.classList.toggle("is-active", el.getAttribute("data-route-view") === state.route);
    }
    const navs = document.querySelectorAll(".mh-nav-item[data-route]");
    for (let i = 0; i < navs.length; i += 1) {
      const nav = navs[i];
      nav.classList.toggle("is-active", nav.getAttribute("data-route") === state.route);
    }
    closeMobileSidebar();
    if (state.route === "catalog" || state.route === "settings") {
      refreshStorageAndDashboardStats();
    } else if (state.route === "files" && state.explorer && state.explorer.selectedPath) {
      previewExplorerFile(state.explorer.selectedPath);
    }
  }

  function navigateTo(routeName) {
    const target = "#/".concat(VALID_ROUTES.has(routeName) ? routeName : "catalog");
    if (window.location.hash !== target) {
      window.location.hash = target;
    } else {
      applyRoute(routeName);
    }
  }

  // ========================================================================
  // ADMIN AUTH CHECK (DTHub Session / X-Admin-Token)
  // ========================================================================
  async function checkAdminSession() {
    const headers = {};
    try {
      const tok = String(sessionStorage.getItem("dth_admin_token") || "").trim();
      if (tok) headers["X-Admin-Token"] = tok;
    } catch (_) {}

    try {
      const res = await fetch("/api/tools/mod-aov/session", {
        method: "GET",
        credentials: "same-origin",
        headers: headers,
      });
      if (res.ok) {
        const data = await res.json();
        state.isAdmin = Boolean(data && data.is_admin);
      } else {
        state.isAdmin = false;
      }
    } catch (_) {
      state.isAdmin = false;
    }
    syncAdminUi();
  }

  function syncAdminUi() {
    const adminActions = $("mhAdminModsActions");
    if (adminActions) adminActions.hidden = !state.isAdmin;
    renderModsGrid();
  }

  // ========================================================================
  // DASHBOARD & SETTINGS METRICS
  // ========================================================================
  async function refreshStorageAndDashboardStats() {
    const repo = window.DTHModStorage.repository;
    const stats = await repo.getUsageStats();

    if ($("mhNavModsCount")) $("mhNavModsCount").textContent = String(state.mods.length);
    if ($("mhNavMergeCount")) $("mhNavMergeCount").textContent = String(state.mergeQueue.length);
    if ($("mhCatalogTotalMods")) $("mhCatalogTotalMods").textContent = state.mods.length + " gói";
    if ($("mhCatalogQueueCount")) $("mhCatalogQueueCount").textContent = state.mergeQueue.length + " gói";
    if ($("mhCatalogStorageBytes")) $("mhCatalogStorageBytes").textContent = formatBytes(stats.usedBytes);

    const storageText = $("mhSettingsStorageText");
    const storageBar = $("mhSettingsStorageBar");
    if (storageText) {
      const quotaLabel = stats.quotaBytes > 0 ? " / Giới hạn trình duyệt " + formatBytes(stats.quotaBytes) : "";
      storageText.textContent =
        "Đang lưu " + stats.count + " gói mod trong " + stats.backend +
        " • Tổng dung lượng: " + formatBytes(stats.usedBytes) + quotaLabel;
    }
    if (storageBar) {
      const pct = stats.quotaBytes > 0
        ? Math.min(100, Math.max(2, (stats.usedBytes / stats.quotaBytes) * 100))
        : (stats.usedBytes > 0 ? 18 : 2);
      storageBar.style.width = pct.toFixed(1) + "%";
    }
  }

  // ========================================================================
  // KHO MOD (#/mods)
  // ========================================================================
  function getFilteredMods() {
    const q = state.searchQuery.trim().toLowerCase();
    return state.mods.filter(function (m) {
      if (state.activeCategory !== "all" && m.category !== state.activeCategory) return false;
      if (state.camFilter && m.camLevel !== state.camFilter) return false;
      if (q) {
        const hay = [m.name, m.hero, m.skin, m.category, m.camLevel, m.format, m.description]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderCategoryPills() {
    const container = $("mhCategoryPills");
    if (!container) return;
    const cats = window.DTHModStorage.CATEGORIES;
    const counts = new Map();
    for (let i = 0; i < cats.length; i += 1) counts.set(cats[i].id, 0);
    counts.set("all", state.mods.length);
    for (let i = 0; i < state.mods.length; i += 1) {
      const c = state.mods[i].category;
      counts.set(c, (counts.get(c) || 0) + 1);
    }

    container.innerHTML = cats
      .map(function (c) {
        const active = c.id === state.activeCategory ? " is-active" : "";
        return (
          '<button type="button" class="mh-pill' + active + '" data-cat="' + escapeHtml(c.id) + '" role="tab" aria-selected="' + (c.id === state.activeCategory ? "true" : "false") + '">' +
          "<span>" + escapeHtml(c.label) + "</span>" +
          '<span class="mh-pill-count mh-mono">' + (counts.get(c.id) || 0) + "</span>" +
          "</button>"
        );
      })
      .join("");
  }

  function updateStickyModsBar() {
    let selectedSize = 0;
    let selectedCount = 0;
    state.mods.forEach(function (m) {
      if (state.selectedModIds.has(m.id)) {
        selectedCount += 1;
        selectedSize += Number(m.sizeBytes || 0);
      }
    });
    if ($("mhSelectedModsLabel")) $("mhSelectedModsLabel").textContent = "Đã chọn " + selectedCount + " gói";
    if ($("mhSelectedModsSize")) $("mhSelectedModsSize").textContent = "Dung lượng tạm tính: " + formatBytes(selectedSize);
    if ($("mhBtnBundleSelected")) $("mhBtnBundleSelected").disabled = selectedCount === 0;
    if ($("mhBtnPushToMerge")) $("mhBtnPushToMerge").disabled = selectedCount === 0;
  }

  function renderModsGrid() {
    renderCategoryPills();
    updateStickyModsBar();
    const grid = $("mhModsGrid");
    if (!grid) return;
    const filtered = getFilteredMods();

    if (filtered.length === 0) {
      if (state.camFilter) {
        grid.innerHTML = '<div class="mh-empty" style="grid-column:1/-1;"><strong>0 gói — Không có mức cam nào khớp.</strong></div>';
      } else if (state.mods.length === 0) {
        const adminHint = state.isAdmin
          ? 'Bấm nút <strong>"Tạo gói .zip mẫu"</strong> hoặc <strong>"Up File"</strong> ở góc trên để nạp gói vào Kho Mod.'
          : "Kho mod hiện chưa có gói nào. Kho chỉ lưu trên trình duyệt này; không đồng bộ sang thiết bị khác.";
        grid.innerHTML = '<div class="mh-empty" style="grid-column:1/-1;">' + adminHint + "</div>";
      } else {
        grid.innerHTML = '<div class="mh-empty" style="grid-column:1/-1;">Không có gói mod nào khớp bộ lọc tìm kiếm hiện tại.</div>';
      }
      return;
    }

    const catLabelMap = {};
    window.DTHModStorage.CATEGORIES.forEach(function (c) {
      catLabelMap[c.id] = c.label;
    });

    grid.innerHTML = filtered
      .map(function (mod) {
        const isSel = state.selectedModIds.has(mod.id);
        const heroSkin = [mod.hero, mod.skin].filter(Boolean).join(" • ") || "Gói Mod Liên Quân";
        const adminBtns = state.isAdmin
          ? '<button type="button" class="mh-btn mh-btn-sm" data-edit-mod="' + escapeHtml(mod.id) + '">Sửa</button>' +
            '<button type="button" class="mh-btn mh-btn-danger mh-btn-sm" data-delete-mod="' + escapeHtml(mod.id) + '">Xoá</button>'
          : "";
        return (
          '<article class="mh-mod-card' + (isSel ? " is-selected" : "") + '" data-mod-card="' + escapeHtml(mod.id) + '">' +
            '<div class="mh-mod-card-top">' +
              '<label class="mh-mod-check-wrap">' +
                '<input type="checkbox" class="mh-mod-check" data-select-mod="' + escapeHtml(mod.id) + '"' + (isSel ? " checked" : "") + ">" +
                "<div>" +
                  '<h3 class="mh-mod-title">' + escapeHtml(mod.name) + "</h3>" +
                  '<div class="mh-mod-sub">' + escapeHtml(heroSkin) + "</div>" +
                "</div>" +
              "</label>" +
            "</div>" +
            '<div class="mh-badges">' +
              '<span class="mh-badge mh-badge-gold">' + escapeHtml(catLabelMap[mod.category] || mod.category) + "</span>" +
              (mod.camLevel ? '<span class="mh-badge mh-badge-success">' + escapeHtml(mod.camLevel) + "</span>" : "") +
              '<span class="mh-badge mh-mono">' + escapeHtml(mod.format || ".zip") + "</span>" +
              '<span class="mh-badge mh-mono">' + formatBytes(mod.sizeBytes) + "</span>" +
            "</div>" +
            (mod.description ? '<p class="mh-lead" style="font-size:0.8rem;">' + escapeHtml(mod.description) + "</p>" : "") +
            '<div class="mh-mod-card-actions">' +
              '<button type="button" class="mh-btn mh-btn-sm mh-btn-primary" data-inspect-mod="' + escapeHtml(mod.id) + '">' +
                '<i class="fa-solid fa-folder-tree" aria-hidden="true"></i> <span>Xem gói</span>' +
              "</button>" +
              '<div style="display:flex;gap:6px;flex-wrap:wrap;">' + adminBtns + "</div>" +
            "</div>" +
          "</article>"
        );
      })
      .join("");
  }

  async function reloadModsCatalog() {
    state.mods = await window.DTHModStorage.repository.listMods();
    const validIds = new Set(state.mods.map((m) => m.id));
    state.selectedModIds.forEach(function (id) {
      if (!validIds.has(id)) state.selectedModIds.delete(id);
    });
    renderModsGrid();
    refreshStorageAndDashboardStats();
  }

  async function inspectModById(id) {
    const meta = state.mods.find((m) => m.id === id);
    const bytes = await window.DTHModStorage.repository.getModBinary(id);
    if (!meta || !bytes) {
      showToast("Không tìm thấy dữ liệu tệp trong IndexedDB.", "error");
      return;
    }
    await openBytesInExplorer(meta.fileName || meta.name + (meta.format || ".zip"), bytes);
    navigateTo("files");
  }

  async function bundleSelectedModsAsSeparateFiles() {
    const selected = state.mods.filter((m) => state.selectedModIds.has(m.id));
    if (selected.length === 0) return;

    try {
      const masterZip = new window.JSZip();
      for (let i = 0; i < selected.length; i += 1) {
        const meta = selected[i];
        const bin = await window.DTHModStorage.repository.getModBinary(meta.id);
        if (!bin) continue;
        const entryName = meta.fileName || (meta.name.replace(/[^\w\-. ]+/g, "_") + (meta.format || ".zip"));
        masterZip.file(entryName, bin, { compression: "STORE" });
      }
      const outBytes = await masterZip.generateAsync({ type: "uint8array" });
      triggerBlobDownload(outBytes, "DTHub_KhoMod_TongHop_" + selected.length + "Goi.zip", "application/zip");
      showToast("Đã đóng gói " + selected.length + " tệp riêng biệt thành công.", "success");
    } catch (err) {
      showToast("Lỗi tạo gói tổng: " + (err && err.message ? err.message : err), "error");
    }
  }

  async function pushSelectedModsToMerge() {
    const selected = state.mods.filter((m) => state.selectedModIds.has(m.id));
    if (selected.length === 0) return;

    let added = 0;
    let skipped = 0;
    for (let i = 0; i < selected.length; i += 1) {
      const meta = selected[i];
      const bin = await window.DTHModStorage.repository.getModBinary(meta.id);
      if (!bin) continue;

      let zipBytes = bin;
      let displayName = meta.fileName || (meta.name + (meta.format || ".zip"));
      if (String(meta.format || "").toLowerCase() === ".3105") {
        try {
          const unpacked = await window.DTHModCrypto3105.unpack3105ToZip(bin, "");
          zipBytes = unpacked.outputBytes;
          displayName = displayName.replace(/\.3105$/i, ".zip");
        } catch (_) {
          skipped += 1;
          continue;
        }
      } else if (String(meta.format || "").toLowerCase() === ".ipa") {
        skipped += 1;
        continue;
      }

      try {
        await addZipBytesToMergeQueue(displayName, zipBytes);
        added += 1;
      } catch (_) {
        skipped += 1;
      }
    }

    if (added > 0) {
      showToast("Đã đẩy " + added + " gói .zip sang mục Gộp File." + (skipped ? " (Bỏ qua " + skipped + " gói không hỗ trợ gộp trực tiếp)" : ""), "success");
      navigateTo("merge");
    } else {
      showToast("Không có gói .zip hợp lệ nào để đẩy sang Gộp File.", "error");
    }
  }

  // Admin Modal CRUD
  function openUpFileModal(editId) {
    if (!state.isAdmin) {
      return;
    }
    const modal = $("mhUpFileModal");
    if (!modal) return;
    const mod = editId ? state.mods.find((m) => m.id === editId) : null;
    $("mhFormModId").value = mod ? mod.id : "";
    $("mhFormModName").value = mod ? mod.name : "";
    $("mhFormModHero").value = mod ? (mod.hero || "") : "";
    $("mhFormModSkin").value = mod ? (mod.skin || "") : "";
    $("mhFormModCategory").value = mod ? mod.category : "skin-aov-hok";
    $("mhFormModCamLevel").value = mod ? (mod.camLevel || "") : "";
    $("mhFormModDesc").value = mod ? (mod.description || "") : "";
    $("mhFormModFile").value = "";
    $("mhFormFileRequiredMark").textContent = mod ? "(tuỳ chọn nếu giữ tệp cũ)" : "*";
    $("mhUpFileModalTitle").textContent = mod ? "Cập nhật gói Mod" : "Đăng gói mới vào Kho Mod";
    modal.hidden = false;
  }

  function closeUpFileModal() {
    const modal = $("mhUpFileModal");
    if (modal) modal.hidden = true;
  }

  async function handleUpFileSubmit(ev) {
    ev.preventDefault();
    if (!state.isAdmin) return;

    const editId = $("mhFormModId").value.trim();
    const name = $("mhFormModName").value.trim();
    const hero = $("mhFormModHero").value.trim();
    const skin = $("mhFormModSkin").value.trim();
    const category = $("mhFormModCategory").value;
    const camLevel = $("mhFormModCamLevel").value;
    const description = $("mhFormModDesc").value.trim();
    const fileInput = $("mhFormModFile");
    const file = fileInput && fileInput.files ? fileInput.files[0] : null;

    if (!name) {
      showToast("Vui lòng nhập tên gói Mod.", "error");
      return;
    }
    if (!editId && !file) {
      showToast("Vui lòng chọn tệp .zip, .3105 hoặc .ipa.", "error");
      return;
    }

    try {
      let bytes = null;
      let fileName = null;
      let format = null;
      let fileCount = undefined;

      if (file) {
        window.DTHModNormalizer.assertArchiveBytes(file);
        if (!["zip", "3105", "ipa"].includes(getExt(file.name))) throw new Error("Chỉ hỗ trợ .zip, .3105 và .ipa.");
        const buf = await file.arrayBuffer();
        bytes = new Uint8Array(buf);
        fileName = file.name;
        const ext = getExt(file.name);
        format = ext ? "." + ext : ".zip";
        if (ext === "zip" || ext === "ipa") {
          try {
            const z = await window.JSZip.loadAsync(bytes, {
              decodeFileName: window.DTHModNormalizer.decodeZipFileName,
            });
            window.DTHModNormalizer.assertZipBudget(z);
            let cnt = 0;
            z.forEach(function (rel, entry) {
              if (!window.DTHModNormalizer.isJunkPath(rel, entry.dir)) cnt += 1;
            });
            fileCount = cnt;
          } catch (err) {
            throw new Error("Không thể đọc tệp " + format + ": " + (err.message || "Tệp nén không hợp lệ."));
          }
        } else {
          fileCount = 1;
        }
      }

      if (editId) {
        const patch = {
          name: name,
          hero: hero,
          skin: skin,
          category: category,
          camLevel: camLevel,
          description: description,
        };
        if (fileName) patch.fileName = fileName;
        if (format) patch.format = format;
        if (fileCount !== undefined) patch.fileCount = fileCount;
        await window.DTHModStorage.repository.updateMod(editId, patch, bytes);
        showToast("Đã cập nhật gói mod \"" + name + "\".", "success");
      } else {
        await window.DTHModStorage.repository.createMod(
          {
            name: name,
            hero: hero,
            skin: skin,
            category: category,
            camLevel: camLevel,
            format: format,
            fileName: fileName,
            fileCount: fileCount || 1,
            description: description,
          },
          bytes
        );
        showToast("Đã lưu gói \"" + name + "\" trên trình duyệt này.", "success");
      }

      closeUpFileModal();
      await reloadModsCatalog();
    } catch (err) {
      showToast(err && err.message ? err.message : "Không thể lưu gói mod.", "error");
    }
  }

  // ========================================================================
  // GOP FILE (#/merge)
  // ========================================================================
  async function addZipBytesToMergeQueue(fileName, uint8Bytes) {
    window.DTHModNormalizer.assertArchiveBytes(uint8Bytes);
    if (state.mergeQueue.length >= 12 || state.mergeQueue.reduce((sum, item) => sum + item.sizeBytes, 0) + uint8Bytes.byteLength > 96 * 1024 * 1024) {
      throw new Error("Hàng đợi tối đa 12 gói và 96 MB.");
    }
    const z = await window.JSZip.loadAsync(uint8Bytes, {
      decodeFileName: window.DTHModNormalizer.decodeZipFileName,
    });
    window.DTHModNormalizer.assertZipBudget(z);
    const previewPaths = [];
    z.forEach(function (rel, entry) {
      if (!window.DTHModNormalizer.isJunkPath(rel, entry.dir)) {
        previewPaths.push(rel);
      }
    });
    if (previewPaths.length === 0) {
      throw new Error("Gói \"" + fileName + "\" không có tệp hợp lệ nào.");
    }
    state.mergeQueue.push({
      id: "mq_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 7),
      name: fileName,
      bytes: uint8Bytes,
      sizeBytes: uint8Bytes.byteLength,
      fileCount: previewPaths.length,
      previewPaths: previewPaths,
    });
    renderMergeQueue();
    refreshStorageAndDashboardStats();
  }

  async function handleMergeFilesSelected(fileList) {
    if (!fileList || fileList.length === 0) return;
    let okCount = 0;
    for (let i = 0; i < fileList.length; i += 1) {
      const f = fileList[i];
      try {
        window.DTHModNormalizer.assertArchiveBytes(f);
        const bytes = new Uint8Array(await f.arrayBuffer());
        await addZipBytesToMergeQueue(f.name, bytes);
        okCount += 1;
      } catch (err) {
        showToast("Bỏ qua " + f.name + ": " + (err && err.message ? err.message : "file hỏng"), "error");
      }
    }
    if (okCount > 0) {
      showToast("Đã thêm " + okCount + " gói .zip vào hàng đợi gộp.", "success");
    }
  }

  function renderMergeQueue() {
    const listEl = $("mhMergeQueueList");
    const hasItems = state.mergeQueue.length > 0;
    if ($("mhBtnClearMergeQueue")) $("mhBtnClearMergeQueue").disabled = !hasItems;
    if ($("mhBtnStartMerge")) $("mhBtnStartMerge").disabled = !hasItems;
    if ($("mhBtnInspectFirstQueued")) $("mhBtnInspectFirstQueued").disabled = !hasItems;
    if ($("mhBtnInspectMerged")) $("mhBtnInspectMerged").disabled = !state.lastMerged;

    if (!listEl) return;
    if (!hasItems) {
      listEl.innerHTML = '<div class="mh-empty">Chưa có gói .zip nào trong hàng đợi. Kéo thả tệp .zip hoặc đẩy gói từ Kho Mod sang.</div>';
      return;
    }

    listEl.innerHTML = state.mergeQueue
      .map(function (pkg, idx) {
        return (
          '<div class="mh-pkg-row">' +
            '<div class="mh-pkg-meta">' +
              "<strong>" + (idx + 1) + ". " + escapeHtml(pkg.name) + "</strong>" +
              '<small class="mh-mono">' + formatBytes(pkg.sizeBytes) + " • " + pkg.fileCount + " tệp nội dung</small>" +
            "</div>" +
            '<div class="mh-pkg-btns">' +
              '<button type="button" class="mh-btn mh-btn-sm" data-mq-up="' + idx + '"' + (idx === 0 ? " disabled" : "") + ' aria-label="Di chuyển lên"><i class="fa-solid fa-arrow-up"></i></button>' +
              '<button type="button" class="mh-btn mh-btn-sm" data-mq-down="' + idx + '"' + (idx === state.mergeQueue.length - 1 ? " disabled" : "") + ' aria-label="Di chuyển xuống"><i class="fa-solid fa-arrow-down"></i></button>' +
              '<button type="button" class="mh-btn mh-btn-sm" data-mq-tree="' + idx + '"><i class="fa-solid fa-sitemap"></i> Xem nhanh</button>' +
              '<button type="button" class="mh-btn mh-btn-danger mh-btn-sm" data-mq-remove="' + idx + '" aria-label="Xoá gói"><i class="fa-solid fa-xmark"></i></button>' +
            "</div>" +
          "</div>"
        );
      })
      .join("");
  }

  async function runMergeProcess() {
    if (state.mergeQueue.length === 0) return;
    const progressWrap = $("mhMergeProgressWrap");
    const progressLabel = $("mhMergeProgressLabel");
    const progressPct = $("mhMergeProgressPct");
    const progressBar = $("mhMergeProgressBar");
    const statsGrid = $("mhMergeStatsGrid");
    const dlBtn = $("mhBtnDownloadMerged");

    if (progressWrap) progressWrap.hidden = false;
    if (statsGrid) statsGrid.hidden = true;
    if (dlBtn) dlBtn.hidden = true;
    $("mhBtnStartMerge").disabled = true;

    try {
      const result = await window.DTHModMerger.mergeModPackages(state.mergeQueue, {
        outputName: "DTHub_AOV_Merged_" + state.mergeQueue.length + "Goi.zip",
        onProgress: function (pct, statusText) {
          const clamped = Math.max(0, Math.min(100, Math.round(pct || 0)));
          if (progressLabel) progressLabel.textContent = statusText || "Đang xử lý...";
          if (progressPct) progressPct.textContent = clamped + "%";
          if (progressBar) progressBar.style.width = clamped + "%";
        },
      });

      state.lastMerged = result;
      if ($("mhStatMergedCount")) $("mhStatMergedCount").textContent = String(result.stats.mergedPackagesCount);
      if ($("mhStatOutFiles")) $("mhStatOutFiles").textContent = String(result.stats.outputFilesCount);
      if ($("mhStatAdditive")) $("mhStatAdditive").textContent = String(result.stats.additiveCollisionsCount);
      if ($("mhStatOutBytes")) $("mhStatOutBytes").textContent = formatBytes(result.stats.outputByteLength);

      if (statsGrid) statsGrid.hidden = false;
      if (dlBtn) dlBtn.hidden = false;
      if ($("mhBtnInspectMerged")) $("mhBtnInspectMerged").disabled = false;
      showToast("Đã gộp thành công " + result.stats.mergedPackagesCount + " gói (" + result.stats.outputFilesCount + " tệp trong Resources/).", "success");
    } catch (err) {
      showToast("Gộp thất bại: " + (err && err.message ? err.message : err), "error");
    } finally {
      $("mhBtnStartMerge").disabled = state.mergeQueue.length === 0;
    }
  }

  // ========================================================================
  // CHUYEN DOI HAI CHIEU (#/patch)
  // ========================================================================
  function renderPatchAnalyzer(report, projectMeta) {
    const box = $("mhPatchAnalyzerBox");
    const sumEl = $("mhAnalyzerSummary");
    const detEl = $("mhAnalyzerDetails");
    const hexEl = $("mhAnalyzerHexDump");
    if (!box || !report) return;

    const copyLines = [
      "Format: " + report.format + " — " + report.formatLabel,
      "Size: " + report.sizeBytes + " bytes (" + formatBytes(report.sizeBytes) + ")",
      "Entropy: " + report.entropyTotal + "/8.0 (head64: " + report.entropyHead64 + ")",
      "PK\\x03\\x04 offset: " + (report.zipOffset >= 0 ? report.zipOffset : "none"),
    ];

    const detailRows = [
      "<div><strong>Định dạng nhận diện:</strong> " + escapeHtml(report.formatLabel) + "</div>",
      "<div><strong>Kích thước:</strong> <span class=\"mh-mono\">" + report.sizeBytes + " bytes (" + formatBytes(report.sizeBytes) + ")</span> • <strong>Entropy:</strong> <span class=\"mh-mono\">" + report.entropyTotal + " / 8.0</span> • <strong>Chữ ký PK\\x03\\x04:</strong> <span class=\"mh-mono\">" + (report.zipOffset >= 0 ? "offset " + report.zipOffset : "không tìm thấy") + "</span></div>",
    ];

    if (report.envelope) {
      const env = report.envelope;
      const fpCheck = report.fingerprintValid === null
        ? "cần mật khẩu để đối chiếu"
        : (report.fingerprintValid ? "KHỚP SHA-256" : "SAI LỆCH");
      detailRows.push(
        "<div><strong>Envelope 3105PATCH:</strong> schemaVersion=<span class=\"mh-mono\">" + env.schemaVersion +
        "</span> • packageID=<span class=\"mh-mono\">" + escapeHtml(env.packageID) +
        "</span> • khoá mật khẩu=<strong>" + (env.isPasswordProtected ? "Có" : "Không") +
        "</strong> • fingerprint=<strong>" + fpCheck + "</strong>" +
        (env.kdfIterations ? " • PBKDF2=" + env.kdfIterations + " vòng" : "") + "</div>"
      );
      copyLines.push("schemaVersion: " + env.schemaVersion);
      copyLines.push("packageID: " + env.packageID);
      copyLines.push("isPasswordProtected: " + env.isPasswordProtected);
      copyLines.push("keyFingerprint: " + env.keyFingerprintHex);
    }

    if (projectMeta) {
      detailRows.push(
        "<div style=\"color:var(--mh-success);\"><strong>Đã giải mã gói:</strong> " + escapeHtml(projectMeta.name || "(không tên)") +
        (projectMeta.author ? " • Tác giả: " + escapeHtml(projectMeta.author) : "") +
        " • App: <span class=\"mh-mono\">" + escapeHtml((projectMeta.bundleIdentifiers || []).join(", ") || "?") +
        "</span> • Rules: " + projectMeta.rulesCount + " • SHA-256 hợp lệ: " + projectMeta.digestVerifiedCount + "/" + projectMeta.rulesCount + "</div>"
      );
    }

    copyLines.push("--- HEAD 64 BYTES ---");
    copyLines.push(report.hexAscii64);
    state.lastHeaderReportText = copyLines.join("\n");

    if (sumEl) sumEl.textContent = formatBytes(report.sizeBytes) + " • Entropy " + report.entropyTotal + "/8.0";
    if (detEl) detEl.innerHTML = detailRows.join("");
    if (hexEl) hexEl.textContent = report.hexAscii64;
    box.hidden = false;
  }

  function syncWebOnlyExtUi() {
    const webToggle = $("mhPatchWebAesToggle");
    const confirmWrap = $("mhPatchWebExtConfirmWrap");
    const confirmBox = $("mhPatchWebExtConfirm");
    const isWebOn = Boolean(webToggle && webToggle.checked && state.patchMode === "pack-3105");
    if (confirmWrap) confirmWrap.hidden = !isWebOn;
    if (!isWebOn && confirmBox) confirmBox.checked = false;

    if (state.patchResult && state.patchResult.isWebOnly) {
      const ext = confirmBox && confirmBox.checked ? ".3105" : ".web3105.zip";
      state.patchResult.fileName = state.patchResult.baseName + ext;
      if ($("mhPatchResultName")) $("mhPatchResultName").textContent = state.patchResult.fileName;
      if ($("mhBtnPatchDownloadLabel")) $("mhBtnPatchDownloadLabel").textContent = "Tải " + state.patchResult.fileName;
    }
  }

  function setPatchMode(mode) {
    state.patchMode = mode;
    const tabs = document.querySelectorAll(".mh-mode-tab[data-patch-mode]");
    for (let i = 0; i < tabs.length; i += 1) {
      const active = tabs[i].getAttribute("data-patch-mode") === mode;
      tabs[i].classList.toggle("is-active", active);
      tabs[i].setAttribute("aria-selected", active ? "true" : "false");
    }

    const advisory = $("mhPatchPackAdvisory");
    const nativeMeta = $("mhPatchNativeMetaBox");
    const cryptoOpts = $("mhPatchCryptoOptions");
    const webAesWrap = $("mhPatchWebAesWrap");
    const webToggle = $("mhPatchWebAesToggle");
    const confirmWrap = $("mhPatchWebExtConfirmWrap");
    const confirmBox = $("mhPatchWebExtConfirm");
    const analyzerBox = $("mhPatchAnalyzerBox");
    const safeZipBtn = $("mhBtnPatchDownloadZipSafe");
    const fileInput = $("mhPatchFileInput");
    const dropTitle = $("mhPatchDropTitle");
    const dropSub = $("mhPatchDropSub");
    const errBox = $("mhPatchErrorBox");
    const resBox = $("mhPatchResultBox");

    if (errBox) errBox.hidden = true;
    if (resBox) resBox.hidden = true;
    if (analyzerBox) analyzerBox.hidden = true;
    if (safeZipBtn) safeZipBtn.hidden = true;
    state.patchResult = null;
    state.lastHeaderReportText = "";
    if (webToggle) webToggle.checked = false;
    if (confirmBox) confirmBox.checked = false;
    if (confirmWrap) confirmWrap.hidden = true;

    if (mode === "normalize-zip") {
      if (advisory) advisory.hidden = true;
      if (nativeMeta) nativeMeta.hidden = true;
      if (cryptoOpts) cryptoOpts.hidden = true;
      if (webAesWrap) webAesWrap.hidden = true;
      if (fileInput) fileInput.accept = ".zip";
      if (dropTitle) dropTitle.textContent = "Chọn tệp .zip cần chuẩn hoá đường dẫn Resources/";
      if (dropSub) dropSub.textContent = "Tự động cắt bỏ thư mục gốc thừa, loại file rác, không tạo thư mục rỗng.";
    } else if (mode === "unpack-3105") {
      if (advisory) advisory.hidden = true;
      if (nativeMeta) nativeMeta.hidden = true;
      if (cryptoOpts) cryptoOpts.hidden = false;
      if (webAesWrap) webAesWrap.hidden = true;
      if (fileInput) fileInput.accept = ".3105,.zip";
      if (dropTitle) dropTitle.textContent = "Chọn tệp .3105 để soi Header & giải nén sang .zip";
      if (dropSub) dropSub.textContent = "Hỗ trợ gói gốc 3105PATCH\\0 v9 (AES-256-GCM / PBKDF2), ZIP bọc header PK\\x03\\x04 và gói Web cũ.";
    } else {
      if (advisory) advisory.hidden = false;
      if (nativeMeta) nativeMeta.hidden = false;
      if (cryptoOpts) cryptoOpts.hidden = false;
      if (webAesWrap) webAesWrap.hidden = false;
      if (fileInput) fileInput.accept = ".zip";
      if (dropTitle) dropTitle.textContent = "Chọn tệp .zip để tạo gói chuẩn cho app 3105 iOS";
      if (dropSub) dropSub.textContent = "Chuẩn hoá Resources/, xuất cả .zip chuẩn và .3105 (3105PATCH\\0 schemaVersion 9).";
    }
  }

  async function processPatchFile(file) {
    if (!file) return;
    const errBox = $("mhPatchErrorBox");
    const errText = $("mhPatchErrorText");
    const resBox = $("mhPatchResultBox");
    const analyzerBox = $("mhPatchAnalyzerBox");
    const safeZipBtn = $("mhBtnPatchDownloadZipSafe");
    if (errBox) errBox.hidden = true;
    if (resBox) resBox.hidden = true;
    if (analyzerBox) analyzerBox.hidden = true;
    if (safeZipBtn) safeZipBtn.hidden = true;

    let rawBytes = null;
    let headerReport = null;

    try {
      window.DTHModNormalizer.assertArchiveBytes(file);
      rawBytes = new Uint8Array(await file.arrayBuffer());
      const passphrase = ($("mhPatchPassphraseInput") && $("mhPatchPassphraseInput").value) || "";
      const baseName = file.name.replace(/\.(zip|3105)$/i, "");

      let outputBytes;
      let zipBytesForExplore;
      let outFileName;
      let mappings = [];
      let summaryText = "";
      let isWebOnly = false;

      if (state.patchMode === "normalize-zip") {
        const norm = await window.DTHModNormalizer.normalizeZipArchive(rawBytes);
        outputBytes = await norm.toUint8Array();
        zipBytesForExplore = outputBytes;
        outFileName = baseName + "_Resources.zip";
        mappings = norm.mappings;
        summaryText = norm.stats.outputFilesCount + " tệp trong Resources/ • Đã chỉnh " + norm.stats.changedPathCount + " đường dẫn • Bỏ " + norm.stats.skippedJunkCount + " rác • " + formatBytes(outputBytes.byteLength);
      } else if (state.patchMode === "unpack-3105") {
        headerReport = await window.DTHModCrypto3105.inspect3105Package(rawBytes);
        renderPatchAnalyzer(headerReport, null);

        const unpacked = await window.DTHModCrypto3105.unpack3105ToZip(rawBytes, passphrase);
        if (unpacked.projectMeta) {
          renderPatchAnalyzer(headerReport, unpacked.projectMeta);
        }
        outputBytes = unpacked.outputBytes;
        zipBytesForExplore = outputBytes;
        outFileName = baseName + ".zip";
        mappings = unpacked.mappings;
        const metaExtra = unpacked.projectMeta
          ? " • " + unpacked.projectMeta.name + " (" + unpacked.projectMeta.digestVerifiedCount + "/" + unpacked.projectMeta.rulesCount + " SHA-256 OK)"
          : "";
        summaryText = "Đã giải nén (" + unpacked.mode + ") • " + unpacked.stats.outputFilesCount + " tệp chuẩn Resources/" + metaExtra + " • " + formatBytes(outputBytes.byteLength);
      } else {
        const useWebOnly = Boolean($("mhPatchWebAesToggle") && $("mhPatchWebAesToggle").checked);
        const confirmExt = Boolean($("mhPatchWebExtConfirm") && $("mhPatchWebExtConfirm").checked);
        const pkgName = ($("mhPatchPkgNameInput") && $("mhPatchPkgNameInput").value.trim()) || baseName;
        const author = ($("mhPatchAuthorInput") && $("mhPatchAuthorInput").value.trim()) || "DTHub Mod Studio";
        const bundleID = ($("mhPatchBundleIdInput") && $("mhPatchBundleIdInput").value.trim()) || "com.garena.game.kgvn";

        const packed = await window.DTHModCrypto3105.packZipTo3105(rawBytes, {
          useWebAesGcm: useWebOnly,
          passphrase: passphrase,
          packageName: pkgName,
          author: author,
          bundleID: bundleID,
        });
        outputBytes = packed.outputBytes;
        zipBytesForExplore = packed.normalizedZipBytes;
        mappings = packed.mappings;
        isWebOnly = useWebOnly;

        if (useWebOnly) {
          outFileName = baseName + (confirmExt ? ".3105" : ".web3105.zip");
          summaryText = "Khoá Web riêng (KHÔNG tương thích app 3105 iOS) • " + packed.stats.outputFilesCount + " tệp • " + formatBytes(outputBytes.byteLength);
        } else {
          outFileName = baseName + ".3105";
          const pm = packed.packageMeta;
          summaryText = "Chuẩn thật iOS 3105PATCH v" + pm.schemaVersion + " (" + (pm.isPasswordProtected ? "có mật khẩu PBKDF2" : "công khai") + ") • " + pm.rulesCount + " rules • " + pm.directoriesCount + " thư mục • " + formatBytes(outputBytes.byteLength);
        }
        if (safeZipBtn) safeZipBtn.hidden = false;
      }

      state.patchResult = {
        baseName: baseName,
        fileName: outFileName,
        bytes: outputBytes,
        zipBytesForExplore: zipBytesForExplore,
        exploreName: baseName + "_Resources.zip",
        isWebOnly: isWebOnly,
      };

      if ($("mhPatchResultName")) $("mhPatchResultName").textContent = outFileName;
      if ($("mhPatchResultSummary")) $("mhPatchResultSummary").textContent = summaryText;
      if ($("mhBtnPatchDownloadLabel")) {
        $("mhBtnPatchDownloadLabel").textContent = state.patchMode === "pack-3105" && !isWebOnly
          ? "Tải .3105 chuẩn iOS"
          : ("Tải " + outFileName);
      }

      const tbody = $("mhPatchDiffBody");
      if (tbody) {
        const previewRows = mappings.slice(0, 120);
        tbody.innerHTML = previewRows
          .map(function (m) {
            return (
              "<tr>" +
                '<td class="mh-mono">' + escapeHtml(m.from) + "</td>" +
                '<td class="mh-mono" style="color:var(--mh-success);font-weight:700;">' + escapeHtml(m.to) + "</td>" +
                '<td class="mh-mono">' + formatBytes(m.size) + "</td>" +
              "</tr>"
            );
          })
          .join("") +
          (mappings.length > 120
            ? '<tr><td colspan="3" style="text-align:center;color:var(--mh-sub);">... và ' + (mappings.length - 120) + " tệp khác.</td></tr>"
            : "");
      }

      if (resBox) resBox.hidden = false;
      showToast("Chuyển đổi hoàn tất: " + outFileName, "success");
    } catch (err) {
      if (headerReport) renderPatchAnalyzer(headerReport, null);
      const msg = err && err.message ? err.message : "Không thể xử lý tệp.";
      if (errText) errText.textContent = msg;
      if (errBox) errBox.hidden = false;
      showToast(msg, "error");
    }
  }

  // ========================================================================
  // XEM BEN TRONG GOI (#/files)
  // ========================================================================
  function buildFolderTree(entriesMap) {
    const root = { name: "", path: "", type: "dir", size: 0, expanded: true, children: new Map() };
    entriesMap.forEach(function (bytes, fullPath) {
      const parts = fullPath.split("/").filter(Boolean);
      let cursor = root;
      cursor.size += bytes.byteLength;
      for (let i = 0; i < parts.length; i += 1) {
        const seg = parts[i];
        const isLeaf = i === parts.length - 1;
        const curPath = parts.slice(0, i + 1).join("/");
        if (!cursor.children.has(seg)) {
          cursor.children.set(seg, {
            name: seg,
            path: curPath,
            type: isLeaf ? "file" : "dir",
            size: 0,
            expanded: i < 2,
            children: new Map(),
          });
        }
        const node = cursor.children.get(seg);
        node.size += bytes.byteLength;
        cursor = node;
      }
    });
    return root;
  }

  function getFileIconClass(fileName) {
    const ext = getExt(fileName);
    if (ext === "json") return "fa-solid fa-code";
    if (TEXT_PREVIEW_EXTS.has(ext)) return "fa-regular fa-file-lines";
    if (IMAGE_PREVIEW_EXTS.has(ext)) return "fa-regular fa-file-image";
    if (AUDIO_PREVIEW_EXTS.has(ext) || ext === "wem" || ext === "bnk" || ext === "acb") return "fa-regular fa-file-audio";
    return "fa-regular fa-file-code";
  }

  function nodeMatchesQuery(node, q) {
    if (!q) return true;
    if (node.path.toLowerCase().includes(q)) return true;
    let matched = false;
    node.children.forEach(function (child) {
      if (nodeMatchesQuery(child, q)) matched = true;
    });
    return matched;
  }

  function renderExplorerTree() {
    const box = $("mhFilesTreeContainer");
    if (!box || !state.explorer) return;
    const q = ($("mhFilesSearchInput") && $("mhFilesSearchInput").value.trim().toLowerCase()) || "";
    const rows = [];

    function walk(node, depth) {
      const children = Array.from(node.children.values()).sort(function (a, b) {
        if (a.type !== b.type) return a.type === "dir" ? -1 : 1;
        return a.name.localeCompare(b.name, "vi");
      });

      for (let i = 0; i < children.length; i += 1) {
        const ch = children[i];
        if (!nodeMatchesQuery(ch, q)) continue;
        const padLeft = 8 + depth * 16;
        if (ch.type === "dir") {
          const isOpen = q ? true : ch.expanded;
          rows.push(
            '<div class="mh-tree-node" data-tree-dir="' + escapeHtml(ch.path) + '" style="padding-left:' + padLeft + 'px;">' +
              '<i class="fa-solid ' + (isOpen ? "fa-folder-open" : "fa-folder") + ' text-gold" aria-hidden="true"></i>' +
              '<span class="mh-tree-name"><strong>' + escapeHtml(ch.name) + "</strong></span>" +
              '<span class="mh-tree-size mh-mono">' + formatBytes(ch.size) + "</span>" +
              '<button type="button" class="mh-tree-dl-btn" data-dl-dir="' + escapeHtml(ch.path) + '" title="Tải nhánh thư mục (.zip)" aria-label="Tải nhánh ' + escapeHtml(ch.name) + '">' +
                '<i class="fa-solid fa-file-zipper" aria-hidden="true"></i>' +
              "</button>" +
            "</div>"
          );
          if (isOpen) walk(ch, depth + 1);
        } else {
          const selCls = state.explorer.selectedPath === ch.path ? " is-selected" : "";
          rows.push(
            '<div class="mh-tree-node' + selCls + '" data-tree-file="' + escapeHtml(ch.path) + '" style="padding-left:' + padLeft + 'px;">' +
              '<i class="' + getFileIconClass(ch.name) + '" aria-hidden="true"></i>' +
              '<span class="mh-tree-name mh-mono">' + escapeHtml(ch.name) + "</span>" +
              '<span class="mh-tree-size mh-mono">' + formatBytes(ch.size) + "</span>" +
              '<button type="button" class="mh-tree-dl-btn" data-dl-file="' + escapeHtml(ch.path) + '" title="Tải lẻ tệp" aria-label="Tải tệp ' + escapeHtml(ch.name) + '">' +
                '<i class="fa-solid fa-download" aria-hidden="true"></i>' +
              "</button>" +
            "</div>"
          );
        }
      }
    }

    walk(state.explorer.tree, 0);
    box.innerHTML = rows.length > 0 ? rows.join("") : '<div class="mh-empty">Không có tệp nào khớp từ khoá tìm kiếm.</div>';
  }

  function findDirNodeByPath(root, targetPath) {
    const parts = targetPath.split("/").filter(Boolean);
    let cursor = root;
    for (let i = 0; i < parts.length; i += 1) {
      if (!cursor || !cursor.children.has(parts[i])) return null;
      cursor = cursor.children.get(parts[i]);
    }
    return cursor;
  }

  function previewExplorerFile(filePath) {
    revokePreviewObjectUrls();
    const pane = $("mhFilesPreviewPane");
    if (!pane || !state.explorer) return;
    const bytes = state.explorer.entriesMap.get(filePath);
    if (!bytes) return;
    state.explorer.selectedPath = filePath;
    renderExplorerTree();

    const ext = getExt(filePath);
    const headerHtml =
      '<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;border-bottom:1px solid var(--mh-border);padding-bottom:10px;">' +
        '<div>' +
          '<strong class="mh-mono" style="word-break:break-all;">' + escapeHtml(filePath) + "</strong>" +
          '<div class="mh-mod-sub mh-mono">' + formatBytes(bytes.byteLength) + "</div>" +
        "</div>" +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;">' +
          '<button type="button" class="mh-btn mh-btn-sm" id="mhBtnClosePreview">' +
            '<i class="fa-solid fa-xmark" aria-hidden="true"></i> <span>Đóng xem trước</span>' +
          "</button>" +
          '<button type="button" class="mh-btn mh-btn-sm mh-btn-primary" id="mhBtnPreviewDownloadSingle">' +
            '<i class="fa-solid fa-download" aria-hidden="true"></i> <span>Tải tệp này</span>' +
          "</button>" +
        "</div>" +
      "</div>";

    if (IMAGE_PREVIEW_EXTS.has(ext)) {
      const mimeMap = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif", svg: "image/svg+xml" };
      const url = registerPreviewObjectUrl(new Blob([bytes], { type: mimeMap[ext] || "image/png" }));
      pane.innerHTML = headerHtml + '<div style="text-align:center;"><img class="mh-preview-img" src="' + url + '" alt="' + escapeHtml(filePath) + '"></div>';
    } else if (AUDIO_PREVIEW_EXTS.has(ext)) {
      const audioMime = { ogg: "audio/ogg", wav: "audio/wav", mp3: "audio/mpeg", m4a: "audio/mp4", aac: "audio/aac" };
      const url = registerPreviewObjectUrl(new Blob([bytes], { type: audioMime[ext] || "audio/wav" }));
      pane.innerHTML = headerHtml + '<audio controls src="' + url + '" style="width:100%;"></audio>';
    } else if (TEXT_PREVIEW_EXTS.has(ext)) {
      const decoder = new TextDecoder("utf-8", { fatal: false });
      let text = decoder.decode(bytes.subarray(0, Math.min(bytes.byteLength, 320000)));
      if (ext === "json") {
        try {
          const clean = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
          text = JSON.stringify(JSON.parse(clean), null, 2);
        } catch (_) {}
      }
      const truncatedNote = bytes.byteLength > 320000 ? "\n\n... (Đã rút gọn hiển thị 320KB đầu, bấm Tải tệp để xem toàn bộ) ..." : "";
      pane.innerHTML = headerHtml + '<pre class="mh-code-pre">' + escapeHtml(text + truncatedNote) + "</pre>";
    } else {
      pane.innerHTML = headerHtml + '<div class="mh-empty">Tệp nhị phân (' + escapeHtml(ext || "binary") + ") dung lượng " + formatBytes(bytes.byteLength) + ". Bấm \"Tải tệp này\" để lưu về máy.</div>";
    }

    const closePreviewBtn = $("mhBtnClosePreview");
    if (closePreviewBtn) {
      closePreviewBtn.addEventListener("click", function () {
        revokePreviewObjectUrls();
        if (state.explorer) state.explorer.selectedPath = null;
        renderExplorerTree();
        if ($("mhFilesPreviewPane")) {
          $("mhFilesPreviewPane").innerHTML = '<div class="mh-empty">Chọn một tệp ở cây thư mục bên trái để xem trước JSON / văn bản / ảnh / âm thanh.</div>';
        }
      });
    }

    const dlSingleBtn = $("mhBtnPreviewDownloadSingle");
    if (dlSingleBtn) {
      dlSingleBtn.addEventListener("click", function () {
        const base = filePath.split("/").pop() || "file.bin";
        triggerBlobDownload(bytes, base, "application/octet-stream");
      });
    }
  }

  async function downloadExplorerSubfolder(dirPath) {
    if (!state.explorer) return;
    const prefix = dirPath.endsWith("/") ? dirPath : dirPath + "/";
    const subZip = new window.JSZip();
    let count = 0;
    state.explorer.entriesMap.forEach(function (bytes, path) {
      if (path.startsWith(prefix)) {
        subZip.file(path, bytes, window.DTHModNormalizer.getCompressionOptions(path));
        count += 1;
      }
    });
    if (count === 0) return;
    const outBytes = await subZip.generateAsync({ type: "uint8array" });
    const folderBase = dirPath.split("/").filter(Boolean).pop() || "subfolder";
    triggerBlobDownload(outBytes, folderBase + ".zip", "application/zip");
    showToast("Đã xuất nhánh " + folderBase + "/ (" + count + " tệp).", "success");
  }

  function resetExplorer() {
    const requestId = ++state.explorerRequestId;
    revokePreviewObjectUrls();
    state.explorer = null;
    if ($("mhFilesLoadedWrap")) $("mhFilesLoadedWrap").hidden = true;
    if ($("mhFilesDropzone")) $("mhFilesDropzone").hidden = false;
    if ($("mhFilesTreeContainer")) $("mhFilesTreeContainer").replaceChildren();
    if ($("mhFilesSearchInput")) $("mhFilesSearchInput").value = "";
    if ($("mhFilesPreviewPane")) $("mhFilesPreviewPane").textContent = "";
    return requestId;
  }

  async function openLocalExplorerFile(file) {
    if (!file) return;
    const requestId = resetExplorer();
    try {
      if (!["zip", "3105"].includes(getExt(file.name))) throw new Error("Chỉ hỗ trợ tệp .zip hoặc .3105.");
      window.DTHModNormalizer.assertArchiveBytes(file);
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (requestId === state.explorerRequestId) await openBytesInExplorer(file.name, bytes, requestId);
    } catch (err) {
      if (requestId === state.explorerRequestId) showToast(err.message || "Không đọc được tệp.", "error");
    }
  }

  async function openBytesInExplorer(pkgName, rawBytes, requestId = resetExplorer()) {
    if (requestId !== state.explorerRequestId) return;
    let zipBytes = rawBytes;
    try { window.DTHModNormalizer.assertArchiveBytes(rawBytes); } catch (err) { showToast(err.message, "error"); return; }
    if (/\.3105$/i.test(pkgName)) {
      try {
        const unpacked = await window.DTHModCrypto3105.unpack3105ToZip(rawBytes, "");
        zipBytes = unpacked.outputBytes;
      } catch (err) {
        if (requestId === state.explorerRequestId) showToast((err && err.message ? err.message : "Không giải nén được file .3105.") + " (Nếu tệp có mật khẩu riêng, hãy mở ở mục Chuyển Đổi.)", "error");
        return;
      }
    }

    let loaded;
    try {
      window.DTHModNormalizer.assertArchiveBytes(zipBytes);
      loaded = await window.JSZip.loadAsync(zipBytes, {
        decodeFileName: window.DTHModNormalizer.decodeZipFileName,
      });
      window.DTHModNormalizer.assertZipBudget(loaded);
    } catch (err) {
      if (requestId === state.explorerRequestId) showToast("Không đọc được cấu trúc gói ZIP: " + (err && err.message ? err.message : err), "error");
      return;
    }
    if (requestId !== state.explorerRequestId) return;

    const entriesMap = new Map();
    const tasks = [];
    loaded.forEach(function (relPath, entryObj) {
      if (entryObj.dir) return;
      const cleaned = window.DTHModNormalizer.cleanSlashes(relPath);
      if (!cleaned) return;
      tasks.push(
        entryObj.async("uint8array").then(function (u8) {
          entriesMap.set(cleaned, u8);
        })
      );
    });
    try { await Promise.all(tasks); } catch (err) { if (requestId === state.explorerRequestId) showToast("Tệp ZIP bị lỗi khi giải nén.", "error"); return; }
    if (requestId !== state.explorerRequestId) return;

    state.explorer = {
      name: pkgName,
      entriesMap: entriesMap,
      tree: buildFolderTree(entriesMap),
      selectedPath: null,
    };

    if ($("mhFilesDropzone")) $("mhFilesDropzone").hidden = true;
    if ($("mhFilesLoadedWrap")) $("mhFilesLoadedWrap").hidden = false;
    if ($("mhFilesPkgName")) $("mhFilesPkgName").textContent = pkgName;
    if ($("mhFilesPkgMeta")) $("mhFilesPkgMeta").textContent = entriesMap.size + " tệp • " + formatBytes(zipBytes.byteLength);
    if ($("mhFilesPreviewPane")) {
      $("mhFilesPreviewPane").innerHTML = '<div class="mh-empty">Chọn một tệp ở cây thư mục bên trái để xem trước JSON / văn bản / ảnh / âm thanh.</div>';
    }
    renderExplorerTree();
  }

  // ========================================================================
  // DROPZONE & EVENT BINDINGS
  // ========================================================================
  function bindDropzone(dropzoneEl, onFiles) {
    if (!dropzoneEl) return;
    ["dragenter", "dragover"].forEach(function (evtName) {
      dropzoneEl.addEventListener(evtName, function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        dropzoneEl.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach(function (evtName) {
      dropzoneEl.addEventListener(evtName, function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        dropzoneEl.classList.remove("is-dragover");
      });
    });
    dropzoneEl.addEventListener("drop", function (ev) {
      if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length > 0) {
        onFiles(ev.dataTransfer.files);
      }
    });
  }

  function bindAllEvents() {
    window.addEventListener("hashchange", function () {
      applyRoute(parseRouteFromHash());
    });

    if ($("mhMobileMenuBtn")) $("mhMobileMenuBtn").addEventListener("click", openMobileSidebar);
    if ($("mhSidebarCloseBtn")) $("mhSidebarCloseBtn").addEventListener("click", closeMobileSidebar);
    if ($("mhSidebarBackdrop")) $("mhSidebarBackdrop").addEventListener("click", closeMobileSidebar);

    // Kho Mod events
    if ($("mhCategoryPills")) {
      $("mhCategoryPills").addEventListener("click", function (ev) {
        const btn = ev.target.closest("[data-cat]");
        if (!btn) return;
        state.activeCategory = btn.getAttribute("data-cat") || "all";
        renderModsGrid();
      });
    }

    if ($("mhModSearchInput")) {
      $("mhModSearchInput").addEventListener("input", function (ev) {
        state.searchQuery = ev.target.value || "";
        renderModsGrid();
      });
    }

    if ($("mhCamLevelSelect")) {
      $("mhCamLevelSelect").addEventListener("change", function (ev) {
        state.camFilter = ev.target.value || "";
        renderModsGrid();
      });
    }

    if ($("mhBtnClearModSelection")) {
      $("mhBtnClearModSelection").addEventListener("click", function () {
        state.selectedModIds.clear();
        renderModsGrid();
      });
    }

    if ($("mhModsGrid")) {
      $("mhModsGrid").addEventListener("change", function (ev) {
        const cb = ev.target.closest("[data-select-mod]");
        if (!cb) return;
        const id = cb.getAttribute("data-select-mod");
        if (cb.checked) state.selectedModIds.add(id);
        else state.selectedModIds.delete(id);
        const card = cb.closest("[data-mod-card]");
        if (card) card.classList.toggle("is-selected", cb.checked);
        updateStickyModsBar();
      });

      $("mhModsGrid").addEventListener("click", async function (ev) {
        const inspectBtn = ev.target.closest("[data-inspect-mod]");
        if (inspectBtn) {
          await inspectModById(inspectBtn.getAttribute("data-inspect-mod"));
          return;
        }
        const editBtn = ev.target.closest("[data-edit-mod]");
        if (editBtn) {
          openUpFileModal(editBtn.getAttribute("data-edit-mod"));
          return;
        }
        const delBtn = ev.target.closest("[data-delete-mod]");
        if (delBtn) {
          if (!state.isAdmin) return;
          const id = delBtn.getAttribute("data-delete-mod");
          await window.DTHModStorage.repository.deleteMod(id);
          state.selectedModIds.delete(id);
          await reloadModsCatalog();
          showToast("Đã xoá gói khỏi Kho Mod.", "success");
        }
      });
    }

    if ($("mhBtnBundleSelected")) $("mhBtnBundleSelected").addEventListener("click", bundleSelectedModsAsSeparateFiles);
    if ($("mhBtnPushToMerge")) $("mhBtnPushToMerge").addEventListener("click", pushSelectedModsToMerge);

    if ($("mhBtnSeedSamples")) {
      $("mhBtnSeedSamples").addEventListener("click", async function () {
        if (!state.isAdmin) return;
        const seeded = await window.DTHModStorage.seedSampleMods();
        await reloadModsCatalog();
        showToast("Đã tạo " + seeded.length + " gói mẫu chuẩn Resources/.", "success");
      });
    }
    if ($("mhBtnOpenUpload")) $("mhBtnOpenUpload").addEventListener("click", function () { openUpFileModal(""); });
    if ($("mhBtnCloseUpFile")) $("mhBtnCloseUpFile").addEventListener("click", closeUpFileModal);
    if ($("mhBtnCancelUpFile")) $("mhBtnCancelUpFile").addEventListener("click", closeUpFileModal);
    if ($("mhUpFileForm")) $("mhUpFileForm").addEventListener("submit", handleUpFileSubmit);

    // Merge events
    bindDropzone($("mhMergeDropzone"), handleMergeFilesSelected);
    if ($("mhMergeFileInput")) {
      $("mhMergeFileInput").addEventListener("change", function (ev) {
        handleMergeFilesSelected(ev.target.files);
        ev.target.value = "";
      });
    }

    if ($("mhMergeQueueList")) {
      $("mhMergeQueueList").addEventListener("click", function (ev) {
        const upBtn = ev.target.closest("[data-mq-up]");
        if (upBtn) {
          const i = Number(upBtn.getAttribute("data-mq-up"));
          if (i > 0) {
            const tmp = state.mergeQueue[i - 1];
            state.mergeQueue[i - 1] = state.mergeQueue[i];
            state.mergeQueue[i] = tmp;
            renderMergeQueue();
          }
          return;
        }
        const downBtn = ev.target.closest("[data-mq-down]");
        if (downBtn) {
          const i = Number(downBtn.getAttribute("data-mq-down"));
          if (i < state.mergeQueue.length - 1) {
            const tmp = state.mergeQueue[i + 1];
            state.mergeQueue[i + 1] = state.mergeQueue[i];
            state.mergeQueue[i] = tmp;
            renderMergeQueue();
          }
          return;
        }
        const treeBtn = ev.target.closest("[data-mq-tree]");
        if (treeBtn) {
          const i = Number(treeBtn.getAttribute("data-mq-tree"));
          const pkg = state.mergeQueue[i];
          if (pkg) {
            $("mhQuickTreeTitle").textContent = pkg.name + " (" + pkg.fileCount + " tệp)";
            $("mhQuickTreeBody").textContent = pkg.previewPaths.slice(0, 250).join("\n") +
              (pkg.previewPaths.length > 250 ? "\n... +" + (pkg.previewPaths.length - 250) + " tệp" : "");
            $("mhQuickTreeModal").hidden = false;
          }
          return;
        }
        const rmBtn = ev.target.closest("[data-mq-remove]");
        if (rmBtn) {
          const i = Number(rmBtn.getAttribute("data-mq-remove"));
          state.mergeQueue.splice(i, 1);
          renderMergeQueue();
          refreshStorageAndDashboardStats();
        }
      });
    }

    if ($("mhBtnCloseQuickTree")) {
      $("mhBtnCloseQuickTree").addEventListener("click", function () {
        $("mhQuickTreeModal").hidden = true;
      });
    }

    if ($("mhBtnClearMergeQueue")) {
      $("mhBtnClearMergeQueue").addEventListener("click", function () {
        state.mergeQueue = [];
        state.lastMerged = null;
        if ($("mhBtnDownloadMerged")) $("mhBtnDownloadMerged").hidden = true;
        if ($("mhMergeStatsGrid")) $("mhMergeStatsGrid").hidden = true;
        if ($("mhMergeProgressWrap")) $("mhMergeProgressWrap").hidden = true;
        renderMergeQueue();
        refreshStorageAndDashboardStats();
      });
    }

    if ($("mhBtnStartMerge")) $("mhBtnStartMerge").addEventListener("click", runMergeProcess);
    if ($("mhBtnDownloadMerged")) {
      $("mhBtnDownloadMerged").addEventListener("click", function () {
        if (!state.lastMerged) return;
        triggerBlobDownload(state.lastMerged.outputBytes, state.lastMerged.fileName, "application/zip");
      });
    }
    if ($("mhBtnInspectMerged")) {
      $("mhBtnInspectMerged").addEventListener("click", async function () {
        if (!state.lastMerged) return;
        await openBytesInExplorer(state.lastMerged.fileName, state.lastMerged.outputBytes);
        navigateTo("files");
      });
    }
    if ($("mhBtnInspectFirstQueued")) {
      $("mhBtnInspectFirstQueued").addEventListener("click", async function () {
        if (state.mergeQueue.length === 0) return;
        const first = state.mergeQueue[0];
        await openBytesInExplorer(first.name, first.bytes);
        navigateTo("files");
      });
    }

    // Patch Converter events
    const modeBtns = document.querySelectorAll(".mh-mode-tab[data-patch-mode]");
    for (let i = 0; i < modeBtns.length; i += 1) {
      modeBtns[i].addEventListener("click", function (ev) {
        setPatchMode(ev.currentTarget.getAttribute("data-patch-mode"));
      });
    }
    bindDropzone($("mhPatchDropzone"), function (files) {
      if (files[0]) processPatchFile(files[0]);
    });
    if ($("mhPatchFileInput")) {
      $("mhPatchFileInput").addEventListener("change", function (ev) {
        if (ev.target.files && ev.target.files[0]) processPatchFile(ev.target.files[0]);
        ev.target.value = "";
      });
    }
    if ($("mhPatchWebAesToggle")) {
      $("mhPatchWebAesToggle").addEventListener("change", syncWebOnlyExtUi);
    }
    if ($("mhPatchWebExtConfirm")) {
      $("mhPatchWebExtConfirm").addEventListener("change", syncWebOnlyExtUi);
    }
    if ($("mhBtnCopyHeaderInfo")) {
      $("mhBtnCopyHeaderInfo").addEventListener("click", async function () {
        if (!state.lastHeaderReportText) return;
        try {
          await navigator.clipboard.writeText(state.lastHeaderReportText);
          showToast("Đã sao chép thông tin header (64 byte đầu).", "success");
        } catch (_) {
          window.prompt("Sao chép thông tin header .3105:", state.lastHeaderReportText);
        }
      });
    }
    if ($("mhBtnPatchDownloadZipSafe")) {
      $("mhBtnPatchDownloadZipSafe").addEventListener("click", function () {
        if (!state.patchResult || !state.patchResult.zipBytesForExplore) return;
        triggerBlobDownload(state.patchResult.zipBytesForExplore, state.patchResult.exploreName, "application/zip");
      });
    }
    if ($("mhBtnPatchDownload")) {
      $("mhBtnPatchDownload").addEventListener("click", function () {
        if (!state.patchResult) return;
        const mime = /\.zip$/i.test(state.patchResult.fileName) ? "application/zip" : "application/octet-stream";
        triggerBlobDownload(state.patchResult.bytes, state.patchResult.fileName, mime);
      });
    }
    if ($("mhBtnPatchInspect")) {
      $("mhBtnPatchInspect").addEventListener("click", async function () {
        if (!state.patchResult) return;
        await openBytesInExplorer(state.patchResult.exploreName, state.patchResult.zipBytesForExplore);
        navigateTo("files");
      });
    }

    // File Explorer events
    bindDropzone($("mhFilesDropzone"), async function (files) {
      await openLocalExplorerFile(files[0]);
    });
    if ($("mhFilesPickerInput")) {
      $("mhFilesPickerInput").addEventListener("change", async function (ev) {
        const f = ev.target.files && ev.target.files[0];
        ev.target.value = "";
        await openLocalExplorerFile(f);
      });
    }
    if ($("mhFilesSearchInput")) {
      $("mhFilesSearchInput").addEventListener("input", renderExplorerTree);
    }
    if ($("mhFilesTreeContainer")) {
      $("mhFilesTreeContainer").addEventListener("click", async function (ev) {
        const dlDir = ev.target.closest("[data-dl-dir]");
        if (dlDir) {
          ev.stopPropagation();
          await downloadExplorerSubfolder(dlDir.getAttribute("data-dl-dir"));
          return;
        }
        const dlFile = ev.target.closest("[data-dl-file]");
        if (dlFile) {
          ev.stopPropagation();
          const p = dlFile.getAttribute("data-dl-file");
          const b = state.explorer && state.explorer.entriesMap.get(p);
          if (b) triggerBlobDownload(b, p.split("/").pop() || "file.bin", "application/octet-stream");
          return;
        }
        const dirRow = ev.target.closest("[data-tree-dir]");
        if (dirRow && state.explorer) {
          const node = findDirNodeByPath(state.explorer.tree, dirRow.getAttribute("data-tree-dir"));
          if (node) {
            node.expanded = !node.expanded;
            renderExplorerTree();
          }
          return;
        }
        const fileRow = ev.target.closest("[data-tree-file]");
        if (fileRow) {
          previewExplorerFile(fileRow.getAttribute("data-tree-file"));
        }
      });
    }

    // Settings clear actions
    if ($("mhBtnClearTempRam")) {
      $("mhBtnClearTempRam").addEventListener("click", function () {
        revokePreviewObjectUrls();
        state.mergeQueue = [];
        state.lastMerged = null;
        state.patchResult = null;
        resetExplorer();
        if ($("mhPatchResultBox")) $("mhPatchResultBox").hidden = true;
        if ($("mhBtnDownloadMerged")) $("mhBtnDownloadMerged").hidden = true;
        if ($("mhMergeStatsGrid")) $("mhMergeStatsGrid").hidden = true;
        renderMergeQueue();
        refreshStorageAndDashboardStats();
        showToast("Đã xoá toàn bộ dữ liệu tạm trong bộ nhớ RAM.", "success");
      });
    }

    if ($("mhBtnClearIndexedDb")) {
      $("mhBtnClearIndexedDb").addEventListener("click", async function () {
        await window.DTHModStorage.repository.clearAllMods();
        state.selectedModIds.clear();
        await reloadModsCatalog();
        showToast("Đã xoá toàn bộ gói trong Kho Mod (IndexedDB).", "success");
      });
    }
  }

  async function bootstrap() {
    bindAllEvents();
    setPatchMode("normalize-zip");
    renderMergeQueue();
    applyRoute(parseRouteFromHash());
    await Promise.all([checkAdminSession(), reloadModsCatalog()]);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrap, { once: true });
  } else {
    bootstrap();
  }
})();
