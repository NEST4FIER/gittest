# How to rebuild FierCoin from source

FierCoin is Litecoin Core v0.21.4 plus eight patches, applied in this order:

1. `fiercoin-changes.patch` makes the coin itself: name, genesis block, addresses, consensus rules and the built-in miner.
2. `fiercoin-network.patch` builds in the seed node, so every app finds the network by itself. It only applies on top of the first patch.
3. `fiercoin-tipage.patch` makes a node count as "still syncing" only if its newest block is over 30 days old.
4. `fiercoin-checkpoints.patch` pins blocks 1,000 to 5,000 (checkpoints) and sets the chain's minimum work. A synced node refuses any fork from before block 5,000, and a new node refuses any other block at those five heights. (It made version 0.21.4.1.)
5. `fiercoin-enforce-checkpoints.patch` applies the checkpoints to side branches a node already holds when a pinned block arrives, so a fake branch fed to a new node before it had the pin can't keep it. It also makes this version 0.21.4.2.
6. `fiercoin-pin5500.patch` pins block 5,500 (the last confirmed block far enough back at release time). It updates the minimum chain work and transaction stats for block 5,500, and makes this version 0.21.4.3.
7. `fiercoin-attribution.patch` changes no rules, only what the programs say about themselves, and makes this version 0.21.4.4.
   - **Credit.** The copyright line now names the Litecoin Core developers next to FierCoin's, and 34 Litecoin source files get their original copyright line back (the renaming in the first patch had changed them).
   - **Links.** The website, bug report and source code links now point to the project's real pages. Before, they pointed to `fiercoin.org` and `github.com/fiercoin-project`, which the project doesn't own.
   - **The wallet window's "organization domain"** (`QAPP_ORG_DOMAIN`) becomes `nest4fier.github.io` too. Only a Mac wallet would use it, to name its settings file, and there is none. On Windows the wallet keeps its settings in the registry under `HKCU\Software\FierCoin\FierCoin-Qt`, which doesn't change, so an upgraded wallet keeps them.
8. `fiercoin-regtest-ports.patch` gives the private test network (regtest) its own port numbers: 29444 (P2P), 29443 (RPC) and 29445 (incoming Tor). Before, they were Litecoin's (19444, 19443 and 19444), so a FierCoin test network and a Litecoin test network on one computer could block each other. The real network is not changed. It is also part of version 0.21.4.4.

```sh
git clone --depth 1 --branch v0.21.4 https://github.com/litecoin-project/litecoin fiercoin
cd fiercoin
git apply /path/to/fiercoin-changes.patch
git apply /path/to/fiercoin-network.patch
git apply /path/to/fiercoin-tipage.patch
git apply /path/to/fiercoin-checkpoints.patch
git apply /path/to/fiercoin-enforce-checkpoints.patch
git apply /path/to/fiercoin-pin5500.patch
git apply /path/to/fiercoin-attribution.patch
git apply /path/to/fiercoin-regtest-ports.patch
git add -A && git write-tree   # must print ada00e6302ffcd774ec8f253c1d166a8f5779076
git -c user.name=build -c user.email=build@localhost commit -qm "FierCoin 0.21.4.4"
git tag -a v0.21.4.4 -m "FierCoin 0.21.4.4"
```

`git write-tree` prints a fingerprint of the patched source. If it matches the one above, your source is exactly the released one.

The commit and the annotated tag make every build report exactly `v0.21.4.4`. Without them, the version gets a commit hash, `-dirty` or `-unk` added.

## Windows installer (cross-compiled on Ubuntu 24.04)

```sh
sudo apt install build-essential libtool autotools-dev automake pkg-config bsdmainutils \
  python3 curl g++-mingw-w64-x86-64-posix nsis
sudo update-alternatives --set x86_64-w64-mingw32-gcc /usr/bin/x86_64-w64-mingw32-gcc-posix
sudo update-alternatives --set x86_64-w64-mingw32-g++ /usr/bin/x86_64-w64-mingw32-g++-posix
cd depends && make HOST=x86_64-w64-mingw32 NO_ZMQ=1 -j4 && cd ..
./autogen.sh
CONFIG_SITE=$PWD/depends/x86_64-w64-mingw32/share/config.site ./configure --prefix=/ \
  --disable-tests --disable-bench --disable-zmq --with-miniupnpc --enable-upnp-default
make -j4 && make deploy   # produces fiercoin-0.21.4.4-win64-setup.exe
```

UPnP is built in and on by default, like in the shipped wallet. That's how the wallet opens port 29333 on the user's router by itself, so other computers can connect to it without any port forwarding.

- Don't add `NO_UPNP=1` to the `depends` line. Without it, `depends` builds miniupnpc.
- `--with-miniupnpc` makes `configure` stop with an error if miniupnpc is missing, instead of quietly building without it.
- `--enable-upnp-default` turns UPnP on by default. In the finished wallet, Settings > Options > Network > "Map port using UPnP" is ticked.

If the `libfmt` 7.1.3 download fails, make the archive from git. It matches the expected hash `5cae7072…`:

```sh
git clone --depth 1 --branch 7.1.3 https://github.com/fmtlib/fmt fmt-src
git -C fmt-src archive --format=tar --prefix=fmt-7.1.3/ HEAD | gzip -n > depends/sources/7.1.3.tar.gz
```

**Before it goes on the website**, run the tests in `tests/windows-installer/` (their README says how). They check every program for the exact version, the credit and the links, and test the new wallet with the nodes and wallets people use today. Then put it in `fiercoin-site/download/` as `FierCoin-Setup-Windows.exe` in a pull request: the check `Test FierCoin Windows wallet` installs it on real Windows over the published one and syncs the live chain.

In that same pull request, for every new version:

1. `fiercoin-site/download/SHA256SUMS.txt`: replace the installer's line with the output of `sha256sum FierCoin-Setup-Windows.exe` (run it in that folder).
2. `.github/workflows/fiercoin-windows-wallet-test.yml`: set `WALLET_VERSION` to the new version. The check fails until it matches.
3. The guide: in `FierCoin-Guide.txt` (here), change the version at the top ("Guide for FierCoin …") and on the line "FierCoin version: … (the PC wallet)". Copy the file over `fiercoin-site/download/FierCoin-Guide.txt` and replace that file's line in `SHA256SUMS.txt`. Then rebuild the printable guide (`printable-guide/README.md` says how: it also writes the website's PDF and its line in `SHA256SUMS.txt`).
4. `fiercoin-site/index.html`: if the installer's size changed, change the size shown next to the download.

Then check the list with `cd fiercoin-site/download && sha256sum -c SHA256SUMS.txt`: every line must say `OK`.

If the check `Test FierCoin Windows wallet` fails with "no FierCoin node could be reached from here", GitHub's machine couldn't reach the seed node. That says nothing about the installer: run the check again once the seed node answers.

## Android app (cross-compiled on Ubuntu 24.04)

`android-app/README.md` has the commands. Build the node from the same tagged commit, and apply `depends-libfmt-android.patch` to a copy of `depends` outside the source, so the node says exactly `v0.21.4.4`. The two `LDFLAGS` there are for phones with 16 KB memory pages (from app version 0.21.4.4-3 on). Keep the app ID (`org.fiercoin.wallet`) and sign with the same key as the published app, or phones can't update it and keep their wallet. `UNSIGNED=1 ./build.sh` and `sign.sh` let the key's owner sign on their own computer.

**Before it goes on the website**, run the tests in `tests/android-app/` (their README says how). They check every file in the app for the exact version, the credit, the links and the licenses, and run the app's node next to the nodes people use today and on a wallet made by the published app. The new app waits in `android-app/next/` until it has been tried on one phone. The pull request check `Test FierCoin Android app` runs the same tests and syncs the live chain.

## Linux (daemon only)

```sh
sudo apt install build-essential libtool autotools-dev automake pkg-config bsdmainutils python3 \
  libssl-dev libevent-dev libboost-system-dev libboost-filesystem-dev libboost-thread-dev \
  libfmt-dev libdb5.3++-dev libsqlite3-dev libminiupnpc-dev
./autogen.sh && ./configure --without-gui --disable-tests --disable-bench --with-incompatible-bdb \
  --with-miniupnpc --enable-upnp-default && make -j4
```

This build uses Ubuntu's own libraries (miniupnpc among them, for UPnP), so it only runs where they are installed. It also needs glibc 2.38 or newer, like everything compiled on Ubuntu 24.04, which is too new for many home computers. And it keeps wallets with Ubuntu's Berkeley DB 5.3 (`--with-incompatible-bdb`), while the other builds use 4.8. They can open a wallet this build made, but only if this build closed it properly (`server/README.md` explains).

The server's programs in `server/bin` were built this way up to version 0.21.4.3. Since 0.21.4.4 the server uses the portable builds below instead, the same files as the home-node kit's PC programs, so it needs none of Ubuntu's libraries.

## Home-node kit (portable Linux daemons, x86_64 and ARM64)

`home-node/bin/x86_64` and `home-node/bin/aarch64` (Raspberry Pi) are built inside Debian 11. The server's `server/bin/fiercoind` and `fiercoin-cli` are the same x86_64 files.

- **Older C library.** Debian 11 has glibc 2.31, so the programs run on any 64-bit Linux with glibc 2.31 or newer: Debian 11+, Ubuntu 20.04+, and Raspberry Pi OS Bullseye or newer.
- **Static libraries.** Every library comes from `depends` and is linked in statically, with `-static-libstdc++`. Only glibc itself is needed.

On Ubuntu 24.04, as root:

```sh
apt install debootstrap debian-archive-keyring qemu-user-static binutils-aarch64-linux-gnu libc6-arm64-cross
debootstrap --force-check-gpg --keyring=/usr/share/keyrings/debian-archive-keyring.gpg \
  --variant=minbase --arch=amd64 --include=ca-certificates bullseye /srv/bullseye https://deb.debian.org/debian
mount -t proc proc /srv/bullseye/proc && mount --bind /dev /srv/bullseye/dev
chroot /srv/bullseye apt-get install -y build-essential libtool autotools-dev automake pkg-config \
  bsdmainutils python3 curl patch bzip2 xz-utils cmake git g++-aarch64-linux-gnu binutils-aarch64-linux-gnu
cp -a fiercoin /srv/bullseye/build   # the committed and tagged source (above), with depends/sources filled
chroot /srv/bullseye bash -c 'cd /build && for h in x86_64-pc-linux-gnu aarch64-linux-gnu; do
  make -C depends HOST=$h NO_QT=1 NO_ZMQ=1 -j4 && ./autogen.sh &&
  CONFIG_SITE=$PWD/depends/$h/share/config.site ./configure --prefix=/ --disable-tests --disable-bench \
    --disable-zmq --without-gui --enable-reduce-exports --with-miniupnpc --enable-upnp-default \
    LDFLAGS="-static-libstdc++ -static-libgcc" && make -j4 && mkdir -p /out/$h && cp src/fiercoind src/fiercoin-cli /out/$h/ && make distclean
done'
```

Then strip them (`strip`, `aarch64-linux-gnu-strip`), pack them and sign the release (see "The BasicSwap download" below), and put them into the kits from the signed archives ("Into the kits", at the end of that section). That way the kits always hold exactly the signed files.

The programs in `home-node/bin` and `server/bin` today are version 0.21.4.4, built this way from all eight patches: the programs of the signed release in `swap/release/v0.21.4.4`.

To check the result before release:

- **glibc version:** `objdump -T fiercoind | grep -o 'GLIBC_[0-9.]*' | sort -uV | tail -1` must say 2.31 or lower.
- **The ARM64 build:** runs here with `qemu-aarch64-static -L /usr/aarch64-linux-gnu`.
- **The Debian download:** `--force-check-gpg` makes debootstrap stop if it can't check Debian's signatures, instead of going on unchecked.

Two things to know:

- **Boost on Ubuntu 24.04.** Boost 1.70 from `depends` doesn't compile for Linux on Ubuntu 24.04 itself: newer glibc made `PTHREAD_STACK_MIN` a function. That's one more reason to build inside Debian 11. The Windows build isn't affected.
- **The libfmt download.** If it fails, a failed download leaves an empty `depends/sources/download-stamps/.stamp_fetched-libfmt-7.1.3.tar.gz.hash`. That empty file makes `depends` delete a good `7.1.3.tar.gz` before checking it. So after making the archive from git (see above), delete that empty stamp.

## The BasicSwap download (`swap/release/v0.21.4.4`)

BasicSwap downloads FierCoin as one archive per kind of computer. They are the same portable builds as the home-node kit, made from the 0.21.4.4 source (all eight patches), and packed the way BasicSwap expects:

- `fiercoin-0.21.4.4/bin/fiercoind` and `fiercoin-0.21.4.4/bin/fiercoin-cli`
- `fiercoin-0.21.4.4/COPYING` (the license) and `fiercoin-0.21.4.4/README.md`

After the build above, on the same Ubuntu 24.04, as root, from this folder (with the patched source in `fiercoin/`):

```sh
V=0.21.4.4
chroot /srv/bullseye strip /out/x86_64-pc-linux-gnu/fiercoind /out/x86_64-pc-linux-gnu/fiercoin-cli
chroot /srv/bullseye aarch64-linux-gnu-strip /out/aarch64-linux-gnu/fiercoind /out/aarch64-linux-gnu/fiercoin-cli
for pair in x86_64-pc-linux-gnu:x86_64-linux-gnu aarch64-linux-gnu:aarch64-linux-gnu; do
  rm -rf pack && mkdir -p pack/fiercoin-$V/bin
  install -m 755 /srv/bullseye/out/${pair%:*}/fiercoind /srv/bullseye/out/${pair%:*}/fiercoin-cli pack/fiercoin-$V/bin/
  install -m 644 fiercoin/COPYING swap/release/v$V/README.md pack/fiercoin-$V/
  tar --sort=name --mtime='2026-12-12 00:00:00Z' --owner=0 --group=0 --numeric-owner -C pack -cf - fiercoin-$V \
    | gzip -9n > swap/release/v$V/fiercoin-$V-${pair#*:}.tar.gz
done
rm -rf pack
(cd swap/release/v$V && sha256sum fiercoin-$V-*.tar.gz > SHA256SUMS)
```

- **Same archive every time.** The fixed date and owner mean that packing the same programs again gives the same archive, byte for byte.
- **Signing.** `SHA256SUMS` is then signed with the FierCoin Releases key and saved next to it as `SHA256SUMS.asc` (`swap/README.md` says how). BasicSwap only installs an archive whose hash is in that signed list.
- **Check before release.** Both programs must print exactly `v0.21.4.4` for `--version`, pass the glibc check above, and the ARM64 one must start under `qemu-aarch64-static`.

**Into the kits.** Once the release is signed, take the programs out of its archives for the home-node kit and the server, from this folder:

```sh
V=0.21.4.4
gpg --import swap/fiercoin-releases.asc
(cd swap/release/v$V && gpg --verify SHA256SUMS.asc && sha256sum -c SHA256SUMS.asc)
for a in x86_64 aarch64; do
  rm -rf unpack && mkdir unpack
  tar -xzf swap/release/v$V/fiercoin-$V-$a-linux-gnu.tar.gz -C unpack --strip-components=1
  install -m 755 unpack/bin/fiercoind unpack/bin/fiercoin-cli home-node/bin/$a/
done
rm -rf unpack
install -m 755 home-node/bin/x86_64/fiercoind home-node/bin/x86_64/fiercoin-cli server/bin/
(cd home-node/bin && sha256sum aarch64/fiercoind aarch64/fiercoin-cli x86_64/fiercoind x86_64/fiercoin-cli > SHA256SUMS)
(cd server/bin && sha256sum fiercoind fiercoin-cli fiercoin-explorer fiercoin-keeper > SHA256SUMS)
```

Go on after the third line only if `gpg` says "Good signature" with the fingerprint in `swap/README.md`, and `sha256sum` says "OK" for both archives. Their warnings are expected: gpg can't know that you trust the key, and it says it didn't check the separate `SHA256SUMS` file, because `sha256sum` reads the hashes from the signed copy instead. `sha256sum` just skips the signature's own lines. When a pull request changes the kits, the home-node and server checks in `.github/workflows` install them on fresh machines and sync the real network.

## What the patches change

Everything here comes from `fiercoin-changes.patch`, except where it says otherwise.

- **Name and branding.** Litecoin becomes FierCoin, LTC becomes FIRC, and there is a new logo and installer art.
- **Network.**
  - New genesis block: "FierCoin 13/Nov/2026 Regaining our democracy in the USA".
  - New network magic bytes.
  - Ports: P2P 29333, RPC 29332. The private test network (regtest) uses 29444 and 29443 (`fiercoin-regtest-ports.patch`).
  - No DNS seeds.
  - A built-in seed node instead: `68.183.155.121:29333` (New York), plus its IPv6 address. Every app connects to it by itself, then learns about other computers on its own. (`fiercoin-network.patch`: the list is in `src/chainparamsseeds.h`, and `src/chainparams.cpp` turns it on.)
  - Quick fallback to the seed node. With no DNS seeds, a new app tries the seed node after 2 seconds instead of 60, and again whenever it has had no outbound connection for a minute. (`fiercoin-network.patch`, in `src/net.cpp`.)
  - To change the seed nodes, run `contrib/seeds/fiercoin-set-seeds.sh` (also from `fiercoin-network.patch`) with the public IP address of every always-on node you want built in, then rebuild. It replaces the whole list, so include the ones you're keeping. For example, if a second server's address is 203.0.113.10:

    ```sh
    contrib/seeds/fiercoin-set-seeds.sh 68.183.155.121 2604:a880:800:14:0:3:e645:2000 203.0.113.10
    ```

    It adds port 29333, rewrites `contrib/seeds/nodes_main.txt` and `src/chainparamsseeds.h`, and makes sure fixed seeds are on in `src/chainparams.cpp`. A Tor node's `.onion` address works too, given *without* `:29333`, since the script adds the port. Only wallets and nodes that use Tor can reach those, which is not the PC wallet and Android app as they come. The Android app keeps its own copy of the list (`SEEDS` in `android-app/src/org/fiercoin/wallet/Node.java`), so change it there too.
  - UPnP is on by default in the Windows wallet, the server and the home nodes. That comes from the build steps above (`--enable-upnp-default`), not from a patch.
- **Syncing.** A node only counts as "still syncing" if its newest block is over 30 days old, instead of 24 hours. A node that's still syncing stops sharing the chain and handing out mining jobs, and a young network can go quiet for a while. (`fiercoin-tipage.patch`, in `src/validation.h`.)
- **Addresses.** `firc1…` (bech32), `F…` (legacy), `f…` (script).
- **Consensus.**
  - Scrypt proof of work, 2.5-minute blocks, 50 FIRC reward halving every 840,000 blocks (84M max).
  - Difficulty retargets every 24 blocks (1 hour).
  - SegWit and Taproot are active from the start, and MWEB is disabled.
- **Miner.** Built-in CPU miner: the `setgenerate` / `getgenerate` RPCs and the `-gen`, `-genaddress` and `-genproclimit` options.
- **Build fixes for GCC 13.** Missing `<limits>` includes (in `fs.cpp` and Qt) and the mingw TOUCHINPUT clash in Qt.
- **Checkpoints** (`fiercoin-checkpoints.patch`, version 0.21.4.1; `fiercoin-pin5500.patch` adds block 5,500 in version 0.21.4.3):
  - **Pinned blocks.** Blocks 1,000, 2,000, 3,000, 4,000, 5,000 and 5,500 are pinned in `src/chainparams.cpp`.
  - **Minimum chain work.** `nMinimumChainWork` is the work of the chain up to the newest pinned block, 5,500. A new node won't download blocks from a chain with less work.
  - **The block at a checkpoint must be the pinned one.** Litecoin on its own only refuses forks from below the last checkpoint once the node already has it, so it doesn't protect a new node from peers that offer a different history. A small check in `ContextualCheckBlockHeader` (`src/validation.cpp`) refuses any other block at a checkpoint height ("checkpoint-mismatch").
  - **Unchanged.** `defaultAssumeValid` stays empty, so every signature is still checked: the chain is small.
  - **Turning them off.** `-checkpoints=0` turns both checks off, as before.
- **Side branches between checkpoints** (`fiercoin-enforce-checkpoints.patch`, version 0.21.4.2). In 0.21.4.1 a new node could get stuck: if a peer fed it a fake branch that forked between two pinned blocks (say at 4,500) and had more work than the real chain, the node stayed on it even after it got block 5,000. Litecoin checks checkpoints only on headers it hasn't seen yet, and picks the chain with the most work.
  - **Marking.** When a pinned block's header arrives, the node marks every block it already holds that isn't on the way to that pinned block (or after it) as invalid, moves off such a branch and saves the result (`EnforceCheckpoints` in `src/validation.cpp`). The same check runs at every start, so a node fooled before it upgraded repairs itself.
  - **Still syncing until the newest pin.** A node whose chain doesn't contain the newest pinned block counts as "still syncing". So it doesn't pass that chain on, announce it, or hand out mining jobs on it.
  - **Asking everyone.** Until then it also asks every peer for headers once, not just one. (Only the usual one counts as the sync peer, so once the node has the pin, Litecoin's headers-sync timeout works as before.) And when none of its outbound peers can give it the pinned chain, it downloads blocks from any peer that showed it that chain, even one that connected to it. It's back on the real chain within a second of meeting one honest node.
  - **Not held up by peers that keep blocks back.** Peers that connect in, show the pinned headers and then don't send the blocks they're asked for, or send them very slowly, can't slow a sync down.
    - While an outbound peer that could serve the blocks has shown the pinned chain, or is still sending headers on the way to it (for up to a minute), the node doesn't ask peers that connected in for blocks below the pin, just like 0.21.4.1. As soon as such a peer has shown the pinned chain, blocks already asked of other peers go to it instead.
    - Outbound peers that would never be asked for those blocks (no `NODE_WITNESS`, or pruned) don't count.
    - A peer asked for blocks while the node lacks the pin must send each one within 30 seconds of the request (sending them one by one doesn't restart the clock), or it's disconnected and another peer gets them. After that, peers from the same network group are asked only when no idle peer from another group could take the blocks.
  - **Dropping the attacker.** An outbound peer whose best chain forks below the newest pin is disconnected. It isn't banned: it may only have passed on what it was given.
  - **Safe if the power goes.** The node leaves the branch 10 blocks at a time, so its memory use stays small however big the fake blocks are. It saves its coins, forced to disk (LevelDB's memory table included), before it sets any invalid mark. So a crash or power cut during the repair never leaves a node that won't start, and if the saved coins ever point at a block of such a branch anyway, the node still starts and finishes the repair. A stop request during a long repair stops it between steps; the next start finishes it.
  - **Disk errors.** A failed write to the coin database stops the node at once, without saving anything more, during the repair or at any other time: a normal shutdown at that point would save a wrong coin set. The next start completes or redoes what was being written.
  - **No undo.** `reconsiderblock` can't bring back a block that forks below the pin. Such a branch also doesn't trigger the "We do not appear to fully agree with our peers" warning.
  - **Turning it off.** `-checkpoints=0` turns all of this off. `reconsiderblock` then brings back blocks that a run with checkpoints marked. A node whose saved coins sit on such a marked block still starts with `-checkpoints=0`; it stays there until a chain with more work arrives, or until it starts with checkpoints again.
  - **After upgrading.** Short stale branches from before the last pin (they happen naturally) now show as "invalid" in `getchaintips`, and the log gets one "EnforceCheckpoints: ... marked N block index entries" line. That's expected.

## Refreshing the checkpoints for a new release

Each release can pin more blocks. Use blocks that are a few hundred deep, and take every value from a node that has the full chain:

```sh
fiercoin-cli getblockhash 6000                                       # the block to pin
fiercoin-cli getblockheader $(fiercoin-cli getblockhash 6000) | grep chainwork
fiercoin-cli getchaintxstats 4000 $(fiercoin-cli getblockhash 6000)  # time, txcount, txrate
```

1. **Pin the new block.** Add it to `checkpointData`.
2. **Update the minimum work.** Set `nMinimumChainWork` to its `chainwork`.
3. **Update the transaction stats.** Set `chainTxData` from `getchaintxstats`.
4. **Raise the version.** Bump `_CLIENT_VERSION_BUILD` in `configure.ac`.
5. **Test before release:**
   - **Fresh sync.** A fresh node with the new values syncs the real chain from a node that has it. Watch for `"initialblockdownload": false` at the end.
   - **A fake block.** A different block at the new height is refused with "checkpoint-mismatch". Mine one locally on a copy of the chain: `invalidateblock`, then `generatetoaddress`. Then hand its header to the new node with `submitheader`.
   - **The patch file.** Make it with `git diff`, never by hand, and check that all the patches apply to a fresh Litecoin v0.21.4 checkout with `git apply`, in the order at the top. A hand-edited patch can have wrong line counts: `git apply` then refuses it, and `patch` applies only part of it without an error.
   - **A fake side branch.** Run `tests/side-branch/run-all.sh` (its README says how). It checks that a node fed a heavier fake branch before it had a pinned block leaves it, in every order the blocks can arrive, and after a crash.
6. **Tag the release.** Commit the release changes, then tag that commit with an annotated tag (for example `git tag -a v0.21.4.5 -m ...`). Building from that clean, tagged commit makes the version read exactly that, instead of `-unk`, `-dirty` or a commit hash.
