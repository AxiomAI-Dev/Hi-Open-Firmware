# Hi Open Recovery · archivos locales y banco virtual

Hi Open Recovery verifica copias e imágenes y genera un plan de análisis. El paquete solo lee archivos ordinarios. Rechaza dispositivos, enlaces, rutas UNC y mapeos Windows de red. Su única salida persistente directa es el manifiesto que el usuario decide crear fuera de la copia. El laboratorio usa bytes en memoria. [Detección de unidades de red en Windows](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdrivetypew)

## Uso local

~~~powershell
python -m recovery inventory <carpeta-de-respaldo> <manifiesto-nuevo.json>
python -m recovery verify <carpeta-de-respaldo> <manifiesto.json>
python -m recovery image <archivo-ota.img>
python -m recovery plan <carpeta-de-respaldo> <manifiesto.json> <archivo-ota.img> --profile F018 --family CR4NU200360C20
python -m recovery lab
python -m unittest discover -s tests -p test_recovery.py -v
~~~

El manifiesto registra ruta relativa, longitud y SHA-256 de cada archivo. Mantener el inventario y las copias privadas fuera de Git y OneDrive. El verificador distingue cambios, archivos ausentes y archivos inesperados. La cobertura se evalúa por categorías declaradas:

- `images/emmc-user.bin` o `metadata/partition-table.json` junto con `partitions/<alias>.bin` para **cada** alias de la tabla.
- Directorios `boot-regions/`, `config/`, `calibrations/`, `factory/`, `mcu/main/`, `mcu/bed/`, `mcu/toolhead/` y `cfs/` para agrupar evidencia de esas categorías. La presencia y el hash de un archivo acreditan inventario local. La semántica de la captura, la completitud interna y la suficiencia de los datos para una restauración requieren revisión independiente.
- La lista de imágenes fija SHA-256 y tamaño de las OTAs .79 y .50 y de la referencia completa .50. Reconocer una imagen identifica el artefacto de catálogo. El perfil, familia y revisión declarados se evalúan aparte. Los tamaños de los miembros kernel/rootfs .79 se comparan con el límite conservador obtenido de los KiB reportados. El tamaño de las regiones reales deberá confirmarse byte a byte antes de diseñar cualquier escritura.

Códigos de salida 0 para operación satisfactoria, 1 para respaldo incompleto o imagen sin verificar, 2 para entradas inválidas y 3 para el plan físico bloqueado. El plan solo informa y mantiene el bloqueo físico aun si imágenes e inventario coinciden.

## Banco y matriz de fallos

El modelo separa kernel y rootfs A/B, los dos entornos y las regiones lógicas compartidas. Las capacidades provienen del mapa reportado y las regiones conceptuales de calibración/configuración/fábrica usan límites sintéticos. Todas las cargas, cambios de estado y comprobaciones de arranque del banco son simulados. La variante disponible de QEMU ARM lista `virt` y otros SoC, pero no un modelo T113/sun8iw20. El banco no emula BootROM, FEL, U-Boot, Fastboot, controladores eMMC ni MCU de la impresora.

| Escenario | Comprobación automatizada |
|---|---|
| Instalación experimental y restauración | Se escribe el destino inactivo virtual, se verifica por hash y solo entonces cambia el selector simulado. El modelo restaura la línea base y comprueba los hashes antes y después. |
| Interrupciones y fallos | Cortes en kernel, rootfs y antes del selector durante instalación. Fallo de arranque con el selector ya cambiado. Corte durante restauración y reintento a partir de la copia íntegra. |
| Integridad y límites | Rechazo de respaldo incompleto, manifiesto alterado, imagen corrupta, revisión incompatible, ruta indirecta de red/dispositivo e imagen que excede el destino. |
| Datos individuales | Simulación de corrupción de raíz activa, pérdida de configuración y preservación de calibraciones y datos de fábrica. Restauración repetida con comprobación de idempotencia. |

## Procedimiento futuro de respaldo integral

1. Bajo autorización específica futura, identificar en banco independiente la revisión, geometría exacta, tabla y regiones de arranque aplicables. Registrar identidad del medio, firmware, tamaños en bytes, offsets, montajes, selección arranque y estado de ambas copias de entorno. Preservar por separado la línea base de MCU y CFS. Las versiones reportadas identifican el software, pero no constituyen copias recuperables.
2. Preservar el área de usuario eMMC completa cuando el método y el banco lo permitan. Incluir regiones de arranque solo tras demostrar cómo se accede a ellas y qué contienen. Una captura individual por particiones requiere además tabla, regiones no cubiertas por el esquema, sector de arranque pertinente y ambos entornos. Mantener copias lógicas exportables de configuraciones, calibraciones y datos de fábrica. Documentar formatos, enlaces, permisos, propietarios, versiones y correspondencia con la unidad. Mantener los datos de fábrica de cada placa por separado.
3. Un bloque copiado desde un sistema activo puede mezclar estados de distintas transacciones, metadatos con datos viejos y cachés aún sin persistir. Los hashes prueban integridad de lo leído. La consistencia requiere un medio estable, preferentemente desmontado y leído desde un entorno independiente validado o mediante un snapshot que cubra todos los volúmenes relacionados si se demuestra que el destino lo admite. Planificar una ventana de reposo y registrar el método concreto para asegurar estabilidad. La fase 4.5 no presupone snapshots disponibles ni solicita otra sesión SSH.
4. Verificar dos copias independientes, comparar lecturas repetidas cuando exista una fuente estable y cotejar tamaño, mapa, hashes y apertura de estructuras en una copia de trabajo de solo lectura. Validar la cadena de arranque en banco físico autorizado y comprobar individualización, calibraciones, MCU, CFS, protecciones y datos después de restaurar. Conservar criterio de aborto y ruta de rescate ante un arranque fallido.

## Banco físico independiente y condición de entrada

| Requisito bloqueante | Evidencia necesaria | Estado en fase 4.5 |
|---|---|---|
| Objetivo de pruebas independiente | Placa de repuesto de **misma revisión identificada**, familia y eMMC compatibles. Fuente y cableado de pruebas adecuados. | La familia se conoce por software. Revisión física y placa de pruebas pendientes. |
| Respaldo completo y consistente | Cubrir mapa, regiones pertinentes, ambos lados, entornos, persistencia, calibraciones, fábrica, MCU y CFS. Conservar artefactos y verificación reproducible. | Configuración exportada íntegra. Copia integral pendiente. |
| Recuperación ejecutada antes de instalación experimental | Arranque oficial y restauración tras fallo con revisión conocida. Comprobar sistema A o la vía de alternativa fuera de la eMMC según cobertura. | Solo modelo local. Vía física y salud del lado A pendientes. |
| Datos y protecciones conservados | Evidencia reproducible de versiones, calibraciones, identidad, térmica, movimiento y CFS después de restaurar. | Pendiente ensayo completo. |
| Intervención autorizada | Aprobación específica del propietario para cada intervención física. | Fase 4.5 exclusivamente offline. |

En una placa de repuesto compatible se podrían comprobar enumeración de rescate, la geometría real, restauración de eMMC y arranque del host. Cada ensayo depende de disponer de un modo documentado para esa placa y de su propia copia de fábrica. Una placa aislada no permite contrastar interfaz de pantalla, actualización de MCU de cama u otros periféricos, sensores, temperatura, protecciones mecánicas, calibraciones ni CFS. Esa validación exige una **impresora de pruebas completa e independiente** con periféricos, versiones y revisiones documentados. La instalación experimental en HI-LAB-01 permanece bloqueada hasta que la recuperación se valide en hardware de pruebas compatible, con revisión identificada, conforme a la política permanente. [Seguridad](../SECURITY.md) · [Mapa y análisis A/B](../research/evidencia-hardware.md)
