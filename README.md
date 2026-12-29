# OrangeNAS

[![Tests](https://github.com/plabandas/NAS_Server/actions/workflows/tests.yml/badge.svg)](https://github.com/plabandas/NAS_Server/actions/workflows/tests.yml)
![Python 3.11 or newer](https://img.shields.io/badge/python-3.11%2B-blue)
![Status: early development](https://img.shields.io/badge/status-early%20development-orange)

**Guides and a small health-check tool for a home NAS built on a low-cost board.**

This project began as Plaban Das's notes on turning an Orange Pi Zero 2 and a 120 GB SSD into a
file server with OpenMediaVault. It now has two parts:

- **Guides** for building the NAS, connecting to it, reaching it from anywhere, and recovering
  your files when the system card fails.
- **`orangenas`**, a command that shows how the NAS is doing and tells you what needs attention.
  It works alongside OpenMediaVault and never changes your system.

> **Early development.** The `orangenas` command passes its automated tests, which use sample
> data, but it has not been tested on a physical board yet. If you try it, please
> [tell us how it went](docs/hardware-testing.md).

## Find the right guide

| I want to... | Guide |
|---|---|
| Build a NAS from scratch | [Install OpenMediaVault](docs/openmediavault.md) |
| Get my files back after a crash | [Recovery](docs/recovery.md) |
| Open my files from Windows, Mac or a phone | [Connect to your files](docs/network-access.md) |
| Reach my NAS away from home | [Tailscale](docs/tailscale.md) |
| Choose hardware | [Hardware](docs/hardware.md) |
| Know which Debian and OpenMediaVault versions work together | [Compatibility](docs/compatibility.md) |
| Use FTP with an old device | [FTP (legacy)](docs/ftp.md) |

> **If your SSD already has files on it, start with the recovery guide.** The guide for a new NAS
> includes a step that erases the disk.

### Videos

| The finished server | The full setup |
|---|---|
| [![Video: the finished server in use](https://img.youtube.com/vi/G83z7NtUfuE/0.jpg)](https://www.youtube.com/watch?v=G83z7NtUfuE) | [![Video: the full server setup](https://img.youtube.com/vi/I7mPZj1S_iA/0.jpg)](https://www.youtube.com/watch?v=I7mPZj1S_iA) |

The videos are older than the guides. Where they differ, follow the guides.

## The `orangenas` command

### Quick start

You need Debian 12 or newer. Nothing is installed in this first step:

```bash
sudo apt install git python3
git clone https://github.com/plabandas/NAS_Server.git
cd NAS_Server
PYTHONPATH=src python3 -m orangenas status
```

[Installation](docs/installation.md) explains how to install, update and remove the `orangenas`
command.

### What it looks like

This output comes from the sample data in the automated tests, not from a real board:

```text
$ orangenas status
orangepi
  Hardware     OrangePi Zero2
  System       Debian GNU/Linux 12 (bookworm) - Orange Pi vendor image
  Kernel       6.1.31-sample (aarch64)
  Uptime       3 days, 4 hours
  Processor    25% used, 4 cores
  Load         0.42 0.31 0.25 (1, 5 and 15 minutes)
  Temperature  54.2 °C
  Memory       391 MiB of 977 MiB used (40%)
  Swap         49 MiB of 488 MiB used (10%)
...
```

If a drive disappears:

```text
$ orangenas health
Health: CRITICAL
  CRITICAL  /srv/gone is not mounted
            Check the drive's cable and power. Do not copy files to this path until it is back: they would fill the system card instead.
```

### Commands

| Command | What it shows |
|---|---|
| `orangenas status` | An overview of the system, storage, network and services |
| `orangenas health` | Problems, and what to do about them |
| `orangenas storage` | Disks, filesystems, free space and SMART disk health |
| `orangenas temperature` | Temperature sensors |
| `orangenas network` | Link state and speed, and IP addresses |
| `orangenas services` | OpenMediaVault, SMB, SSH, Tailscale and FTP |
| `orangenas environment` | Whether this system suits OrangeNAS and OpenMediaVault |
| `orangenas config` | The settings in use, after checking the configuration file |
| `orangenas version` | The installed version |

Add `--json` to any command to use the result in a script. Reading disk health needs `sudo`. The
[command reference](docs/cli.md) covers exit codes, JSON and configuration.

### Configuration

Configuration is optional, but one setting is worth adding. Tell `orangenas` where your data
drive should be, and it will report when the drive is missing:

```toml
[storage]
expected_mounts = ["/srv/dev-disk-by-uuid-0a1b2c3d-1111-2222-3333-444455556666"]
```

[config.example.toml](config/config.example.toml) explains every setting.

### How it works

```mermaid
flowchart LR
    subgraph NAS["Your NAS"]
        kernel["Linux kernel<br>/proc and /sys"]
        tools["Standard tools<br>lsblk, ip, systemctl, smartctl"]
        omv["OpenMediaVault<br>(optional)"]
    end
    host["host.py<br>the only code that<br>touches the system"]
    collect["system, storage,<br>network, services"]
    health["monitoring.py<br>compares with your limits"]
    out["Text or JSON"]

    kernel --> host
    tools --> host
    omv -. "version and status only" .-> host
    host --> collect --> health --> out
```

It is written in Python with no other packages to install. It runs only when you call it, and
nothing stays in the background.

## Compatibility

| Setup | OpenMediaVault guide | `orangenas` command |
|---|---|---|
| Orange Pi Zero 2 (1 GB), Debian 12, OpenMediaVault 7 | Used by the author | Not tested yet |
| Orange Pi Zero 2, Debian 13, OpenMediaVault 8 | Not tested yet | Not tested yet |
| Orange Pi Zero 2 (512 MB) | Too little memory for OpenMediaVault | Not tested yet |
| Other 64-bit ARM boards and PCs with Debian | Not tested yet | Not tested yet |

OpenMediaVault 7 stopped receiving updates in June 2026. See
[Compatibility](docs/compatibility.md) for dates and sources.

## Staying safe

- **Never open ports on your router for the NAS.** Use [Tailscale](docs/tailscale.md) instead.
- Change every default password on the first day, including the one for `root`.
- Keep a second copy of important files on another device. One SSD is not a backup.
- Read installation scripts before running them as an administrator.

[SECURITY.md](SECURITY.md) explains what the tool can access and how to report a problem.

## Known limitations

- It has not been tested on real hardware yet.
- It only runs when you call it. It does not send alerts.
- Some USB enclosures do not pass on disk health.
- It supports Debian only. It may work on related systems, but nobody has checked.

## Planned, not available yet

These come next, in this order. [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) has the details.

1. An installer, an uninstaller and a diagnostic command
2. Backup, restore and a read-only recovery check
3. A small web dashboard
4. Optional Telegram or email alerts

## Common questions

**Do I need OpenMediaVault?** No. The command works on plain Debian too.

**Will it change my settings or files?** No. Every command only reads information.

**Is my Tailscale address public?** No. It works only for devices in your own Tailscale network.

**Why does `health` list things under "Not checked"?** So that "OK" never hides something it could
not look at. Disk health, for example, needs `sudo`.

## Contributing

Reports from real boards are the most useful contribution right now. Follow the
[hardware test checklist](docs/hardware-testing.md) and open an issue with the result.

To work on the code, you need Python 3.11 or newer. The tests also run on Windows:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check src tests
ruff format src tests
```

On Windows, activate the environment with `.venv\Scripts\activate`.

## License

[MIT](LICENSE). You may use, change and share this project, including commercially, as long as you
keep the copyright notice.

OpenMediaVault, Debian, Tailscale and the other software mentioned in the guides have their own
licenses. None of their code is included here.

## Author

Created by **Plaban Das** ([@plabandas](https://github.com/plabandas)). The
[original notes](docs/legacy/README.md) are kept as part of the project's history.
