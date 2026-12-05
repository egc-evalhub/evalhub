# Registro de decisiones y cuestiones pendientes — EvalHub

El registro separa **acuerdos recogidos en el acta fundacional** de **propuestas de organización posteriores**. No atribuye a una reunión hechos no acreditados.

## Acuerdos documentados en el acta fundacional v3

### DEC-001 — Dominio de EvalHub
- **Fuente:** acta fundacional v3, apartado 2.
- **Contenido:** plataforma para compartir datasets de evaluación de modelos de lenguaje con ficheros JSONL y metadatos específicos.
- **Pendiente:** confirmar con el tutor cómo compatibilizar el texto del acta con la obligación de mantener UVL en el WI original #178.

### DEC-002 — Roles del equipo
- **Fuente:** acta fundacional v3, apartado 3.
- **Contenido:** Manuel (Project Manager), Iván (calidad y DevOps), Francisco Javier (gestión de configuración); todos programan.

### DEC-003 — Política EGCFlow
- **Fuente:** acta fundacional v3, apartado 5.
- **Contenido:** `main` para entregas, `trunk` para integración; ramas de tarea desde `trunk`, revisión de un compañero e integración con `git merge --no-ff` sin Pull Requests internos.

### DEC-004 — Gestión del trabajo
- **Fuente:** acta fundacional v3, apartado 7.
- **Contenido:** GitHub Issues y tablero GitHub Projects; WI comunes #178 y #177, altos #196 y #197, medio #194.

## Organización preparada posteriormente (pendiente de ratificación formal)

### PROP-001 — Subdivisión de WI-newdataset
- **Referencia:** Issues del equipo #6–#11.
- **Propuesta:** dividir el trabajo en arquitectura, modelos, validación JSONL, interfaz, exploración y pruebas.
- **Resultado:** ratificada el 29/11/2026 y ampliada mediante DEC-005.

### PROP-002 — Estructura documental
- **Propuesta:** centralizar documentos bajo `docs/`, separar plantillas de actas celebradas y mantener referencias a GitHub Issues.
- **Pendiente:** revisión del equipo e integración según EGCFlow.

### PROP-003 — Integración continua alineada con EGCFlow
- **Fecha:** 29/11/2026.
- **Responsable:** Iván (calidad y DevOps).
- **Contexto:** los workflows heredados de UVLHub solo ejecutaban los tests en `main`, mientras que el equipo integra en `trunk` sin Pull Requests (DEC-003), y además publicaban una imagen y un despliegue que EvalHub no utiliza.
- **Propuesta:** ejecutar las comprobaciones en cada push y escalarlas según la rama:

  | Rama | Commits | Lint | Pytest | Selenium | Flujo de ramas |
  |---|---|---|---|---|---|
  | Ramas de tarea (`feature/*`, `docs/*`, `fix/*`…) | ✓ | ✓ | ✓ | — | — |
  | `trunk` | ✓ | ✓ | ✓ | — | — |
  | `main` | ✓ | ✓ | ✓ | ✓ | ✓ |
  | `ci/*` (cambios del propio pipeline) | ✓ | ✓ | ✓ | ✓ | — |

  - **Commits:** Conventional Commits y referencia `(#N)` a una issue existente. Los tipos `build`, `ci` y `chore` pueden omitirla y los commits de merge no se comprueban. Si se cita una Feature con subissues, el check avisa y propone las Tasks correspondientes, de acuerdo con DEC-005 y DEC-006.
  - **Lint y Pytest:** usan las versiones fijadas en `requirements.txt` y publican la cobertura en el resumen de la ejecución.
  - **Selenium:** al ser la comprobación más lenta, se ejecuta en las entregas a `main`, en las ramas `ci/*` y bajo demanda desde la pestaña Actions.
  - **Flujo de ramas:** falla si `main` contiene un commit que no procede de `trunk`.
  - Se eliminan los workflows de despliegue heredados (Docker Hub y webhook).
- **Pendiente:** ratificación del equipo.

## Acuerdos del 29/11/2026

### DEC-005 — Descomposición de Features en tareas atómicas
- **Fecha:** 29/11/2026.
- **Fuente:** reunión de reparto de tareas del equipo.
- **Contenido:** mantener las incidencias #1–#6 como Features y dividir su ejecución en subissues de tipo Task. El reparto queda reflejado en `docs/planificacion/reparto-tareas.md` y en GitHub Projects.
- **Justificación:** facilitar la asignación, el seguimiento y la revisión de unidades de trabajo con un alcance concreto.
- **Consecuencias:** cada Task debe poder desarrollarse y comprobarse de forma independiente; la Feature agrupa el progreso de sus subissues.
- **Estado:** vigente.

### DEC-006 — Separación de vistas del GitHub Project
- **Fecha:** 29/11/2026.
- **Fuente:** reunión de reparto de tareas del equipo.
- **Contenido:** la vista Backlog muestra `type:Task` y la vista Roadmap muestra `type:Feature`. Ambas conservan los estados `ToDo`, `In progress`, `In review` y `Done` definidos en el acta fundacional.
- **Justificación:** evitar mezclar las incidencias generales con las tareas ejecutables sin alterar el flujo de estados acordado.
- **Consecuencias:** los cambios de estado se realizan sobre los mismos elementos del proyecto y se reflejan en todas las vistas aplicables.
- **Estado:** vigente.

## Acuerdos de modelo de datos

### DEC-007 — Ficheros unidos directamente al dataset
- **Fecha:** 30/11/2026 (implementada en #7; registrada el 05/12/2026).
- **Participantes:** Francisco Javier (análisis en #36 e implementación en #7), Iván (revisión).
- **Contexto:** `Hubfile` exigía un `FeatureModel` (`file.feature_model_id NOT NULL`), así que no se podía guardar un fichero JSONL sin crear un modelo UVL ficticio.
- **Decisión:** opción 3 del [análisis de modelos y persistencia](../arquitectura/analisis-modelos-persistencia.md): `Hubfile` apunta directamente a su `DataSet` (`data_set_id` obligatorio), `feature_model_id` pasa a ser opcional y los metadatos de evaluación van en las tablas nuevas `eval_meta_data` y `eval_file_meta_data`.
- **Justificación:** cambio pequeño, mantiene intacto todo lo de UVL (WI #178) y sirve de base al versionado (#19).
- **Consecuencias:** migración 002; el código que obtenía ficheros a través de `feature_models` pasa a usar `hubfiles`; el `downgrade` de 002 no se puede ejecutar si hay ficheros JSONL.
- **Issues relacionados:** [#36](https://github.com/egc-evalhub/evalhub/issues/36), [#7](https://github.com/egc-evalhub/evalhub/issues/7).
- **Estado:** Vigente.

## Plantilla para nuevas decisiones

### DEC-XXX — [Título]
- **Fecha:** [DD/MM/AAAA]
- **Participantes:** [Nombres]
- **Contexto:** [Necesidad o problema]
- **Decisión:** [Acuerdo concreto]
- **Justificación:** [Motivos]
- **Consecuencias:** [Impacto]
- **Issues relacionados:** [Enlaces]
- **Estado:** Propuesta / Vigente / Sustituida
