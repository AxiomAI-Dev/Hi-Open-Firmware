# Identificación, respaldo y recuperación

## Identificación no destructiva

Completar una ficha por unidad con autorización expresa, empezando por inspección visible de la unidad de banco. Usar alias locales para proteger identificadores. Fotografiar las pantallas de información y las etiquetas accesibles sin desmontaje. Registrar campos no visibles como desconocidos. La producción queda fuera de las pruebas y se identifica por separado si su propietario lo autoriza.

| Campo | Hi Combo de banco | Hi Combo de producción |
|---|---|---|
| Modelo y etiqueta visible | Pendiente | Pendiente |
| Versión UI y firmware host | Pendiente | Pendiente |
| Revisión de placa, cabezal y cama | Pendiente | Pendiente |
| Versiones de MCU y modelo/revisión CFS | Pendiente | Pendiente |
| Perfil eléctrico según etiqueta y documentación | Pendiente | Pendiente |
| Alias local de equipo y evidencia | Pendiente | Pendiente |
| Fecha, operador y método | Pendiente | Pendiente |

Con la impresora en reposo, documentar la información accesible en pantalla. Con autorización separada, exportar logs mediante el menú oficial a un USB de captura y copiar los archivos al equipo local. Leer solo datos que la unidad ya expone. Si requiere habilitar acceso adicional, abrir la máquina o intervenir el bus, definir esa acción por separado. [Exportación oficial de logs](https://wiki.creality.com/en/cr-series/creality-hi/export-log)

## Respaldo antes de un ensayo autorizado

1. Para la unidad de banco, preservar logs, versiones, estado observado, calibraciones y configuración completa cuando exista un medio de lectura autorizado. Preferencias, macros, material y archivos de usuario se inventarían en categorías separadas. Proteger secretos y conservar una referencia redactada.
2. Conservar dos copias en soportes distintos. Exportar a un directorio local estable, con archivos regulares y sin enlaces, comprobar archivos requeridos contra la ficha y generar el manifiesto fuera de ese directorio. Verificar ambas copias.
3. Registrar junto al manifiesto el origen, revisión, fecha, herramienta, permisos conservados, ruta original de cada conjunto e información necesaria para reconstruir enlaces y metadatos. Un manifiesto SHA-256 verifica archivos de la copia exportada. La completitud requiere un inventario de origen y validación independiente.
4. Practicar restauración local a un directorio de ensayo y comparar con el manifiesto. Verificar los archivos de restablecimiento oficiales y confirmar con soporte qué cubren para esa revisión. Guardar la secuencia de recuperación y el criterio de suspensión antes de autorizar la prueba.

```powershell
python -m tools.backup_manifest create local/banco/copia local/banco/manifiesto.json
python -m tools.backup_manifest verify local/banco/copia local/banco/manifiesto.json
```

## Mecanismos oficiales observados

| Mecanismo | Evidencia | Condición y límite |
|---|---|---|
| Actualización de pantalla y OTA | Manual oficial y paquete CPIO con `sw-description`, `uboot`, `kernel`, `rootfs`, `cpio_item_md5`. Se observaron destinos de kernel/rootfs A/B y un bloque `awuboot`. | Los destinos A/B del paquete no prueban reversión automática ni compatibilidad de downgrade. El bootloader, versión y recuperación requieren estudio adicional. |
| Restablecimiento desde USB | Guía oficial para fallos en los que la pantalla de inicio no carga pero el sistema aún puede reconocer y montar USB. Indica pérdida de datos, logs e historial. | Procedimiento destructivo que cancela preferencias y datos. Requiere respaldo y aprobación específica. |
| Imagen de recuperación T113 | GitHub publica una imagen distinta de la OTA. Cabecera observada `IMAGEWTY`, nombre con `t113_i_linux`. | Descarga y hash verificados. Herramienta, correspondencia con placa, requisitos y cobertura de recuperación están pendientes. El README Git enlaza una guía de K2 Plus. Confirmar con soporte la ruta propia de Hi antes de usarla. |
| Firmware de MCU y periféricos | La OTA trae el script `mcu_update` y referencia utilidades de fabricante para enlaces internos. | Verificar si una actualización oficial provoca cambios de MCU en la combinación concreta y cómo revertirlos. |

[Manual oficial](https://wiki.creality.com/en/cr-series/creality-hi/user-manual) · [Restablecimiento USB oficial](https://wiki.creality.com/en/cr-series/creality-hi/factory-reset-usb) · [Descargas Hi Combo](https://www.creality.com/download/creality-hi-combo) · [Activos V1.1.0.50](https://github.com/CrealityOfficial/Hi_Klipper/releases/tag/V1.1.0.50) · [Metadatos de OTA](../research/ota-oficial.json)

| Imagen oficial de referencia | Tamaño en bytes | SHA-256 verificado |
|---|---:|---|
| `CR4NU200360C20_ota_img_V1.1.0.50.img` | 125915648 | `1bbc46da6bcc26f8152f278dd546f97339a843b63b584a6b78fd3f227391a89d` |
| `t113_i_linux_CR4NU200360C20_uart0_V1.1.0.50.img` | 253291520 | `192e415a32ef9c03c6f94895ec6f8a49c5048eb94dba00baa95be8df02a3efe5` |

## Decisión de recuperación

- **Host arranca**. Tras autorización, revisar estado y logs. Volver al conjunto host respaldado únicamente con un método revisado para la unidad, confirmar versiones, archivos y arranque.
- **Host inestable, USB disponible**. Preservar lo que pueda exportarse y evaluar el restablecimiento oficial según el estado y la pérdida de datos aceptada.
- **Host no arranca o faltan servicios de recuperación**. Detener ensayos. Confirmar con soporte la herramienta y la imagen aplicables al modelo exacto y la revisión. Obtener autorización adicional y verificar que exista una vía de recuperación para las MCU si fueron afectadas.
- Tras recuperación, verificar configuración, sensores, homing, verificación térmica, parada y CFS en etapas supervisadas. Conservar registro y evidencia. La comprobación de hashes de esta entrega se hizo fuera de cualquier impresora.
