# Hi Open Virtual MCU · identificación de la principal F018

La línea base [4.14](klippy-414.md) alcanzó `klippy:mcu_identify` y se detuvo en `/dev/ttyS2`. El banco de esta fase traduce exclusivamente esa ruta al esclavo de un PTY creado en el huésped. Klippy **1.1.0.79** ejecuta su PySerial, cola serie C/CFFI, parser, reactor y sincronización de reloj originales. El maestro lo atiende un modelo de identificación. Tras aceptar el diccionario y completar el reloj inicial de la MCU principal, Klippy intentó abrir `/dev/ttyS3`. Ese siguiente enlace permaneció bloqueado. El estado global fue `startup`.

## Artefactos y alcance

El extractor valida la imagen SquashFS .79 y los SHA-256 fijados del miembro y el flujo zlib. Devuelve solo el fragmento de diccionario y metadatos. El binario de actualización de la MCU no se copia al huésped ni se ejecuta. El hash del JSON reconstruido por Klippy se coteja con el JSON extraído.

| Rol F018 | Artefacto en 1.1.0.79 | Diccionario comprimido | Cotejo con el registro autorizado ya conservado |
|---|---|---|---|
| Principal, `mcu` | `fw/F018/mcu0_110_G32-mcu0_020_000.bin` | Offset 26976, 2984 B. `cf1eac2d-dirty-20250210_192534-ubuntu`, `gd32f303xe`, 80 comandos y 33 respuestas. | Coincide la cadena de versión completa. No hay captura física de los bytes del diccionario. |
| Cabezal, `nozzle_mcu` | `fw/F018/noz0_110_G30-noz0_019_000.bin` | Offset 26016, 2906 B. `92bf775a`, `gd32f303xb`. | Una versión instalada observada difiere del artefacto. Falta verificar el catálogo correspondiente. |
| Cama, `bed_mcu` | El actualizador registra el identificador de aplicación, pero el árbol `/usr/share/klipper/fw` de los SquashFS examinados no contiene un miembro de cama identificado. | Sin diccionario localizado en ese alcance. | La versión instalada puede variar según la unidad. |
| Host, `rpi` | `/usr/bin/klipper_mcu` del SquashFS .79. | Offset 32144, 3078 B. `43221f50-dirty-20240224_174812-ubuntu1804`, objetivo `linux`. | Coincide la cadena de versión completa. Falta modelar la interfaz de host local, sus servicios y sus contratos. |

Los miembros principal y cabezal de .50 y .79 coinciden byte a byte. El objetivo declarado por un diccionario es evidencia del software compilado. La revisión física de placa permanece pendiente. Para reproducir el inventario y obtener hashes completos, usa `python -m tools.mcu_dictionary upstream/official-images/rootfs-v1.1.0.79.squashfs` con `upstream/.analysis-deps` en `PYTHONPATH`. [Registro de Moonraker](evidencia-hardware.md) · [Inventario del actualizador](evidencia-hardware.md)

## Contrato de identificación

- **Transporte.** Las tramas usan longitud total de 5 a 64, destino `0x10` con cuatro bits de secuencia, payload, CRC de dos bytes y sincronizador `0x7e`. El CRC lo calcula el codec original del huésped, con valor de arranque `0xffff`. La misma implementación comprueba los bloques entrantes. Los enteros del parser usan VLQ de Klipper. Las cadenas dinámicas llevan longitud. El modelo registra por separado los bytes del preámbulo `stk500v2_leave` que el host realmente escribió.
- **Secuencia y ACK.** La referencia original guarda la próxima secuencia esperada módulo 16. Una trama sin payload porta ACK o NAK según el estado de la cola. El par emite la respuesta y su confirmación con la secuencia sucesora. El banco se acopla a la primera secuencia válida del host que observa, luego exige continuidad. Este punto de entrada deja pendiente el comportamiento del enlace físico durante un reinicio.
- **Bootstrap.** `identify offset=%u count=%c` usa tag 1. `identify_response offset=%u data=%.*s` usa tag 0. El host solicita 40 bytes desde el offset acumulado, acepta solo el offset esperado y termina con una respuesta vacía. Para la principal se envían 74 fragmentos de 40 B, uno de 24 B y el terminador vacío en offset 2984. El JSON zlib contiene formatos, tags, enumeraciones, constantes y metadatos de compilación. La versión es información de inventario. La compatibilidad efectiva se comprueba al importar formatos y resolver constantes y mensajes requeridos.
- **Reloj y plazos.** Después del catálogo, el host consulta `get_uptime` y ocho veces `get_clock` durante el ajuste inicial, seguido de sondeo. El banco calcula ticks desde el reloj monótono del huésped usando los 120 MHz declarados por el catálogo. El reloj es inyectable en las pruebas. No representa deriva ni temporización física. El host conserva su límite de cinco segundos por intento de identificación, su política de reintentos y su detección C de tramas inválidas. El banco termina al observar el primer intento agotado o tras el siguiente enlace bloqueado. Conserva un límite superior para la ejecución completa.
- **Interbloqueos.** Solo se responden los contratos de identificación y reloj reconocidos. Una solicitud fuera del alcance queda registrada sin ACK de éxito. Se ensayó el mensaje `shutdown` con la enumeración oficial `Command request`. El host entró por su ruta de apagado habitual y emitió `key94`. El modelo queda enclavado hasta crear una sesión nueva. No se ejercitaron configuración, control térmico, motores, ventiladores ni recuperación de una MCU física.

Las fuentes locales están fijadas en Klipper `e6c3e65fd583f2759f60dbec20a559e45d08fbd3` en `src/command.c`, `src/basecmd.c` y `klippy/serialhdl.py`. El fork `646b6aaaa4dc1fe9c4f773f1a425ea4666e5ed9b` comparte byte a byte con el OTA .79 el `msgproto.py`, `clocksync.py` y `chelper/serialqueue.c` inspeccionados. Para `serialhdl.py` y `mcu.py` se usaron los bytes del OTA, que difieren tanto del fork publicado como del Klipper fijado. Conservan el bootstrap común. En la ruta Creality destacan el reporte de error por rol de UART y el diagnóstico JSON del apagado. El catálogo compilado añade su propio conjunto de mensajes y constantes sobre el bootstrap común.

## Matriz de arranque

| Estado | Fase 4.14 Original | Fase 4.15 con MCU principal |
|---|---|---|
| Configuración F018 validada, reactor y extras originales | Sí | Sí |
| Enlace principal disponible | Apertura denegada en `ttyS2` | PTY exclusivamente en el huésped |
| Diccionario principal aceptado y cotejado por hash | Pendiente | Sí |
| Sincronización inicial y retorno del identificador de la principal | Pendiente | Sí |
| Identificación de cabezal, cama y host | Pendiente | Pendiente. Primer bloqueo observado en `ttyS3`. |
| `klippy:connect`, configuración de actuadores y `ready` | Pendiente | Pendiente |
| Apagado por mensaje de la MCU principal | Sin vínculo temprano | Ruta original observada bajo inyección explícita |

El PTY permite a PySerial usar termios, ajustar el baudrate y proporcionar el descriptor que consume CFFI. Un socket o pipe entrega un descriptor local, pero requeriría adaptar esas operaciones de terminal o cambiar de ruta de transporte. El PTY no reproduce la capa eléctrica ni las líneas reales de control. En el huésped, `devpts` es efímero y se admite solo la ruta del esclavo creado por el banco. QEMU mantiene `-nic none`, sin almacenamiento anfitrión, USB ni UART físicas. Los otros enlaces quedan bloqueados. El modelo, el transporte PTY, el inventario de artefactos y el reloj son independientes por diseño. La sonda instancia solo el rol principal. El host construye un `SecondarySync` por rol secundario usando el reloj principal. Cabezal y cama requieren enlaces UART independientes y catálogos de su versión. Para `rpi`, el perfil requiere la ruta local que abre `connect_pipe` y el contrato de MCU Linux.

## Validación local

Los diez escenarios de la matriz pasaron en QEMU. La matriz cubre la identificación nominal, el retardo programado, el apagado nativo, el fragmento final prematuro, el catálogo sin `CLOCK_FREQ`, el CRC alterado, la secuencia adelantada, el mensaje truncado, el silencio y la interrupción del flujo tras dos fragmentos. Cada caso exige la traza de su estímulo y comprueba que el host no emita `klippy:connect` ni `klippy:ready`.

| Escenarios | Resultado original |
|---|---|
| Identificación y retardo | Identificación de la principal completada. `startup` al quedar bloqueado el enlace de cabezal. |
| Diccionario incompleto e incompatible | `error` por descompresión incompleta y constante de reloj ausente, respectivamente. |
| CRC, secuencia, truncamiento, silencio y pérdida | El intento nativo agotó su plazo de identificación. Klippy siguió en `startup`. |
| Apagado | `shutdown` nativo con `key94` tras la identificación de la principal. |

Pasaron 166 pruebas del proyecto, incluidas 13 de Recovery, y 468 de CFS Open. Se verificaron los nueve hashes de entrada del initramfs contrastados con la imagen original, entre ellos el núcleo Klippy, la cola CFFI, el F018 y el diccionario. Los ensayos de reversión de CFS, Steer y Rack conservaron los hashes tras una interrupción. Chrome verificó la evidencia de MCU, la selección de escenarios, la cancelación, la conservación del último informe y la vista móvil.

## Reproducción

En Klippy Lab, el modo **MCU virtual F018** permite seleccionar identificación o un caso de fallo. Presenta los hitos, los bytes de cada tramo, la procedencia del catálogo y el estado del host. Original y Hi Open Hybrid conservan el alcance de la fase 4.14. Los adaptadores abiertos de Hybrid siguen ejecutándose en el anfitrión. El candidato más acotado para una primera incorporación interna es el contrato de lectura RS485 ya cotejado. Requiere adecuar dependencias a CPython 3.9 y ensayar desconexión y cancelación con el shim antes de habilitarlo en el proceso virtual.

```powershell
python -m tools.virtual_mcu_matrix local/phase415/verified identify shutdown incomplete incompatible delay crc sequence truncated silent loss
python -m tools.virtual_mcu_matrix local/phase415/verified identify shutdown incomplete incompatible delay crc sequence truncated silent loss --check-only
```

La matriz conserva los informes y los logs en la carpeta local indicada. Una tanda preliminar concurrente en Windows agotó el plazo del huésped antes de que varios casos intercambiaran tramas. Los resultados válidos deben demostrar que ocurrió el estímulo previsto mediante la traza. Ejecuta la matriz en secuencia para reproducir estos resultados. El campo de estado del par refleja la sesión más reciente. La traza conserva los intentos anteriores y el plazo nativo observado.

La instalación experimental continúa bloqueada hasta validar la restauración oficial en hardware independiente compatible y con revisión identificada. La aceptación de un catálogo y un reloj simulado solo acredita la ruta ensayada.
