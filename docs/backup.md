# Back up and restore

`orangenas backup` copies the folders you choose to a second drive. Every copy looks like a full
copy, but files that did not change take no extra space. Your original files are only ever read.

> **Test this with a small folder first.** The automated tests cover it, but it has not been used
> on a physical NAS yet.

## What you need

- **A second drive.** A copy on the same drive does not help when that drive fails.
- **A Linux filesystem on it**, such as EXT4. exFAT and NTFS cannot keep Linux owners and
  permissions, so they are refused. Creating a filesystem erases a drive: move any files off it
  first.
- **Enough power.** A small board may not be able to power two drives. Use a powered USB hub or an
  enclosure with its own power supply.
- **rsync**: `sudo apt install rsync`

A drive that is always connected does not protect you from theft, fire or a power surge. For files
you cannot replace, also keep a copy somewhere else.

## Set it up

1. Connect the second drive and mount it in OpenMediaVault under **Storage > File Systems**. Find
   its path with `orangenas storage`.

2. Create a folder on it, once, while the drive is mounted. OrangeNAS never creates this folder
   for you, because it could end up on the system card.

   ```bash
   sudo mkdir /srv/dev-disk-by-uuid-99998888-7777-6666-5555-444433332222/backup
   ```

3. Add your folders to `/etc/orangenas/config.toml`. Choose a name for each one, such as `photos`:

   ```toml
   [storage]
   expected_mounts = ["/srv/dev-disk-by-uuid-0a1b2c3d-1111-2222-3333-444455556666"]

   [backup]
   destination = "/srv/dev-disk-by-uuid-99998888-7777-6666-5555-444433332222/backup"
   save_settings = true

   [backup.jobs.photos]
   source = "/srv/dev-disk-by-uuid-0a1b2c3d-1111-2222-3333-444455556666/photos"
   exclude = ["*.tmp"]
   ```

4. See what would be copied, and then copy it:

   ```bash
   sudo orangenas backup --dry-run
   sudo orangenas backup
   ```

5. Turn on the nightly backup:

   ```bash
   sudo systemctl enable --now orangenas-backup.timer
   ```

It runs at about 02:30, or soon after starting up if the NAS was off. To choose another time, run
`sudo systemctl edit orangenas-backup.timer` and enter:

```ini
[Timer]
OnCalendar=
OnCalendar=*-*-* 22:00:00
```

`orangenas status` shows when each backup last succeeded. `orangenas health` warns when the last
one failed or is more than a week old.

## Check your copies

```bash
sudo orangenas backup --list
sudo orangenas backup --verify
```

`--verify` reads the newest copy of each job again and compares every file with the checksum that
was recorded when it was copied. Do this about once a month. A large copy can take hours.

## Restore

A restore never overwrites anything. It always creates a new folder, next to the original unless
you choose another place:

```bash
sudo orangenas restore photos --dry-run
sudo orangenas restore photos
```

| To do this | Add |
|---|---|
| Restore an older copy | `--copy 2026-12-29T203000Z` (names come from `--list`) |
| Restore one file or folder | `--path 2024/holiday.jpg` |
| Choose the new folder | `--to /srv/dev-disk-by-uuid-.../restored` |

Look at the restored files, and then move them where you want them.

**Practise this once.** A backup that you have never restored from is only a hope.

## What is on the backup drive

```text
backup/orangenas/photos/2026-12-29T203000Z/
    data/               your files, in ordinary folders
    checksums.sha256    a checksum for each file
    manifest.json       when and from where the copy was made
```

The names are times in UTC. You do not need OrangeNAS to use a copy: open `data` on any Linux
computer. To check a copy by hand, run `sha256sum --check checksums.sha256` in its folder. On
Ubuntu 26.04, use `gnusha256sum` instead: its new `sha256sum` skips file names that contain a
backslash or a line break.

Only root can open the copies, because they may contain private files. They are **not encrypted**,
so anyone who takes the drive can read them.

## Deleting old copies

Nothing is deleted unless you ask for it. With `keep = 30`, each successful backup removes the
oldest copies of that job beyond 30. Only finished copies made by OrangeNAS are ever removed, and a
failed backup removes nothing.

## Settings of the NAS

With `save_settings = true`, a job called `settings` also copies the settings of OpenMediaVault,
Samba and OrangeNAS, as well as `/etc/fstab`, `/etc/hostname` and `/etc/hosts`.

These files contain passwords or their hashes, so keep the drive in a safe place. OpenMediaVault
has no regular way to load its settings file into a new installation. Use the copy as a reference
while you follow the [recovery guide](recovery.md).

## When a backup is refused

OrangeNAS stops before copying anything if:

- the backup folder does not exist, or is on the system card because its drive is not mounted
- the backup drive is read-only, or has a filesystem that cannot keep owners and permissions
- the folder to back up is missing or empty, or is on a different drive than last time
- the drive of the folder to back up is listed in `expected_mounts` and is not mounted
- the source and destination are inside each other, or on the same drive
- there is not enough free space, or another backup is running
- the clock of the NAS is behind the newest copy, because copies are sorted by date

If a backup is interrupted, the next one continues it. Unfinished copies never appear in `--list`.

## Limits

- Two partitions of one disk count as two drives here. Make sure that yours are really separate.
- Access control lists and extended attributes are not copied. Owners, groups, permissions, times
  and links are.
- Other filesystems that are mounted inside a source folder are not included. Add a job for each.
- A file that changes while it is being copied may be saved in a mixed state. Stop databases first,
  or back up their exports.
- Files are compared by size and by modification time in whole seconds. A file that changes twice
  within the same second, without changing size, can be missed until its next change.
