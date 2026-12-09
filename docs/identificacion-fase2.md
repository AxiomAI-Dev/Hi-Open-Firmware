# Identificación de la unidad de ensayo mediante archivos exportados

## Preparar la exportación

Aplicar la ficha de [identificación y recuperación](respaldo-recuperacion.md) cuando exista permiso por acción. Empezar por la unidad de banco en reposo. Registrar origen, hora y revisión junto a los archivos. En esta fase se usaron exclusivamente fixtures de prueba.

| Campo | Evidencia de solo lectura que se debe conservar |
|---|---|
| Versión de firmware y modelo CFS | Pantallas de información o salidas ya disponibles de soporte. Copiar el valor exacto a la ficha. |
| Revisión de placa | Etiqueta accesible o registro verificable del fabricante. Dejar desconocida si requiere desmontaje sin autorización. |
| Arquitectura | Campo declarado por evidencia confiable de soporte o salida de una sesión local autorizada, por ejemplo el resultado de `uname -m`. |
| Python, Klipper y Moonraker | Logs exportados. Si la versión se conoce por otra evidencia, conservar el origen al completar la ficha. Las versiones de Python observadas se registran por servicio. |
| Configuraciones | Exportaciones autorizadas como archivos regulares. Conservar el árbol de `include` y los datos de calibración en el respaldo privado. |
| CFS y servicios activos | Versión visible/registrada por soporte o firmware. Para servicios, un listado autorizado y sanitizado del momento de observación. La presencia de un script en un paquete no establece actividad. |
| Respaldo y recuperación | Registrar método visible u oficialmente confirmado para esa revisión, versión aplicable y evidencia de su disponibilidad. Mantener el estado de ensayo separado de la disponibilidad declarada. |

Con autorización de exportación, guardar `klippy.log`, `moonraker.log` y los archivos de configuración bajo `config/` en una carpeta local específica. Usar `metadata.json` según la [plantilla](../configs/stock-evidence.example.json). Cada campo admite `null` cuando carece de evidencia. En configuración, el informe contiene nombres relativos y hashes. Documentar información sensible fuera de Git. [Guía oficial de exportación](https://wiki.creality.com/en/cr-series/creality-hi/export-log)

## Ejecutar sobre copias locales

```powershell
python -m tools.identify_stock local/banco/exportacion
```

La herramienta lee archivos locales elegidos por el operador, rechaza enlaces, no abre sesiones remotas y emite JSON por stdout. Para firmware, placa, arquitectura, CFS, servicios y métodos de recuperación, identifica explícitamente la ficha como fuente. Para los logs, lee la última versión reconocida y reporta discrepancias con la ficha. La presencia de cada dato depende de la exportación y el formato observado. El inventario de archivos es complementario al manifiesto de respaldo y recuperación.
