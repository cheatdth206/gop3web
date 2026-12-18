/**
 * DTHub AOV .3105 <-> .zip Bidirectional Crypto & Magic Scanner
 * - Giai nen .3105:
 *   1. Phat hien goi Web AES-GCM (DTH3105\x01) -> giai ma PBKDF2 + AES-GCM qua crypto.subtle.
 *   2. Quet magic bytes PK\x03\x04 (0x50 0x4B 0x03 0x04) sau custom header va xac thuc EOCD PK\x05\x06.
 *   3. Thu giai ma PBKDF2 + AES-GCM voi mat khau nguoi dung cung cap.
 *   4. Neu ma hoa bang khoa rieng cua app iOS khong khop -> bao loi tieng Viet ro rang.
 * - Dong goi .3105:
 *   - Chuan hoa Resources/ truoc khi xuat.
 *   - Che do mac dinh: kem header DTH3105\x00 + goi .zip chuan.
 *   - Che do nang cao: ma hoa PBKDF2 + AES-GCM bang khoa Web rieng (DTH3105\x01).
 */
(function (rootScope) {
  "use strict";

  const MAGIC_WEB_RAW = new Uint8Array([0x44, 0x54, 0x48, 0x33, 0x31, 0x30, 0x35, 0x00]); // DTH3105\x00
  const MAGIC_WEB_AES = new Uint8Array([0x44, 0x54, 0x48, 0x33, 0x31, 0x30, 0x35, 0x01]); // DTH3105\x01
  const DEFAULT_WEB_PASSPHRASE = "DTHUB_AOV_3105_WEB_V1";
  const DEFAULT_PBKDF2_ITERATIONS = 100000;

  const utf8Encoder = new TextEncoder();
  const utf8Decoder = new TextDecoder("utf-8", { fatal: false });

  function getSubtleCrypto() {
    if (rootScope && rootScope.crypto && rootScope.crypto.subtle) {
      return rootScope.crypto;
    }
    if (typeof globalThis !== "undefined" && globalThis.crypto && globalThis.crypto.subtle) {
      return globalThis.crypto;
    }
    if (typeof require === "function") {
      const nodeCrypto = require("crypto");
      if (nodeCrypto && nodeCrypto.webcrypto && nodeCrypto.webcrypto.subtle) {
        return nodeCrypto.webcrypto;
      }
    }
    throw new Error("Trình duyệt không hỗ trợ Web Crypto API (crypto.subtle).");
  }

  function getNormalizer(explicitNormalizer) {
    if (explicitNormalizer) return explicitNormalizer;
    if (rootScope && rootScope.DTHModNormalizer) return rootScope.DTHModNormalizer;
    if (typeof require === "function") return require("./zip_normalizer.js");
    throw new Error("Thiếu module DTHModNormalizer.");
  }

  function getJSZip(explicitJSZip) {
    if (explicitJSZip) return explicitJSZip;
    if (rootScope && typeof rootScope.JSZip === "function") return rootScope.JSZip;
    if (typeof require === "function") return require("../../vendor/jszip.min.js");
    throw new Error("Thiếu thư viện JSZip.");
  }

  async function toUint8ArrayInput(input) {
    if (input instanceof Uint8Array) return input;
    if (input instanceof ArrayBuffer) return new Uint8Array(input);
    if (ArrayBuffer.isView(input)) {
      return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
    }
    if (input && typeof input.arrayBuffer === "function") {
      return new Uint8Array(await input.arrayBuffer());
    }
    throw new Error("Đầu vào tệp không hợp lệ.");
  }

  function startsWithBytes(buf, prefix) {
    if (!buf || buf.byteLength < prefix.byteLength) return false;
    for (let i = 0; i < prefix.byteLength; i += 1) {
      if (buf[i] !== prefix[i]) return false;
    }
    return true;
  }

  function hasZipEndOfCentralDir(bytes, startOffset) {
    const minSearch = Math.max(startOffset || 0, bytes.byteLength - 65560);
    for (let i = bytes.byteLength - 22; i >= minSearch; i -= 1) {
      if (
        bytes[i] === 0x50 &&
        bytes[i + 1] === 0x4b &&
        bytes[i + 2] === 0x05 &&
        bytes[i + 3] === 0x06
      ) {
        return true;
      }
    }
    return false;
  }

  function findValidZipOffset(bytes) {
    if (!bytes || bytes.byteLength < 30) return -1;
    for (let i = 0; i <= bytes.byteLength - 30; i += 1) {
      if (
        bytes[i] === 0x50 &&
        bytes[i + 1] === 0x4b &&
        bytes[i + 2] === 0x03 &&
        bytes[i + 3] === 0x04
      ) {
        const versionNeeded = bytes[i + 4] | (bytes[i + 5] << 8);
        const method = bytes[i + 8] | (bytes[i + 9] << 8);
        const nameLen = bytes[i + 26] | (bytes[i + 27] << 8);
        const extraLen = bytes[i + 28] | (bytes[i + 29] << 8);
        const plausibleHeader =
          versionNeeded > 0 &&
          versionNeeded <= 100 &&
          (method === 0 || method === 8 || method === 9 || method === 14 || method === 99) &&
          nameLen > 0 &&
          nameLen <= 512 &&
          i + 30 + nameLen + extraLen <= bytes.byteLength;
        if (plausibleHeader && hasZipEndOfCentralDir(bytes, i)) {
          return i;
        }
      }
    }
    return -1;
  }

  async function deriveAesGcmKey(cryptoObj, passphrase, saltBytes, iterations, usages) {
    const secretText = String(passphrase || "").trim() || DEFAULT_WEB_PASSPHRASE;
    const baseKey = await cryptoObj.subtle.importKey(
      "raw",
      utf8Encoder.encode(secretText),
      { name: "PBKDF2" },
      false,
      ["deriveKey"]
    );
    return cryptoObj.subtle.deriveKey(
      {
        name: "PBKDF2",
        salt: saltBytes,
        iterations: iterations || DEFAULT_PBKDF2_ITERATIONS,
        hash: "SHA-256",
      },
      baseKey,
      { name: "AES-GCM", length: 256 },
      false,
      usages
    );
  }

  function decodeBase64ToBytes(b64) {
    const clean = String(b64 || "").trim();
    if (typeof atob === "function") {
      const bin = atob(clean);
      const out = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
      return out;
    }
    if (typeof Buffer !== "undefined") {
      return new Uint8Array(Buffer.from(clean, "base64"));
    }
    throw new Error("Không thể giải mã base64.");
  }

  async function tryAesDecrypt(cryptoObj, ciphertext, iv, salt, iterations, passphrase) {
    const key = await deriveAesGcmKey(cryptoObj, passphrase, salt, iterations, ["decrypt"]);
    const plainBuf = await cryptoObj.subtle.decrypt(
      { name: "AES-GCM", iv: iv },
      key,
      ciphertext
    );
    return new Uint8Array(plainBuf);
  }

  async function decryptWebAes3105(bytes, passphrase) {
    if (bytes.byteLength < 8 + 4 + 16 + 12 + 17) {
      throw new Error("Gói .3105 mã hoá bị cắt ngắn hoặc thiếu dữ liệu.");
    }
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const iterations = view.getUint32(8, false);
    if (iterations < 1000 || iterations > 5000000) {
      throw new Error("Header PBKDF2 của tệp .3105 không hợp lệ.");
    }
    const salt = bytes.subarray(12, 28);
    const iv = bytes.subarray(28, 40);
    const ciphertext = bytes.subarray(40);
    const cryptoObj = getSubtleCrypto();

    try {
      return await tryAesDecrypt(cryptoObj, ciphertext, iv, salt, iterations, passphrase);
    } catch (_) {
      if (String(passphrase || "").trim()) {
        throw new Error(
          "Giải mã .3105 thất bại: mật khẩu giải mã không đúng hoặc gói bị sửa đổi."
        );
      }
      throw new Error(
        "Gói .3105 này có đặt mật khẩu bảo vệ riêng. Vui lòng nhập đúng mật khẩu giải mã để mở khoá."
      );
    }
  }

  async function tryGenericEncrypted3105(bytes, passphrase) {
    const cryptoObj = getSubtleCrypto();
    const candidates = [];

    // Candidate 1: JSON envelope {"salt":..., "iv":..., "ct":..., "iter":...}
    if (bytes.byteLength > 20 && bytes[0] === 0x7b) {
      try {
        const parsed = JSON.parse(utf8Decoder.decode(bytes));
        const saltRaw = parsed.salt || parsed.s;
        const ivRaw = parsed.iv || parsed.nonce;
        const ctRaw = parsed.ct || parsed.ciphertext || parsed.data;
        if (saltRaw && ivRaw && ctRaw) {
          candidates.push({
            salt: decodeBase64ToBytes(saltRaw),
            iv: decodeBase64ToBytes(ivRaw),
            ct: decodeBase64ToBytes(ctRaw),
            iter: Number(parsed.iter || parsed.iterations) || DEFAULT_PBKDF2_ITERATIONS,
          });
        }
      } catch (_) {}
    }

    // Candidate 2: 4-byte ASCII "3105" header + 16B salt + 12B iv + ciphertext
    if (
      bytes.byteLength > 4 + 16 + 12 + 16 &&
      bytes[0] === 0x33 && bytes[1] === 0x31 && bytes[2] === 0x30 && bytes[3] === 0x35
    ) {
      candidates.push({
        salt: bytes.subarray(4, 20),
        iv: bytes.subarray(20, 32),
        ct: bytes.subarray(32),
        iter: DEFAULT_PBKDF2_ITERATIONS,
      });
    }

    // Candidate 3: raw [16B salt][12B iv][ciphertext]
    if (bytes.byteLength > 16 + 12 + 16) {
      candidates.push({
        salt: bytes.subarray(0, 16),
        iv: bytes.subarray(16, 28),
        ct: bytes.subarray(28),
        iter: DEFAULT_PBKDF2_ITERATIONS,
      });
    }

    for (let i = 0; i < candidates.length; i += 1) {
      const c = candidates[i];
      try {
        const plain = await tryAesDecrypt(cryptoObj, c.ct, c.iv, c.salt, c.iter, passphrase);
        const zipOffset = findValidZipOffset(plain);
        if (zipOffset >= 0) {
          return plain.subarray(zipOffset);
        }
      } catch (_) {}
    }
    return null;
  }

  async function unpack3105ToZip(input, passphrase, options) {
    const opts = options || {};
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;
    const normalizer = getNormalizer(opts.normalizer);
    const JSZipCtor = getJSZip(opts.JSZip);

    if (onProgress) onProgress(5, "Đang đọc dữ liệu tệp .3105...");
    const bytes = await toUint8ArrayInput(input);

    let zipPayload = null;
    let sourceMode = "header-strip";

    if (startsWithBytes(bytes, MAGIC_WEB_AES)) {
      if (onProgress) onProgress(22, "Đang giải mã AES-GCM + PBKDF2...");
      zipPayload = await decryptWebAes3105(bytes, passphrase);
      sourceMode = "web-aes-gcm";
    } else {
      const offset = findValidZipOffset(bytes);
      if (offset >= 0) {
        if (onProgress) onProgress(25, "Đã phát hiện chữ ký ZIP tại byte " + offset + "...");
        zipPayload = bytes.subarray(offset);
        sourceMode = offset === 0 ? "plain-zip" : "custom-header-strip";
      } else {
        if (onProgress) onProgress(25, "Đang thử giải mã gói AES-GCM + PBKDF2...");
        zipPayload = await tryGenericEncrypted3105(bytes, passphrase);
        sourceMode = "aes-gcm-generic";
      }
    }

    if (!zipPayload) {
      throw new Error(
        "Không giải nén được tệp .3105: gói này sử dụng khoá mã hoá AES-GCM riêng của ứng dụng iOS hoặc không khớp mật khẩu giải mã."
      );
    }

    const validOffset = findValidZipOffset(zipPayload);
    if (validOffset < 0) {
      throw new Error(
        "Dữ liệu sau giải mã không chứa cấu trúc gói ZIP hợp lệ (thiếu magic bytes PK\\x03\\x04)."
      );
    }
    const cleanZipBytes = validOffset === 0 ? zipPayload : zipPayload.subarray(validOffset);

    if (onProgress) onProgress(42, "Đang chuẩn hoá cấu trúc về Resources/...");
    const norm = await normalizer.normalizeZipArchive(cleanZipBytes, {
      JSZip: JSZipCtor,
      onProgress: onProgress,
    });
    const outputZipBytes = await norm.toUint8Array(onProgress);

    return {
      outputBytes: outputZipBytes,
      mode: sourceMode,
      mappings: norm.mappings,
      skippedJunk: norm.skippedJunk,
      stats: norm.stats,
    };
  }

  async function packZipTo3105(input, options) {
    const opts = options || {};
    const useWebAesGcm = Boolean(opts.useWebAesGcm);
    const passphrase = String(opts.passphrase || "").trim();
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;
    const normalizer = getNormalizer(opts.normalizer);
    const JSZipCtor = getJSZip(opts.JSZip);

    if (onProgress) onProgress(10, "Đang chuẩn hoá gói .zip về Resources/...");
    const norm = await normalizer.normalizeZipArchive(input, {
      JSZip: JSZipCtor,
      onProgress: onProgress,
    });
    const normalizedZipBytes = await norm.toUint8Array(onProgress);

    if (!useWebAesGcm) {
      const outputBytes = new Uint8Array(MAGIC_WEB_RAW.byteLength + normalizedZipBytes.byteLength);
      outputBytes.set(MAGIC_WEB_RAW, 0);
      outputBytes.set(normalizedZipBytes, MAGIC_WEB_RAW.byteLength);
      if (onProgress) onProgress(100, "Đã đóng gói .3105 tiêu chuẩn.");
      return {
        outputBytes: outputBytes,
        normalizedZipBytes: normalizedZipBytes,
        mode: "standard-wrapper",
        mappings: norm.mappings,
        skippedJunk: norm.skippedJunk,
        stats: norm.stats,
      };
    }

    if (onProgress) onProgress(85, "Đang mã hoá PBKDF2 + AES-GCM (256-bit)...");
    const cryptoObj = getSubtleCrypto();
    const salt = new Uint8Array(16);
    const iv = new Uint8Array(12);
    cryptoObj.getRandomValues(salt);
    cryptoObj.getRandomValues(iv);

    const key = await deriveAesGcmKey(
      cryptoObj,
      passphrase,
      salt,
      DEFAULT_PBKDF2_ITERATIONS,
      ["encrypt"]
    );
    const cipherBuf = await cryptoObj.subtle.encrypt(
      { name: "AES-GCM", iv: iv },
      key,
      normalizedZipBytes
    );
    const cipherBytes = new Uint8Array(cipherBuf);

    // Layout: [8B MAGIC_WEB_AES][4B BE iterations][16B salt][12B iv][ciphertext+tag]
    const outputBytes = new Uint8Array(8 + 4 + 16 + 12 + cipherBytes.byteLength);
    outputBytes.set(MAGIC_WEB_AES, 0);
    new DataView(outputBytes.buffer).setUint32(8, DEFAULT_PBKDF2_ITERATIONS, false);
    outputBytes.set(salt, 12);
    outputBytes.set(iv, 28);
    outputBytes.set(cipherBytes, 40);

    if (onProgress) onProgress(100, "Đã đóng gói .3105 mã hoá AES-GCM.");
    return {
      outputBytes: outputBytes,
      normalizedZipBytes: normalizedZipBytes,
      mode: "web-aes-gcm",
      mappings: norm.mappings,
      skippedJunk: norm.skippedJunk,
      stats: norm.stats,
    };
  }

  const exported = {
    MAGIC_WEB_RAW: MAGIC_WEB_RAW,
    MAGIC_WEB_AES: MAGIC_WEB_AES,
    DEFAULT_WEB_PASSPHRASE: DEFAULT_WEB_PASSPHRASE,
    findValidZipOffset: findValidZipOffset,
    unpack3105ToZip: unpack3105ToZip,
    packZipTo3105: packZipTo3105,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
  }
  if (rootScope) {
    rootScope.DTHModCrypto3105 = exported;
  }
})(typeof window !== "undefined" ? window : globalThis);
