# Recover after a crash

Use this guide when the board no longer starts but the SSD still holds your files. For a new
system with an empty disk, use [openmediavault.md](openmediavault.md).

> **Your files are on the SSD. The operating system is on the MicroSD card.** A broken card or
> system does not mean your files are lost, as long as nobody erases the SSD.
>
> During recovery, never choose **Wipe**, **Create file system**, **Format** or **Initialize** for
> the SSD, on any computer. Windows may offer to format it because it cannot read EXT4. Click
> **Cancel**.

## 1. Find out what failed

1. Turn off the board and unplug the SSD. Leave it unplugged until step 4.
2. Start the board without it. If it starts now, suspect the SSD, its cable or the power supply.
3. Otherwise, try another power supply, then another MicroSD card with a new image.

If the board works with a new card, the old card or its system had failed. **Keep the old card.**
It may still be readable, and it holds your settings.

## 2. Save what you can from the old card

Put the old card in a computer running Linux and copy `/etc/openmediavault/config.xml` from it.
It lists your shared folders, users and SMB settings. Keep the copy private, because it can
contain passwords and other secrets.

OpenMediaVault has no regular way to restore this file onto a new installation. Use it for
reference while you enter the settings again.

## 3. Reinstall the system

Follow steps 1 to 7 of [openmediavault.md](openmediavault.md), **with the SSD still unplugged**,
and then return here. **Do not continue to step 8 of that guide, because it erases the disk.**

Your computer will warn that the SSH key has changed. That is expected after a reinstall. Remove
the old key, using your own address:

```bash
ssh-keygen -R 192.168.0.226
```

## 4. Check the SSD without changing it

If you have [installed OrangeNAS](installation.md) on the new system, `sudo orangenas recovery`
shows every drive, its filesystem and whether it is mounted. It only looks, and it warns you when a
drive probably holds files. Use it after connecting the SSD in the first step below.

1. Shut down the board, connect the SSD, and start it again.
2. List the disks:

   ```bash
   lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,UUID,MODEL,MOUNTPOINTS
   ```

3. Find the SSD by its model and size. A line with `ext4` under `FSTYPE` is your existing
   filesystem. Note its name and `UUID`.
4. Look at the files without writing to the disk. Replace `sdX1` with the name you found:

   ```bash
   sudo mkdir -p /mnt/check
   sudo mount -o ro,noload /dev/sdX1 /mnt/check
   ls -ln /mnt/check
   ```

   `noload` works only for EXT3 and EXT4. For other filesystems, use `-o ro`.

5. Open a few files to confirm that they are intact. If you have no other copy of anything
   irreplaceable, copy it to another computer **now**.
6. Unmount it:

   ```bash
   sudo umount /mnt/check
   ```

**If no filesystem appears, or mounting fails, stop.** Try another cable, enclosure or computer.
Do not run a repair tool on your only copy: make an image of the disk first, for example with
`ddrescue`, and work on the image. If the files matter and the disk makes unusual noises or keeps
disconnecting, ask a data recovery service.

## 5. Mount the existing filesystem in OpenMediaVault

1. Open **Storage > File Systems**.
2. Choose the option to **mount an existing** filesystem, not the one that creates a new one.
3. Select the filesystem with the UUID you noted.
4. Save, and click the tick mark to apply the change.

Use the web interface for this. Shared folders cannot use a filesystem that was mounted only from
the command line.

Check the result with `orangenas storage`. The filesystem should be mounted under
`/srv/dev-disk-by-uuid-...`, with about the used space you expect.

## 6. Create the users again

Linux records file owners as numbers. In the output of `ls -ln` from step 4, the third column is
the owner's number. If a new user has a different number from the old one, that user may not be
able to change existing files. You can correct access in the next step with **Permissions**.

## 7. Reconnect the shared folders

1. Open **Storage > Shared Folders** and create an entry for each old folder.
2. Select the existing filesystem, and set the **relative path** to the folder that is already
   there, with the same spelling and capital letters. A different path creates an empty folder.
3. Set **Permissions** for each user.
4. Under **Services > SMB/CIFS**, turn on the service and add the shares. Use the old share names
   so that your computers reconnect without changes.
5. Apply the changes.

## 8. Reconnect Tailscale

[Install Tailscale](tailscale.md) again and run `sudo tailscale up`. The NAS appears as a new
device with a new address. Remove the old entry from the
[Tailscale admin console](https://login.tailscale.com/admin/machines).

## 9. If the SSD is lost, restore a backup

Skip this step if your files are intact.

1. Connect the backup drive and mount it as in step 5.
2. [Install OrangeNAS](installation.md) and `rsync`.
3. Enter the same `[backup]` section as before in `/etc/orangenas/config.toml`. If you had turned on
   `save_settings`, your old file is on the backup drive: open `orangenas/settings`, then the newest
   date, then `data/etc/orangenas`.
4. List the copies, and restore them to the new drive:

   ```bash
   sudo orangenas backup --list
   sudo orangenas restore photos --to /srv/dev-disk-by-uuid-NEW-DRIVE/photos
   ```

The backup drive also works without OrangeNAS. The files are in ordinary folders; see
[what is on the backup drive](backup.md#what-is-on-the-backup-drive).

## 10. Check everything

- [ ] `sudo orangenas doctor` shows no failed checks.
- [ ] Every shared folder opens from another computer, and its files are there.
- [ ] You can create and delete a test file in each folder.
- [ ] Everything still works after a restart.
- [ ] You have a current backup on another device.

## Prepare before something breaks

Do this today, while everything works:

- [Back up](backup.md) your files and settings to a second drive.
- Keep another copy of files that you cannot replace in a different place.
- Save the output of `orangenas storage` somewhere else. It includes the drive's model and mount
  path, which contains its UUID.
- Write down your share names, user names, and the user numbers shown by `id USERNAME`.
- Keep a private copy of `/etc/openmediavault/config.xml` for reference.
- Keep a spare MicroSD card with a working image.

Sources: [OpenMediaVault filesystems](https://docs.openmediavault.org/en/stable/administration/storage/filesystems.html),
[OpenMediaVault FAQ](https://docs.openmediavault.org/en/stable/faq.html).
