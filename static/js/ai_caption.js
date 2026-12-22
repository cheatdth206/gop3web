(() => {
  "use strict";

  const NOTEBOOK_KEY = "dth:saved-captions-v1";
  const MAX_SAVED = 40;
  const API_URL = "/api/ai/caption";

  let toastTimer = null;

  function showToast(msg, isError = false) {
    const el = document.getElementById("capToast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3200);
  }

  function loadSavedCaptions() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(NOTEBOOK_KEY) || "[]");
      return Array.isArray(parsed) ? parsed.slice(0, MAX_SAVED) : [];
    } catch (_) {
      return [];
    }
  }

  function persistSavedCaptions(items) {
    const clipped = Array.isArray(items) ? items.slice(0, MAX_SAVED) : [];
    try {
      window.localStorage.setItem(NOTEBOOK_KEY, JSON.stringify(clipped));
    } catch (_) {}
    return clipped;
  }

  async function copyPlainText(text, btn, defaultLabel) {
    const clean = String(text || "");
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(clean);
      } else {
        const ta = document.createElement("textarea");
        ta.value = clean;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      if (btn) {
        btn.textContent = "Đã sao chép";
        setTimeout(() => {
          btn.textContent = defaultLabel || "Sao chép";
        }, 1600);
      }
      showToast("Đã sao chép nội dung sạch vào bộ nhớ tạm.");
      return true;
    } catch (_) {
      showToast("Không thể sao chép tự động, vui lòng bôi đen để copy.", true);
      return false;
    }
  }

  function initAiCaptionTool() {
    const root = document.querySelector("[data-ai-caption-root]");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const form = document.getElementById("aiCaptionForm");
    const descEl = document.getElementById("capDescription");
    const counterEl = document.getElementById("capCharCounter");
    const platEl = document.getElementById("capPlatform");
    const toneEl = document.getElementById("capTone");
    const lenEl = document.getElementById("capLength");
    const emojiEl = document.getElementById("capUseEmoji");
    const submitBtn = document.getElementById("btnGenerateCaption");
    const regenBtn = document.getElementById("btnRegenerateCaption");
    const errorEl = document.getElementById("capErrorBox");
    const quotaEl = document.getElementById("capQuotaPill");
    const resultsSection = document.getElementById("capResultsSection");
    const gridEl = document.getElementById("capCardsGrid");
    const hashtagBox = document.getElementById("capHashtagBox");
    const hashtagTextEl = document.getElementById("capHashtagText");
    const copyHashtagBtn = document.getElementById("btnCopyHashtags");
    const savedListEl = document.getElementById("capSavedList");
    const savedCountEl = document.getElementById("capSavedCount");
    const savedEmptyEl = document.getElementById("capNotebookEmpty");
    const clearSavedBtn = document.getElementById("btnClearSavedCaptions");

    if (!form || !descEl || !gridEl) return;

    let regenerateCount = 0;
    let lastHashtags = "";
    let savedCaptions = loadSavedCaptions();

    function syncCounter() {
      if (counterEl) {
        counterEl.textContent = `${descEl.value.trim().length} / 1000`;
      }
    }

    function updateQuotaUi(quota) {
      if (!quotaEl || !quota) return;
      if (quota.is_vip) {
        quotaEl.classList.add("is-vip");
        quotaEl.textContent = `${quota.tier_name || "VIP"} • Không giới hạn lượt/ngày`;
      } else {
        quotaEl.classList.remove("is-vip");
        quotaEl.textContent = `Miễn phí: còn ${quota.remaining_today}/${quota.limit_per_day} lượt hôm nay`;
      }
    }

    function renderNotebook() {
      if (savedCountEl) savedCountEl.textContent = String(savedCaptions.length);
      if (savedEmptyEl) savedEmptyEl.hidden = savedCaptions.length > 0;
      if (clearSavedBtn) clearSavedBtn.hidden = savedCaptions.length === 0;
      if (!savedListEl) return;

      savedListEl.innerHTML = "";
      savedCaptions.forEach((entry) => {
        const card = document.createElement("article");
        card.className = "dth-cap-saved-item";

        const meta = document.createElement("div");
        meta.className = "dth-cap-saved-meta";
        meta.textContent = `${entry.platform_label || ""} • ${entry.angle || "Đã lưu"}`;
        card.appendChild(meta);

        const body = document.createElement("p");
        body.className = "dth-cap-saved-body";
        body.textContent = entry.text || "";
        card.appendChild(body);

        if (entry.hashtags) {
          const tags = document.createElement("p");
          tags.className = "dth-cap-saved-tags";
          tags.textContent = entry.hashtags;
          card.appendChild(tags);
        }

        const actions = document.createElement("div");
        actions.className = "dth-cap-card-actions";

        const cpBtn = document.createElement("button");
        cpBtn.type = "button";
        cpBtn.className = "dth-cap-copy-btn";
        cpBtn.textContent = "Sao chép";
        cpBtn.addEventListener("click", () => {
          const combined = entry.hashtags ? `${entry.text}\n\n${entry.hashtags}` : entry.text;
          copyPlainText(combined, cpBtn, "Sao chép");
        });
        actions.appendChild(cpBtn);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "dth-cap-link-btn";
        delBtn.textContent = "Xoá";
        delBtn.addEventListener("click", () => {
          savedCaptions = persistSavedCaptions(savedCaptions.filter((x) => x.id !== entry.id));
          renderNotebook();
        });
        actions.appendChild(delBtn);

        card.appendChild(actions);
        savedListEl.appendChild(card);
      });
    }

    function saveCaptionToNotebook(cap, hashtags, platformLabel) {
      const entry = {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        angle: cap.angle || "",
        text: cap.text || "",
        hashtags: hashtags || "",
        platform_label: platformLabel || "",
      };
      savedCaptions = persistSavedCaptions([entry, ...savedCaptions]);
      renderNotebook();
      showToast("Đã lưu vào sổ tay caption trên thiết bị.");
      return savedCaptions.length;
    }

    function renderResults(data) {
      if (resultsSection) resultsSection.hidden = false;
      gridEl.innerHTML = "";

      const caps = Array.isArray(data.captions) ? data.captions : [];
      const hashtags = String(data.hashtags || "");
      const platLabel = (data.inputs && data.inputs.platform_label) || "";
      lastHashtags = hashtags;

      caps.forEach((cap, idx) => {
        const card = document.createElement("article");
        card.className = "dth-cap-card";

        const head = document.createElement("div");
        head.className = "dth-cap-card-head";

        const badge = document.createElement("span");
        badge.className = "dth-cap-badge";
        badge.textContent = `Phương án ${idx + 1} • ${cap.angle || ""}`;
        head.appendChild(badge);

        const lenTag = document.createElement("span");
        lenTag.className = "dth-cap-len";
        lenTag.textContent = `${(cap.text || "").length} ký tự`;
        head.appendChild(lenTag);
        card.appendChild(head);

        const textEl = document.createElement("p");
        textEl.className = "dth-cap-text";
        textEl.textContent = cap.text || "";
        card.appendChild(textEl);

        const actions = document.createElement("div");
        actions.className = "dth-cap-card-actions";

        const cpBtn = document.createElement("button");
        cpBtn.type = "button";
        cpBtn.className = "dth-cap-copy-btn";
        cpBtn.setAttribute("data-copy-caption", cap.id || String(idx));
        cpBtn.textContent = "Sao chép";
        cpBtn.addEventListener("click", () => {
          copyPlainText(cap.text || "", cpBtn, "Sao chép");
        });
        actions.appendChild(cpBtn);

        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "dth-cap-save-btn";
        saveBtn.setAttribute("data-save-caption", cap.id || String(idx));
        saveBtn.textContent = "Lưu vào sổ tay caption";
        saveBtn.addEventListener("click", () => {
          saveCaptionToNotebook(cap, hashtags, platLabel);
          saveBtn.textContent = "Đã lưu";
        });
        actions.appendChild(saveBtn);

        card.appendChild(actions);
        gridEl.appendChild(card);
      });

      if (hashtagBox && hashtagTextEl) {
        hashtagBox.hidden = !hashtags;
        hashtagTextEl.textContent = hashtags;
      }
      if (regenBtn) regenBtn.hidden = caps.length === 0;
    }

    async function requestCaptions(isRegenerate) {
      const desc = descEl.value.trim();
      if (desc.length < 10) {
        if (errorEl) {
          errorEl.textContent = "Vui lòng nhập mô tả sản phẩm/dịch vụ ít nhất 10 ký tự.";
          errorEl.hidden = false;
        }
        descEl.focus();
        return;
      }
      if (errorEl) errorEl.hidden = true;

      regenerateCount = isRegenerate ? regenerateCount + 1 : 0;
      if (submitBtn) submitBtn.disabled = true;
      if (regenBtn) regenBtn.disabled = true;

      try {
        const res = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            description: desc,
            platform: platEl ? platEl.value : "tiktok",
            tone: toneEl ? toneEl.value : "funny",
            use_emoji: emojiEl ? Boolean(emojiEl.checked) : true,
            length: lenEl ? lenEl.value : "medium",
            regenerate: regenerateCount,
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (data.quota) updateQuotaUi(data.quota);
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Chưa thể tạo caption lúc này.");
        }
        renderResults(data);
      } catch (err) {
        if (errorEl) {
          errorEl.textContent = (err && err.message) || "Kết nối gián đoạn, vui lòng thử lại.";
          errorEl.hidden = false;
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
        if (regenBtn) regenBtn.disabled = false;
      }
    }

    descEl.addEventListener("input", syncCounter);
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      requestCaptions(false);
    });
    if (regenBtn) {
      regenBtn.addEventListener("click", () => requestCaptions(true));
    }
    if (copyHashtagBtn) {
      copyHashtagBtn.addEventListener("click", () => {
        copyPlainText(lastHashtags, copyHashtagBtn, "Sao chép hashtag");
      });
    }
    if (clearSavedBtn) {
      clearSavedBtn.addEventListener("click", () => {
        savedCaptions = persistSavedCaptions([]);
        renderNotebook();
        showToast("Đã xoá toàn bộ sổ tay caption.");
      });
    }

    syncCounter();
    renderNotebook();

    window.DTHAiCaption = {
      NOTEBOOK_KEY,
      loadSavedCaptions,
      saveCaptionToNotebook,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAiCaptionTool, { once: true });
  } else {
    initAiCaptionTool();
  }
})();
