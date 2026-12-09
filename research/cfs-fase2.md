# CFS Open · replay y reglas de evidencia

## Trama, direccionamiento y errores

| Elemento | Evidencia disponible | Uso en la fase 2 |
|---|---|---|
| Cabecera y CRC | Perfil, código abierto de auto-address y capturas públicas de Hi F018. La trama empieza con `F7`. La longitud abarca estado hasta CRC. CRC-8/SMBUS cubre longitud, estado, función y datos. | Lectura con validación y posiciones de bytes. CRC válido aporta integridad estructural para una candidata. |
| Direccionamiento | La referencia usa una caja con dirección de controlador y selección de ranuras en el payload. El código oficial declara grupo para cajas, motores y tensores además del broadcast global. | Los patrones operativos seleccionados se limitan a direcciones de caja 1–4. La prueba con broadcast y un competidor del bus es sintética, con respondedores declarados por el escenario. |
| Estados y sensores | En la documentación comunitaria `0x0A` señala estado de caja y `0x08` lee estado de hardware. La señal de caja por sí sola no acredita que el filamento llegó al cabezal. Se documenta el estado del buffer en `0x05` con una revisión de captura posterior. | Se conservan tramas de eventos y tráfico no emparejado. El modelo de cambio distingue cortador, llegada, retirada y purga mediante muestras independientes. |
| Convivencia | El repositorio de referencia documenta otros consumidores, incluidos servos y direcciones de otro dispositivo. Coincidencias de código de función entre dispositivos son observables. | La coincidencia de dirección y función, el formato y la propiedad exclusiva evitan aceptar una respuesta de un dispositivo distinto en los casos ensayados. Colisiones eléctricas, direcciones en conflicto y equivalencia en sistema real siguen abiertas. |
| Temporización y errores | Los BIN públicos de esta fase contienen bytes crudos sin timestamps ni metadatos por dirección de transmisión. El código de auto-address tiene plazos explícitos. La documentación comunitaria reporta otros plazos para operaciones y fallos observados. | El replay usa el orden original y reloj sintético de 10 ms por intercambio. Las pruebas simulan retraso, desconexión, CRC y respuesta incorrectos. No se deriva del BIN la latencia de hardware ni se adopta un plazo para la máquina. |

[Fuente oficial de auto-address](https://github.com/CrealityOfficial/Hi_Klipper/blob/V1.1.0.50/klippy/extras/auto_addr_wrapper.py) · [Especificación comunitaria fijada](https://github.com/gitstonelabs/creality-cfs-klipper/blob/16309d8547215e8137b00e5037ea8ec61d6b2a6b/docs/protocol.md) · [Análisis previo](protocolos.md)

## Comparación con capturas

El modo pasivo reproduce todas las tramas con sus offsets y bytes originales. Además, el modo comparativo entrega el primer frame de pares candidatos al shim original con el wrapper abierto. Selecciona pares contiguos sin ruido intermedio, byte de estado `FF` en la solicitud y `00` en la respuesta, misma dirección/función y tamaños documentados. Esta selección muestra coherencia estructural con la especificación. No permite atribuir causalidad a tramas crudas. En `0x10` se selecciona exclusivamente el ACK vacío. Se retienen mensajes y respuestas de otras formas en el replay pasivo. Una prueba adicional toma la consulta `A3` y su respuesta de los offsets 22783/22789 y ensaya el llamador público de Creality.

| Función | Interpretación de la fuente comunitaria para las formas seleccionadas | Pares reproducidos |
|---|---|---:|
| `04` | Modo de la caja, ACK vacío | 10 |
| `08` | Estado de hardware, respuesta de un byte | 11 |
| `0A` | Estado de caja, respuesta de cuatro bytes | 682 |
| `0D` | Pre-carga, ACK vacío | 6 |
| `0F` | Motor de conexión, ACK vacío | 3 |
| `10` | Fase de carga, solo ACK vacío | 12 |
| `11` | Fase de retirada, ACK vacío | 6 |

En la captura de buffer, las **331** tramas válidas concatenadas reproducen todo el archivo byte a byte, con **46** pares candidatos. En la de cambios de herramienta, se reproducen **5.324** tramas y **684** pares. Los **408** bytes fuera de tramas aceptadas quedan contabilizados. Las dos capturas mantienen exactamente los resultados del parser de fase 1. En total, **730** pares coinciden al byte a través del shim. [Resultados registrados](cfs-replay-fase2.json) · [Capturas originales](https://github.com/gitstonelabs/creality-cfs-klipper/tree/16309d8547215e8137b00e5037ea8ec61d6b2a6b/captures)

```powershell
python -m tools.replay_cfs upstream/creality-cfs-klipper/captures/buffer_test_20260520_022430.bin
python -m tools.replay_cfs upstream/creality-cfs-klipper/captures/cfs_toolchange_capture_20260520_013844.bin
```

`--transcript <ruta>` guarda JSONL con bytes y offsets en un archivo nuevo. Para capturas propias, mantener el archivo y el transcript dentro del directorio local ignorado por Git.
