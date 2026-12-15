# Windows installer tests

These tests check a Windows wallet installer (`fiercoin-…-win64-setup.exe`, built as `../../BUILD-NOTES.md` says) before it goes on the website as `FierCoin-Setup-Windows.exe`. They answer two questions:

1. **Does it say the right things?** The exact version, the credit to the Litecoin Core developers, the project's real links, and none of the old links (`fiercoin.org`, `fiercoin-project`).
2. **Is it safe to hand to people who already use FierCoin?** It must work with the nodes that run today, open the wallets people already have, and install cleanly over the version they have.

They run on Linux. The Windows programs run with Wine. Nothing goes out to the internet: every node only talks to `127.0.0.1`.

## What each script checks

| Script | What it does | The new installer must |
|---|---|---|
| `check-installer.py` | Unpacks the installer and reads every program, every other file and the installer's own text. With Wine, also runs the command-line programs. | say exactly `v<version>` everywhere (no commit hash, `-dirty` or `-unk`), credit "The FierCoin Core and Litecoin Core developers", carry the project's real links, and hold no old link anywhere |
| `compat.sh` | Runs the Windows node next to a released Linux node (by default the signed 0.21.4.3 release, the version the server and home nodes ran before 0.21.4.4). On a private test network the Linux node mines a chain and the two send coins both ways. Then each opens a copy of the other's wallet file. Then they connect with the real network's settings. | sync the chain, pay and get paid, mine a block the old node accepts, read the old node's wallet file and write one the old node can read, and stay connected |
| `upgrade.sh` | Installs the old installer, makes a wallet with coins, installs the new installer over it, puts the old version back for a moment (as someone might who changes their mind), then uninstalls. | report the new version (also in Windows' list of apps), open the old wallet by itself with the same seed and coins, be able to spend them, leave the chain and the wallet in a state the old version can still read, and leave the wallet alone when uninstalled |
| `upgrade-window.sh` | The same through the wallet window, on a hidden screen, with the data in a folder the user chose. Takes pictures. | find the chosen folder by itself (no first-run "Welcome" screen), show the same wallet and coins, open Help > About from the menu, and change nothing in the registry but the version and the link |

`run-all.sh` runs them all and prints one line per test.

## How to run them

On Ubuntu 24.04:

```sh
sudo dpkg --add-architecture i386 && sudo apt update
sudo apt install p7zip-full wine64 wine32:i386 xvfb xdotool openbox imagemagick
```

(32-bit Wine is needed because the first stage of the installer is a 32-bit program.)

```sh
./run-all.sh /path/to/FierCoin-Setup-Windows.exe /path/to/fiercoin-0.21.4.4-win64-setup.exe 0.21.4.4
```

The first file is the installer people have today: take it from `fiercoin-site/download` on the website's branch. The second is the new one. The tests take about 10 minutes. Every line that starts with `FAIL` is a problem. The logs and the pictures are in `$WORK` (`~/fiercoin-windows-installer-test` unless you set it).

Then look at `$WORK/window/pictures/new-about.png`. It is the wallet's own About window: check the version, the credit line and the two links with your own eyes.

To run one test alone:

```sh
python3 check-installer.py NEW-INSTALLER.exe 0.21.4.4
./compat.sh NEW-INSTALLER.exe
./upgrade.sh OLD-INSTALLER.exe NEW-INSTALLER.exe 0.21.4.4
./upgrade-window.sh OLD-INSTALLER.exe NEW-INSTALLER.exe 0.21.4.4
```

By default the tests use the Linux programs of the signed 0.21.4.3 release (`../../swap/release/v0.21.4.3`), unpacked into `$WORK/linux-0.21.4.3` the first time. `NODE` and `CLI` choose another Linux `fiercoind` and `fiercoin-cli` to test against (`env.sh`), for example the home-node kit's 0.21.4.4 (`../../home-node/bin/x86_64`). The nodes use the ports 29810-29862.

## What these tests don't cover

- **Real Windows and the real network.** Wine is not Windows, and these tests stay off the internet. The pull request check `Test FierCoin Windows wallet` (`.github/workflows/fiercoin-windows-wallet-test.yml`) installs the installer on real Windows machines, upgrades over the published one, and syncs the live chain from the real network.
- **The rules of the coin.** Whether two versions agree on every rule is a question for the source code, not for a short test. Compare the patches in `../..` (`BUILD-NOTES.md` lists what each one changes).
- **Mining and the first-run screens** in the wallet window.

## Two things to know about Wine

- Ubuntu 24.04's Wine (9.0) crashes at start when `TMPDIR` is set. `env.sh` unsets it.
- If one Wine program runs without a screen (`DISPLAY`) while others use one, Wine stops drawing windows until it restarts. That is why `upgrade-window.sh` sets the screen once, before its first Wine program.
