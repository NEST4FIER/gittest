# FierCoin home node

A FierCoin node that runs at home, on an old PC or a Raspberry Pi. Every home node is one more computer that keeps FierCoin going, so the network doesn't depend on one server. It passes blocks and payments along and helps new wallets find the network. It holds no coins and doesn't mine.

## The one command

On a 64-bit **Raspberry Pi OS**, **Debian 11** or newer, or **Ubuntu 20.04** or newer, PC or Raspberry Pi, open a terminal and paste:

```sh
curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/home-node/install.sh | sudo bash
```

If it says `curl: command not found` (some desktop PCs don't have it), first run `sudo apt install -y curl`.

It takes a few minutes. At the end it prints the node's **Tor address**, which looks like `abc…xyz.onion:29333`. Send that address to the person who gave you the command: with it, the main server and other home nodes can always reach this node through Tor.

- **Update:** run the same command again. It keeps the blockchain.
- **Remove:** the same command with `-s -- --uninstall` at the end. It removes the node, its data, its service, the Tor settings it added and the firewall rule it opened (Tor itself stays installed):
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

- **Programs:** FierCoin 0.21.4.4, built to run on any 64-bit Linux from about 2021 on, for regular PCs (x86_64) and Raspberry Pis (ARM64). It checks the downloads against `bin/SHA256SUMS` before installing.
- **Files:** the programs go in `/opt/fiercoin` and the blockchain in `/var/lib/fiercoin`. Everything runs as its own `fiercoin` user, as a service that starts with the computer.
- **Settings:**
  - no wallet, so it holds no coins
  - at most 40 connections
  - gentle on memory
  - lower priority than anything else the computer does
- **Tor:** gives the node a `.onion` address, so other nodes with Tor (the main server and other home nodes) can reach it even when the home router doesn't let them in. It doesn't hide the home: the node also uses the normal internet, so the computers it connects to see this home's IP address, and the explorer's Network page counts it in its country.
- **Router:** asks the home router to open FierCoin's port (UPnP), as the Windows wallet does. The summary says "yes" only when the router confirms it. If the router says no, the node still works: it connects out, and other nodes with Tor can reach it.
- **Firewall:** if this computer has a firewall turned on (`ufw`), it opens port 29333 in it. It never turns a firewall on or off.
- **Peers:** the other nodes in `peers.txt` go into the node's settings, so home nodes stay connected to each other and to the main server.

It refuses to run on a computer that already has the FierCoin server installed, because the server is already a full node.

## For the owner: adding friends' nodes

When a friend sends you their node's `.onion` address:

1. **Add it to `peers.txt`.** Put it on its own line. New and updated home nodes then stay connected to it, through Tor.
2. **Add it to the built-in seed list before the next node release.** Then the server and every wallet that uses Tor (private mode) can find it too. `../BUILD-NOTES.md` explains `fiercoin-set-seeds.sh`. Give that script the address *without* `:29333`, because it adds the port itself.

Only add nodes that are meant to stay on: a friend's Raspberry Pi is great, a laptop that's off most of the time isn't.

**Why `.onion` addresses aren't enough.** Wallets that don't use Tor, which is the PC wallet and the Android app as they come, can't connect to `.onion` addresses. If new wallets must be able to join while the main server is down, they need another always-on node with a fixed public IP address, such as a second small cloud server. A home node's public address usually changes now and then, so it doesn't belong in the built-in list.

## Rebuilding the programs

`../BUILD-NOTES.md` explains how `bin/x86_64` and `bin/aarch64` are built: FierCoin's patches on Litecoin Core 0.21.4, compiled inside Debian 11, so the programs need only glibc 2.31.

- **Today's programs** are FierCoin 0.21.4.4, built from all eight of those patches. `fiercoind --version` says exactly `v0.21.4.4`, on a PC and on a Raspberry Pi.
- **The same files as the signed release.** They are byte for byte the programs in the signed 0.21.4.4 release, `../swap/release/v0.21.4.4/`. The server uses the same PC programs (`../server/bin`). `../BUILD-NOTES.md` shows how to take them out of the release's archives.
- **What 0.21.4.4 changed** from 0.21.4.3: the copyright lines now name the Litecoin Core developers, the links point to the project's real pages instead of `fiercoin.org` and `github.com/fiercoin-project` (which the project doesn't own), and the private test network (regtest) uses ports 29444 and 29443 instead of 19444 and 19443. Neither change touches the coin's rules, so a 0.21.4.4 node and a 0.21.4.3 node work together like before.
- **Leftovers.** `bin/fiercoind` and `bin/fiercoin-cli`, directly in `bin/`, are an old copy of the server's 0.21.4.3 programs, from before the server used these. The installer doesn't use them, and `bin/SHA256SUMS` doesn't list them.
