# Registro de la primera ejecución

Corte del 1 de diciembre de 2026, hora de Santiago. Ejecución local en Windows con Python 3.14. El registro cubre pruebas de análisis y simulación.

| Verificación | Resultado observado | Evidencia |
|---|---|---|
| Clonar y contrastar ramas predeterminadas | 12 clones, 12 coincidencias de SHA local y remoto. | [Inventario](upstream-lock.json) |
| Comparación histórica | El padre de la importación existe en upstream. Cálculo de 423 archivos modificados. | [Diff](diff-klipper.txt) |
| Artefactos compilados del tag | 33 archivos clasificados con formato y SHA-256. Se extrajeron arquitectura, dependencias y símbolos ELF. | [Binarios](artefactos-oficiales.json) |
| Imágenes oficiales | Dos SHA-256 coinciden con los publicados por GitHub. Los cuatro checksums internos del CPIO coinciden. | [OTA](ota-oficial.json) · [Respaldo](../docs/respaldo-recuperacion.md) |
| Rootfs OTA | 11.346 entradas enumeradas. Se examinaron 47 archivos de interés, incluidos arranque y paquetes. Catorce binarios coinciden con Git. Las seis extensiones y el helper coinciden con el tag. | [Inventario rootfs](rootfs-oficial.json) |
| Capturas RS485 públicas | 5.655 candidatas con CRC verificado. Se registraron 408 bytes omitidos en una captura. | [Capturas](capturas-cfs.json) |
| Suite propia | 12 pruebas unitarias aprobadas. Casos de CRC, reanudación del análisis, orden de cambios, fallos, parada y verificación de copias locales. | [Suite](../tests/test_offline.py) |
| Suite de CFS upstream | 468 aprobadas con mocks. El proceso bloqueó eventos Python de socket, procesos hijos y rutas seriales conocidas. | [Ejecutor](../tools/test_cfs_upstream.py) |

## Procedimientos reproducibles

```powershell
python -m unittest discover -s tests -v
.venv\Scripts\python.exe -m pip install pytest==9.0.2 pyserial==3.5
.venv\Scripts\python.exe tools/test_cfs_upstream.py
```

La inspección de ELF usó pyelftools y la del rootfs, PySquashfsImage. La máquina Windows carecía de `readelf` y `objdump` en PATH. Para profundizar, usar Ghidra o binutils compatibles con el ELF y cruzar funciones/strings con shims, `DECL_COMMAND` y capturas. Importar cada artefacto con su ABI comprobada. Una cadena literal o símbolo individual solo aporta evidencia de presencia.

## Decisiones y errores registrados

- Se fijó el tag como referencia de la imagen oficial y se comparó contra su padre real. El código moderno se usa como referencia separada de capacidades. [Comparación](fork-klipper.md)
- El primer diseño experimental se limita al host. El riesgo de incompatibilidades de MCU, cama, sonda y recuperación justifica preservar la referencia física y su firmware. [Arquitectura](../docs/arquitectura.md)
- En el primer ensayo de la suite externa, el filtro de dispositivos de Windows bloqueó el archivo nulo que usa pytest. Se acotó el filtro a nombres de puertos, manteniendo el bloqueo de sockets y procesos. La segunda ejecución obtuvo 468 aprobadas.
- Se corrigió la identificación automática de la licencia de los tweaks mediante lectura directa del archivo MIT. El repositorio de investigación de fake-name se trata como referencia con reutilización pendiente. [Inventario](repositorios.md)

## Límites de validación

Sin instrucciones de instalación generadas ni paquetes del proyecto para ejecutar sobre la impresora. No se accedió a las dos unidades del propietario. Faltan una identificación por unidad, el ensayo autorizado de recuperación, el contrato completo host–MCU y una prueba local de clientes. El rootfs confirma componentes de distribución y la selección documentada se centra en el camino de impresión y recuperación. [Plan](../docs/pruebas.md)
