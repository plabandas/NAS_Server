# Hardware

## The original build

This is the hardware Plaban Das used. There is also a
[video of the setup](https://www.youtube.com/watch?v=I7mPZj1S_iA).

- Orange Pi Zero 2
- MicroSD card for the operating system
- 120 GB SSD in a USB enclosure for files
- Ethernet cable to the router
- 5 V 3 A power adapter

## Before you buy or build

**Choose the 1 GB board.** The Orange Pi Zero 2 is sold with 512 MB or 1 GB of memory, and
OpenMediaVault needs at least 1 GiB. This toolkit works without OpenMediaVault, so a 512 MB board
can still be a simple file server.

**Use a good 5 V 3 A USB-C power supply.** This is what Orange Pi specifies, and the SSD draws its
power through the board. If the drive disconnects while copying files, suspect the power supply
and the USB cable first.

**Do not pay extra for a very fast SSD or enclosure.** The board's USB ports are USB 2.0, which is
slower than its Gigabit Ethernet port and much slower than any SSD. USB is what limits the speed
of copying files.

**Keep files off the MicroSD card.** OpenMediaVault does not let you store shared files on the
system disk. Cards also wear out with constant writing, so OpenMediaVault recommends its flash
memory plugin for systems that run from one.

**Check that your USB enclosure passes on disk health.** Some do not, and then no software can
warn you that the drive is failing. After installing `smartmontools`, run:

```bash
sudo orangenas storage
```

If the enclosure is not recognised, set `smart_device_type = "sat"` in the
[configuration](cli.md#configuration) and try again.

**One drive is not a backup.** Keep a second copy of anything you cannot replace on another
device.

Sources: [Orange Pi Zero 2 specifications](http://www.orangepi.org/html/hardWare/computerAndMicrocontrollers/details/Orange-Pi-Zero-2.html),
[OpenMediaVault requirements](https://docs.openmediavault.org/en/stable/prerequisites.html).
