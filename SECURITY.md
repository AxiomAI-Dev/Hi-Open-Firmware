# Seguridad del proyecto

El repositorio es de investigación. Los programas incluidos operan sobre archivos o estados simulados. No hay instalador, perfiles de impresión o imágenes de actualización del proyecto.

## Recuperación obligatoria antes de instalar

La restauración del firmware oficial tiene prioridad sobre las nuevas funcionalidades. Toda modificación debe diseñarse para que sea reversible. El mecanismo de restauración debe desarrollarse antes del mecanismo de instalación experimental.

La instalación de firmware modificado en la impresora de uso habitual queda bloqueada por tiempo indefinido hasta acreditar, con evidencia suficiente y reproducible, que el firmware oficial puede recuperarse. Las imágenes OTA, las particiones A/B y las herramientas comunitarias de rescate son recursos que deben evaluarse. Su disponibilidad por sí sola no garantiza la recuperación. Antes de instalar firmware experimental en HI-LAB-01, valida la restauración en hardware de pruebas independiente, compatible y con revisión identificada.

La validación debe cubrir instalación, desinstalación, restauración e integridad de respaldos, así como interrupciones eléctricas simuladas y fallos de arranque. Documenta por separado los resultados en simulación y en hardware. Las pruebas simuladas no acreditan la recuperación física definitiva. El diseño y la validación deben conservar las calibraciones individuales, los datos de fábrica y todas las protecciones térmicas y mecánicas.

Cada intervención física exige autorización explícita del propietario. La política es permanente y solo puede eliminarse, ignorarse o flexibilizarse con su autorización expresa.

Hi Open Recovery verifica archivos locales y simula fallos en memoria. Su plan informa los bloqueos de recuperación física. [Matriz de requisitos y cobertura](docs/hi-open-recovery.md)

## Protecciones que deben conservarse

- Temperaturas mínimas y máximas, límites de potencia y PWM, límites por perfil de alimentación, verificación de calentamiento, apagado al fallar el sensor, control de ventiladores y corte ante pérdida del host o MCU.
- Límites de desplazamiento, referencias válidas, finales de carrera, comprobación del sensor de contacto, protecciones de servos y supervisión del tiempo de respuesta.
- Parada de emergencia prioritaria y enclavada. Ante fallo térmico, pérdida de garantías de movimiento o estado incoherente, detener las operaciones afectadas y exigir recuperación explícita. Un fallo recuperable del CFS pausa el trabajo bajo el control seguro de Klipper.
- En un cambio multicolor, verificar corte, ruta despejada, llegada de material y purga. Limitar tiempos y reintentos. El estado del CFS no sustituye al sensor del cabezal.

## Banco y divulgación

Cada ensayo físico exige autorización por acción, identidad de la unidad, operador presente, respaldo verificado, ruta de recuperación y criterios de aborto. La unidad de producción queda fuera del programa de ensayos. Reporta hallazgos en privado al mantenedor del proyecto con la revisión afectada y una descripción reproducible con datos sanitizados. Ante daño potencial no mitigado, suspende la prueba y registra el incidente.
