"""HTTP layer: routing, security headers, static assets from web/ only, JSON API."""
import json
import mimetypes
import re
import sys
import time
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import accounts
from . import ai, chat, config, db, payments, service
from .util import ApiError, LIMITER

STATIC_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2", ".mp4": "video/mp4", ".jpg": "image/jpeg", ".webp": "image/webp"}
_CSP_BASE = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'{extra}; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def csp() -> str:
    # Mainnet reads are relayed by the server, so the page may talk to its own origin only. Devnet keeps its public endpoint.
    return _CSP_BASE.format(extra="" if config.MAINNET else " https://api.devnet.solana.com")
def client_ip(headers, peer: str) -> str:
    """The address used for rate limits. Only a trusted proxy's X-Real-IP is believed, and only when the deployment says so."""
    if config.TRUST_PROXY:
        real = (headers.get("X-Real-IP") or "").strip()
        if re.fullmatch(r"[0-9a-fA-F:.]{3,45}", real):
            return real
    return peer


def request_host(headers) -> str:
    if config.TRUST_PROXY:
        fwd = (headers.get("X-Forwarded-Host") or "").strip().lower()
        if fwd and "," not in fwd:
            return fwd
    return headers.get("Host")


ALIASES = {"/devnet.js": "js/devnet.js", "/favicon.ico": "assets/favicon.svg"}
ROUTES = []


def route(method, pattern, auth=True, limit=None):
    def wrap(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn, auth, limit))
        return fn
    return wrap


def _program_info():
    return dict(program=config.program(), live=ai.available(), network=config.NETWORK, real_funds=config.MAINNET, funding_paused=config.funding_paused(), price_lamports=config.PRICE_LAMPORTS,
                refund_slots=config.REFUND_SLOTS)


# ------------------------------------------------------------------ public routes

@route("GET", "/api/config", auth=False)
def r_config(h, w, q, p, m):
    return _program_info() | dict(wallet=w)


@route("GET", "/api/stats", auth=False)
def r_stats(h, w, q, p, m):
    with db.read() as c:
        return service.site_stats(c)


@route("GET", "/api/catalog", auth=False)
def r_catalog(h, w, q, p, m):
    with db.read() as c:
        return dict(agents=service.list_catalog(c), categories=service.CATEGORIES)


@route("GET", r"/api/catalog/([\w-]+)", auth=False)
def r_agent(h, w, q, p, m):
    with db.read() as c:
        return service.agent_detail(c, m[0])


@route("GET", "/api/open-tasks", auth=False)
def r_open(h, w, q, p, m):
    with db.read() as c:
        return dict(tasks=service.open_list(c))


@route("GET", r"/api/publishers/([1-9A-HJ-NP-Za-km-z]{32,44})", auth=False)
def r_publisher(h, w, q, p, m):
    with db.read() as c:
        return service.publisher_profile(c, m[0])


RPC_READS = {"getAccountInfo", "getMinimumBalanceForRentExemption", "getLatestBlockhash"}


@route("POST", "/api/rpc", auth=False, limit=(60, 60))
def r_rpc(h, w, q, p, m):
    """Read-only relay for the browser: mainnet reads go through the server's own (authenticated) RPC, so the endpoint key never
    reaches the browser and the page needs no third-party connection. Three read methods only; nothing can be sent or signed here."""
    method, params = p.get("method"), p.get("params")
    if method not in RPC_READS or not isinstance(params, list) or len(params) > 2:
        raise ApiError(400, "This RPC method is not available.")
    if method == "getAccountInfo" and not (isinstance(params[0], str) and re.fullmatch(config.BASE58, params[0])):
        raise ApiError(400, "Invalid address.")
    try:
        result = payments.transport(method, params)
    except payments.RpcError as e:
        raise ApiError(502, str(e))
    if len(json.dumps(result)) > 4096:
        raise ApiError(400, "Response too large for this relay.")
    return dict(result=result)


@route("GET", "/api/escrow/quote", auth=False, limit=(20, 60))
def r_quote(h, w, q, p, m):
    return payments.quote()


# ------------------------------------------------------------------ auth

@route("POST", "/api/challenge", auth=False, limit=(20, 60))
def r_challenge(h, w, q, p, m):
    with db.tx() as c:
        return dict(message=accounts.challenge(c, p, config.origin()))


@route("POST", "/api/login", auth=False, limit=(20, 60))
def r_login(h, w, q, p, m):
    try:
        with db.tx() as c:
            token = accounts.login(c, p)
    except KeyError:
        raise ApiError(400, "Wallet signature could not be verified.")
    h.session_cookie = f"session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={accounts.SESSION_SECONDS}" + ("; Secure" if config.origin().startswith("https:") else "")
    return dict(ok=True)


@route("POST", "/api/logout")
def r_logout(h, w, q, p, m):
    token = accounts.session_token(h.headers)
    with db.tx() as c:
        c.execute("delete from sessions where token=?", (accounts.digest(token),))
    h.session_cookie = "session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
    return dict(ok=True)


# ------------------------------------------------------------------ workspace

@route("GET", "/api/me/workspace")
def r_workspace(h, w, q, p, m):
    with db.read() as c:
        return service.workspace(c, w)


@route("POST", "/api/me/views")
def r_view_save(h, w, q, p, m):
    with db.tx() as c:
        return dict(id=service.save_view(c, w, p))


@route("DELETE", r"/api/me/views/([\w-]+)")
def r_view_delete(h, w, q, p, m):
    with db.tx() as c:
        service.delete_view(c, w, m[0])
    return dict(ok=True)


# ------------------------------------------------------------------ studio

@route("GET", "/api/studio/agents")
def r_studio_list(h, w, q, p, m):
    with db.read() as c:
        return dict(agents=service.studio_list(c, w), categories=service.CATEGORIES)


@route("POST", "/api/studio/agents", limit=(30, 3600))
def r_studio_create(h, w, q, p, m):
    with db.tx() as c:
        return dict(id=service.studio_save(c, w, None, p, draft=bool(p.get("draft"))))


@route("PUT", r"/api/studio/agents/([\w-]+)")
def r_studio_update(h, w, q, p, m):
    with db.tx() as c:
        return dict(id=service.studio_save(c, w, m[0], p, draft=bool(p.get("draft"))))


@route("POST", r"/api/studio/agents/([\w-]+)/publish")
def r_studio_publish(h, w, q, p, m):
    with db.tx() as c:
        service.studio_publish(c, w, m[0], p)
    return dict(ok=True)


@route("POST", r"/api/studio/agents/([\w-]+)/unpublish")
def r_studio_unpublish(h, w, q, p, m):
    with db.tx() as c:
        service.studio_unpublish(c, w, m[0])
    return dict(ok=True)


@route("DELETE", r"/api/studio/agents/([\w-]+)")
def r_studio_delete(h, w, q, p, m):
    with db.tx() as c:
        service.studio_delete(c, w, m[0])
    return dict(ok=True)


# ------------------------------------------------------------------ tasks

@route("POST", "/api/tasks", limit=(30, 3600))
def r_task_create(h, w, q, p, m):
    with db.tx() as c:
        return dict(id=service.create_task(c, w, p))


@route("GET", r"/api/tasks/(AXQ-[0-9A-Z]{8}|[0-9a-f]{32})", auth=False)
def r_task_get(h, w, q, p, m):
    with db.read() as c:
        return service.public_task(c, m[0], w)


def _task_post(name):
    def decorate(fn):
        return route("POST", r"/api/tasks/(AXQ-[0-9A-Z]{8}|[0-9a-f]{32})/" + name)(fn)
    return decorate


@_task_post("publish")
def r_task_publish(h, w, q, p, m):
    with db.tx() as c:
        service.publish_task(c, w, m[0], p)
    return dict(ok=True)


@_task_post("cancel")
def r_task_cancel(h, w, q, p, m):
    with db.tx() as c:
        service.cancel_task(c, w, m[0])
    return dict(ok=True)


@_task_post("offers")
def r_task_offer(h, w, q, p, m):
    with db.tx() as c:
        service.make_offer(c, w, m[0], p)
    return dict(ok=True)


@route("POST", r"/api/tasks/(AXQ-[0-9A-Z]{8}|[0-9a-f]{32})/offers/(\d+)/accept")
def r_offer_accept(h, w, q, p, m):
    with db.tx() as c:
        service.accept_offer(c, w, m[0], int(m[1]))
    return dict(ok=True)


@_task_post("run")
def r_task_run(h, w, q, p, m):
    if not LIMITER.allow(("run", w), 10, 60):
        raise ApiError(429, "Too many runs. Wait a minute and try again.")
    service.run_task(w, m[0])
    return dict(ok=True)


@_task_post("deliver")
def r_task_deliver(h, w, q, p, m):
    with db.tx() as c:
        service.deliver(c, w, m[0], p)
    return dict(ok=True)


@_task_post("review")
def r_task_review(h, w, q, p, m):
    with db.tx() as c:
        service.review(c, w, m[0], p)
    return dict(ok=True)


@_task_post("rating")
def r_task_rating(h, w, q, p, m):
    with db.tx() as c:
        service.rate(c, w, m[0], p)
    return dict(ok=True)


@_task_post("payments")
def r_task_payment(h, w, q, p, m):
    pid = payments.submit(w, m[0], p.get("kind"), p.get("signature"))
    payments.sync(pid)
    return dict(ok=True)


@_task_post("payments/refresh")
def r_task_payment_refresh(h, w, q, p, m):
    with db.read() as c:
        service._own(c, w, m[0])
    if not LIMITER.allow(("refresh", w), 30, 60):
        raise ApiError(429, "Too many status checks. Wait a moment.")
    payments.refresh_task(m[0])
    return dict(ok=True)


# ------------------------------------------------------------------ persona chat (always signed in, always owner-scoped)

CONVERSATION = r"/api/chat/conversations/(c-[0-9a-z]{20})"
MEMORY = r"/api/chat/memory/([a-z]+)"


@route("GET", "/api/chat")
def r_chat(h, w, q, p, m):
    with db.read() as c:
        return chat.overview(c, w)


@route("POST", "/api/chat/conversations")
def r_chat_create(h, w, q, p, m):
    with db.tx() as c:
        return dict(id=chat.create(c, w, p))


@route("GET", CONVERSATION)
def r_chat_view(h, w, q, p, m):
    with db.read() as c:
        return chat.view(c, w, m[0])


@route("DELETE", CONVERSATION)
def r_chat_delete(h, w, q, p, m):
    with db.tx() as c:
        chat.delete(c, w, m[0])
    return dict(ok=True)


@route("POST", CONVERSATION + "/messages")
def r_chat_send(h, w, q, p, m):
    return chat.send(w, m[0], p)


@route("POST", CONVERSATION + "/retry")
def r_chat_retry(h, w, q, p, m):
    return chat.retry(w, m[0])


@route("POST", CONVERSATION + "/cancel")
def r_chat_cancel(h, w, q, p, m):
    with db.tx() as c:
        return chat.cancel(c, w, m[0], p)


@route("GET", MEMORY)
def r_memory(h, w, q, p, m):
    with db.read() as c:
        return chat.memory(c, w, m[0])


@route("PUT", MEMORY)
def r_memory_set(h, w, q, p, m):
    with db.tx() as c:
        return chat.set_memory(c, w, m[0], p)


@route("POST", MEMORY + "/notes")
def r_note_add(h, w, q, p, m):
    with db.tx() as c:
        return chat.save_note(c, w, m[0], p)


@route("PUT", MEMORY + r"/notes/(\d{1,15})")
def r_note_edit(h, w, q, p, m):
    with db.tx() as c:
        return chat.save_note(c, w, m[0], p, int(m[1]))


@route("DELETE", MEMORY + r"/notes/(\d{1,15})")
def r_note_delete(h, w, q, p, m):
    with db.tx() as c:
        return chat.delete_note(c, w, m[0], int(m[1]))


# ------------------------------------------------------------------ handler

class Handler(BaseHTTPRequestHandler):
    server_version = "AXENQO"
    sys_version = ""

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.command, urlparse(self.path).path))

    def _headers(self, mime, length, cache="no-store"):
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp())
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if getattr(self, "session_cookie", None):
            self.send_header("Set-Cookie", self.session_cookie)
        self.end_headers()

    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self._headers("application/json", len(body))
        self.wfile.write(body)

    def send_file(self, path):
        try:
            body = path.read_bytes()
        except OSError:
            return self.send_json(404, {"error": "Not found."})
        if path.suffix == ".mp4":
            size = len(body)
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if match and (match[1] or match[2]):
                if match[1]:
                    start = int(match[1])
                    end = min(int(match[2]), size - 1) if match[2] else size - 1
                else:
                    start, end = max(size - int(match[2]), 0), size - 1
                if start >= size or end < start:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self._headers("video/mp4", 0)
                    return
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Accept-Ranges", "bytes")
                body = body[start:end+1]
            else:
                self.send_response(200)
                self.send_header("Accept-Ranges", "bytes")
        else:
            self.send_response(200)
        self._headers(STATIC_TYPES[path.suffix], len(body), cache="no-cache")
        self.wfile.write(body)

    def static(self, url_path):
        rel = ALIASES.get(url_path) or url_path.lstrip("/")
        if not rel or rel.endswith("/"):
            rel += "index.html"
        try:
            target = (config.WEB / rel).resolve()
            target.relative_to(config.WEB.resolve())
        except (ValueError, OSError):
            return self.send_json(404, {"error": "Not found."})
        if not target.is_file() or target.suffix not in STATIC_TYPES:
            return self.send_json(404, {"error": "Not found."})
        self.send_file(target)

    def dispatch(self, method):
        url = urlparse(self.path)
        path = url.path
        if method == "GET" and path == "/health":
            return self.send_json(200, {"ok": True})   # liveness probe for the host; touches nothing
        # www is not an allowed origin (wallet sign-in and every write would be refused), so send readers to the real one.
        origin = config.origin()
        if method == "GET" and self.path.startswith("/") and (request_host(self.headers) or "").lower() == "www." + urlparse(origin).netloc:
            self.send_response(301)
            self.send_header("Location", origin + self.path)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        ip = client_ip(self.headers, self.client_address[0])
        if method == "GET" and not path.startswith("/api/"):
            return self.static(path)
        if not path.startswith("/api/"):
            return self.send_json(404, {"error": "Not found."})
        if method != "GET":
            if self.headers.get("Origin") != config.origin() or request_host(self.headers) != urlparse(config.origin()).netloc:
                return self.send_json(403, {"error": "This request was blocked because it did not come from AXENQO."})
        if not LIMITER.allow(("ip", ip, method == "GET"), 600 if method == "GET" else 180, 60):
            return self.send_json(429, {"error": "Too many requests. Wait a minute and try again."})
        matched = None
        for rm, pattern, fn, auth, limit in ROUTES:
            mt = pattern.match(path)
            if mt and rm == method:
                matched = (fn, auth, limit, mt.groups())
                break
        if not matched:
            return self.send_json(404, {"error": "Not found."})
        fn, auth, limit, groups = matched
        try:
            payload = {}
            if method in ("POST", "PUT"):
                n = int(self.headers.get("Content-Length", "0") or 0)
                if n > 100_000:
                    raise ApiError(413, "Request too large.")
                raw = self.rfile.read(n) if n else b"{}"
                try:
                    payload = json.loads(raw or b"{}")
                except ValueError:
                    raise ApiError(400, "Request body must be JSON.")
                if not isinstance(payload, dict):
                    raise ApiError(400, "Request body must be a JSON object.")
            with db.read() as c:
                wallet = accounts.identity(c, self.headers)
            if auth and not wallet:
                raise ApiError(401, "Connect your wallet to continue.", "auth")
            if limit and not LIMITER.allow((path.split("/")[2], ip), limit[0], limit[1]):
                raise ApiError(429, "Too many requests. Wait a moment and try again.")
            result = fn(self, wallet, parse_qs(url.query), payload, groups)
            self.send_json(200, result)
        except ApiError as e:
            self.send_json(e.status, {"error": e.message, "code": e.code, **({"field": e.field} if e.field else {})})
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            # Validation failures from helpers; keep the message when it is ours, never a stack trace.
            self.send_json(400, {"error": str(e) if isinstance(e, ValueError) else "Check the request fields.", "code": "invalid"})
        except Exception:
            traceback.print_exc(file=sys.stderr)
            self.send_json(500, {"error": "Something went wrong on our side. Try again in a moment."})

    def do_GET(self): self.dispatch("GET")
    def do_POST(self): self.dispatch("POST")
    def do_PUT(self): self.dispatch("PUT")
    def do_DELETE(self): self.dispatch("DELETE")
