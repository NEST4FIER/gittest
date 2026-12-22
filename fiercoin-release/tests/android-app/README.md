# Android app tests

These tests check a FierCoin Android app (`.apk`, built as `../../android-app/README.md` says) before it goes on the website as `FierCoin-Android.apk`. They answer two questions:

1. **Does it say the right things?** The exact version, the credit to the Litecoin Core developers, the project's real links, none of the old links (`fiercoin.org`, `fiercoin-project`), and complete license files.
2. **Is it safe to hand to people who already use the app?** It must update the published app in place, work with the nodes that run today, and open the wallets people already have on their phones.

They run on an ordinary Linux computer. The app's node is an ARM64 Android program: QEMU runs it on Android's own system files (taken from Google's Android 9 system image), in the app's data folder, with the options the app gives it (read from `NodeService.java`). So the node runs here as it does on a phone. Nothing goes out to the internet, except in `live.sh`.

## What each script checks

| Script | What it does | The new app must |
|---|---|---|
| `check-apk.py` | Reads every file in the app (as plain text and as UTF-16, both byte orders) and the app file itself. Reads the app's ID, version and signature. Runs the node and reads what it prints. With `--older-than`, compares it with the published app. | have the app ID `org.fiercoin.wallet`, a higher version number than the published app, the same permissions; a node that says exactly `v<version>` (no commit hash or `-dirty`), credits "The FierCoin Core and Litecoin Core developers" and carries the real links; no old link anywhere; FierCoin's MIT license and the complete qrcode-generator and jsQR licenses; if signed, FierCoin's own certificate |
| `compat.sh` | Runs the app's node next to a released Linux node (by default the signed 0.21.4.3 release, the version the server and home nodes ran before 0.21.4.4). On a private test network the Linux node mines a chain and the two send coins both ways. Then each opens a copy of the other's wallet file. Then they connect with the real network's settings. | sync the chain, make its wallet the way the app does, pay and get paid (the normal Send and the PSBT way), mine blocks the old node accepts (also with the app's built-in miner), look things up for the in-app explorer, read the old node's wallet file and write one the old node can read, and stay connected |
| `upgrade.sh` | Does what an update does on a phone: the published app's node makes the wallet "phone" (with coins and a history), then the new app's node starts on the same data folder. Then the old node starts once more on what the new one wrote. | open the old wallet by itself with the same seed, address, coins and history, spend the coins, mine into the wallet, restart cleanly, and change no file format |
| `live.sh` | Needs the internet. Runs the node with the app's own options and seed nodes (from `Node.java`). With the published app too, that app's node also syncs the real chain, and the new node then takes over its folder: once after the old one was turned off, once after it was cut off while running (Android does that when somebody updates without turning FierCoin off). | join the real network, sync past block 5,500, have the pinned blocks 5,000 and 5,500, refuse two fake block headers, and make the app's wallet with a `firc1` address; on the published app's data, start without a complaint and have the same newest block, wallet seed and address, both times |

`run-all.sh` runs them all and prints one line per test.

## How to run them

On Ubuntu 24.04:

```sh
sudo apt install qemu-user-static unzip e2fsprogs python3 curl
./setup.sh
```

`setup.sh` downloads Google's Android 9 system image once (about 430 MB, checked against a fixed checksum) and takes out of it only what a program like the node needs (Android's program loader, its libraries, time zones and character tables). Without `qemu-user-static` installed, it also takes QEMU from Debian's package.

```sh
./run-all.sh /path/to/FierCoin-Android.apk /path/to/new-app.apk 0.21.4.4-2
```

The first file is the app people have today: take it from `fiercoin-site/download` on the website's branch. The second is the new one (signed or not). The last word is the new app's version: its node's version, and `-2`, `-3`... for a newer app around the same node. The tests take about 3 minutes. Every line that starts with `FAIL` is a problem. The logs are in `$WORK` (`~/fiercoin-android-app-test` unless you set it). `LIVE=1 ./run-all.sh ...` also runs `live.sh`, which can take up to 45 minutes.

To run one test alone:

```sh
python3 check-apk.py NEW.apk 0.21.4.4-2 --older-than PUBLISHED.apk
./compat.sh NEW.apk
./upgrade.sh PUBLISHED.apk NEW.apk
./live.sh NEW.apk PUBLISHED.apk
```

Once the owner has signed the app, run `python3 check-apk.py SIGNED.apk 0.21.4.4-2 --signed` again: it then also checks that the app is signed with FierCoin's own certificate, which phones need to accept it as an update. (With `apksigner` installed, from Android's build tools, it checks the signature itself too.)

`NODE` and `CLI` choose another Linux `fiercoind` and `fiercoin-cli` to test against (`env.sh`). The nodes use the ports 29870-29899 on `127.0.0.1`.

## What these tests don't cover

- **A real phone.** QEMU runs the node program, not the app's screens, buttons, camera, notifications or battery use. Before the app goes on the website, install it on one phone over the published app (Android keeps the app's data), and check that Settings > Apps > FierCoin shows the new version, that the wallet and its coins are there, and that the node syncs.
- **The rules of the coin.** Whether two versions agree on every rule is a question for the source code, not for a short test. Compare the patches in `../..` (`BUILD-NOTES.md` lists what each one changes).

## Two things to know

- Android 9's program loader prints a warning about `libc++_shared.so` ("unused DT entry ... type 0x70000001"). It is about a newer feature the loader doesn't know, it is harmless, and the published app does the same. The tests hide it.
- By default the tests use the Linux programs of the signed 0.21.4.3 release (`../../swap/release/v0.21.4.3`), unpacked into `$WORK/linux-0.21.4.3` the first time. `NODE` and `CLI` choose others (`env.sh`).
