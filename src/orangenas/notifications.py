"""Optional alerts by Telegram or email. Nothing is sent unless it is turned on.

Passwords and tokens live in their own file, ``secrets.toml`` next to the configuration, and
that file is refused if other users can read it.
"""

from __future__ import annotations

import json
import smtplib
import ssl
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from orangenas.config import SYSTEM_CONFIG, Config
from orangenas.host import Host
from orangenas.monitoring import CRITICAL, HealthReport
from orangenas.state import ALERTS, State

SECRETS_NAME = "secrets.toml"
TIMEOUT_SECONDS = 20
TELEGRAM_LIMIT = 4000
_READABLE_BY_OTHERS = 0o077
_RANK = {"warning": 1, "critical": 2}

_TELEGRAM_KEYS = {"bot_token", "chat_id"}
_EMAIL_KEYS = {"host", "port", "security", "username", "password", "sender", "recipient"}
_EMAIL_OPTIONAL = {"port", "security", "username", "password"}


class NotificationError(Exception):
    """An alert could not be sent. The message never contains a password or token."""


@dataclass(frozen=True)
class Secrets:
    telegram: dict[str, Any] = field(default_factory=dict, repr=False)
    email: dict[str, Any] = field(default_factory=dict, repr=False)


def secrets_path(config_path: Path | None) -> Path:
    return (config_path or SYSTEM_CONFIG).with_name(SECRETS_NAME)


def _check_keys(section: str, values: Any, allowed: set[str], required: set[str]) -> None:
    if not isinstance(values, dict):
        raise NotificationError(f"[{section}] in {SECRETS_NAME} must be a section")
    if unknown := sorted(set(values) - allowed):
        raise NotificationError(f"[{section}] has unknown settings: {', '.join(unknown)}")
    if missing := sorted(key for key in required if not values.get(key)):
        raise NotificationError(f"[{section}] in {SECRETS_NAME} needs: {', '.join(missing)}")


def load_secrets(host: Host, config: Config, path: Path) -> Secrets:
    settings = config.notifications
    mode = host.file_mode(path)
    if mode is None:
        raise NotificationError(f"{path} does not exist or cannot be read; run with sudo")
    if mode & _READABLE_BY_OTHERS:
        raise NotificationError(f"other users can open {path}; run: sudo chmod 600 {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise NotificationError(f"{path} cannot be read: {error.strerror}") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        # The parser's own message can quote the line, and the line can hold a password.
        raise NotificationError(f"{path} is not valid TOML") from None
    if settings.telegram:
        _check_keys("telegram", data.get("telegram", {}), _TELEGRAM_KEYS, _TELEGRAM_KEYS)
    if settings.email:
        email = data.get("email", {})
        _check_keys("email", email, _EMAIL_KEYS, _EMAIL_KEYS - _EMAIL_OPTIONAL)
        if email.get("security", "starttls") not in ("starttls", "tls"):
            raise NotificationError('security in [email] must be "starttls" or "tls"')
        if any("\n" in str(email[key]) for key in ("sender", "recipient")):
            raise NotificationError("sender and recipient in [email] must be one line")
    return Secrets(data.get("telegram", {}), data.get("email", {}))


def send_telegram(secrets: dict[str, Any], subject: str, body: str) -> None:
    text = f"{subject}\n\n{body}"[:TELEGRAM_LIMIT]
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{secrets['bot_token']}/sendMessage",
        data=json.dumps({"chat_id": secrets["chat_id"], "text": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):  # noqa: S310 - fixed https
            return
    except urllib.error.HTTPError as error:
        hints = {
            400: "check chat_id, and send your bot a message first",
            401: "check bot_token",
            404: "check bot_token",
        }
        hint = hints.get(error.code, "try again later")
        raise NotificationError(f"Telegram refused the message ({error.code}): {hint}") from None
    except (OSError, ValueError):
        # The original error can contain the address, and the address contains the token.
        raise NotificationError("Telegram could not be reached; check the connection") from None


def send_email(secrets: dict[str, Any], subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = secrets["sender"]
    message["To"] = secrets["recipient"]
    message.set_content(body)
    context = ssl.create_default_context()
    server: smtplib.SMTP
    try:
        if secrets.get("security", "starttls") == "tls":
            server = smtplib.SMTP_SSL(
                secrets["host"],
                secrets.get("port", 465),
                timeout=TIMEOUT_SECONDS,
                context=context,
            )
        else:
            server = smtplib.SMTP(
                secrets["host"], secrets.get("port", 587), timeout=TIMEOUT_SECONDS
            )
        with server:
            if secrets.get("security", "starttls") == "starttls":
                server.starttls(context=context)
            if secrets.get("username"):
                server.login(secrets["username"], secrets.get("password", ""))
            server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise NotificationError("the mail server refused the user name or password") from None
    except (OSError, smtplib.SMTPException) as error:
        raise NotificationError(f"email could not be sent ({type(error).__name__})") from None


def send(host: Host, config: Config, config_path: Path | None, subject: str, body: str) -> None:
    """Send through every channel that is turned on, and report all failures together."""
    settings = config.notifications
    channels: list[tuple[bool, Callable[..., None], str]] = [
        (settings.telegram, send_telegram, "telegram"),
        (settings.email, send_email, "email"),
    ]
    if not any(enabled for enabled, _, _ in channels):
        raise NotificationError(
            "alerts are turned off; set telegram or email to true in [notifications]"
        )
    secrets = load_secrets(host, config, secrets_path(config_path))
    failures = []
    for enabled, deliver, name in channels:
        if enabled:
            try:
                deliver(getattr(secrets, name), subject, body)
            except NotificationError as error:
                failures.append(str(error))
    if failures:
        raise NotificationError("; ".join(failures))


def is_enabled(config: Config) -> bool:
    return config.notifications.telegram or config.notifications.email


# --- Deciding what is worth a message ---------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    """``state`` must be saved only after ``lines`` have been delivered."""

    lines: list[str]
    state: dict[str, Any]
    new_problems: list[str]


def decide(
    report: HealthReport, saved: dict[str, Any], boot_id: str | None, now: float, config: Config
) -> Decision:
    """Compare the current problems with those already reported.

    A problem is announced when it appears, when it gets worse, and again after the cooldown if
    it is still there. Its end is announced once. A problem that comes and goes within the
    cooldown is announced only once.
    """
    settings = config.notifications
    cooldown = settings.cooldown_hours * 3600
    known: dict[str, Any] = saved.get("problems") or {}
    current = {f"{problem.code}:{problem.subject}": problem for problem in report.problems}
    problems: dict[str, Any] = {}
    lines: list[str] = []
    new: list[str] = []

    for key, problem in current.items():
        entry = known.get(key) or {"level": "", "sent": 0, "announced": False}
        if not entry.get("active"):
            new.append(problem.message)
        worse = _RANK.get(problem.level, 0) > _RANK.get(entry["level"], 0)
        due = now - entry["sent"] >= cooldown
        if _RANK.get(problem.level, 0) >= _RANK[settings.minimum_level] and (worse or due):
            lines.append(f"{problem.level.upper()}: {problem.message}\n{problem.advice}")
            entry = {"level": problem.level, "sent": now, "announced": True}
        problems[key] = {**entry, "active": True, "message": problem.message}

    for key, entry in known.items():
        if key in current:
            continue
        # An unreadable system proves nothing, so do not claim that anything was solved.
        if report.level == "unknown":
            problems[key] = entry
            continue
        if entry.get("active") and entry.get("announced"):
            lines.append(f"SOLVED: {entry.get('message', key)}")
        if now - entry["sent"] < cooldown:
            problems[key] = {**entry, "active": False, "announced": False}

    previous_boot = saved.get("boot_id")
    if settings.restart and boot_id and previous_boot and boot_id != previous_boot:
        lines.append("The NAS has restarted.")
    return Decision(lines, {"problems": problems, "boot_id": boot_id or previous_boot}, new)


def notify_backup(
    host: Host,
    config: Config,
    config_path: Path | None,
    state: State,
    hostname: str,
    job: str,
    failure: str | None,
) -> None:
    """Announce a finished backup, and tell the scheduled check that it is already announced."""
    if not is_enabled(config):
        return
    if failure is None:
        if config.notifications.backup_success:
            subject = f"{hostname}: backup finished"
            send(host, config, config_path, subject, f"The backup of {job} finished.")
        return
    body = f"The backup of {job} failed: {failure}\nSee more with: orangenas logs"
    send(host, config, config_path, f"{hostname}: backup failed", body)
    saved = state.read(ALERTS)
    entry = {
        "level": CRITICAL,
        "sent": host.now(),
        "announced": True,
        "active": True,
        "message": f"The last backup of {job} failed",
    }
    problems = {**(saved.get("problems") or {}), f"backup-failed:{job}": entry}
    state.write(ALERTS, {**saved, "problems": problems})


def read_boot_id(host: Host) -> str | None:
    return (host.read_text("/proc/sys/kernel/random/boot_id") or "").strip() or None


def check_and_notify(
    host: Host,
    config: Config,
    config_path: Path | None,
    state: State,
    report: HealthReport,
    hostname: str,
) -> int:
    """Record new problems, send what is due, and return the number of items sent."""
    saved = state.read(ALERTS)
    decision = decide(report, saved, read_boot_id(host), host.now(), config)
    for message in decision.new_problems:
        state.add_event(host.now(), "health", report.level, message)
    if not is_enabled(config):
        # Remember what is active, but leave it unannounced in case alerts are turned on later.
        quiet = {
            key: {**entry, "level": "", "sent": 0, "announced": False}
            for key, entry in decision.state["problems"].items()
            if entry["active"]
        }
        decision = Decision([], {**decision.state, "problems": quiet}, decision.new_problems)
    if decision.lines:
        urgent = any(line.startswith(CRITICAL.upper()) for line in decision.lines)
        subject = f"{hostname}: " + ("urgent problem" if urgent else "NAS update")
        send(host, config, config_path, subject, "\n\n".join(decision.lines))
    if decision.state != saved:
        state.write(ALERTS, decision.state)
    return len(decision.lines)
