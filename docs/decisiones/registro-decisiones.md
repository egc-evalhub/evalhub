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
- **Propuesta:** ejecutar las comprobaciones en cada push y escalarlas según la rama o la etiqueta:

  | Push de | Commits | Lint | Pytest | Trivy | Selenium | Locust | Flujo de ramas |
  |---|---|---|---|---|---|---|---|
  | Ramas de tarea (`feature/*`, `docs/*`, `fix/*`…) | ✓ | ✓ | ✓ | ✓ código | — | — | — |
  | `trunk` | ✓ | ✓ | ✓ | ✓ código | — | — | — |
  | `main` | ✓ | ✓ | ✓ | ✓ código | ✓ | ✓ | ✓ |
  | `ci/*` (cambios del propio pipeline) | ✓ | ✓ | ✓ | ✓ código | ✓ | ✓ | — |
  | Etiqueta `vX.Y.Z` con Y o Z > 0 (preproducción) | — | ✓ gate | ✓ gate | ✓ imagen | — | — | — |
  | Etiqueta `vX.0.0` (producción) | — | ✓ gate | ✓ gate | ✓ imagen | ✓ gate | ✓ gate | ✓ gate |

  - **Ramas frente a etiquetas:** los workflows de CI se disparan solo con push de **ramas** (`branches: ['**']`). Un push de etiqueta no los lanza por separado: el workflow *Delivery and Deployment* (PROP-004) los ejecuta él mismo como **gate** antes de construir la imagen, de modo que cada etiqueta produce una única ejecución en la pestaña Actions y las comprobaciones no se repiten. Los commits de una etiqueta ya se comprobaron al subir la rama, por eso no se vuelven a validar.
  - **Trivy:** en las ramas analiza el código y las dependencias (`CI_trivy.yml`) y solo informa en *Security → Code scanning*. En las etiquetas analiza la imagen Docker construida y **bloquea** la publicación y el despliegue si encuentra vulnerabilidades críticas con arreglo disponible.

  - **Commits:** Conventional Commits y referencia `(#N)` a una issue existente. Los tipos `build`, `ci` y `chore` pueden omitirla y los commits de merge no se comprueban. Si se cita una Feature con subissues, el check avisa y propone las Tasks correspondientes, de acuerdo con DEC-005 y DEC-006.
  - **Lint y Pytest:** usan las versiones fijadas en `requirements.txt` y publican la cobertura en el resumen de la ejecución.
  - **Selenium:** al ser la comprobación más lenta, se ejecuta en las entregas a `main`, en las ramas `ci/*` y bajo demanda desde la pestaña Actions.
  - **Locust:** prueba de carga breve y sin interfaz sobre los `locustfile.py` de todas las funcionalidades, con la aplicación en ejecución sobre la base de datos de ejemplo. Se ejecuta en los mismos casos que Selenium y falla si alguna petición falla; las estadísticas se publican en el resumen de la ejecución y se conservan como artefacto.
  - **Flujo de ramas:** falla si `main` contiene un commit que no procede de `trunk`.
  - Se eliminan los workflows de despliegue heredados (Docker Hub y webhook).
- **Pendiente:** ratificación del equipo.

### PROP-004 — Entrega y despliegue continuos
- **Fecha:** 30/11/2026.
- **Responsable:** Iván (calidad y DevOps).
- **Contexto:** la defensa del proyecto exige desplegar un cambio pequeño «en los entornos que corresponda», y PROP-003 solo cubre la integración continua. Como DEC-003 descarta los Pull Requests, no hay un punto de fusión donde bloquear un cambio defectuoso.
- **Propuesta:** añadir el workflow `CD_deploy.yml`, que reutiliza los workflows de CI como puerta de entrada. Si alguna comprobación falla, el pipeline se detiene: no se construye imagen ni se despliega. El bloqueo se aplica en el pipeline y no en las fusiones, de modo que se respeta DEC-003.

  Por convención del equipo, solo las etiquetas de versión `vX.Y.Z` despliegan. Los pushes sin etiqueta, también a `trunk` y `main`, solo ejecutan la CI de PROP-003:

  | Etiqueta | El commit etiquetado debe estar en | Puerta | Etiquetas de imagen en GHCR | Despliegue en Render |
  |---|---|---|---|---|
  | `vX.Y.Z` con Y o Z mayor que 0 (p. ej. `v2.1.0`, `v2.0.1`) | `trunk` | Lint y Pytest | `X.Y.Z`, `preproduction`, `sha-<commit>` | Preproducción |
  | `vX.0.0` (p. ej. `v3.0.0`) | `main` | Lint, Pytest, Selenium, Locust y flujo de ramas | `X.Y.Z`, `production`, `latest`, `sha-<commit>` | Producción |
  | Cualquier otra etiqueta | — | El pipeline falla | Ninguna | Ninguno |

  - **Convención de versiones:** X identifica una entrega en `main`, que se despliega en producción; Y y Z identifican integraciones en `trunk`, que se despliegan en preproducción.
  - **Comprobación de rama:** el pipeline verifica que el commit etiquetado pertenece a la rama que corresponde (`main` para producción, `trunk` para preproducción); si no es así, falla sin construir ni desplegar.
  - **Origen:** sigue la sugerencia de la práctica P1 de desplegar únicamente cuando se crea una etiqueta.
  - **Compromiso aceptado:** X crece con cada entrega y se aparta del significado habitual de SemVer, donde un cambio de versión mayor indica cambios incompatibles. Se acepta por simplicidad en el proyecto de la asignatura.
  - **Seguridad:** Trivy analiza el repositorio en cada push (solo informa) y analiza la imagen antes de publicarla; una vulnerabilidad CRÍTICA con corrección disponible detiene el pipeline. Los resultados se publican en la pestaña Security de GitHub.
  - **Calidad:** Pytest envía la cobertura a Codacy y conserva los informes de tests como artefacto.
  - **Registro:** las imágenes se publican en GitHub Container Registry (GHCR), en `ghcr.io/egc-evalhub/evalhub`. No requiere una cuenta externa ni secretos adicionales, y las imágenes quedan en la organización `egc-evalhub`, junto al código.
  - **Despliegue:** Render despliega la etiqueta inmutable `X.Y.Z` mediante el deploy hook de cada servicio, de forma que se ejecuta exactamente la imagen analizada. Las etiquetas `preproduction` y `production` apuntan a la última imagen desplegada en cada entorno.
  - Revierte parcialmente el punto de PROP-003 que eliminaba los workflows heredados de Docker Hub y webhook: se recupera la publicación de imágenes, ahora condicionada a la CI y al análisis de seguridad.
  - La configuración se describe en `docs/despliegue/cd-render.md`.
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
