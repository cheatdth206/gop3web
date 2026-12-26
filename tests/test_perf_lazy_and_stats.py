import json
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def test_app_js_tab_lazy_loading_and_session_storage_guards():
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    # Centralized lazy-load flags & dispatch inside switchTab
    for marker in (
        "const gTabDataLoaded",
        "const gTabDataLoading",
        "function ensureTabDataLoaded(",
        "ensureTabDataLoaded(tabKey);",
        "function ensureChungSucPackagesLoaded(",
        "function ensureMxhServicesLoaded(",
        "function ensurePremiumServicesLoaded(",
        'isPanelActive("panel-chungsuc")',
        'isPanelActive("panel-mxh")',
        'isPanelActive("panel-premium")',
        'sessionStorage.getItem("dth_cs_packages")',
        'sessionStorage.getItem("dth_mxh_services")',
        'sessionStorage.getItem("dth_premium_services")',
        "window.gServicesEnabled && typeof window.gServicesEnabled.premium",
    ):
        assert marker in app_js, f"Missing marker in app.js: {marker}"

    # Verify initChungSuc / initMxh / initPremium do NOT unconditionally fetch on startup
    init_cs_block = app_js.split("function initChungSuc()")[1].split("function renderCsPackages")[0]
    assert 'fetch("/api/chungsuc/packages")' not in init_cs_block

    init_mxh_block = app_js.split("function initMxh()")[1].split("// Platform Filter Pills")[0]
    assert 'fetch("/api/mxh/services")' not in init_mxh_block

    init_prem_block = app_js.split("function initPremium()")[1].split("function pasteToPremTarget")[0]
    assert 'fetch("/api/premium/services")' not in init_prem_block


def test_admin_stats_shared_promise_and_3s_cache_runtime():
    """Execute admin_core.js + dashboard.js stats deduplication behavior in Node.js sandbox."""
    node_script = r"""
const fs = require("fs");
const vm = require("vm");

let statsFetchCount = 0;
const statsUrls = [];
let resolvePendingFetch = null;

const elements = {
  adminLayout: { dataset: { adminPage: "dashboard" }, classList: { toggle() {}, add() {}, remove() {} } },
  badgeCountCs: { textContent: "" },
  badgeCountHl: { textContent: "" },
  badgeCountLk: { textContent: "" },
  badgeCountMxh: { textContent: "" },
  badgeCountPr: { textContent: "" },
  badgeCountGifts: { textContent: "" },
  topbarPendingCount: { textContent: "" },
  topbarPendingBadge: { classList: { toggle() {} } },
};

const sandbox = {
  console,
  setTimeout,
  clearTimeout,
  Date,
  Promise,
  URL,
  URLSearchParams,
  Headers: globalThis.Headers,
  AbortController: globalThis.AbortController,
  CustomEvent: class CustomEvent { constructor(name, init) { this.type = name; this.detail = init?.detail; } },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  window: null,
  document: {
    readyState: "loading",
    hidden: false,
    documentElement: { classList: { remove() {}, add() {} } },
    body: { style: {}, appendChild() {} },
    getElementById: (id) => elements[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, setAttribute() {}, querySelector: () => null }),
  },
  fetch: (url) => {
    if (String(url).startsWith("/api/admin/stats")) {
      statsFetchCount += 1;
      statsUrls.push(String(url));
      const badgesOnly = String(url).includes("view=badges");
      return new Promise((resolve) => {
        resolvePendingFetch = () => resolve({
          ok: true,
          status: 200,
          text: async () => JSON.stringify({
            ok: true,
            success: true,
            counts: { chungsuc: 2, hotlike: 3, locket: 1, mxh: 4, premium: 1, gifts: 0, all: 11 },
            status_counts: { PENDING: 2 },
            ...(badgesOnly ? { view: "badges" } : { total_revenue: 500000 }),
          }),
        });
      });
    }
    return Promise.resolve({ ok: true, status: 200, text: async () => "{}" });
  },
};
sandbox.window = sandbox;
sandbox.window.location = { href: "http://127.0.0.1/admin", origin: "http://127.0.0.1", pathname: "/admin", search: "", hash: "" };
sandbox.window.history = { replaceState() {} };
sandbox.window.addEventListener = () => {};
// The menu asks the browser whether it is a drawer (every browser has this; the stand-in window did not).
sandbox.window.matchMedia = () => ({ matches: false, addEventListener() {} });
sandbox.window.dispatchEvent = () => {};

const coreCode = fs.readFileSync("static/js/admin_core.js", "utf8");
vm.runInNewContext(coreCode, sandbox, { filename: "admin_core.js" });

(async () => {
  // Simulate dashboard.js + admin_core.boot() calling stats simultaneously on /admin load
  const p1 = sandbox.AdminCore.getSharedStats();
  const p2 = sandbox.AdminCore.refreshSidebarCounts();
  if (statsFetchCount !== 1) {
    throw new Error("Expected 1 in-flight fetch, got " + statsFetchCount);
  }
  resolvePendingFetch();
  const [d1, d2] = await Promise.all([p1, p2]);
  if (!d1 || d1 !== d2) {
    throw new Error("Expected identical shared stats object");
  }

  // Subsequent call within 3s cache window must NOT trigger a second fetch
  const d3 = await sandbox.AdminCore.getSharedStats();
  if (statsFetchCount !== 1 || d3 !== d1) {
    throw new Error("Expected cached stats within 3s window, fetchCount=" + statsFetchCount);
  }

  // Explicit { force: true } bypasses cache and triggers fetch #2
  const pForce = sandbox.AdminCore.getSharedStats({ force: true });
  if (statsFetchCount !== 2) {
    throw new Error("Expected forced refresh to trigger fetch #2, got " + statsFetchCount);
  }
  resolvePendingFetch();
  await pForce;

  // Other admin pages request just badge counts; repeated requests coalesce
  // and keep the complete dashboard payload isolated.
  elements.adminLayout.dataset.adminPage = "stock-vault";
  const pBadge1 = sandbox.AdminCore.refreshSidebarCounts();
  const pBadge2 = sandbox.AdminCore.refreshSidebarCounts();
  if (statsFetchCount !== 3 || !statsUrls[2].includes("view=badges")) {
    throw new Error("Expected exactly one lightweight sidebar query");
  }
  resolvePendingFetch();
  const [bd1, bd2] = await Promise.all([pBadge1, pBadge2]);
  if (bd1 !== bd2 || bd1.view !== "badges" || "total_revenue" in bd1) {
    throw new Error("Expected identical lightweight payload");
  }
  const cachedBadge = await sandbox.AdminCore.refreshSidebarCounts();
  if (statsFetchCount !== 3 || cachedBadge !== bd1) {
    throw new Error("Expected cached lightweight payload");
  }
  const forcedBadge = sandbox.AdminCore.refreshSidebarCounts({ force: true });
  if (statsFetchCount !== 4 || !statsUrls[3].includes("view=badges")) {
    throw new Error("Expected forced lightweight refresh");
  }
  resolvePendingFetch();
  await forcedBadge;
  elements.adminLayout.dataset.adminPage = "dashboard";
  const full = await sandbox.AdminCore.getSharedStats();
  if (statsFetchCount !== 4 || full.total_revenue !== 500000 || full.view === "badges") {
    throw new Error("Lightweight cache must never replace dashboard finance data");
  }

  console.log(JSON.stringify({ ok: true, statsFetchCount }));
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(
        ["node", "-e", node_script],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["ok"] is True
    assert out["statsFetchCount"] == 4
