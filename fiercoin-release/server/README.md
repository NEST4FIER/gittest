# FierCoin cloud server

Runs an always-on FierCoin node, plus the FierCoin Explorer website and the iPhone web wallet at a free secure (https) address.

**Needs:** a fresh **Ubuntu 24.04** x86_64 server. 1 GB of RAM is enough, for example a $5–6/month droplet.

Log in as root, then run:

```sh
curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/server/install.sh | bash
```

What it does:
- **Installs** the programs to `/opt/fiercoin` and keeps the blockchain in `/var/lib/fiercoin`. It also installs the Caddy web server and Tor.
- **Runs** four systemd services: `fiercoind` (the node), `fiercoin-explorer` (the website), `caddy` and `fiercoin-keeper` (below), plus Tor (`tor@default`) when it can be set up. The explorer only listens on `127.0.0.1:8080`, and Caddy passes visitors on to it.
- **Sets up the https address**, `https://<ip-with-dashes>.sslip.io`. For example, a server at 203.0.113.10 gets `https://203-0-113-10.sslip.io`. The website also works at the plain `http://<ip>`.
- **Serves the iPhone web wallet** at `https://<ip-with-dashes>.sslip.io/wallet/`.
- **Opens the firewall** for ports 22 (SSH), 80 and 443 (the website) and 29333 (the FierCoin network).
- **Sets up Tor**, so the node also gets a private `.onion` address that wallets in private mode can reach inside Tor (see "PRIVATE MODE" in the guide). The installer prints it at the end; to see it later, run `fiercoin-cli -datadir=/var/lib/fiercoin getnetworkinfo` and look for `.onion`. The address stays the same across restarts and updates because its key is kept in `/var/lib/fiercoin/onion_v3_private_key`: back that file up to keep the address. This does not hide the server: its normal IP address is still public, and the `.onion` is just a second way in for Tor users. Tor needs no open ports. If Tor can't be set up, the install still finishes and the node runs without it.
- **Gives welcome coins:** each new wallet can ask for 25 FIRC once, so newcomers can make a first payment right away. They come from the node's `welcome` wallet, which the installer creates (older servers had the node's wallet turned off with `disablewallet=1`; the installer removes that line and adds `fallbackfee=0.0001`, the fee for these payments). The installer prints an address of the welcome wallet: send FIRC there to fill it. Wallets only show the offer while it has coins. A different amount: run the installer with `FIERCOIN_WELCOME=10` in front of `bash`; `FIERCOIN_WELCOME=0` turns it off. The Explorer's README lists the protections (a little proof of work, one gift per wallet, a few per internet connection per day, 200 a day in all).
- **Keeps blocks coming** (`fiercoin-keeper`): when no new block has come in for 10 minutes, the server mines with one thread at the lowest priority (it only uses the processor when nothing else needs it) into the welcome wallet, and stops as soon as a new block comes in, from anyone. It always uses the same address (labelled `keeper`; before December 2026 it took a new one each time), and the explorer's Network page counts it as one miner. Payments then never wait hours for a block when nobody is mining, and the server doesn't compete with people who mine. It only mines when the node has every block it knows of. To turn it off, `touch /var/lib/fiercoin/keeper.off`; `journalctl -u fiercoin-keeper` shows when it mined. `test-keeper.sh` tests it on a private test network (regtest).

- **Network page:** the explorer's Network page counts the computers connected to this node by country (never showing their addresses). The installer downloads the free DB-IP country list (CC BY 4.0) to `/var/lib/fiercoin/dbip-country-lite.csv.gz`, and again when it's over 25 days old. If the download fails, the page shows totals only.

It is safe to run again to update; the blockchain is kept.

The files in `bin/` are a stripped Linux build of FierCoin 0.21.4.3 and the Explorer (`../explorer`), which also serves the iPhone web wallet. The FierCoin programs are built with six patches, applied in this order:

1. `fiercoin-changes.patch`: the coin itself.
2. `fiercoin-network.patch`: the built-in seed node `68.183.155.121:29333`, and a quick fallback to it.
3. `fiercoin-tipage.patch`: a node only counts as "still syncing" if its newest block is over 30 days old.
4. `fiercoin-checkpoints.patch` (0.21.4.1): blocks 1,000 to 5,000 are pinned (checkpoints). A synced node refuses any fork from before the newest pinned block, however much mining power is behind it, and a new node refuses any other block at a pinned height. Updating a server to it keeps its blockchain: no re-sync.
5. `fiercoin-enforce-checkpoints.patch` (0.21.4.2): a node that was fed a fake branch before it had a pinned block drops that branch as soon as the pinned block arrives, and counts as "still syncing" until its chain has the newest pinned block. Updating keeps the blockchain here too.
6. `fiercoin-pin5500.patch` (0.21.4.3): block 5,500 is pinned too, so this server refuses any fork from before block 5,500. Updating keeps the blockchain here too.

`fiercoind --version` says `v0.21.4.3-cc1e8fc-dirty`. The part after `0.21.4.3` only says how it was built: from patched source that wasn't committed and tagged first (`../BUILD-NOTES.md` explains).

The last two patches in `../BUILD-NOTES.md` make version 0.21.4.4, and they aren't in this build yet. So its copyright lines leave out the Litecoin Core developers, its links point to `fiercoin.org` and `github.com/fiercoin-project` (which the project doesn't own), and its private test network (regtest) uses ports 19444 and 19443. Neither patch changes the coin's rules.

Friends who want to help can run a home node (`../home-node/`), one command on a Raspberry Pi or an old PC. It's the node only, without the website, and it never installs on a computer that has this server on it.

The node is built with UPnP (`--with-miniupnpc --enable-upnp-default`). That's why the installer installs `libminiupnpc17`. `../BUILD-NOTES.md` has the build steps. `fiercoin-keeper` is a plain bash script. `SHA256SUMS` lets the installer check the files.
