# Command reference

Every command only reads information. None of them change your system, your disks or
OpenMediaVault.

| Command | What it shows |
|---|---|
| `orangenas status` | An overview of the system, storage, network and services |
| `orangenas health` | Problems, and what to do about them |
| `orangenas storage` | Disks, filesystems, free space and SMART disk health |
| `orangenas temperature` | Temperature sensors |
| `orangenas network` | Link state and speed, MAC address, IP addresses and gateway |
| `orangenas services` | OpenMediaVault, its web interface, SMB, SSH, Tailscale and FTP |
| `orangenas environment` | Whether this system suits OrangeNAS and OpenMediaVault |
| `orangenas config` | The settings in use, after checking the configuration file |
| `orangenas version` | The installed version |

## Options

| Option | Meaning |
|---|---|
| `--json` | Print JSON for use in scripts |
| `--config FILE` | Use this configuration file |
| `--help` | Show help |

Put options after the command: `orangenas status --json`.

Set the `NO_COLOR` environment variable to turn off colours. Colours are never used when the
output goes to a file or another program.

## When to use sudo

Only disk health needs it, so use `sudo orangenas health` and `sudo orangenas storage`. Without
it, `health` still checks everything else and lists disk health under "Not checked".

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

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Everything is fine |
| 1 | Warnings (`health`, `environment`) |
| 2 | Critical problems (`health`, `environment`) |
| 3 | The information could not be read |
| 64 | The command was typed incorrectly |
| 69 | This is not a Linux system |
| 78 | The configuration file has errors |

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

The output can include your host name, IP and MAC addresses, and disk UUIDs. Remove anything
private before you post it publicly. Disk serial numbers are never included.

## Configuration

The toolkit works without a configuration file. To change its settings, copy
[config.example.toml](../config/config.example.toml), which explains each one. The first of these
that exists is used:

1. the file given with `--config`
2. the file named in the `ORANGENAS_CONFIG` environment variable
3. `~/.config/orangenas/config.toml`
4. `/etc/orangenas/config.toml`

With `sudo`, `~` usually means root's home folder. Use `/etc/orangenas/config.toml` if you run
commands both ways.

A typical file:

```toml
[storage]
expected_mounts = ["/srv/dev-disk-by-uuid-0a1b2c3d-1111-2222-3333-444455556666"]

[services]
required = ["openmediavault", "smb", "ssh"]
```

If the file contains a mistake, commands that use it stop and list every problem, so a typing
error cannot silently turn off a check.
