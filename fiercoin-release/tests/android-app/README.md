# Android app tests

These tests check a FierCoin Android app (`.apk`, built as `../../android-app/README.md` says) before it goes on the website as `FierCoin-Android.apk`. They answer two questions:

1. **Does it say the right things?** The exact version, the credit to the Litecoin Core developers, the project's real links, none of the old links (`fiercoin.org`, `fiercoin-project`), and complete license files.
2. **Is it safe to hand to people who already use the app?** It must update the published app in place, work with the nodes that run today, and open the wallets people already have on their phones.

They run on an ordinary Linux computer. The app's node is an ARM64 Android program: QEMU runs it on Android's own system files (taken from Google's Android 9 system image), in the app's data folder, with the options the app gives it (read from `NodeService.java`). So the node runs here as it does on a phone. Nothing goes out to the internet, except in `live.sh`.

## What each script checks

| Script | What it does | The new app must |
|---|---|---|
| `check-apk.py` | Reads every file in the app (as plain text and as UTF-16, both byte orders) and the app file itself. Reads the app's ID, version and signature. Runs the node and reads what it prints. With `--older-than`, compares it with the published app. | have the app ID `org.fiercoin.wallet`, a higher version number than the published app, the same permissions (from 0.21.4.4-3 on, one more for Android 8 and 9, to save backups in Downloads); a node that says exactly `v<version>` (no commit hash or `-dirty`), credits "The FierCoin Core and Litecoin Core developers" and carries the real links; no old link anywhere; FierCoin's MIT license and the complete qrcode-generator and jsQR licenses; from 0.21.4.4-3 on, the code that `restore.sh` and `damaged.sh` test, and libraries that fit every phone, with memory pages of 4 KB or 16 KB; if signed, FierCoin's own certificate |
| `compat.sh` | Runs the app's node next to a released Linux node (by default the signed 0.21.4.3 release, the version the server and home nodes ran before 0.21.4.4). On a private test network the Linux node mines a chain and the two send coins both ways. Then each opens a copy of the other's wallet file. Then they connect with the real network's settings. | sync the chain, make its wallet the way the app does, pay and get paid (the normal Send and the PSBT way), mine blocks the old node accepts (also with the app's built-in miner), look things up for the in-app explorer, read the old node's wallet file and write one the old node can read, and stay connected |
| `upgrade.sh` | Does what an update does on a phone: the published app's node makes the wallet "phone" (with coins and a history), then the new app's node starts on the same data folder. Then the old node starts once more on what the new one wrote. | open the old wallet by itself with the same seed, address, coins and history, spend the coins, mine into the wallet, restart cleanly, and change no file format |
| `restore.sh` | Restores a backup next to other wallets with coins, with the app's node and the app's own code for the wallets' folders (`WalletFolders.java`, from the source, not from the app file). There are five phones. The first saves the backup in Downloads and restores it from there, with this version (its code for Android 8 and 9). On two others an older version did it, which hid the other wallets (on one of them, one of the hidden wallets is damaged; on the other, it had also made a new, empty wallet `phone`). On the fourth, wallets have the names of the node's own folders. The last one has only files. | save the whole backup or none, and never over another one; list every wallet after the restore and after a restart, each with its coins and its address; bring hidden wallets back, even a damaged one, also after the node was cut off in the middle, and start even then or if the node's list of wallets to open was left empty; never move anything else, overwrite a wallet, or touch the folder while a node uses it; go on where it was cut off |
| `damaged.sh` | Damages one of two wallets with coins, in four ways (in its middle, at its beginning, only one key in it, and its file is gone). Then it turns FierCoin on, with the app's node and the app's own code for its start (`NodeProcess.java` and `WalletFolders.java`, from the source, not from the app file). On two more phones the node can't start for another reason (the storage is full, another program has its port, or the list of its blocks is damaged), crashes, or is turned off. | run on the second try, and on the first one from then on, with the healthy wallet's coins and address; find the damaged wallet too, so that the app can name it; leave its file as it is; restore a backup of it; never try more than twice, and say why the node doesn't start; not start it at all with a full storage, and not again after it has worked or was turned off |
| `live.sh` | Needs the internet. Runs the node with the app's own options and seed nodes (from `Node.java`). With the published app too, that app's node also syncs the real chain, and the new node then takes over its folder: once after the old one was turned off, once after it was cut off while running (Android does that when somebody updates without turning FierCoin off). | join the real network, sync past block 5,500, have the pinned blocks 5,000 and 5,500, refuse two fake block headers, and make the app's wallet with a `firc1` address; on the published app's data, start without a complaint and have the same newest block, wallet seed and address, both times |

`run-all.sh` runs them all and prints one line per test.

## How to run them

On Ubuntu 24.04:

```sh
sudo apt install qemu-user-static unzip e2fsprogs python3 curl default-jdk-headless
./setup.sh
```

`setup.sh` downloads Google's Android 9 system image once (about 430 MB, checked against a fixed checksum) and takes out of it only what a program like the node needs (Android's program loader, its libraries, time zones and character tables). Without `qemu-user-static` installed, it also takes QEMU from Debian's package.

```sh
./run-all.sh /path/to/FierCoin-Android.apk /path/to/new-app.apk 0.21.4.4-3
```

The first file is the app people have today: take it from `fiercoin-site/download` on the website's branch. The second is the new one (signed or not). The last word is the new app's version: its node's version, and `-2`, `-3`... for a newer app around the same node. The tests take about 4 minutes. Every line that starts with `FAIL` is a problem. The logs are in `$WORK` (`~/fiercoin-android-app-test` unless you set it). `LIVE=1 ./run-all.sh ...` also runs `live.sh`, which can take up to 45 minutes.

To run one test alone:

```sh
python3 check-apk.py NEW.apk 0.21.4.4-3 --older-than PUBLISHED.apk
./compat.sh NEW.apk
./upgrade.sh PUBLISHED.apk NEW.apk
./restore.sh NEW.apk
./damaged.sh NEW.apk
./live.sh NEW.apk PUBLISHED.apk
```

Once the owner has signed the app, run `python3 check-apk.py SIGNED.apk 0.21.4.4-3 --signed` again: it then also checks that the app is signed with FierCoin's own certificate, which phones need to accept it as an update. (With `apksigner` installed, from Android's build tools, it checks the signature itself too.)

`NODE` and `CLI` choose another Linux `fiercoind` and `fiercoin-cli` to test against (`env.sh`). The nodes use the ports 29870-29899 on `127.0.0.1`.

## What these tests don't cover

- **A real phone.** QEMU runs the node program, not the app's screens (`../../mesh-gateway/wallet-browser.test.js` tests those in a browser), buttons, camera, notifications or battery use. Before the app goes on the website, install it on one phone over the published app (Android keeps the app's data), and check that Settings > Apps > FierCoin shows the new version, that the wallet and its coins are there, and that the node syncs. `restore.sh` and `damaged.sh` check in the source that the app uses this code to start the node, but only a phone shows that it works there (0.21.4.4-3 was tried on a virtual Android 9 phone).
- **A really full storage.** `damaged.sh` only pretends that it is full, because a small disk needs an administrator. With the app's node and code on a disk with 30, 3 and 0 MB left, it was tried by hand.
- **A phone with 16 KB memory pages.** `check-apk.py` only reads from the app file whether its libraries fit such a phone. The node itself was tried by hand, with Google's own 16 KB Android kernel in a complete virtual computer (QEMU): the node of 0.21.4.4 can't start there, the one of 0.21.4.4-3 can. Wallets, coins, a backup, a payment and mining worked, and also going from 4 KB to 16 KB and back with the same data folder.
- **The rules of the coin.** Whether two versions agree on every rule is a question for the source code, not for a short test. Compare the patches in `../..` (`BUILD-NOTES.md` lists what each one changes).

## Two things to know

- Android 9's program loader prints a warning about `libc++_shared.so` ("unused DT entry ... type 0x70000001"). It is about a newer feature the loader doesn't know, and it is harmless. Only the apps up to 0.21.4.4-2 have this library. The tests hide the warning.
- By default the tests use the Linux programs of the signed 0.21.4.3 release (`../../swap/release/v0.21.4.3`), unpacked into `$WORK/linux-0.21.4.3` the first time. `NODE` and `CLI` choose others (`env.sh`).
