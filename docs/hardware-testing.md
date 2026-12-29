# Hardware test checklist

The automated tests use sample data, so a run on a real board is the only way to know that the
toolkit works there. Every command here only reads information.

Please copy this list into a GitHub issue with your results. Remove host names, addresses and
UUIDs that you do not want to publish.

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
- [ ] Each command also works with `--json`.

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

No performance figures are published yet, because none have been measured on the board.
