/* The pet and reward tabs of /admin/lumi. Every value shown comes from the server; text is set with textContent. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("lumiAdmin");
  if (!root || !$("lpRows")) return;

  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
    return node;
  };
  const number = (value) => Number(value || 0).toLocaleString("vi-VN");
  const clock = new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" });
  const when = (epoch) => (epoch ? clock.format(new Date(epoch * 1000)) : "—");
  const operationKey = () => crypto.randomUUID();
  const toast = (text, kind) => window.showToast?.(text, kind);

  const FLAG = { hungry: ["Đang đói", "badge-yellow"], dirty: ["Đang bẩn", "badge-red"], healthy: ["Khỏe", "badge-green"] };
  const KIND = { food: "Món ăn", care: "Tắm gội", tool: "Dụng cụ", aura: "Hào quang", accessory: "Phụ kiện", skin: "Skin và hóa hình", material: "Nguyên liệu", weapon: "Vũ khí", mount: "Thú cưỡi", gem: "Ngọc", egg: "Trứng Sao", ticket: "Vé" };
  const ELEMENT = { light: "Quang", fire: "Hỏa", thunder: "Lôi", ice: "Băng", dark: "Ám" };
  const REFERRAL = { pending: "Chờ mở LUMI", joined: "Đã tham gia", rewarded: "Đã trả thưởng", rejected: "Bị từ chối" };
  const ACTIONS = { feed: "cho ăn", bathe: "tắm", groom: "chải lông", pet: "xoa đầu", poke: "chạm", sleep: "cho ngủ", wake: "đánh thức", buy: "mua đồ",
    equip: "thay đồ", rename: "đổi tên", play_start: "bắt đầu chơi", play_finish: "chơi xong", claim: "nhận nhiệm vụ", evolve: "tiến hóa",
    room: "nâng phòng", upgrade: "nâng kỹ năng", craft: "ghép skin", train_start: "bắt đầu tập", train_finish: "tập xong",
    exp_start: "cử đi thám hiểm", exp_claim: "nhận quà thám hiểm", redeem: "nhập mã mời", admin_edit: "quản trị sửa chỉ số",
    admin_grant: "quản trị tặng quà", admin_revoke: "quản trị thu hồi" };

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

  const badge = (text, style = "") => el("span", { className: `admin-badge ${style}`, textContent: text });
  const cell = (...content) => el("td", {}, ...content);
  const empty = (columns, text) => el("tr", {}, el("td", { colSpan: columns, textContent: text }));
  const stat = (name, value, note) => el("div", {}, el("dt", { textContent: name }), el("dd", { textContent: value }), note ? el("small", { textContent: note }) : null);

  // --- Choices and the gift builder ----------------------------------------------------------------------------
  let choices = null;

  function gifts(form) {
    const chosen = new Map();
    const select = el("select", { className: "admin-input" });
    const quantity = el("input", { className: "admin-input", type: "number", min: 1, max: 100000, step: 1, defaultValue: "1" });
    const list = el("ul", { "ariaLabel": "Quà đã chọn" });
    const add = el("button", { type: "button", className: "btn-admin-secondary", textContent: "Thêm vào quà" });
    const groups = new Map();
    for (const item of choices.items) {
      if (!groups.has(item.kind)) {
        groups.set(item.kind, el("optgroup", { label: KIND[item.kind] || item.kind }));
        select.append(groups.get(item.kind));
      }
      const no = /^lumi_(\d{3})$/.exec(item.code);
      groups.get(item.kind).append(el("option", { value: item.code, textContent: no ? `#${no[1]} ${item.name}` : item.name }));
    }
    const draw = () => {
      list.replaceChildren(...[...chosen].map(([code, count]) => {
        const item = choices.items.find((entry) => entry.code === code);
        const remove = el("button", { type: "button", textContent: "✕", ariaLabel: `Bỏ ${item.name}` });
        remove.addEventListener("click", () => { chosen.delete(code); draw(); });
        return el("li", {}, `${item.name} × ${count}`, remove);
      }));
      form.dispatchEvent(new Event("input", { bubbles: true }));
    };
    add.addEventListener("click", () => {
      const item = choices.items.find((entry) => entry.code === select.value);
      const count = item.permanent ? 1 : Math.max(1, Math.min(item.kind === "material" ? 100000 : 999, Math.round(Number(quantity.value) || 1)));
      chosen.set(item.code, item.permanent ? 1 : (chosen.get(item.code) || 0) + count);
      draw();
    });
    const id = `${form.id}Gift`;
    select.id = `${id}Item`;
    quantity.id = `${id}Qty`;
    form.querySelector("[data-gift]").replaceChildren(el("div", { className: "lumi-gift" },
      el("div", { className: "form-group" }, el("label", { htmlFor: select.id, textContent: "Món quà" }), select),
      el("div", { className: "form-group lumi-qty" }, el("label", { htmlFor: quantity.id, textContent: "Số lượng" }), quantity),
      add, list));
    return {
      items: () => [...chosen].map(([code, count]) => ({ code, quantity: count })),
      clear: () => { chosen.clear(); draw(); },
    };
  }

  let grantGift = null, bulkGift = null;
  window.lumiGiftBuilder = async (form) => { await loadChoices(); return gifts(form); };  // The adventure tab uses the same picker.

  async function loadChoices() {
    if (choices) return;
    choices = (await call("/pets/choices")).choices;
    $("lpRarity").append(...choices.rarities.map((entry) => el("option", { value: entry.code, textContent: entry.name })));
    $("lpStage").append(...choices.stages.map((entry) => el("option", { value: entry.code, textContent: entry.name })));
    grantGift = gifts($("lpGrant"));
    bulkGift = gifts($("lpBulk"));
  }

  // --- Numbers ---------------------------------------------------------------------------------------------------
  function bars(title, rows, note) {
    const top = Math.max(1, ...rows.map((row) => row.value));
    const total = rows.reduce((sum, row) => sum + row.value, 0);
    return el("div", {}, el("h3", { textContent: title }),
      rows.some((row) => row.value) ? el("ul", { className: "lumi-bars" }, ...rows.map((row) => {
        const fill = el("i");
        fill.style.width = `${(row.value / top) * 100}%`;
        return el("li", { title: `${row.label}: ${number(row.value)} (${total ? Math.round((row.value / total) * 100) : 0}%)` },
          el("span", { className: "lumi-bar-label", textContent: row.label }), el("span", { className: "lumi-bar-track", ariaHidden: "true" }, fill),
          el("b", { textContent: number(row.value) }));
      })) : el("p", { className: "card-subtitle", textContent: "Chưa có dữ liệu." }),
      note ? el("p", { className: "card-subtitle", textContent: note }) : null);
  }

  async function loadAnalytics() {
    try {
      const { analytics: data } = await call("/pets/analytics");
      const quiz = data.quiz_today, refs = data.referrals;
      $("lpStats").replaceChildren(
        stat("Tổng thú cưng", number(data.pets), `${number(data.active_24h)} hoạt động 24 giờ • ${number(data.active_7d)} trong 7 ngày`),
        stat("Đang đói", number(data.status.hungry)),
        stat("Đang bẩn", number(data.status.dirty)),
        stat("Khỏe", number(data.status.healthy), "Không đói và không bẩn"),
        stat("Quiz hôm nay", number(quiz.answered), `${number(quiz.correct)} câu đúng • ${number(quiz.ai)} câu do AI soạn`),
        stat("Lời mời thành công", number(refs.rewarded), `${number(refs.joined)} đã tham gia • ${number(refs.pending)} đang chờ • ${number(refs.rejected)} bị từ chối`));
      $("lpCharts").replaceChildren(
        bars("Phân bố cấp độ", data.levels), bars("Phân bố hình thái", data.stages), bars("Skin đang được mặc", data.skins_worn),
        bars("Skin được sở hữu nhiều", data.skins_owned),
        bars("Điểm đã phát theo nguồn", data.issued.map((row) => ({ label: row.label, value: row.value })),
          `7 ngày qua: ${data.issued.filter((row) => row.week).map((row) => `${row.label} ${number(row.week)}`).join(" • ") || "chưa phát điểm"}`));
      $("lpTime").textContent = `Cập nhật lúc ${when(Date.now() / 1000)}`;
    } catch (error) {
      $("lpTime").textContent = `Không tải được số liệu: ${error.message}`;
    }
  }

  // --- The list ------------------------------------------------------------------------------------------------
  let filters = { q: "", status: "", rarity: "", stage: "" }, page = 1, pages = 1;

  async function loadList() {
    const note = $("lpListStatus");
    say(note, "Đang tải…");
    try {
      const data = await call(`/pets?${new URLSearchParams({ ...filters, page })}`);
      pages = data.pages;
      page = Math.min(data.page, data.pages);
      $("lpRows").replaceChildren(...(data.pets.length ? data.pets.map((pet) => {
        const edit = el("button", { type: "button", className: "btn-admin-secondary", textContent: "Chỉnh sửa", ariaLabel: `Chỉnh sửa ${pet.pet_name} của ${pet.name}` });
        edit.dataset.pet = pet.user_id;
        edit.addEventListener("click", () => busy(edit, () => openPet(pet.user_id)));
        return el("tr", {}, cell(el("strong", { textContent: pet.pet_name })),
          cell(pet.name, el("small", { textContent: pet.telegram_id ? `ID ${pet.telegram_id}` : "Chưa liên kết Telegram" })), cell(String(pet.level)), cell(edit));
      }) : [empty(4, "Không có pet nào khớp.")]));
      $("lpPage").textContent = `Trang ${page}/${pages} • ${number(data.total)} pet`;
      $("lpPrev").disabled = page <= 1;
      $("lpNext").disabled = page >= pages;
      say(note, "");
    } catch (error) {
      say(note, error.message, "error");
    }
  }

  $("lpFilter").addEventListener("submit", (event) => {
    event.preventDefault();
    filters = Object.fromEntries(new FormData(event.currentTarget));
    page = 1;
    const more = ["status", "rarity", "stage"].filter((name) => filters[name]).length;
    $("lpMoreCount").textContent = more ? `(đang bật ${more})` : "";
    disarmBulk();
    busy(event.submitter, loadList);
  });
  $("lpPrev").addEventListener("click", () => { page = Math.max(1, page - 1); loadList(); });
  $("lpNext").addEventListener("click", () => { page = Math.min(pages, page + 1); loadList(); });
  $("lpRefresh").addEventListener("click", (event) => busy(event.currentTarget, () => Promise.all([loadAnalytics(), loadList()])));

  // --- One pet -------------------------------------------------------------------------------------------------
  let open = null, before = {}, editOp = null, grantOp = null;
  const revokeOps = new Map();

  function field(name, label, value, props = {}) {
    const input = el(props.options ? "select" : "input", { className: "admin-input", name, id: `lpEdit_${name}` });
    if (props.options) input.append(...props.options.map(([code, text]) => el("option", { value: code, textContent: text })));
    else Object.assign(input, props);
    input.value = value;
    before[name] = String(input.value);
    return el("div", { className: "form-group" }, el("label", { htmlFor: input.id, textContent: label }), input);
  }

  function drawPet(data) {
    const card = data.card, state = data.state;
    $("lpName").textContent = `${state.pet_name} của ${card.name}`;
    $("lpWho").textContent = `${card.telegram_id ? `Telegram ${card.telegram_id} • ` : ""}${card.user_id} • tham gia ${when(card.created_at)}`;
    $("lpFacts").replaceChildren(
      stat("Cấp", `${card.level}`, `${number(card.exp)} EXP • ${state.title}`),
      stat("Hình thái", card.stage_name, `Phòng: ${state.room_name} • thân mật ${number(state.bond)}`),
      stat("Điểm", number(card.points), `Đã tiêu ${number(card.spent)}`),
      stat("Độ no / Năng lượng", `${state.stats.fullness} / ${state.stats.energy}`, `Vui ${state.stats.happiness} • Sạch ${state.stats.cleanliness}`),
      stat("Skin", card.skin_name, card.rarity_name),
      stat("Chuỗi ghé thăm", `${state.streak} ngày`, `Dài nhất ${state.best_streak} • ${number(data.trainings)} buổi tập`));

    before = {};
    const percent = { type: "number", min: 0, max: 100, step: 1 };
    $("lpEditFields").replaceChildren(
      field("pet_name", "Tên pet", card.pet_name, { maxLength: 24, placeholder: state.pet_name }),
      field("nickname", "Pet gọi khách là", card.nickname, { maxLength: 24, required: true }),
      field("level", "Cấp (LV)", card.level, { type: "number", min: 1, max: choices.max_level, step: 1, required: true }),
      field("points", "Điểm khả dụng", card.points, { type: "number", min: 0, step: 1, required: true }),
      el("div", { className: "form-group lumi-wide" }, el("label", { htmlFor: "lpEditReason", textContent: "Lý do (ghi vào nhật ký)" }),
        el("input", { className: "admin-input", id: "lpEditReason", name: "reason", minLength: 5, maxLength: 200, required: true, value: "Chỉnh sửa từ danh sách pet" })));
    $("lpEditMore").replaceChildren(
      field("exp", "EXP", card.exp, { type: "number", min: 0, step: 1 }),
      field("fullness", "Độ no", state.stats.fullness, percent),
      field("energy", "Năng lượng", state.stats.energy, percent),
      field("happiness", "Vui vẻ", state.stats.happiness, percent),
      field("cleanliness", "Sạch sẽ", state.stats.cleanliness, percent),
      field("bond", "Thân mật", state.bond, { type: "number", min: 0, step: 1 }),
      field("stage", "Hình thái", state.stage, { options: choices.stages.map((entry) => [entry.code, entry.name]) }),
      field("room", "Phòng", state.room, { options: choices.rooms.map((entry) => [entry.code, entry.name]) }),
      field("mood", "Tâm trạng tạm thời", state.buffs.mood?.name || "", { options: [["", "Theo chỉ số"], ...choices.moods.map((mood) => [mood, mood])] }),
      field("mood_hours", "Giữ tâm trạng (giờ)", 1, { type: "number", min: 1, max: 72, step: 1 }));

    $("lpInventory").replaceChildren(...(data.inventory.length ? data.inventory.map((entry) => {
      const amount = el("input", { className: "admin-input", type: "number", min: 1, max: entry.quantity, step: 1, value: 1, ariaLabel: `Số lượng thu hồi ${entry.name}`, hidden: entry.permanent });
      const take = el("button", { type: "button", className: "btn-admin-secondary", textContent: "Thu hồi" });
      take.dataset.item = entry.code;
      take.addEventListener("click", () => busy(take, () => revoke(entry, Number(amount.value))));
      return el("tr", {}, cell(entry.name), cell(KIND[entry.kind] || entry.kind), cell(number(entry.quantity)), cell(el("div", { className: "lumi-actions" }, amount, take)));
    }) : [empty(4, "Kho đồ trống.")]));

    drawHero(data.adventure);
    const quests = ["daily", "weekly", "achievement"].flatMap((group) => data.quests[group].map((entry) => ({ ...entry, group: data.quests.labels[group] })));
    $("lpQuestProgress").replaceChildren(...quests.map((entry) => el("li", {}, el("strong", { textContent: entry.title }),
      badge(entry.claimed ? "Đã nhận" : entry.claimable ? "Chờ nhận" : `${entry.progress}/${entry.target}`, entry.claimed ? "badge-green" : entry.claimable ? "badge-yellow" : ""),
      el("span", { textContent: entry.group }))));

    $("lpQuizRows").replaceChildren(...(data.quiz.length ? data.quiz.map((row) => el("div", { className: "lumi-quiz" },
      el("p", {}, el("strong", { textContent: `${row.day} • câu ${row.seq}: ` }), row.question),
      el("p", { textContent: row.chosen === null ? "Chưa trả lời." : `Chọn “${row.options[row.chosen]}” — ${row.correct ? `đúng, +${row.points} điểm` : `sai, đáp án “${row.options[row.answer]}”`}` })))
      : [el("p", { className: "card-subtitle", textContent: "Chưa làm quiz." })]));

    const invite = data.referral;
    $("lpInvites").replaceChildren(
      el("p", { textContent: `Mã mời: ${invite.code || "chưa tạo"}${invite.invited_by ? ` • Được mời bởi ${invite.invited_by.referrer}` : ""}` }),
      ...(invite.invited.length ? invite.invited.map((row) => el("p", { textContent: `${row.invitee || `Telegram ${row.invitee_telegram_id}`} — ${REFERRAL[row.status]} • ${when(row.created_at)}` }))
        : [el("p", { className: "card-subtitle", textContent: "Chưa mời ai." })]));

    $("lpLedger").replaceChildren(...(data.ledger.length ? data.ledger.map((entry) => el("tr", {}, cell(when(entry.at)), cell(entry.label),
      cell((entry.points > 0 ? "+" : "") + number(entry.points)), cell(number(entry.balance_after)), cell([entry.order_id, entry.note].filter(Boolean).join(" • ") || "—"))) : [empty(5, "Chưa có bút toán.")]));
    $("lpActivity").textContent = data.activity.length
      ? `7 ngày gần đây: ${data.activity.map((row) => `${ACTIONS[row.action] || row.action} (${when(row.at)})`).join(", ")}.` : "Không có hoạt động nào trong 7 ngày gần đây.";
  }

  function drawHero(hero) {
    if (!hero) {
      $("lpHero").replaceChildren(stat("Phiêu lưu", "Chưa bắt đầu", "Tạo ở lần mở LUMI kế tiếp"));
      $("lpGear").replaceChildren();
      return;
    }
    const gear = (thing) => (thing ? `${thing.name}${thing.level ? ` +${thing.level}` : ""} ${thing.star}★` : "Chưa có");
    $("lpHero").replaceChildren(
      stat("Lực chiến", number(hero.power), `Lúc này ${number(hero.power_now)} • hệ ${ELEMENT[hero.element]}`),
      stat("Ải / Tháp", `${hero.stage_best} / ${hero.tower_best}`, `Rương treo máy ${hero.afk.full ? "đã đầy" : `${hero.afk.minutes} phút`}`),
      stat("Đấu trường", hero.tier, `${number(hero.elo)} Elo • thắng ${number(hero.wins)}, thua ${number(hero.losses)}`),
      stat("Hóa hình", `${hero.forms_count}/${hero.forms_total}`, `Đã mở ${number(hero.eggs_opened)} trứng • chờ Epic ${hero.pity_epic}, Mythic ${hero.pity_mythic}`),
      stat("Bang hội", hero.clan || "Chưa vào bang", hero.soul ? "Đã kết Soul Link" : "Chưa kết Soul Link"),
      stat("Mã LUMI", hero.code, `Nhắc mỗi ngày: ${hero.reminder ? "bật" : "tắt"}`));
    const line = (name, list, text) => el("p", {}, el("strong", { textContent: `${name}: ` }), list.length ? list.map(text).join(", ") : "chưa có");
    $("lpGear").replaceChildren(
      line("Vũ khí", hero.weapons, (thing) => `${gear(thing)}${thing.worn ? " (đang cầm)" : ""}`),
      line("Thú cưỡi", hero.mounts, (thing) => `${thing.name}${thing.worn ? " (đang cưỡi)" : ""}`),
      line("Hóa hình", hero.forms, (form) => `#${String(form.no).padStart(3, "0")} ${form.name} ${form.star}★`),
      line("Voucher đã trúng", hero.vouchers, (row) => `${row.code} ${number(row.amount)}đ (còn ${number(row.left)}đ)`));
  }

  async function openPet(userId, { focus = true } = {}) {
    try {
      await loadChoices();
      const { pet } = await call(`/pets/${encodeURIComponent(userId)}`);
      if (open !== userId) {
        open = userId;
        grantGift.clear();
        $("lpGrant").reset();
        for (const id of ["lpEdit", "lpGrant"]) say($(id), "");
        say($("lpRevokeStatus"), "");
      }
      editOp = grantOp = null;
      drawPet(pet);
      $("lpDetail").hidden = false;
      if (focus) {
        $("lpDetail").scrollIntoView({ block: "start" });
        $("lpName").focus({ preventScroll: true });
      }
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function refreshAfterWrite() {
    await openPet(open, { focus: false });
    loadList();
    loadAnalytics();
  }

  $("lpClose").addEventListener("click", () => { $("lpDetail").hidden = true; open = null; });
  $("lpEdit").addEventListener("input", () => { editOp = null; });
  $("lpEdit").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    busy(event.submitter, async () => {
      const changes = {};
      for (const [name, value] of new FormData(form)) {
        if (name === "reason" || name === "mood_hours" || value === before[name]) continue;
        changes[name] = ["nickname", "pet_name", "mood"].includes(name) ? value : Number(value);
      }
      if ("mood" in changes && changes.mood) changes.mood_hours = Number(form.elements.mood_hours.value);
      if (!Object.keys(changes).length) { say(form, "Chưa có ô nào thay đổi.", "error"); return; }
      editOp = editOp || operationKey();  // Kept until answered, so a resend is not a second change.
      try {
        const data = await call(`/pets/${encodeURIComponent(open)}/edit`, { changes, reason: form.elements.reason.value, op: editOp });
        await refreshAfterWrite();
        say(form, data.msg, "success");
      } catch (error) { say(form, error.message, "error"); }
    });
  });

  $("lpGrant").addEventListener("input", () => { grantOp = null; });
  $("lpGrant").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    busy(event.submitter, async () => {
      grantOp = grantOp || operationKey();
      try {
        const data = await call(`/pets/${encodeURIComponent(open)}/grant`, { items: grantGift.items(), points: Number(form.elements.points.value || 0), reason: form.elements.reason.value, op: grantOp });
        grantGift.clear();
        form.reset();
        await refreshAfterWrite();
        say(form, data.msg, "success");
      } catch (error) { say(form, error.message, "error"); }
    });
  });

  async function revoke(entry, amount) {
    const note = $("lpRevokeStatus"), reason = $("lpRevokeReason").value.trim();
    if (reason.length < 5) { say(note, "Nhập lý do thu hồi trước (ít nhất 5 ký tự).", "error"); $("lpRevokeReason").focus(); return; }
    if (!window.confirm(`Thu hồi ${entry.permanent ? "" : `${amount} × `}${entry.name}?`)) return;
    const key = `${open}:${entry.code}:${amount}:${reason}`;
    if (!revokeOps.has(key)) revokeOps.set(key, operationKey());
    try {
      const data = await call(`/pets/${encodeURIComponent(open)}/revoke`, { code: entry.code, quantity: amount, reason, op: revokeOps.get(key) });
      revokeOps.delete(key);
      await refreshAfterWrite();
      say(note, data.msg, "success");
    } catch (error) { say(note, error.message, "error"); }
  }

  // --- A gift for many -----------------------------------------------------------------------------------------
  let bulk = null;  // what the preview announced

  function disarmBulk() {
    bulk = null;
    $("lpBulkRun").disabled = true;
    $("lpBulkResult").hidden = true;
  }
  $("lpBulk").addEventListener("input", (event) => { if (event.target.name !== "password") disarmBulk(); });

  $("lpBulkPreview").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const form = $("lpBulk"), box = $("lpBulkResult");
    say(form, "");
    disarmBulk();
    const body = { filters: { ...filters }, items: bulkGift.items(), points: Number(form.elements.points.value || 0) };
    try {
      const { preview } = await call("/pets/bulk/preview", body);
      box.hidden = false;
      box.dataset.kind = "";
      box.replaceChildren(
        el("p", {}, el("strong", { textContent: `${number(preview.accounts)} thú cưng khớp bộ lọc hiện tại.` })),
        el("p", { textContent: `Mỗi người: ${[...preview.items.map((item) => `${item.name} × ${item.quantity}`), preview.points ? `${number(preview.points)} điểm` : ""].filter(Boolean).join(", ")}.` }),
        preview.points_total ? el("p", { textContent: `Tổng điểm phát ra: ${number(preview.points_total)}.` }) : null);
      if (preview.accounts) { bulk = { ...body, op: operationKey(), accounts: preview.accounts }; $("lpBulkRun").disabled = false; }
    } catch (error) { say(form, error.message, "error"); }
  }));

  $("lpBulk").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    busy(event.submitter, async () => {
      if (!bulk) return;
      if (!form.elements.password.value) { say(form, "Nhập mật khẩu quản trị để xác nhận.", "error"); form.elements.password.focus(); return; }
      if (!window.confirm(`Tặng quà cho ${number(bulk.accounts)} người?`)) return;
      let cursor = "", done = 0, slice;
      try {
        do {
          slice = (await call("/pets/bulk/run", { ...bulk, reason: form.elements.reason.value, password: form.elements.password.value, cursor })).result;
          done += slice.accounts;
          cursor = slice.cursor;
          say(form, `Đã tặng ${number(done)}/${number(bulk.accounts)} người…`);
        } while (!slice.finished);
        form.elements.password.value = "";
        bulkGift.clear();
        form.reset();
        disarmBulk();
        say(form, `Hoàn tất: ${number(done)} người đã nhận quà.`, "success");
        loadList();
        loadAnalytics();
        if (open) openPet(open, { focus: false });
      } catch (error) {
        say(form, `Dừng sau ${number(done)} người: ${error.message} Bấm lại để chạy tiếp, người đã nhận không nhận thêm.`, "error");
      }
    });
    if (bulk) $("lpBulkRun").disabled = false;
  });

  // --- Quests, referral and quiz settings ------------------------------------------------------------------------
  let rewards = null;

  function fillForm(form, values) {
    for (const input of form.elements) {
      if (!input.name) continue;
      if (input.type === "checkbox") input.checked = Boolean(values[input.name]);
      else input.value = values[input.name];
    }
  }

  function drawQuests() {
    $("lpQuestRows").replaceChildren(...rewards.quests.map((quest) => {
      const on = el("input", { type: "checkbox", checked: quest.enabled, ariaLabel: `Bật ${quest.title}` });
      const target = el("input", { type: "number", className: "admin-input", min: 1, max: 100000, step: 1, value: quest.target, ariaLabel: `Mục tiêu ${quest.title}` });
      const points = el("input", { type: "number", className: "admin-input", min: 0, max: 10000, step: 1, value: quest.points, ariaLabel: `Điểm ${quest.title}` });
      const row = el("tr", {}, cell(on), cell(el("strong", { textContent: quest.title })), cell(quest.group_name), cell(target), cell(points),
        cell([quest.exp ? `+${quest.exp} EXP` : "", quest.shards ? `+${quest.shards} mảnh` : ""].filter(Boolean).join(" • ") || "—"));
      row.dataset.quest = quest.code;
      return row;
    }));
  }

  async function loadRewards() {
    try {
      rewards = await call("/quests");
      drawQuests();
      fillForm($("lpReferralConf"), rewards.referral);
      fillForm($("lpQuizConf"), rewards.quiz);
    } catch (error) { say($("lpQuests"), error.message, "error"); }
  }

  window.addEventListener("lumi:config", (event) => { if (rewards) rewards.version = event.detail.version; });

  async function saveSection(form, section, values) {
    say(form, "Đang lưu…");
    try {
      const data = await call(`/config/${section}`, { values, version: rewards.version });
      window.dispatchEvent(new CustomEvent("lumi:config", { detail: data.config }));
      await loadRewards();
      say(form, "Đã lưu.", "success");
    } catch (error) {
      say(form, error.status === 409 ? "Cài đặt vừa được người khác thay đổi. Đã tải lại bản mới, hãy sửa lại." : error.message, "error");
      if (error.status === 409) await loadRewards();
    }
  }

  $("lpQuests").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    busy(event.submitter, async () => {
      const values = {};
      for (const row of $("lpQuestRows").children) {
        const quest = rewards.quests.find((entry) => entry.code === row.dataset.quest);
        const [on, target, points] = row.querySelectorAll("input");
        const change = {};
        if (on.checked !== quest.enabled) change.enabled = on.checked;
        if (Number(target.value) !== quest.target) change.target = Number(target.value);
        if (Number(points.value) !== quest.points) change.points = Number(points.value);
        if (Object.keys(change).length) values[quest.code] = change;
      }
      if (!Object.keys(values).length) { say(form, "Chưa có nhiệm vụ nào thay đổi.", "error"); return; }
      await saveSection(form, "quests", values);
    });
  });

  const readForm = (form) => Object.fromEntries([...form.elements].filter((input) => input.name)
    .map((input) => [input.name, input.type === "checkbox" ? input.checked : Number(input.value)]));
  for (const [id, section] of [["lpReferralConf", "referral"], ["lpQuizConf", "quiz"]]) {
    $(id).addEventListener("submit", (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      busy(event.submitter, () => saveSection(form, section, readForm(form)));
    });
  }

  // --- Invitations and quiz answers ------------------------------------------------------------------------------
  function paged(prefix, load) {
    const state = { page: 1, pages: 1 };
    $(`${prefix}Prev`).addEventListener("click", () => { state.page = Math.max(1, state.page - 1); load(); });
    $(`${prefix}Next`).addEventListener("click", () => { state.page = Math.min(state.pages, state.page + 1); load(); });
    state.show = (data) => {
      state.pages = data.pages;
      state.page = Math.min(data.page, data.pages);
      $(`${prefix}Page`).textContent = `Trang ${state.page}/${state.pages} • ${number(data.total)} dòng`;
      $(`${prefix}Prev`).disabled = state.page <= 1;
      $(`${prefix}Next`).disabled = state.page >= state.pages;
    };
    return state;
  }

  async function loadReferrals() {
    try {
      const data = await call(`/referrals?${new URLSearchParams({ status: $("lpRefStatus").value, page: invitations.page })}`);
      invitations.show(data);
      $("lpRefRows").replaceChildren(...(data.rows.length ? data.rows.map((row) => {
        const reject = ["pending", "joined"].includes(row.status) ? el("button", { type: "button", className: "btn-admin-secondary", textContent: "Hủy lời mời" }) : null;
        reject?.addEventListener("click", () => busy(reject, async () => {
          const reason = $("lpRefReason").value.trim();
          if (reason.length < 5) { say($("lpRefNote"), "Nhập lý do hủy trước (ít nhất 5 ký tự).", "error"); $("lpRefReason").focus(); return; }
          if (!window.confirm("Hủy lời mời này?")) return;
          try {
            say($("lpRefNote"), (await call(`/referrals/${row.id}/reject`, { reason })).msg, "success");
            await loadReferrals();
          } catch (error) { say($("lpRefNote"), error.message, "error"); }
        }));
        return el("tr", {}, cell(when(row.created_at)), cell(row.referrer), cell(row.invitee || `Telegram ${row.invitee_telegram_id}`),
          cell(REFERRAL[row.status], row.reason ? el("small", { textContent: ` (${row.reason})` }) : null),
          cell(`${number(row.referrer_points)} / ${number(row.invitee_points)}`), cell(reject));
      }) : [empty(6, "Chưa có lời mời nào.")]));
    } catch (error) { say($("lpRefNote"), error.message, "error"); }
  }

  async function loadLogs() {
    try {
      const data = await call(`/quiz-logs?${new URLSearchParams({ user: $("lpLogUser").value.trim(), page: logs.page })}`);
      logs.show(data);
      $("lpLogRows").replaceChildren(...(data.rows.length ? data.rows.map((row) => el("tr", {}, cell(when(row.at)),
        cell(row.name, el("br"), el("small", { textContent: row.user_id })), cell(`${row.seq}`), cell(row.question),
        cell(row.chosen === null ? "—" : row.options[row.chosen]),
        cell(row.chosen === null ? badge("Chưa trả lời") : badge(row.correct ? `Đúng +${row.points}` : "Sai", row.correct ? "badge-green" : "badge-red")),
        cell(row.source === "ai" ? "AI" : "Ngân hàng"))) : [empty(7, "Chưa có câu trả lời nào.")]));
    } catch (error) { $("lpLogRows").replaceChildren(empty(7, error.message)); }
  }

  const invitations = paged("lpRef", loadReferrals);
  const logs = paged("lpLog", loadLogs);
  $("lpRefStatus").addEventListener("change", () => { invitations.page = 1; loadReferrals(); });
  $("lpLogSearch").addEventListener("submit", (event) => { event.preventDefault(); logs.page = 1; busy(event.submitter, loadLogs); });

  // --- Load a tab when it is first shown ------------------------------------------------------------------------
  const loaded = new Set();
  function show(tab) {
    if (loaded.has(tab)) return;
    if (tab === "pets") {
      loaded.add(tab);
      loadChoices().catch((error) => say($("lpListStatus"), error.message, "error"));
      loadAnalytics();
      loadList();
    } else if (tab === "rewards") {
      loaded.add(tab);
      loadRewards();
      loadReferrals();
      loadLogs();
    }
  }
  window.addEventListener("admin:tab-change", (event) => show(event.detail.tab));
  show(root.querySelector("[data-adm-tabs]").dataset.activeTab);
})();
