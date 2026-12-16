#!/usr/bin/env python3
"""Local, loopback-only PitFUSION server with a private Lovat API proxy.

The browser talks to /api/lovat on this same device. Lovat credentials and the
configured export URL remain in the root .env file and are never sent to clients.
"""
from __future__ import annotations

import json
import os
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
MAX_RESPONSE_BYTES = 1_000_000
ALLOWED_ORIGINS = {"http://localhost:8080", "http://127.0.0.1:8080"}


def load_private_env(path: Path = ROOT / ".env") -> None:
    """Load simple KEY=VALUE entries without requiring third-party packages."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def build_lovat_url(template: str, event_key: str, match_key: str, team: str, opponents: str) -> str:
    values = {
        "event_key": quote(event_key, safe=""),
        "match_key": quote(match_key, safe=""),
        "team": quote(team, safe=""),
        "teams": quote(opponents, safe=""),
    }
    url = template.format(**values)
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("LOVAT_EXPORT_URL must be a valid HTTPS URL without embedded credentials")
    return url


def fetch_lovat_export(query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    template = os.getenv("LOVAT_EXPORT_URL", "").strip()
    api_key = os.getenv("LOVAT_API_KEY", "").strip()
    if not template:
        return 503, {"available": False, "reason": "internet_not_configured"}
    if not api_key:
        return 503, {"available": False, "reason": "internet_auth_missing"}

    def one(name: str) -> str:
        values = query.get(name, [])
        return values[0].strip() if values else ""

    event_key, match_key, team, opponents = (one(k) for k in ("eventKey", "matchKey", "team", "opponents"))
    if not re.fullmatch(r"[a-zA-Z0-9_-]{2,32}", event_key):
        return 400, {"available": False, "reason": "invalid_event"}
    if not re.fullmatch(r"[a-zA-Z0-9_-]{2,64}", match_key):
        return 400, {"available": False, "reason": "invalid_match"}
    if not re.fullmatch(r"\d{1,5}", team):
        return 400, {"available": False, "reason": "invalid_team"}
    if not re.fullmatch(r"\d{1,5}(,\d{1,5}){0,2}", opponents):
        return 400, {"available": False, "reason": "invalid_opponents"}

    try:
        url = build_lovat_url(template, event_key, match_key, team, opponents)
    except (KeyError, ValueError):
        return 500, {"available": False, "reason": "invalid_lovat_configuration"}

    request = Request(url, headers={
        "Accept": "application/json",
        "Authorization": "Bearer " + api_key,
        "User-Agent": "PitFUSION-local/1.0",
    })
    try:
        with urlopen(request, timeout=12) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                return 502, {"available": False, "reason": "lovat_response_too_large"}
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, (dict, list)):
                return 502, {"available": False, "reason": "invalid_lovat_response"}
            return 200, data
    except HTTPError as exc:
        # Do not forward upstream response bodies; they can contain sensitive details.
        return 502, {"available": False, "reason": "lovat_upstream_error", "upstream_status": exc.code}
    except (URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError, OSError):
        return 502, {"available": False, "reason": "lovat_upstream_unreachable"}


class PitFUSIONHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def _json(self, status: int, data: Any) -> None:
        body = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        # Bind + Host validation protects against DNS-rebinding access from websites.
        if self.headers.get("Host", "").lower() not in {"localhost:8080", "127.0.0.1:8080"}:
            self._json(403, {"available": False, "reason": "host_not_allowed"})
            return
        if self.path.split("?", 1)[0] == "/api/lovat":
            origin = self.headers.get("Origin")
            if origin and origin not in ALLOWED_ORIGINS:
                self._json(403, {"available": False, "reason": "origin_not_allowed"})
                return
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            status, data = fetch_lovat_export(query)
            self._json(status, data)
            return
        if self.path.startswith("/api/"):
            self._json(404, {"error": "not_found"})
            return
        super().do_GET()

    def do_POST(self) -> None:
        self._json(405, {"error": "method_not_allowed"})

    def log_message(self, fmt: str, *args: Any) -> None:
        # Avoid logging query parameters or any user-supplied API context.
        super().log_message("%s", self.path.split("?", 1)[0])


def main() -> None:
    load_private_env()
    server = ThreadingHTTPServer(("127.0.0.1", 8080), PitFUSIONHandler)
    print("PitFUSION local server: http://localhost:8080/")
    print("Lovat proxy: http://localhost:8080/api/lovat")
    print("Bound to 127.0.0.1 only; Lovat credentials remain server-side.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping PitFUSION.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
