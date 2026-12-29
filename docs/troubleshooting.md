# Troubleshooting

Start here:

```bash
sudo orangenas doctor
```

It checks the system, the configuration, the network, the backup drive and the alerts, and says
what to do about each problem. It never changes anything.

## Common situations

| What you see | What it usually means |
|---|---|
| **... is not mounted** | The drive was disconnected or did not start. Check its cable and power, then restart. Until it is back, do not copy files to that path, because they would fill the system card. |
| **The system card is mounted read-only** | Linux found errors on the card and stopped writing to it. Copy your settings off it now and prepare a new card. See [recovery.md](recovery.md). |
| **... reports that it is failing** | The drive expects to fail soon. Copy your files off it before doing anything else. |
| **smartctl does not recognise this USB enclosure** | Set `smart_device_type = "sat"` in the `[storage]` section. Some enclosures never pass on disk health. |
| **Disk health: not read by this command** | Use `sudo orangenas health`, or turn on `orangenas-monitor.timer`. |
| **The processor is at ... °C** | Improve the airflow or add a heatsink. |
| **Load has averaged ...** | Something is very busy. Look for it with `top`. |
| **No network interface has a usable address** | Check the cable, and that your router gives out addresses (DHCP). |
| **The configuration file has errors** | Every mistake is listed. Correct them and check again with `orangenas config`. |
| **another backup or restore is already running** | Wait for it. See what it is doing with `systemctl status orangenas-backup`. |

For the dashboard, alerts and backups, see their own pages: [dashboard](dashboard.md),
[alerts](notifications.md), [backups](backup.md).

## Look at what happened

```bash
sudo orangenas logs
sudo journalctl --unit 'orangenas-*' --since yesterday
systemctl list-timers 'orangenas-*'
```

`orangenas logs` keeps the last 500 backups, checks and problems. Backups that you start yourself
without `sudo` have their own list; use `orangenas logs` without `sudo` to see it.

## Ask for help

1. Create a report:

   ```bash
   sudo orangenas report > report.txt
   ```

2. **Read the file.** Host names, addresses, disk identifiers, labels, job names and folder paths
   are replaced with names such as `ADDRESS-1`, but check that nothing private is left. Nothing is
   sent anywhere by itself.
3. [Open an issue](https://github.com/plabandas/NAS_Server/issues/new/choose), describe what you
   expected and what happened, and attach the file.

Never post `secrets.toml`, `dashboard-password` or OpenMediaVault's `config.xml`.

For questions about OpenMediaVault itself, use the
[OpenMediaVault forum](https://forum.openmediavault.org/).
