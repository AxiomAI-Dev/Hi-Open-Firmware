# RS485 fase 3 · alcance funcional y arquitectura

El adaptador del shim conserva la consulta síncrona usada por el código publicado. El planificador del banco aporta operaciones asíncronas con un ticket, cola FIFO acotada, plazo de respuesta, cancelación, envío sin espera, observadores, consultas periódicas y un reintento explícito para las consultas de lectura `08` y `0A` cuya forma está documentada. La consulta de tabla A3 de la caja 1 tiene además el presupuesto nativo observado de cinco intentos. Estas capacidades de laboratorio tienen nombres propios donde falta evidencia del contrato nativo.

| Capa | Responsabilidad verificada |
|---|---|
| Trama | Valida cabecera, longitud y CRC. El scanner conserva los offsets y bytes de los BIN publicados. En el banco, se reúnen fragmentos hasta el fin de una entrega virtual, con límite para fragmentos pendientes. |
| Planificador | Propietario único del medio, una operación en vuelo, FIFO y capacidad acotada contando la operación activa. Observadores en orden de registro. Los callbacks se llaman sin retener el bloqueo de cola y una excepción se contabiliza sin interrumpir el resto. |
| Transporte | La interfaz separa envío, recepción, reloj y estado. El medio en memoria recibe intercambios del replay o un escenario sintético. Puede inyectar fragmentos, retrasos, duplicados y pérdida de enlace. El shim sigue requiriendo una instancia de banco. |
| Integración | El CFS comunitario fijado usa el parser y las lecturas originales de estado de caja y hardware sobre el adaptador abierto. El cargador y los llamadores públicos también se prueban con escenarios registrados o sintéticos. |

Cada envío virtual tiene una marca de origen que permite rechazar duplicados tardíos de una operación anterior, incluso si dirección y función coinciden. Esta marca procede del simulador. No existe un campo equivalente identificado en el protocolo del cable. Un error definitivo o una cancelación en vuelo inhibe la sesión. La recuperación virtual es explícita, vacía los eventos pendientes y replantea las consultas periódicas. Una pérdida de enlace se recupera por el mismo mecanismo de laboratorio. El paro enclavado exige una sesión nueva. El reloj de la simulación y estos criterios de recuperación carecen de equivalencia física demostrada.

## CFS Open y coexistencia

Se reutilizan `get_box_state`, `get_hardware_status` y `parse_message` del commit comunitario fijado. La integración omite la construcción que abre el serial y expone solo esas lecturas. El estado de caja y las señales del cabezal siguen representando observaciones distintas. La prueba combina bytes de dos lecturas públicas con el shim original, la cola y el medio virtual. También se verifica la ausencia de respuesta.

Las rutas de inicialización y asignación completa, colisiones eléctricas, notificaciones simultáneas con respuestas indistinguibles, RFID de CFS, corte, engrane, alimentación, retracción, purga, control de servos y arranque del Klippy completo siguen fuera de la integración virtual de fase 3. Algunas tienen código abierto en el controlador comunitario, pero dependen de contratos físicos y de coordinación aún pendientes. La prueba de competencia de direcciones y funciones usa un solo emisor virtual y fuentes de respuesta intercaladas. [Especificación y capturas públicas](https://github.com/gitstonelabs/creality-cfs-klipper/tree/16309d8547215e8137b00e5037ea8ec61d6b2a6b)

## Criterios de validación

Los dos BIN públicos ya se usaron en fase 2. Se conservan como regresión, con 730 pares reproducidos de siete funciones, y no constituyen una muestra independiente. La integración con el controlador CFS añade dos lecturas decodificadas de ese material. Los ensayos sintéticos, mantenidos aparte, comprueban límites de cola, filtrado, FIFO, fragmentación incompleta, concurrencia con hilos y la respuesta segura ante fallos. Su evidencia es de comportamiento del código, sin atribuir temporización o equivalencia al CFS real. [Replay anterior](../research/cfs-fase2.md) · [Pruebas de fase 3](../tests/test_phase3.py)
