# Security

## Report a problem

Please do not describe a security problem in a public issue. On the repository's **Security** tab,
choose **Report a vulnerability**. If that button is missing, open an issue that says only that
you have a security report, and the maintainer will arrange a private way to send it.

Include the version (`orangenas version`), what you did, and what happened. This is a small
volunteer project, so there is no guaranteed response time. Only the latest version receives
fixes.

## What OrangeNAS can do on your NAS

- **Most commands only read.** They read files under `/proc`, `/sys` and `/etc`, and the output of
  `lsblk`, `ip`, `systemctl show`, `smartctl`, `dpkg` and `dpkg-query`. An automated test fails if
  one of these commands runs a tool in another way or writes a record.
- **Backups never change the original files.** They write only to the folder you chose, and refuse
  a drive that is missing, read-only or unsuitable. A restore always creates a new folder.
- **It never formats, partitions, mounts or repairs a drive.**
- **It does not use a shell.** Programs are started with lists of arguments, from the system's own
  folders.
- **It does not change OpenMediaVault's files, the firewall or other services.**

## Network use

- **Alerts are off by default.** When you turn them on, OrangeNAS connects to Telegram or to your
  mail server, always encrypted and with the certificate checked.
- **Nothing else is sent anywhere.** There is no telemetry and no check for updates.
- **The dashboard is off by default.** Once started, only the NAS itself can open it until you
  choose an address, and it refuses to use a network address without a password. Public addresses
  and `0.0.0.0` are refused.

## The dashboard

- It has no function that changes anything, and refuses to run as root. Its service uses a
  separate user that has no rights and cannot log in.
- Only a salted scrypt hash of the password is stored. Wrong passwords are slowed down and logged.
- It sends strict security headers, loads nothing from other sites, and never treats names of
  disks or files as code. Without a password, it answers only to `localhost`, which stops other web
  pages from reaching it through DNS rebinding.
- **It uses plain HTTP.** Other devices on the same network could read the password. Use an SSH
  tunnel or a Tailscale address to prevent that; see [the guide](docs/dashboard.md).

## Where secrets are kept

| File | Contents | Protection |
|---|---|---|
| `/etc/orangenas/config.toml` | Limits and paths. It has no passwords, and no setting can run a command. | Writable only by root |
| `/etc/orangenas/secrets.toml` | Telegram token or mail password | You create it for root only; it is refused if others can read it |
| `/etc/orangenas/dashboard-password` | Hash of the dashboard password | Readable only by root |
| Backup drive | Copies of your files, and of system settings if you asked for them | Readable only by root, **not encrypted** |

## What the output can reveal

The output can include your host name, IP and MAC addresses, disk models, UUIDs and folder paths.
`orangenas report` replaces these with neutral names, except for disk models. Read it before you
post it. Disk serial numbers are never included.

## Protect the NAS itself

- Change the default passwords for `root`, for the image's own user, and for the OpenMediaVault
  `admin` account.
- Do not forward any router ports to the NAS. Use [Tailscale](docs/tailscale.md).
- Turn off root login over SSH once you have another administrator account. The OpenMediaVault
  installation script turns it on.
- Use a separate user, without administrator rights, for file sharing.
- Leave FTP off unless a device needs it. It sends passwords unencrypted.
- Use a [Debian and OpenMediaVault version](docs/compatibility.md) that still receives updates.
