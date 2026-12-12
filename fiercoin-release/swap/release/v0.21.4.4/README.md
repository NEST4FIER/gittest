# FierCoin 0.21.4.4 for Linux (node programs only)

This archive holds the two FierCoin programs that run a node from the command line. There is no graphical wallet in it.

- `bin/fiercoind`: the node itself, with its wallet.
- `bin/fiercoin-cli`: the tool that sends commands to a running node.

They are the programs BasicSwap downloads when FierCoin is added to it. They also work on their own.

## What it runs on

64-bit Linux with glibc 2.31 or newer. That means Debian 11, Ubuntu 20.04, Raspberry Pi OS Bullseye (64-bit), or anything newer.

- `fiercoin-0.21.4.4-x86_64-linux-gnu.tar.gz` is for regular PCs.
- `fiercoin-0.21.4.4-aarch64-linux-gnu.tar.gz` is for a Raspberry Pi 3, 4 or 5 and other ARM64 computers.

Every other library is built in. There are no programs for Windows or macOS in this release.

## Check the download

`SHA256SUMS.asc`, next to the archives, lists the SHA-256 hash of each archive and is signed with the FierCoin Releases key:

    A788 AC66 A0EB A187 FF95  0AD7 9AA6 9F24 0069 FD32

    gpg --import fiercoin-releases.asc
    gpg --verify SHA256SUMS.asc
    sha256sum --ignore-missing -c SHA256SUMS.asc

The first check must say "Good signature" and show the fingerprint above. The second must say "OK" for the archive you downloaded.

## Where the source is

FierCoin is Litecoin Core v0.21.4 plus eight patches. The patches and the exact build steps are in `BUILD-NOTES.md` at:

    https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release

Applying the patches to Litecoin Core v0.21.4 gives the source tree with this fingerprint (`git write-tree`):

    ada00e6302ffcd774ec8f253c1d166a8f5779076

These programs were built from exactly that source, inside Debian 11.

## License

MIT, the same as Litecoin Core and Bitcoin Core. See `COPYING`.
