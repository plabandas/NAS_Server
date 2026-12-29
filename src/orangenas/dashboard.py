"""A small read-only web page. It uses only Python's standard library.

* It listens on this machine only, unless the configuration names another private address.
* It refuses to listen on the network without a password.
* It collects data only when a page asks for it, so an unwatched dashboard costs nothing.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from orangenas import __version__
from orangenas.config import SYSTEM_CONFIG, Config
from orangenas.host import Host
from orangenas.monitoring import HealthReport, Snapshot, assess, take_snapshot
from orangenas.state import State
from orangenas.storage import Filesystem

USER_NAME = "orangenas"
PASSWORD_NAME = "dashboard-password"  # noqa: S105 - a file name, not a password
MINIMUM_PASSWORD_LENGTH = 10
MAX_CONNECTIONS = 8
FAILED_LOGIN_DELAY_SECONDS = 1.0
SERVICE_ADVICE = "Start the service instead: sudo systemctl start orangenas-dashboard"
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_SCRYPT_MEMORY = 64 * 1024 * 1024

_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class DashboardError(Exception):
    """The dashboard cannot start."""


# --- Password ---------------------------------------------------------------------------------


def password_path(config_path: Path | None) -> Path:
    """systemd passes the file to the service as a credential, so it can stay root-only."""
    credentials = os.environ.get("CREDENTIALS_DIRECTORY")
    if credentials:
        return Path(credentials) / PASSWORD_NAME
    return (config_path or SYSTEM_CONFIG).with_name(PASSWORD_NAME)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, maxmem=_SCRYPT_MEMORY, **_SCRYPT)
    return f"scrypt:{salt.hex()}:{digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        kind, salt, expected = stored.split(":")
        if kind != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), maxmem=_SCRYPT_MEMORY, **_SCRYPT
        )
        return hmac.compare_digest(digest, bytes.fromhex(expected))
    except ValueError:
        return False


def save_password(path: Path, password: str) -> None:
    if len(password) < MINIMUM_PASSWORD_LENGTH:
        raise DashboardError(f"use at least {MINIMUM_PASSWORD_LENGTH} characters")
    temporary = path.with_name(f".{path.name}.new")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.unlink(missing_ok=True)
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="ascii") as stream:
            stream.write(hash_password(password) + "\n")
        temporary.replace(path)
    except OSError as error:
        raise DashboardError(f"{path} cannot be written: {error.strerror}") from error


def load_password(path: Path) -> str | None:
    """The stored hash, or None if no password has been set."""
    try:
        return path.read_text(encoding="ascii").strip() or None
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise DashboardError(f"this user may not read {path}. {SERVICE_ADVICE}") from error


# --- Data for the page ------------------------------------------------------------------------


def _filesystem_name(filesystem: Filesystem) -> str:
    if filesystem.mountpoint == "/":
        return "System"
    return filesystem.label or filesystem.device.removeprefix("/dev/")


def page_data(snapshot: Snapshot, report: HealthReport, config: Config, now: float) -> dict:
    """Only what the page shows. MAC addresses and disk identifiers are left out.

    A problem can still name the folder it is about, because its advice needs that.
    """
    system = snapshot.system
    return {
        "generated_at": datetime.fromtimestamp(now, UTC).isoformat(timespec="seconds"),
        "refresh_seconds": config.dashboard.refresh_seconds,
        "version": __version__,
        "system": {
            "hostname": system.hostname,
            "hardware": system.hardware,
            "os": system.os.name,
            "architecture": system.architecture,
            "uptime_seconds": system.uptime_seconds,
            "cpu_percent": system.cpu_percent,
            "cpu_count": system.cpu_count,
            "load_average": system.load_average,
            "temperature_celsius": system.temperature.cpu_celsius,
            "memory": asdict(system.memory) if system.memory else None,
        },
        "limits": asdict(config.thresholds),
        "storage": {
            "error": snapshot.storage.error,
            "missing": len(snapshot.missing_mounts),
            "disks": [
                {
                    "device": disk.device,
                    "model": disk.model,
                    "kind": disk.kind,
                    "size_bytes": disk.size_bytes,
                    "health": asdict(disk.smart) if disk.smart else None,
                }
                for disk in snapshot.storage.disks
            ],
            "filesystems": [
                {
                    "name": _filesystem_name(filesystem),
                    "type": filesystem.type,
                    "used_bytes": filesystem.used_bytes,
                    "total_bytes": filesystem.total_bytes,
                    "available_bytes": filesystem.available_bytes,
                    "used_percent": filesystem.used_percent,
                    "read_only": filesystem.read_only,
                }
                for filesystem in snapshot.storage.filesystems()
                if filesystem.mountpoint
            ],
        },
        "network": {
            "error": snapshot.network.error,
            "interfaces": [
                {
                    "name": interface.name,
                    "state": interface.state,
                    "speed_mbps": interface.speed_mbps,
                    "addresses": [
                        {"address": address.address, "scope": address.scope}
                        for address in interface.addresses
                        if address.scope != "link-local"
                    ],
                }
                for interface in snapshot.network.interfaces
            ],
        },
        "services": {
            "error": snapshot.services.error,
            "items": [
                {"label": service.label, "state": service.state}
                for service in snapshot.services.services
                if service.state != "not-installed"
            ],
        },
        "backups": [asdict(backup) for backup in snapshot.backups],
        "health": asdict(report),
    }


class Collector:
    """Share one reading between all open pages for ``refresh_seconds``."""

    def __init__(self, host: Host, config: Config, state: State) -> None:
        self._host, self._config, self._state = host, config, state
        self._lock = threading.Lock()
        self._body = b""
        self._read_at = float("-inf")

    def body(self) -> bytes:
        with self._lock:
            now = time.monotonic()
            if now - self._read_at >= self._config.dashboard.refresh_seconds:
                snapshot = take_snapshot(self._host, self._config, self._state)
                report = assess(snapshot, self._config)
                data = page_data(snapshot, report, self._config, self._host.now())
                self._body = json.dumps(data, ensure_ascii=False).encode()
                self._read_at = time.monotonic()
            return self._body


# --- Server -----------------------------------------------------------------------------------


class Gate:
    """Checks the browser's login. Expensive password hashing happens one at a time."""

    def __init__(self, stored: str | None) -> None:
        self._stored = stored
        self._lock = threading.Lock()
        self._key = secrets.token_bytes(32)
        self._accepted: bytes | None = None

    @property
    def required(self) -> bool:
        return self._stored is not None

    def allows(self, header: str | None) -> bool:
        if self._stored is None:
            return True
        scheme, _, encoded = (header or "").partition(" ")
        if scheme.lower() != "basic":
            return False
        # Remember a keyed digest of the last good login instead of hashing on every request.
        token = hmac.digest(self._key, encoded.encode(), "sha256")
        accepted = self._accepted
        if accepted is not None and hmac.compare_digest(token, accepted):
            return True
        try:
            user, _, password = base64.b64decode(encoded, validate=True).decode().partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return False
        with self._lock:
            valid = check_password(password, self._stored)
        if valid and hmac.compare_digest(user.encode(), USER_NAME.encode()):
            self._accepted = token
            return True
        return False


def _is_local_name(host_header: str | None) -> bool:
    """Reject other names, so a web page elsewhere cannot reach us through DNS tricks."""
    try:
        name = urlsplit(f"//{host_header or ''}").hostname
        return name == "localhost" or ipaddress.ip_address(name or "").is_loopback
    except ValueError:
        return False


class _Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = "OrangeNAS"
    sys_version = ""
    timeout = 15

    def do_GET(self) -> None:
        self._respond(send_body=True)

    def do_HEAD(self) -> None:
        self._respond(send_body=False)

    def _respond(self, *, send_body: bool) -> None:
        if not self.server.gate.required and not _is_local_name(self.headers.get("Host")):
            self._send(HTTPStatus.FORBIDDEN, b"Unknown host name\n", send_body=send_body)
            return
        authorization = self.headers.get("Authorization")
        if not self.server.gate.allows(authorization):
            if authorization:
                time.sleep(FAILED_LOGIN_DELAY_SECONDS)
                print(f"login refused for {self.client_address[0]}", file=sys.stderr, flush=True)
            challenge = {"WWW-Authenticate": 'Basic realm="OrangeNAS", charset="UTF-8"'}
            self._send(
                HTTPStatus.UNAUTHORIZED, b"Login needed\n", extra=challenge, send_body=send_body
            )
            return
        path = urlsplit(self.path).path
        if path == "/api/snapshot":
            self._send(
                HTTPStatus.OK, self.server.collect(), "application/json", send_body=send_body
            )
        elif path in self.server.files:
            body, content_type = self.server.files[path]
            self._send(HTTPStatus.OK, body, content_type, send_body=send_body)
        else:
            self._send(HTTPStatus.NOT_FOUND, b"Not found\n", send_body=send_body)

    def _send(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str = "text/plain; charset=utf-8",
        *,
        send_body: bool,
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in {**_SECURITY_HEADERS, **(extra or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Do not log every request: it would wear out the system card."""


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: str, port: int, gate: Gate, collect: Callable[[], bytes]) -> None:
        self.address_family = (
            socket.AF_INET6 if ipaddress.ip_address(address).version == 6 else socket.AF_INET
        )
        self.gate = gate
        self.collect = collect
        web = resources.files("orangenas") / "web"
        self.files = {
            path: ((web / name).read_bytes(), content_type)
            for path, (name, content_type) in _STATIC.items()
        }
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__((address, port), _Handler)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A browser that goes away is not worth a stack trace."""
        error = sys.exc_info()[1]
        if not isinstance(error, ConnectionError | TimeoutError):
            super().handle_error(request, client_address)


def create_server(host: Host, config: Config, state: State, stored: str | None) -> Server:
    settings = config.dashboard
    if stored is None and not ipaddress.ip_address(settings.listen).is_loopback:
        raise DashboardError(
            f"a password is needed before the dashboard can use {settings.listen}; "
            "set one with: sudo orangenas dashboard --set-password"
        )
    try:
        return Server(
            settings.listen, settings.port, Gate(stored), Collector(host, config, state).body
        )
    except OSError as error:
        raise DashboardError(
            f"cannot use {settings.listen} port {settings.port}: {error.strerror}"
        ) from error
