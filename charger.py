from time import ticks_ms, sleep #importere tidfunktioner, der skal styre tiden og får progrmmet til at holde pause
from machine import Pin #giver adgang til pins på Educaboardet gennem ESP32, så LED, relæ og LCD-display kan styres gennem koden
from neopixel import NeoPixel #gør det muligt at styreNeoPixel-LED'erne
from gpio_lcd import GpioLcd #gør det muligt at styre LCD-displayet
import requests #gør det muligt at sende HTTP-forespørgelser til en API
import gc #gør at man kan hente garbage collect, som frigiver ubrugt hukommelse

#######################################################
# KONFIGURATION
# Neopixel LED4 og LED5
np = 2 # antal af pixels som deler GPIO 26 med LED1, LED4 og LED5, vi styrer LED4 på indeks[0]
pin_no = 26 # pin tilsluttet to LED4 og LED5, 

# Relæ, sat og tilkoblet på GPIO 12
relay_pin = 12

#######################################################
# OBJEKTER
# LCD objekt
lcd = GpioLcd(rs_pin=Pin(27), enable_pin=Pin(25),
              d4_pin=Pin(33), d5_pin=Pin(32), d6_pin=Pin(21), d7_pin=Pin(22),
              num_lines=4, num_columns=20)

# Neopixel objekt
neop = NeoPixel(Pin(pin_no, Pin.OUT), np) # gør at pin_no = 26 laver et output på numre af pixels

# Relæ objekt
relay = Pin(relay_pin, Pin.OUT) #programmet sender signal til relæet, for at tænde eller slukke det

# Tid til API og LCD, (nonblocking tidsstyring)
api_check_tid = 5000 #hver femte sekund
start_time = ticks_ms() #gemmer aktuelle tidspunkt

lcd_update_tid = 5000
lcd_start_time = ticks_ms()
#bruges til at kontrollere, hvor lang tid der er gået uden at programmet holder pause.
#######################################################
# FUNKTIONER

# Hent CO2-data fra API
def get_co2(): #funktion til at hente CO2 data
    response = requests.get(
        url = 'https://api.energidataservice.dk/dataset/CO2Emis?limit=5') #henter co2-data fra Api gennem en HTTP get-forespørgsel
        #limit fem er, så vi kun får data fra fem data, så API'et ikke får en tons masse data og belaster programmet.
    data = response.json() #laver svar om til json data, så python kan arbejde med det
    
    if response.status_code == 200: #kontrollere om API-forespørgelsen lykkes, 200 er for gennemført data
        #hvis svaret ikke er 200 går programmet videre til else
        return int(data["records"][1]["CO2Emission"]) #returnere CO2 i g/kWh fra PriceArea DK2 (Sjælland) fra API'et
        #"records" på index 1 viser data over "CO2Emission" i DK2 Sjælland hvert femte minut
    else:
        return None #returnere ugyldig værdi ved anden status kode end 200
    
# Hent elpris fra API
def get_elpris(): #funktion til at hente elpris data, fungerer ligesom get_CO2, men bare med elpris
    response = requests.get(
        url = 'https://api.energidataservice.dk/dataset/DayAheadPrices?limit=5')
    data = response.json()
    
    if response.status_code == 200:
        return data["records"][2]["DayAheadPriceDKK"] / 1000 #returnere elpris i DKK per MWh og dividere med 1000 for at få DKK per kWh 
    else:
        return None 

################################################
# HENT DATA VED OPSTART
#co2 og elpris sættes til None, fordi programmet endnu ikke har hentet data.
co2 = None
elpris = None

#prøver at hente co2 og elpris data indtil status_code == 200
while co2 is None or elpris is None: # Laves for at begge værdier skal være hentet, før programmet fortsætter
    try: #forsøger at hente begge værdier 
        co2 = get_co2() #henter co2 værdi og gemmer dem i co2 variaben
        elpris = get_elpris() #henter elpris værdi og gemmer i elpris variablen
    except Exception as error: #hvis der opstår en fejl, håndterer programmet den her
        print('API-fejl:', error)
        gc.collect()

    sleep(2)

#######################################################
#PROGRAM    
while True: #kører programmet i et loop indtil det stoppes. Nødvendigt for at kontrollere energidata
    # OPDATER API HVERT 5. SEKUND
    if ticks_ms() - start_time >= api_check_tid: # undersøger om der er gået 5 sekunder siden sidste API-opdatering
        start_time = ticks_ms() #når der er gået 5 sek. gemmer vi det aktuelle tidspunkt i start_time
        try: #her opdateres de eksisterende værdier, men kun hvis API'et faktisk leverer nye data, derfor disse midlertidige variabler ny_co2 og ny_elpris
            ny_co2 = get_co2()
            ny_elpris = get_elpris()
            if ny_co2 is not None: #is not None kontrollere om de nye værdier er gyldige
                co2 = ny_co2
            if ny_elpris is not None:
                elpris = ny_elpris
                
        #Denne del håndterer fejl, hvis API-hentningen ikke fungerer.
        except Exception as error: 
            print('API-fejl:', error)
            gc.collect() #Frigiver ubrugt hukommelse
            sleep(1) #tager en pause på 1 sekund

    # PROGRAMMET UNDERSØGER, OM KRAVENE TIL GRØN ENERGI ER OPFYLDT
    if co2 <= 50 and elpris <= 2.5: #50 = CO2 pr. g/kWh og 2,5 = DKK per kilowatt-time
        status = True
    else:
        status = False
    
    if ticks_ms() - lcd_start_time >= lcd_update_tid:
        lcd_start_time = ticks_ms()
        
        if status: #Hvis status er grøn energi = True, se bilag 1
            lcd.clear()
            lcd.move_to(0, 0)
            lcd.putstr(f'CO2: {co2} pr. g/kWh.')
            
            lcd.move_to(0, 1)
            lcd.putstr(f'Elpris {elpris:.2f} kr.')
            
            lcd.move_to(0, 2)
            lcd.putstr('Green energi present')
            print(f'CO2: {co2} pr. g/kWh, elpris {elpris:.2f} kr. Der er grøn energi!')
            
            neop[0] = (0,100,0)
            neop.write()
            relay.value(1) #relæ tændt
        else: #Hvis der ikke er grøn energi = False, se bilag 2
            lcd.clear()
            lcd.move_to(0, 0)
            lcd.putstr(f'CO2: {co2} pr. g/kWh.')
            
            lcd.move_to(0, 1)
            lcd.putstr(f'Elpris {elpris:.2f} kr.')
            
            lcd.move_to(0, 2)
            lcd.putstr('No green energi...')
            print(f'CO2: {co2} pr. g/kWh, elpris {elpris:.2f} kr. Der er ikke grøn energi...')
            
            neop[0] = (100,0,0)
            neop.write()
            relay.value(0) #relæ slukket        
    
    sleep(0.1)
    #loopet kører cirka 10 gange i sekundet.
    #Som forhindrer processoren i at bruge unødvendige ressourcer
    #på at gennemløbe programmet konstant.

