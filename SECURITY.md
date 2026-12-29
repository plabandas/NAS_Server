# Security

## Report a problem

Please do not describe a security problem in a public issue. On the repository's **Security** tab,
choose **Report a vulnerability**. If that button is missing, open an issue that says only that
you have a security report, and the maintainer will arrange a private way to send it.

Include the version (`orangenas version`), what you did, and what happened. This is a small
volunteer project, so there is no guaranteed response time. Only the latest version receives
fixes.

## What the `orangenas` command can do

- **It only reads.** It reads files under `/proc`, `/sys` and `/etc`, its own configuration file,
  and the output of `lsblk`, `ip`, `systemctl show`, `smartctl`, `dpkg` and `dpkg-query`. An
  automated test fails if a command runs any of these tools in another way.
- **It never uses the network.** Nothing is uploaded, and it opens no ports.
- **It does not use a shell.** Programs are started with fixed lists of arguments, from the
  system's own folders, with a time limit.
- **It works without root.** Only disk health needs `sudo`.
- **It does not touch OpenMediaVault's files.**

## What its output can reveal

The output can include your host name, IP and MAC addresses, disk models, UUIDs and mount paths.
Read it before you post it publicly. Disk serial numbers are left out.

## Configuration

The configuration file holds limits and paths. It has no passwords or keys, and no setting can run
a command. If you use the tool with `sudo`, keep `/etc/orangenas/config.toml` writable only by
root.

## Protect the NAS itself

- Change the default passwords for `root`, for the image's own user, and for the OpenMediaVault
  `admin` account.
- Do not forward any router ports to the NAS. Use [Tailscale](docs/tailscale.md).
- Turn off root login over SSH once you have another administrator account. The OpenMediaVault
  installation script turns it on.
- Use a separate user, without administrator rights, for file sharing.
- Leave FTP off unless a device needs it. It sends passwords unencrypted.
- Use a [Debian and OpenMediaVault version](docs/compatibility.md) that still receives updates.
