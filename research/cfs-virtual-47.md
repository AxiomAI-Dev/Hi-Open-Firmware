# Integración virtual CFS · fase 4.7

Base `c30553b`. La referencia nativa es `box_wrapper` de la imagen oficial 1.1.0.79. El banco de esta fase cotejó su SHA-256 y el del rootfs fijado. La sonda usa QEMU ARM32 y CPython 3.9.12 con solo loopback. Ejecuta los llamadores de lectura sobre un objeto sin inicializar, intercepta `send_data` y ejercita `ParseData.get_remain_len` con respuestas ya construidas. Sus efectos terminan en el observador. Las interfaces y macros inventariadas fuera de este conjunto se identificaron por nombre en el binario y perfil F018. Su presencia no demuestra equivalencia.

## Contratos y decisión de integración

| Función | Llamador o evidencia original | Estado de la implementación abierta |
|---|---|---|
| Consulta de estado | `BoxAction.communication_get_box_state` entrega `01/0A` a `send_data`. `ret_parse_process` cotejado en fase 4.6. | **Implementada y diferencial** para G32 1.5.2, dirección 1. El perfil CFS Open de cuatro bytes permanece separado. |
| Identificación de posiciones | `communication_get_remain_len(1)` pide `01/03` con `0F`. `ParseData.get_remain_len` devuelve A–D condicionadas por máscara. | **Implementada y diferencial** para lectura virtual de las cuatro posiciones. Quedan pendientes unidades, valores especiales y la relación con presencia de filamento. Los bits del byte 6 de `0A` permanecen opacos. |
| Detección de filamento y buffer | `communication_get_filament_sensor_state`, `get_filament_sensor_detect`, `get_five_way_sensor_detect` y `box_filament_state_get`. La sonda con argumentos 0 y 1 para el sensor devolvió `KeyError` antes del envío. `communication_get_buffer_state` emitió `01/05` sin payload. | Solicitud de buffer observada. Se desconocen la respuesta .152, el dominio válido del argumento de sensor, su semántica y su enlace con sensores de cabezal. Lecturas bloqueadas para G32. Las referencias históricas de `0x08` se conservan en su banco previo. |
| RFID | `communication_get_rfid(1)` emitió `01/02` con `0F`. Existe `ParseData.get_rfid`. | Solicitud observada. Respuesta G32 .152, errores posibles y correspondencia por ranura pendientes. No se habilitó. |
| Carga | `communication_extrude_process`, `box_extrude_material` y macros `BOX_LOAD_MATERIAL_*`. | Hipótesis de seguridad en `ChangeRig`. Falta identificar la secuencia y sus garantías en .152. |
| Descarga y retracción | `communication_retrude_process`, `box_retrude_material` y macros `BOX_QUIT_MATERIAL*` y `BOX_RETRUDE_MATERIAL_WITH_TNN`. | Hipótesis de banco. Transiciones, confirmaciones y tiempos físicos pendientes. |
| Cambio de material | `material_change_flush`, `Tnn_retry_process` y familias de macros de caja. | Solo simulación hipotética del recorrido y del interbloqueo. No hay actuación. |
| Gestión de errores | `ret_parse_process` y diagnóstico `key853` tienen diferencial en fase 4.6. `error_clear` y `*_err_retry_process` se observaron por nombre. | Etiquetas y datos pasivos comprobados. Suspensión, reintentos y efectos del firmware quedan pendientes. |
| Cancelación | Perfil F018 contiene `CANCEL_PRINT`. La entrega y cancelación del wrapper RS485 tienen cobertura previa. No se verificó un contrato nativo de cancelación de una operación de caja. | Cancelación explícita de tickets en el banco. No se transmite una orden de cancelación CFS. |
| Recuperación | `error_resume_process`, `cmd_error_resume_process` y macros `RESUME*`. | Reinicio lógico explícito del bus simulado. Recuperación de caja y secuencias de seguridad reales sin validar. |

En `0x03` el parser toma cuatro posiciones absolutas y selecciona según `1/2/4/8/15`. El decodificador abierto conserva valores sin signo, incluidos 0 y 255. Las pruebas ARM32 coincidieron en **15 respuestas sintéticas** y **un patrón del registro real** con contexto de consulta `0F` proporcionado al parser. El log de aplicación contiene **127 RX** de ese patrón. En el replay se conservaron como respuestas sin consulta asociada y se decodificaron las 1.274 observaciones `0A`, con cero TX. No se infiere correspondencia RF, presencia o unidad por comparar tramas en el tiempo. [Resultados del banco, sin tramas privadas](cfs-virtual-47.json) · [Especificación 0A](cfs-g32-152.md)

## Operaciones y simulación

`VirtualCFSController` acepta únicamente un `VirtualBus`. Arranca mediante el shim RS485 original fijado en el banco. `read_state` y `read_remaining` devuelven una operación con estado explícito.

| Estado de operación | Criterio |
|---|---|
| `pending` | Ticket pendiente de envío o respuesta. |
| `finished` | Respuesta correlacionada por RS485, decodificada según contrato. Indica que terminó una lectura. |
| `unknown` | La forma de la respuesta correlacionada queda fuera del contrato del decodificador. Se conservan sus bytes. |
| `cancelled` | Cancelación explícita de una lectura pendiente o en curso. |
| `failed` | Timeout, desconexión, cola inhibida, paro, rechazo o cierre. Se conserva el motivo de transporte. |

Los mensajes espontáneos o contradictorios se publican como observaciones separadas. El estado `0x30` no entrega telemetría. Un `0x03` espontáneo se conserva sin aplicar ninguna máscara por defecto. Las lecturas no habilitan decisiones de actuación. Las pruebas en memoria ejercitan dos lecturas pendientes junto a steer, un reintento de lectura explícito, cancelación, timeout, pérdida de enlace, reanudación y parada enclavada. `ChangeRig` recibe únicamente inyecciones sintéticas de sensores, atascos e interbloqueos. Sus estados de cambio de filamento no se alimentan de los bytes G32 y no representan estados físicos validados.

## Reversión y pruebas

En el banco se selecciona el perfil histórico explícito para la ruta previa de cuatro bytes. Para una futura integración, el único punto candidato de sustitución es el despacho en `/usr/share/klipper/klippy/extras/box.py`. Se conservan `box_wrapper.cpython-39.so` y su camino de carga. El ensayo `tools.cfs_rollback_lab` verificó la referencia oficial, cambió solo el shim en un mapa de memoria y recuperó los SHA-256 de seis archivos tras salida normal y tras interrupción. Los seis incluyen shim, extensión, shim y extensión RS485 y las plantillas `box.cfg` y `printer.cfg`. Una futura intervención debe respaldar los archivos efectivos, includes y `SAVE_CONFIG` individuales, y validar la recuperación oficial en el banco independiente compatible. El ensayo de hoy usa bytes de referencia y carece de mecanismo de aplicación física.

~~~powershell
python -m unittest discover -s tests -p test_phase47.py -v
python -m tools.cfs_rollback_lab upstream/official-images/rootfs-v1.1.0.79.squashfs
python -m tools.compare_cfs_contracts <salida-native-arm32.json> --output <resumen-nuevo.json>
~~~

Para regenerar la evidencia ejecutar `tools/arm32_bench.py` con los parámetros fijados en fase 4.6, `--firmware 1.1.0.79 --probe box47-contracts`. `--box-frames` permite incluir hasta cuatro tramas de respuesta `01/03`. Usar rutas de trabajo privadas para tramas, initramfs y salidas. El comparador admite `--records` con el archivo privado de replay y exige que todos los patrones `03` estén cubiertos por el oráculo.

**Siguiente candidato:** la subruta de lectura RFID de `box_wrapper`, `communication_get_rfid` y `ParseData.get_rfid`. La solicitud está confirmada. Una sustitución pasiva en el banco requiere primero evidencia etiquetada de respuesta G32 .152 y una comparación diferencial. [Protocolo futuro de observación](../docs/cfs-observacion-pasiva.md)
