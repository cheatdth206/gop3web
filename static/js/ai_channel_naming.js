(() => {
  "use strict";

  const API_URL = "/api/ai/channel-naming";
  let toastTimer = null;

  function showToast(msg, isError = false) {
    const el = document.getElementById("nmToast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3000);
  }

  async function copyLine(text, btn) {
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
          btn.textContent = old || "Sao chép";
        }, 1500);
      }
      showToast("Đã sao chép vào bộ nhớ tạm.");
      return true;
    } catch (_) {
      showToast("Không thể sao chép tự động.", true);
      return false;
    }
  }

  function initChannelNaming() {
    const root = document.querySelector("[data-channel-naming-root]");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const form = document.getElementById("channelNamingForm");
    const nicheEl = document.getElementById("nmNiche");
    const styleEl = document.getElementById("nmStyle");
    const kwEl = document.getElementById("nmKeyword");
    const genderEl = document.getElementById("nmGender");
    const ageEl = document.getElementById("nmAge");
    const submitBtn = document.getElementById("btnBuildNaming");
    const regenBtn = document.getElementById("btnRegenerateNames");
    const errEl = document.getElementById("nmErrorBox");
    const resultsSec = document.getElementById("nmResultsSection");
    const batchMetaEl = document.getElementById("nmBatchMeta");
    const namesListEl = document.getElementById("nmNamesList");
    const biosListEl = document.getElementById("nmBiosList");
    const avatarsListEl = document.getElementById("nmAvatarsList");

    if (!form || !nicheEl || !namesListEl || !biosListEl || !avatarsListEl) return;

    let seenHandles = [];
    let batchCount = 0;

    function renderResults(data) {
      if (resultsSec) resultsSec.hidden = false;
      if (regenBtn) regenBtn.hidden = false;

      const names = Array.isArray(data.names) ? data.names : [];
      names.forEach((n) => {
        if (n && n.handle && !seenHandles.includes(n.handle)) {
          seenHandles.push(n.handle);
        }
      });
      if (seenHandles.length > 100) {
        seenHandles = seenHandles.slice(-100);
      }

      if (batchMetaEl) {
        batchMetaEl.textContent = `Đợt #${batchCount} • Đã gợi ý ${seenHandles.length} tên không trùng`;
      }

      namesListEl.innerHTML = "";
      names.forEach((item) => {
        const li = document.createElement("li");
        li.className = "dth-nm-name-row";

        const info = document.createElement("div");
        info.className = "dth-nm-name-info";

        const handleEl = document.createElement("strong");
        handleEl.className = "dth-nm-handle";
        handleEl.textContent = item.display || `@${item.handle}`;
        info.appendChild(handleEl);

        const tags = document.createElement("div");
        tags.className = "dth-nm-tags";

        const lenSpan = document.createElement("span");
        lenSpan.className = "dth-nm-len";
        lenSpan.textContent = `${item.char_count || (item.handle || "").length}/20 ký tự`;
        tags.appendChild(lenSpan);

        const stSpan = document.createElement("span");
        stSpan.className = `dth-nm-status is-${item.status || "needs_check"}`;
        stSpan.textContent = item.status_label || "Cần kiểm tra";
        tags.appendChild(stSpan);

        info.appendChild(tags);
        li.appendChild(info);

        const cpBtn = document.createElement("button");
        cpBtn.type = "button";
        cpBtn.className = "dth-nm-copy-btn";
        cpBtn.setAttribute("aria-label", `Sao chép tên kênh ${item.handle}`);
        cpBtn.textContent = "Sao chép";
        cpBtn.addEventListener("click", () => copyLine(item.handle || "", cpBtn));
        li.appendChild(cpBtn);

        namesListEl.appendChild(li);
      });

      biosListEl.innerHTML = "";
      (data.bios || []).forEach((b, idx) => {
        const li = document.createElement("li");
        li.className = "dth-nm-bio-row";

        const body = document.createElement("div");
        body.className = "dth-nm-bio-body";

        const txt = document.createElement("p");
        txt.className = "dth-nm-bio-text";
        txt.textContent = b.text || "";
        body.appendChild(txt);

        const cnt = document.createElement("span");
        cnt.className = "dth-nm-len";
        cnt.textContent = `Bio #${idx + 1} • ${(b.text || "").length}/80 ký tự`;
        body.appendChild(cnt);
        li.appendChild(body);

        const cpBtn = document.createElement("button");
        cpBtn.type = "button";
        cpBtn.className = "dth-nm-copy-btn";
        cpBtn.setAttribute("aria-label", `Sao chép bio số ${idx + 1}`);
        cpBtn.textContent = "Sao chép";
        cpBtn.addEventListener("click", () => copyLine(b.text || "", cpBtn));
        li.appendChild(cpBtn);

        biosListEl.appendChild(li);
      });

      avatarsListEl.innerHTML = "";
      (data.avatar_concepts || []).forEach((av) => {
        const card = document.createElement("article");
        card.className = "dth-nm-avatar-card";

        const title = document.createElement("h3");
        title.className = "dth-nm-avatar-title";
        title.textContent = av.title || "";
        card.appendChild(title);

        const desc = document.createElement("p");
        desc.className = "dth-nm-avatar-desc";
        desc.textContent = av.description || "";
        card.appendChild(desc);

        const cpBtn = document.createElement("button");
        cpBtn.type = "button";
        cpBtn.className = "dth-nm-copy-btn";
        cpBtn.textContent = "Sao chép concept";
        cpBtn.addEventListener("click", () => copyLine(`${av.title}: ${av.description}`, cpBtn));
        card.appendChild(cpBtn);

        avatarsListEl.appendChild(card);
      });
    }

    async function fetchNaming(isRegenerate) {
      const niche = nicheEl.value.trim();
      if (niche.length < 2) {
        if (errEl) {
          errEl.textContent = "Vui lòng nhập lĩnh vực / chủ đề kênh (tối thiểu 2 ký tự).";
          errEl.hidden = false;
        }
        nicheEl.focus();
        return;
      }
      if (errEl) errEl.hidden = true;

      if (!isRegenerate) {
        seenHandles = [];
        batchCount = 0;
      }
      batchCount += 1;

      if (submitBtn) submitBtn.disabled = true;
      if (regenBtn) regenBtn.disabled = true;

      try {
        const res = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            niche,
            style: styleEl ? styleEl.value : "catchy",
            required_keyword: kwEl ? kwEl.value.trim() : "",
            audience_gender: genderEl ? genderEl.value : "all",
            audience_age: ageEl ? ageEl.value : "18-24",
            exclude_names: isRegenerate ? seenHandles : [],
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Không thể tạo gợi ý lúc này.");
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
      fetchNaming(false);
    });
    if (regenBtn) {
      regenBtn.addEventListener("click", () => fetchNaming(true));
    }

    window.DTHChannelNaming = {
      getSeenHandles: () => [...seenHandles],
      fetchNaming,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initChannelNaming, { once: true });
  } else {
    initChannelNaming();
  }
})();
