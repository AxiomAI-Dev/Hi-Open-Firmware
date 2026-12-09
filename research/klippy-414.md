# Hi Open Hybrid · arranque F018 en QEMU

Base del proyecto `743475a`. Se ejecutaron el `Printer`, la carga de configuración y el `Reactor` de Creality 1.1.0.79 con los extras originales. La sonda envuelve llamadas para registrar datos y utiliza un par de sockets Unix efímero sin tráfico de entrada para el descriptor de G-code. El huésped es Linux ARM de laboratorio y usa CPython 3.9.12 y bibliotecas de la imagen .79. La máquina QEMU `virt` con Cortex-A7 cubre la ejecución de espacio de usuario ARMv7. La placa Allwinner y sus MCU quedan fuera de ese modelo.

## Hitos reproducidos

| Estado | Evidencia o condición | Resultado |
|---|---|---|
| Proceso iniciado | Invitado `armv7l`, CPython 3.9.12, única interfaz `lo`. | Confirmado. |
| Módulos importados | Núcleo `klippy`, `mcu`, `reactor`, `gcode`, `webhooks`, `chelper`, CFFI, Greenlet y PySerial. | Confirmado. |
| Configuración leída | `PrinterConfig.read_main_config` terminó con 133 secciones. | Confirmado con el F018 de fábrica. |
| Módulos inicializados | 164 objetos en `printer.objects`, incluidas las cuatro instancias MCU, toolhead, calentadores y verificadores, además de RS485 y las extensiones originales que carga F018. | Confirmado hasta el límite de identificación. Los objetos incluyen macros, instancias y tablas. |
| Configuración validada | `Printer._read_config` terminó y el original emitió `klippy:mcu_identify`. | Confirmado. |
| Servicios internos | `gcode`, `gcode_io` y `webhooks` se construyeron. | El descriptor local no recibió G-code. Sin servidor API, Moonraker ni servicios Creality. |
| MCU virtuales identificadas | Debe completarse la identificación original y quedar un diccionario válido por rol. | Pendiente. El primer intento de abrir `/dev/ttyS2` se denegó. El resto de enlaces no llegó a inicializarse. |
| Arranque parcial y bloqueo | El reactor ejecutó su temporizador de laboratorio de 16 segundos de reloj del huésped y el original emitió `klippy:disconnect`. | Estado real `startup`. Sin `klippy:connect` ni `klippy:ready`. |
| Operativo virtual | Configuración validada, eventos originales de identificación, conexión y disponibilidad, estado interno `ready` y verificación funcional de las MCU virtuales. | Sin evidencia en esta fase. |
| Error de ejecución | Error del original, del importador, del huésped o de QEMU. | Se informó `ModuleNotFoundError: ply` en el primer ensamblado. La ausencia de `temperature_sensors.cfg` produjo un error de lectura y luego un `AttributeError` en la rama de error de Creality. Añadir ambos artefactos originales permitió continuar. |

Los sensores térmicos y verificadores se inicializaron con las definiciones originales. Quedan pendientes el intercambio de temperaturas, calentadores, ventiladores, finales de carrera, extrusor, cinemática y paradas con MCU. También se registró el intento de acceder a `tn_data.json` y el aviso de `not_pin` de Filament Rack. El bloqueo inmediato de esta ejecución fue la falta del enlace de la MCU principal. La traza registra altas y bajas de temporizadores, tiempos solicitados, callbacks, handlers, excepciones y salida. Los tiempos del reactor proceden del reloj monótono del huésped y varían con la ejecución. Las colas RS485 de los adaptadores avanzan con el reloj virtual determinista del anfitrión. El botón **Detener** cancela el proceso QEMU local. El plazo interno ejercita la finalización del reactor original.

Dependencias añadidas al initramfs según el código original empleado: `cffi` y su backend, `greenlet`, `serial`, `jinja2`, `markupsafe`, `numpy`, `pycparser`, `ply`, `six` y `pkg_resources`. El constructor incluye CFFI, extensiones ELF ARM32 y sus dependencias `DT_NEEDED`, incluyendo el helper C precompilado de Klipper. El kernel y el SquashFS se validan por SHA-256 antes de ejecutarlos o extraerlos. QEMU usa `-nodefaults`, `-no-user-config`, `-nic none` y un initramfs, sin discos ni dispositivos compartidos con el anfitrión. La consola virtual usa stdio. La sonda añade un control de auditoría Python para bloquear conexiones, subprocesos y accesos a `/dev` y `/sys`. El aislamiento de código nativo lo da la VM.

Se cotejaron, fuera de OneDrive y en memoria, seis archivos del respaldo Moonraker por tamaño y SHA-256. Los cinco includes apuntan al catálogo presente. Coinciden las 133 secciones principales y los cuatro roles `mcu`, `nozzle_mcu`, `bed_mcu` y `rpi`. La captura contiene cuatro encabezados de calibración guardada. El cotejo estructural no se pronuncia sobre valores ni sobre la integridad de todos los datos de restauración. El huésped usa las configuraciones originales de fábrica.

## Integración progresiva y alcance

| Etapa | Resultado de escenario en memoria | Evidencia |
|---|---|---|
| Hi Open RS485 | Respuesta de fixture idéntica byte a byte pasando por el shim fijado. | Contrato virtual de transporte. |
| Hi Open CFS Controller y G32 1.5.2 | Lectura de estado completada y decodificada. | Formato cotejado en fases 4.6–4.8. Este intercambio usa bytes sintéticos. |
| Hi Open Steer | Consulta sintética y lectura CFS en la misma cola. | Solicitud documentada en fase 4.12. El RX de prueba permanece opaco. |
| Hi Open Filament Rack | CFS y Steer completan sus consultas. La espera `11/02` vence tras el evento sintético de auto-direccionamiento. | Contrato acotado de fase 4.13. Sin respuesta ni catálogo inventados. |
| Interbloqueos | Sensor ambiguo bloquea el flujo y una condición térmica inválida enclava la parada. Cero envíos del escenario de seguridad. | Máquina abierta de CFS con entradas hipotéticas. |

**Original y Hybrid** coinciden en imagen, validación, secciones, objetos, estado y secuencia de hitos de arranque. Hybrid ejecuta el mismo Klippy de fábrica y luego introduce los adaptadores en pruebas sucesivas en el anfitrión. El shim de RS485 del banco y los adaptadores actuales usan Python del anfitrión. Su ABI y sus contratos de inicialización dentro del proceso original quedan pendientes. No se sustituyó código del invitado ni se inyectó identificación de MCU. El modo Hybrid queda bloqueado en el mismo punto que Original.

## Reproducción y reversibilidad

En Windows, abre **Klippy Lab** desde `Iniciar-Hi-Open-Lab.bat`, ejecuta **Original** y después **Hi Open Hybrid**. Los resultados del último intento completado por modo se guardan bajo `local/phase414/original` y `local/phase414/hybrid` en `report.json` y `qemu.log`. Un intento interrumpido no cambia el último informe concluido. Para reproducir sin navegador desde la raíz, con los artefactos y dependencias ya preparados:

```powershell
New-Item -ItemType Directory -Force local/phase414 | Out-Null
$env:PYTHONPATH=(Resolve-Path upstream/.analysis-deps).Path
python tools/arm32_bench.py --firmware 1.1.0.79 --probe klippy414 --qemu local/phase3/qemu-stable/qemu-system-arm.exe --kernel local/phase3/vmlinuz --rootfs upstream/official-images/rootfs-v1.1.0.79.squashfs --initramfs local/phase414/boot.cpio.gz --log local/phase414/boot.log --output local/phase414/boot.json
python -m tools.compare_klippy_profile <CARPETA_PRIVADA_MOONRAKER> local/phase414/boot.json
```

Sustituye el marcador del segundo comando por la ruta de la copia de Moonraker entre comillas. El comparador solo emite conteos y roles conocidos. Pasaron 160 pruebas del proyecto y 468 de CFS Open. Chrome verificó inicio, cancelación, reinicio, comparación y ancho móvil. Para validar cambios locales, ejecutar `python -m unittest discover -s tests -v`, `python -m tools.test_cfs_upstream` y los ensayos `tools.cfs_rollback_lab`, `tools.steer_rollback_lab` y `tools.rack_rollback_lab` sobre el SquashFS .79. Se restauraron los hashes de 6, 8 y 13 archivos de referencia respectivamente, también después de interrupción simulada. El arranque efímero no aplica ningún overlay a la imagen oficial.

El siguiente hito es reproducir el diálogo de identificación de la MCU principal a partir de evidencia previa, con respuestas negativas y de apagado verificables. Después puede evaluarse el resto de roles, una frontera de servicios local y el reemplazo de un único contrato dentro de Klippy. La instalación experimental permanece bloqueada hasta demostrar la restauración oficial en hardware de pruebas independiente compatible y con revisión identificada.
