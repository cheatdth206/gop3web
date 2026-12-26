/* What LUMI says by itself (no AI, no cost) and the bubble that types it. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  // [line, emotion]. {name} is the nickname. LUMI says "mình", stays short, never begs and never sells.
  const LINES = {
    hello: [["{name} ơi, mình là LUMI nè! Từ nay mình ở đây với cậu nha.", "joy"]],
    morning: [["Chào buổi sáng, {name}! Hôm nay mình có nhiều sao lắm.", "joy"], ["{name} dậy rồi hả? Mình vừa tập bay một vòng xong.", "wink"]],
    noon: [["{name} ăn trưa chưa? Mình đang canh ba vệ tinh đây.", "wink"], ["Trưa rồi, {name} nghỉ mắt chút nha.", "love"]],
    evening: [["{name} về rồi! Kể mình nghe hôm nay sao rồi?", "joy"], ["Buổi tối mát ghê. Mình với {name} chơi chút nha?", "wink"]],
    late: [["Khuya rồi đó {name}. Mình ngồi đây với cậu một lát nhé.", "love"], ["Sao đêm nay sáng ghê, {name} thấy không?", "wink"]],
    energetic: [["Mình đang sung lắm {name}! Bắt vệ tinh không?", "battle"], ["Pin đầy, bụng no, có {name} nữa là đủ bộ!", "proud"]],
    hungry: [["Bụng mình vừa kêu một tiếng nhỏ xíu à.", "hungry"], ["Mình đang tưởng tượng ra một ly sữa sao…", "hungry"]],
    sleepy: [["Mí mắt mình nặng như sao băng luôn á.", "sleepy"], ["Mình ngáp cái thứ ba rồi nè… oáp.", "sleepy"]],
    lonely: [["{name} tới rồi! Xoa đầu mình một cái nha?", "love"], ["Mình để dành cho {name} một cái ôm đó.", "love"]],
    dirty: [["Mình lấm lem quá, {name} tắm cho mình nha?", "hungry"], ["Ui, lông mình rối hết rồi nè.", "wink"]],
    groom: [["Ôi đã quá, chải thêm chút nữa nha!", "love"], ["Lông mình mượt như sao băng rồi.", "proud"]],
    evolve: [["{name} nhìn nè, mình tiến hóa rồi!", "proud"], ["Hình dạng mới! Cảm ơn {name} đã nuôi mình.", "love"]],
    asleep: [["Khò… {name}… sao rơi kìa…", "sleepy"], ["Zzz… kẹo… bay kìa…", "sleepy"], ["Ưm… năm phút nữa thôi…", "sleepy"]],
    pet: [["Hihi, đúng chỗ đó luôn!", "love"], ["Tay {name} ấm ghê.", "love"], ["Mình tan chảy như mochi rồi nè.", "joy"]],
    poke_belly: [["Á, nhột!", "joy"], ["Bụng mình là mochi thật đó.", "wink"]],
    poke_badge: [["Huy hiệu D. của mình đó, sáng chưa?", "proud"], ["Mỗi đơn của {name} là một ngôi sao trong này nè.", "proud"]],
    poke_engine: [["Ấy, động cơ 24/7 của mình đó!", "battle"], ["Phía sau mình cũng ngầu ha?", "proud"]],
    poke_head: [["Vương miện đừng rơi nha!", "wink"], ["Mình nghe nhạc nè, {name} nghe chung không?", "joy"]],
    poke_body: [["Boing!", "joy"], ["Mình nảy cao hơn hôm qua đó.", "proud"]],
    feed: [["Măm măm! Ngon xỉu.", "joy"], ["No rồi, cảm ơn {name} nha!", "love"]],
    fire: [["Nóng hừng hực! Vào trận thôi {name}!", "battle"]],
    battery: [["Tít! Sạc đầy trong một nốt nhạc.", "wink"]],
    bathe: [["Thơm phức! {name} ngửi thử coi.", "joy"], ["Lấp lánh như mới ra lò luôn!", "proud"]],
    sleep: [["Chúc {name} ngủ ngon. Mình canh sao cho.", "sleepy"]],
    wake: [["Oáp… mình dậy rồi nè {name}!", "joy"], ["Mình vừa mơ thấy {name} đó.", "love"]],
    orders: [["Đơn của {name} hóa thành sao rồi! Lấp lánh ghê.", "joy"]],
    level: [["Mình lên cấp rồi! Nhờ có {name} đó.", "proud"]],
    game_great: [["{name} nhanh tay quá trời!", "battle"], ["Vệ tinh nào cũng không thoát nổi!", "proud"]],
    game_fine: [["Chơi vui ghê! Lát mình làm ván nữa nha.", "joy"]],
    dress: [["Hợp với mình không {name}?", "proud"], ["Mình xoay một vòng cho {name} coi nè.", "wink"]],
    fight: [["Vào trận thôi {name}, tin mình nha!", "battle"], ["Hào quang bật sáng, mình sẵn sàng!", "battle"]],
    victory: [["Thắng rồi! {name} chỉ huy đỉnh quá!", "proud"], ["Mình đánh đẹp không {name}?", "joy"]],
    defeat: [["Hụt mất rồi… Mình rèn thêm rồi quay lại nha.", "hungry"], ["Không sao, lần sau mình bắt trúng nhịp hơn.", "wink"]],
    forge: [["Vũ khí của mình sáng hơn rồi nè!", "proud"]],
    egg: [["Trứng nứt rồi, {name} nhìn kìa!", "joy"]],
    chest: [["Mình gom được nhiều đồ lắm nè {name}!", "proud"]],
    rename: [["{name}… nghe thích ghê. Mình nhớ rồi!", "love"]],
  };

  const recent = [];
  /** A line of this kind that was not said lately. */
  function pickLine(kind, name) {
    const list = LINES[kind];
    const fresh = list.filter(([text]) => !recent.includes(text));
    const [text, emotion] = (fresh.length ? fresh : list)[Math.floor(Math.random() * (fresh.length || list.length))];
    recent.push(text);
    if (recent.length > 12) recent.shift();
    return { text: text.replace(/\{name\}/g, name), emotion };
  }

  function greetingKind(state) {
    if (state.mood !== "calm") return state.mood;
    const hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date()).slice(0, 2));
    return hour < 5 ? "late" : hour < 11 ? "morning" : hour < 15 ? "noon" : hour < 22 ? "evening" : "late";
  }

  /** Split into what a reader sees as one character: "ế", "👨‍👩‍👧" and "🇻🇳" stay whole. */
  function clusters(text) {
    const clean = text.normalize("NFC");
    if (root.Intl && Intl.Segmenter) return Array.from(new Intl.Segmenter("vi", { granularity: "grapheme" }).segment(clean), (part) => part.segment);
    return clean.match(/\p{RI}\p{RI}|.(?:[\p{M}\u200d\ufe0f\u{1f3fb}-\u{1f3ff}]|(?<=\u200d).)*/gsu) || [];
  }

  /** Long answers are spoken a few lines at a time, so the bubble never grows over LUMI. */
  function pagesOf(text, size = 110) {
    const pages = [];
    for (const sentence of text.match(/[^.!?…]+[.!?…]*[\s"”)]*|[.!?…]+/g) || [text]) {
      for (const word of sentence.length > size ? sentence.split(/(?<=\s)/) : [sentence]) {
        const last = pages.length - 1;
        if (last >= 0 && (pages[last] + word).trimEnd().length <= size) pages[last] += word; else pages.push(word);
      }
    }
    return pages.map((page) => page.trim()).filter(Boolean);
  }

  /** ``box`` is the bubble, ``live`` a hidden region that screen readers announce once per line. */
  function createBubble(box, live, { onStart, onTick, onEnd, onLayout, still }) {
    const words = box.querySelector("[data-words]");
    let timer = 0, letters = [], shown = 0, last = null, hold = 0, pages = [], emotion = "";

    const later = (run, ms) => { root.clearTimeout(timer); timer = root.setTimeout(run, ms); };

    function finish() {
      words.textContent = letters.join("");
      shown = letters.length;
      if (last) { const done = last; last = null; onEnd(done); }
      box.dataset.more = String(pages.length > 0);
      later(pages.length ? turnPage : hide, hold);
    }

    function hide() {
      root.clearTimeout(timer);
      if (last) { last = null; onEnd(null); }
      pages = [];
      box.dataset.open = "false";
      onLayout();
    }

    function type() {
      const letter = letters[shown++];
      words.textContent += letter;
      if (shown >= letters.length) { finish(); return; }
      if (/[\p{L}\p{N}]/u.test(letter)) onTick(shown);
      later(type, /[.!?…]/.test(letter) ? 240 : /[,;:]/.test(letter) ? 130 : 30);
    }

    function turnPage() {
      const text = pages.shift();
      letters = clusters(text);
      shown = 0;
      last = { text, emotion };
      hold = 1700 + letters.length * 42;
      // The box takes its final size first, so nothing moves while the words arrive.
      box.style.minWidth = box.style.minHeight = "";
      words.textContent = text;
      box.dataset.open = "true";
      box.dataset.more = "false";
      box.style.minWidth = `min(${box.offsetWidth}px, 100% - 40px)`;
      box.style.minHeight = `${box.offsetHeight}px`;
      onLayout();
      onStart(last, letters.length * 0.036 + 0.2);
      words.textContent = "";
      if (still()) finish(); else later(type, 60);
    }

    box.addEventListener("click", () => { if (last) finish(); else if (pages.length) turnPage(); else hide(); });

    return {
      say(line) {
        pages = pagesOf(line.text);
        emotion = line.emotion;
        live.textContent = line.text;
        turnPage();
      },
      hide,
      get talking() { return Boolean(last); },
      get open() { return box.dataset.open === "true"; },
      dispose() { root.clearTimeout(timer); },
    };
  }

  Object.assign(LUMI, { LINES, pickLine, greetingKind, clusters, pagesOf, createBubble });
})(typeof window === "undefined" ? globalThis : window);
