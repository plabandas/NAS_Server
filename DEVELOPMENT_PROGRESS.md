# Development progress

Last updated: 29 December 2026. Branch: `dev/orangenas-toolkit`.

## Status

| Phase | Status |
|---|---|
| 1. Repository audit and corrected guides | Done |
| 2. Python package, command, environment check and health monitoring | Done |
| 3. Installer, uninstaller, `doctor` and `report` | Done |
| 4. Backup, restore and recovery check | Done |
| 5. Web dashboard | Done |
| 6. Alerts and scheduled checks | Done; no message has been sent through a real Telegram or mail account |
| 7. Tests, continuous integration and security review | Done, except that the new workflow job has not run yet |
| 8. Final documentation, measurements and release | Documentation done; measurements and release wait for a real board |

**Nothing has been run on the Orange Pi yet.**

## Test results

Run on Windows 11 on 29 December 2026:

| Check | Result |
|---|---|
| Tests on Python 3.12 and 3.13 | 289 passed, 41 skipped on each |
| The same tests in a POSIX environment (MSYS2), with the real `rsync` and `sh` | 320 passed, 11 skipped |
| `ruff check`, `ruff format` and `shellcheck` | No problems |
| 35 safety rules broken on purpose, one at a time | The tests noticed all 35 |
| Dashboard in Microsoft Edge: light, dark, and 390 pixels wide | Checked by eye, with sample data |
| Links between documents | No problems |

Not tested here:

- **The systemd units, and drives that are really mounted.** The `system` job in the
  [workflow](.github/workflows/tests.yml) covers both on a temporary Linux system. It runs with the
  next push.
- **File permissions of the backups and records.** These tests need Linux and run in the same place.
- **Anything on real hardware.** See the [checklist](docs/hardware-testing.md).

## Security review

The code was reviewed for each of these on 29 December 2026:

| Risk | Protection |
|---|---|
| A backup fills the system card because its drive is missing | The real mount is looked up in the kernel's table. The folder is never created. |
| An empty or wrong source pushes out good copies | Empty sources and a changed source drive are refused. Old copies are removed only after success. |
| A wrong clock makes the newest copy look like the oldest | Found in this review. A backup is refused if the clock is behind the newest copy. |
| A restore overwrites files | It only works with a folder that does not exist yet. |
| Commands are injected through settings or file names | No shell is used, options end with `--`, and settings are checked. |
| The dashboard is exposed by mistake | It listens locally, needs a password for the network, and refuses public addresses and root. |
| Passwords or tokens leak | They are never in the configuration, in messages or in logs. Their file must be private. |
| A page or a disk name runs code in the browser | Text is never treated as HTML, and a strict content policy is sent. |
| A user blocks backups by holding the lock | Found in this review. The lock file is now private. |

Accepted for now, and documented: the dashboard uses plain HTTP, and backups are not encrypted.

## Open questions

- The sample data was written by hand to match the tools' documented output. Real output from
  `lsblk`, `smartctl` and the board's temperature sensors may differ.
- It is not confirmed whether the FTP plugin is available for OpenMediaVault 8.
- It is not confirmed whether the current Armbian Debian 13 image starts on this board.

## Next step

1. Push, and fix anything that GitHub Actions finds on Linux.
2. Run the [hardware checklist](docs/hardware-testing.md) on the Orange Pi, and measure speed and
   memory use.
3. Follow the [release checklist](docs/releasing.md).

## Decisions

- **MIT license**, approved by the author on 29 December 2026.
- **Python 3.11 or newer.** It includes a TOML reader, so nothing else has to be installed.
  Debian 12 and 13 both have it. Debian 11 does not, and no longer receives updates.
- **One module reads the system.** Everything goes through `host.py`, so tests need no hardware
  and there is one place to review for safety.
- **`health` can answer "unknown".** If essential information cannot be read, it does not say "ok".
- **Mistyped commands exit with 64, not 2.** In `health`, 2 means critical, and scripts need to
  tell the two apart.
- **Backups are ordinary folders with hard links**, not a special format, so that they can be read
  without this tool.
- **Old copies are kept unless the user sets a limit.**
- **The dashboard uses Python's own web server and no JavaScript libraries.** There is nothing to
  update or download, and it works without internet.
- **The installer turns nothing on.** Each timer and service is a separate choice.
- **The original notes are kept in `docs/legacy`**, moved with Git so that their history remains.
