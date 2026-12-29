# Install OrangeNAS

These steps install the toolkit. To install OpenMediaVault itself, see
[openmediavault.md](openmediavault.md).

You need Debian 12 or newer. The toolkit has no Python dependencies, starts no background
service, and does not change your system settings.

## Try it without installing

```bash
sudo apt install git python3
git clone https://github.com/plabandas/NAS_Server.git
cd NAS_Server
PYTHONPATH=src python3 -m orangenas environment
PYTHONPATH=src python3 -m orangenas status
```

## Install the command

This packs the toolkit into a single file and copies it to `/usr/local/bin`. Run it from the
`NAS_Server` folder:

```bash
python3 -m zipapp src --main orangenas.cli:run --python "/usr/bin/env python3" --output orangenas.pyz
sudo install -m 0755 orangenas.pyz /usr/local/bin/orangenas
orangenas status
```

To read disk health as well, install `smartmontools` and use `sudo`:

```bash
sudo apt install smartmontools
sudo orangenas health
```

## Add a configuration file

This is optional, but it is the only way to be told when your data drive disappears.

```bash
sudo mkdir -p /etc/orangenas
sudo cp config/config.example.toml /etc/orangenas/config.toml
sudo nano /etc/orangenas/config.toml
orangenas config
```

Run `orangenas storage` to see where your drive is mounted, and add that path to
`expected_mounts`. The last command above checks the file for mistakes.

## Update

```bash
cd NAS_Server
git pull
```

Then repeat [Install the command](#install-the-command).

## Uninstall

```bash
sudo rm /usr/local/bin/orangenas
```

If you created a configuration file and no longer want it, also remove `/etc/orangenas`. There is
nothing else to clean up.
