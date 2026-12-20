# Windows installer tests

These tests check a Windows wallet installer (`fiercoin-…-win64-setup.exe`, built as `../../BUILD-NOTES.md` says) before it goes on the website as `FierCoin-Setup-Windows.exe`. They answer two questions:

1. **Does it say the right things?** The exact version, the credit to the Litecoin Core developers, the project's real links, and none of the old links (`fiercoin.org`, `fiercoin-project`).
2. **Is it safe to hand to people who already use FierCoin?** It must work with the nodes that run today, open the wallets people already have, and install cleanly over the version they have.

They run on Linux. The Windows programs run with Wine. Nothing goes out to the internet: every node only talks to `127.0.0.1`.

## What each script checks

| Script | What it does | The new installer must |
|---|---|---|
| `check-installer.py` | Unpacks the installer and reads every program, every other file, the installer's and the uninstaller's own text, and the "file details" Windows shows for each of them, in every language they are written in. It also looks inside packed (zlib and gzip) data, such as the wallet window's translations, and inside data packed again within that. Then it runs the command-line programs with Wine. | say exactly `v<version>` everywhere (no commit hash, `-dirty` or `-unk`), credit "The FierCoin Core and Litecoin Core developers", carry the project's real links, hold no old link anywhere, and hold each file once. The installer and the uninstaller must be whole: their own damage check (the CRC Windows checks before it runs them) is on and matches, and nothing follows the installer's packed files but a code signature. A program it doesn't know (also in `$PLUGINSDIR`, the installer's own helper folder), or a packed file or PDF it can't look inside, is a `FAIL` too: nothing is skipped without a word |
| `compat.sh` | Runs the Windows node next to a released Linux node (by default the signed 0.21.4.3 release, the version the server and home nodes ran before 0.21.4.4), which must be older than the new wallet. On a private test network the Linux node mines a chain and the two send coins both ways. Then each opens a copy of the other's wallet file. Then they connect with the real network's settings. | sync the chain, pay and get paid, mine a block the old node accepts, read the old node's wallet file and write one the old node can read, finish the handshake (each node must know the other by its version) and stay connected |
| `upgrade.sh` | Installs the old installer, makes a wallet with coins, installs the new installer over it, puts the old version back for a moment (as someone might who changes their mind), then uninstalls. At every step it checks which version answers. | report the new version (also in Windows' list of apps), open the old wallet by itself with the same seed and coins, be able to spend them, leave the chain and the wallet in a state the old version can still read, and leave the wallet and the rest of the data folder unchanged when uninstalled |
| `upgrade-window.sh` | The same through the wallet window, on a hidden screen, with the data in a folder the user chose. Takes pictures. | find the chosen folder by itself (no first-run "Welcome" screen), show the same wallet and coins, open Help > About from the menu, and change nothing in the registry but the version and the link |

Both upgrade tests stop at once if the "old" installer is not older than the new version: an upgrade from a version to itself proves nothing. For the same reason `compat.sh` stops at once if its Linux node is not older than the new wallet: the new wallet must be tested against a version people run today.

`run-all.sh` runs them all and prints one line per test.

## How to run them

On Ubuntu 24.04:

```sh
sudo dpkg --add-architecture i386 && sudo apt update
sudo apt install p7zip-full wine wine64 wine32:i386 xvfb xdotool openbox imagemagick
```

(32-bit Wine is needed because the first stage of the installer is a 32-bit program. On Ubuntu 24.04, `p7zip-full` brings 7-Zip 23. Older Ubuntu versions bring p7zip 16.02, which can't unpack the uninstaller, so `check-installer.py` then fails "the uninstaller is there": install 7-Zip 23 or newer there.)

```sh
./run-all.sh /path/to/FierCoin-Setup-Windows.exe /path/to/fiercoin-0.21.4.4-win64-setup.exe 0.21.4.4
```

The first file is the installer people have today: take it from `fiercoin-site/download` on the website's branch. The second is the new one. The paths may be relative. The tests take about 10 minutes. Every line that starts with `FAIL` is a problem. The logs and the pictures are in `$WORK` (`~/fiercoin-windows-installer-test` unless you set it). Each test deletes and remakes its own subfolder there (`compat`, `upgrade` and `window`). It won't delete such a folder if these tests didn't make it: it stops and asks you to move that folder away.

Then look at `$WORK/window/pictures/new-about.png`. It is the wallet's own About window: check the version, the credit line and the two links with your own eyes.

To run one test alone:

```sh
python3 check-installer.py NEW-INSTALLER.exe 0.21.4.4            # add --no-run to only read the files, without Wine
./compat.sh NEW-INSTALLER.exe
./upgrade.sh OLD-INSTALLER.exe NEW-INSTALLER.exe 0.21.4.4
./upgrade-window.sh OLD-INSTALLER.exe NEW-INSTALLER.exe 0.21.4.4
```

By default the tests use the Linux programs of the signed 0.21.4.3 release (`../../swap/release/v0.21.4.3`), unpacked into `$WORK/linux-0.21.4.3` the first time. `NODE` and `CLI` choose another Linux `fiercoind` and `fiercoin-cli` to test against (`env.sh`): a full path, a path from the folder you start in, or a program's name on your `PATH`. It must be older than the new wallet, so the home-node kit's 0.21.4.4 can't test a 0.21.4.4 wallet. The nodes use the ports 29810-29862 on `127.0.0.1`.

## What these tests don't cover

- **Real Windows and the real network.** Wine is not Windows, and these tests stay off the internet. The pull request check `Test FierCoin Windows wallet` (`.github/workflows/fiercoin-windows-wallet-test.yml`) installs the installer on real Windows machines, syncs the live chain from the real network, and starts the wallet window program on a private test network. It tests an upgrade only when the pull request brings a new installer: it installs the published one first and the new one over it. When the two are the same version, it installs that version twice and shows a "Not an upgrade" warning on the pull request's page. It doesn't look at the window itself: only `upgrade-window.sh` does that, with Wine.
- **The rules of the coin.** Whether two versions agree on every rule is a question for the source code, not for a short test. Compare the patches in `../..` (`BUILD-NOTES.md` lists what each one changes).
- **The installer's own screens.** Every test installs silently (`/S`), so nobody clicks through the installer's pages here.
- **Installing while the wallet is open.** The tests always close the wallet first, as people should. If the wallet is still running, Windows won't let the installer replace its files. The installer then shows "Error opening file for writing": close FierCoin and click Retry, never Ignore.
- **The About text in other languages.** The checks read the English credit line. The translations are the wallet window's own (`.qm` files); the checker only makes sure none of them holds an old link.
- **Mining and the first-run screens** in the wallet window.

## Three things to know about Wine

- Ubuntu 24.04's Wine (9.0) crashes at start when `TMPDIR` is set. `env.sh` unsets it.
- If one Wine program runs without a screen (`DISPLAY`) while others use one, Wine stops drawing windows until it restarts. That is why `upgrade-window.sh` sets the screen once, before its first Wine program.
- Wine normally adds a menu entry and icons to your Linux desktop for every program it installs. `env.sh` turns that off (`winemenubuilder.exe=d`), so the tests leave your desktop as it was.
