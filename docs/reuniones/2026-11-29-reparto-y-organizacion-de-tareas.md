# Acta de reunión — Reparto y organización de tareas de EvalHub

**Fecha:** 29/11/2026

**Hora de inicio y fin:** no consignadas

**Modalidad y lugar:** no consignados

**Redacta:** Manuel Rivera Gálvez

**Estado:** borrador pendiente de validación

## 1. Asistencia

**Asistentes:** Manuel Rivera Gálvez, Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Ausentes:** ninguno.

## 2. Orden del día

1. Revisar el tamaño de las incidencias generales del proyecto.
2. Dividir las Features en tareas de alcance concreto.
3. Confirmar el reparto de trabajo entre los integrantes.
4. Separar las incidencias generales y las tareas ejecutables en las vistas de GitHub Projects.
5. Revisar el estado actual y las dependencias del trabajo.

## 3. Temas tratados y acuerdos

### 3.1. División de incidencias

Se acuerda mantener las incidencias #1–#6 como Features y utilizar subissues de tipo Task para representar el trabajo ejecutable. Las nuevas tareas se numeran siguiendo su Feature: 2.1, 2.2, 3.1, 3.2, etc.

La división acordada es la siguiente:

- **#1 — Adaptación UVLHub a EvalHub:** #6–#11.
- **#2 — Fakenodo:** #13–#18.
- **#3 — Major dataset versioning:** #19–#24.
- **#4 — Historial y navegación de versiones:** #25–#30.
- **#5 — Búsqueda avanzada:** #31–#35.
- **#6 — Análisis de arquitectura y componentes:** #36–#38.

### 3.2. Organización del tablero

Se mantienen los estados `ToDo`, `In progress`, `In review` y `Done` definidos en el acta fundacional. No se añaden estados nuevos.

El GitHub Project se organiza mediante dos vistas:

- **Backlog:** filtro `type:Task`, para mostrar las tareas ejecutables.
- **Roadmap:** filtro `type:Feature`, para mostrar las incidencias generales y su progreso.

Las Features permanecen vinculadas a sus subissues y se consideran completadas cuando terminan todas las tareas que agrupan.

## 4. Reparto de tareas

| Bloque | Issues | Responsable |
|---|---|---|
| Modelos y migraciones de EvalHub | #7 | Francisco Javier |
| Validación y subida JSONL | #8 | Manuel |
| Formularios, vistas, exploración y estadísticas | #9–#10 | Iván |
| Seeders y pruebas de regresión | #11 | Todo el equipo |
| Fakenodo | #13–#18 | Manuel |
| Major dataset versioning | #19–#24 | Francisco Javier |
| Historial y navegación de versiones | #25–#30 | Manuel |
| Búsqueda avanzada | #31–#35 | Iván |
| Análisis de modelos y persistencia | #36 | Francisco Javier |
| Análisis de formularios, búsqueda, vistas y exploración | #37 | Iván |
| Análisis de validación, subida y publicación | #38 | Manuel |

## 5. Estado y siguientes acciones

- Francisco Javier ha estado trabajando en la Feature #6, concretamente en la tarea #36 de análisis de modelos y persistencia.
- Iván ha estado trabajando en la Feature #5 de búsqueda avanzada y también en la Feature #6, concretamente en la tarea #37 de análisis de formularios, búsqueda, vistas y exploración.
- Manuel ha trabajado en la tarea #38 de análisis de validación, subida y publicación.
- La tarea #38 queda en `In review` para su revisión por Iván.
- La Feature #5 continúa `In progress` bajo la responsabilidad de Iván.
- La Feature #6 continúa `In progress` hasta completar y revisar sus tres análisis.
- La incidencia #12 de organización documental permanece en `Done`.
- Manuel comenzará la tarea #8 cuando finalice la revisión del análisis #38.
- Los responsables mantendrán actualizados los estados de sus Tasks en el Backlog.

## 6. Dependencias y riesgos

- #7 condiciona parte del trabajo de #8, #9 y #10 al definir los modelos y las migraciones.
- #2 proporciona el servicio Fakenodo necesario para probar publicación, DOI y versionado.
- #3 precede a #4 porque el historial necesita versiones previamente creadas.
- Las tareas de análisis #36–#38 deben quedar revisadas antes de aplicar cambios estructurales basados en sus conclusiones.

## 7. Próxima reunión

**Fecha y hora:** pendiente de acordar.

**Objetivo:** revisar el avance de las primeras Tasks, los bloqueos entre Features y el estado de la integración.

## 8. Validación

**Revisada por:** pendiente de revisión por Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Fecha de validación:** pendiente.
