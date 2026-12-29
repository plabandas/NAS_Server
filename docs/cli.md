# Command reference

| Command | What it does |
|---|---|
| `orangenas status` | Shows an overview of the system, storage, network, services and backups |
| `orangenas health` | Lists problems, and what to do about them |
| `orangenas doctor` | Checks everything, including the setup, and gives advice |
| `orangenas storage` | Shows disks, filesystems, free space and SMART disk health |
| `orangenas temperature` | Shows temperature sensors |
| `orangenas network` | Shows link state and speed, MAC address, IP addresses and gateway |
| `orangenas services` | Shows OpenMediaVault, its web interface, SMB, SSH, Tailscale and FTP |
| `orangenas backup` | Backs up the configured folders, or lists and checks the copies |
| `orangenas restore` | Copies files from a backup into a new folder |
| `orangenas recovery` | After a crash, shows which drives, filesystems and shared folders are still there |
| `orangenas logs` | Shows recent backups, checks and problems |
| `orangenas report` | Prints a report without private details, to share when you ask for help |
| `orangenas dashboard` | Shows the NAS in a web page |
| `orangenas monitor` | Checks once and sends alerts; the timer uses this |
| `orangenas notify` | Sends a test alert |
| `orangenas environment` | Shows whether this system suits OrangeNAS and OpenMediaVault |
| `orangenas config` | Checks the configuration file and shows the settings in use |
| `orangenas version` | Shows the installed version |

## What the commands can change

No command changes system settings, OpenMediaVault, or your existing files. These are the only ones
that write anything:

| Command | Writes |
|---|---|
| `backup` | New copies in the backup folder. It deletes its own old copies only if you set `keep`. |
| `restore` | One new folder |
| `dashboard --set-password` | The password, as a hash |
| `backup`, `restore`, `monitor` | Their own records in `/var/lib/orangenas` and `/run/orangenas` |

`monitor`, `notify` and `backup` contact the internet only if you turned on
[alerts](notifications.md). No other command does.

## Options

| Option | Meaning |
|---|---|
| `--json` | Print JSON for use in scripts |
| `--config FILE` | Use this configuration file |
| `--help` | Show help |

Put options after the command: `orangenas status --json`.

Some commands have more:

| Command | Option | Meaning |
|---|---|---|
| `backup` | `JOB ...` | Only these jobs |
| | `--dry-run` | Show what would be copied |
| | `--list` | List the finished copies |
| | `--verify` | Check the newest copy against its checksums |
| `restore` | `JOB` | The job to restore (required) |
| | `--copy NAME` | An older copy; the default is the newest |
| | `--path PATH` | Only this file or folder |
| | `--to FOLDER` | A new folder to restore into |
| | `--dry-run` | Show what would be restored |
| | `--yes` | Do not ask for confirmation |
| `logs` | `--limit N` | How many events to show; the default is 20 |
| `dashboard` | `--set-password` | Choose the password |

Set the `NO_COLOR` environment variable to turn off colours. Colours are never used when the
output goes to a file or another program.

## When to use sudo

| Command | Why it needs `sudo` |
|---|---|
| `health`, `doctor`, `storage`, `report` | To read disk health. Without `sudo`, they check everything else and say what is missing. |
| `backup`, `restore` | To read and keep the files of every user |
| `recovery` | To read OpenMediaVault's list of shared folders |
| `logs` | To see what the timers did, because the events can name private files |
| `monitor`, `notify` | To read disk health and the file with your passwords |

Never run `dashboard` with `sudo`, except to set the password. Use
[its service](dashboard.md) instead.

Disk health is read with `smartctl`. A disk that is asleep is not woken.

## Health

`orangenas health` ends with one of these levels:

| Level | Meaning |
|---|---|
| OK | No problems in anything that could be checked |
| WARNING | Something needs attention soon |
| CRITICAL | Something needs attention now |
| UNKNOWN | No problem was found, but essential information could not be read |

Always read the "Not checked" list. It tells you what the result does not cover.

`doctor` includes everything in `health`, and also looks at the setup: Python, tools, versions, the
configuration, the backup drive, the router and alerts.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Everything is fine |
| 1 | Warnings (`health`, `doctor`, `environment`, `recovery`) |
| 2 | Critical problems, or the action failed |
| 3 | The information could not be read |
| 64 | The command was typed incorrectly |
| 69 | This is not a Linux system |
| 78 | The configuration file has errors, or a needed section is missing |

`status` exits with 0 even when it reports problems. Use `health` in scripts:

```bash
if ! sudo orangenas health; then
    echo "The NAS needs attention"
fi
```

## JSON

```bash
orangenas storage --json
```

Every document has the same outer structure, and the contents of `data` depend on the command:

```json
{
  "schema_version": 1,
  "command": "storage",
  "generated_at": "2026-12-29T09:20:00+00:00",
  "data": {}
}
```

`null` means that a value was not available. `schema_version` will increase if an existing field
is renamed or removed. Sizes are in bytes and temperatures in degrees Celsius.

The output can include your host name, IP and MAC addresses, and disk UUIDs. To share something
publicly, use `orangenas report`, which replaces them. Disk serial numbers are never included.

## Configuration

Most commands work without a configuration file. To change the settings, edit the file made by the
installer or copy [config.example.toml](../config/config.example.toml), which explains each one.
The first of these that exists is used:

1. the file given with `--config`
2. the file named in the `ORANGENAS_CONFIG` environment variable
3. `~/.config/orangenas/config.toml`
4. `/etc/orangenas/config.toml`

With `sudo`, `~` usually means root's home folder. Use `/etc/orangenas/config.toml` if you run
commands both ways, and always for the timers and the dashboard.

A typical file:

```toml
[storage]
expected_mounts = ["/srv/dev-disk-by-uuid-0a1b2c3d-1111-2222-3333-444455556666"]

[services]
required = ["openmediavault", "smb", "ssh"]
```

If the file contains a mistake, commands that use it stop and list every problem, so a typing
error cannot silently turn off a check. Only `doctor` and `report` continue, and include the
mistake in their result.
