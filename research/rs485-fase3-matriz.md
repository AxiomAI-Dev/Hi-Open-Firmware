# Contratos de Creality y comparación ARM32

Fuentes fijadas en la fase 1. Se inspeccionaron el objeto de configuración y las referencias de los métodos RS485 en el Python del tag `V1.1.0.50` y los marcadores de los ELF registrados en fase 2. Las rutas indirectas dentro de binarios se etiquetan como evidencia estática. Todos los llamadores directos encontrados en Python están incluidos. [Árbol oficial fijado](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50/klippy/extras) · [Inventario de extensiones](wrappers-fase2.md)

| Llamador o entrada | Contrato observable | Cobertura actual |
|---|---|---|
| `serial_485.py` / `[serial_485 serial485]` | `load_config_prefix(config)` construye `Serial_485_Wrapper`. | Mismo shim cargado con el medio en memoria. Nativo construido en ARM32 con mocks. |
| `auto_addr_wrapper.py` | `send_package` pasa cuerpo de trama, plazo y `False`. Devuelve bytes completos o `None` al dueño de la operación. | Llamada original A3 vía shim y respuesta pública. También comparada contra el ELF en QEMU. Las otras rutas de enrolamiento quedan fuera de esta prueba. |
| `external_material_wrapper.py` | `send_data` consulta al lector por dos argumentos y valida 40 bytes de datos. | Método público original, respuesta sintética y verificación de los campos que analiza. Disponibilidad/efectos del periférico reales por confirmar. |
| `belt_mdl.py` | `send_data` retira cabecera/CRC y pasa dos argumentos. Tiene comandos de lectura y de movimiento propios. | Método público original con fixture de lectura. No se ejecutaron métodos de movimiento. |
| `box_wrapper`, `filament_rack_wrapper` | Marcadores del objeto `serial_485 serial485` y de la consulta; para box también aparecen funciones relacionadas con CFFI. | Llamadores indirectos confirmados como referencias estáticas. Sus parámetros completos, efectos y cancelación quedan pendientes. |
| `motor_control_wrapper` | Marcadores CFFI y evidencia comunitaria de buses compartidos en su Hi. La ruta de transporte exacta no se deduce de esos marcadores. | Competencia de direcciones y funciones probada con fixtures. Propiedad física del puerto y convivencia con servos, pendientes. |
| `prtouch_v2/v3_wrapper` | Hay marcadores de `register_response`, también presente en la API de MCU. | Sin evidencia de una llamada directa al objeto `serial485` en el análisis fijado. No se cambió su ruta. |
| `cmd_send_data_with_response` nativo | CPython expone `(self, data, timeout, retries_en=True)`. El timer procesa la lista y un objeto de finalización entrega la respuesta. | Forma posicional de los tres llamadores, alias `retries_en` y equivalencia parcial. El valor predeterminado de cinco intentos se reprodujo solo para la consulta A3 de caja 1. Otras rutas quedan según su evidencia. |
| `register_response` nativo | `(self, cb, notifications_addr, notifications_cmd)`. Se observó el par en la tabla de handlers. Dos registros del mismo par conservaron una clave. La sonda con una recepción espontánea A3 no observó un callback. | El registro y el orden de observadores del banco están probados bajo su propia API. La entrega y el orden nativos carecen de equivalencia demostrada. |
| `add_send_data`, `remove_send_data`, `send_queue_process` | Firmas `(self, *args)`, `(self, args)` y `(self, eventtime)`. Con la tupla observada, dos altas iguales y una baja dieron longitudes `1, 2, 1`. | El banco tiene cola y plazos propios. No se equipara el planificador ni la API periódica con los del original. |
| `cmd_485_send_data` nativo | Recibe un `gcmd` registrado como `SERIAL_SEND_STR`. La sonda observó acceso a `STR`, bytes ASCII entregados a CFFI y retorno `None`. | El banco ofrece envío sin espera a tramas válidas preprogramadas. El comando G-code de bytes crudos queda sin adaptar. |
| `_disconnect`, `_shutdown`, `_firmware_restart` | Registro de eventos observado. Una desconexión inyectada mientras esperaba A3 resultó en `KeyError` en la sonda ARM32 y activó la salida de cola. | FSM de parada y recuperación virtual. En el mismo escenario el abierto resuelve `None` y pasa a desconectado. La concurrencia del reactor físico queda pendiente. |

## Resultados diferenciales

QEMU ejecutó el ELF de Creality con el CPython **3.9.12** ARMv7l extraído de la imagen pública y las bibliotecas ABI correspondientes. La VM observó únicamente `lo`. Usó kernel Debian ARM, initramfs curado y mocks para la configuración, reactor y primitivas de E/S CFFI. La sonda ejecutó la cola y el procesamiento de recepción del wrapper. El objeto CFFI propietario, la UART, el hardware y sus temporizaciones quedan fuera del ensayo. Se compararon cuerpos de envío en el límite CFFI y el retorno que vio el llamador. [Sonda ARM32](rs485-arm32.json) · [Comparación automatizada](rs485-diferencial.json)

| Sonda | Resultado en ARM32 y abierto |
|---|---|
| Consulta A3 con respuesta registrada | Mismo cuerpo enviado una vez y mismos bytes completos devueltos. Respuesta del BIN en los offsets 22783/22789. |
| Consulta A3 sin respuesta, reintento desactivado | Mismo cuerpo enviado una vez y retorno `None` en ambos. |
| Consulta A3 sin respuesta, reintentos activados | Mismo cuerpo enviado cinco veces y retorno `None` en ambos. Cada intento tuvo su propio plazo en los mocks. |
| Sin argumentos | Mismo tipo de excepción `TypeError`. |
| Cuerpo con longitud inválida | La sonda ARM32 entregó el cuerpo al mock CFFI y devolvió `None`. El abierto lo rechazó con `ValueError` antes del envío. |
| Desconexión inyectada durante A3 | El cuerpo de envío coincidió. La sonda ARM32 lanzó `KeyError`. El abierto devolvió `None` y dejó la sesión desconectada. |
| Liberación | Se observó `serial_485_queue_exit` en el mock nativo. La sesión abierta cancela o resuelve pendientes, borra colas y libera el propietario. El `free` nativo real queda fuera de la prueba. |

## Reproducir

Se usó el QEMU portable de Stefan Weil **11.1.0**, instalador público fechado 20260811 extraído como archivo, con SHA-512 `5bcf9eed634e8575a37b74f445af41a2fe4106da512d0c30c368301d4c105037fdfab40a5287367a28a957624cddebbc8c07e16c88ab6634f554cdf3d16bf543`. El build Windows de 20261201 falló en inicialización de DLL en esta máquina. El kernel ARM Debian y el rootfs tienen hashes fijados en el ejecutor y el informe. La VM usa `-nic none`, sin carpetas ni discos del anfitrión, sin passthrough y sin servicios de la impresora. [QEMU para Windows](https://www.qemu.org/download/#windows) · [Opciones QEMU](https://www.qemu.org/docs/master/system/qemu-manpage.html) · [Kernel Debian ARM](https://deb.debian.org/debian/dists/bookworm/main/installer-armhf/current/images/netboot/)

Con las dependencias estáticas de fase 1 disponibles, ejecutar desde la raíz del repositorio.

```powershell
python tools/arm32_bench.py --qemu local/phase3/qemu-stable/qemu-system-arm.exe --kernel local/phase3/vmlinuz --rootfs upstream/official-images/rootfs.squashfs --initramfs local/phase3/bench.cpio.gz --log local/phase3/arm32.log --output local/phase3/arm32.json
python -m tools.compare_rs485 local/phase3/arm32.json
python -m unittest discover -s tests -v
```
