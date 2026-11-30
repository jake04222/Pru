# Ultima version selia - bloqueo de llantas (por pulsos)

import time
import math
import serial
import RPi.GPIO as GPIO

PORT = '/dev/ttyUSB0'

# ZLTECH
SLAVE_ID = 1
BAUD_ZLTECH = 115200

# ESTUN
SERVO_ID = 2
BAUD_SERVO = 9600

GPIO_START = 17
GPIO_STOP = 27
GPIO_EMERGENCY = 22
GPIO_EMERGENCY_OUT = 10

GPIO.setmode(GPIO.BCM)
GPIO.setup(GPIO_START, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(GPIO_STOP, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(GPIO_EMERGENCY, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(GPIO_EMERGENCY_OUT, GPIO.OUT, initial=GPIO.LOW)

DIAMETRO_RUEDA_M = 0.254
PPR = 16104  # 4026 pulsos * 4 cuadratura (si avanza 1/4, cambia a 4026)
CIRCUNFERENCIA = math.pi * DIAMETRO_RUEDA_M
PULSOS_POR_METRO = PPR / CIRCUNFERENCIA
DISTANCIA_MOVIMIENTO = 0.19 #Distancia en metros
RAMPA_MS = 300
VEL_RPM = 30

# Brocas
TIEMPO_BROCAS = 2.5

ser = None
estado = 'PARADA'
emergencia_activa = False
tiempo_inicio_paro = None

def abrir_puerto(baudrate, parity='N'):
    global ser
    if ser and ser.is_open:
        ser.close()
        time.sleep(0.1)
    ser = serial.Serial(PORT, baudrate, bytesize=8, parity=parity, stopbits=1, timeout=1)
    time.sleep(0.1)
    ser.reset_input_buffer()
    ser.reset_output_buffer()

def calcular_crc(data):
    crc = 0xFFFF
    for pos in data:
        crc ^= pos
        for _ in range(8):
            if (crc & 1) != 0:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1
    return crc.to_bytes(2, 'little')

def enviar_trama(trama_base):
    if GPIO.input(GPIO_EMERGENCY) == GPIO.HIGH:
        raise Exception("Emergencia activada")
    if ser and ser.is_open:
        trama_completa = trama_base + calcular_crc(trama_base)
        ser.write(trama_completa)
        ser.flush()
        time.sleep(0.04)

def lrc(data):
    return (-sum(data)) & 255

def ascii_write(reg, val):
    if GPIO.input(GPIO_EMERGENCY) == GPIO.HIGH:
        return False
    d = bytes([SERVO_ID, 6, reg >> 8, reg & 255, val >> 8, val & 255])
    f = b":" + d.hex().upper().encode() + f"{lrc(d):02X}".encode() + b"\r\n"
    ser.write(f)
    ser.flush()
    time.sleep(0.05)
    return bool(ser.read(50))

def int_a_4bytes(n):
    b = n.to_bytes(4, 'big', signed=True)
    return b[0:2], b[2:4]

def bloquear_llantas():
    GPIO.output(GPIO_EMERGENCY_OUT, GPIO.LOW)
    print("LLANTAS: BLOQUEADAS")

def desbloquear_llantas():
    GPIO.output(GPIO_EMERGENCY_OUT, GPIO.HIGH)
    print("LLANTAS: DESBLOQUEADAS")

def mover_motor_zltech(metros):
    abrir_puerto(BAUD_ZLTECH)
    pulsos_base = int(metros * PULSOS_POR_METRO)
    pulsos_izq = pulsos_base
    pulsos_der = -pulsos_base

    # 1. Modo Relativo y Modo Sincronizado
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x0F, 0x00, 0x01]))
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x0D, 0x00, 0x01]))

    # 2. Configurar RAMPAS VARIABLE
    r_bytes = RAMPA_MS.to_bytes(2, 'big')
    for reg in [0x80, 0x81, 0x82, 0x83]:
        enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, reg]) + r_bytes)

    # 3. Velocidad de crucero perfil de posicionamiento
    v_bytes = VEL_RPM.to_bytes(2, 'big')
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x8E]) + v_bytes)
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x8F]) + v_bytes)

    # 4. Enable del Driver (0x0008) ANTES de quitar freno fisico
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x0E, 0x00, 0x08]))
    time.sleep(0.05)
    desbloquear_llantas()
    time.sleep(0.05)

    # Limpiar posicion acumulada previa (ignora retrocesos anteriores)
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x05, 0x00, 0x03]))

    # 5. Inyeccion de posiciones en registro continuo (0x208A)
    h_izq, l_izq = int_a_4bytes(pulsos_izq)
    h_der, l_der = int_a_4bytes(pulsos_der)
    trama_pos = bytearray([SLAVE_ID, 0x10, 0x20, 0x8A, 0x00, 0x04, 0x08])
    trama_pos += h_izq + l_izq + h_der + l_der
    enviar_trama(trama_pos)

    # 6. Disparo del Movimiento (START)
    enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x0E, 0x00, 0x10]))

    # Calcular tiempo de viaje igual que en el codigo HMI
    tiempo_viaje = (abs(metros) / (CIRCUNFERENCIA * (VEL_RPM / 60))) + (RAMPA_MS / 1000) + 0.5
    return esperar(tiempo_viaje)

def deshabilitar_llantas():
    try:
        abrir_puerto(BAUD_ZLTECH)
        enviar_trama(bytearray([SLAVE_ID, 0x06, 0x20, 0x0E, 0x00, 0x07]))
        print("LLANTAS: DESHABILITADAS")
    except:
        pass

def arrancar_brocas():
    abrir_puerto(BAUD_SERVO, 'O')
    if GPIO.input(GPIO_EMERGENCY) == GPIO.HIGH:
        emergencia()
        return False
    if not ascii_write(0x1023, 1):
        print("ERROR ESTUN")
        return False
    time.sleep(0.1)
    if GPIO.input(GPIO_EMERGENCY) == GPIO.HIGH:
        emergencia()
        return False
    if not ascii_write(0x1024, 1):
        print("ERROR JOG")
        return False
    return True

def frenar_brocas():
    try:
        abrir_puerto(BAUD_SERVO, 'O')
        ascii_write(0x1024, 0)
        time.sleep(0.1)
        ascii_write(0x1023, 0)
    except:
        pass

def parar_maquina():
    frenar_brocas()
    deshabilitar_llantas()
    bloquear_llantas()

def emergencia():
    global emergencia_activa, estado
    emergencia_activa = True
    estado = 'PARADA'
    print("\n!!! PARADA DE EMERGENCIA !!!")
    frenar_brocas()
    time.sleep(0.1)
    deshabilitar_llantas()
    bloquear_llantas()

def esperar(tiempo):
    global tiempo_inicio_paro
    inicio = time.time()
    while time.time() - inicio < tiempo:
        if GPIO.input(GPIO_EMERGENCY) == GPIO.HIGH:
            emergencia()
            return 'EMERGENCY'
        if GPIO.input(GPIO_STOP) == GPIO.HIGH:
            if tiempo_inicio_paro is None:
                tiempo_inicio_paro = time.time()
            elif time.time() - tiempo_inicio_paro >= 1.0:
                tiempo_inicio_paro = None
                return 'STOP'
        else:
            tiempo_inicio_paro = None
        time.sleep(0.02)
    tiempo_inicio_paro = None
    return None

def ciclo():
    global estado, emergencia_activa
    estado = 'MARCHA'
    emergencia_activa = False
    print("\nMAQUINA EN MARCHA")

    while estado == 'MARCHA':
        print("\nLLANTAS -> MOVIMIENTO")
        try:
            orden = mover_motor_zltech(DISTANCIA_MOVIMIENTO)
        except Exception as e:
            if emergencia_activa:
                break
            print("Error llantas:", e)
            estado = 'PARADA'
            break

        # Bloquear mecanicamente sin quitar torque (no se envia 0x0007 entre ciclos)
        bloquear_llantas()

        if orden == 'STOP':
            estado = 'PARADA'
            break
        if orden == 'EMERGENCY':
            break

        print("ESTUN -> 2.5 SEGUNDOS")
        if not arrancar_brocas():
            if emergencia_activa:
                break
            estado = 'PARADA'
            break

        orden = esperar(TIEMPO_BROCAS)
        frenar_brocas()

        if orden == 'STOP':
            estado = 'PARADA'
            break
        if orden == 'EMERGENCY':
            break

        print("REPITIENDO CICLO")

    if not emergencia_activa:
        parar_maquina()
    print("\nMAQUINA DETENIDA")

def main():
    global estado, tiempo_inicio_paro
    print("Maquina Funcionando")
    try:
        while True:
            if GPIO.input(GPIO_EMERGENCY) == GPIO.HIGH:
                emergencia()
                time.sleep(0.1)
                continue
            if GPIO.input(GPIO_START) == GPIO.LOW:
                time.sleep(0.05)
                if GPIO.input(GPIO_START) == GPIO.LOW:
                    tiempo_inicio_paro = None
                    if estado == 'PARADA':
                        ciclo()
            if GPIO.input(GPIO_STOP) == GPIO.HIGH:
                if tiempo_inicio_paro is None:
                    tiempo_inicio_paro = time.time()
                elif time.time() - tiempo_inicio_paro >= 1.0:
                    tiempo_inicio_paro = None
                    estado = 'PARADA'
                    parar_maquina()
            else:
                tiempo_inicio_paro = None
            time.sleep(0.02)
    except KeyboardInterrupt:
        emergencia()
    except Exception as e:
        print("ERROR:", e)
        emergencia()
    finally:
        try:
            emergencia()
        except:
            pass
        GPIO.cleanup()
        if ser and ser.is_open:
            ser.close()

if __name__ == "__main__":
    main()
