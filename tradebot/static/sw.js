// TradeBot phone app: always live data (no caching). If the PC / Tailscale is not reachable, show a clear message.
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<body style="margin:0;background:#131722;color:#fff;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center">' +
    '<div style="padding:24px"><div style="font-size:48px">📡</div><h2>369Krishna not reachable</h2>' +
    '<p style="color:#c7cbd6;line-height:1.5">Check: 1) Tailscale is ON on this phone, 2) the PC is on and the bot is running.</p>' +
    '<button onclick="location.reload()" style="border:0;border-radius:12px;padding:12px 22px;font-size:16px;background:#2962ff;color:#fff">Try again</button></div>',
    {headers: {'Content-Type': 'text/html; charset=utf-8'}})));
});
