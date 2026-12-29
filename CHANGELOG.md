# Changelog

This project uses [semantic versioning](https://semver.org/). Nothing has been released yet.

## Unreleased

### Added

- The `orangenas` command. `status`, `health`, `storage`, `temperature`, `network`, `services` and
  `environment` show how the NAS is doing, as text or JSON.
- `backup` and `restore`: copies on a second drive that share unchanged files, with checksums, a
  preview, and checks that stop a backup from landing on the system card.
- `recovery`: a read-only look at drives and shared folders after a crash.
- `doctor`, `logs` and `report`: advice about the setup, recent events, and a report with private
  details removed.
- `dashboard`: a read-only web page with charts, for phones and computers, in light and dark.
- `monitor` and `notify`: a scheduled check, and optional alerts by Telegram or email.
- `scripts/install.sh` and `scripts/uninstall.sh`, both with a dry run, and systemd units that stay
  off until you turn them on.
- An optional configuration file, checked in full whenever it is used.
- Automated tests, including real copies with rsync, and a GitHub Actions workflow that installs
  and uses the tool on a temporary Linux system.
- Guides for installation, recovery, backups, the dashboard, alerts, troubleshooting, network
  access, Tailscale, FTP, hardware and compatibility.
- A security policy, contribution guide, code of conduct and roadmap, an audit of the original
  guide, and a checklist for testing on real hardware.
- The MIT license.

### Changed

- New installations are pointed to Debian 13 and OpenMediaVault 8, because OpenMediaVault 7 ended
  in June 2026.
- System images are downloaded from Orange Pi or Armbian instead of an unofficial copy.
- The original text notes moved to `docs/legacy`.

### Fixed

- The recovery guide no longer links to the steps that erase the disk, and it mounts the existing
  filesystem before creating shared folders.
- The recovery guide used an installation script that no longer accepts Debian 12.
- The guides no longer tell readers to accept every SSH warning, or to keep the default `root`
  password.
- Tailscale addresses are no longer described as public.
