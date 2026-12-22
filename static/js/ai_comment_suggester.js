(() => {
  "use strict";

  const API_URL = "/api/ai/comment-suggestions";
  const SEED_URL = "/api/ai/comment-suggestions/seed";
  let toastTimer = null;

  function showToast(msg, isError = false) {
    const el = document.getElementById("csToast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3000);
  }

  async function copyText(text, btn) {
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
        const prev = btn.textContent;
        btn.textContent = "Đã sao chép";
        setTimeout(() => {
          btn.textContent = prev || "Sao chép";
        }, 1500);
      }
      showToast("Đã sao chép bình luận.");
      return true;
    } catch (_) {
      showToast("Không thể sao chép tự động.", true);
      return false;
    }
  }

  function escapeCsvCell(val) {
    const str = String(val == null ? "" : val);
    if (/[",\r\n]/.test(str)) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  }

  function buildCsvContent(payload) {
    const rows = [["stt", "comment", "giong", "nen_tang", "chu_de", "so_tu"]];
    const items = Array.isArray(payload && payload.suggestions) ? payload.suggestions : [];
    items.forEach((item, idx) => {
      rows.push([
        String(idx + 1),
        item.text || "",
        payload.tone_label || payload.tone || "",
        payload.platform_label || payload.platform || "",
        item.topic || "",
        String(item.word_count || 0),
      ]);
    });
    return "\uFEFF" + rows.map((r) => r.map(escapeCsvCell).join(",")).join("\r\n");
  }

  function initCommentSuggester() {
    const root = document.querySelector("[data-comment-suggester-root]");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const form = document.getElementById("commentSuggesterForm");
    const textarea = document.getElementById("csCommentsText");
    const lineCountEl = document.getElementById("csLineCount");
    const seedSelect = document.getElementById("csSeedCategory");
    const btnLoadSeed = document.getElementById("btnLoadSeed");
    const csvInput = document.getElementById("csCsvInput");
    const csvBadge = document.getElementById("csCsvBadge");
    const platformEl = document.getElementById("csPlatform");
    const submitBtn = document.getElementById("btnBuildComments");
    const regenBtn = document.getElementById("btnRegenerateComments");
    const errEl = document.getElementById("csErrorBox");

    const resultsSec = document.getElementById("csResultsSection");
    const sourceMetaEl = document.getElementById("csSourceMeta");
    const ngramListEl = document.getElementById("csNgramList");
    const clusterListEl = document.getElementById("csClusterList");
    const safetyBadgeEl = document.getElementById("csSafetyBadge");
    const suggestionsListEl = document.getElementById("csSuggestionsList");
    const btnCopyAll = document.getElementById("btnCopyAllComments");
    const btnExportCsv = document.getElementById("btnExportCsv");

    if (!form || !textarea || !suggestionsListEl) return;

    let loadedCsvText = "";
    let lastPayload = null;
    let shownTexts = [];
    let variationSeed = 0;

    function updateLineCount() {
      if (!lineCountEl) return;
      const lines = textarea.value
        .split(/\r?\n/)
        .map((x) => x.trim())
        .filter((x) => x.length >= 3);
      lineCountEl.textContent = `${lines.length} dòng`;
    }

    textarea.addEventListener("input", () => {
      loadedCsvText = "";
      if (csvBadge) csvBadge.hidden = true;
      updateLineCount();
    });

    if (csvInput) {
      csvInput.addEventListener("change", async () => {
        const file = csvInput.files && csvInput.files[0];
        if (!file) {
          loadedCsvText = "";
          if (csvBadge) csvBadge.hidden = true;
          return;
        }
        if (file.size > 512 * 1024) {
          showToast("File CSV vượt quá 512KB.", true);
          csvInput.value = "";
          return;
        }
        try {
          loadedCsvText = await file.text();
          if (csvBadge) {
            csvBadge.textContent = `Đã nạp: ${file.name}`;
            csvBadge.hidden = false;
          }
          showToast(`Đã đọc file CSV "${file.name}". Bấm Phân tích để chạy.`);
        } catch (_) {
          showToast("Không đọc được nội dung file CSV.", true);
        }
      });
    }

    if (btnLoadSeed) {
      btnLoadSeed.addEventListener("click", async () => {
        const cat = seedSelect ? seedSelect.value : "all";
        btnLoadSeed.disabled = true;
        try {
          const res = await fetch(`${SEED_URL}?category=${encodeURIComponent(cat)}`);
          const data = await res.json().catch(() => ({}));
          if (!res.ok || !data.ok || !Array.isArray(data.comments)) {
            throw new Error(data.error || "Không tải được dữ liệu mẫu.");
          }
          loadedCsvText = "";
          if (csvInput) csvInput.value = "";
          if (csvBadge) csvBadge.hidden = true;
          textarea.value = data.comments.join("\n");
          updateLineCount();
          showToast(`Đã nạp ${data.comments.length} comment mẫu.`);
        } catch (err) {
          showToast((err && err.message) || "Lỗi tải dữ liệu mẫu.", true);
        } finally {
          btnLoadSeed.disabled = false;
        }
      });
    }

    function getSelectedTone() {
      const checked = form.querySelector('input[name="tone"]:checked');
      return checked ? checked.value : "engage";
    }

    function renderResults(data) {
      lastPayload = data;
      if (resultsSec) resultsSec.hidden = false;
      if (regenBtn) regenBtn.hidden = false;

      const summary = data.source_summary || {};
      if (sourceMetaEl) {
        const skippedNote = summary.skipped_toxic > 0 ? ` • Lọc ${summary.skipped_toxic} câu bẩn` : "";
        sourceMetaEl.textContent = `Phân tích ${summary.analyzed_clean || 0}/${summary.total_input || 0} comment${skippedNote}`;
      }

      if (ngramListEl) {
        ngramListEl.innerHTML = "";
        const ngrams = (data.analysis && data.analysis.top_ngrams) || [];
        if (!ngrams.length) {
          const empty = document.createElement("span");
          empty.className = "dth-cs-meta";
          empty.textContent = "Chưa có cụm từ lặp nổi bật.";
          ngramListEl.appendChild(empty);
        } else {
          ngrams.forEach((ng) => {
            const chip = document.createElement("span");
            chip.className = "dth-cs-ngram-chip";
            chip.textContent = `${ng.phrase} ×${ng.count}`;
            ngramListEl.appendChild(chip);
          });
        }
      }

      if (clusterListEl) {
        clusterListEl.innerHTML = "";
        const clusters = (data.analysis && data.analysis.topic_clusters) || [];
        clusters.forEach((cl) => {
          const li = document.createElement("li");
          li.className = "dth-cs-cluster-item";

          const left = document.createElement("div");
          const title = document.createElement("strong");
          title.className = "dth-cs-cluster-name";
          title.textContent = cl.label || cl.id;
          left.appendChild(title);

          if (Array.isArray(cl.keywords) && cl.keywords.length) {
            const kw = document.createElement("span");
            kw.className = "dth-cs-cluster-kw";
            kw.textContent = `Từ khoá: ${cl.keywords.join(", ")}`;
            left.appendChild(kw);
          }

          const badge = document.createElement("span");
          badge.className = "dth-cs-cluster-count";
          badge.textContent = `${cl.count} câu`;

          li.appendChild(left);
          li.appendChild(badge);
          clusterListEl.appendChild(li);
        });
      }

      if (safetyBadgeEl) {
        const fs = data.filtered_stats || {};
        safetyBadgeEl.textContent =
          `Giọng: ${data.tone_label || data.tone} • Nền tảng: ${data.platform_label || data.platform} • ` +
          `Đã qua moderateText (chặn ${fs.moderated_blocked || 0}) & lọc trùng câu gốc (${fs.similarity_rejected || 0})`;
      }

      suggestionsListEl.innerHTML = "";
      const list = Array.isArray(data.suggestions) ? data.suggestions : [];
      list.forEach((item, idx) => {
        if (item.text && !shownTexts.includes(item.text)) {
          shownTexts.push(item.text);
        }

        const li = document.createElement("li");
        li.className = "dth-cs-suggestion-row";

        const body = document.createElement("div");
        body.className = "dth-cs-suggestion-body";

        const txt = document.createElement("p");
        txt.className = "dth-cs-suggestion-text";
        txt.textContent = item.text || "";
        body.appendChild(txt);

        const meta = document.createElement("div");
        meta.className = "dth-cs-suggestion-meta";

        const topicTag = document.createElement("span");
        topicTag.className = "dth-cs-tag";
        topicTag.textContent = item.topic || "Xu hướng";
        meta.appendChild(topicTag);

        const wcTag = document.createElement("span");
        wcTag.className = "dth-cs-tag dth-cs-tag--muted";
        wcTag.textContent = `${item.word_count || 0}/15 từ`;
        meta.appendChild(wcTag);

        if (item.why) {
          const whyEl = document.createElement("span");
          whyEl.className = "dth-cs-why";
          whyEl.textContent = item.why;
          meta.appendChild(whyEl);
        }

        body.appendChild(meta);
        li.appendChild(body);

        const cpBtn = document.createElement("button");
        cpBtn.type = "button";
        cpBtn.className = "dth-cs-copy-btn";
        cpBtn.setAttribute("aria-label", `Sao chép comment số ${idx + 1}`);
        cpBtn.textContent = "Sao chép";
        cpBtn.addEventListener("click", () => copyText(item.text || "", cpBtn));
        li.appendChild(cpBtn);

        suggestionsListEl.appendChild(li);
      });
      if (shownTexts.length > 40) {
        shownTexts = shownTexts.slice(-40);
      }
    }

    async function runSuggest(isRegenerate) {
      const pasted = textarea.value.trim();
      const useSeed = !pasted && !loadedCsvText;

      if (errEl) errEl.hidden = true;
      if (!isRegenerate) {
        shownTexts = [];
        variationSeed = 0;
      } else {
        variationSeed += 1;
      }

      if (submitBtn) submitBtn.disabled = true;
      if (regenBtn) regenBtn.disabled = true;

      try {
        const res = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            comments_text: pasted,
            csv_text: loadedCsvText,
            use_seed: useSeed,
            seed_category: seedSelect ? seedSelect.value : "all",
            tone: getSelectedTone(),
            platform: platformEl ? platformEl.value : "tiktok",
            variation_seed: variationSeed,
            exclude_suggestions: isRegenerate ? shownTexts : [],
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Không thể gợi ý comment lúc này.");
        }
        renderResults(data);
      } catch (err) {
        if (errEl) {
          errEl.textContent = (err && err.message) || "Kết nối gián đoạn, vui lòng thử lại.";
          errEl.hidden = false;
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
        if (regenBtn) regenBtn.disabled = false;
      }
    }

    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      runSuggest(false);
    });

    if (regenBtn) {
      regenBtn.addEventListener("click", () => runSuggest(true));
    }

    if (btnCopyAll) {
      btnCopyAll.addEventListener("click", () => {
        const items = (lastPayload && lastPayload.suggestions) || [];
        if (!items.length) return;
        const text = items.map((x) => x.text).join("\n");
        copyText(text, btnCopyAll);
      });
    }

    if (btnExportCsv) {
      btnExportCsv.addEventListener("click", () => {
        if (!lastPayload || !Array.isArray(lastPayload.suggestions) || !lastPayload.suggestions.length) return;
        const csvStr = buildCsvContent(lastPayload);
        const blob = new Blob([csvStr], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `dthub-comment-suggestions-${lastPayload.platform || "mxh"}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showToast("Đã xuất file CSV thành công.");
      });
    }

    updateLineCount();

    window.DTHCommentSuggester = {
      buildCsvContent,
      runSuggest,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initCommentSuggester, { once: true });
  } else {
    initCommentSuggester();
  }
})();
