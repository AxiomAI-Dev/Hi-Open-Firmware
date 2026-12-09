# Matriz de riesgos

Impacto crítico implica posible lesión o daño severo. Alto implica pérdida de control, datos o disponibilidad. La probabilidad es cualitativa y se revisará con datos de banco.

| ID | Riesgo | Impacto / probabilidad inicial | Mitigación obligatoria | Control de salida |
|---|---|---|---|---|
| R1 | Pérdida de control térmico o potencia incorrecta de cama | Crítico / desconocida | Conservar controles de MCU y host, supervisión de sensores y límites efectivos por revisión. | Fallos simulados y banco aprobado por etapas. Confirmar corte de energía a cargas y parada según perfil. |
| R2 | Colisión durante homing o contacto Z falso | Crítico / desconocida | Preservar PRTouch, finales, límites y protecciones de servo. Capturar fallos de sondeo y pérdida de enlace. | Ensayos de repetibilidad, no convergencia y finales de carrera en modo supervisado. |
| R3 | Mensajes cruzados o reactor bloqueado en RS485 | Alto / plausible | Dueño único, plazos y prioridad de seguridad. Probar tráfico intercalado y tardío. | Replay reproducible, prueba de carga offline y ensayo físico de bus autorizado. |
| R4 | Atasco, corte incompleto o purga en seco | Alto / plausible | Confirmaciones independientes, pausas, reintentos acotados y pasos verificados. | Simular sensor atascado, corte ausente y conflicto. Después banco con un CFS. |
| R5 | Imagen/revisión equivocada o rollback indisponible | Alto / plausible | Hashes, identificación por unidad, revisión de ruta oficial y respaldo externo con restauración ensayada. | Reversión aprobada y disponible antes de cambios. |
| R6 | Cambio aplicado a impresora de producción | Alto / plausible | Separar identificadores y destinos. Confirmar explícitamente identidad y acción en banco. | Verificar selección y aislamiento con dos mocks. |
| R7 | Dependencias de ABI, servicios o disco inesperadas | Alto / plausible | Fijar perfil, Python, dependencias, toolchain y espacio disponible comprobado. | Reproducir instalación offline y simular arranque interrumpido. |
| R8 | Exposición de credenciales, identificadores o control de equipo | Alto / plausible | Almacenamiento privado de exportaciones, sanitización, auth perimetral y aislamiento de Moonraker. | Revisar archivos antes de Git y probar acceso denegado y segregación de sesiones. |
| R9 | Reutilización de código o blobs sin procedencia | Alto / plausible | Manifiesto con commit, licencia por archivo y avisos, implementación independiente si corresponde. | Revisión de procedencia por componente antes de distribuir. |
| R10 | Optimización reduce margen de seguridad o calidad | Alto / plausible | Establecer línea base y criterios de fallo. Revertir si empeoran protecciones, repetibilidad o atasco. | Mediciones A/B por perfil, con registro y control de variables. |
