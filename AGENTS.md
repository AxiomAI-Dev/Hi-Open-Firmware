# Instrucciones del repositorio

- Trabaja en este repositorio y conserva intactas las copias externas en `upstream/`. Fija SHA de fuentes, herramientas y artefactos al publicar evidencia.
- Vincula cada afirmación de hardware o protocolo con su fuente, commit o captura y etiqueta el alcance. Distingue artefacto observado, hipótesis, resultado offline, resultado externo y prueba propia en banco.
- Mantén los módulos físicos y las interfaces de sesión separados del análisis local. Ejecuta `python -m unittest discover -s tests -v` desde la raíz.
- La autorización debe ser explícita y específica antes de conectar, leer remotamente, capturar, modificar, actualizar o flashear una impresora. Usa solo la unidad de ensayo. Separa el consentimiento para lectura, la habilitación administrativa y las modificaciones. La lectura inicial puede obtener el respaldo. Antes de modificar firmware, configuración o hardware, exige un respaldo verificable y un procedimiento de recuperación revisado.
- Conserva controles térmicos, límites, finales de carrera, diagnóstico de fallo y parada de emergencia. Ninguna optimización puede reducir esas protecciones.
- Mantén datos de dispositivos, credenciales, capturas privadas, clones y binarios externos fuera de Git. No integres código sin procedencia y condiciones de reutilización revisadas.

## Política permanente de recuperación del firmware oficial

- Da prioridad a la capacidad de restaurar el firmware oficial sobre la incorporación de funcionalidades. Diseña toda modificación para que sea reversible y desarrolla el mecanismo de restauración antes del mecanismo de instalación experimental.
- Mantén bloqueada por tiempo indefinido la instalación de firmware modificado en la impresora de uso habitual hasta que exista evidencia suficiente y reproducible de que puede recuperarse el firmware oficial. Una imagen OTA, las particiones A/B o las herramientas comunitarias de rescate no bastan por sí solas. Antes de cualquier instalación experimental en HI-LAB-01, valida la recuperación en hardware de pruebas independiente, compatible y con revisión identificada.
- Exige pruebas de instalación, desinstalación, restauración e integridad de los respaldos, además de pruebas ante interrupciones eléctricas simuladas y fallos de arranque. Registra el alcance de cada prueba. Las simulaciones no constituyen validación física definitiva.
- Conserva las calibraciones individuales, los datos de fábrica y todas las protecciones térmicas y mecánicas. Obtén autorización explícita del propietario para cada intervención física.
- Aplica esta política en todas las fases. Solo la autorización expresa del propietario permite eliminar, ignorar o flexibilizar alguno de estos requisitos.
