from __future__ import annotations

import io
import json
import urllib.error

import pytest

from orangenas import notifications
from orangenas.config import Config, parse_config
from orangenas.monitoring import HealthReport, Problem
from orangenas.notifications import (
    NotificationError,
    check_and_notify,
    decide,
    load_secrets,
    notify_backup,
    secrets_path,
    send_email,
    send_telegram,
)
from orangenas.state import ALERTS

HOUR = 3600
ON = parse_config({"notifications": {"telegram": True}})
TELEGRAM = {"bot_token": "123:SECRET", "chat_id": "42"}
EMAIL = {
    "host": "mail.example.org",
    "username": "me",
    "password": "SECRET",
    "sender": "nas@example.org",
    "recipient": "me@example.org",
}


def report(*levels: str, level: str | None = None) -> HealthReport:
    found = [
        Problem(item, f"code-{number}", f"problem {number}", "do this")
        for number, item in enumerate(levels)
    ]
    return HealthReport(level or (found[0].level if found else "ok"), found, [])


def follow(steps, config=ON):
    """Run decide() repeatedly and return the lines that would be sent at each step."""
    state, sent = {}, []
    for hours, current in steps:
        decision = decide(current, state, "boot-1", 1000 * HOUR + hours * HOUR, config)
        state = json.loads(json.dumps(decision.state))  # exactly what is stored on disk
        sent.append([line.split("\n")[0] for line in decision.lines])
    return sent


# --- When to send -----------------------------------------------------------------------------


def test_a_lasting_problem_is_repeated_only_after_the_cooldown():
    bad, good = report("warning"), report()
    assert follow([(0, bad), (1, bad), (11, bad), (12, bad), (13, good), (14, good)]) == [
        ["WARNING: problem 0"],
        [],
        [],
        ["WARNING: problem 0"],
        ["SOLVED: problem 0"],
        [],
    ]


def test_a_problem_that_gets_worse_is_sent_at_once():
    assert follow([(0, report("warning")), (1, report("critical")), (2, report("warning"))]) == [
        ["WARNING: problem 0"],
        ["CRITICAL: problem 0"],
        [],
    ]


def test_a_flapping_problem_does_not_flood():
    bad, good = report("warning"), report()
    sent = follow([(0, bad), (1, good), (2, bad), (3, good), (4, bad), (12, bad)])
    assert sent == [
        ["WARNING: problem 0"],
        ["SOLVED: problem 0"],
        [],
        [],
        [],
        ["WARNING: problem 0"],
    ]


def test_an_unreadable_system_solves_nothing():
    unknown = report(level="unknown")
    assert follow([(0, report("critical")), (1, unknown), (2, report())]) == [
        ["CRITICAL: problem 0"],
        [],
        ["SOLVED: problem 0"],
    ]


def test_minimum_level():
    config = parse_config({"notifications": {"telegram": True, "minimum_level": "critical"}})
    assert follow([(0, report("warning")), (1, report("critical")), (2, report())], config) == [
        [],
        ["CRITICAL: problem 0"],
        ["SOLVED: problem 0"],
    ]
    assert follow([(0, report("warning")), (1, report())], config) == [[], []]


def test_restart_is_announced_once():
    first = decide(report(), {}, "boot-1", 0, ON)
    second = decide(report(), first.state, "boot-2", 0, ON)
    third = decide(report(), second.state, "boot-2", 0, ON)
    assert (first.lines, second.lines, third.lines) == ([], ["The NAS has restarted."], [])


@pytest.fixture
def sent(monkeypatch) -> list[tuple[str, str]]:
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(
        notifications,
        "send",
        lambda host, config, path, subject, body: messages.append((subject, body)),
    )
    return messages


def test_problems_are_logged_but_not_sent_when_alerts_are_off(nas, saved, sent):
    assert check_and_notify(nas, Config(), None, saved, report("warning"), "nas") == 0
    assert check_and_notify(nas, Config(), None, saved, report("warning"), "nas") == 0
    assert sent == []
    assert [event.message for event in saved.events()] == ["problem 0"]
    # Turning alerts on later must still announce what is wrong now.
    assert check_and_notify(nas, ON, None, saved, report("warning"), "nas") == 1
    assert len(saved.events()) == 1


def test_an_undelivered_alert_is_tried_again(nas, saved, monkeypatch):
    def fail(*args):
        raise NotificationError("offline")

    monkeypatch.setattr(notifications, "send", fail)
    with pytest.raises(NotificationError):
        check_and_notify(nas, ON, None, saved, report("critical"), "nas")
    assert saved.read(ALERTS) == {}
    delivered = []
    monkeypatch.setattr(notifications, "send", lambda *args: delivered.append(args))
    assert check_and_notify(nas, ON, None, saved, report("critical"), "nas") == 1
    assert "urgent problem" in delivered[0][3]


def test_a_failed_backup_is_announced_once(nas, saved, sent):
    notify_backup(nas, ON, None, saved, "nas", "photos", "the drive is full")
    assert "the drive is full" in sent[0][1]
    problem = Problem("critical", "backup-failed", "The last backup failed", "x", "photos")
    nas.time += 60
    assert check_and_notify(nas, ON, None, saved, HealthReport("critical", [problem], []), "n") == 0
    assert len(sent) == 1


def test_success_messages_are_optional(nas, saved, sent):
    notify_backup(nas, ON, None, saved, "nas", "photos", None)
    assert sent == []
    config = parse_config({"notifications": {"telegram": True, "backup_success": True}})
    notify_backup(nas, config, None, saved, "nas", "photos", None)
    assert sent == [("nas: backup finished", "The backup of photos finished.")]


# --- Secrets ----------------------------------------------------------------------------------


@pytest.fixture
def secrets(nas, isolated_config):
    path = secrets_path(isolated_config)

    def write(text: str, mode: int = 0o600):
        path.write_text(text)
        nas.modes[path] = mode
        return path

    return write


def test_secrets_must_be_private(nas, secrets):
    path = secrets('[telegram]\nbot_token = "1:x"\nchat_id = 5\n', mode=0o644)
    with pytest.raises(NotificationError, match="chmod 600"):
        load_secrets(nas, ON, path)
    nas.modes[path] = 0o600
    assert load_secrets(nas, ON, path).telegram["chat_id"] == 5


@pytest.mark.parametrize(
    "text",
    ["", "telegram = 5", '[telegram]\nbot_token = "SECRET"', '[telegram]\nbot_token = "SECRET'],
)
def test_incomplete_secrets_are_refused_without_showing_them(nas, secrets, text):
    with pytest.raises(NotificationError) as caught:
        load_secrets(nas, ON, secrets(text))
    assert "SECRET" not in str(caught.value)


@pytest.mark.parametrize(
    "change",
    [{"security": "none"}, {"recipient": "a@example.org\\nBcc: x@example.org"}, {"pasword": "x"}],
)
def test_unsafe_email_settings_are_refused(nas, secrets, change):
    lines = "".join(f'{key} = "{value}"\n' for key, value in {**EMAIL, **change}.items())
    config = parse_config({"notifications": {"email": True}})
    with pytest.raises(NotificationError):
        load_secrets(nas, config, secrets("[email]\n" + lines))


# --- Sending ----------------------------------------------------------------------------------


def test_telegram_request(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append(request)
        return io.BytesIO(b"{}")

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    send_telegram(TELEGRAM, "nas", "x" * 9000)
    assert requests[0].full_url == "https://api.telegram.org/bot123:SECRET/sendMessage"
    body = json.loads(requests[0].data)
    assert body["chat_id"] == "42"
    assert len(body["text"]) == notifications.TELEGRAM_LIMIT


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.HTTPError("https://api.telegram.org/bot123:SECRET/", 401, "no", {}, None),
        urllib.error.URLError("bot123:SECRET unreachable"),
        ValueError("bad address bot123:SECRET"),
    ],
)
def test_telegram_errors_never_show_the_token(monkeypatch, error):
    def urlopen(request, timeout):
        raise error

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with pytest.raises(NotificationError) as caught:
        send_telegram(TELEGRAM, "nas", "x")
    assert "SECRET" not in str(caught.value)
    assert caught.value.__suppress_context__


class FakeMail:
    def __init__(self, host, port, timeout, context=None):
        self.steps = [f"connect {host}:{port}"]
        FakeMail.last = self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def starttls(self, context):
        assert context.check_hostname
        self.steps.append("starttls")

    def login(self, user, password):
        self.steps.append(f"login {user}")

    def send_message(self, message):
        self.steps.append(f"send to {message['To']}")


def test_email_is_encrypted_before_the_password_is_sent(monkeypatch):
    monkeypatch.setattr("smtplib.SMTP", FakeMail)
    monkeypatch.setattr("smtplib.SMTP_SSL", FakeMail)
    send_email(EMAIL, "nas", "body")
    assert FakeMail.last.steps == [
        "connect mail.example.org:587",
        "starttls",
        "login me",
        "send to me@example.org",
    ]
    send_email({**EMAIL, "security": "tls"}, "nas", "body")
    assert FakeMail.last.steps[0] == "connect mail.example.org:465"
    assert "starttls" not in FakeMail.last.steps


def test_one_broken_channel_does_not_stop_the_other(nas, monkeypatch, secrets, isolated_config):
    config = parse_config({"notifications": {"telegram": True, "email": True}})
    secrets(
        "[telegram]\n"
        + "".join(f'{key} = "{value}"\n' for key, value in TELEGRAM.items())
        + "[email]\n"
        + "".join(f'{key} = "{value}"\n' for key, value in EMAIL.items())
    )
    delivered = []

    def broken(*args):
        raise NotificationError("Telegram is down")

    monkeypatch.setattr(notifications, "send_telegram", broken)
    monkeypatch.setattr(notifications, "send_email", lambda *args: delivered.append(args))
    with pytest.raises(NotificationError, match="Telegram is down"):
        notifications.send(nas, config, isolated_config, "s", "b")
    assert len(delivered) == 1
