from uthingsboard.client import TBDeviceMqttClient
from machine import Pin, reset, UART, I2C
from gps_simple import GPS_SIMPLE
from time import ticks_ms, sleep
from ina219_lib import INA219
from neopixel import NeoPixel
from gpio_lcd import GpioLcd
from mpu6050 import MPU6050
from hcsr04 import HCSR04
from dht import DHT11
import requests
import network
import secrets
import sys
import gc

dht11_pin = 13
dht11 = DHT11(Pin(dht11_pin))

lcd = GpioLcd(rs_pin=Pin(27), enable_pin=Pin(25),
              d4_pin=Pin(33), d5_pin=Pin(32), d6_pin=Pin(21), d7_pin=Pin(22),
              num_lines=4, num_columns=20)
lcd.putstr('test program ')
sleep(5)
lcd.putstr('starting')
i2c_port = 0  # The I2C port number, and thus pins[cite: 2]
i2c = I2C(i2c_port)

imu = MPU6050(i2c)

ina219_i2c_addr = 0x40  # The INA219 I2C address[cite: 2]
ina219 = INA219(i2c, ina219_i2c_addr)
ina219.set_calibration_16V_400mA()

def get_average_voltage():
    battery_measure = []
    for i in range(5):
        battery_measure.append(ina219.get_bus_voltage())
    avg_voltage = sum(battery_measure) / len(battery_measure)
    return avg_voltage

def get_battery_percentage(voltage):
    percentage = ((voltage - 3.0) / 1.2) * 100
    return round(max(0, min(100, percentage)), 1) #round funktionen returnere en float til nærmeste angivet decimal altså round(number, digits), hvor round(percentage, 1)

bremselys_pin = 12
bremselys = Pin(bremselys_pin, Pin.OUT)

haptisk_motor_pin = 14
haptisk_motor = Pin(haptisk_motor_pin, Pin.OUT)

ultralyd = HCSR04(trigger_pin = 15, echo_pin = 34)
sleep(3)
lcd.clear()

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

# the handler callback that gets called when there is a RPC request from the server
def handler(req_id, method, params):
    """handler callback to recieve RPC from server """
     # handler signature is callback(req_id, method, params)
    print(f'Response {req_id}: {method}, params {params}')
    print(params, "params type:", type(params))
    try:
        # check if the method is "toggle_led1" (needs to be configured on thingsboard dashboard)
        if method == "toggle_led1":
            # check if the value is is "led1 on"
            if params == True:
                print("led1 on")
            else:
                print("led1 off")
        # check if command is send from RPC remote shell widget   
        if method == "sendCommand":
            print(params.get("command"))

    except TypeError as e:
        print(e)

# Make client object to connect to thingsboard
client = TBDeviceMqttClient(secrets.SERVER_IP_ADDRESS, access_token = secrets.ACCESS_TOKEN)
print('trying to connect...')
lcd.putstr('trying to connect...')
client.connect() # Connecting to ThingsBoard
print("connected to thingsboard, starting to send and receive data")
#callback to get server RPC requests
client.set_server_side_rpc_request_handler(handler)
lcd.putstr('connected')
sleep(1)
lcd.clear()

while True:
    try:
        print(f"free memory: {gc.mem_free()}") # monitor memory left
        
        if gc.mem_free() < 2000:          # free memory if below 2000 bytes left
            print("Garbage collected!")
            gc.collect()                  # free memory
            
        battery_voltage = get_average_voltage() #ina219 læser batteriets voltage
        battery_percentage = get_battery_percentage(battery_voltage)
        print("batteri spænding:", battery_voltage)
        print("batteri procent:", battery_percentage)
        
        #Measures temperature via the dht11 sensor
        dht11.measure()
        temp = dht11.temperature()
        dht11_data = {"temperature": dht11.temperature()}
        print('Temperatur: %3d °C' % temp)

        lcd.clear()
        lcd.move_to(0, 0)
        lcd.putstr(f"T:{dht11_data['temperature']}C B:{battery_percentage}%")
      
        imu_data = imu.get_values()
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
        print("Acceleration X:", imu_data["acceleration x"])
        print("Acceleration Y:", imu_data["acceleration y"])
        print("Acceleration Z:", imu_data["acceleration z"])
        
        lcd.move_to(0, 1)
        lcd.putstr(f"X:{imu_data['acceleration x']:.2f} ")
        lcd.putstr(f"Y:{imu_data['acceleration y']:.2f} ")
        lcd.putstr(f"Z:{imu_data['acceleration z']:.2f} ")
        
        lat_lon = get_lat_lon()
        # Only sending GPS data if there is valid latitude and longitude 
        print(lat_lon)
        if lat_lon:
            telemetry["latitude"] = lat_lon[0]
            telemetry["longitude"] = lat_lon[1]
            telemetry["speed km/t"] = gps.get_speed(1)
            telemetry["compas course"] = gps.get_course()
            
            print(f"Latitude: {lat_lon[0]}")
            print(f"Longitude: {lat_lon[1]}")
            print(f"Speed: {gps.get_speed(1)} km/t")
            print(f"Course: {gps.get_course()}")
        retning = gps.get_course()
        lcd.move_to(0, 3)
        lcd.putstr(f"Retn: {retning:.1f}") 
        
        
        distance = ultralyd.distance_cm()
        print(f'{distance} cm')
        current = ina219.get_current()  # Get the current value
        print(str(current) + " mA")
        bremselys.on()
        haptisk_motor.on()
        sleep(1)
        bremselys.off()
        haptisk_motor.off()
        sleep(1)
        lcd.clear()
      
        client.send_telemetry(telemetry) #Sending telemetry

         # Checking for incoming subscriptions or RPC call requests (non-blocking)
        client.check_msg()
        sleep(1)                          # send telemetry once every second
    except Exception as e:
        print(e)
        sleep(1)
        lcd.putstr(f'fejl: {e}')
        print("Disconnected!")
        client.disconnect()               # Disconnecting from ThingsBoard
        sys.exit()                        # Stop program
