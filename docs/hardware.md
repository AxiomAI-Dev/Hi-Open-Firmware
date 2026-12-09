# Hardware de referencia

Los datos siguientes describen artefactos públicos de Creality y la unidad de referencia de la comunidad. Falta verificar correspondencia con las dos unidades del propietario.

| Elemento | Evidencia verificada | Alcance y pendiente |
|---|---|---|
| Host Linux | El nombre de la imagen de recuperación incluye `t113_i_linux`. La OTA se identifica como T113, e incluye binarios ARM32, CPython 3.9, Klippy y Moonraker. La familia Allwinner T113 integra Cortex-A7. | Confirma el destino publicado. Registrar revisión y arquitectura efectiva a partir de inventario autorizado de la unidad. |
| Principal | El defconfig `F018_mcu0_110_G32` selecciona GD32F303xE. El perfil `[mcu]` usa `/dev/ttyS2` a 230400. | Evidencia de la publicación, con firmware `mcu0_020_000` en el tag. Faltan revisión de placa, topología eléctrica y diccionario en ejecución. |
| Cabezal | El defconfig `F018_noz0_110_G30` selecciona GD32F303xB. El perfil `[mcu nozzle_mcu]` usa `/dev/ttyS3` a 230400. | Firmware `noz0_019_000` publicado. Faltan identificación y mapeo de revisión. |
| Cama | El defconfig `F018_bed0_110_G21` selecciona GD32E230x8. El perfil `[mcu bed_mcu]` usa `/dev/ttyS4` a 230400. | Falta determinar firmware efectivo, potencia y revisión. El perfil tiene controles térmicos adicionales respecto de upstream. |
| MCU Linux | `[mcu rpi]` declara `/tmp/klipper_host_mcu`. El rootfs incluye el servicio y binario `klipper_mcu`. | El nombre lógico rpi corresponde al perfil. El host publicado se identifica como T113. |
| Mecánica y sensores | Perfil `cartesian`, sondeo por contacto PRTouch v3, finales de carrera, termistores y sensores de filamento. La guía oficial documenta galga, cuchilla y finales de carrera reemplazables. | Conservar estos componentes. Verificar configuración efectiva y límites de seguridad por unidad. |
| CFS y buffer | Manual oficial muestra el enlace marcado 485. Perfil `[serial_485 serial485]` en `/dev/ttyS5` a 230400. El repositorio externo documenta Hi F018 con un CFS v1 y registra tráfico. | Confirmar modelo de CFS, versión, presencia de buffer y revisión. La compatibilidad de otras variantes, varias cajas y secuencia de arranque sigue abierta. |
| Servos X/Y | La referencia comunitaria registra servos FOC X/Y en el bus compartido de su Hi. El perfil oficial incluye `motor_control.cfg`. | Sin identificación propia de direcciones, propiedad física del bus ni variantes. |
| Pantalla, cámara y RFID | Manual y guía oficial muestran piezas y funciones. Los repositorios comunitarios documentan partes de la comunicación. | Interfaz, firmware y dependencia de procesos Linux pendientes. |

[Perfil F018 oficial](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50/config/F018_CR4NU200360C20) · [Defconfigs F018](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50/src/configs) · [Allwinner T113](https://www.allwinnertech.com/index.php?a=index&c=product&id=106) · [Manual Hi/Hi Combo](https://wiki.creality.com/en/cr-series/creality-hi/user-manual) · [Estado de la referencia comunitaria](https://github.com/gitstonelabs/creality-klipper-unlocked/blob/db0990b488dfb64fdcc0c99e89c31b3fc2872dfa/docs/STATUS.md)

## Criterio para incorporar datos

Un pin, polaridad, tensión, función de seguridad o límite solo entra a un perfil después de confirmar su procedencia y su revisión. Los puertos y velocidades aquí son valores del perfil publicado. Las versiones de placa y firmware se dejan como desconocidas hasta completar la [ficha de identificación](respaldo-recuperacion.md).
