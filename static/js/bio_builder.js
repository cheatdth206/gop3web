/**
 * Phase 17B — Track 2A: Bio Builder Studio Live Preview & CRUD Client
 * Strictly XSS-safe: renders preview via DOM textContent + http(s)-only URL guard.
 */
(function () {
  "use strict";

  const PLATFORMS = [
    { key: "locket", label: "Locket", icon: "fa-solid fa-camera-retro", placeholder: "https://locket.cam/username" },
    { key: "facebook", label: "Facebook", icon: "fa-brands fa-facebook", placeholder: "https://facebook.com/username" },
    { key: "tiktok", label: "TikTok", icon: "fa-brands fa-tiktok", placeholder: "https://tiktok.com/@username" },
    { key: "instagram", label: "Instagram", icon: "fa-brands fa-instagram", placeholder: "https://instagram.com/username" },
    { key: "youtube", label: "YouTube", icon: "fa-brands fa-youtube", placeholder: "https://youtube.com/@channel" },
    { key: "threads", label: "Threads", icon: "fa-brands fa-threads", placeholder: "https://threads.net/@username" },
    { key: "zalo", label: "Zalo", icon: "fa-solid fa-comment-dots", placeholder: "https://zalo.me/0912345678" },
    { key: "custom", label: "Liên kết khác", icon: "fa-solid fa-link", placeholder: "https://..." }
  ];
  const PLATFORM_MAP = {};
  PLATFORMS.forEach(function (p) { PLATFORM_MAP[p.key] = p; });

  const MAX_LINKS = 12;

  function isSafeHttpUrl(raw) {
    const val = String(raw || "").trim();
    if (!val || val.length > 500 || /[\s<>"'`\u0000-\u001f\u007f]/.test(val)) return false;
    try {
      const parsed = new URL(val);
      return (parsed.protocol === "http:" || parsed.protocol === "https:") && Boolean(parsed.hostname) && !parsed.username && !parsed.password;
    } catch (_) {
      return false;
    }
  }

  function initBioBuilder() {
    const form = document.getElementById("bioBuilderForm");
    if (!form) return;

    const btnModeCreate = document.getElementById("btnModeCreate");
    const btnModeEdit = document.getElementById("btnModeEdit");
    const editLoader = document.getElementById("bioEditLoader");
    const loadUsernameInput = document.getElementById("bioLoadUsernameInput");
    const btnLoadExisting = document.getElementById("btnLoadExistingBio");

    const usernameInput = document.getElementById("bioUsernameInput");
    const displayNameInput = document.getElementById("bioDisplayNameInput");
    const lqUidInput = document.getElementById("bioLqUidInput");
    const avatarUrlInput = document.getElementById("bioAvatarUrlInput");
    const bioTextInput = document.getElementById("bioTextInput");
    const themeGrid = document.getElementById("bioThemeGrid");
    const linksEditor = document.getElementById("bioLinksEditor");
    const btnAddLink = document.getElementById("btnAddBioLink");

    const bankCodeSelect = document.getElementById("bioBankCodeSelect");
    const accNoInput = document.getElementById("bioAccNoInput");
    const accNameInput = document.getElementById("bioAccNameInput");
    const qrNoteInput = document.getElementById("bioQrNoteInput");
    const pinInput = document.getElementById("bioPinInput");
    const pinLabel = document.getElementById("bioPinLabel");

    const feedbackBox = document.getElementById("bioFeedback");
    const btnSubmit = document.getElementById("btnSubmitBio");
    const btnSubmitLabel = document.getElementById("btnSubmitBioLabel");
    const btnDelete = document.getElementById("btnDeleteBio");

    // Preview elements
    const previewUrl = document.getElementById("bioPreviewUrl");
    const previewCard = document.getElementById("bioPreviewCard");
    const previewAvatarImg = document.getElementById("bioPreviewAvatarImg");
    const previewAvatarFallback = document.getElementById("bioPreviewAvatarFallback");
    const previewName = document.getElementById("bioPreviewName");
    const previewHandle = document.getElementById("bioPreviewHandle");
    const previewText = document.getElementById("bioPreviewText");
    const previewLqBox = document.getElementById("bioPreviewLqBox");
    const previewLqUid = document.getElementById("bioPreviewLqUid");
    const previewLinks = document.getElementById("bioPreviewLinks");
    const previewVietqr = document.getElementById("bioPreviewVietqr");
    const previewBankPill = document.getElementById("bioPreviewBankPill");
    const previewVietqrImg = document.getElementById("bioPreviewVietqrImg");
    const previewAccNo = document.getElementById("bioPreviewAccNo");
    const previewAccName = document.getElementById("bioPreviewAccName");

    let currentMode = "create";
    let selectedTheme = "liquid_aurora";
    let loadedUsername = "";
    let loadVersion = 0;
    let saving = false;
    if (previewAvatarImg && previewAvatarFallback) {
      previewAvatarImg.addEventListener("error", function () {
        previewAvatarImg.hidden = true;
        previewAvatarFallback.hidden = false;
        previewAvatarFallback.textContent = String(displayNameInput?.value || "D").trim().charAt(0).toUpperCase() || "D";
      });
    }

    function showFeedback(kind, msg, bioUrl) {
      if (!feedbackBox) return;
      feedbackBox.hidden = false;
      feedbackBox.classList.toggle("is-success", kind === "success");
      feedbackBox.classList.toggle("is-error", kind === "error");
      feedbackBox.textContent = msg;

      const rawUrl = String(bioUrl || "").trim();
      const safeBioUrl = (rawUrl.startsWith("/") && !rawUrl.startsWith("//")) || isSafeHttpUrl(rawUrl) ? rawUrl : "";
      if (kind === "success" && safeBioUrl) {
        const actions = document.createElement("div");
        actions.className = "bio-feedback-links";

        const openLink = document.createElement("a");
        openLink.className = "bio-mini-btn is-accent";
        openLink.href = safeBioUrl;
        openLink.target = "_blank";
        openLink.rel = "noopener noreferrer";
        openLink.innerHTML = '<i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i> <span>Mở trang Bio</span>';

        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "bio-mini-btn";
        copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i> <span>Copy link Bio</span>';
        copyBtn.addEventListener("click", function () {
          const full = safeBioUrl.startsWith("/") ? (window.location.origin + safeBioUrl) : safeBioUrl;
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(full).then(function () {
              const sp = copyBtn.querySelector("span");
              if (sp) sp.textContent = "Đã sao chép!";
            }).catch(function () {});
          }
        });

        actions.appendChild(openLink);
        actions.appendChild(copyBtn);
        feedbackBox.appendChild(actions);
      }
    }

    function clearFeedback() {
      if (!feedbackBox) return;
      feedbackBox.hidden = true;
      feedbackBox.textContent = "";
    }

    function setTheme(themeId) {
      selectedTheme = themeId || "liquid_aurora";
      if (previewCard) previewCard.setAttribute("data-bio-theme", selectedTheme);
      if (themeGrid) {
        themeGrid.querySelectorAll(".bio-theme-opt").forEach(function (btn) {
          const active = btn.getAttribute("data-theme-id") === selectedTheme;
          btn.classList.toggle("is-active", active);
          btn.setAttribute("aria-checked", active ? "true" : "false");
        });
      }
    }

    function setMode(mode) {
      if (saving) return;
      if (mode !== currentMode) {
        loadedUsername = "";
        ++loadVersion;
        if (pinInput) pinInput.value = "";
        if (btnLoadExisting) btnLoadExisting.disabled = false;
      }
      currentMode = mode === "edit" ? "edit" : "create";
      const isEdit = currentMode === "edit";
      if (btnModeCreate) {
        btnModeCreate.classList.toggle("is-active", !isEdit);
        btnModeCreate.setAttribute("aria-selected", !isEdit ? "true" : "false");
      }
      if (btnModeEdit) {
        btnModeEdit.classList.toggle("is-active", isEdit);
        btnModeEdit.setAttribute("aria-selected", isEdit ? "true" : "false");
      }

      if (editLoader) editLoader.hidden = !isEdit;
      if (usernameInput) usernameInput.readOnly = isEdit;
      if (btnDelete) btnDelete.hidden = !isEdit;
      if (btnSubmitLabel) btnSubmitLabel.textContent = isEdit ? "Lưu Thay Đổi Trang Bio" : "Xuất Bản Trang Bio Miễn Phí";
      if (pinInput) {
        pinInput.minLength = isEdit ? 4 : 6;
        pinInput.placeholder = isEdit ? "Nhập PIN hiện tại" : "Nhập 6–12 ký tự";
        pinInput.autocomplete = isEdit ? "current-password" : "new-password";
      }
      if (pinLabel) {
        pinLabel.textContent = isEdit
          ? "Mã PIN xác thực (nhập đúng PIN đã tạo để lưu hoặc xóa)"
          : "Mã PIN quản lý (bắt buộc để sửa/xóa sau này)";
      }
      clearFeedback();
    }

    function addLinkRow(initial) {
      const rows = linksEditor.querySelectorAll(".bio-link-edit-row");
      if (rows.length >= MAX_LINKS) { showFeedback("error", "Chỉ hỗ trợ tối đa 12 liên kết."); return; }
      const item = initial || { type: "locket", label: "", url: "" };

      const row = document.createElement("div");
      row.className = "bio-link-edit-row";

      const sel = document.createElement("select");
      sel.className = "bio-select";
      sel.setAttribute("aria-label", "Nền tảng liên kết");
      PLATFORMS.forEach(function (p) {
        const opt = document.createElement("option");
        opt.value = p.key;
        opt.textContent = p.label;
        if (p.key === (item.type || "custom")) opt.selected = true;
        sel.appendChild(opt);
      });

      const labelInput = document.createElement("input");
      labelInput.type = "text";
      labelInput.className = "bio-input";
      labelInput.placeholder = "Tên hiển thị (VD: Kết bạn Locket)";
      labelInput.setAttribute("aria-label", "Tên hiển thị liên kết");
      labelInput.maxLength = 60;
      labelInput.value = String(item.label || "");

      const urlInput = document.createElement("input");
      urlInput.type = "url";
      urlInput.setAttribute("aria-label", "Đường dẫn liên kết");
      urlInput.className = "bio-input";
      urlInput.placeholder = (PLATFORM_MAP[sel.value] || PLATFORM_MAP.custom).placeholder;
      urlInput.maxLength = 500;
      urlInput.value = String(item.url || "");

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "bio-link-remove-btn";
      delBtn.setAttribute("aria-label", "Xóa liên kết này");
      delBtn.innerHTML = '<i class="fa-solid fa-trash-can" aria-hidden="true"></i>';

      sel.addEventListener("change", function () {
        const meta = PLATFORM_MAP[sel.value] || PLATFORM_MAP.custom;
        urlInput.placeholder = meta.placeholder;
        updatePreview();
      });
      labelInput.addEventListener("input", updatePreview);
      urlInput.addEventListener("input", updatePreview);
      delBtn.addEventListener("click", function () {
        row.remove();
        updatePreview();
      });

      row.appendChild(sel);
      row.appendChild(labelInput);
      row.appendChild(urlInput);
      row.appendChild(delBtn);
      linksEditor.appendChild(row);
    }

    function collectLinks() {
      const out = [];
      if (!linksEditor) return out;
      linksEditor.querySelectorAll(".bio-link-edit-row").forEach(function (row) {
        const sel = row.querySelector("select");
        const inputs = row.querySelectorAll("input");
        const type = sel ? sel.value : "custom";
        const label = inputs[0] ? inputs[0].value.trim() : "";
        const url = inputs[1] ? inputs[1].value.trim() : "";
        if (url) {
          out.push({ type: type, label: label, url: url });
        }
      });
      return out;
    }

    function collectVietQr() {
      const bankCode = String(bankCodeSelect.value || "").trim().toUpperCase();
      const accountNo = String(accNoInput.value || "").replace(/[\s.-]+/g, "").trim();
      const accountName = String(accNameInput.value || "").trim().toUpperCase();
      const note = String(qrNoteInput.value || "").trim();
      if (!bankCode && !accountNo && !accountName && !note) return {};
      return {
        bank_code: bankCode,
        account_no: accountNo,
        account_name: accountName,
        note: note
      };
    }

    function updatePreview() {
      const uname = String(usernameInput?.value || "").trim().toLowerCase() || "ten-cua-ban";
      const dname = String(displayNameInput?.value || "").trim() || "Tên của bạn";
      const btext = String(bioTextInput?.value || "").trim() || "Giới thiệu ngắn gọn về bạn sẽ hiển thị ngay tại đây.";
      const avUrl = String(avatarUrlInput?.value || "").trim();
      const uid = String(lqUidInput?.value || "").replace(/\s+/g, "").trim();

      if (previewUrl) previewUrl.textContent = "/u/" + uname;
      if (previewName) previewName.textContent = dname;
      if (previewHandle) previewHandle.textContent = "@" + uname;
      if (previewText) previewText.textContent = btext;

      if (previewAvatarImg && previewAvatarFallback) {
        if (isSafeHttpUrl(avUrl)) {
          previewAvatarImg.src = avUrl;
          previewAvatarImg.hidden = false;
          previewAvatarFallback.hidden = true;
        } else {
          previewAvatarImg.hidden = true;
          previewAvatarImg.removeAttribute("src");
          previewAvatarFallback.hidden = false;
          previewAvatarFallback.textContent = dname.charAt(0).toUpperCase() || "D";
        }
      }

      if (previewLqBox && previewLqUid) {
        if (/^\d{6,20}$/.test(uid)) {
          previewLqBox.hidden = false;
          previewLqUid.textContent = uid;
        } else {
          previewLqBox.hidden = true;
        }
      }

      // Render links cleanly via DOM API (0 innerHTML with user strings)
      if (previewLinks) {
        previewLinks.innerHTML = "";
        const links = collectLinks().filter(lk => isSafeHttpUrl(lk.url));
        links.forEach(function (lk) {
          const meta = PLATFORM_MAP[lk.type] || PLATFORM_MAP.custom;
          const tile = document.createElement("div");
          tile.className = "bio-link-tile";

          const left = document.createElement("span");
          left.className = "bio-link-left";
          const iconWrap = document.createElement("span");
          iconWrap.className = "bio-link-icon";
          const ic = document.createElement("i");
          ic.className = meta.icon;
          ic.setAttribute("aria-hidden", "true");
          iconWrap.appendChild(ic);

          const lbl = document.createElement("span");
          lbl.className = "bio-link-label";
          lbl.textContent = lk.label || meta.label;

          left.appendChild(iconWrap);
          left.appendChild(lbl);

          const arrow = document.createElement("i");
          arrow.className = "fa-solid fa-arrow-up-right-from-square bio-link-arrow";
          arrow.setAttribute("aria-hidden", "true");

          tile.appendChild(left);
          tile.appendChild(arrow);
          previewLinks.appendChild(tile);
        });
      }

      const vqr = collectVietQr();
      if (previewVietqr) {
        if (vqr.bank_code && vqr.account_no && /^[A-Za-z0-9]{4,32}$/.test(vqr.account_no)) {
          const qParams = [];
          if (vqr.account_name) qParams.push("accountName=" + encodeURIComponent(vqr.account_name));
          if (vqr.note) qParams.push("addInfo=" + encodeURIComponent(vqr.note));
          const qrSrc =
            "https://img.vietqr.io/image/" +
            encodeURIComponent(vqr.bank_code) +
            "-" +
            encodeURIComponent(vqr.account_no) +
            "-compact2.png" +
            (qParams.length ? "?" + qParams.join("&") : "");
          previewVietqr.hidden = false;
          if (previewBankPill) previewBankPill.textContent = vqr.bank_code;
          if (previewVietqrImg) previewVietqrImg.src = qrSrc;
          if (previewAccNo) previewAccNo.textContent = vqr.account_no;
          if (previewAccName) previewAccName.textContent = vqr.account_name || "";
        } else {
          previewVietqr.hidden = true;
        }
      }
    }

    function validBioUsername(uname) {
      return /^[a-z0-9._-]{3,24}$/.test(uname) && !uname.startsWith(".") && !uname.endsWith(".") && !uname.includes("..");
    }
    function clearErrors() {
      form.querySelectorAll('[aria-invalid="true"]').forEach(el => el.removeAttribute("aria-invalid"));
    }
    function fieldError(input, message) {
      showFeedback("error", message);
      if (input) {
        input.setAttribute("aria-invalid", "true");
        const details = input.closest("details");
        if (details) details.open = true;
        input.focus();
      }
      return false;
    }
    function validateBioForm(uname, pin, payload) {
      if (!validBioUsername(uname)) return fieldError(usernameInput, "Username dài 3–24 ký tự, chỉ gồm a-z, số, dấu chấm, gạch dưới hoặc gạch ngang.");
      if (currentMode === "edit" && loadedUsername !== uname) return fieldError(loadUsernameInput, "Vui lòng tải trang Bio cần sửa trước.");
      if (!payload.display_name) return fieldError(displayNameInput, "Vui lòng nhập tên hiển thị.");
      if (payload.lq_uid && !/^\d{6,20}$/.test(payload.lq_uid)) return fieldError(lqUidInput, "UID Liên Quân phải gồm 6–20 chữ số.");
      if (payload.avatar_url && !isSafeHttpUrl(payload.avatar_url)) return fieldError(avatarUrlInput, "URL ảnh đại diện phải là http(s) hợp lệ, không chứa thông tin đăng nhập.");
      for (const [idx, row] of Array.from(linksEditor.querySelectorAll(".bio-link-edit-row")).entries()) {
        const [label, url] = row.querySelectorAll("input");
        const addr = url?.value.trim();
        if (label?.value.trim() && !addr) return fieldError(url, `Liên kết #${idx + 1}: Vui lòng nhập URL hoặc bỏ trống cả tên lẫn URL.`);
        if (addr && !isSafeHttpUrl(addr)) return fieldError(url, `Liên kết #${idx + 1}: URL chưa hợp lệ.`);
      }
      if (Object.keys(payload.vietqr).length) {
        if (!/^[A-Za-z0-9]{2,16}$/.test(payload.vietqr.bank_code)) return fieldError(bankCodeSelect, "Vui lòng chọn ngân hàng VietQR.");
        if (!/^[A-Za-z0-9]{4,32}$/.test(payload.vietqr.account_no)) return fieldError(accNoInput, "Số tài khoản VietQR phải gồm 4–32 chữ hoặc số.");
      }
      if (pin.length < (currentMode === "edit" ? 4 : 6) || pin.length > 12 || /[\u0000-\u001f\u007f]/.test(pin)) return fieldError(pinInput, currentMode === "edit" ? "Nhập mã PIN hiện tại (4–12 ký tự)." : "Mã PIN mới phải dài 6–12 ký tự.");
      return true;
    }

    function loadBioForEdit(rawUname) {
      const uname = String(rawUname || "").trim().toLowerCase();
      if (!validBioUsername(uname)) {
        showFeedback("error", "Vui lòng nhập username cần tải hợp lệ.");
        return;
      }
      clearFeedback();
      loadedUsername = "";
      if (pinInput) pinInput.value = "";
      const version = ++loadVersion;
      if (btnLoadExisting) btnLoadExisting.disabled = true;
      fetch("/api/bio/" + encodeURIComponent(uname))
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, data: d }; }); })
        .then(function (res) {
          if (version !== loadVersion || currentMode !== "edit") return;
          if (btnLoadExisting) btnLoadExisting.disabled = false;
          if (!res.ok || !res.data || !res.data.bio) {
            showFeedback("error", (res.data && (res.data.msg || res.data.error)) || "Không tìm thấy trang Bio này.");
            return;
          }
          const b = res.data.bio;
          loadedUsername = String(b.username || uname).toLowerCase();
          if (usernameInput) usernameInput.value = b.username || uname;
          if (displayNameInput) displayNameInput.value = b.display_name || "";
          if (bioTextInput) bioTextInput.value = b.bio_text || "";
          if (avatarUrlInput) avatarUrlInput.value = b.avatar_url || "";
          if (lqUidInput) lqUidInput.value = b.lq_uid || "";
          setTheme(b.theme || "liquid_aurora");

          if (linksEditor) linksEditor.innerHTML = "";
          const bLinks = Array.isArray(b.links) ? b.links : [];
          if (bLinks.length) {
            bLinks.forEach(addLinkRow);
          } else {
            addLinkRow({ type: "locket", label: "", url: "" });
          }

          const vqr = b.vietqr || {};
          if (bankCodeSelect) bankCodeSelect.value = vqr.bank_code || "";
          if (accNoInput) accNoInput.value = vqr.account_no || "";
          if (accNameInput) accNameInput.value = vqr.account_name || "";
          if (qrNoteInput) qrNoteInput.value = vqr.note || "";

          updatePreview();
          showFeedback("success", "Đã nạp dữ liệu của /u/" + uname + ". Nhập mã PIN rồi bấm Lưu hoặc Xóa.");
        })
        .catch(function () {
          if (version !== loadVersion || currentMode !== "edit") return;
          if (btnLoadExisting) btnLoadExisting.disabled = false;
          showFeedback("error", "Lỗi kết nối khi tải thông tin Bio.");
        });
    }

    // Event bindings
    if (btnModeCreate) btnModeCreate.addEventListener("click", function () { setMode("create"); });
    if (btnModeEdit) btnModeEdit.addEventListener("click", function () { setMode("edit"); });
    if (btnLoadExisting) btnLoadExisting.addEventListener("click", function () { loadBioForEdit(loadUsernameInput ? loadUsernameInput.value : ""); });
    if (btnAddLink) btnAddLink.addEventListener("click", function () { addLinkRow({ type: "custom", label: "", url: "" }); });

    if (themeGrid) {
      themeGrid.addEventListener("click", function (ev) {
        const btn = ev.target && ev.target.closest ? ev.target.closest(".bio-theme-opt") : null;
        if (!btn) return;
        setTheme(btn.getAttribute("data-theme-id"));
      });
    }

    [usernameInput, displayNameInput, lqUidInput, avatarUrlInput, bioTextInput, bankCodeSelect, accNoInput, accNameInput, qrNoteInput].forEach(function (el) {
      if (!el) return;
      el.addEventListener("input", updatePreview);
      el.addEventListener("change", updatePreview);
    });

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (saving) return;
      clearFeedback();
      clearErrors();

      const uname = String(usernameInput.value || "").trim().toLowerCase();
      const pin = String(pinInput.value || "").trim();
      const payload = {
        username: uname,
        display_name: String(displayNameInput.value || "").trim(),
        bio_text: String(bioTextInput.value || "").trim(),
        avatar_url: String(avatarUrlInput.value || "").trim(),
        theme: selectedTheme,
        links: collectLinks(),
        lq_uid: String(lqUidInput.value || "").replace(/\s+/g, "").trim(),
        vietqr: collectVietQr(),
        pin: pin
      };

      if (!validateBioForm(uname, pin, payload)) return;
      const endpoint = currentMode === "edit"
        ? "/api/bio/" + encodeURIComponent(uname)
        : "/api/bio/create";
      const method = currentMode === "edit" ? "PUT" : "POST";

      saving = true;
      if (btnSubmit) btnSubmit.disabled = true;
      if (btnDelete) btnDelete.disabled = true;
      fetch(endpoint, {
        method: method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, data: d }; }); })
        .then(function (res) {
          saving = false;
          if (btnSubmit) btnSubmit.disabled = false;
          if (btnDelete) btnDelete.disabled = false;
          if (!res.ok || !res.data || !res.data.ok) {
            showFeedback("error", (res.data && (res.data.msg || res.data.error)) || "Không thể lưu trang Bio. Vui lòng kiểm tra lại thông tin.");
            return;
          }
          if (pinInput) pinInput.value = "";
          showFeedback("success", res.data.msg || "Lưu trang Bio thành công!", res.data.url || ("/u/" + uname));
        })
        .catch(function () {
          saving = false;
          if (btnSubmit) btnSubmit.disabled = false;
          if (btnDelete) btnDelete.disabled = false;
          showFeedback("error", "Lỗi kết nối máy chủ. Vui lòng thử lại.");
        });
    });

    if (btnDelete) btnDelete.addEventListener("click", function () {
      clearFeedback();
      const uname = String(usernameInput?.value || "").trim().toLowerCase();
      const pin = String(pinInput?.value || "").trim();
      if (saving) return;
      if (!uname || loadedUsername !== uname || pin.length < 4 || pin.length > 12) {
        showFeedback("error", "Vui lòng nhập đầy đủ username và mã PIN để xác nhận xóa.");
        return;
      }
      if (!window.confirm(`Xóa trang Bio /u/${uname}? Không thể hoàn tác.`)) return;
      saving = true;
      btnDelete.disabled = true;
      if (btnSubmit) btnSubmit.disabled = true;
      fetch("/api/bio/" + encodeURIComponent(uname), {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: pin })
      })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, data: d }; }); })
        .then(function (res) {
          saving = false;
          btnDelete.disabled = false;
          if (btnSubmit) btnSubmit.disabled = false;
          if (!res.ok || !res.data || !res.data.ok) {
            showFeedback("error", (res.data && (res.data.msg || res.data.error)) || "Không thể xóa trang Bio.");
            return;
          }
          loadedUsername = "";
          if (pinInput) pinInput.value = "";
          showFeedback("success", res.data.msg || "Đã xóa trang Bio thành công.");
        })
        .catch(function () {
          saving = false;
          btnDelete.disabled = false;
          if (btnSubmit) btnSubmit.disabled = false;
          showFeedback("error", "Lỗi kết nối khi xóa trang Bio.");
        });
    });

    // Seed 2 starter link rows & check ?edit=<username>
    addLinkRow({ type: "locket", label: "", url: "" });
    addLinkRow({ type: "tiktok", label: "", url: "" });

    const initialEdit = String(document.body.getAttribute("data-edit-username") || "").trim();
    if (initialEdit) {
      setMode("edit");
      loadUsernameInput.value = initialEdit;
      loadBioForEdit(initialEdit);
    } else {
      updatePreview();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initBioBuilder);
  } else {
    initBioBuilder();
  }
})();
