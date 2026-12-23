/**
 * DTHub AOV Mod Merger (Additive Merge Engine)
 * Gop cong don nhieu goi .zip mod Lien Quan thanh 1 goi chuan Resources/:
 *  - Khong tao file (2), (3) hay thu muc phu.
 *  - Trung byte 100% -> giu 1 ban.
 *  - .json -> Deep Additive Merge (Object de quy + Array cong don khu trung lap sau).
 *  - Van ban (.txt, .xml, .ini, .cfg, .lua, .plist, .csv, .yaml, .properties) -> noi cong don + loc dong/khoi lap.
 *  - Am thanh/Anh/Nhi phan (.bnk, .wem, .ogg, .wav, .png, .bytes, .assetbundle...) -> Uint8Array nguyen ven, giu ban byte lon hon.
 */
(function (rootScope) {
  "use strict";

  const TEXT_CONFIG_EXTS = new Set([
    "txt", "xml", "ini", "cfg", "lua", "plist", "csv",
    "yaml", "yml", "properties", "conf", "toml",
  ]);

  const STRUCTURAL_LINES = new Set([
    "{", "}", "[", "]", "(", ")", "end", "else", "then",
    "</dict>", "</array>", "</plist>", "</xml>", "---",
  ]);

  const utf8Encoder = new TextEncoder();
  const utf8Decoder = new TextDecoder("utf-8", { fatal: false });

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

  function getExt(path) {
    const idx = String(path || "").lastIndexOf(".");
    return idx >= 0 ? String(path).slice(idx + 1).toLowerCase() : "";
  }

  function isJsonPath(path) {
    return getExt(path) === "json";
  }

  function isTextConfigPath(path) {
    return TEXT_CONFIG_EXTS.has(getExt(path));
  }

  function areUint8ArraysEqual(a, b) {
    if (a === b) return true;
    if (!a || !b || a.byteLength !== b.byteLength) return false;
    for (let i = 0; i < a.byteLength; i += 1) {
      if (a[i] !== b[i]) return false;
    }
    return true;
  }

  function stripBom(str) {
    if (str && str.charCodeAt(0) === 0xfeff) {
      return str.slice(1);
    }
    return str;
  }

  function isPlainObject(val) {
    return val !== null && typeof val === "object" && !Array.isArray(val);
  }

  function canonicalSerialize(val) {
    if (val === null || typeof val !== "object") {
      return JSON.stringify(val);
    }
    if (Array.isArray(val)) {
      return "[" + val.map(canonicalSerialize).join(",") + "]";
    }
    const keys = Object.keys(val).sort();
    return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalSerialize(val[k])).join(",") + "}";
  }

  function deepAdditiveMergeJson(baseVal, incomingVal) {
    if (Array.isArray(baseVal) && Array.isArray(incomingVal)) {
      const merged = [];
      const seen = new Set();
      const pushUnique = function (item) {
        const key = canonicalSerialize(item);
        if (!seen.has(key)) {
          seen.add(key);
          merged.push(item);
        }
      };
      for (let i = 0; i < baseVal.length; i += 1) pushUnique(baseVal[i]);
      for (let j = 0; j < incomingVal.length; j += 1) pushUnique(incomingVal[j]);
      return merged;
    }

    if (isPlainObject(baseVal) && isPlainObject(incomingVal)) {
      const out = Object.assign({}, baseVal);
      const keys = Object.keys(incomingVal);
      for (let i = 0; i < keys.length; i += 1) {
        const k = keys[i];
        if (k === "__proto__" || k === "constructor" || k === "prototype") continue;
        if (Object.prototype.hasOwnProperty.call(out, k)) {
          out[k] = deepAdditiveMergeJson(out[k], incomingVal[k]);
        } else {
          out[k] = incomingVal[k];
        }
      }
      return out;
    }

    if (incomingVal === undefined || incomingVal === null) {
      return baseVal;
    }
    return incomingVal;
  }

  function mergeTextBytes(bytesA, bytesB) {
    const textA = stripBom(utf8Decoder.decode(bytesA)).replace(/\r\n/g, "\n");
    const textB = stripBom(utf8Decoder.decode(bytesB)).replace(/\r\n/g, "\n");
    const trimA = textA.trim();
    const trimB = textB.trim();

    if (!trimB) return bytesA;
    if (!trimA) return bytesB;
    if (textA.includes(trimB)) return utf8Encoder.encode(textA);
    if (textB.includes(trimA)) return utf8Encoder.encode(textB);

    const blocksA = textA.split(/\n{2,}/);
    const blocksB = textB.split(/\n{2,}/);
    const seenBlocks = new Set(blocksA.map((blk) => blk.trim()).filter(Boolean));
    const seenLines = new Set();

    const linesA = textA.split("\n");
    for (let i = 0; i < linesA.length; i += 1) {
      const lineTrim = linesA[i].trim();
      if (lineTrim && !STRUCTURAL_LINES.has(lineTrim)) {
        seenLines.add(lineTrim);
      }
    }

    const appendedBlocks = [];
    for (let i = 0; i < blocksB.length; i += 1) {
      const rawBlk = blocksB[i];
      const blkTrim = rawBlk.trim();
      if (!blkTrim || seenBlocks.has(blkTrim)) continue;

      const blkLines = rawBlk.split("\n");
      const keptLines = [];
      let hasMeaningfulLine = false;
      for (let j = 0; j < blkLines.length; j += 1) {
        const line = blkLines[j];
        const lt = line.trim();
        if (!lt) {
          keptLines.push(line);
          continue;
        }
        if (STRUCTURAL_LINES.has(lt)) {
          keptLines.push(line);
          continue;
        }
        if (!seenLines.has(lt)) {
          seenLines.add(lt);
          keptLines.push(line);
          hasMeaningfulLine = true;
        }
      }
      if (hasMeaningfulLine || keptLines.some((l) => l.trim().length > 0)) {
        seenBlocks.add(blkTrim);
        appendedBlocks.push(keptLines.join("\n"));
      }
    }

    if (appendedBlocks.length === 0) {
      return utf8Encoder.encode(textA);
    }

    const baseOut = textA.replace(/\n+$/, "");
    const extraOut = appendedBlocks.join("\n").replace(/^\n+/, "");
    return utf8Encoder.encode(baseOut + "\n" + extraOut);
  }

  function mergeJsonBytes(bytesA, bytesB) {
    const rawA = stripBom(utf8Decoder.decode(bytesA)).trim();
    const rawB = stripBom(utf8Decoder.decode(bytesB)).trim();
    if (!rawB) return bytesA;
    if (!rawA) return bytesB;

    try {
      const objA = JSON.parse(rawA);
      const objB = JSON.parse(rawB);
      const merged = deepAdditiveMergeJson(objA, objB);
      return utf8Encoder.encode(JSON.stringify(merged, null, 2));
    } catch (_) {
      return mergeTextBytes(bytesA, bytesB);
    }
  }

  function mergeBinaryBytes(bytesA, bytesB) {
    // Tuyet doi khong decode UTF-8 lam hong byte am thanh (.bnk, .wem, .ogg, .wav)
    return bytesB.byteLength > bytesA.byteLength ? bytesB : bytesA;
  }

  async function mergeModPackages(packagesList, options) {
    if (!Array.isArray(packagesList) || packagesList.length === 0) {
      throw new Error("Vui lòng chọn ít nhất 1 gói .zip để gộp.");
    }

    const opts = options || {};
    const normalizer = getNormalizer(opts.normalizer);
    const JSZipCtor = getJSZip(opts.JSZip);
    const onProgress = typeof opts.onProgress === "function" ? opts.onProgress : null;

    if (packagesList.length > 12) throw new Error("Mỗi lượt chỉ hỗ trợ tối đa 12 gói.");
    const mergedMap = new Map();
    let additiveCollisionsCount = 0;
    let exactDedupedCount = 0;
    let jsonMergedCount = 0;
    let textMergedCount = 0;
    let binaryLargerKeptCount = 0;
    let skippedJunkTotal = 0;

    for (let pIdx = 0; pIdx < packagesList.length; pIdx += 1) {
      const pkg = packagesList[pIdx];
      const pkgName = (pkg && pkg.name) || ("Goi_mod_" + (pIdx + 1) + ".zip");
      const basePct = Math.round((pIdx / packagesList.length) * 68);
      if (onProgress) {
        onProgress(basePct, "Đang xử lý gói: " + pkgName, pkgName);
      }

      const inputData = pkg && (pkg.bytes || pkg.file || pkg.blob || pkg.data || pkg);
      const normResult = await normalizer.normalizeZipArchive(inputData, {
        JSZip: JSZipCtor,
      });
      skippedJunkTotal += normResult.stats.skippedJunkCount || 0;

      normResult.entriesMap.forEach(function (incomingBytes, normPath) {
        if (!mergedMap.has(normPath)) {
          mergedMap.set(normPath, incomingBytes);
          return;
        }

        const existingBytes = mergedMap.get(normPath);
        if (areUint8ArraysEqual(existingBytes, incomingBytes)) {
          exactDedupedCount += 1;
          return;
        }

        additiveCollisionsCount += 1;
        if (isJsonPath(normPath)) {
          mergedMap.set(normPath, mergeJsonBytes(existingBytes, incomingBytes));
          jsonMergedCount += 1;
        } else if (isTextConfigPath(normPath)) {
          mergedMap.set(normPath, mergeTextBytes(existingBytes, incomingBytes));
          textMergedCount += 1;
        } else {
          mergedMap.set(normPath, mergeBinaryBytes(existingBytes, incomingBytes));
          binaryLargerKeptCount += 1;
        }
      });

      let mergedSize = 0;
      mergedMap.forEach((bytes) => { mergedSize += bytes.byteLength; });
      if (mergedSize > normalizer.MAX_EXPANDED_BYTES || mergedMap.size > normalizer.MAX_ARCHIVE_FILES) throw new Error("Kết quả gộp vượt giới hạn 128 MB hoặc 5.000 tệp.");
      if (onProgress) {
        const donePct = Math.round(((pIdx + 1) / packagesList.length) * 70);
        onProgress(donePct, "Đã gộp xong: " + pkgName, pkgName);
      }
    }

    const outZip = new JSZipCtor();
    mergedMap.forEach(function (bytes, path) {
      outZip.file(path, bytes, Object.assign({ createFolders: false }, normalizer.getCompressionOptions(path)));
    });

    const outputBytes = await outZip.generateAsync(
      { type: "uint8array" },
      function (meta) {
        if (onProgress) {
          const pct = 70 + Math.round((meta.percent || 0) * 0.3);
          onProgress(Math.min(100, pct), "Đang đóng gói file kết quả...", "DTHub_Merged_Mod.zip");
        }
      }
    );

    const fileName = opts.outputName || "DTHub_AOV_Merged_Mod.zip";
    return {
      outputBytes: outputBytes,
      fileName: fileName,
      entriesMap: mergedMap,
      stats: {
        mergedPackagesCount: packagesList.length,
        outputFilesCount: mergedMap.size,
        additiveCollisionsCount: additiveCollisionsCount,
        exactDedupedCount: exactDedupedCount,
        jsonMergedCount: jsonMergedCount,
        textMergedCount: textMergedCount,
        binaryLargerKeptCount: binaryLargerKeptCount,
        skippedJunkTotal: skippedJunkTotal,
        outputByteLength: outputBytes.byteLength,
      },
    };
  }

  const exported = {
    isJsonPath: isJsonPath,
    isTextConfigPath: isTextConfigPath,
    areUint8ArraysEqual: areUint8ArraysEqual,
    deepAdditiveMergeJson: deepAdditiveMergeJson,
    mergeJsonBytes: mergeJsonBytes,
    mergeTextBytes: mergeTextBytes,
    mergeBinaryBytes: mergeBinaryBytes,
    mergeModPackages: mergeModPackages,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
  }
  if (rootScope) {
    rootScope.DTHModMerger = exported;
  }
})(typeof window !== "undefined" ? window : globalThis);
