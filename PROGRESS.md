# Progreso

## Fase 4.15 · Hi Open Virtual MCU

Klippy original 1.1.0.79 completó identificación y reloj de la MCU principal virtual F018 en QEMU ARM32. El diccionario reconstruido coincidió con el oficial por SHA-256. La conexión se detiene en el enlace de cabezal antes de llegar a `ready`. La matriz de diez escenarios cubre identificación, retardo, rechazo y apagado nativo. Pasaron 166 pruebas del proyecto y 468 de CFS Open en el banco de desarrollo. [Protocolo y reproducción](research/virtual-mcu-415.md)

## Fases 4.6–4.14 · CFS y laboratorio

Se cotejaron contratos de lectura G32, consultas RS485 y proyecciones de Steer y Filament Rack. Hay simulaciones de concurrencia, cancelación, cambios de material y parada. Hi Open Lab reúne los ensayos y compara el arranque original con los adaptadores abiertos del anfitrión. La compatibilidad física de la sustitución sigue pendiente. [CFS](research/cfs-g32-152.md) · [Arranque](research/klippy-414.md) · [Resultados agregados](research/evidencia-hardware.md)

## Fases iniciales–4.5 · Base técnica y recuperación

Se inventariaron las fuentes de Creality, Klipper y la comunidad, se compararon los OTA .50/.79 y se documentaron hardware, dependencias, protocolos, riesgos y respaldo. Hi Open Recovery valida manifiestos y simula interrupciones y restauración. La instalación experimental permanece bloqueada a la espera de una restauración física reproducible en un banco independiente. [Investigación](research/repositorios.md) · [Recuperación](docs/hi-open-recovery.md)

[Hoja de ruta](ROADMAP.md) · [Seguridad](SECURITY.md)
