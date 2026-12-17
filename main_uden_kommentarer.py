import gc
from uthingsboard.client import TBDeviceMqttClient
from machine import Pin, reset, UART, I2C, PWM
from gps_simple import GPS_SIMPLE
from time import ticks_ms, sleep, ticks_diff
from ina219_lib import INA219
from gpio_lcd import GpioLcd
from mpu6050 import MPU6050
from hcsr04 import HCSR04
from dht import DHT11
import network
import secrets
import sys
import socket

lcd = GpioLcd(rs_pin=Pin(27), enable_pin=Pin(25),
              d4_pin=Pin(33), d5_pin=Pin(32), d6_pin=Pin(21), d7_pin=Pin(22),
              num_lines=4, num_columns=20)

haptisk_motor_pin = 14
haptisk_motor = Pin(haptisk_motor_pin, Pin.OUT)

lcd.putstr('test program ')
sleep(5)
lcd.clear()
lcd.putstr('starting')

i2c_port = 0
i2c = I2C(i2c_port)

dht11_pin = 13
dht11 = DHT11(Pin(dht11_pin))

imu = MPU6050(i2c) 

ina219_i2c_addr = 0x40
ina219 = INA219(i2c, ina219_i2c_addr)
ina219.set_calibration_32V_2A()

bremselys_pin = 12
bremselys = Pin(bremselys_pin, Pin.OUT)

buzzer = PWM(Pin(4, Pin.OUT), duty=0)

ultralyd = HCSR04(trigger_pin = 15, echo_pin = 34)



URL = "http://wttr.in/Copenhagen?m&format=%t|%w|%p"

def strip_symbols(string):
    resultat = ""
    for character in string:
        if character in "0123456789.-":
            resultat += character
    return round(float(resultat), 2)

def get_weather():
    gc.collect()
    try:
        req = '''GET /Copenhagen?m&format=%t|%w|%p HTTP/1.1
Host: wttr.in
User-Agent: curl/8.21.0
Accept: */*
Content-Length: 12
Content-Type: application/x-www-form-urlencoded

'''
        
        addr_info = socket.getaddrinfo('wttr.in', 80)
        addr = addr_info[0][-1]

        s = socket.socket()
        
        s.connect(addr)
        req_text = req.replace('\n','\r\n')
        s.send(req_text.encode('utf-8'))
        data = b''
        while True:
            newdata = s.recv(1024)
            data += newdata
            if not newdata:
                break
        s.close()
        tekst = data.decode('utf-8').split('\n')[-1]
        temperatur, wind, rain = tekst.strip().split("|")
        return {
            "temperatur": strip_symbols(temperatur),
            "wind_speed": strip_symbols(wind) / (3600/1000),
            "rain": strip_symbols(rain),
        }
    except Exception as e:
        lcd.putstr(f"Vejrfejl: {e}")
        return {}
    finally:
        gc.collect()

def cykel_besked(w):
    temp = w.get("temperatur", 10.0)
    vind = w.get("wind_speed", 0.0)
    regn = w.get("rain", 0.0)
    if vind >= 10:
        vejr_msg = f"Farligt at cykle: vind {vind:.1f} m/s"
    elif temp <= 0.5 and regn > 0:
        vejr_msg = f"Glat foere-risiko: {temp:.1f} C og nedboer ({regn:.1f} mm)."
    else:
        vejr_msg = f"Fine cykel-forhold: {temp:.1f} C og vind {vind:.1f} m/s."
    return vejr_msg



def get_average_voltage():
    battery_measure = []
    for i in range(128):
        battery_measure.append(ina219.get_bus_voltage())
    avg_voltage = sum(battery_measure) / len(battery_measure)
    return avg_voltage

def get_battery_percentage(voltage):
    percentage = ((voltage - 3.0 + 0.3) / 1.2) * 100
    return round(max(0, min(100, percentage)), 1)


def vibration_efter_afstand(afstand):
    if afstand > 80 or afstand == 0.0:
        haptisk_motor.off()
    elif afstand > 40:
        haptisk_motor.value((ticks_ms() // 50) % 2)
    else:
        haptisk_motor.on()


gps_port = 2
gps_speed = 9600
uart = UART(gps_port, gps_speed)
gps = GPS_SIMPLE(uart)
def get_lat_lon():
    lat = lon = None
    if gps.receive_nmea_data():
        if gps.get_latitude() != -999.0 and gps.get_longitude() != -999.0 and gps.get_validity() == "A":
            lat = str(gps.get_latitude())
            lon = str(gps.get_longitude())
            return lat, lon
        else:
            return False
    else:
        return False

sleep(5)
lcd.clear()
gc.collect()
vejr_data = get_weather()
lcd.putstr(f'1: {cykel_besked(vejr_data)}')
sleep(10)
gc.collect()
lcd.clear()


client = TBDeviceMqttClient(secrets.SERVER_IP_ADDRESS, access_token = secrets.ACCESS_TOKEN)

gps_interval_ms = 10000
blink_ms       = 250
move_threshold = 5000 
still_time_ms = 180000
stilstand_start = ticks_ms()


alarm_active = False
alarm_triggered = False
last_acc = None
last_gps_send = 0
last_blink = 0
blink_state = False
stilstand_last_acc = None 

def alarm_outputs(state):
    bremselys.value(state)
    buzzer.duty(512 if state else 0)

def alarm_on():
    global alarm_active, alarm_triggered, last_acc
    alarm_active = True
    alarm_triggered = False
    last_acc = None
    alarm_outputs(0)
    client.send_telemetry({"alarm_active": True, "alarm_triggered": False})

def alarm_off():
    global alarm_active, alarm_triggered, last_acc, stilstand_start
    alarm_active = False
    alarm_triggered = False
    last_acc = None
    alarm_outputs(0)
    stilstand_start = ticks_ms()
    client.send_telemetry({"alarm_active": False, "alarm_triggered": False})

def alarm_update(imu_data):
    global alarm_triggered, last_acc, last_gps_send, last_blink, blink_state
    if alarm_active:
        now = ticks_ms()
        acc = (imu_data["acceleration x"],
           imu_data["acceleration y"],
           imu_data["acceleration z"])

        if not alarm_triggered and last_acc is not None:
            acc_forskel_absolut = 0
            for i in range(3):
                acc_forskel_absolut += abs(acc[i] - last_acc[i])
            if acc_forskel_absolut > move_threshold:
                alarm_triggered = True
                last_gps_send = now - gps_interval_ms
                client.send_telemetry({"alarm_active": True,
                                   "alarm_triggered": True,
                                   "alarm_message": "Cyklen er i bevægelse!"})
        last_acc = acc

        if alarm_triggered:
            if ticks_diff(now, last_blink) >= blink_ms:
                last_blink = now
                blink_state = not blink_state
                alarm_outputs(blink_state)
            if ticks_diff(now, last_gps_send) >= gps_interval_ms:
                last_gps_send = now
                pos = get_lat_lon()
                if pos:
                    client.send_telemetry({"latitude": pos[0], "longitude": pos[1]})

def tjek_stilstand(imu_data):
    global stilstand_start, stilstand_last_acc
    if alarm_active:
        return
    
    acc = (imu_data["acceleration x"],
           imu_data["acceleration y"],
           imu_data["acceleration z"])
    if stilstand_last_acc is not None:
        acc_forskel_absolut = 0
        for i in range(3):
            acc_forskel_absolut += abs(acc[i] - stilstand_last_acc[i])
        if acc_forskel_absolut > move_threshold:
            stilstand_start = ticks_ms()
    stilstand_last_acc = acc

    if ticks_diff(ticks_ms(), stilstand_start) >= still_time_ms:
        alarm_on()
    
def handler(req_id, method, params):
    try:
        if method == "toggle_alarm":
            if params == True:
                alarm_on()
            else:
                alarm_off()  
    except TypeError as e:
        lcd.putstr(f"serverfejl: {e}")


lcd.putstr('trying to connect...')
gc.collect()
client.connect()
lcd.putstr('connected')
sleep(1)
lcd.clear()
client.set_server_side_rpc_request_handler(handler)
#######################
nonblocking_delay = 50
start_time = ticks_ms()

while True:
    try:
        client.check_msg()
        imu_data = imu.get_values()
        alarm_update(imu_data)
        tjek_stilstand(imu_data)
        if gc.mem_free() < 2000:
            gc.collect()
        if ticks_ms() - start_time > nonblocking_delay:
            start_time = ticks_ms()
            battery_voltage = get_average_voltage() 
            battery_percentage = get_battery_percentage(battery_voltage)
            distance = ultralyd.distance_cm()
            vibration_efter_afstand(distance)
            
            if not alarm_triggered:
                if imu_data["acceleration y"] <= -6000:
                    bremselys.on()
                else:
                    bremselys.off()
            dht11.measure()
            temp = dht11.temperature()
            dht11_data = {"temperature": temp}
            lcd.clear()
            lcd.move_to(0, 0)
            lcd.putstr(f"T:{dht11_data['temperature']}C B:{battery_percentage}% {ina219.get_current():.2f}mA")
            telemetry = {"acceleration_x": imu_data["acceleration x"],
                         "acceleration_y": imu_data["acceleration y"],
                         "acceleration_z": imu_data["acceleration z"],
                     
                         "temperature": dht11_data["temperature"],
                     
                         "battery_voltage": battery_voltage,
                         "battery_percentage": battery_percentage,
                    
                         "gyroscope_x": imu_data["gyroscope x"],
                         "gyroscope_y": imu_data["gyroscope y"],
                         "gyroscope_z": imu_data["gyroscope z"],
                         }        

            lat_lon = get_lat_lon()
            if lat_lon:
                telemetry["latitude"] = lat_lon[0]
                telemetry["longitude"] = lat_lon[1]
                telemetry["speed km/t"] = gps.get_speed(1)
                telemetry["compas course"] = gps.get_course()
                lcd.move_to(0, 1)
                lcd.putstr(f"lat:{lat_lon[0]} ")
                lcd.putstr(f"lon:{lat_lon[1]} ")
                lcd.putstr(f"{gps.get_speed(1)} km/H")
            retning = gps.get_course()
            lcd.move_to(0, 3)
            lcd.putstr(f"Retn: {retning:.1f} dist: {distance}") 

            client.send_telemetry(telemetry)
    except Exception as e:
        sleep(1)
        lcd.putstr(f'fejl: {e}')
