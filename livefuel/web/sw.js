'use strict';
// Bump this name with every change to the offline page, its assets or the public route.
const CACHE = 'livefuel-route-v4';
const PUBLIC_FILES = ['/', '/ru.json', '/web/directory.mjs', '/stops.json', '/route.gpx', '/web/style.css', '/web/stations.js', '/web/route.mjs',
                      '/web/app.webmanifest', '/web/icon-180.png', '/web/icon-192.png', '/web/icon-512.png'];
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(PUBLIC_FILES.map(path => new Request(path, {cache: 'reload'})));
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k.startsWith('livefuel-route-') && k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  // No report reads, writes, other origins or query strings go into the offline cache.
  if (request.method !== 'GET' || url.origin !== self.location.origin ||
      url.search || !PUBLIC_FILES.includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    return (await cache.match(request)) || fetch(request);
  })());
});
