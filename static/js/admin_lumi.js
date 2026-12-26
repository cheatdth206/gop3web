/* /admin/lumi. Every value shown comes from the server; text is always set with textContent. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("lumiAdmin");
  if (!root) return;

  let config = null;
  let customer = null;
  let oldestEntry = null;
  let syncPreview = null;

  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  };
  const number = (value) => Number(value || 0).toLocaleString("vi-VN");
  const clock = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric",
  });
  const when = (epoch) => (epoch ? clock.format(new Date(epoch * 1000)) : "chưa có");
  const operationKey = () => crypto.randomUUID();

  async function call(path, body) {
    const options = body === undefined ? {} : { method: "POST", body: JSON.stringify(body), timeoutMs: 20000 };
    try {
      return await window.adminFetch(`/api/admin/lumi${path}`, options);
    } catch (error) {
      error.conflict = error.status === 409;
      if (!error.status && body !== undefined) {
        error.message = "Mất kết nối. Chưa rõ máy chủ đã lưu chưa, hãy tải lại để xem.";
      }
      throw error;
    }
  }

  function say(form, text, kind = "") {
    const line = form.querySelector("[data-form-status]");
    line.textContent = text;
    line.dataset.kind = kind;
  }

  async function busy(button, work) {
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    try { await work(); } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }

  function banner(text) {
    $("lumiBannerText").textContent = text;
    $("lumiBanner").hidden = !text;
  }

  // --- Settings forms -----------------------------------------------------------------------------------

  const FORMS = {
    lumiAiForm: { section: "ai", fields: ["enabled", "provider", "protocol", "base_url", "model"] },
    lumiTuningForm: { section: "ai", fields: ["temperature", "max_tokens"] },
    lumiPersonaForm: { section: "persona", fields: ["name", "style", "system_prompt"] },
    lumiEconomyForm: { section: "economy", fields: ["rate", "welcome_bonus", "free_turns", "turn_fee", "per_minute", "per_day"] },
    lumiAccessForm: { section: "access", fields: ["mode", "pilot_ids"] },
    lumiPricesForm: { section: "prices", fields: null },
    lumiGameForm: { section: "game", fields: null },
    lumiBossForm: { section: "boss", fields: null },
    lumiVoucherForm: { section: "voucher", fields: null },
    lumiReminderForm: { section: "reminder", fields: null },
  };

  const controlsOf = (form, spec) => [...form.elements].filter((input) => input.name && (!spec.fields || spec.fields.includes(input.name)));

  function read(form, spec) {
    const values = {};
    for (const input of controlsOf(form, spec)) {
      if (input.type === "checkbox") values[input.name] = input.checked;
      else if (!input.disabled) values[input.name] = input.type === "number" ? Number(input.value) : input.value;
    }
    return values;
  }

  function fill(id) {
    const spec = FORMS[id];
    const saved = spec.section === "prices" ? config.effective_prices : config[spec.section];
    for (const input of controlsOf($(id), spec)) {
      const value = saved[input.name];
      if (input.type === "checkbox") input.checked = Boolean(value);
      else input.value = Array.isArray(value) ? value.join("\n") : value ?? "";
    }
    if (id === "lumiAiForm") showProvider(false);
  }

  function showProvider(changed) {
    const option = $("lumiProvider").selectedOptions[0];
    const custom = option.value === "custom";
    if (!custom) {
      $("lumiBaseUrl").value = option.dataset.url;
      $("lumiProtocol").value = option.dataset.protocol;
    } else if (changed) {
      $("lumiBaseUrl").value = config.ai.provider === "custom" ? config.ai.base_url : "";
    }
    $("lumiBaseUrl").disabled = !custom;
    $("lumiProtocol").disabled = !custom;
    const gemini = option.value === "gemini";
    $("lumiGeminiModels").hidden = !gemini;
    $("lumiGeminiKeyHint").hidden = !gemini;
    $("lumiTokenLabel").textContent = gemini ? "Gemini API key" : "Token";
    $("lumiTest").textContent = gemini ? "Kiểm tra tạo nội dung" : "Kiểm tra kết nối token";
    if (changed) {
      clearSecrets();
      clearGeminiModels();
      $("lumiTestResult").hidden = true;
    }
    showToken();
  }

  function clearGeminiModels() {
    const list = $("lumiGeminiModelSelect");
    list.replaceChildren(el("option", {value: "", textContent: "Chọn model Gemini"}));
    list.hidden = true;
  }

  function showToken() {
    const token = config.token;
    const same = $("lumiProvider").value === config.ai.provider && $("lumiBaseUrl").value.replace(/\/+$/, "") === config.ai.base_url;
    let text;
    if (token.state === "unreadable") text = token.message;
    else if (token.state === "missing") text = "Chưa có token.";
    else if (token.state === "saved" && same) text = `Đang lưu: ${token.mask}. Để trống nghĩa là giữ nguyên.`;
    else text = `Token đang lưu (${token.mask}) thuộc về địa chỉ khác và sẽ không được gửi tới đây. Hãy nhập token mới.`;
    if (!token.storage_ready) text += " Máy chủ chưa có khóa mã hóa (LUMI_AI_ENC_KEY hoặc DATA_ENC_KEY, 32 byte dạng base64) nên chưa lưu được token.";
    $("lumiTokenState").textContent = text;
    $("lumiDeleteToken").hidden = token.state === "missing";
  }

  async function save(form, extra = {}) {
    const spec = FORMS[form.id];
    say(form, "Đang lưu…");
    try {
      const data = await call(`/config/${spec.section}`, { values: read(form, spec), version: config.version, ...extra });
      config = data.config;
      window.dispatchEvent(new CustomEvent("lumi:config", { detail: config }));
      fill(form.id);
      say(form, "Đã lưu.", "success");
      if (spec.section === "ai") $("lumiTestResult").hidden = true; // It described the draft of before.
      return true;
    } catch (error) {
      say(form, error.message, "error");
      if (error.conflict) banner("Cài đặt vừa được người khác thay đổi. Tải lại để xem bản mới; phần bạn đang nhập sẽ mất.");
      return false;
    }
  }

  for (const id of Object.keys(FORMS)) {
    const form = $(id);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      busy(event.submitter, async () => {
        const extra = {};
        if (id === "lumiAiForm" && $("lumiToken").value) {
          if (!$("lumiPassword").value) {
            say(form, "Nhập mật khẩu quản trị để thay token.", "error");
            $("lumiPassword").focus();
            return;
          }
          Object.assign(extra, { token: $("lumiToken").value, password: $("lumiPassword").value });
        }
        if (await save(form, extra) && id === "lumiAiForm") clearSecrets();
      });
    });
  }

  function clearSecrets() {
    $("lumiToken").value = "";
    $("lumiPassword").value = "";
    $("lumiPasswordRow").hidden = true;
    reveal(false);
  }

  function reveal(on) {
    $("lumiToken").type = on ? "text" : "password";
    $("lumiTokenShow").setAttribute("aria-pressed", String(on));
    $("lumiTokenShow").setAttribute("aria-label", on ? "Ẩn token đang nhập" : "Hiện token đang nhập");
  }

  $("lumiTokenShow").addEventListener("click", () => reveal($("lumiToken").type === "password"));
  $("lumiToken").addEventListener("input", () => {
    $("lumiPasswordRow").hidden = !$("lumiToken").value;
    clearGeminiModels();
    $("lumiTestResult").hidden = true;
  });
  $("lumiProvider").addEventListener("change", () => showProvider(true));
  $("lumiBaseUrl").addEventListener("input", showToken);

  $("lumiDeleteToken").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const form = $("lumiAiForm");
    $("lumiPasswordRow").hidden = false;
    if (!$("lumiPassword").value) {
      say(form, "Nhập mật khẩu quản trị rồi bấm Xóa token lần nữa.", "error");
      $("lumiPassword").focus();
      return;
    }
    if (!window.confirm("Xóa token của LUMI? AI sẽ tắt và LUMI dùng lời thoại có sẵn.")) return;
    form.elements.enabled.checked = false;
    if (await save(form, { delete_token: true, password: $("lumiPassword").value })) clearSecrets();
  }));

  $("lumiGeminiModelSelect").addEventListener("change", (event) => {
    if (event.target.value) $("lumiModel").value = event.target.value;
  });

  $("lumiCheckGemini").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const box = $("lumiTestResult"), list = $("lumiGeminiModelSelect");
    clearGeminiModels();
    box.hidden = false;
    box.dataset.kind = "";
    box.textContent = "Đang kiểm tra API key và đọc danh sách model từ Google…";
    const values = { ...read($("lumiAiForm"), FORMS.lumiAiForm), enabled: false };
    const token = $("lumiToken").value;
    try {
      const { result } = await call("/ai/gemini-models", { values, token });
      if ($("lumiProvider").value !== "gemini" || $("lumiToken").value !== token) return;
      box.dataset.kind = result.success ? "success" : "error";
      box.replaceChildren(el("p", {textContent: result.message}));
      if (!result.success) {
        box.append(el("p", {textContent: [result.error_code, result.provider_reason, result.status && `HTTP ${result.status}`].filter(Boolean).join(" • ")}));
        return;
      }
      for (const name of result.models) list.append(el("option", {value: name, textContent: name}));
      list.hidden = !result.models.length;
      const current = $("lumiModel").value.replace(/^models\//, "");
      if (result.models.includes(current)) list.value = current;
      box.append(el("p", {textContent: `${result.models.length} model hỗ trợ generateContent${result.partial ? " (danh sách chưa đầy đủ)" : ""}.`}));
      if (current && !result.models.includes(current)) box.append(el("p", {textContent: "Model đã nhập không có trong danh sách vừa tải. Chọn một model rồi thử tạo nội dung."}));
    } catch (error) {
      box.dataset.kind = "error";
      box.textContent = error.message;
    }
  }));

  $("lumiTest").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const box = $("lumiTestResult");
    box.hidden = false;
    box.dataset.kind = "";
    box.textContent = "Đang gọi thử, tối đa khoảng 8 giây…";
    try {
      const values = { ...read($("lumiAiForm"), FORMS.lumiAiForm), ...read($("lumiTuningForm"), FORMS.lumiTuningForm) };
      const { result } = await call("/ai/test", { values, token: $("lumiToken").value });
      box.dataset.kind = result.success ? "success" : "error";
      box.replaceChildren(
        el("p", {}, el("strong", { textContent: result.success ? "Thành công. " : "Chưa được. " }), result.message),
        el("p", { textContent: `Đích: ${result.target} • Model: ${result.model || "chưa nhập"}` }),
        result.success ? el("p", { textContent: `Độ trễ ${number(result.latency_ms)} ms • LUMI đáp: “${result.reply}” (${result.emotion})` })
          : el("p", { textContent: `Mã lỗi: ${result.error_code}${result.provider_reason ? ` • ${result.provider_reason}` : ""}${result.status ? ` • HTTP ${result.status}` : ""}` }),
        el("p", { textContent: result.is_saved_config ? "Đây là kết quả của cấu hình đang dùng." : "Đây là bản nháp, chưa lưu và chưa ảnh hưởng tới khách." }),
      );
      loadOverview();
    } catch (error) {
      box.dataset.kind = "error";
      box.textContent = error.message;
    }
  }));

  // --- Economy preview ------------------------------------------------------------------------------------

  $("lumiEcoCheck").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const box = $("lumiEcoPreview");
    box.hidden = false;
    try {
      const { preview } = await call("/economy/preview", { values: read($("lumiEconomyForm"), FORMS.lumiEconomyForm) });
      box.dataset.kind = "";
      box.replaceChildren(
        el("p", { textContent: `Đơn ${number(preview.example_vnd)}đ: hiện được ${number(preview.example_now)} điểm, theo mức mới ${number(preview.example_new)} điểm.` }),
        el("p", { textContent: preview.orders_30d
          ? `${number(preview.orders_30d)} đơn đã cộng trong 30 ngày qua: ${number(preview.points_30d_now)} điểm theo mức hiện tại, ${number(preview.points_30d_new)} điểm nếu áp mức mới.`
          : "30 ngày qua chưa có đơn nào được cộng điểm để so sánh." }),
        el("p", { textContent: preview.rate_changes ? "Chỉ đơn mới dùng mức mới. Điểm đã cộng không đổi." : "Tỷ lệ điểm không đổi." }),
      );
    } catch (error) {
      box.dataset.kind = "error";
      box.textContent = error.message;
    }
  }));

  // --- Overview -----------------------------------------------------------------------------------------------

  const BADGE = { ok: "badge-green", error: "badge-red", unchecked: "" };

  function healthRow(name, state, label, detail) {
    return el("li", {}, el("strong", { textContent: name }),
      el("span", { className: `admin-badge ${BADGE[state] || ""}`, textContent: label }), el("span", { textContent: detail }));
  }

  function describe(health) {
    if (health.state === "unchecked") return "Chưa có lần đo nào.";
    const parts = [];
    if (health.error_code) parts.push(health.message);
    if (health.latency_ms !== null) parts.push(`độ trễ ${number(health.latency_ms)} ms`);
    parts.push(`thành công gần nhất: ${when(health.last_ok_at)}`);
    if (health.last_error_at) parts.push(`lỗi gần nhất: ${when(health.last_error_at)}`);
    if (health.paused_until) parts.push(`tạm ngừng gọi tới ${when(health.paused_until)}`);
    return parts.join(" • ");
  }

  async function loadOverview() {
    const time = $("lumiOverviewTime");
    try {
      const { overview } = await call("/overview");
      const cards = [
        ["Thú đang nuôi", overview.pets, `${number(overview.pets_active_7d)} thú có tương tác trong 7 ngày`],
        ["Tổng điểm đã tiêu", overview.points_spent, "Mua ở cửa hàng và phí trò chuyện"],
        ["Điểm khách đang giữ", overview.points_available, "Dùng được ngay, không tính phần đang giữ chỗ"],
        ["Lượt AI hôm nay", overview.ai_today, "Chỉ tính lượt AI trả lời thành công"],
        ["Lượt dự phòng hôm nay", overview.fallback_today, "Lời thoại có sẵn, không tính phí"],
        ["Ca thiếu điểm", overview.cases_open, "Đang chờ bạn quyết định"],
      ];
      $("lumiStats").replaceChildren(...cards.map(([name, value, note]) => el("div", {},
        el("dt", { textContent: name }), el("dd", { textContent: number(value) }), el("small", { textContent: note }))));
      $("lumiStats").removeAttribute("aria-busy");
      const token = { saved: `Đã lưu ${overview.token.mask}`, missing: "Chưa có token", other_destination: "Token thuộc địa chỉ khác", unreadable: "Không giải mã được" }[overview.token.state];
      const books = overview.books_wrong === 0;
      $("lumiHealth").replaceChildren(
        healthRow("AI đang dùng", overview.ai_health.state, overview.ai_enabled ? overview.ai_health.label : "Đang tắt", `${token} • ${describe(overview.ai_health)}`),
        healthRow("Lần thử bản nháp", overview.draft_health.state, overview.draft_health.label, describe(overview.draft_health)),
        healthRow("Sổ điểm", books ? "ok" : "error", books ? "Khớp" : `${overview.books_wrong} tài khoản lệch`, "So số dư từng khách với tổng bút toán, vừa tính xong"),
        healthRow("Đồng bộ điểm hằng ngày", overview.points_health.state, overview.points_health.label, describe(overview.points_health)),
        healthRow("Tin nhắn bot", overview.messages_failed ? "error" : "ok", overview.messages_failed ? `${overview.messages_failed} tin lỗi` : "Không có tin lỗi", `${number(overview.messages_waiting)} tin đang chờ gửi`),
        healthRow("Công tắc máy chủ", overview.switches.points && overview.switches.bots ? "ok" : "unchecked",
          `Cộng điểm ${overview.switches.points ? "bật" : "tắt"} • Bot ${overview.switches.bots ? "bật" : "tắt"}`, "FEATURE_LUMI_POINTS và FEATURE_LUMI_BOTS trong biến môi trường"),
      );
      time.textContent = `Cập nhật lúc ${when(overview.server_time)}`;
    } catch (error) {
      time.textContent = `Không tải được số liệu: ${error.message}`;
    }
  }

  // --- Ledger ---------------------------------------------------------------------------------------------------

  function showEntries(entries, append) {
    const rows = entries.map((entry) => el("tr", {},
      el("td", { textContent: when(entry.at) }),
      el("td", { textContent: entry.label }),
      el("td", {}, el("strong", { textContent: (entry.points > 0 ? "+" : "") + number(entry.points) })),
      el("td", { textContent: number(entry.balance_after) }),
      el("td", { textContent: [entry.order_id, entry.note].filter(Boolean).join(" • ") || "—" }),
      el("td", { textContent: entry.eligible_vnd === null ? "—" : `${number(entry.eligible_vnd)}đ × ${entry.rate}/1.000đ (bản ${entry.rate_version})` }),
      el("td", { textContent: `${entry.source} • ${entry.actor}` })));
    if (!append) $("lumiLedger").replaceChildren();
    $("lumiLedger").append(...rows);
    if (!append && !rows.length) $("lumiLedger").append(el("tr", {}, el("td", { colSpan: 7, textContent: "Chưa có bút toán nào." })));
    $("lumiLedgerWrap").hidden = false;
    oldestEntry = entries.length ? entries[entries.length - 1].id : null;
    $("lumiMore").hidden = !(customer && entries.length === 50);
  }

  async function chooseCustomer(card) {
    customer = card;
    $("adjustName").textContent = `${card.name} (${number(card.balance)} điểm)`;
    $("lumiAdjustForm").hidden = !card.has_pet;
    $("lumiSyncOne").disabled = !card.has_pet;
    const { entries } = await call(`/ledger?user=${encodeURIComponent(card.user_id)}`);
    showEntries(entries, false);
  }

  function customerRow(card) {
    const facts = card.has_pet
      ? `Số dư ${number(card.balance)} điểm (tổng bút toán ${number(card.ledger_sum)}${card.books_agree ? ", khớp" : ", LỆCH"}) • Cấp ${card.level} ${card.title} • đồng bộ ${when(card.synced_at)}`
      : card.verified ? "Đã xác minh, chưa mở LUMI" : "Chưa xác minh Telegram";
    const button = el("button", { type: "button", className: "btn-admin-secondary", textContent: "Xem sổ" });
    button.addEventListener("click", () => busy(button, () => chooseCustomer(card).catch((error) => window.showToast?.(error.message, "error"))));
    return el("div", { className: "lumi-customer" }, el("div", {},
      el("p", {}, el("strong", { textContent: card.name })), el("p", { textContent: `${card.user_id}${card.telegram_id ? ` • Telegram ${card.telegram_id}` : ""}` }), el("p", { textContent: facts })),
    card.has_pet ? button : null);
  }

  async function search() {
    const box = $("lumiFound");
    box.textContent = "Đang tìm…";
    customer = null;
    $("lumiAdjustForm").hidden = true;
    $("lumiSyncOne").disabled = true;
    $("lumiLedgerWrap").hidden = true;
    $("lumiMore").hidden = true;
    try {
      const data = await call(`/customers?q=${encodeURIComponent($("lumiQuery").value.trim())}`);
      const parts = data.customers.map(customerRow);
      if (data.order) {
        const order = data.order;
        parts.unshift(el("div", { className: "lumi-result" },
          el("p", {}, el("strong", { textContent: `Đơn ${order.order_id} • ${order.status}` })),
          el("p", { textContent: `${order.reason}. Giá trị tính điểm ${number(order.eligible_vnd)}đ × ${order.rate}/1.000đ.` }),
          el("p", { textContent: `Theo đơn: ${number(order.expected)} điểm • Trong sổ: ${number(order.recorded)} điểm` }),
          el("p", { textContent: order.why })));
        showEntries(data.order_entries, false);
      }
      box.replaceChildren(...(parts.length ? parts : [el("p", { textContent: "Không tìm thấy khách hay đơn nào khớp." })]));
    } catch (error) {
      box.textContent = error.message;
    }
  }

  $("lumiSearch").addEventListener("submit", (event) => { event.preventDefault(); busy(event.submitter, search); });
  $("lumiMore").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const { entries } = await call(`/ledger?user=${encodeURIComponent(customer.user_id)}&before=${oldestEntry}`);
    showEntries(entries, true);
  }));

  let adjustOperation = null;
  $("lumiAdjustForm").addEventListener("input", () => { adjustOperation = null; });
  $("lumiAdjustForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    busy(event.submitter, async () => {
      const amount = Number(form.elements.points.value);
      if (!window.confirm(`${amount > 0 ? "Cộng" : "Trừ"} ${number(Math.abs(amount))} điểm cho ${customer.name}?`)) return;
      adjustOperation = adjustOperation || operationKey(); // Kept until it is answered, so a resend is not a second entry.
      try {
        const data = await call("/points/adjust", { user: customer.user_id, points: amount, reason: form.elements.reason.value, op: adjustOperation });
        adjustOperation = null;
        form.reset();
        say(form, `${data.msg} Số dư mới: ${number(data.balance)} điểm.`, "success");
        const fresh = await call(`/customers?q=${encodeURIComponent(customer.user_id)}`);
        $("lumiFound").replaceChildren(...fresh.customers.map(customerRow));
        await chooseCustomer(fresh.customers[0]);
      } catch (error) { say(form, error.message, "error"); }
    });
  });

  // --- History sync -----------------------------------------------------------------------------------------------

  async function preview(scope) {
    const box = $("lumiSyncResult");
    const total = { accounts: 0, eligible: 0, recorded: 0, excluded: 0, points_to_add: 0 };
    let cursor = "", slice;
    syncPreview = null;
    $("lumiSyncRun").hidden = true;
    box.hidden = false;
    box.dataset.kind = "";
    do {
      box.textContent = `Đang đếm… ${number(total.accounts)} khách`;
      slice = (await call("/sync/preview", { scope, cursor })).preview;
      for (const key of Object.keys(total)) total[key] += slice[key];
      cursor = slice.cursor;
    } while (!slice.finished);
    syncPreview = { scope, confirm: slice.confirm };
    box.replaceChildren(
      el("p", {}, el("strong", { textContent: scope === "all" ? `Phạm vi: ${number(total.accounts)} khách đã mở LUMI` : `Phạm vi: ${customer.name}` })),
      el("p", { textContent: `Sẽ cộng ${number(total.eligible)} đơn, ${number(total.points_to_add)} điểm.` }),
      el("p", { textContent: `Đã ghi sổ: ${number(total.recorded)} đơn • Không đủ điều kiện: ${number(total.excluded)} đơn` }),
      scope === "all" ? el("p", { textContent: `Thiếu liên kết: ${number(slice.unlinked)} đơn đã thanh toán chưa thuộc tài khoản xác minh nào.` }) : null,
      el("p", { textContent: "Đơn đã ghi vẫn được soát lại phần hoàn tiền khi chạy." }),
    );
    $("lumiSyncRun").hidden = false;
  }

  root.querySelectorAll("[data-sync]").forEach((button) => button.addEventListener("click", () => busy(button, async () => {
    try { await preview(button.dataset.sync === "all" ? "all" : customer.user_id); } catch (error) {
      $("lumiSyncResult").dataset.kind = "error";
      $("lumiSyncResult").textContent = error.message;
    }
  })));

  $("lumiSyncRun").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const box = $("lumiSyncResult");
    const target = syncPreview.scope === "all" ? "mọi khách đã mở LUMI" : customer.name;
    if (!window.confirm(`Ghi sổ điểm cho ${target}?`)) return;
    let cursor = "", accounts = 0, added = 0, slice;
    try {
      do {
        slice = (await call("/sync/run", { ...syncPreview, cursor })).result;
        accounts += slice.accounts;
        added += slice.points;
        cursor = slice.cursor;
        box.textContent = `Đã xong ${number(accounts)} khách, thay đổi ${number(added)} điểm…`;
      } while (!slice.finished);
      box.dataset.kind = "success";
      box.textContent = `Hoàn tất ${number(accounts)} khách, thay đổi ${number(added)} điểm.`;
      $("lumiSyncRun").hidden = true;
      loadOverview();
    } catch (error) {
      box.dataset.kind = "error";
      box.textContent = `Dừng sau ${number(accounts)} khách: ${error.message} Phần đã ghi vẫn đúng, bấm lại để chạy tiếp.`;
    }
  }));

  // --- Shortages and messages ------------------------------------------------------------------------------------------

  async function loadCases() {
    const box = $("lumiCases");
    try {
      const { cases } = await call("/cases");
      box.replaceChildren(...(cases.length ? cases.map((item) => {
        const decide = (decision, label) => {
          const button = el("button", { type: "button", className: "btn-admin-secondary", textContent: label });
          button.addEventListener("click", () => busy(button, async () => {
            if (!window.confirm(`${label} ${number(item.missing)} điểm của đơn ${item.order_id}?`)) return;
            try { window.showToast?.((await call(`/cases/${item.id}`, { decision })).msg, "success"); } catch (error) { window.showToast?.(error.message, "error"); }
            await loadCases();
          }));
          return button;
        };
        return el("div", { className: "lumi-customer" },
          el("div", {}, el("p", {}, el("strong", { textContent: `Đơn ${item.order_id} thiếu ${number(item.missing)} điểm` })), el("p", { textContent: `${item.note} • ${when(item.at)}` })),
          el("div", { className: "lumi-actions" }, decide("waive", "Bỏ qua"), decide("collect", "Thu hồi")));
      }) : [el("p", { className: "card-subtitle", textContent: "Không có ca nào." })]));
    } catch (error) { box.textContent = error.message; }
  }

  $("lumiRetryMessages").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    try { window.showToast?.((await call("/messages/retry", {})).msg, "success"); } catch (error) { window.showToast?.(error.message, "error"); }
    loadOverview();
  }));

  // The rewards tab saves settings too; keep the version so the next save here is not a false conflict.
  window.addEventListener("lumi:config", (event) => { config = event.detail; });

  async function loadConfig() {
    try {
      config = (await call("/config")).config;
      Object.keys(FORMS).forEach(fill);
      banner("");
      return true;
    } catch (error) {
      banner(`Không tải được cài đặt: ${error.message}`);
      return false;
    }
  }

  async function reload() {
    for (const id of Object.keys(FORMS)) $(id).inert = true;
    if (await loadConfig()) for (const id of Object.keys(FORMS)) $(id).inert = false;
    await Promise.all([loadOverview(), loadCases()]);
  }

  $("lumiReload").addEventListener("click", (event) => busy(event.currentTarget, reload));
  $("lumiRefresh").addEventListener("click", (event) => busy(event.currentTarget, loadOverview));
  reload();
})();
