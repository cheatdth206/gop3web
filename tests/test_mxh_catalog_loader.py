"""BUG-003: execute the actual MXH loader/error/submit functions against mocked fetch/DOM."""
from pathlib import Path
import subprocess


APP_JS = Path(__file__).resolve().parents[1] / "static" / "js" / "app.js"


def _section(source, start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


def test_mxh_catalog_js_syntax():
    checked = subprocess.run(["node", "--check", str(APP_JS)], capture_output=True, text=True, timeout=20)
    assert checked.returncode == 0, checked.stderr


def test_actual_mxh_catalog_loader_failure_retry_timeout_and_stale_order_guard():
    source = APP_JS.read_text(encoding="utf-8")
    assert "const MXH_CATALOG_TIMEOUT_MS = 12000;" in source
    functions = "\n".join([
        _section(source, "function isMxhCatalogPayload(", "function initMxh()"),
        _section(source, "function renderMxhSmartPicker()", "function updateMxhRadioSelectionInPlace("),
        _section(source, "async function handleMxhSubmit()", "// 4. ORDER LOOKUP"),
        _section(source, "async function pollLiveCatalogVersion(", "window.pollLiveCatalogVersion ="),
    ])
    prelude = r"""
const assert = require("assert");
let retryHandler;
const list = {
    attrs: {},
    innerHTML: "",
    setAttribute(k, v) { this.attrs[k] = v; },
    removeAttribute(k) { delete this.attrs[k]; },
    querySelector(sel) {
        if (sel === "[data-mxh-catalog-retry]" && this.innerHTML.includes("data-mxh-catalog-retry")) {
            return { addEventListener(_event, cb) { retryHandler = cb; } };
        }
        return null;
    },
};
const submit = { disabled: false };
const document = { hidden: false, getElementById(k) {
    if (k === "panel-mxh" || k === "mxhServerList") return list;
    if (k === "btnSubmitMXH") return submit;
    return null;
}};
let gMxhServicesPromise = null, gMxhCatalogLoadError = false, gMxhCatalogLoadSequence = 0;
const MXH_CATALOG_TIMEOUT_MS = 40; // same timeout path, shortened only in the test
const gTabDataLoading = { mxh: false }, gTabDataLoaded = { mxh: false };
let gMxhServices = [], gMxhFeatured = [], gMxhSelectedService = null;
let gMxhFilteredServices = [], gMxhRenderedCount = 0;
let gKnownCatalogVersion = "", summaryLoading = false, cacheWrites = 0, applied = 0, lastPreserve = null;
let gCatalogPollInFlight = false, gCatalogLastPollAt = 0, isMxhSubmitting = false;
const MXH_CACHE_STORAGE_KEY = "mxh", MXH_CACHE_TS_STORAGE_KEY = "mxh_ts", MXH_CACHE_VER_STORAGE_KEY = "mxh_ver";
const CATALOG_VERSION_STORAGE_KEY = "catalog", PREMIUM_CACHE_STORAGE_KEY = "prem",
      PREMIUM_CACHE_TS_STORAGE_KEY = "prem_ts", PREMIUM_CACHE_VER_STORAGE_KEY = "prem_ver";
const sessionStorage = { getItem: () => null, removeItem: () => {} };
const localStorage = { getItem: () => null, removeItem: () => {}, setItem: () => {} };
const readStoredCatalogCache = () => null;
const canPersistPassiveStorage = () => false;
const applyMxhMaintenanceStatus = () => {};
const syncMxhAutoDetection = () => {};
const updateMxhFilterBadges = () => {};
const updateMxhCalloutCards = () => {};
const setMxhSummaryLoading = v => { summaryLoading = v; };
const writeStoredCatalogCache = () => { cacheWrites += 1; };
const isUserRecentlyActive = () => true;
const isPanelActive = () => true;
const getCachedCatalogVersionForKey = () => gKnownCatalogVersion;
const syncLiveCatalogVersion = () => false;
let warnings = [];
const showToast = msg => { warnings.push(msg); };
const safeFetchJson = () => { throw Error("unverified catalog attempted order creation"); };
const populateMxhCatalogSelect = (_search, options) => {
    applied += 1;
    lastPreserve = options.preserveUserState;
    gMxhSelectedService = gMxhServices[0] || null;
    submit.disabled = !gMxhSelectedService;
    summaryLoading = false;
    list.innerHTML = gMxhSelectedService ? "VALID CATALOG" : "VALID EMPTY CATALOG";
};
let fetch;
function reset() {
    gMxhServicesPromise = null; gMxhCatalogLoadError = false; gMxhCatalogLoadSequence = 0; gMxhCatalogFetchedAt = 0;
    gTabDataLoaded.mxh = false; gTabDataLoading.mxh = false;
    gMxhServices = []; gMxhFeatured = []; gMxhSelectedService = null;
    gKnownCatalogVersion = ""; list.innerHTML = ""; list.attrs = {}; submit.disabled = false;
    cacheWrites = 0; applied = 0; lastPreserve = null; retryHandler = null; summaryLoading = false;
    warnings = []; gCatalogPollInFlight = false; gCatalogLastPollAt = 0;
}
const good = price => ({success: true, services: [{service_id: 23820, name: "TikTok views", price_per_unit: price}],
                       featured: [], catalog_version: "v1"});
const response = data => ({ok: true, json: async () => data});
function assertError() {
    assert(gMxhCatalogLoadError);
    assert(!gTabDataLoading.mxh && gMxhServicesPromise === null);
    assert(!list.attrs["aria-busy"] && !summaryLoading);
    assert(!list.innerHTML.includes("dth-skeleton"));
    assert(list.innerHTML.includes('role="status"') && list.innerHTML.includes("Thử lại"));
    assert(typeof retryHandler === "function" && submit.disabled);
}
"""
    scenarios = r"""
(async () => {
    for (const [name, fn] of [
        ["HTTP 500 with misleading success JSON", () => Promise.resolve({ok: false, json: () => Promise.resolve(good(1.96))})],
        ["offline", () => Promise.reject(new Error("offline"))],
        ["invalid JSON", () => Promise.resolve({ok: true, json: () => Promise.reject(new Error("invalid JSON"))})],
        ["bad shape", () => Promise.resolve(response({success: true, services: null}))],
    ]) {
        reset(); fetch = fn;
        await ensureMxhServicesLoaded();
        assertError();
        assert(!gTabDataLoaded.mxh && gMxhServices.length === 0 && cacheWrites === 0 && applied === 0);
        renderMxhSmartPicker(); // filters cannot erase the error/retry state
        assertError();
        console.log(name, "=> error/retry, no cached fake data");
    }

    reset();
    let timedSignal = null;
    fetch = (_url, opts) => { timedSignal = opts.signal; return new Promise(() => {}); };
    await ensureMxhServicesLoaded();
    assertError();
    assert(timedSignal && timedSignal.aborted);
    console.log("hung fetch => timeout and abort");

    let requests = 0;
    fetch = url => {
        requests += 1; assert(url.includes("?fresh=1")); return Promise.resolve(response(good(1.96)));
    };
    retryHandler();
    const pending = gMxhServicesPromise;
    assert(pending && ensureMxhServicesLoaded(true) === pending);
    await pending;
    assert(requests === 1 && list.innerHTML === "VALID CATALOG");
    assert(gTabDataLoaded.mxh && !gMxhCatalogLoadError && !gTabDataLoading.mxh && !submit.disabled);
    assert(cacheWrites === 1 && applied === 1 && lastPreserve === true);
    console.log("retry click => one request, correct recovered catalog");

    const previous = gMxhServices;
    const selected = gMxhSelectedService;
    fetch = () => Promise.reject(new Error("refresh failed"));
    await ensureMxhServicesLoaded(true, { preserveUserState: true });
    assertError();
    assert(gMxhServices === previous && gMxhSelectedService === selected && cacheWrites === 1 && applied === 1);
    await handleMxhSubmit();
    assert(warnings.length === 1 && warnings[0].includes("Chưa xác minh"));
    console.log("failed refresh => previous data retained, direct order blocked");

    fetch = () => Promise.resolve(response(good(2.01)));
    await pollLiveCatalogVersion({immediate: true});
    assert(!gMxhCatalogLoadError && !submit.disabled && gMxhServices[0].price_per_unit === 2.01);
    assert(lastPreserve === true);
    console.log("poll recovery => valid catalog restored even when version unchanged");

    reset();
    let releaseOldPoll;
    fetch = url => url.includes("?fresh=1")
        ? Promise.resolve(response(good(2.01)))
        : new Promise(resolve => { releaseOldPoll = resolve; });
    const poll = pollLiveCatalogVersion({immediate: true});
    await Promise.resolve(); // poll's fetch scheduled
    await ensureMxhServicesLoaded(true);
    releaseOldPoll(response(good(1.85)));
    assert(await poll === false);
    assert(gMxhServices[0].price_per_unit === 2.01);
    console.log("late poll cannot overwrite newer catalog");

    reset();
    fetch = () => Promise.resolve(response({success: true, services: [], featured: []}));
    await ensureMxhServicesLoaded();
    assert(gTabDataLoaded.mxh && !gMxhCatalogLoadError && !gTabDataLoading.mxh);
    assert(list.innerHTML === "VALID EMPTY CATALOG" && submit.disabled);
    console.log("valid empty catalog is not a network error");
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
    result = subprocess.run(["node", "-"], input=prelude + "\n" + functions + "\n" + scenarios,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    for evidence in ("error/retry, no cached fake data", "timeout and abort", "correct recovered catalog",
                     "direct order blocked", "valid catalog restored", "cannot overwrite newer catalog",
                     "valid empty catalog is not a network error"):
        assert evidence in result.stdout
    assert 'Chưa xác minh được bảng giá MXH. Vui lòng thử lại trước khi thêm vào giỏ.' in source
