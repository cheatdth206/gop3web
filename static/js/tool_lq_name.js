/* ==========================================================================
   DTH SERVICES — Tool 1: LQ Special Name (12-char Validator), Unicode Bio Fonts
   & YouTube HD Thumbnail Downloader
   ========================================================================== */
(function () {
  "use strict";

  const LQ_MAX_LEN = 12;
  const INVISIBLE_SPACE = "\u3164"; // Hangul Filler accepted in Liên Quân names

  const SYMBOL_CATEGORIES = [
    {
      id: "wings",
      label: "Cánh & Khung",
      items: [
        { s: "꧁", n: "Cánh trái" },
        { s: "꧂", n: "Cánh phải" },
        { s: "༺", n: "Khung trái" },
        { s: "༻", n: "Khung phải" },
        { s: "︵", n: "Vòng cung" },
        { s: "ツ", n: "Mặt cười" },
        { s: "×͜×", n: "Ngầu" },
        { s: "✿", n: "Hoa" },
        { s: "❖", n: "Kim cương" },
        { s: "╰", n: "Nét trái" },
        { s: "╯", n: "Nét phải" },
        { s: "々", n: "Nhật cổ" },
      ],
    },
    {
      id: "crown",
      label: "Vương Miện & Pro",
      items: [
        { s: "♛", n: "Vương miện" },
        { s: "♕", n: "Hoàng hậu" },
        { s: "♚", n: "Quốc vương" },
        { s: "★", n: "Sao đặc" },
        { s: "☆", n: "Sao rỗng" },
        { s: "✦", n: "Tia sáng" },
        { s: "✧", n: "Lấp lánh" },
        { s: "✪", n: "Huy hiệu" },
        { s: "⚡", n: "Sấm sét" },
        { s: "⚔", n: "Song kiếm" },
        { s: "☠", n: "Đầu lâu" },
        { s: "☬", n: "Chiến thần" },
      ],
    },
    {
      id: "hearts",
      label: "Trái Tim & Cute",
      items: [
        { s: "♥", n: "Tim đặc" },
        { s: "♡", n: "Tim rỗng" },
        { s: "❥", n: "Tim nghiêng" },
        { s: "ღ", n: "Tim mềm" },
        { s: "❀", n: "Hoa đào" },
        { s: "❁", n: "Hoa tuyết" },
        { s: "⋆", n: "Sao nhỏ" },
        { s: "♪", n: "Nốt nhạc" },
        { s: "♫", n: "Đôi nhạc" },
        { s: "☾", n: "Trăng non" },
        { s: "☀", n: "Mặt trời" },
        { s: "☁", n: "Mây trắng" },
      ],
    },
    {
      id: "arrows",
      label: "Mũi Tên & Ngoặc",
      items: [
        { s: "➤", n: "Mũi tên" },
        { s: "➢", n: "Tiến tới" },
        { s: "»", n: "Kép phải" },
        { s: "«", n: "Kép trái" },
        { s: "『", n: "Ngoặc trái" },
        { s: "』", n: "Ngoặc phải" },
        { s: "【", n: "Đậm trái" },
        { s: "】", n: "Đậm phải" },
        { s: "〔", n: "Khung mở" },
        { s: "〕", n: "Khung đóng" },
        { s: "・", n: "Chấm giữa" },
        { s: "〆", n: "Ký tự Nhật" },
      ],
    },
    {
      id: "blank",
      label: "Khoảng Trắng Ẩn",
      items: [
        { s: "\u3164", n: "Trống LQ" },
        { s: "\u2800", n: "Trống ngắn" },
        { s: "·", n: "Chấm mảnh" },
        { s: "•", n: "Chấm tròn" },
        { s: "﹏", n: "Sóng nhẹ" },
        { s: "メ", n: "Ký tự X" },
        { s: "么", n: "Chữ cổ" },
        { s: "丶", n: "Phẩy nhẹ" },
      ],
    },
    {
      id: "mini",
      label: "Chữ Nhỏ & Số Mũ",
      items: [
        { s: "²⁰⁶", n: "206 nhỏ" },
        { s: "⁹⁹", n: "99 nhỏ" },
        { s: "²ᵏ⁶", n: "2k6" },
        { s: "²ᵏ⁷", n: "2k7" },
        { s: "²ᵏ⁸", n: "2k8" },
        { s: "ᵛⁿ", n: "VN nhỏ" },
        { s: "ᵛⁱᵖ", n: "VIP nhỏ" },
        { s: "ᵖʳᵒ", n: "PRO nhỏ" },
        { s: "ᵐᵛᵖ", n: "MVP nhỏ" },
        { s: "ᵗᵒᵖ", n: "TOP nhỏ" },
      ],
    },
  ];

  // Unicode Bio Font Generators (12 styles)
  function mapAlphaNumeric(text, upperStart, lowerStart, digitStart, exceptions) {
    const exc = exceptions || {};
    return Array.from(text)
      .map(function (ch) {
        if (Object.prototype.hasOwnProperty.call(exc, ch)) return exc[ch];
        const code = ch.codePointAt(0);
        if (upperStart && code >= 65 && code <= 90) {
          return String.fromCodePoint(upperStart + (code - 65));
        }
        if (lowerStart && code >= 97 && code <= 122) {
          return String.fromCodePoint(lowerStart + (code - 97));
        }
        if (digitStart && code >= 48 && code <= 57) {
          return String.fromCodePoint(digitStart + (code - 48));
        }
        return ch;
      })
      .join("");
  }

  const SMALL_CAPS_MAP = {
    a: "ᴀ", b: "ʙ", c: "ᴄ", d: "ᴅ", e: "ᴇ", f: "ꜰ", g: "ɢ", h: "ʜ", i: "ɪ",
    j: "ᴊ", k: "ᴋ", l: "ʟ", m: "ᴍ", n: "ɴ", o: "ᴏ", p: "ᴘ", q: "ǫ", r: "ʀ",
    s: "ꜱ", t: "ᴛ", u: "ᴜ", v: "ᴠ", w: "ᴡ", x: "x", y: "ʏ", z: "ᴢ",
  };

  const SQUARED_NEG_MAP = {
    A: "🅰", B: "🅱", C: "🅲", D: "🅳", E: "🅴", F: "🅵", G: "🅶", H: "🅷", I: "🅸",
    J: "🅹", K: "🅺", L: "🅻", M: "🅼", N: "🅽", O: "🅾", P: "🅿", Q: "🆀", R: "🆁",
    S: "🆂", T: "🆃", U: "🆄", V: "🆅", W: "🆆", X: "🆇", Y: "🆈", Z: "🆉",
  };

  const BIO_FONT_STYLES = [
    {
      name: "In Đậm Sans (Locket / TikTok)",
      fn: function (t) { return mapAlphaNumeric(t, 0x1d5d4, 0x1d5ee, 0x1d7ec); },
    },
    {
      name: "In Đậm Serif Sang Trọng",
      fn: function (t) { return mapAlphaNumeric(t, 0x1d400, 0x1d41a, 0x1d7ce); },
    },
    {
      name: "Đậm Nghiêng Nghệ Thuật",
      fn: function (t) { return mapAlphaNumeric(t, 0x1d468, 0x1d482, 0x1d7ce); },
    },
    {
      name: "Viết Tay Đậm (Bold Script)",
      fn: function (t) { return mapAlphaNumeric(t, 0x1d4d0, 0x1d4ea, 0x1d7ce); },
    },
    {
      name: "Cổ Điển Gothic (Fraktur)",
      fn: function (t) { return mapAlphaNumeric(t, 0x1d56c, 0x1d586, 0x1d7ce); },
    },
    {
      name: "Viền Đôi Cao Cấp (Double-Struck)",
      fn: function (t) {
        return mapAlphaNumeric(t, 0x1d538, 0x1d552, 0x1d7d8, {
          C: "ℂ", H: "ℍ", N: "ℕ", P: "ℙ", Q: "ℚ", R: "ℝ", Z: "ℤ",
        });
      },
    },
    {
      name: "Máy Đánh Chữ (Monospace)",
      fn: function (t) { return mapAlphaNumeric(t, 0x1d670, 0x1d68a, 0x1d7f6); },
    },
    {
      name: "Chữ Nhỏ Aesthetic (Small Caps)",
      fn: function (t) {
        return Array.from(t)
          .map(function (ch) { return SMALL_CAPS_MAP[ch.toLowerCase()] || ch; })
          .join("");
      },
    },
    {
      name: "Khung Tròn Nổi Bật (Circled)",
      fn: function (t) {
        return mapAlphaNumeric(t, 0x24b6, 0x24d0, 0, {
          "0": "⓪", "1": "①", "2": "②", "3": "③", "4": "④",
          "5": "⑤", "6": "⑥", "7": "⑦", "8": "⑧", "9": "⑨",
        });
      },
    },
    {
      name: "Ô Vuông Nổi Bật (Block)",
      fn: function (t) {
        return Array.from(t)
          .map(function (ch) { return SQUARED_NEG_MAP[ch.toUpperCase()] || ch; })
          .join("");
      },
    },
    {
      name: "Chữ Giãn Rộng (Fullwidth)",
      fn: function (t) {
        return Array.from(t)
          .map(function (ch) {
            const c = ch.codePointAt(0);
            if (c >= 33 && c <= 126) return String.fromCodePoint(c + 0xfee0);
            if (ch === " ") return "\u3000";
            return ch;
          })
          .join("");
      },
    },
    {
      name: "Gạch Chân Điểm Nhấn (Underline)",
      fn: function (t) {
        return Array.from(t)
          .map(function (ch) { return ch === " " ? " " : ch + "\u0332"; })
          .join("");
      },
    },
  ];

  let toastTimer = null;
  let activeSymCat = SYMBOL_CATEGORIES[0].id;

  function showToast(msg) {
    const el = document.getElementById("vtToast");
    if (!el) return;
    el.textContent = String(msg || "");
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.hidden = true;
    }, 2400);
  }

  function copyText(text, successMsg) {
    const val = String(text || "");
    if (!val) {
      showToast("Chưa có nội dung để sao chép!");
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(
        function () { showToast(successMsg || "Đã sao chép vào bộ nhớ tạm!"); },
        function () { fallbackCopy(val, successMsg); }
      );
    } else {
      fallbackCopy(val, successMsg);
    }
  }

  function fallbackCopy(val, successMsg) {
    try {
      const ta = document.createElement("textarea");
      ta.value = val;
      ta.setAttribute("readonly", "");
      ta.style.cssText = "position:fixed;top:-9999px;left:-9999px;opacity:0;";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      showToast(successMsg || "Đã sao chép vào bộ nhớ tạm!");
    } catch (_) {
      showToast("Không thể tự sao chép — bạn hãy bôi đen copy thủ công nhé!");
    }
  }

  // ==========================================================================
  // TAB SWITCHER
  // ==========================================================================
  function switchToolTab(tabKey) {
    const valid = ["lq-name", "bio-fonts", "yt-thumb"];
    const target = valid.indexOf(tabKey) >= 0 ? tabKey : "lq-name";
    document.querySelectorAll("[data-vt-tab]").forEach(function (btn) {
      const active = btn.getAttribute("data-vt-tab") === target;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    valid.forEach(function (k) {
      const panel = document.getElementById("panel-" + k);
      if (panel) panel.hidden = k !== target;
    });
  }

  // ==========================================================================
  // PART 1: LIÊN QUÂN 12-CHAR NAME STUDIO
  // ==========================================================================
  function analyzeLqName(raw) {
    const val = String(raw || "");
    const chars = Array.from(val);
    const len = chars.length;
    const issues = [];
    if (len > LQ_MAX_LEN) {
      issues.push("Vượt quá giới hạn " + LQ_MAX_LEN + " ký tự của Liên Quân Mobile (hiện có " + len + " ký tự, dư " + (len - LQ_MAX_LEN) + ").");
    }
    if (/ /.test(val)) {
      issues.push("Liên Quân không cho phép dấu cách thường — hãy bấm nút \"Chèn khoảng trắng ẩn (ㅤ)\" để thay thế!");
    }
    if (/[<>\"'\\\/]/.test(val)) {
      issues.push("Chứa ký tự đặc biệt bị chặn trong game (< > \" ' / \\).");
    }
    return { len: len, issues: issues, valid: len > 0 && issues.length === 0 };
  }

  function updateLqNameState() {
    const input = document.getElementById("lqNameInput");
    const counterText = document.getElementById("lqCharCounterText");
    const badge = document.getElementById("lqLimitBadge");
    const bar = document.getElementById("lqLimitBar");
    const alertBox = document.getElementById("lqLimitAlert");
    const preview = document.getElementById("lqLivePreview");
    if (!input) return;

    const val = input.value;
    const analysis = analyzeLqName(val);
    const pct = Math.min(100, Math.round((analysis.len / LQ_MAX_LEN) * 100));

    if (counterText) counterText.textContent = analysis.len + " / " + LQ_MAX_LEN + " ký tự";
    if (preview) preview.textContent = val || "꧁DTH" + INVISIBLE_SPACE + "206꧂";

    if (bar) {
      bar.style.width = pct + "%";
      bar.classList.remove("is-warn", "is-err");
      if (analysis.issues.length > 0) {
        bar.classList.add("is-err");
      } else if (analysis.len >= 11) {
        bar.classList.add("is-warn");
      }
    }

    if (badge) {
      badge.classList.remove("is-ok", "is-warn", "is-err");
      badge.innerHTML = "";
      const icon = document.createElement("i");
      icon.setAttribute("aria-hidden", "true");
      const span = document.createElement("span");
      if (analysis.len === 0) {
        badge.classList.add("is-ok");
        icon.className = "fa-solid fa-circle-check";
        span.textContent = "Sẵn sàng nhập tên";
      } else if (analysis.issues.length > 0) {
        badge.classList.add("is-err");
        icon.className = "fa-solid fa-triangle-exclamation";
        span.textContent = analysis.len > LQ_MAX_LEN ? "Vượt quá 12 ký tự" : "Cần sửa ký tự";
      } else if (analysis.len >= 11) {
        badge.classList.add("is-warn");
        icon.className = "fa-solid fa-circle-check";
        span.textContent = "Hợp lệ (còn " + (LQ_MAX_LEN - analysis.len) + " ký tự)";
      } else {
        badge.classList.add("is-ok");
        icon.className = "fa-solid fa-circle-check";
        span.textContent = "Chuẩn đẹp Liên Quân";
      }
      badge.appendChild(icon);
      badge.appendChild(span);
    }

    if (alertBox) {
      if (analysis.issues.length > 0) {
        alertBox.hidden = false;
        alertBox.innerHTML = "";
        const ic = document.createElement("i");
        ic.className = "fa-solid fa-circle-exclamation";
        ic.setAttribute("aria-hidden", "true");
        const sp = document.createElement("span");
        sp.textContent = analysis.issues.join(" ");
        alertBox.appendChild(ic);
        alertBox.appendChild(sp);
      } else {
        alertBox.hidden = true;
        alertBox.textContent = "";
      }
    }

    renderLqPresets(val);
  }

  function insertSymbolAtCursor(sym) {
    const input = document.getElementById("lqNameInput");
    if (!input) return;
    const start = typeof input.selectionStart === "number" ? input.selectionStart : input.value.length;
    const end = typeof input.selectionEnd === "number" ? input.selectionEnd : input.value.length;
    input.value = input.value.slice(0, start) + sym + input.value.slice(end);
    const nextPos = start + sym.length;
    input.focus();
    try {
      input.setSelectionRange(nextPos, nextPos);
    } catch (_) {}
    updateLqNameState();
  }

  function renderSymbolCategories() {
    const catWrap = document.getElementById("lqSymbolCats");
    const gridWrap = document.getElementById("lqSymbolGrid");
    if (!catWrap || !gridWrap) return;

    catWrap.innerHTML = "";
    SYMBOL_CATEGORIES.forEach(function (cat) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vt-cat-chip" + (cat.id === activeSymCat ? " is-active" : "");
      btn.textContent = cat.label;
      btn.addEventListener("click", function () {
        activeSymCat = cat.id;
        renderSymbolCategories();
      });
      catWrap.appendChild(btn);
    });

    const currentCat = SYMBOL_CATEGORIES.find(function (c) { return c.id === activeSymCat; }) || SYMBOL_CATEGORIES[0];
    gridWrap.innerHTML = "";
    currentCat.items.forEach(function (item) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vt-sym-btn";
      btn.title = "Chèn " + item.n;

      const symSpan = document.createElement("span");
      symSpan.textContent = item.s === "\u3164" || item.s === "\u2800" ? "[ ㅤ ]" : item.s;
      const hintSpan = document.createElement("span");
      hintSpan.className = "vt-sym-hint";
      hintSpan.textContent = item.n;

      btn.appendChild(symSpan);
      btn.appendChild(hintSpan);
      btn.addEventListener("click", function () {
        insertSymbolAtCursor(item.s);
      });
      gridWrap.appendChild(btn);
    });
  }

  function buildCleanBaseName(raw) {
    const cleaned = String(raw || "")
      .replace(/[꧁꧂༺༻♛♕♚♔★☆✦✧✪⚡⚔☠☬♥♡❥ღ✿❀❁⋆♪♫☾☀☁➤➢»«『』【】〔〕・〆\u3164\u2800\s<>\"'\\\/]/g, "")
      .trim();
    return cleaned || "DTH206";
  }

  function trimToMaxChars(prefix, core, suffix) {
    const pLen = Array.from(prefix).length;
    const sLen = Array.from(suffix).length;
    const budget = Math.max(1, LQ_MAX_LEN - pLen - sLen);
    const coreCut = Array.from(core).slice(0, budget).join("");
    return prefix + coreCut + suffix;
  }

  function renderLqPresets(rawInput) {
    const wrap = document.getElementById("lqPresetGrid");
    if (!wrap) return;
    const core = buildCleanBaseName(rawInput);
    const presets = [
      trimToMaxChars("꧁", core, "꧂"),
      trimToMaxChars("༺", core, "༻"),
      trimToMaxChars("♛", core, "ツ"),
      trimToMaxChars("『", core, "』"),
      trimToMaxChars("★", core, "⚡"),
      trimToMaxChars("✿", core, "♡"),
      trimToMaxChars("×͜×", core, ""),
      trimToMaxChars("", core, INVISIBLE_SPACE + "²⁰⁶"),
    ];

    wrap.innerHTML = "";
    presets.forEach(function (nameText) {
      const item = document.createElement("div");
      item.className = "vt-preset-item";

      const txt = document.createElement("span");
      txt.className = "vt-preset-text";
      txt.textContent = nameText;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vt-btn vt-btn-secondary vt-btn-sm";
      btn.setAttribute("aria-label", "Sao chép mẫu " + nameText);
      const ic = document.createElement("i");
      ic.className = "fa-solid fa-copy";
      ic.setAttribute("aria-hidden", "true");
      const lb = document.createElement("span");
      lb.textContent = "Copy";
      btn.appendChild(ic);
      btn.appendChild(lb);
      btn.addEventListener("click", function () {
        const input = document.getElementById("lqNameInput");
        if (input) {
          input.value = nameText;
          updateLqNameState();
        }
        copyText(nameText, "Đã sao chép tên: " + nameText);
      });

      item.appendChild(txt);
      item.appendChild(btn);
      wrap.appendChild(item);
    });
  }

  function applyRandomDecor() {
    const input = document.getElementById("lqNameInput");
    if (!input) return;
    const core = buildCleanBaseName(input.value);
    const pairs = [
      ["꧁", "꧂"],
      ["༺", "༻"],
      ["『", "』"],
      ["【", "】"],
      ["♛", "ツ"],
      ["★", "⚡"],
      ["✿", "ღ"],
      ["»", "«"],
    ];
    const pick = pairs[Math.floor(Math.random() * pairs.length)];
    input.value = trimToMaxChars(pick[0], core, pick[1]);
    updateLqNameState();
    showToast("Đã phối tên chuẩn <= 12 ký tự!");
  }

  // ==========================================================================
  // PART 2: UNICODE BIO FONT CONVERTER
  // ==========================================================================
  function renderBioFonts() {
    const input = document.getElementById("bioFontInput");
    const list = document.getElementById("bioFontList");
    const countEl = document.getElementById("bioFontCount");
    if (!input || !list) return;

    const raw = input.value;
    const sample = raw.trim() ? raw : "";
    if (countEl) countEl.textContent = Array.from(raw).length + " ký tự";

    list.innerHTML = "";
    if (!sample) {
      const hint = document.createElement("p");
      hint.textContent = "Nhập nội dung để tạo kiểu chữ Unicode.";
      list.appendChild(hint);
      return;
    }
    BIO_FONT_STYLES.forEach(function (style) {
      const converted = style.fn(sample);
      const row = document.createElement("div");
      row.className = "vt-font-row";

      const info = document.createElement("div");
      info.className = "vt-font-info";

      const label = document.createElement("span");
      label.className = "vt-font-style-name";
      label.textContent = style.name;

      const out = document.createElement("div");
      out.className = "vt-font-output";
      out.textContent = converted;

      info.appendChild(label);
      info.appendChild(out);

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "vt-btn vt-btn-secondary vt-btn-sm";
      const ic = document.createElement("i");
      ic.className = "fa-solid fa-copy";
      ic.setAttribute("aria-hidden", "true");
      const sp = document.createElement("span");
      sp.textContent = "Copy";
      copyBtn.appendChild(ic);
      copyBtn.appendChild(sp);
      copyBtn.addEventListener("click", function () {
        copyText(converted, "Đã sao chép kiểu " + style.name + "!");
      });

      row.appendChild(info);
      row.appendChild(copyBtn);
      list.appendChild(row);
    });
  }

  // ==========================================================================
  // PART 3: YOUTUBE HD THUMBNAIL DOWNLOADER
  // ==========================================================================
  function setYtError(msg) {
    const alertEl = document.getElementById("ytThumbAlert");
    const resultEl = document.getElementById("ytThumbResult");
    if (resultEl) resultEl.hidden = true;
    if (!alertEl) return;
    if (!msg) {
      alertEl.hidden = true;
      alertEl.textContent = "";
      return;
    }
    alertEl.hidden = false;
    alertEl.innerHTML = "";
    const ic = document.createElement("i");
    ic.className = "fa-solid fa-circle-exclamation";
    ic.setAttribute("aria-hidden", "true");
    const sp = document.createElement("span");
    sp.textContent = msg;
    alertEl.appendChild(ic);
    alertEl.appendChild(sp);
  }

  function renderYtResult(data) {
    const resultEl = document.getElementById("ytThumbResult");
    const heroImg = document.getElementById("ytHeroImg");
    const grid = document.getElementById("ytThumbGrid");
    if (!resultEl || !heroImg || !grid) return;

    setYtError("");
    const thumbs = data.thumbnails || {};
    const primaryUrl = thumbs.maxresdefault || thumbs.hqdefault || "";
    const fallbackUrl = thumbs.hqdefault || thumbs.mqdefault || "";

    if (!/^https:\/\/i\.ytimg\.com\//i.test(primaryUrl)) {
      setYtError("Không có URL ảnh bìa hợp lệ.");
      return;
    }
    heroImg.onload = function () {
      resultEl.hidden = false;
      showToast("Đã tải ảnh xem trước YouTube!");
    };
    heroImg.onerror = function () {
      if (/^https:\/\/i\.ytimg\.com\//i.test(fallbackUrl) && heroImg.src !== fallbackUrl) {
        heroImg.src = fallbackUrl;
      } else {
        setYtError("Không tải được ảnh bìa. Video có thể đã bị xóa, giới hạn hoặc chưa có ảnh.");
      }
    };
    heroImg.src = primaryUrl;
    heroImg.alt = "Ảnh bìa YouTube video " + String(data.video_id || "");

    grid.innerHTML = "";
    const items = Array.isArray(data.items) ? data.items : [];
    items.forEach(function (item) {
      if (!item || !item.url || !/^https:\/\/i\.ytimg\.com\//i.test(item.url)) return;

      const card = document.createElement("article");
      card.className = "vt-yt-card";

      const head = document.createElement("div");
      head.className = "vt-yt-card-head";
      const title = document.createElement("span");
      title.className = "vt-yt-card-title";
      title.textContent = item.label || item.key;
      const badge = document.createElement("span");
      badge.className = "vt-yt-badge";
      badge.textContent = item.badge || "HD";
      head.appendChild(title);
      head.appendChild(badge);

      const img = document.createElement("img");
      img.className = "vt-yt-thumb-mini";
      img.src = item.url;
      img.alt = "Ảnh bìa " + (item.label || "");
      img.loading = "lazy";

      const actions = document.createElement("div");
      actions.className = "vt-yt-actions";

      const openLink = document.createElement("a");
      openLink.href = item.url;
      openLink.target = "_blank";
      openLink.rel = "noopener noreferrer";
      openLink.className = "vt-btn vt-btn-primary vt-btn-sm";
      const openIc = document.createElement("i");
      openIc.className = "fa-solid fa-arrow-up-right-from-square";
      openIc.setAttribute("aria-hidden", "true");
      const openSp = document.createElement("span");
      openSp.textContent = "Mở / Tải ảnh";
      openLink.appendChild(openIc);
      openLink.appendChild(openSp);

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "vt-btn vt-btn-secondary vt-btn-sm";
      const copyIc = document.createElement("i");
      copyIc.className = "fa-solid fa-copy";
      copyIc.setAttribute("aria-hidden", "true");
      const copySp = document.createElement("span");
      copySp.textContent = "Copy link";
      copyBtn.appendChild(copyIc);
      copyBtn.appendChild(copySp);
      copyBtn.addEventListener("click", function () {
        copyText(item.url, "Đã sao chép link ảnh bìa " + (item.label || "") + "!");
      });

      actions.appendChild(openLink);
      actions.appendChild(copyBtn);

      card.appendChild(head);
      card.appendChild(img);
      card.appendChild(actions);
      grid.appendChild(card);
    });

  }

  async function handleYtSubmit(e) {
    e.preventDefault();
    const input = document.getElementById("ytUrlInput");
    const btn = document.getElementById("btnFetchYtThumb");
    if (!input) return;

    const rawUrl = input.value.trim();
    if (!rawUrl) {
      setYtError("Vui lòng dán đường dẫn video YouTube hoặc Shorts.");
      input.focus();
      return;
    }

    setYtError("");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/tools/youtube-thumbnail", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: rawUrl }),
      });
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok || !data.ok) {
        setYtError(data.error || data.msg || "Không thể trích xuất ảnh bìa từ liên kết này.");
        return;
      }
      renderYtResult(data);
    } catch (_) {
      setYtError("Lỗi kết nối máy chủ, vui lòng thử lại sau.");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // ==========================================================================
  // BOOTSTRAP
  // ==========================================================================
  function init() {
    document.querySelectorAll("[data-vt-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        switchToolTab(btn.getAttribute("data-vt-tab"));
      });
    });

    const params = new URLSearchParams(window.location.search);
    const initialTab = params.get("section") || (window.location.hash || "").replace(/^#/, "");
    if (initialTab) switchToolTab(initialTab);

    const lqInput = document.getElementById("lqNameInput");
    if (lqInput) {
      lqInput.addEventListener("input", updateLqNameState);
    }
    const btnCopyLq = document.getElementById("btnCopyLqName");
    if (btnCopyLq) {
      btnCopyLq.addEventListener("click", function () {
        const val = lqInput ? lqInput.value : "";
        if (!analyzeLqName(val).valid) {
          showToast(val ? "Tên chưa hợp lệ. Hãy sửa ký tự hoặc dùng mẫu tối đa 12 ký tự." : "Hãy nhập tên nhân vật trước khi sao chép!");
          if (lqInput) lqInput.focus();
          return;
        }
        copyText(val, "Đã sao chép tên Liên Quân!");
      });
    }
    const btnClearLq = document.getElementById("btnClearLqName");
    if (btnClearLq && lqInput) {
      btnClearLq.addEventListener("click", function () {
        lqInput.value = "";
        lqInput.focus();
        updateLqNameState();
      });
    }
    const btnBlank = document.getElementById("btnInsertBlankSpace");
    if (btnBlank) {
      btnBlank.addEventListener("click", function () {
        insertSymbolAtCursor(INVISIBLE_SPACE);
        showToast("Đã chèn kí tự khoảng trắng ẩn (ㅤ)!");
      });
    }
    const btnRand = document.getElementById("btnLqRandomDecor");
    if (btnRand) {
      btnRand.addEventListener("click", applyRandomDecor);
    }

    const bioInput = document.getElementById("bioFontInput");
    if (bioInput) {
      bioInput.addEventListener("input", renderBioFonts);
    }
    const btnClearBio = document.getElementById("btnClearBioFont");
    if (btnClearBio && bioInput) {
      btnClearBio.addEventListener("click", function () {
        bioInput.value = "";
        bioInput.focus();
        renderBioFonts();
      });
    }

    const ytForm = document.getElementById("ytThumbForm");
    if (ytForm) {
      ytForm.addEventListener("submit", handleYtSubmit);
    }

    renderSymbolCategories();
    updateLqNameState();
    renderBioFonts();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
