#import requests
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
##################################################################### opsætning af Pin objekter
lcd = GpioLcd(rs_pin=Pin(27), enable_pin=Pin(25),
              d4_pin=Pin(33), d5_pin=Pin(32), d6_pin=Pin(21), d7_pin=Pin(22),
              num_lines=4, num_columns=20)

haptisk_motor_pin = 14
haptisk_motor = Pin(haptisk_motor_pin, Pin.OUT)

lcd.putstr('test program ')
sleep(5)
lcd.clear()
lcd.putstr('starting')

i2c_port = 0  # The I2C port number, and thus pins
i2c = I2C(i2c_port)

dht11_pin = 13
dht11 = DHT11(Pin(dht11_pin))

imu = MPU6050(i2c) 

ina219_i2c_addr = 0x40  # The INA219 I2C address
ina219 = INA219(i2c, ina219_i2c_addr)
ina219.set_calibration_32V_2A()

bremselys_pin = 12
bremselys = Pin(bremselys_pin, Pin.OUT)

buzzer = PWM(Pin(4, Pin.OUT), duty=0)

ultralyd = HCSR04(trigger_pin = 15, echo_pin = 34)
###################################################################################### API setup
URL = "http://wttr.in/Copenhagen?m&format=%t|%w|%p"

def strip_symbols(string):
    # Behold kun cifre, punktum og minus: "+6°C" -> 6.0, "↑18km/h" -> 18.0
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
        print('[+] Connected to WiFi', wlan.ifconfig())
        addr_info = socket.getaddrinfo('wttr.in', 80)
        addr = addr_info[0][-1]

        s = socket.socket()
        print('[+] Connecting to',addr)
        s.connect(addr)
        req_text = req.replace('\n','\r\n')
        s.send(req_text.encode('utf-8'))
        print('[+] Request send. Waiting for data')
        data = b''
        while True:
            newdata = s.recv(1024)
            print(newdata, end='')
            data += newdata # Adjust buffer size as needed
            if not newdata:
                break
        print(data.decode('utf-8'), end="")
        s.close()
        tekst = data.decode('utf-8').split('\n')[-1]
        temperatur, wind, rain = tekst.strip().split("|")
        return {
            "temperatur": strip_symbols(temperatur),
            "wind_speed": strip_symbols(wind) / (3600/1000),   # km/h -> m/s
            "rain": strip_symbols(rain),      # mm
        }
    except Exception as e:
        print("Vejrfejl:", e)
        return {}
    finally:
        gc.collect()

def cykel_besked(w):
    temp = w.get("temperatur", 10.0) #temp, bliver sat til 10 hvis data ikke kan hentes
    vind = w.get("wind_speed", 0.0) #vind, bliver sat til 0 hvis data ikke kan hentes
    regn = w.get("rain", 0.0) #regn, bliver sat tl 0 hvis data ikke kan hentes
    if vind >= 10: #dmi vurdere vindstod over 14m/s og vind over 10 kan være farlige forhold at cykle i
        vejr_msg = f"Farligt at cykle: vind {vind:.1f} m/s"
    elif temp <= 0.5 and regn > 0:
        vejr_msg = f"Glat foere-risiko: {temp:.1f} C og nedboer ({regn:.1f} mm)."
    else:
        vejr_msg = f"Fine cykel-forhold: {temp:.1f} C og vind {vind:.1f} m/s."
    return vejr_msg


#####################################################################################
def get_average_voltage():
    battery_measure = []
    for i in range(128):
        battery_measure.append(ina219.get_bus_voltage())
    avg_voltage = sum(battery_measure) / len(battery_measure)
    return avg_voltage

def get_battery_percentage(voltage):
    percentage = ((voltage - 3.0 + 0.3) / 1.2) * 100
    return round(max(0, min(100, percentage)), 1) #round funktionen returnere en float til nærmeste angivet decimal altså round(number, digits), hvor round(percentage, 1)


#############################################3
def vibration_efter_afstand(afstand):
    if afstand > 80 or afstand == 0.0:
        haptisk_motor.off()                            # langt væk: slukket
    elif afstand > 40:
        haptisk_motor.value((ticks_ms() // 50) % 2)   #medium afstand: puls   (// 100 gør så hver 100ms bliver der talt en op aka 100=1 200=2 300=3) (%2 laver tænd/slukket så 1=1 2=0 3=1 osv)
    else:
        haptisk_motor.on()                             # tæt på: konstant

#######################################################
# KONFIGURATION AF GPS
gps_port = 2                               # ESP32 UART port, Educaboard ESP32 default UART port
gps_speed = 9600                           # UART speed, defauls u-blox speed
uart = UART(gps_port, gps_speed)           # UART object creation
gps = GPS_SIMPLE(uart)                     # GPS object creation
def get_lat_lon():
    lat = lon = None                       # create lat and lon variable with None as default value
    if gps.receive_nmea_data():            # check if data is recieved
                                           # check if the data is valid
        if gps.get_latitude() != -999.0 and gps.get_longitude() != -999.0 and gps.get_validity() == "A":
            lat = str(gps.get_latitude())  # store latitude in lat variable
            lon = str(gps.get_longitude()) # stor longitude in lon variable
            return lat, lon                # multiple return values, needs unpacking or it will be tuple format
        else:                              # if latitude and longitude are invalid
            print(f"GPS data to server not valid:\nlatitude: {lat}\nlongtitude: {lon}")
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

# Make client object to connect to thingsboard
client = TBDeviceMqttClient(secrets.SERVER_IP_ADDRESS, access_token = secrets.ACCESS_TOKEN)

# ---------------- ALARM ----------------
gps_interval_ms = 10000  # position sendes hvert 10. sekund efter udløsning
blink_ms       = 250      # blink/bip-hastighed
move_threshold = 5000      # følsomhed  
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
    print("Alarm aktiveret")

def alarm_off():
    global alarm_active, alarm_triggered, last_acc, stilstand_start
    alarm_active = False
    alarm_triggered = False
    last_acc = None
    alarm_outputs(0)
    stilstand_start = ticks_ms()
    client.send_telemetry({"alarm_active": False, "alarm_triggered": False})
    print("Alarm deaktiveret")

def alarm_update(imu_data):
    """Kaldes hurtigt i hovedloopet."""
    global alarm_triggered, last_acc, last_gps_send, last_blink, blink_state
    if alarm_active:
        now = ticks_ms()
        acc = (imu_data["acceleration x"],
           imu_data["acceleration y"],
           imu_data["acceleration z"])

    # Bevægelsesdetektering: ændring i acceleration siden sidste måling
        if not alarm_triggered and last_acc is not None:
            acc_forskel_absolut = 0
            for i in range(3):
                acc_forskel_absolut += abs(acc[i] - last_acc[i])
            if acc_forskel_absolut > move_threshold:
                alarm_triggered = True
                last_gps_send = now - gps_interval_ms   # send position med det samme
                client.send_telemetry({"alarm_active": True,
                                   "alarm_triggered": True,
                                   "alarm_message": "Cyklen er i bevaegelse!"})
                print("ALARM UDLOEST!")
        last_acc = acc

        if alarm_triggered:
            # blink lys + buzzer uden sleep
            if ticks_diff(now, last_blink) >= blink_ms:
                last_blink = now
                blink_state = not blink_state
                alarm_outputs(blink_state)
            # position hvert 10. sekund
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

    # Har cyklen stået stille længe nok? Så tænd alarmen
    if ticks_diff(ticks_ms(), stilstand_start) >= still_time_ms:
        print("Cyklen har staaet stille i 3 min - alarm taendes")
        alarm_on()
    
# the handler callback that gets called when there is a RPC request from the server
def handler(req_id, method, params):
    """handler callback to recieve RPC from server """
     # handler signature is callback(req_id, method, params)
    print(f'Response {req_id}: {method}, params {params}')
    print(params, "params type:", type(params))
    try:
        # check if the method is "toggle_led1" (needs to be configured on thingsboard dashboard)
        if method == "toggle_alarm":
            # check if the value is is "led1 on"
            if params == True:
                alarm_on()
            else:
                alarm_off()
        # check if command is send from RPC remote shell widget   
        if method == "sendCommand":
            print(params.get("command"))

    except TypeError as e:
        print(e)

lcd.putstr('trying to connect...')
gc.collect()
client.connect() # Connecting to ThingsBoard
lcd.putstr('connected')
sleep(1)
lcd.clear()
client.set_server_side_rpc_request_handler(handler)
#######################
nonblocking_delay = 50
start_time = ticks_ms()

while True:
    try:
        client.check_msg()                    # modtager toggle_alarm fra ThingsBoard
        imu_data = imu.get_values()
        alarm_update(imu_data)                # din eksisterende alarm
        tjek_stilstand(imu_data)              # den nye
        if gc.mem_free() < 2000:          # free memory if below 2000 bytes left
            print("Garbage collected!")
            gc.collect()                  # free memory
        if ticks_ms() - start_time > nonblocking_delay:
            battery_voltage = get_average_voltage() #ina219 læser batteriets voltage
            battery_percentage = get_battery_percentage(battery_voltage)
            distance = ultralyd.distance_cm()
            vibration_efter_afstand(distance)
            
            if not alarm_triggered:
                if imu_data["acceleration y"] <= -6000 or imu_data["acceleration y"] >= 6000:
                    bremselys.on()
                else:
                    bremselys.off()
        
            #print("batteri spænding:", battery_voltage)
            #print("batteri procent:", battery_percentage)
        
            #Measures temperature via the dht11 sensor
            dht11.measure()
            temp = dht11.temperature()
            dht11_data = {"temperature": temp}
            #print('Temperatur: %3d °C' % temp)

            lcd.clear()
            lcd.move_to(0, 0)
            lcd.putstr(f"T:{dht11_data['temperature']}C B:{battery_percentage}% {ina219.get_current():.2f}mA")
      

            # store telemetry in dictionary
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
            # Only sending GPS data if there is valid latitude and longitude 
            #print(lat_lon)
            if lat_lon:
                telemetry["latitude"] = lat_lon[0]
                telemetry["longitude"] = lat_lon[1]
                telemetry["speed km/t"] = gps.get_speed(1)
                telemetry["compas course"] = gps.get_course()
                lcd.move_to(0, 1)
                lcd.putstr(f"lat:{lat_lon[0]} ")
                lcd.putstr(f"lon:{lat_lon[1]} ")
                lcd.putstr(f"{gps.get_speed(1)} km/H")#find den rigtige
            retning = gps.get_course()
            lcd.move_to(0, 3)
            lcd.putstr(f"Retn: {retning:.1f} dist: {distance}") 

            client.send_telemetry(telemetry) #Sending telemetry
            start_time = ticks_ms()
    except Exception as e:
        print(e)
        sleep(1)
        lcd.putstr(f'fejl: {e}')
