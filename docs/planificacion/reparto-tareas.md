# Planificación y reparto de tareas — EvalHub

**Referencia:** acta fundacional v3, GitHub Issues y organización trabajada hasta el 29/11/2026.
**Seguimiento:** [Issues del equipo](https://github.com/egc-evalhub/evalhub/issues).

## Work Items principales

| Issue del equipo | WI original | Trabajo | Responsable según el acta |
|---|---|---|---|
| [#1](https://github.com/egc-evalhub/evalhub/issues/1) | [#178](https://github.com/EGCETSII/uvlhub/issues/178) | Adaptación UVLHub a EvalHub | Los tres |
| [#2](https://github.com/egc-evalhub/evalhub/issues/2) | [#177](https://github.com/EGCETSII/uvlhub/issues/177) | Fakenodo | Manuel |
| [#3](https://github.com/egc-evalhub/evalhub/issues/3) | [#196](https://github.com/EGCETSII/uvlhub/issues/196) | Major versioning | Francisco Javier |
| [#4](https://github.com/egc-evalhub/evalhub/issues/4) | [#197](https://github.com/EGCETSII/uvlhub/issues/197) | Viewing versions | Manuel |
| [#5](https://github.com/egc-evalhub/evalhub/issues/5) | [#194](https://github.com/EGCETSII/uvlhub/issues/194) | Advanced search | Iván |

## Subtareas de WI-newdataset (reparto propuesto)

| Issue | Tarea | Responsable previsto |
|---|---|---|
| [#6](https://github.com/egc-evalhub/evalhub/issues/6) | Análisis de arquitectura y separación de componentes | Los tres |
| [#7](https://github.com/egc-evalhub/evalhub/issues/7) | Modelos y migraciones | Francisco Javier |
| [#8](https://github.com/egc-evalhub/evalhub/issues/8) | Validación y subida JSONL | Manuel |
| [#9](https://github.com/egc-evalhub/evalhub/issues/9) | Formularios de subida y vistas | Iván |
| [#10](https://github.com/egc-evalhub/evalhub/issues/10) | Exploración, descargas y estadísticas | Iván |
| [#11](https://github.com/egc-evalhub/evalhub/issues/11) | Seeders y pruebas de regresión | Los tres |

El reparto de estas subtareas se ratificó en la reunión de organización del 29/11/2026. Los estados actuales se consultan en GitHub Projects.

## Descomposición de Features en Tasks

Las incidencias generales se mantienen como `Feature` y agrupan trabajo relacionado. Las incidencias ejecutables se registran como `Task` y se enlazan como subissues de su Feature correspondiente.

### #1 — Adaptación UVLHub a EvalHub

| Issue | Tarea | Responsable |
|---|---|---|
| [#6](https://github.com/egc-evalhub/evalhub/issues/6) | Análisis de arquitectura y componentes | Todo el equipo |
| [#7](https://github.com/egc-evalhub/evalhub/issues/7) | Modelos y migraciones de EvalHub | Francisco Javier |
| [#8](https://github.com/egc-evalhub/evalhub/issues/8) | Validación y subida de JSONL | Manuel |
| [#9](https://github.com/egc-evalhub/evalhub/issues/9) | Formularios de subida y vistas de datasets | Iván |
| [#10](https://github.com/egc-evalhub/evalhub/issues/10) | Exploración, descargas y estadísticas | Iván |
| [#11](https://github.com/egc-evalhub/evalhub/issues/11) | Seeders y pruebas de regresión | Todo el equipo |

La incidencia #6 actúa a su vez como Feature de análisis y se divide en #36, #37 y #38.

### #2 — Fakenodo

| Issue | Tarea | Responsable |
|---|---|---|
| [#13](https://github.com/egc-evalhub/evalhub/issues/13) | Crear el servicio Fakenodo y gestionar depósitos | Manuel |
| [#14](https://github.com/egc-evalhub/evalhub/issues/14) | Implementar la subida de archivos a Fakenodo | Manuel |
| [#15](https://github.com/egc-evalhub/evalhub/issues/15) | Implementar la publicación y generación de DOI | Manuel |
| [#16](https://github.com/egc-evalhub/evalhub/issues/16) | Implementar nuevas versiones y reglas de DOI | Manuel |
| [#17](https://github.com/egc-evalhub/evalhub/issues/17) | Conectar EvalHub con Fakenodo | Manuel |
| [#18](https://github.com/egc-evalhub/evalhub/issues/18) | Probar el flujo completo entre Fakenodo y EvalHub | Manuel |

### #3 — Major dataset versioning

| Issue | Tarea | Responsable |
|---|---|---|
| [#19](https://github.com/egc-evalhub/evalhub/issues/19) | Crear el modelo de versiones y su migración | Francisco Javier |
| [#20](https://github.com/egc-evalhub/evalhub/issues/20) | Crear borradores de nuevas versiones mayores | Francisco Javier |
| [#21](https://github.com/egc-evalhub/evalhub/issues/21) | Gestionar archivos en un borrador de versión mayor | Francisco Javier |
| [#22](https://github.com/egc-evalhub/evalhub/issues/22) | Publicar una nueva versión mayor | Francisco Javier |
| [#23](https://github.com/egc-evalhub/evalhub/issues/23) | Resolver DOI y conservar el acceso a versiones anteriores | Francisco Javier |
| [#24](https://github.com/egc-evalhub/evalhub/issues/24) | Probar el flujo completo de versionado mayor | Francisco Javier |

### #4 — Historial y navegación de versiones

| Issue | Tarea | Responsable |
|---|---|---|
| [#25](https://github.com/egc-evalhub/evalhub/issues/25) | Implementar el servicio de historial de versiones | Manuel |
| [#26](https://github.com/egc-evalhub/evalhub/issues/26) | Crear la interfaz del historial de versiones | Manuel |
| [#27](https://github.com/egc-evalhub/evalhub/issues/27) | Crear la vista de detalle de una versión | Manuel |
| [#28](https://github.com/egc-evalhub/evalhub/issues/28) | Implementar la navegación entre versiones | Manuel |
| [#29](https://github.com/egc-evalhub/evalhub/issues/29) | Mostrar y descargar archivos de versiones anteriores | Manuel |
| [#30](https://github.com/egc-evalhub/evalhub/issues/30) | Probar el flujo completo del historial de versiones | Manuel |

### #5 — Búsqueda avanzada

| Issue | Tarea | Responsable |
|---|---|---|
| [#31](https://github.com/egc-evalhub/evalhub/issues/31) | Implementar filtros por autor y fecha de publicación | Iván |
| [#32](https://github.com/egc-evalhub/evalhub/issues/32) | Implementar el filtrado por múltiples etiquetas | Iván |
| [#33](https://github.com/egc-evalhub/evalhub/issues/33) | Implementar filtros por metadatos de EvalHub | Iván |
| [#34](https://github.com/egc-evalhub/evalhub/issues/34) | Combinar filtros y conservarlos en la URL | Iván |
| [#35](https://github.com/egc-evalhub/evalhub/issues/35) | Probar el flujo completo de búsqueda avanzada | Iván |

### #6 — Análisis de arquitectura y componentes

| Issue | Tarea | Responsable |
|---|---|---|
| [#36](https://github.com/egc-evalhub/evalhub/issues/36) | Analizar modelos y persistencia de datasets | Francisco Javier |
| [#37](https://github.com/egc-evalhub/evalhub/issues/37) | Analizar formularios, búsqueda, vistas y exploración | Iván |
| [#38](https://github.com/egc-evalhub/evalhub/issues/38) | Analizar validación, subida y publicación | Manuel |

## Organización del GitHub Project

- **Backlog:** muestra las incidencias ejecutables mediante el filtro `type:Task`.
- **Roadmap:** muestra las incidencias generales mediante el filtro `type:Feature`.
- **Estados:** `ToDo`, `In progress`, `In review` y `Done`, conforme al acta fundacional.
- **Seguimiento:** el estado de una Feature se apoya en el progreso de sus subissues; una Feature se considera terminada cuando se completan todas las tareas que agrupa.

## Dependencias técnicas

- **#4 depende de #3:** visualizar versiones requiere que exista el modelo y flujo de versionado.
- **#3 se apoya en #2:** Fakenodo simula Zenodo para probar versiones y DOI.
- **#7 precede a buena parte de #8, #9 y #10:** la estructura de modelos y migraciones condiciona los demás flujos.
- **#11 comprueba el conjunto:** pruebas y seeders cubren los nuevos flujos y evitan regresiones en UVL.

## Fechas de seguimiento

| Fecha | Hito |
|---|---|
| 09/11/2026 | Acta fundacional |
| 23/11/2026 | Gestión de código fuente e incidencias |
| 30/11/2026 | Pruebas automatizadas y CI/CD |
| 14 y 16/12/2026 | Defensa final |

## Preparación inmediata del 23/11

- Revisar las asignaciones y etiquetas de los Issues #1–#11.
- Mostrar `main`, `trunk` y las ramas de tarea que realmente se hayan creado.
- Aportar commits trazables a las incidencias y revisiones reales, si existen.
- Mostrar el estado del tablero y justificar bloqueos y dependencias.
- Registrar acuerdos reales en el diario del equipo.

## Atención al alcance de #1

El acta v3 describe una sustitución de los modelos UVL por datasets de evaluación. En cambio, la incidencia original #178 exige conservar el soporte UVL y añadir un tipo nuevo. **Conviene aclarar este punto con el tutor** y adaptar el alcance de las tareas a su respuesta.
