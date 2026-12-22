(() => {
  "use strict";

  const API_URL = "/api/ai/video-script-15s";
  let toastTimer = null;

  function showToast(msg, isError = false) {
    const el = document.getElementById("vsToast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3200);
  }

  function formatScriptAsPlainText(data) {
    const lines = [];
    lines.push(data.title || "Kịch bản video 15 giây");
    if (data.inputs) {
      lines.push(`Nền tảng: ${data.inputs.platform_label || ""} | Phong cách: ${data.inputs.style_label || ""}`);
    }
    if (data.timing) {
      if (data.timing.has_voiceover) {
        lines.push(`Thời lượng đọc ước tính: ${data.timing.estimated_seconds}s (${data.timing.total_words} từ @ 2.5 từ/giây)`);
      } else {
        lines.push("Chế độ: Chỉ chữ trên màn hình + nhạc nền");
      }
      if (data.timing.warning) lines.push(data.timing.warning);
    }
    lines.push("");
    (data.beats || []).forEach((b) => {
      lines.push(`[${b.time_range}] ${b.slot_label || ""}`.trim());
      lines.push(`- Hình ảnh gợi ý: ${b.visual || ""}`);
      lines.push(`- Lời thoại: ${b.voiceover || ""}`);
      lines.push(`- Text on-screen: ${b.on_screen_text || ""}`);
      lines.push(`- Âm thanh: ${b.audio || ""}`);
      lines.push("");
    });
    return lines.join("\n").trim() + "\n";
  }

  async function copyPlainText(text, btn) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      if (btn) {
        const old = btn.textContent;
        btn.textContent = "Đã sao chép";
        setTimeout(() => {
          btn.textContent = old || "Copy toàn bộ";
        }, 1600);
      }
      showToast("Đã copy toàn bộ kịch bản 15 giây.");
      return true;
    } catch (_) {
      showToast("Không thể copy tự động, vui lòng thử lại.", true);
      return false;
    }
  }

  function downloadScriptTxt(data) {
    const content = formatScriptAsPlainText(data);
    const plat = (data.inputs && data.inputs.platform) || "video";
    const style = (data.inputs && data.inputs.style) || "15s";
    const filename = `kich-ban-15s-${plat}-${style}.txt`;
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`Đã tải xuống tệp ${filename}.`);
    return filename;
  }

  function initVideoScriptTool() {
    const root = document.querySelector("[data-video-script-root]");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const form = document.getElementById("videoScriptForm");
    const productEl = document.getElementById("vsProduct");
    const platEl = document.getElementById("vsPlatform");
    const styleEl = document.getElementById("vsStyle");
    const submitBtn = document.getElementById("btnBuildScript");
    const errEl = document.getElementById("vsErrorBox");
    const resultSec = document.getElementById("vsResultSection");
    const titleEl = document.getElementById("vsResultTitle");
    const timingBadge = document.getElementById("vsTimingBadge");
    const warningEl = document.getElementById("vsTimingWarning");
    const timelineEl = document.getElementById("vsTimelineCards");
    const copyBtn = document.getElementById("btnCopyFullScript");
    const dlBtn = document.getElementById("btnDownloadScriptTxt");

    if (!form || !productEl || !timelineEl) return;

    let currentScript = null;

    function renderScript(data) {
      currentScript = data;
      if (resultSec) resultSec.hidden = false;
      if (titleEl) titleEl.textContent = data.title || "Kịch bản video 15 giây";

      const t = data.timing || {};
      if (timingBadge) {
        timingBadge.classList.toggle("is-warn", Boolean(t.exceeds_15s));
        timingBadge.textContent = t.has_voiceover
          ? `Ước tính đọc: ${t.estimated_seconds}s / 15s (${t.total_words} từ • ~2.5 từ/giây)`
          : "Chế độ chỉ chữ • Không thu âm giọng nói";
      }
      if (warningEl) {
        warningEl.hidden = !t.warning;
        warningEl.textContent = t.warning || "";
      }

      timelineEl.innerHTML = "";
      (data.beats || []).forEach((beat, idx) => {
        const card = document.createElement("article");
        card.className = "dth-vs-card" + (idx === 0 ? " is-hook" : "");
        card.setAttribute("data-beat-range", beat.time_range || "");

        const head = document.createElement("div");
        head.className = "dth-vs-card-head";

        const timePill = document.createElement("span");
        timePill.className = "dth-vs-time-pill";
        timePill.textContent = beat.time_range || "";
        head.appendChild(timePill);

        const labelEl = document.createElement("strong");
        labelEl.className = "dth-vs-slot-label";
        labelEl.textContent = beat.slot_label || "";
        head.appendChild(labelEl);
        card.appendChild(head);

        const grid = document.createElement("dl");
        grid.className = "dth-vs-fields";

        const rows = [
          ["Text on-screen", beat.on_screen_text, idx === 0 ? "is-big-hook" : ""],
          ["Hình ảnh gợi ý", beat.visual, ""],
          ["Lời thoại", beat.voiceover, ""],
          ["Âm thanh", beat.audio, ""],
        ];
        rows.forEach(([k, val, cls]) => {
          const item = document.createElement("div");
          item.className = "dth-vs-field-box" + (cls ? " " + cls : "");
          const dt = document.createElement("dt");
          dt.textContent = k;
          const dd = document.createElement("dd");
          dd.textContent = val || "";
          item.appendChild(dt);
          item.appendChild(dd);
          grid.appendChild(item);
        });

        card.appendChild(grid);
        timelineEl.appendChild(card);
      });
    }

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const product = productEl.value.trim();
      if (product.length < 5) {
        if (errEl) {
          errEl.textContent = "Vui lòng nhập tên hoặc mô tả sản phẩm ít nhất 5 ký tự.";
          errEl.hidden = false;
        }
        productEl.focus();
        return;
      }
      if (errEl) errEl.hidden = true;
      if (submitBtn) submitBtn.disabled = true;

      const voChecked = form.querySelector('input[name="has_voiceover"]:checked');
      const hasVoiceover = !voChecked || voChecked.value === "true";

      try {
        const res = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            product,
            platform: platEl ? platEl.value : "tiktok",
            style: styleEl ? styleEl.value : "review",
            has_voiceover: hasVoiceover,
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Không thể tạo kịch bản lúc này.");
        }
        renderScript(data);
      } catch (err) {
        if (errEl) {
          errEl.textContent = (err && err.message) || "Kết nối gián đoạn, vui lòng thử lại.";
          errEl.hidden = false;
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });

    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        if (currentScript) copyPlainText(formatScriptAsPlainText(currentScript), copyBtn);
      });
    }
    if (dlBtn) {
      dlBtn.addEventListener("click", () => {
        if (currentScript) downloadScriptTxt(currentScript);
      });
    }

    window.DTHVideoScript15s = {
      formatScriptAsPlainText,
      downloadScriptTxt,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initVideoScriptTool, { once: true });
  } else {
    initVideoScriptTool();
  }
})();
