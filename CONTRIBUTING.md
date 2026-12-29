# Contributing

Thank you for helping. These are useful even if you do not write code:

- **Test it on your hardware** with the [checklist](docs/hardware-testing.md) and report the result,
  including when everything works.
- **Tell us where a guide is wrong or unclear.**
- **Report a bug** with the output of `sudo orangenas report`. Read it before you post it.

For security problems, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Set up

You need Python 3.11 or newer:

```bash
git clone https://github.com/plabandas/NAS_Server.git
cd NAS_Server
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The tests also run on Windows, where you activate the environment with `.venv\Scripts\activate`.
Tests that need Linux, such as real copies with rsync, are skipped there. GitHub Actions runs all of
them.

You do not need a NAS. The tests use a folder of sample system files. They never touch a real
drive, and new tests must not either.

## Before you open a pull request

```bash
ruff check src tests
ruff format src tests
pytest
```

- Keep each pull request to one change, and explain why it is needed.
- Add a test that fails without your change.
- Update the guides and [CHANGELOG.md](CHANGELOG.md) if users will notice the change.
- Use only Python's standard library.
- Say so if you could not test something on real hardware.

## Rules that keep people's files safe

- Never format, partition, mount or repair a drive.
- Never overwrite or delete a user's files. The only thing that may be deleted is an old copy that
  OrangeNAS made itself, and only if the user set a limit.
- Never change OpenMediaVault's settings, the firewall or other services.
- Start programs through `Host.run` with a list of arguments, never through a shell.
- If something cannot be read, say so. Do not guess, and do not report it as OK.
- Never put real passwords, tokens, addresses or serial numbers in code, tests or issues.

## How the code is organised

| File in `src/orangenas` | Purpose |
|---|---|
| `host.py` | Reads system files and starts programs, so that tests can replace the system |
| `system.py`, `storage.py`, `network.py`, `services.py` | Collect information |
| `environment.py` | Checks whether the system is suitable |
| `monitoring.py` | Combines everything into a snapshot and finds problems |
| `config.py` | Reads and checks the configuration file |
| `state.py` | Remembers backups, alerts and events |
| `backup.py` | Backup, verification and restore |
| `recovery.py`, `diagnostics.py` | The `recovery`, `doctor` and `report` commands |
| `notifications.py` | Decides when to send an alert, and sends it |
| `dashboard.py`, `web/` | The web page |
| `cli.py`, `output.py` | Commands, and how results are written as text |

By contributing, you agree that your work is shared under the [MIT license](LICENSE).
