(() => {
  "use strict";

  const STORAGE_KEY = "dth:ai-consult-history-v1";
  const MAX_MESSAGES = 20;
  const API_ENDPOINT = "/api/ai/consult";

  function loadHistory() {
    try {
      const raw = window.sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      return parsed
        .filter((m) => m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string")
        .slice(-MAX_MESSAGES);
    } catch (_) {
      return [];
    }
  }

  function saveHistory(messages) {
    const trimmed = Array.isArray(messages) ? messages.slice(-MAX_MESSAGES) : [];
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
    } catch (_) {}
    return trimmed;
  }

  async function copyText(text, btn) {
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
        }, 1600);
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  function parseSseFrames(buffer, onEvent) {
    const blocks = buffer.split(/\r?\n\r?\n/);
    const remainder = blocks.pop() || "";
    for (let i = 0; i < blocks.length; i += 1) {
      const block = blocks[i].trim();
      if (!block) continue;
      let evName = "message";
      const dataLines = [];
      const lines = block.split(/\r?\n/);
      for (let j = 0; j < lines.length; j += 1) {
        const line = lines[j];
        if (line.startsWith("event:")) {
          evName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      const dataStr = dataLines.join("\n");
      let payload = null;
      try {
        payload = dataStr ? JSON.parse(dataStr) : {};
      } catch (_) {
        payload = { raw: dataStr };
      }
      onEvent(evName, payload);
    }
    return remainder;
  }

  function initAiConsult() {
    const root = document.getElementById("dthAiConsultRoot");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const fab = document.getElementById("btnOpenAiConsult");
    const panel = document.getElementById("aiConsultPanel");
    const closeBtn = document.getElementById("btnCloseAiConsult");
    const clearBtn = document.getElementById("btnClearAiConsult");
    const listEl = document.getElementById("aiConsultMessages");
    const startersEl = document.getElementById("aiConsultStarters");
    const form = document.getElementById("aiConsultForm");
    const input = document.getElementById("aiConsultInput");
    const sendBtn = document.getElementById("btnSendAiConsult");

    if (!fab || !panel || !listEl || !form || !input) return;

    let messages = loadHistory();
    let isStreaming = false;

    function scrollBottom() {
      listEl.scrollTop = listEl.scrollHeight;
    }

    function createMessageEl(msg) {
      const wrap = document.createElement("div");
      wrap.className = `dth-ai-msg dth-ai-msg--${msg.role}`;

      const bubble = document.createElement("div");
      bubble.className = "dth-ai-bubble";
      bubble.textContent = msg.content || "";
      wrap.appendChild(bubble);

      if (msg.role === "assistant") {
        const actions = document.createElement("div");
        actions.className = "dth-ai-msg-actions";

        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "dth-ai-copy-btn";
        copyBtn.setAttribute("data-ai-copy-btn", "1");
        copyBtn.setAttribute("aria-label", "Sao chép câu trả lời");
        copyBtn.textContent = "Sao chép";
        copyBtn.addEventListener("click", () => {
          copyText(bubble.textContent || "", copyBtn);
        });
        actions.appendChild(copyBtn);

        if (msg.suggestSlug) {
          const orderLink = document.createElement("a");
          orderLink.className = "dth-ai-order-cta";
          orderLink.setAttribute("data-ai-order-slug", msg.suggestSlug);
          const targetHref =
            (msg.suggestService && msg.suggestService.order_url) || `/dat-hang/${encodeURIComponent(msg.suggestSlug)}`;
          orderLink.href = targetHref + (targetHref.includes("?") ? "&src=ai" : "?src=ai");
          orderLink.textContent =
            msg.suggestService && msg.suggestService.name
              ? `Đặt gói này (${msg.suggestService.name})`
              : "Đặt gói này";
          actions.appendChild(orderLink);
        }

        wrap.appendChild(actions);
      }

      return { wrap, bubble };
    }

    function renderAllMessages() {
      listEl.querySelectorAll(".dth-ai-msg").forEach((node) => node.remove());
      if (startersEl) {
        startersEl.hidden = messages.length > 0;
      }
      messages.forEach((m) => {
        const { wrap } = createMessageEl(m);
        listEl.appendChild(wrap);
      });
      scrollBottom();
    }

    function setOpen(open) {
      panel.hidden = !open;
      fab.setAttribute("aria-expanded", open ? "true" : "false");
      document.documentElement.classList.toggle("dth-ai-open", Boolean(open));
      if (open) {
        renderAllMessages();
        setTimeout(() => input.focus(), 40);
      }
    }

    async function sendPrompt(rawText) {
      const text = String(rawText || "").trim();
      if (!text || isStreaming) return;

      isStreaming = true;
      if (sendBtn) sendBtn.disabled = true;
      input.value = "";

      const historySnapshot = messages.slice(-MAX_MESSAGES).map((m) => ({
        role: m.role,
        content: m.content,
      }));

      messages = saveHistory([...messages, { role: "user", content: text }]);
      if (startersEl) startersEl.hidden = true;
      listEl.appendChild(createMessageEl({ role: "user", content: text }).wrap);

      const pendingMsg = { role: "assistant", content: "Đang kiểm tra bảng giá thật...", suggestSlug: null, suggestService: null };
      const pendingDom = createMessageEl(pendingMsg);
      pendingDom.bubble.classList.add("is-streaming");
      listEl.appendChild(pendingDom.wrap);
      scrollBottom();

      let streamedText = "";
      let finalMeta = null;

      try {
        const res = await fetch(API_ENDPOINT, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream",
          },
          body: JSON.stringify({
            message: text,
            history: historySnapshot,
          }),
        });

        const ct = (res.headers.get("content-type") || "").toLowerCase();
        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          throw new Error(errData.error || "Không thể kết nối trợ lý tư vấn lúc này.");
        }

        if (ct.includes("text/event-stream") && res.body && typeof res.body.getReader === "function") {
          const reader = res.body.getReader();
          const decoder = new TextDecoder("utf-8");
          let buf = "";
          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buf += decoder.decode(value, { stream: true });
            buf = parseSseFrames(buf, (evName, payload) => {
              if (evName === "delta" && payload && typeof payload.delta === "string") {
                streamedText += payload.delta;
                pendingDom.bubble.textContent = streamedText;
                scrollBottom();
              } else if (evName === "meta" && payload) {
                finalMeta = payload;
              }
            });
          }
        } else {
          finalMeta = await res.json();
          streamedText = (finalMeta && finalMeta.reply) || "";
        }

        const assistantEntry = {
          role: "assistant",
          content: (finalMeta && finalMeta.reply) || streamedText || "Mình chưa nhận được phản hồi rõ ràng, bạn thử hỏi lại nhé.",
          suggestSlug: (finalMeta && finalMeta.suggestSlug) || null,
          suggestService: (finalMeta && finalMeta.suggestService) || null,
        };
        messages = saveHistory([...messages, assistantEntry]);
        pendingDom.wrap.replaceWith(createMessageEl(assistantEntry).wrap);
        scrollBottom();
      } catch (err) {
        const errMsg = {
          role: "assistant",
          content: (err && err.message) || "Kết nối gián đoạn, bạn thử gửi lại giúp mình nhé.",
          suggestSlug: null,
          suggestService: null,
        };
        messages = saveHistory([...messages, errMsg]);
        pendingDom.wrap.replaceWith(createMessageEl(errMsg).wrap);
        scrollBottom();
      } finally {
        isStreaming = false;
        if (sendBtn) sendBtn.disabled = false;
        input.focus();
      }
    }

    fab.addEventListener("click", () => {
      setOpen(panel.hidden);
    });
    if (closeBtn) {
      closeBtn.addEventListener("click", () => setOpen(false));
    }
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        messages = saveHistory([]);
        renderAllMessages();
      });
    }
    root.addEventListener("click", (ev) => {
      const starter = ev.target && ev.target.closest ? ev.target.closest("[data-ai-starter]") : null;
      if (starter) {
        sendPrompt(starter.getAttribute("data-ai-starter") || starter.textContent || "");
      }
    });
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      sendPrompt(input.value);
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !panel.hidden) {
        setOpen(false);
      }
    });

    window.DTHAiConsult = {
      STORAGE_KEY,
      MAX_MESSAGES,
      loadHistory,
      saveHistory,
      parseSseFrames,
      open: () => setOpen(true),
      close: () => setOpen(false),
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAiConsult, { once: true });
  } else {
    initAiConsult();
  }
})();
