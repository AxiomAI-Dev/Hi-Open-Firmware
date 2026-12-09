# Hi Open CFS Controller · fase 4.9

Base `a786084`. El controlador ejecuta guiones en memoria para G32 1.5.2. Su referencia nativa es `box_wrapper` de 1.1.0.79, SHA-256 `86ae5bc3fc120f6ecf8837deaeba9a02b060e776047950dba5e603ba7a53d894`. El banco verifica la imagen, el kernel y las extensiones, arranca ARMv7 con CPython 3.9.12 y solo loopback, y sustituye `send_data`, el acceso serial, G-code, callbacks y efectos del diagnóstico por interceptores. La fase se ejecutó offline.

## Matriz de contratos

| Ruta | Evidencia reproducida | Alcance del controlador |
|---|---|---|
| Selección | `BoxAction` acepta A–D en los tres llamadores ensayados, con máscara 1/2/4/8. La forma compuesta `T1A` produce `KeyError` antes de `send_data`. El parser de lectura `0x03` proyecta las posiciones A–D. | Selección lógica del guion. Evidencia física de `0x03` limitada a la cuarta posición y 1D. |
| Carga | `communication_extrude_process` con `boxcfg.version=1`, etapa predeterminada 2 y `trigger` predeterminado entrega función `0x10`, argumento nativo 15 y datos `[máscara, 2, 0]`. También se identificaron `box_extrude_material(tnn)`, `extrude_process_stage7()` y `box_extrude_material_stage8(tnn)`. | Proyección de la llamada de etapa predeterminada y guion virtual de selección, alimentación, avance del extrusor y purga. Faltan la secuencia interna, otras etapas y confirmaciones físicas. |
| Descarga y retracción | `communication_retrude_process` entrega función `0x11` y argumento 150 con selectores nativos `MATERIAL` y `BUFFER`. El último byte es 1 o 0 respectivamente. `box_retrude_material()` y `cmd_box_retrude_material(gcmd)` están presentes. | Proyección de ambas solicitudes y guiones de descarga y retracción. El banco desconoce cuándo se usa cada selector y qué garantiza su respuesta en el equipo. |
| Alimentación alternativa | `communication_extrude2_process` entrega función `0x13` y argumento 150, con último byte 0 para `CONNECTION` y 1 para `BUFFER`. | Solo proyección. El disparador real y el orden respecto del cabezal quedan pendientes. |
| Cambio | `material_change_flush(last_tnn, tnn)` y `Tnn_retry_process()` están presentes. La macro F018 con material lista corte, retracción, alimentación, avance del extrusor y purga, en ese orden. | Guion virtual con origen y destino distintos. Los requisitos de sensores, duraciones, realimentación, reintentos y comportamiento del extrusor dentro de las rutinas nativas siguen pendientes. |
| Respuestas y errores | El parser aislado devuelve las etiquetas de seis estados con payload vacío en cada una de las tres funciones. Los llamadores propagan el valor de prueba, `None` o `TimeoutError` introducidos en el interceptor. Los argumentos 15 y 150 se observaron en la llamada Python. | Diagnóstico pasivo con validación de envoltura y alcance. Estos argumentos carecen de una medición física de tiempo. Un ACK o `UPDATE_STATE` carece de autoridad para avanzar un guion. |
| Cancelación, paro y recuperación | `error_clear()` y `error_resume_process()` son nombres de la interfaz nativa. Probar el texto `STOP` en el llamador de carga F018 produjo la misma solicitud de etapa predeterminada en la sonda. No se estableció un contrato nativo de cancelación. | Cancelación sin reenvío, pausa del bus simulado y descarte del paso pendiente. Recuperación explícita con ruta virtual despejada. El paro exige una sesión nueva. |

La matriz usa el archivo `box.cfg` del rootfs fijado, SHA-256 `5641e0118feb132619120edfd8e121047f6792e8d4cfc93bb5d0236bd672d27b`. Coincide byte a byte con la plantilla F018 del fork fijado en `646b6aaaa4dc1fe9c4f773f1a425ea4666e5ed9b`. Los hitos se compararon por lectura estática de las cuatro macros. La comparación conserva el orden de los pasos representados, sin evaluar G-code ni reproducir la preparación, la temperatura, el ventilador u otros efectos de las macros.

## Máquina virtual y contrato diferencial

`VirtualCFSController.filament` comparte el estado de la sesión RS485 en memoria. El perfil histórico de cuatro bytes mantiene sus lecturas. El plan elige el orden y la ranura de cada paso. La máquina admite una operación por vez en el ciclo de eventos del simulador, comprueba presencia y protecciones simuladas, y vincula cada confirmación a la intención vigente. Las intenciones de los actuadores quedan en una traza local. La proyección de llamadas y respuestas nativas vive en `simulator/cfs_actuation.py`, separada de la máquina de estados.

Los escenarios nominales cubren las cuatro operaciones. Una ranura vacía o indeterminada bloquea el inicio. Una confirmación contradictoria, un atasco, una pérdida de enlace, un plazo vencido o una interrupción desactivan el paso. La cancelación invalida confirmaciones tardías. El paro enclava la sesión y resuelve las lecturas pendientes. Los sensores, finalizaciones, plazos vencidos y recuperaciones son señales sintéticas. El modelo no deriva presencia de bytes `0x03`, de mensajes espontáneos ni de los campos opacos de `0x0A`.

El banco ejecutó 98 invocaciones de prueba. Coincidieron **30 casos de envío interceptado**, **18 respuestas sintéticas** y el rechazo anterior al envío de una ranura compuesta en los tres llamadores. También se cotejó el orden de los hitos en cuatro macros. La secuencia completa bajo Klipper, el arbitraje con movimientos del extrusor, los reintentos nativos, el sensor de corte y las condiciones de finalización o aborto permanecen fuera de equivalencia.

~~~powershell
$env:PYTHONPATH=(Resolve-Path upstream/.analysis-deps).Path
python tools/arm32_bench.py --firmware 1.1.0.79 --probe box49-actuation --qemu local/phase3/qemu-stable/qemu-system-arm.exe --kernel local/phase3/vmlinuz --rootfs upstream/official-images/rootfs-v1.1.0.79.squashfs --initramfs local/phase49/box49.cpio.gz --log local/phase49/box49.log --output local/phase49/box49.json
python -m tools.compare_cfs_actuation local/phase49/box49.json upstream/official-images/rootfs-v1.1.0.79.squashfs
python -m tools.test_cfs_upstream
python -m tools.cfs_rollback_lab upstream/official-images/rootfs-v1.1.0.79.squashfs
$env:PYTHONPATH=(Resolve-Path local/phase41/deps).Path
python -m unittest discover -s tests -v
~~~

Crear previamente `local/phase49` para las salidas. Pasaron 128 pruebas propias, incluidas 15 nuevas y las regresiones RS485 y Recovery. CFS Open pasó 468 pruebas con E/S física bloqueada. El primer ensayo en paralelo marcó 1,011 s en la prueba de CRC con límite de 1 s. La repetición aislada pasó sin cambios en el checkout de CFS Open.

## Reversibilidad y mediciones futuras

La integración de esta fase modifica solo el banco y sus sondas. Su reversión por commits restaura el controlador de lectura de fase 4.8. En el ensayo de reversión oficial se cambió únicamente el despacho de caja en un mapa en memoria y se verificaron los SHA-256 de los seis originales tras retorno normal e interrupción. El ensayo conserva el inventario de referencia, con alcance local. La política permanente sigue bloqueando la instalación hasta validar la recuperación oficial en hardware independiente, compatible y con revisión identificada. [Recovery](../docs/hi-open-recovery.md)

Para una comparativa futura, medir por separado la espera de transporte, corte, retirada y llegada al cabezal, avance, purga y limpieza. Registrar la masa retirada y purgada y el número de reintentos por operación y par de materiales. Comparar cambios de la misma ruta antes de considerar reducciones de purga o solapamiento de fases. Las secuencias originales y sus parámetros siguen intactos.
