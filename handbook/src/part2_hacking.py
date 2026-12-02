"""Part II: Ethical Hacking."""
from reportlab.platypus import PageBreak
from engine import P, H2, H3, bullets, code, callout, table, figure, chapter
import diagrams as dg
import charts as ch

PART2 = "Part II — Becoming an Ethical Hacker"


def ch9():
    s = chapter(9, "The Hacker's Code: Ethics & the Law", PART2)
    s.append(P("The word <b>hacker</b> originally meant someone who loves understanding how things work and "
               "making them do unexpected things. Ethical hackers (also called <b>penetration testers</b>, "
               "<b>security researchers</b> or <b>red teamers</b>) use attackers' techniques <i>with "
               "permission</i> to find weaknesses before criminals do. The skills are identical. "
               "<b>Permission is the only difference</b>, and it's everything.", "lead"))
    s.append(figure(dg.hats(), "Figure 9-1. The \"hat\" colours. Only one of them is a career; the others are crimes."))
    s.append(H2("Am I allowed to hack this?"))
    s.append(figure(dg.allowed_flowchart(), "Figure 9-2. Run through this every single time, before every test."))
    s.append(H2("The laws you need to know about"))
    s.append(P("Almost every country has laws against unauthorized access to computers. A few well-known "
               "examples:"))
    s.append(table([
        ["Country / region", "Law", "In short"],
        ["United States", "Computer Fraud and Abuse Act (CFAA), plus state laws",
         "Accessing a computer \"without authorization\" or exceeding authorized access is a crime"],
        ["United Kingdom", "Computer Misuse Act 1990",
         "Unauthorized access, and making or supplying tools intended for it, are offences"],
        ["European Union", "Directive 2013/40/EU and national laws; GDPR for personal data",
         "Illegal access and interception; handling personal data carries extra duties"],
        ["Canada", "Criminal Code s.342.1 (unauthorized use of computer)", "Similar offences"],
        ["Australia", "Criminal Code Act 1995, Part 10.7", "Unauthorized access, modification or impairment"],
    ], widths=[0.18, 0.37, 0.45]))
    s.append(callout("legal", "\"The website was badly secured\", \"I didn't change anything\" and \"I was going "
                     "to report it\" are <b>not defences</b>. Scanning, logging in with a guessed password or "
                     "reading data you weren't meant to see can all be crimes. Some countries now protect "
                     "good-faith security research in certain situations, but don't bet your future on it: "
                     "get permission in writing."))
    s.append(H2("Rules of engagement: what professionals agree before starting"))
    s.append(bullets([
        "<b>Written authorization</b> signed by someone who actually has the authority to grant it (the system "
        "owner, not just an employee).",
        "<b>Scope</b>: exactly which IP addresses, domains and apps are in, and which are explicitly out.",
        "<b>Allowed techniques</b>: is social engineering OK? Denial-of-service testing? (Usually not.)",
        "<b>Time window</b>: dates and hours when testing may happen.",
        "<b>Emergency contacts</b>: who to call if something breaks or you find evidence of a real attacker.",
        "<b>Data handling</b>: how you'll protect, store and later destroy anything sensitive you see.",
    ]))
    s.append(callout("remember", "Ethical hacking = <b>permission</b> + <b>scope</b> + <b>care</b> + "
                     "<b>confidentiality</b> + <b>a report that helps fix things</b>. Take away any one of these "
                     "and it isn't ethical hacking any more."))
    s.append(PageBreak())
    return s


def ch10():
    s = chapter(10, "Security Fundamentals", PART2)
    s.append(P("Before learning attacks, learn what we're protecting and why. These ideas are the vocabulary of "
               "the entire security industry, and they come up in every interview and certification.", "lead"))
    s.append(H2("The CIA triad"))
    s.append(figure(dg.cia_triad(), "Figure 10-1. Every attack hurts at least one of these three properties."))
    s.append(table([
        ["Attack", "What it breaks"],
        ["Stealing a customer database", "Confidentiality"],
        ["Changing the amount on a bank transfer", "Integrity"],
        ["Ransomware encrypting a hospital's files", "Availability (and usually confidentiality too)"],
        ["Flooding a website so nobody can use it (DDoS)", "Availability"],
    ], widths=[0.6, 0.4]))
    s.append(H2("Authentication vs. authorization"))
    s.append(P("<b>Authentication</b> answers \"<i>who are you?</i>\" (passwords, fingerprints, security keys). "
               "<b>Authorization</b> answers \"<i>what are you allowed to do?</i>\" (only admins can delete "
               "users). Many serious bugs happen when a site authenticates you correctly but forgets to check "
               "authorization."))
    s.append(callout("jargon", "<b>MFA</b> (multi-factor authentication) means proving who you are with two or "
                     "more of: something you <b>know</b> (password), something you <b>have</b> (phone, security "
                     "key) and something you <b>are</b> (fingerprint). It stops most password-stealing attacks."))
    s.append(H2("Threats, vulnerabilities and risk"))
    s.append(table([
        ["Term", "Meaning", "House analogy"],
        ["Asset", "Something worth protecting", "Your TV"],
        ["Vulnerability", "A weakness", "A broken window latch"],
        ["Threat", "Someone or something that could exploit it", "A burglar in the neighbourhood"],
        ["Exploit", "The method of using the weakness", "Pushing the window open"],
        ["Risk", "How likely, and how bad, if it happens", "High: valuable TV, easy window"],
        ["Control", "A defence that reduces risk", "Fix the latch, add an alarm"],
    ], widths=[0.17, 0.43, 0.4]))
    s.append(figure(dg.risk_matrix(), "Figure 10-2. A risk matrix helps decide what to fix first."))
    s.append(H2("Defence in depth"))
    s.append(figure(dg.defense_in_depth(), "Figure 10-3. Layers of defence, like the walls of a castle."))
    s.append(callout("remember", "No single defence is perfect. Good security stacks many imperfect layers so "
                     "that one failure doesn't mean total failure. Other core principles: <b>least privilege</b> "
                     "(give each user only the access they need), <b>secure by default</b>, and <b>assume "
                     "breach</b> (plan for when, not if)."))
    s.append(PageBreak())
    return s


def ch11():
    s = chapter(11, "Networking for Hackers", PART2)
    s.append(P("Networks are how computers talk, and how attackers reach them. You don't need to be a network "
               "engineer, but you need to know the layers, addresses and ports like the back of your hand.",
               "lead"))
    s.append(H2("The layers"))
    s.append(P("Network communication is split into layers, each with one job. Data travelling out is wrapped "
               "in each layer's envelope on the way down, then unwrapped on the way up at the other end."))
    s.append(figure(dg.tcpip_layers(), "Figure 11-1. The OSI model (used in textbooks and interviews) next to "
                    "the TCP/IP model (what's really used)."))
    s.append(H2("IP addresses"))
    s.append(P("Every device on a network has an <b>IP address</b>. IPv4 addresses look like "
               "<font name='Mono'>192.168.1.25</font>: four numbers from 0 to 255. Some ranges are "
               "<b>private</b>: they're used inside homes and offices and can't be reached directly from the "
               "internet."))
    s.append(table([
        ["Range", "What it is"],
        ["10.0.0.0/8", "Private (big networks, labs)"],
        ["172.16.0.0/12", "Private"],
        ["192.168.0.0/16", "Private (most home routers)"],
        ["127.0.0.1", "\"localhost\": this computer, talking to itself"],
        ["192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24", "Reserved for documentation and examples"],
    ], widths=[0.5, 0.5], mono_cols=(0,)))
    s.append(callout("jargon", "The <b>/24</b> is <b>CIDR notation</b>: it says how many bits are the network "
                     "part. <font name='Mono'>192.168.1.0/24</font> means \"the 256 addresses from 192.168.1.0 to "
                     "192.168.1.255\". A smaller number after the slash means a bigger network."))
    s.append(H2("Ports: doors on a computer"))
    s.append(P("If an IP address is a building's street address, <b>ports</b> are the numbered doors. Each "
               "network program listens on a port. Scanning for open ports is how attackers (and defenders) "
               "see what a computer is offering to the world."))
    s.append(table([
        ["Port", "Service", "Notes"],
        ["21", "FTP", "File transfer; often sends passwords in plain text"],
        ["22", "SSH", "Secure remote command line"],
        ["23", "Telnet", "Old, unencrypted remote login: a red flag if open"],
        ["25", "SMTP", "Sending email"],
        ["53", "DNS", "Name lookups (UDP and TCP)"],
        ["80 / 443", "HTTP / HTTPS", "Websites (unencrypted / encrypted)"],
        ["139 / 445", "SMB", "Windows file sharing; historically heavily attacked"],
        ["3306", "MySQL", "Database: should rarely face the internet"],
        ["3389", "RDP", "Windows remote desktop: a common ransomware entry point"],
    ], widths=[0.15, 0.2, 0.65], mono_cols=(0,)))
    s.append(H2("TCP vs. UDP"))
    s.append(P("<b>TCP</b> is like a phone call: it sets up a connection, checks everything arrives, and "
               "re-sends lost pieces. <b>UDP</b> is like shouting across a room: faster, but nobody checks you "
               "were heard. Web pages use TCP; video calls, games and DNS often use UDP."))
    s.append(figure(dg.handshake(), "Figure 11-2. The TCP three-way handshake opens every TCP connection."))
    s.append(H2("DNS: the internet's phone book"))
    s.append(figure(dg.dns_lookup(), "Figure 11-3. How a name like example.com becomes an IP address."))
    s.append(H2("A tiny port checker in Python"))
    s.append(P("This uses the built-in <font name='Mono'>socket</font> module to attempt a full TCP connection. "
               "Point it only at your own machine or your lab."))
    s.append(code("""
import socket

def is_open(host, port, timeout=1.0):
    \"\"\"Return True if a TCP connection to host:port succeeds.\"\"\"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex((host, port)) == 0     # 0 means connected

target = "127.0.0.1"            # your own computer - always allowed
for port in [22, 80, 443, 3306, 8080]:
    print(port, "OPEN" if is_open(target, port) else "closed")
""", "portcheck.py"))
    s.append(callout("legal", "Even a simple port scan of a system you don't own can break the law or the "
                     "terms of service of your internet provider. Use <font name='Mono'>127.0.0.1</font>, your "
                     "own lab (Chapter 18), or <font name='Mono'>scanme.nmap.org</font>, which the Nmap project "
                     "provides specifically so people can test scans (gently; don't hammer it)."))
    s.append(PageBreak())
    return s


def ch12():
    s = chapter(12, "The Linux Command Line", PART2)
    s.append(P("Most servers on the internet run Linux, and so do most security tools. <b>Kali Linux</b> and "
               "<b>Parrot OS</b> are Linux versions packed with hacking tools. Getting comfortable in the "
               "Linux terminal is non-negotiable.", "lead"))
    s.append(figure(dg.linux_tree(), "Figure 12-1. The Linux filesystem is one big tree starting at /."))
    s.append(H2("Commands you'll use every day"))
    s.append(table([
        ["Command", "What it does", "Example"],
        ["ls -la", "List all files, with details", "ls -la /etc"],
        ["cd, pwd", "Change folder / show current folder", "cd ~/code"],
        ["cat, less", "Show a file / scroll through it", "less /var/log/syslog"],
        ["cp, mv, rm", "Copy / move-rename / delete", "cp a.txt b.txt"],
        ["grep", "Search text for a pattern", "grep -i \"failed\" auth.log"],
        ["find", "Find files", "find / -name \"*.conf\" 2&gt;/dev/null"],
        ["chmod, chown", "Change permissions / owner", "chmod 600 key.pem"],
        ["sudo", "Run one command as the administrator (root)", "sudo apt update"],
        ["ps, top, kill", "List / watch / stop running programs", "ps aux | grep python"],
        ["ip a, ss -tulpn", "Show network addresses / listening ports", "ss -tulpn"],
        ["curl, wget", "Fetch from the web", "curl -I https://example.com"],
        ["man", "Read the manual for any command", "man grep"],
    ], widths=[0.2, 0.42, 0.38], mono_cols=(0, 2)))
    s.append(callout("warning", "<font name='Mono'>rm -rf</font> deletes things permanently with no "
                     "recycle bin and no \"are you sure?\". Double-check the path every time, especially with "
                     "<font name='Mono'>sudo</font>."))
    s.append(H2("File permissions"))
    s.append(P("Every Linux file says who can <b>r</b>ead, <b>w</b>rite and e<b>x</b>ecute it, for three groups "
               "of people: the owner, the file's group, and everyone else. Misconfigured permissions are a "
               "classic way attackers go from a normal user to full control (<b>privilege escalation</b>)."))
    s.append(figure(dg.permissions(), "Figure 12-2. Reading permissions: -rwxr-xr-x is 755, -rwxr-xr-- is 754."))
    s.append(H2("Pipes: the Linux superpower"))
    s.append(P("The <font name='Mono'>|</font> (pipe) sends one command's output into the next command. Small "
               "tools chained together become powerful ones. This one-liner does the same job as the Python "
               "log analyzer in Chapter 4:"))
    s.append(code("""
$ grep "Failed password" /var/log/auth.log \\
    | awk '{print $(NF-3)}' | sort | uniq -c | sort -rn | head
     58 203.0.113.77
     12 198.51.100.4
      3 192.0.2.10
"""))
    s.append(callout("try", "Play <b>OverTheWire: Bandit</b> (free, in your browser + terminal). Each level "
                     "teaches a Linux skill and is completely legal: the systems exist to be practised on."))
    s.append(PageBreak())
    return s


def ch13():
    s = chapter(13, "The Ethical Hacking Process", PART2)
    s.append(P("Real penetration testing isn't movie-style frantic typing. It's a methodical process, with "
               "careful notes at every step. Following a methodology means you don't miss things, and you can "
               "prove what you did.", "lead"))
    s.append(figure(dg.pentest_cycle(), "Figure 13-1. The phases of a penetration test."))
    s.append(H2("Phase 0: Plan and get permission"))
    s.append(P("Agree scope and rules of engagement in writing (Chapter 9). No paperwork, no testing."))
    s.append(H2("Phase 1: Reconnaissance"))
    s.append(P("Gather information about the target. <b>Passive</b> recon uses public information without "
               "touching the target's systems. <b>Active</b> recon interacts with them directly."))
    s.append(table([
        ["Passive (no contact with target)", "Active (touches target, needs permission)"],
        ["Company website, job ads (they reveal technologies used)", "Port scanning"],
        ["Public DNS records, certificate transparency logs", "Visiting every page, directory brute-forcing"],
        ["Search engines, social media, code on GitHub", "Banner grabbing, vulnerability scanning"],
        ["WHOIS registration data", "Sending test inputs to forms"],
    ], widths=[0.5, 0.5]))
    s.append(callout("jargon", "<b>OSINT</b> = Open-Source Intelligence: information gathered from publicly "
                     "available sources. Even passive OSINT about <i>people</i> raises privacy and ethical "
                     "questions; stay within scope."))
    s.append(H2("Phase 2: Scanning"))
    s.append(P("Find which hosts are alive and which ports are open. <b>Nmap</b> is the classic tool."))
    s.append(code("""
$ nmap -sV scanme.nmap.org         # which ports are open + what software is behind them
$ nmap -p- 10.10.10.20             # scan ALL 65,535 TCP ports (on your lab target)
$ nmap -sC -sV -oN notes.txt 10.10.10.20   # default scripts, versions, save output

PORT   STATE SERVICE VERSION
22/tcp open  ssh     OpenSSH 6.6.1p1 Ubuntu
80/tcp open  http    Apache httpd 2.4.7 ((Ubuntu))
""", "terminal: scanning targets you're allowed to scan"))
    s.append(H2("Phase 3: Enumeration"))
    s.append(P("Dig into each open service. What version is it? Which web pages exist? Are there default "
               "accounts? Is anything shared without a password? Old version numbers are gold: you look them up "
               "in public databases of known vulnerabilities (<b>CVEs</b>)."))
    s.append(callout("jargon", "A <b>CVE</b> (Common Vulnerabilities and Exposures) is a public ID for a known "
                     "security flaw, like <font name='Mono'>CVE-2021-44228</font> (\"Log4Shell\"). Defenders use "
                     "CVEs to know what to patch."))
    s.append(H2("Phase 4: Exploitation"))
    s.append(P("Use a weakness to prove real risk, for example gaining access to a lab machine with a known "
               "vulnerability. Professionals do the <i>minimum</i> needed to prove impact, avoid anything that "
               "could crash production systems, and stop immediately if something unexpected happens."))
    s.append(H2("Phase 5: Post-exploitation"))
    s.append(P("Show what an attacker could do next: what data is reachable, whether you can gain higher "
               "privileges, whether you can move to other machines. Then <b>clean up</b>: remove any accounts, "
               "files or changes you made."))
    s.append(H2("Phase 6: Reporting"))
    s.append(P("The report is the product. A brilliant hack that isn't clearly explained helps nobody. "
               "Chapter 19 covers this in detail."))
    s.append(callout("tip", "Take notes as you go, with timestamps, commands and screenshots. Tools like "
                     "Obsidian, CherryTree or plain Markdown files work great. Your future self (and your "
                     "report) will thank you."))
    s.append(PageBreak())
    return s


def ch14():
    s = chapter(14, "Web Application Vulnerabilities", PART2)
    s.append(P("The <b>OWASP Top 10</b> is the industry's list of the most critical web application security "
               "risks. It's maintained by the Open Worldwide Application Security Project and updated every few "
               "years. Here is the 2025 edition:", "lead"))
    s.append(table([
        ["#", "Risk", "In plain English"],
        ["A01", "Broken Access Control", "Users can see or do things they shouldn't (e.g. view other people's orders)"],
        ["A02", "Security Misconfiguration", "Default passwords, debug mode left on, overly open cloud storage"],
        ["A03", "Software Supply Chain Failures", "Vulnerable or malicious libraries, build tools and dependencies"],
        ["A04", "Cryptographic Failures", "Weak or missing encryption; sensitive data exposed"],
        ["A05", "Injection", "User input is run as code: SQL injection, command injection, XSS"],
        ["A06", "Insecure Design", "The plan itself is flawed, not just the code"],
        ["A07", "Authentication Failures", "Weak logins, no brute-force protection, broken sessions"],
        ["A08", "Software or Data Integrity Failures", "Trusting updates or data without verifying them"],
        ["A09", "Security Logging &amp; Alerting Failures", "Attacks happen and nobody notices"],
        ["A10", "Mishandling of Exceptional Conditions", "Errors handled badly: crashes, leaks, failing \"open\""],
    ], widths=[0.08, 0.36, 0.56]))
    s.append(callout("tip", "Practise every one of these legally and for free at <b>PortSwigger Web Security "
                     "Academy</b> and in <b>OWASP Juice Shop</b>, a deliberately broken online shop you run "
                     "yourself."))
    s.append(H2("SQL injection, step by step"))
    s.append(P("SQL injection happens when an app builds a database query by gluing user input into SQL text. "
               "The attacker types SQL instead of a name, and the database obeys."))
    s.append(code("""
# VULNERABLE - never do this
query = f"SELECT * FROM users WHERE name = '{username}' AND password = '{password}'"
db.execute(query)
""", "bad.py"))
    s.append(figure(dg.sqli_flow(), "Figure 14-1. The same input against vulnerable and fixed code."))
    s.append(P("With the username <font name='Mono'>' OR '1'='1' --</font> the query becomes "
               "<font name='Mono'>... WHERE name = '' OR '1'='1' --' AND password = '...'</font>. "
               "<font name='Mono'>'1'='1'</font> is always true, and <font name='Mono'>--</font> turns the "
               "password check into a comment. The attacker is logged in as the first user, often the admin."))
    s.append(code("""
# FIXED - parameterized query: SQL and data travel separately
db.execute("SELECT * FROM users WHERE name = ? AND password_hash = ?",
           (username, hash_of(password)))
""", "good.py"))
    s.append(H2("Cross-site scripting (XSS)"))
    s.append(P("XSS is injection into a <i>web page</i> instead of a database. If a site displays user input "
               "without escaping it, an attacker's JavaScript runs in other visitors' browsers."))
    s.append(figure(dg.xss_flow(), "Figure 14-2. Stored XSS: the attack waits on the page for victims."))
    s.append(code("""
import html

comment = '<script>alert("hacked")</script>'
print(html.escape(comment))
# &lt;script&gt;alert(&quot;hacked&quot;)&lt;/script&gt;   <- shown as text, never run
""", "escaping output in Python"))
    s.append(H2("Broken access control (IDOR)"))
    s.append(P("You view your invoice at <font name='Mono'>/invoice?id=1001</font>. What happens if you change "
               "it to <font name='Mono'>1002</font>? If you see a stranger's invoice, the site checked that you "
               "were <i>logged in</i> but not that the invoice was <i>yours</i>. This is an <b>Insecure Direct "
               "Object Reference</b>, one of the most common bugs reported in bug bounty programs."))
    s.append(code("""
@app.get("/invoice/<int:invoice_id>")
def show_invoice(invoice_id):
    invoice = Invoice.get(invoice_id)
    if invoice is None or invoice.owner_id != current_user.id:   # the authorization check
        abort(404)                                               # don't even reveal it exists
    return render(invoice)
""", "the fix: check ownership on the server, every time"))
    s.append(H2("The developer's defensive checklist"))
    s.append(table([
        ["Do this", "It prevents"],
        ["Parameterized queries / an ORM", "SQL injection"],
        ["Escape output; use a templating engine with auto-escaping; set a Content-Security-Policy", "XSS"],
        ["Check authorization on the server for every request and every object", "Broken access control, IDOR"],
        ["Hash passwords with bcrypt, scrypt or Argon2; offer MFA; rate-limit logins", "Credential attacks"],
        ["Keep dependencies updated; pin versions; scan them (e.g. pip-audit, npm audit)", "Supply-chain attacks"],
        ["Validate input against what you expect (type, length, format)", "Many injection and logic bugs"],
        ["Turn off debug mode; change defaults; give least privilege", "Misconfiguration"],
        ["Log security events and alert on suspicious patterns", "Silent breaches"],
        ["Fail safely: on error, deny access and show a generic message", "Exceptional-condition bugs"],
    ], widths=[0.68, 0.32]))
    s.append(PageBreak())
    return s


def ch15():
    s = chapter(15, "Passwords, Hashing & Crypto Basics", PART2)
    s.append(P("Cryptography is the maths that keeps secrets secret. You don't need to understand the maths to "
               "use it correctly, but you do need to know which tool to use for which job. Using the wrong one "
               "is a top cause of breaches.", "lead"))
    s.append(table([
        ["", "Encoding", "Hashing", "Encryption"],
        ["Purpose", "Change format", "Fingerprint / verify", "Keep secret"],
        ["Reversible?", "Yes, by anyone", "No (one-way)", "Yes, with the key"],
        ["Needs a key?", "No", "No", "Yes"],
        ["Examples", "Base64, URL-encoding, hex", "SHA-256, bcrypt, Argon2", "AES, RSA, ChaCha20"],
        ["Secure for secrets?", "✖ NO, it's not security", "✔ for passwords (slow hashes)", "✔ for data"],
    ], widths=[0.19, 0.27, 0.27, 0.27]))
    s.append(callout("warning", "Base64 is <b>not encryption</b>. <font name='Mono'>cGFzc3dvcmQ=</font> "
                     "decodes to <font name='Mono'>password</font> in one click. If you find credentials "
                     "\"protected\" only by Base64 on a test, that's a finding."))
    s.append(H2("Hashing: one-way fingerprints"))
    s.append(figure(dg.hashing_diagram(), "Figure 15-1. A hash function turns any input into a fixed-size "
                    "fingerprint (SHA-256 output shown, shortened)."))
    s.append(P("Websites shouldn't store your password, only its hash. When you log in, they hash what you typed "
               "and compare fingerprints. If the database is stolen, the attacker gets hashes, not passwords, "
               "and has to <b>guess</b>: hash billions of candidates and look for a match."))
    s.append(H2("Why slow hashes matter: the numbers"))
    s.append(P("General-purpose hashes like MD5 and SHA-256 are designed to be <i>fast</i>, which is great for "
               "checking file downloads and terrible for passwords. Password hashes like <b>bcrypt</b>, "
               "<b>scrypt</b> and <b>Argon2</b> are deliberately <i>slow</i>. The chart shows what that does to "
               "an attacker trying every possible combination."))
    s.append(figure(ch.password_chart(), "Figure 15-2. Length and slow hashing multiply each other. Each extra "
                    "character makes the job about 95× harder."))
    s.append(table(ch.password_table_rows(), widths=[0.12, 0.28, 0.3, 0.3]))
    s.append(P("<i>How these numbers were calculated:</i> a random password drawn from 95 printable characters "
               "has 95<super>n</super> possibilities; on average an attacker finds it halfway through. The "
               "guessing speeds are round-number assumptions for illustration (a fast hash on a multi-GPU rig "
               "vs. a high-cost bcrypt). Real speeds vary with hardware and settings."))
    s.append(callout("warning", "These times only apply to <b>truly random</b> passwords. Human-chosen ones like "
                     "<font name='Mono'>Summer2025!</font> fall in seconds to <b>dictionary attacks</b> that try "
                     "real leaked passwords and common patterns first. Length + randomness + a password manager "
                     "is the answer."))
    s.append(H2("Salting"))
    s.append(P("A <b>salt</b> is a random value added to each password before hashing, stored alongside the hash. "
               "Two users with the same password get different hashes, and attackers can't use precomputed "
               "tables (<b>rainbow tables</b>). Modern password hashes handle salting for you."))
    s.append(code("""
import hashlib, hmac, os

def hash_password(password: str) -> bytes:
    salt = os.urandom(16)                                   # a new random salt per user
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt + digest                                    # store both together

def check_password(password: str, stored: bytes) -> bool:
    salt, digest = stored[:16], stored[16:]
    attempt = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return hmac.compare_digest(attempt, digest)             # constant-time compare

record = hash_password("Correct-Horse-42!")
print(check_password("Correct-Horse-42!", record))   # True
print(check_password("correct-horse-42!", record))   # False
""", "passwords.py  (standard library only)"))
    s.append(H2("Encryption: symmetric and asymmetric"))
    s.append(figure(dg.crypto_compare(), "Figure 15-3. Two kinds of encryption, and how HTTPS combines them."))
    s.append(callout("remember", "<b>Never invent your own cryptography.</b> Use well-known, well-tested "
                     "libraries and standard algorithms. \"Clever\" homemade encryption is broken almost every "
                     "time."))
    s.append(H2("Protecting yourself"))
    s.append(bullets([
        "Use a <b>password manager</b> and let it generate long random passwords, a different one for every site.",
        "Turn on <b>MFA</b> everywhere, preferably an authenticator app, passkey or hardware security key rather "
        "than SMS.",
        "Check if your accounts appeared in breaches at <font name='Mono'>haveibeenpwned.com</font>.",
        "Use <b>passkeys</b> where offered: they can't be phished like passwords.",
    ]))
    s.append(PageBreak())
    return s


def ch16():
    s = chapter(16, "Social Engineering & Phishing", PART2)
    s.append(P("Why pick a lock when someone will open the door for you? <b>Social engineering</b> means "
               "manipulating people instead of computers. It's behind a large share of real-world breaches, "
               "because humans are helpful, busy and trusting.", "lead"))
    s.append(figure(dg.phishing_anatomy(), "Figure 16-1. Anatomy of a phishing email (fictional example)."))
    s.append(H2("Common techniques"))
    s.append(table([
        ["Technique", "How it works", "Defence"],
        ["Phishing", "Fake emails that lure you to a fake login page or malware", "Hover links, verify sender, MFA, report"],
        ["Spear phishing", "Phishing personalised using OSINT about the victim", "Training; verify unusual requests"],
        ["Vishing / smishing", "The same over phone calls / text messages", "Call back on a known number"],
        ["Pretexting", "A made-up story: \"I'm from IT, I need your code\"", "IT will never ask for your password"],
        ["Business email compromise", "\"CEO\" urgently asks finance to pay a new account", "Verify payment changes by phone"],
        ["Tailgating", "Following an employee through a secure door", "Badge policies; it's OK to ask"],
        ["Baiting", "Infected USB sticks left in car parks", "Never plug in unknown devices"],
        ["Deepfake voice/video", "AI-cloned voice of a boss or relative asking for money", "Agree a code word; verify another way"],
    ], widths=[0.22, 0.43, 0.35]))
    s.append(callout("legal", "Professional social-engineering tests (fake phishing campaigns, physical entry "
                     "tests) require specific written permission, and usually tight rules about what you may say "
                     "and do. Testing your friends, school or employer \"as a prank\" is not ethical hacking."))
    s.append(callout("remember", "The universal red flags: <b>urgency</b>, <b>authority</b>, <b>secrecy</b>, "
                     "and a request for <b>money, passwords or codes</b>. When you feel rushed, slow down and "
                     "verify through a separate channel."))
    s.append(PageBreak())
    return s


def ch17():
    s = chapter(17, "Tools of the Trade", PART2)
    s.append(P("Tools make you faster, but they don't replace understanding. Learn what each tool is "
               "<i>actually doing</i> under the hood; you've already built simple versions of several in this "
               "book. All of the tools below are free (or have a free edition) and are used by professionals "
               "<b>only on authorized targets</b>.", "lead"))
    s.append(table([
        ["Tool", "Phase", "What it's for"],
        ["Kali Linux / Parrot OS", "All", "Linux distributions with hundreds of security tools pre-installed"],
        ["Nmap", "Scanning", "Discover hosts, open ports, services and versions"],
        ["Wireshark", "Analysis", "Capture and inspect network traffic packet by packet"],
        ["Burp Suite (Community) / ZAP", "Web testing", "Intercept and modify traffic between browser and website"],
        ["Browser DevTools", "Web testing", "Inspect pages, requests, cookies and JavaScript"],
        ["Gobuster / ffuf", "Enumeration", "Find hidden directories and files on web servers"],
        ["sqlmap", "Exploitation", "Automate detection of SQL injection (lab use!)"],
        ["Metasploit Framework", "Exploitation", "A library of tested exploits and payloads"],
        ["John the Ripper / Hashcat", "Passwords", "Test password-hash strength by cracking"],
        ["CyberChef", "Analysis", "\"Cyber Swiss Army knife\": decode, encode, convert data"],
        ["Ghidra", "Reverse engineering", "Analyse compiled programs (from the NSA, open source)"],
        ["Python", "All", "Glue everything together and build what doesn't exist"],
    ], widths=[0.29, 0.18, 0.53]))
    s.append(callout("warning", "Download tools only from official sources. \"Free cracked hacking tools\" on "
                     "forums and video descriptions are a favourite way to infect aspiring hackers with "
                     "malware."))
    s.append(callout("remember", "Automated scanners produce false positives (reporting problems that aren't "
                     "real) and false negatives (missing real ones). A professional <b>verifies every "
                     "finding manually</b> before reporting it."))
    s.append(PageBreak())
    return s


def ch18():
    s = chapter(18, "Build Your Own Hacking Lab", PART2)
    s.append(P("A lab is a private, isolated playground of virtual computers that you own, so you can attack "
               "them as much as you like, completely legally. It's the single best investment in your learning.",
               "lead"))
    s.append(figure(dg.lab_network(), "Figure 18-1. A safe beginner lab: everything lives inside your computer "
                    "on an isolated virtual network."))
    s.append(H2("Building it, step by step"))
    s.append(bullets([
        "<b>Check your computer</b>: 16 GB of RAM is comfortable (8 GB works with fewer VMs running at once). "
        "Enable virtualization (VT-x/AMD-V) in your BIOS/UEFI if needed.",
        "<b>Install a hypervisor</b>: VirtualBox (free), VMware Workstation (free for personal use), or UTM on "
        "Apple Silicon Macs.",
        "<b>Create an isolated network</b>: in VirtualBox, use a <i>Host-only</i> or <i>Internal Network</i> "
        "adapter for the vulnerable machines, so they can't reach the internet and the internet can't reach them.",
        "<b>Add an attacker VM</b>: download Kali Linux's official pre-built VM image from kali.org.",
        "<b>Add targets</b>: Metasploitable 2, OWASP Juice Shop, DVWA (Damn Vulnerable Web Application).",
        "<b>Take snapshots</b> of every VM in a clean state, so you can roll back after you break things.",
    ], numbered=True))
    s.append(callout("warning", "Deliberately vulnerable machines like Metasploitable are <b>dangerous on a real "
                     "network</b>. Never give them a bridged or NAT connection to your home network or the "
                     "internet. Keep them on the isolated network only."))
    s.append(H2("Legal places to practise online"))
    s.append(table([
        ["Platform", "Best for", "Cost"],
        ["TryHackMe", "Guided beginner \"rooms\" in your browser", "Free tier + subscription"],
        ["Hack The Box (Academy &amp; Labs)", "Realistic machines; structured courses", "Free tier + subscription"],
        ["PortSwigger Web Security Academy", "The best free web hacking course and labs", "Free"],
        ["picoCTF", "Beginner capture-the-flag challenges (from Carnegie Mellon)", "Free"],
        ["OverTheWire", "Linux and security wargames (start with Bandit)", "Free"],
        ["OWASP Juice Shop", "A modern vulnerable web app you run yourself", "Free"],
        ["CTFtime.org", "Calendar of capture-the-flag competitions worldwide", "Free"],
    ], widths=[0.32, 0.46, 0.22]))
    s.append(callout("jargon", "A <b>CTF</b> (Capture The Flag) is a hacking competition where you solve "
                     "security puzzles to find hidden text strings called \"flags\". They're legal, fun, and "
                     "employers love seeing them on a CV."))
    s.append(PageBreak())
    return s


def ch19():
    s = chapter(19, "Writing Reports & Responsible Disclosure", PART2)
    s.append(P("Clients don't pay for hacking; they pay for <b>knowing what to fix</b>. Your report is the "
               "deliverable. It has two audiences: managers who need the big picture, and engineers who need "
               "exact steps.", "lead"))
    s.append(figure(dg.report_structure(), "Figure 19-1. The standard structure of a penetration test report."))
    s.append(H2("Rating severity with CVSS"))
    s.append(P("The <b>Common Vulnerability Scoring System</b> turns a vulnerability's characteristics (how "
               "easy it is to exploit, whether you need to log in, what the impact is) into a score from 0 to 10."))
    s.append(figure(ch.cvss_scale(), "Figure 19-2. CVSS score bands. Colour is paired with a label so it reads "
                    "in black-and-white print too."))
    s.append(H2("Anatomy of a good finding"))
    s.append(code("""
FINDING 3: SQL injection in login form                      Severity: CRITICAL (9.8)

Affected:   https://shop.example.test/login  (parameter: username)
Summary:    The username field is inserted directly into a SQL query, allowing an
            unauthenticated attacker to bypass login and read the entire database.
Evidence:   Entering  ' OR '1'='1' --  as the username logged in as 'admin'.
            (Screenshot 3a, request/response in Appendix B.)
Steps:      1. Browse to /login   2. Enter the payload above, any password   3. Submit
Impact:     Full access to 12,000 customer records including addresses.
Fix:        Use parameterized queries for all database access (see OWASP SQL Injection
            Prevention Cheat Sheet). Re-test after the fix.
""", "example finding (fictional)"))
    s.append(H2("Found a bug in the wild? Responsible disclosure"))
    s.append(P("If you stumble upon a vulnerability in a real website (without hacking it), report it privately "
               "so it can be fixed before criminals find it."))
    s.append(figure(dg.disclosure_timeline(), "Figure 19-3. A typical coordinated disclosure timeline."))
    s.append(bullets([
        "Look for a <font name='Mono'>/.well-known/security.txt</font> file or a \"security\" / \"bug bounty\" "
        "page on the site: it tells you how to report.",
        "<b>Bug bounty platforms</b> (HackerOne, Bugcrowd, Intigriti and others) host programs where companies "
        "invite testing and pay rewards. Read each program's scope and rules carefully: they're your permission.",
        "Never access more data than needed to show the problem, never keep data, and never demand payment "
        "for silence. That last one is extortion.",
        "If a company doesn't respond, national CERTs (computer emergency response teams) can help coordinate.",
    ]))
    s.append(PageBreak())
    return s


def ch20():
    s = chapter(20, "Your Roadmap: From Zero to Hired", PART2)
    s.append(P("Cybersecurity has a long-running shortage of skilled people, and many routes in. You don't "
               "need a degree to start, but you do need proof that you can do the work: projects, write-ups, "
               "CTF results and (often) certifications.", "lead"))
    s.append(figure(dg.career_path(), "Figure 20-1. The four stages of the learning path."))
    s.append(H2("A 12-week starter plan"))
    s.append(P("About 10 hours a week. Overlaps are deliberate: you'll practise coding while learning "
               "networking, and so on."))
    s.append(figure(ch.gantt(), "Figure 20-2. Twelve weeks from first line of code to first CTF and report."))
    s.append(figure(ch.weekly_hours(), "Figure 20-3. Spend most of your time doing, not watching."))
    s.append(H2("Certifications"))
    s.append(P("Certifications aren't magic, but they help get past HR filters and give your learning "
               "structure. A sensible order for beginners:"))
    s.append(table([
        ["Certification", "Level", "What it proves"],
        ["CompTIA Network+", "Beginner", "Networking fundamentals"],
        ["CompTIA Security+", "Beginner", "Broad security knowledge; widely requested in job ads"],
        ["eJPT (INE)", "Beginner, hands-on", "Practical junior penetration testing skills"],
        ["PNPT (TCM Security)", "Intermediate, hands-on", "A realistic pentest including the report"],
        ["CompTIA PenTest+ / CEH (EC-Council)", "Intermediate", "Pentesting knowledge; CEH is well known to HR"],
        ["OSCP (OffSec)", "Intermediate–advanced", "Respected, tough, hands-on exam"],
        ["CISSP (ISC2)", "Advanced, needs years of experience", "Security management and architecture"],
    ], widths=[0.33, 0.27, 0.4]))
    s.append(H2("Jobs you can aim for"))
    s.append(table([
        ["Role", "What you'd do"],
        ["SOC analyst (blue team)", "Watch alerts, investigate suspicious activity: the most common entry-level role"],
        ["Penetration tester (red team)", "Legally hack clients' systems and write reports"],
        ["Application security engineer", "Help developers build secure software; review code"],
        ["Cloud security engineer", "Secure AWS / Azure / Google Cloud setups"],
        ["Incident responder / forensics", "Investigate breaches and figure out what happened"],
        ["Bug bounty hunter", "Find and report bugs to companies' programs for rewards"],
    ], widths=[0.33, 0.67]))
    s.append(callout("tip", "Write about what you learn: a blog post per CTF challenge or lab machine (only for "
                     "retired challenges, or where write-ups are allowed). Teaching proves understanding, builds "
                     "your portfolio, and helps the next beginner."))
    s.append(callout("remember", "\"Impossible\" just means \"not learned yet\". Code a little every day, hack "
                     "only with permission, write down what you learn, and in a year you'll be the person "
                     "others ask for help."))
    s.append(PageBreak())
    return s


def part2():
    out = []
    for f in (ch9, ch10, ch11, ch12, ch13, ch14, ch15, ch16, ch17, ch18, ch19, ch20):
        out += f()
    return out
