#!/usr/bin/env python3
# Rebuilds an exact local copy of the live FierCoin chain: fetches each block's JSON from the
# public explorer API, re-serializes it (header + transactions' raw hex) and feeds it to a local
# node with submitblock, which fully validates it. Then checks the local tip equals the live tip.
# Usage: python3 -I replica.py <fiercoin-cli> <datadir> [threads]
import json, struct, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

API = 'https://68-183-155-121.sslip.io/api'
cli, datadir = sys.argv[1], sys.argv[2]
threads = int(sys.argv[3]) if len(sys.argv) > 3 else 3


def rpc(*args):
    out = subprocess.run([cli, f'-datadir={datadir}', *args], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f'{args[0]}: {out.stderr.strip()}')
    return out.stdout.strip()


def get(path, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(API + path, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001 - retried, then raised
            if i == tries - 1:
                raise
            time.sleep(1 + i * 2)


def varint(n):
    if n < 0xfd:
        return bytes([n])
    if n <= 0xffff:
        return b'\xfd' + struct.pack('<H', n)
    if n <= 0xffffffff:
        return b'\xfe' + struct.pack('<I', n)
    return b'\xff' + struct.pack('<Q', n)


def raw_block(b):
    head = struct.pack('<i', b['version']) + bytes.fromhex(b['previousblockhash'])[::-1] + \
        bytes.fromhex(b['merkleroot'])[::-1] + struct.pack('<II', b['time'], int(b['bits'], 16)) + \
        struct.pack('<I', b['nonce'])
    if 'mweb' in b:
        raise SystemExit(f"block {b['height']} has MWEB data, which this script doesn't rebuild")
    return head + varint(len(b['tx'])) + b''.join(bytes.fromhex(t['hex']) for t in b['tx'])


tip = get('/status')['blocks']
have = int(rpc('getblockcount'))
print(f'live tip {tip}, local {have}', flush=True)
heights = list(range(have + 1, tip + 1))
t0 = time.time()
with ThreadPoolExecutor(threads) as pool:
    for h, b in zip(heights, pool.map(lambda h: get(f'/block/{h}'), heights)):
        assert b['height'] == h, (b['height'], h)
        res = rpc('submitblock', raw_block(b).hex())
        if res not in ('', 'null', 'duplicate'):
            raise SystemExit(f'block {h} refused: {res}')
        got = rpc('getblockhash', str(h))
        if got != b['hash']:
            raise SystemExit(f'block {h}: local hash {got} != live {b["hash"]}')
        if h % 500 == 0 or h == tip:
            print(f'  {h}/{tip} ({time.time() - t0:.0f}s)', flush=True)
live = get(f'/block/{tip}')
local = rpc('getbestblockhash')
print('tip matches live chain' if local == live['hash'] else f'MISMATCH local {local} live {live["hash"]}', flush=True)
info = json.loads(rpc('getblockchaininfo'))
print(json.dumps({k: info[k] for k in ('blocks', 'bestblockhash', 'chainwork', 'initialblockdownload', 'mediantime')}), flush=True)
