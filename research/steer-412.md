# Steer Wrapper · fase 4.12

Base `b9d3af1`. Referencia `steer_wrapper.cpython-39.so` de Creality Hi 1.1.0.79, SHA-256 `a38f730e2789be8133c75866d05c65089d87764ca37f2252276b3918e32e3728`. ELF ARM32 hard-float con una función dinámica definida, `PyInit_steer_wrapper`. Requiere `libpython3.9.so.1.0`, `libc.so.6`, `libpthread.so.0` y `librt.so.1`. El análisis contrasta el shim y las referencias de [inventario .79](dependencias-compiladas.md#steer_wrapper-en-hi-11079). El diferencial ejecuta el ELF en QEMU ARMv7 con CPython 3.9.12 y sustituye registro de comandos, reloj, pausas y transporte. El huésped solo dispone de loopback. El módulo abierto se escribió a partir de la especificación siguiente.

## Matriz y especificación funcional

La API Python distribuye el estado en `State` y el protocolo en `Service`, con `communication_get_state`, `send_data`, `ret_parse_process` y `timeout_process`. `SteerWrapper` integra los eventos de Klippy, sus comandos y la proyección de estado. El adaptador abierto expone consulta, observación y sondeo en el banco, junto con `get_status`.

| Contrato | Evidencia y comportamiento |
|---|---|
| Arranque e interfaces | El shim `steer.py` instancia `SteerWrapper(config)`, que expone `get_status(eventime)` y registra cuatro comandos, `STEER_GET_STATE`, `STEER_CREATE_CONNECT`, `STEER_CPU_RESET` y `STEER_CAMERA_MODULE`. El ELF deja `state=False` y `enable=False` inicialmente. Usa `gcode`, `webhooks` y, al iniciar, busca `toolhead`, `serial_485 serial485` y `print_stats`. |
| Lectura y dirección | `cmd_get_state` pide `ADDR` con valor inicial 0 y lo convierte a `0x41`. El ELF acepta 1 como dirección explícita y rechazó −1 y 256 en la fixture. `Service.communication_get_state` entrega cuerpo `41 03 FF 0A` al transporte con argumento nativo 3600. El log de HI-LAB-01 aporta 934 envíos vacíos a ese destino y ninguna recepción `0x41` en el registro analizado. [Agregados y alcance del registro](evidencia-hardware.md). |
| Respuestas | Envolvente de prueba del transporte RS485 existente. El parser aislado devolvió `OK`, `PARAMS_ERR`, `CRC_ERR`, `STATE_ERR` y `None` para estados sintéticos 0, 1, 2, 3 y 255. El método nativo de envío devolvió verdadero para estado 0 con cuerpo vacío o bytes sintéticos. El cuerpo y la longitud efectiva de una respuesta física siguen desconocidos. |
| Errores y reintentos | Sin respuesta, una llamada y retorno `None`. Un `TimeoutError` inyectado se propagó. Error de parámetros devuelve falso. Estado `CRC_ERR` persistente produjo tres llamadas y falso. Si la segunda respuesta fue `OK`, produjo dos llamadas y verdadero. El argumento 3600 pertenece a la interfaz nativa y esta sonda no determina su unidad o duración sobre UART. |
| Respuestas ambiguas | Entregadas directamente al stub por debajo de Steer, las variantes con dirección, función o CRC de envolvente incorrectos devolvieron verdadero con estado 0. Un prefijo corto produjo `IndexError`. Con `STATE_ERR` o estado desconocido no hubo retorno antes de que el límite artificial detuviera el intento 13. Esto caracteriza el límite Python del ELF, con el filtrado nativo de RS485 reemplazado por el stub. |
| Sondeo y callbacks | `klippy:ready` registra `heart_process`. El reloj simulado mostró una pausa de 5 s después de cada solicitud, también con 125 ms de latencia introducida. Tras un ACK, el estado cayó en la quinta ausencia consecutiva. El retorno falso por parámetros restableció el contador en la ruta nativa. `klippy:shutdown` marca el servicio. Las llamadas nativas de habilitar y deshabilitar dejaron `enable=1` en la fixture. La mediana de 6,083 s del registro TX abarca el ciclo del host y su observación no fija un timeout. |
| Cámara, timelapse, sensores y actuadores | `virtual_sdcard.py:592` llama a `STEER_CAMERA_MODULE` en la ruta de timelapse. Las interfaces de conexión, cámara y reinicio permanecen fuera del controlador abierto. El inventario aporta dependencias de Klippy, con identidad física, sensores, acoplamiento a servos y efectos de la cámara sin confirmar. |

El adaptador acepta únicamente una sesión RS485 sobre `VirtualBus`. Limita el envío a `41/0A`; usa el filtro y la correlación del bus y conserva el payload como bytes opacos. Los estados no cero quedan como diagnóstico y las respuestas espontáneas se entregan a observadores aparte. La proyección aislada de salud coincide en 15 pasos de las fixtures de ACK y ausencia. No renueva el alcance con un rechazo por parámetros. La recuperación del bus invalida el ACK de la generación anterior.

La cola periódica del banco usa una cuadrícula nominal de cinco segundos con plazo explícito del escenario. El primer envío se planifica para el primer vencimiento. Un timeout completo conserva la pausa de la sesión compartida. Esa política de seguridad difiere del bucle nativo de seguimiento después de cada respuesta. El adaptador no repite automáticamente un estado `CRC_ERR` ni otros errores, y solo publica `enable=False` en su estado de lectura. La integración usa el adaptador de Klippy del simulador. CFS y Steer comparten cola en las pruebas de consultas simultáneas, saturación, cancelación, desconexión, respuestas espontáneas y parada enclavada. La convivencia física queda sin verificar.

## Alcance del seguimiento CFS

Se ejecutaron dos llamadores nativos, `cmd_extrude_process` y `extrude_process_stage7`, con ausencia de respuesta, `OK` y `STATE_ERR` sintéticos. En ambos, la llamada delegada devolvió verdadero para `OK` y `STATE_ERR`; el estado guardado distinguió las dos etiquetas y los llamadores retornaron `None`. La etapa 7 entregó la misma secuencia interceptada en los tres casos. La ruta posterior que usa ese estado y el efecto físico siguen pendientes. El controlador abierto conserva `STATE_ERR` como diagnóstico ambiguo, con confirmación explícita para avanzar.

## Reproducción, laboratorio y reversión

Usar las entradas fijadas en [fase 4.9](cfs-actuation-49.md) con `--probe steer412-read` y `--output local/phase412/steer.json`. Regenerar el seguimiento CFS con `--probe box411-control` y `--output local/phase412/box.json`. Luego:

~~~powershell
python -m tools.compare_steer local/phase412/steer.json --cfs local/phase412/box.json
python -m tools.compare_cfs_control local/phase412/box.json
python -m tools.steer_rollback_lab upstream/official-images/rootfs-v1.1.0.79.squashfs
~~~

Hi Open Lab ofrece en **Monitor RS485** lectura Steer, cola compartida con CFS y sondeo periódico cancelable. El Centro de pruebas incluye **Steer diferencial ARM32**. Se cotejaron 13 escenarios nativos de lectura, cinco etiquetas y seis casos de los llamadores CFS, además de las regresiones. Pasaron 144 pruebas propias, incluidas nueve nuevas, y 468 de CFS Open. Chrome verificó el monitor de cola compartida y el inicio y cancelación del sondeo periódico.

Una futura integración sustituiría el despacho en `extras/steer.py` y tendría que revisar la coherencia de su caché `steer.pyc`. El ELF original debe quedar disponible para los controladores de cámara, conexión y reinicio. El ensayo cambia solo el shim en un mapa de memoria y restaura los hashes de ocho archivos fijados tras salida normal e interrupción simulada. Incluye los wrappers, el perfil F018, el llamador timelapse y las dependencias RS485. La instalación experimental sigue bloqueada por la política permanente de recuperación.

## Siguiente candidato

Para Filament Rack, el hash de la extensión coincide entre .50 y .79. El shim, la sección F018 y los nombres de métodos ya están inventariados. El alcance inicial viable es observar contratos de consulta y registro de eventos en ARM32 con sensores, ventilación, extrusor y lógica térmica interceptados. Sustituir purga, runout o limpieza requiere verificar los límites térmicos, la coordinación con el CFS, los efectos de ventilación y su restauración tras fallos. El stub comunitario queda fuera de ese alcance. [Inventario de dependencias](dependencias-compiladas.md).
