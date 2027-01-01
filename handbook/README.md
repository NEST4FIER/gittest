# The Coding & Ethical Hacking Handbook

A plain-English, printable guide for total beginners: from your first line of Python to your first *legal* hack.

**Read it:** [`Coding-and-Ethical-Hacking-Handbook.pdf`](Coding-and-Ethical-Hacking-Handbook.pdf) (65 pages, US Letter, prints well in black and white).

## What's inside

| Part | Chapters |
|------|----------|
| Start Here | How the book works, the icons, the golden rule |
| I. Thinking Like a Coder | 1 What is code · 2 Setup · 3 Python basics · 4 Organizing data · 5 Debugging · 6 Git & GitHub · 7 How the web works · 8 Databases & SQL |
| II. Becoming an Ethical Hacker | 9 Ethics & law · 10 Security fundamentals · 11 Networking · 12 Linux · 13 The hacking process · 14 Web vulnerabilities (OWASP Top 10:2025) · 15 Passwords, hashing & crypto · 16 Social engineering · 17 Tools · 18 Build a lab · 19 Reports & disclosure · 20 Career roadmap |
| Appendices | A Cheat sheets · B Glossary · C Free resources · D The Ethical Hacker's Pledge (sign it!) |

Includes 30+ vector diagrams (flowcharts, network layers, the TCP handshake, an isolated lab setup and more), data charts (password-cracking times, CVSS severity scale, a 12-week Gantt plan) and 40+ tables.

## Companion: Hacking on a Raspberry Pi

Ready for hands-on practice? [`pi/`](pi/) has a 35-page printable project book: set up and harden a Raspberry Pi, then scan your own network, run Pi-hole, sniff traffic, attack a practice web shop, build a honeypot and wire up an alarm light.

## Rebuild the PDF

```bash
pip install reportlab
python3 handbook/src/build.py
```

Sources are in `handbook/src/`: `engine.py` (styles and layout), `diagrams.py` and `charts.py` (all figures), and the content in `part1_coding.py`, `part2_hacking.py` and `appendices.py`.

> Educational content. Only test systems you own or have written permission to test.
