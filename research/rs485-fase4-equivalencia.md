# RS485 · equivalencia de laboratorio para 1.1.0.50 y 1.1.0.79

Se ejecutaron los dos wrappers oficiales, con SHA-256 distintos, en el mismo banco QEMU ARMv7l con CPython 3.9.12. El initramfs solo incluyó archivos oficiales seleccionados y scripts de prueba. Cada huésped comprobó que solo existía `lo`. CFFI, puerto, reactor y entradas fueron simulados. [Comparación automatizada](rs485-fase4.json) · [Diferencial fase 3](rs485-fase3-matriz.md)

| Aspecto | Observación y decisión |
|---|---|
| A3 y timeouts | Ambos perfiles devolvieron exactamente los bytes registrados. Con ausencia de respuesta coincidieron `None` y los recuentos de un envío o cinco envíos según la bandera. |
| Lecturas CFS | Los wrappers .50 y .79 y el abierto devolvieron los mismos bytes para 0A y 08, con respuestas de la captura pública de referencia inyectadas por CFFI en el banco. |
| Cola con llamadores | Al registrar dos consultas con los llamadores nativos y sus waiters, un ciclo procesó A3→0A y vació ambas colas, con el mismo orden y cuerpos que el candidato. Las respuestas del abierto coincidieron al byte con las capturas. Esta es una prueba de cola con dos consultas y respuestas prefijadas. |
| Cola sin waiter | En la sonda de altas manuales sin waiter, ambos nativos devolvieron `KeyError` durante el procesamiento y conservaron la cola hasta liberar/desconectar. El escenario no justifica reproducir ese estado en la cola abierta. La periodicidad nativa efectiva sigue pendiente. |
| Callbacks | Ambos nativos conservaron la clave registrada en pruebas con dirección/función numéricas y con las etiquetas de notificación. Las recepciones A3 espontáneas no invocaron el observador en la sonda. El registro y el orden de callbacks del abierto se verifican bajo su propia API. |
| Longitud inválida | Ambos wrappers nativos pasaron el cuerpo al mock CFFI y devolvieron `None`. El candidato conserva `ValueError` antes de encolar y de enviar. La sonda no presenta esos bytes como transmisión física. |
| Desconexión | Ambos nativos produjeron `KeyError` para la desconexión inyectada durante A3. El candidato conserva `None` para el contrato síncrono, marca el enlace desconectado, resuelve pendientes e identifica el motivo en el ticket. Incluye la carrera entre admitir y enviar. Recuperar exige una operación explícita del banco. |
| Recursos | Las sondas nativas observaron `queue_exit`. El candidato distingue cancelación, cierre, paro y fallo de enlace. Se corrigió el caso en que una sesión cerrada podía parar un medio reclamado después por otra. Se verificó la propiedad exclusiva al liberar. |
| CFS y servos | La sesión virtual sigue filtrando dirección y función y prueba tráfico competidor sin hardware. No hay garantía de arbitraje físico para CFS 1.5.2 ni equivalencia del transporte CFFI/UART. |

Los tres llamadores públicos probados construyen la longitud a partir del protocolo o usan una forma fija válida. La validación temprana solo cambia el camino de datos malformados. Auto-address y el lector de material tratan `None` como ausencia de respuesta, y el llamador de la correa lo deja a su capa de interpretación. La prueba de topología no ejecutó movimiento de correa, CFS ni servos. El diagnóstico ahora distingue ausencia por tiempo, desconexión, pausa, cancelación, parada y cierre sin alterar el retorno heredado de una consulta interrumpida. La auditoría de protecciones de los consumidores compilados queda pendiente.

Para reproducir, ejecutar el [banco ARM32](../tools/arm32_bench.py) por separado con `--firmware 1.1.0.50` y `--firmware 1.1.0.79`, el rootfs oficial correspondiente y salidas locales distintas. Después ejecutar `python -m tools.compare_rs485_phase4 <json50> <json79> --output <informe>`. Los hashes de los rootfs y de los wrappers están fijados en el ejecutor.

## Sonda adicional de fase 4.1

Se ejecutó el modo selectivo `--probe phase41` en el banco ARM32 ya fijado, con red ausente y enlace simulado. Se reutilizaron únicamente una respuesta A3 pública como estímulo espontáneo y una lectura 0A para ensayar cancelación previa al envío. [Resultados reproducibles](rs485-fase4-1.json)

| Aspecto | Candidato .50/.79 frente al abierto |
|---|---|
| Cadencia de procesamiento | Ambos nativos registraron `send_queue_process` al iniciar el reactor. Para tiempos virtuales 0, 0,01, 1 y 5 devolvieron 0,01, 0,02, 1,01 y 5,01. Es la cadencia del tick del reactor bajo la sonda. Falta verificar que exista una periodicidad de emisión por dispositivo y sus plazos reales. |
| Cancelación | Los dos nativos pasaron de una entrada a cero antes del tick y no emitieron bytes en los cuatro ciclos. El abierto tampoco envió tras retirar el trabajo periódico 0A. Los dos nativos ejecutaron una salida de cola al desconectar. |
| Entrega espontánea | La llamada nativa `_connect` terminó con apertura de puerto sustituida. Registrar y quitar los dos formatos de clave tuvo éxito. Al inyectar A3 no hubo invocaciones ni se actualizó `last_params`. Invocar `handle_callback` directamente actualizó `last_params`. El observador abierto recibió la misma trama en su medio virtual, con su propio contrato. |

Para reproducir, ejecutar ambos perfiles con los parámetros descritos arriba, añadiendo `--probe phase41` al banco y al comparador. La sonda no reproduce la sesión completa de CFFI/UART en la unidad. Quedan pendientes las condiciones nativas de entrega y filtrado de callbacks, transmisión periódica efectiva, temporización, concurrencia y convivencia entre CFS, steer y servos. El diagnóstico inicial de solo lectura puede aportar logs y topología. Una captura de bus necesitará autorización y diseño separados.
