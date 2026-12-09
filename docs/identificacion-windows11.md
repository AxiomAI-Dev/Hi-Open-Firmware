# Primera identificación de la Hi Combo de ensayo · Windows 11

Usa la impresora destinada a pruebas cuando esté en reposo. Si un dato no aparece en la interfaz o en una etiqueta exterior, anótalo como «desconocido». La recogida consiste en observar y copiar exportaciones.

1. **Prepara una carpeta privada en Windows.** Crea `local\banco\exportacion` dentro del proyecto. Conserva una subcarpeta `config` para configuraciones y otra para las fotos. La plantilla de la ficha está en [configs](../configs/stock-evidence.example.json).
2. **Fotografía las pantallas de información.** Anota la versión completa del firmware y, si se muestra por separado, la versión exacta y el modelo del CFS. Conserva cualquier sufijo de la versión. Distingue las versiones de la aplicación, el host y el CFS. Usa la identificación que figure en la etiqueta exterior para modelo y revisión. Si solo hay número de serie, conserva la foto en privado. Queda por verificar la revisión de placa cuando el exterior carece de ese dato.
3. **Exporta los logs desde la pantalla.** Inserta un USB de archivos. La guía oficial describe **Ayuda → Informe de fallos → Exportar log**, con nombres que pueden variar según idioma y versión. Espera el mensaje de finalización. En Windows, abre el USB en el Explorador, copia la exportación completa a una carpeta privada y expulsa la unidad. Conserva el archivo original. Si trae `klippy.log` y `moonraker.log`, copia esos archivos a la raíz de la carpeta de exportación para analizarlos. [Guía de Creality](https://wiki.creality.com/en/cr-series/creality-hi/export-log)
4. **Guarda las configuraciones que ya puedas exportar.** Si la interfaz disponible ofrece una función de exportación, copia sus archivos a `config\` respetando los subdirectorios. Si carece de esa función, anota «sin exportación disponible». Registra los nombres de las opciones de acceso, respaldo o recuperación que veas en la pantalla. Esta recogida usa las opciones de consulta y exportación.
5. **Completa la ficha.** Copia la plantilla a `metadata.json`, rellena solo datos observados y deja los demás en `null`. Anota aparte la fecha y la evidencia de cada dato. Si el paquete incluye identificadores, nombres de red o datos de cuenta, conserva los originales en privado y comparte solo una copia revisada.

Desde PowerShell en la carpeta del proyecto, el siguiente comando lee la exportación local y muestra el inventario.

```powershell
python -m tools.identify_stock local/banco/exportacion
```

Antes de cualquier ensayo físico, aún hay que comprobar revisión, respaldo verificable y vía de recuperación aplicable. El [procedimiento preliminar](respaldo-recuperacion.md) documenta los mecanismos que Creality publica. Su mera presencia no justifica ejecutarlos durante la recogida.
