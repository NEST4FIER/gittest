# Side-branch tests (FierCoin 0.21.4.2)

These tests check what `fiercoin-enforce-checkpoints.patch` fixes. A peer feeds a brand-new node a fake branch that forks between two pinned blocks (here at 4,990) and has more work than the real chain. The node must leave that branch as soon as it gets the pinned block 5,000, and never take it back.

The fake branches, `fake-4990-4999.hex` (10 blocks) and `fake-4968-4999.hex` (32 blocks, for `warning.sh`), are real blocks mined for these tests and never broadcast. 0.21.4.1 stays on them for good. That's the control every script runs or relies on.

## What each script checks

| Script | What happens | 0.21.4.2 must |
|---|---|---|
| `p2p.sh` | A new node syncs the fake branch from its only peer, then meets one honest node | be on block 5,000 within seconds, without being disconnected; 0.21.4.1 stays stuck (control) |
| `tests.sh` | The checkpoint arrives as headers, inside a block, or before the fake blocks. Also upgrading a stuck node, downgrading, `-reindex`, `-reindex-chainstate`, `reconsiderblock` (also with `-checkblockindex=1`), `invalidateblock` of the checkpoint, `kill -9` during the repair, and a data dir whose saved coins sit on the marked fake tip, started with `-checkpoints=0` | move off the fake branch every time and keep it marked invalid; start again after every kill; start with `-checkpoints=0` too |
| `unlinked.sh` | A fake block arrives before its honest parent's data | keep running (also with `-checkblockindex=1`) |
| `inbound.sh` | The attacker is the node's own peer (`-connect`), and the honest node connects in. Also a node fooled under 0.21.4.1, after the upgrade | download the real blocks from the incoming peer |
| `outbound.sh` | The attacker is an automatic outbound peer, and the honest node, which has the whole chain, connects in | drop the attacker and sync the whole chain from the incoming peer |
| `kloop.sh` | 24 more `kill -9`s right after the repair starts | start again every time |
| `warning.sh` | A heavier fake branch (`fake-4968-4999.hex`, 32 blocks), then a restart and a new block | show no "We do not appear to fully agree" warning; 0.21.4.1 shows it on the same data (control) |
| `stall.sh` | Peers connect in, show the honest headers through the checkpoint, then hold the blocks they're asked for, or send each one 28 or 140 s late (`stallpeer.py`): during a new node's sync, while a fooled node recovers, and when a stuck node restarts. Six such peers from one network group. Also an outbound peer that stops sending headers at 4,000, or sends none, or offers no `NODE_WITNESS`, or is pruned | sync as fast as without them, and ask them for nothing while an honest outbound peer is there; hand the blocks they hold to an honest outbound peer at once; get them from an honest peer that connects in within about 30 s per network group; sync from an honest node that connects in. 0.21.4.1 stays stuck when its only outbound peer sends nothing (control) |

`run-all.sh` runs them all and prints one line per script.

## How to run them

You need:

- the node under test (`NEW`);
- FierCoin 0.21.4.1's `fiercoind` (`OLD`), built from the v0.21.4.1 tag (`../../BUILD-NOTES.md`);
- a `fiercoin-cli`;
- Python 3;
- root, for `outbound.sh` and `stall.sh`, which add addresses to the loopback interface for a minute or two (11.22.33.44, and 11.1.0.1 to 11.1.0.6).

The nodes use the ports 29700-29799 on 127.0.0.1. Nothing goes out to the internet.

1. **A copy of the real chain, to block 5,001 or further.** Use a stopped node's data dir, or build one from the public explorer:

   ```sh
   mkdir -p ~/replica && $OLD -datadir=$HOME/replica -connect=0 -listen=0 -daemon
   python3 -I replica.py "$CLI" ~/replica
   $CLI -datadir=$HOME/replica stop
   ```

2. **The fixtures** (about 5 minutes). They go into `$WORK`, which defaults to `~/fiercoin-side-branch`:

   ```sh
   export NEW=/path/to/0.21.4.2/fiercoind OLD=/path/to/0.21.4.1/fiercoind CLI=/path/to/fiercoin-cli
   REPLICA=~/replica ./fixtures.sh
   ```

3. **The tests** (about 30 minutes):

   ```sh
   sudo -E ./run-all.sh
   ```

Every line that starts with `FAIL` is a problem. The logs are in `$WORK`.

## When a release pins a newer block

These tests assume block 5,000 is the newest pin. With a newer one (say 5,500), a node at block 5,000 still counts as syncing. Then the checks that expect it to be done syncing at 5,000 will fail, and the tests need these changes for that release:

- **Honest nodes.** They need the chain past the new pin, not just to 5,000: move the cut for `N` in `fixtures.sh`, and the tips the scripts wait for.
- **The node under test.** Start it with `-minimumchainwork=0x1ea0e3441`, so it still downloads from a node that is only at 5,000.
