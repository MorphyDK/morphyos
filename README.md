# MorphyOS

**Your homelab as its own little computer, in the browser.**

[![Tests](https://github.com/MorphyDK/morphyos/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/MorphyDK/morphyos/actions/workflows/tests.yml)

<img src="docs/tour.webp" width="900" alt="A tour of the desktop: log in, open Plex, see the weather, and a whole year in a few seconds">

Your Proxmox machines are icons on a desktop. Click one to see how it is doing, update it, log in to it, or open its screen. It works on your computer and on your phone, and nothing is installed on the Proxmox host.

> [!NOTE]
> MorphyOS is on its way to version 1.0. It **only looks**, until you turn on more yourself.

**Contents:** [What you get](#what-you-get) · [Install](#install) · [Is it safe?](#is-it-safe) · [Good to know](#good-to-know) · [More pages](#more-pages)

## What you get

| | |
|---|---|
| **Machines** | Processor, memory, disk, address and last backup, straight from Proxmox |
| **Updates** | One machine or all of them, with live progress. Plex waits while somebody watches |
| **Terminal** | Simple words like `status`, and real `ssh` to your own machines |
| **Screens** | The desktop of Windows or Ubuntu in a window, with keyboard and mouse |
| **Backups** | What is safe and what is not, also from Proxmox Backup Server |
| **Around it** | NAS drives, a UPS, Pi-hole, who is watching Plex, the weather, and your own services |
| **History** | What stopped, when it came back, power cuts and logins |
| **Your look** | A living landscape or your own picture, drag and drop, clear glass, real logos |

**The lighthouse tells you how it is going.** Warm white: all good. Orange: something to look at. Red: something is down. At sea, a light is off by day, but orange and red always burn.

| A real desktop in a window | On a phone |
|---|---|
| <img src="docs/screen.jpg" width="560" alt="The screen of a virtual machine in a window"> | <img src="docs/phone.jpg" width="190" alt="MorphyOS on a phone"> |

![An update from start to finish](docs/update.webp)

**The wallpaper is alive.** The light in the lighthouse turns, and the sun, the moon, the weather and the seasons follow your town. Wait long enough, and you may see a whale. It is drawn by your own graphics card, and one switch turns the movement off.

![The same wallpaper on a winter night, a spring evening, a summer day and in autumn](docs/landscape.jpg)

## Install

You need Proxmox, and about ten minutes.

1. **Create a container** in Proxmox: Debian 13, unprivileged, 1 core, 512 MB memory, 4 GB disk, a fixed IP address and Start at boot
2. **Open its Console**, log in as root and paste this line:

```bash
apt update && apt install -y curl && bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/setup.sh)"
```

3. **Choose a name and a password**
4. **Open `http://` and the address** of the container. The page helps your device to a secure connection
5. **Log in.** A short guide helps you connect Proxmox, and your machines come by themselves

Everything else is in the **MorphyOS menu** in the top left corner. New versions too: a dot shows when one is ready, and if it does not start, the one you had comes back by itself.

Locked out? Type `morphyos` in the container.

## Is it safe?

MorphyOS starts with a key that can only read. Everything more than that is **something you turn on yourself**, and each thing has its own key that can do that one job.

| You turn on | What it adds | What it can do | What it can never do |
|---|---|---|---|
| **Proxmox** | A token in Proxmox | Read | Change anything. A token with more rights is refused |
| **Updates** | A small script and a key on each machine you choose | Install updates, restart, and clean up old packages, **when you press the button** | Run anything else, or work from another address |
| **Terminal key** | A key on each machine you choose | Log in as root, **after you type your own words** | Open without the words. They are saved nowhere |
| **Screens** | A second token in Proxmox | Show the screen of a machine, with keyboard and mouse | Start, stop or delete machines in Proxmox |
| **Plex** | A small script and a key on the Plex machine | Tell what is playing | Anything else |

- **Nothing on the Proxmox host.** The scripts refuse to run there
- **Your password again** before connections are changed, and before a terminal, a screen or a backup is opened
- **Messages on your phone** (you turn it on) go through ntfy. They say what is wrong, never a password or a key, and nothing can be sent back
- **Where you are logged in:** see your devices, and log a lost phone out
- **Two-factor login:** a code from an app on your phone, besides the password. Turn it on under **Name and password**
- **Only https**, and five wrong passwords lock the login. The history tells you if somebody tried
- **Easy to remove:** press **Stop updating**, and MorphyOS cleans up on the machine by itself
- **Tested by GitHub** before you can get a new version: it installs MorphyOS on an empty computer, logs in and tries to break in. The green mark at the top shows how it went
- **You can check it all.** Every script is in [`machines/`](machines), and [docs/safety.md](docs/safety.md) shows each file, what it does and how to remove it by hand

> [!IMPORTANT]
> **Keep MorphyOS at home.** Don't open it to the internet. It holds keys to your machines. Away from home, use a VPN such as WireGuard.

## Good to know

- **Update MorphyOS** is not the same as **Updates for your machines**. The first one is the desktop itself, the second one is Debian and Ubuntu on your machines
- **A new machine next year?** Paste the same line on it. It is under **Updates for your machines**, then **Set up more machines**
- **Nothing shows while you type** your terminal key words. That is how SSH hides a secret. A green light shows that your typing arrives
- **An open screen** is like sitting in front of the machine. Lock Windows or Ubuntu when you are done
- **Switched off on purpose?** Turn off **Start at boot** in Proxmox, and MorphyOS does not warn you about it
- **Just looking?** Open `app/web/index.html` from a copy of this repository. It is a preview with made-up data

## More pages

- [**The guide**](docs/guide.md): the terminal, the desktop, your own look, and backup of MorphyOS
- [**Safety**](docs/safety.md): everything it puts on your machines, how it protects your keys, and how to remove it
- [**The plan**](docs/roadmap.md): what may come next. Ideas are welcome

| Folder or file | What it is |
|---|---|
| `app/` | The program. `app/web/` is the desktop in the browser |
| `machines/` | The three small scripts for your other machines |
| `docs/` | These pages and pictures |
| `tools/` | What the wallpapers and 3D pictures were made with. Never installed |
| `setup.sh`, `VERSION` | Install, update, and the version number |

## Made by

MorphyDK, together with Claude. [MIT license](LICENSE): use it, change it and share it, as long as the name stays. It comes without any warranty.

Parts made by others keep their own license: [xterm.js](https://github.com/xtermjs/xterm.js) (MIT) and [noVNC](https://github.com/novnc/noVNC) 1.7.0 (MPL 2.0, not changed, only packed into one file) in `app/web/lib/`, and the fonts Onest and JetBrains Mono in `app/web/fonts/`. Logos come from [dashboard-icons](https://github.com/homarr-labs/dashboard-icons) and are not a part of MorphyOS. It fetches the ones you use. Weather by [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), free for non-commercial use.

<sub>An independent community project, not affiliated with or endorsed by Proxmox Server Solutions GmbH, Synology Inc., Plex, Pi-hole, Microsoft, Canonical or anybody else whose product is mentioned here. All product names, logos and trademarks belong to their respective owners.</sub>

<p align="center"><b>If MorphyOS made your homelab a nicer place to be, a ⭐ on the repo is very welcome.</b></p>
