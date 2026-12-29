# Audit of the original repository

This audit covers commit `dfb9593` (25 September 2026): `README.md` and two text files, with no
code. Line numbers refer to that version of `README.md`. Versions and support dates were checked
on 29 December 2026; [compatibility.md](compatibility.md) lists the sources.

## Problems that could lose data or stop the setup working

| # | Problem | Where | What changed |
|---|---|---|---|
| 1 | The crash-recovery step "Mount the Existing File System" linked to the section that starts by **wiping the disk**. Someone following the link during recovery could erase the files they were trying to save. | 378, 173–178 | [recovery.md](recovery.md) is now a separate guide. It never links to the steps for an empty disk, and it keeps the SSD unplugged until the system is ready. |
| 2 | The wipe steps had no warning and did not say how to identify the right disk. | 173–178 | The steps now apply only to an empty disk, and start by checking the model, size and contents. |
| 3 | Recovery created the shared folder **before** mounting the existing filesystem. | 364–384 | The order is now mount, check files, users, shared folders, SMB. |
| 4 | Recovery used the current `install` script on a Debian 12 image. That script now accepts only Debian 13 and stops with "Unsupported version", so **the documented recovery no longer works**. The "OR" command in the main guide has the same problem. | 148–151, 303, 342 | Each Debian release is paired with the script that supports it. |

## Security problems

| # | Problem | Where | What changed |
|---|---|---|---|
| 5 | The `root` account kept its published default password. The guide changed the web and `orangepi` passwords but never this one. | 126–127 | Changing it is now the first step after logging in. |
| 6 | Readers were told to "accept any security alerts" from SSH. | 124, 318 | The guide explains when the message is expected, how to compare the fingerprint, and when to stop. |
| 7 | Installation scripts were piped straight into a root shell. | 146, 150, 342, 440 | OpenMediaVault's script is downloaded and read first. Tailscale uses its signed package repository. |
| 8 | The guide did not say that the OpenMediaVault script replaces the network setup, allows root login over SSH, and restarts the board. | 139–155 | These effects are listed, with the options that avoid some of them. |
| 9 | FTP was presented without saying that it sends passwords and files unencrypted. | 250–291, 542–553 | FTP is described as a legacy option, with SFTP and SMB recommended. |
| 10 | The PuTTY link went to `putty.org`, which the PuTTY authors say is not theirs. | 83, 120, 314 | Links now go to the authors' own site. |
| 11 | The operating system image came from an unofficial site, although Orange Pi publishes a file with the same name. | 81, 91 | Links go to [Orange Pi's own folder](https://drive.google.com/drive/folders/1Xk7b1jOMg-rftowFLExynLg0CyuQ7kCM). |
| 12 | File sharing used the `orangepi` login, which may also have administrator rights. | 225–230 | The guide creates a separate user for file sharing. |

## Incorrect or outdated information

| # | Problem | Where | What changed |
|---|---|---|---|
| 13 | The introduction said OMV6, while the steps installed OMV 7 or later. | 3 | Versions are stated once, in [compatibility.md](compatibility.md). |
| 14 | OMV 6 ended in July 2024 and OMV 7 in June 2026. Debian 11 ended on 31 August 2026. | 80, 90, 146 | New installations are pointed to Debian 13 with OMV 8. |
| 15 | The Tailscale address was called a "Public IP". It is reachable only inside your own Tailscale network. | 509 | Corrected. The `orangenas network` command also labels these addresses. |
| 16 | The board's memory was not mentioned. The 512 MB model is below OpenMediaVault's 1 GiB minimum. | 68–77 | Added to [hardware.md](hardware.md). |
| 17 | The steps assumed an `orangepi` user, which exists only on the vendor's image. | 227 | Removed that assumption. |
| 18 | The links to `https://www.orangepi.org/` do not open, because the site does not accept HTTPS. | 80, 90 | Changed to the address that works. |
| 19 | "High speed" enclosures were recommended, but the board has only USB 2.0 ports. | 76 | Explained in [hardware.md](hardware.md). |

## Presentation

- The recovery section and both text files repeated the main guide, so corrections had to be
  made in up to three places. Each topic now has one page.
- The table of contents was longer than some of the sections it listed.
- Video thumbnails had no alternative text, and network paths were marked as `bash` code.
- The text files contained typing errors such as "Davian OS" and "Conform Password". They are
  kept unchanged in [legacy](legacy/README.md).
- There was no license, so nobody else had clear permission to reuse the work. It is now under
  the [MIT license](../LICENSE).

## Reported but not found

A broken Windows path, `d rive_name`, was reported. It is not in any file at this commit: every
occurrence is correctly written as `drive_name`.

## Still to be confirmed

- **The unofficial Debian 12 image.** It has the same name as Orange Pi's file, but the contents
  were not compared. If you built your NAS from the unofficial copy, compare the two files with
  `Get-FileHash` (Windows) or `sha256sum` (Linux).
- **The FTP plugin on OMV 8.** No official page confirming that `openmediavault-ftp` is available
  for OMV 8 was found.
- **Debian 13 on this board.** Armbian lists an image, but a search result described a forum user
  whose newer images stopped at "starting kernel". The forum page itself could not be opened.
