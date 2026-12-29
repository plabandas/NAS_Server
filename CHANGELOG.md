# Changelog

This project uses [semantic versioning](https://semver.org/). Nothing has been released yet.

## Unreleased

### Added

- The `orangenas` command, with `status`, `health`, `storage`, `temperature`, `network`,
  `services`, `environment`, `config` and `version`. Every command only reads information and can
  print JSON.
- An optional configuration file for limits, required services and drives that must be mounted.
- Automated tests, and a GitHub Actions workflow that runs them.
- Separate guides for installation, recovery, network access, Tailscale, FTP, hardware and
  compatibility.
- A security policy, an audit of the original guide, and a checklist for testing on real hardware.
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
