import json
import urequests
import time
import math
import random
from neopixel import *
from machine import Pin
import network

config = json.load(open('config.json'))
metars = {}
data_refreshed_at = None  # None = never fetched / force refetch
map_stale = True
visited = []
map_mode = 'flight_category'
mode_request = None

led_pin = Pin(config['led_data_pin'])
leds = NeoPixel(led_pin, config['num_of_leds'])

# Setup Buttons (active low: pull-up, pressed = 0)
BUTTON_SETTLE_MS = 30     # pin must still be low this long after the edge
BUTTON_LOCKOUT_MS = 250   # ignore further presses on the same button after one is accepted

buttons = {name: Pin(num, Pin.IN, Pin.PULL_UP) for name, num in config['button_pins'].items()}
edge_at = {name: None for name in buttons}      # set by the IRQ, cleared by the main loop
last_accepted = {name: 0 for name in buttons}

def make_handler(name):
    # The IRQ only records *when* the edge happened. All decisions are made in
    # check_inputs(), so noise spikes (LED data line, WiFi bursts, long wires)
    # that are gone by the time we look are ignored.
    def handler(pin):
        edge_at[name] = time.ticks_ms()
    return handler

for _name, _pin in buttons.items():
    _pin.irq(trigger=Pin.IRQ_FALLING, handler=make_handler(_name))

def loop():
    setup()
    while True:
        check_inputs()
        try:
            update_map()
        except Exception as e:
            # Bad data from the API must not kill the whole map
            print("Update error:", e)
        time.sleep_ms(10)

def check_inputs():
    global mode_request
    now = time.ticks_ms()
    for name, pin in buttons.items():
        t = edge_at[name]
        if t is None or time.ticks_diff(now, t) < BUTTON_SETTLE_MS:
            continue
        edge_at[name] = None
        # Real press: still held after the settle time, and not within lockout
        if pin.value() == 0 and time.ticks_diff(now, last_accepted[name]) >= BUTTON_LOCKOUT_MS:
            last_accepted[name] = now
            mode_request = name
    if mode_request:
        set_map_mode(mode_request)
        mode_request = None

def setup():
    set_legend_leds()
    update_legend_mode_leds()

def cleanup():
    for i in range(leds.__len__()):
        set_led(i, config['colors']['off'])
    leds.write()

def expire_data():
    global map_stale, data_refreshed_at
    map_stale = True
    data_refreshed_at = None

def set_legend_leds():
    for index, color in config['legend_leds'].items():
        set_led(config[index], config['colors'][color])
    leds.write()

def set_map_mode(mode):
    global map_mode, map_stale, data_refreshed_at
    # Only refresh if mode actually changes to prevent glitches
    if map_mode != mode:
        print("Switching to mode:", mode)
        map_mode = mode
        map_stale = True
        data_refreshed_at = None
        update_legend_mode_leds()

def update_legend_mode_leds():
    for index in config['legend_mode_leds']:
        possible_index = map_mode + '_mode_led'
        if possible_index == index:
            set_led(config[possible_index], config['colors']['white'])
        else:
            set_led(config[index], config['colors']['off'])
    leds.write()

def set_led(index, color):
    # Safe guard against index errors
    if 0 <= index < config['num_of_leds']:
        leds[index] = [int(config['led_brightness'] * i) for i in color]

def update_map():
    if map_mode == 'flight_category' or map_mode == 'temperature':
        check_metars()
        set_map_from(map_mode)
    elif map_mode == 'visited':
        check_visited()
        set_map_from(map_mode)
    else:
        party()

def set_map_from(mode):
    global map_stale

    if map_stale:
        if mode in ['flight_category', 'temperature']:
            for icao, index in config['icao_leds'].items():
                m = metars.get(icao)
                if not m:
                    set_led(index, config['colors']['white'])
                elif mode == 'flight_category':
                    set_led(index, color_from_category(m.get('flight_category')))
                else:
                    set_led(index, color_from_temp(m.get('temp_c')))

        elif mode == 'visited':
            for icao, index in config['icao_leds'].items():
                if icao in visited:
                    set_led(index, config['colors']['green'])
                else:
                    set_led(index, config['colors']['red'])

        leds.write()
        map_stale = False

wlan = network.WLAN(network.STA_IF)

def fetch_json(url):
    # urequests has no timeout: with WiFi down it can block the whole loop
    # (buttons and party mode included), so never try while offline.
    if not wlan.isconnected():
        print("WiFi down, reconnecting")
        wlan.active(True)
        try:
            wlan.connect()  # reuse the credentials boot.py already set
        except Exception as e:
            print("WiFi reconnect error:", e)
        raise OSError("no WiFi")
    response = urequests.get(url)
    try:
        return response.json()
    finally:
        response.close()

def check_metars():
    global metars, data_refreshed_at, map_stale
    if data_stale():
        # Stamp first so a failure retries after the normal interval, not in a tight loop
        data_refreshed_at = time.ticks_ms()
        try:
            print("Fetching METARs...")
            metars = fetch_json(config['metars_api_url'])
            map_stale = True
        except Exception as e:
            print("METAR Error:", e)

def check_visited():
    global visited, data_refreshed_at, map_stale
    if data_stale():
        data_refreshed_at = time.ticks_ms()
        try:
            print("Fetching Visited...")
            visited = fetch_json(config['visited_api_url'])
            map_stale = True
        except Exception as e:
            print("Visited Error:", e)

def color_from_category(category):
    return config['colors'].get(category, config['colors']['white'])

def color_from_temp(temp):
    if temp == None or temp == '':
        return config['colors']['white']
    try:
        t = float(temp)
    except (ValueError, TypeError):
        return config['colors']['white']
    if t <= config['min_temp']:
        return config['colors']['blue']
    elif t >= config['max_temp']:
        return config['colors']['red']
    else:
        mid_temp = (config['min_temp'] + config['max_temp']) / 2
        try:
            # Added try/except for math safety
            val = float(temp)
            b = math.ceil(max((mid_temp - val) / mid_temp * 255, 0))
            r = math.ceil(max((val - mid_temp) / mid_temp * 255, 0))
            g = 255 - b - r
            return [r, g, b]
        except:
            return config['colors']['white']

def party():
    global data_refreshed_at, map_stale

    # Loop handles speed via data_stale
    if data_stale():
        for index in config['icao_leds'].values():
            set_led(index, random.choice(config['party_colors']))
        leds.write()
        data_refreshed_at = time.ticks_ms()
        map_stale = False

def data_stale():
    # "Is it time to fetch/refresh?" (separate from map_stale = "needs redraw")
    if data_refreshed_at is None:
        return True
    threshold_ms = int(config['refresh_threshold'][map_mode] * 1000)
    return time.ticks_diff(time.ticks_ms(), data_refreshed_at) >= threshold_ms

try:
    loop()
except Exception as e:
    print("Fatal Error:", e)
finally:
    cleanup()