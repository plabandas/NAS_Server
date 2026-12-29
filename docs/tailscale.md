# Reach your NAS from anywhere with Tailscale

Tailscale creates an encrypted private network between your own devices. You do not need to open
any ports on your router.

## Install it on the NAS

1. Create an account at [tailscale.com](https://tailscale.com/).
2. Add Tailscale's signed package repository. For **Debian 13**:

   ```bash
   sudo mkdir -p --mode=0755 /usr/share/keyrings
   curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
   curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list | sudo tee /etc/apt/sources.list.d/tailscale.list
   ```

   For **Debian 12**, replace `trixie` with `bookworm` in both addresses.

3. Install and connect:

   ```bash
   sudo apt-get update && sudo apt-get install tailscale
   sudo tailscale up
   ```

4. Open the link it prints, in a browser on any device, and approve the NAS.
5. Find the NAS's Tailscale address:

   ```bash
   tailscale ip -4
   ```

These are the [official instructions](https://pkgs.tailscale.com/stable/). Tailscale also offers
a one-line `install.sh` script that adds the same repository.

## Install it on your other devices

Install the app on [Windows or macOS](https://tailscale.com/download), or from the App Store or
Google Play. Sign in with the same account.

## Connect

Use the Tailscale address wherever you would use the local one. For example, if it is
`100.64.1.2`:

| To open | Use |
|---|---|
| The OpenMediaVault web interface | `http://100.64.1.2` |
| Files on Windows | `\\100.64.1.2\share_name` |
| Files on macOS, iPhone or iPad | `smb://100.64.1.2` |
| Files with SFTP | `100.64.1.2`, port `22` |

**This is not a public address.** Tailscale addresses are between `100.64.0.0` and
`100.127.255.255`, and work only for devices in your own Tailscale network. See
[Tailscale's explanation](https://tailscale.com/kb/1015/100.x-addresses).

## Good habits

- Turn on two-factor authentication for the account you sign in with. Anyone who gets into that
  account can reach your NAS.
- Remove lost or sold devices in the
  [admin console](https://login.tailscale.com/admin/machines).
- Tailscale asks devices to sign in again from time to time. Check the expiry date of the NAS in
  the admin console, so that it does not disconnect while you are away.

## If it does not work

1. Run `orangenas services`. Tailscale should be running and start at boot. If it is not:

   ```bash
   sudo systemctl enable --now tailscaled
   ```

2. Run `sudo tailscale status`. If it says you are logged out, run `sudo tailscale up` again.
3. Check in the admin console that both devices are online.
4. If the connection works but is slow, a firewall may be blocking a direct connection. Tailscale
   normally uses UDP port 41641. You do not need to open it on your router.
