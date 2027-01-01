# Safety

What MorphyOS puts on your machines, what it can do there, and how to remove it. [Back to the front page](../README.md)

## The short version

- **MorphyOS** lives in its own container and runs as a user without root rights
- **Proxmox** gets one or two tokens that you make yourself. Nothing is installed on the host
- **Your machines** get nothing, until you paste a line on them yourself
- **Whoever gets into MorphyOS** can update and restart the machines you have set up. So choose a good password, turn on two-factor login, and don't open MorphyOS to the internet

## What it puts on a machine

You find the line under **Updates for your machines**, then **Set up more machines**. This is everything it adds:

| Where | What it is | When |
|---|---|---|
| `/usr/local/sbin/morphyos-update` | The script that can update and restart this machine | Always |
| `/root/.ssh/authorized_keys`, the line ending in `morphyos-update` | A key that can only run that script | Always |
| `/root/.ssh/authorized_keys`, the line ending in `morphyos-terminal` | Your terminal key | Only if you made one |
| `/usr/local/sbin/morphyos-plex`, and a key ending in `morphyos-plex` | Tells what Plex is playing, and nothing else | Only on the Plex machine, if you connect Plex |
| `openssh-server` | The ordinary SSH server | Only if the machine had none |

The keys **only work from the address of MorphyOS**. The machine gets the lock. The key itself stays in MorphyOS. Your other keys stay as they are.

**See it for yourself.** These only show what is there:

```bash
ls -l /usr/local/sbin/morphyos-*
cat /root/.ssh/authorized_keys
```

## What the update script can do

It knows nine words. Anything else is refused.

| Word | What it does | When |
|---|---|---|
| `hello` | Says that it is there | By itself |
| `check`, `count` | Looks for updates and counts them. Installs nothing | By itself |
| `selfupdate` | Fetches a newer version of itself from this repository | By itself, after you have updated MorphyOS |
| `run` | Installs updates (`apt upgrade`). Never removes a package, leaves packages on hold alone, and Plex waits while somebody watches | When you press Update |
| `reboot` | Restarts the machine | When you press Restart |
| `tidy` | Removes old kernels and libraries that nothing needs (`apt autoremove`) | When you have seen the list and said yes |
| `remove`, `removeall` | Cleans up after MorphyOS | When you press Stop updating |

MorphyOS does not start updates on more machines while your UPS runs on battery.

**The terminal key can do more.** It logs you in as root, just like any other SSH login. That is why it is locked with words that only you know. MorphyOS asks for them every time and saves them nowhere.

## Who asks for what

| Secret | Opens | You type it |
|---|---|---|
| Your MorphyOS password | MorphyOS | When you log in, and again before you change connections or open a terminal, a screen or a backup, if it is more than ten minutes ago |
| A code from the app on your phone | MorphyOS, together with the password | When you log in, if you turned on two-factor login. Not on a device you trust |
| Your terminal key words | Your key to the machines | Every time you use `ssh` |
| The machine's own login | The machine | When you open its screen |

Use different ones.

## How it protects your keys

- **Tokens that can do too much are refused.** The first one may only read. The one for screens may only have `VM.Console`
- **Certificates are remembered.** If the one of Proxmox or the backup server changes, MorphyOS stops and tells you before it sends the token
- **Written, never read back.** The page can save a token or a password, but never show it again
- **The login:** only over https, five wrong passwords lock it for a minute, and the history shows logins and attempts. If you change the password, everyone must log in again
- **Two-factor login** (you turn it on): a code works once, ten wrong codes in 15 minutes stop all codes for a while, and the history shows if somebody has your password but not the code. The QR code is drawn by MorphyOS itself. Backup codes are saved scrambled
- **Messages on your phone** (you turn it on) pass through ntfy.sh, or your own ntfy server, which can read them. A message has the name of what is wrong and the local address of MorphyOS. Never a password, a key or an error text. The topic is a long random name that works like a password, so it is only shown after yours
- **The page** runs its own script and nothing else. Names from your machines are shown as text, never as code
- **Terminals and screens** only open to machines that Proxmox knows, never to the Proxmox host. The history says when, never what you typed or saw
- **The backup file** is locked with AES-256 and a password you choose. Your MorphyOS password and your two-factor login are not in it
- **Pi-hole:** an app password that can't change its settings, over https. If your firewall only lets port 80 through, you can choose to go without encryption, and MorphyOS tells you what that means
- **The weather**, and the sky over the desktop, is off until you choose a town. Then MorphyOS, not your browser, asks Open-Meteo at most four times an hour, and only while somebody has the desktop open. They see your home's internet address and a place rounded to about 10 km
- **The service itself** runs as its own user without a login, may only write in its own folder, and can only use the kinds of network it needs
- **Logos** are fetched by MorphyOS, not by your browser. GitHub can see which ones your address asks for. Turn them off in Settings if you don't want that

## What you should do yourself

- **Don't open MorphyOS to the internet.** Use a VPN such as WireGuard when you are away
- **Choose a password** you don't use anywhere else
- **Turn on two-factor login** in MorphyOS, under **Name and password**
- **Turn on two-factor login on GitHub** if you make your own copy of this project. New versions come from the repository, so whoever controls it controls the updates
- **Keep the backup file** somewhere else than in the MorphyOS container

## Remove it again

Open **Updates for your machines**, then **Set up more machines**, and press **Stop updating** on the machine:

- **Stop, keep ssh:** deletes the script and the key for updates. You can still log in with the Terminal
- **Stop, and remove ssh too:** deletes your terminal key there as well

Your other keys, your programs and your data are never touched. If `openssh-server` was installed, it stays, because you may use it yourself.

**By hand**, for example if MorphyOS is gone. Run these as root on the machine. The first one is for updates, the second one for the terminal key, and the third one only for Plex:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/update.sh)" _ --remove
bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/shell.sh)" _ --remove
bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/plex.sh)" _ --remove
```

**MorphyOS itself:** delete its container, and delete the tokens `morphyos` and `morphyscreen` in Proxmox under Datacenter, Permissions, API Tokens. If you connected it, also the token in Proxmox Backup Server and the app password in Pi-hole.

## Found a hole?

Please write under **Issues** that you found something, without the details, so it can be fixed before everybody knows how.
