/**
 * DTHub AOV .3105 <-> .zip Engine (Chuan that iOS 3105PATCH\0 schemaVersion 9)
 *
 * Cau truc nhi phan that (da doi chieu truc tiep voi file mau hop le tren app 3105 iOS):
 *   [0..9]   Magic 10 byte: "3105PATCH\x00"
 *   [10..]   Outer Apple Binary Plist (bplist00):
 *              - schemaVersion: 9
 *              - packageID: UUID v4 in hoa
 *              - isPasswordProtected: Bool
 *              - (neu false) publicContentKey: Data(32)
 *              - (neu true)  kdfSalt: Data(16), kdfIterations: Int, wrappedContentKey: Data
 *              - keyFingerprint: SHA-256(contentKey) (Data 32B)
 *              - encryptedPayload: AES-256-GCM([12B nonce][ct][16B tag])
 *                                  AAD = "3105PATCH/v9/payload/<packageID>"
 *            Inner decrypted bplist00:
 *              - project: { id, name, author, isPrivate, createdAt, updatedAt,
 *                           bundleIdentifiers, appGroupIdentifiers, systemAppGroupIdentifiers,
 *                           settings, directories, rules }
 *              - replacementDigests: { <ruleID>: SHA-256(replacementData) }
 *
 * Ho tro them:
 *   - inspect3105Package(): Bo soi Header .3105 read-only (HEX/ASCII 64B, entropy, metadata bplist, PK\x03\x04)
 *   - Giai nen goi .zip boc custom header (PK\x03\x04) & goi Web cu (DTH3105\x00 / DTH3105\x01)
 *   - Dong goi tuy chon "Khoa Web rieng" (KHONG tuong thich app 3105 iOS, mac dinh xuat .web3105.zip)
 */
(function (rootScope) {
  "use strict";

  const MAGIC_3105_PATCH = new Uint8Array([
    0x33, 0x31, 0x30, 0x35, 0x50, 0x41, 0x54, 0x43, 0x48, 0x00,
  ]); // "3105PATCH\x00"
  const MAGIC_BPLIST = new Uint8Array([
    0x62, 0x70, 0x6c, 0x69, 0x73, 0x74, 0x30, 0x30,
  ]); // "bplist00"
  const MAGIC_WEB_RAW = new Uint8Array([0x44, 0x54, 0x48, 0x33, 0x31, 0x30, 0x35, 0x00]); // DTH3105\x00
  const MAGIC_WEB_AES = new Uint8Array([0x44, 0x54, 0x48, 0x33, 0x31, 0x30, 0x35, 0x01]); // DTH3105\x01

  const PATCH_SCHEMA_VERSION = 9;
  const DEFAULT_BUNDLE_ID = "com.garena.game.kgvn";
  const DEFAULT_AUTHOR = "DTHub Mod Studio";
  const DEFAULT_WEB_PASSPHRASE = "DTHUB_AOV_3105_WEB_V1";
  const DEFAULT_PBKDF2_ITERATIONS = 100000;
  const APPLE_EPOCH_OFFSET_SEC = 978307200; // 2001-01-01T00:00:00Z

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

  function startsWithBytes(buf, prefix, offset) {
    const start = offset || 0;
    if (!buf || buf.byteLength < start + prefix.byteLength) return false;
    for (let i = 0; i < prefix.byteLength; i += 1) {
      if (buf[start + i] !== prefix[i]) return false;
    }
    return true;
  }

  function bytesEqual(a, b) {
    if (!a || !b || a.byteLength !== b.byteLength) return false;
    for (let i = 0; i < a.byteLength; i += 1) {
      if (a[i] !== b[i]) return false;
    }
    return true;
  }

  function bytesToHex(bytes, limit) {
    if (!bytes) return "";
    const n = limit ? Math.min(bytes.byteLength, limit) : bytes.byteLength;
    let out = "";
    for (let i = 0; i < n; i += 1) {
      out += bytes[i].toString(16).padStart(2, "0");
    }
    return out;
  }

  function formatHexAsciiDump(bytes, maxLen) {
    const slice = bytes.subarray(0, Math.min(bytes.byteLength, maxLen || 64));
    const lines = [];
    for (let i = 0; i < slice.byteLength; i += 16) {
      const end = Math.min(slice.byteLength, i + 16);
      let hex = "";
      let asc = "";
      for (let j = i; j < end; j += 1) {
        const v = slice[j];
        hex += v.toString(16).padStart(2, "0") + " ";
        asc += v >= 32 && v <= 126 ? String.fromCharCode(v) : ".";
      }
      lines.push(
        i.toString(16).padStart(4, "0") + "  " + hex.trimEnd().padEnd(47, " ") + "  |" + asc + "|"
      );
    }
    return lines.join("\n");
  }

  function computeEntropy(bytes, sampleLimit) {
    if (!bytes || bytes.byteLength === 0) return 0;
    const n = sampleLimit ? Math.min(bytes.byteLength, sampleLimit) : bytes.byteLength;
    const counts = new Float64Array(256);
    for (let i = 0; i < n; i += 1) counts[bytes[i]] += 1;
    let h = 0;
    for (let i = 0; i < 256; i += 1) {
      if (counts[i] > 0) {
        const p = counts[i] / n;
        h -= p * Math.log2(p);
      }
    }
    return Number(h.toFixed(4));
  }

  function generateUuidUpper() {
    const cryptoObj = getSubtleCrypto();
    if (typeof cryptoObj.randomUUID === "function") {
      return cryptoObj.randomUUID().toUpperCase();
    }
    const rnd = new Uint8Array(16);
    cryptoObj.getRandomValues(rnd);
    rnd[6] = (rnd[6] & 0x0f) | 0x40;
    rnd[8] = (rnd[8] & 0x3f) | 0x80;
    const h = bytesToHex(rnd);
    return (
      h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20)
    ).toUpperCase();
  }

  async function sha256Bytes(cryptoObj, bytes) {
    const digest = await cryptoObj.subtle.digest("SHA-256", bytes);
    return new Uint8Array(digest);
  }

  // ========================================================================
  // PURE-JS APPLE BINARY PLIST (bplist00) READER & WRITER
  // ========================================================================
  function readUIntBE(bytes, offset, byteLen) {
    let val = 0;
    for (let i = 0; i < byteLen; i += 1) {
      val = val * 256 + bytes[offset + i];
    }
    return val;
  }

  function parseBplist(rawBytes) {
    const bytes = rawBytes instanceof Uint8Array ? rawBytes : new Uint8Array(rawBytes);
    if (bytes.byteLength < 40 || !startsWithBytes(bytes, MAGIC_BPLIST, 0)) {
      throw new Error("Dữ liệu không phải Apple Binary Plist (thiếu chữ ký bplist00).");
    }

    const trailerOffset = bytes.byteLength - 32;
    const offsetIntSize = bytes[trailerOffset + 6];
    const objectRefSize = bytes[trailerOffset + 7];
    const numObjects = readUIntBE(bytes, trailerOffset + 8, 8);
    const topObject = readUIntBE(bytes, trailerOffset + 16, 8);
    const offsetTableOffset = readUIntBE(bytes, trailerOffset + 24, 8);

    if (
      offsetIntSize < 1 || offsetIntSize > 8 ||
      objectRefSize < 1 || objectRefSize > 8 ||
      numObjects <= 0 || numObjects > 2000000 ||
      offsetTableOffset < 8 ||
      offsetTableOffset + numObjects * offsetIntSize > trailerOffset
    ) {
      throw new Error("Bảng offset bplist00 bị lỗi hoặc không hợp lệ.");
    }

    const offsets = new Float64Array(numObjects);
    for (let i = 0; i < numObjects; i += 1) {
      offsets[i] = readUIntBE(bytes, offsetTableOffset + i * offsetIntSize, offsetIntSize);
    }

    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const cache = new Map();

    function readLength(pos, lowNibble) {
      if (lowNibble !== 0x0f) return { len: lowNibble, next: pos };
      if (pos >= trailerOffset) throw new Error("bplist00 bị cắt ngắn khi đọc độ dài.");
      const lenMarker = bytes[pos];
      const lenKind = lenMarker & 0xf0;
      const lenPow = lenMarker & 0x0f;
      if (lenKind !== 0x10) throw new Error("Kiểu độ dài bplist00 không hợp lệ.");
      const byteLen = 1 << lenPow;
      if (pos + 1 + byteLen > trailerOffset) throw new Error("bplist00 vượt biên khi đọc độ dài.");
      return {
        len: readUIntBE(bytes, pos + 1, byteLen),
        next: pos + 1 + byteLen,
      };
    }

    function parseObject(objIdx) {
      if (objIdx < 0 || objIdx >= numObjects) {
        throw new Error("Tham chiếu đối tượng bplist00 vượt giới hạn.");
      }
      if (cache.has(objIdx)) return cache.get(objIdx);

      const start = offsets[objIdx];
      if (start < 8 || start >= trailerOffset) {
        throw new Error("Offset đối tượng bplist00 vượt giới hạn.");
      }
      const marker = bytes[start];
      const hi = marker & 0xf0;
      const lo = marker & 0x0f;
      let val;

      if (hi === 0x00) {
        if (lo === 0x00) val = null;
        else if (lo === 0x08) val = false;
        else if (lo === 0x09) val = true;
        else if (lo === 0x0f) val = null;
        else throw new Error("Kiểu primitive bplist00 không hỗ trợ: 0x" + marker.toString(16));
      } else if (hi === 0x10) {
        const byteLen = 1 << lo;
        if (byteLen === 8) {
          const hi32 = view.getInt32(start + 1, false);
          const lo32 = view.getUint32(start + 5, false);
          val = hi32 * 0x100000000 + lo32;
        } else if (byteLen === 16) {
          const loHi32 = view.getInt32(start + 9, false);
          const loLo32 = view.getUint32(start + 13, false);
          val = loHi32 * 0x100000000 + loLo32;
        } else {
          val = readUIntBE(bytes, start + 1, byteLen);
        }
      } else if (hi === 0x20) {
        const byteLen = 1 << lo;
        val = byteLen === 4 ? view.getFloat32(start + 1, false) : view.getFloat64(start + 1, false);
      } else if (hi === 0x30) {
        const sec = view.getFloat64(start + 1, false);
        val = new Date((sec + APPLE_EPOCH_OFFSET_SEC) * 1000);
      } else if (hi === 0x40) {
        const r = readLength(start + 1, lo);
        if (r.next + r.len > trailerOffset) throw new Error("bplist00 data vượt biên.");
        val = bytes.slice(r.next, r.next + r.len);
      } else if (hi === 0x50) {
        const r = readLength(start + 1, lo);
        if (r.next + r.len > trailerOffset) throw new Error("bplist00 ASCII string vượt biên.");
        let s = "";
        const slice = bytes.subarray(r.next, r.next + r.len);
        for (let i = 0; i < slice.length; i += 8192) {
          s += String.fromCharCode.apply(null, slice.subarray(i, Math.min(slice.length, i + 8192)));
        }
        val = s;
      } else if (hi === 0x60) {
        const r = readLength(start + 1, lo);
        const byteLen = r.len * 2;
        if (r.next + byteLen > trailerOffset) throw new Error("bplist00 UTF-16BE string vượt biên.");
        let s = "";
        for (let i = 0; i < r.len; i += 1) {
          const code = (bytes[r.next + i * 2] << 8) | bytes[r.next + i * 2 + 1];
          s += String.fromCharCode(code);
        }
        val = s;
      } else if (hi === 0x80) {
        val = readUIntBE(bytes, start + 1, lo + 1);
      } else if (hi === 0xa0 || hi === 0xc0) {
        const r = readLength(start + 1, lo);
        const arr = [];
        cache.set(objIdx, arr);
        for (let i = 0; i < r.len; i += 1) {
          const ref = readUIntBE(bytes, r.next + i * objectRefSize, objectRefSize);
          arr.push(parseObject(ref));
        }
        return arr;
      } else if (hi === 0xd0) {
        const r = readLength(start + 1, lo);
        const dict = Object.create(null);
        cache.set(objIdx, dict);
        const valsStart = r.next + r.len * objectRefSize;
        for (let i = 0; i < r.len; i += 1) {
          const kRef = readUIntBE(bytes, r.next + i * objectRefSize, objectRefSize);
          const vRef = readUIntBE(bytes, valsStart + i * objectRefSize, objectRefSize);
          const k = String(parseObject(kRef));
          if (k === "__proto__" || k === "constructor" || k === "prototype") continue;
          dict[k] = parseObject(vRef);
        }
        return dict;
      } else {
        throw new Error("Kiểu dữ liệu bplist00 không được hỗ trợ: 0x" + marker.toString(16));
      }

      cache.set(objIdx, val);
      return val;
    }

    return parseObject(topObject);
  }

  function isAsciiString(str) {
    for (let i = 0; i < str.length; i += 1) {
      if (str.charCodeAt(i) > 127) return false;
    }
    return true;
  }

  function encodeBplistLengthBytes(len) {
    if (len < 15) return null;
    if (len <= 0xff) {
      return new Uint8Array([0x10, len]);
    }
    if (len <= 0xffff) {
      return new Uint8Array([0x11, (len >>> 8) & 0xff, len & 0xff]);
    }
    return new Uint8Array([
      0x12,
      (len >>> 24) & 0xff,
      (len >>> 16) & 0xff,
      (len >>> 8) & 0xff,
      len & 0xff,
    ]);
  }

  function encodeBplistUInt(val) {
    if (val >= 0 && val <= 0xff) {
      return new Uint8Array([0x10, val]);
    }
    if (val >= 0 && val <= 0xffff) {
      return new Uint8Array([0x11, (val >>> 8) & 0xff, val & 0xff]);
    }
    if (val >= 0 && val <= 0xffffffff) {
      return new Uint8Array([
        0x12,
        (val >>> 24) & 0xff,
        (val >>> 16) & 0xff,
        (val >>> 8) & 0xff,
        val & 0xff,
      ]);
    }
    const out = new Uint8Array(9);
    out[0] = 0x13;
    const hi = Math.floor(val / 0x100000000);
    const lo = val >>> 0;
    const dv = new DataView(out.buffer);
    dv.setInt32(1, hi, false);
    dv.setUint32(5, lo, false);
    return out;
  }

  function writeUIntBE(target, pos, byteLen, val) {
    let cur = val;
    for (let i = byteLen - 1; i >= 0; i -= 1) {
      target[pos + i] = cur & 0xff;
      cur = Math.floor(cur / 256);
    }
  }

  function buildBplist(rootObj) {
    // 1. Flatten & deduplicate objects in deterministic pre-order (matching CFBinaryPList)
    const objects = [];
    const dedupPrimitive = new Map();

    function collect(val) {
      if (val === false) {
        const k = "b:0";
        if (dedupPrimitive.has(k)) return dedupPrimitive.get(k);
        const idx = objects.length;
        objects.push({ kind: "bool", value: false });
        dedupPrimitive.set(k, idx);
        return idx;
      }
      if (val === true) {
        const k = "b:1";
        if (dedupPrimitive.has(k)) return dedupPrimitive.get(k);
        const idx = objects.length;
        objects.push({ kind: "bool", value: true });
        dedupPrimitive.set(k, idx);
        return idx;
      }
      if (typeof val === "number") {
        const isInt = Number.isInteger(val);
        const k = (isInt ? "i:" : "f:") + String(val);
        if (dedupPrimitive.has(k)) return dedupPrimitive.get(k);
        const idx = objects.length;
        objects.push({ kind: isInt ? "int" : "real", value: val });
        dedupPrimitive.set(k, idx);
        return idx;
      }
      if (typeof val === "string") {
        const k = "s:" + val;
        if (dedupPrimitive.has(k)) return dedupPrimitive.get(k);
        const idx = objects.length;
        objects.push({ kind: "string", value: val });
        dedupPrimitive.set(k, idx);
        return idx;
      }
      if (val instanceof Date) {
        const idx = objects.length;
        objects.push({ kind: "date", value: val });
        return idx;
      }
      if (val instanceof Uint8Array) {
        const idx = objects.length;
        objects.push({ kind: "data", value: val });
        return idx;
      }
      if (Array.isArray(val)) {
        const idx = objects.length;
        const entry = { kind: "array", refs: [] };
        objects.push(entry);
        for (let i = 0; i < val.length; i += 1) {
          entry.refs.push(collect(val[i]));
        }
        return idx;
      }
      if (val && typeof val === "object") {
        const idx = objects.length;
        const keys = Object.keys(val);
        const entry = { kind: "dict", keyRefs: [], valRefs: [] };
        objects.push(entry);
        for (let i = 0; i < keys.length; i += 1) {
          entry.keyRefs.push(collect(keys[i]));
        }
        for (let i = 0; i < keys.length; i += 1) {
          entry.valRefs.push(collect(val[keys[i]]));
        }
        return idx;
      }
      throw new Error("Không hỗ trợ kiểu dữ liệu khi đóng gói bplist00.");
    }

    const topObject = collect(rootObj);
    const numObjects = objects.length;
    const objectRefSize = numObjects <= 0xff ? 1 : (numObjects <= 0xffff ? 2 : 4);

    // 2. Encode objects into Uint8Array chunks (zero stack overflow on large binary files)
    const chunks = [MAGIC_BPLIST];
    const offsets = new Float64Array(numObjects);
    let cursor = MAGIC_BPLIST.byteLength;

    function pushChunk(u8) {
      chunks.push(u8);
      cursor += u8.byteLength;
    }

    for (let i = 0; i < numObjects; i += 1) {
      offsets[i] = cursor;
      const item = objects[i];

      if (item.kind === "bool") {
        pushChunk(new Uint8Array([item.value ? 0x09 : 0x08]));
      } else if (item.kind === "int") {
        pushChunk(encodeBplistUInt(item.value));
      } else if (item.kind === "real") {
        const out = new Uint8Array(9);
        out[0] = 0x23;
        new DataView(out.buffer).setFloat64(1, item.value, false);
        pushChunk(out);
      } else if (item.kind === "date") {
        const out = new Uint8Array(9);
        out[0] = 0x33;
        const cfTime = item.value.getTime() / 1000 - APPLE_EPOCH_OFFSET_SEC;
        new DataView(out.buffer).setFloat64(1, cfTime, false);
        pushChunk(out);
      } else if (item.kind === "data") {
        const len = item.value.byteLength;
        const lenBytes = encodeBplistLengthBytes(len);
        if (!lenBytes) {
          pushChunk(new Uint8Array([0x40 | len]));
        } else {
          const hdr = new Uint8Array(1 + lenBytes.byteLength);
          hdr[0] = 0x4f;
          hdr.set(lenBytes, 1);
          pushChunk(hdr);
        }
        if (len > 0) pushChunk(item.value);
      } else if (item.kind === "string") {
        const s = item.value;
        const len = s.length;
        const ascii = isAsciiString(s);
        const tag = ascii ? 0x50 : 0x60;
        const lenBytes = encodeBplistLengthBytes(len);
        if (!lenBytes) {
          pushChunk(new Uint8Array([tag | len]));
        } else {
          const hdr = new Uint8Array(1 + lenBytes.byteLength);
          hdr[0] = tag | 0x0f;
          hdr.set(lenBytes, 1);
          pushChunk(hdr);
        }
        if (len > 0) {
          if (ascii) {
            const raw = new Uint8Array(len);
            for (let c = 0; c < len; c += 1) raw[c] = s.charCodeAt(c);
            pushChunk(raw);
          } else {
            const raw = new Uint8Array(len * 2);
            for (let c = 0; c < len; c += 1) {
              const code = s.charCodeAt(c);
              raw[c * 2] = (code >>> 8) & 0xff;
              raw[c * 2 + 1] = code & 0xff;
            }
            pushChunk(raw);
          }
        }
      } else if (item.kind === "array") {
        const count = item.refs.length;
        const lenBytes = encodeBplistLengthBytes(count);
        if (!lenBytes) {
          pushChunk(new Uint8Array([0xa0 | count]));
        } else {
          const hdr = new Uint8Array(1 + lenBytes.byteLength);
          hdr[0] = 0xaf;
          hdr.set(lenBytes, 1);
          pushChunk(hdr);
        }
        if (count > 0) {
          const refBuf = new Uint8Array(count * objectRefSize);
          for (let r = 0; r < count; r += 1) {
            writeUIntBE(refBuf, r * objectRefSize, objectRefSize, item.refs[r]);
          }
          pushChunk(refBuf);
        }
      } else if (item.kind === "dict") {
        const count = item.keyRefs.length;
        const lenBytes = encodeBplistLengthBytes(count);
        if (!lenBytes) {
          pushChunk(new Uint8Array([0xd0 | count]));
        } else {
          const hdr = new Uint8Array(1 + lenBytes.byteLength);
          hdr[0] = 0xdf;
          hdr.set(lenBytes, 1);
          pushChunk(hdr);
        }
        if (count > 0) {
          const refBuf = new Uint8Array(count * 2 * objectRefSize);
          for (let r = 0; r < count; r += 1) {
            writeUIntBE(refBuf, r * objectRefSize, objectRefSize, item.keyRefs[r]);
            writeUIntBE(refBuf, (count + r) * objectRefSize, objectRefSize, item.valRefs[r]);
          }
          pushChunk(refBuf);
        }
      }
    }

    const offsetTableOffset = cursor;
    const offsetIntSize =
      offsetTableOffset <= 0xff ? 1 :
      (offsetTableOffset <= 0xffff ? 2 :
      (offsetTableOffset <= 0xffffff ? 3 : 4));

    const offsetTable = new Uint8Array(numObjects * offsetIntSize);
    for (let i = 0; i < numObjects; i += 1) {
      writeUIntBE(offsetTable, i * offsetIntSize, offsetIntSize, offsets[i]);
    }
    pushChunk(offsetTable);

    const trailer = new Uint8Array(32);
    trailer[6] = offsetIntSize;
    trailer[7] = objectRefSize;
    writeUIntBE(trailer, 8, 8, numObjects);
    writeUIntBE(trailer, 16, 8, topObject);
    writeUIntBE(trailer, 24, 8, offsetTableOffset);
    pushChunk(trailer);

    const merged = new Uint8Array(cursor);
    let pos = 0;
    for (let i = 0; i < chunks.length; i += 1) {
      merged.set(chunks[i], pos);
      pos += chunks[i].byteLength;
    }
    return merged;
  }

  // ========================================================================
  // ZIP MAGIC SCANNER (PK\x03\x04 + EOCD PK\x05\x06)
  // ========================================================================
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

  // ========================================================================
  // READ-ONLY HEADER ANALYZER (#/patch)
  // ========================================================================
  async function inspect3105Package(input) {
    const bytes = await toUint8ArrayInput(input);
    const hexAscii64 = formatHexAsciiDump(bytes, 64);
    const totalEntropy = computeEntropy(bytes, 65536);
    const headEntropy = computeEntropy(bytes, 64);
    const zipOffset = findValidZipOffset(bytes);

    const report = {
      sizeBytes: bytes.byteLength,
      hexAscii64: hexAscii64,
      headHex64: bytesToHex(bytes, 64),
      entropyTotal: totalEntropy,
      entropyHead64: headEntropy,
      zipOffset: zipOffset,
      format: "unknown",
      formatLabel: "Chưa nhận diện được định dạng chuẩn",
      isNative3105Patch: false,
      envelope: null,
      fingerprintValid: null,
      canUnpackWithoutPassword: false,
    };

    if (startsWithBytes(bytes, MAGIC_3105_PATCH) && startsWithBytes(bytes, MAGIC_BPLIST, MAGIC_3105_PATCH.byteLength)) {
      report.format = "3105patch-v9";
      report.formatLabel = "Gói patch .3105 gốc iOS (3105PATCH\\0 + bplist00)";
      report.isNative3105Patch = true;
      try {
        const env = parseBplist(bytes.subarray(MAGIC_3105_PATCH.byteLength));
        const hasPubKey = env.publicContentKey instanceof Uint8Array;
        const hasFp = env.keyFingerprint instanceof Uint8Array;
        let fpValid = null;
        if (hasPubKey && hasFp) {
          const calc = await sha256Bytes(getSubtleCrypto(), env.publicContentKey);
          fpValid = bytesEqual(calc, env.keyFingerprint);
        }
        report.fingerprintValid = fpValid;
        report.canUnpackWithoutPassword = !env.isPasswordProtected && hasPubKey && fpValid !== false;
        report.envelope = {
          schemaVersion: Number(env.schemaVersion || 0),
          packageID: String(env.packageID || ""),
          isPasswordProtected: Boolean(env.isPasswordProtected),
          keyFingerprintHex: hasFp ? bytesToHex(env.keyFingerprint) : "",
          kdfIterations: Number(env.kdfIterations || 0),
          payloadSizeBytes: env.encryptedPayload instanceof Uint8Array ? env.encryptedPayload.byteLength : 0,
        };
      } catch (err) {
        report.formatLabel = "3105PATCH\\0 nhưng envelope bplist00 bị lỗi: " + (err && err.message ? err.message : err);
      }
      return report;
    }

    if (startsWithBytes(bytes, MAGIC_WEB_AES)) {
      report.format = "web-aes-gcm";
      report.formatLabel = "Gói khoá Web riêng (DTH3105\\x01 — không tương thích app 3105 iOS)";
      report.canUnpackWithoutPassword = true;
      return report;
    }

    if (startsWithBytes(bytes, MAGIC_WEB_RAW)) {
      report.format = "web-raw";
      report.formatLabel = "Gói bọc Web cũ (DTH3105\\x00 — không tương thích app 3105 iOS)";
      report.canUnpackWithoutPassword = zipOffset >= 0;
      return report;
    }

    if (zipOffset === 0) {
      report.format = "plain-zip";
      report.formatLabel = "Tệp .zip chuẩn (PK\\x03\\x04 ở offset 0)";
      report.canUnpackWithoutPassword = true;
      return report;
    }

    if (zipOffset > 0) {
      report.format = "zip-wrapped";
      report.formatLabel = "ZIP có header phụ (tìm thấy PK\\x03\\x04 tại offset " + zipOffset + ")";
      report.canUnpackWithoutPassword = true;
      return report;
    }

    if (totalEntropy >= 7.6) {
      report.format = "encrypted-unknown";
      report.formatLabel = "Dữ liệu mã hoá thuần (entropy cao " + totalEntropy + "/8.0, không thấy PK\\x03\\x04)";
    }
    return report;
  }

  // ========================================================================
  // CRYPTO HELPERS
  // ========================================================================
  async function derivePbkdf2AesKey(cryptoObj, passphrase, saltBytes, iterations, usages) {
    const baseKey = await cryptoObj.subtle.importKey(
      "raw",
      utf8Encoder.encode(passphrase),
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

  async function aesGcmDecryptRawKey(cryptoObj, rawKeyBytes, sealedBytes, aadStr) {
    if (!sealedBytes || sealedBytes.byteLength < 12 + 16) {
      throw new Error("Dữ liệu mã hoá AES-GCM bị thiếu nonce hoặc authentication tag.");
    }
    const key = await cryptoObj.subtle.importKey(
      "raw",
      rawKeyBytes,
      { name: "AES-GCM" },
      false,
      ["decrypt"]
    );
    const params = { name: "AES-GCM", iv: sealedBytes.subarray(0, 12) };
    if (aadStr !== null && aadStr !== undefined) {
      params.additionalData = utf8Encoder.encode(aadStr);
    }
    const plain = await cryptoObj.subtle.decrypt(params, key, sealedBytes.subarray(12));
    return new Uint8Array(plain);
  }

  async function aesGcmEncryptRawKey(cryptoObj, rawKeyBytes, plainBytes, aadStr) {
    const key = await cryptoObj.subtle.importKey(
      "raw",
      rawKeyBytes,
      { name: "AES-GCM" },
      false,
      ["encrypt"]
    );
    const iv = new Uint8Array(12);
    cryptoObj.getRandomValues(iv);
    const params = { name: "AES-GCM", iv: iv };
    if (aadStr !== null && aadStr !== undefined) {
      params.additionalData = utf8Encoder.encode(aadStr);
    }
    const cipherBuf = await cryptoObj.subtle.encrypt(params, key, plainBytes);
    const cipher = new Uint8Array(cipherBuf);
    const combined = new Uint8Array(12 + cipher.byteLength);
    combined.set(iv, 0);
    combined.set(cipher, 12);
    return combined;
  }

  async function decryptWebLegacyAes3105(bytes, passphrase) {
    if (bytes.byteLength < 8 + 4 + 16 + 12 + 17) {
      throw new Error("Gói khoá Web .3105 bị cắt ngắn hoặc thiếu dữ liệu.");
    }
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const iterations = view.getUint32(8, false);
    if (iterations < 1000 || iterations > 5000000) {
      throw new Error("Header PBKDF2 của tệp khoá Web không hợp lệ.");
    }
    const salt = bytes.subarray(12, 28);
    const iv = bytes.subarray(28, 40);
    const ciphertext = bytes.subarray(40);
    const cryptoObj = getSubtleCrypto();
    const secretText = String(passphrase || "").trim() || DEFAULT_WEB_PASSPHRASE;
    try {
      const key = await derivePbkdf2AesKey(cryptoObj, secretText, salt, iterations, ["decrypt"]);
      const plainBuf = await cryptoObj.subtle.decrypt({ name: "AES-GCM", iv: iv }, key, ciphertext);
      return new Uint8Array(plainBuf);
    } catch (_) {
      throw new Error(
        String(passphrase || "").trim()
          ? "Giải mã thất bại: mật khẩu không đúng hoặc tệp khoá Web bị sửa đổi."
          : "Gói khoá Web này có đặt mật khẩu riêng. Vui lòng nhập đúng mật khẩu giải mã."
      );
    }
  }

  // ========================================================================
  // UNPACK .3105 -> .zip (NATIVE 3105PATCH\0 v9 + PK\x03\x04 + WEB LEGACY)
  // ========================================================================
  function stripDocumentsPrefix(relativePath) {
    const clean = String(relativePath || "").replace(/\\/g, "/").replace(/^\/+/, "");
    return clean.replace(/^Documents\//i, "");
  }

  async function unpackNative3105Patch(bytes, passphrase, opts) {
    const cryptoObj = getSubtleCrypto();
    const normalizer = getNormalizer(opts.normalizer);
    const JSZipCtor = getJSZip(opts.JSZip);
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;

    if (onProgress) onProgress(15, "Đang đọc envelope bplist00 của gói 3105PATCH...");
    const env = parseBplist(bytes.subarray(MAGIC_3105_PATCH.byteLength));
    const schemaVersion = Number(env.schemaVersion || 0);
    const packageID = String(env.packageID || "");
    const keyFingerprint = env.keyFingerprint instanceof Uint8Array ? env.keyFingerprint : null;
    const encryptedPayload = env.encryptedPayload instanceof Uint8Array ? env.encryptedPayload : null;

    if (!packageID || !encryptedPayload) {
      throw new Error("Envelope .3105 thiếu packageID hoặc encryptedPayload.");
    }

    let contentKey = null;
    if (!env.isPasswordProtected) {
      if (!(env.publicContentKey instanceof Uint8Array)) {
        throw new Error("Gói .3105 không đặt mật khẩu nhưng thiếu publicContentKey.");
      }
      contentKey = env.publicContentKey;
    } else {
      const pw = String(passphrase || "");
      if (!pw) {
        throw new Error("Gói .3105 này có khoá mật khẩu. Vui lòng nhập mật khẩu để mở khoá.");
      }
      if (!(env.kdfSalt instanceof Uint8Array) || !(env.wrappedContentKey instanceof Uint8Array)) {
        throw new Error("Gói .3105 có mật khẩu nhưng thiếu kdfSalt hoặc wrappedContentKey.");
      }
      const iters = Number(env.kdfIterations || DEFAULT_PBKDF2_ITERATIONS);
      if (onProgress) onProgress(26, "Đang dẫn xuất khoá PBKDF2-SHA256 (" + iters + " vòng)...");
      const wrapKey = await derivePbkdf2AesKey(cryptoObj, pw, env.kdfSalt, iters, ["decrypt"]);
      const wrapped = env.wrappedContentKey;
      const aadCandidates = [
        "3105PATCH/v" + schemaVersion + "/key/" + packageID,
        null,
      ];
      for (let i = 0; i < aadCandidates.length; i += 1) {
        try {
          const params = { name: "AES-GCM", iv: wrapped.subarray(0, 12) };
          if (aadCandidates[i] !== null) {
            params.additionalData = utf8Encoder.encode(aadCandidates[i]);
          }
          const unwrapped = await cryptoObj.subtle.decrypt(params, wrapKey, wrapped.subarray(12));
          contentKey = new Uint8Array(unwrapped);
          break;
        } catch (_) {}
      }
      if (!contentKey) {
        throw new Error("Mật khẩu mở khoá gói .3105 không chính xác.");
      }
    }

    if (keyFingerprint) {
      const actualFp = await sha256Bytes(cryptoObj, contentKey);
      if (!bytesEqual(actualFp, keyFingerprint)) {
        throw new Error("Kiểm tra keyFingerprint (SHA-256) không khớp — khoá giải mã sai.");
      }
    }

    if (onProgress) onProgress(42, "Đang giải mã payload AES-256-GCM...");
    const payloadAad = "3105PATCH/v" + schemaVersion + "/payload/" + packageID;
    let innerBytes;
    try {
      innerBytes = await aesGcmDecryptRawKey(cryptoObj, contentKey, encryptedPayload, payloadAad);
    } catch (_) {
      throw new Error(
        "Giải mã payload .3105 thất bại (schemaVersion " + schemaVersion + " hoặc AAD không khớp)."
      );
    }

    if (onProgress) onProgress(58, "Đang phân tích danh sách rules & kiểm tra SHA-256...");
    const inner = parseBplist(innerBytes);
    const project = inner.project || {};
    const rules = Array.isArray(project.rules) ? project.rules : [];
    const digests = inner.replacementDigests || {};

    if (rules.length === 0) {
      throw new Error("Gói .3105 hợp lệ nhưng không chứa rule tệp nào để xuất.");
    }

    const outZip = new JSZipCtor();
    const mappings = [];
    const nonReplaceRules = [];
    let digestVerifiedCount = 0;

    for (let i = 0; i < rules.length; i += 1) {
      const rule = rules[i];
      if (!rule || !(rule.replacementData instanceof Uint8Array)) {
        nonReplaceRules.push(rule ? rule.relativePath || rule.id : "unknown");
        continue;
      }
      const dataBytes = rule.replacementData;
      const expectedDigest = digests[rule.id];
      if (expectedDigest instanceof Uint8Array) {
        const calcDigest = await sha256Bytes(cryptoObj, dataBytes);
        if (!bytesEqual(calcDigest, expectedDigest)) {
          throw new Error("Tệp " + (rule.replacementFilename || rule.relativePath) + " sai chữ ký SHA-256.");
        }
        digestVerifiedCount += 1;
      }
      const rawRel = String(rule.relativePath || rule.replacementFilename || ("file_" + i));
      const zipRel = normalizer.normalizeEntryPath(stripDocumentsPrefix(rawRel), 0);
      outZip.file(zipRel, dataBytes, Object.assign({ createFolders: false }, normalizer.getCompressionOptions(zipRel)));
      mappings.push({
        from: rawRel,
        to: zipRel,
        size: dataBytes.byteLength,
        status: "extracted",
      });
    }

    if (mappings.length === 0) {
      throw new Error("Gói .3105 không chứa rule thay thế tệp (replace) nào có dữ liệu nhị phân.");
    }

    const outputZipBytes = await outZip.generateAsync(
      { type: "uint8array" },
      function (meta) {
        if (onProgress) {
          onProgress(70 + Math.round((meta.percent || 0) * 0.3), "Đang đóng gói .zip chuẩn Resources/...");
        }
      }
    );

    return {
      outputBytes: outputZipBytes,
      mode: "3105patch-v" + schemaVersion,
      mappings: mappings,
      skippedJunk: [],
      stats: {
        sourceFilesCount: rules.length,
        outputFilesCount: mappings.length,
        changedPathCount: mappings.length,
        skippedJunkCount: nonReplaceRules.length,
        duplicateCollapsedCount: 0,
      },
      projectMeta: {
        schemaVersion: schemaVersion,
        packageID: packageID,
        name: String(project.name || ""),
        author: String(project.author || ""),
        bundleIdentifiers: Array.isArray(project.bundleIdentifiers) ? project.bundleIdentifiers : [],
        directoriesCount: Array.isArray(project.directories) ? project.directories.length : 0,
        rulesCount: rules.length,
        digestVerifiedCount: digestVerifiedCount,
        isPasswordProtected: Boolean(env.isPasswordProtected),
      },
    };
  }

  async function unpack3105ToZip(input, passphrase, options) {
    const opts = options || {};
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;
    const normalizer = getNormalizer(opts.normalizer);
    const JSZipCtor = getJSZip(opts.JSZip);

    if (onProgress) onProgress(5, "Đang đọc dữ liệu tệp .3105...");
    const bytes = await toUint8ArrayInput(input);

    // 1. Authentic iOS 3105PATCH\0 package
    if (startsWithBytes(bytes, MAGIC_3105_PATCH) && startsWithBytes(bytes, MAGIC_BPLIST, MAGIC_3105_PATCH.byteLength)) {
      return unpackNative3105Patch(bytes, passphrase, opts);
    }

    // 2. Legacy Web AES-GCM package (DTH3105\x01)
    let zipPayload = null;
    let sourceMode = "custom-header-strip";
    if (startsWithBytes(bytes, MAGIC_WEB_AES)) {
      if (onProgress) onProgress(22, "Đang giải mã gói khoá Web riêng (DTH3105)...");
      zipPayload = await decryptWebLegacyAes3105(bytes, passphrase);
      sourceMode = "web-aes-gcm";
    } else {
      const offset = findValidZipOffset(bytes);
      if (offset >= 0) {
        if (onProgress) onProgress(25, "Đã phát hiện chữ ký ZIP tại byte " + offset + "...");
        zipPayload = bytes.subarray(offset);
        sourceMode = offset === 0 ? "plain-zip" : "custom-header-strip";
      }
    }

    if (!zipPayload) {
      throw new Error(
        "Không giải nén được tệp .3105: không phải gói 3105PATCH\\0 hợp lệ và cũng không chứa chữ ký ZIP PK\\x03\\x04."
      );
    }

    const validOffset = findValidZipOffset(zipPayload);
    if (validOffset < 0) {
      throw new Error("Dữ liệu sau giải mã không chứa cấu trúc gói ZIP hợp lệ (thiếu PK\\x03\\x04).");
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
      projectMeta: null,
    };
  }

  // ========================================================================
  // PACK .zip -> .3105
  //   - Default: REAL iOS 3105PATCH\0 (schemaVersion 9)
  //   - Optional explicit Web-only mode: useWebAesGcm === true (.web3105.zip)
  // ========================================================================
  function collectDirectoriesForPaths(relativePaths, bundleID) {
    const dirSet = new Set();
    for (let i = 0; i < relativePaths.length; i += 1) {
      const parts = relativePaths[i].split("/").filter(Boolean);
      for (let d = 0; d < parts.length - 1; d += 1) {
        dirSet.add(parts.slice(0, d + 1).join("/"));
      }
    }
    const sorted = Array.from(dirSet).sort(function (a, b) {
      const da = a.split("/").length;
      const db = b.split("/").length;
      if (da !== db) return da - db;
      return a.localeCompare(b);
    });
    return sorted.map(function (rel) {
      return {
        id: generateUuidUpper(),
        containerKind: "application",
        bundleID: bundleID,
        relativePath: rel,
      };
    });
  }

  async function packZipToNative3105(norm, opts) {
    const cryptoObj = getSubtleCrypto();
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;
    const bundleID = String(opts.bundleID || DEFAULT_BUNDLE_ID).trim() || DEFAULT_BUNDLE_ID;
    const packageName = String(opts.packageName || "DTHub Mod Package").trim() || "DTHub Mod Package";
    const author = String(opts.author || DEFAULT_AUTHOR).trim() || DEFAULT_AUTHOR;
    const passphrase = String(opts.passphrase || "");
    const isPasswordProtected = passphrase.length > 0;

    if (onProgress) onProgress(55, "Đang tạo cấu trúc 3105PATCH v9 (rules & directories)...");
    const packageID = generateUuidUpper();
    const now = new Date();
    const relPaths = [];
    const rules = [];
    const replacementDigests = {};

    const entryPairs = Array.from(norm.entriesMap.entries()).sort(function (a, b) {
      return a[0].localeCompare(b[0]);
    });

    for (let i = 0; i < entryPairs.length; i += 1) {
      const normPath = entryPairs[i][0]; // e.g. "Resources/1.64.1/Thanos/HeroSkin_1.bytes"
      const bytes = entryPairs[i][1];
      const relPath = /^Documents\//i.test(normPath) ? normPath : ("Documents/" + normPath);
      const baseName = relPath.split("/").pop() || ("file_" + i);
      const ruleId = generateUuidUpper();

      relPaths.push(relPath);
      rules.push({
        id: ruleId,
        operation: "replace",
        containerKind: "application",
        bundleID: bundleID,
        relativePath: relPath,
        replacementFilename: baseName,
        replacementData: bytes,
      });
      replacementDigests[ruleId] = await sha256Bytes(cryptoObj, bytes);
    }

    const directories = collectDirectoriesForPaths(relPaths, bundleID);

    const innerObj = {
      project: {
        id: packageID,
        name: packageName,
        author: author,
        isPrivate: false,
        createdAt: now,
        updatedAt: now,
        bundleIdentifiers: [bundleID],
        appGroupIdentifiers: [],
        systemAppGroupIdentifiers: [],
        settings: [],
        directories: directories,
        rules: rules,
      },
      replacementDigests: replacementDigests,
    };

    if (onProgress) onProgress(72, "Đang đóng gói inner bplist00 & mã hoá AES-256-GCM...");
    const innerBplist = buildBplist(innerObj);
    const contentKey = new Uint8Array(32);
    cryptoObj.getRandomValues(contentKey);
    const keyFingerprint = await sha256Bytes(cryptoObj, contentKey);

    const payloadAad = "3105PATCH/v" + PATCH_SCHEMA_VERSION + "/payload/" + packageID;
    const encryptedPayload = await aesGcmEncryptRawKey(cryptoObj, contentKey, innerBplist, payloadAad);

    let outerObj;
    if (!isPasswordProtected) {
      outerObj = {
        schemaVersion: PATCH_SCHEMA_VERSION,
        packageID: packageID,
        isPasswordProtected: false,
        publicContentKey: contentKey,
        keyFingerprint: keyFingerprint,
        encryptedPayload: encryptedPayload,
      };
    } else {
      const kdfSalt = new Uint8Array(16);
      cryptoObj.getRandomValues(kdfSalt);
      const wrapKeyObj = await derivePbkdf2AesKey(
        cryptoObj,
        passphrase,
        kdfSalt,
        DEFAULT_PBKDF2_ITERATIONS,
        ["encrypt"]
      );
      const wrapIv = new Uint8Array(12);
      cryptoObj.getRandomValues(wrapIv);
      const keyAad = "3105PATCH/v" + PATCH_SCHEMA_VERSION + "/key/" + packageID;
      const wrappedBuf = await cryptoObj.subtle.encrypt(
        { name: "AES-GCM", iv: wrapIv, additionalData: utf8Encoder.encode(keyAad) },
        wrapKeyObj,
        contentKey
      );
      const wrappedCipher = new Uint8Array(wrappedBuf);
      const wrappedContentKey = new Uint8Array(12 + wrappedCipher.byteLength);
      wrappedContentKey.set(wrapIv, 0);
      wrappedContentKey.set(wrappedCipher, 12);

      outerObj = {
        schemaVersion: PATCH_SCHEMA_VERSION,
        packageID: packageID,
        isPasswordProtected: true,
        kdfSalt: kdfSalt,
        kdfIterations: DEFAULT_PBKDF2_ITERATIONS,
        wrappedContentKey: wrappedContentKey,
        keyFingerprint: keyFingerprint,
        encryptedPayload: encryptedPayload,
      };
    }

    const outerBplist = buildBplist(outerObj);
    const outputBytes = new Uint8Array(MAGIC_3105_PATCH.byteLength + outerBplist.byteLength);
    outputBytes.set(MAGIC_3105_PATCH, 0);
    outputBytes.set(outerBplist, MAGIC_3105_PATCH.byteLength);

    if (onProgress) onProgress(100, "Đã tạo gói .3105 chuẩn iOS (3105PATCH v9).");
    return {
      outputBytes: outputBytes,
      mode: "3105patch-v9",
      suggestedExtension: ".3105",
      isIosCompatible: true,
      packageMeta: {
        schemaVersion: PATCH_SCHEMA_VERSION,
        packageID: packageID,
        name: packageName,
        author: author,
        bundleID: bundleID,
        isPasswordProtected: isPasswordProtected,
        directoriesCount: directories.length,
        rulesCount: rules.length,
        keyFingerprintHex: bytesToHex(keyFingerprint),
      },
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
      const nativeRes = await packZipToNative3105(norm, opts);
      return {
        outputBytes: nativeRes.outputBytes,
        normalizedZipBytes: normalizedZipBytes,
        mode: nativeRes.mode,
        suggestedExtension: nativeRes.suggestedExtension,
        isIosCompatible: true,
        packageMeta: nativeRes.packageMeta,
        mappings: norm.mappings,
        skippedJunk: norm.skippedJunk,
        stats: norm.stats,
      };
    }

    // Explicit legacy Web-only wrapper (NOT compatible with iOS 3105 app)
    if (onProgress) onProgress(85, "Đang mã hoá gói khoá Web riêng (không tương thích iOS)...");
    const cryptoObj = getSubtleCrypto();
    const salt = new Uint8Array(16);
    const iv = new Uint8Array(12);
    cryptoObj.getRandomValues(salt);
    cryptoObj.getRandomValues(iv);

    const secretText = passphrase || DEFAULT_WEB_PASSPHRASE;
    const key = await derivePbkdf2AesKey(
      cryptoObj,
      secretText,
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

    const outputBytes = new Uint8Array(8 + 4 + 16 + 12 + cipherBytes.byteLength);
    outputBytes.set(MAGIC_WEB_AES, 0);
    new DataView(outputBytes.buffer).setUint32(8, DEFAULT_PBKDF2_ITERATIONS, false);
    outputBytes.set(salt, 12);
    outputBytes.set(iv, 28);
    outputBytes.set(cipherBytes, 40);

    if (onProgress) onProgress(100, "Đã tạo gói khoá Web riêng (.web3105.zip).");
    return {
      outputBytes: outputBytes,
      normalizedZipBytes: normalizedZipBytes,
      mode: "web-aes-gcm",
      suggestedExtension: ".web3105.zip",
      isIosCompatible: false,
      packageMeta: null,
      mappings: norm.mappings,
      skippedJunk: norm.skippedJunk,
      stats: norm.stats,
    };
  }

  const exported = {
    MAGIC_3105_PATCH: MAGIC_3105_PATCH,
    MAGIC_WEB_RAW: MAGIC_WEB_RAW,
    MAGIC_WEB_AES: MAGIC_WEB_AES,
    PATCH_SCHEMA_VERSION: PATCH_SCHEMA_VERSION,
    DEFAULT_BUNDLE_ID: DEFAULT_BUNDLE_ID,
    DEFAULT_WEB_PASSPHRASE: DEFAULT_WEB_PASSPHRASE,
    parseBplist: parseBplist,
    buildBplist: buildBplist,
    findValidZipOffset: findValidZipOffset,
    inspect3105Package: inspect3105Package,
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
