const CACHE_NAME = "fitmitra-static-v4";

const STATIC_ASSETS = [
    "/static/css/style.css",
    "/static/css/theme-toggle.css",
    "/static/css/premium-ui.css",
    "/static/js/main.js",
    "/static/js/theme-toggle.js",
    "/static/manifest.webmanifest"
];

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) =>
            cache.addAll(STATIC_ASSETS)
        )
    );

    self.skipWaiting();
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(
                keys
                    .filter((key) => (key.startsWith("postureai-") || key.startsWith("kinora-")) && key !== CACHE_NAME)
                    .map((key) => caches.delete(key))
            )
        )
    );

    self.clients.claim();
});

self.addEventListener("fetch", (event) => {
    const request = event.request;
    const url = new URL(request.url);

    if (
        request.method !== "GET" ||
        url.origin !== self.location.origin ||
        !url.pathname.startsWith("/static/")
    ) {
        return;
    }

    event.respondWith(
        caches.match(request).then((cachedResponse) => {
            const networkRequest = fetch(request).then((response) => {
                if (response && response.ok) {
                    const copy = response.clone();
                    caches.open(CACHE_NAME).then((cache) =>
                        cache.put(request, copy)
                    );
                }
                return response;
            });

            return cachedResponse || networkRequest;
        })
    );
});