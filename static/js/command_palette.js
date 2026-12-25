(() => {
  "use strict";

  const RECENT_KEY = "dth_cmdk_recent_searches";
  const MAX_RECENT = 5;
  // "Gợi ý" holds the shortcuts search() adds on top of the static index.
  const GROUPS = ["Gợi ý", "Dịch vụ", "Công cụ", "Trang"];

  let preparedIndex = null;
  let activeIdx = 0;
  let renderedItems = [];
  let lastFocusEl = null;

  function normalizeVi(str) {
    return String(str || "")
      .toLowerCase()
      .replace(/[đð]/g, "d")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function levenshteinBounded(a, b, maxDist) {
    const la = a.length;
    const lb = b.length;
    if (Math.abs(la - lb) > maxDist) return maxDist + 1;
    if (la === 0) return lb;
    if (lb === 0) return la;
    let prev = new Array(lb + 1);
    let curr = new Array(lb + 1);
    for (let j = 0; j <= lb; j += 1) prev[j] = j;
    for (let i = 1; i <= la; i += 1) {
      curr[0] = i;
      let rowMin = curr[0];
      const ca = a.charCodeAt(i - 1);
      for (let j = 1; j <= lb; j += 1) {
        const cost = ca === b.charCodeAt(j - 1) ? 0 : 1;
        const v = Math.min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost);
        curr[j] = v;
        if (v < rowMin) rowMin = v;
      }
      if (rowMin > maxDist) return maxDist + 1;
      const tmp = prev;
      prev = curr;
      curr = tmp;
    }
    return prev[lb];
  }

  function isSubsequence(needle, haystack) {
    if (!needle || needle.length < 2) return false;
    let i = 0;
    for (let j = 0; j < haystack.length && i < needle.length; j += 1) {
      if (haystack.charCodeAt(j) === needle.charCodeAt(i)) i += 1;
    }
    return i === needle.length;
  }

  function ensureIndex() {
    if (preparedIndex) return preparedIndex;
    const raw = Array.isArray(window.__DTH_SEARCH_INDEX) ? window.__DTH_SEARCH_INDEX : [];
    preparedIndex = raw.map((it) => {
      const titleNorm = normalizeVi(it.title);
      const kwNorm = normalizeVi(it.keywords);
      const descNorm = normalizeVi(it.desc);
      const groupNorm = normalizeVi(it.group);
      const fullNorm = `${titleNorm} ${kwNorm} ${descNorm} ${groupNorm}`.trim();
      const titleTokens = titleNorm ? titleNorm.split(" ") : [];
      const kwTokens = kwNorm ? kwNorm.split(" ") : [];
      const allTokens = fullNorm ? Array.from(new Set(fullNorm.split(" "))) : [];
      return {
        raw: it,
        titleNorm,
        kwNorm,
        fullNorm,
        titleTokens,
        kwTokens,
        allTokens,
      };
    });
    return preparedIndex;
  }

  function isAdjacentTransposition(a, b) {
    if (a.length !== b.length || a.length < 4 || a === b) return false;
    let i = 0;
    while (i < a.length && a[i] === b[i]) i += 1;
    return i + 1 < a.length && a[i] === b[i + 1] && a[i + 1] === b[i]
      && a.slice(i + 2) === b.slice(i + 2);
  }

  function scoreTokenAgainstList(tok, tokens) {
    let best = 0;
    const maxDist = tok.length >= 4 ? 1 : 0;
    for (let i = 0; i < tokens.length; i += 1) {
      const cand = tokens[i];
      if (!cand) continue;
      if (cand === tok) return 100;
      if (cand.startsWith(tok)) {
        if (78 > best) best = 78;
        continue;
      }
      if (tok.length >= 3 && cand.includes(tok)) {
        if (60 > best) best = 60;
        continue;
      }
      // A bounded typo is weaker than an exact or prefix match, but must
      // clear the entry threshold. Never fuzzy-match short abbreviations.
      if (isAdjacentTransposition(tok, cand)) {
        if (64 > best) best = 64;
      } else if (maxDist > 0 && cand.length >= 4 && Math.abs(cand.length - tok.length) <= maxDist) {
        if (levenshteinBounded(tok, cand, maxDist) === 1 && 62 > best) best = 62;
      }
    }
    return best;
  }

  function scoreEntry(qNorm, qTokens, entry) {
    if (!qNorm) return 1;
    let total = 0;
    if (entry.titleNorm.includes(qNorm)) total += 90;
    else if (entry.kwNorm.includes(qNorm)) total += 70;
    else if (entry.fullNorm.includes(qNorm)) total += 45;

    for (let i = 0; i < qTokens.length; i += 1) {
      const tok = qTokens[i];
      const titleScore = scoreTokenAgainstList(tok, entry.titleTokens);
      const kwScore = scoreTokenAgainstList(tok, entry.kwTokens);
      const anyScore = Math.max(titleScore, kwScore, scoreTokenAgainstList(tok, entry.allTokens));
      if (anyScore < 60) {
        return 0;
      } else {
        total += anyScore + (titleScore > 0 ? 18 : 0) + (kwScore > 0 ? 10 : 0);
      }
    }
    return total;
  }

  function search(query) {
    const index = ensureIndex();
    const qNorm = normalizeVi(query);
    if (!qNorm && String(query || "").trim()) return [];
    if (!qNorm) {
      // Featured starter selection when query is empty (top items per group)
      const picked = [];
      GROUPS.forEach((grp) => {
        const subset = index.filter((e) => e.raw.group === grp).slice(0, grp === "Trang" ? 4 : 5);
        subset.forEach((e) => picked.push(e.raw));
      });
      return picked;
    }
    const qTokens = qNorm.split(" ").filter(Boolean);
    const PV = window.DTHPublicValidation;
    const order = PV?.parseOrderCode?.(query);
    const phone = PV?.isVietnamMobile?.(query, { rejectJunk: true }) ? PV.normalizeVietnamMobile(query) : "";
    const orderItem = (order || phone) && {
      group: "Gợi ý",
      title: `Tra cứu đơn #${order ? order.code : phone}`,
      desc: "Mở trang Tra cứu đơn hàng",
      url: `/tra-cuu?order=${encodeURIComponent(order ? order.code : phone)}`,
    };
    const info = PV?.findInfoShortcut?.(query);
    const pinned = [];
    if (info) pinned.push({ group: "Gợi ý", desc: "", ...info });
    if (orderItem) pinned.push(orderItem);
    const scored = [];
    for (let i = 0; i < index.length; i += 1) {
      const s = scoreEntry(qNorm, qTokens, index[i]);
      if (s > 0) {
        scored.push({ item: index[i].raw, score: s });
      }
    }
    scored.sort((a, b) => b.score - a.score);
    return [...pinned, ...scored.slice(0, 24).map((x) => x.item)];
  }

  function getRecent() {
    try {
      const raw = window.localStorage.getItem(RECENT_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(parsed)) return [];
      return parsed
        .map((x) => String(x || "").trim())
        .filter(Boolean)
        .slice(0, MAX_RECENT);
    } catch (_) {
      return [];
    }
  }

  function saveRecent(query) {
    const clean = String(query || "").trim().slice(0, 60);
    if (!clean) return getRecent();
    const normNew = normalizeVi(clean);
    const list = getRecent().filter((item) => normalizeVi(item) !== normNew);
    list.unshift(clean);
    const trimmed = list.slice(0, MAX_RECENT);
    try {
      window.localStorage.setItem(RECENT_KEY, JSON.stringify(trimmed));
    } catch (_) {}
    return trimmed;
  }

  function clearRecent() {
    try {
      window.localStorage.removeItem(RECENT_KEY);
    } catch (_) {}
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getEls() {
    return {
      overlay: document.getElementById("dthCmdkOverlay"),
      input: document.getElementById("dthCmdkInput"),
      results: document.getElementById("dthCmdkResults"),
      recentWrap: document.getElementById("dthCmdkRecentWrap"),
      recentList: document.getElementById("dthCmdkRecentList"),
    };
  }

  function renderRecent(query) {
    const { recentWrap, recentList } = getEls();
    if (!recentWrap || !recentList) return;
    const recent = getRecent();
    if (String(query || "").trim() || !recent.length) {
      recentWrap.hidden = true;
      return;
    }
    recentWrap.hidden = false;
    recentList.innerHTML = recent
      .map(
        (term) =>
          `<button type="button" class="dth-cmdk-recent-chip" data-cmdk-recent="${esc(term)}">${esc(term)}</button>`
      )
      .join("");
  }

  function highlightActive() {
    const { results } = getEls();
    if (!results) return;
    const rows = Array.from(results.querySelectorAll("[data-cmdk-idx]"));
    rows.forEach((row) => {
      const idx = Number(row.getAttribute("data-cmdk-idx"));
      const isAct = idx === activeIdx;
      row.classList.toggle("is-active", isAct);
      row.setAttribute("aria-selected", isAct ? "true" : "false");
      if (isAct && typeof row.scrollIntoView === "function") {
        row.scrollIntoView({ block: "nearest" });
      }
    });
  }

  function renderResults(query) {
    const { results } = getEls();
    if (!results) return;
    renderRecent(query);

    const matches = search(query);
    renderedItems = [];
    activeIdx = 0;

    if (!matches.length) {
      results.innerHTML =
        '<div class="dth-cmdk-empty">Không tìm thấy kết quả phù hợp. Thử từ khóa khác (VD: buff tiktok, locket gold, tra cứu).</div>';
      return;
    }

    const htmlParts = [];
    GROUPS.forEach((grp) => {
      const groupItems = matches.filter((it) => it.group === grp);
      if (!groupItems.length) return;
      htmlParts.push(`<div class="dth-cmdk-group" role="group" aria-label="${esc(grp)}">`);
      htmlParts.push(`<div class="dth-cmdk-group-title">${esc(grp)}</div>`);
      groupItems.forEach((it) => {
        const idx = renderedItems.length;
        renderedItems.push(it);
        const badgeHtml = it.badge ? `<span class="dth-cmdk-badge">${esc(it.badge)}</span>` : "";
        const priceHtml = it.price ? `<span class="dth-cmdk-price num">${esc(it.price)}</span>` : "";
        htmlParts.push(
          `<a href="${esc(it.url)}" class="dth-cmdk-item${idx === 0 ? " is-active" : ""}" role="option" aria-selected="${idx === 0 ? "true" : "false"}" data-cmdk-idx="${idx}">` +
            `<div class="dth-cmdk-item-main">` +
              `<div class="dth-cmdk-item-head"><span class="dth-cmdk-item-title">${esc(it.title)}</span>${badgeHtml}</div>` +
              (it.desc ? `<div class="dth-cmdk-item-desc">${esc(it.desc)}</div>` : "") +
            `</div>` +
            priceHtml +
          `</a>`
        );
      });
      htmlParts.push("</div>");
    });
    results.innerHTML = htmlParts.join("");
  }

  function openPalette(query) {
    const { overlay, input } = getEls();
    if (!overlay) return;
    lastFocusEl = document.activeElement;
    ensureIndex();
    overlay.hidden = false;
    document.body.classList.add("dth-cmdk-open");
    if (input && typeof query === "string") input.value = query;
    renderResults(input ? input.value : "");
    if (input) {
      input.focus();
      input.select();
    }
  }

  function closePalette() {
    const { overlay } = getEls();
    if (!overlay || overlay.hidden) return;
    overlay.hidden = true;
    document.body.classList.remove("dth-cmdk-open");
    if (lastFocusEl && typeof lastFocusEl.focus === "function") {
      try {
        lastFocusEl.focus();
      } catch (_) {}
    }
  }

  function navigateToItem(item) {
    if (!item || !item.url) return;
    const { input } = getEls();
    const q = input ? input.value.trim() : "";
    if (q) saveRecent(q);
    closePalette();
    window.location.href = item.url;
  }

  function initCommandPalette() {
    if (window.location.pathname.startsWith("/admin")) return;
    const { overlay, input, results } = getEls();
    if (!overlay || overlay.dataset.cmdkBound === "1") return;
    overlay.dataset.cmdkBound = "1";

    // Global Ctrl/Cmd+K shortcut
    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && String(ev.key || "").toLowerCase() === "k") {
        ev.preventDefault();
        if (overlay.hidden) openPalette();
        else closePalette();
        return;
      }
      if (!overlay.hidden && ev.key === "Escape") {
        ev.preventDefault();
        closePalette();
      }
    });

    // Click triggers (#btnHeaderCmdPalette, [data-open-cmdk], backdrop, close, recent chip, item)
    document.addEventListener("click", (ev) => {
      const openBtn = ev.target && ev.target.closest ? ev.target.closest("#btnHeaderCmdPalette, [data-open-cmdk]") : null;
      if (openBtn) {
        ev.preventDefault();
        openPalette();
        return;
      }
      if (overlay.hidden) return;

      if (ev.target === overlay || (ev.target.closest && ev.target.closest("[data-cmdk-close]"))) {
        ev.preventDefault();
        closePalette();
        return;
      }
      const clearBtn = ev.target.closest ? ev.target.closest("[data-cmdk-clear-recent]") : null;
      if (clearBtn) {
        ev.preventDefault();
        clearRecent();
        renderRecent(input ? input.value : "");
        return;
      }
      const chip = ev.target.closest ? ev.target.closest("[data-cmdk-recent]") : null;
      if (chip && input) {
        ev.preventDefault();
        input.value = chip.getAttribute("data-cmdk-recent") || "";
        renderResults(input.value);
        input.focus();
        return;
      }
      const row = ev.target.closest ? ev.target.closest("[data-cmdk-idx]") : null;
      if (row) {
        const idx = Number(row.getAttribute("data-cmdk-idx"));
        if (renderedItems[idx] && input && input.value.trim()) {
          saveRecent(input.value.trim());
        }
      }
    });

    if (input) {
      input.addEventListener("input", () => {
        renderResults(input.value);
      });
      input.addEventListener("keydown", (ev) => {
        if (!renderedItems.length) return;
        if (ev.key === "ArrowDown") {
          ev.preventDefault();
          activeIdx = (activeIdx + 1) % renderedItems.length;
          highlightActive();
        } else if (ev.key === "ArrowUp") {
          ev.preventDefault();
          activeIdx = (activeIdx - 1 + renderedItems.length) % renderedItems.length;
          highlightActive();
        } else if (ev.key === "Enter") {
          ev.preventDefault();
          navigateToItem(renderedItems[activeIdx]);
        }
      });
    }

    if (results) {
      results.addEventListener("mousemove", (ev) => {
        const row = ev.target && ev.target.closest ? ev.target.closest("[data-cmdk-idx]") : null;
        if (!row) return;
        const idx = Number(row.getAttribute("data-cmdk-idx"));
        if (Number.isFinite(idx) && idx !== activeIdx) {
          activeIdx = idx;
          highlightActive();
        }
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initCommandPalette, { once: true });
  } else {
    initCommandPalette();
  }

  window.DTHCmdK = {
    RECENT_KEY,
    MAX_RECENT,
    normalizeVi,
    search,
    open: openPalette,
    close: closePalette,
    getRecent,
    saveRecent,
    clearRecent,
  };
})();
