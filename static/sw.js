/* DTHub Lightweight Service Worker — Static Asset Cache Only */
const STATIC_CACHE = 'dthub-static-v1';
const CACHE_PREFIX = 'dthub-static-';

const BYPASS_PREFIXES = [
  '/admin',
  '/api',
  '/pay',
  '/gift',
  '/gop-quy',
  '/modules/',
  '/download',
  '/static/videos/',
  '/static/modules/',
];

const DYNAMIC_EXT_RE = /\.(?:mobileconfig|sgmodule)$/i;
const CACHEABLE_STATIC_EXT_RE = /\.(?:css|js|svg|png|ico|webp|jpg|jpeg|gif|avif|woff2?|ttf|otf|eot)$/i;
const IMMUTABLE_EXT_RE = /\.(?:svg|png|ico|webp|jpg|jpeg|gif|avif|woff2?|ttf|otf|eot)$/i;

self.addEventListener('install', (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys
          .filter((key) => key !== STATIC_CACHE && (key.startsWith(CACHE_PREFIX) || key.startsWith('dth')))
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event && event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function shouldBypassRequest(request, url) {
  if (!request || request.method !== 'GET') return true;
  if (request.cache === 'only-if-cached' && request.mode !== 'same-origin') return true;
  if (request.headers && request.headers.get('range')) return true;
  if (!url || url.origin !== self.location.origin) return true;

  const lowerPath = (url.pathname || '').toLowerCase();
  if (!lowerPath || lowerPath === '/static/sw.js' || lowerPath === '/sw.js') return true;

  for (let i = 0; i < BYPASS_PREFIXES.length; i += 1) {
    if (lowerPath.startsWith(BYPASS_PREFIXES[i])) return true;
  }

  if (DYNAMIC_EXT_RE.test(lowerPath)) return true;

  // Only cache static files strictly under /static/*
  if (!lowerPath.startsWith('/static/')) return true;

  return !CACHEABLE_STATIC_EXT_RE.test(lowerPath);
}

async function cacheFirst(request) {
  const cache = await caches.open(STATIC_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;

  const response = await fetch(request);
  if (response && response.ok && response.type === 'basic' && !response.redirected) {
    await cache.put(request, response.clone()).catch(() => {});
  }
  return response;
}

function staleWhileRevalidate(event, request) {
  return caches.open(STATIC_CACHE).then(async (cache) => {
    const cached = await cache.match(request);
    const networkPromise = fetch(request).then((response) => {
      if (response && response.ok && response.type === 'basic' && !response.redirected) {
        return cache.put(request, response.clone()).then(() => response).catch(() => response);
      }
      return response;
    });

    if (cached) {
      event.waitUntil(networkPromise.catch(() => {}));
      return cached;
    }

    return networkPromise;
  });
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  let url;
  try {
    url = new URL(req.url);
  } catch {
    return;
  }

  if (shouldBypassRequest(req, url)) {
    return;
  }

  const lowerPath = (url.pathname || '').toLowerCase();
  const isImmutableAsset = IMMUTABLE_EXT_RE.test(lowerPath) || url.searchParams.has('v');

  event.respondWith(
    isImmutableAsset
      ? cacheFirst(req)
      : staleWhileRevalidate(event, req)
  );
});
