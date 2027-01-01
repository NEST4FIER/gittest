"""Chapters of the Raspberry Pi project book."""
import os

from reportlab.platypus import PageBreak, Spacer
from engine import P, H2, H3, bullets, code, callout, table, figure, chapter
import pi_figures as F

CODE_DIR = os.path.join(os.path.dirname(__file__), "..", "code")
PART_A = "Part A: Set up your Pi lab"
PART_B = "Part B: Seven projects"
APPX = "Appendices"


def code_file(name, title, drop_docstring=True, max_lines=18):
    """Print a real script from ../code, split into page-sized blocks."""
    with open(os.path.join(CODE_DIR, name)) as f:
        src = f.read()
    if drop_docstring and src.startswith('"""'):
        src = src[src.index('"""', 3) + 3:].lstrip("\n")
    lines = src.rstrip("\n").split("\n")
    blocks, cur = [], []
    for ln in lines:
        cur.append(ln)
        if len(cur) >= max_lines and ln.strip() == "":
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    out = []
    for i, b in enumerate(blocks):
        t = title if i == 0 else f"{title} (continued)"
        out.append(code("\n".join(b), t))
    return out


# ====================================================================== front
def start_here():
    s = chapter("Start Here", "Your Pocket-Sized Hacking Lab", "Companion to The Coding & Ethical Hacking Handbook")
    s.append(P("The main handbook taught you <b>what</b> hacking is. This book hands you a tiny computer, the "
               "Raspberry Pi, and has you <b>do</b> it: on equipment you own, on a network you control, "
               "one small project at a time.", "lead"))
    s.append(P("By the end you will have a little box on your shelf that maps every device in your home, blocks "
               "trackers, lets you watch network traffic, runs a practice website for you to break, and "
               "lights up an alarm when someone pokes at it."))
    s.append(figure(F.overview(), "The road map: three setup chapters, then seven projects that build on each other."))
    s.append(callout("legal", "<b>The golden rule still applies, with no exceptions.</b> Everything in this book is "
                              "done on <b>your</b> Pi, on <b>your</b> home network, against <b>your</b> devices. "
                              "Scanning, sniffing or testing anything you don't own (a neighbour's Wi-Fi, a "
                              "school or work network, a cafe hotspot) is illegal in most countries, even if "
                              "you \"don't do anything\" with what you find. Other people's phones and laptops "
                              "in your home belong to them: ask first."))
    s.append(H2("What you need to know first"))
    s.append(bullets([
        "Chapters 1\u20133 of this book (about one evening). Do them in order: Chapter 3 locks the Pi down "
        "<b>before</b> it becomes a box full of hacking tools.",
        "Basic Linux commands (handbook Chapter 12) and a little Python (handbook Chapters 3\u20134). "
        "Every command here is printed in full; you can type it exactly.",
        "Handbook Chapter 11 (networking) makes Projects 1\u20133 click. Chapter 14 (web vulnerabilities) "
        "is the theory behind Project 4.",
    ]))
    s.append(H2("How to read the commands"))
    s.append(P("Grey boxes are things you type. The title tells you <b>where</b> to type them, because some "
               "run on the Pi and some on your laptop. Lines starting with <font face='Mono'>#</font> are "
               "comments: notes for you, not commands."))
    s.append(code("""
# this is a comment: it explains the next line
sudo apt update          # 'sudo' = run as administrator; it asks for YOUR password
""", "ON THE PI"))
    s.append(callout("tip", "Every script in this book is also saved in the project's GitHub folder "
                            "<font face='Mono'>handbook/pi/code/</font>, so you can download it instead of typing it. "
                            "Typing it yourself teaches more, though."))
    s.append(PageBreak())
    return s


# ====================================================================== chapter 1
def ch1():
    s = chapter(1, "Meet the Raspberry Pi", PART_A)
    s.append(P("A Raspberry Pi is a complete computer on a board about the size of a credit card. It runs Linux, "
               "plugs into your router with a cable, uses only a few watts of power, and costs less than a video "
               "game. That makes it perfect as an always-on lab machine you are allowed to break.", "lead"))
    s.append(figure(F.pi_board(), "The parts of a Raspberry Pi 5 that matter for this book."))
    s.append(H2("Which Pi should I get?"))
    s.append(table([
        ["Model", "Good for this book?", "Notes"],
        ["Raspberry Pi 5 (2 GB or 4 GB)", "\u2713 Best choice", "Fast; runs every project at once. What this book assumes."],
        ["Raspberry Pi 4 (2 GB or more)", "\u2713 Great", "Slower, but everything works. Perfect if you already own one."],
        ["Raspberry Pi 500 / 500+", "\u2713 Works", "A Pi 5 built into a keyboard. Fine, just less tidy on a shelf."],
        ["Raspberry Pi 5 (1 GB)", "\u25cb OK", "Cheapest Pi 5. Pi-hole and the honeypot are fine; Juice Shop (Project 4) is a squeeze."],
        ["Raspberry Pi Zero 2 W", "\u25cb Partly", "Tiny, 512 MB and Wi-Fi only. Good for Pi-hole + honeypot, too small for Docker."],
    ], widths=[0.3, 0.2, 0.5]))
    s.append(P("Prices have jumped during 2026 because the memory chips inside computers became scarce and "
               "expensive. Raspberry Pi raised its prices several times, and the bigger-memory models went up "
               "the most:"))
    s.append(figure(F.price_chart(), "Official Raspberry Pi 5 list prices in US dollars, late 2026 (Raspberry Pi "
                                     "announcements and press reports). Shops can charge more. Check raspberrypi.com "
                                     "for today's prices."))
    s.append(callout("tip", "You do <b>not</b> need lots of memory. Every project in this book runs happily on a 2 GB "
                            "board. A second-hand Pi 4 from a friend or an online marketplace is a great way to save money."))
    s.append(H2("The shopping list"))
    s.append(figure(F.kit_chart(), "A starter kit, in approximate US prices. Blue = you need it; grey = only for "
                                   "the optional monitor-mode part of Project 7."))
    s.append(bullets([
        "<b>Power supply:</b> use the official 27 W USB-C one for a Pi 5 (15 W for a Pi 4). Cheap phone chargers "
        "cause random crashes and corrupted cards.",
        "<b>microSD card:</b> 32 GB or bigger, marked <b>A2</b> (an app-speed rating). It holds the whole operating "
        "system, so a good card matters.",
        "<b>Case with a fan:</b> the Pi 5 gets hot when it works hard. Heat makes it slow itself down.",
        "<b>Ethernet cable:</b> a wired connection is steadier and frees the Pi's Wi-Fi for Project 7.",
        "<b>For Project 6:</b> one LED (any colour), a few 220\u2013330 \u03a9 resistors, a small breadboard and "
        "\"female-to-male\" jumper wires. Starter electronics kits include all of these.",
    ]))
    s.append(callout("jargon", "<b>Headless</b> means running a computer with no screen, keyboard or mouse. You'll "
                               "control the Pi from your laptop over the network, so you never need a monitor."))
    s.append(PageBreak())
    return s


# ====================================================================== chapter 2
def ch2():
    s = chapter(2, "Set It Up (No Screen Needed)", PART_A)
    s.append(P("You'll put the operating system on the microSD card using your laptop, tell it your settings in "
               "advance, then plug the Pi in and control it from your laptop. This takes about 30 minutes, most "
               "of it waiting.", "lead"))
    s.append(figure(F.setup_flow(), "From a blank card to a Pi you control from your laptop, in six steps."))
    s.append(H2("Step by step"))
    s.append(bullets([
        "On your laptop, download <b>Raspberry Pi Imager</b> from <font face='Mono'>raspberrypi.com/software</font> "
        "(Windows, Mac and Linux) and install it.",
        "Put the microSD card into your laptop (most need a cheap USB card reader).",
        "In Imager, choose your device (<b>Raspberry Pi 5</b>), then the operating system: open "
        "<b>Raspberry Pi OS (other)</b> and pick <b>Raspberry Pi OS Lite (64-bit)</b>. \"Lite\" means no desktop, "
        "which is exactly what a headless lab machine wants.",
        "Choose your microSD card as the storage. Double-check: <b>everything on it will be erased.</b>",
        "When Imager offers to customise settings, say yes and fill them in: hostname <font face='Mono'>pi-lab</font>; "
        "a username that is <b>not</b> \"pi\"; a strong password; your time zone; your Wi-Fi only if you can't "
        "use a cable; and, under remote access, <b>enable SSH</b> with password login for now.",
        "Write the card and wait for it to finish and verify. Put the card in the Pi, plug in the Ethernet cable, "
        "and <b>then</b> the power. The first start takes a couple of minutes.",
    ], numbered=True))
    s.append(H2("Log in from your laptop"))
    s.append(P("Windows 10/11, macOS and Linux all come with the <font face='Mono'>ssh</font> program built in. "
               "Open Terminal (Mac/Linux) or PowerShell (Windows) and type:"))
    s.append(code("""
ping pi-lab.local                 # is it alive? (Ctrl+C to stop)
ssh you@pi-lab.local              # replace 'you' with the username you chose
""", "ON YOUR LAPTOP"))
    s.append(P("The first time, SSH shows a \"fingerprint\" and asks if you trust it. Type <b>yes</b>: it "
               "remembers the Pi, and will warn you loudly if a different machine ever pretends to be it. Then "
               "type your password (nothing shows while you type; that's normal). Your prompt changes to "
               "<font face='Mono'>you@pi-lab:~ $</font>. You're in."))
    s.append(callout("tip", "If <font face='Mono'>pi-lab.local</font> isn't found, log in to your router's web page "
                            "(often <font face='Mono'>192.168.1.1</font> or printed on a sticker on the router), find "
                            "the list of connected devices and use the Pi's number instead: "
                            "<font face='Mono'>ssh you@192.168.1.50</font>."))
    s.append(H2("Update everything, then install your toolkit"))
    s.append(code("""
sudo apt update && sudo apt full-upgrade -y      # fetch and install all updates
sudo reboot                                      # restart (you'll be logged out)

# wait a minute, ssh back in, then install the tools this book uses:
sudo apt install -y nmap tcpdump tshark git python3-gpiozero ufw fail2ban python3-systemd
mkdir -p ~/pi-lab && cd ~/pi-lab                  # a folder for your project files
""", "ON THE PI"))
    s.append(callout("remember", "While installing <font face='Mono'>tshark</font> a blue screen asks whether "
                                 "non-superusers should be able to capture packets. Choose <b>No</b>. You will use "
                                 "<font face='Mono'>sudo</font> when sniffing, so only an administrator can do it."))
    s.append(H2("Give the Pi a fixed address"))
    s.append(P("Your router hands out addresses automatically, and they can change. In the router's settings, look "
               "for <b>DHCP reservation</b> (sometimes \"address reservation\" or \"static lease\") and reserve an "
               "address for <font face='Mono'>pi-lab</font>, for example <font face='Mono'>192.168.1.50</font>. "
               "Pi-hole in Project 2 needs this, because your devices will be told \"ask this address for "
               "directions\"."))
    s.append(H2("What about Kali Linux?"))
    s.append(table([
        ["", "Raspberry Pi OS Lite (this book)", "Kali Linux for Raspberry Pi"],
        ["What it is", "The official Pi system, based on Debian", "A Debian-based system packed with hacking tools"],
        ["Tools", "You install only what you need (above)", "Hundreds pre-installed"],
        ["Best for", "An always-on lab box: Pi-hole, honeypot, targets", "A portable attack machine"],
        ["Watch out", "Nothing special", "Default login is kali / kali: change it at once with passwd"],
    ], widths=[0.16, 0.42, 0.42]))
    s.append(P("Both are fine. This book uses Raspberry Pi OS because it's lighter, official and simpler to keep "
               "safe. Every tool we need installs with one <font face='Mono'>apt</font> command. You can always "
               "put Kali on a second microSD card later: swapping cards swaps the whole computer."))
    s.append(PageBreak())
    return s


# ====================================================================== chapter 3
def ch3():
    s = chapter(3, "Lock It Down First", PART_A)
    s.append(P("Your Pi is about to hold hacking tools and deliberately broken practice software. The worst "
               "outcome would be for it to become the easiest way into your own home network. So before any "
               "project, we harden it. This chapter <b>is</b> ethical hacking: it's the defender's half of the job.",
               "lead"))
    s.append(figure(F.hardening_layers(), "Defence in depth on one little computer: an attacker has to get through "
                                          "every ring."))
    s.append(H2("Ring 1: keep it updated, automatically"))
    s.append(code("""
sudo apt install -y unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades     # answer Yes
""", "ON THE PI"))
    s.append(H2("Ring 2: log in with a key, not a password"))
    s.append(P("A password can be guessed or stolen and used from anywhere. An <b>SSH key</b> is a matched pair of "
               "files: a <b>private key</b> that never leaves your laptop, and a <b>public key</b> you give the Pi. "
               "When you connect, the Pi sets a puzzle only the private key can solve."))
    s.append(figure(F.ssh_keys(), "The private key proves who you are without ever being sent."))
    s.append(code("""
ssh-keygen -t ed25519          # Enter to accept the file name; DO set a passphrase

# Mac / Linux: copy the public key to the Pi
ssh-copy-id you@pi-lab.local

# Windows PowerShell (no ssh-copy-id there): two lines
$key = type $env:USERPROFILE\\.ssh\\id_ed25519.pub
ssh you@pi-lab.local "mkdir -p ~/.ssh && echo '$key' >> ~/.ssh/authorized_keys"

ssh you@pi-lab.local           # should now ask for the KEY's passphrase
""", "ON YOUR LAPTOP"))
    s.append(P("Once key login works, switch password logins off:"))
    s.append(code("""
echo "PasswordAuthentication no" | sudo tee /etc/ssh/sshd_config.d/01-keys-only.conf
sudo systemctl restart ssh
""", "ON THE PI"))
    s.append(callout("warning", "Keep your current SSH window open and test in a <b>new</b> window before you log "
                                "out. If the new login fails, fix it from the old window. Lose both and you'll need "
                                "a screen and keyboard to rescue the Pi. (The file name starts with "
                                "<font face='Mono'>01-</font> because SSH uses the first setting it reads.)"))
    s.append(H2("Ring 3: a firewall that only trusts home"))
    s.append(P("<font face='Mono'>ufw</font> (\"uncomplicated firewall\") lets you say who may connect. Replace "
               "<font face='Mono'>192.168.1.0/24</font> with your home network (Project 1 shows how to find it)."))
    s.append(code("""
sudo ufw default deny incoming        # block everything coming in...
sudo ufw default allow outgoing       # ...but let the Pi reach out (updates etc.)
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp    # SSH, from home only
sudo ufw enable
sudo ufw status numbered              # check: you'll add a rule per project later
""", "ON THE PI"))
    s.append(H2("Ring 4: lock out the guessers"))
    s.append(P("<font face='Mono'>fail2ban</font> watches the login records and blocks any address that keeps "
               "getting the password wrong. Create its settings file:"))
    s.append(code("""
sudo nano /etc/fail2ban/jail.local    # type the 5 lines below; Ctrl+O, Enter, Ctrl+X

[sshd]
enabled  = true
backend  = systemd
maxretry = 5
bantime  = 1h

sudo systemctl restart fail2ban
sudo fail2ban-client status sshd         # shows how many addresses are banned right now
""", "ON THE PI"))
    s.append(H2("Ring 5: watch what happens"))
    s.append(code("""
journalctl -u ssh --since today          # every SSH login attempt today
last -n 10                               # the last 10 successful logins
sudo ss -tulpn                           # which programs are listening on which ports
""", "ON THE PI"))
    s.append(callout("legal", "<b>Never \"port-forward\" the Pi.</b> Routers can pass connections from the internet "
                              "to a device inside. Don't do that for anything in this book. Your practice targets "
                              "are meant to be broken, and the internet is full of robots looking for exactly that."))
    s.append(H2("Lock-down checklist"))
    s.append(table([
        ["\u2610", "Check", "How to confirm"],
        ["\u2610", "Username isn't \"pi\"; strong password", "you chose it in Imager"],
        ["\u2610", "Fully updated; automatic updates on", "sudo apt update shows nothing to upgrade"],
        ["\u2610", "Key login works; passwords are off", "ssh from a new window asks for the key passphrase"],
        ["\u2610", "Firewall on, home network only", "sudo ufw status"],
        ["\u2610", "fail2ban running", "sudo fail2ban-client status sshd"],
        ["\u2610", "No port forwarding to the Pi", "check your router's \"port forwarding\" page"],
    ], widths=[0.06, 0.47, 0.47]))
    s.append(PageBreak())
    return s


# ====================================================================== project 1
def p1():
    s = chapter("Project 1", "Who's on My Network?", PART_B)
    s.append(P("Every phone, TV, speaker and laptop in your home has an address on your network. Attackers start "
               "by mapping what's there, and so do defenders. You'll make the map, then write a Python tool that "
               "warns you when a device you've never seen shows up.", "lead"))
    s.append(figure(F.home_lab(), "Your home lab. The green box is the whole playground. Everything outside it "
                                  "is off limits."))
    s.append(H2("Step 1: find your network's address range"))
    s.append(code("""
ip -4 addr show eth0
#   inet 192.168.1.50/24 ...       <- the Pi's address and the network size
# /24 = "the first three numbers are the network": 192.168.1.0 to 192.168.1.255
""", "ON THE PI"))
    s.append(H2("Step 2: a ping sweep"))
    s.append(P("A ping sweep asks each address \"are you there?\" and touches no ports. It's the gentlest scan "
               "there is. <font face='Mono'>sudo</font> lets nmap read hardware addresses, which reveal each "
               "device's maker."))
    s.append(code("""
sudo nmap -sn 192.168.1.0/24

Nmap scan report for router.lan (192.168.1.1)
Host is up (0.0011s latency).
MAC Address: A4:2B:B0:xx:xx:xx (TP-Link)
Nmap scan report for 192.168.1.20
MAC Address: 3C:22:FB:xx:xx:xx (Apple)
...
Nmap done: 256 IP addresses (9 hosts up) scanned in 3.02 seconds
""", "ON THE PI  (sample output)"))
    s.append(H2("Step 3: your own \"new device\" alarm"))
    s.append(P("Save this as <font face='Mono'>~/pi-lab/whos_home.py</font>. It runs the same sweep, reads "
               "nmap's machine-readable XML output, and compares the results with a list of devices you've "
               "approved."))
    s += code_file("whos_home.py", "~/pi-lab/whos_home.py")
    s.append(code("""
cd ~/pi-lab
sudo python3 whos_home.py 192.168.1.0/24 --save   # first run: remember today's devices
sudo python3 whos_home.py 192.168.1.0/24          # later runs mark new ones  <-- NEW
""", "ON THE PI"))
    s.append(callout("try", "Label your map. Make a table of every device: address, maker, what it actually is "
                            "(\"Samsung = the living-room TV\"). Anything you can't identify is worth a closer look, "
                            "and it's exactly what a real security assessment's first page looks like."))
    s.append(H2("Step 4: look closer (at your own devices only)"))
    s.append(code("""
sudo nmap -sV 192.168.1.1          # your router: what does it offer inside your home?
sudo nmap -sV localhost            # the Pi itself: compare with 'sudo ss -tulpn'
""", "ON THE PI"))
    s.append(P("<font face='Mono'>-sV</font> knocks on the 1,000 most common ports and asks each open one what "
               "software it runs. On your router you might see a web admin page (80/443) and DNS (53). Anything "
               "surprising, like an old remote-access service, is a finding: switch it off in the router's settings."))
    s.append(callout("legal", "Port scans (<font face='Mono'>-sV</font>) are more intrusive than ping sweeps. Only "
                              "scan devices you own, or ones whose owner has said yes. Your flatmate's laptop is "
                              "their laptop."))
    s.append(PageBreak())
    return s


# ====================================================================== project 2
def p2():
    s = chapter("Project 2", "Pi-hole: See What Your Devices Ask For", PART_B)
    s.append(P("Every time a device visits a website, it first asks a <b>DNS server</b> \"what's the address for "
               "this name?\" (handbook Chapter 11). Pi-hole makes your Pi the one answering, so it can refuse to "
               "give directions to ad and tracking companies, and write down every question.", "lead"))
    s.append(figure(F.pihole_flow(), "Pi-hole answers real questions normally and sends trackers to nowhere."))
    s.append(H2("Install it (and learn a habit)"))
    s.append(P("Pi-hole's official install is one line that downloads a script and runs it at once. That's "
               "convenient, but you're running someone else's code as administrator without reading it. A good "
               "security habit: download it, look, then run it."))
    s.append(code("""
curl -sSL https://install.pi-hole.net -o pihole-install.sh    # download, don't run yet
less pihole-install.sh                                       # skim it (q to quit)
sudo bash pihole-install.sh                                  # now run it
""", "ON THE PI"))
    s.append(bullets([
        "Choose an <b>upstream DNS</b> provider: the real server Pi-hole asks for allowed names (for example Quad9).",
        "Keep the suggested blocklist and say yes to the web interface and query logging.",
        "When it finishes, set your admin password: <font face='Mono'>sudo pihole setpassword</font>.",
    ]))
    s.append(code("""
sudo ufw allow from 192.168.1.0/24 to any port 53              # DNS (TCP and UDP)
sudo ufw allow from 192.168.1.0/24 to any port 80 proto tcp    # the admin web page
""", "ON THE PI"))
    s.append(P("Now open <font face='Mono'>http://pi-lab.local/admin</font> (or the Pi's number, e.g. "
               "<font face='Mono'>http://192.168.1.50/admin</font>) in your laptop's browser and log in."))
    s.append(H2("Point ONE device at it first"))
    s.append(P("Test on your own laptop before changing the whole house. In your laptop's network settings, set "
               "the DNS server to the Pi's address. Browse a news site, then open <b>Query Log</b> in Pi-hole. "
               "When it all works, set the Pi as the DNS server in your <b>router's</b> DHCP settings, and every "
               "device in the home will use it."))
    s.append(table([
        ["What you'll notice", "What it teaches you"],
        ["One web page triggers dozens of lookups", "Modern sites pull in code from many companies"],
        ["Smart TVs and speakers ask constantly, even when \"off\"", "Devices phone home: that's their attack surface and your privacy"],
        ["Some blocked names appear every few minutes", "Tracking is automatic, not just when you browse"],
        ["A few sites break", "Blocking is a trade-off; you can allow-list a name in one click"],
    ], widths=[0.45, 0.55]))
    s.append(callout("legal", "The Query Log shows which sites <b>everyone</b> in your home looks up. That's "
                              "private information. Tell the people you live with before you switch it on for the "
                              "whole house, and don't snoop. Good security people protect privacy; they don't "
                              "collect it."))
    s.append(callout("tip", "To undo everything, set DNS back to \"automatic\" on the router (or the laptop). The "
                            "internet works exactly as before."))
    s.append(PageBreak())
    return s


# ====================================================================== project 3
def p3():
    s = chapter("Project 3", "Watch the Wire", PART_B)
    s.append(P("Packet sniffing means recording the messages that pass through a network card. It's how "
               "defenders investigate incidents and how you'll finally <b>see</b> the difference between HTTP and "
               "HTTPS.", "lead"))
    s.append(H2("Why you only see part of the traffic"))
    s.append(P("Your home network uses a <b>switch</b> (inside the router) that delivers each message only to the "
               "device it's addressed to. So the Pi sees its own traffic, broadcasts (\"is anyone out there?\"), and "
               "thanks to Project 2, every DNS question your devices ask it. That's plenty to learn from, and it "
               "means you can't accidentally record your family's video calls."))
    s.append(H2("Watch DNS questions arrive"))
    s.append(code("""
sudo tcpdump -i eth0 -n -c 10 port 53

14:02:11.512 IP 192.168.1.20.51812 > 192.168.1.50.53: 4411+ A? www.wikipedia.org. (35)
14:02:11.530 IP 192.168.1.50.53 > 192.168.1.20.51812: 4411 1/0/0 A 185.15.59.224 (51)
""", "ON THE PI  (sample output)"))
    s.append(P("Read it left to right: time; the laptop (<font face='Mono'>.20</font>) asks the Pi "
               "(<font face='Mono'>.50</font>) on port 53 for the A record (IPv4 address) of "
               "<font face='Mono'>www.wikipedia.org</font>; the Pi answers with one address."))
    s.append(H2("HTTP vs HTTPS, with your own eyes"))
    s.append(P("Open two SSH windows to the Pi. In the first, start capturing web traffic and print it as text "
               "(<font face='Mono'>-A</font>). In the second, fetch a page without encryption:"))
    s.append(code("""
sudo tcpdump -i eth0 -n -A port 80          # window 1: readable web traffic
curl http://example.com                      # window 2: plain HTTP
""", "ON THE PI"))
    s.append(P("Window 1 fills with readable text: <font face='Mono'>GET / HTTP/1.1</font>, "
               "<font face='Mono'>Host: example.com</font>, then the page's HTML. Anyone on the path could read "
               "it. Now try HTTPS and watch only the <b>name</b> leak:"))
    s.append(code("""
sudo tshark -i eth0 -Y "tls.handshake.extensions_server_name" \\
     -T fields -e tls.handshake.extensions_server_name          # window 1
curl -s https://example.com > /dev/null                           # window 2
""", "ON THE PI"))
    s.append(P("tshark prints just <font face='Mono'>example.com</font>: the name is sent in the clear so the "
               "server knows which certificate to show (that's called <b>SNI</b>). The page itself is encrypted "
               "gibberish. That's what the padlock in your browser really means."))
    s.append(H2("Save a capture and open it in Wireshark"))
    s.append(code("""
sudo tcpdump -i eth0 -w ~/pi-lab/capture.pcap -c 500     # ON THE PI: record 500 packets
scp you@pi-lab.local:pi-lab/capture.pcap .               # ON YOUR LAPTOP: copy it over
""", "PI, THEN LAPTOP"))
    s.append(P("Install Wireshark (free, <font face='Mono'>wireshark.org</font>) on your laptop and open the file. "
               "Try the filters below in its top bar."))
    s.append(table([
        ["Wireshark filter", "Shows"],
        ["dns", "only DNS questions and answers"],
        ["http", "unencrypted web traffic"],
        ["tls.handshake.type == 1", "the start of every HTTPS connection"],
        ["ip.addr == 192.168.1.20", "everything to or from one device"],
        ["tcp.flags.syn == 1 &amp;&amp; tcp.flags.ack == 0", "new connection attempts (handbook Ch. 11's handshake)"],
    ], widths=[0.5, 0.5], mono_cols=(0,)))
    s.append(callout("legal", "Recording other people's communications without permission is a crime in most "
                              "countries (wiretapping laws). Capture your own traffic, on your own network. Delete "
                              "captures when you're done; they can contain private details."))
    s.append(PageBreak())
    return s


# ====================================================================== project 4
def p4():
    s = chapter("Project 4", "Be Your Own Target: Juice Shop", PART_B)
    s.append(P("OWASP Juice Shop is a pretend online shop with more than 100 deliberately planted security bugs, "
               "made for practice. It's the safest, most legal way to try the web attacks from handbook "
               "Chapter 14. You'll run it on the Pi and attack it from your laptop.", "lead"))
    s.append(figure(F.pi_ports(), "After this project your Pi has four \"doors\" (ports), each for one job."))
    s.append(H2("Install Docker"))
    s.append(P("Docker runs programs in sealed boxes called <b>containers</b>. One command downloads Juice Shop "
               "with everything it needs, and deleting the container wipes it clean."))
    s.append(code("""
curl -fsSL https://get.docker.com -o get-docker.sh     # Docker's official installer
less get-docker.sh                                     # skim it, as in Project 2
sudo sh get-docker.sh
sudo usermod -aG docker $USER                          # let your user run docker...
exit                                                   # ...then log out and back in
""", "ON THE PI"))
    s.append(H2("Start the shop"))
    s.append(code("""
docker run -d --name juice -p 3000:3000 --restart unless-stopped bkimminich/juice-shop
docker ps                                  # STATUS should say "Up"
""", "ON THE PI"))
    s.append(P("The first start downloads a few hundred megabytes and takes a minute or two. Then open "
               "<font face='Mono'>http://pi-lab.local:3000</font> in your laptop's browser. You'll see a juice shop. "
               "Your first mission is to find its hidden <b>Score Board</b> page, which tracks every challenge. Hint: "
               "the website's own JavaScript mentions it. Your browser's Developer Tools (F12) are your best friend."))
    s.append(table([
        ["Handbook Chapter 14 idea", "Try it in Juice Shop"],
        ["Injection (SQL)", "Can you log in as the administrator without knowing the password?"],
        ["Cross-site scripting (XSS)", "Can you make the search box run your own JavaScript?"],
        ["Broken access control", "Can you see another customer's shopping basket?"],
        ["Security misconfiguration", "Are there error pages or files that reveal too much?"],
    ], widths=[0.4, 0.6]))
    s.append(callout("warning", "<b>Docker ignores ufw.</b> Ports published with <font face='Mono'>-p</font> skip the "
                                "firewall rules from Chapter 3, so Juice Shop is reachable by every device in your "
                                "home. That's fine on a home network behind a router, but it's one more reason to "
                                "<b>never</b> port-forward to the Pi. Stop it when you're not practising: "
                                "<font face='Mono'>docker stop juice</font>."))
    s.append(code("""
docker stop juice              # pause the shop
docker start juice             # carry on later (your progress is kept)
docker rm -f juice             # delete it; run 'docker run' again for a fresh shop
""", "ON THE PI"))
    s.append(callout("remember", "Write down how you solved each challenge: what you tried, what worked, and how a "
                                 "developer should fix it. That's practice for the reports in handbook Chapter 19, "
                                 "and the start of a portfolio."))
    s.append(PageBreak())
    return s


# ====================================================================== project 5
def p5():
    s = chapter("Project 5", "Build a Honeypot", PART_B)
    s.append(P("A <b>honeypot</b> is a fake target: a door that looks real, leads nowhere, and records everyone who "
               "knocks. Nobody in your home has any reason to connect to it, so any knock is worth knowing about. "
               "A scan from a hacked smart plug, or a visitor's infected laptop, would show up here.", "lead"))
    s.append(figure(F.honeypot_flow(), "What the honeypot does with every connection."))
    s.append(H2("The code"))
    s.append(P("Save this as <font face='Mono'>~/pi-lab/honeypot.py</font>. It listens on port 2222, greets "
               "visitors like a real SSH server, records what their software says back, and (in Project 6) "
               "flashes a light. It never runs anything a visitor sends."))
    s += code_file("honeypot.py", "~/pi-lab/honeypot.py")
    s.append(H2("Run it and knock"))
    s.append(code("""
sudo ufw allow from 192.168.1.0/24 to any port 2222 proto tcp
cd ~/pi-lab && python3 honeypot.py
""", "ON THE PI"))
    s.append(code("""
ssh -p 2222 test@pi-lab.local          # the honeypot hangs up on you: that's correct
""", "ON YOUR LAPTOP"))
    s.append(code("""
Honeypot listening on port 2222. Ctrl+C to stop.
[2027-01-01T09:52:45] knock from 192.168.1.20  SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13.20

$ python3 honeypot.py --report
3 knock(s) recorded

Who knocked most:
  192.168.1.20        3

What software they used:
     1  SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13.20
     1  SSH-2.0-PuTTY_Release_0.81
     1  (said nothing)
""", "ON THE PI  (real test output; addresses changed to match this book's home network)"))
    s.append(P("\"Said nothing\" is interesting: that's what a port scanner like "
               "<font face='Mono'>nmap</font> looks like. It checks the door is there and leaves. Try it: "
               "<font face='Mono'>nmap -p 2222 pi-lab.local</font> from your laptop, then check the report."))
    s.append(H2("Keep it running all the time"))
    s.append(P("A <b>systemd service</b> starts the honeypot at boot and restarts it if it crashes. Replace "
               "<font face='Mono'>you</font> with your username in both places:"))
    s.append(code("""
sudo nano /etc/systemd/system/honeypot.service

[Unit]
Description=Tiny fake-SSH honeypot
After=network-online.target

[Service]
User=you
WorkingDirectory=/home/you/pi-lab
ExecStart=/usr/bin/python3 honeypot.py
Restart=on-failure

[Install]
WantedBy=multi-user.target

sudo systemctl enable --now honeypot      # start now and at every boot
journalctl -u honeypot -f                 # watch it live (Ctrl+C to stop watching)
""", "ON THE PI"))
    s.append(callout("tip", "Grown-up honeypots worth exploring next: <b>OpenCanary</b> fakes many services at once, "
                            "and <b>Cowrie</b> pretends to let attackers log in so it can record what they type. "
                            "Keep them inside your home network until you really understand the risks."))
    s.append(PageBreak())
    return s


# ====================================================================== project 6
def p6():
    s = chapter("Project 6", "The Alarm Light", PART_B)
    s.append(P("The row of pins along the Pi's edge is the <b>GPIO header</b> (General-Purpose Input/Output). "
               "Your code can switch a pin on and off, and that can light an LED. You'll wire one up and your "
               "honeypot will flash it whenever someone knocks. Your first piece of physical security kit!", "lead"))
    s.append(figure(F.gpio_wiring(), "The circuit: pin 11 (GPIO17) \u2192 resistor \u2192 LED \u2192 pin 9 (ground)."))
    s.append(H2("Wire it up"))
    s.append(bullets([
        "Shut the Pi down (<font face='Mono'>sudo poweroff</font>) and unplug the power.",
        "Push the LED into the breadboard. Its <b>long</b> leg is positive (+), its <b>short</b> leg is negative "
        "(\u2212) and there's usually a flat edge on that side.",
        "Connect a 220\u2013330 \u03a9 resistor from a spare row to the LED's long leg's row.",
        "Jumper wire from <b>pin 11</b> on the Pi to the resistor's free end.",
        "Jumper wire from the LED's short leg's row to <b>pin 9</b> (ground).",
        "Check it twice against the picture, then power up.",
    ], numbered=True))
    s.append(callout("warning", "GPIO pins work at 3.3 volts. Never connect one directly to the 5 V pins "
                                "(pins 2 and 4) or straight to ground without a resistor: you can permanently "
                                "damage the Pi. If something gets hot, unplug it."))
    s.append(H2("Test the light"))
    s += code_file("led_test.py", "~/pi-lab/led_test.py")
    s.append(code("""
python3 ~/pi-lab/led_test.py          # blink, blink... Ctrl+C to stop
""", "ON THE PI"))
    s.append(P("If it doesn't light, the LED is most likely backwards: turn it round. No damage done."))
    s.append(H2("Connect it to the honeypot"))
    s.append(P("Nothing to change! <font face='Mono'>honeypot.py</font> already tries to use an LED on GPIO17 and "
               "blinks it five times for every knock. Restart the service "
               "(<font face='Mono'>sudo systemctl restart honeypot</font>), knock from your laptop with "
               "<font face='Mono'>ssh -p 2222 test@pi-lab.local</font>, and watch the light."))
    s.append(callout("try", "Extend it: add a push button on another pin that \"acknowledges\" the alarm; switch the "
                            "LED for a buzzer; or use a red LED for unknown addresses and a green one for your laptop. "
                            "The gpiozero library's documentation has a recipe for each."))
    s.append(PageBreak())
    return s


# ====================================================================== project 7
def p7():
    s = chapter("Project 7", "Check Your Own Wi-Fi", PART_B)
    s.append(P("Your Wi-Fi is the front door of your home network, and it reaches past your walls. In this project "
               "you'll use the Pi to see your network the way an outsider would, then fix what you find in the "
               "router's settings.", "lead"))
    s.append(H2("Survey the airwaves"))
    s.append(P("The Pi's built-in Wi-Fi can list nearby networks, just like your phone's Wi-Fi menu, but with "
               "more detail:"))
    s.append(code("""
sudo nmcli dev wifi rescan
nmcli -f SSID,CHAN,SIGNAL,SECURITY dev wifi list

SSID             CHAN  SIGNAL  SECURITY
MyHome-5G        36    82      WPA3
MyHome           6     77      WPA2 WPA3
SmartPlug-3F9A   11    40      --
""", "ON THE PI  (sample output)"))
    s.append(P("Look for <b>your</b> networks only. In the sample, the open network with no security "
               "(<font face='Mono'>--</font>) turns out to be a smart plug's setup hotspot that was never switched off: "
               "a real and common finding."))
    s.append(H2("Your router checklist"))
    s.append(table([
        ["Setting", "Aim for", "Why"],
        ["Wi-Fi security", "WPA3, or WPA2 with AES (\"WPA2-Personal\")", "Older WEP/WPA/TKIP can be broken"],
        ["Wi-Fi password", "15+ characters, a random phrase", "See the cracking-time chart, handbook Ch. 15"],
        ["WPS (push-button / PIN setup)", "Off", "The PIN method has well-known weaknesses"],
        ["Router admin password", "Changed from the default", "Default passwords are published online"],
        ["Remote management", "Off", "Admin page reachable only from inside"],
        ["Firmware", "Latest version, auto-update on", "Fixes known security holes"],
        ["Guest network", "On, for smart devices and visitors", "Keeps cheap gadgets away from your laptops"],
    ], widths=[0.27, 0.36, 0.37]))
    s.append(H2("Going further: monitor mode"))
    s.append(P("Normally a Wi-Fi card ignores messages not meant for it. In <b>monitor mode</b> it hears all "
               "the radio traffic around it, like a scanner. Security testers use it to audit wireless networks."))
    s.append(figure(F.wifi_modes(), "Managed mode keeps only your messages; monitor mode hears everything in range."))
    s.append(P("Raspberry Pi OS can't put the built-in Wi-Fi into monitor mode. Two options: Kali Linux for "
               "Raspberry Pi, whose 2025 and later releases use patched \"Nexmon\" drivers to enable it on the built-in "
               "chip (including the Pi 5), or a USB Wi-Fi adapter that supports monitor mode (the optional grey "
               "item on the shopping list). Then, with the <font face='Mono'>aircrack-ng</font> tools, look "
               "<b>only</b> at your own network by giving its hardware address (BSSID) and channel:"))
    s.append(code("""
sudo apt install -y aircrack-ng
sudo airmon-ng start wlan1                                  # wlan1 = the USB adapter
sudo airodump-ng --bssid AA:BB:CC:DD:EE:FF -c 36 wlan1mon  # YOUR BSSID + channel
sudo airmon-ng stop wlan1mon                                # back to normal when done
""", "ON THE PI (with a monitor-mode adapter)"))
    s.append(callout("legal", "<b>Read this twice.</b> Listening in to, or attacking, Wi-Fi networks you don't own is "
                              "illegal almost everywhere, even just capturing their traffic. Lock airodump-ng onto "
                              "your own router with <font face='Mono'>--bssid</font>, don't collect other people's "
                              "data, and never try to get into a network that isn't yours. Cracking practice belongs "
                              "on your own router with a test password, or in a CTF."))
    s.append(PageBreak())
    return s


# ====================================================================== appendices
def appx_a():
    s = chapter("Appendix A", "A Four-Week Plan", APPX)
    s.append(P("About an hour on most evenings gets you through everything in a month. Projects overlap on purpose: "
               "the honeypot is quick, so it shares a week with Juice Shop, which you'll keep coming back to."))
    s.append(figure(F.plan_gantt(), "A month of evenings. Blue = setup, aqua = watching your network, orange = "
                                    "attack and defence, violet = hardware and Wi-Fi."))
    s.append(H2("Pi command cheat sheet"))
    s.append(table([
        ["Command", "Does"],
        ["ssh you@pi-lab.local", "log in from your laptop"],
        ["sudo apt update &amp;&amp; sudo apt full-upgrade -y", "install all updates"],
        ["sudo poweroff  /  sudo reboot", "shut down safely / restart (never just pull the plug)"],
        ["sudo ufw status numbered  /  sudo ufw delete 3", "list firewall rules / delete rule 3"],
        ["sudo fail2ban-client status sshd", "who has been banned"],
        ["sudo ss -tulpn", "what's listening on which port"],
        ["sudo nmap -sn 192.168.1.0/24", "who's on the network (Project 1)"],
        ["pihole status  /  pihole -up", "Pi-hole health / update Pi-hole"],
        ["sudo tcpdump -i eth0 -n port 53", "watch DNS questions (Project 3)"],
        ["docker ps  /  docker stop juice", "running containers / stop Juice Shop"],
        ["systemctl status honeypot", "is the honeypot running?"],
    ], widths=[0.55, 0.45], mono_cols=(0,)))
    s.append(PageBreak())
    return s


def appx_b():
    s = chapter("Appendix B", "When Things Go Wrong", APPX)
    s.append(table([
        ["Problem", "Most likely cause", "Fix"],
        ["pi-lab.local not found", "Your laptop can't see the name", "Use the IP address from your router's device list"],
        ["SSH: Connection refused", "SSH wasn't enabled in Imager", "Re-flash the card with SSH turned on"],
        ["SSH: Permission denied (publickey)", "Passwords are off and the key isn't on the Pi", "Use the old window, or a screen + keyboard, to add the key"],
        ["WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED", "You re-flashed the Pi (new fingerprint)", "ssh-keygen -R pi-lab.local, then connect again. Be suspicious if you didn't re-flash!"],
        ["Random crashes or \"undervoltage\"", "Weak power supply", "Use the official supply"],
        ["Very slow, fan screaming", "Overheating", "Case with fan; check vcgencmd measure_temp"],
        ["Internet stops for the whole house", "Pi-hole is down, and the router points at it", "Set router DNS back to automatic, then fix the Pi"],
        ["A site is broken behind Pi-hole", "A needed name is blocked", "Query Log \u2192 find the blocked name \u2192 Allow"],
        ["docker: permission denied", "You haven't logged out since usermod", "exit and SSH in again"],
        ["Juice Shop page won't load", "Still starting, or stopped", "docker ps; wait a minute; docker logs juice"],
        ["honeypot: Address already in use", "It's already running as a service", "sudo systemctl stop honeypot first"],
        ["LED doesn't light", "LED backwards or wrong pin", "Flip the LED; recheck pins 9 and 11"],
    ], widths=[0.3, 0.32, 0.38], font_size=8))
    s.append(H2("Where next?"))
    s.append(bullets([
        "Run <b>Juice Shop</b> until you've solved every one-star and two-star challenge, writing up each one.",
        "Put <b>Kali Linux</b> on a second microSD card and work through handbook Chapter 17's tools from the Pi.",
        "Try free beginner CTFs (handbook Appendix C). Your Pi makes a handy always-on attack box for them.",
        "Add a second target: <b>DVWA</b> (Damn Vulnerable Web Application) also runs in Docker.",
        "Write a blog post or GitHub README about your home lab. Employers love seeing this.",
    ]))
    s.append(callout("remember", "You've signed the Ethical Hacker's Pledge in the main handbook (Appendix D). It "
                                 "applies to every project here: permission first, do no harm, protect privacy, "
                                 "report what you find to the people who can fix it."))
    return s


def story():
    out = start_here() + ch1() + ch2() + ch3()
    out += p1() + p2() + p3() + p4() + p5() + p6() + p7()
    out += appx_a() + appx_b()
    return out
