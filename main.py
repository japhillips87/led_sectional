import json
import urequests
import time
import math
import random
from neopixel import *
from machine import Pin

config = json.load(open('config.json'))
metars = {}
data_refreshed_at = 0
map_stale = True
visited = []
map_mode = 'flight_category'
mode_request = None
last_button_press = 0

led_pin = Pin(config['led_data_pin'])
leds = NeoPixel(led_pin, config['num_of_leds'])

# Setup Buttons
flight_category_button = Pin(config['button_pins']['flight_category'], Pin.IN, Pin.PULL_UP)
temperature_button = Pin(config['button_pins']['temperature'], Pin.IN, Pin.PULL_UP)
visited_button = Pin(config['button_pins']['visited'], Pin.IN, Pin.PULL_UP)
party_button = Pin(config['button_pins']['party'], Pin.IN, Pin.PULL_UP)

def button_handler(pin):
    global mode_request, last_button_press

    current_time = time.ticks_ms()
    # 250ms hardware debounce to ignore noise/double clicks
    if time.ticks_diff(current_time, last_button_press) < 250:
        return

    last_button_press = current_time

    if pin == flight_category_button:
        mode_request = 'flight_category'
    elif pin == temperature_button:
        mode_request = 'temperature'
    elif pin == visited_button:
        mode_request = 'visited'
    elif pin == party_button:
        mode_request = 'party'

# Attach interrupts
flight_category_button.irq(trigger=Pin.IRQ_RISING, handler=button_handler)
temperature_button.irq(trigger=Pin.IRQ_RISING, handler=button_handler)
visited_button.irq(trigger=Pin.IRQ_RISING, handler=button_handler)
party_button.irq(trigger=Pin.IRQ_RISING, handler=button_handler)

def loop():
    setup()
    while True:
        check_inputs()
        update_map()

def check_inputs():
    global mode_request
    if mode_request:
        set_map_mode(mode_request)
        mode_request = None

def setup():
    set_legend_leds()
    set_map_mode('flight_category')

def cleanup():
    for i in range(leds.__len__()):
        set_led(i, config['colors']['off'])
    leds.write()

def expire_data():
    global map_stale, data_refreshed_at
    map_stale = True
    data_refreshed_at = 0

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
        data_refreshed_at = 0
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
            for icao in metars:
                if metars[icao]:
                    if mode == 'flight_category':
                        set_led(config['icao_leds'][icao], color_from_category(metars[icao][mode]))
                    else:
                        set_led(config['icao_leds'][icao], color_from_temp(metars[icao]['temp_c']))
                else:
                    continue

            for icao in config['icao_leds'].keys():
                if not icao in metars.keys():
                    set_led(config['icao_leds'][icao], config['colors']['white'])

        elif mode == 'visited':
            for icao, index in config['icao_leds'].items():
                if icao in visited:
                    set_led(index, config['colors']['green'])
                else:
                    set_led(index, config['colors']['red'])

        leds.write()
        map_stale = False

def check_metars():
    global metars, data_refreshed_at, map_stale
    if data_stale():
        try:
            print("Fetching METARs...")
            response = urequests.get(config['metars_api_url'])
            metars = response.json()
            data_refreshed_at = time.ticks_ms()
            map_stale = True
            response.close() # Good practice to close
        except Exception as e:
            print("METAR Error:", e)

def check_visited():
    global visited, data_refreshed_at, map_stale
    if data_stale():
        try:
            print("Fetching Visited...")
            response = urequests.get(config['visited_api_url'])
            visited = response.json()
            data_refreshed_at = time.ticks_ms()
            map_stale = True
            response.close()
        except Exception as e:
            print("Visited Error:", e)

def color_from_category(category):
    return config['colors'].get(category, config['colors']['white'])

def color_from_temp(temp):
    if temp == None or temp == '':
        return config['colors']['white']
    elif float(temp) <= config['min_temp']:
        return config['colors']['blue']
    elif float(temp) >= config['max_temp']:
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
    if map_stale:
        return True

    # Use ticks_diff to handle the timer rollover correctly
    # Convert seconds threshold to milliseconds
    threshold_ms = config['refresh_threshold'][map_mode] * 1000

    if time.ticks_diff(time.ticks_ms(), data_refreshed_at) >= threshold_ms:
        return True
    else:
        return False

try:
    loop()
except Exception as e:
    print("Fatal Error:", e)
finally:
    cleanup()