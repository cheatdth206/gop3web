/**
 * DTHub AOV Mod Normalizer
 * Chuan hoa duong dan file mod trong .zip ve cau truc chuan Resources/
 * Ho tro Unicode / ten tieng Viet, loai bo __MACOSX, .DS_Store, Thumbs.db, desktop.ini.
 */
(function (rootScope) {
  "use strict";

  const KNOWN_AOV_SUBDIRS = new Map([
    ["prefab_characters", "Prefab_Characters"],
    ["ages", "Ages"],
    ["databin", "Databin"],
    ["sound", "Sound"],
    ["audio", "Audio"],
    ["ui", "UI"],
    ["assetbundle", "AssetBundle"],
    ["extra", "Extra"],
    ["scene", "Scene"],
    ["shader", "Shader"],
    ["shaders", "Shaders"],
    ["config", "Config"],
    ["configs", "Configs"],
    ["language", "Language"],
    ["languages", "Languages"],
    ["actorinfo", "ActorInfo"],
    ["effect", "Effect"],
    ["effects", "Effects"],
    ["image", "Image"],
    ["images", "Images"],
    ["texture", "Texture"],
    ["textures", "Textures"],
    ["font", "Font"],
    ["fonts", "Fonts"],
    ["movie", "Movie"],
    ["movies", "Movies"],
    ["lua", "Lua"],
    ["scripts", "Scripts"],
  ]);

  const JUNK_BASENAMES = new Set([".ds_store", "thumbs.db", "desktop.ini"]);

  const PRECOMPRESSED_EXTS = new Set([
    "wem", "bnk", "acb", "awb", "ogg", "mp3", "m4a", "aac",
    "png", "jpg", "jpeg", "webp", "gif", "mp4", "mov", "zip",
  ]);

  const utf8Decoder = typeof TextDecoder !== "undefined"
    ? new TextDecoder("utf-8", { fatal: false })
    : null;

  function resolveJSZip(explicitJSZip) {
    if (explicitJSZip) return explicitJSZip;
    if (rootScope && typeof rootScope.JSZip === "function") return rootScope.JSZip;
    if (typeof require === "function") {
      try {
        return require("../../vendor/jszip.min.js");
      } catch (_) {}
    }
    throw new Error("Không tìm thấy thư viện JSZip để xử lý tệp nén.");
  }

  function decodeZipFileName(bytes) {
    if (typeof bytes === "string") return bytes;
    if (!bytes) return "";
    const u8 = bytes instanceof Uint8Array ? bytes : Uint8Array.from(bytes);
    if (utf8Decoder) {
      return utf8Decoder.decode(u8);
    }
    let out = "";
    for (let i = 0; i < u8.length; i += 1) {
      out += String.fromCharCode(u8[i]);
    }
    try {
      return decodeURIComponent(escape(out));
    } catch (_) {
      return out;
    }
  }

  function cleanSlashes(rawPath) {
    return String(rawPath || "")
      .replace(/\\/g, "/")
      .replace(/\/+/g, "/")
      .replace(/^(\.\/)+/, "")
      .replace(/^\/+/, "");
  }

  function isJunkPath(rawPath, isDir) {
    if (isDir) return true;
    const cleaned = cleanSlashes(rawPath);
    if (!cleaned || cleaned.endsWith("/")) return true;
    const segments = cleaned.split("/");
    for (let i = 0; i < segments.length; i += 1) {
      const seg = segments[i];
      if (!seg || seg === "." || seg === "..") return true;
      if (seg.toLowerCase() === "__macosx") return true;
    }
    const base = segments[segments.length - 1].toLowerCase();
    if (JUNK_BASENAMES.has(base) || base.startsWith("._")) return true;
    return false;
  }

  function computeSharedRootPrefixCount(filePaths) {
    if (!Array.isArray(filePaths) || filePaths.length === 0) return 0;
    const splitList = filePaths.map((p) => cleanSlashes(p).split("/"));
    let minLen = splitList[0].length;
    for (let i = 1; i < splitList.length; i += 1) {
      if (splitList[i].length < minLen) minLen = splitList[i].length;
    }
    let prefixCount = 0;
    // Always keep at least 1 segment (the filename itself)
    while (prefixCount < minLen - 1) {
      const candidate = splitList[0][prefixCount];
      if (!candidate) break;
      const candLower = candidate.toLowerCase();
      if (candLower === "resources" || KNOWN_AOV_SUBDIRS.has(candLower)) {
        break;
      }
      let allMatch = true;
      for (let i = 1; i < splitList.length; i += 1) {
        if (splitList[i][prefixCount] !== candidate) {
          allMatch = false;
          break;
        }
      }
      if (!allMatch) break;
      prefixCount += 1;
    }
    return prefixCount;
  }

  function normalizeEntryPath(rawPath, sharedRootPrefixCount) {
    const cleaned = cleanSlashes(rawPath);
    if (!cleaned || cleaned.endsWith("/")) return "";
    const parts = cleaned.split("/").filter((s) => s && s !== ".");
    if (parts.length === 0) return "";

    // Case 1: Contains explicit Resources/ segment (case-insensitive)
    let resIdx = -1;
    for (let i = 0; i < parts.length; i += 1) {
      if (parts[i].toLowerCase() === "resources") {
        resIdx = i;
        break;
      }
    }
    if (resIdx >= 0) {
      let rest = parts.slice(resIdx + 1);
      while (rest.length > 0 && rest[0].toLowerCase() === "resources") {
        rest = rest.slice(1);
      }
      if (rest.length === 0) return "";
      const firstLower = rest[0].toLowerCase();
      if (KNOWN_AOV_SUBDIRS.has(firstLower)) {
        rest[0] = KNOWN_AOV_SUBDIRS.get(firstLower);
      }
      return "Resources/" + rest.join("/");
    }

    // Case 2: Contains known AOV Resources subdirectory anywhere before filename
    for (let i = 0; i < parts.length - 1; i += 1) {
      const lower = parts[i].toLowerCase();
      if (KNOWN_AOV_SUBDIRS.has(lower)) {
        const rest = parts.slice(i);
        rest[0] = KNOWN_AOV_SUBDIRS.get(lower);
        return "Resources/" + rest.join("/");
      }
    }

    // Case 3: Strip shared single-child wrapper folders at root and prepend Resources/
    const stripN = Math.max(0, Math.min(sharedRootPrefixCount || 0, parts.length - 1));
    const sliced = parts.slice(stripN);
    if (sliced.length === 0) return "";
    const headLower = sliced[0].toLowerCase();
    if (KNOWN_AOV_SUBDIRS.has(headLower)) {
      sliced[0] = KNOWN_AOV_SUBDIRS.get(headLower);
    }
    return "Resources/" + sliced.join("/");
  }

  function getCompressionOptions(path) {
    const idx = path.lastIndexOf(".");
    const ext = idx >= 0 ? path.slice(idx + 1).toLowerCase() : "";
    if (PRECOMPRESSED_EXTS.has(ext)) {
      return { compression: "STORE" };
    }
    return { compression: "DEFLATE", compressionOptions: { level: 6 } };
  }

  const MAX_ARCHIVE_BYTES = 64 * 1024 * 1024;
  const MAX_EXPANDED_BYTES = 128 * 1024 * 1024;
  const MAX_ARCHIVE_FILES = 5000;

  function assertArchiveBytes(input) {
    const n = Number(input && (input.byteLength ?? input.size));
    if (!Number.isFinite(n) || n <= 0 || n > MAX_ARCHIVE_BYTES) {
      throw new Error("Tệp không hợp lệ hoặc vượt giới hạn 64 MB.");
    }
  }

  function assertZipBudget(zip) {
    let total = 0, count = 0;
    zip.forEach(function (path, entry) {
      if (entry.dir) return;
      count++;
      const original = String(entry.unsafeOriginalName || path).replace(/\\/g, "/");
      if (original.split("/").includes("..") || /^\/|^[a-z]:\//i.test(original)) {
        throw new Error("Tệp ZIP chứa đường dẫn không an toàn.");
      }
      const n = Number(entry._data && entry._data.uncompressedSize);
      if (!Number.isSafeInteger(n) || n < 0) throw new Error("Không xác định được kích thước giải nén.");
      total += n;
      if (total > MAX_EXPANDED_BYTES || count > MAX_ARCHIVE_FILES) {
        throw new Error("Gói ZIP vượt 128 MB sau giải nén hoặc 5.000 tệp.");
      }
    });
    return total;
  }

  async function toUint8ArrayInput(input) {
    if (input instanceof Uint8Array) return input;
    if (input instanceof ArrayBuffer) return new Uint8Array(input);
    if (ArrayBuffer.isView(input)) {
      return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
    }
    if (input && typeof input.arrayBuffer === "function") {
      assertArchiveBytes(input);
      const buf = await input.arrayBuffer();
      return new Uint8Array(buf);
    }
    throw new Error("Định dạng đầu vào tệp nén không hợp lệ.");
  }

  async function normalizeZipArchive(input, options) {
    const opts = options || {};
    const JSZipCtor = resolveJSZip(opts.JSZip);
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;
    const rawBytes = await toUint8ArrayInput(input);
    assertArchiveBytes(rawBytes);

    if (onProgress) onProgress(8, "Đang đọc cấu trúc gói .zip...");
    let sourceZip;
    try {
      sourceZip = await JSZipCtor.loadAsync(rawBytes, {
        decodeFileName: decodeZipFileName,
      });
    } catch (err) {
      throw new Error("Tệp .zip không hợp lệ hoặc đã bị hỏng: " + (err && err.message ? err.message : "lỗi giải nén"));
    }

    assertZipBudget(sourceZip);
    const validEntries = [];
    const skippedJunk = [];

    sourceZip.forEach(function (relPath, entryObj) {
      if (isJunkPath(relPath, entryObj.dir)) {
        if (!entryObj.dir) skippedJunk.push(relPath);
        return;
      }
      validEntries.push({ rawPath: relPath, entry: entryObj });
    });

    if (validEntries.length === 0) {
      throw new Error("Gói .zip không có tệp nội dung hợp lệ nào sau khi lọc file rác.");
    }

    // Only compute shared prefix for paths without explicit Resources/ or known subdirs
    const nonExplicitPaths = [];
    for (let i = 0; i < validEntries.length; i += 1) {
      const parts = cleanSlashes(validEntries[i].rawPath).split("/").filter(Boolean);
      const hasRes = parts.some((s) => s.toLowerCase() === "resources");
      const hasSub = parts.slice(0, -1).some((s) => KNOWN_AOV_SUBDIRS.has(s.toLowerCase()));
      if (!hasRes && !hasSub) {
        nonExplicitPaths.push(validEntries[i].rawPath);
      }
    }
    const sharedPrefix = computeSharedRootPrefixCount(nonExplicitPaths);

    const outZip = new JSZipCtor();
    const entriesMap = new Map();
    const mappings = [];
    let changedPathCount = 0;
    let duplicateCollapsedCount = 0;

    for (let i = 0; i < validEntries.length; i += 1) {
      const item = validEntries[i];
      const normPath = normalizeEntryPath(item.rawPath, sharedPrefix);
      if (!normPath) {
        skippedJunk.push(item.rawPath);
        continue;
      }
      const bytes = await item.entry.async("uint8array");
      if (bytes.byteLength > MAX_EXPANDED_BYTES) throw new Error("Tệp giải nén vượt giới hạn.");
      const existed = entriesMap.has(normPath);
      if (existed) {
        const prev = entriesMap.get(normPath);
        // Keep larger binary payload if two dirty source paths collapse into one normalized path
        if (bytes.byteLength >= prev.byteLength) {
          entriesMap.set(normPath, bytes);
        }
        duplicateCollapsedCount += 1;
      } else {
        entriesMap.set(normPath, bytes);
      }
      if (cleanSlashes(item.rawPath) !== normPath) {
        changedPathCount += 1;
      }
      mappings.push({
        from: item.rawPath,
        to: normPath,
        size: bytes.byteLength,
        status: cleanSlashes(item.rawPath) === normPath ? "unchanged" : "normalized",
      });
      if (onProgress && (i % 10 === 0 || i === validEntries.length - 1)) {
        const pct = 15 + Math.round(((i + 1) / validEntries.length) * 55);
        onProgress(pct, "Đang chuẩn hoá: " + normPath);
      }
    }

    entriesMap.forEach(function (bytes, path) {
      outZip.file(path, bytes, Object.assign({ createFolders: false }, getCompressionOptions(path)));
    });

    const stats = {
      sourceFilesCount: validEntries.length,
      outputFilesCount: entriesMap.size,
      changedPathCount: changedPathCount,
      skippedJunkCount: skippedJunk.length,
      duplicateCollapsedCount: duplicateCollapsedCount,
    };

    return {
      zip: outZip,
      entriesMap: entriesMap,
      mappings: mappings,
      skippedJunk: skippedJunk,
      stats: stats,
      toUint8Array: async function (progressCb) {
        const cb = typeof progressCb === "function" ? progressCb : onProgress;
        return outZip.generateAsync(
          { type: "uint8array" },
          function (meta) {
            if (cb) {
              const p = 70 + Math.round((meta.percent || 0) * 0.3);
              cb(Math.min(100, p), "Đang đóng gói .zip chuẩn Resources/...");
            }
          }
        );
      },
    };
  }

  const exported = {
    KNOWN_AOV_SUBDIRS: KNOWN_AOV_SUBDIRS,
    decodeZipFileName: decodeZipFileName,
    cleanSlashes: cleanSlashes,
    isJunkPath: isJunkPath,
    computeSharedRootPrefixCount: computeSharedRootPrefixCount,
    normalizeEntryPath: normalizeEntryPath,
    getCompressionOptions: getCompressionOptions,
    normalizeZipArchive: normalizeZipArchive,
    assertArchiveBytes, assertZipBudget, MAX_EXPANDED_BYTES, MAX_ARCHIVE_FILES, MAX_ARCHIVE_BYTES,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
  }
  if (rootScope) {
    rootScope.DTHModNormalizer = exported;
  }
})(typeof window !== "undefined" ? window : globalThis);
