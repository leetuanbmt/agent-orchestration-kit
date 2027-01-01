"""Authenticated local dashboard and explicitly paired read-only HTTPS view."""

import errno
import hmac
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import ssl
from dataclasses import dataclass
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

from . import platforms, progress, webactions

STATIC = Path(__file__).parent / "static"
MAX_BODY = 16384
SESSION_IDLE = 43200
COMPANION_SESSION = 3600
COMPANION_PAIR_ATTEMPTS = 8


@dataclass(frozen=True)
class CompanionAccess:
    bind: str
    host: str
    tls: ssl.SSLContext


class _CompanionServer(ThreadingHTTPServer):
    # A slow or abandoned TLS handshake must not block the accept loop or
    # allocate an unbounded number of workers on the LAN-facing listener.
    def __init__(self, address, handler, context):
        self.context = context
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, handler)

    def get_request(self):
        sock, address = super().get_request()
        try:
            sock.settimeout(10)
            return self.context.wrap_socket(sock, server_side=True,
                                            do_handshake_on_connect=False), address
        except BaseException:
            sock.close()
            raise

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


ACTION_PATH = re.compile(r"/api/projects/([0-9a-f]{12})/tasks/(T[0-9]{4,})/actions")


def make_server(port: int = 8765, roots: list[str] | None = None,
                launch_code: str | None = None, read_only: bool = True,
                companion: CompanionAccess | None = None) -> ThreadingHTTPServer:
    if companion and (not roots or not launch_code or not read_only):
        raise ValueError("companion requires explicit projects, pairing and read-only mode")
    if companion:
        roots = list(roots)
    actions_enabled = not read_only and launch_code is not None and not platforms.execution_block_reason()
    started = time.monotonic()
    code_used = False
    pair_attempts = 0
    sessions: dict[str, float] = {}
    auth_lock = threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return None

        def end_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            # Chrome sends Origin: null on a form navigation from a page with
            # no-referrer. Pairing has no URL credentials; same-origin preserves
            # the exact CSRF Origin while still suppressing cross-origin referrers.
            self.send_header("Referrer-Policy", "same-origin" if companion and
                             self.path.split("?", 1)[0] == "/pair" else "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"
                             + ("; form-action 'self'; base-uri 'none'; frame-src 'none'; object-src 'none'" if companion else ""))
            super().end_headers()

        def respond(self, status, body, content_type="application/json; charset=utf-8", allow=False):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if allow:
                self.send_header("Allow", "GET")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def handle_action(self, pid, tid):
            ctype = self.headers.get("Content-Type", "")
            if ctype.split(";", 1)[0].strip().lower() != "application/json":
                self.respond(415, {"error": "content type must be application/json"})
                return
            if not (self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site")):
                self.respond(403, {"error": "browser headers required"})
                return
            length = self.headers.get("Content-Length")
            if length is None:
                self.respond(411, {"error": "length required"})
                return
            if not length.isdigit() or int(length) > MAX_BODY:
                self.respond(413, {"error": "body too large"})
                return
            raw = self.rfile.read(int(length))
            try:
                body = json.loads(raw.decode("utf-8"))
            except ValueError:
                body = None
            if not isinstance(body, dict):
                self.respond(400, {"error": "body must be a JSON object"})
                return
            try:
                status, result = webactions.run_action(roots, pid, tid, body)
            except Exception:
                status, result = 500, {"error": "internal"}
            self.respond(status, result)

        def handle_request(self):
            nonlocal code_used, pair_attempts
            port = self.server.server_address[1]
            hosts = self.headers.get_all("Host", [])
            allowed_hosts = ((f"{companion.host}:{port}",) if companion else
                             (f"127.0.0.1:{port}", f"localhost:{port}"))
            if len(hosts) != 1 or hosts[0] not in allowed_hosts:
                self.respond(421, {"error": "bad host"})
                return
            path = self.path.split("?", 1)[0]
            scheme = "https" if companion else "http"
            if path.startswith("/api/") or (companion and path == "/pair"):
                origins = self.headers.get_all("Origin", [])
                sites = self.headers.get_all("Sec-Fetch-Site", [])
                if ((origins and (len(origins) != 1 or origins[0] != f"{scheme}://{hosts[0]}"))
                        or (sites and (len(sites) != 1 or sites[0] not in ("same-origin", "none")))):
                    self.respond(403, {"error": "cross-site request"})
                    return
            authenticated = False
            if launch_code is not None and (path.startswith("/api/") or companion):
                cookie = SimpleCookie()
                try:
                    cookie.load("; ".join(self.headers.get_all("Cookie", [])))
                    supplied = cookie["bridge_session"].value if "bridge_session" in cookie else ""
                except CookieError:
                    supplied = ""
                with auth_lock:
                    now = time.monotonic()
                    for session in list(sessions):
                        if now - sessions[session] >= (COMPANION_SESSION if companion else SESSION_IDLE):
                            del sessions[session]
                    authenticated = False
                    for session in sessions:
                        if hmac.compare_digest(supplied.encode("utf-8"), session.encode("utf-8")):
                            if not companion:
                                sessions[session] = now
                            authenticated = True
                if not authenticated and path.startswith("/api/"):
                    self.respond(401, {"error": "session required"})
                    return
            if companion and path == "/pair":
                if self.command == "POST":
                    # Only the same-origin form can redeem a code. No query-string
                    # credentials, CORS, forwarded origins, or app-side token storage.
                    if origins != [f"https://{hosts[0]}"]:
                        self.respond(403, {"error": "same-origin pairing required"})
                        return
                    lengths = self.headers.get_all("Content-Length", [])
                    if (self.headers.get("Content-Type", "").split(";", 1)[0] != "application/x-www-form-urlencoded"
                            or self.headers.get("Transfer-Encoding") or len(lengths) != 1
                            or len(lengths[0]) > 4 or not lengths[0].isascii() or not lengths[0].isdigit()
                            or not 0 < int(lengths[0]) <= 1024):
                        self.respond(400, {"error": "invalid pairing form"})
                        return
                    try:
                        codes = parse_qs(self.rfile.read(int(lengths[0])).decode("ascii"), max_num_fields=2).get("code", [])
                    except (ValueError, UnicodeError):
                        codes = []
                    with auth_lock:
                        valid = (not code_used and pair_attempts < COMPANION_PAIR_ATTEMPTS
                                 and time.monotonic() - started < 600 and len(codes) == 1
                                 and hmac.compare_digest(codes[0].encode("utf-8"), launch_code.encode("utf-8")))
                        if not code_used:
                            pair_attempts += 1
                        if valid:
                            code_used = True
                            session = secrets.token_urlsafe(32)
                            sessions[session] = time.monotonic()
                            self.send_response(303)
                            self.send_header("Location", "/")
                            self.send_header("Set-Cookie", f"bridge_session={session}; Secure; HttpOnly; SameSite=Strict; Path=/")
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            return
                    # Keep the real pairing form usable on a wrong code without
                    # echoing the supplied credential or relaxing status semantics.
                    page = (STATIC / "pair.html").read_bytes().replace(
                        b'id="pair-error" role="alert" hidden', b'id="pair-error" role="alert"', 1)
                    self.respond(403, page, "text/html; charset=utf-8")
                    return
                if self.command in ("GET", "HEAD"):
                    self.respond(200, (STATIC / "pair.html").read_bytes(), "text/html; charset=utf-8")
                    return
            if self.command not in ("GET", "HEAD"):
                action = ACTION_PATH.fullmatch(path) if self.command == "POST" else None
                if action and actions_enabled:
                    self.handle_action(*action.groups())
                    return
                self.respond(405, {"error": "method not allowed"}, allow=True)
                return
            if companion and path == "/" and not authenticated:
                self.send_response(303)
                self.send_header("Location", "/pair")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if not companion and self.command == "GET" and path == "/" and launch_code is not None:
                codes = parse_qs(urlsplit(self.path).query).get("code", [])
                with auth_lock:
                    if (len(codes) == 1 and not code_used
                            and time.monotonic() - started < 600
                            and hmac.compare_digest(codes[0].encode("utf-8"),
                                                    launch_code.encode("utf-8"))):
                        code_used = True
                        session = secrets.token_urlsafe(32)
                        sessions[session] = time.monotonic()
                        self.send_response(303)
                        self.send_header("Location", "/")
                        self.send_header("Set-Cookie",
                                         f"bridge_session={session}; HttpOnly; SameSite=Strict; Path=/")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
            if path == "/" or path in ("/static/app.css", "/static/app.js"):
                name, mime = {
                    "/": ("index.html", "text/html; charset=utf-8"),
                    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
                    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
                }[path]
                try:
                    body = (STATIC / name).read_bytes()
                except FileNotFoundError:
                    self.respond(503 if path == "/" else 404,
                                 {"error": "ui not built" if path == "/" else "not found"})
                    return
                if companion and path == "/":
                    body = body.replace(b'<html lang="en">', b'<html lang="en" data-companion="true">', 1)
                self.respond(200, body, mime)
                return
            try:
                if path == "/api/overview":
                    overview = progress.snapshot(roots, include_accounts=False) if companion else progress.snapshot(roots)
                    self.respond(200, {**overview, "actions": actions_enabled,
                                       "host": platforms.host(),
                                       "observer": bool(platforms.execution_block_reason())})
                    return
                log_match = re.fullmatch(r"/api/projects/([0-9a-f]{12})/tasks/(T[0-9]{4,})/log", path)
                if log_match and not companion:
                    query = self.path.partition("?")[2]
                    if re.fullmatch(r"(?:n=[0-9]+(?:&offset=[0-9]+)?|offset=[0-9]+&n=[0-9]+)", query):
                        params = dict(part.split("=", 1) for part in query.split("&"))
                        result = progress.task_log(*log_match.groups(), int(params["n"]),
                                                   int(params.get("offset", "0")), roots)
                        if result is not None:
                            self.respond(200, result)
                            return
                match = re.fullmatch(r"/api/projects/([0-9a-f]{12})/(requests|tasks)/([^/]+)", path)
                if match:
                    pid, kind, ident = match.groups()
                    valid = progress.TASK_ID.fullmatch(ident) or (
                        kind == "requests" and progress.WORKFLOW_ID.fullmatch(ident))
                    if valid:
                        detail = progress.request_detail if kind == "requests" else progress.task_detail
                        result = detail(pid, ident, roots)
                        if result is not None:
                            self.respond(200, result)
                            return
            except Exception:
                self.respond(500, {"error": "internal"})
                return
            self.respond(404, {"error": "not found"})

        do_GET = handle_request
        do_HEAD = handle_request

        def __getattr__(self, name):
            if name.startswith("do_"):
                return self.handle_request
            raise AttributeError(name)

    if companion:
        return _CompanionServer((companion.bind, port), Handler, companion.tls)
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(port: int = 8765, open_browser: bool = False, read_only: bool = False) -> None:
    launch_code = secrets.token_urlsafe(32)
    try:
        server = make_server(port, launch_code=launch_code, read_only=read_only)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        print(f"error: port {port} is in use; try --port 0", file=sys.stderr)
        raise SystemExit(1) from None
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/?code={launch_code}"
        print(f"aok web: {url}", flush=True)
        print("This link works once; do not share it.", flush=True)
        if open_browser:
            webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
