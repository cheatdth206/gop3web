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
    const sdRoot = document.getElementById("dthSpeedDialRoot");
    const sdToggle = document.getElementById("btnDthSpeedDialToggle");
    const sdMenu = document.getElementById("dthSpeedDialMenu");
    const sdSupportBtn = document.getElementById("btnSpeedDialHumanSupport");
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

      if (msg.role === "assistant" && !msg.pending) {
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

      const pendingMsg = { role: "assistant", content: "Đang kiểm tra bảng giá thật...", suggestSlug: null, suggestService: null, pending: true };
      const pendingDom = createMessageEl(pendingMsg);
      pendingDom.bubble.classList.add("is-streaming");
      listEl.appendChild(pendingDom.wrap);
      scrollBottom();

      let streamedText = "";
      let finalMeta = null;

      async function fetchWithTimeout(url, opts, timeoutMs) {
        const hasAbort = typeof AbortController === "function";
        const ctrl = hasAbort ? new AbortController() : null;
        const timer = ctrl ? setTimeout(() => {
          try { ctrl.abort(); } catch (_) {}
        }, timeoutMs) : null;
        try {
          const fetchOpts = ctrl ? Object.assign({}, opts, { signal: ctrl.signal }) : opts;
          return await fetch(url, fetchOpts);
        } finally {
          if (timer) clearTimeout(timer);
        }
      }

      async function requestJsonFallback() {
        const jRes = await fetchWithTimeout(
          `${API_ENDPOINT}?format=json`,
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Accept: "application/json",
            },
            body: JSON.stringify({
              message: text,
              history: historySnapshot,
            }),
          },
          7000
        );
        if (!jRes.ok) {
          const errData = await jRes.json().catch(() => ({}));
          const e = new Error(errData.error || "Không thể kết nối trợ lý tư vấn lúc này.");
          e.status = jRes.status;
          throw e;
        }
        const payload = await jRes.json().catch(() => ({}));
        return payload;
      }

      try {
        let shouldFallbackJson = false;
        let sseStatus = 0;
        let sseErrMsg = "";
        try {
          const res = await fetchWithTimeout(
            API_ENDPOINT,
            {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                Accept: "text/event-stream",
              },
              body: JSON.stringify({
                message: text,
                history: historySnapshot,
              }),
            },
            9000
          );
          sseStatus = res.status;

          const ct = (res.headers.get("content-type") || "").toLowerCase();
          if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            sseErrMsg = errData.error || "Không thể kết nối trợ lý tư vấn lúc này.";
            if (res.status === 400 || res.status === 404 || res.status === 429) {
              throw new Error(sseErrMsg);
            }
            shouldFallbackJson = true;
          } else if (ct.includes("text/event-stream") && res.body && typeof res.body.getReader === "function") {
            const reader = res.body.getReader();
            const decoder = new TextDecoder("utf-8");
            let buf = "";
            while (true) {
              let readTimer = null;
              const readPromise = reader.read();
              const timeoutPromise = new Promise((_, reject) => {
                readTimer = setTimeout(() => {
                  try { reader.cancel(); } catch (_) {}
                  reject(new Error("SSE_READ_TIMEOUT"));
                }, 8000);
              });
              let chunk;
              try {
                chunk = await Promise.race([readPromise, timeoutPromise]);
              } finally {
                if (readTimer) clearTimeout(readTimer);
              }
              if (!chunk || chunk.done) break;
              buf += decoder.decode(chunk.value, { stream: true });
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
            if (!finalMeta && !streamedText) {
              shouldFallbackJson = true;
            }
          } else {
            finalMeta = await res.json().catch(() => ({}));
            streamedText = (finalMeta && finalMeta.reply) || "";
            if (!finalMeta || (!finalMeta.reply && !streamedText)) {
              shouldFallbackJson = true;
            }
          }
        } catch (sseErr) {
          if (sseStatus === 400 || sseStatus === 404 || sseStatus === 429) {
            throw sseErr;
          }
          if (!streamedText && !finalMeta) {
            shouldFallbackJson = true;
          }
        }

        if (shouldFallbackJson) {
          try {
            finalMeta = await requestJsonFallback();
            streamedText = (finalMeta && finalMeta.reply) || streamedText;
          } catch (fbErr) {
            if (fbErr && (fbErr.status === 400 || fbErr.status === 404 || fbErr.status === 429)) {
              throw fbErr;
            }
            throw new Error(sseErrMsg || "Phản hồi bảng giá hơi chậm, bạn thử gửi lại hoặc xem trực tiếp bảng giá tại /dich-vu/locket-gold nhé.");
          }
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
        const isAbort = err && err.name === "AbortError";
        const errMsg = {
          role: "assistant",
          content: isAbort
            ? "Kết nối phản hồi quá lâu, bạn bấm gửi lại giúp mình hoặc xem bảng giá trực tiếp trên trang dịch vụ nhé."
            : ((err && err.message) || "Kết nối gián đoạn, bạn thử gửi lại giúp mình nhé."),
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

    function setSpeedDialOpen(open) {
      if (!sdToggle || !sdMenu) return;
      sdMenu.hidden = !open;
      sdToggle.setAttribute("aria-expanded", open ? "true" : "false");
    }

    function openHumanSupport() {
      setSpeedDialOpen(false);
      setOpen(false);
      if (window.DTHAssistant && typeof window.DTHAssistant.open === "function") {
        window.DTHAssistant.open();
        return;
      }
      const launcher = document.getElementById("dthAssistantLauncher");
      if (launcher && typeof launcher.click === "function") {
        launcher.click();
        return;
      }
      const existing = document.querySelector('script[src*="support_assistant.js"]');
      if (existing) {
        existing.addEventListener("load", () => {
          if (window.DTHAssistant && typeof window.DTHAssistant.open === "function") {
            window.DTHAssistant.open();
          }
        }, { once: true });
        return;
      }
      const sc = document.createElement("script");
      sc.src = "/static/js/support_assistant.js";
      sc.async = true;
      sc.addEventListener("load", () => {
        if (window.DTHAssistant && typeof window.DTHAssistant.open === "function") {
          window.DTHAssistant.open();
        }
      }, { once: true });
      sc.addEventListener("error", () => {
        window.open("https://zalo.me/0899195660", "_blank", "noopener,noreferrer");
      }, { once: true });
      document.head.appendChild(sc);
    }

    // Move the existing support/AI launcher rather than adding a second floating control.
    // Keep the dialog attached to the document so it can overlay the full viewport.
    if (sdRoot && sdToggle) {
      const mobileQuery = window.matchMedia("(max-width: 768px)");
      const originalParent = sdRoot.parentElement;
      const syncLauncher = () => {
        const actions = document.querySelector(".site-header .header-actions");
        if (mobileQuery.matches && actions) {
          if (sdRoot.parentElement !== actions) actions.appendChild(sdRoot);
          sdRoot.classList.add("dth-speed-dial--header");
        } else {
          if (originalParent && sdRoot.parentElement !== originalParent) originalParent.insertBefore(sdRoot, originalParent.firstChild);
          sdRoot.classList.remove("dth-speed-dial--header");
        }
        setSpeedDialOpen(false);
      };
      syncLauncher();
      if (mobileQuery.addEventListener) mobileQuery.addEventListener("change", syncLauncher);
      else if (mobileQuery.addListener) mobileQuery.addListener(syncLauncher);
    }
    if (sdToggle && sdMenu) {
      sdToggle.addEventListener("click", (ev) => {
        ev.stopPropagation();
        setSpeedDialOpen(sdMenu.hidden);
      });
    }
    if (sdSupportBtn) {
      sdSupportBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        openHumanSupport();
      });
    }
    fab.addEventListener("click", () => {
      setSpeedDialOpen(false);
      if (window.DTHAssistant && typeof window.DTHAssistant.close === "function") {
        try { window.DTHAssistant.close(); } catch (_) {}
      }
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
    document.addEventListener("click", (ev) => {
      if (sdRoot && sdMenu && !sdMenu.hidden && !sdRoot.contains(ev.target)) {
        setSpeedDialOpen(false);
      }
    });
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      sendPrompt(input.value);
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (sdMenu && !sdMenu.hidden) {
          setSpeedDialOpen(false);
        } else if (!panel.hidden) {
          setOpen(false);
        }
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
