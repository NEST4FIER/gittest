#!/usr/bin/env python3
"""Test helpers for outbound.sh.

  netutil.py alias-add <ip> [<ip>...]   put each <ip>/32 on the loopback interface as aliases lo:7, lo:8, ...
                                        (needs CAP_NET_ADMIN)
  netutil.py alias-del [<n>]            remove the aliases lo:7 .. lo:(6+n) (default n = 1)
  netutil.py addr <host> <port> <ip> <ip_port>
        connect to the node at host:port as a peer, finish the version handshake and send one addr
        message announcing ip:ip_port with the services a FierCoin full node has, so the node puts it
        in its address manager (addpeeraddress can't: addresses without NODE_MWEB never become
        automatic outbound peers in this code base).
"""
import fcntl, hashlib, socket, struct, sys, time

MAGIC = bytes.fromhex('f4e1d2c9')          # FierCoin mainnet pchMessageStart
NODE_NETWORK, NODE_WITNESS, NODE_MWEB = 1, 8, 1 << 24
SIOCSIFADDR, SIOCSIFNETMASK, SIOCGIFFLAGS, SIOCSIFFLAGS = 0x8916, 0x891c, 0x8913, 0x8914
IFF_UP = 0x1


def ifreq_addr(name, ip):
    return struct.pack('16sH2s4s8s', name, socket.AF_INET, b'\0\0', socket.inet_aton(ip), b'\0' * 8)


def alias_name(i):
    return b'lo:%d' % (7 + i)


def alias_add(ips):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for i, ip in enumerate(ips):
        fcntl.ioctl(s.fileno(), SIOCSIFADDR, ifreq_addr(alias_name(i), ip))
        fcntl.ioctl(s.fileno(), SIOCSIFNETMASK, ifreq_addr(alias_name(i), '255.255.255.255'))


def alias_del(n=1):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for i in range(n):
        req = struct.pack('16sH14s', alias_name(i), 0, b'\0' * 14)
        try:
            flags = struct.unpack('16sH14s', fcntl.ioctl(s.fileno(), SIOCGIFFLAGS, req))[1]
            fcntl.ioctl(s.fileno(), SIOCSIFFLAGS, struct.pack('16sH14s', alias_name(i), flags & ~IFF_UP, b'\0' * 14))
        except OSError:
            pass  # no such alias (any more)


def msg(cmd, payload):
    chk = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return MAGIC + cmd.encode().ljust(12, b'\0') + struct.pack('<I', len(payload)) + chk + payload


def netaddr(ip, port, services, with_time=None):
    b = b'' if with_time is None else struct.pack('<I', with_time)
    return b + struct.pack('<Q', services) + b'\0' * 10 + b'\xff\xff' + socket.inet_aton(ip) + struct.pack('>H', port)


def recv_msgs(sock, want, timeout=20):
    buf, seen, end = b'', set(), time.time() + timeout
    sock.settimeout(1)
    while not want <= seen and time.time() < end:
        try:
            data = sock.recv(65536)
        except socket.timeout:
            continue
        if not data:
            break
        buf += data
        while len(buf) >= 24:
            n = struct.unpack('<I', buf[16:20])[0]
            if len(buf) < 24 + n:
                break
            seen.add(buf[4:16].rstrip(b'\0').decode())
            buf = buf[24 + n:]
    return seen


def addr(host, port, ip, ip_port):
    sock = socket.create_connection((host, port), timeout=10)
    ver = struct.pack('<iQq', 70017, 0, int(time.time()))
    ver += netaddr(host, port, 0) + netaddr('0.0.0.0', 0, 0)
    agent = b'/addr-test:1/'
    ver += struct.pack('<Q', 0x5eed5eed5eed) + bytes([len(agent)]) + agent + struct.pack('<i', 0) + b'\x00'
    sock.sendall(msg('version', ver))
    seen = recv_msgs(sock, {'version', 'verack'})
    assert {'version', 'verack'} <= seen, seen
    sock.sendall(msg('verack', b''))
    services = NODE_NETWORK | NODE_WITNESS | NODE_MWEB
    sock.sendall(msg('addr', b'\x01' + netaddr(ip, ip_port, services, with_time=int(time.time()) - 60)))
    time.sleep(2)
    sock.close()
    print('announced %s:%d to %s:%d' % (ip, ip_port, host, port))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'alias-add':
        alias_add(sys.argv[2:])
    elif cmd == 'alias-del':
        alias_del(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    elif cmd == 'addr':
        addr(sys.argv[2], int(sys.argv[3]), sys.argv[4], int(sys.argv[5]))
    else:
        sys.exit(__doc__)
