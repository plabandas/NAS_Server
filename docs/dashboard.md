# Dashboard

A web page with the health, storage, network, services and backups of your NAS, and charts of its
processor and memory use. It only shows information and has no buttons that change anything.

![The dashboard, with a health summary, charts, storage, backups and services](images/dashboard-sample.png)

*This picture shows sample data from the automated tests, not a real NAS.*

## Open it from your computer

By default, only the NAS itself can open the page, so other devices need an SSH tunnel. This is the
safest choice: SSH encrypts the connection, and nothing new is opened to your network.

1. [Install OrangeNAS](installation.md) and start the dashboard on the NAS:

   ```bash
   sudo systemctl enable --now orangenas-dashboard
   ```

2. On your computer, open a tunnel. Use your own user name and address:

   ```bash
   ssh -L 8480:127.0.0.1:8480 USER@192.168.0.226
   ```

3. Leave that window open and go to <http://127.0.0.1:8480>.

## Open it from a phone or other devices

This opens the page to other devices, so it needs a password.

1. Choose a password of at least 10 characters. Do not reuse one from somewhere else:

   ```bash
   sudo orangenas dashboard --set-password
   ```

2. In `/etc/orangenas/config.toml`, enter the address of the NAS. It must be one that the NAS
   already has:

   ```toml
   [dashboard]
   listen = "192.168.0.226"
   ```

3. Restart the dashboard:

   ```bash
   sudo systemctl restart orangenas-dashboard
   ```

4. Open `http://192.168.0.226:8480`. The user name is `orangenas`.

Reserve this address for the NAS in your router. If the address changes, the dashboard cannot start.

**The page uses plain HTTP.** On your home network, another device could read the password while it
is being sent. To avoid that, enter the NAS's [Tailscale](tailscale.md) address instead, such as
`100.101.102.103`. Tailscale encrypts the connection, and the page also works away from home.

Public addresses and `0.0.0.0` are refused. Never forward this port on your router.

If OpenMediaVault's firewall is on, you must allow the port there yourself. OrangeNAS does not
change firewall rules.

## Settings

| Setting in `[dashboard]` | Default | Meaning |
|---|---|---|
| `listen` | `"127.0.0.1"` | The address of the NAS that the page uses |
| `port` | `8480` | OpenMediaVault uses 80 and 443, so there is no conflict |
| `refresh_seconds` | `10` | How often an open page asks for new values |

## Good to know

- **It rests when nobody is looking.** Values are read only when a visible page asks for them.
- **The charts start when you open the page.** Nothing is recorded in the background, which spares
  the system card. The line has a gap for any time when the page was not visible.
- **Disk health comes from the scheduled check**, because reading it needs root and the dashboard
  has no such rights. Turn the check on with
  `sudo systemctl enable --now orangenas-monitor.timer`.
- **It runs as a temporary user without rights**, and refuses to run as root.
- The page loads nothing from the internet.

## If it does not open

```bash
systemctl status orangenas-dashboard
sudo journalctl --unit orangenas-dashboard --lines 20
```

| Message | What to do |
|---|---|
| `a password is needed before the dashboard can use ...` | Set a password, as described above. |
| `cannot use ... port 8480: Cannot assign requested address` | The NAS does not have the address in `listen`. Check it with `orangenas network`. |
| `cannot use ... port 8480: Address already in use` | Choose another `port`. |
| `Unknown host name` in the browser | Without a password, open the page as `127.0.0.1` or `localhost`. |
