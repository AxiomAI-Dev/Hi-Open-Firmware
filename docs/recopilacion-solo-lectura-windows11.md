# HI-LAB-01 · recopilación de solo lectura desde Windows 11

## Superficie disponible

| Interfaz | Evidencia para Hi .79 | Disponibilidad en HI-LAB-01 |
|---|---|---|
| Cuenta root desde la pantalla | Manual oficial F018 y advertencia en W18. La guía comunitaria describe el consentimiento manual y una contraseña generada por unidad. | El menú solicita una acción manual. El método de revocación debe comprobarse para cada versión. |
| SSH | Imagen .79 con Dropbear configurado en 22 y archivos de clave vacíos en stock. La guía comunitaria documenta autenticación root y lectura mediante comandos remotos, con SFTP ausente en la unidad descrita. | Estado de servicio, huella y negociación pendientes. |
| Fluidd 4408 | `/etc/nginx/nginx.conf` sirve `/usr/share/fluidd` por HTTP y reenvía API y WebSocket a `127.0.0.1:7125`. La guía comunitaria describe el explorador de configuración en 4408. | Acceso real y dependencia con la activación de root pendientes. |
| Moonraker | La imagen .79 declara `dde9bcc`, escucha en `0.0.0.0:7125` y configura redes LAN de confianza con `force_logins: False`. El código incluido registra listado y descargas estáticas. | Acceso condicionado por el cortafuegos, los servicios y la configuración efectiva. El puerto 4408 y la API HTTP pueden exponer también funciones de escritura. |
| Descargas en claro | Moonraker implementa `GET /server/files/list?root=config`, `GET /server/files/config/<archivo>`, `GET /server/files/klippy.log` y `GET /server/files/moonraker.log`. SSH permite leer directamente los archivos sobre el canal cifrado. | Las raíces efectivas dependen de Moonraker y Klippy. Podrían devolver 401, 403 o 404. El 7z de Informe de error es una vía distinta. Un registro separado de CFS aún carece de evidencia directa. |

[Manual oficial, menú Sistema](https://wiki.creality.com/creality_hi/f018_%E8%AF%B4%E6%98%8E%E4%B9%A6_%E8%8B%B1%E6%96%87_1030.pdf#page=17) · [INSTALL.md comunitario fijado](https://github.com/nachorepara/creality-hi-klipper-tweaks/blob/0de2ff9939934ee4ce96da2413444e8e5abd0076/INSTALL.md) · [API de archivos](https://moonraker.readthedocs.io/en/latest/external_api/file_manager/) · [Imagen y hashes](../research/firmware-hi-50-79.md)

## Acciones manuales para una sesión posterior

1. Autorizar explícitamente la sesión para **HI-LAB-01**, en una ventana acotada y con la impresora en reposo. Indicar si autoriza lectura de API, sesión SSH y, por separado, activación mediante la pantalla si root está inactivo. Confirmar versiones y etiquetas accesibles sin desmontar. Anotar localmente la IP desde la pantalla o la asignación DHCP verificada de esa unidad.
2. Aislar HI-LAB-01 y el PC en un segmento bajo control, sin publicar servicios a Internet. Preparar una carpeta privada fuera de Git y OneDrive, por ejemplo en `LOCALAPPDATA`. Mantener fuera de chat y capturas la contraseña, IP y datos originales.
3. Si se autorizó la API y está disponible, usar primero las rutas GET anteriores en la IP conocida por 4408. Descargar solo archivos necesarios. Ante 401, 403, redirección o respuesta inesperada, detener esta vía. Evitar introducir credenciales root en HTTP.
4. Si hacen falta datos SSH y root está inactivo, aceptar **Ajustes → Sistema → Información de la cuenta de root** únicamente con la autorización específica para activarla. Anotar el estado antes y después sin capturar credenciales. Antes de cambiarlo, acordar si se podrá revertir desde la pantalla o dejar la unidad aislada tras la sesión. La activación puede ser persistente.
5. Obtener la huella SSH de una fuente confiable. Si la única fuente es la primera observación, usar el segmento aislado con solo el PC y la Hi identificada físicamente. Contrastar la pantalla o la asignación DHCP y observar de nuevo desde el mismo segmento. La repetición por sí sola no autentica la identidad. Ante discrepancia de huella, identidad o versión, detenerse. Introducir la contraseña solo de forma interactiva en el PC.
6. Revisar el manifiesto y conservar resultados crudos privados. Compartir únicamente el resumen anonimizado de evidencias necesarias. Registrar si root quedó activo y aplicar la medida acordada de cierre o aislamiento. La unidad de producción queda fuera de la sesión.

Instalar las dependencias locales y usar `--plan` puede hacerse sin acceso a la impresora. Los ejemplos de red corresponden exclusivamente a la sesión futura autorizada.

~~~powershell
$venv = Join-Path $env:LOCALAPPDATA 'HiOpenFirmware-collector'
py -3 -m venv $venv
$python = Join-Path $venv 'Scripts\python.exe'
& $python -m pip install -r tools/requirements-hi-readonly.txt
& $python tools/collect_hi_readonly.py --plan

$ip = Read-Host 'IP de HI-LAB-01'
# GET opcional, sin credenciales y sin seguir redirecciones.
curl.exe --write-out "\nHTTP %{http_code}\n" --noproxy '*' --fail --silent --show-error --connect-timeout 4 --max-time 15 "http://${ip}:4408/server/files/list?root=config"

# SSH opcional. Primera observación solo desde el segmento aislado.
& $python tools/collect_hi_readonly.py --show-host-key --authorize HI-LAB-01 --host $ip
$huella = Read-Host 'Huella SHA256 verificada'
$salida = Join-Path $env:LOCALAPPDATA ('HI-LAB-01-' + (Get-Date -Format yyyyMMdd-HHmmss))
& $python tools/collect_hi_readonly.py --collect --authorize HI-LAB-01 --host $ip --host-key $huella --output $salida
~~~

Tras confirmar identidad, reposo y autorización GET, el perfil de fase 4.2 automatiza esas mismas descargas por el puerto 4408. Desde la raíz del proyecto, usar `python -m tools.collect_hi_moonraker --authorize HI-LAB-01 --host $ip --output $salida` con una ruta local nueva. El perfil guarda los originales y el manifiesto. La evidencia de la sesión está en el [informe de fase 4.2](../research/evidencia-hardware.md).

## Fase 4.4 · SSH de solo lectura con referencia independiente

El propietario revisa y aprueba cada línea del perfil fijo antes de la sesión. El catálogo se genera localmente con `python tools/collect_hi_readonly.py --plan --phase44`. Incluye 48 comandos, sin descubrimiento ni expansión remota de rutas. Selecciona siete archivos de configuración ya observados por Moonraker, trece archivos Python concretos, siete hashes de extensiones y metadatos de host y arranque. La adquisición admite hasta 12 segundos por operación y 180 segundos para ejecutar el catálogo, con hasta 1 MiB al final de cada registro seleccionado. El perfil detiene la sesión ante anormalidades de ruta, error remoto, salida de error, hash de formato inesperado o límite excedido. Se permiten únicamente las ausencias expresamente indicadas en el catálogo.

Para esta fase se requiere una referencia de clave vinculada independientemente a la unidad. Son ejemplos una huella previamente verificada por el propietario al configurar esa unidad, o una referencia que el fabricante atribuya al número de serie concreto. La observación inicial en red, una IP conocida y una clave de plantilla del firmware quedan fuera de ese criterio. Como comprobación visual, el propietario puede revisar **Ajustes → Sistema → Información de la cuenta de root** desde la pantalla y cerrar el menú sin aceptar la activación. Si el acceso está deshabilitado, una activación requerirá autorización separada.

Cuando estén confirmados la referencia, el reposo, la identidad, la red de confianza y el alcance, ejecutar el siguiente flujo desde PowerShell local con las variables e intérprete de la sección anterior. La primera invocación solo contrasta la clave SSH en el puerto 22. La segunda verifica nuevamente la huella antes de autenticar. Introducir la contraseña solo en la entrada interactiva de Python. Registrar el estado administrativo observado al terminar y cerrar la sesión.

~~~powershell
$huella = Read-Host 'Huella SHA256 obtenida de la referencia independiente'
& $python tools/collect_hi_readonly.py --show-host-key --phase44 --authorize HI-LAB-01 --host $ip --host-key $huella
if ($LASTEXITCODE -eq 0) {
    $salida = Join-Path $env:LOCALAPPDATA ('HI-LAB-01-SSH-' + (Get-Date -Format yyyyMMdd-HHmmss))
    & $python tools/collect_hi_readonly.py --collect --phase44 --authorize HI-LAB-01 --host $ip --host-key $huella --output $salida
}
~~~


### TOFU controlado y revocación

Cualquier excepción TOFU requiere autorización específica y un segmento aislado. La observación inicial se hace solo por SSH en el puerto 22 con el equipo en reposo, la identidad declarada por el propietario y el segmento aislado confirmado. El recopilador muestra la huella pública sin autenticación. Se guarda en la carpeta privada únicamente tras la aprobación específica. La autenticación se autoriza por separado y el perfil fijo vuelve a verificar esa huella antes de enviar la contraseña. Un cambio de clave o una red que ya no esté aislada obliga a detener la sesión. TOFU fija la primera clave observada y no aporta una prueba criptográfica independiente de la identidad del equipo.

El manual oficial identifica **Ajustes → Sistema → Información de la cuenta de root**, pero no describe un procedimiento de revocación para .79. La imagen .79 contiene referencias al consentimiento de root en los componentes de pantalla y supervisión. Esas cadenas no permiten atribuir un control de revocación soportado. El propietario puede inspeccionar el menú y consultar al soporte de Creality para confirmar si existe una opción de desactivación en esa versión. Mantener el segmento aislado reduce la exposición mientras se confirma. Cerrar la sesión SSH no revoca root. El restablecimiento de fábrica se documenta por separado y su efecto sobre root o calibraciones no se ha verificado para la unidad. [Manual oficial de la Hi](https://wiki.creality.com/creality_hi/f018_%E8%AF%B4%E6%98%8E%E4%B9%A6_%E8%8B%B1%E6%96%87_1030.pdf#page=17) · [Restablecimiento de la Hi](https://wiki.creality.com/en/cr-series/creality-hi/factory-reset-usb)

## Alcance y decisión

El recopilador abre canales SSH de ejecución con un catálogo cerrado y comprueba la huella antes de autenticar. Recoge Linux/DT, paquetes de Klipper y Python, montajes, alias, servicios, hash de siete extensiones, archivos regulares `*.cfg` del árbol conocido y los últimos 4 MiB por log seleccionado. Compara las versiones MCU mediante las líneas disponibles en Klippy y en el log del actualizador. Los archivos descargados mantienen macros, includes y bloques `SAVE_CONFIG`. Las calibraciones fuera de ese árbol y los logs que usen otros nombres quedan pendientes. El manifiesto registra hashes y resultados parciales por operación. Códigos de salida 0, 2 y 3 corresponden a perfil completado, error de sesión y resultado parcial. Un perfil completado representa el alcance del catálogo. Los registros activos pueden cambiar durante la sesión.

**Viable con autorización específica.** Un respaldo obtenible mediante root puede ser resultado de la lectura. Los requisitos de restauración se aplican por separado a cualquier cambio de firmware, MCU, particiones o calibración. Habilitar root cambia la exposición administrativa y puede persistir. Aunque el recopilador evita escrituras deliberadas, el host y los servicios pueden registrar autenticación, accesos o marcas de tiempo. El transporte se ensayó con un servidor SSH local simulado.
