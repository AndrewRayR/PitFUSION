#!/usr/bin/env python3
"""Loopback-only PitFUSION server and private proxy to the official Lovat API.

The browser calls /api/lovat on this device. The Lovat API key remains in the
repository-root .env file and is never sent to the browser.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
LOVAT_API_BASE = "https://api.lovat.app"
MAX_RESPONSE_BYTES = 1_000_000
ALLOWED_ORIGINS = {"http://localhost:8080", "http://127.0.0.1:8080"}
LOVAT_CACHE_SECONDS = 300
MIN_API_REQUEST_INTERVAL = 3.1

_TEAM_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_API_LOCK = threading.Lock()
_LAST_API_REQUEST = 0.0
_NEXT_API_REQUEST_AT = 0.0

METRIC_LABELS = (
    ("totalPoints", "Avg points"),
    ("autoPoints", "Auto points"),
    ("teleopPoints", "Teleop points"),
    ("accuracy", "Accuracy"),
    ("driverAbility", "Driver ability"),
    ("defenseEffectiveness", "Defense effectiveness"),
    ("feedingRate", "Feeding rate"),
    ("scoringRate", "Scoring rate"),
)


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


def _one(query: dict[str, list[str]], name: str) -> str:
    values = query.get(name, [])
    return values[0].strip() if values else ""


def _error_reason(status: int) -> str:
    return {
        400: "lovat_bad_request",
        401: "internet_unauthorized",
        403: "internet_forbidden",
        404: "lovat_endpoint_not_found",
        429: "internet_rate_limited",
    }.get(status, "internet_api_error")


def _fetch_team_metrics(team: str) -> dict[str, Any]:
    """Fetch one team's Lovat category averages with shared cache and rate limit."""
    global _LAST_API_REQUEST, _NEXT_API_REQUEST_AT
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _TEAM_CACHE.get(team)
        if cached and now - cached[0] < LOVAT_CACHE_SECONDS:
            return cached[1]

    api_key = os.getenv("LOVAT_API_KEY", "").strip()
    if not api_key or api_key.lower().startswith(("your_", "lvt-your_", "lvt_your_")):
        return {"_error": "internet_auth_missing"}

    # Lovat asks API-key clients to leave at least three seconds between requests.
    # Serialize all outbound calls, including requests arriving from parallel match polls.
    with _API_LOCK:
        now = time.monotonic()
        with _CACHE_LOCK:
            cached = _TEAM_CACHE.get(team)
            if cached and now - cached[0] < LOVAT_CACHE_SECONDS:
                return cached[1]

        wait = max(MIN_API_REQUEST_INTERVAL - (now - _LAST_API_REQUEST), _NEXT_API_REQUEST_AT - now)
        if wait > 0:
            time.sleep(wait)

        url = f"{LOVAT_API_BASE}/v1/analysis/category/team/{quote(team, safe='')}"
        request = Request(url, headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + api_key,
            "X-Lovat-Error-Format": "json-v1",
            "User-Agent": "PitFUSION-local/1.0",
        })
        _LAST_API_REQUEST = time.monotonic()
        try:
            with urlopen(request, timeout=15) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    result = {"_error": "lovat_response_too_large"}
                else:
                    decoded = raw.decode("utf-8").strip()
                    try:
                        data = json.loads(decoded)
                    except json.JSONDecodeError:
                        data = decoded
                    if data == "NO_DATA_FOR_TEAM":
                        result = {"_error": "no_lovat_data"}
                    elif isinstance(data, dict) and data.get("error"):
                        result = {"_error": str(data["error"])}
                    elif isinstance(data, dict) and any(
                        isinstance(value, (int, float)) and math.isfinite(value)
                        for value in data.values()
                    ):
                        result = data
                    else:
                        result = {"_error": "no_lovat_data"}
        except HTTPError as exc:
            result = {"_error": _error_reason(exc.code)}
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    error_body = json.loads(exc.read(8192).decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError, OSError):
                    error_body = {}
                if not (retry_after and retry_after.isdigit()):
                    retry_after = str(error_body.get("retryAfterSeconds", ""))
                if retry_after and retry_after.isdigit():
                    result["retryAfterSeconds"] = int(retry_after)
                    _NEXT_API_REQUEST_AT = time.monotonic() + int(retry_after)
        except (URLError, TimeoutError, UnicodeDecodeError, OSError):
            result = {"_error": "internet_api_error"}

        cache_seconds = LOVAT_CACHE_SECONDS if "_error" not in result else 20
        with _CACHE_LOCK:
            _TEAM_CACHE[team] = (time.monotonic(), result)
        return result


def _fmt_metric(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return f"{value:.1f}"


def _make_opponent(team: str, metrics: dict[str, Any]) -> dict[str, Any]:
    values = [(key, label, _fmt_metric(metrics.get(key))) for key, label in METRIC_LABELS]
    present = [(key, label, value) for key, label, value in values if value is not None]
    summary_values = [f"{label}: {value}" for _, label, value in present[:4]]
    tags = [f"{label}: {value}" for _, label, value in present[4:7]]
    return {
        "team": team,
        "summary": "Lovat scouting averages — " + (" · ".join(summary_values) if summary_values else "Metrics unavailable"),
        "tags": tags,
        "notes": "Aggregated Lovat category metrics; scope follows this API key account Lovat source filters.",
        "metrics": {key: metrics[key] for key, _, value in present},
    }


def fetch_lovat_intel(query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    event_key = _one(query, "eventKey")
    match_key = _one(query, "matchKey")
    team = _one(query, "team")
    opponents_raw = _one(query, "opponents")

    if not re.fullmatch(r"[a-zA-Z0-9_-]{2,32}", event_key):
        return 400, {"available": False, "reason": "invalid_event"}
    if not re.fullmatch(r"[a-zA-Z0-9_-]{2,64}", match_key):
        return 400, {"available": False, "reason": "invalid_match"}
    if not re.fullmatch(r"\d{1,5}", team):
        return 400, {"available": False, "reason": "invalid_team"}
    if not opponents_raw:
        return 200, {"available": False, "reason": "no_opponents", "opponents": [], "matchKey": match_key}
    if not re.fullmatch(r"\d{1,5}(,\d{1,5}){0,2}", opponents_raw):
        return 400, {"available": False, "reason": "invalid_opponents"}

    opponents: list[dict[str, Any]] = []
    failures: list[str] = []
    for opponent_team in opponents_raw.split(","):
        metrics = _fetch_team_metrics(opponent_team)
        if "_error" in metrics:
            reason = str(metrics["_error"])
            failures.append(reason)
            if reason in {
                "internet_auth_missing", "internet_unauthorized", "internet_forbidden",
                "internet_rate_limited", "internet_api_error", "lovat_bad_request",
                "lovat_endpoint_not_found", "lovat_response_too_large",
            }:
                return 200, {
                    "available": False,
                    "reason": reason,
                    "opponents": [],
                    "matchKey": match_key,
                    "tbaNextMatchKey": match_key,
                }
            continue
        opponents.append(_make_opponent(opponent_team, metrics))

    if not opponents:
        reason = failures[0] if failures else "no_lovat_data"
        return 200, {
            "available": False,
            "reason": reason,
            "opponents": [],
            "matchKey": match_key,
            "tbaNextMatchKey": match_key,
        }

    # Missing rows stay explicit; they are never replaced with fabricated metrics.
    found = {row["team"] for row in opponents}
    for opponent_team in opponents_raw.split(","):
        if opponent_team not in found:
            opponents.append({
                "team": opponent_team,
                "summary": "No Lovat scouting data available for this team",
                "tags": [],
                "notes": "",
            })

    return 200, {
        "available": True,
        "reason": "ok",
        "opponents": opponents,
        "matchKey": match_key,
        "tbaNextMatchKey": match_key,
    }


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
            status, data = fetch_lovat_intel(query)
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
    print("Lovat API proxy: http://localhost:8080/api/lovat")
    print("Bound to 127.0.0.1 only; Lovat credentials remain server-side.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping PitFUSION.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
