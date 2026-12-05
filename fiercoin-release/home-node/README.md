# FierCoin home node

A FierCoin node that runs at home, on an old PC or a Raspberry Pi. Every home node is one more computer that keeps FierCoin going, so the network doesn't depend on one server. It passes blocks and payments along and helps new wallets find the network. It holds no coins and doesn't mine.

## The one command

On a 64-bit **Raspberry Pi OS**, **Debian 11** or newer, or **Ubuntu 20.04** or newer, PC or Raspberry Pi, open a terminal and paste:

```sh
curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/home-node/install.sh | sudo bash
```

It takes a few minutes. At the end it prints the node's **private (Tor) address**, which looks like `abc…xyz.onion:29333`. Send that address to the person who gave you the command.

- **Update:** run the same command again. It keeps the blockchain.
- **Remove:** the same command with `-s -- --uninstall` at the end:
  `curl -fsSL … | sudo bash -s -- --uninstall`

## Raspberry Pi, step by step

1. **Get the parts:**
   - a Raspberry Pi 3, 4 or 5
   - a microSD card of 16 GB or more
   - the Pi's power supply
   - an ethernet cable or Wi-Fi
2. **Set up the card.** On your computer, install **Raspberry Pi Imager** from raspberrypi.com and open it.
   - **Device:** your Pi.
   - **Operating system:** "Raspberry Pi OS (other)", then "Raspberry Pi OS Lite (64-bit)".
   - **Storage:** the card.
3. **Choose your settings.** When Imager asks to edit settings, say yes. Set a username and password and your Wi-Fi, and turn on SSH under "Services". Write the card.
4. **Start the Pi.** Put the card in the Pi and plug it in. After a minute or two, connect from your computer: `ssh yourname@raspberrypi.local`. On Windows, use the "Terminal" app.
5. **Install the node.** Paste the one command above. Done: the node starts by itself every time the Pi starts.

The Pi needs about 200 MB of memory and very little disk space: the whole FierCoin blockchain is a few megabytes.

## What it sets up

- **Programs:** FierCoin 0.21.4.1, built to run on any 64-bit Linux from about 2021 on, for regular PCs (x86_64) and Raspberry Pis (ARM64). It checks the downloads against `bin/SHA256SUMS` before installing.
- **Files:** the programs go in `/opt/fiercoin` and the blockchain in `/var/lib/fiercoin`. Everything runs as its own `fiercoin` user, as a service that starts with the computer.
- **Settings:**
  - no wallet, so it holds no coins
  - at most 40 connections
  - gentle on memory
  - lower priority than anything else the computer does
- **Tor:** gives the node a private `.onion` address, so other nodes can reach it even when the home router doesn't let them in. It also hides which home it's in.
- **Router:** asks the home router to open FierCoin's port (UPnP), as the Windows wallet does. If the router says no, the node still works: it connects out, and Tor makes it reachable.
- **Firewall:** if this computer has a firewall turned on (`ufw`), it opens port 29333 in it. It never turns a firewall on or off.
- **Peers:** the other nodes in `peers.txt` go into the node's settings, so home nodes stay connected to each other and to the main server.

It refuses to run on a computer that already has the FierCoin server installed, because the server is already a full node.

## For the owner: adding friends' nodes

When a friend sends you their node's address:

1. Add it on its own line in `peers.txt`. New and updated home nodes pick it up right away.
2. Before the next node release, also put it in the built-in seed list (see `../BUILD-NOTES.md`), so the Windows wallet and the server know it too.

Only add nodes that are meant to stay on: a friend's Raspberry Pi is great, a laptop that's off most of the time isn't.

## Rebuilding the programs

`../BUILD-NOTES.md` explains how `bin/x86_64` and `bin/aarch64` are built: FierCoin's patches on Litecoin Core 0.21.4, compiled inside Debian 11, so the programs need only glibc 2.31.
