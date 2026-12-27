# BitcoinTalk [ANN] post

Board: **Altcoins (Announcements)**. BitcoinTalk uses BBCode, not Markdown: copy everything inside the box below as it is.

Before you post:

- Fill in the two [FILL IN] parts (what you hold, and the date of the numbers).
- New BitcoinTalk accounts can't post links or pictures for a while, and some boards need a higher rank. If yours can't post on the Announcements board yet, post in **Altcoin Discussion** first and move it later.
- Update the numbers in "Where it is today" on the day you post. The explorer's front page has them.

**Title** (80 characters at most):

```
[ANN] FierCoin (FIRC) | Scrypt PoW | No premine, no ICO | Pay over mesh radio
```

**Post:**

```
[center][size=18pt][b]FierCoin (FIRC)[/b][/size]
[size=12pt][i]Freedom Is Everyone's Right[/i][/size]

Scrypt proof of work  |  No premine, no ICO, nothing for sale  |  Mine on a phone or PC  |  Pay with no internet over mesh radio

[url=https://nest4fier.github.io/gittest/fiercoin/]Website[/url]  |  [url=https://68-183-155-121.sslip.io/]Explorer[/url]  |  [url=https://68-183-155-121.sslip.io/wallet/]Web wallet[/url]  |  [url=https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release]Source code[/url][/center]

[hr]

[size=12pt][b]What it is[/b][/size]

FierCoin is a small new blockchain built from Litecoin Core 0.21.4. I built it because I want money that nobody owns and nobody can switch off. Open code, no ID, no bank. Your keys, your coins.

You can mine it on a phone. You can pay with it when the internet is down. And a new wallet can get a few coins to try a first payment before mining anything.

[size=12pt][b]Specs[/b][/size]
[list]
[li]Algorithm: Scrypt (same as Litecoin)[/li]
[li]Block time: 2.5 minutes. Difficulty changes every 24 blocks (1 hour)[/li]
[li]Reward: 50 FIRC per block, halving every 840,000 blocks[/li]
[li]Max supply: 84,000,000 FIRC[/li]
[li]Coinbase maturity: 100 blocks[/li]
[li]SegWit, CSV and CLTV on from block 1. Addresses start with firc1[/li]
[li]P2P port 29333, RPC port 29332[/li]
[li]Launched: 13 Nov 2026. Genesis: "FierCoin 13/Nov/2026 Regaining our democracy in the USA"[/li]
[li]Seed node: 68.183.155.121:29333[/li]
[/list]

[size=12pt][b]Where it is today[/b][/size] ([FILL IN: date])
[list]
[li]About 3,600 blocks, so about 180,000 FIRC mined, out of 84 million[/li]
[li]A handful of nodes. The explorer shows the live numbers[/li]
[/list]

[size=12pt][b]Fair start, said plainly[/b][/size]
[list]
[li]No premine, no ICO, no dev fee. Every FIRC came out of a mined block, 50 at a time.[/li]
[li]I was nearly the only miner in the first days, so I hold most of the coins mined so far. Every balance is on the explorer. [FILL IN: about how many FIRC you hold, and if you lock some, how many and until when][/li]
[li]Almost all of the 84 million is still unmined.[/li]
[li]FIRC has no price and isn't on any exchange. I'm not selling any.[/li]
[/list]

[size=12pt][b]Wallets[/b][/size]
[list]
[li][b]Android app:[/b] a full node on the phone, one-tap mining, QR send and receive, mesh radio payments, printable pay-me cards. [url=https://nest4fier.github.io/gittest/fiercoin/download/FierCoin-Android.apk]Download the APK[/url][/li]
[li][b]iPhone (and any browser):[/b] a web wallet and miner. Keys are made and kept on the phone, never on the server. It opens with no internet once it's been opened online. [url=https://68-183-155-121.sslip.io/wallet/]Open it[/url], then Add to Home Screen[/li]
[li][b]Windows:[/b] desktop wallet with a built-in CPU miner. [url=https://nest4fier.github.io/gittest/fiercoin/download/FierCoin-Setup-Windows.exe]Download[/url][/li]
[li]Checksums for every download: [url=https://nest4fier.github.io/gittest/fiercoin/download/SHA256SUMS.txt]SHA256SUMS.txt[/url][/li]
[/list]

[size=12pt][b]What's different[/b][/size]
[list]
[li][b]Pay with no internet.[/b] The wallet signs a payment offline and cuts it into a few short text lines that fit in Meshtastic LoRa radio messages. A computer somewhere in the mesh that still has internet passes it on to the network. It never sees your keys, and it can't change the payment.[/li]
[li][b]Welcome coins.[/b] A new wallet can ask the main server for 25 FIRC, once, so you can try a payment right away. Your phone does a few seconds of proof of work first, which keeps bots out.[/li]
[li][b]Blocks keep coming.[/b] When no block has been found for 10 minutes, the main server mines with one low-priority thread, and stops the moment anyone else finds a block. Whatever it mines goes to the welcome coins.[/li]
[li][b]Coin vaults.[/b] Anyone can lock their coins until a date, so nobody can move them before then, not even the owner. The network enforces it, and the explorer lists every vault and the total locked.[/li]
[li][b]Ready for shops.[/b] "Charge an amount" shows a QR code with the amount in it and says Paid when it arrives. "Print pay-me cards" makes 10 business cards with your QR code.[/li]
[li][b]Run your own node in one command.[/b] On any Ubuntu 24.04 or 26.04 server with 1 GB of RAM, the installer sets up a node, the explorer, the web wallet at its own https address, and Tor.[/li]
[/list]

[size=12pt][b]Links[/b][/size]
[list]
[li]Website and downloads: https://nest4fier.github.io/gittest/fiercoin/[/li]
[li]Why FIER: https://nest4fier.github.io/gittest/fiercoin/why.html[/li]
[li]Explorer: https://68-183-155-121.sslip.io/[/li]
[li]Locked coins: https://68-183-155-121.sslip.io/#/vaults[/li]
[li]Web wallet: https://68-183-155-121.sslip.io/wallet/[/li]
[li]For shops: https://nest4fier.github.io/gittest/fiercoin/accept.html[/li]
[li]Source code: https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release[/li]
[li]Run a node: https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release/server[/li]
[li]Mesh radio gateway: https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release/mesh-gateway[/li]
[/list]

[hr]

If you want to help, run a node, mine a few blocks, or ask a shop near you to try it. Pool operators, block explorer and wallet builders are welcome. Questions and feedback here, I read all of it.

FierCoin isn't tied to any party or company, and it doesn't collect money for anyone.
```
