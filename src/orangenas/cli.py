"""The ``orangenas`` command."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

from orangenas import __version__, backup, dashboard, notifications, output
from orangenas.config import Config, ConfigError, find_config, load_config
from orangenas.diagnostics import examine, redact
from orangenas.environment import check_environment
from orangenas.host import Host
from orangenas.monitoring import assess, find_missing_mounts, take_snapshot
from orangenas.network import read_network
from orangenas.recovery import assess_recovery
from orangenas.services import read_services
from orangenas.state import DISK_HEALTH, State, StateError, is_root
from orangenas.storage import read_storage
from orangenas.system import read_hostname, read_temperatures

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
  1   warnings (health, doctor, environment, recovery)
  2   critical problems, or the action failed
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
        self.config_error: ConfigError | None = None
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

    def complain(self, message: str, advice: str = "", details: Sequence[str] = ()) -> None:
        print(f"orangenas: {message}", file=sys.stderr)
        for line in [*details, *([advice] if advice else [])]:
            print(f"  {line}", file=sys.stderr)


# --- Commands that only read ------------------------------------------------------------------


def _version(context: Context) -> int:
    context.emit({"version": __version__}, [f"orangenas {__version__}"])
    return EXIT_OK


def _status(context: Context) -> int:
    snapshot = take_snapshot(context.host, context.config, State.locate())
    report = assess(snapshot, context.config)
    context.emit(
        {**asdict(snapshot), "health": asdict(report)},
        output.render_status(snapshot, report, context.style),
    )
    return EXIT_OK


def _health(context: Context) -> int:
    snapshot = take_snapshot(context.host, context.config, State.locate(), smart=True)
    report = assess(snapshot, context.config)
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


def _doctor(context: Context) -> int:
    report = examine(
        context.host, context.config, State.locate(), context.config_path, context.config_error
    )
    context.emit(asdict(report.diagnosis), output.render_diagnosis(report.diagnosis, context.style))
    return _LEVEL_EXIT[report.diagnosis.level]


def _report(context: Context) -> int:
    report = redact(
        examine(
            context.host, context.config, State.locate(), context.config_path, context.config_error
        ),
        context.config,
    )
    context.emit({"version": __version__, **asdict(report)}, output.render_report(report))
    return EXIT_OK


def _recovery(context: Context) -> int:
    report = assess_recovery(context.host)
    context.emit(asdict(report), output.render_recovery(report, context.style))
    return _LEVEL_EXIT[report.level]


def _logs(context: Context) -> int:
    events = State.locate().events()[-context.args.limit :]
    context.emit([asdict(event) for event in events], output.render_events(events, context.style))
    return EXIT_OK


def _config(context: Context) -> int:
    source = str(context.config_path) if context.config_path else None
    settings = context.config.as_dict()
    lines = [
        f"# Configuration file: {source or 'none, using the built-in defaults'}",
        *output.render_settings(settings),
    ]
    context.emit({"source": source, "settings": settings}, lines)
    return EXIT_OK


# --- Backup and restore -----------------------------------------------------------------------


def _chosen_jobs(context: Context) -> list[str] | None:
    configured = backup.job_names(context.config)
    if not configured:
        context.complain(
            "no backups are set up", "Add a [backup.jobs.NAME] section. See docs/backup.md."
        )
        return None
    unknown = [name for name in context.args.job if name not in configured]
    if unknown:
        context.complain(
            f"there is no backup job called {unknown[0]}",
            f"Configured jobs: {', '.join(configured)}.",
        )
        return None
    return context.args.job or configured


def _backup(context: Context) -> int:
    jobs = _chosen_jobs(context)
    if jobs is None:
        return EXIT_USAGE if context.args.job else EXIT_CONFIG
    if context.args.list:
        return _backup_list(context, jobs)
    if context.args.verify:
        return _backup_verify(context, jobs)

    dry_run = context.args.dry_run
    state = State.for_writing()
    results: list[backup.Result] = []
    failures: list[dict[str, Any]] = []
    with nullcontext() if dry_run else state.lock():
        for name in jobs:
            error: backup.BackupError | None = None
            try:
                results.append(
                    backup.run_backup(context.host, context.config, name, dry_run=dry_run)
                )
            except backup.BackupError as caught:
                error = caught
                failures.append({"job": name, **_describe(caught)})
                context.complain(f"backup of {name}: {caught.message}", caught.advice)
                for line in caught.details[:5]:
                    print(f"  {line}", file=sys.stderr)
            if not dry_run:
                backup.record_backup(state, context.host.now(), name, error)
                _announce_backup(context, state, name, error)
    context.emit(
        {"results": [asdict(result) for result in results], "failures": failures},
        [line for result in results for line in output.render_backup(result)],
    )
    return EXIT_CRITICAL if failures else EXIT_OK


def _describe(error: backup.BackupError) -> dict[str, Any]:
    return {"message": error.message, "advice": error.advice, "details": error.details}


def _announce_backup(
    context: Context, state: State, name: str, error: backup.BackupError | None
) -> None:
    try:
        notifications.notify_backup(
            context.host,
            context.config,
            context.config_path,
            state,
            read_hostname(context.host) or "NAS",
            name,
            error.message if error else None,
        )
    except notifications.NotificationError as problem:
        context.complain(f"the alert was not sent: {problem}")
        state.add_event(context.host.now(), "alert", "warning", f"Alert not sent: {problem}")


def _backup_list(context: Context, jobs: list[str]) -> int:
    try:
        folder = backup.check_destination(context.host, context.config)
    except backup.BackupError as error:
        context.complain(error.message, error.advice)
        return EXIT_CRITICAL
    copies = {name: backup.list_copies(folder, name) for name in jobs}
    data = {
        name: [{**asdict(copy), "path": str(copy.path)} for copy in found]
        for name, found in copies.items()
    }
    context.emit(data, output.render_copies(copies, context.style))
    return EXIT_OK


def _backup_verify(context: Context, jobs: list[str]) -> int:
    state = State.for_writing()
    results, failed = [], False
    for name in jobs:
        try:
            folder = backup.check_destination(context.host, context.config)
            result = backup.verify_copy(backup.find_copy(folder, name, None))
        except backup.BackupError as error:
            failed = True
            context.complain(f"checking {name}: {error.message}", error.advice)
            continue
        failed = failed or not result.ok
        results.append(result)
        state.add_event(
            context.host.now(),
            "verify",
            "ok" if result.ok else "critical",
            f"Copy {result.copy} of {name}: "
            + ("all files are intact" if result.ok else "some files are damaged or missing"),
            [*result.damaged, *result.missing],
        )
    context.emit(
        [asdict(result) for result in results],
        [line for result in results for line in output.render_verification(result, context.style)],
    )
    return EXIT_CRITICAL if failed else EXIT_OK


def _confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _restore(context: Context) -> int:
    args = context.args
    if not (args.dry_run or args.yes) and (args.json or not sys.stdin.isatty()):
        context.complain("cannot ask for confirmation here", "Add --yes or --dry-run.")
        return EXIT_USAGE
    options = {"copy_name": args.copy, "path": args.path, "to": args.to}
    state = State.for_writing()
    try:
        plan = backup.run_restore(context.host, context.config, args.job, dry_run=True, **options)
        if args.dry_run:
            context.emit(asdict(plan), output.render_restore(plan))
            return EXIT_OK
        if not args.yes:
            print("\n".join(output.render_restore(plan)))
            if not _confirm("Restore these files?"):
                print("Nothing was changed.")
                return EXIT_OK
        with state.lock():
            result = backup.run_restore(context.host, context.config, args.job, **options)
    except backup.BackupError as error:
        context.complain(error.message, error.advice, error.details[:5])
        return EXIT_CRITICAL
    state.add_event(context.host.now(), "restore", "ok", f"Restored {args.job} to {result.target}")
    context.emit(asdict(result), output.render_restore(result))
    return EXIT_OK


# --- Scheduled checks, alerts and dashboard ---------------------------------------------------


def _monitor(context: Context) -> int:
    host, config, state = context.host, context.config, State.for_writing()
    snapshot = take_snapshot(host, config, state, smart=True)
    report = assess(snapshot, config)
    previous = state.read(DISK_HEALTH).get("disks") or {}
    disks = {}
    for disk in snapshot.storage.disks:
        if disk.smart:
            asleep = disk.smart.status == "standby" and disk.device in previous
            disks[disk.device] = previous[disk.device] if asleep else asdict(disk.smart)
    state.write(DISK_HEALTH, {"checked": int(host.now()), "disks": disks})
    try:
        sent = notifications.check_and_notify(
            host, config, context.config_path, state, report, snapshot.system.hostname or "NAS"
        )
    except notifications.NotificationError as error:
        context.complain(f"the alert was not sent: {error}")
        return EXIT_CRITICAL
    context.emit(
        {"level": report.level, "problems": len(report.problems), "sent": sent},
        [f"Health: {report.level}, {len(report.problems)} problems, {sent} alerts sent"],
    )
    return EXIT_OK


def _notify(context: Context) -> int:
    name = read_hostname(context.host) or "NAS"
    try:
        notifications.send(
            context.host,
            context.config,
            context.config_path,
            f"{name}: test message",
            "Alerts from OrangeNAS are working.",
        )
    except notifications.NotificationError as error:
        context.complain(str(error), "See docs/notifications.md.")
        return EXIT_CRITICAL
    context.emit({"sent": True}, ["Test message sent."])
    return EXIT_OK


def _set_password(path: Path, context: Context) -> int:
    if not sys.stdin.isatty():
        context.complain("the password must be typed in a terminal")
        return EXIT_USAGE
    password = getpass.getpass("New dashboard password: ")
    if password != getpass.getpass("Type it again: "):
        context.complain("the passwords are different; nothing was changed")
        return EXIT_CRITICAL
    dashboard.save_password(path, password)
    print(f"Password saved. The user name is {dashboard.USER_NAME}.")
    print("If the dashboard is running: sudo systemctl restart orangenas-dashboard")
    return EXIT_OK


def _dashboard(context: Context) -> int:
    path = dashboard.password_path(context.config_path)
    try:
        if context.args.set_password:
            return _set_password(path, context)
        if is_root():
            context.complain("the dashboard does not run as root", dashboard.SERVICE_ADVICE)
            return EXIT_USAGE
        server = dashboard.create_server(
            context.host, context.config, State.locate(), dashboard.load_password(path)
        )
    except dashboard.DashboardError as error:
        context.complain(str(error))
        return EXIT_CRITICAL
    settings = context.config.dashboard
    shown = f"[{settings.listen}]" if ":" in settings.listen else settings.listen
    print(f"Dashboard: http://{shown}:{settings.port}  (stop with Ctrl+C)", flush=True)
    with server:
        server.serve_forever()
    return EXIT_OK


# --- Command line -----------------------------------------------------------------------------


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise ValueError
    return value


def _backup_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("job", nargs="*", metavar="JOB", help="only these jobs (default: all)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true", help="show what would be copied")
    action.add_argument("--list", action="store_true", help="list the finished copies")
    action.add_argument(
        "--verify", action="store_true", help="check the newest copy against its checksums"
    )


def _restore_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("job", metavar="JOB", help="the backup job to restore")
    parser.add_argument("--copy", metavar="NAME", help="which copy (default: the newest)")
    parser.add_argument("--path", metavar="PATH", help="only this file or folder in the copy")
    parser.add_argument("--to", metavar="FOLDER", help="a new folder to restore into")
    parser.add_argument("--dry-run", action="store_true", help="show what would be restored")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")


def _logs_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--limit", type=_positive, default=20, metavar="N", help="how many events (default: 20)"
    )


def _dashboard_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--set-password", action="store_true", help="choose the login password")


_COMMANDS: dict[str, tuple[Callable[[Context], int], str]] = {
    "status": (_status, "overview of the system, storage, network, services and backups"),
    "health": (_health, "list problems and what to do about them"),
    "doctor": (_doctor, "check everything, including the setup, and give advice"),
    "storage": (_storage, "disks, filesystems and disk health"),
    "temperature": (_temperature, "temperature sensors"),
    "network": (_network, "network interfaces and addresses"),
    "services": (_services, "state of OpenMediaVault, SMB, SSH, Tailscale and FTP"),
    "backup": (_backup, "back up the configured folders, or list and check the copies"),
    "restore": (_restore, "copy files from a backup into a new folder"),
    "recovery": (_recovery, "after a crash: see which drives and files are still there"),
    "logs": (_logs, "recent backups, checks and problems"),
    "report": (_report, "a report without private details, to share when asking for help"),
    "dashboard": (_dashboard, "show the NAS in a web page"),
    "monitor": (_monitor, "check once and send alerts (used by the timer)"),
    "notify": (_notify, "send a test alert"),
    "environment": (_environment, "check that this system suits OrangeNAS and OpenMediaVault"),
    "config": (_config, "check the configuration file and show the settings in use"),
    "version": (_version, "print the version"),
}
_ARGUMENTS: dict[str, Callable[[argparse.ArgumentParser], None]] = {
    "backup": _backup_arguments,
    "restore": _restore_arguments,
    "logs": _logs_arguments,
    "dashboard": _dashboard_arguments,
}
_WITHOUT_CONFIG = {"version", "environment", "recovery", "logs"}
_REPORTS_CONFIG_ERRORS = {"doctor", "report"}
_ANY_PLATFORM = {"version", "config"}


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print JSON for use in scripts")
    common.add_argument("--config", metavar="FILE", help="use this configuration file")

    parser = _Parser(
        prog="orangenas",
        description="Look after a small Debian or OpenMediaVault NAS. No command changes your "
        "system settings, and none of them delete or overwrite your files.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"orangenas {__version__}")
    commands = parser.add_subparsers(
        dest="command", metavar="COMMAND", required=True, parser_class=_Parser
    )
    for name, (_, description) in _COMMANDS.items():
        command = commands.add_parser(
            name,
            parents=[common],
            help=description,
            description=description[0].upper() + description[1:] + ".",
        )
        if name in _ARGUMENTS:
            _ARGUMENTS[name](command)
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
            if args.command not in _REPORTS_CONFIG_ERRORS:
                context.complain(f"problem with configuration file {error.path}")
                for problem in error.problems:
                    print(f"  - {problem}", file=sys.stderr)
                return EXIT_CONFIG
            context.config_error = error
    handler, _ = _COMMANDS[args.command]
    try:
        return handler(context)
    except StateError as error:
        context.complain(str(error))
        return EXIT_CRITICAL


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
