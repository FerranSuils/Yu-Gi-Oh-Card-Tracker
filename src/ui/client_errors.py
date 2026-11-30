"""Browser errors and lost connections are reported to the server, which writes frontend.log."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Request
from fastapi.responses import Response

from src.core import logging_setup

PATH = '/client-log'
MAX_BODY_BYTES = 8192
REPORTS_PER_MINUTE = 30

HEAD_HTML = '''<script>
(function () {
  var left = 25;  // per page load: a broken page must not flood the server
  function send(kind, message, source) {
    if (left-- <= 0) return;
    try {
      fetch("%s", {method: "POST", keepalive: true, headers: {"Content-Type": "application/json"},
        body: JSON.stringify({kind: kind, message: String(message).slice(0, 2000),
                              source: source || "", page: location.pathname + location.search})});
    } catch (e) {}
  }
  window.addEventListener("error", function (e) {
    if (e.target && e.target !== window && (e.target.src || e.target.href)) {
      send("resource", "No se pudo cargar " + (e.target.src || e.target.href));
    } else {
      send("error", e.message + (e.error && e.error.stack ? " " + e.error.stack : ""),
           (e.filename || "") + ":" + (e.lineno || 0) + ":" + (e.colno || 0));
    }
  }, true);
  window.addEventListener("unhandledrejection", function (e) {
    var r = e.reason;
    send("promise", r && r.stack ? r.stack : r);
  });
  var lostAt = 0;
  var wait = setInterval(function () {
    if (!window.socket) return;
    clearInterval(wait);
    window.socket.on("disconnect", function (reason) { lostAt = Date.now(); send("disconnect", reason); });
    window.socket.on("connect_error", function (err) { send("connect_error", err && err.message); });
    window.socket.on("connect", function () {
      if (lostAt) { send("reconnect", "tras " + Math.round((Date.now() - lostAt) / 1000) + " s"); lostAt = 0; }
    });
  }, 500);
})();
</script>''' % PATH


class RateLimiter:
    def __init__(self, per_minute: int = REPORTS_PER_MINUTE, clock=time.monotonic):
        self._per_minute = per_minute
        self._clock = clock
        self._seen: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = self._clock()
        seen = self._seen[key]
        while seen and now - seen[0] > 60:
            seen.popleft()
        if len(seen) >= self._per_minute:
            return False
        seen.append(now)
        if len(self._seen) > 5000:  # forget idle addresses
            for other in [k for k, v in self._seen.items() if not v or now - v[-1] > 60]:
                del self._seen[other]
        return True


def build_router(limiter: RateLimiter | None = None) -> APIRouter:
    router = APIRouter()
    limiter = limiter or RateLimiter()

    @router.post(PATH)
    async def client_log(request: Request):
        address = request.headers.get('x-forwarded-for', '').split(',')[0].strip() or \
            (request.client.host if request.client else '-')
        if not limiter.allow(address):
            return Response(status_code=429)
        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return Response(status_code=413)
        try:
            report = json.loads(body)
        except ValueError:
            return Response(status_code=400)
        if not isinstance(report, dict):
            return Response(status_code=400)
        user = request.session.get('oy_user') if 'session' in request.scope else None
        logging_setup.record_client_error(report, user=user, agent=request.headers.get('user-agent'))
        return Response(status_code=204)

    return router
