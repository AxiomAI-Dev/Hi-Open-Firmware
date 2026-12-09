# Extensiones de fábrica · inventario técnico de fase 2

## Cómo leer la evidencia

Base de proyecto `c80091c`. Se analizaron bytes del checkout que coincidían con el tag `V1.1.0.50`. El inventario del binario registra SHA-256, dependencias dinámicas, nombres importados/exportados, marcadores Cython, entradas de inicialización y estructuras candidatas. GNU `readelf`, `nm`, `strings` y `objdump` ARM 2.47.20260726 fueron ejecutados antes y durante la inspección. Ghidra 12.2 identificó las seis entradas `PyInit_*` y las funciones candidatas sobre su proyecto local ARM de 32 bits. Sus VA incluyen la base de carga del importador. Las bibliotecas externas quedaron sin resolver en Ghidra. Las métricas de Ghidra y los marcadores de texto describen evidencia estática. [Inventario técnico reproducible](wrappers-binutils.json) · [Árbol Creality](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50/klippy/extras)

Todos los binarios son ELF32 ARM little-endian EABI5 hard-float. Cada uno publica nueve símbolos dinámicos definidos. Incluyen `PyInit_<módulo>`, el indicador Cython `__pyx_module_is_main_extras__*` y símbolos de delimitación de secciones. Los métodos de las clases se exponen vía CPython y no figuran como símbolos ELF dinámicos individuales. Los seis tienen entradas DT_NEEDED para `libpython3.9.so.1.0`, `libc.so.6`, `libpthread.so.0` y `librt.so.1`. El inventario enumera todas las entradas indefinidas, con versiones de símbolos cuando existen. Las llamadas dinámicas a objetos Klipper pueden aparecer como textos y no como DT_NEEDED.

| Módulo | Importaciones dinámicas únicas | Registros compatibles con PyMethodDef | Candidatas Ghidra sin thunk |
|---|---:|---:|---:|
| box | 175 | 262 | 243 |
| filament_rack | 147 | 28 | 144 |
| motor_control | 180 | 73 | 187 |
| prtouch_v2 | 143 | 74 | 159 |
| prtouch_v3 | 180 | 73 | 198 |
| serial_485 | 149 | 28 | 128 |

El detector busca registros alineados con dos relocalizaciones ARM `R_ARM_RELATIVE`, nombre C en `.rodata`, puntero hacia `.text`, flags compatibles con CPython 3.9 y documentación opcional en `.rodata`. El resultado puede contener nombres repetidos de clases distintas y es un conjunto incompleto de candidatos. Las convenciones C no determinan los argumentos Python. Los registros cuyos nombres coinciden con shims, llamadas o documentación independiente tienen evidencia adicional. Los nombres de tipos, generadores y atributos no fijan offsets, semántica ni vigencia de una ruta. [PyMethodDef en CPython 3.9](https://github.com/python/cpython/blob/v3.9.25/Include/methodobject.h)

## Función, interfaces y matriz de sustitución

| Extensión | Evidencia y relación con componentes | Criticidad física | Dificultad y cobertura disponible |
|---|---|---|---|
| `box_wrapper` | El shim crea `MultiColorMeterialBoxWrapper`. Configuración `[box]`. Registros candidatos para `communication_ctrl_connection_motor_action`, `move_to_cut`, `cut_hall_find_test`, `get_five_way_sensor_detect`, `get_material_target_temp` y `check_flush_temp_and_extrude`. Los marcadores Cython incluyen contextos de envío, corte y retracción. Esto apunta a CFS, sensores de ruta y cortador, extrusor, objetivos térmicos, ventilador y purga. Fallar al confirmar corte o presencia puede atascar o extruir en vacío. | Alta | Muy alta. Los portados comunitarios y las capturas orientan el trabajo. La cobertura de sensor, estados físicos y recuperación sigue parcial. |
| `filament_rack_wrapper` | El shim crea `FilamentRackWrapper`. Candidatos a métodos `send_data`, `cmd_filament_rack_pre_flush`, `cmd_filament_rack_set_temp`, `cmd_save_fan`, `cmd_restore_fan`, `cmd_filament_runout_flush`. Marcadores para detección de material, temporización y ventilación. Un sustituto vacío omitiría efectos potenciales de temperatura, purga y ventilación. | Alta | Media-alta. La referencia comunitaria tiene un stub. Los efectos y los límites de potencia/temperatura exigen especificación de comportamiento. |
| `motor_control_wrapper` | El shim crea `Motor_Control`. Se recuperan candidatos `force_stop`, `check_protection_code`, `motor_read_pin_io`, `motor_extruder_flash_param`, `motor_extruder_protection` y `motor_extruder_reboot`. Textos y contextos Cython apuntan a IDs, estado, parámetros persistentes y IO de motor. El documento comunitario reporta X/Y FOC en su Hi y una ruta monocolor. La protección post-homing y la pérdida de servo tienen alcance de seguridad. | Crítica | Muy alta. Requiere verificar asignación, transporte efectivo y límites por servo. Provisionamiento, calibración o actualización quedan fuera de fase 2. |
| `prtouch_v2_wrapper` | El shim crea `PRTouchEndstopWrapper` para v2 y registra `probe`. Registros compatibles con `query_endstop`, `multi_probe_begin`, `_handle_result_read_pres_prtouch`, `run_step_prtouch`, `set_hot_temps` y `set_bed_temps`. Las declaraciones MCU v2 muestran interfaces de muestreo y pasos. Implica presión, posición, final virtual y políticas térmicas alrededor del sondeo. | Crítica | Muy alta. Confirmar primero una revisión que realmente use v2 y su intercambio host–MCU. F018 publicado usa v3. |
| `prtouch_v3_wrapper` | El shim construye `PRTouchEndstopWrapper` y registra `probe` y `axis_twist_compensation`. Marcadores de clases `PrtouchPres`, `PrtouchStep`, `PrtouchApax`. Candidatos `syn_probe`, `probe_outlier_check`, `probe_abnormal_retry` y compensación térmica. Las declaraciones v3 separan presión, pasos y APAX. Una detección incorrecta puede comprometer el final virtual Z y homing. | Crítica | Muy alta. Hay evidencia externa de una combinación concreta. Quedan filtrado, falsa detección, fallo MCU, límites y revisiones. |
| `serial_485_wrapper` | `Serial_485_Wrapper` por `load_config_prefix`. Candidatos `cmd_send_data_with_response`, `cmd_485_send_data`, `register_response`, `add_send_data`, `remove_send_data`; aparecen marcadores `serial_485_queue_alloc`, `pull`, `send` y `exit` de CFFI. Las colas y el flujo completo de callbacks quedan sin contrato reproducido. El bus transporta estado CFS y puede portar tráfico de servos. | Alta en máquina. Riesgo físico ausente en el banco en memoria. | Media para el contrato de consulta del llamador abierto. Alta para un reemplazo físico completo con todas las funciones, colas y plazos. |

Se eligió **el contrato de consulta del transporte serie** por disponer de un llamador público y capturas comparables, con una implementación confinada al banco virtual. El análisis no suministra firmware de MCU, algoritmos de protección ni valores de dispositivo para ejecutar. [Mapa de fase 1](dependencias-compiladas.md)

## Reproducción

Los programas portables se descargaron a `local/phase2/` y se verificaron. Binutils ARM de MSYS2 usó el paquete `2.47-2`, SHA-256 `91ea68369b1bdd7993554b7adfc22103286b74a419a54e647edc50447bc91adb`. Se verificaron también sus paquetes de librerías. Ghidra 12.2 usó el ZIP oficial SHA-256 `2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67` con Java 26. La evidencia extensa (proyecto Ghidra, logs y volcado de texto) permanece bajo `local/phase2/`. Para reproducir, importar los seis ELF en un proyecto nuevo, ejecutar el postscript y pasar el log de consola al inventario. [Ghidra 12.2](https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build) · [Binutils ARM MSYS2](https://packages.msys2.org/package/mingw-w64-ucrt-x86_64-arm-none-eabi-binutils)

```powershell
& <ghidra>/support/analyzeHeadless.bat <proyectos> wrappers -import <carpeta-con-los-seis-ELF> -scriptPath tools -postScript WrapperEvidence.java -analysisTimeoutPerFile 90
.venv\Scripts\python.exe tools/inspect_wrappers.py --binutils <binutils> --raw local/phase2/wrappers --ghidra-log <log-de-consola> --output research/wrappers-binutils.json
```
