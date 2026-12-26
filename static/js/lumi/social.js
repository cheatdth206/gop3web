/* Players together: clans and their weekly boss, visits, blessings, friendly duels and the soul link of two. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number, duration } = LUMI;
  const EMBLEMS = { star: "Ngôi sao", dragon: "Rồng", phoenix: "Phượng hoàng", crown: "Vương miện", bolt: "Tia chớp", moon: "Mặt trăng", shield: "Khiên", sword: "Song kiếm" };
  const EMBLEM_ICONS = { star: "star", dragon: "dragon", phoenix: "phoenix", crown: "crown", bolt: "bolt", moon: "moon", shield: "shield", sword: "swords" };

  function createSocial(app, kit) {
    const { audio, haptic, battle } = app, { panel, send, note, meter, tabs, button, twice, loot, player, power, element, tier, skinPicture, won, good, copy } = kit, R = LUMI.REGISTRY;
    const flag = (clan, size = "") => h("span", { class: `flag ${size}`, style: `--flag:#${clan.color}`, role: "img", "aria-label": `Cờ ${EMBLEMS[clan.emblem]}` }, icon(EMBLEM_ICONS[clan.emblem], "solid"));
    const field = (id, label, extra) => { const input = h("input", { class: "field", id, autocomplete: "off", "data-key": id, ...extra }); return h("div", { class: "rename" }, h("label", { for: id }, label), input); };
    const value = (id) => { const node = document.getElementById(id); return node ? node.value.trim() : ""; };

    // --- Clans ------------------------------------------------------------------------------------------------------------
    let clanTab = "home", draft = { emblem: "star", color: "4F46E5" };

    /** Choose the sign and the colour of a flag. */
    function flagMaker(rules, sheet) {
      return [flag(draft, "flag-big"),
        h("div", { class: "swatches", role: "group", "aria-label": "Biểu tượng" }, rules.emblems.map((code) => h("button", { type: "button", class: "swatch", "aria-pressed": String(draft.emblem === code), "aria-label": EMBLEMS[code], "data-key": `emblem-${code}`, onclick: () => { keep(); draft.emblem = code; haptic.select(); sheet.refresh(); } }, icon(EMBLEM_ICONS[code], "solid")))),
        h("div", { class: "swatches", role: "group", "aria-label": "Màu cờ" }, rules.colors.map((code, i) => h("button", { type: "button", class: "swatch", style: `background:#${code}`, "aria-pressed": String(draft.color === code), "aria-label": `Màu cờ ${i + 1}`, "data-key": `color-${code}`, onclick: () => { keep(); draft.color = code; haptic.select(); sheet.refresh(); } })))];
    }
    /** Typed words survive the redraw. */
    function keep() { draft.name = value("clan-name") || draft.name || ""; draft.notice = document.getElementById("clan-notice") ? value("clan-notice") : draft.notice; }

    function clan() {
      let found = null;
      panel("clan", "Bang hội", "/api/lumi/clan", ({ board }, sheet, reload) => {
        const act = async (path, body, words) => { const answer = await send(path, body, reload); if (answer) { haptic.success(); audio.play("coin"); if (words) good(typeof words === "function" ? words(answer) : words); } return answer; };
        if (!board.clan) return noClan(board, sheet, act, () => found, (list) => { found = list; });
        const { clan: mine, rules, boss } = board, leader = board.role === "leader";
        const head = h("div", { class: "clan-head", style: `--flag:#${mine.color}` }, flag(mine, "flag-big"), h("div", {}, h("strong", {}, mine.name), h("small", {}, `Cấp ${mine.level} · ${mine.members}/${mine.capacity} thành viên · +${mine.bonus}% lực chiến cả bang`),
          meter(mine.exp_to ? mine.exp - mine.exp_from : 1, mine.exp_to ? mine.exp_to - mine.exp_from : 1, "Kinh nghiệm bang")));
        const menu = tabs([["home", "Bang"], ["boss", "Boss bang"], ["members", "Thành viên"]], clanTab, (code) => { clanTab = code; sheet.refresh(); });
        if (clanTab === "boss") return [head, menu,
          h("div", { class: "foe foe-boss", style: `--element:#${R.elements[boss.element].color}` }, skinPicture(boss.skin, boss.name), h("div", {}, h("small", {}, boss.killed ? "Đã bị cả bang hạ gục" : `Còn ${duration(app.until(boss.ends_at), true)}`), h("strong", {}, boss.name), element(boss.element), h("span", { class: "boss-hp" }, meter(boss.hp, boss.max, "Máu Boss bang"), h("small", {}, `${number(boss.hp)} / ${number(boss.max)}`)))),
          ...board.rewards.map((one) => h("section", { class: "afk", "data-full": "true" }, h("img", { src: app.images("item-chest_full"), alt: "", width: 58, height: 58 }), h("div", {}, h("strong", {}, "Thưởng Boss bang"), h("small", {}, `${number(one.damage)} sát thương của bạn`)),
            button("Nhận", async () => { const answer = await send("/api/lumi/boss/claim", { key: one.key }, reload); if (answer) won("Thưởng Boss bang", answer.given); }, `claim-${one.key}`, true))),
          button([icon("swords"), boss.killed ? "Boss đã bị hạ" : boss.left ? "Tấn công Boss" : "Hôm nay bạn đã đánh rồi"], () => battle.begin("clan", "", clan), "fight", true, boss.killed || !boss.left),
          h("p", { class: "group" }, "Hạ được Boss, cả bang cùng nhận"), loot(boss.loot),
          boss.top.length ? h("ol", { class: "ranks" }, boss.top.map((card, i) => player(card, { rank: i + 1, end: h("span", { class: "points" }, number(card.damage)) }))) : h("p", { class: "lead" }, icon("swords"), "Chưa ai ra đòn tuần này.")];
        if (clanTab === "members") return [head, menu, h("ul", { class: "ranks" }, board.members.map((one) => player(one, { text: `${one.role === "leader" ? "Bang chủ · " : ""}${number(one.contribution)} cống hiến${one.active ? " · đã điểm danh" : ""}`, end: one.me ? null
          : h("div", { class: "mini" }, h("button", { type: "button", class: "icon-button", "aria-label": `Thăm ${one.name}`, "data-key": `visit-${one.code}`, onclick: () => visit(one.code, clan) }, icon("heart")),
            leader ? h("button", { type: "button", class: "icon-button", "aria-label": `Quản lý ${one.name}`, "data-key": `manage-${one.code}`, onclick: () => memberPage(sheet, one, act) }, icon("crown")) : null) }))),
          twice([icon("close"), "Rời bang"], () => act("/api/lumi/clan/leave", {}, "Bạn đã rời bang."), "leave")];
        const most = Math.min(rules.donate_daily - board.donated, Math.floor((app.state.inventory.star_coin || 0) / rules.donate_step) * rules.donate_step);
        return [head, menu, mine.notice ? h("p", { class: "notice" }, icon("chat"), mine.notice) : null,
          h("section", { class: "afk", "data-full": String(!board.checked_in) }, icon("sun"), h("div", {}, h("strong", {}, "Điểm danh bang"), h("small", {}, `Nhận ${rules.checkin_coins} Xu Sao và góp kinh nghiệm cho bang`)), button(board.checked_in ? "Đã xong" : "Điểm danh", () => act("/api/lumi/clan/checkin", {}, "Điểm danh thành công!"), "checkin", true, board.checked_in)),
          h("section", { class: "afk" }, h("img", { src: app.images("item-star_coin"), alt: "", width: 46, height: 46 }), h("div", {}, h("strong", {}, "Góp quỹ bang"), h("small", {}, `Hôm nay đã góp ${number(board.donated)}/${number(rules.donate_daily)} xu`)),
            h("div", { class: "mini" }, [500, 2000].map((coins) => button(number(coins), () => act("/api/lumi/clan/donate", { coins }, (answer) => `Cảm ơn bạn! Bang nhận ${answer.contribution} kinh nghiệm.`), `donate-${coins}`, false, most < coins)))),
          h("p", { class: "lead" }, icon("up"), `Bạn đã cống hiến ${number(board.contribution)}.`),
          leader ? button([icon("brush"), "Sửa cờ và thông báo"], () => { draft = { emblem: mine.emblem, color: mine.color, notice: mine.notice }; editPage(sheet, rules, act); }, "edit") : null].filter(Boolean);
      });
    }

    function noClan(board, sheet, act, found, setFound) {
      const { rules } = board, list = found() || board.list;
      const search = async () => { try { setFound((await app.api.get(`/api/lumi/clan/list?q=${encodeURIComponent(value("clan-search"))}`)).list); sheet.refresh(); } catch (error) { if (!app.locked(error)) app.toast(error.message, { kind: "error" }); } };
      return [
        h("p", { class: "lead" }, icon("shield"), "Vào bang để cùng săn Boss mỗi tuần và nhận buff lực chiến."),
        h("form", { class: "rename", onsubmit: (event) => { event.preventDefault(); search(); } }, h("label", { for: "clan-search" }, "Tìm bang"), h("div", {}, h("input", { class: "field", id: "clan-search", "data-key": "clan-search", maxlength: 24, placeholder: "Tên bang", autocomplete: "off", enterkeyhint: "search" }), h("button", { type: "submit", class: "button" }, "Tìm"))),
        list.length ? h("ul", { class: "ranks" }, list.map((one) => h("li", {}, flag(one), h("div", {}, h("strong", {}, one.name), h("small", {}, `Cấp ${one.level} · ${one.members}/${one.capacity} thành viên`)), button("Gia nhập", () => act("/api/lumi/clan/join", { clan: one.id }, (answer) => `Chào mừng bạn đến với ${answer.name}!`), `join-${one.id}`, true, one.members >= one.capacity)))) : h("p", { class: "lead" }, icon("info"), "Không thấy bang nào. Bạn lập bang mới nhé!"),
        button([icon("plus"), "Lập bang mới"], () => { draft = { emblem: "star", color: rules.colors[0], name: "" }; createPage(sheet, rules, act); }, "create"),
      ];
    }

    function createPage(sheet, rules, act) {
      sheet.page("Lập bang", () => [
        ...flagMaker(rules, sheet), field("clan-name", "Tên bang", { maxlength: 24, placeholder: "3 đến 24 ký tự", value: draft.name || "" }),
        kit.cost([["star_coin", rules.create_cost, app.state.inventory.star_coin || 0]]), app.state.level < rules.create_level ? note("info", `Cần cấp ${rules.create_level} để lập bang.`) : null,
        button([icon("shield"), "Lập bang"], async () => { keep(); if (await act("/api/lumi/clan/create", { name: draft.name, emblem: draft.emblem, color: draft.color }, "Bang hội đã ra đời!")) sheet.leavePage(); }, "create-now", true, app.state.level < rules.create_level || (app.state.inventory.star_coin || 0) < rules.create_cost),
      ].filter(Boolean));
    }
    function editPage(sheet, rules, act) {
      sheet.page("Sửa bang", () => [...flagMaker(rules, sheet), field("clan-notice", "Thông báo cho cả bang", { maxlength: 160, value: draft.notice || "" }),
        button([icon("check"), "Lưu"], async () => { keep(); if (await act("/api/lumi/clan/manage", { action: "edit", notice: draft.notice || "", emblem: draft.emblem, color: draft.color }, "Đã lưu.")) sheet.leavePage(); }, "save", true)]);
    }
    function memberPage(sheet, one, act) {
      const run = (what, words) => async () => { if (await act("/api/lumi/clan/manage", { action: what, code: one.code }, words)) sheet.leavePage(); };
      sheet.page(one.name, () => [h("ul", { class: "ranks" }, player(one)), twice([icon("crown"), "Trao chức bang chủ"], run("transfer", `${one.name} là bang chủ mới.`), "transfer"), twice([icon("close"), "Mời ra khỏi bang"], run("kick", `Đã mời ${one.name} rời bang.`), "kick")]);
    }

    // --- Friends and the soul link -----------------------------------------------------------------------------------------------------
    function friends() {
      panel("friends", "Bạn bè & Song Tinh", "/api/lumi/friends", (data, sheet, reload) => {
        const { soul } = data, act = async (path, body, words) => { const answer = await send(path, body, reload); if (answer) { haptic.success(); audio.play("sparkle"); good(words); } return answer; };
        const go = () => { const code = value("friend-code").toUpperCase(); if (/^[A-Z0-9]{6,12}$/.test(code)) visit(code, friends); else { haptic.error(); app.toast("Mã bạn bè gồm 8 chữ và số.", { kind: "error" }); } };
        return [
          h("div", { class: "invite" }, h("span", {}, "Mã của bạn"), h("strong", { "data-private": "" }, data.code)),
          h("div", { class: "invite-buttons" }, button([icon("send"), "Mời bạn chơi"], () => app.telegram.share(data.link, "Ghé thăm LUMI của mình nhé! Xoa đầu một cái là cả hai cùng nhận Xu Sao."), "share", true), button([icon("copy"), "Sao chép"], async () => { if (await copy(data.link)) good("Đã sao chép link thăm nhà."); }, "copy")),
          h("form", { class: "rename", onsubmit: (event) => { event.preventDefault(); go(); } }, h("label", { for: "friend-code" }, "Thăm nhà bằng mã"), h("div", {}, h("input", { class: "field", id: "friend-code", "data-key": "friend-code", maxlength: 12, placeholder: "Mã 8 ký tự", autocomplete: "off", autocapitalize: "characters", enterkeyhint: "go" }), h("button", { type: "submit", class: "button" }, "Ghé thăm"))),
          h("p", { class: "group" }, "Song Tinh Duo"),
          soul.partner ? [h("ul", { class: "ranks" }, player(soul.partner, { text: `Song Tinh · cả hai +${soul.power}% lực chiến`, end: button("Thăm", () => visit(soul.partner.code, friends), "partner") })),
            h("ul", { class: "quests" }, soul.quests.map((quest) => h("li", { class: "quest", "data-done": String(quest.claimed), "data-ready": String(quest.claimable) }, h("div", { class: "quest-main" }, h("strong", {}, quest.title), meter(quest.progress, quest.target, quest.title), h("small", {}, quest.open ? `${Math.min(quest.progress, quest.target)}/${quest.target}` : "Hoàn thành nhiệm vụ trước để mở"), loot(quest.loot)),
              quest.claimed ? h("span", { class: "quest-state" }, icon("check"), "Đã nhận") : quest.claimable ? button("Nhận", async () => { const answer = await send("/api/lumi/soul/quest", { quest: quest.code }, reload); if (answer) won("Nhiệm vụ Song Tinh", answer.given); }, `duo-${quest.code}`, true) : null))),
            twice([icon("heart"), "Kết thúc Song Tinh"], () => act("/api/lumi/soul/part", {}, "Hai bạn đã tách đôi."), "part")]
            : h("p", { class: "lead" }, icon("heart"), `Thăm nhà bạn bè rồi mời kết đôi: cả hai +${soul.power}% lực chiến, có hào quang Song Tinh và nhiệm vụ đôi mỗi tuần.`),
          soul.asks.filter((ask) => ask.from).map((ask) => h("ul", { class: "ranks" }, player(ask.from, { text: "Muốn kết Song Tinh với bạn", end: h("div", { class: "mini" }, button("Đồng ý", () => act("/api/lumi/soul/answer", { id: ask.id, accept: true }, "Hai bạn đã là Song Tinh!"), `yes-${ask.id}`, true), button("Từ chối", () => act("/api/lumi/soul/answer", { id: ask.id, accept: false }, "Đã từ chối lời mời."), `no-${ask.id}`)) }))),
          soul.sent.filter((ask) => ask.to).map((ask) => h("ul", { class: "ranks" }, player(ask.to, { text: "Đang chờ trả lời lời mời", end: button("Thu hồi", () => act("/api/lumi/soul/answer", { id: ask.id, accept: false }, "Đã thu hồi lời mời."), `back-${ask.id}`) }))),
          h("p", { class: "group" }, "Khách vừa ghé thăm"),
          data.visitors.length ? h("ul", { class: "ranks" }, data.visitors.map((one) => player(one, { end: button("Thăm lại", () => visit(one.code, friends), `visitor-${one.code}-${one.at}`) }))) : h("p", { class: "lead" }, icon("users"), "Chưa có ai ghé. Gửi link cho bạn bè nhé!"),
        ].flat(2).filter(Boolean);
      });
    }

    /** A friend's home: their LUMI stands on the stage while the drawer is open. */
    function visit(code, from) {
      let shown = "";
      panel("home", "Thăm nhà", `/api/lumi/friends/${encodeURIComponent(code)}`, ({ home }, sheet, reload) => {
        if (shown !== home.code) { shown = home.code; app.setPreview({ skin: home.skin, aura: home.aura, accessory: home.accessory, stage: home.stage, weapon: home.weapon, weapon_level: home.weapon_level, mount: home.mount, soul: Boolean(home.soul) }); app.show.react("wink", 1.6); }
        const again = () => visit(code, from);
        return [
          h("div", { class: "hero-card", "data-still": "true" }, skinPicture(home.skin, home.skin_name), h("span", { class: "hero-facts" }, h("span", { class: "hero-line" }, h("strong", {}, home.me ? "Nhà của bạn" : `${home.pet_name} của ${home.name}`)), power(home.power), h("span", { class: "hero-line" }, tier(home.tier), h("small", {}, `Cấp ${home.level} · ${home.stage_name}`)))),
          h("dl", { class: "facts" }, [["Hóa hình", `${home.forms}/100`], ["Ải cao nhất", home.stage_best], ["Tầng tháp", home.tower], ["Thắng · thua", `${home.wins} · ${home.losses}`], ["Lượt chúc phúc", home.blessings], ["Điểm hạng", number(home.elo)]].map(([name, text]) => h("div", {}, h("dt", {}, name), h("dd", {}, String(text))))),
          home.me ? note("info", "Đây là nhà của bạn. Gửi link cho bạn bè để họ xoa đầu LUMI nhé.") : [
            button([icon("heart"), home.blessed ? "Hôm nay đã chúc phúc" : "Xoa đầu chúc phúc"], async () => {
              const answer = await send("/api/lumi/friends/bless", { code: home.code }, reload);
              if (!answer) return;
              app.show.react("love", 2.4);
              audio.play("sparkle");
              haptic.success();
              good(Object.keys(answer.given).length ? `Cả hai cùng vui! Bạn nhận ${answer.given.star_coin} Xu Sao.` : "Bạn của bạn sẽ rất vui đó!");
            }, "bless", true, home.blessed),
            h("div", { class: "two" }, button([icon("swords"), "Giao hữu"], () => battle.begin("duel", home.code, again), "duel"),
              home.linked ? h("p", { class: "lead" }, icon("heart"), "Hai bạn là Song Tinh.") : button([icon("star"), "Kết Song Tinh"], async () => { if (await send("/api/lumi/soul/ask", { code: home.code }, reload)) good("Đã gửi lời mời Song Tinh."); }, "soul", false, !home.can_link)),
            home.bless_left || home.blessed ? null : note("info", "Bạn đã nhận đủ quà chúc phúc hôm nay, nhưng vẫn có thể chúc phúc để bạn bè nhận quà.")],
        ].flat().filter(Boolean);
      }, () => app.setPreview(null), from);
    }

    return { clan, friends, visit };
  }

  Object.assign(LUMI, { createSocial });
})(typeof window === "undefined" ? globalThis : window);
