"""Appendices: cheat sheets, glossary, resources, pledge."""
from reportlab.platypus import PageBreak, Spacer, Table, TableStyle, Paragraph
from reportlab.lib.units import inch
from engine import P, H2, H3, bullets, code, callout, table, chapter, S, C, TEXT_W, NAVY, GRID, INK_2

APPX = "Appendices"


def appendix_a():
    s = chapter("Appendix A", "Cheat Sheets", APPX)
    s.append(P("Tear these out (or print just these pages) and keep them next to your keyboard."))
    s.append(H2("Python"))
    s.append(code("""
x = 5; name = "Ada"; ok = True             # variables
print(f"{name} has {x}")                   # f-string output
s = input("Prompt: "); n = int(s)          # input + convert
if x > 3: ...  elif x == 3: ...  else: ...  # decisions
for item in my_list: ...                   # loop over items
for i in range(10): ...                    # 0..9
while cond: ...  break  continue           # loops & control
def add(a, b=0): return a + b              # functions (b has a default)
lst = [1, 2]; lst.append(3); lst[0]; lst[-1]; len(lst); lst[1:3]
d = {"k": "v"}; d["k"]; d.get("x", 0); d.items(); "k" in d
with open("f.txt") as f: lines = f.read().splitlines()   # read a file
try: ... except ValueError as e: print(e)  # handle errors
import os, sys, json, re, socket, hashlib  # handy built-in modules
[x * 2 for x in nums if x > 0]             # list comprehension
"""))
    s.append(H2("Linux"))
    s.append(table([
        ["Command", "Does", "Command", "Does"],
        ["pwd", "where am I", "grep -ri word .", "search inside files"],
        ["ls -la", "list everything", "find / -name x 2&gt;/dev/null", "find files"],
        ["cd dir / cd ..", "move around", "chmod 644 f", "set permissions"],
        ["cat / less f", "read a file", "sudo cmd", "run as admin"],
        ["cp a b / mv a b", "copy / move", "ps aux / kill PID", "processes"],
        ["rm f / rm -r dir", "delete (no undo!)", "ip a / ss -tulpn", "addresses / listening ports"],
        ["mkdir dir", "make a folder", "curl -I url", "fetch HTTP headers"],
        ["man cmd", "the manual", "cmd1 | cmd2", "pipe output along"],
        ["history", "past commands", "cmd &gt; f / &gt;&gt; f", "write / append to file"],
    ], widths=[0.22, 0.2, 0.32, 0.26], mono_cols=(0, 2)))
    s.append(H2("Git"))
    s.append(table([
        ["Command", "Does"],
        ["git clone URL", "copy a repository"],
        ["git status / git diff", "what changed?"],
        ["git add . ; git commit -m \"msg\"", "save a snapshot"],
        ["git push / git pull", "upload / download changes"],
        ["git switch -c new-branch", "start a branch"],
        ["git log --oneline --graph", "history"],
        ["git restore file", "throw away unsaved changes to a file"],
    ], widths=[0.5, 0.5], mono_cols=(0,)))
    s.append(H2("Nmap (authorized targets only)"))
    s.append(table([
        ["Command", "Does"],
        ["nmap 10.10.10.20", "top 1,000 TCP ports"],
        ["nmap -sn 10.10.10.0/24", "which hosts are up (no port scan)"],
        ["nmap -p- 10.10.10.20", "all 65,535 TCP ports"],
        ["nmap -sV -sC 10.10.10.20", "service versions + default scripts"],
        ["nmap -sU --top-ports 50 10.10.10.20", "top 50 UDP ports (slow)"],
        ["nmap -oN out.txt ...", "save results to a file"],
    ], widths=[0.5, 0.5], mono_cols=(0,)))
    s.append(PageBreak())
    return s


GLOSSARY = [
    ("Algorithm", "A step-by-step recipe for solving a problem."),
    ("API", "Application Programming Interface: a way for programs to talk to each other."),
    ("Authentication", "Proving who you are."),
    ("Authorization", "What you're allowed to do once you've proven who you are."),
    ("Blue team", "Defenders who monitor, detect and respond to attacks."),
    ("Brute force", "Trying every possibility until one works."),
    ("Bug bounty", "A program where companies reward people for reporting vulnerabilities."),
    ("CTF", "Capture The Flag: a legal hacking competition of puzzles."),
    ("CVE", "A public ID number for a known vulnerability."),
    ("CVSS", "A 0–10 scoring system for vulnerability severity."),
    ("Encryption", "Scrambling data so only someone with the key can read it."),
    ("Exploit", "Code or a technique that takes advantage of a vulnerability."),
    ("Firewall", "A filter that allows or blocks network traffic based on rules."),
    ("Function", "A named, reusable block of code."),
    ("Hash", "A one-way fingerprint of data."),
    ("IDOR", "Insecure Direct Object Reference: accessing others' data by changing an ID."),
    ("Injection", "Tricking a program into running user input as code."),
    ("IP address", "A device's address on a network."),
    ("Malware", "Malicious software: viruses, ransomware, spyware, etc."),
    ("MFA", "Multi-factor authentication: more than one proof of identity."),
    ("OSINT", "Open-source intelligence: information from public sources."),
    ("OWASP", "A non-profit that publishes free web security guidance, including the Top 10."),
    ("Patch", "A software update that fixes a bug or vulnerability."),
    ("Payload", "The part of an exploit that does the attacker's work."),
    ("Penetration test", "An authorized, simulated attack to find weaknesses."),
    ("Phishing", "Fraudulent messages that trick people into giving up secrets."),
    ("Port", "A numbered endpoint where a network service listens."),
    ("Privilege escalation", "Going from limited access to higher (e.g. admin) access."),
    ("Ransomware", "Malware that encrypts files and demands payment."),
    ("Red team", "Attackers (with permission) who test an organization's defences."),
    ("Repository", "A project folder tracked by Git."),
    ("Salt", "Random data added to a password before hashing."),
    ("Scope", "The exact systems and techniques you're permitted to test."),
    ("Shell", "A command-line interface; also, remote command access to a system."),
    ("SQL", "The language used to query relational databases."),
    ("Variable", "A name that refers to a stored value."),
    ("VM", "Virtual machine: a computer simulated in software."),
    ("Vulnerability", "A weakness that could be exploited."),
    ("XSS", "Cross-site scripting: injecting script into web pages viewed by others."),
    ("Zero-day", "A vulnerability unknown to the vendor, with no fix yet."),
]


def appendix_b():
    s = chapter("Appendix B", "Glossary", APPX)
    rows = [["Term", "Meaning"]] + [[f"<b>{t}</b>", m] for t, m in GLOSSARY]
    s.append(table(rows, widths=[0.25, 0.75]))
    s.append(PageBreak())
    return s


def appendix_c():
    s = chapter("Appendix C", "Free Resources to Keep Learning", APPX)
    s.append(table([
        ["Topic", "Resource", "Where"],
        ["Python", "The official Python tutorial", "docs.python.org/3/tutorial"],
        ["Python", "Automate the Boring Stuff with Python (free online)", "automatetheboringstuff.com"],
        ["Programming", "CS50: Harvard's intro to computer science (free)", "cs50.harvard.edu"],
        ["Web security", "PortSwigger Web Security Academy", "portswigger.net/web-security"],
        ["Web security", "OWASP Top 10 and Cheat Sheet Series", "owasp.org  /  cheatsheetseries.owasp.org"],
        ["Linux", "OverTheWire wargames (start with Bandit)", "overthewire.org"],
        ["Hands-on", "TryHackMe, Hack The Box, picoCTF", "tryhackme.com, hackthebox.com, picoctf.org"],
        ["Vulnerabilities", "CVE list and the NVD database", "cve.org  /  nvd.nist.gov"],
        ["Careers", "NICE Framework: map of cybersecurity roles", "niccs.cisa.gov"],
        ["Tools", "Nmap reference guide", "nmap.org/book"],
    ], widths=[0.17, 0.48, 0.35], mono_cols=(2,)))
    s.append(callout("tip", "Communities help enormously: local OWASP chapters, BSides conferences (cheap, "
                     "beginner-friendly), and the Discord servers of the platforms above. Ask questions; "
                     "everyone was a beginner once."))
    s.append(PageBreak())
    return s


def appendix_d():
    s = chapter("Appendix D", "The Ethical Hacker's Pledge", APPX)
    s.append(P("Print this page, read it, and sign it. Then stick it on your wall.", "lead"))
    s.append(Spacer(1, 6))
    pledges = [
        "I will only test systems I own or have explicit, written permission to test.",
        "I will stay within the agreed scope, techniques and time window.",
        "I will do no more harm than necessary, and stop if I risk damaging anything.",
        "I will protect any data I encounter, keep it confidential, and destroy it when I'm done.",
        "I will report what I find honestly and clearly, to the people who can fix it.",
        "I will never use my skills for revenge, profit at others' expense, extortion or showing off.",
        "I will respect privacy, and remember that every system has people behind it.",
        "I will keep learning, share knowledge responsibly, and help beginners.",
    ]
    s.append(bullets(pledges, numbered=True))
    s.append(Spacer(1, 36))
    sig = Table([["", "", ""], ["Signature", "", "Date"]], colWidths=[TEXT_W * 0.55, TEXT_W * 0.1, TEXT_W * 0.35],
                rowHeights=[30, 16])
    sig.setStyle(TableStyle([
        ("LINEABOVE", (0, 1), (0, 1), 1, C(NAVY)), ("LINEABOVE", (2, 1), (2, 1), 1, C(NAVY)),
        ("FONTNAME", (0, 1), (-1, 1), "Sans"), ("FONTSIZE", (0, 1), (-1, 1), 8.5),
        ("TEXTCOLOR", (0, 1), (-1, 1), C(INK_2)),
    ]))
    s.append(sig)
    s.append(Spacer(1, 30))
    s.append(callout("remember", "Skill without ethics is just crime with extra steps. Skill <i>with</i> ethics "
                     "is a career that protects hospitals, schools, families and businesses. Choose the second."))
    return s


def appendices():
    return appendix_a() + appendix_b() + appendix_c() + appendix_d()
