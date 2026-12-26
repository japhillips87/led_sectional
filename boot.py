# This file is executed on every boot (including wake-boot from deepsleep)
#import esp
#esp.osdebug(None)
#import webrepl
#webrepl.start()

import network

WIFI_NETWORK='WIFI_NETWORK_HERE'
WIFI_PASSWORD='WIFI_PASSWORD_HERE'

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