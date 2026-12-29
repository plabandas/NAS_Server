"""The dashboard's web server, tested over a real local connection."""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import socket
import threading
from pathlib import Path

import pytest

from conftest import DATA_MOUNT
from orangenas import dashboard
from orangenas.config import Config, DashboardSettings
from orangenas.dashboard import DashboardError, check_password, create_server, hash_password

PASSWORD = "correct horse battery"  # noqa: S105 - only for these tests
WEB = Path(dashboard.__file__).parent / "web"


def login(password: str = PASSWORD, user: str = dashboard.USER_NAME) -> dict[str, str]:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


@pytest.fixture
def start(nas, saved, monkeypatch):
    monkeypatch.setattr(dashboard, "FAILED_LOGIN_DELAY_SECONDS", 0)
    servers = []

    def run(stored: str | None = None, **settings):
        config = Config(dashboard=DashboardSettings(port=0, **settings))
        server = create_server(nas, config, saved, stored)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        servers.append(server)

        def request(path="/", method="GET", headers=None):
            connection = http.client.HTTPConnection(*server.server_address[:2], timeout=10)
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            body = response.read()
            connection.close()
            return response, body

        return request

    yield run
    for server in servers:
        server.shutdown()
        server.server_close()


def test_pages_and_security_headers(start):
    request = start()
    for path, kind in (
        ("/", "text/html"),
        ("/app.css", "text/css"),
        ("/app.js", "text/javascript"),
    ):
        response, body = request(path)
        assert response.status == 200
        assert response.headers["Content-Type"].startswith(kind)
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]
        assert "unsafe" not in response.headers["Content-Security-Policy"]
        assert "Python" not in response.headers["Server"]
        assert body


def test_snapshot_shows_real_values_without_private_ones(start):
    response, body = start()("/api/snapshot")
    assert response.headers["Cache-Control"] == "no-store"
    data = json.loads(body)
    assert data["system"]["hostname"] == "orangepi"
    assert data["system"]["temperature_celsius"] == 54.2
    assert [item["name"] for item in data["storage"]["filesystems"]] == ["sda1", "System"]
    text = body.decode()
    for private in ("02:00:00:00:00:01", "0a1b2c3d", DATA_MOUNT, "fe80"):
        assert private not in text


def test_everything_else_is_refused(start):
    request = start()
    for path in ("/../dashboard.py", "/web/app.js", "/index.html", "/%2e%2e/etc/passwd", "/api"):
        assert request(path)[0].status == 404
    for method in ("POST", "PUT", "DELETE"):
        assert request("/api/snapshot", method)[0].status == 501
    response, body = request("/", "HEAD")
    assert (response.status, body) == (200, b"")


def test_other_host_names_are_refused_without_a_password(start):
    request = start()
    assert request(headers={"Host": "evil.example.org"})[0].status == 403
    assert request(headers={"Host": "localhost:8480"})[0].status == 200
    assert request(headers={"Host": "[::1]:8480"})[0].status == 200


def test_login(start, capsys):
    request = start(hash_password(PASSWORD))
    response, body = request("/api/snapshot")
    assert response.status == 401
    assert "Basic" in response.headers["WWW-Authenticate"]
    assert b"orangepi" not in body
    for wrong in (
        login("wrong"),
        login(user="admin"),
        login(""),
        {"Authorization": "Basic ???"},
        {"Authorization": "Bearer x"},
        {"Authorization": "Basic"},
    ):
        assert request("/api/snapshot", headers=wrong)[0].status == 401
    assert request("/", headers=login())[0].status == 200
    # Behind a password, names such as nas.lan are fine.
    assert request("/", headers={**login(), "Host": "nas.lan"})[0].status == 200
    assert request("/", headers=login("wrong"))[0].status == 401
    log = capsys.readouterr().err
    assert "login refused for 127.0.0.1" in log
    assert PASSWORD not in log


def test_the_slow_password_check_runs_once(start, monkeypatch):
    calls = []

    def counted(password, stored):
        calls.append(password)
        return check_password(password, stored)

    monkeypatch.setattr(dashboard, "check_password", counted)
    request = start(hash_password(PASSWORD))
    for _ in range(3):
        assert request("/", headers=login())[0].status == 200
    assert len(calls) == 1


def test_open_pages_share_one_reading(start, nas):
    request = start(refresh_seconds=60)
    request("/api/snapshot")
    calls = len(nas.calls)
    request("/api/snapshot")
    assert len(nas.calls) == calls


def test_network_address_needs_a_password(nas, saved):
    config = Config(dashboard=DashboardSettings(listen="192.168.0.5"))
    with pytest.raises(DashboardError, match="a password is needed"):
        create_server(nas, config, saved, None)


@pytest.mark.skipif(os.name != "posix", reason="Windows lets two programs share a port")
def test_used_port_is_explained(nas, saved):
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        with pytest.raises(DashboardError, match="cannot use"):
            create_server(nas, Config(dashboard=DashboardSettings(port=port)), saved, None)


def test_password_file(tmp_path, monkeypatch):
    path = tmp_path / "etc" / "dashboard-password"
    assert dashboard.load_password(path) is None
    with pytest.raises(DashboardError, match="at least"):
        dashboard.save_password(path, "short")
    dashboard.save_password(path, PASSWORD)
    stored = dashboard.load_password(path)
    assert PASSWORD not in stored
    assert check_password(PASSWORD, stored)
    assert not check_password("wrong", stored)
    assert not check_password("", "")
    assert not check_password("x", "scrypt:zz:zz")
    assert [item.name for item in path.parent.iterdir()] == [path.name]
    path.write_text("")
    assert dashboard.load_password(path) is None

    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    assert dashboard.password_path(None) == tmp_path / dashboard.PASSWORD_NAME


def test_page_loads_nothing_from_elsewhere():
    for path in WEB.iterdir():
        text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert not re.search(r"(https?:)?//[\w-]+\.\w", text), path.name
        for risky in ("innerHTML", "eval(", "document.write", "style=", "onclick="):
            assert risky not in text, (path.name, risky)


def test_page_and_script_agree_on_names():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    script = (WEB / "app.js").read_text(encoding="utf-8")
    assert set(re.findall(r'byId\("([\w-]+)"\)', script)) <= set(re.findall(r'id="([\w-]+)"', page))
