"""The ``orangenas`` command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

from orangenas import __version__, output
from orangenas.config import Config, ConfigError, find_config, load_config
from orangenas.environment import check_environment
from orangenas.host import Host
from orangenas.monitoring import assess, find_missing_mounts, take_snapshot
from orangenas.network import read_network
from orangenas.services import read_services
from orangenas.storage import read_storage
from orangenas.system import read_temperatures

JSON_SCHEMA_VERSION = 1

# 0-3 follow the convention used by monitoring plugins; the others come from sysexits.h.
EXIT_OK = 0
EXIT_WARNING = 1
EXIT_CRITICAL = 2
EXIT_UNKNOWN = 3
EXIT_USAGE = 64
EXIT_NOT_SUPPORTED = 69
EXIT_CONFIG = 78
_LEVEL_EXIT = {
    "ok": EXIT_OK,
    "warning": EXIT_WARNING,
    "critical": EXIT_CRITICAL,
    "failed": EXIT_CRITICAL,
    "unknown": EXIT_UNKNOWN,
}
_EPILOG = """\
exit codes:
  0   everything is fine
  1   warnings (health, environment)
  2   critical problems (health, environment)
  3   the information could not be read
  64  the command was typed incorrectly
  69  this is not a Linux system
  78  the configuration file has errors
"""


class _Parser(argparse.ArgumentParser):
    """argparse exits with 2 on bad usage, which here means "critical"; use 64 instead."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


class Context:
    def __init__(self, args: argparse.Namespace, host: Host) -> None:
        self.args = args
        self.host = host
        self.config_path: Path | None = None
        self.config = Config()
        self.style = output.Style(self._use_colour())

    def _use_colour(self) -> bool:
        return not self.args.json and "NO_COLOR" not in os.environ and sys.stdout.isatty()

    def load_config(self) -> None:
        self.config_path = find_config(self.args.config)
        self.config = load_config(self.config_path)

    def emit(self, data: Any, lines: Sequence[str]) -> None:
        if self.args.json:
            document = {
                "schema_version": JSON_SCHEMA_VERSION,
                "command": self.args.command,
                "generated_at": datetime.fromtimestamp(self.host.now(), UTC).isoformat(
                    timespec="seconds"
                ),
                "data": data,
            }
            print(json.dumps(document, indent=2, ensure_ascii=False))
        else:
            print("\n".join(lines))


def _version(context: Context) -> int:
    context.emit({"version": __version__}, [f"orangenas {__version__}"])
    return EXIT_OK


def _status(context: Context) -> int:
    snapshot = take_snapshot(context.host, context.config)
    report = assess(snapshot, context.config)
    context.emit(
        {**asdict(snapshot), "health": asdict(report)},
        output.render_status(snapshot, report, context.style),
    )
    return EXIT_OK


def _health(context: Context) -> int:
    report = assess(take_snapshot(context.host, context.config, smart=True), context.config)
    context.emit(asdict(report), output.render_health(report, context.style))
    return _LEVEL_EXIT[report.level]


def _storage(context: Context) -> int:
    settings = context.config.storage
    storage = read_storage(
        context.host, smart=settings.smart, smart_device_type=settings.smart_device_type
    )
    missing = find_missing_mounts(context.host, settings.expected_mounts)
    context.emit(
        {**asdict(storage), "missing_mounts": missing},
        output.render_storage(storage, missing, context.style),
    )
    return EXIT_UNKNOWN if storage.error else EXIT_OK


def _temperature(context: Context) -> int:
    temperatures = read_temperatures(context.host)
    context.emit(asdict(temperatures), output.render_temperature(temperatures))
    return EXIT_OK if temperatures.sensors else EXIT_UNKNOWN


def _network(context: Context) -> int:
    network = read_network(context.host)
    context.emit(asdict(network), output.render_network(network, context.style))
    return EXIT_UNKNOWN if network.error else EXIT_OK


def _services(context: Context) -> int:
    services = read_services(context.host, context.config.services.extra_units)
    context.emit(asdict(services), output.render_services(services))
    return EXIT_UNKNOWN if services.error else EXIT_OK


def _environment(context: Context) -> int:
    report = check_environment(context.host)
    context.emit(
        {"level": report.level, **asdict(report)},
        output.render_environment(report, context.style),
    )
    return _LEVEL_EXIT[report.level]


def _config(context: Context) -> int:
    source = str(context.config_path) if context.config_path else None
    settings = context.config.as_dict()
    lines = [f"Configuration file: {source or 'none, using the built-in defaults'}"]
    for section, values in settings.items():
        lines += ["", f"[{section}]"]
        # JSON and TOML write numbers, strings, booleans and flat lists the same way.
        lines += [f"{key} = {json.dumps(value)}" for key, value in values.items()]
    context.emit({"source": source, "settings": settings}, lines)
    return EXIT_OK


_COMMANDS: dict[str, tuple[Callable[[Context], int], str]] = {
    "status": (_status, "overview of the system, storage, network and services"),
    "health": (_health, "list problems and what to do about them"),
    "storage": (_storage, "disks, filesystems and disk health"),
    "temperature": (_temperature, "temperature sensors"),
    "network": (_network, "network interfaces and addresses"),
    "services": (_services, "state of OpenMediaVault, SMB, SSH, Tailscale and FTP"),
    "environment": (_environment, "check that this system suits OrangeNAS and OpenMediaVault"),
    "config": (_config, "check the configuration file and show the settings in use"),
    "version": (_version, "print the version"),
}
_WITHOUT_CONFIG = {"version", "environment"}
_ANY_PLATFORM = {"version", "config"}


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print JSON for use in scripts")
    common.add_argument("--config", metavar="FILE", help="use this configuration file")

    parser = _Parser(
        prog="orangenas",
        description="Check the health of a small Debian or OpenMediaVault NAS. "
        "Every command only reads information; none of them change the system.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"orangenas {__version__}")
    commands = parser.add_subparsers(
        dest="command", metavar="COMMAND", required=True, parser_class=_Parser
    )
    for name, (_, description) in _COMMANDS.items():
        commands.add_parser(
            name, parents=[common], help=description, description=description.capitalize() + "."
        )
    return parser


def main(argv: Sequence[str] | None = None, host: Host | None = None) -> int:
    """Run one command and return its exit code."""
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else EXIT_OK
    host = host or Host()
    if args.command not in _ANY_PLATFORM and not host.is_linux():
        print(
            "orangenas: this command reads Linux system files; run it on the NAS", file=sys.stderr
        )
        return EXIT_NOT_SUPPORTED

    context = Context(args, host)
    if args.command not in _WITHOUT_CONFIG:
        try:
            context.load_config()
        except ConfigError as error:
            print(f"orangenas: problem with configuration file {error.path}", file=sys.stderr)
            for problem in error.problems:
                print(f"  - {problem}", file=sys.stderr)
            return EXIT_CONFIG
    handler, _ = _COMMANDS[args.command]
    return handler(context)


def run() -> NoReturn:
    """Entry point for the installed command and the single-file build."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # "°" must not crash an ASCII-only terminal
    try:
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        # The reader went away, for example "orangenas status | head -1".
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = EXIT_OK
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)
