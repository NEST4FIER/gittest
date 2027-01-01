"""Blink an LED on GPIO17 (physical pin 11) to prove your wiring works.

Run on the Pi:  python3 led_test.py      (Ctrl+C to stop)
"""
from time import sleep

from gpiozero import LED

led = LED(17)          # GPIO17 = physical pin 11
print("Blinking GPIO17. Press Ctrl+C to stop.")
try:
    while True:
        led.on()
        sleep(0.5)
        led.off()
        sleep(0.5)
except KeyboardInterrupt:
    led.off()
    print("\nBye!")
