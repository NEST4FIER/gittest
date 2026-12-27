# FierCoin cloud server

Runs an always-on FierCoin node, plus the FierCoin Explorer website and the iPhone web wallet at a free secure (https) address.

**Needs:** a fresh **Ubuntu 24.04** or **26.04** x86_64 server. 1 GB of RAM is enough, for example a $5–6/month droplet.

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

It is safe to run again to update; the blockchain is kept. That includes a server that was upgraded from Ubuntu 24.04 to 26.04: run the same command again. On any other version the installer stops before it changes anything.

The files in `bin/` are FierCoin 0.21.4.4 and the Explorer (`../explorer`), which also serves the iPhone web wallet.

`fiercoind` and `fiercoin-cli` are byte for byte the PC (x86_64) programs of the signed 0.21.4.4 release (`../swap/release/v0.21.4.4/`), the same files as the home-node kit's (`../home-node/bin/x86_64`). They were built inside Debian 11 with every library but the basic C library built in, so they need nothing else from Ubuntu. `fiercoind --version` says exactly `v0.21.4.4`. They are built with eight patches, applied in this order:

1. `fiercoin-changes.patch`: the coin itself.
2. `fiercoin-network.patch`: the built-in seed node `68.183.155.121:29333`, and a quick fallback to it.
3. `fiercoin-tipage.patch`: a node only counts as "still syncing" if its newest block is over 30 days old.
4. `fiercoin-checkpoints.patch` (0.21.4.1): blocks 1,000 to 5,000 are pinned (checkpoints). A synced node refuses any fork from before the newest pinned block, however much mining power is behind it, and a new node refuses any other block at a pinned height. Updating a server to it keeps its blockchain: no re-sync.
5. `fiercoin-enforce-checkpoints.patch` (0.21.4.2): a node that was fed a fake branch before it had a pinned block drops that branch as soon as the pinned block arrives, and counts as "still syncing" until its chain has the newest pinned block. Updating keeps the blockchain here too.
6. `fiercoin-pin5500.patch` (0.21.4.3): block 5,500 is pinned too, so this server refuses any fork from before block 5,500. Updating keeps the blockchain here too.
7. `fiercoin-attribution.patch` (0.21.4.4): the copyright lines name the Litecoin Core developers next to FierCoin's, and the links point to the project's real pages instead of `fiercoin.org` and `github.com/fiercoin-project` (which the project doesn't own).
8. `fiercoin-regtest-ports.patch` (0.21.4.4): the private test network (regtest) gets its own ports, 29444 and 29443, instead of Litecoin's 19444 and 19443. The real network still uses 29333.

The last two patches don't change the coin's rules, so a 0.21.4.4 node and a 0.21.4.3 node work together like before.

**Updating from 0.21.4.3** keeps the blockchain and the welcome wallet. The old server programs were built on Ubuntu with Ubuntu's own libraries, so they kept the welcome wallet with a newer version of its database (Berkeley DB 5.3). 0.21.4.4 uses version 4.8, like the home nodes and the PC wallet. It opens a wallet the old programs made, but only if the old node closed it properly. The installer takes care of that: it stops the old node normally before it puts the new programs in place. Afterwards, `https://<ip-with-dashes>.sslip.io/api/status` shows `"version":"/FierCoinCore:0.21.4.4/"`, so you can check the update from any browser.

If the old node didn't get to close the wallet (for example, a power cut during the update), 0.21.4.4 won't start. Then put 0.21.4.3 back once with the installer from before this update, and run the normal command again:

```sh
curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/3d5d6abf195552013d8f12e0ac8e9573ca9ca5a9/fiercoin-release/server/install.sh | FIERCOIN_BASE=https://raw.githubusercontent.com/NEST4FIER/gittest/3d5d6abf195552013d8f12e0ac8e9573ca9ca5a9/fiercoin-release/server/bin bash
```

This way back only works on Ubuntu 24.04. The 0.21.4.3 programs need libraries that Ubuntu 26.04 no longer has, and that older installer refuses to run there. So if a server still runs 0.21.4.3, it's safest to update FierCoin before you upgrade Ubuntu (updating it afterwards works too, as long as the old node was closed properly). If you're already on 26.04 and the node won't start, don't delete anything in `/var/lib/fiercoin` (the welcome wallet is in there): ask for help first.

Friends who want to help can run a home node (`../home-node/`), one command on a Raspberry Pi or an old PC. It's the node only, without the website, and it never installs on a computer that has this server on it.

The node is built with UPnP (`--with-miniupnpc --enable-upnp-default`), built in like its other libraries. A cloud server has no router to open, so UPnP finds nothing there, and that's fine: the installer opens port 29333 in the server's firewall. `../BUILD-NOTES.md` has the build steps. `fiercoin-keeper` is a plain bash script. `SHA256SUMS` lets the installer check the files.
