# FierCoin Android app

A stand-alone Android app (arm64, Android 8+) that runs the full FierCoin node and built-in miner on the phone.

- **Engine:** `fiercoind` 0.21.4.4, with all eight patches (`../BUILD-NOTES.md`): the checkpoints, the fix for fake side branches, the pin at block 5,500, the credit to the Litecoin Core developers with the project's real links, and the test network's own ports. It changes no rule of the coin, so it works with the 0.21.4.3 nodes on the network. Build it from the tagged `v0.21.4.4` commit (`../BUILD-NOTES.md` says how) so it says exactly `v0.21.4.4`. It is cross-compiled with depends `HOST=aarch64-linux-android ANDROID_API_LEVEL=24 NO_QT=1 NO_ZMQ=1 NO_UPNP=1`, using NDK r26d. Pass `android_AR`/`android_RANLIB` pointing to `llvm-ar`/`llvm-ranlib`. Apply `depends-libfmt-android.patch` to a copy of the `depends` folder, outside the source: a changed file in the source would add `-dirty` to the version. It is shipped as `lib/arm64-v8a/libfiercoind.so` with `libc++_shared.so`.

  ```sh
  NDK=/path/to/android-ndk-r26d; TC=$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin
  cp -r fiercoin/depends android-depends && patch -d android-depends -p1 < depends-libfmt-android.patch
  make -C android-depends -j4 HOST=aarch64-linux-android ANDROID_API_LEVEL=24 ANDROID_NDK=$NDK ANDROID_TOOLCHAIN_BIN=$TC \
    android_AR=$TC/llvm-ar android_RANLIB=$TC/llvm-ranlib NO_QT=1 NO_ZMQ=1 NO_UPNP=1
  cd fiercoin && ./autogen.sh
  CONFIG_SITE=$PWD/../android-depends/aarch64-linux-android/share/config.site ./configure --prefix=/ \
    --disable-tests --disable-bench --disable-zmq --without-gui --without-miniupnpc
  make -j4 -C src fiercoind && $TC/llvm-strip -o ../fiercoind-android src/fiercoind
  ```
- **App:** a WebView screen (`assets/index.html`) plus a foreground service (`NodeService`) that keeps the node and miner running.
- **Look (onyx and gold):** the colors, letters, buttons and cards come from `../branding/style`: `fier-gold.css` for everything FierCoin, `fier-gold-app.css` for this app and the web wallet, and the Cinzel lettering font (its license is `assets/fonts/OFL.txt`). `../branding/sync.sh` copies them, and the logos, into `assets/`, so change them there and run it, not here. The short `<style>` in `assets/index.html` holds only what this app alone needs.
- **Mesh radio (no internet):** More > "No internet? Pay over mesh radio". The wallet makes and signs the payment offline (`walletcreatefundedpsbt`, `walletprocesspsbt`, `finalizepsbt`), checks it fits on the radio, then keeps it with `sendrawtransaction`, which also sends it whenever the phone is online. `assets/mesh.js` (identical to `../explorer/web/wallet/mesh.js`) turns it into `FIRC T` lines, and `Fier.shareText()` can hand a line to the Meshtastic app. Kept radio payments are sent again once the phone is back online, until they're in a block.
- **Welcome coins:** a new wallet sees "Get my 25 free FIRC" on the Balance screen while the public FierCoin server (`https://68-183-155-121.sslip.io/api/welcome`) has coins to give. `assets/welcome.js` (identical to `../explorer/web/wallet/welcome.js`) does the few seconds of proof of work the server asks for, then sends the wallet's address. Each wallet asks once; the answer is kept under `welcome:<wallet>` so the offer doesn't come back. With no internet, there is no offer.
- **Pay-me card:** `assets/fierpay.js` draws it and must stay identical to `../explorer/web/wallet/fierpay.js`. The page prints with `Fier.print()` (Android's print screen, which can also save a PDF) and saves the picture with `Fier.saveImage()` (Pictures/FierCoin). Its logo comes from `Fier.assetDataUrl()`, because a picture loaded from `file://` would stop the card from being saved.
- **Licenses (`assets/licenses`):** FierCoin's own MIT license (`FierCoin-LICENSE.txt`, the source's `COPYING`) and the licenses of the two QR code libraries. `qrcode-generator-LICENSE.txt` must stay the same as `../explorer/web/wallet/licenses/qrcode-generator-LICENSE.txt`.
- **Build:** run `./build.sh /path/to/stripped/fiercoind` (needs Android SDK build-tools 34, platform 34, and JDK 17; JDK 21 works too). Raise `--version-name` in `build.sh` with each new node version. The version number Android compares comes from the date and time of the build, so a new build is always higher.
  - **Signing:** needs your own keystore, which is not stored here. Point `KEYSTORE` at it, and set `KEYPASS_FILE` to a file holding its password. That way the password never shows in the command line. `KEYPASS` with the password itself still works.
  - **Or in two steps, so the key stays on the owner's computer:** `UNSIGNED=1 ./build.sh ...` makes `FierCoin-unsigned.apk`, which goes into `next/` as `FierCoin-Android-<version>-unsigned.apk` with its checksum in `next/SHA256SUMS`. The keystore's owner then runs `./sign.sh /path/to/keystore` on their own computer. It checks that the file is the tested one, lets `apksigner` ask for the password, refuses any key but FierCoin's, and writes `next/FierCoin-Android-<version>.apk` with its checksum.
  - **The same by hand on Windows** (this is how 0.21.4.4 was signed). It needs only Android Studio, whose build-tools 36.0.0 sign the app the same way as 34.0.0. In Command Prompt, in the folder with the unsigned app, with your own key's and password file's places filled in:

    ```bat
    certutil -hashfile FierCoin-Android-0.21.4.4-2-unsigned.apk SHA256
    set JAVA_HOME=C:\Program Files\Android\Android Studio\jbr
    set APKSIGNER=%LOCALAPPDATA%\Android\Sdk\build-tools\36.0.0\apksigner.bat
    "%APKSIGNER%" sign --ks "C:\path\to\fiercoin-release.keystore" --ks-key-alias fiercoin --ks-pass "file:C:\path\to\keystore-password.txt" --v4-signing-enabled false --out FierCoin-Android-0.21.4.4-2.apk FierCoin-Android-0.21.4.4-2-unsigned.apk
    "%APKSIGNER%" verify --print-certs FierCoin-Android-0.21.4.4-2.apk
    ```

    The first line must print the checksum in `next/SHA256SUMS`, and the last one FierCoin's certificate (below). Four `WARNING` lines about Java are normal. Then the signed app and its checksum go into `next/`; the key and its password never do.
  - **Before release:** check that `apksigner verify --print-certs` shows the same certificate as the published app (SHA-256 `6b800fb3…cc2e`, CN=FierCoin). Only an app signed with the same certificate installs over the old one and keeps the wallet. (`sign.sh` checks this by itself.)
  - **Phones with the very first app can't be updated.** The app that was on the website from November 19 to 22, 2026 (commit `97b6c57`) was signed with another key (certificate `ce722797…`), so Android refuses every later version over it. That wallet can only move with a backup, so nobody should uninstall that app before the backup is safely off the phone.
- **Known problem, restoring a backup:** `Bridge.restoreWallet()` puts the restored wallet in a new folder, `fiercoin/wallets/`. From then on the node looks for wallets only in that folder, so the wallets made before it (like `fiercoin/phone`) disappear from the app's list. Their files stay on the phone. Both 0.21.4.1 and 0.21.4.4 do this.
- **Tests:** `../tests/android-app` (its README says how). They check the version, the credit, the links, the licenses and the signature, and run the app's node next to a 0.21.4.3 node and on a wallet made by the published app. The pull request check `Test FierCoin Android app` runs them too, and syncs the live chain.
- **Next version (`next/`):** a new app version waits there, with its `SHA256SUMS`, to be tried on one phone before it goes on the website. Two apps are there now, with the same node inside:
  - **0.21.4.4** has the old look and is the website's download. The owner signed it on December 21, 2026. On December 22 it updated the app before it (0.21.4.1) on a virtual Android 9 phone, turned off first and also while running, and the wallet was the same afterwards. Then the owner said to publish it. Its file stays in `next/`, because the pull request check compares the website's app with it. (0.21.4.2 never went on the website: 0.21.4.4 has all of its fixes.)
  - **0.21.4.4-2** has the onyx and gold look. It waits for the owner's signature (the file ends in `-unsigned`), and then for its own test on a phone. It updates 0.21.4.4 or any older version.
  - **Its number:** the node's version, and `-2`, `-3`... for a newer app around the same node (`--version-name` in `build.sh`).
  - **Why:** Android won't install an older version over a newer one, so a broken update could only be undone by uninstalling, which deletes the wallet.
  - **Once it works on a real phone,** and the owner agrees, copy the signed file over `../../fiercoin-site/download/FierCoin-Android.apk`, change the Android app's version in `FierCoin-Guide.txt` (both copies), rebuild the printable guide (`../printable-guide/README.md`), and update the lines of the app and the text guide in that folder's `SHA256SUMS.txt`.
