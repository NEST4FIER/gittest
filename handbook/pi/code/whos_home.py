"""Who's on my network?  Lists every device that answers on YOUR home network
and flags any device you haven't seen before.

Run on the Pi (sudo lets nmap see hardware addresses):
    sudo python3 whos_home.py 192.168.1.0/24          # look
    sudo python3 whos_home.py 192.168.1.0/24 --save   # remember these as "known"
"""
import argparse
import json
import subprocess
import xml.etree.ElementTree as ET

KNOWN_FILE = "known_devices.json"


def scan(network):
    """Ask nmap which hosts are up (a 'ping sweep': no ports are touched)."""
    out = subprocess.run(["nmap", "-sn", "-oX", "-", network],
                         capture_output=True, text=True, check=True).stdout
    return parse(out)


def parse(xml_text):
    devices = []
    for host in ET.fromstring(xml_text).iter("host"):
        if host.find("status").get("state") != "up":
            continue
        d = {"ip": "", "mac": "", "maker": "", "name": ""}
        for a in host.iter("address"):
            if a.get("addrtype") == "ipv4":
                d["ip"] = a.get("addr")
            elif a.get("addrtype") == "mac":
                d["mac"] = a.get("addr")
                d["maker"] = a.get("vendor", "")
        hn = host.find("hostnames/hostname")
        if hn is not None:
            d["name"] = hn.get("name")
        devices.append(d)
    return devices


def load_known():
    try:
        with open(KNOWN_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("network", help="your home network, e.g. 192.168.1.0/24")
    ap.add_argument("--save", action="store_true",
                    help="remember everything found as known")
    args = ap.parse_args()

    devices = scan(args.network)
    known = load_known()
    print(f"{'IP address':<16}{'Hardware (MAC)':<19}{'Maker':<22}{'Name':<24}")
    print("-" * 80)
    new = 0
    for d in sorted(devices, key=lambda d: tuple(int(p) for p in d["ip"].split("."))):
        key = d["mac"] or d["ip"]          # the Pi itself has no MAC in the list
        flag = "" if key in known else "  <-- NEW"
        new += bool(flag)
        print(f"{d['ip']:<16}{d['mac']:<19}{d['maker'][:21]:<22}"
              f"{d['name'][:23]:<24}{flag}")
    print(f"\n{len(devices)} device(s) up, {new} not seen before.")
    if args.save:
        for d in devices:
            known[d["mac"] or d["ip"]] = d
        with open(KNOWN_FILE, "w") as f:
            json.dump(known, f, indent=2)
        print(f"Saved {len(known)} known device(s) to {KNOWN_FILE}.")


if __name__ == "__main__":
    main()
