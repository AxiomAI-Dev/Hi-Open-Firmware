# Módulos Klipper

Área para las futuras integraciones con contratos versionados. El primer candidato es una capa de diagnóstico de solo lectura con pruebas de socket y objetos simulados. Los adaptadores de control requerirán simulación de fallos y validación por separado. [Arquitectura](../docs/arquitectura.md)

En fase 2, `serial_485_wrapper.py` implementa la consulta RS485 que usa el llamador público de Creality. El selector de ensayo lo carga a través del shim oficial y lo enlaza a un bus virtual. [Contrato y cobertura](../docs/transporte-virtual.md)
