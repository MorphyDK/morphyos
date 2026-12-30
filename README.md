# MorphyOS

**Your homelab as its own little computer, in the browser.**

![The desktop](docs/desktop.jpg)

> [!NOTE]
> MorphyOS is on its way to version 1.0. It **only looks**, until you turn on updates for a machine, log in to it yourself, or open its screen.

## What it shows

- Every machine on your Proxmox host: processor, memory, disk, address and last backup
- Backups, also from Proxmox Backup Server
- Storage, Synology and other NAS boxes, and a UPS with a network card
- Pi-hole: queries, what is blocked, and how many are on the lists
- Who is watching Plex, what they watch and how much is left
- The Plex box comes alive when somebody watches: straight from the server at home, by satellite away from home. Animations can be turned off in Settings
- History: what stopped, when it came back, and power cuts
- A terminal with simple words, and real ssh to your own machines

On a phone it becomes a home screen with full-screen pages:

<img src="docs/phone.jpg" width="260" alt="MorphyOS on a phone">

A **red number** on an icon is updates that are waiting. A **yellow number with a play sign** on Plex is how many are watching.

The **bell** at the top shows what happened last. A blue dot means that there is something new. You can also pause the small messages there. History still remembers everything.

## The lighthouse

The light in the lighthouse shows how your homelab is doing.

| Light | Meaning |
|---|---|
| Green | All good |
| Yellow | Something to look at |
| Red | Something is down |

A machine with **Start at boot** turned off in Proxmox counts as switched off on purpose.

![The lock screen](docs/lock.jpg)

## Make it yours

Drag the icons and the boxes where you want them. MorphyOS shows where they land, moves what is in the way, and remembers it on all your computers. Drop an icon on another one, and they change places.

- **Right click on the desktop:** add a service, change the wallpaper, or put everything back
- **Right click on an icon:** open it, see the details, give it another name, icon and colour, or hide it
- **Remove from desktop** in the menu under Services: hide any machine, NAS or box, and bring it back again. It only changes the desktop. Nothing on Proxmox is deleted or stopped, and MorphyOS still tells you if something goes wrong
- **Without a mouse:** Alt and the arrow keys move the icon that is selected

On a phone the icons keep their own order.

### Your own wallpaper and the glass look

Open **Settings** and press **Use your own picture**. MorphyOS makes it fit your computer and your phone, and shows it on all your devices. Click on what matters most in the picture, and that part stays in view. The place and the camera are removed from the picture before it is saved. It is only shown after you log in, unless you also turn it on for the lock screen.

Choose **Glass look** for icons and boxes you can see through: **Frosted** blurs what is behind, **Clear** is clean glass with light on the edges.

<img src="docs/glass.jpg" width="420" alt="The boxes as clear glass">

### Real logos

Your machines and services get their real logos by themselves: Plex, Pi-hole, Immich, Windows and thousands more. Wrong one? Right click on the icon, press **Edit**, and search for another. You can also use one of our own icons, or turn all the logos off in **Settings**.

The logos come from [dashboard-icons](https://github.com/homarr-labs/dashboard-icons) and belong to their owners. They are not a part of MorphyOS: it fetches the ones you use from GitHub, once, and keeps them. The pictures on this page show our own icons.

### The menu bar and the boxes

The bar at the top can show small versions of Proxmox, Power, Backup, Pi-hole, Plex and Storage. Under **Menu bar and boxes** in the MorphyOS menu you choose for each of them: at the top, as a box on the desktop, both or not at all. Click on one to open it, or right click on a box to move it to the bar. If there is not enough room, the small numbers go first.

![The menu bar and Pi-hole](docs/bar.jpg)

## Storage

Every NAS is an icon on the desktop. Open it to see its drives, and click a drive for its health, model and temperature.

![The drives in a NAS](docs/storage.jpg)

## The screen of a virtual machine

A virtual machine with a desktop, such as Ubuntu or Windows, has a **Screen** button. It opens the desktop of the machine in a window in MorphyOS, on your computer and on your phone. There is nothing to install in the machine.

It takes a token of its own, because the first one can only read. Press Screen the first time, and the guide tells you what to press in Proxmox. This is what the token can and can't do:

| | |
|---|---|
| **It can** | Open the screen (the console) of your machines: see it, and use the keyboard and mouse |
| **It can't** | Start, stop, change or delete a machine in Proxmox. MorphyOS refuses a token that has more than the right `VM.Console` |
| **Before a screen opens** | You are logged in to MorphyOS and have typed your password within the last 10 minutes. The machine then asks for its own login as usual |
| **Afterwards** | The history says which screen was opened and when, never what you typed or saw |

An open screen is like sitting in front of the machine. If you leave Windows or Ubuntu unlocked, it is also unlocked here, so lock it when you are done.

You can also open it from the Terminal: `screens` shows the machines that have a screen, and `screen windows11` opens one.

Right click on the icon to open the screen in Proxmox instead, or to get a file for Remote Desktop when the machine has it turned on.

## Updates

Press **Update** on a machine, or **Update all**. A window shows how far it is, which package it works on, and what the machine says. When it is done, you see what was updated and how long it took, with a button for each machine that needs a restart. You can close the window, the update goes on.

![An update that is complete](docs/update.jpg)

After a kernel update MorphyOS recommends a restart. Nothing restarts by itself. After that, old kernels and leftover libraries can go: **Clean up** shows you the list first. Your own programs and settings stay.

## Install

MorphyOS needs its own small container on Proxmox. Nothing is installed on the Proxmox host itself.

1. Create a container in Proxmox: Debian 13, unprivileged, 1 core, 512 MB memory, 4 GB disk, a fixed IP address and Start at boot
2. Open the Console of the new container, log in as root and run:

```bash
apt update && apt install -y curl && bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/setup.sh)"
```

3. Choose a name and a password
4. Open `http://` and the address of the container. The page helps your device to a secure connection
5. Log in. A short guide opens and helps you connect your Proxmox host, step by step. Your machines then come by themselves

Everything else is in the **MorphyOS menu** in the top left corner:

- **Getting started:** the short guide, whenever you want it
- **Connections:** what MorphyOS looks at. Every page tells you what to do on the other side first
  - **API connection:** Proxmox Host, Proxmox Backup Server and Pi-hole 6 or newer
  - **SNMP connection:** a UPS with a network card, and NAS boxes
  - **Plex connection:** who is watching
- **Services:** your own icons, such as a router, a website or a program in Docker. Add and manage them here, and remove what you don't want on the desktop. MorphyOS can tell you if one stops answering
- **Updates for your machines:** how many are waiting, update one or all, and restart. You turn it on yourself, with one line that is the same for every Debian or Ubuntu machine. Plex waits while somebody watches
- **Terminal:** `status`, `update plex` and more. Type `ssh plex` and you are logged in to the machine, right there in the window. Type `screens` to see which virtual machines have a screen, and `screen windows11` to open one
- **Update MorphyOS:** a dot shows when a new version is ready. **About MorphyOS** tells you what is in it, and after the update you see what is new. If it does not start, the version you had comes back by itself

![Connections in the MorphyOS menu](docs/menu.jpg)

![The short guide](docs/guide.jpg)

![Services](docs/services.jpg)

Locked out? Type `morphyos` in the container. The same choices are there too.

## Backup of MorphyOS

In the MorphyOS menu, **Backup of MorphyOS** saves everything you have set up in one file: connections, icons, logos, looks, history, your picture and the keys for your machines. Download it, and keep it on your computer or your NAS.

- The file is locked with a password you choose. **Nobody can open it without, so remember it**
- To restore, choose the file and type its password. You see what is in it before anything is changed
- Your MorphyOS password is not in the file, and stays the one you use today
- You can undo a restore
- On a new container, give MorphyOS the same address as before. Your machines only listen to that address

Your machines themselves are not in the file. Proxmox takes care of those.

## What it puts on your machines

Nothing, until you paste a line on a machine yourself. MorphyOS gives you the line under **Updates for your machines**. This is everything that line adds:

| Where | What it is |
|---|---|
| `/usr/local/sbin/morphyos-update` | A small script that can update and restart this machine |
| `/root/.ssh/authorized_keys`, the line ending in `morphyos-update` | A key that can only run that script |
| `/root/.ssh/authorized_keys`, the line ending in `morphyos-terminal` | Your terminal key, for `ssh` from the Terminal. Only added if you made one |

If the machine has no SSH server, `openssh-server` is installed too. Other keys in the file stay as they are. Both keys only work from the address of MorphyOS. The machine gets the lock, and the key itself stays in MorphyOS.

**The script can only do this:**

- Say that it is there (`hello`)
- Look for updates and count them (`check` and `count`)
- Install updates (`run`). It never removes a package, it leaves packages on hold alone, and Plex waits while somebody watches
- Restart the machine (`reboot`)
- Fetch a newer version of itself from this repository (`selfupdate`)
- Remove old kernels and libraries that nothing needs any more (`tidy`, the same as `apt autoremove`). Only after you have seen the list and said yes
- Clean up after MorphyOS (`remove` and `removeall`)

MorphyOS looks for updates by itself, and keeps the script up to date on all of them. **Updates** shows whether they all have the newest one, and its button fetches it on all machines at once if you don't want to wait. It only installs updates or restarts a machine when you ask for it.

**The terminal key can do more.** It logs you in as root, with full control of the machine, just like any other SSH login. That is why it is locked with your own words, and MorphyOS asks for them every time.

If you connect **Plex**, that machine also gets `/usr/local/sbin/morphyos-plex`, which only tells what is playing, and a key ending in `morphyos-plex` that can only run that script.

**See it for yourself.** These only show what is there:

```bash
ls -l /usr/local/sbin/morphyos-*
cat /root/.ssh/authorized_keys
```

### A new machine later

The line belongs to your MorphyOS, not to one machine. Use the same one for every new Debian or Ubuntu machine, also next year:

1. Create the machine in Proxmox. It shows up in MorphyOS by itself
2. Open the **MorphyOS menu**, then **Updates for your machines**, then **Set up more machines**, and copy the line
3. Paste it as root in the Console of the new machine. MorphyOS finds the machine by itself

Does it say `curl: command not found`? Run `apt update && apt install -y curl` first, and paste the line again.

You need a **new line on all machines** if you install MorphyOS from scratch or give it another address. If you make a new terminal key, paste the new line where you want to log in.

### Remove it again

Open **Updates for your machines**, then **Set up more machines**, and press **Stop updating** on the machine. MorphyOS cleans up on it by itself:

- **Stop, keep ssh:** deletes the script and the key for updates. You can still log in with the Terminal
- **Stop, and remove ssh too:** deletes your terminal key on the machine as well

Your other keys, your programs and your data are never touched. If MorphyOS had to install `openssh-server`, it stays, because you may use it yourself. Change your mind? Paste the line on the machine again.

**By hand**, for example if MorphyOS is gone: run these as root on the machine. The first one stops updates, the second one stops the terminal key, and the third one is only for Plex:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/update.sh)" _ --remove
bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/shell.sh)" _ --remove
bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/plex.sh)" _ --remove
```

## Logging in with the Terminal

You need two different secrets. Don't use the same one for both.

| Secret | What it is for | When you type it |
|---|---|---|
| **Your MorphyOS password** | Opens MorphyOS | When you log in to MorphyOS, and again before a terminal opens if it is more than ten minutes ago |
| **Your terminal key words** | Unlock your key to the machines | Every time you log in to a machine with `ssh` |

**The first time:**

1. Open the **MorphyOS menu**, then **Terminal key**. Choose your words and press **Make the key**
2. Open **Updates for your machines** and copy the line. Paste it as root on each machine, once

**Every time after that:**

1. Open a machine and press **Terminal**, then click `ssh plex`. Or type `ssh plex` in the Terminal yourself
2. Type your terminal key words and press **Enter**
3. You are in. Everything you type now happens on that machine. Type `exit` to come back

> [!IMPORTANT]
> **Nothing shows while you type your words.** No letters, no dots, and the cursor stands still. That is how SSH hides a secret. MorphyOS tells you when it waits for your words, and a green light shows that your typing arrives. The same goes for passwords you type on the machine itself, for example with `sudo`, but there without the green light.

**If it does not work:**

- *That was not right:* type the words again. You have three tries. Capital letters matter
- *It does not know your terminal key yet:* the line has not been pasted on that machine, or you have made a new key since
- *You forgot the words:* nobody can show them to you. Make a new key under **Terminal key**, and paste the new line on your machines. Updates still work in the meantime, and you can always get in through the Console in Proxmox

You never need the words for the update and restart buttons, or to paste the line on a new machine.

## Safety

- It refuses a Proxmox or backup token that can do more than read. The token for screens is a separate one, and may only have `VM.Console`
- For Pi-hole, MorphyOS uses an app password, which can't change the settings of Pi-hole. It only asks for numbers, over https. If a firewall only lets port 80 through, you can choose to connect without encryption, and MorphyOS tells you what that means. Pi-hole renews its own certificate every 47 days, and MorphyOS accepts a new one only in the last ten days of the old one
- For Plex, MorphyOS gets a key that can run one small script and nothing else (`machines/plex.sh`). Whatever it asks for, the answer is what is playing. The token of Plex never leaves its own machine
- The certificates of Proxmox and the backup server are remembered. If one changes, MorphyOS stops and tells you, before it sends the token
- Your password is only ever sent over https, and five wrong tries lock the login for a minute
- The web page can change the settings of MorphyOS itself. Connections, setting up updates and opening a terminal also ask for your password again
- **The terminal** runs the ordinary `ssh`. The machine itself asks who you are, and MorphyOS never saves or logs what you type. It only opens to machines that Proxmox knows, never to the Proxmox host, and every login is in the history. The optional terminal key is locked with your own words, which are asked for every time (`machines/shell.sh`)
- Real logos are fetched from GitHub by MorphyOS, never by your browser. GitHub can then see which logos your address asks for, but nothing else. Turn them off in Settings if you don't want that
- Tokens and SNMP communities can be written, but never read back
- For updates, a machine gets one script that knows nine words: hello, check, count, run, reboot, selfupdate, tidy, remove and removeall (`machines/update.sh`). The key can run that script and nothing else, only from the address of MorphyOS. The Proxmox host is refused
- An update of MorphyOS itself always comes from this repository, and is done by a separate part of the system
- It runs as its own user without root rights, and uses nothing but Python's standard library, openssl and ssh. The terminal window is [xterm.js](https://github.com/xtermjs/xterm.js), see `app/web/lib/LICENSE.txt`. The screen of a virtual machine is drawn by [noVNC](https://github.com/novnc/noVNC) 1.7.0 (MPL 2.0, not changed, only packed into one file), see `app/web/lib/LICENSE-novnc.txt`

## What is where

| Folder or file | What it is |
|---|---|
| `app/` | The program that runs in the MorphyOS container |
| `app/web/` | The desktop you see in the browser, with its pictures, fonts and wallpapers |
| `machines/` | The three small scripts for your other machines: updates, terminal key and Plex |
| `docs/` | The pictures in this README |
| `tools/` | What the wallpapers and the 3D pictures were made with. It is never installed |
| `LICENSE` | What others may do with it (MIT) |
| `setup.sh` | Installs and updates MorphyOS |
| `VERSION` | The version number that MorphyOS looks at to see if there is a new one |

Only `app/`, `setup.sh` and `VERSION` end up in the container, in `/opt/morphyos`. Your settings are kept apart, in `/var/lib/morphyos`.

## Just looking?

Open `app/web/index.html` from a copy of this repository in a browser. Then it is a preview with made-up data.

The three wallpapers are not photos. They are computed from scratch by `tools/wallpaper.c`: mountains, sea, reflections and northern lights. The drives, the chips, the lightning bolt, the safe, the server, the satellite and the house are our own 3D models, made with Blender by `tools/drives.py` and `tools/parts.py`. The fonts are Onest and JetBrains Mono, see `app/web/fonts/LICENSE.txt`.

## The plan

1. **More:** two-factor login, messages on your phone, more than one Proxmox host
2. **1.0:** when it has run well at home for a while

## Made by

MorphyDK, together with Claude.

## License

[MIT](LICENSE): use it, change it and share it, as long as the name stays. It comes without any warranty.

Parts made by others keep their own license: xterm.js (MIT) and noVNC (MPL 2.0) in `app/web/lib/`, and the fonts Onest and JetBrains Mono in `app/web/fonts/`.

---

<sub>An independent community project, not affiliated with or endorsed by Proxmox Server Solutions GmbH, Synology Inc., Plex, Pi-hole, Microsoft, Canonical or anybody else whose product is mentioned here. All product names, logos and trademarks belong to their respective owners.</sub>

<p align="center"><b>If MorphyOS made your homelab a nicer place to be, a ⭐ on the repo is very welcome.</b></p>
