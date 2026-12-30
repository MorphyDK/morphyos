# MorphyOS

**Your homelab as its own little computer, in the browser.**

![The desktop](docs/desktop.jpg)

> [!NOTE]
> MorphyOS is on its way to version 1.0. It **only looks**, until you turn on updates for a machine or log in to it yourself.

## What it shows

- Every machine on your Proxmox host: processor, memory, disk, address and last backup
- Backups, also from Proxmox Backup Server
- Storage, Synology and other NAS boxes, and a UPS with a network card
- Who is watching Plex, what they watch and how much is left
- The Plex box comes alive when somebody watches: straight from the server at home, by satellite away from home. Animations can be turned off in Settings
- History: what stopped, when it came back, and power cuts
- A terminal with simple words, and real ssh to your own machines

On a phone it becomes a home screen with full-screen pages:

<img src="docs/phone.jpg" width="260" alt="MorphyOS on a phone">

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

3. Choose a name and a password
4. Open `http://` and the address of the container. The page helps your device to a secure connection
5. Log in and connect Proxmox. MorphyOS shows every step, and your machines come by themselves

Everything else is in the **MorphyOS menu** in the top left corner:

- **Connections:** Proxmox Host, Proxmox Backup Server, a UPS and NAS boxes via SNMP, and Plex
- **Services:** your own icons, such as a router, a website or a program in Docker. MorphyOS can tell you if one stops answering
- **Updates for your machines:** how many are waiting, update one or all, and restart. You turn it on yourself, with one line that is the same for every Debian or Ubuntu machine. Plex waits while somebody watches
- **Terminal:** `status`, `update plex` and more. Type `ssh plex` and you are logged in to the machine, right there in the window
- **Update MorphyOS:** a dot shows when a new version is ready. If it does not start, the version you had comes back by itself

![Services](docs/services.jpg)

Locked out? Type `morphyos` in the container. The same choices are there too.

## Safety

- It refuses a Proxmox or backup token that can do more than read
- For Plex, MorphyOS gets a key that can run one small script and nothing else (`plex.sh`). Whatever it asks for, the answer is what is playing. The token of Plex never leaves its own machine
- The certificates of Proxmox and the backup server are remembered. If one changes, MorphyOS stops and tells you, before it sends the token
- Your password is only ever sent over https, and five wrong tries lock the login for a minute
- The web page can change the settings of MorphyOS itself. Connections, setting up updates and opening a terminal also ask for your password again
- **The terminal** runs the ordinary `ssh`. The machine itself asks who you are, and MorphyOS never saves or logs what you type. It only opens to machines that Proxmox knows, never to the Proxmox host, and every login is in the history. The optional terminal key is locked with your own words, which are asked for every time (`shell.sh`)
- Tokens and SNMP communities can be written, but never read back
- For updates, a machine gets one script that knows six words: hello, check, count, run, reboot and selfupdate (`update.sh`). The key can run that script and nothing else, only from the address of MorphyOS. The Proxmox host is refused
- An update of MorphyOS itself always comes from this repository, and is done by a separate part of the system
- It runs as its own user without root rights, and uses nothing but Python's standard library, openssl and ssh. The terminal window is [xterm.js](https://github.com/xtermjs/xterm.js), see `lib/LICENSE.txt`

## Just looking?

Open `index.html` from this repository in a browser. Then it is a preview with made-up data.

The three wallpapers are not photos. They are computed from scratch by `tools/wallpaper.c`: mountains, sea, reflections and northern lights. The drives, the chips, the lightning bolt, the safe, the server, the satellite and the house are our own 3D models, made with Blender by `tools/drives.py` and `tools/parts.py`. The fonts are Onest and JetBrains Mono, see `fonts/LICENSE.txt`.

## The plan

1. **More:** two-factor login, Pi-hole, messages on your phone, more than one Proxmox host
2. **1.0:** when it has run well at home for a while

## Made by

MorphyDK, together with Claude.
