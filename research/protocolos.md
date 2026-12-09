# Protocolos y estado de evidencia

## Host a placa principal, cabezal y cama

El perfil F018 usa tres enlaces serie independientes a 230400. Klipper upstream describe un diccionario negociado con la MCU y mensajes binarios con identificadores y secuencia. La publicación de Creality incluye declaraciones específicas para PRTouch, remapeo y alineado de Z. Esto verifica el contrato publicado, pendiente de cotejo con la combinación de host y MCU instalada. La evidencia disponible no confirma la capa eléctrica interna de cada cable o un enlace directo placa→cabezal. [Protocolo de Klipper](https://www.klipper3d.org/Protocol.html) · [Perfil F018](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50/config/F018_CR4NU200360C20) · [Fuentes MCU](https://github.com/CrealityOfficial/Hi_Klipper/tree/V1.1.0.50/src)

Para compatibilidad, recopilar diccionarios o logs autorizados de cada enlace, registrar nombres, firmas, unidades, intervalos, códigos de fallo y respuesta a pérdida de conexión. Cotejar contra fuente abierta. Los identificadores dinámicos provienen del diccionario de esa MCU.

## Host a CFS y dispositivos del bus

- El perfil oficial muestra enlace serie a 230400. El manual indica 485 en el cable del CFS. La publicación comunitaria describe RS485 half-duplex y 8N1 para su unidad. Su análisis identifica una trama con cabecera `F7`, dirección, longitud, estado, función, payload y CRC-8/SMBUS. El parser local solo lee capturas. [Manual](https://wiki.creality.com/en/cr-series/creality-hi/user-manual) · [Especificación comunitaria fijada](https://github.com/gitstonelabs/creality-cfs-klipper/blob/16309d8547215e8137b00e5037ea8ec61d6b2a6b/docs/protocol.md)
- `auto_addr_wrapper.py` está disponible en Python. Las capturas verificadas respaldan la estructura de tramas y pares dirección/función para la revisión de la referencia. Las ranuras de filamento y las direcciones de controlador representan conceptos distintos. La correlación de respuestas y el arbitraje requieren replay con tráfico de los otros consumidores. [Código público](https://github.com/CrealityOfficial/Hi_Klipper/blob/V1.1.0.50/klippy/extras/auto_addr_wrapper.py)
- La documentación comunitaria de diferentes revisiones discrepa sobre madurez de módulos, rutas de transportes en otras familias y cobertura del cambio de filamento. Para Hi, un ensayo reportado con la implementación de referencia y una configuración particular se trata como evidencia externa de esa combinación. La portabilidad del módulo independiente y el caso multicaja siguen pendientes. [STATUS](https://github.com/gitstonelabs/creality-klipper-unlocked/blob/db0990b488dfb64fdcc0c99e31b3fc2872dfa/docs/STATUS.md) · [NOTICES del módulo CFS](https://github.com/gitstonelabs/creality-cfs-klipper/blob/16309d8547215e8137b00e5037ea8ec61d6b2a6b/NOTICES.md)

## Reproducción offline

| Captura pública | Tamaño | Candidatas que cumplen longitud y CRC | Bytes omitidos al buscar sincronía |
|---|---:|---:|---:|
| `buffer_test_20260520_022430.bin` | 3.284 | 331 | 0 |
| `cfs_toolchange_capture_20260520_013844.bin` | 53.399 | 5.324 | 408 |

Las dos capturas provienen de una sola Hi F018 de referencia con CFS v1, según su README. El CRC reduce falsos positivos pero por sí solo no confirma origen, tiempos, semántica o que todos los eventos estén completos. El informe conserva hashes y recuentos agregados. Las capturas externas permanecen en su clon. [Capturas fijadas](https://github.com/gitstonelabs/creality-cfs-klipper/tree/16309d8547215e8137b00e5037ea8ec61d6b2a6b/captures) · [Resultado](capturas-cfs.json)

```powershell
python tools/cfs_capture.py upstream/creality-cfs-klipper/captures/buffer_test_20260520_022430.bin upstream/creality-cfs-klipper/captures/cfs_toolchange_capture_20260520_013844.bin --output research/capturas-cfs.json
```
