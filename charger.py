from time import ticks_ms, sleep
from machine import Pin
from neopixel import NeoPixel
from gpio_lcd import GpioLcd
import requests
import gc

relay_pin = 12

lcd = GpioLcd(rs_pin=Pin(27), enable_pin=Pin(25),
              d4_pin=Pin(33), d5_pin=Pin(32), d6_pin=Pin(21), d7_pin=Pin(22),
              num_lines=4, num_columns=20)

relay = Pin(relay_pin, Pin.OUT)

api_check_tid = 5000
start_time = ticks_ms()

lcd_update_tid = 5000
lcd_start_time = ticks_ms()

def get_co2():
    response = requests.get(
        url = 'https://api.energidataservice.dk/dataset/CO2Emis?limit=5')
    data = response.json()
    if response.status_code == 200:
        return int(data["records"][1]["CO2Emission"])
    else:
        return None
    
def get_elpris():
    response = requests.get(
        url = 'https://api.energidataservice.dk/dataset/DayAheadPrices?limit=5')
    data = response.json()
    if response.status_code == 200:
        return data["records"][2]["DayAheadPriceDKK"] / 1000
    else:
        return None 

co2 = None
elpris = None

while co2 is None or elpris is None:
        co2 = get_co2()
        elpris = get_elpris()
    except Exception as error:
        print('API-fejl:', error)
        gc.collect()
    sleep(2)
 
while True:
    if ticks_ms() - start_time >= api_check_tid:
        start_time = ticks_ms()
        try:
            ny_co2 = get_co2()
            ny_elpris = get_elpris()
            if ny_co2 is not None:
                co2 = ny_co2
            if ny_elpris is not None:
                elpris = ny_elpris
        except Exception as error: 
            print('API-fejl:', error)
            gc.collect()
            sleep(1)
    if co2 <= 50 and elpris <= 2.5:
        status = True
    else:
        status = False
    if ticks_ms() - lcd_start_time >= lcd_update_tid:
        lcd_start_time = ticks_ms()
        if status: 
            lcd.clear()
            lcd.move_to(0, 0)
            lcd.putstr(f'CO2: {co2} pr. g/kWh.')
            lcd.move_to(0, 1)
            lcd.putstr(f'Elpris {elpris:.2f} kr.')
            lcd.move_to(0, 2)
            lcd.putstr('Green energi present')
            print(f'CO2: {co2} pr. g/kWh, elpris {elpris:.2f} kr. Der er grøn energi!')
            relay.value(1) #relæ tændt
        else: 
            lcd.clear()
            lcd.move_to(0, 0)
            lcd.putstr(f'CO2: {co2} pr. g/kWh.')
            lcd.move_to(0, 1)
            lcd.putstr(f'Elpris {elpris:.2f} kr.')
            lcd.move_to(0, 2)
            lcd.putstr('No green energi...')
            print(f'CO2: {co2} pr. g/kWh, elpris {elpris:.2f} kr. Der er ikke grøn energi...')
            relay.value(0)  
    sleep(0.1)
