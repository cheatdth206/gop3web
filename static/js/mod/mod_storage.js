/**
 * DTHub AOV Mod Storage (IndexedDB Wrapper + Repository Adapter)
 * Tach lop adapter rieng biet de de dang ket noi REST API / Supabase Storage ve sau.
 * Toan bo file mod (.zip / .3105 / .ipa) luu cuc bo trong IndexedDB cua trinh duyet.
 */
(function (rootScope) {
  "use strict";

  const DB_NAME = "dthub_mod_aov_v1";
  const DB_VERSION = 1;
  const STORE_META = "mod_catalog";
  const STORE_BIN = "mod_binaries";

  const CATEGORIES = [
    { id: "all", label: "Tất cả" },
    { id: "skin-aov-hok", label: "Skin AOV-HOK" },
    { id: "skin-che", label: "Skin Chế" },
    { id: "cam-xa", label: "Cam Xa" },
    { id: "mod-map", label: "Mod Map" },
    { id: "menu-3105", label: "Menu 3105" },
    { id: "ipa-inject", label: "IPA Inject" },
  ];

  const CAM_LEVELS = [
    { value: "", label: "Chọn mức cam (Tất cả)" },
    { value: "Cam Xa Mức 1", label: "Cam Xa Mức 1 (Nhẹ 10%)" },
    { value: "Cam Xa Mức 2", label: "Cam Xa Mức 2 (Trung 20%)" },
    { value: "Cam Xa Siêu Rộng", label: "Cam Xa Siêu Rộng (35%)" },
  ];

  function getJSZip() {
    if (rootScope && typeof rootScope.JSZip === "function") return rootScope.JSZip;
    if (typeof require === "function") return require("../../vendor/jszip.min.js");
    throw new Error("Thiếu thư viện JSZip.");
  }

  function createTinyValidPngBytes() {
    // Valid 1x1 gold (#C5A059) PNG image encoded directly as bytes
    return new Uint8Array([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
      0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
      0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
      0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
      0xde, 0x00, 0x00, 0x00, 0x0c, 0x49, 0x44, 0x41,
      0x54, 0x08, 0xd7, 0x63, 0xd8, 0x8e, 0x99, 0x04,
      0x00, 0x03, 0x3b, 0x01, 0x1e, 0x6b, 0x52, 0xbe,
      0x68, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4e,
      0x44, 0xae, 0x42, 0x60, 0x82,
    ]);
  }

  function createTinyValidWavBytes(durationMs, freqHz) {
    const sampleRate = 8000;
    const ms = Math.max(80, durationMs || 220);
    const freq = freqHz || 523.25;
    const numSamples = Math.floor((sampleRate * ms) / 1000);
    const dataSize = numSamples;
    const buf = new ArrayBuffer(44 + dataSize);
    const view = new DataView(buf);
    const writeStr = function (offset, str) {
      for (let i = 0; i < str.length; i += 1) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + dataSize, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate, true);
    view.setUint16(32, 1, true);
    view.setUint16(34, 8, true); // 8-bit unsigned
    writeStr(36, "data");
    view.setUint32(40, dataSize, true);
    const out = new Uint8Array(buf);
    for (let i = 0; i < numSamples; i += 1) {
      const env = 1 - i / numSamples;
      const sample = Math.sin((2 * Math.PI * freq * i) / sampleRate) * env;
      out[44 + i] = Math.max(0, Math.min(255, Math.round(128 + sample * 48)));
    }
    return out;
  }

  function generateId() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return "mod_" + crypto.randomUUID().slice(0, 12);
    }
    return "mod_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 8);
  }

  class MemoryFallbackAdapter {
    constructor() {
      this._meta = new Map();
      this._bins = new Map();
    }
    async listMods() {
      return Array.from(this._meta.values()).sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
    }
    async getModMeta(id) {
      return this._meta.get(id) || null;
    }
    async getModBinary(id) {
      return this._bins.get(id) || null;
    }
    async createMod(meta, uint8Bytes) {
      const id = meta.id || generateId();
      const now = Date.now();
      const bytes = uint8Bytes instanceof Uint8Array ? uint8Bytes : new Uint8Array(uint8Bytes || 0);
      const record = Object.assign({}, meta, {
        id: id,
        sizeBytes: bytes.byteLength,
        createdAt: meta.createdAt || now,
        updatedAt: now,
      });
      this._meta.set(id, record);
      this._bins.set(id, bytes);
      return record;
    }
    async updateMod(id, patch, optionalBytes) {
      const existing = this._meta.get(id);
      if (!existing) throw new Error("Không tìm thấy gói mod để cập nhật.");
      let sizeBytes = existing.sizeBytes;
      if (optionalBytes) {
        const bytes = optionalBytes instanceof Uint8Array ? optionalBytes : new Uint8Array(optionalBytes);
        this._bins.set(id, bytes);
        sizeBytes = bytes.byteLength;
      }
      const updated = Object.assign({}, existing, patch, {
        id: id,
        sizeBytes: sizeBytes,
        updatedAt: Date.now(),
      });
      this._meta.set(id, updated);
      return updated;
    }
    async deleteMod(id) {
      this._meta.delete(id);
      this._bins.delete(id);
    }
    async clearAllMods() {
      this._meta.clear();
      this._bins.clear();
    }
    async getUsageStats() {
      let totalBytes = 0;
      this._bins.forEach((b) => {
        totalBytes += b.byteLength || 0;
      });
      return {
        backend: "Memory",
        count: this._meta.size,
        usedBytes: totalBytes,
        quotaBytes: 0,
      };
    }
  }

  class IndexedDbModAdapter {
    constructor() {
      this._dbPromise = null;
      this._fallback = null;
    }

    _openDb() {
      if (typeof indexedDB === "undefined") {
        if (!this._fallback) this._fallback = new MemoryFallbackAdapter();
        return Promise.resolve(null);
      }
      if (this._dbPromise) return this._dbPromise;
      this._dbPromise = new Promise((resolve) => {
        try {
          const req = indexedDB.open(DB_NAME, DB_VERSION);
          req.onupgradeneeded = function (event) {
            const db = event.target.result;
            if (!db.objectStoreNames.contains(STORE_META)) {
              const store = db.createObjectStore(STORE_META, { keyPath: "id" });
              store.createIndex("category", "category", { unique: false });
              store.createIndex("createdAt", "createdAt", { unique: false });
            }
            if (!db.objectStoreNames.contains(STORE_BIN)) {
              db.createObjectStore(STORE_BIN, { keyPath: "id" });
            }
          };
          req.onsuccess = function (event) {
            resolve(event.target.result);
          };
          req.onerror = () => {
            if (!this._fallback) this._fallback = new MemoryFallbackAdapter();
            resolve(null);
          };
        } catch (_) {
          if (!this._fallback) this._fallback = new MemoryFallbackAdapter();
          resolve(null);
        }
      });
      return this._dbPromise;
    }

    async listMods() {
      const db = await this._openDb();
      if (!db) return this._fallback.listMods();
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_META, "readonly");
        const req = tx.objectStore(STORE_META).getAll();
        req.onsuccess = function () {
          const items = Array.isArray(req.result) ? req.result : [];
          items.sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
          resolve(items);
        };
        req.onerror = function () {
          reject(req.error || new Error("Lỗi đọc danh sách Kho Mod."));
        };
      });
    }

    async getModMeta(id) {
      const db = await this._openDb();
      if (!db) return this._fallback.getModMeta(id);
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_META, "readonly");
        const req = tx.objectStore(STORE_META).get(id);
        req.onsuccess = function () {
          resolve(req.result || null);
        };
        req.onerror = function () {
          reject(req.error || new Error("Lỗi đọc thông tin gói mod."));
        };
      });
    }

    async getModBinary(id) {
      const db = await this._openDb();
      if (!db) return this._fallback.getModBinary(id);
      return new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_BIN, "readonly");
        const req = tx.objectStore(STORE_BIN).get(id);
        req.onsuccess = function () {
          const rec = req.result;
          if (!rec || !rec.bytes) return resolve(null);
          if (rec.bytes instanceof Uint8Array) return resolve(rec.bytes);
          resolve(new Uint8Array(rec.bytes));
        };
        req.onerror = function () {
          reject(req.error || new Error("Lỗi đọc dữ liệu tệp mod."));
        };
      });
    }

    async createMod(meta, uint8Bytes) {
      const db = await this._openDb();
      if (!db) return this._fallback.createMod(meta, uint8Bytes);
      const id = meta.id || generateId();
      const now = Date.now();
      const bytes = uint8Bytes instanceof Uint8Array ? uint8Bytes : new Uint8Array(uint8Bytes || 0);
      const record = {
        id: id,
        name: String(meta.name || "Gói Mod Không Tên").trim(),
        hero: String(meta.hero || "").trim(),
        skin: String(meta.skin || "").trim(),
        category: String(meta.category || "skin-aov-hok"),
        camLevel: String(meta.camLevel || ""),
        format: String(meta.format || ".zip"),
        fileName: String(meta.fileName || (id + ".zip")),
        sizeBytes: bytes.byteLength,
        fileCount: Number(meta.fileCount || 1),
        description: String(meta.description || "").trim(),
        isSample: Boolean(meta.isSample),
        createdAt: meta.createdAt || now,
        updatedAt: now,
      };
      return new Promise((resolve, reject) => {
        const tx = db.transaction([STORE_META, STORE_BIN], "readwrite");
        tx.objectStore(STORE_META).put(record);
        tx.objectStore(STORE_BIN).put({ id: id, bytes: bytes });
        tx.oncomplete = function () {
          resolve(record);
        };
        tx.onerror = function () {
          reject(tx.error || new Error("Không thể lưu gói mod vào IndexedDB."));
        };
      });
    }

    async updateMod(id, patch, optionalBytes) {
      const db = await this._openDb();
      if (!db) return this._fallback.updateMod(id, patch, optionalBytes);
      const existing = await this.getModMeta(id);
      if (!existing) throw new Error("Không tìm thấy gói mod để cập nhật.");
      const bytes = optionalBytes
        ? (optionalBytes instanceof Uint8Array ? optionalBytes : new Uint8Array(optionalBytes))
        : null;
      const updated = Object.assign({}, existing, patch, {
        id: id,
        sizeBytes: bytes ? bytes.byteLength : existing.sizeBytes,
        updatedAt: Date.now(),
      });
      return new Promise((resolve, reject) => {
        const stores = bytes ? [STORE_META, STORE_BIN] : [STORE_META];
        const tx = db.transaction(stores, "readwrite");
        tx.objectStore(STORE_META).put(updated);
        if (bytes) {
          tx.objectStore(STORE_BIN).put({ id: id, bytes: bytes });
        }
        tx.oncomplete = function () {
          resolve(updated);
        };
        tx.onerror = function () {
          reject(tx.error || new Error("Không thể cập nhật gói mod."));
        };
      });
    }

    async deleteMod(id) {
      const db = await this._openDb();
      if (!db) return this._fallback.deleteMod(id);
      return new Promise((resolve, reject) => {
        const tx = db.transaction([STORE_META, STORE_BIN], "readwrite");
        tx.objectStore(STORE_META).delete(id);
        tx.objectStore(STORE_BIN).delete(id);
        tx.oncomplete = function () {
          resolve();
        };
        tx.onerror = function () {
          reject(tx.error || new Error("Không thể xoá gói mod."));
        };
      });
    }

    async clearAllMods() {
      const db = await this._openDb();
      if (!db) return this._fallback.clearAllMods();
      return new Promise((resolve, reject) => {
        const tx = db.transaction([STORE_META, STORE_BIN], "readwrite");
        tx.objectStore(STORE_META).clear();
        tx.objectStore(STORE_BIN).clear();
        tx.oncomplete = function () {
          resolve();
        };
        tx.onerror = function () {
          reject(tx.error || new Error("Không thể xoá dữ liệu Kho Mod."));
        };
      });
    }

    async getUsageStats() {
      const items = await this.listMods();
      let usedBytes = 0;
      for (let i = 0; i < items.length; i += 1) {
        usedBytes += Number(items[i].sizeBytes || 0);
      }
      let quotaBytes = 0;
      if (typeof navigator !== "undefined" && navigator.storage && typeof navigator.storage.estimate === "function") {
        try {
          const est = await navigator.storage.estimate();
          quotaBytes = Number(est.quota || 0);
        } catch (_) {}
      }
      return {
        backend: "IndexedDB",
        count: items.length,
        usedBytes: usedBytes,
        quotaBytes: quotaBytes,
      };
    }
  }

  async function buildSampleZipBytes(filesObj) {
    const JSZipCtor = getJSZip();
    const zip = new JSZipCtor();
    const entries = Object.keys(filesObj);
    for (let i = 0; i < entries.length; i += 1) {
      const p = entries[i];
      zip.file(p, filesObj[p]);
    }
    return zip.generateAsync({ type: "uint8array" });
  }

  async function seedSampleMods(adapter) {
    const repo = adapter || defaultAdapter;
    const pngBytes = createTinyValidPngBytes();
    const wavShort = createTinyValidWavBytes(140, 523.25);
    const wavLong = createTinyValidWavBytes(320, 659.25);

    const nakZip = await buildSampleZipBytes({
      "Resources/Databin/hero_skin_effects.json": JSON.stringify({
        modGroup: "Nakroth AOV-HOK",
        effects: ["eff_nakroth_dimension_slash", "eff_common_recall_gold"],
        heroes: {
          nakroth: { skinId: 15009, particleLevel: "SSS", voiceBank: "Nakroth_Dim.bnk" },
        },
      }, null, 2),
      "Resources/Ages/skill_timeline.xml": "<SkillTimeline>\n  <Track name=\"Nakroth_Ulti\" duration=\"1.4s\" />\n</SkillTimeline>\n",
      "Resources/Config/ui_buttons.cfg": "btn_skill1=nak_dim_1\nbtn_recall=recall_hok_gold\n",
      "Resources/Sound/Hero_Voice.wav": wavShort,
      "Resources/UI/nakroth_badge.png": pngBytes,
    });

    const muradZip = await buildSampleZipBytes({
      "Resources/Databin/hero_skin_effects.json": JSON.stringify({
        modGroup: "Murad Skin Che",
        effects: ["eff_common_recall_gold", "eff_murad_cyber_phantom"],
        heroes: {
          murad: { skinId: 13107, particleLevel: "SS+", voiceBank: "Murad_Cyber.bnk" },
        },
      }, null, 2),
      "Resources/Ages/skill_timeline.xml": "<SkillTimeline>\n  <Track name=\"Nakroth_Ulti\" duration=\"1.4s\" />\n  <Track name=\"Murad_AoAnhTram\" duration=\"1.8s\" />\n</SkillTimeline>\n",
      "Resources/Config/ui_buttons.cfg": "btn_recall=recall_hok_gold\nbtn_skill3=murad_phantom_3\n",
      "Resources/Sound/Hero_Voice.wav": wavLong,
      "Resources/UI/murad_badge.png": pngBytes,
    });

    const camZip = await buildSampleZipBytes({
      "Resources/Databin/camera_profile.json": JSON.stringify({
        cameraPreset: "Cam Xa Mức 1",
        fovMultiplier: 1.12,
        pitchOffset: 2.5,
      }, null, 2),
      "Resources/Config/camera_override.ini": "[Camera]\nDistanceScale=1.12\nSmoothDamping=true\n",
    });

    const mapZip = await buildSampleZipBytes({
      "Resources/Scene/winter_arena_lighting.json": JSON.stringify({
        theme: "Bình Nguyên Tuyết Phủ",
        snowParticles: true,
        fogDensity: 0.14,
      }, null, 2),
      "Resources/Texture/snow_floor_tile.png": pngBytes,
    });

    const menuBaseZip = await buildSampleZipBytes({
      "Resources/UI/menu_3105_layout.json": JSON.stringify({
        overlayTitle: "DTHub Menu 3105",
        toggles: ["fps_unlock_120", "show_avatar_frame"],
      }, null, 2),
      "Resources/Lua/menu_hook.lua": "-- Menu 3105 safe hook\nlocal cfg = { fps = 120 }\nreturn cfg\n",
    });

    let menu3105Bytes = menuBaseZip;
    if (rootScope && rootScope.DTHModCrypto3105) {
      const packed = await rootScope.DTHModCrypto3105.packZipTo3105(menuBaseZip, { useWebAesGcm: false });
      menu3105Bytes = packed.outputBytes;
    }

    const specs = [
      {
        name: "Nakroth Thứ Nguyên Vệ Thần (AOV-HOK)",
        hero: "Nakroth",
        skin: "Thứ Nguyên Vệ Thần",
        category: "skin-aov-hok",
        camLevel: "",
        format: ".zip",
        fileName: "Nakroth_ThuNguyenVeThan_Resources.zip",
        fileCount: 5,
        description: "Gói mẫu chuẩn Resources/ có JSON hiệu ứng, XML chiêu thức, PNG & WAV nghe thử.",
        isSample: true,
        bytes: nakZip,
      },
      {
        name: "Murad Siêu Việt Cyber (Skin Chế)",
        hero: "Murad",
        skin: "Siêu Việt Cyber",
        category: "skin-che",
        camLevel: "",
        format: ".zip",
        fileName: "Murad_SieuVietCyber_Resources.zip",
        fileCount: 5,
        description: "Trùng đường dẫn JSON/XML/WAV với gói Nakroth để test gộp cộng dồn không mất tiếng.",
        isSample: true,
        bytes: muradZip,
      },
      {
        name: "Cam Xa Mức 1 — Chuẩn Leo Rank",
        hero: "All Heroes",
        skin: "Camera 10%",
        category: "cam-xa",
        camLevel: "Cam Xa Mức 1",
        format: ".zip",
        fileName: "CamXa_Muc1_Resources.zip",
        fileCount: 2,
        description: "Góc nhìn cao nhẹ 10%, dễ bao quát đường sông và gank bụi.",
        isSample: true,
        bytes: camZip,
      },
      {
        name: "Mod Map Tuyết Phủ Mùa Đông",
        hero: "Arena",
        skin: "Winter Map",
        category: "mod-map",
        camLevel: "",
        format: ".zip",
        fileName: "ModMap_Winter_Resources.zip",
        fileCount: 2,
        description: "Thay đổi ánh sáng và họa tiết nền bản đồ Bình Nguyên Vô Tận.",
        isSample: true,
        bytes: mapZip,
      },
      {
        name: "Menu 3105 FPS 120Hz (Gói .3105)",
        hero: "System",
        skin: "Menu 3105",
        category: "menu-3105",
        camLevel: "",
        format: ".3105",
        fileName: "Menu_FPS120.3105",
        fileCount: 2,
        description: "Tệp .3105 mẫu có thể giải nén sang .zip trực tiếp tại mục Chuyển Đổi.",
        isSample: true,
        bytes: menu3105Bytes,
      },
    ];

    const created = [];
    for (let i = 0; i < specs.length; i += 1) {
      const s = specs[i];
      const rec = await repo.createMod(s, s.bytes);
      created.push(rec);
    }
    return created;
  }

  const defaultAdapter = new IndexedDbModAdapter();

  const exported = {
    CATEGORIES: CATEGORIES,
    CAM_LEVELS: CAM_LEVELS,
    IndexedDbModAdapter: IndexedDbModAdapter,
    MemoryFallbackAdapter: MemoryFallbackAdapter,
    repository: defaultAdapter,
    seedSampleMods: seedSampleMods,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
  }
  if (rootScope) {
    rootScope.DTHModStorage = exported;
  }
})(typeof window !== "undefined" ? window : globalThis);
