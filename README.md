Los programas estas enfocados en mover la maquina de selia con llantas ZLETCH 10" por Modbus RTU, y un servodrive ESTUN por ASCII

Selia_v3.py ( las llantas solo avanzan 10 cm, se activa desde la terminal)

Selia_v4.py ( las llantas solo avanzan 10cm, quedan habilitados los pulsadores y paradas de emergencia)

Selia_v5.py ( Funciona la secuencia de la maquina con las llantas ZLETCH (hex) y el servomotor estun (ascii))

sp.py (funcionamiento de Selia_v5.py con teclas de la terminal y no pulsadores)

Selia_v6.py ( Se agrega funcionamiento de baja del actuador, se corrigen errores de la version 5.0 como son los tiempos de espera de los pulsadores)

Selia_v7 a la 10 (se corrige errores de arranque y avance de la maquina en la V10, y la lectura de los pulsadores tiene un lapso de 2 seg para asegurar que si se estan prendiendo)
