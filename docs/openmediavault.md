# Install OpenMediaVault on a new system

> **Is there already data on your SSD?** Stop here and use [recovery.md](recovery.md) instead.
> This guide ends by erasing a disk.

You need the hardware in [hardware.md](hardware.md), and a computer on the same network.

## 1. Choose a system image

| | Debian 13 with OMV 8 | Debian 12 with OMV 7 |
|---|---|---|
| Updates | Current | OMV 7 ended in June 2026 |
| Image | [Armbian for Orange Pi Zero 2](https://www.armbian.com/orange-pi-zero-2/), "Debian 13 Minimal" | `Orangepizero2_3.1.0_debian_bookworm_server_linux6.1.31.7z` from [Orange Pi's Debian folder](https://drive.google.com/drive/folders/1Xk7b1jOMg-rftowFLExynLg0CyuQ7kCM) |
| Used by the author | Not yet | Yes |

Choose Debian 13 for a new installation. Armbian's support for this board comes from the
community, and there is a report of newer images that did not start on it. Use a spare MicroSD
card, and keep any card that works until the new one has proved itself.

Orange Pi links to that Google Drive folder from its
[download page](http://www.orangepi.org/html/hardWare/computerAndMicrocontrollers/service-and-support/Orange-Pi-Zero-2.html).
Download system images only from the people who make them. An altered image would have full
control of your NAS.

Do not choose a desktop image. OpenMediaVault refuses to install on one.

## 2. Write the image to the MicroSD card

1. If the download page offers a checksum, compare it. On Windows, run
   `Get-FileHash .\image-file` in PowerShell.
2. Extract the image if [Rufus](https://rufus.ie/) cannot open it directly.
3. Open Rufus and select the MicroSD card. **Check the size and drive letter**, because Rufus
   erases whatever you select.
4. Choose the image and click **Start**.

## 3. Start the board

1. Leave the SSD unplugged for now.
2. Insert the card, connect the Ethernet cable, then connect the power.
3. Open your router's administration page and find the new device.
4. Reserve its address, so that it stays the same. Routers call this "DHCP reservation",
   "address reservation" or "IP & MAC binding".

## 4. Log in and change the passwords

Use the `ssh` command in Windows Terminal, macOS or Linux, or
[PuTTY from its authors' site](https://www.chiark.greenend.org.uk/~sgtatham/putty/).

```bash
ssh root@192.168.0.226
```

Replace the address with your own. The Orange Pi image uses the password `orangepi`. For Armbian,
follow the first-login instructions on its website.

**About the security message.** The first time you connect, SSH shows a fingerprint and asks
whether to trust it. That is normal for a system you have just installed. Once logged in, check
that it was the right one:

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

If SSH later warns that the key has **changed** and you have not reinstalled the system, do not
continue: something else may be answering at that address.

The default password is public knowledge, so change it now. If your image also has an `orangepi`
user, change that password too:

```bash
passwd
passwd orangepi
```

## 5. Update the system and check it

```bash
apt update
apt upgrade
```

Then [install OrangeNAS](installation.md) and let it check the system:

```bash
orangenas environment
```

## 6. Install OpenMediaVault

There are two ways:

- **Official steps.** Follow
  [Installation on Debian](https://docs.openmediavault.org/en/stable/installation/on_debian.html).
- **Installation script** from the plugin developers, as used in the original version of this
  guide.

The script does more than install packages. It:

- removes NetworkManager and sets up the network again, which can change the board's address
- allows `root` to log in over SSH
- restarts the board when it finishes

Download it, read it, then run it. For Debian 13:

```bash
wget -O omv-install https://github.com/OpenMediaVault-Plugin-Developers/installScript/raw/master/install
less omv-install
sudo bash omv-install
```

For Debian 12, use `installOld7` in place of `install` at the end of the address. Its authors no
longer maintain it. With either script, `-n` leaves the network alone and `-r` skips the restart.

## 7. Secure the web interface

1. Open `http://192.168.0.226` in a browser, using your own address.
2. Log in as `admin` with the password `openmediavault`.
3. Open the user menu at the top right and change the password straight away.
4. Create a personal account for administration and add it to the `_ssh` group, which
   OpenMediaVault requires for SSH access. Give it `sudo` rights if you will manage the system
   with it.
5. Check that the new account can log in over SSH. Then turn off root login under
   **Services > SSH**.

If you forget the web password, log in over SSH and run `omv-firstaid`.

## 8. Prepare a new, empty disk

> **This erases the disk permanently.** If there is any chance it holds files you want, go to
> [recovery.md](recovery.md).

1. Shut down the board, connect the SSD, and start it again.
2. Run `orangenas storage`. Find your SSD by its **model and size**, and check whether it already
   has filesystems on it. Names such as `/dev/sda` can change between restarts.
3. If it does have a filesystem and you are not certain what is on it, stop and look first.
4. In the web interface, open **Storage > Disks**, select that disk and click **Wipe**.
5. Open **Storage > File Systems**, create an **EXT4** filesystem on the disk, and mount it.
6. Click the tick mark to apply the changes.

## 9. Share a folder

1. Under **Users**, create a user for file sharing. Do not use your administrator account.
2. Under **Storage > Shared Folders**, create a folder on the new filesystem.
3. Select the folder, open **Permissions**, and give Read/Write only to the users who need it.
4. Under **Services > SMB/CIFS > Settings**, turn the service on.
5. Under **Services > SMB/CIFS > Shares**, add the folder. Leave **Public** set to **No**.
6. Apply the changes, then [connect from your devices](network-access.md).

## 10. Before you finish

- Add the drive to `expected_mounts` in the [configuration](cli.md#configuration), so that
  `orangenas health` reports it if it disappears.
- Write down the details listed in
  [Prepare before something breaks](recovery.md#prepare-before-something-breaks).
