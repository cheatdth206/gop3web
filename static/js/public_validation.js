// Shared public-facing input format validation. Checkout also enforces its junk-number policy.
(function (global) {
  "use strict";
  const PHONE_MESSAGE = "Vui lòng nhập đúng SĐT Zalo 10 chữ số (đầu 03, 05, 07, 08, 09), hoặc định dạng +84 tương ứng.";
  function normalizeVietnamMobile(raw) {
    if (typeof raw !== "string" || raw.trim().length > 32) return "";
    let value = raw.trim().replace(/[\s.\-()]+/g, "");
    if (value.startsWith("+84")) value = "0" + value.slice(3);
    else if (value.startsWith("84") && value.length === 11) value = "0" + value.slice(2);
    return /^0[35789]\d{8}$/.test(value) ? value : "";
  }
  function isVietnamMobile(raw, options = {}) {
    const value = normalizeVietnamMobile(raw);
    if (!value) return false;
    if (options.rejectJunk) {
      if (["0000000000", "0123456789", "0987654321"].includes(value)) return false;
      if (new Set(value.slice(1)).size === 1) return false;
    }
    return true;
  }

  // Formats issued by utils.generate_order_id(), the giftcode redeem route and the cart checkout.
  const ORDER_CODE_RE = /^(?:(?:CS|HL|LK|TT|PR)[A-Z0-9]{6}|GC[0-9A-F]{8}|CART[A-Z0-9]{6}(?:-\d+)?)$/;
  // Returns null when `raw` cannot be an order code. `certain` is false for text that only
  // happens to fit the format ("csgo2024", "ttlive99"): offer the lookup, do not jump to it.
  function parseOrderCode(raw) {
    const text = String(raw || "").trim().replace(/^#/, "");
    const code = text.toUpperCase();
    if (!ORDER_CODE_RE.test(code)) return null;
    const typedAsCode = text === code || String(raw).trim().startsWith("#");
    return { code, certain: code.startsWith("CART") || (typedAsCode && /\d/.test(code)) };
  }


  global.DTHPublicValidation = Object.freeze({ normalizeVietnamMobile, isVietnamMobile, PHONE_MESSAGE, parseOrderCode });
})(window);
