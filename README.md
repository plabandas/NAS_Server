# OrangeNAS

[![Tests](https://github.com/plabandas/NAS_Server/actions/workflows/tests.yml/badge.svg)](https://github.com/plabandas/NAS_Server/actions/workflows/tests.yml)
![Python 3.11 or newer](https://img.shields.io/badge/python-3.11%2B-blue)
![Status: early development](https://img.shields.io/badge/status-early%20development-orange)

**Watch, back up and recover a home NAS built on a low-cost board.**

This project began as Plaban Das's notes on turning an Orange Pi Zero 2 and a 120 GB SSD into a
file server with OpenMediaVault. It now has two parts:

- **Guides** for building the NAS, connecting to it, reaching it from anywhere, and recovering
  your files when the system card fails.
- **`orangenas`**, a small tool that works alongside OpenMediaVault. It tells you what needs
  attention, makes backups to a second drive, shows the NAS in a web page, and can send you
  alerts.

> **Early development.** The tool passes its automated tests, but nobody has tested it on a
> physical board yet. Try backups with a small folder first. If you run it, please
> [tell us how it went](docs/hardware-testing.md).

![The OrangeNAS dashboard](docs/images/dashboard-sample.png)

*The dashboard, showing sample data from the automated tests.*

## Find the right guide

| I want to... | Guide |
|---|---|
| Build a NAS from scratch | [Install OpenMediaVault](docs/openmediavault.md) |
| Get my files back after a crash | [Recovery](docs/recovery.md) |
| Open my files from Windows, Mac or a phone | [Connect to your files](docs/network-access.md) |
| Reach my NAS away from home | [Tailscale](docs/tailscale.md) |
| Back up my files to a second drive | [Backups](docs/backup.md) |
| See my NAS in a web page | [Dashboard](docs/dashboard.md) |
| Get a message when something goes wrong | [Alerts](docs/notifications.md) |
| Find out what is wrong | [Troubleshooting](docs/troubleshooting.md) |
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

If you like it, install it. The installer shows its plan and asks before it changes anything:

```bash
./scripts/install.sh --dry-run
sudo ./scripts/install.sh
sudo orangenas doctor
```

[Installation](docs/installation.md) lists every file it adds, and explains how to update and remove
it. Backups, regular checks and the dashboard stay off until you turn them on.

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

| Command | What it does |
|---|---|
| `orangenas status` | Shows an overview of the system, storage, network, services and backups |
| `orangenas health` | Lists problems, and what to do about them |
| `orangenas doctor` | Checks everything, including the setup, and gives advice |
| `orangenas storage` | Shows disks, free space and disk health |
| `orangenas temperature` | Shows temperature sensors |
| `orangenas network` | Shows link state and speed, and IP addresses |
| `orangenas services` | Shows OpenMediaVault, SMB, SSH, Tailscale and FTP |
| `orangenas backup` | Backs up your folders, or lists and checks the copies |
| `orangenas restore` | Copies files from a backup into a new folder |
| `orangenas recovery` | After a crash, shows which drives and files are still there |
| `orangenas logs` | Shows recent backups, checks and problems |
| `orangenas report` | Prints a report without private details, to share when you ask for help |
| `orangenas dashboard` | Shows the NAS in a web page |
| `orangenas monitor` | Checks once and sends alerts; the timer uses this |
| `orangenas notify` | Sends a test alert |
| `orangenas environment` | Shows whether this system suits OrangeNAS and OpenMediaVault |
| `orangenas config` | Checks the configuration file and shows the settings in use |
| `orangenas version` | Shows the installed version |

Add `--json` to use a result in a script. Some commands need `sudo`, for example to read disk
health. The [command reference](docs/cli.md) covers this, and also options, exit codes and JSON.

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
        sources["Linux kernel, lsblk, ip,<br>systemctl, smartctl"]
        data[("Data drive")]
        copies[("Backup drive")]
    end
    collect["Collect, and compare<br>with your limits"]
    backup["Backup<br>and restore"]
    cli["Command line<br>and JSON"]
    web["Dashboard<br>(read-only)"]
    alerts["Alerts<br>(optional)"]

    sources --> collect
    collect --> cli
    collect --> web
    collect --> alerts
    data -- "only read" --> backup
    backup -- "new copies" --> copies
```

It is written in Python with no other packages to install. Backups use `rsync`. Regular checks and
nightly backups use systemd timers, so nothing runs in between. Only the dashboard, if you turn it
on, stays in the background, and it reads values only while someone is looking at it.

[CONTRIBUTING.md](CONTRIBUTING.md#how-the-code-is-organised) describes the code.

## Compatibility

| Setup | OpenMediaVault guide | `orangenas` command |
|---|---|---|
| Orange Pi Zero 2 (1 GB), Debian 12, OpenMediaVault 7 | Used by the author | Not tested yet |
| Orange Pi Zero 2, Debian 13, OpenMediaVault 8 | Not tested yet | Not tested yet |
| Orange Pi Zero 2 (512 MB) | Too little memory for OpenMediaVault | Not tested yet |
| Virtual machine with Debian 12 or 13, without OpenMediaVault | Not tested yet | Works |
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

- It has not been tested on real hardware yet, so there are no speed or memory figures for a board.
- Backups do not include access control lists, and they are not encrypted.
- The dashboard uses plain HTTP. Use an SSH tunnel or Tailscale to protect the connection.
- A NAS without power or internet cannot send alerts.
- Some USB enclosures do not pass on disk health.
- It supports Debian only. The automated tests also run on Ubuntu, but it is not supported there.

[ROADMAP.md](ROADMAP.md) lists what is planned.

## Common questions

**Do I need OpenMediaVault?** No. The command works on plain Debian too.

**Will it change my settings or files?** No command changes system settings, OpenMediaVault or your
existing files. Backups go to the drive you choose, and a restore always creates a new folder.
Old backups are deleted only if you set a limit.

**Is a backup on the same SSD enough?** No. It is lost together with the SSD, so OrangeNAS refuses
to make one unless you allow it.

**Is my Tailscale address public?** No. It works only for devices in your own Tailscale network.

**Why does `health` list things under "Not checked"?** So that "OK" never hides something it could
not look at. Disk health, for example, needs `sudo`.

## Contributing

Reports from real boards are the most useful contribution right now. Follow the
[hardware test checklist](docs/hardware-testing.md) and open an issue with the result.
[CONTRIBUTING.md](CONTRIBUTING.md) explains how to work on the code and the guides.

## License

[MIT](LICENSE). You may use, change and share this project, including commercially, as long as you
keep the copyright notice.

OpenMediaVault, Debian, Tailscale and the other software mentioned in the guides have their own
licenses. None of their code is included here.

## Author

Created by **Plaban Das** ([@plabandas](https://github.com/plabandas)). The
[original notes](docs/legacy/README.md) are kept as part of the project's history.
