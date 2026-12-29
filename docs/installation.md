# Install OrangeNAS

These steps install the toolkit. To install OpenMediaVault itself, see
[openmediavault.md](openmediavault.md).

You need Debian 12 or newer. The toolkit needs no other Python packages.

## Try it without installing

```bash
sudo apt install git python3
git clone https://github.com/plabandas/NAS_Server.git
cd NAS_Server
PYTHONPATH=src python3 -m orangenas environment
PYTHONPATH=src python3 -m orangenas status
```

## Install

In the `NAS_Server` folder, look at the plan first:

```bash
./scripts/install.sh --dry-run
sudo ./scripts/install.sh
```

The installer checks the system, shows what it will do and asks before it changes anything. It adds:

| File | Purpose |
|---|---|
| `/usr/local/bin/orangenas` | The program, in one file |
| `/etc/orangenas/config.toml` | The configuration, only if you do not have one yet |
| `/etc/orangenas/dashboard-password` | Empty until you set a password for the dashboard |
| `/etc/systemd/system/orangenas-*` | Timers and services, which stay **off** until you turn them on |
| `/var/log/orangenas-install.log` | A log of what was installed |

It also creates a system user called `orangenas`, which runs the dashboard. This user cannot log in
and has no rights of its own.

It does not download anything, install packages, start services, open ports, or change
OpenMediaVault's settings.

These packages are optional. They are needed for backups and disk health:

```bash
sudo apt install rsync smartmontools
```

## Set it up

1. Find the path of your data drive:

   ```bash
   orangenas storage
   ```

2. Open the configuration and add the path to `expected_mounts`. This is the only way to be told
   when the drive disappears.

   ```bash
   sudo nano /etc/orangenas/config.toml
   ```

3. Check the file and the rest of the setup:

   ```bash
   orangenas config
   sudo orangenas doctor
   ```

Then turn on what you need:

| Feature | Command | Guide |
|---|---|---|
| Check the NAS every 15 minutes | `sudo systemctl enable --now orangenas-monitor.timer` | [Alerts](notifications.md) |
| Back up every night | `sudo systemctl enable --now orangenas-backup.timer` | [Backups](backup.md) |
| Dashboard | `sudo systemctl enable --now orangenas-dashboard` | [Dashboard](dashboard.md) |

## Update

```bash
cd NAS_Server
git pull
sudo ./scripts/install.sh
```

Your configuration stays as it is. If you use the dashboard, restart it afterwards with
`sudo systemctl restart orangenas-dashboard`.

An update replaces the files `orangenas-*.service` and `orangenas-*.timer`. Make your own changes to
them with `sudo systemctl edit`, which keeps them in a separate file.

## Uninstall

```bash
sudo ./scripts/uninstall.sh --dry-run
sudo ./scripts/uninstall.sh
```

This stops the services and removes the program and its system user. Add `--purge` to remove the
configuration, passwords and history as well. Your backups always stay on the backup drive.
