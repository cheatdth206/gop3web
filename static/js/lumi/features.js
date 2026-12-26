/* The activities: quests, daily quiz, expeditions, training, evolution and upgrades, collection book, ranking and
   invitations. Every number comes from the server; this file only shows it and sends what the customer pressed. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number, duration } = LUMI;

  const PADS = [["star", "Sao vàng"], ["heart", "Tim hồng"], ["bolt", "Sét xanh"], ["moon", "Trăng tím"]];
  const day = new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", timeZone: "Asia/Ho_Chi_Minh" });
  const pause = (ms) => new Promise((resolve) => root.setTimeout(resolve, ms));
  const rarity = (code, name) => h("span", { class: "rarity", "data-rarity": code }, name);

  function createFeatures(app, drawers) {
    const { sheets, audio, haptic } = app;
    const { action, note, picture, points } = drawers;

    const meter = (have, need, label) => h("span", { class: "progress", role: "progressbar", "aria-label": label, "aria-valuemin": 0, "aria-valuemax": need, "aria-valuenow": Math.min(have, need) },
      h("i", { style: `transform:scaleX(${need ? Math.min(1, have / need) : 0})` }));
    const chip = (name, ...content) => h("li", {}, icon(name), ...content);
    const tabs = (list, current, pick) => h("div", { class: "tabs", role: "tablist", style: `grid-template-columns:repeat(${list.length},1fr)` }, list.map(([code, name]) =>
      h("button", { type: "button", role: "tab", class: "tab", "aria-selected": String(code === current), "data-key": `tab-${code}`, onclick: () => { haptic.select(); pick(code); } }, name)));

    /** A drawer that first asks the server, then draws what came back. ``render(data, sheet, reload)``. */
    function panel(id, title, path, render, onClose, up) {
      let data = null, failed = "", sheet = null;
      const load = async () => {
        try {
          data = sheet.data = await app.api.get(path);  // detail pages over the list read sheet.data
          failed = "";
          if (data.state) app.accept(data.state);
        } catch (error) {
          if (app.locked(error)) return;
          failed = error.message;
        }
        sheet.refresh();
      };
      sheet = sheets.show({ id, title, onClose, up, build: () => {
        if (failed) return h("div", { class: "empty" }, icon("wifi"), h("p", {}, failed), action("Thử lại", load));
        if (!data) return h("p", { class: "lead", role: "status" }, "Đang tải…");
        return render(data, sheet, load);
      } });
      load();
      return sheet;
    }

    /** One write through the app's single queue, then the panel loads again. Returns the answer or null. */
    async function send(path, body, reload) {
      const answer = await app.care(path, body);
      if (!answer) return null;
      await answer.done;
      app.refreshHub();
      if (reload) await reload();
      return answer;
    }

    // --- Hub ------------------------------------------------------------------------------------------------------
    function hub() {
      const tile = (name, label, sub, open, mark) => h("button", { type: "button", class: "card hub-tile", "data-key": name, onclick: open },
        h("span", { class: "hub-icon" }, icon(name)), h("span", { class: "card-name" }, label), h("span", { class: "card-status" }, sub), mark ? h("b", { class: "badge" }, mark) : null);
      sheets.show({ id: "hub", title: "Khám phá", build: () => {
        const at = app.hub || { quests: 0, quiz: { used: 0, limit: 5 }, expeditions: { ready: 0, running: 0 } };
        return h("div", { class: "shelf hub" },
          tile("gift", "Nhiệm vụ", "Ngày · tuần · thành tựu", quests, at.quests || ""),
          tile("quiz", "Quiz AI", `${at.quiz.used}/${at.quiz.limit} câu hôm nay`, quiz),
          tile("rocket", "Thám hiểm", at.expeditions.running ? "Tàu đang bay" : "Đi vắng vẫn có quà", expeditions, at.expeditions.ready || ""),
          tile("bolt", "Huấn luyện", "Nhịp Sao", training),
          tile("up", "Tiến hóa", "Nâng cấp và phòng", growth),
          tile("book", "Sổ tay", "Bộ sưu tập", codex),
          tile("trophy", "Xếp hạng", "Thú cưng nổi bật", ranking),
          tile("users", "Mời bạn", "Cả hai cùng có quà", referral));
      } });
    }

    // --- Quests ---------------------------------------------------------------------------------------------------
    let questTab = "daily";
    function reward(entry) {
      return h("ul", { class: "gains", "aria-label": "Phần thưởng" }, entry.points ? chip("star", `+${entry.points} điểm`) : null,
        entry.exp ? chip("up", `+${entry.exp} EXP`) : null, entry.shards ? chip("shirt", `+${entry.shards} mảnh`) : null);
    }

    function questRow(entry, reload) {
      return h("li", { class: "quest", "data-done": String(entry.claimed), "data-ready": String(entry.claimable) },
        h("div", { class: "quest-main" }, h("strong", {}, entry.title), meter(entry.progress, entry.target, entry.title),
          h("div", { class: "quest-foot" }, h("small", {}, `${entry.progress}/${entry.target}`), reward(entry))),
        entry.claimed ? h("span", { class: "quest-state" }, icon("check"), "Đã nhận")
          : entry.claimable ? action("Nhận", async () => {
            const answer = await send("/api/lumi/quests/claim", { quest: entry.code }, reload);
            if (!answer) return;
            haptic.success();
            audio.play("coin");
            app.toast(answer.earned ? `Nhận ${answer.earned} điểm thưởng nhiệm vụ.` : "Đã nhận quà nhiệm vụ.", { kind: "good", seconds: 2.6 });
          }, { class: "button button-main quest-claim", "data-key": `claim-${entry.code}` }) : null);
    }

    function quests() {
      panel("quests", "Nhiệm vụ", "/api/lumi/quests", (data, sheet, reload) => {
        const board = data.board;
        const list = board[questTab] || [];
        return [
          tabs(["daily", "weekly", "achievement"].map((code) => [code, board.labels[code]]), questTab, (code) => { questTab = code; sheet.refresh(); sheet.body.scrollTop = 0; }),
          questTab === "daily" ? h("p", { class: "lead" }, icon("clock"), `Làm mới sau ${duration(app.until(board.daily_reset_at))}.`) : null,
          h("ul", { class: "quests" }, [...list].sort((a, b) => Number(b.claimable) - Number(a.claimable) || Number(a.claimed) - Number(b.claimed)).map((entry) => questRow(entry, reload))),
        ].filter(Boolean);
      });
    }

    // --- Daily quiz -----------------------------------------------------------------------------------------------
    function quiz() {
      let current = null, writing = false, problem = "";

      const next = async (sheet, data) => {
        writing = true;
        problem = "";
        sheet.refresh();
        try {
          for (let round = 0; round < 8; round++) {
            try {
              const answer = await app.api.act("/api/lumi/quiz/next", {});
              current = answer.attempt;
              data.quiz = answer.quiz;
              break;
            } catch (error) {
              if (error.code !== "preparing" || round === 7) throw error;
              await pause(2000);
            }
          }
        } catch (error) {
          if (app.locked(error)) return;
          problem = error.message;
          haptic.error();
        }
        writing = false;
        sheet.refresh();
      };

      const choose = async (sheet, data, choice) => {
        if (writing) return;
        writing = true;
        problem = "";
        try {
          const answer = await app.api.act("/api/lumi/quiz/answer", { attempt: current.id, choice });
          current = answer.attempt;
          data.quiz = answer.quiz;
          app.accept(answer.state);
          app.refreshHub();
          if (current.correct) { haptic.success(); audio.play("coin"); app.show.react("joy", 2.4); }
          else { haptic.error(); audio.play("miss"); app.show.react("wink", 2); }
        } catch (error) {
          if (app.locked(error)) return;
          problem = error.message;
          if (error.code === "question_expired") current = null;
          haptic.error();
        }
        writing = false;
        sheet.refresh();
      };

      const question = (sheet, data) => {
        const done = current.chosen !== null && current.chosen !== undefined;
        return h("div", { class: "quiz-card" },
          h("p", { class: "detail-kind" }, `Câu ${current.seq}`, h("span", {}, current.topic), current.source === "ai" ? rarity("epic", "AI") : null),
          h("p", { class: "quiz-question" }, current.question),
          h("div", { class: "quiz-options", role: "group", "aria-label": "Đáp án" }, current.options.map((text, index) => {
            const button = h("button", { type: "button", class: "quiz-option", "data-key": `option-${index}`,
              "data-result": done ? (index === current.answer ? "right" : index === current.chosen ? "wrong" : "") : "",
              onclick: () => choose(sheet, data, index) }, h("b", {}, "ABCD"[index]), h("span", {}, text));
            button.disabled = done;
            return button;
          })),
          done ? h("div", { class: "quiz-verdict", "data-right": String(current.correct), role: "status" },
            h("strong", {}, icon(current.correct ? "check" : "info"), current.correct ? `Chính xác!${current.points ? ` +${current.points} điểm` : ""}` : "Chưa đúng rồi."),
            h("p", {}, current.explain)) : null);
      };

      panel("quiz", "Quiz AI mỗi ngày", "/api/lumi/quiz", (data, sheet) => {
        const today = data.quiz;
        if (!today.enabled) return note("moon", "Quiz đang tạm nghỉ. Bạn quay lại sau nhé.");
        if (!current && today.open) current = today.open;
        const answered = current && current.chosen !== null && current.chosen !== undefined;
        const left = today.limit - today.used;
        const dots = h("ol", { class: "quiz-dots", "aria-label": `Đã trả lời ${today.answered} trên ${today.limit} câu` }, Array.from({ length: today.limit }, (_, i) => {
          const past = today.history[i];
          return h("li", { "data-result": past ? (past.correct ? "right" : "wrong") : "" });
        }));
        const more = !current || answered;
        return [
          h("div", { class: "quiz-head" }, h("strong", {}, `${today.answered}/${today.limit} câu`), dots, h("span", {}, `${today.correct} đúng · +${today.points} điểm`)),
          current ? question(sheet, data) : h("p", { class: "lead" }, icon("quiz"), left > 0
            ? `Mỗi câu đúng được ${today.reward} điểm, đúng hết cả ${today.limit} câu được thêm ${today.perfect_bonus} điểm.` : "Bạn đã làm đủ câu hỏi hôm nay."),
          problem ? note("warn", problem) : null,
          writing && !current ? h("p", { class: "lead", role: "status" }, "Đang soạn câu hỏi…") : null,
          more && left > 0 ? action(writing ? "Đang soạn câu hỏi…" : [icon("quiz"), current ? "Câu tiếp theo" : "Bắt đầu câu hỏi"], () => { current = null; return next(sheet, data); },
            { class: "button button-main", disabled: writing, "data-key": "next" }) : null,
          more && left <= 0 ? note("info", `Hết lượt hôm nay. Câu mới sau ${duration(app.until(today.reset_at))}.`) : null,
        ].filter(Boolean);
      });
    }

    // --- Expeditions ----------------------------------------------------------------------------------------------
    function expeditions() {
      let timer = 0;
      const tick = (sheet, reload) => {
        if (!sheet.isOpen) { root.clearInterval(timer); return; }
        let landed = false;
        for (const node of sheet.body.querySelectorAll("[data-until]")) {
          const left = app.until(Number(node.dataset.until));
          if (node.dataset.kind === "text") node.textContent = left > 0 ? `Về sau ${duration(left)}` : "Đã về tới!";
          else node.style.transform = `scaleX(${Math.min(1, Math.max(0, 1 - left / Number(node.dataset.span)))})`;
          if (left <= 0 && node.dataset.waiting === "true") landed = true;
        }
        if (landed) { for (const node of sheet.body.querySelectorAll("[data-waiting]")) node.dataset.waiting = "false"; reload(); }
      };

      const sheet = panel("expedition", "Thám hiểm vũ trụ", "/api/lumi/expeditions", (data, panelSheet, reload) => {
        const trips = data.expeditions;
        root.clearInterval(timer);
        if (trips.running.some((trip) => !trip.ready)) timer = root.setInterval(() => tick(panelSheet, reload), 1000);
        const free = trips.slots - trips.running.length;
        const running = trips.running.map((trip) => h("li", { class: "trip", "data-ready": String(trip.ready) },
          h("strong", {}, icon("rocket"), trip.name),
          h("span", { class: "progress" }, h("i", { "data-until": trip.ends_at, "data-span": trip.ends_at - trip.started_at,
            style: `transform:scaleX(${Math.min(1, Math.max(0, 1 - app.until(trip.ends_at) / (trip.ends_at - trip.started_at)))})` })),
          h("small", { "data-until": trip.ends_at, "data-kind": "text", "data-waiting": String(!trip.ready) }, trip.ready ? "Đã về tới!" : `Về sau ${duration(app.until(trip.ends_at))}`),
          trip.ready ? action([icon("gift"), "Nhận quà"], async () => {
            const answer = await send("/api/lumi/expeditions/claim", { id: trip.id }, reload);
            if (!answer) return;
            const loot = answer.loot;
            const found = [loot.points ? `+${loot.points} điểm` : "", loot.shards ? `+${loot.shards} mảnh` : "", ...answer.names, `+${loot.exp} EXP`].filter(Boolean);
            haptic.success();
            audio.play("coin");
            app.toast(`Tàu mang về: ${found.join(", ")}.`, { kind: "good", seconds: 6 });
          }, { class: "button button-main", "data-key": `claim-${trip.id}` }) : null));
        return [
          h("p", { class: "lead" }, icon("rocket"), `Tàu rảnh: ${Math.max(0, free)}/${trips.slots}. Nâng phòng để có thêm tàu.`),
          running.length ? h("ul", { class: "trips" }, running) : null,
          h("ul", { class: "trips" }, trips.zones.map((zone) => h("li", { class: "trip zone", "data-locked": String(zone.locked) },
            h("strong", {}, icon(zone.locked ? "lock" : "star"), zone.name),
            h("ul", { class: "gains" }, chip("clock", duration(zone.minutes * 60)), chip("bolt", `−${zone.energy} năng lượng`),
              zone.points[1] ? chip("star", `${zone.points[0]}–${zone.points[1]} điểm`) : null, chip("shirt", `${zone.shards[0]}–${zone.shards[1]} mảnh`)),
            h("small", {}, `Có thể nhặt được: ${zone.items.join(", ")}.`),
            zone.locked ? h("small", {}, `Mở khi LUMI đạt cấp ${zone.level}.`) : action([icon("rocket"), "Cử LUMI đi"], async () => {
              const answer = await send("/api/lumi/expeditions/start", { zone: zone.code }, reload);
              if (answer) { audio.play("whoosh"); app.toast("Tàu đã xuất phát.", { kind: "good", seconds: 2.6 }); }
            }, { class: "button", disabled: free <= 0, "data-key": `zone-${zone.code}` })))),
        ].filter(Boolean);
      }, () => root.clearInterval(timer));
      return sheet;
    }

    // --- Training -------------------------------------------------------------------------------------------------
    function training() {
      let lesson = null, taps = [], phase = "ready", last = null, left = null, closed = false;

      panel("train", "Huấn luyện: Nhịp Sao", "/api/lumi/train", (data, sheet) => {
        if (!left) left = data.training;
        const status = h("p", { class: "lead", role: "status" }, icon("bolt"), h("span", {}, ""));
        const say = (text) => { status.lastChild.textContent = text; };
        const pads = PADS.map(([name, label], index) => {
          const button = h("button", { type: "button", class: "pad", "data-pad": index, "data-key": `pad-${index}`, "aria-label": label }, icon(name));
          button.disabled = phase !== "answer";
          button.addEventListener("click", () => press(index, button));
          return button;
        });

        async function flash(index, ms) {
          pads[index].dataset.lit = "true";
          audio.play("hit", index);
          await pause(ms * 0.65);
          pads[index].dataset.lit = "false";
          await pause(ms * 0.35);
        }

        async function press(index, button) {
          if (phase !== "answer") return;
          haptic.tap();
          button.dataset.lit = "true";
          audio.play("hit", index);
          root.setTimeout(() => { button.dataset.lit = "false"; }, 160);
          const step = taps.push(index) - 1;
          if (lesson.sequence[step] === index && taps.length < lesson.sequence.length) { say(`Đúng ${taps.length}/${lesson.sequence.length}…`); return; }
          phase = "sending";
          pads.forEach((pad) => { pad.disabled = true; });
          const answer = await app.care("/api/lumi/train/finish", { lesson: lesson.id, taps });
          phase = "ready";
          if (answer) {
            await answer.done;
            last = answer;
            left = null;
            app.refreshHub();
            if (answer.perfect) { haptic.success(); audio.play("yum"); app.show.react("proud", 2.4); }
            try { left = (await app.api.get("/api/lumi/train")).training; } catch (error) { left = data.training; }
          }
          sheet.refresh();
        }

        async function begin() {
          const answer = await app.care("/api/lumi/train/start", {});
          if (!answer) return;
          await answer.done;
          lesson = answer.lesson;
          if (!lesson) return;
          taps = [];
          last = null;
          phase = "show";
          sheet.refresh();
        }

        const board = h("div", { class: "pads", role: "group", "aria-label": "Bốn ô nhịp" }, pads);
        if (phase === "show") {
          say("Nhìn kỹ thứ tự các ô sáng…");
          phase = "showing";
          (async () => {
            await pause(500);
            for (const index of lesson.sequence) {
              if (closed) return;
              await flash(index, lesson.show_ms);
            }
            phase = "answer";
            pads.forEach((pad) => { pad.disabled = false; });
            say("Đến lượt bạn, chạm lại đúng thứ tự.");
          })();
        } else if (last) say(last.perfect ? `Hoàn hảo ${last.score}/${last.total}!${last.earned ? ` +${last.earned} điểm` : ""}` : `Bạn nhớ đúng ${last.score}/${last.total}. Thử lại nhé!`);
        else say("LUMI bật đèn, bạn nhớ và chạm lại. Đúng hết được điểm và thân mật.");

        const info = left || data.training;
        return [
          status, board,
          phase === "ready" ? action([icon("play"), last ? "Tập thêm" : "Bắt đầu"], begin, { class: "button button-main", "data-key": "begin" }) : null,
          h("p", { class: "note", "data-kind": "info" }, icon("info"), h("span", {}, `Hôm nay còn ${info.rewarded_left} buổi có EXP và thân mật, ${info.point_wins_left} lần thắng có điểm.`)),
        ].filter(Boolean);
      }, () => { closed = true; });
    }

    // --- Evolution, room and skills -------------------------------------------------------------------------------
    function growth() {
      panel("growth", "Tiến hóa và nâng cấp", "/api/lumi/growth", (data, sheet, reload) => {
        const grown = data.growth, evolution = grown.evolution, room = grown.room, next = evolution.next;
        const buy = (label, cost, path, body, done, key, disabled) => action(app.state.points < cost ? `Thiếu ${number(cost - app.state.points)} điểm` : [icon("up"), `${label} · ${number(cost)} điểm`], async () => {
          const answer = await send(path, { ...body, cost }, reload);
          if (answer) done(answer);
        }, { class: "button button-main", disabled: disabled || app.state.points < cost, "data-key": key });
        return [
          h("h3", { class: "group" }, `Hình thái: ${evolution.name}`),
          h("ol", { class: "stages" }, evolution.stages.map((stage) => h("li", { "data-done": String(stage.stage <= evolution.stage) },
            h("b", {}, String(stage.stage)), h("div", {}, h("strong", {}, stage.name), h("small", {}, stage.perks.join(" · ") || "Hình dạng khởi đầu"))))),
          next ? h("ul", { class: "needs" }, next.requirements.map((need) => h("li", { "data-met": String(need.have >= need.need) },
            icon(need.have >= need.need ? "check" : "lock"), `${need.label}: ${number(Math.min(need.have, need.need))}/${number(need.need)}`))) : note("info", "LUMI đã đạt hình thái cao nhất."),
          next ? buy(`Tiến hóa thành ${next.name}`, next.cost, "/api/lumi/growth/evolve", {}, () => { sheet.close(); app.chatter("evolve"); }, "evolve", !next.ready) : null,
          h("h3", { class: "group" }, `Phòng: ${room.name} · ${room.slots} tàu thám hiểm`),
          room.next ? h("p", { class: "lead" }, icon("up"), `Tiếp theo: ${room.next.name} (${room.next.slots} tàu, thêm EXP và giảm hao chỉ số).`) : note("info", "Phòng đã ở cấp cao nhất."),
          room.next ? buy("Nâng phòng", room.next.cost, "/api/lumi/growth/room", {}, (answer) => app.toast(`Đã chuyển tới ${answer.room_name}.`, { kind: "good" }), "room") : null,
          h("h3", { class: "group" }, "Kỹ năng"),
          h("ul", { class: "quests" }, grown.upgrades.map((skill) => h("li", { class: "quest" },
            h("div", { class: "quest-main" }, h("strong", {}, skill.name), h("small", {}, `${skill.text} +${skill.step}% mỗi cấp`),
              h("span", { class: "pips", "aria-label": `Cấp ${skill.level} trên ${skill.max}` }, Array.from({ length: skill.max }, (_, i) => h("i", { "data-on": String(i < skill.level) })))),
            skill.cost === null ? h("span", { class: "quest-state" }, icon("check"), "Tối đa")
              : action([icon("star"), number(skill.cost)], async () => {
                if (await send("/api/lumi/growth/upgrade", { code: skill.code, cost: skill.cost }, reload)) app.toast(`${skill.name} đã lên cấp.`, { kind: "good", seconds: 2.6 });
              }, { class: "button quest-claim", disabled: app.state.points < skill.cost, "data-key": `skill-${skill.code}`, "aria-label": `Nâng ${skill.name}, ${skill.cost} điểm` })))),
          h("h3", { class: "group" }, "Nội tại đang có"),
          app.state.perks.length ? h("ul", { class: "gains" }, app.state.perks.map((perk) => chip("star", perk.label))) : note("info", "Chưa có nội tại nào. Mặc skin hiếm, tiến hóa hoặc nâng kỹ năng để có."),
        ].filter(Boolean);
      });
    }

    // --- Collection book and ranking ------------------------------------------------------------------------------
    let bookTab = "skins";
    function codex() {
      panel("codex", "Sổ tay LUMI", "/api/lumi/codex", (data, sheet, reload) => {
        const book = data.codex;
        const slot = (entry, code, found) => h("li", { class: "slot", "data-found": String(found), "data-rarity": entry.rarity },
          picture(code, ""), h("span", {}, entry.name), entry.rarity ? rarity(entry.rarity, entry.rarity_name) : null);
        const pages = {
          skins: () => h("ul", { class: "slots" }, book.skins.map((skin) => slot(skin, `skin-${skin.code}`, skin.owned))),
          items: () => h("ul", { class: "slots" }, book.items.map((item) => slot(item, item.code, item.found))),
          milestones: () => h("ul", { class: "quests" }, book.milestones.map((entry) => questRow(entry, reload))),
        };
        return [
          h("div", { class: "stats" }, h("p", {}, h("strong", {}, `${book.owned_skins}/${book.total_skins}`), "skin"), h("p", {}, h("strong", {}, `${book.owned_items}/${book.total_items}`), "vật phẩm")),
          tabs([["skins", "Skin"], ["items", "Vật phẩm"], ["milestones", "Cột mốc"]], bookTab, (code) => { bookTab = code; sheet.refresh(); sheet.body.scrollTop = 0; }),
          pages[bookTab](),
        ];
      });
    }

    function ranking() {
      panel("ranking", "Thú cưng nổi bật", "/api/lumi/leaderboard", (data) => {
        const board = data.board;
        return [
          h("p", { class: "lead" }, icon("trophy"), board.my_rank ? `Bạn đang đứng thứ ${board.my_rank}.` : "Chăm LUMI để có tên trên bảng nhé."),
          board.top.length ? h("ol", { class: "ranks" }, board.top.map((row) => h("li", { "data-me": String(row.me) },
            h("b", {}, String(row.rank)), picture(`skin-${row.skin}`, ""),
            h("div", {}, h("strong", {}, row.me ? "LUMI của bạn" : row.name), h("small", {}, `Cấp ${row.level} · ${row.skins} skin · hình thái ${row.stage}`)),
            h("span", { class: "points" }, number(row.score))))) : h("div", { class: "empty" }, icon("trophy"), h("p", {}, "Bảng xếp hạng đang chờ người đầu tiên.")),
        ];
      });
    }

    // --- Invitations ----------------------------------------------------------------------------------------------
    const STATUS = { pending: "Chờ mở LUMI", joined: "Đã tham gia", rewarded: "Đã tính thưởng", rejected: "Không hợp lệ" };
    async function copy(text) {
      try { await root.navigator.clipboard.writeText(text); return true; } catch (error) {
        const area = h("textarea", { class: "sr-only" });
        area.value = text;
        document.body.appendChild(area);
        area.select();
        const done = document.execCommand && document.execCommand("copy");
        area.remove();
        return Boolean(done);
      }
    }

    function referral() {
      panel("referral", "Mời bạn bè", "/api/lumi/referral", (data, sheet, reload) => {
        const invite = data.referral, rewards = invite.rewards, stats = invite.stats;
        const field = h("input", { class: "field", id: "invite-code", maxlength: 8, placeholder: "Mã 8 ký tự", autocomplete: "off", "data-key": "invite-code", enterkeyhint: "done" });
        const starter = rewards.starter.map(([name, count]) => `${count} ${name}`).join(", ");
        return [
          invite.enabled ? null : note("moon", "Chương trình giới thiệu đang tạm dừng."),
          h("div", { class: "invite" }, h("span", {}, "Mã của bạn"), h("strong", { "data-private": "" }, invite.code)),
          h("div", { class: "invite-buttons" },
            action([icon("copy"), "Sao chép link"], async () => {
              const done = await copy(invite.link);
              haptic.success();
              app.toast(done ? "Đã sao chép link mời." : invite.link, { kind: done ? "good" : "info", seconds: done ? 2.6 : 8 });
            }, { class: "button button-main", "data-key": "copy" }),
            action([icon("send"), "Chia sẻ"], () => app.share(invite.link, "Nuôi thú cưng LUMI với mình ở DTHub nhé!"), { "data-key": "share" })),
          h("p", { class: "lead" }, icon("gift"), `Bạn được ${rewards.referrer_points} điểm khi người bạn mời ghé LUMI đủ ${rewards.qualify_days} ngày (hoặc có đơn hoàn tất). Người mới nhận ${rewards.invitee_points} điểm và ${starter}.`),
          invite.can_redeem ? h("form", { class: "rename", onsubmit: async (event) => {
            event.preventDefault();
            const answer = await send("/api/lumi/referral/redeem", { code: field.value }, reload);
            if (answer) app.toast(`Đã nhận quà người mới${answer.earned ? `: +${answer.earned} điểm` : ""}.`, { kind: "good" });
          } }, h("label", { for: "invite-code" }, "Bạn được ai mời? Nhập mã của họ"), h("div", {}, field, h("button", { type: "submit", class: "button" }, "Nhận quà"))) : null,
          h("div", { class: "stats" }, h("p", {}, h("strong", {}, String(stats.invited)), "đã mời"), h("p", {}, h("strong", {}, String(stats.joined)), "tham gia"),
            h("p", {}, h("strong", {}, String(stats.rewarded)), "thành công"), h("p", {}, h("strong", {}, String(stats.points)), "điểm")),
          invite.history.length ? h("ul", { class: "ledger" }, invite.history.map((row) => h("li", {}, icon("users"),
            h("div", {}, h("strong", {}, row.name), h("small", {}, `${STATUS[row.status] || row.status} · ${day.format(new Date(row.at * 1000))}`)),
            row.points ? h("b", { "data-sign": "plus" }, `+${row.points}`) : null))) : h("div", { class: "empty" }, icon("users"), h("p", {}, "Chưa có lời mời nào.")),
        ].filter(Boolean);
      });
    }

    return { hub, quests, quiz, expeditions, training, growth, codex, ranking, referral, points, ui: { panel, send, meter, chip, tabs, rarity, copy, day } };
  }

  Object.assign(LUMI, { createFeatures });
})(typeof window === "undefined" ? globalThis : window);
