"""A tiny 'fake SSH' honeypot for YOUR OWN home network.

It pretends to be an SSH server on port 2222, writes down who knocked
(time, IP address, what their software said), and flashes an LED if one
is wired to GPIO17. It never lets anyone log in: there is nothing to log in to.

Run on the Pi:   python3 honeypot.py
Test from your laptop:   ssh -p 2222 anything@<pi-address>
Read the log:    python3 honeypot.py --report
"""
import argparse
import collections
import datetime
import json
import socketserver
import threading

PORT = 2222
LOG_FILE = "honeypot.log"
BANNER = b"SSH-2.0-OpenSSH_9.2p1 Debian-2\r\n"   # what a real Pi's SSH says hello with

try:                                   # the LED is optional
    from gpiozero import LED
    led = LED(17)
except Exception:                      # no gpiozero, or not on a Pi
    led = None

log_lock = threading.Lock()


def flash():
    if led:
        led.blink(on_time=0.2, off_time=0.2, n=5, background=True)


class Knock(socketserver.BaseRequestHandler):
    def handle(self):
        ip, port = self.client_address
        self.request.settimeout(5)
        said = ""
        try:
            self.request.sendall(BANNER)
            said = self.request.recv(256).decode("ascii", "replace").strip()
        except OSError:
            pass                       # they hung up or went quiet: still log it
        entry = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
                 "ip": ip, "their_software": said[:120]}
        with log_lock, open(LOG_FILE, "a") as f:
            f.write(json.dumps(entry) + "\n")
        print(f"[{entry['time']}] knock from {ip}  {entry['their_software']}")
        flash()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def report():
    try:
        with open(LOG_FILE) as f:
            hits = [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        print("No log yet. Start the honeypot first.")
        return
    print(f"{len(hits)} knock(s) recorded\n")
    print("Who knocked most:")
    for ip, n in collections.Counter(h["ip"] for h in hits).most_common(10):
        print(f"  {ip:<16} {n:>4}")
    print("\nWhat software they used:")
    software = collections.Counter(h["their_software"] or "(said nothing)" for h in hits)
    for sw, n in software.most_common(5):
        print(f"  {n:>4}  {sw}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Tiny fake-SSH honeypot")
    ap.add_argument("--report", action="store_true", help="summarise the log and exit")
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args()
    if args.report:
        report()
    else:
        print(f"Honeypot listening on port {args.port}. Ctrl+C to stop.")
        with Server(("0.0.0.0", args.port), Knock) as srv:
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                print("\nStopped.")
