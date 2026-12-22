/* DTHub PWA Service Worker (Item G2, G3, G5)
 * - Precaches app shell + /offline fallback
 * - Bounded cache-first for images (maxEntries=60, maxAgeSeconds=7d)
 * - Network-first with 3s timeout for public read-only APIs
 * - Strictly NEVER caches /admin, /api/auth/*, /dang-nhap, /tai-khoan, /tra-cuu,
 *   or ANY response containing Set-Cookie / Cache-Control: no-store|private
 * - Handles Web Push notifications & click routing
 */

const SHELL_CACHE = 'dthub-shell-v2';
const IMAGE_CACHE = 'dthub-img-v2';
const API_CACHE = 'dthub-api-v2';
const VALID_CACHES = new Set([SHELL_CACHE, IMAGE_CACHE, API_CACHE]);

const IMAGE_MAX_ENTRIES = 60;
const IMAGE_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
const API_TIMEOUT_MS = 3000;

const PRECACHE_URLS = [
  '/offline',
  '/static/css/tokens.css',
  '/static/css/ux_upgrade.css',
  '/static/js/theme.js',
  '/static/js/ux_upgrade.js',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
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
  '/dang-nhap',
  '/tai-khoan',
  '/tra-cuu',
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
  '/api/reviews/v2',
];

const DYNAMIC_EXT_RE = /\.(?:mobileconfig|sgmodule)$/i;
const IMAGE_EXT_RE = /\.(?:png|jpg|jpeg|webp|avif|gif|svg|ico)$/i;
const STATIC_ASSET_RE = /\.(?:css|js|woff2?|ttf|otf)$/i;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => Promise.allSettled(PRECACHE_URLS.map((u) => cache.add(u))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !VALID_CACHES.has(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event && event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function shouldBypassRequest(pathname) {
  const lower = (pathname || '').toLowerCase();
  if (!lower || lower === '/static/sw.js' || lower === '/sw.js') return true;
  if (DYNAMIC_EXT_RE.test(lower)) return true;
  for (let i = 0; i < NEVER_CACHE_PREFIXES.length; i += 1) {
    if (lower.startsWith(NEVER_CACHE_PREFIXES[i])) return true;
  }
  return false;
}

function isResponseCacheable(response) {
  if (!response || !response.ok || response.type !== 'basic' || response.redirected) return false;
  // G3: Strictly never cache any response with Set-Cookie or private/no-store
  if (response.headers && response.headers.has('set-cookie')) return false;
  const cc = (response.headers && response.headers.get('cache-control') || '').toLowerCase();
  if (cc.includes('no-store') || cc.includes('private')) return false;
  return true;
}

async function trimImageCache(cache) {
  const keys = await cache.keys();
  const now = Date.now();
  const kept = [];
  for (let i = 0; i < keys.length; i += 1) {
    const req = keys[i];
    const resp = await cache.match(req);
    const cachedAt = resp ? Number(resp.headers.get('x-dth-cached-at') || 0) : 0;
    if (cachedAt && now - cachedAt > IMAGE_MAX_AGE_MS) {
      await cache.delete(req);
    } else {
      kept.push(req);
    }
  }
  if (kept.length > IMAGE_MAX_ENTRIES) {
    const excess = kept.length - IMAGE_MAX_ENTRIES;
    for (let j = 0; j < excess; j += 1) {
      await cache.delete(kept[j]);
    }
  }
}

async function imageCacheFirst(request) {
  const cache = await caches.open(IMAGE_CACHE);
  const cached = await cache.match(request);
  if (cached) {
    const cachedAt = Number(cached.headers.get('x-dth-cached-at') || 0);
    if (!cachedAt || Date.now() - cachedAt <= IMAGE_MAX_AGE_MS) {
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
    trimImageCache(cache).catch(() => {});
  }
  return response;
}

async function apiNetworkFirstWithTimeout(request) {
  const cache = await caches.open(API_CACHE);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), API_TIMEOUT_MS);
  try {
    const response = await fetch(request, { signal: controller.signal });
    clearTimeout(timer);
    if (isResponseCacheable(response)) {
      await cache.put(request, response.clone()).catch(() => {});
    }
    return response;
  } catch {
    clearTimeout(timer);
    const cached = await cache.match(request);
    if (cached) return cached;
    return new Response(JSON.stringify({ ok: false, error: 'Đang ngoại tuyến, không thể tải dữ liệu mới.' }), {
      status: 503,
      headers: { 'Content-Type': 'application/json; charset=utf-8' },
    });
  }
}

async function shellStaleWhileRevalidate(event, request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request);
  const netPromise = fetch(request).then((response) => {
    if (isResponseCacheable(response)) {
      return cache.put(request, response.clone()).then(() => response).catch(() => response);
    }
    return response;
  });
  if (cached) {
    event.waitUntil(netPromise.catch(() => {}));
    return cached;
  }
  return netPromise;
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

  // Explicitly allowlisted read-only public APIs -> network-first 3s timeout (still enforces Set-Cookie / private guard)
  if (PUBLIC_CACHEABLE_APIS.some((p) => pathname === p || pathname.startsWith(p + '/'))) {
    event.respondWith(apiNetworkFirstWithTimeout(req));
    return;
  }

  if (shouldBypassRequest(pathname)) return;

  // Navigation requests -> network-first with /offline fallback
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(async () => {
        const cache = await caches.open(SHELL_CACHE);
        const offline = await cache.match('/offline');
        return offline || new Response('Bạn đang ngoại tuyến.', { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
      })
    );
    return;
  }

  // Images -> bounded cache-first (maxEntries=60, maxAgeSeconds=7d)
  if (pathname.startsWith('/static/') && IMAGE_EXT_RE.test(pathname)) {
    event.respondWith(imageCacheFirst(req));
    return;
  }

  // Static CSS / JS / fonts -> stale-while-revalidate
  if (pathname.startsWith('/static/') && STATIC_ASSET_RE.test(pathname)) {
    event.respondWith(shellStaleWhileRevalidate(event, req));
  }
});

// G5 + G6: Web Push display & click handler
self.addEventListener('push', (event) => {
  let payload = { title: 'Thông báo từ DTHub', body: 'Bạn có cập nhật mới.', url: '/' };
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
  event.waitUntil(
    self.registration.showNotification(payload.title || 'Thông báo từ DTHub', {
      body: payload.body || '',
      icon: '/static/icons/icon-192.png',
      badge: '/static/icons/icon-192.png',
      data: { url: payload.url || '/' },
    })
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const targetUrl = (event.notification && event.notification.data && event.notification.data.url) || '/';
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientsArr) => {
      for (let i = 0; i < clientsArr.length; i += 1) {
        const c = clientsArr[i];
        if (c.url && c.url.includes(targetUrl) && 'focus' in c) {
          return c.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
      return undefined;
    })
  );
});
