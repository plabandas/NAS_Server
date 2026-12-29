# Connect to your files

These examples use the address `192.168.0.226` and a shared folder called `share_name`. Replace
both with your own. To find the address, run `orangenas network` on the NAS.

> **Never forward ports from your router to the NAS.** File sharing, FTP and the administration
> page are not safe on the public internet. To reach your files from elsewhere, use
> [Tailscale](tailscale.md).

## Keep the address the same

Reserve the address in your router ("DHCP reservation", "address reservation" or "IP & MAC
binding"). `orangenas network` shows the MAC address that the router asks for.

A reservation is easier to undo than a static address set on the NAS itself. If you do need a
static address and use OpenMediaVault, set it in the web interface under **Network >
Interfaces**, not by editing files. OpenMediaVault manages those files and will overwrite them.

## Connect with SMB

Log in with the file-sharing user you created on the NAS.

**Windows.** Enter this in the File Explorer address bar:

```text
\\192.168.0.226\share_name
```

To give it a drive letter, right-click **This PC**, choose **Map network drive**, and enter the
same path. You can also use Command Prompt:

```bat
net use Z: \\192.168.0.226\share_name /persistent:yes
```

**macOS.** In Finder, press **Command+K** and enter:

```text
smb://192.168.0.226/share_name
```

**iPhone and iPad.** In the Files app, open the **Browse** tab, tap **⋯**, choose **Connect to
Server**, and enter `smb://192.168.0.226`.

**Android.** Use a file manager that supports SMB. Add a network location with the address
`192.168.0.226`.

**Linux.** Enter `smb://192.168.0.226/share_name` in your file manager.

## Connect with SFTP

SFTP is encrypted and uses the SSH service that is already running, so it needs no extra setup on
the NAS. In FileZilla or WinSCP, choose **SFTP**, port `22`. On OpenMediaVault, the user must
belong to the `_ssh` group.

## If it does not work

| What you see | What to try |
|---|---|
| The address cannot be found | Run `orangenas network` on the NAS. Check that the state is `up` and the address is the one you expect. |
| The address works but there are no folders | Run `orangenas services` and check that SMB file sharing is running. |
| The password is refused | Use the file-sharing user, not `admin`. User names are case sensitive. |
| Windows says that multiple connections are not allowed | Windows still has a connection under another user name. Close it with `net use \\192.168.0.226\share_name /delete`. |
| You can open files but not save them | Give the user Read/Write under **Storage > Shared Folders > Permissions**. |
| Copying is slow | Run `orangenas network`. A speed of 100 Mb/s usually means a poor cable or an old switch. |
