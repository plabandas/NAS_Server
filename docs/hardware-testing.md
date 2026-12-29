# Hardware test checklist

The automated tests use sample data, so a run on a real board is the only way to know that the
toolkit works there. Do the parts you have time for, and use files you can afford to lose for the
backup tests.

Please [open a hardware report](https://github.com/plabandas/NAS_Server/issues/new/choose) with your
results. `sudo orangenas report` prints most of the details and hides names and addresses, but read
it before you post it.

## System under test

- Board and memory size:
- System image and version:
- OpenMediaVault version, if installed:
- SSD and USB enclosure model:
- OrangeNAS version (`orangenas version`) and commit (`git rev-parse --short HEAD`):

## Commands

- [ ] `orangenas environment` names the right board, Debian version and OMV version.
- [ ] `orangenas status` finishes without an error.
- [ ] Memory agrees with `free -m`, within a few percent.
- [ ] Used space agrees with `df -h`.
- [ ] Uptime agrees with `uptime`.
- [ ] `orangenas temperature` shows a believable processor temperature.
- [ ] `orangenas network` shows the right address and link speed.
- [ ] `orangenas services` agrees with `systemctl status smbd ssh tailscaled`.
- [ ] `sudo orangenas storage` shows disk health for the SSD, or explains why it cannot.
- [ ] `sudo orangenas doctor` gives advice that makes sense.
- [ ] `sudo orangenas recovery` lists every drive and every shared folder.
- [ ] `sudo orangenas report` contains nothing private.
- [ ] Each command above also works with `--json`.

## Installer

- [ ] `./scripts/install.sh --dry-run` changes nothing.
- [ ] `sudo ./scripts/install.sh` finishes, and OpenMediaVault still works afterwards.
- [ ] Running it again keeps the configuration.
- [ ] `sudo ./scripts/uninstall.sh` removes the program and leaves the backups.

## Backup and restore

You need a second drive with a Linux filesystem, and a folder with a few test files.

- [ ] `sudo orangenas backup --dry-run` lists the right files and writes nothing.
- [ ] `sudo orangenas backup`, then `--list` and `--verify`, finish without errors.
- [ ] After changing one file, a second backup copies only that file.
- [ ] `sudo orangenas restore JOB` creates a new folder, and its files are identical
      (`diff --recursive`).
- [ ] With the backup drive unmounted, a backup is refused and nothing is written to the card.
- [ ] `sudo systemctl start orangenas-backup.service` succeeds.

## Dashboard and alerts

- [ ] The dashboard opens through an SSH tunnel, and from a phone with a password.
- [ ] Its values agree with `orangenas status`.
- [ ] After `sudo systemctl start orangenas-monitor.service`, it shows disk health.
- [ ] `sudo orangenas notify` delivers a message, if you set up alerts.
- [ ] After a restart, the timers and the dashboard are running again.

## Missing drive

Do this only when nothing is using the drive. Shut the board down before you unplug or reconnect
the SSD.

- [ ] With the drive's path in `expected_mounts`, `orangenas health` does not report it.
- [ ] After shutting down, unplugging the SSD and starting again, `orangenas health` reports the
      missing mount as critical and exits with code 2 (`echo $?`).
- [ ] After shutting down and reconnecting it, the problem is gone.

## Unplugged network cable

You need a screen and keyboard, or a serial connection.

- [ ] With the cable unplugged, `orangenas network` still works and reports no speed.

## Speed and memory use

Install GNU time with `sudo apt install time`. Leave the board idle for five minutes, then run
this five times:

```bash
/usr/bin/time -v orangenas status > /dev/null
```

Record "Elapsed (wall clock) time" and "Maximum resident set size" from each run, and report the
middle value of each. `status` waits half a second on purpose, to measure processor use.

| Measurement | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Middle |
|---|---|---|---|---|---|---|
| Elapsed time | | | | | | |
| Maximum memory | | | | | | |

For the dashboard, open the page, wait a minute, and record the memory it uses:

```bash
systemctl show orangenas-dashboard --property MemoryCurrent
```

No performance figures are published yet, because none have been measured on the board.
