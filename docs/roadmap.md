# The plan

What may come next. These are ideas, not promises, and the order can change. Do you miss something? Write it under **Issues**. [Back to the front page](../README.md)

## Before version 1.0

The things that make it safe to lean on.

| | What | Why |
|---|---|---|
| 1 | **Two-factor login** with an app on your phone, and backup codes | MorphyOS holds keys to your machines. A stolen password should not be enough |
| 2 | **Where am I logged in?** See your devices, and log one of them out | You can lose a phone |
| 3 | **Messages on your phone** when something stops, the power goes, a backup fails or somebody guesses passwords | Today you only see it when you look |
| 4 | **A snapshot before an update**, and a button to go back | An update that goes wrong becomes a small thing. It needs one more right in Proxmox, so it is something you turn on yourself |
| 5 | **Automatic tests on GitHub** before every version | Fewer mistakes reach you |

## After that

- **Quiet updates at night:** pick the machines, the day and the time. A snapshot first, and Plex still waits
- **Graphs that remember:** processor, memory, disk and power for the last week and month
- **It is going to be full:** "this disk is full in about four months"
- **Docker:** which programs run in the containers, and which have a new version
- **More than one Proxmox host** on the same desktop
- **Wake up:** turn on a NAS or a computer from its icon
- **What does it cost?** The power your homelab uses, with the price of the hour
- **Certificates** that soon run out
- **The way out:** when the internet was gone, and for how long
- **A diary:** a small note on each machine. What is it, and why did I set it up like that?

## For fun

- **Widgets:** weather, calendar, what is new on Plex
- **A screensaver** with the lighthouse, for a screen on the wall
- **Themes** for the seasons
- **A guest:** a login for the family that can only look
- **Your smart home:** a few things from Home Assistant
- **Ask your homelab:** "why was Plex down last night?", answered from the history

## Think twice first

These need MorphyOS to do more than today, so they will only come as something you turn on yourself.

- Start, stop and restart machines from Proxmox
- Move files between your computer and a machine
- Two people logged in with different rights

## Not planned

- Installing anything on the Proxmox host
- Opening MorphyOS to the internet
- Collecting anything about you
