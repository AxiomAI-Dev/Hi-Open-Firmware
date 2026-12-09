# Comparación de Klipper original y Creality Hi

## Base histórica verificada

El commit de importación en Creality, `1f002fe57154176cde828d6fc5d5813c0049eabd` y tag `V1.1.0.50`, tiene como padre `9b60daf62dd7c02164c53f2baa72e3e6c8af441f`. Este commit existe en Klipper original, donde se identifica como `v0.11.0-41-g9b60daf62`. El diff padre→importación contiene **423 archivos cambiados**. Los grandes directorios de SDK y ejemplos pesan en el total de líneas. De importación a `main` fijado solo cambió el README. Klipper moderno fijado tiene 1.602 commits desde esa base y se usa como referencia de capacidades actuales. [Objeto base](https://github.com/Klipper3d/klipper/commit/9b60daf62dd7c02164c53f2baa72e3e6c8af441f) · [Importación](https://github.com/CrealityOfficial/Hi_Klipper/commit/1f002fe57154176cde828d6fc5d5813c0049eabd) · [Diff reproducible](diff-klipper.txt)

## Modificaciones por capa

| Capa | Evidencia en la publicación | Implicación |
|---|---|---|
| Host y MCU | Cambios en `klippy/mcu.py`, `serialhdl.py`, `msgproto.py`, `clocksync.py`, `reactor.py`, `toolhead.py` y `stepper.py`. En C cambian comandos, serialización, temporización, disparos y periféricos. | Comparar diccionarios, mensajes y comportamiento durante pérdida de comunicación antes de cambiar Klippy. |
| Configuración y arranque | Perfil `F018_CR4NU200360C20`, variantes de fábrica, macros de arranque, sensorless, CFS y parámetros de servos. La imagen OTA añade servicios y perfiles de producto. | Hay contratos entre configuración, macros, servicios y objetos Klipper. Inventariar includes y preferencias antes de migrar. |
| Movimiento y sondeo | Se añaden `prtouch_v2/v3`, `z_align`, `io_remap`, controles de fin de carrera/TMC y `motor_control`. Se modifican `homing`, `probe`, `bed_mesh` y cinemática. El código del fork mantiene M112, shutdown y valores de apagado MCU. | Paridad de sonda Z, protección de servos, límites y reintentos es condición de banco. Adaptación de malla se puede estudiar separada del sondeo. |
| Temperatura y ventilación | `verify_heater.py` añade códigos de error, lleva objetivos a cero e invoca shutdown. `heater_bed.py` añade límites de objetivo y calibración de potencia. Cambian `heaters.py` y ventiladores. | Conservar límites efectivos por variante, corte por fallo y supervisión. Verificar la cama antes de cualquier migración. |
| CFS y periféricos | Se añaden `box`, `serial_485`, `filament_rack`, `auto_addr`, `external_material` y auxiliares C/CFFI. El perfil incluye comandos para carga, retirada, limpieza y sensores. | Existe acoplamiento con el bus RS485 y la electrónica de movimiento. Reemplazo por componente con arbitraje único. |
| Destinos y construcción | Se añaden fuentes y SDK GD32/AT32, defconfigs F018, objetos precompilados y datos de placa. | Separar toolchain y código propio. La coincidencia de familia de MCU por sí sola no establece una imagen válida. |
| Aplicación y distribución | La imagen OTA confirma servicios Linux e incluye Klippy, Moonraker del fabricante, utilidades de actualización y scripts de arranque. | El repo del fork cubre una parte del sistema operativo distribuido. El código del producto completo requiere un inventario adicional. |

[Árbol publicado](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50) · [Mapa de compilados](dependencias-compiladas.md) · [Inventario estático de rootfs](rootfs-oficial.json)

## Qué reutilizar

- **Ya disponible en el ecosistema**. API/webhooks de Klippy y Moonraker, interfaz Fluidd/Mainsail, perfiles Orca, malla adaptativa, exclusión de objetos y gestión multiimpresora. Cada integración requiere comprobar el contrato de la versión concreta. [Moonraker](https://moonraker.readthedocs.io/en/latest/) · [Klipper Bed Mesh](https://www.klipper3d.org/Bed_Mesh.html#adaptive-meshes)
- **Adaptación con evidencia parcial**. Módulo CFS y transporte abierto, sonda y control FOC de la referencia comunitaria. Evaluar reproducibilidad, diferencias de revisión, condiciones y fallos antes de reemplazar. [Protocolos](protocolos.md)
- **Trabajo nuevo o pendiente de fuente**. Contratos completos MCU y host, métodos privados incompletos, objetos de seguridad/remapeo y alineado, firmware de periféricos, entorno de recuperación y servicios de aplicación con equivalente aún por determinar. [Mapa](dependencias-compiladas.md)
