#!/usr/bin/env python3
"""Peers that show a node the honest headers and then hold the blocks it asks for (stall.sh).

  stallpeer.py headers <datadir> <rpcport> <out>
        write the headers of a running node's active chain to <out>: line n = header at height n (hex)
  stallpeer.py inbound <host> <port> <headers> [--k N] [--mode stall|drip] [--blocks <datadir>:<rpcport>]
                [--reconnect] [--seconds S] [--log FILE]
        open N connections to the node at host:port, so they are inbound for it. Each one does the
        version handshake, sends the first 2000 headers unasked (so the node soon sees a chain through
        the last checkpoint), answers getheaders, and holds every block the node asks for: it never
        sends it (stall), or the connections together send only the lowest block asked of any of them,
        one every 1.5 s (drip; block data from the node at --blocks). With --reconnect a connection
        the node drops is opened again.
  stallpeer.py outbound <port> <headers> [--upto H] [--seconds S] [--log FILE]
        listen on 127.0.0.1:port for the node, so the peer is an outbound (preferred) one for it. Show
        it the headers only up to height H, and with --upto 0 none at all (it ignores getheaders, as a
        node does during its initial download). It sends no block.

When it ends, it prints one line: connections, disconnects, and how many blocks the node asked for,
with the lowest and highest height.
"""
import base64, hashlib, http.client, json, os, signal, socket, struct, sys, threading, time

MAGIC = bytes.fromhex('f4e1d2c9')          # FierCoin mainnet pchMessageStart
NODE_NETWORK, NODE_WITNESS, NODE_MWEB = 1, 8, 1 << 24
SERVICES = NODE_NETWORK | NODE_WITNESS | NODE_MWEB
MSG_BLOCK = 2


def dsha(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def rpc(datadir, port, method, *params, batch=None):
    cookie = open(os.path.join(datadir, '.cookie')).read().strip()
    conn = http.client.HTTPConnection('127.0.0.1', int(port), timeout=600)
    body = batch if batch is not None else {'jsonrpc': '1.0', 'id': 0, 'method': method, 'params': list(params)}
    conn.request('POST', '/', json.dumps(body), {'Authorization': 'Basic ' + base64.b64encode(cookie.encode()).decode(),
                                                 'Content-Type': 'application/json'})
    r = json.loads(conn.getresponse().read())
    conn.close()
    if batch is not None:
        return [x['result'] for x in sorted(r, key=lambda x: x['id'])]
    if r.get('error'):
        raise RuntimeError(r['error'])
    return r['result']


def dump_headers(datadir, port, out):
    n = rpc(datadir, port, 'getblockcount')
    hashes, lines = [], []
    for lo in range(0, n + 1, 500):
        hi = min(n, lo + 499)
        hashes += rpc(datadir, port, None, batch=[{'jsonrpc': '1.0', 'id': h, 'method': 'getblockhash', 'params': [h]} for h in range(lo, hi + 1)])
    for lo in range(0, n + 1, 500):
        lines += rpc(datadir, port, None, batch=[{'jsonrpc': '1.0', 'id': i, 'method': 'getblockheader', 'params': [hashes[i], False]}
                                                 for i in range(lo, min(n, lo + 499) + 1)])
    with open(out + '.tmp', 'w') as f:
        f.write('\n'.join(lines) + '\n')
    os.replace(out + '.tmp', out)
    print('%d headers (0..%d) in %s' % (len(lines), n, out))


def varint(n):
    if n < 0xfd:
        return bytes([n])
    if n <= 0xffff:
        return b'\xfd' + struct.pack('<H', n)
    return b'\xfe' + struct.pack('<I', n)


def read_varint(b, o):
    if b[o] < 0xfd:
        return b[o], o + 1
    if b[o] == 0xfd:
        return struct.unpack_from('<H', b, o + 1)[0], o + 3
    if b[o] == 0xfe:
        return struct.unpack_from('<I', b, o + 1)[0], o + 5
    return struct.unpack_from('<Q', b, o + 1)[0], o + 9


def msg(cmd, payload):
    return MAGIC + cmd.encode().ljust(12, b'\0') + struct.pack('<I', len(payload)) + dsha(payload)[:4] + payload


def netaddr(ip, port, services):
    return struct.pack('<Q', services) + b'\0' * 10 + b'\xff\xff' + socket.inet_aton(ip) + struct.pack('>H', port)


class Shared:
    def __init__(self, headers, upto, blocks, log):
        self.headers = [bytes.fromhex(l.strip()) for l in open(headers) if l.strip()]
        self.top = len(self.headers) - 1 if upto is None else min(upto, len(self.headers) - 1)
        self.height_of = {dsha(h): i for i, h in enumerate(self.headers)}
        self.blocks = blocks                       # (datadir, port) of a node that has the blocks, for drip
        self.lock = threading.Lock()
        self.connects = self.disconnects = 0
        self.asked = []                            # every block height the node asked for
        self.requested = {}                        # connection -> heights asked and not yet sent
        self.logf = open(log, 'a') if log else None

    def log(self, s):
        if self.logf:
            with self.lock:
                self.logf.write('%s %s\n' % (time.strftime('%H:%M:%S'), s))
                self.logf.flush()


class Conn:
    def __init__(self, sh, cid, sock):
        self.sh, self.cid, self.sock = sh, cid, sock
        self.wlock = threading.Lock()

    def send(self, cmd, payload=b''):
        with self.wlock:
            self.sock.sendall(msg(cmd, payload))

    def headers_from(self, start):
        hs = self.sh.headers[start:min(start + 2000, self.sh.top + 1)] if start <= self.sh.top else []
        return varint(len(hs)) + b''.join(h + b'\0' for h in hs)

    def version(self):
        v = struct.pack('<iQq', 70017, SERVICES, int(time.time())) + netaddr('127.0.0.1', 0, 0) + netaddr('0.0.0.0', 0, SERVICES)
        agent = b'/stallpeer:1/'
        v += os.urandom(8) + varint(len(agent)) + agent + struct.pack('<i', self.sh.top) + b'\x01'
        self.send('version', v)

    def serve(self):
        """Read and answer messages until the node closes the connection."""
        self.sock.settimeout(1)
        with self.sh.lock:
            self.sh.connects += 1
            self.sh.requested[self.cid] = set()
        self.sh.log('conn %d up' % self.cid)
        buf = b''
        while time.time() < DEADLINE:
            try:
                data = self.sock.recv(1 << 20)
            except socket.timeout:
                continue
            if not data:
                raise ConnectionError('closed by the node')
            buf += data
            while len(buf) >= 24:
                n = struct.unpack_from('<I', buf, 16)[0]
                if len(buf) < 24 + n:
                    break
                cmd, payload, buf = buf[4:16].rstrip(b'\0').decode(), buf[24:24 + n], buf[24 + n:]
                self.handle(cmd, payload)

    def handle(self, cmd, p):
        if cmd == 'version':
            if self.answers_version:
                self.version()
            self.send('verack')
        elif cmd == 'verack':
            if self.sh.top > 0:
                self.send('headers', self.headers_from(1))          # unasked: show the chain
        elif cmd == 'ping':
            self.send('pong', p[:8])
        elif cmd == 'getheaders' and self.sh.top > 0:
            cnt, o = read_varint(p, 4)
            start = 1
            for i in range(cnt):
                h = p[o + 32 * i:o + 32 * i + 32]
                if h in self.sh.height_of:
                    start = self.sh.height_of[h] + 1
                    break
            self.send('headers', self.headers_from(start))
        elif cmd == 'getdata':
            cnt, o = read_varint(p, 0)
            hs = []
            for i in range(cnt):
                t, h = struct.unpack_from('<I32s', p, o + 36 * i)
                if t & 0xffff == MSG_BLOCK and h in self.sh.height_of:
                    hs.append(self.sh.height_of[h])
            if hs:
                with self.sh.lock:
                    self.sh.asked += hs
                    self.sh.requested.setdefault(self.cid, set()).update(hs)
                self.sh.log('conn %d asked for %d blocks %d..%d' % (self.cid, len(hs), min(hs), max(hs)))

    def ended(self, e):
        with self.sh.lock:
            self.sh.disconnects += 1
            self.sh.requested.pop(self.cid, None)
        self.sh.log('conn %d ended: %s' % (self.cid, e))
        try:
            self.sock.close()
        except Exception:
            pass


def run_inbound(sh, cid, host, port, reconnect):
    while time.time() < DEADLINE:
        try:
            c = Conn(sh, cid, socket.create_connection((host, port), timeout=10))
        except OSError as e:
            sh.log('conn %d connect failed: %s' % (cid, e))
            time.sleep(0.5)
            continue
        c.answers_version = False
        CONNS[cid] = c
        try:
            c.version()
            c.serve()
            return
        except Exception as e:
            c.ended(e)
        if not reconnect:
            return
        time.sleep(0.2)


def dripper(sh, interval):
    """Send the lowest block asked of any connection, from the connection it was asked of."""
    while time.time() < DEADLINE:
        time.sleep(interval)
        with sh.lock:
            held = [(h, cid) for cid, hs in sh.requested.items() for h in hs]
        if not held:
            continue
        h, cid = min(held)
        try:
            blk = bytes.fromhex(rpc(sh.blocks[0], sh.blocks[1], 'getblock', dsha(sh.headers[h])[::-1].hex(), 0))
            CONNS[cid].send('block', blk)
            with sh.lock:
                sh.requested.get(cid, set()).discard(h)
            sh.log('conn %d sent block %d' % (cid, h))
        except Exception as e:
            sh.log('drip of block %d failed: %s' % (h, e))


def report(sh):
    with sh.lock:
        a = sh.asked
        print('connections=%d disconnects=%d blocks_asked=%d lowest=%s highest=%s'
              % (sh.connects, sh.disconnects, len(a), min(a) if a else '-', max(a) if a else '-'), flush=True)


def options(argv, defaults, flags=()):
    opts, i = dict(defaults), 0
    for f in flags:
        opts[f] = False
    while i < len(argv):
        if argv[i] in flags:
            opts[argv[i]] = True
            i += 1
        else:
            opts[argv[i]] = argv[i + 1]
            i += 2
    return opts


CONNS = {}
DEADLINE = 0.0

if __name__ == '__main__':
    # A script's background job starts with SIGINT ignored; stop (and report) on SIGINT or SIGTERM.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    if len(sys.argv) == 5 and sys.argv[1] == 'headers':
        dump_headers(sys.argv[2], sys.argv[3], sys.argv[4])
    elif len(sys.argv) >= 5 and sys.argv[1] == 'inbound':
        o = options(sys.argv[5:], {'--k': '1', '--mode': 'stall', '--seconds': '600', '--log': None, '--blocks': None}, ('--reconnect',))
        DEADLINE = time.time() + float(o['--seconds'])
        blocks = tuple(o['--blocks'].rsplit(':', 1)) if o['--blocks'] else None
        sh = Shared(sys.argv[4], None, blocks, o['--log'])
        threads = [threading.Thread(target=run_inbound, args=(sh, cid, sys.argv[2], int(sys.argv[3]), o['--reconnect']), daemon=True)
                   for cid in range(int(o['--k']))]
        if o['--mode'] == 'drip':
            threads.append(threading.Thread(target=dripper, args=(sh, 1.5), daemon=True))
        for t in threads:
            t.start()
        try:
            while time.time() < DEADLINE:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        report(sh)
    elif len(sys.argv) >= 4 and sys.argv[1] == 'outbound':
        o = options(sys.argv[4:], {'--upto': None, '--seconds': '600', '--log': None})
        DEADLINE = time.time() + float(o['--seconds'])
        sh = Shared(sys.argv[3], None if o['--upto'] is None else int(o['--upto']), None, o['--log'])
        ls = socket.socket()
        ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ls.bind(('127.0.0.1', int(sys.argv[2])))
        ls.listen(8)
        ls.settimeout(0.5)

        def one(c):
            try:
                c.serve()
            except Exception as e:
                c.ended(e)

        cid = 0
        try:
            while time.time() < DEADLINE:
                try:
                    s, _ = ls.accept()
                except socket.timeout:
                    continue
                c = Conn(sh, cid, s)
                c.answers_version = True
                CONNS[cid] = c
                threading.Thread(target=one, args=(c,), daemon=True).start()
                cid += 1
        except KeyboardInterrupt:
            pass
        report(sh)
    else:
        sys.exit(__doc__)
