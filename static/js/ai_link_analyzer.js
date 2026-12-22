(() => {
  "use strict";

  const API_URL = "/api/ai/analyze-link";
  let toastTimer = null;

  function showToast(msg, isError = false) {
    const el = document.getElementById("laToast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3200);
  }

  function formatAnalysisSummary(data) {
    const preview = data.preview || {};
    const lines = [
      `Phân tích link (${data.platform_label || ""}): ${preview.title || data.url || ""}`,
      `Tác giả: ${preview.author || ""} | Lĩnh vực: ${data.niche || ""}`,
      "",
      "3 Gợi ý gói buff:",
      ...(data.recommendations || []).map((r, i) => `${i + 1}. ${r.title} (${r.suggested_qty}) — ${r.reason}`),
    ];
    if (data.risk_warning) {
      lines.push("", `Cảnh báo rủi ro: ${data.risk_warning}`);
    }
    return lines.join("\n");
  }

  async function copySummary(text, btn) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
      }
      if (btn) {
        const old = btn.textContent;
        btn.textContent = "Đã sao chép";
        setTimeout(() => {
          btn.textContent = old || "Sao chép phân tích";
        }, 1600);
      }
      showToast("Đã sao chép kết quả phân tích.");
      return true;
    } catch (_) {
      showToast("Không thể sao chép tự động.", true);
      return false;
    }
  }

  function initLinkAnalyzer() {
    const root = document.querySelector("[data-link-analyzer-root]");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const form = document.getElementById("linkAnalyzerForm");
    const urlInput = document.getElementById("laUrlInput");
    const submitBtn = document.getElementById("btnAnalyzeLink");
    const errEl = document.getElementById("laErrorBox");
    const layoutEl = document.getElementById("laResultLayout");
    const thumbWrap = document.getElementById("laThumbWrap");
    const thumbImg = document.getElementById("laThumbImg");
    const platBadge = document.getElementById("laPlatformBadge");
    const srcBadge = document.getElementById("laSourceBadge");
    const cacheBadge = document.getElementById("laCacheBadge");
    const titleEl = document.getElementById("laPreviewTitle");
    const authorEl = document.getElementById("laPreviewAuthor");
    const nicheEl = document.getElementById("laPreviewNiche");
    const statsEl = document.getElementById("laPreviewStats");
    const origLink = document.getElementById("laOriginalLink");
    const recsList = document.getElementById("laRecsList");
    const riskEl = document.getElementById("laRiskWarning");
    const copyBtn = document.getElementById("btnCopyAnalysis");

    if (!form || !urlInput || !recsList) return;

    let lastData = null;

    function renderResult(data) {
      lastData = data;
      if (layoutEl) layoutEl.hidden = false;

      const preview = data.preview || {};
      if (thumbWrap && thumbImg) {
        if (preview.thumbnail) {
          thumbImg.src = preview.thumbnail;
          thumbImg.alt = preview.title || "Ảnh thu nhỏ nội dung";
          thumbWrap.hidden = false;
        } else {
          thumbWrap.hidden = true;
        }
      }
      if (platBadge) platBadge.textContent = data.platform_label || "";
      if (srcBadge) srcBadge.textContent = preview.source === "oembed" ? "Nguồn: oEmbed" : "Nguồn: OG Tags";
      if (cacheBadge) cacheBadge.hidden = !data.cached;
      if (titleEl) titleEl.textContent = preview.title || "Nội dung công khai";
      if (authorEl) authorEl.textContent = preview.author ? `Kênh / Tác giả: ${preview.author}` : "";
      if (nicheEl) nicheEl.textContent = data.niche ? `Lĩnh vực ước đoán: ${data.niche}` : "";
      if (origLink) origLink.href = data.url || "#";

      if (statsEl) {
        const stats = preview.stats || {};
        const entries = Object.entries(stats);
        statsEl.innerHTML = "";
        if (entries.length) {
          const labels = { followers: "Follow", views: "Lượt xem", likes: "Lượt thích" };
          entries.forEach(([k, v]) => {
            const chip = document.createElement("span");
            chip.className = "dth-la-stat-chip";
            chip.textContent = `${labels[k] || k}: ${v}`;
            statsEl.appendChild(chip);
          });
          statsEl.hidden = false;
        } else {
          statsEl.hidden = true;
        }
      }

      recsList.innerHTML = "";
      (data.recommendations || []).forEach((rec, idx) => {
        const card = document.createElement("article");
        card.className = "dth-la-rec-card";

        const info = document.createElement("div");
        info.className = "dth-la-rec-info";

        const h3 = document.createElement("h3");
        h3.className = "dth-la-rec-title";
        h3.textContent = `${idx + 1}. ${rec.title || ""}`;
        info.appendChild(h3);

        if (rec.suggested_qty) {
          const qty = document.createElement("span");
          qty.className = "dth-la-rec-qty";
          qty.textContent = `Gợi ý: ${rec.suggested_qty}`;
          info.appendChild(qty);
        }

        const reason = document.createElement("p");
        reason.className = "dth-la-rec-reason";
        reason.textContent = rec.reason || "";
        info.appendChild(reason);

        card.appendChild(info);

        const orderBtn = document.createElement("a");
        orderBtn.className = "dth-la-order-btn";
        orderBtn.href = rec.order_url || `/dat-hang/${encodeURIComponent(rec.slug || "tang-view-tiktok")}?src=ai_analyzer`;
        orderBtn.textContent = "Đặt";
        orderBtn.setAttribute("aria-label", `Đặt gói ${rec.title || ""}`);
        card.appendChild(orderBtn);

        recsList.appendChild(card);
      });

      if (riskEl) {
        riskEl.hidden = !data.risk_warning;
        riskEl.textContent = data.risk_warning ? `Cảnh báo rủi ro: ${data.risk_warning}` : "";
      }
    }

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const rawUrl = urlInput.value.trim();
      if (!rawUrl) {
        if (errEl) {
          errEl.textContent = "Vui lòng dán đường dẫn kênh hoặc video công khai.";
          errEl.hidden = false;
        }
        urlInput.focus();
        return;
      }
      if (errEl) errEl.hidden = true;
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Đang phân tích...";
      }

      try {
        const res = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: rawUrl }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          if (layoutEl) layoutEl.hidden = true;
          throw new Error(data.error || "Không đọc được thông tin từ link này.");
        }
        renderResult(data);
      } catch (err) {
        if (errEl) {
          errEl.textContent = (err && err.message) || "Kết nối gián đoạn, vui lòng thử lại.";
          errEl.hidden = false;
        }
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = "Phân tích ngay";
        }
      }
    });

    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        if (lastData) copySummary(formatAnalysisSummary(lastData), copyBtn);
      });
    }

    window.DTHLinkAnalyzer = {
      formatAnalysisSummary,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initLinkAnalyzer, { once: true });
  } else {
    initLinkAnalyzer();
  }
})();
