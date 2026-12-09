# Copias externas y reproducción

Cada proyecto se clona en un directorio separado y conserva su Git, licencias y avisos. [upstream-lock.json](../research/upstream-lock.json) registra el origen, la rama remota, HEAD, etiquetas y estado observados. Las copias quedan fuera del historial del proyecto. Para recuperar una copia limpia, clona la URL correspondiente y selecciona el SHA fijado en una copia nueva.

```powershell
python tools/inventario.py --output research/upstream-lock.json
python tools/compara_klipper.py --output research/diff-klipper.txt
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r tools/requirements-analysis.txt
.venv\Scripts\python.exe tools/analisis_binarios.py upstream/hi-klipper V1.1.0.50 --output research/artefactos-oficiales.json
python tools/inspect_ota.py upstream/official-images/CR4NU200360C20_ota_img_V1.1.0.50.img --output research/ota-oficial.json
# Para inventariar el rootfs, agrega --export-rootfs upstream/official-images/rootfs.squashfs
.venv\Scripts\python.exe tools/inspect_rootfs.py upstream/official-images/rootfs.squashfs research/artefactos-oficiales.json --output research/rootfs-oficial.json
```

El inventario consulta GitHub y puede reflejar su estado posterior. El script del OTA requiere un `tar` que reconozca CPIO, como bsdtar incluido en el Windows usado para esta entrega. Lee los datos en memoria. La imagen original y la copia de recuperación descargadas están en `upstream/official-images/`. Comprueba primero sus hashes publicados. [Imágenes oficiales](https://github.com/CrealityOfficial/Hi_Klipper/releases/tag/V1.1.0.50) · [Respaldo y recuperación](../docs/respaldo-recuperacion.md)
