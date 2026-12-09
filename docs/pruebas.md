# Plan de pruebas

## Evidencia obtenida en esta entrega

| ID | Caso | Resultado |
|---|---|---|
| O1 | Validar CRC y sincronía con caso conocido, ruido, longitud inválida, CRC erróneo y fin truncado | Aprobado en pruebas unitarias. |
| O2 | Verificar orden de corte, retirada, llegada y purga. Inyectar timeout, bus caído, sensores contradictorios y emergencia | Aprobado en un modelo abstracto con eventos inyectados. |
| O3 | Crear y verificar manifiesto local, detectar archivo perdido, adicional o alterado, proteger manifiesto existente y verificar una restauración local | Aprobado con directorios temporales. |
| O4 | Procesar dos capturas públicas, registrar SHA y recuentos por dirección/función | Aprobado como análisis offline. No comprende ventanas de respuesta ni reproduce movimientos. |
| O5 | Ejecutar la suite del módulo CFS fijado, con mocks y bloqueo de E/S de dispositivos en el proceso | 468 pruebas aprobadas con Python 3.14 en Windows. |
| O6 | Verificar dos hashes de imágenes, checksums internos OTA y coincidencia de wrappers con Git | Aprobado en el análisis estático de V1.1.0.50. |

[Reproducción](../research/ejecucion.md)

## Próximas pruebas offline

| ID | Prioridad | Ensayo | Condición de aprobación |
|---|---|---|---|
| N1 | P0 | Validar diccionarios host–MCU con datos de referencia, mensajes válidos, errores y versión incompatible. | El candidato acepta solo el perfil reconocido. Reporta errores y completa la transición segura ante desconexión. |
| N2 | P0 | Replay temporal del bus compartido. Inyectar mensajes retrasados, duplicados, colisiones, truncados y respuestas asíncronas. | Plazo límite por transacción, dueño único y transición determinista a pausa o parada. |
| N3 | P0 | Mock de Klippy y de MCU con sensor térmico fuera de rango, lectura inmóvil, pérdida de ventilador, software bloqueado y parada. | Heaters y movimiento se inhiben o apagan según contrato. La parada se mantiene hasta recuperación explícita. |
| N4 | P0 | Datos de sondeo ruidosos, fin de carrera perdido, fallo de servo y agotamiento de recorrido. | Transporte y rutina de homing detienen o rechazan la operación antes de superar límites. |
| N5 | P1 | Moonraker, Fluidd y Mainsail contra objetos y jobs simulados. Exportaciones de Orca para una y varias herramientas. | Estado, carga, errores y selección de equipo correctos. Un estado de pausa/error es visible en ambos clientes. |
| N6 | P1 | Construcciones reproducibles, recuperación local, paquetes de versión incorrecta y corte simulado de actualización. | Hashes repetibles y reversión probada en fixture. Perfil desconocido rechazado. |
| N7 | P1 | Revisar macros y perfiles exportados tal como llegan, incluyendo dependencias y rutas de error. | Todos los comandos críticos tienen causa, límite, respuesta y prueba trazables. |

## Ensayos físicos sujetos a autorización

1. Realizar línea base original y exportar logs. Registrar revisión, versiones y estado inicial.
2. Ensayar comprobaciones pasivas y de parada con ruta de recuperación preparada. Definir límites, instrumentos y criterios de aceptación específicos a partir de la unidad y las fuentes.
3. Realizar cambios en el host de uno en uno, con observación local. Verificar primero movimiento, finales, sonda y control térmico bajo un programa supervisado. Registrar activación de protecciones y prueba de rollback.
4. Verificar carga simple, liberación del sensor de ruta, corte y purga con una caja antes de impresión monocolor con CFS y multicolor. Ensayar recuperación de atasco bajo supervisión.
5. Repetir ciclos y comparar líneas base. Registrar condiciones, versión exacta, logs y resultado de cada caso. Detener ante discrepancia de sensor, pérdida de enlace, sobretemperatura, colisión, reinicio inesperado o condición fuera del plan.

Una aprobación offline no autoriza pasar a hardware. La unidad de producción se mantiene fuera de las pruebas.

## Resultados adicionales de fase 2

Se agregaron 20 pruebas propias de selección reversible, integración con el llamador original, replay, fallos de comunicación y sensores, y lectura de exportaciones. Consultar el [progreso](../PROGRESS.md) para los resultados y el [contrato virtual](transporte-virtual.md) para su alcance. Los ensayos físicos de esta matriz siguen pendientes.
