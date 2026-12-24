(() => {
  "use strict";

  const CART_KEY = "dth_cart_items";
  const CART_MAX = 10;
  const API_URL = "/api/ai/combo-builder";

  let toastTimer = null;

  function formatVnd(amount) {
    const n = Math.max(0, Math.round(Number(amount) || 0));
    return n.toLocaleString("vi-VN") + "đ";
  }

  function showToast(msg, isError = false) {
    const el = document.getElementById("cbToast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3800);
  }

  function readCart() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(CART_KEY) || "[]");
      return Array.isArray(parsed) ? parsed.slice(0, CART_MAX) : [];
    } catch (_) {
      return [];
    }
  }

  function writeCart(items) {
    const clipped = Array.isArray(items) ? items.slice(0, CART_MAX) : [];
    try {
      window.localStorage.setItem(CART_KEY, JSON.stringify(clipped));
    } catch (_) {}
    const badge = document.getElementById("headerCartBadge");
    if (badge) {
      badge.textContent = String(clipped.length);
      badge.hidden = clipped.length === 0;
    }
    return clipped;
  }

  function addComboToCart(combo, targetLink) {
    const existing = readCart();
    const room = CART_MAX - existing.length;
    const comboItems = Array.isArray(combo && combo.items) ? combo.items : [];
    if (!comboItems.length) {
      return { ok: false, added: 0, totalInCart: existing.length };
    }
    if (room < comboItems.length) {
      showToast(`Giỏ hàng chỉ còn trống ${room} vị trí (tối đa ${CART_MAX} món). Vui lòng bớt món trước khi thêm combo.`, true);
      return { ok: false, added: 0, totalInCart: existing.length };
    }

    const cleanTarget = String(targetLink || "").trim();
    const additions = comboItems.map((it, idx) => ({
      id: `${Date.now()}_${idx}_${Math.random().toString(36).slice(2, 6)}`,
      service_type: "mxh",
      title: `${it.name} (${Number(it.qty || 0).toLocaleString("vi-VN")})`,
      target: cleanTarget || "Nhập link kênh / bài viết khi thanh toán",
      link: cleanTarget,
      service_id: it.service_id,
      quantity: Number(it.qty || 1),
      comments: "",
      raw_amount: Number(it.total_vnd || 0),
      amount: Number(it.total_vnd || 0),
      is_gift: false,
      combo_id: combo.id,
      combo_title: combo.title,
    }));

    const updated = writeCart([...existing, ...additions]);
    showToast(`Đã thêm ${additions.length} gói thuộc "${combo.title}" vào giỏ hàng (${updated.length}/${CART_MAX}).`);
    return { ok: true, added: additions.length, totalInCart: updated.length };
  }

  async function copyComboSummary(combo, btn) {
    const lines = [
      `${combo.title} — Tổng: ${combo.total_formatted} (${combo.platform_label} • ${combo.goal_label})`,
      ...(combo.items || []).map((it) => `- ${it.name}: ${Number(it.qty).toLocaleString("vi-VN")} ${it.unit} (${it.price_formatted})`),
    ];
    if (combo.ai_explanation) lines.push(`Gợi ý: ${combo.ai_explanation}`);
    if (combo.ai_run_order) lines.push(`Thứ tự chạy: ${combo.ai_run_order}`);

    const text = lines.join("\n");
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
      }
      if (btn) {
        const old = btn.textContent;
        btn.textContent = "Đã sao chép";
        setTimeout(() => {
          btn.textContent = old || "Sao chép";
        }, 1600);
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  function renderCombos(container, combos, targetLinkInput) {
    container.innerHTML = "";
    if (!Array.isArray(combos) || !combos.length) {
      const empty = document.createElement("p");
      empty.className = "dth-cb-empty";
      empty.textContent = "Không tìm thấy tổ hợp phù hợp trong ngân sách này. Bạn thử tăng nhẹ ngân sách nhé.";
      container.appendChild(empty);
      return;
    }

    combos.forEach((combo, idx) => {
      const card = document.createElement("article");
      card.className = "dth-cb-card" + (idx === 1 ? " is-featured" : "");
      card.setAttribute("data-combo-id", combo.id || "");

      const head = document.createElement("div");
      head.className = "dth-cb-card-head";

      const badge = document.createElement("span");
      badge.className = "dth-cb-badge";
      badge.textContent = combo.badge || "Tối ưu";
      head.appendChild(badge);

      const title = document.createElement("h2");
      title.className = "dth-cb-card-title";
      title.textContent = combo.title || "Combo đề xuất";
      head.appendChild(title);

      const priceRow = document.createElement("div");
      priceRow.className = "dth-cb-price-row";
      const totalStrong = document.createElement("strong");
      totalStrong.className = "dth-cb-total";
      totalStrong.textContent = combo.total_formatted || formatVnd(combo.total_vnd);
      priceRow.appendChild(totalStrong);

      const remSpan = document.createElement("span");
      remSpan.className = "dth-cb-remaining";
      remSpan.textContent = `Còn dư ${combo.remaining_formatted || formatVnd(combo.remaining_vnd)}`;
      priceRow.appendChild(remSpan);
      head.appendChild(priceRow);
      card.appendChild(head);

      const ul = document.createElement("ul");
      ul.className = "dth-cb-item-list";
      (combo.items || []).forEach((it) => {
        const li = document.createElement("li");
        li.className = "dth-cb-item";
        const left = document.createElement("div");
        const nameEl = document.createElement("strong");
        nameEl.textContent = it.name;
        const qtyEl = document.createElement("small");
        qtyEl.textContent = `${Number(it.qty || 0).toLocaleString("vi-VN")} ${it.unit || ""}${it.warranty ? " • " + it.warranty : ""}`;
        left.appendChild(nameEl);
        left.appendChild(qtyEl);

        const priceEl = document.createElement("span");
        priceEl.className = "dth-cb-item-price";
        priceEl.textContent = it.price_formatted || formatVnd(it.total_vnd);

        li.appendChild(left);
        li.appendChild(priceEl);
        ul.appendChild(li);
      });
      card.appendChild(ul);

      // Step 2 AI explanation block — gracefully omitted if AI errored or unconfigured
      if (combo.ai_explanation || combo.ai_run_order) {
        const aiBox = document.createElement("div");
        aiBox.className = "dth-cb-ai-box";
        if (combo.ai_explanation) {
          const p = document.createElement("p");
          p.textContent = combo.ai_explanation;
          aiBox.appendChild(p);
        }
        if (combo.ai_run_order) {
          const ord = document.createElement("p");
          ord.className = "dth-cb-run-order";
          ord.textContent = `Thứ tự chạy: ${combo.ai_run_order}`;
          aiBox.appendChild(ord);
        }
        card.appendChild(aiBox);
      }

      const actions = document.createElement("div");
      actions.className = "dth-cb-card-actions";

      const orderBtn = document.createElement("button");
      orderBtn.type = "button";
      orderBtn.className = "dth-cb-order-btn";
      orderBtn.setAttribute("data-add-combo-id", combo.id || "");
      orderBtn.textContent = `Đặt cả combo (${(combo.items || []).length} gói)`;
      orderBtn.addEventListener("click", () => {
        const linkVal = targetLinkInput ? targetLinkInput.value : "";
        const res = addComboToCart(combo, linkVal);
        if (res.ok) {
          orderBtn.textContent = `Đã thêm vào giỏ (${res.added} gói)`;
        }
      });
      actions.appendChild(orderBtn);

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "dth-cb-copy-btn";
      copyBtn.setAttribute("data-copy-combo-id", combo.id || "");
      copyBtn.setAttribute("aria-label", `Sao chép chi tiết ${combo.title}`);
      copyBtn.textContent = "Sao chép";
      copyBtn.addEventListener("click", () => {
        copyComboSummary(combo, copyBtn);
      });
      actions.appendChild(copyBtn);

      const goCartLink = document.createElement("a");
      goCartLink.className = "dth-cb-cart-link";
      goCartLink.href = "/?tab=mxh";
      goCartLink.textContent = "Mở giỏ hàng thanh toán →";
      actions.appendChild(goCartLink);

      card.appendChild(actions);
      container.appendChild(card);
    });
  }

  function initComboBuilder() {
    const root = document.querySelector("[data-combo-builder-root]");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const form = document.getElementById("comboBuilderForm");
    const range = document.getElementById("cbBudgetRange");
    const display = document.getElementById("cbBudgetDisplay");
    const platformSel = document.getElementById("cbPlatform");
    const goalSel = document.getElementById("cbGoal");
    const tfSel = document.getElementById("cbTimeframe");
    const targetInput = document.getElementById("cbTargetLink");
    const submitBtn = document.getElementById("btnBuildCombo");
    const statusEl = document.getElementById("cbStatusBanner");
    const gridEl = document.getElementById("cbResultsGrid");
    const presetBtns = Array.from(document.querySelectorAll("[data-budget-preset]"));

    if (!form || !range || !display || !gridEl) return;

    function syncBudgetUi(val) {
      const clean = Math.max(50000, Math.min(5000000, Number(val) || 200000));
      range.value = String(clean);
      display.textContent = formatVnd(clean);
      presetBtns.forEach((b) => {
        b.classList.toggle("is-active", Number(b.getAttribute("data-budget-preset")) === clean);
      });
    }

    range.addEventListener("input", () => syncBudgetUi(range.value));
    presetBtns.forEach((btn) => {
      btn.addEventListener("click", () => syncBudgetUi(btn.getAttribute("data-budget-preset")));
    });

    async function fetchCombos() {
      if (submitBtn) submitBtn.disabled = true;
      if (statusEl) {
        statusEl.hidden = false;
        statusEl.textContent = "Đang tối ưu tổ hợp gói theo bảng giá thật...";
      }
      try {
        const res = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            budget: Number(range.value),
            platform: platformSel ? platformSel.value : "tiktok",
            goal: goalSel ? goalSel.value : "follow",
            timeframe: tfSel ? tfSel.value : "natural",
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Không thể gợi ý combo lúc này.");
        }
        renderCombos(gridEl, data.combos || [], targetInput);
        if (statusEl) {
          const note =
            data.ai_status === "ok"
              ? `Đã tạo ${data.combos.length} combo tối ưu trong ngân sách ${data.inputs.budget_formatted} kèm lời khuyên từ AI.`
              : data.ai_status === "unconfigured"
                ? "Chưa cấu hình AI. Combo được tính theo bảng giá hiện tại."
                : "API AI tạm không khả dụng. Combo được tính theo bảng giá hiện tại.";
          statusEl.textContent = note;
          statusEl.hidden = false;
        }
      } catch (err) {
        if (statusEl) {
          statusEl.textContent = (err && err.message) || "Kết nối gián đoạn, vui lòng thử lại.";
          statusEl.hidden = false;
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    }

    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      fetchCombos();
    });

    syncBudgetUi(range.value);
    // Request the paid provider only after the user submits.

    window.DTHComboBuilder = {
      CART_KEY,
      formatVnd,
      addComboToCart,
      readCart,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initComboBuilder, { once: true });
  } else {
    initComboBuilder();
  }
})();
