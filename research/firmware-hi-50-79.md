# Creality Hi F018 · firmware 1.1.0.50 y 1.1.0.79

## Fuente y verificación

El catálogo público de Creality Cloud devuelve la versión 1.1.0.79 para **Hi Series → Creality Hi (F018)** y familia **CR4NU200360C20**, variante multicolor. La publicación es del 13 de noviembre de 2026. Su campo de tamaño indica 125.784.576 bytes. Las notas describen mejoras de nivelación automática, correcciones de reconocimiento RFID y soporte para filamentos RGBA. La página corporativa consultada sigue mostrando 1.1.0.60, lo que explica la discrepancia entre canales. [Catálogo de Creality Cloud](https://www.crealitycloud.com/downloads/firmware/hi-series/Creality-Hi) · [Descargas corporativas](https://www.creality.com/download/creality-hi-combo)

El archivo descargado del CDN de Creality coincide con el tamaño del catálogo. SHA-256 calculado `7064aca7080ac94c5021836431fcd80e16bebe80ed05ea39e5e5e3557455bf9d`. El MD5 calculado coincide con el identificador del objeto en la URL. Los cuatro MD5 internos del contenedor también coinciden. La comprobación acredita la integridad de los bytes inspeccionados y su procedencia del CDN. Queda sin verificación independiente una firma digital del fabricante. El firmware se leyó estáticamente. [Imagen oficial 1.1.0.79](https://file2-cdn.creality.com/file/e9119338edb4f75fb011236b04627a8d/CR4NU200360C20_ota_img_V1.1.0.79.img)

| Componente | 1.1.0.50 → 1.1.0.79 |
|---|---|
| Klipper empaquetado | Identificador `ec5fa7da9` → `526c341`. Cambiaron `klippy.py`, `mcu.py` y `serialhdl.py`. `msgproto.py` y el helper C comparado coinciden al byte. |
| Python y dependencias | Python `3.9.12-1` en ambos. El ejecutable de Python y la biblioteca CPython comparada coinciden. Moonraker `dde9bcc` y SWUpdate `2019.11-5` conservan versión declarada. Las listas `Depends` de esos paquetes y de Klipper coinciden. Se trata de los metadatos y archivos seleccionados. |
| Extensiones cambiadas | `box_wrapper`, `motor_control_wrapper` y `serial_485_wrapper` tienen hashes diferentes. En las tres permanecen la clase ELF32 ARM, flags, dependencias dinámicas y exportaciones seleccionadas. Una ABI visible igual no establece lógica idéntica. |
| Extensiones iguales y añadidas | `filament_rack_wrapper`, `prtouch_v2_wrapper` y `prtouch_v3_wrapper` coinciden al byte. En .79 aparece `steer_wrapper.cpython-39.so` y una sección `[steer]` en el perfil F018. La fase 4.1 documenta el llamador de timelapse y el transporte compartido. [Inventario steer](dependencias-compiladas.md#steer_wrapper-en-hi-11079) |
| Firmware de periféricos | Las imágenes F018 comunes de placa principal, cabezal y servos coinciden. El conjunto .79 agrega un binario RFID F018 y un binario con manifiesto bajo `fw/ccl/`. No consta que todos estén instalados en la unidad. |
| CFS | El manifiesto mantiene las dos ramas de arranque de caja G30/G32 y cambia la aplicación de `cfs0_000_113` a `cfs0_000_152`. Se reemplazaron los dos BIN correspondientes. |
| Configuración F018 | Cambiaron `printer.cfg` (secciones `output_pin fanp0` y `steer`), `motor_control.cfg` (`motor_control`) y `gcode_macro.cfg` (G29, M106, PRINT_TEMP_SET y SET_PIN). `box.cfg`, `factory_printer.cfg`, `printer_params.cfg` y `sensorless.cfg` comparados coinciden. La imagen no contiene la configuración efectiva de HI-LAB-01. |
| OTA y arranque | Conserva miembros CPIO y lógica de destinos kernel/rootfs A/B, además de actualización `awuboot`. El descriptor difiere solo en la versión. Cambiaron los bytes de bootloader, kernel y rootfs. No se verificó un rollback ni una imagen completa de rescate .79. |

La unidad muestra 1.1.0.79. El catálogo vincula este paquete a la familia de placa indicada. La fase 4.4 verificó los siete hashes de extensiones instaladas e identificó la familia por Device Tree. Sigue pendiente la revisión física. [Inventario SSH de HI-LAB-01](evidencia-hardware.md) [Comparación por ruta y SHA-256](firmware-hi-50-79.json) · [Identidad observada](evidencia-hardware.md)

## Reproducir

Con la imagen del enlace oficial guardada en el directorio ignorado de imágenes, usar el entorno de análisis de fases anteriores.

```powershell
python tools/inspect_ota.py upstream/official-images/CR4NU200360C20_ota_img_V1.1.0.79.img --output local/phase4/ota79.json --export-rootfs upstream/official-images/rootfs-v1.1.0.79.squashfs
python tools/compare_hi_firmware.py --old-rootfs upstream/official-images/rootfs.squashfs --new-rootfs upstream/official-images/rootfs-v1.1.0.79.squashfs --old-ota-report research/ota-oficial.json --new-ota-report local/phase4/ota79.json --output research/firmware-hi-50-79.json
```

La opción de exportación de rootfs requiere un nombre de destino nuevo.
