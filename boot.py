# This file is executed on every boot (including wake-boot from deepsleep)
#import esp
#esp.osdebug(None)
#import webrepl
#webrepl.start()

import network

# Credentials live in wifi_secrets.py (git-ignored); see wifi_secrets.example.py
from wifi_secrets import WIFI_NETWORK, WIFI_PASSWORD

wlan = network.WLAN(network.STA_IF)
wlan.active(True)
wlan.connect(WIFI_NETWORK, WIFI_PASSWORD)

import time
for _ in range(30):  # wait up to ~15s so main.py's first fetch doesn't fail
    if wlan.isconnected():
        break
    time.sleep(0.5)

print()
print("Connected to" if wlan.isconnected() else "NOT connected to", WIFI_NETWORK)