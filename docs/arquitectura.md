# Arquitectura técnica propuesta

## Decisión inicial

Mantener placa, cabezal, cama, servos, sensores y CFS originales. El primer candidato cambia solo componentes del host con compatibilidad y reversión demostrables. La línea base conserva las MCU, firmware periférico, secuencias de seguridad y controles de potencia. La máquina de producción permanece con firmware estable.

| Componente | Responsabilidad | Contrato y mecanismo de error |
|---|---|---|
| Host Klippy fijado por perfil | Cinemática, heaters, homing, malla y parada. El primer perfil parte del árbol Hi. | Igualar los eventos, estados y comandos de seguridad observados. Cerrar ante diccionario no reconocido, desconexión o versión no evaluada. |
| Transporte de MCU | Enlaces separados a placa, cabezal, cama y MCU Linux según perfil. | Registrar SHA de diccionarios, orden de arranque, temporización, límites y shutdown. Nunca enviar comandos desconocidos. |
| Servicio de bus RS485 | Un dueño del dispositivo, con colas acotadas, prioridad de protección, arbitraje y diagnóstico. | Contexto por transacción, validación de longitud/CRC, dirección y función, y descarte de respuestas tardías. Una transacción vencida se diagnostica antes de considerar repetir una acción física. |
| Control de CFS | Orquestar corte, retirada, carga, purga, confirmaciones y pausa. | Priorizar el estado físico del sensor del cabezal, confirmar corte y ruta despejada, medir plazos. El modelo offline define orden y abortos. |
| Moonraker y clientes | Una instancia lógica por impresora, socket Unix de Klippy, API para Fluidd y Mainsail y carga desde OrcaSlicer. | Separar almacenamiento, sesión y selección de impresora. Validar contratos con un socket simulado. Exigir confirmación de destino en operaciones de impacto. |
| Diagnóstico | Exportar estado, versiones, fallos, temporización y trazas sanitizadas. | Eventos estructurados por subsistema y correlación temporal. Capturas y credenciales quedan locales. |
| Construcción y recuperación | Manifiesto por revisión y versión, dependencias fijadas, paquete firmado cuando exista un método compatible y prueba de restauración. | Promoción del paquete tras dos construcciones comparadas y rollback en banco. Bloquear si la revisión o las imágenes de reversión no coinciden. |

[Protocolo Klipper](https://www.klipper3d.org/Protocol.html) · [Moonraker](https://moonraker.readthedocs.io/en/latest/) · [Fluidd](https://docs.fluidd.xyz/) · [Mainsail](https://docs.mainsail.xyz/) · [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer/wiki)

## Compatibilidad de Moonraker

La versión moderna fijada exige Python 3.10 o posterior. La imagen oficial V1.1.0.50 inspeccionada trae Python 3.9 y un paquete Moonraker con identificador de una base antigua. El primer puente se prueba con Klippy simulado. La elección entre un runtime separado, una versión compatible o una actualización del entorno del host se toma tras medir recursos y verificar el socket de la versión exacta. [Dependencias Moonraker](https://github.com/Arksine/moonraker/blob/6a4006717457dd2162eace93324608e6878d5dbb/pyproject.toml) · [Evidencia de la imagen](../research/rootfs-oficial.json)

## Optimización después de medir

Medir en frío y en caliente el reparto de tiempos entre homing, limpieza, malla, calentamiento y carga. Comparar malla de fábrica y malla adaptativa nativa de Klipper con idénticos sensores y límites. Para CFS, comparar tiempo de cambio, gramos de purga, contaminación de color, atascos y falsos positivos por par de materiales. Mantener criterios de calidad dentro de la muestra. Medir mallas, homing y purga de manera separada antes de combinarlos. [Malla adaptativa upstream](https://www.klipper3d.org/Bed_Mesh.html#adaptive-meshes)
