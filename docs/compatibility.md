# Compatibility

Checked against the linked pages on 29 December 2026.

## Which versions go together

Each OpenMediaVault (OMV) release is built for one Debian release. They cannot be mixed.

| Debian | Debian security updates until | OMV | OMV status | Use it for |
|---|---|---|---|---|
| 13 "trixie" | 9 August 2028, then long-term support until 30 June 2030 | 8 | Current | New installations |
| 12 "bookworm" | 30 June 2028 (long-term support) | 7 | Ended June 2026 | Existing systems, while you plan a move |
| 11 "bullseye" | Ended 31 August 2026 | 6 | Ended July 2024 | Nothing; replace it |

OMV 8 runs only on 64-bit systems: `arm64` or `amd64`. The Orange Pi Zero 2 has a 64-bit
processor, but it also needs a 64-bit image. `orangenas environment` checks both.

Sources: [OMV releases](https://docs.openmediavault.org/en/stable/releases.html),
[OMV requirements](https://docs.openmediavault.org/en/stable/prerequisites.html),
[OMV 8 architectures](https://www.cnx-software.com/2025/12/26/openmediavault-8-omv8-synchrony-released-for-64-bit-x86-amd64-and-arm-arm64-platforms-only/),
[Debian releases](https://www.debian.org/releases/),
[Debian 11 end of life](https://www.debian.org/News/2026/20260831).

## Which installation script

The [installation script](https://github.com/OpenMediaVault-Plugin-Developers/installScript)
from the OMV plugin developers comes in one file per release:

| File | Installs | Accepts | Maintained |
|---|---|---|---|
| `install` | OMV 8 | Debian 13 on arm64 or amd64; it stops on anything else | Yes |
| `installOld7` | OMV 7 on Debian 12, or OMV 6 on Debian 11 | arm64, armhf, amd64, i386 | No, "provided as-is" |

## What has been tested

| Setup | OMV guide | OrangeNAS toolkit |
|---|---|---|
| Orange Pi Zero 2 (1 GB), vendor Debian 12 image, OMV 7 | Used by the author | Not tested yet |
| Orange Pi Zero 2, Armbian Debian 13, OMV 8 | Not tested yet | Not tested yet |
| Virtual machine (amd64), Debian 12 or 13, without OMV | Not tested yet | Works |
| Other boards and PCs | Not tested yet | Not tested yet |

In the virtual machines, the toolkit was installed, used for backups, restores, checks and the
dashboard, restarted and removed. Disk health and temperature could not be tested there, because a
virtual machine has neither. If you run it on real hardware, please report the result using
[hardware-testing.md](hardware-testing.md).

## Requirements of the toolkit

- Linux with Python 3.11 or newer (included in Debian 12 and 13). No other Python packages.
- `lsblk`, `ip` and `systemctl`, which are part of a normal Debian installation.
- Optional: `smartmontools` for disk health, and `rsync` for backups.

It does not need OpenMediaVault. If OMV is installed, the toolkit reads its version and service
status, and never changes its settings.
