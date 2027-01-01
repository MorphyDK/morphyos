# The guide

How to use MorphyOS, once it is installed. [Back to the front page](../README.md)

## The MorphyOS menu

It is in the top left corner.

![The MorphyOS menu](menu.jpg)

- **Getting started:** the short guide, whenever you want it
- **Connections:** what MorphyOS looks at. Every page tells you what to do on the other side first
- **Services:** your own icons, such as a router, a website or a program in Docker. MorphyOS can tell you if one stops answering
- **Updates for your machines:** how many are waiting, update one or all, and restart
- **Settings:** wallpaper, glass, logos and animations
- **Backup of MorphyOS:** save everything you have set up, or bring it back

## Two-factor login

Log in with your password **and** a code from an app on your phone. Then a stolen password is not enough.

1. Open the MorphyOS menu, then **Name and password**, and press **Turn on**
2. Scan the picture with **Passwords** on an iPhone, Google Authenticator, 1Password, Bitwarden or another app that makes login codes
3. Type the 6 digits. Nothing is turned on before the code is right
4. Save the ten backup codes somewhere else than on the phone. Each one lets you in once

- **Trust this device** when you log in, and it only asks for the password for the next 30 days
- **New phone?** Turn it off, and on again with the new one
- **Lost the phone and the backup codes?** Open the console of the container in Proxmox, type `morphyos` and choose **0**. After that, your password is enough

## Where you are logged in

The MorphyOS menu, then **Where you are logged in**, shows every device: what it is, its address and when it was used last.

- **Lost a phone?** Press **Log out**. It is out at once, and if you trusted it, it must type a code again
- **One you don't know?** Log it out, and change your password
- A browser and MorphyOS as an app on the same computer count as two

## Messages on your phone

Know it when a machine stops, the power goes, a backup fails, a disk is in trouble or somebody guesses your password. It uses the free app [ntfy](https://ntfy.sh).

1. Open the MorphyOS menu, then **Messages on your phone**, and press **Turn on**
2. Get the app ntfy on your phone, and say yes to messages
3. Press **+** in the app and paste the topic from MorphyOS
4. Press **Send a test**

- Something must be wrong for one minute before you hear about it, so a quick restart is quiet. A power cut is told at once
- **No sound at night** still lets a power cut and wrong passwords make a sound
- **Working on something?** Pause it for an hour, or eight
- **If the whole Proxmox host stops, MorphyOS stops too**, and can't tell you. You get a message when it is running again

## Signs on the desktop

- **A small arrow** in the corner of an icon: a service, which is a shortcut to a web page. No arrow: a machine or a NAS
- **Red number** on an icon: updates that are waiting
- **Yellow number with a play sign** on Plex: how many are watching
- **The bell:** what happened last. A blue dot means that there is something new. You can pause the small messages there
- **The Plex box** comes alive when somebody watches: straight from the server at home, by satellite away from home

## Updates

Press **Update** on a machine, or **Update all**. You see how far it is, which package it works on, and what the machine says. You can close the window, the update goes on.

![An update that is complete](update.jpg)

After a kernel update MorphyOS recommends a restart. Nothing restarts by itself. After that, **Clean up** shows you which old kernels and libraries can go.

**The Proxmox host itself** is different. A red sign in the Proxmox box tells you when it has updates, and a yellow one when it needs a restart. Click on it to see what is waiting and how to install it in Proxmox. MorphyOS never installs anything on the host.

**A new machine:** create it in Proxmox, copy the line under **Set up more machines**, and paste it as root in the Console of the machine. Does it say `curl: command not found`? Run `apt update && apt install -y curl` first.

You need a **new line on all machines** if you install MorphyOS from scratch or give it another address.

## The Terminal

| Type | What happens |
|---|---|
| `status` | How is everything? |
| `list`, `show plex` | All machines, or the details of one |
| `update plex`, `update all` | Install updates. It asks first |
| `reboot plex` | Restart a machine. It asks first |
| `ssh plex` | Log in to the machine |
| `screens`, `screen windows11` | Which machines have a screen, and open one |
| `backup`, `power`, `history` | Backups, the UPS, and what has happened |
| `help` | Everything you can type |

Press **Tab** to fill in the rest of a name.

### Log in with ssh

**The first time:** open the MorphyOS menu, then **Terminal key**. Choose your words and press **Make the key**. Then copy the line under **Updates for your machines** and paste it as root on each machine, once.

**Every time after that:** type `ssh plex`, type your words and press Enter. You are in. Type `exit` to come back.

**Nothing shows while you type your words.** No letters, no dots, and the cursor stands still. That is how SSH hides a secret. MorphyOS tells you when it waits for your words, and a green light shows that your typing arrives.

**If it does not work:**

- *That was not right:* type the words again. You have three tries. Capital letters matter
- *It does not know your terminal key yet:* the line has not been pasted on that machine, or you have made a new key since
- *You forgot the words:* nobody can show them to you. Make a new key under **Terminal key**, and paste the new line on your machines

## Screens

Press **Screen** on a virtual machine, or right click on its icon. The first time, a guide tells you what to press in Proxmox. There is nothing to install in the machine.

- **Ctrl Alt Del** and **Full screen** are at the top of the window. On a phone there is also **Keyboard**
- A machine without a desktop shows a black screen with text. For daily work `ssh` is faster, but the screen also works when the network of the machine does not
- If you log in on a black screen, type `exit` before you close the window. Otherwise it is still logged in the next time
- There is no sound. If you want that, right click on the icon and get a **File for Remote Desktop**, when the machine has it turned on

## Power

What your homelab uses now, in a day and in a month, and how the battery is doing. Press **Add a price** to see what it costs. A month is a guess from the hours MorphyOS has seen, so it gets better after some days. What you can see depends on your UPS.

## Storage

- **The disks turn and the arms move.** On a Synology they follow how busy each disk was in the last minute. For other brands it is only for fun. Turn it off in Settings, **Enable animations**
- **Click on a disk** for its health, model and temperature
- **Open DSM** goes to the login page. MorphyOS finds it by itself for Synology, QNAP, ASUSTOR, UGREEN, TerraMaster, TrueNAS, Unraid and OpenMediaVault. Have you changed the port, and it isn't found? Press **Add its login page** and paste the address

## Your own look

![Clear glass](glass.jpg)

- **Drag** the icons and the boxes where you want them. It is remembered on all your computers. On a phone the icons keep their own order
- **Right click on an icon** to give it another name, logo or colour, or to hide it
- **Right click on the desktop** to add a service, change the wallpaper, or put everything back
- **Your own picture:** Settings, then **Use your own picture**. Click on what matters most in it, and that part stays in view. The place and the camera are removed before it is saved
- **Glass look:** Frosted blurs what is behind, Clear is clean glass
- **The menu bar:** choose for each box if it is at the top, on the desktop, both or not at all

![The menu bar and Pi-hole](bar.jpg)

Every NAS is an icon too. Open it to see its drives, and click a drive for its health and temperature.

![The drives in a NAS](storage.jpg)

## Backup of MorphyOS

One file with everything you have set up: connections, icons, looks, history, and the keys for your machines. Your machines themselves are not in it. Proxmox takes care of those.

- The file is locked with a password you choose. **Nobody can open it without, so remember it**
- To restore, choose the file and type its password. You see what is in it before anything is changed, and you can undo it
- Your MorphyOS password and your two-factor login are not in the file, and stay as they are today
- On a new container, give MorphyOS the same address as before. Your machines only listen to that address

## How the pictures were made

**The living landscape** follows the clock: sunrise, day, sunset and night, with the moon in the shape it has tonight. It also follows the seasons, with snow in winter and goats on the grass in summer. Choose your town under **Weather** in the menu to get the forecast, the right times and your own weather. There you can also show the temperature in the menu bar, or stop the landscape from following the weather. The lighthouse is lit from sunset to sunrise and in fog, as at sea, with a warm white light when all is good. When something is wrong it burns day and night: orange when there is something to look at, and red, and faster, when something is down. A shooting star or a whale comes by now and then. If you can't wait, type `star` or `whale` in the Terminal. Type `day` for a whole day in 40 seconds, `year` for the four seasons in a minute, or `aurora` for northern lights. On a computer without a graphics card for it, such as a virtual machine, the picture stands still and changes with the clock only. **Enable animations** turns the movement off everywhere.

![The weather forecast, on a winter day](weather.jpg)

The wallpapers are not photos. The mountains are computed from scratch by `tools/wallpaper.c`, and the sky and the sea are drawn by your own graphics card (`app/web/lib/landscape.js`). The drives, the chips, the safe, the satellite and the house are our own 3D models, made with Blender by `tools/drives.py` and `tools/parts.py`.
