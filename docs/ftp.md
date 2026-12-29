# FTP (legacy)

> **FTP sends your user name, password and files unencrypted.** Anyone who can watch the network
> can read them. Use [SMB or SFTP](network-access.md) unless you have a device that supports only
> FTP, such as an older camera or scanner.

If you do need it:

- Create a separate user with access to one folder, and a password you use nowhere else.
- Use it only on your home network or through [Tailscale](tailscale.md), which encrypts the
  connection between your devices.
- Never forward port 21 from your router.

## Turn it on in OpenMediaVault

These steps come from the author's OMV 7 setup. We could not confirm that the plugin is available
for OMV 8. If it is missing from the list, use SFTP.

1. Open **System > Plugins**, search for `openmediavault-ftp`, and install it.
2. Open **Services > FTP > Settings**. Turn on the service and set the port and the maximum number
   of clients.
3. Open **Services > FTP > Shares** and add the shared folder.
4. Apply the changes.

## Connect

In a client such as FileZilla or WinSCP:

- **Protocol:** FTP
- **Host:** the address of the NAS, for example `192.168.0.226`
- **Port:** `21`
- **User name and password:** those of the separate user

`orangenas services` shows whether FTP is running. If you stop using it, turn it off.
