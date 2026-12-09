# Simulador offline

`change.py` modela el orden de confirmación de un cambio con filamento cargado. Distingue pausa recuperable y parada enclavada por riesgo térmico o emergencia. Solo recibe eventos abstractos y devuelve estados. Los eventos de tiempo, sensor y bus los suministran las pruebas. El modelo carece de temporizador, mapeo de pines, comandos y control de dispositivos. [Plan de pruebas](../docs/pruebas.md)

## Fase 2

El banco añade un bus en memoria con propietario único y reloj virtual, reproducción de capturas y muestras sintéticas de sensores. El selector carga el shim original con el wrapper abierto. El modo original valida la referencia por hash. [Banco e integración](../docs/transporte-virtual.md) · [Reproducción CFS](../research/cfs-fase2.md)
