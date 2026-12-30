# MorphyOS

**Your homelab as its own little computer, in the browser.**

![The desktop](docs/desktop.jpg)

> [!NOTE]
> This is an early preview. Everything on the screen is **made-up data**. It is not connected to anything yet.

## Try it

Open `index.html` in a browser. There is nothing to install.

- Click the lock screen to log in
- Type `help` in the terminal, or try `show plex` and `update immich`
- Open the machines on the desktop and move the windows around
- Press **Cmd/Ctrl + K** to search

On a phone it becomes a home screen with full-screen pages.

## The lighthouse

The light in the lighthouse shows how your homelab is doing.

| Light | Meaning |
|---|---|
| Green | All good |
| Yellow | Something is restarting |
| Red | Something is down |

![The lock screen](docs/lock.jpg)

The three wallpapers (northern lights, dusk and moonlight) are not photos. They are computed from scratch by `tools/wallpaper.c`: mountains, sea, reflections and aurora.

## The plan

1. **Read:** show your real Proxmox machines, backups, storage and power
2. **Act:** update and restart, always with a question first
3. **Move in:** a setup script for its own container

The terminal knows a fixed list of words. It is a remote control, not a shell, so it can never do more than the buttons.
