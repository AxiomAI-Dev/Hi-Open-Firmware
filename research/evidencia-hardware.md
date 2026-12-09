# Evidencia pública y límites

La referencia de trabajo es Creality Hi/Hi Combo con familia F018, firmware de host 1.1.0.79 y CFS G32 1.5.2. El proyecto contrasta documentación pública, código y artefactos oficiales con resultados agregados de observaciones autorizadas. Esta copia pública contiene evidencias técnicas y procedimientos reproducibles sin publicar datos individuales, registros originales, configuraciones de una unidad, fotografías, respaldos, credenciales ni metadatos privados.

| Tema | Hallazgo publicable | Límite |
|---|---|---|
| Configuración y componentes | El perfil contiene MCU principal, de cabezal, de cama y Linux. Hay contratos entre Klippy, firmware periférico, CFS y servicios de fábrica. | Una familia de software o un diccionario oficial no identifica la revisión física ni la versión instalada en cada unidad. |
| Observaciones CFS | En una prueba pasiva se observó una transición reversible en el cuarto byte de `0x03` al retirar y reinsertar filamento sin RFID en la cuarta ranura. Se observaron respuestas de estado `0x0A` G32 de seis bytes. | Quedan pendientes otras ranuras, las respuestas RFID y la atribución física de estados ambiguos. |
| Steer | Se observó la consulta `0x41/0x0A` en registros. El contrato de solicitud se cotejó en el banco. | Los registros estudiados no establecen el contenido de una respuesta física. |
| MCU en QEMU | La MCU principal virtual completó identificación con el diccionario oficial y el reloj inicial. El banco observó la transición nativa a apagado ante el mensaje correspondiente. | El arranque general se detiene antes de identificar el cabezal. Quedan abiertas las diferencias de versión y los enlaces restantes. |
| Recuperación | La OTA contiene destinos A/B y un componente de arranque compartido. El laboratorio verifica archivos y modela cortes y restauración. | El requisito de restauración física en un equipo independiente compatible sigue abierto. |

[Perfil y hardware](../docs/hardware.md) · [Protocolos CFS](cfs-g32-152.md) · [Ensayos de MCU](virtual-mcu-415.md) · [Recuperación](../docs/hi-open-recovery.md)
