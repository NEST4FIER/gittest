# Hacking on a Raspberry Pi

A printable, hands-on companion to *The Coding & Ethical Hacking Handbook*: build a home security lab on a Raspberry Pi, one small project at a time.

**Read it:** [`Hacking-on-a-Raspberry-Pi.pdf`](Hacking-on-a-Raspberry-Pi.pdf) (35 pages, US Letter).

## What's inside

| Part | Chapters |
|------|----------|
| Start Here | The road map and the golden rule |
| A. Set up your Pi lab | 1 Meet the Pi (models, 2026 prices, shopping list) · 2 Headless setup · 3 Lock it down (SSH keys, ufw, fail2ban) |
| B. Seven projects | 1 Who's on my network? · 2 Pi-hole · 3 Watch the wire (tcpdump/tshark) · 4 Juice Shop target in Docker · 5 Build a honeypot · 6 Alarm light (GPIO) · 7 Check your own Wi-Fi |
| Appendices | A Four-week plan + cheat sheet · B Troubleshooting |

## The scripts

The book prints these files from [`code/`](code/). Each one was tested before it went in the book:

- `whos_home.py` runs an nmap ping sweep and flags devices it hasn't seen before.
- `honeypot.py` is a fake SSH service on port 2222 that logs every knock and blinks an LED on GPIO17.
- `led_test.py` blinks the LED so you can check your wiring.

## Rebuild the PDF

```bash
pip install reportlab
python3 handbook/pi/src/build_pi.py
```

It reuses the main handbook's layout engine in `handbook/src/`.

> Only test equipment and networks you own, or have written permission to test.
