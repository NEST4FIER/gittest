# Show HN post

Hacker News readers like things they can try, plain talk, and code. They dislike hype, politics and anything that looks like selling a coin. So this post is about the radio part and how it works. Leave the "why" (freedom, digital IDs) out of it. If someone asks why, answer briefly and plainly.

How to post:

- Post on a weekday morning, US Eastern time, at https://news.ycombinator.com/submit
- **Title** goes in "title", the **link** in "url", and the **text** in "text". If the text doesn't show up at the top of the page, post it as the first comment.
- Stay for the first 3 hours and answer every comment, including the rude ones. Say "I don't know" when you don't.
- Don't ask anyone to upvote it, and don't post it twice. If it sinks, that's okay. You can try again in a few months with something new to show.

**Title** (HN allows 80 characters):

```
Show HN: FierCoin, a coin you can mine on a phone and send over LoRa radio
```

**Link:**

```
https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release/mesh-gateway
```

**Text:**

```
I forked Litecoin Core 0.21.4 into a small new chain called FierCoin and built wallets for it. The part I'd most like feedback on is paying with no internet.

The web wallet (it works on iPhone, and the keys stay in the browser) builds and signs a payment offline. Then it cuts it into a few short text lines, under 200 characters each, that fit in Meshtastic LoRa messages. You send them on a private mesh channel. One computer in the mesh that still has internet runs a small Python gateway. It puts the payment on the network and answers with the transaction id.

An offline phone doesn't know which coins it has, so first it asks the gateway over the radio, and the gateway answers with that address's 6 biggest coins. The gateway can't steal or change anything, because the phone signs the payment, and with SegWit the signature covers each coin's exact amount. If a gateway lies about the coins, the payment just fails, and the wallet warns when the answers don't add up. A gateway can refuse to pass a payment on, so it's good to have more than one.

A whole payment is about 6 radio messages, so it takes a minute or two. It's not instant.

Other parts: an Android app that runs a full node on the phone with a one-tap miner, a one-command server installer (node, block explorer, https web wallet, Tor), and welcome coins. A new wallet can ask the server for 25 FIRC once, after a few seconds of proof of work on the phone, so people can try a payment without mining first.

It's tiny. About 3,600 blocks and a handful of nodes. No premine, no ICO, nothing for sale, no price. I mined most of the coins so far because I was nearly alone on the network the first week, and every balance is on the explorer.

Web wallet: https://68-183-155-121.sslip.io/wallet/
Explorer: https://68-183-155-121.sslip.io/
All the code: https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release
```

## Answers to the questions people will ask

Copy these as a starting point, then answer in your own words.

**Why a new coin? Why not use Bitcoin or Litecoin?**

```
Mining Bitcoin or Litecoin on a phone gets you nothing anymore. I wanted something a regular person can start on their phone today. The radio part isn't tied to FierCoin though. It's plain PSBTs and raw transactions, so it would work for Bitcoin or Litecoin too, and the code is open.
```

**Is this a premine? Who holds the coins?**

```
No premine. Every coin came out of a mined block, 50 at a time, and the explorer shows every balance. I hold most of what's been mined so far because I was nearly the only miner the first week. [FILL IN: about how much you hold, and any lock.] I'm not selling any.
```

**What stops a gateway from lying or stealing?**

```
It can't steal, because it never has the keys. It can't change a payment, because the phone signs it, and with SegWit the signature covers the exact amount of each coin it spends. If it lies about which coins you have or how big they are, the payment comes out invalid and the network rejects it. The wallet also checks that the gateway's answers agree with each other and warns when they don't. What a gateway can do is refuse to pass a payment on. Then you use another gateway, or the payment goes out the next time your phone is online, because the wallet keeps it.
```

**Can people on the mesh read my payments?**

```
On a private channel, only people with the channel key can read the messages. The default Meshtastic channel has a public key, so don't use it for this. Either way the payment ends up on the public blockchain, like every Bitcoin-style payment.
```

**How long does a payment take over the radio?**

```
About 6 messages: asking for your coins, the answer, the payment (1 to a few messages), and the answer. Each one takes seconds, more with several hops. So a minute or two.
```

**Who would actually use this?**

```
Anyone who wants a way to pay that still works when the internet doesn't. Storms, blackouts, rural places, or a network that's been switched off. And it's a way to learn how Bitcoin-style payments work by doing one.
```

**Why should anyone care about a coin with no price?**

```
They don't have to. It's a working system you can try in two minutes. A price only comes if people end up using it for real things, and I'm not promising that.
```
