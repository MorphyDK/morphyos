# MorphyOS

**Your homelab as its own little computer, in the browser.**

![The desktop](docs/desktop.jpg)

> [!NOTE]
> Version 0.1 is the first one that shows your real machines. It **only looks**. It can't start, stop, update or change anything.

## What it shows

- Every machine on your Proxmox host: processor, memory, disk, address and last backup
- Backups, also from Proxmox Backup Server
- Storage, Synology and other NAS boxes, and a UPS with a network card
- History: what stopped, when it came back, and power cuts
- A terminal with a fixed list of words. It is not a shell, so it can never do more than the windows

On a phone it becomes a home screen with full-screen pages.

## The lighthouse

The light in the lighthouse shows how your homelab is doing.

| Light | Meaning |
|---|---|
| Green | All good |
| Yellow | Something to look at |
| Red | Something is down |

A machine with **Start at boot** turned off in Proxmox counts as switched off on purpose.

![The lock screen](docs/lock.jpg)

## Storage

Every NAS is an icon on the desktop. Open it to see its drives, and click a drive for its health, model and temperature.

![The drives in a NAS](docs/storage.jpg)

## Install

MorphyOS needs its own small container on Proxmox. Nothing is installed on the Proxmox host itself.

1. Create a container in Proxmox: Debian 13, unprivileged, 1 core, 512 MB memory, 4 GB disk, a fixed IP address and Start at boot
2. Open the Console of the new container, log in as root and run:

```bash
apt update && apt install -y curl && bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/setup.sh)"
```

3. Choose a password and connect Proxmox. The setup shows every step
4. Open `http://` and the address of the container. The page helps your device to a secure connection

Later, type `morphyos` in the container to update it, or to connect the backup server, the UPS and a NAS. If an update does not start, the version you had comes back by itself.

## Safety

- The setup refuses a Proxmox or backup token that can do more than read
- The certificates of Proxmox and the backup server are remembered. If one changes, MorphyOS stops and tells you, before it sends the token
- Your password is only ever sent over https, and five wrong tries lock the login for a minute
- The web page has no address that changes a setting. Settings are made in the container
- It runs as its own user without root rights, and uses nothing but Python's standard library and openssl

## Just looking?

Open `index.html` from this repository in a browser. Then it is a preview with made-up data.

The three wallpapers are not photos. They are computed from scratch by `tools/wallpaper.c`: mountains, sea, reflections and northern lights. The drives are our own 3D models, made with Blender by `tools/drives.py`. The fonts are Onest and JetBrains Mono, see `fonts/LICENSE.txt`.

## The plan

1. **Look:** this version
2. **Act:** update and restart, always with a question first
3. **More:** who is watching Plex, two-factor login, messages on your phone
