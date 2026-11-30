# FierCoin Android app

A stand-alone Android app (arm64, Android 8+) that runs the full FierCoin node and built-in miner on the phone.

- **Engine:** `fiercoind`, cross-compiled from the FierCoin source with depends `HOST=aarch64-linux-android ANDROID_API_LEVEL=24 NO_QT=1 NO_ZMQ=1 NO_UPNP=1`, using NDK r26d. Pass `android_AR`/`android_RANLIB` pointing to `llvm-ar`/`llvm-ranlib`, and apply `depends-libfmt-android.patch`. It is shipped as `lib/arm64-v8a/libfiercoind.so` with `libc++_shared.so`.
- **App:** a WebView screen (`assets/index.html`) plus a foreground service (`NodeService`) that keeps the node and miner running.
- **Mesh radio (no internet):** More > "No internet? Pay over mesh radio". The wallet makes and signs the payment offline (`walletcreatefundedpsbt`, `walletprocesspsbt`, `finalizepsbt`), checks it fits on the radio, then keeps it with `sendrawtransaction`, which also sends it whenever the phone is online. `assets/mesh.js` (identical to `../explorer/web/wallet/mesh.js`) turns it into `FIRC T` lines, and `Fier.shareText()` can hand a line to the Meshtastic app. Kept radio payments are sent again once the phone is back online, until they're in a block.
- **Pay-me card:** `assets/fierpay.js` draws it and must stay identical to `../explorer/web/wallet/fierpay.js`. The page prints with `Fier.print()` (Android's print screen, which can also save a PDF) and saves the picture with `Fier.saveImage()` (Pictures/FierCoin). Its logo comes from `Fier.assetDataUrl()`, because a picture loaded from `file://` would stop the card from being saved.
- **Build:** run `./build.sh /path/to/stripped/fiercoind` (needs Android SDK build-tools 34, platform 34, and JDK 17). Signing needs your own keystore, which is not stored here.
