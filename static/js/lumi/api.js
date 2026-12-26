/* Calls to /api/lumi. Every write carries an operation key, so sending it again never charges twice. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const pause = (ms) => new Promise((resolve) => root.setTimeout(resolve, ms));

  class ApiError extends Error {
    constructor(code, message, data = {}) {
      super(message);
      this.code = code;
      this.data = data;
      this.offline = code === "offline";
    }
  }

  function newKey() {
    const bytes = root.crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  /** ``session()`` returns the signed Telegram data. It goes into one header and nowhere else. */
  function createApi(session) {
    const unanswered = new Map();  // request -> operation key, for writes whose answer never arrived

    async function call(path, body, seconds = 10) {
      const abort = new AbortController();
      // Counted second by second: while a slow phone is busy drawing, the answer may have arrived but cannot be read yet.
      let left = seconds;
      const timer = root.setInterval(() => { left -= 1; if (left <= 0) abort.abort(); }, 1000);
      let data = null;
      try {
        const response = await root.fetch(path, {
          method: body ? "POST" : "GET",
          headers: { Authorization: `tma ${session()}`, ...(body ? { "Content-Type": "application/json" } : {}) },
          body: body ? JSON.stringify(body) : undefined,
          cache: "no-store", credentials: "omit", signal: abort.signal,
        });
        data = await response.json();
      } catch (error) {
        throw new ApiError("offline", "Mất kết nối với máy chủ. Kiểm tra mạng rồi thử lại nhé.");
      } finally {
        root.clearInterval(timer);
      }
      if (!data || data.ok !== true) {
        throw new ApiError((data && data.code) || "unavailable", (data && data.message) || "Máy chủ chưa sẵn sàng. Thử lại sau ít phút nhé.", data || {});
      }
      return data;
    }

    /** Send one write until its outcome is known. A lost answer is looked up before it is sent again. */
    async function act(path, body = {}, op = "") {
      const request = path + JSON.stringify(body);
      const key = op || unanswered.get(request) || newKey();
      const chat = path === "/api/lumi/chat";
      for (let attempt = 0; ; attempt++) {
        try {
          const answer = await call(path, { ...body, op: key }, chat ? 16 : 10);
          unanswered.delete(request);
          return answer;
        } catch (error) {
          error.op = key;
          const again = error.offline || error.code === "busy";
          if (!again) unanswered.delete(request);
          else if (!chat) unanswered.set(request, key);
          if (!again || attempt >= 2) throw error;
          await pause(500 * Math.pow(2, attempt));
          if (chat) continue;
          const known = await find(key).catch(() => null);
          if (known) { unanswered.delete(request); return known; }
        }
      }
    }

    async function find(key) {
      const { found, result, state } = await call(`/api/lumi/operation/${key}`);
      return found ? { ...result, state, replayed: true } : null;
    }

    return {
      get: (path) => call(path),
      act, newKey,
      open: () => call("/api/lumi/open", {}, 14),
      sync: () => call("/api/lumi/sync", {}, 14),
      seen: (what) => call("/api/lumi/seen", what),
      /** After a lost connection: which writes did arrive? Forget them, so a new tap is a new operation. */
      async settle() {
        const done = [];
        for (const [request, key] of [...unanswered]) {
          const known = await find(key);
          unanswered.delete(request);
          if (known) done.push(known);
        }
        return done;
      },
    };
  }

  Object.assign(LUMI, { createApi, ApiError });
})(typeof window === "undefined" ? globalThis : window);
