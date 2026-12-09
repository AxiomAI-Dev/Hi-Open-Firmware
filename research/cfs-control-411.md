# Fase 4.11 · Consolidación diferencial del CFS

Base `a9d7a95`. Se reutilizó el banco aislado ARMv7/CPython 3.9.12 con `box_wrapper`, el rootfs oficial 1.1.0.79 y los hashes fijados en [fase 4.9](cfs-actuation-49.md). La sonda intercepta G-code, posición de cabezal, sensores, RS485 y diagnóstico. Para el recorrido superior usa el `BoxState` nativo, valores numéricos del `box.cfg` F018 fijado y estado inicial sintético. Una llamada que supera el montaje de prueba se detiene en esa dependencia. QEMU solo dispone de loopback y carece de conexión a la impresora.

## Contratos nuevos y bloqueos

| Ruta | Evidencia obtenida y alcance | Estado abierto |
|---|---|---|
| Selección | `BoxState.get_Tnn_content` devolvió caja y ranura para `T1A`, `T1D`, `T2A`. Rechazó `A` y una cadena ajena. La observación física archivada mantiene el contraste de la cuarta posición `0x03` con 1D. | El escenario usa la caja 1. La observación de `0x03` permanece pasiva. |
| Parámetros de carga | Con F018 versión 1, dos barridos independientes de 256 valores cotejan los bytes `stage` y `extrude` en `0x10` con máscara A y `report_err=False`. `None` codifica cero para `extrude`. Los cuatro límites inválidos generaron `ValueError` antes de enviar. | Formato abierto con validación estricta. Los valores se mantienen opacos. |
| Carga, etapa 7 y extrusor | En cuatro variantes del escenario, el prefijo interceptado alternó el modo G-code, solicitó un avance del extrusor y llamó a `communication_extrude_process(1, "A", stage=6)` en ese orden. Con el sensor deshabilitado hubo retorno inmediato sin esas llamadas. Los dos valores booleanos sintéticos del estado posterior devolvieron `None`. La ruta global llegó a `toolhead.get_position` y pidió `anti_wire`. La etapa 8 pidió `extrude_material_times`. | Se conserva la evidencia del prefijo. La secuencia completa y el significado del estado posterior requieren el resto de dependencias. |
| Descarga y retracción | Con `last_cmd=T1A`, `box_retrude_material` pidió `0x04`, `0x08`, `0x04` en ese orden antes de agotar el montaje. En llamadas aisladas, el selector `MATERIAL` para `0x08` generó datos `00` y argumento 2. Cinco selectores ensayados fueron rechazados. | Prefijo comprobado solamente en esa fixture. Quedan pendientes la respuesta `0x08`, el significado de los cambios de modo y la continuación mediante `0x11`. |
| Sensor y fin de operación | `get_filament_sensor_detect` consultó la fixture `filament_switch_sensor.runout_helper.filament_present` y proyectó falso, verdadero y falso para falso, verdadero y `None`. El sensor de cinco vías devolvió falso en el estado inicial de caja en los tres casos. | El modelo conserva desconocido como estado explícito. Las condiciones reales de fin y la dependencia completa del sensor de cinco vías siguen pendientes. |
| Transporte, plazos y errores | Para `0x10`, `0x11` y `0x13`, `BoxAction.send_data` hizo una llamada al stub RS485 por caso. Verificados los 54 sobres y los argumentos nativos de plazo 15 o 150, 12 casos de ACK/ausencia, seis propagaciones de `TimeoutError` sintético y seis informes `key834`. El experimento termina antes de observar reintentos internos del backend. | El diagnóstico abierto valida CRC, longitud y correlación. El ACK carece de efecto en la máquina de estados. No hay inferencia sobre tiempos físicos. |
| Diferencia de seguridad | Con `0x10`, `report_err=True` y respuesta `STATE_ERR`, el método nativo devolvió `True` en la fixture. Una respuesta sintética corta `UPDATE_STATE` causó `IndexError` en la sonda. | Se conserva `STATE_ERR` como diagnóstico ambiguo. La inspección abierta rechaza formas fuera de alcance y carece de transición automática. |
| Cambio, reintentos, cancelación y recuperación | Cambio pidió `remain_material`. El reintento superior consultó datos de error que el montaje no contiene. La recuperación alcanzó `box_save.clear_resume_tnn`. La limpieza de errores accedió a una lista de errores de macros. No apareció una cancelación nativa comprobable en las rutas ensayadas. | Cambio, cancelación y recuperación siguen como escenarios de arquitectura, con confirmación explícita, cancelación por sesión y parada enclavada. |
| RFID | La máscara del llamador es el resultado de `num & 0x0F` en diez casos. El wrapper pide `ADDR` y `NUM` con límites 1–4 y 0–15 al G-code simulado y delegó `(1, 8)` en el caso explícito. [Registro anterior](evidencia-hardware.md). | La respuesta G32 sigue bloqueada por falta de muestras reales `0x02`. El laboratorio solo muestra el estado del contrato. |

En Hi Open Lab, **Simulador CFS → Evidencia por función** muestra los alcances. Durante el paso de alimentación, **Inspeccionar muestra** coteja un ACK, `STATE_ERR` o ausencia de respuesta contra el mismo contrato abierto. El paso y la lectura de cabezal conservan sus valores. **Centro de pruebas → CFS consolidación ARM32** regenera el diferencial.

## Estabilidad CRC

Se repitió la carga de la prueba original del CFS Open fijado `16309d8547215e8137b00e5037ea8ec61d6b2a6b`. Cada prueba realizó 10.000 llamadas sobre 100 bytes alternando `AA 55`. Se mantuvo el límite estricto de 1 s. Seis pares alternaron ejecución sola y un proceso competidor, fijados al mismo procesador lógico. Windows 11 build 26300, CPython 3.14.4, 12 procesadores lógicos disponibles, afinidad al lógico 0. El resto de la carga del anfitrión quedó sin instrumentar.

| Condición | Pared mediana | Pared mín.–máx. | CPU mediana | ≥ 1 s |
|---|---:|---:|---:|---:|
| Sin competidor introducido | 0,557 s | 0,549–1,091 s | 0,547 s | 1 de 6 |
| Un competidor en el mismo lógico | 1,149 s | 1,058–1,754 s | 0,531 s | 6 de 6 |

La contención controlada fue suficiente para reproducir el exceso. La CPU mediana se mantuvo próxima mientras el tiempo de pared se duplicó. El atípico sin competidor (1,091 s de pared y 1,016 s de CPU) revela variabilidad adicional sin causa identificada. La repetición de la suite oficial en ejecución dedicada pasó sus 468 pruebas. Se preservaron el algoritmo y el umbral.

## Preparación de componentes siguientes

**Steer Wrapper** es el candidato más acotado para estudiar primero un sustituto de solo lectura en banco. Hay shim, material legible de fábrica y límites de transporte identificados. Antes de considerar sustitución quedan por cotejar la consulta de estado, el arranque, los fallos de integridad y la coexistencia con CFS, y por verificar términos de reutilización. Cámara y reinicio quedan fuera de ese primer alcance. **Filament Rack** requiere antes contratos de temperatura, ventilador, purga y limpieza, además de distinguir las rutas del rack y del CFS. El stub comunitario no cubre esos efectos. [Inventario previo](dependencias-compiladas.md).

## Reproducción y reversibilidad

Usar el QEMU, kernel y rootfs fijados en [fase 4.9](cfs-actuation-49.md) con `--probe box411-control` y `--output local/phase411/box411.json`. Luego ejecutar `python -m tools.compare_cfs_control local/phase411/box411.json`. Para CRC, ejecutar `python -m tools.measure_cfs_crc --samples 6 --output local/phase411/crc.json` con las dependencias locales de CFS Open. Los JSON se guardan en carpetas ignoradas por Git.

Pasaron 135 pruebas propias y 468 de CFS Open. Se comprobó en Chrome la inspección de ACK y error sin avance, y el centro reejecutó la nueva sonda. El laboratorio de reversión comprobó seis hashes de referencia tras salida normal e interrupción. La instalación experimental sigue bloqueada por la política permanente hasta validar la recuperación oficial en hardware independiente compatible y con revisión identificada.
