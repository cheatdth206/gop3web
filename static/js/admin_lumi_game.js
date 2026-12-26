/* The adventure tab and the backup tokens of /admin/lumi. Every value shown comes from the server; text is set with textContent. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("lumiAdmin");
  if (!root || !$("lgKeys")) return;

  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
    return node;
  };
  const number = (value) => Number(value || 0).toLocaleString("vi-VN");
  const money = (value) => `${number(value)}đ`;
  const clock = new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
  const when = (epoch) => (epoch ? clock.format(new Date(epoch * 1000)) : "—");
  const cell = (...content) => el("td", {}, ...content);
  const empty = (columns, text) => el("tr", {}, el("td", { colSpan: columns, textContent: text }));
  const badge = (text, style = "") => el("span", { className: `admin-badge ${style}`, textContent: text });
  const stat = (name, value, note) => el("div", {}, el("dt", { textContent: name }), el("dd", { textContent: value }), note ? el("small", { textContent: note }) : null);

  async function call(path, body) {
    const options = body === undefined ? {} : { method: "POST", body: JSON.stringify(body), timeoutMs: 30000 };
    try {
      return await window.adminFetch(`/api/admin/lumi${path}`, options);
    } catch (error) {
      if (!error.status && body !== undefined) error.message = "Mất kết nối. Chưa rõ máy chủ đã lưu chưa, hãy tải lại để xem.";
      throw error;
    }
  }

  async function busy(button, work) {
    if (!button || button.disabled) return;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    try { await work(); } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }

  function say(node, text, kind = "") {
    const line = node.matches(".lumi-note") ? node : node.querySelector("[data-form-status]");
    line.textContent = text;
    line.dataset.kind = kind;
  }

  const small = (text, onClick) => {
    const button = el("button", { type: "button", className: "btn-admin-secondary", textContent: text });
    button.addEventListener("click", () => busy(button, onClick));
    return button;
  };

  // --- Backup tokens ---------------------------------------------------------------------------------------------
  const STATE = { ok: ["Tốt", "badge-green"], unchecked: ["Chưa dùng", ""], resting: ["Đang nghỉ", "badge-yellow"], error: ["Lỗi lần gần nhất", "badge-red"], off: ["Đang tắt", ""] };
  const keyForm = $("lgKeyForm");
  let keys = [], editing = null;

  function password() {
    const value = $("lgKeyPassword").value;
    if (!value) {
      say(keyForm, "Nhập mật khẩu quản trị ở biểu mẫu bên dưới để xác nhận.", "error");
      $("lgKeyPassword").focus();
    }
    return value;
  }

  function showResult(text, kind) {
    const box = $("lgKeyResult");
    box.hidden = false;
    box.dataset.kind = kind;
    box.textContent = text;
  }

  function drawPool(data) {
    keys = data.keys;
    $("lgKeys").replaceChildren(...(keys.length ? keys.map((key, index) => {
      const [label, style] = STATE[key.state];
      const detail = [key.message, key.latency_ms ? `${number(key.latency_ms)} ms` : "", key.resting_until ? `nghỉ tới ${when(key.resting_until)}` : "", key.last_ok_at ? `tốt lúc ${when(key.last_ok_at)}` : ""].filter(Boolean).join(" • ");
      const up = small("Lên", () => reorder(index, -1));
      up.disabled = index === 0;
      up.ariaLabel = `Dùng ${key.label || key.mask} sớm hơn`;
      return el("tr", {}, cell(String(index + 1)), cell(el("strong", { textContent: key.label || `Token ${key.id}` })),
        cell(key.model, el("br"), el("small", { textContent: key.provider_label })), cell(el("code", { textContent: key.mask })),
        cell(badge(label, style), el("br"), el("small", { textContent: detail })),
        cell(el("div", { className: "lumi-actions" }, small("Kiểm tra", () => testKey(key)), up, small("Sửa", () => editKey(key)),
          small(key.enabled ? "Tắt" : "Bật", () => toggleKey(key)), small("Xóa", () => removeKey(key)))));
    }) : [empty(6, "Chưa có token dự phòng. Khi token chính lỗi, LUMI dùng lời thoại có sẵn.")]));
    const usage = data.usage, top = Math.max(1, ...usage.days.map((day) => day.tokens));
    $("lgUsage").replaceChildren(
      el("div", {}, el("h3", { textContent: "Token AI 7 ngày qua" }), el("ul", { className: "lumi-bars" }, ...usage.days.map((day) => {
        const fill = el("i");
        fill.style.width = `${(day.tokens / top) * 100}%`;
        return el("li", { title: `${day.day}: ${number(day.tokens)} token, ${number(day.calls)} lượt, ${number(day.failed)} lỗi` },
          el("span", { className: "lumi-bar-label", textContent: day.day.slice(5).split("-").reverse().join("/") }), el("span", { className: "lumi-bar-track", ariaHidden: "true" }, fill), el("b", { textContent: number(day.tokens) }));
      }))),
      el("div", {}, el("h3", { textContent: "Hôm nay theo từng token" }), usage.today.length ? el("ul", { className: "lumi-health" }, ...usage.today.map((row) => el("li", {},
        el("strong", { textContent: row.name }), badge(`${number(row.calls)} lượt`), el("span", { textContent: `${number(row.tokens_in)} vào • ${number(row.tokens_out)} ra • ${number(row.failed)} lỗi` }))))
        : el("p", { className: "card-subtitle", textContent: "Hôm nay chưa gọi AI lần nào." })));
  }

  const loadPool = () => call("/ai/keys").then(drawPool).catch((error) => $("lgKeys").replaceChildren(empty(6, error.message)));

  async function reorder(index, step) {
    const order = keys.map((key) => key.id);
    [order[index], order[index + step]] = [order[index + step], order[index]];
    try { drawPool(await call("/ai/keys/order", { order })); } catch (error) { showResult(error.message, "error"); loadPool(); }
  }

  async function testKey(key) {
    showResult(`Đang gọi thử ${key.label || key.mask}…`, "");
    try {
      const data = await call(`/ai/keys/${key.id}/test`, {});
      const result = data.result;
      drawPool(data);
      showResult(result.success ? `Kết nối tốt: ${number(result.latency_ms)} ms, HTTP 200. LUMI đáp: “${result.reply}”`
        : `Chưa được (${result.error_code}${result.status ? `, HTTP ${result.status}` : ""}). ${result.message}`, result.success ? "success" : "error");
    } catch (error) { showResult(error.message, "error"); }
  }

  async function toggleKey(key) {
    const body = { enabled: !key.enabled };
    if (body.enabled) {
      body.password = password();
      if (!body.password) return;
    }
    try { drawPool(await call(`/ai/keys/${key.id}`, body)); } catch (error) { say(keyForm, error.message, "error"); }
  }

  async function removeKey(key) {
    const secret = password();
    if (!secret || !window.confirm(`Xóa token dự phòng ${key.label || key.mask}?`)) return;
    try {
      const data = await call(`/ai/keys/${key.id}/delete`, { password: secret });
      drawPool(data);
      if (editing === key.id) stopEditing();
      say(keyForm, data.msg, "success");
    } catch (error) { say(keyForm, error.message, "error"); }
  }

  const showCustom = () => {
    const custom = $("lgKeyProvider").value === "custom";
    $("lgKeyCustom").hidden = !custom;
    $("lgKeyUrl").disabled = !custom;
    $("lgKeyUrl").required = custom;
  };

  function editKey(key) {
    editing = key.id;
    $("lgKeyTitle").textContent = `Sửa ${key.label || `token ${key.id}`}`;
    $("lgKeyLabel").value = key.label;
    $("lgKeyProvider").value = key.provider;
    $("lgKeyModel").value = key.model;
    $("lgKeyUrl").value = key.provider === "custom" ? key.base_url : "";
    $("lgKeyToken").value = "";
    $("lgKeyToken").placeholder = `Đang lưu ${key.mask}, để trống để giữ`;
    $("lgKeyCancel").hidden = false;
    showCustom();
    $("lgKeyLabel").focus();
  }

  function stopEditing() {
    editing = null;
    keyForm.reset();
    $("lgKeyTitle").textContent = "Thêm token dự phòng";
    $("lgKeyToken").placeholder = "";
    $("lgKeyCancel").hidden = true;
    showCustom();
  }

  $("lgKeyProvider").addEventListener("change", showCustom);
  $("lgKeyCancel").addEventListener("click", stopEditing);
  keyForm.addEventListener("submit", (event) => {
    event.preventDefault();
    busy(event.submitter, async () => {
      const body = Object.fromEntries(new FormData(keyForm));
      say(keyForm, "Đang lưu…");
      try {
        const data = await call(editing ? `/ai/keys/${editing}` : "/ai/keys", body);
        drawPool(data);
        stopEditing();
        say(keyForm, data.msg, "success");
      } catch (error) { say(keyForm, error.message, "error"); }
    });
  });

  // --- Today, vouchers and presents --------------------------------------------------------------------------------
  function drawLive(data) {
    const live = data.live, boss = live.boss, budget = live.voucher;
    $("lgStats").replaceChildren(
      stat("Khách đang nuôi", number(live.pets), `${number(live.cared_today)} khách chăm hôm nay`),
      stat("Khách vượt ải", number(live.climbers), `${number(live.fights_total)} trận hôm nay, tính cả đấu trường và Boss`),
      stat("Token AI hôm nay", number(live.ai.tokens), `${number(live.ai.calls)} lượt • ${number(live.ai.failed)} lỗi`),
      stat("Điểm phát ra", number(live.points_in), `Khách tiêu ${number(live.points_out)}`),
      stat("Boss thế giới", !boss.enabled ? "Đang tắt" : boss.open ? `Còn ${boss.left_pct}%` : when(boss.starts_at), boss.enabled ? `${number(boss.fighters)} khách tham chiến` : "Bật ở mục bên dưới"),
      stat("Bang hội", number(live.clans)));
    $("lgBudget").textContent = budget.enabled
      ? `Hôm nay đã phát ${money(budget.amount)} trên trần ${money(budget.daily_amount)}, ${number(budget.count)} trên ${number(budget.daily_count)} voucher. ${budget.open ? "Còn phát được." : "Đã chạm trần, rương đang phát điểm và đá rèn thay thế."}`
      : "Đang tắt: rương cột mốc chỉ phát điểm và đá rèn.";
    $("lgVouchers").replaceChildren(...(data.vouchers.length ? data.vouchers.map((row) => el("tr", {}, cell(when(row.at)), cell(row.name),
      cell(el("code", { textContent: row.code })), cell(money(row.amount)), cell(row.source.replace("chest_stage_", "Ải ").replace("chest_streak_", "Chuỗi ngày ")), cell(row.status))) : [empty(6, "Chưa phát voucher nào.")]));
    drawGifts(data.gifts);
    $("lgTime").textContent = `Cập nhật lúc ${when(data.server_time)}`;
  }

  const loadLive = () => call("/live").then(drawLive).catch((error) => { $("lgTime").textContent = `Không tải được số liệu: ${error.message}`; });
  $("lgRefresh").addEventListener("click", (event) => busy(event.currentTarget, loadLive));

  const rates = ["gmCommon", "gmRare", "gmEpic", "gmMythic"];
  const showRates = () => {
    const values = rates.map((id) => Number($(id).value) || 0), total = values.reduce((sum, value) => sum + value, 0);
    $("lgRates").textContent = total === 1000 ? `Tương đương ${values.map((value) => `${value / 10}%`).join(" / ")}.` : `Tổng đang là ${number(total)}, cần đúng 1.000.`;
  };
  $("lumiGameForm").addEventListener("input", showRates);
  window.addEventListener("lumi:config", () => { setTimeout(showRates); if (loaded.has("adventure")) loadLive(); });

  const giftForm = $("lgGift");
  let picker = null, giftOp = null;
  giftForm.addEventListener("input", () => { giftOp = null; });
  giftForm.addEventListener("submit", (event) => {
    event.preventDefault();
    busy(event.submitter, async () => {
      const fields = Object.fromEntries(new FormData(giftForm));
      if (!fields.user.trim() && !fields.password) {
        say(giftForm, "Tặng toàn server cần mật khẩu quản trị.", "error");
        $("lgGiftPassword").focus();
        return;
      }
      giftOp = giftOp || crypto.randomUUID();  // Kept until answered, so a resend is not a second present.
      try {
        const data = await call("/gifts", { ...fields, user: fields.user.trim(), points: Number(fields.points || 0), days: Number(fields.days), items: picker.items(), op: giftOp });
        giftForm.reset();
        picker.clear();
        resetGift();
        drawGifts(data.gifts);
        say(giftForm, data.msg, "success");
      } catch (error) { say(giftForm, error.message, "error"); }
    });
  });

  function resetGift() {
    $("lgGiftPoints").value = 0;
    $("lgGiftDays").value = 7;
  }

  function drawGifts(gifts) {
    $("lgGifts").replaceChildren(...(gifts.length ? gifts.map((gift) => el("tr", {}, cell(when(gift.created_at)), cell(el("strong", { textContent: gift.title }), el("br"), el("small", { textContent: gift.by })),
      cell([...gift.items.map((item) => `${item.name} × ${number(item.quantity)}`), gift.points ? `${number(gift.points)} điểm` : ""].filter(Boolean).join(", ")),
      cell(gift.for), cell(number(gift.opened)), cell(gift.cancelled ? badge("Đã thu lại") : when(gift.expires_at)),
      cell(gift.cancelled || gift.expires_at * 1000 < Date.now() ? "" : small("Thu lại", async () => {
        if (!window.confirm(`Thu lại “${gift.title}”? Khách đã mở vẫn giữ quà.`)) return;
        try {
          const data = await call(`/gifts/${gift.id}/cancel`, {});
          drawGifts(data.gifts);
          say(giftForm, data.msg, "success");
        } catch (error) { say(giftForm, error.message, "error"); }
      })))) : [empty(7, "Chưa gửi quà nào.")]));
  }

  // --- Clans -----------------------------------------------------------------------------------------------------------
  async function loadClans() {
    try {
      const { clans } = await call(`/clans?q=${encodeURIComponent($("lgClanQuery").value.trim())}`);
      $("lgClans").replaceChildren(...(clans.length ? clans.map((clan) => el("tr", {}, cell(el("strong", { textContent: clan.name })), cell(String(clan.level)),
        cell(`${clan.members}/${clan.capacity}`), cell(clan.notice || "—"), cell(small("Giải tán", async () => {
          const reason = $("lgClanReason").value.trim();
          if (reason.length < 5) { say($("lgClanNote"), "Nhập lý do ít nhất 5 ký tự trước khi giải tán.", "error"); $("lgClanReason").focus(); return; }
          if (!window.confirm(`Giải tán bang ${clan.name}? Không hoàn tác được.`)) return;
          try {
            say($("lgClanNote"), (await call(`/clans/${clan.id}/disband`, { reason })).msg, "success");
            $("lgClanReason").value = "";
          } catch (error) { say($("lgClanNote"), error.message, "error"); }
          loadClans();
        })))) : [empty(5, "Chưa có bang nào.")]));
    } catch (error) { $("lgClans").replaceChildren(empty(5, error.message)); }
  }
  $("lgClanSearch").addEventListener("submit", (event) => { event.preventDefault(); busy(event.submitter, loadClans); });

  // --- Load a tab when it is first shown ------------------------------------------------------------------------------------
  const loaded = new Set();
  function show(tab) {
    if (loaded.has(tab) || !["ai", "adventure"].includes(tab)) return;
    loaded.add(tab);
    if (tab === "ai") { loadPool(); return; }
    loadLive();
    loadClans();
    showRates();
    window.lumiGiftBuilder(giftForm).then((made) => { picker = made; }).catch((error) => say(giftForm, error.message, "error"));
  }
  resetGift();
  showCustom();
  window.addEventListener("admin:tab-change", (event) => show(event.detail.tab));
  show(root.querySelector("[data-adm-tabs]").dataset.activeTab);
})();
