/* DTHub PWA Service Worker (Complete PWA Runtime Caching + Web Push)
 * - Precaches /offline fallback + core PWA icons
 * - Network-first with 3s timeout for allowlisted public read-only APIs
 * - Stale-while-revalidate for static/public HTML pages (with /offline fallback) & static CSS/JS
 * - Cache-first for images (maxEntries=60, maxAge=7d) and fonts (maxEntries=30, maxAge=30d)
 * - Strictly NEVER caches /admin, /api/auth/*, /dang-nhap, /tai-khoan, /tra-cuu, /pay, /gift,
 *   or ANY response containing Set-Cookie / Cache-Control: no-store|private
 * - Handles Web Push notifications & click routing
 */

const SHELL_CACHE = 'dthub-shell-v16';
const PAGES_CACHE = 'dthub-pages-v15';
const IMAGE_CACHE = 'dthub-img-v4';
const FONT_CACHE = 'dthub-fonts-v4';
const API_CACHE = 'dthub-api-v6';
const HANDBOOK_BUILD_REV = '20261224-ui15';
const HANDBOOK_CACHE = `dthub-handbook-${HANDBOOK_BUILD_REV}`;
const VALID_CACHES = new Set([SHELL_CACHE, PAGES_CACHE, IMAGE_CACHE, FONT_CACHE, API_CACHE, HANDBOOK_CACHE]);

const IMAGE_MAX_ENTRIES = 60;
const IMAGE_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
const FONT_MAX_ENTRIES = 30;
const FONT_MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000;
const PAGES_MAX_ENTRIES = 40;
const API_TIMEOUT_MS = 3000;

const PRECACHE_URLS = [
  '/offline',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
  '/static/icons/icon-maskable-512.png',
  '/static/apple-touch-icon.png',
];

const HANDBOOK_PRECACHE_URLS = [
  '/so-tay',
  '/so-tay/dat-don',
  '/so-tay/quet-vietqr',
  '/so-tay/tra-cuu-don',
  '/so-tay/checklist-buff',
  '/so-tay/faq',
  '/so-tay/ho-tro',
  '/static/images/handbook/order-flow.svg',
  '/static/images/handbook/vietqr-guide.svg',
  '/static/images/handbook/order-track.svg',
];

const NEVER_CACHE_PREFIXES = [
  '/admin',
  '/api',
  '/api/admin',
  '/api/auth',
  '/api/auth/zalo',
  '/api/auth/telegram',
  '/api/auth/magic-link',
  '/api/account',
  '/api/tra-cuu',
  '/api/push',
  '/api/v1',
  '/dang-nhap',
  '/tai-khoan',
  '/tra-cuu',
  '/don-hang',
  '/track',
  '/pay',
  '/gift',
  '/gop-quy',
  '/modules/',
  '/download',
  '/static/videos/',
  '/static/modules/',
];

const PUBLIC_CACHEABLE_APIS = [
  '/api/public/trust-stats',
  '/api/public/config',
  '/api/public/services',
  '/api/public/home-feed',
  '/api/public/trending-packages',
  '/api/public/bundles',
  '/api/public/vip-tiers',
  '/api/public/exchange-rate',
  '/api/public/verified-reviews',
  '/api/public/feature-flags',
  '/api/packages',
  '/api/mxh/services',
  '/api/premium/services',
  '/api/chungsuc/packages',
  '/api/tools/trending-hashtags',
  '/api/reviews/v2',
];

const STATIC_CACHEABLE_PAGES = new Set([
  '/',
  '/blog',
  '/danh-gia',
  '/uy-tin',
  '/dac-quyen-vip',
  '/moc-vip',
  '/status',
  '/privacy',
  '/terms',
  '/refund-policy',
  '/tao-bio-mien-phi',
  '/tao-ten-ki-tu-dac-biet-lien-quan',
  '/pk-do-hot-lien-quan',
  '/cham-diem-kenh-tiktok',
  '/hashtag-xu-huong',
  '/tao-khung-avatar',
  '/tao-gop-quy',
  '/kiem-tra-shadowban-tiktok',
  '/tinh-thu-nhap-kenh',
  '/mod-aov',
]);

const STATIC_CACHEABLE_PAGE_PREFIXES = ['/dich-vu/'];
const BYPASS_QUERY_KEYS = ['fresh', 'nocache', 't', 'phone', 'zalo', 'ref', 'ref_code', 'uid_a', 'uid_b', 'edit'];

const DYNAMIC_EXT_RE = /\.(?:mobileconfig|sgmodule)$/i;
const IMAGE_EXT_RE = /\.(?:png|jpg|jpeg|webp|avif|gif|svg|ico)$/i;
const FONT_EXT_RE = /\.(?:woff2?|ttf|otf|eot)$/i;
const STATIC_ASSET_RE = /\.(?:css|js)$/i;

self.addEventListener('install', (event) => {
  event.waitUntil(
    Promise.all([
      caches.open(SHELL_CACHE).then((cache) => Promise.allSettled(PRECACHE_URLS.map((u) => cache.add(u)))),
      caches.open(HANDBOOK_CACHE).then(async (cache) => {
        // Precache exactly the stylesheet/script URLs referenced by the current
        // HTML. Never mix a new document with unversioned old CSS.
        const assets = new Set();
        await Promise.allSettled(HANDBOOK_PRECACHE_URLS.map(async (u) => {
          try {
            const response = await fetch(u, {cache:'no-cache'});
            if (!isResponseCacheable(response)) return;
            await cache.put(u, response.clone());
            if (!isHandbookRoute(u)) return;
            const html = await response.text();
            for (const m of html.matchAll(/(?:href|src)=["']([^"']+)["']/gi)) {
              try {
                const url = new URL(m[1].replace(/&amp;/g,'&'), self.location.origin);
                if (url.origin === self.location.origin && url.pathname.startsWith('/static/') && STATIC_ASSET_RE.test(url.pathname)) assets.add(url.href);
              } catch (_) {}
            }
          } catch (_) {}
        }));
        await Promise.allSettled([...assets].map(async (u) => {
          try { const response = await fetch(u, {cache:'no-cache'}); if (isResponseCacheable(response)) await cache.put(u,response); } catch (_) {}
        }));
      }),
    ]).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('dthub-') && !VALID_CACHES.has(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event && event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function hasBypassQuery(url) {
  for (let i = 0; i < BYPASS_QUERY_KEYS.length; i += 1) {
    if (url.searchParams.has(BYPASS_QUERY_KEYS[i])) return true;
  }
  return false;
}

function shouldBypassRequest(pathname) {
  const lower = (pathname || '').toLowerCase();
  if (!lower || lower === '/static/sw.js' || lower === '/sw.js') return true;
  if (DYNAMIC_EXT_RE.test(lower)) return true;
  for (let i = 0; i < NEVER_CACHE_PREFIXES.length; i += 1) {
    if (lower.startsWith(NEVER_CACHE_PREFIXES[i])) return true;
  }
  return false;
}

function isHandbookRoute(pathname) {
  return pathname === '/so-tay' || pathname.startsWith('/so-tay/');
}

function isStaticCacheablePage(pathname) {
  if (STATIC_CACHEABLE_PAGES.has(pathname)) return true;
  for (let i = 0; i < STATIC_CACHEABLE_PAGE_PREFIXES.length; i += 1) {
    if (pathname.startsWith(STATIC_CACHEABLE_PAGE_PREFIXES[i])) return true;
  }
  return false;
}

function isResponseCacheable(response) {
  if (!response || !response.ok || response.type !== 'basic' || response.redirected) return false;
  // Strictly never cache any response with Set-Cookie or private/no-store
  if (response.headers && response.headers.has('set-cookie')) return false;
  const cc = (response.headers && response.headers.get('cache-control') || '').toLowerCase();
  if (cc.includes('no-store') || cc.includes('private')) return false;
  return true;
}

async function trimBoundedCache(cache, maxEntries, maxAgeMs) {
  const keys = await cache.keys();
  const now = Date.now();
  const kept = [];
  for (let i = 0; i < keys.length; i += 1) {
    const req = keys[i];
    const resp = await cache.match(req);
    const cachedAt = resp ? Number(resp.headers.get('x-dth-cached-at') || 0) : 0;
    if (maxAgeMs > 0 && cachedAt && now - cachedAt > maxAgeMs) {
      await cache.delete(req);
    } else {
      kept.push(req);
    }
  }
  if (kept.length > maxEntries) {
    const excess = kept.length - maxEntries;
    for (let j = 0; j < excess; j += 1) {
      await cache.delete(kept[j]);
    }
  }
}

async function handbookCacheFirst(request, pathname) {
  const cache = await caches.open(HANDBOOK_CACHE);
  const cached = (await cache.match(request)) || (await cache.match(pathname));
  try {
    const response = await fetch(request, {cache:'no-cache'});
    if (isResponseCacheable(response)) await cache.put(request, response.clone()).catch(() => {});
    return response;
  } catch {
    return cached || offlineFallbackResponse();
  }
}

async function boundedCacheFirst(request, cacheName, maxEntries, maxAgeMs) {
  const cache = await caches.open(cacheName);
  const cached =
    (await cache.match(request)) ||
    (await cache.match(request, { ignoreSearch: true })) ||
    (await caches.open(HANDBOOK_CACHE).then(async (hc) => (await hc.match(request)) || hc.match(request, { ignoreSearch: true })));
  if (cached) {
    const cachedAt = Number(cached.headers.get('x-dth-cached-at') || 0);
    if (!cachedAt || Date.now() - cachedAt <= maxAgeMs) {
      return cached;
    }
    await cache.delete(request);
  }
  const response = await fetch(request);
  if (isResponseCacheable(response)) {
    const headers = new Headers(response.headers);
    headers.set('x-dth-cached-at', String(Date.now()));
    const body = await response.clone().arrayBuffer();
    await cache.put(request, new Response(body, { status: response.status, statusText: response.statusText, headers })).catch(() => {});
    trimBoundedCache(cache, maxEntries, maxAgeMs).catch(() => {});
  }
  return response;
}

function imageCacheFirst(request) {
  return boundedCacheFirst(request, IMAGE_CACHE, IMAGE_MAX_ENTRIES, IMAGE_MAX_AGE_MS);
}

function fontCacheFirst(request) {
  return boundedCacheFirst(request, FONT_CACHE, FONT_MAX_ENTRIES, FONT_MAX_AGE_MS);
}

async function offlineFallbackResponse() {
  const cache = await caches.open(SHELL_CACHE);
  const offline = await cache.match('/offline');
  return offline || new Response('Bạn đang ngoại tuyến.', {
    status: 503,
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
}

async function fetchWithTimeout(request, timeoutMs) {
  if (!timeoutMs || timeoutMs <= 0 || typeof AbortController === 'undefined') {
    return fetch(request);
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(request, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function apiNetworkFirstWithTimeout(request) {
  const cache = await caches.open(API_CACHE);
  try {
    const response = await fetchWithTimeout(request, API_TIMEOUT_MS);
    if (isResponseCacheable(response)) {
      await cache.put(request, response.clone()).catch(() => {});
    }
    return response;
  } catch {
    const cached = await cache.match(request);
    if (cached) return cached;
    return new Response(JSON.stringify({ ok: false, error: 'Đang ngoại tuyến, không thể tải dữ liệu mới.' }), {
      status: 503,
      headers: { 'Content-Type': 'application/json; charset=utf-8' },
    });
  }
}

async function pageStaleWhileRevalidate(event, request) {
  const cache = await caches.open(PAGES_CACHE);
  const cached = await cache.match(request);
  // Network-first for HTML navigations:
  // - Only apply an 8s timeout when we ALREADY have a cached copy of the real page to fall back to.
  // - When cache is empty (first visit or post-cache-bump), NEVER abort a live Vercel cold-start request
  //   with an artificial short timeout, so an online user never sees a false /offline screen!
  try {
    const response = cached
      ? await fetchWithTimeout(request, 8000)
      : await fetch(request);
    if (isResponseCacheable(response)) {
      event.waitUntil(
        cache.put(request, response.clone())
          .then(() => trimBoundedCache(cache, PAGES_MAX_ENTRIES, 0))
          .catch(() => {})
      );
    }
    return response;
  } catch {
    if (cached) return cached;
    // Double-check with a direct fetch in case an intermediate controller aborted while user is online
    try {
      const retryResp = await fetch(request);
      if (isResponseCacheable(retryResp)) {
        event.waitUntil(cache.put(request, retryResp.clone()).catch(() => {}));
      }
      return retryResp;
    } catch {
      return offlineFallbackResponse();
    }
  }
}

async function shellStaleWhileRevalidate(event, request) {
  const cache = await caches.open(SHELL_CACHE);
  // Match ONLY the exact versioned URL (?v=...) first so new deploys never get stale CSS/JS
  const exactCached = await cache.match(request);
  const versioned = new URL(request.url).searchParams.has('v');
  const reqPathname = (() => {
    try {
      return new URL(request.url).pathname;
    } catch {
      return '';
    }
  })();

  const netPromise = fetch(request, versioned ? {} : {cache:"no-cache"}).then(async (response) => {
    if (isResponseCacheable(response)) {
      try {
        if (reqPathname) {
          const keys = await cache.keys();
          await Promise.all(
            keys
              .filter((k) => {
                try {
                  return k.url !== request.url && new URL(k.url).pathname === reqPathname;
                } catch {
                  return false;
                }
              })
              .map((k) => cache.delete(k))
          );
        }
        await cache.put(request, response.clone());
      } catch {}
    }
    return response;
  });

  if (versioned && exactCached) {
    event.waitUntil(netPromise.catch(() => {}));
    return exactCached;
  }

  try {
    return await netPromise;
  } catch {
    const fallback = exactCached || await caches.open(HANDBOOK_CACHE).then(hc => hc.match(request));
    // A different version is never a valid stylesheet/script fallback.
    if (fallback) return fallback;
    throw new Error('Network and cache miss for static asset');
  }
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (!req || req.method !== 'GET') return;
  if (req.headers && req.headers.get('range')) return;

  let url;
  try {
    url = new URL(req.url);
  } catch {
    return;
  }
  if (url.origin !== self.location.origin) return;

  const pathname = url.pathname || '';

  // Dedicated /offline route -> always resolvable from precache even when offline
  if (pathname === '/offline') {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        const cached = await cache.match('/offline');
        if (cached) {
          event.waitUntil(
            fetch(req)
              .then((resp) => (isResponseCacheable(resp) ? cache.put('/offline', resp.clone()) : undefined))
              .catch(() => {})
          );
          return cached;
        }
        return fetch(req).catch(() => offlineFallbackResponse());
      })
    );
    return;
  }

  // Network-first Customer Handbook (/so-tay & /so-tay/*) with offline fallback (revisioned by HANDBOOK_BUILD_REV)
  if (!hasBypassQuery(url) && isHandbookRoute(pathname)) {
    event.respondWith(handbookCacheFirst(req, pathname));
    return;
  }

  // Allowlisted read-only public APIs -> Network-First (3s timeout, enforces Set-Cookie / private guard)
  if (!hasBypassQuery(url) && PUBLIC_CACHEABLE_APIS.some((p) => pathname === p || pathname.startsWith(p + '/'))) {
    event.respondWith(apiNetworkFirstWithTimeout(req));
    return;
  }

  if (shouldBypassRequest(pathname)) return;

  // Navigation requests -> Stale-While-Revalidate for static/public pages, Network-First + /offline fallback otherwise
  if (req.mode === 'navigate') {
    if (!hasBypassQuery(url) && isStaticCacheablePage(pathname)) {
      event.respondWith(pageStaleWhileRevalidate(event, req));
    } else {
      event.respondWith(fetch(req).catch(() => offlineFallbackResponse()));
    }
    return;
  }

  // Fonts -> Cache-First (maxEntries=30, maxAge=30d)
  if (pathname.startsWith('/static/') && FONT_EXT_RE.test(pathname)) {
    event.respondWith(fontCacheFirst(req));
    return;
  }

  // Images -> Cache-First (maxEntries=60, maxAge=7d)
  if (pathname.startsWith('/static/') && IMAGE_EXT_RE.test(pathname)) {
    event.respondWith(imageCacheFirst(req));
    return;
  }

  // Static CSS / JS -> Stale-While-Revalidate
  if (pathname.startsWith('/static/') && STATIC_ASSET_RE.test(pathname)) {
    event.respondWith(shellStaleWhileRevalidate(event, req));
  }
});

// Web Push display & click handler
self.addEventListener('push', (event) => {
  let payload = {
    title: 'Thông báo từ DTHub',
    body: 'Bạn có cập nhật mới.',
    icon: '/static/icons/icon-192.png',
    badge: '/static/icons/icon-192.png',
    url: '/',
  };
  try {
    if (event.data) {
      const parsed = event.data.json();
      if (parsed && typeof parsed === 'object') {
        payload = Object.assign(payload, parsed);
      }
    }
  } catch {
    if (event.data) {
      payload.body = event.data.text();
    }
  }
  const targetUrl = (payload.data && payload.data.url) || payload.url || '/';
  const options = {
    body: payload.body || '',
    icon: payload.icon || '/static/icons/icon-192.png',
    badge: payload.badge || '/static/icons/icon-192.png',
    data: {
      url: targetUrl,
      order_id: (payload.data && payload.data.order_id) || payload.order_id || '',
    },
  };
  if (payload.tag) {
    options.tag = String(payload.tag);
    options.renotify = true;
  }
  event.waitUntil(
    self.registration.showNotification(payload.title || 'Thông báo từ DTHub', options)
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const rawTarget = (event.notification && event.notification.data && event.notification.data.url) || '/';
  let resolvedUrl = rawTarget;
  let targetPath = rawTarget;
  try {
    const parsedTarget = new URL(rawTarget, self.location.origin);
    if (parsedTarget.origin === self.location.origin) {
      resolvedUrl = parsedTarget.href;
      targetPath = parsedTarget.pathname + parsedTarget.search;
    } else {
      resolvedUrl = self.location.origin + '/';
      targetPath = '/';
    }
  } catch {
    resolvedUrl = self.location.origin + '/';
    targetPath = '/';
  }
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientsArr) => {
      for (let i = 0; i < clientsArr.length; i += 1) {
        const c = clientsArr[i];
        try {
          const cUrl = new URL(c.url);
          if (cUrl.origin === self.location.origin && (cUrl.pathname + cUrl.search) === targetPath && 'focus' in c) {
            return c.focus();
          }
        } catch {}
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(resolvedUrl);
      }
      return undefined;
    })
  );
});
