# Hi Open Firmware

Proyecto comunitario e independiente para desarrollar firmware abierto, modular y reversible para **Creality Hi y Hi Combo**. Queremos conservar la placa, el cabezal, la cama, los sensores y el CFS originales. La primera versión experimental busca imprimir en un solo color desde Fluidd, con las protecciones activas y una restauración demostrada. La compatibilidad con cambios automáticos de material del CFS es un hito posterior.

**Estado actual · Investigación y banco de pruebas.** Hi Open Lab ejecuta simulaciones y ensayos reproducibles. Klippy original en ARM32 valida F018, identifica la MCU principal virtual y sincroniza su reloj. El arranque llega al enlace del cabezal y queda en `startup`. La instalación física permanece bloqueada. [Progreso](PROGRESS.md) · [Hoja de ruta](ROADMAP.md) · [Seguridad](SECURITY.md)

## Qué buscamos

- Conservar los componentes originales y sustituir gradualmente dependencias propietarias del host por módulos abiertos.
- Mantener el CFS y validar carga, descarga, cambio de material, cancelación y recuperación ante fallos.
- Integrar Moonraker y verificar los flujos de Fluidd, Mainsail y OrcaSlicer. El plan incluye separar el estado y el almacenamiento de cada impresora.
- Medir nivelación adaptativa, tiempos de preparación, cambios de material y desperdicio a partir de una impresión de referencia.
- Conservar las protecciones térmicas y mecánicas, la parada de emergencia y las calibraciones. Desarrollar respaldo y restauración antes de distribuir una instalación experimental.

## Qué encontramos y qué hicimos

| Área | Evidencia y resultado |
|---|---|
| Plataforma y firmware | Inventariamos 12 fuentes iniciales. El fork histórico de Creality cambia 423 archivos respecto de su base Klipper. Identificamos 33 artefactos compilados en la primera revisión y analizamos extensiones ARM32 para Python 3.9. Comparamos los OTA oficiales .50 y .79. [Inventario de fuentes](research/repositorios.md) · [Comparación del fork](research/fork-klipper.md) · [OTA .50 y .79](research/firmware-hi-50-79.md) |
| RS485 y CFS G32 1.5.2 | Implementamos un transporte en memoria y validamos consultas, reintentos, cancelación y diagnóstico. Cotejamos el formato G32 de seis bytes con el parser original y conservamos el perfil histórico de cuatro bytes. La lectura y los cambios de material tienen cobertura parcial. El RFID y la compatibilidad física del controlador siguen pendientes. [RS485](research/rs485-fase4-equivalencia.md) · [CFS G32](research/cfs-g32-152.md) |
| Steer y Filament Rack | Verificamos contratos acotados de consulta y planificación contra las extensiones originales y los ejercitamos en el banco virtual. La interpretación de respuestas físicas y las secuencias completas de actuación siguen abiertas. [Steer](research/steer-412.md) · [Filament Rack](research/filament-rack-413.md) |
| Klippy y MCU | Ejecutamos Klippy oficial .79 en QEMU, con el reactor y la configuración F018 originales. Klippy reconstruyó el diccionario de la MCU principal con SHA-256 coincidente y entró en sincronización de reloj. Quedaron pendientes los enlaces de cabezal, cama y MCU Linux. Los adaptadores abiertos de Hybrid se ejecutan en el anfitrión. [Arranque](research/klippy-414.md) · [MCU virtual](research/virtual-mcu-415.md) |
| Recuperación y diagnóstico | Hi Open Lab reúne simulación CFS, monitor RS485, trazas de Klippy y un modelo de fallos y restauración. El análisis A/B identificó una dependencia de arranque compartida en los OTA. La restauración se ensayó en memoria. Su validación física es un requisito previo a la instalación experimental. [Recuperación](docs/hi-open-recovery.md) · [Arquitectura](docs/arquitectura.md) |

La fase 4.15 registró **10 escenarios QEMU, 166 pruebas del proyecto y 468 de CFS Open** en el entorno de desarrollo con sus dependencias. La publicación inicial comparte el código propio, métodos reproducibles, referencias y resultados agregados. Los originales de observación, los datos personales, los respaldos y los binarios de terceros se gestionan por separado. [Evidencia pública y alcance](research/evidencia-hardware.md)

## Probar Hi Open Lab

En una consola PowerShell situada en la raíz del repositorio, instala Git y Python 3.11 o posterior y prepara las referencias fijadas en [upstream](upstream/README.md).

```powershell
git clone https://github.com/CrealityOfficial/Hi_Klipper.git upstream/hi-klipper
git -C upstream/hi-klipper checkout --detach 646b6aaaa4dc1fe9c4f773f1a425ea4666e5ed9b
git clone https://github.com/gitstonelabs/creality-cfs-klipper.git upstream/creality-cfs-klipper
git -C upstream/creality-cfs-klipper checkout --detach 16309d8547215e8137b00e5037ea8ec61d6b2a6b
python -m hi_open_lab --open
```

La aplicación escucha en `127.0.0.1:8765`. Abre **Simulador CFS** para ejercitar escenarios en memoria o **Monitor RS485** para inspeccionar consultas. Klippy Lab requiere además los artefactos del banco ARM32: QEMU, kernel y SquashFS oficial. Los requisitos y comandos de reproducción están en la [guía del banco](research/klippy-414.md#reproducción-y-reversibilidad) y el [inventario de fuentes](upstream/README.md).

## Próximos hitos

1. Completar el arranque de Klippy usando diccionarios verificables para cabezal, cama y MCU Linux, con pruebas de errores y desconexión.
2. Validar la restauración oficial en hardware de pruebas independiente, compatible y con revisión identificada.
3. Verificar una primera impresión monocolor desde Fluidd, incluida la cancelación y la conservación de la protección térmica y mecánica.
4. Validar cambios de material del CFS y medir las optimizaciones sobre una línea base.

## Créditos

La persona que inició Hi Open Firmware definió los objetivos, tomó las decisiones del proyecto, fijó los límites de seguridad y aportó observaciones del equipo de pruebas. **Codex, el asistente de OpenAI, realizó la mayor parte del trabajo técnico**: investigación, programación, pruebas de laboratorio y documentación.

El proyecto se apoya en Klipper y en aportes de Creality y de la comunidad. Cada proyecto conserva su autoría y su licencia. [Fuentes y procedencia](research/repositorios.md)

## Licencia y principio comunitario

**El código y la documentación propios son de código abierto bajo GPL-3.0-or-later.** Las referencias y dependencias externas conservan sus licencias originales. [Licencia](LICENSE) · [Procedencia](research/repositorios.md)

El proyecto se comparte gratuitamente. **Como petición comunitaria, pedimos que nadie lucre con el acceso al proyecto ni revenda como propio el trabajo de la comunidad.** Esta petición expresa el propósito del proyecto. Los derechos y las obligaciones de uso y redistribución son los de la GPL. [Texto de la GPL](LICENSE) · [Definición de código abierto](https://opensource.org/osd)

## Contribuir

Los informes reproducibles pueden indicar versión de firmware, perfil de hardware, modo virtual o evidencia física, pasos y resultado esperado. Comparte únicamente información anonimizada. Para fallos que afecten la seguridad, usa el procedimiento de [SECURITY.md](SECURITY.md).
