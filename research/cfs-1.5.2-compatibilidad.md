# CFS 1.5.2 en HI-LAB-01 · matriz de compatibilidad

**Estado general: compatibilidad física no determinada.** La pantalla W22 confirma la versión 1.5.2 bajo CFS1. El OTA correspondiente incluye la aplicación `cfs0_000_152` para dos ramas de arranque. Coincide con la versión mostrada como indicio de correspondencia. El actualizador de HI-LAB-01 reportó `cfs0_050_G32-cfs0_000_152`. Falta identificar la revisión física. Las capturas públicas empleadas por el controlador fijado declaran `cfs0_050_G32-cfs0_000_113`. [Capturas de referencia](https://github.com/gitstonelabs/creality-cfs-klipper/tree/16309d8547215e8137b00e5037ea8ec61d6b2a6b/captures) · [Comparación de los OTA](firmware-hi-50-79.md)

| Comportamiento | Referencia pública / banco | Evidencia de HI-LAB-01 con 1.5.2 |
|---|---|---|
| Direccionamiento y tramas | A3, 0A, 08 y formato F7/CRC sustentados por capturas fijadas. El wrapper .79 en QEMU aceptó el fixture A3, devolvió las respuestas públicas 0A y 08 al byte y consumió la misma cola A3→0A. | Klippy registra TX a 0x01 y 0x41 y RX a 0x01 con CRC válido. Falta confirmar el mapa por revisión y contrastar con una captura directa. |
| Estado y sensores | CFS Open decodifica dos lecturas públicas con el banco. El simulador distingue estado de caja y llegada de filamento al cabezal. | Se ven cuatro posiciones y funciones de detección. 1.274 RX de estado 0x0A con seis bytes, frente a cuatro en el fixture anterior. El transporte y el decodificador aceptan la forma sintética. El parser .79 aceptó seis bytes en QEMU y derivó el sexto al campo interno slot_rfid_scrap. La fase 4.6 cotejó transformaciones y diagnóstico de la proyección pasiva. La interpretación de ranuras, los bytes 3 y 5 y los plazos físicos siguen pendientes. [Diferencial de fase 4.6](cfs-g32-152.md) |
| Identificación de materiales y RFID | La documentación pública señala lecturas de material y RFID para el conjunto de referencia. | La UI muestra materiales y las notas .79 citan correcciones de RFID y RGBA. El OTA agrega un binario RFID F018. Faltan payloads, formatos y efectos precisos en G30/G32. |
| Detección de filamento y relleno | El banco valida condiciones de cambio abstractas y lecturas conocidas sin motor. | Detección al insertar, detección al iniciar y rellenado automático visibles. Sin ensayo de agotamiento, sensores ni cambio automático. |
| Carga y descarga | Se reprodujeron formas conocidas de 10/11 como regresión pública. | **Extruir** y **Retraer** visibles. Secuencias, sensores, límites, errores y cancelación .152 siguen pendientes. |
| Errores y convivencia con servos | Se probaron timeout, desconexión, duplicados y direcciones competidoras de forma sintética. | Los tres wrappers vinculados a CFS/bus/servos cambiaron en .79. La unidad aportó logs de Klippy por Moonraker. Se observaron 934 TX a 0x41/0x0A, coherentes con el sondeo de steer. Falta una captura de bus con atribución y plazos. La convivencia física no está verificada. |

No se encontró declaración de soporte específico para 1.5.2 en el controlador comunitario fijado. La regresión añadida usa bytes públicos en dos wrappers de host, sin generar un nuevo juego atribuido a CFS .152. Para certificar métodos por versión, se requieren observaciones autorizadas y sanitizadas de una caja identificada, con tiempos y dirección de tráfico cuando existan. [Contrato de referencia](https://github.com/gitstonelabs/creality-cfs-klipper/blob/16309d8547215e8137b00e5037ea8ec61d6b2a6b/docs/protocol.md)

El cotejo de fase 4.4 verificó al byte los siete wrappers instalados frente a la OTA .79. Los ensayos offline del binario oficial de caja corresponden por hash al archivo instalado. La revisión física de caja y el comportamiento conjunto en el bus siguen sin validar. [Inventario SSH](evidencia-hardware.md).

La fase 4.7 añade el [inventario de llamadores y contratos](cfs-virtual-47.md), incluida la proyección diferencial posicional de 0x03 y el próximo trabajo pasivo en RFID.

[Informe y resumen anonimizado de logs de fase 4.2](evidencia-hardware.md)

La fase 4.8 documenta el [contrato nativo aislado de 0x02 y la matriz de observación](evidencia-hardware.md). El parser de 1.1.0.79 interpreta mapas textuales en el banco. La respuesta real de G32 1.5.2 y la ruta desde el lector de la impresora siguen pendientes.
