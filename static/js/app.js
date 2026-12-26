
// ==========================================
// HOISTED MODULE-LEVEL STATE & CONSTANTS (Zero-TDZ Guarantee)
// ==========================================
const ACTIVE_QR_STORAGE_KEY = "dth_active_qr_order";
const DTH_CART_STORAGE_KEY = "dth_cart_items";
const DTH_CART_MAX_ITEMS = 10;
const TICKER_CACHE_ITEMS_KEY = "dth_recent_history_items";
const TICKER_CACHE_TS_KEY = "dth_recent_history_ts";
const TICKER_CACHE_TTL_MS = 60000;
const TICKER_POLL_INTERVAL_MS = 240000;
const LEADERBOARD_CACHE_DATA_KEY = "dth_leaderboard_data";
const LEADERBOARD_CACHE_TS_KEY = "dth_leaderboard_ts";
const LEADERBOARD_CACHE_TTL_MS = 20000;
const LEADERBOARD_LIVE_POLL_MS = 20000;
const LEADERBOARD_REFRESH_COOLDOWN_MS = 5000;
const CATALOG_VERSION_STORAGE_KEY = "dth_catalog_version";
const CATALOG_POLL_INTERVAL_MS = 45000;
const UTILITY_COLLAPSED_STORAGE_KEY = "dth_utility_strip_collapsed";
const UTILITY_COLLAPSED_ALT_KEY = "dth_utility_collapsed_v1";
const NOTIF_READ_STORAGE_KEY = "dth_notif_read_ids_v1";
const CONFETTI_DONE_STORAGE_KEY = "dth_confetti_done_v1";
const MXH_CACHE_STORAGE_KEY = "dth_mxh_services";
const MXH_CACHE_TS_STORAGE_KEY = "dth_mxh_services_ts";
const MXH_CACHE_VER_STORAGE_KEY = "dth_mxh_services_ver";
const PREMIUM_CACHE_STORAGE_KEY = "dth_premium_services";
const PREMIUM_CACHE_TS_STORAGE_KEY = "dth_premium_services_ts";
const PREMIUM_CACHE_VER_STORAGE_KEY = "dth_premium_services_ver";
const TOOLS_BUILTIN_SUBTOOLS = ["story-card", "extract-uid", "tiktok-dl", "qr-studio", "affiliate"];
const TOOLS_EMBED_CONFIG = {
  "bio-builder": { path: "/tao-bio-mien-phi", title: "Tạo Bio Cá Nhân /u/" },
  "lq-name": { path: "/tao-ten-ki-tu-dac-biet-lien-quan", title: "Tên Kí Tự LQ & Font Bio" },
  "lq-pk": { path: "/pk-do-hot-lien-quan", title: "PK Độ Hot 1v1" },
  "tiktok-audit": { path: "/cham-diem-kenh-tiktok", title: "Bác Sĩ Kênh TikTok" },
  "hashtags": { path: "/hashtag-xu-huong", title: "Hashtag Xu Hướng 24h" },
  "pool-pot": { path: "/tao-gop-quy", title: "Góp Quỹ Chung VietQR" },
  "avatar-frame": { path: "/tao-khung-avatar", title: "Khung Avatar VIP" },
  "shadowban-check": { path: "/kiem-tra-shadowban-tiktok", title: "Check Shadowban TikTok" },
  "channel-income": { path: "/tinh-thu-nhap-kenh", title: "Tính Thu Nhập Kênh TikTok & YouTube" },
  "hotlike-check": { path: "/kiem-tra-do-hot-lien-quan", title: "Check UID Liên Quân" },
  "link-check": { path: "/kiem-tra-link-cong-khai", title: "Kiểm Tra Link Công Khai" },
  "mod-aov": { path: "/mod-aov", title: "Kho & Gộp Mod Liên Quân (.zip / .3105)" },
};
const TOOLS_SUBTOOL_ALIASES = {
  "story-card": "story-card",
  sharecard: "story-card",
  "share-card": "story-card",
  storycard: "story-card",
  story: "story-card",
  "extract-uid": "extract-uid",
  uid: "extract-uid",
  "get-uid": "extract-uid",
  "object-id": "extract-uid",
  "tiktok-dl": "tiktok-dl",
  tiktok: "tiktok-dl",
  "tiktok-downloader": "tiktok-dl",
  "qr-studio": "qr-studio",
  qr: "qr-studio",
  qrcode: "qr-studio",
  "tao-qr": "qr-studio",
  affiliate: "affiliate",
  aff: "affiliate",
  ref: "affiliate",
  "hoa-hong": "affiliate",
  "kiem-hoa-hong": "affiliate",
  "bio-builder": "bio-builder",
  bio: "bio-builder",
  "tao-bio": "bio-builder",
  "tao-bio-mien-phi": "bio-builder",
  "lq-name": "lq-name",
  "ten-ki-tu": "lq-name",
  "ki-tu-dac-biet": "lq-name",
  "tao-ten-ki-tu-dac-biet-lien-quan": "lq-name",
  "lq-pk": "lq-pk",
  pk: "lq-pk",
  "pk-do-hot": "lq-pk",
  "pk-do-hot-lien-quan": "lq-pk",
  "tiktok-audit": "tiktok-audit",
  audit: "tiktok-audit",
  "cham-diem-kenh-tiktok": "tiktok-audit",
  "bac-si-tiktok": "tiktok-audit",
  hashtags: "hashtags",
  hashtag: "hashtags",
  "hashtag-xu-huong": "hashtags",
  "pool-pot": "pool-pot",
  poolpot: "pool-pot",
  "gop-quy": "pool-pot",
  "tao-gop-quy": "pool-pot",
  "avatar-frame": "avatar-frame",
  avatar: "avatar-frame",
  "khung-avatar": "avatar-frame",
  "tao-khung-avatar": "avatar-frame",
  "shadowban-check": "shadowban-check",
  "kiem-tra-shadowban-tiktok": "shadowban-check",
  shadowban: "shadowban-check",
  "channel-income": "channel-income",
  "tinh-thu-nhap-kenh": "channel-income",
  "hotlike-check": "hotlike-check",
  "kiem-tra-do-hot-lien-quan": "hotlike-check",
  "link-check": "link-check",
  "link-doctor": "link-check",
  "kiem-tra-link-cong-khai": "link-check",
  "mod-aov": "mod-aov",
  "kho-mod": "mod-aov",
  "gop-mod": "mod-aov",
};
const ZALO_SYNC_INPUT_IDS = [
  "hotLikeZalo",
  "csZaloInput",
  "locketZaloInput",
  "mxhZaloInput",
  "premZaloInput",
  "cartZaloInput",
  "gcZaloInput",
  "affiliateZaloInput",
];
const ZALO_REQUIRED_ERROR_MSG =
  "Vui lòng nhập số điện thoại Zalo thật (10 số đầu 03, 05, 07, 08, 09) để tạo đơn, tích điểm VIP và nhận bảo hành!";
const SHARE_CARD_SITE_URL = "https://dth206.vercel.app";
const AFFILIATE_REF_STORAGE_KEY = "dth_affiliate_ref";
const AFFILIATE_REF_EXP_KEY = "dth_affiliate_ref_exp";
const AFFILIATE_REF_TTL_MS = 30 * 24 * 60 * 60 * 1000;
const PRIVACY_CONSENT_STORAGE_KEY = "dth_privacy_consent_v1";
const PRIVACY_CONSENT_VERSION = "v2";
const PRIVACY_DSAR_ALLOWED_TYPES = ["access", "rectify", "delete_mask", "withdraw_consent"];
const MXH_QTY_PRESETS = [100, 500, 1000, 2000, 5000, 10000];
const MXH_VALID_ACTIONS = ["all", "like", "follow", "view", "share", "comment"];
const MXH_ACTION_ALIASES = {
  sub: "follow",
  subscribe: "follow",
  follower: "follow",
  followers: "follow",
  tim: "like",
  heart: "like",
  reaction: "like",
  views: "view",
  cmt: "comment",
  comments: "comment",
  shares: "share",
};
const MXH_PLATFORM_KEYS = [
  "tiktok",
  "facebook",
  "instagram",
  "youtube",
  "telegram",
  "threads",
  "twitter",
  "shopee",
];
const SOCIAL_ALL_PLATFORM_KEYS = [
  "tiktok",
  "facebook",
  "instagram",
  "youtube",
  "telegram",
  "threads",
  "twitter",
  "shopee",
  "locket",
];
const MXH_PLATFORM_LABELS = {
  tiktok: "TikTok",
  facebook: "Facebook",
  instagram: "Instagram",
  youtube: "YouTube",
  telegram: "Telegram",
  threads: "Threads",
  twitter: "Twitter (X)",
  shopee: "Shopee",
  locket: "Locket Gold",
};
const MXH_PLATFORM_ALIASES = {
  tiktok: "tiktok",
  tt: "tiktok",
  facebook: "facebook",
  fb: "facebook",
  instagram: "instagram",
  ig: "instagram",
  insta: "instagram",
  youtube: "youtube",
  yt: "youtube",
  telegram: "telegram",
  tg: "telegram",
  threads: "threads",
  twitter: "twitter",
  x: "twitter",
  "twitter (x)": "twitter",
  "twitter/x": "twitter",
  "x/twitter": "twitter",
  shopee: "shopee",
  locket: "locket",
  "locket gold": "locket",
};
const MXH_PLATFORM_DOMAINS = {
  youtube: ["youtube.com", "m.youtube.com", "music.youtube.com", "gaming.youtube.com", "youtu.be", "youtube-nocookie.com"],
  tiktok: ["tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com", "t.tiktok.com", "tiktokv.com"],
  facebook: ["facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch", "fb.com", "fb.me"],
  threads: ["threads.net", "threads.com"],
  instagram: ["instagram.com", "instagr.am"],
  twitter: ["x.com", "twitter.com", "mobile.twitter.com", "t.co"],
  telegram: ["t.me", "telegram.me", "telegram.dog"],
  shopee: ["shopee.vn", "s.shopee.vn", "live.shopee.vn", "sv.shopee.vn", "vn.shp.ee", "shp.ee", "shopee.com"],
  locket: ["locket.cam", "locket.camera"],
};
const MXH_PLATFORM_ICONS = {
  tiktok: "fa-brands fa-tiktok",
  facebook: "fa-brands fa-facebook",
  instagram: "fa-brands fa-instagram",
  youtube: "fa-brands fa-youtube",
  telegram: "fa-brands fa-telegram",
  threads: "fa-brands fa-threads",
  twitter: "fa-brands fa-x-twitter",
  shopee: "fa-solid fa-bag-shopping",
  locket: "fa-solid fa-heart",
};
const MXH_LINK_KIND_LABELS = {
  video: "Video",
  post: "Bài viết",
  profile: "Trang cá nhân",
  live: "Livestream",
  story: "Story",
  product: "Sản phẩm",
  private_invite: "Link mời nhóm/kênh kín",
};
const GUIDE_VALID_TOPICS = [
  "all",
  "checkout",
  "lienquan",
  "locket",
  "mxh",
  "premium",
  "giftcode",
  "voucher",
  "lookup",
];

const gTabDataLoaded = {
  chungsuc: false,
  mxh: false,
  premium: false,
};
const gTabDataLoading = {
  chungsuc: false,
  mxh: false,
  premium: false,
};
const hasShownSuccessModal = {};


let isSubmittingOrder = false;
let gPaymentEndTime = 0;
let gPaymentClockOffset = 0;
let gCurrentOrderId = null;
let gConfig = {};
let gChungSucPackages = {};
let gSelectedCsPkg = "full_3_ruong";
let gLocketSelectedPkg = "with_dns";
let gLocketUser = null;
let gMxhFeatured = [];
let gMxhServices = [];
let gMxhSelectedService = null;
let gMxhPlatform = "tiktok";
let gMxhAction = "view";
let gMxhAutoDetectedUrl="",gMxhManualLinkFilter=false,gMxhQuickGroup="recommend",gMxhSortMode="recommend",gMxhQuickTotal=0;
let gPayForMeControlsBound = false;
let gStorefrontBoostInited = false;
let gMxhOrigin = "all";
let gCurrentOrder = null;
let gHotlikeMaintenanceState = { is_maintenance: false, reason: "" };
let gPayPollTimer = null;
let gCountdownTimer = null;
let gOrderTrackingTimer = null;
let gTrackedOrderId = "";
let gTrackedOrderStatus = "";
let gTrackingRequestInFlight = false;
let isCsSubmitting = false;
let gExistingCustomerData = null;
let isLocketSubmitting = false;
let isMxhSubmitting = false;
let gLookupEnterDelegated = false;
let gActivePollingOrderId = null;
let gActivePollAttempts = 0;
let gPaymentPollingStartedAt = 0;
let gPaymentCheckInFlight = false;
let gPaymentCheckStartedAt = 0;
let gPaymentCheckAbortCtrl = null;
let gPaymentPollingStopped = false;
let gPaymentVisBound = false;
let gLastPayPollInterval = 0;
let gLiveTickerTimer = null;
let gLiveTickerVisBound = false;
let gLiveTickerIdlePaused = false;
const CLIENT_IDLE_PAUSE_MS = 5 * 60 * 1000;
let lastUserInteractionAt = Date.now();
let gClientLastActivityAt = lastUserInteractionAt;
let gClientActivityBound = false;
const gClientWakeCallbacks = new Set();
let gKnownCatalogVersion = "";
let gCatalogPollTimer = null;
let gCatalogPollInFlight = false;
let gCatalogLastPollAt = 0;
let gCatalogLiveBound = false;
let gLeaderboardLiveTimer = null;
let gLeaderboardVisBound = false;
let gLeaderboardRefreshCooldownUntil = 0;
let gLeaderboardRefreshCountdownTimer = null;
let gLeaderboardFetchSeq = 0;
const gLeaderboardPrevSnapshot = { month: null, all_time: null };
let gActiveFreeTool = "story-card";
let gToolsStudioBound = false;
let gToolsEmbedMessageBound = false;
let gToolsThemeObserverBound = false;
let gCurrentEmbedToolUrl = "";
let gToolEmbedLoaderTimer = null;
const VIP_CHECK_CACHE_TTL_MS = 5 * 60 * 1000;
const gVipCheckInFlight = new Map();
const HOME_VIP_ACCENT_SCALE = [
  "stone",
  "bronze",
  "silver",
  "gold",
  "champagne",
  "platinum",
  "obsidian",
  "diamond",
  "sovereign",
];
const HOME_VIP_SAVED_ZALO_KEYS = [
  "dth_last_zalo",
  "dth_zalo_phone",
  "dth_zalo",
  "zalo_phone",
];
const HOME_VIP_SIM_MIN = 20000;
const HOME_VIP_SIM_MAX = 2000000;
const HOME_VIP_SIM_STEP = 10000;
const HOME_VIP_DEFAULT_SIM_AMOUNT = 200000;
let gVipPublicEnabled = !(typeof window !== "undefined" && window.gVipInitialMeta && window.gVipInitialMeta.vip_enabled === false);
let gHomeVipEnabled = gVipPublicEnabled;
let gVipMaxDiscountPct =
  typeof window !== "undefined" && window.gVipInitialMeta && Number(window.gVipInitialMeta.vip_max_discount_pct) > 0
    ? Math.round(Number(window.gVipInitialMeta.vip_max_discount_pct))
    : 25;
let gHomeVipMaxPct = gVipMaxDiscountPct;
let gHomeVipMinPct =
  typeof window !== "undefined" && window.gVipInitialMeta && Number(window.gVipInitialMeta.vip_min_discount_pct) > 0
    ? Math.round(Number(window.gVipInitialMeta.vip_min_discount_pct))
    : 2;
let gHomeVipTiers = [];
let gHomeVipTiersLoaded = false;
let gHomeVipTiersPromise = null;
let gHomeVipActivePhone = "";
let gHomeVipLastCheck = null;
let gHomeVipSimAmount = HOME_VIP_DEFAULT_SIM_AMOUNT;
let gHomeVipPanelBound = false;
let gVipPublicMetaSynced = false;
let gVipPublicMetaPromise = null;
let gCurrentVideoTab = "shadowrocket";
let gVipPaidOrder = null;
let gPremiumServices = {};
let gSelectedPremPlatform = "";
let gSelectedPremPkg = "";
let isPremSubmitting = false;
let gWakeLock = null;
let gVipDebounceTimers = {};
let gLeaderboardPeriod = "month";
let gLeaderboardCache = null;
let gLeaderboardCacheTs = 0;
let gLeaderboardLoading = false;
let gMxhServicesPromise = null;
let gMxhCatalogLoadError = false;
let gMxhCatalogLoadSequence = 0;
const MXH_CATALOG_TIMEOUT_MS = 12000;
let gCsPackagesPromise = null;
let gPremServicesPromise = null;
let gZaloSyncBound = false;
let gMxhPickerSearch = "";
let gMxhPickerFilter = "all";
let gMxhPickerCollapsed = false;
let gMxhPickerBound = false;
let gMxhLastFilteredServices = [];
const MXH_INITIAL_VISIBLE_COUNT = 4;
const MXH_RENDER_CHUNK_SIZE = 24;
let gMxhFilteredServices = [];
let gMxhRenderedCount = 0;
let gMxhScrollRafPending = false;
let gMxhListScrollBound = false;
let gIsInitialBootSwitch = false;
let gSuppressNextTabScroll = false;
let gIdleBootTasksScheduled = false;
const gTabModuleInited = {
  hotlike: false,
  chungsuc: false,
  locket: false,
  mxh: false,
  premium: false,
  lookup: false,
  tools: false,
  guide: false,
  top: false,
  vip: false,
  giftcode: false,
};
let gMxhSuppressSelectChange = false;
let gLinkDoctorTimer = null;
let gLinkDoctorAbortCtrl = null;
let gLinkDoctorReqSeq = 0;
let gLinkDoctorLastState = null;
let gLinkDoctorLastUrl = "";
let gLinkDoctorAcknowledged = false;
let gLinkDoctorSoftWarnedUrl = "";
let gLinkDoctorAutoSwitchGuard = new Set();
let gMxhLinkInFlightKey = "";
let gMxhLinkCompletedKey = "";
let gMxhLinkDoctorBound = false;
let gMxhLinkType = "all";
let gMxhNeedPreset = "";
let gLastMxhLinkKind = "";
let gPendingPasteSwitch = null;
let gNotifItemsCache = [];
let gNotifLoadedAt = 0;
let gNotifFetchPromise = null;
let gNotifBound = false;
let gDthUiEnhancementsBound = false;
let gAffiliateHubBound = false;
let gAffiliateLastData = null;
let gGuideInited = false;
let gGuideActiveTopic = "all";
let gGuideSearchQuery = "";
let gLookupOrderStoreSeq = 0;
let gPrivacyConsentBound = false;
let gLegalPageInited = false;

// ==========================================
// CENTRAL CURRENCY BRIDGE (window.DTHCurrency) & MICRO-INTERACTIONS
// ==========================================
function formatDthPrice(vndAmount, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  if (typeof window !== "undefined" && window.DTHCurrency && typeof window.DTHCurrency.formatPrice === "function") {
    try {
      return window.DTHCurrency.formatPrice(vndAmount, opts);
    } catch (_) {}
  }
  const num = Number(vndAmount);
  const safeNum = Number.isFinite(num) ? num : 0;
  const isNeg = safeNum < 0;
  const abs = Math.abs(safeNum);
  const prefix = opts.prefix != null ? String(opts.prefix) : (isNeg ? "-" : "");
  const suffix = opts.suffix != null ? String(opts.suffix) : "";
  let cur = "VND";
  try {
    const saved = localStorage.getItem("dth_currency_v1") || localStorage.getItem("dth_currency");
    if (saved === "USD") cur = "USD";
  } catch (_) {}
  if (opts.currency === "USD" || (opts.currency !== "VND" && cur === "USD")) {
    const usd = abs / 25500;
    if (abs === 0) return `${prefix}$0.00${suffix}`;
    if (usd < 0.0001) return `${prefix}<$0.0001${suffix}`;
    if (usd < 0.01) return `${prefix}$${usd.toFixed(4)}${suffix}`;
    return `${prefix}$${usd.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",")}${suffix}`;
  }
  if (abs > 0 && abs < 100 && !Number.isInteger(abs)) {
    const rounded = Math.round((abs + Number.EPSILON) * 100) / 100;
    const txt = Number.isInteger(rounded) ? rounded.toLocaleString("vi-VN") : rounded.toFixed(2).replace(/\.?0+$/, "");
    return `${prefix}${txt}đ${suffix}`;
  }
  return `${prefix}${Math.round(abs).toLocaleString("vi-VN")}đ${suffix}`;
}
window.formatDthPrice = formatDthPrice;

function formatVnd(vndAmount, options = {}) {
  return formatDthPrice(vndAmount, options);
}
window.formatVnd = formatVnd;

function pyBankerRound(num) {
  const n = Number(num);
  if (!Number.isFinite(n)) return 0;
  const sign = n < 0 ? -1 : 1;
  const abs = Math.abs(n);
  const fl = Math.floor(abs);
  const diff = abs - fl;
  if (Math.abs(diff - 0.5) < 1e-12) {
    return sign * (fl % 2 === 0 ? fl : fl + 1);
  }
  return sign * Math.round(abs);
}

function pyRoundToStep(val, step = 1000) {
  const num = Number(val);
  if (!Number.isFinite(num)) return 0;
  let rounded = pyBankerRound(num);
  const s = Math.trunc(Number(step) || 0);
  if (s > 0) {
    rounded = pyBankerRound(rounded / s) * s;
  }
  return Math.max(0, rounded);
}
window.pyRoundToStep = pyRoundToStep;

function applyVipDiscountVnd(baseAmount, vipPct, minAmount = 1000, roundStep = 1000) {
  const amt = Math.max(0, Math.trunc(Number(baseAmount) || 0));
  const pct = Math.max(0, Math.min(50, Math.trunc(Number(vipPct) || 0)));
  if (pct <= 0 || amt <= 0) return amt;
  const minAmt = Math.trunc(Number(minAmount) || 0);
  const step = Math.trunc(Number(roundStep) || 0);
  if (step > 0) {
    const discounted = amt - Math.floor((amt * pct) / 100);
    return Math.max(minAmt, pyRoundToStep(discounted, step));
  }
  return Math.max(minAmt, Math.ceil((amt * (100 - pct)) / 100));
}
window.applyVipDiscountVnd = applyVipDiscountVnd;

function sanitizeSafeDomId(rawId) {
  if (rawId === false || rawId === null || rawId === undefined) return "";
  const s = String(rawId).trim();
  if (!s || s === "false" || s === "null" || s === "undefined") return "";
  return s;
}

function setSafeDomId(el, rawId) {
  if (!el) return;
  const cleanId = sanitizeSafeDomId(rawId);
  if (cleanId) {
    el.id = cleanId;
  } else {
    el.removeAttribute("id");
  }
}

function stripInvalidDomIds(root = document) {
  if (!root || typeof root.querySelectorAll !== "function") return;
  root.querySelectorAll('[id="false"], [id=""]').forEach((el) => {
    el.removeAttribute("id");
  });
}

function setElementVndPrice(el, vndAmount, options = {}) {
  if (!el) return;
  const num = Number(vndAmount);
  const safeNum = Number.isFinite(num) ? num : 0;
  el.setAttribute("data-vnd", String(safeNum));
  if (options.prefix) el.setAttribute("data-vnd-prefix", String(options.prefix));
  else el.removeAttribute("data-vnd-prefix");
  if (options.suffix) el.setAttribute("data-vnd-suffix", String(options.suffix));
  else el.removeAttribute("data-vnd-suffix");
  el.textContent = formatDthPrice(safeNum, options);
}

function renderPayModalAmountDisplay(el, vndAmount, fallbackFormatted = "") {
  if (!el) return;
  const num = Number(vndAmount);
  const safeNum = Number.isFinite(num) && num >= 0 ? Math.round(num) : 0;
  const vndText = fallbackFormatted || `${safeNum.toLocaleString("vi-VN")}đ`;
  let isUsd = false;
  try {
    isUsd = Boolean(
      typeof window !== "undefined" &&
      window.DTHCurrency &&
      typeof window.DTHCurrency.getCurrency === "function" &&
      window.DTHCurrency.getCurrency() === "USD"
    );
  } catch (_) {}
  if (isUsd && safeNum > 0) {
    el.textContent = `${vndText} (${formatDthPrice(safeNum, { currency: "USD" })})`;
  } else {
    el.textContent = vndText;
  }
}

function setInputValidationState(inputEl, state, msg = "") {
  if (!inputEl) return;
  let normalizedState = "clear";
  if (state === true) {
    normalizedState = "valid";
  } else if (state === false) {
    normalizedState = "invalid";
  } else if (state !== null && state !== undefined && state !== "") {
    const strState = String(state).trim().toLowerCase();
    if (strState === "valid" || strState === "true") normalizedState = "valid";
    else if (strState === "invalid" || strState === "false" || strState === "error") normalizedState = "invalid";
    else normalizedState = "clear";
  }

  const inputHost = inputEl.closest(".dth-input-wrap");
  const host = inputEl.id === "affiliateZaloInput" ? inputEl.closest(".input-with-action") || inputHost : inputHost;
  const container = (host && host.parentElement) || inputEl.parentElement;
  const anchor = host || inputEl;
  const escapedId = inputEl.id
    ? (typeof CSS !== "undefined" && typeof CSS.escape === "function"
        ? CSS.escape(inputEl.id)
        : String(inputEl.id).replace(/"/g, '\\"'))
    : "";
  const existingHint = container
    ? (escapedId
        ? container.querySelector(`.dth-inline-validation-hint[data-for="${escapedId}"]`)
        : container.querySelector(".dth-inline-validation-hint:not([data-for])"))
    : null;

  if (normalizedState === "valid") {
    inputEl.classList.remove("is-invalid-input", "input-shake-error");
    inputEl.classList.add("is-valid-input");
    inputEl.setAttribute("aria-invalid", "false");
    if (existingHint) existingHint.remove();
  } else if (normalizedState === "invalid") {
    inputEl.classList.remove("is-valid-input");
    inputEl.classList.remove("is-invalid-input");
    void inputEl.offsetWidth;
    inputEl.classList.add("is-invalid-input");
    inputEl.setAttribute("aria-invalid", "true");
    if (msg && container && anchor) {
      let hintEl = existingHint;
      if (!hintEl) {
        hintEl = document.createElement("div");
        hintEl.className = "dth-inline-validation-hint zalo-field-error";
        hintEl.setAttribute("role", "alert");
        hintEl.setAttribute("aria-live", "polite");
        if (inputEl.id) hintEl.setAttribute("data-for", inputEl.id);
        anchor.insertAdjacentElement("afterend", hintEl);
      }
      hintEl.innerHTML = `<i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> <span>${escapeHtmlSafe(msg)}</span>`;
    } else if (!msg && existingHint) {
      existingHint.remove();
    }
  } else {
    inputEl.classList.remove("is-valid-input", "is-invalid-input", "input-shake-error");
    inputEl.setAttribute("aria-invalid", "false");
    if (existingHint) existingHint.remove();
  }
}

function refreshAllCurrencyDisplays() {
  try {
    if (window.DTHCurrency && typeof window.DTHCurrency.applyToRoot === "function") {
      window.DTHCurrency.applyToRoot(document);
    } else {
      // The full currency suite is lazy; do not leave home prices in VND
      // while a returning customer has explicitly selected USD.
      document.querySelectorAll(".dth-svc-card__price[data-vnd]").forEach(el => {
        const amount = Number(el.getAttribute("data-vnd"));
        if (Number.isFinite(amount)) el.textContent = formatDthPrice(amount, {
          prefix: el.getAttribute("data-vnd-prefix") || "",
          suffix: el.getAttribute("data-vnd-suffix") || ""
        });
      });
    }
  } catch (_) {}
  try { if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary(); } catch (_) {}
  try {
    if (gChungSucPackages && Object.keys(gChungSucPackages).length > 0) {
      document.querySelectorAll("#csPackagesList .cs-pkg-card").forEach((card) => {
        const pkg = gChungSucPackages[card.dataset.id];
        const priceEl = card.querySelector(".pkg-price");
        if (pkg && priceEl && Number(pkg.price) > 0) {
          setElementVndPrice(priceEl, Number(pkg.price));
        }
      });
      if (typeof updateCsSummary === "function") updateCsSummary();
    }
  } catch (_) {}
  try { if (typeof updateLocketSummary === "function") updateLocketSummary(); } catch (_) {}
  try {
    document.querySelectorAll("#mxhServerList .mxh-radio-row[data-service-id]").forEach((row) => {
      const priceEl = row.querySelector(".mxh-radio-price");
      const rawAttr = priceEl ? (priceEl.getAttribute("data-vnd-unit") || priceEl.getAttribute("data-vnd")) : null;
      const rawVnd = rawAttr !== null && rawAttr !== "" ? Number(rawAttr) : NaN;
      if (priceEl && Number.isFinite(rawVnd)) {
        priceEl.removeAttribute("data-vnd");
        priceEl.setAttribute("data-currency-managed", "1");
        priceEl.textContent = `${formatDthPrice(Math.round(rawVnd * 1000))} / 1k`;
        const unitEl=row.querySelector(".mxh-radio-unit");if(unitEl)unitEl.textContent=`${formatMxhUnitPriceText(rawVnd)} / lượt`;
      }
    });
    const catalogSel = document.getElementById("mxhCatalogSelect");
    if (catalogSel && Array.isArray(gMxhServices) && gMxhServices.length > 0) {
      const svcById = new Map(gMxhServices.map((s) => [String(s.service_id), s]));
      let visibleIdx = 0;
      Array.from(catalogSel.options).forEach((opt) => {
        if (!opt.value) return;
        const s = svcById.get(String(opt.value));
        if (!s) return;
        const meta = parseMxhServiceMeta(s);
        const maintTag = meta.isMaintenance ? "[Bảo trì] " : "";
        const badgeText = !meta.isMaintenance && visibleIdx === 0 ? "RẺ NHẤT: " : "";
        opt.textContent = `${maintTag}${badgeText}[${meta.unitLabel}] ${meta.cleanTitle}`;
        visibleIdx += 1;
      });
    }
    const mxhUnitEl = document.getElementById("mxhUnitPrice");
    if (typeof updateMxhCalloutCards === "function" && gMxhSelectedService) {
      updateMxhCalloutCards(gMxhSelectedService);
    } else if (mxhUnitEl && gMxhSelectedService) {
      const rawUnitAttr = mxhUnitEl.getAttribute("data-vnd-unit") || mxhUnitEl.getAttribute("data-vnd");
      const rawUnit = rawUnitAttr !== null && rawUnitAttr !== "" ? Number(rawUnitAttr) : NaN;
      if (Number.isFinite(rawUnit) && rawUnit > 0) {
        mxhUnitEl.removeAttribute("data-vnd");
        mxhUnitEl.setAttribute("data-currency-managed", "1");
        mxhUnitEl.textContent = formatMxhUnitPriceText(rawUnit);
      }
    }
    if (typeof updateMxhSummary === "function" && gMxhSelectedService) updateMxhSummary();
  } catch (_) {}
  try {
    document.querySelectorAll("#premPackagesGrid .prem-pkg-card .pkg-price[data-vnd]").forEach((el) => {
      const vnd = Number(el.getAttribute("data-vnd"));
      if (Number.isFinite(vnd)) el.textContent = formatDthPrice(vnd);
    });
    if (typeof updatePremiumSummary === "function") updatePremiumSummary();
  } catch (_) {}
  try { if (typeof renderCartModalBody === "function") renderCartModalBody(); } catch (_) {}
  try { if (typeof renderMobileSheetCart === "function") renderMobileSheetCart(); } catch (_) {}
  try {
    const mobileSheet = document.getElementById("mobileBottomSheet");
    const mobileSummaryPane = document.getElementById("mobileSheetSummaryPane");
    if (mobileSheet && !mobileSheet.hidden && mobileSummaryPane && !mobileSummaryPane.hidden && typeof renderMobileSheetSummary === "function") {
      renderMobileSheetSummary();
    }
  } catch (_) {}
  try {
    const payModalAmountEl = document.getElementById("payModalAmount");
    if (payModalAmountEl) {
      const rawExact = Number(payModalAmountEl.dataset.vndExact ?? (gCurrentOrder ? gCurrentOrder.amount : NaN));
      if (Number.isFinite(rawExact) && rawExact > 0) {
        renderPayModalAmountDisplay(payModalAmountEl, rawExact, gCurrentOrder?.amount_formatted || "");
      }
    }
  } catch (_) {}
  try {
    if (typeof renderLeaderboard === "function" && gLeaderboardCache) {
      renderLeaderboard(gLeaderboardCache);
    }
  } catch (_) {}
  try { if (typeof renderVipAboveFoldStrip === "function") renderVipAboveFoldStrip(gHomeVipLastCheck); } catch (_) {}
  try { if (typeof renderHomeVipPassCard === "function") renderHomeVipPassCard(gHomeVipLastCheck); } catch (_) {}
  try { if (typeof renderHomeVipTierGrid === "function") renderHomeVipTierGrid(); } catch (_) {}
  try { if (typeof renderHomeVipSimulator === "function") renderHomeVipSimulator(); } catch (_) {}
  try { if (typeof renderRecentOrdersSuggestion === "function") renderRecentOrdersSuggestion(); } catch (_) {}
  try { if (typeof syncMobileStickyCheckout === "function") syncMobileStickyCheckout(); } catch (_) {}
}

if (typeof window !== "undefined") {
  window.addEventListener("dth:currency-changed", refreshAllCurrencyDisplays);
}

let gPrivacyDataPurged = false, gPrivacyUnloadGuardBound = false, gTickerItemsMem = null, gTickerTsMem = 0;
const canPersistPassiveStorage = () => !gPrivacyDataPurged && !window.__dthPrivacyPurged && hasStoredPrivacyConsent();
const isLandingStep1 = () => Boolean(document.body?.classList.contains("lh-landing-body") && !document.body.classList.contains("lh-step2-open"));
function clearAllClientCookies() {
  let n = 0;
  try {
    const raw = document.cookie || "", h = location.hostname || "", ds = ["", h, "." + h], ps = ["/", location.pathname || "/"];
    if (!raw) return 0;
    raw.split(";").forEach((s) => {
      const k = s.split("=")[0].trim(); if (!k) return;
      n += 1;
      ps.forEach((p) => ds.forEach((d) => { document.cookie = `${k}=;expires=Thu, 01 Jan 1970 00:00:00 GMT;max-age=0;path=${p}${d ? ";domain=" + d : ""}`; }));
    });
  } catch (_) {}
  return n;
}

// ==========================================
// ORDER BACKUP & RECENT ORDERS (Chống mất đơn & Tra cứu nhanh)
// ==========================================
function getStoredMyOrders() {
  return window.dthRecentOrders ? window.dthRecentOrders.read() : [];
}

function saveRecentOrder(order) {
  const oid = order && (order.order_code || order.order_id);
  if (!oid || order.is_summary) return;
  try {
    const createdVal = order.created_at || order.created_time || new Date().toLocaleString("vi-VN");
    const st = String(order.status || "PENDING").toUpperCase();
    const numericAmt = Number(order.amount);
    const cleanAmt = Number.isFinite(numericAmt) ? numericAmt : 0;
    const prevList = getStoredMyOrders();
    const prev = prevList.find((o) => String(o.order_code || o.order_id || "").toUpperCase() === String(oid).toUpperCase()) || {};
    const entry = {
      order_id: String(oid).trim(),
      order_code: String(oid).trim(),
      service_type: order.service_type || prev.service_type || "",
      service_label: order.service_label || order.package_name || prev.service_label || "Dịch vụ",
      package_name: order.package_name || order.service_label || prev.package_name || "Dịch vụ",
      service_id: order.service_id || prev.service_id || "",
      service_key: order.service_key || order.hotlike_type || prev.service_key || "",
      package_id: order.package_id || prev.package_id || "",
      package_type: order.package_type || prev.package_type || "",
      platform: order.platform || prev.platform || "",
      target: order.target || order.uid || order.username || order.link || order.code || prev.target || "",
      uid: order.uid || prev.uid || "",
      username: order.username || prev.username || "",
      link: order.link || prev.link || "",
      code: order.code || prev.code || "",
      quantity: Number(order.quantity || order.turns || prev.quantity || 0) || 0,
      amount: cleanAmt || Number(prev.amount || 0) || 0,
      amount_formatted: order.amount_formatted || (cleanAmt > 0 ? `${cleanAmt.toLocaleString("vi-VN")}đ` : (prev.amount_formatted || "")),
      status: st,
      can_review: Boolean(order.can_review || st === "COMPLETED" || st === "DONE"),
      review_url: order.review_url || ((st === "COMPLETED" || st === "DONE") ? `/danh-gia?order=${encodeURIComponent(String(oid).trim())}` : ""),
      is_cart_batch: Boolean(order.is_cart_batch || String(oid).toUpperCase().startsWith("CART")),
      items: Array.isArray(order.items) ? order.items : (Array.isArray(prev.items) ? prev.items : undefined),
      created_at: createdVal,
      created_time: createdVal
    };
    window.dthRecentOrders?.save(entry);
    try { renderRecentOrdersSuggestion(); } catch (_) {}
    if (st === "COMPLETED" || st === "DONE") {
      try { triggerLightConfetti(oid); } catch (_) {}
    }
  } catch (e) {
    console.error("Could not save recent order:", e);
  }
}

function escapeHtmlSafe(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeHrefUrl(rawUrl, allowShadowrocket = false) {
  const s = String(rawUrl || "").trim();
  if (!s) return "#";
  if (s.startsWith("/")) return s;
  if (/^https?:\/\//i.test(s)) return s;
  if (allowShadowrocket && /^shadowrocket:\/\//i.test(s)) return s;
  return "#";
}

// ==========================================
// MANDATORY VN ZALO VALIDATION, CROSS-TAB SYNC & TACTILE SHAKE
// ==========================================
function normalizeVnZalo(rawVal) {
  if (rawVal === null || rawVal === undefined) return "";
  let s = String(rawVal).trim();
  if (!s) return "";
  s = s.replace(/[\s.\-()_]/g, "");
  if (s.startsWith("+84")) {
    s = "0" + s.slice(3);
  } else if (/^84\d{9}$/.test(s)) {
    s = "0" + s.slice(2);
  }
  return s;
}

function validateVnZaloValue(rawVal) {
  const norm = window.DTHPublicValidation?.normalizeVietnamMobile
    ? window.DTHPublicValidation.normalizeVietnamMobile(rawVal)
    : normalizeVnZalo(rawVal);
  if (!norm || !/^0[35789]\d{8}$/.test(norm)) {
    return { ok: false, normalized: norm, error: ZALO_REQUIRED_ERROR_MSG };
  }
  const blockedJunk = new Set(["0000000000", "0123456789", "0987654321"]);
  if (blockedJunk.has(norm) || /^0(\d)\1{8}$/.test(norm) || /^(\d)\1{9}$/.test(norm)) {
    return { ok: false, normalized: norm, error: ZALO_REQUIRED_ERROR_MSG };
  }
  return { ok: true, normalized: norm, error: "" };
}

function clearZaloInputError(inputEl) {
  if (!inputEl) return;
  inputEl.classList.remove("input-shake-error", "is-invalid-input");
  const check = validateVnZaloValue(inputEl.value);
  inputEl.classList.toggle("is-valid-input", Boolean(check.ok));
  inputEl.setAttribute("aria-invalid", "false");
  const inputHost = inputEl.closest(".dth-input-wrap");
  const host = inputEl.id === "affiliateZaloInput" ? inputEl.closest(".input-with-action") || inputHost : inputHost;
  const container = (host && host.parentElement) || inputEl.parentElement;
  if (container) {
    const existingErr = container.querySelector(`.zalo-field-error[data-for="${inputEl.id}"]`) || container.querySelector(".zalo-field-error");
    if (existingErr) existingErr.remove();
  }
}

function showZaloInputError(inputEl, message) {
  const msg = String(message || ZALO_REQUIRED_ERROR_MSG).trim() || ZALO_REQUIRED_ERROR_MSG;
  if (!inputEl) {
    if (typeof showToast === "function") showToast(msg, "error");
    return;
  }
  inputEl.setAttribute("aria-invalid", "true");
  inputEl.classList.remove("input-shake-error", "is-valid-input", "is-invalid-input");
  void inputEl.offsetWidth;
  inputEl.classList.add("input-shake-error", "is-invalid-input");

  const inputHost = inputEl.closest(".dth-input-wrap");
  const host = inputEl.id === "affiliateZaloInput" ? inputEl.closest(".input-with-action") || inputHost : inputHost;
  const container = (host && host.parentElement) || inputEl.parentElement;
  const anchor = host || inputEl;
  if (container && anchor) {
    let errEl = container.querySelector(`.zalo-field-error[data-for="${inputEl.id}"]`) || container.querySelector(".zalo-field-error");
    if (!errEl) {
      errEl = document.createElement("div");
      errEl.className = "zalo-field-error";
      errEl.setAttribute("role", "alert");
      errEl.setAttribute("aria-live", "assertive");
      if (inputEl.id) errEl.setAttribute("data-for", inputEl.id);
      anchor.insertAdjacentElement("afterend", errEl);
    }
    errEl.innerHTML = `<i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> <span>${escapeHtmlSafe(msg)}</span>`;
  }

  try {
    if (typeof inputEl.scrollIntoView === "function") {
      inputEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  } catch (_) {}
  try {
    inputEl.focus({ preventScroll: true });
  } catch (_) {
    try { inputEl.focus(); } catch (__) {}
  }
}

function syncCustomerZaloInputs(rawVal, sourceEl = null) {
  if ((gPrivacyDataPurged || window.__dthPrivacyPurged) && !sourceEl) return "";
  const check = validateVnZaloValue(rawVal);
  if (!check.ok) return "";
  if (sourceEl) {
    gPrivacyDataPurged = false;
    window.__dthPrivacyPurged = false;
  }
  const norm = check.normalized;
  try { localStorage.setItem("dth_last_zalo", norm); } catch (_) {}
  if (window.SmartTargetMemory && typeof window.SmartTargetMemory.remember === "function") {
    try { window.SmartTargetMemory.remember("zalo_phones", { value: norm, label: norm }); } catch (_) {}
  }
  ZALO_SYNC_INPUT_IDS.forEach((id) => {
    const el = document.getElementById(id);
    if (!el || el === sourceEl) return;
    if (el.value !== norm) {
      el.value = norm;
    }
    clearZaloInputError(el);
  });
  const homeVipPhoneEl = document.getElementById("homeVipPhoneInput");
  if (homeVipPhoneEl && homeVipPhoneEl !== sourceEl && homeVipPhoneEl.value !== norm) {
    homeVipPhoneEl.value = norm;
  }
  return norm;
}

function validateRequiredZaloInput(inputEl, customErrorMsg = "") {
  const rawVal = inputEl ? inputEl.value : "";
  const res = validateVnZaloValue(rawVal);
  if (!res.ok) {
    const errText = customErrorMsg || res.error || ZALO_REQUIRED_ERROR_MSG;
    showZaloInputError(inputEl, errText);
    return { ok: false, normalized: "", error: errText };
  }
  if (inputEl && inputEl.value !== res.normalized) {
    inputEl.value = res.normalized;
  }
  clearZaloInputError(inputEl);
  syncCustomerZaloInputs(res.normalized, inputEl);
  return { ok: true, normalized: res.normalized, error: "" };
}

function handleBackendZaloError(data, inputEl) {
  if (!data || typeof data !== "object") return false;
  if (String(data.field || "").toLowerCase() === "zalo") {
    const errText = data.error || data.msg || ZALO_REQUIRED_ERROR_MSG;
    showZaloInputError(inputEl, errText);
    return true;
  }
  return false;
}

function initMandatoryZaloSync() {
  let savedZalo = "";
  try { savedZalo = localStorage.getItem("dth_last_zalo") || ""; } catch (_) {}
  if (savedZalo) {
    const check = validateVnZaloValue(savedZalo);
    if (check.ok) {
      syncCustomerZaloInputs(check.normalized, null);
    } else { try { localStorage.removeItem("dth_last_zalo"); } catch (_) {} }
  }
  if (gZaloSyncBound) return;
  gZaloSyncBound = true;

  ZALO_SYNC_INPUT_IDS.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.required = true;
    if (el.getAttribute("inputmode") !== "numeric") {
      el.setAttribute("inputmode", "numeric");
    }
    el.setAttribute("autocomplete", "tel");
    el.setAttribute("maxlength", "15");
    el.addEventListener("input", () => {
      const filtered = el.value.replace(/[^\d+(). -]/g, "");
      if (el.value !== filtered) el.value = filtered;
      const raw = el.value.trim();
      const check = validateVnZaloValue(raw);
      if (check.ok) {
        clearZaloInputError(el);
        syncCustomerZaloInputs(check.normalized, el);
      } else if (!raw) {
        setInputValidationState(el, "clear");
      } else {
        const digits = raw.replace(/\D/g, "");
        if (digits.length >= 10) {
          setInputValidationState(el, "invalid", "SĐT Zalo 10 số hợp lệ phải bắt đầu bằng 03, 05, 07, 08 hoặc 09.");
        } else {
          el.classList.remove("is-valid-input", "is-invalid-input", "input-shake-error");
        }
      }
    });
    el.addEventListener("blur", () => {
      const raw = el.value.trim();
      if (!raw) {
        setInputValidationState(el, "clear");
        return;
      }
      const check = validateVnZaloValue(raw);
      if (check.ok) {
        if (el.value !== check.normalized) el.value = check.normalized;
        clearZaloInputError(el);
        syncCustomerZaloInputs(check.normalized, el);
      } else {
        setInputValidationState(el, "invalid", ZALO_REQUIRED_ERROR_MSG);
      }
    });
  });
}

window.normalizeVnZalo = normalizeVnZalo;
window.syncCustomerZaloInputs = syncCustomerZaloInputs;
window.validateRequiredZaloInput = validateRequiredZaloInput;

function sanitizeMxhDescriptionHtml(rawHtml) {
  const input = String(rawHtml ?? "");
  if (!input.trim()) return "";
  const normalized = input
    .replace(/color\s*:\s*(#1e293b|#0f172a|#111827|#000000|#000|black|rgb\(\s*30\s*,\s*41\s*,\s*59\s*\)|rgb\(\s*15\s*,\s*23\s*,\s*42\s*\)|#ffffff|#fff|white|#f8fafc|#f1f5f9|#e2e8f0|#cbd5e1)/gi, "color: var(--text-primary)");

  if (typeof DOMParser === "undefined") {
    return escapeHtmlSafe(normalized).replace(/\n/g, "<br>");
  }
  try {
    const parser = new DOMParser();
    const doc = parser.parseFromString(`<div>${normalized}</div>`, "text/html");
    const root = doc.body && doc.body.firstElementChild;
    if (!root) return escapeHtmlSafe(normalized);

    const ALLOWED_TAGS = new Set([
      "P", "BR", "B", "STRONG", "I", "EM", "U", "S", "SMALL", "SPAN", "DIV",
      "UL", "OL", "LI", "CODE", "HR", "H4", "H5", "H6", "A"
    ]);
    const BLOCKED_TAGS = new Set([
      "SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "SVG", "MATH",
      "FORM", "INPUT", "BUTTON", "TEXTAREA", "SELECT", "LINK", "META", "BASE", "TEMPLATE"
    ]);

    const sanitizeStyleAttr = (rawStyle) => {
      const safeProps = [];
      String(rawStyle || "").split(";").forEach((decl) => {
        const idx = decl.indexOf(":");
        if (idx <= 0) return;
        const prop = decl.slice(0, idx).trim().toLowerCase();
        const val = decl.slice(idx + 1).trim();
        if (!prop || !val) return;
        if (/expression\s*\(|javascript:|vbscript:|url\s*\(|@import|behavior/i.test(val)) return;
        if (prop === "font-weight" || prop === "font-style" || prop === "text-decoration" || prop === "margin" || prop === "margin-top" || prop === "margin-bottom" || prop === "padding-left") {
          safeProps.push(`${prop}: ${val}`);
        } else if (prop === "color") {
          if (/^(#1e293b|#0f172a|#111827|#000000|#000|black|#ffffff|#fff|white|#f8fafc|#f1f5f9|#e2e8f0|#cbd5e1|rgb\(\s*30\s*,\s*41\s*,\s*59\s*\)|rgb\(\s*15\s*,\s*23\s*,\s*42\s*\))$/i.test(val.replace(/\s*!important$/i, "").trim())) {
            safeProps.push("color: var(--text-primary)");
          } else if (/^(var\(--[a-z0-9-]+\)|#[0-9a-f]{3,6})$/i.test(val.replace(/\s*!important$/i, "").trim())) {
            safeProps.push(`color: ${val.replace(/\s*!important$/i, "").trim()}`);
          }
        }
      });
      return safeProps.join("; ");
    };

    const walk = (node) => {
      const children = Array.from(node.childNodes || []);
      for (const child of children) {
        if (child.nodeType === 3) {
          continue;
        }
        if (child.nodeType !== 1) {
          child.remove();
          continue;
        }
        const tag = child.tagName.toUpperCase();
        if (BLOCKED_TAGS.has(tag)) {
          child.remove();
          continue;
        }
        walk(child);
        if (!ALLOWED_TAGS.has(tag)) {
          while (child.firstChild) {
            node.insertBefore(child.firstChild, child);
          }
          child.remove();
          continue;
        }
        for (const attr of Array.from(child.attributes || [])) {
          const name = attr.name.toLowerCase();
          if (name.startsWith("on") || name === "srcdoc" || name === "formaction") {
            child.removeAttribute(attr.name);
            continue;
          }
          if (tag === "A" && name === "href") {
            const safeUrl = safeHrefUrl(attr.value, false);
            if (safeUrl === "#") {
              child.removeAttribute("href");
            } else {
              child.setAttribute("href", safeUrl);
              child.setAttribute("target", "_blank");
              child.setAttribute("rel", "noopener noreferrer");
            }
          } else if (name === "style") {
            const cleanedStyle = sanitizeStyleAttr(attr.value);
            if (cleanedStyle) {
              child.setAttribute("style", cleanedStyle);
            } else {
              child.removeAttribute("style");
            }
          } else {
            child.removeAttribute(attr.name);
          }
        }
        if (tag === "B" || tag === "STRONG") {
          child.setAttribute("style", "color: var(--text-primary); font-weight: 700;");
        }
      }
    };

    walk(root);
    return root.innerHTML;
  } catch (_) {
    return escapeHtmlSafe(normalized).replace(/\n/g, "<br>");
  }
}

// Helper an toàn cho fetch JSON (Chống SyntaxError: The string did not match the expected pattern trên Safari khi gặp 500 HTML)
async function safeFetchJson(url, options = {}) {
  const res = await fetch(url, options);
  const text = await res.text();
  let data;
  try {
    data = JSON.parse(text);
  } catch (err) {
    if (!res.ok) {
      throw new Error(`Máy chủ phản hồi lỗi (${res.status}). Vui lòng thử lại sau!`);
    }
    throw new Error("Phản hồi từ máy chủ không đúng định dạng JSON.");
  }
  return { res, data };
}

function renderRecentOrdersSuggestion() {
  const recentBox = document.getElementById("lookupRecentOrdersBox");
  const recentSection = document.getElementById("lookupRecentOrders");
  const recentListEl = document.getElementById("lookupRecentOrdersList");
  const container = document.getElementById("lookupResultsContainer");
  const input = document.getElementById("lookupInput");
  const recent = getStoredMyOrders();

  // Keep only 1 unified recent-orders block (clear legacy chip container to prevent duplication)
  if (recentBox) {
    recentBox.style.display = "none";
    recentBox.innerHTML = "";
  }

  if (recentSection && recentListEl) {
    if (!recent || recent.length === 0) {
      recentSection.hidden = true;
      recentListEl.innerHTML = "";
    } else {
      recentSection.hidden = false;
      clearLookupOrderStorePrefix("hist");
      const itemsHtml = recent.map((r) => {
        const oid = String(r.order_code || r.order_id || "").trim();
        const safeOid = escapeHtmlSafe(oid);
        const safePkg = escapeHtmlSafe(r.package_name || r.service_label || "Dịch vụ");
        const st = String(r.status || "PENDING").toUpperCase();
        const rawAmt = Number(r.amount || 0);
        const dispAmt = rawAmt > 0
          ? formatDthPrice(rawAmt)
          : String(r.amount_formatted || "");
        const createdDisp = r.created_at || r.created_time || "";
        const isDone = st === "COMPLETED" || st === "DONE";
        const statusBadgeMap = {
          COMPLETED: '<span class="status-pill completed">Hoàn thành</span>',
          DONE: '<span class="status-pill completed">Hoàn thành</span>',
          PROCESSING: '<span class="status-pill processing">Đang chạy</span>',
          PAID: '<span class="status-pill processing">Đã thanh toán</span>',
          PENDING: '<span class="status-pill pending">Chờ thanh toán</span>',
          EXPIRED: '<span class="status-pill failed">Hết hạn</span>',
          CANCELLED: '<span class="status-pill failed">Đã hủy</span>',
        };
        const stBadge = statusBadgeMap[st] || `<span class="status-pill">${escapeHtmlSafe(st)}</span>`;
        const storeKey = registerLookupOrderInStore(r, "hist");
        const canClone = Boolean(
          r.is_cart_batch ||
          ["hotlike", "chungsuc", "locket", "mxh", "premium"].includes(String(r.service_type || "").toLowerCase())
        );
        const cloneBtn = canClone
          ? `<button type="button" class="dth-inline-action-btn" ${r.is_cart_batch ? `data-reorder-batch="${escapeHtmlSafe(storeKey)}"` : `data-reorder-item="${escapeHtmlSafe(storeKey)}"`}>🔄 Đặt lại giống đơn này</button>`
          : "";
        const ticketBtn = `<button type="button" class="dth-inline-action-btn" data-open-support-ticket="${safeOid}">📩 Tạo Ticket Hỗ Trợ / Bảo Hành</button>`;
        const reviewCta = isDone
          ? `<a href="/danh-gia?order=${encodeURIComponent(oid)}" class="dth-inline-action-btn" style="text-decoration:none;border-color:var(--border-tint-gold);background:var(--bg-tint-gold);color:var(--text-tint-gold);">⭐ Đánh giá nhận Voucher 3%–5%</a>`
          : "";

        return `
          <div class="recent-order-row" style="flex-direction:column;align-items:stretch;gap:8px;padding:12px;border:1px solid var(--border-subtle);border-radius:12px;background:var(--bg-surface);">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
              <div class="recent-order-meta">
                <span class="recent-order-id">#${safeOid}</span>
                <span class="recent-order-pkg">${safePkg}${createdDisp ? ` • ${escapeHtmlSafe(createdDisp)}` : ""}</span>
              </div>
              <div class="recent-order-right" style="display:flex;align-items:center;gap:8px;">
                ${dispAmt ? `<span class="recent-order-amount vip-num">${escapeHtmlSafe(dispAmt)}</span>` : ""}
                ${stBadge}
              </div>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
              <button type="button" class="dth-inline-action-btn" data-lookup-order="${safeOid}">🔍 Tra cứu</button>
              ${cloneBtn}
              ${ticketBtn}
              ${reviewCta}
            </div>
          </div>
        `;
      }).join("");
      recentListEl.innerHTML = itemsHtml;
    }
  }

  if (!container || !input) return;
  if (input.value.trim() !== "") return;

  try {
    if (!recent || recent.length === 0) {
      const primaryTab = typeof getPrimaryEnabledOrderTab === "function" ? getPrimaryEnabledOrderTab() : "hotlike";
      container.innerHTML = `
        <div class="empty-state dth-empty-state">
          <i class="fa-solid fa-receipt" aria-hidden="true"></i>
          <p>Chưa có đơn hàng nào được lưu. Nhập mã đơn xem tóm tắt; mở trang tra cứu với mã đơn và SĐT để xem đầy đủ.</p>
          <button type="button" class="btn-primary-gradient" data-tab="${escapeHtmlSafe(primaryTab)}" style="width:auto;padding:10px 18px;border-radius:10px;">
            <i class="fa-solid fa-bolt" aria-hidden="true"></i> <span>Đặt đơn ngay</span>
          </button>
        </div>
      `;
      return;
    }

    if (recentSection && recentListEl) {
      container.innerHTML = `
        <div class="empty-state dth-empty-state">
          <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
          <p>Chọn một đơn hàng ở danh sách gần đây phía trên hoặc nhập mã đơn để xem tóm tắt.</p>
        </div>
      `;
      return;
    }

    let html = `
      <div class="recent-orders-card">
        <div class="recent-orders-header">
          <span><i class="fa-solid fa-clock-rotate-left text-blue"></i> Đơn hàng gần đây của bạn</span>
          <button type="button" class="recent-orders-clear-btn" data-clear-recent-orders="1">Xóa lịch sử</button>
        </div>
        <div class="recent-orders-list">
    `;
    recent.forEach(r => {
      const oid = String(r.order_code || r.order_id || "").trim();
      const safeOid = escapeHtmlSafe(oid);
      const safePkg = escapeHtmlSafe(r.package_name || "Dịch vụ");
      const safeAmt = escapeHtmlSafe(r.amount ? formatDthPrice(Number(r.amount)) : (r.amount_formatted || ""));
      const createdDisp = r.created_at || r.created_time || "";
      html += `
        <div class="recent-order-row" data-lookup-order="${safeOid}" role="button" tabindex="0">
          <div class="recent-order-meta">
            <span class="recent-order-id">#${safeOid}</span>
            <span class="recent-order-pkg">${safePkg}${createdDisp ? ` • ${escapeHtmlSafe(createdDisp)}` : ""}</span>
          </div>
          <div class="recent-order-right">
            <span class="recent-order-amount">${safeAmt}</span>
            <span class="recent-order-view-btn">Xem</span>
          </div>
        </div>
      `;
    });
    html += `
        </div>
      </div>
    `;
    container.innerHTML = html;
  } catch (e) {
    console.error("renderRecentOrdersSuggestion error:", e);
  }
}

async function refreshOrderProgress(orderId, triggerEl = null) {
  showToast("Đang đồng bộ tiến độ thực tế từ máy chủ...", "info");
  try {
    const key = triggerEl?.getAttribute("data-refresh-store-key");
    const stored = key && window._dthLookupOrderStore instanceof Map ? window._dthLookupOrderStore.get(key) : null;
    const active = String(gCurrentOrder?.order_id || "").toUpperCase() === String(orderId).toUpperCase() ? gCurrentOrder : null;
    const token = stored?.token || stored?.order_token || active?.token || active?.order_token || "";
    const res = await fetch(`/api/order/sync-progress/${encodeURIComponent(orderId)}`, {
      method: "POST", cache: "no-store", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token })
    });
    const data = await res.json();
    if (res.status === 403 && data.requires_verification) {
      showToast(data.msg || "Vui lòng xác minh đơn hàng tại trang Tra cứu.", "warning");
      return;
    }
    if (data.success && data.order) {
      showToast("Đã cập nhật tiến độ mới nhất!", "success");
      const gcWrap = triggerEl && typeof triggerEl.closest === "function" ? triggerEl.closest(".gc-redeem-orders-wrap") : null;
      const oldCard = gcWrap && typeof triggerEl.closest === "function" ? triggerEl.closest(".lookup-order-card") : null;
      if (oldCard && typeof buildFullLookupOrderCardElement === "function") {
        const freshCard = buildFullLookupOrderCardElement(data.order, { storePrefix: "gc" });
        if (freshCard && typeof oldCard.replaceWith === "function") {
          oldCard.replaceWith(freshCard);
          return;
        }
      }
      renderLookupResults([data.order]);
      return;
    }
  } catch (e) {
    console.error("sync-progress error:", e);
  }
  // Fallback sang runOrderLookup
  runOrderLookup(orderId);
}


// ==========================================
// PENDING ORDER & VIETQR DOWNLOAD HELPERS
// ==========================================
function generateOrderIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

// Keep one retry key for the same business payload until a receipt is shown.
// Session storage only holds its digest and a random key, never the order data.
const orderRetryKeys = new Map();
async function getOrderRetryKey(scope, payload) {
  // Establish the browser ownership cookie before submitting any order.
  const sessionResponse = await fetch("/api/order/session", { cache: "no-store", credentials: "same-origin" });
  if (!sessionResponse.ok) throw new Error("Không thể mở phiên đặt hàng an toàn. Vui lòng thử lại.");
  const raw = JSON.stringify(payload);
  let digest = null;
  try {
    if (crypto.subtle && typeof TextEncoder !== "undefined") {
      const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(raw));
      digest = Array.from(new Uint8Array(bytes), v => v.toString(16).padStart(2, "0")).join("");
    }
  } catch (_) {}
  const memoryKey = scope + ":" + (digest || raw);
  const storageKey = digest ? "dth_order_retry:" + scope + ":" + digest : "";
  let entry = orderRetryKeys.get(memoryKey);
  if (!entry && storageKey) {
    try { entry = JSON.parse(sessionStorage.getItem(storageKey) || "null"); } catch (_) {}
  }
  if (!entry || !entry.key || Date.now() - entry.createdAt > 30 * 60 * 1000) {
    entry = { key: generateOrderIdempotencyKey(), createdAt: Date.now() };
  }
  orderRetryKeys.set(memoryKey, entry);
  if (storageKey) {
    try { sessionStorage.setItem(storageKey, JSON.stringify(entry)); } catch (_) {}
  }
  return { key: entry.key, memoryKey, storageKey };
}
function finishOrderRetry(retry) {
  if (!retry) return;
  orderRetryKeys.delete(retry.memoryKey);
  if (retry.storageKey) {
    try { sessionStorage.removeItem(retry.storageKey); } catch (_) {}
  }
}

function parseExpiresAtMs(rawVal) {
  if (typeof rawVal === "number" && Number.isFinite(rawVal) && rawVal > 0) {
    return rawVal < 1e12 ? Math.trunc(rawVal * 1000) : Math.trunc(rawVal);
  }
  if (typeof rawVal === "string" && /^\s*\d+(\.\d+)?\s*$/.test(rawVal)) {
    const num = Number(rawVal);
    if (Number.isFinite(num) && num > 0) {
      return num < 1e12 ? Math.trunc(num * 1000) : Math.trunc(num);
    }
  }
  return 0;
}

/* Status endpoints answer only the buyer. The session cookie proves it in the same browser session;
   the order token still proves it after the browser was closed and the pending QR is restored. */
function orderTokenHeader(orderId) {
  const id = String(orderId || "").trim().toUpperCase();
  const cur = typeof gCurrentOrder === "object" ? gCurrentOrder : null;
  if (!cur || ![cur.order_id, cur.order_code, cur.batch_code].some(v => String(v || "").toUpperCase() === id)) return {};
  const token = String(cur.token || cur.order_token || "").trim();
  return /^[\x21-\x7e]{1,160}$/.test(token) ? { "X-Order-Token": token } : {};
}

function savePendingOrder(order) {
  try {
    const orderCode = order.order_code || order.order_id;
    const serverTimeMs = Number(order.server_time_ms ?? order.server_time);
    const clockOffset = Number.isFinite(order.clock_offset)
      ? Number(order.clock_offset)
      : (Number.isFinite(serverTimeMs) && serverTimeMs > 0 ? serverTimeMs - Date.now() : Number(gPaymentClockOffset || 0));
    const expiresAtMs = parseExpiresAtMs(order.expires_at_ms ?? order.expires_at) || gPaymentEndTime || 0;
    const payload = {
      order_code: orderCode,
      order_id: orderCode,
      expires_at_ms: expiresAtMs,
      expires_at: expiresAtMs,
      clock_offset: clockOffset,
      qr_url: order.qr_url,
      amount: order.amount,
      amount_formatted: order.amount_formatted,
      content: order.content || orderCode,
      service_name: order.service_name || order.package_name || "Thanh Toán Đơn Hàng",
      package_name: order.package_name || order.service_name || "Thanh Toán Đơn Hàng",
      bank_bin: order.bank_bin || order.bank_id || "",
      bank_id: order.bank_id || order.bank_bin || "",
      bank_name: order.bank_name,
      account_number: order.account_number || order.account_no,
      account_name: order.account_name,
      gift_url: order.gift_url || "",
      gift_token: order.gift_token || "",
      gift_urls: Array.isArray(order.gift_urls) ? order.gift_urls : [],
      token: order.token || order.order_token || "",
      savedAt: Date.now()
    };
    localStorage.setItem(ACTIVE_QR_STORAGE_KEY, JSON.stringify(payload));
  } catch (e) {}
}

function clearPendingOrder() {
  try {
    localStorage.removeItem(ACTIVE_QR_STORAGE_KEY);
    localStorage.removeItem("dth_pending_order");
  } catch (e) {}
}

function getSavedPendingOrder() {
  try {
    const raw = localStorage.getItem(ACTIVE_QR_STORAGE_KEY) || localStorage.getItem("dth_pending_order");
    if (!raw) return null;
    return JSON.parse(raw);
  } catch (e) {
    return null;
  }
}

function checkAndRestorePendingOrder() {
  const pending = getSavedPendingOrder();
  const orderCode = pending && (pending.order_code || pending.order_id);
  if (!pending || !orderCode || !pending.qr_url) {
    return;
  }
  const clockOffset = Number(pending.clock_offset || 0);
  const expiresAtMs = parseExpiresAtMs(pending.expires_at_ms ?? pending.expires_at);
  const remaining = Math.max(0, Math.floor((Number(expiresAtMs) - (Date.now() + clockOffset)) / 1000));
  if (remaining > 0) {
    openPaymentModal({
      ...pending,
      order_code: orderCode,
      order_id: orderCode,
      expires_at_ms: expiresAtMs,
      expires_at: expiresAtMs,
      clock_offset: clockOffset
    });
  } else {
    clearPendingOrder();
    if (typeof showToast === "function") {
      showToast(`Đơn hàng #${orderCode} đã hết hạn thanh toán.`, "warning");
    }
  }
}

function downloadQrImage() {
  const qrImg = document.getElementById("qrImage") || document.getElementById("payModalQrImg");
  const orderId = document.getElementById("payModalOrderId")?.textContent?.trim() || "DTH_VIETQR";
  if (!qrImg || !qrImg.src) {
    showToast("Không tìm thấy mã QR để tải về.", "error");
    return;
  }
  fetch(qrImg.src)
    .then(r => r.blob())
    .then(blob => {
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `VietQR_${orderId}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast("Đã lưu mã QR VietQR về máy!", "success");
    })
    .catch(() => {
      window.open(qrImg.src, "_blank");
    });
}

function applyButtonCooldown(btn, seconds = 4, loadingText = "Đang xử lý...") {
  if (!btn || btn.disabled) return false;
  btn.disabled = true;
  const originalHtml = btn.innerHTML;
  btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>${escapeHtmlSafe(loadingText)}</span>`;
  let left = seconds;
  const timer = setInterval(() => {
    if (document.hidden) return;
    left--;
    if (left <= 0) {
      clearInterval(timer);
      btn.disabled = false;
      btn.innerHTML = originalHtml;
    }
  }, 1000);
  return () => {
    clearInterval(timer);
    btn.disabled = false;
    btn.innerHTML = originalHtml;
  };
}

// Background tab switch listener (handled by bindPaymentVisibilityListener for unified resume)
// See bindPaymentVisibilityListener() / resumePaymentPollingOnForeground() for iOS & Android banking app resume.


/**
 * DTHub - Unified Frontend JavaScript
 * Integrates Chung Sức LQ, Locket Gold, Dịch vụ MXH & Smart VietQR Modal
 */
// (Global state declarations hoisted to top of app.js for zero-TDZ boot)

// Same rules as utils.clean_locket_username(): bad input is refused ("") and never repaired, because
// dropping characters would turn it into another person's username.
function cleanLocketUser(val) {
  let s = String(val ?? "").trim();
  if (!s || /[<>]/.test(s)) return "";
  const urlMatch = s.match(/(?:^|[\s/@])(?:https?:\/\/)?(?:www\.)?locket\.(?:cam|com|camera)(?=$|[/?#\s])(?:\/([^?#\s]*))?/i);
  if (urlMatch) {
    const segs = (urlMatch[1] || "").split("/").filter(Boolean);
    if (segs.length && /^(?:u|user|users|links|invite|profile)$/i.test(segs[0])) segs.shift();
    if (!segs.length) return "";
    s = segs[0];
    try { s = decodeURIComponent(s); } catch (_) {}
  } else {
    s = s.split(/[?#]/)[0].trim();
  }
  s = s.replace(/^@+/, "").trim();
  return /^[A-Za-z0-9_.-]{1,64}$/.test(s) ? s : "";
}

function normalizeLocketTarget(raw) {
  if (raw === null || raw === undefined) return "";
  let s = String(raw).trim();
  if (!s) return "";
  const urlMatch = s.match(/(?:^|[\s/])(?:https?:\/\/)?(?:www\.)?locket\.(?:cam|com)(?=$|[/?#\s])(?:\/([^?#\s]*))?/i);
  if (urlMatch) {
    const pathPart = urlMatch[1] || "";
    const segs = pathPart.split("/").filter(Boolean);
    if (segs.length === 0) return "";
    if (/^(?:u|user|users|invite|profile)$/i.test(segs[0])) {
      if (segs.length < 2) return "";
      s = segs[1];
    } else {
      s = segs[0];
    }
    try { s = decodeURIComponent(s); } catch (_) {}
  }
  s = s.split(/[?#]/)[0].trim();
  s = s.replace(/^@+/, "").trim().toLowerCase();
  s = s.replace(/[^a-z0-9_.-]/g, "");
  return s;
}
window.normalizeLocketTarget = normalizeLocketTarget;

function isCommentService(s) {
  if (!s) return false;
  const act = String(s.action || "").toLowerCase();
  const cat = String(s.category || "").toLowerCase();
  const name = String(s.name || "").toLowerCase();
  return act === "comment" || cat.includes("bình luận") || cat.includes("comment") || name.includes("comment") || name.includes("bình luận");
}


// ==========================================
// BULLETPROOF TAB SWITCHER & DEEP LINKING
// ==========================================
function normalizeTabKey(tabId) {
  if (!tabId || typeof tabId !== "string") return "hotlike";
  let key = tabId.trim().toLowerCase();
  key = key.replace(/^#+/, "");
  key = key.replace(/^panel-/, "").replace(/^tab-/, "").replace(/^mobile-tab-/, "");
  key = key.replace(/-panel$/, "").replace(/-tab$/, "");
  if (key === "lq" || key === "hl" || key === "tanghot" || key === "tang-hot" || key === "followhot" || key === "hot") key = "hotlike";
  if (key === "cs" || key === "lienquan" || key === "chung-suc") key = "chungsuc";
  if (key === "locketgold" || key === "gold") key = "locket";
  if (key === "social" || key === "mangxahoi") key = "mxh";
  if (key === "market" || key === "chopremium") key = "premium";
  if (key === "nap" || key === "topup" || key === "nap-tien" || key === "naptien") key = "nap";
  if (key === "bxh" || key === "leaderboard" || key === "topdaigia" || key === "top-dai-gia") key = "top";
  if (key === "affiliate" || key === "ref" || key === "hoahong") key = "tools";
  if (key === "vip" || key === "dacquyenvip" || key === "dac-quyen-vip" || key === "mocvip" || key === "moc-vip" || key === "hangvip" || key === "hang-vip") key = "vip";
  if (key === "freetools" || key === "tool") key = "tools";
  if (key === "gc" || key === "gift" || key === "qua" || key === "quatang") key = "giftcode";
  if (key === "donhang" || key === "order" || key === "orders" || key === "tracuu") key = "lookup";
  if (key === "huongdan" || key === "huong-dan" || key === "hd" || key === "help" || key === "faq") key = "guide";
  return key;
}

function isServiceTabEnabled(tabKey) {
  if (tabKey === "vip") {
    return gVipPublicEnabled !== false;
  }
  const se = window.gServicesEnabled;
  if (!se || typeof se !== "object") return true;
  if (Object.prototype.hasOwnProperty.call(se, tabKey)) {
    return se[tabKey] !== false;
  }
  return true;
}

function isPanelActive(panelId) {
  const el = document.getElementById(panelId);
  return Boolean(el && el.classList.contains("active"));
}

function scheduleIdleTask(fn, fallbackDelayMs = 1200, timeoutMs = 1500) {
  if (typeof fn !== "function") return;
  const safeRun = () => {
    try {
      fn();
    } catch (err) {
      console.error("scheduleIdleTask error:", err);
    }
  };
  if (typeof window !== "undefined" && typeof window.requestIdleCallback === "function") {
    window.requestIdleCallback(safeRun, { timeout: timeoutMs });
  } else {
    window.setTimeout(safeRun, fallbackDelayMs);
  }
}

function ensureTabModuleInited(tabKey) {
  const key = normalizeTabKey(tabKey);
  if (!key || gTabModuleInited[key]) return;
  gTabModuleInited[key] = true;
  if (key === "hotlike") {
    try { initHotLikeUi(); } catch (e) { console.error("initHotLikeUi error:", e); }
  } else if (key === "chungsuc") {
    try { initChungSuc(); } catch (e) { console.error("initChungSuc error:", e); }
  } else if (key === "locket") {
    try { initLocket(); } catch (e) { console.error("initLocket error:", e); }
  } else if (key === "mxh") {
    try { initMxh(); } catch (e) { console.error("initMxh error:", e); }
    try { initSmmSmartTools(); } catch (e) { console.error("initSmmSmartTools error:", e); }
  } else if (key === "premium") {
    try { initPremium(); } catch (e) { console.error("initPremium error:", e); }
  } else if (key === "lookup") {
    try { initLookup(); } catch (e) { console.error("initLookup error:", e); }
  } else if (key === "tools") {
    try { initFreeTools(); } catch (e) { console.error("initFreeTools error:", e); }
    try { initQrColorSync(); } catch (e) { console.error("initQrColorSync error:", e); }
    try { initAffiliateReferralHub(); } catch (e) { console.error("initAffiliateReferralHub error:", e); }
  } else if (key === "guide") {
    try { initUserGuideCenter(); } catch (e) { console.error("initUserGuideCenter error:", e); }
  } else if (key === "top") {
    try { initLeaderboardUi(); } catch (e) { console.error("initLeaderboardUi error:", e); }
    try { initAffiliateReferralHub(); } catch (e) { console.error("initAffiliateReferralHub error:", e); }
  } else if (key === "vip") {
    try { initHomeVipPanel(); } catch (e) { console.error("initHomeVipPanel error:", e); }
  } else if (key === "giftcode") {
    try { GiftCodePortal.init(); } catch (e) { console.error("GiftCodePortal.init error:", e); }
  }
}

function ensureTabDataLoaded(tabKey) {
  const key = normalizeTabKey(tabKey);
  ensureTabModuleInited(key);
  if (key === "chungsuc") {
    if (typeof ensureChungSucPackagesLoaded === "function") ensureChungSucPackagesLoaded(false);
  } else if (key === "mxh") {
    if (typeof ensureMxhServicesLoaded === "function") ensureMxhServicesLoaded(false);
  } else if (key === "premium") {
    if (typeof ensurePremiumServicesLoaded === "function") ensurePremiumServicesLoaded(false);
  } else if (key === "top") {
    if (typeof loadLeaderboardIfNeeded === "function") loadLeaderboardIfNeeded(false);
  } else if (key === "vip") {
    if (typeof hydrateHomeVipPanel === "function") {
      try { hydrateHomeVipPanel({ loadSavedPhone: true }); } catch (_) {}
    }
  } else if (key === "tools") {
    if (typeof renderShareCardCanvas === "function") {
      try { renderShareCardCanvas(); } catch (_) {}
    }
  }
}

function switchTab(tabId) {
  try {
    const tabKey = normalizeTabKey(tabId);
    if (!tabKey) return;
    if (tabKey === "lookup") {
      window.location.href = "/tra-cuu";
      return;
    }

    document.documentElement.setAttribute("data-active-tab", tabKey);
    if (document.body) document.body.setAttribute("data-active-tab", tabKey);

    // 1. Quản lý hiển thị Panels an toàn tuyệt đối
    const panels = document.querySelectorAll(".tab-content-panel");
    let targetPanel = document.getElementById(`panel-${tabKey}`);
    if (!targetPanel && tabKey === "premium") {
      targetPanel = document.getElementById("panel-premium-maintenance");
    }
    if (!targetPanel) {
      targetPanel = document.getElementById(tabKey) ||
                    document.getElementById(`tab-${tabKey}`) ||
                    document.querySelector(`[data-tab-panel="${tabKey}"]`);
    }
    if (!targetPanel && panels.length > 0) {
      targetPanel = panels[0];
    }
    document.body.classList.toggle(
      "hotlike-tab-active",
      Boolean(targetPanel && targetPanel.id === "panel-hotlike")
    );

    const isLandBody = Boolean(document.body?.classList.contains("lh-landing-body"));
    panels.forEach(p => {
      const isTarget = (p === targetPanel);
      if (isTarget) {
        p.hidden = false;
        p.removeAttribute("hidden");
        p.classList.add("active");
        if (isLandBody) p.style.removeProperty("display");
        else p.style.setProperty("display", "block", "important");
        p.setAttribute("aria-hidden", "false");
      } else {
        p.classList.remove("active");
        p.style.setProperty("display", "none", "important");
        p.setAttribute("aria-hidden", "true");
        if (p.id === "panel-guide" || p.id === "panel-vip") {
          p.hidden = true;
        }
      }
    });

    if (typeof syncVipAboveFoldStripVisibility === "function") {
      syncVipAboveFoldStripVisibility(tabKey);
    }

    ensureTabDataLoaded(tabKey);
    if (tabKey === "top") {
      if (typeof startLeaderboardLiveSync === "function") startLeaderboardLiveSync();
    } else if (typeof stopLeaderboardLiveSync === "function") {
      stopLeaderboardLiveSync();
    }
    if (!gIsInitialBootSwitch && window.TrafficBeacon && typeof window.TrafficBeacon.track === "function") {
      window.TrafficBeacon.track(tabKey, true);
    }

    // 2. Quản lý Buttons (Cả Desktop Navbar lẫn Mobile Bottom Nav)
    const allBtns = document.querySelectorAll(".service-tab-btn, .mobile-bottom-nav-btn, [role='tab'][data-tab]");
    allBtns.forEach(btn => {
      if (
        btn.classList.contains("btn-video-tab") ||
        btn.classList.contains("btn-tool-tab") ||
        btn.classList.contains("tool-tab-pill") ||
        btn.hasAttribute("data-subtool")
      ) return;
      const rawTab = btn.dataset.tab || btn.getAttribute("data-tab") || "";
      const bTab = normalizeTabKey(rawTab);
      const isAct = (bTab === tabKey);
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-selected", isAct ? "true" : "false");
    });
    const skipLandingStep1Selection = isLandingStep1();
    document.querySelectorAll(".dth-svc-card[data-service-card-tab]").forEach((card) => {
      const cTab = normalizeTabKey(card.getAttribute("data-service-card-tab") || "");
      card.classList.toggle("is-selected", !skipLandingStep1Selection && cTab === tabKey);
    });
    const mobileServicesBtn = document.getElementById("mobile-tab-services");
    if (mobileServicesBtn) {
      const isServiceGroup = ["hotlike", "locket", "mxh", "chungsuc", "premium", "top", "giftcode", "guide"].includes(tabKey);
      mobileServicesBtn.classList.toggle("active", isServiceGroup);
    }
    if (typeof syncMobileStickyCheckout === "function") {
      syncMobileStickyCheckout();
    }

    // 3. Cập nhật URL (?tab=... và history state) mượt mà, không giật trang
    try {
      if (!skipLandingStep1Selection && window.history && window.history.replaceState) {
        const u = new URL(window.location.href);
        u.searchParams.set("tab", tabKey);
        if (tabKey !== "guide") {
          u.searchParams.delete("topic");
        } else if (gGuideActiveTopic && gGuideActiveTopic !== "all") {
          u.searchParams.set("topic", gGuideActiveTopic);
        } else {
          u.searchParams.delete("topic");
        }
        if (tabKey !== "mxh") {
          u.searchParams.delete("platform");
          u.searchParams.delete("action");
        }
        if (tabKey !== "tools") {
          u.searchParams.delete("tool");
          u.searchParams.delete("subtool");
        }
        window.history.replaceState({ tab: tabKey }, "", u.toString());
      }
    } catch (e) {
      if (!skipLandingStep1Selection) {
        try {
          window.location.hash = tabKey;
        } catch (err) {}
      }
    }

    // 4. Cuộn mượt lên đầu trang (chỉ khi người dùng bấm chuyển tab, không flush layout lúc boot)
    if (!gIsInitialBootSwitch && !gSuppressNextTabScroll && !window.__dthSuppressTabTopScroll) {
      try {
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (e) {
        window.scrollTo(0, 0);
      }
    }
  } catch (err) {
    console.error("switchTab critical error:", err);
  }
}

// Gắn toàn cục ngay lập tức vào window để hỗ trợ cả inline HTML onclick
window.switchTab = switchTab;

function initTabs() {
  try {
    const activeBtn = document.querySelector(".service-tab-btn.active, .mobile-bottom-nav-btn.active");
    if (activeBtn) {
      const initKey = normalizeTabKey(activeBtn.dataset.tab || activeBtn.getAttribute("data-tab") || "");
      if (initKey) {
        document.documentElement.setAttribute("data-active-tab", initKey);
        if (document.body) document.body.setAttribute("data-active-tab", initKey);
      }
    }
  } catch (e) {
    console.error("initTabs error:", e);
  }
}

// Single unified Event Delegation layer (1 click = 1 switchTab, + safe data-* action handlers)
document.addEventListener("click", (e) => {
  try {
    const clearRecentBtn = e.target.closest("[data-clear-recent-orders], [data-action='clear-recent-orders']");
    if (clearRecentBtn) {
      e.preventDefault();
      window.dthRecentOrders?.clear();
      renderRecentOrdersSuggestion();
      showToast("Đã xóa lịch sử đơn hàng trên thiết bị.", "info");
      return;
    }

    const inlinePasteBtn = e.target.closest('[data-action="paste"][data-target]');
    if (inlinePasteBtn) {
      e.preventDefault();
      const targetId = inlinePasteBtn.getAttribute("data-target") || "";
      if (targetId && typeof handleInlinePasteAction === "function") {
        handleInlinePasteAction(targetId, inlinePasteBtn);
      }
      return;
    }

    const inlineClearBtn = e.target.closest('[data-action="clear"][data-target]');
    if (inlineClearBtn) {
      e.preventDefault();
      const targetId = inlineClearBtn.getAttribute("data-target") || "";
      if (targetId && typeof handleInlineClearAction === "function") {
        handleInlineClearAction(targetId);
      }
      return;
    }

    const switchConfirmBtn = e.target.closest('[data-action="auto-switch-confirm"]');
    if (switchConfirmBtn) {
      e.preventDefault();
      if (typeof confirmPendingPasteAutoSwitch === "function") {
        confirmPendingPasteAutoSwitch();
      }
      return;
    }

    const switchDismissBtn = e.target.closest('[data-action="auto-switch-dismiss"]');
    if (switchDismissBtn) {
      e.preventDefault();
      if (typeof dismissPendingPasteAutoSwitch === "function") {
        dismissPendingPasteAutoSwitch();
      }
      return;
    }

    const topRetryBtn = e.target.closest('[data-action="top-retry"]');
    if (topRetryBtn) {
      e.preventDefault();
      loadLeaderboardIfNeeded(true, { fresh: true });
      return;
    }

    const maintAlertBtn = e.target.closest("[data-maint-service]");
    if (maintAlertBtn) {
      e.preventDefault();
      const svcKey = maintAlertBtn.getAttribute("data-maint-service") || "mxh";
      const svcName = maintAlertBtn.dataset.serviceName || maintAlertBtn.getAttribute("data-service-name") || "";
      if (typeof openMaintenanceAlertModal === "function") {
        openMaintenanceAlertModal(svcKey, svcName);
      }
      return;
    }

    const supportTicketBtn = e.target.closest("[data-open-support-ticket]");
    if (supportTicketBtn) {
      e.preventDefault();
      const oid = supportTicketBtn.getAttribute("data-open-support-ticket") || "";
      const tz = supportTicketBtn.getAttribute("data-ticket-zalo") || "";
      if (typeof openSupportTicketModal === "function") {
        openSupportTicketModal(oid, tz);
      }
      return;
    }

    const sheetTrigger = e.target.closest("[data-mobile-sheet]");
    if (sheetTrigger) {
      e.preventDefault();
      const pane = sheetTrigger.getAttribute("data-mobile-sheet") || "services";
      if (typeof openMobileBottomSheet === "function") {
        openMobileBottomSheet(pane);
      }
      return;
    }

    if (e.target.closest("#btnCloseMobileBottomSheet") || e.target.id === "mobileBottomSheetBackdrop") {
      e.preventDefault();
      if (typeof closeMobileBottomSheet === "function") {
        closeMobileBottomSheet();
      }
      return;
    }

    const mobileStickySubmitBtn = e.target.closest('[data-action="mobile-sticky-submit"]');
    if (mobileStickySubmitBtn) {
      e.preventDefault();
      if (typeof triggerActiveTabPrimarySubmit === "function") {
        triggerActiveTabPrimarySubmit();
      }
      return;
    }

    const mobileCartRemoveBtn = e.target.closest('[data-action="mobile-cart-remove"][data-cart-idx]');
    if (mobileCartRemoveBtn) {
      e.preventDefault();
      const rmIdx = parseInt(mobileCartRemoveBtn.getAttribute("data-cart-idx"), 10);
      if (Number.isInteger(rmIdx) && rmIdx >= 0 && typeof removeCartItem === "function") {
        window._dthCartItemErrors = {};
        removeCartItem(rmIdx);
      }
      return;
    }

    const copyTextBtn = e.target.closest("[data-copy-text]");
    if (copyTextBtn) {
      e.preventDefault();
      const val = copyTextBtn.getAttribute("data-copy-text") || "";
      const msg = copyTextBtn.getAttribute("data-copy-msg") || undefined;
      if (val) copyToClipboard(val, msg, copyTextBtn);
      return;
    }

    const copyElBtn = e.target.closest("[data-copy-el]");
    if (copyElBtn) {
      e.preventDefault();
      const elId = copyElBtn.getAttribute("data-copy-el") || "";
      const msg = copyElBtn.getAttribute("data-copy-msg") || undefined;
      if (elId) copyToClipboard(elId, msg, copyElBtn);
      return;
    }

    const openPayBtn = e.target.closest("[data-open-pay-key]");
    if (openPayBtn) {
      e.preventDefault();
      const key = openPayBtn.getAttribute("data-open-pay-key") || "";
      const orderObj = window._dthLookupOrderStore ? window._dthLookupOrderStore.get(key) : null;
      if (orderObj) openPaymentModal(orderObj);
      return;
    }

    const openReceiptBtn = e.target.closest("[data-open-receipt]");
    if (openReceiptBtn) {
      e.preventDefault();
      const key = openReceiptBtn.getAttribute("data-open-receipt") || "";
      const orderObj = window._dthLookupOrderStore ? window._dthLookupOrderStore.get(key) : null;
      if (orderObj && typeof openReceiptModal === "function") {
        openReceiptModal(orderObj);
      }
      return;
    }

    const reorderItemBtn = e.target.closest("[data-reorder-item]");
    if (reorderItemBtn) {
      e.preventDefault();
      const key = reorderItemBtn.getAttribute("data-reorder-item") || "";
      if (key) reorderLookupItem(key);
      return;
    }

    const reorderBatchBtn = e.target.closest("[data-reorder-batch]");
    if (reorderBatchBtn) {
      e.preventDefault();
      const key = reorderBatchBtn.getAttribute("data-reorder-batch") || "";
      if (key) reorderLookupBatch(key);
      return;
    }

    const refreshOrderBtn = e.target.closest("[data-refresh-order]");
    if (refreshOrderBtn) {
      e.preventDefault();
      const oid = refreshOrderBtn.getAttribute("data-refresh-order") || "";
      if (oid) refreshOrderProgress(oid, refreshOrderBtn);
      return;
    }

    const updateTargetBtn = e.target.closest("[data-update-target-oid]");
    if (updateTargetBtn) {
      e.preventDefault();
      const oid = updateTargetBtn.getAttribute("data-update-target-oid") || "";
      const type = updateTargetBtn.getAttribute("data-update-target-type") || "link";
      const inputId = updateTargetBtn.getAttribute("data-update-target-input") || "";
      if (oid) submitCustomerTargetUpdate(oid, type, inputId, updateTargetBtn);
      return;
    }

    const videoBtn = e.target.closest("[data-video-order-id]");
    if (videoBtn) {
      e.preventDefault();
      const oid = videoBtn.getAttribute("data-video-order-id") || "";
      const tok = videoBtn.getAttribute("data-video-token") || "";
      openVideoGuideModal(oid, tok);
      return;
    }

    const modalLookupBtn = e.target.closest("[data-modal-lookup-order]");
    if (modalLookupBtn) {
      e.preventDefault();
      const oid = modalLookupBtn.getAttribute("data-modal-lookup-order") || "";
      closePaymentModal();
      switchTab("lookup");
      const lInp = document.getElementById("lookupInput");
      if (lInp && oid) {
        lInp.value = oid;
        performLookup();
      }
      return;
    }

    const notifyBtn = e.target.closest("[data-enable-notify]");
    if (notifyBtn) {
      e.preventDefault();
      const oid = notifyBtn.getAttribute("data-enable-notify") || "";
      if (oid) enableBrowserNotify(oid);
      return;
    }

    const removeVoucherBtn = e.target.closest("[data-remove-voucher]");
    if (removeVoucherBtn) {
      e.preventDefault();
      const scope = removeVoucherBtn.getAttribute("data-remove-voucher") || "";
      if (scope) removeVoucherForScope(scope);
      return;
    }

    const switchTabBtn = e.target.closest("[data-switch-tab]");
    if (switchTabBtn) {
      e.preventDefault();
      const targetTab = switchTabBtn.getAttribute("data-switch-tab") || "";
      if (targetTab && typeof switchTab === "function") {
        switchTab(targetTab);
      }
      return;
    }

    const retryLookupBtn = e.target.closest('[data-action="retry-lookup"]');
    if (retryLookupBtn) {
      e.preventDefault();
      if (typeof performLookup === "function") {
        performLookup();
      }
      return;
    }

    const lookupRow = e.target.closest("[data-lookup-order]");
    if (lookupRow) {
      e.preventDefault();
      const oid = lookupRow.getAttribute("data-lookup-order") || "";
      if (oid) runOrderLookup(oid);
      return;
    }

    const vipOrderNowBtn = e.target.closest("#btnHomeVipOrderNow");
    if (vipOrderNowBtn) {
      e.preventDefault();
      if (typeof handleHomeVipOrderNowClick === "function") {
        handleHomeVipOrderNowClick();
      }
      return;
    }

    const vipTrigger = e.target.closest('#headerVipBadge, #btnVipAtfStripOpen, [data-open-vip-tab="1"], .vip-zalo-inline-hint');
    if (vipTrigger) {
      const isModifiedClick =
        Boolean(e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) ||
        (typeof e.button === "number" && e.button !== 0);
      const hasInlineVipPanel = Boolean(document.getElementById("panel-vip"));
      if (!isModifiedClick && hasInlineVipPanel && gVipPublicEnabled) {
        e.preventDefault();
        if (vipTrigger.closest("#cartModal") && typeof closeCartModal === "function") {
          try { closeCartModal(); } catch (_) {}
        }
        openInlineVipTab({ scroll: true });
        return;
      }
    }

    const btn = e.target.closest(".service-tab-btn, .mobile-bottom-nav-btn, [role='tab'][data-tab]");
    if (
      btn &&
      !btn.classList.contains("btn-video-tab") &&
      !btn.classList.contains("btn-tool-tab") &&
      !btn.classList.contains("tool-tab-pill") &&
      !btn.hasAttribute("data-subtool")
    ) {
      const inlineHandler = btn.getAttribute("onclick") || "";
      if (inlineHandler.includes("switchTab")) return;
      const tab = btn.dataset.tab || btn.getAttribute("data-tab");
      if (tab) {
        e.preventDefault();
        if (btn.closest("#mobileBottomSheet") && typeof closeMobileBottomSheet === "function") {
          closeMobileBottomSheet();
        }
        if (btn.closest("#dthSideDrawer") && typeof closeDthSideDrawer === "function") {
          closeDthSideDrawer(false);
        }
        switchTab(tab);
      }
    }
  } catch (err) {}
});

// Deep link ?tool=... : cuộn tới khu vực công cụ sau khi tab đã render.
function scrollToolsSectionIntoView() {
  const run = () => {
    const target = document.getElementById("panel-tools") || document.getElementById("toolsStudioTabs");
    if (!target || !target.getClientRects().length || typeof target.scrollIntoView !== "function") return false;
    const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    target.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    return true;
  };
  setTimeout(() => { if (!run()) setTimeout(run, 360); }, 320);
}

// Đánh số chương (01, 02, ...) liên tục theo các khối đang hiển thị, không nhảy số khi khối bị ẩn.
function renumberLandingChapters() {
  const idxEls = document.querySelectorAll("#main-content .lh-chapter__idx");
  let n = 0;
  idxEls.forEach((el) => {
    if (!el.getClientRects().length) return;
    n += 1;
    const label = String(n).padStart(2, "0");
    if (el.textContent !== label) el.textContent = label;
  });
}

function initLandingChapterNumbering() {
  if (!document.body || !document.querySelector("#main-content .lh-chapter__idx")) return;
  let raf = 0;
  const schedule = () => {
    if (raf) return;
    raf = requestAnimationFrame(() => { raf = 0; renumberLandingChapters(); });
  };
  schedule();
  try {
    const mo = new MutationObserver(schedule);
    mo.observe(document.body, { attributes: true, attributeFilter: ["class", "data-active-tab"] });
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-active-tab"] });
  } catch (_) {}
  window.addEventListener("resize", schedule, { passive: true });
}

// Thẻ dịch vụ đang bảo trì: mở đúng tab (có thông báo bảo trì + nút "Báo khi mở lại") thay vì chuyển cứng sang /status.
// A shared link such as /?tab=hotlike opens another tab while that service is closed: say why.
function showClosedServiceNotice(requestedTab) {
  const orderTabs = ["hotlike", "chungsuc", "locket", "mxh", "premium"];
  const main = document.querySelector("main");
  if (!main || !orderTabs.includes(requestedTab) || document.getElementById("dthClosedServiceNotice")) return;
  if (isServiceTabEnabled(requestedTab) && document.getElementById(`panel-${requestedTab}`)) return;
  const name = resolveMaintenanceServiceLabel(requestedTab, "");
  const box = document.createElement("div");
  box.id = "dthClosedServiceNotice";
  box.className = "dth-closed-service-notice";
  box.setAttribute("role", "status");
  box.innerHTML = `
    <p><strong>${escapeHtmlSafe(name)}</strong> đang tạm bảo trì nên chưa nhận đơn mới. Bạn có thể đặt dịch vụ khác bên dưới.</p>
    <button type="button" class="action-btn" data-maint-service="${escapeHtmlSafe(requestedTab)}">Báo khi mở lại</button>
    <button type="button" class="dth-closed-service-notice__close" aria-label="Đóng thông báo">&times;</button>`;
  box.querySelector(".dth-closed-service-notice__close").addEventListener("click", () => box.remove());
  main.prepend(box);
}

function initMaintenanceServiceCards() {
  const cards = document.querySelectorAll("#dthServicePicker .dth-svc-card.is-maintenance[data-tab-target]");
  cards.forEach((card) => {
    if (card.dataset.maintBound === "1") return;
    card.dataset.maintBound = "1";
    const tab = String(card.dataset.tabTarget || "").trim();
    if (!tab) return;
    card.setAttribute("role", "button");
    card.setAttribute("tabindex", "0");
    const link = card.querySelector(".dth-svc-card__maint-link");
    if (link) link.textContent = "Báo khi mở lại";
    const open = (ev) => {
      if (ev) ev.preventDefault();
      if (ev?.target?.closest(".dth-svc-card__maint-link") && window.matchMedia("(max-width: 768px)").matches &&
          typeof openMaintenanceAlertModal === "function") {
        openMaintenanceAlertModal(tab, card.querySelector(".dth-svc-card__title")?.textContent.trim() || "");
        return;
      }
      const panelEl = document.getElementById(`panel-${tab}`);
      if (!panelEl) {
        const titleEl = card.querySelector(".dth-svc-card__title");
        const svcName = titleEl ? titleEl.textContent.trim() : "";
        if (typeof openMaintenanceAlertModal === "function") {
          openMaintenanceAlertModal(tab, svcName);
          return;
        }
        window.location.href = `/status`;
        return;
      }
      try { switchTab(tab); } catch (_) { window.location.href = `/home?tab=${encodeURIComponent(tab)}`; return; }
      const bar = document.getElementById("lhStep2Bar") || document.getElementById("mainServiceNav");
      if (bar && typeof bar.scrollIntoView === "function") bar.scrollIntoView({ behavior: "smooth", block: "start" });
      setTimeout(() => {
        const notifyBtn = document.querySelector(`.dth-maint-alert-btn[data-maint-service="${tab}"]:not([hidden])`);
        if (notifyBtn && typeof notifyBtn.focus === "function") notifyBtn.focus({ preventScroll: true });
      }, 420);
    };
    card.addEventListener("click", open);
    card.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") open(ev);
    });
  });
}

// ==========================================
// INITIALIZATION BOOTSTRAP (Zero-Freeze & Fault-Tolerant)
// ==========================================
function bootstrapApp() {
  const allowedTabs = "hotlike chungsuc locket mxh premium nap top vip giftcode lookup tools guide".split(" ");
  const params = new URLSearchParams(window.location.search);
  const gcParam = (params.get("giftcode") || params.get("gc") || "").trim();
  const rawPlatHint = (params.get("platform") || params.get("plat") || "").trim();
  const hasValidMxhPlatHint = Boolean(rawPlatHint && MXH_PLATFORM_KEYS.includes(normalizeMxhPlatformKey(rawPlatHint) || rawPlatHint.toLowerCase()));
  const rawToolParam = (params.get("tool") || params.get("subtool") || "").trim();
  const rawHashTool = /^#tool-([a-z0-9_-]+)$/i.test(window.location.hash || "") ? window.location.hash.replace(/^#tool-/i, "") : "";
  const resolvedSubtool = normalizeSubtoolSlug(rawToolParam || rawHashTool);
  const rawReq = gcParam ? "giftcode" : (params.get("tab") || (resolvedSubtool ? "tools" : (hasValidMxhPlatHint ? "mxh" : "")) || window.location.hash);
  const reqTab = rawReq ? normalizeTabKey(rawReq) : "";
  if (reqTab === "lookup") {
    const qOrd = (params.get("order") || params.get("code") || params.get("q") || "").trim();
    window.location.replace(qOrd ? `/tra-cuu?order=${encodeURIComponent(qOrd)}` : "/tra-cuu");
    return;
  }
  const hadExplicitUrlTarget = Boolean(reqTab && allowedTabs.includes(reqTab));
  window.__dthInitialUrlTarget = hadExplicitUrlTarget ? reqTab : "";

  // 1. Critical Path đồng bộ: Tabs, Routing, Banner, Giỏ hàng, Thanh toán & Đồng bộ Zalo
  try { initTabs(); } catch (e) { console.error("initTabs error:", e); }
  gIsInitialBootSwitch = window.__dthBootSwitching = true;
  try { initUrlRouting(); } catch (e) { console.error("initUrlRouting error:", e); }
  finally { gIsInitialBootSwitch = window.__dthBootSwitching = false; }
  try { checkInAppBrowser(); } catch (e) { console.error("checkInAppBrowser error:", e); }
  try { initPaymentModal(); } catch (e) { console.error("initPaymentModal error:", e); }
  try { initMandatoryZaloSync(); } catch (e) { console.error("initMandatoryZaloSync error:", e); }
  try { captureAffiliateRefFromUrl(); } catch (e) { console.error("captureAffiliateRefFromUrl error:", e); }
  try { initVoucherSystem(); } catch (e) { console.error("initVoucherSystem error:", e); }
  try { renderCartBadge(); } catch (e) { console.error("renderCartBadge error:", e); }
  try { if (typeof initDthUiEnhancements === "function") initDthUiEnhancements(); } catch (e) { console.error("initDthUiEnhancements error:", e); }
  try { initLandingChapterNumbering(); } catch (e) { console.error("initLandingChapterNumbering error:", e); }
  try { showClosedServiceNotice(reqTab); } catch (e) { console.error("showClosedServiceNotice error:", e); }
  try { initMaintenanceServiceCards(); } catch (e) { console.error("initMaintenanceServiceCards error:", e); }

  // 2. Xác định & khởi tạo ĐÚNG 1 tab đang hiển thị đầu tiên (First Paint tối ưu)
  let resolvedTab = "hotlike";
  try {
    const se = window.gServicesEnabled || { hotlike: true, chungsuc: true, locket: true, mxh: true, premium: true };
    const enHotlike = se.hotlike !== false;
    const enChungsuc = se.chungsuc !== false;
    const enLocket = se.locket !== false;
    const enMxh = se.mxh !== false;
    const enPremium = se.premium !== false;
    const firstEnabledTab = enHotlike
      ? "hotlike"
      : (enChungsuc ? "chungsuc" : (enLocket ? "locket" : (enMxh ? "mxh" : (enPremium ? "premium" : "lookup"))));
    const guideTopicParam = (params.get("topic") || "").trim().toLowerCase();

    if (hadExplicitUrlTarget) {
      if (
        (reqTab === "hotlike" && !enHotlike) ||
        (reqTab === "chungsuc" && !enChungsuc) ||
        (reqTab === "locket" && !enLocket) ||
        (reqTab === "mxh" && !enMxh) ||
        (reqTab === "premium" && !enPremium) ||
        (reqTab === "vip" && !gVipPublicEnabled)
      ) {
        resolvedTab = firstEnabledTab;
      } else {
        resolvedTab = reqTab;
      }
      window.__dthInitialUrlTarget = resolvedTab;
    } else {
      resolvedTab = firstEnabledTab;
    }

    const isLandingStep1Default = Boolean(
      !hadExplicitUrlTarget &&
      document.body &&
      (document.body.classList.contains("lh-landing-body") || document.body.dataset.lhRefresh === "1")
    );

    if (!isLandingStep1Default) {
      if (resolvedTab === "guide" && guideTopicParam && GUIDE_VALID_TOPICS.includes(guideTopicParam)) {
        gGuideActiveTopic = guideTopicParam;
      }

      if (resolvedTab === "mxh") {
        applyMxhDeepLinkParams(params, { renderIfLoaded: true });
      }
      ensureTabModuleInited(resolvedTab);
      if (resolvedTab === "hotlike") {
        applyHotlikeDeepLinkParams(params, { forceDispatch: true });
      }
      gIsInitialBootSwitch = window.__dthBootSwitching = true;
      try {
        switchTab(resolvedTab);
      } finally {
        gIsInitialBootSwitch = window.__dthBootSwitching = false;
      }

      if (resolvedTab === "guide" && guideTopicParam && GUIDE_VALID_TOPICS.includes(guideTopicParam)) {
        openGuideTopic(guideTopicParam, { scroll: true, syncUrl: false });
      }
      if (resolvedTab === "tools" && resolvedSubtool) {
        switchFreeToolTab(resolvedSubtool, { scrollPill: true, syncUrl: false });
        scrollToolsSectionIntoView();
      }
    } else {
      document.documentElement.removeAttribute("data-active-tab");
      if (document.body) document.body.removeAttribute("data-active-tab");
      document.querySelectorAll(".tab-content-panel").forEach((p) => {
        p.classList.remove("active");
        p.setAttribute("aria-hidden", "true");
      });
      document.querySelectorAll(".dth-svc-card[data-service-card-tab]").forEach((card) => {
        card.classList.remove("is-selected", "lh-tile--active");
        card.removeAttribute("aria-current");
      });
    }

    if (params.get("cart") === "open") {
      setTimeout(() => {
        try { openCartModal(); } catch (_) {}
      }, 60);
    }
  } catch (e) {
    console.error("Initial tab resolution error:", e);
  }

  try { checkAndRestorePendingOrder(); } catch (e) { console.error("checkAndRestorePendingOrder error:", e); }
  try { initPopupAnnouncementModalControls(); } catch (e) { console.error("initPopupAnnouncementModalControls error:", e); }
  try {
    if (typeof initHomeVipAboveFoldBoot === "function") {
      initHomeVipAboveFoldBoot(resolvedTab);
    }
  } catch (e) { console.error("initHomeVipAboveFoldBoot error:", e); }

  // 3. Đẩy toàn bộ tác vụ phụ không cần ở First Paint sang requestIdleCallback (timeout 1500ms / fallback 1200ms)
  // Các tab ẩn (tools, top, mxh, guide, chungsuc, locket, premium, giftcode, lookup) tự lazy-hydrate khi khách bấm mở tab.
  if (!gIdleBootTasksScheduled) {
    gIdleBootTasksScheduled = true;
    scheduleIdleTask(() => {
      try { SmartTargetMemory.init(); } catch (e) { console.error("SmartTargetMemory.init error:", e); }
      try { initPayForMeModalControls(); } catch (e) { console.error("initPayForMeModalControls error:", e); }
      try { initStorefrontBoostKit(); } catch (e) { console.error("initStorefrontBoostKit error:", e); }
      try { initLiveCatalogSync(); } catch (e) { console.error("initLiveCatalogSync error:", e); }
    }, 450, 1500);

    scheduleIdleTask(() => {
      try { TrafficBeacon.track(); } catch (e) { console.error("TrafficBeacon.track error:", e); }
      try { initVipTierCheckers(); } catch (e) { console.error("initVipTierCheckers error:", e); }
      try { initLiveTicker(); } catch (e) { console.error("initLiveTicker error:", e); }
      try { if (!document.getElementById("lhAnnounceBanner") && !(document.body && document.body.classList.contains("lh-landing-body"))) checkAndShowAnnouncement(); } catch (e) { console.error("checkAndShowAnnouncement error:", e); }
    }, 1200, 1500);
  }
}

// ==========================================
// 1. TĂNG HOT LIÊN QUÂN
// ==========================================
function initHotLikeUi() {
  const quantityInput = document.getElementById("hotLikeQuantity");
  if (!quantityInput) return;

  const status = document.getElementById("hotLikeStatus");
  const uidInput = document.getElementById("hotLikeUid");
  const zaloInput = document.getElementById("hotLikeZalo");
  if (zaloInput && !zaloInput.value.trim()) {
    try {
      const savedZalo = localStorage.getItem("dth_last_zalo") || "";
      if (savedZalo) zaloInput.value = savedZalo;
    } catch (e) {}
  }
  const summaryQuantity = document.getElementById("hotLikeSummaryQuantity");
  const summaryPrice = document.getElementById("hotLikeSummaryPrice");
  const summaryService = document.getElementById("hotLikeSummaryService");
  const quantityPolicy = document.getElementById("hotLikeQuantityPolicy");
  const quantityHint = document.getElementById("hotLikeQuantityHint");
  const maintenanceNotice = document.getElementById("hotLikeMaintenanceNotice");
  const buyButton = document.getElementById("btnBuyHotlike");
  const serviceOptions = Array.from(
    document.querySelectorAll('input[name="hotLikeService"]')
  );
  const selectedService = () => serviceOptions.find((option) => option.checked);

  const qtyControlWrap =
    document.getElementById("hotlikeQtyControlWrap") ||
    document.getElementById("hotLikeQtyControlWrap");
  const fixedQtyBadge = document.getElementById("hotLikeFixedQtyBadge");
  const qtySlider = document.getElementById("hotLikeQtySlider");
  const qtyPresetsWrap = document.getElementById("hotLikeQtyPresets");
  const maintCard = document.getElementById("hotLikeMaintenanceCard");
  const stickyService = document.getElementById("hotLikeStickyService");
  const stickyQty = document.getElementById("hotLikeStickyQty");
  const stickyUnitPrice = document.getElementById("hotLikeStickyUnitPrice");
  const stickyTotal = document.getElementById("hotLikeStickyTotal");

  const updateHotLikeSummary = () => {
    const service = selectedService();
    const minimum = service ? Number(service.dataset.minimum || 0) : 0;
    const rawMax = service
      ? Number(service.dataset.maximum || service.dataset.maxQuantity || service.dataset.max || 0)
      : 0;
    const maximum = Number.isFinite(rawMax) && rawMax > 0 ? rawMax : 0;
    const isFixedQty = Boolean(
      service &&
        (service.dataset.fixed === "true" ||
          service.dataset.isFixedQty === "true" ||
          (minimum > 0 && maximum > 0 && minimum === maximum))
    );
    if (isFixedQty && minimum > 0 && Number(quantityInput.value) !== minimum) {
      quantityInput.value = String(minimum);
    }

    const quantity = Number(quantityInput.value);
    const priceTiers = service
      ? JSON.parse(service.dataset.priceTiers)
      : [];
    const effectiveTier =
      [...priceTiers].reverse().find((tier) => quantity >= tier.quantity) ||
      priceTiers[0];
    let price = 0;
    if (
      Number.isSafeInteger(quantity) &&
      quantity >= minimum &&
      (maximum <= 0 || quantity <= maximum) &&
      priceTiers.length > 0
    ) {
      const upperTier = priceTiers.find(
        (tier) => quantity <= tier.quantity
      );
      if (!upperTier) {
        const lastTier = priceTiers[priceTiers.length - 1];
        price = Math.ceil(
          lastTier.sale_total_price +
            ((quantity - lastTier.quantity) *
              lastTier.sale_price_per_thousand) /
              1000
        );
      } else if (quantity === upperTier.quantity) {
        price = upperTier.sale_total_price;
      } else {
        const upperIndex = priceTiers.indexOf(upperTier);
        const lowerTier = priceTiers[upperIndex - 1];
        price = Math.ceil(
          lowerTier.sale_total_price +
            ((quantity - lowerTier.quantity) *
              (upperTier.sale_total_price - lowerTier.sale_total_price)) /
              (upperTier.quantity - lowerTier.quantity)
        );
      }
    }
    const isValid =
      service &&
      Number.isSafeInteger(quantity) &&
      quantity >= minimum &&
      (maximum <= 0 || quantity <= maximum) &&
      effectiveTier &&
      effectiveTier.sale_price_per_thousand > 0 &&
      Number.isSafeInteger(price);

    serviceOptions.forEach((option) => {
      const cardEl = option.closest(".hotlike-service-option");
      if (!cardEl) return;
      cardEl.classList.toggle("is-selected", option === service);
      const isOptMaint =
        option.dataset.maintenance === "true" || option.dataset.statusError === "true";
      cardEl.classList.toggle("is-maintenance-card", isOptMaint);
    });

    const hasAnyAvailable = serviceOptions.some(
      (opt) => !opt.disabled && opt.dataset.maintenance !== "true" && opt.dataset.statusError !== "true"
    );
    const maintenanceOption = serviceOptions.find(
      (option) => option.dataset.maintenance === "true"
    );
    const statusErrorOption = serviceOptions.find(
      (option) => option.dataset.statusError === "true"
    );
    const isFullMaint = !hasAnyAvailable && Boolean(maintenanceOption);
    const isFullUnknown = !hasAnyAvailable && !isFullMaint && Boolean(statusErrorOption);
    const hotlikeLayout = document.querySelector("#panel-hotlike .hotlike-layout");
    const hotlikeOrderCard = document.querySelector("#panel-hotlike .hotlike-order-card");
    const hotlikeStickyTop = document.querySelector("#panel-hotlike .dth-summary-tier-top");
    if (hotlikeLayout) {
      hotlikeLayout.classList.toggle("is-service-maintenance", isFullMaint);
      hotlikeLayout.classList.toggle("is-status-unknown", isFullUnknown);
    }
    [hotlikeOrderCard, hotlikeStickyTop].forEach((el) => {
      if (!el) return;
      const hideBlock = isFullMaint || isFullUnknown;
      el.hidden = hideBlock;
      if (hideBlock) {
        el.setAttribute("inert", "");
        el.setAttribute("aria-hidden", "true");
      } else {
        el.removeAttribute("inert");
        el.removeAttribute("aria-hidden");
      }
    });
    if (maintenanceNotice) {
      const showPartialNotice = hasAnyAvailable && Boolean(maintenanceOption || statusErrorOption);
      maintenanceNotice.hidden = !showPartialNotice;
      maintenanceNotice.textContent = showPartialNotice
        ? (maintenanceOption
            ? (maintenanceOption.dataset.maintenanceReason || "Một loại hot đang tạm bảo trì.")
            : "Một loại hot hiện chưa thể kiểm tra trạng thái.")
        : "";
    }
    if (maintCard) {
      const showStateCard = isFullMaint || isFullUnknown;
      maintCard.hidden = !showStateCard;
      maintCard.classList.toggle("is-maintenance-card", isFullMaint);
      maintCard.classList.toggle("is-neutral", isFullUnknown);
      const titleEl = maintCard.querySelector(".hotlike-state-title");
      if (titleEl) {
        titleEl.textContent = isFullMaint ? "Tăng Hot đang bảo trì" : "Đang kiểm tra trạng thái dịch vụ";
      }
      const maintMsgEl = maintCard.querySelector(".dth-maint-card-msg");
      if (maintMsgEl) {
        maintMsgEl.textContent = isFullMaint
          ? ((maintenanceOption && maintenanceOption.dataset.maintenanceReason) ||
             "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau.")
          : "Hiện chưa thể xác minh trạng thái dịch vụ Tăng Hot. Vui lòng thử lại sau.";
      }
      const notifyBtn = maintCard.querySelector("[data-maint-service]");
      if (notifyBtn) notifyBtn.hidden = !isFullMaint;
    }

    const uidVal = uidInput ? uidInput.value.trim() : "";
    const isGiftChecked = Boolean(document.getElementById("hotlikeIsGift")?.checked);
    const zaloDigits = zaloInput ? zaloInput.value.replace(/\D/g, "") : "";
    const consentCb = document.getElementById("privacyConsentCb_hotlike");
    const consentOk = !consentCb || consentCb.checked;
    const missingItems = [];
    if (!isGiftChecked && uidVal.length < 4) missingItems.push("UID Liên Quân");
    if (zaloDigits.length < 9) missingItems.push("SĐT Zalo");
    if (!consentOk) missingItems.push("đồng ý điều khoản");
    const missingHint = document.getElementById("hotLikeMissingHint");
    if (missingHint) {
      const showMissing = hasAnyAvailable && service && missingItems.length > 0;
      missingHint.hidden = !showMissing;
      missingHint.textContent = showMissing ? `Còn thiếu: ${missingItems.join(", ")}.` : "";
    }
    if (buyButton) {
      buyButton.disabled =
        !service ||
        service.disabled ||
        service.dataset.maintenance === "true" ||
        service.dataset.statusError === "true" ||
        !isValid ||
        missingItems.length > 0;
      buyButton.dataset.maintenance = (service && service.dataset.maintenance === "true") ? "true" : "false";
    }

    quantityInput.min = String(minimum || 2000);
    if (maximum > 0) quantityInput.max = String(maximum);
    else quantityInput.removeAttribute("max");

    quantityInput.readOnly = isFixedQty;
    quantityInput.disabled = isFixedQty;
    quantityInput.classList.toggle("is-qty-locked", isFixedQty);
    if (qtyControlWrap) qtyControlWrap.classList.toggle("is-qty-locked", isFixedQty);
    if (fixedQtyBadge) {
      fixedQtyBadge.hidden = !isFixedQty;
      if (isFixedQty) {
        fixedQtyBadge.textContent = `Gói cố định: ${minimum.toLocaleString("vi-VN")} lượt`;
      }
    }

    if (qtySlider) {
      const sliderWrap = qtySlider.closest(".dth-slider-wrap");
      qtySlider.disabled = isFixedQty;
      qtySlider.hidden = isFixedQty;
      if (sliderWrap) sliderWrap.hidden = isFixedQty;
      if (!isFixedQty) {
        const sliderMin = minimum > 0 ? minimum : 2000;
        const sliderMax = maximum > sliderMin ? maximum : Math.max(sliderMin * 25, 100000);
        const sliderVal = Math.min(sliderMax, Math.max(sliderMin, Number.isFinite(quantity) && quantity > 0 ? quantity : sliderMin));
        qtySlider.min = String(sliderMin);
        qtySlider.max = String(sliderMax);
        qtySlider.step = String(sliderMax - sliderMin >= 20000 ? 500 : 100);
        qtySlider.value = String(sliderVal);
        const pct = sliderMax > sliderMin ? ((sliderVal - sliderMin) * 100) / (sliderMax - sliderMin) : 0;
        qtySlider.style.setProperty("--slider-pct", `${pct.toFixed(1)}%`);
      }
    }

    if (qtyPresetsWrap) {
      qtyPresetsWrap.hidden = isFixedQty;
      if (!isFixedQty) {
        const effMin = minimum > 0 ? minimum : 2000;
        const candidates = [effMin, 5000, 10000, 20000, 50000];
        const validPresets = [];
        candidates.forEach((q) => {
          if (q >= effMin && (maximum <= 0 || q <= maximum) && !validPresets.includes(q)) {
            validPresets.push(q);
          }
        });
        qtyPresetsWrap.innerHTML = validPresets
          .map((q) => {
            const isActive = q === quantity;
            return (
              `<button type="button" class="dth-qty-chip${isActive ? " active is-active" : ""}" ` +
              `data-qty="${q}" aria-pressed="${isActive ? "true" : "false"}">${q.toLocaleString("vi-VN")}</button>`
            );
          })
          .join("");
      }
    }

    if (service) {
      summaryService.textContent = service.dataset.name;
      if (isFixedQty) {
        quantityPolicy.textContent = `Gói cố định ${minimum.toLocaleString("vi-VN")} lượt.`;
        quantityHint.textContent = `Gói này áp dụng số lượng cố định ${minimum.toLocaleString("vi-VN")} lượt.`;
      } else {
        quantityPolicy.textContent = maximum > 0
          ? `Từ ${minimum.toLocaleString("vi-VN")} đến ${maximum.toLocaleString("vi-VN")} lượt · Giá thay đổi theo số lượng.`
          : `Tối thiểu ${minimum.toLocaleString("vi-VN")} like · Giá thay đổi theo số lượng.`;
        quantityHint.textContent =
          `Nhập số nguyên từ ${minimum.toLocaleString("vi-VN")} trở lên. Giá được làm tròn lên đến đồng.`;
      }
    } else {
      summaryService.textContent = "Chưa có dịch vụ khả dụng";
      quantityPolicy.textContent = "Hiện chưa có dịch vụ khả dụng.";
      quantityHint.textContent = "Vui lòng quay lại sau.";
    }

    quantityInput.setAttribute("aria-invalid", String(!isValid));
    if (typeof setInputValidationState === "function") {
      const qtyErrMsg = !isFixedQty && !isValid
        ? (maximum > 0
            ? `Số lượng phải từ ${minimum.toLocaleString("vi-VN")} đến ${maximum.toLocaleString("vi-VN")} lượt.`
            : `Số lượng tối thiểu là ${minimum.toLocaleString("vi-VN")} lượt.`)
        : "";
      setInputValidationState(quantityInput, isFixedQty ? null : isValid, qtyErrMsg);
    }
    const formattedQty =
      Number.isFinite(quantity) && quantity > 0
        ? quantity.toLocaleString("vi-VN")
        : "—";
    summaryQuantity.textContent = formattedQty;

    const finalPrice = isValid && window.gHotlikeVipDiscountPct > 0
      ? Math.max(1000, Math.ceil((price * (100 - window.gHotlikeVipDiscountPct)) / 100))
      : price;
    window.gHotlikeSubtotalAfterVip = isValid ? finalPrice : 0;
    const voucherInfo = typeof renderVoucherSummaryRow === "function"
      ? renderVoucherSummaryRow("hotlike", window.gHotlikeSubtotalAfterVip)
      : { disc: 0, finalAmt: window.gHotlikeSubtotalAfterVip };
    const displayPrice = isValid ? voucherInfo.finalAmt : 0;
    window.gHotlikeLastDisplayPrice = isValid ? displayPrice : 0;

    if (isValid) {
      if (displayPrice === 0 && voucherInfo.disc > 0) {
        setElementVndPrice(summaryPrice, 0, { suffix: " (Thanh toán bằng Voucher)" });
      } else if (window.gHotlikeVipDiscountPct > 0) {
        setElementVndPrice(summaryPrice, displayPrice, {
          suffix: ` (Đã giảm ${window.gHotlikeVipDiscountPct}% VIP)`,
        });
      } else {
        setElementVndPrice(summaryPrice, displayPrice);
      }
    } else {
      summaryPrice.removeAttribute("data-vnd");
      summaryPrice.textContent = "—";
    }

    if (stickyService) {
      stickyService.textContent = service ? service.dataset.name : "Tăng Hot Liên Quân";
    }
    if (stickyQty) {
      stickyQty.textContent = formattedQty;
    }
    if (stickyUnitPrice) {
      const ratePer1k = effectiveTier ? Number(effectiveTier.sale_price_per_thousand || 0) : 0;
      if (ratePer1k > 0) {
        setElementVndPrice(stickyUnitPrice, ratePer1k, { suffix: " / 1k" });
      } else {
        stickyUnitPrice.removeAttribute("data-vnd");
        stickyUnitPrice.textContent = "—";
      }
    }
    if (stickyTotal) {
      if (isValid) {
        setElementVndPrice(stickyTotal, displayPrice);
      } else {
        stickyTotal.removeAttribute("data-vnd");
        stickyTotal.textContent = "—";
      }
    }
    if (typeof syncMobileStickyCheckout === "function") {
      syncMobileStickyCheckout();
    }
  };
  window.updateHotLikeSummary = updateHotLikeSummary;

  if (qtySlider && !qtySlider.dataset.bound) {
    qtySlider.dataset.bound = "1";
    const handleSliderInput = () => {
      if (quantityInput.readOnly || quantityInput.disabled) return;
      quantityInput.value = qtySlider.value;
      updateHotLikeSummary();
    };
    qtySlider.addEventListener("input", handleSliderInput);
    qtySlider.addEventListener("change", handleSliderInput);
  }

  if (qtyPresetsWrap && !qtyPresetsWrap.dataset.bound) {
    qtyPresetsWrap.dataset.bound = "1";
    qtyPresetsWrap.addEventListener("click", (e) => {
      const chip = e.target.closest(".dth-qty-chip[data-qty]");
      if (!chip || quantityInput.readOnly || quantityInput.disabled) return;
      const targetQty = Number(chip.dataset.qty || 0);
      if (targetQty > 0) {
        quantityInput.value = String(targetQty);
        updateHotLikeSummary();
      }
    });
  }

  quantityInput.addEventListener("input", updateHotLikeSummary);
  if (uidInput && !uidInput.dataset.hlBound) {
    uidInput.dataset.hlBound = "1";
    uidInput.addEventListener("input", updateHotLikeSummary);
  }
  if (zaloInput && !zaloInput.dataset.hlBound) {
    zaloInput.dataset.hlBound = "1";
    zaloInput.addEventListener("input", updateHotLikeSummary);
  }
  const hlConsentCb = document.getElementById("privacyConsentCb_hotlike");
  if (hlConsentCb && !hlConsentCb.dataset.hlBound) {
    hlConsentCb.dataset.hlBound = "1";
    hlConsentCb.addEventListener("change", updateHotLikeSummary);
  }
  const hlGiftCb = document.getElementById("hotlikeIsGift");
  if (hlGiftCb && !hlGiftCb.dataset.hlBound) {
    hlGiftCb.dataset.hlBound = "1";
    hlGiftCb.addEventListener("change", updateHotLikeSummary);
  }
  serviceOptions.forEach((option) => {
    option.addEventListener("change", () => {
      const minimum = Number(option.dataset.minimum);
      if (option.dataset.fixed === "true" || Number(quantityInput.value) < minimum) {
        quantityInput.value = String(minimum);
      }
      updateHotLikeSummary();
    });
  });
  updateHotLikeSummary();

  const checkHotBtn = document.getElementById("btnCheckHotUid");
  const resultBox = document.getElementById("hotLikeUidResult");
  const UID_CACHE_TTL_MS = 60000;
  const uidRamCache = new Map();
  let uidAutoTimer = null;
  let uidCheckSeq = 0;

  const getCachedUidResult = (cacheKey) => {
    const now = Date.now();
    const ramHit = uidRamCache.get(cacheKey);
    if (ramHit && (now - ramHit.ts) < UID_CACHE_TTL_MS) {
      return ramHit.data;
    }
    try {
      const raw = sessionStorage.getItem(`dth_uid_check:${cacheKey}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.ts && (now - parsed.ts) < UID_CACHE_TTL_MS && parsed.data) {
          uidRamCache.set(cacheKey, parsed);
          return parsed.data;
        }
      }
    } catch (_) {}
    return null;
  };

  const setCachedUidResult = (cacheKey, payload) => {
    const entry = { ts: Date.now(), data: payload };
    uidRamCache.set(cacheKey, entry);
    try {
      sessionStorage.setItem(`dth_uid_check:${cacheKey}`, JSON.stringify(entry));
    } catch (_) {}
  };

  const setStatusText = (msg, kind = "") => {
    if (!status) return;
    status.textContent = msg;
    status.classList.toggle("is-error", kind === "error");
    status.classList.toggle("is-success", kind === "success");
  };

  const renderUidResultCard = (data, uid) => {
    if (!resultBox) return;
    const qtyVal = Number(quantityInput.value || 0);
    const warns = (Array.isArray(data.warnings) ? data.warnings : []).filter((w) => {
      if (qtyVal > 99000 && String(w).includes("99.000")) return false;
      return Boolean(String(w || "").trim());
    });
    const rawName = String(data.player_name || "").trim();
    const isVerified = Boolean(data.verified && rawName);
    const safeUid = escapeHtmlSafe(uid);
    const safeName = escapeHtmlSafe(rawName);
    const safeNote = escapeHtmlSafe(data.note || "");

    const hasMeta =
      (data.current_hot !== null && data.current_hot !== undefined) ||
      (data.post_count !== null && data.post_count !== undefined) ||
      isVerified;

    let heroHtml = "";
    if (isVerified) {
      setStatusText(`Đã tìm thấy nhân vật: ${rawName}`, "success");
      heroHtml = `
        <div class="hotlike-uid-hero">
          <span class="hotlike-uid-hero-icon" aria-hidden="true"><i class="fa-solid fa-gamepad"></i></span>
          <div class="hotlike-uid-hero-body">
            <span class="hotlike-uid-hero-label">Tên nhân vật trong game</span>
            <strong class="hotlike-uid-name">${safeName}</strong>
          </div>
        </div>
      `;
    } else {
      setStatusText(`UID ${uid} hợp lệ — bạn có thể đặt đơn bình thường.`, "success");
      heroHtml = `
        <div class="hotlike-uid-hero is-fallback">
          <span class="hotlike-uid-hero-icon" aria-hidden="true"><i class="fa-solid fa-circle-check"></i></span>
          <div class="hotlike-uid-hero-body">
            <span class="hotlike-uid-hero-label">Định dạng UID hợp lệ</span>
            <strong class="hotlike-uid-name">UID: ${safeUid}</strong>
          </div>
        </div>
      `;
    }

    const metaItems = [];
    if (hasMeta) {
      if (data.current_hot !== null && data.current_hot !== undefined) {
        metaItems.push(`
          <div class="hotlike-uid-meta-item">
            <span class="hotlike-uid-meta-label">Độ Hot hiện tại</span>
            <strong class="hotlike-uid-meta-val">${escapeHtmlSafe(Number(data.current_hot).toLocaleString("vi-VN"))}</strong>
          </div>
        `);
      }
      if (isVerified) {
        metaItems.push(`
          <div class="hotlike-uid-meta-item">
            <span class="hotlike-uid-meta-label">Trạng thái</span>
            <strong class="hotlike-uid-meta-val ${data.is_online ? "is-online" : "is-offline"}">${data.is_online ? "Đang Online" : "Offline"}</strong>
          </div>
        `);
      }
      if (data.post_count !== null && data.post_count !== undefined) {
        metaItems.push(`
          <div class="hotlike-uid-meta-item">
            <span class="hotlike-uid-meta-label">Số bài viết</span>
            <strong class="hotlike-uid-meta-val">${escapeHtmlSafe(String(data.post_count))}</strong>
          </div>
        `);
      }
    }

    const metaGridHtml = metaItems.length
      ? `<div class="hotlike-uid-meta-grid">${metaItems.join("")}</div>`
      : "";
    const noteHtml = !isVerified && safeNote
      ? `<div class="hotlike-uid-note">${safeNote}</div>`
      : "";
    const warnHtml = warns.length
      ? `<div class="hotlike-uid-warning"><i class="fa-solid fa-triangle-exclamation"></i> ${warns.map((w) => escapeHtmlSafe(w)).join("<br>")}</div>`
      : "";

    resultBox.style.display = "block";
    resultBox.innerHTML = `${heroHtml}${metaGridHtml}${noteHtml}${warnHtml}`;
    window._dthLastHotlikeUidCheck = {
      uid: String(uid || "").trim(),
      current_hot: data.current_hot !== undefined && data.current_hot !== null ? Number(data.current_hot) : null,
      player_name: rawName,
      verified: isVerified,
      checked_at: Date.now(),
    };
    if (uidInput) {
      setInputValidationState(uidInput, true);
    }
    if (uid && window.SmartTargetMemory) {
      window.SmartTargetMemory.remember("lq_uids", { value: uid, label: rawName || "" });
    }
  };

  const runHotlikeUidCheck = async ({ auto = false } = {}) => {
    const uid = (uidInput ? uidInput.value : "").trim();
    if (!/^\d{6,22}$/.test(uid)) {
      if (!auto) {
        setStatusText("Vui lòng nhập đúng UID Liên Quân (6–22 chữ số) trước khi kiểm tra.", "error");
        uidInput?.focus();
      } else {
        setStatusText("Nhập UID và bấm Check UID (hoặc nhấn Enter) để kiểm tra tên nhân vật trong game.");
      }
      if (resultBox) {
        resultBox.style.display = "none";
        resultBox.innerHTML = "";
      }
      return;
    }

    const selectedSvc = selectedService();
    const mode = selectedSvc ? selectedSvc.value : "moment";
    const cacheKey = `${mode}:${uid}`;
    const cached = getCachedUidResult(cacheKey);
    if (cached) {
      renderUidResultCard(cached, uid);
      return;
    }

    const reqSeq = ++uidCheckSeq;
    const origBtnHtml = checkHotBtn ? checkHotBtn.innerHTML : "";
    if (checkHotBtn) {
      checkHotBtn.disabled = true;
      checkHotBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    setStatusText("Đang kiểm tra thông tin UID Liên Quân...");

    try {
      const { res, data } = await safeFetchJson(
        `/api/hotlike/check-uid?uid=${encodeURIComponent(uid)}&mode=${encodeURIComponent(mode)}`
      );
      if (reqSeq !== uidCheckSeq) return;
      if (!res.ok || !data.ok) {
        throw new Error(data.error || data.msg || "Không tìm thấy nhân vật với UID này");
      }
      setCachedUidResult(cacheKey, data);
      renderUidResultCard(data, uid);
    } catch (err) {
      if (reqSeq !== uidCheckSeq) return;
      setStatusText(err.message || "Không tìm thấy nhân vật với UID này", "error");
      if (resultBox) {
        resultBox.style.display = "none";
        resultBox.innerHTML = "";
      }
    } finally {
      if (reqSeq === uidCheckSeq && checkHotBtn) {
        checkHotBtn.disabled = false;
        checkHotBtn.innerHTML = origBtnHtml;
      }
    }
  };

  if (checkHotBtn) {
    checkHotBtn.addEventListener("click", () => {
      clearTimeout(uidAutoTimer);
      runHotlikeUidCheck({ auto: false });
    });
  }

  if (uidInput) {
    uidInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        clearTimeout(uidAutoTimer);
        runHotlikeUidCheck({ auto: false });
      }
    });
    uidInput.addEventListener("input", () => {
      clearTimeout(uidAutoTimer);
      const val = uidInput.value.trim();
      if (!val) {
        setInputValidationState(uidInput, null);
        if (resultBox) {
          resultBox.style.display = "none";
          resultBox.innerHTML = "";
        }
        setStatusText("Nhập UID và bấm Check UID (hoặc nhấn Enter) để kiểm tra tên nhân vật trong game.");
        return;
      }
      if (!/^\d{6,22}$/.test(val)) {
        setInputValidationState(uidInput, false, "UID Liên Quân phải gồm 6–22 chữ số.");
        if (resultBox) {
          resultBox.style.display = "none";
          resultBox.innerHTML = "";
        }
        setStatusText("Nhập UID và bấm Check UID (hoặc nhấn Enter) để kiểm tra tên nhân vật trong game.");
        return;
      }
      setInputValidationState(uidInput, true);
      uidAutoTimer = setTimeout(() => {
        runHotlikeUidCheck({ auto: true });
      }, 600);
    });
  }
}

// ==========================================
// 1. CHUNG SỨC LIÊN QUÂN
// ==========================================
function applyChungSucPackagesData(data) {
  if (!data || typeof data !== "object") return;
  const hasCsPanel = Boolean(
    document.getElementById("panel-chungsuc") ||
      (document.getElementById("csCodeInput") && document.getElementById("btnSubmitCS"))
  );
  const hasHotlikePanel = Boolean(
    document.getElementById("panel-hotlike") ||
      document.getElementById("hotLikeMaintenanceNotice")
  );
  if (hasHotlikePanel && data.hotlike_service_status && data.hotlike_service_status.is_maintenance) {
    const reason =
      data.hotlike_service_status.reason ||
      "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau.";
    gHotlikeMaintenanceState = { is_maintenance: true, reason };
    showHotlikeMaintenanceNotice(reason);
    if (gMxhServices.length > 0) {
      populateMxhCatalogSelect("");
    }
  }
  if (hasCsPanel && data.success && data.packages) {
    gChungSucPackages = data.packages;
    renderCsPackages();
  }
}

function ensureChungSucPackagesLoaded(force = false) {
  const hasCsPanel = Boolean(
    document.getElementById("panel-chungsuc") ||
      (document.getElementById("csCodeInput") && document.getElementById("btnSubmitCS"))
  );
  if (!hasCsPanel && !force) return Promise.resolve(gChungSucPackages);
  if (!force && gTabDataLoaded.chungsuc) return Promise.resolve(gChungSucPackages);
  if (!force && gTabDataLoading.chungsuc && gCsPackagesPromise) return gCsPackagesPromise;

  if (!force) {
    try {
      const cached = sessionStorage.getItem("dth_cs_packages");
      const cachedTs = sessionStorage.getItem("dth_cs_packages_ts");
      if (cached && cachedTs && (Date.now() - parseInt(cachedTs, 10) < 600000)) {
        const parsed = JSON.parse(cached);
        if (parsed) {
          gChungSucPackages = parsed;
          renderCsPackages();
          gTabDataLoaded.chungsuc = true;
          return Promise.resolve(gChungSucPackages);
        }
      }
    } catch (e) {}
  }

  gTabDataLoading.chungsuc = true;
  gCsPackagesPromise = fetch("/api/chungsuc/packages")
    .then(r => r.json())
    .then(data => {
      if (data && data.success && data.packages) {
        try {
          sessionStorage.setItem("dth_cs_packages", JSON.stringify(data.packages));
          sessionStorage.setItem("dth_cs_packages_ts", String(Date.now()));
        } catch (e) {}
        gTabDataLoaded.chungsuc = true;
      }
      applyChungSucPackagesData(data);
      return gChungSucPackages;
    })
    .catch(err => {
      console.error("Error loading CS packages:", err);
      return gChungSucPackages;
    })
    .finally(() => {
      gTabDataLoading.chungsuc = false;
      gCsPackagesPromise = null;
    });
  return gCsPackagesPromise;
}

function initChungSuc() {
  const codeInput = document.getElementById("csCodeInput");
  const btnPaste = document.getElementById("btnPasteCS");
  const btnSubmit = document.getElementById("btnSubmitCS");
  const csZaloInput = document.getElementById("csZaloInput");
  if (csZaloInput && !csZaloInput.value.trim()) {
    try {
      const savedZalo = localStorage.getItem("dth_last_zalo") || "";
      if (savedZalo) csZaloInput.value = savedZalo;
    } catch (e) {}
  }
  const hasCsPanel = Boolean(codeInput && btnSubmit);
  const hasHotlikePanel = Boolean(
    document.getElementById("panel-hotlike") ||
      document.getElementById("hotLikeMaintenanceNotice")
  );
  if (!hasCsPanel && !hasHotlikePanel) return;

  // Lazy-load: chỉ tải danh sách gói Chung Sức ngay nếu panel Chung Sức đang active
  if (hasCsPanel && isPanelActive("panel-chungsuc")) {
    ensureChungSucPackagesLoaded(false);
  }

  // Auto clean code on input
  if (codeInput) {
    codeInput.addEventListener("input", () => {
      const raw = codeInput.value;
      const clean = extractInviteCode(raw);
      const badge = document.getElementById("csDetectedBadge");
      const badgeText = document.getElementById("csCleanCodeText");

      if (clean && clean.length >= 4) {
        badgeText.textContent = clean;
        badge.style.display = "block";
        setInputValidationState(codeInput, true);
      } else {
        badge.style.display = "none";
        setInputValidationState(
          codeInput,
          raw.trim() ? false : null,
          raw.trim() ? "Mã sự kiện Chung Sức phải có ít nhất 4 ký tự." : ""
        );
      }
    });
  }

  // Paste from clipboard button (skip if unified [data-action="paste"] handles it)
  if (btnPaste && !btnPaste.matches('[data-action="paste"][data-target]')) {
    btnPaste.addEventListener("click", async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (text) {
          codeInput.value = text;
          codeInput.dispatchEvent(new Event("input", { bubbles: true }));
          showToast("Đã dán nội dung từ bộ nhớ tạm!", "success");
        }
      } catch (e) {
        codeInput.focus();
        showToast("Vui lòng nhấn giữ ô nhập để dán link.", "info");
      }
    });
  }

  // Custom pack qty counter
  const minusBtn = document.getElementById("btnCsMinus");
  const plusBtn = document.getElementById("btnCsPlus");
  const qtyInput = document.getElementById("csCustomQty");

  if (minusBtn && plusBtn && qtyInput) {
    minusBtn.addEventListener("click", () => {
      let val = parseInt(qtyInput.value) || 4;
      if (val > 4) {
        qtyInput.value = val - 1;
        updateCsSummary();
      }
    });
    plusBtn.addEventListener("click", () => {
      let val = parseInt(qtyInput.value) || 4;
      qtyInput.value = val + 1;
      updateCsSummary();
    });
    qtyInput.addEventListener("input", updateCsSummary);
  }

  // Submit Chung Sức Order
  if (btnSubmit) {
    btnSubmit.addEventListener("click", handleCsSubmit);
  }
}

function extractInviteCode(text) {
  if (!text) return "";
  text = String(text).trim();
  if (/[<>]/.test(text)) return ""; // markup is not an invite code (same guard as utils.extract_invite_code)
  const matchDash = text.match(/--\s*([A-Za-z0-9_-]+)\s*--/);
  if (matchDash) return matchDash[1].trim();

  if (text.includes("http")) {
    const matchUrl = text.match(/[?&](?:code|id|invite|c|token)=([A-Za-z0-9_-]+)/);
    if (matchUrl) return matchUrl[1].trim();
  }

  const cleaned = text.replace(/\[\[.*?\]\]/g, "").trim();
  const matchKw = cleaned.match(/(?:mã\s*mời|mã|code)[:\s\-]*([A-Za-z0-9_-]{4,30})/i);
  if (matchKw) return matchKw[1].trim();

  const matchPure = cleaned.match(/^([A-Za-z0-9_-]{4,35})$/);
  if (matchPure) return matchPure[1].trim();

  const tokens = cleaned.match(/[A-Za-z0-9_-]{6,30}/g);
  if (tokens && tokens.length > 0) return tokens[0].trim();

  return cleaned.replace(/[^A-Za-z0-9_-]/g, "");
}

function renderCsPackages() {
  const container = document.getElementById("csPackagesList");
  if (!container) return;
  container.innerHTML = "";

  const orderKeys = ["full_3_ruong", "goi_1k2_sss", "goi_tuy_chon", "ruong_ss", "san_sss_700"];
  orderKeys.forEach(key => {
    const pkg = gChungSucPackages[key];
    if (!pkg) return;

    const card = document.createElement("div");
    card.className = `pkg-card cs-pkg-card ${key === gSelectedCsPkg ? "active" : ""}`;
    card.dataset.id = key;

    const badgeHtml = pkg.badge ? `<div class="pkg-badge">${escapeHtmlSafe(pkg.badge)}</div>` : "";
    const turnsHtml = pkg.turns ? `<div class="pkg-turns text-cyan">${escapeHtmlSafe(pkg.turns)} Lượt Buff</div>` : "";

    const pkgPriceNum = Number(pkg.price || 0);
    const pkgPriceText = pkgPriceNum > 0
      ? formatDthPrice(pkgPriceNum)
      : (pkg.price_formatted || "");
    card.innerHTML = `
      ${badgeHtml}
      <div class="pkg-name">${escapeHtmlSafe(pkg.name)}</div>
      <div class="pkg-price" ${pkgPriceNum > 0 ? `data-vnd="${pkgPriceNum}"` : ""}>${escapeHtmlSafe(pkgPriceText)}</div>
      ${turnsHtml}
      <div class="pkg-desc">${escapeHtmlSafe(pkg.desc || "")}</div>
      ${pkg.refund_policy ? `<div class="pkg-refund-note"><i class="fa-solid fa-shield"></i> ${escapeHtmlSafe(pkg.refund_policy)}</div>` : ""}
    `;

    card.addEventListener("click", () => {
      document.querySelectorAll(".cs-pkg-card").forEach(c => c.classList.remove("active"));
      card.classList.add("active");
      gSelectedCsPkg = key;

      const customBox = document.getElementById("csCustomPackBox");
      if (key === "goi_tuy_chon") {
        customBox.style.display = "block";
      } else {
        customBox.style.display = "none";
      }
      updateCsSummary();
    });

    container.appendChild(card);
  });

  updateCsSummary();
}

function updateCsSummary() {
  const pkg = gChungSucPackages[gSelectedCsPkg];
  if (!pkg) return;

  const summaryName = document.getElementById("csSummaryPkgName");
  const summaryTurns = document.getElementById("csSummaryTurns");
  const summaryTotal = document.getElementById("csSummaryTotal");
  const stickyName = document.getElementById("csStickyPkgName");
  const stickyTurns = document.getElementById("csStickyTurns");
  const stickyTotal = document.getElementById("csStickyTotal");

  let pkgNameText = pkg.name;
  let turnsText = `${pkg.turns} Lượt`;
  let totalAmount = Number(pkg.price || 0);

  if (gSelectedCsPkg === "goi_tuy_chon") {
    const qty = Math.max(4, parseInt(document.getElementById("csCustomQty")?.value, 10) || 4);
    const pPerPack = pkg.price_per_pack || 2222;
    const tPerPack = pkg.turns_per_pack || 38;
    const totalTurns = qty * tPerPack;
    totalAmount = qty * pPerPack;

    const csCustomTurnsEl = document.getElementById("csCustomTurns");
    if (csCustomTurnsEl) csCustomTurnsEl.textContent = totalTurns;
    pkgNameText = `Gói Tùy Chọn (${qty} gói)`;
    turnsText = `${totalTurns} Lượt`;
  }

  window.gCsLastDisplayPrice = totalAmount;
  if (summaryName) summaryName.textContent = pkgNameText;
  if (summaryTurns) summaryTurns.textContent = turnsText;
  if (summaryTotal) {
    if (totalAmount > 0) setElementVndPrice(summaryTotal, totalAmount);
    else summaryTotal.textContent = pkg.price_formatted || "0đ";
  }
  if (stickyName) stickyName.textContent = pkgNameText;
  if (stickyTurns) stickyTurns.textContent = turnsText;
  if (stickyTotal) {
    if (totalAmount > 0) setElementVndPrice(stickyTotal, totalAmount);
    else stickyTotal.textContent = pkg.price_formatted || "0đ";
  }
  if (typeof syncMobileStickyCheckout === "function") {
    syncMobileStickyCheckout();
  }
}

async function handleCsSubmit() {
  if (isCsSubmitting) return;
  const codeInput = document.getElementById("csCodeInput");
  const zaloInput = document.getElementById("csZaloInput");
  const btn = document.getElementById("btnSubmitCS");

  const raw = codeInput.value.trim();
  const clean = extractInviteCode(raw);

  if (!clean || clean.length < 4) {
    showToast("Vui lòng nhập Link hoặc Mã mời Chung Sức Liên Quân!", "error");
    codeInput.focus();
    return;
  }
  const zaloCheck = validateRequiredZaloInput(zaloInput);
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;
  if (!ensurePrivacyConsentForOrder("chungsuc")) return;

  const refCode = typeof getActiveAffiliateRefCode === "function" ? getActiveAffiliateRefCode() : "";
  const payload = {
    code: clean,
    package_id: gSelectedCsPkg,
    zalo: zalo,
    custom_packs: gSelectedCsPkg === "goi_tuy_chon" ? (parseInt(document.getElementById("csCustomQty")?.value, 10) || 4) : 0,
    privacy_consent: hasStoredPrivacyConsent(),
    ...(refCode ? { ref_code: refCode } : {})
  };

  if (isSubmittingOrder) return;
  isSubmittingOrder = true;
  isCsSubmitting = true;
  btn.disabled = true;
  btn.dataset.originalText = btn.innerHTML;
  btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang khởi tạo đơn hàng...</span>`;

  try {
    const retry = await getOrderRetryKey("chungsuc", payload);
    const idempotencyKey = retry.key;
    payload.client_request_id = idempotencyKey;
    payload.idempotency_key = idempotencyKey;
    const { data } = await safeFetchJson("/api/chungsuc/order", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey
      },
      body: JSON.stringify(payload)
    });
    if (data.success && data.order) {
      finishOrderRetry(retry);
      showToast(data.reused ? "Đơn đang chờ thanh toán — mở lại mã VietQR cũ." : "Khởi tạo đơn hàng thành công!", data.reused ? "info" : "success");
      saveRecentOrder(data.order);
      openPaymentModal({
        ...data.order,
        gift_url: data.gift_url || data.order?.gift_url || "",
        gift_token: data.gift_token || data.order?.gift_token || "",
        expires_at: data.expires_at ?? data.order?.expires_at_ms ?? data.order?.expires_at,
        server_time: data.server_time ?? data.order?.server_time,
        reused: Boolean(data.reused)
      });
    } else {
      if (!handleBackendZaloError(data, zaloInput)) {
        showToast(data.error || data.msg || "Không thể tạo đơn hàng.", "error");
      }
    }
  } catch (err) {
    showToast("Lỗi kết nối máy chủ: " + err.message, "error");
  } finally {
    btn.disabled = false;
    btn.innerHTML = btn.dataset.originalText || `<i class="fa-solid fa-bolt"></i> <span>Tạo Đơn & Thanh Toán Ngay</span>`;
    isCsSubmitting = false;
    isSubmittingOrder = false;
  }
}

// ==========================================
// 2. NÂNG CẤP LOCKET GOLD
// ==========================================
function hasVerifiedLocketProfile(user, target) {
  const uid = String(user?.uid || "").trim();
  const name = normalizeLocketTarget(target);
  return Boolean(name && user && uid && !/^(?:unknown|none|null|undefined|0|không xác định)$/i.test(uid)
    && user.found !== false && normalizeLocketTarget(user.username || "") === name);
}

const LOCKET_TARGET_ERROR = "Username Locket chỉ gồm chữ không dấu, số, dấu chấm, gạch dưới hoặc gạch ngang. Bạn cũng có thể dán link locket.cam/tên.";

function initLocket() {
  const userInput = document.getElementById("locketUserInput");
  const checkBtn = document.getElementById("btnCheckLocketUser");
  const submitBtn = document.getElementById("btnSubmitLocket");
  if (!userInput || !checkBtn) return;

  // Auto clean Locket input on blur / paste / enter and immediately reset checked profile on any edit
  if (userInput) {
    const resetLocketCheckedProfile = () => {
      if (gLocketUser !== null) {
        gLocketUser = null;
        const previewBox = document.getElementById("locketProfilePreview");
        if (previewBox) previewBox.style.display = "none";
        updateLocketSummary();
      }
    };
    const doClean = () => {
      const c = cleanLocketUser(userInput.value);
      if (!c && userInput.value.trim()) {
        setInputValidationState(userInput, false, LOCKET_TARGET_ERROR);
        return;
      }
      if (c && c !== userInput.value) {
        userInput.value = c;
        resetLocketCheckedProfile();
      }
    };
    userInput.addEventListener("input", resetLocketCheckedProfile);
    userInput.addEventListener("change", resetLocketCheckedProfile);
    userInput.addEventListener("blur", doClean);
    userInput.addEventListener("paste", (e) => {
      const paste = (e.clipboardData || window.clipboardData)?.getData("text");
      if (paste) {
        const c = cleanLocketUser(paste);
        if (c) {
          e.preventDefault();
          userInput.value = c;
          resetLocketCheckedProfile();
        }
      }
    });
    userInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        checkBtn.click();
      }
    });
  }

  // Package selector
  document.querySelectorAll(".locket-pkg-item").forEach(card => {
    card.addEventListener("click", () => {
      document.querySelectorAll(".locket-pkg-item").forEach(c => {
        c.classList.toggle("active", c === card);
        c.setAttribute("aria-pressed", String(c === card));
      });
      gLocketSelectedPkg = card.dataset.pkg;
      updateLocketSummary();
    });
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); card.click(); }
    });
  });

  // Check Profile
  checkBtn.addEventListener("click", async () => {
    const val = userInput.value.trim();
    if (!val) {
      showToast("Vui lòng nhập Username hoặc Link Locket Profile!", "error");
      userInput.focus();
      return;
    }
    if (!cleanLocketUser(val)) {
      rejectCartTarget(userInput, LOCKET_TARGET_ERROR);
      return;
    }

    gLocketUser = null;
    const preview = document.getElementById("locketProfilePreview");
    if (preview) preview.style.display = "none";
    updateLocketSummary();
    checkBtn.disabled = true;
    checkBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Kiểm tra...`;

    try {
      const zaloVal = (document.getElementById("locketZaloInput")?.value || "").trim();
      const { data } = await safeFetchJson("/api/locket/user-info", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: val,
          phone: zaloVal,
          zalo: zaloVal
        })
      });

      if (data.success && data.found !== false && data.user
          && hasVerifiedLocketProfile(data.user, val)
          && normalizeLocketTarget(userInput.value) === normalizeLocketTarget(val)) {
        gLocketUser = data.user;
        setInputValidationState(userInput, true);
        renderLocketUserPreview(data.user);
        updateLocketSummary();
        if (window.SmartTargetMemory) {
          const lkHandle = cleanLocketUser(data.user.username || val) || val;
          const lkDisplay = String(data.user.display_name || data.user.first_name || "").trim();
          window.SmartTargetMemory.remember("locket_users", { value: lkHandle, label: lkDisplay });
          if (zaloVal && zaloVal.length >= 9) {
            window.SmartTargetMemory.remember("zalo_phones", { value: zaloVal, label: zaloVal });
          }
        }
        const isPurchased = Boolean(data.exists || data.alreadyPurchased || data.is_existing_customer || (data.user && (data.user.alreadyPurchased || data.user.is_existing_customer)));
        const isVerified = Boolean(data.verified || (data.user && data.user.verified));
        const orderCode = isVerified ? (data.order_code || data.orderCode || data.existing_order_id || (data.user && (data.user.orderCode || data.user.existing_order_id)) || "") : "";

        if (isPurchased) {
          openExistingCustomerModal(data.user.username, orderCode, isVerified, data.user.uid || "");
        } else {
          try {
            localStorage.removeItem("dth_locket_purchased_" + String(val).toLowerCase());
            localStorage.removeItem("dth_locket_purchased_" + String(data.user.username).toLowerCase());
          } catch(e) {}
          showToast("Đã tìm thấy tài khoản Locket!", "success");
        }
      } else if (data.success && data.verified === true && data.order_code && data.user) {
        // A verified previous purchase can be recovered even if the upstream is down.
        // Do not treat it as proof of a live profile for a new order.
        openExistingCustomerModal(data.user.username, data.order_code, true, "");
      } else {
        gLocketUser = null;
        const preview = document.getElementById("locketProfilePreview");
        if (preview) preview.style.display = "none";
        updateLocketSummary();
        const message = !data.success && data.msg ? data.msg : "Chưa xác minh được tài khoản Locket. Kiểm tra lại username hoặc thử lại sau.";
        setInputValidationState(userInput, false, message);
        showToast(message, "error");
      }
    } catch (e) {
      showToast("Lỗi kiểm tra Locket: " + e.message, "error");
    } finally {
      checkBtn.disabled = false;
      checkBtn.innerHTML = `<i class="fa-solid fa-magnifying-glass"></i> Kiểm Tra`;
    }
  });

  // Submit Locket Order
  submitBtn.addEventListener("click", handleLocketSubmit);
  updateLocketSummary();
}

function renderLocketUserPreview(user) {
  const box = document.getElementById("locketProfilePreview");
  const avatar = document.getElementById("locketAvatarImg");
  const dName = document.getElementById("locketDisplayName");
  const uText = document.getElementById("locketUsernameText");
  const uidText = document.getElementById("locketUidText");
  const badge = document.getElementById("locketStatusBadge");

  // Firebase may refuse the photo or return an empty one: fall back to the initial, never to a white circle.
  const initial = Array.from(String(user.display_name || user.first_name || user.username || "L").trim())[0] || "L";
  const initialAvatar = "data:image/svg+xml;utf8," + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="56" height="56"><rect width="56" height="56" fill="#4F46E5"/>` +
    `<text x="28" y="36" text-anchor="middle" font-family="sans-serif" font-size="24" font-weight="700" fill="#fff">${escapeHtmlSafe(initial.toUpperCase())}</text></svg>`
  );
  const showInitial = () => { avatar.onload = avatar.onerror = null; avatar.src = initialAvatar; };
  avatar.referrerPolicy = "no-referrer";
  avatar.onerror = showInitial;
  avatar.onload = () => { if (avatar.naturalWidth < 2 || avatar.naturalHeight < 2) showInitial(); };
  avatar.src = user.profile_picture_url || initialAvatar;
  avatar.hidden = false;
  dName.textContent = user.display_name || user.username;
  uText.textContent = "@" + user.username;
  uidText.textContent = user.uid ? user.uid : "Không xác định";

  if (user.has_gold) {
    badge.className = "locket-badge gold";
    badge.innerHTML = '<i class="fa-solid fa-crown" style="color: var(--text-tint-gold);"></i> Đã có Gold (Nâng gia hạn / Giữ vĩnh viễn)';
  } else {
    badge.className = "locket-badge free";
    badge.innerHTML = '<i class="fa-solid fa-user-check" style="color: var(--text-tint-blue);"></i> Tài khoản Free (Chưa có Gold)';
  }

  box.style.display = "flex";
}

function updateLocketSummary() {
  const targetElem = document.getElementById("locketSummaryTarget");
  const pkgElem = document.getElementById("locketSummaryPkg");
  const totalElem = document.getElementById("locketSummaryTotal");
  const stickyTarget = document.getElementById("locketStickyTarget");
  const stickyPkg = document.getElementById("locketStickyPkg");
  const stickyTotal = document.getElementById("locketStickyTotal");

  const targetText = gLocketUser
    ? `@${gLocketUser.username} (${gLocketUser.display_name})`
    : "Chưa kiểm tra tài khoản";
  if (targetElem) targetElem.textContent = targetText;
  if (stickyTarget) stickyTarget.textContent = targetText;

  const activeCard = document.querySelector(".locket-pkg-item.active");
  let basePrice = Number(activeCard?.dataset?.price || 0);
  const pkgText = gLocketSelectedPkg === "with_dns"
    ? "Giữ Gold (Vĩnh Viễn) + DNS"
    : "Không Giữ Gold (1 Lần)";
  if (gLocketSelectedPkg === "with_dns") {
    if (!basePrice) basePrice = 30000;
  } else {
    if (!basePrice) basePrice = 10000;
  }
  if (pkgElem) pkgElem.textContent = pkgText;
  if (stickyPkg) stickyPkg.textContent = pkgText;
  const warrantyPill = document.getElementById("locketStickyWarrantyPill");
  if (warrantyPill) warrantyPill.textContent = gLocketSelectedPkg === "with_dns" ? "Bảo hành trọn đời" : "Kích hoạt 1 lần — không giữ Gold";

  window.gLocketSubtotal = basePrice;
  const voucherInfo = typeof renderVoucherSummaryRow === "function"
    ? renderVoucherSummaryRow("locket", basePrice)
    : { disc: 0, finalAmt: basePrice };
  window.gLocketLastDisplayPrice = voucherInfo.finalAmt;

  if (totalElem) {
    if (voucherInfo.finalAmt === 0 && voucherInfo.disc > 0) {
      setElementVndPrice(totalElem, 0, { suffix: " (Thanh toán bằng Voucher)" });
    } else {
      setElementVndPrice(totalElem, voucherInfo.finalAmt);
    }
  }
  if (stickyTotal) {
    setElementVndPrice(stickyTotal, voucherInfo.finalAmt);
  }
  if (typeof syncMobileStickyCheckout === "function") {
    syncMobileStickyCheckout();
  }
}

function updateLocketVoucherSummary() {
  updateLocketSummary();
}


function openExistingCustomerModal(username, existingOrderId = "", isVerified = false, uid = "") {
  const initialVerified = Boolean(isVerified && existingOrderId);
  gExistingCustomerData = {
    username,
    existingOrderId: initialVerified ? existingOrderId : "",
    verified: initialVerified,
    uid: uid || ""
  };

  const modal = document.getElementById("modalExistingCustomerLocket");
  const userSpan = document.getElementById("existingCustUsername");
  const orderSpan = document.getElementById("existingCustOrderId");
  const orderWrap = document.getElementById("existingCustOrderIdWrapper");
  const verifiedHint = document.getElementById("existingCustVerifiedHint");
  const btnGo = document.getElementById("btnGoToLookupExisting");
  const verifyBox = document.getElementById("existingCustVerifyBox");
  const verifyPhone = document.getElementById("existingCustVerifyPhone");
  const verifyError = document.getElementById("existingCustVerifyError");
  const btnVerify = document.getElementById("btnVerifyExistingLocket");

  if (userSpan) userSpan.textContent = username || "";
  if (modal) modal.style.display = "flex";

  function applyExistingModalState(verified, oid) {
    const cleanOid = (oid || "").trim();
    const unlocked = Boolean(verified && cleanOid);
    if (gExistingCustomerData) {
      gExistingCustomerData.verified = unlocked;
      gExistingCustomerData.existingOrderId = unlocked ? cleanOid : "";
    }

    if (unlocked) {
      if (orderSpan) orderSpan.textContent = cleanOid.startsWith("#") ? cleanOid : `#${cleanOid}`;
      if (orderWrap) orderWrap.style.display = "block";
      if (verifiedHint) verifiedHint.style.display = "inline";
      if (btnGo) {
        btnGo.style.display = "inline-flex";
        btnGo.onclick = function() {
          closeExistingCustomerModal();
          switchTab("lookup");
          const lookupInp = document.getElementById("lookupInput");
          if (lookupInp) {
            lookupInp.value = cleanOid;
            setTimeout(() => {
              performLookup();
            }, 150);
          }
        };
      }
      if (verifyBox) verifyBox.style.display = "none";
      if (verifyError) {
        verifyError.textContent = "";
        verifyError.style.display = "none";
      }
    } else {
      if (orderSpan) orderSpan.textContent = "";
      if (orderWrap) orderWrap.style.display = "none";
      if (verifiedHint) verifiedHint.style.display = "none";
      if (btnGo) {
        btnGo.style.display = "none";
        btnGo.onclick = null;
      }
      if (verifyBox) verifyBox.style.display = "flex";
      if (verifyError) {
        verifyError.textContent = "";
        verifyError.style.display = "none";
      }
      if (verifyPhone) {
        verifyPhone.value = "";
        verifyPhone.focus();
      }
    }
  }

  applyExistingModalState(initialVerified, existingOrderId);

  async function submitExistingVerification() {
    if (!verifyPhone || !btnVerify) return;
    const phone = verifyPhone.value.trim();
    if (!phone) {
      if (verifyError) {
        verifyError.textContent = "Vui lòng nhập SĐT Zalo đã dùng khi mua đơn cũ.";
        verifyError.style.display = "block";
      }
      verifyPhone.focus();
      return;
    }

    if (verifyError) {
      verifyError.textContent = "";
      verifyError.style.display = "none";
    }

    btnVerify.disabled = true;
    btnVerify.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Đang xác minh...`;

    try {
      const { res, data } = await safeFetchJson("/api/locket/verify-existing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: gExistingCustomerData ? gExistingCustomerData.username : username,
          uid: gExistingCustomerData ? gExistingCustomerData.uid : (uid || ""),
          phone,
          zalo: phone
        })
      });

      const unlockedCode = (data && (data.order_code || data.orderCode || data.existing_order_id)) || "";
      if (res.ok && data && data.verified && unlockedCode) {
        applyExistingModalState(true, unlockedCode);
        showToast("Xác minh thành công! Đã mở khóa mã đơn hàng cũ.", "success");
      } else {
        if (verifyError) {
          verifyError.textContent = (data && (data.msg || data.error)) || "Số điện thoại Zalo không khớp với đơn hàng đã mua.";
          verifyError.style.display = "block";
        }
      }
    } catch (err) {
      if (verifyError) {
        verifyError.textContent = err.message || "Lỗi kết nối máy chủ khi xác minh.";
        verifyError.style.display = "block";
      }
    } finally {
      btnVerify.disabled = false;
      btnVerify.innerHTML = `<i class="fa-solid fa-shield-halved"></i> Xác minh &amp; Xem đơn cũ`;
    }
  }

  if (btnVerify) {
    btnVerify.onclick = submitExistingVerification;
  }
  if (verifyPhone) {
    verifyPhone.onkeydown = function(e) {
      if (e.key === "Enter") {
        e.preventDefault();
        submitExistingVerification();
      }
    };
  }

  const btnForce = document.getElementById("btnForceBuyNewLocket");
  if (btnForce) {
    btnForce.onclick = function() {
      closeExistingCustomerModal();
      handleLocketSubmit(true);
    };
  }
}

function closeExistingCustomerModal() {
  const modal = document.getElementById("modalExistingCustomerLocket");
  if (modal) modal.style.display = "none";
}

async function handleLocketSubmit(forceNew = false) {
  if (typeof forceNew !== "boolean") forceNew = false;
  if (isLocketSubmitting) return;
  const userInput = document.getElementById("locketUserInput");
  const zaloInput = document.getElementById("locketZaloInput");
  const btn = document.getElementById("btnSubmitLocket");

  const val = userInput.value.trim();
  const isGift = Boolean(document.getElementById("locketIsGift")?.checked);
  const senderName = (document.getElementById("locketSenderName")?.value || "").trim();
  const wishMessage = (document.getElementById("locketWishMessage")?.value || "").trim();

  if (!isGift && !val) {
    showToast("Vui lòng nhập Username hoặc Link Locket!", "error");
    userInput.focus();
    return;
  }
  if (!isGift && !hasVerifiedLocketProfile(gLocketUser, val)) {
    showToast("Vui lòng kiểm tra và xác minh tài khoản Locket trước khi đặt đơn.", "warning");
    userInput?.focus();
    return;
  }
  const zaloCheck = validateRequiredZaloInput(zaloInput);
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;
  if (!ensurePrivacyConsentForOrder("locket")) return;

  const refCode = typeof getActiveAffiliateRefCode === "function" ? getActiveAffiliateRefCode() : "";
  const payload = {
    username: val,
    package_type: gLocketSelectedPkg,
    zalo: zalo,
    uid: gLocketUser ? gLocketUser.uid : "",
    avatar: gLocketUser ? gLocketUser.profile_picture_url : "",
    force_new: forceNew,
    is_gift: isGift,
    sender_name: senderName,
    wish_message: wishMessage,
    ...(isGift ? collectGift3DOptions("locket") : {}),
    voucher_code: typeof getAppliedVoucherCode === "function" ? getAppliedVoucherCode("locket") : "",
    privacy_consent: hasStoredPrivacyConsent(),
    ...(refCode ? { ref_code: refCode } : {})
  };

  if (isSubmittingOrder) return;
  isSubmittingOrder = true;
  isLocketSubmitting = true;
  btn.disabled = true;
  btn.dataset.originalText = btn.innerHTML;
  btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang khởi tạo đơn hàng...</span>`;

  try {
    const retry = await getOrderRetryKey("locket", payload);
    const idempotencyKey = retry.key;
    payload.client_request_id = idempotencyKey;
    payload.idempotency_key = idempotencyKey;
    const { data } = await safeFetchJson("/api/locket/order", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey
      },
      body: JSON.stringify(payload)
    });
    const isPurchased = Boolean(data.exists || data.alreadyPurchased || data.is_existing_customer || (data.user && (data.user.alreadyPurchased || data.user.is_existing_customer)));
    const isVerified = Boolean(data.verified || (data.user && data.user.verified));
    const orderCode = isVerified ? (data.order_code || data.orderCode || data.existing_order_id || (data.user && (data.user.orderCode || data.user.existing_order_id)) || "") : "";
    if (isPurchased) {
      openExistingCustomerModal(
        data.username || (data.user && data.user.username) || val,
        orderCode,
        isVerified,
        data.uid || (data.user && data.user.uid) || payload.uid || ""
      );
      return;
    }
    if (data.success && (data.order || data.paid_by_voucher)) {
      finishOrderRetry(retry);
      if (typeof removeVoucherForScope === "function") removeVoucherForScope("locket", true);
      const orderObj = data.order && typeof data.order === "object" ? data.order : data;
      if (typeof isVoucherPaidResponse === "function" && isVoucherPaidResponse(orderObj, data)) {
        handleVoucherPaidOrderSuccess(orderObj, data, false);
        return;
      }
      showToast(data.reused ? "Đơn đang chờ thanh toán — mở lại mã VietQR cũ." : "Khởi tạo đơn hàng Locket Gold thành công!", data.reused ? "info" : "success");
      saveRecentOrder(data.order);
      openPaymentModal({
        ...data.order,
        voucher_code: data.order?.voucher_code || data.voucher_code || "",
        voucher_discount: data.order?.voucher_discount ?? data.voucher_discount ?? 0,
        voucher_initial_amount: data.order?.voucher_initial_amount ?? data.voucher_initial_amount ?? 0,
        voucher_remaining_after: data.order?.voucher_remaining_after ?? data.voucher_remaining_after ?? null,
        gift_url: data.gift_url || data.order?.gift_url || "",
        gift_token: data.gift_token || data.order?.gift_token || "",
        expires_at: data.expires_at ?? data.order?.expires_at_ms ?? data.order?.expires_at,
        server_time: data.server_time ?? data.order?.server_time,
        reused: Boolean(data.reused)
      });
    } else {
      if (!handleBackendZaloError(data, zaloInput)) {
        showToast(data.error || data.msg || "Không thể tạo đơn hàng.", "error");
      }
    }
  } catch (err) {
    showToast("Lỗi kết nối máy chủ: " + err.message, "error");
  } finally {
    btn.disabled = false;
    btn.innerHTML = btn.dataset.origVoucherBtnHtml || btn.dataset.originalText || `<i class="fa-solid fa-crown"></i> <span>Kích Hoạt Locket Gold Ngay</span>`;
    isLocketSubmitting = false;
    isSubmittingOrder = false;
    if (typeof renderVoucherSummaryRow === "function" && typeof getScopeSubtotal === "function") {
      renderVoucherSummaryRow("locket", getScopeSubtotal("locket"));
    }
  }
}

// ==========================================
// 3. MẠNG XÃ HỘI (DỊCH VỤ MXH)
// ==========================================
function applyMxhMaintenanceStatus(status) {
  if (!status || typeof status !== "object") return;
  if (status.is_maintenance) {
    gHotlikeMaintenanceState = {
      is_maintenance: true,
      reason:
        status.reason ||
        "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau."
    };
  }
}

function isMxhServiceMaintenance(service) {
  if (!service || typeof service !== "object") return false;
  if (service.is_maintenance === true) return true;
  const serviceCode = String(
    service.service_code || service.code || service.provider_code || service.service_id || ""
  ).toUpperCase();
  return serviceCode === "FOLLOWHOT" && Boolean(gHotlikeMaintenanceState.is_maintenance);
}

function roundMxhUnitPrice(rawPrice) {
  const n = Number(rawPrice);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return Math.round((n + Number.EPSILON) * 100) / 100;
}

function formatMxhUnitPriceText(rawPrice) {
  const rounded = roundMxhUnitPrice(rawPrice);
  if (rounded <= 0) return formatDthPrice(0);
  let activeCur = "VND";
  try {
    if (window.DTHCurrency && typeof window.DTHCurrency.getCurrency === "function") {
      activeCur = window.DTHCurrency.getCurrency();
    } else {
      const saved = localStorage.getItem("dth_currency_v1") || localStorage.getItem("dth_currency");
      if (saved === "USD") activeCur = "USD";
    }
  } catch (_) {}
  if (activeCur !== "USD") {
    if (Number.isInteger(rounded)) {
      return `${rounded.toLocaleString("vi-VN")}đ`;
    }
    return `${rounded.toFixed(2).replace(/\.?0+$/, "")}đ`;
  }
  const rawRate = Number(
    window.DTHCurrency && typeof window.DTHCurrency.getRate === "function"
      ? window.DTHCurrency.getRate("USD")
      : 25500
  );
  const effectiveRate = Number.isFinite(rawRate) && rawRate > 0 ? rawRate : 25500;
  const usdVal = effectiveRate > 1 ? (rounded / effectiveRate) : (rounded * effectiveRate);
  if (!Number.isFinite(usdVal) || usdVal <= 0) {
    return "$0.00";
  }
  if (usdVal < 0.0001) {
    return "<$0.0001";
  }
  if (usdVal < 0.01) {
    return `$${usdVal.toFixed(4)}`;
  }
  const parts = usdVal.toFixed(2).split(".");
  parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `$${parts[0]}.${parts[1]}`;
}

function getMxhSpeedBadgeText(service, meta) {
  if (service && service.speed_24h_label) {
    return String(service.speed_24h_label).trim();
  }
  const perHour = Number(service?.speed_24h_per_hour || service?.speed_per_hour || 0);
  if (Number.isFinite(perHour) && perHour > 0) {
    return `~${Math.round(perHour).toLocaleString("vi-VN")} lượt/giờ (24h)`;
  }
  return `Tốc độ: ${meta?.speedLabel || "Ổn định"}`;
}

function detectMxhLinkTypeFromUrl(rawUrl, linkKindHint = "") {
  const hint = String(linkKindHint || "").trim().toLowerCase();
  if (hint.includes("live")) return "livestream";
  if (hint.includes("story") || hint.includes("stories")) return "story";
  if (/(?:profile|account|user|channel|page|group|follow)/.test(hint)) return "profile";
  if (/(?:video|reel|short|post|photo|clip|status)/.test(hint)) return "video";

  const url = String(rawUrl || "").trim().toLowerCase();
  if (!url) return "all";
  if (/(?:\/live(?:$|\/|\?)|watch\/live|livestream)/.test(url)) return "livestream";
  if (/(?:\/stories\/|\/story(?:\/|$))/.test(url)) return "story";
  // Threads posts: /@user/post/CODE, /t/CODE, /post/CODE (checked BEFORE profile)
  if (/^https?:\/\/(?:www\.|m\.)?threads\.(?:com|net)\/(?:@[^/?#]+\/post\/|t\/|post\/)[^/?#]+/.test(url)) return "video";
  if (/(?:\/video\/|\/reel\/|\/reels\/|\/shorts\/|\/watch(?:\/|\?|$)|youtu\.be\/|\/p\/|\/posts\/|\/photos\/|\/photo\/|story_fbid=)/.test(url)) {
    return "video";
  }
  if (/^https?:\/\/(?:www\.|m\.)?(?:tiktok\.com\/@[^/?#]+\/?(?:$|\?)|instagram\.com\/[^/?#]+\/?(?:$|\?)|youtube\.com\/(?:@|channel\/|c\/|user\/)[^/?#]+|facebook\.com\/(?:profile\.php\?id=\d+|[^/?#]+\/?(?:$|\?))|threads\.(?:com|net)\/@?[^/?#]+\/?(?:$|\?))/.test(url)) {
    return "profile";
  }
  return "all";
}

function doesMxhServiceMatchLinkType(service, linkType) {
  const targetType = String(linkType || "all").toLowerCase();
  if (!targetType || targetType === "all") return true;
  if (!service || typeof service !== "object") return false;
  const act = String(service.action || "").toLowerCase();
  const norm = stripVietnameseDiacriticsMxh(
    `${service.name || ""} ${service.category || ""} ${service.description || service.desc || ""}`
  );
  if (targetType === "livestream") {
    return /(?:livestream|live\s*stream|mat\s*live|xem\s*live|mat\s*xem|phat\s*truc\s*tiep|view\s*live)/.test(norm);
  }
  if (targetType === "story") {
    return /(?:story|stories|xem\s*tin|tin\s*24h)/.test(norm);
  }
  if (targetType === "profile") {
    if (act === "follow" || act === "sub") return true;
    return /(?:follow|sub|theo\s*doi|trang\s*ca\s*nhan|profile|kenh|channel|fanpage|member|thanh\s*vien)/.test(norm);
  }
  if (targetType === "video") {
    if (/(?:livestream|mat\s*live|phat\s*truc\s*tiep)/.test(norm)) return false;
    if (act === "like" || act === "view" || act === "share" || act === "comment" || act === "save") return true;
    return /(?:video|reel|short|clip|tim|like|view|luot\s*xem|binh\s*luan|comment|bai\s*viet|post|anh|photo|chia\s*se|share)/.test(norm);
  }
  return true;
}

function updateMxhSecondaryFilterBadge() {
  const badge = document.getElementById("mxhSecondaryFilterBadge");
  if (!badge) return;
  let activeCount = 0;
  if (gMxhOrigin && gMxhOrigin !== "all") activeCount += 1;
  if (gMxhLinkType && gMxhLinkType !== "all") activeCount += 1;
  if (gMxhNeedPreset) activeCount += 1;
  if (activeCount > 0) {
    badge.textContent = `Đang lọc: ${activeCount}`;
    badge.hidden = false;
  } else {
    badge.textContent = "";
    badge.hidden = true;
  }
}

function setMxhSummaryLoading(isLoading) {
  const calloutPanel = document.getElementById("mxhCalloutPanel");
  const heroBox = getMxhTotalHeroBox();
  const loading = Boolean(isLoading);
  if (calloutPanel) {
    calloutPanel.classList.toggle("is-loading-summary", loading);
    if (loading) calloutPanel.setAttribute("aria-busy", "true");
    else calloutPanel.removeAttribute("aria-busy");
  }
  if (heroBox) {
    heroBox.classList.toggle("is-loading-summary", loading);
  }
}

function syncMxhLinkTypePillsUi() {
  const wrap = document.getElementById("mxhLinkTypeFilter");
  if (!wrap) return;
  wrap.querySelectorAll("[data-link-type]").forEach((btn) => {
    const isAct = String(btn.dataset.linkType || "").toLowerCase() === String(gMxhLinkType || "all").toLowerCase();
    btn.classList.toggle("active", isAct);
    btn.classList.toggle("is-active", isAct);
    btn.setAttribute("aria-pressed", isAct ? "true" : "false");
  });
  updateMxhSecondaryFilterBadge();
}

function applyAutoMxhLinkTypeFilter(detectedType) {
  const nextType = String(detectedType || "all").toLowerCase();
  if (!nextType || nextType === "all" || nextType === gMxhLinkType) return false;
  const currentPlat = normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform || "").toLowerCase();
  const platServices = (Array.isArray(gMxhServices) ? gMxhServices : []).filter(
    (s) => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === currentPlat
  );
  if (!platServices.some((s) => doesMxhServiceMatchLinkType(s, nextType))) {
    return false;
  }
  gMxhLinkType = nextType;
  syncMxhLinkTypePillsUi();
  populateMxhCatalogSelect("", { preserveUserState: true });
  return true;
}

function applyMxhNeedPreset(presetKey) {
  const key = String(presetKey || "").trim().toLowerCase();
  if (!key) return;
  gMxhNeedPreset = key;
  document.querySelectorAll("#mxhNeedPresets .dth-mxh-preset-card[data-need-preset]").forEach((card) => {
    const isAct = String(card.dataset.needPreset || "").toLowerCase() === key;
    card.classList.toggle("active", isAct);
    card.classList.toggle("is-active", isAct);
    card.setAttribute("aria-pressed", isAct ? "true" : "false");
  });
  updateMxhSecondaryFilterBadge();

  if (key === "real_vn" && gMxhOrigin !== "viet") {
    const currentPlat = normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform || "").toLowerCase();
    const hasViet = gMxhServices.some(
      (s) =>
        (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === currentPlat &&
        String(s.origin || "").toLowerCase() === "viet"
    );
    if (hasViet) {
      gMxhOrigin = "viet";
      document.querySelectorAll("#mxhOriginFilter .origin-pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.origin === "viet");
      });
      populateMxhCatalogSelect("", { preserveUserState: true });
    }
  } else if (key !== "real_vn" && gMxhOrigin !== "all") {
    gMxhOrigin = "all";
    document.querySelectorAll("#mxhOriginFilter .origin-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.origin === "all");
    });
    populateMxhCatalogSelect("", { preserveUserState: true });
  }

  const pool = (Array.isArray(gMxhLastFilteredServices) && gMxhLastFilteredServices.length > 0
    ? gMxhLastFilteredServices
    : gMxhServices.filter((s) => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === (normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform || "").toLowerCase()))
  ).filter((s) => !isMxhServiceMaintenance(s));
  if (pool.length === 0) return;

  const entries = pool.map((s) => ({ service: s, meta: parseMxhServiceMeta(s) }));
  let picked = entries[0];
  if (key === "fast_cheap") {
    const fastOnes = entries.filter((e) => e.meta.isFast);
    const list = fastOnes.length > 0 ? fastOnes : entries;
    list.sort((a, b) => a.meta.unitPrice - b.meta.unitPrice);
    picked = list[0];
  } else if (key === "safe_nodrop") {
    entries.sort((a, b) => {
      const aSafe = (a.meta.hasWarranty ? 2 : 0) + (/không tụt|ổn định|rất thấp/i.test(a.meta.dropText) ? 2 : 0);
      const bSafe = (b.meta.hasWarranty ? 2 : 0) + (/không tụt|ổn định|rất thấp/i.test(b.meta.dropText) ? 2 : 0);
      if (bSafe !== aSafe) return bSafe - aSafe;
      return a.meta.unitPrice - b.meta.unitPrice;
    });
    picked = entries[0];
  } else if (key === "real_vn") {
    const vnOnes = entries.filter((e) => e.meta.originKey === "viet");
    const list = vnOnes.length > 0 ? vnOnes : entries;
    list.sort((a, b) => {
      const aReal = /người dùng thật/i.test(a.meta.originDetail || "") ? 1 : 0;
      const bReal = /người dùng thật/i.test(b.meta.originDetail || "") ? 1 : 0;
      if (bReal !== aReal) return bReal - aReal;
      if (b.meta.hasWarranty !== a.meta.hasWarranty) return b.meta.hasWarranty ? 1 : -1;
      return a.meta.unitPrice - b.meta.unitPrice;
    });
    picked = list[0];
  }

  if (picked && picked.service) {
    selectMxhServiceFromPicker(picked.service.service_id);
    const rowEl = document.querySelector(`#mxhServerList .mxh-radio-row[data-service-id="${CSS.escape(String(picked.service.service_id))}"]`);
    if (rowEl && typeof rowEl.scrollIntoView === "function") {
      try { rowEl.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (_) {}
    }
    const labelMap = {
      fast_cheap: "Nhanh & Rẻ",
      safe_nodrop: "Ít Tụt & Có Bảo Hành",
      real_vn: "User Việt Thật",
    };
    showToast(`Đã chọn gói tối ưu (${labelMap[key] || key}): ${picked.meta.cleanTitle}`, "success");
  }
}

function getMxhTargetStartCount(linkUrl, actionHint = "") {
  if (!gLinkDoctorLastState || typeof gLinkDoctorLastState !== "object") return null;
  const st = gLinkDoctorLastState;
  const preview = st.preview && typeof st.preview === "object" ? st.preview : {};
  const metrics = st.metrics && typeof st.metrics === "object" ? st.metrics : {};
  const act = String(actionHint || gMxhSelectedService?.action || "").toLowerCase();
  const pickFirstNum = (...vals) => {
    for (let i = 0; i < vals.length; i++) {
      const n = Number(vals[i]);
      if (Number.isFinite(n) && n >= 0) return Math.round(n);
    }
    return null;
  };
  if (act === "follow" || act === "sub") {
    return pickFirstNum(st.start_count, preview.follower_count, preview.subscribers, metrics.followers, preview.count, st.follower_count);
  }
  if (act === "like") {
    return pickFirstNum(st.start_count, preview.like_count, metrics.likes, preview.likes, st.like_count);
  }
  if (act === "view") {
    return pickFirstNum(st.start_count, preview.view_count, metrics.views, preview.views, st.view_count);
  }
  return pickFirstNum(st.start_count, st.initial_count, preview.follower_count, preview.like_count, preview.view_count, metrics.followers, metrics.views, metrics.likes);
}

function formatMxh1kPriceText(rawPrice) {
  const per1k = Math.round(roundMxhUnitPrice(rawPrice) * 1000);
  return `${per1k.toLocaleString("vi-VN")}đ / 1.000 lượt`;
}

function getMxhEffectiveUnitPrice(service) {
  if (!service || typeof service !== "object") return 0.05;
  const raw =
    service.has_sale && service.sale_price !== undefined && service.sale_price !== null
      ? service.sale_price
      : service.sale_price !== undefined && service.sale_price !== null
        ? service.sale_price
        : (service.price_per_unit ?? service.unit_price ?? 0.05);
  return roundMxhUnitPrice(raw) || 0.05;
}

function stripMxhRawPricePrefix(rawName) {
  return String(rawName || "")
    .replace(/^\s*(?:\[\s*[\d.,]+\s*đ\s*\/\s*lượt\s*\]\s*)+/gi, "")
    .replace(/^\s*\[Bảo trì\]\s*/i, "")
    .replace(/^\s*(?:🔥\s*)?RẺ NHẤT:\s*/i, "")
    .trim();
}

function formatMxhCompactQty(n) {
  const num = Number(n) || 0;
  if (num >= 1000000) {
    const m = num / 1000000;
    return `${Number.isInteger(m) ? m : m.toFixed(1).replace(/\.0$/, "")}M`;
  }
  if (num >= 10000 && num % 1000 === 0) {
    return `${num / 1000}K`;
  }
  return num.toLocaleString("vi-VN");
}

function normalizeMxhPlainText(raw) {
  return String(raw || "")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function stripVietnameseDiacriticsMxh(raw) {
  return String(raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[đĐ]/g, "d")
    .toLowerCase();
}

function parseMxhWarrantyInfo(svc) {
  const isObj = svc && typeof svc === "object";
  const rawName = isObj ? normalizeMxhPlainText(svc.name || "") : normalizeMxhPlainText(svc);
  const rawDesc = isObj ? normalizeMxhPlainText(svc.desc || svc.description || "") : "";
  const rawWarrantyLabel = isObj ? normalizeMxhPlainText(svc.warranty_label || svc.warranty_text || "") : "";
  const combinedRaw = `${rawName} ${rawDesc} ${rawWarrantyLabel}`.trim();
  const lowRaw = combinedRaw.toLowerCase();
  const normText = stripVietnameseDiacriticsMxh(combinedRaw);
  const normLabelOnly = stripVietnameseDiacriticsMxh(rawWarrantyLabel);

  const negativeResult = {
    has_warranty: false,
    label: "Không bảo hành",
    badge: "Không bảo hành",
    detail: "Không bảo hành — kiểm tra kỹ link công khai trước khi đặt",
  };

  // 1. Honor explicit backend false flag first
  if (isObj && svc.has_warranty === false) {
    return negativeResult;
  }

  // 2. Check NEGATIVE phrases FIRST (accented & unaccented, exact boundaries for "0 ngày" & "ko bh" / "k bh")
  const hasExplicitNegativeLabel = /^(?:khong|no|none|0|0\s*ngay|khong\s*bh|ko\s*bh|k\s*bh|khong\s*bao\s*hanh)$/.test(normLabelOnly);
  const negativePattern =
    /(?:khong\s*bao\s*hanh|ko\s*bao\s*hanh|(?:^|[^a-z0-9])(?:khong|ko|k)\s*bh(?![a-z0-9])|no[\s-]*refill|non[\s-]*refill|chua\s*ho\s*tro\s*bao\s*hanh|khong\s*ho\s*tro\s*bao\s*hanh|(?:bao\s*hanh|(?:^|[^a-z0-9])bh)\s*[:\-]?\s*(?:khong|ko|no|0(?:\s*ngay)?(?![0-9]))|(?:^|[^\d])0\s*(?:ngay|days?)(?![a-z0-9]))/i;
  const negativeAccentedPattern =
    /(?:không\s*bảo\s*hành|ko\s*bảo\s*hành|không\s*bh|chưa\s*hỗ\s*trợ\s*bảo\s*hành|bảo\s*hành\s*[:\-]?\s*không|(?:^|[^\d])0\s*ngày(?![a-zà-ỹ0-9]))/i;

  if (hasExplicitNegativeLabel || negativePattern.test(normText) || negativeAccentedPattern.test(lowRaw)) {
    return negativeResult;
  }

  // 3. Only if NOT negative, check POSITIVE warranty phrases & extract duration
  const durationMatch =
    lowRaw.match(/(?:bảo\s*hành|bao\s*hanh|(?:^|[^a-zà-ỹ0-9])bh|refill)\s*[:\-]?\s*(\d+)\s*(ngày|ngay|tháng|thang|năm|nam|days?|d(?![a-zà-ỹ]))/i) ||
    normText.match(/(?:bao\s*hanh|(?:^|[^a-z0-9])bh|refill)\s*[:\-]?\s*(\d+)\s*(ngay|thang|nam|days?|d(?![a-z]))/i);

  if (durationMatch && durationMatch[1]) {
    const num = parseInt(durationMatch[1], 10);
    if (num <= 0) {
      return negativeResult;
    }
    const rawUnit = stripVietnameseDiacriticsMxh(durationMatch[2] || "ngay");
    let unit = "ngày";
    if (rawUnit.startsWith("thang")) unit = "tháng";
    else if (rawUnit.startsWith("nam")) unit = "năm";
    const lbl = `Bảo hành ${num} ${unit}`;
    return {
      has_warranty: true,
      label: lbl,
      badge: lbl,
      detail: `${lbl} — Hỗ trợ bù tự động nếu tụt`,
    };
  }

  // Standalone duration in warranty_label (e.g. backend sent "30 ngày")
  if (rawWarrantyLabel) {
    const lblDur = normLabelOnly.match(/^(\d+)\s*(ngay|thang|nam|days?|d\b)/);
    if (lblDur && lblDur[1]) {
      const num = parseInt(lblDur[1], 10);
      if (num <= 0) return negativeResult;
      const u = lblDur[2].startsWith("thang") ? "tháng" : lblDur[2].startsWith("nam") ? "năm" : "ngày";
      const lbl = `Bảo hành ${num} ${u}`;
      return {
        has_warranty: true,
        label: lbl,
        badge: lbl,
        detail: `${lbl} — Hỗ trợ bù tự động nếu tụt`,
      };
    }
  }

  if (/(?:tron\s*doi|vinh\s*vien|lifetime)/i.test(normText)) {
    return {
      has_warranty: true,
      label: "Bảo hành trọn đời",
      badge: "Bảo hành trọn đời",
      detail: "Bảo hành trọn đời — Ưu tiên kiểm tra & bù khi tụt",
    };
  }

  const positivePattern = /(?:co\s*bao\s*hanh|bao\s*hanh|refill|(?:^|[^a-z0-9])bh(?:\s*[:\-]?\s*(?:co|\d+)|(?=$|[\s.,;)\]])))/i;
  if (positivePattern.test(normText) || (isObj && svc.has_warranty === true)) {
    return {
      has_warranty: true,
      label: "Có bảo hành",
      badge: "Có bảo hành",
      detail: "Có bảo hành — Hỗ trợ kiểm tra và bù khi tụt",
    };
  }

  return negativeResult;
}
window.parseMxhWarrantyInfo = parseMxhWarrantyInfo;

function cleanMxhRadioName(rawName, serviceId) {
  let cleaned = stripMxhRawPricePrefix(rawName || "");
  // Strip duplicate leading server code prefixes like "S1 - ", "SV12:", "Server 3 | ", "[SV2]"
  cleaned = cleaned
    .replace(/^\s*(?:\[\s*)?(?:sv|server|s)\s*\d+\s*(?:\]\s*)?(?:[:\-–—|~•]+\s*)?/i, "")
    .replace(/^\s*#\d+\s*(?:[:\-–—|~•]+\s*)?/i, "");

  // Split on stray "~" or "|" and deduplicate consecutive/repeated tokens cleanly
  const rawParts = cleaned
    .split(/\s*(?:~+|\|+)\s*/)
    .map((p) => p.replace(/~+/g, "").replace(/^[\-–—:•,\s]+|[\-–—:•,\s]+$/g, "").replace(/\s+/g, " ").trim())
    .filter(Boolean);

  const uniqueParts = [];
  const seen = new Set();
  for (let i = 0; i < rawParts.length; i += 1) {
    const seg = rawParts[i];
    const key = stripVietnameseDiacriticsMxh(seg);
    if (!key || seen.has(key)) continue;
    // Skip redundant min/max/price noise in 1-line title
    if (/^(?:min|max|toi thieu|toi da)\s*[:=]?\s*\d/i.test(key)) continue;
    seen.add(key);
    uniqueParts.push(seg);
    if (uniqueParts.length >= 2) break;
  }

  let title = uniqueParts.join(" — ") || cleaned.replace(/~+/g, " ").replace(/\s+/g, " ").trim();
  if (!title) {
    title = `Gói dịch vụ #${serviceId || ""}`;
  }
  // Remove any leftover stray "~" unconditionally & normalize VIP casing + rough upstream phrasing
  title = title
    .replace(/~+/g, "")
    .replace(/\bvip\b/gi, "VIP")
    .replace(/\bVIP\s+Nhất\b/g, "VIP nhất")
    .replace(/lên từ từ chứ không lên ngay/gi, "Tăng đều tự nhiên")
    .replace(/\s{2,}/g, " ")
    .trim();
  if (title.length > 74) {
    title = `${title.slice(0, 71).trim()}…`;
  }
  return title;
}

function parseMxhStartText(service, fullText, isFast) {
  const plainDesc = normalizeMxhPlainText(service?.description || service?.desc || "");
  const startLineMatch = plainDesc.match(/(?:bắt\s*đầu|bat\s*dau|start(?:\s*time)?|khởi\s*chạy)\s*[:\-]\s*([^\n.;•|]{2,42})/i);
  if (startLineMatch && startLineMatch[1]) {
    const val = startLineMatch[1].replace(/~+/g, "").trim();
    if (val && val.length >= 2) return val;
  }
  const rangeMatch = `${service?.name || ""} ${plainDesc}`.match(/(\d+\s*[-–]\s*\d+\s*(?:giây|phút|giờ|p\b|h\b))/i);
  if (rangeMatch && rangeMatch[1]) {
    return rangeMatch[1].replace(/\s+/g, " ").trim();
  }
  if (/(?:tức thì|lên ngay|siêu tốc|instant|cực nhanh)/i.test(fullText)) {
    return "Tức thì (0 – 15 phút)";
  }
  if (isFast) {
    return "0 – 15 phút (Lên nhanh)";
  }
  if (/(?:chậm|từ từ|slow)/i.test(fullText)) {
    return "30 phút – 2 giờ (Tăng đều tự nhiên)";
  }
  return "0 – 30 phút (Tự động 24/7)";
}

function parseMxhDropText(service, fullText, warranty) {
  const plainDesc = normalizeMxhPlainText(service?.description || service?.desc || "");
  const dropLineMatch = plainDesc.match(/(?:tỉ\s*lệ\s*tụt|tỷ\s*lệ\s*tụt|ti\s*le\s*tut|độ\s*tụt|drop(?:\s*rate)?)\s*[:\-]\s*([^\n.;•|]{2,48})/i);
  if (dropLineMatch && dropLineMatch[1]) {
    const val = dropLineMatch[1].replace(/~+/g, "").trim();
    if (val && val.length >= 2) return val;
  }
  const pctMatch = `${service?.name || ""} ${plainDesc}`.match(/(?:tụt|drop)\s*(?:khoảng|tầm|~)?\s*(\d+\s*%?(?:\s*[-–]\s*\d+\s*%)?)/i);
  if (pctMatch && pctMatch[1]) {
    const rawPct = pctMatch[1].trim();
    const fmtPct = rawPct.includes("%") ? rawPct : `${rawPct}%`;
    return `Khoảng ${fmtPct} (theo mô tả gói)`;
  }
  if (/(?:không tụt|khong tut|non[\s-]?drop|chống tụt)/i.test(fullText)) {
    return "Rất thấp / Không tụt — Ổn định";
  }
  if (/(?:ít tụt|it tut|tụt thấp|tut thap|ổn định|on dinh)/i.test(fullText)) {
    return "Thấp (< 5%) — Ổn định";
  }
  if (/(?:tụt cao|tut cao|dễ tụt|de tut)/i.test(fullText)) {
    return "Trung bình – Cao (cân nhắc trước khi đặt)";
  }
  return warranty && warranty.has_warranty
    ? "Thấp (< 5%) — Ổn định"
    : "Trung bình (tùy đợt quét nền tảng)";
}

function parseMxhOriginDetail(service, originKey, fullText) {
  const plainDesc = normalizeMxhPlainText(service?.description || service?.desc || "");
  const originLineMatch = plainDesc.match(/(?:tài\s*nguyên|tai\s*nguyen|nguồn|nguon|origin)\s*[:\-]\s*([^\n.;•|]{2,42})/i);
  if (originLineMatch && originLineMatch[1]) {
    const val = originLineMatch[1].replace(/~+/g, "").trim();
    if (val && val.length >= 2) return val;
  }
  if (originKey === "viet") {
    if (/(?:người dùng thật|nick thật|user thật|real)/i.test(fullText)) {
      return "Việt Nam — Tài khoản người dùng thật";
    }
    return "Việt Nam";
  }
  return "Tây (Quốc tế)";
}

function pickMxhRadioBadge(service, meta, rowIndex) {
  if (meta.isMaintenance) {
    return { text: "Bảo trì", cls: "badge-nowarranty" };
  }
  const rawName = stripMxhRawPricePrefix(service?.name || "");
  const fullText = `${rawName} ${normalizeMxhPlainText(service?.description || service?.desc || "")}`.toLowerCase();
  const warranty = meta.warranty || parseMxhWarrantyInfo(service);

  if (service?.is_new === true || /(?:^|[\s\[(])(?:new|mới)(?:$|[\s\]),!])/i.test(rawName)) {
    return { text: "new", cls: "badge-new" };
  }
  if (warranty.has_warranty && /\d+|trọn đời/i.test(warranty.label)) {
    return { text: warranty.badge, cls: "badge-warranty" };
  }
  if (/(?:ưu tiên|khuyên dùng|nên dùng|đề xuất)/i.test(fullText)) {
    return { text: "Ưu tiên dùng", cls: "badge-priority" };
  }
  if (/(?:tốt nhất|best|\bvip\b|chất lượng cao)/i.test(fullText) || (rowIndex === 0 && warranty.has_warranty)) {
    return { text: "Tốt nhất hiện tại", cls: "badge-best" };
  }
  if (/(?:cực nhanh|siêu tốc|siêu nhanh|tức thì|instant)/i.test(fullText)) {
    return { text: "Cực nhanh", cls: "badge-fast" };
  }
  if (/(?:nhanh|\bfast\b)/i.test(fullText)) {
    return { text: "Nhanh", cls: "badge-fast-green" };
  }
  if (warranty.has_warranty) {
    return { text: warranty.badge, cls: "badge-warranty" };
  }
  return { text: "Không bảo hành", cls: "badge-nowarranty" };
}

function parseMxhServiceMeta(service) {
  const rawName = stripMxhRawPricePrefix(service?.name || "");
  const rawDesc = normalizeMxhPlainText(service?.description || service?.desc || "");
  const fullText = `${rawName} ${String(service?.category || "")} ${rawDesc}`.toLowerCase();

  const cleanTitle = cleanMxhRadioName(rawName, service?.service_id);

  // Origin semantic badge
  let originKey = String(service?.origin || "").toLowerCase();
  if (!originKey) {
    originKey = /(?:việt|\bviet\b|\bvn\b)/i.test(fullText) ? "viet" : "tay";
  }
  const originLabel = originKey === "viet" ? "Việt Nam" : "Tây (Quốc tế)";
  const originDetail = parseMxhOriginDetail(service, originKey, fullText);

  // Speed semantic badge
  let isFast = false;
  let speedLabel = "Ổn định";
  if (/(?:siêu tốc|siêu nhanh|cực nhanh|tức thì|lên ngay|nhanh|instant|\bfast\b|\bvip\b)/i.test(fullText)) {
    isFast = true;
    speedLabel = "Lên nhanh";
  } else if (/(?:chậm|từ từ|slow)/i.test(fullText)) {
    speedLabel = "Tăng đều";
  }

  // Strict Warranty Parser (NEGATIVE FIRST)
  const warranty = parseMxhWarrantyInfo(service);
  const hasWarranty = warranty.has_warranty;
  const warrantyLabel = warranty.label;

  const startText = parseMxhStartText(service, fullText, isFast);
  const dropText = parseMxhDropText(service, fullText, warranty);

  const minQ = Math.max(1, Number(service?.min || service?.min_qty || 100) || 100);
  const maxQ = Math.max(minQ, Number(service?.max || service?.max_qty || 100000) || 100000);
  const unitPrice = getMxhEffectiveUnitPrice(service);
  const price1k =
    service?.price_per_1k !== undefined && service?.price_per_1k !== null && !(service?.has_sale && service?.sale_price)
      ? Math.round(Number(service.price_per_1k) || 0)
      : Math.round(unitPrice * 1000);
  const unitLabel = `${formatMxhUnitPriceText(unitPrice)}/lượt`;
  const per1kLabel = `${formatDthPrice(price1k)} / 1.000 lượt`;

  return {
    serviceId: String(service?.service_id || ""),
    cleanTitle,
    radioName: cleanTitle,
    originKey,
    originLabel,
    originDetail,
    isFast,
    speedLabel,
    startText,
    dropText,
    warranty,
    hasWarranty,
    warrantyLabel,
    minQ,
    maxQ,
    limitsLabel: `${formatMxhCompactQty(minQ)} – ${formatMxhCompactQty(maxQ)}`,
    unitPrice,
    price1k,
    unitLabel,
    per1kLabel,
    isMaintenance: isMxhServiceMaintenance(service),
  };
}

function updateMxhCalloutCards(service) {
  const limitsTextEl = document.getElementById("mxhCalloutLimitsText");
  const originTextEl = document.getElementById("mxhCalloutOriginText");
  const startTextEl = document.getElementById("mxhCalloutStartText");
  const dropTextEl = document.getElementById("mxhCalloutDropText");
  const warrantyCardEl = document.getElementById("mxhCalloutWarranty");
  const warrantyTitleEl = document.getElementById("mxhCalloutWarrantyTitle");
  const warrantyTextEl = document.getElementById("mxhCalloutWarrantyText");
  const supportTextEl = document.getElementById("mxhCalloutSupportText");
  const noOverlapTextEl = document.getElementById("mxhCalloutNoOverlapText");

  if (!service) {
    const titleEl = document.getElementById("mxhServiceTitle");
    const minEl = document.getElementById("mxhMinQty");
    const maxEl = document.getElementById("mxhMaxQty");
    const unitEl = document.getElementById("mxhUnitPrice");
    const summaryTotalEl = document.getElementById("mxhSummaryTotal");
    const summaryBaseEl = document.getElementById("mxhSummaryBaseAmount");
    const summaryNameEl = document.getElementById("mxhSummaryName");
    const summaryQtyEl = document.getElementById("mxhSummaryQty");
    const speedTextEl = document.getElementById("mxhSummarySpeedText");
    if (titleEl) titleEl.textContent = gTabDataLoading && gTabDataLoading.mxh ? "Đang tải thông tin gói..." : "Chưa có gói khả dụng";
    if (minEl) minEl.textContent = "—";
    if (maxEl) maxEl.textContent = "—";
    if (unitEl) {
      unitEl.removeAttribute("data-vnd");
      unitEl.removeAttribute("data-vnd-unit");
      unitEl.textContent = "—";
    }
    if (summaryTotalEl) {
      summaryTotalEl.removeAttribute("data-vnd");
      summaryTotalEl.textContent = "—";
    }
    if (summaryBaseEl) {
      summaryBaseEl.removeAttribute("data-vnd");
      summaryBaseEl.textContent = "—";
    }
    if (summaryNameEl) summaryNameEl.textContent = "Chưa chọn gói";
    const sel=document.getElementById("mxhCheckoutSelection"),qtyEl=document.getElementById("mxhCheckoutQty"),amt=document.getElementById("mxhCheckoutAmount");
    if(sel){sel.textContent="Chọn gói";sel.removeAttribute("title");}if(qtyEl)qtyEl.textContent="—";if(amt){amt.removeAttribute("data-vnd");amt.textContent="—";}
    if (summaryQtyEl) summaryQtyEl.textContent = "—";
    if (speedTextEl) speedTextEl.textContent = "Tốc độ 24h: —";
    if (originTextEl) originTextEl.textContent = "Đang cập nhật theo gói đã chọn";
    if (startTextEl) startTextEl.textContent = "—";
    if (dropTextEl) dropTextEl.textContent = "—";
    if (warrantyCardEl) {
      warrantyCardEl.classList.remove("is-warranty-yes");
      warrantyCardEl.classList.add("is-warranty-no");
    }
    if (warrantyTitleEl) warrantyTitleEl.textContent = "⚠️ Bảo hành";
    if (warrantyTextEl) warrantyTextEl.textContent = "Chọn 1 gói để xem chính sách bảo hành chi tiết";
    return;
  }

  const meta = parseMxhServiceMeta(service);
  const minText = meta.minQ.toLocaleString("vi-VN");
  const maxText = meta.maxQ.toLocaleString("vi-VN");
  const unitText = formatMxhUnitPriceText(meta.unitPrice);

  // Card 1: Đánh giá & Giới hạn (preserve #mxhMinQty, #mxhMaxQty, #mxhUnitPrice)
  let minElem = document.getElementById("mxhMinQty");
  let maxElem = document.getElementById("mxhMaxQty");
  let unitElem = document.getElementById("mxhUnitPrice");
  if (limitsTextEl && (!minElem || !maxElem || !unitElem)) {
    limitsTextEl.innerHTML =
      `Tối thiểu <strong id="mxhMinQty">${escapeHtmlSafe(minText)}</strong> • ` +
      `Tối đa <strong id="mxhMaxQty">${escapeHtmlSafe(maxText)}</strong> • ` +
      `Đơn giá <strong id="mxhUnitPrice" data-currency-managed="1" data-vnd-unit="${escapeHtmlSafe(String(meta.unitPrice))}">${escapeHtmlSafe(unitText)}</strong>/lượt`;
    minElem = document.getElementById("mxhMinQty");
    maxElem = document.getElementById("mxhMaxQty");
    unitElem = document.getElementById("mxhUnitPrice");
  }
  if (minElem) minElem.textContent = minText;
  if (maxElem) maxElem.textContent = maxText;
  if (unitElem) {
    unitElem.removeAttribute("data-vnd");
    unitElem.setAttribute("data-currency-managed", "1");
    unitElem.dataset.vndUnit = String(meta.unitPrice);
    unitElem.textContent = unitText;
  }

  const speedPill = document.getElementById("mxhSummarySpeedPill");
  const speedTextEl = document.getElementById("mxhSummarySpeedText");
  if (speedTextEl) {
    speedTextEl.textContent = getMxhSpeedBadgeText(service, meta);
  }
  if (speedPill) {
    speedPill.hidden = false;
  }

  // Card 2: Tài nguyên
  if (originTextEl) {
    originTextEl.textContent = meta.originDetail || meta.originLabel;
  }

  // Card 3: Bắt đầu
  if (startTextEl) {
    startTextEl.textContent = meta.startText;
  }

  // Card 4: Tỉ lệ tụt
  if (dropTextEl) {
    dropTextEl.textContent = meta.dropText;
  }

  // Card 5: Bảo hành (strict .is-warranty-yes vs .is-warranty-no)
  const hasWar = Boolean(meta.warranty && meta.warranty.has_warranty);
  if (warrantyCardEl) {
    warrantyCardEl.classList.toggle("is-warranty-yes", hasWar);
    warrantyCardEl.classList.toggle("is-warranty-no", !hasWar);
  }
  if (warrantyTitleEl) {
    warrantyTitleEl.textContent = hasWar ? "🛡️ Bảo hành" : "⚠️ Bảo hành";
  }
  if (warrantyTextEl) {
    warrantyTextEl.textContent = hasWar
      ? (meta.warranty.detail || meta.warranty.label || "Có bảo hành")
      : "Không bảo hành — cân nhắc trước khi đặt";
  }

  // Card 6: Hỗ trợ
  if (supportTextEl) {
    supportTextEl.textContent = "Không hoàn tiền nếu link ở chế độ Riêng tư (Private), sai link hoặc xóa bài viết trong lúc chạy.";
  }

  // Card 7: Không đè đơn
  if (noOverlapTextEl) {
    noOverlapTextEl.textContent = "Không đặt nhiều đơn cùng lúc cho 1 link khi đơn cũ chưa xong để tránh thiếu số lượng.";
  }
}

function renderMxhSelectedSummary() {
  // Wave 3: 1-line Radio list always stays visible; guard legacy elements safely if absent.
  const summaryEl = document.getElementById("mxhSelectedSummary");
  const bodyEl = document.getElementById("mxhPickerBody");
  if (summaryEl) {
    const selected = gMxhSelectedService;
    const searching = Boolean(String(gMxhPickerSearch || "").trim());
    const outside=selected&&!gMxhFilteredServices.some(e=>e.meta.serviceId===String(selected.service_id));
    summaryEl.hidden=!selected||(!searching&&!outside);
    summaryEl.textContent=selected&&(searching||outside)?`Đang chọn #${selected.service_id}: ${parseMxhServiceMeta(selected).radioName}${outside?" · Ngoài nhóm lọc hiện tại":""}`:"";
  }
  if (bodyEl) {
    bodyEl.hidden = false;
  }
}

function createMxhRadioRowElement(entry, rowIndex, selectedId) {
  const { service, meta } = entry;
  const displayIndex = entry.displayIndex ?? rowIndex;
  const isSel = meta.serviceId === selectedId;
  const badge = entry.highlight || (meta.isMaintenance ? {text:"Bảo trì",cls:"badge-nowarranty"} : meta.hasWarranty ? {text:meta.warrantyLabel,cls:"badge-warranty"} : meta.isFast ? {text:"Lên nhanh",cls:"badge-fast"} : {text:"Không bảo hành",cls:"badge-nowarranty"});
  const shortenedName=meta.radioName.replace(/^(?:TikTok|Facebook|Instagram|YouTube|Telegram|Threads|Twitter|Shopee)\s*[-:–]?\s*/i,"").replace(/^(?:Video\s+Views?|Views?\s+Video|View|Like|Follow|Sub|Comment|Share|Tim|Lượt\s+xem)\s*[–—:\-]\s*/i,"").trim()||meta.radioName;
  const sourceText=`${service.name||""} ${normalizeMxhPlainText(service.description||service.desc||"")}`;
  const liveSpeed=String(service.speed_24h_label||"").trim() || (Number(service.speed_24h_per_hour||service.speed_per_hour)>0?getMxhSpeedBadgeText(service,meta):"");
  const describedSpeed=sourceText.match(/(?:tốc\s*độ|speed)\s*[:~\-]?\s*([^~\n.;•|]{2,55})/i)?.[1]?.split(/(?:tỷ\s*lệ|tỉ\s*lệ|bảo\s*hành|📊|🔰|🛡)/i)[0]?.trim();
  const checkoutSpeed=liveSpeed||describedSpeed||(/(?:tức thì|instant|lên ngay)/i.test(sourceText)?"Tức thì":/(?:từ từ|chậm|slow)/i.test(sourceText)?"Tăng đều":"Chưa rõ tốc độ");
  const explicitStart=sourceText.match(/(?:bắt\s*đầu|start(?:\s*time)?|khởi\s*chạy)\s*[:\-]\s*([^\n.;•|]{2,42})/i)?.[1] || sourceText.match(/(\d+\s*[-–]\s*\d+\s*(?:giây|phút|giờ))/i)?.[1] || "";
  const row = document.createElement("div");
  row.className = `mxh-radio-row${isSel ? " is-selected" : ""}${meta.isMaintenance ? " is-maintenance" : ""}`;
  row.setAttribute("role", "radio");
  row.tabIndex = 0;
  row.setAttribute("aria-checked", isSel ? "true" : "false");
  row.dataset.serviceId = String(meta.serviceId);
  row.dataset.action = String(service?.action || "");
  row.dataset.category = String(service?.category || "");
  row.innerHTML = `
    <span class="mxh-radio-dot" aria-hidden="true"></span>
    <span class="mxh-radio-main">
      <span class="mxh-radio-code">${!meta.isMaintenance&&service.active===true?'<i class="mxh-service-live-dot" aria-label="Hoạt động"></i>':""}S${displayIndex+1}</span>
      <span class="mxh-radio-name">${escapeHtmlSafe(shortenedName)}</span>
      <span class="mxh-radio-badge ${escapeHtmlSafe(badge.cls)}">${escapeHtmlSafe(badge.text)}</span>
    </span>
    <span class="mxh-radio-pricing"><strong class="mxh-radio-price" data-currency-managed="1" data-vnd-unit="${meta.unitPrice}">${escapeHtmlSafe(`${formatDthPrice(Math.round(meta.unitPrice*1000))} / 1k`)}</strong><small class="mxh-radio-unit">${escapeHtmlSafe(meta.unitLabel)}</small></span>
    <span class="mxh-radio-specs"><span>⚡ ${escapeHtmlSafe(checkoutSpeed)}</span><span class="${meta.hasWarranty?"mxh-warranty-yes":"mxh-warranty-no"}">🛡 ${escapeHtmlSafe(meta.warrantyLabel)}</span><span>${escapeHtmlSafe(meta.originLabel)} · Min ${meta.minQ.toLocaleString("vi-VN")}</span></span>
    <span class="mxh-radio-expanded">${explicitStart ? `<span>⚡ ${escapeHtmlSafe(explicitStart)}</span>` : ""}<span>Max ${meta.maxQ.toLocaleString("vi-VN")}</span>${["like","follow","sub","view","share","comment"].includes(String(service.action||"").toLowerCase()) ? "<span>Giữ liên kết công khai</span>" : ""}</span>
  `;
  return row;
}

function appendNextMxhChunk(listEl, chunkSize = MXH_RENDER_CHUNK_SIZE) {
  if (!listEl) return 0;
  const oldBtn = listEl.querySelector(".mxh-load-more-btn");
  if (oldBtn) oldBtn.remove();

  const total = gMxhFilteredServices.length;
  if (gMxhRenderedCount >= total) return 0;

  const selectedId = gMxhSelectedService ? String(gMxhSelectedService.service_id) : "";
  const step = Math.max(1, Number(chunkSize) || MXH_RENDER_CHUNK_SIZE);
  const end = Math.min(total, gMxhRenderedCount + step);
  const frag = document.createDocumentFragment();
  for (let i = gMxhRenderedCount; i < end; i++) {
    frag.appendChild(createMxhRadioRowElement(gMxhFilteredServices[i], i, selectedId));
  }
  const appended = end - gMxhRenderedCount;
  gMxhRenderedCount = end;

  const remaining = total - gMxhRenderedCount;
  if (remaining > 0 || (gMxhQuickGroup==="recommend" && gMxhQuickTotal>total)) {
    const moreBtn = document.createElement("button");
    moreBtn.type = "button";
    moreBtn.className = "mxh-load-more-btn";
    moreBtn.dataset.action = "mxh-load-more";
    moreBtn.innerHTML = gMxhQuickGroup==="recommend"?`<span>Xem tất cả ${gMxhQuickTotal} máy chủ ▾</span>`:`<span>Xem thêm máy chủ ▾</span> <span class="mxh-load-more-count">(${remaining})</span>`;
    frag.appendChild(moreBtn);
  }

  listEl.appendChild(frag);
  return appended;
}

function clearMxhPickerSearch() {
  gMxhPickerSearch = "";
  const searchInput = document.getElementById("mxhPickerSearchInput");
  if (searchInput) searchInput.value = "";
}

function mxhWarrantyDays(e){
  if(!e.meta.hasWarranty)return 0;if(/trọn đời/i.test(e.meta.warrantyLabel))return Infinity;
  const m=e.meta.warrantyLabel.match(/(\d+)\s*(ngày|tháng|năm)/i);return m?Number(m[1])*({ngày:1,tháng:30,năm:365}[m[2].toLowerCase()]||1):0;
}
function mxhRecommendedEntries(entries,selectedId){
  const active=entries.filter(e=>!e.meta.isMaintenance),picks=[];
  const add=(e,text,cls)=>{if(e&&!picks.some(x=>x.meta.serviceId===e.meta.serviceId))picks.push({...e,highlight:text?{text,cls}:undefined});};
  add(active.find(e=>/(?:ưu tiên|khuyên dùng|nên dùng|đề xuất|tốt nhất)/i.test(e.service.name||"")),"Khuyên dùng","badge-priority");
  add(active[0],"Tiết kiệm nhất","badge-best");
  add(active.filter(e=>mxhWarrantyDays(e)>0).sort((a,b)=>mxhWarrantyDays(b)-mxhWarrantyDays(a))[0],"Bảo hành dài nhất","badge-warranty");
  add(entries.find(e=>e.meta.serviceId===selectedId),"Đang chọn","badge-priority");for(const e of entries){if(picks.length>=4)break;add(e);}return picks;
}
function syncMxhQuickGroups(entries,selectedId){
  const active=entries.filter(e=>!e.meta.isMaintenance),threshold=active.length?active[Math.floor((active.length-1)/2)].meta.unitPrice:0;
  const groups={recommend:mxhRecommendedEntries(entries,selectedId),cheap:active.filter(e=>e.meta.unitPrice<=threshold),warranty:entries.filter(e=>e.meta.hasWarranty),viet:entries.filter(e=>e.meta.originKey==="viet"),all:entries};
  gMxhQuickTotal=entries.length;const count=document.getElementById("mxhFilteredCount");if(count)count.textContent=`${groups[gMxhQuickGroup].length} / ${entries.length} gói phù hợp`;
  document.querySelectorAll("#mxhNeedPresets [data-mxh-group]").forEach(b=>{const key=b.dataset.mxhGroup,active=key===gMxhQuickGroup;b.setAttribute("aria-pressed",String(active));b.classList.toggle("is-active",active);const c=b.querySelector("[data-group-count]");if(c)c.textContent=`(${groups[key].length})`;});
  const out=groups[gMxhQuickGroup].slice();
  if(gMxhSortMode==="price")out.sort((a,b)=>a.meta.unitPrice-b.meta.unitPrice);else if(gMxhSortMode==="warranty")out.sort((a,b)=>mxhWarrantyDays(b)-mxhWarrantyDays(a)||a.meta.unitPrice-b.meta.unitPrice);
  return out;
}
function renderMxhSmartPicker() {
  const listEl = document.getElementById("mxhServerList");
  if (!listEl) return;
  if (gMxhCatalogLoadError) {
    renderMxhCatalogError();
    return;
  }
  if (gTabDataLoading.mxh) {
    renderMxhCatalogLoading();
    return;
  }

  // Guard legacy deleted elements safely
  const legacyQuickEl = document.getElementById("mxhQuickPicksGrid");
  if (legacyQuickEl) {
    legacyQuickEl.innerHTML = "";
    legacyQuickEl.hidden = true;
  }
  const legacyFilterPills = document.getElementById("mxhPickerFilterPills");
  if (legacyFilterPills) {
    legacyFilterPills.hidden = true;
  }

  const baseList = Array.isArray(gMxhLastFilteredServices) ? gMxhLastFilteredServices : [];
  const selectedId = gMxhSelectedService ? String(gMxhSelectedService.service_id) : "";

  // Search remains available even for small filtered groups.
  const searchWrap = document.getElementById("mxhPickerSearchWrap");
  if (searchWrap) {
    const shouldShowSearch = baseList.length > 0;
    searchWrap.hidden = !shouldShowSearch;
    searchWrap.style.display = shouldShowSearch ? "" : "none";
  }

  const resultCount = document.getElementById("mxhPickerResultCount");
  const clearButton = document.getElementById("btnClearMxhPickerSearch");
  if (clearButton) clearButton.hidden = !gMxhPickerSearch;
  if (resultCount) resultCount.textContent = "";
  if (baseList.length === 0) {
    syncMxhQuickGroups([],selectedId);
    gMxhFilteredServices = [];
    gMxhRenderedCount = 0;
    listEl.innerHTML = `<div class="mxh-server-empty"><i class="fa-solid fa-box-open" aria-hidden="true"></i> Nền tảng này đang cập nhật thêm dịch vụ mới.</div>`;
    renderMxhSelectedSummary();
    return;
  }

  const q = String(gMxhPickerSearch || "").trim().toLowerCase();
  const qNorm = stripVietnameseDiacriticsMxh(q);
  let visible = baseList.map((s) => ({ service: s, meta: parseMxhServiceMeta(s) }))
    .sort((a, b) => a.meta.unitPrice - b.meta.unitPrice)
    .map((entry, displayIndex) => ({ ...entry, displayIndex }));

  if (q) {
    const words = qNorm.split(/\s+/).filter(Boolean);
    visible = visible.filter(({ service, meta, displayIndex }) => {
      const hay = `s${displayIndex + 1} ${meta.serviceId} ${meta.radioName} ${meta.originLabel} ${meta.speedLabel} ${meta.warrantyLabel} ${service.name || ""} ${service.category || ""} ${service.description || ""}`.toLowerCase();
      const hayNorm = stripVietnameseDiacriticsMxh(hay);
      return words.every(word => /^s\d+$/.test(word) ? word === `s${displayIndex + 1}` : hayNorm.includes(word));
    });
  }

  visible=syncMxhQuickGroups(visible,selectedId);
  if(resultCount)resultCount.textContent=`${visible.length} / ${baseList.length} gói phù hợp`;
  gMxhFilteredServices=visible;
  gMxhRenderedCount = 0;
  listEl.setAttribute("role", "radiogroup");
  listEl.innerHTML = "";

  if (visible.length === 0) {
    listEl.innerHTML = `<div class="mxh-server-empty"><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i> ${q?`Không tìm thấy gói phù hợp với từ khóa "${escapeHtmlSafe(gMxhPickerSearch)}".`:"Không có gói phù hợp trong nhóm này."}</div>`;
  } else {
    // Ensure selected item is included in initial render if beyond chunk 1
    const selIdx = visible.findIndex((x) => x.meta.serviceId === selectedId);
    appendNextMxhChunk(listEl, gMxhQuickGroup === "recommend" ? MXH_INITIAL_VISIBLE_COUNT : visible.length);
    while (selIdx >= gMxhRenderedCount && gMxhRenderedCount < visible.length) {
      appendNextMxhChunk(listEl, MXH_RENDER_CHUNK_SIZE);
    }
  }

  renderMxhSelectedSummary();
  stripInvalidDomIds(listEl);
}

function updateMxhRadioSelectionInPlace(selectedId) {
  const listEl = document.getElementById("mxhServerList");
  if (!listEl) return;
  const targetId = String(selectedId || "");
  listEl.querySelectorAll(".mxh-radio-row[data-service-id]").forEach((row) => {
    const isSel = row.dataset.serviceId === targetId;
    row.classList.toggle("is-selected", isSel);
    row.setAttribute("aria-checked", isSel ? "true" : "false");
  });
  renderMxhSelectedSummary();
}

function syncMxhLinkPlaceholder(platform) {
  const field = document.getElementById("mxhLinkInput");
  if (!field) return;
  const key = normalizeMxhPlatformKey(platform) || String(platform || "").toLowerCase();
  const labels = {
    tiktok:"Dán link video hoặc hồ sơ TikTok...", facebook:"Dán link bài viết hoặc trang Facebook...",
    instagram:"Dán link bài viết hoặc hồ sơ Instagram...", shopee:"Dán link sản phẩm hoặc shop Shopee...",
    youtube:"Dán link video hoặc kênh YouTube...", telegram:"Dán link kênh hoặc nhóm Telegram...",
    threads:"Dán link bài viết hoặc hồ sơ Threads...", twitter:"Dán link bài viết hoặc hồ sơ X..."
  };
  field.placeholder = labels[key] || "Dán link của nền tảng đã chọn...";
}

function selectMxhServiceFromPicker(serviceId) {
  gMxhManualLinkFilter=true;
  const s = gMxhServices.find((x) => String(x.service_id) === String(serviceId));
  if (!s) return;
  const select = document.getElementById("mxhCatalogSelect");
  if (select) {
    gMxhSuppressSelectChange = true;
    select.value = String(s.service_id);
    try {
      select.dispatchEvent(new Event("change", { bubbles: true }));
    } catch (_) {}
    gMxhSuppressSelectChange = false;
  }
  gMxhPickerCollapsed = false;
  selectMxhService(s, { preserveQty: false, resetToMin: true });
  updateMxhRadioSelectionInPlace(s.service_id);

  // Re-validate pasted link against newly chosen service (deduplicated via scheduleMxhLinkCheck)
  const linkInp = document.getElementById("mxhLinkInput");
  if (linkInp && linkInp.value.trim().length >= 5 && typeof scheduleMxhLinkCheck === "function") {
    scheduleMxhLinkCheck(linkInp.value.trim(), { forceRefresh: false });
  }
}

function syncMxhQtyPresets(service, currentQty) {
  const wrap = document.getElementById("mxhQtyPresets");
  if (!wrap) return;
  const minQ = Number(service?.min || service?.min_qty || 100) || 100;
  const maxQ = Number(service?.max || service?.max_qty || 1000000) || 1000000;
  const isFixed = Boolean(service && (service.is_fixed_qty || service.is_fixed || minQ === maxQ));
  const isCmt = Boolean(service && isCommentService(service));
  const cur = parseInt(currentQty, 10) || 0;

  let visibleCount = 0;
  wrap.querySelectorAll(".mxh-qty-chip[data-qty], .dth-qty-chip[data-qty]").forEach((chip) => {
    const val = parseInt(chip.dataset.qty, 10) || 0;
    const allowed = !isCmt && !isFixed && val >= minQ && val <= maxQ;
    chip.hidden = !allowed;
    if (allowed) visibleCount++;
    const isAct = allowed && val === cur;
    chip.classList.toggle("active", isAct);
    chip.classList.toggle("is-active", isAct);
    chip.setAttribute("aria-pressed", isAct ? "true" : "false");
  });
  wrap.hidden = isCmt || isFixed || visibleCount === 0;
}

function initMxhSmartPicker() {
  const serverListEl = document.getElementById("mxhServerList");
  const picker = document.getElementById("mxhSmartPicker") || serverListEl;
  if (!picker || gMxhPickerBound) return;
  gMxhPickerBound = true;

  const searchInput = document.getElementById("mxhPickerSearchInput");
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      gMxhPickerSearch = searchInput.value || "";
      renderMxhSmartPicker();
    });
  }

  document.getElementById("btnClearMxhPickerSearch")?.addEventListener("click", () => {
    clearMxhPickerSearch();
    renderMxhSmartPicker();
    searchInput?.focus();
  });

  picker.addEventListener("click", (e) => {
    const loadMoreBtn = e.target.closest(".mxh-load-more-btn, [data-action='mxh-load-more']");
    if (loadMoreBtn) {
      e.preventDefault();
      if(gMxhQuickGroup==="recommend"){gMxhQuickGroup="all";renderMxhSmartPicker();}else appendNextMxhChunk(document.getElementById("mxhServerList"));
      return;
    }

    const pickEl = e.target.closest(".mxh-radio-row[data-service-id], .mxh-server-card[data-service-id]");
    if (pickEl) {
      e.preventDefault();
      selectMxhServiceFromPicker(pickEl.dataset.serviceId);
    }
  });

  picker.addEventListener("keydown", (e) => {
    const row = e.target.closest(".mxh-radio-row[data-service-id], .mxh-server-card[data-service-id]");
    if (!row) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selectMxhServiceFromPicker(row.dataset.serviceId);
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const rows = Array.from(picker.querySelectorAll(".mxh-radio-row[data-service-id]"));
      const idx = rows.indexOf(row);
      if (idx === -1 || rows.length === 0) return;
      const nextRow = rows[(idx + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length];
      if (nextRow) {
        nextRow.focus();
        selectMxhServiceFromPicker(nextRow.dataset.serviceId);
      }
    }
  });

  const presetsWrap = document.getElementById("mxhQtyPresets");
  if (presetsWrap) {
    presetsWrap.addEventListener("click", (e) => {
      const chip = e.target.closest(".mxh-qty-chip[data-qty], .dth-qty-chip[data-qty]");
      if (!chip || chip.hidden) return;
      e.preventDefault();
      const qtyInput = document.getElementById("mxhQtyInput");
      if (qtyInput && !qtyInput.readOnly && !qtyInput.disabled) {
        qtyInput.value = chip.dataset.qty;
        updateMxhSummary();
      }
    });
  }

  document.getElementById("mxhNeedPresets")?.addEventListener("click",e=>{const b=e.target.closest("[data-mxh-group]");if(b){gMxhQuickGroup=b.dataset.mxhGroup;renderMxhSmartPicker();}});
  document.getElementById("mxhSortCycle")?.addEventListener("click",e=>{const modes=["recommend","price","warranty"];gMxhSortMode=modes[(modes.indexOf(gMxhSortMode)+1)%modes.length];e.currentTarget.textContent={recommend:"⇅ Đề xuất",price:"Giá thấp ↑",warranty:"Bảo hành lâu"}[gMxhSortMode];renderMxhSmartPicker();});
  for(const [id,delta] of [["mxhQtyMinus",-1],["mxhQtyPlus",1]])document.getElementById(id)?.addEventListener("click",()=>{const input=document.getElementById("mxhQtyInput");if(!input||input.readOnly||input.disabled)return;input.value=String(Math.max(Number(input.min),Math.min(Number(input.max),(Number(input.value)||Number(input.min))+delta)));input.dispatchEvent(new Event("input",{bubbles:true}));});
  const mxhSlider = document.getElementById("mxhQtySlider");
  if (mxhSlider && !mxhSlider.dataset.bound) {
    mxhSlider.dataset.bound = "1";
    const onMxhSliderInput = () => {
      const qtyInput = document.getElementById("mxhQtyInput");
      if (!qtyInput || qtyInput.readOnly || qtyInput.disabled) return;
      qtyInput.value = mxhSlider.value;
      updateMxhSummary();
    };
    mxhSlider.addEventListener("input", onMxhSliderInput);
    mxhSlider.addEventListener("change", onMxhSliderInput);
  }

  const linkTypeFilterWrap = document.getElementById("mxhLinkTypeFilter");
  if (linkTypeFilterWrap && !linkTypeFilterWrap.dataset.bound) {
    linkTypeFilterWrap.dataset.bound = "1";
    linkTypeFilterWrap.addEventListener("click", (e) => {
      const pill = e.target.closest("[data-link-type]");
      if (!pill) return;
      e.preventDefault();
      gMxhManualLinkFilter=true;
      gMxhLinkType = String(pill.dataset.linkType || "all").toLowerCase();
      syncMxhLinkTypePillsUi();
      clearMxhPickerSearch();
      populateMxhCatalogSelect("");
    });
  }

  const needPresetsWrap = document.getElementById("mxhNeedPresets");
  if (needPresetsWrap && !needPresetsWrap.dataset.bound) {
    needPresetsWrap.dataset.bound = "1";
    needPresetsWrap.addEventListener("click", (e) => {
      const card = e.target.closest(".dth-mxh-preset-card[data-need-preset]");
      if (!card) return;
      e.preventDefault();
      applyMxhNeedPreset(card.dataset.needPreset);
    });
  }
}

function readStoredCatalogCache(key, tsKey, verKey, ttlMs) {
  const storages = [];
  try { if (typeof localStorage !== "undefined" && localStorage) storages.push(localStorage); } catch (_) {}
  try { if (typeof sessionStorage !== "undefined" && sessionStorage) storages.push(sessionStorage); } catch (_) {}

  for (let i = 0; i < storages.length; i += 1) {
    const store = storages[i];
    try {
      const raw = store.getItem(key);
      if (!raw) continue;
      const ts = parseInt(store.getItem(tsKey) || "0", 10);
      if (!Number.isFinite(ts) || ts <= 0 || (Date.now() - ts) >= ttlMs) continue;
      const parsed = JSON.parse(raw);
      if (!parsed || !parsed.success) continue;
      const itemVer = String(parsed.catalog_version || store.getItem(verKey) || "").trim();
      const expectedVer = String(gKnownCatalogVersion || localStorage.getItem(CATALOG_VERSION_STORAGE_KEY) || "").trim();
      if (expectedVer && itemVer && itemVer !== expectedVer) {
        continue;
      }
      return parsed;
    } catch (_) {}
  }
  return null;
}

function writeStoredCatalogCache(key, tsKey, verKey, data) {
  if (!data || !data.success) return;
  const ver = String(data.catalog_version || gKnownCatalogVersion || "").trim();
  if (ver) gKnownCatalogVersion = ver;
  if (!canPersistPassiveStorage()) return;
  const payload = ver ? { ...data, catalog_version: ver } : data;
  const serialized = JSON.stringify(payload);
  const nowStr = String(Date.now());
  try {
    localStorage.setItem(key, serialized);
    localStorage.setItem(tsKey, nowStr);
    if (ver) {
      localStorage.setItem(verKey, ver);
      localStorage.setItem(CATALOG_VERSION_STORAGE_KEY, ver);
    }
  } catch (_) {}
  try {
    sessionStorage.setItem(key, serialized);
    sessionStorage.setItem(tsKey, nowStr);
    if (ver) sessionStorage.setItem(verKey, ver);
  } catch (_) {}
}

function invalidateStoredCatalogCaches() {
  const keys = [
    MXH_CACHE_STORAGE_KEY,
    MXH_CACHE_TS_STORAGE_KEY,
    MXH_CACHE_VER_STORAGE_KEY,
    PREMIUM_CACHE_STORAGE_KEY,
    PREMIUM_CACHE_TS_STORAGE_KEY,
    PREMIUM_CACHE_VER_STORAGE_KEY,
    "dth_cs_packages",
    "dth_cs_packages_ts",
  ];
  keys.forEach((k) => {
    try { localStorage.removeItem(k); } catch (_) {}
    try { sessionStorage.removeItem(k); } catch (_) {}
  });
}

function isMxhCatalogPayload(data) {
  return Boolean(data && data.success === true && Array.isArray(data.services)
    && data.services.every(row => row && typeof row === "object" && !Array.isArray(row))
    && (data.featured === undefined || Array.isArray(data.featured)));
}

function renderMxhCatalogLoading() {
  const list = document.getElementById("mxhServerList");
  if (list) {
    list.setAttribute("aria-busy", "true");
    list.removeAttribute("role");
    list.innerHTML = Array.from({ length: 4 })
      .map(() => '<div class="dth-skeleton dth-skeleton-row" aria-hidden="true"></div>')
      .join("");
  }
  const submit = document.getElementById("btnSubmitMXH");
  if (submit) submit.disabled = true;
}

function renderMxhCatalogError() {
  const list = document.getElementById("mxhServerList");
  if (list) {
    list.removeAttribute("aria-busy");
    list.removeAttribute("role");
    const message = gTabDataLoaded.mxh
      ? "Không thể cập nhật bảng giá. Thông tin đang chọn chỉ để tham khảo; hãy thử lại trước khi đặt đơn."
      : "Không tải được danh sách dịch vụ. Kiểm tra kết nối mạng và thử lại.";
    list.innerHTML = `<div class="mxh-server-empty" role="status"><i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> ${message} <button type="button" class="btn-secondary-glass" data-mxh-catalog-retry>Thử lại</button></div>`;
    list.querySelector("[data-mxh-catalog-retry]")?.addEventListener("click", () => {
      void ensureMxhServicesLoaded(true, { preserveUserState: true });
    });
  }
  gMxhFilteredServices = [];
  gMxhRenderedCount = 0;
  const submit = document.getElementById("btnSubmitMXH");
  if (submit) submit.disabled = true;
}

let gMxhCatalogFetchedAt = 0;

function fetchMxhCatalogPayload(force, options = {}) {
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  let timer;
  const request = Promise.resolve().then(() => fetch(
    force ? "/api/mxh/services?fresh=1" : "/api/mxh/services",
    controller ? { ...options, signal: controller.signal } : options
  )).then(response => {
    if (!response || !response.ok) throw new Error("Không thể tải danh sách dịch vụ.");
    return response.json();
  }).then(data => {
    if (!isMxhCatalogPayload(data)) throw new Error("Danh sách dịch vụ không hợp lệ.");
    return data;
  });
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error("Tải dịch vụ quá thời gian."));
      controller?.abort();
    }, MXH_CATALOG_TIMEOUT_MS);
  });
  return Promise.race([request, timeout]).finally(() => clearTimeout(timer));
}

function applyMxhServicesData(data, options = {}) {
  if (!isMxhCatalogPayload(data)) return false;
  gMxhCatalogLoadError = false;
  gTabDataLoaded.mxh = true;
  if (data.catalog_version) {
    gKnownCatalogVersion = String(data.catalog_version).trim();
    if (canPersistPassiveStorage()) {
      try { localStorage.setItem(CATALOG_VERSION_STORAGE_KEY, gKnownCatalogVersion); } catch (_) {}
    }
  }
  applyMxhMaintenanceStatus(data.hotlike_service_status);
  gMxhFeatured = data.featured || [];
  gMxhServices = data.services || [];
  const pasted=document.getElementById("mxhLinkInput")?.value;if(pasted)syncMxhAutoDetection(pasted);
  updateMxhFilterBadges();
  populateMxhCatalogSelect("", { preserveUserState: Boolean(options.preserveUserState) });
  return true;
}

function ensureMxhServicesLoaded(force = false, options = {}) {
  const hasMxhPanel = Boolean(
    document.getElementById("panel-mxh") || document.getElementById("mxhCatalogSelect")
  );
  if (!hasMxhPanel && !force) return Promise.resolve(gMxhServices);
  if (gMxhServicesPromise) return gMxhServicesPromise;
  if (!force && gTabDataLoaded.mxh && !gMxhCatalogLoadError) return Promise.resolve(gMxhServices);
  // After a failure, do not silently return an old cache as a successful retry.
  if (gMxhCatalogLoadError) force = true;

  if (!force) {
    const parsed = readStoredCatalogCache(
      MXH_CACHE_STORAGE_KEY,
      MXH_CACHE_TS_STORAGE_KEY,
      MXH_CACHE_VER_STORAGE_KEY,
      600000
    );
    if (isMxhCatalogPayload(parsed)) {
      applyMxhServicesData(parsed, { preserveUserState: Boolean(options.preserveUserState) });
      return Promise.resolve(gMxhServices);
    }
    try {
      const legacyRaw = sessionStorage.getItem("dth_mxh_services");
      const legacyTs = sessionStorage.getItem("dth_mxh_services_ts");
      if (legacyRaw && legacyTs && (Date.now() - parseInt(legacyTs, 10) < 600000)) {
        const legacyParsed = JSON.parse(legacyRaw);
        const itemVer = String((legacyParsed && legacyParsed.catalog_version) || "").trim();
        const expectedVer = String(gKnownCatalogVersion || "").trim();
        if (isMxhCatalogPayload(legacyParsed) && (!expectedVer || !itemVer || itemVer === expectedVer)) {
          applyMxhServicesData(legacyParsed, { preserveUserState: Boolean(options.preserveUserState) });
          return Promise.resolve(gMxhServices);
        }
      }
    } catch (_) {}
  }

  gTabDataLoading.mxh = true;
  gMxhCatalogLoadSequence += 1;
  gMxhCatalogLoadError = false;
  if (!Array.isArray(gMxhServices) || gMxhServices.length === 0) setMxhSummaryLoading(true);
  renderMxhCatalogLoading();
  gMxhServicesPromise = fetchMxhCatalogPayload(force)
    .then(data => {
      gMxhCatalogFetchedAt = Date.now();
      // Render the real catalog, not the loading skeleton, during apply.
      gTabDataLoading.mxh = false;
      applyMxhServicesData(data, { preserveUserState: Boolean(options.preserveUserState) });
      writeStoredCatalogCache(MXH_CACHE_STORAGE_KEY, MXH_CACHE_TS_STORAGE_KEY, MXH_CACHE_VER_STORAGE_KEY, data);
      return gMxhServices;
    })
    .catch(err => {
      gMxhCatalogLoadError = true;
      console.error("Error loading MXH services:", err);
      return gMxhServices;
    })
    .finally(() => {
      gTabDataLoading.mxh = false;
      gMxhServicesPromise = null;
      const sl = document.getElementById("mxhServerList");
      if (sl) sl.removeAttribute("aria-busy");
      if (!gMxhSelectedService) {
        setMxhSummaryLoading(false);
        updateMxhCalloutCards(null);
      }
      if (gMxhCatalogLoadError) renderMxhCatalogError();
    });
  return gMxhServicesPromise;
}

function initMxh() {
  const platformBtns = document.querySelectorAll("#mxhPlatformFilter .platform-pill");
  const actionBtns = document.querySelectorAll("#mxhActionFilter .action-pill");
  const catalogSelect = document.getElementById("mxhCatalogSelect");
  const qtyInput = document.getElementById("mxhQtyInput");
  const btnPaste = document.getElementById("btnPasteMXH");
  const btnSubmit = document.getElementById("btnSubmitMXH");

  // Áp dụng deep-link ?tab=mxh&platform=<name>&action=<type>&link=<url> ngay trước lần vẽ #mxhServerList đầu tiên
  try {
    const initParams = new URLSearchParams(window.location.search);
    if (initParams.get("platform") || initParams.get("plat") || initParams.get("action") || initParams.get("act") || initParams.get("link") || initParams.get("url")) {
      applyMxhDeepLinkParams(initParams, { renderIfLoaded: false });
    }
  } catch (_) {}

  // Lazy-load: chỉ fetch /api/mxh/services ngay nếu panel MXH đang active
  if (isPanelActive("panel-mxh")) {
    ensureMxhServicesLoaded(false);
  }

  initMxhSmartPicker();

  // Platform Filter Pills (Toàn bộ 8 Nền tảng)
  platformBtns.forEach(btn => {
    btn.addEventListener("click", () => {
      platformBtns.forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      gMxhManualLinkFilter=true;gMxhQuickGroup="recommend";gMxhLinkType="all";syncMxhLinkTypePillsUi();
      gMxhPlatform = normalizeMxhPlatformKey(btn.dataset.platform) || btn.dataset.platform;
      syncMxhLinkPlaceholder(gMxhPlatform);
      gMxhPickerCollapsed = false;
      clearMxhPickerSearch();

      // Tự động kiểm tra hành động: nếu nền tảng này không có loại đang chọn (vd: YouTube không có comment) -> tự bật Tất Cả
      const normCurrentPlat = normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform).toLowerCase();
      const availActions = new Set(
        gMxhServices
          .filter(s => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === normCurrentPlat)
          .map(s => String(s.action || "").toLowerCase())
      );
      if (gMxhAction !== "all" && !availActions.has(gMxhAction)) {
        gMxhAction=["view","like","follow","share","comment"].find(a=>availActions.has(a))||"all";
        actionBtns.forEach(b => b.classList.toggle("active", b.dataset.action === gMxhAction));
      }

      // Tự động kiểm tra nguồn gốc Việt/Tây
      const availOrigins = new Set(
        gMxhServices
          .filter(s => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === normCurrentPlat)
          .map(s => String(s.origin || "").toLowerCase())
      );
      if (gMxhOrigin !== "all" && !availOrigins.has(gMxhOrigin)) {
        gMxhOrigin = "all";
        const oBtns = document.querySelectorAll("#mxhOriginFilter .origin-pill");
        oBtns.forEach(b => b.classList.toggle("active", b.dataset.origin === "all"));
      }

      updateMxhSecondaryFilterBadge();
      updateMxhFilterBadges();
      populateMxhCatalogSelect("");
      const linkInp = document.getElementById("mxhLinkInput");
      if (linkInp && linkInp.value.trim().length >= 5 && typeof scheduleMxhLinkCheck === "function") {
        scheduleMxhLinkCheck(linkInp.value.trim(), { forceRefresh: false });
      }
    });
  });

  // Action Filter Pills (All, Like, Follow, View, Share, Comment)
  actionBtns.forEach(btn => {
    btn.addEventListener("click", () => {
      actionBtns.forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      gMxhManualLinkFilter=true;gMxhQuickGroup="recommend";gMxhLinkType="all";syncMxhLinkTypePillsUi();
      gMxhAction = btn.dataset.action;
      gMxhPickerCollapsed = false;
      clearMxhPickerSearch();
      populateMxhCatalogSelect("");
      const linkInp = document.getElementById("mxhLinkInput");
      if (linkInp && linkInp.value.trim().length >= 5 && typeof scheduleMxhLinkCheck === "function") {
        scheduleMxhLinkCheck(linkInp.value.trim(), { forceRefresh: false });
      }
    });
  });

  // Origin Filter Pills (All, Viet, Tay)
  const originBtns = document.querySelectorAll("#mxhOriginFilter .origin-pill");
  originBtns.forEach(btn => {
    btn.addEventListener("click", () => {
      originBtns.forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      gMxhManualLinkFilter=true;
      gMxhOrigin = btn.dataset.origin;
      gMxhPickerCollapsed = false;
      updateMxhSecondaryFilterBadge();
      clearMxhPickerSearch();
      populateMxhCatalogSelect("");
    });
  });

  // Catalog Select (synced hidden sr-only select for full backwards compatibility)
  if (catalogSelect) {
    catalogSelect.addEventListener("change", () => {
      if (gMxhSuppressSelectChange) return;
      const s = gMxhServices.find(x => String(x.service_id) === String(catalogSelect.value));
      if (s) {
        selectMxhService(s, { preserveQty: false, resetToMin: true });
        updateMxhRadioSelectionInPlace(s.service_id);
      }
    });
  }



  // Qty change
  if (qtyInput) {
    qtyInput.addEventListener("input", updateMxhSummary);
  }

  // Comments textarea input: count non-empty lines and auto sync qty
  const cmtInput = document.getElementById("mxhCommentsInput");
  if (cmtInput) {
    cmtInput.addEventListener("input", () => {
      const lines = cmtInput.value.split("\n").map(l => l.trim()).filter(l => l.length > 0);
      const count = lines.length;
      const countElem = document.getElementById("mxhCommentCount");
      if (countElem) countElem.textContent = count;
      if (isCommentService(gMxhSelectedService)) {
        if (qtyInput) {
          qtyInput.value = count;
        }
        updateMxhSummary();
      }
    });
  }

  // Paste Link (skip if unified [data-action="paste"] handles it)
  if (btnPaste && !btnPaste.matches('[data-action="paste"][data-target]')) {
    btnPaste.addEventListener("click", async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (text) {
          const rawTrimmed = text.trim();
          const cleaned =
            typeof extractCleanUrlClient === "function"
              ? extractCleanUrlClient(rawTrimmed, gMxhPlatform, isCurrentMxhFollowService())
              : rawTrimmed;
          const finalVal = cleaned || rawTrimmed;
          const linkInp = document.getElementById("mxhLinkInput");
          if (linkInp) {
            linkInp.value = finalVal;
            linkInp.dispatchEvent(new Event("input", { bubbles: true }));
          }
          if (typeof scheduleMxhLinkCheck === "function") {
            scheduleMxhLinkCheck(finalVal, { forceRefresh: false, immediate: true });
          }
          showToast(
            finalVal !== rawTrimmed
              ? "Đã dán và tự động lọc link sạch!"
              : "Đã dán link vào ô nhập!",
            "success"
          );
        }
      } catch (e) {
        document.getElementById("mxhLinkInput")?.focus();
      }
    });
  }

  // Submit MXH Order
  if (btnSubmit) {
    btnSubmit.addEventListener("click", handleMxhSubmit);
  }
}

function updateMxhFilterBadges() {
  const currentPlat = normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform || "tiktok").toLowerCase();
  const servicesInPlat = gMxhServices.filter(
    s => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === currentPlat
  );

  const actionBtns = document.querySelectorAll("#mxhActionFilter .action-pill");
  actionBtns.forEach(btn => {
    const act = btn.dataset.action;
    if (act === "all") {
      btn.style.opacity = "1";
    } else {
      const cnt = servicesInPlat.filter(s => String(s.action || "").toLowerCase() === act).length;
      btn.style.opacity = (cnt === 0) ? "0.65" : "1";
    }
  });

  const originBtns = document.querySelectorAll("#mxhOriginFilter .origin-pill");
  originBtns.forEach(btn => {
    const orig = btn.dataset.origin;
    if (orig === "all") {
      btn.style.opacity = "1";
    } else {
      const cnt = servicesInPlat.filter(s => String(s.origin || "").toLowerCase() === orig).length;
      btn.style.opacity = (cnt === 0) ? "0.65" : "1";
    }
  });
}

function populateMxhCatalogSelect(searchTerm = "", options = {}) {
  const select = document.getElementById("mxhCatalogSelect");
  const serverList = document.getElementById("mxhServerList");
  if (!select && !serverList) return;

  const preserveUserState = Boolean(options && options.preserveUserState);
  const prevSelectedId = gMxhSelectedService ? String(gMxhSelectedService.service_id) : "";

  if (select) {
    select.innerHTML = '<option value="">-- Chọn dịch vụ cần tăng --</option>';
  }

  const filtered = gMxhServices.filter(s => {
    // 1. Filter Platform (Strict exact match - ABSOLUTELY ZERO cross-platform leakage)
    const targetPlat = normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform || "tiktok").toLowerCase();
    const sPlat = normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase();
    if (sPlat !== targetPlat) {
      return false;
    }

    // 2. Filter Action (tim/like, follow, view, share, comment)
    if (gMxhAction && gMxhAction !== "all") {
      const targetAct = String(gMxhAction).toLowerCase();
      const sAct = String(s.action || "").toLowerCase();
      if (targetAct === "like") {
        if (sAct !== "like") return false;
      } else if (targetAct === "follow") {
        if (sAct !== "follow" && sAct !== "sub") return false;
      } else if (targetAct === "view") {
        if (sAct !== "view") return false;
      } else if (targetAct === "share") {
        if (sAct !== "share") return false;
      } else if (targetAct === "comment") {
        if (sAct !== "comment") return false;
      }
    }

    // 3. Filter Origin (Lọc Việt và Tây)
    if (gMxhOrigin && gMxhOrigin !== "all") {
      let sOrig = String(s.origin || "").toLowerCase();
      if (!sOrig) {
        const full = (String(s.name || "") + " " + String(s.category || "") + " " + String(s.description || "")).toLowerCase();
        sOrig = (full.includes("việt") || full.includes("viet")) ? "viet" : "tay";
      }
      if (sOrig !== gMxhOrigin) return false;
    }

    // 3b. Filter Link Type (video, profile, livestream, story)
    if (gMxhLinkType && gMxhLinkType !== "all") {
      if (!doesMxhServiceMatchLinkType(s, gMxhLinkType)) return false;
    }

    // 4. Search query (fallback if any)
    if (!searchTerm) return true;
    return String(s.name).toLowerCase().includes(searchTerm) || String(s.category || "").toLowerCase().includes(searchTerm);
  });

  // 4. SORT BY CHEAPEST PRICE FIRST (Xếp giá rẻ lên đầu)
  filtered.sort((a, b) => getMxhEffectiveUnitPrice(a) - getMxhEffectiveUnitPrice(b));

  // Tự động fallback: nếu nền tảng CÓ dịch vụ nhưng bộ lọc đang làm rỗng danh sách -> reset Action, Origin & LinkType về 'Tất cả' để khách LUÔN THẤY DỊCH VỤ!
  const targetPlatForFallback = normalizeMxhPlatformKey(gMxhPlatform) || String(gMxhPlatform || "tiktok").toLowerCase();
  const platformHasAnyService = gMxhServices.some(
    (s) => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === targetPlatForFallback
  );
  if (!preserveUserState && filtered.length === 0 && platformHasAnyService && (gMxhAction !== "all" || gMxhOrigin !== "all" || gMxhLinkType !== "all")) {
    gMxhAction = "all";
    gMxhOrigin = "all";
    gMxhLinkType = "all";
    document.querySelectorAll("#mxhActionFilter .action-pill").forEach(b => b.classList.toggle("active", b.dataset.action === "all"));
    document.querySelectorAll("#mxhOriginFilter .origin-pill").forEach(b => b.classList.toggle("active", b.dataset.origin === "all"));
    syncMxhLinkTypePillsUi();
    updateMxhSecondaryFilterBadge();
    updateMxhFilterBadges();
    return populateMxhCatalogSelect(searchTerm, options);
  }

  gMxhLastFilteredServices = filtered;

  if (filtered.length === 0) {
    if (select) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = `-- Nền tảng này đang cập nhật thêm dịch vụ mới --`;
      select.appendChild(opt);
      select.value = "";
    }
    gMxhSelectedService = null;
    setMxhSummaryLoading(Boolean(gTabDataLoading && gTabDataLoading.mxh));
    updateMxhCalloutCards(null);
    const notice = document.getElementById("mxhMaintenanceNotice");
    if (notice) {
      notice.textContent = "";
      notice.hidden = true;
    }
    const badgeWrap = document.getElementById("mxhMaintenanceBadgeWrap");
    if (badgeWrap) badgeWrap.hidden = true;
    const submitBtn = document.getElementById("btnSubmitMXH");
    if (submitBtn) {
      submitBtn.disabled = true;
      delete submitBtn.dataset.maintenance;
    }
    renderMxhSmartPicker();
    syncMxhQtyPresets(null, 0);
    return;
  }

  if (select) {
    filtered.forEach((s, idx) => {
      const opt = document.createElement("option");
      opt.value = s.service_id;
      const meta = parseMxhServiceMeta(s);
      const maintTag = meta.isMaintenance ? "[Bảo trì] " : "";
      const badgeText = !meta.isMaintenance && idx === 0 ? "RẺ NHẤT: " : "";
      opt.textContent = `${maintTag}${badgeText}[${meta.unitLabel}] ${meta.cleanTitle}`;
      if (meta.isMaintenance) {
        opt.dataset.maintenance = "true";
      }
      select.appendChild(opt);
    });
  }

  // Auto select active match; on live catalog refresh, preserve current active service or auto-switch if disappeared/disabled
  if (filtered.length > 0) {
    const matchedPrev = prevSelectedId
      ? filtered.find((s) => String(s.service_id) === prevSelectedId)
      : null;
    const bestActive = filtered.find((s) => !isMxhServiceMaintenance(s)) || filtered[0];

    let chosenService = bestActive;
    let didAutoSwitchUnavailable = false;
    if (preserveUserState && prevSelectedId) {
      if (matchedPrev && !isMxhServiceMaintenance(matchedPrev)) {
        chosenService = matchedPrev;
      } else {
        chosenService = bestActive;
        didAutoSwitchUnavailable = Boolean(
          chosenService && String(chosenService.service_id) !== prevSelectedId
        ) || Boolean(matchedPrev && isMxhServiceMaintenance(matchedPrev));
      }
    } else if (matchedPrev) {
      chosenService = matchedPrev;
    }

    if (select) {
      gMxhSuppressSelectChange = true;
      select.value = chosenService.service_id;
      gMxhSuppressSelectChange = false;
    }
    selectMxhService(chosenService, {
      preserveQty: preserveUserState,
      resetToMin: !preserveUserState,
      autoSwitched: didAutoSwitchUnavailable,
    });
    if (didAutoSwitchUnavailable && typeof showToast === "function") {
      showToast("Gói đang chọn vừa tạm ngưng — hệ thống đã tự chuyển sang gói hoạt động tương đương!", "info");
    }
  }
  renderMxhSmartPicker();
}

function selectMxhService(service, options = {}) {
  syncMxhLinkPlaceholder(service?.platform || gMxhPlatform);
  if (!service) {
    gMxhSelectedService = null;
    setMxhSummaryLoading(Boolean(gTabDataLoading && gTabDataLoading.mxh));
    updateMxhCalloutCards(null);
    try {
      document.dispatchEvent(
        new CustomEvent("dth:mxh-updated", {
          detail: { serviceId: "", name: "", action: "", category: "", platform: "" },
        })
      );
    } catch (_) {}
    return;
  }
  gMxhSelectedService = service;
  setMxhSummaryLoading(false);
  const preserveQty = Boolean(options && options.preserveQty);
  const autoSwitched = Boolean(options && options.autoSwitched);
  const resetToMin = options && options.resetToMin !== undefined ? Boolean(options.resetToMin) : !preserveQty;

  const detailBox = document.getElementById("mxhServiceDetailBox");
  const descElem = document.getElementById("mxhServiceDesc");
  const qtyInput = document.getElementById("mxhQtyInput");
  const qtyHint = document.getElementById("mxhQtyHint");

  const minQ = Math.max(1, Number(service.min || service.min_qty || 100) || 100);
  const maxQ = Math.max(minQ, Number(service.max || service.max_qty || 1000000) || 1000000);
  const cleanName = stripMxhRawPricePrefix(service.name || "");

  // Immediately update all 7 Right-Column Callout Cards (including #mxhMinQty, #mxhMaxQty, #mxhUnitPrice)
  updateMxhCalloutCards(service);

  const isCmt = isCommentService(service);
  const isFixedQty = Boolean(service.is_fixed_qty || service.is_fixed || (minQ > 0 && maxQ > 0 && minQ === maxQ));
  const cmtGroup = document.getElementById("mxhCommentGroup");
  const cmtInput = document.getElementById("mxhCommentsInput");
  const qtyControlWrap = document.getElementById("mxhQtyControlWrap");
  const fixedQtyBadge = document.getElementById("mxhFixedQtyBadge");
  const fixedQtyNote = document.getElementById("mxhFixedQtyNote");
  const qtySlider = document.getElementById("mxhQtySlider");

  if (qtyInput) {
    qtyInput.min = minQ;
    qtyInput.max = maxQ;
  }
  if (qtyControlWrap) qtyControlWrap.classList.remove("is-qty-locked");
  if (fixedQtyBadge) fixedQtyBadge.hidden = true;

  if (isCmt) {
    if (cmtGroup) cmtGroup.style.display = "block";
    try {
      const seedMount = document.getElementById("dthSeedingScriptsMount");
      if (seedMount && seedMount.dataset.seedingMounted !== "1" && window.DthSeedingScripts && typeof window.DthSeedingScripts.mount === "function") {
        window.DthSeedingScripts.mount("#mxhCommentsInput", seedMount);
        seedMount.dataset.seedingMounted = "1";
      }
    } catch (_) {}
    if (qtyInput) {
      qtyInput.readOnly = true;
      qtyInput.disabled = false;
      qtyInput.classList.remove("is-qty-locked");
      qtyInput.style.background = "var(--bg-surface-2)";
      qtyInput.style.cursor = "not-allowed";
    }
    if (qtySlider) {
      qtySlider.disabled = true;
      qtySlider.hidden = true;
      if (qtySlider.closest(".dth-slider-wrap")) qtySlider.closest(".dth-slider-wrap").hidden = true;
    }
    const curLines = cmtInput ? cmtInput.value.split("\n").map(l => l.trim()).filter(l => l.length > 0) : [];
    const count = curLines.length;
    const cmtCountEl = document.getElementById("mxhCommentCount");
    if (cmtCountEl) cmtCountEl.textContent = count;
    if (qtyInput) {
      if (!preserveQty || count > 0) {
        qtyInput.value = count > 0 ? count : minQ;
      }
    }
    if (fixedQtyNote) {
      fixedQtyNote.hidden = true;
      fixedQtyNote.textContent = "";
    }
    if (qtyHint) {
      qtyHint.hidden = false;
      qtyHint.textContent = `${minQ.toLocaleString("vi-VN")} – ${maxQ.toLocaleString("vi-VN")} (dòng)`;
    }
  } else {
    if (cmtGroup) cmtGroup.style.display = "none";
    if (qtyInput) {
      qtyInput.readOnly = isFixedQty;
      qtyInput.disabled = isFixedQty;
      qtyInput.classList.toggle("is-qty-locked", isFixedQty);
      qtyInput.style.background = isFixedQty ? "var(--bg-surface-2)" : "var(--bg-input)";
      qtyInput.style.cursor = isFixedQty ? "not-allowed" : "text";
      const curVal = parseInt(qtyInput.value, 10);
      if (isFixedQty) {
        qtyInput.value = minQ;
      } else if (preserveQty) {
        // Strictly preserve user's typed quantity during Live Catalog refresh; clamp only if auto-switched and invalid
        if (autoSwitched && (!Number.isFinite(curVal) || curVal < minQ || curVal > maxQ)) {
          qtyInput.value = Math.max(minQ, Math.min(maxQ, Number.isFinite(curVal) ? curVal : minQ));
        }
      } else if (resetToMin || !Number.isFinite(curVal) || curVal < minQ || curVal > maxQ) {
        qtyInput.value = minQ;
      }
    }
    if (qtySlider) {
      const sliderWrap = qtySlider.closest(".dth-slider-wrap");
      qtySlider.disabled = isFixedQty;
      qtySlider.hidden = isFixedQty;
      if (sliderWrap) sliderWrap.hidden = isFixedQty;
      if (!isFixedQty) {
        const sMax = Math.min(maxQ, Math.max(minQ * 25, 100000));
        qtySlider.min = String(minQ);
        qtySlider.max = String(sMax);
        qtySlider.step = String(sMax - minQ >= 20000 ? 100 : 10);
      }
    }
    if (isFixedQty) {
      if (qtyHint) {
        qtyHint.hidden = true;
        qtyHint.textContent = "";
      }
      if (fixedQtyNote) {
        fixedQtyNote.hidden = false;
        fixedQtyNote.textContent = `Gói cố định: ${minQ.toLocaleString("vi-VN")} lượt`;
      }
    } else {
      if (fixedQtyNote) {
        fixedQtyNote.hidden = true;
        fixedQtyNote.textContent = "";
      }
      if (qtyHint) {
        qtyHint.hidden = false;
        qtyHint.textContent = `${minQ.toLocaleString("vi-VN")} – ${maxQ.toLocaleString("vi-VN")}`;
      }
    }
  }

  const isMaint = isMxhServiceMaintenance(service);
  const notice = document.getElementById("mxhMaintenanceNotice");
  const badgeWrap = document.getElementById("mxhMaintenanceBadgeWrap");
  const maintCard = document.getElementById("mxhMaintenanceCard");
  const maintCardMsg = document.getElementById("mxhMaintenanceCardMsg");
  const maintNotifyBtn = document.getElementById("btnMaintenanceNotify");
  const submitBtn = document.getElementById("btnSubmitMXH");

  if (isMaint) {
    const reason =
      service.maintenance_reason ||
      service.reason ||
      gHotlikeMaintenanceState.reason ||
      "Dịch vụ này hiện đang bảo trì, vui lòng chọn dịch vụ khác hoặc thử lại sau.";
    if (notice) {
      notice.textContent = reason;
      notice.hidden = false;
    }
    if (badgeWrap) badgeWrap.hidden = false;
    if (maintCard) {
      maintCard.hidden = false;
      maintCard.classList.add("is-maintenance-card");
    }
    if (maintCardMsg) maintCardMsg.textContent = reason;
    if (maintNotifyBtn) {
      maintNotifyBtn.dataset.maintService = String(service.service_id || "mxh");
      maintNotifyBtn.dataset.serviceName = cleanName || service.name || "Dịch vụ MXH";
    }
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.dataset.maintenance = "true";
    }
  } else {
    if (notice) {
      notice.textContent = "";
      notice.hidden = true;
    }
    if (badgeWrap) badgeWrap.hidden = true;
    if (maintCard) {
      maintCard.hidden = true;
      maintCard.classList.remove("is-maintenance-card");
    }
    if (submitBtn) {
      submitBtn.disabled = false;
      delete submitBtn.dataset.maintenance;
    }
  }

  // Safely guard legacy detailBox/title/desc if still present in DOM
  const titleElem = document.getElementById("mxhServiceTitle");
  if (titleElem) {
    titleElem.textContent = cleanName || service.name || "";
    titleElem.style.display = (cleanName || service.name) ? "block" : "none";
  }
  if (detailBox) {
    if (service.description && descElem) {
      descElem.innerHTML = sanitizeMxhDescriptionHtml(service.description);
      descElem.style.display = "block";
    } else if (descElem) {
      descElem.textContent = isMaint ? "Dịch vụ đang tạm bảo trì." : "";
      descElem.style.display = isMaint ? "block" : "none";
    }
  }

  syncMxhQtyPresets(service, qtyInput ? qtyInput.value : minQ);
  updateMxhSummary();
  renderMxhSelectedSummary();
  try {
    document.dispatchEvent(
      new CustomEvent("dth:mxh-updated", {
        detail: {
          serviceId: String(service.service_id || ""),
          name: cleanName || service.name || "",
          action: String(service.action || ""),
          category: String(service.category || ""),
          platform: String(service.platform || ""),
        },
      })
    );
  } catch (_) {}
}

function getMxhTotalHeroBox() {
  return (
    document.getElementById("mxhTotalHeroBox") ||
    document.querySelector("#panel-mxh .mxh-total-hero-box")
  );
}

function parsePositiveWholeNumber(raw) {
  const value = String(raw ?? "").trim();
  if (!/^\d+$/.test(value)) return null;
  const quantity = Number(value);
  return Number.isSafeInteger(quantity) && quantity > 0 ? quantity : null;
}

function setMxhQuantityValidationState(inputEl, valid, minQ, maxQ) {
  const message = valid === false
    ? `Số lượng phải là số nguyên từ ${Number(minQ).toLocaleString("vi-VN")} đến ${Number(maxQ).toLocaleString("vi-VN")} lượt.`
    : "";
  // Keep the existing style and aria-invalid handling; render outside the stepper.
  setInputValidationState(inputEl, valid);
  const error = document.getElementById("mxhQtyError");
  if (error) {
    error.textContent = message;
    error.hidden = !message;
  }
  return message;
}

function getMxhQuoteBeforeQr(qty,service,vipPct){
  const baseRate=roundMxhUnitPrice(service.price_per_unit||service.unit_price||0.05)||0.05;
  const baseTotal=Math.round(qty*baseRate),saleRate=service.has_sale&&service.sale_price?roundMxhUnitPrice(service.sale_price):baseRate;
  const saleTotal=Math.round(qty*saleRate),afterSale=qty>0?Math.max(1000,saleTotal):0;
  return {baseTotal,saleRate,saleTotal,rawAfterVip:afterSale>0?applyVipDiscountVnd(afterSale,vipPct,1000,1000):0};
}
function getMxhQrOptimization(qty,minQ,maxQ,service,vipPct){
  const rate=getMxhQuoteBeforeQr(qty,service,vipPct).saleRate*(1-vipPct/100);if(!(rate>0))return 0;
  const estimate=Math.min(maxQ,Math.max(minQ,Math.ceil(2000/rate))),fits=n=>getMxhQuoteBeforeQr(n,service,vipPct).rawAfterVip<=2000;
  let lo=qty,hi=estimate;if(fits(estimate))return estimate>qty?estimate:0;
  while(lo<hi){const mid=Math.ceil((lo+hi)/2);if(fits(mid))lo=mid;else hi=mid-1;}return lo>qty?lo:0;
}
function updateMxhSummary() {
  if (!gMxhSelectedService) return;

  const summaryName = document.getElementById("mxhSummaryName");
  const summaryQty = document.getElementById("mxhSummaryQty");
  const baseAmountElem = document.getElementById("mxhSummaryBaseAmount");
  const discountRow = document.getElementById("mxhSaleDiscountRow");
  const discountElem = document.getElementById("mxhSummaryDiscount");
  const summaryTotal = document.getElementById("mxhSummaryTotal");

  const qtyInputEl = document.getElementById("mxhQtyInput");
  const parsedQty = parsePositiveWholeNumber(qtyInputEl?.value);
  const minQ = Math.max(1, Number(gMxhSelectedService.min || gMxhSelectedService.min_qty || 100) || 100);
  const maxQ = Math.max(minQ, Number(gMxhSelectedService.max || gMxhSelectedService.max_qty || 1000000) || 1000000);
  const isFixedQty = Boolean(gMxhSelectedService.is_fixed_qty || gMxhSelectedService.is_fixed || minQ === maxQ);
  const isCmt = isCommentService(gMxhSelectedService);
  const qtyValid = parsedQty !== null && parsedQty >= minQ && parsedQty <= maxQ;
  const qty = qtyValid ? parsedQty : 0;

  if (qtyInputEl) {
    setMxhQuantityValidationState(qtyInputEl, isFixedQty || isCmt ? null : qtyValid, minQ, maxQ);
  }
  const qtySliderEl = document.getElementById("mxhQtySlider");
  if (qtySliderEl && !isFixedQty && !isCmt) {
    const sMin = Number(qtySliderEl.min || minQ) || minQ;
    const sMax = Number(qtySliderEl.max || Math.min(maxQ, Math.max(minQ * 25, 100000)));
    const clamped = Math.min(sMax, Math.max(sMin, qty || sMin));
    qtySliderEl.value = String(clamped);
    const pct = sMax > sMin ? ((clamped - sMin) * 100) / (sMax - sMin) : 0;
    qtySliderEl.style.setProperty("--slider-pct", `${pct.toFixed(1)}%`);
  }

  const mxhVipPct=Math.max(0,Math.min(50,Math.trunc(Number(window.gMxhVipDiscountPct)||0)));
  const {baseTotal,saleTotal,rawAfterVip}=getMxhQuoteBeforeQr(qty,gMxhSelectedService,mxhVipPct);
  if(baseAmountElem)setElementVndPrice(baseAmountElem,baseTotal);
  const saved=gMxhSelectedService.has_sale&&gMxhSelectedService.sale_price?baseTotal-saleTotal:0;
  if(saved>0&&discountRow&&discountElem){discountRow.style.display="flex";setElementVndPrice(discountElem,saved,{prefix:"-"});}else if(discountRow)discountRow.style.display="none";
  window.gMxhRawAmountBeforeFloor = rawAfterVip;
  const finalAmount = rawAfterVip > 0 ? Math.max(2000, rawAfterVip) : 0;
  window.gMxhSubtotalAfterSale = finalAmount;

  const isFloorActive = Boolean(qty > 0 && rawAfterVip > 0 && rawAfterVip < 2000);
  const minQrHint = document.getElementById("mxhMinQrHintBadge");
  if (minQrHint) {
    if (isFloorActive) {
      const rawFmt = escapeHtmlSafe(formatVnd(rawAfterVip));
      minQrHint.innerHTML =
        `<span class="mxh-min-qr-line"><i class="fa-solid fa-circle-info" aria-hidden="true"></i> <span>Trước mức tối thiểu VietQR: <strong class="vip-num">${rawFmt}</strong></span></span>` +
        `<span class="mxh-min-qr-line">Áp mức thanh toán VietQR tối thiểu: <strong class="vip-num">2.000đ</strong></span>`;
      minQrHint.hidden=false;minQrHint.style.display="flex";
      const target=!isFixedQty&&!isCmt&&!getAppliedVoucher("mxh")?getMxhQrOptimization(qty,minQ,maxQ,gMxhSelectedService,mxhVipPct):0;
      if(target>qty){const button=document.createElement("button");button.type="button";button.className="mxh-floor-optimize";button.textContent=`✨ Tăng lên ${target.toLocaleString("vi-VN")} lượt (vẫn 2.000đ)`;button.addEventListener("click",()=>{if(!qtyInputEl||qtyInputEl.disabled||qtyInputEl.readOnly)return;qtyInputEl.value=String(target);qtyInputEl.dispatchEvent(new Event("input",{bubbles:true}));});minQrHint.appendChild(button);}
    } else {
      minQrHint.hidden = true;
      minQrHint.style.display = "none";
      minQrHint.innerHTML = "";
    }
  }
  const voucherInfo = typeof renderVoucherSummaryRow === "function"
    ? renderVoucherSummaryRow("mxh", finalAmount)
    : { disc: 0, finalAmt: finalAmount };
  const mxhHeroBox = getMxhTotalHeroBox();
  if (mxhHeroBox) {
    mxhHeroBox.classList.toggle("is-floor-active", isFloorActive);
    mxhHeroBox.classList.toggle(
      "is-voucher-active",
      Boolean(voucherInfo && voucherInfo.applied && voucherInfo.applied.code)
    );
  }
  window.gMxhLastDisplayPrice=voucherInfo.finalAmt;
  const selection=document.getElementById("mxhCheckoutSelection"),checkoutQty=document.getElementById("mxhCheckoutQty"),checkoutAmount=document.getElementById("mxhCheckoutAmount");
  const checkoutName=cleanMxhRadioName(gMxhSelectedService.name||"",gMxhSelectedService.service_id);
  if(selection){selection.textContent=checkoutName||`#${gMxhSelectedService.service_id}`;selection.title=`#${gMxhSelectedService.service_id} · ${checkoutName}`;}
  if(checkoutQty)checkoutQty.textContent=qtyValid?`${qty.toLocaleString("vi-VN")} lượt`:"—";
  if(checkoutAmount)setElementVndPrice(checkoutAmount,voucherInfo.finalAmt);
  if(summaryName)summaryName.textContent=checkoutName;
  if (summaryQty) summaryQty.textContent = qtyValid ? qty.toLocaleString("vi-VN") : "—";
  const totalOpts = (voucherInfo.finalAmt === 0 && voucherInfo.disc > 0)
    ? { suffix: " (Thanh toán bằng Voucher)" }
    : (mxhVipPct > 0 && voucherInfo.finalAmt > 0
        ? { suffix: ` (Đã giảm ${mxhVipPct}% VIP)` }
        : {});
  if (summaryTotal) {
    setElementVndPrice(summaryTotal, voucherInfo.finalAmt, totalOpts);
  }
  syncMxhQtyPresets(gMxhSelectedService, qty);
  const minus=document.getElementById("mxhQtyMinus"),plus=document.getElementById("mxhQtyPlus");if(minus)minus.disabled=isFixedQty||isCmt||qty<=minQ;if(plus)plus.disabled=isFixedQty||isCmt||qty>=maxQ;
  if (typeof syncMobileStickyCheckout === "function") {
    syncMobileStickyCheckout();
  }
}

async function handleMxhSubmit() {
  if (isMxhSubmitting) return;
  if (gMxhCatalogLoadError || gTabDataLoading.mxh || !gTabDataLoaded.mxh) {
    showToast("Chưa xác minh được bảng giá MXH. Vui lòng thử lại trước khi đặt đơn.", "warning");
    return;
  }
  if (!gMxhSelectedService) {
    showToast("Vui lòng chọn dịch vụ mạng xã hội!", "error");
    return;
  }
  if (isMxhServiceMaintenance(gMxhSelectedService)) {
    showToast(
      gMxhSelectedService.maintenance_reason ||
        gHotlikeMaintenanceState.reason ||
        "Dịch vụ này hiện đang bảo trì, vui lòng thử lại sau.",
      "error"
    );
    return;
  }

  const linkInput = document.getElementById("mxhLinkInput");
  const qtyInput = document.getElementById("mxhQtyInput");
  const zaloInput = document.getElementById("mxhZaloInput");
  const btn = document.getElementById("btnSubmitMXH");

  const link = linkInput.value.trim();
  const qty = parsePositiveWholeNumber(qtyInput.value);
  const isGift = Boolean(document.getElementById("mxhIsGift")?.checked);
  const senderName = (document.getElementById("mxhSenderName")?.value || "").trim();
  const wishMessage = (document.getElementById("mxhWishMessage")?.value || "").trim();

  const minQ = gMxhSelectedService.min || gMxhSelectedService.min_qty || 10;
  const maxQ = gMxhSelectedService.max || gMxhSelectedService.max_qty || 10000000;

  if (!isGift && !link) {
    showToast("Vui lòng nhập Link hoặc Tên người dùng!", "error");
    linkInput.focus();
    return;
  }
  if (!checkMxhLinkSafetyGate(link, isGift)) {
    return;
  }
  if (qty === null || qty < minQ || qty > maxQ) {
    const qtyError = setMxhQuantityValidationState(qtyInput, false, minQ, maxQ);
    showToast(qtyError, "error");
    qtyInput.focus();
    return;
  }
  const zaloCheck = validateRequiredZaloInput(zaloInput);
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;

  let commentsStr = "";
  if (isCommentService(gMxhSelectedService)) {
    const cmtInput = document.getElementById("mxhCommentsInput");
    const lines = cmtInput ? cmtInput.value.split("\n").map(l => l.trim()).filter(l => l.length > 0) : [];
    if (lines.length === 0) {
      showToast("Vui lòng nhập nội dung bình luận (mỗi dòng 1 bình luận)!", "error");
      cmtInput.focus();
      return;
    }
    commentsStr = lines.join("\n");
  }

  if (!ensurePrivacyConsentForOrder("mxh")) return;

  const refCode = typeof getActiveAffiliateRefCode === "function" ? getActiveAffiliateRefCode() : "";
  const startCountSnap = getMxhTargetStartCount(link, gMxhSelectedService?.action);
  const payload = {
    service_id: gMxhSelectedService.service_id,
    link: link,
    quantity: qty,
    zalo: zalo,
    comments: commentsStr,
    is_gift: isGift,
    sender_name: senderName,
    wish_message: wishMessage,
    ...(isGift ? collectGift3DOptions("mxh") : {}),
    ...(startCountSnap !== null ? { start_count: startCountSnap, initial_count: startCountSnap } : {}),
    voucher_code: typeof getAppliedVoucherCode === "function" ? getAppliedVoucherCode("mxh") : "",
    privacy_consent: hasStoredPrivacyConsent(),
    ...(refCode ? { ref_code: refCode } : {})
  };

  if (isSubmittingOrder) return;
  isSubmittingOrder = true;
  isMxhSubmitting = true;
  btn.disabled = true;
  btn.dataset.originalText = btn.innerHTML;
  btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang khởi tạo đơn hàng...</span>`;

  try {
    const retry = await getOrderRetryKey("mxh", payload);
    const idempotencyKey = retry.key;
    payload.client_request_id = idempotencyKey;
    payload.idempotency_key = idempotencyKey;
    const { data } = await safeFetchJson("/api/mxh/order", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey
      },
      body: JSON.stringify(payload)
    });
    if (data.success && (data.order || data.paid_by_voucher)) {
      finishOrderRetry(retry);
      if (typeof removeVoucherForScope === "function") removeVoucherForScope("mxh", true);
      const orderObj = data.order && typeof data.order === "object" ? data.order : data;
      if (typeof isVoucherPaidResponse === "function" && isVoucherPaidResponse(orderObj, data)) {
        handleVoucherPaidOrderSuccess(orderObj, data, false);
        return;
      }
      showToast(data.reused ? "Đơn đang chờ thanh toán — mở lại mã VietQR cũ." : "Khởi tạo đơn hàng MXH thành công!", data.reused ? "info" : "success");
      saveRecentOrder(data.order);
      openPaymentModal({
        ...data.order,
        voucher_code: data.order?.voucher_code || data.voucher_code || "",
        voucher_discount: data.order?.voucher_discount ?? data.voucher_discount ?? 0,
        voucher_initial_amount: data.order?.voucher_initial_amount ?? data.voucher_initial_amount ?? 0,
        voucher_remaining_after: data.order?.voucher_remaining_after ?? data.voucher_remaining_after ?? null,
        gift_url: data.gift_url || data.order?.gift_url || "",
        gift_token: data.gift_token || data.order?.gift_token || "",
        expires_at: data.expires_at ?? data.order?.expires_at_ms ?? data.order?.expires_at,
        server_time: data.server_time ?? data.order?.server_time,
        reused: Boolean(data.reused)
      });
    } else {
      if (!handleBackendZaloError(data, zaloInput)) {
        showToast(data.error || data.msg || "Không thể tạo đơn hàng.", "error");
      }
    }
  } catch (err) {
    showToast("Lỗi kết nối máy chủ: " + err.message, "error");
  } finally {
    btn.disabled = false;
    btn.innerHTML = btn.dataset.origVoucherBtnHtml || btn.dataset.originalText || `<i class="fa-solid fa-cart-shopping"></i> <span>Tạo Đơn Tương Tác Ngay</span>`;
    isMxhSubmitting = false;
    isSubmittingOrder = false;
    if (typeof renderVoucherSummaryRow === "function" && typeof getScopeSubtotal === "function") {
      renderVoucherSummaryRow("mxh", getScopeSubtotal("mxh"));
    }
  }
}

// ==========================================
// 4. ORDER LOOKUP
// ==========================================
function syncLookupServiceDescriptions(servicesEnabled) {
  const se = servicesEnabled || window.gServicesEnabled || {};
  const enHotlike = se.hotlike !== false;
  const enChungsuc = se.chungsuc !== false;
  const enLocket = se.locket !== false;
  const enMxh = se.mxh !== false;
  const enPremium = se.premium !== false;

  const labels = [];
  const codes = ["CART..."];
  if (enHotlike) { labels.push("Tăng Hot (HL)"); codes.push("HL..."); }
  if (enChungsuc) { labels.push("Chung Sức (CS)"); codes.push("CS..."); }
  labels.push("Giỏ Hàng Gộp (CART)");
  if (enLocket) { labels.push("Locket Gold (LK)"); codes.push("LK..."); }
  if (enMxh) { labels.push("Mạng Xã Hội (TT)"); codes.push("TT..."); }
  if (enPremium) { labels.push("Chợ Premium (PR)"); codes.push("PR..."); }

  const descEl = document.getElementById("lookupHeroDesc") || document.querySelector("#panel-lookup .hero-desc");
  if (descEl) {
    descEl.textContent = `Tra cứu tình trạng đơn ${labels.join(", ")} bằng Mã đơn để xem tóm tắt. Để xem đầy đủ, mở trang tra cứu và nhập mã đơn cùng SĐT đã đặt.`;
  }
  const input = document.getElementById("lookupInput");
  if (input) {
    input.placeholder = `Nhập Mã đơn (VD: ${codes.join(", ")})...`;
  }
}

function syncLookupPremiumDescription(isEnabled) {
  const se = Object.assign({}, window.gServicesEnabled || {}, { premium: Boolean(isEnabled) });
  syncLookupServiceDescriptions(se);
}

function initLookup() {
  const input = document.getElementById("lookupInput");
  const btn = document.getElementById("btnLookup");
  const form = document.getElementById("lookupSearchForm");
  const trackBtn = document.getElementById("btnTrackOrder");
  if (!input || !btn) return;

  syncLookupServiceDescriptions(window.gServicesEnabled || {});

  if (!form) {
    btn.addEventListener("click", performLookup);
  }
  if (!gLookupEnterDelegated) {
    gLookupEnterDelegated = true;
    document.addEventListener("keydown", (e) => {
      if (e.target && e.target.id === "lookupInput" && e.key === "Enter") {
        e.preventDefault();
        performLookup();
      }
    });
  }
  if (trackBtn) {
    trackBtn.addEventListener("click", () => {
      const s = document.getElementById("order-tracking-status") || document.getElementById("orderTrackingStatus");
      if (s) s.style.display = "block";
      enableOrderTracking();
    });
  }
  input.addEventListener("input", () => {
    if (input.value.trim() === "") renderRecentOrdersSuggestion();
  });
  try { restoreOrderTracking(); } catch (e) {}
  try { renderRecentOrdersSuggestion(); } catch (e) {}
}

async function performLookup() {
  const input = document.getElementById("lookupInput");
  const container = document.getElementById("lookupResultsContainer");
  const skel = document.getElementById("lookupSkeleton");
  const q = input.value.trim();
  const trackWrap = document.getElementById("orderTrackingWrapper");
  if (trackWrap) trackWrap.style.display = "block";
  const s = document.getElementById("order-tracking-status") || document.getElementById("orderTrackingStatus");
  if (s) s.style.display = "block";

  if (!q) {
    setInputValidationState(input, false, "Vui lòng nhập mã đơn hàng cần tra cứu.");
    showToast("Vui lòng nhập mã đơn hàng!", "error");
    input.focus();
    return;
  }
  setInputValidationState(input, true);

  if (skel) {
    skel.hidden = false;
    skel.setAttribute("aria-busy", "true");
    container.innerHTML = "";
  } else {
    container.innerHTML = `
      <div class="dth-skeleton dth-skeleton-card" aria-hidden="true"></div>
      <div class="dth-skeleton dth-skeleton-card" aria-hidden="true" style="margin-top:12px;"></div>
    `;
  }

  try {
    const phone = document.getElementById("lookupProofPhone")?.value?.trim() || "";
    const { data } = await safeFetchJson("/api/orders/lookup", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({query:q, phone})
    });

    if (data.success && data.orders && data.orders.length > 0) {
      data.orders.forEach((o) => {
        if (o && !o.is_summary && (o.order_id || o.order_code)) {
          try { saveRecentOrder(o); } catch (_) {}
        }
      });
      renderLookupResults(data.orders);
    } else if (data.requires_verification) {
      container.innerHTML = '<div class="empty-state dth-empty-state"><p>Để bảo vệ thông tin đơn hàng, vui lòng nhập mã đơn và SĐT đã đặt tại trang Tra cứu hoặc đăng nhập.</p><a class="btn-secondary-glass" href="/tra-cuu">Xác thực đơn hàng</a></div>';
    } else {
      const hlTabBtn = document.getElementById("tab-hotlike");
      const hlPanel = document.getElementById("panel-hotlike");
      const hlAvailable = Boolean(
        hlTabBtn &&
        !hlTabBtn.hidden &&
        !(hlPanel && hlPanel.querySelector(".hotlike-layout.is-service-maintenance"))
      );
      const primaryCtaHtml = hlAvailable
        ? '<button type="button" class="btn-secondary-glass" data-switch-tab="hotlike"><i class="fa-solid fa-fire"></i> Tạo đơn Tăng Hot</button>'
        : '<button type="button" class="btn-secondary-glass" data-switch-tab="locket"><i class="fa-solid fa-crown"></i> Kích Hoạt Locket Gold</button>';
      container.innerHTML = `
        <div class="empty-state dth-empty-state">
          <i class="fa-solid fa-magnifying-glass-minus text-pink"></i>
          <p>Không tìm thấy đơn hàng nào khớp với "<strong></strong>". Hãy kiểm tra lại mã đơn nhé!</p>
          <div class="dth-empty-actions" style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:12px;">
            ${primaryCtaHtml}
            <button type="button" class="btn-secondary-glass" data-switch-tab="mxh"><i class="fa-solid fa-bolt"></i> Tăng Tương Tác MXH</button>
          </div>
        </div>
      `;
      const strongEl = container.querySelector("strong");
      if (strongEl) strongEl.textContent = q;
    }
  } catch (e) {
    container.innerHTML = `
      <div class="empty-state dth-empty-state">
        <i class="fa-solid fa-wifi text-pink"></i>
        <p class="text-pink">Lỗi tìm kiếm: <span></span></p>
        <button type="button" class="btn-secondary-glass" data-action="retry-lookup" style="margin-top:10px;"><i class="fa-solid fa-rotate-right"></i> Thử lại ngay</button>
      </div>
    `;
    const spanEl = container.querySelector("span");
    if (spanEl) spanEl.textContent = e.message;
  } finally {
    if (skel) {
      skel.hidden = true;
      skel.removeAttribute("aria-busy");
    }
  }
}

async function enableOrderTracking() {
  const input = document.getElementById("lookupInput");
  const orderId = input.value.trim().toUpperCase();
  if (!/^(CART|CS|HL|LK|TT|PR)[A-Z0-9]{4,12}$/i.test(orderId)) {
    showToast("Vui lòng nhập chính xác mã đơn hàng để bật theo dõi.", "error");
    input.focus();
    return;
  }

  try {
    if ("Notification" in window && Notification.permission === "default") {
      await Notification.requestPermission();
    }

    const orders = await fetchOrdersForTracking(orderId);
    if (!orders) {
      showToast("Không tìm thấy đơn hàng với mã này.", "error");
      return;
    }

    startOrderTracking(orderId, orders.status || "PENDING");
    renderLookupResults([orders]);
    showToast("Đã bật theo dõi đơn hàng. Trang cần mở để kiểm tra cập nhật.", "success");
  } catch (e) {
    showToast("Không thể bật theo dõi: " + e.message, "error");
  }
}

function restoreOrderTracking() {
  try {
    const saved = JSON.parse(localStorage.getItem("dthTrackedOrder") || "null");
    if (!saved || typeof saved.orderId !== "string") return;
    if (!/^(CART|CS|HL|LK|TT|PR)[A-Z0-9]{4,12}$/i.test(saved.orderId)) return;

    const lookupInputEl = document.getElementById("lookupInput");
    if (!lookupInputEl) return;
    lookupInputEl.value = saved.orderId;
    startOrderTracking(saved.orderId, saved.status || "");
    pollTrackedOrder();
  } catch (e) {
    console.error("Could not restore order tracking:", e);
  }
}

function isUserRecentlyActive() {
  return (Date.now() - lastUserInteractionAt) <= CLIENT_IDLE_PAUSE_MS;
}
window.isUserRecentlyActive = isUserRecentlyActive;

function markUserInteractionNow() {
  const now = Date.now();
  const wasIdle = (now - lastUserInteractionAt) > CLIENT_IDLE_PAUSE_MS;
  lastUserInteractionAt = now;
  gClientLastActivityAt = now;
  if (gLiveTickerIdlePaused) {
    gLiveTickerIdlePaused = false;
    if (typeof window._dthResumeLiveTicker === "function") {
      try { window._dthResumeLiveTicker(); } catch (_) {}
    }
  }
  if (wasIdle && gClientWakeCallbacks.size > 0) {
    gClientWakeCallbacks.forEach((cb) => {
      try { cb(); } catch (_) {}
    });
  }
}

function ensureClientActivityTracker(onWake) {
  if (!gClientActivityBound) {
    gClientActivityBound = true;
    ["pointerdown", "keydown", "scroll", "touchstart", "input"].forEach((evt) => {
      window.addEventListener(evt, markUserInteractionNow, { passive: true });
    });
  }
  if (typeof onWake === "function") {
    gClientWakeCallbacks.add(onWake);
    if (!window._dthResumeLiveTicker) {
      window._dthResumeLiveTicker = onWake;
    }
  }
}

function getCachedCatalogVersionForKey(verKey, dataKey) {
  try {
    const directVer = String(localStorage.getItem(verKey) || "").trim();
    if (directVer) return directVer;
    const raw = localStorage.getItem(dataKey) || sessionStorage.getItem(dataKey);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && parsed.catalog_version) return String(parsed.catalog_version).trim();
    }
  } catch (_) {}
  return "";
}

function syncLiveCatalogVersion(incomingVersion, configPayload = null) {
  const nextVer = String(incomingVersion || "").trim();
  if (!nextVer) return false;

  const prevKnown = String(gKnownCatalogVersion || "").trim() ||
    (() => {
      try { return String(localStorage.getItem(CATALOG_VERSION_STORAGE_KEY) || "").trim(); } catch (_) { return ""; }
    })();
  const cachedMxhVer = getCachedCatalogVersionForKey(MXH_CACHE_VER_STORAGE_KEY, MXH_CACHE_STORAGE_KEY);
  const cachedPremVer = getCachedCatalogVersionForKey(PREMIUM_CACHE_VER_STORAGE_KEY, PREMIUM_CACHE_STORAGE_KEY);

  const versionChanged = Boolean(
    (prevKnown && prevKnown !== nextVer) ||
    (cachedMxhVer && cachedMxhVer !== nextVer) ||
    (cachedPremVer && cachedPremVer !== nextVer)
  );

  gKnownCatalogVersion = nextVer;
  if (canPersistPassiveStorage()) {
    try {
      localStorage.setItem(CATALOG_VERSION_STORAGE_KEY, nextVer);
    } catch (_) {}
  }

  if (configPayload && typeof configPayload === "object") {
    gConfig = Object.assign({}, gConfig || {}, configPayload);
    if (configPayload.services_enabled && typeof configPayload.services_enabled === "object") {
      window.gServicesEnabled = Object.assign({}, window.gServicesEnabled || {}, configPayload.services_enabled);
    }
    if (configPayload.hotlike_service_status && typeof applyMxhMaintenanceStatus === "function") {
      applyMxhMaintenanceStatus(configPayload.hotlike_service_status);
    }
    if (typeof applyPublicVipMeta === "function") {
      applyPublicVipMeta(configPayload);
    }
  }

  if (!versionChanged) return false;
  if (isCartModalOpen()) { invalidateCartQuote(); renderCartModalBody(); }

  invalidateStoredCatalogCaches();
  if (canPersistPassiveStorage()) {
    try {
      localStorage.setItem(CATALOG_VERSION_STORAGE_KEY, nextVer);
    } catch (_) {}
  }

  if (gTabDataLoaded.mxh || isPanelActive("panel-mxh")) {
    ensureMxhServicesLoaded(true, { preserveUserState: true });
  }
  if (gTabDataLoaded.premium || isPanelActive("panel-premium")) {
    ensurePremiumServicesLoaded(true);
  }
  if (gTabDataLoaded.chungsuc || isPanelActive("panel-chungsuc")) {
    ensureChungSucPackagesLoaded(true);
  }
  return true;
}
window.syncLiveCatalogVersion = syncLiveCatalogVersion;

async function pollLiveCatalogVersion(options = {}) {
  const immediate = Boolean(options && options.immediate);
  if (document.hidden) return false;
  if (!immediate && !isUserRecentlyActive()) return false;
  if (gCatalogPollInFlight) return false;
  const now = Date.now();
  if (!immediate && gCatalogLastPollAt > 0 && (now - gCatalogLastPollAt) < 15000) return false;
  if (immediate && gCatalogLastPollAt > 0 && (now - gCatalogLastPollAt) < 3000) return false;

  gCatalogPollInFlight = true;
  gCatalogLastPollAt = now;
  try {
    if (isPanelActive("panel-mxh")) {
      // The tab itself just downloaded this catalog: the boot check has nothing newer to learn.
      if (gMxhServicesPromise || (!gMxhCatalogLoadError && now - gMxhCatalogFetchedAt < 15000)) return false;
      const beforeLoad = gMxhCatalogLoadSequence;
      const data = await fetchMxhCatalogPayload(false, { credentials: "omit" });
      if (gMxhServicesPromise || beforeLoad !== gMxhCatalogLoadSequence) return false;
      const nextVer = String(data.catalog_version || "").trim();
      const prevKnown = String(gKnownCatalogVersion || "").trim();
      const cachedMxhVer = getCachedCatalogVersionForKey(MXH_CACHE_VER_STORAGE_KEY, MXH_CACHE_STORAGE_KEY);
      const changed = Boolean(nextVer && ((prevKnown && prevKnown !== nextVer) || (cachedMxhVer && cachedMxhVer !== nextVer)));
      if (changed || !gTabDataLoaded.mxh || gMxhCatalogLoadError) {
        applyMxhServicesData(data, { preserveUserState: true });
        if (changed) {
          // Also invalidate other cached tabs when catalog_version bumps
          try {
            localStorage.removeItem(PREMIUM_CACHE_STORAGE_KEY);
            localStorage.removeItem(PREMIUM_CACHE_TS_STORAGE_KEY);
            localStorage.removeItem(PREMIUM_CACHE_VER_STORAGE_KEY);
            sessionStorage.removeItem(PREMIUM_CACHE_STORAGE_KEY);
            sessionStorage.removeItem(PREMIUM_CACHE_TS_STORAGE_KEY);
          } catch (_) {}
        }
      } else if (nextVer) {
        gKnownCatalogVersion = nextVer;
        if (canPersistPassiveStorage()) {
          try { localStorage.setItem(CATALOG_VERSION_STORAGE_KEY, nextVer); } catch (_) {}
        }
      }
      writeStoredCatalogCache(MXH_CACHE_STORAGE_KEY, MXH_CACHE_TS_STORAGE_KEY, MXH_CACHE_VER_STORAGE_KEY, data);
      return changed;
    }

    const res = await fetch("/api/public/config", { credentials: "omit" });
    if (!res || !res.ok) return false;
    const data = await res.json().catch(() => null);
    if (!data || !data.success) return false;
    if (typeof applyPublicVipMeta === "function") {
      const synced = applyPublicVipMeta(data);
      if (!synced && typeof ensurePublicVipMetaLoaded === "function") {
        ensurePublicVipMetaLoaded({ preferTiersEndpoint: true });
      }
    }
    return syncLiveCatalogVersion(data.catalog_version, data);
  } catch (_) {
    return false;
  } finally {
    gCatalogPollInFlight = false;
  }
}
window.pollLiveCatalogVersion = pollLiveCatalogVersion;

function initLiveCatalogSync() {
  if (gCatalogLiveBound) return;
  gCatalogLiveBound = true;

  try {
    gKnownCatalogVersion = String(localStorage.getItem(CATALOG_VERSION_STORAGE_KEY) || gKnownCatalogVersion || "").trim();
  } catch (_) {}

  const clearCatalogTimer = () => {
    if (gCatalogPollTimer) {
      clearTimeout(gCatalogPollTimer);
      gCatalogPollTimer = null;
    }
  };

  const scheduleCatalogPoll = () => {
    clearCatalogTimer();
    if (document.hidden || !isUserRecentlyActive()) return;
    gCatalogPollTimer = setTimeout(() => {
      gCatalogPollTimer = null;
      if (document.hidden || !isUserRecentlyActive()) return;
      pollLiveCatalogVersion({ immediate: false }).finally(() => {
        scheduleCatalogPoll();
      });
    }, CATALOG_POLL_INTERVAL_MS);
  };

  ensureClientActivityTracker(() => {
    if (!document.hidden && !gCatalogPollTimer) {
      scheduleCatalogPoll();
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      clearCatalogTimer();
    } else {
      markUserInteractionNow();
      pollLiveCatalogVersion({ immediate: true }).finally(() => {
        scheduleCatalogPoll();
      });
    }
  });
  window.addEventListener("pagehide", clearCatalogTimer, { passive: true });

  if (!document.hidden) {
    // Boot check against /api/public/config or active MXH endpoint to invalidate stale localStorage immediately
    pollLiveCatalogVersion({ immediate: true }).finally(() => {
      scheduleCatalogPoll();
    });
  }
}

function startOrderTracking(orderId, status) {
  if (gOrderTrackingTimer) clearInterval(gOrderTrackingTimer);
  ensureClientActivityTracker();
  gClientLastActivityAt = Date.now();
  gTrackedOrderId = orderId;
  gTrackedOrderStatus = status;
  gTrackingRequestInFlight = false;
  persistTrackedOrder();
  updateOrderTrackingStatus();
  gOrderTrackingTimer = setInterval(() => {
    if (document.hidden) return;
    if (Date.now() - gClientLastActivityAt > CLIENT_IDLE_PAUSE_MS) return;
    pollTrackedOrder();
  }, status === "PENDING" ? 90000 : 45000);
}

async function fetchOrdersForTracking(orderId) {
  const res = await fetch(`/api/order/lookup?query=${encodeURIComponent(orderId)}`);
  const data = await res.json();
  if (!res.ok) throw new Error(data.msg || "Lỗi tra cứu đơn hàng.");
  if (!data.success || !Array.isArray(data.orders)) return null;
  const target = String(orderId || "").toUpperCase();
  return data.orders.find(order => {
    const oid = String(order.order_id || order.order_code || order.batch_code || "").toUpperCase();
    return oid === target;
  }) || null;
}

async function pollTrackedOrder() {
  if (!gTrackedOrderId || gTrackingRequestInFlight) return;
  gTrackingRequestInFlight = true;
  try {
    const order = await fetchOrdersForTracking(gTrackedOrderId);
    if (!order) return;

    const currentStatus = order.status || "PENDING";
    try { saveRecentOrder(order); } catch (_) {}
    if (gTrackedOrderStatus && currentStatus !== gTrackedOrderStatus) {
      const message = `Đơn ${gTrackedOrderId}: ${currentStatus}`;
      showToast(message, "info");
      if ((currentStatus === "COMPLETED" || currentStatus === "DONE") && typeof triggerLightConfetti === "function") {
        triggerLightConfetti(gTrackedOrderId);
      }
      if ("Notification" in window && Notification.permission === "granted") {
        try {
          new Notification("DTHub - Cập nhật đơn hàng", {
            body: message,
            tag: `dth-order-${gTrackedOrderId}`
          });
        } catch (e) {
          console.error("Could not display order notification:", e);
        }
      }
      renderLookupResults([order]);
    }

    gTrackedOrderStatus = currentStatus;
    persistTrackedOrder();
    updateOrderTrackingStatus();
    if (["COMPLETED", "CANCELED", "CANCELLED", "FAILED"].includes(currentStatus)) {
      clearInterval(gOrderTrackingTimer);
      gOrderTrackingTimer = null;
      try {
        localStorage.removeItem("dthTrackedOrder");
      } catch (e) {
        console.error("Could not clear finished order tracking:", e);
      }
      gTrackedOrderId = "";
      updateOrderTrackingStatus();
    }
  } catch (e) {
    console.error("Order tracking check failed:", e);
  } finally {
    gTrackingRequestInFlight = false;
  }
}

function persistTrackedOrder() {
  try {
    localStorage.setItem("dthTrackedOrder", JSON.stringify({
      orderId: gTrackedOrderId,
      status: gTrackedOrderStatus
    }));
  } catch (e) {
    console.error("Could not save order tracking:", e);
  }
}

function updateOrderTrackingStatus() {
  const statusElem = document.getElementById("order-tracking-status") || document.getElementById("orderTrackingStatus");
  const trackBtn = document.getElementById("btnTrackOrder");
  if (!statusElem || !trackBtn) return;

  if (!gTrackedOrderId) {
    statusElem.textContent = "Nhập mã đơn và bật theo dõi; cần giữ trang này mở để nhận cập nhật.";
    trackBtn.innerHTML = `<i class="fa-regular fa-bell"></i> Theo Dõi Đơn & Bật Thông Báo`;
    return;
  }

  const notificationStatus = "Notification" in window && Notification.permission === "granted"
    ? "Thông báo trình duyệt đã bật."
    : "Thông báo trình duyệt chưa được cấp quyền; vẫn có cập nhật trên trang.";
  statusElem.textContent = `Đang theo dõi ${gTrackedOrderId} • Trạng thái: ${gTrackedOrderStatus || "đang tải"}. Kiểm tra mỗi 30 giây khi trang mở. ${notificationStatus}`;
  trackBtn.innerHTML = `<i class="fa-solid fa-bell"></i> Đang Theo Dõi ${escapeHtmlSafe(gTrackedOrderId)}`;
}

function runOrderLookup(orderId) {
  if (!isPanelActive("panel-lookup") && typeof switchTab === "function") {
    switchTab("lookup");
  }
  const input = document.getElementById("lookupInput");
  if (input) input.value = orderId;
  performLookup();
}

function resolveAbsoluteGiftUrl(rawUrl, fallbackToken = "") {
  const rel = String(rawUrl || (fallbackToken ? `/gift/${fallbackToken}` : "")).trim();
  if (!rel) return "";
  if (/^https?:\/\//i.test(rel)) return rel;
  const origin =
    typeof window !== "undefined" && window.location && window.location.origin
      ? window.location.origin
      : "";
  if (rel.startsWith("/")) return `${origin}${rel}`;
  return origin ? `${origin}/${rel}` : `/${rel}`;
}

function collectOrderGiftEntries(order, fallbackOrder = null, opts = {}) {
  const includeWaiting = Boolean(opts && opts.includeWaiting);
  const seen = new Map();
  const waitingSeen = new Set();
  const entries = [];
  const pushEntry = (rawUrl, rawToken, label, meta = null) => {
    const absUrl = resolveAbsoluteGiftUrl(rawUrl, rawToken);
    if (!absUrl) return;
    const m = meta && typeof meta === "object" ? meta : {};
    const existing = seen.get(absUrl);
    if (existing) {
      if (!existing.label && label) existing.label = String(label || "").trim();
      if (!existing.gift_status && m.gift_status) existing.gift_status = String(m.gift_status).trim();
      if (!existing.gift_claim_status && m.gift_claim_status) existing.gift_claim_status = String(m.gift_claim_status).trim();
      if (!existing.gift_claimed_at && m.gift_claimed_at) existing.gift_claimed_at = String(m.gift_claimed_at).trim();
      if (!existing.order_id && m.order_id) existing.order_id = String(m.order_id).trim();
      return;
    }
    const entry = {
      url: absUrl,
      label: String(label || "").trim(),
      gift_status: String(m.gift_status || "").trim(),
      gift_claim_status: String(m.gift_claim_status || "").trim(),
      gift_claimed_at: String(m.gift_claimed_at || "").trim(),
      order_id: String(m.order_id || "").trim(),
      is_waiting: false,
    };
    seen.set(absUrl, entry);
    entries.push(entry);
  };
  const pushWaitingEntry = (itemObj, idx, fallbackLabel = "") => {
    const oid = String((itemObj && (itemObj.order_id || itemObj.order_code)) || "").trim();
    const dedupKey = oid || `idx_${idx}`;
    if (waitingSeen.has(dedupKey)) return;
    waitingSeen.add(dedupKey);
    const lbl = String(
      (itemObj && (itemObj.package_name || itemObj.service_label || (oid ? `Đơn #${oid}` : ""))) ||
      fallbackLabel ||
      `Quà tặng #${idx + 1}`
    ).trim();
    entries.push({
      url: "",
      label: lbl,
      gift_status: String((itemObj && itemObj.gift_status) || "waiting_payment").trim(),
      gift_claim_status: String((itemObj && itemObj.gift_claim_status) || "WAITING_PAYMENT").trim(),
      gift_claimed_at: "",
      order_id: oid,
      is_waiting: true,
    });
  };
  const scanSource = (src) => {
    if (!src || typeof src !== "object") return;
    const list = Array.isArray(src.items) ? src.items : (Array.isArray(src.orders) ? src.orders : []);
    list.forEach((it, idx) => {
      if (!it || typeof it !== "object") return;
      const lbl = it.package_name || it.service_label || (it.order_id ? `Đơn #${it.order_id}` : `Quà tặng #${idx + 1}`);
      if (it.gift_url || it.gift_token) {
        pushEntry(it.gift_url || "", it.gift_token || "", lbl, it);
      } else if (includeWaiting && it.is_gift) {
        pushWaitingEntry(it, idx, lbl);
      }
    });
    if (Array.isArray(src.gift_urls)) {
      src.gift_urls.forEach((g, idx) => {
        if (typeof g === "string") {
          pushEntry(g, "", src.gift_urls.length > 1 ? `Quà tặng #${idx + 1}` : "");
        } else if (g && typeof g === "object") {
          const lbl = g.package_name || g.title || (g.order_id ? `Đơn #${g.order_id}` : (src.gift_urls.length > 1 ? `Quà tặng #${idx + 1}` : ""));
          pushEntry(g.gift_url || g.url || "", g.gift_token || g.token || "", lbl, g);
        }
      });
    }
    if (src.gift_url || src.gift_token) {
      pushEntry(src.gift_url || "", src.gift_token || "", "", src);
    }
  };
  scanSource(order);
  if (fallbackOrder && fallbackOrder !== order) scanSource(fallbackOrder);
  return entries;
}

function renderGiftLinksBoxHtml(entries, headingText = "Link Quà Tặng Ẩn Danh Đã Sẵn Sàng:") {
  if (!Array.isArray(entries) || entries.length === 0) return "";
  const baseHeading = String(headingText || "Link Quà Tặng 3D:").replace(/:$/, "");
  const title = entries.length > 1
    ? `${baseHeading} (${entries.length} quà):`
    : headingText;
  const rowsHtml = entries.map((entry, idx) => {
    const safeUrl = entry && entry.url ? escapeHtmlSafe(entry.url) : "";
    const gStatus = String((entry && entry.gift_status) || "").trim().toLowerCase();
    const gClaim = String((entry && entry.gift_claim_status) || "").trim().toUpperCase();
    const isClaimed = gStatus === "claimed" || gClaim === "CLAIMED";
    const isWaitingPay = !safeUrl || Boolean(entry && entry.is_waiting) || gStatus === "waiting_payment" || gClaim === "WAITING_PAYMENT";
    let pillHtml = "";
    if (isWaitingPay) {
      pillHtml = `<span class="dth-lookup-gift-pill is-waiting-payment"><i class="fa-solid fa-clock" aria-hidden="true"></i> Chờ thanh toán</span>`;
    } else if (isClaimed) {
      pillHtml = `<span class="dth-lookup-gift-pill is-claimed"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> Đã mở quà</span>`;
    } else if (gStatus === "waiting_claim" || gClaim === "READY") {
      pillHtml = `<span class="dth-lookup-gift-pill is-waiting-claim"><i class="fa-solid fa-gift" aria-hidden="true"></i> Chờ người nhận mở quà</span>`;
    }
    const showLabel = entries.length > 1 || Boolean(entry && entry.label) || Boolean(pillHtml);
    const labelText = (entry && entry.label) ? escapeHtmlSafe(entry.label) : `Quà tặng #${idx + 1}`;
    const headHtml = showLabel
      ? `<div class="dth-pay-gift-item-head"><span>${entries.length > 1 || (entry && entry.label) ? `${idx + 1}. ${labelText}` : ""}</span>${pillHtml}</div>`
      : "";
    if (isWaitingPay) {
      return `
        <div class="dth-pay-gift-item is-waiting">
          ${headHtml}
          <div class="dth-pay-gift-waiting-note"><i class="fa-solid fa-hourglass-half" aria-hidden="true"></i> <span>Link quà tặng sẽ tự động hiển thị tại đây ngay sau khi đơn được xác nhận thanh toán.</span></div>
        </div>
      `;
    }
    const claimedHtml = (isClaimed && entry && entry.gift_claimed_at)
      ? `<div class="dth-lookup-gift-claimed-at"><i class="fa-regular fa-clock" aria-hidden="true"></i> <span>Đã mở quà lúc <strong class="font-mono">${escapeHtmlSafe(entry.gift_claimed_at)}</strong></span></div>`
      : "";
    return `
      <div class="dth-pay-gift-item">
        ${headHtml}
        ${claimedHtml}
        <div class="dth-pay-gift-row">
          <input type="text" class="form-input" value="${safeUrl}" readonly aria-label="Link nhận quà tặng ${idx + 1}">
          <div class="dth-pay-gift-btns">
            <button type="button" class="btn-copy dth-pay-gift-copy-btn" data-copy-text="${safeUrl}" data-copied-label="Đã sao chép!" data-copy-msg="Đã sao chép link quà tặng 3D!"><i class="fa-regular fa-copy" aria-hidden="true"></i> Sao chép link quà</button>
            <a href="${safeUrl}" target="_blank" rel="noopener noreferrer" class="btn-copy dth-pay-gift-open-btn"><i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i> Mở hộp quà</a>
          </div>
        </div>
      </div>
    `;
  }).join("");
  return `
    <div class="dth-pay-gift-box" style="margin-bottom: 14px; text-align: left;">
      <div class="dth-pay-gift-head"><i class="fa-solid fa-gift" aria-hidden="true"></i> <span>${escapeHtmlSafe(title)}</span></div>
      <div style="display: flex; flex-direction: column; gap: 10px;">${rowsHtml}</div>
    </div>
  `;
}

function buildLookupGiftLinkCardHtml(o) {
  if (!o || !o.is_gift || o.is_summary) return "";
  const esc = escapeHtmlSafe;
  const rawGiftUrl = String(o.gift_url || "").trim();
  const safeCandidate = rawGiftUrl ? safeHrefUrl(rawGiftUrl, false) : "#";
  const absGiftUrl = safeCandidate !== "#" ? resolveAbsoluteGiftUrl(safeCandidate) : "";

  if (absGiftUrl) {
    const gStatus = String(o.gift_status || "").trim().toLowerCase();
    const gClaim = String(o.gift_claim_status || "").trim().toUpperCase();
    const isClaimed = gStatus === "claimed" || gClaim === "CLAIMED";
    const pillCls = isClaimed ? "is-claimed" : "is-waiting-claim";
    const pillIcon = isClaimed ? "fa-circle-check" : "fa-gift";
    const pillText = isClaimed ? "Đã mở quà" : "Chờ người nhận mở quà";
    const claimedAtHtml = (isClaimed && o.gift_claimed_at)
      ? `<div class="dth-lookup-gift-claimed-at"><i class="fa-regular fa-clock" aria-hidden="true"></i> <span>Đã mở quà lúc <strong class="font-mono">${esc(o.gift_claimed_at)}</strong></span></div>`
      : "";
    const noteText = isClaimed
      ? "Người nhận đã mở hộp quà 3D này và nhập tài khoản Locket nhận quà."
      : "Hãy gửi link này cho người nhận để họ tự nhập tài khoản Locket và mở hộp quà 3D nhé.";
    const safeEscUrl = esc(absGiftUrl);
    return `
      <div class="dth-lookup-gift-card${isClaimed ? " is-claimed" : ""}">
        <div class="dth-lookup-gift-head">
          <div class="dth-lookup-gift-title">
            <i class="fa-solid fa-gift" aria-hidden="true"></i>
            <span>Link Quà Tặng 3D</span>
          </div>
          <span class="dth-lookup-gift-pill ${pillCls}"><i class="fa-solid ${pillIcon}" aria-hidden="true"></i> ${pillText}</span>
        </div>
        ${claimedAtHtml}
        <div class="dth-lookup-gift-url">${safeEscUrl}</div>
        <div class="dth-lookup-gift-actions">
          <button type="button" class="btn-copy dth-lookup-gift-copy-btn" data-copy-text="${safeEscUrl}" data-copied-label="Đã sao chép!" data-copy-msg="Đã sao chép link quà tặng 3D!">
            <i class="fa-regular fa-copy" aria-hidden="true"></i>
            <span>Sao chép link quà</span>
          </button>
          <a href="${safeEscUrl}" target="_blank" rel="noopener noreferrer" class="dth-lookup-gift-open-btn">
            <i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i>
            <span>Mở hộp quà</span>
          </a>
        </div>
        <p class="dth-lookup-gift-note">${noteText}</p>
      </div>
    `;
  }

  return `
    <div class="dth-lookup-gift-card is-waiting">
      <div class="dth-lookup-gift-head">
        <div class="dth-lookup-gift-title">
          <i class="fa-solid fa-gift" aria-hidden="true"></i>
          <span>Link Quà Tặng 3D</span>
        </div>
        <span class="dth-lookup-gift-pill is-waiting-payment"><i class="fa-solid fa-clock" aria-hidden="true"></i> Chờ thanh toán</span>
      </div>
      <div class="dth-lookup-gift-waiting-note">
        <i class="fa-solid fa-hourglass-half" aria-hidden="true"></i>
        <span>Link quà tặng sẽ tự động hiển thị tại đây ngay sau khi đơn được xác nhận thanh toán.</span>
      </div>
    </div>
  `;
}

function extractTokenFromUrl(rawUrl) {
  const s = String(rawUrl || "").trim();
  if (!s) return "";
  try {
    const u = new URL(s, window.location.origin || "https://dth206.vercel.app");
    return String(u.searchParams.get("token") || "").trim();
  } catch (_) {
    const m = s.match(/[?&]token=([^&#]+)/i);
    return m ? decodeURIComponent(m[1]) : "";
  }
}

function buildLocketVipBoxHtml(o, customTitle = "") {
  const lv = o && o.locket_vip && typeof o.locket_vip === "object" ? o.locket_vip : {};
  const showVip = Boolean(o && (o.show_locket_vip_config === true || lv.show_locket_vip_config === true));
  if (!showVip) return "";
  const cleanUser = (o.username || lv.username || o.target || "").replace(/[^a-zA-Z0-9_.-]/g, "") || "VIP";
  const moduleUrl = o.signed_module_url || o.module_link || o.module_url || lv.signed_module_url || lv.module_link || lv.module_url || "";
  const shadowScheme = safeHrefUrl(
    o.shadowrocket_install_url ||
      o.shadowrocket_url ||
      lv.shadowrocket_install_url ||
      lv.shadowrocket_url ||
      (moduleUrl ? `shadowrocket://install?module=${encodeURIComponent(moduleUrl)}` : "#"),
    true
  );
  const dnsDownloadHref = safeHrefUrl(
    o.signed_config_url ||
      o.dns_link ||
      o.dns_url ||
      lv.signed_config_url ||
      lv.dns_link ||
      lv.dns_url ||
      `/download-config?u=${encodeURIComponent(cleanUser)}&order_id=${encodeURIComponent(o.order_id || "")}`,
    false
  );
  const videoToken =
    o.token ||
    o.video_token ||
    lv.token ||
    lv.video_token ||
    extractTokenFromUrl(
      o.video_url ||
        o.signed_video_url ||
        lv.video_url ||
        lv.signed_video_url ||
        o.signed_config_url ||
        o.dns_link ||
        o.dns_url ||
        moduleUrl
    ) ||
    "";
  const heading = customTitle || `CẤU HÌNH & MODULE SHADOWROCKET GIỮ GOLD VIP (iOS)${cleanUser !== "VIP" ? ` — @${cleanUser}` : ""}`;
  return `
    <div class="vip-gold-box" style="margin-top: 12px;">
      <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; flex-wrap: wrap; gap: 8px;">
        <div style="font-weight: 800; font-size: 0.92rem; color: var(--text-tint-blue); display: flex; align-items: center; gap: 8px;">
          <i class="fa-solid fa-crown text-blue"></i> ${escapeHtmlSafe(heading)}
        </div>
        <span style="font-size: 0.75rem; background: var(--bg-tint-emerald); color: var(--text-tint-emerald); border: 1px solid var(--border-tint-emerald); padding: 3px 10px; border-radius: 20px; font-weight: 700;">
          <i class="fa-solid fa-circle-check"></i> ĐÃ KÍCH HOẠT
        </span>
      </div>
      <p style="font-size: 0.85rem; color: var(--text-secondary); margin-bottom: 12px; line-height: 1.5;">
        Đơn hàng Locket Gold đã kích hoạt thành công! Cài đặt ngay Module Shadowrocket All-in-One độc quyền (dth.sgmodule) để mở khóa Gold vĩnh viễn, video dài 60s và khung Widget VIP:
      </p>
      <div style="display: flex; flex-direction: column; gap: 10px;">
        <a href="https://ig.me/m/dth206._?text=T%E1%BA%A3i%20shadowrocket" target="_blank" rel="noopener noreferrer" class="vip-dl-btn btn-ig-shadowrocket" onclick="handleIgShadowrocketClick()">
          <span style="display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1;">
            <i class="fa-brands fa-instagram" style="font-size: 1.25rem; flex-shrink: 0;"></i>
            <span>Nhắn "Tải shadowrocket" tới IG @dth206._ nhận ID Apple</span>
          </span>
          <i class="fa-solid fa-arrow-up-right-from-square" style="flex-shrink: 0;"></i>
        </a>

        <a href="${escapeHtmlSafe(shadowScheme)}" class="vip-dl-btn btn-vip-module" style="background: linear-gradient(135deg, #0284c7 0%, #0369a1 100%); color: #fff;">
          <span style="display: flex; align-items: center; gap: 10px;">
            <i class="fa-solid fa-bolt text-warning" style="font-size: 1.25rem;"></i>
            <span>Cài Trực Tiếp Vào Shadowrocket (Module dth.sgmodule)</span>
          </span>
          <i class="fa-solid fa-arrow-up-right-from-square"></i>
        </a>

        <button type="button" class="vip-dl-btn btn-vip-copy" data-copy-text="${escapeHtmlSafe(moduleUrl)}" data-copy-msg="Đã sao chép link module Shadowrocket!" style="background: linear-gradient(135deg, #059669 0%, #047857 100%) !important; color: #ffffff !important; border: none !important; cursor: pointer; box-shadow: 0 4px 14px rgba(5, 150, 105, 0.35) !important;">
          <span style="display: flex; align-items: center; gap: 10px; color: #ffffff !important;">
            <i class="fa-regular fa-copy" style="font-size: 1.25rem; color: #ffffff !important;"></i>
            <span style="color: #ffffff !important; font-weight: 700;">Sao Chép Link Module: <strong style="color: #a7f3d0 !important;">dth.sgmodule</strong></span>
          </span>
          <i class="fa-solid fa-clone" style="color: #a7f3d0 !important;"></i>
        </button>

        <a href="${escapeHtmlSafe(dnsDownloadHref)}" class="vip-dl-btn btn-vip-gold">
          <span style="display: flex; align-items: center; gap: 10px;">
            <i class="fa-brands fa-apple" style="font-size: 1.3rem;"></i>
            <span>Tải File DNS Profile: LocketGold_${escapeHtmlSafe(cleanUser)}.mobileconfig</span>
          </span>
          <i class="fa-solid fa-arrow-down"></i>
        </a>

        <button type="button" class="btn-vip-video" data-video-order-id="${escapeHtmlSafe(o.order_id || "")}" data-video-token="${escapeHtmlSafe(videoToken)}">
          <i class="fa-solid fa-circle-play text-blue"></i> Xem Video Hướng Dẫn Cài Shadowrocket &amp; DNS (30 Giây)
        </button>

        <div style="margin-top: 10px; text-align: center; padding: 10px 14px; background: var(--bg-tint-gold); border-radius: 8px; border: 1px dashed var(--border-tint-gold);">
          <a href="https://locket.cam/dth206" target="_blank" rel="noopener noreferrer" style="color: var(--text-tint-gold); font-weight: 700; text-decoration: none; font-size: 0.88rem; display: inline-flex; align-items: center; gap: 6px;">
            <i class="fa-solid fa-heart" style="color: #ff3366; animation: heartbeat 1.5s infinite; display: inline-block;"></i>
            <span>💛 Nhấn vào đây để kết bạn Locket cùng chủ shop nha: <strong>locket.cam/dth206</strong></span>
          </a>
        </div>
      </div>
    </div>
  `;
}

function truncateDisplayTarget(rawText, maxLen = 50) {
  const s = String(rawText ?? "").trim();
  if (!s) return "";
  let display = s;
  if (/^https?:\/\//i.test(display)) {
    display = display.replace(/^https?:\/\/(?:www\.)?/i, "");
  }
  if (display.length <= maxLen) return display;
  const cut = Math.max(12, maxLen - 3);
  return display.slice(0, cut).replace(/[/?&#]+$/, "") + "...";
}

function isOrderSystemDispatching(o) {
  if (!o || o.needs_customer_update) return false;
  const st = String(o.status || "").trim().toUpperCase();
  if (["CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED", "COMPLETED", "DONE", "SUCCESS"].includes(st)) {
    return false;
  }
  if (o.is_system_dispatching === true || String(o.display_status || "").toUpperCase() === "DISPATCHING") {
    return true;
  }
  const pst = String(o.partner_status || "").trim().toUpperCase();
  return ["DISPATCHING", "COORDINATING", "PAID_PENDING", "MANUAL_REVIEW"].includes(st) || ["DISPATCHING", "COORDINATING", "FAILED", "ERROR", "MANUAL_REVIEW"].includes(pst);
}

function stripLeadingStatusIcon(rawText) {
  return String(rawText ?? "").replace(/^[\s\u23F3\u231B\u2705\u2699\uFE0F\u274C\u26A0]+/gu, "").trim();
}

function resolveLookupTrackingState(o) {
  const st = String((o && o.status) || "PENDING").trim().toUpperCase();
  const pst = String((o && o.partner_status) || "").trim().toUpperCase();
  const oid = String((o && (o.order_id || o.order_code)) || "").trim().toUpperCase();
  const stype = String((o && o.service_type) || "").trim().toLowerCase();
  const isBuff = (o && typeof o.is_buff_order === "boolean")
    ? o.is_buff_order
    : (["mxh", "hotlike", "chungsuc"].includes(stype) || (!stype && /^(TT|HL|CS)/.test(oid)));
  const isGiftWait = Boolean(
    (o && o.is_gift_waiting_claim && String(o.gift_claim_status || "").toUpperCase() === "READY") ||
    st === "WAITING_GIFT_CLAIM"
  );
  const isCompleted = ["COMPLETED", "DONE", "SUCCESS"].includes(st) && !isGiftWait;
  const isNegative = Boolean(o && o.is_terminal_negative) || ["CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED"].includes(st);

  const qty = Math.max(0, Number((o && (o.quantity ?? o.turns)) || 0) || 0);
  const delivRaw = Math.max(0, Number((o && (o.actual_delivered ?? o.delivered)) || 0) || 0);
  let actualRemains = 0;
  let actualDelivered = delivRaw;
  let buffPct = 0;

  if (isCompleted && qty > 0) {
    actualDelivered = Math.max(delivRaw, qty);
    actualRemains = 0;
    buffPct = 100;
  } else if (isCompleted) {
    actualRemains = 0;
    buffPct = 100;
  } else if (qty > 0) {
    if (o && o.actual_remains != null) {
      actualRemains = Math.max(0, Math.min(qty, Number(o.actual_remains) || 0));
      actualDelivered = Math.max(delivRaw, qty - actualRemains);
    } else if (o && o.remains != null) {
      actualRemains = Math.max(0, Math.min(qty, Number(o.remains) || 0));
      actualDelivered = Math.max(delivRaw, qty - actualRemains);
    } else {
      actualDelivered = Math.min(qty, delivRaw);
      actualRemains = Math.max(0, qty - actualDelivered);
    }
    buffPct = isNegative ? 0 : Math.max(0, Math.min(99, Math.round((actualDelivered * 100) / qty)));
  }

  let pct = 50;
  let step = 2;
  if (o && typeof o.progress_percent === "number" && Number.isFinite(o.progress_percent) && typeof o.pipeline_step === "number") {
    pct = isCompleted ? 100 : (isNegative ? 0 : Math.max(0, Math.min(99, Math.round(o.progress_percent))));
    step = isCompleted ? 4 : (isNegative ? 0 : Number(o.pipeline_step));
  } else if (isCompleted) {
    pct = 100;
    step = 4;
  } else if (isNegative) {
    pct = 0;
    step = 0;
  } else if (["PENDING", "UNPAID", "WAITING_PAYMENT", "PARTIAL_PAID"].includes(st)) {
    pct = 25;
    step = 1;
  } else if (isGiftWait) {
    pct = 50;
    step = 3;
  } else if (
    ["COORDINATING", "PAID_PENDING", "PROCESSING", "IN_PROGRESS", "RUNNING", "PARTIAL", "DISPATCHING", "MANUAL_REVIEW"].includes(st) ||
    ["COORDINATING", "DISPATCHING", "PROCESSING", "IN_PROGRESS", "RUNNING", "PARTIAL", "FAILED", "ERROR", "MANUAL_REVIEW"].includes(pst) ||
    isOrderSystemDispatching(o)
  ) {
    step = 3;
    pct = isBuff ? buffPct : 75;
  } else if (st === "PAID") {
    pct = 50;
    step = 2;
  } else {
    pct = 50;
    step = 2;
  }

  return { isCompleted, isNegative, isBuff, isGiftWait, qty, actualDelivered, actualRemains, buffPct, pct, step };
}

function sanitizeClientDisplayNote(rawNote) {
  const fallback = "Hệ thống đã tiếp nhận thanh toán và đang điều phối xử lý ưu tiên cho đơn hàng của bạn.";
  const s = String(rawNote ?? "").trim();
  if (!s) return fallback;
  const leakRe = /https?:\/\/|httpsconnectionpool|read\s+timed\s+out|connect\s*timeout|connection\s*error|jsondecodeerror|traceback|not\s+enough\s+balance|insufficient|không\s+đủ\s+số\s+dư|hết\s+xu|thiếu\s+[\d.,]+\s*xu|\bhttp\s*(?:[45]\d\d|n\/a)\b|\/api\/batches|\/api\/v2|followhot|postlike/i;
  return leakRe.test(s) ? fallback : s;
}

function registerLookupOrderInStore(obj, prefix = "lk") {
  if (!(window._dthLookupOrderStore instanceof Map)) {
    window._dthLookupOrderStore = new Map();
  }
  const key = `${prefix}_${++gLookupOrderStoreSeq}`;
  window._dthLookupOrderStore.set(key, obj);
  return key;
}

function clearLookupOrderStorePrefix(prefix) {
  if (!(window._dthLookupOrderStore instanceof Map) || !prefix) return;
  const p = `${prefix}_`;
  for (const k of Array.from(window._dthLookupOrderStore.keys())) {
    if (String(k).startsWith(p)) {
      window._dthLookupOrderStore.delete(k);
    }
  }
}

function buildFullLookupOrderCardElement(o, opts = {}) {
  if (!o || typeof o !== "object") return null;
  const storePrefix = String(opts.storePrefix || "lk");
  const registerLookupOrder = (obj) => registerLookupOrderInStore(obj, storePrefix);
  const esc = escapeHtmlSafe;

  const card = document.createElement("div");
  const isCartBatch = Boolean(
    o.is_cart_batch ||
    o.service_type === "cart" ||
    (o.order_id && String(o.order_id).toUpperCase().startsWith("CART") && !String(o.order_id).includes("-"))
  );

  if (isCartBatch) {
    card.className = "lookup-order-card lookup-batch-card";
    const batchCode = String(o.batch_code || o.order_id || o.order_code || "").toUpperCase();
    card.setAttribute("data-order-id", batchCode);
    const st = String(o.status || "PENDING").toUpperCase();
    const childItems = Array.isArray(o.items) ? o.items : (Array.isArray(o.orders) ? o.orders : []);
    const batchDispatching = isOrderSystemDispatching(o) || (
      st === "MANUAL_REVIEW" && !childItems.some(it => it && it.needs_customer_update)
    );
    const isBatchCompleted = st === "COMPLETED" || st === "DONE" || st === "SUCCESS";
    let statusHtml = `<span class="status-pill pending"><i class="fa-solid fa-clock"></i> Chờ Thanh Toán</span>`;
    if (isBatchCompleted) {
      statusHtml = `<span class="status-pill completed"><i class="fa-solid fa-circle-check"></i> Hoàn Thành</span>`;
    } else if (st === "WAITING_GIFT_CLAIM") {
      statusHtml = `<span class="status-pill pending"><i class="fa-solid fa-gift"></i> Chờ Mở Quà</span>`;
    } else if (st === "CANCELLED" || st === "CANCELED") {
      statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-ban"></i> Đã Hủy</span>`;
    } else if (st === "REFUNDED") {
      statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-rotate-left"></i> Đã Hoàn Tiền</span>`;
    } else if (st === "FAILED") {
      statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-triangle-exclamation"></i> ${childItems.some(it => it && it.needs_customer_update) ? "Cần Cập Nhật Link/Mã" : "Thất Bại"}</span>`;
    } else if (st === "EXPIRED") {
      statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-hourglass-end"></i> Hết Hạn</span>`;
    } else if (batchDispatching) {
      statusHtml = `<span class="status-pill dispatching"><i class="fa-solid fa-hourglass-half"></i> Đang Điều Phối Xử Lý</span>`;
    } else if (st === "PROCESSING" || st === "IN_PROGRESS" || st === "RUNNING" || st === "PARTIAL" || st === "PAID") {
      statusHtml = `<span class="status-pill processing"><i class="fa-solid fa-arrows-rotate fa-spin"></i> Đang Xử Lý</span>`;
    }

    const renderedLocketVipUsers = new Set();
    let batchLocketVipBoxesHtml = "";

    const itemsHtml = childItems.map((it, idx) => {
      const cSt = String(it.status || st || "PENDING").toUpperCase();
      const itemDispatching = isOrderSystemDispatching(it);
      const isChildGiftWaiting = Boolean((it.is_gift_waiting_claim && String(it.gift_claim_status || "").toUpperCase() === "READY") || cSt === "WAITING_GIFT_CLAIM");
      const cBadge = (cSt === "COMPLETED" || cSt === "DONE" || cSt === "SUCCESS")
        ? `<span class="status-pill completed"><i class="fa-solid fa-circle-check"></i> Hoàn Thành</span>`
        : isChildGiftWaiting
          ? `<span class="status-pill pending"><i class="fa-solid fa-gift"></i> Chờ Mở Quà</span>`
          : (cSt === "CANCELLED" || cSt === "CANCELED")
            ? `<span class="status-pill failed"><i class="fa-solid fa-ban"></i> Đã Hủy</span>`
            : cSt === "REFUNDED"
              ? `<span class="status-pill failed"><i class="fa-solid fa-rotate-left"></i> Đã Hoàn Tiền</span>`
              : cSt === "FAILED"
                ? `<span class="status-pill failed"><i class="fa-solid fa-triangle-exclamation"></i> ${it.needs_customer_update ? "Cần Cập Nhật" : "Thất Bại"}</span>`
                : cSt === "EXPIRED"
                  ? `<span class="status-pill failed"><i class="fa-solid fa-hourglass-end"></i> Hết Hạn</span>`
                  : itemDispatching
                    ? `<span class="status-pill dispatching"><i class="fa-solid fa-hourglass-half"></i> Đang Điều Phối Xử Lý</span>`
                    : (cSt === "PROCESSING" || cSt === "IN_PROGRESS" || cSt === "RUNNING" || cSt === "PARTIAL" || cSt === "PAID")
                      ? `<span class="status-pill processing"><i class="fa-solid fa-arrows-rotate fa-spin"></i> Đang Xử Lý</span>`
                      : (cSt === "PENDING" || cSt === "UNPAID" || cSt === "WAITING_PAYMENT" || cSt === "PARTIAL_PAID")
                        ? `<span class="status-pill pending"><i class="fa-solid fa-clock"></i> Chờ Thanh Toán</span>`
                        : `<span class="status-pill pending"><i class="fa-solid fa-circle-info"></i> ${esc(cSt)}</span>`;
      const rawTargetText = String(it.target || it.uid || it.username || it.link || it.code || "").trim();
      const targetText = /^@?GIFT_PENDING$/i.test(rawTargetText) ? "" : rawTargetText;
      const targetDisplay = truncateDisplayTarget(targetText, 50);
      const realItemAmt = Number(it.item_amount || 0) || (Number(it.amount || 0) + Number(it.voucher_discount || 0));
      const itemPrice = realItemAmt > 0
        ? (it.item_amount_formatted || (realItemAmt.toLocaleString("vi-VN") + "đ"))
        : (it.amount_formatted || (it.amount != null ? Number(it.amount).toLocaleString("vi-VN") + "đ" : ""));
      const voucherSub = Number(it.voucher_discount || 0) > 0
        ? ` <span style="font-size:0.74rem;color:var(--text-tint-emerald);font-weight:700;">(Voucher -${Number(it.voucher_discount).toLocaleString("vi-VN")}đ)</span>`
        : "";
      let itemNoteHtml = "";
      if (itemDispatching) {
        const cleanMsg = sanitizeClientDisplayNote(it.note || it.error_msg);
        itemNoteHtml = `<div class="lookup-dispatching-note"><i class="fa-solid fa-circle-info"></i> ${esc(cleanMsg)}</div>`;
      } else if (it.needs_customer_update && (it.customer_error_msg || it.note)) {
        const safeCustMsg = sanitizeClientDisplayNote(it.customer_error_msg || it.note);
        itemNoteHtml = `<div style="margin-top:6px;padding:6px 10px;border-radius:8px;background:var(--bg-tint-gold);border:1px solid var(--border-tint-gold);color:var(--text-tint-gold);font-size:0.78rem;font-weight:600;"><i class="fa-solid fa-triangle-exclamation"></i> ${esc(safeCustMsg)}</div>`;
      }

      if (it.show_locket_vip_config === true && (cSt === "COMPLETED" || cSt === "DONE" || cSt === "PAID" || cSt === "PROCESSING")) {
        const uKey = String(it.username || it.target || it.order_id || idx).trim().toLowerCase();
        if (!renderedLocketVipUsers.has(uKey)) {
          renderedLocketVipUsers.add(uKey);
          batchLocketVipBoxesHtml += buildLocketVipBoxHtml(it);
        }
      }

      const childStoreKey = registerLookupOrder({
        ...it,
        zalo: it.zalo || o.zalo || "",
        target: targetText || it.target || "",
      });
      const childCanReorder = ["hotlike", "chungsuc", "locket", "mxh", "premium"].includes(
        String(it.service_type || "").trim().toLowerCase()
      );
      const childReorderBtn = childCanReorder
        ? `<button type="button" class="btn-reorder-mini" data-reorder-item="${esc(childStoreKey)}" title="Đặt lại món này trong 1 chạm"><i class="fa-solid fa-cart-shopping"></i> Đặt lại</button>`
        : "";

      return `
        <div class="lookup-batch-item">
          <div class="lookup-batch-item-main">
            <div class="lookup-batch-item-title">${idx + 1}. ${esc(it.package_name || it.service_label || it.service_type || "Dịch vụ")}</div>
            <div class="lookup-batch-item-meta">
              <code>${esc(it.order_id || `${batchCode}-${idx + 1}`)}</code>
              ${targetText ? ` • <span class="lookup-batch-item-target" title="${esc(targetText)}">${esc(targetDisplay)}</span>` : ""}
              ${itemPrice ? ` • <strong class="text-gold">${esc(itemPrice)}</strong>${voucherSub}` : ""}
            </div>
            ${itemNoteHtml}
          </div>
          <div class="lookup-batch-item-status">${cBadge}${childReorderBtn}</div>
        </div>
      `;
    }).join("");

    const batchStoreKey = registerLookupOrder({ ...o, items: childItems });
    const batchReorderBtnHtml = childItems.length > 0 ? `
      <button type="button" class="btn-reorder-order" data-reorder-batch="${esc(batchStoreKey)}">
        <i class="fa-solid fa-cart-shopping"></i> Đặt Lại Cả Giỏ (${childItems.length} món)
      </button>
    ` : "";

    const batchModalPayload = {
      ...o,
      order_id: batchCode,
      order_code: batchCode,
      batch_code: batchCode,
      is_cart_batch: true,
      items: childItems,
      content: o.content || batchCode,
      service_name: `Giỏ Hàng Gộp (${childItems.length || o.item_count || 0} món)`
    };
    const batchPayStoreKey = registerLookupOrder(batchModalPayload);
    const reopenQrBtnHtml = (st === "PENDING" && o.qr_url) ? `
      <button type="button" class="btn-primary-gradient" style="padding: 9px 18px; font-size: 0.88rem; width: auto;" data-open-pay-key="${esc(batchPayStoreKey)}">
        <i class="fa-solid fa-qrcode"></i> Mở Lại Mã VietQR Giỏ Hàng
      </button>
    ` : "";

    const batchCreatedAt = o.created_at || o.created_time || "";
    const batchZalo = o.zalo || o.zalo_masked || "";
    const batchGiftBannerHtml = renderGiftLinksBoxHtml(
      collectOrderGiftEntries({ ...o, items: childItems }, null, { includeWaiting: true }),
      "Link Quà Tặng 3D:"
    );
    const totalAmtNum = o.amount != null ? Number(o.amount) : null;
    const totalFormatted = totalAmtNum != null
      ? formatDthPrice(totalAmtNum)
      : (o.amount_formatted || "0đ");
    const batchReceiptBtnHtml = isBatchCompleted ? `
      <button type="button" class="btn-reorder-order btn-view-receipt" data-open-receipt="${esc(batchStoreKey)}" style="background:var(--bg-tint-blue);color:var(--text-tint-blue);border-color:var(--border-tint-blue);">
        🧾 Xem Biên Lai
      </button>
    ` : "";
    const batchTicketBtnHtml = (!o.is_summary && batchCode) ? `
      <button type="button" class="btn-reorder-order" data-open-support-ticket="${esc(batchCode)}" data-ticket-zalo="${esc(String(o.zalo || ""))}">
        📩 Tạo Ticket Hỗ Trợ / Bảo Hành
      </button>
    ` : "";
    const batchReviewBtnHtml = (!o.is_summary && batchCode && (isBatchCompleted || o.can_review === true)) ? `
      <a href="${esc(o.review_url || `/danh-gia?order=${encodeURIComponent(batchCode)}`)}" class="btn-reorder-order" style="text-decoration:none;background:var(--bg-tint-gold);color:var(--text-tint-gold);border-color:var(--border-tint-gold);">
        ⭐ Đánh giá nhận Voucher 3%–5%
      </a>
    ` : "";
    card.innerHTML = `
      <div class="lookup-card-header">
        <div>
          <span class="lookup-batch-badge"><i class="fa-solid fa-box-open"></i> Giỏ Hàng Gộp</span>
          <span class="lookup-oid">#${esc(batchCode)}</span>
          ${batchCreatedAt ? `<span class="lookup-date">• ${esc(batchCreatedAt)}</span>` : ""}
        </div>
        ${statusHtml}
      </div>
      <div class="lookup-card-body">
        <div class="lookup-row"><span>Loại đơn:</span> <strong>Giỏ Hàng Gộp #${esc(batchCode)} (${childItems.length || o.item_count || 0} món)</strong></div>
        <div class="lookup-row"><span>Tổng thanh toán:</span> <strong class="text-gold" ${totalAmtNum != null ? `data-vnd="${totalAmtNum}"` : ""}>${esc(totalFormatted)}</strong></div>
        ${batchZalo ? `<div class="lookup-row"><span>Zalo:</span> <code>${esc(batchZalo)}</code></div>` : ""}
        ${typeof buildVoucherReceiptBannerHtml === "function" ? buildVoucherReceiptBannerHtml(o, { isPublicLookup: true }) : ""}
        ${batchGiftBannerHtml}
        ${itemsHtml ? `<div class="lookup-batch-items">${itemsHtml}</div>` : ""}
        ${batchLocketVipBoxesHtml}
      </div>
      ${(reopenQrBtnHtml || batchReceiptBtnHtml || batchReorderBtnHtml || batchTicketBtnHtml || batchReviewBtnHtml) ? `<div class="lookup-card-footer">${reopenQrBtnHtml}${batchReceiptBtnHtml}${batchReorderBtnHtml}${batchTicketBtnHtml}${batchReviewBtnHtml}</div>` : ""}
    `;
    return card;
  }

  card.className = "lookup-order-card";
  const singleOrderCode = String(o.order_code || o.order_id || "").trim();
  card.setAttribute("data-order-id", singleOrderCode);

  let statusHtml = "";
  const st = String(o.status || "PENDING").toUpperCase();
  const isCompletedOrder = st === "COMPLETED" || st === "DONE" || st === "SUCCESS";
  const showLocketVip =
    o.show_locket_vip_config === true ||
    Boolean(o.locket_vip && o.locket_vip.show_locket_vip_config === true);
  const isHotlikeOrder = o.service_type === "hotlike" || o.service_type === "chungsuc";
  const isLocket = o.service_type === "locket";
  const isPremium = o.service_type === "premium" || (o.order_id && String(o.order_id).startsWith("PR"));

  const singleDispatching = isOrderSystemDispatching(o);
  const isGiftReadyWaiting = Boolean(
    (o.is_gift_waiting_claim && String(o.gift_claim_status || "").trim().toUpperCase() === "READY") ||
    st === "WAITING_GIFT_CLAIM"
  );
  if (o.needs_customer_update) {
    statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-triangle-exclamation"></i> Cần Đổi ${o.customer_update_type === 'code' ? 'Mã' : 'Link'} Mới</span>`;
  } else if (isCompletedOrder) {
    statusHtml = `<span class="status-pill completed"><i class="fa-solid fa-circle-check"></i> Hoàn Thành</span>`;
  } else if (isGiftReadyWaiting) {
    statusHtml = `<span class="status-pill pending"><i class="fa-solid fa-gift"></i> Chờ Mở Quà</span>`;
  } else if (st === "CANCELLED" || st === "CANCELED") {
    statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-ban"></i> Đã Hủy</span>`;
  } else if (st === "REFUNDED") {
    statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-rotate-left"></i> Đã Hoàn Tiền</span>`;
  } else if (st === "FAILED") {
    statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-triangle-exclamation"></i> Thất Bại</span>`;
  } else if (st === "EXPIRED") {
    statusHtml = `<span class="status-pill failed"><i class="fa-solid fa-hourglass-end"></i> Hết Hạn</span>`;
  } else if (singleDispatching) {
    statusHtml = `<span class="status-pill dispatching"><i class="fa-solid fa-hourglass-half"></i> Đang Điều Phối Xử Lý</span>`;
  } else if (st === "PROCESSING" || st === "IN_PROGRESS" || st === "RUNNING" || st === "PARTIAL") {
    statusHtml = `<span class="status-pill processing"><i class="fa-solid fa-arrows-rotate fa-spin"></i> Đang Xử Lý</span>`;
  } else if (st === "PAID") {
    statusHtml = `<span class="status-pill processing"><i class="fa-solid fa-clock"></i> Đã Thanh Toán</span>`;
  } else if (st === "PENDING" || st === "UNPAID" || st === "WAITING_PAYMENT" || st === "PARTIAL_PAID") {
    statusHtml = `<span class="status-pill pending"><i class="fa-solid fa-clock"></i> Chờ Thanh Toán</span>`;
  } else {
    statusHtml = `<span class="status-pill pending"><i class="fa-solid fa-circle-info"></i> ${esc(stripLeadingStatusIcon(o.status_text) || st)}</span>`;
  }

  const singleStoreKey = registerLookupOrder(o);
  const payBtnHtml = (st === "PENDING") ? `
    <button type="button" class="btn-primary-gradient" style="padding: 8px 18px; font-size: 0.88rem; width: auto;" data-open-pay-key="${esc(singleStoreKey)}">
      <i class="fa-solid fa-qrcode"></i> Thanh Toán Ngay
    </button>
  ` : "";

  // VIP Delivery box for Premium
  let vipPremiumHtml = "";
  if (isCompletedOrder && isPremium) {
    const plat = (o.platform || "").toLowerCase();
    let guideStep = "";
    if (plat === "youtube") {
      guideStep = "Mở hòm thư <strong>Gmail</strong> của bạn ➔ Tìm email từ Google Family / YouTube ➔ Bấm <strong>Chấp nhận lời mời</strong> là YouTube Premium được kích hoạt thành công!";
    } else if (plat === "spotify") {
      guideStep = "Kiểm tra hòm thư email để chấp nhận lời mời Family hoặc đăng nhập vào app Spotify để tận hưởng trọn vẹn chất lượng âm thanh 320kbps không quảng cáo!";
    } else {
      guideStep = "Mở app <strong>Netflix</strong> trên TV, Điện thoại hoặc Web ➔ Đăng nhập bằng thông tin tài khoản bên dưới, chọn đúng Profile và nhập Mã PIN riêng của bạn để xem phim 4K UHD!";
    }

    const deliveryElId = "premDelivery_" + String(o.order_id || "item").replace(/[^a-zA-Z0-9_-]/g, "");
    const safeDeliveryHtml = o.delivery_info ? esc(o.delivery_info) : "";
    const deliveryBox = o.delivery_info ? `
      <div style="margin-top: 10px; background: var(--bg-surface-2); border: 1px solid var(--border-subtle); border-radius: 10px; padding: 12px 14px;">
        <div style="font-weight: 800; font-size: 0.88rem; color: var(--text-tint-gold); margin-bottom: 6px; display: flex; align-items: center; justify-content: space-between;">
          <span><i class="fa-solid fa-key text-gold"></i> THÔNG TIN BÀN GIAO TÀI KHOẢN:</span>
          <button type="button" class="btn-copy" data-copy-el="${esc(deliveryElId)}" data-copy-msg="Đã sao chép thông tin tài khoản!"><i class="fa-regular fa-copy"></i> Sao chép</button>
        </div>
        <div id="${esc(deliveryElId)}" style="font-family: monospace; font-size: 0.9rem; color: var(--text-primary); white-space: pre-wrap; word-break: break-all; background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold); padding: 10px; border-radius: 6px;">${safeDeliveryHtml}</div>
      </div>
    ` : `
      <div style="margin-top: 10px; padding: 10px 12px; background: var(--bg-tint-emerald); border: 1px solid var(--border-tint-emerald); border-radius: 8px; font-size: 0.85rem; color: var(--text-tint-emerald);">
        <i class="fa-solid fa-circle-check text-green"></i> Đơn hàng đã được Admin phê duyệt & hoàn tất! Vui lòng thực hiện theo hướng dẫn bên dưới.
      </div>
    `;

    vipPremiumHtml = `
      <div class="vip-premium-box">
        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; flex-wrap: wrap; gap: 8px;">
          <div style="font-weight: 800; font-size: 0.95rem; color: var(--text-tint-gold); display: flex; align-items: center; gap: 8px;">
            <i class="fa-solid fa-crown text-gold"></i> BÀN GIAO BẢN QUYỀN ${esc(o.platform_name || "PREMIUM")}
          </div>
          <span style="font-size: 0.75rem; background: var(--bg-tint-emerald); color: var(--text-tint-emerald); border: 1px solid var(--border-tint-emerald); padding: 3px 10px; border-radius: 20px; font-weight: 700;">
            <i class="fa-solid fa-circle-check"></i> ĐÃ HOÀN TẤT
          </span>
        </div>
        ${deliveryBox}
        <div style="margin-top: 10px; font-size: 0.84rem; color: var(--text-tint-gold); line-height: 1.5; background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold); padding: 10px 12px; border-radius: 8px;">
          <strong><i class="fa-solid fa-lightbulb text-gold"></i> Hướng dẫn kích hoạt:</strong> ${guideStep}
        </div>
        <div style="margin-top: 10px;">
          <a href="https://zalo.me/0899195660" target="_blank" rel="noopener noreferrer" style="background: #0284c7; color: #fff; text-decoration: none; padding: 8px 14px; font-size: 0.82rem; border-radius: 8px; display: inline-flex; align-items: center; gap: 6px; font-weight: 700;">
            <i class="fa-solid fa-headset"></i> Cần Hỗ Trợ Kích Hoạt Qua Zalo
          </a>
        </div>
      </div>
    `;
  }

  // VIP Download box: ONLY when backend explicitly confirms show_locket_vip_config === true
  const vipDownloadHtml = showLocketVip ? buildLocketVipBoxHtml(o) : "";

  // Unified Pipeline Progress & Buff Counter (synced 1-1 with /track/<order_code>)
  const trk = resolveLookupTrackingState(o);
  const qty = trk.qty;
  const delivered = trk.actualDelivered;
  const remains = trk.actualRemains;
  const startCount = o.start_count != null ? Number(o.start_count) : null;
  const currentCount = startCount != null ? (startCount + delivered) : null;
  const progressPct = trk.pct;
  const barColor = trk.isNegative ? "#ef4444" : (trk.isCompleted ? "#10b981" : (progressPct <= 0 ? "#9ca3af" : "#2563eb"));
  const barBgFill = trk.isNegative ? "#ef4444" : (trk.isCompleted ? "#10b981" : (progressPct <= 0 ? "#9ca3af" : "linear-gradient(90deg, #007BFF 0%, #2563eb 100%)"));
  const trackBgStyle = trk.isNegative ? "background:rgba(239,68,68,0.16);" : "background:var(--border-strong);";
  const step3Label = trk.isGiftWait ? "3. Chờ mở quà" : (o.is_gift ? "3. Mở quà" : (trk.isBuff ? "3. Đang buff" : "3. Xử lý"));
  const stepClass = (targetStep) => {
    if (trk.isNegative) return "";
    if (targetStep === 4) return trk.isCompleted && trk.step >= 4 ? "done" : "";
    if (trk.step > targetStep) return "done";
    if (trk.step === targetStep) return "active";
    return "";
  };
  const showBuffMetrics = (trk.isBuff || qty > 0) && !isLocket && !isPremium && !trk.isGiftWait;
  const refreshBtn = (!trk.isNegative && !trk.isCompleted && ["PROCESSING", "IN_PROGRESS", "RUNNING", "PARTIAL", "COORDINATING", "PAID_PENDING", "PAID"].includes(st)) ? `
      <button type="button" data-refresh-order="${esc(o.order_id || "")}" data-refresh-store-key="${esc(singleStoreKey)}" style="background:var(--bg-tint-blue);border:1px solid var(--border-tint-blue);color:var(--text-tint-blue);padding:3px 8px;border-radius:6px;font-size:0.75rem;cursor:pointer;font-weight:700;">
        <i class="fa-solid fa-arrows-rotate"></i> Cập nhật
      </button>
    ` : "";

  const progressCounterText = trk.isNegative
    ? `Trạng thái: 0%`
    : (showBuffMetrics && !trk.isCompleted
      ? `${trk.buffPct}% (+${delivered.toLocaleString('vi-VN')} / ${qty.toLocaleString('vi-VN')} lượt)`
      : `${progressPct}%`);

  const buffStatsGridHtml = showBuffMetrics ? `
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; text-align: center; margin-top: 10px;">
          <div style="background: var(--bg-surface-solid); border: 1px solid var(--border-subtle); border-radius: 8px; padding: 8px 6px;">
            <div style="color: var(--text-muted); font-size: 0.75rem; font-weight: 600; margin-bottom: 2px;">Gốc ban đầu</div>
            <div style="font-weight: 800; font-size: 1rem; color: var(--text-primary); font-variant-numeric: tabular-nums;">${startCount != null ? startCount.toLocaleString('vi-VN') : '-'}</div>
          </div>
          <div style="background: var(--bg-tint-blue); border: 1px solid var(--border-tint-blue); border-radius: 8px; padding: 8px 6px;">
            <div style="color: var(--text-tint-blue); font-size: 0.75rem; font-weight: 700; margin-bottom: 2px;">Đã tăng</div>
            <div style="font-weight: 800; font-size: 1rem; color: var(--text-tint-blue); font-variant-numeric: tabular-nums;">+${delivered.toLocaleString('vi-VN')}</div>
          </div>
          <div style="background: var(--bg-tint-emerald); border: 1px solid var(--border-tint-emerald); border-radius: 8px; padding: 8px 6px;">
            <div style="color: var(--text-tint-emerald); font-size: 0.75rem; font-weight: 700; margin-bottom: 2px;">Hiện tại</div>
            <div style="font-weight: 800; font-size: 1rem; color: var(--text-tint-emerald); font-variant-numeric: tabular-nums;">${currentCount != null ? currentCount.toLocaleString('vi-VN') : '-'}</div>
          </div>
          <div style="background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold); border-radius: 8px; padding: 8px 6px;">
            <div style="color: var(--text-tint-gold); font-size: 0.75rem; font-weight: 700; margin-bottom: 2px;">Còn lại / Mua</div>
            <div style="font-weight: 800; font-size: 1rem; color: var(--text-tint-gold); font-variant-numeric: tabular-nums;">${remains.toLocaleString('vi-VN')} / ${qty.toLocaleString('vi-VN')}</div>
          </div>
        </div>
  ` : "";

  const progressHtml = `
      <div class="lookup-progress-box" style="margin-top: 14px; padding: 14px; background: var(--bg-surface-2); border: 1px solid var(--border-subtle); border-radius: 12px; color: var(--text-primary);">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 6px;">
          <span style="font-weight: 800; font-size: 0.9rem; color: var(--text-primary); display: flex; align-items: center; gap: 7px;">
            <i class="fa-solid fa-chart-line" style="color: ${barColor}"></i> ${showBuffMetrics ? "Tiến độ buff thực tế:" : "Tiến độ đơn hàng:"}
          </span>
          <div style="display: flex; align-items: center; gap: 8px;">
            <span style="font-weight: 800; font-size: 0.95rem; color: ${barColor}; font-variant-numeric: tabular-nums;">
              ${progressCounterText}
            </span>
            ${refreshBtn}
          </div>
        </div>

        <div style="height: 10px; width: 100%; ${trackBgStyle} border-radius: 999px; overflow: hidden; margin-bottom: 10px;">
          <div style="height: 100%; width: ${progressPct}%; background: ${barBgFill}; border-radius: 999px; transition: width 0.5s ease;"></div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:4px;font-size:0.74rem;text-align:center;color:var(--text-muted);">
          <span style="${stepClass(1) === "done" ? "color:#10b981;font-weight:700;" : (stepClass(1) === "active" ? "color:var(--text-primary);font-weight:800;" : "")}">1. Tiếp nhận</span>
          <span style="${stepClass(2) === "done" ? "color:#10b981;font-weight:700;" : (stepClass(2) === "active" ? "color:var(--text-primary);font-weight:800;" : "")}">2. Thanh toán</span>
          <span style="${stepClass(3) === "done" ? "color:#10b981;font-weight:700;" : (stepClass(3) === "active" ? "color:var(--text-primary);font-weight:800;" : "")}">${step3Label}</span>
          <span style="${stepClass(4) === "done" ? "color:#10b981;font-weight:700;" : ""}">4. Hoàn tất</span>
        </div>
        ${buffStatsGridHtml}
      </div>
    `;

  let updateActionHtml = "";
  if (o.needs_customer_update) {
    const isCode = o.customer_update_type === "code";
    const placeholder = isCode ? "Dán mã mời hoặc link sự kiện Liên Quân mới vào đây..." : "Dán link bài viết công khai mới vào đây...";
    const label = isCode ? "mã mời Liên Quân" : "link bài viết mạng xã hội";
    const safeDomSuffix = String(o.order_id || singleStoreKey).replace(/[^a-zA-Z0-9_-]/g, "_");
    const updateInputId = `inputUpdateTarget_${safeDomSuffix}`;
    const updateBtnId = `btnUpdateTarget_${safeDomSuffix}`;
    const safeCustErrMsg = o.customer_error_msg
      ? esc(sanitizeClientDisplayNote(o.customer_error_msg))
      : `Hệ thống kiểm tra thấy ${label} bạn cung cấp không hợp lệ hoặc đã hết hạn. Vui lòng nhập link hoặc mã mới bên dưới để hệ thống tiếp tục xử lý tự động!`;

    updateActionHtml = `
      <div class="lookup-fix-box" style="margin-top: 14px; padding: 14px; background: var(--bg-tint-gold); border: 2px solid var(--border-tint-gold); border-radius: 12px; box-shadow: 0 4px 14px rgba(249, 115, 22, 0.15);">
        <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 6px;">
          <i class="fa-solid fa-triangle-exclamation" style="color: var(--text-tint-gold); font-size: 1.15rem;"></i>
          <span style="font-weight: 800; font-size: 0.95rem; color: var(--text-tint-gold);">YÊU CẦU ĐIỀN LẠI ${isCode ? 'MÃ MỜI' : 'LINK'} MỚI</span>
        </div>
        <p style="font-size: 0.85rem; color: var(--text-secondary); line-height: 1.5; margin-bottom: 12px;">
          ${safeCustErrMsg}
        </p>
        <div style="display: flex; gap: 8px; flex-direction: column;">
          <input type="text" id="${esc(updateInputId)}" class="form-input" placeholder="${esc(placeholder)}" aria-label="Cập nhật link hoặc thông tin đơn hàng mới" style="width: 100%; padding: 11px 14px; font-size: 0.9rem; border: 1.5px solid var(--border-tint-gold); border-radius: 8px; background: var(--bg-input); color: var(--text-primary); box-sizing: border-box;" />
          <button type="button" class="btn-primary-gradient" id="${esc(updateBtnId)}" data-update-target-oid="${esc(o.order_id || "")}" data-update-target-type="${isCode ? 'code' : 'link'}" data-update-target-input="${esc(updateInputId)}" style="padding: 11px 16px; font-size: 0.9rem; font-weight: 700; width: 100%; display: flex; align-items: center; justify-content: center; gap: 8px; background: linear-gradient(135deg, #ea580c 0%, #f97316 100%); cursor: pointer; border: none; border-radius: 8px; color: #fff;">
            <i class="fa-solid fa-paper-plane"></i>
            <span>Cập Nhật & Xử Lý Lại Ngay</span>
          </button>
        </div>
      </div>
    `;
  }

  let processingNote = "";
  if (isCompletedOrder) {
    processingNote = `
      <div style="font-size: 0.86rem; color: var(--text-tint-emerald); font-weight: 700; margin-top: 12px; padding: 10px 14px; background: var(--bg-tint-emerald); border-radius: 10px; border: 1.5px solid var(--border-tint-emerald); display: flex; align-items: center; gap: 8px;">
        <i class="fa-solid fa-circle-check text-green" style="font-size: 1.15rem;"></i>
        <span>Đơn hàng đã hoàn thành 100%! Cảm ơn bạn đã tin dùng dịch vụ.</span>
      </div>
    `;
  } else if (singleDispatching) {
    const cleanDispatchNote = sanitizeClientDisplayNote(o.note || o.error_msg);
    processingNote = `
      <div class="lookup-dispatching-note" style="margin-top: 12px; padding: 10px 14px; font-size: 0.84rem; display: flex; align-items: center; gap: 8px;">
        <i class="fa-solid fa-hourglass-half" style="font-size: 1rem;"></i>
        <span>${esc(cleanDispatchNote)}</span>
      </div>
    `;
  } else if (!o.needs_customer_update && !isGiftReadyWaiting && (st === "PROCESSING" || st === "PAID")) {
    processingNote = `
      <div style="font-size: 0.84rem; color: var(--text-tint-blue); margin-top: 12px; padding: 10px 14px; background: var(--bg-tint-blue); border-radius: 10px; border: 1.5px solid var(--border-tint-blue); display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;">
        <div style="display: flex; align-items: center; gap: 8px;">
          <i class="fa-solid fa-bolt text-blue"></i>
          <span>Đơn hàng đang chạy tự động. Bấm <strong>Cập nhật</strong> để kiểm tra tiến độ mới nhất!</span>
        </div>
        <button type="button" data-refresh-order="${esc(o.order_id || "")}" data-refresh-store-key="${esc(singleStoreKey)}" style="background:#2563eb;color:#fff;border:none;padding:5px 12px;border-radius:6px;font-size:0.78rem;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;gap:5px;">
          <i class="fa-solid fa-arrows-rotate"></i> Cập nhật ngay
        </button>
      </div>
    `;
  }

  const singleCanReorder = ["hotlike", "chungsuc", "locket", "mxh", "premium"].includes(
    String(o.service_type || "").trim().toLowerCase()
  );
  const singleReorderBtnHtml = singleCanReorder ? `
    <button type="button" class="btn-reorder-order" data-reorder-item="${esc(singleStoreKey)}">
      <i class="fa-solid fa-cart-shopping"></i> Đặt Lại Đơn Này
    </button>
  ` : "";

  const singleCreatedAt = o.created_at || o.created_time || "";
  const singleZalo = o.zalo || o.zalo_masked || "";
  const singleAmtNum = o.amount != null ? Number(o.amount) : null;
  const singleAmountFormatted = singleAmtNum != null
    ? formatDthPrice(singleAmtNum)
    : (o.amount_formatted || "0đ");
  const singleReceiptBtnHtml = isCompletedOrder ? `
    <button type="button" class="btn-reorder-order btn-view-receipt" data-open-receipt="${esc(singleStoreKey)}" style="background:var(--bg-tint-blue);color:var(--text-tint-blue);border-color:var(--border-tint-blue);">
      🧾 Xem Biên Lai
    </button>
  ` : "";
  const singleTicketBtnHtml = (!o.is_summary && singleOrderCode) ? `
    <button type="button" class="btn-reorder-order" data-open-support-ticket="${esc(singleOrderCode)}" data-ticket-zalo="${esc(String(o.zalo || ""))}">
      📩 Tạo Ticket Hỗ Trợ / Bảo Hành
    </button>
  ` : "";
  const singleReviewBtnHtml = (!o.is_summary && singleOrderCode && (isCompletedOrder || o.can_review === true)) ? `
    <a href="${esc(o.review_url || `/danh-gia?order=${encodeURIComponent(singleOrderCode)}`)}" class="btn-reorder-order" style="text-decoration:none;background:var(--bg-tint-gold);color:var(--text-tint-gold);border-color:var(--border-tint-gold);">
      ⭐ Đánh giá nhận Voucher 3%–5%
    </a>
  ` : "";
  const trackHref = safeHrefUrl(o.track_url || `/track/${encodeURIComponent(singleOrderCode)}`, false);
  const trackDisplayPath = o.track_url || `/track/${singleOrderCode}`;
  const isGiftPendingToken = (val) => /^@?GIFT_PENDING$/i.test(String(val || "").trim());
  const cleanTargetMasked = isGiftPendingToken(o.target_masked) ? "" : (o.target_masked || "");
  const cleanTarget = isGiftPendingToken(o.target) ? "" : (o.target || "");
  const cleanCode = isGiftPendingToken(o.code) ? "" : (o.code || "");
  const cleanUid = (isHotlikeOrder && !isGiftPendingToken(o.uid)) ? (o.uid || "") : "";
  const cleanLqCode = cleanCode || cleanUid;
  const cleanUsername = isGiftPendingToken(o.username) ? "" : (o.username || "");
  const cleanLink = isGiftPendingToken(o.link) ? "" : (o.link || "");
  const singleGiftCardHtml = buildLookupGiftLinkCardHtml(o);
  card.innerHTML = `
    <div class="lookup-card-header">
      <div>
        <span class="lookup-oid">${esc(o.order_id || singleOrderCode)}</span>
        ${singleCreatedAt ? `<span class="lookup-date">• ${esc(singleCreatedAt)}</span>` : ""}
      </div>
      ${statusHtml}
    </div>
    <div class="lookup-card-body">
      <div class="lookup-row"><span>Dịch vụ:</span> <strong>${esc(o.service_label || o.package_name || "Dịch vụ")}</strong></div>
      ${!trk.isNegative && !trk.isCompleted && o.status_text ? `<div class="lookup-row"><span>Trạng thái:</span> <strong>${esc(o.status_text)}</strong></div>` : ""}
      ${trk.isNegative && o.status_text ? `<div class="lookup-row"><span>Trạng thái:</span> <strong style="color:var(--text-tint-rose);">${esc(stripLeadingStatusIcon(o.status_text) || st)}</strong></div>` : ""}
      ${o.platform_name ? `<div class="lookup-row"><span>Nền tảng:</span> <strong class="text-gold">${esc(o.platform_name)}</strong></div>` : ""}
      ${cleanTargetMasked && !cleanTarget && !isHotlikeOrder ? `<div class="lookup-row"><span>Mục tiêu:</span> <code>${esc(cleanTargetMasked)}</code></div>` : ""}
      ${cleanTarget && !isHotlikeOrder && !(isLocket && cleanUsername) ? `<div class="lookup-row"><span>Tài khoản/Email:</span> <code>${esc(cleanTarget)}</code></div>` : ""}
      ${o.duration ? `<div class="lookup-row"><span>Thời hạn:</span> <strong class="text-cyan">${esc(o.duration)}</strong></div>` : ""}
      <div class="lookup-row"><span>Số tiền:</span> <strong class="text-gold" ${singleAmtNum != null ? `data-vnd="${singleAmtNum}"` : ""}>${esc(singleAmountFormatted)}</strong></div>
      ${singleZalo ? `<div class="lookup-row"><span>Zalo:</span> <code>${esc(singleZalo)}</code></div>` : ""}
      ${cleanLqCode ? `<div class="lookup-row"><span>Mã Liên Quân:</span> <code>${esc(cleanLqCode)}</code></div>` : ""}
      ${cleanUsername ? `<div class="lookup-row"><span>Username Locket:</span> <code>@${esc(cleanUsername)}</code></div>` : ""}
      ${cleanLink ? `<div class="lookup-row"><span>Link MXH:</span> <span class="lookup-link" title="${esc(cleanLink)}">${esc(truncateDisplayTarget(cleanLink, 50))}</span></div>` : ""}
      ${o.paid_at ? `<div class="lookup-row"><span>Thanh toán lúc:</span> <span class="text-green">${esc(o.paid_at)}</span></div>` : ""}
      ${singleGiftCardHtml}
      ${typeof buildVoucherReceiptBannerHtml === "function" ? buildVoucherReceiptBannerHtml(o, { isPublicLookup: true }) : ""}
      ${!o.is_summary && singleOrderCode ? `<div class="lookup-row"><span>Link theo dõi:</span> <a href="${esc(trackHref)}" target="_blank" rel="noopener noreferrer" style="color:var(--text-tint-blue);font-weight:700;text-decoration:none;">${esc(trackDisplayPath)} &rarr;</a></div>` : ""}
      ${!o.is_summary && singleOrderCode ? renderOrderNotifyActions(singleOrderCode, window.gTelegramBotUsername || "", o.telegram_start_param || "", o.telegram_link_url || "") : ""}
      ${progressHtml}
      ${updateActionHtml}
      ${processingNote}
      ${vipDownloadHtml}
      ${vipPremiumHtml}
    </div>
    ${(payBtnHtml || singleReceiptBtnHtml || singleReorderBtnHtml || singleTicketBtnHtml || singleReviewBtnHtml) ? `<div class="lookup-card-footer">${payBtnHtml}${singleReceiptBtnHtml}${singleReorderBtnHtml}${singleTicketBtnHtml}${singleReviewBtnHtml}</div>` : ""}
  `;

  return card;
}

function buildFullLookupOrderCardHtml(o, opts = {}) {
  const el = buildFullLookupOrderCardElement(o, opts);
  return el ? el.outerHTML || el.innerHTML : "";
}

function renderFullOrderCardsInto(container, orders, opts = {}) {
  if (!container) return 0;
  container.innerHTML = "";
  if (opts.clearPrefix) {
    clearLookupOrderStorePrefix(opts.clearPrefix);
  }
  const list = Array.isArray(orders) ? orders : [];
  let count = 0;
  list.forEach((o) => {
    const cardEl = buildFullLookupOrderCardElement(o, opts);
    if (cardEl) {
      container.appendChild(cardEl);
      count++;
    }
  });
  return count;
}

function renderLookupResults(orders) {
  const container = document.getElementById("lookupResultsContainer");
  renderFullOrderCardsInto(container, orders, { storePrefix: "lk", clearPrefix: "lk" });
}

async function submitCustomerTargetUpdate(orderId, type, customInputId = "", customBtnEl = null) {
  const safeDomSuffix = String(orderId || "").replace(/[^a-zA-Z0-9_-]/g, "_");
  const inputElem = (customInputId && document.getElementById(customInputId)) ||
    document.getElementById(`inputUpdateTarget_${safeDomSuffix}`) ||
    document.getElementById(`inputUpdateTarget_${orderId}`);
  const btnElem = customBtnEl ||
    document.getElementById(`btnUpdateTarget_${safeDomSuffix}`) ||
    document.getElementById(`btnUpdateTarget_${orderId}`);
  if (!inputElem || !btnElem) return;

  const newTarget = inputElem.value.trim();
  if (!newTarget) {
    showToast(type === "code" ? "Vui lòng nhập mã mời hoặc link sự kiện mới!" : "Vui lòng nhập link bài viết mới!", "warning");
    inputElem.focus();
    return;
  }

  btnElem.disabled = true;
  btnElem.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Đang gửi và kích hoạt lại...`;

  try {
    const res = await fetch("/api/order/update-target", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order_id: orderId, new_target: newTarget })
    });
    const data = await res.json();
    if (data.success) {
      showToast(data.msg || "Cập nhật thành công! Hệ thống đang xử lý.", "success");
      setTimeout(() => {
        runOrderLookup(orderId);
      }, 900);
    } else {
      showToast(data.msg || "Có lỗi xảy ra, vui lòng thử lại!", "error");
      btnElem.disabled = false;
      btnElem.innerHTML = `<i class="fa-solid fa-paper-plane"></i> <span>Cập Nhật & Xử Lý Lại Ngay</span>`;
    }
  } catch (err) {
    showToast("Lỗi kết nối: " + err.message, "error");
    btnElem.disabled = false;
    btnElem.innerHTML = `<i class="fa-solid fa-paper-plane"></i> <span>Cập Nhật & Xử Lý Lại Ngay</span>`;
  }
}

// ==========================================
// 5. SMART PAYMENT MODAL (VIETQR)
// ==========================================

// ==========================================
// MODAL & SCROLL CONTROL MANAGER
// ==========================================
function openModal(modalId) {
  const modal = typeof modalId === "string" ? document.getElementById(modalId) : modalId;
  if (!modal) return;
  modal.style.display = "flex";
  document.body.style.overflow = "hidden";
  holdModalFocus(modal);
}

// Keyboard focus for the shared customer dialogs: focus moves in on open, Tab
// stays inside, Escape uses the dialog's own close button, and focus returns to
// the control that opened it.
const gModalFocusStack = [];

function isModalShown(modal) {
  return Boolean(modal) && modal.isConnected && window.getComputedStyle(modal).display !== "none";
}

function getModalFocusables(modal) {
  return Array.from(modal.querySelectorAll(
    'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'
  )).filter((el) => el.getClientRects().length > 0 && window.getComputedStyle(el).visibility !== "hidden");
}

function getTopFocusModal() {
  while (gModalFocusStack.length && !isModalShown(gModalFocusStack[gModalFocusStack.length - 1].modal)) gModalFocusStack.pop();
  return gModalFocusStack.length ? gModalFocusStack[gModalFocusStack.length - 1].modal : null;
}

function holdModalFocus(modal) {
  if (!modal) return;
  if (!gModalFocusStack.some((entry) => entry.modal === modal)) {
    const active = document.activeElement;
    gModalFocusStack.push({ modal, returnTo: active && active !== document.body ? active : null });
  }
  if (modal.contains(document.activeElement)) return;
  const target = modal.querySelector(".modal-close-btn") || getModalFocusables(modal)[0];
  target?.focus({ preventScroll: true });
}

function releaseModalFocus(modal) {
  const index = gModalFocusStack.findIndex((entry) => entry.modal === modal);
  if (index < 0) return;
  const [entry] = gModalFocusStack.splice(index, 1);
  const below = getTopFocusModal();
  const target = entry.returnTo;
  if (target?.isConnected && target.getClientRects().length > 0 && (!below || below.contains(target))) {
    target.focus({ preventScroll: true });
  } else if (below) {
    below.querySelector(".modal-close-btn")?.focus({ preventScroll: true });
  }
}

document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.isComposing || (event.key !== "Tab" && event.key !== "Escape")) return;
  const modal = getTopFocusModal();
  if (!modal) return;
  // Another dialog opened over this one (bank links, command palette) keeps its own keys.
  const activeDialog = document.activeElement?.closest?.('[role="dialog"], dialog');
  if (activeDialog && activeDialog !== modal && !modal.contains(activeDialog)) return;
  if (event.key === "Escape") {
    const closeBtn = modal.querySelector(".modal-close-btn");
    if (closeBtn) {
      event.preventDefault();
      closeBtn.click();
    }
    return;
  }
  const items = getModalFocusables(modal);
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  const inside = modal.contains(document.activeElement);
  if (event.shiftKey ? (!inside || document.activeElement === first) : (!inside || document.activeElement === last)) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  }
});

function closeModal(modalId) {
  const modal = typeof modalId === "string" ? document.getElementById(modalId) : modalId;
  if (modal) {
    modal.style.display = "none";
    modal.classList.remove("active");
    releaseModalFocus(modal);
  }
  const openModals = Array.from(document.querySelectorAll('.modal-backdrop')).filter(m => {
    return window.getComputedStyle(m).display !== 'none';
  });
  if (openModals.length === 0) {
    document.body.style.overflow = "";
  }
}

function initPaymentModal() {
  const closeBtn = document.getElementById("btnCloseModal");
  const confirmBtn = document.getElementById("btnConfirmPaidNow");
  let lastManualCheckAt = 0;
  if (confirmBtn && !document.getElementById("btnCancelPendingQrOrder")) {
    const cancelBtn = document.createElement("button");
    cancelBtn.id = "btnCancelPendingQrOrder";
    cancelBtn.type = "button";
    cancelBtn.className = "btn-outline";
    cancelBtn.textContent = "Hủy đơn chưa thanh toán";
    cancelBtn.hidden = true;
    confirmBtn.insertAdjacentElement("afterend", cancelBtn);
    cancelBtn.addEventListener("click", async () => {
      const order = gCurrentOrder;
      const id = String(order?.order_id || "");
      const token = order?.token || order?.order_token;
      if (!token || !id || order.is_cart_batch || order.batch_code || /^(CART|BATCH)/i.test(id)) return;
      if (!window.confirm("Chỉ hủy nếu bạn chưa chuyển khoản. Bạn có chắc muốn hủy đơn này?")) return;
      cancelBtn.disabled = true;
      try {
        const res = await fetch("/api/order/cancel", {method:"POST", credentials:"same-origin", cache:"no-store", headers:{"Content-Type":"application/json"}, body:JSON.stringify({order_id:id, token})});
        const data = await res.json();
        if (!res.ok || !data.ok || String(data.status || "").toUpperCase() !== "CANCELLED") {
          showToast(data.msg || data.error || "Không thể hủy đơn. Vui lòng kiểm tra trạng thái.", "warning");
          return;
        }
        if (gCurrentOrderId === id) {
          stopPaymentPolling();
          clearInterval(gCountdownTimer);
          clearInterval(window.paymentCountdown);
          clearTimeout(window.dthPriorityClaimTimer);
          gCountdownTimer = window.paymentCountdown = null;
          gPaymentEndTime = 0;
          try {
            for (const key of [ACTIVE_QR_STORAGE_KEY, "dth_pending_order"]) {
              const saved = JSON.parse(localStorage.getItem(key) || "null");
              if (String(saved?.order_id || saved?.order_code || "") === id) localStorage.removeItem(key);
            }
          } catch (_) {}
          gCurrentOrder = gCurrentOrderId = null;
          cancelBtn.hidden = true;
          closeModal("paymentModal");
        }
        showToast("Đã hủy đơn chưa thanh toán.", "success");
      } catch (_) {
        showToast("Chưa xác nhận hủy đơn. Vui lòng kiểm tra lại trạng thái.", "warning");
      } finally {
        cancelBtn.disabled = false;
      }
    });
  }
  const priorityBtn = document.getElementById("btnPaymentPriorityClaim");
  priorityBtn?.addEventListener("click", async () => {
    const order = gCurrentOrder;
    if (!order || order.is_cart_batch || order.batch_code) {
      showToast("Vui lòng đối soát giỏ hàng tại trang Tra cứu đơn hàng.", "warning");
      return;
    }
    priorityBtn.disabled = true;
    const feedback = document.getElementById("payPriorityFeedback");
    try {
      const res = await fetch("/api/public/checkout-payment-claim", {
        method: "POST", cache: "no-store", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          order_code: order.order_id, token: order.token || order.order_token,
          zalo_phone: order.zalo || order.phone,
          bank_ft_code: document.getElementById("payPriorityFT")?.value || ""
        })
      });
      const data = await res.json();
      if (feedback) feedback.textContent = data.msg || data.error || "Không thể gửi yêu cầu.";
      if (!res.ok || !data.ok) priorityBtn.disabled = false;
    } catch (_) {
      if (feedback) feedback.textContent = "Không thể kết nối. Vui lòng thử lại.";
      priorityBtn.disabled = false;
    }
  });

  closeBtn.addEventListener("click", closePaymentModal);
  confirmBtn.addEventListener("click", () => {
    if (!gCurrentOrder) return;
    const now = Date.now();
    if (now - lastManualCheckAt < 3000) return;
    lastManualCheckAt = now;
    const requestStartedAt = now;
    confirmBtn.disabled = true;
    confirmBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Đang quét ngân hàng...`;

    const isCartBatch = Boolean(
      gCurrentOrder.is_cart_batch ||
      gCurrentOrder.batch_code ||
      String(gCurrentOrder.order_id || "").startsWith("CART") ||
      String(gCurrentOrder.order_id || "").startsWith("BATCH")
    );
    const batchCode = String(gCurrentOrder.batch_code || gCurrentOrder.order_id || "").trim();
    const targetOrderId = isCartBatch ? batchCode : String(gCurrentOrder.order_id || "").trim();
    const requestPayload = isCartBatch
      ? { order_id: targetOrderId, batch_code: targetOrderId }
      : { order_id: targetOrderId };

    fetch("/api/order/confirm-paid", {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json", ...orderTokenHeader(targetOrderId) },
      body: JSON.stringify(requestPayload)
    })
      .then(async (r) => {
        const data = await r.json().catch(() => ({}));
        return { ok: r.ok, status: r.status, data };
      })
      .then(({ ok, status: httpStatus, data }) => {
        if (httpStatus === 404) {
          stopPaymentPolling();
          clearPendingOrder();
          showToast(data.msg || data.error || "Không tìm thấy mã đơn hàng.", "warning");
          return;
        }
        if (!ok && data.success === false) {
          showToast(data.msg || data.error || "Không thể kiểm tra thanh toán lúc này, vui lòng thử lại.", "error");
          return;
        }
        const rawExp = data.expires_at_ms ?? data.expires_at;
        const rawSrv = data.server_time_ms ?? data.server_time;
        if (rawExp && rawSrv) {
          const srvMs = Number(rawSrv);
          const expMs = parseExpiresAtMs(rawExp);
          if (Number.isFinite(srvMs) && srvMs > 0 && expMs > 0) {
            gPaymentClockOffset = srvMs - Date.now();
            gPaymentEndTime = expMs;
            if (gCurrentOrder) {
              gCurrentOrder.expires_at_ms = expMs;
              gCurrentOrder.expires_at = expMs;
              gCurrentOrder.clock_offset = gPaymentClockOffset;
              savePendingOrder(gCurrentOrder);
            }
            renderPaymentCountdown();
          }
        }
        const st = String(data.status || (data.is_paid ? "PAID" : "")).toUpperCase();
        const isPaidOrDone = Boolean(
          data.is_paid ||
          st === "PAID" ||
          st === "COMPLETED" ||
          (st === "PROCESSING" && data.is_paid !== false) ||
          st === "DONE" ||
          ((st === "FAILED" || st === "MANUAL_REVIEW") &&
            (data.is_system_dispatching || (data.order && data.order.is_system_dispatching)))
        );
        if (isPaidOrDone) {
          const mergedItems = Array.isArray(data.items)
            ? data.items
            : (Array.isArray(data.orders) ? data.orders : (gCurrentOrder.items || []));
          const baseOrder = (data.order && typeof data.order === "object")
            ? { ...gCurrentOrder, ...data.order }
            : { ...gCurrentOrder };
          handlePaymentSuccess({
            ...baseOrder,
            order_id: data.batch_code || data.order_id || data.order_code || targetOrderId,
            order_code: data.batch_code || data.order_code || data.order_id || targetOrderId,
            batch_code: isCartBatch ? (data.batch_code || targetOrderId) : (baseOrder.batch_code || null),
            is_cart_batch: isCartBatch || Boolean(data.batch_code),
            status: st || "PAID",
            display_status: data.display_status || baseOrder.display_status || st || "PAID",
            is_system_dispatching: Boolean(data.is_system_dispatching || baseOrder.is_system_dispatching),
            status_text: data.status_text || baseOrder.status_text || "",
            note: data.note || baseOrder.note || "",
            items: mergedItems,
            orders: Array.isArray(data.orders) ? data.orders : mergedItems,
            gift_urls: Array.isArray(data.gift_urls) ? data.gift_urls : (baseOrder.gift_urls || [])
          });
        } else if (st === "EXPIRED" || st === "CANCELLED") {
          stopPaymentPolling();
          clearPendingOrder();
          if (window.paymentCountdown) { clearInterval(window.paymentCountdown); window.paymentCountdown = null; }
          if (gCountdownTimer) { clearInterval(gCountdownTimer); gCountdownTimer = null; }
          const display = document.getElementById("payModalCountdown");
          if (display) display.textContent = "HẾT HẠN";
          showToast(data.msg || `Đơn hàng #${targetOrderId} đã ${st === "EXPIRED" ? "hết hạn" : "bị hủy"}.`, "warning");
        } else {
          showToast(data.msg || "Hệ thống chưa thấy tiền vào tài khoản. Hãy chắc chắn bạn đã chuyển đúng số tiền và nội dung!", "info");
        }
      })
      .catch(e => showToast("Lỗi kiểm tra: " + e.message, "error"))
      .finally(() => {
        const cooldownRemaining = Math.max(0, 3000 - (Date.now() - requestStartedAt));
        window.setTimeout(() => {
          confirmBtn.disabled = false;
          confirmBtn.innerHTML = `<i class="fa-solid fa-circle-check"></i> <span>Tôi Đã Chuyển Khoản - Kiểm Tra Ngay</span>`;
        }, cooldownRemaining);
      });
  });
}

function openPaymentModal(order) {
  const orderId = order.order_code || order.order_id;
  if (!orderId || !order.qr_url) {
    throw new Error("Thiếu mã đơn hoặc mã QR thanh toán.");
  }
  const serverTime = Number(order.server_time_ms ?? order.server_time);
  const clockOffset = Number.isFinite(order.clock_offset)
    ? Number(order.clock_offset)
    : (Number.isFinite(serverTime) && serverTime > 0 ? serverTime - Date.now() : 0);
  const expiresAtMs = parseExpiresAtMs(order.expires_at_ms ?? order.expires_at) || 0;

  order = {
    ...order,
    order_id: orderId,
    order_code: orderId,
    bank_bin: order.bank_bin || order.bank_id || "",
    bank_id: order.bank_id || order.bank_bin || "",
    expires_at_ms: expiresAtMs,
    expires_at: expiresAtMs,
    clock_offset: clockOffset,
    content: order.content || orderId,
    service_name: order.service_name || order.package_name || "Thanh Toán Đơn Hàng"
  };
  gCurrentOrder = order;
  gCurrentOrderId = orderId;
  const cancelBtn = document.getElementById("btnCancelPendingQrOrder");
  if (cancelBtn) {
    const status = String(order.status || "PENDING").toUpperCase();
    cancelBtn.hidden = !(order.token || order.order_token) || !!(order.is_cart_batch || order.batch_code || /^(CART|BATCH)/i.test(String(orderId))) || !["PENDING", "WAITING_PAYMENT"].includes(status);
  }
  const priorityPanel = document.getElementById("payPriorityClaim");
  const priorityBtn = document.getElementById("btnPaymentPriorityClaim");
  const priorityFT = document.getElementById("payPriorityFT");
  const priorityFeedback = document.getElementById("payPriorityFeedback");
  if (priorityPanel) priorityPanel.hidden = true;
  if (priorityBtn) priorityBtn.disabled = false;
  if (priorityFT) priorityFT.value = "";
  if (priorityFeedback) priorityFeedback.textContent = "";
  window.clearTimeout(window.dthPriorityClaimTimer);
  const createdMs = Number(order.created_at) > 0 ? Number(order.created_at) * (Number(order.created_at) < 1e12 ? 1000 : 1) : Date.now() + clockOffset;
  window.dthPriorityClaimTimer = window.setTimeout(() => {
    if (gCurrentOrderId === orderId && priorityPanel && !order.is_cart_batch && !order.batch_code && document.getElementById("paymentModal")?.classList.contains("active")) {
      priorityPanel.hidden = false;
    }
  }, Math.max(0, 60000 - (Date.now() + clockOffset - createdMs)));
  gPaymentClockOffset = clockOffset;
  gPaymentEndTime = expiresAtMs;
  savePendingOrder(order);
  saveRecentOrder(order);

  // Reset modal display elements
  const qrWrap = document.querySelector("#paymentModal .qr-code-wrapper");
  const bankBox = document.querySelector("#paymentModal .bank-details-box");
  const footer = document.querySelector("#paymentModal .modal-footer");
  const succBox = document.getElementById("payModalSuccessBox");
  if (qrWrap) qrWrap.style.display = "";
  if (bankBox) bankBox.style.display = "";
  if (footer) footer.style.display = "";
  if (succBox) { succBox.style.display = "none"; succBox.innerHTML = ""; }

  const payModalOrderIdEl = document.getElementById("payModalOrderId");
  if (payModalOrderIdEl) payModalOrderIdEl.textContent = orderId;
  const payModalServiceTitleEl = document.getElementById("payModalServiceTitle");
  if (payModalServiceTitleEl) payModalServiceTitleEl.textContent = order.service_name || order.package_name || "Thanh Toán Đơn Hàng";
  const qrImg = document.getElementById("qrImage") || document.getElementById("payModalQrImg");
  if (!qrImg) throw new Error("Không tìm thấy vùng hiển thị mã QR.");
  if (order.qr_url) {
    qrImg.src = order.qr_url;
    qrImg.hidden = false;
  } else {
    qrImg.removeAttribute("src");
    qrImg.hidden = true;
  }
  const payModalBankNameEl = document.getElementById("payModalBankName");
  if (payModalBankNameEl) payModalBankNameEl.textContent = order.bank_name || "Ngân Hàng Bản Việt (BVBank - ZaloPay)";
  const bvNote = document.querySelector("#paymentModal .bank-note-bvbank");
  if (bvNote) bvNote.hidden = resolvePaymentBankBin() !== "970454";
  const payModalAccNoEl = document.getElementById("payModalAccNo");
  if (payModalAccNoEl) payModalAccNoEl.textContent = order.account_number || order.account_no || window.gPaymentConfig?.account_number || "";
  const payModalAccNameEl = document.getElementById("payModalAccName");
  if (payModalAccNameEl) payModalAccNameEl.textContent = order.account_name || window.gPaymentConfig?.account_name || "";
  const amount = Number(order.amount);
  const safePayAmount = Number.isFinite(amount) ? amount : 0;
  const payModalAmountEl = document.getElementById("payModalAmount");
  if (payModalAmountEl) {
    payModalAmountEl.dataset.vndExact = String(safePayAmount);
    payModalAmountEl.dataset.currencyManaged = "1";
    payModalAmountEl.removeAttribute("data-vnd");
    renderPayModalAmountDisplay(payModalAmountEl, safePayAmount, order.amount_formatted || "");
  }
  const payModalContentEl = document.getElementById("payModalContent");
  if (payModalContentEl) payModalContentEl.textContent = order.content || orderId;

  const paymentModal = document.getElementById("paymentModal");
  if (!paymentModal) throw new Error("Không tìm thấy cửa sổ thanh toán.");
  paymentModal.classList.add("active");
  paymentModal.style.display = "flex";
  paymentModal.style.opacity = "1";
  paymentModal.style.visibility = "visible";
  const scrollBody = paymentModal.querySelector(".modal-body");
  if (scrollBody) scrollBody.scrollTop = 0;
  paymentModal.style.setProperty("z-index", "99999", "important");
  document.body.style.overflow = "hidden";
  holdModalFocus(paymentModal);
  const notifyMount = document.getElementById("payModalNotifyActions");
  if (notifyMount) {
    notifyMount.innerHTML = renderOrderNotifyActions(orderId, window.gTelegramBotUsername || "", order.telegram_start_param || "", order.telegram_link_url || "");
  }
  // Reset Pay-For-Me inline controls for each new order modal
  try {
    const pfmForm = document.getElementById("payModalPayForMeForm");
    const pfmResRow = document.getElementById("pfmModalResultRow");
    const pfmUrlInp = document.getElementById("pfmModalUrlInput");
    const pfmToggle = document.getElementById("btnTogglePayForMePanel");
    if (pfmForm) pfmForm.style.display = "none";
    if (pfmResRow) pfmResRow.style.display = "none";
    if (pfmUrlInp) pfmUrlInp.value = "";
    if (pfmToggle) pfmToggle.setAttribute("aria-expanded", "false");
    initPayForMeModalControls();
  } catch (_) {}
  const giftBox = document.getElementById("payModalGiftBox");
  const giftInput = document.getElementById("payModalGiftUrlInput");
  const modalGiftEntries = collectOrderGiftEntries(order);
  if (giftBox) {
    let extraList = document.getElementById("payModalExtraGiftLinks");
    if (extraList) extraList.remove();
    if (modalGiftEntries.length === 1 && giftInput) {
      giftInput.value = modalGiftEntries[0].url;
      const singleRow = giftInput.closest(".dth-pay-gift-row");
      if (singleRow) singleRow.style.display = "flex";
      giftBox.style.display = "flex";
    } else if (modalGiftEntries.length > 1) {
      if (giftInput) {
        giftInput.value = modalGiftEntries[0].url;
        const singleRow = giftInput.closest(".dth-pay-gift-row");
        if (singleRow) singleRow.style.display = "none";
      }
      extraList = document.createElement("div");
      extraList.id = "payModalExtraGiftLinks";
      extraList.style.cssText = "display: flex; flex-direction: column; gap: 8px; width: 100%;";
      extraList.innerHTML = modalGiftEntries.map((entry, idx) => {
        const safeUrl = escapeHtmlSafe(entry.url);
        const lbl = entry.label ? `${idx + 1}. ${escapeHtmlSafe(entry.label)}` : `Link quà #${idx + 1}`;
        return `
          <div style="display:flex;flex-direction:column;gap:2px;">
            <div style="font-size:0.76rem;font-weight:700;color:var(--text-secondary);">${lbl}</div>
            <div class="dth-pay-gift-row">
              <input type="text" class="form-input" value="${safeUrl}" readonly aria-label="Link nhận quà tặng ${idx + 1}">
              <button type="button" class="btn-copy" data-copy-text="${safeUrl}" data-copy-msg="Đã sao chép link quà tặng!">Copy Link</button>
            </div>
          </div>
        `;
      }).join("");
      giftBox.appendChild(extraList);
      giftBox.style.display = "flex";
    } else {
      if (giftInput) {
        giftInput.value = "";
        const singleRow = giftInput.closest(".dth-pay-gift-row");
        if (singleRow) singleRow.style.display = "flex";
      }
      giftBox.style.display = "none";
    }
  }
  startPaymentTimer(expiresAtMs, clockOffset);
  startPaymentPolling(orderId);
  if (order.reused) {
    showToast("Đã mở lại mã VietQR của đơn đang chờ thanh toán.", "info");
  }
}

function closePaymentModal() {
  if (window.paymentCountdown) {
    clearInterval(window.paymentCountdown);
    window.paymentCountdown = null;
  }
  if (gCountdownTimer) {
    clearInterval(gCountdownTimer);
    gCountdownTimer = null;
  }
  stopPaymentPolling();
  clearPendingOrder();
  gPaymentEndTime = 0;
  closeModal("paymentModal");
}

function renderPaymentCountdown() {
  const display = document.getElementById("payModalCountdown");
  if (!gPaymentEndTime || gPaymentEndTime <= 0) {
    if (display) display.textContent = "--:--";
    return 1;
  }
  const remainingSeconds = Math.max(
    0,
    Math.floor((gPaymentEndTime - (Date.now() + gPaymentClockOffset)) / 1000)
  );
  if (remainingSeconds <= 0) {
    if (window.paymentCountdown) clearInterval(window.paymentCountdown);
    if (gCountdownTimer) clearInterval(gCountdownTimer);
    window.paymentCountdown = null;
    gCountdownTimer = null;
    stopPaymentPolling();
    clearPendingOrder();
    if (display) display.textContent = "HẾT HẠN";
    return 0;
  }
  const minutes = Math.floor(remainingSeconds / 60);
  const seconds = remainingSeconds % 60;
  if (display) {
    display.textContent = `${minutes < 10 ? "0" : ""}${minutes}:${seconds < 10 ? "0" : ""}${seconds}`;
  }
  return remainingSeconds;
}

function startPaymentTimer(expiresAtMs, clockOffsetMs) {
  if (Number.isFinite(expiresAtMs) && expiresAtMs > 1e12) {
    gPaymentEndTime = expiresAtMs;
  }
  if (Number.isFinite(clockOffsetMs)) {
    gPaymentClockOffset = clockOffsetMs;
  }

  if (window.paymentCountdown) {
    clearInterval(window.paymentCountdown);
    window.paymentCountdown = null;
  }
  if (gCountdownTimer) {
    clearInterval(gCountdownTimer);
    gCountdownTimer = null;
  }

  const remaining = renderPaymentCountdown();
  if (remaining > 0) {
    window.paymentCountdown = gCountdownTimer = setInterval(() => {
      if (document.hidden) return;
      renderPaymentCountdown();
    }, 1000);
  }
}

function isPaymentOrderExpired() {
  return Boolean(gPaymentEndTime && gPaymentEndTime > 0 && (Date.now() + gPaymentClockOffset) >= gPaymentEndTime);
}

function abortInFlightPaymentCheck() {
  if (gPaymentCheckAbortCtrl) {
    try { gPaymentCheckAbortCtrl.abort(); } catch (_) {}
    gPaymentCheckAbortCtrl = null;
  }
  gPaymentCheckInFlight = false;
  gPaymentCheckStartedAt = 0;
}

function clearPaymentPolling() {
  if (gPayPollTimer) {
    clearTimeout(gPayPollTimer);
    clearInterval(gPayPollTimer);
    gPayPollTimer = null;
  }
}

function stopPaymentPolling() {
  clearPaymentPolling();
  abortInFlightPaymentCheck();
  gActivePollingOrderId = null;
  gPaymentPollingStopped = true;
  gLastPayPollInterval = 0;
}
window.stopPaymentPolling = stopPaymentPolling;

function resumePaymentPollingOnForeground() {
  if (document.hidden) return;
  if (typeof renderPaymentCountdown === "function" && gPaymentEndTime > 0) {
    const remaining = renderPaymentCountdown();
    if (remaining <= 0) return;
    if (!window.paymentCountdown && !gCountdownTimer) {
      window.paymentCountdown = gCountdownTimer = setInterval(() => {
        if (document.hidden) return;
        renderPaymentCountdown();
      }, 1000);
    }
  }
  if (isPaymentOrderExpired()) {
    stopPaymentPolling();
    return;
  }

  const modal = document.getElementById("paymentModal");
  const isModalOpen = Boolean(modal && window.getComputedStyle(modal).display !== "none" && modal.style.display !== "none");
  const pending = (typeof gCurrentOrder !== "undefined" && gCurrentOrder && gCurrentOrder.order_id)
    ? gCurrentOrder
    : (typeof getSavedPendingOrder === "function" ? getSavedPendingOrder() : null);

  const targetOrderId = gActivePollingOrderId || (pending && pending.order_id ? pending.order_id : null);
  if (!targetOrderId || hasShownSuccessModal[targetOrderId]) return;
  if (gPaymentPollingStopped && !isModalOpen) return;

  // Release any mobile-suspended in-flight fetch so foreground resume never deadlocks
  if (gPaymentCheckInFlight && (Date.now() - gPaymentCheckStartedAt) > 6000) {
    abortInFlightPaymentCheck();
  }

  if (isModalOpen || gActivePollingOrderId) {
    gPaymentPollingStopped = false;
    gActivePollingOrderId = targetOrderId;
    clearPaymentPolling();
    checkPaymentStatus(targetOrderId).then(finished => {
      if (!finished && !gPaymentPollingStopped && gActivePollingOrderId === targetOrderId && !document.hidden && !isPaymentOrderExpired()) {
        scheduleNextPaymentPoll(targetOrderId);
      }
    });
  } else {
    checkPaymentStatus(targetOrderId);
  }
}

function bindPaymentVisibilityListener() {
  if (gPaymentVisBound) return;
  gPaymentVisBound = true;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      clearPaymentPolling();
      abortInFlightPaymentCheck();
      return;
    }
    resumePaymentPollingOnForeground();
  });
  window.addEventListener("focus", () => {
    if (!document.hidden) {
      resumePaymentPollingOnForeground();
    }
  });
  window.addEventListener("pageshow", () => {
    if (!document.hidden) {
      resumePaymentPollingOnForeground();
    }
  });
}

function scheduleNextPaymentPoll(orderId) {
  clearPaymentPolling();
  if (document.hidden || gPaymentPollingStopped || !gActivePollingOrderId || gActivePollingOrderId !== orderId) {
    return;
  }

  if (gPaymentEndTime && (Date.now() + gPaymentClockOffset) >= gPaymentEndTime) {
    stopPaymentPolling();
    return;
  }

  const elapsed = Date.now() - gPaymentPollingStartedAt;
  const interval = elapsed < 30000 ? 5000 : 10000;
  if (interval !== gLastPayPollInterval) {
    gLastPayPollInterval = interval;
    const el = document.getElementById("payPollHint");
    if (el) el.textContent = `Đang tự động kiểm tra thanh toán mỗi ${interval / 1000}s.`;
  }

  gPayPollTimer = setTimeout(async () => {
    if (document.hidden || gPaymentPollingStopped || gActivePollingOrderId !== orderId) return;
    gActivePollAttempts++;
    const finished = await checkPaymentStatus(orderId);
    if (!finished && !gPaymentPollingStopped && gActivePollingOrderId === orderId && !document.hidden) {
      scheduleNextPaymentPoll(orderId);
    }
  }, interval);
}

async function checkPaymentStatus(orderId) {
  if (document.hidden || gPaymentPollingStopped) return false;
  if (gPaymentCheckInFlight) {
    if (Date.now() - gPaymentCheckStartedAt > 12000) {
      abortInFlightPaymentCheck();
    } else {
      return false;
    }
  }
  gPaymentCheckInFlight = true;
  gPaymentCheckStartedAt = Date.now();
  let fetchTimeoutId = null;
  let localCtrl = null;
  try {
    const isCartBatch = Boolean(
      (gCurrentOrder && (gCurrentOrder.is_cart_batch || gCurrentOrder.batch_code) &&
        (gCurrentOrder.order_id === orderId || gCurrentOrder.batch_code === orderId)) ||
      String(orderId || "").startsWith("CART") ||
      String(orderId || "").startsWith("BATCH")
    );
    const statusEndpoint = isCartBatch
      ? `/api/cart/status/${encodeURIComponent(orderId)}`
      : `/api/payment/check/${orderId}`;
    const fetchOpts = { cache: "no-store", headers: orderTokenHeader(orderId) };
    if (typeof AbortController !== "undefined") {
      localCtrl = new AbortController();
      gPaymentCheckAbortCtrl = localCtrl;
      fetchOpts.signal = localCtrl.signal;
      fetchTimeoutId = setTimeout(() => {
        try { localCtrl.abort(); } catch (_) {}
      }, 12000);
    }
    const res = await fetch(statusEndpoint, fetchOpts);
    if (res.status === 404) {
      stopPaymentPolling();
      clearPendingOrder();
      try {
        localStorage.removeItem("dthPaidOrder");
        localStorage.removeItem("dthTrackedOrder");
        window.dthRecentOrders?.remove(orderId);
      } catch (e) {}
      return true;
    }

    const data = await res.json();
    if (!data.success && (data.msg?.includes("không tìm thấy") || data.msg?.includes("not found"))) {
      stopPaymentPolling();
      clearPendingOrder();
      return true;
    }
    if (data.success && data.status) {
      const rawExp = data.expires_at_ms ?? data.expires_at;
      const rawSrv = data.server_time_ms ?? data.server_time;
      if (rawExp && rawSrv) {
        const srvMs = Number(rawSrv);
        const expMs = parseExpiresAtMs(rawExp);
        if (Number.isFinite(srvMs) && srvMs > 0 && expMs > 0) {
          gPaymentClockOffset = srvMs - Date.now();
          gPaymentEndTime = expMs;
          if (gCurrentOrder && (gCurrentOrder.order_id === orderId || gCurrentOrder.order_code === orderId)) {
            gCurrentOrder.expires_at_ms = expMs;
            gCurrentOrder.expires_at = expMs;
            gCurrentOrder.clock_offset = gPaymentClockOffset;
            savePendingOrder(gCurrentOrder);
          }
          renderPaymentCountdown();
          if (!window.paymentCountdown && expMs > Date.now() + gPaymentClockOffset) {
            window.paymentCountdown = gCountdownTimer = setInterval(() => {
              if (document.hidden) return;
              renderPaymentCountdown();
            }, 1000);
          }
        }
      }
      const status = String(data.status || (data.is_paid ? "PAID" : "")).toUpperCase();
      if (data.is_paid || status === "PAID" || status === "COMPLETED") {
        if (localStorage.getItem(`dth_notify_${orderId}`) === "1" && "Notification" in window && Notification.permission === "granted") {
          try { new Notification("DTHub", { body: `Đơn #${orderId} đã ${status === "COMPLETED" ? "hoàn thành" : "thanh toán thành công"}!` }); } catch (_) {}
        }
        clearPendingOrder();
        const paidOrder = data.order
          ? { ...(gCurrentOrder || {}), ...data.order }
          : {
              ...(gCurrentOrder || {}),
              ...data,
              order_id: orderId,
              status: status || "PAID",
              items: data.items || (gCurrentOrder && gCurrentOrder.items) || [],
              gift_urls: data.gift_urls || []
            };
        handlePaymentSuccess(paidOrder);
        stopPaymentPolling();
        return true;
      }
      if (status === "FAILED" || status === "MANUAL_REVIEW") {
        stopPaymentPolling();
        clearPendingOrder();
        if (window.paymentCountdown) { clearInterval(window.paymentCountdown); window.paymentCountdown = null; }
        if (gCountdownTimer) { clearInterval(gCountdownTimer); gCountdownTimer = null; }
        if (data.is_system_dispatching || (data.order && data.order.is_system_dispatching) || data.is_paid) {
          const paidOrder = data.order
            ? { ...(gCurrentOrder || {}), ...data.order }
            : {
                ...(gCurrentOrder || {}),
                ...data,
                order_id: orderId,
                status: status,
                is_system_dispatching: true,
                items: data.items || data.orders || (gCurrentOrder && gCurrentOrder.items) || [],
              };
          handlePaymentSuccess(paidOrder);
          return true;
        }
        const display = document.getElementById("payModalCountdown");
        if (display) display.textContent = "ĐANG ĐIỀU PHỐI";
        showToast(`Hệ thống đã tiếp nhận thanh toán cho đơn #${orderId} và đang điều phối xử lý ưu tiên.`, "info");
        return true;
      }
      if (["EXPIRED", "CANCELLED", "CANCELED", "REFUNDED"].includes(status)) {
        stopPaymentPolling();
        clearPendingOrder();
        if (window.paymentCountdown) { clearInterval(window.paymentCountdown); window.paymentCountdown = null; }
        if (gCountdownTimer) { clearInterval(gCountdownTimer); gCountdownTimer = null; }
        const display = document.getElementById("payModalCountdown");
        const label = status === "EXPIRED" ? "hết hạn" : status === "REFUNDED" ? "được hoàn tiền" : "bị hủy";
        if (display) display.textContent = label.toUpperCase();
        showToast(`Đơn hàng #${orderId} đã ${label}.`, "warning");
        return true;
      }
    }
  } catch (e) {
    // Keep polling after transient network failures or mobile foreground aborts.
  } finally {
    if (fetchTimeoutId) clearTimeout(fetchTimeoutId);
    if (!localCtrl || gPaymentCheckAbortCtrl === localCtrl) {
      gPaymentCheckAbortCtrl = null;
      gPaymentCheckInFlight = false;
      gPaymentCheckStartedAt = 0;
    }
  }
  return false;
}

function startPaymentPolling(orderId) {
  clearPaymentPolling();
  bindPaymentVisibilityListener();
  gPaymentPollingStopped = false;
  gLastPayPollInterval = 0;
  gActivePollingOrderId = orderId;
  gActivePollAttempts = 0;
  gPaymentPollingStartedAt = Date.now();
  checkPaymentStatus(orderId).then(finished => {
    if (!finished && !gPaymentPollingStopped && gActivePollingOrderId === orderId && !document.hidden) {
      scheduleNextPaymentPoll(orderId);
    }
  });
}

function handlePaymentSuccess(order) {
  if (!order || !order.order_id) return;
  order = { ...(gCurrentOrder || {}), ...order };
  gCurrentOrder = order;
  clearPendingOrder();
  stopPaymentPolling();
  if (window.paymentCountdown) { clearInterval(window.paymentCountdown); window.paymentCountdown = null; }
  if (gCountdownTimer) { clearInterval(gCountdownTimer); gCountdownTimer = null; }

  if (hasShownSuccessModal[order.order_id]) {
    return;
  }
  hasShownSuccessModal[order.order_id] = true;

  showToast(`🎉 Thanh toán thành công đơn #${order.order_id}!`, "success");
  playSuccessChime();
  triggerConfetti();
  saveRecentOrder(order);
  clearPendingOrder();
  gVipPaidOrder = order;
  try {
    if (typeof triggerPostPaymentLeaderboardRefresh === "function") {
      triggerPostPaymentLeaderboardRefresh();
    }
  } catch (_) {}
  try {
    localStorage.setItem("dthPaidOrder", JSON.stringify({
      order_id: order.order_id,
      token: order.token || order.video_token || "",
      video_token: order.video_token || order.token || "",
      status: order.status || "PAID"
    }));
  } catch (e) {}

  const modal = document.getElementById("paymentModal");
  if (!modal || modal.style.display === "none") {
    switchTab("lookup");
    const lookupInp = document.getElementById("lookupInput");
    if (lookupInp) lookupInp.value = order.order_id;
    performLookup();
    return;
  }

  // Hide payment details and render instant in-modal guide
  const qrWrap = modal.querySelector(".qr-code-wrapper");
  const bankBox = modal.querySelector(".bank-details-box");
  const footer = modal.querySelector(".modal-footer");
  const succBox = document.getElementById("payModalSuccessBox");

  if (qrWrap) qrWrap.style.display = "none";
  if (bankBox) bankBox.style.display = "none";
  if (footer) footer.style.display = "none";
  const scrollBody = modal.querySelector(".modal-body");
  if (scrollBody) scrollBody.scrollTop = 0;

  const isCartBatch = Boolean(
    order.is_cart_batch ||
    order.batch_code ||
    (gCurrentOrder && (gCurrentOrder.is_cart_batch || gCurrentOrder.batch_code)) ||
    String(order.order_id).startsWith("CART") ||
    String(order.order_id).startsWith("BATCH")
  );
  const giftEntries = collectOrderGiftEntries(order, gCurrentOrder);
  const giftBannerHtml = renderGiftLinksBoxHtml(giftEntries, "Link Quà Tặng Ẩn Danh Đã Sẵn Sàng:");

  const showLocketVip = !isCartBatch && order.show_locket_vip_config === true;
  const cleanUser = cleanLocketUser(order.username || "") || "VIP";
  const moduleUrl = order.signed_module_url || order.module_link || "";
  const shadowScheme = safeHrefUrl(order.shadowrocket_install_url || (moduleUrl ? `shadowrocket://install?module=${encodeURIComponent(moduleUrl)}` : "#"), true);
  const dnsDownloadHref = safeHrefUrl(order.signed_config_url || order.dns_link || `/download-config?u=${encodeURIComponent(cleanUser)}&order_id=${encodeURIComponent(order.order_id)}`, false);

  const voucherBannerHtml = typeof buildVoucherReceiptBannerHtml === "function"
    ? buildVoucherReceiptBannerHtml(order)
    : "";

  if (succBox) {
    window.__lastPaidOrder = order || window.__lastPaidOrder || null;
    succBox.style.display = "block";
    if (isCartBatch) {
      const batchItems = Array.isArray(order.items) ? order.items : (Array.isArray(order.orders) ? order.orders : []);
      const batchItemsHtml = batchItems.length > 0 ? `
        <div style="background: var(--bg-surface-2); border: 1px solid var(--border-subtle); border-radius: 12px; padding: 12px 14px; margin-bottom: 14px; text-align: left; display: flex; flex-direction: column; gap: 6px;">
          ${batchItems.map((it, idx) => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:0.84rem;">
              <span style="font-weight:700;color:var(--text-primary);">${idx + 1}. ${escapeHtmlSafe(it.package_name || it.title || it.service_type || "Dịch vụ")}</span>
              <code style="font-size:0.78rem;color:var(--text-muted);">${escapeHtmlSafe(it.order_id || "")}</code>
            </div>
          `).join("")}
        </div>
      ` : "";
      succBox.innerHTML = `
        <div style="text-align: center; margin-bottom: 18px;">
          <div style="width: 72px; height: 72px; border-radius: 50%; background: linear-gradient(135deg, #10b981 0%, #059669 100%); color: #ffffff; display: inline-flex; align-items: center; justify-content: center; font-size: 2.2rem; margin-bottom: 12px; box-shadow: 0 8px 24px rgba(16, 185, 129, 0.35);">
            <i class="fa-solid fa-circle-check"></i>
          </div>
          <h3 style="font-size: 1.35rem; font-weight: 800; color: var(--text-primary); margin-bottom: 6px;">Thanh Toán Giỏ Hàng Thành Công!</h3>
          <p style="font-size: 0.92rem; color: var(--text-muted);">
            Mã gộp: <strong class="text-gold">#${escapeHtmlSafe(order.order_id)}</strong> • Hệ thống đã kích hoạt tất cả ${batchItems.length || "các"} đơn trong giỏ.
          </p>
        </div>
        ${voucherBannerHtml}
        ${giftBannerHtml}
        ${batchItemsHtml}
        <div style="text-align: center;">
          <button type="button" class="btn-primary-gradient" data-modal-lookup-order="${escapeHtmlSafe(order.order_id)}" style="padding: 12px 24px; font-weight: 700; border-radius: 10px; cursor: pointer;">
            <i class="fa-solid fa-magnifying-glass"></i> Tra Cứu Đơn Hàng
          </button>
          ${renderOrderNotifyActions(order.order_id, window.gTelegramBotUsername || "", order.telegram_start_param || "", order.telegram_link_url || "")}
        </div>
      `;
    } else if (showLocketVip) {
      succBox.innerHTML = `
        <div style="text-align: center; margin-bottom: 20px;">
          <div style="width: 72px; height: 72px; border-radius: 50%; background: linear-gradient(135deg, #10b981 0%, #059669 100%); color: #ffffff; display: inline-flex; align-items: center; justify-content: center; font-size: 2.2rem; margin-bottom: 12px; box-shadow: 0 8px 24px rgba(16, 185, 129, 0.35);">
            <i class="fa-solid fa-circle-check"></i>
          </div>
          <h3 style="font-size: 1.35rem; font-weight: 800; color: var(--text-primary); margin-bottom: 6px;">Thanh Toán & Kích Hoạt Thành Công!</h3>
          <p style="font-size: 0.92rem; color: var(--text-muted);">
            Mã đơn: <strong class="text-gold">#${escapeHtmlSafe(order.order_id)}</strong> • Tài khoản: <strong style="color: var(--text-tint-blue);">@${escapeHtmlSafe(cleanUser)}</strong>
          </p>
        </div>
        ${voucherBannerHtml}
        ${giftBannerHtml}
        <div class="vip-gold-box" style="background: var(--bg-tint-blue); border: 1.5px solid var(--border-tint-blue); border-radius: var(--radius-md); padding: 20px; margin-top: 10px;">
          <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; flex-wrap: wrap; gap: 8px;">
            <div style="display: flex; align-items: center; gap: 8px; font-weight: 800; color: var(--text-tint-blue); font-size: 0.95rem;">
              <i class="fa-solid fa-crown" style="color: var(--text-tint-gold);"></i>
              <span>CẤU HÌNH & MODULE SHADOWROCKET GIỮ GOLD VIP (IOS)</span>
            </div>
            <span class="badge" style="background: var(--bg-tint-emerald); border: 1px solid var(--border-tint-emerald); color: var(--text-tint-emerald); font-weight: 700; padding: 4px 10px; border-radius: 20px;">
              <i class="fa-solid fa-circle-check"></i> ĐÃ KÍCH HOẠT
            </span>
          </div>

          <p style="font-size: 0.88rem; color: var(--text-secondary); margin-bottom: 16px; line-height: 1.55;">
            Đơn hàng Locket Gold đã kích hoạt thành công! Cài đặt ngay Module Shadowrocket All-in-One độc quyền (dth.sgmodule) để mở khóa Gold vĩnh viễn, video dài 60s và khung Widget VIP:
          </p>

          <div style="display: flex; flex-direction: column; gap: 12px;">
            <a href="https://ig.me/m/dth206._?text=T%E1%BA%A3i%20shadowrocket" target="_blank" rel="noopener noreferrer" class="vip-dl-btn btn-ig-shadowrocket" onclick="handleIgShadowrocketClick()">
              <span style="display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1;">
                <i class="fa-brands fa-instagram" style="font-size: 1.25rem; flex-shrink: 0;"></i>
                <span>Nhắn "Tải shadowrocket" tới IG @dth206._ nhận ID Apple</span>
              </span>
              <i class="fa-solid fa-arrow-up-right-from-square" style="flex-shrink: 0;"></i>
            </a>

            <a href="${escapeHtmlSafe(shadowScheme)}" class="vip-dl-btn btn-vip-module" style="background: linear-gradient(135deg, #0284c7 0%, #0369a1 100%) !important; color: #ffffff !important; text-decoration: none;">
              <span style="display: flex; align-items: center; gap: 10px; color: #ffffff !important;">
                <i class="fa-solid fa-bolt" style="color: #fef08a !important; font-size: 1.25rem;"></i>
                <span style="color: #ffffff !important; font-weight: 800;">Cài Thẳng Vào Shadowrocket (1-Click)</span>
              </span>
              <i class="fa-solid fa-arrow-up-right-from-square" style="color: #ffffff !important;"></i>
            </a>

            <button type="button" class="vip-dl-btn btn-vip-copy" data-copy-text="${escapeHtmlSafe(moduleUrl)}" data-copy-msg="Đã sao chép link module Shadowrocket!" style="background: linear-gradient(135deg, #059669 0%, #047857 100%) !important; color: #ffffff !important; border: none !important; cursor: pointer;">
              <span style="display: flex; align-items: center; gap: 10px; color: #ffffff !important;">
                <i class="fa-regular fa-copy" style="font-size: 1.25rem; color: #ffffff !important;"></i>
                <span style="color: #ffffff !important; font-weight: 700;">Sao Chép Link Module: <strong style="color: #a7f3d0 !important;">dth.sgmodule</strong></span>
              </span>
              <i class="fa-solid fa-clone" style="color: #a7f3d0 !important;"></i>
            </button>

            <a href="${escapeHtmlSafe(dnsDownloadHref)}" class="vip-dl-btn btn-vip-gold" style="background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%) !important; color: #ffffff !important; text-decoration: none;">
              <span style="display: flex; align-items: center; gap: 10px; color: #ffffff !important;">
                <i class="fa-brands fa-apple" style="font-size: 1.35rem; color: #ffffff !important;"></i>
                <span style="color: #ffffff !important; font-weight: 700;">Tải File DNS Profile: LocketGold_${escapeHtmlSafe(cleanUser)}.mobileconfig</span>
              </span>
              <i class="fa-solid fa-download" style="color: #ffffff !important;"></i>
            </a>

            <button type="button" class="btn-vip-video" data-video-order-id="${escapeHtmlSafe(order.order_id)}" data-video-token="${escapeHtmlSafe(order.token || order.video_token || "")}" style="">
              <i class="fa-solid fa-circle-play" style="color: var(--text-tint-blue); font-size: 1.15rem;"></i>
              <span>Xem Video Hướng Dẫn Cài Shadowrocket & DNS (30 Giây)</span>
            </button>

            <div style="margin-top: 12px; text-align: center; padding: 10px 14px; background: var(--bg-tint-gold); border-radius: 8px; border: 1px dashed var(--border-tint-gold);">
              <a href="https://locket.cam/dth206" target="_blank" rel="noopener noreferrer" style="color: var(--text-tint-gold); font-weight: 700; text-decoration: none; font-size: 0.88rem; display: inline-flex; align-items: center; gap: 6px;">
                <i class="fa-solid fa-heart" style="color: #ff3366; animation: heartbeat 1.5s infinite; display: inline-block;"></i>
                <span>💛 Nhấn vào đây để kết bạn Locket cùng chủ shop nha: <strong>locket.cam/dth206</strong></span>
              </a>
            </div>
          </div>
        </div>

        <div style="margin-top: 18px; display: flex; gap: 10px; justify-content: center; flex-wrap: wrap;">
          <button type="button" class="btn-secondary" data-modal-lookup-order="${escapeHtmlSafe(order.order_id)}" style="padding: 10px 20px; font-weight: 700; border-radius: 10px; border: 1px solid var(--border-subtle); background: var(--bg-surface-2); color: var(--text-primary); cursor: pointer;">
            <i class="fa-solid fa-magnifying-glass"></i> Mở Trong Trang Tra Cứu Đơn
          </button>

          <button type="button" class="btn-secondary" onclick="openReceiptModal(gCurrentOrder || window.__lastPaidOrder)" style="padding: 10px 18px; font-weight: 700; border-radius: 10px; border: 1.5px solid var(--border-tint-blue); background: var(--bg-tint-blue); color: var(--text-tint-blue); cursor: pointer; display: inline-flex; align-items: center; gap: 6px;">
            <i class="fa-solid fa-receipt"></i> <span>Tạo Biên Lai / Hóa Đơn Điện Tử</span>
          </button>
        </div>
        ${renderOrderNotifyActions(order.order_id, window.gTelegramBotUsername || "", order.telegram_start_param || "", order.telegram_link_url || "")}
      `;
    } else {
      const targetId = order.uid || order.code || order.link || order.target || "—";
      const qtyVal = Number(order.quantity || order.turns || 0);
      const qtyText = qtyVal > 0 ? qtyVal.toLocaleString("vi-VN") : "—";
      const pkgText = order.package_name || "Dịch Vụ Tăng Hot";
      succBox.innerHTML = `
        <div style="text-align: center; margin-bottom: 20px;">
          <div style="width: 72px; height: 72px; border-radius: 50%; background: linear-gradient(135deg, #10b981 0%, #059669 100%); color: #ffffff; display: inline-flex; align-items: center; justify-content: center; font-size: 2.2rem; margin-bottom: 12px; box-shadow: 0 8px 24px rgba(16, 185, 129, 0.35);">
            <i class="fa-solid fa-circle-check"></i>
          </div>
          <h3 style="font-size: 1.35rem; font-weight: 800; color: var(--text-primary); margin-bottom: 6px;">Thanh Toán Thành Công!</h3>
          <p style="font-size: 0.92rem; color: var(--text-muted);">
            Mã đơn: <strong class="text-gold">#${escapeHtmlSafe(order.order_id)}</strong> • Trạng thái: <strong style="color: var(--text-tint-emerald);">Đã chuyển đơn sang hệ thống tự động - Đang tăng Hot</strong>
          </p>
        </div>
        ${voucherBannerHtml}
        ${giftBannerHtml}
        <div style="background: var(--bg-surface-2); border: 1px solid var(--border-subtle); border-radius: 12px; padding: 16px; margin-bottom: 16px; font-size: 0.9rem; line-height: 1.75; text-align: left;">
          <div><strong>Tên gói:</strong> ${escapeHtmlSafe(pkgText)}</div>
          <div><strong>Link / ID mục tiêu:</strong> <code>${escapeHtmlSafe(targetId)}</code></div>
          <div><strong>Số lượng:</strong> ${escapeHtmlSafe(qtyText)}</div>
          <div><strong>Tiến độ:</strong> <span style="color: var(--text-tint-emerald); font-weight: 700;">Đã chuyển đơn sang hệ thống tự động - Đang tăng Hot</span></div>
        </div>
        <div style="text-align: center;">
          <button type="button" class="btn-primary-gradient" data-modal-lookup-order="${escapeHtmlSafe(order.order_id)}" style="padding: 12px 24px; font-weight: 700; border-radius: 10px; cursor: pointer;">
            <i class="fa-solid fa-magnifying-glass"></i> Kiểm Tra Tiến Độ & Bàn Giao
          </button>
          ${renderOrderNotifyActions(order.order_id, window.gTelegramBotUsername || "", order.telegram_start_param || "", order.telegram_link_url || "")}
        </div>
      `;
    }
  }
}

// ==========================================
// 6. LIVE TICKER (SOCIAL PROOF)
// ==========================================
function getCachedRecentTickerItems() {
  if (Array.isArray(gTickerItemsMem) && gTickerItemsMem.length > 0 && gTickerTsMem > 0 && (Date.now() - gTickerTsMem) < TICKER_CACHE_TTL_MS) {
    return gTickerItemsMem;
  }
  try {
    const ts = Number(sessionStorage.getItem(TICKER_CACHE_TS_KEY) || 0);
    if (!Number.isFinite(ts) || ts <= 0 || (Date.now() - ts) >= TICKER_CACHE_TTL_MS) {
      return null;
    }
    const raw = sessionStorage.getItem(TICKER_CACHE_ITEMS_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) && parsed.length > 0 ? parsed : null;
  } catch (_) {
    return null;
  }
}

function initLiveTicker() {
  const clearTickerTimer = () => {
    if (gLiveTickerTimer) {
      clearTimeout(gLiveTickerTimer);
      gLiveTickerTimer = null;
    }
  };
  const scheduleTicker = () => {
    clearTickerTimer();
    if (document.hidden) return;
    if (Date.now() - gClientLastActivityAt > CLIENT_IDLE_PAUSE_MS) {
      gLiveTickerIdlePaused = true;
      return;
    }
    gLiveTickerIdlePaused = false;
    gLiveTickerTimer = setTimeout(() => {
      gLiveTickerTimer = null;
      if (document.hidden) return;
      if (Date.now() - gClientLastActivityAt > CLIENT_IDLE_PAUSE_MS) {
        gLiveTickerIdlePaused = true;
        return;
      }
      fetchRecentTicker();
      scheduleTicker();
    }, TICKER_POLL_INTERVAL_MS);
  };

  ensureClientActivityTracker(() => {
    if (!document.hidden && !gLiveTickerTimer) {
      scheduleTicker();
    }
  });
  gClientLastActivityAt = Date.now();

  if (!document.hidden) {
    fetchRecentTicker();
    scheduleTicker();
  }

  if (!gLiveTickerVisBound) {
    gLiveTickerVisBound = true;
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        clearTickerTimer();
      } else {
        gClientLastActivityAt = Date.now();
        gLiveTickerIdlePaused = false;
        if (!getCachedRecentTickerItems()) {
          fetchRecentTicker();
        }
        scheduleTicker();
      }
    });
    window.addEventListener("pagehide", clearTickerTimer, { passive: true });
  }
}

function isTickerItemBlockedByMaintenance(item) {
  const txt = `${(item && item.user) || ""} ${(item && item.desc) || ""}`.toLowerCase();
  const se = window.gServicesEnabled || {};
  const hlCardMaint = Boolean(
    window.gHotlikeInMaintenance ||
    se.hotlike === false ||
    document.querySelector('#dthServicePicker .dth-svc-card[data-service-card-tab="hotlike"].is-maintenance')
  );
  if (hlCardMaint && /(?:tăng\s*hot|tang\s*hot|followhot|hot\s*liên\s*quân|like\s*liên\s*quân)/i.test(txt)) {
    return true;
  }
  const csCardMaint = Boolean(
    se.chungsuc === false ||
    document.querySelector('#dthServicePicker .dth-svc-card[data-service-card-tab="chungsuc"].is-maintenance')
  );
  if (csCardMaint && /(?:chung\s*sức|mở\s*rương\s*sss|gói\s*tùy\s*chọn)/i.test(txt)) {
    return true;
  }
  if (se.locket === false && /locket|shadowrocket/i.test(txt)) return true;
  if (se.mxh === false && /tiktok|facebook|instagram|mxh/i.test(txt)) return true;
  if (se.premium === false && /premium|canva|netflix|spotify|youtube/i.test(txt)) return true;
  return false;
}


function hideLiveOrderTicker() {
  const ticker = document.getElementById("dthLiveOrderTicker");
  if (ticker) ticker.hidden = true;
}
function renderRealLiveOrderTicker(items) {
  const ticker = document.getElementById("dthLiveOrderTicker");
  const track = document.getElementById("dthLiveOrderTickerTrack");
  if (!ticker || !track) return;
  const valid = items.filter(it => it && it.user && it.desc);
  if (!valid.length) { hideLiveOrderTicker(); return; }
  track.replaceChildren(...valid.slice(0, 6).map(it => {
    const pill = document.createElement("span");
    pill.className = "dth-ticker-pill";
    pill.textContent = `✓ ${it.user} ${it.desc}`;
    return pill;
  }));
  ticker.hidden = false;
}
function fetchRecentTicker() {
  // Do not pop floating toast over Step 1 service cards while user is choosing a service
  if (typeof isLandingStep1 === "function" && isLandingStep1()) {
    return;
  }
  const cachedItems = getCachedRecentTickerItems();
  if (cachedItems) {
    const safeCached = cachedItems.filter((it) => !isTickerItemBlockedByMaintenance(it));
    renderRealLiveOrderTicker(safeCached);
    const item = safeCached[Math.floor(Math.random() * safeCached.length)];
    if (item) showLiveTickerToast(item.user, item.desc);
    return;
  }

  const handleItems = (items) => {
    if (Array.isArray(items) && items.length > 0) {
      const safeItems = items.filter((it) => !isTickerItemBlockedByMaintenance(it));
      if (!safeItems.length) return false;
      renderRealLiveOrderTicker(safeItems);
      gTickerItemsMem = safeItems;
      gTickerTsMem = Date.now();
      if (canPersistPassiveStorage()) {
        try {
          sessionStorage.setItem(TICKER_CACHE_ITEMS_KEY, JSON.stringify(safeItems));
          sessionStorage.setItem(TICKER_CACHE_TS_KEY, String(gTickerTsMem));
        } catch (_) {}
      }
      const item = safeItems[Math.floor(Math.random() * safeItems.length)];
      if (item) showLiveTickerToast(item.user, item.desc);
      return true;
    }
    return false;
  };

  if (canPersistPassiveStorage() && window.DthTrendingPackages && typeof window.DthTrendingPackages.fetchHomeFeed === "function") {
    window.DthTrendingPackages.fetchHomeFeed()
      .then((feed) => {
        const rhItems = feed && feed.recent_history && Array.isArray(feed.recent_history.items)
          ? feed.recent_history.items
          : null;
        if (!handleItems(rhItems)) {
          hideLiveOrderTicker();
        }
      })
      .catch(() => {
        hideLiveOrderTicker();
      });
    return;
  }

  fetch("/api/public/recent-history")
    .then(r => r.json())
    .then(data => {
      if (!handleItems(data && data.success ? data.items : null)) {
        hideLiveOrderTicker();
      }
    })
    .catch(() => {
      hideLiveOrderTicker();
    });
}

function showLiveTickerToast(user, desc) {
  const toast = document.getElementById("liveTickerToast");
  const uElem = document.getElementById("tickerUser");
  const dElem = document.getElementById("tickerDesc");

  if (!toast || !uElem || !dElem) return;

  uElem.textContent = user;
  dElem.textContent = desc;

  toast.classList.remove("hidden");
  toast.style.display = "flex";
  toast.classList.add("show");

  setTimeout(() => {
    toast.classList.remove("show");
    setTimeout(() => {
      toast.style.display = "none";
      toast.classList.add("hidden");
    }, 400);
  }, 5000);
}

// ==========================================
// VIDEO GUIDE MODAL (VIP PAID ONLY)
// ==========================================
function getActiveVipOrder() {
  if (gVipPaidOrder && ["PAID", "PROCESSING", "COMPLETED"].includes(gVipPaidOrder.status)) {
    return gVipPaidOrder;
  }
  if (gCurrentOrder && ["PAID", "PROCESSING", "COMPLETED"].includes(gCurrentOrder.status)) {
    return gCurrentOrder;
  }
  try {
    const saved = JSON.parse(localStorage.getItem("dthPaidOrder") || "null");
    if (saved && saved.order_id && (saved.token || saved.video_token)) {
      return saved;
    }
  } catch (e) {}
  return null;
}

function switchVideoGuideTab(tab) {
  gCurrentVideoTab = tab;
  const tabSr = document.getElementById("btnVideoTabSr") || document.getElementById("btnVideoTabDns");
  const tabMod = document.getElementById("btnVideoTabMod");
  const title = document.getElementById("videoModalTitle");
  const player = document.getElementById("guideVideoPlayer");
  const lockOverlay = document.getElementById("videoLockOverlay");
  const list1 = document.getElementById("videoGuideList1") || document.getElementById("stepsShadowrocket") || document.getElementById("stepsDns");
  const list2 = document.getElementById("videoGuideList2") || document.getElementById("stepsModule");

  const isModuleTab = (tab === "module" || tab === "mod" || tab === "shadowrocket_mod");

  if (isModuleTab) {
    if (tabSr) {
      tabSr.classList.remove("active");
      tabSr.setAttribute("aria-selected", "false");
    }
    if (tabMod) {
      tabMod.classList.add("active");
      tabMod.setAttribute("aria-selected", "true");
    }
    if (title) title.innerHTML = '<i class="fa-solid fa-bolt text-yellow"></i> Video 2: Thêm Module Locket Gold VIP';
    if (list1) {
      list1.style.setProperty("display", "none", "important");
      list1.classList.add("hidden");
    }
    if (list2) {
      list2.style.setProperty("display", "block", "important");
      list2.classList.remove("hidden");
    }
  } else {
    if (tabMod) {
      tabMod.classList.remove("active");
      tabMod.setAttribute("aria-selected", "false");
    }
    if (tabSr) {
      tabSr.classList.add("active");
      tabSr.setAttribute("aria-selected", "true");
    }
    if (title) title.innerHTML = '<i class="fa-solid fa-circle-play text-blue"></i> Video 1: Cài Đặt Shadowrocket';
    if (list1) {
      list1.style.setProperty("display", "block", "important");
      list1.classList.remove("hidden");
    }
    if (list2) {
      list2.style.setProperty("display", "none", "important");
      list2.classList.add("hidden");
    }
  }

  const vipOrder = getActiveVipOrder();
  const igWrap = document.getElementById("videoModalIgWrap");
  if (vipOrder && (vipOrder.token || vipOrder.video_token)) {
    // Unlocked VIP player mode
    if (lockOverlay) lockOverlay.style.display = "none";
    if (igWrap) igWrap.style.display = "block";
    if (player) {
      player.style.display = "block";
      player.onerror = () => {
        if (lockOverlay) lockOverlay.style.display = "flex";
        if (igWrap) igWrap.style.display = "none";
        player.style.display = "none";
        showToast("Quyền truy cập video bị từ chối hoặc video chưa sẵn sàng.", "error");
      };
      const vidType = isModuleTab ? "module" : "shadowrocket";
      const token = vipOrder.video_token || vipOrder.token;
      const videoUrl = `/api/video/guide?type=${vidType}&order_id=${encodeURIComponent(vipOrder.order_id)}&token=${encodeURIComponent(token)}`;

      if (player.getAttribute("data-current-src") !== videoUrl) {
        player.pause();
        player.setAttribute("data-current-src", videoUrl);
        player.setAttribute("src", videoUrl);
        player.load();
      }
    }
  } else {
    // Locked VIP mode for non-paid guests
    if (igWrap) igWrap.style.display = "none";
    if (player) {
      player.pause();
      player.removeAttribute("src");
      player.removeAttribute("data-current-src");
      player.load();
      player.style.display = "none";
    }
    if (lockOverlay) lockOverlay.style.display = "flex";
  }
}

function openVideoGuideModal(orderIdOrTab = "shadowrocket", token = "") {
  const modal = document.getElementById("videoModal");
  if (!modal) return;

  let targetTab = "shadowrocket";
  if (typeof orderIdOrTab === "string" && (orderIdOrTab === "shadowrocket" || orderIdOrTab === "module" || orderIdOrTab === "dns")) {
    targetTab = (orderIdOrTab === "dns" ? "shadowrocket" : orderIdOrTab);
  } else if (orderIdOrTab && typeof orderIdOrTab === "string" && orderIdOrTab.length >= 4) {
    gVipPaidOrder = {
      order_id: orderIdOrTab,
      token: token || "",
      video_token: token || "",
      status: "PAID"
    };
    try {
      localStorage.setItem("dthPaidOrder", JSON.stringify(gVipPaidOrder));
    } catch (e) {}
  }

  openModal("videoModal");
  switchVideoGuideTab(targetTab);
}

function closeVideoGuideModal() {
  const player = document.getElementById("guideVideoPlayer");
  if (player) {
    player.pause();
    player.removeAttribute("src");
    player.removeAttribute("data-current-src");
    player.load();
  }
  closeModal("videoModal");
}

// ==========================================
// HELPERS
// ==========================================
function copyToClipboard(textOrElemId, customMsg, triggerBtn = null) {
  let msgText = customMsg;
  let btnEl = triggerBtn;
  if (!btnEl && customMsg && typeof customMsg === "object" && customMsg.nodeType === 1) {
    btnEl = customMsg;
    msgText = undefined;
  }
  if (
    !btnEl &&
    typeof window !== "undefined" &&
    window.event &&
    window.event.target &&
    typeof window.event.target.closest === "function"
  ) {
    btnEl = window.event.target.closest("button, [role='button'], .btn-copy");
  }
  let text = String(textOrElemId ?? "");
  const el = text ? document.getElementById(textOrElemId) : null;
  if (el) {
    text = (el.textContent || el.value || "").trim();
  }
  const onCopied = () => {
    showToast(msgText || `Đã sao chép: "${text}"`, "success");
    if (btnEl && btnEl.classList) {
      if (!btnEl.dataset.origCopyHtml) {
        btnEl.dataset.origCopyHtml = btnEl.innerHTML;
      }
      if (btnEl._dthCopyTimer) {
        clearTimeout(btnEl._dthCopyTimer);
      }
      const copiedLabel = typeof btnEl.getAttribute === "function"
        ? String(btnEl.getAttribute("data-copied-label") || "").trim()
        : "";
      btnEl.classList.add("is-copied-btn");
      btnEl.innerHTML = copiedLabel
        ? `<i class="fa-solid fa-check"></i> ${escapeHtmlSafe(copiedLabel)}`
        : '<i class="fa-solid fa-check"></i> Đã sao chép ✓';
      btnEl._dthCopyTimer = setTimeout(() => {
        btnEl.classList.remove("is-copied-btn");
        if (btnEl.dataset.origCopyHtml) {
          btnEl.innerHTML = btnEl.dataset.origCopyHtml;
        }
      }, 2000);
    }
  };
  const fallbackCopy = () => {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, ta.value.length);
      const ok = document.execCommand && document.execCommand("copy");
      document.body.removeChild(ta);
      if (ok) {
        onCopied();
        return;
      }
    } catch (_) {}
    showToast("Không thể tự động sao chép, vui lòng copy thủ công.", "info");
  };

  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    navigator.clipboard.writeText(text).then(onCopied).catch(fallbackCopy);
  } else {
    fallbackCopy();
  }
}

function copyRawAmount(triggerBtn = null) {
  if (!gCurrentOrder) return;
  const btn =
    triggerBtn ||
    (typeof window !== "undefined" &&
    window.event &&
    window.event.target &&
    typeof window.event.target.closest === "function"
      ? window.event.target.closest("button, [role='button'], .btn-copy")
      : null);
  copyToClipboard(
    String(gCurrentOrder.amount),
    `Đã sao chép số tiền: ${formatDthPrice(Number(gCurrentOrder.amount || 0))}`,
    btn
  );
}

function showToast(message, type = "info") {
  let container = document.getElementById("toastContainer");
  if (!container && document.body) {
    container = document.createElement("div");
    container.id = "toastContainer";
    container.className = "toast-container dth-toast-stack";
    document.body.appendChild(container);
  }
  if (!container) return;
  container.classList.add("dth-toast-stack");
  const safeType = ["info", "success", "error", "warning"].includes(String(type)) ? String(type) : "info";
  while (container.children.length >= 3) {
    container.firstElementChild.remove();
  }
  const toast = document.createElement("div");
  toast.className = `toast toast-${safeType} dth-toast`;

  let icon = "fa-circle-info";
  if (safeType === "success") icon = "fa-circle-check";
  if (safeType === "error") icon = "fa-triangle-exclamation";
  if (safeType === "warning") icon = "fa-triangle-exclamation";

  toast.innerHTML = `<i class="fa-solid ${icon}"></i> <span>${escapeHtmlSafe(message)}</span>`;
  container.appendChild(toast);

  setTimeout(() => {
    toast.classList.add("fade-out");
    setTimeout(() => toast.remove(), 260);
  }, 2000);
}


// ==========================================
// 4. CHỢ PREMIUM (GIAO DIỆN & LUỒNG THEO D:\dth\logo)
// ==========================================
function copyBankNumber(text) {
  if (!text) return;
  navigator.clipboard.writeText(text).then(() => {
    showToast(`Đã sao chép: ${text}`, "success");
  }).catch(() => {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    showToast(`Đã sao chép: ${text}`, "success");
  });
}

function pasteToCartTarget() {
  navigator.clipboard.readText().then(text => {
    const input = document.getElementById("cartTargetInput");
    if (input && text) {
      input.value = text.trim();
      showToast("Đã dán thông tin!", "info");
    }
  }).catch(() => {
    showToast("Vui lòng tự nhập vào ô.", "info");
  });
}

function applyMarketEnabledState(isEnabled) {
  syncLookupPremiumDescription(Boolean(isEnabled));

  // 1. Ẩn/Hiện nút Tab trên thanh điều hướng máy tính (Desktop Header & Side Drawer)
  document.querySelectorAll('.service-tab-btn[data-tab="premium"], .dth-drawer-tab-btn[data-tab="premium"]').forEach(el => {
    if (isEnabled) {
      el.style.removeProperty('display');
      el.querySelectorAll('.badge-maintenance').forEach(b => b.remove());
    } else {
      el.style.setProperty('display', 'none', 'important');
    }
  });

  // 2. Ẩn/Hiện nút Tab trên thanh điều hướng chân trang (Mobile Bottom Nav)
  document.querySelectorAll('.mobile-bottom-nav-btn[data-tab="premium"]').forEach(el => {
    if (isEnabled) {
      el.style.removeProperty('display');
      el.querySelectorAll('.badge-maintenance').forEach(b => b.remove());
    } else {
      el.style.setProperty('display', 'none', 'important');
    }
  });

  // 3. Xử lý hiển thị bên trong Panel Chợ Premium
  const maintPanel = document.getElementById("panel-premium-maintenance");
  if (isEnabled && maintPanel) {
    maintPanel.classList.remove("active");
    maintPanel.style.setProperty('display', 'none', 'important');
  }

  const panel = document.getElementById("panel-premium");
  if (panel) {
    const orderGrid = panel.querySelector(".order-grid");
    const filterGroup = document.getElementById("premPlatformFilter");
    const heroSec = panel.querySelector(".hero-premium");

    let closedBanner = document.getElementById("premClosedBanner");
    if (!isEnabled) {
      if (orderGrid) orderGrid.style.setProperty('display', 'none', 'important');
      if (filterGroup) filterGroup.style.setProperty('display', 'none', 'important');
      if (heroSec) heroSec.style.setProperty('display', 'none', 'important');

      if (!closedBanner) {
        closedBanner = document.createElement("div");
        closedBanner.id = "premClosedBanner";
        closedBanner.className = "hero-section hero-premium";
        closedBanner.style.cssText = "margin-top: 10px; text-align: center;";
        closedBanner.innerHTML = `
          <div class="hero-badge" style="background: var(--bg-tint-rose); color: var(--text-tint-rose); border: 1px solid var(--border-tint-rose); display: inline-flex; align-items: center; gap: 6px; padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: 0.85rem;">
            <i class="fa-solid fa-store-slash"></i> TẠM NGƯNG DỊCH VỤ
          </div>
          <h1 class="hero-title" style="margin-top: 12px; font-size: 1.85rem; font-weight: 900; color: var(--text-primary);">Chợ Dịch Vụ Premium Tạm Đóng</h1>
          <p class="hero-desc" style="max-width: 580px; margin: 10px auto 0; font-size: 0.95rem; color: var(--text-muted); line-height: 1.6;">
            Hệ thống đang bảo trì và cập nhật kho tài khoản. Quý khách vui lòng quay lại sau ít phút hoặc nhắn tin Zalo hỗ trợ!
          </p>
        `;
        panel.prepend(closedBanner);
      } else {
        closedBanner.style.removeProperty('display');
      }

      // Nếu khách đang mở tab #premium, tự động chuyển mượt sang tab dịch vụ đang hoạt động
      if (window.location.hash === "#premium") {
        const firstActiveBtn = document.querySelector(".service-tab-btn:not([data-tab='premium']):not([style*='display: none'])");
        if (firstActiveBtn && firstActiveBtn.dataset.tab) {
          switchTab(firstActiveBtn.dataset.tab);
        }
      }
    } else {
      if (closedBanner) closedBanner.style.setProperty('display', 'none', 'important');
      if (maintPanel) {
        maintPanel.classList.remove("active");
        maintPanel.style.setProperty('display', 'none', 'important');
      }
      if (orderGrid) orderGrid.style.removeProperty('display');
      if (filterGroup) filterGroup.style.removeProperty('display');
      if (heroSec) heroSec.style.removeProperty('display');
    }
  }
}

function applyPremiumData(data, saveCache = true) {
  if (!data || !data.success) return;
  if (saveCache) {
    writeStoredCatalogCache(
      PREMIUM_CACHE_STORAGE_KEY,
      PREMIUM_CACHE_TS_STORAGE_KEY,
      PREMIUM_CACHE_VER_STORAGE_KEY,
      data
    );
  }
  const isMarketEnabled = (data.market_enabled !== false);
  window.gPremiumStockVault = (data && data.stock_vault) || window.gPremiumStockVault || null;
  applyMarketEnabledState(isMarketEnabled);
  if (isMarketEnabled && data.services) {
    gPremiumServices = data.services;
    renderPremiumPlatforms();
  }
}

function ensurePremiumServicesLoaded(force = false) {
  const panel = document.getElementById("panel-premium");
  if (!panel && !force) return Promise.resolve(gPremiumServices);
  if (!force && gTabDataLoaded.premium) return Promise.resolve(gPremiumServices);
  if (!force && gTabDataLoading.premium && gPremServicesPromise) return gPremServicesPromise;

  if (!force) {
    const cached = readStoredCatalogCache(
      PREMIUM_CACHE_STORAGE_KEY,
      PREMIUM_CACHE_TS_STORAGE_KEY,
      PREMIUM_CACHE_VER_STORAGE_KEY,
      120000
    );
    if (cached && cached.success) {
      applyPremiumData(cached, false);
      gTabDataLoaded.premium = true;
      return Promise.resolve(gPremiumServices);
    }
    try {
      const legacyRaw = sessionStorage.getItem("dth_premium_services");
      const legacyTs = sessionStorage.getItem("dth_premium_services_ts");
      if (legacyRaw && legacyTs && (Date.now() - parseInt(legacyTs, 10) < 120000)) {
        const legacyData = JSON.parse(legacyRaw);
        const itemVer = String((legacyData && legacyData.catalog_version) || "").trim();
        const expectedVer = String(gKnownCatalogVersion || "").trim();
        if (legacyData && legacyData.success && (!expectedVer || !itemVer || itemVer === expectedVer)) {
          applyPremiumData(legacyData, false);
          gTabDataLoaded.premium = true;
          return Promise.resolve(gPremiumServices);
        }
      }
    } catch (_) {}
  }

  gTabDataLoading.premium = true;
  gPremServicesPromise = (force ? fetch("/api/premium/services?fresh=1") : fetch("/api/premium/services"))
    .then(r => r.json())
    .then(data => {
      if (data && data.success) {
        applyPremiumData(data, true);
        gTabDataLoaded.premium = true;
      }
      return gPremiumServices;
    })
    .catch(err => {
      console.error("Error loading premium services:", err);
      return gPremiumServices;
    })
    .finally(() => {
      gTabDataLoading.premium = false;
      gPremServicesPromise = null;
    });
  return gPremServicesPromise;
}

function validatePremiumTarget(value, svc) {
  const target = String(value ?? "").trim();
  const label = String(svc?.input_label || "").toLowerCase();
  const inputType = String(svc?.input_type || "").toLowerCase(); // set by the catalog; the label is the fallback
  const email = /^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/.test(target);
  if (!target || target.length < 3 || target.length > 256 || /[<>]/.test(target)) return false;
  if (target.includes("@")) return email;
  if (inputType === "email") return false;
  if (inputType === "email_or_zalo") return validateVnZaloValue(target).ok;
  if (inputType === "account") return !/\s/.test(target);
  if (label.includes("email") && !/(hoặc|or).*?(zalo|tài khoản|account|username)|(tài khoản|account|username)\s*\/|\/\s*(tài khoản|account|username)/i.test(label)) return false;
  if (label.includes("zalo") && label.includes("email")) return validateVnZaloValue(target).ok;
  return !/\s/.test(target);
}

function initPremium() {
  const panel = document.getElementById("panel-premium");
  if (!panel) return;

  const btnPaste = document.getElementById("btnPastePremTarget") || document.getElementById("btnPasteCartTarget");
  if (btnPaste && !btnPaste.matches('[data-action="paste"][data-target]')) {
    btnPaste.addEventListener("click", pasteToPremTarget);
  }
  const targetInput = document.getElementById("premTargetInput");
  if (targetInput && !targetInput.dataset.validBound) {
    targetInput.dataset.validBound = "1";
    targetInput.addEventListener("input", () => {
      const val = targetInput.value.trim();
      setInputValidationState(
        targetInput,
        val ? validatePremiumTarget(val, gPremiumServices[gSelectedPremPlatform]) : null,
        val && !validatePremiumTarget(val, gPremiumServices[gSelectedPremPlatform]) ? "Vui lòng nhập email hoặc tài khoản hợp lệ theo yêu cầu của gói." : ""
      );
    });
  }

  // Hydrate immediately from SSR window.gInitialPremiumServices so ?tab=premium is NEVER blank,
  // then refresh /api/premium/services in background for live Stock Vault availability.
  if (
    window.gInitialPremiumServices &&
    typeof window.gInitialPremiumServices === "object" &&
    Object.keys(window.gInitialPremiumServices).length > 0 &&
    (!gPremiumServices || Object.keys(gPremiumServices).length === 0)
  ) {
    gPremiumServices = window.gInitialPremiumServices;
    renderPremiumPlatforms();
  }

  const hasServerFlag = Boolean(
    window.gServicesEnabled && typeof window.gServicesEnabled.premium === "boolean"
  );
  if (hasServerFlag) {
    applyMarketEnabledState(window.gServicesEnabled.premium !== false);
    if (window.gServicesEnabled.premium !== false) {
      ensurePremiumServicesLoaded(false);
    }
  } else {
    ensurePremiumServicesLoaded(false);
  }
}

function pasteToPremTarget() {
  const targetInput = document.getElementById("premTargetInput") || document.getElementById("cartTargetInput");
  if (!targetInput) return;
  navigator.clipboard.readText().then(text => {
    if (text) {
      targetInput.value = text.trim();
      showToast("Đã dán thông tin!", "success");
    }
  }).catch(() => {
    showToast("Vui lòng tự nhập vào ô.", "info");
  });
}

function renderPremiumPlatforms() {
  const filterWrap = document.getElementById("premPlatformFilter");
  if (!filterWrap) return;

  const hasLivePackage = (svc) => {
    const pk = (svc && svc.packages) || {};
    return Object.keys(pk).some(id => pk[id] && pk[id].active !== false && Number(pk[id].price || 0) > 0);
  };
  // Hiển thị đầy đủ tất cả nền tảng đang bật (Canva, Netflix, Spotify, YouTube...), ưu tiên chọn mặc định nền tảng có gói đang bán
  const activeSids = Object.keys(gPremiumServices).filter(k => gPremiumServices[k] && gPremiumServices[k].active !== false);
  const livePkgSids = activeSids.filter(k => hasLivePackage(gPremiumServices[k]));
  const sids = activeSids;
  const orderGrid = document.querySelector("#panel-premium .order-grid");
  const premSkel = document.getElementById("premSkeletonBox");
  if (premSkel) premSkel.hidden = true;
  if (orderGrid) {
    orderGrid.hidden = false;
    orderGrid.removeAttribute("aria-busy");
  }
  const heroTitle = document.querySelector("#panel-premium .hero-title");
  if (heroTitle && sids.length) {
    const names = sids.slice(0, 4).map(k => String(gPremiumServices[k].name || k).replace(/\s*Premium$/i, "").trim()).filter(Boolean);
    if (names.length) heroTitle.textContent = `Mua Bản Quyền ${names.join(" • ")}${sids.length > 4 ? " • …" : ""}`;
  }

  if (sids.length === 0) {
    if (heroTitle) heroTitle.textContent = "Chợ Ứng Dụng Bản Quyền Chính Chủ";
    filterWrap.innerHTML = `
      <div style="text-align: center; width: 100%; padding: 26px 16px; background: var(--bg-surface-2); border: 1.5px dashed var(--border-strong); border-radius: 14px; margin-bottom: 20px;">
        <i class="fa-solid fa-box-open text-muted" style="font-size: 2rem; margin-bottom: 8px; display: block; color: var(--text-muted);"></i>
        <div style="font-weight: 700; color: var(--text-primary); font-size: 1rem;">Hiện tại các dịch vụ trong chợ đang tạm ngưng nhận đơn mới.</div>
        <div style="font-size: 0.85rem; color: var(--text-muted); margin-top: 4px;">Quý khách vui lòng quay lại sau hoặc liên hệ Zalo hỗ trợ!</div>
      </div>
    `;
    if (orderGrid) {
      orderGrid.hidden = true;
      orderGrid.removeAttribute("aria-busy");
      orderGrid.removeAttribute("data-prem-awaiting");
      orderGrid.style.setProperty("display", "none", "important");
    }
    return;
  }

  if (orderGrid) {
    orderGrid.hidden = false;
    orderGrid.removeAttribute("aria-busy");
    orderGrid.removeAttribute("data-prem-awaiting");
    orderGrid.style.removeProperty("display");
  }
  const preferredSid = (gSelectedPremPlatform && sids.includes(gSelectedPremPlatform))
    ? gSelectedPremPlatform
    : (livePkgSids[0] || sids[0]);
  filterWrap.innerHTML = "";
  sids.forEach((sid) => {
    const svc = gPremiumServices[sid];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `platform-pill ${sid === preferredSid ? "active" : ""}`;
    btn.dataset.platform = sid;
    const icon = String(svc.icon || "fa-solid fa-gem").replace(/[^a-zA-Z0-9 _-]/g, "");
    btn.innerHTML = `<i class="${escapeHtmlSafe(icon)}"></i> <span>${escapeHtmlSafe(svc.name)}</span>`;
    btn.addEventListener("click", () => selectPremiumPlatform(sid));
    filterWrap.appendChild(btn);
  });

  if (preferredSid) {
    selectPremiumPlatform(preferredSid);
  }
}

function selectPremiumPlatform(sid) {
  const svc = gPremiumServices[sid];
  if (!svc) return;

  gSelectedPremPlatform = sid;

  // Active pill state
  document.querySelectorAll("#premPlatformFilter .platform-pill").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.platform === sid);
  });

  // Form title
  const formTitle = document.getElementById("premFormTitle");
  if (formTitle) {
    formTitle.textContent = `Đăng Ký Bản Quyền ${svc.name}`;
  }

  // Label & placeholder & hint for target
  const targetLabel = document.getElementById("premTargetLabel");
  if (targetLabel) {
    targetLabel.innerHTML = `<span class="step-num">2</span> ${escapeHtmlSafe(svc.input_label || "Email / Tài Khoản Nhận Bản Quyền")} <span class="req">*</span>`;
  }

  const targetInput = document.getElementById("premTargetInput");
  if (targetInput) {
    targetInput.placeholder = svc.input_placeholder || "Nhập Email hoặc Tài khoản nhận...";
    const label = String(svc.input_label || "").toLowerCase();
    targetInput.type = label.includes("email") && !/(hoặc|or).*?(zalo|tài khoản|account|username)/i.test(label) ? "email" : "text";
    targetInput.maxLength = 256;
    const reuseLabel = document.getElementById("premReuseZaloLabel");
    const reuse = document.getElementById("premReuseZalo");
    const contact = document.getElementById("premZaloInput");
    const acceptsZalo = /(zalo|số điện thoại|phone)/i.test(label);
    if (reuseLabel && reuse && contact) {
      reuseLabel.hidden = !acceptsZalo;
      reuse.checked = false;
      targetInput.readOnly = false;
      const syncReuse = () => {
        targetInput.readOnly = acceptsZalo && reuse.checked;
        if (targetInput.readOnly) {
          targetInput.value = contact.value;
          targetInput.dispatchEvent(new Event("input", {bubbles:true}));
        }
      };
      reuse.onchange = syncReuse;
      contact.oninput = syncReuse;
    }
    if (targetInput.value.trim()) targetInput.dispatchEvent(new Event("input", { bubbles: true }));
  }

  const targetHint = document.getElementById("premTargetHint");
  if (targetHint) {
    targetHint.innerHTML = `<i class="fa-solid fa-shield-halved text-green"></i> ${escapeHtmlSafe(svc.guide_note || "Chỉ cần gửi Email/Tài khoản, tuyệt đối KHÔNG cần mật khẩu.")}`;
  }

  // Features list
  const featTitle = document.getElementById("premFeaturesTitle");
  if (featTitle) {
    featTitle.innerHTML = `<i class="fa-solid fa-crown text-gold"></i> Đặc Quyền ${escapeHtmlSafe(svc.name)}`;
  }
  const featList = document.getElementById("premFeaturesList");
  if (featList) {
    featList.innerHTML = (svc.features || [
      "Bản quyền chính chủ 100%, bảo hành trọn đời gói",
      "Kích hoạt tự động hoặc bàn giao siêu tốc 24/7",
      "Hỗ trợ tận tình qua Zalo & Telegram"
    ]).map(f => `<li><i class="fa-solid fa-circle-check text-green"></i> <span>${escapeHtmlSafe(f)}</span></li>`).join("");
  }

  // Render Packages Grid
  const pkgGrid = document.getElementById("premPackagesGrid");
  if (!pkgGrid) return;

  pkgGrid.innerHTML = "";
  const pkgs = svc.packages || {};
  const pkgKeys = Object.keys(pkgs).filter(k => pkgs[k] && pkgs[k].active !== false && Number(pkgs[k].price || 0) > 0);

  if (pkgKeys.length === 0) {
    const safeRestockKey = escapeHtmlSafe(`premium:${String(sid || "").toLowerCase()}`);
    const safeRestockLbl = escapeHtmlSafe(svc.name || sid);
    pkgGrid.innerHTML = `
      <div style="grid-column:1 / -1;padding:16px;border-radius:14px;border:1.5px dashed var(--border-strong);background:var(--bg-surface-2);display:flex;flex-direction:column;gap:8px;">
        <div style="font-weight:700;color:var(--text-primary);font-size:0.92rem;">Dịch vụ ${safeRestockLbl} đang tạm hết gói giao ngay.</div>
        <div style="font-size:0.82rem;color:var(--text-muted);">Đăng ký để Bot Telegram @huonglyai_bot hoặc Email báo ngay khi có hàng lại!</div>
        <div><button type="button" class="dth-prem-restock-btn" data-restock-alert-key="${safeRestockKey}" data-restock-label="${safeRestockLbl}">🔔 Báo có hàng lại</button></div>
      </div>
    `;
    gSelectedPremPkg = "";
    updatePremiumSummary();
    return;
  }

  pkgKeys.forEach((k, idx) => {
    const p = pkgs[k];
    const card = document.createElement("div");
    card.className = `pkg-card prem-pkg-card ${idx === 0 ? "active" : ""}`;
    card.dataset.pkgId = k;
    const pkgPriceNum = Number(p.price || 0);
    const formattedPrice = pkgPriceNum > 0
      ? formatDthPrice(pkgPriceNum)
      : (p.price_formatted || "0đ");

    let stockRowHtml = "";
    const svMap = (window.gPremiumStockVault && window.gPremiumStockVault.by_premium_key) || null;
    if (svMap) {
      const sidLow = String(sid || "").toLowerCase();
      const kLow = String(k || "").toLowerCase();
      const svEntry = svMap[`${sidLow}:${kLow}`] || svMap[`${sidLow}_${kLow}`] || svMap[kLow] || svMap[sidLow] || null;
      if (svEntry) {
        const availCnt = Number(svEntry.available_stock || 0);
        if (availCnt > 0 && !(p.stock !== undefined && p.stock !== null && String(p.stock).trim() !== "" && Number(p.stock) <= 0)) {
          stockRowHtml = `<div class="dth-prem-stock-row"><span class="dth-prem-stock-pill is-in">⚡ Giao tự động ngay (${availCnt} sẵn kho)</span></div>`;
        } else if (svEntry.unlimited === true && !(p.stock !== undefined && p.stock !== null && String(p.stock).trim() !== "" && Number(p.stock) <= 0)) {
          stockRowHtml = '<div class="dth-prem-stock-row"><span class="dth-prem-stock-pill is-in">Có thể đặt · bàn giao qua hỗ trợ</span></div>';
        } else {
          const alertKey = escapeHtmlSafe(svEntry.alert_key || `premium:${sidLow}:${kLow}`);
          const alertLbl = escapeHtmlSafe(`${svc.name} - ${p.name || p.duration || k}`);
          stockRowHtml = `<div class="dth-prem-stock-row"><span class="dth-prem-stock-pill is-out">Tạm hết kho tự động</span><button type="button" class="dth-prem-restock-btn" data-restock-alert-key="${alertKey}" data-restock-label="${alertLbl}">🔔 Báo có hàng lại</button></div>`;
        }
      }
    }

    if (!stockRowHtml && p.stock !== undefined && p.stock !== null && String(p.stock).trim() !== "" && Number(p.stock) <= 0) {
      stockRowHtml = '<div class="dth-prem-stock-row"><span class="dth-prem-stock-pill is-out">Hết hàng</span></div>';
    }
    card.innerHTML = `
      <div class="pkg-header">
        <span class="pkg-duration">${escapeHtmlSafe(p.duration || p.name)}</span>
        ${p.badge && pkgKeys.length > 1 ? `<span class="pkg-badge">${escapeHtmlSafe(p.badge)}</span>` : ""}
      </div>
      <div class="pkg-price" ${pkgPriceNum > 0 ? `data-vnd="${pkgPriceNum}"` : ""}>${escapeHtmlSafe(formattedPrice)}</div>
      <div class="pkg-name">${escapeHtmlSafe(p.name || "")}</div>
      ${p.desc ? `<div class="pkg-desc" style="font-size: 0.8rem; color: var(--text-muted); margin-top: 4px; line-height: 1.3;">${escapeHtmlSafe(p.desc)}</div>` : ""}
      ${stockRowHtml}
    `;
    card.addEventListener("click", () => selectPremiumPackage(k));
    pkgGrid.appendChild(card);
  });

  // Select first package
  selectPremiumPackage(pkgKeys[0]);
}

function selectPremiumPackage(pkgId) {
  const svc = gPremiumServices[gSelectedPremPlatform];
  if (!svc) return;

  const pkg = (svc.packages || {})[pkgId];
  if (!pkg) return;

  gSelectedPremPkg = pkgId;

  document.querySelectorAll("#premPackagesGrid .pkg-card.prem-pkg-card").forEach(card => {
    card.classList.toggle("active", card.dataset.pkgId === pkgId);
  });

  updatePremiumSummary();
}

function syncPremiumStockCTA() {
  const button = document.getElementById("btnSubmitPremium");
  const add = document.getElementById("btnAddPremiumToCart");
  const out = isSelectedPremiumOutOfStock();
  if (button) {
    const label = button.querySelector("span");
    if (out && !button.dataset.restockLabel) {
      button.dataset.restockLabel = label?.textContent || "Thanh toán ngay";
      button.type = "button";
      button.onclick = () => openSelectedPremiumRestock();
      if (label) label.textContent = "🔔 Báo khi có hàng";
    } else if (!out && button.dataset.restockLabel) {
      if (label) label.textContent = button.dataset.restockLabel;
      button.type = "submit";
      button.onclick = null;
      delete button.dataset.restockLabel;
    }
  }
  if (add) add.disabled = out;
}

function openSelectedPremiumRestock() {
  const svc = gPremiumServices[gSelectedPremPlatform];
  const pkg = svc?.packages?.[gSelectedPremPkg];
  const alertKey = `premium:${String(gSelectedPremPlatform).toLowerCase()}:${String(gSelectedPremPkg).toLowerCase()}`;
  window.DTHRevenueAutomation?.openRestockAlertModal(alertKey, `${svc?.name || ""} - ${pkg?.name || ""}`);
}

function updatePremiumSummary() {
  syncPremiumStockCTA();
  const svc = gPremiumServices[gSelectedPremPlatform];
  const pkg = svc ? (svc.packages || {})[gSelectedPremPkg] : null;

  const summarySvc = document.getElementById("premSummaryService");
  const summaryPkg = document.getElementById("premSummaryPkg");
  const summaryDuration = document.getElementById("premSummaryDuration");
  const summaryTotal = document.getElementById("premSummaryTotal");
  const stickySvc = document.getElementById("premStickyService");
  const stickyPkg = document.getElementById("premStickyPkg");
  const stickyTotal = document.getElementById("premStickyTotal");

  if (!svc || !pkg) {
    window.gPremSubtotal = 0;
    window.gPremLastDisplayPrice = 0;
    if (typeof renderVoucherSummaryRow === "function") renderVoucherSummaryRow("prem", 0);
    if (summarySvc) summarySvc.textContent = "--";
    if (summaryPkg) summaryPkg.textContent = "--";
    if (summaryDuration) summaryDuration.textContent = "--";
    if (summaryTotal) setElementVndPrice(summaryTotal, 0);
    if (stickySvc) stickySvc.textContent = "--";
    if (stickyPkg) stickyPkg.textContent = "--";
    if (stickyTotal) setElementVndPrice(stickyTotal, 0);
    if (typeof syncMobileStickyCheckout === "function") syncMobileStickyCheckout();
    return;
  }

  const pNum = Number(pkg.price) || 0;
  window.gPremSubtotal = pNum;
  const voucherInfo = typeof renderVoucherSummaryRow === "function"
    ? renderVoucherSummaryRow("prem", pNum)
    : { disc: 0, finalAmt: pNum };
  window.gPremLastDisplayPrice = voucherInfo.finalAmt;
  const pkgLabel = pkg.name || pkg.duration || "Gói";
  if (summarySvc) summarySvc.textContent = svc.name;
  if (summaryPkg) summaryPkg.textContent = pkgLabel;
  if (summaryDuration) summaryDuration.textContent = pkg.duration || pkg.name || "--";
  if (summaryTotal) {
    if (voucherInfo.finalAmt === 0 && voucherInfo.disc > 0) {
      setElementVndPrice(summaryTotal, 0, { suffix: " (Thanh toán bằng Voucher)" });
    } else {
      setElementVndPrice(summaryTotal, voucherInfo.finalAmt);
    }
  }
  if (stickySvc) stickySvc.textContent = svc.name;
  if (stickyPkg) stickyPkg.textContent = pkgLabel;
  if (stickyTotal) setElementVndPrice(stickyTotal, voucherInfo.finalAmt);
  if (typeof syncMobileStickyCheckout === "function") {
    syncMobileStickyCheckout();
  }
}

function updatePremVoucherSummary() {
  updatePremiumSummary();
}

async function submitPremiumOrder() {
  if (isPremSubmitting) return;
  const svc = gPremiumServices[gSelectedPremPlatform];
  if (!svc) {
    showToast("Vui lòng chọn 1 dịch vụ bản quyền!", "error");
    return;
  }

  if (!gSelectedPremPkg) {
    showToast("Vui lòng chọn gói thời hạn!", "error");
    return;
  }

  const pkg = (svc.packages || {})[gSelectedPremPkg];
  if (!pkg) {
    showToast("Gói đã chọn không hợp lệ, vui lòng chọn lại!", "error");
    return;
  }

  if (isSelectedPremiumOutOfStock()) {
    showToast("Gói hiện đã hết hàng. Vui lòng chọn gói khác.", "warning");
    return;
  }

  const targetInput = document.getElementById("premTargetInput");
  const zaloInput = document.getElementById("premZaloInput");
  const noteInput = document.getElementById("premNoteInput");
  const btn = document.getElementById("btnSubmitPremium");

  const target = (targetInput?.value || "").trim();
  const note = (noteInput?.value || "").trim();

  if (!validatePremiumTarget(target, svc)) {
    setInputValidationState(targetInput, false, "Vui lòng nhập email hoặc tài khoản hợp lệ theo yêu cầu của gói.");
    showToast(`Vui lòng nhập ${svc.input_label || "Email hoặc Tài khoản"} hợp lệ!`, "error");
    targetInput?.focus();
    return;
  }

  const zaloCheck = validateRequiredZaloInput(zaloInput);
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;
  if (!ensurePrivacyConsentForOrder("premium")) return;

  if (isSubmittingOrder) return;
  isSubmittingOrder = true;
  isPremSubmitting = true;
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang khởi tạo đơn hàng...</span>`;
  }

  const refCode = typeof getActiveAffiliateRefCode === "function" ? getActiveAffiliateRefCode() : "";
  const payload = {
    platform: gSelectedPremPlatform,
    package_id: gSelectedPremPkg,
    target: target,
    zalo: zalo,
    note: note,
    voucher_code: typeof getAppliedVoucherCode === "function" ? getAppliedVoucherCode("prem") : "",
    privacy_consent: hasStoredPrivacyConsent(),
    ...(refCode ? { ref_code: refCode } : {})
  };
  try {
    const retry = await getOrderRetryKey("premium", payload);
    const idempotencyKey = retry.key;
    const { data } = await safeFetchJson("/api/premium/order", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey
      },
      body: JSON.stringify({ ...payload, idempotency_key: idempotencyKey })
    });
    if (data.success && (data.order || data.paid_by_voucher)) {
      finishOrderRetry(retry);
      if (typeof removeVoucherForScope === "function") removeVoucherForScope("prem", true);
      const orderObj = data.order && typeof data.order === "object" ? data.order : data;
      if (typeof isVoucherPaidResponse === "function" && isVoucherPaidResponse(orderObj, data)) {
        handleVoucherPaidOrderSuccess(orderObj, data, false);
        return;
      }
      showToast(data.reused ? "Đơn đang chờ thanh toán — mở lại mã VietQR cũ." : "Khởi tạo đơn hàng Premium thành công!", data.reused ? "info" : "success");
      saveRecentOrder(data.order);
      openPaymentModal({
        ...data.order,
        voucher_code: data.order?.voucher_code || data.voucher_code || "",
        voucher_discount: data.order?.voucher_discount ?? data.voucher_discount ?? 0,
        voucher_initial_amount: data.order?.voucher_initial_amount ?? data.voucher_initial_amount ?? 0,
        voucher_remaining_after: data.order?.voucher_remaining_after ?? data.voucher_remaining_after ?? null,
        gift_url: data.gift_url || data.order?.gift_url || "",
        gift_token: data.gift_token || data.order?.gift_token || "",
        expires_at: data.expires_at ?? data.order?.expires_at_ms ?? data.order?.expires_at,
        server_time: data.server_time ?? data.order?.server_time,
        reused: Boolean(data.reused)
      });
    } else {
      if (!handleBackendZaloError(data, zaloInput)) {
        showToast(data.error || data.msg || "Không thể tạo đơn hàng.", "error");
      }
    }
  } catch (err) {
    showToast("Lỗi kết nối máy chủ: " + err.message, "error");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = btn.dataset.origVoucherBtnHtml || btn.dataset.originalText || `<i class="fa-solid fa-crown"></i> <span>Thanh Toán & Đăng Ký Ngay</span>`;
    }
    isPremSubmitting = false;
    isSubmittingOrder = false;
    if (typeof renderVoucherSummaryRow === "function" && typeof getScopeSubtotal === "function") {
      renderVoucherSummaryRow("prem", getScopeSubtotal("prem"));
    }
  }
}


// =======================================================
// ADVANCED ENHANCEMENTS: THEME, AUDIO, RECEIPT, PWA, ROUTING
// =======================================================

// 2. Web Audio Synthesizer ("Ting Ting" Crystal Sound)
function playSuccessChime() {
  try {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) return;
    const ctx = new AudioContext();

    const playTone = (freq, delay, dur) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, ctx.currentTime + delay);
      gain.gain.setValueAtTime(0, ctx.currentTime + delay);
      gain.gain.linearRampToValueAtTime(0.25, ctx.currentTime + delay + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + delay + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + delay);
      osc.stop(ctx.currentTime + delay + dur);
    };

    // Harmonic bell sequence: D5 -> A5 -> D6
    playTone(587.33, 0, 0.35);
    playTone(880.00, 0.1, 0.55);
    playTone(1174.66, 0.22, 0.75);
  } catch (e) {
    console.log("Audio chime error:", e);
  }
}

// 3. Canvas Confetti Particles
function triggerConfetti() {
  let canvas = document.getElementById("confettiCanvas");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.id = "confettiCanvas";
    document.body.appendChild(canvas);
  }
  const ctx = canvas.getContext("2d");
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;

  const particles = [];
  const colors = ["#2563eb", "#38bdf8", "#fbbf24", "#f59e0b", "#10b981", "#ec4899", "#8b5cf6"];

  for (let i = 0; i < 90; i++) {
    particles.push({
      x: canvas.width / 2,
      y: canvas.height / 2,
      r: Math.random() * 6 + 3,
      dx: (Math.random() - 0.5) * 16,
      dy: (Math.random() - 0.7) * 18,
      color: colors[Math.floor(Math.random() * colors.length)],
      tilt: Math.random() * 10,
      tiltSpeed: Math.random() * 0.1 + 0.05,
      alpha: 1
    });
  }

  let animationFrame;
  let start = Date.now();

  function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let alive = false;

    particles.forEach(p => {
      p.x += p.dx;
      p.y += p.dy;
      p.dy += 0.35; // gravity
      p.alpha -= 0.012;

      if (p.alpha > 0) {
        alive = true;
        ctx.save();
        ctx.globalAlpha = Math.max(0, p.alpha);
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    });

    if (alive && Date.now() - start < 3500) {
      animationFrame = requestAnimationFrame(render);
    } else {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (canvas.parentNode) canvas.parentNode.removeChild(canvas);
    }
  }

  render();
}

// 4. In-App Browser Detection (Zalo, TikTok, Messenger)
function checkInAppBrowser() {
  const ua = navigator.userAgent || "";
  const isInApp = /Zalo|TikTok|FBAN|FBAV|Instagram/i.test(ua);
  const banner = document.getElementById("inAppBrowserWarning") || document.getElementById("inAppBrowserAlert");
  if (!banner) return;
  let dismissed = false;
  try { dismissed = sessionStorage.getItem("dth_inapp_banner_dismissed") === "1"; } catch (_) {}
  const closeBtn = document.getElementById("btnCloseInAppBanner");
  if (closeBtn && closeBtn.dataset.bound !== "1") {
    closeBtn.dataset.bound = "1";
    closeBtn.addEventListener("click", () => {
      try { sessionStorage.setItem("dth_inapp_banner_dismissed", "1"); } catch (_) {}
      banner.classList.add("hidden");
      banner.classList.remove("show-banner");
      banner.style.setProperty("display", "none", "important");
    });
  }
  if (isInApp && !dismissed) {
    banner.classList.remove("hidden");
    banner.classList.add("show-banner");
    banner.style.setProperty("display", "block", "important");
    const spanMsg = banner.querySelector("span");
    if (spanMsg) {
      const isAndroid = /Android/i.test(ua);
      if (isAndroid) {
        spanMsg.innerHTML = '<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> <strong>Đang mở trong Zalo/TikTok:</strong> Bấm <strong>(...)</strong> chọn <strong>"Mở bằng Chrome"</strong> để trải nghiệm mượt mà!';
      } else {
        spanMsg.innerHTML = '<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> <strong>Đang mở trong Zalo/TikTok:</strong> Bấm <strong>(...)</strong> chọn <strong>"Mở bằng Safari"</strong> để cài Locket 1 chạm!';
      }
    }
  } else {
    banner.classList.add("hidden");
    banner.classList.remove("show-banner");
    banner.style.setProperty("display", "none", "important");
  }
}

function copyCurrentUrl() {
  const copyFn = typeof window.dthSafeCopy === "function"
    ? window.dthSafeCopy
    : (t) => navigator.clipboard.writeText(t);
  Promise.resolve(copyFn(window.location.href))
    .then(() => showToast("Đã sao chép link! Hãy dán vào trình duyệt để mở nhé.", "success"))
    .catch(() => showToast(window.location.href, "info"));
}

// 5. Electronic Receipt Generator (Biên Lai Thanh Toán Canvas)
function openReceiptModal(order) {
  const modal = document.getElementById("receiptModal");
  if (!modal) return;
  order = order || window.gCurrentOrder || window.__lastPaidOrder || {};
  window.__lastReceiptOrder = order;
  openModal("receiptModal");

  const modalBody = modal.querySelector(".modal-body");
  if (modalBody) {
    let bannerEl = document.getElementById("receiptVoucherBanner");
    if (!bannerEl) {
      bannerEl = document.createElement("div");
      bannerEl.id = "receiptVoucherBanner";
      bannerEl.style.marginTop = "12px";
      modalBody.appendChild(bannerEl);
    }
    const vBannerHtml = typeof buildVoucherReceiptBannerHtml === "function"
      ? buildVoucherReceiptBannerHtml(order)
      : "";
    bannerEl.innerHTML = vBannerHtml;
    bannerEl.style.display = vBannerHtml ? "block" : "none";
  }

  const canvas = document.getElementById("receiptCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  // Draw High-Res luxury receipt
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // Gradient Top Bar
  const grad = ctx.createLinearGradient(0, 0, canvas.width, 0);
  grad.addColorStop(0, "#2563eb");
  grad.addColorStop(1, "#1d4ed8");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, canvas.width, 100);

  // Brand Text
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 26px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("DTHub.", canvas.width / 2, 45);
  ctx.font = "14px sans-serif";
  ctx.fillText("HỆ THỐNG GIAO DỊCH TỰ ĐỘNG 24/7", canvas.width / 2, 75);

  // Status Badge
  ctx.fillStyle = "#10b981";
  ctx.beginPath();
  ctx.arc(canvas.width / 2, 145, 30, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 28px sans-serif";
  ctx.fillText("✓", canvas.width / 2, 155);

  ctx.fillStyle = "#10b981";
  ctx.font = "bold 20px sans-serif";
  ctx.fillText("THANH TOÁN THÀNH CÔNG", canvas.width / 2, 205);

  // Amount
  const amtNum = Math.max(0, Math.round(Number(order.amount || 0)));
  ctx.fillStyle = "#0f172a";
  ctx.font = "bold 32px sans-serif";
  ctx.fillText(order.amount_formatted || `${amtNum.toLocaleString("vi-VN")}đ`, canvas.width / 2, 250);

  // Divider line
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(40, 280);
  ctx.lineTo(canvas.width - 40, 280);
  ctx.stroke();

  // Receipt rows
  const rows = [
    ["Mã đơn hàng:", `#${order.order_id || order.order_code || ""}`],
    ["Dịch vụ:", order.package_name || order.service_name || order.service_label || "DTHub"],
    ["Tài khoản / Mục tiêu:", order.username ? `@${order.username}` : (order.uid || order.code || order.link || order.target || order.zalo || "VIP")],
    ["Phương thức:", order.paid_by_voucher ? "Voucher Hoàn Tiền DTHub" : "VietQR Bản Việt (BVBank - ZaloPay)"],
    ["Thời gian:", order.paid_at || order.completed_at || order.created_at || new Date().toLocaleString("vi-VN")],
    ["Trạng thái bàn giao:", "ĐÃ HOÀN TẤT (100%)"]
  ];

  const vCode = String(order?.voucher_code || "").trim();
  const vDisc = Math.max(0, Math.round(Number(order?.voucher_discount || 0)));
  if (vCode && vDisc > 0) {
    rows.push(["Voucher áp dụng:", `${vCode} (-${vDisc.toLocaleString("vi-VN")}đ)`]);
    const hasRem = order?.voucher_remaining_after !== undefined && order?.voucher_remaining_after !== null && order?.voucher_remaining_after !== "";
    if (hasRem) {
      const vRem = Math.max(0, Math.round(Number(order.voucher_remaining_after)));
      const rawInit = Number(order?.voucher_initial_amount || 0);
      const vInit = Number.isFinite(rawInit) && rawInit > 0 ? Math.max(vDisc, Math.round(rawInit)) : 0;
      rows.push(["Số dư Voucher còn:", `${vRem.toLocaleString("vi-VN")}đ${vInit > 0 ? " / " + vInit.toLocaleString("vi-VN") + "đ" : ""}`]);
    }
  }

  ctx.textAlign = "left";
  let y = 320;
  const rowStep = rows.length > 6 ? 38 : 42;
  rows.forEach(([label, val]) => {
    ctx.fillStyle = "#64748b";
    ctx.font = "16px sans-serif";
    ctx.fillText(label, 50, y);

    ctx.fillStyle = "#0f172a";
    ctx.font = "bold 16px sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(val, canvas.width - 50, y);
    ctx.textAlign = "left";

    y += rowStep;
  });

  // Footer note
  ctx.fillStyle = "#94a3b8";
  ctx.font = "italic 13px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("Biên lai điện tử có giá trị bảo hành trọn đời tại https://dth206.vercel.app", canvas.width / 2, y + 32);
  ctx.fillText("Cảm ơn quý khách đã tin dùng dịch vụ của DTHub!", canvas.width / 2, y + 56);
}

function closeReceiptModal() {
  closeModal("receiptModal");
}

function downloadReceiptImage() {
  const canvas = document.getElementById("receiptCanvas");
  if (!canvas) return;
  const recOrder = window.__lastReceiptOrder || gCurrentOrder;
  const oid = recOrder ? (recOrder.order_id || recOrder.order_code || "Receipt") : "Receipt";
  const link = document.createElement("a");
  link.download = `DTH_BienLai_${oid}.png`;
  link.href = canvas.toDataURL("image/png");
  link.click();
}

function shareReceipt() {
  const canvas = document.getElementById("receiptCanvas");
  if (!canvas) return;
  const recOrder = window.__lastReceiptOrder || gCurrentOrder;
  const oid = recOrder ? (recOrder.order_id || recOrder.order_code || "") : "";
  canvas.toBlob(blob => {
    if (navigator.share && blob) {
      const file = new File([blob], "bien_lai.png", { type: "image/png" });
      navigator.share({
        title: "Biên Lai Thanh Toán DTHub",
        text: `Đã thanh toán thành công đơn #${oid}`,
        files: [file]
      }).catch(() => {});
    } else {
      downloadReceiptImage();
    }
  });
}
window.openReceiptModal = openReceiptModal;

// 7. URL Routing with #hash (#hotlike, #chungsuc, #locket, #mxh, #premium, #top, #vip, #giftcode, #lookup, #tools, #guide)
function initUrlRouting() {
  const validTabs = ["hotlike", "chungsuc", "locket", "mxh", "premium", "nap", "top", "vip", "giftcode", "lookup", "tools", "guide"];
  try {
    const params = new URLSearchParams(window.location.search);
    const gcParam = (params.get("giftcode") || params.get("gc") || "").trim().toUpperCase();
    if (gcParam) {
      switchTab("giftcode");
      const gcInput = document.getElementById("giftCodeInput");
      if (gcInput) gcInput.value = gcParam;
      setTimeout(() => {
        if (window.GiftCodePortal && typeof window.GiftCodePortal.inspect === "function") {
          window.GiftCodePortal.inspect(gcParam);
        }
      }, 60);
      return;
    }
    const rawPlatHint = (params.get("platform") || params.get("plat") || "").trim();
    const hasValidMxhPlatHint = Boolean(rawPlatHint && MXH_PLATFORM_KEYS.includes(normalizeMxhPlatformKey(rawPlatHint) || rawPlatHint.toLowerCase()));
    const rawToolParam = (params.get("tool") || params.get("subtool") || "").trim();
    const rawHashTool = /^#tool-([a-z0-9_-]+)$/i.test(window.location.hash || "")
      ? window.location.hash.replace(/^#tool-/i, "")
      : "";
    const resolvedSubtool = normalizeSubtoolSlug(rawToolParam || rawHashTool);
    const tabParam = params.get("tab") || (resolvedSubtool ? "tools" : (hasValidMxhPlatHint ? "mxh" : "")) || window.location.hash;
    const topicParam = (params.get("topic") || "").trim().toLowerCase();
    if (tabParam) {
      const normalized = normalizeTabKey(tabParam);
      if (validTabs.includes(normalized) && isServiceTabEnabled(normalized)) {
        if (normalized === "guide" && topicParam && GUIDE_VALID_TOPICS.includes(topicParam)) {
          gGuideActiveTopic = topicParam;
        }
        if (normalized === "mxh") {
          applyMxhDeepLinkParams(params, { renderIfLoaded: false });
        }
        if (normalized === "hotlike") {
          applyHotlikeDeepLinkParams(params);
        }
        if (normalized === "locket") {
          const lkUser = (params.get("username") || params.get("locket") || params.get("uid") || "").trim();
          const lkInp = document.getElementById("locketUserInput");
          if (lkUser && lkInp && !lkInp.value) {
            lkInp.value = lkUser;
            lkInp.dispatchEvent(new Event("input", { bubbles: true }));
          }
        }
        switchTab(normalized);
        if (normalized === "guide" && topicParam && GUIDE_VALID_TOPICS.includes(topicParam)) {
          openGuideTopic(topicParam, { scroll: true, syncUrl: false });
        }
        if (normalized === "tools" && resolvedSubtool) {
          switchFreeToolTab(resolvedSubtool, { scrollPill: true, syncUrl: false });
        }
      }
    }
  } catch (e) {
    console.warn("initUrlRouting searchParams error:", e);
  }

  window.addEventListener("hashchange", () => {
    try {
      const rawHash = String(window.location.hash || "");
      if (/^#tool-([a-z0-9_-]+)$/i.test(rawHash)) {
        const subtool = normalizeSubtoolSlug(rawHash.replace(/^#tool-/i, ""));
        if (subtool) {
          switchTab("tools");
          switchFreeToolTab(subtool, { scrollPill: true, syncUrl: true });
          return;
        }
      }
      const h = normalizeTabKey(rawHash);
      if (validTabs.includes(h) && isServiceTabEnabled(h)) switchTab(h);
    } catch (e) {}
  });

  window.addEventListener("popstate", (e) => {
    try {
      const p = new URLSearchParams(window.location.search);
      const subtool = normalizeSubtoolSlug(p.get("tool") || p.get("subtool") || "");
      const t = normalizeTabKey(p.get("tab") || (subtool ? "tools" : "") || (e.state && e.state.tab) || window.location.hash);
      if (validTabs.includes(t) && isServiceTabEnabled(t)) {
        const tp = (p.get("topic") || "all").trim().toLowerCase();
        if (t === "guide" && GUIDE_VALID_TOPICS.includes(tp)) {
          gGuideActiveTopic = tp;
        }
        if (t === "mxh") {
          applyMxhDeepLinkParams(p, { renderIfLoaded: true });
        }
        if (t === "hotlike") {
          applyHotlikeDeepLinkParams(p);
        }
        if (t === "locket") {
          const lkUser = (p.get("username") || p.get("locket") || p.get("uid") || "").trim();
          const lkInp = document.getElementById("locketUserInput");
          if (lkUser && lkInp && !lkInp.value) {
            lkInp.value = lkUser;
            lkInp.dispatchEvent(new Event("input", { bubbles: true }));
          }
        }
        switchTab(t);
        if (t === "guide") {
          openGuideTopic(GUIDE_VALID_TOPICS.includes(tp) ? tp : "all", { scroll: false, syncUrl: false });
        }
        if (t === "tools" && subtool) {
          switchFreeToolTab(subtool, { scrollPill: true, syncUrl: false });
        }
      }
    } catch (e) {}
  });
}

// 8. WakeLock API to keep screen alive during payment
async function requestWakeLock() {
  try {
    if ("wakeLock" in navigator) {
      gWakeLock = await navigator.wakeLock.request("screen");
    }
  } catch (e) {}
}
function releaseWakeLock() {
  if (gWakeLock) {
    gWakeLock.release().then(() => { gWakeLock = null; }).catch(() => {});
  }
}


// ========================================================
// 9. VIETQR 1-CLICK BANKING APP OPENER
// ========================================================
// VietQR provider documents app codes separately from the receiving bank.
const DTH_VIETQR_APP_CODES = Object.freeze({ MBBank: "mb", Vietcombank: "vcb", Techcombank: "tcb" });
const DTH_VIETQR_BANK_CODES = Object.freeze({
  "970454": "vccb", "970422": "mb", "970436": "vcb", "970407": "tcb",
  "970415": "icb", "970418": "bidv", "970416": "acb", "970448": "ocb",
  "970432": "vpb", "970405": "vba", "970423": "tpb", "970438": "bvb",
  "970403": "stb", "970437": "hdb", "970419": "ncb", "970441": "vib",
  "970443": "shb", "970431": "eib", "970426": "msb", "971101": "zalopay",
  "971025": "momo"
});
function resolvePaymentBankBin(explicitBin) {
  // Never silently substitute a configured/default recipient for a specific QR.
  const order = gCurrentOrder;
  if (!order) return "";
  const qr = String(order.qr_url || "");
  const match = qr.match(/^https:\/\/img\.vietqr\.io\/image\/(\d{6})-/i);
  const candidates = [order.bank_bin, order.bank_id, match && match[1], explicitBin].filter(Boolean).map(String);
  const bins = [...new Set(candidates.map(v => v.trim()).filter(v => /^\d{6}$/.test(v)))];
  return bins.length === 1 ? bins[0] : "";
}
function buildBankPaymentLink(appName, order, bankBin, returnUrl) {
  const app = DTH_VIETQR_APP_CODES[appName];
  const bankCode = DTH_VIETQR_BANK_CODES[bankBin];
  const account = String(order?.account_number || order?.account_no || "").trim();
  const memo = String(order?.content || order?.order_code || order?.order_id || "").trim();
  const amount = Number(order?.amount);
  if (!app || !bankCode || !/^[A-Za-z0-9]{1,50}$/.test(account) ||
      !memo || !Number.isSafeInteger(amount) || amount <= 0) return "";
  const url = new URL("https://dl.vietqr.io/pay");
  url.search = new URLSearchParams({ app, ba: account + "@" + bankCode, am: String(amount), tn: memo, url: returnUrl }).toString();
  return url.href;
}

function openBankingApp(appName, explicitBankBin) {
  const order = gCurrentOrder;
  const status = String(order?.status || "PENDING").toUpperCase();
  const expiry = Number(order?.expires_at_ms || 0);
  if (!order || !["PENDING", "WAITING_PAYMENT", "UNPAID"].includes(status) ||
      (expiry && expiry <= Date.now() + Number(order.clock_offset || 0)) ||
      !Number.isSafeInteger(Number(order.amount)) || Number(order.amount) <= 0) {
    showToast("Đơn không còn chờ thanh toán. Vui lòng kiểm tra trạng thái đơn.", "warning");
    return;
  }
  const memo = String(order.content || order.order_code || order.order_id || "").trim();
  const link = buildBankPaymentLink(appName, order, resolvePaymentBankBin(explicitBankBin), window.location.origin + "/");
  const walletScheme = { ZaloPay: "zalopay://", MoMo: "momo://" }[appName];
  if (!link && !walletScheme) {
    showToast("Chưa hỗ trợ mở app cho ngân hàng nhận này. Hãy tải mã QR hoặc sao chép thông tin.", "warning");
    return;
  }
  // Start the clipboard request during the actual click, not in a delayed popup.
  // The explicit copy controls remain available if the OS denies clipboard access.
  if (memo) {
    // iOS can suspend the page immediately on app handoff. Try synchronous
    // clipboard copying in the gesture first; fall back to the Clipboard API.
    let copied = false;
    const previousFocus = document.activeElement;
    const field = document.createElement("textarea");
    field.value = memo;
    field.readOnly = true;
    field.style.cssText = "position:fixed;left:0;top:0;opacity:0;font-size:16px;pointer-events:none";
    try {
      document.body.appendChild(field);
      field.focus({ preventScroll: true });
      field.select();
      field.setSelectionRange(0, memo.length);
      copied = !!document.execCommand?.("copy");
    } catch (_) {} finally {
      field.remove();
      previousFocus?.focus?.({ preventScroll: true });
    }
    if (copied) showToast("Đã sao chép nội dung chuyển khoản.", "success");
    else copyToClipboard(memo, "Đã sao chép nội dung chuyển khoản.");
  }
  if (walletScheme) {
    showToast("Mở ví rồi quét ảnh QR đã tải. Ví không bảo đảm tự điền thông tin.", "info");
  }
  // Navigate directly inside the user gesture; delayed window.open is blocked in
  // Safari/PWA/WebViews and bare bank schemes discard the transfer parameters.
  window.location.assign(link || walletScheme);
}

function renderOrderNotifyActions(orderCode, botUsername, telegramStartParam = "", telegramLinkUrl = "") {
  const bot = String(botUsername || window.gTelegramBotUsername || "huonglyai_bot").replace(/^@/, "").replace(/[^a-zA-Z0-9_]/g, "") || "huonglyai_bot";
  const cleanCode = String(orderCode || "").trim();
  const explicitUrl = String(telegramLinkUrl || "").trim();
  let resolvedHref = `https://t.me/${encodeURIComponent(bot)}?start=web`;
  if (explicitUrl && /^https:\/\/t\.me\/[A-Za-z0-9_]+\?start=[A-Za-z0-9_-]{1,64}$/.test(explicitUrl)) {
    resolvedHref = explicitUrl;
  } else {
    const startParam = String(telegramStartParam || "web").trim();
    if (startParam) {
      resolvedHref = `https://t.me/${encodeURIComponent(bot)}?start=${encodeURIComponent(startParam)}`;
    }
  }
  const telegramLink = `<a href="${escapeHtmlSafe(resolvedHref)}" target="_blank" rel="noopener noreferrer" class="dth-tg-notify-cta" aria-label="Nhận thông báo tự động &amp; GiftCode qua Bot @${escapeHtmlSafe(bot)}"><i class="fa-brands fa-telegram" aria-hidden="true"></i><span>Nhận thông báo tự động qua Bot @${escapeHtmlSafe(bot)}</span></a>`;
  return `
    <div class="notify-actions dth-notify-actions-wrap">
      ${telegramLink}
      <button type="button" class="btn-secondary dth-browser-notify-btn" data-enable-notify="${escapeHtmlSafe(cleanCode)}">
        <i class="fa-regular fa-bell" aria-hidden="true"></i> <span>Bật thông báo trình duyệt</span>
      </button>
    </div>
  `;
}

async function enableBrowserNotify(orderCode) {
  if (!("Notification" in window)) {
    showToast("Trình duyệt chưa hỗ trợ thông báo.", "warning");
    return;
  }
  const perm = await Notification.requestPermission();
  if (perm === "granted") {
    localStorage.setItem(`dth_notify_${orderCode}`, "1");
    new Notification("DTHub", { body: `Đang theo dõi tiến độ đơn #${orderCode}` });
    showToast(`Đã bật thông báo trình duyệt cho đơn #${orderCode}!`, "success");
  } else {
    showToast("Bạn đã từ chối quyền thông báo trên trình duyệt.", "warning");
  }
}
window.renderOrderNotifyActions = renderOrderNotifyActions;
window.enableBrowserNotify = enableBrowserNotify;

// ========================================================
// 10. VIP TIER SĐT/ZALO & UID REAL-TIME CHECKER + INLINE #panel-vip
// ========================================================
window.gHotlikeVipDiscountPct = 0;
window.gHotlikeUidVipPct = 0;
window.gHotlikePhoneVipPct = 0;
window.gMxhVipDiscountPct = 0;
    window.gDthPartnerProfile = null;
window.gMxhRawAmountBeforeFloor = 0;

function formatVipMoneyNumber(value) {
  const num = Math.max(0, Math.round(Number(value) || 0));
  return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

function formatVipVnd(value, options = {}) {
  if (typeof window !== "undefined" && window.DTHCurrency && typeof window.DTHCurrency.formatPrice === "function") {
    try {
      return window.DTHCurrency.formatPrice(value, options);
    } catch (_) {}
  }
  if (typeof formatDthPrice === "function") {
    return formatDthPrice(value, options);
  }
  const opts = options && typeof options === "object" ? options : {};
  const prefix = opts.prefix != null ? String(opts.prefix) : "";
  const suffix = opts.suffix != null ? String(opts.suffix) : "";
  return `${prefix}${formatVipMoneyNumber(value)}đ${suffix}`;
}

function padVipTierIndex(num) {
  const n = Math.max(0, parseInt(num, 10) || 0);
  return n < 10 ? `0${n}` : String(n);
}

function clampVipNum(num, min, max) {
  return Math.min(max, Math.max(min, Number(num) || 0));
}

function maskHomeVipPhone(phone) {
  const digits = normalizeVnZalo(phone).replace(/\D/g, "");
  if (digits.length >= 10) {
    return `${digits.slice(0, 3)}****${digits.slice(-3)}`;
  }
  if (digits.length >= 7) {
    return `${digits.slice(0, 3)}****${digits.slice(-2)}`;
  }
  return "••• •••• •••";
}

function pickHomeVipAccentTier(rawAccent, idx, total) {
  const cleaned = String(rawAccent || "").trim().toLowerCase();
  if (cleaned && HOME_VIP_ACCENT_SCALE.includes(cleaned)) {
    return cleaned;
  }
  if (total <= 1) return "gold";
  const ratio = idx / Math.max(1, total - 1);
  const paletteIdx = Math.round(ratio * (HOME_VIP_ACCENT_SCALE.length - 1));
  return HOME_VIP_ACCENT_SCALE[clampVipNum(paletteIdx, 0, HOME_VIP_ACCENT_SCALE.length - 1)];
}

function normalizeHomeVipTiers(rawList) {
  if (!Array.isArray(rawList)) return [];
  const sorted = rawList
    .filter((t) => t && typeof t === "object")
    .map((t) => ({
      tier_index: Number(t.tier_index) || 0,
      tier: String(t.tier || "").trim(),
      name: String(t.name || "VIP").trim() || "VIP",
      min_spent: Math.max(0, parseInt(t.min_spent, 10) || 0),
      discount_pct: clampVipNum(parseInt(t.discount_pct ?? t.discount_percent, 10) || 0, 0, 90),
      accent_tier: String(t.accent_tier || "").trim().toLowerCase(),
      badge_color: String(t.badge_color || "").trim(),
    }))
    .sort((a, b) => (a.min_spent - b.min_spent) || (a.discount_pct - b.discount_pct));

  return sorted.map((t, idx) => ({
    tier_index: idx + 1,
    tier: t.tier || `VIP_${idx + 1}`,
    name: t.name,
    min_spent: t.min_spent,
    discount_pct: t.discount_pct,
    accent_tier: pickHomeVipAccentTier(t.accent_tier, idx, sorted.length),
    badge_color: t.badge_color,
  }));
}

function computeHomeVipDiscounted(baseAmount, discountPct) {
  const amt = Math.max(0, Math.round(Number(baseAmount) || 0));
  const pct = clampVipNum(Math.round(Number(discountPct) || 0), 0, 90);
  if (amt <= 0 || pct <= 0) {
    return { saved: 0, payable: amt };
  }
  const payable = Math.max(1000, Math.ceil((amt * (100 - pct)) / 100));
  const saved = Math.max(0, amt - payable);
  return { saved, payable };
}

function readSavedVipZaloPhone() {
  try {
    const authPhone = normalizeVnZalo(
      (typeof window !== "undefined" && (window.__dthAuthPhone || (window.__dthAuthUser && window.__dthAuthUser.phone))) || ""
    );
    if (/^0[35789]\d{8}$/.test(authPhone)) return authPhone;
  } catch (_) {}
  try {
    for (let i = 0; i < HOME_VIP_SAVED_ZALO_KEYS.length; i += 1) {
      const raw = localStorage.getItem(HOME_VIP_SAVED_ZALO_KEYS[i]);
      const norm = normalizeVnZalo(raw);
      if (/^0[35789]\d{8}$/.test(norm)) return norm;
    }
    const smartRaw = localStorage.getItem("dth_smart_memory_v1");
    if (smartRaw) {
      const parsed = JSON.parse(smartRaw);
      const list = parsed && Array.isArray(parsed.zalo_phones) ? parsed.zalo_phones : [];
      for (let i = 0; i < list.length; i += 1) {
        const entry = list[i];
        const val = typeof entry === "string" ? entry : (entry && entry.value);
        const norm = normalizeVnZalo(val);
        if (/^0[35789]\d{8}$/.test(norm)) return norm;
      }
    }
  } catch (_) {}

  const domIds = ["homeVipPhoneInput", "hotLikeZalo", "mxhZaloInput", "csZaloInput", "locketZaloInput", "premZaloInput", "cartZaloInput"];
  for (let i = 0; i < domIds.length; i += 1) {
    const el = document.getElementById(domIds[i]);
    if (!el) continue;
    const norm = normalizeVnZalo(el.value);
    if (/^0[35789]\d{8}$/.test(norm)) return norm;
  }
  return "";
}

function hydrateHomeVipTiersFromDomIfEmpty() {
  if (gHomeVipTiers.length > 0) return gHomeVipTiers;

  if (typeof window !== "undefined" && window.gVipInitialMeta && Array.isArray(window.gVipInitialMeta.tiers) && window.gVipInitialMeta.tiers.length > 0) {
    gHomeVipTiers = normalizeHomeVipTiers(window.gVipInitialMeta.tiers);
  }

  if (gHomeVipTiers.length === 0) {
    const grid = document.getElementById("homeVipTierGrid");
    if (grid) {
      const cards = Array.from(grid.querySelectorAll(".home-vip-tier-card"));
      if (cards.length > 0) {
        const parsed = cards.map((card, idx) => {
          const nameEl = card.querySelector(".home-vip-tier-name, h3, h4");
          const discEl = card.querySelector(".home-vip-tier-discount, .home-vip-tier-pct");
          const minEl = card.querySelector(".home-vip-tier-min, .home-vip-tier-threshold-value");
          const rawPct = card.dataset.discountPct || (discEl ? discEl.textContent.replace(/\D/g, "") : "0");
          const rawMin = card.dataset.minSpent || (minEl ? minEl.textContent.replace(/\D/g, "") : "0");
          return {
            tier_index: parseInt(card.dataset.tierIndex, 10) || (idx + 1),
            tier: card.dataset.tierCode || `VIP_${idx + 1}`,
            name: String(card.dataset.tierName || (nameEl ? nameEl.textContent : "") || `VIP ${idx + 1}`).trim(),
            min_spent: parseInt(rawMin, 10) || 0,
            discount_pct: parseInt(rawPct, 10) || 0,
            accent_tier: card.dataset.accentTier || "",
          };
        });
        gHomeVipTiers = normalizeHomeVipTiers(parsed);
      }
    }
  }

  if (gHomeVipTiers.length > 0) {
    const pcts = gHomeVipTiers.map((t) => t.discount_pct).filter((p) => p > 0);
    if (pcts.length > 0) {
      gHomeVipMinPct = Math.min(...pcts);
      gHomeVipMaxPct = Math.max(...pcts);
      gVipMaxDiscountPct = gHomeVipMaxPct;
    }
  }
  return gHomeVipTiers;
}

function resolveHomeVipTierIndices(norm, tiers) {
  const list = Array.isArray(tiers) ? tiers : [];
  if (!norm || list.length === 0) {
    return { currentIdx: 0, nextIdx: 0, currentTier: null, nextTier: list[0] || null };
  }

  let currentIdx = Number(norm.currentTierIndex) > 0 ? Math.round(Number(norm.currentTierIndex)) : 0;
  let nextIdx = Number(norm.nextTierIndex) > 0 ? Math.round(Number(norm.nextTierIndex)) : 0;

  if (!currentIdx && norm.discountPct > 0) {
    const targetName = String(norm.tierName || "").trim().toLowerCase();
    const byName = targetName ? list.find((t) => t.name.toLowerCase() === targetName) : null;
    if (byName) {
      currentIdx = byName.tier_index;
    } else {
      const byPct = list.find((t) => t.discount_pct === norm.discountPct);
      if (byPct) currentIdx = byPct.tier_index;
    }
  }

  if (!nextIdx && !norm.isMaxTier) {
    const targetNext = String(norm.nextTierName || "").trim().toLowerCase();
    const byName = targetNext ? list.find((t) => t.name.toLowerCase() === targetNext) : null;
    if (byName) {
      nextIdx = byName.tier_index;
    } else if (currentIdx > 0 && currentIdx < list.length) {
      nextIdx = currentIdx + 1;
    } else if (currentIdx === 0 && list.length > 0) {
      nextIdx = 1;
    }
  }

  const currentTier = currentIdx > 0 ? (list.find((t) => t.tier_index === currentIdx) || null) : null;
  const nextTier = !norm.isMaxTier && nextIdx > 0 ? (list.find((t) => t.tier_index === nextIdx) || null) : null;
  return { currentIdx, nextIdx, currentTier, nextTier };
}

function getPrimaryEnabledOrderTab() {
  const orderTabs = ["hotlike", "chungsuc", "locket", "mxh", "premium"];
  for (let i = 0; i < orderTabs.length; i += 1) {
    const key = orderTabs[i];
    if (isServiceTabEnabled(key) && document.getElementById(`panel-${key}`)) {
      return key;
    }
  }
  for (let i = 0; i < orderTabs.length; i += 1) {
    if (isServiceTabEnabled(orderTabs[i])) return orderTabs[i];
  }
  return "hotlike";
}

function syncVipAboveFoldStripVisibility(activeTabKey = "") {
  const strip = document.getElementById("vipAboveFoldStrip");
  if (!strip) return;
  const isVipTabActive = activeTabKey
    ? normalizeTabKey(activeTabKey) === "vip"
    : isPanelActive("panel-vip");
  const shouldShow = Boolean(gHomeVipEnabled && !isVipTabActive);
  strip.hidden = !shouldShow;
  strip.classList.toggle("is-vip-disabled", !gHomeVipEnabled);
  strip.classList.toggle("is-hidden-in-vip-tab", isVipTabActive);
}

function applyPublicVipMeta(payload) {
  if (!payload || typeof payload !== "object") return false;
  let hasMeta = false;
  let tiersUpdated = false;

  if (typeof payload.vip_enabled === "boolean") {
    gVipPublicEnabled = payload.vip_enabled;
    gHomeVipEnabled = payload.vip_enabled;
    hasMeta = true;
  }

  if (Array.isArray(payload.tiers)) {
    const normalizedTiers = normalizeHomeVipTiers(payload.tiers);
    gHomeVipTiers = normalizedTiers;
    gHomeVipTiersLoaded = true;
    tiersUpdated = true;
    hasMeta = true;
    const positivePcts = normalizedTiers.map((t) => t.discount_pct).filter((p) => p > 0);
    if (positivePcts.length > 0) {
      gHomeVipMinPct = Math.min(...positivePcts);
      gHomeVipMaxPct = Math.max(...positivePcts);
      gVipMaxDiscountPct = gHomeVipMaxPct;
    }
  }

  const parsedMin = Number(payload.vip_min_discount_pct ?? payload.min_discount_pct);
  if (Number.isFinite(parsedMin) && parsedMin > 0) {
    gHomeVipMinPct = Math.round(parsedMin);
    hasMeta = true;
  }

  let parsedMax = Number(payload.vip_max_discount_pct ?? payload.max_discount_pct);
  if ((!Number.isFinite(parsedMax) || parsedMax <= 0) && gHomeVipTiers.length > 0) {
    parsedMax = gHomeVipTiers.reduce((best, tier) => (tier.discount_pct > best ? tier.discount_pct : best), 0);
  }
  if (Number.isFinite(parsedMax) && parsedMax > 0) {
    gVipMaxDiscountPct = Math.round(parsedMax);
    gHomeVipMaxPct = gVipMaxDiscountPct;
    hasMeta = true;
  }

  if (hasMeta) {
    gVipPublicMetaSynced = true;
  }

  document.querySelectorAll(".js-vip-max-pct").forEach((el) => {
    el.textContent = String(gHomeVipMaxPct);
  });
  document.querySelectorAll(".js-vip-min-pct").forEach((el) => {
    el.textContent = String(gHomeVipMinPct);
  });

  ["headerVipBadge", "footerVipBadge"].forEach((id) => {
    const badgeLink = document.getElementById(id);
    if (badgeLink) {
      badgeLink.setAttribute("aria-label", `Đặc Quyền VIP giảm đến ${gHomeVipMaxPct}%`);
    }
  });

  const vipTabCurrentlyActive = isPanelActive("panel-vip");
  document.querySelectorAll(".js-vip-touchpoint").forEach((el) => {
    el.classList.toggle("is-vip-disabled", !gHomeVipEnabled);
    if (!gHomeVipEnabled) {
      el.hidden = true;
    } else if (el.id === "vipAboveFoldStrip") {
      el.hidden = vipTabCurrentlyActive;
    } else {
      el.hidden = false;
    }
  });

  if (!gHomeVipEnabled) {
    window.gHotlikePhoneVipPct = 0;
    window.gHotlikeUidVipPct = 0;
    window.gHotlikeVipDiscountPct = 0;
    window.gMxhVipDiscountPct = 0;
    window.gDthPartnerProfile = null;
    if (typeof window.updateHotLikeSummary === "function") {
      window.updateHotLikeSummary();
    }
    if (typeof updateMxhSummary === "function") {
      updateMxhSummary();
    }
    if (typeof renderCartModalBody === "function") {
      renderCartModalBody();
    }
    const mxhBadge = document.getElementById("mxhVipBadge");
    if (mxhBadge) {
      mxhBadge.style.display = "none";
      mxhBadge.innerHTML = "";
    }
    if (vipTabCurrentlyActive && typeof switchTab === "function") {
      switchTab(getPrimaryEnabledOrderTab());
    }
    try { renderDrawerVipRank(null); } catch (_) {}
  } else {
    renderVipAboveFoldStrip(gHomeVipLastCheck);
    if (tiersUpdated || vipTabCurrentlyActive) {
      renderHomeVipTierGrid();
      renderHomeVipSimulator();
      if (!gHomeVipLastCheck) {
        renderHomeVipPassCard(null);
      }
    }
  }

  return hasMeta;
}
window.applyPublicVipMeta = applyPublicVipMeta;

async function ensurePublicVipMetaLoaded(options = {}) {
  const preferTiers = Boolean(options && options.preferTiersEndpoint);
  const requireTiers = Boolean(options && options.requireTiers);

  if (requireTiers) {
    if (gHomeVipTiersLoaded && gHomeVipTiers.length > 0) return true;
    if (gHomeVipTiersPromise) return gHomeVipTiersPromise;
    gHomeVipTiersPromise = (async () => {
      try {
        const tiersRes = await fetch("/api/public/vip-tiers", { credentials: "omit" });
        if (tiersRes && tiersRes.ok) {
          const tiersData = await tiersRes.json().catch(() => null);
          if (tiersData && applyPublicVipMeta(tiersData)) {
            return true;
          }
        }
      } catch (_) {}
      return false;
    })().finally(() => {
      gHomeVipTiersPromise = null;
    });
    return gHomeVipTiersPromise;
  }

  if (gVipPublicMetaSynced && !preferTiers) return true;
  if (gVipPublicMetaPromise) return gVipPublicMetaPromise;

  gVipPublicMetaPromise = (async () => {
    try {
      if (!preferTiers && gConfig && typeof gConfig === "object") {
        if (applyPublicVipMeta(gConfig)) return true;
      }

      if (!preferTiers) {
        const cfgRes = await fetch("/api/public/config", { credentials: "omit" });
        if (cfgRes && cfgRes.ok) {
          const cfgData = await cfgRes.json().catch(() => null);
          if (cfgData && applyPublicVipMeta(cfgData)) {
            return true;
          }
        }
      }

      if (gHomeVipTiersPromise) {
        return await gHomeVipTiersPromise;
      }
      const tiersRes = await fetch("/api/public/vip-tiers", { credentials: "omit" });
      if (tiersRes && tiersRes.ok) {
        const tiersData = await tiersRes.json().catch(() => null);
        if (tiersData && applyPublicVipMeta(tiersData)) {
          return true;
        }
      }
    } catch (_) {}
    return false;
  })().finally(() => {
    gVipPublicMetaPromise = null;
  });

  return gVipPublicMetaPromise;
}
window.ensurePublicVipMetaLoaded = ensurePublicVipMetaLoaded;

function normalizeVipCheckPayload(data, phoneFallback = "") {
  if (!data || typeof data !== "object") return null;
  const isOk = Boolean(data.ok !== undefined ? data.ok : data.success);
  if (!isOk) return null;

  const vipEnabled = data.vip_enabled !== false;
  const rawPct = data.current_discount_pct ?? data.discount_pct ?? data.discount_percent ?? 0;
  const discountPct = vipEnabled ? Math.max(0, Number(rawPct) || 0) : 0;
  const rawTierName = String(
    data.current_tier_name ?? data.tier_name ?? data.tier_label ?? ""
  ).trim();
  const isVip = vipEnabled && (discountPct > 0 || Boolean(data.is_vip));
  const tierName = isVip ? (rawTierName || "VIP") : (rawTierName || "Thành viên");
  const nextTierName = String(data.next_tier_name ?? data.next_tier ?? "").trim();
  const nextTierMinSpent = Math.max(0, Number(data.next_tier_min_spent ?? 0) || 0);
  const nextTierDiscountPct = Math.max(0, Number(data.next_tier_discount_pct ?? 0) || 0);
  const amountToNext = Math.max(
    0,
    Number(data.amount_to_next_tier ?? data.remaining_to_next ?? data.next_tier_needed ?? 0) || 0
  );
  const nextNeededFormatted = data.next_tier_needed_formatted
    ? String(data.next_tier_needed_formatted)
    : (amountToNext > 0 ? formatVipVnd(amountToNext) : "0đ");
  const isMaxTier = Boolean(data.is_max_tier) || (isVip && !nextTierName && amountToNext === 0);
  const totalSpent = Math.max(0, Number(data.total_spent ?? 0) || 0);
  const rawProgress = Number(data.progress_pct);
  let progressPct = Number.isFinite(rawProgress)
    ? clampVipNum(rawProgress, 0, 100)
    : (isMaxTier
        ? 100
        : (nextTierMinSpent > 0 ? clampVipNum(((nextTierMinSpent - amountToNext) / nextTierMinSpent) * 100, 0, 100) : 0));
  if (isMaxTier) progressPct = 100;

  const rawCurIdx = Number(data.current_tier_index);
  const currentTierIndex = Number.isFinite(rawCurIdx) && rawCurIdx > 0 ? Math.round(rawCurIdx) : 0;
  const rawNextIdx = Number(data.next_tier_index);
  const nextTierIndex = Number.isFinite(rawNextIdx) && rawNextIdx > 0 ? Math.round(rawNextIdx) : 0;
  const cleanPhone = phoneFallback ? normalizeVnZalo(phoneFallback) : "";
  const maskedPhone = String(data.masked_phone || "").trim() || (cleanPhone ? maskHomeVipPhone(cleanPhone) : "");
  const accentTier = String(data.accent_tier || "").trim().toLowerCase();

  return {
    ok: true,
    vipEnabled,
    isVip,
    tierName,
    discountPct,
    nextTierName,
    nextTierMinSpent,
    nextTierDiscountPct,
    amountToNext,
    spendVerified: data.spend_verified === true,
    nextNeededFormatted,
    isMaxTier,
    totalSpent,
    progressPct,
    currentTierIndex,
    nextTierIndex,
    maskedPhone,
    accentTier,
    phone: cleanPhone,
  };
}
window.normalizeVipCheckPayload = normalizeVipCheckPayload;

function renderVipZaloInlineHints(norm) {
  const hints = document.querySelectorAll(".vip-zalo-inline-hint");
  if (!hints.length) return;

  if (!gVipPublicEnabled || (norm && norm.vipEnabled === false)) {
    applyPublicVipMeta({ vip_enabled: false });
    return;
  }

  const hasUnlockedTier = Boolean(norm && norm.isVip && norm.discountPct > 0);
  const nextProgressHtml =
    norm && norm.ok && !norm.isMaxTier && norm.nextTierName && norm.amountToNext > 0
      ? `<span class="vip-hint-sep" aria-hidden="true">•</span>` +
        `<span class="vip-hint-next">Thiếu <strong>${escapeHtmlSafe(formatVipVnd(norm.amountToNext))}</strong> lên <strong>${escapeHtmlSafe(norm.nextTierName)}</strong></span>`
      : "";

  let html = "";
  if (hasUnlockedTier) {
    html =
      `<span class="vip-hint-gem" aria-hidden="true">💎</span>` +
      `<span class="vip-hint-text"><strong class="vip-hint-tier">${escapeHtmlSafe(norm.tierName)}</strong> <span class="vip-hint-rate">(-${norm.discountPct}%)</span></span>` +
      nextProgressHtml +
      `<span class="vip-hint-sep" aria-hidden="true">•</span>` +
      `<span class="vip-hint-cta">Xem mốc <span aria-hidden="true">→</span></span>`;
  } else if (norm && norm.ok && nextProgressHtml) {
    const baseLabel = norm.totalSpent > 0 && norm.tierName ? norm.tierName : "Chưa có hạng";
    html =
      `<span class="vip-hint-gem" aria-hidden="true">💎</span>` +
      `<span class="vip-hint-text"><strong>${escapeHtmlSafe(baseLabel)}</strong></span>` +
      nextProgressHtml +
      `<span class="vip-hint-sep" aria-hidden="true">•</span>` +
      `<span class="vip-hint-cta">Xem mốc <span aria-hidden="true">→</span></span>`;
  } else {
    html =
      `<span class="vip-hint-gem" aria-hidden="true">💎</span>` +
      `<span class="vip-hint-text">Tích lũy SĐT Zalo ưu đãi VIP</span>` +
      `<span class="vip-hint-sep" aria-hidden="true">•</span>` +
      `<span class="vip-hint-cta">Xem mốc <span aria-hidden="true">→</span></span>`;
  }

  hints.forEach((el) => {
    el.hidden = false;
    el.classList.remove("is-vip-disabled");
    el.classList.toggle("is-vip-active", hasUnlockedTier);
    el.innerHTML = html;
  });
}

function renderMxhVipBadgeElement(badgeEl, norm) {
  if (!badgeEl) return;
  badgeEl.hidden = true;
  badgeEl.style.display = "none";
  badgeEl.innerHTML = "";
}

function renderVipAboveFoldStrip(norm = null) {
  const strip = document.getElementById("vipAboveFoldStrip");
  if (!strip) {
    try { renderDrawerVipRank(gHomeVipEnabled ? norm : null); } catch (_) {}
    return;
  }

  syncVipAboveFoldStripVisibility();
  if (!gHomeVipEnabled || (norm && norm.vipEnabled === false)) {
    try { renderDrawerVipRank(null); } catch (_) {}
    return;
  }

  hydrateHomeVipTiersFromDomIfEmpty();
  const textEl = document.getElementById("vipAtfStripText");
  const progressWrap = document.getElementById("vipAtfStripProgressWrap");
  const progressFill = document.getElementById("vipAtfStripProgressFill");
  const progressPctEl = document.getElementById("vipAtfStripProgressPct");
  const ctaBtn = document.getElementById("btnVipAtfStripOpen");

  const tierCount = gHomeVipTiers.length > 0
    ? gHomeVipTiers.length
    : (document.querySelectorAll("#homeVipTierGrid .home-vip-tier-card").length ||
       (typeof window !== "undefined" && window.gVipInitialMeta && Number(window.gVipInitialMeta.vip_tier_count) > 0
         ? Math.round(Number(window.gVipInitialMeta.vip_tier_count))
         : 9));

  if (!norm || !norm.ok) {
    strip.dataset.vipStripState = "guest";
    if (textEl) {
      textEl.innerHTML =
        `💎 <strong>Đặc Quyền Thành Viên DTHub:</strong> Tích lũy tự động theo SĐT Zalo — ` +
        `Giảm trực tiếp <span class="vip-num">${gHomeVipMinPct}%</span> đến ` +
        `<span class="vip-num">${gHomeVipMaxPct}%</span> mọi đơn hàng`;
    }
    if (progressWrap) progressWrap.hidden = true;
    if (progressFill) progressFill.style.width = "0%";
    if (progressPctEl) progressPctEl.textContent = "0%";
    if (ctaBtn) ctaBtn.textContent = "Xem Bảng Mốc VIP ▸";
    try { renderDrawerVipRank(norm); } catch (_) {}
    return;
  }

  const matchInfo = resolveHomeVipTierIndices(norm, gHomeVipTiers);
  const currentPct = Math.max(0, Math.round(Number(norm.discountPct) || 0));
  const currentTierName = norm.tierName || (matchInfo.currentTier ? matchInfo.currentTier.name : "Thành viên");
  const nextTierName = norm.nextTierName || (matchInfo.nextTier ? matchInfo.nextTier.name : "");
  const nextPct = Math.max(
    0,
    Math.round(Number(norm.nextTierDiscountPct || (matchInfo.nextTier ? matchInfo.nextTier.discount_pct : 0)) || 0)
  );
  const amountToNext = Math.max(0, Math.round(Number(norm.amountToNext) || 0));
  const progressPct = clampVipNum(norm.isMaxTier ? 100 : (Number(norm.progressPct) || 0), 0, 100);
  const maskedPhone = norm.maskedPhone || maskHomeVipPhone(norm.phone || gHomeVipActivePhone);
  const nextPctSuffix = nextPct > 0 ? ` (<strong class="vip-num">-${nextPct}%</strong>)` : "";

  let html = "";
  const isVerifiedMax = Boolean(
    norm.vipEnabled !== false &&
    norm.isMaxTier &&
    currentPct > 0 &&
    maskedPhone &&
    maskedPhone !== "••• •••• •••"
  );
  if (isVerifiedMax) {
    strip.dataset.vipStripState = "max";
    html =
      `💎 Hạng của bạn: <strong>${escapeHtmlSafe(currentTierName)}</strong> ` +
      `(Giảm tự động <strong class="vip-num">-${currentPct}%</strong>) • ` +
      `<strong>MAX PRIVILEGE UNLOCKED</strong>`;
  } else if (currentPct > 0) {
    strip.dataset.vipStripState = "active";
    if (nextTierName && amountToNext > 0 && norm.spendVerified) {
      html =
        `💎 Hạng của bạn: <strong>${escapeHtmlSafe(currentTierName)}</strong> ` +
        `(Giảm tự động <strong class="vip-num">-${currentPct}%</strong>) • ` +
        `Còn thiếu <strong class="vip-num" data-vnd="${amountToNext}">${escapeHtmlSafe(formatDthPrice(amountToNext))}</strong> ` +
        `lên <strong>${escapeHtmlSafe(nextTierName)}</strong>${nextPctSuffix}`;
    } else if (nextTierName) {
      html =
        `💎 Hạng của bạn: <strong>${escapeHtmlSafe(currentTierName)}</strong> ` +
        `(Giảm tự động <strong class="vip-num">-${currentPct}%</strong>) • ` +
        `Lên <strong>${escapeHtmlSafe(nextTierName)}</strong>${nextPctSuffix}`;
    } else {
      html =
        `💎 Hạng của bạn: <strong>${escapeHtmlSafe(currentTierName)}</strong> ` +
        `(Giảm tự động <strong class="vip-num">-${currentPct}%</strong>)`;
    }
  } else {
    strip.dataset.vipStripState = "standard";
    if (nextTierName && norm.spendVerified && amountToNext > 0) {
      html =
        `💎 SĐT <span class="vip-num">${escapeHtmlSafe(maskedPhone)}</span> • ` +
        `Còn thiếu <strong class="vip-num" data-vnd="${amountToNext}">${escapeHtmlSafe(formatDthPrice(amountToNext))}</strong> ` +
        `lên <strong>${escapeHtmlSafe(nextTierName)}</strong>${nextPctSuffix}`;
    } else if (nextTierName) {
      html = `💎 SĐT <span class="vip-num">${escapeHtmlSafe(maskedPhone)}</span> • Mục tiêu: <strong>${escapeHtmlSafe(nextTierName)}</strong>${nextPctSuffix}`;
    } else {
      html =
        `💎 SĐT <span class="vip-num">${escapeHtmlSafe(maskedPhone)}</span> • ` +
        `Tích lũy tự động nhận ưu đãi đến <strong class="vip-num">-${gHomeVipMaxPct}%</strong>`;
    }
  }

  if (textEl) textEl.innerHTML = html;
  if (progressWrap) progressWrap.hidden = false;
  if (progressFill) {
    progressFill.style.width = `${progressPct}%`;
    const bar = progressFill.closest('[role="progressbar"]');
    if (bar) bar.setAttribute("aria-valuenow", String(Math.round(progressPct)));
  }
  if (progressPctEl) progressPctEl.textContent = `${norm.spendVerified ? "" : "~"}${Math.round(progressPct)}%`;
  if (ctaBtn) ctaBtn.textContent = `Xem ${tierCount} Mốc VIP ▸`;
  try { renderDrawerVipRank(norm); } catch (_) {}
}
window.renderVipAboveFoldStrip = renderVipAboveFoldStrip;

function renderHomeVipPassCard(norm = null) {
  const card = document.getElementById("homeVipPassCard");
  if (!card) return;

  hydrateHomeVipTiersFromDomIfEmpty();
  const phoneEl = document.getElementById("homeVipPassPhone");
  const tierNameEl = document.getElementById("homeVipPassTierName");
  const discountEl = document.getElementById("homeVipPassDiscount");
  const progressFill = document.getElementById("homeVipPassProgressFill");
  const progressLabel = document.getElementById("homeVipPassProgressLabel");
  const maxBadge = document.getElementById("homeVipPassMaxBadge");
  const progressWrap =
    document.getElementById("homeVipPassProgressWrap") ||
    card.querySelector(".home-vip-pass-progress-block");
  const progressPctEl = document.getElementById("homeVipPassProgressPct");
  const statusChip = document.getElementById("homeVipPassStatusChip");

  if (!norm || !norm.ok) {
    const firstTier = gHomeVipTiers[0] || null;
    card.dataset.passState = "idle";
    if (phoneEl) phoneEl.textContent = "••• •••• •••";
    if (tierNameEl) tierNameEl.textContent = "Thành viên DTHub";
    if (discountEl) discountEl.textContent = "-0%";
    if (progressFill) {
      progressFill.style.width = "0%";
      const bar = progressFill.closest('[role="progressbar"]');
      if (bar) bar.setAttribute("aria-valuenow", "0");
    }
    if (progressPctEl) progressPctEl.textContent = "0%";
    if (progressWrap && (!maxBadge || !progressWrap.contains(maxBadge))) {
      progressWrap.hidden = false;
    }
    if (maxBadge) maxBadge.hidden = true;
    if (statusChip) statusChip.textContent = "CHƯA ĐỊNH DANH";
    if (progressLabel) {
      progressLabel.textContent = firstTier
        ? `Mốc khởi đầu: ${firstTier.name} (-${firstTier.discount_pct}%) từ ${formatVipVnd(firstTier.min_spent)}`
        : "Nhập SĐT Zalo để hiển thị tiến độ nâng hạng VIP của bạn";
    }
    return;
  }

  const matchInfo = resolveHomeVipTierIndices(norm, gHomeVipTiers);
  const resolvedPhone = norm.maskedPhone || maskHomeVipPhone(norm.phone || gHomeVipActivePhone);
  const isMax = Boolean(
    norm.vipEnabled !== false &&
    norm.isMaxTier &&
    Number(norm.discountPct) > 0 &&
    resolvedPhone &&
    resolvedPhone !== "••• •••• •••"
  );
  const hasVip = norm.discountPct > 0 || matchInfo.currentIdx > 0;
  const pctRounded = Math.round(clampVipNum(isMax ? 100 : norm.progressPct, 0, 100));
  const nextTierName = norm.nextTierName || (matchInfo.nextTier ? matchInfo.nextTier.name : "");
  const nextPct = Math.max(
    0,
    Math.round(Number(norm.nextTierDiscountPct || (matchInfo.nextTier ? matchInfo.nextTier.discount_pct : 0)) || 0)
  );

  card.dataset.passState = isMax ? "max" : (hasVip ? "active" : "standard");
  if (phoneEl) phoneEl.textContent = norm.maskedPhone || maskHomeVipPhone(norm.phone || gHomeVipActivePhone);
  if (tierNameEl) tierNameEl.textContent = norm.tierName || (hasVip ? "VIP DTHub" : "Thành viên DTHub");
  if (discountEl) discountEl.textContent = `-${Math.max(0, Math.round(norm.discountPct))}%`;
  if (progressFill) {
    progressFill.style.width = `${pctRounded}%`;
    const bar = progressFill.closest('[role="progressbar"]');
    if (bar) bar.setAttribute("aria-valuenow", String(pctRounded));
  }
  if (progressPctEl) progressPctEl.textContent = `${norm.spendVerified ? "" : "~"}${pctRounded}%`;
  if (statusChip) {
    if (!norm.vipEnabled) statusChip.textContent = "TẠM BẢO TRÌ";
    else if (isMax) statusChip.textContent = "MAX PRIVILEGE";
    else if (hasVip) statusChip.textContent = "ĐÃ KÍCH HOẠT";
    else statusChip.textContent = "ĐANG TÍCH LŨY";
  }
  if (maxBadge) maxBadge.hidden = !isMax;
  if (progressWrap && (!maxBadge || !progressWrap.contains(maxBadge))) {
    progressWrap.hidden = isMax;
  }
  if (progressLabel) {
    if (isMax) {
      progressLabel.textContent = "Bạn đang sở hữu mức chiết khấu đặc quyền cao nhất tại DTHub.";
    } else if (nextTierName && norm.amountToNext > 0) {
      const nextPctText = nextPct > 0 ? ` (-${nextPct}%)` : "";
      progressLabel.textContent = `Cần thêm ${formatVipVnd(norm.amountToNext)} để mở khóa ${nextTierName}${nextPctText} (${pctRounded}%)`;
    } else if (nextTierName) {
      const nextPctText = nextPct > 0 ? ` (-${nextPct}%)` : "";
      progressLabel.textContent = `Mục tiêu tiếp theo: ${nextTierName}${nextPctText}`;
    } else {
      progressLabel.textContent = "Đặt đơn với SĐT Zalo này để bắt đầu tích lũy đặc quyền.";
    }
  }
}

function applyHomeVipTierCardState(card, tier, matchInfo) {
  if (!card || !tier) return;
  const isCurrent = matchInfo.currentIdx > 0 && tier.tier_index === matchInfo.currentIdx;
  const isNext = !isCurrent && matchInfo.nextIdx > 0 && tier.tier_index === matchInfo.nextIdx;
  const isUnlocked = !isCurrent && matchInfo.currentIdx > 0 && tier.tier_index < matchInfo.currentIdx;

  card.classList.toggle("is-current-tier", isCurrent);
  card.classList.toggle("is-next-tier", isNext);
  card.classList.toggle("is-unlocked-tier", isUnlocked);
  card.dataset.tierState = isCurrent ? "current" : (isNext ? "next" : (isUnlocked ? "unlocked" : ""));

  const badgeEl = card.querySelector("[data-tier-status], .home-vip-tier-status, .home-vip-tier-badge, .vip-tier-badge");
  if (badgeEl) {
    if (isCurrent) {
      badgeEl.textContent = "ĐANG SỞ HỮU";
      badgeEl.hidden = false;
      badgeEl.classList.add("is-current");
      badgeEl.classList.remove("is-next", "is-unlocked");
    } else if (isNext) {
      badgeEl.textContent = "MỤC TIÊU TIẾP THEO";
      badgeEl.hidden = false;
      badgeEl.classList.add("is-next");
      badgeEl.classList.remove("is-current", "is-unlocked");
    } else if (isUnlocked) {
      badgeEl.textContent = "ĐÃ VƯỢT QUA";
      badgeEl.hidden = false;
      badgeEl.classList.add("is-unlocked");
      badgeEl.classList.remove("is-current", "is-next");
    } else {
      badgeEl.textContent = "";
      badgeEl.hidden = true;
      badgeEl.classList.remove("is-current", "is-next", "is-unlocked");
    }
  }

  const noteEl = card.querySelector("[data-tier-note], .home-vip-tier-note, .vip-tier-status-note");
  if (noteEl) {
    if (isCurrent) {
      noteEl.textContent = "Đang tự động áp dụng khi thanh toán VietQR";
      noteEl.hidden = false;
    } else if (isNext && gHomeVipLastCheck && gHomeVipLastCheck.amountToNext > 0) {
      noteEl.textContent = `Cần thêm ${formatVipVnd(gHomeVipLastCheck.amountToNext)} để mở khóa`;
      noteEl.hidden = false;
    } else {
      noteEl.textContent = "";
      noteEl.hidden = true;
    }
  }
}

function buildHomeVipTierCardEl(tier, matchInfo) {
  const card = document.createElement("article");
  card.className = "home-vip-tier-card";
  card.dataset.tierIndex = String(tier.tier_index);
  card.dataset.tierCode = tier.tier;
  card.dataset.tierName = tier.name;
  card.dataset.minSpent = String(tier.min_spent);
  card.dataset.discountPct = String(tier.discount_pct);
  card.dataset.accentTier = tier.accent_tier;

  const accentLine = document.createElement("div");
  accentLine.className = "home-vip-tier-accent-line";
  accentLine.setAttribute("aria-hidden", "true");
  card.appendChild(accentLine);

  const top = document.createElement("div");
  top.className = "home-vip-tier-top";

  const ordinal = document.createElement("span");
  ordinal.className = "home-vip-tier-ordinal vip-num";
  ordinal.textContent = `MỐC ${padVipTierIndex(tier.tier_index)}`;
  top.appendChild(ordinal);

  const badge = document.createElement("span");
  badge.className = "home-vip-tier-status";
  badge.setAttribute("data-tier-status", "1");
  badge.hidden = true;
  top.appendChild(badge);
  card.appendChild(top);

  const nameEl = document.createElement("h4");
  nameEl.className = "home-vip-tier-name";
  nameEl.textContent = tier.name;
  card.appendChild(nameEl);

  const rateRow = document.createElement("div");
  rateRow.className = "home-vip-tier-rate-row";

  const discEl = document.createElement("span");
  discEl.className = "home-vip-tier-discount vip-num";
  discEl.textContent = `-${tier.discount_pct}%`;
  rateRow.appendChild(discEl);

  const capEl = document.createElement("span");
  capEl.className = "home-vip-tier-rate-caption";
  capEl.textContent = "trên mỗi đơn";
  rateRow.appendChild(capEl);
  card.appendChild(rateRow);

  const hairline = document.createElement("div");
  hairline.className = "home-vip-tier-hairline";
  hairline.setAttribute("aria-hidden", "true");
  card.appendChild(hairline);

  const thresh = document.createElement("div");
  thresh.className = "home-vip-tier-threshold";

  const threshLabel = document.createElement("span");
  threshLabel.className = "home-vip-tier-threshold-label";
  threshLabel.textContent = "Tổng tích lũy từ";
  thresh.appendChild(threshLabel);

  const threshVal = document.createElement("span");
  threshVal.className = "home-vip-tier-threshold-value vip-num";
  setElementVndPrice(threshVal, tier.min_spent);
  thresh.appendChild(threshVal);
  card.appendChild(thresh);

  applyHomeVipTierCardState(card, tier, matchInfo);
  return card;
}

function renderHomeVipTierGrid() {
  const grid = document.getElementById("homeVipTierGrid");
  if (!grid) return;

  hydrateHomeVipTiersFromDomIfEmpty();
  if (gHomeVipTiers.length === 0) return;

  const matchInfo = resolveHomeVipTierIndices(gHomeVipLastCheck, gHomeVipTiers);
  grid.dataset.tierCount = String(gHomeVipTiers.length);

  document.querySelectorAll(".js-vip-tier-count").forEach((el) => {
    el.textContent = String(gHomeVipTiers.length);
  });

  const existingCards = Array.from(grid.querySelectorAll(".home-vip-tier-card"));
  const canPatchInPlace =
    existingCards.length === gHomeVipTiers.length &&
    existingCards.every((card, idx) => {
      const t = gHomeVipTiers[idx];
      const cIdx = parseInt(card.dataset.tierIndex, 10) || (idx + 1);
      const cPct = parseInt(card.dataset.discountPct, 10);
      const cMin = parseInt(card.dataset.minSpent, 10);
      const cName = String(card.dataset.tierName || "").trim();
      return (
        cIdx === t.tier_index &&
        cPct === t.discount_pct &&
        cMin === t.min_spent &&
        (!cName || cName === t.name)
      );
    });

  if (canPatchInPlace) {
    existingCards.forEach((card, idx) => {
      const t = gHomeVipTiers[idx];
      card.dataset.accentTier = t.accent_tier;
      const threshValEl = card.querySelector(".home-vip-tier-threshold-value");
      if (threshValEl) {
        setElementVndPrice(threshValEl, t.min_spent);
      }
      applyHomeVipTierCardState(card, t, matchInfo);
    });
    return;
  }

  const frag = document.createDocumentFragment();
  for (let i = 0; i < gHomeVipTiers.length; i += 1) {
    frag.appendChild(buildHomeVipTierCardEl(gHomeVipTiers[i], matchInfo));
  }
  grid.textContent = "";
  grid.appendChild(frag);
}
window.renderHomeVipTierGrid = renderHomeVipTierGrid;

function readPresetAmountFromButton(btn) {
  if (!btn) return 0;
  const raw =
    btn.dataset.amount ??
    btn.dataset.simPreset ??
    btn.dataset.preset ??
    btn.dataset.value ??
    btn.getAttribute("data-amount") ??
    btn.getAttribute("data-sim-preset") ??
    btn.textContent;
  const digits = String(raw || "").replace(/\D/g, "");
  return parseInt(digits, 10) || 0;
}

function renderHomeVipSimulator() {
  hydrateHomeVipTiersFromDomIfEmpty();
  const slider = document.getElementById("homeVipSimSlider");
  const amountEl = document.getElementById("homeVipSimAmount");
  const tableEl = document.getElementById("homeVipSimTable");
  const presetBtns = Array.from(document.querySelectorAll(".home-vip-sim-preset"));

  const amount = clampVipNum(
    Math.round(gHomeVipSimAmount / HOME_VIP_SIM_STEP) * HOME_VIP_SIM_STEP,
    HOME_VIP_SIM_MIN,
    HOME_VIP_SIM_MAX
  );
  gHomeVipSimAmount = amount;

  if (slider) {
    if (String(slider.value) !== String(amount)) {
      slider.value = String(amount);
    }
    const pct = ((amount - HOME_VIP_SIM_MIN) / (HOME_VIP_SIM_MAX - HOME_VIP_SIM_MIN)) * 100;
    slider.style.setProperty("--slider-pct", `${clampVipNum(pct, 0, 100)}%`);
  }
  if (amountEl) {
    setElementVndPrice(amountEl, amount);
  }

  presetBtns.forEach((btn) => {
    const val = readPresetAmountFromButton(btn);
    if (val > 0) {
      setElementVndPrice(btn, val);
    }
    const active = val === amount;
    btn.classList.toggle("is-active", active);
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });

  if (!tableEl) return;

  const matchInfo = resolveHomeVipTierIndices(gHomeVipLastCheck, gHomeVipTiers);
  const tag = String(tableEl.tagName || "").toUpperCase();
  let tbodyTarget = null;
  if (tag === "TBODY") {
    tbodyTarget = tableEl;
  } else if (tag === "TABLE") {
    tbodyTarget = (tableEl.tBodies && tableEl.tBodies[0]) || tableEl.querySelector("tbody");
    if (!tbodyTarget) {
      tbodyTarget = document.createElement("tbody");
      tableEl.appendChild(tbodyTarget);
    }
  } else {
    tbodyTarget = tableEl.querySelector("tbody");
  }

  const frag = document.createDocumentFragment();
  if (!tbodyTarget && gHomeVipTiers.length > 0) {
    const headRow = document.createElement("div");
    headRow.className = "home-vip-sim-list-head";
    headRow.setAttribute("aria-hidden", "true");
    ["Hạng VIP", "Ưu đãi", "Tiết kiệm", "Thanh toán thực tế"].forEach((lbl) => {
      const sp = document.createElement("span");
      sp.textContent = lbl;
      headRow.appendChild(sp);
    });
    frag.appendChild(headRow);
  }
  for (let i = 0; i < gHomeVipTiers.length; i += 1) {
    const tier = gHomeVipTiers[i];
    const { saved, payable } = computeHomeVipDiscounted(amount, tier.discount_pct);
    const isCurrentTier = matchInfo.currentIdx > 0 && tier.tier_index === matchInfo.currentIdx;

    if (tbodyTarget) {
      const tr = document.createElement("tr");
      tr.className = `home-vip-sim-row${isCurrentTier ? " is-current-tier is-user-tier" : ""}`;
      tr.dataset.simTierIndex = String(tier.tier_index);
      tr.dataset.accentTier = tier.accent_tier;

      const tdName = document.createElement("td");
      tdName.className = "home-vip-sim-cell-tier";
      const nameSpan = document.createElement("span");
      nameSpan.className = "home-vip-sim-tier-name";
      nameSpan.textContent = tier.name;
      tdName.appendChild(nameSpan);
      if (isCurrentTier) {
        const ownBadge = document.createElement("span");
        ownBadge.className = "home-vip-sim-own-tag";
        ownBadge.textContent = "ĐANG SỞ HỮU";
        tdName.appendChild(ownBadge);
      }
      tr.appendChild(tdName);

      const tdRate = document.createElement("td");
      tdRate.className = "home-vip-sim-cell-rate vip-num";
      tdRate.textContent = `-${tier.discount_pct}%`;
      tr.appendChild(tdRate);

      const tdSaved = document.createElement("td");
      tdSaved.className = "home-vip-sim-cell-saved vip-num";
      setElementVndPrice(tdSaved, saved, { prefix: "-" });
      tr.appendChild(tdSaved);

      const tdFinal = document.createElement("td");
      tdFinal.className = "home-vip-sim-cell-final vip-num";
      setElementVndPrice(tdFinal, payable);
      tr.appendChild(tdFinal);

      frag.appendChild(tr);
    } else {
      const row = document.createElement("div");
      row.className = `home-vip-sim-row${isCurrentTier ? " is-current-tier is-user-tier" : ""}`;
      row.setAttribute("role", "listitem");
      row.dataset.simTierIndex = String(tier.tier_index);
      row.dataset.accentTier = tier.accent_tier;

      const colTier = document.createElement("div");
      colTier.className = "home-vip-sim-col-tier";
      const nameSpan = document.createElement("span");
      nameSpan.className = "home-vip-sim-tier-name";
      nameSpan.textContent = tier.name;
      colTier.appendChild(nameSpan);
      if (isCurrentTier) {
        const ownBadge = document.createElement("span");
        ownBadge.className = "home-vip-sim-own-tag";
        ownBadge.textContent = "ĐANG SỞ HỮU";
        colTier.appendChild(ownBadge);
      }
      row.appendChild(colTier);

      const colRate = document.createElement("div");
      colRate.className = "home-vip-sim-col-rate";
      const mRateLbl = document.createElement("span");
      mRateLbl.className = "home-vip-sim-mobile-label";
      mRateLbl.textContent = "Ưu đãi";
      colRate.appendChild(mRateLbl);
      const ratePill = document.createElement("span");
      ratePill.className = "home-vip-sim-rate-pill vip-num";
      ratePill.textContent = `-${tier.discount_pct}%`;
      colRate.appendChild(ratePill);
      row.appendChild(colRate);

      const colSaved = document.createElement("div");
      colSaved.className = "home-vip-sim-col-saved";
      const mSavedLbl = document.createElement("span");
      mSavedLbl.className = "home-vip-sim-mobile-label";
      mSavedLbl.textContent = "Tiết kiệm";
      colSaved.appendChild(mSavedLbl);
      const savedVal = document.createElement("span");
      savedVal.className = "home-vip-sim-saved-val vip-num";
      setElementVndPrice(savedVal, saved, { prefix: "-" });
      colSaved.appendChild(savedVal);
      row.appendChild(colSaved);

      const colFinal = document.createElement("div");
      colFinal.className = "home-vip-sim-col-final";
      const mFinalLbl = document.createElement("span");
      mFinalLbl.className = "home-vip-sim-mobile-label";
      mFinalLbl.textContent = "Thanh toán";
      colFinal.appendChild(mFinalLbl);
      const finalVal = document.createElement("span");
      finalVal.className = "home-vip-sim-final-val vip-num";
      setElementVndPrice(finalVal, payable);
      colFinal.appendChild(finalVal);
      row.appendChild(colFinal);

      frag.appendChild(row);
    }
  }

  const targetContainer = tbodyTarget || tableEl;
  targetContainer.textContent = "";
  targetContainer.appendChild(frag);
}
window.renderHomeVipSimulator = renderHomeVipSimulator;

function setHomeVipLookupFeedback(message, type = "") {
  const msgEl = document.getElementById("homeVipLookupMsg");
  if (!msgEl) return;
  msgEl.classList.remove("is-error", "is-success", "is-info");
  if (!message) {
    msgEl.textContent = "";
    delete msgEl.dataset.state;
    return;
  }
  if (type) {
    msgEl.classList.add(`is-${type}`);
    msgEl.dataset.state = type;
  } else {
    delete msgEl.dataset.state;
  }
  msgEl.textContent = message;
}

function setHomeVipLookupLoading(loading) {
  const btn = document.getElementById("homeVipLookupBtn");
  if (!btn) return;
  btn.disabled = Boolean(loading);
  btn.classList.toggle("is-loading", Boolean(loading));
}

function applyResolvedHomeVipCheck(rawData, phone, badgeEl = null, badgeId = "mxhVipBadge") {
  const norm = normalizeVipCheckPayload(rawData, phone);
  if (!norm) {
    window.gHotlikePhoneVipPct = 0;
    window.gHotlikeVipDiscountPct = Math.max(window.gHotlikeUidVipPct || 0, 0);
    window.gMxhVipDiscountPct = 0;
    window.gDthPartnerProfile = null;
    if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary();
    if (typeof updateMxhSummary === "function") updateMxhSummary();
    if (typeof renderCartModalBody === "function") renderCartModalBody();
    renderVipZaloInlineHints(null);
    if (badgeEl && badgeId !== "hotLikeVipBadge") {
      badgeEl.style.display = "none";
      badgeEl.innerHTML = "";
    }
    return null;
  }

  if (norm.vipEnabled === false) {
    applyPublicVipMeta({ vip_enabled: false });
    return norm;
  }

  const cleanPhone = normalizeVnZalo(phone);
  if (/^0[35789]\d{8}$/.test(cleanPhone)) {
    gHomeVipActivePhone = cleanPhone;
  }
  gHomeVipLastCheck = norm;

  const pct = norm.discountPct;
  window.gHotlikePhoneVipPct = pct;
  window.gHotlikeVipDiscountPct = Math.max(window.gHotlikeUidVipPct || 0, window.gHotlikePhoneVipPct || 0);
  window.gMxhVipDiscountPct = Number(rawData.partner_discounts?.mxh ?? pct);
  window.gDthPartnerProfile = rawData.partner_discounts ? {tier:rawData.partner_tier, next:Number(rawData.partner_amount_to_next_tier || 0), rates:rawData.partner_discounts} : null;
  if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary();
  if (typeof updateMxhSummary === "function") updateMxhSummary();
  if (typeof renderCartModalBody === "function") renderCartModalBody();

  renderVipZaloInlineHints(norm);
  const mxhBadge = document.getElementById("mxhVipBadge");
  if (mxhBadge && badgeId !== "mxhVipBadge") {
    renderMxhVipBadgeElement(mxhBadge, norm);
  }
  if (badgeEl && badgeId !== "hotLikeVipBadge") {
    renderMxhVipBadgeElement(badgeEl, norm);
  } else if (badgeEl && badgeId === "hotLikeVipBadge") {
    badgeEl.style.display = "none";
    badgeEl.innerHTML = "";
  }

  renderVipAboveFoldStrip(norm);
  renderHomeVipPassCard(norm);
  renderHomeVipTierGrid();
  renderHomeVipSimulator();

  const homePhoneInput = document.getElementById("homeVipPhoneInput");
  if (homePhoneInput && cleanPhone && !homePhoneInput.value.trim()) {
    homePhoneInput.value = cleanPhone;
  }

  return norm;
}

async function fetchHomeVipCheck(phone, options = {}) {
  const cleanPhone = normalizeVnZalo(phone);
  if (!/^0[35789]\d{8}$/.test(cleanPhone)) {
    return { ok: false, status: 400, error: "Số điện thoại Zalo không hợp lệ." };
  }

  const forceFresh = Boolean(options && options.forceFresh);
  if (!forceFresh) {
    const cached = getCachedVipCheckResult("phone", cleanPhone);
    if (cached) {
      return { ok: true, status: 200, data: cached, fromCache: true };
    }
  }

  const flightKey = `phone:${cleanPhone}`;
  try {
    let reqPromise = gVipCheckInFlight.get(flightKey);
    if (!reqPromise) {
      reqPromise = fetch(`/api/vip/check?phone=${encodeURIComponent(cleanPhone)}`)
        .then(async (res) => {
          const body = await res.json().catch(() => null);
          if (res.ok && body && (body.ok || body.success)) {
            setCachedVipCheckResult("phone", cleanPhone, body);
          }
          return { ok: Boolean(res.ok && body && (body.ok || body.success)), status: res.status, data: body };
        })
        .finally(() => {
          gVipCheckInFlight.delete(flightKey);
        });
      gVipCheckInFlight.set(flightKey, reqPromise);
    }
    const resObj = await reqPromise;
    if (resObj && typeof resObj === "object" && "status" in resObj) {
      return resObj;
    }
    return { ok: Boolean(resObj && (resObj.ok || resObj.success)), status: resObj ? 200 : 500, data: resObj };
  } catch (_) {
    return { ok: false, status: 0, error: "Kết nối tạm gián đoạn. Vui lòng thử lại." };
  }
}

async function handleHomeVipLookupSubmit(rawVal, options = {}) {
  const opts = options || {};
  const inputEl = document.getElementById("homeVipPhoneInput");
  const phone = normalizeVnZalo(rawVal !== undefined ? rawVal : (inputEl ? inputEl.value : ""));

  if (!/^0[35789]\d{8}$/.test(phone)) {
    if (!opts.silent) {
      if (inputEl) {
        inputEl.setAttribute("aria-invalid", "true");
        if (opts.focusOnError) {
          try { inputEl.focus(); } catch (_) {}
        }
      }
      setHomeVipLookupFeedback("Vui lòng nhập đúng SĐT Zalo 10 chữ số (đầu 03, 05, 07, 08, 09).", "error");
    }
    return null;
  }

  if (inputEl) {
    inputEl.setAttribute("aria-invalid", "false");
    if (inputEl.value !== phone) inputEl.value = phone;
  }
  syncCustomerZaloInputs(phone, inputEl || null);

  if (!opts.silent) {
    setHomeVipLookupLoading(true);
    setHomeVipLookupFeedback("Đang đồng bộ hạng đặc quyền VIP...", "info");
  }

  try {
    const res = await fetchHomeVipCheck(phone, { forceFresh: Boolean(opts.forceFresh) });
    if (res.status === 429) {
      if (!opts.silent) {
        setHomeVipLookupFeedback("Bạn đang tra cứu hơi nhanh — vui lòng đợi khoảng 1 phút rồi thử lại.", "error");
      }
      return null;
    }
    if (!res.ok || !res.data) {
      const errMsg = (res.data && (res.data.error || res.data.msg)) || res.error || "Không thể tra cứu hạng VIP lúc này.";
      if (!opts.silent) {
        setHomeVipLookupFeedback(String(errMsg), "error");
      }
      return null;
    }

    const norm = applyResolvedHomeVipCheck(res.data, phone, document.getElementById("mxhVipBadge"), "mxhVipBadge");
    if (!opts.silent && norm) {
      if (!norm.vipEnabled) {
        setHomeVipLookupFeedback("Chương trình VIP đang tạm bảo trì. Dữ liệu tích lũy vẫn được bảo toàn.", "info");
      } else if (norm.isMaxTier) {
        setHomeVipLookupFeedback(`Chúc mừng! SĐT ${norm.maskedPhone} đã mở khóa hạng cao nhất ${norm.tierName} (-${norm.discountPct}%).`, "success");
      } else if (norm.discountPct > 0) {
        setHomeVipLookupFeedback(`Hạng ưu đãi ${norm.tierName} (-${norm.discountPct}%) cho SĐT ${norm.maskedPhone}.`, "success");
      } else {
        setHomeVipLookupFeedback(`Đã kết nối SĐT ${norm.maskedPhone} — hãy tiếp tục tích lũy để mở khóa mốc VIP đầu tiên.`, "info");
      }
    }
    return norm;
  } finally {
    if (!opts.silent) {
      setHomeVipLookupLoading(false);
    }
  }
}

function initHomeVipPanel() {
  hydrateHomeVipTiersFromDomIfEmpty();
  const slider = document.getElementById("homeVipSimSlider");
  if (slider) {
    const initVal = parseInt(slider.value, 10);
    if (Number.isFinite(initVal) && initVal >= HOME_VIP_SIM_MIN && initVal <= HOME_VIP_SIM_MAX) {
      gHomeVipSimAmount = initVal;
    }
  }

  if (!gHomeVipPanelBound) {
    gHomeVipPanelBound = true;

    const form = document.getElementById("homeVipLookupForm");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const inp = document.getElementById("homeVipPhoneInput");
        handleHomeVipLookupSubmit(inp ? inp.value : "", { forceFresh: false, focusOnError: true, silent: false });
      });
    }

    const phoneInput = document.getElementById("homeVipPhoneInput");
    if (phoneInput) {
      phoneInput.addEventListener("input", () => {
        phoneInput.setAttribute("aria-invalid", "false");
      });
    }

    if (slider) {
      const onSliderChange = () => {
        const raw = parseInt(slider.value, 10) || HOME_VIP_SIM_MIN;
        gHomeVipSimAmount = clampVipNum(
          Math.round(raw / HOME_VIP_SIM_STEP) * HOME_VIP_SIM_STEP,
          HOME_VIP_SIM_MIN,
          HOME_VIP_SIM_MAX
        );
        renderHomeVipSimulator();
      };
      slider.addEventListener("input", onSliderChange);
      slider.addEventListener("change", onSliderChange);
    }

    document.querySelectorAll(".home-vip-sim-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const presetVal = readPresetAmountFromButton(btn);
        if (presetVal > 0) {
          gHomeVipSimAmount = clampVipNum(presetVal, HOME_VIP_SIM_MIN, HOME_VIP_SIM_MAX);
          renderHomeVipSimulator();
        }
      });
    });
  }

  const phoneInput = document.getElementById("homeVipPhoneInput");
  if (phoneInput && !phoneInput.value.trim()) {
    const saved = readSavedVipZaloPhone();
    if (saved) phoneInput.value = saved;
  }

  renderHomeVipPassCard(gHomeVipLastCheck);
  renderHomeVipTierGrid();
  renderHomeVipSimulator();
}

if (typeof window !== "undefined") {
  window.syncCustomerZaloInputs = syncCustomerZaloInputs;
  window.handleHomeVipLookupSubmit = handleHomeVipLookupSubmit;
  window.addEventListener("dth:auth-ready", (ev) => {
    const linkedPhone = normalizeVnZalo(ev && ev.detail && ev.detail.phone);
    if (!/^0[35789]\d{8}$/.test(linkedPhone)) return;
    syncCustomerZaloInputs(linkedPhone, null);
    if (!gHomeVipLastCheck || gHomeVipActivePhone !== linkedPhone) {
      handleHomeVipLookupSubmit(linkedPhone, { silent: true, forceFresh: false });
    }
  });
}

async function hydrateHomeVipPanel(options = {}) {
  const opts = options || {};
  initHomeVipPanel();

  await ensurePublicVipMetaLoaded({ requireTiers: true });
  renderHomeVipTierGrid();
  renderHomeVipSimulator();

  if (opts.loadSavedPhone !== false) {
    const phoneInput = document.getElementById("homeVipPhoneInput");
    const candidate = normalizeVnZalo((phoneInput && phoneInput.value) || gHomeVipActivePhone || readSavedVipZaloPhone());
    if (/^0[35789]\d{8}$/.test(candidate)) {
      if (phoneInput && !phoneInput.value.trim()) {
        phoneInput.value = candidate;
      }
      if (!gHomeVipLastCheck || gHomeVipActivePhone !== candidate) {
        await handleHomeVipLookupSubmit(candidate, { silent: true, forceFresh: false });
      } else {
        renderHomeVipPassCard(gHomeVipLastCheck);
        renderHomeVipTierGrid();
        renderHomeVipSimulator();
      }
    } else {
      renderHomeVipPassCard(gHomeVipLastCheck);
    }
  }
}

function openInlineVipTab({ scroll = true } = {}) {
  if (!gHomeVipEnabled) return false;
  if (!document.getElementById("panel-vip")) return false;

  ensureTabModuleInited("vip");
  gSuppressNextTabScroll = true;
  try {
    switchTab("vip");
  } finally {
    gSuppressNextTabScroll = false;
  }
  syncVipAboveFoldStripVisibility("vip");
  hydrateHomeVipPanel({ loadSavedPhone: true });

  const reducedMotion = Boolean(
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  const behavior = reducedMotion ? "auto" : "smooth";

  const tabBtn = document.getElementById("tab-vip");
  const nav = document.getElementById("mainServiceNav");
  if (tabBtn && nav && nav.scrollWidth > nav.clientWidth + 2 && typeof tabBtn.scrollIntoView === "function") {
    try {
      tabBtn.scrollIntoView({ behavior, inline: "center", block: "nearest" });
    } catch (_) {}
  }

  if (scroll !== false) {
    const target = document.getElementById("mainServiceNav") || document.getElementById("panel-vip");
    if (target) {
      try {
        const rect = target.getBoundingClientRect();
        const top = Math.max(0, Math.round(rect.top + (window.scrollY || window.pageYOffset || 0) - 72));
        window.scrollTo({ top, behavior });
      } catch (_) {
        try {
          if (typeof target.scrollIntoView === "function") {
            target.scrollIntoView({ behavior, block: "start" });
          }
        } catch (__) {}
      }
    }
  }
  return true;
}
window.openInlineVipTab = openInlineVipTab;

function handleHomeVipOrderNowClick() {
  const homeInput = document.getElementById("homeVipPhoneInput");
  const typedPhone = normalizeVnZalo(homeInput ? homeInput.value : "");
  const phoneToApply = /^0[35789]\d{8}$/.test(typedPhone)
    ? typedPhone
    : (/^0[35789]\d{8}$/.test(gHomeVipActivePhone) ? gHomeVipActivePhone : "");

  if (phoneToApply) {
    syncCustomerZaloInputs(phoneToApply, null);
    checkPhoneVipTier(phoneToApply, "mxhVipBadge", "phone");
  }

  const targetTab = getPrimaryEnabledOrderTab();
  gSuppressNextTabScroll = true;
  try {
    switchTab(targetTab);
  } finally {
    gSuppressNextTabScroll = false;
  }

  const reducedMotion = Boolean(
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  const behavior = reducedMotion ? "auto" : "smooth";
  const panelEl = document.getElementById(`panel-${targetTab}`);
  const scrollTarget = (panelEl && (panelEl.querySelector("form, .order-card, .glass-card") || panelEl)) || panelEl;
  if (scrollTarget) {
    try {
      const rect = scrollTarget.getBoundingClientRect();
      const top = Math.max(0, Math.round(rect.top + (window.scrollY || window.pageYOffset || 0) - 80));
      window.scrollTo({ top, behavior });
    } catch (_) {
      try {
        if (typeof scrollTarget.scrollIntoView === "function") {
          scrollTarget.scrollIntoView({ behavior, block: "start" });
        }
      } catch (__) {}
    }
  }
}
window.handleHomeVipOrderNowClick = handleHomeVipOrderNowClick;

function initHomeVipAboveFoldBoot(initialTabKey = "") {
  hydrateHomeVipTiersFromDomIfEmpty();
  syncVipAboveFoldStripVisibility(initialTabKey);

  if (!gHomeVipEnabled) return;

  const savedPhone = readSavedVipZaloPhone();
  if (savedPhone) {
    const cached = getCachedVipCheckResult("phone", savedPhone);
    if (cached) {
      applyResolvedHomeVipCheck(cached, savedPhone, document.getElementById("mxhVipBadge"), "mxhVipBadge");
    } else {
      renderVipAboveFoldStrip(null);
      checkPhoneVipTier(savedPhone, "mxhVipBadge", "phone");
    }
  } else {
    renderVipAboveFoldStrip(null);
  }
}

const VIP_CHECKER_CONFIGS = [
  { inputId: "csZaloInput", badgeId: "csVipBadge", param: "phone" },
  { inputId: "locketZaloInput", badgeId: "locketVipBadge", param: "phone" },
  { inputId: "mxhZaloInput", badgeId: "mxhVipBadge", param: "phone" },
  { inputId: "premZaloInput", badgeId: "premVipBadge", param: "phone" },
  { inputId: "cartZaloInput", badgeId: "cartVipBadge", param: "phone" },
  { inputId: "hotLikeUid", badgeId: "hotLikeVipBadge", param: "uid" },
  { inputId: "hotLikeZalo", badgeId: "hotLikeVipBadge", param: "phone" }
];

function checkVipForInput(inputEl, immediate = false) {
  if (!inputEl || !inputEl.id) return;
  const cfg = VIP_CHECKER_CONFIGS.find((item) => item.inputId === inputEl.id);
  if (!cfg) return;

  const rawVal = String(inputEl.value || "").trim();
  const val = cfg.param === "phone" ? normalizeVnZalo(rawVal) : rawVal;
  const timerKey = cfg.param === "phone" ? "__phone_shared__" : cfg.inputId;
  clearTimeout(gVipDebounceTimers[timerKey]);

  const valid = cfg.param === "phone"
    ? /^0[35789]\d{8}$/.test(val)
    : (val.length >= 6);

  if (valid) {
    if (immediate) {
      checkPhoneVipTier(val, cfg.badgeId, cfg.param);
    } else {
      gVipDebounceTimers[timerKey] = setTimeout(() => {
        checkPhoneVipTier(val, cfg.badgeId, cfg.param);
      }, 600);
    }
    return;
  }

  if (cfg.param === "uid") {
    window.gHotlikeUidVipPct = 0;
    window.gHotlikeVipDiscountPct = Math.max(window.gHotlikeUidVipPct || 0, window.gHotlikePhoneVipPct || 0);
    if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary();
  } else {
    window.gHotlikePhoneVipPct = 0;
    window.gHotlikeVipDiscountPct = Math.max(window.gHotlikeUidVipPct || 0, window.gHotlikePhoneVipPct || 0);
    window.gMxhVipDiscountPct = 0;
    window.gDthPartnerProfile = null;
    if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary();
    if (typeof updateMxhSummary === "function") updateMxhSummary();
    if (typeof renderCartModalBody === "function") renderCartModalBody();
    renderVipZaloInlineHints(null);
    const mxhBadge = document.getElementById("mxhVipBadge");
    if (mxhBadge) {
      mxhBadge.style.display = "none";
      mxhBadge.innerHTML = "";
    }
  }
  if (cfg.badgeId !== "hotLikeVipBadge" || window.gHotlikeVipDiscountPct === 0) {
    const b = document.getElementById(cfg.badgeId);
    if (b) { b.style.display = "none"; b.innerHTML = ""; }
  }
}
window.checkVipForInput = checkVipForInput;

function initVipTierCheckers() {
  if (!gVipPublicMetaSynced && (isPanelActive("panel-mxh") || !gCatalogPollInFlight)) {
    ensurePublicVipMetaLoaded();
  }

  let prefilledPhone = "";
  VIP_CHECKER_CONFIGS.forEach((cfg) => {
    const input = document.getElementById(cfg.inputId);
    if (!input) return;
    if (!input.dataset.vipCheckerBound) {
      input.dataset.vipCheckerBound = "1";
      input.addEventListener("input", () => checkVipForInput(input, false));
      input.addEventListener("change", () => checkVipForInput(input, false));
    }
    if (cfg.param === "phone" && !prefilledPhone) {
      const normPhone = normalizeVnZalo(input.value);
      if (/^0[35789]\d{8}$/.test(normPhone)) {
        prefilledPhone = normPhone;
      }
    }
  });

  if (!prefilledPhone) {
    prefilledPhone = readSavedVipZaloPhone();
  }
  if (prefilledPhone) {
    checkPhoneVipTier(prefilledPhone, "mxhVipBadge", "phone");
  }
}

function getCachedVipCheckResult(param, value) {
  try {
    const keys = param === "phone"
      ? [`dth_vip_check_v1_${value}`, `dth_vip_check_v1_phone_${value}`, `dth_vip_priv_check_v1_${value}`]
      : [`dth_vip_check_v1_${param}_${value}`];
    for (let i = 0; i < keys.length; i += 1) {
      const key = keys[i];
      const raw = sessionStorage.getItem(key);
      if (!raw) continue;
      const parsed = JSON.parse(raw);
      if (parsed && Number.isFinite(parsed.ts) && (Date.now() - parsed.ts) < VIP_CHECK_CACHE_TTL_MS && parsed.data?.spend_verified === false) {
        return parsed.data;
      }
      sessionStorage.removeItem(key);
    }
  } catch (_) {}
  return null;
}

function setCachedVipCheckResult(param, value, data) {
  if (!data || (!data.ok && !data.success) || data.spend_verified !== false || gPrivacyDataPurged || window.__dthPrivacyPurged) return;
  try {
    const payload = JSON.stringify({ ts: Date.now(), data });
    if (param === "phone") {
      sessionStorage.setItem(`dth_vip_check_v1_${value}`, payload);
      sessionStorage.setItem(`dth_vip_check_v1_phone_${value}`, payload);
    } else {
      sessionStorage.setItem(`dth_vip_check_v1_${param}_${value}`, payload);
    }
  } catch (_) {}
}

function renderVipTierBadgeData(data, badgeEl, badgeId, param, cleanVal = "") {
  if (param === "phone") {
    applyResolvedHomeVipCheck(data, cleanVal, badgeEl, badgeId);
    return;
  }

  const norm = normalizeVipCheckPayload(data);
  if (!norm) {
    if (badgeEl && badgeId !== "hotLikeVipBadge") {
      badgeEl.style.display = "none";
      badgeEl.innerHTML = "";
    }
    return;
  }

  if (norm.vipEnabled === false) {
    applyPublicVipMeta({ vip_enabled: false });
    return;
  }

  const pct = norm.discountPct;
  if (param === "uid") {
    window.gHotlikeUidVipPct = pct;
    window.gHotlikeVipDiscountPct = Math.max(window.gHotlikeUidVipPct || 0, window.gHotlikePhoneVipPct || 0);
    if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary();
  } else if (badgeId === "hotLikeVipBadge") {
    window.gHotlikePhoneVipPct = pct;
    window.gHotlikeVipDiscountPct = Math.max(window.gHotlikeUidVipPct || 0, window.gHotlikePhoneVipPct || 0);
    if (typeof window.updateHotLikeSummary === "function") window.updateHotLikeSummary();
  }

  if (badgeId === "hotLikeVipBadge") {
    // Tuyệt đối KHÔNG hiện dòng nhắc hạng VIP dưới ô #hotLikeUid (giảm giá VIP vẫn tự áp vào Tóm tắt đơn hàng)
    if (badgeEl) {
      badgeEl.style.display = "none";
      badgeEl.innerHTML = "";
    }
    return;
  }

  renderMxhVipBadgeElement(badgeEl, norm);
}

async function checkPhoneVipTier(value, badgeId, param = "phone") {
  const badgeEl = badgeId ? document.getElementById(badgeId) : null;
  const cleanVal = param === "phone" ? normalizeVnZalo(value) : String(value || "").trim();
  if (param === "phone" && !/^0[35789]\d{8}$/.test(cleanVal)) return;
  if (param !== "phone" && !badgeEl && typeof window.updateHotLikeSummary !== "function") return;

  const cached = getCachedVipCheckResult(param, cleanVal);
  if (cached) {
    renderVipTierBadgeData(cached, badgeEl, badgeId, param, cleanVal);
    return;
  }

  const flightKey = `${param}:${cleanVal}`;
  try {
    let reqPromise = gVipCheckInFlight.get(flightKey);
    if (!reqPromise) {
      reqPromise = fetch(`/api/vip/check?${param}=${encodeURIComponent(cleanVal)}`)
        .then(async (res) => {
          const body = await res.json().catch(() => null);
          if (res && res.ok && body && (body.ok || body.success)) {
            setCachedVipCheckResult(param, cleanVal, body);
          }
          return { ok: Boolean(res && res.ok && body && (body.ok || body.success)), status: res ? res.status : 0, data: body };
        })
        .finally(() => {
          gVipCheckInFlight.delete(flightKey);
        });
      gVipCheckInFlight.set(flightKey, reqPromise);
    }
    const resObj = await reqPromise;
    const data = resObj && typeof resObj === "object" && "data" in resObj ? resObj.data : resObj;
    renderVipTierBadgeData(data, badgeEl, badgeId, param, cleanVal);
  } catch (e) {
    if (badgeEl) badgeEl.style.display = "none";
  }
}

// ========================================================
// ========================================================
// 11. PRE-FLIGHT LINK DOCTOR & SMM SMART TOOLS
// ========================================================
function getSafeLinkDoctorThumbUrl(rawUrl) {
  const s = String(rawUrl || "").trim();
  if (!s) return "";
  try {
    const parsed = new URL(s);
    if (parsed.protocol === "https:") return parsed.href;
  } catch (_) {}
  return "";
}

function normalizeMxhPlatformKey(rawKey) {
  const k = String(rawKey || "").trim().toLowerCase();
  if (!k) return "";
  if (Object.prototype.hasOwnProperty.call(MXH_PLATFORM_ALIASES, k)) {
    return MXH_PLATFORM_ALIASES[k];
  }
  if (Object.prototype.hasOwnProperty.call(MXH_PLATFORM_LABELS, k)) {
    return k;
  }
  return "";
}

function detectMxhPlatformFromUrl(rawUrl, hintPlat = "") {
  const text = String(rawUrl || "").trim();
  if (text) {
    const checkCandidateHost = (cand) => {
      try {
        const parsed = new URL(cand);
        const host = String(parsed.hostname || "").toLowerCase().replace(/\.+$/, "");
        if (!host) return "";
        for (const platKey of SOCIAL_ALL_PLATFORM_KEYS) {
          const domains = MXH_PLATFORM_DOMAINS[platKey] || [];
          if (domains.some((d) => host === d || host.endsWith(`.${d}`))) {
            return platKey;
          }
        }
      } catch (_) {}
      return "";
    };

    const urlMatch = text.match(/https?:\/\/[^\s"'<>]+/i);
    if (urlMatch) {
      const cleaned = urlMatch[0].replace(/[.,!?;:)\]}"'»…]+$/, "");
      const hit = checkCandidateHost(cleaned);
      if (hit) return hit;
    } else {
      const tokens = text.split(/\s+/);
      for (const rawTok of tokens) {
        const tok = rawTok.replace(/^["'«(\[]+/, "").replace(/[.,!?;:)\]}"'»…]+$/, "");
        if (!tok) continue;
        if (/^[a-z][a-z0-9+.-]*:\/\//i.test(tok)) {
          const hit = checkCandidateHost(tok);
          if (hit) return hit;
        } else if (/^[a-z0-9.-]+\.[a-z]{2,}(?:[/?#:]|$)/i.test(tok)) {
          const hit = checkCandidateHost(`https://${tok}`);
          if (hit) return hit;
        }
      }
    }
  }
  return normalizeMxhPlatformKey(hintPlat);
}

function isCurrentMxhFollowService() {
  const groupAct = String(gMxhAction || "").trim().toLowerCase();
  if (groupAct === "follow" || groupAct === "sub" || groupAct === "member") {
    return true;
  }
  const cat = getMxhSelectedCategory();
  if (cat === "follow" || cat === "sub" || cat === "member" || cat === "subscriber") {
    return true;
  }
  const svcName = String((gMxhSelectedService && (gMxhSelectedService.name || gMxhSelectedService.category)) || "");
  return /\b(follow|sub|subscriber|member|người theo dõi|theo dõi|đăng ký kênh|thành viên)\b/i.test(svcName);
}

function buildProfileUrlForPlatform(username, platformKey) {
  const cleanUser = String(username || "")
    .trim()
    .replace(/^@+/, "")
    .replace(/[.,!?;:)\]}"'»…]+$/, "");
  if (!/^[a-zA-Z0-9._-]{2,64}$/.test(cleanUser)) return "";
  const plat = normalizeMxhPlatformKey(platformKey) || "tiktok";
  switch (plat) {
    case "tiktok":
      return `https://www.tiktok.com/@${cleanUser}`;
    case "youtube":
      return `https://www.youtube.com/@${cleanUser}`;
    case "facebook":
      return `https://www.facebook.com/${cleanUser}`;
    case "instagram":
      return `https://www.instagram.com/${cleanUser}/`;
    case "threads":
      return `https://www.threads.com/@${cleanUser}`;
    case "twitter":
      return `https://x.com/${cleanUser}`;
    case "telegram":
      return `https://t.me/${cleanUser}`;
    case "shopee":
      return `https://shopee.vn/${cleanUser}`;
    case "locket":
      return `https://locket.cam/${cleanUser}`;
    default:
      return "";
  }
}

function normalizeInstagramContentUrl(rawURL) {
  try {
    const url = new URL(rawURL);
    if (!["www.instagram.com", "instagram.com", "www.instagr.am", "instagr.am"].includes(url.hostname.toLowerCase()) || url.username || url.password || url.port) return rawURL;
    if (/^\/share\//i.test(url.pathname) || !/^\/(?:[^/]+\/)?(?:p|reel|reels|tv)\/[A-Za-z0-9_-]{3,64}\/?$/i.test(url.pathname)) return rawURL;
    // Preserve the case-sensitive shortcode, strip ONLY Instagram content tracking.
    const parts = url.pathname.split("/").filter(Boolean);
    const kind = parts[parts.length - 2].toLowerCase();
    const canonicalKind = kind === "reels" ? "reel" : kind;
    return `https://www.instagram.com/${canonicalKind}/${parts[parts.length - 1]}/`;
  } catch (_) { return rawURL; }
}

function extractCleanUrlClient(rawInput, defaultPlatform = null, isFollowService = false) {
  const text = String(rawInput || "").trim();
  if (!text) return "";

  // 1. Explicit http(s):// URL embedded anywhere in noisy mobile copy-paste text
  const urlMatch = text.match(/https?:\/\/[^\s"'<>]+/i);
  if (urlMatch) {
    return normalizeInstagramContentUrl(urlMatch[0].replace(/[.,!?;:)\]}"'»…]+$/, ""));
  }

  // 2. Schemeless known 9-service domain embedded anywhere in text (e.g. "Mua hàng Shopee s.shopee.vn/xyz")
  const tokens = text.split(/\s+/);
  for (const rawTok of tokens) {
    const tok = rawTok.replace(/^["'«(\[]+/, "").replace(/[.,!?;:)\]}"'»…]+$/, "");
    if (!tok || !/^[a-z0-9.-]+\.[a-z]{2,}(?:[/?#].*)?$/i.test(tok)) continue;
    const candidate = `https://${tok}`;
    if (detectMxhPlatformFromUrl(candidate)) {
      return normalizeInstagramContentUrl(candidate);
    }
  }

  // 3. Single bare domain token with path (e.g. "example.com/path") or common web TLD when not a bare username
  if (tokens.length === 1) {
    const cleanTok = text.replace(/[.,!?;:)\]}"'»…]+$/, "");
    const hasSlash = cleanTok.includes("/");
    const hasCommonTld = /\.(?:com|net|org|vn|me|be|co|io|ee|cam|camera|dog|tv)(?:[/?#]|$)/i.test(cleanTok);
    if (/^[a-z0-9.-]+\.[a-z]{2,}(?:[/?#].*)?$/i.test(cleanTok) && (hasSlash || (!isFollowService && hasCommonTld))) {
      return `https://${cleanTok}`;
    }
  }

  // 4. @username (or bare username when selected service is Follow/Sub) -> canonical profile URL
  const effPlat = normalizeMxhPlatformKey(defaultPlatform) || normalizeMxhPlatformKey(gMxhPlatform) || "tiktok";
  if (/^@[a-zA-Z0-9._-]{2,64}$/.test(text)) {
    const profileUrl = buildProfileUrlForPlatform(text, effPlat);
    if (profileUrl) return profileUrl;
  }
  if (isFollowService && /^[a-zA-Z0-9._-]{2,64}$/.test(text)) {
    const profileUrl = buildProfileUrlForPlatform(text, effPlat);
    if (profileUrl) return profileUrl;
  }

  return text;
}

function pickAutoMxhActionForKind(platformKey, linkKind) {
  const plat = normalizeMxhPlatformKey(platformKey) || "";
  const kind = String(linkKind || "").trim().toLowerCase();
  const platServices = plat
    ? gMxhServices.filter(
        (s) => (normalizeMxhPlatformKey(s.platform) || String(s.platform || "").toLowerCase()) === plat
      )
    : [];
  const hasAct = (act) => {
    if (platServices.length === 0) return true;
    if (act === "follow") {
      return platServices.some((s) => {
        const a = String(s.action || "").toLowerCase();
        return a === "follow" || a === "sub";
      });
    }
    return platServices.some((s) => String(s.action || "").toLowerCase() === act);
  };

  if (kind === "profile") {
    return hasAct("follow") ? "follow" : "all";
  }
  if (kind === "live") {
    if (hasAct("view")) return "view";
    if (hasAct("like")) return "like";
    return "all";
  }
  if (kind === "video" || kind === "post" || kind === "story" || kind === "product") {
    if (hasAct("like")) return "like";
    if (hasAct("view")) return "view";
    return "all";
  }
  return "all";
}

function extractLocketUsernameClient(rawVal) {
  const s = String(rawVal || "").trim();
  if (!s) return "";
  const m = s.match(/locket\.(?:cam|camera)\/([a-zA-Z0-9._-]+)/i);
  if (m && m[1]) return m[1];
  return s.replace(/^@+/, "").split(/[/?#\s]/)[0] || "";
}

function jumpToLocketTabWithUser(rawUserOrUrl) {
  const cleanUser = extractLocketUsernameClient(rawUserOrUrl);
  if (typeof switchTab === "function") {
    switchTab("locket");
  }
  const locketInput = document.getElementById("locketUserInput");
  if (locketInput && cleanUser) {
    gLocketUser = null;
    locketInput.value = cleanUser;
    try {
      locketInput.dispatchEvent(new Event("input", { bubbles: true }));
    } catch (_) {}
    if (typeof SmartTargetMemory !== "undefined" && SmartTargetMemory && typeof SmartTargetMemory.remember === "function") {
      SmartTargetMemory.remember("locket_users", { value: cleanUser });
    }
  }
  setTimeout(() => {
    const locketPanel = document.getElementById("panel-locket");
    if (locketPanel && typeof locketPanel.scrollIntoView === "function") {
      locketPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    locketInput?.focus();
  }, 120);
  showToast(
    cleanUser
      ? `Đã chuyển sang mục Locket Gold và điền sẵn @${cleanUser}!`
      : "Đã chuyển sang mục Locket Gold!",
    "success"
  );
}

function getMxhLinkKindLabel(linkKind) {
  const k = String(linkKind || "").trim().toLowerCase();
  return Object.prototype.hasOwnProperty.call(MXH_LINK_KIND_LABELS, k)
    ? MXH_LINK_KIND_LABELS[k]
    : "";
}

function getMxhSelectedCategory() {
  const cat = String(
    (gMxhSelectedService && (gMxhSelectedService.action || gMxhSelectedService.category)) ||
      gMxhAction ||
      "all"
  ).trim().toLowerCase();
  return cat || "all";
}

// Strict link-target context: explicit package config > selected UI group > (server-side) name keywords
function getMxhRequiredTargetContext() {
  const svc = gMxhSelectedService && typeof gMxhSelectedService === "object" ? gMxhSelectedService : null;
  const explicitType = svc
    ? String(
        svc.target_type || svc.targetType || svc.link_type || svc.linkType || svc.category_type || svc.categoryType || ""
      ).trim().toLowerCase()
    : "";
  const pillGroup = String(gMxhAction || "").trim().toLowerCase();
  const svcAction = svc ? String(svc.action || "").trim().toLowerCase() : "";
  const group = pillGroup && pillGroup !== "all" ? pillGroup : svcAction;
  return { targetType: explicitType, group: group || "" };
}

function combineLinkDoctorMessages(data) {
  const primaryMsg = String((data && data.message) || "").replace(/\s+/g, " ").trim();
  const rawWarnings = Array.isArray(data && data.warnings) ? data.warnings : [];
  const parts = [];
  const pushUnique = (txt) => {
    const clean = String(txt || "").replace(/\s+/g, " ").trim();
    if (!clean) return;
    const low = clean.toLowerCase();
    if (parts.some((p) => p.toLowerCase() === low || p.toLowerCase().includes(low))) return;
    parts.push(clean);
  };
  if (primaryMsg) pushUnique(primaryMsg);
  rawWarnings.forEach(pushUnique);
  return {
    primary: parts[0] || "",
    extra: parts.slice(1).join(" "),
    all: parts.join(" "),
  };
}

function buildLinkDoctorPlatformTagHtml(data, checkedUrl = "") {
  const platKey =
    normalizeMxhPlatformKey((data && (data.detected_platform || data.platform)) || "") ||
    detectMxhPlatformFromUrl(checkedUrl, "");
  const platLabel = platKey ? (MXH_PLATFORM_LABELS[platKey] || platKey.toUpperCase()) : "";
  const platIcon = (platKey && MXH_PLATFORM_ICONS[platKey]) || "fa-solid fa-link";
  const kindKey = String((data && (data.link_kind || data.type)) || "").trim().toLowerCase();
  const kindLabel = getMxhLinkKindLabel(kindKey);
  if (!platLabel && !kindLabel) return "";
  const tagText = platLabel && kindLabel ? `${platLabel} • ${kindLabel}` : (platLabel || kindLabel);
  return `<span class="link-doctor-plat-tag" data-platform="${escapeHtmlSafe(platKey)}" data-link-kind="${escapeHtmlSafe(kindKey)}" style="display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:999px;font-size:0.74rem;font-weight:800;line-height:1.35;border:1px solid currentColor;opacity:0.92;"><i class="${escapeHtmlSafe(platIcon)}" aria-hidden="true"></i><span>${escapeHtmlSafe(tagText)}</span></span>`;
}

function normalizeLinkDoctorAuthor(rawAuthor) {
  const clean = String(rawAuthor || "").replace(/\s+/g, " ").trim();
  if (!clean) return "";
  return clean.replace(/^@{2,}/, "@");
}

function extractLinkDoctorCanonicalHandle(data) {
  if (!data || typeof data !== "object") return "";
  const preview = data.preview && typeof data.preview === "object" ? data.preview : {};
  const normAuthor = normalizeLinkDoctorAuthor(preview.author);
  if (/^@[a-zA-Z0-9._-]{2,64}$/.test(normAuthor)) {
    return normAuthor;
  }
  const canon = String(data.canonical_url || data.resolved_url || "").trim();
  if (canon) {
    const m = canon.match(/\/@([a-zA-Z0-9._-]{2,64})(?:[/?#]|$)/);
    if (m && m[1]) return `@${m[1]}`;
  }
  return "";
}

function formatLinkDoctorPreviewParts(preview) {
  if (!preview || typeof preview !== "object") {
    return { headPart: "", descSnippet: "" };
  }
  const rawAuthor = normalizeLinkDoctorAuthor(preview.author);
  const rawTitle = String(preview.title || "").replace(/\s+/g, " ").trim();
  const rawDesc = String(preview.description || "").replace(/\s+/g, " ").trim();

  const normCmp = (s) => String(s || "").replace(/^@+/, "").trim().toLowerCase();
  const authorCmp = normCmp(rawAuthor);
  const titleCmp = normCmp(rawTitle);
  const descCmp = normCmp(rawDesc);

  const titleSameAsAuthor = Boolean(rawAuthor && rawTitle && titleCmp === authorCmp);
  const descSameAsTitle = Boolean(rawTitle && rawDesc && descCmp === titleCmp);
  const descSameAsAuthor = Boolean(rawAuthor && rawDesc && descCmp === authorCmp);

  let headPart = "";
  let descSnippet = "";

  if (rawAuthor && rawTitle && !titleSameAsAuthor && descSameAsTitle) {
    // TikTok / media APIs where title & description hold the same caption: show "@author" + quoted caption once
    headPart = rawAuthor;
    descSnippet = rawTitle;
  } else {
    if (rawAuthor && rawTitle && !titleSameAsAuthor) {
      headPart = `${rawAuthor} — ${rawTitle}`;
    } else {
      headPart = rawTitle || rawAuthor;
    }
    if (rawDesc && !descSameAsTitle && !descSameAsAuthor && descCmp !== normCmp(headPart)) {
      descSnippet = rawDesc;
    }
  }

  if (headPart.length > 72) {
    headPart = `${headPart.slice(0, 69).trim()}…`;
  }
  if (descSnippet.length > 110) {
    descSnippet = `${descSnippet.slice(0, 107).trim()}…`;
  }
  return { headPart, descSnippet };
}

function buildLinkDoctorPreviewMetaLine(preview) {
  const { headPart, descSnippet } = formatLinkDoctorPreviewParts(preview);
  if (headPart && descSnippet) return `${headPart} — "${descSnippet}"`;
  return headPart || (descSnippet ? `"${descSnippet}"` : "");
}

function applyHotlikeDeepLinkParams(params, options = {}) {
  try {
    if (!params || typeof params.get !== "function") return false;
    const rawUid = String(params.get("uid") || "").trim();
    if (!rawUid || !/^[0-9]{6,22}$/.test(rawUid)) return false;
    const uidInp = document.getElementById("hotLikeUid");
    if (!uidInp) return false;
    const changed = uidInp.value !== rawUid;
    if (changed) {
      uidInp.value = rawUid;
    }
    if (changed || options.forceDispatch) {
      try {
        uidInp.dispatchEvent(new Event("input", { bubbles: true }));
      } catch (_) {}
    }
    return true;
  } catch (e) {
    console.warn("applyHotlikeDeepLinkParams error:", e);
    return false;
  }
}

function applyMxhDeepLinkParams(params, options = {}) {
  try {
    if (!params || typeof params.get !== "function") return false;
    const rawPlat = String(params.get("platform") || params.get("plat") || "").trim();
    const rawAct = String(params.get("action") || params.get("act") || "").trim().toLowerCase();
    const rawLink = String(params.get("link") || params.get("url") || "").trim();
    if (!rawPlat && !rawAct && !rawLink) return false;

    const normPlat = rawPlat ? (normalizeMxhPlatformKey(rawPlat) || rawPlat.toLowerCase()) : "";
    const validPlat = normPlat && MXH_PLATFORM_KEYS.includes(normPlat) ? normPlat : "";
    const mappedAct = MXH_ACTION_ALIASES[rawAct] || rawAct;
    const validAct = mappedAct && MXH_VALID_ACTIONS.includes(mappedAct) ? mappedAct : "";

    let changed = false;
    if (validPlat) {
      gMxhPlatform = validPlat;
      gMxhOrigin = "all";
      gMxhPickerCollapsed = false;
      document.querySelectorAll("#mxhPlatformFilter .platform-pill").forEach((b) => {
        const bPlat = normalizeMxhPlatformKey(b.dataset.platform) || String(b.dataset.platform || "").toLowerCase();
        b.classList.toggle("active", bPlat === validPlat);
      });
      document.querySelectorAll("#mxhOriginFilter .origin-pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.origin === "all");
      });
      changed = true;
    }

    if (validAct) {
      gMxhAction = validAct;
      gMxhPickerCollapsed = false;
      document.querySelectorAll("#mxhActionFilter .action-pill").forEach((b) => {
        b.classList.toggle("active", String(b.dataset.action || "").toLowerCase() === validAct);
      });
      changed = true;
    } else if (validPlat) {
      gMxhAction = "all";
      document.querySelectorAll("#mxhActionFilter .action-pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.action === "all");
      });
    }

    if (rawLink && /^https?:\/\/[^\s<>"'`]{4,512}$/i.test(rawLink)) {
      const linkInp = document.getElementById("mxhLinkInput");
      if (linkInp) {
        linkInp.value = rawLink;
        try {
          linkInp.dispatchEvent(new Event("input", { bubbles: true }));
        } catch (_) {}
        if (typeof scheduleMxhLinkCheck === "function") {
          scheduleMxhLinkCheck(rawLink, { forceRefresh: false });
        }
        changed = true;
      }
    }

    if (changed && options.renderIfLoaded && Array.isArray(gMxhServices) && gMxhServices.length > 0) {
      updateMxhFilterBadges();
      populateMxhCatalogSelect("");
    }
    return changed;
  } catch (e) {
    console.warn("applyMxhDeepLinkParams error:", e);
    return false;
  }
}

function switchMxhPlatformProgrammatically(platformKey, initialAction = "all") {
  const target = normalizeMxhPlatformKey(platformKey) || String(platformKey || "").trim().toLowerCase();
  if (!target || !MXH_PLATFORM_KEYS.includes(target)) return false;
  const platBtn = document.querySelector(`#mxhPlatformFilter .platform-pill[data-platform="${target}"]`);
  if (!platBtn) return false;
  document.querySelectorAll("#mxhPlatformFilter .platform-pill").forEach((b) => {
    b.classList.toggle("active", b === platBtn);
  });
  gMxhPlatform = target;
  const desiredAct = String(initialAction || "all").trim().toLowerCase();
  const actBtn =
    desiredAct && desiredAct !== "all"
      ? document.querySelector(`#mxhActionFilter .action-pill[data-action="${desiredAct}"]`)
      : null;
  gMxhAction = actBtn ? desiredAct : "all";
  gMxhOrigin = "all";
  gMxhPickerCollapsed = false;
  clearMxhPickerSearch();
  document.querySelectorAll("#mxhActionFilter .action-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.action === gMxhAction);
  });
  document.querySelectorAll("#mxhOriginFilter .origin-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.origin === "all");
  });
  updateMxhSecondaryFilterBadge();
  updateMxhFilterBadges();
  populateMxhCatalogSelect("");
  return true;
}

function switchMxhActionProgrammatically(actionKey) {
  const target = String(actionKey || "").trim().toLowerCase();
  if (!target) return false;
  const actBtn = document.querySelector(`#mxhActionFilter .action-pill[data-action="${target}"]`);
  if (!actBtn) return false;
  document.querySelectorAll("#mxhActionFilter .action-pill").forEach((b) => {
    b.classList.toggle("active", b === actBtn);
  });
  gMxhAction = target;
  gMxhPickerCollapsed = false;
  // Reset link-type sub filter so the new group always shows its packages (first package auto-selected)
  if (typeof gMxhLinkType !== "undefined" && gMxhLinkType !== "all") {
    gMxhLinkType = "all";
    if (typeof syncMxhLinkTypePillsUi === "function") syncMxhLinkTypePillsUi();
  }
  populateMxhCatalogSelect("");
  return true;
}

function renderMxhLinkDoctorLoading() {
  const box = document.getElementById("mxhLinkDoctorBox");
  if (!box) return;
  box.hidden = false;
  box.innerHTML = `
    <div class="link-doctor-banner is-loading" role="status">
      <div class="link-doctor-body">
        <div class="link-doctor-title">
          <i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i>
          <span>Đang kiểm tra link &amp; trạng thái công khai...</span>
        </div>
      </div>
    </div>
  `;
}

function checkMxhLinkSafetyGate(currentLink, isGift = false) {
  const rawLink = String(currentLink || "").trim();
  const link = extractCleanUrlClient(rawLink, gMxhPlatform, isCurrentMxhFollowService()) || rawLink;
  if (isGift && !link) return true;
  if (!gLinkDoctorLastState || typeof gLinkDoctorLastState !== "object") return true;
  const lastNorm = extractCleanUrlClient(gLinkDoctorLastUrl, gMxhPlatform, isCurrentMxhFollowService()) || gLinkDoctorLastUrl;
  if (lastNorm && link && lastNorm !== link && gLinkDoctorLastUrl !== rawLink) return true;

  const status = String(gLinkDoctorLastState.status || gLinkDoctorLastState.public_status || "").toUpperCase();
  const publicStatus = String(gLinkDoctorLastState.public_status || "").toUpperCase();
  const detectedPlat =
    normalizeMxhPlatformKey(gLinkDoctorLastState.detected_platform || gLinkDoctorLastState.platform || "") ||
    detectMxhPlatformFromUrl(link, "");
  const isInstagramConfirmedPrivate =
    (detectedPlat === "instagram" || (
      detectedPlat === "threads" &&
      String(gLinkDoctorLastState.link_kind || gLinkDoctorLastState.type || "profile").toLowerCase() === "profile"
    )) &&
    (status === "PRIVATE_OR_LOCKED" || publicStatus === "PRIVATE_OR_LOCKED") &&
    (gLinkDoctorLastState.isPrivate === true ||
      gLinkDoctorLastState.is_private === true ||
      String(gLinkDoctorLastState.ig_status || "").toLowerCase() === "private");

  // Strict block for confirmed Private Instagram / Threads accounts until re-scanned as Public
  if (isInstagramConfirmedPrivate) {
    const box = document.getElementById("mxhLinkDoctorBox");
    if (box && typeof box.scrollIntoView === "function") {
      try { box.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (_) {}
    }
    const platName = detectedPlat === "threads" ? "Threads" : "Instagram";
    showToast(
      `Tài khoản ${platName} đang ở chế độ Riêng tư (Private). Vui lòng mở Công khai rồi bấm 'Đã mở Công khai — Kiểm tra lại ngay' trước khi đặt đơn!`,
      "error"
    );
    return false;
  }

  const isExplicitlyLocked =
    status === "PRIVATE_OR_LOCKED" ||
    status === "INVALID" ||
    publicStatus === "PRIVATE_OR_LOCKED" ||
    (detectedPlat !== "instagram" && gLinkDoctorLastState.is_public === false);
  if (!isExplicitlyLocked) {
    return true;
  }

  const cb = document.getElementById("mxhLinkOverrideConfirm");
  const overridden = Boolean((cb && cb.checked) || gLinkDoctorAcknowledged);
  if (overridden) return true;

  // Smooth non-blocking 1-tap progression: if user already saw warning for this exact URL and clicks again knowingly, proceed cleanly
  if (link && (gLinkDoctorSoftWarnedUrl === link || gLinkDoctorSoftWarnedUrl === rawLink)) {
    gLinkDoctorAcknowledged = true;
    if (cb) cb.checked = true;
    return true;
  }

  gLinkDoctorSoftWarnedUrl = link;
  const box = document.getElementById("mxhLinkDoctorBox");
  if (box && typeof box.scrollIntoView === "function") {
    try { box.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (_) {}
  }
  if (cb && typeof cb.focus === "function") {
    try { cb.focus(); } catch (_) {}
  } else {
    document.getElementById("mxhLinkInput")?.focus();
  }
  const linkKind = String(gLinkDoctorLastState.link_kind || gLinkDoctorLastState.type || "").trim().toLowerCase();
  const toastMsg = linkKind === "private_invite"
    ? "Đây là link mời Nhóm/Kênh Riêng Tư — chỉ dùng cho gói hỗ trợ kênh kín! Bấm thêm 1 lần nữa hoặc tick xác nhận để tiếp tục."
    : "Bài viết / tài khoản này chưa xác thực Công khai! Hãy kiểm tra chế độ Công khai — bấm thêm 1 lần nữa hoặc tick xác nhận để tiếp tục.";
  showToast(toastMsg, "warning");
  return false;
}

function formatLinkDoctorVnInt(val) {
  if (typeof val !== "number" || !Number.isFinite(val) || val < 0) return "";
  return Math.round(val).toLocaleString("vi-VN");
}

function syncMxhDetectedFollowerCount(data) {
  let count = null;
  let likeCount = null;
  let kind = "";
  if (data && typeof data === "object") {
    const raw =
      typeof data.followerCount === "number"
        ? data.followerCount
        : (typeof data.followers === "number"
          ? data.followers
          : (typeof data.ig_followers === "number" ? data.ig_followers : null));
    if (typeof raw === "number" && Number.isFinite(raw) && raw >= 0) {
      count = Math.round(raw);
    }
    const rawLike = typeof data.likeCount === "number" ? data.likeCount : (typeof data.like_count === "number" ? data.like_count : null);
    if (typeof rawLike === "number" && Number.isFinite(rawLike) && rawLike >= 0) {
      likeCount = Math.round(rawLike);
    }
    kind = String(data.link_kind || data.type || "").trim().toLowerCase();
  }
  window.gMxhDetectedFollowerCount = count;
  window.gMxhDetectedLikeCount = likeCount;
  window.gMxhDetectedLinkKind = kind;
  try {
    document.dispatchEvent(
      new CustomEvent("dth:mxh-link-profile-updated", { detail: { followerCount: count, likeCount, linkKind: kind } })
    );
  } catch (_) {}
}

function buildInstagramAvatarProxyUrl(rawUrl) {
  const safe = getSafeLinkDoctorThumbUrl(rawUrl);
  if (!safe) return "";
  try {
    const host = new URL(safe).hostname.toLowerCase();
    if (host.endsWith(".cdninstagram.com") || host.endsWith(".fbcdn.net") || host.endsWith(".instagram.com")) {
      return `/api/image-proxy?url=${encodeURIComponent(safe)}`;
    }
  } catch (_) {}
  return safe;
}

function buildInstagramProfileSummaryHtml(data, preview) {
  if (!data || typeof data !== "object") return "";
  const rawUser = String(data.username || data.ig_username || "").trim().replace(/^@+/, "");
  const fullName = String(data.fullName || data.full_name || data.ig_full_name || "").trim();
  const isVerified = Boolean(data.is_verified || data.ig_is_verified);
  const followers =
    typeof data.followerCount === "number"
      ? data.followerCount
      : (typeof data.followers === "number"
        ? data.followers
        : (typeof data.ig_followers === "number" ? data.ig_followers : null));
  const following =
    typeof data.followingCount === "number"
      ? data.followingCount
      : (typeof data.following === "number"
        ? data.following
        : (typeof data.ig_following === "number" ? data.ig_following : null));
  const proxiedAvatarUrl = buildInstagramAvatarProxyUrl(
    data.avatarUrl || data.profile_pic_url || (preview && typeof preview === "object" ? preview.thumbnail : "")
  );

  const statParts = [];
  const flwTxt = formatLinkDoctorVnInt(followers);
  const flgTxt = formatLinkDoctorVnInt(following);
  if (flwTxt) statParts.push(`${flwTxt} người theo dõi`);
  if (flgTxt) statParts.push(`${flgTxt} đang theo dõi`);

  if (!rawUser && !fullName && statParts.length === 0 && !proxiedAvatarUrl) {
    return "";
  }

  const verifiedBadgeHtml = isVerified
    ? ` <i class="fa-solid fa-circle-check" style="color:#0095f6;" title="Tài khoản đã xác minh" aria-label="Tài khoản đã xác minh"></i>`
    : "";
  const handleText = rawUser ? `@${escapeHtmlSafe(rawUser)}` : "";
  const nameLineHtml =
    fullName && rawUser && fullName.toLowerCase() !== rawUser.toLowerCase()
      ? `<div style="font-weight:700;font-size:0.88rem;line-height:1.35;word-break:break-word;">${escapeHtmlSafe(fullName)}${verifiedBadgeHtml} <span style="font-weight:500;opacity:0.82;">(${handleText})</span></div>`
      : `<div style="font-weight:700;font-size:0.88rem;line-height:1.35;word-break:break-word;">${escapeHtmlSafe(fullName || (rawUser ? `@${rawUser}` : "Instagram"))}${verifiedBadgeHtml}</div>`;

  const statsHtml =
    statParts.length > 0
      ? `<div style="font-size:0.82rem;font-weight:600;line-height:1.4;opacity:0.94;margin-top:2px;">${escapeHtmlSafe(statParts.join(" • "))}</div>`
      : "";

  const initialChar = escapeHtmlSafe(((fullName || rawUser || "I").trim().charAt(0) || "I").toUpperCase());
  const avatarSlotHtml = proxiedAvatarUrl
    ? `<span class="ig-ld-avatar-wrap" style="position:relative;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:999px;background:var(--bg-tint-gold, #f3ece0);color:var(--text-primary, #1f1a17);font-weight:800;font-size:1rem;flex-shrink:0;overflow:hidden;border:1px solid rgba(120,120,120,0.22);"><img class="ig-ld-avatar" src="${escapeHtmlSafe(proxiedAvatarUrl)}" alt="" loading="lazy" referrerpolicy="no-referrer" style="width:100%;height:100%;object-fit:cover;display:block;"><span class="ig-ld-avatar-fallback" hidden>${initialChar}</span></span>`
    : `<span class="ig-ld-avatar-wrap" aria-hidden="true" style="display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:999px;background:var(--bg-tint-gold, #f3ece0);color:var(--text-primary, #1f1a17);font-weight:800;font-size:1rem;flex-shrink:0;border:1px solid rgba(120,120,120,0.22);">${initialChar}</span>`;

  return `
    <div class="ig-ld-profile-card" style="display:flex;gap:10px;align-items:center;margin-top:8px;padding-top:8px;border-top:1px solid rgba(120,120,120,0.16);">
      ${avatarSlotHtml}
      <div style="flex:1 1 auto;min-width:0;">
        ${nameLineHtml}
        ${statsHtml}
      </div>
    </div>
  `;
}

function buildLinkDoctorPublicPreviewText(preview) {
  const { headPart, descSnippet } = formatLinkDoctorPreviewParts(preview);
  if (headPart && descSnippet) {
    return `Đã xác thực Công khai: ${headPart} — "${descSnippet}"`;
  }
  if (headPart) {
    return `Đã xác thực Công khai: ${headPart}`;
  }
  if (descSnippet) {
    return `Đã xác thực Công khai: "${descSnippet}"`;
  }
  return "";
}

function renderMxhLinkDoctorResult(data, checkedUrl = "") {
  const box = document.getElementById("mxhLinkDoctorBox");
  const legacyWarn = document.getElementById("mxhPublicWarning");
  if (legacyWarn) legacyWarn.style.display = "none";
  if (!box) return;
  if (!data || typeof data !== "object") {
    gLinkDoctorLastState = null;
    gLinkDoctorLastUrl = "";
    gLinkDoctorSoftWarnedUrl = "";
    syncMxhDetectedFollowerCount(null);
    box.hidden = true;
    box.innerHTML = "";
    return;
  }

  gLinkDoctorLastState = data;
  gLinkDoctorLastUrl = String(checkedUrl || document.getElementById("mxhLinkInput")?.value || "").trim();
  syncMxhDetectedFollowerCount(data);
  const detectedPlatForStatus = normalizeMxhPlatformKey(data.detected_platform || data.platform || "") ||
    detectMxhPlatformFromUrl(gLinkDoctorLastUrl, "");
  const rawStatus = String(data.status || data.public_status || "UNVERIFIED").toUpperCase();
  const publicStatus = String(data.public_status || "").toUpperCase();
  const status =
    rawStatus === "PUBLIC" ||
    rawStatus === "MISMATCH" ||
    rawStatus === "UNVERIFIED" ||
    rawStatus === "PRIVATE_OR_LOCKED" ||
    rawStatus === "INVALID"
      ? rawStatus
      : (publicStatus || (detectedPlatForStatus !== "instagram" && data.is_public === false ? "PRIVATE_OR_LOCKED" : "UNVERIFIED"));
  const preview = data.preview && typeof data.preview === "object" ? data.preview : {};
  const msgInfo = combineLinkDoctorMessages(data);
  const safeThumb = getSafeLinkDoctorThumbUrl(preview.thumbnail);
  const previewLine = buildLinkDoctorPreviewMetaLine(preview);
  const platTagHtml = buildLinkDoctorPlatformTagHtml(data, gLinkDoctorLastUrl);
  const linkKind = String(data.link_kind || data.type || "").trim().toLowerCase();
  const kindLabel = getMxhLinkKindLabel(linkKind);
  const detectedPlat =
    normalizeMxhPlatformKey(data.detected_platform || data.platform || "") ||
    detectMxhPlatformFromUrl(gLinkDoctorLastUrl, "");

  const thumbHtml = safeThumb
    ? `<img class="link-doctor-thumb" src="${escapeHtmlSafe(safeThumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : "";

  if (detectedPlat === "locket" && status !== "INVALID") {
    const locketHandle = extractLocketUsernameClient(
      data.object_id || data.extracted_id || data.id || gLinkDoctorLastUrl
    );
    const locketMsg =
      msgInfo.all ||
      "Liên kết này thuộc dịch vụ Nâng Cấp Locket Gold. Bấm nút bên dưới để chuyển ngay sang mục Locket Gold và điền sẵn tài khoản!";
    box.hidden = false;
    box.innerHTML = `
      <div class="link-doctor-banner is-mismatch" role="status">
        ${thumbHtml}
        <div class="link-doctor-body">
          <div class="link-doctor-title">
            <i class="fa-solid fa-crown" aria-hidden="true"></i>
            ${platTagHtml}
            <strong>Phát hiện liên kết Locket Gold</strong>
          </div>
          <div class="link-doctor-sub">${escapeHtmlSafe(locketMsg)}</div>
          <button type="button" class="link-doctor-action-btn" data-ld-action="jump-locket" data-locket-user="${escapeHtmlSafe(locketHandle)}">
            <i class="fa-solid fa-crown" aria-hidden="true"></i>
            <span>Chuyển ngay sang mục Locket Gold${locketHandle ? ` (@${escapeHtmlSafe(locketHandle)})` : ""}</span>
          </button>
        </div>
      </div>
    `;
    const lThumb = box.querySelector(".link-doctor-thumb");
    if (lThumb) lThumb.addEventListener("error", () => lThumb.remove());
    return;
  }

  if (status === "PUBLIC") {
    const richPreviewLine = buildLinkDoctorPublicPreviewText(preview);
    const isInstagram = detectedPlat === "instagram";
    const isThreads = detectedPlat === "threads";
    const isThreadsProfile = isThreads && linkKind === "profile";
    const isThreadsPost = isThreads && linkKind !== "profile";
    const igProfileHtml = isInstagram || isThreadsProfile ? buildInstagramProfileSummaryHtml(data, preview) : "";
    const threadsLikeTxt = isThreadsPost ? formatLinkDoctorVnInt(typeof data.likeCount === "number" ? data.likeCount : null) : "";
    const titleText = isInstagram || isThreadsProfile
      ? (String(data.badge || "").trim() || "Công khai (Public)")
      : (isThreadsPost
        ? "Bài viết Threads hợp lệ (Công khai)"
        : (richPreviewLine || "Đã xác thực Công khai — Bài viết / tài khoản hợp lệ, sẵn sàng lên đơn!"));
    const subText = isInstagram
      ? (String(data.message || "").trim() || "Tài khoản Instagram đang ở chế độ Công khai (Public) — sẵn sàng đặt đơn.")
      : (isThreadsProfile
        ? "Trang cá nhân Threads đang Công khai — sẵn sàng đặt đơn."
        : (isThreadsPost
          ? (threadsLikeTxt
            ? `Bài viết đang có ${threadsLikeTxt} lượt thích — sẵn sàng đặt đơn.`
            : "Bài viết đang Công khai — Threads đang ẩn số lượt thích công khai.")
          : (richPreviewLine
            ? (msgInfo.all || "Bài viết / tài khoản đã mở Công khai hợp lệ, sẵn sàng lên đơn!")
            : (msgInfo.all || "Đã xác thực công khai từ máy chủ nền tảng và khớp với gói đã chọn."))));

    const authorText = String(preview.author || preview.username || "").trim();
    const captionSnippet = String(preview.caption || preview.title || preview.description || "").trim();
    const sanitizedAuthor = escapeHtmlSafe(authorText);
    const sanitizedCaption = escapeHtmlSafe(captionSnippet.substring(0, 120));

    const previewCardHtml = igProfileHtml || (safeThumb || sanitizedAuthor || sanitizedCaption ? `
      <div style="display: flex; gap: 8px; align-items: flex-start; margin-top: 8px; padding-top: 8px; border-top: 1px solid rgba(4, 120, 87, 0.12);">
        ${safeThumb ? `<img class="link-doctor-thumb-inline" src="${escapeHtmlSafe(safeThumb)}" alt="" loading="lazy" referrerpolicy="no-referrer" style="width: 60px; height: 60px; object-fit: cover; border-radius: 4px; flex-shrink: 0;">` : ""}
        <div style="flex: 1 1 auto; min-width: 0;">
          ${sanitizedAuthor ? `<div style="font-weight: 600; font-size: 0.875rem; color: inherit; word-break: break-word;">${sanitizedAuthor}</div>` : ""}
          ${sanitizedCaption ? `<div style="font-size: 0.8rem; line-height: 1.4; color: inherit; opacity: 0.86; word-break: break-word; margin-top: ${sanitizedAuthor ? '4px' : '0'};">${sanitizedCaption}${captionSnippet.length > 120 ? '…' : ''}</div>` : ""}
        </div>
      </div>
    ` : "");

    box.hidden = false;
    box.innerHTML = `
      <div class="link-doctor-banner is-valid" role="status">
        ${igProfileHtml ? "" : thumbHtml}
        <div class="link-doctor-body">
          <div class="link-doctor-title">
            <i class="fa-solid fa-circle-check" aria-hidden="true"></i>
            ${platTagHtml}
            <strong>${escapeHtmlSafe(titleText)}</strong>
          </div>
          <div class="link-doctor-sub">${escapeHtmlSafe(subText)}</div>
          ${previewCardHtml}
        </div>
      </div>
    `;
  } else if (status === "MISMATCH") {
    const suggestedPlat =
      normalizeMxhPlatformKey(data.suggested_platform || data.detected_platform || data.platform || "") ||
      detectMxhPlatformFromUrl(gLinkDoctorLastUrl, "");
    const curPlat = normalizeMxhPlatformKey(gMxhPlatform || "");
    const hasSuggestedPlatBtn = Boolean(
      suggestedPlat &&
      MXH_PLATFORM_KEYS.includes(suggestedPlat) &&
      suggestedPlat !== curPlat &&
      document.querySelector(`#mxhPlatformFilter .platform-pill[data-platform="${suggestedPlat}"]`)
    );
    const platLabel = MXH_PLATFORM_LABELS[suggestedPlat] || suggestedPlat.toUpperCase();

    let actionBtnHtml = "";
    if (hasSuggestedPlatBtn) {
      actionBtnHtml = `
        <button type="button" class="link-doctor-action-btn" data-ld-action="switch-platform" data-platform="${escapeHtmlSafe(suggestedPlat)}">
          <i class="fa-solid fa-right-left" aria-hidden="true"></i>
          <span>Bạn vừa dán link ${escapeHtmlSafe(platLabel)} — Bấm vào đây để chuyển sang mục ${escapeHtmlSafe(platLabel)} ngay</span>
        </button>
      `;
    } else if (linkKind === "profile") {
      actionBtnHtml = `
        <button type="button" class="link-doctor-action-btn" data-ld-action="switch-action" data-action="follow">
          <i class="fa-solid fa-user-plus" aria-hidden="true"></i>
          <span>Chuyển nhanh sang nhóm gói Follow / Sub cho trang cá nhân</span>
        </button>
      `;
    } else if (linkKind === "live") {
      actionBtnHtml = `
        <button type="button" class="link-doctor-action-btn" data-ld-action="switch-action" data-action="view">
          <i class="fa-solid fa-eye" aria-hidden="true"></i>
          <span>Chuyển nhanh sang nhóm gói View / Mắt xem Livestream</span>
        </button>
      `;
    } else if (linkKind === "post" || linkKind === "video" || linkKind === "story" || linkKind === "product") {
      const targetNoun = kindLabel ? kindLabel.toLowerCase() : "bài viết";
      const isThreadsPostMismatch = normalizeMxhPlatformKey(data.detected_platform || data.platform || "") === "threads";
      const ownerMatch = String(data.canonical_url || gLinkDoctorLastUrl || "").match(
        /threads\.(?:com|net)\/@([A-Za-z0-9._]{1,30})\/post\//i
      );
      const ownerHandle = ownerMatch ? ownerMatch[1] : "";
      actionBtnHtml = `
        <button type="button" class="link-doctor-action-btn" data-ld-action="switch-action" data-action="like">
          <i class="fa-solid fa-heart" aria-hidden="true"></i>
          <span>${isThreadsPostMismatch ? "Chuyển sang nhóm gói Tim / Like bài viết" : `Chuyển nhanh sang nhóm gói Tim / Like / View cho ${escapeHtmlSafe(targetNoun)}`}</span>
        </button>
        ${isThreadsPostMismatch && ownerHandle ? `
        <button type="button" class="link-doctor-action-btn" data-ld-action="extract-profile" data-profile-url="${escapeHtmlSafe(`https://www.threads.com/@${ownerHandle}`)}">
          <i class="fa-solid fa-user" aria-hidden="true"></i>
          <span>Tự lấy trang cá nhân @${escapeHtmlSafe(ownerHandle)} từ bài viết này</span>
        </button>` : ""}
      `;
    }

    const warnText =
      msgInfo.all ||
      "Liên kết này có vẻ không khớp với nền tảng hoặc loại dịch vụ bạn đang chọn.";

    box.hidden = false;
    box.innerHTML = `
      <div class="link-doctor-banner is-mismatch" role="alert">
        ${thumbHtml}
        <div class="link-doctor-body">
          <div class="link-doctor-title">
            <i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i>
            ${platTagHtml}
            <strong>Phát hiện lệch nền tảng hoặc loại liên kết</strong>
          </div>
          <div class="link-doctor-sub">${escapeHtmlSafe(warnText)}</div>
          ${previewLine ? `<div class="link-doctor-preview-meta">${escapeHtmlSafe(previewLine)}</div>` : ""}
          ${actionBtnHtml}
        </div>
      </div>
    `;
  } else if (status === "UNVERIFIED") {
    const isInstagram = detectedPlat === "instagram";
    if (isInstagram) {
      const igStatus = String(data.ig_status || "").trim().toLowerCase();
      const igKind = String(data.kind || data.ig_kind || linkKind || "").trim().toLowerCase();
      const igReason = String(data.reason || data.ig_reason || "").trim().toLowerCase();
      const isContentLink =
        igStatus === "content_link" || igKind === "post" || igKind === "reel" || igKind === "tv";

      if (isContentLink) {
        const contentHeading =
          igKind === "reel"
            ? "Reels Instagram"
            : (igKind === "tv"
              ? "Video IGTV Instagram"
              : (String(data.badge || "").trim() || "Bài viết Instagram"));
        const contentSub = String(data.reason || data.ig_reason || "").trim()
          ? (String(data.message || data.warning || "").trim() || "Instagram chưa cung cấp đủ dữ liệu để kiểm tra tự động.")
          : "Đã nhận diện đúng mã bài đăng, nhưng chưa thể xác minh Công khai. Điều này không có nghĩa bài đang riêng tư.";
        const helpText = "Nếu mở được link trong cửa sổ ẩn danh, bạn vẫn có thể đặt đơn. Số liệu trước khi tăng chưa xác minh được.";
        box.hidden = false;
        box.innerHTML = `
          <div class="link-doctor-banner is-unverified" role="status">
            <div class="link-doctor-body">
              <div class="link-doctor-title">
                <i class="fa-solid fa-circle-info" aria-hidden="true"></i>
                ${platTagHtml}
                <strong>${escapeHtmlSafe(contentHeading)} — chưa xác minh Công khai</strong>
              </div>
              <div class="link-doctor-sub">${escapeHtmlSafe(contentSub)}</div>
              <div class="link-doctor-preview-meta">${escapeHtmlSafe(helpText)}</div>
              <button type="button" class="btn-recheck-link" data-ld-action="recheck-link">
                <i class="fa-solid fa-rotate-right" aria-hidden="true"></i><span>Kiểm tra lại</span>
              </button>
            </div>
          </div>
        `;
      } else if (igStatus === "privacy_unverified") {
        // R1: Show Follower / Following / name when present, NEVER claim "Công khai"
        const igProfileHtml = buildInstagramProfileSummaryHtml(data, preview);
        const unvReminder =
          String(data.warning || data.message || "").trim() ||
          "Chưa xác minh được chế độ Công khai/Riêng tư — vui lòng tự kiểm tra tài khoản đã bật Công khai trước khi đặt đơn.";
        box.hidden = false;
        box.innerHTML = `
          <div class="link-doctor-banner is-unverified" role="status">
            ${igProfileHtml ? "" : thumbHtml}
            <div class="link-doctor-body">
              <div class="link-doctor-title">
                <i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i>
                ${platTagHtml}
                <strong>Chưa xác minh riêng tư</strong>
              </div>
              ${igProfileHtml}
              <div class="link-doctor-sub" style="margin-top:${igProfileHtml ? "6px" : "0"};">${escapeHtmlSafe(unvReminder)}</div>
              <button type="button" class="btn-recheck-link" data-ld-action="recheck-link">
                <i class="fa-solid fa-rotate-right" aria-hidden="true"></i>
                <span>Thử quét lại</span>
              </button>
            </div>
          </div>
        `;
      } else if (igStatus === "not_found") {
        const nfMsg =
          String(data.warning || data.message || "").trim() ||
          "Không tìm thấy tài khoản Instagram này — vui lòng kiểm tra lại username hoặc đường dẫn.";
        box.hidden = false;
        box.innerHTML = `
          <div class="link-doctor-banner is-unverified" role="status">
            <div class="link-doctor-body">
              <div class="link-doctor-title">
                <i class="fa-solid fa-user-xmark" aria-hidden="true"></i>
                ${platTagHtml}
                <strong>Không tìm thấy tài khoản</strong>
              </div>
              <div class="link-doctor-sub">${escapeHtmlSafe(nfMsg)}</div>
              <button type="button" class="btn-recheck-link" data-ld-action="recheck-link">
                <i class="fa-solid fa-rotate-right" aria-hidden="true"></i>
                <span>Thử quét lại</span>
              </button>
            </div>
          </div>
        `;
      } else {
        // rate_limited / unverified / firewall_fallback or unknown future status (never blocks order)
        const fwMsg =
          String(data.message || data.warning || "").trim() ||
          "Instagram đang tạm giới hạn kiểm tra tự động — bạn vẫn có thể đặt đơn nếu chắc chắn đúng link và tài khoản đã mở Công khai";
        box.hidden = false;
        box.innerHTML = `
          <div class="link-doctor-banner is-unverified" role="status">
            <div class="link-doctor-body">
              <div class="link-doctor-title">
                <i class="fa-solid fa-shield-halved" aria-hidden="true"></i>
                ${platTagHtml}
                <strong>Tạm giới hạn kiểm tra tự động</strong>
              </div>
              <div class="link-doctor-sub">${escapeHtmlSafe(fwMsg)}</div>
              <button type="button" class="btn-recheck-link" data-ld-action="recheck-link">
                <i class="fa-solid fa-rotate-right" aria-hidden="true"></i>
                <span>Thử quét lại</span>
              </button>
            </div>
          </div>
        `;
      }
    } else {
      const isThreadsUnv = detectedPlat === "threads";
      const thLookup = String(data.lookup_status || data.th_status || "").trim().toLowerCase();
      const defaultUnverifiedMsg = isThreadsUnv
        ? "Threads đang tạm giới hạn kiểm tra tự động — bạn vẫn có thể đặt đơn nếu chắc chắn đúng link Công khai"
        : "Chưa thể quét tự động do tường lửa MXH — Vui lòng tự kiểm tra chế độ Công khai trên bài viết/tài khoản trước khi đặt!";
      const subText = isThreadsUnv
        ? defaultUnverifiedMsg
        : (msgInfo.all || defaultUnverifiedMsg);
      const unvHeading = isThreadsUnv && thLookup === "rate_limited"
        ? "Tạm giới hạn kiểm tra tự động"
        : "Chưa thể quét tự động do tường lửa MXH";

      box.hidden = false;
      box.innerHTML = `
        <div class="link-doctor-banner is-unverified" role="status">
          ${thumbHtml}
          <div class="link-doctor-body">
            <div class="link-doctor-title">
              <i class="fa-solid fa-shield-halved" aria-hidden="true"></i>
              ${platTagHtml}
              <strong>${escapeHtmlSafe(unvHeading)}</strong>
            </div>
            <div class="link-doctor-sub">${escapeHtmlSafe(subText)}</div>
            ${previewLine ? `<div class="link-doctor-preview-meta">${escapeHtmlSafe(previewLine)}</div>` : ""}
            <button type="button" class="btn-recheck-link" data-ld-action="recheck-link">
              <i class="fa-solid fa-rotate-right" aria-hidden="true"></i>
              <span>Thử quét lại</span>
            </button>
          </div>
        </div>
      `;
    }
  } else {
    const isInvalid = status === "INVALID";
    const isPrivateInvite = linkKind === "private_invite";
    const isInstagramPrivate =
      !isInvalid &&
      (detectedPlat === "instagram" ||
        (detectedPlat === "threads" && linkKind === "profile" && (data.isPrivate === true || data.is_private === true)));
    const isThreadsPrivate = detectedPlat === "threads" && isInstagramPrivate;
    const igPrivateProfileHtml = isInstagramPrivate ? buildInstagramProfileSummaryHtml(data, preview) : "";
    const defaultLockedMsg = isInvalid
      ? "Liên kết chưa đúng định dạng mạng xã hội hợp lệ hoặc không thể truy cập. Vui lòng kiểm tra lại link trước khi đặt đơn!"
      : (isPrivateInvite
        ? "Đây là link mời Nhóm/Kênh Riêng Tư — chỉ dùng cho các gói có hỗ trợ kênh riêng tư, gói thường cần link kênh Công khai (t.me/tenkenh)."
        : (isInstagramPrivate
          ? "Vui lòng mở Công khai tài khoản trước khi đặt đơn (không hoàn tiền nếu để Riêng tư)"
          : "Bài viết hoặc tài khoản này hiện KHÔNG ở chế độ Công khai (có thể đang để Chỉ mình tôi, Bạn bè, Riêng tư hoặc đã bị xóa). Nếu lên đơn lúc này máy chủ sẽ không thể chạy và không hoàn tiền!"));
    const primaryReason = (isInstagramPrivate && !isThreadsPrivate && String(data.warning || "").trim()) || (isThreadsPrivate ? defaultLockedMsg : "") || msgInfo.primary || defaultLockedMsg;
    const secondaryReason = msgInfo.extra && msgInfo.extra !== primaryReason ? msgInfo.extra : "";
    const lockedHeading = isInvalid
      ? "Liên kết không hợp lệ"
      : (isPrivateInvite
        ? "Cảnh báo: Link mời Nhóm / Kênh Riêng Tư"
        : (isInstagramPrivate
          ? (isThreadsPrivate ? "Tài khoản Riêng tư" : "Riêng tư (Private)")
          : "Cảnh báo: Bài viết / tài khoản KHÔNG ở chế độ Công khai!"));
    const overrideLabelHtml = isPrivateInvite
      ? `<i class="fa-solid fa-shield-halved" aria-hidden="true"></i> Tôi xác nhận gói đã chọn hỗ trợ <strong>nhóm/kênh riêng tư</strong> hoặc sẽ đổi sang link Công khai`
      : `<i class="fa-solid fa-globe" aria-hidden="true"></i> Tôi cam kết đã đổi trạng thái bài viết / tài khoản sang <strong>Công khai</strong>`;

    box.hidden = false;
    box.innerHTML = `
      <div class="link-doctor-banner is-locked" role="alert">
        ${igPrivateProfileHtml ? "" : thumbHtml}
        <div class="link-doctor-body">
          <div class="link-doctor-title">
            <i class="fa-solid ${isInvalid ? "fa-circle-xmark" : "fa-lock"}" aria-hidden="true"></i>
            ${platTagHtml}
            <strong>${escapeHtmlSafe(lockedHeading)}</strong>
          </div>
          <div class="link-doctor-sub">${escapeHtmlSafe(primaryReason)}</div>
          ${igPrivateProfileHtml}
          ${secondaryReason ? `<div class="link-doctor-preview-meta">${escapeHtmlSafe(secondaryReason)}</div>` : ""}
          ${!igPrivateProfileHtml && previewLine ? `<div class="link-doctor-preview-meta">${escapeHtmlSafe(previewLine)}</div>` : ""}
          <button type="button" class="btn-recheck-link" data-ld-action="recheck-link">
            <i class="fa-solid fa-rotate-right" aria-hidden="true"></i>
            <span>Đã mở Công khai — Kiểm tra lại ngay</span>
          </button>
          ${isInstagramPrivate ? "" : `<label class="link-override-confirm" for="mxhLinkOverrideConfirm">
            <input type="checkbox" id="mxhLinkOverrideConfirm"${gLinkDoctorAcknowledged ? " checked" : ""}>
            <span>${overrideLabelHtml}</span>
          </label>`}
        </div>
      </div>
    `;
  }

  box.querySelectorAll(".link-doctor-thumb, .link-doctor-thumb-inline, .ig-ld-avatar").forEach((imgEl) => {
    imgEl.addEventListener("error", () => {
      const wrap = imgEl.closest(".ig-ld-avatar-wrap");
      if (wrap) {
        const fb = wrap.querySelector(".ig-ld-avatar-fallback");
        if (fb) fb.hidden = false;
      }
      imgEl.remove();
    });
  });
}

function buildMxhLinkCheckKey(rawUrl) {
  const normalizedUrl = String(rawUrl || "").trim().replace(/\?+$/, "");
  const selectedPlatform = normalizeMxhPlatformKey(gMxhPlatform) || "tiktok";
  const selectedCategory = getMxhSelectedCategory();
  const targetCtx = getMxhRequiredTargetContext();
  return `${normalizedUrl}|${selectedPlatform}|${selectedCategory}|${targetCtx.group}|${targetCtx.targetType}`;
}

function updateMxhExtractedIdBadge(data, rawUrl) {
  const uidBadge = document.getElementById("mxhDetectedUidBadge");
  const uidText = document.getElementById("mxhDetectedUidText");
  if (!uidBadge || !uidText) return;
  const extractedId = String(
    (data && (data.object_id || data.extracted_id || data.id)) || ""
  ).trim();
  const platKey =
    normalizeMxhPlatformKey((data && (data.detected_platform || data.platform)) || "") ||
    detectMxhPlatformFromUrl(rawUrl, gMxhPlatform) ||
    normalizeMxhPlatformKey(gMxhPlatform) ||
    "mxh";
  const platLabel = MXH_PLATFORM_LABELS[platKey] || platKey.toUpperCase() || "MXH";
  const kindLabel = getMxhLinkKindLabel(data && (data.link_kind || data.type));
  const canonHandle = extractLinkDoctorCanonicalHandle(data);
  const showHandle =
    canonHandle &&
    canonHandle.replace(/^@+/, "").toLowerCase() !== extractedId.replace(/^@+/, "").toLowerCase();
  if (extractedId && extractedId !== String(rawUrl || "").trim()) {
    uidBadge.style.display = "block";
    const idSegment = showHandle ? `${extractedId} • ${canonHandle}` : extractedId;
    uidText.textContent = kindLabel
      ? `${idSegment} (${platLabel} • ${kindLabel})`
      : `${idSegment} (${platLabel})`;
  } else {
    uidBadge.style.display = "none";
  }
}

async function runMxhLinkDoctor(rawArg = null) {
  const linkInput = document.getElementById("mxhLinkInput");
  const uidBadge = document.getElementById("mxhDetectedUidBadge");
  const box = document.getElementById("mxhLinkDoctorBox");
  const legacyWarn = document.getElementById("mxhPublicWarning");

  let rawUrlOverride = null;
  let forceRefresh = false;
  if (rawArg && typeof rawArg === "object") {
    if (rawArg.url !== undefined && rawArg.url !== null) rawUrlOverride = rawArg.url;
    forceRefresh = Boolean(rawArg.forceRefresh || rawArg.force_refresh);
  } else if (rawArg !== null && rawArg !== undefined) {
    rawUrlOverride = rawArg;
  }

  const rawText = String(rawUrlOverride !== null ? rawUrlOverride : (linkInput ? linkInput.value : "")).trim();
  const url = extractCleanUrlClient(rawText, gMxhPlatform, isCurrentMxhFollowService());

  if (url.length < 5) {
    if (gLinkDoctorAbortCtrl) {
      try { gLinkDoctorAbortCtrl.abort(); } catch (_) {}
      gLinkDoctorAbortCtrl = null;
    }
    gMxhLinkInFlightKey = "";
    gMxhLinkCompletedKey = "";
    gLinkDoctorLastState = null;
    gLinkDoctorLastUrl = "";
    gLinkDoctorAcknowledged = false;
    gLinkDoctorSoftWarnedUrl = "";
    if (!rawText) {
      gLinkDoctorAutoSwitchGuard.clear();
    }
    if (uidBadge) uidBadge.style.display = "none";
    if (legacyWarn) legacyWarn.style.display = "none";
    if (box) {
      box.hidden = true;
      box.innerHTML = "";
    }
    if (linkInput) {
      setInputValidationState(
        linkInput,
        rawText ? false : null,
        rawText ? "Link/ID chưa đầy đủ (tối thiểu 5 ký tự)." : ""
      );
    }
    return;
  }
  if (linkInput) {
    setInputValidationState(linkInput, true);
  }

  const checkKey = buildMxhLinkCheckKey(url);
  if (!forceRefresh && (checkKey === gMxhLinkInFlightKey || checkKey === gMxhLinkCompletedKey)) {
    return;
  }

  if (gLinkDoctorAbortCtrl) {
    try { gLinkDoctorAbortCtrl.abort(); } catch (_) {}
    gLinkDoctorAbortCtrl = null;
  }

  const reqSeq = ++gLinkDoctorReqSeq;
  gMxhLinkInFlightKey = checkKey;
  if (forceRefresh) {
    gMxhLinkCompletedKey = "";
  }
  gLinkDoctorAcknowledged = false;
  gLinkDoctorSoftWarnedUrl = "";
  gLinkDoctorLastState = null;
  gLinkDoctorLastUrl = url;
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  gLinkDoctorAbortCtrl = ctrl;

  const activeRecheckBtn = box ? box.querySelector(".btn-recheck-link") : null;
  if (activeRecheckBtn) {
    activeRecheckBtn.classList.add("is-spinning");
    activeRecheckBtn.disabled = true;
  }
  renderMxhLinkDoctorLoading();

  // Single merged Pre-Flight Link Doctor request (returns status, public_status, is_public, preview, canonical_url & object_id/extracted_id)
  try {
    const selectedPlatform = normalizeMxhPlatformKey(gMxhPlatform) || "tiktok";
    const selectedCategory = getMxhSelectedCategory();
    const targetCtx = getMxhRequiredTargetContext();
    const payload = {
      url,
      selected_platform: selectedPlatform,
      selected_category: selectedCategory,
      selected_group: targetCtx.group,
      target_type: targetCtx.targetType,
      service_name: gMxhSelectedService ? String(gMxhSelectedService.name || "") : "",
      service_id: gMxhSelectedService ? String(gMxhSelectedService.service_id || "") : "",
      force_refresh: Boolean(forceRefresh),
      forceRefresh: Boolean(forceRefresh),
    };
    const fetchOpts = {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    };
    if (ctrl) fetchOpts.signal = ctrl.signal;

    const endpointUrl = forceRefresh ? "/api/smm/link-doctor?force_refresh=1" : "/api/smm/link-doctor";
    const res = await fetch(endpointUrl, fetchOpts);
    if (reqSeq !== gLinkDoctorReqSeq) return;
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!data || typeof data !== "object") {
      gMxhLinkCompletedKey = "";
      updateMxhExtractedIdBadge(null, url);
      renderMxhLinkDoctorResult({
        ok: true,
        status: "UNVERIFIED",
        public_status: "UNVERIFIED",
        is_public: null,
        warnings: [],
      }, url);
      return;
    }

    // Smart Automatic Cross-Platform & Action Category Switching (strictly guarded against loops!)
    const respStatus = String(data.status || "").toUpperCase();
    const detectedPlat = normalizeMxhPlatformKey(data.detected_platform || data.platform || "");
    const curPlat = normalizeMxhPlatformKey(gMxhPlatform || "");
    const isCrossPlatformSwitch =
      respStatus !== "INVALID" &&
      detectedPlat &&
      MXH_PLATFORM_KEYS.includes(detectedPlat) &&
      detectedPlat !== curPlat;
    if (isCrossPlatformSwitch && !gMxhManualLinkFilter) {
      const rawGuardUrl = url.replace(/\?+$/, "").toLowerCase();
      const canonGuardUrl = String(data.canonical_url || data.clean_url || url)
        .trim()
        .replace(/\?+$/, "")
        .toLowerCase();
      const guardKeyA = `${rawGuardUrl}|${detectedPlat}`;
      const guardKeyB = `${canonGuardUrl}|${detectedPlat}`;
      if (!gLinkDoctorAutoSwitchGuard.has(guardKeyA) && !gLinkDoctorAutoSwitchGuard.has(guardKeyB)) {
        if (gLinkDoctorAutoSwitchGuard.size >= 64) {
          gLinkDoctorAutoSwitchGuard.clear();
        }
        gLinkDoctorAutoSwitchGuard.add(guardKeyA);
        gLinkDoctorAutoSwitchGuard.add(guardKeyB);

        const linkKind = String(data.link_kind || data.type || "").trim().toLowerCase();
        const desiredAction = pickAutoMxhActionForKind(detectedPlat, linkKind);
        if (switchMxhPlatformProgrammatically(detectedPlat, desiredAction)) {
          const platName = MXH_PLATFORM_LABELS[detectedPlat] || detectedPlat.toUpperCase();
          showToast(
            `✨ Đã tự động nhận diện link ${platName} và chuyển sang danh mục gói tương ứng!`,
            "success"
          );
          if (gMxhLinkInFlightKey === checkKey) {
            gMxhLinkInFlightKey = "";
          }
          if (gLinkDoctorAbortCtrl === ctrl) {
            gLinkDoctorAbortCtrl = null;
          }
          updateMxhExtractedIdBadge(data, url);
          scheduleMxhLinkCheck(url, { forceRefresh: false, immediate: true });
          return;
        }
      }
    }

    gMxhLinkCompletedKey = checkKey;
    updateMxhExtractedIdBadge(data, url);
    renderMxhLinkDoctorResult(data, url);
    if (linkInput) {
      setInputValidationState(
        linkInput,
        detectedPlat === "instagram"
          ? (respStatus === "PUBLIC" ? true : (respStatus === "INVALID" || respStatus === "PRIVATE_OR_LOCKED" ? false : null))
          : respStatus !== "INVALID",
        respStatus === "INVALID" || (detectedPlat === "instagram" && respStatus === "PRIVATE_OR_LOCKED")
          ? (data.message || data.error || "Kiểm tra lại link.") : ""
      );
    }
    if (respStatus !== "INVALID") {
      const detectedType = detectMxhLinkTypeFromUrl(data.canonical_url || url, data.link_kind || data.type || "");
      gLastMxhLinkKind = detectedType;
      if (!gMxhManualLinkFilter) applyAutoMxhLinkTypeFilter(detectedType);
    }
  } catch (err) {
    if (err && err.name === "AbortError") return;
    if (reqSeq !== gLinkDoctorReqSeq) return;
    gMxhLinkCompletedKey = "";
    updateMxhExtractedIdBadge(null, url);
    // Honest fallback: never lie and claim PUBLIC; show non-blocking UNVERIFIED notice
    renderMxhLinkDoctorResult({
      ok: true,
      status: "UNVERIFIED",
      public_status: "UNVERIFIED",
      is_public: null,
      warnings: [],
    }, url);
  } finally {
    if (gMxhLinkInFlightKey === checkKey) {
      gMxhLinkInFlightKey = "";
    }
    if (gLinkDoctorAbortCtrl === ctrl) {
      gLinkDoctorAbortCtrl = null;
    }
  }
}

function syncMxhAutoDetection(rawUrl){
  const badge=document.getElementById("mxhAutoDetectBadge"),url=String(rawUrl||"").trim();
  const rawKey=String(document.getElementById("mxhLinkInput")?.value||url).trim();
  if(rawKey!==gMxhAutoDetectedUrl){gMxhAutoDetectedUrl=rawKey;gMxhManualLinkFilter=false;}
  const platform=detectMxhPlatformFromUrl(url);if(!MXH_PLATFORM_KEYS.includes(platform)){if(badge)badge.hidden=true;return false;}
  let kind=detectMxhLinkTypeFromUrl(url);if(kind==="all"){
    if(/https?:\/\/(?:www\.)?(?:x\.com|twitter\.com)\/[^/?#]+\/status\//i.test(url)||/https?:\/\/fb\.watch\//i.test(url))kind="video";
    else if(/https?:\/\/(?:www\.)?(?:x\.com|twitter\.com|t\.me)\/[^/?#]+\/?(?:[?#].*)?$/i.test(url))kind="profile";
    else if(/https?:\/\/live\.shopee\.vn\//i.test(url))kind="livestream";
  }
  if(badge){badge.textContent=`✓ Đã nhận diện: ${MXH_PLATFORM_LABELS[platform]} • ${({video:"Video / bài viết",profile:"Hồ sơ / kênh",livestream:"Livestream",story:"Story"})[kind]||"Liên kết"}`;badge.hidden=false;}
  if(gMxhManualLinkFilter||!gMxhServices.length)return true;
  const entries=gMxhServices.filter(s=>normalizeMxhPlatformKey(s.platform)===platform&&doesMxhServiceMatchLinkType(s,kind));
  const order=kind==="profile"?["follow"]:kind==="livestream"?["view","like"]:["view","like","follow","share","comment"];
  const nextAction=order.find(a=>entries.some(s=>s.action===a||(a==="follow"&&s.action==="sub")))||"all",nextType=entries.length?kind:"all";
  if(gMxhPlatform!==platform||gMxhAction!==nextAction||gMxhLinkType!==nextType){
    gMxhPlatform=platform;gMxhAction=nextAction;gMxhLinkType=nextType;gMxhOrigin="all";gMxhQuickGroup="recommend";
    document.querySelectorAll("#mxhPlatformFilter .platform-pill").forEach(b=>b.classList.toggle("active",b.dataset.platform===platform));
    document.querySelectorAll("#mxhActionFilter .action-pill").forEach(b=>b.classList.toggle("active",b.dataset.action===nextAction));
    document.querySelectorAll("#mxhOriginFilter .origin-pill").forEach(b=>b.classList.toggle("active",b.dataset.origin==="all"));
    syncMxhLinkTypePillsUi();updateMxhFilterBadges();clearMxhPickerSearch();populateMxhCatalogSelect("");
  }return true;
}
function scheduleMxhLinkCheck(rawUrl = null, opts = {}) {
  const forceRefresh = Boolean(opts && (opts.forceRefresh || opts.force_refresh));
  const immediate = Boolean(opts && opts.immediate);
  const linkInput = document.getElementById("mxhLinkInput");
  const rawText = String(rawUrl !== null && rawUrl !== undefined ? rawUrl : (linkInput ? linkInput.value : "")).trim();
  const isFollow = isCurrentMxhFollowService();
  const url = extractCleanUrlClient(rawText, gMxhPlatform, isFollow);

  // Auto-clean noisy multi-word copy-paste text directly in #mxhLinkInput
  if (
    linkInput &&
    rawText &&
    url &&
    url !== rawText &&
    /^https?:\/\//i.test(url) &&
    /\s/.test(rawText) &&
    linkInput.value.trim() === rawText
  ) {
    linkInput.value = url;
  }

  if (url !== gLinkDoctorLastUrl) {
    gLinkDoctorAcknowledged = false;
    gLinkDoctorSoftWarnedUrl = "";
    gLinkDoctorLastState = null;
    const cb = document.getElementById("mxhLinkOverrideConfirm");
    if (cb) cb.checked = false;
  }

  const recognized=syncMxhAutoDetection(url);
  if (rawText && url.length >= 5 && !recognized) {
    const quickType = detectMxhLinkTypeFromUrl(url, "");
    if (quickType !== "all") {
      gLastMxhLinkKind = quickType;
      applyAutoMxhLinkTypeFilter(quickType);
    }
    if (linkInput) {
      detectTargetForAutoSwitch(linkInput, url);
    }
  } else if (!rawText && linkInput) {
    setInputValidationState(linkInput, null);
  }

  if (url.length < 5) {
    clearTimeout(gLinkDoctorTimer);
    gLinkDoctorTimer = null;
    runMxhLinkDoctor("");
    return;
  }

  const checkKey = buildMxhLinkCheckKey(url);
  if (!forceRefresh && (checkKey === gMxhLinkInFlightKey || checkKey === gMxhLinkCompletedKey)) {
    clearTimeout(gLinkDoctorTimer);
    gLinkDoctorTimer = null;
    return;
  }

  clearTimeout(gLinkDoctorTimer);
  gLinkDoctorTimer = null;

  if (forceRefresh || immediate) {
    if (forceRefresh) {
      gMxhLinkCompletedKey = "";
    }
    runMxhLinkDoctor({ url, forceRefresh });
    return;
  }

  gLinkDoctorTimer = setTimeout(() => {
    gLinkDoctorTimer = null;
    runMxhLinkDoctor({ url, forceRefresh: false });
  }, 500);
}

function scheduleMxhLinkDoctor() {
  scheduleMxhLinkCheck(null, { forceRefresh: false });
}

function initSmmSmartTools() {
  const linkInput = document.getElementById("mxhLinkInput");
  const box = document.getElementById("mxhLinkDoctorBox");
  if (!linkInput || gMxhLinkDoctorBound) return;
  gMxhLinkDoctorBound = true;

  linkInput.addEventListener("input", () => scheduleMxhLinkCheck(null, { forceRefresh: false }));
  linkInput.addEventListener("paste", (e) => {
    const pasted = e && e.clipboardData && typeof e.clipboardData.getData === "function"
      ? String(e.clipboardData.getData("text") || "").trim()
      : "";
    if (pasted) {
      const cleaned = extractCleanUrlClient(pasted, gMxhPlatform, isCurrentMxhFollowService());
      if (cleaned && cleaned !== pasted && /^https?:\/\//i.test(cleaned) && (/\s/.test(pasted) || detectMxhPlatformFromUrl(cleaned))) {
        if (e && typeof e.preventDefault === "function") e.preventDefault();
        linkInput.value = cleaned;
        scheduleMxhLinkCheck(cleaned, { forceRefresh: false });
      } else {
        scheduleMxhLinkCheck(pasted, { forceRefresh: false });
      }
    } else {
      clearTimeout(gLinkDoctorTimer);
      gLinkDoctorTimer = setTimeout(() => {
        gLinkDoctorTimer = null;
        scheduleMxhLinkCheck(null, { forceRefresh: false });
      }, 0);
    }
  });
  linkInput.addEventListener("change", () => scheduleMxhLinkCheck(null, { forceRefresh: false }));
  linkInput.addEventListener("blur", () => scheduleMxhLinkCheck(null, { forceRefresh: false }));

  if (box) {
    box.addEventListener("change", (e) => {
      const cb = e.target && e.target.id === "mxhLinkOverrideConfirm" ? e.target : null;
      if (cb) {
        gLinkDoctorAcknowledged = Boolean(cb.checked);
      }
    });

    box.addEventListener("click", (e) => {
      const recheckBtn = e.target.closest(".btn-recheck-link, [data-ld-action='recheck-link']");
      if (recheckBtn) {
        e.preventDefault();
        recheckBtn.classList.add("is-spinning");
        scheduleMxhLinkCheck(null, { forceRefresh: true, immediate: true });
        return;
      }

      const btn = e.target.closest(".link-doctor-action-btn[data-ld-action]");
      if (!btn) return;
      e.preventDefault();
      const action = btn.getAttribute("data-ld-action");
      if (action === "jump-locket") {
        const locketUser = btn.getAttribute("data-locket-user") || gLinkDoctorLastUrl;
        jumpToLocketTabWithUser(locketUser);
      } else if (action === "switch-platform") {
        const plat = normalizeMxhPlatformKey(btn.getAttribute("data-platform")) || btn.getAttribute("data-platform");
        const lastKind = String((gLinkDoctorLastState && (gLinkDoctorLastState.link_kind || gLinkDoctorLastState.type)) || "").toLowerCase();
        const desiredAction = pickAutoMxhActionForKind(plat, lastKind);
        if (switchMxhPlatformProgrammatically(plat, desiredAction)) {
          showToast(`Đã chuyển sang mục ${MXH_PLATFORM_LABELS[plat] || plat} — đang kiểm tra lại link!`, "success");
          scheduleMxhLinkCheck(null, { forceRefresh: true, immediate: true });
        }
      } else if (action === "extract-profile") {
        const profileUrl = String(btn.getAttribute("data-profile-url") || "").trim();
        const inp = document.getElementById("mxhLinkInput");
        if (inp && /^https:\/\/www\.threads\.com\/@[A-Za-z0-9._]{1,30}$/.test(profileUrl)) {
          inp.value = profileUrl;
          try { inp.dispatchEvent(new Event("input", { bubbles: true })); } catch (_) {}
          showToast("Đã đổi sang link trang cá nhân — đang kiểm tra lại!", "success");
          scheduleMxhLinkCheck(profileUrl, { forceRefresh: true, immediate: true });
        }
      } else if (action === "switch-action") {
        const act = btn.getAttribute("data-action");
        if (switchMxhActionProgrammatically(act)) {
          showToast("Đã chuyển nhóm gói phù hợp — đang kiểm tra lại link!", "success");
          scheduleMxhLinkCheck(null, { forceRefresh: true, immediate: true });
        }
      }
    });
  }
}

// ========================================================
// 11B. AFFILIATE REFERRAL HUB (?ref=... & #affiliateHubCard)
// ========================================================
function sanitizeAffiliateRefCode(raw) {
  const code = String(raw || "").trim().toUpperCase();
  return /^[A-Z0-9]{4,16}$/.test(code) ? code : "";
}

function getActiveAffiliateRefCode() {
  try {
    const code = sanitizeAffiliateRefCode(localStorage.getItem(AFFILIATE_REF_STORAGE_KEY));
    if (!code) return "";
    const exp = parseInt(localStorage.getItem(AFFILIATE_REF_EXP_KEY) || "0", 10);
    if (exp > 0 && Date.now() > exp) {
      localStorage.removeItem(AFFILIATE_REF_STORAGE_KEY);
      localStorage.removeItem(AFFILIATE_REF_EXP_KEY);
      return "";
    }
    return code;
  } catch (_) {
    return "";
  }
}

function captureAffiliateRefFromUrl() {
  try {
    const params = new URLSearchParams(window.location.search || "");
    const refCode = sanitizeAffiliateRefCode(params.get("ref") || params.get("ref_code"));
    if (!refCode) return "";

    localStorage.setItem(AFFILIATE_REF_STORAGE_KEY, refCode);
    localStorage.setItem(AFFILIATE_REF_EXP_KEY, String(Date.now() + AFFILIATE_REF_TTL_MS));

    const clickKey = `dth_affiliate_clicked_${refCode}`;
    let alreadyTracked = false;
    try { alreadyTracked = sessionStorage.getItem(clickKey) === "1"; } catch (_) {}
    if (!alreadyTracked) {
      try { sessionStorage.setItem(clickKey, "1"); } catch (_) {}
      fetch("/api/public/affiliate/track-click", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ref_code: refCode }),
      }).catch(() => {});
    }
    return refCode;
  } catch (_) {
    return "";
  }
}

function renderAffiliateHubResult(data) {
  const statusEl = document.getElementById("affiliateHubStatus");
  const resultEl = document.getElementById("affiliateHubResult");
  const rateBadge = document.getElementById("affiliateRateBadge");
  const urlInp = document.getElementById("affiliatePersonalUrl");
  const clicksEl = document.getElementById("affStatClicks");
  const ordersEl = document.getElementById("affStatOrders");
  const earnedEl = document.getElementById("affStatEarned");
  const vCodeEl = document.getElementById("affVoucherCode");
  const vBalEl = document.getElementById("affVoucherBalance");
  const vStatEl = document.getElementById("affVoucherStatus");
  const copyVBtn = document.getElementById("btnCopyAffiliateVoucher");
  const logsBox = document.getElementById("affRecentLogsBox");

  gAffiliateLastData = data;
  const pct = Number(data?.commission_pct ?? 5);
  const minCash = Number(data?.min_order_cash_amount ?? 10000);
  if (rateBadge) {
    rateBadge.innerHTML = `<i class="fa-solid fa-percent" aria-hidden="true"></i> <span>Hoa hồng ${escapeHtmlSafe(String(pct))}% • Đơn tiền mặt từ ${escapeHtmlSafe(minCash.toLocaleString("vi-VN"))}đ</span>`;
  }

  if (data && data.enabled === false) {
    if (statusEl) {
      statusEl.hidden = false;
      statusEl.innerHTML = `<i class="fa-solid fa-circle-info" aria-hidden="true"></i> Chương trình giới thiệu hiện đang tạm ngưng nhận hoa hồng mới. Số dư Voucher hiện có của bạn vẫn sử dụng bình thường.`;
    }
  } else if (statusEl) {
    statusEl.hidden = true;
    statusEl.innerHTML = "";
  }

  const refCode = sanitizeAffiliateRefCode(data?.ref_code || "");
  const fallbackUrl = refCode ? `${window.location.origin}/?ref=${encodeURIComponent(refCode)}` : "";
  const refUrl = String(data?.referral_url || fallbackUrl).trim();
  if (urlInp) urlInp.value = refUrl;

  const locked = data?.wallet_locked !== false;
  const privateFields = document.getElementById("affiliatePrivateFields");
  const walletNotice = document.getElementById("affiliateWalletNotice");
  if (privateFields) privateFields.hidden = locked;
  if (walletNotice) walletNotice.hidden = !locked;
  if (locked) {
    if (clicksEl) clicksEl.textContent = "—";
    if (ordersEl) ordersEl.textContent = "—";
    if (earnedEl) earnedEl.textContent = "—";
    if (vCodeEl) vCodeEl.textContent = "Chưa xác minh";
    if (vBalEl) vBalEl.textContent = "—";
    if (vStatEl) vStatEl.hidden = true;
    if (copyVBtn) { copyVBtn.disabled = true; copyVBtn.dataset.voucherCode = ""; }
    if (logsBox) { logsBox.hidden = true; logsBox.innerHTML = ""; }
    if (resultEl) resultEl.hidden = false;
    return;
  }
  if (clicksEl) clicksEl.textContent = Number(data?.clicks_count || 0).toLocaleString("vi-VN");
  if (ordersEl) ordersEl.textContent = Number(data?.referred_orders_count || 0).toLocaleString("vi-VN");
  if (earnedEl) earnedEl.textContent = `${Number(data?.total_commission_earned || 0).toLocaleString("vi-VN")}đ`;

  const vCode = String(data?.reward_voucher_code || "").trim();
  const vBal = Number(data?.voucher_balance || 0);
  const vStat = String(data?.voucher_status || "").trim().toUpperCase();
  if (vCodeEl) vCodeEl.textContent = vCode || "Chưa phát sinh";
  if (vBalEl) vBalEl.textContent = `${vBal.toLocaleString("vi-VN")}đ`;
  if (vStatEl) {
    if (vCode && vStat) {
      vStatEl.hidden = false;
      vStatEl.textContent = vStat === "NOT_ISSUED" ? "Chưa phát hành"
        : vStat === "ACTIVE" ? "Đang hoạt động" : vStat;
    } else {
      vStatEl.hidden = true;
      vStatEl.textContent = "";
    }
  }
  if (copyVBtn) {
    copyVBtn.disabled = !vCode;
    copyVBtn.dataset.voucherCode = vCode;
  }

  if (logsBox) {
    const logs = Array.isArray(data?.recent_logs) ? data.recent_logs : [];
    if (logs.length === 0) {
      logsBox.hidden = true;
      logsBox.innerHTML = "";
    } else {
      logsBox.hidden = false;
      logsBox.innerHTML = `
        <div class="affiliate-box-label"><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> Lịch Sử Hoa Hồng Gần Đây</div>
        <div class="affiliate-logs-list">
          ${logs.slice(0, 8).map((log) => {
            const oid = escapeHtmlSafe(log.order_id || "");
            const buyer = escapeHtmlSafe(log.buyer_zalo_masked || "Khách hàng");
            const amt = Number(log.commission_amount || 0).toLocaleString("vi-VN");
            const timeStr = escapeHtmlSafe(log.created_at || "");
            return `
              <div class="affiliate-log-row">
                <span class="affiliate-log-main"><strong>#${oid}</strong> • ${buyer}</span>
                <span class="affiliate-log-amount">+${escapeHtmlSafe(amt)}đ</span>
                ${timeStr ? `<span class="affiliate-log-time">${timeStr}</span>` : ""}
              </div>
            `;
          }).join("")}
        </div>
      `;
    }
  }

  if (resultEl) resultEl.hidden = false;
}

function clearAffiliateResult() {
  gAffiliateLastData = null;
  const result = document.getElementById("affiliateHubResult");
  const privateFields = document.getElementById("affiliatePrivateFields");
  const status = document.getElementById("affiliateHubStatus");
  if (result) result.hidden = true;
  if (privateFields) privateFields.hidden = true;
  if (status) { status.hidden = true; status.textContent = ""; }
  const copy = document.getElementById("btnCopyAffiliateVoucher");
  if (copy) { copy.dataset.voucherCode = ""; copy.disabled = true; }
  const url = document.getElementById("affiliatePersonalUrl");
  if (url) url.value = "";
}
function affiliateLookupKey() {
  return JSON.stringify(["affiliateZaloInput","affiliateVerifyOrder","affiliateVerifyToken"].map(id => (document.getElementById(id)?.value || "").trim()));
}

async function fetchMyAffiliateLink(e) {
  if (e && typeof e.preventDefault === "function") e.preventDefault();
  const zaloInp = document.getElementById("affiliateZaloInput");
  const btn = document.getElementById("btnAffiliateGetLink");
  const statusEl = document.getElementById("affiliateHubStatus");

  if (btn?.disabled) return;
  clearAffiliateResult();
  const zaloCheck = validateRequiredZaloInput(zaloInp, "Vui lòng nhập SĐT Zalo hợp lệ để lấy link giới thiệu.");
  const resultEl = document.getElementById("affiliateHubResult");
  if (resultEl) resultEl.hidden = true;
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;
  const lookupKey = affiliateLookupKey();

  const origHtml = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang tải...</span>';
  }
  if (statusEl) {
    statusEl.hidden = true;
    statusEl.innerHTML = "";
  }

  try {
    const { res, data } = await safeFetchJson("/api/public/affiliate/my-link", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        zalo,
        order_id: document.getElementById("affiliateVerifyOrder")?.value.trim() || "",
        order_token: document.getElementById("affiliateVerifyToken")?.value.trim() || ""
      }),
    });
    if (lookupKey !== affiliateLookupKey()) return;
    if (!res.ok || !data.ok) {
      if (handleBackendZaloError(data, zaloInp)) return;
      throw new Error(data.error || data.msg || "Không thể lấy link giới thiệu lúc này.");
    }
    renderAffiliateHubResult(data);
    showToast(data.wallet_locked === false ? "Đã xác minh và tải Ví Voucher hoa hồng!" : "Đã tải link giới thiệu. Xác minh đơn để xem Ví Voucher.", "success");
  } catch (err) {
    if (lookupKey !== affiliateLookupKey()) return;
    if (statusEl) {
      statusEl.hidden = false;
      statusEl.innerHTML = `<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ${escapeHtmlSafe(err.message || "Lỗi kết nối máy chủ.")}`;
    }
    showToast(err.message || "Không thể tải thông tin Affiliate.", "error");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml || '<i class="fa-solid fa-link" aria-hidden="true"></i> <span>Lấy Link Giới Thiệu</span>';
    }
  }
}

function initAffiliateReferralHub() {
  const card = document.getElementById("affiliateHubCard");
  if (!card || gAffiliateHubBound) return;
  gAffiliateHubBound = true;

  const form = document.getElementById("affiliateHubForm");
  form?.addEventListener("submit", fetchMyAffiliateLink);
  document.getElementById("btnAffiliateUseLastOrder")?.addEventListener("click", () => {
    let paid = null;
    try { paid = JSON.parse(localStorage.getItem("dthPaidOrder") || "null"); } catch (_) {}
    if (!paid?.order_id || !paid?.token) {
      showToast("Không có đơn đã thanh toán trên trình duyệt này. Vui lòng nhập thông tin hoặc liên hệ hỗ trợ.", "warning");
      return;
    }
    const order = document.getElementById("affiliateVerifyOrder");
    const token = document.getElementById("affiliateVerifyToken");
    if (order && token) { order.value = paid.order_id; token.value = paid.token; }
    fetchMyAffiliateLink();
  });
  ["affiliateZaloInput","affiliateVerifyOrder","affiliateVerifyToken"].forEach(id => {
    document.getElementById(id)?.addEventListener("input", clearAffiliateResult);
  });

  const btnCopyLink = document.getElementById("btnCopyAffiliateLink");
  btnCopyLink?.addEventListener("click", () => {
    const urlVal = (document.getElementById("affiliatePersonalUrl")?.value || "").trim();
    if (!urlVal) return;
    copyToClipboard(urlVal, "Đã sao chép link giới thiệu! Gửi cho bạn bè ngay nhé.");
  });

  const btnCopyVoucher = document.getElementById("btnCopyAffiliateVoucher");
  btnCopyVoucher?.addEventListener("click", () => {
    const code = (btnCopyVoucher.dataset.voucherCode || "").trim();
    if (!code) return;
    copyToClipboard(code, `Đã sao chép mã Voucher hoa hồng ${code}!`);
  });
}

function openAffiliateHub() {
  switchTab("tools");
  if (typeof switchFreeToolTab === "function") {
    switchFreeToolTab("affiliate", { scrollPill: true, syncUrl: true });
  }
  setTimeout(() => {
    const card = document.getElementById("affiliateHubCard");
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    const inp = document.getElementById("affiliateZaloInput");
    if (inp) inp.focus();
  }, 120);
}

// ========================================================
// 11C. STANDALONE INTERACTIVE USER GUIDE CENTER (#panel-guide)
// ========================================================
function normalizeVietnameseSearch(rawText) {
  return String(rawText || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[đĐ]/g, "d")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function applyUserGuideFilters(opts = {}) {
  const panel = document.getElementById("panel-guide");
  if (!panel) return { visibleCards: 0, visibleFaqs: 0 };

  const scrollToTopic = Boolean(opts.scrollToTopic);
  const syncUrl = Boolean(opts.syncUrl);
  const queryNorm = normalizeVietnameseSearch(gGuideSearchQuery);
  const tokens = queryNorm ? queryNorm.split(" ").filter(Boolean) : [];
  const activeTopic = GUIDE_VALID_TOPICS.includes(gGuideActiveTopic) ? gGuideActiveTopic : "all";

  const cards = Array.from(panel.querySelectorAll(".guide-card[data-guide-topic]"));
  const faqItems = Array.from(panel.querySelectorAll(".guide-faq-item"));
  const faqSection = document.getElementById("guideFaqSection");
  const gridEl = document.getElementById("guideGrid");
  const emptyEl = document.getElementById("guideEmptyState");
  const clearBtn = document.getElementById("guideSearchClear");

  const matchesQuery = (el) => {
    if (tokens.length === 0) return true;
    const rawHay = `${el.textContent || ""} ${el.dataset?.guideKeywords || ""} ${el.getAttribute("data-guide-keywords") || ""}`;
    const normHay = normalizeVietnameseSearch(rawHay);
    return tokens.every((tk) => normHay.includes(tk));
  };

  let visibleCards = 0;
  let firstMatchedCard = null;
  cards.forEach((card) => {
    const cardTopic = String(card.dataset?.guideTopic || card.getAttribute("data-guide-topic") || "").toLowerCase();
    const topicOk = activeTopic === "all" || cardTopic === activeTopic;
    const ok = topicOk && matchesQuery(card);
    card.hidden = !ok;
    if (ok) {
      visibleCards++;
      if (!firstMatchedCard) firstMatchedCard = card;
    }
  });

  let visibleFaqs = 0;
  faqItems.forEach((item) => {
    const itemTopic = String(item.dataset?.guideTopic || item.getAttribute("data-guide-topic") || "lookup").toLowerCase();
    const topicOk = activeTopic === "all" || itemTopic === activeTopic;
    const ok = topicOk && matchesQuery(item);
    item.hidden = !ok;
    if (ok) visibleFaqs++;
  });

  if (faqSection) faqSection.hidden = visibleFaqs === 0;
  if (gridEl) gridEl.hidden = visibleCards === 0;
  if (emptyEl) emptyEl.hidden = visibleCards > 0 || visibleFaqs > 0;
  if (clearBtn) clearBtn.hidden = !String(gGuideSearchQuery || "").trim();

  panel.querySelectorAll(".guide-topic-pill[data-guide-topic]").forEach((pill) => {
    const pTopic = String(pill.dataset?.guideTopic || pill.getAttribute("data-guide-topic") || "").toLowerCase();
    const isAct = pTopic === activeTopic;
    pill.classList.toggle("active", isAct);
    pill.setAttribute("aria-pressed", isAct ? "true" : "false");
  });

  if (syncUrl) {
    try {
      if (window.history && window.history.replaceState) {
        const curActive = (document.documentElement.getAttribute("data-active-tab") || "").toLowerCase();
        if (curActive === "guide") {
          const u = new URL(window.location.href);
          u.searchParams.set("tab", "guide");
          if (activeTopic !== "all") u.searchParams.set("topic", activeTopic);
          else u.searchParams.delete("topic");
          window.history.replaceState({ tab: "guide", topic: activeTopic }, "", u.toString());
        }
      }
    } catch (_) {}
  }

  if (scrollToTopic && activeTopic !== "all" && firstMatchedCard && typeof firstMatchedCard.scrollIntoView === "function") {
    try {
      firstMatchedCard.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (_) {}
  }

  return { visibleCards, visibleFaqs };
}

function openGuideTopic(topicSlug, opts = {}) {
  const clean = String(topicSlug || "all").trim().toLowerCase();
  gGuideActiveTopic = GUIDE_VALID_TOPICS.includes(clean) ? clean : "all";
  return applyUserGuideFilters({
    scrollToTopic: Boolean(opts.scroll),
    syncUrl: Boolean(opts.syncUrl),
  });
}

function toggleGuideFaqItem(triggerBtn) {
  if (!triggerBtn) return false;
  const item = triggerBtn.closest(".guide-faq-item");
  const answerId = triggerBtn.getAttribute("aria-controls") || "";
  const answerEl = (answerId ? document.getElementById(answerId) : null) || (item ? item.querySelector(".guide-faq-answer") : null);
  const currentlyOpen = triggerBtn.getAttribute("aria-expanded") === "true";
  const nextOpen = !currentlyOpen;
  triggerBtn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
  if (item) item.classList.toggle("is-open", nextOpen);
  if (answerEl) {
    answerEl.hidden = !nextOpen;
  }
  return nextOpen;
}

function initUserGuideCenter() {
  const panel = document.getElementById("panel-guide");
  if (!panel) return;
  if (gGuideInited) {
    applyUserGuideFilters({ scrollToTopic: false, syncUrl: false });
    return;
  }
  gGuideInited = true;

  const searchInput = document.getElementById("guideSearchInput");
  const clearBtn = document.getElementById("guideSearchClear");
  const resetBtn = document.getElementById("btnGuideResetFilters");

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      gGuideSearchQuery = searchInput.value || "";
      let counts = applyUserGuideFilters({ scrollToTopic: false, syncUrl: false });
      // If user is typing a query while narrowed to a single topic and got 0 matches, broaden to "all" automatically
      if (gGuideSearchQuery.trim() && gGuideActiveTopic !== "all" && counts.visibleCards === 0 && counts.visibleFaqs === 0) {
        gGuideActiveTopic = "all";
        applyUserGuideFilters({ scrollToTopic: false, syncUrl: true });
      }
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      gGuideSearchQuery = "";
      if (searchInput) {
        searchInput.value = "";
        searchInput.focus();
      }
      applyUserGuideFilters({ scrollToTopic: false, syncUrl: false });
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      gGuideSearchQuery = "";
      gGuideActiveTopic = "all";
      if (searchInput) searchInput.value = "";
      applyUserGuideFilters({ scrollToTopic: false, syncUrl: true });
    });
  }

  panel.addEventListener("click", (e) => {
    const topicPill = e.target.closest(".guide-topic-pill[data-guide-topic]");
    if (topicPill) {
      e.preventDefault();
      const slug = topicPill.dataset?.guideTopic || topicPill.getAttribute("data-guide-topic") || "all";
      openGuideTopic(slug, { scroll: false, syncUrl: true });
      return;
    }

    const faqTrigger = e.target.closest(".guide-faq-trigger");
    if (faqTrigger) {
      e.preventDefault();
      toggleGuideFaqItem(faqTrigger);
      return;
    }

    const openCartBtn = e.target.closest("[data-guide-open-cart]");
    if (openCartBtn) {
      e.preventDefault();
      if (typeof openCartModal === "function") {
        openCartModal();
      }
      return;
    }

    const goTabBtn = e.target.closest("[data-go-tab]");
    if (goTabBtn) {
      e.preventDefault();
      const targetTab = goTabBtn.getAttribute("data-go-tab") || "";
      if (targetTab) {
        switchTab(targetTab);
        try {
          window.scrollTo({ top: 0, behavior: "smooth" });
        } catch (_) {
          window.scrollTo(0, 0);
        }
      }
    }
  });

  applyUserGuideFilters({ scrollToTopic: false, syncUrl: false });
}

// ========================================================
// 12. AI COMMENT GENERATOR
// ========================================================
function openAiCommentsPicker() {
  const modal = document.getElementById("aiCommentModal");
  if (modal) modal.style.display = "flex";
}

function closeAiCommentsModal() {
  const modal = document.getElementById("aiCommentModal");
  if (modal) modal.style.display = "none";
}

async function generateAiComments() {
  const topic = document.getElementById("aiCommentTopic")?.value || "ban_hang";
  const tone = document.getElementById("aiCommentTone")?.value || "tu_nhien";
  const count = document.getElementById("aiCommentCount")?.value || "15";

  const previewBox = document.getElementById("aiCommentPreviewBox");
  const previewText = document.getElementById("aiCommentPreviewText");
  const btnApply = document.getElementById("btnApplyAiComments");

  try {
    const res = await fetch(`/api/smm/generate-comments?topic=${encodeURIComponent(topic)}&tone=${encodeURIComponent(tone)}&count=${encodeURIComponent(count)}`);
    const data = await res.json();
    if (data.success && data.comments) {
      if (previewBox && previewText) {
        previewBox.style.display = "block";
        previewText.value = data.comments.join("\n");
      }
      if (btnApply) btnApply.style.display = "block";
      showToast(`Đã sinh thành công ${data.comments.length} bình luận tự nhiên!`, "success");
    }
  } catch (e) {
    showToast("Lỗi sinh bình luận: " + e.message, "error");
  }
}

function applyAiCommentsToOrder() {
  const previewText = document.getElementById("aiCommentPreviewText");
  const commentsInput = document.getElementById("mxhCommentsInput");
  const commentCountEl = document.getElementById("mxhCommentCount");
  const qtyInput = document.getElementById("mxhQtyInput");

  if (previewText && commentsInput) {
    const val = previewText.value.trim();
    commentsInput.value = val;
    const lines = val ? val.split("\n").filter(l => l.trim().length > 0) : [];
    if (commentCountEl) commentCountEl.textContent = lines.length;
    if (qtyInput && lines.length > 0) {
      qtyInput.value = Math.max(lines.length, parseInt(qtyInput.value, 10) || lines.length);
      updateMxhSummary();
    }
    closeAiCommentsModal();
    showToast(`Đã điền ${lines.length} bình luận vào đơn hàng!`, "success");
  }
}

function copyHashtags(text) {
  navigator.clipboard.writeText(text).then(() => {
    showToast("Đã sao chép bộ Hashtag vào bộ nhớ tạm!", "success");
  }).catch(() => {
    showToast("Đã sao chép: " + text, "success");
  });
}

// ========================================================
// 13. FREE CREATOR TOOLS & SHARE CARD STUDIO BRIDGE
//     (Modularized into share_card_themes.js / share_card_renderer.js / share_card_controller.js)
// ========================================================
function getHotlikeRankTier(hotScore) {
  if (window.DthShareCardRenderer && typeof window.DthShareCardRenderer.getHotlikeRankTier === "function") {
    return window.DthShareCardRenderer.getHotlikeRankTier(hotScore);
  }
  const n = Math.max(0, Number(hotScore) || 0);
  if (n >= 1000000) return { title: "Huyền Thoại Triệu Tim", tag: "LEGEND TIER" };
  if (n >= 200000) return { title: "Chiến Thần Sảnh Chờ", tag: "MYTHIC TIER" };
  if (n >= 50000) return { title: "Ngôi Sao Sảnh Chờ", tag: "STAR TIER" };
  return { title: "Tân Binh Nổi Bật", tag: "RISING TIER" };
}

function buildQrV2LMatrix(text) {
  if (window.DthShareCardRenderer && typeof window.DthShareCardRenderer.buildQrV2LMatrix === "function") {
    return window.DthShareCardRenderer.buildQrV2LMatrix(text || SHARE_CARD_SITE_URL);
  }
  return [];
}

function renderShareCardCanvas() {
  if (window.DthShareCardController && typeof window.DthShareCardController.render === "function") {
    return window.DthShareCardController.render(false);
  }
  return false;
}

function initShareCardStudio() {
  if (window.DthShareCardController && typeof window.DthShareCardController.init === "function") {
    window.DthShareCardController.init();
  }
}

window.renderShareCardCanvas = renderShareCardCanvas;
window.getHotlikeRankTier = getHotlikeRankTier;
window.buildQrV2LMatrix = buildQrV2LMatrix;

function normalizeSubtoolSlug(raw) {
  if (!raw) return "";
  const cleaned = String(raw)
    .trim()
    .toLowerCase()
    .replace(/^#+/, "")
    .replace(/^tool-/, "")
    .replace(/^\/+/, "")
    .replace(/\/+$/, "");
  if (!cleaned) return "";
  if (Object.prototype.hasOwnProperty.call(TOOLS_SUBTOOL_ALIASES, cleaned)) {
    return TOOLS_SUBTOOL_ALIASES[cleaned];
  }
  return "";
}
window.normalizeSubtoolSlug = normalizeSubtoolSlug;

function getCurrentSiteTheme() {
  try {
    if (window.DTHTheme && typeof window.DTHTheme.getTheme === "function") {
      return window.DTHTheme.getTheme() === "dark" ? "dark" : "light";
    }
  } catch (_) {}
  const attr = document.documentElement ? document.documentElement.getAttribute("data-theme") : "";
  if (attr === "dark") return "dark";
  if (document.documentElement && document.documentElement.classList.contains("dark")) return "dark";
  try {
    return localStorage.getItem("dth_theme") === "dark" ? "dark" : "light";
  } catch (_) {
    return "light";
  }
}

function hideToolEmbedLoader() {
  if (gToolEmbedLoaderTimer) {
    clearTimeout(gToolEmbedLoaderTimer);
    gToolEmbedLoaderTimer = null;
  }
  const loader = document.getElementById("toolEmbedLoader");
  if (loader) {
    loader.hidden = true;
    loader.style.display = "none";
  }
}

function syncToolEmbedIframeTheme(explicitTheme) {
  const iframe = document.getElementById("toolEmbedIframe");
  if (!iframe || !iframe.getAttribute("src")) return;
  const theme = (explicitTheme === "dark" || explicitTheme === "light")
    ? explicitTheme
    : getCurrentSiteTheme();
  try {
    if (iframe.contentWindow && typeof iframe.contentWindow.postMessage === "function") {
      iframe.contentWindow.postMessage(
        { type: "dth-theme-sync", theme },
        window.location.origin
      );
    }
  } catch (_) {}
}
window.syncToolEmbedIframeTheme = syncToolEmbedIframeTheme;

// Same-origin fallback: resized tool results must remain fully visible even
// when a mobile browser delays the child postMessage/ResizeObserver callback.
function growToolIframeToFit(frame) {
  try {
    const doc = frame?.contentDocument;
    if (!doc?.documentElement.classList.contains("is-embedded")) return;
    if (!frame.getClientRects().length) return;
    const main = doc.querySelector("main");
    if (!main) return;
    const bounds = main.getBoundingClientRect();
    const contentHeight = Math.ceil(bounds.top + (frame.contentWindow.scrollY || 0) + Math.max(bounds.height, main.scrollHeight));
    const required = Math.min(50000, Math.max(240, contentHeight));
    if (required > frame.clientHeight + 2) frame.style.height = required + "px";
  } catch (_) { /* Child's own authenticated height messages remain the primary path. */ }
}
function bindToolIframeContentFit(frame) {
  frame._dthFitCleanup?.();
  let observer, mutation, pending = 0;
  try {
    const doc = frame.contentDocument;
    const main = doc?.querySelector("main");
    if (!main) return;
    const schedule = () => {
      if (pending) return;
      pending = requestAnimationFrame(() => { pending = 0; growToolIframeToFit(frame); });
    };
    if (typeof ResizeObserver === "function") {
      observer = new ResizeObserver(schedule);
      observer.observe(main);
    }
    if (typeof MutationObserver === "function") {
      mutation = new MutationObserver(schedule);
      mutation.observe(main, { subtree:true, childList:true, attributes:true, attributeFilter:["hidden","class","style","open"], characterData:true });
    }
    frame._dthFitCleanup = () => {
      observer?.disconnect(); mutation?.disconnect();
      if (pending) cancelAnimationFrame(pending);
    };
    schedule();
  } catch (_) {}
}

function handleToolEmbedMessage(event) {
  // Strictly verify same-origin before processing any postMessage
  if (!event || event.origin !== window.location.origin) return;
  const msg = event.data;
  if (!msg || typeof msg !== "object") return;
  if (msg.type === "dth-tool-height") {
    const iframe = document.getElementById("toolEmbedIframe");
    if (!iframe || event.source !== iframe.contentWindow || !iframe.dataset.embedSlug) return;
    // An old iframe navigation (or another same-origin page) must not resize
    // the currently selected tool.
    if (msg.tool && normalizeSubtoolSlug(msg.tool) !== iframe.dataset.embedSlug) return;
    const rawHeight = Number(msg.height);
    if (!Number.isFinite(rawHeight) || rawHeight <= 0) return;
    const clampedHeight = Math.max(240, Math.min(50000, Math.ceil(rawHeight)));
    iframe.style.minHeight = "240px";
    iframe.style.height = `${clampedHeight}px`;
    // Never let a stale, smaller child height clip already visible content.
    growToolIframeToFit(iframe);
    hideToolEmbedLoader();
  }
}

function initFreeTools() {
  initShareCardStudio();

  const tabBar = document.getElementById("toolsStudioTabs");
  if (tabBar && !gToolsStudioBound) {
    const refreshToolNumbers = () => {
      let visibleNumber = 0;
      tabBar.querySelectorAll("[data-subtool]").forEach(pill => {
        if (pill.hidden || pill.style.display === "none") return;
        const badge = pill.querySelector("[data-tool-number]");
        if (badge) badge.textContent = (++visibleNumber) + ".";
      });
    };
    refreshToolNumbers();
    if (typeof MutationObserver === "function") {
      new MutationObserver(refreshToolNumbers).observe(tabBar, {
        subtree: true, attributes: true, attributeFilter: ["hidden", "style"]
      });
    }
    gToolsStudioBound = true;
    tabBar.addEventListener("click", (e) => {
      const tabEl = e.target.closest("[data-subtool], .tool-tab-pill, .btn-tool-tab");
      if (!tabEl) return;
      // Allow Ctrl/Cmd/Shift/Middle-click on <a href> to open standalone SEO URL in a new tab
      if (tabEl.tagName === "A" && (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0)) {
        return;
      }
      e.preventDefault();
      const rawSlug = tabEl.dataset.subtool || tabEl.dataset.tool || tabEl.getAttribute("href") || "";
      const slug = normalizeSubtoolSlug(rawSlug);
      if (slug) {
        switchFreeToolTab(slug, { userInitiated: true, scrollPill: true, syncUrl: true, triggerEl: tabEl });
      }
    });
    tabBar.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
      const visible = [...tabBar.querySelectorAll("[data-subtool]")].filter((el) => !el.hidden && el.style.display !== "none");
      const index = visible.indexOf(e.target.closest("[data-subtool]"));
      if (index < 0 || !visible.length) return;
      e.preventDefault();
      const next = e.key === "Home" ? 0 : e.key === "End" ? visible.length - 1 : (index + (e.key === "ArrowRight" ? 1 : -1) + visible.length) % visible.length;
      visible[next].focus({ preventScroll: true });
      visible[next].click();
    });
  }

  const copyEmbedBtn = document.getElementById("btnCopyToolEmbedLink");
  if (copyEmbedBtn && !copyEmbedBtn.dataset.embedCopyBound) {
    copyEmbedBtn.dataset.embedCopyBound = "1";
    copyEmbedBtn.addEventListener("click", (e) => {
      e.preventDefault();
      const openNew = document.getElementById("toolEmbedOpenNew");
      const rawUrl = gCurrentEmbedToolUrl || (openNew && openNew.href) || window.location.href;
      if (rawUrl) {
        copyToClipboard(rawUrl, "Đã sao chép đường dẫn công cụ!");
      }
    });
  }

  const embedIframe = document.getElementById("toolEmbedIframe");
  if (embedIframe && !embedIframe.dataset.embedLoadBound) {
    embedIframe.dataset.embedLoadBound = "1";
    embedIframe.addEventListener("load", () => {
      hideToolEmbedLoader();
      syncToolEmbedIframeTheme();
      bindToolIframeContentFit(embedIframe);
      try {
        if (embedIframe.contentWindow && typeof embedIframe.contentWindow.postMessage === "function") {
          embedIframe.contentWindow.postMessage(
            { type: "dth-tool-height-request" },
            window.location.origin
          );
        }
      } catch (_) {}
    });
    embedIframe.addEventListener("error", () => {
      hideToolEmbedLoader();
    });
  }

  if (!gToolsEmbedMessageBound) {
    gToolsEmbedMessageBound = true;
    window.addEventListener("message", handleToolEmbedMessage);
  }

  if (!gToolsThemeObserverBound) {
    gToolsThemeObserverBound = true;
    window.addEventListener("dth:themechange", (e) => {
      syncToolEmbedIframeTheme(e && e.detail ? e.detail.theme : undefined);
    });
    if (typeof MutationObserver === "function" && document.documentElement) {
      const themeObs = new MutationObserver((mutations) => {
        for (let i = 0; i < mutations.length; i += 1) {
          if (mutations[i].attributeName === "data-theme") {
            syncToolEmbedIframeTheme();
            break;
          }
        }
      });
      themeObs.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
    }
  }
}

function switchFreeToolTab(tool, options = {}) {
  const slug = normalizeSubtoolSlug(tool) || "story-card";
  gActiveFreeTool = slug;

  const builtinPanes = {
    "story-card": document.getElementById("toolPaneShareCard"),
    "extract-uid": document.getElementById("toolPaneUid"),
    "tiktok-dl": document.getElementById("toolPaneTiktok"),
    "qr-studio": document.getElementById("toolPaneQr"),
    affiliate: document.getElementById("toolPaneAffiliate"),
  };
  const embedPane = document.getElementById("toolPaneEmbed");

  // Special fallback if affiliate pane is housed inside #panel-top instead of #toolPaneAffiliate
  if (slug === "affiliate" && !builtinPanes.affiliate) {
    openAffiliateHub();
    return;
  }

  // Update active state & aria-selected across all 12 #toolsStudioTabs tags (and any legacy .btn-tool-tab)
  const tabs = document.querySelectorAll("#toolsStudioTabs [data-subtool], #toolsStudioTabs .tool-tab-pill, .btn-tool-tab");
  let activeTabEl = options.triggerEl || null;
  tabs.forEach((b) => {
    const bSlug = normalizeSubtoolSlug(b.dataset.subtool || b.dataset.tool || b.getAttribute("href") || "");
    const isAct = bSlug === slug;
    b.classList.toggle("active", isAct);
    b.setAttribute("aria-selected", isAct ? "true" : "false");
    b.style.removeProperty("background");
    b.style.removeProperty("color");
    b.style.removeProperty("border-color");
    if (isAct && !activeTabEl) activeTabEl = b;
  });

  // Smooth-center active pill inside horizontal scroll strip on mobile/tablet
  if (activeTabEl && options.scrollPill !== false && (!gIsInitialBootSwitch || options.userInitiated)) {
    if (typeof activeTabEl.scrollIntoView === "function") {
      try {
        const reduced =
          typeof window.matchMedia === "function" &&
          window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        activeTabEl.scrollIntoView({
          inline: "center",
          behavior: reduced ? "auto" : "smooth",
          block: "nearest",
        });
      } catch (_) {}
    }
  }

  const embedMeta = TOOLS_EMBED_CONFIG[slug] || null;
  if (embedMeta) {
    // Embedded 7 subtools: hide built-in panes, show #toolPaneEmbed, lazy-load iframe
    Object.keys(builtinPanes).forEach((k) => {
      const p = builtinPanes[k];
      if (p) {
        p.style.display = "none";
        p.hidden = true;
      }
    });

    if (embedPane) {
      embedPane.hidden = false;
      embedPane.style.display = "block";
    }

    // Use the reviewed same-origin registry, not an arbitrary link attribute.
    const targetPath = embedMeta.path;
    const titleEl = document.getElementById("toolEmbedTitle");
    const openNewEl = document.getElementById("toolEmbedOpenNew");
    const iframeEl = document.getElementById("toolEmbedIframe");
    const loaderEl = document.getElementById("toolEmbedLoader");

    gCurrentEmbedToolUrl = `${window.location.origin}${targetPath}`;
    if (titleEl) titleEl.textContent = embedMeta.title;
    if (openNewEl) openNewEl.href = targetPath;

    if (iframeEl) {
      iframeEl.title = embedMeta.title;
      const currentTheme = getCurrentSiteTheme();
      const joiner = targetPath.includes("?") ? "&" : "?";
      const targetEmbedSrc = `${targetPath}${joiner}embed=1&theme=${encodeURIComponent(currentTheme)}`;
      const loadedSlug = iframeEl.dataset.embedSlug || "";
      const existingSrc = iframeEl.getAttribute("src") || "";

      if (loadedSlug !== slug || !existingSrc) {
        iframeEl._dthFitCleanup?.();
        if (loaderEl) {
          loaderEl.hidden = false;
          loaderEl.style.display = "flex";
        }
        if (gToolEmbedLoaderTimer) clearTimeout(gToolEmbedLoaderTimer);
        gToolEmbedLoaderTimer = setTimeout(hideToolEmbedLoader, 8000);
        iframeEl.loading = "eager";
        iframeEl.style.minHeight = "520px";
        iframeEl.style.height = "560px";
        iframeEl.dataset.embedSlug = slug;
        iframeEl.src = targetEmbedSrc;
      } else {
        hideToolEmbedLoader();
        syncToolEmbedIframeTheme(currentTheme);
        try {
          if (iframeEl.contentWindow && typeof iframeEl.contentWindow.postMessage === "function") {
            iframeEl.contentWindow.postMessage(
              { type: "dth-tool-height-request" },
              window.location.origin
            );
          }
        } catch (_) {}
      }
    }
  } else {
    // Built-in 5 subtools: show matching built-in pane, hide #toolPaneEmbed
    if (embedPane) {
      embedPane.style.display = "none";
      embedPane.hidden = true;
    }
    Object.keys(builtinPanes).forEach((k) => {
      const p = builtinPanes[k];
      if (!p) return;
      const isShow = k === slug;
      p.hidden = !isShow;
      p.style.display = isShow ? "block" : "none";
    });

    if (slug === "story-card") {
      const ready = window.DTHLazy?.ensureShareCard?.();
      if (ready?.then) {
        ready.then(() => {
          if (gActiveFreeTool === "story-card") {
            initShareCardStudio();
            renderShareCardCanvas();
          }
        });
      } else {
        initShareCardStudio();
        renderShareCardCanvas();
      }
    } else if (slug === "affiliate") {
      try { initAffiliateReferralHub(); } catch (_) {}
    }
  }

  // Sync ?tab=tools&tool=<subtool> into URL cleanly without page reload
  if (options.syncUrl !== false && isPanelActive("panel-tools")) {
    try {
      if (window.history && window.history.replaceState) {
        const u = new URL(window.location.href);
        u.searchParams.set("tab", "tools");
        u.searchParams.set("tool", slug);
        window.history.replaceState({ tab: "tools", tool: slug }, "", u.toString());
      }
    } catch (_) {}
  }
}
window.switchFreeToolTab = switchFreeToolTab;

function hideToolResult(id) {
  const el = document.getElementById(id);
  if (el) { el.hidden = true; el.classList.add("hidden"); el.style.display = "none"; }
}
function clearToolUidResult() {
  window._dthLastExtractedUid = null;
  hideToolResult("toolUidResult");
}
function safeToolMediaUrl(raw) {
  try {
    const url = new URL(String(raw || "").trim());
    return /^https?:$/.test(url.protocol) && !url.username && !url.password ? url.href : "";
  } catch (_) { return ""; }
}
function clearToolTiktokResult() {
  hideToolResult("toolTiktokResult");
  ["btn-download-video","btn-download-audio"].forEach(id => {
    const btn = document.getElementById(id);
    if (btn) btn.onclick = null;
  });
}
async function handleGetUID(e) {
  if (e && e.preventDefault) e.preventDefault();
  const input = document.getElementById("toolUidInput");
  const val = input ? input.value.trim() : "";
  clearToolUidResult();
  if (!val || val.length > 1000) {
    setInputValidationState(input, false, val ? "Đường dẫn quá dài (tối đa 1000 ký tự)." : "Vui lòng nhập đường dẫn hoặc UID.");
    input?.focus();
    return;
  }
  setInputValidationState(input, null);

  const resBox = document.getElementById("toolUidResult");
  const btn = document.getElementById("btnToolGetUid");

  if (resBox) {
    resBox.hidden = true;
    resBox.classList.add("hidden");
    resBox.style.display = "none";
  }
  if (btn?.disabled) return;
  if (btn) btn.disabled = true;

  try {
    const res = await fetch(`/api/smm/extract-id?url=${encodeURIComponent(val)}`);
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (input?.value.trim() !== val) return;
    const objId = String((data && (data.object_id || data.extracted_id || data.id)) || "").trim();
    const isOk = Boolean(res.ok && data && (data.ok || data.success) && objId);

    if (isOk) {
      const canonicalUrl = String(
        (data.canonical_url || data.clean_url || data.resolved_url) ||
          extractCleanUrlClient(val, data.detected_platform || data.platform || "", false) ||
          val
      ).trim();
      const platKey =
        normalizeMxhPlatformKey(data.detected_platform || data.platform || "") ||
        detectMxhPlatformFromUrl(canonicalUrl || val, "") ||
        "unknown";
      const platLabel = MXH_PLATFORM_LABELS[platKey] || (platKey !== "unknown" ? platKey.toUpperCase() : "MXH");
      const platIcon = MXH_PLATFORM_ICONS[platKey] || "fa-solid fa-link";
      const linkKind = String(data.link_kind || data.type || "unknown").trim().toLowerCase();
      const kindLabel = getMxhLinkKindLabel(linkKind) || "Liên kết / Object ID";
      const isSafeHttpUrl = /^https?:\/\//i.test(canonicalUrl);

      window._dthLastExtractedUid = {
        url: canonicalUrl || val,
        raw_input: val,
        clean_url: String(data.clean_url || canonicalUrl || val).trim(),
        canonical_url: canonicalUrl,
        object_id: objId,
        extracted_id: objId,
        platform: platKey,
        detected_platform: platKey,
        link_kind: linkKind,
        type: linkKind,
      };

      if (resBox) {
        const canonicalHtml = isSafeHttpUrl
          ? `<a href="${escapeHtmlSafe(canonicalUrl)}" target="_blank" rel="noopener noreferrer" style="color:var(--text-tint-blue);font-weight:700;word-break:break-all;text-decoration:underline;">${escapeHtmlSafe(canonicalUrl)}</a>`
          : `<code class="font-mono" style="word-break:break-all;">${escapeHtmlSafe(canonicalUrl)}</code>`;

        resBox.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;">
            <div style="min-width:0;flex:1 1 220px;">
              <div style="font-size:0.78rem;color:var(--text-muted);font-weight:800;letter-spacing:0.04em;text-transform:uppercase;">ID TRÍCH XUẤT</div>
              <div style="font-size:1.22rem;font-weight:800;color:var(--text-tint-blue);margin-top:3px;word-break:break-all;" id="toolUidVal" class="font-mono">${escapeHtmlSafe(objId)}</div>
              <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:8px;" id="toolUidMeta">
                <span class="tool-uid-platform-badge" data-platform="${escapeHtmlSafe(platKey)}" style="display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:0.78rem;font-weight:800;background:var(--bg-surface-solid);border:1px solid var(--border-tint-blue);color:var(--text-primary);">
                  <i class="${escapeHtmlSafe(platIcon)}" aria-hidden="true"></i>
                  <span>${escapeHtmlSafe(platLabel)}</span>
                </span>
                <span style="font-size:0.82rem;color:var(--text-muted);font-weight:700;">
                  Loại link: <strong style="color:var(--text-primary);">${escapeHtmlSafe(kindLabel)}</strong>
                </span>
              </div>
              <div style="margin-top:8px;font-size:0.8rem;color:var(--text-muted);line-height:1.45;">
                <span style="font-weight:700;">Link chuẩn hóa:</span> ${canonicalHtml}
              </div>
            </div>
            <button type="button" class="btn-copy" onclick="copyToolUidResult()" style="padding:8px 16px;font-size:0.86rem;flex-shrink:0;">
              <i class="fa-regular fa-copy" aria-hidden="true"></i> <span>Sao chép ID</span>
            </button>
          </div>
          <div class="tool-uid-cta-row">
            <button type="button" id="btnToolUidGoMxh" class="btn-tool-to-mxh" onclick="transferToolUidToMxh()">
              <i class="fa-solid fa-rocket" aria-hidden="true"></i>
              <span>Chuyển sang đặt đơn tương tác cho link này</span>
            </button>
          </div>
        `;
        resBox.hidden = false;
        resBox.classList.remove("hidden");
        resBox.style.display = "block";
      }
      showToast(`Đã trích xuất ID (${platLabel}) thành công!`, "success");
    } else {
      if (resBox) {
        resBox.hidden = true;
        resBox.classList.add("hidden");
        resBox.style.display = "none";
      }
      showToast((data && (data.message || data.error)) || "Không bóc tách được UID / Object ID từ link này.", "error");
    }
  } catch (err) {
    if (input?.value.trim() !== val) return;
    if (resBox) {
      resBox.hidden = true;
      resBox.classList.add("hidden");
      resBox.style.display = "none";
    }
    showToast("Lỗi kết nối: " + err.message, "error");
  } finally {
    if (btn) btn.disabled = false;
  }
}

function copyToolUidResult() {
  const valEl = document.getElementById("toolUidVal");
  const info = window._dthLastExtractedUid || {};
  const txt = String((valEl && valEl.textContent) || info.object_id || info.extracted_id || "").trim();
  if (!txt) return;
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    navigator.clipboard.writeText(txt).then(
      () => showToast("Đã sao chép ID: " + txt, "success"),
      () => showToast("Không thể tự sao chép — vui lòng copy thủ công: " + txt, "warning")
    );
  } else {
    showToast("ID trích xuất: " + txt, "info");
  }
}


// ==========================================
// MEDIA BLOB DOWNLOAD HELPER (NO TAB OPEN)
// ==========================================
async function downloadMediaBlob(url, filename) {
  if (!url) {
    showToast("Không tìm thấy liên kết tệp để tải về.", "error");
    return;
  }
  showToast("Đang chuẩn bị tải tệp về máy...", "info");
  try {
    const res = await fetch(url, { mode: "cors" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const blob = await res.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = filename || "download";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
    showToast("Đã tải tệp về máy thành công!", "success");
  } catch (err) {
    console.warn("Lỗi tải Blob trực tiếp (do CORS), chuyển sang mở tải trực tiếp:", err);
    showToast("Trình duyệt không cho tải trực tiếp; đang mở liên kết tải.", "info");
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

async function handleGetTikTokNoWatermark(e) {
  if (e && e.preventDefault) e.preventDefault();
  const input = document.getElementById("toolTiktokInput");
  const val = input ? input.value.trim() : "";
  clearToolTiktokResult();
  if (!val || !safeToolMediaUrl(val) || val.length > 500) {
    setInputValidationState(input, false, "Vui lòng nhập link video TikTok hợp lệ (tối đa 500 ký tự).");
    input?.focus();
    return;
  }
  setInputValidationState(input, null);

  const loading = document.getElementById("toolTiktokLoading");
  const result = document.getElementById("toolTiktokResult");
  const cover = document.getElementById("toolTiktokCover");
  const title = document.getElementById("toolTiktokTitle");
  const author = document.getElementById("toolTiktokAuthor");
  const btn = document.getElementById("btnToolGetTiktok");

  if (btn?.disabled) return;
  if (loading) {
    loading.hidden = false;
    loading.classList.remove("hidden");
    loading.style.display = "block";
  }
  if (result) {
    result.hidden = true;
    result.classList.add("hidden");
    result.style.display = "none";
  }
  if (btn) btn.disabled = true;

  try {
    const res = await fetch(`/api/tools/tiktok-download?url=${encodeURIComponent(val)}`);
    const data = await res.json();
    if (input?.value.trim() !== val) return;
    const videoUrl = safeToolMediaUrl(data.video_url);
    const musicUrl = safeToolMediaUrl(data.music_url);
    if (res.ok && data.success && videoUrl) {
      if (cover) {
        if (safeToolMediaUrl(data.cover)) {
          cover.src = safeToolMediaUrl(data.cover);
          cover.hidden = false;
        } else {
          cover.removeAttribute("src");
          cover.hidden = true;
        }
      }
      if (title) title.textContent = data.title || "Video TikTok";
      if (author) author.textContent = `@${data.author || "creator"}`;

      const btnDlVideo = document.getElementById("btn-download-video");
      const btnDlAudio = document.getElementById("btn-download-audio");

      if (btnDlVideo) {
        btnDlVideo.onclick = (ev) => {
          if (ev) ev.preventDefault();
          downloadMediaBlob(videoUrl, "tiktok_no_watermark.mp4");
        };
      }
      if (btnDlAudio) {
        if (musicUrl) {
          btnDlAudio.style.display = "inline-flex";
          btnDlAudio.onclick = (ev) => {
            if (ev) ev.preventDefault();
            downloadMediaBlob(musicUrl, "tiktok_audio.mp3");
          };
        } else {
          btnDlAudio.style.display = "none";
        }
      }
      if (result) {
        result.hidden = false;
        result.classList.remove("hidden");
        result.style.display = "block";
      }
      showToast("Đã lấy video không logo thành công!", "success");
    } else {
      if (result) {
        result.hidden = true;
        result.classList.add("hidden");
        result.style.display = "none";
      }
      showToast(data.msg || "Không thể tải video từ link này.", "error");
    }
  } catch (err) {
    if (input?.value.trim() !== val) return;
    if (result) {
      result.hidden = true;
      result.classList.add("hidden");
      result.style.display = "none";
    }
    showToast("Lỗi tải video: " + err.message, "error");
  } finally {
    if (loading) {
      loading.hidden = true;
      loading.classList.add("hidden");
      loading.style.display = "none";
    }
    if (btn) btn.disabled = false;
  }
}

function normalizeHexColorInput(val, fallback) {
  let s = String(val || "").trim().toUpperCase();
  if (!s) return fallback;
  if (!s.startsWith("#")) s = "#" + s;
  if (/^#[0-9A-F]{6}$/.test(s)) return s;
  if (/^#[0-9A-F]{3}$/.test(s)) {
    return "#" + s[1] + s[1] + s[2] + s[2] + s[3] + s[3];
  }
  return null;
}

function initQrColorSync() {
  const uid = document.getElementById("toolUidInput");
  const tt = document.getElementById("toolTiktokInput");
  const qr = document.getElementById("toolQrContent");
  [[uid,clearToolUidResult],[tt,clearToolTiktokResult],[qr,clearToolQrResult]].forEach(([el,clear]) => {
    if (el && el.dataset.clearToolBound !== "1") {
      el.dataset.clearToolBound = "1";
      el.addEventListener("input", clear);
    }
  });
  const pairs = [
    ["toolQrColor", "toolQrColorHex", "#000000"],
    ["toolQrBgColor", "toolQrBgColorHex", "#FFFFFF"],
  ];
  pairs.forEach(([pickerId, hexId, defHex]) => {
    const picker = document.getElementById(pickerId);
    const hexInput = document.getElementById(hexId);
    if (!picker || !hexInput || picker.dataset.hexBound === "1") return;
    picker.dataset.hexBound = "1";
    hexInput.value = String(picker.value || defHex).toUpperCase();
    picker.addEventListener("input", () => {
      hexInput.value = String(picker.value || defHex).toUpperCase();
      clearToolQrResult();
    });
    hexInput.addEventListener("input", () => {
      const norm = normalizeHexColorInput(hexInput.value, null);
      if (norm) picker.value = norm.toLowerCase();
      clearToolQrResult();
    });
    hexInput.addEventListener("blur", () => {
      const norm = normalizeHexColorInput(hexInput.value, defHex);
      if (norm) {
        picker.value = norm.toLowerCase();
        hexInput.value = norm;
      } else {
        setInputValidationState(hexInput, false, "Mã màu Hex không hợp lệ.");
      }
    });
  });
}

function clearToolQrResult() {
  const img = document.getElementById("toolQrImg");
  if (img) {
    img.dataset.generation = String(Date.now()) + Math.random();
    img.onload = null; img.onerror = null; img.hidden = true; img.removeAttribute("src");
  }
  hideToolResult("toolQrResult");
  const btn = document.getElementById("btnToolGenQr");
  if (btn) btn.disabled = false;
}
async function handleGenerateQR(e) {
  if (e?.preventDefault) e.preventDefault();
  const inp = document.getElementById("toolQrContent");
  const content = inp?.value.trim() || "";
  const resBox = document.getElementById("toolQrResult");
  const img = document.getElementById("toolQrImg");
  const btn = document.getElementById("btnToolGenQr");
  if (!img || !resBox) return;
  clearToolQrResult();
  const generation = img.dataset.generation;
  if (!content || content.length > 1500) {
    setInputValidationState(inp, false, !content ? "Vui lòng nhập nội dung cần tạo mã QR." : "Nội dung QR quá dài (tối đa 1500 ký tự).");
    inp?.focus();
    return;
  }
  const colorInput = document.getElementById("toolQrColorHex");
  const bgInput = document.getElementById("toolQrBgColorHex");
  const color = normalizeHexColorInput(colorInput?.value, null);
  const bg = normalizeHexColorInput(bgInput?.value, null);
  if (!color || !bg) {
    const invalid = !color ? colorInput : bgInput;
    setInputValidationState(invalid, false, "Mã màu Hex không hợp lệ.");
    invalid?.focus(); return;
  }
  setInputValidationState(colorInput, null); setInputValidationState(bgInput, null);
  setInputValidationState(inp, null);
  if (btn) btn.disabled = true;
  const finish = (ok, message) => {
    if (img.dataset.generation !== generation) return;
    if (btn) btn.disabled = false;
    img.onload = null; img.onerror = null;
    if (!ok) {
      const msg = message || "Không tải được mã QR. Vui lòng thử lại.";
      setInputValidationState(inp, false, msg); showToast(msg, "error"); return;
    }
    img.hidden = false; resBox.hidden = false; resBox.classList.remove("hidden"); resBox.style.display = "block";
    setInputValidationState(inp, true); showToast("Đã tạo mã QR thành công!", "success");
  };
  try {
    const {res,data} = await safeFetchJson("/api/tools/qr-generate", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({content,color,background:bg})
    });
    if (img.dataset.generation !== generation) return;
    if (!res.ok || !data.success || !/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(data.image_url || "")) {
      finish(false,data.msg);return;
    }
    img.onload = () => finish(img.naturalWidth > 0);
    img.onerror = () => finish(false);
    img.src = data.image_url;
  } catch (_) { finish(false); }
}

function downloadQRImage() {
  const img = document.getElementById("toolQrImg");
  if (!img || img.hidden || !img.naturalWidth || !img.src.startsWith("data:image/png;base64,")) return;
  const a = document.createElement("a");
  a.href = img.src; a.download = "custom_qr_code.png";
  document.body.appendChild(a); a.click(); a.remove();
  showToast("Đã yêu cầu tải mã QR về máy!", "success");
}

// Secondary tools (VIP checkers, SMM smart tools, Free tools) are initialized once in bootstrapApp().

// Tự động kiểm tra và cập nhật thời gian đếm ngược khi quay lại Safari/Chrome từ App Ngân Hàng
function recheckPaymentOnForeground() {
  resumePaymentPollingOnForeground();
}

bindPaymentVisibilityListener();


// ========================================================
// 15. POPUP ANNOUNCEMENT MODAL SYSTEM (TECH-CUTE CYBER-KAWAII)
// ========================================================
var POPUP_ANNOUNCEMENT_STORAGE_KEY = "dth_announcement_seen_version";
var POPUP_SEEN_AT_V1_KEY = "dth_popup_seen_at_v1";
var POPUP_SESSION_SEEN_V1_KEY = "dth_popup_session_seen_v1";
var gAnnouncementData = null;
var gAnnouncementCheckPromise = null;
var gPopupAnnouncementControlsBound = false;

function getAnnouncementVersionStamp(ann) {
  if (!ann || typeof ann !== "object") return "";
  const rawUpdated =
    ann.updated_at !== undefined && ann.updated_at !== null
      ? String(ann.updated_at).trim()
      : "";
  if (rawUpdated && rawUpdated !== "0") {
    return rawUpdated;
  }
  const basis = String(ann.title || "") + "\n" + String(ann.content || "");
  let hash = 0x811c9dc5;
  for (let i = 0; i < basis.length; i += 1) {
    hash ^= basis.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return "hash:" + (hash >>> 0).toString(16).padStart(8, "0");
}

function readSeenAnnouncementVersion() {
  try {
    const primary = String(localStorage.getItem(POPUP_ANNOUNCEMENT_STORAGE_KEY) || "").trim();
    if (primary) return primary;
    return String(localStorage.getItem(POPUP_SEEN_AT_V1_KEY) || "").trim();
  } catch (_) {
    return "";
  }
}

function readPopupSessionSeenStamp() {
  try {
    if (typeof sessionStorage !== "undefined" && sessionStorage) {
      return String(sessionStorage.getItem(POPUP_SESSION_SEEN_V1_KEY) || "").trim();
    }
  } catch (_) {}
  return "";
}

function persistPopupSessionSeenStamp(versionStamp) {
  const stamp = String(versionStamp || "").trim();
  if (!stamp) return;
  try {
    if (typeof sessionStorage !== "undefined" && sessionStorage) {
      sessionStorage.setItem(POPUP_SESSION_SEEN_V1_KEY, stamp);
    }
  } catch (_) {}
}

function persistSeenAnnouncementVersion(versionStamp) {
  const stamp = String(versionStamp || "").trim();
  if (!stamp) return;
  try {
    localStorage.setItem(POPUP_ANNOUNCEMENT_STORAGE_KEY, stamp);
    localStorage.setItem(POPUP_SEEN_AT_V1_KEY, stamp);
  } catch (_) {
    // Private browsing or storage-restricted browser: fail silently
  }
  persistPopupSessionSeenStamp(stamp);
}

function initPopupAnnouncementModalControls() {
  if (!gAnnouncementData && window.dthPopupAnnouncement && typeof window.dthPopupAnnouncement === "object") {
    gAnnouncementData = window.dthPopupAnnouncement;
  }
  if (gPopupAnnouncementControlsBound) return;
  gPopupAnnouncementControlsBound = true;

  const modal = document.getElementById("popupAnnouncementModal");
  if (modal) {
    modal.addEventListener("click", (event) => {
      if (event.target === modal) {
        closePopupAnnouncement();
      }
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.isComposing) return;
    const m = document.getElementById("popupAnnouncementModal");
    if (!m) return;
    const isVisible =
      m.style.display !== "none" &&
      (typeof window.getComputedStyle !== "function" || window.getComputedStyle(m).display !== "none");
    if (isVisible) {
      event.preventDefault();
      closePopupAnnouncement();
    }
  });
}

async function checkAndShowAnnouncement(options = {}) {
  if (gAnnouncementCheckPromise) return gAnnouncementCheckPromise;

  let settled = false;
  let checkPromise = null;
  checkPromise = (async () => {
    try {
      initPopupAnnouncementModalControls();
      const forceFetch = Boolean(options && options.forceFetch);
      let ann = !forceFetch && window.dthPopupAnnouncement && typeof window.dthPopupAnnouncement === "object"
        ? window.dthPopupAnnouncement
        : null;

      if (!ann) {
        const res = await fetch("/api/announcement", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        if (!data || !data.success) return;
        ann = data.data || data.announcement || data;
      }

      const modal = document.getElementById("popupAnnouncementModal");
      if (!ann || !ann.enabled || !String(ann.content || "").trim()) {
        if (modal) modal.style.display = "none";
        return;
      }

      gAnnouncementData = ann;

      const currentVersion = getAnnouncementVersionStamp(ann);
      const seenVersion = readSeenAnnouncementVersion();
      const sessionSeenVersion = readPopupSessionSeenStamp();
      if (
        currentVersion &&
        ((seenVersion && seenVersion === currentVersion) ||
          (sessionSeenVersion && sessionSeenVersion === currentVersion))
      ) {
        if (modal) modal.style.display = "none";
        return;
      }

      const titleEl = document.getElementById("announcementModalTitle");
      const contentEl = document.getElementById("announcementModalContent");

      if (modal && titleEl && contentEl) {
        const pillTagEl = modal.querySelector(".announcement-pill-tag");
        if (pillTagEl) {
          pillTagEl.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> BẢN TIN DTH';
        }
        const cleanedContent = String(ann.content || "")
          .split(/\r?\n/)
          .map((line) => line.trim())
          .join("\n")
          .trim();
        const nextTitle = ann.title || "🎉 THÔNG BÁO TỪ HỆ THỐNG";
        if (String(titleEl.textContent || "").trim() !== nextTitle.trim()) {
          titleEl.textContent = nextTitle;
        }
        if (String(contentEl.textContent || "").trim() !== cleanedContent) {
          contentEl.textContent = cleanedContent;
        }
        if (modal.style.display !== "flex") {
          modal.style.display = "flex";
        }
        persistPopupSessionSeenStamp(currentVersion);
      }
    } catch (err) {
      console.debug("[Announcement] Check error:", err);
    } finally {
      settled = true;
      if (checkPromise && gAnnouncementCheckPromise === checkPromise) {
        gAnnouncementCheckPromise = null;
      }
    }
  })();

  gAnnouncementCheckPromise = settled ? null : checkPromise;
  return checkPromise;
}

function closePopupAnnouncement() {
  const modal = document.getElementById("popupAnnouncementModal");
  if (modal) {
    modal.style.display = "none";
  }
  let activeAnn =
    gAnnouncementData ||
    (window.dthPopupAnnouncement && typeof window.dthPopupAnnouncement === "object"
      ? window.dthPopupAnnouncement
      : null);
  if (!activeAnn) {
    const titleEl = document.getElementById("announcementModalTitle");
    const contentEl = document.getElementById("announcementModalContent");
    activeAnn = {
      title: titleEl ? titleEl.textContent || "" : "",
      content: contentEl ? contentEl.textContent || "" : "",
      updated_at: "",
    };
  }
  const versionStamp = getAnnouncementVersionStamp(activeAnn);
  persistSeenAnnouncementVersion(versionStamp);
}

window.getAnnouncementVersionStamp = getAnnouncementVersionStamp;
window.checkAndShowAnnouncement = checkAndShowAnnouncement;
window.closePopupAnnouncement = closePopupAnnouncement;

function showHotlikeMaintenanceNotice(message) {
  const notice = document.getElementById("hotLikeMaintenanceNotice");
  const maintCard = document.getElementById("hotLikeMaintenanceCard");
  const options = document.querySelectorAll('input[name="hotLikeService"]');
  const button = document.getElementById("btnBuyHotlike");
  if (message && /chung\s*s[ưuứ]c|chungsuc/i.test(String(message))) {
    if (notice) {
      notice.textContent = "";
      notice.hidden = true;
    }
    if (maintCard) {
      maintCard.hidden = true;
      maintCard.classList.remove("is-maintenance-card");
    }
    return;
  }
  const cleanMsg =
    message && !/postlike|chungsuc|chung\s*s[ưuứ]c|followhot|https?:\/\//i.test(message)
      ? message
      : "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau.";
  if (notice) {
    notice.textContent = "";
    notice.hidden = true;
  }
  const hotlikeLayout = document.querySelector("#panel-hotlike .hotlike-layout");
  const hotlikeOrderCard = document.querySelector("#panel-hotlike .hotlike-order-card");
  const hotlikeStickyTop = document.querySelector("#panel-hotlike .dth-summary-tier-top");
  if (hotlikeLayout) {
    hotlikeLayout.classList.add("is-service-maintenance");
    hotlikeLayout.classList.remove("is-status-unknown");
  }
  [hotlikeOrderCard, hotlikeStickyTop].forEach((el) => {
    if (!el) return;
    el.hidden = true;
    el.setAttribute("inert", "");
    el.setAttribute("aria-hidden", "true");
  });
  if (maintCard) {
    maintCard.hidden = false;
    maintCard.classList.add("is-maintenance-card");
    maintCard.classList.remove("is-neutral");
    const titleEl = maintCard.querySelector(".hotlike-state-title");
    if (titleEl) titleEl.textContent = "Tăng Hot đang bảo trì";
    const msgEl = maintCard.querySelector(".dth-maint-card-msg");
    if (msgEl) msgEl.textContent = cleanMsg;
    const notifyBtn = maintCard.querySelector("[data-maint-service]");
    if (notifyBtn) {
      notifyBtn.hidden = false;
      notifyBtn.dataset.maintService = "hotlike";
      notifyBtn.dataset.serviceName = "Tăng Hot Liên Quân";
    }
  }
  options.forEach((option) => {
    option.dataset.maintenance = "true";
    option.dataset.maintenanceReason = cleanMsg;
    option.disabled = true;
    const label = option.closest(".hotlike-service-option");
    if (label) {
      label.classList.add("is-disabled");
      const availability = label.querySelector(".hotlike-service-availability");
      if (availability) availability.style.display = "none";
      if (!label.querySelector(".hotlike-maintenance-badge")) {
        const badge = document.createElement("span");
        badge.className = "badge-maintenance hotlike-maintenance-badge";
        badge.textContent = "Bảo trì";
        const titleRow = label.querySelector(".hotlike-service-title-row") || label.querySelector(".hotlike-service-option-content");
        titleRow?.append(badge);
      }
    }
  });
  if (button) {
    button.dataset.maintenance = "true";
    button.disabled = true;
  }
}

async function createHotlikeOrder() {
  if (isSubmittingOrder) return;
  const uidInput = document.getElementById("hotLikeUid");
  const quantityInput = document.getElementById("hotLikeQuantity");
  const selected = document.querySelector('input[name="hotLikeService"]:checked');
  const btn = document.getElementById("btnBuyHotlike");

  if ((btn && btn.dataset.maintenance === "true") || (selected && selected.dataset.maintenance === "true")) {
    showHotlikeMaintenanceNotice(
      (selected && selected.dataset.maintenanceReason) ||
        "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau."
    );
    return;
  }

  const uid = (uidInput ? uidInput.value : "").trim();
  const zaloInput = document.getElementById("hotLikeZalo");
  const serviceKey = selected ? selected.value : "fire";
  const quantity = Number(quantityInput ? quantityInput.value : 0);
  const minimum = selected ? Number(selected.dataset.minimum || 2000) : 2000;
  const isGift = Boolean(document.getElementById("hotlikeIsGift")?.checked);
  const senderName = (document.getElementById("hotlikeSenderName")?.value || "").trim();
  const wishMessage = (document.getElementById("hotlikeWishMessage")?.value || "").trim();

  if (!isGift && (!uid || uid.length < 4)) {
    const uidErr = "Vui lòng nhập đúng UID cần tăng hot.";
    setInputValidationState(uidInput, "invalid", uidErr);
    showToast(uidErr, "warning");
    uidInput?.focus();
    return;
  }
  const zaloCheck = validateRequiredZaloInput(zaloInput);
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;
  if (window.SmartTargetMemory && !isGift && uid) {
    window.SmartTargetMemory.remember("lq_uids", { value: uid, label: "" });
  }
  if (!Number.isSafeInteger(quantity) || quantity < minimum) {
    const qtyErr = `Số hot tối thiểu là ${minimum.toLocaleString("vi-VN")}.`;
    setInputValidationState(quantityInput, "invalid", qtyErr);
    showToast(qtyErr, "warning");
    quantityInput?.focus();
    return;
  }
  if (!ensurePrivacyConsentForOrder("hotlike")) return;

  isSubmittingOrder = true;
  const origHtml = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang tạo đơn...</span>';
  }

  const refCode = typeof getActiveAffiliateRefCode === "function" ? getActiveAffiliateRefCode() : "";
  const hotSnap =
    !isGift &&
    window._dthLastHotlikeUidCheck &&
    String(window._dthLastHotlikeUidCheck.uid || "") === uid &&
    window._dthLastHotlikeUidCheck.current_hot !== null &&
    window._dthLastHotlikeUidCheck.current_hot !== undefined
      ? Number(window._dthLastHotlikeUidCheck.current_hot)
      : null;

  const payload = {
    uid,
    zalo,
    service_key: serviceKey,
    quantity,
    is_gift: isGift,
    sender_name: senderName,
    wish_message: wishMessage,
    ...(hotSnap !== null && Number.isFinite(hotSnap)
      ? { start_count: hotSnap, initial_count: hotSnap, current_hot: hotSnap }
      : {}),
    ...(isGift ? collectGift3DOptions("hotlike") : {}),
    voucher_code: typeof getAppliedVoucherCode === "function" ? getAppliedVoucherCode("hotlike") : "",
    privacy_consent: hasStoredPrivacyConsent(),
    ...(refCode ? { ref_code: refCode } : {})
  };
  try {
    const retry = await getOrderRetryKey("hotlike", payload);
    const idempotencyKey = retry.key;
    const { res, data } = await safeFetchJson("/api/hotlike/create-order", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey
      },
      body: JSON.stringify({ ...payload, idempotency_key: idempotencyKey })
    });
    if (data.is_maintenance) {
      showHotlikeMaintenanceNotice(data.msg);
    }
    if (!res.ok || !data.success) {
      if (handleBackendZaloError(data, zaloInput)) {
        return;
      }
      throw new Error(data.error || data.msg || "Không thể tạo đơn Tăng Hot.");
    }
    if (typeof removeVoucherForScope === "function") removeVoucherForScope("hotlike", true);
    const responseOrder = data.order && typeof data.order === "object" ? data.order : data;
    if (typeof isVoucherPaidResponse === "function" && isVoucherPaidResponse(responseOrder, data)) {
      finishOrderRetry(retry);
      handleVoucherPaidOrderSuccess(responseOrder, data, false);
      return;
    }
    const orderId = responseOrder.order_id || responseOrder.order_code || data.order_id || data.order_code;
    const qrUrl = responseOrder.qr_url || data.qr_url;
    if (!orderId || !qrUrl) {
      throw new Error("Máy chủ chưa trả đủ thông tin thanh toán. Vui lòng thử lại.");
    }
    finishOrderRetry(retry);
    openPaymentModal({
      ...responseOrder,
      order_id: orderId,
      order_code: orderId,
      qr_url: qrUrl,
      voucher_code: responseOrder.voucher_code || data.voucher_code || "",
      voucher_discount: responseOrder.voucher_discount ?? data.voucher_discount ?? 0,
      voucher_initial_amount: responseOrder.voucher_initial_amount ?? data.voucher_initial_amount ?? 0,
      voucher_remaining_after: responseOrder.voucher_remaining_after ?? data.voucher_remaining_after ?? null,
      gift_url: responseOrder.gift_url || data.gift_url || "",
      gift_token: responseOrder.gift_token || data.gift_token || "",
      amount: responseOrder.amount ?? data.amount,
      content: responseOrder.content || data.content || orderId,
      expires_at: data.expires_at ?? responseOrder.expires_at,
      server_time: data.server_time ?? responseOrder.server_time,
      service_name: responseOrder.package_name || "Tăng Hot Liên Quân",
      reused: Boolean(data.reused),
      bank_name: responseOrder.bank_name || data.bank_name,
      account_number: responseOrder.account_number || responseOrder.account_no || data.account_no,
      account_name: responseOrder.account_name || data.account_name
    });
  } catch (err) {
    showToast((err && err.message) || "Không thể tạo đơn Tăng Hot.", "error");
  } finally {
    isSubmittingOrder = false;
    if (btn) {
      btn.disabled = btn.dataset.maintenance === "true";
      btn.innerHTML = btn.dataset.origVoucherBtnHtml || origHtml;
    }
    if (typeof renderVoucherSummaryRow === "function" && typeof getScopeSubtotal === "function") {
      renderVoucherSummaryRow("hotlike", getScopeSubtotal("hotlike"));
    }
  }
}

window.createHotlikeOrder = createHotlikeOrder;

// ==========================================
// 7. QUÀ TẶNG ẨN DANH, THIỆP 3D, PAY-FOR-ME & CONVERSION KIT
// ==========================================
function collectGift3DOptions(scope) {
  const s = String(scope || "locket").trim().toLowerCase();
  const themeVal = String(document.getElementById(`${s}GiftTheme`)?.value || "birthday").trim().toLowerCase();
  const musicEl = document.getElementById(`${s}GiftMusicBox`);
  const musicEnabled = musicEl ? Boolean(musicEl.checked) : true;
  const riddleQuestion = String(document.getElementById(`${s}GiftRiddleQ`)?.value || "").trim().slice(0, 200);
  const riddleAnswer = String(document.getElementById(`${s}GiftRiddleA`)?.value || "").trim().slice(0, 120);
  const rawUnlock = String(document.getElementById(`${s}GiftUnlockAt`)?.value || "").trim();
  let unlockAt = "";
  if (rawUnlock) {
    unlockAt = rawUnlock.length === 16 ? `${rawUnlock}:00+07:00` : `${rawUnlock}+07:00`;
  }
  return {
    card_theme: ["birthday", "confess", "apology", "bestie"].includes(themeVal) ? themeVal : "birthday",
    music_box_enabled: musicEnabled,
    ...(riddleQuestion ? { riddle_question: riddleQuestion } : {}),
    ...(riddleAnswer ? { riddle_answer: riddleAnswer } : {}),
    ...(unlockAt ? { unlock_at: unlockAt } : {}),
  };
}

function initPayForMeModalControls() {
  if (gPayForMeControlsBound) return;
  const toggleBtn = document.getElementById("btnTogglePayForMePanel");
  const formEl = document.getElementById("payModalPayForMeForm");
  const createBtn = document.getElementById("btnCreatePayForMeLink");
  const copyBtn = document.getElementById("btnCopyPfmUrl");
  if (!toggleBtn || !formEl || !createBtn) return;
  gPayForMeControlsBound = true;

  toggleBtn.addEventListener("click", () => {
    const isHidden = formEl.style.display === "none" || !formEl.style.display;
    formEl.style.display = isHidden ? "flex" : "none";
    toggleBtn.setAttribute("aria-expanded", isHidden ? "true" : "false");
    if (isHidden) {
      document.getElementById("pfmModalAliasInput")?.focus();
    }
  });

  copyBtn?.addEventListener("click", () => {
    const urlVal = document.getElementById("pfmModalUrlInput")?.value || "";
    if (urlVal) copyToClipboard(urlVal, "Đã sao chép link nhờ thanh toán hộ!");
  });

  createBtn.addEventListener("click", async () => {
    const orderCode = String(gCurrentOrderId || document.getElementById("payModalOrderId")?.textContent || "").trim();
    if (!orderCode || orderCode === "---") {
      showToast("Chưa xác định được mã đơn hàng hiện tại.", "warning");
      return;
    }
    const isCart = Boolean(
      (gCurrentOrder && (gCurrentOrder.is_cart_batch || gCurrentOrder.is_cart)) ||
      orderCode.toUpperCase().startsWith("CART")
    );
    const senderAlias = String(document.getElementById("pfmModalAliasInput")?.value || "").trim();
    const message = String(document.getElementById("pfmModalMessageInput")?.value || "").trim();
    const orderZalo =
      (gCurrentOrder && (gCurrentOrder.zalo || gCurrentOrder.phone)) ||
      (document.getElementById("cartZaloInput")?.value || "").trim() ||
      (document.getElementById("hotLikeZalo")?.value || "").trim() ||
      (document.getElementById("csZaloInput")?.value || "").trim() ||
      (document.getElementById("locketZaloInput")?.value || "").trim() ||
      (document.getElementById("mxhZaloInput")?.value || "").trim() ||
      (document.getElementById("premZaloInput")?.value || "").trim() ||
      (() => {
        try { return localStorage.getItem("dth_last_zalo") || ""; } catch (_) { return ""; }
      })();
    const orderToken = String((gCurrentOrder && (gCurrentOrder.token || gCurrentOrder.order_token)) || "").trim();

    const origHtml = createBtn.innerHTML;
    createBtn.disabled = true;
    createBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang tạo link...</span>';
    try {
      const { res, data } = await safeFetchJson("/api/pay-for-me/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order_code: orderCode,
          is_cart: isCart,
          sender_alias: senderAlias,
          message: message,
          zalo: String(orderZalo || "").trim(),
          token: orderToken,
        }),
      });
      if (!res.ok || !data || !data.ok) {
        throw new Error((data && (data.msg || data.error)) || "Không thể tạo link nhờ thanh toán hộ.");
      }
      const fullUrl = data.full_url || `${window.location.origin}${data.url || ""}`;
      const urlInp = document.getElementById("pfmModalUrlInput");
      const resRow = document.getElementById("pfmModalResultRow");
      if (urlInp) urlInp.value = fullUrl;
      if (resRow) resRow.style.display = "flex";
      copyToClipboard(fullUrl, "Đã tạo & sao chép link nhờ trả hộ!");
    } catch (err) {
      showToast(err?.message || "Không thể tạo link nhờ thanh toán hộ.", "error");
    } finally {
      createBtn.disabled = false;
      createBtn.innerHTML = origHtml;
    }
  });
}

function initStorefrontBoostKit() {
  if (gStorefrontBoostInited) return;
  const hc = window.DthSmartClipboard?.mount, ht = window.DthTrendingPackages?.mountAll;
  if (!hc && !ht) return;
  if (hc && !window.__dthClipM) { try { const e = document.getElementById("dthSmartClipboardMount"); if (e) { hc(e); window.__dthClipM = 1; } } catch (_) {} }
  const defer = !canPersistPassiveStorage() && isLandingStep1();
  if (ht && !defer) { try { const e = document.getElementById("dthBundlesShowcaseMount"); if (e) ht({ bundlesContainer: e }); gStorefrontBoostInited = true; } catch (_) {} }
  else if (!ht) gStorefrontBoostInited = true;
}
window.initStorefrontBoostKit = initStorefrontBoostKit;

function normalizeBrandDisplayName(rawName) {
  const base = String(rawName || "").trim().replace(/\.+$/, "").trim();
  if (!base) return "DTHub";
  const low = base.toLowerCase();
  if (
    low === "dthub" ||
    low === "dth206" ||
    low.startsWith("dth portal") ||
    low.startsWith("dth services") ||
    low.startsWith("dth206")
  ) {
    return "DTHub";
  }
  return base;
}

window.normalizeBrandDisplayName = normalizeBrandDisplayName;

window.addEventListener("load", () => {
  try {
    document.querySelectorAll(".dthub-brand-wordmark").forEach((el) => {
      const dot = el.querySelector(".dthub-brand-wordmark-dot");
      if (!dot) return;
      const host = dot.parentElement || el;
      const firstNode = host.firstChild;
      if (firstNode && firstNode.nodeType === Node.TEXT_NODE) {
        firstNode.textContent = normalizeBrandDisplayName(firstNode.textContent);
      }
    });
  } catch (_) {}
  try { initStorefrontBoostKit(); } catch (_) {}
});
window.openPaymentModal = openPaymentModal;

function toggleGiftFields(scope) {
  const scopeConfig = {
    hotlike: {
      checkboxId: "hotlikeIsGift",
      fieldsId: "hotlikeGiftFields"
    },
    chungsuc: {
      checkboxId: "hotlikeIsGift",
      fieldsId: "hotlikeGiftFields"
    },
    locket: {
      checkboxId: "locketIsGift",
      fieldsId: "locketGiftFields",
      hintId: "locketGiftTargetHint",
      targetId: "locketUserInput"
    },
    mxh: {
      checkboxId: "mxhIsGift",
      fieldsId: "mxhGiftFields",
      hintId: "mxhGiftTargetHint",
      targetId: "mxhLinkInput"
    }
  };
  const cfg = scopeConfig[scope] || scopeConfig.locket;
  const checkbox = document.getElementById(cfg.checkboxId);
  const isChecked = Boolean(checkbox && checkbox.checked);
  const fields = document.getElementById(cfg.fieldsId);
  if (fields) {
    fields.style.display = isChecked ? "flex" : "none";
  }
  if (cfg.hintId) {
    const hint = document.getElementById(cfg.hintId);
    if (hint) {
      hint.style.display = isChecked ? "block" : "none";
    }
  }
  if (cfg.targetId) {
    const targetInput = document.getElementById(cfg.targetId);
    if (targetInput) {
      if (isChecked) {
        targetInput.removeAttribute("required");
      } else {
        targetInput.setAttribute("required", "required");
      }
      const group = targetInput.closest(".form-group");
      const reqStar = group ? group.querySelector("label .req") : null;
      if (reqStar) reqStar.style.display = isChecked ? "none" : "";
    }
  }
  if (scope === "locket") {
    const sumTarget = document.getElementById("locketSummaryTarget");
    if (sumTarget) {
      if (isChecked) {
        sumTarget.textContent = "Người nhận tự nhập (Quà tặng)";
      } else if (sumTarget.textContent.includes("Quà tặng")) {
        const val = (document.getElementById("locketUserInput")?.value || "").trim();
        sumTarget.textContent = val || "Chưa kiểm tra";
      }
    }
  }
}

// Read-only pricing quote state is never persisted. Targets are sent so that the quote
// applies the same validation as checkout; the server neither stores nor logs them.
let gCartQuote = null, gCartQuoteInFlight = null, gCartQuoteError = null;
let gCartQuoteSeq = 0, isCartQuoteCheckingOut = false;
let gCartBundleOffersCache = null, gCartBundleOffersFlight = null;
function getCartBundleOffers() {
  if (gCartBundleOffersCache && Date.now() - gCartBundleOffersCache.ts < 60000) return Promise.resolve(gCartBundleOffersCache.data);
  if (!gCartBundleOffersFlight) {
    gCartBundleOffersFlight = fetch("/api/public/bundle-offers", {cache:"no-store"}).then(r => {
      if (!r.ok) throw new Error("bundle_offers_unavailable");
      return r.json();
    }).then(data => {gCartBundleOffersCache = {data, ts:Date.now()}; return data;}).finally(() => {gCartBundleOffersFlight = null;});
  }
  return gCartBundleOffersFlight;
}
const CART_QUOTE_TTL_MS = 45000;
function cartPricingPhone() {
  const phone = validateVnZaloValue(document.getElementById("cartZaloInput")?.value || "");
  return hasStoredPrivacyConsent() && phone.ok ? phone.normalized : "";
}
function cartQuoteKey(items, phone = cartPricingPhone()) {
  return JSON.stringify([items, phone]);
}
function cartQuoteRows(items) {
  const keys=["service_type","package_id","package_type","service_id","service_key","platform","hotlike_type","quantity","custom_packs","is_gift",
    "target","uid","username","target_user","link","code","invite_code","email","account"];
  return items.map(item => Object.fromEntries(keys.filter(key => ["string","number","boolean"].includes(typeof item[key])).map(key => [key,item[key]])));
}
function getCurrentCartQuote(items) {
  return gCartQuote?.key === cartQuoteKey(items) ? gCartQuote : null;
}
function invalidateCartQuote() {
  gCartQuoteSeq++;
  gCartQuote = null; gCartQuoteError = null; gCartQuoteInFlight = null;
}
function sameCartAmounts(a,b) {
  return Boolean(a && b && a.rows.length===b.rows.length && a.rows.every((row,i)=>row.eligible===b.rows[i].eligible && row.amount===b.rows[i].amount));
}
async function ensureFreshCartQuote({force=false}={}) {
  const items=getCartItems(), phone=cartPricingPhone(), key=cartQuoteKey(items, phone);
  if (!items.length) return null;
  if (gCartQuoteInFlight?.key===key) return gCartQuoteInFlight.promise;
  if (!force && gCartQuote?.key===key && Date.now()-gCartQuote.ts<CART_QUOTE_TTL_MS) return gCartQuote;
  const seq=++gCartQuoteSeq;
  gCartQuoteError=null;
  let ctrl=typeof AbortController==="function"?new AbortController():null;
  const timer=setTimeout(()=>ctrl?.abort(),8000);
  const promise=(async()=>{
    try {
      const response=await fetch("/api/cart/quote",{
        method:"POST", credentials:"same-origin", cache:"no-store", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({items:cartQuoteRows(items), ...(phone?{zalo:phone}:{})}), ...(ctrl?{signal:ctrl.signal}:{})
      });
      const data=await response.json();
      if (!response.ok || data.ok!==true || !Array.isArray(data.items) || data.items.length!==items.length) throw new Error("quote_unavailable");
      const rows=items.map((item,index)=>{
        const row=data.items.find(r=>r.index===index);
        if (!row || typeof row.eligible!=="boolean" || (row.eligible && (!Number.isSafeInteger(row.amount)||row.amount<=0))) throw new Error("invalid_quote");
        return {eligible:row.eligible, amount:row.eligible?row.amount:null, reason:String(row.reason||"Gói hiện không khả dụng."), badTarget:row.code==="INVALID_TARGET"};
      });
      const ok=rows.every(row=>row.eligible), total=ok?rows.reduce((sum,row)=>sum+row.amount,0):null;
      if (total!==data.total_amount) throw new Error("invalid_quote_total");
      if (seq!==gCartQuoteSeq || key!==cartQuoteKey(getCartItems())) return null;
      gCartQuote={key,rows,total,ts:Date.now(),ok};
      return gCartQuote;
    } catch (_) {
      if (seq===gCartQuoteSeq && key===cartQuoteKey(getCartItems())) { gCartQuote=null; gCartQuoteError=key; }
      return null;
    } finally {
      clearTimeout(timer);
      if (gCartQuoteInFlight?.seq===seq) gCartQuoteInFlight=null;
      if (seq===gCartQuoteSeq && isCartModalOpen()) renderCartModalBody();
    }
  })();
  gCartQuoteInFlight={key,seq,promise};
  return promise;
}
function getCartItems() {
  try {
    const parsed = JSON.parse(localStorage.getItem(DTH_CART_STORAGE_KEY) || "[]");
    return Array.isArray(parsed) ? parsed.slice(0, DTH_CART_MAX_ITEMS) : [];
  } catch (e) {
    return [];
  }
}

function saveCartItems(items) {
  invalidateCartQuote();
  try {
    const clipped = Array.isArray(items) ? items.slice(0, DTH_CART_MAX_ITEMS) : [];
    localStorage.setItem(DTH_CART_STORAGE_KEY, JSON.stringify(clipped));
  } catch (e) {}
  renderCartBadge();
}

function renderCartBadge() {
  const items = getCartItems();
  const countStr = String(items.length);
  const badge = document.getElementById("floatingCartBadge");
  const countEl = document.getElementById("cartModalCount");
  const headerBadge = document.getElementById("headerCartBadge");
  const mobileBadge = document.getElementById("mobileCartBadge");
  if (badge) badge.textContent = countStr;
  if (countEl) countEl.textContent = countStr;
  if (headerBadge) {
    headerBadge.textContent = countStr;
    headerBadge.hidden = items.length <= 0;
    headerBadge.style.display = items.length <= 0 ? "none" : "";
    // The badge and the "n/10" counter are visual only; the button gets one spoken name.
    const headerCartBtn = document.getElementById("headerCartBtn");
    if (headerCartBtn) headerCartBtn.setAttribute("aria-label", `Giỏ hàng (${items.length} trên ${DTH_CART_MAX_ITEMS} sản phẩm)`);
  }
  if (mobileBadge) {
    mobileBadge.textContent = countStr;
    mobileBadge.hidden = items.length <= 0;
    mobileBadge.style.display = items.length <= 0 ? "none" : "";
  }
}

function computeHotlikeCartEstimate(serviceRadio, quantity) {
  try {
    const priceTiers = serviceRadio ? JSON.parse(serviceRadio.dataset.priceTiers || "[]") : [];
    if (!priceTiers.length) return 0;
    const upperTier = priceTiers.find(tier => quantity <= tier.quantity);
    let price = 0;
    if (!upperTier) {
      const lastTier = priceTiers[priceTiers.length - 1];
      price = Math.ceil(
        lastTier.sale_total_price +
          ((quantity - lastTier.quantity) * lastTier.sale_price_per_thousand) / 1000
      );
    } else if (quantity === upperTier.quantity) {
      price = upperTier.sale_total_price;
    } else {
      const upperIndex = priceTiers.indexOf(upperTier);
      const lowerTier = priceTiers[upperIndex - 1];
      price = lowerTier
        ? Math.ceil(
            lowerTier.sale_total_price +
              ((quantity - lowerTier.quantity) *
                (upperTier.sale_total_price - lowerTier.sale_total_price)) /
                (upperTier.quantity - lowerTier.quantity)
          )
        : Math.ceil((quantity * upperTier.sale_price_per_thousand) / 1000);
    }
    if (window.gHotlikeVipDiscountPct > 0) {
      price = Math.max(1000, Math.ceil((price * (100 - window.gHotlikeVipDiscountPct)) / 100));
    }
    return Number.isFinite(price) ? price : 0;
  } catch (e) {
    return 0;
  }
}

function isNonGiftLocketCartItem(item) {
  return Boolean(
    item &&
    String(item.service_type || "").trim().toLowerCase() === "locket" &&
    !item.is_gift
  );
}

function getLocketCartItemTarget(item) {
  if (!item || typeof item !== "object") return "";
  const candidates = [item.username, item.target, item.uid];
  for (const raw of candidates) {
    const norm = normalizeLocketTarget(raw);
    if (norm) return norm;
  }
  return "";
}

function getLocketCartItemPkgType(item) {
  if (!item || typeof item !== "object") return "with_dns";
  const explicit = String(item.package_type || item.package_id || "").trim().toLowerCase();
  if (explicit) return explicit;
  const label = String(item.title || item.package_name || "").toLowerCase();
  if (label.includes("không giữ") || label.includes("no_dns") || label.includes("no dns")) {
    return "no_dns";
  }
  return "with_dns";
}

function getLocketCartPkgRank(pkgType) {
  const pk = String(pkgType || "").trim().toLowerCase();
  if (pk === "with_dns") return 2;
  if (pk === "no_dns") return 1;
  return 0;
}

function findDuplicateLocketCartGroups(items) {
  const groups = new Map();
  (Array.isArray(items) ? items : []).forEach((it, idx) => {
    if (!isNonGiftLocketCartItem(it)) return;
    const normTarget = getLocketCartItemTarget(it);
    if (!normTarget) return;
    if (!groups.has(normTarget)) groups.set(normTarget, []);
    groups.get(normTarget).push(idx);
  });
  const dupLocketUsers = new Set();
  const duplicateIndices = new Set();
  groups.forEach((indices, target) => {
    if (indices.length > 1) {
      dupLocketUsers.add(target);
      indices.forEach((i) => duplicateIndices.add(i));
    }
  });
  return { dupLocketUsers, duplicateIndices, groups };
}

function dedupeLocketCartItems(items) {
  const src = Array.isArray(items) ? items : [];
  const { groups } = findDuplicateLocketCartGroups(src);
  const keepIndexByTarget = new Map();
  const mergedTargets = [];
  groups.forEach((indices, target) => {
    if (indices.length <= 1) {
      keepIndexByTarget.set(target, indices[0]);
      return;
    }
    mergedTargets.push(target);
    let bestIdx = indices[0];
    for (let k = 1; k < indices.length; k++) {
      const curIdx = indices[k];
      const bestItem = src[bestIdx];
      const curItem = src[curIdx];
      const bestRank = getLocketCartPkgRank(getLocketCartItemPkgType(bestItem));
      const curRank = getLocketCartPkgRank(getLocketCartItemPkgType(curItem));
      if (curRank > bestRank) {
        bestIdx = curIdx;
      } else if (curRank === bestRank) {
        const bestAmt = Number(bestItem?.amount || bestItem?.price || 0);
        const curAmt = Number(curItem?.amount || curItem?.price || 0);
        if (curAmt > bestAmt) {
          bestIdx = curIdx;
        } else if (curAmt === bestAmt) {
          const bestTs = Number(bestItem?.updated_at || 0);
          const curTs = Number(curItem?.updated_at || 0);
          if (curTs > bestTs || (curTs === bestTs && curIdx > bestIdx)) {
            bestIdx = curIdx;
          }
        }
      }
    }
    keepIndexByTarget.set(target, bestIdx);
  });

  const deduped = [];
  let removedCount = 0;
  src.forEach((it, idx) => {
    if (isNonGiftLocketCartItem(it)) {
      const target = getLocketCartItemTarget(it);
      if (target && keepIndexByTarget.has(target) && keepIndexByTarget.get(target) !== idx) {
        removedCount += 1;
        return;
      }
    }
    deduped.push(it);
  });
  return { items: deduped, removedCount, mergedTargets };
}

function mergeDuplicateLocketCartItems() {
  const current = getCartItems();
  const { items: deduped, removedCount, mergedTargets } = dedupeLocketCartItems(current);
  if (removedCount <= 0) {
    renderCartModalBody();
    return 0;
  }
  window._dthCartItemErrors = {};
  saveCartItems(deduped);
  renderCartModalBody();
  const targetLabel = mergedTargets.length ? ` (@${mergedTargets.join(", @")})` : "";
  showToast(`Đã tự động gộp bỏ ${removedCount} mục Locket trùng${targetLabel} — giữ lại gói cao nhất/mới nhất!`, "success");
  return removedCount;
}

function highlightCartItemRow(idx) {
  openCartModal();
  const focusRow = (scheduleClear) => {
    const row = document.querySelector(`#cartItemsList .dth-cart-item[data-cart-idx="${idx}"]`);
    if (!row) return;
    row.setAttribute("tabindex", "-1");
    row.classList.add("is-cart-highlight");
    row.style.outline = "2px solid var(--border-tint-gold, #E0AC06)";
    row.style.background = "var(--bg-tint-gold, rgba(250, 193, 10, 0.16))";
    row.style.transition = "background 0.3s ease, outline 0.3s ease";
    try {
      if (typeof row.scrollIntoView === "function") {
        row.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
      if (typeof row.focus === "function") {
        row.focus({ preventScroll: true });
      }
    } catch (_) {
      try { if (typeof row.focus === "function") row.focus(); } catch (__) {}
    }
    if (scheduleClear) {
      if (row._dthHighlightTimer) {
        window.clearTimeout(row._dthHighlightTimer);
      }
      row._dthHighlightTimer = window.setTimeout(() => {
        if (!row.isConnected) return;
        row.classList.remove("is-cart-highlight");
        row.style.outline = "";
        row.style.background = "";
        row._dthHighlightTimer = null;
      }, 2800);
    }
  };
  focusRow(true);
  if (typeof window.requestAnimationFrame === "function") {
    window.requestAnimationFrame(() => focusRow(false));
  }
}

function getCartDuplicateKey(item) {
  if (!item || item.is_gift) return "";
  const type = String(item.service_type || "");
  if (!["mxh", "hotlike", "premium", "chungsuc"].includes(type)) return "";
  const rawTarget = String(item.link || item.uid || item.target || "").trim();
  if (!rawTarget) return "";
  let target = rawTarget.replace(/^@/, "").toLowerCase();
  try {
    const url = new URL(rawTarget);
    if (["http:", "https:"].includes(url.protocol)) {
      url.hash = "";
      target = url.hostname.toLowerCase() + url.pathname.replace(/\/+$/, "") + url.search;
    }
  } catch (_) {}
  const service = type === "premium" ? `${item.platform}:${item.package_id}` :
    String(item.service_id || item.service_key || item.package_id || "");
  return `${type}:${service}:${target}`;
}

function findDuplicateCartRows(items) {
  const seen = new Map(), dup = new Set();
  for (let i = 0; i < items.length; i++) {
    const key = getCartDuplicateKey(items[i]);
    if (!key) continue;
    if (seen.has(key)) { dup.add(seen.get(key)); dup.add(i); }
    else seen.set(key, i);
  }
  return dup;
}

function getEditableCartQuantity(item) {
  if (item.service_type === "mxh" && !item.comments) {
    const svc = gMxhServices.find(svc => String(svc.service_id) === String(item.service_id));
    if (!svc || isMxhServiceMaintenance(svc) || isCommentService(svc)) return null;
    const min = Math.max(1, Number(svc.min || svc.min_qty || 100));
    const max = Math.max(min, Number(svc.max || svc.max_qty || 1000000));
    if (!Number.isSafeInteger(min) || !Number.isSafeInteger(max) || min === max || svc.is_fixed_qty || svc.is_fixed) return null;
    return {
      min, max, title: svc.name || "Dịch vụ MXH",
      price: (quantity) => {
        const base = roundMxhUnitPrice(svc.price_per_unit || svc.unit_price || 0.05) || 0.05;
        const rate = svc.has_sale && svc.sale_price ? roundMxhUnitPrice(svc.sale_price) || base : base;
        const preVip = Math.max(1000, Math.round(quantity * rate));
        return applyVipDiscountVnd(preVip, Number(window.gMxhVipDiscountPct) || 0, 1000, 1000);
      }
    };
  }
  if (item.service_type === "hotlike") {
    const svc = Array.from(document.querySelectorAll('input[name="hotLikeService"]')).find(el => String(el.value) === String(item.service_key));
    if (!svc || svc.disabled || svc.dataset.maintenance === "true" || svc.dataset.fixed === "true") return null;
    const min = Number(svc.dataset.minimum || 2000);
    const max = Number(document.getElementById("hotLikeQuantity")?.max || 10000000);
    return { min, max, title: svc.dataset.name || "Tăng Hot Liên Quân", price: qty => computeHotlikeCartEstimate(svc, qty) };
  }
  return null;
}

function updateCartQuantity(itemId, rawQuantity) {
  const items = getCartItems();
  const idx = items.findIndex(item => item.id === itemId);
  if (idx < 0) return false;
  const item = items[idx], editable = getEditableCartQuantity(item);
  const quantity = parsePositiveWholeNumber(rawQuantity);
  if (!editable || quantity === null || quantity < editable.min || quantity > editable.max) {
    showToast(editable ? `Số lượng phải là số nguyên từ ${editable.min.toLocaleString("vi-VN")} đến ${editable.max.toLocaleString("vi-VN")}.` : "Không thể sửa số lượng gói này.", "error");
    return false;
  }
  const price = editable.price(quantity);
  if (!(Number.isFinite(price) && price > 0)) {
    showToast("Chưa tính được giá mới. Hãy thử lại.", "error");
    return false;
  }
  item.quantity = quantity; item.raw_amount = price; item.amount = price;
  item.title = `${editable.title} (${quantity.toLocaleString("vi-VN")}${item.service_type === "hotlike" ? " like" : ""})`;
  saveCartItems(items);
  window._dthCartItemErrors = {};
  renderCartModalBody();
  return true;
}

// Quantity being edited in the cart. It is saved 400 ms after the last change; until then the
// checkout button stays off, so nobody pays for a quantity that differs from the one on screen.
const CART_QTY_SAVE_DELAY_MS = 400;
let gCartQtyDraft = null, gCartQtyTimer = 0, gCartQtyRendering = false;

function queueCartQuantity(itemId, value, { final = false } = {}) {
  gCartQtyDraft = { id: itemId, value: String(value), final };
  clearTimeout(gCartQtyTimer);
  gCartQtyTimer = setTimeout(commitCartQuantity, CART_QTY_SAVE_DELAY_MS);
  const checkoutBtn = document.getElementById("btnCheckoutCartBatch");
  if (checkoutBtn) { checkoutBtn.disabled = true; checkoutBtn.setAttribute("aria-disabled", "true"); }
}

function commitCartQuantity() {
  const draft = gCartQtyDraft;
  if (!draft) return true;
  clearTimeout(gCartQtyTimer);
  const item = getCartItems().find(row => row.id === draft.id);
  const editable = item && getEditableCartQuantity(item);
  const quantity = parsePositiveWholeNumber(draft.value);
  const valid = Boolean(editable) && quantity !== null && quantity >= editable.min && quantity <= editable.max;
  // Still typing ("2" on the way to "2500"): wait until the field is left before complaining.
  if (editable && !valid && !draft.final) return false;
  gCartQtyDraft = null;
  if (!(valid && quantity === Number(item.quantity)) && updateCartQuantity(draft.id, draft.value)) return true;
  renderCartModalBody(); // unchanged, or refused: show the saved quantity again
  return valid;
}

function buildCartQuantityStepper(item, editable) {
  const draft = gCartQtyDraft?.id === item.id ? gCartQtyDraft.value : null;
  const edit = document.createElement("div");
  edit.className = "dth-cart-qty"; edit.dataset.qtyItem = item.id;
  const input = document.createElement("input");
  input.type = "number"; input.inputMode = "numeric"; input.step = "1"; input.min = String(editable.min); input.max = String(editable.max);
  input.value = draft ?? String(item.quantity || editable.min);
  input.className = "form-input dth-cart-qty__input"; input.dataset.qtyControl = "input";
  input.setAttribute("aria-label", "Số lượng " + item.title);
  const step = (text, name, label, delta) => {
    const button = document.createElement("button");
    button.type = "button"; button.className = "dth-cart-qty__step"; button.dataset.qtyControl = name;
    button.textContent = text; button.setAttribute("aria-label", label);
    button.addEventListener("click", () => {
      const from = parsePositiveWholeNumber(input.value) ?? Number(item.quantity);
      input.value = String(Math.min(editable.max, Math.max(editable.min, from + delta)));
      syncSteps();
      queueCartQuantity(item.id, input.value, { final: true });
    });
    return button;
  };
  const minus = step("−", "minus", "Giảm số lượng", -1), plus = step("+", "plus", "Tăng số lượng", 1);
  const syncSteps = () => {
    minus.disabled = Number(input.value) <= editable.min;
    plus.disabled = Number(input.value) >= editable.max;
  };
  syncSteps();
  input.addEventListener("input", () => { syncSteps(); queueCartQuantity(item.id, input.value); });
  input.addEventListener("change", () => {
    if (!gCartQtyRendering && gCartQtyDraft) queueCartQuantity(item.id, input.value, { final: true });
  });
  edit.append(minus, input, plus);
  return edit;
}

// Mirrors _is_facebook_post_package() and _facebook_url_points_at_post() in utils.py.
function isFacebookPostPackage(service) {
  const fold = (v) => String(v || "").toLowerCase().replace(/đ/g, "d").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  if (fold(`${service?.category || ""} ${service?.name || ""}`).includes("thang")) return false;
  if (["like", "comment", "share"].includes(String(service?.action || "").trim().toLowerCase())) return true;
  return /like bai viet|binh luan|share/.test(fold(service?.category));
}

function isFacebookPostTarget(target) {
  if (!/^https?:\/\//i.test(target)) return /^[0-9]{5,25}$/.test(target); // a bare name is a profile
  let url;
  try { url = new URL(target); } catch (_) { return false; }
  if (["fb.watch", "fb.me"].includes(url.hostname.toLowerCase())) return true;
  if (["fbid", "story_fbid", "v", "post_id", "multi_permalinks", "set"].some((k) => url.searchParams.get(k))) return true;
  const postWords = ["posts", "videos", "video", "photos", "photo", "reel", "reels", "permalink", "share", "story", "stories", "live_videos"];
  return url.pathname.split("/").filter(Boolean).slice(0, -1).some((seg) => postWords.includes(seg.toLowerCase()));
}

function rejectCartTarget(input, message) {
  setInputValidationState(input, false, message);
  showToast(message, "error");
  input?.focus();
}

function addToCart(type) {
  const items = getCartItems();
  const cartTypeZaloMap = {
    hotlike: "hotLikeZalo",
    chungsuc: "csZaloInput",
    locket: "locketZaloInput",
    mxh: "mxhZaloInput",
    premium: "premZaloInput",
  };
  const formZaloId = cartTypeZaloMap[type];
  const formZaloEl = formZaloId ? document.getElementById(formZaloId) : null;
  // Checked after the target of each service, so a wrong target is reported first.
  const zaloIsValid = () => !formZaloEl || validateRequiredZaloInput(formZaloEl).ok;

  let newItem = null;
  if (type === "hotlike") {
    const uidInput = document.getElementById("hotLikeUid");
    const uid = (uidInput?.value || "").replace(/\s+/g, "");
    const quantity = Number(document.getElementById("hotLikeQuantity")?.value || 0);
    const selected = document.querySelector('input[name="hotLikeService"]:checked');
    const minimum = selected ? Number(selected.dataset.minimum || 2000) : 2000;
    const isGift = Boolean(document.getElementById("hotlikeIsGift")?.checked);
    const senderName = (document.getElementById("hotlikeSenderName")?.value || "").trim();
    const wishMessage = (document.getElementById("hotlikeWishMessage")?.value || "").trim();

    if (!selected || selected.dataset.maintenance === "true") {
      showToast("Dịch vụ Tăng Hot hiện không khả dụng để thêm vào giỏ.", "error");
      return;
    }
    if ((uid || !isGift) && !/^\d{5,25}$/.test(uid)) {
      rejectCartTarget(uidInput, "UID Liên Quân phải gồm 5–25 chữ số.");
      return;
    }
    if (!Number.isSafeInteger(quantity) || quantity < minimum) {
      showToast(`Số hot tối thiểu là ${minimum.toLocaleString("vi-VN")}.`, "error");
      return;
    }
    const price = computeHotlikeCartEstimate(selected, quantity);
    const hotSnapCart =
      !isGift &&
      window._dthLastHotlikeUidCheck &&
      String(window._dthLastHotlikeUidCheck.uid || "") === uid &&
      window._dthLastHotlikeUidCheck.current_hot !== null &&
      window._dthLastHotlikeUidCheck.current_hot !== undefined
        ? Number(window._dthLastHotlikeUidCheck.current_hot)
        : null;
    newItem = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      service_type: "hotlike",
      title: `${selected.dataset.name || "Tăng Hot Liên Quân"} (${quantity.toLocaleString("vi-VN")} like)`,
      target: uid || (isGift ? "Người nhận nhập sau" : ""),
      uid: uid,
      service_key: selected.value,
      quantity: quantity,
      raw_amount: price,
      amount: price,
      is_gift: isGift,
      sender_name: senderName,
      wish_message: wishMessage,
      ...(hotSnapCart !== null && Number.isFinite(hotSnapCart)
        ? { start_count: hotSnapCart, initial_count: hotSnapCart, current_hot: hotSnapCart }
        : {}),
      ...(isGift ? collectGift3DOptions("hotlike") : {})
    };
  } else if (type === "chungsuc") {
    const rawCode = (document.getElementById("csCodeInput")?.value || "").trim();
    const cleanCode = typeof extractInviteCode === "function" ? extractInviteCode(rawCode) : rawCode;
    if (!cleanCode || cleanCode.length < 4) {
      rejectCartTarget(document.getElementById("csCodeInput"), "Vui lòng nhập đúng mã mời hoặc link Chung Sức trước khi thêm vào giỏ.");
      return;
    }
    const pkgKey = (typeof gSelectedCsPkg === "string" && gSelectedCsPkg) ? gSelectedCsPkg : "full_3_ruong";
    const pkg = (typeof gChungSucPackages === "object" && gChungSucPackages) ? gChungSucPackages[pkgKey] : null;
    let customPacks = 4;
    let estPrice = pkg ? Number(pkg.price || 20000) : 20000;
    let pkgTitle = pkg ? (pkg.name || "Chung Sức Liên Quân") : "Chung Sức Liên Quân";
    if (pkgKey === "goi_tuy_chon") {
      customPacks = Math.max(4, parseInt(document.getElementById("csCustomQty")?.value || "4", 10) || 4);
      const pPerPack = pkg ? Number(pkg.price_per_pack || 2222) : 2222;
      estPrice = Math.round((customPacks * pPerPack) / 1000) * 1000;
      pkgTitle = `Chung Sức Tùy Chọn (${customPacks} gói)`;
    }
    const csFinalAmount = Number.isFinite(estPrice) && estPrice > 0 ? estPrice : 20000;
    newItem = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      service_type: "chungsuc",
      title: pkgTitle,
      target: cleanCode,
      code: cleanCode,
      invite_code: rawCode,
      package_id: pkgKey,
      custom_packs: pkgKey === "goi_tuy_chon" ? customPacks : undefined,
      quantity: pkgKey === "goi_tuy_chon" ? customPacks : 1,
      raw_amount: csFinalAmount,
      amount: csFinalAmount
    };
  } else if (type === "premium") {
    const plat = typeof gSelectedPremPlatform === "string" ? gSelectedPremPlatform : "";
    const pkgId = typeof gSelectedPremPkg === "string" ? gSelectedPremPkg : "";
    const svc = (typeof gPremiumServices === "object" && gPremiumServices && plat) ? gPremiumServices[plat] : null;
    const pkg = svc && svc.packages && pkgId ? svc.packages[pkgId] : null;
    if (!plat || !svc || !pkgId || !pkg) {
      showToast("Vui lòng chọn dịch vụ và gói Chợ Premium trước khi thêm vào giỏ.", "error");
      return;
    }
    const targetInput = document.getElementById("premTargetInput") || document.getElementById("cartTargetInput");
    const target = (targetInput ? targetInput.value : "").trim();
    if (isSelectedPremiumOutOfStock()) { showToast("Gói hiện đã hết hàng.", "warning"); return; }
    if (!validatePremiumTarget(target, svc)) {
      setInputValidationState(targetInput, false, "Vui lòng nhập email hoặc tài khoản hợp lệ theo yêu cầu của gói.");
      showToast("Vui lòng nhập tài khoản / Email nhận gói Premium hợp lệ trước khi thêm vào giỏ.", "error");
      targetInput?.focus();
      return;
    }
    const pkgPrice = Number(pkg.price || 0);
    const premFinalAmount = Number.isFinite(pkgPrice) ? pkgPrice : 0;
    newItem = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      service_type: "premium",
      title: `${svc.name || plat} - ${pkg.name || pkgId}`,
      target: target,
      platform: plat,
      package_id: pkgId,
      quantity: 1,
      raw_amount: premFinalAmount,
      amount: premFinalAmount
    };
  } else if (type === "locket") {
    const rawUser = (document.getElementById("locketUserInput")?.value || "").trim();
    const cleanUser = cleanLocketUser(rawUser);
    const normTarget = normalizeLocketTarget(rawUser);
    const isGift = Boolean(document.getElementById("locketIsGift")?.checked);
    const senderName = (document.getElementById("locketSenderName")?.value || "").trim();
    const wishMessage = (document.getElementById("locketWishMessage")?.value || "").trim();
    if (!isGift && !normTarget) {
      rejectCartTarget(document.getElementById("locketUserInput"), "Vui lòng nhập Username hoặc Link Locket hợp lệ trước khi thêm vào giỏ.");
      return;
    }
    if (!isGift && !hasVerifiedLocketProfile(gLocketUser, rawUser)) {
      showToast("Vui lòng kiểm tra và xác minh tài khoản Locket trước khi thêm vào giỏ.", "warning");
      document.getElementById("locketUserInput")?.focus();
      return;
    }
    const activeCard = document.querySelector(".locket-pkg-item.active");
    const activeCardPkg = String(activeCard?.dataset?.pkg || "").trim().toLowerCase();
    const selectedVarPkg = String(gLocketSelectedPkg || "").trim().toLowerCase();
    const normPkg = (activeCardPkg && (!selectedVarPkg || (selectedVarPkg === "with_dns" && activeCardPkg !== "with_dns")))
      ? activeCardPkg
      : (selectedVarPkg || activeCardPkg || "with_dns");
    const matchedCard = (activeCard && activeCardPkg === normPkg)
      ? activeCard
      : (document.querySelector(`.locket-pkg-item[data-pkg="${normPkg}"]`) || (activeCard && !activeCardPkg ? activeCard : null));
    const pkgName = matchedCard?.dataset?.name || (normPkg === "with_dns" ? "Giữ Gold (Vĩnh Viễn)" : "Không Giữ Gold");
    const rawCardPrice = Number(matchedCard?.dataset?.price);
    const finalPkgPrice = Number.isFinite(rawCardPrice) && rawCardPrice > 0
      ? rawCardPrice
      : (normPkg === "with_dns" ? 30000 : 10000);
    const checkedMatchesTarget = Boolean(
      gLocketUser && normTarget && normalizeLocketTarget(gLocketUser.username || "") === normTarget
    );

    if (!zaloIsValid()) return;
    if (!isGift && normTarget) {
      const matchingIndices = [];
      items.forEach((it, i) => {
        if (isNonGiftLocketCartItem(it) && getLocketCartItemTarget(it) === normTarget) {
          matchingIndices.push(i);
        }
      });
      if (matchingIndices.length > 0) {
        const samePkgIdx = matchingIndices.find(
          (i) => getLocketCartItemPkgType(items[i]) === normPkg
        );
        if (samePkgIdx !== undefined) {
          showToast(
            `Tài khoản @${normTarget} đã có trong giỏ hàng — mỗi tài khoản Locket chỉ cần mua 1 gói nâng cấp!`,
            "warning"
          );
          highlightCartItemRow(samePkgIdx);
          return;
        }
        const existingIdx = matchingIndices[0];
        const existingItem = items[existingIdx];
        const upgradedItem = {
          ...existingItem,
          service_type: "locket",
          title: `Locket Gold - ${pkgName}`,
          target: cleanUser || normTarget,
          username: cleanUser || normTarget,
          uid: (checkedMatchesTarget && gLocketUser.uid) ? gLocketUser.uid : (existingItem.uid || ""),
          avatar: (checkedMatchesTarget && gLocketUser.profile_picture_url) ? gLocketUser.profile_picture_url : (existingItem.avatar || ""),
          package_type: normPkg,
          package_id: normPkg,
          package_name: pkgName,
          quantity: 1,
          raw_amount: finalPkgPrice,
          amount: finalPkgPrice,
          is_gift: false,
          updated_at: Date.now()
        };
        delete upgradedItem.price;
        items[existingIdx] = upgradedItem;
        if (matchingIndices.length > 1) {
          for (let j = matchingIndices.length - 1; j >= 1; j--) {
            items.splice(matchingIndices[j], 1);
          }
        }
        window._dthCartItemErrors = {};
        saveCartItems(items);
        if (window.SmartTargetMemory) {
          window.SmartTargetMemory.captureFromCartItem(upgradedItem);
        }
        if (typeof renderCartBadge === "function") renderCartBadge();
        if (typeof renderCartModalBody === "function") renderCartModalBody();
        showToast(
          `Đã cập nhật gói Locket của @${normTarget} sang "${pkgName}" trong giỏ hàng (không nhân đôi)!`,
          "success"
        );
        return;
      }
    }

    newItem = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      service_type: "locket",
      title: `Locket Gold - ${pkgName}`,
      target: cleanUser || (isGift ? "Người nhận nhập sau" : ""),
      username: cleanUser || normTarget,
      uid: (checkedMatchesTarget && gLocketUser.uid) ? gLocketUser.uid : "",
      avatar: (checkedMatchesTarget && gLocketUser.profile_picture_url) ? gLocketUser.profile_picture_url : "",
      package_type: normPkg,
      package_id: normPkg,
      package_name: pkgName,
      quantity: 1,
      raw_amount: finalPkgPrice,
      amount: finalPkgPrice,
      is_gift: isGift,
      sender_name: senderName,
      wish_message: wishMessage,
      ...(isGift ? collectGift3DOptions("locket") : {})
    };
  } else if (type === "mxh") {
    if (gMxhCatalogLoadError || gTabDataLoading.mxh || !gTabDataLoaded.mxh) {
      showToast("Chưa xác minh được bảng giá MXH. Vui lòng thử lại trước khi thêm vào giỏ.", "warning");
      return;
    }
    if (!gMxhSelectedService) {
      showToast("Vui lòng chọn dịch vụ MXH trước khi thêm vào giỏ.", "error");
      return;
    }
    const link = (document.getElementById("mxhLinkInput")?.value || "").trim();
    const isGift = Boolean(document.getElementById("mxhIsGift")?.checked);
    const senderName = (document.getElementById("mxhSenderName")?.value || "").trim();
    const wishMessage = (document.getElementById("mxhWishMessage")?.value || "").trim();
    const qty = parsePositiveWholeNumber(document.getElementById("mxhQtyInput")?.value);
    const minQ = gMxhSelectedService.min || gMxhSelectedService.min_qty || 10;
    const maxQ = gMxhSelectedService.max || gMxhSelectedService.max_qty || 10000000;
    if (!isGift) {
      const linkInput = document.getElementById("mxhLinkInput");
      const cleanLink = extractCleanUrlClient(link, gMxhPlatform, isCurrentMxhFollowService()) || link;
      const servicePlatform = normalizeMxhPlatformKey(gMxhSelectedService.platform);
      if (!cleanLink || /[\s<>"'`]/.test(cleanLink) || /^[a-z][a-z0-9+.-]*:(?!\d)/i.test(cleanLink.replace(/^https?:\/\//i, ""))) {
        rejectCartTarget(linkInput, "Vui lòng nhập Link hoặc Tên người dùng MXH hợp lệ.");
        return;
      }
      if (servicePlatform && /^https?:\/\//i.test(cleanLink) && detectMxhPlatformFromUrl(cleanLink) !== servicePlatform) {
        rejectCartTarget(linkInput, `Link không thuộc ${MXH_PLATFORM_LABELS[servicePlatform] || servicePlatform}. Vui lòng dán đúng link của gói đã chọn.`);
        return;
      }
      if (servicePlatform === "facebook" && isFacebookPostPackage(gMxhSelectedService) && !isFacebookPostTarget(cleanLink)) {
        rejectCartTarget(linkInput, "Gói này dành cho một bài viết, video hoặc ảnh, không dùng cho trang cá nhân. Vui lòng dán link bài viết Facebook.");
        return;
      }
    }
    if (!checkMxhLinkSafetyGate(link, isGift)) {
      return;
    }
    if (qty === null || qty < minQ || qty > maxQ) {
      const qtyInput = document.getElementById("mxhQtyInput");
      const qtyError = setMxhQuantityValidationState(qtyInput, false, minQ, maxQ);
      showToast(qtyError, "error");
      qtyInput?.focus();
      return;
    }
    let commentsStr = "";
    if (isCommentService(gMxhSelectedService)) {
      const cmtInput = document.getElementById("mxhCommentsInput");
      const lines = cmtInput ? cmtInput.value.split("\n").map(l => l.trim()).filter(Boolean) : [];
      if (lines.length === 0) {
        showToast("Vui lòng nhập nội dung bình luận trước khi thêm vào giỏ.", "error");
        return;
      }
      commentsStr = lines.join("\n");
    }
    const mxhBaseRate = roundMxhUnitPrice(gMxhSelectedService.price_per_unit || gMxhSelectedService.unit_price || 0.05) || 0.05;
    const mxhEffRate = (gMxhSelectedService.has_sale && gMxhSelectedService.sale_price)
      ? (roundMxhUnitPrice(gMxhSelectedService.sale_price) || mxhBaseRate)
      : mxhBaseRate;
    const mxhAfterSale = qty > 0 ? Math.max(1000, Math.round(qty * mxhEffRate)) : 0;
    const mxhVipPct = Math.max(0, Math.min(50, Math.trunc(Number(window.gMxhVipDiscountPct) || 0)));
    const rawCalc = mxhAfterSale > 0 ? applyVipDiscountVnd(mxhAfterSale, mxhVipPct, 1000, 1000) : 0;
    const rawAmount = Math.max(1000, rawCalc || 0);
    const mxhSnapCart = getMxhTargetStartCount(link, gMxhSelectedService?.action);
    newItem = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      service_type: "mxh",
      title: `${gMxhSelectedService.name || "Dịch vụ MXH"} (${qty.toLocaleString("vi-VN")})`,
      target: link || (isGift ? "Người nhận nhập sau" : ""),
      link: link,
      service_id: gMxhSelectedService.service_id,
      quantity: qty,
      comments: commentsStr,
      raw_amount: rawAmount,
      amount: rawAmount,
      is_gift: isGift,
      sender_name: senderName,
      wish_message: wishMessage,
      ...(mxhSnapCart !== null && Number.isFinite(mxhSnapCart)
        ? { start_count: mxhSnapCart, initial_count: mxhSnapCart }
        : {}),
      ...(isGift ? collectGift3DOptions("mxh") : {})
    };
  }

  if (!newItem) return;
  if (type !== "locket" && !zaloIsValid()) return;
  const dupKey = getCartDuplicateKey(newItem);
  if (dupKey && items.some(item => getCartDuplicateKey(item) === dupKey)) {
    showToast("Gói và mục tiêu này đã có trong giỏ. Hãy sửa số lượng trong giỏ để tránh đặt trùng.", "warning");
    openCartModal();
    return;
  }
  if (items.length >= DTH_CART_MAX_ITEMS) {
    showToast(`Giỏ hàng chỉ chứa tối đa ${DTH_CART_MAX_ITEMS} món. Vui lòng thanh toán bớt trước nhé!`, "warning");
    return;
  }
  items.push(newItem);
  saveCartItems(items);
  if (window.SmartTargetMemory) {
    window.SmartTargetMemory.captureFromCartItem(newItem);
  }
  if (typeof renderCartBadge === "function") renderCartBadge();
  if (window.gAppliedVouchers?.cart && typeof renderCartModalBody === "function") {
    renderCartModalBody();
  }
  showToast(`Đã thêm "${newItem.title}" vào giỏ hàng (${items.length}/${DTH_CART_MAX_ITEMS}).`, "success");
}

function removeCartItem(idx) {
  const items = getCartItems();
  if (idx < 0 || idx >= items.length) return;
  items.splice(idx, 1);
  saveCartItems(items);
  renderCartBadge();
  renderCartModalBody();
}

function renderCartModalBody() {
  const listEl = document.getElementById("cartItemsList");
  const totalEl = document.getElementById("cartModalTotal");
  const checkoutBtn = document.getElementById("btnCheckoutCartBatch");
  const zaloInput = document.getElementById("cartZaloInput");
  const zaloGroup = zaloInput ? (zaloInput.closest(".form-group") || zaloInput.parentElement) : null;
  const totalRow = totalEl ? (totalEl.closest(".summary-row, .cart-total-row, .dth-cart-total-row, .dth-cart-summary") || totalEl.parentElement) : null;
  const voucherBox = document.querySelector('#cartModal .dth-voucher-box[data-voucher-scope="cart"]');
  const privacyRow = document.getElementById("privacyConsentRow_cart");
  const modalFooter = checkoutBtn ? checkoutBtn.closest(".modal-footer") : null;
  const items = getCartItems();
  const quote = getCurrentCartQuote(items);
  const quoteCurrent = quote && Date.now()-quote.ts<CART_QUOTE_TTL_MS;
  if (items.length && isCartModalOpen() && !quoteCurrent && gCartQuoteError!==cartQuoteKey(items)) {
    void ensureFreshCartQuote();
  }
  renderCartBadge();

  if (!listEl) return;
  const existingDupHint = document.getElementById("cartDupCheckoutHint");
  if (items.length === 0) {
    if (existingDupHint) existingDupHint.remove();
    if (zaloGroup) zaloGroup.style.display = "none";
    if (totalRow) totalRow.style.display = "none";
    if (voucherBox) voucherBox.style.display = "none";
    if (privacyRow) {
      privacyRow.hidden = true;
      privacyRow.style.display = "none";
    }
    if (modalFooter) modalFooter.style.display = "none";
    if (checkoutBtn) {
      checkoutBtn.disabled = true;
      checkoutBtn.setAttribute("aria-disabled", "true");
      checkoutBtn.title = "";
      checkoutBtn.style.display = "none";
    }
    if (typeof renderVoucherSummaryRow === "function") renderVoucherSummaryRow("cart", 0);
    if (totalEl) setElementVndPrice(totalEl, 0);
    listEl.innerHTML = `
      <div class="dth-empty-cart-box dth-empty-state">
        <div style="width: 56px; height: 56px; margin: 0 auto 12px; border-radius: 50%; background: var(--bg-tint-blue); border: 1px solid var(--border-tint-blue); color: var(--text-tint-blue); display: inline-flex; align-items: center; justify-content: center; font-size: 1.5rem;">
          <i class="fa-solid fa-bag-shopping"></i>
        </div>
        <div style="font-weight: 800; font-size: 1rem; color: var(--text-primary); margin-bottom: 6px;">Giỏ hàng của bạn đang trống</div>
        <p style="font-size: 0.86rem; color: var(--text-muted); line-height: 1.5; margin: 0 auto 16px; max-width: 340px;">
          Hãy chọn các dịch vụ yêu thích và bấm <strong>"Thêm vào giỏ"</strong> để thanh toán gộp nhiều đơn bằng 1 mã VietQR nhé!
        </p>
        <button type="button" class="btn-primary-gradient" onclick="closeCartModal()" style="width: auto; padding: 10px 20px; font-weight: 700; font-size: 0.88rem; border-radius: 10px; cursor: pointer;">
          <i class="fa-solid fa-arrow-left"></i> Tiếp tục chọn dịch vụ
        </button>
      </div>
    `;
    if (typeof renderMobileSheetCart === "function") renderMobileSheetCart();
    return;
  }

  if (zaloGroup) zaloGroup.style.display = "";
  if (totalRow) totalRow.style.display = "";
  if (voucherBox) voucherBox.style.display = "";
  if (privacyRow) {
    privacyRow.hidden = false;
    privacyRow.style.display = "";
  }
  if (modalFooter) modalFooter.style.display = "";
  if (checkoutBtn) checkoutBtn.style.display = "";

  let total = 0;
  // Saving or a finished quote rebuilds the list: keep the focus on the quantity being edited.
  const focusedQty = listEl.contains(document.activeElement) ? document.activeElement.closest(".dth-cart-qty") : null;
  const focusedQtyControl = focusedQty ? document.activeElement.dataset.qtyControl : "";
  gCartQtyRendering = true;
  listEl.innerHTML = "";
  gCartQtyRendering = false;

  // Phát hiện & khóa thanh toán nếu localStorage cũ tồn sẵn >= 2 mục Locket cho cùng 1 tài khoản (không phải quà tặng)
  const { dupLocketUsers, duplicateIndices } = findDuplicateLocketCartGroups(items);
  const hasDupLocket = dupLocketUsers.size > 0;
  const otherDupRows = findDuplicateCartRows(items);
  if (otherDupRows.size) {
    const warn = document.createElement("p");
    warn.setAttribute("role", "alert");
    warn.textContent = "Giỏ hàng có mục trùng gói và mục tiêu. Vui lòng xóa mục trùng trước khi thanh toán.";
    listEl.appendChild(warn);
  }
  if (hasDupLocket) {
    const warn = document.createElement("div");
    warn.id = "cartDupLocketBanner";
    warn.setAttribute("role", "alert");
    warn.style.cssText = "margin-bottom:10px;padding:10px 12px;border-radius:10px;background:var(--bg-tint-gold);border:1px solid var(--border-tint-gold);color:var(--text-tint-gold);font-size:0.82rem;font-weight:700;line-height:1.45;display:flex;flex-direction:column;gap:8px;";
    const warnText = document.createElement("div");
    warnText.textContent = `⚠️ Giỏ hàng đang có mục Locket trùng lặp cho tài khoản @${Array.from(dupLocketUsers).join(", @")} — mỗi tài khoản Locket chỉ cần mua 1 gói nâng cấp!`;
    const dedupeBtn = document.createElement("button");
    dedupeBtn.type = "button";
    dedupeBtn.id = "btnAutoDedupeLocketCart";
    dedupeBtn.className = "btn-secondary dth-cart-dedupe-btn";
    dedupeBtn.style.cssText = "align-self:flex-start;padding:8px 14px;border-radius:9px;border:1px solid var(--border-tint-gold, #E0AC06);background:var(--brand, #FAC10A);color:var(--on-brand, #151410);font-weight:800;font-size:0.82rem;line-height:1.3;cursor:pointer;display:inline-flex;align-items:center;gap:6px;";
    dedupeBtn.textContent = "🧹 Tự Động Gộp Bỏ Mục Locket Trùng";
    dedupeBtn.addEventListener("click", () => {
      mergeDuplicateLocketCartItems();
    });
    warn.append(warnText, dedupeBtn);
    listEl.appendChild(warn);
  }
  const quoteStatus=document.createElement("div");
  quoteStatus.className="dth-cart-quote-status";
  quoteStatus.setAttribute("role","status"); quoteStatus.setAttribute("aria-live","polite");
  if (!quoteCurrent) {
    quoteStatus.textContent=gCartQuoteError===cartQuoteKey(items) ? "Không thể kiểm tra giá và trạng thái dịch vụ. Vui lòng thử lại." : "Đang kiểm tra bảng giá và trạng thái dịch vụ…";
    if(gCartQuoteError===cartQuoteKey(items)){
      const retryButton=document.createElement("button"); retryButton.type="button"; retryButton.className="dth-cart-remove-btn";
      retryButton.textContent="Kiểm tra lại"; retryButton.addEventListener("click",()=>{void ensureFreshCartQuote({force:true});renderCartModalBody();});
      quoteStatus.append(" ",retryButton);
    }
  } else {
    quoteStatus.textContent=quote.ok ? "Đã kiểm tra giá hiện hành trước khi thanh toán." : "Có mục chưa hợp lệ hoặc không còn khả dụng. Vui lòng xóa hoặc thêm lại mục đó để thanh toán.";
  }
  listEl.appendChild(quoteStatus);
  const itemErrors = (window._dthCartItemErrors && typeof window._dthCartItemErrors === "object")
    ? window._dthCartItemErrors
    : {};
  const clearBtn = document.createElement("button");
  clearBtn.type = "button";
  clearBtn.className = "dth-cart-remove-btn";
  // The canonical VIP hint next to the customer phone is the only progress display.
  const comboBox = document.createElement("div");
  comboBox.className = "dth-cart-combos";
  listEl.append(comboBox);
  getCartBundleOffers().then(data=>{
    if(!comboBox.isConnected || !Array.isArray(data.bundles)) return;
    data.bundles.forEach(bundle=>{
      const label=document.createElement("label");
      const checkbox=document.createElement("input"); checkbox.type="checkbox";
      label.append(checkbox,document.createTextNode(" Xem thêm Combo "+bundle.title+" · "+formatDthPrice(bundle.promo_price)));
      checkbox.addEventListener("change",()=>{
        if (checkbox.checked && window.DthTrendingPackages?.openBundleModal) { closeCartModal(); window.DthTrendingPackages.openBundleModal(bundle); }
        checkbox.checked=false;
      });
      comboBox.append(label);
    });
  }).catch(()=>{});
  clearBtn.textContent = "Xóa tất cả";
  clearBtn.addEventListener("click", () => {
    if (!window.confirm("Xóa toàn bộ dịch vụ trong giỏ hàng?")) return;
    saveCartItems([]); window._dthCartItemErrors = {}; renderCartModalBody();
  });
  listEl.appendChild(clearBtn);
  items.forEach((item, idx) => {
    const priorAmt = Math.max(0, Number(item.raw_amount ?? item.amount ?? item.price) || 0);
    const quotedRow = quoteCurrent ? quote.rows[idx] : null;
    const amt = quotedRow ? (quotedRow.eligible ? quotedRow.amount : 0) : priorAmt;
    total += amt;
    const itemErrText = quotedRow && !quotedRow.eligible ? quotedRow.reason : (itemErrors[idx] ? String(itemErrors[idx]) : "");
    const isDupRow = duplicateIndices.has(idx) || otherDupRows.has(idx);
    const row = document.createElement("div");
    row.className = (itemErrText || isDupRow) ? "dth-cart-item is-invalid" : "dth-cart-item";
    if (isDupRow) row.classList.add("is-dup-locket");
    row.setAttribute("data-cart-idx", String(idx));

    const info = document.createElement("div");
    info.className = "dth-cart-item-info";

    const title = document.createElement("div");
    title.className = "dth-cart-item-title";
    title.textContent = `${idx + 1}. ${item.title || item.service_type}`;

    const meta = document.createElement("div");
    meta.className = "dth-cart-item-meta";
    meta.textContent = item.is_gift
      ? `Quà tặng ẩn danh • Đích: ${item.target || "Người nhận tự nhập"}`
      : `Đích: ${item.target || "—"}`;

    const price = document.createElement("div");
    price.className = "dth-cart-item-price";
    if (amt > 0) {
      setElementVndPrice(price, amt);
      if (quotedRow?.eligible && priorAmt>0 && priorAmt!==amt) {
        const change=document.createElement("small"); change.className="dth-cart-quote-change";
        change.textContent="Giá đã cập nhật (lúc thêm: "+formatDthPrice(priorAmt)+")";
        info.appendChild(change);
      }
    } else {
      price.textContent = quotedRow && !quotedRow.eligible ? (quotedRow.badTarget ? "Thông tin chưa hợp lệ" : "Hiện không khả dụng") : "Chờ báo giá";
    }

    info.append(title, meta, price);
    const editable = getEditableCartQuantity(item);

    if (itemErrText) {
      const errBanner = document.createElement("div");
      errBanner.className = "dth-cart-item-error";
      errBanner.innerHTML = `<i class="fa-solid fa-circle-exclamation"></i> <span>${escapeHtmlSafe(itemErrText)}</span>`;
      info.appendChild(errBanner);
    } else if (otherDupRows.has(idx)) {
      const dupBanner = document.createElement("div");
      dupBanner.className = "dth-cart-item-error";
      dupBanner.textContent = "Trùng gói và mục tiêu";
      info.appendChild(dupBanner);
    } else if (isDupRow) {
      const dupTarget = getLocketCartItemTarget(item);
      const dupBanner = document.createElement("div");
      dupBanner.className = "dth-cart-item-error dth-cart-dup-note";
      dupBanner.innerHTML = `<i class="fa-solid fa-clone"></i> <span>Trùng tài khoản Locket (@${escapeHtmlSafe(dupTarget)}) — chỉ cần giữ 1 gói</span>`;
      info.appendChild(dupBanner);
    }

    const rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.className = "dth-cart-remove-btn";
    rmBtn.textContent = itemErrText ? "Xóa món lỗi" : "Xóa";
    rmBtn.addEventListener("click", () => {
      window._dthCartItemErrors = {};
      removeCartItem(idx);
    });

    row.append(info, rmBtn);
    if (editable) row.appendChild(buildCartQuantityStepper(item, editable));
    listEl.appendChild(row);
  });
  if (focusedQty) {
    const edit = Array.from(listEl.querySelectorAll(".dth-cart-qty")).find(el => el.dataset.qtyItem === focusedQty.dataset.qtyItem);
    const input = edit?.querySelector("input"), control = edit?.querySelector(`[data-qty-control="${focusedQtyControl}"]`);
    const target = control && !control.disabled ? control : input;
    target?.focus({ preventScroll: true });
    if (target && target === input) { const value = input.value; input.value = ""; input.value = value; } // caret at the end
  }

  const voucherInfo = typeof renderVoucherSummaryRow === "function"
    ? renderVoucherSummaryRow("cart", total)
    : { disc: 0, finalAmt: total };
  const afterVoucher = Math.max(0, Number(voucherInfo.finalAmt || 0));
  const payableTotal = afterVoucher > 0 ? Math.max(2000, afterVoucher) : 0;
  window.gCartLastDisplayPrice = payableTotal;
  const minQrNote = document.getElementById("cartMinQrNote");
  if (minQrNote) minQrNote.hidden = !(quoteCurrent && quote.ok && afterVoucher > 0 && afterVoucher < 2000);
  if (totalEl) {
    if (!quoteCurrent || !quote.ok) {
      totalEl.removeAttribute("data-vnd");
      totalEl.textContent=quoteCurrent?"Chưa thể thanh toán":"Đang kiểm tra giá…";
    } else if (payableTotal === 0 && voucherInfo.disc > 0) {
      setElementVndPrice(totalEl, 0, { suffix: " (Thanh toán bằng Voucher)" });
    } else {
      setElementVndPrice(totalEl, payableTotal);
    }
  }
  if (typeof renderMobileSheetCart === "function") {
    renderMobileSheetCart();
  }
  if (checkoutBtn) {
    checkoutBtn.disabled = isCartCheckoutSubmitting || isCartQuoteCheckingOut || Boolean(gCartQtyDraft) || !quoteCurrent || !quote.ok || hasDupLocket || otherDupRows.size > 0;
    checkoutBtn.setAttribute("aria-disabled", checkoutBtn.disabled ? "true" : "false");
    checkoutBtn.title = hasDupLocket
      ? "Vui lòng bấm Tự Động Gộp Bỏ Mục Locket Trùng trước khi tạo mã QR."
      : "";
    let dupHintEl = document.getElementById("cartDupCheckoutHint");
    if (hasDupLocket) {
      if (!dupHintEl && checkoutBtn.parentElement) {
        dupHintEl = document.createElement("div");
        dupHintEl.id = "cartDupCheckoutHint";
        dupHintEl.setAttribute("role", "status");
        dupHintEl.style.cssText = "margin-top:8px;padding:7px 10px;border-radius:8px;background:var(--bg-tint-gold);border:1px solid var(--border-tint-gold);color:var(--text-tint-gold);font-size:0.78rem;font-weight:700;line-height:1.4;text-align:center;";
        checkoutBtn.parentElement.appendChild(dupHintEl);
      }
      if (dupHintEl) {
        dupHintEl.textContent = "🔒 Đang khóa tạo mã QR: vui lòng bấm \"🧹 Tự Động Gộp Bỏ Mục Locket Trùng\" hoặc xóa mục trùng để thanh toán.";
      }
      checkoutBtn.setAttribute("aria-describedby", "cartDupCheckoutHint");
    } else {
      checkoutBtn.removeAttribute("aria-describedby");
      if (dupHintEl) dupHintEl.remove();
    }
  }
}

function isCartModalOpen() {
  const modal = document.getElementById("cartModal");
  return Boolean(modal && !modal.hidden && (modal.classList.contains("active") || modal.style.display === "flex" || modal.style.display === "block"));
}

function openCartModal() {
  if (typeof closeMobileBottomSheet === "function") closeMobileBottomSheet();
  syncPrivacyConsentUi();
  const zaloInput = document.getElementById("cartZaloInput");
  if (zaloInput && !zaloInput.value.trim()) {
    const fallbackZalo =
      (document.getElementById("hotLikeZalo")?.value || "").trim() ||
      (document.getElementById("locketZaloInput")?.value || "").trim() ||
      (document.getElementById("mxhZaloInput")?.value || "").trim() ||
      (document.getElementById("premZaloInput")?.value || "").trim() ||
      (() => { try { return localStorage.getItem("dth_last_zalo") || ""; } catch (e) { return ""; } })();
    if (fallbackZalo) zaloInput.value = fallbackZalo;
  }
  openModal("cartModal");
  if (zaloInput && !zaloInput.dataset.cartQuoteBound) {
    zaloInput.dataset.cartQuoteBound="1";
    let timer; zaloInput.addEventListener("input",()=>{
      clearTimeout(timer); timer=setTimeout(()=>{if(isCartModalOpen()) renderCartModalBody();},300);
    });
  }
  renderCartModalBody();
  if (getCartItems().some(item => item.service_type === "mxh") && !gMxhServices.length) {
    Promise.resolve(ensureMxhServicesLoaded(false, { background: true })).then(() => {
      if (document.getElementById("cartModal")?.style.display !== "none") renderCartModalBody();
    }).catch(() => {});
  }
}

function closeCartModal() {
  closeModal("cartModal");
}

let isCartCheckoutSubmitting = false;
async function checkoutCartBatch() {
  if (isCartCheckoutSubmitting || isCartQuoteCheckingOut || isSubmittingOrder) return;
  if (gCartQtyDraft) { gCartQtyDraft.final = true; if (!commitCartQuantity()) return; }
  const items = getCartItems();
  if (!items.length) {
    showToast("Giỏ hàng đang trống!", "warning");
    return;
  }
  if (findDuplicateCartRows(items).size) {
    showToast("Giỏ hàng có mục trùng. Vui lòng xóa mục trùng trước khi thanh toán.", "warning");
    return;
  }
  const { dupLocketUsers } = findDuplicateLocketCartGroups(items);
  if (dupLocketUsers.size > 0) {
    renderCartModalBody();
    showToast(
      `Giỏ hàng đang có tài khoản Locket trùng lặp (@${Array.from(dupLocketUsers).join(", @")}). Vui lòng bấm "🧹 Tự Động Gộp Bỏ Mục Locket Trùng" trước khi tạo mã QR!`,
      "warning"
    );
    return;
  }
  const zaloInput = document.getElementById("cartZaloInput");
  const zaloCheck = validateRequiredZaloInput(zaloInput);
  if (!zaloCheck.ok) return;
  const zalo = zaloCheck.normalized;
  if (!ensurePrivacyConsentForOrder("cart")) return;
  const previousQuote=getCurrentCartQuote(items);
  const snapshot=cartQuoteKey(items);
  isCartQuoteCheckingOut=true;
  const quoteBtn=document.getElementById("btnCheckoutCartBatch");
  if (quoteBtn) quoteBtn.disabled=true;
  let fresh;
  try { fresh=await ensureFreshCartQuote({force:true}); }
  finally { isCartQuoteCheckingOut=false; }
  if (!fresh || !fresh.ok || snapshot!==cartQuoteKey(getCartItems()) || !hasStoredPrivacyConsent()) {
    renderCartModalBody();
    showToast("Giá hoặc trạng thái giỏ hàng chưa được xác minh. Vui lòng kiểm tra lại.","warning");
    return;
  }
  if (!sameCartAmounts(previousQuote,fresh)) {
    renderCartModalBody();
    showToast("Đã cập nhật giá giỏ hàng. Vui lòng kiểm tra và xác nhận lại trước khi thanh toán.","warning");
    return;
  }
  if (window.SmartTargetMemory) {
    items.forEach((it) => window.SmartTargetMemory.captureFromCartItem(it));
  }

  isCartCheckoutSubmitting = true;
  const btn = document.getElementById("btnCheckoutCartBatch");
  const origHtml = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Đang tạo mã VietQR gộp...";
  }

  window._dthCartItemErrors = {};
  const refCode = typeof getActiveAffiliateRefCode === "function" ? getActiveAffiliateRefCode() : "";
  const payload = {
    zalo,
    items,
    quoted_amounts: fresh.rows.map(row=>row.amount),
    quoted_total_amount: fresh.total,
    voucher_code: typeof getAppliedVoucherCode === "function" ? getAppliedVoucherCode("cart") : "",
    privacy_consent: hasStoredPrivacyConsent(),
    ...(refCode ? { ref_code: refCode } : {})
  };
  try {
    const retry = await getOrderRetryKey("cart", payload);
    const idempotencyKey = retry.key;
    const { res, data } = await safeFetchJson("/api/cart/checkout", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotencyKey
      },
      body: JSON.stringify({ ...payload, idempotency_key: idempotencyKey })
    });
    if (!res.ok || data.success === false) {
      if (handleBackendZaloError(data, zaloInput)) {
        return;
      }
      if (data.code === "CART_PRICE_CHANGED") { invalidateCartQuote(); renderCartModalBody(); throw new Error("Giá đã thay đổi. Vui lòng kiểm tra lại giỏ hàng."); }
      const nextErrMap = {};
      if (Array.isArray(data.invalid_items) && data.invalid_items.length > 0) {
        data.invalid_items.forEach((inv) => {
          const idxNum = Number(inv?.index);
          if (Number.isInteger(idxNum) && idxNum >= 0) {
            nextErrMap[idxNum] = String(inv?.reason || data.msg || data.error || "Sản phẩm không hợp lệ.");
          }
        });
      } else if (Number.isInteger(data.invalid_item_index) && data.invalid_item_index >= 0) {
        nextErrMap[data.invalid_item_index] = String(data.msg || data.error || "Sản phẩm không hợp lệ.");
      }
      if (Object.keys(nextErrMap).length > 0) {
        window._dthCartItemErrors = nextErrMap;
        renderCartModalBody();
        const firstBadIdx = Object.keys(nextErrMap)[0];
        const badRow = document.querySelector(`#cartItemsList .dth-cart-item[data-cart-idx="${firstBadIdx}"]`);
        if (badRow && typeof badRow.scrollIntoView === "function") {
          badRow.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      }
      throw new Error(data.msg || data.error || "Không thể thanh toán gộp giỏ hàng.");
    }
    if (typeof removeVoucherForScope === "function") removeVoucherForScope("cart", true);
    const batchObj = data.batch && typeof data.batch === "object" ? data.batch : data;
    const batchItemsOut = Array.isArray(batchObj.orders) && batchObj.orders.length
      ? batchObj.orders
      : (Array.isArray(batchObj.items) && batchObj.items.length
          ? batchObj.items
          : (Array.isArray(data.orders) && data.orders.length ? data.orders : items));
    const batchGiftUrls = Array.isArray(batchObj.gift_urls) && batchObj.gift_urls.length
      ? batchObj.gift_urls
      : (Array.isArray(data.gift_urls) ? data.gift_urls : []);
    if (typeof isVoucherPaidResponse === "function" && isVoucherPaidResponse(batchObj, data)) {
      finishOrderRetry(retry);
      saveCartItems([]);
      closeCartModal();
      handleVoucherPaidOrderSuccess({
        ...batchObj,
        items: batchItemsOut,
        orders: batchItemsOut,
        gift_urls: batchGiftUrls,
        service_name: `Thanh toán gộp (${items.length} món)`
      }, data, true);
      return;
    }
    const batchCode = batchObj.batch_code || data.batch_code || batchObj.order_code || batchObj.order_id;
    const qrUrl = batchObj.qr_url || data.qr_url;
    if (!batchCode || !qrUrl) {
      throw new Error("Máy chủ chưa trả về mã VietQR cho giỏ hàng gộp.");
    }
    const batchAmount = batchObj.amount ?? data.amount ?? 0;
    const nowLocalStr = new Date().toLocaleString("vi-VN");
    const batchRecord = {
      order_id: batchCode,
      order_code: batchCode,
      batch_code: batchCode,
      is_cart_batch: true,
      service_type: "cart",
      package_name: `Giỏ Hàng Gộp (${items.length} món)`,
      service_label: `Giỏ Hàng Gộp (${items.length} món)`,
      amount: batchAmount,
      amount_formatted: batchObj.amount_formatted || (Number(batchAmount).toLocaleString("vi-VN") + "đ"),
      status: batchObj.status || data.status || "PENDING",
      created_at: nowLocalStr,
      created_time: nowLocalStr
    };
    finishOrderRetry(retry);
    saveRecentOrder(batchRecord);

    saveCartItems([]);
    closeCartModal();
    openPaymentModal({
      ...batchObj,
      order_id: batchCode,
      order_code: batchCode,
      batch_code: batchCode,
      is_cart_batch: true,
      zalo: batchObj.zalo || data.zalo || zalo,
      token: batchObj.token || data.token || "",
      items: batchItemsOut,
      orders: batchItemsOut,
      gift_urls: batchGiftUrls,
      qr_url: qrUrl,
      bank_bin: batchObj.bank_bin || batchObj.bank_id || data.bank_bin || data.bank_id || "",
      bank_id: batchObj.bank_id || batchObj.bank_bin || data.bank_id || data.bank_bin || "",
      voucher_code: batchObj.voucher_code || data.voucher_code || "",
      voucher_discount: batchObj.voucher_discount ?? data.voucher_discount ?? 0,
      voucher_initial_amount: batchObj.voucher_initial_amount ?? data.voucher_initial_amount ?? 0,
      voucher_remaining_after: batchObj.voucher_remaining_after ?? data.voucher_remaining_after ?? null,
      amount: batchAmount,
      content: batchObj.content || data.content || batchCode,
      service_name: `Thanh toán gộp (${items.length} món)`,
      expires_at: data.expires_at ?? batchObj.expires_at,
      server_time: data.server_time ?? batchObj.server_time
    });
  } catch (err) {
    showToast(err.message || "Lỗi thanh toán giỏ hàng gộp.", "error");
  } finally {
    isCartCheckoutSubmitting = false;
    if (btn) {
      const currentItems = getCartItems();
      const hasDupAfter = !currentItems.length || findDuplicateLocketCartGroups(currentItems).dupLocketUsers.size > 0 || findDuplicateCartRows(currentItems).size > 0;
      const currentQuote=getCurrentCartQuote(currentItems);
      btn.disabled = hasDupAfter || !currentQuote?.ok;
      btn.setAttribute("aria-disabled", btn.disabled ? "true" : "false");
      btn.innerHTML = btn.dataset.origVoucherBtnHtml || origHtml;
    }
    if (typeof renderVoucherSummaryRow === "function" && typeof getScopeSubtotal === "function") {
      renderVoucherSummaryRow("cart", getScopeSubtotal("cart"));
    }
  }
}

// ==========================================
// 8. HỆ THỐNG MÃ GIẢM GIÁ (VOUCHER) & ĐƠN 0Đ
// ==========================================
window.gAppliedVouchers = {
  hotlike: null,
  locket: null,
  mxh: null,
  prem: null,
  cart: null
};

function normalizeVoucherScope(scope) {
  const s = String(scope || "").trim().toLowerCase();
  return s === "premium" ? "prem" : s;
}

function getAppliedVoucher(scope) {
  const s = normalizeVoucherScope(scope);
  return (window.gAppliedVouchers && window.gAppliedVouchers[s]) || null;
}

function getAppliedVoucherCode(scope) {
  const v = getAppliedVoucher(scope);
  return v && v.code ? String(v.code).trim() : "";
}

function toggleVoucherBox(scope) {
  const s = normalizeVoucherScope(scope);
  const body = document.getElementById(`voucherBody_${s}`);
  const btn = document.getElementById(`btnToggleVoucher_${s}`);
  if (!body) return;
  const isHidden = body.style.display === "none" || getComputedStyle(body).display === "none";
  body.style.display = isHidden ? "flex" : "none";
  if (btn) btn.setAttribute("aria-expanded", isHidden ? "true" : "false");
  if (isHidden) {
    const input = document.getElementById(`voucherInput_${s}`);
    if (input) setTimeout(() => input.focus(), 40);
  }
}

function getScopeSubtotal(scope) {
  const s = normalizeVoucherScope(scope);
  if (s === "hotlike") return Number(window.gHotlikeSubtotalAfterVip || 0);
  if (s === "locket") {
    const activeCard = document.querySelector(".locket-pkg-item.active");
    return Number(activeCard?.dataset?.price || window.gLocketSubtotal || (gLocketSelectedPkg === "with_dns" ? 30000 : 10000));
  }
  if (s === "mxh") return Number(window.gMxhSubtotalAfterSale || 0);
  if (s === "prem") return Number(window.gPremSubtotal || 0);
  if (s === "cart") {
    const items=getCartItems(), quote=getCurrentCartQuote(items);
    if(quote?.ok) return quote.total;
    return items.reduce((sum, it) => sum + Math.max(0, Number(it.raw_amount ?? it.amount ?? it.price ?? 0) || 0), 0);
  }
  return 0;
}

function getVoucherSubmitBtnId(scope) {
  const map = {
    hotlike: "btnBuyHotlike",
    locket: "btnSubmitLocket",
    mxh: "btnSubmitMXH",
    prem: "btnSubmitPremium",
    cart: "btnCheckoutCartBatch"
  };
  return map[scope] || "";
}

function computeVoucherPreview(scope, subtotal) {
  const s = normalizeVoucherScope(scope);
  const cleanSub = Math.max(0, Math.round(Number(subtotal) || 0));
  const applied = getAppliedVoucher(s);
  if (!applied || !applied.code) {
    return {
      applied: null,
      rem: 0,
      init: 0,
      deducted: 0,
      disc: 0,
      finalAmt: cleanSub,
      remainingAfter: 0,
      vietqrMinApplied: false
    };
  }
  const rem = Math.max(0, Math.round(Number(applied.remaining_amount ?? applied.amount ?? 0)));
  const init = Math.max(rem, Math.round(Number(applied.initial_amount ?? rem)));
  let deducted = Math.min(cleanSub, rem);
  let finalAmt = Math.max(0, cleanSub - deducted);
  let vietqrMinApplied = false;
  if (cleanSub >= 2000 && finalAmt > 0 && finalAmt < 2000) {
    deducted = Math.max(0, cleanSub - 2000);
    finalAmt = cleanSub - deducted;
    vietqrMinApplied = true;
  }
  const remainingAfter = Math.max(0, rem - deducted);
  return {
    applied,
    rem,
    init,
    deducted,
    disc: deducted,
    finalAmt,
    remainingAfter,
    vietqrMinApplied
  };
}

function maskVoucherCodeDisplay(rawCode) {
  const s = String(rawCode || "").trim().toUpperCase();
  if (!s) return "";
  if (s.includes("****")) return s;
  if (s.length >= 5) return `${s.slice(0, 2)}****${s.slice(-2)}`;
  if (s.length >= 3) return `${s[0]}***${s.slice(-1)}`;
  return "****";
}

function buildVoucherReceiptBannerHtml(order, options = {}) {
  const vCode = String(order?.voucher_code || "").trim();
  const vDisc = Math.max(0, Math.round(Number(order?.voucher_discount || 0)));
  if (!vCode || vDisc <= 0) return "";
  const isPublicLookup = Boolean(
    options?.isPublicLookup || order?.is_public_lookup || order?.voucher_code_masked || vCode.includes("****")
  );
  const rawInit = Number(order?.voucher_initial_amount || 0);
  const hasInit = Number.isFinite(rawInit) && rawInit > 0;
  const vInit = hasInit ? Math.max(vDisc, Math.round(rawInit)) : 0;
  const hasRem = order?.voucher_remaining_after !== undefined && order?.voucher_remaining_after !== null && order?.voucher_remaining_after !== "";
  const vRem = hasRem ? Math.max(0, Math.round(Number(order.voucher_remaining_after))) : null;
  const fmt = (n) => `${Math.max(0, Math.round(Number(n) || 0)).toLocaleString("vi-VN")}đ`;
  const displayCode = isPublicLookup ? maskVoucherCodeDisplay(vCode) : vCode;
  const safeCode = escapeVoucherText(displayCode);
  const remHtml = vRem !== null
    ? ` • Số dư còn lại: <strong class="font-mono">${fmt(vRem)}</strong>${hasInit && vInit > 0 ? ` / <span class="font-mono">${fmt(vInit)}</span>` : ""}`
    : "";
  const copyBtnHtml = (!isPublicLookup && vRem !== null && vRem > 0)
    ? `<button type="button" class="dth-voucher-copy-btn" data-copy-text="${safeCode}" data-copy-msg="Đã sao chép mã voucher ${safeCode} để dùng tiếp lần sau!" style="display: inline-flex; align-items: center; gap: 5px; padding: 5px 10px; border-radius: 7px; border: 1px solid var(--border-tint-emerald); background: var(--bg-surface); color: var(--text-tint-emerald); font-size: 0.78rem; font-weight: 700; cursor: pointer; flex-shrink: 0;"><i class="fa-regular fa-copy"></i> Copy mã ${safeCode}</button>`
    : "";
  return `
    <div class="dth-voucher-receipt-banner" style="margin: 10px 0 14px; padding: 11px 14px; border-radius: 11px; background: var(--bg-tint-emerald); border: 1px solid var(--border-tint-emerald); color: var(--text-tint-emerald); display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; text-align: left; font-size: 0.84rem; line-height: 1.5;">
      <div style="display: flex; align-items: center; gap: 8px; flex: 1; min-width: 200px;">
        <i class="fa-solid fa-ticket" style="font-size: 1rem; flex-shrink: 0;"></i>
        <span>Đã thanh toán bằng Voucher [<strong class="font-mono">${safeCode}</strong>]: <strong class="font-mono">-${fmt(vDisc)}</strong>${remHtml}</span>
      </div>
      ${copyBtnHtml}
    </div>
  `;
}

function getScopeZalo(scope) {
  const s = normalizeVoucherScope(scope);
  const map = {
    hotlike: "hotLikeZalo",
    locket: "locketZaloInput",
    mxh: "mxhZaloInput",
    prem: "premZaloInput",
    cart: "cartZaloInput"
  };
  const el = map[s] ? document.getElementById(map[s]) : null;
  return (el ? el.value : "").trim();
}

function getScopeTarget(scope) {
  const s = normalizeVoucherScope(scope);
  const map = {
    hotlike: "hotLikeUid",
    locket: "locketUserInput",
    mxh: "mxhLinkInput",
    prem: "premTargetInput"
  };
  const el = map[s] ? document.getElementById(map[s]) : null;
  return (el ? el.value : "").trim();
}

function refreshScopePriceUI(scope) {
  const s = normalizeVoucherScope(scope);
  if (s === "hotlike" && typeof window.updateHotLikeSummary === "function") {
    window.updateHotLikeSummary();
  } else if (s === "locket" && typeof updateLocketVoucherSummary === "function") {
    updateLocketVoucherSummary();
  } else if (s === "mxh" && typeof updateMxhSummary === "function") {
    updateMxhSummary();
  } else if (s === "prem" && typeof updatePremVoucherSummary === "function") {
    updatePremVoucherSummary();
  } else if (s === "cart" && typeof renderCartModalBody === "function") {
    renderCartModalBody();
  }
}

function renderVoucherSummaryRow(scope, subtotal) {
  const s = normalizeVoucherScope(scope);
  const cleanSub = Math.max(0, Math.round(Number(subtotal) || 0));
  const preview = computeVoucherPreview(s, cleanSub);
  const disc = preview.deducted;
  const finalAmt = preview.finalAmt;
  const fmt = (n) => formatDthPrice(Math.max(0, Math.round(Number(n) || 0)));

  const row = document.getElementById(`voucherRow_${s}`);
  const tag = document.getElementById(`voucherTag_${s}`);
  const discEl = document.getElementById(`voucherDiscount_${s}`);

  if (row) {
    if (preview.applied && preview.applied.code) {
      row.style.display = "flex";
      if (tag) tag.textContent = preview.applied.code;
      if (discEl) discEl.textContent = `-${fmt(disc)}`;
    } else {
      row.style.display = "none";
      if (tag) tag.textContent = "";
      if (discEl) discEl.textContent = "-0đ";
    }
  }

  if (s === "mxh") {
    const mxhHeroBox = getMxhTotalHeroBox();
    if (mxhHeroBox) {
      mxhHeroBox.classList.toggle(
        "is-voucher-active",
        Boolean(preview.applied && preview.applied.code)
      );
    }
  }

  const feedback = document.getElementById(`voucherFeedback_${s}`);
  if (feedback) {
    if (preview.applied && preview.applied.code) {
      const pct = preview.init > 0 ? Math.min(100, Math.max(0, Math.round((preview.remainingAfter * 100) / preview.init))) : 0;
      const safeCode = escapeVoucherText(preview.applied.code);
      feedback.style.display = "flex";
      feedback.className = "dth-voucher-feedback is-success";
      feedback.innerHTML = `
        <div class="dth-voucher-card" style="width: 100%; display: flex; flex-direction: column; gap: 6px; color: var(--text-primary);">
          <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: 8px;">
            <div style="display: flex; flex-direction: column; gap: 3px; min-width: 0; flex: 1;">
              <div class="dth-voucher-line-1" style="font-size: 0.82rem; font-weight: 700; color: var(--text-tint-emerald); line-height: 1.4;">
                Mã [<strong class="font-mono">${safeCode}</strong>] • Số dư khả dụng: <strong class="font-mono">${fmt(preview.rem)}</strong> / <span class="font-mono">${fmt(preview.init)}</span> (Giá trị gốc)
              </div>
              <div class="dth-voucher-line-2" style="font-size: 0.8rem; font-weight: 600; color: var(--text-secondary); line-height: 1.4;">
                Khấu trừ đơn này: <strong class="font-mono" style="color: var(--text-tint-emerald);">-${fmt(preview.deducted)}</strong> ➔ Còn dư sau thanh toán: <strong class="font-mono" style="color: var(--text-primary);">${fmt(preview.remainingAfter)}</strong> / <span class="font-mono">${fmt(preview.init)}</span>
              </div>
            </div>
            <button type="button" class="dth-voucher-remove-btn" data-remove-voucher="${escapeHtmlSafe(s)}">Gỡ mã</button>
          </div>
          <div class="dth-voucher-progress-track" style="width: 100%; height: 6px; border-radius: 999px; background: var(--bg-surface-2); overflow: hidden; border: 1px solid var(--border-subtle);">
            <div class="dth-voucher-progress-fill" style="width: ${pct}%; height: 100%; border-radius: 999px; background: var(--text-tint-emerald); transition: width 0.25s ease;"></div>
          </div>
          ${preview.vietqrMinApplied ? `<div class="dth-vietqr-min-badge" style="display: inline-flex; align-items: center; gap: 6px; padding: 4px 8px; border-radius: 6px; background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold); color: var(--text-tint-gold); font-size: 0.75rem; font-weight: 700;"><i class="fa-solid fa-circle-info"></i> <span>Áp ngưỡng VietQR tối thiểu 2.000đ — giữ lại phần dư trong voucher cho đơn sau</span></div>` : ""}
        </div>
      `;
    } else if (feedback.classList.contains("is-success") || feedback.querySelector(".dth-voucher-card")) {
      feedback.style.display = "none";
      feedback.className = "dth-voucher-feedback";
      feedback.innerHTML = "";
    }
  }

  const btnId = getVoucherSubmitBtnId(s);
  const submitBtn = btnId ? document.getElementById(btnId) : null;
  if (submitBtn) {
    if (!submitBtn.dataset.origVoucherBtnHtml && !isSubmittingOrder) {
      submitBtn.dataset.origVoucherBtnHtml = submitBtn.innerHTML;
    }
    if (preview.applied && preview.applied.code && cleanSub > 0 && finalAmt === 0) {
      if (!isSubmittingOrder) {
        submitBtn.innerHTML = `<i class="fa-solid fa-ticket"></i> <span>Xác Nhận Đổi Bằng Voucher (${escapeHtmlSafe(fmt(0))})</span>`;
      }
    } else if (submitBtn.dataset.origVoucherBtnHtml && !isSubmittingOrder) {
      submitBtn.innerHTML = submitBtn.dataset.origVoucherBtnHtml;
    }
  }

  return { ...preview, disc, finalAmt };
}

function setVoucherBoxAppliedClass(scope, isApplied) {
  const s = normalizeVoucherScope(scope);
  const box = document.querySelector(`.dth-voucher-box[data-voucher-scope="${s}"]`);
  if (box) box.classList.toggle("is-applied", Boolean(isApplied));
}

function escapeVoucherText(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function applyVoucherForScope(scope) {
  const s = normalizeVoucherScope(scope);
  const input = document.getElementById(`voucherInput_${s}`);
  const btn = document.getElementById(`btnApplyVoucher_${s}`);
  const feedback = document.getElementById(`voucherFeedback_${s}`);
  if (!input) return;

  const code = input.value.trim().toUpperCase();
  input.value = code;
  if (!code) {
    if (feedback) {
      feedback.style.display = "flex";
      feedback.className = "dth-voucher-feedback is-error";
      feedback.textContent = "Vui lòng nhập mã giảm giá trước khi áp dụng.";
    }
    input.focus();
    return;
  }

  const origHtml = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i>`;
  }

  try {
    const { res, data } = await safeFetchJson("/api/voucher/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code,
        amount: getScopeSubtotal(s),
        zalo: getScopeZalo(s),
        target: getScopeTarget(s)
      })
    });
    const isOk = Boolean(res.ok && data && (data.ok || data.success));
    if (isOk) {
      const remAmt = Math.max(0, Math.round(Number(
        data.remaining_amount ?? data.voucher_amount ?? data.discount_amount ?? 0
      )));
      const initAmt = Math.max(remAmt, Math.round(Number(
        data.initial_amount ?? data.original_amount ?? remAmt
      )));
      const usedAmt = Math.max(0, Math.round(Number(
        data.used_amount ?? Math.max(0, initAmt - remAmt)
      )));
      window.gAppliedVouchers[s] = {
        code: String(data.code || code).toUpperCase(),
        amount: remAmt,
        remaining_amount: remAmt,
        initial_amount: initAmt,
        used_amount: usedAmt
      };
      setVoucherBoxAppliedClass(s, true);
      refreshScopePriceUI(s);
      showToast(data.msg || `Đã áp dụng mã ${window.gAppliedVouchers[s].code}!`, "success");
    } else {
      window.gAppliedVouchers[s] = null;
      setVoucherBoxAppliedClass(s, false);
      if (feedback) {
        feedback.style.display = "flex";
        feedback.className = "dth-voucher-feedback is-error";
        feedback.textContent = (data && data.msg) || "Mã giảm giá không hợp lệ hoặc đã hết lượt.";
      }
      refreshScopePriceUI(s);
    }
  } catch (err) {
    window.gAppliedVouchers[s] = null;
    setVoucherBoxAppliedClass(s, false);
    if (feedback) {
      feedback.style.display = "flex";
      feedback.className = "dth-voucher-feedback is-error";
      feedback.textContent = err.message || "Không thể kiểm tra mã giảm giá lúc này.";
    }
    refreshScopePriceUI(s);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml || "Áp dụng";
    }
  }
}

function removeVoucherForScope(scope, silent = false) {
  const s = normalizeVoucherScope(scope);
  if (window.gAppliedVouchers) window.gAppliedVouchers[s] = null;
  setVoucherBoxAppliedClass(s, false);
  const input = document.getElementById(`voucherInput_${s}`);
  const feedback = document.getElementById(`voucherFeedback_${s}`);
  if (input) input.value = "";
  if (feedback) {
    feedback.style.display = "none";
    feedback.className = "dth-voucher-feedback";
    feedback.innerHTML = "";
  }
  refreshScopePriceUI(s);
  if (!silent) {
    showToast("Đã gỡ mã giảm giá.", "info");
  }
}

function isVoucherPaidResponse(orderObj, data) {
  if (data && data.paid_by_voucher) return true;
  if (orderObj && orderObj.paid_by_voucher) return true;
  const amt = Number(orderObj?.amount ?? data?.amount);
  const st = String(orderObj?.status || data?.status || "").toUpperCase();
  return Number.isFinite(amt) && amt === 0 && ["PAID", "PROCESSING", "COMPLETED"].includes(st);
}

function handleVoucherPaidOrderSuccess(orderObj, data = {}, isCartBatch = false) {
  const obj = orderObj && typeof orderObj === "object" ? orderObj : {};
  const orderId =
    obj.batch_code ||
    data.batch_code ||
    obj.order_code ||
    obj.order_id ||
    data.order_code ||
    data.order_id ||
    "";
  const normalizedOrder = {
    ...data,
    ...obj,
    order_id: orderId,
    order_code: orderId,
    batch_code: isCartBatch ? orderId : (obj.batch_code || data.batch_code || ""),
    is_cart_batch: Boolean(isCartBatch || obj.is_cart_batch || data.is_cart_batch),
    amount: 0,
    amount_formatted: "0đ (Voucher)",
    status: String(obj.status || data.status || "PAID").toUpperCase(),
    paid_by_voucher: true,
    voucher_code: obj.voucher_code || data.voucher_code || "",
    voucher_discount: obj.voucher_discount ?? data.voucher_discount ?? 0,
    voucher_initial_amount: obj.voucher_initial_amount ?? data.voucher_initial_amount ?? 0,
    voucher_remaining_after: obj.voucher_remaining_after ?? data.voucher_remaining_after ?? null,
    gift_url: obj.gift_url || data.gift_url || "",
    gift_token: obj.gift_token || data.gift_token || "",
    gift_urls: (Array.isArray(obj.gift_urls) && obj.gift_urls.length) ? obj.gift_urls : (Array.isArray(data.gift_urls) ? data.gift_urls : []),
    items: (Array.isArray(obj.items) && obj.items.length) ? obj.items : ((Array.isArray(obj.orders) && obj.orders.length) ? obj.orders : (Array.isArray(data.orders) ? data.orders : [])),
    package_name: obj.package_name || obj.service_name || data.package_name || (isCartBatch ? "Thanh toán gộp bằng Voucher" : "Đơn hàng 0đ (Voucher)"),
    service_name: obj.service_name || obj.package_name || data.service_name || (isCartBatch ? "Thanh toán gộp bằng Voucher" : "Đơn hàng 0đ (Voucher)")
  };

  if (orderId) {
    saveRecentOrder(normalizedOrder);
  }

  const modal = document.getElementById("paymentModal");
  if (modal && orderId && typeof handlePaymentSuccess === "function") {
    gCurrentOrder = normalizedOrder;
    gCurrentOrderId = orderId;
    const idEl = document.getElementById("payModalOrderId");
    const titleEl = document.getElementById("payModalServiceTitle");
    const amtEl = document.getElementById("payModalAmount");
    const contentEl = document.getElementById("payModalContent");
    const cdEl = document.getElementById("payModalCountdown");
    const giftBox = document.getElementById("payModalGiftBox");
    if (idEl) idEl.textContent = orderId;
    if (titleEl) titleEl.textContent = normalizedOrder.service_name;
    if (amtEl) {
      amtEl.dataset.vndExact = "0";
      amtEl.dataset.currencyManaged = "1";
      amtEl.removeAttribute("data-vnd");
      amtEl.textContent = "0đ (Voucher)";
    }
    if (contentEl) contentEl.textContent = orderId;
    if (cdEl) cdEl.textContent = "Đã thanh toán";
    if (giftBox) giftBox.style.display = "none";

    modal.classList.add("active");
    modal.style.display = "flex";
    modal.style.opacity = "1";
    modal.style.visibility = "visible";
    modal.style.setProperty("z-index", "99999", "important");
    document.body.style.overflow = "hidden";

    handlePaymentSuccess(normalizedOrder);
    return;
  }

  try {
    if (typeof triggerPostPaymentLeaderboardRefresh === "function") {
      triggerPostPaymentLeaderboardRefresh();
    }
  } catch (_) {}

  if (typeof Swal !== "undefined") {
    Swal.fire({
      icon: "success",
      title: "Thanh toán bằng Voucher thành công!",
      text: orderId ? `Mã đơn #${orderId} đã được kích hoạt (0đ).` : "Đơn hàng đã được kích hoạt (0đ).",
      confirmButtonText: orderId ? "Theo dõi đơn hàng" : "Đóng"
    }).then((result) => {
      if (result.isConfirmed && orderId) {
        window.location.href = `/track/${encodeURIComponent(orderId)}`;
      }
    });
  } else {
    showToast(orderId ? `Thanh toán 0đ bằng Voucher thành công (#${orderId})!` : "Thanh toán 0đ bằng Voucher thành công!", "success");
  }
}

function initVoucherSystem() {
  ["hotlike", "locket", "mxh", "prem", "cart"].forEach((scope) => {
    const input = document.getElementById(`voucherInput_${scope}`);
    if (input && !input.dataset.voucherBound) {
      input.dataset.voucherBound = "1";
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          applyVoucherForScope(scope);
        }
      });
    }
  });
}

function copyTextSyncFallback(text) {
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-9999px";
    ta.style.left = "-9999px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try { ta.setSelectionRange(0, text.length); } catch (_) {}
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch (_) {
    return false;
  }
}

function handleIgShadowrocketClick() {
  const msg = "Tải shadowrocket";
  const copied = copyTextSyncFallback(msg);
  if (!copied && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    navigator.clipboard.writeText(msg).catch(() => {});
  }
  if (typeof showToast === "function") {
    showToast('Đã sao chép "Tải shadowrocket" — hãy Dán & Gửi cho @dth206._ để nhận ID Apple tải Shadowrocket!', "success");
  }
  return true;
}

window.handleIgShadowrocketClick = handleIgShadowrocketClick;
window.computeVoucherPreview = computeVoucherPreview;
window.buildVoucherReceiptBannerHtml = buildVoucherReceiptBannerHtml;
window.toggleVoucherBox = toggleVoucherBox;
window.applyVoucherForScope = applyVoucherForScope;
window.removeVoucherForScope = removeVoucherForScope;
window.updateLocketVoucherSummary = updateLocketVoucherSummary;
window.updatePremVoucherSummary = updatePremVoucherSummary;
window.toggleGiftFields = toggleGiftFields;
window.addToCart = addToCart;
window.removeCartItem = removeCartItem;
window.openCartModal = openCartModal;
window.closeCartModal = closeCartModal;
window.checkoutCartBatch = checkoutCartBatch;
window.findDuplicateLocketCartGroups = findDuplicateLocketCartGroups;
window.dedupeLocketCartItems = dedupeLocketCartItems;
window.mergeDuplicateLocketCartItems = mergeDuplicateLocketCartItems;
window.highlightCartItemRow = highlightCartItemRow;

// ==========================================
// 9. BẢNG XẾP HẠNG TOP ĐẠI GIA (LIVE 20s ZERO-FLICKER + FRESH REFRESH)
// ==========================================
function lbEscapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatCurrentTimeGmt7() {
  try {
    const now = new Date();
    const parts = new Intl.DateTimeFormat("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    }).formatToParts(now);
    const hh = (parts.find((p) => p.type === "hour") || {}).value || "00";
    const mm = (parts.find((p) => p.type === "minute") || {}).value || "00";
    const ss = (parts.find((p) => p.type === "second") || {}).value || "00";
    return `${hh}:${mm}:${ss}`;
  } catch (_) {
    const d = new Date(Date.now() + 7 * 3600 * 1000);
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;
  }
}

function updateLeaderboardTimestampEl(updatedAtStr) {
  const timeEl = document.getElementById("lbUpdatedAt");
  if (!timeEl) return;
  const formatted = String(updatedAtStr || "").trim() || formatCurrentTimeGmt7();
  timeEl.textContent = formatted;
  timeEl.setAttribute("datetime", formatted);
}

function hasRenderedLeaderboardDom() {
  const podiumEl = document.getElementById("lbPodium");
  return Boolean(podiumEl && podiumEl.querySelector(".lb-podium-card"));
}

function getCachedLeaderboardData() {
  try {
    const ts = Number(sessionStorage.getItem(LEADERBOARD_CACHE_TS_KEY) || 0);
    if (!Number.isFinite(ts) || ts <= 0 || (Date.now() - ts) >= LEADERBOARD_CACHE_TTL_MS) {
      return null;
    }
    const raw = sessionStorage.getItem(LEADERBOARD_CACHE_DATA_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch (_) {
    return null;
  }
}

function stopLeaderboardLiveSync() {
  if (gLeaderboardLiveTimer) {
    clearInterval(gLeaderboardLiveTimer);
    gLeaderboardLiveTimer = null;
  }
}

function startLeaderboardLiveSync() {
  stopLeaderboardLiveSync();
  if (document.hidden || !isPanelActive("panel-top")) return;

  ensureClientActivityTracker(() => {
    if (!document.hidden && isPanelActive("panel-top") && !gLeaderboardLiveTimer) {
      startLeaderboardLiveSync();
    }
  });

  gLeaderboardLiveTimer = setInterval(() => {
    if (document.hidden || !isPanelActive("panel-top") || !isUserRecentlyActive()) return;
    loadLeaderboardIfNeeded(true, { silent: true, fresh: false });
  }, LEADERBOARD_LIVE_POLL_MS);

  if (!gLeaderboardVisBound) {
    gLeaderboardVisBound = true;
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        stopLeaderboardLiveSync();
      } else if (isPanelActive("panel-top")) {
        markUserInteractionNow();
        loadLeaderboardIfNeeded(true, { silent: true, fresh: false });
        startLeaderboardLiveSync();
      }
    });
    window.addEventListener("pagehide", stopLeaderboardLiveSync, { passive: true });
  }
}

function handleManualLeaderboardRefresh() {
  const btn = document.getElementById("btnRefreshLeaderboard");
  const now = Date.now();
  if (now < gLeaderboardRefreshCooldownUntil) return;

  gLeaderboardRefreshCooldownUntil = now + LEADERBOARD_REFRESH_COOLDOWN_MS;
  const origHtml = btn ? (btn.dataset.origLabel || btn.innerHTML) : "🔄 Làm mới";
  if (btn) {
    if (!btn.dataset.origLabel) btn.dataset.origLabel = origHtml;
    btn.disabled = true;
    btn.classList.add("is-refreshing");
    btn.innerHTML = `<i class="fa-solid fa-rotate fa-spin" aria-hidden="true"></i> <span>Đang cập nhật...</span>`;
  }

  const updateCooldownUi = () => {
    if (!btn) return;
    const remainSec = Math.ceil((gLeaderboardRefreshCooldownUntil - Date.now()) / 1000);
    if (remainSec > 0) {
      btn.disabled = true;
      btn.classList.remove("is-refreshing");
      btn.textContent = `🔄 Làm mới (${remainSec}s)`;
    } else {
      if (gLeaderboardRefreshCountdownTimer) {
        clearInterval(gLeaderboardRefreshCountdownTimer);
        gLeaderboardRefreshCountdownTimer = null;
      }
      btn.disabled = false;
      btn.classList.remove("is-refreshing");
      btn.innerHTML = origHtml;
    }
  };

  loadLeaderboardIfNeeded(true, { silent: true, fresh: true }).finally(() => {
    updateCooldownUi();
    if (gLeaderboardRefreshCountdownTimer) clearInterval(gLeaderboardRefreshCountdownTimer);
    gLeaderboardRefreshCountdownTimer = setInterval(updateCooldownUi, 500);
  });
}

function triggerPostPaymentLeaderboardRefresh() {
  gLeaderboardCache = null;
  gLeaderboardCacheTs = 0;
  try {
    sessionStorage.removeItem(LEADERBOARD_CACHE_DATA_KEY);
    sessionStorage.removeItem(LEADERBOARD_CACHE_TS_KEY);
  } catch (_) {}
  loadLeaderboardIfNeeded(true, { silent: true, fresh: true, allowBackground: true });
}
window.triggerPostPaymentLeaderboardRefresh = triggerPostPaymentLeaderboardRefresh;

function initLeaderboardUi() {
  const btnMonth = document.getElementById("btnLbPeriodMonth");
  const btnAll = document.getElementById("btnLbPeriodAll");
  if (btnMonth && !btnMonth.dataset.lbBound) {
    btnMonth.dataset.lbBound = "1";
    btnMonth.removeAttribute("onclick");
    btnMonth.addEventListener("click", (e) => {
      e.preventDefault();
      switchLeaderboardPeriod("month");
    });
  }
  if (btnAll && !btnAll.dataset.lbBound) {
    btnAll.dataset.lbBound = "1";
    btnAll.removeAttribute("onclick");
    btnAll.addEventListener("click", (e) => {
      e.preventDefault();
      switchLeaderboardPeriod("all_time");
    });
  }

  const btnRefresh = document.getElementById("btnRefreshLeaderboard");
  if (btnRefresh && !btnRefresh.dataset.lbBound) {
    btnRefresh.dataset.lbBound = "1";
    btnRefresh.addEventListener("click", (e) => {
      e.preventDefault();
      handleManualLeaderboardRefresh();
    });
  }

  const phoneInput = document.getElementById("lbLookupPhone");
  if (phoneInput) {
    if (!phoneInput.value.trim()) {
      try {
        const savedZalo = localStorage.getItem("dth_last_zalo") || "";
        if (savedZalo) phoneInput.value = savedZalo;
      } catch (_) {}
    }
    if (!phoneInput.dataset.lbBound) {
      phoneInput.dataset.lbBound = "1";
      phoneInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          lookupMyLeaderboardRank();
        }
      });
    }
  }

  const panelTop = document.getElementById("panel-top");
  const params = new URLSearchParams(window.location.search);
  const rawTab = params.get("tab") || window.location.hash || "";
  const activeUrlTab = rawTab ? normalizeTabKey(rawTab) : "";
  if ((panelTop && panelTop.classList.contains("active")) || activeUrlTab === "top") {
    loadLeaderboardIfNeeded(false);
    startLeaderboardLiveSync();
  }
}

async function loadLeaderboardIfNeeded(force = false, options = {}) {
  const opts = options || {};
  const silent = Boolean(opts.silent);
  const fresh = Boolean(opts.fresh);
  const allowBackground = Boolean(opts.allowBackground);

  const podiumEl = document.getElementById("lbPodium");
  const listEl = document.getElementById("lbList");
  if (!podiumEl && !allowBackground) return;

  if (!force && !fresh) {
    const isMemFresh = gLeaderboardCache && gLeaderboardCacheTs > 0 && (Date.now() - gLeaderboardCacheTs) < LEADERBOARD_CACHE_TTL_MS;
    if (isMemFresh) {
      if (podiumEl) renderLeaderboard(gLeaderboardCache);
      return;
    }
    const cached = getCachedLeaderboardData();
    if (cached) {
      gLeaderboardCache = cached;
      gLeaderboardCacheTs = Number(sessionStorage.getItem(LEADERBOARD_CACHE_TS_KEY) || Date.now());
      if (podiumEl) renderLeaderboard(cached);
      return;
    }
  }

  if (gLeaderboardLoading && !fresh) return;
  gLeaderboardLoading = true;
  const reqSeq = ++gLeaderboardFetchSeq;

  // Zero-flicker guarantee: only show initial skeleton if no leaderboard DOM exists yet and not silent
  const hadDom = hasRenderedLeaderboardDom();
  const retryBox = document.getElementById("lbRetryBox");
  const retryMsg = document.getElementById("lbRetryMsg");
  if (retryBox) retryBox.hidden = true;
  if (podiumEl && !silent && !hadDom) {
    podiumEl.setAttribute("aria-busy", "true");
    podiumEl.innerHTML = `
      <div class="dth-skeleton dth-skeleton-card" aria-hidden="true"></div>
      <div class="dth-skeleton dth-skeleton-card" aria-hidden="true"></div>
      <div class="dth-skeleton dth-skeleton-card" aria-hidden="true"></div>
    `;
  }

  let timerId = null;
  try {
    const fetchOpts = {};
    if (typeof AbortController !== "undefined") {
      const controller = new AbortController();
      fetchOpts.signal = controller.signal;
      timerId = setTimeout(() => controller.abort(), 12000);
    }
    const reqUrl = `/api/public/leaderboard?period=${encodeURIComponent(gLeaderboardPeriod)}${fresh ? "&fresh=1" : ""}`;
    const { res, data } = await safeFetchJson(reqUrl, fetchOpts);
    if (!res.ok || !data || data.success === false) {
      throw new Error((data && data.msg) || "Không thể tải bảng xếp hạng lúc này.");
    }
    if (reqSeq !== gLeaderboardFetchSeq) return;
    gLeaderboardCache = data;
    gLeaderboardCacheTs = Date.now();
    if (canPersistPassiveStorage()) {
      try {
        sessionStorage.setItem(LEADERBOARD_CACHE_DATA_KEY, JSON.stringify(data));
        sessionStorage.setItem(LEADERBOARD_CACHE_TS_KEY, String(gLeaderboardCacheTs));
      } catch (_) {}
    }
    if (podiumEl) {
      renderLeaderboard(data);
    } else {
      updateLeaderboardTimestampEl(data.updated_at);
    }
  } catch (err) {
    // Keep existing DOM intact on silent/background poll failure (zero flicker!)
    if (silent || hadDom || !podiumEl) return;
    podiumEl.removeAttribute("aria-busy");
    if (listEl) {
      listEl.style.display = "none";
      listEl.innerHTML = "";
    }
    const errMsg = err && err.name === "AbortError"
      ? "Kết nối quá thời gian (12 giây). Vui lòng thử lại!"
      : ((err && err.message) || "Không thể tải bảng xếp hạng lúc này.");
    if (retryBox) {
      podiumEl.innerHTML = "";
      if (retryMsg) retryMsg.textContent = errMsg;
      retryBox.hidden = false;
    } else {
      podiumEl.innerHTML = `
        <div class="empty-state lb-full-span dth-empty-state">
          <i class="fa-solid fa-triangle-exclamation text-pink"></i>
          <p>${lbEscapeHtml(errMsg)}</p>
          <button type="button" class="btn-primary-gradient lb-retry-btn" data-action="top-retry">
            <i class="fa-solid fa-rotate-right"></i> <span>Thử lại</span>
          </button>
        </div>
      `;
    }
  } finally {
    if (timerId) clearTimeout(timerId);
    if (podiumEl) podiumEl.removeAttribute("aria-busy");
    if (reqSeq === gLeaderboardFetchSeq) {
      gLeaderboardLoading = false;
    }
  }
}

function switchLeaderboardPeriod(period) {
  const next = period === "all_time" ? "all_time" : "month";
  gLeaderboardPeriod = next;

  const btnMonth = document.getElementById("btnLbPeriodMonth");
  const btnAll = document.getElementById("btnLbPeriodAll");
  if (btnMonth) {
    btnMonth.classList.toggle("active", next === "month");
    btnMonth.setAttribute("aria-selected", next === "month" ? "true" : "false");
  }
  if (btnAll) {
    btnAll.classList.toggle("active", next === "all_time");
    btnAll.setAttribute("aria-selected", next === "all_time" ? "true" : "false");
  }

  const cached = gLeaderboardCache || getCachedLeaderboardData();
  if (cached) {
    gLeaderboardCache = cached;
    if (!gLeaderboardCacheTs) {
      gLeaderboardCacheTs = Number(sessionStorage.getItem(LEADERBOARD_CACHE_TS_KEY) || Date.now());
    }
    renderLeaderboard(cached);
    return;
  }
  loadLeaderboardIfNeeded(false);
}

function pulseLeaderboardRowChanged(el) {
  if (!el || !el.classList) return;
  el.classList.remove("lb-row-changed");
  // Trigger reflow only on changed elements to restart 1200ms champagne pulse
  void el.offsetWidth;
  el.classList.add("lb-row-changed");
  if (el._lbPulseTimer) clearTimeout(el._lbPulseTimer);
  el._lbPulseTimer = setTimeout(() => {
    el.classList.remove("lb-row-changed");
    el._lbPulseTimer = null;
  }, 1200);
}

function renderLeaderboard(data) {
  const podiumEl = document.getElementById("lbPodium");
  const listEl = document.getElementById("lbList");
  const metaEl = document.getElementById("lbPeriodMeta");
  const retryBox = document.getElementById("lbRetryBox");
  if (retryBox) retryBox.hidden = true;
  if (!podiumEl || !listEl) return;
  if (typeof podiumEl.removeAttribute === "function") {
    podiumEl.removeAttribute("aria-busy");
  }
  const formatLbSpent = (vnd) => {
    const num = Number(vnd || 0);
    if (typeof formatDthPrice === "function") return formatDthPrice(num);
    return `${num.toLocaleString("vi-VN")}đ`;
  };
  const isAltCurrency = Boolean(
    typeof window !== "undefined" &&
      window.DTHCurrency &&
      typeof window.DTHCurrency.getCurrency === "function" &&
      window.DTHCurrency.getCurrency() !== "VND"
  );

  if (typeof updateLeaderboardTimestampEl === "function") {
    updateLeaderboardTimestampEl(data && data.updated_at);
  } else {
    const timeEl = document.getElementById("lbUpdatedAt");
    if (timeEl && data && data.updated_at) {
      timeEl.textContent = String(data.updated_at);
    }
  }

  const periodKey = gLeaderboardPeriod === "all_time" ? "all_time" : "month";
  const entries = periodKey === "all_time"
    ? (Array.isArray(data.all_time) ? data.all_time : [])
    : (Array.isArray(data.month) ? data.month : []);

  if (metaEl) {
    const label = periodKey === "all_time"
      ? "Tổng chi tiêu tích lũy toàn thời gian từ các đơn hàng thành công"
      : `Bảng đua Top ${data.month_label || "tháng hiện tại"} • Cập nhật từ đơn hàng thành công`;
    metaEl.textContent = label;
  }

  const snapStore = (typeof gLeaderboardPrevSnapshot !== "undefined" && gLeaderboardPrevSnapshot)
    ? gLeaderboardPrevSnapshot
    : null;
  const prevSnap = snapStore ? snapStore[periodKey] : null;
  const nextSnap = new Map();
  const changedPhones = new Set();

  entries.forEach((item, idx) => {
    const phoneKey = String(item.masked_phone || "").trim();
    if (!phoneKey) return;
    const spend = Number(item.total_spent || 0);
    const rank = Number(item.rank || idx + 1);
    nextSnap.set(phoneKey, { spend, rank });
    if (prevSnap instanceof Map) {
      const prev = prevSnap.get(phoneKey);
      if (prev) {
        if (spend > prev.spend || rank < prev.rank) {
          changedPhones.add(phoneKey);
        }
      } else if (prevSnap.size > 0) {
        changedPhones.add(phoneKey);
      }
    }
  });
  if (snapStore) {
    snapStore[periodKey] = nextSnap;
  }

  if (!entries.length) {
    podiumEl.innerHTML = `
      <div class="empty-state lb-full-span">
        <i class="fa-solid fa-trophy text-gold"></i>
        <p>Chưa có dữ liệu xếp hạng trong kỳ này. Hãy là người đầu tiên lên bảng vàng!</p>
      </div>
    `;
    listEl.style.display = "none";
    listEl.innerHTML = "";
    return;
  }

  const top3 = entries.slice(0, 3);
  const rankMeta = {
    1: { label: "TOP 1 • QUÁN QUÂN", icon: "fa-crown", medal: "🥇" },
    2: { label: "TOP 2 • Á QUÂN", icon: "fa-medal", medal: "🥈" },
    3: { label: "TOP 3 • HẠNG BA", icon: "fa-award", medal: "🥉" }
  };

  const hasRealDom = typeof podiumEl.querySelectorAll === "function" && typeof document.createElement === "function";
  const existingPodiumCards = hasRealDom
    ? Array.from(podiumEl.querySelectorAll(":scope > .lb-podium-card"))
    : [];

  if (hasRealDom && existingPodiumCards.length === 3) {
    // In-place zero-flicker update for Top 3 podium cards
    [1, 2, 3].forEach((slotRank, idx) => {
      const item = top3.find((e) => Number(e.rank) === slotRank) || top3[slotRank - 1] || null;
      const rm = rankMeta[slotRank] || { label: `TOP ${slotRank}`, icon: "fa-star", medal: "🏅" };
      const card = existingPodiumCards[idx];
      if (!item) {
        const placeholderHtml = `
          <div class="lb-podium-rank-badge"><i class="fa-solid ${rm.icon}"></i> ${rm.label}</div>
          <div class="lb-podium-avatar"><i class="fa-solid ${rm.icon}"></i></div>
          <div class="lb-podium-placeholder-title">${rm.medal} Top ${slotRank}</div>
          <div class="lb-podium-placeholder-desc">Vị trí đang chờ chủ nhân tiếp theo!</div>
        `;
        card.className = `lb-podium-card rank-${slotRank} is-placeholder`;
        card.setAttribute("aria-label", `Top ${slotRank} đang trống`);
        delete card.dataset.maskedPhone;
        if (card.innerHTML !== placeholderHtml) card.innerHTML = placeholderHtml;
        return;
      }

      const phoneStr = String(item.masked_phone || "***");
      const spentVnd = Number(item.total_spent || 0);
      const spentFmt = isAltCurrency
        ? formatLbSpent(spentVnd)
        : (item.total_spent_formatted || formatLbSpent(spentVnd));
      const ordersCnt = Number(item.order_count || 0);
      const vipName = item.vip_tier || "Thành Viên";
      const vipPct = Number(item.vip_discount_pct || 0);
      const vipText = `${vipName}${vipPct > 0 ? ` (-${vipPct}%)` : ""}`;

      if (!card.classList.contains("is-placeholder") && card.querySelector(".lb-podium-phone")) {
        card.dataset.maskedPhone = phoneStr;
        const phoneEl = card.querySelector(".lb-podium-phone");
        const amtEl = card.querySelector(".lb-podium-amount");
        const metaCntEl = card.querySelector(".lb-podium-meta");
        const vipSpanEl = card.querySelector(".lb-vip-chip span");
        if (phoneEl && phoneEl.textContent !== phoneStr) phoneEl.textContent = phoneStr;
        if (amtEl) {
          amtEl.dataset.vnd = String(spentVnd);
          if (amtEl.textContent !== spentFmt) amtEl.textContent = spentFmt;
        }
        const metaTxt = `${ordersCnt} đơn thành công`;
        if (metaCntEl && metaCntEl.textContent !== metaTxt) metaCntEl.textContent = metaTxt;
        if (vipSpanEl && vipSpanEl.textContent !== vipText) vipSpanEl.textContent = vipText;
      } else {
        card.className = `lb-podium-card rank-${slotRank}`;
        card.removeAttribute("aria-label");
        card.dataset.maskedPhone = phoneStr;
        card.innerHTML = `
          <div class="lb-podium-rank-badge"><i class="fa-solid ${rm.icon}"></i> ${rm.label}</div>
          <div class="lb-podium-avatar"><i class="fa-solid ${rm.icon}"></i></div>
          <div class="lb-podium-phone">${lbEscapeHtml(phoneStr)}</div>
          <div class="lb-podium-amount" data-vnd="${spentVnd}">${lbEscapeHtml(spentFmt)}</div>
          <div class="lb-podium-meta">${ordersCnt} đơn thành công</div>
          <div class="lb-vip-chip">
            <i class="fa-solid fa-gem"></i>
            <span>${lbEscapeHtml(vipText)}</span>
          </div>
        `;
      }

      if (changedPhones.has(phoneStr) && typeof pulseLeaderboardRowChanged === "function") {
        pulseLeaderboardRowChanged(card);
      }
    });
  } else {
    const podiumSlots = [1, 2, 3].map((slotRank) => {
      const item = top3.find((e) => Number(e.rank) === slotRank) || top3[slotRank - 1] || null;
      const rm = rankMeta[slotRank] || { label: `TOP ${slotRank}`, icon: "fa-star", medal: "🏅" };
      if (!item) {
        return `
          <div class="lb-podium-card rank-${slotRank} is-placeholder" aria-label="Top ${slotRank} đang trống">
            <div class="lb-podium-rank-badge"><i class="fa-solid ${rm.icon}"></i> ${rm.label}</div>
            <div class="lb-podium-avatar"><i class="fa-solid ${rm.icon}"></i></div>
            <div class="lb-podium-placeholder-title">${rm.medal} Top ${slotRank}</div>
            <div class="lb-podium-placeholder-desc">Vị trí đang chờ chủ nhân tiếp theo!</div>
          </div>
        `;
      }
      const phoneStr = String(item.masked_phone || "***");
      const spentVnd = Number(item.total_spent || 0);
      const spentFmt = isAltCurrency
        ? formatLbSpent(spentVnd)
        : (item.total_spent_formatted || formatLbSpent(spentVnd));
      const ordersCnt = Number(item.order_count || 0);
      const vipName = item.vip_tier || "Thành Viên";
      const vipPct = Number(item.vip_discount_pct || 0);
      const changedCls = changedPhones.has(phoneStr) ? " lb-row-changed" : "";
      return `
        <div class="lb-podium-card rank-${slotRank}${changedCls}" data-masked-phone="${lbEscapeHtml(phoneStr)}">
          <div class="lb-podium-rank-badge"><i class="fa-solid ${rm.icon}"></i> ${rm.label}</div>
          <div class="lb-podium-avatar"><i class="fa-solid ${rm.icon}"></i></div>
          <div class="lb-podium-phone">${lbEscapeHtml(phoneStr)}</div>
          <div class="lb-podium-amount" data-vnd="${spentVnd}">${lbEscapeHtml(spentFmt)}</div>
          <div class="lb-podium-meta">${ordersCnt} đơn thành công</div>
          <div class="lb-vip-chip">
            <i class="fa-solid fa-gem"></i>
            <span>${lbEscapeHtml(vipName)}${vipPct > 0 ? ` (-${vipPct}%)` : ""}</span>
          </div>
        </div>
      `;
    });
    podiumEl.innerHTML = podiumSlots.join("");
    if (hasRealDom && changedPhones.size > 0 && typeof pulseLeaderboardRowChanged === "function") {
      podiumEl.querySelectorAll(".lb-podium-card.lb-row-changed").forEach((c) => pulseLeaderboardRowChanged(c));
    }
  }

  // In-place zero-flicker update for Top 4 – Top 10 rows
  const rest = entries.slice(3, 10);
  if (rest.length > 0) {
    listEl.style.display = "block";
    if (hasRealDom && typeof listEl.querySelector === "function") {
      let headerEl = listEl.querySelector(":scope > .lb-list-header");
      if (!headerEl) {
        headerEl = document.createElement("div");
        headerEl.className = "lb-list-header";
        listEl.innerHTML = "";
        listEl.appendChild(headerEl);
      }
      headerEl.innerHTML = `
        <span><i class="fa-solid fa-ranking-star text-gold"></i> Top 4 – Top 10 Đại Gia</span>
        <span style="font-size: 0.78rem; color: var(--text-muted); font-weight: 600;">${rest.length} hạng</span>
      `;

      const existingRows = Array.from(listEl.querySelectorAll(":scope > .lb-list-row"));
      rest.forEach((item, idx) => {
        const phoneStr = String(item.masked_phone || "***");
        const spentVnd = Number(item.total_spent || 0);
        const spentFmt = isAltCurrency
          ? formatLbSpent(spentVnd)
          : (item.total_spent_formatted || formatLbSpent(spentVnd));
        const vipName = item.vip_tier || "Thành Viên";
        const vipPct = Number(item.vip_discount_pct || 0);
        const vipText = `${vipName}${vipPct > 0 ? ` (-${vipPct}%)` : ""}`;
        const rankTxt = `#${Number(item.rank || idx + 4)}`;
        const ordersTxt = `${Number(item.order_count || 0)} đơn`;

        let row = existingRows[idx];
        if (row && row.querySelector(".lb-list-phone")) {
          row.dataset.maskedPhone = phoneStr;
          const rEl = row.querySelector(".lb-list-rank");
          const pEl = row.querySelector(".lb-list-phone");
          const oEl = row.querySelector(".lb-list-sub > span:first-child");
          const vEl = row.querySelector(".lb-vip-chip");
          const sEl = row.querySelector(".lb-list-spent");
          if (rEl && rEl.textContent !== rankTxt) rEl.textContent = rankTxt;
          if (pEl && pEl.textContent !== phoneStr) pEl.textContent = phoneStr;
          if (oEl && oEl.textContent !== ordersTxt) oEl.textContent = ordersTxt;
          if (vEl && vEl.textContent !== vipText) vEl.textContent = vipText;
          if (sEl) {
            sEl.dataset.vnd = String(spentVnd);
            if (sEl.textContent !== spentFmt) sEl.textContent = spentFmt;
          }
        } else {
          row = document.createElement("div");
          row.className = "lb-list-row";
          row.dataset.maskedPhone = phoneStr;
          row.innerHTML = `
            <div class="lb-list-rank">${lbEscapeHtml(rankTxt)}</div>
            <div class="lb-list-user">
              <div class="lb-list-phone">${lbEscapeHtml(phoneStr)}</div>
              <div class="lb-list-sub">
                <span>${lbEscapeHtml(ordersTxt)}</span>
                <span>•</span>
                <span class="lb-vip-chip">${lbEscapeHtml(vipText)}</span>
              </div>
            </div>
            <div class="lb-list-spent" data-vnd="${spentVnd}">${lbEscapeHtml(spentFmt)}</div>
          `;
          listEl.appendChild(row);
        }

        if (changedPhones.has(phoneStr) && typeof pulseLeaderboardRowChanged === "function") {
          pulseLeaderboardRowChanged(row);
        }
      });

      for (let j = rest.length; j < existingRows.length; j += 1) {
        existingRows[j].remove();
      }
    } else {
      listEl.innerHTML = `
        <div class="lb-list-header">
          <span><i class="fa-solid fa-ranking-star text-gold"></i> Top 4 – Top 10 Đại Gia</span>
          <span style="font-size: 0.78rem; color: var(--text-muted); font-weight: 600;">${rest.length} hạng</span>
        </div>
        ${rest.map((item) => {
          const phoneStr = String(item.masked_phone || "***");
          const spentVnd = Number(item.total_spent || 0);
          const spentFmt = isAltCurrency
            ? formatLbSpent(spentVnd)
            : (item.total_spent_formatted || formatLbSpent(spentVnd));
          const vipName = item.vip_tier || "Thành Viên";
          const vipPct = Number(item.vip_discount_pct || 0);
          return `
            <div class="lb-list-row" data-masked-phone="${lbEscapeHtml(phoneStr)}">
              <div class="lb-list-rank">#${Number(item.rank || 0)}</div>
              <div class="lb-list-user">
                <div class="lb-list-phone">${lbEscapeHtml(phoneStr)}</div>
                <div class="lb-list-sub">
                  <span>${Number(item.order_count || 0)} đơn</span>
                  <span>•</span>
                  <span class="lb-vip-chip">${lbEscapeHtml(vipName)}${vipPct > 0 ? ` (-${vipPct}%)` : ""}</span>
                </div>
              </div>
              <div class="lb-list-spent" data-vnd="${spentVnd}">${lbEscapeHtml(spentFmt)}</div>
            </div>
          `;
        }).join("")}
      `;
    }
  } else {
    listEl.style.display = "none";
    listEl.innerHTML = "";
  }
}

async function lookupMyLeaderboardRank() {
  const input = document.getElementById("lbLookupPhone");
  const resultEl = document.getElementById("lbPersonalResult");
  const btn = document.getElementById("btnLbLookup");
  if (!input || !resultEl) return;

  const phone = input.value.trim();
  const digits = phone.replace(/\D+/g, "");
  if (digits.length < 9) {
    showToast("Vui lòng nhập số Zalo hợp lệ (từ 9 chữ số) để tra cứu hạng!", "warning");
    input.focus();
    return;
  }

  const origHtml = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang tra...</span>';
  }
  resultEl.style.display = "block";
  resultEl.innerHTML = `<div style="text-align:center;color:var(--text-muted);font-size:0.88rem;"><i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra thứ hạng VIP của bạn...</div>`;

  try {
    const { res, data } = await safeFetchJson(`/api/public/leaderboard?phone=${encodeURIComponent(phone)}`);
    if (!res.ok || !data || !data.me) {
      throw new Error((data && data.msg) || "Không thể tra cứu thứ hạng lúc này.");
    }
    const me = data.me;
    const mRank = me.month && me.month.rank ? `#${me.month.rank}` : "Chưa vào BXH";
    const aRank = me.all_time && me.all_time.rank ? `#${me.all_time.rank}` : "Chưa vào BXH";
    const aVnd = me.all_time && me.all_time.total_spent != null ? Number(me.all_time.total_spent) : null;
    const mVnd = me.month && me.month.total_spent != null ? Number(me.month.total_spent) : null;
    const nVnd = me.next_tier_needed != null ? Number(me.next_tier_needed) : null;
    const aSpent = aVnd !== null ? formatDthPrice(aVnd) : ((me.all_time && me.all_time.total_spent_formatted) || formatDthPrice(0));
    const mSpent = mVnd !== null ? formatDthPrice(mVnd) : ((me.month && me.month.total_spent_formatted) || formatDthPrice(0));
    const nSpent = nVnd !== null ? formatDthPrice(nVnd) : (me.next_tier_needed_formatted || formatDthPrice(0));
    const pct = Math.min(100, Math.max(0, Number(me.progress_pct || 0)));
    const nextHint = me.next_tier_name
      ? `Cần thêm <strong ${nVnd !== null ? `data-vnd="${nVnd}"` : ""}>${lbEscapeHtml(nSpent)}</strong> để đạt hạng <strong>${lbEscapeHtml(me.next_tier_name)}</strong>.`
      : `Bạn đã đạt hạng VIP cao nhất của hệ thống! 🎉`;

    resultEl.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
        <div style="font-weight:800;color:var(--text-primary);font-size:0.95rem;">
          <i class="fa-solid fa-user-shield text-gold"></i> Tài khoản: <code>${lbEscapeHtml(me.masked_phone || "***")}</code>
        </div>
        <span class="lb-vip-chip">
          <i class="fa-solid fa-gem"></i>
          <span>${lbEscapeHtml(me.vip_tier || "Thành Viên")}${Number(me.vip_discount_pct || 0) > 0 ? ` (Giảm ${Number(me.vip_discount_pct)}%)` : ""}</span>
        </span>
      </div>
      <div class="lb-personal-grid">
        <div class="lb-personal-stat">
          <div class="lb-personal-stat-label">Hạng Tháng Này</div>
          <div class="lb-personal-stat-val text-gold">${lbEscapeHtml(mRank)}</div>
        </div>
        <div class="lb-personal-stat">
          <div class="lb-personal-stat-label">Chi Tiêu Tháng Này</div>
          <div class="lb-personal-stat-val" ${mVnd !== null ? `data-vnd="${mVnd}"` : ""}>${lbEscapeHtml(mSpent)}</div>
        </div>
        <div class="lb-personal-stat">
          <div class="lb-personal-stat-label">Hạng Toàn Thời Gian</div>
          <div class="lb-personal-stat-val text-cyan">${lbEscapeHtml(aRank)}</div>
        </div>
        <div class="lb-personal-stat">
          <div class="lb-personal-stat-label">Tổng Chi Tiêu Tích Lũy</div>
          <div class="lb-personal-stat-val text-gold" ${aVnd !== null ? `data-vnd="${aVnd}"` : ""}>${lbEscapeHtml(aSpent)}</div>
        </div>
      </div>
      <div>
        <div style="display:flex;justify-content:space-between;font-size:0.8rem;font-weight:700;color:var(--text-secondary);">
          <span>Tiến độ lên hạng VIP</span>
          <span>${pct}%</span>
        </div>
        <div class="lb-progress-track">
          <div class="lb-progress-fill" style="width:${pct}%;"></div>
        </div>
        <div class="lb-next-hint">${nextHint}</div>
      </div>
    `;
  } catch (err) {
    resultEl.innerHTML = `<div style="color:var(--text-tint-rose);font-size:0.88rem;font-weight:700;"><i class="fa-solid fa-circle-exclamation"></i> ${lbEscapeHtml(err.message || "Lỗi tra cứu thứ hạng.")}</div>`;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
    }
  }
}

window.loadLeaderboardIfNeeded = loadLeaderboardIfNeeded;
window.switchLeaderboardPeriod = switchLeaderboardPeriod;
window.lookupMyLeaderboardRank = lookupMyLeaderboardRank;

// ==========================================================================
// STRATEGIC PART 1: SMART TARGET MEMORY (0 API), 1-CLICK REORDER & TOOLS CTA
// ==========================================================================
const SmartTargetMemory = (function () {
  const STORAGE_KEY = "dth_smart_targets_v1";
  const MAX_PER_BUCKET = 5;
  const MAX_ZALO_CHIPS = 2;
  const BUCKETS = ["lq_uids", "locket_users", "mxh_links", "zalo_phones"];

  function readStore() {
    const empty = { lq_uids: [], locket_users: [], mxh_links: [], zalo_phones: [] };
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return empty;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return empty;
      BUCKETS.forEach((b) => {
        empty[b] = Array.isArray(parsed[b])
          ? parsed[b].filter((x) => x && typeof x === "object" && String(x.value || "").trim() && (b !== "zalo_phones" || validateVnZaloValue(x.value).ok)).slice(0, MAX_PER_BUCKET)
          : [];
      });
      return empty;
    } catch (_) {
      return empty;
    }
  }

  function writeStore(store) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
    } catch (_) {}
  }

  function detectMxhPlatformMeta(linkVal, hintPlat) {
    const key = detectMxhPlatformFromUrl(linkVal, hintPlat);
    const shortMap = {
      tiktok: "TikTok",
      facebook: "FB",
      instagram: "IG",
      youtube: "YT",
      telegram: "TG",
      threads: "Threads",
      twitter: "X",
      shopee: "Shopee",
      locket: "Locket",
    };
    if (key && shortMap[key]) {
      return {
        key,
        iconClass: MXH_PLATFORM_ICONS[key] || "fa-solid fa-link",
        short: shortMap[key],
      };
    }
    return { key: "mxh", iconClass: "fa-solid fa-link", short: "MXH" };
  }

  function formatMxhShortLabel(urlStr) {
    const clean = String(urlStr || "").trim().replace(/^https?:\/\/(?:www\.|m\.|vm\.|vt\.|web\.|mobile\.|music\.|vn\.|s\.)?/i, "");
    const parts = clean.split("/").filter(Boolean);
    const tail = parts.length >= 2 ? parts[1] : (parts[0] || clean);
    const trimmed = tail.split("?")[0];
    return trimmed.length > 22 ? `${trimmed.slice(0, 20)}…` : trimmed;
  }

  function remember(bucket, entry) {
    if (!BUCKETS.includes(bucket) || !entry) return;
    let val = String(entry.value || "").trim();
    if (!val || val.toUpperCase() === "GIFT_PENDING") return;
    if (bucket === "zalo_phones") {
      const valid = validateVnZaloValue(val);
      if (!valid.ok) return;
      val = valid.normalized;
    } else if (bucket === "lq_uids") {
      if (!/^\d{6,22}$/.test(val)) return;
    } else if (bucket === "locket_users") {
      val = val.replace(/^@+/, "").trim();
      if (!val) return;
    }
    const store = readStore();
    const list = store[bucket] || [];
    const normKey = val.toLowerCase();
    const existing = list.find((it) => String(it.value || "").trim().toLowerCase() === normKey);
    const mergedLabel = bucket === "zalo_phones" ? val : String(entry.label || (existing && existing.label) || "").trim().slice(0, 48);
    const mergedPlat = String(entry.platform || (existing && existing.platform) || "").trim().toLowerCase();
    const nextItem = {
      value: val,
      label: mergedLabel,
      platform: mergedPlat,
      ts: Date.now(),
    };
    store[bucket] = [nextItem, ...list.filter((it) => String(it.value || "").trim().toLowerCase() !== normKey)].slice(0, MAX_PER_BUCKET);
    writeStore(store);
    renderBucket(bucket);
  }

  function remove(bucket, value) {
    if (!BUCKETS.includes(bucket)) return;
    const normKey = String(value || "").trim().toLowerCase();
    const store = readStore();
    store[bucket] = (store[bucket] || []).filter((it) => String(it.value || "").trim().toLowerCase() !== normKey);
    writeStore(store);
    renderBucket(bucket);
  }

  function clearBucket(bucket) {
    if (!BUCKETS.includes(bucket)) return;
    const store = readStore();
    store[bucket] = [];
    writeStore(store);
    renderBucket(bucket);
  }

  function captureFromCartItem(item) {
    if (!item || typeof item !== "object" || item.is_gift) return;
    const svc = String(item.service_type || "").toLowerCase();
    if (svc === "hotlike" && item.uid) {
      remember("lq_uids", { value: item.uid, label: item.player_name || "" });
    } else if (svc === "locket" && (item.username || item.target)) {
      remember("locket_users", { value: item.username || item.target, label: item.display_name || "" });
    } else if (svc === "mxh" && (item.link || item.target)) {
      const linkVal = item.link || item.target;
      remember("mxh_links", { value: linkVal, label: formatMxhShortLabel(linkVal), platform: item.platform || "" });
    }
    const curZalo =
      (document.getElementById("hotLikeZalo")?.value || "").trim() ||
      (document.getElementById("csZaloInput")?.value || "").trim() ||
      (document.getElementById("locketZaloInput")?.value || "").trim() ||
      (document.getElementById("mxhZaloInput")?.value || "").trim() ||
      (document.getElementById("premZaloInput")?.value || "").trim() ||
      (document.getElementById("cartZaloInput")?.value || "").trim();
    if (curZalo && curZalo.length >= 9) {
      remember("zalo_phones", { value: curZalo, label: curZalo });
    }
  }

  function ensureChipContainer(inputEl, bucket) {
    if (!inputEl) return null;
    const rawInputId = sanitizeSafeDomId(inputEl.id);
    const cid = rawInputId ? `smartChips_${bucket}_${rawInputId}` : "";
    let box = cid ? document.getElementById(cid) : null;
    const anchor = inputEl.closest(".input-with-action") || inputEl.closest(".dth-input-wrap") || inputEl;
    if (!box && !cid && anchor && anchor.nextElementSibling && anchor.nextElementSibling.classList.contains("smart-target-chips")) {
      box = anchor.nextElementSibling;
    }
    if (!box) {
      box = document.createElement("div");
      setSafeDomId(box, cid);
      box.className = "smart-target-chips";
      box.setAttribute("data-smart-bucket", bucket);
      if (rawInputId) {
        box.setAttribute("data-target-input", rawInputId);
      }
      if (anchor.parentNode) {
        anchor.parentNode.insertBefore(box, anchor.nextSibling);
      }
    } else {
      setSafeDomId(box, cid);
    }
    if (bucket === "zalo_phones") {
      box.classList.add("is-zalo-chips");
    }
    return box;
  }

  function applyChipToInput(inputEl, bucket, item) {
    if (!inputEl || !item) return;
    inputEl.value = item.value;
    inputEl.dispatchEvent(new Event("input", { bubbles: true }));
    inputEl.dispatchEvent(new Event("change", { bubbles: true }));

    if (bucket === "lq_uids" && inputEl.id === "hotLikeUid" && item.label) {
      const resBox = document.getElementById("hotLikeUidResult");
      if (resBox) {
        const esc = typeof escapeHtmlSafe === "function" ? escapeHtmlSafe : (v) => String(v ?? "");
        resBox.style.display = "block";
        resBox.innerHTML = `
          <div class="hotlike-uid-hero">
            <div class="hotlike-uid-avatar-badge"><i class="fa-solid fa-gamepad"></i></div>
            <div>
              <div class="hotlike-uid-player-name">${esc(item.label)}</div>
              <div class="hotlike-uid-sub">UID: <code>${esc(item.value)}</code> • Đã điền từ bộ nhớ nhanh</div>
            </div>
          </div>
        `;
      }
    } else if (bucket === "zalo_phones") {
      inputEl.dispatchEvent(new Event("blur", { bubbles: true }));
      if (typeof checkVipForInput === "function") {
        try { checkVipForInput(inputEl); } catch (_) {}
      }
    }
    inputEl.focus();
  }

  function formatChipText(bucket, item) {
    if (bucket === "lq_uids") {
      return item.label ? `🎮 ${item.label} (${item.value})` : `🎮 ${item.value}`;
    }
    if (bucket === "locket_users") {
      const handle = `@${String(item.value || "").replace(/^@+/, "")}`;
      // The handle is the verified identifier; avoid stale/profile display-name artefacts in chips.
      return `💛 ${handle}`;
    }
    if (bucket === "mxh_links") {
      const meta = detectMxhPlatformMeta(item.value, item.platform);
      const shortLbl = item.label || formatMxhShortLabel(item.value);
      return `${meta.short} • ${shortLbl}`;
    }
    return String(item.value || "").trim();
  }

  const BUCKET_TARGETS = {
    lq_uids: ["hotLikeUid"],
    locket_users: ["locketUserInput"],
    mxh_links: ["mxhLinkInput"],
    zalo_phones: [
      "hotLikeZalo",
      "csZaloInput",
      "locketZaloInput",
      "mxhZaloInput",
      "premZaloInput",
      "cartZaloInput",
      "lbLookupPhone",
    ],
  };

  function renderBucket(bucket) {
    const inputIds = BUCKET_TARGETS[bucket] || [];
    const items = readStore()[bucket] || [];
    const displayItems = bucket === "zalo_phones" ? items.slice(0, MAX_ZALO_CHIPS) : items;
    inputIds.forEach((id) => {
      const inputEl = document.getElementById(id);
      if (!inputEl) return;
      const box = ensureChipContainer(inputEl, bucket);
      if (!box) return;
      if (displayItems.length === 0) {
        box.innerHTML = "";
        box.hidden = true;
        return;
      }
      box.hidden = false;
      box.innerHTML = "";
      displayItems.forEach((item) => {
        const chip = document.createElement("span");
        chip.className = "smart-target-chip";

        const mainBtn = document.createElement("button");
        mainBtn.type = "button";
        mainBtn.className = "smart-target-chip-main";
        if (bucket === "mxh_links") {
          const meta = detectMxhPlatformMeta(item.value, item.platform);
          const iconEl = document.createElement("i");
          iconEl.className = meta.iconClass || "fa-solid fa-link";
          iconEl.setAttribute("aria-hidden", "true");
          const labelSpan = document.createElement("span");
          labelSpan.textContent = ` ${formatChipText(bucket, item)}`;
          mainBtn.append(iconEl, labelSpan);
        } else {
          mainBtn.textContent = formatChipText(bucket, item);
        }
        mainBtn.title = `Điền nhanh ${item.value}`;
        mainBtn.addEventListener("click", () => applyChipToInput(inputEl, bucket, item));

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "smart-target-chip-del";
        delBtn.setAttribute("aria-label", "Xóa gợi ý");
        delBtn.title = "Xóa gợi ý này";
        delBtn.textContent = "×";
        delBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          remove(bucket, item.value);
        });

        chip.append(mainBtn, delBtn);
        box.appendChild(chip);
      });

      if (bucket !== "zalo_phones" && displayItems.length >= 2) {
        const clearBtn = document.createElement("button");
        clearBtn.type = "button";
        clearBtn.className = "smart-target-clear-btn";
        clearBtn.textContent = "Xóa lịch sử lưu";
        clearBtn.addEventListener("click", () => clearBucket(bucket));
        box.appendChild(clearBtn);
      }
    });
  }

  function renderAll() {
    BUCKETS.forEach(renderBucket);
    stripInvalidDomIds(document);
  }

  function init() {
    try {
      const legacyZalo = localStorage.getItem("dth_last_zalo");
      if (legacyZalo && legacyZalo.trim().length >= 9 && readStore().zalo_phones.length === 0) {
        remember("zalo_phones", { value: legacyZalo.trim(), label: legacyZalo.trim() });
      }
    } catch (_) {}
    renderAll();

    // Capture Zalo phones smoothly when user submits any single-order form
    BUCKET_TARGETS.zalo_phones.forEach((id) => {
      const el = document.getElementById(id);
      if (el && el.dataset.smartBound !== "1") {
        el.dataset.smartBound = "1";
        el.addEventListener("change", () => {
          const v = String(el.value || "").trim();
          if (/^0\d{8,11}$/.test(v.replace(/\s+/g, ""))) {
            remember("zalo_phones", { value: v.replace(/\s+/g, ""), label: v.replace(/\s+/g, "") });
          }
        });
      }
    });
  }

  return {
    STORAGE_KEY,
    readStore,
    remember,
    remove,
    clearBucket,
    captureFromCartItem,
    renderBucket,
    renderAll,
    init,
  };
})();

window.SmartTargetMemory = SmartTargetMemory;

function buildCartItemFromLookupOrder(o) {
  if (!o || typeof o !== "object") return { ok: false, fallbackTab: "hotlike", reason: "Không đủ thông tin đơn hàng." };
  const svc = String(o.service_type || "").trim().toLowerCase();
  const enabledMap = window.gServicesEnabled || {};
  if (enabledMap[svc] === false) {
    return { ok: false, fallbackTab: "lookup", reason: "Dịch vụ này hiện đang tạm bảo trì." };
  }

  const rawTarget = String(o.uid || o.username || o.link || o.code || o.target || "").trim();
  const qty = Math.max(1, Number(o.quantity || 1));
  const estAmt = Number(o.item_amount || o.amount || 0);

  if (svc === "hotlike") {
    const svcKey = String(o.hotlike_type || o.package_id || o.package_type || "fire").trim().toLowerCase();
    const radio = document.querySelector(`input[name="hotLikeService"][value="${svcKey}"]`);
    if (!radio || radio.dataset.maintenance === "true") {
      return { ok: false, fallbackTab: "hotlike", target: rawTarget, quantity: qty, reason: "Gói Tăng Hot cũ tạm ngưng hoặc đang bảo trì — hãy chọn gói thay thế!" };
    }
    const minQ = Number(radio.dataset.minimum || 2000);
    const finalQty = Math.max(minQ, qty);
    const price = typeof computeHotlikeCartEstimate === "function" ? computeHotlikeCartEstimate(radio, finalQty) : estAmt;
    return {
      ok: true,
      item: {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        service_type: "hotlike",
        title: `${radio.dataset.name || o.package_name || "Tăng Hot Liên Quân"} (${finalQty.toLocaleString("vi-VN")} like)`,
        target: rawTarget,
        uid: rawTarget,
        service_key: svcKey,
        quantity: finalQty,
        raw_amount: price || estAmt,
        amount: price || estAmt,
      },
    };
  }

  if (svc === "chungsuc") {
    const pkgKey = String(o.package_id || o.package_type || "full_3_ruong").trim();
    const pkg = (typeof gChungSucPackages === "object" && gChungSucPackages) ? gChungSucPackages[pkgKey] : null;
    if (!pkg) {
      return { ok: false, fallbackTab: "chungsuc", target: rawTarget, quantity: qty, reason: "Gói Chung Sức cũ đã thay đổi — hãy chọn gói hiện hành!" };
    }
    const csAmt = Number(pkg.price || estAmt || 20000);
    return {
      ok: true,
      item: {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        service_type: "chungsuc",
        title: pkg.name || o.package_name || "Chung Sức Liên Quân",
        target: rawTarget,
        code: rawTarget,
        invite_code: rawTarget,
        package_id: pkgKey,
        quantity: qty,
        raw_amount: csAmt,
        amount: csAmt,
      },
    };
  }

  if (svc === "locket") {
    const pkgType = String(o.package_type || o.package_id || "with_dns").trim().toLowerCase() === "no_dns" ? "no_dns" : "with_dns";
    const card = document.querySelector(`.locket-pkg-item[data-pkg="${pkgType}"]`);
    const cleanU = typeof cleanLocketUser === "function" ? (cleanLocketUser(rawTarget) || rawTarget) : rawTarget;
    const pkgName = card?.dataset.name || o.package_name || (pkgType === "with_dns" ? "Giữ Gold (Vĩnh Viễn)" : "Không Giữ Gold");
    const lkAmt = Number(card?.dataset.price || estAmt || (pkgType === "with_dns" ? 30000 : 10000));
    return {
      ok: true,
      item: {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        service_type: "locket",
        title: `Locket Gold - ${pkgName}`,
        target: cleanU,
        username: cleanU,
        package_type: pkgType,
        package_id: pkgType,
        package_name: pkgName,
        quantity: 1,
        raw_amount: lkAmt,
        amount: lkAmt,
      },
    };
  }

  if (svc === "mxh") {
    const sid = String(o.service_id || o.package_id || "").trim();
    const allMxh = Array.isArray(gMxhServices) && gMxhServices.length > 0
      ? gMxhServices
      : (Array.isArray(window.gMxhServices) ? window.gMxhServices : []);
    const matched = sid ? allMxh.find((s) => String(s.service_id || s.id) === sid && s.active !== false && !isMxhServiceMaintenance(s)) : null;
    if (!sid || !matched) {
      return { ok: false, fallbackTab: "mxh", target: rawTarget, quantity: qty, reason: "Gói MXH cũ đã ngưng bán hoặc đang bảo trì — đã điền sẵn Link & số lượng để bạn chọn gói thay thế!" };
    }
    const perUnitRate = (matched.has_sale && Number(matched.sale_price) > 0)
      ? Number(matched.sale_price)
      : (
          Number(matched.price_per_unit || matched.unit_price || 0) ||
          (Number(matched.sale_price_per_1k || matched.price_per_1k || 0) / 1000)
        );
    const minQ = Math.max(1, Number(matched.min || matched.min_qty || 10));
    const maxQ = Number(matched.max || matched.max_qty || 0);
    const finalQty = (maxQ >= minQ) ? Math.min(maxQ, Math.max(minQ, qty)) : Math.max(minQ, qty);
    const afterSaleAmt = perUnitRate > 0 ? Math.max(1000, Math.round(perUnitRate * finalQty)) : estAmt;
    const mxhVipPct = Math.max(0, Math.min(50, Math.trunc(Number(window.gMxhVipDiscountPct) || 0)));
    const calcAmt = perUnitRate > 0 ? applyVipDiscountVnd(afterSaleAmt, mxhVipPct, 1000, 1000) : estAmt;
    return {
      ok: true,
      item: {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        service_type: "mxh",
        title: `${matched.name || o.package_name || "Dịch vụ MXH"} (${finalQty.toLocaleString("vi-VN")})`,
        target: rawTarget,
        link: rawTarget,
        service_id: sid || String(matched.service_id || ""),
        quantity: finalQty,
        raw_amount: calcAmt,
        amount: calcAmt,
      },
    };
  }

  if (svc === "premium") {
    const plat = String(o.platform || "").trim().toLowerCase();
    const pkgId = String(o.package_id || "").trim();
    const premMap = (typeof gPremiumServices === "object" && gPremiumServices) ? gPremiumServices : {};
    const svcObj = plat ? premMap[plat] : null;
    const pkgObj = svcObj && svcObj.packages && pkgId ? svcObj.packages[pkgId] : null;
    if (!svcObj || svcObj.active === false || !pkgObj || pkgObj.active === false) {
      return { ok: false, fallbackTab: "premium", target: rawTarget, quantity: 1, reason: "Gói Premium cũ hiện ngưng bán — mời bạn chọn gói thay thế trong Chợ Premium!" };
    }
    const premAmt = Number(pkgObj.price || estAmt || 0);
    return {
      ok: true,
      item: {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        service_type: "premium",
        title: `${svcObj.name || plat} - ${pkgObj.name || pkgId}`,
        target: rawTarget,
        platform: plat,
        package_id: pkgId,
        quantity: 1,
        raw_amount: premAmt,
        amount: premAmt,
      },
    };
  }

  return { ok: false, fallbackTab: "hotlike", reason: "Không hỗ trợ đặt lại loại đơn này." };
}

function redirectReorderFallback(built) {
  const tab = built.fallbackTab || "hotlike";
  if (typeof switchTab === "function") switchTab(tab);
  if (tab === "hotlike" && built.target) {
    const el = document.getElementById("hotLikeUid");
    if (el) { el.value = built.target; el.dispatchEvent(new Event("input", { bubbles: true })); }
    const qEl = document.getElementById("hotLikeQuantity");
    if (qEl && built.quantity) { qEl.value = String(built.quantity); qEl.dispatchEvent(new Event("input", { bubbles: true })); }
  } else if (tab === "chungsuc" && built.target) {
    const el = document.getElementById("csCodeInput");
    if (el) { el.value = built.target; el.dispatchEvent(new Event("input", { bubbles: true })); }
  } else if (tab === "locket" && built.target) {
    const el = document.getElementById("locketUserInput");
    if (el) { el.value = built.target; el.dispatchEvent(new Event("input", { bubbles: true })); }
  } else if (tab === "mxh" && built.target) {
    const el = document.getElementById("mxhLinkInput");
    if (el) { el.value = built.target; el.dispatchEvent(new Event("input", { bubbles: true })); }
    const qEl = document.getElementById("mxhQtyInput");
    if (qEl && built.quantity) { qEl.value = String(built.quantity); qEl.dispatchEvent(new Event("input", { bubbles: true })); }
  } else if (tab === "premium" && built.target) {
    const el = document.getElementById("premTargetInput");
    if (el) { el.value = built.target; el.dispatchEvent(new Event("input", { bubbles: true })); }
  }
  showToast(built.reason || "Gói cũ đã thay đổi, vui lòng chọn gói thay thế!", "warning");
}

async function ensureCatalogsForReorder(orderList) {
  const types = new Set(
    (Array.isArray(orderList) ? orderList : [])
      .map((it) => String(it && it.service_type || "").trim().toLowerCase())
      .filter(Boolean)
  );
  const loaders = [];
  if (types.has("mxh") && (!Array.isArray(gMxhServices) || gMxhServices.length === 0)) {
    loaders.push(ensureMxhServicesLoaded(false));
  }
  if (types.has("chungsuc") && (!gChungSucPackages || Object.keys(gChungSucPackages).length === 0)) {
    loaders.push(ensureChungSucPackagesLoaded(false));
  }
  if (types.has("premium") && (!gPremiumServices || Object.keys(gPremiumServices).length === 0)) {
    loaders.push(ensurePremiumServicesLoaded(false));
  }
  if (loaders.length > 0) {
    try { await Promise.all(loaders); } catch (_) {}
  }
}

async function reorderLookupItem(storeKey) {
  const o = window._dthLookupOrderStore ? window._dthLookupOrderStore.get(storeKey) : null;
  if (!o) {
    showToast("Không tìm thấy dữ liệu đơn hàng để đặt lại.", "error");
    return;
  }
  await ensureCatalogsForReorder([o]);
  const built = buildCartItemFromLookupOrder(o);
  if (!built.ok) {
    redirectReorderFallback(built);
    return;
  }
  const items = getCartItems();
  if (isNonGiftLocketCartItem(built.item)) {
    const normT = getLocketCartItemTarget(built.item);
    const matchingIndices = [];
    if (normT) {
      items.forEach((it, i) => {
        if (isNonGiftLocketCartItem(it) && getLocketCartItemTarget(it) === normT) {
          matchingIndices.push(i);
        }
      });
    }
    if (matchingIndices.length > 0) {
      const samePkgIdx = matchingIndices.find(
        (i) => getLocketCartItemPkgType(items[i]) === getLocketCartItemPkgType(built.item)
      );
      if (samePkgIdx !== undefined) {
        showToast(
          `Tài khoản @${normT} đã có trong giỏ hàng — mỗi tài khoản Locket chỉ cần mua 1 gói nâng cấp!`,
          "warning"
        );
        highlightCartItemRow(samePkgIdx);
        return;
      }
      const dupIdx = matchingIndices[0];
      items[dupIdx] = { ...items[dupIdx], ...built.item, updated_at: Date.now() };
      delete items[dupIdx].price;
      if (matchingIndices.length > 1) {
        for (let j = matchingIndices.length - 1; j >= 1; j--) {
          items.splice(matchingIndices[j], 1);
        }
      }
      window._dthCartItemErrors = {};
      saveCartItems(items);
      SmartTargetMemory.captureFromCartItem(items[dupIdx]);
      if (typeof renderCartBadge === "function") renderCartBadge();
      openCartModal();
      showToast(`Đã cập nhật gói Locket của @${normT} trong giỏ hàng!`, "success");
      return;
    }
  }
  if (items.length >= DTH_CART_MAX_ITEMS) {
    showToast(`Giỏ hàng đã đạt tối đa ${DTH_CART_MAX_ITEMS} món.`, "warning");
    openCartModal();
    return;
  }
  items.push(built.item);
  saveCartItems(items);
  SmartTargetMemory.captureFromCartItem(built.item);
  if (typeof renderCartBadge === "function") renderCartBadge();
  openCartModal();
  showToast(`Đã nạp "${built.item.title}" vào giỏ hàng — thanh toán ngay trong 1 chạm!`, "success");
}

async function reorderLookupBatch(storeKey) {
  const batchObj = window._dthLookupOrderStore ? window._dthLookupOrderStore.get(storeKey) : null;
  const childItems = batchObj && Array.isArray(batchObj.items) ? batchObj.items : [];
  if (!childItems.length) {
    showToast("Không tìm thấy danh sách món trong giỏ hàng này.", "error");
    return;
  }
  await ensureCatalogsForReorder(childItems);
  const items = getCartItems();
  let added = 0;
  let skipped = 0;
  let dupSkipped = 0;
  let firstDupIdx = -1;
  let firstDupTarget = "";
  let firstFallback = null;
  for (const child of childItems) {
    const built = buildCartItemFromLookupOrder(child);
    if (built.ok) {
      if (isNonGiftLocketCartItem(built.item)) {
        const normT = getLocketCartItemTarget(built.item);
        const dupIdx = normT
          ? items.findIndex((it) => isNonGiftLocketCartItem(it) && getLocketCartItemTarget(it) === normT)
          : -1;
        if (dupIdx !== -1) {
          if (getLocketCartItemPkgType(items[dupIdx]) !== getLocketCartItemPkgType(built.item)) {
            items[dupIdx] = { ...items[dupIdx], ...built.item, updated_at: Date.now() };
            delete items[dupIdx].price;
            SmartTargetMemory.captureFromCartItem(items[dupIdx]);
            added += 1;
          } else {
            dupSkipped += 1;
            if (firstDupIdx === -1) {
              firstDupIdx = dupIdx;
              firstDupTarget = normT;
            }
          }
          continue;
        }
      }
      if (items.length >= DTH_CART_MAX_ITEMS) break;
      items.push(built.item);
      SmartTargetMemory.captureFromCartItem(built.item);
      added += 1;
    } else {
      skipped += 1;
      if (!firstFallback) firstFallback = built;
    }
  }
  if (added > 0) {
    saveCartItems(items);
    if (typeof renderCartBadge === "function") renderCartBadge();
    openCartModal();
    showToast(
      skipped > 0
        ? `Đã nạp ${added} món vào giỏ (${skipped} món cũ đã ngưng bán).`
        : `Đã nạp toàn bộ ${added} món của giỏ cũ vào giỏ hàng!`,
      "success"
    );
  } else if (dupSkipped > 0) {
    showToast(
      `Tài khoản @${firstDupTarget} đã có trong giỏ hàng — mỗi tài khoản Locket chỉ cần mua 1 gói nâng cấp!`,
      "warning"
    );
    highlightCartItemRow(firstDupIdx);
  } else if (firstFallback) {
    redirectReorderFallback(firstFallback);
  }
}

function transferToolUidToMxh() {
  const info = window._dthLastExtractedUid || {};
  const fallbackVal = (document.getElementById("toolUidInput")?.value || "").trim() || (document.getElementById("toolUidVal")?.textContent || "").trim();
  const targetLink = String(info.canonical_url || info.clean_url || info.url || fallbackVal || info.object_id || "").trim();
  if (!targetLink) {
    showToast("Vui lòng trích xuất UID trước khi chuyển sang dịch vụ MXH.", "warning");
    return;
  }

  const targetPlat =
    normalizeMxhPlatformKey(info.detected_platform || info.platform || "") ||
    detectMxhPlatformFromUrl(targetLink, "") ||
    "facebook";
  const linkKind = String(info.link_kind || info.type || "").trim().toLowerCase();

  // Route Locket Gold links directly to #tab-locket with #locketUserInput pre-filled!
  if (targetPlat === "locket") {
    jumpToLocketTabWithUser(info.object_id || info.extracted_id || targetLink);
    return;
  }

  if (typeof switchTab === "function") switchTab("mxh");
  const desiredAction = pickAutoMxhActionForKind(targetPlat, linkKind);
  if (!switchMxhPlatformProgrammatically(targetPlat, desiredAction)) {
    const platBtn = document.querySelector(`#mxhPlatformFilter .platform-pill[data-platform="${targetPlat}"]`);
    if (platBtn) platBtn.click();
  }

  const mxhInput = document.getElementById("mxhLinkInput");
  if (mxhInput) {
    mxhInput.value = targetLink;
    SmartTargetMemory.remember("mxh_links", { value: targetLink, platform: targetPlat });
    if (typeof scheduleMxhLinkCheck === "function") {
      scheduleMxhLinkCheck(targetLink, { forceRefresh: false, immediate: true });
    } else {
      mxhInput.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }
  setTimeout(() => {
    const mxhPanel = document.getElementById("panel-mxh");
    if (mxhPanel && typeof mxhPanel.scrollIntoView === "function") {
      mxhPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    mxhInput?.focus();
  }, 120);
  const platDisplay = MXH_PLATFORM_LABELS[targetPlat] || targetPlat.toUpperCase();
  showToast(`Đã chuyển sang Buff MXH (${platDisplay}) và điền sẵn liên kết!`, "success");
}

// ============================================================================
// NO-COOKIE TRAFFIC ANALYTICS BEACON (Anti-Duplicate Lock + 180s Tab Throttle)
// ============================================================================
const TrafficBeacon = (() => {
  const VID_KEY = "dth_vid";
  const SID_KEY = "dth_sid";
  const VISIT_SENT_KEY = "dth_visit_sent_session";
  const LAST_TS_KEY = "dth_last_visit_ts";
  const LAST_TAB_KEY = "dth_last_visit_tab";
  const THROTTLE_MS = 180000; // Cờ phiên sessionStorage + mốc 180s bảo đảm mỗi phiên mở web chỉ gửi tối đa 1 lần
  let gVisitInFlight = false;
  let gPageLoadVisitSent = false;
  const gMem = Object.create(null);

  function genUuid() {
    try {
      if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID();
      }
    } catch (_) {}
    const rnd = () => Math.floor((1 + Math.random()) * 0x10000).toString(16).slice(1);
    return `${rnd()}${rnd()}-${rnd()}-4${rnd().slice(1)}-${rnd()}-${rnd()}${rnd()}${rnd()}`;
  }

  function getOrCreateVid() {
    if (!canPersistPassiveStorage()) return gMem[VID_KEY] || (gMem[VID_KEY] = genUuid());
    try {
      let vid = String(localStorage.getItem(VID_KEY) || "").trim();
      if (!/^[A-Za-z0-9_-]{8,64}$/.test(vid)) {
        vid = genUuid();
        localStorage.setItem(VID_KEY, vid);
      }
      return vid;
    } catch (_) {
      return genUuid();
    }
  }

  function detectDevice() {
    try {
      const ua = navigator.userAgent || "";
      if (/Mobi|Android|iPhone|iPad|iPod/i.test(ua)) return "mobile";
      if (window.innerWidth && window.innerWidth <= 768) return "mobile";
    } catch (_) {}
    return "desktop";
  }

  function getActiveTabKey() {
    try {
      return (
        document.documentElement.getAttribute("data-active-tab") ||
        new URLSearchParams(window.location.search || "").get("tab") ||
        "hotlike"
      ).toLowerCase();
    } catch (_) {
      return "hotlike";
    }
  }

  function sendPayload(payloadObj) {
    const body = JSON.stringify(payloadObj);
    try {
      if (navigator && typeof navigator.sendBeacon === "function") {
        const blob = new Blob([body], { type: "application/json" });
        if (navigator.sendBeacon("/api/public/visit", blob)) {
          gVisitInFlight = false;
          return true;
        }
      }
    } catch (_) {}
    try {
      fetch("/api/public/visit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        keepalive: true,
        credentials: "same-origin",
      })
        .catch(() => {})
        .finally(() => {
          gVisitInFlight = false;
        });
      return true;
    } catch (_) {
      gVisitInFlight = false;
      return false;
    }
  }

  function track(explicitTab, isTabSwitch = false) {
    if (document.hidden || gVisitInFlight || gPageLoadVisitSent || gPrivacyDataPurged || window.__dthPrivacyPurged) return false;
    const now = Date.now();
    const currentTab = String(explicitTab || getActiveTabKey() || "hotlike").toLowerCase();
    let isNewSession = false;
    const persist = canPersistPassiveStorage();
    const sGet = (k) => (persist ? sessionStorage.getItem(k) : (gMem[k] ?? null));
    const sSet = (k, v) => (persist ? sessionStorage.setItem(k, v) : (gMem[k] = String(v)));

    try {
      if (sGet(VISIT_SENT_KEY) === "1") {
        gPageLoadVisitSent = true;
        return false;
      }
      let sid = sGet(SID_KEY);
      if (!sid) {
        sid = genUuid();
        sSet(SID_KEY, sid);
        isNewSession = true;
      }
      const lastTs = Number(sGet(LAST_TS_KEY) || 0);
      const lastTab = String(sGet(LAST_TAB_KEY) || "").toLowerCase();

      if (lastTs > 0 && (isTabSwitch || now - lastTs < THROTTLE_MS || currentTab === lastTab)) {
        sSet(VISIT_SENT_KEY, "1");
        gPageLoadVisitSent = true;
        return false;
      }

      // Khóa đồng bộ & ghi sessionStorage TRƯỚC KHI gọi sendBeacon / fetch để chống bắn đúp
      gVisitInFlight = true;
      gPageLoadVisitSent = true;
      sSet(VISIT_SENT_KEY, "1");
      sSet(LAST_TS_KEY, String(now));
      sSet(LAST_TAB_KEY, currentTab);
    } catch (_) {
      if (gPageLoadVisitSent) return false;
      gVisitInFlight = true;
      gPageLoadVisitSent = true;
    }

    const payload = {
      vid: getOrCreateVid(),
      is_new_session: isNewSession,
      tab: currentTab,
      ref: String(document.referrer || "").slice(0, 500),
      qs: String(window.location.search || "").slice(0, 500),
      device: detectDevice(),
    };
    return sendPayload(payload);
  }

  return { track };
})();

// ============================================================================
// STOREFRONT GIFTCODE UNBOXING & MULTI-SERVICE REDEMPTION
// ============================================================================
const GiftCodePortal = (() => {
  let gCurrentInspect = null;
  let gSelectedItemId = "";

  const SERVICE_META = {
    hotlike: { icon: "🔥", fa: "fa-fire-flame-curved", label: "Tăng Hot LQ", placeholder: "Nhập UID Liên Quân (5–25 chữ số)", inputLabel: "UID Liên Quân nhận quà" },
    locket: { icon: "💛", fa: "fa-heart", label: "Locket Gold", placeholder: "Nhập Username Locket (không có @)", inputLabel: "Username Locket nhận quà" },
    mxh: { icon: "🚀", fa: "fa-rocket", label: "Mạng Xã Hội", placeholder: "Dán link bài viết / trang cá nhân cần nhận quà", inputLabel: "Link / ID Mạng Xã Hội" },
    chungsuc: { icon: "🎮", fa: "fa-gamepad", label: "Chung Sức LQ", placeholder: "Dán mã mời Chung Sức Liên Quân", inputLabel: "Mã mời Chung Sức" },
    premium: { icon: "👑", fa: "fa-crown", label: "Chợ Premium", placeholder: "Nhập Email hoặc tài khoản nhận gói Premium", inputLabel: "Email / Tài khoản nhận quà" },
  };

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showStatusAlert(msg, tone = "error") {
    const el = document.getElementById("giftCodeStatusAlert");
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.className = `gc-status-alert is-${tone}`;
    el.textContent = msg;
  }

  function getGiftCodeRewardKey(rw, fallbackServiceType = "") {
    const st = String(fallbackServiceType || (rw && rw.service_type) || "hotlike").toLowerCase();
    return String((rw && (rw.item_id || rw.id)) || st || "").trim();
  }

  function getActiveRewards() {
    if (!gCurrentInspect || !gCurrentInspect.giftcode) return [];
    const gc = gCurrentInspect.giftcode;
    const list = Array.isArray(gc.rewards) ? gc.rewards : [];
    if (gc.reward_mode === "ALL_SERVICES") return list;
    const chosen = list.find((r) => getGiftCodeRewardKey(r) === String(gSelectedItemId));
    return chosen ? [chosen] : (list[0] ? [list[0]] : []);
  }

  function renderDynamicTargetFields() {
    const container = document.getElementById("gcDynamicTargetFields");
    if (!container) return;
    const activeRewards = getActiveRewards();
    if (!activeRewards.length) {
      container.innerHTML = "";
      return;
    }

    container.innerHTML = activeRewards
      .map((rw) => {
        const st = String(rw.service_type || "hotlike").toLowerCase();
        const meta = SERVICE_META[st] || SERVICE_META.hotlike;
        const iid = getGiftCodeRewardKey(rw, st);
        const inputId = `gcTargetInput_${iid.replace(/[^A-Za-z0-9_-]/g, "_")}`;
        const previewId = `gcTargetPreview_${iid.replace(/[^A-Za-z0-9_-]/g, "_")}`;
        let checkBtnHtml = "";
        if (st === "hotlike") {
          checkBtnHtml = `<button type="button" class="btn-secondary gc-inline-check-btn" data-gc-check="hotlike" data-target-input="${esc(inputId)}" data-preview-el="${esc(previewId)}"><i class="fa-solid fa-user-check"></i> Check UID</button>`;
        } else if (st === "locket") {
          checkBtnHtml = `<button type="button" class="btn-secondary gc-inline-check-btn" data-gc-check="locket" data-target-input="${esc(inputId)}" data-preview-el="${esc(previewId)}"><i class="fa-solid fa-magnifying-glass"></i> Kiểm Tra</button>`;
        }
        return `
          <div class="gc-target-field" data-item-id="${esc(iid)}" data-service-type="${esc(st)}">
            <label for="${esc(inputId)}" class="gc-field-label">
              <span>${meta.icon}</span> ${esc(meta.inputLabel)} — <strong>${esc(rw.custom_label || rw.package_name)}</strong>
            </label>
            <div class="gc-target-input-row">
              <input type="text" id="${esc(inputId)}" class="form-input gc-target-input" data-gc-item-id="${esc(iid)}" data-gc-service="${esc(st)}" placeholder="${esc(meta.placeholder)}" required autocomplete="off">
              ${checkBtnHtml}
            </div>
            <div id="${esc(previewId)}" class="gc-target-preview" hidden></div>
          </div>
        `;
      })
      .join("");
  }

  function renderRewardsGrid() {
    const grid = document.getElementById("gcRewardsGrid");
    if (!grid || !gCurrentInspect || !gCurrentInspect.giftcode) return;
    const gc = gCurrentInspect.giftcode;
    const list = Array.isArray(gc.rewards) ? gc.rewards : [];
    const isAll = gc.reward_mode === "ALL_SERVICES";

    grid.innerHTML = list
      .map((rw) => {
        const st = String(rw.service_type || "hotlike").toLowerCase();
        const meta = SERVICE_META[st] || SERVICE_META.hotlike;
        const iid = getGiftCodeRewardKey(rw, st);
        const selected = isAll || String(gSelectedItemId) === iid;
        const qtyLabel = Number(rw.quantity || 1) > 1 ? `SL: ${Number(rw.quantity).toLocaleString("vi-VN")}` : "";
        return `
          <button type="button" class="gc-reward-item ${selected ? "is-selected" : ""} ${isAll ? "is-combo" : ""}" data-gc-select-item="${esc(iid)}" aria-pressed="${selected ? "true" : "false"}">
            <div class="gc-reward-item-top">
              <span class="gc-svc-tag">${meta.icon} ${esc(meta.label)}</span>
              <span class="gc-free-pill">MIỄN PHÍ 0đ</span>
            </div>
            <div class="gc-reward-item-name">${esc(rw.custom_label || rw.package_name)}</div>
            <div class="gc-reward-item-foot">
              <span class="gc-reward-qty">${esc(qtyLabel || rw.package_name || "")}</span>
              <span class="gc-select-indicator">
                ${isAll ? '<i class="fa-solid fa-circle-check"></i> Nhận kèm' : (selected ? '<i class="fa-solid fa-circle-dot"></i> Đang chọn' : '<i class="fa-regular fa-circle"></i> Chọn gói')}
              </span>
            </div>
          </button>
        `;
      })
      .join("");
  }

  function renderInspectResult(payload) {
    gCurrentInspect = payload;
    const gc = payload.giftcode || {};
    const card = document.getElementById("giftCodeRewardCard");
    const successCard = document.getElementById("giftCodeSuccessCard");
    if (successCard) successCard.hidden = true;
    if (!card) return;
    card.hidden = false;

    const list = Array.isArray(gc.rewards) ? gc.rewards : [];
    gSelectedItemId = list[0] ? getGiftCodeRewardKey(list[0]) : "";

    const setElText = (id, txt) => {
      const e = document.getElementById(id);
      if (e) e.textContent = txt;
    };
    setElText("gcDisplayCode", gc.code || "");
    setElText("gcRewardTitle", gc.title || "Quà Tặng Từ DTHub");
    setElText("gcModeBadge", gc.reward_mode === "ALL_SERVICES" ? "🎁 Nhận trọn bộ tất cả dịch vụ" : "✨ Chọn 1 dịch vụ yêu thích");

    const expEl = document.getElementById("gcRewardExpiry");
    if (expEl) {
      if (gc.expires_at) {
        expEl.hidden = false;
        expEl.textContent = `HSD: ${gc.expires_at}`;
      } else {
        expEl.hidden = true;
      }
    }

    const maxU = Math.max(1, Number(gc.max_uses || 1));
    const remU = Math.max(0, Number(gc.remaining_uses || 0));
    const pct = Math.min(100, Math.round((remU * 100) / maxU));
    setElText("gcRemainingText", `Còn ${remU.toLocaleString("vi-VN")} / ${maxU.toLocaleString("vi-VN")} khách có thể nhận`);
    const fill = document.getElementById("gcRemainingBarFill");
    if (fill) fill.style.width = `${pct}%`;

    const zaloHint = document.getElementById("gcZaloReqHint");
    const zaloInput = document.getElementById("gcZaloInput");
    if (zaloHint) zaloHint.textContent = gc.requires_zalo ? "(xác minh danh sách nhận)" : "";
    if (zaloInput) zaloInput.required = true;

    const ipBanner = document.getElementById("gcIpUsedBanner");
    const formEl = document.getElementById("gcRedeemForm");
    let alreadyBox = document.getElementById("gcAlreadyUsedBox");
    if (!alreadyBox && ipBanner && typeof ipBanner.insertAdjacentElement === "function") {
      alreadyBox = document.createElement("div");
      alreadyBox.id = "gcAlreadyUsedBox";
      alreadyBox.className = "gc-already-used-box";
      alreadyBox.hidden = true;
      ipBanner.insertAdjacentElement("afterend", alreadyBox);
    }

    if (!payload.can_redeem) {
      const prevIds = Array.isArray(payload.previous_order_ids) ? payload.previous_order_ids : [];
      const redeemedOrders = Array.isArray(payload.redeemed_orders) ? payload.redeemed_orders : [];
      if (ipBanner) {
        ipBanner.hidden = false;
        const lookupBtn = prevIds.length && redeemedOrders.length === 0
          ? `<button type="button" class="btn-secondary gc-view-prev-btn" data-gc-lookup="${esc(prevIds[0])}"><i class="fa-solid fa-magnifying-glass"></i> Xem lại đơn quà #${esc(prevIds[0])}</button>`
          : "";
        ipBanner.innerHTML = `
          <div>${esc(payload.unavailable_reason || "GiftCode hiện không thể sử dụng.")}</div>
          ${lookupBtn}
        `;
      }
      if (alreadyBox) {
        if (redeemedOrders.length > 0) {
          alreadyBox.hidden = false;
          alreadyBox.innerHTML = `<div class="gc-redeem-orders-wrap gc-created-orders-list" id="gcAlreadyRedeemedOrders" style="margin-top: 14px;"></div>`;
          const prevWrap = alreadyBox.querySelector("#gcAlreadyRedeemedOrders");
          if (prevWrap && typeof renderFullOrderCardsInto === "function") {
            renderFullOrderCardsInto(prevWrap, redeemedOrders, { storePrefix: "gc_prev", clearPrefix: "gc_prev" });
          }
        } else {
          alreadyBox.hidden = true;
          alreadyBox.innerHTML = "";
        }
      }
      if (formEl) formEl.hidden = true;
    } else {
      if (ipBanner) {
        ipBanner.hidden = true;
        ipBanner.innerHTML = "";
      }
      if (alreadyBox) {
        alreadyBox.hidden = true;
        alreadyBox.innerHTML = "";
      }
      if (formEl) formEl.hidden = false;
    }

    renderRewardsGrid();
    renderDynamicTargetFields();
  }

  async function inspect(explicitCode) {
    const inp = document.getElementById("giftCodeInput");
    const rawCode = String(explicitCode ?? (inp ? inp.value : "")).trim().toUpperCase();
    if (!rawCode) {
      showStatusAlert("Vui lòng nhập mã GiftCode cần kiểm tra.", "warning");
      inp?.focus();
      return;
    }
    if (inp) inp.value = rawCode;
    showStatusAlert("");

    const btn = document.getElementById("btnInspectGiftCode");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    try {
      const res = await fetch("/api/giftcode/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: rawCode }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        const card = document.getElementById("giftCodeRewardCard");
        if (card) card.hidden = true;
        showStatusAlert(data.msg || "Không tìm thấy mã GiftCode này.", "error");
        return;
      }
      renderInspectResult(data);
    } catch (_) {
      showStatusAlert("Lỗi kết nối máy chủ khi kiểm tra GiftCode. Vui lòng thử lại!", "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-magnifying-glass"></i> Kiểm Tra Mã Quà';
      }
    }
  }

  async function checkInlineTarget(kind, inputId, previewId, btnEl) {
    const inp = document.getElementById(inputId);
    const prev = document.getElementById(previewId);
    const val = String(inp?.value || "").trim();
    if (!val) {
      showToast(kind === "hotlike" ? "Vui lòng nhập UID Liên Quân trước!" : "Vui lòng nhập Username Locket trước!", "warning");
      inp?.focus();
      return;
    }
    const orig = btnEl ? btnEl.innerHTML : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }
    try {
      if (kind === "hotlike") {
        const res = await fetch(`/api/hotlike/check-uid?uid=${encodeURIComponent(val)}&mode=fire`);
        const d = await res.json().catch(() => ({}));
        if (prev) {
          prev.hidden = false;
          if (res.ok && d.ok) {
            const pname = d.player_name || d.name || d.ign || val;
            prev.className = "gc-target-preview is-ok";
            prev.innerHTML = `<i class="fa-solid fa-circle-check"></i> Nhân vật: <strong>${esc(pname)}</strong> (UID: <code>${esc(val)}</code>)`;
          } else {
            prev.className = "gc-target-preview is-warn";
            prev.textContent = d.msg || "Không tìm thấy tên nhân vật (bạn vẫn có thể tiếp tục nếu UID chính xác).";
          }
        }
      } else {
        const res = await fetch("/api/locket/user-info", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: val }),
        });
        const d = await res.json().catch(() => ({}));
        if (prev) {
          prev.hidden = false;
          if (res.ok && (d.ok || d.success)) {
            const u = d.user || d.data || d;
            const dname = u.display_name || u.name || u.username || val;
            const av = u.avatar_url || u.profile_picture_url || "";
            prev.className = "gc-target-preview is-ok";
            prev.innerHTML = `${av ? `<img src="${esc(av)}" alt="" class="gc-mini-avatar">` : '<i class="fa-solid fa-circle-check"></i>'} <strong>${esc(dname)}</strong> (@${esc(u.username || val)})`;
          } else {
            prev.className = "gc-target-preview is-warn";
            prev.textContent = d.msg || "Không tìm thấy hồ sơ Locket (vui lòng kiểm tra lại username).";
          }
        }
      }
    } catch (_) {
      if (prev) {
        prev.hidden = false;
        prev.className = "gc-target-preview is-warn";
        prev.textContent = "Không thể kiểm tra trực tuyến lúc này.";
      }
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.innerHTML = orig;
      }
    }
  }

  function renderSuccessCelebration(data) {
    const rewardCard = document.getElementById("giftCodeRewardCard");
    const successCard = document.getElementById("giftCodeSuccessCard");
    if (rewardCard) rewardCard.hidden = true;
    if (!successCard) return;

    const orders = Array.isArray(data.orders) ? data.orders : [];
    const orderIds = Array.isArray(data.order_ids) ? data.order_ids : orders.map((o) => o.order_id);
    const rawSubtitle = String(data.msg || `Bạn đã nhận quà từ GiftCode ${data.code || ""}!`).trim();
    const cleanSubtitle = rawSubtitle.replace(/🎉/gu, "").replace(/\s{2,}/g, " ").trim() || `Bạn đã nhận quà từ GiftCode ${data.code || ""}!`;

    successCard.hidden = false;
    successCard.innerHTML = `
      <div class="gc-success-icon"><i class="fa-solid fa-gift"></i></div>
      <h3>🎉 Nhận Quà Thành Công!</h3>
      <p class="gc-success-subtitle">${esc(cleanSubtitle)}</p>
      <div class="gc-success-meta">
        <span>Mã GiftCode: <strong>${esc(data.code || "")}</strong></span>
        <span>•</span>
        <span>${data.auto_fulfill ? "Hệ thống đã kích hoạt xử lý tự động ngay!" : "Đơn quà đã được tạo và đang chờ Admin duyệt ưu tiên."}</span>
      </div>
      <div class="gc-redeem-orders-wrap gc-created-orders-list" id="gcResultOrders"></div>
    `;

    const ordersWrap = successCard.querySelector("#gcResultOrders");
    if (ordersWrap) {
      if (orders.length > 0 && typeof renderFullOrderCardsInto === "function") {
        renderFullOrderCardsInto(ordersWrap, orders, { storePrefix: "gc", clearPrefix: "gc" });
      } else if (orderIds.length > 0) {
        ordersWrap.innerHTML = orderIds
          .map((id) => `<div class="gc-created-order-item"><code>#${esc(id)}</code></div>`)
          .join("");
      }
    }

    if (typeof triggerConfetti === "function") {
      try { triggerConfetti(); } catch (_) {}
    }
  }

  async function redeem(e) {
    e.preventDefault();
    if (!gCurrentInspect || !gCurrentInspect.giftcode) return;
    const gc = gCurrentInspect.giftcode;
    const activeRewards = getActiveRewards();
    const targets = {};
    for (const rw of activeRewards) {
      const st = String(rw.service_type || "hotlike").toLowerCase();
      const iid = getGiftCodeRewardKey(rw, st);
      const inp = document.querySelector(`.gc-target-input[data-gc-item-id="${CSS.escape ? CSS.escape(iid) : iid}"]`);
      const val = String(inp?.value || "").trim();
      if (!val) {
        showToast(`Vui lòng nhập tài khoản / mục tiêu cho "${rw.custom_label || rw.package_name}"!`, "warning");
        inp?.focus();
        return;
      }
      targets[iid] = val;
    }

    const gcZaloInput = document.getElementById("gcZaloInput");
    const zaloCheck = validateRequiredZaloInput(gcZaloInput);
    if (!zaloCheck.ok) return;
    const zaloVal = zaloCheck.normalized;

    const btn = document.getElementById("btnRedeemGiftCode");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kích hoạt quà tặng...';
    }
    showStatusAlert("");

    let vid = "";
    try { vid = String(localStorage.getItem("dth_vid") || ""); } catch (_) {}

    try {
      const res = await fetch("/api/giftcode/redeem", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: gc.code,
          selected_item_ids: activeRewards.map((r) => getGiftCodeRewardKey(r)),
          targets,
          zalo: zaloVal,
          device_vid: vid,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        if (handleBackendZaloError(data, gcZaloInput)) {
          return;
        }
        const errMsg = data.error || data.msg || "Không thể nhận GiftCode lúc này.";
        if (data.already_used_by_ip && Array.isArray(data.redeemed_orders) && data.redeemed_orders.length > 0) {
          renderInspectResult({
            ...(gCurrentInspect || {}),
            can_redeem: false,
            already_used_by_ip: true,
            unavailable_reason: errMsg,
            previous_order_ids: data.previous_order_ids || data.redeemed_orders.map((o) => o.order_id),
            redeemed_orders: data.redeemed_orders,
          });
          showToast(errMsg, "info");
          return;
        }
        showStatusAlert(errMsg, "error");
        showToast(errMsg, "error");
        return;
      }
      if (Array.isArray(data.orders)) {
        data.orders.forEach((o) => {
          if (typeof saveRecentOrder === "function") saveRecentOrder(o);
        });
      }
      showToast(data.msg || "🎉 Nhận quà thành công!", "success");
      renderSuccessCelebration(data);
    } catch (_) {
      showStatusAlert("Lỗi kết nối máy chủ khi nhận quà. Vui lòng thử lại!", "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-gift"></i> Xác Nhận Nhận Quà Ngay (Miễn Phí 0đ)';
      }
    }
  }

  function init() {
    const inp = document.getElementById("giftCodeInput");
    const btnInspect = document.getElementById("btnInspectGiftCode");
    const form = document.getElementById("gcRedeemForm");
    const panel = document.getElementById("panel-giftcode");

    if (inp) {
      inp.addEventListener("input", () => {
        inp.value = inp.value.toUpperCase().replace(/\s+/g, "");
      });
      inp.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          inspect();
        }
      });
    }
    btnInspect?.addEventListener("click", () => inspect());
    form?.addEventListener("submit", redeem);

    panel?.addEventListener("click", (e) => {
      const selBtn = e.target.closest("[data-gc-select-item]");
      if (selBtn && gCurrentInspect?.giftcode?.reward_mode === "CHOOSE_ONE") {
        gSelectedItemId = String(selBtn.getAttribute("data-gc-select-item") || "");
        renderRewardsGrid();
        renderDynamicTargetFields();
        return;
      }

      const chkBtn = e.target.closest("[data-gc-check]");
      if (chkBtn) {
        const kind = chkBtn.getAttribute("data-gc-check");
        const inputId = chkBtn.getAttribute("data-target-input");
        const previewId = chkBtn.getAttribute("data-preview-el");
        checkInlineTarget(kind, inputId, previewId, chkBtn);
        return;
      }

      const copyBtn = e.target.closest("[data-gc-copy]");
      if (copyBtn) {
        const val = copyBtn.getAttribute("data-gc-copy") || "";
        if (val) {
          if (typeof copyText === "function") {
            copyText(val);
          } else if (navigator.clipboard) {
            navigator.clipboard.writeText(val).then(() => showToast(`Đã sao chép #${val}!`, "success")).catch(() => {});
          }
        }
        return;
      }

      const lookupBtn = e.target.closest("[data-gc-lookup]");
      if (lookupBtn) {
        const oid = lookupBtn.getAttribute("data-gc-lookup") || "";
        if (oid) {
          switchTab("lookup");
          const lInp = document.getElementById("lookupInput");
          if (lInp) {
            lInp.value = oid;
            if (typeof performLookup === "function") {
              performLookup();
            } else {
              const lForm = document.getElementById("lookupSearchForm");
              lForm?.requestSubmit?.();
            }
          }
        }
      }
    });
  }

  return { init, inspect, renderInspectResult, renderSuccessCelebration };
})();

// ============================================================================
// PDPD PRIVACY CONSENT (Nghị định 13/2023/NĐ-CP) & LEGAL CENTER TOOLS
// ============================================================================
let gEphemeralPrivacyConsent = null;
function readStoredPrivacyConsent() {
  try {
    const raw = localStorage.getItem(PRIVACY_CONSENT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && parsed.accepted === true && parsed.version === PRIVACY_CONSENT_VERSION && parsed.source === "explicit_checkbox" && Number.isFinite(Date.parse(parsed.accepted_at))) {
      return parsed;
    }
  } catch (_) { return gEphemeralPrivacyConsent; }
  return null;
}

function hasStoredPrivacyConsent() {
  return Boolean(readStoredPrivacyConsent());
}

function syncPrivacyConsentUi(isAccepted = hasStoredPrivacyConsent()) {
  const rows = document.querySelectorAll(".privacy-consent-row[data-privacy-consent-scope]");
  rows.forEach((row) => {
    if (row.id === "privacyConsentRow_cart" && getCartItems().length === 0) {
      row.hidden = true;
      row.style.display = "none";
      return;
    }
    const cb = row.querySelector("[data-privacy-consent-checkbox]");
    const label = row.querySelector(".privacy-consent-label");
    const savedEl = row.querySelector("[data-privacy-consent-saved]");
    const errEl = row.querySelector("[data-privacy-consent-error]");
    if (isAccepted) {
      row.classList.add("is-consented");
      row.classList.remove("is-error");
      if (cb) cb.checked = true;
      if (label) label.hidden = false;
      if (savedEl) savedEl.hidden = true;
      if (errEl) {
        errEl.hidden = true;
        errEl.textContent = "";
      }
    } else {
      row.classList.remove("is-consented");
      if (cb) cb.checked = false;
      if (label) label.hidden = false;
      if (savedEl) savedEl.hidden = true;
    }
  });
}

function recordPrivacyConsentAccepted() {
  gPrivacyDataPurged = false;
  window.__dthPrivacyPurged = false;
  const record = {
    accepted: true,
    version: PRIVACY_CONSENT_VERSION,
    source: "explicit_checkbox",
    accepted_at: new Date().toISOString(),
  };
  try {
    localStorage.setItem(PRIVACY_CONSENT_STORAGE_KEY, JSON.stringify(record));
    gEphemeralPrivacyConsent = null;
  } catch (_) { gEphemeralPrivacyConsent = record; }
  syncPrivacyConsentUi(true);
  return record;
}

function ensurePrivacyConsentForOrder(scope) {
  const row = document.getElementById(`privacyConsentRow_${scope}`);
  const cb = document.getElementById(`privacyConsentCb_${scope}`);
  if (hasStoredPrivacyConsent() && (!cb || cb.checked)) {
    syncPrivacyConsentUi(true);
    return true;
  }
  if (cb && cb.checked && cb.dataset.explicitConsent === "1") {
    recordPrivacyConsentAccepted();
    return true;
  }

  const errMsg = "Vui lòng tích đồng ý với Chính sách Quyền riêng tư & Điều khoản Dịch vụ của DTHub trước khi đặt đơn.";
  if (row) {
    row.classList.add("is-error");
    const errEl = row.querySelector("[data-privacy-consent-error]") || document.getElementById(`privacyConsentErr_${scope}`);
    if (errEl) {
      errEl.textContent = errMsg;
      errEl.hidden = false;
    }
    if (typeof row.scrollIntoView === "function") {
      try { row.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (_) {}
    }
  }
  if (cb && typeof cb.focus === "function") {
    try { cb.focus(); } catch (_) {}
  }
  showToast(errMsg, "warning");
  return false;
}

function initPrivacyConsentControls() {
  syncPrivacyConsentUi();
  if (gPrivacyConsentBound) return;
  gPrivacyConsentBound = true;

  document.addEventListener("change", (e) => {
    const target = e && e.target;
    if (!target || typeof target.matches !== "function") return;
    if (!target.matches("[data-privacy-consent-checkbox]")) return;
    if (target.checked && e.isTrusted) {
      target.dataset.explicitConsent = "1";
      recordPrivacyConsentAccepted();
      if (isCartModalOpen()) renderCartModalBody();
    } else if (!target.checked && e.isTrusted) {
      gEphemeralPrivacyConsent = null;
      try { localStorage.removeItem(PRIVACY_CONSENT_STORAGE_KEY); } catch (_) {}
      document.querySelectorAll("[data-privacy-consent-checkbox]").forEach(cb => delete cb.dataset.explicitConsent);
      syncPrivacyConsentUi(false);
      if (isCartModalOpen()) renderCartModalBody();
    }
  });

  if (typeof window.addEventListener === "function") {
    window.addEventListener("storage", (ev) => {
      if (!ev || ev.key === PRIVACY_CONSENT_STORAGE_KEY || ev.key === null) {
        syncPrivacyConsentUi();
        if (isCartModalOpen()) renderCartModalBody();
      }
      if (ev && (ev.key === DTH_CART_STORAGE_KEY || ev.key === null)) {
        window._dthCartItemErrors = {};
        renderCartBadge();
        invalidateCartQuote();
        if (isCartModalOpen()) renderCartModalBody();
        else if(document.getElementById("mobileBottomSheet")?.hidden === false && document.getElementById("mobileSheetCartPane")?.hidden === false) renderMobileSheetCart();
      }
      if (!ev || ev.key === null) {
        resetLocalUiStateAfterPurge();
      }
    });
  }
}

function renderLegalInlineFeedback(el, variant, htmlContent) {
  if (!el) return;
  el.classList.remove("is-success", "is-error", "is-info");
  if (variant) el.classList.add(`is-${variant}`);
  el.innerHTML = htmlContent;
  el.hidden = false;
}

function resetLocalUiStateAfterPurge() {
  gEphemeralPrivacyConsent=null; invalidateCartQuote();
  gCurrentOrder = gCurrentOrderId = gVipPaidOrder = gHomeVipLastCheck = gNotifFetchPromise = gLeaderboardCache = gLocketUser = gExistingCustomerData = gTickerItemsMem = window.__dthAuthUser = null;
  gPaymentEndTime = gNotifLoadedAt = gLeaderboardCacheTs = gTickerTsMem = window.gHotlikeUidVipPct = window.gHotlikePhoneVipPct = window.gHotlikeVipDiscountPct = window.gMxhVipDiscountPct = 0;
    window.gDthPartnerProfile = null;
  gHomeVipActivePhone = gKnownCatalogVersion = gTrackedOrderId = gTrackedOrderStatus = window.__dthAuthPhone = "";
  gNotifItemsCache = []; gLeaderboardPrevSnapshot.month = gLeaderboardPrevSnapshot.all_time = null;
  try { gVipCheckInFlight.clear(); window._dthLookupOrderStore?.clear?.(); } catch (_) {}
  document.querySelectorAll('input[type="tel"],input[type="text"],input[type="email"],textarea').forEach((e) => { if (!e.readOnly) e.value = ""; });
  document.querySelectorAll("#btnHeaderLogin,[data-auth-header-btn]").forEach((e) => {
    e.setAttribute("href", "/dang-nhap"); e.classList.remove("is-authenticated");
    e.setAttribute("aria-label", "Tài khoản"); e.setAttribute("title", "Tài khoản");
    e.querySelector(".dth-auth-user-dot")?.remove();
    const l = e.querySelector(".lookup-label-pc,.dth-auth-btn-label"); if (l) l.textContent = "Tài khoản";
  });
  try { syncPrivacyConsentUi(false); renderCartBadge(); renderRecentOrdersSuggestion(); window.SmartTargetMemory?.renderAll?.(); renderDrawerVipRank(null); renderNotificationDropdown([]); refreshAllCurrencyDisplays(); window.DTHTheme?.resetTheme?.(); } catch (_) {}
}

async function clearLocalPrivacyDataOnDevice() {
  gPrivacyDataPurged = window.__dthPrivacyPurged = true;
  const wipe = () => { let c = 0; [localStorage, sessionStorage].forEach((s) => { try { c += s.length || 0; s.clear(); } catch (_) {} }); return c + clearAllClientCookies(); };
  if (!gPrivacyUnloadGuardBound && typeof window !== "undefined") {
    gPrivacyUnloadGuardBound = true;
    const kc = () => { if (gPrivacyDataPurged || window.__dthPrivacyPurged) wipe(); };
    window.addEventListener("pagehide", kc); window.addEventListener("beforeunload", kc);
    window.addEventListener("dth:auth-ready", () => { if (gPrivacyDataPurged || window.__dthPrivacyPurged) { wipe(); resetLocalUiStateAfterPurge(); } });
  }
  try { stopPaymentPolling(); stopLeaderboardLiveSync(); } catch (_) {}
  [gCatalogPollTimer, gLiveTickerTimer, gOrderTrackingTimer, gCountdownTimer, window.paymentCountdown].forEach((t) => { if (t) { clearTimeout(t); clearInterval(t); } });
  gCatalogPollTimer = gLiveTickerTimer = gOrderTrackingTimer = gCountdownTimer = window.paymentCountdown = null;
  Object.values(gVipDebounceTimers || {}).forEach(clearTimeout); gVipDebounceTimers = {};

  let n = wipe(); resetLocalUiStateAfterPurge();
  try { navigator.serviceWorker?.getRegistrations?.().then((rs) => rs.forEach((r) => r.unregister().catch(() => {}))).catch(() => {}); } catch (_) {}
  const tasks = [window.fetch?.("/api/auth/logout", { method: "POST", credentials: "same-origin", cache: "no-store" }).catch(() => null)];
  if (window.caches?.keys) tasks.push(window.caches.keys().then((ks) => Promise.all((ks || []).map((k) => window.caches.delete(k).catch(() => 0)))).catch(() => null));
  if (window.indexedDB?.databases) tasks.push(window.indexedDB.databases().then((ds) => Promise.all((ds || []).map((d) => new Promise((r) => { if (!d?.name) return r(0); try { const q = window.indexedDB.deleteDatabase(d.name); q.onsuccess = () => { n += 1; r(1); }; q.onerror = q.onblocked = () => r(0); } catch (_) { r(0); } })))).catch(() => null));
  await Promise.race([Promise.allSettled(tasks), new Promise((r) => setTimeout(r, 800))]);
  wipe(); resetLocalUiStateAfterPurge();
  renderLegalInlineFeedback(document.getElementById("clearLocalPrivacyStatus"), "success", `<i class="fa-solid fa-circle-check" aria-hidden="true"></i> <span>${escapeHtmlSafe(n > 0 ? `Đã xóa sạch vĩnh viễn ${n} mục dữ liệu lưu tạm trên thiết bị này.` : "Thiết bị này hiện không còn dữ liệu cá nhân lưu tạm nào của DTHub (đã sạch hoàn toàn).")}</span>`);
  return n;
}

async function handleDsarFormSubmit(e) {
  if (e && typeof e.preventDefault === "function") e.preventDefault();
  const typeEl = document.getElementById("dsarRequestType");
  const zaloEl = document.getElementById("dsarContactZalo");
  const orderEl = document.getElementById("dsarOrderCode");
  const detailsEl = document.getElementById("dsarDetails");
  const submitBtn = document.getElementById("btnSubmitDsar");
  const resultBox = document.getElementById("dsarResultBox");

  const reqType = String((typeEl && typeEl.value) || "").trim().toLowerCase();
  if (!PRIVACY_DSAR_ALLOWED_TYPES.includes(reqType)) {
    renderLegalInlineFeedback(
      resultBox,
      "error",
      `<i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> <span>Vui lòng chọn loại quyền dữ liệu hợp lệ.</span>`
    );
    typeEl?.focus();
    return;
  }

  const zaloCheck = validateVnZaloValue(zaloEl ? zaloEl.value : "");
  if (!zaloCheck.ok) {
    renderLegalInlineFeedback(
      resultBox,
      "error",
      `<i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> <span>Vui lòng nhập đúng số điện thoại Zalo đã giao dịch (10 chữ số) để xác minh và tra xuất dữ liệu cần xử lý.</span>`
    );
    zaloEl?.focus();
    return;
  }
  if (zaloEl) zaloEl.value = zaloCheck.normalized;

  const orderCode = String((orderEl && orderEl.value) || "").trim().slice(0, 80);
  const details = String((detailsEl && detailsEl.value) || "").trim().slice(0, 1000);

  const origHtml = submitBtn ? submitBtn.innerHTML : "";
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang gửi yêu cầu...</span>`;
  }
  renderLegalInlineFeedback(
    resultBox,
    "info",
    `<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang tiếp nhận và tạo mã theo dõi yêu cầu của bạn...</span>`
  );

  try {
    const res = await fetch("/api/public/privacy-request", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        request_type: reqType,
        contact_zalo: zaloCheck.normalized,
        order_code: orderCode,
        details: details,
      }),
    });
    let data = null;
    try { data = await res.json(); } catch (_) {}

    if (res.status === 429) {
      const rateMsg = (data && (data.message || data.error || data.msg)) ||
        "Bạn đã gửi tối đa 3 yêu cầu trong 1 giờ. Vui lòng thử lại sau hoặc nhắn trực tiếp Zalo 0899195660.";
      renderLegalInlineFeedback(
        resultBox,
        "error",
        `<i class="fa-solid fa-clock" aria-hidden="true"></i> <span>${escapeHtmlSafe(rateMsg)}</span>`
      );
      return;
    }

    if (!res.ok || !data || !data.ok) {
      const errMsg = (data && (data.message || data.error || data.msg)) ||
        "Không thể tiếp nhận yêu cầu lúc này. Vui lòng kiểm tra thông tin và thử lại.";
      renderLegalInlineFeedback(
        resultBox,
        "error",
        `<i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> <span>${escapeHtmlSafe(errMsg)}</span>`
      );
      return;
    }

    const reqCode = String(data.request_code || "").trim();
    const slaHours = Number(data.sla_hours || 72);
    const okMsg = String(
      data.message ||
        `Đã tiếp nhận yêu cầu của bạn. Bộ phận bảo vệ dữ liệu sẽ xử lý và phản hồi qua Zalo trong vòng ${slaHours} giờ.`
    ).trim();

    renderLegalInlineFeedback(
      resultBox,
      "success",
      `<i class="fa-solid fa-circle-check" aria-hidden="true"></i> <span><strong>Đã tiếp nhận thành công!</strong>${reqCode ? ` Mã yêu cầu: <code class="font-mono">${escapeHtmlSafe(reqCode)}</code> • Hạn phản hồi: <strong>${escapeHtmlSafe(String(slaHours))} giờ</strong>.` : ""} ${escapeHtmlSafe(okMsg)}</span>`
    );
    if (orderEl) orderEl.value = "";
    if (detailsEl) detailsEl.value = "";
  } catch (_) {
    renderLegalInlineFeedback(
      resultBox,
      "error",
      `<i class="fa-solid fa-wifi" aria-hidden="true"></i> <span>Lỗi kết nối máy chủ. Vui lòng thử lại hoặc liên hệ Zalo 0899195660 / Telegram hỗ trợ trực tiếp @dth260106.</span>`
    );
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = origHtml || `<i class="fa-solid fa-paper-plane" aria-hidden="true"></i> <span>Gửi Yêu Cầu Thực Thi Quyền Dữ Liệu</span>`;
    }
  }
}

function initLegalCenterPage() {
  if (gLegalPageInited) return;
  gLegalPageInited = true;

  const clearBtn = document.getElementById("btnClearLocalPrivacyData");
  if (clearBtn) {
    clearBtn.addEventListener("click", async () => {
      clearBtn.disabled = true;
      try { await clearLocalPrivacyDataOnDevice(); } finally { clearBtn.disabled = false; }
    });
  }

  const dsarForm = document.getElementById("privacyRequestForm");
  if (dsarForm) {
    dsarForm.addEventListener("submit", handleDsarFormSubmit);
  }

  // Smooth TOC active link highlight
  const tocLinks = Array.from(document.querySelectorAll(".legal-toc-link[href^='#']"));
  if (tocLinks.length > 0) {
    const setActiveToc = (hash) => {
      tocLinks.forEach((lnk) => {
        lnk.classList.toggle("is-active", lnk.getAttribute("href") === hash);
      });
    };
    tocLinks.forEach((lnk) => {
      lnk.addEventListener("click", () => {
        const href = lnk.getAttribute("href");
        if (href) setActiveToc(href);
      });
    });

    if (typeof IntersectionObserver === "function") {
      const sections = tocLinks
        .map((lnk) => {
          const href = lnk.getAttribute("href") || "";
          return href.length > 1 ? document.getElementById(href.slice(1)) : null;
        })
        .filter(Boolean);
      if (sections.length > 0) {
        const observer = new IntersectionObserver(
          (entries) => {
            const visible = entries
              .filter((en) => en.isIntersecting)
              .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
            if (visible.length > 0 && visible[0].target && visible[0].target.id) {
              setActiveToc(`#${visible[0].target.id}`);
            }
          },
          { rootMargin: "-90px 0px -60% 0px", threshold: 0.05 }
        );
        sections.forEach((sec) => observer.observe(sec));
      }
    }
  }
}

// ==========================================
// 19. STOREFRONT UX: UTILITY STRIP, NOTIF BELL, PASTE AUTO-SWITCH, MODALS & MOBILE SHEET
// ==========================================
function initUtilityStripSync() {
  const shell = document.getElementById("utilityStripShell");
  const toggleBtn = document.getElementById("utilityStripToggle");
  if (!shell || !toggleBtn) return;

  const storageKey = shell.getAttribute("data-storage-key") || UTILITY_COLLAPSED_STORAGE_KEY;
  const applyToggleUi = (collapsed, persist = false) => {
    shell.classList.toggle("is-collapsed", collapsed);
    toggleBtn.setAttribute("aria-expanded", collapsed ? "false" : "true");
    toggleBtn.innerHTML = collapsed ? '<span>Mở rộng ▾</span>' : '<span>Thu gọn ▴</span>';
    if (!persist) return;
    try {
      localStorage.setItem(storageKey, collapsed ? "1" : "0");
      localStorage.setItem(UTILITY_COLLAPSED_STORAGE_KEY, collapsed ? "1" : "0");
      localStorage.setItem(UTILITY_COLLAPSED_ALT_KEY, collapsed ? "1" : "0");
    } catch (_) {}
  };

  let collapsed = true;
  try {
    const storedPrimary = localStorage.getItem(storageKey);
    const storedDefault = localStorage.getItem(UTILITY_COLLAPSED_STORAGE_KEY);
    const storedAlt = localStorage.getItem(UTILITY_COLLAPSED_ALT_KEY);
    const rawStored = storedPrimary !== null
      ? storedPrimary
      : (storedDefault !== null ? storedDefault : storedAlt);
    collapsed = rawStored !== "0";
  } catch (_) {}
  applyToggleUi(collapsed, false);

  if (toggleBtn.dataset.utilityToggleBound === "1") return;
  toggleBtn.dataset.utilityToggleBound = "1";
  toggleBtn.dataset.syncBound = "1";
  toggleBtn.dataset.bound = "1";

  toggleBtn.addEventListener("click", (e) => {
    e.preventDefault();
    const nextCollapsed = !shell.classList.contains("is-collapsed");
    applyToggleUi(nextCollapsed, true);
  });
}

let gDrawerAccountVip = null;

// "Your VIP tier" belongs to the signed-in account. A number typed in a form, or left in this
// browser by an earlier order, is only a lookup and must not be shown as the customer's rank.
function renderDrawerVipRank(checked = gHomeVipLastCheck) {
  const rankBox = document.getElementById("dthDrawerVipRank");
  const rankText = document.getElementById("dthDrawerVipRankText");
  if (!rankBox || !rankText) return;

  const accountPhone = normalizeVnZalo(window.__dthAuthPhone || "");
  if (!checked) gDrawerAccountVip = null;
  else if (checked.ok && accountPhone && normalizeVnZalo(checked.phone) === accountPhone) gDrawerAccountVip = checked;
  const norm = gDrawerAccountVip;
  const activePhone = accountPhone;
  const hasValidPhone = Boolean(norm && activePhone);
  if (!gHomeVipEnabled || (norm && norm.vipEnabled === false) || !hasValidPhone) {
    rankBox.hidden = true;
    rankText.textContent = "";
    return;
  }

  hydrateHomeVipTiersFromDomIfEmpty();
  const matchInfo = resolveHomeVipTierIndices(norm, gHomeVipTiers);
  const pct = Math.max(
    0,
    Math.round(Number(norm.discountPct ?? (matchInfo.currentTier ? matchInfo.currentTier.discount_pct : 0)) || 0)
  );
  const tierName =
    String(norm.tierName || (matchInfo.currentTier ? matchInfo.currentTier.name : "") || "Thành viên").trim() ||
    "Thành viên";
  const masked = String(norm.maskedPhone || maskHomeVipPhone(activePhone)).trim();

  rankText.textContent = pct > 0 ? `${tierName} (-${pct}%) • ${masked}` : `${tierName} • ${masked}`;
  rankBox.hidden = false;
}

function syncDrawerCurrencyFallbackUI() {
  let activeCur = "VND";
  try {
    const saved = localStorage.getItem("dth_currency_v1") || localStorage.getItem("dth_currency");
    if (saved === "USD") activeCur = "USD";
  } catch (_) {}
  document.querySelectorAll("#dthSideDrawer #headerCurrencySwitch [data-currency], #dthSideDrawer #headerCurrencySwitch .dth-currency-opt").forEach((opt) => {
    const rawCode = opt.getAttribute("data-currency") || opt.textContent || "";
    const code = /usd/i.test(String(rawCode)) ? "USD" : "VND";
    const isAct = code === activeCur;
    opt.classList.toggle("is-active", isAct);
    opt.setAttribute("aria-pressed", isAct ? "true" : "false");
  });
}

function openDthSideDrawer() {
  const drawer = document.getElementById("dthSideDrawer");
  const backdrop = document.getElementById("dthSideDrawerBackdrop");
  const toggleBtn = document.getElementById("dthMenuToggleBtn");
  if (!drawer) return;

  drawer.classList.add("is-open");
  drawer.setAttribute("aria-hidden", "false");
  if (backdrop) backdrop.classList.add("is-open");
  if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "true");
  if (document.body) document.body.classList.add("dth-drawer-open");

  // Swipe left on drawer to close
  let drawerTouchX = 0;
  drawer.addEventListener("touchstart", (e) => {
    if (e.touches && e.touches.length) drawerTouchX = e.touches[0].clientX;
  }, { passive: true });
  drawer.addEventListener("touchend", (e) => {
    if (!e.changedTouches || !e.changedTouches.length) return;
    if (e.changedTouches[0].clientX - drawerTouchX < -60) closeDthSideDrawer(false);
  }, { passive: true });

  try { renderDrawerVipRank(gHomeVipLastCheck); } catch (_) {}
  try {
    if (window.DTHCurrency && typeof window.DTHCurrency.syncSwitchUI === "function") {
      window.DTHCurrency.syncSwitchUI();
    } else {
      syncDrawerCurrencyFallbackUI();
    }
  } catch (_) {}
}

function closeDthSideDrawer(returnFocus = false) {
  const drawer = document.getElementById("dthSideDrawer");
  const backdrop = document.getElementById("dthSideDrawerBackdrop");
  const toggleBtn = document.getElementById("dthMenuToggleBtn");

  if (drawer) {
    if (
      document.activeElement &&
      typeof drawer.contains === "function" &&
      drawer.contains(document.activeElement) &&
      typeof document.activeElement.blur === "function"
    ) {
      try { document.activeElement.blur(); } catch (_) {}
    }
    drawer.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
  }
  if (backdrop) backdrop.classList.remove("is-open");
  if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "false");
  if (document.body) document.body.classList.remove("dth-drawer-open");

  if (returnFocus === true && toggleBtn && typeof toggleBtn.focus === "function") {
    try { toggleBtn.focus(); } catch (_) {}
  }
}

function initDthSideDrawer() {
  const drawer = document.getElementById("dthSideDrawer");
  if (!drawer || drawer.dataset.drawerBound === "1") return;
  drawer.dataset.drawerBound = "1";

  const toggleBtn = document.getElementById("dthMenuToggleBtn");
  const backdrop = document.getElementById("dthSideDrawerBackdrop");
  const closeBtn = document.getElementById("dthDrawerCloseBtn");

  if (toggleBtn) {
    toggleBtn.addEventListener("click", (e) => {
      e.preventDefault();
      if (drawer.classList.contains("is-open")) {
        closeDthSideDrawer(false);
      } else {
        openDthSideDrawer();
      }
    });
  }

  if (closeBtn) {
    closeBtn.addEventListener("click", (e) => {
      e.preventDefault();
      closeDthSideDrawer(true);
    });
  }

  if (backdrop) {
    backdrop.addEventListener("click", (e) => {
      e.preventDefault();
      closeDthSideDrawer(false);
    });
  }

  drawer.addEventListener("click", (e) => {
    const target = e.target;
    if (!target || typeof target.closest !== "function") return;

    const curOpt = target.closest("#headerCurrencySwitch [data-currency]");
    if (curOpt && drawer.contains(curOpt)) {
      if (!window.DTHCurrency) {
        const rawCode = curOpt.getAttribute("data-currency") || curOpt.textContent || "";
        const nextCur = /usd/i.test(String(rawCode)) ? "USD" : "VND";
        try {
          localStorage.setItem("dth_currency_v1", nextCur);
          localStorage.setItem("dth_currency", nextCur);
        } catch (_) {}
        syncDrawerCurrencyFallbackUI();
        try {
          if (typeof refreshAllCurrencyDisplays === "function") refreshAllCurrencyDisplays();
        } catch (_) {}
      }
      return;
    }

    const link = target.closest(".dth-drawer-link");
    if (link && drawer.contains(link)) {
      closeDthSideDrawer(false);
    }
  });

  // Swipe left on drawer to close
  let drawerTouchX = 0;
  drawer.addEventListener("touchstart", (e) => {
    if (e.touches && e.touches.length) drawerTouchX = e.touches[0].clientX;
  }, { passive: true });
  drawer.addEventListener("touchend", (e) => {
    if (!e.changedTouches || !e.changedTouches.length) return;
    if (e.changedTouches[0].clientX - drawerTouchX < -60) closeDthSideDrawer(false);
  }, { passive: true });

  try { renderDrawerVipRank(gHomeVipLastCheck); } catch (_) {}
}

function getSafeTelegramBotStartUrl(rawBot) {
  const cleanBot = String(rawBot || window.gTelegramBotUsername || "huonglyai_bot")
    .replace(/^tg:\/\/resolve\?domain=/i, "")
    .replace(/^https?:\/\/(?:t\.me|telegram\.me)\//i, "")
    .replace(/^@+/, "")
    .replace(/[^a-zA-Z0-9_]/g, "") || "huonglyai_bot";
  return `https://t.me/${cleanBot}?start=web`;
}

function formatNotifTimeLabel(rawTime) {
  const s = String(rawTime || "").trim();
  if (!s) return "";
  const isoMatch = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?$/);
  if (!isoMatch) return s;
  const parsed = new Date(s);
  if (!Number.isNaN(parsed.getTime())) {
    try {
      const parts = new Intl.DateTimeFormat("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh",
        hour: "2-digit",
        minute: "2-digit",
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour12: false,
      }).formatToParts(parsed);
      const getPart = (type) => (parts.find((p) => p.type === type) || {}).value || "";
      const hh = getPart("hour");
      const mm = getPart("minute");
      const dd = getPart("day");
      const mo = getPart("month");
      const yyyy = getPart("year");
      if (dd && mo) {
        if (hh === "00" && mm === "00" && yyyy) return `${dd}/${mo}/${yyyy}`;
        if (hh && mm) return `${hh}:${mm} ${dd}/${mo}`;
        return yyyy ? `${dd}/${mo}/${yyyy}` : `${dd}/${mo}`;
      }
    } catch (_) {}
  }
  const [, yyyy, mo, dd, hh, mm] = isoMatch;
  if (hh && mm && !(hh === "00" && mm === "00")) {
    return `${hh}:${mm} ${dd}/${mo}`;
  }
  return `${dd}/${mo}/${yyyy}`;
}

function readSeenNotificationIds() {
  try {
    const parsed = JSON.parse(localStorage.getItem(NOTIF_READ_STORAGE_KEY) || "[]");
    return new Set(Array.isArray(parsed) ? parsed.map((x) => String(x)) : []);
  } catch (_) {
    return new Set();
  }
}

function markNotificationsAsRead() {
  const items = Array.isArray(gNotifItemsCache) ? gNotifItemsCache : [];
  const seen = readSeenNotificationIds();
  items.forEach((it) => {
    const id = String(it.id || it.notif_id || it.title || "").trim();
    if (id) seen.add(id);
  });
  try {
    localStorage.setItem(NOTIF_READ_STORAGE_KEY, JSON.stringify(Array.from(seen).slice(-80)));
  } catch (_) {}
  renderNotificationDropdown(items);
}

let gNotifFilter = "all";
let gNotifError = false;

function getNotifCategoryKey(it) {
  const kind = String((it && (it.kind || it.type)) || "info").toLowerCase();
  if (kind.includes("flash") || kind.includes("sale") || kind.includes("promo")) return "promo";
  if (kind.includes("order")) return "order";
  return "system";
}

function renderNotificationDropdown(items) {
  const listEl = document.getElementById("headerNotifList");
  const badgeEl = document.getElementById("headerNotifBadge");
  if (!listEl) return;

  const list = Array.isArray(items) ? items : [];
  const seen = readSeenNotificationIds();
  let unread = 0;
  list.forEach((it) => {
    const id = String(it.id || it.notif_id || it.title || "").trim();
    if (id && !seen.has(id) && it.unread !== false) {
      unread++;
    }
  });
  if (badgeEl) {
    badgeEl.textContent = unread > 9 ? "9+" : String(unread);
    badgeEl.hidden = unread <= 0;
    badgeEl.setAttribute("aria-label", `${unread} thông báo chưa đọc`);
  }

  const botHandle = String(window.gTelegramBotUsername || "huonglyai_bot").replace(/^@+/, "") || "huonglyai_bot";
  const tgUrl = getSafeTelegramBotStartUrl(botHandle);

  if (gNotifError && list.length === 0) {
    listEl.innerHTML = `
      <div class="dth-empty-state" style="padding: 20px 16px;">
        <i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i>
        <p style="margin:6px 0 10px;font-size:0.86rem;">Không thể tải thông báo lúc này. Vui lòng thử lại.</p>
      </div>
    `;
    return;
  }

  const filtered = gNotifFilter === "all" ? list : list.filter((it) => getNotifCategoryKey(it) === gNotifFilter);
  if (filtered.length === 0) {
    listEl.innerHTML = `
      <div class="dth-empty-state" style="padding: 20px 16px;">
        <i class="fa-regular fa-bell-slash" aria-hidden="true"></i>
        <p style="margin:6px 0 10px;font-size:0.86rem;">Chưa có thông báo.</p>
        <a href="${escapeHtmlSafe(tgUrl)}" target="_blank" rel="noopener noreferrer" class="dth-inline-action-btn" style="text-decoration:none;display:inline-flex;align-items:center;gap:6px;">
          <i class="fa-brands fa-telegram"></i> Mở Bot tự động (@${escapeHtmlSafe(botHandle)})
        </a>
      </div>
    `;
    return;
  }

  const catLabels = { order: "Đơn hàng", promo: "Khuyến mãi", system: "Hệ thống" };
  const rowsHtml = filtered.map((it) => {
    const id = String(it.id || it.notif_id || it.title || "").trim();
    const isUnread = Boolean(id && !seen.has(id) && it.unread !== false);
    const catKey = getNotifCategoryKey(it);
    const kind = String(it.kind || it.type || "info").toLowerCase();
    const iconCls = kind.includes("flash") || kind.includes("sale")
      ? "fa-solid fa-bolt text-gold"
      : kind.includes("maint")
        ? "fa-solid fa-triangle-exclamation text-gold"
        : kind.includes("order")
          ? "fa-solid fa-box-open text-cyan"
          : "fa-solid fa-bullhorn text-blue";
    const orderCode = String(it.order_id || it.order_code || "").trim();
    const rawDescText = String(it.desc || it.message || "").trim();
    const descText = rawDescText.replace(/\s+•\s+/g, "\n• ");
    const timeText = formatNotifTimeLabel(it.created_at || it.time || "");
    const rawLink = String(it.url || it.action_url || "").trim();
    const candidateHref = rawLink ? safeHrefUrl(rawLink, false) : "";
    const linkHref = candidateHref && candidateHref !== "#" ? candidateHref : "";
    return `
      <div class="dth-notif-item${isUnread ? " is-unread" : ""}">
        <span class="dth-notif-icon-box" aria-hidden="true"><i class="${iconCls}"></i></span>
        <div style="min-width:0;flex:1;">
          <div class="dth-notif-meta-row">
            <span class="dth-notif-kind-label">${escapeHtmlSafe(catLabels[catKey] || "Hệ thống")}</span>
            ${timeText ? `<span class="dth-notif-time">${escapeHtmlSafe(timeText)}</span>` : ""}
          </div>
          <div class="dth-notif-item-title">${escapeHtmlSafe(it.title || "Thông báo")}</div>
          ${descText ? `<div class="dth-notif-item-desc">${escapeHtmlSafe(descText)}</div>` : ""}
          ${(orderCode || linkHref) ? `<div style="margin-top:8px;">${orderCode ? `<button type="button" class="dth-inline-action-btn" data-notif-lookup="${escapeHtmlSafe(orderCode)}">Xem đơn ${escapeHtmlSafe(orderCode)}</button>` : `<a href="${escapeHtmlSafe(linkHref)}" class="dth-inline-action-btn" style="text-decoration:none;">Chi tiết</a>`}</div>` : ""}
        </div>
      </div>
    `;
  }).join("");

  listEl.innerHTML = `
    ${rowsHtml}
    <div style="padding:10px 12px;text-align:center;background:var(--bg-surface-2);">
      <a href="${escapeHtmlSafe(tgUrl)}" target="_blank" rel="noopener noreferrer" style="color:var(--text-tint-blue);font-size:0.8rem;font-weight:700;text-decoration:none;display:inline-flex;align-items:center;gap:6px;">
        <i class="fa-brands fa-telegram"></i> Nhận thông báo đơn qua Bot tự động (@${escapeHtmlSafe(botHandle)}) &rarr;
      </a>
    </div>
  `;
}

async function loadNotifications(force = false) {
  if (!force && gNotifFetchPromise) return gNotifFetchPromise;
  if (!force && gNotifLoadedAt > 0 && (Date.now() - gNotifLoadedAt) < 30000) {
    return gNotifItemsCache;
  }
  const orders = (typeof getStoredMyOrders === "function" ? getStoredMyOrders() : [])
    .slice(0, 12)
    .map((o) => String(o.order_id || "").trim())
    .filter(Boolean);
  const url = orders.length
    ? `/api/public/notifications?orders=${encodeURIComponent(orders.join(","))}`
    : "/api/public/notifications";

  const listEl = document.getElementById("headerNotifList");
  if (listEl && gNotifItemsCache.length === 0) {
    listEl.innerHTML = '<div class="dth-skeleton dth-skeleton-row" aria-hidden="true"></div><div class="dth-skeleton dth-skeleton-row" aria-hidden="true" style="margin-top:8px;"></div>';
  }

  gNotifFetchPromise = safeFetchJson(url)
    .then(({ res, data }) => {
      if (res.ok && data) {
        if (data.bot_username || data.telegram_bot) {
          window.gTelegramBotUsername = String(data.bot_username || data.telegram_bot).replace(/^@+/, "");
        }
        const items = Array.isArray(data.items)
          ? data.items
          : Array.isArray(data.notifications)
            ? data.notifications
            : [];
        gNotifItemsCache = items;
        gNotifLoadedAt = Date.now();
        gNotifError = false;
        renderNotificationDropdown(items);
      } else {
        gNotifError = true;
        renderNotificationDropdown(gNotifItemsCache);
      }
      return gNotifItemsCache;
    })
    .catch(() => {
      gNotifError = true;
      renderNotificationDropdown(gNotifItemsCache);
      return gNotifItemsCache;
    })
    .finally(() => {
      gNotifFetchPromise = null;
    });
  return gNotifFetchPromise;
}

function initHeaderNotificationBell() {
  const btn = document.getElementById("headerNotifBtn");
  const dropdown = document.getElementById("headerNotifDropdown");
  const wrap = document.getElementById("headerNotifWrap");
  if (!btn || !dropdown || gNotifBound) return;
  gNotifBound = true;

  btn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    const isOpen = !dropdown.hidden;
    dropdown.hidden = isOpen;
    btn.setAttribute("aria-expanded", isOpen ? "false" : "true");
    if (!isOpen) {
      loadNotifications(false);
    }
  });

  dropdown.addEventListener("click", (e) => {
    const closeBtn = e.target.closest("#btnNotifCloseSheet");
    if (closeBtn) {
      e.preventDefault();
      dropdown.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      btn.focus();
      return;
    }
    const pushBtn = e.target.closest("#btnNotifEnablePush");
    if (pushBtn) {
      e.preventDefault();
      if ("Notification" in window && typeof Notification.requestPermission === "function") {
        Notification.requestPermission().then((perm) => {
          showToast(perm === "granted" ? "Đã bật thông báo trình duyệt!" : "Trình duyệt chưa cấp quyền thông báo.", perm === "granted" ? "success" : "info");
        }).catch(() => {});
      } else {
        showToast("Trình duyệt hiện tại không hỗ trợ thông báo đẩy.", "info");
      }
      return;
    }
    const chipBtn = e.target.closest("[data-notif-filter]");
    if (chipBtn) {
      e.preventDefault();
      gNotifFilter = chipBtn.getAttribute("data-notif-filter") || "all";
      dropdown.querySelectorAll("[data-notif-filter]").forEach((c) => {
        c.setAttribute("aria-pressed", c === chipBtn ? "true" : "false");
      });
      renderNotificationDropdown(gNotifItemsCache);
      return;
    }
    const readBtn = e.target.closest('#btnNotifMarkRead, [data-action="notif-read"]');
    if (readBtn) {
      e.preventDefault();
      markNotificationsAsRead();
      return;
    }
    const lookupBtn = e.target.closest("[data-notif-lookup]");
    if (lookupBtn) {
      e.preventDefault();
      const oid = (lookupBtn.getAttribute("data-notif-lookup") || "").trim();
      dropdown.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      window.location.href = oid ? `/tra-cuu?order=${encodeURIComponent(oid)}` : "/tra-cuu";
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !dropdown.hidden) {
      dropdown.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      btn.focus();
    }
  });

  document.addEventListener("click", (e) => {
    if (!dropdown.hidden && wrap && !wrap.contains(e.target)) {
      dropdown.hidden = true;
      btn.setAttribute("aria-expanded", "false");
    }
  });

  // Single light fetch shortly after idle load (never polls in background or while hidden)
  setTimeout(() => {
    if (!document.hidden && gNotifLoadedAt === 0) {
      loadNotifications(false);
    }
  }, 2600);
}

function handleInlinePasteAction(targetId, triggerBtn = null) {
  const inputEl = document.getElementById(targetId);
  if (!inputEl) return;

  const applyPastedValue = (rawText) => {
    const rawTrimmed = String(rawText || "").trim();
    if (!rawTrimmed) {
      showToast("Bộ nhớ tạm đang trống, vui lòng tự dán nội dung.", "info");
      inputEl.focus();
      return;
    }
    let finalVal = rawTrimmed;
    if (targetId === "mxhLinkInput" && typeof extractCleanUrlClient === "function") {
      finalVal = extractCleanUrlClient(rawTrimmed, gMxhPlatform, isCurrentMxhFollowService()) || rawTrimmed;
    }
    inputEl.value = finalVal;
    inputEl.dispatchEvent(new Event("input", { bubbles: true }));
    inputEl.dispatchEvent(new Event("change", { bubbles: true }));
    detectTargetForAutoSwitch(inputEl, finalVal);
    if (targetId === "mxhLinkInput" && typeof scheduleMxhLinkCheck === "function") {
      scheduleMxhLinkCheck(finalVal, { forceRefresh: false, immediate: true });
    }
    showToast(
      finalVal !== rawTrimmed ? "Đã dán và tự động làm sạch link!" : "Đã dán nội dung từ bộ nhớ tạm!",
      "success"
    );
  };

  if (navigator.clipboard && typeof navigator.clipboard.readText === "function") {
    navigator.clipboard.readText()
      .then((text) => applyPastedValue(text))
      .catch(() => {
        inputEl.focus();
        showToast("Trình duyệt đang chặn đọc Clipboard tự động — hãy nhấn giữ ô nhập để Dán.", "info");
      });
  } else {
    inputEl.focus();
    showToast("Hãy nhấn giữ ô nhập và chọn Dán (Paste).", "info");
  }
}

function handleInlineClearAction(targetId) {
  const inputEl = document.getElementById(targetId);
  if (!inputEl) return;
  inputEl.value = "";
  setInputValidationState(inputEl, null);
  inputEl.dispatchEvent(new Event("input", { bubbles: true }));
  inputEl.dispatchEvent(new Event("change", { bubbles: true }));
  if (gPendingPasteSwitch && gPendingPasteSwitch.sourceInputId === targetId) {
    dismissPendingPasteAutoSwitch();
  }
  inputEl.focus();
}

function detectTargetForAutoSwitch(inputEl, rawValue) {
  if (!inputEl) return null;
  const val = String(rawValue ?? inputEl.value ?? "").trim();
  if (!val || val.length < 5) return null;

  const activePanelEl = document.querySelector(".tab-content-panel.active");
  const activeTab = activePanelEl ? String(activePanelEl.id || "").replace(/^panel-/, "") : "";

  let detected = null;
  const platKey = typeof detectMxhPlatformFromUrl === "function" ? detectMxhPlatformFromUrl(val) : "";
  if (platKey) {
    const platLabel = (typeof MXH_PLATFORM_LABELS === "object" && MXH_PLATFORM_LABELS[platKey]) || platKey.toUpperCase();
    detected = { tab: "mxh", platform: platKey, label: platLabel, value: val };
  } else if (inputEl.id !== "locketUserInput" && /(?:locket\.cam|locket\.link|locketgold)/i.test(val)) {
    detected = { tab: "locket", platform: "", label: "Locket Gold", value: val };
  } else if (/--\s*[A-Za-z0-9_-]{4,}\s*--|lienquan.*[?&](?:code|invite)=/i.test(val)) {
    detected = { tab: "chungsuc", platform: "", label: "Chung Sức Liên Quân", value: val };
  } else if (/^\d{6,22}$/.test(val) && !/^0\d{9}$/.test(val)) {
    detected = { tab: "hotlike", platform: "", label: "Tăng Hot Liên Quân", value: val };
  }

  if (!detected) return null;
  const isDifferentTab = Boolean(activeTab && detected.tab !== activeTab);
  const isDifferentMxhPlatform = Boolean(
    activeTab === "mxh" &&
      detected.tab === "mxh" &&
      detected.platform &&
      detected.platform !== (normalizeMxhPlatformKey(gMxhPlatform) || gMxhPlatform)
  );

  if(inputEl.id==="mxhLinkInput"&&detected.tab==="mxh")return null;
  if (!isDifferentTab && !isDifferentMxhPlatform) return null;
  gPendingPasteSwitch = {
    ...detected,
    sourceInputId: inputEl.id || "",
  };
  const bar = document.getElementById("pasteAutoSwitchBar");
  const textEl = document.getElementById("pasteAutoSwitchText");
  if (textEl) {
    textEl.textContent = `Chuyển sang tab ${detected.label} với link này`;
  }
  if (bar) {
    bar.hidden = false;
  }
  return gPendingPasteSwitch;
}

function confirmPendingPasteAutoSwitch() {
  const pending = gPendingPasteSwitch;
  dismissPendingPasteAutoSwitch();
  if (!pending) return;

  if (typeof switchTab === "function") {
    switchTab(pending.tab);
  }
  const destIdMap = {
    hotlike: "hotLikeUid",
    chungsuc: "csCodeInput",
    locket: "locketUserInput",
    mxh: "mxhLinkInput",
    premium: "premTargetInput",
  };
  const destId = destIdMap[pending.tab];
  const destEl = destId ? document.getElementById(destId) : null;
  if (pending.tab === "mxh" && pending.platform && typeof switchMxhPlatformProgrammatically === "function") {
    switchMxhPlatformProgrammatically(pending.platform);
  }
  if (destEl && pending.value) {
    destEl.value = pending.value;
    destEl.dispatchEvent(new Event("input", { bubbles: true }));
    destEl.dispatchEvent(new Event("change", { bubbles: true }));
    if (pending.tab === "mxh" && typeof scheduleMxhLinkCheck === "function") {
      scheduleMxhLinkCheck(pending.value, { forceRefresh: false, immediate: true });
    }
    destEl.focus();
  }
}

function dismissPendingPasteAutoSwitch() {
  gPendingPasteSwitch = null;
  const bar = document.getElementById("pasteAutoSwitchBar");
  if (bar) bar.hidden = true;
}

function initInlineTargetPasteWatcher() {
  ["hotLikeUid", "csCodeInput", "locketUserInput", "mxhLinkInput", "premTargetInput"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el || el.dataset.autoSwitchBound === "1") return;
    el.dataset.autoSwitchBound = "1";
    el.addEventListener("paste", () => {
      setTimeout(() => detectTargetForAutoSwitch(el, el.value), 0);
    });
    el.addEventListener("change", () => {
      detectTargetForAutoSwitch(el, el.value);
    });
  });
}

function getActiveTabCheckoutSnapshot() {
  const activePanel = document.querySelector(".tab-content-panel.active");
  const tab = activePanel ? String(activePanel.id || "").replace(/^panel-/, "") : "";
  if (tab === "hotlike") {
    const svc = document.getElementById("hotLikeSummaryService")?.textContent || "Tăng Hot Liên Quân";
    const qty = document.getElementById("hotLikeSummaryQuantity")?.textContent || "—";
    const amt = Number(window.gHotlikeLastDisplayPrice || window.gHotlikeSubtotalAfterVip || 0);
    return { tab, label: `${svc} (${qty})`, amount: amt, submitId: "btnBuyHotlike" };
  }
  if (tab === "chungsuc") {
    const pkg = document.getElementById("csSummaryPkgName")?.textContent || "Chung Sức Liên Quân";
    const amt = Number(window.gCsLastDisplayPrice || 0);
    return { tab, label: pkg, amount: amt, submitId: "btnSubmitCS" };
  }
  if (tab === "locket") {
    const pkg = document.getElementById("locketSummaryPkg")?.textContent || "Locket Gold";
    const amt = Number(window.gLocketLastDisplayPrice || window.gLocketSubtotal || 0);
    return { tab, label: pkg, amount: amt, submitId: "btnSubmitLocket" };
  }
  if (tab === "mxh") {
    const name = document.getElementById("mxhSummaryName")?.textContent || "Dịch vụ MXH";
    const qty = document.getElementById("mxhSummaryQty")?.textContent || "—";
    const amt = Number(window.gMxhLastDisplayPrice || window.gMxhSubtotalAfterSale || 0);
    return { tab, label: `${name} (${qty})`, amount: amt, submitId: "btnSubmitMXH" };
  }
  if (tab === "premium") {
    const svc = document.getElementById("premSummaryService")?.textContent || "Tài khoản Premium";
    const pkg = document.getElementById("premSummaryPkg")?.textContent || "";
    const amt = Number(window.gPremLastDisplayPrice || window.gPremSubtotal || 0);
    return { tab, label: pkg && pkg !== "--" ? `${svc} · ${pkg}` : svc, amount: amt, submitId: "btnSubmitPremium" };
  }
  return null;
}

// Only lock a known finite out-of-stock package. Zero instant-delivery
// stock can still be purchased in the existing unlimited/backorder mode.
function isSelectedPremiumOutOfStock() {
  const svc = gPremiumServices[gSelectedPremPlatform];
  const pkg = svc?.packages?.[gSelectedPremPkg];
  if (!pkg) return false;
  if (pkg.stock !== undefined && pkg.stock !== null && String(pkg.stock).trim() !== "" && Number(pkg.stock) <= 0) return true;
  const map = window.gPremiumStockVault?.by_premium_key;
  if (!map) return false;
  const sid = String(gSelectedPremPlatform || "").toLowerCase();
  const key = String(gSelectedPremPkg || "").toLowerCase();
  const entry = map[sid + ":" + key] || map[sid + "_" + key] || map[key] || map[sid];
  return Boolean(entry && entry.unlimited === false && Number(entry.available_stock) <= 0);
}

let gMobileCheckoutSyncQueued = false;
// Boot calls this about ten times and each run forces a full style recalculation:
// collapse them into one run just before the next paint.
function syncMobileStickyCheckout() {
  if (gMobileCheckoutSyncQueued) return;
  gMobileCheckoutSyncQueued = true;
  requestAnimationFrame(() => {
    gMobileCheckoutSyncQueued = false;
    applyMobileStickyCheckout();
  });
}

function applyMobileStickyCheckout() {
  const bar = document.getElementById("mobileStickyCheckoutBar");
  const labelEl = document.getElementById("mobileStickyLabel");
  const totalEl = document.getElementById("mobileStickyTotal");
  const button = document.getElementById("btnMobileStickySubmit");
  if (!bar) return;
  const snap = !isLandingStep1() && !document.body.classList.contains("lh-step2-nap")
    ? getActiveTabCheckoutSnapshot() : null;
  const primary = snap && document.getElementById(snap.submitId);
  const mobile = window.matchMedia("(max-width: 768px)").matches;
  const context = Boolean(mobile && snap && primary && primary.closest(".tab-content-panel.active") &&
    primary.parentElement?.getClientRects().length);
  // In-flow checkout: avoid iOS/PWA visual viewport overlays while browsing packages.
  bar.hidden = true;
  document.body.classList.toggle("is-order-checkout-context", context);
  if (snap && primary) {
    if (labelEl) labelEl.textContent = snap.label || "Tổng thanh toán";
    if (totalEl) {
      if (snap.amount > 0) setElementVndPrice(totalEl, snap.amount);
      else {
        totalEl.removeAttribute("data-vnd");
        totalEl.textContent = "—";
      }
    }
    if (button) {
      const out = snap.tab === "premium" && isSelectedPremiumOutOfStock();
      button.disabled = !out && primary.disabled;
      const text = button.querySelector("span");
      if (text) text.textContent = out ? "🔔 Báo khi có hàng" : "Thanh toán";
    }
  }
}

function triggerActiveTabPrimarySubmit() {
  const snap = getActiveTabCheckoutSnapshot();
  if (!snap || !snap.submitId) return;
  if (snap.tab === "premium" && isSelectedPremiumOutOfStock()) {
    openSelectedPremiumRestock();
    return;
  }
  if (typeof closeMobileBottomSheet === "function") closeMobileBottomSheet();
  const btn = document.getElementById(snap.submitId);
  if (btn && !btn.disabled) {
    btn.click();
  } else if (btn && btn.disabled) {
    showToast("Dịch vụ hoặc thông tin hiện tại chưa sẵn sàng để thanh toán.", "warning");
  }
}

function renderMobileSheetCart() {
  const listEl = document.getElementById("mobileSheetCartList");
  const totalEl = document.getElementById("mobileSheetCartTotal");
  if (!listEl) return;
  const items = typeof getCartItems === "function" ? getCartItems() : [];
  if (items.length === 0) {
    listEl.innerHTML = `
      <div class="dth-empty-state" style="padding:16px 10px;">
        <i class="fa-solid fa-bag-shopping"></i>
        <p style="margin:6px 0 0;">Giỏ hàng đang trống. Chọn thêm dịch vụ để thanh toán gộp 1 mã VietQR.</p>
      </div>
    `;
    if (totalEl) setElementVndPrice(totalEl, 0);
    return;
  }
  let total = 0;
  const quote=getCurrentCartQuote(items);
  listEl.innerHTML = items.map((it, idx) => {
    const row=quote?.rows[idx];
    const amt = row ? (row.eligible?row.amount:0) : Math.max(0, Number(it.raw_amount ?? it.amount ?? it.price) || 0);
    total += amt;
    const itemTitle = it.title || it.service_type || "Dịch vụ";
    return `
      <div class="dth-cart-item" data-mobile-cart-idx="${idx}" style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--border-subtle);">
        <div style="min-width:0;flex:1;">
          <div style="font-weight:700;font-size:0.86rem;color:var(--text-primary);">${idx + 1}. ${escapeHtmlSafe(itemTitle)}</div>
          <div style="font-size:0.76rem;color:var(--text-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtmlSafe(it.target || "—")}</div>
          ${["mxh", "hotlike"].includes(it.service_type) && !it.comments ? '<button type="button" class="dth-cart-remove-btn" onclick="openCartModal()">Sửa số lượng</button>' : ""}
        </div>
        <strong class="vip-num" data-vnd="${amt}" style="color:var(--text-tint-gold);flex-shrink:0;">${escapeHtmlSafe(formatDthPrice(amt))}</strong>
        <button type="button" class="dth-cart-remove-btn" data-action="mobile-cart-remove" data-cart-idx="${idx}" aria-label="Xóa ${escapeHtmlSafe(itemTitle)} khỏi giỏ hàng" title="Xóa khỏi giỏ" style="flex-shrink:0;min-width:34px;min-height:34px;padding:4px 8px;display:inline-flex;align-items:center;justify-content:center;">
          <i class="fa-solid fa-trash-can" aria-hidden="true"></i>
        </button>
      </div>
    `;
  }).join("");
  if (totalEl) {
    const vInfo = typeof computeVoucherPreview === "function" ? computeVoucherPreview("cart", total) : { finalAmt: total };
    const afterVoucher = Math.max(0, Number(vInfo.finalAmt || 0));
    const payableTotal = afterVoucher > 0 ? Math.max(2000, afterVoucher) : 0;
    setElementVndPrice(totalEl, payableTotal, {suffix: quote?.ok ? "" : " (tạm tính)"});
  }
}

function renderMobileSheetSummary() {
  const bodyEl = document.getElementById("mobileSheetSummaryBody");
  if (!bodyEl) return;
  const snap = getActiveTabCheckoutSnapshot();
  if (!snap) {
    bodyEl.innerHTML = `<div class="dth-empty-state"><p>Hãy chọn một tab dịch vụ để xem chi tiết đơn hàng.</p></div>`;
    return;
  }
  const active = document.querySelector(".tab-content-panel.active");
  const detailRows = Array.from(active?.querySelectorAll(".order-summary-box .summary-row, #mxhTotalHeroBox .mxh-breakdown-row") || [])
    .filter(row => !row.hidden && row.style.display !== "none" && !row.classList.contains("total-row"))
    .map(row => {
      const label = row.querySelector("span")?.textContent || "";
      const value = row.querySelector("strong")?.textContent || "";
      return `<div class="summary-row"><span>${escapeHtmlSafe(label)}</span><strong>${escapeHtmlSafe(value)}</strong></div>`;
    }).join("");
  const out = snap.tab === "premium" && isSelectedPremiumOutOfStock();
  const disabled = !out && Boolean(document.getElementById(snap.submitId)?.disabled);
  bodyEl.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:10px;">
      ${detailRows || `<div class="summary-row"><span>Gói đã chọn:</span><strong>${escapeHtmlSafe(snap.label)}</strong></div>`}
      <div class="summary-row" style="display:flex;justify-content:space-between;gap:8px;font-size:1.05rem;">
        <span>Tổng thanh toán:</span>
        <strong class="vip-num" data-vnd="${snap.amount}" style="color:var(--text-tint-gold);">${escapeHtmlSafe(formatDthPrice(snap.amount))}</strong>
      </div>
      <button type="button" class="btn-primary-gradient" data-action="mobile-sticky-submit" style="width:100%;margin-top:6px;" ${disabled ? "disabled" : ""}>
        <i class="fa-solid fa-qrcode"></i> ${out ? "🔔 Báo khi có hàng" : "Thanh Toán Ngay"}
      </button>
    </div>
  `;
}

function openMobileBottomSheet(pane = "services") {
  const backdrop = document.getElementById("mobileBottomSheetBackdrop");
  const sheet = document.getElementById("mobileBottomSheet");
  const titleEl = document.getElementById("mobileBottomSheetTitle");
  const servicesPane = document.getElementById("mobileSheetServicesPane");
  const cartPane = document.getElementById("mobileSheetCartPane");
  const summaryPane = document.getElementById("mobileSheetSummaryPane");
  if (!sheet || !backdrop) return;

  const mode = ["services", "cart", "summary"].includes(pane) ? pane : "services";
  if (servicesPane) servicesPane.hidden = mode !== "services";
  if (cartPane) cartPane.hidden = mode !== "cart";
  if (summaryPane) summaryPane.hidden = mode !== "summary";

  if (mode === "cart") {
    if (titleEl) titleEl.textContent = "Giỏ hàng thanh toán gộp";
    renderMobileSheetCart();
  } else if (mode === "summary") {
    if (titleEl) titleEl.textContent = "Chi tiết đơn hàng hiện tại";
    renderMobileSheetSummary();
  } else {
    if (titleEl) titleEl.textContent = "Chọn dịch vụ DTHub";
  }

  backdrop.hidden = false;
  sheet.hidden = false;
}

function closeMobileBottomSheet() {
  const backdrop = document.getElementById("mobileBottomSheetBackdrop");
  const sheet = document.getElementById("mobileBottomSheet");
  if (backdrop) backdrop.hidden = true;
  if (sheet) sheet.hidden = true;
}

function ensureDynamicActionModal(modalId, titleHtml, bodyHtml) {
  let modal = document.getElementById(modalId);
  if (!modal && document.body) {
    modal = document.createElement("div");
    modal.id = modalId;
    modal.className = "modal-backdrop";
    modal.style.display = "none";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.innerHTML = `<div class="modal-card" style="max-width:460px;"></div>`;
    modal.addEventListener("click", (e) => {
      if (e.target === modal) {
        modal.classList.remove("active");
        modal.style.display = "none";
      }
    });
    document.body.appendChild(modal);
  }
  if (!modal) return null;
  const content = modal.querySelector(".modal-card");
  if (content) {
    content.innerHTML = `
      <button type="button" class="modal-close-btn" data-close-dyn-modal="${escapeHtmlSafe(modalId)}" aria-label="Đóng">&times;</button>
      <h3 class="modal-title" style="margin-top:4px;margin-bottom:12px;">${titleHtml}</h3>
      ${bodyHtml}
    `;
    const closeBtn = content.querySelector("[data-close-dyn-modal]");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => {
        modal.classList.remove("active");
        modal.style.display = "none";
      });
    }
  }
  modal.classList.add("active");
  modal.style.display = "flex";
  return modal;
}

function resolveMaintenanceServiceLabel(serviceKey, explicitName = "") {
  const custom = String(explicitName || "").trim();
  if (custom) return custom;
  const key = String(serviceKey || "").trim().toLowerCase();
  const labels = {
    hotlike: "Tăng Hot Liên Quân",
    fire: "Tăng Hot Liên Quân",
    moment: "Tăng Hot Liên Quân",
    chungsuc: "Chung Sức Liên Quân",
    locket: "Locket Gold",
    premium: "Chợ Dịch Vụ Premium",
    mxh: "Dịch vụ MXH",
  };
  return labels[key] || "Dịch vụ DTHub";
}

function openMaintenanceAlertModal(serviceKey = "mxh", serviceName = "") {
  const cleanServiceKey = String(serviceKey || "mxh")
    .trim()
    .replace(/^mxh_general$/i, "mxh")
    .replace(/^mxh_/i, "") || "mxh";
  const svcName = resolveMaintenanceServiceLabel(cleanServiceKey, serviceName);
  let savedZalo = "";
  try { savedZalo = localStorage.getItem("dth_last_zalo") || ""; } catch (_) {}
  const defaultType = savedZalo && /^\d{9,11}$/.test(savedZalo.replace(/\D/g, "")) ? "zalo" : "telegram";

  const bodyHtml = `
    <p style="font-size:0.86rem;color:var(--text-secondary);line-height:1.5;margin-bottom:12px;">
      Nhập số <strong>Zalo</strong> hoặc <strong>@username Telegram</strong> để hệ thống nhắn ngay cho bạn ngay khi <strong>${escapeHtmlSafe(svcName)}</strong> mở lại.
    </p>
    <div style="display:flex;flex-direction:column;gap:10px;">
      <select id="dthMaintContactType" class="form-input" style="padding:9px 12px;border-radius:10px;border:1px solid var(--border-subtle);background:var(--bg-input);color:var(--text-primary);">
        <option value="telegram"${defaultType === "telegram" ? " selected" : ""}>Telegram (@username)</option>
        <option value="zalo"${defaultType === "zalo" ? " selected" : ""}>Zalo (Số điện thoại)</option>
      </select>
      <input type="text" id="dthMaintContactInput" inputmode="${defaultType === "zalo" ? "numeric" : "text"}" class="form-input" value="${escapeHtmlSafe(savedZalo)}" placeholder="${defaultType === "zalo" ? "Nhập SĐT Zalo (VD: 09xx...)" : "@username Telegram..."}" style="padding:10px 12px;border-radius:10px;border:1px solid var(--border-subtle);background:var(--bg-input);color:var(--text-primary);" />
      <button type="button" id="btnSubmitMaintAlert" class="btn-primary-gradient" style="width:100%;padding:11px 16px;">
        <i class="fa-brands fa-telegram"></i> Đăng Ký Nhận Thông Báo
      </button>
      <div id="dthMaintResultBox" hidden style="padding:10px 12px;border-radius:10px;background:var(--bg-tint-emerald);border:1px solid var(--border-tint-emerald);font-size:0.84rem;line-height:1.5;"></div>
    </div>
  `;
  const modal = ensureDynamicActionModal(
    "dthMaintAlertModal",
    '<i class="fa-solid fa-bell text-gold"></i> Thông Báo Khi Mở Lại',
    bodyHtml
  );
  if (!modal) return;

  const submitBtn = document.getElementById("btnSubmitMaintAlert");
  const contactInp = document.getElementById("dthMaintContactInput");
  const typeSel = document.getElementById("dthMaintContactType");
  const resBox = document.getElementById("dthMaintResultBox");
  if (typeSel && contactInp) {
    typeSel.addEventListener("change", () => {
      const isZalo = typeSel.value === "zalo";
      contactInp.setAttribute("inputmode", isZalo ? "numeric" : "text");
      contactInp.placeholder = isZalo ? "Nhập SĐT Zalo (VD: 09xx...)" : "@username Telegram...";
    });
  }
  if (submitBtn) {
    submitBtn.addEventListener("click", async () => {
      if (submitBtn.disabled) return;
      const contact = (contactInp?.value || "").trim();
      if (!contact || contact.length < 3) {
        setInputValidationState(contactInp, false, "Vui lòng nhập @username Telegram hoặc số Zalo hợp lệ.");
        showToast("Vui lòng nhập @username Telegram hoặc số Zalo hợp lệ.", "warning");
        contactInp?.focus();
        return;
      }
      const contactType = typeSel?.value || "telegram";
      let telegramUsername = "";
      let zaloPhone = "";
      if (contactType === "zalo") {
        zaloPhone = contact.replace(/\D/g, "");
        if (zaloPhone.length < 9) {
          setInputValidationState(contactInp, false, "SĐT Zalo không hợp lệ (cần tối thiểu 9 chữ số).");
          showToast("Vui lòng nhập SĐT Zalo hợp lệ (tối thiểu 9 chữ số).", "warning");
          contactInp?.focus();
          return;
        }
      } else {
        const digitsOnly = contact.replace(/\D/g, "");
        if (!contact.startsWith("@") && /^\+?[\d\s.-]+$/.test(contact) && digitsOnly.length >= 9 && digitsOnly.length <= 12) {
          zaloPhone = digitsOnly;
        } else {
          telegramUsername = contact.replace(/^@+/, "").replace(/[^A-Za-z0-9_]/g, "");
          if (telegramUsername.length < 3) {
            setInputValidationState(contactInp, false, "Username Telegram không hợp lệ (tối thiểu 3 ký tự).");
            showToast("Vui lòng nhập @username Telegram hợp lệ.", "warning");
            contactInp?.focus();
            return;
          }
        }
      }
      setInputValidationState(contactInp, true);
      const origHtml = submitBtn.innerHTML;
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đăng ký...';
      try {
        const { res, data } = await safeFetchJson("/api/public/maintenance-alert", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            service_key: cleanServiceKey,
            service_name: svcName,
            telegram_username: telegramUsername,
            zalo_phone: zaloPhone,
          }),
        });
        if (!res.ok || !data || data.ok === false || data.success === false) {
          throw new Error((data && (data.error || data.msg || data.message)) || "Không thể đăng ký thông báo lúc này.");
        }
        const rawBotLink = safeHrefUrl(data.bot_link || "", true);
        const safeBotLink = rawBotLink && rawBotLink !== "#" ? rawBotLink : getSafeTelegramBotStartUrl("");
        const botHandle = String(window.gTelegramBotUsername || "huonglyai_bot").replace(/^@+/, "") || "huonglyai_bot";
        const resultMsg = (data && (data.msg || data.message)) || "Đã lưu đăng ký! Hãy bấm nút bên dưới để Bot tự động Telegram có thể nhắn tin cho bạn.";
        if (resBox) {
          resBox.hidden = false;
          resBox.innerHTML = `
            <div style="font-weight:700;color:var(--text-tint-emerald);margin-bottom:6px;">✓ ${escapeHtmlSafe(resultMsg)}</div>
            <a href="${escapeHtmlSafe(safeBotLink)}" target="_blank" rel="noopener noreferrer" class="btn-secondary-glass" style="display:inline-flex;align-items:center;gap:6px;text-decoration:none;padding:6px 12px;">
              <i class="fa-brands fa-telegram"></i> Mở Bot tự động (@${escapeHtmlSafe(botHandle)}) & Bấm Start
            </a>
          `;
        }
        showToast("Đã đăng ký nhận thông báo bảo trì!", "success");
      } catch (err) {
        showToast(err?.message || "Lỗi kết nối khi đăng ký thông báo.", "error");
      } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = origHtml;
      }
    });
  }
}

function openSupportTicketModal(orderId = "", defaultZalo = "") {
  let savedZalo = String(defaultZalo || "").trim();
  if (!savedZalo) {
    try { savedZalo = localStorage.getItem("dth_last_zalo") || ""; } catch (_) {}
  }

  const bodyHtml = `
    <p style="font-size:0.84rem;color:var(--text-secondary);line-height:1.45;margin-bottom:10px;">
      Gửi yêu cầu bảo hành hoặc hỗ trợ đơn hàng trực tiếp tới hộp thư Admin Inbox.
    </p>
    <div style="display:flex;flex-direction:column;gap:10px;">
      <input type="text" id="dthTicketOrderInput" class="form-input" value="${escapeHtmlSafe(orderId)}" placeholder="Mã đơn hàng (VD: TT123456)" style="padding:9px 12px;border-radius:10px;border:1px solid var(--border-subtle);background:var(--bg-input);color:var(--text-primary);" />
      <input type="text" id="dthTicketZaloInput" inputmode="numeric" class="form-input" value="${escapeHtmlSafe(savedZalo)}" placeholder="Số Zalo hoặc @Telegram liên hệ" style="padding:9px 12px;border-radius:10px;border:1px solid var(--border-subtle);background:var(--bg-input);color:var(--text-primary);" />
      <select id="dthTicketCategory" class="form-input" style="padding:9px 12px;border-radius:10px;border:1px solid var(--border-subtle);background:var(--bg-input);color:var(--text-primary);">
        <option value="warranty_refill">Yêu cầu bảo hành / bù tụt</option>
        <option value="order_delay">Đơn xử lý chậm / chưa lên</option>
        <option value="wrong_link">Nhầm link / cần hỗ trợ kiểm tra</option>
        <option value="other">Vấn đề khác</option>
      </select>
      <textarea id="dthTicketMsgInput" rows="3" class="form-input" placeholder="Mô tả chi tiết vấn đề cần hỗ trợ..." style="padding:9px 12px;border-radius:10px;border:1px solid var(--border-subtle);background:var(--bg-input);color:var(--text-primary);resize:vertical;"></textarea>
      <button type="button" id="btnSubmitSupportTicket" class="btn-primary-gradient" style="width:100%;padding:11px 16px;">
        <i class="fa-solid fa-paper-plane"></i> Gửi Ticket Hỗ Trợ
      </button>
    </div>
  `;
  const modal = ensureDynamicActionModal(
    "dthSupportTicketModal",
    '<i class="fa-solid fa-life-ring text-cyan"></i> Tạo Ticket Hỗ Trợ / Bảo Hành',
    bodyHtml
  );
  if (!modal) return;

  const submitBtn = document.getElementById("btnSubmitSupportTicket");
  const oidInp = document.getElementById("dthTicketOrderInput");
  const zaloInp = document.getElementById("dthTicketZaloInput");
  const catSel = document.getElementById("dthTicketCategory");
  const msgInp = document.getElementById("dthTicketMsgInput");
  if (submitBtn) {
    submitBtn.addEventListener("click", async () => {
      if (submitBtn.disabled) return;
      const oid = (oidInp?.value || "").trim().toUpperCase();
      const contact = (zaloInp?.value || "").trim();
      const message = (msgInp?.value || "").trim();
      if (!oid) {
        setInputValidationState(oidInp, false, "Vui lòng nhập Mã đơn hàng cần hỗ trợ.");
        showToast("Vui lòng nhập Mã đơn hàng cần hỗ trợ.", "warning");
        oidInp?.focus();
        return;
      }
      if (!contact || contact.length < 4) {
        setInputValidationState(zaloInp, false, "Vui lòng nhập số Zalo hoặc @Telegram để Admin phản hồi.");
        showToast("Vui lòng nhập số Zalo hoặc @Telegram để Admin phản hồi.", "warning");
        zaloInp?.focus();
        return;
      }
      if (!message || message.length < 5) {
        setInputValidationState(msgInp, false, "Vui lòng nhập nội dung mô tả ngắn (tối thiểu 5 ký tự).");
        showToast("Vui lòng nhập nội dung mô tả ngắn (tối thiểu 5 ký tự).", "warning");
        msgInp?.focus();
        return;
      }
      setInputValidationState(oidInp, true);
      setInputValidationState(zaloInp, true);
      setInputValidationState(msgInp, true);

      const selectedOpt = catSel && catSel.options && catSel.selectedIndex >= 0
        ? catSel.options[catSel.selectedIndex]
        : null;
      const categoryLabel = (selectedOpt ? selectedOpt.textContent : "").trim() || "Yêu cầu hỗ trợ đơn hàng";
      const subject = oid ? `[#${oid}] ${categoryLabel}` : categoryLabel;

      const origHtml = submitBtn.innerHTML;
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gửi...';
      try {
        const { res, data } = await safeFetchJson("/api/public/support-tickets", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            order_code: oid,
            zalo_phone: contact,
            zalo: contact,
            contact,
            subject,
            issue_type: catSel?.value || "warranty_refill",
            body: message,
            message,
          }),
        });
        if (!res.ok || !data || data.ok === false || data.success === false) {
          throw new Error((data && (data.error || data.msg || data.message)) || "Không thể gửi Ticket hỗ trợ lúc này.");
        }
        const ticketCode = (data.ticket && data.ticket.ticket_code) || data.ticket_code || data.ticket_id || "";
        showToast(
          ticketCode
            ? `Đã gửi Ticket #${ticketCode} tới Admin Inbox!`
            : "Đã gửi Ticket hỗ trợ tới Admin Inbox!",
          "success"
        );
        modal.classList.remove("active");
        modal.style.display = "none";
      } catch (err) {
        showToast(err?.message || "Lỗi kết nối khi gửi Ticket.", "error");
      } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = origHtml;
      }
    });
  }
}

function triggerLightConfetti(orderId = "") {
  try {
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
  } catch (_) {}
  const key = String(orderId || "global").trim().toUpperCase();
  try {
    const doneList = JSON.parse(localStorage.getItem(CONFETTI_DONE_STORAGE_KEY) || "[]");
    if (Array.isArray(doneList) && doneList.includes(key)) return;
    const next = Array.isArray(doneList) ? doneList : [];
    next.push(key);
    localStorage.setItem(CONFETTI_DONE_STORAGE_KEY, JSON.stringify(next.slice(-30)));
  } catch (_) {}

  if (!document.body || typeof document.createElement !== "function") return;
  const layer = document.createElement("div");
  layer.className = "dth-confetti-layer";
  layer.setAttribute("aria-hidden", "true");
  const colors = ["#FAC10A", "#38BDF8", "#10B981", "#F472B6", "#A78BFA"];
  for (let i = 0; i < 24; i++) {
    const piece = document.createElement("span");
    piece.className = "dth-confetti-piece";
    piece.style.left = `${Math.round((i / 24) * 96 + (i % 3))}%`;
    piece.style.backgroundColor = colors[i % colors.length];
    piece.style.animationDelay = `${(i % 6) * 65}ms`;
    layer.appendChild(piece);
  }
  document.body.appendChild(layer);
  setTimeout(() => {
    try { layer.remove(); } catch (_) {}
  }, 2200);
}

function initDthUiEnhancements() {
  if (gDthUiEnhancementsBound) return;
  gDthUiEnhancementsBound = true;

  try { initUtilityStripSync(); } catch (_) {}
  try { initDthSideDrawer(); } catch (_) {}
  try { initHeaderNotificationBell(); } catch (_) {}
  try { initInlineTargetPasteWatcher(); } catch (_) {}
  try { renderCartBadge(); } catch (_) {}
  try { stripInvalidDomIds(document); } catch (_) {}
  try { syncMobileStickyCheckout(); } catch (_) {}
  window.matchMedia("(max-width: 768px)").addEventListener?.("change", syncMobileStickyCheckout);
  if (typeof MutationObserver === "function") {
    const checkoutObserver = new MutationObserver(() => syncMobileStickyCheckout());
    ["btnBuyHotlike", "btnSubmitCS", "btnSubmitLocket", "btnSubmitMXH", "btnSubmitPremium"].forEach(id => {
      const primary = document.getElementById(id);
      if (primary) checkoutObserver.observe(primary, { attributes: true, attributeFilter: ["disabled"] });
    });
  }
  try { refreshAllCurrencyDisplays(); } catch (_) {}

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const notifDropdown = document.getElementById("headerNotifDropdown");
    const notifBtn = document.getElementById("headerNotifBtn");
    if (notifDropdown && !notifDropdown.hidden) {
      notifDropdown.hidden = true;
      if (notifBtn) notifBtn.setAttribute("aria-expanded", "false");
    }
    const sheet = document.getElementById("mobileBottomSheet");
    if (sheet && !sheet.hidden) {
      closeMobileBottomSheet();
    }
    const sideDrawer = document.getElementById("dthSideDrawer");
    if (sideDrawer && sideDrawer.classList.contains("is-open")) {
      closeDthSideDrawer(true);
    }
    ["dthMaintAlertModal", "dthSupportTicketModal"].forEach((mid) => {
      const m = document.getElementById(mid);
      if (m && m.style.display !== "none") {
        m.classList.remove("active");
        m.style.display = "none";
      }
    });
  });
}

window.DTHStorefrontUX = {
  init: initDthUiEnhancements,
  loadNotifications,
  markNotificationsAsRead,
  openMobileBottomSheet,
  closeMobileBottomSheet,
  openSideDrawer: openDthSideDrawer,
  closeSideDrawer: closeDthSideDrawer,
  syncMobileStickyCheckout,
  openMaintenanceAlertModal,
  openSupportTicketModal,
  triggerLightConfetti,
  refreshAllCurrencyDisplays,
};

window.GiftCodePortal = GiftCodePortal;
window.TrafficBeacon = TrafficBeacon;
window.reorderLookupItem = reorderLookupItem;
window.reorderLookupBatch = reorderLookupBatch;
window.transferToolUidToMxh = transferToolUidToMxh;
window.initLegalCenterPage = initLegalCenterPage;
window.ensurePrivacyConsentForOrder = ensurePrivacyConsentForOrder;
window.clearLocalPrivacyDataOnDevice = clearLocalPrivacyDataOnDevice;

function runDthPortalBoot() {
  if (document.body && document.body.dataset && document.body.dataset.page === "legal") {
    try { initLegalCenterPage(); } catch (e) { console.error("initLegalCenterPage error:", e); }
    return;
  }
  const premiumForm = document.getElementById("premiumOrderForm");
  if (premiumForm) premiumForm.noValidate = true;
  try { initPrivacyConsentControls(); } catch (e) { console.error("initPrivacyConsentControls error:", e); }
  try { bootstrapApp(); } catch (e) { console.error("bootstrapApp error:", e); }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", runDthPortalBoot, { once: true });
} else {
  runDthPortalBoot();
}
