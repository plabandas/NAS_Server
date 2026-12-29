# Development progress

Last updated: 29 December 2026. Branch: `dev/orangenas-toolkit`.

## Status

| Phase | Status |
|---|---|
| 1. Repository audit and corrected guides | Done |
| 2. Python package, command, environment check and health monitoring | Done, but not yet run on the board |
| 3. Installer, uninstaller and `doctor` | Next |
| 4. Backup, restore and recovery check | Not started |
| 5. Web dashboard | Not started |
| 6. Notifications and scheduled checks | Not started |
| 7. Wider tests, continuous integration and security review | Started: tests and workflow exist for phase 2 |
| 8. Final documentation, measurements and release | Not started |

## Test results

Run on Windows 11 on 29 December 2026:

| Check | Result |
|---|---|
| Tests on Python 3.12 | 158 passed, 8 skipped |
| Tests on Python 3.13 | 158 passed, 8 skipped |
| `ruff check` and `ruff format` | No problems |
| Installing with `pip`, and the single-file build | Both start and return the right exit codes |
| Linux | Tested by GitHub Actions on every push; see the repository's **Actions** tab |
| Orange Pi Zero 2 | Not run |

The 8 skipped tests need Linux, because they run the real commands on the machine. GitHub Actions
runs them, and also tests Python 3.11, the version in Debian 12.

## Known problems and open questions

- The sample data was written by hand to match the tools' documented output. Real output from
  `lsblk`, `smartctl` and the board's temperature sensors may differ.
- "Last successful backup" is not shown yet, because it depends on phase 4.
- It is not confirmed whether the FTP plugin is available for OpenMediaVault 8.
- It is not confirmed whether the current Armbian Debian 13 image starts on this board.

## Next step

1. Fix anything GitHub Actions finds on Linux.
2. Run the [hardware checklist](docs/hardware-testing.md) on the Orange Pi.
3. Start phase 3: `scripts/install.sh` with a dry run and a log, `scripts/uninstall.sh`, and
   `orangenas doctor`, which will build on `environment`, `health` and `config`.

## Decisions

- **MIT license**, approved by the author on 29 December 2026.
- **Python 3.11 or newer.** It includes a TOML reader, so nothing else has to be installed.
  Debian 12 and 13 both have it. Debian 11 does not, and no longer receives updates.
- **One module touches the system.** Everything goes through `host.py`, so tests need no hardware
  and there is one place to review for safety.
- **`health` can answer "unknown".** If essential information cannot be read, it does not say "ok".
- **Mistyped commands exit with 64, not 2.** In `health`, 2 means critical, and scripts need to
  tell the two apart.
- **The original notes are kept in `docs/legacy`**, moved with Git so that their history remains.
